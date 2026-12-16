"""Offline operational health and detection-to-outbox delivery tests."""
import asyncio
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timezone

from sentinel.storage import Store
from sentinel.detection import scan_watch
from sentinel.health import monitor_line, quota_summary
from sentinel.alerts import ban_record_embed


class FakeAPI:
    def __init__(self, profile):
        self.profile = profile

    async def get_profile(self, identifier, by_id=False):
        return self.profile


class TestHealth(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name) / "state.db")
        self.store = Store(self.path)
        self.base = {"id": "player", "username": "Example", "fetched_at": "2026-12-16T12:00:00Z",
                     "bans": [{"reason": "tos-breach", "created_at": "2024-08-06T10:00:00Z"}]}
        self.store.add(1, self.base)
        self.now = datetime(2026, 12, 16, 13, tzinfo=timezone.utc)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_failure_persists_and_success_clears(self):
        self.store.monitor_failure(1, "player", "HTTP 429", now=self.now)
        self.store.monitor_failure(1, "player", "HTTP 429", now=self.now)
        self.assertEqual(self.store.monitor_health_for(1)[0]["failure_count"], 2)
        self.store.close()
        self.store = Store(self.path)
        self.assertEqual(self.store.monitor_health_for(1)[0]["last_error"], "HTTP 429")
        self.assertIn("2 consecutive failure", monitor_line(self.store.monitor_health_for(1)[0]))
        self.store.monitor_success(1, "player", now=self.now)
        record = self.store.monitor_health_for(1)[0]
        self.assertEqual(record["failure_count"], 0)
        self.assertIsNone(record["last_error"])
        self.assertIsNotNone(record["last_success"])

    def test_guild_isolation_and_remove(self):
        self.store.add(2, self.base)
        self.store.monitor_failure(1, "player", "bad", now=self.now)
        self.assertEqual(self.store.monitor_health_for(2)[0]["failure_count"], 0)
        self.store.remove(1, "player")
        self.assertEqual(self.store.monitor_health_for(1), [])
        self.assertEqual(len(self.store.monitor_health_for(2)), 1)

    def test_actual_auto_budget_and_estimate_separated(self):
        self.assertEqual(self.store.auto_budget_usage(now=self.now), (0, 0))
        self.assertTrue(self.store.reserve_auto_refresh("player", now=self.now))
        self.assertEqual(self.store.auto_budget_usage(now=self.now), (1, 1))
        summary = quota_summary(1, 1, 5, 8)
        self.assertIn("NOT total", summary)
        self.assertIn("15.0/day", summary)
        self.assertIn("450/30-day", summary)
        self.assertIn("WARNING", quota_summary(0, 0, 100, 1))

    def test_new_record_queues_then_offline_delivery_ack(self):
        profile = dict(self.base, bans=[
            *self.base["bans"], {"reason": "tos-breach", "created_at": "2026-12-16T12:30:00Z"}
        ])
        row = self.store.watches_for(1)[0]
        detected = asyncio.run(scan_watch(FakeAPI(profile), self.store, row))
        self.store.monitor_success(1, "player", now=self.now)
        self.assertEqual(len(detected.new_records), 1)
        self.assertEqual(self.store.pending_count(1), 1)
        alert = self.store.pending()[0]
        import json
        embed = ban_record_embed(alert["username"], json.loads(alert["ban_json"]), alert["fetched_at"])
        self.assertTrue(embed.title)
        self.store.delivery_failed(alert, "simulated Discord send failure")
        self.store.close()
        self.store = Store(self.path)
        self.assertEqual(self.store.pending_count(1), 1)
        self.store.delivered(self.store.pending()[0])
        self.assertEqual(self.store.pending_count(1), 0)
        # Duplicate provider record must never requeue an acknowledged notification.
        self.assertEqual(asyncio.run(scan_watch(FakeAPI(profile), self.store, self.store.watches_for(1)[0])).new_records, ())
        self.assertEqual(self.store.pending_count(1), 0)


if __name__ == "__main__":
    unittest.main()
