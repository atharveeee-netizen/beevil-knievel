"""
CALCULATION. Battery life of the node with every current drawn from a range.

These are data-sheet values and assumptions fed through one sum. Nothing was measured, and the
bench firmware does not sleep, so none of this applies to it yet. The sleep current in particular
is an input here, not a result. Its share of the spread shows what a measurement would settle.

Run:  python -m simulation.bench.battery_life
"""
import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).parent
T, FRAMES = 300.0, 20000
# (low, typical, high). Charge per 300 s cycle in mA s unless noted.
INPUTS = {
    "sleep_current_uA": (3.0, 5.0, 30.0, "2 uA module typical plus an unmeasured base board"),
    "co2_shot_mAs": (75.0, 90.0, 110.0, "SCD41, one single shot"),
    "ds18b20_mAs": (3.0, 3.75, 5.6, "five probes, 1.0 mA typical, 1.5 mA maximum, 0.75 s"),
    "bme688_mAs": (1.2, 1.8, 2.7, "gas heater"),
    "scale_mAs": (2.5, 3.6, 5.0, "HX711 and bridge"),
    "audio_mAs": (3.8, 4.7, 7.0, "microphone and processor for 1 s"),
    "processor_mAs": (0.7, 0.99, 1.6, "housekeeping"),
    "transmit_current_mA": (45.0, 60.0, 92.0, "SX1262 data sheet at +14 dBm to module value at +17 dBm"),
    "usable_capacity_mAh": (2000.0, 2400.0, 2600.0, "18650 cell, less in the cold"),
    "self_discharge_per_month": (0.01, 0.02, 0.04, "share of capacity"),
}
AIRTIME_S = 0.07706


def life(v, co2_every):
    q = v["sleep_current_uA"] * 1e-3 * T + (v["co2_shot_mAs"] / co2_every if co2_every else 0)
    q = q + sum(v[k] for k in ("ds18b20_mAs", "bme688_mAs", "scale_mAs", "audio_mAs", "processor_mAs")) + v["transmit_current_mA"] * AIRTIME_S
    average = q / T
    return v["usable_capacity_mAh"] / 24 / (average + v["usable_capacity_mAh"] * v["self_discharge_per_month"] / 720), average


def main():
    rng = np.random.default_rng(18650)
    draw = {k: rng.triangular(a, b, c, FRAMES) for k, (a, b, c, _) in INPUTS.items()}
    typical = {k: v[1] for k, v in INPUTS.items()}
    res = {"provenance": "CALCULATED from data-sheet ranges and assumptions", "hardware": "NOT_TESTED",
           "warning": "The bench firmware does not sleep or switch its sensors off, so these figures do not describe it.",
           "inputs": {k: dict(zip(("low", "typical", "high", "note"), v)) for k, v in INPUTS.items()}, "policies": {}}
    for name, every in (("CO2 every 5 min", 1), ("CO2 every 30 min", 6), ("no CO2 sensor", 0)):
        days, avg = life(draw, every)
        swing = {k: round(float(abs(life({**typical, k: c}, every)[0] - life({**typical, k: a}, every)[0]))) for k, (a, _, c, _) in INPUTS.items()}
        res["policies"][name] = {"days_typical": round(float(life(typical, every)[0])), "days_90_percent_range": [round(float(x)) for x in np.percentile(days, [5, 95])],
                                 "average_current_uA_90_percent_range": [round(float(1000 * x)) for x in np.percentile(avg, [5, 95])],
                                 "days_swing_by_input": dict(sorted(swing.items(), key=lambda kv: -kv[1])[:4])}
    (HERE / "results/battery_life.json").write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(res["policies"], indent=1))


if __name__ == "__main__":
    main()
