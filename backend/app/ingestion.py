"""Sürüm 3 katalog provası. Kaynakları ve kararları dışarıdan, salt okunur alır."""

import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import database, repository
from .freshness import next_review

TABLES = {"country": "Countries", "city": "Cities", "university": "Universities",
          "domain": "UniversityDomains", "external": "ExternalIds"}
PARENTS = {"city": "country", "university": "country", "domain": "university",
           "external": "university"}
IDS = {"ror": r"0[a-z0-9]{6}[0-9]{2}", "openalex": r"I[0-9]+", "wikidata": r"Q[0-9]+"}
VISIBLE = {"name", "code", "domain"}
NEXT = {"READY": "Ayrı aktarım onayı bekle", "BLOCKED": "Kanıtı, bağı veya izni yenile",
        "APPROVAL_REQUIRED": "Sürümü ve kapsam kararlarını incele",
        "DUPLICATE": "Atla", "CONFLICT": "Elle karşılaştır"}


@dataclass(frozen=True)
class Candidate:
    kind: str
    key: str
    value: str
    url: str
    revision: str
    locator: str
    confirmed: bool = False
    parent: str = ""
    provider: str = ""
    inspected_on: str | None = None

    @property
    def fields(self):
        if self.kind == "country":
            return {"code": self.key, "name": self.value}
        if self.kind == "city":
            return {"country": self.parent, "name": self.value, "place_key": self.key}
        if self.kind == "university":
            return {"country": self.parent, "name": self.value}
        if self.kind == "domain":
            return {"university": self.parent, "domain": self.value}
        return {"external_key": self.value}

    @property
    def natural(self):
        if self.kind == "external":
            return (self.kind, self.provider, self.value)
        if self.kind in ("city", "domain"):
            return (self.kind, self.parent, self.key)
        return (self.kind, self.key)

    def scope(self, field):
        return ":".join((*self.natural, field))


@dataclass(frozen=True)
class Result:
    item: Candidate
    status: str
    permission: str
    version: int | None = None
    record: int | None = None


def _valid(c):
    if not (c.confirmed and c.url.startswith("https://") and c.revision.strip()
            and c.locator.strip() and c.key.strip() and c.value.strip()
            and bool(c.parent) == (c.kind in PARENTS)):
        return False
    if c.kind == "external":
        return c.provider in IDS and c.key == c.value and re.fullmatch(IDS[c.provider], c.value)
    if c.kind == "domain":
        return c.key == c.value == c.value.lower() and re.fullmatch(r"[a-z0-9.-]+", c.key)
    return not c.provider and (c.kind != "country" or re.fullmatch("[A-Z]{2}", c.key))


def _permission(db, c, at):
    category = {"domain": "domain", "university": "university_name"}.get(c.kind, "location")
    if c.inspected_on is not None:
        inspected = repository._instant(c.inspected_on)
        if not inspected <= at < next_review(category, inspected):
            return None, "Kaynak kontrolü gerekli"
    row = db.execute("""
        SELECT v.id, v.checked_at, v.term FROM SourceVersions v JOIN Sources s ON s.id=v.source
        WHERE s.url=? AND v.revision=?
    """, (c.url, c.revision)).fetchone()
    if not row:
        return None, "Sürüm ve karar bekleniyor"
    version, checked, term = row
    try:
        start = repository._instant(checked)
        current = start <= at < next_review(category, start)
    except (ValueError, OverflowError):
        current = False
    if term is not None or not current or db.execute(
        "SELECT 1 FROM Evidence WHERE version=? AND access_ok=0", (version,)
    ).fetchone():
        return version, "Kaynak kontrolü gerekli"
    missing = []
    for field in c.fields:
        actions = ("acquire", "store", "display") if field in VISIBLE else ("acquire", "store")
        for action in actions:
            if not repository.usage_allowed(db, version, action, at=at, content_key=c.scope(field)):
                missing.append(f"{field}/{action}")
    if not missing:
        return version, "Yeterli"
    if not db.execute("""
        SELECT 1 FROM UsageDecisions WHERE version=? AND action IN ('acquire','store','display')
    """, (version,)).fetchone():
        return version, "Karar bekleniyor"
    return version, "Yetersiz: " + ", ".join(missing)


def _stable(c):
    return ":".join(c.natural[1:])


def _existing(db, c, parent, origin, version):
    if c.kind == "external":
        rows = db.execute("""
            SELECT record,external_key,version,provider FROM ExternalIds
            WHERE lower(provider)=? AND (lower(external_key)=lower(?) OR record=?)
        """, (c.provider, c.value, parent)).fetchall()
        if not rows:
            return None, None
        same = len(rows) == 1 and tuple(rows[0]) == (parent, c.value, version, c.provider)
        return ("DUPLICATE" if same else "CONFLICT"), None

    fields = c.fields
    if c.kind in PARENTS:
        fields[PARENTS[c.kind]] = parent
    # Hem iç anahtarı hem farklı anahtarla gelmiş aynı nesneyi ara.
    match = {
        "country": ("code=? OR name=? COLLATE NOCASE", (c.key, c.value)),
        "city": ("country=? AND (place_key=? OR name=? COLLATE NOCASE)", (parent, c.key, c.value)),
        "university": ("country=? AND name=? COLLATE NOCASE", (parent, c.value)),
        "domain": ("domain=?", (c.value,)),
    }
    predicate, args = match[c.kind]
    rows = db.execute(f"""
        SELECT r.stable_key,r.origin,r.state,t.* FROM {TABLES[c.kind]} t JOIN Records r ON r.id=t.id
        WHERE (r.stable_key=? AND r.origin=?) OR ({predicate})
    """, (_stable(c), origin, *args)).fetchall()
    if not rows:
        return None, None
    r = rows[0]
    if (len(rows) != 1 or r["origin"] != origin or r["stable_key"] != _stable(c)
            or r["state"] in ("conflict", "outdated")
            or any(r[k] != v for k, v in fields.items())):
        return "CONFLICT", None
    if db.execute("SELECT 1 FROM Evidence WHERE record=? AND status='conflict'", (r["id"],)).fetchone():
        return "CONFLICT", None
    return "DUPLICATE", r["id"]


def _overlaps(a, b):
    if a.kind != b.kind:
        return False
    if a.natural == b.natural:
        return True
    if a.kind == "external":
        return (a.parent, a.provider) == (b.parent, b.provider)
    return (a.kind == "domain" or a.parent == b.parent) and a.value.casefold() == b.value.casefold()


def _plan(db, items, at, origin):
    # Üst kayıtlar önce gelir. Aynı gruptaki çelişki iki tarafı da durdurur.
    results = []
    parents = {}
    seen = set()
    for c in items:
        version, permission = _permission(db, c, at)
        parent = parents.get((PARENTS.get(c.kind), c.parent))
        parent_id = parent.record if parent else None
        status, record = _existing(db, c, parent_id, origin, version)
        if any(c != other and _overlaps(c, other) for other in items):
            status = "CONFLICT"
        elif status == "CONFLICT":
            record = None
        elif not _valid(c) or (c.parent and (not parent or parent.status in ("BLOCKED", "CONFLICT"))):
            status = "BLOCKED"
        elif status is None:
            if permission.startswith(("Yetersiz", "Kaynak")) or (parent and parent.status == "DUPLICATE"
                                                                 and parent.permission != "Yeterli"):
                status = "BLOCKED"
            elif permission != "Yeterli" or (parent and parent.status == "APPROVAL_REQUIRED"):
                status = "APPROVAL_REQUIRED"
            elif c in seen:
                status = "DUPLICATE"
            else:
                status = "READY"
        result = Result(c, status, permission, version, record)
        results.append(result)
        parents.setdefault((c.kind, c.key), result)
        seen.add(c)
    return results


def dry_run(path: Path, items, *, at: datetime, origin="real"):
    with database.read_snapshot(path) as db:
        return _plan(db, tuple(items), at, origin)


def _insert(db, result, parent, *, origin="synthetic"):
    c = result.item
    if c.kind == "external":
        db.execute("INSERT INTO ExternalIds(record,provider,external_key,version) VALUES (?,?,?,?)",
                   (parent, c.provider, c.value, result.version))
        return
    record = db.execute("""
        INSERT INTO Records(kind,stable_key,origin,state) VALUES (?,?,?,'pending')
    """, (c.kind, _stable(c), origin)).lastrowid
    fields = c.fields
    if c.kind in PARENTS:
        fields[PARENTS[c.kind]] = parent
    columns = ",".join(fields)
    marks = ",".join("?" for _ in fields)
    db.execute(f"INSERT INTO {TABLES[c.kind]}(id,{columns}) VALUES (?,{marks})",
               (record, *fields.values()))
    for field, value in c.fields.items():
        db.execute("""
            INSERT INTO Evidence(record,field,version,locator,scope,status,observed_value)
            VALUES (?,?,?,?,?,'pending',?)
        """, (record, field, result.version, c.locator, c.scope(field), value))
    return record


def write_synthetic(path: Path, items, *, at: datetime):
    """Yalnız izole deneme verisi. Gerçek kaynak ya da geliştirme dosyası kabul edilmez."""
    from .config import settings

    if settings.database_file.exists() and path.samefile(settings.database_file):
        raise ValueError("Geliştirme veritabanına yazılamaz.")
    with database.transaction(path) as db:
        results = _plan(db, tuple(items), at, "synthetic")
        ids = {}
        for result in results:
            c = result.item
            if result.status not in ("READY", "DUPLICATE") or result.permission != "Yeterli":
                raise ValueError("Aktarım koşulları sağlanmadı.")
            if not db.execute("""
                SELECT 1 FROM SourceVersions v JOIN Sources s ON s.id=v.source
                WHERE v.id=? AND s.authority='synthetic'
            """, (result.version,)).fetchone():
                raise ValueError("Yalnız sentetik kaynak kullanılabilir.")
            if result.status == "READY":
                parent = ids.get((PARENTS.get(c.kind), c.parent))
                ids[c.kind, c.key] = _insert(db, result, parent)
            elif result.record:
                ids[c.kind, c.key] = result.record
        return results
