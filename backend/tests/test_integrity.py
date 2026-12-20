"""Tüm senaryolar izole dosyalarda ve kurgusal kimliklerle çalışır."""

import sqlite3
from contextlib import closing
from datetime import datetime, timedelta

import httpx
import pytest

from app import database as db, repository as repo
from app.config import settings
from app.main import app

NOW = datetime.fromisoformat("2026-05-01T12:00:00Z")
START = "2026-04-01"
URL = "https://source.invalid"


def decision(conn, action="display", state="allowed", start=START, expiry=None):
    conn.execute("""INSERT INTO UsageDecisions(version,action,state,decided_at,expires_at,
                                            scope,reviewer_ref,basis)
                    VALUES (1,?,?,?,?,'version','test','test')""", (action, state, start, expiry))


def seed(conn):
    # Üretim filtrelerini sınamak için yalnız test dosyasında resmî rolü taklit edilir.
    repo.add_source(conn, url=URL, title="Test", publisher="Test", kind="test", authority="official")
    repo.add_version(conn, source=1, revision="test", checked_at=START, file_format="HTML", term="T1")
    conn.execute("INSERT INTO Records VALUES (1,'country','test','real','verified')")
    conn.execute("INSERT INTO Countries VALUES (1,'XX','Test')")
    conn.execute("""INSERT INTO Evidence
        (id,record,field,version,locator,scope,term,status,reviewed_at,reviewer_ref,review_reason,valid_until)
        VALUES
        (1,1,'name',1,'p1','test','T1','verified',?,'test','test','2026-05-01')""", (START,))
    if conn.execute("PRAGMA user_version").fetchone()[0] < 3:
        conn.execute("""INSERT INTO UsageDecisions(version,action,state,decided_at)
                        VALUES (1,'display','allowed',?)""", (START,))
    else:
        decision(conn)


@pytest.fixture
def path(tmp_path):
    target = tmp_path / "isolated.sqlite3"
    assert target != settings.database_file
    return target


@pytest.fixture
def conn(path):
    db.initialize_database(path)
    with db.transaction(path) as connection:
        seed(connection)
        yield connection


def current(conn, at=NOW, term="T1", action="display"):
    return repo.usable_evidence(conn, 1, "name", at=at, term=term, action=action)


@pytest.mark.parametrize("instant,expected", [
    ("2026-03-31T23:59:59Z", False), ("2026-04-01T00:00:00Z", True),
    ("2026-05-01T23:59:59.999999Z", True), ("2026-05-02T03:00:00+03:00", False),
])
def test_bounds(conn, instant, expected):
    assert bool(current(conn, datetime.fromisoformat(instant))) is expected
    assert repo.field_evidence(conn, 1, "name")[0]["status"] == "verified"


def test_unknown_expiry_and_period(conn):
    assert not current(conn, term=None)
    assert not current(conn, term="T2")
    conn.execute("UPDATE Evidence SET term='T2'")
    assert not current(conn, term="T2")
    conn.execute("UPDATE Evidence SET term='T1',valid_until=NULL")
    assert not current(conn)
    assert repo.field_evidence(conn, 1, "name")[0]["valid_until"] is None


def test_wrong_kind_and_field(path):
    db.initialize_database(path)
    with pytest.raises(sqlite3.IntegrityError, match="alanı"):
        with db.transaction(path) as conn:
            seed(conn)
            conn.execute("UPDATE Evidence SET field='homepage'")
            assert not repo.usable_evidence(conn, 1, "homepage", action="display", at=NOW, term="T1")


@pytest.mark.parametrize("purpose", ["acquire", "index", "rag", "store", "send"])
def test_independent_permissions(conn, purpose):
    assert not current(conn, action=purpose)
    decision(conn, purpose)
    assert current(conn, action=purpose)
    assert not current(conn, action="unknown")
    decision(conn, purpose, "denied", start="2026-04-02")
    assert not current(conn, action=purpose)
    assert current(conn)


def test_latest_expired_does_not_restore_old_permission(conn):
    decision(conn, start="2026-04-02", expiry=NOW.isoformat())
    decision(conn, start="2026-06-01")
    assert current(conn)
    assert not current(conn, NOW + timedelta(microseconds=1))
    decision(conn, state="pending", start="2026-04-30")
    assert not current(conn)


@pytest.mark.parametrize("states", [("allowed", "denied"), ("denied", "allowed")])
def test_conflicting_instants(conn, states):
    decision(conn, state=states[0], start="2026-04-20T00:00:00Z")
    decision(conn, state=states[1], start="2026-04-20T03:00:00+03:00")
    assert not current(conn)


def test_preserve_history(conn):
    for sql in ("UPDATE Sources SET url='https://other.invalid'",
                "INSERT OR REPLACE INTO Sources SELECT id,'https://other.invalid',title,publisher,kind,authority FROM Sources",
                "UPDATE UsageDecisions SET state='denied'", "DELETE FROM UsageDecisions",
                "INSERT OR REPLACE INTO UsageDecisions SELECT * FROM UsageDecisions",
                "DELETE FROM SourceVersions"):
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(sql)
    assert repo.field_evidence(conn, 1, "name")[0]["url"] == URL
    assert current(conn)


def snapshot(conn):
    projection = {"UsageDecisions": "id,version,action,state,license,terms_url,decided_at,attribution,expires_at",
                  "Evidence": "id,record,field,version,locator,scope,term,status,reviewed_at,reviewer_ref,review_reason,valid_until"}
    return {t: conn.execute(f"SELECT {projection.get(t, '*')} FROM {t}").fetchall() for t in db.TABLES}


@pytest.mark.parametrize("broken", [False, True])
def test_upgrade_preserves_history(path, tmp_path, monkeypatch, broken):
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.executescript(db.MIGRATIONS[0].read_text(encoding="utf-8"))
        seed(conn)
        before = snapshot(conn)
    if broken:
        script = tmp_path / "broken.sql"
        script.write_text(db.MIGRATIONS[1].read_text(encoding="utf-8") +
                          "\nCREATE TABLE Sources(id INTEGER);", encoding="utf-8")
        with monkeypatch.context() as patch:
            patch.setattr(db, "MIGRATIONS", (db.MIGRATIONS[0], script))
            with pytest.raises(sqlite3.OperationalError, match="already exists"):
                db.initialize_database(path)
        with closing(sqlite3.connect(path)) as conn:
            assert conn.execute("PRAGMA user_version").fetchone() == (1,)
            assert snapshot(conn) == before
    assert db.initialize_database(path) == db.initialize_database(path) == 3
    with closing(sqlite3.connect(path)) as conn:
        assert snapshot(conn) == before
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
        assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)


@pytest.mark.anyio
@pytest.mark.parametrize("old,new", [
    ("published_on TEXT CHECK (published_on IS NULL OR date(published_on) IS NOT NULL),", ""),
    ("REFERENCES Sources(id)", "REFERENCES Records(id)"),
    ("UNIQUE (source, revision)", "UNIQUE (source, id)"),
    ("CHECK (tier = 'basic')", ""),
    ("BEFORE UPDATE ON Sources", "AFTER UPDATE ON Sources"),
])
async def test_drift_same_names_returns_503(path, monkeypatch, old, new):
    sql = "\n".join(p.read_text(encoding="utf-8") for p in db.MIGRATIONS)
    assert old in sql
    with closing(sqlite3.connect(path)) as conn:
        conn.executescript(sql.replace(old, new))
    before = path.read_bytes()
    monkeypatch.setattr(settings, "database_path", path)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/health/database")
    assert response.status_code == 503
    assert response.json() == {"database": "accessible", "schema": "incompatible", "version": 3}
    assert path.read_bytes() == before
