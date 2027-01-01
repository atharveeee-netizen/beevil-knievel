"""The bench logger, driven by a stand-in for the serial port. Everything is written to a temporary folder."""
import json
import threading
import time
from types import SimpleNamespace

import pytest

from gateway.beevil_spec import PAYLOAD_V2_FORMAT
from tools import bench_log
import struct


class FakePort:
    """Sends one report per call to readline, as the node would, without the waiting."""

    def __init__(self, reports):
        self.lines, self.commands = iter(reports), []

    def readline(self):
        time.sleep(0.002)
        return next(self.lines, b"")

    def write(self, data):
        self.commands.append(data)

    def flush(self):
        pass


def line(n, nest=34.5, rh=55.0, alarm="OK", status="BENCH_PROTOTYPE", flags=0, failed=0, **extra):
    t, h = -9999 if nest is None else round(nest * 100), 0xFFFF if rh is None else round(rh * 100)
    frame = struct.pack(PAYLOAD_V2_FORMAT, 1, n, -9999, t, *[-9999] * 4, h, *[0xFFFF] * 4, 255, flags, *[0] * 8)
    return (json.dumps({"packet": n, "source": "REAL_SILICON", "die_temp_c": 27.0, "vbat_mv": 4010, "tx_ok": n, "tx_failed": failed, "nest_from": "DS18B20",
                        "alarm": alarm, "status": status, "frame": frame.hex(), **extra}) + "\r\n").encode()


@pytest.fixture
def start(tmp_path, monkeypatch):
    monkeypatch.setattr(bench_log.Run, "send", lambda self, command, wait=0: self.port.write(command.encode()))

    def go(test, lines, answers=(), **args):
        answers = iter(answers)
        run = bench_log.Run(test, FakePort(lines), tmp_path / f"2027-01-01_{test}_A{args.get('mic') or ''}", {"board": "A", "by": "test"})
        a = SimpleNamespace(**{**dict(reports=5, distance=None, attenuation=None, mic=None, tone=500), **args})
        checks, results = bench_log.TESTS[test](run, a, ask=lambda text: next(answers, ""))
        return run.finish(checks, results), run.folder
    return go


def failed(summary):
    return [c["check"] for c in summary["checks"] if not c["passed"]]


def test_bringup_passes_and_keeps_every_line(start):
    sent = [b"BOOT OK\r\n", b"half a li\xff\r\n"] + [line(n, nest=24.0 + n % 2 / 10) for n in range(1, 400)]
    summary, folder = start("bringup", sent)
    assert summary["passed"] and failed(summary) == []
    raw = (folder / "serial.txt").read_text(encoding="utf-8").splitlines()
    assert raw[0].split("\t")[1] == "BOOT OK" and len(raw) > 6
    info = json.loads((folder / "info.json").read_text())
    assert info["board"] == "A" and info["code_version"]


@pytest.mark.parametrize("fault,check", [(dict(nest=None), "A temperature sensor answers every time"), (dict(rh=None), "Humidity sensor answers"),
                                         (dict(failed=3), "Radio sends"), (dict(nest=85.0), "Temperature is believable for a room")])
def test_bringup_names_the_part_that_failed(start, fault, check):
    summary, _ = start("bringup", [line(n, **{"nest": 24.0, **fault}) for n in range(1, 400)])
    assert not summary["passed"] and check in failed(summary)


def test_missing_reports_are_noticed(start):
    summary, _ = start("bringup", [line(2 * n, nest=24.0) for n in range(1, 400)])
    assert "No report missing" in failed(summary)


def test_simulated_source_never_passes(start):
    lines = [line(n, nest=24.0).replace(b"REAL_SILICON", b"SIMULATED") for n in range(1, 400)]
    assert "Reports come from a board" in failed(start("bringup", lines)[0])


def test_alarm_time_is_measured(start, monkeypatch):
    lines = [line(n, status="DEMO_60X", flags=1) for n in range(1, 60)] + [line(n, nest=28.0, alarm="COOLING", status="DEMO_60X", flags=0x81) for n in range(60, 400)]
    summary, _ = start("alarm", lines)
    assert summary["passed"] and summary["results"]["build"].startswith("demo")
    assert summary["results"]["temperature_at_alarm_c"] == 28.0


def test_temperature_offsets(start):
    lines = [line(n, nest=0.2 if n < 60 else 35.3) for n in range(1, 900)]
    answers = iter(["0.0", "35.0"])

    def ask(text):
        value = next(answers)
        if value == "35.0":
            time.sleep(0.4)  # the probe has moved by the time the second value is typed
        return value
    run_args = SimpleNamespace(reports=5)
    import tempfile, pathlib
    run = bench_log.Run("temperature", FakePort(lines), pathlib.Path(tempfile.mkdtemp()) / "t", {})
    summary = run.finish(*bench_log.temperature(run, run_args, ask))
    assert summary["results"]["offsets_c"] == {"ds18b20_1": {"ice": 0.2, "warm": 0.3}}
    assert (run.folder / "ds18b20_1.csv").read_text().startswith("condition,t_sensor,t_ref\nice,0.2,0.0\n")


def test_tone_runs_are_compared(start, tmp_path, capsys):
    for mic, level in ((1, -30.0), (2, -27.0)):
        lines = [line(n, sound_db=level) for n in range(1, 2000)]
        port_lines = iter(lines)
        quiet = iter([line(n, sound_db=-60.0) for n in range(2000, 4000)])
        state = {"quiet": False}

        class Port(FakePort):
            def readline(self):
                time.sleep(0.002)
                return next(quiet if state["quiet"] else port_lines, b"")
        run = bench_log.Run("tone", Port([]), tmp_path / f"2027-01-01_tone_A_mic{mic}", {})
        def ask(text):
            if "Stop" in text:
                state["quiet"] = True
                time.sleep(0.05)
        summary = run.finish(*bench_log.tone(run, SimpleNamespace(reports=5, mic=mic, tone=500), ask))
        assert summary["passed"], summary
    assert bench_log.compare(tmp_path) == {500: {1: [-30.0], 2: [-27.0]}}
    assert "standard deviation 2.12 dB, range 3.00 dB" in capsys.readouterr().out


def test_radio_counts_received_packets(start, tmp_path):
    from binascii import crc_hqx
    heard = []
    for n in (1, 2, 4, 5):
        frame = bytes.fromhex(json.loads(line(n))["frame"])
        heard.append(frame + crc_hqx(frame, 0xFFFF).to_bytes(2, "big") + bytes([256 - 80]))

    class Receiver:
        def __init__(self):
            self.bursts, self.pos, self.i = heard, 0, 0

        def read(self, n):
            if self.i >= len(self.bursts):
                time.sleep(0.005)
                return b""
            if self.pos == len(self.bursts[self.i]):
                self.i, self.pos = self.i + 1, 0
                return b""  # the pause between packets
            self.pos += 1
            return self.bursts[self.i][self.pos - 1:self.pos]
    summary, folder = start("radio", [line(n) for n in range(1, 400)], receiver_port=Receiver(), distance=2.0)
    assert summary["results"]["packets_recv"] == 4 and summary["results"]["rssi_dbm"] == -80
    assert (tmp_path / "radio.csv").read_text().splitlines()[1].endswith("2.0,,5,4,-80")


def test_no_board_means_no_data(monkeypatch, tmp_path):
    monkeypatch.setattr(bench_log, "RAW", tmp_path / "raw")
    monkeypatch.setattr("sys.argv", ["bench_log", "bringup", "--port", "COM_NOT_THERE", "--board", "A", "--by", "x"])
    with pytest.raises(SystemExit, match="Nothing was recorded"):
        bench_log.main()
    assert not (tmp_path / "raw").exists()
