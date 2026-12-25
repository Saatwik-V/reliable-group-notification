import pytest

from client.core import ClientCore
from client.dedupe import DedupeWindow
from protocol.packet_format import (
    Packet,
    PacketType,
    Priority,
    decode_sack,
)


def alert(seq, text="hi", prio=Priority.NORMAL, session=7):
    return Packet(PacketType.ALERT, seq, prio, session, text.encode())


def test_dedupe_window_basic_and_eviction():
    w = DedupeWindow(capacity=3)
    assert [w.add(s) for s in (1, 2, 3, 1)] == [True, True, True, False]
    assert w.add(4)  # evicts the least recently seen (2, since 1 was just refreshed)
    assert 2 not in w and 1 in w and len(w) == 3
    assert w.add(2)  # forgotten, so it counts as new again (documented limitation)
    w.clear()
    assert len(w) == 0
    with pytest.raises(ValueError):
        DedupeWindow(0)


def test_new_alert_is_shown_and_acked():
    core = ClientCore()
    r = core.on_packet(alert(5, "Fire!", Priority.HIGH))
    assert r.alert is not None and (r.alert.seq, r.alert.text) == (5, "Fire!")
    assert r.alert.priority is Priority.HIGH and not r.duplicate
    (ack,) = r.replies
    assert ack.type is PacketType.ACK and ack.seq == 5 and ack.session == 7


def test_duplicate_is_not_shown_again_but_IS_acked_again():
    """The bug in the original client: it dropped duplicates without ACKing them."""
    core = ClientCore()
    core.on_packet(alert(5))
    r = core.on_packet(alert(5))
    assert r.alert is None and r.duplicate
    (ack,) = r.replies
    assert ack.type is PacketType.ACK and ack.seq == 5
    assert core.alerts_shown == 1 and core.duplicates_ignored == 1


def test_ack_carries_recent_sequence_numbers_as_sack():
    core = ClientCore()
    for seq in (1, 2, 3):
        core.on_packet(alert(seq))
    r = core.on_packet(alert(4))
    assert decode_sack(r.replies[0].payload) == [1, 2, 3]
    dup = core.on_packet(alert(2))
    assert 2 not in decode_sack(dup.replies[0].payload)  # the primary seq is not repeated


def test_sack_history_is_bounded():
    core = ClientCore()
    for seq in range(1, 30):
        r = core.on_packet(alert(seq))
    assert len(decode_sack(r.replies[0].payload)) == 8


def test_server_restart_resets_dedupe():
    core = ClientCore()
    core.on_packet(alert(1, session=7))
    r = core.on_packet(alert(1, session=8))  # new session reuses seq 1
    assert r.server_restarted and r.alert is not None
    assert core.session == 8
    again = core.on_packet(alert(1, session=8))
    assert again.duplicate


def test_session_zero_never_resets_state():
    core = ClientCore()
    core.on_packet(alert(1, session=7))
    r = core.on_packet(alert(1, session=0))
    assert not r.server_restarted and r.duplicate


def test_join_ack_gives_id_and_session():
    core = ClientCore()
    r = core.on_packet(Packet(PacketType.JOIN_ACK, 0, Priority.NORMAL, 99, b"id=4"))
    assert r.joined_as == 4 and core.client_id == 4 and core.session == 99


@pytest.mark.parametrize("payload", [b"", b"id=", b"id=abc", b"hello"])
def test_join_ack_with_bad_payload_still_joins_without_id(payload):
    r = ClientCore().on_packet(Packet(PacketType.JOIN_ACK, 0, Priority.NORMAL, 99, payload))
    assert r.joined_as is None


def test_heartbeat_ack_unknown_requests_rejoin():
    core = ClientCore()
    ok = core.on_packet(Packet(PacketType.HEARTBEAT_ACK, 1, Priority.NORMAL, 5, b"\x01"))
    bad = core.on_packet(Packet(PacketType.HEARTBEAT_ACK, 2, Priority.NORMAL, 5, b"\x00"))
    assert not ok.need_rejoin and bad.need_rejoin


def test_irrelevant_packet_types_are_ignored():
    core = ClientCore()
    for ptype in (PacketType.ACK, PacketType.JOIN, PacketType.HEARTBEAT, PacketType.LEAVE):
        r = core.on_packet(Packet(ptype, 1, Priority.NORMAL, 7, b""))
        assert r.alert is None and r.replies == []


def test_outgoing_control_packets():
    core = ClientCore()
    assert core.join_packet().type is PacketType.JOIN
    assert core.heartbeat_packet(3).seq == 3
    assert core.leave_packet().type is PacketType.LEAVE
    core.on_packet(alert(1, session=55))
    assert core.heartbeat_packet(1).session == 55 and core.leave_packet().session == 55


def test_non_utf8_alert_text_does_not_crash():
    core = ClientCore()
    r = core.on_packet(Packet(PacketType.ALERT, 1, Priority.LOW, 7, b"\xff\xfe bad"))
    assert r.alert is not None and "\ufffd" in r.alert.text
