"""Reproducible C++ vs SciPy checks and thermal replay. Hardware is never implied."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import numpy as np
from scipy import signal
from scipy.io import wavfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from paper_q1.features.f0_dsp import extract_f0_features
from tests.host.build import extract, replay


def vectors():
    t = np.arange(16000)/16000
    for f in (60, 100, 140, 180, 240, 280, 340, 380, 440, 500, 600, 750, 900, 1200, 1700, 3200):
        yield f"{f}Hz", .5*np.sin(2*np.pi*f*t)
    rng = np.random.default_rng(42)
    for n in (1, 200, 2048, 2051, 3072, 9807, 16000, 64003):
        yield f"noise-{n}", rng.uniform(-.5, .5, n)
    yield "mixture", .3*np.sin(2*np.pi*210*t)+.1*np.cos(2*np.pi*604*t)
    yield "silence", np.zeros(16000)
    yield "quiet", 1e-7*rng.normal(size=len(t))
    yield "impulse", np.eye(1, 4096, 1024).ravel()


def compare(x, block=137):
    x = np.asarray(x, dtype=np.float32)
    total, rel, data = extract(x, block)
    ref = extract_f0_features(x)
    np.testing.assert_allclose(total, ref["total_energy"], rtol=2e-5, atol=1e-12)
    np.testing.assert_allclose(rel, ref["rel_energies"], rtol=0, atol=2e-5)
    delta = abs(data.astype(int)-ref["telemetry_bytes"].astype(int))
    if delta.max() > 1:
        raise AssertionError("telemetry differs by more than one code")
    return dict(max_abs_band_error=float(abs(rel-ref["rel_energies"]).max()),
                max_byte_error=int(delta.max()), changed_bytes=int(np.count_nonzero(delta)),
                bands=rel.tolist())


def read_pcm(path):
    fs, x = wavfile.read(path)
    if x.dtype.kind == "i":
        x = x.astype(float)/float(-int(np.iinfo(x.dtype).min))
    elif x.dtype == np.uint8:
        x = (x.astype(float)-128)/128
    if x.ndim > 1:
        x = x.mean(axis=1)
    if not len(x) or not np.isfinite(x).all():
        raise ValueError(f"{path}: empty or nonfinite samples")
    g = int(np.gcd(fs, 16000))
    return signal.resample_poly(x, 16000//g, fs//g)


def reference(x, rolling, threshold=6.):
    """Causal Python reference. Early samples never use future observations."""
    import pandas as pd
    x = np.asarray(x, np.float32)
    valid = np.isfinite(x) & (x >= 20) & (x <= 45)
    if rolling:
        s = pd.Series(np.where(valid,x,np.nan))
        base = s.groupby((~valid).cumsum()).transform(
            lambda v: v.rolling(24, min_periods=4).median()).to_numpy(np.float32)
    else:
        base = np.full_like(x, 34.82)
    d = base - x - np.float32(.25 if rolling else .15)
    score = np.float32(0)
    out, alarms = [], []
    for value, ok in zip(d,valid):
        flag = False
        if ok and np.isfinite(value):
            if not rolling and value < 0:
                value *= np.float32(.5)
            score = max(np.float32(0), score + value)
            flag = score > threshold if rolling else score >= np.float32(1.2)
            if rolling and flag:
                score = np.float32(0)
        elif rolling:
            score = np.float32(0)
        out.append(score)
        alarms.append(flag)
    return np.asarray(out), np.asarray(alarms)


def thermal():
    """Hourly controls and paired synthetic cooling traces, seven days per run."""
    rng = np.random.default_rng(207)
    n, onset, end = 300, 120, 168
    hours = np.arange(end)
    traces = (34.82 + .25*np.sin(2*np.pi*hours/24+rng.uniform(0,2*np.pi,(n,1)))
              + rng.normal(0,.1,(n,end)))
    result = {}
    for model, rolling in [("bench",False), ("page24",True)]:
        rows = {}
        for case, shift in [("control",0),("step_0.5C",.5),("step_1C",1.),("step_2C",2.)]:
            data = traces.copy()
            data[:,onset:] -= shift
            alerts = np.array([replay(x, rolling)[1] for x in data])
            events = alerts & ~np.pad(alerts[:,:-1], ((0,0),(1,0)))
            if not shift:
                rows[case] = dict(false_alarm_episodes=int(events.sum()),
                                  fraction_with_alarm=float(events.any(axis=1).mean()))
                continue
            eligible = ~alerts[:,onset-1]
            new = events[eligible,onset:]
            hits = new.any(axis=1)
            delays = new[hits].argmax(axis=1)
            rows[case] = dict(eligible=int(eligible.sum()), detected=int(hits.sum()),
                              median_delay_hours=float(np.median(delays)) if len(delays) else None)
        result[model] = rows
    return dict(provenance="SIMULATION", runs=n, seed=207, hours=end, first_shift_hour=onset,
                interpretation="Hourly input to both kernels. Rising edges count. Delay zero means first shifted sample. Exclude active alarms at onset. No biological labels.",
                algorithms=result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audio-dir", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT/"simulation/bench/results/host_parity.json")
    args = parser.parse_args()
    checks = {name: compare(x) for name,x in vectors()}
    audio = {}
    if args.audio_dir:
        for path in sorted(args.audio_dir.glob("*.wav")):
            samples = read_pcm(path)
            row = compare(samples)
            if not any(row["bands"]):
                raise ValueError(f"No band energy in {path.name}")
            audio[path.name] = dict(row, samples_at_16k=len(samples),
                                    pcm_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        if not audio:
            parser.error("No WAV inputs found")
    x = np.random.default_rng(9).normal(34.6, .6, 5000).astype(np.float32)
    x[2500:2503] = [-9999, np.nan, 50]
    for rolling in (True,False):
        scores, alarms = replay(x, rolling)
        a,b = reference(x, rolling)
        np.testing.assert_allclose(scores,a,rtol=0,atol=1e-6)
        np.testing.assert_array_equal(alarms,b)
    result = dict(provenance="HOST_CPP_CMSIS_DSP", hardware="NOT_TESTED",
                  synthetic=checks, audio=audio, thermal_samples_per_kernel=len(x),
                  thermal_replay=thermal())
    if args.audio_dir:
        manifest = args.audio_dir/"manifest.json"
        if manifest.is_file():
            records = json.loads(manifest.read_text())
            if {r["file"] for r in records} != set(audio):
                raise ValueError("Manifest and decoded inputs differ")
            for r in records:
                if audio[r["file"]]["pcm_sha256"] != r["pcm16"]:
                    raise ValueError("PCM digest mismatch")
            result["input_manifest"] = records
        print(len(audio), "clips, max band error", max(v["max_abs_band_error"] for v in audio.values()),
              "changed bytes", sum(v["changed_bytes"] for v in audio.values()))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2, allow_nan=False)+"\n")
    print(len(checks), "vectors, max band error", max(v["max_abs_band_error"] for v in checks.values()),
          "changed bytes", sum(v["changed_bytes"] for v in checks.values()))
    print(result["thermal_replay"])


if __name__ == "__main__":
    main()
