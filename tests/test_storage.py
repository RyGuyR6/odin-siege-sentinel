import tempfile
import unittest
from pathlib import Path
from sentinel.storage import Store

class TestStore(unittest.TestCase):
    def test_old_records_baselined_and_new_deduplicated(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(str(Path(folder) / "watch.sqlite"))
            old = {"reason": "tos-breach", "created_at": "2024-01-01"}
            profile = {"id": "abc", "username": "Example", "bans": [old]}
            store.add(1, profile)
            self.assertEqual(store.update(1, profile), [])
            new = {"reason": "tos-breach", "created_at": "2026-12-15"}
            profile["bans"].append(new)
            self.assertEqual(store.update(1, profile), [new])
            self.assertEqual(store.update(1, profile), [])
            store.remove(1, "abc")
            self.assertEqual(len(store.watches_for(1)), 0)
            store.close()
