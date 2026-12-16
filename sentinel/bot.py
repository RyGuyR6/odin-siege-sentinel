"""Discord slash commands and conservative periodic checks."""
import asyncio
import logging
import os

import discord
import httpx
from discord import app_commands
from discord.ext import commands, tasks
from dotenv import load_dotenv

from .statscc import StatsCC, StatsCCError
from .storage import Store

log = logging.getLogger(__name__)

def create_bot():
    load_dotenv()
    token = os.getenv("DISCORD_TOKEN", "").strip()
    key = os.getenv("STATSCC_API_KEY", "").strip()
    if not token or not key:
        raise RuntimeError("Set DISCORD_TOKEN and STATSCC_API_KEY in .env")
    guild_setting = os.getenv("DISCORD_GUILD_ID", "").strip()
    poll_hours = max(1.0, float(os.getenv("POLL_HOURS", "8")))
    store = Store(os.getenv("DATABASE_PATH", "sentinel.db"))
    api = StatsCC(key)
    bot = commands.Bot(command_prefix="!", intents=discord.Intents.default())

    async def private(interaction, message):
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)

    @bot.tree.command(name="setchannel", description="Choose private alert channel")
    @app_commands.checks.has_permissions(manage_guild=True)
    async def setchannel(interaction: discord.Interaction, channel: discord.TextChannel):
        if not interaction.guild_id:
            return await private(interaction, "Use this in a server.")
        store.set_channel(interaction.guild_id, channel.id)
        await private(interaction, f"Alert channel set to {channel.mention}.")

    @bot.tree.command(name="watch", description="Add player to private watchlist")
    @app_commands.checks.has_permissions(manage_guild=True)
    async def watch(interaction: discord.Interaction, username: str):
        if not interaction.guild_id:
            return await private(interaction, "Use this in a server.")
        await interaction.response.defer(ephemeral=True)
        try:
            profile = await api.get_profile(username)
            store.add(interaction.guild_id, profile)
            await private(interaction, f"Watching {profile.get('username', username)}. Historical records were baselined; no old-ban alerts.")
        except (StatsCCError, httpx.HTTPError) as exc:
            await private(interaction, f"Stats.cc lookup failed: {exc}")

    @bot.tree.command(name="unwatch", description="Remove player from watchlist")
    @app_commands.checks.has_permissions(manage_guild=True)
    async def unwatch(interaction: discord.Interaction, username: str):
        if not interaction.guild_id:
            return await private(interaction, "Use this in a server.")
        row = store.by_name(interaction.guild_id, username)
        if row is None:
            return await private(interaction, "Player not on watchlist.")
        store.remove(interaction.guild_id, row["profile_id"])
        await private(interaction, f"Removed {row['username']}.")

    @bot.tree.command(name="watchlist", description="View watched players privately")
    @app_commands.checks.has_permissions(manage_guild=True)
    async def watchlist(interaction: discord.Interaction):
        if not interaction.guild_id:
            return await private(interaction, "Use this in a server.")
        rows = store.watches_for(interaction.guild_id)
        await private(interaction, "\n".join(r["username"] for r in rows[:50]) or "Watchlist is empty.")

    @bot.tree.command(name="check", description="Inspect a watched player's ban records")
    @app_commands.checks.has_permissions(manage_guild=True)
    async def check(interaction: discord.Interaction, username: str):
        if not interaction.guild_id:
            return await private(interaction, "Use this in a server.")
        row = store.by_name(interaction.guild_id, username)
        if row is None:
            return await private(interaction, "Use /watch first.")
        await interaction.response.defer(ephemeral=True)
        try:
            profile = await api.get_profile(row["profile_id"], by_id=True)
            bans = profile.get("bans") or []
            await private(interaction, f"{profile.get('username', username)} — {len(bans)} ban record(s). Provider fetched_at: {profile.get('fetched_at') or 'unknown'}. Not proof of current active ban.")
        except (StatsCCError, httpx.HTTPError) as exc:
            await private(interaction, f"Lookup failed: {exc}")

    @bot.tree.command(name="testalert", description="Send a harmless test alert to the configured channel")
    @app_commands.checks.has_permissions(manage_guild=True)
    async def testalert(interaction: discord.Interaction):
        if not interaction.guild_id:
            return await private(interaction, "Use this command in a server.")

        channel_id = store.channel(interaction.guild_id)
        if channel_id is None:
            return await private(interaction, "Set an alert channel first with /setchannel.")

        await interaction.response.defer(ephemeral=True)
        channel = bot.get_channel(channel_id)
        if channel is None:
            try:
                channel = await bot.fetch_channel(channel_id)
            except (discord.Forbidden, discord.NotFound, discord.HTTPException):
                return await private(interaction, "I cannot access the configured alert channel. Check channel permissions.")

        if not isinstance(channel, discord.TextChannel) or channel.guild.id != interaction.guild_id:
            return await private(interaction, "Configured alert channel is not a valid server text channel.")

        embed = discord.Embed(
            title="🛡️ Asgard Siege Sentinel — Test Alert",
            description="This is a **test notification only**. No player has been banned.",
            color=discord.Color.gold(),
        )
        embed.add_field(name="Status", value="Notification delivery successful", inline=False)
        embed.set_footer(text="TEST ONLY • No Stats.cc request • No ban records changed")
        try:
            await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
        except (discord.Forbidden, discord.HTTPException):
            return await private(interaction, "Failed to send test alert. Confirm View Channel, Send Messages, and Embed Links permissions.")

        await private(interaction, f"Test alert delivered to {channel.mention}.")

    @bot.tree.command(name="status", description="Show watchlist monitor status")
    async def status(interaction: discord.Interaction):
        if not interaction.guild_id:
            return await private(interaction, "Use this in a server.")
        count = len(store.watches_for(interaction.guild_id))
        await private(interaction, f"Watching {count} players, polling every {poll_hours:g} hours. Source may be stale.")

    @bot.tree.error
    async def command_error(interaction, error):
        if isinstance(error, app_commands.MissingPermissions):
            await private(interaction, "Manage Server permission required.")
        else:
            log.error("Command error: %s", error)
            await private(interaction, "Command failed; see server logs.")

    @tasks.loop(hours=8)
    async def monitor():
        for row in store.watches():
            await asyncio.sleep(1.2)
            try:
                profile = await api.get_profile(row["profile_id"], by_id=True)
                new_bans = store.update(row["guild_id"], profile)
                channel_id = store.channel(row["guild_id"])
                channel = bot.get_channel(channel_id) if channel_id else None
                if not channel:
                    continue
                for ban in new_bans:
                    name = discord.utils.escape_markdown(str(profile.get("username") or row["username"]))
                    reason = discord.utils.escape_markdown(str(ban.get("reason") or "unspecified"))
                    created = str(ban.get("created_at") or "unknown")
                    fetched = str(profile.get("fetched_at") or "unknown")
                    await channel.send(
                        f"🚨 **Newly observed ban record** — **{name}**\n"
                        f"Reason: {reason}\nRecord date: {created}\nSource fetched_at: {fetched}\n"
                        "This does not prove an active or newly issued ban.",
                        allowed_mentions=discord.AllowedMentions.none()
                    )
            except (StatsCCError, httpx.HTTPError, discord.HTTPException) as exc:
                log.warning("Profile check failed for %s: %s", row["profile_id"], exc)

    @monitor.before_loop
    async def before_monitor():
        await bot.wait_until_ready()

    @bot.event
    async def on_ready():
        log.info("Logged in as %s", bot.user)
        if not monitor.is_running():
            monitor.change_interval(hours=poll_hours)
            monitor.start()

    async def setup_hook():
        if guild_setting:
            guild = discord.Object(id=int(guild_setting))
            bot.tree.copy_global_to(guild=guild)
            await bot.tree.sync(guild=guild)
        else:
            await bot.tree.sync()

    bot.setup_hook = setup_hook
    return bot, token

def main():
    logging.basicConfig(level=logging.INFO)
    bot, token = create_bot()
    bot.run(token)

if __name__ == "__main__":
    main()
