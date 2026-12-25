"""
Round-trip-time estimation and retransmission timeout (RTO).

This is a simplified version of RFC 6298 ("Computing TCP's Retransmission Timer"). The idea:

* Measure how long an ACK takes to come back (the *sample*).
* Keep a smoothed average of the samples (``srtt``) and of how much they wobble (``rttvar``).
* Wait ``srtt + 4 * rttvar`` before assuming a packet was lost. A calm network gets a short
  timeout (fast recovery); a jittery one gets a longer timeout (fewer false alarms).
* Every time a timeout fires, double the timeout (exponential back-off) so we do not flood a
  congested or dead path. A fresh good sample brings it back down.

Differences from TCP's RFC 6298 (kept simple on purpose): the lower bound is configurable and much
smaller than TCP's 1 second (alerts on a LAN should recover in milliseconds), and the clock
granularity term G is a fixed 1 ms.
"""

from __future__ import annotations

ALPHA = 1 / 8  # weight of a new sample in srtt (RFC 6298 section 2)
BETA = 1 / 4  # weight of a new deviation in rttvar
K = 4  # how many "deviations" of safety margin to add
GRANULARITY = 0.001  # G, seconds


class RttEstimator:
    def __init__(
        self,
        initial_rto: float = 0.5,
        min_rto: float = 0.05,
        max_rto: float = 8.0,
        adaptive: bool = True,
    ) -> None:
        if not 0 < min_rto <= initial_rto <= max_rto:
            raise ValueError("need 0 < min_rto <= initial_rto <= max_rto")
        self.min_rto = min_rto
        self.max_rto = max_rto
        self.adaptive = adaptive
        self.srtt: float | None = None
        self.rttvar: float = 0.0
        self.rto: float = initial_rto
        self.samples = 0

    def sample(self, rtt: float) -> None:
        """Feed one RTT measurement (seconds). Use only for packets sent exactly once (Karn)."""
        if rtt < 0:
            return
        self.samples += 1
        if not self.adaptive:
            return  # fixed-timeout mode (used by the benchmark to show what adaptivity buys)
        if self.srtt is None:  # first measurement
            self.srtt = rtt
            self.rttvar = rtt / 2
        else:
            # rttvar must be updated BEFORE srtt, using the old srtt (RFC 6298 section 2.3).
            self.rttvar = (1 - BETA) * self.rttvar + BETA * abs(self.srtt - rtt)
            self.srtt = (1 - ALPHA) * self.srtt + ALPHA * rtt
        self.rto = self._clamp(self.srtt + max(GRANULARITY, K * self.rttvar))

    def backoff(self) -> float:
        """A timeout fired: double the RTO (capped) and return the new value."""
        self.rto = self._clamp(self.rto * 2)
        return self.rto

    def backed_off(self, rto: float) -> float:
        """The value ``rto`` doubled (and capped). Does not change the estimator."""
        return self._clamp(rto * 2)

    def escalate(self, rto: float) -> None:
        """Remember that ``rto`` seconds was too short for this peer (a timeout fired).

        RFC 6298 section 5.7: the backed-off timer is kept until a fresh measurement arrives.
        We take the max rather than doubling again, so ten alerts that time out together push
        the estimate up once, not ten times.
        """
        self.rto = self._clamp(max(self.rto, rto))

    def _clamp(self, value: float) -> float:
        return max(self.min_rto, min(self.max_rto, value))
