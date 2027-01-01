# Rebuild the results

Tested on Windows 11 with Python 3.11 and on Linux in GitHub Actions with Python 3.10.

```bash
python -m pip install -r requirements-lock.txt
```

Use the lock file. Other scikit-learn versions give slightly different scores.

## Tests

```bash
bash scripts/fetch_cmsis_dsp.sh     # Arm DSP sources for the signal-processing tests
python -m pytest tests -q
```

Tests that need a compiler skip without a 64-bit `gcc` and `g++`. Six need recordings that are not in
the repository, and four use a process signal that Windows does not have.

## The study

| Command | Result | Time |
|---|---|---|
| `python -m paper_q1.data_tools.download_mspb` | 415 MB from Zenodo, checked by hash | depends on the connection |
| `python -m paper_q1.run features` | feature table, one row per inspection | 1 minute |
| `python -m paper_q1.run splits` | checks the frozen folds, writes nothing | seconds |
| `python -m paper_q1.run study` | every number in the sensors paper | 30 to 60 minutes |
| `python -m paper_q1.run train`, `quantize`, `stats`, `figures`, `numbers` | benchmark, exported model, figures | 2 minutes |
| `python -m paper_q1.run paper` | both PDFs, needs LaTeX | 1 minute |
| `python -m paper_q1.run all` | all of the above | about 1 hour |

The feature table is in the repository, so `train` and later steps work without the download.

`python -m paper_q1.reviewer_checks` repeats the comparison without a cut-off, with other cut-offs and with
varying training microphones, and checks how long the level jumps last. It takes about ten minutes.

### The second dataset

`python -m paper_q1.external_check` trains on MSPB and tests on seven UrBAN hives. It reads
`data/processed/urban_2021_climate.csv`, which is in the repository, and takes about a minute.

## Simulations

```bash
python -m simulation.bench.brood_alarm               # needs the MSPB download and gcc
python -m simulation.bench.lora_reception
python -m simulation.bench.battery_life
python -m simulation.bench.temperature_calibration
python -m simulation.bench.mcu_cycles                # needs unicorn, capstone, pyelftools and one PlatformIO build
python paper/analysis/aloha_sim.py                   # packet collisions between many nodes
```

## Firmware

```bash
python -m pip install platformio
pio run -e bench -e demo -e field -e receiver
```
