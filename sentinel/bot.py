"""Discord slash commands and conservative periodic checks."""
import asyncio
import logging
import os
import json
from urllib.parse import quote

import discord
import httpx
from discord import app_commands
from discord.ext import commands, tasks
from dotenv import load_dotenv

from .alerts import ban_record_embed, test_alert_embed
from .auto_refresh import maybe_auto_refresh
from .detection import scan_watch
from .freshness import freshness
from .eligibility import eligible_wait, priority_refresh
from .health import monitor_line, quota_summary, short_age
from .statscc import StatsCC, StatsCCError
from .storage import Store
from .sensitivity_ui import SensView, register_sens_commands
from .namecheck_ui import register_name_commands

log = logging.getLogger(__name__)

def create_bot():
    load_dotenv()
    token = os.getenv("DISCORD_TOKEN", "").strip()
    key = os.getenv("STATSCC_API_KEY", "").strip()
    if not token or not key:
        raise RuntimeError("Set DISCORD_TOKEN and STATSCC_API_KEY in .env")
    guild_setting = os.getenv("DISCORD_GUILD_ID", "").strip()
    poll_hours = max(1.0, float(os.getenv("POLL_HOURS", "8")))
    auto_refresh_enabled = os.getenv("AUTO_REFRESH_ENABLED", "true").strip().lower() in ("1", "true", "yes")
    store = Store(os.getenv("DATABASE_PATH", "sentinel.db"))
    api = StatsCC(key)
    bot = commands.Bot(command_prefix="!", intents=discord.Intents.default())
    register_sens_commands(bot)
    name_enabled = os.getenv("NAME_CHECK_ENABLED", "false").strip().lower() in ("1", "true", "yes")
    name_view = register_name_commands(bot, api, store, name_enabled)

    async def private(interaction, message):
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)

    async def public(interaction, message):
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=False, allowed_mentions=discord.AllowedMentions.none())
        else:
            await interaction.response.send_message(message, ephemeral=False, allowed_mentions=discord.AllowedMentions.none())

    @bot.tree.command(name="setchannel", description="Choose private alert channel")
    @app_commands.checks.has_permissions(manage_guild=True)
    async def setchannel(interaction: discord.Interaction, channel: discord.TextChannel):
        if not interaction.guild_id:
            return await private(interaction, "Use this in a server.")
        store.set_channel(interaction.guild_id, channel.id)
        await private(interaction, f"Alert channel set to {channel.mention}.")

    @bot.tree.command(name="clearchat", description="Delete recent messages from the configured watch channel")
    @app_commands.checks.has_permissions(manage_messages=True)
    async def clearchat(interaction: discord.Interaction,
                        confirm: bool = False,
                        amount: app_commands.Range[int, 1, 100] = 50):
        if not interaction.guild_id or not isinstance(interaction.channel, discord.TextChannel):
            return await private(interaction, "Use this command in a server text channel.")
        configured = store.channel(interaction.guild_id)
        if configured is None:
            return await private(interaction, "First select your watch channel with /setchannel.")
        if interaction.channel.id != configured:
            return await private(interaction, "For safety, /clearchat only works in the configured watch channel.")
        if not interaction.channel.permissions_for(interaction.guild.me).manage_messages:
            return await private(interaction, "I need Manage Messages permission in this channel.")
        if not interaction.channel.permissions_for(interaction.guild.me).read_message_history:
            return await private(interaction, "I need Read Message History permission in this channel.")
        if not confirm:
            return await private(
                interaction,
                f"This will permanently delete up to {amount} recent messages from "
                f"{interaction.channel.mention}, including other people's messages. "
                "Run /clearchat with confirm:true to proceed."
            )
        await interaction.response.defer(ephemeral=True)
        try:
            deleted = await interaction.channel.purge(
                limit=amount, reason=f"Asgard Sentinel clear requested by user {interaction.user.id}"
            )
        except (discord.Forbidden, discord.HTTPException) as exc:
            log.warning("Channel cleanup failed in guild %s: %s", interaction.guild_id, exc)
            return await private(interaction, "Could not clear messages. Check my channel permissions and Railway logs.")
        await private(
            interaction,
            f"Deleted {len(deleted)} message(s) from {interaction.channel.mention}. "
            "This does not affect watched players, queued alerts, or bot settings."
        )

    @bot.tree.command(name="profiledebug", description="Inspect account-link field structure for your own test profile")
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.checks.cooldown(1, 60.0, key=lambda i: (i.guild_id, i.user.id))
    async def profiledebug(interaction: discord.Interaction, username: str):
        if not interaction.guild_id:
            return await private(interaction, "Use this in a server.")
        username = username.strip()
        if not username or len(username) > 64:
            return await private(interaction, "Enter a valid Ubisoft username.")
        await interaction.response.defer(ephemeral=True)
        try:
            profile = await api.get_profile(username)
        except (StatsCCError, httpx.HTTPError, ValueError):
            return await private(interaction, "Profile lookup failed.")
        # Report schema only: never expose raw identifiers, URLs, tokens or account data.
        def shape(value, depth=0):
            if depth >= 3:
                return type(value).__name__
            if isinstance(value, dict):
                return {k: shape(v, depth+1) for k,v in list(value.items())[:15]
                        if k in {"steam", "steam_id", "steamid", "steamid64", "steam_id64",
                                 "platform", "type", "url", "id", "username", "name", "provider",
                                 "profile_url", "value", "profile_id", "public", "verified"}}
            if isinstance(value, list):
                return {"count": len(value), "sample_shape": shape(value[0], depth+1) if value else None}
            return type(value).__name__
        fields = ("socials", "platform_profiles", "linked_profile_ids", "steam", "steam_id", "steamid64", "steam_id64")
        report = {k: shape(profile[k]) if k in profile else "absent" for k in fields}
        await private(interaction, "Account-link schema (values omitted):\n"+json.dumps(report, indent=2)[:1700])

    @bot.tree.command(name="search", description="Privately look up a Siege player and public account links")
    @app_commands.checks.cooldown(1, 60.0, key=lambda i: (i.guild_id, i.user.id))
    async def search(interaction: discord.Interaction, username: str):
        if not interaction.guild_id:
            return await private(interaction, "Use this in a server.")
        username = username.strip()
        if not username or len(username) > 64:
            return await private(interaction, "Enter a valid Ubisoft username.")
        await interaction.response.defer(ephemeral=True)
        try:
            profile = await api.get_profile(username)
        except (StatsCCError, httpx.HTTPError, ValueError):
            return await private(interaction, "Profile lookup failed. Check the username or try again later.")
        name = str(profile.get("username") or username)
        e = discord.Embed(title="ᚺ HEIMDALL | Player search", color=0xD4AF37)
        e.add_field(name="Ubisoft username", value=discord.utils.escape_markdown(name)[:1024], inline=False)
        e.add_field(name="Stats.cc profile ID", value=str(profile.get("id") or "Unavailable")[:1024], inline=False)
        e.add_field(name="Public tracker search", value="[Search Stats.cc](https://stats.cc/siege)", inline=False)
        e.add_field(name="Steam", value="[Search Steam community by username](https://steamcommunity.com/search/users/#text="+quote(name,safe="")+")\nUnverified search only. Matching names do not establish account ownership. No verified Steam link is available from the documented API.", inline=False)
        e.set_footer(text="ASGARD SIEGE SENTINEL • Private lookup")
        await interaction.followup.send(embed=e, ephemeral=True, allowed_mentions=discord.AllowedMentions.none())

    @bot.tree.command(name="watch", description="Add player to community watchlist")
    @app_commands.checks.cooldown(1, 60.0, key=lambda i: (i.guild_id, i.user.id))
    async def watch(interaction: discord.Interaction, username: str):
        if not interaction.guild_id:
            return await private(interaction, "Use this in a server.")
        await interaction.response.defer(ephemeral=False)
        try:
            profile = await api.get_profile(username)
            store.add(interaction.guild_id, profile)
            await public(interaction, f"Watching {profile.get('username', username)}. Historical records were baselined; no old-ban alerts.")
        except (StatsCCError, httpx.HTTPError) as exc:
            await private(interaction, f"Stats.cc lookup failed: {exc}")

    @bot.tree.command(name="unwatch", description="Remove player from watchlist")
    async def unwatch(interaction: discord.Interaction, username: str):
        if not interaction.guild_id:
            return await private(interaction, "Use this in a server.")
        row = store.by_name(interaction.guild_id, username)
        if row is None:
            return await private(interaction, "Player not on watchlist.")
        store.remove(interaction.guild_id, row["profile_id"])
        await public(interaction, f"Removed {row['username']}.")

    @bot.tree.command(name="watchlist", description="View the community watchlist")
    async def watchlist(interaction: discord.Interaction):
        if not interaction.guild_id:
            return await private(interaction, "Use this in a server.")
        rows = store.watches_for(interaction.guild_id)
        info = store.monitor_health_for(interaction.guild_id)
        lines = [
            f"{row['username']} — last successful scan: {short_age(row['last_success'])}; "
            f"provider data: {freshness(row['fetched_at'])}"
            for row in info[:25]
        ]
        if len(info) > 25:
            lines.append(f"...and {len(info) - 25} more. Use /health for monitoring details.")
        await public(interaction, "\n".join(lines) or "Watchlist is empty.")

    @bot.tree.command(name="check", description="Inspect a watched player's ban records")
    @app_commands.checks.cooldown(1, 60.0, key=lambda i: (i.guild_id, i.user.id))
    async def check(interaction: discord.Interaction, username: str):
        if not interaction.guild_id:
            return await private(interaction, "Use this in a server.")
        row = store.by_name(interaction.guild_id, username)
        if row is None:
            return await private(interaction, "Use /watch first.")
        await interaction.response.defer(ephemeral=False)
        try:
            profile = await api.get_profile(row["profile_id"], by_id=True)
            bans = profile.get("bans") or []
            await public(interaction, f"{profile.get('username', username)} — {len(bans)} ban record(s). Provider fetched_at: {profile.get('fetched_at') or 'unknown'}. Not proof of current active ban.")
        except (StatsCCError, httpx.HTTPError) as exc:
            await private(interaction, f"Lookup failed: {exc}")

    @bot.tree.command(name="refresh", description="Recheck a watched player's available Stats.cc profile data")
    @app_commands.checks.cooldown(1, 60.0, key=lambda i: (i.guild_id, i.user.id))
    async def refresh(interaction: discord.Interaction, username: str):
        if not interaction.guild_id:
            return await private(interaction, "Use this in a server.")
        row = store.by_name(interaction.guild_id, username)
        if row is None:
            return await private(interaction, "Add this player with /watch first.")
        await interaction.response.defer(ephemeral=False)
        try:
            # Read-only: doesn't force Ubisoft to refresh the underlying profile.
            profile = await api.get_profile(row["profile_id"], by_id=True)
            if str(profile["id"]) != str(row["profile_id"]):
                return await private(interaction, "Stats.cc returned a different profile ID; no records changed.")
            bans = profile.get("bans") or []
            fetched = profile.get("fetched_at") or "unknown"
            await public(
                interaction,
                f"{profile.get('username') or username}: {len(bans)} existing ban record(s). "
                f"Stats.cc fetched_at: {fetched} ({freshness(fetched)}). "
                "This only rereads stored Stats.cc data; it does not force a Ubisoft refresh "
                "or update the watchlist's ban baseline."
            )
        except (StatsCCError, httpx.HTTPError, ValueError) as exc:
            await private(interaction, f"Profile lookup failed: {exc}")

    @bot.tree.command(name="requestupdate", description="Queue a fresh Ubisoft fetch for a watched profile")
    @app_commands.checks.cooldown(1, 60.0, key=lambda i: (i.guild_id, i.user.id))
    async def requestupdate(interaction: discord.Interaction, username: str):
        if not interaction.guild_id:
            return await private(interaction, "Use this in a server.")
        row = store.by_name(interaction.guild_id, username)
        if row is None:
            return await private(interaction, "Add this player with /watch first.")
        wait = store.update_request_wait(row["profile_id"])
        if wait > 0:
            return await private(interaction, f"Already requested a refresh recently. Try again in {int(wait // 60) + 1} minutes.")
        await interaction.response.defer(ephemeral=False)
        try:
            # A profile GET is quota-counted; config GET is cached and quota-free.
            # Check timestamps before sending the quota-counted POST.
            profile = await api.get_profile(row["profile_id"], by_id=True)
            if str(profile["id"]) != str(row["profile_id"]):
                return await private(interaction, "Profile ID mismatch; no refresh requested.")
            normal, priority = await api.update_intervals()
            interval = priority if priority_refresh(profile) else normal
            remaining = eligible_wait(profile, interval)
            if remaining > 0:
                return await private(
                    interaction,
                    f"Stats.cc refreshed this profile recently. Estimated eligibility in "
                    f"{(remaining + 59) // 60} minute(s), based on updated_at and Stats.cc config. "
                    "An already-queued refresh may extend this wait."
                )
            await api.request_profile_update(row["profile_id"])
            store.mark_update_requested(row["profile_id"])
            await public(
                interaction,
                f"Ubisoft refresh queued for {row['username']}. This is not a completed refresh. "
                "Stats.cc updates the profile asynchronously; use /refresh later to inspect its data. "
                "No ban records or alert baselines were changed by this command."
            )
        except (StatsCCError, httpx.HTTPError) as exc:
            await private(interaction, f"Unable to queue Ubisoft refresh: {exc}")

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

        embed = test_alert_embed()
        try:
            await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
        except (discord.Forbidden, discord.HTTPException):
            return await private(interaction, "Failed to send test alert. Confirm View Channel, Send Messages, and Embed Links permissions.")

        await private(interaction, f"Test alert delivered to {channel.mention}.")

    @bot.tree.command(name="status", description="Show watchlist monitor status")
    async def status(interaction: discord.Interaction):
        if not interaction.guild_id:
            return await private(interaction, "Use this in a server.")
        rows = store.watches_for(interaction.guild_id)
        pending_count = store.pending_count(interaction.guild_id)
        stale = [f"{row['username']}: {freshness(row['fetched_at'])}" for row in rows
                 if not freshness(row["fetched_at"]).startswith("Fresh")]
        detail = ("\n".join(stale[:8]) if stale else "No stale profiles among stored timestamps.")
        await public(interaction,
                      f"Watching {len(rows)} players, polling every {poll_hours:g} hours. "
                      f"Queued alerts: {pending_count}.\n"
                      f"Stats.cc data freshness (stale after 24h):\n{detail}")

    @bot.tree.command(name="health", description="Show monitoring health, failures, and estimated Free-plan usage")
    async def health(interaction: discord.Interaction):
        if not interaction.guild_id:
            return await private(interaction, "Use this in a server.")
        rows = store.monitor_health_for(interaction.guild_id)
        failures = [r for r in rows if r["failure_count"]]
        not_checked = [r for r in rows if not r["last_success"]]
        day, month = store.auto_budget_usage()
        lines = [
            f"Monitor task: {'running' if monitor.is_running() else 'NOT RUNNING'}; "
            f"alert delivery: {'running' if deliver_alerts.is_running() else 'NOT RUNNING'}.",
            f"Watched players: {len(rows)}; profiles with failures: {len(failures)}; "
            f"never successfully scanned: {len(not_checked)}; "
            f"queued alerts: {store.pending_count(interaction.guild_id)}.",
            quota_summary(day, month, len(store.watches()), poll_hours),
            "Per-player health:"
        ]
        lines.extend(monitor_line(row) for row in rows[:12])
        if len(rows) > 12:
            lines.append(f"...and {len(rows) - 12} more profiles.")
        text = "\n".join(lines)
        await public(interaction, text[:1900])

    @bot.tree.error
    async def command_error(interaction, error):
        if isinstance(error, app_commands.MissingPermissions):
            await private(interaction, "Manage Server permission required.")
        elif isinstance(error, app_commands.CommandOnCooldown):
            await private(interaction, f"Please retry in {error.retry_after:.0f} seconds to respect API limits.")
        else:
            log.error("Command error: %s", error)
            await private(interaction, "Command failed; see server logs.")

    @tasks.loop(hours=8)
    async def monitor():
        for row in store.watches():
            await asyncio.sleep(1.2)
            try:
                detection = await scan_watch(api, store, row)
                store.monitor_success(row["guild_id"], row["profile_id"])
                log.debug("Profile %s checked: %s new record(s); %s",
                          row["profile_id"], len(detection.new_records),
                          freshness(detection.fetched_at))
            except (StatsCCError, httpx.HTTPError, ValueError) as exc:
                store.monitor_failure(row["guild_id"], row["profile_id"], exc)
                log.warning("Profile check failed for %s: %s", row["profile_id"], exc)
                continue
            try:
                result = await maybe_auto_refresh(
                    api, store, detection.profile, enabled=auto_refresh_enabled
                )
                if result not in ("fresh-or-unknown", "disabled"):
                    log.info("Auto refresh for %s: %s", row["profile_id"], result)
            except (StatsCCError, httpx.HTTPError, ValueError) as exc:
                log.warning("Auto refresh failed for %s (profile scan succeeded): %s", row["profile_id"], exc)

    @monitor.before_loop
    async def before_monitor():
        await bot.wait_until_ready()

    @tasks.loop(minutes=5)
    async def deliver_alerts():
        """Retry persisted notifications, including after a restart or failed send."""
        for alert in store.pending(limit=50):
            channel_id = store.channel(alert["guild_id"])
            if channel_id is None:
                store.delivery_failed(alert, "No alert channel configured")
                continue
            try:
                channel = bot.get_channel(channel_id)
                if channel is None:
                    channel = await bot.fetch_channel(channel_id)
                if not isinstance(channel, discord.TextChannel) or channel.guild.id != alert["guild_id"]:
                    raise ValueError("Configured alert channel is invalid")
                await channel.send(
                    embed=ban_record_embed(
                        alert["username"], json.loads(alert["ban_json"]),
                        alert["fetched_at"]
                    ),
                    allowed_mentions=discord.AllowedMentions.none(),
                )
                store.delivered(alert)
            except (discord.Forbidden, discord.NotFound, discord.HTTPException,
                    ValueError, TypeError) as exc:
                store.delivery_failed(alert, exc)
                log.warning("Alert delivery failed for guild %s, profile %s: %s",
                            alert["guild_id"], alert["profile_id"], exc)

    @deliver_alerts.before_loop
    async def before_deliver_alerts():
        await bot.wait_until_ready()

    @bot.event
    async def on_ready():
        log.info("Logged in as %s", bot.user)
        if not monitor.is_running():
            monitor.change_interval(hours=poll_hours)
            monitor.start()
        if not deliver_alerts.is_running():
            deliver_alerts.start()

    async def setup_hook():
        bot.add_view(SensView())
        bot.add_view(name_view)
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
