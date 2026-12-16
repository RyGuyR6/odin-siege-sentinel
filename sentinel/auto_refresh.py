"""Best-effort automatic Ubisoft refresh requests following normal watch scans.

No extra profile GET: reuse scan response. API remains final authority.
"""
import logging
from datetime import datetime, timezone

from .eligibility import eligible_wait, priority_refresh
from .statscc import StatsCCError

log = logging.getLogger(__name__)


def profile_is_stale(profile: dict, now=None, stale_hours=24) -> bool:
    """Be conservative: skip profiles without a valid updated_at."""
    stamp = profile.get("updated_at")
    if not stamp:
        return False
    try:
        updated = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return False
    if updated.tzinfo is None:
        return False
    now = now or datetime.now(timezone.utc)
    return (now - updated).total_seconds() >= stale_hours * 3600


async def maybe_auto_refresh(api, store, profile, *, enabled=True, now=None,
                             daily_limit=5, monthly_limit=100, stale_hours=24):
    """Attempt at most one POST per player in 24h, with persisted spend caps.

    Return a status label for logs; reserve attempt before making the request.
    A rejected POST is still counted. Only the provider can know about queued jobs.
    """
    if not enabled:
        return "disabled"
    if not profile_is_stale(profile, now=now, stale_hours=stale_hours):
        return "fresh-or-unknown"
    profile_id = str(profile.get("id") or "")
    if not profile_id:
        return "missing-id"
    normal, priority = await api.update_intervals()
    wait = eligible_wait(profile, priority if priority_refresh(profile) else normal, now=now)
    if wait > 0:
        return "provider-cooldown"
    if store.update_request_wait(profile_id, now=now) > 0:
        return "manual-cooldown"
    if not store.reserve_auto_refresh(profile_id, now=now, daily_limit=daily_limit,
                                      monthly_limit=monthly_limit, min_hours=24):
        return "auto-budget-or-cooldown"
    try:
        await api.request_profile_update(profile_id)
        store.mark_update_requested(profile_id, now=now)
        return "queued"
    except StatsCCError as exc:
        log.info("Automatic profile update skipped/rejected for %s: %s", profile_id, exc)
        return "provider-rejected"
