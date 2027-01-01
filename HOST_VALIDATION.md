# Beevil Knievel | Engineering review and host validation

> **Record of the review of November and December 2026.** Later changes on 31 December 2026: the node
> firmware has radio, humidity and probe drivers and a new cooling alarm, the cloud model demo was
> removed, the sound features were corrected, and the study scripts were replaced. On 1 January 2027 the
> gateway got a login, signed radio frames, new alerts and a new dashboard, so the gateway results below
> describe the version before. Current state:
> `README.md`, `LIMITATIONS.md` and `simulation/bench/README.md`.


## Decision for the next build

Use the 36-byte v2 payload and independent reporting jitter for the first radio experiment. Preserve a wired copy of every transmitted frame. Test the actual receiver with one node before planning a network. Keep the existing temperature detector for comparison, log raw temperatures and alarms, and avoid using its output as a diagnosis.

The repository contains three different systems. The nRF52840 bench sketch reads sensors and assembles telemetry. The Python gateway ingests frames and applies rules. The offline research pipeline trains models on inspection records. A score from the third system does not measure the performance of the first two. Dashboard demo data do not establish end-to-end operation.

This review covers main at 2241d31 and the integration work in PR 2 at f199e37. Host checks used the PR-based working tree with the revised sources, a selective checkout, repository path metadata for documentation checks and locally prepared dependencies. The cloud model fixture was regenerated locally. The Python 3.12 suite passed all 108 checks with six recordings and raised a Starlette test-client deprecation warning. The separate synthetic stress and cloud demos passed 30/30 and 4/4. These counts exclude a target firmware build, frontend build, remote CI, field tests and physical measurements.

## 1. Radio capacity and persistent collisions

The pasted simulation imported a function that was local to another function in the original code. The revised simulator uses a shared airtime routine, scores complete reporting periods with traffic on either side, and treats intervals that only touch as separate. It reports the largest passing grid point rather than assuming noisy estimates are monotonic.

For each of 66 configurations the simulator evaluates three collision rules on 12 paired sets of 24-hour runs. Each node sends 288 packets at five-minute intervals with independent offsets of up to 30 seconds from its scheduled times. Each transmission picks one of the modelled channels. The 95% Student intervals use independent network means. P10 is the tenth percentile of node delivery, pooled across runs.

| 100 nodes, v2 | Channels | Formula | No capture | Capture and shadowing | P10 with both |
|---|---:|---:|---:|---:|---:|
| SF7 | 1 | 95.04% | 95.03% | 96.64% | 94.10% |
| SF7 | 3 | 98.32% | 98.32% | 98.87% | 97.92% |
| SF10 | 1 | 72.20% | 72.39% | 80.82% | 71.18% |
| SF10 | 3 | 89.71% | 89.78% | 93.02% | 88.85% |

At SF7 on one channel with 60 nodes and fixed schedules, 86 of 2,880 node-runs delivered zero packets across 48 networks even though average delivery was 97.01%. With jitter, none were silent and mean delivery was 97.05%. Tracking long gaps and completely silent hives matters more here than a small difference in mean delivery.

For 99% mean delivery the no-capture formula allows 20 nodes on one channel or 59 on three at SF7. At SF10 it allows 4 or 10 respectively. These are conditional values. The model assumes full coverage, one spreading factor, no receiver limits and a gateway able to listen to every modelled channel. Capture compares signal power to all overlapping contenders combined with a 6 dB threshold. Shadowing has a static 6 dB standard deviation per node. The model omits preamble timing, link outages and gateway downtime. A three-channel result requires simultaneous reception. The E22 path remains unverified even on one channel.

See paper/results/aloha_sim.json and the 14,400 individual node records for the v2 100-node cases in paper/results/aloha_nodes.csv. The v2 airtimes are 77.06 ms at SF7 and 493.57 ms at SF10. These exclude optional application trailers.

## 2. Gateway reliability

On main, missing microphone data could produce a high-confidence queenlessness alert. The integration branch addressed missing audio and repeated sequences. The further changes cover empty live registries, absent sensors, transaction boundaries and UART framing.

- The serial reader waits for a gap using timed single-byte reads. HTTP forwarding runs separately behind a bounded queue. Invalid bursts and overflow are counted. The test suite exercises 6,000 random bursts, 60 damaged frames in a sequence of 300, and a real pySerial pseudo-terminal with fragmented input and slow forwarding.
- Automatic detection accepts 33, 34, 36 and 37 bytes. A damaged burst can still have a valid length. Pin the version and RSSI setting once the module configuration is known. The optional big-endian CRC-16/CCITT-FALSE arrives before RSSI and needs a matching sender. It detects accidental corruption.
- Unregistered nodes receive placeholder records. No usable measurements yield an unknown state. Use an isolated bench network and review automatic enrolment before deployment. Rule confidence scores have no field calibration.
- Sequence state, hive, telemetry, link statistics and alerts share a SQLite write transaction. Three process kills before commit left no partial records and one after commit retained all records. Integrity and foreign-key checks passed. These tests do not model SD-card power loss.
- Five local runs of 1,000 sequential HTTP requests each succeeded on a shared Linux host using synthetic data and a fresh demo database per run. Median throughput was 32.65 frames/s, range 16.05–38.92. Median per-run p99 latency was 195.06 ms. Measure again on the Raspberry Pi with real storage and concurrent readers.

The separate host authentication prototype adds an eight-byte counter and a 12-byte HMAC-SHA256 tag. At 56 bytes the predicted SF7 airtime is 107.78 ms. The incremental transmit energy at 3.3 V is 9.327 mJ at 92 mA or 4.562 mJ at 45 mA, excluding computation and storage. The active UART and HTTP routes do not enforce this prototype. Device keys, durable counters, reset handling and integration still need design and hardware tests.

## 3. DSP and thermal detection

The host builds real CMSIS-DSP C sources and portable C++ kernels. Compared with the SciPy pipeline, all 224 telemetry bytes across 28 synthetic signals matched. The largest absolute band difference was 1.20e-7 or less. The pipeline uses a 31-tap FIR, 16 kHz to 4 kHz decimation and a 512-point real FFT. Preserve the reference edge-bin convention when comparing implementations. The test cannot establish microphone response, on-board timing or memory use.

### External recordings

On the six decoded clips, all 48 additional telemetry bytes matched. FFmpeg converted the supplied recordings to PCM16. The host averaged channels and resampled to 16 kHz before feeding the same samples to Python and C++. This tests the kernels downstream of decoding and resampling. The dominant band describes the whole file and can include background sounds. These clips have no validated hive-state labels.

| Recording | Seconds | Input Hz | Strongest band, Hz | Band share | Max absolute band difference |
|---|---:|---:|---:|---:|---:|
| bee_buzzin.wav | 2.73 | 48000 | 100–180 | 56.9% | 5.96e-08 |
| cognito-perceptu__buzzing-bee.wav | 5.62 | 48000 | 100–180 | 44.8% | 5.96e-08 |
| robak__bumblebee.wav | 8.32 | 96000 | 280–380 | 60.8% | 1.79e-07 |
| bumblebee.wav | 46.81 | 48000 | 100–180 | 42.5% | 2.68e-07 |
| breviceps__bumblebee.wav | 4.16 | 44100 | 280–380 | 50.5% | 2.98e-08 |
| kvgarlic__bee.wav | 11.44 | 96000 | 100–180 | 46.5% | 5.96e-08 |

The largest absolute difference across these six inputs was 2.69e-7 or less. The legacy four-band reader and the eight-band telemetry kernel use different band definitions. Their outputs are not interchangeable. See paper/results/external_audio.json for the per-clip results and fingerprints.

### Thermal detection

Both detector implementations matched independent Python scores within 1e-6 and matched all alarm flags for 5,000 inputs each, including missing and out-of-range values. For the replay, 300 paired seven-day hourly traces contain a 34.82 °C baseline, 0.25 °C daily amplitude and 0.1 °C Gaussian noise. A sustained drop starts at hour 120. Delays count from the first changed sample among detected traces. A control is counted once if it raises any alarm.

| C++ kernel | Controls with alarms | 0.5 °C drop | 1 °C drop | 2 °C drop |
|---|---:|---:|---:|---:|
| Fixed baseline, active bench rule | 26/300 | 300/300, 2 h | 300/300, 1 h | 300/300, 0 h |
| Rolling 24-sample candidate | 0/300 | 0/300 | 257/300, 8 h | 300/300, 3 h |

The rolling baseline can adapt away small changes. A sample is an hour only in this replay. The older paper_q1/cusum_eval.py analysis uses row subsampling and assumed sample duration. Its alarm timing should be recomputed per hive using timestamps, gaps and labelled events before making lead-time claims. No threshold was retuned on synthetic traces.

## 4. What changes after verifying the inspection labels?

I verified the SHA-256 of D1_ant.xlsx against the project manifest. The workbook is from [Zhu et al., MSPB](https://doi.org/10.5281/zenodo.11398835). I matched each row to its round, date, tag, hive and yard. The D1 lookup table and evaluation sheets give the same yards for all 53 hives and agree with the historical grouping. The cache records multiple hubs for 24 of those tags. The yard recorded at inspection is the appropriate source for this experiment.

**The label problem matters.** The historical parser fills nonnumeric frame counts with zero before summing. Thirteen rows have no numeric count in any chamber. They include periods used as placeholders and inspections with notes about queen events. The sensitivity analysis excludes those rows, preserves genuine numeric zero values and retains all 53 hives. Three other records have a mismatch between the stated number of boxes and count of numeric entries. Each has at least 20 frames recorded, so the binary threshold is already met. They remain flagged for review.

The primary readout below pools predictions before scoring. Each held-out-hive prediction averages three fold assignments. Site tests use both directions and the yard from the original annotation workbook. The last two rows compare identical test observations. Each model uses 120 trees, maximum depth six, balanced class weights and a probability cutoff above 0.5.

| Evaluation | Inspections | Audio BA | Climate BA | Fusion BA | 95% interval for fusion minus climate, points |
|---|---:|---:|---:|---:|---:|
| Unseen hives | 293 | 75.39% | 85.81% | 85.82% | −2.39 to +2.39 |
| Other yard, all rounds | 293 | 72.85% | 84.28% | 84.01% | −2.97 to +2.35 |
| Other yard, test rounds 3–6, train all rounds | 189 | 65.90% | 71.56% | 72.65% | −2.54 to +5.66 |
| Other yard, test rounds 3–6, train earlier rounds only | 189 | 70.93% | 75.63% | 71.67% | −15.24 to +6.08 |

The last test uses only inspections at the other yard that precede each test round. Of 189 test rows, only 25 were below the strong-colony threshold. Its uncertainty is large. The 5,000 paired hive bootstrap resamples condition on fixed predictions from two yards, with no refitting. They do not measure between-season or between-region uncertainty. The results are exploratory. Missingness may be associated with biological events, so the complete-case estimate is not necessarily unbiased.

### Historical comparison on the original rows

The following numbers reproduce the old table for comparison. These means weight each fold equally, unlike the pooled estimates above. With the same mean-of-fold calculation after removing missing counts, climate scores 86.53% and fusion 86.78%. The complete report includes both calculations.

The reanalysis used 306 inspection windows from 53 hives. All 15 train/test partitions passed hive and tag separation checks. Forests used the same 120 trees and depth limit of six. The JSON includes split hashes and individual balanced accuracies.

| Inputs | Mean balanced accuracy | Mean AUROC |
|---|---:|---:|
| Temperature and humidity | 82.17% | 0.8840 |
| Temperature | 82.06% | 0.8669 |
| Climate and acoustics | 81.96% | 0.8964 |
| Acoustics | 70.90% | 0.7946 |
| Inspection round alone | 76.02% | 0.7867 |

Fusion has the highest mean AUROC, but these folds show no gain in balanced accuracy over climate alone. Repeated folds share observations. Small differences should not be treated as independent evidence of superiority. The strong-label fraction rises from 3.8% in round one to 85.4% in round six. Test future dates and unseen locations before claiming generalization.

The offline spectrum builder maps a restricted 122–580 Hz range into only five of eight bands. Three floored bands become identical after centering. The acoustic condition in the legacy heuristic is always true on this table because the lowest band-2 value is 28.62 against a threshold of −2. Treat that rule as a temperature control. Reconcile feature definitions with actual microphone captures before transferring a model to the board.

## 5. Reproduction

Use a fresh Linux environment with Git, GCC, G++, Python and the project dependencies. Run these commands at the repository root after applying one patch and staging new paths for the documentation checker.

```bash
python -m pip install -r requirements.txt pillow
bash scripts/fetch_cmsis_dsp.sh
BEE_REQUIRE_CMSIS=1 python -m pytest -q tests -rs
python scripts/host_parity_report.py
python paper/analysis/aloha_sim.py
python scripts/auth_budget.py
python scripts/ablation_check.py
# With the checksum-verified D1_ant.xlsx in data/raw/mspb/
python scripts/audit_mspb.py
python scripts/check_doc_refs.py
```

The host run used pinned CMSIS sources prepared locally. The fetch script and remote workflow still need execution in CI. The synthetic and dataset reports are separate. Keep the original recordings unchanged. The helper also accepts the download suffix “ (1)” and uses FFmpeg to make PCM copies in a new directory.

```bash
python scripts/prepare_bee_audio.py /path/to/originals /path/to/new-pcm
BEE_AUDIO_DIR=/path/to/new-pcm python -m pytest -q tests/test_external_audio_benchmarks.py -rs
python scripts/host_parity_report.py --audio-dir /path/to/new-pcm --out paper/results/external_audio.json
```

The six supplied WAVs are external fixtures. Raw audio is excluded from the contribution. The original MS ADPCM file exercises a legacy zero fallback, so the suite was repeated on decoded copies with a positive-energy assertion. Without external clips the six fixture tests skip.

## 6. Journal recommendation

Focus the methods paper on how the unit of analysis, annotation quality and realistic holdouts change the apparent value of acoustics. Keep the engineering prototype in the separate IEEE draft. Do not count unlabelled recordings as additional labelled hives. Neither an integrated HMAC transport nor new board measurements are needed to reproduce this narrower analysis.

Before submission, rerun the full row-level and inspection-level ladder, label thresholds, plots and statistical comparisons using an explicit missing-label policy. Preserve the historical files for comparison. Verify every headline number and revise the cover letter and highlights, which currently refer to older results. Treat the new sensitivity comparisons as exploratory. The existing preregistration file describes a broader project and does not by itself establish the timing of the separate ladder hypotheses. A nonsignificant difference cannot establish equivalence. If claiming equivalence, define a defensible margin before a new evaluation. Seek replication on a different season or independently labelled dataset and retain the two-yard limitation.

## 7. First hardware session, when needed

1. Build the target with `pio run -e wiscore_rak4631`. Record the board, firmware revision and populated sensors. This target build remains unverified. Read USB serial at 115200 baud. After sampling, send FRAMEHEX and decode the log with `python scripts/check_framehex.py < capture.txt`. Compare the sequence, temperature and missing fields with the serial readings.
2. Establish that the raw SX1262 and E22 can exchange known bytes. Capture both ends with timestamps and verify RSSI configuration. Use the actual inter-byte and inter-packet gap distributions to set the receiver timeout. A starting example for plain v2 is `python -m gateway.lora_receiver --port /dev/ttyAMA0 --baud 9600 --version 2 --rssi off --gap-ms 20`. Add --crc16 only when the radio sender appends that trailer.
3. Integrate and profile microphone capture, FFT, radio TX and sleep on the board. Measure full-cycle current and sensor calibration before revising energy or accuracy claims. Save raw thermal data per hive with timestamps and expert-reviewed event labels.
4. Before submission confirm venue length, affiliations, rights, photographs, attribution and the AI-use disclosure. The README previously advertised MIT while LICENSE contains a proprietary notice and a different institution. The patch removes the conflicting badge and leaves the licence unchanged. The IEEE document is a draft. The separate journal package has not been comprehensively revised.
