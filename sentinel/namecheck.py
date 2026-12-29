"""Bounded, opt-in screening of user-supplied name candidates using Stats.cc search.

Not an Ubisoft availability check. Never force a lookup or cache provider profiles.
"""
import asyncio
import re
from dataclasses import dataclass
from datetime import datetime, timezone
import httpx

MAX_INPUT = 3000
MAX_BATCH = 25
DAILY_LIMIT = 50
MONTHLY_LIMIT = 750
QUOTA_RESERVE = 25
MAX_FILE_BYTES = 64 * 1024

# Local conservative input filter only, not an official Ubisoft validation rule.
CANDIDATE = re.compile(r"[A-Za-z0-9_.-]{3,15}\Z", re.ASCII)


def parse_names(text):
    valid = []
    seen = set()
    skipped = 0
    duplicate = 0
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(("===", "#")):
            continue
        for value in line.split(","):
            name = value.strip()
            if not name:
                continue
            if not CANDIDATE.fullmatch(name):
                skipped += 1
                continue
            key = name.casefold()
            if key in seen:
                duplicate += 1
                continue
            seen.add(key)
            valid.append(name)
            if len(valid) > MAX_INPUT:
                raise ValueError(f"Maximum {MAX_INPUT} unique candidate names per upload.")
    if not valid:
        raise ValueError("No supported candidates. Use one 3–15 character ASCII name per line.")
    return valid, skipped, duplicate


def classify(name, data):
    """Only a current, exact case-insensitive PC username match is positive."""
    if not isinstance(data, list):
        raise ValueError("Unexpected profile search response.")
    for result in data:
        if not isinstance(result, dict) or not isinstance(result.get("profile"), dict):
            raise ValueError("Unexpected profile search item.")
        if not isinstance(result.get("type"), str):
            raise ValueError("Missing search match type.")
        profile = result["profile"]
        if not isinstance(profile.get("username"), str) or not isinstance(profile.get("platform"), str):
            raise ValueError("Missing username or platform.")
    if any(result["type"] == "username"
           and result["profile"]["username"].casefold() == name.casefold()
           and result["profile"]["platform"] == "pc" for result in data):
        return "found"
    # Prefix truncation, restricted applications, hidden/stale profiles and
    # non-Siege accounts can all produce a false negative.
    return "not_found"


def quota_pause(headers, now, rate_limited=False):
    """Return epoch seconds for shared provider cooldown, or None."""
    try:
        remaining = int(headers.get("x-quota-remaining", ""))
    except (TypeError, ValueError):
        remaining = None
    if rate_limited:
        try:
            retry = max(1, int(headers.get("retry-after", "")))
        except (TypeError, ValueError):
            retry = 900
        until = now + retry
    else:
        until = None
    if remaining is not None and remaining <= QUOTA_RESERVE:
        try:
            reset = float(headers.get("x-quota-reset", ""))
            if not (now < reset < now + 90*86400):
                raise ValueError("Invalid quota reset")
        except (TypeError, ValueError):
            reset = now + 3600
        until = max(until or 0, reset)
    return until


@dataclass
class BatchResult:
    found: list
    not_found: list
    unverified: list
    pending: list
    stop_reason: str = ""


class NameChecker:
    def __init__(self, api, store, sleep=asyncio.sleep):
        self.api = api
        self.store = store
        self.sleep = sleep
        self.lock = asyncio.Lock()

    async def check(self, names):
        if self.lock.locked():
            return BatchResult([], [], [], list(names), "Another name batch is already running.")
        async with self.lock:
            result = BatchResult([], [], [], [])
            for index, name in enumerate(names):
                if index >= MAX_BATCH:
                    result.pending = list(names[index:])
                    result.stop_reason = "Per-run limit reached."
                    break
                if not self.store.reserve_name_lookup():
                    result.pending = list(names[index:])
                    result.stop_reason = "Local daily/monthly budget or provider cooldown reached."
                    break
                try:
                    status, data, headers = await self.api.search_name(name)
                    until = quota_pause(headers, datetime.now(timezone.utc).timestamp(),
                                        rate_limited=(status == 429))
                    if until is not None:
                        self.store.block_name_lookup(until)
                    if status != 200:
                        raise ValueError(f"Provider returned HTTP {status}")
                    kind = classify(name, data)
                    getattr(result, kind).append(name)
                except (ValueError, httpx.HTTPError, asyncio.TimeoutError):
                    result.unverified.append(name)
                    result.pending = list(names[index+1:])
                    result.stop_reason = "Provider error; stopped without retrying."
                    break
                if until is not None:
                    result.pending = list(names[index+1:])
                    result.stop_reason = "Provider quota reserve reached."
                    break
                if index + 1 < min(len(names), MAX_BATCH):
                    await self.sleep(1.0)
            return result
