"""The simulator itself must be trustworthy, otherwise 'it works under 30% loss' proves nothing."""

import random
import socket
import time

import pytest

from netsim import LossyUdpSocket, NetworkConditions, SimulatedNetwork

A = ("10.0.0.1", 1)
B = ("10.0.0.2", 2)
C = ("10.0.0.3", 3)


def run_traffic(conditions, seed, n=2000):
    net = SimulatedNetwork(conditions, seed=seed)
    got = []
    net.register(B, lambda src, data: got.append((round(net.now, 6), data)))
    for i in range(n):
        net.send(A, B, i.to_bytes(4, "big"))
    while net.step():
        pass
    return net, got


def test_conditions_validation():
    with pytest.raises(ValueError):
        NetworkConditions(loss=1.5)
    with pytest.raises(ValueError):
        NetworkConditions(delay_min=0.2, delay_max=0.1)
    with pytest.raises(ValueError):
        NetworkConditions(reorder_window=-1)


def test_perfect_network_delivers_everything_in_order():
    net, got = run_traffic(NetworkConditions(), seed=1, n=100)
    assert [d for _, d in got] == [i.to_bytes(4, "big") for i in range(100)]
    assert net.stats.lost == 0 and net.stats.duplicated == 0


def test_same_seed_same_outcome_different_seed_different_outcome():
    cond = NetworkConditions(loss=0.3, duplicate=0.1, reorder=0.2, delay_min=0.01, delay_max=0.03)
    _, a = run_traffic(cond, seed=42)
    _, b = run_traffic(cond, seed=42)
    _, c = run_traffic(cond, seed=43)
    assert a == b
    assert a != c


@pytest.mark.parametrize("loss", [0.1, 0.3, 0.5])
def test_loss_rate_matches_configuration(loss):
    net, got = run_traffic(NetworkConditions(loss=loss), seed=7, n=5000)
    assert net.stats.lost / net.stats.sent == pytest.approx(loss, abs=0.03)
    assert len(got) == net.stats.sent - net.stats.lost


def test_duplicates_are_delivered_twice():
    net, got = run_traffic(NetworkConditions(duplicate=0.25), seed=3, n=4000)
    assert net.stats.duplicated / 4000 == pytest.approx(0.25, abs=0.03)
    assert len(got) == 4000 + net.stats.duplicated


def test_reordering_actually_reorders():
    cond = NetworkConditions(reorder=0.5, delay_min=0.001, delay_max=0.002)
    _, got = run_traffic(cond, seed=5, n=500)
    order = [int.from_bytes(d, "big") for _, d in got]
    assert order != sorted(order)
    assert sorted(order) == list(range(500))  # nothing lost, only shuffled


def test_delay_is_within_bounds_and_time_is_monotonic():
    _, got = run_traffic(NetworkConditions(delay_min=0.010, delay_max=0.020), seed=9, n=300)
    times = [t for t, _ in got]
    assert times == sorted(times)
    assert 0.010 - 1e-9 <= times[0] and times[-1] <= 0.020 + 1e-9


def test_links_are_independent_and_overridable():
    net = SimulatedNetwork(NetworkConditions(), seed=1)
    got_b, got_c = [], []
    net.register(B, lambda s, d: got_b.append(d))
    net.register(C, lambda s, d: got_c.append(d))
    net.set_link(A, C, NetworkConditions(loss=1.0))  # only A->C is dead
    for _ in range(10):
        net.send(A, B, b"x")
        net.send(A, C, b"x")
    while net.step():
        pass
    assert len(got_b) == 10 and got_c == []


def test_unregistered_destination_counts_as_undeliverable():
    net = SimulatedNetwork()
    net.send(A, B, b"x")
    net.step()
    assert net.stats.undeliverable == 1


def test_run_loop_fires_ticks_and_stops_at_done():
    net = SimulatedNetwork(NetworkConditions(delay_min=0.1, delay_max=0.1))
    seen = []
    net.register(B, lambda s, d: seen.append(net.now))
    deadlines = [0.05, 0.5]  # a timer at 0.05 and another at 0.5
    fired = []

    def tick():
        while deadlines and deadlines[0] <= net.now:
            t = deadlines.pop(0)
            fired.append(t)
            if t == 0.05:
                net.send(A, B, b"hello")
        return deadlines[0] if deadlines else None

    assert net.run(tick, lambda: bool(seen), max_time=10)
    assert fired == [0.05] and seen == [pytest.approx(0.15)]


def test_run_returns_false_when_nothing_can_happen():
    net = SimulatedNetwork()
    assert net.run(lambda: None, lambda: False, max_time=5) is False


def test_run_detects_a_stuck_tick():
    net = SimulatedNetwork()
    with pytest.raises(RuntimeError):
        net.run(lambda: 0.0, lambda: False, max_steps=100)


def _udp_pair():
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.bind(("127.0.0.1", 0))
    rx.settimeout(0.05)
    tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    tx.bind(("127.0.0.1", 0))
    return rx, tx


def _collect(rx, n_expected, wait=0.5):
    got, end = [], time.monotonic() + wait
    while time.monotonic() < end and len(got) < n_expected:
        try:
            got.append(rx.recvfrom(2048)[0])
        except TimeoutError:
            pass
    return got


def test_lossy_udp_socket_drops_and_duplicates_real_datagrams():
    rx, tx = _udp_pair()
    lossy = LossyUdpSocket(tx, NetworkConditions(loss=0.5, duplicate=0.0), seed=11)
    for i in range(200):
        lossy.sendto(i.to_bytes(4, "big"), rx.getsockname())
    got = _collect(rx, 200, wait=0.4)
    assert lossy.sent == 200 and lossy.lost > 60
    assert len(got) == 200 - lossy.lost
    lossy.close()
    rx.close()


def test_lossy_udp_socket_is_deterministic_per_seed():
    def which_arrive(seed):
        rx, tx = _udp_pair()
        lossy = LossyUdpSocket(tx, NetworkConditions(loss=0.5), seed=seed)
        for i in range(100):
            lossy.sendto(i.to_bytes(4, "big"), rx.getsockname())
        got = sorted(int.from_bytes(d, "big") for d in _collect(rx, 100, wait=0.3))
        lossy.close()
        rx.close()
        return got

    assert which_arrive(5) == which_arrive(5)
    assert which_arrive(5) != which_arrive(6)


def test_lossy_udp_socket_delays_and_passes_through_other_calls():
    rx, tx = _udp_pair()
    lossy = LossyUdpSocket(tx, NetworkConditions(delay_min=0.08, delay_max=0.08), seed=1)
    start = time.monotonic()
    lossy.sendto(b"late", rx.getsockname())
    assert lossy.getsockname() == tx.getsockname()  # __getattr__ pass-through
    rx.settimeout(1.0)
    assert rx.recvfrom(100)[0] == b"late"
    assert time.monotonic() - start >= 0.07
    lossy.close()
    rx.close()


def test_lossy_udp_socket_duplicate_and_close_with_pending_is_safe():
    rx, tx = _udp_pair()
    lossy = LossyUdpSocket(tx, NetworkConditions(duplicate=1.0), seed=2)
    lossy.sendto(b"twice", rx.getsockname())
    assert len(_collect(rx, 2, wait=0.5)) == 2
    slow = LossyUdpSocket(_udp_pair()[1], NetworkConditions(delay_min=5, delay_max=5), seed=2)
    slow.sendto(b"never", ("127.0.0.1", 9))
    slow.close()
    slow.sendto(b"after close", ("127.0.0.1", 9))  # must not raise or hang
    lossy.close()
    rx.close()


def test_rng_streams_do_not_leak_between_links():
    """Adding traffic on another link must not change what happens on this one."""
    cond = NetworkConditions(loss=0.5)

    def fates(extra):
        net = SimulatedNetwork(cond, seed=4)
        got = []
        net.register(B, lambda s, d: got.append(d))
        net.register(C, lambda s, d: None)
        for i in range(100):
            if extra:
                net.send(A, C, b"noise")
            net.send(A, B, i.to_bytes(4, "big"))
        while net.step():
            pass
        return got

    assert fates(False) == fates(True)
    assert random.Random("4|x").random() == random.Random("4|x").random()


def test_lossy_udp_socket_per_destination_links():
    good, tx = _udp_pair()
    bad, _unused = _udp_pair()
    lossy = LossyUdpSocket(tx, NetworkConditions(), seed=3)
    lossy.set_link(bad.getsockname(), NetworkConditions(loss=1.0), label="bad-client")
    for _ in range(20):
        lossy.sendto(b"x", good.getsockname())
        lossy.sendto(b"x", bad.getsockname())
    assert len(_collect(good, 20, wait=0.3)) == 20
    assert _collect(bad, 1, wait=0.1) == []
    assert lossy.lost == 20
    lossy.close()
    good.close()
    bad.close()
