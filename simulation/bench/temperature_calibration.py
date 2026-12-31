"""
SIMULATION. What a two-point bath calibration would buy, for data-sheet sensor errors.

Virtual sensors get an offset and slope within the data-sheet limits, plus noise and rounding.
They are calibrated at 0 and 35 C against a reference good to 0.05 C, as in
paper_q1/human_tasks/04_temperature_sensor_2point_calibration.md, then checked from 30 to 38 C.

Run:  python -m simulation.bench.temperature_calibration
"""
import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).parent
SENSORS = {"TMP117": dict(limit=0.1, step=0.0078125, noise=0.008), "DS18B20": dict(limit=0.5, step=0.0625, noise=0.03)}


def main(n=20000, readings=100, reference=0.05):
    rng = np.random.default_rng(117)
    out = {"provenance": "SIMULATION from data-sheet limits (treated as uniform)", "hardware": "NOT_TESTED",
           "reference_limit_c": reference, "readings_per_bath": readings, "sensors": {}}
    for name, s in SENSORS.items():
        e0, e35 = rng.uniform(-s["limit"], s["limit"], (2, n))
        truth = rng.uniform(30, 38, n)

        def read(t, k):
            err = e0 + (e35 - e0) * t / 35
            raw = t[:, None] + err[:, None] + rng.normal(0, s["noise"], (n, k))
            return (np.round(raw / s["step"]) * s["step"]).mean(1)
        single = read(truth, 1)
        cold, warm = read(np.zeros(n), readings), read(np.full(n, 35.0), readings)
        r0, r35 = rng.uniform(-reference, reference, n), 35 + rng.uniform(-reference, reference, n)
        fixed = r0 + (single - cold) * (r35 - r0) / (warm - cold)
        out["sensors"][name] = {"error_95_percent_c_before": round(float(np.percentile(abs(single - truth), 95)), 3),
                                "error_95_percent_c_after": round(float(np.percentile(abs(fixed - truth), 95)), 3)}
    out["effect_on_the_alarm"] = "None from a fixed offset: the alarm compares the nest with its own moving average."
    (HERE / "results/temperature_calibration.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(out["sensors"], indent=1))


if __name__ == "__main__":
    main()
