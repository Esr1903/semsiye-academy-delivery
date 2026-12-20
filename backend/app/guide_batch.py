"""Tek inceleme kararıyla yalnız proje rehberlerini yerel kullanıma açar."""

import argparse
import json
import os
import tempfile
from datetime import datetime, timezone

from . import guides
from .chunking import LOCAL_ACTIONS, Settings, chunks
from .config import PROJECT_ROOT
from .freshness import REVIEW_DAYS, next_review

FILE = PROJECT_ROOT / "data/local/guide-batch-v1.json"
# 18 rehberin incelenen tam görünümü. Yeni metin eski kararın kapsamına giremez.
REVIEWED = "fa7cb5fe357f6bba03dcb1c4800e5497ef6a663874b1c18ad1e9145a9935111b"
CANDIDATES = ("G13", "G14", "G15", "G16", "G17", "G18")
BASIS = ("Projenin özgün yönlendirme metni. Kaynak adresi ve bölüm yalnız atıf içindir. "
         "Üçüncü taraf sayfaları, kurumsal olguların yeniden kullanımı ve dışa gönderim kapsam dışı.")
SETTINGS = Settings()


CARDS = PROJECT_ROOT / "data/guides/academic.v1.json"
CARD_DIGEST = "75b610a8fb217a293ac045fe7737a32fceed13e3aded1881d9455bdd12edb8df"
CARD_BASIS = ("ODTÜ ve TUM için tekil olgu ile korunan anlatım ayrımı "
              "(FSEK m. 1/B, 6 ve Ek 8, UrhG §§ 2, 87b ve birimlerin kullanım koşulları). "
              "Yalnız projenin özgün kartlarında yerel akademik indeksleme ve RAG. "
              "Kaynak metni, derleme, otomatik uygunluk ve harici gönderim kapsam dışı. "
              "İnceleme kaydı DATA_USAGE_POLICY.md, TASK-005.3.1.")
LABELS = {"historical": "Geçmiş başvuru", "term_specific": "Döneme özgü tarife",
          "term_unknown": "Dönem belirsiz"}


def _academic(drafts):
    raw = json.loads(CARDS.read_text(encoding="utf-8"), object_pairs_hook=guides._unique_keys)
    if guides.digest(raw) != CARD_DIGEST:
        raise ValueError("İncelenen kartlar değişti.")
    cards = []
    for doc in drafts:
        if doc["id"] not in raw:
            continue
        entry = raw[doc["id"]]
        label = LABELS[doc["validity"]]
        if doc["term"]:
            label += " · " + doc["term"]
        # Kontrol günü için saat bilinmiyor. En erken UTC sınırını kullan.
        start = datetime.fromisoformat(doc["checked"]).replace(tzinfo=timezone.utc)
        due = next_review(entry["category"], start)
        body = (f"{label} · Kontrol {doc['checked']}. {entry['fact']} "
                f"Öneri — {entry['advice']}")
        cards.append(dict(doc, body=body, keep_together=True, eligibility=False,
                          review_due=due.isoformat()))
    if not cards or len(cards) != len(raw):
        raise ValueError("Akademik kartlar rehberlerle uyuşmuyor.")
    return cards


def academic_plan(drafts):
    """Karar yazmadan yalnız öneri ve henüz onaylanmamış kartları döndür."""
    if guides.digest(drafts) != REVIEWED:
        raise ValueError("İncelenen rehberler değişti. Yeni inceleme gerekli.")
    cards = _academic(drafts)
    proposal = {
        "reviewed_sha256": REVIEWED, "cards_sha256": CARD_DIGEST,
        "scope": "academic_card", "basis": CARD_BASIS, "settings": SETTINGS.metadata(),
        "documents": {d["id"]: guides.digest(d) for d in cards},
        "review_due": {d["id"]: d["review_due"] for d in cards},
        "permissions": {**dict.fromkeys(LOCAL_ACTIONS, True), "send": False},
    }
    return proposal, cards


def _prepare(drafts, academic):
    return academic_plan(drafts) if academic else (plan(drafts), drafts)


def plan(drafts):
    if guides.digest(drafts) != REVIEWED:
        raise ValueError("İncelenen rehberler değişti. Yeni inceleme gerekli.")
    candidates = [d for d in drafts if d["id"] in CANDIDATES]
    if tuple(d["id"] for d in candidates) != CANDIDATES or any(
        d["validity"] != "link_only" or d["term"] is not None or not d["sources"]
        for d in candidates
    ):
        raise ValueError("Proje yönlendirmesi kapsamı uyuşmuyor")
    return {
        "reviewed_sha256": REVIEWED, "scope": "project_guide", "basis": BASIS,
        "documents": {d["id"]: guides.digest(d) for d in candidates},
        "settings": SETTINGS.metadata(), "review_category": "academic_lab",
        "review_days": REVIEW_DAYS["academic_lab"],
        "permissions": {**dict.fromkeys(LOCAL_ACTIONS, True), "send": False},
    }


def _materialize(drafts, decision, now, academic=False):
    proposal, documents = _prepare(drafts, academic)
    key = guides.digest(proposal)
    at = datetime.fromisoformat(decision["approved_at"])
    if (decision["plan_sha256"] != key or not decision["reviewer"].strip()
            or guides.digest(decision["proposal"]) != key
            or at.utcoffset() is None or at > now
            or (not academic and now >= next_review(proposal["review_category"], at))):
        raise ValueError("Onay eksik, süresi geçmiş veya planla uyuşmuyor")
    selected, pieces = [], []
    for doc in documents:
        if doc["id"] not in proposal["documents"]:
            continue
        if academic and at >= datetime.fromisoformat(doc["review_due"]):
            raise ValueError("Kartın yeniden inceleme zamanı geldi.")
        if at.date().isoformat() < doc["checked"]:
            raise ValueError("Onay kaynak kontrolünden önce olamaz")
        # Doğrulanan kapsam yalnız özgün rehberdir. Kaynak izinleri değişmez.
        guide = dict(doc, source_permissions=doc["permissions"], verification="verified",
                     permissions=proposal["permissions"], plan_sha256=key,
                     scope=proposal["scope"], basis=proposal["basis"])
        selected.append(guide)
        pieces.extend(chunks(guide, SETTINGS))
    return selected, pieces


def _file(academic):
    # İki karar aynı biçimdedir. İlki değişmeden, bağımsız olarak iptal edilebilir.
    return FILE.with_name("academic-batch-v1.json") if academic else FILE


def _read(academic=False):
    try:
        return json.loads(_file(academic).read_text(encoding="utf-8"), object_pairs_hook=guides._unique_keys)
    except FileNotFoundError:
        return None


def _active(drafts, academic):
    """Dosya tek başına izin kanıtı değildir. Her okumada güncel kapsamı yeniden kur."""
    try:
        saved = _read(academic)
        if (not saved or saved["state"] != "approved"
                or guides.digest(saved["decision"]) != saved["decision_sha256"]):
            return [], []
        now = datetime.now(timezone.utc)
        selected, pieces = _materialize(drafts, saved["decision"], now, academic)
        if guides.digest(saved["chunks"]) != guides.digest(pieces):
            return [], []
        if academic:
            # Önce tüm kararın bütünlüğü, ardından her kartın kendi vadesi.
            selected = [d for d in selected if now < datetime.fromisoformat(d["review_due"])]
            ids = {d["id"] for d in selected}
            pieces = [c for c in pieces if c["document_id"] in ids]
        return selected, pieces
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return [], []


def active(drafts):
    documents, pieces = _active(drafts, False)
    cards, extra = _active(drafts, True)
    return documents + cards, pieces + extra


def load_chunks():
    return active(guides.load_drafts())[1]


def _write(payload, *, replace=False, academic=False):
    target = _file(academic)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.NamedTemporaryFile(dir=target.parent, delete=False, mode="w", encoding="utf-8")
    name = tmp.name
    try:
        with tmp as stream:
            json.dump(payload, stream, ensure_ascii=False, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        if replace:
            os.replace(name, target)
        else:
            # Eşzamanlı veya tekrarlı çağrıda mevcut kararı ezme.
            os.link(name, target)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def approve(key, reviewer, *, academic=False):
    drafts = guides.load_drafts()
    proposal, _ = _prepare(drafts, academic)
    if key != guides.digest(proposal) or not reviewer.strip():
        raise ValueError("Plan özeti veya inceleme kodu geçersiz")
    previous = _read(academic)
    if previous is not None:
        if (previous["decision"]["reviewer"] == reviewer and _active(drafts, academic)[0]):
            return "Aynı onay zaten etkin."
        raise ValueError("Önceki karar farklı, geçersiz veya iptal edilmiş")
    now = datetime.now(timezone.utc)
    decision = dict(plan_sha256=key, proposal=proposal, reviewer=reviewer, approved_at=now.isoformat())
    selected, pieces = _materialize(drafts, decision, now, academic)
    _write(dict(state="approved", decision=decision, decision_sha256=guides.digest(decision),
                chunks=pieces), academic=academic)
    return f"Yerel rehber: {len(selected)}, parça: {len(pieces)}"


def revoke(key, *, academic=False):
    # Kaynak dosyası daha sonra değişse bile eski izin iptal edilebilir.
    previous = _read(academic)
    if not previous or previous["decision"]["plan_sha256"] != key:
        raise ValueError("Bu plana ait onay bulunamadı")
    if previous["state"] == "approved":
        _write(dict(state="revoked", decision=previous["decision"], decision_sha256=previous["decision_sha256"],
                    revoked_at=datetime.now(timezone.utc).isoformat(), chunks=[]), replace=True, academic=academic)


def main():
    parser = argparse.ArgumentParser(description="Yerel rehberler için tek toplu karar")
    parser.add_argument("--academic", action="store_true", help="Yalnız akademik bilgi kartları")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--approve", metavar="SHA256")
    action.add_argument("--revoke", metavar="SHA256")
    args = parser.parse_args()
    if args.revoke is not None:
        revoke(args.revoke, academic=args.academic)
        print("Toplu izin kapalı.")
        return
    drafts = guides.load_drafts()
    proposal, documents = _prepare(drafts, args.academic)
    key = guides.digest(proposal)
    print("Plan SHA-256", key)
    print(proposal["basis"])
    if not args.academic:
        print("Yeniden inceleme süresi (gün)", proposal["review_days"])
    for d in documents:
        print(d["id"], "aday" if d["id"] in proposal["documents"] else "kapalı",
              d["title"], d["term"] or d["validity"], *(s["ref"] for s in d["sources"]))
        if args.academic:
            print(d["body"], "Yeniden inceleme", d["review_due"])
            for src in d["sources"]:
                print(src["ref"], src["url"], src["section"])
    if args.approve is not None:
        if args.approve != key:
            parser.error("Plan özeti değişti")
        if args.academic and datetime.now(timezone.utc) >= datetime.fromisoformat(
                min(proposal["review_due"].values())):
            parser.error("Kartlardan en az biri yeniden incelenmeli. Onay kaydedilmedi.")
        print("Yalnız yerel edinim, saklama, gösterim, indeksleme ve RAG. Gönderim kapalı.")
        reviewer = input("Toplu onay için kişisel olmayan inceleme kodu (boş giriş iptal): ").strip()
        if reviewer:
            print(approve(key, reviewer, academic=args.academic))
    else:
        print("Etkin yerel parça", len(_active(drafts, args.academic)[1]))


if __name__ == "__main__":
    main()
