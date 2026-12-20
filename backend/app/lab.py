"""K8 için iki sabit arşiv ve diske yazılmayan V3 karşılaştırması."""

import csv
import hashlib
import io
import json
from statistics import median
from typing import Literal

from fastapi import APIRouter, HTTPException, Response

from . import advisor, experiment as e, guides, retrieval
from .experiment_metrics import ratio

router = APIRouter(prefix="/lab")

# İstemci dizin veya dosya seçemez. Salt okunur yayın listesine yeni koşu
# eklenmeden önce içerik, kişisel veri ve kaynak hakları yeniden incelenir.
OPT = "optimization-20261217T190951565193Z"
FINAL = "final48-20261218T012102748465Z"
ARCHIVES = {
    "optimization": {
        "manifest": (OPT + "/manifest.json", "69fe8e95762b76d22bf66ab1fe0a7a6b1e4ef8ff2d15474001c2cb0e5b919225"),
        "rows": (OPT + "/trials.jsonl", "ce569829b9093fd6499679d1b3fe5723f077b1b58f7f9cbd42cc333567a9afb4"),
        "key": (OPT + "/ESLESTIRME_ANAHTARI.json", "6e5b1929d4aa6a71657fe326e1d9b5dcc3de2595feee88a36cbec552a6dcd66d"),
        "labels": ("analiz-20261217T190951565193Z/denemeler.csv", "d2ea9ca3d5d2890d4b0ef67e546f8d644bf133ddde56ad22aa3f6ef2bf779905"),
    },
    "final": {
        "manifest": (FINAL + "/manifest.json", "2e9e2a98a7e3ad70f16c373e93ea993c87521784d55b5ddf004d3cbd6549ce71"),
        "rows": (FINAL + "/trials.jsonl", "b02e405302e6f4ed9ded3d7cd49e5920ab74e9ba3a52d595e49d2943db57937c"),
        "labels": ("analiz-final48-20261218T012102748465Z/on-inceleme.json", "1327dd5d56aad91f49e716e035825d400e41758fdd73aba90ab5e3d95ac97ce0"),
    },
}


def trusted(name, digest):
    path = e.RUNS / name
    if path.resolve() != path.absolute() or not path.is_file():
        raise ValueError
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError
    return data.decode("utf-8-sig")


def proposals(files):
    if "key" not in files:
        return json.loads(files["labels"])["labels"]
    ids = json.loads(files["key"])["trials"]
    result = {}
    flags = {"Evet": True, "Hayır": False, "—": None, "Uygulanamaz": None}
    for r in csv.DictReader(io.StringIO(files["labels"]), delimiter=";"):
        result[ids[r["Kod"]]] = dict(
            correct=flags[r["AI doğru"]], instruction_ok=flags[r["AI talimat"]],
            complete=flags[r["Ek inceleme eksiksiz (yanıt beklenen)"]],
            proper_abstention=flags[r["AI yerinde ret"]], notes=r["AI son not"],
            raw_note=r["AI ham not"], support=[r[k] for k in
                ("AI tam", "AI kısmi", "AI desteksiz", "AI çelişkili")])
    return result


def review(row, label):
    if not row["final"]:
        return None
    avoid = row["auto"]["expected_mode"] == "kaçın"
    if "claims" in label:
        claims = list(label["claims"].values())
        complete = row["status"] == "answered" and label["complete"]
        correct = complete and not (label["scope_error"] or label["factual_error"]
                                    or "contradicted" in claims)
        support = [claims.count(k) for k in ("full", "partial", "unsupported", "contradicted")]
    else:
        complete, correct, support = label["complete"], label["correct"], label["support"]
    return dict(correct=None if avoid else correct, complete=None if avoid else complete,
                proper=label["proper_abstention"], instruction=label["instruction_ok"],
                note=label["notes"], raw_note=label.get("raw_note"), support=support)


def statistics(rows):
    completed = [r for r in rows if r["final"]]
    coverage = [r["auto"]["source_coverage"]["value"] for r in completed
                if r["auto"]["expected_mode"] != "kaçın" and r["auto"].get("source_coverage")]
    scores = {}
    for field in ("correct", "complete", "proper"):
        values = [r["review"][field] for r in completed if r["review"][field] is not None]
        scores[field] = ratio(sum(values), len(values))
    return dict(method=method(rows[0]), attempts=len(rows),
                tokens=sum(r["metrics"]["prompt_eval_count"] + r["metrics"]["eval_count"] for r in rows),
                latency=median(r["metrics"]["total_ms"] for r in rows),
                errors=len(rows) - len(completed),
                abstention=ratio(sum(r["status"] == "insufficient" for r in completed), len(completed)),
                coverage=ratio(coverage.count(1), len(coverage)), **scores)


def method(row):
    return row["version"] + "-" + row["arm"]


def fields(data, keys):
    return {key: data.get(key) for key in keys.split()}


def source(s):
    out = fields(s, "ref section url document_id checked term")
    if out["url"] and not out["url"].startswith("https://"):
        out["url"] = None
    return out


def detail(row, allowed=None):
    # Sabit arşivde izni düşen adayın metni ve türetilmiş içeriği açılmaz.
    final = row["final"] or {}
    messages = row["messages"]
    context = [h["chunk_id"] for h in row["context"]]
    hits = []
    hidden = set()
    for h in row["retrieved"] or []:
        hit = dict(fields(h, "chunk_id document_id title text score checked term"),
                   sources=[source(s) for s in h["sources"]])
        if allowed is not None and not row["synthetic"] and h["chunk_id"] not in allowed:
            hidden.add(h["chunk_id"])
            hit.update(title="Gösterim izni güncel değil", text="İçerik gizlendi.",
                       sources=[], checked=None, term=None)
        hits.append(hit)
    restricted = bool(hidden.intersection(context))
    if restricted:
        final = {}
        messages = None
    return dict(fields(row, "status decision schema_valid prompt_sha256 synthetic done_reason"),
                review=None if restricted else row.get("review"),
                method=method(row), restricted=restricted,
                raw=None if restricted else (row["raw"] or {}).get("content"),
                system=messages[0]["content"] if messages else None,
                user=messages[1]["content"] if messages else None,
                answer=final.get("answer"), warnings=final.get("warnings", []),
                follow_up=final.get("follow_up"), sources=[source(s) for s in final.get("sources", [])],
                hits=hits, context=context,
                auto=fields(row.get("auto", {}), "source_coverage reference_validity citation_format_ok"),
                metrics=fields(row["metrics"], "prompt_eval_count eval_count retrieval_ms generation_ms total_ms"))


def metadata(config):
    return fields(config, "model options top_k threshold source_versions corpus_sha256")


def archive(split, question_id):
    files = {key: trusted(*entry) for key, entry in ARCHIVES[split].items()}
    config = json.loads(files["manifest"])["configuration"]
    current = retrieval._current()
    allowed = None
    if guides.digest(current) != config["corpus_sha256"]:
        frozen = {r["chunk_id"]: r["metadata_sha256"] for r in config.get("index", {}).get("rows", [])}
        allowed = {c["chunk_id"] for c in current
                   if frozen.get(c["chunk_id"]) == guides.digest(c)}
        if not allowed:
            raise retrieval.SearchError("corpus")
    labels = proposals(files)
    rows = [json.loads(line) for line in files["rows"].splitlines()]
    if len(rows) != e.SPLITS[split][1] * 4 or {r["id"] for r in rows} != set(labels):
        raise ValueError
    questions, groups = {}, {}
    for r in rows:
        r["review"] = review(r, labels[r["id"]])
        questions[r["question_id"]] = r["question"]
        groups.setdefault(method(r), []).append(r)
    selected = question_id or next(iter(questions))
    if selected not in questions:
        raise HTTPException(404, "Bu aşamada böyle bir soru yok.")
    return dict(metadata(config), run=OPT if split == "optimization" else FINAL,
                stats=[statistics(group) for group in groups.values()],
                questions=questions, selected=selected,
                trials=[detail(r, allowed) for r in rows if r["question_id"] == selected])


@router.get("/{split}")
def inspect(split: Literal["optimization", "final"], response: Response, question_id: str = ""):
    response.headers["Cache-Control"] = "no-store"
    try:
        return archive(split, question_id)
    except retrieval.SearchError:
        raise HTTPException(503, "Rehber izinleri veya kayıtlı veri sürümü doğrulanamadı.") from None
    except (ValueError, OSError, KeyError, TypeError, IndexError):
        raise HTTPException(503, "Deney veya ön inceleme dosyası eksik ya da bütünlük kontrolü başarısız.") from None


@router.post("/compare")
def compare(payload: advisor.Question, response: Response):
    response.headers["Cache-Control"] = "no-store"
    if not advisor.LOCK.acquire(blocking=False):
        raise HTTPException(503, advisor.ERRORS["busy"])
    try:
        chunks = retrieval._current()
        config = e.configuration(chunks)
        trials = []
        for arm in ("standard", "rag"):
            cell = dict(id="live-v3-" + arm, question_id="live", version="v3", arm=arm)
            row = e.trial(cell, payload.question, {}, chunks, config)
            if row["status"] in {"model_missing", "model_unavailable", "timeout"}:
                raise HTTPException(503, advisor.ERRORS[row["status"]])
            trials.append(detail(row))
        retrieval._unchanged(chunks)
        return dict(metadata(config), trials=trials, question=payload.question)
    except (retrieval.SearchError, ValueError, OSError, KeyError, RuntimeError):
        raise HTTPException(503, advisor.ERRORS["search_unavailable"]) from None
    finally:
        advisor.LOCK.release()
