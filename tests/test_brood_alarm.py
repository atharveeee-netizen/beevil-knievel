"""The node's cooling alarm, compiled from the firmware header and replayed on simulated temperatures."""
import os

import numpy as np
import pytest

from tests.host.build import ROOT, brood_alarm, compiler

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


def warm_then_cool(seconds, drop_to):
    """Readings every 5 s from a probe at 35 C that is then moved into cooler air or water."""
    return np.r_[np.full(24, 35.0), np.full(int(seconds / 5), drop_to)]


def test_bench_timing_of_a_seven_degree_drop():
    """The real rule needs about half an hour. The demo build runs the same rule 60 times faster."""
    def seconds_to_alarm(scale):
        state, _ = brood_alarm(warm_then_cool(3600, 28.0), 5 / 3600 * scale)
        return (np.argmax(state > 0) - 23) * 5
    assert 25 * 60 < seconds_to_alarm(1) < 31 * 60
    assert 20 <= seconds_to_alarm(60) <= 40


def test_demo_build_stays_quiet_on_a_steady_probe():
    rng = np.random.default_rng(3)
    steady = 34.5 + 0.1 * rng.standard_normal(720)  # one hour, held at hand or bath temperature
    assert not brood_alarm(steady, 5 / 3600 * 60)[0].any()


def test_demo_speed_cannot_reach_a_field_node():
    text = (ROOT / "firmware/config/algorithm_config.h").read_text(encoding="utf-8")
    demo = text[text.index("#ifdef BEEVIL_DEMO_ALARM"):]
    assert demo.index("#ifdef BEEVIL_FIELD_MODE") < demo.index("#error") < demo.index("ALARM_TIME_SCALE")
