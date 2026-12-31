import os
import numpy as np
import pytest

from scripts.host_parity_report import compare, vectors, reference
from tests.host.build import DSP, compiler, replay, extract

pytestmark = pytest.mark.skipif(compiler() is None and not os.getenv("BEE_REQUIRE_CMSIS"),
                                reason="a gcc/g++ matching this Python is required")


@pytest.mark.parametrize("rolling", [True,False])
@pytest.mark.parametrize("h", [2.,4.,6.,8.])
def test_cusum(rolling,h):
    x = np.r_[np.full(30,34.8), np.full(15,32.), np.nan, 60., -9999.,
              np.random.default_rng(29).normal(34.72, .6, 2000)]
    score, alarm = replay(x, rolling,h)
    expected, flags = reference(x, rolling,h)
    np.testing.assert_array_equal(alarm, flags)
    np.testing.assert_allclose(score, expected, rtol=0, atol=1e-6)


def test_pinned_cmsis_fft():
    if not DSP.exists() and not os.getenv("BEE_REQUIRE_CMSIS"):
        pytest.skip("Run bash scripts/fetch_cmsis_dsp.sh to enable CMSIS-DSP")
    for name,x in vectors():
        compare(x)
        if name == "mixture":
            for block in (1,4,511,2048):
                np.testing.assert_array_equal(extract(x,block)[1], extract(x)[1])


def test_fir_table_matches_reference():
    from scripts.gen_fir_taps import render
    from tests.host.build import ROOT
    import re
    def table(text):
        return np.array(re.findall(r"[-+]?\d+\.\d+e[-+]\d+", text), dtype=np.float32)
    actual = table((ROOT/"firmware/lib/bee_dsp/fir_taps.h").read_text())
    assert len(actual) == 543
    np.testing.assert_allclose(actual, table(render()), rtol=2e-6, atol=1e-10)
