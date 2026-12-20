"""Ağ erişimi olmayan pilot. Varsayılan çalışma salt okunur."""

import argparse
import json
from collections import Counter
from dataclasses import replace
from datetime import datetime, timezone

from .config import settings
from .ingestion import Candidate, NEXT, TABLES, dry_run


CHECKS = {
    "014weej12": "2026-12-17T00:11:56.279966+03:00",
    "02kkvpp62": "2026-12-17T00:11:56.781008+03:00",
    "I201799495": "2026-12-17T00:11:57.528591+03:00",
    "I62916508": "2026-12-17T00:11:58.394590+03:00",
    "Q756126": "2026-12-17T00:11:59.297097+03:00",
    "Q157808": "2026-12-17T00:12:00.349667+03:00",
}


def pilot():
    for item in _candidates():
        yield replace(item, inspected_on=CHECKS[item.url.rsplit("/", 1)[1].removesuffix(".json")])


def _candidates():
    for code, country, city, place, key, name, domain, ror, modified, alex, wiki, oldid in (
        ("TR", "Türkiye", "Ankara", "ankara", "tr-metu", "Orta Doğu Teknik Üniversitesi",
         "metu.edu.tr", "014weej12", "2026-02-24", "I201799495", "Q756126", "2569478829"),
        ("DE", "Almanya", "Münih", "muenchen", "de-tum", "Technical University of Munich",
         "tum.de", "02kkvpp62", "2026-12-14", "I62916508", "Q157808", "2579261123"),
    ):
        url = f"https://api.ror.org/v2/organizations/{ror}"
        revision = f"2.1/{modified}"
        location = "locations[0].geonames_details"
        yield Candidate("country", code, country, url, revision,
                        location + ".country_code, country_name", True)
        yield Candidate("city", place, city, url, revision, location + ".name, country_code",
                        True, code)
        yield Candidate("university", key, name, url, revision,
                        "names, " + location + ".country_code", True, code)
        yield Candidate("domain", domain, domain, url, revision, "domains, id", True, key)
        yield Candidate("external", ror, ror, url, revision, "id", True, key, "ror")
        yield Candidate("external", alex, alex, f"https://api.openalex.org/institutions/{alex}",
                        "2026-12-16T18:21:25", "id, ids.ror, ids.wikidata", True, key, "openalex")
        yield Candidate("external", wiki, wiki, f"https://www.wikidata.org/wiki/Special:EntityData/{wiki}.json",
                        "oldid=" + oldid, "QID, P6782, P10283", True, key, "wikidata")


def main():
    from .pilot_import import Approval, apply_plan, digest

    parser = argparse.ArgumentParser(description="Pilot aktarımı", allow_abbrev=False)
    parser.add_argument("--apply", metavar="ONAYLANAN_SHA256")
    parser.add_argument("--reviewer")
    parser.add_argument("--decided-at", type=datetime.fromisoformat)
    args = parser.parse_args()
    items = tuple(pilot())
    if args.apply is not None:
        if not args.reviewer or not args.decided_at:
            parser.error("İnceleyen kodu ve karar zamanı zorunlu.")
        approval = Approval(args.apply, args.reviewer, args.decided_at)
        backup = apply_plan(settings.database_file, items, approval)
        print(f"Aktarım tamamlandı. Yedek {backup.name}" if backup else "Aynı plan mevcut.")
        return
    if args.reviewer or args.decided_at:
        parser.error("Karar bilgileri yalnız açık aktarım komutuyla kullanılabilir.")
    print(json.dumps({"plan_sha256": digest(items)}))
    results = dry_run(settings.database_file, items, at=datetime.now(timezone.utc))
    for row in results:
        c = row.item
        print(json.dumps({
            "durum": row.status, "tür": c.kind, "değer": c.value, "anahtar": c.natural,
            "kaynak": c.url, "sürüm": c.revision, "bölüm": c.locator,
            "eşleşme": c.confirmed, "izin": row.permission, "hedef": TABLES[c.kind],
            "üst_kayıt": c.parent or None, "alanlar": c.fields,
            "izin_kapsamları": [c.scope(f) for f in c.fields], "bekleyen": NEXT[row.status],
        }, ensure_ascii=False))
    counts = Counter(r.status for r in results)
    print(json.dumps({s: counts[s] for s in NEXT}))


if __name__ == "__main__":
    main()
