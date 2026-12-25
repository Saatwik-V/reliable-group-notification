"""
The UDP Alerts client: joins a server, shows alerts, ACKs them, and stays alive.

Protocol behaviour lives in :class:`client.core.ClientCore`; this class adds the socket, the receive
thread and a heartbeat thread:

* JOIN is retried with back-off until the server answers (the original sent it once).
* Every ``heartbeat_interval`` seconds a HEARTBEAT tells the server we are alive. If the server
  stays silent for ``server_timeout`` seconds, or answers that it does not know us, the client
  sends JOIN again, so a server restart or an eviction heals itself.
* The receive loop survives bad packets and handler errors (the original died on the first one).
"""

from __future__ import annotations

import logging
import socket
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from client.core import Alert, ClientCore
from client.display import show_alert
from protocol.packet_format import RECV_BUFFER, Packet, PacketType, try_decode

log = logging.getLogger("udpalerts.client")

Address = tuple[str, int]


@dataclass(frozen=True)
class ClientConfig:
    server_host: str = "127.0.0.1"
    server_port: int = 5000
    heartbeat_interval: float = 2.0
    server_timeout: float = 6.0  # silent this long => assume the server is gone and re-JOIN
    join_attempts: int = 5
    join_first_wait: float = 0.5  # doubles each attempt, capped at 4 s
    sound: bool = True

    def __post_init__(self) -> None:
        if self.heartbeat_interval <= 0 or self.server_timeout <= self.heartbeat_interval:
            raise ValueError("need 0 < heartbeat_interval < server_timeout")
        if self.join_attempts < 1:
            raise ValueError("join_attempts must be >= 1")


class AlertClient:
    def __init__(
        self,
        config: ClientConfig | None = None,
        sock=None,
        on_alert: Callable[[Alert], None] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.config = config or ClientConfig()
        self.server_addr: Address = (self.config.server_host, self.config.server_port)
        self.core = ClientCore()
        self._sock = sock
        self._owns_socket = sock is None
        self._on_alert = on_alert or (lambda a: show_alert(a, self.config.sound))
        self._clock = clock
        self._stop = threading.Event()
        self._joined = threading.Event()
        self._threads: list[threading.Thread] = []
        self._last_heard = clock()
        self._hb_counter = 0
        self.alerts: list[Alert] = []  # everything shown (handy for tests and scripts)

    # -- lifecycle --------------------------------------------------------------------------
    def start(self, wait_for_join: bool = True) -> AlertClient:
        if self._threads:
            raise RuntimeError("client already started")
        if self._sock is None:
            self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self._sock.bind(("", 0))
        self._sock.settimeout(0.2)
        self._stop.clear()
        for name, target in (("recv", self._recv_loop), ("heartbeat", self._heartbeat_loop)):
            thread = threading.Thread(target=target, name=f"udpalerts-client-{name}", daemon=True)
            thread.start()
            self._threads.append(thread)
        if wait_for_join and not self.join():
            self.stop()
            raise ConnectionError(
                f"no answer from server {self.server_addr[0]}:{self.server_addr[1]} "
                f"after {self.config.join_attempts} JOIN attempts. Is it running?"
            )
        return self

    def join(self) -> bool:
        """Send JOIN with exponential back-off until JOIN_ACK arrives. True on success."""
        wait = self.config.join_first_wait
        for attempt in range(1, self.config.join_attempts + 1):
            log.info("JOIN attempt %d/%d", attempt, self.config.join_attempts)
            self._send(self.core.join_packet())
            if self._joined.wait(wait):
                return True
            wait = min(wait * 2, 4.0)
        return self._joined.is_set()

    def stop(self) -> None:
        """Graceful shutdown: tell the server we are leaving, stop threads, close the socket."""
        if self._sock is not None and self._joined.is_set():
            self._send(self.core.leave_packet())
        self._stop.set()
        for thread in self._threads:
            thread.join(timeout=2.0)
        self._threads.clear()
        if self._sock is not None and self._owns_socket:
            self._sock.close()
            self._sock = None

    def abort(self) -> None:
        """Stop abruptly WITHOUT telling the server (simulates a crash or a pulled cable).

        The server finds out only because heartbeats stop. Used by tests and the demo.
        """
        self._stop.set()
        for thread in self._threads:
            thread.join(timeout=2.0)
        self._threads.clear()
        if self._sock is not None and self._owns_socket:
            self._sock.close()
            self._sock = None

    def __enter__(self) -> AlertClient:
        return self.start()

    def __exit__(self, *exc) -> None:
        self.stop()

    @property
    def address(self) -> Address:
        return self._sock.getsockname()

    @property
    def client_id(self) -> int | None:
        return self.core.client_id

    # -- internals --------------------------------------------------------------------------
    def _send(self, packet: Packet) -> None:
        try:
            self._sock.sendto(packet.encode(), self.server_addr)
        except OSError as exc:
            log.warning("send failed: %s", exc)

    def handle_datagram(self, data: bytes, src: Address) -> None:
        """Process one received datagram (also used directly by tests). Never raises."""
        try:
            packet = try_decode(data)
            if packet is None:
                log.debug("dropped malformed datagram from %s", src)
                return
            if src != self.server_addr:
                log.debug("ignored datagram from unexpected sender %s", src)
                return
            self._last_heard = self._clock()
            reaction = self.core.on_packet(packet)
            for reply in reaction.replies:  # ACK first, display second: keeps the RTT honest
                self._send(reply)
            if packet.type is PacketType.JOIN_ACK:
                if not self._joined.is_set():
                    log.info("joined server as client %s", reaction.joined_as)
                self._joined.set()
            if reaction.server_restarted:
                log.info("server restarted (new session): duplicate memory reset")
            if reaction.need_rejoin:
                log.info("server does not know us: re-joining")
                self._send(self.core.join_packet())
            if reaction.alert is not None:
                self.alerts.append(reaction.alert)
                self._on_alert(reaction.alert)
        except Exception:
            log.exception("error while handling a datagram")

    def _recv_loop(self) -> None:
        while not self._stop.is_set():
            try:
                data, src = self._sock.recvfrom(RECV_BUFFER)
            except TimeoutError:
                continue
            except OSError:
                if self._stop.is_set():
                    break
                log.exception("receive error")
                self._stop.wait(0.05)
                continue
            self.handle_datagram(data, src)

    def _heartbeat_loop(self) -> None:
        while not self._stop.wait(self.config.heartbeat_interval):
            if not self._joined.is_set():
                continue  # join() is still negotiating
            silent_for = self._clock() - self._last_heard
            if silent_for > self.config.server_timeout:
                log.warning("server silent for %.1fs: trying to re-join", silent_for)
                self._send(self.core.join_packet())
            self._hb_counter += 1
            self._send(self.core.heartbeat_packet(self._hb_counter))
