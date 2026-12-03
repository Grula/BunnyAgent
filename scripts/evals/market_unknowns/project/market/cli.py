"""Command line: python -m market houses | price ITEM [--house NAME]"""

from __future__ import annotations

import argparse
import sys

from market.data import gold, load, my_house


def main(argv: list[str] | None = None, market=None) -> int:
    parser = argparse.ArgumentParser(prog="market")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("houses", help="list the auction houses")
    price = sub.add_parser("price", help="an item's median price on a house")
    price.add_argument("item", help="item id or name")
    price.add_argument("--house", help="auction house name (default: yours, from data/profile.json)")
    args = parser.parse_args(argv)
    market = market or load()

    if args.command == "houses":
        for house in market.houses:
            print(f"{house.id}\t{house.name}")
        return 0

    house = market.house_by_name(args.house) if args.house else my_house(market)
    snapshot = market.snapshot_for(house.id)
    item_id = int(args.item) if args.item.isdigit() else next(
        (i for i, n in market.item_names.items() if n.lower() == args.item.lower()), None
    )
    row = next((p for p in snapshot.prices if p.item_id == item_id), None) if snapshot else None
    if row is None:
        print(f"no price for {args.item} on {house.name}", file=sys.stderr)
        return 1
    print(f"{market.item_name(row.item_id)}: {gold(row.median_price):.2f}g on {house.name}")
    return 0
