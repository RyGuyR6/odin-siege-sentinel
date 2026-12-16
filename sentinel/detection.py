"""Single watched-profile scan, separated from Discord for offline testing.

A newly observed record is NOT proof of a newly issued or active ban.
"""
from dataclasses import dataclass

@dataclass(frozen=True)
class Detection:
    username: str
    fetched_at: str | None
    new_records: tuple[dict, ...]
    profile: dict

async def scan_watch(api, store, row) -> Detection:
    """Read one saved profile ID and record previously unseen ban entries.

    The store handles baseline and deduplication; no alerts are sent here.
    If the provider request fails, state remains unchanged.
    """
    profile = await api.get_profile(row["profile_id"], by_id=True)
    if str(profile["id"]) != str(row["profile_id"]):
        raise ValueError("Stats.cc returned an unexpected profile ID")
    new_records = store.update(row["guild_id"], profile)
    return Detection(
        username=str(profile.get("username") or row["username"]),
        fetched_at=profile.get("fetched_at"),
        new_records=tuple(new_records),
        profile=profile,
    )
