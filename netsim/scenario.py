"""
Run the REAL server and client logic over a simulated network, in virtual time.

This is what the loss tests and the benchmark use. It builds an ``AlertServer`` (never started - no
threads, no sockets) and N ``ClientCore`` objects and connects them with a ``SimulatedNetwork``.
Because the same code that runs in production handles every packet, a result such as "all 200
deliveries succeeded at 30 % loss" is a statement about the real protocol, not about a model of it.

Two modes:

* ``reliable`` - the full protocol (ACKs, adaptive retransmission, dedupe).
* ``naive``    - fire-and-forget UDP: each alert is sent once, nothing is acknowledged. This is the
  baseline the project exists to improve on.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from client.core import ClientCore
from netsim.conditions import NetworkConditions
from netsim.virtual import NetStats, SimulatedNetwork
from protocol.packet_format import Packet, PacketType, Priority, try_decode
from server.alert_server import AlertServer
from server.config import ServerConfig
from server.reliability import AlertHandle, DeliveryState, ReliabilityConfig, SenderStats

SERVER_ADDR = ("10.0.0.254", 5000)


def client_addr(index: int) -> tuple[str, int]:
    return (f"10.0.0.{index + 1}", 6000 + index)


class _SimSocket:
    """Minimal socket stand-in: ``sendto`` goes into the simulated network."""

    def __init__(self, net: SimulatedNetwork, src) -> None:
        self._net, self._src = net, src

    def sendto(self, data: bytes, addr) -> int:
        self._net.send(self._src, addr, data)
        return len(data)


@dataclass
class ScenarioResult:
    mode: str
    n_clients: int
    n_alerts: int
    expected_deliveries: int  # alerts x clients
    handles: list[AlertHandle]  # empty in naive mode (nobody tracks anything)
    shown: dict[int, list[int]]  # client id -> alert seqs displayed, in order
    shown_at: dict[tuple[int, int], float]  # (client id, seq) -> virtual time first displayed
    sent_at: dict[int, float]  # seq -> virtual time the alert was submitted
    duplicates_ignored: int
    finished: bool
    duration: float
    net: NetStats
    sender: SenderStats
    server: AlertServer = field(repr=False, default=None)

    @property
    def displayed_deliveries(self) -> int:
        return sum(len(v) for v in self.shown.values())

    @property
    def delivery_rate(self) -> float:
        """Fraction of (alert, client) pairs that the client actually displayed."""
        if not self.expected_deliveries:
            return 1.0
        return self.displayed_deliveries / self.expected_deliveries

    @property
    def display_latencies(self) -> list[float]:
        """Seconds from the server submitting an alert to a client displaying it."""
        return [t - self.sent_at[seq] for (_, seq), t in self.shown_at.items()]

    def count(self, state: DeliveryState) -> int:
        return sum(1 for h in self.handles for d in h.deliveries.values() if d.state is state)


def run_scenario(
    *,
    n_clients: int = 3,
    n_alerts: int = 20,
    conditions: NetworkConditions = NetworkConditions(),  # noqa: B008 (frozen dataclass)
    seed: int = 0,
    mode: str = "reliable",
    reliability: ReliabilityConfig | None = None,
    spacing: float = 0.0,
    priorities: Sequence[Priority] | None = None,
    max_time: float = 600.0,
    client_timeout: float | None = None,
    uplink: NetworkConditions | None = None,
    dead_clients: Sequence[int] = (),
) -> ScenarioResult:
    """Send ``n_alerts`` alerts (one every ``spacing`` virtual seconds) to ``n_clients``.

    ``conditions`` applies to every link in both directions. ``uplink`` (if given) replaces it for
    client -> server traffic only (handy for "only the ACKs get lost"). ``dead_clients`` lists
    client indexes (0-based) whose links drop everything in both directions.
    """
    if mode not in ("reliable", "naive"):
        raise ValueError("mode must be 'reliable' or 'naive'")
    net = SimulatedNetwork(conditions, seed=seed)
    config = ServerConfig(
        port=SERVER_ADDR[1],
        reliability=reliability or ReliabilityConfig(),
        client_timeout=client_timeout,
        max_in_flight=1_000_000,
    )
    server = AlertServer(config, sock=_SimSocket(net, SERVER_ADDR), clock=net.clock)
    net.register(SERVER_ADDR, lambda src, data: server.handle_datagram(data, src))

    cores: dict[int, ClientCore] = {}
    shown: dict[int, list[int]] = {}
    shown_at: dict[tuple[int, int], float] = {}
    for i in range(n_clients):
        addr = client_addr(i)
        info, _ = server.registry.add(addr)  # JOIN handshake is exercised in other tests
        core = cores[info.id] = ClientCore()
        shown[info.id] = []
        sock = _SimSocket(net, addr)

        def on_data(src, data, core=core, cid=info.id, sock=sock):
            packet = try_decode(data)
            if packet is None:
                return
            if mode == "naive" and packet.type is not PacketType.ALERT:
                return
            reaction = core.on_packet(packet)
            if reaction.alert is not None:
                shown[cid].append(reaction.alert.seq)
                shown_at[(cid, reaction.alert.seq)] = net.now
            if mode == "reliable":
                for reply in reaction.replies:
                    sock.sendto(reply.encode(), SERVER_ADDR)

        net.register(addr, on_data)
        if uplink is not None:
            net.set_link(addr, SERVER_ADDR, uplink)
        if i in dead_clients:
            net.set_link(addr, SERVER_ADDR, NetworkConditions(loss=1.0))
            net.set_link(SERVER_ADDR, addr, NetworkConditions(loss=1.0))

    prios = list(priorities) if priorities else [Priority.NORMAL]
    handles: list[AlertHandle] = []
    sent_at: dict[int, float] = {}
    submitted = 0

    def submit_due() -> float | None:
        """Submit every alert whose time has come; return the time of the next one."""
        nonlocal submitted
        while submitted < n_alerts and submitted * spacing <= net.now + 1e-12:
            text, prio = f"alert {submitted}", prios[submitted % len(prios)]
            if mode == "naive":
                # Fire and forget: one datagram per client, no tracking, no timers.
                seq = submitted + 1
                data = Packet(PacketType.ALERT, seq, prio, server.session, text.encode()).encode()
                for client in server.registry.snapshot():
                    net.send(SERVER_ADDR, client.addr, data)
            else:
                handle = server.send_alert(text, prio)
                handles.append(handle)
                seq = handle.seq
            sent_at[seq] = net.now
            submitted += 1
        return submitted * spacing if submitted < n_alerts else None

    def tick() -> float | None:
        next_submit = submit_due()
        next_timer = server.tick()
        times = [t for t in (next_submit, next_timer) if t is not None]
        return min(times) if times else None

    def done() -> bool:
        return submitted >= n_alerts and all(h.done for h in handles)  # naive: handles == []

    finished = net.run(tick, done, max_time=max_time)
    # Let in-flight datagrams land so the naive baseline is fully counted.
    while mode == "naive" and net.step():
        pass
    return ScenarioResult(
        mode=mode,
        n_clients=n_clients,
        n_alerts=n_alerts,
        expected_deliveries=n_alerts * n_clients,
        handles=handles,
        shown=shown,
        shown_at=shown_at,
        sent_at=sent_at,
        duplicates_ignored=sum(c.duplicates_ignored for c in cores.values()),
        finished=finished,
        duration=net.now,
        net=net.stats,
        sender=server.sender.stats,
        server=server,
    )


__all__ = ["SERVER_ADDR", "ScenarioResult", "client_addr", "run_scenario"]
