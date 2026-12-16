"""Verify Asgard-branded embeds remain accurate and safely qualified."""
import unittest

from sentinel.alerts import ASGARD_GOLD, ban_record_embed


class TestBanEmbed(unittest.TestCase):
    def test_record_is_qualified_and_branded(self):
        record = {"reason": "tos-breach", "created_at": "2024-09-27T10:21:01Z"}
        embed = ban_record_embed("MHQ..", record, "2026-12-15T23:00:00Z")
        data = embed.to_dict()
        self.assertEqual(data["color"], ASGARD_GOLD)
        self.assertIn("ASGARD", data["title"])
        self.assertNotIn("RAVEN", data["title"].upper() + data["description"].upper() + data["footer"]["text"].upper())
        self.assertIn("NEW BAN RECORD OBSERVED", data["description"])
        fields = {f["name"]: f["value"] for f in data["fields"]}
        self.assertEqual(fields["⚔️  PROVIDER REASON"], "tos-breach")
        self.assertEqual(fields["ᛟ  WATCHED WARRIOR"], "**MHQ..**")
        self.assertEqual(fields["⌛  EXPIRES AT"], "Not provided")
        self.assertEqual(fields["🔎  STATS.CC FETCHED AT"], "2026-12-15T23:00:00Z")
        self.assertIn("currently active", fields["🛡️  INTELLIGENCE NOTICE"])
