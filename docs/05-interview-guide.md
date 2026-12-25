# 05 - Interview guide

How to talk about this project truthfully and well. Every number below comes from a command in this
repository (see [03](03-build-run-test.md) and [results/README.md](results/README.md)); re-run it before an interview so you can say "I ran it this week".

## First, be clear about who did what

* **Original course project (3 people, Computer Networks, PES University):** idea and architecture
  (single UDP port, JOIN/ALERT/ACK, priorities), the client with colours and beeps, the queue
  limits, selective messaging, performance scripts, the explainer video. Commit authors: Ritu Ravish
  (16), Saatwik (25), Varshit Gude (3). **Your part:** the server reliability layer, the priority
  queue, queue-full handling, selective messaging and the performance scripts.
* **The rework on `improve/resume-ready`** was done with an AI coding agent (Claude Code) working from a
  gap analysis that you directed. Say so; it is a normal way to work in 2026 and hiding it is the only
  way it hurts you. What matters is that *you can explain and defend every design choice*. This guide
  and [01](01-overview-and-architecture.md) / [04](04-design-decisions.md) exist so that you can.
* Resume wording that is accurate: "Redesigned the reliability layer of a UDP group-alert system:
  concurrent retransmission with RFC 6298-style adaptive timeouts, duplicate suppression, CRC-checked
  versioned packets, and a seeded network simulator; 301 automated tests, 96 % coverage, CI on Python
  3.10-3.13." (Every clause is verifiable in the repo.) Do **not** write "production ready",
  "scalable to N users" or any latency claim for real networks.

## The 60-second version

> "UDP Alerts is a group alert system over UDP. UDP never confirms delivery, so I built the
> reliability myself: every alert has a sequence number, clients ACK, and the server retransmits with
> exponential back-off using a per-client timeout estimated from measured round-trip times, like TCP.
> Clients drop duplicates so each alert is shown once, and heartbeats let the server notice dead
> clients. Because localhost never loses packets, I wrote a seeded network simulator that drops,
> duplicates, reorders and delays packets, and tested the real server and client code against it:
> with 30 % packet loss in each direction, 99.95 % of alerts are still displayed versus 71 % for plain
> UDP. It's pure Python standard library with about 290 tests."

## The 5-minute version (talk track)

1. **Problem (30 s).** Alerts must reach everyone; UDP gives no guarantee; localhost hides this.
2. **Protocol (90 s).** Draw: server, clients, ALERT(seq) / ACK(seq). Timer per (alert, client).
   Timeout -> resend, wait twice as long, give up after 6 retries and *report* the failure. RTO =
   srtt + 4 x rttvar from measured RTTs, Karn's rule. Client: always ACK, show once (dedupe window +
   session id). Piggy-backed SACK so a lost ACK is repaired by the next. Heartbeats for liveness.
3. **Priority queue (30 s).** HIGH goes straight out; NORMAL/LOW wait in a bounded multi-level queue,
   most urgent first, oldest dropped when full; a window of 64 alerts in flight.
4. **How I know it works (90 s).** Simulator: seeded loss/dup/reorder/delay in virtual time; real code
   under test; invariants at 0/10/30/50 % loss; the regression test for the lost-ACK bug; fuzzing the parser;
   real-socket tests with `LossyUdpSocket`; mutation checks (I broke the code on purpose to see the
   tests fail). Show `loss_sweep.png`.
5. **Honest limits (30 s).** No authentication, the two generals problem, in-memory state, simulator is
   not a real network, scale untested beyond 15 clients.

**Live demo script (2 minutes):** `make demo` and narrate sections 1-5; then open two terminals and
show the server menu with one client, kill -9 the client and show the eviction message.

## Numbers worth remembering (all reproducible)

| Fact | Value | Source |
|---|---|---|
| Tests | 301 passing (Python 3.10, 3.11, 3.12, 3.13) | `make test` |
| Coverage | 96 % (statements + branches) over server/client/protocol/netsim | `make cov` |
| Delivery at 30 % loss each way | naive UDP 70.9 %, this protocol 99.95 % (mean of 20 seeds) | `docs/results/loss_sweep_table.txt` |
| Latency at 20 % loss | adaptive 34 ms vs fixed 0.5 s timeout 289 ms | same |
| Packets per delivery | 2.00 at 0 % loss (alert + ACK), 2.69 at 30 % | same |
| Packet overhead | 15-byte header + 4-byte CRC | `protocol/packet_format.py` |
| Defaults | RTO 0.5 s initially, 50 ms-8 s range, 6 retries, 10 s client timeout, 64 in flight | `server/config.py` |
| Idle server CPU | 2.97 s per 3 s (original) -> under 0.5 s per 2.5 s (test threshold) | `tests/test_entrypoints.py` |

## Questions and answers

### Basics

**1. What does the project do?**
It sends priority-tagged alerts from a server to a group of clients over UDP and makes sure they arrive:
ACKs, retransmissions, duplicate suppression, heartbeats. Clients show colour-coded alerts and beep on HIGH.

**2. Why UDP at all? Why not TCP?**
Partly a course requirement, but also real reasons: one socket serves many receivers, tiny messages, no
head-of-line blocking between clients, and I wanted to understand reliability by building it. I
know TCP would be the simplest production choice (or a broker like MQTT), and my own localhost
benchmark shows TCP is faster on a perfect network. The value of the project is the engineering,
not the protocol choice.

**3. Why is UDP unreliable?**
It is just "send a datagram": no connection, no ACK, no retransmission, no ordering, and routers may drop
or duplicate packets. Anything beyond best-effort must be built by the application.

**4. Walk me through one alert.**
`send_alert` assigns a sequence number, builds a CRC-protected packet, and for each recipient creates
a delivery record with a timer set to that client's RTO. It sends the packet. The client's receive
thread decodes it, checks the sequence number against its dedupe window, shows it if new, and
sends ACK(seq) (always). The server's receive thread matches the ACK to the delivery, marks it
delivered, and takes an RTT sample if the alert was sent only once. If the timer fires first, the
timer thread resends and doubles that delivery's timeout.

**5. What is the difference between ACK, timeout and retransmission?**
ACK = receiver's confirmation; timeout = the sender's decision that it has waited long enough;
retransmission = sending the same data again. The sender cannot tell whether the data or the ACK was lost;
it only knows no ACK came.

### Reliability and protocol

**6. Why do you need dedupe if you already have ACKs?**
Because ACKs make the *sender* repeat when in doubt, and repeats of something already received are inevitable
(lost ACK, slow ACK, network duplicates). Without dedupe the user would see the alert twice. So: at-least-once
delivery + idempotent receiver = effectively once.

**7. Is it exactly-once delivery?**
No, and nothing over an unreliable link can be. Delivery is at-least-once; *display* is at-most-once per
client thanks to dedupe; the combination is "exactly once whenever any ACK gets through". If every ACK for
an alert is lost, the client showed it but the server reports FAILED: the two generals problem.

**8. What was the worst bug in the original code?**
The client dropped duplicate alerts *without ACKing them*. If a first ACK was lost, the server
retransmitted, the client silently ignored it, no ACK ever came, and the server eventually gave up on and
evicted a perfectly healthy client. I reproduced it before fixing it (2 copies sent, 1 ACK received),
fixed it by always ACKing, and added a regression test where half of all ACKs are lost.

**9. How do you choose the timeout?**
Per client, from measured round-trip times: `srtt` is a smoothed average (weight 1/8 for a new sample), `rttvar` a
smoothed deviation (1/4), `RTO = srtt + 4 x rttvar`, clamped to [50 ms, 8 s]. It starts at 0.5 s for a new
client. It is the TCP algorithm (RFC 6298) simplified.

**10. What is Karn's rule and why does it matter?**
Do not take an RTT sample from a packet that was retransmitted, because the ACK could be for either
transmission and you would corrupt the estimate. In `on_ack`: sample only if `delivery.sends == 1`.

**11. Why exponential back-off?**
If the network is congested or the client is down, resending at a constant rate adds load and gains
nothing. Doubling spreads the retries out; it also quickly finds a timeout long enough for a slow path. The cap (8 s)
bounds the wait. The backed-off value is remembered for that client until a clean RTT sample arrives
(RFC 6298 section 5.7), otherwise a suddenly slow path would cause a retransmission storm, because all
the new samples would be ambiguous.

**12. What happens after the maximum number of retries?**
The delivery becomes FAILED, which is logged, counted, shown to the operator and returned on the alert's handle.
We do not retry forever and we do not hide it. With defaults the worst case is about 31 s per delivery if no RTT is known
(0.5+1+2+4+8+8+8) and about 6 s on a fast LAN.

**13. What is a selective ACK and why not a cumulative one?**
A cumulative ACK says "I have everything up to N", which needs one gap-free stream per receiver. My sequence
numbers are global, and clients receive subsets (selective messaging, priority filters), so gaps are normal. Instead each ACK
names the alert and repeats up to 8 recent ones, so a lost ACK is repaired by the next without waiting for a timeout.

**14. What is the session id for?**
Sequence numbers restart at 1 when the server restarts. A client with a long memory of seen numbers would discard new
alerts as duplicates (the original code had this latent problem). The server picks a random 32-bit session at
start-up and puts it in every packet; a client seeing a new session clears its dedupe memory.

**15. Why a CRC? Is it secure?**
CRC32 detects accidental corruption (every single-bit flip, I tested all of them for a real packet). It
is not security: an attacker recomputes it. For authentication you need a MAC with a shared secret
(HMAC-SHA256). I listed that as future work because key distribution is its own problem.
(UDP already has a 16-bit checksum, but it is optional on IPv4 and weak; and I wanted to reject corrupt data at the application level, in tests, and on any path that bypasses the kernel check.)

**16. How does the server know a client died?**
Heartbeats every 2 s; any packet counts; silent for 10 s -> evicted and its pending deliveries are failed at once
instead of retransmitting. A graceful exit sends LEAVE. If the *client* hears nothing for 6 s it assumes
the server restarted and re-JOINs, so both directions heal.

**17. Why not evict a client when one delivery fails?**
The original did. But under heavy loss a healthy client can miss one alert's 7 attempts, so the policy would turn
transient loss into permanent exclusion. Delivery and liveness are different questions.

**18. Can alerts be displayed out of order?**
Yes: alerts are *sent* most-urgent-first but a retransmitted alert can overtake or be overtaken (the demo shows it).
Each alert has its own sequence number and timer; there is no ordering guarantee. If ordering mattered I would
add per-client sequence numbers with a reorder buffer.

**19. How big can a message be and what if it is larger?**
At most 1024 bytes of UTF-8 per datagram (so no IP fragmentation on normal MTUs). `send_alert` raises
`PacketError` for a longer text; the receive buffer is 2048 so nothing is silently truncated (the original truncated at 1024).

### Priority queue

**20. How does the priority queue work, and what is its complexity?**
Three `deque`s, one per priority. `put` appends to the right queue (O(1)); if that queue is at its limit
(NORMAL 500, LOW 200) it first pops the oldest (O(1)). `get` scans three queues in priority order (O(1), constant
number of levels). The original re-sorted the whole list on every insert, O(n log n). A binary heap is the generic
answer but with a fixed, tiny number of levels buckets are simpler and faster.

**21. Why does HIGH bypass the queue and why drop the *oldest*?**
HIGH alerts are urgent, so waiting in a queue behind a flow-control window defeats their purpose (and a
bounded HIGH queue would risk dropping emergencies). For NORMAL/LOW freshness matters more than completeness, so we
drop the oldest and count it; the operator is told. The alternative, dropping the newest, would keep
stale information.

**22. Is there priority inversion or starvation?**
Starvation of LOW is possible if NORMAL arrives faster than it is sent, by design (strict priority). In-flight alerts
are not pre-empted: an alert already being retransmitted continues regardless of priority. I did not add aging
because alerts are operator-driven and low volume; I would add it for a high-volume system.

### Testing and quality

**23. How do you test a network protocol deterministically?**
A seeded simulator. All randomness comes from one `random.Random` per link, seeded from (seed, source,
destination), and time is virtual: an event queue instead of sleeping. The real server and client logic (`AlertServer`,
`ClientCore`) are plugged in because they take `send()` and `clock()` as parameters. The same seed gives bit-for-bit
identical results (a test asserts it), and adding another client does not change what happens on existing links.

**24. What do your loss tests actually assert?**
For 0/10/30/50 % loss and five seeds each: every delivery finishes DELIVERED or FAILED (none stuck); no client
displays an alert twice; DELIVERED implies the client displayed it; anything not displayed was reported FAILED; at
0 % everything is delivered; at 10-30 % loss everything is recovered; at 50 % at least 85 % is delivered and the
rest is reported. I wrote the thresholds from the maths (each of 7 attempts must fail) and then confirmed with
the benchmark, rather than tuning them to the seeds.

**25. How do you know the tests can fail?**
I mutated the code on purpose: removing the CRC comparison, dropping the newest instead of the oldest queue item,
reversing priority order, not ACKing duplicates, disabling dedupe, disabling retransmission. Each made tests fail
(in `test_reliability_under_loss.py`: 8, 46 and 19 failing tests for the last three). Then I restored the code.

**26. What is your coverage and what is not covered?**
96 % of statements and branches. The main gaps are the macOS/Windows beep branches, some error-handling
paths, and `server.main()`, which runs in a subprocess (tested for behaviour, but coverage does not follow
subprocesses).

**27. How do you fuzz the parser?**
45 000 random, mutated and magic-prefixed datagrams, fixed seeds; the assertion is that the only exception type is
`PacketError` and that random bytes are never accepted. Plus exhaustive single-bit-flip and truncation tests on a real packet.

**28. Did the benchmark prove the protocol works on a real network?**
No. It proves it on a simulated one with independent random loss. Real networks have bursty loss, variable
delay, and middleboxes. The honest claim is "the logic is correct under these stated conditions and degrades
gracefully". Running it across two machines with `tc netem` would be the next step.

### Design and engineering judgement

**29. Why did you separate the logic from the sockets?**
So the core can run in tests under virtual time and with fake networks. Otherwise every test would sleep for
real timeouts and could not be reproducible. It also made thread-safety simpler: one lock in the sender, no I/O inside it
except `sendto`, and callbacks run outside the lock.

**30. Thread safety: what could go wrong and how did you handle it?**
Shared state is the registry, the queue and the sender's delivery table and timer heap. The receive thread, the timer
thread and the operator's thread (menu) all touch them. Each class owns its lock; the sender's callbacks run after the lock is released
so they cannot deadlock; stale timer-heap entries are skipped lazily instead of deleted. A test hammers the sender, queue and registry from 8 threads.

**31. What are the weak points of your design?**
No authentication; in-memory state; the global sequence number means no cumulative ACKs; a single receive
thread; heartbeats are themselves lossy so extreme loss can evict a healthy client; unbounded retries are
avoided but a dead client costs retransmissions until its heartbeat timeout. See [04](04-design-decisions.md).

**32. What would you do differently / next?**
HMAC-signed packets; store-and-forward for clients that were offline; per-client cumulative numbering with a
reorder buffer; run on a real multi-host network with induced loss; compare with MQTT QoS 1 as the
industry baseline; maybe `asyncio`. I would also rename the generic package names (`server`, `client`).

**33. How would this scale to 10 000 clients?**
It would not as is. One Python receive thread, per-delivery timers in a heap (fine), but each alert makes
10 000 sends and 10 000 deliveries. I would shard by client group, use multicast or a broker for fan-out,
batch ACKs, and probably move to a compiled language or `asyncio`/`uvloop`. I only measured 15 real clients.

**34. What was hard?**
Getting retransmission state right with concurrency: stale timers, ACK races, the difference between
"failed" and "not displayed", and reproducing a lost-ACK bug deterministically. Also a race in my own test:
the client ACKs *before* it records the alert, so the test must wait for the record. (Found when a test failed
intermittently on Python 3.10; fixed by waiting on a condition rather than sleeping.)

**35. How did you use AI, and how do you know the code is right?**
(Adapt to the truth.) The agent wrote most of the rework after a gap analysis I reviewed; I
check behaviour with the test suite, the benchmark, the demo, and by reading the modules in
[01](01-overview-and-architecture.md)'s order. I can reproduce every number, and I can break the code on purpose
to show what each test protects.

## Behavioural / "what did you do" prompts

* *"What was your contribution?"* Server reliability layer, queue, queue-full handling, selective messaging, performance
  scripts in the team project; then I led the reliability redesign: found the lost-ACK/dedupe bug, replaced the global
  blocking sender with a concurrent adaptive one, built the simulator and tests.
* *"A time you found a bug."* Question 8.
* *"A disagreement/trade-off."* Evict on failure vs on heartbeat (Q17); or keep stdlib-only instead of adding Protobuf (D2).
* *"What are you proud of?"* That the claims are measured and reproducible, and that the known limits are written down.

## Glossary

| Term | Meaning |
|---|---|
| datagram | one self-contained UDP packet |
| ACK | acknowledgement: "I received number N" |
| SACK | selective acknowledgement: an ACK that also lists other received numbers |
| retransmission | sending the same packet again |
| RTT | round-trip time: send -> ACK arrives |
| srtt / rttvar | smoothed RTT / smoothed RTT deviation |
| RTO | retransmission timeout: how long to wait before resending |
| exponential back-off | doubling the wait after every timeout |
| Karn's rule | do not measure RTT from retransmitted packets |
| spurious retransmission | resending a packet that was not actually lost (just slow) |
| idempotent | doing it twice has the same effect as doing it once |
| at-least-once / at-most-once / exactly-once | delivery guarantees; the last is not achievable by the network alone |
| two generals problem | with unreliable messages you can never be certain both sides agree |
| session id | random number identifying one server run; changes on restart |
| heartbeat | periodic "I am alive" message |
| eviction | removing a silent client from the registry |
| CRC32 | 32-bit checksum that detects accidental corruption (not a security feature) |
| MAC / HMAC | keyed checksum that proves who sent a message (what you would add for security) |
| fuzzing | feeding random/malformed input to find crashes |
| sans-IO | design where protocol logic does no I/O itself, so it can be tested with fakes |
| virtual time | a simulated clock that jumps to the next event instead of waiting |
| flow control (window) | limit on how many unfinished items are in flight |
| head-of-line blocking | one slow/lost item delaying the ones behind it (TCP does this per connection) |
| mutation testing (manual) | breaking the code on purpose to check that tests fail |
