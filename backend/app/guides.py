"""Yerel öğrenci rehberlerinin kaynak ve yayın sınırlarını denetler."""

import hashlib
import json
import unicodedata
from collections import Counter
from datetime import date, datetime, timezone
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from . import catalog, opportunities
from .config import PROJECT_ROOT
from .repository import ACTIONS

DRAFTS = PROJECT_ROOT / "data/guides/drafts.v1.json"
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Ref = Annotated[str, StringConstraints(pattern=r"^[MT][0-9]{2}$")]


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: str = Field(pattern=r"^G[0-9]{2,}$")
    title: Text
    ror: str = Field(pattern=r"^0[a-z0-9]{6}[0-9]{2}$")
    item: Text | None
    levels: list[Literal["Lisans", "Yüksek lisans", "Doktora"]]
    term: Text | None
    refs: list[Ref] = Field(min_length=1)
    body: Text


class Bundle(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    collection: Literal["student-guide-drafts"]
    version: int = Field(ge=1)
    source_version: Text
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    checked: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    documents: list[Draft] = Field(min_length=1)


def digest(data):
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Yinelenen JSON alanı: {key}")
        result[key] = value
    return result


def _scope(doc, rows):
    # Akademik profiller ve kampüs rehberleri yalnız bağlantı düzeyindedir.
    if doc.item is None:
        row = next((r for r in rows.values() if r["ror"] == doc.ror), None)
        if not row or doc.term is not None or doc.levels:
            raise ValueError("Kampüs kapsamı geçersiz")
        return row, row["campus"], "link_only"

    row = rows.get(doc.item)
    if not row or row["ror"] != doc.ror:
        raise ValueError("Fırsat ile kurum uyuşmuyor")
    if row["levels"] != doc.levels:
        raise ValueError("Eğitim seviyesi uyuşmuyor")
    if row["type"] == "Akademik profil" and doc.term is None:
        return row, [row["source"]], "link_only"

    matches = [n for n in row["notes"] if n["term"] == doc.term]
    if len(matches) != 1:
        raise ValueError("Dönem veya olgusal özet uyuşmuyor")
    links = [row["source"], *matches[0]["sources"]]
    if row["event"]:
        links.append(row["event"])
    if row["status"] == "Kapandı":
        return row, links, "historical"
    return row, links, "term_unknown" if doc.term is None else "term_specific"


def _sources(doc, links):
    expected = {s["ref"]: s for s in links}
    if len(doc.refs) != len(set(doc.refs)) or set(doc.refs) != set(expected):
        raise ValueError(f"{doc.id} için eksik, yinelenen veya ilgisiz kaynak")
    result = []
    for ref in doc.refs:
        src = expected[ref]
        url = urlsplit(src["url"])
        if (not src["section"].strip() or url.username is not None or url.port is not None
                or any(c.isspace() for c in src["url"])):
            raise ValueError(f"{ref} için kaynak adresi veya bölüm geçersiz")
        result.append({k: src[k] for k in ("ref", "url", "section")})
    return result


def validate_drafts(raw, source, institutions, today):
    bundle = Bundle.model_validate(raw)
    checked = date.fromisoformat(bundle.checked)
    if (not isinstance(source, dict) or bundle.source_version != source.get("version")
            or bundle.checked != source.get("checked")
            or checked > today or bundle.source_sha256 != digest(source)):
        raise ValueError("Kaynak sürümü, özeti veya kontrol tarihi uyuşmuyor")
    # Dosya düzeyinde yeni bir bayrak belge veya alan onayı oluşturamaz.
    if any(source.get(action) is not False for action in ("index", "send", "rag")):
        raise ValueError("Kaynak izinleri değişmiş. Kapsam yeniden incelenmeli.")
    try:
        rows = opportunities.project(source, institutions, today)
    except (KeyError, TypeError, AttributeError, IndexError) as error:
        raise ValueError("Kaynak manifesti eksik veya bozuk") from error

    ids, bodies, documents = set(), set(), []
    for doc in bundle.documents:
        body = catalog.fold(unicodedata.normalize("NFKC", doc.body))
        if doc.id in ids or body in bodies:
            raise ValueError(f"Yinelenen kimlik veya içerik: {doc.id}")
        ids.add(doc.id)
        bodies.add(body)
        row, links, validity = _scope(doc, rows)
        # Kaynağın gösterim hakkı türetilen belgenin altı kararına taşınmaz.
        permissions = {action: None for action in sorted(ACTIONS)}
        permissions.update({key: source[key] for key in ("index", "send", "rag")})
        documents.append({
            **doc.model_dump(exclude={"refs"}), "version": bundle.version,
            "university": row["university"], "area": row["area"] if doc.item else "Genel",
            "category": row["type"] if doc.item else "Kampüs ve öğrenci yaşamı",
            "sources": _sources(doc, links),
            "source_version": bundle.source_version, "source_sha256": bundle.source_sha256,
            "checked": bundle.checked, "validity": validity, "verification": "pending",
            "permissions": permissions,
        })
    return documents


def load_drafts():
    # Sabit girişler kullanılır. Deney dosyaları ve ham metinler taranmaz.
    raw, source = (json.loads(p.read_text(encoding="utf-8"), object_pairs_hook=_unique_keys)
                   for p in (DRAFTS, opportunities.FILE))
    return validate_drafts(raw, source, catalog.directory(), datetime.now(timezone.utc).date())


def load_corpus():
    """Yalnız yerel RAG kapsamı. Dışa gönderme hiçbir zaman buradan açılmaz."""
    from .guide_batch import active
    from .chunking import LOCAL_ACTIONS

    drafts = load_drafts()
    current = [doc for doc in drafts
               if doc["verification"] == "verified" and doc["validity"] == "current"
               and doc["permissions"].get("send") is False
               and all(doc["permissions"].get(key) is True for key in LOCAL_ACTIONS)]
    approved, _ = active(drafts)
    return current + approved


if __name__ == "__main__":
    drafts = load_drafts()
    print("İnceleme taslağı", len(drafts), dict(Counter(d["validity"] for d in drafts)))
    print("Yerel RAG için uygun belge", len(load_corpus()))
