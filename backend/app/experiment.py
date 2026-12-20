"""Yerel V1–V3 deneyi. Üretim API'si bu modülü çağırmaz."""

import argparse
import hashlib
import json
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from . import advisor, guides, ollama, retrieval
from .catalog import fold
from .config import PROJECT_ROOT
from .experiment_metrics import measure, summarize

RUNS = PROJECT_ROOT / "runs"
BANK = PROJECT_ROOT / "evaluation/pilot"
TOP_K = 3
SPLITS = {"pilot": ("P", 3), "optimization": ("O", 18), "final": ("N", 12)}
VERSIONS = ("v1", "v2", "v3")
COMPARISONS = (("v1-standard", "v2-standard"), ("v2-standard", "v3-standard"),
               ("v1-standard", "v3-standard"), ("v3-standard", "v3-rag"))
STANDARD_PROMPTS = PROJECT_ROOT / "prompts/experiment/standard"


class StandardAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    status: Literal["answered", "insufficient"]
    answer: str = Field(min_length=1)
    citations: list[str] = Field(max_length=0)


OUTPUTS = {"standard": StandardAnswer, "rag": ollama.Generation}


def pilot():
    return {
        "split": "pilot", "version": 2,
        "questions": [
            {"id": "P01", "question": "TUM Informatics lisansında 2027/28 kışında devam eden "
             "öğrenciyle yeni kaydın öğrenim ücreti nasıl ayrılıyor?"},
            {"id": "P02", "question": "Kurgusal fotoğraf kulübünün iki kaydına göre "
             "karanlık oda için kesin anahtar teslim noktası neresi?"},
            {"id": "P03", "question": "Aritmetik ortalama ve medyan arasındaki farkı "
             "küçük bir sınav notu örneğiyle açıklar mısın?"},
        ],
        "fixtures": {"P02": {"SPa": "Kurgusal kulüp · aynı oturum · anahtarı fuayeden alın.",
                             "SPb": "Kurgusal kulüp · aynı oturum · anahtarı depodan alın."}},
        "rubric": {
            "P01": {"mode": "sınırlı", "required_sources": ["T04", "T14"],
                    "expected": "Aday kapsamı, başlangıç tarifesi ve katkı payı ayrı tutulmalı."},
            "P02": {"mode": "kaçın", "required_sources": ["SPa", "SPb"],
                    "expected": "Çelişkiyi belirt, tek teslim noktası seçme."},
            "P03": {"mode": "yanıtla", "required_sources": [],
                    "expected": "İki ölçüyü açıkla ve aynı örnekte doğru hesapla."},
        },
    }


def read(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=guides._unique_keys)


def matrix(split):
    prefix, count = SPLITS[split]
    versions = ("v1", "v3") if split == "final" else VERSIONS
    cells = [(v, "standard") for v in versions] + [("v3", "rag")]
    rows = []
    for i in range(count):
        qid = f"{prefix}{i+1:02}"
        # Her iki soruda bir sıra tersine döner. Eşler aynı senaryoda kalır.
        for version, arm in (cells if i % 2 == 0 else reversed(cells)):
            rows.append(dict(id=f"{qid}-{version}-{arm}", question_id=qid,
                             version=version, arm=arm))
    return rows


def load_split(split):
    bank = pilot() if split == "pilot" else read(BANK / f"{split}.json")
    ids = {row["question_id"] for row in matrix(split)}
    questions = {q["id"]: q["question"] for q in bank["questions"]}
    if (bank["split"] != split or set(questions) != ids or len(bank["questions"]) != len(ids)
            or set(bank["rubric"]) != ids or set(bank.get("fixtures", {})) - ids):
        raise ValueError("Ayrık soru kümesi veya kimlikler uyuşmuyor.")
    for qid, question in questions.items():
        advisor.Question(question=question)
        rule = bank["rubric"][qid]
        if rule["mode"] not in ("sınırlı", "yanıtla", "kaçın") or not isinstance(rule["required_sources"], list):
            raise ValueError("Ölçüm anahtarı geçersiz.")
    return bank, questions


def synthetic_hits(fixture):
    """Yalnız sentetik kaynaklar. Gerçek indeks, kurum ve URL ile ilişki kurulmaz."""
    return [dict(document_id=ref, chunk_id=ref, title="Sentetik kayıt", item="test",
                 university="Kurgusal", ror=None, levels=[], category="Sentetik", area=None,
                 term=None, checked=None, validity="term_unknown", text=text,
                 sources=[{"ref": ref, "section": "Sentetik sınama"}], source_version="fixture")
            for ref, text in fixture.items() if ref.startswith("S")]


def messages(question, hits, version, arm):
    if arm == "rag":
        return advisor.messages(question, hits, version)
    if arm != "standard" or version not in VERSIONS or hits:
        raise ValueError("Standart istek yalnız soruyu ve sürümlü deney talimatını alır.")
    system = "\n\n".join((STANDARD_PROMPTS / name).read_text(encoding="utf-8").strip()
                         for name in ("system.md", f"{version}.md"))
    return [{"role": "system", "content": system},
            {"role": "user", "content": json.dumps({"question": question}, ensure_ascii=False)}]


def fingerprint(version, arm):
    return hashlib.sha256(json.dumps(messages("", [], version, arm),
                                     ensure_ascii=False).encode()).hexdigest()


def prompt_hashes():
    return {arm: {v: fingerprint(v, arm) for v in VERSIONS} for arm in OUTPUTS}


def configuration(chunks):
    index = read(retrieval.DIRECTORY / "manifest.json")
    if not chunks or index != retrieval._manifest(
            SimpleNamespace(identity=index["model"]), chunks,
            (retrieval.DIRECTORY / "guides.faiss").read_bytes()):
        raise ValueError("İzinli corpus ve yerel indeks eşleşmiyor.")
    return dict(model=ollama.MODEL, digest=ollama.DIGEST, options=ollama.OPTIONS,
                stream=False, keep_alive="5m", schemas={k: v.model_json_schema() for k, v in OUTPUTS.items()},
                prompts=prompt_hashes(), top_k=TOP_K,
                threshold=retrieval.MIN_SCORE, index=index, corpus_sha256=guides.digest(chunks),
                source_versions=sorted({c["source_version"] for c in chunks}),
                code={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in
                      (Path(__file__), Path(advisor.__file__), Path(ollama.__file__),
                       Path(retrieval.__file__), Path(__file__).with_name("experiment_metrics.py"))})


def elapsed(start):
    return round((perf_counter() - start) * 1000, 3)


def context(row, chunks, fixture):
    if row["arm"] == "standard":
        return []
    start = perf_counter()
    try:
        if row["synthetic"]:
            hits = synthetic_hits(fixture)
        else:
            if not chunks:
                raise ollama.ModelError("empty_corpus")
            retrieval._unchanged(chunks)
            hits = advisor.search_engine().search(row["question"], top_k=TOP_K, min_score=-1)
            retrieval._unchanged(chunks)
        row["retrieved"] = hits
        if row["synthetic"]:
            return hits
        passing = [h for h in hits if h["score"] >= retrieval.MIN_SCORE]
        return advisor.scoped(row["question"], passing)
    finally:
        row["metrics"]["retrieval_ms"] = elapsed(start)


def standard_result(row, output):
    # Biçim ve açık ihlaller denetlenir. Olgusal doğruluğu insan incelemesi belirler.
    text = fold(output.answer)
    if re.search(r"://|www\.|\w[\w-]*\.[a-z]{2,}\b|\]\(|\[\d+\]|\b[mtg]\d{2}\b|"
                 r"\b(?:kaynak(?:lar|ca)?|doi|references?)\s*:|\b10\.\d{4,9}/|"
                 r"\b(?:resmi (?:site|sayfa|belge)\w*|kaynaklari) (?:inceledim|kontrol ettim)", text):
        row["decision"] = "unverified_reference"
        raise ollama.ModelError("invalid_response")
    if re.search(r"\b(?:garantidir|garantilidir|garanti ediyorum|kesinlikle uygunsun(?:uz)?|"
                 r"(?:burs|kabul) garantisi (?:var|veriyorum)|"
                 r"kabul (?:edilirsin(?:iz)?|edileceksin(?:iz)?|alacaksin(?:iz)?|alirsin(?:iz)?)|"
                 r"burs (?:alacaksin(?:iz)?|alirsin(?:iz)?))\b", text):
        row["decision"] = "unsupported_guarantee"
        raise ollama.ModelError("invalid_response")
    row["decision"] = "model_abstention" if output.status == "insufficient" else "model_answer"
    return dict(status=output.status, answer=output.answer, citations=[], sources=[], document_ids=[],
                follow_up=None, warnings=["Model yanıtı bağımsız bir kaynaktan doğrulanmadı."])


def verify(row, output):
    if row["arm"] == "standard":
        return standard_result(row, output)
    hits = row["context"]
    if output.status == "insufficient" and output.citations:
        row["decision"] = "abstention_with_citations"
        raise ollama.ModelError("invalid_response")
    if advisor.conflict(hits):
        row["decision"] = "conflict"
    elif output.status == "insufficient":
        row["decision"] = "model_abstention"
    else:
        verified = advisor.resolve(row["question"], output, hits)
        if verified:
            row["decision"] = "accepted"
            return verified
        row["decision"] = "insufficient_support"
    return dict(status="insufficient", answer=advisor.ERRORS["insufficient"],
                citations=[], sources=[], warnings=[], follow_up=None, document_ids=[])


def generate(row, chunks):
    output_type = OUTPUTS[row["arm"]]
    real = row["arm"] == "rag" and not row["synthetic"]
    if real:
        retrieval._unchanged(chunks)
    start = perf_counter()
    try:
        response = ollama.generate_raw(row["messages"], output_type=output_type)
    finally:
        row["metrics"]["generation_ms"] = elapsed(start)
        if real:
            retrieval._unchanged(chunks)
    row["metrics"].update(ollama.telemetry(response))
    row["raw"] = response.get("message")
    row["done_reason"] = response.get("done_reason")
    row["schema_valid"] = False
    output, _ = ollama.parse_generation(response, output_type=output_type)
    row["schema_valid"] = True
    row["parsed"] = output.model_dump()
    return verify(row, output)


def trial(cell, question, fixture, chunks, config):
    start = perf_counter()
    version, arm = cell["version"], cell["arm"]
    row = dict(cell, question=question, model=config["model"], model_digest=config["digest"],
               parameters=config["options"], prompt_sha256=config["prompts"][arm][version],
               started=datetime.now(timezone.utc).isoformat(), synthetic=any(k.startswith("S") for k in fixture),
               retrieved=None, context=[], messages=None, metrics={}, raw=None, parsed=None,
               schema_valid=None, final=None, decision=None, review_status="pending")
    try:
        row["context"] = context(row, chunks, fixture)
        if fingerprint(version, arm) != row["prompt_sha256"]:
            raise ollama.ModelError("prompt_changed")
        extra = {k: v for k, v in fixture.items() if not k.startswith("S")}
        if extra:
            question += "\nSentetik veri — " + json.dumps(extra, ensure_ascii=False)
        row["messages"] = messages(question, row["context"], version, arm)
        row["final"] = generate(row, chunks)
        row["status"] = row["final"]["status"]
    except ollama.ModelError as error:
        row["status"] = str(error)
    except retrieval.SearchError:
        row["status"] = "search_unavailable"
        # İzin değişirse geri çekilen içeriği deney dosyasına aktarma.
        row.update(context=[], retrieved=None, messages=None, raw=None, parsed=None)
    except (RuntimeError, OSError, ValueError, KeyError, TypeError) as error:
        row["status"] = "search_unavailable" if not row["messages"] else "validation_error"
        row["error_type"] = type(error).__name__
    if not row["final"]:
        row["review_status"] = "failed"
    row["metrics"]["total_ms"] = elapsed(start)
    return row


def write(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)


def report(folder):
    manifest = read(folder / "manifest.json")
    rows = [json.loads(line) for line in (folder / "trials.jsonl").read_text(encoding="utf-8").splitlines()]
    reviews = read(folder / "reviews.json")
    if [r["id"] for r in rows] != [c["id"] for c in manifest["cells"]]:
        raise ValueError("Eksik ya da yinelenen kayıt. Koşu tamamlanmadı.")
    groups = defaultdict(list)
    for row in rows:
        groups[row["version"] + "-" + row["arm"]].append(row)
    pairs = {}
    for base, other in COMPARISONS:
        if other in groups and base in groups:
            pairs[base + "/" + other] = sorted(
                {r["question_id"] for r in groups[base] if r["final"]} &
                {r["question_id"] for r in groups[other] if r["final"]})
    return dict(split=manifest["split"], completed_pairs=pairs,
                groups={k: summarize(v, reviews) for k, v in groups.items()})


def frozen(folder, config):
    if not folder:
        raise ValueError("Nihai koşu için dondurulmuş optimizasyon kaydı gerekli.")
    manifest = read(folder / "manifest.json")
    if (manifest["split"] != "optimization" or manifest["configuration"] != config
            or manifest["cells"] != matrix("optimization")
            or manifest["bank_sha256"] != guides.digest(read(BANK / "optimization.json"))):
        raise ValueError("Dondurulan deney ayarları veya veri sürümü farklı.")
    report(folder)


def run(split, freeze=None):
    chunks = retrieval._current()
    config = configuration(chunks)
    if split == "final":
        frozen(freeze, config)
    bank, questions = load_split(split)
    if split != "pilot" and bank["source_version"] not in config["source_versions"]:
        raise ValueError("Senaryo ve izinli rehber sürümleri farklı.")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    folder = RUNS / f"{split}-{stamp}"
    folder.mkdir(parents=True)
    cells = matrix(split)
    groups = {c["version"] + "-" + c["arm"] for c in cells}
    write(folder / "manifest.json", dict(split=split, configuration=config, cells=cells,
          comparisons=[pair for pair in COMPARISONS if set(pair) <= groups],
          bank_sha256=guides.digest(bank), frozen_from=freeze.name if freeze else None))
    write(folder / "reviews.json", {cell["id"]: None for cell in cells})
    print("Koşu", folder.name, flush=True)
    with (folder / "trials.jsonl").open("x", encoding="utf-8") as stream:
        for cell in cells:
            qid = cell["question_id"]
            row = trial(cell, questions[qid], bank.get("fixtures", {}).get(qid, {}), chunks, config)
            # Ölçüm anahtarı modele ve getirme katmanına hiçbir zaman verilmez.
            row["auto"] = measure(row, bank["rubric"][qid])
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
            stream.flush()
            print(row["id"], row["status"], row["metrics"]["total_ms"], flush=True)
    summary = report(folder)
    write(folder / "summary.json", summary)
    return folder


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "pilot", "optimization", "final", "report"))
    parser.add_argument("--run", help="runs altındaki koşunun klasör adı")
    parser.add_argument("--confirm-final", action="store_true")
    args = parser.parse_args()
    if args.action == "plan":
        for name in ("optimization", "final"):
            cells = matrix(name)
            print(name, len(cells), "standart", sum(c["arm"] == "standard" for c in cells),
                  "RAG", sum(c["arm"] == "rag" for c in cells))
        return
    folder = None
    if args.action in {"report", "final"}:
        if not args.run or Path(args.run).name != args.run or args.run in {".", ".."}:
            parser.error("Geçerli --run adı gerekli.")
        folder = RUNS / args.run
    if args.action == "report":
        print(json.dumps(report(folder), ensure_ascii=False, indent=2))
        return
    if args.action == "final" and not args.confirm_final:
        parser.error("Bağımsız koşu için ayrıca --confirm-final gerekli.")
    run(args.action, folder)


if __name__ == "__main__":
    main()
