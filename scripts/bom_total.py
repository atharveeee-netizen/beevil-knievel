"""Print the cost table from hardware/bom.csv. The only place prices are stored is that file."""
import csv
from pathlib import Path

ROWS = list(csv.DictReader((Path(__file__).resolve().parents[1] / "hardware/bom.csv").open(encoding="utf-8")))


def total(group):
    """(sum of known prices, the part of it that was recorded at purchase, parts without a price)."""
    rows = [r for r in ROWS if r["group"] == group]
    cost = lambda r: int(r["quantity"]) * int(r["unit_price_inr"])
    priced = [r for r in rows if r["unit_price_inr"]]
    return sum(map(cost, priced)), sum(cost(r) for r in priced if not r["price_status"].startswith("shop")), [r["part"] for r in rows if not r["unit_price_inr"]]


if __name__ == "__main__":
    for group in ("node", "optional", "gateway", "unused"):
        known, recorded, missing = total(group)
        print(f"{group}: INR {known:,} ({recorded:,} recorded, {known - recorded:,} from shop pages)" + (f". No price: {', '.join(missing)}" if missing else ""))
