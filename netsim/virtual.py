"""Virtual-time network: a seeded event queue instead of real sockets and real waiting."""

from __future__ import annotations

import heapq
import itertools
import math
import random
from collections.abc import Callable
from dataclasses import dataclass, field

from netsim.conditions import PERFECT, NetworkConditions

Address = tuple[str, int]
Handler = Callable[[Address, bytes], None]


@dataclass
class NetStats:
    sent: int = 0
    lost: int = 0
    duplicated: int = 0
    delivered: int = 0  # datagrams actually handed to a receiver (includes extra copies)
    undeliverable: int = 0  # destination not registered


@dataclass(order=True)
class _Event:
    time: float
    order: int
    src: Address = field(compare=False)
    dst: Address = field(compare=False)
    data: bytes = field(compare=False)


class SimulatedNetwork:
    """Delivers datagrams between registered endpoints according to NetworkConditions.

    ``now`` is virtual seconds. Nothing happens until you call :meth:`run` (or :meth:`step`).
    """

    def __init__(self, conditions: NetworkConditions = PERFECT, seed: int = 0) -> None:
        self.default = conditions
        self.seed = seed
        self.now = 0.0
        self.stats = NetStats()
        self._links: dict[tuple[Address, Address], NetworkConditions] = {}
        self._rngs: dict[tuple[Address, Address], random.Random] = {}
        self._handlers: dict[Address, Handler] = {}
        self._events: list[_Event] = []
        self._counter = itertools.count()

    # -- setup ------------------------------------------------------------------------------
    def clock(self) -> float:
        return self.now

    def register(self, addr: Address, handler: Handler) -> None:
        self._handlers[addr] = handler

    def unregister(self, addr: Address) -> None:
        self._handlers.pop(addr, None)

    def set_link(self, src: Address, dst: Address, conditions: NetworkConditions) -> None:
        """Override the conditions for one direction of one pair (e.g. a single bad client)."""
        self._links[(src, dst)] = conditions

    # -- traffic ----------------------------------------------------------------------------
    def send(self, src: Address, dst: Address, data: bytes) -> None:
        key = (src, dst)
        # One RNG per directed link, seeded from (seed, src, dst): adding an unrelated client
        # does not change what happens on this link, so experiments stay comparable.
        rng = self._rngs.get(key)
        if rng is None:
            rng = self._rngs[key] = random.Random(f"{self.seed}|{src}->{dst}")
        delays = self._links.get(key, self.default).plan(rng)
        self.stats.sent += 1
        if not delays:
            self.stats.lost += 1
            return
        if len(delays) > 1:
            self.stats.duplicated += 1
        for delay in delays:
            event = _Event(self.now + delay, next(self._counter), src, dst, data)
            heapq.heappush(self._events, event)

    def next_event_time(self) -> float:
        return self._events[0].time if self._events else math.inf

    def step(self) -> bool:
        """Deliver the earliest pending datagram. Returns False if there is none."""
        if not self._events:
            return False
        event = heapq.heappop(self._events)
        self.now = max(self.now, event.time)
        handler = self._handlers.get(event.dst)
        if handler is None:
            self.stats.undeliverable += 1
        else:
            self.stats.delivered += 1
            handler(event.src, event.data)
        return True

    def run(
        self,
        tick: Callable[[], float | None],
        done: Callable[[], bool],
        max_time: float = 600.0,
        max_steps: int = 5_000_000,
    ) -> bool:
        """Advance virtual time until ``done()`` or ``max_time``.

        ``tick()`` is called whenever time advances; it should do periodic work (for example
        ``sender.tick()``) and return the next time it wants to be called (or None). Returns
        True if ``done()`` became true, False if time ran out or nothing was left to happen.
        """
        wake = tick()
        for _ in range(max_steps):
            if done():
                return True
            candidates = [self.next_event_time(), wake if wake is not None else math.inf]
            t = min(candidates)
            if math.isinf(t) or t > max_time:
                return done()
            if self._events and self._events[0].time <= t:
                self.step()  # deliver, then loop (more events may be due at the same instant)
            else:
                self.now = max(self.now, t)
            wake = tick()
        raise RuntimeError("simulation did not settle: is tick() returning a deadline in the past?")
