"""Gerçek karar veya derlem oluşturmadan yerel yayın sınırlarını sınar."""

import hashlib
import json
from datetime import datetime, timedelta, timezone

import pytest

from app import guide_batch as batch, guides
from app.chunking import Settings, chunks, spans


@pytest.fixture
def pilot(monkeypatch, tmp_path):
    doc = {
        "id": "X01", "title": "Örnek yerleşke", "body": "Güzergâhı karşılaştır. İletişim adresini incele.",
        "version": 1, "area": "Genel", "item": None, "levels": [], "term": None,
        "ror": "test", "university": "Örnek", "category": "Kampüs ve öğrenci yaşamı",
        "sources": [{"ref": "X", "url": "https://test.invalid", "section": "Kampüs"}],
        "source_version": "test", "source_sha256": "a" * 64, "checked": "2025-01-01",
        "verification": "pending", "validity": "link_only",
        "permissions": dict(acquire=None, store=None, display=None, index=False, rag=False, send=False),
    }
    drafts = [doc, dict(doc, id="X02", validity="historical", body="Eski çağrı")]
    monkeypatch.setattr(batch, "CANDIDATES", ("X01",))
    monkeypatch.setattr(batch, "REVIEWED", guides.digest(drafts))
    monkeypatch.setattr(batch, "FILE", tmp_path / "test.json")
    monkeypatch.setattr(guides, "load_drafts", lambda: drafts)
    return drafts, guides.digest(batch.plan(drafts))


def test_single_approval_repeat_and_revocation(pilot):
    drafts, key = pilot
    assert batch.load_chunks() == guides.load_corpus() == []
    assert not batch.FILE.exists()
    batch.approve(key, "test")
    saved = batch.FILE.read_bytes()
    doc, = guides.load_corpus()
    chunk, = batch.load_chunks()
    assert chunk["document_id"] == doc["id"] == "X01"
    assert chunk["text"] == drafts[0]["body"]
    assert chunk["sha256"] == hashlib.sha256(chunk["text"].encode()).hexdigest()
    assert chunk["sources"] == drafts[0]["sources"]
    assert chunk["source_permissions"] == drafts[0]["permissions"]
    assert not chunk["source_permissions"]["rag"] and chunk["permissions"]["rag"]
    assert chunk["permissions"]["send"] is False and chunk["plan_sha256"] == key
    assert chunk == chunks(doc)[0]
    batch.approve(key, "test")
    with pytest.raises(ValueError):
        batch.approve(key, "other")
    assert batch.FILE.read_bytes() == saved
    batch.revoke(key)
    revoked = batch.FILE.read_bytes()
    assert json.loads(revoked)["chunks"] == []
    assert not batch.load_chunks() and not guides.load_corpus()
    with pytest.raises(ValueError):
        batch.approve(key, "test")
    batch.revoke(key)
    assert batch.FILE.read_bytes() == revoked


def test_wrong_or_empty_approval(pilot):
    _, key = pilot
    for value, reviewer in [("wrong", "test"), (key, " ")]:
        with pytest.raises(ValueError):
            batch.approve(value, reviewer)
    assert not batch.FILE.exists()


def test_changed_body_and_evaluation_contamination(pilot):
    drafts, key = pilot
    batch.approve(key, "test")
    drafts[0]["body"] = "Değerlendirme sorusu ve cevap anahtarı"
    assert not batch.load_chunks()
    with pytest.raises(ValueError):
        batch.approve(key, "test")
    batch.revoke(key)


def test_changed_settings_invalidate_plan(pilot, monkeypatch):
    _, key = pilot
    batch.approve(key, "test")
    monkeypatch.setattr(batch, "SETTINGS", Settings(192, 48))
    assert not batch.load_chunks()
    with pytest.raises(ValueError):
        batch.approve(key, "test")


@pytest.mark.parametrize("change", ["expired", "future", "forged", "permission", "missing", "reviewer"])
def test_invalid_saved_state(pilot, change):
    _, key = pilot
    batch.approve(key, "test")
    data = json.loads(batch.FILE.read_bytes())
    if change in ("expired", "future"):
        at = datetime.now(timezone.utc) + timedelta(days=-90 if change == "expired" else 1)
        data["decision"]["approved_at"] = at.isoformat()
        data["decision_sha256"] = guides.digest(data["decision"])
    elif change == "reviewer":
        data["decision"]["reviewer"] = "changed"
    elif change == "forged":
        data["chunks"][0]["text"] = "Başka içerik"
    elif change == "permission":
        data["decision"]["proposal"]["permissions"]["index"] = False
        data["decision_sha256"] = guides.digest(data["decision"])
    else:
        del data["decision"]
    batch.FILE.write_text(json.dumps(data), encoding="utf-8")
    assert not batch.load_chunks() and not guides.load_corpus()


def test_failed_write_is_not_published(pilot, monkeypatch):
    _, key = pilot

    def fail(*args):
        raise OSError("Yazılamadı")

    monkeypatch.setattr(batch.os, "link", fail)
    with pytest.raises(OSError):
        batch.approve(key, "test")
    assert not list(batch.FILE.parent.iterdir())


@pytest.mark.parametrize("action", ["acquire", "store", "display", "index", "rag", "send"])
def test_each_action_checked(pilot, action):
    _, key = pilot
    batch.approve(key, "test")
    doc, = guides.load_corpus()
    doc["permissions"][action] = True if action == "send" else None
    with pytest.raises(ValueError):
        chunks(doc)


def test_sentence_overlap_and_offsets(pilot):
    _, key = pilot
    batch.approve(key, "test")
    doc, = guides.load_corpus()
    doc["body"] = "İlk işlem. İkinci ölçüm! Üçüncü görüş? Dördüncü aşama."
    config = Settings(4, 2)
    rows = chunks(doc, config)
    assert [r["text"] for r in rows] == [
        "İlk işlem. İkinci ölçüm!", "İkinci ölçüm! Üçüncü görüş?", "Üçüncü görüş? Dördüncü aşama."]
    assert [r["overlap"] for r in rows] == [0, 2, 2]
    assert all(doc["body"][r["start"]:r["end"]] == r["text"] for r in rows)
    assert rows == chunks(doc, config)
    assert len({r["chunk_id"] for r in rows}) == 3
    assert rows[0]["chunk_id"] != chunks(doc, Settings(4, 0))[0]["chunk_id"]


def test_whole_paragraphs_and_custom_counter():
    text = "İlk. İki.\n\nÜç. Dört."
    config = Settings(11, 0, "test-characters", len)
    assert [text[a:b] for a, b in spans(text, config)] == ["İlk. İki.", "Üç. Dört."]
    assert list(spans(text, Settings())) == [(0, len(text))]


def test_chunking_does_not_mutate_or_drop_turkish_text():
    text = "Prof. Işık öğrencileri yönlendirdi. Şehir içi ulaşımı araştır.\r\n\r\nİletişim adresini teyit et."
    parts = [text[a:b] for a, b in spans(text, Settings(4, 0))]
    assert parts == ["Prof. Işık öğrencileri yönlendirdi.", "Şehir içi ulaşımı araştır.",
                     "İletişim adresini teyit et."]


def test_explicit_group_never_splits_link_guidance(pilot):
    _, key = pilot
    batch.approve(key, "test")
    doc, = guides.load_corpus()
    doc.update(body="Önce kapsamı oku.\n\nSonra istisnayı incele.", keep_together=True)
    assert [r["text"] for r in chunks(doc, Settings(3, 0))] == [doc["body"]]


@pytest.mark.parametrize("category", ["Program", "Burs", "Araştırma"])
def test_terms_and_exceptions_stay_together(pilot, category):
    _, key = pilot
    batch.approve(key, "test")
    doc, = guides.load_corpus()
    doc.update(category=category, validity="current", term="2030 güz",
               body="Yeni adaylar başvurabilir.\n\nÜcret 1.500 TL. Devam edenler muaftır.")
    part, = chunks(doc, Settings(3, 1))
    assert part["oversized"] and part["text"] == doc["body"]
    assert part["term"] == doc["term"] and part["ror"] == doc["ror"]


@pytest.mark.parametrize("size,overlap", [(0, 0), (10, 10), (4, -1), (True, 0)])
def test_invalid_settings(size, overlap):
    with pytest.raises(ValueError):
        Settings(size, overlap)
