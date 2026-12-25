"""Duplicate suppression for the client (idempotent delivery)."""

from __future__ import annotations

from collections import OrderedDict


class DedupeWindow:
    """Remembers the last ``capacity`` alert sequence numbers.

    Why a bounded memory instead of "remember forever"? A client may run for weeks. Why not the
    original "forget after 10 seconds"? A retransmission can arrive late (the sender backs off up
    to several seconds); forgetting by *age* made a late copy look new. Forgetting by *count*
    (least-recently-seen first) is safe as long as fewer than ``capacity`` newer alerts arrive
    during one alert's retransmission lifetime, which is hundreds of alerts per minute for the
    default of 1024 - far beyond what a human-written alert feed produces.
    """

    def __init__(self, capacity: int = 1024) -> None:
        if capacity < 1:
            raise ValueError("capacity must be >= 1")
        self.capacity = capacity
        self._seen: OrderedDict[int, None] = OrderedDict()

    def add(self, seq: int) -> bool:
        """Record ``seq``. Returns True if it is NEW, False if it is a duplicate."""
        if seq in self._seen:
            self._seen.move_to_end(seq)
            return False
        self._seen[seq] = None
        if len(self._seen) > self.capacity:
            self._seen.popitem(last=False)
        return True

    def __contains__(self, seq: int) -> bool:
        return seq in self._seen

    def __len__(self) -> int:
        return len(self._seen)

    def clear(self) -> None:
        self._seen.clear()
