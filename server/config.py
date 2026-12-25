"""Server configuration: built-in defaults < environment variables < command-line flags.

Nothing here is secret (the project has no credentials); the point is that host, port and every
timeout can be changed without editing code, and that a bad value stops the server at start-up
with a clear message instead of misbehaving later.
"""

from __future__ import annotations

import argparse
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from server.reliability import ReliabilityConfig


class ConfigError(ValueError):
    """A configuration value is missing, malformed or out of range."""


@dataclass(frozen=True)
class ServerConfig:
    host: str = "127.0.0.1"  # loopback by default: the protocol has no authentication
    port: int = 5000
    reliability: ReliabilityConfig = field(default_factory=ReliabilityConfig)
    client_timeout: float | None = 10.0  # evict a client silent for this long; None = never
    max_in_flight: int = 64  # alerts being retransmitted at once; the rest wait in the queue
    log_level: str = "INFO"

    def __post_init__(self) -> None:
        if not 0 <= self.port <= 65535:
            raise ConfigError(f"port must be 0-65535, got {self.port}")
        if self.max_in_flight < 1:
            raise ConfigError("max_in_flight must be >= 1")
        if self.client_timeout is not None and self.client_timeout <= 0:
            raise ConfigError("client_timeout must be > 0 (or omitted to disable)")
        r = self.reliability
        if not 0 < r.min_rto <= r.initial_rto <= r.max_rto:
            raise ConfigError("need 0 < min_rto <= initial_rto <= max_rto")
        if r.max_retries < 0:
            raise ConfigError("max_retries must be >= 0")
        if self.log_level.upper() not in {"DEBUG", "INFO", "WARNING", "ERROR"}:
            raise ConfigError(f"unknown log level {self.log_level!r}")


# (env var, attribute path, converter). The attribute path tells ``_apply`` where to put it.
_ENV = [
    ("UDPALERTS_HOST", "host", str),
    ("UDPALERTS_PORT", "port", int),
    ("UDPALERTS_INITIAL_RTO", "reliability.initial_rto", float),
    ("UDPALERTS_MIN_RTO", "reliability.min_rto", float),
    ("UDPALERTS_MAX_RTO", "reliability.max_rto", float),
    ("UDPALERTS_MAX_RETRIES", "reliability.max_retries", int),
    ("UDPALERTS_CLIENT_TIMEOUT", "client_timeout", float),
    ("UDPALERTS_MAX_IN_FLIGHT", "max_in_flight", int),
    ("UDPALERTS_LOG_LEVEL", "log_level", str),
]


_TYPE_NAMES = {int: "an integer", float: "a number", str: "text"}


def _build(overrides: Mapping[str, object]) -> ServerConfig:
    """Create a config from {attribute path: value}. Validated once, after all values are set."""
    top = {k: v for k, v in overrides.items() if not k.startswith("reliability.")}
    rel = {k.split(".", 1)[1]: v for k, v in overrides.items() if k.startswith("reliability.")}
    return ServerConfig(reliability=ReliabilityConfig(**rel), **top)


def _env_overrides(env: Mapping[str, str]) -> dict[str, object]:
    found: dict[str, object] = {}
    for var, path, convert in _ENV:
        raw = env.get(var)
        if raw is None or raw == "":
            continue
        try:
            found[path] = convert(raw)
        except ValueError:
            raise ConfigError(f"{var} must be {_TYPE_NAMES[convert]}, got {raw!r}") from None
    return found


def config_from_env(env: Mapping[str, str] | None = None) -> ServerConfig:
    return _build(_env_overrides(os.environ if env is None else env))


def build_parser(env: Mapping[str, str] | None = None) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m server.server",
        description="UDP Alerts server: reliable, priority-aware group alerts over UDP.",
        epilog="Every option can also be set with a UDPALERTS_* environment variable "
        "(see .env.example). Flags win over environment variables.",
    )
    parser.add_argument("--host", help="address to bind (default 127.0.0.1)")
    parser.add_argument("--port", type=int, help="UDP port (default 5000)")
    parser.add_argument("--initial-rto", type=float, help="first ACK timeout in seconds (0.5)")
    parser.add_argument("--min-rto", type=float, help="lowest allowed timeout in seconds (0.05)")
    parser.add_argument("--max-rto", type=float, help="highest allowed timeout in seconds (8)")
    parser.add_argument("--max-retries", type=int, help="retransmissions before giving up (6)")
    parser.add_argument("--client-timeout", type=float, help="evict clients silent this long (10)")
    parser.add_argument("--max-in-flight", type=int, help="alerts retransmitting at once (64)")
    parser.add_argument("--log-level", help="DEBUG, INFO, WARNING or ERROR (INFO)")
    return parser


_FLAGS = {
    "host": "host",
    "port": "port",
    "initial_rto": "reliability.initial_rto",
    "min_rto": "reliability.min_rto",
    "max_rto": "reliability.max_rto",
    "max_retries": "reliability.max_retries",
    "client_timeout": "client_timeout",
    "max_in_flight": "max_in_flight",
    "log_level": "log_level",
}


def parse_config(
    argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None
) -> ServerConfig:
    """Build the final config. Raises ConfigError (never a traceback) for bad values."""
    args = build_parser().parse_args(argv)
    overrides = _env_overrides(os.environ if env is None else env)
    for attr, path in _FLAGS.items():
        value = getattr(args, attr)
        if value is not None:
            overrides[path] = value
    return _build(overrides)
