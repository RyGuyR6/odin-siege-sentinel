"""Asgard Viking-themed Discord embeds, with careful provider-record language."""
import discord

ASGARD_GOLD = 0xD4AF37


def safe_value(value, limit=1024):
    """Protect Discord mentions, markdown and embed field limits."""
    raw = str(value) if value is not None and value != "" else "Not provided"
    raw = discord.utils.escape_mentions(raw)
    raw = discord.utils.escape_markdown(raw)
    return raw[:limit] or "Not provided"


def ban_record_embed(username: str, ban: dict, fetched_at: str | None) -> discord.Embed:
    """Celebrate Asgard styling, not an unverified cheating or active-ban claim."""
    embed = discord.Embed(
        title="ᚨ  ASGARD SIEGE SENTINEL  ᚨ",
        description=(
            "🛡️ **THE RAVEN'S WATCH**\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "⚔️ **NEW BAN RECORD OBSERVED**\n"
            "A previously unseen Stats.cc record was found for a watched profile."
        ),
        color=ASGARD_GOLD,
    )
    embed.add_field(name="ᛟ  WATCHED WARRIOR", value=f"**{safe_value(username)}**", inline=False)
    embed.add_field(name="⚔️  PROVIDER REASON", value=safe_value(ban.get("reason")), inline=False)
    embed.add_field(name="ᚠ  RECORDED AT", value=safe_value(ban.get("created_at")), inline=True)
    embed.add_field(name="⌛  EXPIRES AT", value=safe_value(ban.get("expired_at")), inline=True)
    embed.add_field(name="🔎  STATS.CC FETCHED AT", value=safe_value(fetched_at), inline=False)
    embed.add_field(
        name="🛡️  INTELLIGENCE NOTICE",
        value="Newly **observed** does not mean newly **issued**, currently active, or a confirmed cheating ban.",
        inline=False,
    )
    embed.set_footer(text="ASGARD • RAVEN WATCH • STATS.CC PROFILE RECORD")
    return embed


def test_alert_embed() -> discord.Embed:
    """Matching theme, explicitly no real ban or provider lookup."""
    embed = discord.Embed(
        title="ᚨ  ASGARD SIEGE SENTINEL  ᚨ",
        description=(
            "🛡️ **THE RAVEN'S WATCH**\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "⚔️ **TEST SIGNAL — NO BAN EVENT**\n"
            "This notification checks Discord delivery and the Asgard appearance only."
        ),
        color=ASGARD_GOLD,
    )
    embed.add_field(name="ᛟ  STATUS", value="Notification delivery test", inline=False)
    embed.add_field(name="🛡️  INTELLIGENCE NOTICE", value="No player was banned or checked. No Stats.cc request or ban records changed.", inline=False)
    embed.set_footer(text="ASGARD • TEST ONLY • NOT A BAN ALERT")
    return embed
