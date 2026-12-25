"""The rules of a bad network: what can happen to one datagram."""

from __future__ import annotations

import random
from dataclasses import dataclass


@dataclass(frozen=True)
class NetworkConditions:
    """Probabilities (0..1) and delays (seconds) applied independently to every datagram.

    loss        chance the datagram vanishes
    duplicate   chance an extra copy is delivered as well
    reorder     chance the datagram is held back by up to ``reorder_window`` extra seconds, so
                datagrams sent after it can overtake it
    delay_min/delay_max  one-way latency, drawn uniformly (jitter = the spread)
    """

    loss: float = 0.0
    duplicate: float = 0.0
    reorder: float = 0.0
    delay_min: float = 0.0
    delay_max: float = 0.0
    reorder_window: float = 0.05

    def __post_init__(self) -> None:
        for name in ("loss", "duplicate", "reorder"):
            value = getattr(self, name)
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} must be between 0 and 1, got {value}")
        if not 0 <= self.delay_min <= self.delay_max:
            raise ValueError("need 0 <= delay_min <= delay_max")
        if self.reorder_window < 0:
            raise ValueError("reorder_window must be >= 0")

    def plan(self, rng: random.Random) -> list[float]:
        """Decide the fate of one datagram.

        Returns one delivery delay per copy that will arrive: ``[]`` = lost, ``[d]`` = normal,
        ``[d1, d2]`` = duplicated. The number and order of ``rng`` calls is fixed per outcome so
        a given seed always produces the same sequence of fates.
        """
        if rng.random() < self.loss:
            return []
        delay = rng.uniform(self.delay_min, self.delay_max)
        if rng.random() < self.reorder:
            delay += rng.uniform(0.0, self.reorder_window)
        delays = [delay]
        if rng.random() < self.duplicate:
            delays.append(rng.uniform(self.delay_min, self.delay_max) + rng.uniform(0.0, 0.01))
        return delays


PERFECT = NetworkConditions()
