"""Record a bench test with a real board, check it, and say what it showed.

    python -m tools.bench_log bringup     --port COM5 --board A --by "Your name"
    python -m tools.bench_log alarm       --port COM5 --board A --by "Your name"
    python -m tools.bench_log radio       --port COM5 --receiver COM6 --board A --by "Your name" --distance 10
    python -m tools.bench_log temperature --port COM5 --board A --by "Your name"
    python -m tools.bench_log tone        --port COM5 --board A --by "Your name" --mic 1
    python -m tools.bench_log compare     all tone runs so far, side by side

docs/BENCH_DAY.md says what to do for each test. Every run gets its own folder in
paper_q1/bench_raw/ with info.json (who, when, which board and code), serial.txt (every line exactly
as it arrived, with the time), and summary.json (the checks).

This program never makes up data. Without a board it stops, and it has no simulation mode.
"""
import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import queue
import statistics as st
import subprocess
import threading
import time

from gateway.beevil_spec import unpack_payload
from gateway.lora_receiver import UartPacketFramer

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "paper_q1" / "bench_raw"


class Run:
    """One test: an open port, a folder, and the reports read so far."""

    def __init__(self, test, port, folder, info):
        self.port, self.folder, self.reports, self.lines = port, folder, queue.Queue(), []
        folder.mkdir(parents=True)
        self.info = dict(test=test, started=datetime.now(timezone.utc).isoformat(timespec="seconds"), code_version=code_version(), **info)
        self._save("info.json", self.info)
        self._raw = (folder / "serial.txt").open("a", encoding="utf-8", newline="\n")
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._read, daemon=True)
        self._thread.start()

    def _save(self, name, data):
        (self.folder / name).write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")

    def _read(self):
        while not self._stop.is_set():
            line = self.port.readline().decode("utf-8", "replace").rstrip("\r\n")
            if not line:
                continue
            now = time.time()
            self._raw.write(f"{now:.3f}\t{line}\n")
            self._raw.flush()
            self.lines.append(line)
            report = parse_report(line)
            if report:
                self.reports.put((now, report))

    def send(self, command, wait=3.0):
        self.port.write((command + "\n").encode())
        self.port.flush()
        time.sleep(wait)

    def take(self, n, timeout=20, show=None):
        """The next n reports. Stops the test if the node goes quiet."""
        got = []
        while len(got) < n:
            try:
                got.append(self.reports.get(timeout=timeout))
            except queue.Empty:
                raise SystemExit(f"The node sent nothing for {timeout} seconds. Everything received so far is in {self.folder}")
            if show:
                show(len(got), got[-1][1])
        return got

    def drop_old(self):
        while not self.reports.empty():
            self.reports.get_nowait()

    def finish(self, checks, results):
        self._stop.set()
        self._thread.join(timeout=5)
        self._raw.close()
        summary = dict(provenance="REAL_BENCH_MEASUREMENT", test=self.info["test"], passed=all(c["passed"] for c in checks), checks=checks, results=results)
        self._save("summary.json", summary)
        print()
        for c in checks:
            print(f"  {'PASS' if c['passed'] else 'FAIL'}  {c['check']}: {c['found']}")
        for k, v in results.items():
            print(f"        {k}: {v}")
        print(f"\nSaved in {self.folder}\nCommit this folder even if a check failed.")
        return summary


def code_version():
    def git(*a):
        return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    return git("rev-parse", "--short=10", "HEAD") + (" with uncommitted changes" if git("status", "--porcelain", "--", "firmware") else "")


def parse_report(line):
    """A node report with its frame decoded, or None. Text that is not a complete report is ignored."""
    try:
        r = json.loads(line)
        frame = unpack_payload(bytes.fromhex(r["frame"]))
        r["packet"], r["source"]
    except (ValueError, KeyError, TypeError):
        return None
    return {**r, "decoded": frame} if frame else None


def nest(report):
    f = report["decoded"]
    if f["brood_core_temp"] is not None:
        return f["brood_core_temp"]
    return max((t for t in f["frame_temps"] if t is not None), default=None)


def check(name, passed, found):
    return {"check": name, "passed": bool(passed), "found": found}


def board_check(reports):
    """Applies to every test: a real board of ours, and no report lost on the cable."""
    numbers = [r["packet"] for _, r in reports]
    return [check("Reports come from a board", all(r["source"] == "REAL_SILICON" for _, r in reports), reports[0][1]["source"]),
            check("No report missing", numbers == list(range(numbers[0], numbers[0] + len(numbers))), f"{len(numbers)} received, numbers {numbers[0]} to {numbers[-1]}")]


# ------------------------------------------------------------------ tests
def bringup(run, args, ask=input):
    run.send("BOOT")
    run.send("SCAN", 6)
    run.drop_old()
    n = args.reports or 60
    print(f"Recording {n} reports, about {n * 5 // 60} minutes. Leave the board alone.")
    reports = run.take(n, show=lambda i, r: print(f"\r  {i}/{n}  nest {nest(r)} C", end="", flush=True))
    last = reports[-1][1]
    temps = [nest(r) for _, r in reports]
    good = [t for t in temps if t is not None]
    rh = [r["decoded"]["humidity"] for _, r in reports if r["decoded"]["humidity"] is not None]
    sent = last["tx_ok"] - reports[0][1]["tx_ok"]
    checks = board_check(reports) + [
        check("A temperature sensor answers every time", len(good) == n, f"{len(good)} of {n} from {last.get('nest_from')}"),
        check("Temperature is believable for a room", good and all(5 < t < 45 for t in good), f"{min(good)} to {max(good)} C" if good else "none"),
        check("Humidity sensor answers", len(rh) == n, f"{len(rh)} of {n}"),
        check("Radio sends", sent >= n - 1 and last["tx_failed"] == 0, f"{sent} sent, {last['tx_failed']} failed"),
    ]
    return checks, {"battery_mv": last["vbat_mv"], "chip_temp_c": last["die_temp_c"], "temperature_noise_sd_c": round(st.pstdev(good), 3) if good else None}


def alarm(run, args, ask=input):
    demo = run.take(1)[0][1]["status"] == "DEMO_60X"
    if not demo:
        print("This is the normal build. The alarm takes about half an hour. For the quick version flash: pio run -e demo -t upload")
    ask("Hold the probe in water at 34 to 36 C for two minutes, then press Enter... ")
    run.drop_old()
    before = run.take(3)
    ask("Press Enter at the moment you move the probe to water at about 28 C... ")
    moved = time.time()
    run.drop_old()
    limit = 300 if demo else 7200
    seen = []
    while time.time() - moved < limit:
        seen += run.take(1)
        t, r = seen[-1]
        print(f"\r  {t - moved:5.0f} s  {nest(r)} C  {r['alarm']}   ", end="", flush=True)
        if r["alarm"] != "OK":
            break
    fired = seen[-1][1]["alarm"] != "OK"
    flagged = bool(seen[-1][1]["decoded"]["flags"] & 0x80)
    checks = board_check(before[:1]) + [
        check("No alarm while warm", all(r["alarm"] == "OK" for _, r in before), ", ".join(r["alarm"] for _, r in before)),
        check("Alarm raised after cooling", fired, f"{seen[-1][1]['alarm']} after {seen[-1][0] - moved:.0f} s"),
        check("The radio frame carries the alarm", flagged == fired, hex(seen[-1][1]["decoded"]["flags"])),
    ]
    return checks, {"build": "demo, clock 60 times faster" if demo else "normal", "seconds_to_alarm": round(seen[-1][0] - moved, 1) if fired else None,
                    "temperature_before_c": nest(before[-1][1]), "temperature_at_alarm_c": nest(seen[-1][1])}


def listen(port, packets, log, stop):
    """Frames from the receiver board. It writes one burst per packet, so a pause ends a burst."""
    framer, burst = UartPacketFramer(version=2, rssi=True, crc16=True), bytearray()
    while not stop.is_set():
        byte = port.read(1)
        if byte:
            burst.extend(byte)
        elif burst:
            log.write(f"{time.time():.3f}\t{burst.hex()}\n")
            log.flush()
            got = framer.frame_from_burst(bytes(burst))
            if got:
                packets.append((unpack_payload(got[0][:36])["seq"], got[1]))
            burst.clear()


def radio(run, args, ask=input):
    packets, stop = [], threading.Event()
    log = (run.folder / "receiver.txt").open("w", encoding="utf-8", newline="\n")
    thread = threading.Thread(target=listen, args=(args.receiver_port, packets, log, stop), daemon=True)
    thread.start()
    n = args.reports or 60
    print(f"Sending {n} packets, about {n * 5 // 60} minutes.")
    reports = run.take(n, show=lambda i, r: print(f"\r  {i}/{n} sent, {len(packets)} received", end="", flush=True))
    time.sleep(2)
    stop.set()
    thread.join(timeout=5)
    log.close()
    sent = {r["decoded"]["seq"] for _, r in reports}
    heard = {s: rssi for s, rssi in packets if s in sent}
    checks = board_check(reports) + [check("The node's radio sends", reports[-1][1]["tx_failed"] == 0, f"{reports[-1][1]['tx_failed']} failed"),
                                     check("The receiver hears the node", heard, f"{len(heard)} of {n} packets")]
    row = dict(distance_m=args.distance, attenuation_db=args.attenuation, packets_sent=n, packets_recv=len(heard),
               rssi_dbm=round(st.mean(heard.values()), 1) if heard else "")
    table = RAW / "radio.csv" if run.folder.parent == RAW else run.folder.parent / "radio.csv"
    new = not table.exists()
    with table.open("a", encoding="utf-8", newline="\n") as f:
        f.write(("run," + ",".join(row) + "\n" if new else "") + run.folder.name + "," + ",".join("" if v is None else str(v) for v in row.values()) + "\n")
    return checks, {**row, "delivered": f"{len(heard) / n:.0%}"}


def temperature(run, args, ask=input):
    n = args.reports or 24
    points = []
    for name, advice in (("ice", "crushed ice and water, stirred, for ten minutes"), ("warm", "water at 34 to 36 C, stirred, for ten minutes")):
        reference = float(ask(f"Put all probes and the thermometer in {advice}.\nThen type the thermometer reading in C: "))
        run.drop_old()
        reports = run.take(n, show=lambda i, r: print(f"\r  {name} {i}/{n}", end="", flush=True))
        print()
        points.append((name, reference, reports))
    series = {"tmp117": lambda f: f["brood_core_temp"], **{f"ds18b20_{i + 1}": lambda f, i=i: f["frame_temps"][i] for i in range(5)}}
    offsets = {}
    for sensor, value in series.items():
        rows = [(name, value(r["decoded"]), ref) for name, ref, reports in points for _, r in reports if value(r["decoded"]) is not None]
        if not rows:
            continue
        (run.folder / f"{sensor}.csv").write_text("condition,t_sensor,t_ref\n" + "".join(f"{c},{t},{r}\n" for c, t, r in rows), encoding="utf-8")
        offsets[sensor] = {name: round(st.mean(t - r for c, t, r in rows if c == name), 3) for name in ("ice", "warm") if any(c == name for c, _, _ in rows)}
    within = {"tmp117": 0.3, "ds18b20": 0.5}  # data-sheet limits for these ranges
    checks = board_check(points[0][2]) + [check("At least one sensor was calibrated", offsets, ", ".join(offsets) or "none")]
    checks += [check(f"{s} within its data sheet", all(abs(v) <= within[s.split("_")[0]] for v in o.values()), o) for s, o in offsets.items()]
    return checks, {"offsets_c": offsets}


def tone(run, args, ask=input):
    first = run.take(1)[0][1]
    if "sound_db" not in first:
        raise SystemExit("This build has no microphone. Flash: pio run -e bench_sound -t upload")
    ask(f"Microphone {args.mic}: fix it at the marked spot, start the {args.tone} Hz tone, then press Enter... ")
    run.drop_old()
    n = args.reports or 24
    reports = run.take(n, show=lambda i, r: print(f"\r  {i}/{n}  {r['sound_db']} dB", end="", flush=True))
    ask("\nStop the tone, keep quiet, then press Enter... ")
    run.drop_old()
    quiet = [r["sound_db"] for _, r in run.take(6)]
    level = [r["sound_db"] for _, r in reports if r["sound_db"] is not None]
    quiet = [q for q in quiet if q is not None]
    clear = bool(level and quiet) and st.mean(level) - st.mean(quiet) > 10
    checks = board_check(reports) + [check("The microphone answers", len(level) == n, f"{len(level)} of {n}"),
                                     check("The tone is well above the room", clear, f"{st.mean(level) - st.mean(quiet):.1f} dB" if level and quiet else "no reading")]
    return checks, {"mic": args.mic, "tone_hz": args.tone, "level_db": round(st.mean(level), 2) if level else None, "level_sd_db": round(st.pstdev(level), 2) if level else None,
                    "room_db": round(st.mean(quiet), 2) if quiet else None}


def compare(folder=RAW):
    """Spread between microphones at the same tone: the number a reviewer will ask for."""
    levels = {}
    for f in sorted(folder.glob("*_tone_*/summary.json")):
        r = json.loads(f.read_text(encoding="utf-8"))
        if r["passed"]:
            levels.setdefault((r["results"]["tone_hz"]), {}).setdefault(r["results"]["mic"], []).append(r["results"]["level_db"])
    for hz, mics in sorted(levels.items()):
        means = {m: st.mean(v) for m, v in mics.items()}
        print(f"{hz} Hz")
        for m, v in sorted(means.items()):
            print(f"  microphone {m}: {v:.2f} dB from {len(mics[m])} run(s)")
        if len(means) > 1:
            print(f"  {len(means)} microphones: standard deviation {st.stdev(means.values()):.2f} dB, range {max(means.values()) - min(means.values()):.2f} dB")
    if not levels:
        print(f"No passed tone runs in {folder}")
    return levels


TESTS = {"bringup": bringup, "alarm": alarm, "radio": radio, "temperature": temperature, "tone": tone}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("test", choices=[*TESTS, "compare"])
    ap.add_argument("--port", help="serial port of the node")
    ap.add_argument("--receiver", help="serial port of the receiver board (radio test)")
    ap.add_argument("--board", help="label on the board")
    ap.add_argument("--by", help="who runs the test")
    ap.add_argument("--notes", default="")
    ap.add_argument("--reports", type=int, help="number of reports, one every 5 seconds")
    ap.add_argument("--distance", type=float, help="metres between the boards (radio test)")
    ap.add_argument("--attenuation", type=float, help="dB of attenuators in the cable (radio test)")
    ap.add_argument("--mic", type=int, help="number written on the microphone (tone test)")
    ap.add_argument("--tone", type=int, default=500, help="Hz (tone test)")
    args = ap.parse_args()
    if args.test == "compare":
        compare()
        return 0
    need = ["port", "board", "by"] + (["receiver"] if args.test == "radio" else []) + (["mic"] if args.test == "tone" else [])
    missing = [f"--{n}" for n in need if not getattr(args, n)]
    if missing:
        ap.error("please add " + ", ".join(missing))
    import serial
    try:
        port = serial.Serial(args.port, 115200, timeout=1)
        args.receiver_port = serial.Serial(args.receiver, 115200, timeout=0.02) if args.test == "radio" else None
    except serial.SerialException as exc:
        raise SystemExit(f"Cannot open the board: {exc}\nNothing was recorded.")
    name = f"{datetime.now():%Y-%m-%d_%H%M%S}_{args.test}_{args.board}" + (f"_mic{args.mic}" if args.mic else "")
    info = {k: v for k, v in vars(args).items() if k not in ("test", "receiver_port") and v is not None}
    run = Run(args.test, port, RAW / name, info)
    checks, results = TESTS[args.test](run, args)
    return 0 if run.finish(checks, results)["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
