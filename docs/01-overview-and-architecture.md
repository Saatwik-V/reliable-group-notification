# 01 - Overview and architecture

Read this first if you want to *understand* the system. Everything here was checked against the
code in this repository; file names point to where each idea lives.

## What the system does (in one paragraph)

An operator types an alert ("Fire drill at 3pm", priority HIGH). The **server** sends it over UDP to
every connected **client** (or to chosen clients). Each client shows it (colour-coded, beeping for
HIGH) and answers with an **ACK**. If the server does not hear an ACK in time it sends the alert
again, waiting a little longer each time, and after a bounded number of tries it reports the
delivery as **failed** instead of pretending. A client shows each alert **once**, even if the
network delivers or retransmits it several times.

## Concepts in plain language

### Why UDP is unreliable
UDP is "post a letter without a tracking number". You hand a datagram (one self-contained packet)
to the network and it either arrives or it does not. UDP itself gives you **no** acknowledgement,
**no** retransmission, **no** ordering, and may even **duplicate** a packet. Routers drop packets
when queues fill, Wi-Fi corrupts frames, and a laptop sleeping at the wrong moment simply does not
listen. On localhost nothing is lost, which is why a naive UDP program *looks* fine until it meets
a real network. TCP hides all this inside the kernel; if you choose UDP (low latency, one-to-many
sending, full control) you must add reliability yourself. That is what this project does.

### ACK, timeout, retransmit
* **ACK** - the receiver sends back a tiny "I got number 7" message.
* **Timeout** - the sender starts a timer when it sends. If the ACK has not arrived when the timer
  fires, either the alert or the ACK was lost (the sender cannot tell which).
* **Retransmit** - the sender sends the same alert again and restarts the timer. To avoid flooding
  a struggling network it waits **twice as long** each time (*exponential back-off*), up to a cap,
  and gives up after a fixed number of retransmissions (`max_retries`, default 6).

### Why "exactly once" needs de-duplication
If an ACK is lost, the sender retransmits an alert the client *already showed*. The network can also
duplicate packets by itself. The sender can only promise **at-least-once** ("I will keep trying
until I hear back"). To make the user see the alert **once**, the client must remember which
sequence numbers it has already shown and ignore repeats. Two details matter and the original code
got both wrong:
1. The client must **still ACK the duplicate**. Otherwise the lost ACK is never repaired and the
   server keeps retrying until it gives up on a healthy client (gap G1).
2. The memory must not expire by *time* (a late copy would look new) and must be reset when the
   server restarts and numbering starts again (gap G2). We use a bounded memory of the last 1024
   numbers plus a random **session id** that changes at every server start.

There is no such thing as a free "exactly once" over an unreliable link. What you can build is
**at-least-once delivery + idempotent handling** (do nothing the second time), and that is the
standard answer in interviews. One limit remains, the *two generals problem*: if every ACK for an
alert is lost, the server reports FAILED although the client did show it. No protocol can
distinguish "alert lost" from "all ACKs lost".

### RTT and RTO (how long to wait)
* **RTT** (round-trip time): how long from sending the alert until its ACK comes back.
* **RTO** (retransmission timeout): how long we wait before assuming loss.

A fixed RTO is a bad compromise: too short and you resend alerts that were merely slow; too long
and you recover slowly from real loss. So the server measures the RTT of each client and keeps two
running numbers, as TCP does (RFC 6298): `srtt` (smoothed average) and `rttvar` (how much it
wobbles). Then `RTO = srtt + 4 x rttvar`, clamped between 50 ms and 8 s. Three rules from TCP are
reused (`server/rtt.py`, `server/reliability.py`):
* **Karn's rule**: never take an RTT sample from an alert that was retransmitted, because you cannot
  tell which transmission the ACK answers.
* **Back-off**: after a timeout the RTO doubles, and the larger value is remembered for that client
  until a clean measurement arrives (so a suddenly slow path is not hammered).
* **Clamp**: never below `min_rto` or above `max_rto`.

What it buys, measured with the simulator: at 20 % loss the mean time to display is **34 ms** with
the adaptive timeout versus **289 ms** with the original fixed 0.5 s timeout
([results](results/loss_sweep_summary.csv)).

### Priority queue
Alerts have three priorities: HIGH, NORMAL, LOW. NORMAL and LOW alerts can wait in a queue (the
operator "batches" them) and are sent **most urgent first**, first-in-first-out inside a priority.
HIGH alerts bypass the queue and go out immediately. The queue is bounded (NORMAL 500, LOW 200,
HIGH unlimited); when a bounded queue is full, the **oldest** alert of the same priority is dropped
and counted, because a stale "cafeteria open" is less valuable than a fresh one. Implementation:
one `deque` per priority (`server/priority_queue.py`); push, pop and drop-oldest are all O(1). A
**flow-control window** (`max_in_flight`, default 64) limits how many alerts are retransmitting at
once; the rest wait in the queue.

### How the simulator proves the protocol works
On localhost, packets are never lost, so tests that pass there prove nothing. `netsim/` makes the
network bad **on purpose and repeatably**:
* `NetworkConditions` says what can happen to each datagram: drop it, duplicate it, hold it back so
  later ones overtake (reordering), add delay and jitter.
* Every random decision comes from a **seeded** random number generator, one per link. Same seed
  -> same drops -> same result, on every machine.
* `SimulatedNetwork` uses **virtual time**: no sleeping, so "30 simulated seconds of 50 % loss"
  runs in milliseconds, and the tests can run hundreds of scenarios.
* `netsim/scenario.py` plugs the **real** `AlertServer` and `ClientCore` into it. The tests do not
  check a model; they check the production logic.
* `LossyUdpSocket` applies the same rules to a real socket, so the real threads and timers are
  exercised too (integration tests, demo).

The invariants the tests assert for every seed and every loss level (0/10/30/50 %) are in
`tests/test_reliability_under_loss.py`: every delivery ends DELIVERED or FAILED (never stuck);
no client ever shows an alert twice; DELIVERED implies the client really showed it; anything not
shown was *reported* as failed.

## Components

```mermaid
flowchart LR
  subgraph SP["Server process (python -m server.server)"]
    CLI["server/cli.py<br/>operator menu"] --> AS["AlertServer<br/>server/alert_server.py"]
    AS --> Q["AlertQueue<br/>priority_queue.py"]
    AS --> REG["ClientRegistry<br/>client_manager.py"]
    AS --> RS["ReliableSender<br/>reliability.py"]
    RS --> RTT["RttEstimator per client<br/>rtt.py"]
    RX(["receive thread"]) --> AS
    TM(["timer thread"]) --> AS
    CFG["ServerConfig<br/>config.py"] -.-> AS
  end
  subgraph CP["Client process (python -m client.client)"]
    AC["AlertClient<br/>alert_client.py"] --> CC["ClientCore<br/>core.py"]
    CC --> DD["DedupeWindow<br/>dedupe.py"]
    AC --> DISP["display.py<br/>colours + beeps"]
    RXC(["receive thread"]) --> AC
    HB(["heartbeat thread"]) --> AC
  end
  PROTO[["protocol/packet_format.py<br/>binary packets + CRC32"]]
  AS <-->|"UDP datagrams"| AC
  PROTO -.-> AS
  PROTO -.-> AC
```

| Module | Responsibility | Threads / sockets? |
|---|---|---|
| `protocol/packet_format.py` | Encode and strictly decode packets (version, type, priority, session, seq, length, CRC32); selective-ACK payload helpers | none |
| `server/rtt.py` | RFC 6298-style RTT/RTO estimator per client | none |
| `server/reliability.py` | `ReliableSender`: sequence numbers, per-client delivery state, timers, retransmission, give-up, stats | none: gets a `send` function and a `clock` |
| `server/client_manager.py` | `ClientRegistry`: ids, addresses, liveness, per-client priority filter, recipient resolution | none (thread-safe) |
| `server/priority_queue.py` | `AlertQueue`: bounded multi-level queue | none (thread-safe) |
| `server/alert_server.py` | `AlertServer`: ties it together, handles datagrams, liveness, queue dispatch | owns socket + 2 threads |
| `server/cli.py`, `server/server.py` | Operator menu and command-line entry point | stdin |
| `server/config.py` | defaults < `UDPALERTS_*` env < flags, validated | none |
| `client/core.py`, `client/dedupe.py` | Client protocol logic: always ACK, show once, session reset | none |
| `client/alert_client.py` | Socket, JOIN retry, heartbeat, re-join | owns socket + 2 threads |
| `client/display.py` | Colour-coded line, HIGH beeps (unchanged behaviour) | beep thread |
| `netsim/` | Seeded network simulator + scenario runner | virtual / wrapper |

The key design idea: **the logic is separated from the I/O**. `ReliableSender`, `ClientCore`,
`AlertServer.handle_datagram` and `AlertServer.tick` never touch a socket, a thread or the real
clock. The real server wires them to sockets and threads; the tests and benchmark wire them to a
simulated network and a virtual clock.

## Packet format (version 1)

```
 byte:  0   1   2    3     4      5..8      9..12     13..14    15..       last 4
      +---+---+----+-----+------+---------+---------+--------+-----------+--------+
      | U | A | ver| type| prio | session |   seq   | length |  payload  | CRC32  |
      +---+---+----+-----+------+---------+---------+--------+-----------+--------+
        magic   =1   1..7  0..2    u32       u32       u16     <=1024 B    u32
```

Types: JOIN, JOIN_ACK, ALERT, ACK, HEARTBEAT, HEARTBEAT_ACK, LEAVE. Overhead per packet: 15 bytes
header + 4 bytes CRC. `decode()` checks, in order: size, magic, CRC, version, length, type and
priority, and raises only `PacketError`; receive loops use `try_decode()` and drop bad packets (a
counter records them). A fuzz test throws 45 000 random and mutated datagrams at it.

An ACK normally carries nothing, but the client also lists the last up to 8 alert numbers it has
shown (a *selective ACK*, "SACK"). That makes ACK loss cheap: the next ACK repeats the information.

## Life of an alert

```mermaid
sequenceDiagram
  participant Op as Operator
  participant S as Server (ReliableSender)
  participant C1 as Client 1
  participant C2 as Client 2
  Op->>S: send_alert("Fire drill", HIGH)
  Note over S: seq=7. One Delivery per client,<br/>each with its own timer (RTO from that client's RTT estimate)
  S->>C1: ALERT seq=7
  S-xC2: ALERT seq=7 (lost)
  C1->>S: ACK 7
  Note over S: RTT sample for client 1 (sent once, so Karn allows it)
  Note over S: client 2 timer fires
  S->>C2: ALERT seq=7 (retransmit, next timeout doubles)
  C2->>S: ACK 7 (displayed once)
  Note over S: all deliveries DELIVERED -> handle.done
  S-->>Op: "alert #7 delivered=[1,2] failed=[]"
```

When the ACK is lost instead:

```mermaid
sequenceDiagram
  participant S as Server
  participant C as Client
  S->>C: ALERT seq=7
  Note over C: new sequence number: show it
  C-xS: ACK 7 (lost)
  Note over S: timeout
  S->>C: ALERT seq=7 (retransmit)
  Note over C: already seen: do NOT show again,<br/>but DO send the ACK again
  C->>S: ACK 7
```

State of one (alert, client) delivery:

```mermaid
stateDiagram-v2
  [*] --> PENDING: first send, timer armed
  PENDING --> PENDING: timer fires, send again (timeout x2)
  PENDING --> DELIVERED: ACK (or SACK entry) received
  PENDING --> FAILED: max_retries reached, or client evicted / left
  DELIVERED --> [*]
  FAILED --> [*]
```

## Client lifecycle and liveness

* **JOIN** is retried with back-off (0.5, 1, 2, 4, 4 s) until the server answers `JOIN_ACK`
  (which contains the client id and the server's session). Registering twice is harmless.
* Every 2 s the client sends a **HEARTBEAT**; the server answers `HEARTBEAT_ACK` (payload `1` = I
  know you, `0` = I do not, so re-JOIN).
* The server **evicts** a client it has not heard from (any packet counts) for 10 s and fails its
  pending deliveries at once, instead of retransmitting to a dead host.
* If the client hears nothing from the server for 6 s it sends JOIN again. A **server restart** is
  therefore healed automatically, and the new session id makes the client forget its old dedupe
  memory (test: `test_client_rejoins_after_server_restart_and_sees_alert_with_reused_seq`).
* Ctrl-C sends **LEAVE** so the server removes the client immediately.

## Selective messaging
`send_alert(text, priority, client_ids=[1, 3])` sends only to those clients. Each client can also have
a **priority filter** (for example "only HIGH"). Ids that are not connected and clients whose filter
rejected the alert are reported on the alert's handle (`unknown_ids`, `filtered_ids`) and in the
server menu; the original silently ignored them.

## Where to look next
* What changed and why: [02-what-changed.md](02-what-changed.md)
* Run it: [03-build-run-test.md](03-build-run-test.md)
* Trade-offs and limitations: [04-design-decisions.md](04-design-decisions.md)
* Interview preparation: [05-interview-guide.md](05-interview-guide.md)
