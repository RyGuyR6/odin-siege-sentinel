"""Conservative preflight for Stats.cc on-demand profile updates.

This predicts the documented updated_at interval, not server-side queued jobs.
The API remains authoritative and may still return 409.
"""
from datetime import datetime, timezone


def eligible_wait(profile: dict, seconds: int, now=None) -> int:
    """Remaining whole seconds; 0 if profile update timestamp cannot establish a block."""
    now = now or datetime.now(timezone.utc)
    stamp = profile.get("updated_at")
    if not stamp:
        return 0
    try:
        updated = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
        if updated.tzinfo is None:
            return 0
    except (ValueError, TypeError):
        return 0
    return max(0, int(seconds - (now - updated).total_seconds() + 0.999))


def priority_refresh(profile: dict) -> bool:
    pos = profile.get("leaderboard_position")
    if isinstance(pos, int) and not isinstance(pos, bool) and 1 <= pos <= 100:
        return True
    return any(
        isinstance(item, dict) and item.get("entitlement") == "priority-refresh"
        for item in profile.get("entitlements") or []
    )
