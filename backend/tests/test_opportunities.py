from datetime import date

import httpx
import pytest

from app import opportunities as api
from app.main import app

KEY = "014weej12"


def test_display_only_review():
    row = dict(id="tum-prep", notes=[{}], source={"ref": "T32"}, term="2027 yaz", status="Kapandı")
    api.supplement(row, date(2026, 12, 19))
    assert len(row["notes"]) == 1
    api.supplement(row, api.DISPLAY_CHECK)
    assert row["notes"][-1]["label"] == "Geçmiş başvuru"
    for override in ({"notes": []}, {"term": "2028"}, {"source": {"ref": "M17"}}):
        other = {**row, "notes": [{}], **override}
        api.supplement(other, api.DISPLAY_CHECK)
        assert len(other["notes"]) <= 1


def test_missing_install(tmp_path):
    from app.preflight import missing
    files = set(missing(tmp_path))
    assert {"frontend/package.json", "indexes/guides/guides.faiss", "backend/requirements.txt"} <= files
TODAY = date(2026, 5, 2)


@pytest.fixture
def data():
    return {"version": "test", "checked": "2026-05-01", "policy": "links_only",
            "sources": {"M00": {"url": "https://test.metu.edu.tr/demo", "section": "Test"}},
            "campus": {KEY: {"Test": "M00"}},
            "items": [{"id": "test", "type": "Program", "title": "Demo", "source": "M00",
                       "ror": KEY, "levels": ["Lisans"], "area": "Test",
                       "topics": [["Demo", "M00"]], "term": "2026",
                       "window": {"source": "M00", "start": "2026-05-02", "end": "2026-05-03"}}]}


def project(data):
    return api.project(data, {KEY: ({"name": "Demo", "locations": [{"country": "TR"}]},)}, TODAY)


@pytest.mark.parametrize("day,expected", [
    (1, "Henüz başlamadı"), (2, "Teyit gerekli"), (3, "Teyit gerekli"), (4, "Kapandı"),
])
def test_deadlines(data, day, expected):
    assert api.status(data["items"][0], date(2026, 5, day)) == expected


@pytest.mark.parametrize("url", ["https://tum.de/", "https://metu.edu.tr.invalid", "http://metu.edu.tr"])
def test_source_boundary(data, url):
    data["sources"]["M00"]["url"] = url
    with pytest.raises(ValueError):
        project(data)


def test_duplicate_and_missing_period(data):
    data["items"].append(data["items"][0])
    with pytest.raises(ValueError, match="Yinelenen"):
        project(data)
    data["items"].pop()
    data["items"][0].pop("term")
    with pytest.raises(ValueError, match="Dönem"):
        project(data)


def test_pending_information_not_public(data):
    data["items"][0]["fee"] = 999
    row = project(data)["test"]
    assert "fee" not in row and row["history"] is None
    data["policy"] = "unknown"
    with pytest.raises(ValueError):
        project(data)


def test_notes_are_separate_from_review_and_status(data):
    item = data["items"][0]
    item.pop("term")
    item.pop("window")
    item["notes"] = [{"refs": ["M00"], "text": "Örnek", "term": None}]
    data["pending_review"] = [{"private": "test"}]
    assert project(data)["test"]["notes"] == []
    data["policy"] = "links_and_factual_notes"
    row = project(data)["test"]
    assert row["status"] == "Teyit gerekli"
    assert row["notes"][0]["label"] == "Dönem belirsiz"
    assert "private" not in str(row)
    assert row["notes"][0]["sources"][0]["section"] == "Test"


def test_archive_scope(data):
    data["policy"] = "links_and_factual_notes"
    item = data["items"][0]
    item["notes"] = [{"refs": ["M00"], "text": "Geçmiş koşul", "term": "2026"}]
    assert not project(data)["test"]["notes"]
    item["closed_by"] = "M00"
    assert project(data)["test"]["notes"][0]["label"] == "Geçmiş başvuru"
    item["notes"][0]["term"] = "2025"
    assert not project(data)["test"]["notes"]


@pytest.mark.parametrize("refs,term", [(["T14"], "gelecek"), (["T14", "T04"], None)])
def test_fee_requires_program_and_term(refs, term):
    item = {"notes": [{"refs": refs, "text": "Örnek ücret", "term": term}]}
    assert not api.public_notes(item, "links_and_factual_notes", "Teyit gerekli", str)


def test_missing_note_source(data):
    data["policy"] = "links_and_factual_notes"
    data["items"][0]["notes"] = [{"refs": [], "text": "Örnek", "term": "2026"}]
    with pytest.raises(ValueError, match="kaynağı"):
        project(data)


@pytest.mark.anyio
async def test_routes(monkeypatch, data):
    monkeypatch.setattr(api, "records", lambda: project(data))
    params = dict(ror=KEY, country="Türkiye", type="Program", area="Test",
                  level="Lisans", status="Teyit gerekli")
    url = "/api/opportunities"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        assert (await c.get(url, params=params)).json()["total"] == 1
        for key in params:
            assert (await c.get(url, params=params | {key: "other"})).json()["items"] == []
        assert (await c.get(url + "/test")).json()["topics"][0]["section"] == "Test"
        assert (await c.get(url + "/other")).status_code == 404
        assert (await c.post(url)).status_code == 405
