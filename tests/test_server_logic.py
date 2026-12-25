"""AlertServer protocol handling, driven synchronously (no threads, no sockets, no sleeping)."""

import pytest

from client.core import ClientCore
from protocol.packet_format import (
    Packet,
    PacketType,
    Priority,
    decode,
    encode_sack,
)
from server.alert_server import AlertServer
from server.config import ServerConfig
from server.reliability import ReliabilityConfig


class Wire:
    """Captures what the server sends, decoded."""

    def __init__(self):
        self.sent = []

    def sendto(self, data, addr):
        self.sent.append((decode(data), addr))
        return len(data)

    def to(self, addr, ptype=None):
        return [p for p, a in self.sent if a == addr and (ptype is None or p.type is ptype)]


class Rig:
    def __init__(self, client_timeout=10.0, max_in_flight=64, **rel):
        self.now = 100.0
        self.wire = Wire()
        cfg = ServerConfig(
            reliability=ReliabilityConfig(**{"max_retries": 2, **rel}),
            client_timeout=client_timeout, max_in_flight=max_in_flight,
        )
        self.server = AlertServer(cfg, sock=self.wire, clock=lambda: self.now)

    def join(self, port):
        addr = ("127.0.0.1", port)
        self.server.handle_datagram(ClientCore().join_packet().encode(), addr)
        return addr

    def send(self, packet, addr):
        self.server.handle_datagram(packet.encode(), addr)

    def ack(self, addr, seq, session=None, extras=()):
        self.send(Packet(PacketType.ACK, seq, Priority.NORMAL,
                         self.server.session if session is None else session,
                         encode_sack(list(extras))), addr)


def test_join_registers_client_and_replies_with_id_and_session():
    rig = Rig()
    addr = rig.join(9001)
    (reply,) = rig.wire.to(addr, PacketType.JOIN_ACK)
    assert reply.text == "id=1" and reply.session == rig.server.session
    assert len(rig.server.registry) == 1


def test_join_is_idempotent_so_a_lost_join_ack_can_be_retried():
    rig = Rig()
    addr = rig.join(9001)
    rig.join(9001)
    assert len(rig.server.registry) == 1
    assert [p.text for p in rig.wire.to(addr, PacketType.JOIN_ACK)] == ["id=1", "id=1"]


def test_alert_ack_flow_delivers():
    rig = Rig()
    a = rig.join(9001)
    handle = rig.server.send_alert("hello", "HIGH")
    (alert,) = rig.wire.to(a, PacketType.ALERT)
    assert alert.text == "hello" and alert.priority is Priority.HIGH
    rig.now += 0.01
    rig.ack(a, alert.seq)
    assert handle.done and handle.delivered_ids == [1]


def test_stale_session_ack_is_ignored():
    rig = Rig()
    a = rig.join(9001)
    handle = rig.server.send_alert("hello")
    rig.ack(a, handle.seq, session=rig.server.session ^ 1)
    assert not handle.done and rig.server.stats.stale_acks == 1


def test_ack_from_unknown_address_is_ignored():
    rig = Rig()
    rig.join(9001)
    handle = rig.server.send_alert("hello")
    rig.ack(("6.6.6.6", 1), handle.seq)
    assert not handle.done and rig.server.stats.unknown_sender == 1


def test_sack_in_ack_completes_earlier_alerts():
    rig = Rig()
    a = rig.join(9001)
    h1 = rig.server.send_alert("one")
    h2 = rig.server.send_alert("two")
    rig.ack(a, h2.seq, extras=[h1.seq])
    assert h1.done and h2.done


def test_malformed_datagrams_are_counted_and_never_crash():
    rig = Rig()
    for junk in (b"", b"garbage", b"UA\x01" + b"\x00" * 30, b"ALERT|1|HIGH|x"):
        rig.server.handle_datagram(junk, ("1.2.3.4", 5))
    assert rig.server.stats.malformed == 4 and rig.server.stats.handler_errors == 0
    assert rig.wire.sent == []


def test_unexpected_server_to_client_types_are_ignored():
    rig = Rig()
    a = rig.join(9001)
    n = len(rig.wire.sent)
    for ptype in (PacketType.ALERT, PacketType.JOIN_ACK, PacketType.HEARTBEAT_ACK):
        rig.send(Packet(ptype, 1, Priority.NORMAL, 0, b""), a)
    assert len(rig.wire.sent) == n and rig.server.stats.handler_errors == 0


def test_handler_exception_is_contained(monkeypatch):
    rig = Rig()
    monkeypatch.setattr(rig.server.registry, "add", lambda addr: 1 / 0)
    rig.join(9001)  # must not raise
    assert rig.server.stats.handler_errors == 1


def test_heartbeat_keeps_client_alive_and_unknown_client_is_told_to_rejoin():
    rig = Rig(client_timeout=10)
    a = rig.join(9001)
    rig.send(ClientCore().heartbeat_packet(1), a)
    assert rig.wire.to(a, PacketType.HEARTBEAT_ACK)[-1].payload == b"\x01"
    stranger = ("9.9.9.9", 1)
    rig.send(ClientCore().heartbeat_packet(1), stranger)
    assert rig.wire.to(stranger, PacketType.HEARTBEAT_ACK)[-1].payload == b"\x00"
    assert len(rig.server.registry) == 1


def test_silent_client_is_evicted_and_its_pending_alerts_are_failed():
    rig = Rig(client_timeout=10)
    quiet = rig.join(9001)
    chatty = rig.join(9002)
    handle = rig.server.send_alert("hello")
    rig.ack(chatty, handle.seq)
    for _ in range(12):  # 12 s pass; only the chatty client sends heartbeats
        rig.now += 1
        rig.send(ClientCore().heartbeat_packet(1), chatty)
        rig.server.tick()
    assert [c.id for c in rig.server.registry.snapshot()] == [2]
    assert rig.server.stats.clients_evicted == 1
    assert handle.done and handle.failed_ids == [1] and handle.delivered_ids == [2]
    assert quiet not in [c.addr for c in rig.server.registry.snapshot()]


def test_eviction_can_be_disabled():
    rig = Rig(client_timeout=None)
    rig.join(9001)
    rig.now += 10_000
    rig.server.tick()
    assert len(rig.server.registry) == 1


def test_leave_removes_client_and_stops_retrying():
    rig = Rig()
    a = rig.join(9001)
    handle = rig.server.send_alert("hello")
    rig.send(ClientCore().leave_packet(), a)
    assert len(rig.server.registry) == 0 and handle.failed_ids == [1]


def test_tick_returns_next_wake_time():
    rig = Rig(client_timeout=10)
    rig.join(9001)
    assert rig.server.tick() == pytest.approx(rig.now + 1.0)  # next liveness sweep
    rig.server.send_alert("x")
    assert rig.server.tick() <= rig.now + 0.5 + 1e-9  # the alert's first retransmit deadline


# ---- selective messaging ----------------------------------------------------------------
def test_selective_send_reaches_only_chosen_clients():
    rig = Rig()
    addrs = [rig.join(9000 + i) for i in range(1, 4)]
    rig.server.send_alert("just two", "NORMAL", client_ids=[1, 3])
    got = [bool(rig.wire.to(a, PacketType.ALERT)) for a in addrs]
    assert got == [True, False, True]


def test_unknown_ids_are_reported_not_silently_dropped():
    rig = Rig()
    rig.join(9001)
    handle = rig.server.send_alert("x", client_ids=[1, 42])
    assert handle.unknown_ids == [42] and handle.pending_ids == [1]


def test_priority_filter_blocks_unwanted_priorities():
    rig = Rig()
    a1, a2 = rig.join(9001), rig.join(9002)
    assert rig.server.set_priority_filter(2, ["HIGH"])
    assert not rig.server.set_priority_filter(77, ["HIGH"])
    low = rig.server.send_alert("meh", "LOW")
    high = rig.server.send_alert("fire", "HIGH")
    assert low.filtered_ids == [2] and low.pending_ids == [1]
    assert [p.text for p in rig.wire.to(a2, PacketType.ALERT)] == ["fire"]
    assert [p.text for p in rig.wire.to(a1, PacketType.ALERT)] == ["meh", "fire"]
    assert high.pending_ids == [1, 2]


def test_alert_with_no_recipients_completes_immediately():
    rig = Rig()
    handle = rig.server.send_alert("anyone?")
    assert handle.done and handle.deliveries == {}


def test_send_alert_validates_input():
    rig = Rig()
    with pytest.raises(ValueError):
        rig.server.send_alert("   ")
    with pytest.raises(ValueError):
        rig.server.send_alert("x", "URGENT")
    with pytest.raises(ValueError):
        rig.server.queue_alert("", "NORMAL")


# ---- queue + flow control ---------------------------------------------------------------
def test_queue_alert_sends_high_immediately_and_queues_the_rest():
    rig = Rig()
    a = rig.join(9001)
    low = rig.server.queue_alert("low", "LOW")
    normal = rig.server.queue_alert("normal", "NORMAL")
    high = rig.server.queue_alert("high", "HIGH")
    assert low.queued and normal.queued and high.handle and not high.queued
    assert [p.text for p in rig.wire.to(a, PacketType.ALERT)] == ["high"]
    assert len(rig.server.queue) == 2


def test_dispatch_ready_sends_queue_in_priority_order():
    rig = Rig()
    a = rig.join(9001)
    for text, prio in [("l1", "LOW"), ("n1", "NORMAL"), ("l2", "LOW"), ("n2", "NORMAL")]:
        rig.server.queue_alert(text, prio)
    handles = rig.server.dispatch_ready()
    assert len(handles) == 4 and len(rig.server.queue) == 0
    assert [p.text for p in rig.wire.to(a, PacketType.ALERT)] == ["n1", "n2", "l1", "l2"]


def test_queued_alert_keeps_its_client_selection():
    rig = Rig()
    a1, a2 = rig.join(9001), rig.join(9002)
    rig.server.queue_alert("only two", "NORMAL", client_ids=[2])
    rig.server.dispatch_ready()
    assert not rig.wire.to(a1, PacketType.ALERT) and rig.wire.to(a2, PacketType.ALERT)


def test_window_limits_in_flight_alerts_and_resumes_as_acks_arrive():
    rig = Rig(max_in_flight=2)
    a = rig.join(9001)
    for i in range(5):
        rig.server.queue_alert(f"n{i}", "NORMAL")
    first = rig.server.dispatch_ready()
    assert len(first) == 2 and len(rig.server.queue) == 3
    assert rig.server.dispatch_ready() == []  # window full, nothing more goes out
    rig.ack(a, first[0].seq)
    second = rig.server.dispatch_ready()
    assert len(second) == 1 and len(rig.server.queue) == 2


def test_status_snapshot():
    rig = Rig()
    rig.join(9001)
    rig.server.queue_alert("q", "LOW")
    st = rig.server.status()
    assert st["clients"] == 1 and st["queued"] == 1 and st["in_flight"] == 0
