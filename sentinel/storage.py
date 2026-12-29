"""Server-specific watchlists and deduplication using SQLite."""
import hashlib
import json
import sqlite3
from datetime import datetime, timezone

def signature(ban: dict) -> str:
    canonical = json.dumps(ban, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode()).hexdigest()

class Store:
    def __init__(self, filename: str):
        self.db = sqlite3.connect(filename)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS channels (guild_id INTEGER PRIMARY KEY, channel_id INTEGER);
            CREATE TABLE IF NOT EXISTS watches (
              guild_id INTEGER NOT NULL, profile_id TEXT NOT NULL, username TEXT NOT NULL,
              added_at TEXT NOT NULL, last_checked TEXT, fetched_at TEXT,
              PRIMARY KEY(guild_id,profile_id)
            );
            CREATE TABLE IF NOT EXISTS monitor_health (
              guild_id INTEGER NOT NULL, profile_id TEXT NOT NULL,
              last_success TEXT, last_failure TEXT, failure_count INTEGER NOT NULL DEFAULT 0,
              last_error TEXT, PRIMARY KEY(guild_id,profile_id)
            );
            CREATE TABLE IF NOT EXISTS known_bans (
              guild_id INTEGER NOT NULL, profile_id TEXT NOT NULL, digest TEXT NOT NULL,
              PRIMARY KEY(guild_id,profile_id,digest)
            );
            CREATE TABLE IF NOT EXISTS profile_update_requests (
              profile_id TEXT PRIMARY KEY, requested_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS auto_refresh_attempts (
              profile_id TEXT PRIMARY KEY, attempted_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS auto_refresh_budget (
              day TEXT NOT NULL, month TEXT NOT NULL, profile_id TEXT NOT NULL,
              attempted_at TEXT NOT NULL, PRIMARY KEY(day, profile_id)
            );
            CREATE TABLE IF NOT EXISTS name_lookup_budget (
              day TEXT PRIMARY KEY, attempts INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS name_lookup_pause (
              id INTEGER PRIMARY KEY CHECK(id=1), until_epoch REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS pending_alerts (
              guild_id INTEGER NOT NULL, profile_id TEXT NOT NULL, digest TEXT NOT NULL,
              username TEXT NOT NULL, ban_json TEXT NOT NULL, fetched_at TEXT,
              queued_at TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
              last_error TEXT,
              PRIMARY KEY(guild_id,profile_id,digest)
            );
        """)
        self.db.commit()

    def set_channel(self, guild_id, channel_id):
        with self.db:
            self.db.execute("INSERT INTO channels VALUES (?,?) ON CONFLICT(guild_id) DO UPDATE SET channel_id=excluded.channel_id", (guild_id, channel_id))

    def channel(self, guild_id):
        row = self.db.execute("SELECT channel_id FROM channels WHERE guild_id=?", (guild_id,)).fetchone()
        return row["channel_id"] if row else None

    def add(self, guild_id, profile):
        profile_id = str(profile["id"])
        with self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO watches VALUES (?,?,?,?,NULL,?)",
                (guild_id, profile_id, str(profile.get("username") or profile_id),
                 datetime.now(timezone.utc).isoformat(), profile.get("fetched_at"))
            )
            for ban in profile.get("bans") or []:
                if isinstance(ban, dict):
                    self.db.execute("INSERT OR IGNORE INTO known_bans VALUES (?,?,?)", (guild_id, profile_id, signature(ban)))

    def watches(self):
        return self.db.execute("SELECT * FROM watches ORDER BY guild_id,username").fetchall()

    def watches_for(self, guild_id):
        return self.db.execute("SELECT * FROM watches WHERE guild_id=? ORDER BY username", (guild_id,)).fetchall()

    def by_name(self, guild_id, name):
        return self.db.execute("SELECT * FROM watches WHERE guild_id=? AND lower(username)=lower(?)", (guild_id, name)).fetchone()

    def remove(self, guild_id, profile_id):
        with self.db:
            self.db.execute("DELETE FROM watches WHERE guild_id=? AND profile_id=?", (guild_id, profile_id))
            self.db.execute("DELETE FROM known_bans WHERE guild_id=? AND profile_id=?", (guild_id, profile_id))
            self.db.execute("DELETE FROM monitor_health WHERE guild_id=? AND profile_id=?", (guild_id, profile_id))
            self.db.execute("DELETE FROM pending_alerts WHERE guild_id=? AND profile_id=?", (guild_id, profile_id))

    def update(self, guild_id, profile):
        profile_id = str(profile["id"])
        new = []
        with self.db:
            for ban in profile.get("bans") or []:
                if not isinstance(ban, dict):
                    continue
                result = self.db.execute("INSERT OR IGNORE INTO known_bans VALUES (?,?,?)",
                                         (guild_id, profile_id, signature(ban)))
                if result.rowcount:
                    new.append(ban)
                    self.db.execute(
                        """INSERT OR IGNORE INTO pending_alerts
                        (guild_id,profile_id,digest,username,ban_json,fetched_at,queued_at)
                        VALUES (?,?,?,?,?,?,?)""",
                        (guild_id, profile_id, signature(ban),
                         str(profile.get("username") or profile_id),
                         json.dumps(ban, ensure_ascii=True),
                         profile.get("fetched_at"),
                         datetime.now(timezone.utc).isoformat())
                    )
            self.db.execute(
                "UPDATE watches SET username=?,last_checked=?,fetched_at=? WHERE guild_id=? AND profile_id=?",
                (str(profile.get("username") or profile_id),
                 datetime.now(timezone.utc).isoformat(), profile.get("fetched_at"),
                 guild_id, profile_id))
        return new

    def pending(self, limit=50):
        return self.db.execute(
            """SELECT * FROM pending_alerts
               ORDER BY attempts,queued_at,guild_id,profile_id,digest LIMIT ?""", (limit,)
        ).fetchall()

    def pending_count(self, guild_id):
        return self.db.execute(
            "SELECT count(*) AS count FROM pending_alerts WHERE guild_id=?", (guild_id,)
        ).fetchone()["count"]

    def delivered(self, alert):
        with self.db:
            self.db.execute(
                "DELETE FROM pending_alerts WHERE guild_id=? AND profile_id=? AND digest=?",
                (alert["guild_id"], alert["profile_id"], alert["digest"])
            )

    def delivery_failed(self, alert, error):
        with self.db:
            self.db.execute(
                """UPDATE pending_alerts SET attempts=attempts+1,last_error=?
                   WHERE guild_id=? AND profile_id=? AND digest=?""",
                (str(error)[:250], alert["guild_id"], alert["profile_id"], alert["digest"])
            )

    def update_request_wait(self, profile_id, now=None, seconds=1800):
        """Local, cross-guild cooldown; Stats.cc additionally enforces its own."""
        now = now or datetime.now(timezone.utc)
        row = self.db.execute(
            "SELECT requested_at FROM profile_update_requests WHERE profile_id=?",
            (profile_id,)
        ).fetchone()
        if row is None:
            return 0
        requested = datetime.fromisoformat(row["requested_at"])
        return max(0, seconds - (now - requested).total_seconds())

    def mark_update_requested(self, profile_id, now=None):
        now = now or datetime.now(timezone.utc)
        with self.db:
            self.db.execute(
                """INSERT INTO profile_update_requests(profile_id,requested_at) VALUES (?,?)
                   ON CONFLICT(profile_id) DO UPDATE SET requested_at=excluded.requested_at""",
                (profile_id, now.isoformat())
            )

    def reserve_auto_refresh(self, profile_id, now=None, daily_limit=5, monthly_limit=100, min_hours=24):
        """Atomically reserve conservative daily/monthly budget before a POST.

        Attempts are counted regardless of API outcome. IDs are deduped across guilds.
        """
        now = now or datetime.now(timezone.utc)
        day, month = now.date().isoformat(), now.strftime("%Y-%m")
        with self.db:
            prior = self.db.execute(
                "SELECT attempted_at FROM auto_refresh_attempts WHERE profile_id=?", (profile_id,)
            ).fetchone()
            if prior and (now - datetime.fromisoformat(prior["attempted_at"])).total_seconds() < min_hours * 3600:
                return False
            day_count = self.db.execute(
                "SELECT count(*) AS n FROM auto_refresh_budget WHERE day=?", (day,)
            ).fetchone()["n"]
            month_count = self.db.execute(
                "SELECT count(*) AS n FROM auto_refresh_budget WHERE month=?", (month,)
            ).fetchone()["n"]
            if day_count >= daily_limit or month_count >= monthly_limit:
                return False
            self.db.execute(
                "INSERT INTO auto_refresh_attempts VALUES (?,?) "
                "ON CONFLICT(profile_id) DO UPDATE SET attempted_at=excluded.attempted_at",
                (profile_id, now.isoformat())
            )
            self.db.execute(
                "INSERT INTO auto_refresh_budget VALUES (?,?,?,?)",
                (day, month, profile_id, now.isoformat())
            )
            return True

    def monitor_success(self, guild_id, profile_id, now=None):
        now = now or datetime.now(timezone.utc)
        with self.db:
            self.db.execute(
                """INSERT INTO monitor_health(guild_id,profile_id,last_success,failure_count,last_error)
                   VALUES (?,?,?,0,NULL)
                   ON CONFLICT(guild_id,profile_id) DO UPDATE SET
                     last_success=excluded.last_success, failure_count=0, last_error=NULL""",
                (guild_id, profile_id, now.isoformat())
            )

    def monitor_failure(self, guild_id, profile_id, error, now=None):
        now = now or datetime.now(timezone.utc)
        with self.db:
            self.db.execute(
                """INSERT INTO monitor_health(guild_id,profile_id,last_failure,failure_count,last_error)
                   VALUES (?,?,?,1,?)
                   ON CONFLICT(guild_id,profile_id) DO UPDATE SET
                     last_failure=excluded.last_failure,
                     failure_count=monitor_health.failure_count+1, last_error=excluded.last_error""",
                (guild_id, profile_id, now.isoformat(), str(error)[:180])
            )

    def monitor_health_for(self, guild_id):
        rows = self.db.execute(
            """SELECT w.username,w.profile_id,w.last_checked,w.fetched_at,
                      h.last_success,h.last_failure,
                      coalesce(h.failure_count,0) failure_count,h.last_error
               FROM watches w LEFT JOIN monitor_health h
                ON h.guild_id=w.guild_id AND h.profile_id=w.profile_id
               WHERE w.guild_id=? ORDER BY w.username""", (guild_id,)
        ).fetchall()
        return rows

    def auto_budget_usage(self, now=None):
        now = now or datetime.now(timezone.utc)
        day, month = now.date().isoformat(), now.strftime("%Y-%m")
        day_count = self.db.execute("SELECT count(*) n FROM auto_refresh_budget WHERE day=?", (day,)).fetchone()["n"]
        month_count = self.db.execute("SELECT count(*) n FROM auto_refresh_budget WHERE month=?", (month,)).fetchone()["n"]
        return day_count, month_count

    def reserve_name_lookup(self, now=None, daily_limit=50, monthly_limit=750):
        """Persist name-feature-only allowance across restarts; reserve before request."""
        now = now or datetime.now(timezone.utc)
        day, month = now.date().isoformat(), now.strftime("%Y-%m")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            pause = self.db.execute("SELECT until_epoch FROM name_lookup_pause WHERE id=1").fetchone()
            if pause and pause["until_epoch"] > now.timestamp():
                return False
            row = self.db.execute("SELECT attempts FROM name_lookup_budget WHERE day=?", (day,)).fetchone()
            total = self.db.execute("SELECT coalesce(sum(attempts),0) n FROM name_lookup_budget WHERE day LIKE ?", (month+"-%",)).fetchone()["n"]
            if (row and row["attempts"] >= daily_limit) or total >= monthly_limit:
                return False
            self.db.execute("INSERT INTO name_lookup_budget VALUES (?,1) ON CONFLICT(day) DO UPDATE SET attempts=attempts+1", (day,))
            return True

    def block_name_lookup(self, until_epoch):
        with self.db:
            self.db.execute("INSERT INTO name_lookup_pause VALUES (1,?) ON CONFLICT(id) DO UPDATE SET until_epoch=max(until_epoch,excluded.until_epoch)", (until_epoch,))

    def close(self):
        self.db.close()
