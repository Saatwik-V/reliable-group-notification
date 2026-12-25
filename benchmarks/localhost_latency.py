"""
Benchmark 2: what does the reliability layer cost on a perfect network? (real sockets, wall clock)

On localhost nothing is ever lost, so this measures pure overhead: how long from "server sends an
alert" until the LAST of N clients has it on screen, for

* ``udp-naive``  fire-and-forget UDP: one ``sendto`` per client, no ACKs, no packet header;
* ``udp-alerts`` this project over real UDP sockets (header + CRC, ACKs, timers);
* ``tcp``        one TCP connection per client (the kernel provides reliability).

TCP is only measured here, at 0 % loss: injecting loss into the kernel's TCP needs root-only tools
(``tc netem``), which this project deliberately does not require. Do not read this table as
"TCP vs UDP Alerts under loss" - the loss comparison is ``benchmarks/loss_sweep.py``.

It also repeats the original project's stress scenario (15 clients x 20 alerts) through the new
server and reports total ACKs.

Wall-clock numbers depend on the machine; the raw samples are saved so you can re-plot them.

Run:  python -m benchmarks.localhost_latency
"""

from __future__ import annotations

import argparse
import json
import logging
import platform
import socket
import statistics
import sys
import threading
import time
from pathlib import Path

from client.alert_client import AlertClient, ClientConfig
from protocol.packet_format import MAX_PAYLOAD
from server.alert_server import AlertServer
from server.config import ServerConfig

OUT = Path(__file__).resolve().parent.parent / "docs" / "results"
PAYLOAD = b"Fire drill at 3pm, assemble at the north gate"


def stats_ms(samples_s: list[float]) -> dict:
    ms = sorted(s * 1000 for s in samples_s)
    return {
        "n": len(ms),
        "median_ms": round(statistics.median(ms), 3),
        "mean_ms": round(statistics.fmean(ms), 3),
        "p95_ms": round(ms[min(len(ms) - 1, int(0.95 * len(ms)))], 3),
        "max_ms": round(ms[-1], 3),
    }


def bench_udp_naive(n_clients: int, n_alerts: int) -> list[float]:
    server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    server.bind(("127.0.0.1", 0))
    clients = []
    for _ in range(n_clients):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.bind(("127.0.0.1", 0))
        s.settimeout(2.0)
        clients.append(s)
    samples = []
    for _ in range(n_alerts):
        t0 = time.perf_counter()
        for c in clients:
            server.sendto(PAYLOAD, c.getsockname())
        for c in clients:
            c.recvfrom(2048)
        samples.append(time.perf_counter() - t0)
    for s in [server, *clients]:
        s.close()
    return samples


def bench_tcp(n_clients: int, n_alerts: int) -> list[float]:
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    clients, conns = [], []
    for _ in range(n_clients):
        c = socket.create_connection(listener.getsockname())
        conn, _ = listener.accept()
        for s in (c, conn):
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        clients.append(c)
        conns.append(conn)
    samples = []
    for _ in range(n_alerts):
        t0 = time.perf_counter()
        for conn in conns:
            conn.sendall(PAYLOAD)
        for c in clients:
            c.recv(2048)
        samples.append(time.perf_counter() - t0)
    for s in [listener, *clients, *conns]:
        s.close()
    return samples


def bench_udp_alerts(n_clients: int, n_alerts: int) -> tuple[list[float], dict]:
    """Alert-to-last-display latency, one alert at a time, using the real server and clients."""
    seen: dict[int, float] = {}
    lock = threading.Lock()
    counts: dict[int, int] = {}
    done = threading.Event()
    server = AlertServer(ServerConfig(port=0, client_timeout=None)).start()
    clients = []
    try:
        for _ in range(n_clients):
            cfg = ClientConfig(server_port=server.address[1], sound=False)

            def on_alert(alert, counts=counts):
                with lock:
                    counts[alert.seq] = counts.get(alert.seq, 0) + 1
                    if counts[alert.seq] == n_clients:
                        seen[alert.seq] = time.perf_counter()
                        done.set()

            clients.append(AlertClient(cfg, on_alert=on_alert).start())
        samples = []
        for _ in range(n_alerts):
            done.clear()
            t0 = time.perf_counter()
            handle = server.send_alert(PAYLOAD.decode())
            if not done.wait(5):
                raise RuntimeError("alert not displayed on every client within 5 s")
            samples.append(seen[handle.seq] - t0)
            handle.wait(5)  # let ACKs settle so alerts do not overlap
        return samples, vars(server.sender.stats).copy()
    finally:
        for c in clients:
            c.stop()
        server.stop()


def stress(n_clients: int = 15, n_alerts: int = 20) -> dict:
    """The original project's stress scenario, through the new server (real sockets)."""
    server = AlertServer(ServerConfig(port=0, client_timeout=None)).start()
    clients = []
    try:
        for _ in range(n_clients):
            cfg = ClientConfig(server_port=server.address[1], sound=False)
            clients.append(AlertClient(cfg, on_alert=lambda a: None).start())
        t0 = time.perf_counter()
        handles = [server.send_alert(f"stress {i}") for i in range(n_alerts)]  # all at once
        finished = all(h.wait(30) for h in handles)
        elapsed = time.perf_counter() - t0
        return {
            "clients": n_clients,
            "alerts": n_alerts,
            "all_finished": finished,
            "deliveries_ok": sum(len(h.delivered_ids) for h in handles),
            "deliveries_expected": n_clients * n_alerts,
            "acks_received": server.sender.stats.acks_received,
            "retransmissions": server.sender.stats.retransmissions,
            "elapsed_s": round(elapsed, 4),
        }
    finally:
        for c in clients:
            c.stop()
        server.stop()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--clients", type=int, default=5)
    parser.add_argument("--alerts", type=int, default=200)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    logging.disable(logging.CRITICAL)
    args.out.mkdir(parents=True, exist_ok=True)
    assert len(PAYLOAD) < MAX_PAYLOAD

    udp_alerts_samples, sender_stats = bench_udp_alerts(args.clients, args.alerts)
    results = {
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "machine": platform.machine(),
            "date": time.strftime("%Y-%m-%d"),
        },
        "setup": {"clients": args.clients, "alerts": args.alerts, "payload_bytes": len(PAYLOAD)},
        "udp-naive": stats_ms(bench_udp_naive(args.clients, args.alerts)),
        "udp-alerts": stats_ms(udp_alerts_samples),
        "tcp": stats_ms(bench_tcp(args.clients, args.alerts)),
        "udp-alerts-sender-stats": sender_stats,
        "stress": stress(),
        "raw_samples_s": {"udp-alerts": [round(x, 6) for x in udp_alerts_samples]},
    }
    path = args.out / "localhost_latency.json"
    path.write_text(json.dumps(results, indent=2) + "\n")
    print(f"{'variant':12} {'median ms':>10} {'mean ms':>9} {'p95 ms':>8} {'max ms':>8}")
    for name in ("udp-naive", "udp-alerts", "tcp"):
        r = results[name]
        print(f"{name:12} {r['median_ms']:10.3f} {r['mean_ms']:9.3f} {r['p95_ms']:8.3f} "
              f"{r['max_ms']:8.3f}")
    print("stress:", results["stress"])
    print(f"saved {path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
