"""Yerel sentetik şema 3 dosyalarında pilotun yayın sınırları."""

from datetime import datetime, timedelta

import pytest

from app import database, publication, repository as repo

NOW = datetime.fromisoformat("2026-02-01T12:00:00Z")
DAY = timedelta(days=1)


def version(db, host, authority="official"):
    source = repo.add_source(db, url=f"https://{host}/about", title="test", publisher="test",
                             kind="test", authority=authority)
    return repo.add_version(db, source=source, revision="test", checked_at=NOW.isoformat(),
                            file_format="HTML")


def permit(db, source, action, state="allowed", when=NOW, record=3):
    repo.add_usage_decision(db, source, action, scope="field", record=record, field="name",
                            state=state, decided_at=when, reviewer_ref="test", basis="test")


@pytest.fixture
def path(tmp_path):
    path = tmp_path / "test.sqlite3"
    database.initialize_database(path)
    with database.transaction(path) as db:
        version(db, "registry.invalid", "directory")
        version(db, "www.demo.invalid")
        for kind, key in (("country", "XX"), ("city", "XX:abc"), ("university", "demo"),
                          ("domain", "demo:demo.invalid")):
            db.execute("INSERT INTO Records(kind,stable_key,origin,state) VALUES (?,?,'real','pending')",
                       (kind, key))
        db.execute("INSERT INTO Countries VALUES (1,'XX','Test')")
        db.execute("INSERT INTO Cities VALUES (2,1,'ABC',NULL,'abc')")
        db.execute("INSERT INTO Universities(id,country,name) VALUES (3,1,'Demo')")
        db.execute("INSERT INTO UniversityDomains VALUES (4,3,'demo.invalid')")
        db.execute("INSERT INTO ExternalIds VALUES (1,3,'ror','test',1)")
        for record, name, scope in [(3, "Demo", "university:demo:name"), (2, "ABC", "city:XX:abc:name")]:
            db.execute("""
                INSERT INTO Evidence(record,field,version,locator,scope,status,observed_value)
                VALUES (?,'name',1,'label',?,'pending',?)
            """, (record, scope, name))
            for source in (1, 2):
                for action in ("acquire", "store", "display"):
                    permit(db, source, action, record=record)
    return path


def review(db, **changes):
    args = dict(record=3, field="name", identity_version=1, official_version=2,
                decision="verified", value="Demo", locator="title", reviewed_at=NOW,
                reviewer_ref="test", reason="test", at=NOW, active=True, accessible=True)
    return publication.review_field(db, **(args | changes))


def approve(db, **changes):
    review(db, **changes)
    # Ayrı kayıt onayını yalnız geçici test verisinde temsil et.
    db.execute("UPDATE Records SET state='verified' WHERE id=3")


def status(db, at=NOW):
    return publication.assess(db, 3, "name", at)


def test_read_only_and_missing(path):
    before = path.read_bytes()
    assert [r[-1] for r in publication.preview(path, NOW)] == ["Resmî kanıt eksik"] * 2
    assert path.read_bytes() == before


def test_independent_review_keeps_history(path):
    with database.transaction(path) as db:
        assert review(db) == review(db)
        first, second = repo.field_evidence(db, 3, "name")
        assert first["status"] == "pending" and first["authority"] == "directory"
        assert second["identity_version"] == first["version"] and second["valid_until"] is None
        assert status(db) == "İnsan onayı bekliyor"
        assert not repo.observed_information(db, 3, "name", at=NOW)
        with pytest.raises(ValueError, match="Önceki karar"):
            review(db, reason="başka")
        approve(db)
        assert status(db) == "Yayına uygun"
        assert not repo.usable_evidence(db, 3, "name", action="display", at=NOW)
        assert repo.observed_information(db, 3, "name", at=NOW)[0]["value"] == "Demo"
        assert status(db, NOW + 365 * DAY) == "Güncellik kontrolü gerekli"


@pytest.mark.parametrize("changes", [
    {"field": "country"}, {"identity_version": 2}, {"official_version": 1},
    {"reviewed_at": NOW + DAY}, {"reviewer_ref": " "}, {"active": False},
    {"accessible": False}, {"value": "Başka kurum"},
])
def test_invalid_review(path, changes):
    with database.transaction(path) as db, pytest.raises(ValueError):
        review(db, **changes)


def test_wrong_host(path):
    with database.transaction(path) as db:
        wrong = version(db, "demo.invalid.other.invalid")
        for action in ("acquire", "store", "display"):
            permit(db, wrong, action)
        with pytest.raises(ValueError, match="Kaynak"):
            review(db, official_version=wrong)


def test_other_field_and_bad_scope(path):
    with database.transaction(path) as db:
        approve(db)
        assert publication.assess(db, 2, "name", NOW) == "Resmî kanıt eksik"
        assert publication.assess(db, 3, "country", NOW) == "Teknik alan"
        db.execute("UPDATE Evidence SET scope='other' WHERE version=2")
        assert status(db) == "Kaynak veya kapsam uyuşmuyor"
        assert not repo.observed_information(db, 3, "name", at=NOW)


def test_city_conflict_blocks_existing_observation(path):
    with database.transaction(path) as db:
        review(db, record=2, value="ABC")
        db.execute("UPDATE Records SET state='verified' WHERE id=2")
        assert publication.assess(db, 2, "name", NOW) == "Yayına uygun"
        v = repo.add_version(db, source=2, revision="b", checked_at=NOW.isoformat(), file_format="HTML")
        for action in ("acquire", "store"):
            permit(db, v, action, record=2)
        review(db, record=2, official_version=v, value="DEF", decision="conflict")
        assert publication.assess(db, 2, "name", NOW) == "Çelişkili bilgi"
        assert not repo.observed_information(db, 2, "name", at=NOW)


def test_dated_expiry(path):
    with database.transaction(path) as db:
        approve(db, valid_until=NOW.isoformat())
        assert status(db) == "Yayına uygun"
        assert status(db, NOW + DAY) == "Güncellik kontrolü gerekli"
        assert not repo.observed_information(db, 3, "name", at=NOW + DAY)


def test_term_cannot_bypass_pilot_review(path):
    with database.transaction(path) as db:
        # 3 numaralı kurumda dönemsiz ROR kanıtı var, 5 numaralı kurum pilot dışında.
        db.execute("UPDATE Records SET state='verified' WHERE id=3")
        db.execute("INSERT INTO Records VALUES (5,'university','other','real','verified')")
        db.execute("INSERT INTO Universities(id,country,name) VALUES (5,1,'Other')")
        version_id = repo.add_version(db, source=2, revision="term", term="T1",
                                      checked_at=NOW.isoformat(), file_format="HTML")
        for record, name in ((3, "Demo"), (5, "Other")):
            permit(db, version_id, "display", record=record)
            db.execute("""
                INSERT INTO Evidence(record,field,version,locator,scope,term,status,reviewed_at,
                                     reviewer_ref,review_reason,observed_value,valid_until)
                VALUES (?,'name',?,'title','institution','T1','verified',?,'test','test',?,?)
            """, (record, version_id, NOW.isoformat(), name, (NOW + DAY).isoformat()))

        assert repo.usable_evidence(db, 5, "name", action="display", term="T1", at=NOW)
        assert not repo.usable_evidence(db, 3, "name", action="display", term="T1", at=NOW)


@pytest.mark.parametrize("source,action", [(1, "display"), (2, "display"), (2, "store")])
def test_revocation(path, source, action):
    with database.transaction(path) as db:
        approve(db)
        permit(db, source, action, "denied", NOW + DAY)
        assert status(db) == "Yayına uygun"
        assert status(db, NOW + DAY) == "Kullanım izni eksik"
        assert not repo.observed_information(db, 3, "name", at=NOW + DAY)


def test_missing_permissions_and_rollback(path):
    with pytest.raises(ValueError, match="Kullanım izni"):
        with database.transaction(path) as db:
            review(db)
            other = version(db, "demo.invalid")
            review(db, record=2, value="ABC", official_version=other)
    with database.read_snapshot(path) as db:
        assert len(repo.field_evidence(db, 3, "name")) == 1
        assert db.execute("SELECT count(*) FROM Sources").fetchone()[0] == 2


def test_display_grants_do_not_extend_to_model(path):
    with database.transaction(path) as db:
        approve(db)
        for action in ("index", "send", "rag"):
            assert not repo.observed_information(db, 3, "name", at=NOW, action=action)
            assert not repo.usage_allowed(db, 2, action, at=NOW, record=3, field="name")


def test_later_rights_cannot_authorize_past_review(path):
    with database.transaction(path) as db:
        other = version(db, "demo.invalid")
        for action in ("acquire", "store"):
            permit(db, other, action, when=NOW + DAY)
        with pytest.raises(ValueError, match="Kullanım izni"):
            review(db, official_version=other, at=NOW + DAY)
        approve(db, official_version=other, at=NOW + DAY, reviewed_at=NOW + DAY)
        assert status(db, NOW + DAY) == "Kullanım izni eksik"
        permit(db, other, "display", when=NOW + DAY)
        assert status(db, NOW + DAY) == "Yayına uygun"
