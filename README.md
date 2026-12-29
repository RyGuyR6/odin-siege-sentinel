# Odin Siege Sentinel — BanWatch

Standalone Discord bot for a **private Rainbow Six Siege player watchlist** using Stats.cc profile lookups.

**Status: development preview — Discord commands and the test notification were verified in a user-hosted deployment; actual ban transitions still require live verification.** Stats.cc declined to provide a global individual-ban feed. This project **does not** implement a global feed or republish bulk ban events.

## Commands

- `/watch username`: add a monitored profile (Manage Server permission)
- `/unwatch username`: remove a profile (Manage Server permission)
- `/watchlist`: show monitored players privately (Manage Server permission)
- `/check username`: read provider-reported ban record count and freshness (Manage Server permission)
- `/refresh username`: manually reread the available Stats.cc profile with a 60-second per-user cooldown; no Ubisoft refresh and no modification of ban baselines (Manage Server permission)
- `/setchannel channel`: set an alert channel (Manage Server permission)
- `/status`: view bot monitoring configuration, stored data freshness, and queued alert count
- `/testalert`: send a clearly labeled test embed to the configured alert channel (Manage Server permission; no Stats.cc lookup or database ban mutation)

Records existing when you add a player are baselined and **will not trigger historical alerts**. Future newly observed records are compared using stable player profile IDs and deduplicated in SQLite. Scheduled alerts use black-and-gold Asgard embeds, with reason, timestamps, and an explicit statement that the record is not proof of an active or newly issued ban. New record **does not mean currently banned or newly issued**, and reported reasons must not be interpreted beyond the provider's text.

## Durable alert delivery and freshness

- Newly observed ban records are written to SQLite **together with** pending notification entries. A Discord send failure does not discard them.
- A separate delivery worker retries outstanding notifications every **five minutes** (as long as the bot is running). Messages are only acknowledged after Discord accepts the send.
- Delivery is **at least once**, not exactly once: a crash after Discord accepts a message but before the acknowledgement may produce a duplicate.
- If the notification channel is not configured or the bot lacks permissions, pending alerts stay queued until the issue is fixed.
- `/status` now reports pending alerts and flags stored Stats.cc `fetched_at` timestamps as **STALE** at 24 hours old. The last check is not proof that the provider data is current.
- Existing SQLite watchlists are migrated in place; the new pending-alerts table is created automatically. **Records already marked as seen by previous versions cannot be recovered retroactively** if their notification was lost.
- Keep Railway configured for **one replica** and a persistent `/data` volume to preserve this delivery queue.

## Testing Discord alerts

After setting the alert channel with `/setchannel`, run `/testalert` as a server manager. The bot posts a gold **TEST ONLY** notification to that channel and replies privately to confirm delivery. This command does **not** simulate a player's ban, query Stats.cc, or modify saved ban records. The bot needs View Channel, Send Messages, and Embed Links permissions in the target channel.

## Detection validation

The automatic monitoring logic can be exercised without contacting Stats.cc or posting real Discord messages:

```powershell
python -m unittest discover -s tests -v
```

The offline simulations cover old records being baselined, a new record being detected exactly once, player username changes, transient provider failures, mismatched profile IDs, independent watchlists across Discord servers, queued delivery retry and database migration. Passing these tests does **not** prove live bans will be delivered promptly, because Stats.cc profile freshness is outside the bot's control.

## Cloud hosting

Railway hosting is supported via `railway.json`. See [Railway setup](docs/RAILWAY.md) for a persistent SQLite volume, secret environment variables, and deployment instructions. Deploy only after validating Stats.cc usage permissions; this is still a development preview.

## Local installation

Requires Python 3.11+.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Set `DISCORD_TOKEN` and `STATSCC_API_KEY` in your local `.env` file. Do **not** commit keys or tokens. Optionally set `DISCORD_GUILD_ID` for faster slash command sync in one server. Invite your Discord bot with `bot` and `applications.commands` scopes; grant View Channel / Send Messages in its alert channel.

```powershell
python run.py
```

## Important provider limits

The sandbox supports **only your five enrolled test profiles** and ~100 requests per day. At five accounts polled every eight hours, scheduled polling uses ~15 requests/day, excluding manual commands. For larger watchlists, obtain production API approval and tune `POLL_HOURS` to the actual quota.

The bot **reads existing Stats.cc profile data only**; it does not initiate a Ubisoft profile refresh. The `fetched_at` timestamp may be stale, so this is **not guaranteed real-time detection**. Check Stats.cc terms and permission for automatic private ban alerts before launching to others.

## Tests

```powershell
python -m unittest discover -s tests -v
```

## Security

Keep `.env` and `sentinel.db` private. Restrict bot access and configure alerts in a private Discord channel. No Discord or Stats.cc secrets belong in a public repository.

## Stats.cc production application

Use this repo's URL as the public project link. Request access to individual profile reads; an optional profile update scope is not used or verified by this code.


## Automatic refresh and Free-plan protection (latest)

The bot's community commands are public: /watch, /unwatch, /watchlist,
/check, /refresh, /requestupdate, and /status. /setchannel and /testalert
remain moderator-only.

After normal watch scans (default: 8 hours), Sentinel can request an
asynchronous Ubisoft profile update when the provider's updated_at is at
least 24 hours old, its documented cooldown permits a refresh, and the local
budget allows it. This reuses the already-fetched profile and does not make
extra profile GET calls. Stats.cc can still reject requests for profiles that
have an update queued, and a queued update is not yet completed.

Conservative automatic refresh limits are **5 POST attempts per UTC day**,
**100 per UTC month** and **one attempt per player per 24 hours**. Rejections
consume an attempt. Budgets are persisted in SQLite and shared across
Discord servers using the same bot instance.

The automatic refresh feature is enabled by default. Set
`AUTO_REFRESH_ENABLED=false` in Railway to disable it. Keep a persistent
database volume and one Railway replica.

These limits apply only to *automatic* refresh attempts. Regular polling
and all manual user commands also count against Stats.cc's shared Free-plan
quota (250/day, 5,000/month). As a result, the bot cannot guarantee the
total quota won't be exhausted by a large watchlist or frequent manual use.
Watch the usage dashboard and adjust POLL_HOURS if necessary.

This does not enable a global individual-ban feed. Ban notification use
remains subject to Stats.cc/Ubisoft permissions.


## Clear recent watch-channel messages

Use `/clearchat confirm:true amount:50` in the configured alert
channel to delete up to 50 recent messages (choose 1–100). This includes
messages posted by other members, so deleting them cannot be undone.
`/clearchat` without `confirm:true` only displays a warning and deletes
nothing.

Only members with **Manage Messages** can run this command. The bot also
needs **Manage Messages** and **Read Message History** in that channel.
It cannot clear arbitrary server channels; configure the permitted channel
with `/setchannel` (Manage Server required).

The command deletes Discord messages, not the SQLite watchlist, queued
alerts, scheduled monitoring, or configuration. For larger histories,
run it again. Discord may delete older messages individually.

## Monitoring dashboard and diagnostics

Run `/health` (public) to see whether the scanning and delivery tasks are
running, stored per-player scan failures, the latest successful scan, queued
alerts, and a conservative estimate of regular polling usage. Run
`/watchlist` for each watched player's last successful scheduled scan and
provider data freshness. These are separate measures: a recent API check is
**not** proof that Stats.cc's underlying data is up-to-date.

Failures from scheduled profile scans are recorded per guild and profile in
SQLite, survive restarts, and reset on the next successful scan. Errors from
a *subsequent automatic update request* do not incorrectly mark the profile
lookup as failed. `/health` shows actual **automatic** refresh attempts
tracked in SQLite, but does not claim to know all API request usage; regular
polling and manual Discord commands also consume Stats.cc quotas. The
provider dashboard remains the authoritative usage source.

The offline tests simulate a newly observed ban record, persisted
notification, failed delivery, restart, acknowledgement, and
deduplication—without sending Discord messages or using real player data.
Passing those tests does not prove real ban transitions or live Discord
delivery timing.


## Asgard Sensitivity Lab (PC mouse)

- `/sens` opens the calculator privately. `/sens-panel` posts persistent buttons for Calculate ADS, Convert DPI and Calibrate (Manage Server permission).
- The standalone web calculator is in `docs/sens-lab/index.html` with `sens.mjs`; serve the folder via static HTTP or publish it via a static site host. It is not automatically hosted by the Discord bot.
- Default sample: 800 DPI, 6/6, 90 vertical FOV, 4:3, both multipliers 0.02.
- Modern config: `MouseSensitivityMultiplierUnit` controls hipfire; `ADSMouseMultiplierUnit` controls ADS. `XFactorAiming` is the legacy term.
- Center-screen (0%) matching, horizontal screen-edge (100%) matching, and equal-angle rotation matching are distinct. Results show theoretical decimals and nearest integer without silently clamping.
- Historical Y5S3 published optic FOV ratios (1x .90, 2.5x .42) are **not current-game measurements**. Reports of 2.5x changes in Y9S1 make firing-range calibration important. The calibration feature uses measured hipfire and ADS cm/360 with a shared reference ADS value, assuming linear ADS scaling. For center/edge the web still assumes published FOV ratios even after measured angular calibration.
- Formula sources: [Ubisoft Y5S3 ADS guide](https://www.ubisoft.com/en-gb/game/rainbow-six/siege/news-updates/3IMlDGlaRFgdvQNq3BOSFv), [Ubisoft hipfire input](https://www.ubisoft.com/en-us/game/rainbow-six/siege/news-updates/6kY6b5JByBY3P6vQWWinla/fov-and-input-sensitivity), [community conversion and modern multiplier notes](https://kurtextrem.de/ads.html). Hipfire absolute yaw is community-measured (0.00572957795 degrees/count per slider step at multiplier .02). Verify rounding and slider limits in game.
- No Stats.cc or AI requests, no player database changes, no automatic config editing.


## Username screening (opt-in, manager-only)

This feature screens user-supplied Ubisoft-name candidates against Stats.cc's documented non-forced PC Siege profile search. It is **disabled by default**. Confirm with Stats.cc that the application's approved description and unrestricted profile access cover this use before setting `NAME_CHECK_ENABLED=true`. Sandbox restrictions can make search results empty. Never treat a missing profile as an available or claimable Ubisoft username; reserved names, other games, hidden profiles and stale data are not covered. Ubisoft account management is the final confirmation.

- `/name-panel`: post persistent Check names and Upload instructions buttons.
- `/namecheck username`: privately check a single candidate.
- `/namebulk names`: attach a UTF-8 `.txt` file, one candidate per line (commas also supported). Maximum 64 KiB and 3,000 supported unique names.
- Case-insensitive exact current-name matches only; prefix matches and aliases do not count. Unsupported local input patterns are reported, not represented as official Ubisoft validity checks.
- Up to 25 candidates per run; 50 requests/day and 750/month as a feature-only shared ceiling (UTC), persisted in SQLite. One active batch at a time. Calls are paced and stop on provider errors, 429s or a provider remaining quota of 25 or fewer; cooldown persists. Other Sentinel features use the same API quota, so these limits do not guarantee a total application budget. No forced Ubisoft searches.
- Results are private Discord messages with attribution, not bulk provider exports. If a batch stops, only the remaining **unchecked user-supplied names** are attached as a text file; re-upload later. No provider profiles, names, or lookup results are stored by this feature. Only counters and cooldown are stored. Discord receives the submitted names and private response, and Stats.cc receives the queried candidate. Respect the provider's approved-use and privacy requirements; add this data flow to the server's privacy notice before enabling.
- [Stats.cc search reference](https://developers.stats.cc/docs/reference/search-profiles), [developer terms](https://developers.stats.cc/terms), [Ubisoft account username help](https://www.ubisoft.com/en-gb/help/article/000077823/000077823).

Run `python -m unittest discover -s tests -v` for offline tests.
