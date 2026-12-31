"""Exploratory checks on the existing inspection table, without raw MSPB downloads."""
import hashlib
import json
from pathlib import Path
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import RandomForestClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import balanced_accuracy_score, roc_auc_score

root = Path(__file__).resolve().parents[1]
csv = root/"data/processed/mspb_colony_strength_features.csv"
split = root/"paper_q1/splits/t4_mspb_splits.json"


def main():
    df = pd.read_csv(csv)
    y = df.is_strong.to_numpy()
    np.testing.assert_array_equal(y,df.total_frames >= 20)
    digest = hashlib.sha256(split.read_bytes()).hexdigest()
    if digest not in (split.parent/"SPLIT_HASHES.md").read_text(encoding="utf-8"):
        raise ValueError("Unexpected split digest")
    folds = []
    for group in json.loads(split.read_text())["splits_by_seed"].values():
        seen = []
        for f in group:
            tr, te = f["train_indices"], f["test_indices"]
            assert sorted(tr + te) == list(range(len(df)))
            for key in ["sensor_tag","hive_id"]:
                assert not set(df[key].iloc[tr]) & set(df[key].iloc[te])
            seen.extend(te)
            folds.append((tr,te))
        assert sorted(seen) == list(range(len(df)))
    f0 = df.filter(regex="^f0_").to_numpy(np.float32)
    env = df.filter(regex="^(temp_|hum_)").to_numpy(np.float32)
    out = dict(provenance="EXPLORATORY_REANALYSIS", sklearn=sklearn.__version__,
               csv_sha256=hashlib.sha256(csv.read_bytes()).hexdigest(), splits_sha256=digest,
               hives=df.hive_id.nunique(), inspections=len(df), group_checks=len(folds),
               min_band2=float(df.f0_band_2_mean.min()),
               strong_fraction=df.groupby("evaluation_round").is_strong.mean().to_dict(), models={})
    for name,x in {"fusion":np.hstack([f0,env]),"climate":env,"temperature":env[:,:4],
                   "acoustic":f0,"round_only":pd.get_dummies(df.evaluation_round).to_numpy(np.float32)}.items():
        ba, auc = [], []
        for tr,te in folds:
            scaler = StandardScaler().fit(x[tr])
            rf = RandomForestClassifier(n_estimators=120,max_depth=6,class_weight="balanced",random_state=42)
            rf.fit(scaler.transform(x[tr]),y[tr])
            p = rf.predict_proba(scaler.transform(x[te]))[:,1]
            ba.append(float(balanced_accuracy_score(y[te],p>.5)))
            auc.append(float(roc_auc_score(y[te],p)))
        out["models"][name] = dict(mean_ba=float(np.mean(ba)),mean_auc=float(np.mean(auc)),fold_ba=ba)
        print(name,np.mean(ba),np.mean(auc),flush=True)
    (root/"paper/results/inspection_ablations.json").write_text(json.dumps(out,indent=2)+"\n")


if __name__ == "__main__":
    main()
