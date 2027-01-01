# Beevil Knievel

Low-cost monitoring of honey bee colonies between inspections: a sensor node for the hive, a
gateway that works without the internet, and a study of which sensors are worth their place.

**Authors:** Atharve Dahima and Srajan Mishra (School of Applied Sciences, Engineering and Technology,
Rashtriya Raksha University, Gandhinagar, India) and Vishal Sharma (affiliation to be confirmed).

## What we found

On hives the models had never seen (293 inspections, 53 hives, public MSPB dataset):

| What the model is told | Macro F1 | 95% interval |
|---|---|---|
| Temperature and humidity | **0.87** | 0.82 to 0.91 |
| Temperature, humidity and sound | 0.86 | 0.82 to 0.90 |
| Only which inspection round it was | 0.79 | 0.75 to 0.84 |
| Sound, with microphone gain removed | 0.69 | 0.64 to 0.73 |

- **Temperature and humidity come first.** Sound added nothing certain to them.
- **Season alone beats sound**, so a study without a season baseline can mislead. It even matches
  temperature and humidity when "strong" means 22 frames of bees or more instead of 20.
- **Loudness is not a safe signal.** 24 of the 53 sensors jumped by 10 dB or more overnight while the
  brood stayed equally warm.
- **Check for repeated rows.** 46% of the rows in the public file repeat another row.
- **The result is weaker elsewhere.** Trained on these hives and tested on seven hives in Montréal a
  year later (public UrBAN dataset), temperature and humidity scored 0.66 and the date alone 0.51.

The paper is in [`paper_q1/manuscript_leakage`](paper_q1/manuscript_leakage/main.pdf). It is a draft.

## What works and what does not

| Part | State |
|---|---|
| Gateway and dashboard (`gateway/`) | Work, tested with simulated hives. Password for viewing, key for sending |
| Node firmware (`firmware/`) | Compiles for the RAK4631. Reads DS18B20 or TMP117 and SHTC3, runs a cooling alarm, sends LoRa frames, signed if you give it a key |
| Receiver firmware (`firmware/receiver/`) | Compiles. A second RAK4631 receives the frames and passes them to the gateway |
| Anything on real hardware | **Not tested.** No node has been in a hive and no power, range or timing has been measured |
| Sound on the node | Optional build. Needs a PDM microphone, see [`hardware/README.md`](hardware/README.md) |

The alarm says that the nest is cooling. It does not say why, and nobody has shown that it detects the
loss of a queen. At its normal setting a drop from 35 to 28 °C takes about 28 minutes to trigger, so
the `demo` build runs the same alarm 60 times faster and the dashboard marks it as a demonstration.

![The dashboard with six simulated hives](site/dashboard.png)

Simulations stand in for the missing bench tests. They are listed with their limits in
[`simulation/bench/README.md`](simulation/bench/README.md). None is a measurement.

## Parts and cost

About INR 6,338 for one node: INR 4,800 in parts we have a recorded price for, and INR 1,538 at shop
prices seen on 31 December 2026 (battery and box). The antenna and cable glands have no price yet. The
only parts list is [`hardware/bom.csv`](hardware/bom.csv).

## Run it

```bash
python -m pip install -r requirements-lock.txt
python -m pytest tests -q

python -m gateway.demo                     # dashboard with simulated hives: http://127.0.0.1:8000

BEEVIL_API_KEY=pick-a-key BEEVIL_VIEW_PASSWORD=pick-a-password python -m gateway.server   # real readings
BEEVIL_API_KEY=pick-a-key python -m gateway.usb_node --port COM5     # one node on a USB cable, no radio

pio run -e demo                            # node for a demonstration, alarm 60 times faster
pio run -e bench                           # node on USB
pio run -e field                           # node for a hive, sleeps between reports
pio run -e receiver                        # receiver for the gateway
```

[`REPRODUCIBILITY.md`](REPRODUCIBILITY.md) has the steps that rebuild every result,
[`docs/BENCH_DAY.md`](docs/BENCH_DAY.md) the plan for the first day with real boards, and
[`DEPLOYMENT_GUIDE.md`](DEPLOYMENT_GUIDE.md) the set-up of the gateway.

## Benchmark on frozen folds

Fifteen folds, whole hives held out. Sound features are the five measured bands with gain removed.

<!-- RESULTS:START -->
| Task | Dataset | Protocol | Model | Balanced Accuracy (Mean ± SD) | Macro F1 | AUROC | Provenance |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Colony Strength (T4) | MSPB (53 Hives) | StratifiedGroupKFold (k=5, 15 Folds) | Floor: Majority Class | 50.00% ± 0.00% | 0.3984 | 0.5000 | `REAL_PUBLIC_DATASET` |
| Colony Strength (T4) | MSPB (53 Hives) | StratifiedGroupKFold (k=5, 15 Folds) | Floor: Stratified Random | 50.20% ± 3.53% | 0.4995 | 0.5020 | `REAL_PUBLIC_DATASET` |
| Colony Strength (T4) | MSPB (53 Hives) | StratifiedGroupKFold (k=5, 15 Folds) | Temperature rule (34 C) | 76.56% ± 5.38% | 0.7889 | 0.7656 | `REAL_PUBLIC_DATASET` |
| Colony Strength (T4) | MSPB (53 Hives) | StratifiedGroupKFold (k=5, 15 Folds) | F0: Logistic Regression | 66.21% ± 5.70% | 0.6495 | 0.7065 | `REAL_PUBLIC_DATASET` |
| Colony Strength (T4) | MSPB (53 Hives) | StratifiedGroupKFold (k=5, 15 Folds) | F0: Random Forest | 72.04% ± 6.31% | 0.7145 | 0.8143 | `REAL_PUBLIC_DATASET` |
| Colony Strength (T4) | MSPB (53 Hives) | StratifiedGroupKFold (k=5, 15 Folds) | F0: HistGradientBoosting | 69.93% ± 6.08% | 0.6946 | 0.7782 | `REAL_PUBLIC_DATASET` |
| Colony Strength (T4) | MSPB (53 Hives) | StratifiedGroupKFold (k=5, 15 Folds) | F0: MLP (TinyML Candidate) | 71.71% ± 4.94% | 0.7141 | 0.8217 | `REAL_PUBLIC_DATASET` |
| Colony Strength (T4) | MSPB (53 Hives) | StratifiedGroupKFold (k=5, 15 Folds) | SVM (RBF on F0) | 71.26% ± 6.87% | 0.6816 | 0.8112 | `REAL_PUBLIC_DATASET` |
| Colony Strength (T4) | MSPB (53 Hives) | StratifiedGroupKFold (k=5, 15 Folds) | Deep MLP | 76.52% ± 5.14% | 0.7569 | 0.8209 | `REAL_PUBLIC_DATASET` |
| Colony Strength (T4) | MSPB (53 Hives) | StratifiedGroupKFold (k=5, 15 Folds) | **Multi-Modal Early Fusion** | **84.48% ± 5.64%** | **0.8571** | **0.9363** | `REAL_PUBLIC_DATASET` |
<!-- RESULTS:END -->

One temperature threshold does as well as every model that uses only sound.

## Folders

| Folder | Contents |
|---|---|
| `paper_q1/` | Study code, results, frozen folds, bench protocols, two drafts |
| `paper/` | Conference paper on the node and gateway design |
| `gateway/`, `firmware/`, `spec/`, `hardware/` | The system |
| `site/` | The public web page |
| `simulation/bench/` | Simulations with scripts and results |
| `simulations/` | Real ANSYS screenshots and one solver project |
| `submission/` | The HART report as submitted, with the list of withdrawn claims |
| `tests/` | Tests |

## Limits, licence and AI use

- [`LIMITATIONS.md`](LIMITATIONS.md) lists what has not been shown.
- The repository is **not open source**: see [`LICENSE`](LICENSE). The MSPB data and the tables made from
  it are CC BY-NC 4.0 (Zhu et al., [doi:10.1038/s41597-024-03695-1](https://doi.org/10.1038/s41597-024-03695-1)).
  The UrBAN data (Abdollahi et al., [doi:10.1038/s41597-025-04869-1](https://doi.org/10.1038/s41597-025-04869-1))
  are CC BY 4.0.
  The NU-Hive recordings (Zenodo 1321278) are CC BY 4.0 and are not stored here.
- AI tools (Google Gemini in the Antigravity IDE, OpenAI Codex, Anthropic Claude) wrote much of the
  code and text. `MASTER_PLAN.md` and the commit history show how.
