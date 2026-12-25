"""
The reliability layer: make alerts arrive over UDP, which by itself promises nothing.

How one alert is delivered
--------------------------
1. ``submit()`` gives the alert a sequence number and sends it to every recipient. For each
   (alert, client) pair it creates a ``Delivery`` with its own timer.
2. When a client ACKs, that Delivery is DELIVERED. The ACK time minus the send time is an RTT
   sample for that client (only if the packet was sent exactly once - Karn's rule).
3. If the timer fires first, the packet is sent again and the timer doubles (exponential
   back-off). After ``max_retries`` retransmissions the Delivery is FAILED and the failure is
   reported; nothing is retried forever.
4. Many alerts can be in flight at once; each client has its own RTT estimate and timers.

``ReliableSender`` is deliberately free of sockets, threads and ``time.time()``: it is given a
``send(bytes, addr)`` function and a ``clock()``. In production those are a real socket and
``time.monotonic``; in tests they are a simulated lossy network and a virtual clock, which makes
the behaviour under 50 % packet loss reproducible and instant to test.

Guarantee (and its limit): every Delivery ends as DELIVERED or FAILED - never stuck - and a
client *displays* an alert at most once (client-side dedupe). A FAILED delivery can still have been
displayed if only the ACKs were lost; no protocol can tell those two cases apart (the "two
generals problem").
"""

from __future__ import annotations

import heapq
import itertools
import logging
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from enum import Enum

from protocol.packet_format import MAX_SEQ, Packet, PacketType, Priority
from server.client_manager import Address, ClientInfo
from server.rtt import RttEstimator

log = logging.getLogger("udpalerts.reliability")


@dataclass(frozen=True)
class ReliabilityConfig:
    initial_rto: float = 0.5  # seconds to wait for the very first ACK from a new client
    min_rto: float = 0.05
    max_rto: float = 8.0
    max_retries: int = 6  # retransmissions after the first send (so at most 7 sends)
    adaptive_rto: bool = True  # False = fixed initial timeout (+ back-off); used in benchmarks

    def new_estimator(self) -> RttEstimator:
        return RttEstimator(self.initial_rto, self.min_rto, self.max_rto, self.adaptive_rto)


class DeliveryState(Enum):
    PENDING = "pending"
    DELIVERED = "delivered"
    FAILED = "failed"


@dataclass
class Delivery:
    client: ClientInfo
    packet: bytes
    first_sent: float
    rto: float  # the timeout currently armed for this delivery
    deadline: float
    sends: int = 1
    state: DeliveryState = DeliveryState.PENDING
    finished_at: float | None = None
    rtt_sample: float | None = None  # set if this ACK produced a valid RTT sample
    failure_reason: str = ""

    @property
    def retransmissions(self) -> int:
        return self.sends - 1

    @property
    def latency(self) -> float | None:
        """Seconds from first send to ACK (None unless delivered)."""
        if self.state is DeliveryState.DELIVERED and self.finished_at is not None:
            return self.finished_at - self.first_sent
        return None


class AlertHandle:
    """What ``submit()`` returns: a live view of one alert's delivery progress."""

    def __init__(self, seq: int, text: str, priority: Priority, created_at: float) -> None:
        self.seq = seq
        self.text = text
        self.priority = priority
        self.created_at = created_at
        self.deliveries: dict[int, Delivery] = {}  # client id -> Delivery
        self.unknown_ids: list[int] = []  # requested client ids that are not connected
        self.filtered_ids: list[int] = []  # connected clients whose priority filter said no
        self._done = threading.Event()

    @property
    def done(self) -> bool:
        return self._done.is_set()

    def wait(self, timeout: float | None = None) -> bool:
        """Block until every delivery is DELIVERED or FAILED. True if finished in time."""
        return self._done.wait(timeout)

    def _ids(self, state: DeliveryState) -> list[int]:
        return sorted(cid for cid, d in list(self.deliveries.items()) if d.state is state)

    @property
    def delivered_ids(self) -> list[int]:
        return self._ids(DeliveryState.DELIVERED)

    @property
    def failed_ids(self) -> list[int]:
        return self._ids(DeliveryState.FAILED)

    @property
    def pending_ids(self) -> list[int]:
        return self._ids(DeliveryState.PENDING)

    def summary(self) -> str:
        return (
            f"alert #{self.seq} [{self.priority.name}] delivered={self.delivered_ids} "
            f"failed={self.failed_ids} pending={self.pending_ids}"
        )


@dataclass
class SenderStats:
    alerts_submitted: int = 0
    alerts_completed: int = 0
    first_transmissions: int = 0
    retransmissions: int = 0
    acks_received: int = 0
    duplicate_acks: int = 0  # ACK for something already delivered
    unmatched_acks: int = 0  # ACK for an unknown / already finished alert
    late_acks: int = 0  # ACK that arrived after we had already given up
    deliveries_ok: int = 0
    deliveries_failed: int = 0


FailureCallback = Callable[[ClientInfo, AlertHandle], None]


class ReliableSender:
    def __init__(
        self,
        config: ReliabilityConfig,
        send: Callable[[bytes, Address], None],
        clock: Callable[[], float] = time.monotonic,
        session: int = 1,
        on_failure: FailureCallback | None = None,
    ) -> None:
        self.config = config
        self.session = session
        self.stats = SenderStats()
        self._send = send
        self._clock = clock
        self._on_failure = on_failure
        self._lock = threading.RLock()
        self._seq = itertools.count(1)
        self._active: dict[int, AlertHandle] = {}
        # Min-heap of (deadline, tie-breaker, seq, client_id). Entries become stale when a delivery
        # is ACKed or re-armed; stale entries are skipped when popped ("lazy deletion").
        self._timers: list[tuple[float, int, int, int]] = []
        self._tie = itertools.count()

    # -- sending ----------------------------------------------------------------------------
    def submit(
        self,
        text: str,
        priority: Priority,
        recipients: Iterable[ClientInfo],
        unknown_ids: Iterable[int] = (),
        filtered_ids: Iterable[int] = (),
    ) -> AlertHandle:
        """Start delivering ``text`` to ``recipients``. Non-blocking; returns immediately.

        Raises ``PacketError`` (a ``ValueError``) if the text is too long to fit in one datagram.
        """
        recipients = list(recipients)
        with self._lock:
            seq = next(self._seq)
            if seq > MAX_SEQ:  # wrap around, skipping 0 (reserved for control packets)
                self._seq = itertools.count(2)
                seq = 1
            now = self._clock()
            data = Packet(
                PacketType.ALERT, seq, priority, self.session, text.encode("utf-8")
            ).encode()
            handle = AlertHandle(seq, text, priority, now)
            handle.unknown_ids = list(unknown_ids)
            handle.filtered_ids = list(filtered_ids)
            self.stats.alerts_submitted += 1
            for client in recipients:
                rto = client.rtt.rto
                delivery = Delivery(client, data, now, rto, now + rto)
                handle.deliveries[client.id] = delivery
                self._arm(handle, delivery)
                self._send(data, client.addr)
                self.stats.first_transmissions += 1
            if handle.deliveries:
                self._active[seq] = handle
            else:
                self._complete(handle)
            log.debug("submitted alert #%d to %s", seq, sorted(handle.deliveries))
            return handle

    # -- receiving ACKs ---------------------------------------------------------------------
    def on_ack(self, client: ClientInfo, seq: int, also_received: Iterable[int] = ()) -> bool:
        """Process an ACK from ``client``. ``also_received`` are the extra (SACK) sequence numbers.

        Returns True if at least one pending delivery was completed.
        """
        completed_any = False
        with self._lock:
            now = self._clock()
            self.stats.acks_received += 1
            for acked, is_primary in [(seq, True), *((s, False) for s in also_received)]:
                handle = self._active.get(acked)
                delivery = handle.deliveries.get(client.id) if handle else None
                if delivery is None:
                    if is_primary:
                        self.stats.unmatched_acks += 1
                    continue
                if delivery.state is DeliveryState.DELIVERED:
                    if is_primary:
                        self.stats.duplicate_acks += 1
                    continue
                if delivery.state is DeliveryState.FAILED:
                    self.stats.late_acks += 1
                    continue
                delivery.state = DeliveryState.DELIVERED
                delivery.finished_at = now
                client.delivered += 1
                self.stats.deliveries_ok += 1
                completed_any = True
                # Karn's rule: only a packet that was sent exactly once gives an unambiguous RTT.
                # (Only the primary seq: a SACK extra says nothing about *this* ACK's timing.)
                if is_primary and delivery.sends == 1:
                    delivery.rtt_sample = now - delivery.first_sent
                    client.rtt.sample(delivery.rtt_sample)
                self._maybe_complete(handle)
        return completed_any

    # -- timers -----------------------------------------------------------------------------
    def tick(self) -> float | None:
        """Handle every expired timer (retransmit or give up). Returns the next deadline or None."""
        failures: list[tuple[ClientInfo, AlertHandle]] = []
        with self._lock:
            now = self._clock()
            while self._timers and self._timers[0][0] <= now:
                deadline, _, seq, cid = heapq.heappop(self._timers)
                delivery = self._live(deadline, seq, cid)
                if delivery is None:
                    continue  # stale entry
                handle = self._active[seq]
                if delivery.retransmissions >= self.config.max_retries:
                    self._fail(handle, delivery, f"no ACK after {delivery.sends} sends")
                    failures.append((delivery.client, handle))
                    self._maybe_complete(handle)
                    continue
                # Timeout: send again, and wait twice as long next time.
                delivery.sends += 1
                self.stats.retransmissions += 1
                delivery.rto = delivery.client.rtt.backed_off(delivery.rto)
                delivery.client.rtt.escalate(delivery.rto)
                delivery.deadline = now + delivery.rto
                self._arm(handle, delivery)
                self._send(delivery.packet, delivery.client.addr)
                log.debug(
                    "retransmit alert #%d to client %d (send %d, next timeout %.3fs)",
                    seq,
                    cid,
                    delivery.sends,
                    delivery.rto,
                )
            next_deadline = self._peek_deadline()
        # Callbacks run outside the lock so they may call back into the sender/registry safely.
        if self._on_failure is not None:
            for client, handle in failures:
                self._on_failure(client, handle)
        return next_deadline

    def next_deadline(self) -> float | None:
        with self._lock:
            return self._peek_deadline()

    # -- housekeeping -----------------------------------------------------------------------
    def abandon_client(self, client_id: int, reason: str = "client left") -> int:
        """Stop retrying everything addressed to a client that is gone. Returns how many."""
        n = 0
        with self._lock:
            for handle in list(self._active.values()):
                delivery = handle.deliveries.get(client_id)
                if delivery is not None and delivery.state is DeliveryState.PENDING:
                    self._fail(handle, delivery, reason)
                    n += 1
                    self._maybe_complete(handle)
        return n

    @property
    def in_flight(self) -> int:
        """Alerts that still have at least one PENDING delivery."""
        with self._lock:
            return len(self._active)

    # -- internals (lock held) --------------------------------------------------------------
    def _live(self, deadline: float, seq: int, cid: int) -> Delivery | None:
        """The pending delivery a timer entry refers to, or None if the entry is stale."""
        handle = self._active.get(seq)
        delivery = handle.deliveries.get(cid) if handle else None
        if delivery is None or delivery.state is not DeliveryState.PENDING:
            return None
        return delivery if delivery.deadline == deadline else None

    def _peek_deadline(self) -> float | None:
        while self._timers:
            deadline, _, seq, cid = self._timers[0]
            if self._live(deadline, seq, cid) is not None:
                return deadline
            heapq.heappop(self._timers)  # stale: ACKed, failed or re-armed
        return None

    def _arm(self, handle: AlertHandle, delivery: Delivery) -> None:
        heapq.heappush(
            self._timers, (delivery.deadline, next(self._tie), handle.seq, delivery.client.id)
        )

    def _fail(self, handle: AlertHandle, delivery: Delivery, reason: str) -> None:
        delivery.state = DeliveryState.FAILED
        delivery.failure_reason = reason
        delivery.finished_at = self._clock()
        delivery.client.failed += 1
        self.stats.deliveries_failed += 1
        log.warning("alert #%d to client %d FAILED: %s", handle.seq, delivery.client.id, reason)

    def _maybe_complete(self, handle: AlertHandle) -> None:
        if all(d.state is not DeliveryState.PENDING for d in handle.deliveries.values()):
            self._active.pop(handle.seq, None)
            self._complete(handle)

    def _complete(self, handle: AlertHandle) -> None:
        self.stats.alerts_completed += 1
        handle._done.set()
        log.info(handle.summary())


# ---------------------------------------------------------------------------------------------
# LEGACY module-level API (original implementation) - removed when the server is switched over.
# ---------------------------------------------------------------------------------------------

from protocol.packet_format import create_packet  # noqa: E402
from server.client_manager import (  # noqa: E402
    get_client_addresses,
    get_clients,
    remove_client,
    should_send_to_client,
)

pending_acks = {}
seq_number = 0


def reliable_broadcast(server_socket, message, priority="NORMAL"):
    """
    Send alert to all connected clients (legacy function - backwards compatible).
    
    Args:
        server_socket: UDP socket
        message (str): Message content
        priority (str): Message priority
    """
    global seq_number

    seq_number += 1
    packet = create_packet("ALERT", seq_number, message, priority)

    clients_list = get_client_addresses()
    pending_acks[seq_number] = set(clients_list)

    print(f"[SEND ALERT - ALL CLIENTS] SEQ={seq_number} | PRIORITY={priority} | MSG={message}")

    for client_addr in clients_list:
        server_socket.sendto(packet, client_addr)

    wait_for_acks(server_socket, seq_number, packet)


def selective_broadcast(server_socket, message, priority="NORMAL", selected_client_ids=None):
    """
    Send alert to selected clients only.
    
    Args:
        server_socket: UDP socket
        message (str): Message content
        priority (str): Message priority
        selected_client_ids (list): List of client IDs to send to
                                    If None or empty, sends to all clients that accept this priority
    """
    global seq_number

    seq_number += 1
    packet = create_packet("ALERT", seq_number, message, priority)

    clients_dict = get_clients()
    
    # Determine which clients to send to
    recipients = {}
    
    if selected_client_ids and len(selected_client_ids) > 0:
        # Send to specific selected clients
        for cid in selected_client_ids:
            if cid in clients_dict:
                if should_send_to_client(cid, priority):
                    recipients[cid] = clients_dict[cid]['addr']
    else:
        # Send to all clients that accept this priority
        for cid, info in clients_dict.items():
            if should_send_to_client(cid, priority):
                recipients[cid] = info['addr']
    
    if not recipients:
        print(f"[NO RECIPIENTS] No clients to send SEQ={seq_number}")
        return
    
    recipient_ids = list(recipients.keys())
    recipient_addrs = [recipients[cid] for cid in recipient_ids]
    pending_acks[seq_number] = set(recipient_addrs)

    print(f"[SEND ALERT - SELECTIVE] SEQ={seq_number} | PRIORITY={priority} | Clients={recipient_ids} | MSG={message}")

    for client_addr in recipient_addrs:
        server_socket.sendto(packet, client_addr)

    wait_for_acks(server_socket, seq_number, packet)


def wait_for_acks(server_socket, seq, packet):
    timeout = 0.5  # OPTIMIZED: Reduced from 2s for faster recovery on localhost
    max_retries = 2  # OPTIMIZED: Reduced from 3 - localhost is highly reliable
    retry_count = 0

    while retry_count < max_retries:
        start = time.time()
        
        # Wait for ACKs with timeout
        while time.time() - start < timeout:
            if seq not in pending_acks or len(pending_acks[seq]) == 0:
                print(f"[SEND SUCCESS] SEQ={seq} - All recipients received")
                return
            time.sleep(0.1)  # Check every 100ms instead of busy waiting
        
        # Timeout occurred - check if we need to retransmit
        if seq in pending_acks and len(pending_acks[seq]) > 0:
            retry_count += 1
            if retry_count < max_retries:
                print(f"[RETRANSMIT] SEQ={seq}, Retry {retry_count}/2 (Attempt {retry_count+1}/{max_retries})")
                # Only retransmit to clients who haven't ACK'd
                for client in list(pending_acks[seq]):
                    server_socket.sendto(packet, client)
        else:
            return
    
    print(f"[DELIVERY FAILED] SEQ={seq} - Max retries exceeded")
    
    # Remove clients that failed to acknowledge
    if seq in pending_acks:
        for failed_client in list(pending_acks[seq]):
            remove_client(failed_client)


def handle_ack(seq, client_address):
    if seq in pending_acks and client_address in pending_acks[seq]:
        pending_acks[seq].remove(client_address)