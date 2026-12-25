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


# ---------------------------------------------------------------------------------------------
# LEGACY module-level API (original implementation) - removed when the server is switched over.
# ---------------------------------------------------------------------------------------------
from protocol.packet_format import PRIORITY_LEVELS

# Message queue stores (priority, timestamp, message, sequence)
message_queue = []

# Queue size limits per priority
QUEUE_LIMITS = {
    'HIGH': float('inf'),      # No limit - emergencies
    'NORMAL': 500,             # Standard notifications
    'LOW': 200                 # Low urgency messages
}

OVERFLOW_STATS = {
    'NORMAL': 0,               # Count of dropped NORMAL messages
    'LOW': 0                   # Count of dropped LOW messages
}


def count_messages_by_priority(priority):
    """Count messages with specific priority in queue"""
    return sum(1 for msg in message_queue if msg['priority'] == priority)


def find_oldest_message_by_priority(priority):
    """Find oldest (by timestamp) message with specific priority"""
    matching = [msg for msg in message_queue if msg['priority'] == priority]
    if matching:
        return min(matching, key=lambda x: x['timestamp'])
    return None


def enqueue_message(message, priority, seq, client_ids=None):
    """
    Add a message to the priority queue with overflow handling.
    
    Args:
        message (str): The message content
        priority (str): Priority level (HIGH, NORMAL, LOW)
        seq (int): Sequence number
        client_ids (list): Optional list of client IDs to receive this message
    
    Returns:
        bool: True if message enqueued, False if dropped due to overflow
    """
    timestamp = time.time()
    new_msg = {
        'priority': priority,
        'seq': seq,
        'message': message,
        'timestamp': timestamp,
        'client_ids': client_ids
    }
    
    # Check queue limit for this priority
    priority_count = count_messages_by_priority(priority)
    limit = QUEUE_LIMITS.get(priority, float('inf'))
    
    if priority_count >= limit and limit != float('inf'):
        # Queue full - drop oldest message of same priority
        oldest = find_oldest_message_by_priority(priority)
        if oldest:
            message_queue.remove(oldest)
            OVERFLOW_STATS[priority] += 1
            dropped_seq = oldest.get('seq', '?')
            print(f"[QUEUE OVERFLOW] {priority} queue full (limit={limit}) - dropped oldest msg SEQ={dropped_seq}")
    
    # Add new message
    message_queue.append(new_msg)
    
    # Sort by priority (lower number = higher priority)
    message_queue.sort(key=lambda x: PRIORITY_LEVELS.get(x['priority'], 1))
    
    if client_ids:
        clients_str = f"Client IDs: {client_ids}"
    else:
        clients_str = "All clients"
    
    current_priority_count = count_messages_by_priority(priority)
    print(f"[QUEUE ENQUEUE] {priority} msg SEQ={seq} | {clients_str} | Queue: {len(message_queue)} total, {current_priority_count} {priority}")
    
    return True


def dequeue_message():
    """
    Get the next highest priority message from queue.
    
    Returns:
        dict: Message data or None if queue is empty
    """
    if message_queue:
        msg = message_queue.pop(0)
        print(f"[QUEUE DEQUEUE] {msg['priority']} msg SEQ={msg['seq']} removed | Queue size: {len(message_queue)}")
        return msg
    return None


def get_queue_size():
    """Get current queue size"""
    return len(message_queue)


def get_queue_stats():
    """Get detailed queue statistics"""
    return {
        'total': len(message_queue),
        'HIGH': count_messages_by_priority('HIGH'),
        'NORMAL': count_messages_by_priority('NORMAL'),
        'LOW': count_messages_by_priority('LOW'),
        'overflow_drops_NORMAL': OVERFLOW_STATS['NORMAL'],
        'overflow_drops_LOW': OVERFLOW_STATS['LOW']
    }


def clear_queue():
    """Clear all queued messages and reset overflow statistics"""
    message_queue.clear()
    OVERFLOW_STATS['NORMAL'] = 0
    OVERFLOW_STATS['LOW'] = 0
    print("[QUEUE] Cleared all messages and reset statistics")


def should_send_immediately(priority):
    """
    Determine if message should be sent immediately.
    HIGH priority messages bypass the queue.
    
    Args:
        priority (str): Priority level
        
    Returns:
        bool: True if should send immediately
    """
    return priority == "HIGH"
