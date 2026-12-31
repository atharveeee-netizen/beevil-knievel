"""
SIMULATION. Replay the node's cooling alarm, compiled from the firmware header, on real
MSPB hive temperatures with artificial cooling added.

Controls are the unmodified traces of colonies that stayed strong from round 3 on. An alarm
on them is counted as false, although some may mark a real disturbance. The node settings
were fixed first and checked against the grid on half of the hives. Results are reported for
the other half. Nothing here ran on a node or in a hive,
and the added cooling is not a model of queen loss.

Run:  python -m simulation.bench.brood_alarm
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

from tests.host.build import ROOT, brood_alarm, node_settings, replay

OUT = Path(__file__).with_name("results") / "brood_alarm.json"
START, END = "2020-06-15", "2020-09-01"
K, H = (0.3, 0.5, 0.75, 1.0), (1.0, 2.0, 3.0, 4.0, 6.0, 8.0)
TAU, COLD, CLEAR = 24.0, 20.0, 3.0
EVENTS = {
    "step_1C": lambda t: np.full_like(t, -1.0), "step_2C": lambda t: np.full_like(t, -2.0),
    "step_3C": lambda t: np.full_like(t, -3.0), "ramp_0.1C_per_h": lambda t: -0.1 * t,
}


def traces():
    f = pd.read_csv(ROOT / "data/processed/mspb_colony_strength_features.csv")
    f["r"] = f.evaluation_round.str[-1].astype(int)
    late = f[f.r >= 3].groupby("sensor_tag").is_strong.agg(["min", "size"])
    keep = late[(late["min"] == 1) & (late["size"] >= 3)].index
    d = pd.read_csv(ROOT / "data/raw/mspb/D1_sensor_data.csv", usecols=["tag_number", "date", "time", "temperature"])
    d = d[d.tag_number.isin(keep)]
    d["dt"] = pd.to_datetime(d.date + " " + d.time)
    d = d[(d.dt >= START) & (d.dt < END)].drop_duplicates(["tag_number", "dt"]).dropna().sort_values("dt")
    out = {}
    for tag, g in d.groupby("tag_number"):
        gap = g.dt.diff().dt.total_seconds().fillna(0).to_numpy() / 3600
        out[int(tag)] = (np.cumsum(gap), gap, g.temperature.to_numpy())
    return out


def run(x, gap, p):
    if isinstance(p, str) and p == "fixed_baseline":
        return replay(x, rolling=False)[1]
    if isinstance(p, str):
        return replay(x, rolling=True)[1]
    return brood_alarm(x, gap, p)[0] > 0


def false_alarms(data, p):
    n = days = on = 0
    for t, gap, x in data:
        a = run(x, gap, p)
        n += int((a & ~np.r_[False, a[:-1]]).sum())
        on += float((a * np.minimum(gap, 1)).sum())
        days += np.minimum(gap, 1).sum() / 24
    return {"alarms_per_hive_30_days": round(30 * n / days, 2), "percent_of_time_on": round(100 * on / days / 24, 2),
            "hive_days": round(days, 1)}


def detection(data, p, rng, per_hive=8):
    res = {}
    for name, shape in EVENTS.items():
        hit = total = missed_start = 0
        delays = []
        for t, gap, x in data:
            for on in rng.uniform(72, t[-1] - 48, per_hive):
                m = (t >= on) & (t < on + 24)
                if m.sum() < 48:            # needs mostly complete data after onset
                    continue
                y = x.copy()
                y[t >= on] += shape(t[t >= on] - on)
                a = run(y, gap, p)
                before = np.flatnonzero(t < on)[-1]
                if a[before]:
                    missed_start += 1
                    continue
                total += 1
                w = np.flatnonzero(m & a)
                if len(w):
                    hit += 1
                    delays.append(t[w[0]] - on)
        res[name] = {"events": total, "already_in_alarm": missed_start, "detected_within_24h_percent": round(100 * hit / total, 1),
                     "median_delay_h": round(float(np.median(delays)), 2) if delays else None}
    # a colony that dies: decay to 12 C with a 12 h time constant, never recovering
    quiet = cases = 0
    for t, gap, x in data:
        on = t[-1] * 0.5
        y = np.where(t < on, x, 12 + (x - 12) * np.exp(-np.maximum(t - on, 0) / 12))
        a = run(y, gap, p)
        cases += 1
        quiet += bool((~a[t > on + 36]).any())
    res["dead_colony_goes_quiet"] = f"{quiet} of {cases}"
    return res


def synthetic():
    out = {}
    for label, dt in (("10 s", 10 / 3600), ("5 min", 5 / 60), ("15 min", 0.25)):
        t = np.arange(0, 240, dt)
        x = 34.8 + 0.3 * np.sin(2 * np.pi * t / 24)
        dip = x - ((t >= 96) & (t < 102))
        row = {}
        for name, p in (("fixed_baseline", "fixed_baseline"), ("node_alarm", node_settings())):
            a, b = run(x, np.full(len(t), dt), p), run(dip, np.full(len(t), dt), p)
            after = b & (t >= 102)
            row[name] = {"healthy_percent_of_time_on": round(100 * a.mean(), 1), "hours_on_after_6h_dip_of_1C": round(float(after.sum() * dt), 1)}
        out[label] = row
    return out


def main():
    data = traces()
    tags = sorted(data)
    tune, test = [data[t] for t in tags[::2]], [data[t] for t in tags[1::2]]
    grid = [{"slack_c": k, "threshold_ch": h, **false_alarms(tune, [k, h, TAU, COLD, CLEAR])} for k in K for h in H]
    settings = {"node_alarm": node_settings(), "fixed_baseline": "fixed_baseline", "rolling_24_samples": "rolling_24_samples"}
    result = {
        "provenance": "SIMULATION on real hive temperatures (MSPB, CC BY-NC 4.0) with artificial cooling added",
        "hardware": "NOT_TESTED", "hives": {"tuning": len(tune), "test": len(test)}, "period": [START, END],
        "node_settings": dict(zip(("slack_c", "threshold_ch", "baseline_h", "cold_c", "clear_h"), map(float, np.round(node_settings(), 3)))),
        "tuning_grid": grid,
        "test": {n: {"false_alarms": false_alarms(test, p), "added_cooling": detection(test, p, np.random.default_rng(3))} for n, p in settings.items()},
        "synthetic_daily_cycle_0.3C": synthetic(),
    }
    OUT.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    for g in grid:
        print(g)
    print(json.dumps(result["test"], indent=1)); print(json.dumps(result["synthetic_daily_cycle_0.3C"])); print(result["hives"])


if __name__ == "__main__":
    main()
