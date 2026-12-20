"""Yerel SQLite bağlantıları ve sürümlü şema kurulumu."""

import argparse
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Iterator, Literal

from .config import settings
from .repository import FIELDS

MIGRATIONS = tuple(Path(__file__).with_name(name) for name in (
    "001_initial.sql", "002_integrity.sql", "003_permissions.sql",
))
SCHEMA_VERSION = len(MIGRATIONS)
TABLES = {
    "Sources", "SourceVersions", "UsageDecisions", "Records", "Evidence",
    "ExternalIds", "Countries", "Cities", "Universities", "UniversityDomains",
}
INDEXES = {
    "evidence_version", "external_ids_record", "external_ids_version", "universities_country_name",
    "decision_scope",
}


class SchemaError(RuntimeError):
    """Mevcut şemaya güvenle geçiş yapılamıyor."""


@dataclass(frozen=True)
class DatabaseHealth:
    database: Literal["accessible", "missing", "unavailable"]
    schema: Literal["ready", "uninitialized", "incompatible", "unknown"]
    version: int | None


@contextmanager
def _connection(path: Path, mode: Literal["ro", "rw", "rwc"]) -> Iterator[sqlite3.Connection]:
    # URI kodlaması, yoldaki boşlukları ve özel karakterleri korur.
    uri = f"{path.absolute().as_uri()}?mode={mode}"
    with closing(sqlite3.connect(uri, uri=True, isolation_level=None)) as db:
        db.execute("PRAGMA recursive_triggers = ON")  # REPLACE de silme kurallarına tabidir.
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        if db.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
            raise sqlite3.OperationalError("Yabancı anahtar denetimi etkinleştirilemedi.")
        yield db


def _version(db: sqlite3.Connection) -> int:
    return db.execute("PRAGMA user_version").fetchone()[0]


def _definitions(db: sqlite3.Connection) -> dict:
    # CREATE tanımları sütunları, FK, UNIQUE ve CHECK kısıtlarını da içerir.
    return {
        name: (kind, sql.replace("\r\n", "\n"))
        for name, kind, sql in db.execute(
            "SELECT name, type, sql FROM sqlite_schema WHERE name NOT GLOB 'sqlite_*'"
        )
    }


@lru_cache(maxsize=SCHEMA_VERSION)
def _expected(version: int) -> dict:
    # Her sürüm için yalnız bir kez, uygulama verilerine dokunmadan üret.
    with closing(sqlite3.connect(":memory:")) as reference:
        for script in MIGRATIONS[:version]:
            _apply_migration(reference, script)
        return _definitions(reference)


def _schema_state(db: sqlite3.Connection) -> DatabaseHealth:
    version = _version(db)
    objects = _definitions(db)
    if version == 0 and not objects:
        return DatabaseHealth("accessible", "uninitialized", 0)
    if (
        version != SCHEMA_VERSION
        or objects != _expected(SCHEMA_VERSION)
        or not TABLES.union(INDEXES, {"immutable_source_version"}).issubset(objects)
    ):
        return DatabaseHealth("accessible", "incompatible", version)
    return DatabaseHealth("accessible", "ready", version)


def database_health(path: Path) -> DatabaseHealth:
    """Sağlık kontrolü dizin, dosya veya tablo oluşturmaz."""
    try:
        path.stat()
        with _connection(path, "ro") as db:
            db.execute("BEGIN")
            return _schema_state(db)
    except FileNotFoundError:
        return DatabaseHealth("missing", "uninitialized", None)
    except (OSError, sqlite3.Error, ValueError):
        return DatabaseHealth("unavailable", "unknown", None)


def _apply_migration(db: sqlite3.Connection, script: Path) -> None:
    # executescript mevcut işlemi erken onaylayabilir. Tetikleyicileri bölmeden
    # yalnızca tamamlanan SQL ifadelerini aynı işlemde yürüt.
    statement = ""
    for line in script.read_text(encoding="utf-8").splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            db.execute(statement)
            statement = ""
    if statement.strip():
        raise SchemaError("Tamamlanmamış şema komutu.")


def initialize_database(path: Path) -> int:
    """Yalnız eksik geçişleri uygula. Bilinmeyen şemayı değiştirme."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with _connection(path, "rwc") as db, db:
        db.execute("BEGIN IMMEDIATE")
        current = _version(db)
        if not 0 <= current <= SCHEMA_VERSION:
            raise SchemaError("Desteklenmeyen şema sürümü.")
        if current == 0 and _schema_state(db).schema != "uninitialized":
            raise SchemaError("Sürümsüz veritabanında mevcut nesneler var.")
        if current and _definitions(db) != _expected(current):
            raise SchemaError("Geçiş öncesi şema tanımları uyumsuz.")
        for index in range(current, SCHEMA_VERSION):
            _apply_migration(db, MIGRATIONS[index])
            if _version(db) != index + 1:
                raise SchemaError("Şema sürümü doğrulanamadı.")
        if _schema_state(db).schema != "ready":
            raise SchemaError("Beklenen şema nesneleri eksik.")
        if current < SCHEMA_VERSION:
            if db.execute("PRAGMA foreign_key_check").fetchone():
                raise SchemaError("Geçiş sonrasında yabancı anahtar ihlali.")
            _check_records(db)
        return SCHEMA_VERSION


def _check_records(db: sqlite3.Connection) -> None:
    # Ortak kimliğin doğru alt tabloya ait olması tek bir FK ile sınanamaz.
    invalid = db.execute("""
        SELECT 1 FROM Records r
        LEFT JOIN Countries c ON c.id = r.id
        LEFT JOIN Cities t ON t.id = r.id
        LEFT JOIN Universities u ON u.id = r.id
        LEFT JOIN UniversityDomains d ON d.id = r.id
        WHERE (r.kind = 'country') <> (c.id IS NOT NULL)
           OR (r.kind = 'city') <> (t.id IS NOT NULL)
           OR (r.kind = 'university') <> (u.id IS NOT NULL)
           OR (r.kind = 'domain') <> (d.id IS NOT NULL)
        LIMIT 1
    """).fetchone()
    if invalid:
        raise sqlite3.IntegrityError("Kayıt türü ile katalog satırı eşleşmiyor.")
    for kind, field in db.execute("""
        SELECT DISTINCT r.kind, e.field FROM Evidence e JOIN Records r ON r.id=e.record
        WHERE e.status='verified'
    """):
        if field not in FIELDS[kind]:
            raise sqlite3.IntegrityError("Kanıt alanı kayıt türüyle uyumsuz.")
    if db.execute("""
        SELECT 1 FROM Evidence e
        JOIN SourceVersions v ON v.id = e.version
        JOIN Sources s ON s.id = v.source
        WHERE e.status = 'verified' AND s.authority <> 'official' LIMIT 1
    """).fetchone():
        raise sqlite3.IntegrityError("Doğrulanmış kanıt için resmî kaynak gerekir.")
    if db.execute("""
        SELECT 1 FROM Records r WHERE r.state = 'verified' AND NOT EXISTS (
            SELECT 1 FROM Evidence e WHERE e.record = r.id AND e.status = 'verified'
        ) LIMIT 1
    """).fetchone():
        raise sqlite3.IntegrityError("Doğrulanmış kayıt için alan kanıtı gerekir.")


@contextmanager
def read_snapshot(path: Path) -> Iterator[sqlite3.Connection]:
    """Aynı salt okunur görünümde şemayı ve aktarım adaylarını denetle."""
    with _connection(path, "ro") as db:
        db.execute("BEGIN")
        if _schema_state(db).schema != "ready":
            raise SchemaError("Veritabanı şeması hazır değil.")
        yield db


@contextmanager
def transaction(path: Path) -> Iterator[sqlite3.Connection]:
    """Başarıda onayla, hata halinde geri al. Bağlantıyı her durumda kapat."""
    with _connection(path, "rw") as db, db:
        db.execute("BEGIN IMMEDIATE")
        if _schema_state(db).schema != "ready":
            raise SchemaError("Veritabanı şeması hazır değil.")
        yield db
        _check_records(db)


def main() -> int:
    parser = argparse.ArgumentParser(description="Şemsiye Academy SQLite yönetimi")
    parser.add_argument("command", choices=("init", "status"))
    args = parser.parse_args()
    path = settings.database_file
    if args.command == "init":
        try:
            initialize_database(path)
        except SchemaError as error:
            print(f"Kurulum durduruldu. {error}")
            return 1
        except (OSError, sqlite3.Error, ValueError):
            print("Kurulum başarısız. Dosya yolunu, izinleri ve geçiş dosyasını kontrol edin.")
            return 1
    health = database_health(path)
    print(f"Veritabanı={health.database} Şema={health.schema} Sürüm={health.version}")
    return 0 if health.schema == "ready" else 1


if __name__ == "__main__":
    raise SystemExit(main())
