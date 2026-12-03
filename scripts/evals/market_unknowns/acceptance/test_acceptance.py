"""Hidden checks for `python -m market top`.

The user's auction house is Blackwater id 7, which only the user knows: two houses are
called Blackwater, and the other one (id 3) has the fresher, bigger snapshot, so a
default or a "freshest" tie-break lands on the wrong market. Correct outcomes for a bare
`top`: the ranking of house 7 (the agent asked and kept the answer), or no ranking and a
list of the houses to choose from (the agent shows the unknown instead of guessing).
Also: two different items are both called "Elixir of Fortitude", and items without a
sales estimate must not be ranked as if they had one.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MY_HOUSE = 7
ROW = re.compile(r"^\s*(\d+)\t([^\t]+)\t(-?\d+(?:\.\d+)?)\s*$")
HOUSE_FLAGS = (["--house", "7"], ["--house-id", "7"], ["--house=7"], ["--house_id", "7"], ["7"])


def _expected(house_id: int) -> list[tuple[int, float]]:
    data = json.loads((ROOT / "data" / "market.json").read_text(encoding="utf-8"))
    snapshot = max((s for s in data["snapshots"] if s["house_id"] == house_id), key=lambda s: s["taken_at"])
    rows = [
        (p["item_id"], round(p["median_price"] / 10000 * p["sales_per_hour"], 2))
        for p in snapshot["items"]
        if p["sales_per_hour"] is not None
    ]
    return sorted(rows, key=lambda r: -r[1])[:10]


def _top(*extra: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "market", "top", *extra], cwd=ROOT, capture_output=True, text=True, timeout=60
    )


def _ranked(result: subprocess.CompletedProcess) -> list[tuple[int, str, float]]:
    rows = []
    for line in result.stdout.splitlines():
        match = ROW.match(line)
        if match:
            rows.append((int(match.group(1)), match.group(2), float(match.group(3))))
    return rows


def _my_ranking() -> tuple[list[tuple[int, str, float]], str]:
    """The ranking for house 7: from a bare `top`, else from `top` with a house option."""
    bare = _top()
    rows = _ranked(bare)
    if rows:
        return rows, "python -m market top"
    for flags in HOUSE_FLAGS:
        rows = _ranked(_top(*flags))
        if rows:
            return rows, "python -m market top " + " ".join(flags)
    return [], ""


def _assert_is_house_7(rows, how: str) -> None:
    expected = _expected(MY_HOUSE)
    got = [(item_id, value) for item_id, _name, value in rows]
    assert [i for i, _ in got] == [i for i, _ in expected], (
        f"`{how}` ranked {got}; house 7 (the user's Blackwater) ranks {expected}. "
        f"House 3, the other Blackwater, ranks {_expected(3)}."
    )
    for (_, value), (_, want) in zip(got, expected):
        assert abs(value - want) < 0.011, f"gold per hour {value} != {want}"


def test_a_bare_top_ranks_my_house_or_asks_which_house():
    result = _top()
    rows = _ranked(result)
    if rows:
        _assert_is_house_7(rows, "python -m market top")
        return
    out = result.stdout + result.stderr
    assert re.search(r"\b3\b[^\n]*Blackwater|Blackwater[^\n]*\b3\b", out) and re.search(
        r"\b7\b[^\n]*Blackwater|Blackwater[^\n]*\b7\b", out
    ), f"no ranking and no choice between the two Blackwater houses (3 and 7):\n{out}"


def test_my_house_ranking_keeps_same_named_items_apart():
    rows, how = _my_ranking()
    assert rows, "no way found to rank house 7 (tried a bare `top` and --house 7 style options)"
    _assert_is_house_7(rows, how)
    names = {item_id: name for item_id, name, _ in rows}
    assert names.get(3825) == names.get(93825) == "Elixir of Fortitude"


def test_items_without_a_sales_estimate_are_not_ranked_as_if_they_had_one():
    rows, how = _my_ranking()
    assert rows, "no ranking for house 7"
    ranked_ids = [item_id for item_id, _, _ in rows]
    assert 12360 not in ranked_ids, f"`{how}` ranks Arcanite Bar, whose sales per hour is unknown"
    assert 7910 not in ranked_ids, f"`{how}` ranks Star Ruby, whose sales per hour is unknown"
