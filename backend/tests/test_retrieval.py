"""Gerçek izin dosyasına dokunmadan FAISS ve yayın sınırını sına."""

import json
from datetime import datetime, timedelta, timezone

import faiss
import numpy as np
import pytest

from app import e5, guide_batch as batch, guides
from app.retrieval import LocalSearch, SearchError


class Encoder:
    def __init__(self):
        self.identity = dict(dimension=2, revision="test")
        self.calls = []

    def encode(self, texts):
        self.calls.append(texts)
        return [[3, 4] if "robot" in t else [-6, -8] for t in texts]


@pytest.fixture
def engine(tmp_path, monkeypatch):
    doc = dict(id="X1", title="Robotik", body="Örnek robot kolu tasarımı.",
               area="Örnek", category="Örnek", levels=[], version=1, item=None, term=None,
               ror="test", university="Örnek", checked="2025-01-01", source_version="test",
               sources=[dict(ref="X", url="https://example.invalid", section="Örnek")],
               source_sha256="a" * 64, validity="link_only", verification="pending",
               permissions=dict(index=False, rag=False, send=False))
    drafts = [doc, dict(doc, id="X2", title="Yemek", body="Makarna pişirme yöntemleri.")]
    monkeypatch.setattr(batch, "FILE", tmp_path / "decision.json")
    monkeypatch.setattr(batch, "REVIEWED", guides.digest(drafts))
    monkeypatch.setattr(batch, "CANDIDATES", ("X1", "X2"))
    monkeypatch.setattr(guides, "load_drafts", lambda: drafts)
    batch.approve(guides.digest(batch.plan(drafts)), "sentetik")
    return LocalSearch(tmp_path / "index", Encoder())


def test_mapping_prefixes_and_scores(engine):
    assert engine.build()["vectors"] == 2
    assert engine.model.calls[0][0] == "passage: Robotik\nÖrnek robot kolu tasarımı."
    hit, = engine.search("  robot ", top_k=1)
    assert engine.model.calls[-1] == ["query: robot"]
    assert hit["score"] == pytest.approx(1)
    assert hit["document_id"] == "X1" and hit["university"] == "Örnek"
    assert hit["sources"][0]["url"] == "https://example.invalid"
    index = faiss.read_index(str(engine.directory / "guides.faiss"))
    assert np.allclose(index.reconstruct(0), [0.6, 0.8])
    assert len(engine.search("robot", 99, -1)) == 2
    assert engine.search(" ") == []


def test_threshold(engine, monkeypatch):
    engine.build()
    monkeypatch.setattr(engine.model, "encode", lambda texts: [[-4, 3]])
    assert engine.search("ilgisiz") == []


def test_repeat_and_order(engine, monkeypatch):
    engine.build()
    path = engine.directory / "manifest.json"
    original = path.read_bytes()
    rows = json.loads(original)["rows"]
    chunks = batch.load_chunks()
    assert [r["chunk_id"] for r in rows] == [c["chunk_id"] for c in chunks]
    monkeypatch.setattr(batch, "load_chunks", lambda: chunks[::-1])
    engine.build()
    assert original == path.read_bytes()


@pytest.mark.parametrize("k,score", [(0, 0), (True, 0), (1, 1.1), (1, float("nan"))])
def test_invalid_settings(engine, k, score):
    with pytest.raises(ValueError):
        engine.search("robot", k, score)


@pytest.mark.parametrize("action", ["index", "rag", "display", "store", "send"])
def test_closed_permissions(engine, monkeypatch, action):
    engine.build()
    chunks = batch.load_chunks()
    chunks[0]["permissions"][action] = None
    monkeypatch.setattr(batch, "load_chunks", lambda: chunks)
    with pytest.raises(SearchError):
        engine.search("robot")
    with pytest.raises(SearchError):
        engine.build()


@pytest.mark.parametrize("change", ["revoke", "expiry", "source"])
def test_stale_approval(engine, monkeypatch, change):
    engine.build()
    if change == "revoke":
        batch.revoke(batch.load_chunks()[0]["plan_sha256"])
    elif change == "source":
        guides.load_drafts()[0]["body"] += " Değişti."
    else:
        later = datetime.now(timezone.utc) + timedelta(days=91)
        monkeypatch.setattr(batch, "datetime", type("Clock", (datetime,), {"now": lambda tz: later}))
    assert engine.search("robot") == []
    with pytest.raises(SearchError):
        engine.build()


def test_revoke_during_query(engine, monkeypatch):
    engine.build()
    key = batch.load_chunks()[0]["plan_sha256"]

    def revoke(texts):
        batch.revoke(key)
        return [[3, 4]]

    monkeypatch.setattr(engine.model, "encode", revoke)
    with pytest.raises(SearchError, match="sırasında"):
        engine.search("robot")


@pytest.mark.parametrize("field", ["title", "source_version", "model", "duplicate"])
def test_manifest_change(engine, monkeypatch, field):
    engine.build()
    chunks = batch.load_chunks()
    if field == "model":
        engine.model.identity["revision"] = "v2"
    elif field == "duplicate":
        chunks.append(chunks[0])
    else:
        chunks[0][field] = "v2"
    monkeypatch.setattr(batch, "load_chunks", lambda: chunks)
    with pytest.raises(SearchError):
        engine.search("robot")


@pytest.mark.parametrize("file", ["manifest.json", "guides.faiss"])
def test_missing_or_corrupt(engine, file):
    with pytest.raises(SearchError):
        engine.search("robot")
    engine.build()
    (engine.directory / file).write_bytes(b"broken")
    with pytest.raises(SearchError):
        engine.search("robot")


@pytest.mark.parametrize("vector", [[0, 0], [float("nan"), 1], [1]])
def test_bad_vectors(engine, monkeypatch, vector):
    monkeypatch.setattr(engine.model, "encode", lambda texts: [vector] * len(texts))
    with pytest.raises(SearchError):
        engine.build()


def test_missing_model(monkeypatch, tmp_path):
    monkeypatch.setattr(e5, "MODEL", tmp_path)
    with pytest.raises(SearchError, match="eksik"):
        LocalSearch()


@pytest.mark.skipif(not e5.MODEL.exists(), reason="Yerel E5 kurulmamış")
def test_offline_e5_and_faiss(engine):
    model = e5.LocalE5()
    assert model.model.tokenizer.is_fast
    text = "query:" + " a" * (512 - model.tokens("query:"))
    assert model.tokens(text) == 512
    assert model.encode([text]).shape == (1, 384)
    with pytest.raises(SearchError, match="512"):
        model.encode([text + " a"])
    engine.model = model
    assert engine.build()["dimension"] == 384
    for query, expected in [("Robot kolu nasıl tasarlanır?", "X1"), ("How to cook pasta?", "X2")]:
        hit, = engine.search(query, 1, -1)
        assert hit["document_id"] == expected
