"""Compile the portable firmware kernels in a temporary directory, never in the source tree."""
import ctypes as ct
from functools import lru_cache
import os
from pathlib import Path
import shutil
import struct
from subprocess import run
import sys
from tempfile import mkdtemp
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
CMSIS = Path(os.environ.get("BEE_CMSIS_DIR", ROOT/"build/cmsis")).resolve()
DSP = CMSIS/"CMSIS-DSP"
F32 = np.ctypeslib.ndpointer(np.float32, ndim=1, flags="C_CONTIGUOUS")
U8 = np.ctypeslib.ndpointer(np.uint8, ndim=1, flags="C_CONTIGUOUS")


@lru_cache(None)
def compiler():
    """Folder of the first gcc/g++ pair on PATH whose word size matches this Python, or None.

    A 32-bit MinGW often comes first on Windows. Its library cannot be loaded by 64-bit Python.
    """
    want = struct.calcsize("P") * 8
    folders = [os.environ["BEE_GCC_DIR"]] if "BEE_GCC_DIR" in os.environ else os.get_exec_path()
    for folder in folders:
        gcc, gxx = (shutil.which(n, path=folder) for n in ("gcc", "g++"))
        if gcc and gxx:
            machine = run([gcc, "-dumpmachine"], capture_output=True, text=True).stdout
            if ("64" in machine.split("-")[0]) == (want == 64):
                return gcc, gxx
    return None


@lru_cache(None)
def build(fft=False):
    if compiler() is None:
        raise RuntimeError("No gcc/g++ that matches this Python was found on PATH")
    gcc, gxx = compiler()
    env = dict(os.environ, PATH=os.path.dirname(gcc) + os.pathsep + os.environ["PATH"])
    flags = ["-O2", "-ffp-contract=off", "-I"+str(ROOT/"firmware/config"),
             "-I"+str(ROOT/"firmware/lib/bee_dsp")]
    if sys.platform != "win32":
        flags.append("-fPIC")
    # Windows keeps a loaded library open, so the folder is left to the system's temp cleaning.
    tmp = Path(mkdtemp(prefix="bee_kernels_"))
    objects = []
    if fft:
        flags += ["-I"+str(p) for p in (DSP/"Include", DSP/"PrivateInclude",
                                         CMSIS/"CMSIS_5/CMSIS/Core/Include")]
        files = [DSP/"Source/TransformFunctions"/("arm_"+name+".c") for name in
                 ("rfft_fast_f32","rfft_fast_init_f32","cfft_f32","cfft_init_f32",
                  "cfft_radix8_f32","bitreversal2")]
        files += [DSP/"Source/CommonTables"/f for f in ("arm_common_tables.c","arm_const_structs.c")]
        run([gcc, "-std=gnu11", *flags, "-c", *map(str, files)], cwd=tmp, check=True, env=env)
        objects = [str(p) for p in tmp.glob("*.o")]
    else:
        flags += ["-DBEE_NO_FFT"]
    path = tmp/("kernels.dll" if sys.platform == "win32" else "kernels.so")
    static = ["-static"] if sys.platform == "win32" else []
    run([gxx, "-std=c++11", *flags, "-shared", *static, str(ROOT/"tests/host/kernels.cpp"), *objects,
         "-lm", "-o", str(path)], check=True, env=env)
    lib = ct.CDLL(str(path))
    lib.replay.argtypes = [F32, ct.c_uint, ct.c_int, ct.c_float, F32, U8]
    lib.replay.restype = None
    lib.brood_alarm.argtypes = [F32, F32, ct.c_uint, F32, F32, U8]
    lib.brood_alarm.restype = None
    lib.node_alarm_settings.argtypes = [F32]
    lib.node_alarm_settings.restype = None
    lib.sign.argtypes = [ct.c_char_p, ct.c_uint64, ct.c_char_p, ct.c_char_p]
    lib.sign.restype = None
    lib.sha256.argtypes = [ct.c_char_p, ct.c_uint, ct.c_char_p]
    lib.sha256.restype = None
    lib.warmest.argtypes = [ct.POINTER(ct.c_int16)]
    lib.warmest.restype = ct.c_float
    if fft:
        lib.extract.argtypes = [F32, ct.c_uint, ct.c_uint, F32, U8]
        lib.extract.restype = ct.c_float
    return lib


def replay(x, rolling=True, threshold=6.):
    x = np.ascontiguousarray(x, dtype=np.float32)
    scores, alerts = np.empty_like(x), np.empty(len(x), np.uint8)
    build().replay(x, len(x), rolling, threshold, scores, alerts)
    return scores, alerts.astype(bool)


def node_settings():
    """k (C), h (C*h), baseline time constant (h), cold limit (C), clear time (h), as compiled into the node."""
    p = np.zeros(5, np.float32)
    build().node_alarm_settings(p)
    return p


def brood_alarm(x, dt_hours, settings=None):
    """State (0 ok, 1 cooling, 2 cold) and score per reading. dt_hours: scalar or time since the previous reading."""
    x = np.ascontiguousarray(x, dtype=np.float32)
    dt = np.ascontiguousarray(np.broadcast_to(np.asarray(dt_hours, np.float32), x.shape))
    p = node_settings() if settings is None else np.asarray(settings, np.float32)
    score, state = np.empty_like(x), np.empty(len(x), np.uint8)
    build().brood_alarm(x, dt, len(x), p, score, state)
    return state, score


def extract(x, block=137):
    x = np.ascontiguousarray(x, dtype=np.float32)
    rel, wire = np.zeros(8,np.float32), np.zeros(8,np.uint8)
    total = build(True).extract(x, len(x), block, rel, wire)
    if total < 0:
        raise RuntimeError("CMSIS FFT initialization or block size error")
    return total, rel, wire
