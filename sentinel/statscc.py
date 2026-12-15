"""Stats.cc read-only profile client."""
from urllib.parse import quote
import httpx

BASE = "https://api.stats.cc/siege/v2/profiles"

class StatsCCError(Exception):
    pass

class StatsCC:
    def __init__(self, key: str):
        self.key = key.strip()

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
