"""Offline automatic update and quota-budget tests; no provider or Discord traffic."""
import asyncio
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timezone, timedelta

from sentinel.auto_refresh import maybe_auto_refresh, profile_is_stale
from sentinel.statscc import StatsCCError
from sentinel.storage import Store


class FakeAPI:
    def __init__(self, error=None):
        self.calls = []
        self.error = error

    async def update_intervals(self):
        return (900, 300)

    async def request_profile_update(self, profile_id):
        self.calls.append(profile_id)
        if self.error:
            raise self.error


class TestAutomaticRefresh(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = str(Path(self.folder.name) / "state.db")
        self.store = Store(self.path)
        self.now = datetime(2026, 12, 16, 12, tzinfo=timezone.utc)
        self.stale = {
            "id": "player-one", "updated_at": "2026-12-15T01:00:00Z",
        }

    def tearDown(self):
        self.store.close()
        self.folder.cleanup()

    def run_update(self, api, profile=None, **kwargs):
        return asyncio.run(maybe_auto_refresh(
            api, self.store, profile or self.stale, now=self.now, **kwargs
        ))

    def test_no_extra_request_on_fresh_or_unknown(self):
        api = FakeAPI()
        self.assertEqual(self.run_update(api, {"id": "player-one", "updated_at": "2026-12-16T11:00:00Z"}), "fresh-or-unknown")
        self.assertEqual(self.run_update(api, {"id": "player-one"}), "fresh-or-unknown")
        self.assertEqual(api.calls, [])

    def test_disabled_does_not_request(self):
        api = FakeAPI()
        self.assertEqual(self.run_update(api, enabled=False), "disabled")
        self.assertEqual(api.calls, [])

    def test_request_only_once_per_day_and_across_restart(self):
        api = FakeAPI()
        self.assertEqual(self.run_update(api), "queued")
        self.assertEqual(self.run_update(api), "manual-cooldown")
        self.store.close()
        self.store = Store(self.path)
        self.assertEqual(self.run_update(api), "manual-cooldown")
        self.assertEqual(api.calls, ["player-one"])

    def test_provider_cooldown_precheck(self):
        api = FakeAPI()
        profile = {"id": "player-one", "updated_at": "2026-12-16T11:00:00Z"}
        self.assertEqual(self.run_update(api, profile, stale_hours=0), "provider-cooldown")
        self.assertEqual(api.calls, [])

    def test_rejected_post_still_spends_budget_and_backoffs(self):
        api = FakeAPI(StatsCCError("too soon"))
        self.assertEqual(self.run_update(api), "provider-rejected")
        self.assertEqual(self.run_update(api), "auto-budget-or-cooldown")
        self.assertEqual(len(api.calls), 1)

    def test_daily_and_monthly_budget_across_profiles(self):
        api = FakeAPI()
        # Different stale profile IDs; verify a strict shared budget.
        for i in range(3):
            self.assertEqual(self.run_update(
                api, {"id": f"player-{i}", "updated_at": self.stale["updated_at"]},
                daily_limit=2, monthly_limit=2
            ), "queued" if i < 2 else "auto-budget-or-cooldown")
        self.assertEqual(len(api.calls), 2)

    def test_timestamp_safety(self):
        self.assertFalse(profile_is_stale({"updated_at": "broken"}, now=self.now))
        self.assertFalse(profile_is_stale({"updated_at": None}, now=self.now))
        self.assertTrue(profile_is_stale(self.stale, now=self.now))


if __name__ == "__main__":
    unittest.main()
