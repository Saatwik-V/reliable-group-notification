"""Driver for the browser demo.

It runs the project's own code, unchanged (protocol/, server/, client/ and netsim/ are copied
into the page as they are), through ``netsim.scenario.run_scenario``, and records every
datagram on the simulated wire so the page can draw it. Nothing here re-implements the
protocol: the retransmission timers, the ACK handling and the duplicate suppression you see
in the browser are the ones in ``server/reliability.py`` and ``client/core.py``.

The same file runs under CPython (tests/pyodide-matches-cpython.mjs compares the two).
"""

from __future__ import annotations

import json
import logging
import secrets
import statistics

import netsim.scenario as scenario
from client.core import ClientCore
from client.dedupe import DedupeWindow
from netsim.conditions import NetworkConditions
from netsim.virtual import SimulatedNetwork
from protocol.packet_format import HEADER_SIZE, PacketType, try_decode
from server.reliability import DeliveryState, ReliabilityConfig

# The sender logs every give-up as a warning; the page shows them itself.
logging.getLogger("udpalerts").setLevel(logging.CRITICAL)


class _Counter:
    """Like itertools.count(), but remembers the last number it handed out."""

    def __init__(self) -> None:
        self.last = -1

    def __iter__(self):
        return self

    def __next__(self) -> int:
        self.last += 1
        return self.last


class TracingNetwork(SimulatedNetwork):
    """The project's SimulatedNetwork, plus a log of what happened to every datagram."""

    current: TracingNetwork | None = None
    receiving = None  # address of the node whose handler is running right now

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._counter = _Counter()
        self.wire: list[tuple] = []
        TracingNetwork.current = self

    def register(self, addr, handler) -> None:
        def wrapped(src, data, _handler=handler, _addr=addr):
            TracingNetwork.receiving = _addr
            _handler(src, data)

        super().register(addr, wrapped)

    def send(self, src, dst, data) -> None:
        before, lost_before = self._counter.last, self.stats.lost
        super().send(src, dst, data)
        # The events this call queued are exactly those numbered after `before`.
        arrivals = sorted(e.time for e in self._events if e.order > before)
        self.wire.append((self.now, src, dst, data, self.stats.lost > lost_before, arrivals))


def _client_index(addr) -> int:
    return addr[1] - 6000


def _reliability(p: dict) -> ReliabilityConfig:
    return ReliabilityConfig(
        initial_rto=p.get("initial_rto", 0.5),
        max_retries=p.get("max_retries", 6),
        adaptive_rto=p.get("adaptive_rto", True),
    )


def _run(mode: str, p: dict) -> dict:
    """One scenario. The project's code is only observed, never edited, with one disclosed
    exception: ``dedupe_off`` swaps ``DedupeWindow.add`` for a function that always says "new"."""
    scenario.SimulatedNetwork = TracingNetwork
    conditions = NetworkConditions(
        loss=p["loss"],
        duplicate=p.get("duplicate", 0.0),
        delay_min=p["delay_min"],
        delay_max=p["delay_max"],
    )
    dead = [p["clients"] - 1] if p.get("crash") else []

    shows: list[
        tuple
    ] = []  # (virtual time, client index, seq): every time a client displays an alert
    real_on_packet, real_add = ClientCore.on_packet, DedupeWindow.add
    real_randbits = secrets.randbits

    def observed_on_packet(self, packet):
        reaction = real_on_packet(self, packet)
        if reaction.alert is not None:
            net = TracingNetwork.current
            shows.append((net.now, _client_index(TracingNetwork.receiving), reaction.alert.seq))
        return reaction

    ClientCore.on_packet = observed_on_packet
    # The server picks a random session id; fix it per seed so a run is exactly repeatable.
    secrets.randbits = lambda bits: (0xA1E27000 + p["seed"]) & ((1 << bits) - 1)
    if p.get("dedupe_off"):
        DedupeWindow.add = lambda self, seq: True
    try:
        result = scenario.run_scenario(
            n_clients=p["clients"],
            n_alerts=p["alerts"],
            conditions=conditions,
            seed=p["seed"],
            mode=mode,
            reliability=_reliability(p),
            spacing=p["spacing"],
            dead_clients=dead,
        )
    finally:
        ClientCore.on_packet, DedupeWindow.add = real_on_packet, real_add
        secrets.randbits = real_randbits
    net = TracingNetwork.current
    id_to_index = {c.id: _client_index(c.addr) for c in result.server.registry.snapshot()}

    packets, sends = [], {}
    for t, src, dst, data, lost, arrivals in net.wire:
        packet = try_decode(data)
        if packet is None:
            continue
        to_client = dst[1] >= 6000
        client = _client_index(dst if to_client else src)
        if packet.type is PacketType.ALERT:
            kind = "alert"
        elif packet.type is PacketType.ACK:
            kind = "ack"
        else:
            continue
        retry, since = False, None
        if kind == "alert":
            key = (client, packet.seq)
            retry = key in sends
            since = round(t - sends[key][-1], 4) if retry else None
            sends.setdefault(key, []).append(t)
        packets.append(
            {
                "t": round(t, 4),
                "client": client,
                "dir": "down" if to_client else "up",
                "kind": kind,
                "seq": packet.seq,
                "retry": retry,
                "send_no": len(sends[(client, packet.seq)]) if kind == "alert" else None,
                "since_prev": since,
                "lost": lost,
                "arrive": [round(a, 4) for a in arrivals],
                # what the project's own decoder read out of the real bytes
                "hex": data.hex(),
                "header_bytes": HEADER_SIZE,
                "type": packet.type.name,
                "priority": packet.priority.name,
                "session": packet.session,
                "text": packet.text if kind == "alert" else "",
                "crc_ok": True,
            }
        )

    first_seen, shown = {}, []
    for t, client, seq in shows:
        repeat = (client, seq) in first_seen
        first_seen.setdefault((client, seq), t)
        shown.append({"t": round(t, 4), "client": client, "seq": seq, "repeat": repeat})
    gave_up = []
    for h in result.handles:
        for cid, d in h.deliveries.items():
            if d.state is DeliveryState.FAILED:
                gave_up.append(
                    {"t": round(d.finished_at or 0.0, 4), "client": id_to_index[cid], "seq": h.seq}
                )
    lat = [t - result.sent_at[seq] for (_, seq), t in first_seen.items()]
    return {
        "mode": mode,
        "packets": packets,
        "shown": shown,
        "gave_up": sorted(gave_up, key=lambda g: g["t"]),
        "sent_at": {str(k): round(v, 4) for k, v in result.sent_at.items()},
        "stats": {
            "expected": result.expected_deliveries,
            "displayed": len(first_seen),
            "repeat_shows": len(shows) - len(first_seen),
            "rate": len(first_seen) / result.expected_deliveries
            if result.expected_deliveries
            else 1.0,
            "datagrams": result.net.sent,
            "lost": result.net.lost,
            "duplicated": result.net.duplicated,
            "retransmissions": result.sender.retransmissions if mode == "reliable" else 0,
            "duplicates_ignored": result.duplicates_ignored,
            "reported_failed": len(gave_up),
            "latency_mean": statistics.fmean(lat) if lat else None,
            "duration": round(result.duration, 4),
        },
    }


def simulate(params_json: str) -> str:
    """Both variants on the same random network. Returns JSON for the page."""
    p = json.loads(params_json)
    return json.dumps({"naive": _run("naive", p), "reliable": _run("reliable", p), "params": p})


def sweep(params_json: str) -> str:
    """Delivery rate versus loss, averaged over several seeds."""
    p = json.loads(params_json)
    rows = []
    for loss in p["losses"]:
        row = {"loss": loss}
        for mode in ("naive", "reliable"):
            rates, lats = [], []
            for seed in range(p["seeds"]):
                result = scenario.run_scenario(
                    n_clients=p["clients"],
                    n_alerts=p["alerts"],
                    conditions=NetworkConditions(
                        loss=loss, delay_min=p["delay_min"], delay_max=p["delay_max"]
                    ),
                    seed=seed,
                    mode=mode,
                    spacing=p["spacing"],
                )
                rates.append(result.delivery_rate)
                lats.extend(result.display_latencies)
            row[mode] = statistics.fmean(rates)
            row[mode + "_latency"] = statistics.fmean(lats) if lats else None
        rows.append(row)
    return json.dumps(rows)


def run_code(code: str) -> str:
    """The page's Python console: run what the visitor typed against the loaded project code."""
    import contextlib
    import io
    import traceback

    out = io.StringIO()
    error = ""
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            exec(compile(code, "<console>", "exec"), {"__name__": "__console__"})  # noqa: S102
        except BaseException:  # noqa: BLE001 - show the visitor whatever went wrong
            error = traceback.format_exc(limit=-3)
    return json.dumps({"out": out.getvalue()[-6000:], "error": error})
