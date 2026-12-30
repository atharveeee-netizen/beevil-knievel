"""Exploratory paired sensitivity checks. Never rewrite the historical table or splits.
Use the D1 annotation workbook from https://doi.org/10.5281/zenodo.11398835 .
"""
import hashlib
import json
from pathlib import Path
import numpy as np
import openpyxl
import pandas as pd
import sklearn
from sklearn.ensemble import RandomForestClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import balanced_accuracy_score, f1_score, roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
BOOK = DATA / "raw/mspb/D1_ant.xlsx"
CSV = DATA / "processed/mspb_colony_strength_features.csv"
SPLIT = ROOT / "paper_q1/splits/t4_mspb_splits.json"
OUT = ROOT / "paper/results/inspection_sensitivity.json"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def audit():
    if digest(BOOK) != "b6a0e19e8f3ceb0d9e9154fcd625d13f58fb93c6fe7ffa8e1c8a67836f06b751":
        raise ValueError("Check workbook against data/MANIFEST.csv")
    if digest(CSV) != "7c783869a914c9028e0553534b8fa892e10dd28110bf9c68ab77aa57fc7efab7":
        raise ValueError("This historical comparison requires the original row order and values.")
    if digest(SPLIT) not in (SPLIT.parent/"SPLIT_HASHES.md").read_text():
        raise ValueError("Split digest mismatch")
    b = openpyxl.load_workbook(BOOK, read_only=True, data_only=True)
    table = pd.read_csv(CSV)
    lookup = {int(tag)+200000: (int(hive), yard.strip())
              for _, yard, hive, tag in list(b["ID lookup table"].values)[1:]}
    annotations = {}
    for rnd in table.evaluation_round.unique():
        for r in list(b[rnd].values)[2:]:
            if r[2] is None:
                continue
            tag = 200000 + int(r[2])
            key = rnd, tag
            assert key not in annotations
            vals = [v for v in r[4:10] if isinstance(v, (int, float))]
            annotations[key] = (r[0], r[1].strip(), sum(vals) if vals else None,
                                 len(vals), r[3])
    valid, sites, omitted, box_flags = [], [], [], []
    for row in table.itertuples():
        tag = row.sensor_tag
        date, site, total, n, boxes = annotations[row.evaluation_round, tag]
        assert lookup[tag] == (row.hive_id, site)
        assert pd.Timestamp(date) == pd.Timestamp(row.inspection_date)
        sites.append(site)
        valid.append(total is not None)
        id_pair = [row.evaluation_round, int(row.hive_id)]
        if total is None:
            assert row.total_frames == 0
            omitted.append(id_pair)
        else:
            assert np.isclose(total, row.total_frames) and row.is_strong == (total >= 20)
            if n != boxes:
                box_flags.append(id_pair)
    b.close()
    table['yard'] = sites
    assert table.groupby('hive_id').yard.nunique().max() == 1
    return table, np.array(valid), omitted, box_flags


def folds(df, scheme, valid):
    if scheme == 'held_out_hives':
        for seed in json.loads(SPLIT.read_text())["splits_by_seed"].values():
            for fold in seed:
                tr, te = [np.array(fold[k]) for k in ('train_indices', 'test_indices')]
                yield tr[valid[tr]], te[valid[te]]
    else:
        rounds = df.evaluation_round.str[-1].astype(int).to_numpy()
        for yard in sorted(df.yard.unique()):
            here = df.yard.to_numpy() == yard
            for r in ([None] if scheme in ('held_out_yard','matched_yard') else range(3, 7)):
                train, test = valid & ~here, valid & here
                if scheme == 'matched_yard':
                    test &= rounds>=3
                if r:
                    train = train & (rounds < r)
                    test = test & (rounds == r)
                    assert df.inspection_date[train].max() < df.inspection_date[test].min()
                yield np.flatnonzero(train), np.flatnonzero(test)


def stats(y, p):
    pred = p > .5
    return dict(n=len(y), strong=int(y.sum()), ba=float(balanced_accuracy_score(y,pred)),
                macro_f1=float(f1_score(y,pred,average='macro')),
                auroc=float(roc_auc_score(y,p)))


def paired_interval(df, y, a, b):
    # Conditional on fixed out-of-fold predictions. No refitting or site resampling.
    h, ids = np.unique(df.hive_id.to_numpy(),return_inverse=True)
    diff = ((a>.5)==y).astype(float) - ((b>.5)==y).astype(float)
    weights = np.random.default_rng(42).multinomial(len(h), np.full(len(h),1/len(h)),5000)
    scores = []
    for cls in [0,1]:
        count = weights @ np.bincount(ids,weights=(y==cls),minlength=len(h))
        gain = weights @ np.bincount(ids,weights=diff*(y==cls),minlength=len(h))
        scores.append(gain/np.where(count>0,count,np.nan))
    return np.nanpercentile(np.mean(scores,axis=0), [2.5,97.5]).tolist()


def evaluate(df, valid, scheme):
    y = df.is_strong.to_numpy()
    acoustic = df.filter(regex="^f0_").to_numpy(np.float32)
    climate = df.filter(regex="^(temp_|hum_)").to_numpy(np.float32)
    x = {'climate':climate,'acoustic':acoustic,'fusion':np.hstack([acoustic,climate])}
    acc = {k:np.zeros(len(y)) for k in x}
    count = np.zeros(len(y),int)
    fold_ba = {k:[] for k in x}
    for train,test in folds(df,scheme,valid):
        for key in ['hive_id','sensor_tag']:
            assert not set(df[key].iloc[train]) & set(df[key].iloc[test])
        assert len(np.unique(y[train])) == 2 and len(test)>0
        count[test] += 1
        for key, features in x.items():
            scaler = StandardScaler().fit(features[train])
            model = RandomForestClassifier(n_estimators=120,max_depth=6,
                                           class_weight="balanced",random_state=42)
            model.fit(scaler.transform(features[train]),y[train])
            p = model.predict_proba(scaler.transform(features[test]))[:,1]
            acc[key][test] += p
            if len(np.unique(y[test]))==2:
                fold_ba[key].append(float(balanced_accuracy_score(y[test],p>.5)))
    keep = valid.copy()
    if scheme in ('future_other_yard','matched_yard'):
        keep &= df.evaluation_round.str[-1].astype(int).to_numpy()>=3
    assert np.array_equal(count,keep.astype(int)*(3 if scheme=='held_out_hives' else 1))
    p = {k:v[keep]/count[keep] for k,v in acc.items()}
    out = {k:stats(y[keep],v) for k,v in p.items()}
    out['delta_ba'] = out['fusion']['ba'] - out['climate']['ba']
    out['paired_hive_bootstrap_95'] = paired_interval(df[keep],y[keep],p['fusion'],p['climate'])
    if scheme=='held_out_hives':
        out['mean_of_fold_ba'] = {k:float(np.mean(v)) for k,v in fold_ba.items()}
    if scheme != 'held_out_hives':
        out['by_test_yard'] = {}
        for site in sorted(df.yard.unique()):
            mask = df.yard[keep].to_numpy()==site
            out['by_test_yard'][site] = {k:stats(y[keep][mask],v[mask]) for k,v in p.items()}
    return out


if __name__ == '__main__':
    df, valid, omitted, flags = audit()
    result = dict(provenance='EXPLORATORY_MSPB_REANALYSIS', sklearn=sklearn.__version__,
                  sha256={p.name:digest(p) for p in (BOOK,CSV,SPLIT)},
                  no_numeric_frame_count=omitted, box_count_review=flags,
                  scope='Pooled predictions. Paired 95% resampling intervals condition on fitted predictions and two sites.')
    for label,mask in [('historical',np.ones(len(df),bool)), ('observed_frames',valid)]:
        result[label] = {'hives':int(df.hive_id[mask].nunique())}
        for scheme in ['held_out_hives','held_out_yard','matched_yard','future_other_yard']:
            row = evaluate(df,mask,scheme)
            result[label][scheme] = row
            print(label,scheme,row['fusion'],row['climate'],row['paired_hive_bootstrap_95'],flush=True)
    OUT.parent.mkdir(exist_ok=True,parents=True)
    OUT.write_text(json.dumps(result,indent=2,allow_nan=False,ensure_ascii=False)+'\n')
