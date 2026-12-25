"""Entry point: ``python -m client.client`` (see ``--help`` for options)."""

from __future__ import annotations

import argparse
import logging
import os
import sys
import threading
from collections.abc import Mapping, Sequence

from client.alert_client import AlertClient, ClientConfig
from client.display import Colors
from protocol.shutdown import GracefulSigterm


def parse_server(value: str) -> tuple[str, int]:
    """'host:port' or just 'host' (default port 5000)."""
    host, sep, port = value.rpartition(":")
    if not sep:
        return value, 5000
    try:
        number = int(port)
    except ValueError:
        raise argparse.ArgumentTypeError(f"bad port in {value!r}") from None
    if not host or not 0 < number < 65536:
        raise argparse.ArgumentTypeError(f"expected HOST:PORT, got {value!r}")
    return host, number


def build_parser(env: Mapping[str, str]) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m client.client",
        description="UDP Alerts client: join a server and show its alerts.",
    )
    parser.add_argument(
        "--server",
        type=parse_server,
        default=parse_server(env.get("UDPALERTS_SERVER", "127.0.0.1:5000")),
        metavar="HOST:PORT",
        help="server to join (default 127.0.0.1:5000, or $UDPALERTS_SERVER)",
    )
    parser.add_argument("--heartbeat", type=float, default=2.0, help="heartbeat seconds (2)")
    parser.add_argument("--join-attempts", type=int, default=5, help="JOIN tries (5)")
    parser.add_argument("--no-sound", action="store_true", help="do not beep on HIGH alerts")
    parser.add_argument("--log-level", default=env.get("UDPALERTS_LOG_LEVEL", "INFO"))
    return parser


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    args = build_parser(os.environ if env is None else env).parse_args(argv)
    logging.basicConfig(
        level=args.log_level.upper(),
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    host, port = args.server
    try:
        config = ClientConfig(
            server_host=host,
            server_port=port,
            heartbeat_interval=args.heartbeat,
            server_timeout=max(3 * args.heartbeat, args.heartbeat + 1),
            join_attempts=args.join_attempts,
            sound=not args.no_sound,
        )
    except ValueError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2
    sigterm = GracefulSigterm()  # SIGTERM takes the same clean path as Ctrl-C
    sigterm.install()  # before any other thread exists (see protocol/shutdown.py)
    client = AlertClient(config)
    # Everything after the handler is installed sits inside this one try block. If SIGTERM (or
    # Ctrl-C) arrives at any moment, even while the "CONNECTED" line is being printed, it ends up
    # in the except clause below instead of killing the process with a traceback.
    try:
        try:
            client.start()
        except ConnectionError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(f"{Colors.GREEN}[CONNECTED]{Colors.RESET} client {client.client_id} "
              f"-> {host}:{port}. Waiting for alerts (Ctrl-C to quit)...")
        threading.Event().wait()  # sleep forever (no busy loop); receive runs in its thread
    except KeyboardInterrupt:
        sigterm.mark_handled()
        print("\n[CLIENT] leaving...")
    finally:
        sigterm.mark_handled()
        client.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
