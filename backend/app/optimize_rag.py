"""Ayrı V4 geliştirme koşusu. Yalnız optimizasyon bankasını okur."""

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter

from . import advisor, experiment as e, ollama, rag_v4, retrieval

PROMPT = e.PROJECT_ROOT / "prompts/experiment/v4"
TARGETS = {"O05", "O07", "O09", "O10", "O11", "O12", "O13", "O14", "O15", "O16", "O18"}


def messages(question, hits, extra):
    fields = ("document_id", "university", "ror", "title", "item", "levels", "category",
              "area", "term", "checked", "validity", "text")
    evidence = [dict({k: h[k] for k in fields},
                     source_ids=[s["ref"] for s in h["sources"]]) for h in hits]
    data = json.dumps(dict(question=question, attachments=extra, evidence=evidence,
                           conflict=advisor.conflict(hits)), ensure_ascii=False)
    return [{"role": "system", "content": (PROMPT / "system.md").read_text("utf-8")},
            {"role": "user", "content": (PROMPT / "user.md").read_text("utf-8").replace("{payload}", data)}]


def trial(cell, question, fixture, chunks, config):
    start = perf_counter()
    row = dict(cell, question=question, started=datetime.now(timezone.utc).isoformat(),
               model=config["model"], model_digest=config["digest"], parameters=config["options"],
               prompt_sha256=config["v4_prompt"], synthetic=any(k.startswith("S") for k in fixture),
               retrieved=None, context=[], messages=None, metrics={}, raw=None, parsed=None,
               schema_valid=None, final=None, decision=None, review_status="pending")
    try:
        hits = e.context(row, chunks, fixture)
        row["context"], row["compare"] = rag_v4.scope(question, hits)
        if e.guides.digest(messages("", [], {})) != row["prompt_sha256"]:
            raise ollama.ModelError("prompt_changed")
        extra = {k: v for k, v in fixture.items() if not k.startswith("S")}
        row["messages"] = messages(question, row["context"], extra)
        limited = not row["context"] or advisor.conflict(row["context"])
        schema = rag_v4.Abstention if limited else rag_v4.Selection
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
        row["final"] = rag_v4.verify(row, output)
        retrieval._unchanged(chunks)
        row["status"] = row["final"]["status"]
    except retrieval.SearchError:
        row.update(context=[], retrieved=None, messages=None, raw=None, parsed=None,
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
    if stage not in ("target", "all") or not baseline.startswith("optimization-") or Path(baseline).name != baseline:
        raise ValueError("Optimizasyon koşusu gerekli.")
    chunks = retrieval._current()
    config = e.configuration(chunks)
    e.frozen(e.RUNS / baseline, config)
    bank, questions = e.load_split("optimization")
    if bank["source_version"] not in config["source_versions"]:
        raise ValueError("Kaynak sürümü uyuşmuyor.")
    config.update(v4_prompt=e.guides.digest(messages("", [], {})),
                  v4_schemas={s.__name__: s.model_json_schema() for s in
                              (rag_v4.Selection, rag_v4.Abstention)},
                  v4_code={p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                           for p in (Path(__file__), Path(rag_v4.__file__))})
    cells = [dict(id=f"{qid}-v4-rag", version="v4", question_id=qid, arm="rag")
             for qid in sorted(questions) if stage == "all" or qid in TARGETS]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    folder = e.RUNS / f"v4-{stage}-{stamp}"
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
            if not row["final"]:
                raise RuntimeError("Teknik hata kaydedildi. Koşu durduruldu.")
    e.write(folder / "summary.json", e.report(folder))
    return folder


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("target", "all"))
    parser.add_argument("--baseline", required=True)
    args = parser.parse_args()
    run(args.stage, args.baseline)
