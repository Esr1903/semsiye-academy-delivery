"""Tek onayla pilot incelemesi. Parametresiz kullanım yalnız planı gösterir."""

import argparse
import hashlib
import json
from datetime import datetime, timezone
from typing import NamedTuple

from . import database, pilot_import as imp, publication, repository as repo
from .config import settings
from .freshness import next_review
from .pilot import pilot


class Source(NamedTuple):
    publisher: str
    url: str
    checked: str
    revision: str
    terms: str
    basis: str


EU = Source("Eurostat", "https://ec.europa.eu/eurostat/statistics-explained/index.php?title=Tutorial%3ACountry_codes_and_protocol_order",
            "2026-12-17T03:04:49.825560+03:00", "oldid=710502",
            "https://ec.europa.eu/eurostat/help/copyright-notice",
            "Ülke kodu ve adı, kaynak gösterimi ve değişiklik bildirimi")
METU = Source("ODTÜ", "https://www.metu.edu.tr/tr/iletisim", "2026-12-17T03:04:53.251041+03:00",
              "gözlem/2026-12-17T03:04:53.251041+03:00",
              "https://www.metu.edu.tr/tr/bilisim-etigi",
              "Yalnız elle karşılaştırılan ROR olgusu ve bağlantı. Sayfa içeriği hariç.")
TUM = Source("TUM", "https://www.tum.de/en/about-tum/contact-directions/legal-notice",
             "2026-12-17T03:04:58.400476+03:00", "gözlem/2026-12-17T03:04:58.400476+03:00",
             "https://www.tum.de/en/about-tum/contact-directions/legal-notice",
             "Yalnız elle karşılaştırılan ROR olgusu ve bağlantı. Telifli içerik hariç.")


class Check(NamedTuple):
    key: str
    value: str
    source: Source
    locator: str
    reason: str


CHECKS = (
    Check("country:TR:code", "TR", EU, "TR / Code", "Kod aynen korundu."),
    Check("country:TR:name", "Türkiye", EU, "TR / Country language", "Yerel ad korundu."),
    Check("city:TR:ankara:name", "Ankara", METU, "İletişim / adres", "Şehir adı korundu."),
    Check("university:tr-metu:name", "Orta Doğu Teknik Üniversitesi", METU,
          "İletişim / sayfa başlığı", "Türkçe kurum adı korundu."),
    Check("domain:tr-metu:metu.edu.tr:domain", "metu.edu.tr", METU,
          "İletişim / URL", "www.metu.edu.tr adresinden www öneki çıkarıldı."),
    Check("country:DE:code", "DE", EU, "DE / Code", "Kod aynen korundu."),
    Check("country:DE:name", "Almanya", EU, "DE / Country language",
          "Deutschland için Türkçe karşılık kullanıldı."),
    Check("city:DE:muenchen:name", "Münih", TUM, "Legal Notice / Postal address",
          "Munich için Türkçe karşılık kullanıldı. Merkez adresi, kampüs genellemesi yok."),
    Check("university:de-tum:name", "Technical University of Munich", TUM,
          "Legal Notice / kurum adı", "İngilizce kurumsal ad korundu."),
    Check("domain:de-tum:tum.de:domain", "tum.de", TUM,
          "Legal Notice / URL", "www.tum.de adresinden www öneki çıkarıldı."),
)
ACTIONS = ("acquire", "store", "display")


def digest(items, checks):
    payload = dict(catalog=imp.digest(items), fields=checks, actions=ACTIONS, scope="field",
                   records=8, state="verified", label="Son doğrulamada gözlendi",
                   authority="official", active=True, accessible=True, valid_until=None)
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def _catalog(db, items, checks, now, repeat):
    # Önceki onay ile yeni inceleme farklı kararlardır.
    row = db.execute("""
        SELECT reviewer_ref,decided_at FROM UsageDecisions WHERE scope='content' LIMIT 1
    """).fetchone()
    if not row:
        raise ValueError("İlk aktarım eksik.")
    original = imp.Approval(imp.digest(items), row[0], datetime.fromisoformat(row[1]))
    imp.audit_catalog(db, items, original, now, state="verified" if repeat else "pending")
    anchors = {}
    for r in db.execute("""
        SELECT e.scope,e.record,e.field,e.version,e.observed_value,r.kind
        FROM Evidence e JOIN Records r ON r.id=e.record
        JOIN SourceVersions v ON v.id=e.version JOIN Sources s ON s.id=v.source
        WHERE s.authority='directory'
    """):
        if (r["kind"], r["field"]) in repo._STABLE:
            anchors[r["scope"]] = r
    if (len(anchors) != 10 or len(checks) != 10 or len({r["record"] for r in anchors.values()}) != 8
            or {c.key: c.value for c in checks} != {k: r["observed_value"] for k, r in anchors.items()}):
        raise ValueError("Pilot alanları veya değerleri değişmiş.")
    return anchors


def _versions(db, checks, repeat):
    versions = {}
    for s in dict.fromkeys(c.source for c in checks):
        if repeat:
            row = db.execute("""
                SELECT v.id FROM SourceVersions v JOIN Sources s ON s.id=v.source
                WHERE s.url=? AND s.authority='official' AND s.publisher=?
                  AND v.checked_at=? AND v.revision=? AND v.term IS NULL
            """, (s.url, s.publisher, s.checked, s.revision)).fetchone()
            if not row:
                raise ValueError("Resmî sürüm değişmiş.")
            versions[s] = row[0]
        else:
            source = repo.add_source(db, url=s.url, title=s.publisher, publisher=s.publisher,
                                     kind="institution", authority="official")
            versions[s] = repo.add_version(db, source=source, revision=s.revision,
                                           checked_at=s.checked, file_format="HTML")
    return versions


def _decide(db, check, anchor, version, approval, rights_ref, now, repeat):
    record, field = anchor["record"], anchor["field"]
    s = check.source
    basis = f"{s.basis} / {rights_ref} / {approval.plan}"
    attribution = f"{s.publisher} · {s.url} · {s.revision} · {check.reason}"
    for action in ACTIONS:
        if repeat:
            if not db.execute("""
                SELECT 1 FROM UsageDecisions WHERE version=? AND record=? AND field=?
                  AND scope='field' AND action=? AND state='allowed' AND reviewer_ref=?
                  AND decided_at=? AND basis=? AND terms_url=? AND attribution=?
            """, (version, record, field, action, approval.reviewer, approval.decided_at.isoformat(),
                  basis, s.terms, attribution)).fetchone():
                raise ValueError("Alan kararı veya onay geçmişi farklı.")
        else:
            repo.add_usage_decision(db, version, action, scope="field", record=record, field=field,
                                    state="allowed", reviewer_ref=approval.reviewer, basis=basis,
                                    terms_url=s.terms, attribution=attribution, decided_at=approval.decided_at)
    if repeat and not db.execute("""
        SELECT 1 FROM Evidence WHERE record=? AND field=? AND version=? AND valid_from IS NULL
    """, (record, field, version)).fetchone():
        raise ValueError("İnceleme geçmişi eksik.")
    publication.review_field(
        db, record=record, field=field, identity_version=anchor["version"], official_version=version,
        locator=check.locator, value=check.value, decision="verified", reviewed_at=approval.decided_at,
        reviewer_ref=approval.reviewer, reason=f"{check.reason} / {approval.plan}",
        active=True, accessible=True, at=now,
    )


def _validate(db, checks, anchors, versions, now):
    results = []
    for check in checks:
        anchor = anchors[check.key]
        record, field = anchor["record"], anchor["field"]
        version = versions[check.source]
        options = dict(record=record, field=field, content_key="institution", at=now)
        if any(repo.usage_allowed(db, version, action, **options) != (action in ACTIONS)
               for action in repo.ACTIONS):
            raise ValueError("İzin matrisi uyuşmuyor.")
        rows = repo.observed_information(db, record, field, at=now)
        if (len(rows) != 1 or rows[0]["url"] != check.source.url or rows[0]["value"] != check.value
                or rows[0]["status"] != "Son doğrulamada gözlendi" or rows[0]["next_review_at"] <= now):
            raise ValueError("Gözlem doğrulanamadı.")
        results.append(rows[0])
    imp._integrity(db)
    return results


def verify(path, items, checks, approval, rights_ref):
    """Tek onay tüm alanları, ilişkileri, erişim ve etkinlik teyitlerini kapsar."""
    if (not approval or approval.plan != digest(items, checks) or not approval.reviewer.strip()
            or not rights_ref.strip() or approval.decided_at.utcoffset() is None):
        raise ValueError("Plan onayı, inceleyen kodu ve hak incelemesi referansı gerekli.")
    sources = len({c.source for c in checks})
    final = dict(imp.TARGET, Sources=6 + sources, SourceVersions=6 + sources,
                 UsageDecisions=88, Evidence=28)
    with database.transaction(path) as db:
        now = datetime.now(timezone.utc)
        if approval.decided_at > now:
            raise ValueError("Gelecek tarihli onay.")
        for c in checks:
            start = repo._instant(c.source.checked)
            category = "domain" if c.key.startswith("domain:") else "location"
            if not start <= approval.decided_at <= now < next_review(category, start):
                raise ValueError("Kaynak kontrolü yenilenmeli.")
        counts = imp._counts(db)
        repeat = counts == final
        if not repeat and counts != imp.TARGET:
            raise ValueError("Beklenmeyen geçmiş veya izin değişikliği.")
        anchors = _catalog(db, items, checks, now, repeat)
        backup = None if repeat else imp._backup(path, db)
        versions = _versions(db, checks, repeat)
        for c in checks:
            _decide(db, c, anchors[c.key], versions[c.source], approval, rights_ref, now, repeat)
        if not repeat:
            # Bu geçiş dışarıdan ancak on gözlemin tamamı denetlendikten sonra görülebilir.
            for record in {a["record"] for a in anchors.values()}:
                db.execute("UPDATE Records SET state='verified' WHERE id=? AND state='pending'", (record,))
        if imp._counts(db) != final:
            raise ValueError("Doğrulama satır sayıları farklı.")
        results = _validate(db, checks, anchors, versions, datetime.now(timezone.utc))
    return backup, results


def main():
    parser = argparse.ArgumentParser(description="Pilot doğrulama planı", allow_abbrev=False)
    parser.add_argument("--apply", metavar="ONAYLANAN_SHA256")
    parser.add_argument("--reviewer")
    parser.add_argument("--rights-ref")
    parser.add_argument("--decided-at", type=datetime.fromisoformat)
    args = parser.parse_args()
    items = tuple(pilot())
    if args.apply is None:
        print(digest(items, CHECKS))
        print("Her alan için öneri:", ", ".join(ACTIONS))
        for s in dict.fromkeys(c.source for c in CHECKS):
            print(s.publisher, s.url, s.revision, s.checked, s.terms, s.basis, sep=" | ")
        for c in CHECKS:
            print(c.key, c.value, c.source.publisher, c.locator, c.reason, sep=" | ")
        return
    if not all((args.reviewer, args.rights_ref, args.decided_at)):
        parser.error("Eksik onay bilgisi.")
    if args.apply != digest(items, CHECKS):
        parser.error("Plan özeti değişmiş.")
    print("Plan", args.apply)
    print("İki kurumun etkinliğini, kaynak erişimini, değerleri ve kullanım dayanağını teyit edin.")
    print("10 alan, 30 işlem izni ve 8 kayıt birlikte doğrulanacak. Belirsizlikte iptal edin.")
    if input("Planın tamamını onaylamak için ONAY yazın: ").strip() != "ONAY":
        parser.error("Onay verilmedi.")
    approval = imp.Approval(args.apply, args.reviewer, args.decided_at)
    backup, results = verify(settings.database_file, items, CHECKS, approval, args.rights_ref)
    print(f"Yedek {backup.name}" if backup else "Aynı doğrulama mevcut.")
    print(f"{len(results)} alan kontrol edildi.")


if __name__ == "__main__":
    main()
