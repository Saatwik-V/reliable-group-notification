"""Entry point: ``python -m server.server`` (see ``--help`` for options)."""

from __future__ import annotations

import logging
import sys
import threading
from collections.abc import Sequence

from protocol.shutdown import GracefulSigterm
from server.alert_server import AlertServer
from server.cli import ServerShell
from server.config import ConfigError, parse_config


def main(argv: Sequence[str] | None = None) -> int:
    try:
        config = parse_config(argv)
    except ConfigError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2
    logging.basicConfig(
        level=config.log_level.upper(),
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    sigterm = GracefulSigterm()  # SIGTERM takes the same clean path as Ctrl-C
    sigterm.install()  # before any other thread exists (see protocol/shutdown.py)
    server = AlertServer(config)
    try:
        server.start()
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    try:  # the handler is live from here on, so nothing below may sit outside this try
        print(f"[SERVER STARTED] {server.address[0]}:{server.address[1]}  (Ctrl-C to stop)")
        ServerShell(server).run()
        if not sys.stdin.isatty():  # no operator (daemon / pipe closed): keep serving quietly
            threading.Event().wait()
    except KeyboardInterrupt:
        sigterm.mark_handled()
        print("\n[SERVER] shutting down...")
    finally:
        sigterm.mark_handled()
        server.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
