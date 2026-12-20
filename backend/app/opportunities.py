"""Resmî kaynak rehberi. İnceleme verileri öğrenci yanıtına taşınmaz."""

import json
from datetime import date, datetime, timezone

from fastapi import APIRouter, HTTPException

from .catalog import directory
from .config import PROJECT_ROOT
from .ror_catalog import COUNTRIES

router = APIRouter(prefix="/opportunities")
FILE = PROJECT_ROOT / "data/opportunities/v1.json"


def status(item, today):
    if item["type"] == "Akademik profil":
        return "Başvuru yok"
    if item.get("closed_by"):
        return "Kapandı"
    if window := item.get("window"):
        start, end = (date.fromisoformat(window[k]) for k in ("start", "end"))
        if start > end:
            raise ValueError("Tarih sırası hatalı")
        if today > end:
            return "Kapandı"
        if today < start:
            return "Henüz başlamadı"
    # Saat, geçerlilik ve insan kararı olmadan açık ilan çıkarımı yapılmaz.
    return "Teyit gerekli"


def public_notes(item, policy, state, link):
    """Yalnız kaynaklı anlatımı göster. Puanlar uygunluk hesabına girmez."""
    if policy != "links_and_factual_notes":
        return []
    notes = []
    for note in item.get("notes", []):
        term = note["term"]
        if not note["refs"] or not note["text"].strip():
            raise ValueError("Özetin kaynağı veya metni eksik")
        if item.get("term") and (term != item["term"] or state != "Kapandı"):
            continue
        if "T14" in note["refs"] and (not term or "T04" not in note["refs"]):
            continue
        label = ("Geçmiş başvuru" if state == "Kapandı" else
                 "Dönem belirsiz" if not term else "Döneme özgü bilgi")
        notes.append({"text": note["text"], "term": term, "label": label,
                      "sources": [link(ref) for ref in note["refs"]]})
    return notes


def project(data, institutions, today):
    checked = date.fromisoformat(data["checked"])
    if checked > today or data["policy"] not in ("links_only", "links_and_factual_notes"):
        raise ValueError("Kaynak incelemesi geçersiz")
    result = {}
    for item in data["items"]:
        key = item["ror"]
        school = institutions[key][0]
        code = school["locations"][0]["country"]
        prefix, host = {"014weej12": ("M", "metu.edu.tr"), "02kkvpp62": ("T", "tum.de")}[key]

        def link(ref):
            from urllib.parse import urlsplit
            src = data["sources"][ref]
            url = urlsplit(src["url"])
            if (not ref.startswith(prefix) or url.scheme != "https" or not src["section"]
                    or not (url.hostname == host or url.hostname.endswith("." + host))):
                raise ValueError("Kurum kaynağı uyuşmuyor")
            return {"ref": ref, "url": src["url"], "section": src["section"]}

        if item["id"] in result:
            raise ValueError("Yinelenen kayıt")
        period = item.get("term")
        window = item.get("window")
        state = status(item, today)
        event = item.get("closed_by") or (window and window["source"])
        if event and not period:
            raise ValueError("Dönem eksik")
        result[item["id"]] = {
            **{k: item[k] for k in ("id", "title", "ror", "levels", "area", "type")},
            "country": COUNTRIES[code], "university": school["name"], "status": state,
            "version": data["version"], "checked": checked, "term": period,
            "notes": public_notes(item, data["policy"], state, link),
            "source": link(item["source"]), "event": link(event) if event else None,
            "history": {k: window[k] for k in ("start", "end")} if window and state == "Kapandı" else None,
            "topics": [dict(label=label, **link(ref)) for label, ref in item["topics"]],
            "campus": [dict(label=label, **link(ref)) for label, ref in data["campus"][key].items()],
        }
    return result


# Yalnız öğrenci ekranı. Dondurulmuş RAG girdisi project() değişmez.
DISPLAY_CHECK = date(2026, 12, 20)
# Yerel kullanım izniyle sınırlı açıklamalar dağıtıma dahil edilmez.
SUPPLEMENTS = {}


def supplement(row, today):
    if today < DISPLAY_CHECK or not row["notes"] or row["id"] not in SUPPLEMENTS:
        return
    ref, section, text = SUPPLEMENTS[row["id"]]
    if row["source"]["ref"] != ref:
        return
    historical = row["id"] == "tum-prep"
    if historical and (row["status"] != "Kapandı" or row["term"] != "2027 yaz"):
        return
    row["notes"].append(dict(text=text, checked=DISPLAY_CHECK, term=row["term"] if historical else None,
                             label="Geçmiş başvuru" if historical else "Tur teyidi gerekli",
                             sources=[dict(row["source"], section=section)]))


def records():
    try:
        today = datetime.now(timezone.utc).date()
        rows = project(json.loads(FILE.read_text(encoding="utf8")), directory(), today)
        for row in rows.values():
            supplement(row, today)
        return rows
    except (OSError, KeyError, ValueError, TypeError, AttributeError, IndexError) as error:
        raise HTTPException(503, "Kaynak rehberi okunamadı.") from error


@router.get("")
def opportunities(ror: str = "", country: str = "", level: str = "", area: str = "",
                  type: str = "", status: str = ""):
    filters = {"ror": ror, "country": country, "area": area, "type": type, "status": status}
    rows = list(records().values())
    items = [r for r in rows if (not level or level in r["levels"])
             and all(not v or r[k] == v for k, v in filters.items())]
    options = {k: sorted({r[k] for r in rows}) for k in filters}
    options["level"] = sorted({v for r in rows for v in r["levels"]})
    return {"items": items, "total": len(items), "options": options,
            "schools": {r["ror"]: r["university"] for r in rows}}


@router.get("/{key}")
def detail(key: str):
    if key not in (items := records()):
        raise HTTPException(404, "Kayıt bulunamadı.")
    return items[key]
