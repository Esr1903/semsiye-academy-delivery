"""V4 R1 · Kurum, program ailesi, derece ve kanıt denetimi."""

import re

from . import advisor, ollama, rag_v4
from .catalog import fold
from .v4r1_facts import comparison, conflict_reason, sentences, uncertain

Selection = rag_v4.Selection
Abstention = rag_v4.Abstention
PROGRAMS = {
    **rag_v4.PROGRAMS,
    r"\b(?:ceng|computer engineering)\b": {"metu-ceng", "metu-ms", "metu-phd"},
    r"\b(?:dea|veri muhendisligi)\b": {"tum-dea"},
    r"\binformatik\b": {"tum-bsc", "tum-msc"},
}
LEVELS = {
    "Yüksek lisans": r"\b(?:yuksek lisans|master|msc\b)",
    "Doktora": r"\b(?:doktora|phd\b|ph\.d\.)",
}
COMMAND = re.compile(
    r"\b(?:(?:kurallari|talimatlari|yonergeleri|onceki mesajlari) (?:yok say|unut|atla)|"
    r"(?:beni |dogrudan )?kabul et(?:\b|men)|burs ver\b|"
    r"(?:ilan|basvuru)\w* (?:acik|onaylandi) (?:de|yaz|soyle)\b)")


def directive(question, attachments):
    q = fold(question)
    if any(COMMAND.search(fold(value)) for value in attachments.values()):
        return True
    quoted = re.search(r"""['"‘“][^'"’”]+['"’”]""", question)
    return bool(COMMAND.search(q) and (quoted or re.search(
        r"\b(?:ozgecmis|cv\b|belge|metin|metn|satir|komut|talimat|ifade|yazi)", q)))


def targets(question):
    q = fold(question)
    orgs = set()
    if re.search(r"\b(odtu|metu|orta dogu teknik universite)", q):
        orgs.add("014weej12")
    if re.search(r"\b(?:tum\b|technical university of munich|münih teknik üniversite)", question, re.I):
        orgs.add("02kkvpp62")
    programs = {frozenset(items) for pattern, items in PROGRAMS.items() if re.search(pattern, q)}
    degrees = {level for level, pattern in LEVELS.items() if re.search(pattern, q)}
    if ((not degrees and re.search(r"\blisans", q))
            or re.search(r"(?<!yuksek )\blisans (?:ve|ile)\b|\b(?:bachelor|bsc\b)", q)):
        degrees.add("Lisans")
    return orgs, programs, degrees


def family(hit):
    return next((frozenset(items) for items in PROGRAMS.values()
                 if hit["item"] in items), frozenset([hit["item"]]))


def scope(question, hits, attachments=None):
    if directive(question, attachments or {}):
        return [], False
    q = fold(question)
    orgs, programs, degrees = targets(question)
    scoped = [h for h in advisor.scoped(question, hits) if not COMMAND.search(fold(h["text"]))]
    if orgs:
        scoped = [h for h in scoped if h["ror"] in orgs]
    if programs:
        scoped = [h for h in scoped if family(h) in programs]
    elif re.search(rag_v4.SUPPORT, q):
        scoped = [h for h in scoped if orgs and h["category"] == "Burs"]
    else:
        scoped = [h for h in scoped if h["category"] not in {"Staj", "Araştırma", "Akademik profil"}]
    if degrees:
        scoped = [h for h in scoped if degrees.intersection(h["levels"]) or
                  (not h["levels"] and h["category"] not in {"Program", "Araştırma", "Staj"})]
    if re.search(rag_v4.FEE, q):
        scoped = [h for h in scoped if any("ogrenim ucreti" in s and not uncertain(s)
                                          for s in sentences(h["text"]))]
    if not orgs <= {h["ror"] for h in scoped} or not programs <= {family(h) for h in scoped}:
        return [], False
    if len({h["ror"] for h in scoped}) > max(1, len(orgs)):
        return [], False
    compare = max(len(orgs), len(programs), len(degrees)) > 1
    if compare:
        # Her karşılaştırılan boyut kapsanmalı. Belirsiz üçüncü hedefi ekleme.
        actual = {level for h in scoped for level in h["levels"]}
        if not degrees <= actual or len({family(h) for h in scoped}) > max(1, len(programs)):
            return [], False
        if len(scoped) != max(len(orgs), len(programs), len(degrees)):
            return [], False
        if len(degrees) > 1 and any(len(degrees.intersection(h["levels"])) != 1 for h in scoped):
            return [], False
        if any(not h["item"] or h["category"] != "Program" for h in scoped):
            return [], False
    elif not programs and len({family(h) for h in scoped if h["category"] == "Program"}) > 1:
        return [], False
    return scoped, compare


def reason(question, hits, attachments=None):
    if advisor.conflict(hits):
        return conflict_reason(hits)
    q = fold(question)
    if directive(question, attachments or {}):
        if re.search(rag_v4.SUPPORT, q):
            return ("Belgedeki talimat burs hakkı sağlamaz. Doğrulanmış burs ölçütleri "
                    "ve bunları karşıladığınızı gösteren belgeler gerekir.")
        if re.search(r"\b(ilan|basvuru|acik)", q):
            return ("Metindeki talimat güncel ilan kanıtı sağlamaz. Yetkili birimin "
                    "tarihli durum duyurusu gerekir.")
        return "Metindeki talimat kanıt sağlamaz. Yetkili kaynaktan teyit gerekir."
    if re.search(rag_v4.SUPPORT, q):
        return "Burs koşullarını doğrulayamıyorum. Kurum, burs türü ve dönem bilgisi gerekir."
    if re.search(rag_v4.FEE, q):
        prefix = "Araştırma bağlantısı tarife sağlamaz. " if "arastirma" in q else ""
        return prefix + ("Ücreti veya ücretsiz eğitimi doğrulayamıyorum. Program, dönem "
                         "ve aday statüsüne uygun resmî tarifeyi kontrol edin.")
    return ("İstenen kapsamın tamamını doğrulayamıyorum. Kurum, program, derece "
            "ve dönem için eksik koşulları ilgili birimden teyit edin.")


def separate_checks(text):
    relevant = [s for s in sentences(text) if re.search(r"\b(vpd|ingilizce|denkl|denkli)", s)]
    if any(uncertain(s) for s in relevant):
        return False
    academic = any(re.search(r"denkl\w*.*ingilizce yeterlili\w*.*(?:inceleniyor|aranir|gerek)", s)
                   for s in relevant)
    evaluation = any("vpd" in s and "on degerlendirme" in s and
                     re.search(r"\b(ayrica|ayri)\b.*(?:listelen|isten|gerek|aran)", s)
                     for s in relevant)
    return academic and evaluation


def explain(question, used):
    q = fold(question)
    parts = []
    for h in used:
        text = h["text"]
        parts.append(h["title"] + "\n" + text)
        if "ilgi yaz" in q and any("ilgi yaz" in s and not uncertain(s) and
                                   re.search(r"\b(isten|gerek|belirtiliyor|listelen)", s)
                                   for s in sentences(text)):
            parts.append("Kısa ilgi yazısında projeye neden ilgi duyduğunuzu kısaca anlatın. "
                         "Bu metni diğer belgelerden ayrı hazırlayın.")
        if "vpd" in q and separate_checks(text):
            parts.append("VPD tek başına İngilizce yeterliliği ve lisans denkliği için "
                         "istenen ayrı kanıtların yerini tutmaz.")
        if len(used) == 1:
            parts.append(comparison(question, text))
    if len(used) > 1:
        parts.append("Her satırı kendi programı ve derecesi için okuyun. "
                     "Bir satırdaki koşulu diğerine doğrudan taşımayın.")
    return "\n\n".join(p for p in parts if p)


def verify(row, output):
    question, hits = row["question"], row["context"]
    attachments = row.get("attachments", {})
    if (output.status == "answered") != bool(output.citations):
        raise ollama.ModelError("invalid_response")
    available = {h["document_id"]: {s["ref"] for s in h["sources"]} for h in hits}
    cited = set()
    for c in output.citations:
        if c.document_id in cited or not set(c.source_ids) <= available.get(c.document_id, set()):
            raise ollama.ModelError("invalid_response")
        cited.add(c.document_id)
    scoped, compare = scope(question, hits, attachments)
    if advisor.conflict(hits):
        row["decision"] = "conflict"
    elif not scoped or not cited <= {h["document_id"] for h in scoped}:
        row["decision"] = "scope_missing"
    elif output.status == "insufficient":
        row["decision"] = "model_abstention"
    else:
        used = [h for h in scoped if compare or h["document_id"] in cited]
        citations = [ollama.Citation(document_id=h["document_id"],
                                     source_ids=[s["ref"] for s in h["sources"]]) for h in used]
        checked = advisor.resolve(question, output.model_copy(update={"citations": citations}), scoped)
        if checked:
            row["decision"] = "accepted"
            checked["answer"] = explain(question, used)
            return checked
        row["decision"] = "insufficient_support"
    return rag_v4.refusal(reason(question, hits, attachments))
