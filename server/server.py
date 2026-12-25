"""Entry point: ``python -m server.server`` (see ``--help`` for options)."""

from __future__ import annotations

import logging
import signal
import sys
import threading
from collections.abc import Sequence

from server.alert_server import AlertServer
from server.cli import ServerShell
from server.config import ConfigError, parse_config


def _interrupt(signum, frame):  # SIGTERM -> same clean path as Ctrl-C
    raise KeyboardInterrupt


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
    server = AlertServer(config)
    try:
        server.start()
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    signal.signal(signal.SIGTERM, _interrupt)
    print(f"[SERVER STARTED] {server.address[0]}:{server.address[1]}  (Ctrl-C to stop)")
    try:
        ServerShell(server).run()
        if not sys.stdin.isatty():  # no operator (daemon / pipe closed): keep serving quietly
            threading.Event().wait()
    except KeyboardInterrupt:
        print("\n[SERVER] shutting down...")
    finally:
        server.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
