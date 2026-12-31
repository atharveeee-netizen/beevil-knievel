# Hashes of the frozen splits

`t4_mspb_splits.json` was regenerated on 16 December 2026, when 13 inspections without a frame
count were removed. Models had been fitted to this dataset since 23 October 2026, so these folds
are fixed but were not chosen before any model was seen. `python -m paper_q1.run splits` checks
the files and never rewrites them.

| Split Manifest | Task | Protocol | Outer Folds | SHA-256 Hash |
|---|---|---|---|---|
| `t2_bee_vs_nobee_splits.json` | T2: Bee vs Non-Bee | P-A (Unseen Hive, k=5, 3 seeds) | 15 | `0b777faaaf991bde98958f36d20f330298f1d9f0ee604d94ec3eefe3433b1019` |
| `t4_mspb_splits.json` | T4: MSPB Phenotype | P-A (Unseen Hive, k=5, 3 seeds) | 15 | `e112fa0e8fcbaeab3d4f56540bc121d68c7ee5a9d1284d89d9c7543e69c262df` |

SHA-256 of the file with LF line endings. No hive appears in both parts of any fold.
