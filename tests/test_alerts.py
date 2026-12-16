"""Verify branded embeds do not claim an active ban."""
import unittest

from sentinel.alerts import ban_record_embed

class TestBanEmbed(unittest.TestCase):
    def test_record_is_qualified_and_branded(self):
        record = {"reason": "tos-breach", "created_at": "2024-09-27T10:21:01Z"}
        embed = ban_record_embed("MHQ..", record, "2026-12-15T23:00:00Z")
        data = embed.to_dict()
        self.assertEqual(data["color"], 0xF1C40F)
        self.assertIn("Asgard", data["title"])
        self.assertIn("Newly observed", data["footer"]["text"])
        self.assertIn("≠ newly issued", data["footer"]["text"])
        fields = {f["name"]: f["value"] for f in data["fields"]}
        self.assertEqual(fields["Provider reason"], "tos-breach")
        self.assertEqual(fields["Player"], "MHQ..")
        self.assertEqual(fields["Record expires"], "Not provided")
        self.assertEqual(fields["Stats.cc fetched at"], "2026-12-15T23:00:00Z")
