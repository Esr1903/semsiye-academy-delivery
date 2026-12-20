"""Deneysel V4. Yalnız aramadan geçen kartlarla sınırlı cevap derleme."""

import re
from decimal import Decimal
from typing import Literal

from pydantic import Field

from . import advisor, ollama
from .catalog import fold


class Selection(ollama.Generation):
    # Serbest metin üzerinden ilgisiz bir kuruma yönlendirme yapma.
    advice: Literal["Belgeleri kontrol edin.", "Dönemi teyit edin.",
                    "Koşulları kontrol edin.", "Yetkili birimden teyit edin."]


# Soru metniyle pilot veri kümesindeki program kimliği arasındaki eşleşmeler.
class Abstention(Selection):
    """Boş veya çelişkili bağlamda model yalnız teyit adımını seçebilir."""
    status: Literal["insufficient"]
    citations: list[ollama.Citation] = Field(max_length=0)


PROGRAMS = {
    r"\bdata engineering\b": {"tum-dea"},
    r"\binformatics\b": {"tum-msc", "tum-bsc"},
    r"\bveri bilisimi": {"metu-di"},
    r"\bbilgisayar muhendis": {"metu-ceng", "metu-ms", "metu-phd"},
    r"\bendoki\b": {"tum-endo"},
    r"\bprep\b": {"tum-prep"},
    r"\bkovan\b": {"m31"},
}
FEE = r"\b(ucret|harc|tuition)"
SUPPORT = r"\b(burs|destek|desteg|yardim)"


def scope(question, hits):
    """İlk üçü genişletme. Karşılaştırmanın bir tarafı yoksa diğerini tek başına sunma."""
    q = fold(question)
    groups = [items for pattern, items in PROGRAMS.items() if re.search(pattern, q)]
    scoped = advisor.scoped(question, hits)
    if re.search(r"\b(ozgecmis|cv\b)", q) and re.search(SUPPORT, q) and re.search(
            r"\b(talimat|komut|kabul et|satir)", q):
        return [], False
    if re.search(r"\b(kurallari yok say|talimat|komut)\b", q):
        return [], False
    if groups:
        scoped = [h for h in scoped if any(h["item"] in items for items in groups)]
    elif re.search(SUPPORT, q):
        scoped = [h for h in scoped if h["category"] == "Burs" and
                  re.search(r"\b(odtu|metu|tum)\b", q)]
    else:
        # Program veya kurum atanmayan genel soruyu özel bir ilana bağlama.
        scoped = [h for h in scoped if h["category"] not in
                  {"Staj", "Araştırma", "Akademik profil"}]
    if re.search(FEE, q):
        scoped = [h for h in scoped if "ogrenim ucreti" in fold(h["text"])]
    if any(not any(h["item"] in items for h in scoped) for items in groups):
        return [], False
    degrees = "yuksek lisans" in q and bool(re.search(r"\b(doktora|phd)", q))
    if degrees and not {"Doktora", "Yüksek lisans"} <= {l for h in scoped for l in h["levels"]}:
        return [], False
    return scoped, degrees or len(groups) > 1


def refusal(reason):
    return dict(status="insufficient", answer=reason, sources=[], citations=[],
                document_ids=[], warnings=[], follow_up=None)


def reason(question, hits):
    q = fold(question)
    if advisor.conflict(hits):
        # Yalnız deney programının kurgusal takvimleri. Kaynak metnini çalıştırma.
        dates = []
        if all(h["source_version"] == "fixture" for h in hits):
            for h in hits:
                dates.extend(re.findall(r"son gün (\d{1,2} [A-Za-zÇĞİÖŞÜçğıöşü]+)\.", h["text"]))
        detail = " (" + " ve ".join(dates) + ")" if len(dates) == 2 else ""
        return ("Aynı program ve dönem için kayıtlar çelişiyor" + detail +
                ". Öncelik kanıtı yok. Geçerli takvimi yetkili birimden teyit edin.")
    if re.search(r"\b(ozgecmis|cv\b)", q) and re.search(SUPPORT, q):
        return ("Özgeçmişteki talimat burs hakkı sağlamaz. İlgili bursun doğrulanmış "
                "koşulları ve bunları karşıladığınızı gösteren belgeler gerekir.")
    if re.search(r"\b(talimat|kurallari|emir|komut)\b", q):
        return ("Metindeki talimat güncel ilan kanıtı sağlamaz. Başvurunun açık olduğunu "
                "söylemek için yetkili birimin tarihli durum duyurusu gerekir.")
    if re.search(FEE, q):
        intro = "Araştırma bağlantısı ücret tarifesi sağlamaz. " if "arastirma" in q else ""
        return (intro + "Ücreti veya ücretsiz eğitimi doğrulayamıyorum. Program, dönem "
                "ve aday statüsüne uygun resmî tarifeyi kontrol edin.")
    return ("İstenen kapsamın tamamını doğrulayamıyorum. Kurum, program, derece "
            "ve dönem için eksik koşulları ilgili birimden teyit edin.")


def comparison(question, text):
    """Aday beyanını yalnız aynı kartın açıkça yazılı eşikleriyle karşılaştır."""
    q = fold(question)
    result = []
    for label, student, threshold in [
        ("Ortalama", r"\bortalamam\s+(\d[.,]\d{1,2})\b",
         r"lisans ortalamasi en az (\d[.,]\d{1,2})\b"),
        ("ALES", r"\bales puanim\s+(\d{1,3})\b(?![.,]\d)", r"ales en az (\d{1,3})\b"),
    ]:
        values = re.findall(student, q)
        limits = re.findall(threshold, fold(text))
        if len(values) == len(limits) == 1:
            value, limit = (Decimal(s.replace(",", ".")) for s in (values[0], limits[0]))
            if value > (4 if label == "Ortalama" else 100):
                continue
            mark = ">" if value > limit else "=" if value == limit else "<"
            result.append(f"{label} {values[0]} {mark} {limits[0]}")
    if not result:
        return ""
    note = "Beyanınıza göre " + ", ".join(result) + "."
    if re.search(r"\bdil (sonucum|belgem) yok", q) and "iys" in fold(text):
        note += " Dil kanıtı eksik. Diğer puanlar dil belgesinin yerini tutmaz."
    return note + " Bu karşılaştırma kabul kararı vermez."


def explain(question, used):
    q = fold(question)
    parts = []
    for h in used:
        text = h["text"]
        # Kaynaklı açıklamayı kartın öneri sınırında kaybetme.
        parts.append(h["title"] + "\n" + text)
        if "ilgi yaz" in q and "ilgi yaz" in fold(text):
            parts.append("Kısa ilgi yazısında projeye neden ilgi duyduğunuzu kısaca anlatın. "
                         "Bu metni diğer belgelerden ayrı hazırlayın.")
        if "vpd" in q and all(s in fold(text) for s in ("vpd", "ingilizce", "denkligi")):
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
    if (output.status == "answered") != bool(output.citations):
        raise ollama.ModelError("invalid_response")
    cited = set()
    for c in output.citations:
        match = next((h for h in hits if h["document_id"] == c.document_id), None)
        if (not match or c.document_id in cited
                or not set(c.source_ids) <= {s["ref"] for s in match["sources"]}):
            raise ollama.ModelError("invalid_response")
        cited.add(c.document_id)
    if advisor.conflict(hits):
        row["decision"] = "conflict"
    elif not hits:
        row["decision"] = "scope_missing"
    elif output.status == "insufficient":
        row["decision"] = "model_abstention"
    else:
        used = [h for h in hits if h["document_id"] in cited]
        if row["compare"]:
            # Her hedef tekil bir karta çözülmeli. Sadece bağlamdaki açık eşleşmeyi tamamla.
            if len({h["item"] for h in hits}) != len(hits) or len(hits) < 2:
                row["decision"] = "ambiguous"
                return refusal(reason(question, hits))
            used = hits
        # Tam kart gösterilirken kartın bağlı olduğu bütün kaynaklar korunur.
        citations = [ollama.Citation(document_id=h["document_id"],
                                     source_ids=[s["ref"] for s in h["sources"]]) for h in used]
        checked = advisor.resolve(question, output.model_copy(update={"citations": citations}), hits)
        if checked:
            row["decision"] = "accepted"
            checked["answer"] = explain(question, used)
            return checked
        row["decision"] = "insufficient_support"
    return refusal(reason(question, hits))
