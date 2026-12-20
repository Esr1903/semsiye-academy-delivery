"""Yerel rehberleri anlam bütünlüğünü koruyan, izlenebilir parçalara ayırır."""

import hashlib
import re
from dataclasses import dataclass
from typing import Callable

from .guides import digest

LOCAL_ACTIONS = ("acquire", "store", "display", "index", "rag")
METHOD = "paragraph-sentence-v1"


def words(text: str) -> int:
    return len(text.split())


@dataclass(frozen=True)
class Settings:
    size: int = 128
    overlap: int = 24
    unit: str = "words"
    count: Callable[[str], int] = words

    def __post_init__(self):
        if (type(self.size) is not int or type(self.overlap) is not int
                or not 0 <= self.overlap < self.size):
            raise ValueError("Örtüşme, parça boyutundan küçük ve negatif olmayan bir tam sayı olmalı.")
        if not self.unit.strip() or (self.count is words) != (self.unit == "words"):
            raise ValueError("Sayaç adı ve ölçü birimi uyuşmuyor.")

    def metadata(self):
        return dict(method=METHOD, size=self.size, overlap=self.overlap, unit=self.unit)


def _units(text, settings):
    # Hedefe sığan paragrafı koru. Uzun paragrafta yalnız cümle sonunda böl.
    for paragraph in re.finditer(r"\S[\s\S]*?(?=\r?\n[ \t]*\r?\n|\Z)", text):
        start, end = paragraph.span()
        if settings.count(paragraph.group()) <= settings.size:
            yield start, end
            continue
        for gap in re.finditer(r'(?<=[.!?…])\s+(?=\S)', paragraph.group()):
            stop = paragraph.start() + gap.start()
            if text[start:stop].endswith(("Dr.", "Prof.", "Örn.", "vb.", "örn.")):
                continue
            yield start, stop
            start = paragraph.start() + gap.end()
        yield start, end


def spans(text, settings, *, atomic=False):
    """Örtüşme, hedefi aşmayan tam birimlerden oluşur. Konumlar karakter bazlıdır."""
    if not text.strip():
        raise ValueError("Boş rehber")
    if atomic or settings.count(text) <= settings.size:
        yield 0, len(text)
        return

    units = list(_units(text, settings))
    first = 0
    while first < len(units):
        last = first
        start, end = units[first]
        while last + 1 < len(units):
            stop = units[last + 1][1]
            if settings.count(text[start:stop]) > settings.size:
                break
            last += 1
            end = stop
        yield start, end
        if last + 1 == len(units):
            break
        # Her adım en az bir yeni birim içermeli.
        following = last + 1
        while following > first + 1:
            tail = units[following - 1][0]
            if (settings.count(text[tail:end]) > settings.overlap
                    or settings.count(text[tail:units[last + 1][1]]) > settings.size):
                break
            following -= 1
        first = following


def chunks(doc, settings=Settings()):
    """Akademik kartın zaman sınırı güncel bir uygunluk kararına dönüştürülemez."""
    rights = doc.get("permissions", {})
    card = doc.get("scope") == "academic_card"
    if card:
        validity = doc.get("validity")
        if (validity not in {"term_unknown", "historical", "term_specific"}
                or (validity == "term_unknown") != (doc.get("term") is None)
                or doc.get("eligibility") is not False or not doc.get("review_due")
                or not doc.get("keep_together")):
            raise ValueError("Akademik kartın kapsamı geçersiz")
    if (doc.get("verification") != "verified"
            or (not card and doc.get("validity") not in {"current", "link_only"})
            or rights.get("send") is not False
            or not all(rights.get(action) is True for action in LOCAL_ACTIONS)):
        raise ValueError("Yerel kullanım veya doğrulama eksik")
    if (not card and doc.get("scope") != "project_guide") or not doc.get("sources"):
        raise ValueError("Rehber kapsamı veya atıf eksik")
    metadata = {k: doc[k] for k in (
        "title", "ror", "university", "area", "levels", "category", "item", "term", "checked",
        "version", "source_version", "source_sha256", "sources", "scope", "validity",
        "verification", "permissions", "source_permissions", "basis", "plan_sha256",
    )}
    if card:
        metadata.update(eligibility=False, review_due=doc["review_due"])
    text = doc["body"]
    # Koşullu içerikte boyut yumuşak sınırdır. Yalnız serbest anlatım bölünebilir.
    atomic = (doc["term"] is not None or doc["category"] not in
              {"Akademik profil", "Kampüs ve öğrenci yaşamı"} or doc.get("keep_together", False))
    result = []
    previous_end = 0
    for number, (start, end) in enumerate(spans(text, settings, atomic=atomic), 1):
        part = text[start:end]
        length = settings.count(part)
        chunk = dict(metadata, document_id=doc["id"], number=number, start=start, end=end,
                     settings=settings.metadata(), length=length, oversized=length > settings.size,
                     overlap=settings.count(text[start:previous_end]) if start < previous_end else 0,
                     sha256=hashlib.sha256(part.encode("utf-8")).hexdigest())
        result.append(dict(chunk, chunk_id=digest(chunk), text=part))
        previous_end = end
    return result
