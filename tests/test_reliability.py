"""Durable outbox tests, using SQLite only—no Discord or API traffic."""
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timezone, timedelta

from sentinel.storage import Store
from sentinel.freshness import freshness

class TestPendingAlerts(unittest.TestCase):
    def test_failed_delivery_survives_restart_then_ack(self):
        with tempfile.TemporaryDirectory() as root:
            dbpath = str(Path(root) / "state.sqlite")
            old = {"reason": "tos-breach", "created_at": "2024-01-01"}
            new = {"reason": "tos-breach", "created_at": "2026-12-15"}
            profile = {"id": "player-one", "username": "Example", "fetched_at": "2026-12-15T01:00:00Z", "bans": [old]}
            store = Store(dbpath)
            store.add(1, profile)
            self.assertEqual(store.pending_count(1), 0)
            profile["bans"] = [old, new]
            self.assertEqual(store.update(1, profile), [new])
            self.assertEqual(store.pending_count(1), 1)
            alert = store.pending()[0]
            self.assertEqual(alert["username"], "Example")
            store.delivery_failed(alert, "simulated Discord outage")
            self.assertEqual(store.pending()[0]["attempts"], 1)
            store.close()

            store = Store(dbpath)
            self.assertEqual(store.update(1, profile), [])
            self.assertEqual(store.pending_count(1), 1)
            store.delivered(store.pending()[0])
            self.assertEqual(store.pending_count(1), 0)
            store.close()

    def test_separate_guilds_and_remove_pending(self):
        with tempfile.TemporaryDirectory() as root:
            store = Store(str(Path(root) / "db.sqlite"))
            profile = {"id": "shared", "username": "A", "bans": []}
            store.add(1, profile)
            store.add(2, profile)
            profile["bans"] = [{"reason": "tos-breach", "created_at": "2026"}]
            store.update(1, profile)
            store.update(2, profile)
            self.assertEqual(store.pending_count(1), 1)
            self.assertEqual(store.pending_count(2), 1)
            store.remove(1, "shared")
            self.assertEqual(store.pending_count(1), 0)
            self.assertEqual(store.pending_count(2), 1)
            store.close()

    def test_upgrade_existing_sqlite_database(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as root:
            path = str(Path(root) / "legacy.sqlite")
            db = sqlite3.connect(path)
            db.executescript("""
                CREATE TABLE channels(guild_id INTEGER PRIMARY KEY,channel_id INTEGER);
                CREATE TABLE watches(guild_id INTEGER,profile_id TEXT,username TEXT,added_at TEXT,last_checked TEXT,fetched_at TEXT,PRIMARY KEY(guild_id,profile_id));
                CREATE TABLE known_bans(guild_id INTEGER,profile_id TEXT,digest TEXT,PRIMARY KEY(guild_id,profile_id,digest));
                INSERT INTO watches VALUES(1,'preserved','Original','2026-12-15',NULL,NULL);
            """)
            db.close()
            store = Store(path)
            self.assertEqual(store.watches_for(1)[0]["username"], "Original")
            self.assertEqual(store.pending_count(1), 0)
            store.close()

class TestFreshness(unittest.TestCase):
    def test_stale_fresh_unknown(self):
        now = datetime(2026,12,16,1,0,tzinfo=timezone.utc)
        self.assertTrue(freshness("2026-12-16T00:30:00Z",now=now).startswith("Fresh"))
        self.assertTrue(freshness("2026-12-14T00:30:00Z",now=now).startswith("STALE"))
        self.assertTrue(freshness(None,now=now).startswith("Unknown"))
        self.assertTrue(freshness("garbled",now=now).startswith("Unknown"))

class TestUpdateRequestCooldown(unittest.TestCase):
    def test_persists_across_restart_and_is_profile_specific(self):
        with tempfile.TemporaryDirectory() as root:
            path = str(Path(root) / "state.sqlite")
            now = datetime(2026, 12, 16, 12, tzinfo=timezone.utc)
            store = Store(path)
            self.assertEqual(store.update_request_wait("one", now=now), 0)
            store.mark_update_requested("one", now=now)
            self.assertEqual(store.update_request_wait("one", now=now), 1800)
            self.assertEqual(store.update_request_wait("two", now=now), 0)
            store.close()
            store = Store(path)
            self.assertEqual(store.update_request_wait("one", now=now + timedelta(minutes=10)), 1200)
            self.assertEqual(store.update_request_wait("one", now=now + timedelta(minutes=31)), 0)
            store.close()
