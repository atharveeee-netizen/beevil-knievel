"""
Four questions a reviewer would ask about the sensors paper, answered on the same data and folds.

  count     Predict the number of bee-covered frames itself, without any cut-off.
  cutoff    Repeat the comparison with other definitions of "strong" than 20 frames.
  gain      Let the training microphones differ as well as the test microphones.
  steps     Do the day-to-day jumps in level last, or are they one-day spikes?

Run:  python -m paper_q1.reviewer_checks [count|cutoff|gain|steps|all]     (a few minutes)
"""
import json
import sys

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import RidgeCV
from sklearn.model_selection import GroupKFold, StratifiedGroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from paper_q1.sensor_study import (FEATURES, HZ_COLS, JOBS, MODELS, N_BOOT, RAW, ROOT, SETS, Scorer, fit_fold, make_models, summary,
                                   with_gain)

OUT = ROOT / "paper_q1" / "results" / "reviewer_checks.json"
NAMES = ("climate", "climate_bands", "round", "bins", "bands")


def table():
    df = pd.read_csv(FEATURES)
    df["round"] = df["evaluation_round"].str.extract(r"(\d+)").astype(int)
    return df


def regressors(seed):
    return {"ridge": make_pipeline(StandardScaler(), RidgeCV(np.logspace(-2, 4, 13))),
            "forest": RandomForestRegressor(300, min_samples_leaf=2, random_state=seed),
            "boosting": HistGradientBoostingRegressor(max_iter=200, learning_rate=0.06, max_leaf_nodes=15, random_state=seed)}


def count(repeats=5):
    df = table()
    y, hives = df.total_frames.to_numpy(float), df.hive_id.to_numpy()
    names, h = np.unique(hives, return_inverse=True)
    W = np.vstack([np.ones(len(names)), np.random.default_rng(1).multinomial(len(names), np.full(len(names), 1 / len(names)), N_BOOT)])
    size = W @ np.bincount(h)

    def fold(s, r, tr, te):
        X = df[SETS[s]].to_numpy(float)
        return s, r, te, {k: m.fit(X[tr], y[tr]).predict(X[te]) for k, m in regressors(r).items()}, np.full(len(te), y[tr].mean())

    plan = [(r, tr, te) for r in range(repeats) for tr, te in GroupKFold(5, shuffle=True, random_state=r).split(df, y, hives)]
    err, base = {}, np.zeros((repeats, len(y)))
    for s, r, te, p, mean in Parallel(JOBS)(delayed(fold)(s, *f) for s in NAMES for f in plan):
        base[r, te] = np.abs(mean - y[te])
        for k, v in p.items():
            err.setdefault(s, {}).setdefault(k, np.zeros((repeats, len(y))))[r, te] = np.abs(v - y[te])
    curve = lambda e: (W @ np.bincount(h, e.mean(0))) / size
    med = {s: np.median([curve(e) for e in err[s].values()], axis=0) for s in err}
    return {"target": "frames covered by bees", "mean": round(float(y.mean()), 1), "sd": round(float(y.std()), 1),
            "mean_absolute_error": {**{s: {**{k: round(float(curve(e)[0]), 2) for k, e in err[s].items()}, "median": summary(med[s])} for s in err},
                                    "training_mean": {"median": summary(curve(base))}},
            "contrasts": {"climate_bands_minus_climate": summary(med["climate_bands"] - med["climate"]),
                          "round_minus_climate": summary(med["round"] - med["climate"]), "bands_minus_round": summary(med["bands"] - med["round"])}}


def cutoff(cuts=(16, 18, 20, 22, 24), repeats=3):
    df = table()
    hives, rounds, out = df.hive_id.to_numpy(), df["round"].to_numpy(), {}
    jobs, key, folds = [], [], {}
    for c in cuts:
        y = (df.total_frames >= c).to_numpy(int)
        for r in range(repeats):
            for k, (tr, te) in enumerate(StratifiedGroupKFold(5, shuffle=True, random_state=r).split(df, y, hives)):
                folds.setdefault((c, r), np.zeros(len(df)))[te] = k
                for s in NAMES:
                    jobs.append(delayed(fit_fold)(SETS[s], df[SETS[s]].to_numpy(float), y, tr, te, r, None)); key.append((c, s, r))
    P = {}
    for (c, s, r), (te, p, _) in zip(key, Parallel(JOBS)(jobs)):
        for m in MODELS:
            P.setdefault((c, s, m), np.zeros((repeats, len(df))))[r, te] = p[m]
    for c in cuts:
        y = (df.total_frames >= c).to_numpy(int)
        sc, fs = Scorer(y, hives, rounds), [folds[c, r] for r in range(repeats)]
        cur = {s: [sc.curves(P[c, s, m], fs) for m in MODELS] for s in NAMES}
        med = lambda s, q: np.median([v[q] for v in cur[s]], axis=0)
        out[str(c)] = {"strong": int(y.sum()), "weak": int((1 - y).sum()),
                       **{s: {q: summary(med(s, q)) for q in ("macro_f1", "auroc")} for s in NAMES},
                       "climate_bands_minus_climate_auroc": summary(med("climate_bands", "auroc") - med("climate", "auroc"))}
    return out


def gain(sd=3.0, repeats=5, draws=3):
    """Every hive, in training and in test, gets its own offset. Pooled macro F1, as in the main study."""
    from paper_q1.sensor_study import f1_from, per_hive_counts
    df = table()
    y, hives = df.is_strong.to_numpy(), df.hive_id.to_numpy()
    uniq, h = np.unique(hives, return_inverse=True)
    off = np.random.default_rng(11).normal(0, sd, (repeats, draws, len(uniq)))

    def fold(s, r, d, tr, te):
        X = with_gain(df[SETS[s]].to_numpy(float), SETS[s], off[r, d][h])
        return s, r, d, te, {k: m.fit(X[tr], y[tr]).predict_proba(X[te])[:, 1] for k, m in make_models(r).items()}

    plan = [(r, d, tr, te) for r in range(repeats) for tr, te in StratifiedGroupKFold(5, shuffle=True, random_state=r).split(df, y, hives) for d in range(draws)]
    P = {}
    for s, r, d, te, p in Parallel(JOBS)(delayed(fold)(s, *f) for s in ("bins", "floor8") for f in plan):
        for m, v in p.items():
            P.setdefault((s, m), np.zeros((repeats, draws, len(y))))[r, d, te] = v
    score = {(s, m): float(np.mean([f1_from(per_hive_counts(y, a[r, d], h, len(uniq)).sum(0)) for r in range(repeats) for d in range(draws)])) for (s, m), a in P.items()}
    return {"offset_sd_db": sd, **{s: {**{m: round(score[s, m], 4) for m in MODELS}, "median": round(float(np.median([score[s, m] for m in MODELS])), 4)} for s in ("bins", "floor8")}}


def steps(step_db=10.0, max_temp_change=1.0):
    """For every jump of the main study, compare the median of the three days before with the three days after."""
    from paper_q1.features.bands import overall_level
    from paper_q1.features.mspb_feature_builder import load_readings
    d, _ = load_readings(RAW)
    d = d[d.tag_number.isin(pd.read_csv(FEATURES).sensor_tag) & (d["dt"] >= "2020-06-10") & (d["dt"] < "2020-08-21")]
    d = d.assign(level=overall_level(d[HZ_COLS].to_numpy(float)), day=d["dt"].dt.floor("D"))
    g = d.groupby(["tag_number", "day"]).agg(level=("level", "median"), temp=("temperature", "median"), n=("level", "size")).reset_index()
    g = g[g.n >= 24].reset_index(drop=True)
    shifts = []
    for tag, t in g.groupby("tag_number"):
        t = t.reset_index(drop=True)
        for i in range(1, len(t)):
            a, b = t.loc[i - 1], t.loc[i]
            if (b.day - a.day).days == 1 and abs(b.level - a.level) >= step_db and abs(b.temp - a.temp) < max_temp_change:
                before, after = t[(t.day > a.day - pd.Timedelta(days=3)) & (t.day <= a.day)].level, t[(t.day >= b.day) & (t.day < b.day + pd.Timedelta(days=3))].level
                shifts.append((int(tag), b.level - a.level, after.median() - before.median()))
    s = pd.DataFrame(shifts, columns=["tag", "jump", "lasting"])
    keep = np.sign(s.jump) * s.lasting
    return {"steps": len(s), "up": int((s.jump > 0).sum()), "sensors": int(s.tag.nunique()),
            **{f"still_{k}db_after_3_days": {"steps": int((keep >= k).sum()), "sensors": int(s[keep >= k].tag.nunique())} for k in (5, 10)}}


def main(argv):
    parts = {"count": count, "cutoff": cutoff, "gain": gain, "steps": steps}
    want = list(parts) if len(argv) < 2 or argv[1] == "all" else argv[1:]
    for p in want:
        res = parts[p]()
        data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"provenance": "REAL_PUBLIC_DATASET, MSPB"}
        data[p] = res
        OUT.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(p, json.dumps(res)[:1500], flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
