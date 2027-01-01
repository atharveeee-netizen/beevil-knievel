"""Check that pure tones land in the right band of the Python reference (features/f0_dsp.py)."""

from __future__ import annotations

import json
from pathlib import Path
import numpy as np

from paper_q1.features.f0_dsp import extract_f0_features


def test_feature_parity(results_dir: Path) -> int:
    """
    Verify tone placement in the Python reference. This is not a hardware test.
    """
    print("=== [paper_q1] Checking Python reference tones ===")
    results_dir.mkdir(parents=True, exist_ok=True)

    test_vectors = [
        {"name": "tone_140hz_ventilation", "freq": 140.0, "expected_band": 1},
        {"name": "tone_240hz_thermo",      "freq": 240.0, "expected_band": 2},
        {"name": "tone_340hz_foraging",    "freq": 340.0, "expected_band": 3},
        {"name": "tone_440hz_preswarm",    "freq": 440.0, "expected_band": 4},
        {"name": "tone_600hz_distress",    "freq": 600.0, "expected_band": 5},
        {"name": "tone_900hz_alarm",       "freq": 900.0, "expected_band": 6},
    ]

    results = []

    for vec in test_vectors:
        t = np.linspace(0, 1.0, 16000, endpoint=False, dtype=np.float32)
        signal_audio = 0.5 * np.sin(2.0 * np.pi * vec["freq"] * t)
        
        f0_out = extract_f0_features(signal_audio, fs=16000)
        dom_band = int(np.argmax(f0_out["rel_energies"]))
        dom_energy = float(f0_out["rel_energies"][dom_band])

        # Parity check: pure tone must place >= 85% energy in targeted band
        passed = (dom_band == vec["expected_band"]) and (dom_energy >= 0.85)

        results.append({
            "vector": vec["name"],
            "freq_hz": vec["freq"],
            "expected_band": vec["expected_band"],
            "detected_band": dom_band,
            "band_energy_ratio": round(dom_energy, 4),
            "passed": passed
        })
        status_str = "PASS" if passed else "FAIL"
        print(f"  [{status_str}] {vec['name']}: Band {dom_band} (Expected {vec['expected_band']}), Energy: {dom_energy:.3f}")

    parity_summary = {
        "test_type": "Python reference-pipeline unit test (host numerical reference verification)",
        "provenance": "NUMERICAL_SIMULATION",
        "description": "Validates that pure tone frequencies cleanly project into the expected biological bands with >= 85% energy concentration",
        "status": "PASS" if all(r["passed"] for r in results) else "FAIL",
        "hardware_hil_status": "PENDING_HARDWARE_BENCH",
        "all_vectors_passed": all(r["passed"] for r in results),
        "test_results": results
    }

    out_file = results_dir / "golden_vectors_parity.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(parity_summary, f, indent=2)

    print("Python tone checks:", parity_summary["status"])
    return 0 if parity_summary["all_vectors_passed"] else 1


if __name__ == "__main__":
    test_feature_parity(Path(__file__).parent / "results")
