"""
Send simulated frames from many hives to a running gateway and time the replies.

    python -m gateway.demo                       # or any gateway in demo mode
    python tests/simulate_100_hives.py 100

Every value is invented. Three hives carry an event: 12 has high CO2, 45 has a cold nest, 88 is tilted.
paper/analysis/gateway_bench.py uses the same frames.
"""
import json
import math
import random
import sys
import time
import urllib.request
from collections import Counter

GATEWAY_API = "http://127.0.0.1:8000/api/v1/telemetry"


def generate_hive_packet(hive_id: int, sim_hour: float) -> dict:
    hour = sim_hour % 24
    sun = math.sin(math.pi * (hour - 6) / 12) if 6 <= hour <= 18 else 0.0
    nest = 34.8 + random.uniform(-0.3, 0.4)
    frames = [nest - random.uniform(0.5, 2.2) for _ in range(5)]
    co2 = 1200 + (1 - sun) * 600 + random.uniform(-50, 50)
    tilt = 0.5 + random.uniform(0, 0.5)
    if hive_id == 12:
        co2 = 3800.0
    elif hive_id == 45:
        nest, frames = 29.2, [27.0, 26.5, 28.0, 26.8, 27.5]
    elif hive_id == 88:
        tilt = 26.4
    bands = [0.12, 0.58, 0.72, 0.22, 0.15, 0.08, 0.04, 0.02]
    return {
        "hive_id": hive_id,
        "brood_core_temp": round(nest, 2),
        "frame_temps": [round(t, 2) for t in frames],
        "humidity": round(55 + (1 - sun) * 15 + random.uniform(-2, 2), 1),
        "voc_gas_res": round(120 + random.uniform(-10, 15), 1),
        "co2_ppm": round(co2, 1),
        "weight_kg": round(32.5 + (hive_id % 15) * 1.2 + sun * 0.8, 2),
        "lux": round(max(0.0, sun * 65000 + random.uniform(-500, 500)), 1),
        "tilt_deg": round(tilt, 1),
        "fft_bands": [round(min(0.99, max(0.01, b + random.uniform(-0.03, 0.03))), 4) for b in bands],
    }


def main(hives: int = 100) -> None:
    latency, alerts = [], Counter()
    start = time.perf_counter()
    for h in range(1, hives + 1):
        body = json.dumps(generate_hive_packet(h, time.time() / 3600)).encode()
        t0 = time.perf_counter()
        req = urllib.request.Request(GATEWAY_API, body, {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            reply = json.loads(resp.read())
        latency.append((time.perf_counter() - t0) * 1000)
        for a in reply["alerts"]:
            alerts[a] += 1
            print(f"Hive {h}: {a}")
    total = time.perf_counter() - start
    print(f"{hives} frames in {total:.1f} s, mean reply {sum(latency) / len(latency):.1f} ms, alerts: {dict(alerts) or 'none'}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 100)
