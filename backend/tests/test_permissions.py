"""Şema 3 davranışları. Tüm kayıtlar geçici dosyalarda kurgusal rollerdir."""

import sqlite3
from contextlib import closing
from datetime import datetime, timedelta

import pytest

from app import database as db, repository as repo
from app.freshness import next_review, review_required

NOW = datetime.fromisoformat("2026-01-01T10:00:00Z")
TICK = timedelta(microseconds=1)
DAY = timedelta(days=1)


def decide(c, scope="field", state="allowed", *, target=1, field="name", key=None,
           action="display", when=NOW, end=None):
    repo.add_usage_decision(
        c, 1, action, scope=scope, state=state, decided_at=when, expires_at=end,
        reviewer_ref="reviewer", basis="sentetik dayanak", content_key=key,
        record=target if scope in ("field", "record") else None,
        field=field if scope == "field" else None,
    )


def seed(c, *, old=False):
    for number, role in enumerate(("official", "directory"), 1):
        source = repo.add_source(c, url=f"https://test{number}.invalid", title="test",
                                 publisher="test", kind="test", authority=role)
        repo.add_version(c, source=source, revision="a", checked_at=NOW.isoformat(), file_format="HTML")
    for n, code in [(1, "XX"), (2, "XY")]:
        c.execute("INSERT INTO Records VALUES (?,'country',?,'real','verified')", (n, code))
        c.execute("INSERT INTO Countries VALUES (?,?,?)", (n, code, code))
        for field in ("name", "code"):
            c.execute("""INSERT INTO Evidence
                (record,field,version,locator,scope,status,reviewed_at,reviewer_ref,review_reason,valid_until)
                VALUES (?,?,1,'p','institution','verified',?,'test','test','2028-01-01')""",
                      (n, field, NOW.isoformat()))
    if old:
        c.execute("""INSERT INTO UsageDecisions(version,action,state,decided_at)
                     VALUES (1,'display','allowed',?)""", (NOW.isoformat(),))


@pytest.fixture
def conn(tmp_path):
    path = tmp_path / "test.sqlite3"
    db.initialize_database(path)
    with db.transaction(path) as c:
        seed(c)
        yield c


def use(c, record=1, field="name", action="display", at=NOW):
    return repo.usable_evidence(c, record, field, action=action, at=at)


def test_field_isolation(conn):
    decide(conn)
    assert use(conn)
    assert not use(conn, field="code")
    assert not use(conn, record=2)
    assert not use(conn, action="rag")
    assert not repo.usage_allowed(conn, 1, "display", at=NOW)
    new = repo.add_version(conn, source=1, revision="b", checked_at=NOW.isoformat(), file_format="HTML")
    conn.execute("UPDATE Evidence SET version=?", (new,))
    assert not use(conn)


def test_record_permission_and_field_veto(conn):
    decide(conn, "record")
    assert use(conn) and use(conn, field="code")
    assert not use(conn, record=2)
    decide(conn, "field", "denied")
    assert not use(conn)
    assert use(conn, field="code")
    assert not repo.usage_allowed(conn, 1, "display", at=NOW, record=1)


def test_source_denial_blocks_later_field(conn):
    decide(conn, "version", "denied")
    decide(conn, when=NOW + DAY)
    assert not use(conn, at=NOW + DAY)


def test_expiry_and_revocation_with_broader_grant(conn):
    decide(conn, "version")
    decide(conn, end=NOW + DAY)
    assert use(conn, at=NOW + DAY)
    assert not use(conn, at=NOW + DAY + TICK)
    decide(conn, when=NOW + DAY * 2)
    decide(conn, state="denied", when=NOW + DAY * 3)
    assert use(conn, at=NOW + DAY * 2)
    assert not use(conn, at=NOW + DAY * 3)


def test_conflict_at_same_instant(conn):
    decide(conn)
    decide(conn, state="denied", when=datetime.fromisoformat("2026-01-01T13:00:00+03:00"))
    assert not use(conn)


def test_invalid_scope_and_missing_audit(conn):
    with pytest.raises(ValueError):
        decide(conn, field="homepage")
    with pytest.raises(sqlite3.IntegrityError):
        decide(conn, "content")
    with pytest.raises(sqlite3.IntegrityError):
        decide(conn, field=None)
    with pytest.raises(sqlite3.IntegrityError):
        decide(conn, "legacy")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("""INSERT INTO UsageDecisions(version,action,state,scope,decided_at)
                        VALUES(1,'store','allowed','version','2026-01-01')""")
    assert not repo.usage_allowed(conn, 1, "store", at=NOW, field="name")


def test_content_before_catalog_record(tmp_path):
    path = tmp_path / "empty.sqlite3"
    db.initialize_database(path)
    with db.transaction(path) as c:
        source = repo.add_source(c, url="https://test.invalid", title="test", publisher="test",
                                 kind="test", authority="official")
        repo.add_version(c, source=source, revision="a", checked_at=NOW.isoformat(), file_format="HTML")
        for action in ("acquire", "store"):
            decide(c, "content", key="institution.name", action=action)
            assert repo.usage_allowed(c, 1, action, at=NOW, content_key="institution.name")
            assert not repo.usage_allowed(c, 1, action, at=NOW, content_key="institution")
            assert not repo.usage_allowed(c, 1, action, at=NOW)
        assert not c.execute("SELECT 1 FROM Records").fetchone()
        assert not c.execute("SELECT 1 FROM Evidence").fetchone()


def test_content_must_match_evidence(conn):
    decide(conn, "content", key="different")
    assert not use(conn)
    decide(conn, "content", key="institution")
    assert use(conn)


def observe(c, at=NOW, field="name", record=1):
    return repo.observed_information(c, record, field, at=at)


@pytest.fixture
def reviewed(conn):
    decide(conn)
    conn.execute("""UPDATE Evidence SET valid_until=NULL, identity_version=2,
                    institution_active=1, access_ok=1, observed_value='XX' WHERE record=1""")
    return conn


def test_observation_deadline_and_revocation(reviewed):
    due = NOW + 365 * DAY
    assert observe(reviewed, due - TICK) == [{
        "value": "XX", "url": "https://test1.invalid", "reviewed_at": NOW,
        "next_review_at": due, "status": "Son doğrulamada gözlendi",
    }]
    assert not use(reviewed)
    assert not observe(reviewed, due)
    assert not observe(reviewed, due + TICK)
    assert not observe(reviewed, field="code")
    decide(reviewed, state="denied", when=NOW + DAY)
    assert not observe(reviewed, NOW + DAY)


@pytest.mark.parametrize("change", [
    "identity_version=NULL", "institution_active=NULL", "institution_active=0",
    "access_ok=NULL", "access_ok=0", "scope='scholarship'", "scope='admission'",
    "observed_value='old'", "status='pending', reviewed_at=NULL",
])
def test_unconfirmed_observation(reviewed, change):
    reviewed.execute(f"UPDATE Evidence SET {change} WHERE record=1 AND field='name'")
    assert not observe(reviewed)


def test_identity_must_be_independent(reviewed):
    other = repo.add_version(reviewed, source=1, revision="b", checked_at=NOW.isoformat(),
                             file_format="HTML")
    reviewed.execute("UPDATE Evidence SET identity_version=?", (other,))
    assert not observe(reviewed)


def test_conflict_or_failed_access(reviewed):
    reviewed.execute("""INSERT INTO Evidence(record,field,version,locator,scope,status)
                        VALUES (1,'name',1,'other','institution','conflict')""")
    assert not observe(reviewed)
    reviewed.execute("UPDATE Evidence SET status='pending',access_ok=0 WHERE locator='other'")
    assert not observe(reviewed)
    assert review_required("location", NOW, at=NOW + DAY, access_ok=False)
    assert next_review("location", NOW) == NOW + 365 * DAY


def test_future_and_expired(reviewed):
    reviewed.execute("UPDATE Evidence SET valid_from=?", ((NOW + DAY).isoformat(),))
    assert not observe(reviewed)
    assert observe(reviewed, NOW + DAY)
    reviewed.execute("UPDATE Evidence SET valid_until=?", ((NOW + DAY).isoformat(),))
    assert not use(reviewed)
    assert use(reviewed, at=NOW + DAY)
    assert not use(reviewed, at=NOW + DAY + TICK)
    assert not observe(reviewed, NOW + DAY + TICK)


def test_observation_whitelist_and_domain_interval(reviewed):
    for field in ("scholarship", "tuition", "visa", "admission", "internship"):
        assert not observe(reviewed, field=field)
    for n, kind, value in [(3, "university", "Test"), (4, "domain", "test.invalid"), (5, "city", "Y")]:
        reviewed.execute("INSERT INTO Records VALUES (?,?,?,'real','verified')", (n, kind, kind))
        field = "domain" if n == 4 else "name"
        decide(reviewed, target=n, field=field)
        reviewed.execute("""INSERT INTO Evidence(record,field,version,locator,scope,status,
            reviewed_at,reviewer_ref,review_reason,identity_version,institution_active,access_ok,observed_value)
            VALUES (?,?,1,'p','institution','verified',?,'test','test',2,1,1,?)""",
                         (n, field, NOW.isoformat(), value))
    reviewed.execute("INSERT INTO Universities VALUES (3,1,'Test',NULL,'basic')")
    reviewed.execute("INSERT INTO UniversityDomains VALUES (4,3,'test.invalid')")
    reviewed.execute("INSERT INTO Cities VALUES (5,1,'Y',NULL,'y')")
    assert observe(reviewed, record=3)[0]["value"] == "Test"
    assert observe(reviewed, record=5)[0]["value"] == "Y"
    assert observe(reviewed, record=4, field="domain")[0]["next_review_at"] == NOW + DAY * 180
    reviewed.execute("UPDATE Universities SET name='changed'")
    assert not observe(reviewed, record=3)


def test_intervals_and_closing_window():
    for kind, days in {"university_name": 365, "location": 365, "domain": 180, "program": 90,
                       "academic_lab": 90, "admission": 30, "tuition": 30, "scholarship": 7,
                       "research_internship": 3}.items():
        assert next_review(kind, NOW) == NOW + DAY * days
    k = "research_internship"
    assert next_review(k, NOW, closes_at=NOW + DAY * 7) == NOW + DAY
    assert next_review(k, NOW, closes_at=NOW + DAY * 8) == NOW + DAY
    assert review_required(k, NOW, at=NOW + DAY, closes_at=NOW + DAY * 3)
    close = NOW + 2 * DAY
    assert not review_required(k, NOW, at=NOW, closes_at=close)
    assert review_required(k, NOW, at=NOW + TICK, closes_at=close)
    assert review_required(k, close, at=close, closes_at=close)
    assert review_required("domain", NOW, at=NOW, changed=True)


def test_conservative_urls_and_external_ids(conn):
    raw = "HTTPS://WWW.Test.Invalid/File/?lang=de&cHash=A&utm_source=X#page=3"
    key = repo.url_comparison_key(raw)
    assert key == "https://www.test.invalid/File/?lang=de&cHash=A&utm_source=X#page=3"
    for part in ("www.", "lang=de", "cHash=A", "#page=3", "utm_source=X", "/?"):
        assert repo.url_comparison_key(raw.replace(part.upper() if part == "www." else part, "")) != key
    assert repo.url_comparison_key(raw.replace("HTTPS", "http")) != key
    for provider in ("ror", "openalex", "wikidata"):
        conn.execute("INSERT INTO ExternalIds(record,provider,external_key,version) VALUES (1,?,'X',1)",
                     (provider,))
    assert conn.execute("SELECT count(*) FROM ExternalIds").fetchone()[0] == 3


def test_v2_rollback_upgrade_and_legacy(tmp_path, monkeypatch):
    path = tmp_path / "version2.sqlite3"
    with closing(sqlite3.connect(path)) as c, c:
        for script in db.MIGRATIONS[:2]:
            c.executescript(script.read_text(encoding="utf-8"))
        seed(c, old=True)
        before = {t: c.execute(f"SELECT * FROM {t}").fetchall() for t in db.TABLES}
    broken = tmp_path / "fail.sql"
    broken.write_text(db.MIGRATIONS[2].read_text(encoding="utf-8") +
                      "\nCREATE TABLE Sources(id INTEGER);", encoding="utf-8")
    with monkeypatch.context() as patch:
        patch.setattr(db, "MIGRATIONS", (*db.MIGRATIONS[:2], broken))
        with pytest.raises(sqlite3.OperationalError, match="already exists"):
            db.initialize_database(path)
    with closing(sqlite3.connect(path)) as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == 2
        assert before == {t: c.execute(f"SELECT * FROM {t}").fetchall() for t in db.TABLES}
    assert db.initialize_database(path) == db.initialize_database(path) == 3
    with db.transaction(path) as c:
        for table, rows in before.items():
            actual = c.execute(f"SELECT * FROM {table}").fetchall()
            assert len(actual) == len(rows)
            assert all(tuple(r)[:len(old)] == old for r, old in zip(actual, rows))
        assert c.execute("SELECT scope FROM UsageDecisions").fetchone()[0] == "legacy"
        assert not use(c)
        decide(c, when=NOW + DAY)
        assert not use(c, at=NOW + DAY)
        decide(c, scope="version", when=NOW + 2 * DAY)
        assert use(c, at=NOW + 2 * DAY)
        assert not c.execute("PRAGMA foreign_key_check").fetchall()
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_v3_health_detects_new_objects(tmp_path):
    for i, statement in enumerate(("DROP INDEX decision_scope", "DROP TRIGGER reject_new_legacy",
                                   "ALTER TABLE Evidence DROP COLUMN observed_value")):
        path = tmp_path / f"health{i}.sqlite3"
        db.initialize_database(path)
        assert db.database_health(path) == db.DatabaseHealth("accessible", "ready", 3)
        with closing(sqlite3.connect(path)) as c:
            c.execute(statement)
        assert db.database_health(path).schema == "incompatible"
