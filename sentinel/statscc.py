"""Stats.cc read-only profile client."""
from urllib.parse import quote
from datetime import datetime, timezone, timedelta
import httpx

BASE = "https://api.stats.cc/siege/v2/profiles"

class StatsCCError(Exception):
    pass

class StatsCC:
    def __init__(self, key: str):
        self.key = key.strip()
        self._update_config = None
        self._update_config_at = None

    async def get_profile(self, identifier: str, by_id: bool = False) -> dict:
        # Usernames require percent-encoding; IDs are stable for polling.
        suffix = quote(identifier, safe="")
        url = f"{BASE}/{suffix}" if by_id else f"{BASE}/pc/{suffix}"
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.get(
                url, params={"increment_views": "false"},
                headers={"x-api-key": self.key}
            )
        if response.status_code == 403:
            raise StatsCCError("Profile not permitted in sandbox; add it as a test profile.")
        if response.status_code == 429:
            raise StatsCCError("Stats.cc rate limit reached.")
        if response.status_code >= 400:
            raise StatsCCError(f"Stats.cc returned HTTP {response.status_code}")
        data = response.json()
        if not isinstance(data, dict) or not data.get("id"):
            raise StatsCCError("Unexpected Stats.cc response.")
        return data



    async def search_name(self, username: str):
        """Non-forced documented PC profile prefix search; do not fetch full profiles."""
        async with httpx.AsyncClient(timeout=8) as client:
            response = await client.get(
                f"{BASE}/search",
                params={"username": username, "platform": "pc",
                        "include_aliases": "false", "force": "false", "limit": 100},
                headers={"x-api-key": self.key},
            )
        # Return status and quota headers even when the request was rejected.
        return response.status_code, response.json() if response.status_code == 200 else None, response.headers

    async def update_intervals(self) -> tuple[int, int]:
        """Fetch published cooldown constants; cache for 15 minutes. Config is quota-free."""
        now = datetime.now(timezone.utc)
        if (self._update_config is not None and self._update_config_at is not None
                and now - self._update_config_at < timedelta(minutes=15)):
            return self._update_config
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.get(
                "https://api.stats.cc/siege/v2/config", headers={"x-api-key": self.key}
            )
        if response.status_code >= 400:
            raise StatsCCError(f"Stats.cc config returned HTTP {response.status_code}")
        try:
            rules = response.json()["constants"]["profile_update"]
            normal = int(rules["min_interval_seconds"])
            priority = int(rules["priority_min_interval_seconds"])
            if normal < 0 or priority < 0:
                raise ValueError("negative interval")
        except (KeyError, ValueError, TypeError, AttributeError) as exc:
            raise StatsCCError("Stats.cc config did not include valid refresh intervals.") from exc
        self._update_config = (normal, priority)
        self._update_config_at = now
        return self._update_config

    async def request_profile_update(self, profile_id: str) -> None:
        """Queue a Ubisoft refetch; 204 is accepted, not completed."""
        url = f"{BASE}/{quote(profile_id, safe='')}/update"
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.post(url, headers={"x-api-key": self.key})
        if response.status_code == 204:
            return
        try:
            kind = response.json().get("kind")
        except (ValueError, AttributeError):
            kind = None
        if response.status_code == 409 and kind == "profile_update_too_soon":
            raise StatsCCError("Stats.cc says this profile was updated or queued too recently. Try again later.")
        if response.status_code == 403 and kind == "missing_scope":
            raise StatsCCError("This API key lacks the profiles:update permission.")
        if response.status_code == 403 and kind == "profile_not_allowed":
            raise StatsCCError("This profile is not permitted by the Stats.cc application.")
        if response.status_code == 401:
            raise StatsCCError("Stats.cc API key rejected (HTTP 401).")
        if response.status_code == 429:
            raise StatsCCError("Stats.cc rate limit or quota reached. Try again later.")
        raise StatsCCError(f"Stats.cc update request returned HTTP {response.status_code}.")
