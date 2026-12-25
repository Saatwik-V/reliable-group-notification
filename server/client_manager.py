"""
Connected-client bookkeeping.

``ClientRegistry`` is the thread-safe replacement for the original module-level dictionary. The
legacy module-level functions further down are kept only until the server is switched over.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from protocol.packet_format import Priority
from server.rtt import RttEstimator

log = logging.getLogger("udpalerts.registry")

Address = tuple[str, int]


@dataclass
class ClientInfo:
    id: int
    addr: Address
    joined_at: float
    last_seen: float
    rtt: RttEstimator
    # None = receive every priority; otherwise only the listed ones (selective messaging).
    priority_filter: frozenset[Priority] | None = None
    delivered: int = field(default=0)
    failed: int = field(default=0)

    def accepts(self, priority: Priority) -> bool:
        return self.priority_filter is None or priority in self.priority_filter


@dataclass(frozen=True)
class Recipients:
    """Result of resolving 'who should get this alert?'."""

    clients: list[ClientInfo]
    unknown_ids: list[int]  # asked for, but not connected
    filtered_ids: list[int]  # connected, but their priority filter rejects this alert


class ClientRegistry:
    """All methods are safe to call from several threads."""

    def __init__(
        self,
        clock: Callable[[], float] = time.monotonic,
        rtt_factory: Callable[[], RttEstimator] = RttEstimator,
    ) -> None:
        self._clock = clock
        self._rtt_factory = rtt_factory
        self._lock = threading.RLock()
        self._by_id: dict[int, ClientInfo] = {}
        self._by_addr: dict[Address, int] = {}
        self._next_id = 1  # ids are never reused, so "client 3" always means the same joiner

    def add(self, addr: Address) -> tuple[ClientInfo, bool]:
        """Register ``addr``. Idempotent: a repeated JOIN returns the existing client.

        Returns ``(client, created)``.
        """
        with self._lock:
            existing = self._by_addr.get(addr)
            if existing is not None:
                client = self._by_id[existing]
                client.last_seen = self._clock()
                return client, False
            now = self._clock()
            client = ClientInfo(self._next_id, addr, now, now, self._rtt_factory())
            self._next_id += 1
            self._by_id[client.id] = client
            self._by_addr[addr] = client.id
            log.info("client %d joined from %s:%d", client.id, *addr)
            return client, True

    def remove(self, client_id: int) -> ClientInfo | None:
        with self._lock:
            client = self._by_id.pop(client_id, None)
            if client is not None:
                self._by_addr.pop(client.addr, None)
                log.info("client %d removed (%s:%d)", client.id, *client.addr)
            return client

    def remove_addr(self, addr: Address) -> ClientInfo | None:
        with self._lock:
            cid = self._by_addr.get(addr)
            return self.remove(cid) if cid is not None else None

    def get(self, client_id: int) -> ClientInfo | None:
        with self._lock:
            return self._by_id.get(client_id)

    def by_addr(self, addr: Address) -> ClientInfo | None:
        with self._lock:
            cid = self._by_addr.get(addr)
            return self._by_id.get(cid) if cid is not None else None

    def touch(self, addr: Address) -> ClientInfo | None:
        """Record that we heard from ``addr`` (any packet counts as proof of life)."""
        with self._lock:
            client = self.by_addr(addr)
            if client is not None:
                client.last_seen = self._clock()
            return client

    def snapshot(self) -> list[ClientInfo]:
        """A stable list (ordered by id) that is safe to iterate while others add/remove."""
        with self._lock:
            return [self._by_id[i] for i in sorted(self._by_id)]

    def __len__(self) -> int:
        with self._lock:
            return len(self._by_id)

    def expired(self, timeout: float) -> list[ClientInfo]:
        """Clients we have not heard from for more than ``timeout`` seconds."""
        now = self._clock()
        with self._lock:
            return [c for c in self.snapshot() if now - c.last_seen > timeout]

    def set_priority_filter(
        self, client_id: int, priorities: Iterable[Priority | str] | None
    ) -> bool:
        """Restrict a client to some priorities (None = receive all). False if unknown id."""
        with self._lock:
            client = self._by_id.get(client_id)
            if client is None:
                return False
            client.priority_filter = (
                None if priorities is None else frozenset(Priority.parse(p) for p in priorities)
            )
            return True

    def resolve(self, priority: Priority, client_ids: Iterable[int] | None = None) -> Recipients:
        """Pick recipients for an alert.

        ``client_ids`` None or empty means "everyone"; otherwise only those ids. In both cases a
        client whose priority filter rejects ``priority`` is skipped.
        """
        wanted = list(dict.fromkeys(client_ids)) if client_ids else None  # de-duplicate, keep order
        with self._lock:
            if wanted is None:
                candidates, unknown = self.snapshot(), []
            else:
                candidates = [self._by_id[i] for i in wanted if i in self._by_id]
                unknown = [i for i in wanted if i not in self._by_id]
            chosen = [c for c in candidates if c.accepts(priority)]
            filtered = [c.id for c in candidates if not c.accepts(priority)]
            return Recipients(chosen, unknown, filtered)

    def describe(self) -> str:
        """Human-readable list for the server menu."""
        clients = self.snapshot()
        if not clients:
            return "No clients connected"
        return "\n".join(f"  [{c.id}] {c.addr[0]}:{c.addr[1]}" for c in clients)


# ---------------------------------------------------------------------------------------------
# LEGACY module-level API (original implementation) - removed when the server is switched over.
# ---------------------------------------------------------------------------------------------
# Manages connected clients
clients = {}  # Changed to dict: {client_id: {'addr': address, 'priority_filter': None}}
client_counter = 0
client_counter_lock = threading.Lock()

def add_client(addr):
    global client_counter
    
    with client_counter_lock:
        if addr not in [c['addr'] for c in clients.values()]:
            client_counter += 1
            client_id = client_counter
            clients[client_id] = {
                'addr': addr,
                'priority_filter': None,  # None = receive all, or set to ["HIGH", "NORMAL", "LOW"]
                'connected_at': time.time()
            }
            print(f"[CLIENT ADDED] ID={client_id} | Address={addr}")
            return client_id
    return None

def remove_client(addr):
    to_remove = [cid for cid, c in clients.items() if c['addr'] == addr]
    for cid in to_remove:
        print(f"[CLIENT REMOVED] ID={cid} | Address={addr}")
        del clients[cid]

def get_clients():
    """Returns all clients as a dict"""
    return clients

def get_client_addresses():
    """Returns list of all client addresses"""
    return [c['addr'] for c in clients.values()]

def get_clients_list():
    """Returns formatted list of connected clients"""
    if not clients:
        return "No clients connected"
    
    client_list = []
    for cid, info in clients.items():
        client_list.append(f"  [{cid}] {info['addr']}")
    return "\n".join(client_list)

def set_client_priority_filter(client_id, priority_levels):
    """
    Set which priority levels a client should receive.
    
    Args:
        client_id (int): Client ID
        priority_levels (list): List of priorities to receive (e.g., ["HIGH", "NORMAL"])
                               None = receive all
    """
    if client_id in clients:
        clients[client_id]['priority_filter'] = priority_levels
        print(f"[PRIORITY FILTER] Client {client_id} set to receive: {priority_levels}")
        return True
    return False

def should_send_to_client(client_id, priority):
    """
    Check if a client should receive a message based on priority filter.
    
    Args:
        client_id (int): Client ID
        priority (str): Message priority (HIGH, NORMAL, LOW)
    
    Returns:
        bool: True if client should receive the message
    """
    if client_id not in clients:
        return False
    
    priority_filter = clients[client_id]['priority_filter']
    if priority_filter is None:
        # No filter - client receives all messages
        return True
    
    return priority in priority_filter