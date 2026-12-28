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
import statistics

import netsim.scenario as scenario
from netsim.conditions import NetworkConditions
from netsim.virtual import SimulatedNetwork
from protocol.packet_format import PacketType, try_decode
from server.reliability import DeliveryState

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

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._counter = _Counter()
        self.wire: list[tuple] = []
        TracingNetwork.current = self

    def send(self, src, dst, data) -> None:
        before, lost_before = self._counter.last, self.stats.lost
        super().send(src, dst, data)
        # The events this call queued are exactly those numbered after `before`.
        arrivals = sorted(e.time for e in self._events if e.order > before)
        self.wire.append((self.now, src, dst, data, self.stats.lost > lost_before, arrivals))


def _client_index(addr) -> int:
    return addr[1] - 6000


def _run(mode: str, p: dict) -> dict:
    scenario.SimulatedNetwork = TracingNetwork
    conditions = NetworkConditions(
        loss=p["loss"], delay_min=p["delay_min"], delay_max=p["delay_max"]
    )
    dead = [p["clients"] - 1] if p.get("crash") else []
    result = scenario.run_scenario(
        n_clients=p["clients"],
        n_alerts=p["alerts"],
        conditions=conditions,
        seed=p["seed"],
        mode=mode,
        spacing=p["spacing"],
        dead_clients=dead,
    )
    net = TracingNetwork.current
    id_to_index = {c.id: _client_index(c.addr) for c in result.server.registry.snapshot()}

    packets, seen = [], set()
    for t, src, dst, data, lost, arrivals in net.wire:
        packet = try_decode(data)
        if packet is None:
            continue
        to_client = dst[1] >= 6000
        client = _client_index(dst if to_client else src)
        kind = (
            "alert"
            if packet.type is PacketType.ALERT
            else "ack"
            if packet.type is PacketType.ACK
            else None
        )
        if kind is None:
            continue
        retry = False
        if kind == "alert":
            key = (client, packet.seq)
            retry = key in seen
            seen.add(key)
        packets.append(
            {
                "t": round(t, 4),
                "client": client,
                "dir": "down" if to_client else "up",
                "kind": kind,
                "seq": packet.seq,
                "retry": retry,
                "lost": lost,
                "arrive": [round(a, 4) for a in arrivals],
            }
        )

    shown = [
        {"t": round(t, 4), "client": id_to_index[cid], "seq": seq}
        for (cid, seq), t in sorted(result.shown_at.items(), key=lambda kv: kv[1])
    ]
    gave_up = []
    for h in result.handles:
        for cid, d in h.deliveries.items():
            if d.state is DeliveryState.FAILED:
                gave_up.append(
                    {"t": round(d.finished_at or 0.0, 4), "client": id_to_index[cid], "seq": h.seq}
                )
    lat = result.display_latencies
    return {
        "mode": mode,
        "packets": packets,
        "shown": shown,
        "gave_up": sorted(gave_up, key=lambda g: g["t"]),
        "sent_at": {str(k): round(v, 4) for k, v in result.sent_at.items()},
        "stats": {
            "expected": result.expected_deliveries,
            "displayed": result.displayed_deliveries,
            "rate": result.delivery_rate,
            "datagrams": result.net.sent,
            "lost": result.net.lost,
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
