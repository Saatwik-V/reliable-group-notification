"""
End-to-end reliability: the REAL AlertServer + ClientCore over the simulated lossy network.

Every test uses fixed seeds, so results are reproducible bit for bit. The invariants checked are the
protocol's actual promises:

1. Every (alert, client) delivery is resolved: DELIVERED or FAILED, never stuck.
2. A client displays each alert AT MOST once, even with duplicated/retransmitted packets.
3. DELIVERED implies the client really displayed it (an ACK cannot exist otherwise).
4. At 0 % loss everything is delivered; with loss, a failure is reported rather than hidden.
"""

import pytest

from netsim.conditions import NetworkConditions
from netsim.scenario import run_scenario
from protocol.packet_format import Priority
from server.reliability import DeliveryState, ReliabilityConfig

SEEDS = [1, 2, 3, 4, 5]
RELIABILITY = ReliabilityConfig(initial_rto=0.5, min_rto=0.05, max_rto=2.0, max_retries=10)


def lossy(loss, **kw):
    return NetworkConditions(
        loss=loss, duplicate=0.05, reorder=0.10, delay_min=0.005, delay_max=0.015, **kw
    )


def check_invariants(result):
    assert result.finished, "simulation ended with deliveries still pending"
    for handle in result.handles:
        assert handle.done
        assert not handle.pending_ids
        for cid, delivery in handle.deliveries.items():
            assert delivery.state in (DeliveryState.DELIVERED, DeliveryState.FAILED)
            seen = result.shown[cid].count(handle.seq)
            assert seen <= 1, f"client {cid} displayed alert {handle.seq} {seen} times"
            if delivery.state is DeliveryState.DELIVERED:
                assert seen == 1, "ACKed but never displayed?"
    for seqs in result.shown.values():
        assert len(seqs) == len(set(seqs))
    ok = result.count(DeliveryState.DELIVERED)
    failed = result.count(DeliveryState.FAILED)
    assert ok + failed == result.expected_deliveries


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("loss", [0.0, 0.1, 0.3, 0.5])
def test_invariants_hold_under_loss(loss, seed):
    result = run_scenario(
        n_clients=3, n_alerts=20, conditions=lossy(loss), seed=seed, spacing=0.05,
        reliability=RELIABILITY, priorities=[Priority.HIGH, Priority.NORMAL, Priority.LOW],
    )
    check_invariants(result)


@pytest.mark.parametrize("seed", SEEDS)
def test_no_loss_means_everything_delivered(seed):
    result = run_scenario(n_clients=4, n_alerts=25, conditions=lossy(0.0), seed=seed,
                          spacing=0.02, reliability=RELIABILITY)
    check_invariants(result)
    assert result.count(DeliveryState.FAILED) == 0
    assert result.delivery_rate == 1.0
    assert all(len(v) == 25 for v in result.shown.values())


@pytest.mark.parametrize("loss", [0.1, 0.3])
@pytest.mark.parametrize("seed", SEEDS)
def test_moderate_loss_is_fully_recovered(loss, seed):
    """With 10 retries the chance a delivery fails at 30 % loss is about 0.06 %."""
    result = run_scenario(n_clients=3, n_alerts=20, conditions=lossy(loss), seed=seed,
                          spacing=0.05, reliability=RELIABILITY)
    check_invariants(result)
    assert result.count(DeliveryState.FAILED) == 0
    assert result.delivery_rate == 1.0
    assert result.sender.retransmissions > 0  # the loss was real and was repaired


@pytest.mark.parametrize("seed", SEEDS)
def test_heavy_loss_mostly_delivered_and_failures_are_reported(seed):
    result = run_scenario(n_clients=3, n_alerts=20, conditions=lossy(0.5), seed=seed,
                          spacing=0.05, reliability=RELIABILITY)
    check_invariants(result)
    assert result.delivery_rate >= 0.85  # 10 retries at 50% loss each way: ~96% expected
    assert result.sender.retransmissions > 20
    # Anything the client never displayed must have been REPORTED as failed, not silently lost.
    for handle in result.handles:
        for cid, delivery in handle.deliveries.items():
            if handle.seq not in result.shown[cid]:
                assert delivery.state is DeliveryState.FAILED


def test_reliable_beats_fire_and_forget_under_loss():
    cond = lossy(0.3)
    naive = run_scenario(n_clients=3, n_alerts=50, conditions=cond, seed=11, mode="naive")
    reliable = run_scenario(n_clients=3, n_alerts=50, conditions=cond, seed=11,
                            reliability=RELIABILITY, spacing=0.02)
    assert naive.delivery_rate < 0.8  # roughly 70% survive a single 30%-loss hop
    assert reliable.delivery_rate == 1.0


def test_lost_acks_do_not_cause_double_display_or_failure():
    """Regression for the original client bug: it never re-ACKed a duplicate, so one lost ACK
    made the server retry until it gave up. Here the downlink is perfect, half the ACKs die."""
    result = run_scenario(
        n_clients=3, n_alerts=30, conditions=NetworkConditions(delay_min=0.005, delay_max=0.01),
        uplink=NetworkConditions(loss=0.5, delay_min=0.005, delay_max=0.01), seed=21,
        spacing=0.05, reliability=RELIABILITY,
    )
    check_invariants(result)
    assert result.duplicates_ignored > 0  # retransmissions did reach clients as duplicates...
    assert all(len(v) == 30 for v in result.shown.values())  # ...but each alert shown once
    assert result.count(DeliveryState.FAILED) == 0  # ...and they were re-ACKed, so no giving up


def test_network_duplicates_are_shown_once_and_each_copy_is_acked():
    result = run_scenario(n_clients=2, n_alerts=10, conditions=NetworkConditions(duplicate=1.0),
                          seed=3, spacing=0.1, reliability=RELIABILITY)
    check_invariants(result)
    assert all(len(v) == 10 for v in result.shown.values())
    # Every alert reaches each client twice; the run stops once all ACKs are in, so the very last
    # in-flight copies may not have landed yet - hence "at least" rather than exactly 20.
    assert 15 <= result.duplicates_ignored <= 20
    assert result.sender.acks_received >= 40  # each received copy is ACKed (and ACKs duplicate too)


def test_one_dead_client_does_not_block_the_others():
    result = run_scenario(n_clients=3, n_alerts=10, conditions=lossy(0.0), seed=1, spacing=0.1,
                          reliability=ReliabilityConfig(max_retries=4, max_rto=1.0),
                          dead_clients=[1])
    check_invariants(result)
    for handle in result.handles:
        assert handle.delivered_ids == [1, 3]
        assert handle.failed_ids == [2]
    assert result.shown[2] == []
    # healthy clients were not delayed by the dead one: all their alerts displayed quickly
    healthy = [t - result.sent_at[seq] for (cid, seq), t in result.shown_at.items()]
    assert max(healthy) < 0.1


def test_many_alerts_are_in_flight_concurrently():
    result = run_scenario(n_clients=2, n_alerts=40, conditions=lossy(0.3), seed=5, spacing=0.0,
                          reliability=RELIABILITY)
    check_invariants(result)
    # 40 alerts submitted at the same instant, and the whole thing finished in a few seconds of
    # virtual time - the old blocking implementation needed >= 1 s per alert with any loss.
    assert result.duration < 15


def test_same_seed_is_bit_for_bit_reproducible():
    def fingerprint():
        r = run_scenario(n_clients=3, n_alerts=15, conditions=lossy(0.3), seed=99, spacing=0.03,
                         reliability=RELIABILITY)
        return (r.shown, round(r.duration, 9), vars(r.sender).copy(), vars(r.net).copy())

    assert fingerprint() == fingerprint()


def test_adaptive_rto_recovers_faster_than_fixed_timeout():
    cond = lossy(0.2)
    kwargs = dict(n_clients=3, n_alerts=40, conditions=cond, seed=8, spacing=0.05)
    adaptive_cfg = ReliabilityConfig(max_retries=10, adaptive_rto=True)
    fixed_cfg = ReliabilityConfig(max_retries=10, adaptive_rto=False)
    adaptive = run_scenario(reliability=adaptive_cfg, **kwargs)
    fixed = run_scenario(reliability=fixed_cfg, **kwargs)
    assert adaptive.delivery_rate == fixed.delivery_rate == 1.0

    def mean(xs):
        return sum(xs) / len(xs)

    assert mean(adaptive.display_latencies) < mean(fixed.display_latencies)


def test_scenario_rejects_unknown_mode():
    with pytest.raises(ValueError):
        run_scenario(mode="tcp")
