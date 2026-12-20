"""Arşiv, izin ve canlı karşılaştırma sınırlarını sentetik kayıtlarla sına."""

import hashlib
import json

import httpx
import pytest

from app import lab
from app.main import app


@pytest.fixture
def sample(monkeypatch, tmp_path):
    monkeypatch.setattr(lab.e, "RUNS", tmp_path)
    chunks = [{"id": "örnek"}]
    monkeypatch.setattr(lab.retrieval, "_current", lambda: chunks)
    config = dict(corpus_sha256=lab.guides.digest(chunks), model="örnek", options={})
    trials, labels = [], {}
    for cell in lab.e.matrix("optimization"):
        trials.append(dict(cell, question="Deneme", raw={"content": "ham", "private": "gizli"},
                           messages=[{"content": "sistem"}, {"content": "girdi"}],
                           context=[], retrieved=None, auto={"expected_mode": "yanıtla"},
                           status="answered", final={"answer": "son"}, private="gizli",
                           metrics=dict(prompt_eval_count=11, eval_count=1, total_ms=20)))
        labels[cell["id"]] = dict(complete=True, scope_error=False, factual_error=False, claims={},
                                  notes="İnceleme", instruction_ok=True, proper_abstention=None)
    files = {"manifest": json.dumps(dict(configuration=config, private="gizli")),
             "rows": "\n".join(map(json.dumps, trials)), "labels": json.dumps(dict(labels=labels))}
    pins = {}
    for name, content in files.items():
        (tmp_path / name).write_bytes(content.encode())
        pins[name] = (name, hashlib.sha256(content.encode()).hexdigest())
    monkeypatch.setitem(lab.ARCHIVES, "optimization", pins)
    return trials


async def call(path, body=None):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test/api/lab/") as client:
        return await client.get(path) if body is None else await client.post(path, json=body)


@pytest.mark.anyio
async def test_only_selected_pair_and_public_fields(sample, monkeypatch):
    monkeypatch.setattr(lab.e, "trial", lambda *args: pytest.fail("Arşiv modeli çağırdı"))
    response = await call("optimization?question_id=O05")
    data = response.json()
    assert response.headers["cache-control"] == "no-store"
    assert len(data["trials"]) == 4 and data["selected"] == "O05"
    assert "gizli" not in response.text and "expected_mode" not in response.text
    assert data["stats"][0]["tokens"] == 216
    assert data["stats"][0]["coverage"]["value"] is None
    assert (await call("optimization?question_id=N05")).status_code == 404
    assert (await call("other")).status_code == 422


@pytest.mark.anyio
@pytest.mark.parametrize("issue", ["missing", "changed", "revoked"])
async def test_archive_fails_closed(sample, tmp_path, monkeypatch, issue):
    if issue == "missing":
        monkeypatch.setattr(lab.e, "RUNS", tmp_path / "eksik")
    elif issue == "changed":
        (tmp_path / "rows").write_text("özel", encoding="utf-8")
    else:
        monkeypatch.setattr(lab.retrieval, "_current", lambda: [])
    result = await call("optimization")
    assert result.status_code == 503
    assert "özel" not in result.text and tmp_path.name not in result.text


def test_failure_abstention_and_coverage_are_separate(sample):
    a, b, c = sample[:3]
    a.update(final=None, status="invalid_response")
    b.update(status="insufficient", review=dict(correct=None, complete=None, proper=True))
    b["auto"]["expected_mode"] = "kaçın"
    c.update(review=dict(correct=False, complete=False, proper=None))
    c["auto"]["source_coverage"] = {"value": 0.5}
    stats = lab.statistics([a, b, c])
    assert stats["errors"] == 1 and stats["abstention"]["value"] == 0.5
    assert stats["proper"]["value"] == 1 and stats["correct"]["denominator"] == 1
    assert stats["coverage"]["value"] == 0
    assert lab.source({"url": "javascript:alert(1)"})["url"] is None


def test_restricted_context_hides_derived_text_but_preserves_measurements(sample):
    hit = dict(chunk_id="removed", text="özel", sources=[], score=0.9)
    row = dict(sample[0], synthetic=False, retrieved=[hit], context=[hit],
               review={"note": "özel"})
    result = lab.detail(row, {"active"})
    assert result["restricted"] and result["metrics"]["total_ms"] == 20
    assert all(result[key] is None for key in ("user", "answer", "raw", "review"))
    assert "özel" not in str(result)
    row["context"] = []
    assert lab.detail(row, {"active"})["answer"] == "son"


@pytest.mark.anyio
async def test_live_pair_does_not_write_or_use_bank(sample, monkeypatch, tmp_path):
    calls = []
    before = {p: p.read_bytes() for p in tmp_path.iterdir()}
    monkeypatch.setattr(lab.e, "configuration", lambda chunks: {"model": "yerel"})

    def trial(cell, question, fixture, chunks, config):
        calls.append((cell["version"], cell["arm"], question, fixture, config["model"]))
        return dict(sample[0], **cell)

    monkeypatch.setattr(lab.e, "trial", trial)
    response = await call("compare", {"question": "Örnek?"})
    assert response.status_code == 200
    assert [t["method"] for t in response.json()["trials"]] == ["v3-standard", "v3-rag"]
    assert calls == [("v3", arm, "Örnek?", {}, "yerel") for arm in ("standard", "rag")]
    assert before == {p: p.read_bytes() for p in tmp_path.iterdir()}
    assert (await call("compare", {"question": " ", "run": "x"})).status_code == 422


@pytest.mark.anyio
async def test_unavailable_live_model_releases_lock(sample, monkeypatch):
    monkeypatch.setattr(lab.e, "configuration", lambda chunks: {})
    monkeypatch.setattr(lab.e, "trial", lambda *args: {"status": "model_unavailable"})
    assert (await call("compare", {"question": "Test?"})).status_code == 503
    assert not lab.advisor.LOCK.locked()
