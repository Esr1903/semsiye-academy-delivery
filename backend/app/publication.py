"""Pilot alanları için insan incelemesi ve salt okunur yayın provası."""

import argparse
from collections import Counter
from datetime import datetime, timezone

from . import database, repository as repo
from .config import settings


def review_field(db, *, record, field, identity_version, official_version, locator, value,
                 decision, reviewed_at, reviewer_ref, reason, at, active, accessible,
                 valid_until=None):
    """Çağıranın transaction'ında açık insan kararını ekle. Kayıt onayı ayrı kalır."""
    if (not db.in_transaction or decision not in ("verified", "conflict")
            or not all(s.strip() for s in (locator, value, reviewer_ref, reason))
            or reviewed_at.utcoffset() is None or at.utcoffset() is None
            or reviewed_at > at or active is not True or accessible is not True):
        raise ValueError("İnceleme bilgileri veya teyit eksik.")
    history = repo.field_evidence(db, record, field)
    anchors = [e for e in history if e["authority"] == "directory"]
    if len(anchors) != 1 or anchors[0]["version"] != identity_version:
        raise ValueError("Alan ve dizin sürümü eşleşmiyor.")
    source = db.execute("""
        SELECT s.url,s.authority,v.checked_at,v.term AS source_term
        FROM SourceVersions v JOIN Sources s ON s.id=v.source WHERE v.id=?
    """, (official_version,)).fetchone()
    if not source:
        raise ValueError("Kaynak sürümü eksik.")
    anchor = anchors[0]
    # Çelişki kaydı için de aynı kaynak, kimlik ve saklama denetimleri gerekir.
    probe = dict(source, version=official_version, identity_version=identity_version,
                 scope="institution", term=None, status="verified",
                 observed_value=anchor["observed_value"], reviewed_at=reviewed_at.isoformat(),
                 valid_from=None, valid_until=valid_until, institution_active=1, access_ok=1)
    problem = repo.pilot_blocker(db, record, field, anchor, probe, at, display=False)
    if problem:
        raise ValueError(problem)
    if decision == "verified" and (value != anchor["observed_value"]
                                   or any(e["status"] == "conflict" for e in history)):
        raise ValueError("Çelişkili bilgi")
    values = (record, field, official_version, locator, decision, reviewed_at.isoformat(),
              reviewer_ref, reason, identity_version, value, valid_until)
    previous = db.execute("""
        SELECT id,record,field,version,locator,status,reviewed_at,reviewer_ref,review_reason,
               identity_version,observed_value,valid_until,scope,institution_active,access_ok
        FROM Evidence WHERE record=? AND field=? AND version=?
    """, values[:3]).fetchall()
    if previous:
        if len(previous) == 1 and tuple(previous[0])[1:] == (*values, "institution", 1, 1):
            return previous[0]["id"]
        raise ValueError("Önceki karar korunur. Yeni inceleme için yeni sürüm gerekli.")
    return db.execute("""
        INSERT INTO Evidence(record,field,version,locator,status,reviewed_at,reviewer_ref,
            review_reason,identity_version,observed_value,valid_until,scope,institution_active,access_ok)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,'institution',1,1)
    """, values).lastrowid


def assess(db, record, field, at):
    row = db.execute("SELECT kind,state FROM Records WHERE id=?", (record,)).fetchone()
    if not row or (row["kind"], field) not in repo._STABLE:
        return "Teknik alan"
    history = repo.field_evidence(db, record, field)
    if row["state"] == "conflict" or any(e["status"] == "conflict" for e in history):
        return "Çelişkili bilgi"
    anchors = [e for e in history if e["authority"] == "directory"]
    if len(anchors) != 1:
        return "Dizin eşleşmesi belirsiz"
    official = [e for e in history if e["authority"] == "official"]
    if not official:
        return repo.pilot_blocker(db, record, field, anchors[0], None, at)
    if (repo.usable_evidence(db, record, field, at=at, action="display")
            or repo.observed_information(db, record, field, at=at)):
        return "Yayına uygun"
    issues = [repo.pilot_blocker(db, record, field, anchors[0], e, at) for e in official]
    if None in issues:
        return "İnsan onayı bekliyor" if row["state"] == "pending" else "Yayına kapalı"
    return issues[-1]


def preview(path, at):
    with database.read_snapshot(path) as db:
        fields = db.execute("""
            SELECT r.id,r.kind,r.stable_key,e.field FROM Records r JOIN Evidence e ON e.record=r.id
            JOIN SourceVersions v ON v.id=e.version JOIN Sources s ON s.id=v.source
            WHERE r.origin='real' AND s.authority='directory' ORDER BY e.id
        """)
        return [(kind, key, field, assess(db, record, field, at))
                for record, kind, key, field in fields]


def main():
    argparse.ArgumentParser(description="Salt okunur alan incelemesi").parse_args()
    rows = preview(settings.database_file, datetime.now(timezone.utc))
    for kind, key, field, status in rows:
        print(f"{kind}.{field} | {key} | {status}")
    for status, count in Counter(row[-1] for row in rows).items():
        print(status, count)


if __name__ == "__main__":
    main()
