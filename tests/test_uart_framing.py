"""Simulated UART bursts and an actual POSIX pySerial read loop. No E22 involved."""
import os
import random
import struct
import threading
import time

import pytest

from gateway import lora_receiver as rx
from gateway.beevil_spec import PAYLOAD_V1_FORMAT, PAYLOAD_V2_FORMAT


def v2(hive=1, seq=1, brood=3480):
    return struct.pack(PAYLOAD_V2_FORMAT, hive, seq, brood, *([-9999]*5), *([65535]*5), 255, 0, *([7]*8))


def v1(hive=1):
    return struct.pack(PAYLOAD_V1_FORMAT, hive, 3480, *([-9999]*5), *([65535]*5), 255, *([7]*8))


@pytest.mark.parametrize("frame", [v1(), v2()])
@pytest.mark.parametrize("tail,rssi", [(b"", None), (bytes([200]), -56), (bytes([180]), -76)])
def test_formats(frame, tail, rssi):
    assert sorted(rx.UART_BURST_FORMATS) == [33, 34, 36, 37, 56, 57]
    f = rx.UartPacketFramer()
    assert f.frame_from_burst(frame+tail) == (frame, rssi)
    assert f.stats.bursts_ok == 1 and not f.stats.bursts_rejected
    if frame == v1():
        assert rx.unpack_lora_payload(frame)["flags"] == 0


@pytest.mark.parametrize("length", [0,1,20,32,35,38,40,72,255])
def test_bad_bursts_counted(length):
    f = rx.UartPacketFramer()
    assert f.frame_from_burst(bytes(length)) is None
    assert (f.stats.bursts_rejected, f.stats.bytes_rejected) == (1, length)


def test_fixed_mode_rejects_ambiguous_lengths():
    f = rx.UartPacketFramer(version=2, rssi=True)
    assert f.frame_from_burst(v2()) is None
    assert f.frame_from_burst(v1()+b'X') is None
    assert f.frame_from_burst(v2()+b'X') == (v2(), -168)


def test_random_bursts():
    rng = random.Random(20261116)
    f = rx.UartPacketFramer()
    for _ in range(6000):
        b = rng.choice([v1(), v2(seq=rng.randrange(65536)), rng.randbytes(rng.randrange(257)),
                        v2()+rng.randbytes(1), v1()+rng.randbytes(1)])
        result = f.frame_from_burst(b)
        assert bool(result) == (len(b) in (33,34,36,37,56,57))
        if result and len(result[0]) != 56:
            assert rx.unpack_lora_payload(result[0]) is not None
    assert f.stats.bursts_ok + f.stats.bursts_rejected == 6000


def test_corrupt_bursts_cannot_shift_neighbours():
    rng = random.Random(5)
    frames = [v2(i+1, i) for i in range(300)]
    bad = set(rng.sample(range(300), 60))
    bursts = [rng.choice([b[:20]+b[21:], b+b'xx', b[:rng.randrange(30)]]) if i in bad else b
              for i,b in enumerate(frames)]
    f = rx.UartPacketFramer()
    assert [r[0] for b in bursts if (r := f.frame_from_burst(b))] == [
        b for i,b in enumerate(frames) if i not in bad]
    assert f.stats.bursts_rejected == 60


def test_fixed_slicing_was_not_self_synchronizing():
    frames = [v2(i+1, i) for i in range(10)]
    raw = b"".join(frames)
    stream = raw[:128] + raw[129:]
    assert all(rx.unpack_lora_payload(stream[k:k+36]) != rx.unpack_lora_payload(raw[k:k+36])
               for k in range(108, 324, 36))


@pytest.mark.skipif(os.name != "posix", reason="POSIX PTY required")
def test_pty_and_slow_forwarding(monkeypatch):
    pytest.importorskip("serial")
    master, slave = os.openpty()
    forwarded, stats = [], []
    stop, ready = threading.Event(), threading.Event()

    def post(data):
        time.sleep(.21)
        forwarded.append(data)
        return True

    monkeypatch.setattr(rx, "forward_to_gateway_api", post)
    thread = threading.Thread(target=lambda: stats.append(rx.run_lora_listener(
        os.ttyname(slave), gap_s=.02, stop_event=stop, ready_event=ready)), daemon=True)
    thread.start()
    try:
        assert ready.wait(3)
        os.write(master, v2()[:18])
        time.sleep(.003)
        os.write(master, v2()[18:])
        for b in [v2(2,2)[:-1], v2(3,3)+bytes([200]), bytes(350), v1(4)]:
            time.sleep(.12)
            os.write(master, b)
        time.sleep(.15)
    finally:
        stop.set()
        thread.join(4)
        os.close(master)
        os.close(slave)
    assert not thread.is_alive()
    assert [(d["hive_id"],d["seq"]) for d in forwarded] == [(1,1),(3,3),(4,None)]
    assert forwarded[1]["rssi_dbm"] == -56
    assert (stats[0].bursts_ok, stats[0].bursts_rejected, stats[0].bytes_rejected) == (3,2,385)


def test_opt_in_crc_is_strict_and_precedes_rssi():
    from binascii import crc_hqx
    assert crc_hqx(b"123456789", 0xffff) == 0x29b1
    raw = v2()
    packet = raw + crc_hqx(raw, 0xffff).to_bytes(2, "big") + bytes([200])
    f = rx.UartPacketFramer(version=2, rssi=True, crc16=True)
    assert f.frame_from_burst(packet) == (raw,-56)
    assert f.frame_from_burst(raw) is None
    for i in range(len(packet)-1):
        changed = bytearray(packet)
        changed[i] ^= 1
        assert f.frame_from_burst(changed) is None
    assert f.stats.bursts_rejected == 39
