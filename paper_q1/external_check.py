"""
Does the climate result hold elsewhere? Train on MSPB (Quebec, 2020), test on UrBAN (Montreal, 2021).

UrBAN (Abdollahi et al., doi:10.20383/103.0972, CC BY 4.0) has ten rooftop hives, frame counts
about every two weeks, and temperature and humidity every 15 minutes. Its sound is about 200 GB of
recordings behind a login and is not used here, so this checks climate and season only.

Inputs: data/raw/urban/{inspections_2021.csv,sensor_2021.csv} from github.com/mahsa-abdollahi/UrBAN
Run:    python -m paper_q1.external_check
"""
import json

import numpy as np
import pandas as pd

from paper_q1.sensor_study import CLIMATE, FEATURES, MODELS, N_BOOT, ROOT, f1_from, make_models, per_hive_counts, summary

SRC = ROOT / "data" / "raw" / "urban"
OUT = ROOT / "paper_q1" / "results" / "external_check.json"
TABLE = ROOT / "data" / "processed" / "urban_2021_climate.csv"


def build():
    insp = pd.read_csv(SRC / "inspections_2021.csv")
    fob = ["Fob 1st", "Fob 2nd", "Fob 3rd"]
    insp[fob] = insp[fob].apply(pd.to_numeric, errors="coerce")
    s = pd.read_csv(SRC / "sensor_2021.csv")
    s["dt"] = pd.to_datetime(s["Date"], utc=True)
    s = s.drop_duplicates(["Tag number", "dt"]).dropna(subset=["temperature", "humidity"])
    flow = {"rows": len(insp)}
    insp = insp[insp[fob].notna().any(axis=1)].copy()
    flow["with_frame_count"] = len(insp)
    insp["frames"] = insp[fob].sum(axis=1)
    insp["date"] = pd.to_datetime(insp["Date"]).dt.tz_localize("UTC")
    insp = insp.sort_values("date").drop_duplicates(["Tag number", "date"], keep="last")
    rows = []
    for _, r in insp.iterrows():
        w = s[(s["Tag number"] == r["Tag number"]) & (s.dt >= r.date - pd.Timedelta(days=7)) & (s.dt < r.date)]
        if len(w) < 10:
            continue
        rows.append(dict(hive_id=int(r["Tag number"]), date=str(r.date.date()), frames=r.frames, is_strong=int(r.frames >= 20), readings=len(w),
                         temp_mean=w.temperature.mean(), temp_std=w.temperature.std(), temp_min=w.temperature.min(), temp_max=w.temperature.max(),
                         hum_mean=w.humidity.mean(), hum_std=w.humidity.std()))
    d = pd.DataFrame(rows)
    d["day"] = pd.to_datetime(d.date).dt.dayofyear
    flow["used"] = len(d)
    return d, flow


def main():
    if SRC.exists():
        d, flow = build()
        d.to_csv(TABLE, index=False, float_format="%.6g", lineterminator="\n")
    else:
        d, flow = pd.read_csv(TABLE), None
    m = pd.read_csv(FEATURES)
    m["day"] = pd.to_datetime(m.inspection_date).dt.dayofyear
    y = d.is_strong.to_numpy()
    hives, h = np.unique(d.hive_id, return_inverse=True)
    rng = np.random.default_rng(20261231)
    W = np.vstack([np.ones(len(hives)), rng.multinomial(len(hives), np.full(len(hives), 1 / len(hives)), N_BOOT)])
    res, med = {}, {}
    for name, cols in (("climate", CLIMATE), ("season", ["day"]), ("temperature", CLIMATE[:4])):
        curves = {}
        for k in MODELS:
            p = np.mean([make_models(s)[k].fit(m[cols].to_numpy(float), m.is_strong).predict_proba(d[cols].to_numpy(float))[:, 1] for s in range(5)], axis=0)
            curves[k] = f1_from(W @ per_hive_counts(y, p, h, len(hives)))
            a, b = p[y == 1], p[y == 0]
            res.setdefault(name, {})[k] = {"macro_f1": summary(curves[k]), "auroc": round(float(((a[:, None] > b) + .5 * (a[:, None] == b)).mean()), 3)}
        med[name] = np.median(list(curves.values()), axis=0)
        res[name]["median"] = {"macro_f1": summary(med[name]), "auroc": round(float(np.median([res[name][k]["auroc"] for k in MODELS])), 3)}
    rule = f1_from(per_hive_counts(y, (d.temp_mean >= 34).to_numpy(float), h, len(hives)).sum(0))
    by = d.groupby("date").is_strong.agg(["size", "sum"])
    out = {"provenance": "REAL_PUBLIC_DATASET, trained on MSPB 2020, tested on UrBAN 2021", "flow": flow, "hives": len(hives), "strong": int(y.sum()), "weak": int(len(y) - y.sum()),
           "majority_macro_f1": round(float(f1_from(np.array([y.sum(), len(y) - y.sum(), 0, 0]) if y.mean() >= .5 else np.array([0, 0, y.sum(), len(y) - y.sum()]))), 3),
           "temperature_rule_34C_macro_f1": round(float(rule), 3), "scores": res, "climate_minus_season_macro_f1": summary(med["climate"] - med["season"]), "dates": {k: [int(v["size"]), int(v["sum"])] for k, v in by.iterrows()}}
    OUT.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print({k: v for k, v in out.items() if k not in ("scores",)})
    for n, r in res.items():
        print(n, r["median"], {k: r[k]["macro_f1"]["value"] for k in MODELS})


if __name__ == "__main__":
    main()
