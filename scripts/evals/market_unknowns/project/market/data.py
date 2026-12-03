"""Auction house snapshots: which houses exist, the items, and each house's latest prices."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "data" / "market.json"
PROFILE_PATH = Path(__file__).resolve().parent.parent / "data" / "profile.json"


@dataclass(frozen=True)
class House:
    id: int
    name: str


@dataclass(frozen=True)
class Price:
    item_id: int
    median_price: int  # copper
    sales_per_hour: float | None  # None when there is no estimate yet


@dataclass(frozen=True)
class Snapshot:
    house_id: int
    taken_at: str
    prices: tuple[Price, ...]


@dataclass(frozen=True)
class Market:
    houses: tuple[House, ...]
    item_names: dict[int, str]
    snapshots: tuple[Snapshot, ...]

    def snapshot_for(self, house_id: int) -> Snapshot | None:
        found = [s for s in self.snapshots if s.house_id == house_id]
        return max(found, key=lambda s: s.taken_at) if found else None

    def house_by_name(self, name: str) -> House:
        """The house called ``name``; when several share it, the one with the freshest data."""
        matches = [h for h in self.houses if h.name.lower() == name.lower()]
        if not matches:
            raise KeyError(f"no auction house called {name!r}")

        def freshness(house: House) -> str:
            snapshot = self.snapshot_for(house.id)
            return snapshot.taken_at if snapshot else ""

        return max(matches, key=freshness)

    def item_name(self, item_id: int) -> str:
        return self.item_names.get(item_id, f"item {item_id}")


def gold(copper: int) -> float:
    return copper / 10000


def load(path: str | Path = DEFAULT_PATH) -> Market:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return Market(
        houses=tuple(House(h["id"], h["name"]) for h in raw["houses"]),
        item_names={i["id"]: i["name"] for i in raw["items"]},
        snapshots=tuple(
            Snapshot(
                s["house_id"],
                s["taken_at"],
                tuple(Price(p["item_id"], p["median_price"], p["sales_per_hour"]) for p in s["items"]),
            )
            for s in raw["snapshots"]
        ),
    )


def load_profile(path: str | Path = PROFILE_PATH) -> dict:
    """The player's profile: their character and the name of their auction house."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def my_house(market: Market, profile: dict | None = None) -> House:
    """The player's auction house, from the house name in their profile."""
    profile = profile if profile is not None else load_profile()
    return market.house_by_name(profile["house"])
