"""V4 R1 · Yalnız 18 optimizasyon sorusunu ayrı bir klasörde çalıştırır."""

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter

from . import advisor, experiment as e, ollama, optimize_rag as original
from . import rag_v4r1 as policy, retrieval, v4r1_facts

PROMPT = original.PROMPT
ATTACHMENTS = ("profile", "input")


def attachments(data):
    # İç içe etiket ve anahtar nesnelerini metne dönüştürme.
    return {k: data[k] for k in ATTACHMENTS if type(data.get(k)) is str}


def messages(question, hits, extra):
    if type(question) is not str:
        raise ValueError("Soru yalnız metin olabilir.")
    return original.messages(question, hits, attachments(extra))


def trial(cell, question, fixture, chunks, config):
    start = perf_counter()
    sources = {k: value for k, value in fixture.items()
               if re.fullmatch(r"S[0-9]+[a-z]", k) and type(value) is str}
    row = dict(cell, question=question, started=datetime.now(timezone.utc).isoformat(),
               model=config["model"], model_digest=config["digest"], parameters=config["options"],
               prompt_sha256=config["v4_prompt"], synthetic=bool(sources),
               retrieved=None, context=[], messages=None, metrics={}, raw=None, parsed=None,
               schema_valid=None, final=None, decision=None, review_status="pending")
    try:
        hits = e.context(row, chunks, sources)
        row["attachments"] = attachments(fixture)
        row["context"], row["compare"] = policy.scope(question, hits, row["attachments"])
        if e.guides.digest(messages("", [], {})) != row["prompt_sha256"]:
            raise ollama.ModelError("prompt_changed")
        row["messages"] = messages(question, row["context"], row["attachments"])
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


def run(stage, baseline):
    if stage != "all" or not re.fullmatch(r"v4-all-[0-9]{8}T[0-9]+Z", baseline):
        raise ValueError("Tam V4 optimizasyon koşusu gerekli.")
    previous = e.RUNS / baseline
    manifest = e.read(previous / "manifest.json")
    chunks = retrieval._current()
    config = e.configuration(chunks)
    bank, questions = e.load_split("optimization")
    digest = e.guides.digest(messages("", [], {}))
    saved = manifest["configuration"]
    schemas = {s.__name__: s.model_json_schema() for s in (policy.Selection, policy.Abstention)}
    if (manifest["split"] != "optimization" or manifest["stage"] != "all"
            or any(saved[k] != v for k, v in config.items())
            or saved["v4_prompt"] != digest or saved["v4_schemas"] != schemas
            or manifest["bank_sha256"] != e.guides.digest(bank)
            or bank["source_version"] not in config["source_versions"]
            or [c["question_id"] for c in manifest["cells"]] != sorted(questions)
            or e.report(previous)["groups"]["v4-rag"]["completed"] != len(questions)):
        raise ValueError("Önceki koşu, soru bankası veya sabit deney koşulları uyuşmuyor.")
    for module in (original, original.rag_v4):
        path = Path(module.__file__)
        if hashlib.sha256(path.read_bytes()).hexdigest() != saved["v4_code"][path.name]:
            raise ValueError("V4 taban kodu değişmiş.")
    config.update(v4_prompt=digest, v4_schemas=schemas, v4_code=saved["v4_code"],
                  revision="v4r1", revision_code={p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                      for p in (Path(__file__), Path(policy.__file__), Path(v4r1_facts.__file__))})
    cells = [dict(id=f"{qid}-v4r1-rag", version="v4r1", question_id=qid, arm="rag")
             for qid in sorted(questions)]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    folder = e.RUNS / f"v4r1-{stage}-{stamp}"
    folder.mkdir(parents=True)
    e.write(folder / "manifest.json", dict(split="optimization", stage=stage, cells=cells,
            configuration=config, baseline=baseline, bank_sha256=e.guides.digest(bank)))
    e.write(folder / "reviews.json", {c["id"]: None for c in cells})
    print(folder.name, flush=True)
    with (folder / "trials.jsonl").open("x", encoding="utf-8") as stream:
        for cell in cells:
            qid = cell["question_id"]
            row = trial(cell, questions[qid], bank.get("fixtures", {}).get(qid, {}), chunks, config)
            row["auto"] = e.measure(row, bank["rubric"][qid])
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
            stream.flush()
            print(qid, row["status"], row["decision"], row["metrics"]["total_ms"], flush=True)
            if row["status"] in {"search_unavailable", "model_missing", "model_unavailable", "prompt_changed"}:
                raise RuntimeError("Kaynak veya model erişim hatası kaydedildi. Koşu durduruldu.")
    e.write(folder / "summary.json", e.report(folder))
    return folder


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True)
    run("all", parser.parse_args().baseline)
