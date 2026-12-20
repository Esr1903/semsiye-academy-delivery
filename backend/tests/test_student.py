import io

import httpx
import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.main import app
from app.student import settings


def sample():
    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=400)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                             NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page["/Resources"][NameObject("/Font")] = DictionaryObject({NameObject("/F"): font})
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F 12 Tf 20 300 Td (Department: Computing) Tj "
                    b"0 -20 Td (GPA: 3.4/4) Tj 0 -20 Td (GPA: 2.1/4) Tj ET")
    page[NameObject("/Contents")] = stream
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


@pytest.fixture
def clients(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_path", tmp_path / "pilot.sqlite3")
    return [httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                              base_url="http://test/api/student/") for _ in range(2)]


@pytest.mark.anyio
async def test_preview_requires_confirmation(clients):
    async with clients[0] as c:
        assert (await c.post("preview", content=sample())).json() == {"department": "Computing"}
        assert (await c.get("http://test/api/student")).json()["profile"] is None
        data = {"profile": {"department": "Bilgisayar"}, "approved": False}
        assert (await c.put("profile", json=data)).status_code == 422
        data["approved"] = True
        assert (await c.put("profile", json=data)).status_code == 200
        assert (await c.get("http://test/api/student")).json()["profile"]["department"] == "Bilgisayar"
        assert not settings.database_file.exists()


@pytest.mark.anyio
async def test_invalid_cv(clients):
    async with clients[0] as c:
        assert (await c.post("preview", content=b"bad")).status_code == 422
        assert (await c.post("preview", content=b"%PDF-broken")).json() == {}
        assert (await c.post("preview", content=b"x"*2000001)).status_code == 413


@pytest.mark.anyio
async def test_private_plan(clients):
    url = "http://test/api/student"
    async with clients[0] as c, clients[1] as other:
        task = {"kind": "Belge", "title": "Taslak"}
        assert (await c.post("tasks", json=task)).status_code == 403
        await c.get(url)
        row = (await c.post("tasks", json=task)).json()
        task.update(goal="2027-01-01", done=True, title="Dosya")
        await c.post("tasks", json=task)
        assert (await c.get(url)).json()["tasks"][0]["done"]
        assert (await other.get(url)).json()["tasks"] == []
        path = f"tasks/{row['id']}"
        assert (await other.put(path, json=task)).status_code == 404
        assert (await c.put(path, json=task)).status_code == 200
        assert all(t["done"] for t in (await c.get(url)).json()["tasks"])
        assert (await other.delete(path)).status_code == 404
        assert (await c.delete(path)).status_code == 200
        assert len((await c.get(url)).json()["tasks"]) == 1


@pytest.mark.anyio
async def test_profile_boundaries(clients):
    async with clients[0] as c:
        await c.get("http://test/api/student")
        for profile in ({}, {"gpa": "5/4"}, {"gpa": "3/0"}):
            assert (await c.put("profile", json={"approved": True, "profile": profile})).status_code == 422
        assert (await c.put("profile", json={"approved": True, "profile": {"gpa": "3,4/4"}})).status_code == 200
        assert (await c.post("preview", content=sample(), headers={"Content-Type": "text/html"})).status_code == 415
