# Early sound classifier

A rule that compares sound energy in four bands, written in Python. The firmware does not use it.
The thresholds were chosen by hand.

- `bee_acoustic_classifier.py`: the rule.
- `run_stress_test_benchmark.py`: 30 synthetic tones. Passing means the bands are separated, nothing more.
- `run_level1_testing.py`: three recordings from Zenodo 1321278, downloaded by the scripts in `datasets/`.

Its absolute threshold makes it fail on quiet recordings (`paper/analysis/acoustic_robustness.py`). For
colony strength, see `paper_q1/sensor_study.py`.
