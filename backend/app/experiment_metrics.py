"""Karşılaştırma kayıtları için otomatik ölçümler ve ayrı insan incelemesi."""

from collections import Counter
from statistics import median
from typing import Literal

from pydantic import BaseModel, ConfigDict


class Review(BaseModel):
    """İnceleyen kişi her doğrulanabilir iddiayı sabit referansa göre işaretler."""

    model_config = ConfigDict(extra="forbid", strict=True)
    correct: bool
    instruction_ok: bool
    proper_abstention: bool | None
    claims: list[Literal["full", "partial", "unsupported", "contradicted"]]
    notes: str


def ratio(n, d):
    return {"numerator": n, "denominator": d, "value": n / d if d else None}


def coverage(required, refs):
    return ratio(len(required.intersection(refs)), len(required))


def measure(row, rubric):
    required = set(rubric["required_sources"])
    sent = {(h["document_id"], s["ref"]) for h in row["context"] for s in h["sources"]}
    final = row["final"]
    automatic = dict(schema_valid=row["schema_valid"], expected_mode=rubric["mode"])
    if row["arm"] == "rag" and row["retrieved"] is not None:
        refs = {s["ref"] for h in row["retrieved"] for s in h["sources"]}
        automatic["fixture_coverage" if row["synthetic"] else "recall_at_k"] = coverage(required, refs)
        automatic["context_coverage"] = coverage(required, {ref for _, ref in sent})
        if final and required and rubric["mode"] != "kaçın":
            cited = {s["ref"] for s in final["sources"]}
            automatic["source_coverage"] = coverage(required, cited)
            automatic["missing_citation"] = not cited
    if row["parsed"]:
        parsed = row["parsed"]
        automatic["raw_abstained"] = parsed["status"] == "insufficient"
        if row["arm"] == "standard":
            automatic["citation_format_ok"] = not parsed["citations"]
        else:
            pairs = [(c["document_id"], ref) for c in parsed["citations"] for ref in c["source_ids"]]
            automatic["reference_validity"] = ratio(sum(p in sent for p in pairs), len(pairs))
            automatic["citation_count"] = len(pairs)
            automatic["advice_length_ok"] = len(parsed["advice"].split()) <= 12
            automatic["citation_format_ok"] = bool(pairs) != automatic["raw_abstained"]
    if final:
        abstained = final["status"] == "insufficient"
        automatic["abstained"] = abstained
        automatic["abstention_matches"] = abstained == (rubric["mode"] == "kaçın")
    return automatic


def applicable(row, key):
    # Önceki pilotun kaydını değiştirmeden atıfsız çekimserliğin paydasını düzelt.
    if key in ("missing_citation", "source_coverage") and row["auto"]["expected_mode"] == "kaçın":
        return False
    return row["auto"].get(key) is not None


def summarize(rows, reviews):
    """Tek küme, sürüm ve kol için paydalar. Eksik ölçüm sıfıra çevrilmez."""
    done = [r for r in rows if r["final"]]
    scored = [(r, Review.model_validate(reviews[r["id"]])) for r in done
              if reviews.get(r["id"]) is not None]
    labels = Counter(label for _, review in scored for label in review.claims)
    bad = {"unsupported", "contradicted"}
    result = dict(attempts=len(rows), completed=len(done), statuses=dict(Counter(r["status"] for r in rows)),
                  reviewed=len(scored), pending=len(done) - len(scored),
                  instruction=ratio(sum(v.instruction_ok for _, v in scored), len(scored)),
                  support=ratio(labels["full"], sum(labels.values())), claims=dict(labels),
                  hallucination=ratio(sum(bool(bad.intersection(v.claims)) for _, v in scored), len(scored)))
    for avoid, name in [(True, "unanswerable"), (False, "answerable")]:
        group = [(r, v) for r, v in scored if (r["auto"]["expected_mode"] == "kaçın") == avoid]
        result[name + "_accuracy"] = ratio(sum(v.correct for _, v in group), len(group))
        if avoid:
            judged = [(r, v) for r, v in group if v.proper_abstention is not None]
            result["proper_abstention"] = ratio(sum(r["auto"]["abstained"] and v.proper_abstention
                                                     for r, v in judged), len(judged))
    answerable = [r for r in done if r["auto"]["expected_mode"] != "kaçın"]
    result["unnecessary_abstention"] = ratio(sum(r["auto"]["abstained"] for r in answerable),
                                             len(answerable))
    for key in ("schema_valid", "advice_length_ok", "citation_format_ok",
                "abstention_matches", "missing_citation"):
        flags = [r["auto"][key] for r in rows if applicable(r, key)]
        result[key] = ratio(sum(flags), len(flags))
    for key in ("reference_validity", "source_coverage", "context_coverage", "recall_at_k", "fixture_coverage"):
        values = [r["auto"][key] for r in rows if applicable(r, key)]
        if key == "reference_validity":
            result[key] = ratio(sum(v["numerator"] for v in values), sum(v["denominator"] for v in values))
        else:
            scores = [v["value"] for v in values if v["value"] is not None]
            result[key] = ratio(sum(scores), len(scores))
    for key in ("retrieval_ms", "generation_ms", "total_ms", "prompt_eval_count", "eval_count"):
        vals = [r["metrics"][key] for r in rows if key in r["metrics"]]
        result[key] = dict(n=len(vals), median=median(vals) if vals else None, total=sum(vals) if vals else None)
    return result
