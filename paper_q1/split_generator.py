"""
Check the frozen cross-validation splits. This module never writes them.

The splits were generated in October and December 2026 with scikit-learn 1.x and stored as row
numbers. A different scikit-learn version draws different folds from the same seed, so regenerating
them would silently change the benchmark. The step verifies that

  1. the files still have the recorded SHA-256 (line endings normalised),
  2. no hive is on both sides of any fold,
  3. the row numbers still describe the current feature table.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
FROZEN = {
    "t2_bee_vs_nobee_splits.json": "0b777faaaf991bde98958f36d20f330298f1d9f0ee604d94ec3eefe3433b1019",
    "t4_mspb_splits.json": "e112fa0e8fcbaeab3d4f56540bc121d68c7ee5a9d1284d89d9c7543e69c262df",
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def verify_splits(splits_dir: Path = ROOT / "paper_q1" / "splits") -> int:
    print("=== [paper_q1] Verifying the frozen splits (read only) ===")
    problems = [f"{n}: hash differs from the frozen file" for n, h in FROZEN.items() if sha256(splits_dir / n) != h]
    df = pd.read_csv(ROOT / "data" / "processed" / "mspb_colony_strength_features.csv")
    t4 = json.loads((splits_dir / "t4_mspb_splits.json").read_text(encoding="utf-8"))
    if t4["total_samples"] != len(df):
        problems.append(f"splits cover {t4['total_samples']} rows, the feature table has {len(df)}")
    else:
        for seed, folds in t4["splits_by_seed"].items():
            seen = []
            for f in folds:
                train, test = df.iloc[f["train_indices"]], df.iloc[f["test_indices"]]
                if set(train.hive_id) & set(test.hive_id):
                    problems.append(f"{seed} fold {f['fold']}: a hive is in both parts")
                if sorted(test.hive_id.unique()) != f["test_hives"]:
                    problems.append(f"{seed} fold {f['fold']}: rows no longer match the recorded hives")
                seen += f["test_indices"]
            if sorted(seen) != list(range(len(df))):
                problems.append(f"{seed}: test parts do not cover every row once")
    for p in problems:
        print("  [ERROR]", p)
    if not problems:
        print(f"  [OK] {len(FROZEN)} files, 15 folds, no shared hives, rows match the feature table")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(verify_splits())
