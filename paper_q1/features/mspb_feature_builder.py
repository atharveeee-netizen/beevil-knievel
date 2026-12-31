"""
Build one row per hive inspection from the MSPB telemetry (Zenodo 11398835).

For every inspection with a numeric frame count, the readings of that hive's
sensor in the seven days strictly before the inspection date are summarised:

  temp_*, hum_*        in-hive climate (mean, sd, min, max)
  f0_band_{1..5}_*     five measured bands, mean of the five subtracted
  level_*              the mean that was subtracted (overall sound level)
  raw_bin_{0..15}_*    the 16 recorded bins in dB
  floor8_band_{0..7}_* the earlier eight-band version, for comparison only

The source file holds many readings more than once, usually because two base
stations received the same transmission. Repeats of a sensor and time stamp are
dropped. Readings with a missing sound value are dropped, never filled.

Run:  python -m paper_q1.features.mspb_feature_builder
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

from paper_q1.data_tools.mspb_phenotypes import parse_colony_strength_evaluations
from paper_q1.features.bands import (
    HZ_COLS, MEASURED_BANDS, floor_filled_bands, overall_level, relative_bands,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
WINDOW_DAYS = 7
MIN_READINGS = 10


def load_readings(csv: Path) -> tuple[pd.DataFrame, dict]:
    """Telemetry with repeats and incomplete sound rows removed, plus the counts."""
    if not csv.exists():
        raise FileNotFoundError(f"{csv} not found. Run: python -m paper_q1.data_tools.download_mspb")
    df = pd.read_csv(csv, usecols=["temperature", "humidity", "tag_number", "date", "time"] + HZ_COLS,
                     low_memory=False)
    df["dt"] = pd.to_datetime(df["date"].astype(str) + " " + df["time"].astype(str), errors="coerce")
    for c in ["tag_number", "temperature", "humidity"] + HZ_COLS:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    counts = {"rows_in_file": int(len(df))}
    df = df.dropna(subset=["dt", "tag_number"])
    df["tag_number"] = df["tag_number"].astype("int64")
    repeat = df.duplicated(["tag_number", "dt"])
    counts["repeated_readings_dropped"] = int(repeat.sum())
    df = df[~repeat]
    missing = df[HZ_COLS].isna().any(axis=1)
    counts["readings_with_missing_sound_dropped"] = int(missing.sum())
    df = df[~missing].sort_values(["tag_number", "dt"], kind="stable")
    counts["unique_readings"] = int(len(df))
    gap = df.groupby("tag_number")["dt"].diff().dt.total_seconds() / 60.0
    counts["median_interval_min"] = float(gap.median())
    return df.drop(columns=["date", "time"]), counts


def _stats(prefix: str, x: np.ndarray, names) -> dict:
    mean, std = x.mean(axis=0), x.std(axis=0)
    out = {}
    for j, n in enumerate(names):
        out[f"{prefix}_{n}_mean"], out[f"{prefix}_{n}_std"] = float(mean[j]), float(std[j])
    return out


def extract_mspb_7day_features(
    data_dir: Path,
    spec_path: Optional[Path] = None,  # kept for callers; band edges live in features/bands.py
    output_path: Optional[Path] = None,
    missing_policy: str = "drop",
) -> pd.DataFrame:
    raw = data_dir / "raw" / "mspb"
    evals = parse_colony_strength_evaluations(raw, missing_policy=missing_policy)
    if evals.empty:
        raise RuntimeError("No colony strength evaluations found in D1_ant.xlsx.")
    readings, counts = load_readings(raw / "D1_sensor_data.csv")
    by_tag = dict(tuple(readings.groupby("tag_number")))

    rows, short = [], 0
    for _, insp in evals.iterrows():
        tag = by_tag.get(insp["sensor_tag"], by_tag.get(insp["nectar_id"]))
        end = pd.to_datetime(insp["inspection_date"])
        w = None if tag is None else tag[(tag["dt"] >= end - pd.Timedelta(days=WINDOW_DAYS)) & (tag["dt"] < end)]
        if w is None or len(w) < MIN_READINGS:
            short += 1
            continue
        t, h, db = w["temperature"].dropna(), w["humidity"].dropna(), w[HZ_COLS].to_numpy(float)
        if len(t) < 2 or len(h) < 2:
            short += 1
            continue
        level = overall_level(db)
        rows.append({
            "evaluation_round": insp["evaluation_round"], "hive_id": int(insp["hive_id"]),
            "sensor_tag": int(insp["sensor_tag"]), "inspection_date": insp["inspection_date"],
            "window_samples": len(w), "total_frames": float(insp["total_frames"]),
            "is_strong": int(insp["is_strong"]),
            "temp_mean": t.mean(), "temp_std": t.std(), "temp_min": t.min(), "temp_max": t.max(),
            "hum_mean": h.mean(), "hum_std": h.std(),
            **_stats("f0_band", relative_bands(db), MEASURED_BANDS),
            "level_mean": float(level.mean()), "level_std": float(level.std()),
            **_stats("raw_bin", db, range(16)),
            **_stats("floor8_band", floor_filled_bands(db), range(8)),
        })

    out = pd.DataFrame(rows)
    counts.update({
        "inspections_listed": int(len(evals) + evals.attrs.get("dropped_unmeasured", 0)),
        "inspections_without_frame_count": int(evals.attrs.get("dropped_unmeasured", 0)),
        "inspections_with_too_few_readings": int(short),
        "inspections_used": int(len(out)), "hives": int(out["hive_id"].nunique()),
        "strong": int(out["is_strong"].sum()), "weak": int((1 - out["is_strong"]).sum()),
        "readings_in_windows": int(out["window_samples"].sum()),
        "missing_policy": missing_policy,
    })
    print(json.dumps(counts, indent=2))
    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        out.to_csv(output_path, index=False, lineterminator="\n", float_format="%.10g")
        output_path.with_suffix(".counts.json").write_text(json.dumps(counts, indent=2) + "\n", encoding="utf-8")
        print(f"Saved {output_path}")
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    p.add_argument("--missing-policy", choices=("drop", "zero"), default="drop",
                   help="inspections without a frame count: drop them (default) or score them as 0 frames")
    p.add_argument("--output", type=Path,
                   default=REPO_ROOT / "data" / "processed" / "mspb_colony_strength_features.csv")
    a = p.parse_args()
    extract_mspb_7day_features(REPO_ROOT / "data", None, a.output, a.missing_policy)
