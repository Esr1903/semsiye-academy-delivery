"""V4 R1 için sınırları belli sayısal beyan ve çelişki açıklamaları."""

import re
from datetime import date
from decimal import Decimal

from .catalog import fold


def sentences(text):
    return re.split(r"(?<!\d)[.!?]\s+|(?<=\d)\.(?!\d)\s+|[\n;]", fold(text))


def uncertain(text):
    return bool(re.search(
        r"\b(?:degil|yok|belirsiz|teyitsiz|bilinmi|aciklanm|belirtilm|"
        r"istenm|gerekm|aranm|dogrulanm|incelenm|olabilir|muhtemel|kesinlesm|"
        r"yaklasik|civari|tahmin|sanirim|galiba|eger|varsay|henuz|netlesm|"
        r"olmay|olmadi|tutulma|kaldiril|muaf|gecersiz)", text))


# Her ölçüt kendi beyanı, alt sınırı ve geçerli ölçeğiyle eşleşir.
SCORES = (
    ("Ortalama", r"\b(?:ortalamam|gno['’]?m?|agno['’]?m?|gpa['’]?m?)\b",
     r"(?<!yuksek )\blisans (?:not |genel not )?ortalamasi", 4),
    ("ALES", r"\bales(?:['’]?(?:ten|tan|im)| (?:puan[iı]m|sonucum|skorum))?\b",
     r"\bales(?: puani| esigi)?", 100),
)
NUMBER = r"(\d{1,3}(?:[.,]\d{1,2})?)(?!\w|[.,]\d)"
SEPARATOR = r"\s*[:=]?\s*"


def unique_score(text, label, maximum, *, source=False):
    matches = []
    for clause in sentences(text):
        for match in re.finditer(label + SEPARATOR + NUMBER, clause):
            suffix = clause[match.end():]
            evidence = clause if source else re.sub(r"\bdil (?:sonucum|belgem) yok(?:sa)?\b", "", clause)
            if (uncertain(evidence) or re.search(r"\b(?:veya|ya da|ile|ve)\s+\d", clause)
                    or re.match(r"\s*(?:[-–—/+%]|\d|puan arasi|ile\b.*\barasi|uzerinden)", suffix)
                    or not source and re.search(
                        r"\b(?:en az|en cok|ustu|alti|alsam|alirsam|hedef|arasi|almayi|almak|bekliyorum)", clause)):
                return None
            raw = match.group(1)
            value = Decimal(raw.replace(",", "."))
            if value > maximum:
                return None
            matches.append((value, raw))
    return matches[0] if len(matches) == 1 else None


def comparison(question, text):
    parts = []
    for label, personal, requirement, maximum in SCORES:
        student = unique_score(question, personal, maximum)
        limit = unique_score(text, requirement + r"\s+(?:en az|minimum)", maximum, source=True)
        if not student or not limit:
            continue
        mark = ">" if student[0] > limit[0] else "=" if student[0] == limit[0] else "<"
        parts.append(f"{label} {student[1]} {mark} {limit[1]}")
    if not parts:
        return ""
    note = "Beyanınıza göre " + ", ".join(parts) + "."
    missing = re.search(r"\bdil (?:sonucum|belgem) (?:yok(?:sa)?|eksik)\b", fold(question))
    if missing and any("iys" in s and not uncertain(s) and
                       re.search(r"\b(?:gerek|isten|zorunlu|aran)", s) for s in sentences(text)):
        note += " Dil kanıtı eksik. Diğer puanlar dil belgesinin yerini tutmaz."
    return note + " Bu karşılaştırma kabul kararı vermez."


MONTHS = "Ocak Şubat Mart Nisan Mayıs Haziran Temmuz Ağustos Eylül Ekim Kasım Aralık".split()
MONTH_NUMBER = {fold(m): i for i, m in enumerate(MONTHS, 1)}
DATE = re.compile(
    r"(?<!\d)(?:(\d{4})-(\d\d)-(\d\d)|(\d{1,2})([./-])(\d{1,2})\5(\d{4})"
    r"|(\d{1,2})\s+(" + "|".join(MONTH_NUMBER) + r")\b(?:\s+(\d{4}))?)(?!\d)")


def deadline(text):
    """Son gün bağlamında tek geçerli tarih ara. Kontrol tarihini son gün sayma."""
    dates = []
    for clause in sentences(text):
        cue = re.search(r"\b(?:son (?:gun|(?:basvuru )?tarih\w*|basvuru)|kapanis|deadline)\b", clause)
        if not cue or uncertain(clause):
            continue
        for m in DATE.finditer(clause[cue.end():]):
            if m[1]:
                y, month, day = int(m[1]), int(m[2]), int(m[3])
            elif m[4]:
                day, month, y = int(m[4]), int(m[6]), int(m[7])
            else:
                day, month, y = int(m[8]), MONTH_NUMBER[m[9]], int(m[10]) if m[10] else None
            try:
                # Yıl yoksa 29 Şubat da geçerli bir gün/ay çiftidir.
                date(y if y is not None else 2000, month, day)
            except ValueError:
                return None
            dates.append(f"{day} {MONTHS[month-1]}" + (f" {y}" if y is not None else ""))
    return dates[0] if len(dates) == 1 else None


def conflict_reason(hits):
    texts = [fold(h["text"]) for h in hits]
    dates = [deadline(t) for t in texts]
    if all(dates) and len({len(d.split()) for d in dates}) == 1 and len(set(dates)) > 1:
        detail = " ve ".join(dict.fromkeys(dates))
        # Yıl belirtilmezse farklı takvim yılları varsayma.
        return (f"Aynı kapsamdaki kapanış kayıtları çelişiyor ({detail}). "
                "Öncelik kanıtı yok. Geçerli takvimi yetkili birimden teyit edin.")
    if all(re.search(r"\b(?:\d+|bir|iki|uc|dort|bes|alti|yedi|sekiz|dokuz|on)\s+"
                     r"(?:adet\s+)?(?:referans|mektup|transkript|belge|kopya|nusha)", t) for t in texts):
        topic = "Gerekli belge sayısına ilişkin kayıtlar"
    elif all(re.search(r"\b(ales|gre|iys|gpa|ortalam|yeterlilik|denklik|puan)", t) for t in texts):
        topic = "Akademik koşullara ilişkin kayıtlar"
    else:
        topic = "Aynı kapsamdaki kayıtlar"
    return topic + " çelişiyor. Hangi koşulun geçerli olduğunu yetkili birimden teyit edin."
