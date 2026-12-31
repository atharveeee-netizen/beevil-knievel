# Superseded results

Kept so that earlier drafts can be checked. Do not cite them. The scripts that wrote them
are in git history before 31 December 2026. `paper_q1/sensor_study.py` replaces them.

| Folder | What was wrong |
|---|---|
| this folder | 306 inspections, of which 13 had no frame count and were scored as weak colonies |
| `ladder_293/` | Correct 293 inspections, but the "gain-invariant" bands still carried loudness, repeated telemetry rows were counted as separate readings, no season baseline was reported, and AUROC pooled the predictions of 53 different models |
| `ladder_293/cusum_eval.json` | Counted queen events but never compared them with alarms. Its "24 hour" window was 24 samples taken 3.75 hours apart |
