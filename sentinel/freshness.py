"""Report stored provider data freshness without assuming a lookup updates Ubisoft."""
from datetime import datetime, timezone

def freshness(timestamp: str | None, *, now: datetime | None = None, stale_hours: int = 24) -> str:
    if not timestamp:
        return "Unknown (no Stats.cc fetched_at)"
    try:
        fetched = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        if fetched.tzinfo is None:
            return "Unknown (timestamp missing timezone)"
        current = now or datetime.now(timezone.utc)
        age = max(0, (current - fetched).total_seconds() / 3600)
        return f"{'STALE' if age >= stale_hours else 'Fresh'} ({age:.1f}h old)"
    except (TypeError, ValueError, OverflowError):
        return "Unknown (invalid Stats.cc timestamp)"
