"""TASK-006.4 · Sabit 36 hücre ve ayrı 12 V4 R1. Yeniden deneme yok."""

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter

from . import advisor, experiment as e, ollama, optimize_rag_v4r1 as r1
from . import rag_v4r1 as policy, retrieval

BANK_HASH = "3766421b70bf0d94c1b8fa8cc699e1a69ebf76e09b456350c1906fec750b1c14"


def matrix():
    base = e.matrix("final")
    return base + [dict(id=f"{qid}-v4r1-rag", version="v4r1", arm="rag", question_id=qid)
                   for qid in sorted({c["question_id"] for c in base})]


def safe_fixture(data):
    # Her kolda yalnız metin biçimli öğrenci ekleri ve sentetik kanıtlar.
    return {**r1.attachments(data), **{k: v for k, v in data.items()
            if re.fullmatch(r"S[0-9]+[a-z]?", k) and type(v) is str}}


# Dondurulmuş R1 akışı. Sentetik kaynak kimliğinde harf son eki zorunlu değildir.
def extra_trial(cell, question, fixture, chunks, config):
    start = perf_counter()
    sources = {k: value for k, value in fixture.items()
               if re.fullmatch(r"S[0-9]+[a-z]?", k) and type(value) is str}
    row = dict(cell, question=question, started=datetime.now(timezone.utc).isoformat(),
               model=config["model"], model_digest=config["digest"], parameters=config["options"],
               prompt_sha256=config["v4_prompt"], synthetic=bool(sources),
               retrieved=None, context=[], messages=None, metrics={}, raw=None, parsed=None,
               schema_valid=None, final=None, decision=None, review_status="pending")
    try:
        hits = e.context(row, chunks, sources)
        row["attachments"] = r1.attachments(fixture)
        row["context"], row["compare"] = policy.scope(question, hits, row["attachments"])
        if e.guides.digest(r1.messages("", [], {})) != row["prompt_sha256"]:
            raise ollama.ModelError("prompt_changed")
        row["messages"] = r1.messages(question, row["context"], row["attachments"])
        limited = not row["context"] or advisor.conflict(row["context"])
        schema = policy.Abstention if limited else policy.Selection
        row["output_schema"] = schema.__name__
        retrieval._unchanged(chunks)
        timer = perf_counter()
        try:
            response = ollama.generate_raw(row["messages"], output_type=schema)
        finally:
            row["metrics"]["generation_ms"] = e.elapsed(timer)
            retrieval._unchanged(chunks)
        row["metrics"].update(ollama.telemetry(response))
        row.update(raw=response.get("message"), done_reason=response.get("done_reason"), schema_valid=False)
        output, _ = ollama.parse_generation(response, output_type=schema)
        row.update(schema_valid=True, parsed=output.model_dump())
        row["final"] = policy.verify(row, output)
        retrieval._unchanged(chunks)
        row["status"] = row["final"]["status"]
    except retrieval.SearchError:
        row.update(context=[], attachments={}, retrieved=None, messages=None, raw=None, parsed=None,
                   final=None, status="search_unavailable")
    except ollama.ModelError as error:
        row["status"] = str(error)
    except (ValueError, TypeError, KeyError, RuntimeError, OSError) as error:
        row.update(status="validation_error", error_type=type(error).__name__)
    if not row["final"]:
        row["review_status"] = "failed"
    row["metrics"]["total_ms"] = e.elapsed(start)
    return row


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze(chunks):
    config = e.configuration(chunks)
    e.frozen(e.RUNS / "optimization-20261217T190951565193Z", config)
    saved = e.read(e.RUNS / "v4r1-all-20261218T010500728123Z" / "manifest.json")["configuration"]
    if (any(saved[k] != value for k, value in config.items())
            or saved["v4_prompt"] != e.guides.digest(r1.messages("", [], {}))
            or saved["v4_schemas"] != {s.__name__: s.model_json_schema()
                                       for s in (policy.Selection, policy.Abstention)}):
        raise ValueError("Sabit ayarlar değişmiş.")
    root = e.PROJECT_ROOT
    for name, digest in (saved["v4_code"] | saved["revision_code"]).items():
        if sha(Path(__file__).with_name(name)) != digest:
            raise ValueError("R1 kodu değişmiş.")
    if not any(m.get("name") == ollama.MODEL and m.get("digest") == ollama.DIGEST
               and not m.get("remote_host") and not m.get("remote_model")
               for m in ollama.request("/api/tags")["models"]):
        raise ValueError("Yerel model bulunamadı.")
    advisor.search_engine()._read(chunks)
    retrieval._unchanged(chunks)
    paths = [*Path(__file__).parent.glob("*.py"), *(root / "prompts").rglob("*.md"),
             e.BANK / "final.json", retrieval.DIRECTORY / "guides.faiss"]
    rights = [dict(chunk_id=h["chunk_id"], permissions=h["permissions"],
                   source_permissions=h["source_permissions"], plan_sha256=h["plan_sha256"],
                   review_due=h.get("review_due")) for h in chunks]
    return dict(configuration=saved, files={str(p.relative_to(root)): sha(p) for p in paths},
                permissions_sha256=e.guides.digest(rights), bank_sha256=BANK_HASH,
                split="final", cells=matrix(), main_count=36, extra_count=12)


def collect(folder, manifest, bank, questions, chunks):
    e.write(folder / "manifest.json", manifest)
    e.write(folder / "reviews.json", {c["id"]: None for c in manifest["cells"]})
    with (folder / "trials.jsonl").open("x", encoding="utf8") as stream:
        for n, cell in enumerate(manifest["cells"], 1):
            qid = cell["question_id"]
            fixture = safe_fixture(bank.get("fixtures", {}).get(qid, {}))
            run = extra_trial if cell["version"] == "v4r1" else e.trial
            row = run(cell, questions[qid], fixture, chunks, manifest["configuration"])
            row["auto"] = e.measure(row, bank["rubric"][qid])
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
            stream.flush()
            if n % 12 == 0:
                print(n, "kayıt", flush=True)
    e.write(folder / "summary.json", e.report(folder))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-final", action="store_true", required=True)
    parser.parse_args()
    if any(e.RUNS.glob("final48-*")):
        raise ValueError("Bağımsız koşu mevcut.")
    bank, questions = e.load_split("final")
    chunks = retrieval._current()
    if e.guides.digest(bank) != BANK_HASH or bank["source_version"] not in {c["source_version"] for c in chunks}:
        raise ValueError("Bağımsız veri veya kaynak sürümü değişmiş.")
    manifest = freeze(chunks)
    folder = e.RUNS / ("final48-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    folder.mkdir()
    print(folder.name, flush=True)
    collect(folder, manifest, bank, questions, chunks)


if __name__ == "__main__":
    main()
