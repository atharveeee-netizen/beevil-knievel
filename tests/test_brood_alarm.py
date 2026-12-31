"""The node's cooling alarm, compiled from the firmware header and replayed on simulated temperatures."""
import os

import numpy as np
import pytest

from tests.host.build import brood_alarm, compiler

pytestmark = pytest.mark.skipif(compiler() is None and not os.getenv("BEE_REQUIRE_CMSIS"),
                                reason="a gcc/g++ matching this Python is required")
RATES = [10 / 3600, 5 / 60, 0.25]  # 10 s, 5 min, 15 min


def day_cycle(hours, dt):
    t = np.arange(0, hours, dt)
    return t, 34.8 + 0.3 * np.sin(2 * np.pi * t / 24)


@pytest.mark.parametrize("dt", RATES)
def test_healthy_daily_cycle_raises_no_alarm(dt):
    assert not brood_alarm(day_cycle(240, dt)[1], dt)[0].any()


@pytest.mark.parametrize("dt", RATES)
def test_dead_colony_never_goes_quiet(dt):
    t, x = day_cycle(96, dt)
    x = np.where(t < 48, x, 12 + (x - 12) * np.exp(-(t - 48) / 6))
    on = brood_alarm(x, dt)[0] > 0
    first = t[on][0]
    assert 48 < first < 54
    assert on[t >= first].all()


@pytest.mark.parametrize("dt", RATES)
def test_alarm_clears_after_recovery(dt):
    t, x = day_cycle(120, dt)
    x = x - 3.0 * ((t >= 48) & (t < 56))
    on = brood_alarm(x, dt)[0] > 0
    assert on[(t >= 50) & (t < 56)].all()
    assert not on[t >= 62].any()


def test_sampling_rate_does_not_change_the_answer():
    starts = []
    for dt in RATES:
        t, x = day_cycle(96, dt)
        on = brood_alarm(x - 1.5 * (t >= 48), dt)[0] > 0
        starts.append(t[on][0])
    assert max(starts) - min(starts) <= 0.5


def test_sensor_fault_keeps_the_last_state():
    state, _ = brood_alarm([34.8, 12.0, np.nan, -9999.0, 200.0], 0.25)
    assert list(state) == [0, 2, 2, 2, 2]
