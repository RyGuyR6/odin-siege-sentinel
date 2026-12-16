"""Present monitoring telemetry without implying provider freshness or quota certainty."""
from datetime import datetime, timezone
from .freshness import freshness


def short_age(timestamp, now=None):
    if not timestamp:
        return "never"
    now = now or datetime.now(timezone.utc)
    try:
        parsed = datetime.fromisoformat(str(timestamp).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return "unknown"
        hours = max(0, (now - parsed).total_seconds()) / 3600
        if hours < 1:
            return f"{round(hours * 60)}m ago"
        return f"{hours:.1f}h ago"
    except (ValueError, TypeError):
        return "unknown"


def monitor_line(row):
    failures = int(row["failure_count"])
    state = f"{failures} consecutive failure(s)" if failures else "no recorded failures"
    return (f"{row['username']} — last successful scan: {short_age(row['last_success'])}; "
            f"Stats.cc data: {freshness(row['fetched_at'])}; {state}")


def quota_summary(automatic_day, automatic_month, watch_count, poll_hours):
    daily = watch_count * 24 / poll_hours
    monthly = daily * 30
    warning = ("WARNING: projected scheduled polling alone may exceed Free daily/monthly limits."
               if daily > 250 or monthly > 5000 else
               "Scheduled polling estimate within Free limits; manual commands can still exceed them.")
    return (f"Automatic Ubisoft update attempts: {automatic_day}/5 today, {automatic_month}/100 this month.\n"
            f"Scheduled profile GET estimate: ~{daily:.1f}/day, ~{monthly:.0f}/30-day month "
            f"(Free: 250/day, 5,000/month).\n"
            "These are NOT total Stats.cc API usage counts. Check the Stats.cc dashboard.\n"
            + warning)
