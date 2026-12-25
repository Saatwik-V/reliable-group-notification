"""
End-to-end demo: one server and three clients on localhost, with a deliberately bad network.

Run it with ``make demo`` (or ``python -m examples.demo``). It shows, in about ten seconds:

  1. a HIGH alert reaching everyone, including a client whose link loses 40 % of its packets;
  2. the priority queue: alerts queued as LOW/NORMAL are sent most-urgent-first;
  3. selective messaging: an alert for client 2 only;
  4. retries made visible: packets lost, retransmissions sent, every alert still shown once;
  5. a client that crashes: the server retries, gives up, reports the failure, evicts it.

Everything is real UDP on 127.0.0.1 (random free port). Packet loss is injected by
``netsim.LossyUdpSocket`` (seeded, so the run is repeatable). No root, no containers.
"""

from __future__ import annotations

import argparse
import logging
import socket
import sys
import threading
import time

from client.alert_client import AlertClient, ClientConfig
from client.core import Alert
from client.display import format_alert
from netsim import LossyUdpSocket, NetworkConditions
from server.alert_server import AlertServer
from server.config import ServerConfig
from server.reliability import ReliabilityConfig

BOLD, DIM, RESET = "\033[1m", "\033[2m", "\033[0m"
_print_lock = threading.Lock()


def emit(line: str = "") -> None:
    """Print one whole line atomically (several client threads print at once)."""
    with _print_lock:
        sys.stdout.write(line + "\n")
        sys.stdout.flush()


def section(title: str) -> None:
    emit(f"\n{BOLD}== {title} =={RESET}")


def udp_socket() -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", 0))
    return sock


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="UDP Alerts end-to-end demo")
    parser.add_argument("--beep", action="store_true", help="really beep on HIGH alerts")
    parser.add_argument("--no-color", action="store_true", help="plain text (for logs)")
    parser.add_argument("--loss", type=float, default=0.3, help="loss rate of client 3's link")
    args = parser.parse_args(argv)
    global BOLD, DIM, RESET
    if args.no_color:
        BOLD = DIM = RESET = ""

    # Show the server's own reasoning (retransmissions, give-ups) but nothing noisier.
    logging.basicConfig(level=logging.WARNING, format=f"{DIM}  [log] %(name)s: %(message)s{RESET}")
    logging.getLogger("udpalerts.reliability").setLevel(logging.WARNING)

    reliability = ReliabilityConfig(initial_rto=0.15, min_rto=0.03, max_rto=0.3, max_retries=8)
    # The server's socket is wrapped too, so we can make ONE client's downlink lossy as well.
    server_sock = LossyUdpSocket(udp_socket(), NetworkConditions(), seed=7, name="server")
    server = AlertServer(
        ServerConfig(reliability=reliability, client_timeout=3.5), sock=server_sock
    )
    server.start()
    emit(f"{BOLD}UDP Alerts demo{RESET}  server on 127.0.0.1:{server.address[1]}")

    def make_client(name: str, loss: float = 0.0, seed: int = 1) -> AlertClient:
        def on_alert(alert: Alert) -> None:
            line = format_alert(alert)
            if args.no_color:
                for code in ("\033[91m", "\033[93m", "\033[96m", "\033[0m"):
                    line = line.replace(code, "")
            emit(f"    {name} shows: {line}")

        sock = udp_socket()
        if loss:
            link = NetworkConditions(loss=loss, delay_max=0.01)
            server_sock.set_link(sock.getsockname(), link, label=f"to-{name}")  # server -> client
            sock = LossyUdpSocket(sock, link, seed=seed, name=name)  # client -> server
        cfg = ClientConfig(server_port=server.address[1], heartbeat_interval=0.3,
                           server_timeout=1.0, join_attempts=12, join_first_wait=0.1,
                           sound=args.beep)
        return AlertClient(cfg, sock=sock, on_alert=on_alert).start()

    clients = [make_client("client-1"), make_client("client-2"),
               make_client("client-3 (lossy)", loss=args.loss)]
    emit(f"3 clients joined (ids {[c.client_id for c in clients]}); "
          f"client 3's link drops {args.loss:.0%} of its packets.")

    section("1. HIGH alert to everyone")
    handle = server.send_alert("Fire drill: leave the building", "HIGH")
    handle.wait(10)
    emit(f"  -> {handle.summary()}")

    section("2. Priority queue: queued LOW/NORMAL go out most urgent first")
    for text, prio in [("Lunch menu updated", "LOW"), ("Room 204 moved to 305", "NORMAL"),
                       ("Parking survey", "LOW"), ("Exam timetable published", "NORMAL")]:
        server.queue_alert(text, prio)
    emit(f"  queued 4 alerts (depth {len(server.queue)}), now sending a HIGH one too...")
    server.queue_alert("Gas leak in lab block", "HIGH")  # HIGH skips the queue
    handles = server.drain_queue(timeout=10)
    for h in handles:
        h.wait(10)
    emit("  queue drained in priority order: " + ", ".join(h.priority.name for h in handles))

    section("3. Selective messaging: only client 2")
    handle = server.send_alert("Your lab slot is now 4pm", "NORMAL", client_ids=[2])
    handle.wait(10)
    emit(f"  -> {handle.summary()}")

    section("4. Retries on a lossy link (client 3)")
    before = vars(server.sender.stats).copy()
    batch = [server.send_alert(f"Bulletin #{i}", "NORMAL") for i in range(1, 6)]
    for h in batch:
        h.wait(15)
    after = vars(server.sender.stats)
    emit(f"  5 alerts x 3 clients = 15 deliveries: "
          f"{after['deliveries_ok'] - before['deliveries_ok']} acknowledged, "
          f"{after['retransmissions'] - before['retransmissions']} retransmissions needed, "
          f"{after['deliveries_failed'] - before['deliveries_failed']} failed")
    time.sleep(0.3)  # clients record an alert just after ACKing it
    shown3 = [a.text for a in clients[2].alerts if a.text.startswith("Bulletin")]
    repeated = len(shown3) - len(set(shown3))
    emit(f"  client 3 displayed {len(shown3)} of 5 bulletins; shown more than once: {repeated} "
         f"(duplicate copies it received and ignored: {clients[2].core.duplicates_ignored})")

    section("5. A client crashes")
    clients[1].abort()  # simulate a crash: no LEAVE message, heartbeats just stop
    handle = server.send_alert("Is anyone there?", "NORMAL")
    handle.wait(15)
    emit(f"  -> {handle.summary()}")
    time.sleep(2.5)  # so the heartbeat timeout (3.5 s) has passed
    emit(f"  clients still registered: {[c.id for c in server.registry.snapshot()]} "
          f"(evicted: {server.stats.clients_evicted})")

    section("Summary")
    s = server.sender.stats
    emit(f"  alerts sent {s.alerts_submitted}, first transmissions {s.first_transmissions}, "
          f"retransmissions {s.retransmissions}, ACKs {s.acks_received}, "
          f"delivered {s.deliveries_ok}, failed {s.deliveries_failed}")

    for client in clients:
        client.stop()
    server.stop()
    server_sock.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
