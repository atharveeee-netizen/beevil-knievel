# Where each result comes from

| File in `results/` | Script | Kind |
|---|---|---|
| `sensor_study.json` | `python -m paper_q1.run study` | Real public data (MSPB) |
| `main_results.json`, `statistical_tests.json`, `label_shuffle_test.json` | `run train`, `run stats` | Real public data |
| `edge_quantization.json` | `run quantize` | Computed from array sizes and real public data. Not run on a board |
| `golden_vectors_parity.json` | `run features` | Test tones in Python. Not a hardware test |
| `data_audit.json` | `run audit` | Counts from the raw files |
| `analytical_link_budget.json` | `python -m paper_q1.link_budget_eval` | Calculated |
| `superseded/` | removed scripts | Do not cite |

Simulated bench tests are in `simulation/bench/results/`. Measurements of power, radio and
temperature would be `measured_power_bench.json`, `measured_lora_per.json` and
`measured_temp_calibration.json`. **None of the three exists yet.**
