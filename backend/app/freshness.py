"""İnsan kontrolünden hesaplanan vade. Ağ veya zamanlayıcı kullanmaz."""

from datetime import datetime, timedelta, timezone

REVIEW_DAYS = {
    "university_name": 365, "location": 365, "domain": 180,
    "program": 90, "academic_lab": 90, "admission": 30,
    "tuition": 30, "scholarship": 7, "research_internship": 3,
}


def next_review(category: str, reviewed_at: datetime, *, closes_at: datetime | None = None,
                changed: bool = False) -> datetime:
    """Son başarılı kontrolden sonraki ilk vade. Değişiklikte hemen kontrol gerekir."""
    if reviewed_at.utcoffset() is None or (closes_at and closes_at.utcoffset() is None):
        raise ValueError("Saat dilimi gerekli.")
    start = reviewed_at.astimezone(timezone.utc)
    due = start + timedelta(days=REVIEW_DAYS[category])
    if changed:
        return start
    if closes_at is None:
        return due
    end = closes_at.astimezone(timezone.utc)
    if category in {"admission", "tuition", "scholarship", "research_internship"}:
        week = end - timedelta(days=7)
        final = end - timedelta(hours=48)
        due = min(due, week if start < week else start + timedelta(days=1))
        due = min(due, final if start < final else start)
    return min(due, end)


def review_required(category: str, reviewed_at: datetime, *, at: datetime,
                    closes_at: datetime | None = None, changed: bool = False,
                    access_ok: bool = True) -> bool:
    """Son 48 saatte yalnız gösterim anındaki başarılı teyidi kabul et."""
    if not access_ok or changed or at.utcoffset() is None or reviewed_at.utcoffset() is None:
        return True
    if reviewed_at > at or (closes_at and (closes_at.utcoffset() is None or at >= closes_at)):
        return True
    return at != reviewed_at and at >= next_review(category, reviewed_at, closes_at=closes_at)
