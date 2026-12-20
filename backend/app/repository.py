"""Kaynak ve kanıt sorguları. İşlemi çağıran katman yönetir."""

import sqlite3
from datetime import date, datetime, time, timezone
from urllib.parse import urlsplit

from .freshness import next_review

FIELDS = {
    "country": {"code", "name"},
    "city": {"country", "name", "region", "place_key"},
    "university": {"country", "name", "homepage", "tier"},
    "domain": {"university", "domain"},
}
ACTIONS = {"acquire", "store", "index", "send", "display", "rag"}


def add_source(
    db: sqlite3.Connection, *, url: str, title: str, publisher: str,
    kind: str, authority: str,
) -> int:
    cursor = db.execute(
        "INSERT INTO Sources(url, title, publisher, kind, authority) VALUES (?, ?, ?, ?, ?)",
        (url, title, publisher, kind, authority),
    )
    return cursor.lastrowid


def add_version(
    db: sqlite3.Connection, *, source: int, revision: str, checked_at: str,
    file_format: str, term: str | None = None,
) -> int:
    cursor = db.execute(
        """INSERT INTO SourceVersions(source, revision, checked_at, format, term)
           VALUES (?, ?, ?, ?, ?)""",
        (source, revision, checked_at, file_format, term),
    )
    return cursor.lastrowid


def field_evidence(db: sqlite3.Connection, record: int, field: str) -> list[sqlite3.Row]:
    """İnceleme için tüm dayanakları döndürür. Yayın izni kararı vermez."""
    return db.execute(
        """SELECT s.url, s.authority, v.revision, v.checked_at, v.term AS source_term,
                  e.term, e.locator, e.scope, e.status, e.reviewed_at, e.valid_until, e.version,
                  e.valid_from, e.identity_version, e.institution_active, e.access_ok, e.observed_value
           FROM Evidence e
           JOIN SourceVersions v ON v.id = e.version
           JOIN Sources s ON s.id = v.source
           WHERE e.record = ? AND e.field = ?
           ORDER BY e.id""",
        (record, field),
    ).fetchall()


def _instant(value: str, *, end: bool = False) -> datetime:
    """Gün sınırlarını UTC'de yorumla. Saat verilmişse zaman dilimi zorunlu."""
    if len(value) == 10:
        day = date.fromisoformat(value)
        return datetime.combine(day, time.max if end else time.min, timezone.utc)
    instant = datetime.fromisoformat(value)
    if instant.tzinfo is None:
        raise ValueError("Saat dilimi eksik.")
    return instant.astimezone(timezone.utc)


def add_usage_decision(
    db: sqlite3.Connection, version: int, action: str, *, scope: str, state: str,
    decided_at: datetime, reviewer_ref: str, basis: str, record: int | None = None,
    field: str | None = None, content_key: str | None = None, expires_at: datetime | None = None,
    license_name: str | None = None, terms_url: str | None = None, attribution: str | None = None,
) -> int:
    """Kararı önceki satıra dokunmadan ekle. Kapsam bileşimini SQL de denetler."""
    if decided_at.utcoffset() is None or (expires_at and expires_at.utcoffset() is None):
        raise ValueError("Karar tarihi saat dilimi gerektirir.")
    if not reviewer_ref.strip() or not basis.strip():
        raise ValueError("İnceleyen kodu ve gerekçe zorunlu.")
    if field is not None:
        row = db.execute("SELECT kind FROM Records WHERE id=?", (record,)).fetchone()
        if not row or field not in FIELDS[row[0]]:
            raise ValueError("İzin alanı kayıt türüyle uyuşmuyor.")
    if content_key is not None and (not content_key.strip() or content_key != content_key.strip()):
        raise ValueError("İçerik anahtarı belirsiz.")
    return db.execute("""
        INSERT INTO UsageDecisions(version,action,scope,state,decided_at,reviewer_ref,basis,
                                   record,field,content_key,expires_at,license,terms_url,attribution)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
    """, (version, action, scope, state, decided_at.isoformat(), reviewer_ref, basis,
          record, field, content_key, expires_at.isoformat() if expires_at else None,
          license_name, terms_url, attribution)).lastrowid


def usage_allowed(
    db: sqlite3.Connection, version: int, action: str, *, at: datetime,
    record: int | None = None, field: str | None = None, content_key: str | None = None,
) -> bool:
    """Her ilgili kapsamın son kararını ayrı uygula. Kapsamsız istek tüm sürümdür."""
    if action not in ACTIONS or at.utcoffset() is None:
        return False
    if content_key is not None and (not content_key.strip() or content_key != content_key.strip()):
        return False
    if record is None and field is not None:
        return False
    if record is not None:
        item = db.execute("SELECT kind FROM Records WHERE id=?", (record,)).fetchone()
        if not item or (field is not None and field not in FIELDS[item[0]]):
            return False
    decisions = db.execute("""
        SELECT scope, record, field, content_key, state, decided_at, expires_at, reviewer_ref, basis
        FROM UsageDecisions WHERE version=? AND action=?
    """, (version, action))
    latest = {}
    try:
        for scope, target, column, key, state, start, expiry, reviewer, basis in decisions:
            instant = _instant(start)
            if instant > at:
                continue
            # Kısmi kısıtları belgenin veya kaydın tamamını isteyerek aşma.
            if scope in ("field", "record"):
                if record is None:
                    return False
                if target != record:
                    continue
                if scope == "field":
                    if field is None or column not in FIELDS[item[0]]:
                        return False
                    if column != field:
                        continue
            if scope == "content":
                if content_key is None or not key.strip() or key != key.strip():
                    return False
                if key != content_key:
                    continue
            if scope not in ("legacy", "version", "record", "field", "content"):
                return False
            # Eski karar ancak aynı sürüm için yeni, açık bir genel kararla yenilenir.
            level = "version" if scope == "legacy" else scope
            previous = latest.get(level)
            if previous and instant < previous[0]:
                continue
            allowed = (scope != "legacy" and state == "allowed"
                       and bool(reviewer and reviewer.strip() and basis and basis.strip())
                       and (expiry is None or at <= _instant(expiry, end=True)))
            latest[level] = instant, allowed and (not previous or instant != previous[0])
    except (ValueError, OverflowError):
        return False
    return bool(latest) and all(ok for _, ok in latest.values())


def _permitted(db, record, field, action, at, term):
    if at.utcoffset() is None or (term is not None and not term.strip()):
        return
    row = db.execute("""
        SELECT kind FROM Records WHERE id=? AND state='verified' AND origin='real'
    """, (record,)).fetchone()
    if not row or field not in FIELDS[row[0]]:
        return
    evidence = field_evidence(db, record, field)
    if any(e["status"] == "conflict" and e["term"] == term for e in evidence):
        return
    # Pilot kapsamını sorgu dönemi değil, alanın tüm kanıt geçmişi belirler.
    anchors = [e for e in evidence if e["authority"] == "directory"]
    for item in evidence:
        if item["authority"] != "official" or item["status"] != "verified":
            continue
        if anchors and (row[0], field) in _STABLE and (
            len(anchors) != 1 or action != "display"
            or pilot_blocker(db, record, field, anchors[0], item, at)
        ):
            continue
        if item["term"] != term or item["source_term"] != term or item["access_ok"] == 0:
            continue
        try:
            checked = _instant(item["checked_at"])
            reviewed = _instant(item["reviewed_at"])
            if not checked <= reviewed <= at:
                continue
            if item["valid_from"] is not None and at < _instant(item["valid_from"]):
                continue
            if item["valid_until"] is not None and at > _instant(item["valid_until"], end=True):
                continue
        except (ValueError, OverflowError):
            continue
        if usage_allowed(db, item["version"], action, at=at, record=record,
                         field=field, content_key=item["scope"]):
            yield item, reviewed


def usable_evidence(
    db: sqlite3.Connection, record: int, field: str, *, action: str,
    at: datetime, term: str | None = None,
) -> list[sqlite3.Row]:
    """Güncel dayanak için bilinen geçerlilik sonu zorunludur."""
    return [item for item, _ in _permitted(db, record, field, action, at, term)
            if item["valid_until"] is not None]


# SQL adları yalnız bu sabit eşlemeden gelir. Üniversite ile şehir arasında FK yoktur.
_STABLE = {
    ("university", "name"): ("Universities", "university_name"),
    ("country", "name"): ("Countries", "location"),
    ("country", "code"): ("Countries", "location"),
    ("city", "name"): ("Cities", "location"),
    ("domain", "domain"): ("UniversityDomains", "domain"),
}


def _official_host_matches(db, record, kind, version, url):
    """Dizin sürümüne bağlı ROR kurumu ve onun alan adıyla karşılaştır."""
    try:
        parts = urlsplit(url)
        host = parts.hostname
        if parts.scheme != "https" or not host or parts.username is not None:
            return False
    except ValueError:
        return False
    rows = db.execute("""
        SELECT u.id, d.id, d.domain, u.country, city.country
        FROM ExternalIds x JOIN Universities u ON u.id=x.record
        JOIN UniversityDomains d ON d.university=u.id
        LEFT JOIN Cities city ON city.id=?
        WHERE x.version=? AND x.provider='ror'
    """, (record, version))
    for university, domain_id, domain, country, city_country in rows:
        matches = {"university": university == record, "domain": domain_id == record,
                   "country": country == record, "city": country == city_country}
        if not matches[kind]:
            continue
        if kind == "country" and host == "ec.europa.eu" and parts.path.startswith("/eurostat/"):
            return True
        if host == domain or host.endswith("." + domain):
            return True
    return False


def pilot_blocker(db, record, field, anchor, official, at, *, display=True):
    """Pilotun tek alanını hem dizin hem bağımsız kanıt üzerinden denetle."""
    kind, key, origin, state = db.execute(
        "SELECT kind,stable_key,origin,state FROM Records WHERE id=?", (record,)
    ).fetchone()
    if (kind, field) not in _STABLE:
        return "Teknik alan"
    if state == "conflict" or anchor["status"] == "conflict":
        return "Çelişkili bilgi"
    if (origin != "real" or anchor["authority"] != "directory"
            or anchor["scope"] != f"{kind}:{key}:{field}" or anchor["term"] is not None
            or anchor["source_term"] is not None):
        return "Geçersiz kapsam"
    table, category = _STABLE[kind, field]
    row = db.execute(f"SELECT {field} FROM {table} WHERE id=?", (record,)).fetchone()
    if not row or row[0] != anchor["observed_value"]:
        return "Çelişkili bilgi"
    if (state == "outdated" or anchor["status"] == "outdated" or anchor["access_ok"] == 0
            or anchor["institution_active"] == 0):
        return "Güncellik kontrolü gerekli"
    if not official:
        return "Resmî kanıt eksik"
    if (official["authority"] != "official" or official["scope"] != "institution"
            or official["identity_version"] != anchor["version"]
            or official["term"] is not None or official["source_term"] is not None
            or not _official_host_matches(db, record, kind, anchor["version"], official["url"])):
        return "Kaynak veya kapsam uyuşmuyor"
    if official["status"] == "conflict" or official["observed_value"] != row[0]:
        return "Çelişkili bilgi"
    if official["status"] == "outdated":
        return "Güncellik kontrolü gerekli"
    if official["status"] != "verified" or not official["reviewed_at"]:
        return "İnsan onayı bekliyor"
    try:
        review = _instant(official["reviewed_at"])
        checked = max(_instant(e["checked_at"]) for e in (anchor, official))
        if (not checked <= review <= at < next_review(category, review)
                or official["access_ok"] != 1 or official["institution_active"] != 1
                or (official["valid_from"] and at < _instant(official["valid_from"]))
                or (official["valid_until"] and at > _instant(official["valid_until"], end=True))):
            return "Güncellik kontrolü gerekli"
    except (TypeError, ValueError, OverflowError):
        return "Güncellik kontrolü gerekli"
    required = ("acquire", "store")
    current = (*required, "display") if display else required
    for item in (anchor, official):
        for moment, actions in ((review, required), (at, current)):
            for action in actions:
                if not usage_allowed(db, item["version"], action, at=moment, record=record,
                                     field=field, content_key=item["scope"]):
                    return "Kullanım izni eksik"
    return None


def observed_information(db: sqlite3.Connection, record: int, field: str, *,
                         at: datetime, action: str = "display") -> list[dict]:
    """Yalnız dönemsiz, tarihsiz ve iki kaynaktan incelenmiş sabit alanlar."""
    row = db.execute("SELECT kind FROM Records WHERE id=?", (record,)).fetchone()
    if not row or (row[0], field) not in _STABLE:
        return []
    table, category = _STABLE[row[0], field]
    value = db.execute(f"SELECT {field} FROM {table} WHERE id=?", (record,)).fetchone()
    if not value or not value[0].strip():
        return []
    if db.execute("""
        SELECT 1 FROM Evidence WHERE record=? AND field=? AND term IS NULL
          AND (institution_active=0 OR (status='verified' AND observed_value IS NOT NULL
                                       AND observed_value<>?)) LIMIT 1
    """, (record, field, value[0])).fetchone():
        return []
    result = []
    for item, reviewed in _permitted(db, record, field, action, at, None):
        if (item["scope"] != "institution" or item["valid_until"] is not None
                or item["institution_active"] != 1 or item["access_ok"] != 1
                or item["observed_value"] != value[0]):
            continue
        second = db.execute("""
            SELECT b.checked_at FROM SourceVersions a JOIN SourceVersions b ON b.source <> a.source
            JOIN Sources s ON s.id=b.source
            WHERE a.id=? AND b.id=? AND s.authority IN ('official','directory')
              AND b.term IS NULL AND NOT EXISTS (
                SELECT 1 FROM Evidence WHERE version IN (a.id,b.id) AND access_ok=0
              )
        """, (item["version"], item["identity_version"])).fetchone()
        try:
            if not second or _instant(second[0]) > reviewed:
                continue
            due = next_review(category, reviewed)
        except (ValueError, OverflowError):
            continue
        if at < due:
            result.append({"value": value[0], "url": item["url"], "reviewed_at": reviewed,
                           "next_review_at": due, "status": "Son doğrulamada gözlendi"})
    return result


def url_comparison_key(url: str) -> str:
    """Yalnız şema ve DNS adını küçük harfe çevir. Adresi kaynağa geri yazma."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username is not None:
        raise ValueError("Açık HTTP(S) kaynak adresi gerekli.")
    rest = url[url.index("://") + 3 + len(parts.netloc):]
    return parts.scheme + "://" + parts.netloc.lower() + rest
