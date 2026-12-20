"""Yalnız geçici dosyalar ve kurgusal kurumlarla ilk yükleme sınamaları."""

import sqlite3
import sys
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from app import database, ingestion, pilot, repository
from app import pilot_import as imp
from app import pilot_verification as pv
from app.config import settings
from app.ingestion import Candidate


def sample():
    for n, code in enumerate(("XX", "ZZ"), 1):
        org = f"uni-{n}"
        domain = f"uni{n}.invalid"
        source = f"https://registry.invalid/{n}"
        args = source, "test", "konum", True
        yield Candidate("country", code, f"Ülke {n}", *args)
        yield Candidate("city", f"yer{n}", f"Kent {n}", *args, code)
        yield Candidate("university", org, f"Kurum {n}", *args, code)
        yield Candidate("domain", domain, domain, *args, org)
        for provider, key in (("ror", f"0abcdef0{n}"), ("openalex", f"I99{n}"),
                              ("wikidata", f"Q99{n}")):
            url = source if provider == "ror" else f"https://{provider}.invalid/{n}"
            yield Candidate("external", key, key, url, "test", "id", True, org, provider)


@pytest.fixture
def case(tmp_path):
    path = tmp_path / "case.sqlite3"
    database.initialize_database(path)
    at = datetime.now(timezone.utc) - timedelta(hours=1)
    items = tuple(replace(c, inspected_on=at.isoformat()) for c in sample())
    return path, items, imp.Approval(imp.digest(items), "test", at)


def test_default_cli(case, monkeypatch, capsys):
    path, items, approval = case
    monkeypatch.setattr(settings, "database_path", path)
    monkeypatch.setattr(pilot, "pilot", lambda: items)
    monkeypatch.setattr(sys, "argv", ["pilot"])
    before = path.read_bytes()
    pilot.main()
    assert approval.plan in capsys.readouterr().out
    assert path.read_bytes() == before
    monkeypatch.setattr(sys, "argv", ["pilot", "--apply", approval.plan])
    with pytest.raises(SystemExit):
        pilot.main()
    assert path.read_bytes() == before


def test_approval(case):
    path, items, approval = case
    for invalid in (None, replace(approval, reviewer=" "), replace(approval, plan=""),
                    replace(approval, decided_at=approval.decided_at + timedelta(days=1))):
        with pytest.raises(ValueError):
            imp.apply_plan(path, items, invalid)
    for changes in ({"value": "Yeni"}, {"revision": "v2"}, {"key": "YY"}):
        with pytest.raises(ValueError):
            imp.apply_plan(path, (replace(items[0], **changes), *items[1:]), approval)
    assert not list(path.parent.glob("*-before-*"))


@pytest.mark.parametrize("mode", ["missing", "denied", "expired", "conflict"])
@pytest.mark.parametrize("action", ["acquire", "store"])
def test_permissions(case, monkeypatch, mode, action):
    path, items, approval = case
    add = repository.add_usage_decision

    def alter(db, version, op, **kw):
        if op == action and kw["content_key"] == items[0].scope("name"):
            if mode == "missing":
                return
            if mode == "denied":
                kw["state"] = "denied"
            if mode == "expired":
                kw["expires_at"] = approval.decided_at + timedelta(minutes=1)
            if mode == "conflict":
                add(db, version, op, scope="version", state="denied", basis="test",
                    reviewer_ref="test", decided_at=approval.decided_at)
        add(db, version, op, **kw)

    monkeypatch.setattr(repository, "add_usage_decision", alter)
    with pytest.raises(ValueError):
        imp.apply_plan(*case)
    with database.read_snapshot(path) as db:
        assert not any(imp._counts(db).values())


def test_backup_failure(case, monkeypatch):
    path, _, _ = case
    def fail(*args):
        raise OSError("yedek")
    monkeypatch.setattr(imp, "_backup", fail)
    with pytest.raises(OSError):
        imp.apply_plan(*case)
    with database.read_snapshot(path) as db:
        assert not any(imp._counts(db).values())


def test_invalid_backup(case, monkeypatch):
    path, _, _ = case
    read = database.read_snapshot

    def damage_backup(target):
        if target != path:
            with sqlite3.connect(target) as copy:
                copy.execute("PRAGMA user_version=0")
            copy.close()
        return read(target)

    monkeypatch.setattr(database, "read_snapshot", damage_backup)
    with pytest.raises(database.SchemaError):
        imp.apply_plan(*case)
    with read(path) as db:
        assert not any(imp._counts(db).values())


def test_explicit_command_and_later_denial(case, monkeypatch):
    path, items, approval = case
    monkeypatch.setattr(settings, "database_path", path)
    monkeypatch.setattr(pilot, "pilot", lambda: items)
    monkeypatch.setattr(sys, "argv", ["pilot", "--apply", approval.plan, "--reviewer",
                                    approval.reviewer, "--decided-at", approval.decided_at.isoformat()])
    pilot.main()
    with database.transaction(path) as db:
        repository.add_usage_decision(db, 1, "store", scope="version", state="denied",
                                      reviewer_ref="test", basis="iptal",
                                      decided_at=datetime.now(timezone.utc))
    before = path.read_bytes()
    with pytest.raises(ValueError):
        pilot.main()
    assert path.read_bytes() == before


def test_commit_repeat_history(case):
    path, items, approval = case
    backup = imp.apply_plan(*case)
    with database.read_snapshot(backup) as copy:
        assert not any(imp._counts(copy).values())
    with database.read_snapshot(path) as db:
        assert imp._counts(db) == imp.TARGET
        assert sum(imp.TARGET.values()) == 110
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert db.execute("SELECT count(*) FROM Records WHERE state='pending'").fetchone()[0] == 8
        assert db.execute("SELECT count(*) FROM ExternalIds x JOIN Universities u ON x.record=u.id"
                          ).fetchone()[0] == 6
        now = datetime.now(timezone.utc)
        assert not repository.observed_information(db, 1, "name", at=now)
        assert not repository.usable_evidence(db, 1, "name", at=now, action="display")
        assert not db.execute("SELECT 1 FROM UsageDecisions WHERE action IN ('index','send','rag')"
                              ).fetchone()
        assert len(list(imp.matrix(items))) == 144
    before = path.read_bytes()
    assert imp.apply_plan(*case) is None
    assert path.read_bytes() == before
    assert len(list(path.parent.glob("*-before-*"))) == 1


def test_existing_conflict(case):
    path, _, _ = case
    imp.apply_plan(*case)
    with database.transaction(path) as db:
        db.execute("UPDATE Countries SET name='Farklı' WHERE code='XX'")
    before = path.read_bytes()
    with pytest.raises(ValueError):
        imp.apply_plan(*case)
    assert path.read_bytes() == before


def test_midway_failure(case, monkeypatch):
    path, _, _ = case
    insert = ingestion._insert

    def stop(db, result, *args, **kwargs):
        if result.item.kind == "domain":
            assert imp._counts(db)["Records"] == 3
            raise sqlite3.IntegrityError("sentetik")
        return insert(db, result, *args, **kwargs)

    monkeypatch.setattr(ingestion, "_insert", stop)
    with pytest.raises(sqlite3.IntegrityError, match="sentetik"):
        imp.apply_plan(*case)
    with database.read_snapshot(path) as db:
        assert not any(imp._counts(db).values())


@pytest.fixture
def verification(case):
    path, items, original = case
    imp.apply_plan(*case)
    checks = []
    for c in items:
        host = "uni1.invalid" if c.url.endswith("/1") else "uni2.invalid"
        source = pv.Source("test", f"https://{host}/about", original.decided_at.isoformat(),
                           "v1", f"https://{host}/terms", "test")
        for field, value in c.fields.items():
            if field in ingestion.VISIBLE:
                checks.append(pv.Check(c.scope(field), value, source, field, "test"))
    approved = imp.Approval(pv.digest(items, checks), "test", original.decided_at + timedelta(minutes=1))
    return path, items, checks, approved, "test-ref"


def test_verification_observations_and_repeat(verification):
    path, items, checks, approval, ref = verification
    backup, results = pv.verify(*verification)
    with database.read_snapshot(backup) as db:
        assert imp._counts(db) == imp.TARGET
    assert len(results) == 10
    for check, result in zip(checks, results):
        days = 180 if check.key.startswith("domain:") else 365
        assert result["next_review_at"] == approval.decided_at + timedelta(days=days)
        assert result["url"] == check.source.url
        assert result["status"] == "Son doğrulamada gözlendi"
    with database.read_snapshot(path) as db:
        assert db.execute("SELECT count(*) FROM Evidence WHERE status='pending'").fetchone()[0] == 18
        assert not db.execute("SELECT 1 FROM Evidence WHERE valid_until IS NOT NULL").fetchone()
        assert db.execute("SELECT count(*) FROM UsageDecisions WHERE scope='field'").fetchone()[0] == 30
        assert not db.execute("SELECT 1 FROM UsageDecisions WHERE action IN ('index','send','rag')").fetchone()
    before = path.read_bytes()
    assert pv.verify(*verification) == (None, results)
    with pytest.raises(ValueError):
        pv.verify(path, items, checks, approval, ref + "-changed")
    assert before == path.read_bytes()


def test_verification_requires_exact_approval(verification):
    path, items, checks, approval, ref = verification
    before = path.read_bytes()
    with pytest.raises(ValueError):
        pv.verify(path, items, checks, None, ref)
    with pytest.raises(ValueError):
        pv.verify(path, items, checks, approval, " ")
    changed = [checks[0]._replace(locator="changed"), *checks[1:]]
    with pytest.raises(ValueError):
        pv.verify(path, items, changed, approval, ref)
    incomplete = checks[:-1]
    with pytest.raises(ValueError):
        pv.verify(path, items, incomplete, replace(approval, plan=pv.digest(items, incomplete)), ref)
    assert before == path.read_bytes()


def test_verification_cli_cancel(verification, monkeypatch):
    path, items, checks, approval, ref = verification
    monkeypatch.setattr(settings, "database_path", path)
    monkeypatch.setattr(pv, "pilot", lambda: items)
    monkeypatch.setattr(pv, "CHECKS", checks)
    monkeypatch.setattr(sys, "argv", ["pilot_verification", "--apply", approval.plan,
                                    "--reviewer", approval.reviewer, "--rights-ref", ref,
                                    "--decided-at", approval.decided_at.isoformat()])
    before = path.read_bytes()
    monkeypatch.setattr("builtins.input", lambda _: "")
    with pytest.raises(SystemExit):
        pv.main()
    assert before == path.read_bytes()
    monkeypatch.setattr("builtins.input", lambda _: "ONAY")
    pv.main()
    with database.read_snapshot(path) as db:
        assert db.execute("SELECT count(*) FROM Records WHERE state='verified'").fetchone()[0] == 8


@pytest.mark.parametrize("sql", [
    "UPDATE Cities SET country=5 WHERE id=2",
    "UPDATE Universities SET country=5 WHERE id=3",
    "UPDATE UniversityDomains SET university=7 WHERE id=4",
    "UPDATE ExternalIds SET record=7 WHERE record=3",
    "UPDATE Evidence SET observed_value='?' WHERE field='place_key'",
])
def test_verification_checks_relationships(verification, sql):
    path = verification[0]
    with database.transaction(path) as db:
        db.execute(sql)
    before = path.read_bytes()
    with pytest.raises(ValueError):
        pv.verify(*verification)
    assert before == path.read_bytes()


def test_denial_on_last_field_rolls_back_all(verification, monkeypatch):
    path = verification[0]
    before = path.read_bytes()
    add = repository.add_usage_decision

    def deny(db, version, action, **kw):
        if kw["record"] == 8 and action == "display":
            kw["state"] = "denied"
        return add(db, version, action, **kw)

    monkeypatch.setattr(repository, "add_usage_decision", deny)
    with pytest.raises(ValueError, match="İzin matrisi"):
        pv.verify(*verification)
    assert before == path.read_bytes()


def test_final_check_failure_restores_pending(verification, monkeypatch):
    path = verification[0]
    before = path.read_bytes()

    def fail(db, *args):
        assert db.execute("SELECT count(*) FROM Records WHERE state='verified'").fetchone()[0] == 8
        raise sqlite3.IntegrityError("son kontrol")

    monkeypatch.setattr(pv, "_validate", fail)
    with pytest.raises(sqlite3.IntegrityError, match="son kontrol"):
        pv.verify(*verification)
    assert before == path.read_bytes()
