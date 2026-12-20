"""Şema 3'te yalnız boş katalog veya aynı onaylı pilot kabul edilir."""

import hashlib
import json
import sqlite3
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from uuid import uuid4

from . import database, ingestion, repository

TARGET = dict(Sources=6, SourceVersions=6, UsageDecisions=58, Records=8, Evidence=18,
              ExternalIds=6, Countries=2, Cities=2, Universities=2, UniversityDomains=2)
TERMS = {
    "ror": ("CC0 1.0", "https://ror.org/about/terms/"),
    "openalex": ("CC0", "https://help.openalex.org/data/licenses/"),
    "wikidata": ("CC0", "https://www.wikidata.org/wiki/Wikidata:Copyright"),
}


@dataclass(frozen=True)
class Approval:
    plan: str
    reviewer: str
    decided_at: datetime


def matrix(items):
    for item in items:
        for field in item.fields:
            for action in sorted(repository.ACTIONS):
                grant = action in ("acquire", "store") or (
                    action == "display" and field in ingestion.VISIBLE)
                yield item.url, item.scope(field), action, grant


def digest(items):
    plan = {"items": [dict(asdict(c), fields=c.fields) for c in items],
            "matrix": list(matrix(items)), "licenses": TERMS, "counts": TARGET,
            "schema": 3, "authority": "directory", "state": "pending", "format": "json"}
    return hashlib.sha256(json.dumps(plan, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _counts(db):
    return {t: db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in TARGET}


def _integrity(db):
    if ([r[0] for r in db.execute("PRAGMA integrity_check")] != ["ok"]
            or db.execute("PRAGMA foreign_key_check").fetchone()):
        raise sqlite3.IntegrityError("SQLite bütünlük denetimi başarısız.")


def _backup(path, db):
    # BEGIN IMMEDIATE başka yazıcıları engeller. Kopya ayrı okuyucudan alınır.
    target = path.with_name(f"{path.stem}-before-{uuid4().hex}.sqlite3")
    target.touch(exist_ok=False)
    with database.read_snapshot(path) as source, closing(sqlite3.connect(target)) as copy:
        source.backup(copy)
    with database.read_snapshot(target) as copy:
        _integrity(copy)
        if _counts(copy) != _counts(db):
            raise ValueError("Yedek kayıt sayıları uyuşmuyor.")
    return target


def _sources(db, items):
    versions = {}
    for c in items:
        if c.kind != "external":
            continue
        source = repository.add_source(db, url=c.url, title=f"{c.provider} {c.key}",
                                       publisher=c.provider, kind="metadata", authority="directory")
        version = repository.add_version(db, source=source, revision=c.revision,
                                         checked_at=c.inspected_on, file_format="json")
        versions[c.url] = (version, c.provider)
    return versions


def _decisions(db, items, approval, versions):
    for url, key, action, grant in matrix(items):
        if grant:
            version, provider = versions[url]
            license_name, terms = TERMS[provider]
            repository.add_usage_decision(
                db, version, action, scope="content", content_key=key, state="allowed",
                decided_at=approval.decided_at, reviewer_ref=approval.reviewer,
                basis=f"{provider} metadata {license_name} / {approval.plan}",
                license_name=license_name, terms_url=terms, attribution=url,
            )


def _audit(db, items, approval, now):
    if _counts(db) != TARGET:
        raise ValueError("Beklenen pilot sayıları uyuşmuyor.")
    audit_catalog(db, items, approval, now, state="pending")


def audit_catalog(db, items, approval, now, *, state):
    """İlk izinleri, dış kimlikleri, üst kayıtları ve dizin kanıtlarını sınar."""
    versions = {}
    for c in items:
        if c.kind == "external":
            row = db.execute("""
                SELECT v.id FROM SourceVersions v JOIN Sources s ON s.id=v.source
                WHERE s.url=? AND s.publisher=? AND s.authority='directory'
                  AND v.revision=? AND v.checked_at=? AND v.format='json'
            """, (c.url, c.provider, c.revision, c.inspected_on)).fetchone()
            if not row:
                raise ValueError("Kaynak geçmişi farklı.")
            versions[c.url] = row[0]
    for url, key, action, grant in matrix(items):
        version = versions[url]
        if repository.usage_allowed(db, version, action, at=now, content_key=key) != grant:
            raise ValueError("İzin matrisi farklı.")
        if grant and not db.execute("""
            SELECT 1 FROM UsageDecisions WHERE version=? AND scope='content' AND content_key=?
              AND action=? AND reviewer_ref=? AND decided_at=? AND substr(basis,-64)=?
        """, (version, key, action, approval.reviewer, approval.decided_at.isoformat(),
              approval.plan)).fetchone():
            raise ValueError("Onay geçmişi farklı.")
    for result in ingestion._plan(db, items, now, "real"):
        if result.status != "DUPLICATE" or result.permission != "Yeterli":
            raise ValueError("Mevcut kayıt veya izin planla çelişiyor.")
        if result.record is None:
            continue
        c = result.item
        for field, value in c.fields.items():
            if not db.execute("""
                SELECT 1 FROM Evidence e JOIN Records r ON r.id=e.record
                WHERE r.id=? AND r.state=? AND e.status='pending' AND e.field=?
                  AND e.version=? AND e.scope=? AND e.locator=? AND e.observed_value=?
            """, (result.record, state, field, result.version, c.scope(field), c.locator, value)).fetchone():
                raise ValueError("Alan kanıtı farklı.")
    _integrity(db)


def apply_plan(path, items, approval):
    items = tuple(items)
    if (not approval or approval.plan != digest(items) or not approval.reviewer.strip()
            or approval.decided_at.utcoffset() is None or len(items) != 14
            or any(not c.confirmed or not c.inspected_on
                   or repository._instant(c.inspected_on) > approval.decided_at for c in items)):
        raise ValueError("Geçerli plan onayı gerekli.")
    with database.transaction(path) as db:
        now = datetime.now(timezone.utc)
        if approval.decided_at > now:
            raise ValueError("Gelecek tarihli karar.")
        _integrity(db)
        if any(_counts(db).values()):
            _audit(db, items, approval, now)
            return None
        backup = _backup(path, db)
        versions = _sources(db, items)
        _decisions(db, items, approval, versions)
        ids = {}
        for result in ingestion._plan(db, items, now, "real"):
            if result.status != "READY" or result.permission != "Yeterli":
                raise ValueError("Aktarım için izin veya kimlik eksik.")
            c = result.item
            parent = ids[ingestion.PARENTS[c.kind], c.parent] if c.parent else None
            ids[c.kind, c.key] = ingestion._insert(db, result, parent, origin="real")
        _audit(db, items, approval, datetime.now(timezone.utc))
    return backup
