"""Yalnız sentetik belge, dizin ve fırsat girdileriyle sınır kontrolleri."""

import json
from datetime import date

import pytest

from app import guides

DAY = date(2026, 2, 2)
ROR = "014weej12"  # Uygulamanın pilot anahtarı. Kurum ve kaynak içeriği sentetik.
INSTITUTIONS = {ROR: ({"name": "Örnek", "locations": [{"country": "TR"}]},)}


@pytest.fixture
def sample():
    source = {
        "version": "test", "checked": DAY.isoformat(), "policy": "links_and_factual_notes",
        "index": False, "send": False, "rag": False,
        "sources": {
            "M01": {"url": "https://test.metu.edu.tr/demo", "section": "Örnek"},
            "M02": {"url": "https://test.metu.edu.tr/info", "section": "Ek bilgi"},
        },
        "campus": {ROR: {"Adres": "M02"}},
        "items": [{
            "id": "demo", "title": "Örnek burs", "type": "Burs", "area": "Genel",
            "ror": ROR, "source": "M01", "topics": [], "levels": ["Lisans"],
            "notes": [{"refs": ["M01", "M02"], "term": None, "text": "Örnek tutar"}],
        }],
    }
    raw = {
        "collection": "student-guide-drafts", "version": 1, "source_version": "test",
        "source_sha256": guides.digest(source), "checked": DAY.isoformat(),
        "documents": [{"id": "G01", "title": "Örnek rehber", "ror": ROR, "levels": ["Lisans"],
                       "item": "demo", "term": None, "refs": ["M01", "M02"], "body": "Başvuru  örneği"}],
    }
    return raw, source


def check(sample):
    raw, source = sample
    return guides.validate_drafts(raw, source, INSTITUTIONS, DAY)


def test_draft_metadata(sample):
    doc, = check(sample)
    assert doc["university"] == "Örnek" and doc["category"] == "Burs"
    assert doc["verification"] == "pending" and doc["validity"] == "term_unknown"
    assert doc["permissions"] == dict.fromkeys(("acquire", "display", "store")) | {
        "index": False, "send": False, "rag": False}
    assert [s["section"] for s in doc["sources"]] == ["Örnek", "Ek bilgi"]


@pytest.mark.parametrize("change", [
    {"id": ""}, {"title": " "}, {"body": "\t"}, {"ror": "02kkvpp62"}, {"item": "unknown"},
    {"refs": []}, {"refs": ["M01"]}, {"refs": ["M01", "M02", "M02"]}, {"term": "2027 güz"},
    {"levels": ["Doktora"]}, {"permissions": {"rag": True}}, {"expected": "değerlendirme cevabı"},
])
def test_bad_document(sample, change):
    sample[0]["documents"][0].update(change)
    with pytest.raises(ValueError):
        check(sample)


@pytest.mark.parametrize("change", [{"body": "Yeni içerik"}, {"id": "G02", "body": " BAŞVURU örneği "}])
def test_duplicate_id_or_normalized_body(sample, change):
    docs = sample[0]["documents"]
    docs.append(docs[0] | change)
    with pytest.raises(ValueError, match="Yinelenen"):
        check(sample)


@pytest.mark.parametrize("action,value", [("rag", True), ("send", None), ("index", 0)])
def test_changed_or_ambiguous_permission(sample, action, value):
    raw, source = sample
    source[action] = value
    raw["source_sha256"] = guides.digest(source)
    with pytest.raises(ValueError, match="izin"):
        check(sample)


def test_source_change_without_version_bump(sample):
    sample[1]["items"][0]["notes"][0]["text"] = "Değişti"
    with pytest.raises(ValueError, match="sürümü"):
        check(sample)


@pytest.mark.parametrize("change", [
    {"url": "https://test.metu.edu.tr.invalid/page"}, {"section": " "}, {"url": ""},
])
def test_invalid_source(sample, change):
    raw, source = sample
    source["sources"]["M02"].update(change)
    raw["source_sha256"] = guides.digest(source)
    with pytest.raises(ValueError):
        check(sample)


def test_future_check(sample):
    raw, source = sample
    raw["checked"] = source["checked"] = "2026-02-03"
    raw["source_sha256"] = guides.digest(source)
    with pytest.raises(ValueError):
        check(sample)


def test_isolation_and_closed_corpus(sample, monkeypatch, tmp_path):
    raw, source = sample
    draft = tmp_path / "drafts.json"
    manifest = tmp_path / "sources.json"
    exam = tmp_path / "final.json"
    draft.write_text(json.dumps(raw), encoding="utf8")
    manifest.write_text(json.dumps(source), encoding="utf8")
    exam.write_text('{"questions": [], "rubric": {}}', encoding="utf8")
    monkeypatch.setattr(guides, "DRAFTS", draft)
    monkeypatch.setattr(guides.opportunities, "FILE", manifest)
    monkeypatch.setattr(guides.catalog, "directory", lambda: INSTITUTIONS)
    assert len(guides.load_drafts()) == 1
    assert guides.load_corpus() == []
    monkeypatch.setattr(guides, "DRAFTS", exam)
    with pytest.raises(ValueError):
        guides.load_drafts()


def test_duplicate_json_keys():
    with pytest.raises(ValueError, match="Yinelenen"):
        json.loads('{"rag":false, "rag":true}', object_pairs_hook=guides._unique_keys)


@pytest.mark.parametrize("action", ["index", "store", "rag", "display", "acquire"])
def test_no_permission_inheritance(monkeypatch, action):
    permissions = dict.fromkeys(guides.ACTIONS, True)
    permissions["send"] = False
    row = {"verification": "verified", "validity": "current", "permissions": permissions}
    monkeypatch.setattr(guides, "load_drafts", lambda: [row])
    assert guides.load_corpus() == [row]
    permissions[action] = None
    assert guides.load_corpus() == []
