# Odin Siege Sentinel — BanWatch

Standalone Discord bot for a **private Rainbow Six Siege player watchlist** using Stats.cc profile lookups.

**Status: development preview — not deployed or validated live in Discord.** Stats.cc declined to provide a global individual-ban feed. This project **does not** implement a global feed or republish bulk ban events.

## Commands

- `/watch username`: add a monitored profile (Manage Server permission)
- `/unwatch username`: remove a profile (Manage Server permission)
- `/watchlist`: show monitored players privately (Manage Server permission)
- `/check username`: read provider-reported ban record count and freshness (Manage Server permission)
- `/setchannel channel`: set an alert channel (Manage Server permission)
- `/status`: view bot monitoring configuration

Records existing when you add a player are baselined and **will not trigger historical alerts**. Future newly observed records are compared using stable player profile IDs and deduplicated in SQLite. New record **does not mean currently banned or newly issued**, and reported reasons must not be interpreted beyond the provider's text.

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
