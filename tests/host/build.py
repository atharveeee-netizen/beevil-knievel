"""Compile the portable firmware kernels in a temporary directory, never in the source tree."""
import ctypes as ct
from functools import lru_cache
import os
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
CMSIS = Path(os.environ.get("BEE_CMSIS_DIR", ROOT/"build/cmsis")).resolve()
DSP = CMSIS/"CMSIS-DSP"
F32 = np.ctypeslib.ndpointer(np.float32, ndim=1, flags="C_CONTIGUOUS")
U8 = np.ctypeslib.ndpointer(np.uint8, ndim=1, flags="C_CONTIGUOUS")


@lru_cache(None)
def build(fft=False):
    flags = ["-O2", "-fPIC", "-ffp-contract=off", "-I"+str(ROOT/"firmware/config"),
             "-I"+str(ROOT/"firmware/lib/bee_dsp")]
    with TemporaryDirectory() as tmp:
        objects = []
        if fft:
            flags += ["-I"+str(p) for p in (DSP/"Include", DSP/"PrivateInclude",
                                             CMSIS/"CMSIS_5/CMSIS/Core/Include")]
            files = [DSP/"Source/TransformFunctions"/("arm_"+name+".c") for name in
                     ("rfft_fast_f32","rfft_fast_init_f32","cfft_f32","cfft_init_f32",
                      "cfft_radix8_f32","bitreversal2")]
            files += [DSP/"Source/CommonTables"/f for f in ("arm_common_tables.c","arm_const_structs.c")]
            run(["gcc", "-std=gnu11", *flags, "-c", *files], cwd=tmp, check=True)
            objects = list(Path(tmp).glob("*.o"))
        else:
            flags += ["-DBEE_NO_FFT"]
        path = Path(tmp)/"kernels.so"
        run(["g++", "-std=c++11", *flags, "-shared", ROOT/"tests/host/kernels.cpp", *objects,
             "-lm", "-o", path], check=True)
        lib = ct.CDLL(str(path))
        lib.replay.argtypes = [F32, ct.c_uint, ct.c_int, ct.c_float, F32, U8]
        lib.replay.restype = None
        if fft:
            lib.extract.argtypes = [F32, ct.c_uint, ct.c_uint, F32, U8]
            lib.extract.restype = ct.c_float
        return lib


def replay(x, rolling=True, threshold=6.):
    x = np.ascontiguousarray(x, dtype=np.float32)
    scores, alerts = np.empty_like(x), np.empty(len(x), np.uint8)
    build().replay(x, len(x), rolling, threshold, scores, alerts)
    return scores, alerts.astype(bool)


def extract(x, block=137):
    x = np.ascontiguousarray(x, dtype=np.float32)
    rel, wire = np.zeros(8,np.float32), np.zeros(8,np.uint8)
    total = build(True).extract(x, len(x), block, rel, wire)
    if total < 0:
        raise RuntimeError("CMSIS FFT initialization or block size error")
    return total, rel, wire
