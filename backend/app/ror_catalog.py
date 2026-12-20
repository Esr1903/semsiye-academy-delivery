"""Sabit ROR dökümünden çevrimdışı keşif dizinini yeniden üretir."""

import gzip
import hashlib
import json
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from .config import PROJECT_ROOT

VERSION = "v2.17-2026-12-14"
MD5 = "1cbe52036e1c87792a16935adf1daf88"
DIRECTORY = PROJECT_ROOT / "data" / "catalog"
CATALOG = DIRECTORY / f"ror-{VERSION}.json.gz"
MANIFEST = DIRECTORY / "manifest.json"
COUNTRIES = {
    "TR": "Türkiye", "DE": "Almanya", "GB": "Birleşik Krallık", "NL": "Hollanda",
    "FI": "Finlandiya", "CA": "Kanada", "US": "ABD", "IT": "İtalya", "FR": "Fransa",
}
# FEATURE_MATRIX sırasından bağımsız, iki pilot ilk sırada. Alan adları eşleme kontrolüdür.
PRIORITIES = {
    "014weej12": ("TR", "metu.edu.tr"), "02kkvpp62": ("DE", "tum.de"),
    "052gg0110": ("GB", "ox.ac.uk"), "00gcgqv39": ("TR", "eskisehir.edu.tr"),
    "059636586": ("TR", "itu.edu.tr"), "03z9tma90": ("TR", "bogazici.edu.tr"),
    "00jzwgz36": ("TR", "ku.edu.tr"), "04xfq0f34": ("DE", "rwth-aachen.de"),
    "013meh722": ("GB", "cam.ac.uk"), "02e2c7k09": ("NL", "tudelft.nl"),
    "02c2kyt77": ("NL", "tue.nl"), "020hwjq30": ("FI", "aalto.fi"),
    "040af2s02": ("FI", "helsinki.fi"), "03dbr7087": ("CA", "utoronto.ca"),
    "03rmrcq20": ("CA", "ubc.ca"), "042nb2s44": ("US", "web.mit.edu"),
    "00f54p054": ("US", "stanford.edu"), "01nffqt88": ("IT", "polimi.it"),
    "01111rn36": ("IT", "unibo.it"), "03xjwb503": ("FR", "universite-paris-saclay.fr"),
    "02en5vm52": ("FR", "sorbonne-universite.fr"),
}


def project(raw):
    if raw["status"] != "active" or "education" not in raw["types"]:
        return None
    places = []
    for location in raw["locations"]:
        geo = location["geonames_details"]
        if geo["country_code"] in COUNTRIES:
            places.append({"country": geo["country_code"], "city": geo.get("name"),
                           "geonames_id": location["geonames_id"]})
    if not places:
        return None
    match = re.fullmatch(r"https://ror.org/(0[a-z0-9]{6}\d{2})", raw["id"])
    if not match:
        raise ValueError("Geçersiz ROR kimliği")
    names = raw["names"]
    display = next(n["value"] for n in names if "ror_display" in n["types"])
    name = next((n["value"] for n in names if n["lang"] == "tr" and "label" in n["types"]), display)
    websites = [link["value"] for link in raw["links"] if link["type"] == "website"
                and urlsplit(link["value"]).scheme in ("http", "https")
                and urlsplit(link["value"]).hostname]
    return {"id": match[1], "name": name, "aliases": sorted({n["value"] for n in names} - {name}),
            "locations": places, "websites": websites, "modified": raw["admin"]["last_modified"]["date"]}


def collect(records):
    rows = {}
    for raw in records:
        row = project(raw)
        if row:
            if row["id"] in rows:
                raise ValueError(f"Yinelenen ROR kimliği {row['id']}")
            rows[row["id"]] = row
    return rows


def build(archive):
    if hashlib.md5(archive.read_bytes()).hexdigest() != MD5:
        raise ValueError("Zenodo dosya özeti uyuşmuyor")
    with zipfile.ZipFile(archive) as z, z.open(f"{VERSION}-ror-data.json") as stream:
        rows = collect(json.load(stream))
    for key, (country, host) in PRIORITIES.items():
        if (key not in rows or country not in {p["country"] for p in rows[key]["locations"]}
                or host not in {urlsplit(u).hostname.removeprefix("www.") for u in rows[key]["websites"]}):
            raise ValueError(f"Öncelikli kurum eşleşmedi {key}")
    counts = Counter(code for row in rows.values() for code in {p["country"] for p in row["locations"]})
    if len(rows) <= 500 or counts.keys() != COUNTRIES.keys():
        raise ValueError("Katalog kapsamı yetersiz")
    rank = {key: i for i, key in enumerate(PRIORITIES)}
    ordered = sorted(rows.values(), key=lambda r: (rank.get(r["id"], len(rank)), r["name"].casefold(), r["id"]))
    data = json.dumps(ordered, ensure_ascii=False, separators=(",", ":")).encode()
    manifest = {
        "source": "Research Organization Registry (ROR)", "version": VERSION,
        "url": f"https://zenodo.org/records/25205091/files/{VERSION}-ror-data.zip",
        "archive_md5": MD5, "license": "https://creativecommons.org/publicdomain/zero/1.0/",
        "locations": "GeoNames https://www.geonames.org/ (https://creativecommons.org/licenses/by/4.0/)",
        "selection": "active + education, hedef ülkelerdeki konumlar, Türkçe etiket öncelikli",
        "file": CATALOG.name, "json_sha256": hashlib.sha256(data).hexdigest(),
        "count": len(rows), "countries": dict(sorted(counts.items())), "priority_ids": list(PRIORITIES),
    }
    DIRECTORY.mkdir(exist_ok=True)
    CATALOG.write_bytes(gzip.compress(data, mtime=0))
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(len(rows), counts, CATALOG.stat().st_size)


if __name__ == "__main__":
    build(Path(sys.argv[1]))
