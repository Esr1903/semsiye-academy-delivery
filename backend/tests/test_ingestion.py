"""Çevrimdışı prova ve sentetik aktarım sınamaları."""

import sqlite3
from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from app import database, repository
from app.ingestion import Candidate, dry_run, write_synthetic

NOW = datetime.fromisoformat("2025-01-01T00:00:00Z")
URL = "https://catalog.example.invalid/entity"
BASE = (URL, "test-v1", "kimlik", True)
COUNTRY = Candidate("country", "ZZ", "Örnek Ülke", *BASE)
CITY = Candidate("city", "test", "Deneme", *BASE, "ZZ")
UNI = Candidate("university", "test-u", "Örnek Kurum", *BASE, "ZZ")
DOMAIN = Candidate("domain", "u.invalid", "u.invalid", *BASE, "test-u")
EXT = Candidate("external", "Q999999991", "Q999999991", *BASE, "test-u", "wikidata")
OTHER = replace(EXT, provider="openalex", key="I999999991", value="I999999991")
BATCH = (COUNTRY, CITY, UNI, DOMAIN, EXT, OTHER)


@pytest.fixture
def path(tmp_path):
    path = tmp_path / "trial.sqlite3"
    database.initialize_database(path)
    with database.transaction(path) as db:
        source = repository.add_source(db, url=URL, title="Test", publisher="Test",
                                       kind="test", authority="synthetic")
        repository.add_version(db, source=source, revision="test-v1",
                               checked_at=NOW.isoformat(), file_format="json")
    return path


def grant(path, skip=None):
    with database.transaction(path) as db:
        for item in BATCH:
            for field in item.fields:
                for action in ("acquire", "store", "display"):
                    if action == "display" and field not in ("name", "code", "domain"):
                        continue
                    if (item, field, action) != skip:
                        repository.add_usage_decision(
                            db, 1, action, state="allowed", scope="content",
                            content_key=item.scope(field), reviewer_ref="test",
                            basis="sentetik", decided_at=NOW,
                        )


def check(path, items=BATCH):
    return [r.status for r in dry_run(path, items, origin="synthetic", at=NOW)]


def test_read_only(path):
    grant(path)
    before = path.read_bytes()
    assert check(path) == ["READY"] * len(BATCH)
    assert path.read_bytes() == before
    with database.read_snapshot(path) as db, pytest.raises(sqlite3.OperationalError):
        db.execute("DELETE FROM Records")


@pytest.mark.parametrize("action", ["acquire", "store", "display"])
def test_missing_field_permission(path, action):
    assert check(path) == ["APPROVAL_REQUIRED"] * len(BATCH)
    grant(path, (COUNTRY, "code", action))
    assert check(path) == ["BLOCKED"] * len(BATCH)
    with pytest.raises(ValueError):
        write_synthetic(path, BATCH, at=NOW)


def test_identity_and_dependency(path):
    grant(path)
    items = (replace(COUNTRY, confirmed=False), UNI)
    assert check(path, items) == ["BLOCKED", "BLOCKED"]
    with pytest.raises(ValueError):
        write_synthetic(path, items, at=NOW)
    assert check(path, (UNI,)) == ["BLOCKED"]


def test_repeat_and_provenance(path):
    grant(path)
    write_synthetic(path, BATCH + (COUNTRY,), at=NOW)
    assert check(path) == ["DUPLICATE"] * len(BATCH)
    write_synthetic(path, BATCH, at=NOW)
    with database.read_snapshot(path) as db:
        assert db.execute("SELECT count(*) FROM Records").fetchone()[0] == 4
        assert db.execute("SELECT count(*) FROM Evidence").fetchone()[0] == 9
        e, = repository.field_evidence(db, 1, "name")
        assert (e["url"], e["revision"], e["scope"]) == (URL, "test-v1", COUNTRY.scope("name"))
        assert e["valid_until"] is e["valid_from"] is e["reviewed_at"] is None
        assert e["status"] == "pending"
        assert {tuple(r) for r in db.execute("SELECT provider,version FROM ExternalIds")} == {
            ("wikidata", 1), ("openalex", 1)}
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_provider_mismatch(path):
    grant(path)
    assert check(path, (COUNTRY, UNI, replace(EXT, provider="openalex")))[-1] == "BLOCKED"
    write_synthetic(path, BATCH, at=NOW)
    changed = replace(EXT, key="Q999999992", value="Q999999992")
    assert check(path, (COUNTRY, UNI, changed))[-1] == "CONFLICT"


def test_conflicting_names(path):
    grant(path)
    changed = replace(COUNTRY, value="Başka")
    assert check(path, (COUNTRY, changed)) == ["CONFLICT", "CONFLICT"]
    write_synthetic(path, BATCH, at=NOW)
    assert check(path, (changed,)) == ["CONFLICT"]
    with pytest.raises(ValueError):
        write_synthetic(path, (changed,), at=NOW)


def test_rollback_after_insert(path, monkeypatch):
    grant(path)
    def fail(db):
        assert db.execute("SELECT count(*) FROM ExternalIds").fetchone()[0] == 2
        raise sqlite3.IntegrityError("sentetik hata")
    monkeypatch.setattr(database, "_check_records", fail)
    with pytest.raises(sqlite3.IntegrityError, match="sentetik hata"):
        write_synthetic(path, BATCH, at=NOW)
    with database.read_snapshot(path) as db:
        for table in ("Records", "Evidence", "ExternalIds"):
            assert not db.execute(f"SELECT 1 FROM {table}").fetchone()


def test_stale_source(path):
    grant(path)
    assert dry_run(path, [COUNTRY], at=NOW + timedelta(days=365))[0].status == "BLOCKED"
    old = replace(COUNTRY, inspected_on="2023-01-01")
    assert check(path, [old]) == ["BLOCKED"]


def test_revoked_before_write(path):
    grant(path)
    assert check(path)[0] == "READY"
    with database.transaction(path) as db:
        repository.add_usage_decision(db, 1, "store", scope="version", state="denied",
                                      reviewer_ref="test", basis="geri alma", decided_at=NOW)
    with pytest.raises(ValueError):
        write_synthetic(path, BATCH, at=NOW)
    assert check(path) == ["BLOCKED"] * len(BATCH)


def test_development_path_guard(path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "database_path", path)
    grant(path)
    with pytest.raises(ValueError, match="Geliştirme"):
        write_synthetic(path, BATCH, at=NOW)
