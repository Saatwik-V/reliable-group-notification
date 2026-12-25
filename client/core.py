"""
Client protocol logic with no sockets, threads or clock (so tests and the simulator can drive it).

Feed it every decoded packet from the server with :meth:`ClientCore.on_packet`; it returns what to
send back and whether there is a new alert to show. The socket wrapper in ``client.client`` and the
simulated clients in the tests both use exactly this class.

Rules it implements:

* Always ACK an ALERT, even a duplicate. If the first ACK was lost, the server's retransmission is
  our second chance to tell it; ignoring the copy silently (what the original client did) makes the
  server retry until it gives up.
* Show an alert only the first time its sequence number is seen (exactly-once *display*).
* Every ACK also lists the last few sequence numbers received (selective-ACK style), so a lost ACK
  is usually repaired by the next one without waiting for a retransmission.
* A different server ``session`` id means the server restarted and numbers start again: forget
  the old duplicate memory.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

from client.dedupe import DedupeWindow
from protocol.packet_format import Packet, PacketType, Priority, encode_sack

SACK_HISTORY = 8


@dataclass(frozen=True)
class Alert:
    seq: int
    priority: Priority
    text: str


@dataclass
class Reaction:
    replies: list[Packet] = field(default_factory=list)  # send these to the server
    alert: Alert | None = None  # a NEW alert to show to the user
    duplicate: bool = False  # an ALERT we had already shown
    joined_as: int | None = None  # JOIN_ACK carried this client id
    need_rejoin: bool = False  # server does not know us (it restarted or evicted us)
    server_restarted: bool = False


class ClientCore:
    def __init__(self, dedupe_capacity: int = 1024) -> None:
        self.session: int | None = None
        self.dedupe = DedupeWindow(dedupe_capacity)
        self._recent: deque[int] = deque(maxlen=SACK_HISTORY)
        self.client_id: int | None = None
        self.alerts_shown = 0
        self.duplicates_ignored = 0

    def join_packet(self) -> Packet:
        return Packet(PacketType.JOIN, 0, Priority.NORMAL, 0, b"")

    def heartbeat_packet(self, counter: int) -> Packet:
        return Packet(PacketType.HEARTBEAT, counter, Priority.NORMAL, self.session or 0, b"")

    def leave_packet(self) -> Packet:
        return Packet(PacketType.LEAVE, 0, Priority.NORMAL, self.session or 0, b"")

    def on_packet(self, packet: Packet) -> Reaction:
        reaction = Reaction()
        if packet.type in (PacketType.JOIN_ACK, PacketType.ALERT, PacketType.HEARTBEAT_ACK):
            self._track_session(packet.session, reaction)
        if packet.type is PacketType.ALERT:
            self._on_alert(packet, reaction)
        elif packet.type is PacketType.JOIN_ACK:
            reaction.joined_as = self._parse_id(packet.text)
            self.client_id = reaction.joined_as
        elif packet.type is PacketType.HEARTBEAT_ACK:
            reaction.need_rejoin = packet.payload == b"\x00"
        # Anything else (ACK, JOIN, ... sent to a client) is not for us: ignore.
        return reaction

    # -- internals --------------------------------------------------------------------------
    def _track_session(self, session: int, reaction: Reaction) -> None:
        if session == 0 or session == self.session:
            return
        if self.session is not None:
            self.dedupe.clear()
            self._recent.clear()
            reaction.server_restarted = True
        self.session = session

    def _on_alert(self, packet: Packet, reaction: Reaction) -> None:
        is_new = self.dedupe.add(packet.seq)
        extras = [s for s in self._recent if s != packet.seq]
        if is_new:
            self._recent.append(packet.seq)
            self.alerts_shown += 1
            reaction.alert = Alert(packet.seq, packet.priority, packet.text)
        else:
            self.duplicates_ignored += 1
            reaction.duplicate = True
        # ACK every copy we receive, new or not.
        reaction.replies.append(
            Packet(
                PacketType.ACK, packet.seq, Priority.NORMAL, self.session or 0, encode_sack(extras)
            )
        )

    @staticmethod
    def _parse_id(text: str) -> int | None:
        if text.startswith("id="):
            try:
                return int(text[3:])
            except ValueError:
                return None
        return None
