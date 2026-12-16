# Hosting Odin Siege Sentinel on Railway

The bot runs as a long-lived **worker**. It is **not** a web server; it does not need a domain or public port.

## Before deploying

- Confirm Stats.cc permits your intended automated private-watchlist polling/notifications.
- Confirm any required production API approval for profiles outside your five sandbox profiles.
- Create the Discord application and invite the bot to your server.
- Merge this PR so Railway can deploy from `main`.

## Railway setup

1. Open https://railway.com/new and choose **Deploy from GitHub repo**.
2. Select `RyGuyR6/odin-siege-sentinel`, branch `main`.
3. Keep **one replica** to avoid duplicate polling.
4. Under **Variables**, add (mark secrets as sensitive):
   - `DISCORD_TOKEN` — Discord bot token
   - `STATSCC_API_KEY` — Stats.cc secret API key
   - `DATABASE_PATH=/data/sentinel.db`
   - `POLL_HOURS=8`
   - `DISCORD_GUILD_ID` — optional numeric Discord server ID, for rapid slash command registration.
5. Add a **Volume** to this bot service, with mount path `/data`. **This is required** for SQLite watchlist persistence across redeployments. Do not place the database outside this mounted directory.
6. Check deployment settings: start command should be `python run.py` (defined in `railway.json`).
7. Deploy; examine **Deploy Logs** for `Logged in as Odin Siege Sentinel` or a similar login line.
8. In Discord, run `/status`, `/setchannel`, then `/watch <test-profile>`.

The bot uses Discord's outbound gateway connection and does **not** need an HTTP endpoint, custom domain, or published port. Do not create a webhook endpoint for this architecture.

## Cost and reliability caveats

Railway resource usage and volumes can incur charges. Verify the current plan and estimated usage in Railway before enabling continuous service. A persistent volume should be backed up independently; keep only a single worker instance.

Stats.cc `GET` responses can return cached/stale profile records. This bot does **not** force Ubisoft refresh and doesn't guarantee real-time alerts. It alerts on *newly observed records*, not an independently verified active ban. Stats.cc sandbox requests remain subject to its limits.

## Secrets and privacy

Never put keys in GitHub commits, issues, screenshots, or a public Railway variable. Restrict the Discord alert channel to authorized members. Keep `sentinel.db` on a private persistent volume.
