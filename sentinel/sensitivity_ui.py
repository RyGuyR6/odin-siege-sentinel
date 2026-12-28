"""Asgard sensitivity lab Discord panel (offline calculations only)."""
import discord
from discord import app_commands
from .sensitivity import calculate, convert_hipfire, cm360, measured_gain, positive, slider

GOLD = 0xD5AA51
NOTE = "Y5S3 FOV baseline • 2.5x behavior reported changed • verify in the firing range"


def panel_embed():
    return discord.Embed(
        title="ᛟ ASGARD SIEGE SENTINEL | SENS LAB",
        description=("Calculate mouse sensitivity, compare ADS matching methods, "
                     "convert DPI/multipliers or calibrate using your own measurements.\n"
                     "Results are private. PC mouse only; no external API usage."),
        color=GOLD,
    )


def pair(value):
    items = value.strip().split("/")
    if len(items) != 2:
        raise ValueError("Enter two numbers separated by /.")
    return tuple(float(item.strip()) for item in items)


class CalculateModal(discord.ui.Modal, title="Siege X sensitivity calculator"):
    dpi = discord.ui.TextInput(label="Mouse DPI", default="800", max_length=12)
    hip = discord.ui.TextInput(label="Horizontal/Vertical", default="6/6", max_length=25)
    fov = discord.ui.TextInput(label="Vertical FOV (60–90)", default="90", max_length=8)
    aspect = discord.ui.TextInput(label="In-game aspect ratio", default="4:3", max_length=8)
    multipliers = discord.ui.TextInput(label="Mouse/ADS multiplier", default="0.02/0.02", max_length=40)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            h, v = pair(str(self.hip))
            m, a = pair(str(self.multipliers))
            hip, pitch, hfov, rows = calculate(float(str(self.dpi)), h, v, float(str(self.fov)),
                                                str(self.aspect).strip(), m, a)
        except (ValueError, OverflowError, ZeroDivisionError) as exc:
            await interaction.response.send_message(f"Check your numbers: {exc}", ephemeral=True)
            return
        embed = discord.Embed(title="Sensitivity results", color=GOLD,
                              description=f"Horizontal: **{hip:.2f} cm/360°**\n"
                                          f"Vertical (equivalent rotation): **{pitch:.2f} cm/360°**\n"
                                          f"Horizontal FOV: **{hfov:.2f}°**")
        for row in rows:
            embed.add_field(name=row.scope, value=f"Center (0%): **{slider(row.visual)}**\n"
                f"Screen edge (100% horizontal): **{slider(row.edge)}**\n"
                f"Equal rotation: **{slider(row.angular)}**\n"
                f"Center-match distance: {row.visual_cm:.2f} cm/360°", inline=False)
        embed.add_field(name="Configuration", value="MouseSensitivityMultiplierUnit and ADSMouseMultiplierUnit. "
                        "XFactorAiming is the legacy name. Values are theoretical; verify supported slider range.", inline=False)
        embed.set_footer(text=NOTE)
        await interaction.response.send_message(embed=embed, ephemeral=True)


class ConvertModal(discord.ui.Modal, title="Convert DPI and mouse sensitivity"):
    old_dpi = discord.ui.TextInput(label="Current DPI", default="800", max_length=12)
    new_dpi = discord.ui.TextInput(label="New DPI", default="1600", max_length=12)
    current = discord.ui.TextInput(label="Current Horizontal/Vertical", default="6/6", max_length=25)
    multipliers = discord.ui.TextInput(label="Old/New mouse multiplier", default="0.02/0.02", max_length=40)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            h, v = pair(str(self.current))
            m, n = pair(str(self.multipliers))
            old, new = float(str(self.old_dpi)), float(str(self.new_dpi))
            target_h = convert_hipfire(old, h, new, m, n)
            target_v = convert_hipfire(old, v, new, m, n)
            distance = cm360(old, h, m)
        except (ValueError, OverflowError, ZeroDivisionError) as exc:
            await interaction.response.send_message(f"Check your numbers: {exc}", ephemeral=True)
            return
        await interaction.response.send_message(
            embed=discord.Embed(title="DPI conversion", color=GOLD,
                description=f"Horizontal: **{slider(target_h)}**\nVertical: **{slider(target_v)}**\n"
                            f"Original horizontal distance: {distance:.2f} cm/360°\n"
                            "Exact decimal values may require changing the mouse multiplier."),
            ephemeral=True)


class CalibrateModal(discord.ui.Modal, title="Calibrate from actual mouse travel"):
    hip = discord.ui.TextInput(label="Measured hipfire cm/360", placeholder="33.25", max_length=15)
    one = discord.ui.TextInput(label="Measured 1.0x cm/360", placeholder="38.9", max_length=15)
    two = discord.ui.TextInput(label="Measured 2.5x cm/360", placeholder="97.1", max_length=15)
    ref = discord.ui.TextInput(label="ADS slider used for both measurements", default="50", max_length=12)
    mult = discord.ui.TextInput(label="ADSMouseMultiplierUnit", default="0.02", max_length=15)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            h, ref, m = (float(str(x)) for x in (self.hip, self.ref, self.mult))
            gains = [measured_gain(h, float(str(x)), ref, m) for x in (self.one, self.two)]
            results = [1 / (g * positive(m, "ADS multiplier")) for g in gains]
        except (ValueError, OverflowError, ZeroDivisionError) as exc:
            await interaction.response.send_message(f"Check your numbers: {exc}", ephemeral=True)
            return
        await interaction.response.send_message(
            embed=discord.Embed(title="Measured equal-rotation calibration", color=GOLD,
                description=f"1.0x: **{slider(results[0])}**\n2.5x: **{slider(results[1])}**\n"
                            "Based on your measurements, assuming linear ADS scaling. "
                            "Keep DPI, hipfire, FOV, aspect and multipliers unchanged. "
                            "A full turn in either zoom may require multiple measured passes. "
                            "Verify the resulting integer sliders in the firing range."),
            ephemeral=True)


class SensView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Calculate ADS", emoji="🎯", style=discord.ButtonStyle.primary, custom_id="sentinel:sens:calculate:v1")
    async def calculate_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(CalculateModal())

    @discord.ui.button(label="Convert DPI", emoji="🖱️", style=discord.ButtonStyle.secondary, custom_id="sentinel:sens:convert:v1")
    async def convert_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(ConvertModal())

    @discord.ui.button(label="Calibrate", emoji="📏", style=discord.ButtonStyle.secondary, custom_id="sentinel:sens:calibrate:v1")
    async def calibrate_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(CalibrateModal())


def register_sens_commands(bot):
    @bot.tree.command(name="sens", description="Open the Asgard sensitivity lab privately")
    async def sens(interaction: discord.Interaction):
        await interaction.response.send_message(embed=panel_embed(), view=SensView(), ephemeral=True)

    @bot.tree.command(name="sens-panel", description="Post the permanent sensitivity lab buttons")
    @app_commands.checks.has_permissions(manage_guild=True)
    async def sens_panel(interaction: discord.Interaction):
        await interaction.response.send_message(embed=panel_embed(), view=SensView())
