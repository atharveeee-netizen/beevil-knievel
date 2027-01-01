"""The website and the README may only quote numbers that the result files contain."""
import csv
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STUDY = json.loads((ROOT / "paper_q1/results/sensor_study.json").read_text(encoding="utf-8"))["inspections"]
OTHER = json.loads((ROOT / "paper_q1/results/external_check.json").read_text(encoding="utf-8"))
SITE = (ROOT / "site/index.html").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")
ROWS = {"Temperature and humidity": "climate", "Temperature, humidity and sound": "climate_bands",
        "Only which inspection round it was": "round", "Sound, with microphone gain removed": "bands"}


def expected(key):
    v = STUDY["scores"]["hive"][key]["median"]["macro_f1"]
    return [f"{v['value']:.2f}", "{:.2f} to {:.2f}".format(*v["ci95"])]


def test_score_tables_match_the_study():
    for label, key in ROWS.items():
        cells = re.search(rf"<tr><td>{label}</td>(.*?)</tr>", SITE).group(1)
        assert re.findall(r">([^<>]+)</td>", cells) == expected(key), label
        row = re.search(rf"^\| {label} \|(.*)\|$", README, re.M).group(1)
        assert [c.strip(" *") for c in row.split("|")] == expected(key), label


def test_second_dataset_and_baseline():
    climate = f"{OTHER['scores']['climate']['median']['macro_f1']['value']:.2f}"
    assert f"scored {climate}" in SITE and climate in README
    assert f"every time scores {STUDY['metadata']['majority_macro_f1']:.2f}" in SITE


def test_node_cost_matches_the_parts_list():
    rows = [r for r in csv.DictReader((ROOT / "hardware/bom.csv").open(encoding="utf-8")) if r["group"] == "node" and r["unit_price_inr"]]
    total = sum(float(r["unit_price_inr"]) * float(r["quantity"]) for r in rows)
    assert f"{total:,.0f}" in README
    assert f"{round(total, -1):,.0f}" in SITE


def test_no_unmeasured_claims():
    for text in (SITE, README):
        assert not re.search(r"94\.2|18 ?[uµ]A|2\.49 ?ms|verified on silicon|queenless|swarm", text, re.I)


def test_site_has_no_scripts_or_motion():
    css = (ROOT / "site/style.css").read_text(encoding="utf-8") + (ROOT / "gateway/static/style.css").read_text(encoding="utf-8")
    assert "<script" not in SITE
    assert not re.search(r"animation|transition|@keyframes|gradient|box-shadow", css)
