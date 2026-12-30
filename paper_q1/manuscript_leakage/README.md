# Leakage ladder manuscript

A methods paper testing whether reported acoustic honeybee colony classifier
scores come from split leakage or from feature encoding.

## Pre-submission checklist (reanalysis complete)

All code, raw-data verification, and missing-label reanalyses (`n = 293` measured inspections across `53` hives, excluding `13` unmeasured inspections from the historical `306`-row table, plus 5-model `climate_only` ablations and paired hive bootstraps) are complete, and `leakage_numbers.tex` / `.sty` and `figures/*.pdf` have been regenerated from the verified result files (`paper_q1/results/historical_306/` preserves the 306-row snapshot for comparison).

Before uploading to *Computers and Electronics in Agriculture*:
1. **Reconcile authors, affiliation, and corresponding email** across `main.tex`, `submission_package/CREDIT_AUTHOR_STATEMENT.md`, and `submission_package/COVER_LETTER.md`.
2. **Reconcile licensing** between root `LICENSE` (proprietary RRU notice) and open-source drafts (`DATA_AVAILABILITY_STATEMENT.md`, `CITATION.cff`).
3. **Compile `main.pdf`** cleanly via `pdflatex main && bibtex main && pdflatex main && pdflatex main` (or upload `paper_q1/manuscript_leakage/` to Overleaf; the committed `main.pdf` predates this revision because `pdflatex` is unavailable on this host).
4. **Confirm** `submission_package/DECLARATION_OF_AI_USE.md`, `SUGGESTED_REVIEWERS.md`, and whether any conference draft disclosure in `COVER_LETTER.md` matches actual venue status.

## Reproduce the clean (`n = 293`) analysis

From the repository root:

```bash
# 1. download the public data (415 MB, SHA-256 verified against MANIFEST.csv)
python -m paper_q1.data_tools.download_mspb

# 2. build the clean feature table (293 measured inspection rows, 53 hives; missing_policy='drop')
python -m paper_q1.features.mspb_feature_builder

# 3. run the inspection-level ladder (4 rungs x 3 transforms + 6-feature climate_only x 5 models + paired hive bootstrap)
python -m paper_q1.leakage_ladder

# 4. run the row-level comparison (86,015 telemetry rows)
python -m paper_q1.leakage_ladder_rows

# 5. reproduce the published row-level protocol, then repair it (202,364 rows from 293 windows)
python -m paper_q1.literature_reproduction

# 6. sweep the label cut-off (15, 20, 25 frames)
python -m paper_q1.threshold_sensitivity

# 7. measure why the original D2 temperature label was abandoned
python -m paper_q1.d2_label_check

# 8. generate numbers and figures from the result files
python -m paper_q1.leakage_spec_generator
python -m paper_q1.leakage_figures

# 9. build the PDF
cd paper_q1/manuscript_leakage
pdflatex main && bibtex main && pdflatex main && pdflatex main
```

## What is generated, what is written

| File | Origin |
|---|---|
| `leakage_numbers.tex` / `.sty` | generated from `paper_q1/results/leakage_ladder.json` and the other result files |
| `figures/*.pdf` | generated from `paper_q1/results/leakage_ladder.json` and `paper_q1/results/literature_reproduction.json` |
| `main.tex` | written by hand, all numbers are macros |
| `references.bib` | written by hand, every entry verified against Crossref or arXiv |

No number in the manuscript is typed directly. `paper_q1/audit_numbers.py`
lists every numeric literal that is not a macro, so each one can be justified.

## Result summary (`n = 293` measured inspections, `53` hives)

The pre-registered headline model on relative bands at P2 is **RandomForest** (`0.7749`, vs `0.7439` historically; `HistGradientBoosting` is `0.7603`). Across 15 model-transform pairs the mean P0-P2 gap is `+0.0073` (`p = 0.188`), falsifying systematic hive leakage at inspection granularity (only `raw|HistGradientBoosting` exceeds 2 SE at `+0.0587`).

| Feature set (`RandomForest`) | P0 random rows | P2 unseen hive | P0 - P2 |
|---|---|---|---|
| relative bands | 0.7782 | 0.7749 | +0.0033 |
| absolute dB bins | 0.7464 | 0.7663 | -0.0199 |
| bands + environment | 0.8689 | 0.8732 | -0.0043 |
| climate only (6 temp + hum) | 0.8783 | 0.8783 | +0.0000 |

Adding 6 indoor climate features raises acoustic-band P2 macro F1 by `9.8` to `14.4` points across models and transfers to an unseen apiary (`P3`), while the 6 climate features alone match or exceed fusion (`P2` `0.8434`-`0.8970`, peaking on `SVM_RBF`; paired fusion minus climate at `P2` gives `-3.8` to `+4.5` pts and at `P1` `-32.3` to `-8.3` pts).

Restoring the row-level protocol (`86,015` rows) brings the leak back, and it is capacity-dependent:

| Model | P0 random rows | P2 unseen hive | Gap |
|---|---|---|---|
| Logistic regression | 0.7144 | 0.7107 | +0.0038 |
| Random forest | 0.7879 | 0.7154 | +0.0725 |
| Hist. gradient boosting | 0.7571 | 0.7136 | +0.0435 |

Aggregation removes the leak and raises the honest score
(inspection-level P2 `0.7749` vs row-level P2 `0.7154` for Random Forest), so aggregating before
splitting is both the safer protocol and the better model.

## Known limitations, stated in the paper

- Three of eight canonical acoustic bands receive no MSPB data, because the
  sensor covers 122 to 580 Hz and the band spec covers 30 to 2000 Hz.
- Only 53 of 94 sensor tags carry colony-strength labels (`298` measured inspections in Excel, `293` after `< 10` telemetry-row filtering; `13` unmeasured inspections were excluded under `missing_policy='drop'`).
- Colony strength is not stable within a hive: 46 of 53 hives (86.8%) change
  class across rounds, and the median within-hive range of total frames is 13.0
  on a 4 to 34 scale. The hive holdout therefore tests generalisation of that
  within-hive change to new hives, not steady-state discrimination.
- The apiary holdout is a two-fold comparison.
- The reproduction (`202,364` rows from `293` windows: RF `88.0%` protocol A vs `77.0%` B) applies the published protocol to this dataset. It does not reproduce the number of any single prior study.
