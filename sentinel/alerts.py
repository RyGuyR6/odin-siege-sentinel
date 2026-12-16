"""Asgard-branded, clearly qualified provider record notifications."""
import discord

def ban_record_embed(username: str, ban: dict, fetched_at: str | None) -> discord.Embed:
    """Represent an observed provider record without claiming an active ban."""
    def value(text, maximum=1024):
        return discord.utils.escape_markdown(str(text or "Not provided"))[:maximum]
    embed = discord.Embed(
        title="🛡️ Asgard Siege Sentinel · Ban Record Observed",
        description="A previously unseen ban record was returned for a watched player.",
        color=discord.Color.gold(),
    )
    embed.add_field(name="Player", value=value(username), inline=False)
    embed.add_field(name="Provider reason", value=value(ban.get("reason")), inline=True)
    embed.add_field(name="Record created", value=value(ban.get("created_at")), inline=True)
    embed.add_field(name="Record expires", value=value(ban.get("expired_at")), inline=True)
    embed.add_field(name="Stats.cc fetched at", value=value(fetched_at), inline=False)
    embed.set_footer(text="Stats.cc • Newly observed ≠ newly issued or active ban")
    return embed
