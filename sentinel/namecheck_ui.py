"""Private moderator-only username screening controls."""
import io
import discord
from discord import app_commands
from .namecheck import parse_names, NameChecker, MAX_FILE_BYTES, MAX_BATCH, DAILY_LIMIT, MONTHLY_LIMIT

GOLD = 0xD4AF37
ATTRIBUTION = "Data from stats.cc • PC Siege profile search, not Ubisoft availability"
DISABLED = ("Name screening is disabled. Enable NAME_CHECK_ENABLED only after Stats.cc confirms "
            "this use is covered by the application's approval and unrestricted profile access.")


def panel_embed():
    return discord.Embed(
        title="ᚺ ASGARD SIEGE SENTINEL | NAME CHECKER",
        description=("Screen username candidates privately. Paste a list or use /namebulk with a UTF-8 .txt file.\n"
                     f"Up to {MAX_BATCH} requests per run; {DAILY_LIMIT}/day, {MONTHLY_LIMIT}/month shared feature limits.\n"
                     "An absent profile is not an available username. Confirm on Ubisoft account management. "
                     "Server managers only."),
        color=GOLD,
    ).set_footer(text=ATTRIBUTION)


def authorized(interaction):
    return interaction.guild_id is not None and interaction.permissions.manage_guild


async def guard(interaction, enabled):
    if not authorized(interaction):
        await interaction.response.send_message("Server managers only.", ephemeral=True)
        return False
    if not enabled:
        await interaction.response.send_message(DISABLED, ephemeral=True)
        return False
    return True


async def deliver(interaction, checker, text):
    try:
        names, skipped, duplicates = parse_names(text)
    except ValueError as exc:
        await interaction.followup.send(str(exc), ephemeral=True)
        return
    result = await checker.check(names)
    e = discord.Embed(title="Username screening results", color=GOLD,
        description=(f"Unique candidates: **{len(names)}** · Duplicates removed: **{duplicates}** "
                     f"· Unsupported input: **{skipped}**\n"
                     f"Exact profile matches: **{len(result.found)}** · No exact match: **{len(result.not_found)}** "
                     f"· Unverified errors: **{len(result.unverified)}** · Not checked: **{len(result.pending)}**\n"
                     "A match is evidence of a recorded profile, not guaranteed current ownership. "
                     "No match does not mean available."))
    for title, values in (("Exact profile match", result.found),
                          ("No exact match — verify manually", result.not_found),
                          ("Unverified — request failed", result.unverified)):
        if values:
            e.add_field(name=title, value="\n".join(discord.utils.escape_markdown(v) for v in values),
                        inline=False)
    if result.stop_reason:
        e.add_field(name="Batch status", value=result.stop_reason, inline=False)
    e.set_footer(text=ATTRIBUTION)
    kwargs = {"embed": e, "ephemeral": True, "allowed_mentions": discord.AllowedMentions.none()}
    if result.pending:
        # Only the user's untouched input, never provider results or profile data.
        kwargs["file"] = discord.File(io.BytesIO("\n".join(result.pending).encode("utf-8")),
                                      filename="unchecked-names.txt")
    await interaction.followup.send(**kwargs)


class NameListModal(discord.ui.Modal, title="Screen Ubisoft name candidates"):
    names = discord.ui.TextInput(label="Names (one per line or comma separated)",
                                 style=discord.TextStyle.paragraph, max_length=4000,
                                 placeholder="NameOne\nNameTwo\nNameThree")

    def __init__(self, checker, enabled):
        super().__init__()
        self.checker, self.enabled = checker, enabled

    async def on_submit(self, interaction: discord.Interaction):
        if not await guard(interaction, self.enabled):
            return
        await interaction.response.defer(ephemeral=True)
        await deliver(interaction, self.checker, str(self.names))


class NameView(discord.ui.View):
    def __init__(self, checker, enabled):
        super().__init__(timeout=None)
        self.checker, self.enabled = checker, enabled

    @discord.ui.button(label="Check names", emoji="🔎", style=discord.ButtonStyle.primary,
                       custom_id="sentinel:namecheck:paste:v1")
    async def paste(self, interaction: discord.Interaction, button: discord.ui.Button):
        if await guard(interaction, self.enabled):
            await interaction.response.send_modal(NameListModal(self.checker, self.enabled))

    @discord.ui.button(label="Upload instructions", emoji="📄", style=discord.ButtonStyle.secondary,
                       custom_id="sentinel:namecheck:upload:v1")
    async def upload(self, interaction: discord.Interaction, button: discord.ui.Button):
        if await guard(interaction, self.enabled):
            await interaction.response.send_message(
                "Use /namebulk and attach a UTF-8 .txt with one name per line. "
                "You receive unchecked input names as a file if the batch stops; no provider data exports.",
                ephemeral=True)


def register_name_commands(bot, api, store, enabled):
    checker = NameChecker(api, store)

    @bot.tree.command(name="name-panel", description="Post the permanent username screening panel")
    @app_commands.checks.has_permissions(manage_guild=True)
    async def name_panel(interaction: discord.Interaction):
        if await guard(interaction, enabled):
            await interaction.response.send_message(embed=panel_embed(), view=NameView(checker, enabled))

    @bot.tree.command(name="namecheck", description="Privately screen a single Ubisoft name candidate")
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.checks.cooldown(1, 30, key=lambda i: (i.guild_id, i.user.id))
    async def namecheck(interaction: discord.Interaction, username: str):
        if await guard(interaction, enabled):
            await interaction.response.defer(ephemeral=True)
            if len(username) > 15 or not username.strip():
                await interaction.followup.send("Enter one candidate of 3–15 characters.", ephemeral=True)
                return
            from .namecheck import CANDIDATE
            if not CANDIDATE.fullmatch(username.strip()):
                await interaction.followup.send("Enter one supported name candidate, without separators.", ephemeral=True)
                return
            await deliver(interaction, checker, username)

    @bot.tree.command(name="namebulk", description="Privately screen a list of names from a TXT file")
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.checks.cooldown(1, 30, key=lambda i: (i.guild_id, i.user.id))
    async def namebulk(interaction: discord.Interaction, names: discord.Attachment):
        if not await guard(interaction, enabled):
            return
        await interaction.response.defer(ephemeral=True)
        if not names.filename.lower().endswith(".txt") or names.size > MAX_FILE_BYTES:
            await interaction.followup.send("Upload a UTF-8 .txt file up to 64 KiB.", ephemeral=True)
            return
        try:
            raw = await names.read()
            if len(raw) > MAX_FILE_BYTES:
                raise ValueError("Too large")
            text = raw.decode("utf-8-sig")
        except (discord.HTTPException, UnicodeError, ValueError):
            await interaction.followup.send("Unable to read that UTF-8 text file.", ephemeral=True)
            return
        await deliver(interaction, checker, text)

    return NameView(checker, enabled)
