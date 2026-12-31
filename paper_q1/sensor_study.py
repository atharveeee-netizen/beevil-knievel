"""
What does a hive microphone add to a thermometer?

Three parts, all on MSPB (Zenodo 11398835) and all written to
paper_q1/results/sensor_study.json:

  inspections  one row per inspection, five classifiers, whole hives held out
               (five folds, ten repeats). Climate, sound, level and season-only
               inputs, random versus whole-hive splits, the other apiary, the
               last round, microphone gain error, and noise in the frame count.
  readings     every stored telemetry row, split at random, then repaired one
               step at a time.
  levels       day-to-day jumps in the recorded sound level.

Scoring rules
  Macro F1 uses the pooled held-out predictions of one repeat at a cut-off of
  0.5, then averages the repeats.
  AUROC compares two inspections only if the same fitted model scored both. The
  same-round AUROC also requires that both come from the same inspection round.
  Intervals resample hives (5000 draws) and condition on the fitted models.

Run:  python -m paper_q1.sensor_study [inspections|readings|levels|all]
"""
from __future__ import annotations

import json
import os
import sys
import time
import warnings
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedGroupKFold, StratifiedKFold
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

from paper_q1.features.bands import BIN_TO_BAND, HZ_COLS, MEASURED_BANDS

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[1]
FEATURES = ROOT / "data" / "processed" / "mspb_colony_strength_features.csv"
RAW = ROOT / "data" / "raw" / "mspb" / "D1_sensor_data.csv"
OUT = ROOT / "paper_q1" / "results" / "sensor_study.json"
REPEATS, FOLDS, N_BOOT = 10, 5, 5000
GAIN_SD = (0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0)
GAIN_DRAWS = 5
JOBS = max(1, (os.cpu_count() or 2) - 2)


def pairs(prefix, names):
    return [f"{prefix}_{n}_{s}" for n in names for s in ("mean", "std")]


CLIMATE = ["temp_mean", "temp_std", "temp_min", "temp_max", "hum_mean", "hum_std"]
BANDS = pairs("f0_band", MEASURED_BANDS)
FLOOR8 = pairs("floor8_band", range(8))
BINS = pairs("raw_bin", range(16))
SETS = {
    "climate": CLIMATE,
    "climate_bands": CLIMATE + BANDS,
    "climate_floor8": CLIMATE + FLOOR8,
    "climate_round": CLIMATE + ["round"],
    "round": ["round"],
    "bins": BINS,
    "floor8": FLOOR8,
    "bands": BANDS,
    "level": ["level_mean", "level_std"],
}


def make_models(seed):
    lr = LogisticRegression(max_iter=5000, class_weight="balanced", random_state=seed)
    mlp = MLPClassifier((32, 16), alpha=1e-3, learning_rate_init=3e-3, max_iter=800, early_stopping=True,
                        n_iter_no_change=30, validation_fraction=0.15, random_state=seed)
    svm = SVC(probability=True, class_weight="balanced", random_state=seed)
    return {
        "logistic": make_pipeline(StandardScaler(), lr),
        "forest": RandomForestClassifier(300, min_samples_leaf=2, class_weight="balanced", random_state=seed),
        "boosting": HistGradientBoostingClassifier(max_iter=200, learning_rate=0.06, max_leaf_nodes=15,
                                                   class_weight="balanced", random_state=seed),
        "mlp": make_pipeline(StandardScaler(), mlp),
        "svm": make_pipeline(StandardScaler(), svm),
    }


MODELS = list(make_models(0))


def with_gain(X, cols, g):
    """Feature change caused by adding g decibels to every bin (g is one value per row)."""
    X = X.copy()
    occupied, empty = 1 - len(MEASURED_BANDS) / 8, -len(MEASURED_BANDS) / 8
    for j, c in enumerate(cols):
        if not c.endswith("_mean"):
            continue
        if c.startswith("raw_bin") or c.startswith("level"):
            X[:, j] += g
        elif c.startswith("floor8_band"):
            X[:, j] += g * (occupied if int(c.split("_")[2]) in MEASURED_BANDS else empty)
    return X


# ------------------------------------------------------------------ scoring
def per_hive_counts(y, p, hive_idx, n_hives):
    """tp, fp, fn, tn per hive for one repeat."""
    yh = p >= 0.5
    cells = [(yh & (y == 1)), (yh & (y == 0)), (~yh & (y == 1)), (~yh & (y == 0))]
    return np.stack([np.bincount(hive_idx, c, n_hives) for c in cells], axis=1)


def f1_from(c):
    tp, fp, fn, tn = np.moveaxis(c, -1, 0)
    pos = 2 * tp / np.maximum(2 * tp + fp + fn, 1e-12)
    neg = 2 * tn / np.maximum(2 * tn + fp + fn, 1e-12)
    return (pos + neg) / 2


def pair_matrix(y, p, group, hive_idx, n_hives):
    """Concordant and total (strong, weak) pairs by hive, restricted to equal `group`."""
    a, b = np.flatnonzero(y == 1), np.flatnonzero(y == 0)
    ok = group[a][:, None] == group[b][None, :]
    diff = p[a][:, None] - p[b][None, :]
    win = np.where(diff > 0, 1.0, np.where(diff == 0, 0.5, 0.0)) * ok
    C, N = np.zeros((n_hives, n_hives)), np.zeros((n_hives, n_hives))
    ia, ib = np.broadcast_to(hive_idx[a][:, None], ok.shape), np.broadcast_to(hive_idx[b][None, :], ok.shape)
    np.add.at(C, (ia, ib), win)
    np.add.at(N, (ia, ib), ok)
    return C, N


class Scorer:
    def __init__(self, y, hives, rounds, seed=20261231):
        self.y, self.rounds = y, rounds
        self.names, self.h = np.unique(hives, return_inverse=True)
        k = len(self.names)
        rng = np.random.default_rng(seed)
        draws = rng.multinomial(k, np.full(k, 1 / k), size=N_BOOT)
        self.W = np.vstack([np.ones(k), draws]).astype(float)  # row 0 is the observed sample

    def curves(self, P, folds):
        """Observed value followed by bootstrap values for each metric, averaged over repeats."""
        k, out = len(self.names), {"macro_f1": 0.0}
        pairs_all, pairs_round = [0, 0], [0, 0]
        for p, f in zip(P, folds):
            out["macro_f1"] = out["macro_f1"] + f1_from(self.W @ per_hive_counts(self.y, p, self.h, k)) / len(P)
            if f is None:
                continue
            for acc, g in ((pairs_all, f), (pairs_round, f * 100 + self.rounds)):
                C, N = pair_matrix(self.y, p, g, self.h, k)
                acc[0], acc[1] = acc[0] + C, acc[1] + N
        for name, (C, N) in (("auroc", pairs_all), ("auroc_same_round", pairs_round)):
            if np.ndim(C):
                den = ((self.W @ N) * self.W).sum(1)
                out[name] = np.where(den > 0, ((self.W @ C) * self.W).sum(1) / np.maximum(den, 1e-12), np.nan)
        return out


def summary(v):
    lo, hi = np.nanpercentile(v[1:], [2.5, 97.5])
    return {"value": round(float(v[0]), 4), "ci95": [round(float(lo), 4), round(float(hi), 4)]}


# ------------------------------------------------------------------ inspections
def fit_fold(cols, X, y, tr, te, seed, gains):
    out, perturbed = {}, {}
    for name, m in make_models(seed).items():
        m.fit(X[tr], y[tr])
        out[name] = m.predict_proba(X[te])[:, 1]
        if gains is not None:  # one stacked call: levels x draws x held-out rows
            stack = np.vstack([with_gain(X[te], cols, g[te]) for draws in gains for g in draws])
            perturbed[name] = m.predict_proba(stack)[:, 1].reshape(len(gains), GAIN_DRAWS, len(te))
    return te, out, perturbed


def run_inspections():
    df = pd.read_csv(FEATURES)
    df["round"] = df["evaluation_round"].str.extract(r"(\d+)").astype(int)
    df["apiary"] = df["sensor_tag"].map(pd.read_parquet(ROOT / "data/processed/tag_to_apiary.parquet")
                                        .set_index("tag_number")["apiary"])
    y, hives, rounds = df["is_strong"].to_numpy(), df["hive_id"].to_numpy(), df["round"].to_numpy()
    n, sc = len(df), Scorer(y, hives, rounds)
    grouped = [list(StratifiedGroupKFold(FOLDS, shuffle=True, random_state=r).split(df, y, hives)) for r in range(REPEATS)]
    random = [list(StratifiedKFold(FOLDS, shuffle=True, random_state=r).split(df, y)) for r in range(REPEATS)]

    # one gain error per hive, drawn once and shared by all feature sets
    rng = np.random.default_rng(7)
    uniq, hidx = np.unique(hives, return_inverse=True)
    base = rng.standard_normal((GAIN_DRAWS, len(uniq)))
    flat = rng.uniform(-3, 3, (GAIN_DRAWS, len(uniq)))
    gains = [[sd * b[hidx] for b in base] for sd in GAIN_SD] + [[u[hidx] for u in flat]]

    jobs, key = [], []
    for split, plan, names in (("hive", grouped, SETS), ("random", random, SETS)):
        for s in names:
            X = df[SETS[s]].to_numpy(float)
            g = gains if split == "hive" and s in ("bands", "floor8", "bins", "level") else None
            for r, folds in enumerate(plan):
                for k, (tr, te) in enumerate(folds):
                    jobs.append(delayed(fit_fold)(SETS[s], X, y, tr, te, r, g)); key.append((split, s, r, k))
    t0 = time.time()
    done = Parallel(n_jobs=JOBS)(jobs)
    print(f"[inspections] {len(jobs)} folds x {len(MODELS)} models in {time.time() - t0:.0f} s")

    P, F, G = {}, {}, {}
    for (split, s, r, k), (te, out, pert) in zip(key, done):
        F.setdefault((split, r), np.zeros(n))[te] = k
        for m in MODELS:
            P.setdefault((split, s, m), np.zeros((REPEATS, n)))[r, te] = out[m]
            if pert:
                a = G.setdefault((s, m), np.zeros((len(gains), GAIN_DRAWS, REPEATS, n)))
                a[:, :, r, te] = np.array(pert[m])

    res, curves = {}, {}
    for split in ("hive", "random"):
        folds = [F[split, r] for r in range(REPEATS)]
        for s in SETS:
            per = {m: sc.curves(P[split, s, m], folds) for m in MODELS}
            curves[split, s] = per
            block = {m: {q: summary(v) for q, v in c.items()} for m, c in per.items()}
            block["median"] = {q: summary(np.median([per[m][q] for m in MODELS], axis=0)) for q in per["logistic"]}
            res.setdefault(split, {})[s] = block

    def contrast(a, b):
        out = {}
        for m in MODELS + ["median"]:
            out[m] = {}
            for q in ("macro_f1", "auroc", "auroc_same_round"):
                pick = (lambda c: np.median([c[x][q] for x in MODELS], axis=0)) if m == "median" else (lambda c: c[m][q])
                out[m][q] = summary(pick(a) - pick(b))
        return out

    H = {s: curves["hive", s] for s in SETS}
    contrasts = {
        "climate_bands_minus_climate": contrast(H["climate_bands"], H["climate"]),
        "climate_minus_round": contrast(H["climate"], H["round"]),
        "climate_round_minus_climate": contrast(H["climate_round"], H["climate"]),
        "round_minus_bands": contrast(H["round"], H["bands"]),
        "floor8_minus_bands": contrast(H["floor8"], H["bands"]),
        "bins_minus_bands": contrast(H["bins"], H["bands"]),
        "random_minus_hive": {s: contrast(curves["random", s], H[s]) for s in SETS},
    }

    labels = [f"{sd:g}" for sd in GAIN_SD] + ["uniform3"]
    gain = {}
    for (s, m), a in G.items():
        k = len(sc.names)
        for i, lab in enumerate(labels):
            f1 = [f1_from(per_hive_counts(y, a[i, d, r], sc.h, k).sum(0)) for d in range(GAIN_DRAWS) for r in range(REPEATS)]
            gain.setdefault(s, {}).setdefault(lab, {})[m] = round(float(np.mean(f1)), 4)
    for s in gain:
        for lab in labels:
            gain[s][lab]["median"] = round(float(np.median([gain[s][lab][m] for m in MODELS])), 4)

    # single-split checks: the other apiary, and the last round
    single = {}
    last = rounds == rounds.max()
    for s in ("climate", "climate_bands", "round", "floor8", "bands", "bins"):
        X = df[SETS[s]].to_numpy(float)
        for lab, folds in (("other_apiary", [(np.flatnonzero(df.apiary != a), np.flatnonzero(df.apiary == a))
                                             for a in sorted(df.apiary.unique())]),
                           ("last_round", [(np.flatnonzero(~last), np.flatnonzero(last))])):
            te_all = np.concatenate([te for _, te in folds])
            got = Parallel(n_jobs=JOBS)(delayed(fit_fold)(SETS[s], X, y, tr, te, seed, None)
                                        for seed in range(3) for tr, te in folds)
            for m in MODELS:
                p = np.zeros((3, n)); f = np.zeros(n)
                for j, (te, out, _) in enumerate(got):
                    p[j // len(folds), te] = out[m]; f[te] = j % len(folds)
                sub = Scorer(y[te_all], hives[te_all], rounds[te_all])
                c = sub.curves(p[:, te_all], [f[te_all]] * 3)
                single.setdefault(lab, {}).setdefault(s, {})[m] = {q: summary(v) for q, v in c.items() if q != "auroc_same_round"}
            single[lab][s]["median_macro_f1"] = round(float(np.median([single[lab][s][m]["macro_f1"]["value"] for m in MODELS])), 4)

    # how often would a counting error flip the label?
    frames = df["total_frames"].to_numpy()
    flips = {f"{sd:g}": round(float(np.mean([((frames + rng.normal(0, sd, n)) >= 20) != (y == 1) for _ in range(2000)])), 4)
             for sd in (0.5, 1, 2, 3)}
    per_round = df.groupby("round").agg(date=("inspection_date", "min"), last_date=("inspection_date", "max"),
                                        inspections=("is_strong", "size"), strong=("is_strong", "sum")).reset_index()
    per_round["weak"] = per_round.inspections - per_round.strong
    lvl = df["level_mean"]
    changed = df.groupby("hive_id")["is_strong"].nunique().gt(1)
    return {
        "metadata": {"provenance": "REAL_PUBLIC_DATASET", "dataset": "MSPB, Zenodo 11398835, CC BY-NC 4.0",
                     "n_inspections": n, "n_hives": int(len(sc.names)), "n_strong": int(y.sum()), "n_weak": int(n - y.sum()),
                     "repeats": REPEATS, "folds": FOLDS, "bootstrap": N_BOOT, "bootstrap_unit": "hive",
                     "gain_draws_per_repeat": GAIN_DRAWS, "feature_counts": {k: len(v) for k, v in SETS.items()},
                     "majority_macro_f1": round(float(f1_from(np.array([y.sum(), n - y.sum(), 0, 0]))), 4),
                     "hives_changing_class": int(changed.sum()),
                     "inspections_per_apiary": df.apiary.value_counts().to_dict(),
                     "hives_per_apiary": df.groupby("apiary").hive_id.nunique().to_dict()},
        "per_round": per_round.to_dict("records"),
        "scores": res, "contrasts": contrasts, "gain_error": gain, "single_split": single,
        "label_flip_rate_by_count_sd": flips,
        "window_level_db": {"min": round(float(lvl.min()), 2), "median": round(float(lvl.median()), 2), "max": round(float(lvl.max()), 2)},
    }


# ------------------------------------------------------------------ readings
def reading_models(seed=0):
    return {
        "logistic": make_pipeline(StandardScaler(), LogisticRegression(max_iter=3000, class_weight="balanced", random_state=seed)),
        "forest": RandomForestClassifier(120, min_samples_leaf=3, class_weight="balanced_subsample", random_state=seed, n_jobs=JOBS),
        "extra_trees": ExtraTreesClassifier(120, min_samples_leaf=3, class_weight="balanced", random_state=seed, n_jobs=JOBS),
        "boosting": HistGradientBoostingClassifier(max_iter=120, learning_rate=0.08, max_leaf_nodes=15,
                                                   class_weight="balanced", random_state=seed),
    }


def run_readings():
    insp = pd.read_csv(FEATURES, parse_dates=["inspection_date"])
    tel = pd.read_csv(RAW, usecols=["date", "time", "tag_number"] + HZ_COLS, low_memory=False)
    tel["dt"] = pd.to_datetime(tel["date"].astype(str) + " " + tel["time"].astype(str), errors="coerce")
    by_tag = dict(tuple(tel[tel.tag_number.isin(insp.sensor_tag)].groupby("tag_number")))
    parts = []
    for i, r in insp.iterrows():
        g = by_tag[r.sensor_tag]
        w = g[(g.dt >= r.inspection_date - pd.Timedelta(days=7)) & (g.dt < r.inspection_date)]
        parts.append(w.assign(window=i, hive=r.hive_id, y=r.is_strong))
    stored = pd.concat(parts, ignore_index=True)
    unique = stored[~stored.duplicated(["window", "dt"])].reset_index(drop=True)
    one = unique.groupby("window").sample(1, random_state=0).reset_index(drop=True)
    avg = insp.assign(hive=insp.hive_id, y=insp.is_strong)
    plan = [("stored_random", stored, HZ_COLS, False), ("unique_random", unique, HZ_COLS, False),
            ("one_per_window_random", one, HZ_COLS, False), ("unique_hive", unique, HZ_COLS, True),
            ("average_hive", avg, BINS, True)]
    out = {"n_rows": {k: int(len(d)) for k, d, _, _ in plan}, "results": {}}
    for key, d, cols, by_hive in plan:
        X, y, hv = d[cols].to_numpy(float), d["y"].to_numpy(int), d["hive"].to_numpy()
        folds = (StratifiedGroupKFold(5, shuffle=True, random_state=0).split(X, y, hv) if by_hive
                 else StratifiedKFold(5, shuffle=True, random_state=0).split(X, y))
        p = {m: np.zeros(len(d)) for m in reading_models()}
        t0 = time.time()
        for tr, te in folds:
            for m, clf in reading_models().items():
                p[m][te] = clf.fit(X[tr], y[tr]).predict_proba(X[te])[:, 1]
        sc = Scorer(y, hv, np.zeros(len(d)))
        for m in p:
            c = sc.W @ per_hive_counts(y, p[m], sc.h, len(sc.names))
            acc = (c[:, 0] + c[:, 3]) / c.sum(1)
            out["results"].setdefault(key, {})[m] = {"accuracy": summary(acc), "macro_f1": summary(f1_from(c))}
        print(f"[readings] {key:22s} n={len(d):6d} {time.time() - t0:4.0f} s  " +
              "  ".join(f"{m} {v['accuracy']['value']:.3f}" for m, v in out["results"][key].items()), flush=True)
    return out


# ------------------------------------------------------------------ level steps
def run_levels(step_db=10.0, max_temp_change=1.0):
    """Day-to-day jumps in sound level while the brood temperature stays put, 10 June to 20 August."""
    from paper_q1.features.bands import overall_level
    from paper_q1.features.mspb_feature_builder import load_readings
    d, counts = load_readings(RAW)
    d = d[d.tag_number.isin(pd.read_csv(FEATURES).sensor_tag) & (d["dt"] >= "2020-06-10") & (d["dt"] < "2020-08-21")]
    d = d.assign(level=overall_level(d[HZ_COLS].to_numpy(float)), day=d["dt"].dt.floor("D"))
    g = d.groupby(["tag_number", "day"]).agg(level=("level", "median"), temp=("temperature", "median"), n=("level", "size")).reset_index()
    g = g[g.n >= 24]
    same = (g.tag_number == g.tag_number.shift()) & (g.day.diff().dt.days == 1)
    jump = same & (g.level.diff().abs() >= step_db) & (g.temp.diff().abs() < max_temp_change)
    show = [202062, 202040, 202213]
    return {"step_db": step_db, "max_temperature_change_c": max_temp_change, "period": ["2020-06-10", "2020-08-20"],
            "sensors": int(g.tag_number.nunique()), "sensors_with_a_step": int(g[jump].tag_number.nunique()), "steps": int(jump.sum()),
            "day_pairs": int(same.sum()), "largest_step_db": round(float(g.level.diff().abs()[jump].max()), 1),
            "telemetry_counts": counts,
            "traces": {str(t): {"day": g[g.tag_number == t].day.dt.strftime("%Y-%m-%d").tolist(), "level_db": g[g.tag_number == t].level.round(2).tolist(),
                                "temperature_c": g[g.tag_number == t].temp.round(2).tolist()} for t in show}}


def main(argv):
    part = argv[1] if len(argv) > 1 else "all"
    if part not in ("inspections", "readings", "levels", "all"):
        raise SystemExit(__doc__)
    data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    if part in ("inspections", "all"):
        data["inspections"] = run_inspections()
    if part in ("readings", "all"):
        data["readings"] = run_readings()
    if part in ("levels", "all"):
        data["levels"] = run_levels()
    import sklearn
    data["versions"] = {"python": sys.version.split()[0], "numpy": np.__version__, "pandas": pd.__version__, "scikit-learn": sklearn.__version__}
    OUT.write_text(json.dumps(data, indent=1, default=str) + "\n", encoding="utf-8")
    print("wrote", OUT.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
