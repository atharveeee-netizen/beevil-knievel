"""Node and receiver code compiled for the PC: sensor conversions, timing, and the path from a
transmitted frame through the receiver's serial format into the gateway's decoder."""
import ctypes as ct
import hashlib
import os

import numpy as np
import pytest

from gateway.frame_auth import SIZE, check_tag, sign
from gateway.lora_receiver import UartPacketFramer
from paper_q1.quantize_engine import make_edge_mlp  # noqa: F401  (import check: exported model source)
from tests.host.build import build, compiler
from tests.test_gateway_integrity import v2_frame

pytestmark = pytest.mark.skipif(compiler() is None and not os.getenv("BEE_REQUIRE_CMSIS"),
                                reason="a gcc/g++ matching this Python is required")


def fields(t=20.0, rh=50.0, probe=20.0):
    out = (ct.c_int * 3)()
    build().fields(ct.c_float(t), ct.c_float(rh), ct.c_float(probe), out)
    return list(out)


def test_shtc3_conversion_and_checksum():
    raw = bytes([0x65, 0x44, 0x00, 0x7F, 0xFF, 0x00])
    lib, out = build(), (ct.c_float * 2)()

    def crc(a, b):
        c = 0xFF
        for x in (a, b):
            c ^= x
            for _ in range(8):
                c = ((c << 1) ^ 0x31) & 0xFF if c & 0x80 else (c << 1) & 0xFF
        return c
    assert crc(0xBE, 0xEF) == 0x92  # check value in Sensirion's data sheets
    good = bytes([raw[0], raw[1], crc(raw[0], raw[1]), raw[3], raw[4], crc(raw[3], raw[4])])
    assert lib.shtc3(good, out) == 1
    assert out[0] == pytest.approx(-45 + 175 * 0x6544 / 65536, abs=1e-3)
    assert out[1] == pytest.approx(100 * 0x7FFF / 65536, abs=1e-3)
    assert lib.shtc3(raw, out) == 0


def test_faulty_readings_are_sent_as_missing():
    assert fields(34.82, 61.5, 33.1) == [3482, 6150, 3310]
    assert fields(-127.0, 101.0, 85.0) == [-9999, 0xFFFF, -9999]
    assert fields(float("nan"), float("nan"), -127.0) == [-9999, 0xFFFF, -9999]


def test_report_times_stay_within_ten_percent():
    lib = build()
    lib.jitter.restype = ct.c_uint
    t = [lib.jitter(300000, int(r)) for r in np.random.default_rng(1).integers(0, 2**32, 5000, dtype=np.uint64)]
    assert 270000 <= min(t) < 271000 and 329000 < max(t) <= 330000


@pytest.mark.parametrize("rssi", [-31.4, -97.0, -124.6])
def test_receiver_output_is_accepted_by_the_gateway(rssi):
    frame = v2_frame(hive=12, seq=345, brood=3471)
    out = (ct.c_uint8 * 64)()
    n = build().bridge(frame, len(frame), ct.c_float(rssi), out)
    decoded = UartPacketFramer(version=2, rssi=True, crc16=True).frame_from_burst(bytes(out[:n]))
    assert decoded == (frame, round(rssi))
    damaged = bytes([out[0] ^ 1]) + bytes(out[1:n])
    assert UartPacketFramer(version=2, rssi=True, crc16=True).frame_from_burst(damaged) is None
    assert build().bridge(frame, 20, ct.c_float(rssi), out) == 0


def test_alarm_uses_the_warmest_probe_without_a_tmp117():
    warmest = lambda *t: build().warmest((ct.c_int16 * 5)(*t))
    assert warmest(3310, 3455, -9999, 2900, -9999) == pytest.approx(34.55)
    assert warmest(-9999, -9999, -9999, -9999, 1200) == pytest.approx(12.0)
    assert np.isnan(warmest(*[-9999] * 5))


@pytest.mark.parametrize("n", [0, 1, 55, 56, 63, 64, 65, 119, 120, 1000])
def test_sha256_matches_python(n):
    data, out = np.random.default_rng(n).bytes(n), ct.create_string_buffer(32)
    build().sha256(data, n, out)
    assert out.raw == hashlib.sha256(data).digest()


def test_signed_frame_reaches_the_gateway_and_a_forgery_does_not():
    """Node signing code, receiver format, gateway framing and the gateway's check, end to end."""
    key, frame = np.random.default_rng(5).bytes(32), v2_frame(hive=12, seq=345, brood=3471)
    counter = (7 << 32) | 19  # boot 7, frame 19
    packet, out = ct.create_string_buffer(SIZE), (ct.c_uint8 * 64)()
    build().sign(frame, counter, key, packet)
    assert packet.raw == sign(frame, counter, key)
    n = build().bridge(packet.raw, SIZE, ct.c_float(-88), out)
    received, rssi = UartPacketFramer(version=2, rssi=True, crc16=True).frame_from_burst(bytes(out[:n]))
    assert rssi == -88 and check_tag(received, key) == (frame, counter)
    for i in range(SIZE):
        with pytest.raises(ValueError):
            check_tag(received[:i] + bytes([received[i] ^ 1]) + received[i + 1:], key)


def test_key_text_is_parsed_strictly():
    out = ct.create_string_buffer(32)
    assert build().parse_key(b"00ffA5" + b"1b" * 29, out) == 1
    assert out.raw == bytes.fromhex("00ffA5" + "1b" * 29)
    for bad in (b"", b"00" * 31, b"00" * 33, b"zz" + b"00" * 31):
        assert build().parse_key(bad, out) == 0


def test_exported_model_matches_python():
    """The C header gives the same class as the scikit-learn model it was exported from."""
    import subprocess, sys, tempfile
    from pathlib import Path
    import pandas as pd
    from sklearn.preprocessing import StandardScaler
    from tests.host.build import ROOT
    df = pd.read_csv(ROOT / "data/processed/mspb_colony_strength_features.csv")
    X = df[[c for c in df if c.startswith("f0_")]].to_numpy(np.float32)
    sc = StandardScaler().fit(X)
    want = make_edge_mlp().fit(sc.transform(X), df.is_strong).predict(sc.transform(X))
    tmp = Path(tempfile.mkdtemp())
    (tmp / "m.c").write_text('#include "tinyml_weights.h"\nint run(const float* x) { return beevil_tinyml_predict(x); }\n')
    lib = tmp / ("m.dll" if sys.platform == "win32" else "m.so")
    env = dict(os.environ, PATH=os.path.dirname(compiler()[0]) + os.pathsep + os.environ["PATH"])
    subprocess.run([compiler()[0], "-O2", "-shared", "-fPIC", f"-I{ROOT / 'firmware/config'}", str(tmp / "m.c"), "-o", str(lib)], check=True, env=env, stderr=subprocess.DEVNULL)
    f = ct.CDLL(str(lib)).run
    f.argtypes = [np.ctypeslib.ndpointer(np.float32, flags="C_CONTIGUOUS")]
    got = np.array([f(np.ascontiguousarray(r)) for r in X])
    assert (got == want).mean() >= 0.98  # eight-bit weights may move a borderline case
