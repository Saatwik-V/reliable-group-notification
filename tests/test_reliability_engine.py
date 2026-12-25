"""Unit tests for ReliableSender with a hand-cranked clock (no sockets, no sleeping)."""

import threading

import pytest

from protocol.packet_format import PacketError, PacketType, Priority, decode
from server.client_manager import ClientRegistry
from server.reliability import DeliveryState, ReliabilityConfig, ReliableSender


class Rig:
    """A sender wired to a fake wire that records (time, packet, addr) and a manual clock."""

    def __init__(self, n_clients=2, **cfg):
        self.now = 0.0
        self.wire = []
        self.failures = []
        config = ReliabilityConfig(**{"initial_rto": 0.5, "min_rto": 0.05, "max_rto": 8.0,
                                      "max_retries": 3, **cfg})
        self.config = config
        self.registry = ClientRegistry(lambda: self.now, rtt_factory=config.new_estimator)
        self.clients = [self.registry.add(("10.0.0.1", 7000 + i))[0] for i in range(n_clients)]
        self.sender = ReliableSender(
            config, lambda data, addr: self.wire.append((self.now, decode(data), addr)),
            lambda: self.now, session=42,
            on_failure=lambda client, handle: self.failures.append((client.id, handle.seq)),
        )

    def sends(self, client_index=None):
        addr = None if client_index is None else self.clients[client_index].addr
        return [t for t, _, a in self.wire if addr is None or a == addr]

    def advance(self, to):
        self.now = to
        return self.sender.tick()


def test_submit_sends_one_alert_packet_per_recipient():
    rig = Rig()
    handle = rig.sender.submit("Fire in Lab", Priority.HIGH, rig.clients)
    assert len(rig.wire) == 2
    for _, packet, _addr in rig.wire:
        assert packet.type is PacketType.ALERT and packet.priority is Priority.HIGH
        assert packet.seq == handle.seq == 1 and packet.session == 42
        assert packet.text == "Fire in Lab"
    assert {a for _, _, a in rig.wire} == {c.addr for c in rig.clients}
    assert handle.pending_ids == [1, 2] and not handle.done


def test_sequence_numbers_increase_and_wrap_skips_zero(monkeypatch):
    import itertools

    rig = Rig()
    assert [rig.sender.submit("x", Priority.NORMAL, rig.clients).seq for _ in range(3)] == [1, 2, 3]
    rig.sender._seq = itertools.count(0xFFFFFFFF)
    assert rig.sender.submit("x", Priority.NORMAL, rig.clients).seq == 0xFFFFFFFF
    assert rig.sender.submit("x", Priority.NORMAL, rig.clients).seq == 1  # wrapped, never 0


def test_retransmits_with_exponential_backoff_then_gives_up():
    rig = Rig(n_clients=1, max_retries=3)
    handle = rig.sender.submit("x", Priority.NORMAL, rig.clients)
    assert rig.sender.next_deadline() == pytest.approx(0.5)
    rig.advance(0.4)
    assert len(rig.wire) == 1  # not yet
    rig.advance(0.5)  # 1st timeout -> resend, next wait doubles to 1.0
    rig.advance(1.5)  # 2nd timeout -> resend, next wait 2.0
    rig.advance(3.5)  # 3rd timeout -> resend, next wait 4.0
    assert rig.sends() == pytest.approx([0.0, 0.5, 1.5, 3.5])
    assert not handle.done
    rig.advance(7.5)  # retries exhausted -> FAILED, nothing more is sent
    assert len(rig.wire) == 4
    assert handle.done and handle.failed_ids == [1]
    assert rig.failures == [(1, 1)]
    assert rig.sender.next_deadline() is None and rig.sender.in_flight == 0
    delivery = handle.deliveries[1]
    assert delivery.state is DeliveryState.FAILED and delivery.sends == 4
    assert "4 sends" in delivery.failure_reason


def test_backoff_is_capped_at_max_rto():
    rig = Rig(n_clients=1, max_retries=6, max_rto=1.0)
    rig.sender.submit("x", Priority.NORMAL, rig.clients)
    t = 0.0
    for _ in range(6):
        t = rig.sender.next_deadline()
        rig.advance(t)
    gaps = [b - a for a, b in zip(rig.sends(), rig.sends()[1:], strict=False)]
    assert gaps == pytest.approx([0.5, 1.0, 1.0, 1.0, 1.0, 1.0])


def test_ack_stops_retransmission_and_completes_handle():
    rig = Rig(n_clients=1)
    handle = rig.sender.submit("x", Priority.NORMAL, rig.clients)
    rig.now = 0.01
    assert rig.sender.on_ack(rig.clients[0], handle.seq)
    assert handle.done and handle.delivered_ids == [1]
    rig.advance(10)
    assert len(rig.wire) == 1  # never retransmitted
    assert rig.sender.next_deadline() is None


def test_only_unacked_clients_are_retransmitted():
    rig = Rig(n_clients=3)
    handle = rig.sender.submit("x", Priority.NORMAL, rig.clients)
    rig.now = 0.1
    rig.sender.on_ack(rig.clients[0], handle.seq)
    rig.advance(0.5)
    resent_to = {a for t, _, a in rig.wire if t == 0.5}
    assert resent_to == {rig.clients[1].addr, rig.clients[2].addr}
    assert handle.delivered_ids == [1] and handle.pending_ids == [2, 3]


def test_rtt_sample_taken_only_when_sent_once_karns_rule():
    rig = Rig(n_clients=2)
    a = rig.sender.submit("a", Priority.NORMAL, rig.clients)
    rig.now = 0.020
    rig.sender.on_ack(rig.clients[0], a.seq)
    assert rig.clients[0].rtt.samples == 1
    assert rig.clients[0].rtt.srtt == pytest.approx(0.020)
    rig.advance(0.5)  # client 1 times out and is retransmitted
    rig.now = 0.52
    rig.sender.on_ack(rig.clients[1], a.seq)  # ambiguous: which transmission is this ACK for?
    assert rig.clients[1].rtt.samples == 0
    assert a.deliveries[2].rtt_sample is None and a.deliveries[2].retransmissions == 1


def test_rto_adapts_down_after_samples():
    rig = Rig(n_clients=1)
    for _ in range(20):
        h = rig.sender.submit("x", Priority.NORMAL, rig.clients)
        rig.now += 0.004
        rig.sender.on_ack(rig.clients[0], h.seq)
    assert rig.clients[0].rtt.rto == pytest.approx(0.05)  # clamped at min_rto
    h = rig.sender.submit("x", Priority.NORMAL, rig.clients)
    assert rig.sender.next_deadline() == pytest.approx(rig.now + 0.05)
    assert h.deliveries[1].rto == pytest.approx(0.05)


def test_timeout_keeps_rto_backed_off_for_next_alert_until_good_sample():
    rig = Rig(n_clients=1, initial_rto=0.1, min_rto=0.05)
    rig.sender.submit("slow path", Priority.NORMAL, rig.clients)
    rig.advance(0.1)
    rig.advance(0.31)  # two timeouts: delivery rto 0.1 -> 0.2 -> 0.4
    assert rig.clients[0].rtt.rto == pytest.approx(0.4)
    nxt = rig.sender.submit("next", Priority.NORMAL, rig.clients)
    assert nxt.deliveries[1].rto == pytest.approx(0.4)  # starts patient, not at 0.1 again


def test_adaptive_off_keeps_fixed_initial_timeout():
    rig = Rig(n_clients=1, adaptive_rto=False)
    h = rig.sender.submit("x", Priority.NORMAL, rig.clients)
    rig.now = 0.004
    rig.sender.on_ack(rig.clients[0], h.seq)
    h2 = rig.sender.submit("y", Priority.NORMAL, rig.clients)
    assert h2.deliveries[1].rto == 0.5


def test_sack_extras_complete_other_alerts_without_rtt_sample():
    rig = Rig(n_clients=1)
    a = rig.sender.submit("a", Priority.NORMAL, rig.clients)
    b = rig.sender.submit("b", Priority.NORMAL, rig.clients)
    rig.now = 0.01
    rig.sender.on_ack(rig.clients[0], b.seq, [a.seq])  # ACK for b also says "I have a"
    assert a.done and b.done
    assert rig.clients[0].rtt.samples == 1  # only the primary seq (b) produced a sample


def test_duplicate_unknown_and_late_acks_are_counted_not_harmful():
    rig = Rig(n_clients=1, max_retries=0)
    h = rig.sender.submit("x", Priority.NORMAL, rig.clients)
    rig.now = 0.01
    assert rig.sender.on_ack(rig.clients[0], h.seq)
    assert not rig.sender.on_ack(rig.clients[0], h.seq)  # duplicate (handle already complete)
    assert not rig.sender.on_ack(rig.clients[0], 999)
    assert rig.sender.stats.unmatched_acks == 2
    h2 = rig.sender.submit("y", Priority.NORMAL, rig.clients)
    rig.advance(5)  # max_retries=0 -> fails at first deadline
    assert h2.failed_ids == [1]
    assert not rig.sender.on_ack(rig.clients[0], h2.seq)  # too late to matter
    assert h2.failed_ids == [1]  # outcome already reported; it is not rewritten


def test_duplicate_ack_while_other_clients_still_pending():
    rig = Rig(n_clients=2)
    h = rig.sender.submit("x", Priority.NORMAL, rig.clients)
    rig.sender.on_ack(rig.clients[0], h.seq)
    rig.sender.on_ack(rig.clients[0], h.seq)
    assert rig.sender.stats.duplicate_acks == 1 and rig.sender.stats.deliveries_ok == 1


def test_ack_from_client_not_addressed_is_ignored():
    rig = Rig(n_clients=2)
    h = rig.sender.submit("x", Priority.NORMAL, [rig.clients[0]])
    assert not rig.sender.on_ack(rig.clients[1], h.seq)
    assert h.pending_ids == [1]


def test_many_alerts_in_flight_are_independent():
    rig = Rig(n_clients=2)
    handles = [rig.sender.submit(f"a{i}", Priority.NORMAL, rig.clients) for i in range(10)]
    assert rig.sender.in_flight == 10
    for h in handles[::2]:  # ACK only the even ones, from both clients
        for c in rig.clients:
            rig.sender.on_ack(c, h.seq)
    assert rig.sender.in_flight == 5
    rig.advance(0.5)
    resent = {p.seq for t, p, _ in rig.wire if t == 0.5}
    assert resent == {h.seq for h in handles[1::2]}


def test_abandon_client_fails_only_that_clients_pending_deliveries():
    rig = Rig(n_clients=2)
    h = rig.sender.submit("x", Priority.NORMAL, rig.clients)
    assert rig.sender.abandon_client(rig.clients[0].id, "gone") == 1
    assert h.failed_ids == [1] and h.pending_ids == [2] and not h.done
    rig.sender.on_ack(rig.clients[1], h.seq)
    assert h.done
    assert rig.sender.abandon_client(99) == 0


def test_no_recipients_completes_immediately():
    rig = Rig(n_clients=0)
    h = rig.sender.submit("x", Priority.NORMAL, [], unknown_ids=[5], filtered_ids=[6])
    assert h.done and h.unknown_ids == [5] and h.filtered_ids == [6]
    assert rig.wire == [] and rig.sender.in_flight == 0


def test_text_too_long_for_one_datagram_is_rejected():
    rig = Rig()
    with pytest.raises(PacketError):
        rig.sender.submit("x" * 2000, Priority.NORMAL, rig.clients)
    assert rig.sender.in_flight == 0


def test_handle_wait_and_summary():
    rig = Rig(n_clients=1)
    h = rig.sender.submit("x", Priority.LOW, rig.clients)
    assert not h.wait(0.01)
    rig.sender.on_ack(rig.clients[0], h.seq)
    assert h.wait(0.01)
    assert "delivered=[1]" in h.summary() and "LOW" in h.summary()


def test_stats_add_up():
    rig = Rig(n_clients=2, max_retries=1)
    h = rig.sender.submit("x", Priority.NORMAL, rig.clients)
    rig.sender.on_ack(rig.clients[0], h.seq)
    rig.advance(0.5)
    rig.advance(1.5)
    s = rig.sender.stats
    assert (s.alerts_submitted, s.alerts_completed) == (1, 1)
    assert (s.first_transmissions, s.retransmissions) == (2, 1)
    assert (s.deliveries_ok, s.deliveries_failed) == (1, 1)


def test_thread_safety_smoke():
    """Concurrent submits and ACKs from several threads leave consistent bookkeeping."""
    rig = Rig(n_clients=4)
    errors = []

    def worker():
        try:
            for _ in range(100):
                h = rig.sender.submit("x", Priority.NORMAL, rig.clients)
                for c in rig.clients:
                    rig.sender.on_ack(c, h.seq)
        except Exception as exc:  # pragma: no cover - failure path
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert rig.sender.in_flight == 0
    assert rig.sender.stats.deliveries_ok == 8 * 100 * 4
    seqs = [p.seq for _, p, _ in rig.wire]
    assert len(set(seqs)) == 800  # every alert got a unique sequence number
