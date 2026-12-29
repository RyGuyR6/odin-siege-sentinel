import asyncio
import os
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock

from sentinel.namecheck import (parse_names, classify, quota_pause, NameChecker, MAX_BATCH)
from sentinel.storage import Store

def row(name, kind="username", platform="pc"):
    return {"type":kind,"profile":{"username":name,"platform":platform}}

class NamesTests(unittest.TestCase):
    def test_parse(self):
        names, invalid, duplicates=parse_names("=== Finals (3) ===\nOdin\nodin\nThor, Loki\n@name\n")
        self.assertEqual(names,["Odin","Thor","Loki"])
        self.assertEqual((invalid,duplicates),(1,1))

    def test_input_bound(self):
        with self.assertRaises(ValueError):
            parse_names("\n".join("Name"+str(i) for i in range(3001)))

    def test_exact_case_insensitive(self):
        self.assertEqual(classify("Odin",[row("ODIN")]),"found")
        self.assertEqual(classify("Odin",[row("OdinPlus")]),"not_found")
        self.assertEqual(classify("Odin",[row("Odin","alias")]),"not_found")
        self.assertEqual(classify("Odin",[row("Odin",platform="xbox")]),"not_found")

    def test_empty_is_not_available(self):
        self.assertEqual(classify("Odin",[]),"not_found")
        with self.assertRaises(ValueError):
            classify("Odin",{"error":"bad"})
        with self.assertRaises(ValueError):
            classify("Odin",[{}])

    def test_quota(self):
        self.assertEqual(quota_pause({"x-quota-remaining":"25","x-quota-reset":"1000"},100),1000)
        self.assertEqual(quota_pause({"retry-after":"30"},100,True),130)
        self.assertIsNone(quota_pause({"x-quota-remaining":"26"},100))

    def test_budget_persistent_and_resets(self):
        with tempfile.TemporaryDirectory() as d:
            path=os.path.join(d,"state.db")
            now=datetime(2026,12,28,tzinfo=timezone.utc)
            store=Store(path)
            self.assertTrue(store.reserve_name_lookup(now,daily_limit=1,monthly_limit=2))
            self.assertFalse(store.reserve_name_lookup(now,daily_limit=1,monthly_limit=2))
            store.block_name_lookup((now+timedelta(days=1,hours=1)).timestamp())
            store.close()
            store=Store(path)
            self.assertFalse(store.reserve_name_lookup(now+timedelta(days=1),daily_limit=1,monthly_limit=2))
            self.assertTrue(store.reserve_name_lookup(now+timedelta(days=1,hours=2),daily_limit=1,monthly_limit=2))
            self.assertFalse(store.reserve_name_lookup(now+timedelta(days=2),daily_limit=1,monthly_limit=2))
            self.assertTrue(store.reserve_name_lookup(datetime(2027,1,1,tzinfo=timezone.utc),daily_limit=1,monthly_limit=2))
            store.close()


class BatchTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.store=Store(":memory:")
        self.api=type("API",(),{})()
        self.api.search_name=AsyncMock(return_value=(200,[],{}))
        self.checker=NameChecker(self.api,self.store,sleep=AsyncMock())

    def tearDown(self):
        self.store.close()

    async def test_limit_and_pending(self):
        names=["Name"+str(i) for i in range(40)]
        result=await self.checker.check(names)
        self.assertEqual(len(result.not_found),MAX_BATCH)
        self.assertEqual(result.pending,names[MAX_BATCH:])
        self.assertEqual(self.api.search_name.await_count,MAX_BATCH)

    async def test_provider_error_stops(self):
        self.api.search_name.side_effect=[(200,[row("Odin")],{}),(403,None,{})]
        result=await self.checker.check(["Odin","Thor","Loki"])
        self.assertEqual(result.found,["Odin"])
        self.assertEqual(result.unverified,["Thor"])
        self.assertEqual(result.pending,["Loki"])
        self.assertEqual(self.api.search_name.await_count,2)

    async def test_429_persistent_pause(self):
        self.api.search_name.return_value=(429,None,{"retry-after":"3600"})
        result=await self.checker.check(["Odin","Thor"])
        self.assertEqual(result.unverified,["Odin"])
        self.assertEqual(result.pending,["Thor"])
        result2=await self.checker.check(["Thor"])
        self.assertEqual(result2.pending,["Thor"])
        self.assertEqual(self.api.search_name.await_count,1)

    async def test_low_quota_stop_after_good_result(self):
        self.api.search_name.return_value=(200,[],{"x-quota-remaining":"25"})
        result=await self.checker.check(["Odin","Thor"])
        self.assertEqual(result.not_found,["Odin"])
        self.assertEqual(result.pending,["Thor"])

    async def test_concurrent_rejected(self):
        async with self.checker.lock:
            result=await self.checker.check(["Odin"])
        self.assertEqual(result.pending,["Odin"])
        self.api.search_name.assert_not_awaited()

    async def test_daily_limit(self):
        for i in range(50):
            self.assertTrue(self.store.reserve_name_lookup())
        result=await self.checker.check(["Odin"])
        self.assertEqual(result.pending,["Odin"])
        self.api.search_name.assert_not_awaited()
