"""
Deterministic lossy-network simulation (no root, no kernel tricks).

UDP on localhost almost never loses packets, so you cannot see a reliability protocol work
without *making* the network bad. This package does that in two ways that share one set of rules
(:class:`NetworkConditions`) and one seeded random number generator per link:

* :class:`SimulatedNetwork`  - virtual time. No sleeping, no threads: a test that simulates
  minutes of 50 % packet loss finishes in milliseconds and gives the same result every run.
* :class:`LossyUdpSocket`    - wraps a real UDP socket and damages the datagrams it sends, so the
  real server and client code (threads, timers, sockets) can be exercised too.

Both take a ``seed``: same seed + same traffic = same drops, duplicates, reorders and delays.
"""

from netsim.conditions import NetworkConditions
from netsim.lossy_socket import LossyUdpSocket
from netsim.virtual import SimulatedNetwork

__all__ = ["LossyUdpSocket", "NetworkConditions", "SimulatedNetwork"]
