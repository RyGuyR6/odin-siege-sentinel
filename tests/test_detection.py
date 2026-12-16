"""End-to-end simulated watchlist scans: no network, Discord, or real bans."""
import asyncio
import tempfile
import unittest
from pathlib import Path

from sentinel.detection import scan_watch
from sentinel.storage import Store

class FakeStatsCC:
    def __init__(self, responses):
        self.responses = list(responses)
        self.lookups = []

    async def get_profile(self, identifier, by_id=False):
        self.lookups.append((identifier, by_id))
        next_result = self.responses.pop(0)
        if isinstance(next_result, Exception):
            raise next_result
        return next_result

class TestDetection(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.store = Store(str(Path(self.folder.name) / "test.sqlite"))
        self.old = {"reason": "tos-breach", "created_at": "2024-08-06T10:47:46Z"}
        self.new = {"reason": "tos-breach", "created_at": "2026-12-15T21:00:00Z"}
        self.baseline = {"id": "profile-123", "username": "Sample", "bans": [self.old],
                         "fetched_at": "2026-12-14T10:00:00Z"}
        self.store.add(10, self.baseline)

    def tearDown(self):
        self.store.close()
        self.folder.cleanup()

    def scan(self, api, guild_id=10):
        row = self.store.watches_for(guild_id)[0]
        return asyncio.run(scan_watch(api, self.store, row))

    def test_historical_bans_do_not_alert(self):
        api = FakeStatsCC([self.baseline])
        result = self.scan(api)
        self.assertEqual(result.new_records, ())
        self.assertEqual(api.lookups, [("profile-123", True)])

    def test_new_record_alerts_only_once_even_after_restart(self):
        changed = dict(self.baseline, username="RenamedPlayer",
                       bans=[self.old, self.new], fetched_at="2026-12-15T21:02:00Z")
        api = FakeStatsCC([changed, changed])
        result = self.scan(api)
        self.assertEqual(result.new_records, (self.new,))
        self.assertEqual(result.username, "RenamedPlayer")
        self.assertEqual(self.scan(api).new_records, ())
        self.assertEqual(self.store.watches_for(10)[0]["username"], "RenamedPlayer")

    def test_read_error_does_not_mutate_baseline(self):
        api = FakeStatsCC([RuntimeError("simulated provider outage"),
                           dict(self.baseline, bans=[self.old, self.new])])
        with self.assertRaisesRegex(RuntimeError, "provider outage"):
            self.scan(api)
        self.assertEqual(self.scan(api).new_records, (self.new,))

    def test_mismatched_profile_id_rejected(self):
        other = dict(self.baseline, id="different-profile", bans=[self.old, self.new])
        api = FakeStatsCC([other])
        with self.assertRaisesRegex(ValueError, "unexpected profile ID"):
            self.scan(api)
        self.assertEqual(self.store.update(10, dict(self.baseline, bans=[self.old, self.new])), [self.new])

    def test_no_cross_server_deduplication(self):
        self.store.add(20, self.baseline)
        changed = dict(self.baseline, bans=[self.old, self.new])
        api = FakeStatsCC([changed, changed])
        self.assertEqual(self.scan(api, guild_id=10).new_records, (self.new,))
        self.assertEqual(self.scan(api, guild_id=20).new_records, (self.new,))

    def test_no_ban_records_does_not_create_alerts(self):
        profile = dict(self.baseline, bans=[], fetched_at="2026-12-15T21:00:00Z")
        self.assertEqual(self.scan(FakeStatsCC([profile])).new_records, ())

if __name__ == "__main__":
    unittest.main()
