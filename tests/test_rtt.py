import pytest

from server.rtt import ALPHA, BETA, K, RttEstimator


def test_initial_rto_is_used_until_first_sample():
    assert RttEstimator(initial_rto=0.5).rto == 0.5


def test_first_sample_follows_rfc6298():
    est = RttEstimator(min_rto=0.001)
    est.sample(0.100)
    assert est.srtt == pytest.approx(0.100)
    assert est.rttvar == pytest.approx(0.050)  # R/2
    assert est.rto == pytest.approx(0.100 + K * 0.050)  # SRTT + 4*RTTVAR = 0.3


def test_second_sample_updates_variance_before_srtt():
    est = RttEstimator(min_rto=0.001)
    est.sample(0.100)
    est.sample(0.200)
    expected_var = (1 - BETA) * 0.050 + BETA * abs(0.100 - 0.200)  # uses the OLD srtt
    expected_srtt = (1 - ALPHA) * 0.100 + ALPHA * 0.200
    assert est.rttvar == pytest.approx(expected_var)
    assert est.srtt == pytest.approx(expected_srtt)
    assert est.rto == pytest.approx(expected_srtt + K * expected_var)


def test_steady_rtt_converges_and_hits_lower_bound():
    est = RttEstimator(initial_rto=0.5, min_rto=0.05)
    for _ in range(200):
        est.sample(0.002)
    assert est.srtt == pytest.approx(0.002, rel=1e-3)
    assert est.rttvar < 1e-4
    assert est.rto == 0.05  # clamped to min_rto


def test_jitter_raises_rto():
    calm, jittery = RttEstimator(min_rto=0.001), RttEstimator(min_rto=0.001)
    for i in range(100):
        calm.sample(0.050)
        jittery.sample(0.020 if i % 2 else 0.080)
    assert jittery.rto > calm.rto


def test_backoff_doubles_and_is_capped():
    est = RttEstimator(initial_rto=0.5, min_rto=0.05, max_rto=3.0)
    assert [est.backoff() for _ in range(4)] == [1.0, 2.0, 3.0, 3.0]


def test_sample_after_backoff_resets_rto():
    est = RttEstimator(initial_rto=0.5, min_rto=0.05)
    est.sample(0.01)
    est.backoff()
    est.backoff()
    backed_off = est.rto
    est.sample(0.01)
    assert est.rto < backed_off


def test_negative_sample_ignored():
    est = RttEstimator()
    est.sample(-1)
    assert est.srtt is None and est.samples == 0


def test_non_adaptive_mode_keeps_fixed_rto():
    est = RttEstimator(initial_rto=0.5, adaptive=False)
    est.sample(0.001)
    assert est.rto == 0.5
    assert est.backoff() == 1.0  # backoff still applies


@pytest.mark.parametrize("args", [(0.5, 0.6, 8), (0.5, 0, 8), (0.5, 0.05, 0.4)])
def test_invalid_bounds_rejected(args):
    with pytest.raises(ValueError):
        RttEstimator(*args)


def test_backed_off_does_not_mutate_and_is_capped():
    est = RttEstimator(initial_rto=0.5, min_rto=0.05, max_rto=3.0)
    assert est.backed_off(0.5) == 1.0
    assert est.backed_off(2.9) == 3.0
    assert est.rto == 0.5


def test_escalate_only_raises_and_is_idempotent():
    est = RttEstimator(initial_rto=0.5, min_rto=0.05, max_rto=8.0)
    est.escalate(1.0)
    est.escalate(1.0)
    est.escalate(0.2)
    assert est.rto == 1.0
    est.sample(0.01)  # a good measurement ends the escalation
    assert est.rto < 1.0
