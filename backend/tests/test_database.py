"""Yalnız geçici SQLite dosyaları ve sentetik kayıtlarla altyapı testleri."""

import sqlite3

import httpx
import pytest

from app import database, repository
from app.config import PROJECT_ROOT, Settings, settings
from app.main import app

CHECKED = "2026-01-01T12:00:00Z"
SYNTHETIC_URL = "https://synthetic.example.invalid/catalog"


@pytest.fixture
def path(tmp_path):
    return tmp_path / "Sentetik çalışma" / "test #1.sqlite3"


@pytest.fixture
def installed(path):
    database.initialize_database(path)
    return path


def synthetic_source(db):
    return repository.add_source(
        db, url=SYNTHETIC_URL, title="Sentetik kurumun 'kataloğu'",
        publisher="Sentetik sağlayıcı", kind="catalog", authority="synthetic",
    )


def synthetic_version(db, source, revision="sentetik-1"):
    return repository.add_version(
        db, source=source, revision=revision, checked_at=CHECKED, file_format="HTML",
    )


def test_install_from_empty_path(path):
    """Kurulum klasörü, on tabloyu ve sürüm 3'ü oluşturur."""
    assert not path.parent.exists()
    assert database.initialize_database(path) == 3
    with database.transaction(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 3
        names = {r[0] for r in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        assert names == database.TABLES
        assert len(names) == 10
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
    with pytest.raises(sqlite3.ProgrammingError):
        db.execute("SELECT 1")


def test_reinstall_preserves_rows_without_migrating(installed, monkeypatch):
    """Geçmiş sürüm tekrar çalışmaz ve özel karakterli kaynak korunur."""
    with database.transaction(installed) as db:
        source = synthetic_source(db)
    monkeypatch.setattr(database, "_apply_migration", lambda *_: pytest.fail("Gereksiz geçiş"))
    assert database.initialize_database(installed) == 3
    with database.transaction(installed) as db:
        title = db.execute("SELECT title FROM Sources WHERE id = ?", (source,)).fetchone()[0]
        assert title == "Sentetik kurumun 'kataloğu'"


def test_invalid_foreign_key_rejected_on_new_connection(installed):
    """Yeni bağlantıda FK denetimi var olmayan kaynak kimliğini reddeder."""
    with database.transaction(installed) as db:
        assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
            synthetic_version(db, 999)


def test_unique_immutable_source_versions(installed):
    """Aynı kaynağın iki sürümü ayrı kalır, yinelenen sürüm ve değişiklik reddedilir."""
    with database.transaction(installed) as db:
        source = synthetic_source(db)
        synthetic_version(db, source)
        synthetic_version(db, source, "sentetik-2")
        with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
            synthetic_version(db, source)
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE SourceVersions SET term = ?", ("sentetik dönem",))
        rows = db.execute("""
            SELECT v.revision FROM SourceVersions v JOIN Sources s ON v.source = s.id
            WHERE s.url = ? ORDER BY v.id
        """, (SYNTHETIC_URL,))
        assert [r[0] for r in rows] == ["sentetik-1", "sentetik-2"]


def test_usage_decision_per_action(installed):
    """Saklama izni indeksleme iznine dönüşmez, bilinmeyen lisans NULL kalır."""
    with database.transaction(installed) as db:
        version = synthetic_version(db, synthetic_source(db))
        insert = """INSERT INTO UsageDecisions(version,action,state,decided_at,scope,reviewer_ref,basis)
                    VALUES (?,?,?,?,'version','test','test')"""
        db.execute(insert, (version, "store", "allowed", CHECKED))
        db.execute(insert, (version, "index", "denied", CHECKED))
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            db.execute(insert, (version, "send", "invalid", CHECKED))
        with pytest.raises(sqlite3.IntegrityError, match="NOT NULL"):
            db.execute(insert, (version, "send", None, CHECKED))
    with database.transaction(installed) as db:
        rows = db.execute("SELECT action, state, license FROM UsageDecisions ORDER BY id")
        assert [tuple(r) for r in rows] == [("store", "allowed", None), ("index", "denied", None)]


def test_synthetic_catalog_and_evidence(installed):
    """Ortak kimlik, kurum, dış kimlik ve alan kanıtı aynı sürüme çözülür."""
    with database.transaction(installed) as db:
        version = synthetic_version(db, synthetic_source(db))
        db.executemany(
            """INSERT INTO Records(id, kind, stable_key, origin, state)
               VALUES (?, ?, ?, 'synthetic', 'pending')""",
            [(1, "country", "test-country"), (2, "city", "test-city"),
             (3, "university", "test-university"), (4, "domain", "test-domain")],
        )
        db.execute("INSERT INTO Countries(id, code, name) VALUES (1, 'XX', 'Sentetik ülke')")
        db.execute("INSERT INTO Cities(id, country, name, place_key) VALUES (2,1,'Sentetik şehir','x')")
        db.execute("INSERT INTO Universities(id, country, name) VALUES (3,1,'Sentetik kurum')")
        db.execute("INSERT INTO UniversityDomains VALUES (4, 3, 'synthetic.example.invalid')")
        db.execute(
            """INSERT INTO ExternalIds(record, provider, external_key, version)
               VALUES (3, 'synthetic', 'XX-3', ?)""", (version,),
        )
        db.execute(
            """INSERT INTO Evidence(record, field, version, locator, scope, status)
               VALUES (3, 'name', ?, 'Bölüm 1', 'Sentetik kurum', 'pending')""", (version,),
        )
    with database.transaction(installed) as db:
        row = db.execute("""
            SELECT u.id, u.tier, u.homepage FROM Universities u
            JOIN ExternalIds x ON x.record = u.id WHERE x.provider = ? AND x.external_key = ?
        """, ("synthetic", "XX-3")).fetchone()
        assert tuple(row) == (3, "basic", None)
        evidence, = repository.field_evidence(db, row["id"], "name")
        assert evidence["url"] == SYNTHETIC_URL
        assert evidence["locator"] == "Bölüm 1"
        assert evidence["revision"] == "sentetik-1"
        assert evidence["status"] == "pending"
        assert repository.field_evidence(db, row["id"], "homepage") == []
    with pytest.raises(sqlite3.IntegrityError, match="resmî kaynak"):
        with database.transaction(installed) as db:
            db.execute("""UPDATE Evidence SET status='verified', reviewed_at=?,
                          reviewer_ref='synthetic', review_reason='sentetik denetim'""", (CHECKED,))
    with pytest.raises(sqlite3.IntegrityError, match="alan kanıtı"):
        with database.transaction(installed) as db:
            db.execute("UPDATE Records SET state = 'verified' WHERE id = 3")


def test_transaction_rollback(installed):
    """Hatalı ikinci yazma, ilk başarılı yazmayı da geri alır."""
    with pytest.raises(sqlite3.IntegrityError):
        with database.transaction(installed) as db:
            synthetic_source(db)
            synthetic_version(db, 999)
    with database.transaction(installed) as db:
        assert db.execute("SELECT count(*) FROM Sources").fetchone()[0] == 0


def test_record_kind_must_match(installed):
    """Kimlik doğru türde bir alt kayda bağlanmadan işlem onaylanamaz."""
    with pytest.raises(sqlite3.IntegrityError, match="Kayıt türü"):
        with database.transaction(installed) as db:
            db.execute("INSERT INTO Records VALUES (1,'city','test','synthetic','pending')")
            db.execute("INSERT INTO Countries VALUES (1,'XX','Sentetik')")


def test_failed_migration_is_atomic(path, tmp_path, monkeypatch):
    """Yarım geçiş hem DDL hem sürüm değişikliğini geri alır."""
    broken = tmp_path / "broken.sql"
    broken.write_text(
        "CREATE TABLE Synthetic(id INTEGER);\nPRAGMA user_version = 1;\n"
        "CREATE TABLE Synthetic(id INTEGER);\n", encoding="utf-8",
    )
    with monkeypatch.context() as patch:
        patch.setattr(database, "MIGRATIONS", (broken,))
        with pytest.raises(sqlite3.OperationalError):
            database.initialize_database(path)
    assert database.database_health(path).version == 0
    assert database.initialize_database(path) == 3


def test_existing_unknown_database_is_preserved(tmp_path):
    """Başka şemaya ait kayıtlar ve ileri sürüm değiştirilmez."""
    path = tmp_path / "sentetik.sqlite3"
    db = sqlite3.connect(path)
    try:
        db.execute("CREATE TABLE Synthetic(value TEXT)")
        db.execute("INSERT INTO Synthetic VALUES ('sentetik')")
        db.commit()
        for version in (0, 4):
            if version:
                db.execute("PRAGMA user_version = 4")
            with pytest.raises(database.SchemaError):
                database.initialize_database(path)
            assert db.execute("PRAGMA user_version").fetchone()[0] == version
            assert db.execute("SELECT value FROM Synthetic").fetchone()[0] == "sentetik"
            assert database.database_health(path).schema == "incompatible"
    finally:
        db.close()


def test_database_path_isolation(path, monkeypatch):
    """Ortam değişkeni mutlak ve depo köküne göre göreli yolları destekler."""
    monkeypatch.setenv("SEMSIYE_DATABASE_PATH", "data/local/sentetik.sqlite3")
    assert Settings().database_file == PROJECT_ROOT / "data/local/sentetik.sqlite3"
    monkeypatch.setenv("SEMSIYE_DATABASE_PATH", str(path))
    assert Settings().database_file == path
    assert path != settings.database_file
    database.initialize_database(Settings().database_file)
    assert path.is_file()


@pytest.mark.anyio
async def test_database_health_states(path, monkeypatch):
    """Ayrı uç nokta eksik, boş, hazır ve okunamayan dosyaları güvenle ayırır."""
    monkeypatch.setattr(settings, "database_path", path)
    url = "/api/health/database"
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get(url)
        assert response.status_code == 503
        assert response.json() == {"database": "missing", "schema": "uninitialized", "version": None}
        assert not path.parent.exists()
        path.parent.mkdir()
        path.touch()
        response = await client.get(url)
        assert response.status_code == 503
        assert response.json() == {"database": "accessible", "schema": "uninitialized", "version": 0}
        database.initialize_database(path)
        response = await client.get(url)
        assert response.status_code == 200
        assert response.json() == {"database": "accessible", "schema": "ready", "version": 3}
        with database.transaction(path) as db:
            db.execute("DROP INDEX evidence_version")
        response = await client.get(url)
        assert response.status_code == 503
        assert response.json() == {"database": "accessible", "schema": "incompatible", "version": 3}
        broken = path.with_name("sentetik-bozuk.sqlite3")
        broken.write_bytes(b"synthetic, invalid database")
        monkeypatch.setattr(settings, "database_path", broken)
        response = await client.get(url)
        assert response.status_code == 503
        assert response.json() == {"database": "unavailable", "schema": "unknown", "version": None}
        assert (await client.get("/api/health")).status_code == 200
