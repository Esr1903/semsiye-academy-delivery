"""Ağ ve gerçek pilot veritabanı kullanılmadan keşif kontrolleri."""

import httpx
import pytest

from app import catalog, database
from app.main import app
from app.ror_catalog import collect, project
from test_publication import DAY, NOW, approve, path, permit, review


def raw():
    return {
        "id": "https://ror.org/0abcdef01", "status": "active", "types": ["other", "education"],
        "names": [{"lang": "en", "types": ["ror_display"], "value": "Example Institute"},
                  {"lang": "tr", "types": ["label"], "value": "Örnek Işık Üniversitesi"},
                  {"lang": None, "types": ["acronym"], "value": "ÖIÜ"}],
        "locations": [{"geonames_id": 11, "geonames_details": {"name": "İlçe", "country_code": "TR"}}],
        "admin": {"last_modified": {"date": "2026-01-01"}},
        "links": [{"type": "website", "value": "javascript:invalid"}],
    }


@pytest.mark.anyio
async def test_program_combination(monkeypatch):
    from app import opportunities
    place = dict(label="Ankara", city="Ankara", country="TR")
    monkeypatch.setattr(catalog, "directory", lambda: {
        k: (dict(id=k, locations=[place]), ["test"]) for k in ("one", "two")})
    monkeypatch.setattr(catalog, "current", lambda rows: {})
    monkeypatch.setattr(opportunities, "records", lambda: {
        "a": dict(type="Program", ror="one", levels=["Lisans"], area="A"),
        "b": dict(type="Program", ror="one", levels=["Doktora"], area="B"),
        "c": dict(type="Burs", ror="two", levels=["Lisans"], area="A")})
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        url = "/api/universities?level=Lisans&country=TR&region=domestic&area="
        assert (await c.get(url+"A")).json()["total"] == 1
        assert (await c.get(url+"B")).json()["total"] == 0


def test_projection():
    item = project(raw())
    assert item["name"] == "Örnek Işık Üniversitesi"
    assert set(item["aliases"]) == {"ÖIÜ", "Example Institute"}
    assert item["id"] == "0abcdef01" and not item["websites"]
    assert item["locations"] == [{"country": "TR", "city": "İlçe", "geonames_id": 11}]


@pytest.mark.parametrize("changes", [
    {"status": "inactive"}, {"status": "withdrawn"}, {"types": ["company"]}, {"locations": []},
])
def test_out_of_scope(changes):
    assert not collect([raw() | changes])


def test_duplicate():
    with pytest.raises(ValueError, match="Yinelenen"):
        collect([raw(), raw()])


@pytest.fixture
async def client(monkeypatch, tmp_path):
    item = project(raw())
    second = item | {"id": "0abcdef02", "name": "Zeta", "aliases": [],
                     "locations": [{"country": "DE", "city": "Nord", "geonames_id": 22},
                                   {"country": "FR", "city": "Sud", "geonames_id": 33}]}
    rows = catalog.prepare([item, second])
    monkeypatch.setattr(catalog, "directory", lambda: rows)
    monkeypatch.setattr(catalog.settings, "database_path", tmp_path / "absent.sqlite3")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c
    assert not catalog.settings.database_file.exists()


@pytest.mark.anyio
@pytest.mark.parametrize("query", ["ORNEK ISIK", "ışık", "ÖIÜ", "example institute", "0abcdef01"])
async def test_alias(client, query):
    response = await client.get("/api/universities", params={"q": query})
    assert response.status_code == 200
    assert [r["id"] for r in response.json()["items"]] == ["0abcdef01"]


@pytest.mark.anyio
async def test_filters_and_pagination(client):
    url = "/api/universities"
    page = (await client.get(url + "?page_size=1&page=2")).json()
    assert page["total"] == 2 and page["items"][0]["name"] == "Zeta"
    assert not (await client.get(url + "?page=3")).json()["items"]
    for query, expected in [("region=domestic&city=ilce", 1), ("country=FR&city=Nord", 0),
                            ("region=abroad&country=DE&city=Nord", 1), ("region=abroad&country=TR", 0),
                            ("verification=observed", 0), ("verification=directory", 2)]:
        assert (await client.get(url + "?" + query)).json()["total"] == expected


@pytest.mark.anyio
async def test_detail_errors_and_read_only(client):
    url = "/api/universities"
    item = (await client.get(url + "/0abcdef01")).json()
    assert item["verification"] == "directory" and item["observations"] == {}
    assert item["ror_url"] == raw()["id"]
    assert (await client.get(url + "/missing")).status_code == 404
    assert (await client.post(url)).status_code == 405
    for query in ("page=0", "page_size=51", "region=other", "verification=unknown"):
        assert (await client.get(url + "?" + query)).status_code == 422


def test_observations_are_field_specific_and_revocable(path):
    with database.transaction(path) as db:
        approve(db)
        review(db, record=2, value="ABC")
        db.execute("UPDATE Records SET state='verified' WHERE id=2")
    item = {"id": "test", "name": "Demo", "aliases": [],
            "locations": [{"city": "ABC", "country": "XX", "geonames_id": 11}]}
    rows = catalog.prepare([item, item | {"id": "other"}])
    before = path.read_bytes()
    actual = catalog.published(rows, path, NOW)
    assert path.read_bytes() == before
    assert set(actual) == {"test"} and set(actual["test"]) == {"city", "name"}
    assert actual["test"]["city"]["url"] == "https://www.demo.invalid/about"
    assert not catalog.published(rows, path, NOW + 366 * DAY)
    rows["test"][0]["locations"][0]["label"] = "DEF"
    rows["test"][0]["locations"][0]["city"] = "DEF"
    assert set(catalog.published(rows, path, NOW)["test"]) == {"name"}
    with database.transaction(path) as db:
        permit(db, 2, "display", "denied", NOW + DAY)
    assert not catalog.published(rows, path, NOW + DAY)
