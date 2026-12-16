"""Asgard embed styling and truthful alert messages."""
import unittest

from sentinel.alerts import ASGARD_GOLD, ban_record_embed, test_alert_embed


class TestAsgardAlerts(unittest.TestCase):
    def test_record_embed_has_theme_and_not_active_ban_claim(self):
        embed = ban_record_embed(
            "Example", {"reason": "tos-breach", "created_at": "2026-12-16",
                        "expired_at": None}, "2026-12-16T12:00:00Z"
        )
        self.assertEqual(embed.color.value, ASGARD_GOLD)
        self.assertIn("ASGARD", embed.title)
        self.assertNotIn("RAVEN", embed.description.upper())
        self.assertIn("NEW BAN RECORD OBSERVED", embed.description)
        self.assertTrue(any("tos-breach" in field.value for field in embed.fields))
        self.assertTrue(any("Not provided" in field.value for field in embed.fields))
        self.assertTrue(any("currently active" in field.value for field in embed.fields))
        self.assertNotIn("TEST ONLY", embed.footer.text)

    def test_test_embed_cannot_be_mistaken_for_real_alert(self):
        embed = test_alert_embed()
        self.assertEqual(embed.color.value, ASGARD_GOLD)
        self.assertNotIn("RAVEN", embed.description.upper())
        self.assertIn("TEST SIGNAL", embed.description)
        self.assertIn("NO BAN EVENT", embed.description)
        self.assertIn("TEST ONLY", embed.footer.text)

    def test_player_name_escapes_discord_mentions(self):
        embed = ban_record_embed("@everyone", {}, None)
        self.assertNotEqual(embed.fields[0].value, "**@everyone**")


if __name__ == "__main__":
    unittest.main()
