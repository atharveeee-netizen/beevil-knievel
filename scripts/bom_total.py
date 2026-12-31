"""Print the cost table from hardware/bom.csv. The only place prices are stored is that file."""
import csv
from pathlib import Path

ROWS = list(csv.DictReader((Path(__file__).resolve().parents[1] / "hardware/bom.csv").open(encoding="utf-8")))


def total(group):
    rows = [r for r in ROWS if r["group"] == group]
    priced = sum(int(r["quantity"]) * int(r["unit_price_inr"]) for r in rows if r["unit_price_inr"])
    return priced, [r["part"] for r in rows if not r["unit_price_inr"]]


if __name__ == "__main__":
    for group in ("node", "gateway"):
        priced, missing = total(group)
        print(f"{group}: INR {priced:,} for the priced parts" + (f". Not priced yet: {', '.join(missing)}" if missing else ""))
