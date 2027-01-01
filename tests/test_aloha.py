import numpy as np
import pytest
from simulation.bench.aloha_sim import resolve, simulate, analytic, pdr_stats, compute_lora_airtime_ms


def test_airtime():
    assert [compute_lora_airtime_ms(sf,125,n) for sf,n in [(7,33),(7,36),(10,36)]] == [71.94,77.06,493.57]


def test_half_open_and_channel_isolation():
    assert resolve(np.array([0,1,1]), np.ones(3), np.array([1,1,2]), 1).all()
    assert not resolve(np.array([0,.9]), np.ones(2), np.zeros(2), 1).any()


def test_capture_sums_interferers():
    def survivors(p):
        return resolve(np.array([0.,.1,.2]),np.array([p,1.,1.]),np.zeros(3),1,6).tolist()
    assert survivors(5) == [False]*3
    assert survivors(8) == [True,False,False]


def test_seeded_network_and_controls():
    assert simulate(1,.08)[0] == 1
    assert set(simulate(100,.5,jitter=0.)) <= {0.,1.}
    a = simulate(70,.5)
    np.testing.assert_array_equal(a,simulate(70,.5))
    assert np.all(simulate(70,.5,capture_db=6) >= a)
    assert abs(pdr_stats(100,.07706,replicates=4)["pdr_mean"]-analytic(100,.07706)) < .01
    with pytest.raises(ValueError):
        simulate(10,.5,horizon_s=0)
