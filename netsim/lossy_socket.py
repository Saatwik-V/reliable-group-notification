"""A real UDP socket that damages what it sends (for exercising the real threads and timers)."""

from __future__ import annotations

import heapq
import itertools
import random
import socket
import threading
import time

from netsim.conditions import NetworkConditions


class LossyUdpSocket:
    """Wraps a ``socket.socket`` (SOCK_DGRAM). ``sendto`` may drop, duplicate or delay datagrams;
    everything else (bind, recvfrom, settimeout, close, ...) is passed straight through.

    Wrap the *sender's* socket to damage that side's outgoing traffic. Wrap both ends to get a
    lossy link in both directions. Delayed datagrams are sent by one background thread.
    """

    def __init__(
        self,
        sock: socket.socket,
        conditions: NetworkConditions,
        seed: int = 0,
        name: str = "link",
    ) -> None:
        self._sock = sock
        self.conditions = conditions
        self._seed = seed
        self._rng = random.Random(f"{seed}|{name}")
        self._rng_lock = threading.Lock()
        # Per-destination overrides: addr -> (conditions, own seeded RNG)
        self._links: dict[tuple, tuple[NetworkConditions, random.Random]] = {}
        self.sent = 0
        self.lost = 0
        self.duplicated = 0
        self._heap: list[tuple[float, int, bytes, tuple]] = []
        self._counter = itertools.count()
        self._cv = threading.Condition()
        self._closed = False
        self._thread: threading.Thread | None = None

    def set_link(self, addr, conditions: NetworkConditions, label: str = "") -> None:
        """Use different conditions for datagrams sent to ``addr`` (e.g. one bad client).

        ``label`` seeds that link's RNG, so pass a stable name (not the port, which changes
        between runs) if you want repeatable results.
        """
        self._links[addr] = (conditions, random.Random(f"{self._seed}|{label or addr}"))

    def sendto(self, data: bytes, addr) -> int:
        with self._rng_lock:
            conditions, rng = self._links.get(addr, (self.conditions, self._rng))
            delays = conditions.plan(rng)
        self.sent += 1
        if not delays:
            self.lost += 1
            return len(data)
        if len(delays) > 1:
            self.duplicated += 1
        for delay in delays:
            if delay <= 0:
                self._raw_send(data, addr)
            else:
                self._schedule(time.monotonic() + delay, data, addr)
        return len(data)

    def _raw_send(self, data: bytes, addr) -> None:
        try:
            self._sock.sendto(data, addr)
        except OSError:
            pass  # socket closed while a delayed datagram was pending: it is simply lost

    def _schedule(self, when: float, data: bytes, addr) -> None:
        with self._cv:
            if self._closed:
                return
            if self._thread is None:
                self._thread = threading.Thread(target=self._pump, daemon=True, name="lossy-pump")
                self._thread.start()
            heapq.heappush(self._heap, (when, next(self._counter), data, addr))
            self._cv.notify()

    def _due(self) -> bool:
        return bool(self._heap) and self._heap[0][0] <= time.monotonic()

    def _pump(self) -> None:
        while True:
            with self._cv:
                while not self._closed and not self._due():
                    timeout = self._heap[0][0] - time.monotonic() if self._heap else None
                    self._cv.wait(timeout)
                if self._closed:
                    return
                _, _, data, addr = heapq.heappop(self._heap)
            self._raw_send(data, addr)

    def close(self) -> None:
        with self._cv:
            self._closed = True
            self._cv.notify_all()
        self._sock.close()

    def __getattr__(self, name: str):  # recvfrom, settimeout, getsockname, bind, ...
        return getattr(self._sock, name)
