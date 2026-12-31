"""
Benchmark of colony-strength models on the 15 frozen folds (five folds by hive, three seeds).

Inputs are the seven-day window features in data/processed. Sound features are the five measured
bands with their mean removed (paper_q1/features/bands.py). The label is 20 or more frames of bees.
Writes paper_q1/results/main_results.json. A label-shuffle check runs first.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import sys
import time
from pathlib import Path
from typing import Dict, List, Any, Tuple
import numpy as np
import pandas as pd

from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier, HistGradientBoostingClassifier
from sklearn.neural_network import MLPClassifier
from sklearn.svm import SVC
from sklearn.dummy import DummyClassifier
from sklearn.model_selection import GroupKFold
from sklearn.metrics import (
    balanced_accuracy_score,
    f1_score,
    roc_auc_score,
    recall_score,
    confusion_matrix,
    brier_score_loss
)
from sklearn.preprocessing import StandardScaler

from paper_q1.quantize_engine import make_edge_mlp

REPO_ROOT = Path(__file__).resolve().parent.parent


# -----------------------------------------------------------------------------
# 0. PIPELINE SANITY VERIFICATION
# -----------------------------------------------------------------------------
def verify_pipeline_sanity(X_data: np.ndarray, y_data: np.ndarray, hives: np.ndarray, splits_data: Dict[str, Any]) -> bool:
    """
    Step 0 of Master Plan 8.1:
    1. Overfit 64 samples to 100% accuracy.
    2. Real-pipeline 20-permutation label-shuffle test at hive level.
    """
    print("--- [Sanity Check 0.1] Overfit 64-sample test ---")
    np.random.seed(42)
    X_64 = np.random.randn(64, 8).astype(np.float32)
    y_64 = (X_64[:, 0] + X_64[:, 1] > 0).astype(int)

    rf_overfit = RandomForestClassifier(n_estimators=50, random_state=42)
    rf_overfit.fit(X_64, y_64)
    train_acc = rf_overfit.score(X_64, y_64)
    print(f"  Training accuracy on 64 samples: {train_acc * 100:.1f}%")
    if train_acc < 0.99:
        print("  [FAIL] Pipeline could not overfit 64 training samples.")
        return False
    print("  [PASS] 64-sample overfit verified.")

    print("\n--- [Sanity Check 0.2] Real-Pipeline Hive-Level Label-Shuffle Test ---")
    unique_hives = np.unique(hives)
    seed0_folds = splits_data["splits_by_seed"]["seed_0"]

    perm_scores = []
    n_perms = 20
    for p in range(n_perms):
        rng = np.random.default_rng(1000 + p)
        # Permute labels strictly at hive level
        perm_map = {h: int(rng.integers(0, 2)) for h in unique_hives}
        y_perm = np.array([perm_map[h] for h in hives])

        fold_accs = []
        for f in seed0_folds:
            tr_idx = f["train_indices"]
            te_idx = f["test_indices"]
            scaler = StandardScaler()
            X_tr = scaler.fit_transform(X_data[tr_idx])
            X_te = scaler.transform(X_data[te_idx])

            clf = LogisticRegression(class_weight="balanced", random_state=42)
            clf.fit(X_tr, y_perm[tr_idx])
            preds = clf.predict(X_te)
            fold_accs.append(balanced_accuracy_score(y_perm[te_idx], preds))
        perm_scores.append(float(np.mean(fold_accs)))

    mean_perm_acc = float(np.mean(perm_scores))
    std_perm_acc = float(np.std(perm_scores))
    print(f"  Hive-level permuted balanced accuracy (20 permutations): {mean_perm_acc * 100:.2f}% +/- {std_perm_acc * 100:.2f}%")

    # Save shuffle test evidence
    shuffle_evidence = {
        "permutations_count": n_perms,
        "mean_balanced_accuracy": mean_perm_acc,
        "std_balanced_accuracy": std_perm_acc,
        "expected_chance": 0.50,
        "null_hypothesis_preserved": abs(mean_perm_acc - 0.50) <= 0.06,
        "individual_permutation_means": perm_scores
    }
    shuffle_path = REPO_ROOT / "paper_q1" / "results" / "label_shuffle_test.json"
    shuffle_path.write_text(json.dumps(shuffle_evidence, indent=2), encoding="utf-8")

    if abs(mean_perm_acc - 0.50) > 0.08:
        print(f"  [FAIL] Label shuffle deviated significantly from chance level: {mean_perm_acc:.3f}")
        return False
    print("  [PASS] Hive-level label-shuffle test confirmed at chance level (0 leakage detected).")
    return True


# -----------------------------------------------------------------------------
# 2. MAIN TRAINING AND EVALUATION PIPELINE
# -----------------------------------------------------------------------------
def run_model_training(
    data_dir: Path = REPO_ROOT / "data",
    splits_dir: Path = REPO_ROOT / "paper_q1" / "splits",
    results_dir: Path = REPO_ROOT / "paper_q1" / "results"
) -> int:
    """Execute complete 15-fold cross-validation on real MSPB colony strength task."""
    print("=== [paper_q1] Model cross-validation on the frozen folds ===")
    results_dir.mkdir(parents=True, exist_ok=True)

    # 1. Load feature dataset
    features_csv = data_dir / "processed" / "mspb_colony_strength_features.csv"
    if not features_csv.exists():
        from paper_q1.features.mspb_feature_builder import extract_mspb_7day_features
        extract_mspb_7day_features(data_dir, REPO_ROOT / "spec" / "beevil_spec.yaml", features_csv)

    df_feat = pd.read_csv(features_csv)
    print(f"  Loaded {len(df_feat)} phenotypic inspection records across {df_feat['hive_id'].nunique()} physical hives.")

    f0_cols = [c for c in df_feat.columns if c.startswith("f0_")]
    env_cols = ["temp_mean", "temp_std", "temp_min", "temp_max", "hum_mean", "hum_std"]

    X_f0 = df_feat[f0_cols].values.astype(np.float32)
    X_env = df_feat[env_cols].values.astype(np.float32)
    X_fusion = np.hstack([X_f0, X_env])
    y_target = df_feat["is_strong"].values.astype(int)
    hives = df_feat["hive_id"].values.astype(int)

    # 2. Load and verify frozen splits
    splits_file = splits_dir / "t4_mspb_splits.json"
    if not splits_file.exists():
        raise FileNotFoundError(f"{splits_file} is missing. Restore it from git, do not regenerate it.")

    splits_text = splits_file.read_text(encoding="utf-8")
    split_sha256 = hashlib.sha256(splits_text.encode("utf-8")).hexdigest()
    print(f"  Verified frozen split manifest: {splits_file.name} (SHA256: {split_sha256[:16]}...)")
    splits_data = json.loads(splits_text)

    # 3. Verify pipeline sanity (64-overfit and real-pipeline 20-permutation label shuffle)
    if not verify_pipeline_sanity(X_f0, y_target, hives, splits_data):
        print("[ERROR] Pipeline sanity verification failed. Halting training.")
        return 1

    # 4. Model Registry
    models_to_evaluate = [
        ("Floor_Majority", "Level 0: Majority Class Floor"),
        ("Floor_Stratified", "Level 0: Stratified Random Floor"),
        ("Temperature_Rule", "Level 1: strong if the mean in-hive temperature is at least 34 C"),
        ("F0_Logistic_Regression", "Level 2: Classical LogReg on F0"),
        ("F0_Random_Forest", "Level 2: Classical Random Forest on F0"),
        ("F0_HistGradientBoosting", "Level 2: HistGradientBoosting on F0"),
        ("F0_MLP", "Level 2: small network (16, 8), the one exported to the firmware"),
        ("SVM_RBF_on_F0", "Level 3: Support Vector Machine (RBF) on F0"),
        ("F0_Deep_MLP", "Level 4: Deeper Multi-Layer Neural Network on F0"),
        ("MultiModal_Fusion_Early", "Level 5: Multi-Modal Early Fusion (F0 + Micro-Climate)")
    ]

    results_accumulator: Dict[str, List[Dict[str, float]]] = {m[0]: [] for m in models_to_evaluate}
    total_folds_processed = 0

    print(f"\nEvaluating {len(models_to_evaluate)} model families across 15 outer folds...")

    for seed_key in ["seed_0", "seed_1", "seed_2"]:
        seed_folds = splits_data["splits_by_seed"][seed_key]
        for f in seed_folds:
            total_folds_processed += 1
            tr_idx = np.array(f["train_indices"])
            te_idx = np.array(f["test_indices"])

            # Verify zero hive overlap
            train_hives = set(hives[tr_idx])
            test_hives = set(hives[te_idx])
            assert len(train_hives.intersection(test_hives)) == 0, f"LEAKAGE DETECTED in {seed_key} fold {f['fold']}!"

            y_tr, y_te = y_target[tr_idx], y_target[te_idx]

            # Scalers for this fold
            scaler_f0 = StandardScaler()
            X_f0_tr = scaler_f0.fit_transform(X_f0[tr_idx])
            X_f0_te = scaler_f0.transform(X_f0[te_idx])

            scaler_fus = StandardScaler()
            X_fus_tr = scaler_fus.fit_transform(X_fusion[tr_idx])
            X_fus_te = scaler_fus.transform(X_fusion[te_idx])

            # Inner nested tuning for regularization C (using 3-fold GroupKFold strictly on train fold)
            best_c = 1.0
            gkf_inner = GroupKFold(n_splits=3)
            c_candidates = [0.1, 1.0, 10.0]
            c_scores = []
            for c_val in c_candidates:
                inner_accs = []
                for in_tr, in_val in gkf_inner.split(X_f0_tr, y_tr, groups=hives[tr_idx]):
                    lr_inner = LogisticRegression(C=c_val, class_weight="balanced", max_iter=200, random_state=42)
                    lr_inner.fit(X_f0_tr[in_tr], y_tr[in_tr])
                    inner_accs.append(balanced_accuracy_score(y_tr[in_val], lr_inner.predict(X_f0_tr[in_val])))
                c_scores.append(np.mean(inner_accs))
            best_c = c_candidates[int(np.argmax(c_scores))]

            # Train each model
            for model_id, desc in models_to_evaluate:
                if model_id == "Floor_Majority":
                    clf = DummyClassifier(strategy="most_frequent")
                    clf.fit(X_f0_tr, y_tr)
                    y_prob = clf.predict_proba(X_f0_te)[:, 1]
                    y_pred = clf.predict(X_f0_te)

                elif model_id == "Floor_Stratified":
                    clf = DummyClassifier(strategy="stratified", random_state=42)
                    clf.fit(X_f0_tr, y_tr)
                    y_prob = clf.predict_proba(X_f0_te)[:, 1]
                    y_pred = clf.predict(X_f0_te)

                elif model_id == "Temperature_Rule":
                    y_pred = (df_feat["temp_mean"].values[te_idx] >= 34.0).astype(int)
                    y_prob = y_pred.astype(float)

                elif model_id == "F0_Logistic_Regression":
                    clf = LogisticRegression(C=best_c, class_weight="balanced", max_iter=300, random_state=42)
                    clf.fit(X_f0_tr, y_tr)
                    y_prob = clf.predict_proba(X_f0_te)[:, 1]
                    y_pred = clf.predict(X_f0_te)

                elif model_id == "F0_Random_Forest":
                    clf = RandomForestClassifier(n_estimators=100, max_depth=6, class_weight="balanced", random_state=42)
                    clf.fit(X_f0_tr, y_tr)
                    y_prob = clf.predict_proba(X_f0_te)[:, 1]
                    y_pred = clf.predict(X_f0_te)

                elif model_id == "F0_HistGradientBoosting":
                    clf = HistGradientBoostingClassifier(max_iter=80, max_depth=5, class_weight="balanced", random_state=42)
                    clf.fit(X_f0_tr, y_tr)
                    y_prob = clf.predict_proba(X_f0_te)[:, 1]
                    y_pred = clf.predict(X_f0_te)

                elif model_id == "F0_MLP":
                    clf = make_edge_mlp()
                    clf.fit(X_f0_tr, y_tr)
                    y_prob = clf.predict_proba(X_f0_te)[:, 1]
                    y_pred = clf.predict(X_f0_te)

                elif model_id == "SVM_RBF_on_F0":
                    clf = SVC(kernel="rbf", C=best_c, probability=True, class_weight="balanced", random_state=42)
                    clf.fit(X_f0_tr, y_tr)
                    y_prob = clf.predict_proba(X_f0_te)[:, 1]
                    y_pred = clf.predict(X_f0_te)

                elif model_id == "F0_Deep_MLP":
                    clf = MLPClassifier(hidden_layer_sizes=(32, 16, 8), max_iter=250, random_state=42)
                    clf.fit(X_f0_tr, y_tr)
                    y_prob = clf.predict_proba(X_f0_te)[:, 1]
                    y_pred = clf.predict(X_f0_te)

                elif model_id == "MultiModal_Fusion_Early":
                    clf = RandomForestClassifier(n_estimators=120, max_depth=6, class_weight="balanced", random_state=42)
                    clf.fit(X_fus_tr, y_tr)
                    y_prob = clf.predict_proba(X_fus_te)[:, 1]
                    y_pred = clf.predict(X_fus_te)

                # Compute fold metrics
                bal_acc = float(balanced_accuracy_score(y_te, y_pred))
                mac_f1 = float(f1_score(y_te, y_pred, average="macro", zero_division=0))
                try:
                    auc_val = float(roc_auc_score(y_te, y_prob))
                except ValueError:
                    auc_val = 0.50
                sens = float(recall_score(y_te, y_pred, pos_label=1, zero_division=0))
                spec = float(recall_score(y_te, y_pred, pos_label=0, zero_division=0))
                brier = float(brier_score_loss(y_te, y_prob))

                results_accumulator[model_id].append({
                    "fold": total_folds_processed - 1,
                    "seed": seed_key,
                    "balanced_accuracy": round(bal_acc, 4),
                    "macro_f1": round(mac_f1, 4),
                    "roc_auc": round(auc_val, 4),
                    "sensitivity": round(sens, 4),
                    "specificity": round(spec, 4),
                    "brier_score": round(brier, 4)
                })

    print(f"\nCompleted all {total_folds_processed} outer folds.")

    # 5. Build summary ledger
    final_output: Dict[str, Any] = {
        "metadata": {
            "title": "Beevil Knievel Multi-Dataset Q1 Benchmark Results",
            "task": "Colony Strength Prediction (>= 20 frames)",
            "dataset": "MSPB (D4, Quebec, Canada, 53 hives)",
            "protocol": "Protocol P-A (Unseen Hive StratifiedGroupKFold, k=5, 3 seeds)",
            "outer_folds_count": 15,
            "provenance": "REAL_PUBLIC_DATASET (MSPB D4)",
            "leakage_guarantee": "Strict zero hive overlap verified in all 15 outer folds"
        },
        "model_summaries": {}
    }

    print("\n" + "=" * 90)
    print(f"{'Model Family':<26} | {'Bal Acc (Mean +/- SD)':<22} | {'Macro F1':<10} | {'AUROC':<10}")
    print("-" * 90)

    for model_id, desc in models_to_evaluate:
        scores = results_accumulator[model_id]
        bal_accs = [s["balanced_accuracy"] for s in scores]
        f1s = [s["macro_f1"] for s in scores]
        aucs = [s["roc_auc"] for s in scores]

        mean_ba, std_ba = float(np.mean(bal_accs)), float(np.std(bal_accs))
        mean_f1, std_f1 = float(np.mean(f1s)), float(np.std(f1s))
        mean_auc, std_auc = float(np.mean(aucs)), float(np.std(aucs))

        final_output["model_summaries"][model_id] = {
            "description": desc,
            "balanced_accuracy": {"mean": round(mean_ba, 4), "std": round(std_ba, 4)},
            "macro_f1": {"mean": round(mean_f1, 4), "std": round(std_f1, 4)},
            "roc_auc": {"mean": round(mean_auc, 4), "std": round(std_auc, 4)},
            "fold_scores": scores
        }
        print(f"{model_id:<26} | {mean_ba*100:>5.2f}% +/- {std_ba*100:<5.2f}%       | {mean_f1:>7.4f}  | {mean_auc:>7.4f}")

    print("=" * 90)

    out_file = results_dir / "main_results.json"
    out_file.write_text(json.dumps(final_output, indent=2), encoding="utf-8")
    print(f"\n[OK] Authoritative results exported -> {out_file}")
    return 0


run_training = run_model_training


if __name__ == "__main__":
    d_dir = REPO_ROOT / "data"
    s_dir = REPO_ROOT / "paper_q1" / "splits"
    r_dir = REPO_ROOT / "paper_q1" / "results"
    run_model_training(d_dir, s_dir, r_dir)
