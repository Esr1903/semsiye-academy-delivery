"""Geçici karar dosyaları, sentetik kartlar ve yerel FAISS ile kapsam denetimi."""

import json
from datetime import datetime, timedelta, timezone

import pytest

from app import guide_batch as batch, guides
from app.chunking import Settings, chunks
from app.retrieval import LocalSearch, SearchError


class Clock(datetime):
    @classmethod
    def now(cls, tz):
        return cls.instant.astimezone(tz)


class Encoder:
    identity = {"dimension": 2, "revision": "sentetik"}

    def encode(self, texts):
        return [[1, 0] if "Örnek burs" in t else [0, 1] for t in texts]


@pytest.fixture
def review(tmp_path, monkeypatch):
    Clock.instant = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
    monkeypatch.setattr(batch, "datetime", Clock)
    base = dict(id="X0", title="Örnek", body="Örnek yönlendirme.", version=1, area="Genel",
                levels=[], term=None, ror="test", item=None, university="Örnek", category="Akademik profil",
                sources=[dict(ref="X", url="https://test.invalid", section="Örnek")],
                source_version="test", source_sha256="a" * 64, checked="2026-01-01",
                verification="pending", validity="link_only",
                permissions=dict(index=False, rag=False, send=False))
    drafts = [base, dict(base, id="X1", validity="term_unknown", category="Burs"),
              dict(base, id="X2", validity="historical", term="2025 güz", category="Program"),
              dict(base, id="X3", validity="term_specific", term="2027 yeni kayıt", category="Program")]
    data = {
        "X1": dict(category="scholarship", fact="Örnek burs 40 EUR. Yalnız kayıtlı öğrenciler.",
                   advice="Ödeme koşulunu sor."),
        "X2": dict(category="admission", fact="Başvuru sona erdi.", advice="Yeni duyuruyu bekle."),
        "X3": dict(category="tuition", fact="Yeni kayıtta 90 EUR.", advice="Muafiyeti kontrol et."),
    }
    file = tmp_path / "cards.json"
    file.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(batch, "FILE", tmp_path / "base.json")
    monkeypatch.setattr(batch, "CARDS", file)
    monkeypatch.setattr(batch, "CARD_DIGEST", guides.digest(data))
    monkeypatch.setattr(batch, "CANDIDATES", ("X0",))
    monkeypatch.setattr(batch, "REVIEWED", guides.digest(drafts))
    monkeypatch.setattr(guides, "load_drafts", lambda: drafts)
    batch.approve(guides.digest(batch.plan(drafts)), "test")
    proposal, _ = batch.academic_plan(drafts)
    return guides.digest(proposal)


def test_preview_is_not_approval(review):
    assert not batch._file(True).exists()
    assert [d["id"] for d in guides.load_corpus()] == ["X0"]
    for key, reviewer in [(review, " "), ("wrong", "test")]:
        with pytest.raises(ValueError):
            batch.approve(key, reviewer, academic=True)
    assert not batch._file(True).exists()
    with pytest.raises(ValueError):
        batch.approve(review, "test")


def test_independent_approval_repeat_and_revoke(review):
    base = batch.FILE.read_bytes()
    original = batch.load_chunks()
    batch.approve(review, "test", academic=True)
    saved = batch._file(True).read_bytes()
    batch.approve(review, "test", academic=True)
    assert saved == batch._file(True).read_bytes()
    assert len(batch.load_chunks()) == len(guides.load_corpus()) == 4
    batch.revoke(review, academic=True)
    assert batch.load_chunks() == original and batch.FILE.read_bytes() == base
    with pytest.raises(ValueError):
        batch.approve(review, "test", academic=True)


@pytest.mark.parametrize("offset,label", [(1, "Dönem belirsiz"), (2, "Geçmiş başvuru"),
                                          (3, "Döneme özgü tarife")])
def test_atomic_card_with_scope(review, offset, label):
    batch.approve(review, "test", academic=True)
    doc = guides.load_corpus()[offset]
    piece, = chunks(doc, Settings(3, 1))
    assert piece["text"].startswith(label) and piece["checked"] in piece["text"]
    assert piece["term"] is None or piece["term"] in piece["text"]
    assert piece["text"] == doc["body"] and piece["oversized"]
    assert piece["permissions"]["send"] is piece["eligibility"] is False
    assert not piece["source_permissions"]["index"] and not piece["source_permissions"]["rag"]
    assert piece["permissions"]["index"] and piece["permissions"]["rag"]
    for change in [dict(eligibility=True), dict(validity="current"), dict(keep_together=False),
                   dict(permissions=dict(doc["permissions"], send=True))]:
        with pytest.raises(ValueError):
            chunks(dict(doc, **change))


def test_expiry_per_card_and_late_decision(review):
    Clock.instant = datetime(2026, 1, 8, tzinfo=timezone.utc)
    with pytest.raises(ValueError):
        batch.approve(review, "test", academic=True)
    assert not batch._file(True).exists()
    Clock.instant -= timedelta(seconds=1)
    batch.approve(review, "test", academic=True)
    assert len(batch.load_chunks()) == 4
    Clock.instant += timedelta(seconds=1)
    assert [d["id"] for d in guides.load_corpus()] == ["X0", "X2", "X3"]


@pytest.mark.parametrize("change", ["text", "saved", "permission", "broken"])
def test_tamper_closes_only_academic_batch(review, change):
    batch.approve(review, "test", academic=True)
    path = batch._file(True)
    if change == "text":
        data = json.loads(batch.CARDS.read_bytes())
        data["X1"]["fact"] = "Değişti."
        batch.CARDS.write_text(json.dumps(data), encoding="utf-8")
    elif change == "broken":
        path.write_bytes(b"{")
    else:
        data = json.loads(path.read_bytes())
        if change == "saved":
            data["chunks"][0]["eligibility"] = True
        else:
            data["decision"]["proposal"]["permissions"]["send"] = True
            data["decision_sha256"] = guides.digest(data["decision"])
        path.write_text(json.dumps(data), encoding="utf-8")
    assert [c["document_id"] for c in batch.load_chunks()] == ["X0"]


def test_index_invalidated_on_decision_and_expiry(review, tmp_path):
    search = LocalSearch(tmp_path / "index", Encoder())
    search.build()
    batch.approve(review, "test", academic=True)
    with pytest.raises(SearchError):
        search.search("Örnek burs")
    assert search.build()["vectors"] == 4
    hit, = search.search("Örnek burs")
    assert hit["eligibility"] is False and hit["validity"] == "term_unknown"
    assert "40 EUR" in hit["text"] and "kayıtlı" in hit["text"]
    Clock.instant += timedelta(days=7)
    with pytest.raises(SearchError):
        search.search("Örnek burs")
    search.build()
    assert not search.search("Örnek burs")
    batch.revoke(review, academic=True)
    with pytest.raises(SearchError):
        search.search("Örnek burs")
