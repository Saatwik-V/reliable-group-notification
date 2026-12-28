"""
Benchmark 2: the real server and clients over real UDP sockets, with loss from the kernel.

The loss is not simulated here. Run this while the loopback interface has a ``tc netem`` loss
rule (``tools/real-loss-ci.sh`` sets one up on a CI runner, needs root). It sends the same alerts
two ways over that link and counts what each client actually received:

* plain UDP: one datagram per client per alert, never repeated;
* UDP Alerts: the real AlertServer and AlertClient with their normal ACK/retry code.

The kernel rule drops packets in both directions (alerts and ACKs). This script cannot tell what
rate is configured, so the caller passes ``--loss`` only to label the output.

Run:  python -m benchmarks.real_loss --loss 0.3          (prints one JSON line)
"""

from __future__ import annotations

import argparse
import json
import logging
import socket
import time

from client.alert_client import AlertClient, ClientConfig
from server.alert_server import AlertServer
from server.config import ServerConfig
from server.reliability import ReliabilityConfig

LOCALHOST = "127.0.0.1"
RELIABILITY = ReliabilityConfig(initial_rto=0.1, min_rto=0.02, max_rto=0.8, max_retries=6)


def plain_udp(n_clients: int, n_alerts: int) -> dict:
    receivers = []
    for _ in range(n_clients):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind((LOCALHOST, 0))
        sock.settimeout(0.05)
        receivers.append(sock)
    sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        for i in range(n_alerts):
            for sock in receivers:
                sender.sendto(f"alert {i}".encode(), sock.getsockname())
            time.sleep(0.005)
        time.sleep(0.2)
        got = 0
        for sock in receivers:
            seen = set()
            while True:
                try:
                    seen.add(sock.recvfrom(256)[0])
                except TimeoutError:
                    break
            got += len(seen)
    finally:
        sender.close()
        for sock in receivers:
            sock.close()
    return {"shown": got, "expected": n_clients * n_alerts, "datagrams": n_clients * n_alerts}


def reliable(n_clients: int, n_alerts: int) -> dict:
    logging.getLogger("udpalerts").setLevel(logging.CRITICAL)
    server = AlertServer(ServerConfig(port=0, reliability=RELIABILITY, client_timeout=None))
    server.start()
    clients = []
    started = time.monotonic()
    try:
        for _ in range(n_clients):
            cfg = ClientConfig(
                server_host=LOCALHOST,
                server_port=server.address[1],
                heartbeat_interval=0.5,
                server_timeout=30.0,
                join_attempts=40,
                join_first_wait=0.1,
                sound=False,
            )
            clients.append(AlertClient(cfg, on_alert=lambda alert: None).start())
        handles = []
        for i in range(n_alerts):
            handles.append(server.send_alert(f"alert {i}", "NORMAL"))
            time.sleep(0.005)
        for handle in handles:
            handle.wait(30)
        time.sleep(0.3)
        shown = sum(len({a.text for a in c.alerts}) for c in clients)
        duplicates = sum(len(c.alerts) - len({a.text for a in c.alerts}) for c in clients)
        stats = server.sender.stats
        return {
            "shown": shown,
            "expected": n_clients * n_alerts,
            "retransmissions": stats.retransmissions,
            "duplicate_shows": duplicates,
            "seconds": round(time.monotonic() - started, 2),
        }
    finally:
        for c in clients:
            c.stop()
        server.stop()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--loss", type=float, required=True, help="label only (0.3 = 30%%)")
    parser.add_argument("--clients", type=int, default=4)
    parser.add_argument("--alerts", type=int, default=30)
    parser.add_argument("--runs", type=int, default=1, help="independent repeats, summed")
    args = parser.parse_args()
    plain_runs = [plain_udp(args.clients, args.alerts) for _ in range(args.runs)]
    reliable_runs = [reliable(args.clients, args.alerts) for _ in range(args.runs)]
    row = {
        "loss": args.loss,
        "runs": args.runs,
        "expected": sum(r["expected"] for r in plain_runs),
        "plain_shown": sum(r["shown"] for r in plain_runs),
        "reliable_shown": sum(r["shown"] for r in reliable_runs),
        "reliable_retransmissions": sum(r["retransmissions"] for r in reliable_runs),
        "reliable_duplicate_shows": sum(r["duplicate_shows"] for r in reliable_runs),
        "reliable_seconds_max": max(r["seconds"] for r in reliable_runs),
    }
    print(json.dumps(row))


if __name__ == "__main__":
    main()
