# 04 - Design decisions, alternatives, trade-offs and limitations

Each decision: what was chosen, what else was possible, why this one, and what it costs.

## D1. Keep UDP, add reliability ourselves (do not switch to TCP)
* **Alternatives:** TCP (one connection per client); a message broker (MQTT, Redis pub/sub).
* **Why UDP:** it is the course topic and the point of the project (build reliability from first
  principles); one datagram socket serves any number of clients; no per-client connection state in
  the kernel; the alerts are tiny.
* **Cost:** we re-implement part of what TCP gives for free, and we do it worse in places (no
  congestion control, no ordering). On a perfect localhost network the reliability layer is
  slower than TCP in this Python implementation: still well under a millisecond, but roughly 5-20x
  the median of naive UDP or TCP (two runs here gave 0.15 ms and 0.43 ms for UDP Alerts against
  about 0.02 ms for TCP, per alert to 5 clients; the committed run is
  [localhost_latency_table.txt](results/localhost_latency_table.txt)). In production you would use a broker or
  TCP/QUIC. Say so in an interview; it shows judgement.

## D2. A new binary packet format instead of the text one
* **Alternatives:** keep `TYPE|SEQ|PRIORITY|DATA`; JSON; Protocol Buffers.
* **Chosen:** fixed 15-byte header + payload + CRC32 using `struct`.
* **Why:** a delimiter-based text format cannot carry a `|` robustly in every field, has no length
  or checksum, and cannot be validated strictly. A length-prefixed binary format is unambiguous,
  smaller, and trivially fuzzable. Protobuf would add a dependency (the runtime is stdlib-only by design).
* **Cost:** not human-readable on the wire (use `decode()` in a REPL or Wireshark's raw view);
  versions must match (the header has a version byte, so a future v2 can be rejected cleanly).

## D3. CRC32, not a MAC
* CRC32 catches accidental corruption (it detects every single-bit error, proved in a test, and all
  bursts up to 32 bits). It does **not** stop an attacker, who can recompute it.
* **Alternative:** HMAC-SHA256 with a shared key from the environment (would need the "fail fast on
  missing secret" pattern). Not done: it expands scope, and key distribution is a project in itself.
  It is listed as future work. Until then: the server binds to **127.0.0.1** by default and the docs
  warn about `--host 0.0.0.0`.

## D4. At-least-once + idempotent receiver (not "exactly once")
* See [01](01-overview-and-architecture.md#why-exactly-once-needs-de-duplication). The sender repeats;
  the client suppresses duplicates. The client ACKs *every* copy.
* **Dedupe memory** is the last 1024 sequence numbers (LRU), not "everything" (unbounded) and not
  "last 10 s" (the original; a late copy would look new). Limit: if more than 1024 *newer* alerts
  arrive between an alert's first send and its last retransmission, a very late copy would be shown
  again. With a worst-case retry lifetime of about 30 s that would need > 30 alerts per second.
* The server's **session id** (random 32 bits at start-up) lets a client notice a restart and reset.
  Limit: a delayed packet from the previous session arriving after the new one could flip the client's
  session back once; the effect is a possible extra display, never a lost alert.

## D5. Per-client RTT estimation and per-delivery back-off
* **Alternatives:** fixed timeout (original; kept as `adaptive_rto=False` for the benchmark); one
  global RTO; fixed exponential schedule.
* **Chosen:** a `RttEstimator` per client (RFC 6298 formulas), a timer per delivery that doubles on
  each timeout, Karn's rule, and `escalate()` so that a timed-out RTO is remembered by the client's
  estimator until a clean sample arrives.
* **Why:** clients differ (wired vs Wi-Fi); a single timeout fits none. Measured: adaptive wins
  clearly on latency and never loses on delivery ([results](results/loss_sweep_summary.csv)).
* **Deviations from TCP** (deliberate simplifications): min RTO 50 ms instead of 1 s; clock
  granularity fixed at 1 ms; ACK samples only from the *primary* sequence number, never from SACK extras.
* **Cost:** with the adaptive timer on a very fast LAN (RTT ~ 1 ms) the RTO sits at the 50 ms floor.
  If a packet is merely *reordered* by more than that, the sender retransmits needlessly (a "spurious
  retransmission"; harmless because of dedupe, visible as 1 retransmission in a 0-loss run of the
  scenario with reordering).

## D6. Selective ACKs by piggy-backing recent sequence numbers (not cumulative ACKs)
* **Cumulative ACK** ("I have everything up to N") only works with one gap-free stream per client.
  Here sequence numbers are **global** and clients receive subsets (selective messaging, priority
  filters), so there would be gaps by design.
* **Chosen:** each ACK names the alert it answers and repeats up to 8 recently shown numbers. A lost
  ACK is usually repaired by the next one, without waiting for a timeout.
* **Cost:** 4 bytes per extra entry; the redundancy is "best effort", not a TCP-style SACK block
  algorithm.

## D7. Sans-IO core + thin I/O shell
* `ReliableSender`, `ClientCore`, `AlertServer.handle_datagram/tick` have no sockets, threads or
  `time.time()`. The real program injects a socket and `time.monotonic`; tests inject a simulated
  network and a virtual clock.
* **Alternative:** `asyncio`, or threads everywhere with `time.sleep` in tests.
* **Why:** determinism and speed. Hundreds of loss scenarios run in seconds and are reproducible.
  `asyncio` was rejected to keep the code readable for a student audience and because the
  blocking-socket-with-timeout thread model is what the course taught.
* **Cost:** two extra layers to explain (but the same idea in both server and client).

## D8. Threads: one receive loop, one timer loop (server)
* One thread blocks on `recvfrom` (0.1 s timeout so it can stop promptly); one thread sleeps until
  the next retransmission deadline or until woken by a new alert. Shared state is protected by locks
  (`RLock` in the sender and registry, `Lock` in the queue). Callbacks run **outside** the sender's
  lock so they cannot deadlock it.
* **Limit:** Python's GIL and a single receive thread cap throughput. 15 clients x 20 simultaneous
  alerts (300 deliveries) completed in about 0.04 s on localhost; scaling to thousands of clients
  was **not** tested.

## D9. Failure policy
* A delivery that exhausts its retries is **FAILED and reported** (log, handle, menu, counters). The
  client is **not** removed for that alone (the original removed it). Removal happens when
  heartbeats stop (10 s) or the client says LEAVE.
* **Why:** under 50 % loss a healthy client can legitimately miss one alert's 7 attempts
  (the benchmark at 50 % loss reports about 2 % of deliveries as failed with the default 6 retries)
  - evicting it for that would turn transient loss into permanent exclusion. Liveness is a separate question from delivery.
* **Cost:** a dead client costs retransmissions until its heartbeat timeout fires; `abandon_client`
  stops them at that moment.

## D10. Queue policy: HIGH bypasses the queue; full queue drops the oldest of the same priority
* Kept from the original design. HIGH is never queued (unbounded would hide a flood); NORMAL/LOW
  are bounded (500/200).
* **Alternative:** drop the *newest* (tail drop), or block the producer (back-pressure).
* **Why oldest:** for alerts, freshness beats completeness. Each drop is counted and logged and the
  menu tells the operator.
* **Flow control:** `max_in_flight` (64) stops the server from retransmitting an unbounded number of
  alerts at once; the rest wait in the queue, most urgent first. There is no pre-emption: an alert
  already in flight is not slowed down by a later HIGH one (HIGH goes out at once regardless).

## D11. Configuration
* Defaults < `UDPALERTS_*` environment variables < command-line flags; everything validated at start-up
  (`server/config.py`). **No secrets exist** in the project; `.env.example` documents tuning knobs
  and the procedure to follow if a secret is ever added (placeholder in `.env.example`, real value in an
  untracked `.env`, code that fails fast when it is missing, `openssl rand -base64 48` to generate).

## D12. Keeping package names `server`, `client`, `protocol`
* They are generic and would collide in a larger environment; a package `udpalerts/` would be tidier.
  They were kept so that `python -m server.server` / `python -m client.client` (the original
  commands, used in the README, the video and by teammates) still work. Renaming is a mechanical
  follow-up.

## D13. Removing the old `performance/` scripts instead of porting them
* They tested the removed API and several were demos that printed "PASSED" (they were not
  assertions). Everything they checked is now an assertion in `tests/` (queue limits and order,
  selective delivery, packet parsing, end-to-end delivery). Their *recorded output* is preserved in
  `docs/results/legacy/` with a warning; the scripts remain in git history.

## Known limitations (be upfront about these)

1. **No authentication or encryption.** Anyone who can send UDP to the server can JOIN and receive
   alerts, or send fake ACKs *for addresses they can spoof*. Run it on loopback or a trusted LAN.
2. **Failed does not mean "not shown".** If all ACKs for an alert are lost the client displayed it
   but the server reports FAILED (two generals problem). In the sweep at 50 % loss, 99.10 % of
   alerts were displayed while 2.1 % of deliveries were reported failed.
3. **Server state is in memory.** A server restart loses queued alerts and the client list (clients
   re-join automatically within ~6 s; queued alerts are gone).
4. **An alert sent when no client is connected goes nowhere** (it is reported as "no recipients").
   There is no store-and-forward for late joiners.
5. **No congestion control, no ordering.** Alerts of one priority are *sent* in order but may be
   *displayed* in a different order after retransmissions (visible in the demo).
6. **IPv4 only**, single UDP port, payload <= 1024 bytes (UTF-8), sequence numbers wrap at 2^32.
7. **Scale not measured**: at most 15 real clients and 5 simulated clients in the benchmarks.
8. **Latency numbers from the simulator are virtual time** under an assumed one-way delay of 5-15 ms;
   they illustrate the protocol, they are not measurements of a real network. The naive baseline in
   the simulator never retries by definition.
9. **TCP was compared only at 0 % loss** (injecting loss into kernel TCP needs root tools such as
   `tc netem`).
10. **Tested platforms:** Ubuntu 24.04 with Python 3.10-3.13. macOS, Windows and real networks were not
    tested here.
11. **Heartbeats are plain UDP too**: with extreme loss a healthy client can be evicted by mistake
    (it re-joins on its next heartbeat reply of "unknown"; ids change when that happens).
12. The CLI is a text menu; there is no GUI/web UI.

## Ideas for future work (not done)
HMAC-signed packets with a key from the environment; store-and-forward for offline clients; per-client
cumulative sequence numbers; rate limiting for JOIN; IPv6; metrics endpoint; packaging under a unique
namespace; running the benchmark on two real machines with `tc netem`.
