"""Unit tests for conservative Stats.cc refresh eligibility."""
import unittest
from datetime import datetime, timezone, timedelta
from sentinel.eligibility import eligible_wait, priority_refresh


class TestEligibility(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 16, 14, tzinfo=timezone.utc)

    def test_recent_updated_at_is_blocked(self):
        p = {"updated_at": "2026-12-16T13:55:00Z"}
        self.assertEqual(eligible_wait(p, 900, now=self.now), 600)

    def test_old_updated_at_is_eligible(self):
        self.assertEqual(eligible_wait({"updated_at": "2026-12-15T14:00:00Z"}, 900, now=self.now), 0)

    def test_unknown_timestamp_cannot_prevent_request(self):
        for stamp in (None, "", "garbled"):
            self.assertEqual(eligible_wait({"updated_at": stamp}, 900, now=self.now), 0)

    def test_priority_entitlement_or_leaderboard(self):
        self.assertTrue(priority_refresh({"entitlements": [{"entitlement": "priority-refresh"}]}))
        self.assertTrue(priority_refresh({"leaderboard_position": 100}))
        self.assertFalse(priority_refresh({"leaderboard_position": 101, "entitlements": []}))
        self.assertFalse(priority_refresh({"leaderboard_position": True}))
        self.assertFalse(priority_refresh({}))


if __name__ == "__main__":
    unittest.main()
