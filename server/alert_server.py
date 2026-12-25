"""
The UDP Alerts server.

``AlertServer`` ties the pieces together: it owns the client registry, the priority queue and the
reliable sender, reads datagrams, and runs two background threads:

* the **receive thread** blocks on the socket and passes every datagram to ``handle_datagram``;
* the **timer thread** wakes at the sender's next retransmission deadline (or when a new alert is
  submitted) and calls ``tick``; it also evicts clients that stopped sending heartbeats.

Everything interesting happens in ``handle_datagram`` and ``tick``. Neither touches a thread or the
real clock directly, so the simulator can drive an ``AlertServer`` in virtual time (see
``netsim.scenario``) without ever calling ``start()``.

Typical use::

    with AlertServer(ServerConfig(port=0)) as server:
        handle = server.send_alert("Fire drill at 3pm", "HIGH")
        handle.wait(5)
"""

from __future__ import annotations

import logging
import secrets
import socket
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from protocol.packet_format import (
    RECV_BUFFER,
    Packet,
    PacketType,
    Priority,
    decode_sack,
    try_decode,
)
from server.client_manager import Address, ClientInfo, ClientRegistry
from server.config import ServerConfig
from server.priority_queue import AlertQueue, PutResult
from server.reliability import AlertHandle, ReliableSender

log = logging.getLogger("udpalerts.server")


@dataclass
class ServerStats:
    datagrams_received: int = 0
    malformed: int = 0  # failed the format/CRC checks and were dropped
    stale_acks: int = 0  # ACKs for a previous server session
    unknown_sender: int = 0  # ACK/heartbeat from an address that never joined
    clients_evicted: int = 0
    handler_errors: int = 0


@dataclass(frozen=True)
class QueueOutcome:
    """What ``queue_alert`` did: sent a HIGH alert at once, or put the alert in the queue."""

    handle: AlertHandle | None = None
    queued: PutResult | None = None


class AlertServer:
    def __init__(
        self,
        config: ServerConfig | None = None,
        sock=None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.config = config or ServerConfig()
        self._clock = clock
        self._sock = sock
        self._owns_socket = sock is None
        # A random session id lets clients notice a restart (see ClientCore).
        self.session = secrets.randbits(32) or 1
        self.registry = ClientRegistry(clock, rtt_factory=self.config.reliability.new_estimator)
        self.queue = AlertQueue(clock=clock)
        self.sender = ReliableSender(
            self.config.reliability, self._send, clock, self.session, self._on_delivery_failed
        )
        self.stats = ServerStats()
        self._stop = threading.Event()
        self._wakeup = threading.Event()
        self._threads: list[threading.Thread] = []
        self._next_sweep = 0.0

    # ---------------------------------------------------------------------------------------
    # Lifecycle
    # ---------------------------------------------------------------------------------------
    def start(self) -> AlertServer:
        """Bind the socket (if we own it) and start the receive and timer threads."""
        if self._threads:
            raise RuntimeError("server already started")
        if self._sock is None:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                sock.bind((self.config.host, self.config.port))
            except OSError as exc:
                sock.close()
                raise OSError(
                    f"cannot bind UDP {self.config.host}:{self.config.port}: {exc.strerror or exc}"
                ) from exc
            self._sock = sock
        self._sock.settimeout(0.1)  # so the receive loop notices stop() promptly
        self._stop.clear()
        for name, target in (("recv", self._recv_loop), ("timer", self._timer_loop)):
            thread = threading.Thread(target=target, name=f"udpalerts-{name}", daemon=True)
            thread.start()
            self._threads.append(thread)
        log.info("server listening on %s:%d (session %08x)", *self.address, self.session)
        return self

    def stop(self) -> None:
        """Graceful shutdown: stop the threads, then close the socket. Safe to call twice."""
        self._stop.set()
        self._wakeup.set()
        for thread in self._threads:
            thread.join(timeout=2.0)
        self._threads.clear()
        if self._sock is not None and self._owns_socket:
            self._sock.close()
            self._sock = None
        log.info("server stopped")

    def __enter__(self) -> AlertServer:
        return self.start()

    def __exit__(self, *exc) -> None:
        self.stop()

    @property
    def address(self) -> Address:
        """The (host, port) actually bound (useful when the configured port was 0)."""
        if self._sock is None:
            raise RuntimeError("server is not started")
        return self._sock.getsockname()

    # ---------------------------------------------------------------------------------------
    # Sending alerts (the public API used by the CLI, tests and benchmarks)
    # ---------------------------------------------------------------------------------------
    def send_alert(
        self,
        text: str,
        priority: Priority | str = Priority.NORMAL,
        client_ids: Iterable[int] | None = None,
    ) -> AlertHandle:
        """Send now, reliably. ``client_ids`` None/empty = everyone. Returns immediately."""
        prio = Priority.parse(priority)
        if not text or not text.strip():
            raise ValueError("alert text is empty")
        recipients = self.registry.resolve(prio, client_ids)
        if recipients.unknown_ids:
            log.warning("ignoring client ids that are not connected: %s", recipients.unknown_ids)
        if recipients.filtered_ids:
            log.info("clients %s filtered out (priority %s)", recipients.filtered_ids, prio.name)
        if not recipients.clients:
            log.warning("alert has no recipients")
        handle = self.sender.submit(
            text.strip(), prio, recipients.clients, recipients.unknown_ids, recipients.filtered_ids
        )
        self._wakeup.set()
        return handle

    def queue_alert(
        self,
        text: str,
        priority: Priority | str = Priority.NORMAL,
        client_ids: Iterable[int] | None = None,
    ) -> QueueOutcome:
        """HIGH alerts are sent immediately; NORMAL and LOW wait in the priority queue."""
        prio = Priority.parse(priority)
        if not text or not text.strip():
            raise ValueError("alert text is empty")
        if prio is Priority.HIGH:
            return QueueOutcome(handle=self.send_alert(text, prio, client_ids))
        return QueueOutcome(queued=self.queue.put(text.strip(), prio, client_ids))

    def dispatch_ready(self) -> list[AlertHandle]:
        """Move queued alerts to the network, most urgent first, without exceeding
        ``max_in_flight`` unfinished alerts (flow control). Non-blocking."""
        handles = []
        while self.sender.in_flight < self.config.max_in_flight:
            item = self.queue.get()
            if item is None:
                break
            handles.append(self.send_alert(item.text, item.priority, item.client_ids))
        return handles

    def drain_queue(self, timeout: float | None = None) -> list[AlertHandle]:
        """Send everything in the queue, waiting for window space when needed (needs start())."""
        deadline = None if timeout is None else self._clock() + timeout
        handles: list[AlertHandle] = []
        while len(self.queue) > 0 and not self._stop.is_set():
            handles.extend(self.dispatch_ready())
            if len(self.queue) > 0:
                if deadline is not None and self._clock() >= deadline:
                    break
                self._stop.wait(0.01)
        return handles

    def set_priority_filter(self, client_id: int, priorities: Iterable[Priority | str] | None):
        return self.registry.set_priority_filter(client_id, priorities)

    # ---------------------------------------------------------------------------------------
    # Core logic (no threads, no sleeping)
    # ---------------------------------------------------------------------------------------
    def handle_datagram(self, data: bytes, addr: Address) -> None:
        """Process one received datagram. Never raises: a bad packet must not kill the server."""
        self.stats.datagrams_received += 1
        try:
            packet = try_decode(data)
            if packet is None:
                self.stats.malformed += 1
                log.debug("dropped malformed datagram (%d bytes) from %s", len(data), addr)
                return
            self._dispatch(packet, addr)
        except Exception:
            self.stats.handler_errors += 1
            log.exception("error while handling datagram from %s", addr)

    def _dispatch(self, packet: Packet, addr: Address) -> None:
        kind = packet.type
        if kind is PacketType.JOIN:
            client, _ = self.registry.add(addr)
            self._send_packet(
                Packet(PacketType.JOIN_ACK, 0, Priority.NORMAL, self.session,
                       f"id={client.id}".encode()),
                addr,
            )
        elif kind is PacketType.ACK:
            client = self._known(addr)
            if client is None:
                return
            if packet.session != self.session:
                self.stats.stale_acks += 1
                return
            self.sender.on_ack(client, packet.seq, decode_sack(packet.payload))
        elif kind is PacketType.HEARTBEAT:
            known = self.registry.touch(addr) is not None
            self._send_packet(
                Packet(PacketType.HEARTBEAT_ACK, packet.seq, Priority.NORMAL, self.session,
                       b"\x01" if known else b"\x00"),
                addr,
            )
            if not known:
                self.stats.unknown_sender += 1
        elif kind is PacketType.LEAVE:
            client = self.registry.remove_addr(addr)
            if client is not None:
                self.sender.abandon_client(client.id, "client left")
        # JOIN_ACK / ALERT / HEARTBEAT_ACK are server-to-client types: ignore if received.

    def _known(self, addr: Address) -> ClientInfo | None:
        client = self.registry.touch(addr)
        if client is None:
            self.stats.unknown_sender += 1
        return client

    def tick(self) -> float | None:
        """Run due retransmissions and (occasionally) the liveness sweep.

        Returns the time at which it wants to be called next, or None if nothing is pending.
        """
        wake = self.sender.tick()
        timeout = self.config.client_timeout
        if timeout is not None:
            now = self._clock()
            if now >= self._next_sweep:
                self._evict_silent_clients(timeout)
                self._next_sweep = now + min(timeout / 4, 1.0)
            wake = self._next_sweep if wake is None else min(wake, self._next_sweep)
        return wake

    def _evict_silent_clients(self, timeout: float) -> None:
        for client in self.registry.expired(timeout):
            log.warning("client %d silent for more than %.1fs: evicting", client.id, timeout)
            self.registry.remove(client.id)
            self.sender.abandon_client(client.id, "client timed out")
            self.stats.clients_evicted += 1

    # ---------------------------------------------------------------------------------------
    # I/O plumbing
    # ---------------------------------------------------------------------------------------
    def _send(self, data: bytes, addr: Address) -> None:
        try:
            self._sock.sendto(data, addr)
        except OSError as exc:  # e.g. network unreachable: the retransmission timer will retry
            log.warning("send to %s failed: %s", addr, exc)

    def _send_packet(self, packet: Packet, addr: Address) -> None:
        self._send(packet.encode(), addr)

    def _on_delivery_failed(self, client: ClientInfo, handle: AlertHandle) -> None:
        log.info("gave up on alert #%d for client %d", handle.seq, client.id)

    def _recv_loop(self) -> None:
        while not self._stop.is_set():
            try:
                data, addr = self._sock.recvfrom(RECV_BUFFER)
            except TimeoutError:
                continue
            except OSError:
                if self._stop.is_set():
                    break
                log.exception("receive error")
                self._stop.wait(0.05)  # avoid a hot loop if the error repeats
                continue
            self.handle_datagram(data, addr)

    def _timer_loop(self) -> None:
        while not self._stop.is_set():
            try:
                wake = self.tick()
            except Exception:
                log.exception("timer error")
                wake = None
            delay = 0.5 if wake is None else max(0.0, min(wake - self._clock(), 0.5))
            self._wakeup.wait(delay)
            self._wakeup.clear()

    def status(self) -> dict:
        """A snapshot for the CLI and for tests."""
        q = self.queue.stats()
        return {
            "clients": len(self.registry),
            "in_flight": self.sender.in_flight,
            "queued": q.total,
            "queue_overflow_drops": {p.name: n for p, n in q.overflow_drops.items() if n},
            "sender": vars(self.sender.stats).copy(),
            "server": vars(self.stats).copy(),
        }


