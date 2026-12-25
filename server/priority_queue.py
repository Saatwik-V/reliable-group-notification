"""
Priority queue for alerts that are waiting to be sent.

Rules (unchanged from the original design, now configurable and thread-safe):

* HIGH alerts are urgent and are normally sent immediately; their queue is unbounded.
* NORMAL holds at most 500 alerts, LOW at most 200.
* When a bounded queue is full the OLDEST alert of the same priority is dropped to make room for
  the new one (a stale "cafeteria open" is less useful than a fresh one), and the drop is counted.
* ``get()`` always returns the most urgent alert; alerts of equal priority come out first-in
  first-out.

Implementation: one ``collections.deque`` per priority ("multi-level queue"). Insert, drop-oldest
and pop are all O(1), versus the original ``list.sort()`` on every insert (O(n log n)). With only
three fixed priority levels this is simpler and faster than a binary heap.
"""

from __future__ import annotations

import itertools
import logging
import threading
import time
from collections import deque
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field

from protocol.packet_format import Priority

log = logging.getLogger("udpalerts.queue")

DEFAULT_LIMITS: dict[Priority, int | None] = {
    Priority.HIGH: None,  # None = unbounded
    Priority.NORMAL: 500,
    Priority.LOW: 200,
}


@dataclass(frozen=True)
class QueuedAlert:
    id: int
    text: str
    priority: Priority
    client_ids: tuple[int, ...] | None  # None = all clients
    enqueued_at: float


@dataclass(frozen=True)
class PutResult:
    item: QueuedAlert
    dropped: QueuedAlert | None  # the older alert evicted to make room, if the queue was full


@dataclass
class QueueStats:
    depth: dict[Priority, int] = field(default_factory=dict)
    total: int = 0
    enqueued: int = 0
    dequeued: int = 0
    overflow_drops: dict[Priority, int] = field(default_factory=dict)


class AlertQueue:
    def __init__(
        self,
        limits: Mapping[Priority, int | None] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.limits: dict[Priority, int | None] = {**DEFAULT_LIMITS, **(limits or {})}
        for prio, limit in self.limits.items():
            if limit is not None and limit < 1:
                raise ValueError(f"limit for {prio.name} must be >= 1 or None")
        self._clock = clock
        self._lock = threading.Lock()
        self._queues: dict[Priority, deque[QueuedAlert]] = {p: deque() for p in Priority}
        self._ids = itertools.count(1)
        self._enqueued = 0
        self._dequeued = 0
        self._drops: dict[Priority, int] = {p: 0 for p in Priority}

    def put(
        self,
        text: str,
        priority: Priority | str = Priority.NORMAL,
        client_ids: Iterable[int] | None = None,
    ) -> PutResult:
        """Queue an alert. Never fails; if the queue is full the oldest same-priority alert goes."""
        prio = Priority.parse(priority)
        ids = tuple(client_ids) if client_ids else None
        with self._lock:
            item = QueuedAlert(next(self._ids), text, prio, ids, self._clock())
            queue = self._queues[prio]
            dropped = None
            limit = self.limits[prio]
            if limit is not None and len(queue) >= limit:
                dropped = queue.popleft()
                self._drops[prio] += 1
                log.warning(
                    "%s queue full (limit %d): dropped oldest alert #%d",
                    prio.name, limit, dropped.id,
                )
            queue.append(item)
            self._enqueued += 1
        return PutResult(item, dropped)

    def get(self) -> QueuedAlert | None:
        """Remove and return the most urgent alert (FIFO within a priority), or None if empty."""
        with self._lock:
            for prio in sorted(Priority):
                if self._queues[prio]:
                    self._dequeued += 1
                    return self._queues[prio].popleft()
        return None

    def depth(self, priority: Priority | None = None) -> int:
        with self._lock:
            if priority is None:
                return sum(len(q) for q in self._queues.values())
            return len(self._queues[priority])

    def __len__(self) -> int:
        return self.depth()

    def clear(self) -> int:
        """Drop everything (statistics are kept). Returns how many alerts were discarded."""
        with self._lock:
            n = sum(len(q) for q in self._queues.values())
            for q in self._queues.values():
                q.clear()
            return n

    def stats(self) -> QueueStats:
        with self._lock:
            depth = {p: len(q) for p, q in self._queues.items()}
            return QueueStats(
                depth=depth,
                total=sum(depth.values()),
                enqueued=self._enqueued,
                dequeued=self._dequeued,
                overflow_drops=dict(self._drops),
            )
