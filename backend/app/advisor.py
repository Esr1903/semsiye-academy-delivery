"""Yerel akademik danışman. Öğrenci soruları veya model yanıtları günlüğe yazılmaz."""

import hashlib
import json
import re
from functools import lru_cache
from threading import Lock
from time import perf_counter

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, Field

from . import ollama, retrieval
from .catalog import fold
from .config import PROJECT_ROOT, settings

router = APIRouter()
PROMPTS = PROJECT_ROOT / "prompts/advisor"
LOCK = Lock()
ERRORS = {
    "model_missing": "Beklenen yerel model veya sürüm bulunamadı.",
    "model_unavailable": "Yerel model hizmetine ulaşılamadı.",
    "timeout": "Yerel model zamanında yanıt vermedi.",
    "invalid_response": "Model yanıtı veya kaynakları doğrulanamadı.",
    "search_unavailable": "Yerel arama indeksi, izinleri veya modeli doğrulanamadı.",
    "empty_corpus": "Şu anda kullanılabilir izinli rehber yok.",
    "insufficient": "Bu soruyu yanıtlamak için kapsamı uygun, tutarlı ve yeterli kanıt bulamadım.",
    "busy": "Danışman başka bir soruyu işliyor. Lütfen tekrar deneyin.",
}
WARNINGS = {
    "term_unknown": "Dönem belirsiz. Başvuru öncesi ilgili turu kurumdan teyit edin.",
    "historical": "Geçmiş başvuru. Koşullar yeni bir tura taşınamaz.",
    "term_specific": "Yalnız belirtilen dönem ve aday grubu için geçerlidir.",
    "link_only": "Yönlendirme rehberi. Güncel ilan veya kontenjan kanıtı sağlamaz.",
}


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=600)


@lru_cache(maxsize=1)
def search_engine():
    return retrieval.LocalSearch()


def messages(question, hits, version):
    if not re.fullmatch(r"v[1-9]\d*", version):
        raise ollama.ModelError("invalid_response")
    folder = PROMPTS / version
    system = (folder / "system.md").read_text(encoding="utf-8")
    template = (folder / "user.md").read_text(encoding="utf-8")
    fields = ("document_id", "university", "ror", "title", "item", "levels", "category",
              "area", "term", "checked", "validity", "text")
    evidence = [dict({k: h[k] for k in fields},
                     source_ids=[s["ref"] for s in h["sources"]]) for h in hits]
    payload = json.dumps(dict(question=question, evidence=evidence), ensure_ascii=False)
    return [{"role": "system", "content": system},
            {"role": "user", "content": template.replace("{payload}", payload)}]


def conflict(hits):
    # Aynı kurum, program, derece, dönem ve başlık için farklı metinleri birleştirme.
    seen = {}
    for h in hits:
        key = (h["ror"], h["item"], tuple(h["levels"]), h["term"], fold(h["title"]))
        if seen.setdefault(key, h["text"]) != h["text"]:
            return True
    return False


def scoped(question, hits):
    """Tek hedef açıkça belirtilmişse başka kurum veya dereceyi bağlama taşıma."""
    q = fold(question)
    metu = bool(re.search(r"\b(odtu|metu)\b", q))
    tum = bool(re.search(r"\btum\b", question, re.I))
    if tum != metu:
        ror = "02kkvpp62" if tum else "014weej12"
        hits = [h for h in hits if h["ror"] == ror]
    levels = set()
    if "yuksek lisans" in q:
        levels.add("Yüksek lisans")
    if "doktora" in q or "phd" in q:
        levels.add("Doktora")
    if not levels and re.search(r"\blisans", q):
        levels.add("Lisans")
    if levels:
        hits = [h for h in hits if not h["levels"] or levels.intersection(h["levels"])]
    return hits


def adequate(question, used):
    q = fold(question)
    text = fold(" ".join(h["title"] + " " + h["text"] for h in used))
    institutions = {h["ror"] for h in used}
    targets = set()
    if re.search(r"\b(odtu|metu)\b", q):
        targets.add("014weej12")
    if re.search(r"\btum\b", question, re.I):
        targets.add("02kkvpp62")
    if targets and targets != institutions:
        return False
    # Kaynak kontrol yılını bir başvuru yılı sayma.
    years = set(re.findall(r"\b20\d\d\b", q))
    terms = " ".join(h["term"] or "" for h in used)
    if years and not years <= set(re.findall(r"\b20\d\d\b", terms)):
        return False
    if re.search(r"karsilastir|arasindaki fark|compare\b", q) and len(used) < 2:
        return False
    if any(h["validity"] == "historical" for h in used) and re.search(
            r"\b(guncel|bugun|simdi|gelecek|yeni donem|bu yil)\w*", q):
        return False
    for pattern, required in [
        (r"\b(ucret|harc|tuition)", r"ogrenim ucreti"),
        (r"\b(burs|scholarship)", r"burs|destek"),
        (r"data engineering", r"data engineering"),
        (r"\bales\b", r"\bales\b"),
    ]:
        if re.search(pattern, q) and not re.search(required, text):
            return False
    levels = {fold(level) for h in used for level in h["levels"]}
    if levels:
        if re.search(r"\b(doktora|phd)", q) and "doktora" not in levels:
            return False
        if "yuksek lisans" in q and "yuksek lisans" not in levels:
            return False
        if "lisans" in q and "yuksek lisans" not in q and "doktora" not in q and "lisans" not in levels:
            return False
    # En az bir anlamlı konu sözcüğü veya kurum dışındaki özgül terim eşleşmeli.
    stop = {"icin", "hangi", "neler", "nedir", "nasil", "bilgi", "hakkinda", "bana",
            "metu", "odtu", "universite", "akademik", "olabilir", "istiyorum"}
    tokens = set(re.findall(r"[a-z]{4,}", q)) - stop
    return any(re.search(r"\b" + t[:5], text) for t in tokens) or bool(
        re.search(r"\b(vpd|iys|gre)\b", q) and re.search(r"\b(vpd|iys|gre)\b", text))


def resolve(question, output, hits):
    if output.status == "insufficient":
        return None
    answer = output.advice.strip()
    if (not answer or not output.citations or re.search(
            r"(?i)://|www\.|\w[\w-]*\.[^\W\d_]{2,}\b|[<>]|\]\(", answer)):
        raise ollama.ModelError("invalid_response")
    by_id = {h["document_id"]: h for h in hits}
    used, sources = [], []
    for cite in output.citations:
        h = by_id.pop(cite.document_id, None)
        if not h:
            raise ollama.ModelError("invalid_response")
        available = {s["ref"]: s for s in h["sources"]}
        if not set(cite.source_ids) <= available.keys():
            raise ollama.ModelError("invalid_response")
        used.append(h)
        for ref in dict.fromkeys(cite.source_ids):
            sources.append(dict(available[ref], document_id=h["document_id"], checked=h["checked"],
                                term=h["term"], validity=h["validity"], university=h["university"],
                                levels=h["levels"], program=h["item"], version=h["source_version"]))
    # Bazı modeller doğru belge kodunu öneri içinde de tekrarlar. Kod içeren
    # öneriyi gösterme, izinli atıflar dışındaki bir kodu ise tamamen reddet.
    mentioned = set(re.findall(r"\b[MTG]\d{2}\b", answer))
    cited = {s["ref"] for s in sources} | {h["document_id"] for h in used}
    if not mentioned <= cited:
        raise ollama.ModelError("invalid_response")
    normalized = fold(answer)
    if not adequate(question, used) or re.search(
            r"kesin (kabul|burs)|garanti(dir|li)|kabul (edilirsin|alirsin|edileceksin)|"
            r"uygunsunuz|uygunsun\b|hak kazand|burs al(acaksin|irsin)|"
            r"(ilan|basvuru\w*) (su anda |halen )?acik\b", normalized):
        return None
    # Öneri yalnız bir doğrulama adımı olabilir. Yeni sayıları ve hükümleri aktarma.
    advice = None
    if (re.fullmatch(r"[^\d.!?;\n]{8,240}\.?", answer)
            and re.search(r"\b(teyit edin|kontrol edin|dogrulayin|sorun|karsilastirin|inceleyin|ogrenin)\.?$", normalized)):
        advice = answer
    warnings = []
    for h in used:
        label = WARNINGS[h["validity"]]
        warnings.append(f"{h['document_id']} · {h['term'] or h['checked']} · {label}")
        if h["category"] == "Burs":
            warnings.append("Bireysel uygunluk veya ödeme garantisi verilmez.")
    # Model kanıt seçer. Sayı, dönem ve istisna yalnız onaylı metinden gelir.
    facts = [h["title"] + "\n" + h["text"].partition(" Öneri — ")[0] for h in used]
    return dict(status="answered", answer="\n\n".join(facts), sources=sources, follow_up=advice,
                document_ids=[h["document_id"] for h in used], warnings=list(dict.fromkeys(warnings)))


def advise(question):
    start = perf_counter()
    version = settings.advisor_prompt
    result = dict(model=ollama.MODEL, model_digest=ollama.DIGEST, prompt_version=version,
                  parameters=ollama.OPTIONS, sources=[], document_ids=[], warnings=[], metrics={},
                  follow_up=None)
    try:
        result["model"], result["model_digest"] = ollama.advisor_model()
        before = retrieval._current()
        if not before:
            raise ollama.ModelError("empty_corpus")
        hits = scoped(question, search_engine().search(question, top_k=3))
        if not hits or conflict(hits):
            raise ollama.ModelError("insufficient")
        retrieval._unchanged(before)
        prompt = messages(question, hits, version)
        result["prompt_sha256"] = hashlib.sha256(
            json.dumps(messages("", [], version), ensure_ascii=False).encode()).hexdigest()
        output, result["metrics"] = ollama.generate(prompt)
        retrieval._unchanged(before)
        verified = resolve(question, output, hits)
        if not verified:
            raise ollama.ModelError("insufficient")
        result.update(verified)
    except ollama.ModelError as exc:
        code = str(exc)
        result.update(status=code, answer=ERRORS[code])
    except (retrieval.SearchError, ValueError, OSError, RuntimeError):
        result.update(status="search_unavailable", answer=ERRORS["search_unavailable"])
    return dict(result, elapsed_ms=round((perf_counter() - start) * 1000, 2))


@router.post("/advisor")
def advisor(payload: Question, response: Response):
    response.headers["Cache-Control"] = "no-store"
    if not LOCK.acquire(blocking=False):
        response.status_code = 503
        return dict(status="busy", answer=ERRORS["busy"], sources=[], document_ids=[], warnings=[])
    try:
        result = advise(payload.question)
    finally:
        LOCK.release()
    code = result["status"]
    if code not in {"answered", "insufficient"}:
        response.status_code = {"timeout": 504, "invalid_response": 502}.get(code, 503)
    return result
