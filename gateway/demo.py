"""The dashboard with simulated hives, to try it without any hardware.

    python -m gateway.demo        then open http://127.0.0.1:8000

Every page says that the data is simulated. Nothing is kept: the database is deleted at the end.
"""
import math
import os
import random
import tempfile
import threading
import time


def simulated_reading(hive: int, t: float, now: float) -> dict:
    """One reading of a made-up hive. Hive 3 starts to cool six hours ago, hive 5 has no TMP117."""
    rng = random.Random(hive * 1_000_003 + int(t))
    day = math.sin(2 * math.pi * (t / 86400 - 0.3))
    nest = 34.8 - 0.1 * (hive % 4) + 0.25 * day + rng.gauss(0, 0.05)
    cooling_h = max(0.0, (t - (now - 6 * 3600)) / 3600) if hive == 3 else 0.0
    nest -= 1.1 * cooling_h
    probes = [round(nest - d + rng.gauss(0, 0.1), 2) for d in (0.3, 0.9, 1.6, 2.4, 3.1)]
    return dict(hive_id=hive, brood_core_temp=None if hive == 5 else round(nest, 2), frame_temps=probes,
                humidity=round(58 - 6 * day + rng.gauss(0, 0.8), 1), voc_gas_res=None, co2_ppm=None, weight_kg=None, lux=None,
                tilt_deg=None, flags=0x80 if cooling_h > 1.8 else 0, fft_bands=[0] * 8, rssi_dbm=-78 - 4 * hive)


def main():
    folder = tempfile.TemporaryDirectory(prefix="beevil_demo_", ignore_cleanup_errors=True)
    os.environ.update(BEEVIL_DEMO_MODE="true", BEEVIL_DB_PATH=os.path.join(folder.name, "demo.db"), BEEVIL_VIEW_PASSWORD="", BEEVIL_TELEGRAM_TOKEN="")
    import uvicorn
    from gateway import server

    server.init_database()
    start = time.time()
    hives = range(1, 7)

    def add(t):
        for h in hives:
            # hive 6 stopped sending two hours ago
            if h != 6 or t < start - 2 * 3600:
                server.store_reading(server.TelemetryPayload(**simulated_reading(h, t, start)), int(t))

    print("Making one day of simulated readings...")
    for k in range(144, 0, -1):
        add(start - 600 * k)

    def keep_going():
        while True:
            add(time.time())
            time.sleep(10)
    threading.Thread(target=keep_going, daemon=True).start()
    print(f"Open http://127.0.0.1:{server.BEEVIL_API_PORT}   (Ctrl+C to stop)")
    uvicorn.run(server.app, host=server.BEEVIL_API_HOST, port=server.BEEVIL_API_PORT, log_level="warning")
    folder.cleanup()


if __name__ == "__main__":
    main()
