"""Yerel ROR dizini ve ayrı izin denetimli pilot gözlemleri."""

import gzip
import hashlib
import json
import sqlite3
import unicodedata
from datetime import datetime, timezone
from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Query

from .config import settings
from .database import SchemaError, read_snapshot
from .repository import observed_information
from .ror_catalog import CATALOG, COUNTRIES, MANIFEST, VERSION

router = APIRouter(prefix="/universities")
# GeoNames kimliğiyle Türkçe gösterim. Özgün ad da filtrelenebilir.
CITY_LABELS = {2867714: "Münih", 745044: "İstanbul", 3173435: "Milano"}


def fold(value):
    normalized = unicodedata.normalize("NFKD", value.casefold().replace("ı", "i"))
    return " ".join("".join(c for c in normalized if not unicodedata.combining(c)).split())


def prepare(rows):
    result = {}
    for row in rows:
        places = [p | {"label": CITY_LABELS.get(p["geonames_id"], p["city"])}
                  for p in row["locations"]]
        names = [row["name"], *row["aliases"], row["id"]]
        result[row["id"]] = (row | {"locations": places}, tuple(map(fold, names)))
    if len(result) != len(rows):
        raise ValueError("Yinelenen kimlik")
    return result


@lru_cache(maxsize=1)
def directory():
    try:
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        data = gzip.decompress(CATALOG.read_bytes())
        if manifest["version"] != VERSION or hashlib.sha256(data).hexdigest() != manifest["json_sha256"]:
            raise ValueError
        return prepare(json.loads(data))
    except (OSError, EOFError, KeyError, ValueError) as exc:
        raise HTTPException(503, "Katalog okunamadı.") from exc


def agrees(field, value, row, code):
    if field == "name":
        return value in [row["name"], *row["aliases"]]
    if field == "domain":
        return any(urlsplit(u).hostname.removeprefix("www.") == value for u in row["websites"])
    places = [p for p in row["locations"] if p["country"] == code]
    if field == "city":
        return any(value in (p["label"], p["city"]) for p in places)
    return bool(places) and value == (code if field == "code" else COUNTRIES[code])


def published(rows, path, at):
    """Şehir için aynı ülke yetmez. Kanıt aynı kuruma ait ROR sürümüne bağlanmalı."""
    found = {}
    try:
        with read_snapshot(path) as db:
            anchors = db.execute("""
                SELECT x.external_key, e.record, c.code,
                       CASE r.kind WHEN 'country' THEN CASE e.field WHEN 'code' THEN 'code'
                            ELSE 'country' END WHEN 'city' THEN 'city' ELSE e.field END AS label,
                       e.field
                FROM ExternalIds x
                JOIN Universities u ON u.id=x.record
                JOIN Countries c ON c.id=u.country
                JOIN Evidence e ON e.version=x.version
                JOIN Records r ON r.id=e.record AND r.origin='real'
                LEFT JOIN Cities t ON t.id=e.record AND t.country=u.country
                LEFT JOIN UniversityDomains d ON d.id=e.record AND d.university=u.id
                WHERE x.provider='ror' AND e.term IS NULL AND (
                    (e.record=u.id AND e.field='name') OR
                    (e.record=c.id AND e.field IN ('name','code')) OR
                    (t.id IS NOT NULL AND e.field='name') OR
                    (d.id IS NOT NULL AND e.field='domain'))
            """)
            for key, record, code, label, field in anchors:
                if key not in rows:
                    continue
                evidence = observed_information(db, record, field, at=at)
                if evidence and agrees(label, evidence[0]["value"], rows[key][0], code):
                    found.setdefault(key, {})[label] = evidence[0]
    except (SchemaError, sqlite3.Error, OSError):
        # Eksik veya erişilemeyen pilot hiçbir alana doğrulama kazandırmaz.
        return {}
    return found


def current(rows):
    return published(rows, settings.database_file, datetime.now(timezone.utc))


def describe(row, observations):
    fields = observations.get(row["id"], {})
    return {**row, "ror_url": "https://ror.org/" + row["id"], "source_version": VERSION,
            "catalog_type": "education", "observations": fields,
            "verification": "observed" if fields else "directory"}


@router.get("")
def universities(q: str = Query("", max_length=150), country: str = Query("", max_length=2),
                 level: str = "", area: str = "",
                 city: str = Query("", max_length=150),
                 region: Literal["all", "domestic", "abroad"] = "all",
                 verification: Literal["all", "directory", "observed"] = "all",
                 page: int = Query(1, ge=1), page_size: int = Query(12, ge=1, le=50)):
    rows = directory()
    observations = current(rows)
    # Bölüm ve derece aynı yayımlanmış programda bulunmalı.
    programs = None
    if level or area:
        from .opportunities import records
        programs = {o["ror"] for o in records().values() if o["type"] == "Program"
                    and (not level or level in o["levels"]) and (not area or o["area"] == area)}
    query, city_query = fold(q), fold(city)
    countries = {k: v for k, v in COUNTRIES.items()
                 if region == "all" or (region == "domestic") == (k == "TR")}
    matches = []
    cities = set()
    for key, (row, terms) in rows.items():
        if programs is not None and key not in programs:
            continue
        places = [p for p in row["locations"] if p["country"] in countries
                  and (not country or p["country"] == country.upper())]
        cities.update(p["label"] for p in places if p["label"])
        if not places or (city_query and not any(
                city_query in (fold(p["label"] or ""), fold(p["city"] or "")) for p in places)):
            continue
        if verification != "all" and (verification == "observed") != (key in observations):
            continue
        if query and not any(query in term for term in terms):
            continue
        matches.append((query not in terms, row))
    # Tam kısaltma eşleşmeleri önce, sonra dökümün kararlı öncelik sırası.
    if query:
        matches.sort(key=lambda item: item[0])
    start = (page - 1) * page_size
    return {"total": len(matches), "page": page, "page_size": page_size,
            "countries": countries, "cities": sorted(cities), "version": VERSION,
            "items": [describe(row, observations) for _, row in matches[start:start + page_size]]}


@router.get("/{ror_id}")
def university(ror_id: str):
    rows = directory()
    if ror_id not in rows:
        raise HTTPException(404, "Kurum bulunamadı.")
    return describe(rows[ror_id][0], current(rows))
