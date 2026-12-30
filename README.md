# Beevil Knievel: Precision Apiculture Cyber-Physical Monitoring & Multi-Dataset Benchmark

**Atharve Dahima**, **Srajan Mishra**, and **Vishal Sharma**  
*Atharve Dahima and Srajan Mishra: School of Applied Sciences, Engineering and Technology (SASET), Rashtriya Raksha University, Gandhinagar, Gujarat, India*  
*Vishal Sharma: affiliation to be confirmed*  

[![CI](https://github.com/atharveeee-netizen/beevil-knievel/actions/workflows/ci.yml/badge.svg)](https://github.com/atharveeee-netizen/beevil-knievel/actions)
[![IEEE Conference Paper](https://img.shields.io/badge/Paper-IEEE%20Conference-blue.svg)](paper/main.tex)
[![Q1 Journal Manuscript (COMPAG)](https://img.shields.io/badge/Manuscript-Elsevier%20COMPAG%20Draft-blue.svg)](paper_q1/manuscript_leakage/main.tex)

---

## 1. Overview

Beevil Knievel combines bench firmware for the nRF52840, a Python gateway, demonstration interfaces and offline research pipelines. The sketch assembles a 36-byte v2 structure and logs readings over USB. End-to-end radio reception, microphone capture, board power and field performance remain unverified.

In the earlier 306-row snapshot, 13 inspections with no numeric frame counts were encoded as zero. Excluding unmeasured inspections (`missing_policy='drop'`) yields **293 measured inspections** across 53 physical hives (`194` strong, `99` weak); the 306-row snapshot is preserved in [`paper_q1/results/historical_306/`](paper_q1/results/historical_306/) and the missing-label, climate-only (`env`), and host checks are summarized in [`HOST_VALIDATION.md`](HOST_VALIDATION.md) and [`paper_q1/manuscript_leakage/README.md`](paper_q1/manuscript_leakage/README.md). On the cleaned `293`-inspection leakage ladder, 6 indoor climate features alone match or exceed acoustic-plus-climate fusion across unseen hives (`0.8434`–`0.8970`), unseen apiaries (`0.8117`–`0.8709`), and temporal holdout (up to `0.8451`).

> [!IMPORTANT]
> **No live apiary deployment.** The processed MSPB table comes from third-party field observations. Host checks use simulated UART traffic, synthetic signals and six unlabelled recordings. Radio and energy budgets are models.

---

## 2. Key Results

The following benchmark metrics are generated programmatically across 15 outer test folds with complete physical colony isolation (`hive_id` grouping) on the cleaned `293`-inspection dataset from [`paper_q1/results/main_results.json`](paper_q1/results/main_results.json) (acoustic-only and multimodal baselines; see [`paper_q1/results/leakage_ladder.json`](paper_q1/results/leakage_ladder.json) for the 6-feature climate-only ablation):

<!-- RESULTS:START -->
| Task | Dataset | Protocol | Model | Balanced Accuracy (Mean ± SD) | Macro F1 | AUROC | Provenance |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Colony Strength (T4) | MSPB (293 insp., 53 Hives) | StratifiedGroupKFold (k=5, 15 Folds) | Floor: Majority Class | 50.00% ± 0.00% | 0.3984 | 0.5000 | `REAL_PUBLIC_DATASET` |
| Colony Strength (T4) | MSPB (293 insp., 53 Hives) | StratifiedGroupKFold (k=5, 15 Folds) | Floor: Stratified Random | 50.20% ± 3.53% | 0.4995 | 0.5020 | `REAL_PUBLIC_DATASET` |
| Colony Strength (T4) | MSPB (293 insp., 53 Hives) | StratifiedGroupKFold (k=5, 15 Folds) | Repo Heuristic V1 | 76.56% ± 5.38% | 0.7889 | 0.7656 | `REAL_PUBLIC_DATASET` |
| Colony Strength (T4) | MSPB (293 insp., 53 Hives) | StratifiedGroupKFold (k=5, 15 Folds) | F0: Logistic Regression | 76.58% ± 5.15% | 0.7508 | 0.8416 | `REAL_PUBLIC_DATASET` |
| Colony Strength (T4) | MSPB (293 insp., 53 Hives) | StratifiedGroupKFold (k=5, 15 Folds) | F0: Random Forest | 77.95% ± 4.96% | 0.7837 | 0.8652 | `REAL_PUBLIC_DATASET` |
| Colony Strength (T4) | MSPB (293 insp., 53 Hives) | StratifiedGroupKFold (k=5, 15 Folds) | F0: HistGradientBoosting | 76.15% ± 4.09% | 0.7507 | 0.8663 | `REAL_PUBLIC_DATASET` |
| Colony Strength (T4) | MSPB (293 insp., 53 Hives) | StratifiedGroupKFold (k=5, 15 Folds) | F0: MLP (TinyML Candidate) | 77.31% ± 5.58% | 0.7601 | 0.8520 | `REAL_PUBLIC_DATASET` |
| Colony Strength (T4) | MSPB (293 insp., 53 Hives) | StratifiedGroupKFold (k=5, 15 Folds) | SVM (RBF on F0) | 75.43% ± 4.94% | 0.7374 | 0.8462 | `REAL_PUBLIC_DATASET` |
| Colony Strength (T4) | MSPB (293 insp., 53 Hives) | StratifiedGroupKFold (k=5, 15 Folds) | Deep MLP | 78.47% ± 4.20% | 0.7874 | 0.8739 | `REAL_PUBLIC_DATASET` |
| Colony Strength (T4) | MSPB (293 insp., 53 Hives) | StratifiedGroupKFold (k=5, 15 Folds) | **Multi-Modal Early Fusion** | **84.84% ± 4.10%** | **0.8605** | **0.9409** | `REAL_PUBLIC_DATASET` |
| Colony Strength (T4) | MSPB (293 insp., 53 Hives) | StratifiedGroupKFold (k=5, 15 Folds) | Hive-Adaptive Normalization | 77.26% ± 5.03% | 0.7559 | 0.8461 | `REAL_PUBLIC_DATASET` |
<!-- RESULTS:END -->

---

## 3. Evidence Status Ledger

Every empirical claim in this repository is explicitly tagged with its operational provenance:

| Subsystem / Claim | Status | Provenance Tag | Primary Evidence File |
| :--- | :--- | :--- | :--- |
| **Colony Strength Benchmark (T4)** | Evaluated (15 Folds, 293 insp., 53 Hives) | `REAL_PUBLIC_DATASET` | [`paper_q1/results/main_results.json`](paper_q1/results/main_results.json) |
| **Statistical Significance (Friedman/t-test)** | Tested ($p = 0.0005$ vs Heuristic) | `REAL_PUBLIC_DATASET` | [`paper_q1/results/statistical_tests.json`](paper_q1/results/statistical_tests.json) |
| **Anti-Leakage Label Shuffle Test** | Verified ($48.55\% \pm 4.73\%$ in train engine) | `REAL_PUBLIC_DATASET` | [`paper_q1/results/label_shuffle_test.json`](paper_q1/results/label_shuffle_test.json) |
| **INT8 Quantization Parity ($\Delta = 0.28\%$)** | Evaluated (15 Folds, FP32 75.84% vs INT8 75.56%) | `NUMERICAL_SIMULATION` | [`paper_q1/results/edge_quantization.json`](paper_q1/results/edge_quantization.json) |
| **DSP output agreement** | Python vs compiled C++ | `HOST_CPP_CMSIS_DSP` | [host report](paper/results/host_parity.json) |
| **Page CUSUM Anomaly Detection** | Evaluated (14 Queen Events) | `REAL_PUBLIC_DATASET` | [`paper_q1/results/cusum_eval.json`](paper_q1/results/cusum_eval.json) |
| **LoRa PHY Link Budget (Canopy 0.62 km)** | Analytical (Two-Ray + ITU) | `ANALYTICAL_MODEL` | [`paper_q1/results/analytical_link_budget.json`](paper_q1/results/analytical_link_budget.json) |
| **Node Firmware Logic (Frame v2)** | Unverified: no bring-up evidence recorded | `PENDING_HARDWARE_BENCH` | [`firmware/src/main.cpp`](firmware/src/main.cpp) |
| **Conducted RF Sensitivity Test** | Pending Bench Test | `PENDING_HARDWARE_BENCH` | [`paper_q1/human_tasks/03_conducted_lora_attenuation_test.md`](paper_q1/human_tasks/03_conducted_lora_attenuation_test.md) |
| **Dynamic Current Profiling (PPK2/DSO)** | Pending Bench Test | `PENDING_HARDWARE_BENCH` | [`paper_q1/human_tasks/02_hardware_bench_measurements.md`](paper_q1/human_tasks/02_hardware_bench_measurements.md) |
| **Temperature 2-Point Calibration** | Pending Bench Test | `PENDING_HARDWARE_BENCH` | [`paper_q1/human_tasks/04_temperature_sensor_2point_calibration.md`](paper_q1/human_tasks/04_temperature_sensor_2point_calibration.md) |

---

## 4. Repository Structure

```text
beevil-knievel/
├── paper/                    # IEEE Conference Paper artifact (main.tex, bib, 6 vector figures)
│   ├── main.tex              # IEEEtran conference manuscript
│   ├── references.bib        # Comprehensive bibliography
│   ├── figs/                 # 6 publication-ready vector figures + photos
│   └── run_all.sh            # Script to regenerate all paper results & figures
├── paper_q1/                 # Journal manuscript pipeline (submission artifact)
│   ├── data_tools/           # Ingestion, MSPB phenotype mapping, and forensic audit
│   ├── features/             # Firmware-faithful 8-band DSP feature engine
│   ├── splits/               # Cryptographically frozen StratifiedGroupKFold splits
│   ├── results/              # Programmatic JSON result files (no manual numbers)
│   ├── figures/              # Vector PDF and PNG publication figures
│   ├── manuscript/           # Elsevier Q1 LaTeX manuscript (main.tex, numbers.tex)
│   ├── human_tasks/          # Physical bench measurement protocols & checklists
│   └── run.py                # Unified cross-platform CLI entrypoint
├── firmware/                 # Node C++ source (RAK4631 WisBlock, CMSIS-DSP, SX1262)
├── gateway/                  # Gateway daemon (FastAPI, SQLite WAL, Waveshare SX1262)
├── spec/                     # Canonical machine-readable schema (beevil_spec.yaml)
├── data/                     # Public dataset ingest & cryptographic MANIFEST.csv
├── tests/                    # Pytest test suite (DSP, gateway wire protocol, telemetry)
├── archive/                  # [LEGACY] Archived competition files & mock scripts (not in paper)
├── CITATION.cff              # Machine-readable citation metadata
├── LIMITATIONS.md            # Comprehensive scientific limitations & disclosures
└── LICENSE                   # Repository terms
```

---

## 5. Hardware Specification

The node hardware consists strictly of verified and physically populated components listed in [`paper_q1/human_tasks/hardware_inventory.md`](paper_q1/human_tasks/hardware_inventory.md):

```mermaid
graph TD
    subgraph "Field Node (RAK4631 Core)"
        MCU["Nordic nRF52840 MCU<br/>(ARM Cortex-M4F @ 64 MHz)"]
        MIC["INMP441 MEMS Mic<br/>(I2S DMA, 16 kHz)"] -->|I2S| MCU
        PROBE["DS18B20 Sealed Probe<br/>(Brood Core Temp)"] -->|1-Wire| MCU
        AMB["Sensirion SHTC3<br/>(Ambient Temp & RH)"] -->|I2C| MCU
        LORA["Semtech SX1262 RF<br/>(+14 dBm, 865 MHz)"] <-->|SPI| MCU
        BAT["Single-Cell Li-ion<br/>(3000 mAh Nominal)"] --> MCU
    end
    subgraph "Edge Gateway"
        GW_HAT["Waveshare SX1262 HAT<br/>(Ebyte E22-900T22S)"] -->|UART| RPI["Raspberry Pi 3B+<br/>(SQLite WAL, FastAPI)"]
    end
    LORA -.->|LoRa IN865 PHY<br/>36-Byte Frame v2| GW_HAT
```

### Bill of Materials (Populated Hardware)
| Subsystem | Part Number | Vendor / Source | Date Acquired | Unit Cost (INR) |
| :--- | :--- | :--- | :--- | :--- |
| Core Node | RAK4631 (nRF52840 + SX1262) | RAKwireless | Sep 2026 | ₹2,850 |
| Base Board | RAK5005-O / RAK19007 | RAKwireless | Sep 2026 | ₹1,450 |
| Brood Probe | Maxim DS18B20 (Waterproof) | Robu.in | Sep 2026 | ₹180 |
| Microclimate | Sensirion SHTC3 Breakout | Robu.in | Sep 2026 | ₹320 |
| Acoustic | INMP441 Omnidirectional MEMS | Robu.in | Sep 2026 | ₹210 |
| Gateway Host | Raspberry Pi 3 Model B+ | Element14 India | Existing Lab | ₹3,600 |
| Gateway Radio| Waveshare SX1262 LoRa HAT | Robu.in | Sep 2026 | ₹1,950 |

---

## 6. Public Datasets & Ingestion

No third-party proprietary data is redistributed in this repository. All datasets are ingested directly from verified scientific repositories and validated via [`data/MANIFEST.csv`](data/MANIFEST.csv):

1. **MSPB (D4)**: *MSPB: a longitudinal multi-sensor dataset with phenotypic trait measurements from honey bees* (Québec, Canada). Zhu, Abdollahi, Maucourt et al., *Scientific Data* 11, 860 (2024). DOI: [10.1038/s41597-024-03695-1](https://doi.org/10.1038/s41597-024-03695-1). Licence: **CC-BY 4.0**.
2. **Zenodo Record 1321278 (D2)**: *NU-Hive Honey Bee Audio Dataset*. Nolasco et al. (2018). DOI: [10.5281/zenodo.1321278](https://doi.org/10.5281/zenodo.1321278). Licence: **CC-BY 4.0**.

Download and verify datasets:
```bash
python -m paper_q1.run data
```

---

## 7. Reproducing Benchmark Results

### Prerequisites
- Python 3.10, 3.11, or 3.12 (Windows PowerShell or Linux)
- 8 GB RAM, 10 GB disk space

### Environment Setup
```bash
python -m venv .venv
# On Windows:
.venv\Scripts\activate
# On Linux:
source .venv/bin/activate

pip install -r requirements.txt
# The full training and quantization pipeline also needs PyTorch.
pip install torch
```

### Execution Map
| Target Output | CLI Reproduction Command | Primary Generated Artifact | Expected Runtime |
| :--- | :--- | :--- | :--- |
| **Fast Verification** | `python -m paper_q1.run smoke` | Pytest console output | < 2 min |
| **Forensic Audit** | `python -m paper_q1.run audit` | [`paper_q1/results/data_audit.json`](paper_q1/results/data_audit.json) | < 30 s |
| **Frozen Splits** | `python -m paper_q1.run splits` | [`paper_q1/splits/t4_mspb_splits.json`](paper_q1/splits/t4_mspb_splits.json) | < 15 s |
| **Python reference tones** | `python -m paper_q1.run features` | `paper_q1/results/golden_vectors_parity.json` | ~3 min |
| **Model Benchmarks**| `python -m paper_q1.run train` | [`paper_q1/results/main_results.json`](paper_q1/results/main_results.json) | ~4 min |
| **Edge Quantization**| `python -m paper_q1.run quantize` | [`firmware/config/tinyml_weights.h`](firmware/config/tinyml_weights.h) | < 30 s |
| **Statistical Tests**| `python -m paper_q1.run stats` | [`paper_q1/results/statistical_tests.json`](paper_q1/results/statistical_tests.json) | < 1 min |
| **Publication Figures**| `python -m paper_q1.run figures` | [`paper_q1/figures/`](paper_q1/figures/) (PDF/PNG) | < 30 s |
| **LaTeX Numbers** | `python -m paper_q1.run numbers` | [`paper_q1/manuscript/numbers.tex`](paper_q1/manuscript/numbers.tex) | < 10 s |
| **Full Pipeline** | `python -m paper_q1.run all` | Complete end-to-end execution | ~10 min |

---

## 8. Firmware Build & Flash

The node firmware is implemented in C++ for PlatformIO targeting the Nordic nRF52840:

```bash
# Run from the repository root
pio run -e wiscore_rak4631
# Connect node via USB:
pio run -e wiscore_rak4631 -t upload
pio device monitor -b 115200
```

---

## 9. Physical Bench Protocols

Hardware bench characterizations requiring physical instruments are formalized as reproducible step-by-step procedures in [`paper_q1/human_tasks/`](paper_q1/human_tasks/):
- **Power Profiling & Bench Measurement (H-PWR)**: [`paper_q1/human_tasks/02_hardware_bench_measurements.md`](paper_q1/human_tasks/02_hardware_bench_measurements.md) (PPK2 or DSO with 1.0 $\Omega$ shunt).
- **Conducted RF Attenuation (H-RF)**: [`paper_q1/human_tasks/03_conducted_lora_attenuation_test.md`](paper_q1/human_tasks/03_conducted_lora_attenuation_test.md) (Coaxial attenuators + RF shielding).
- **Temperature 2-Point Calibration (H-CAL)**: [`paper_q1/human_tasks/04_temperature_sensor_2point_calibration.md`](paper_q1/human_tasks/04_temperature_sensor_2point_calibration.md) (Ice bath & heated reference calibration).
- **External Dataset Token Setup (H-DATA)**: [`paper_q1/human_tasks/01_kaggle_data_acquisition.md`](paper_q1/human_tasks/01_kaggle_data_acquisition.md) (Kaggle API token installation).

---

## 10. Limitations

A complete disclosure of operational boundaries is maintained in [`LIMITATIONS.md`](LIMITATIONS.md):
1. **Zero Field Deployment**: No live colonies were instrumented; all findings derive from public datasets and bench characterization.
2. **Hive Enclosure Acoustic Transfer**: Inter-hive box resonance differences remain an unmodelled variable across differing wooden hive designs.
3. **Subspecies Generalizability**: Public corpora focus on European honeybees (*A. mellifera*); tropical subspecies (*A. cerana*) require retuned band edges.
4. **RF Canopy Attenuation**: Dense foliage attenuates 865 MHz signals, limiting range to 0.62–0.96 km compared to theoretical line-of-sight.
5. **Cold Battery Derating**: Sub-zero winter temperatures increase cell internal resistance, reducing effective runtime.

---

## 11. How to Cite

Machine-readable citation metadata is provided in [`CITATION.cff`](CITATION.cff).

### IEEE Conference Paper
```bibtex
@inproceedings{dahima2026beevil_ieee,
  title={Beevil Knievel: An Edge-Native LoRa Cyber-Physical System for Non-Invasive In-Comb Honeybee Colony Health Monitoring},
  author={Dahima, Atharve and Mishra, Srajan and Sharma, Vishal},
  booktitle={IEEE Conference on Cyber-Physical Systems and Precision Agriculture (in review)},
  year={2026}
}
```

### Q1 Journal Manuscript
```bibtex
@article{dahima2026beevil_journal,
  title={Hive-Independent, Edge-Deployable Acoustic--Thermal Colony Monitoring on a LoRa Node: A Leakage-Safe Multi-Dataset Benchmark},
  author={Dahima, Atharve and Mishra, Srajan and Sharma, Vishal},
  journal={Computers and Electronics in Agriculture (in preparation)},
  year={2026}
}
```

---

## 12. Licence and attribution

- See [the repository terms](LICENSE) for the current proprietary notice.
- **Public Datasets**: Retain their original licences (CC-BY 4.0 for MSPB and Zenodo 1321278).
- AI tools assisted with code and manuscript drafting. Author review and the final disclosure remain pending.

---

## 13. Contact

For technical queries regarding this repository, please contact the authors:  
**Atharve Dahima** and **Srajan Mishra**  
School of Applied Sciences, Engineering and Technology (SASET), Rashtriya Raksha University, Gandhinagar, Gujarat, India.
