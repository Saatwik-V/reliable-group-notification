# Reliable Group Notification System

Priority-aware group alerts over **UDP sockets**, with an application-level reliability layer (acknowledgements and retransmission). Written in Python using only the standard library.

> **Team project** (this is a fork). **My contribution (Saatwik):** work on the server reliability layer, priority queue, queue-full handling, selective client messaging and performance scripts.

## Features
- **ACK-based reliability:** the server retransmits unacknowledged alerts (0.5 s timeout, bounded retries) and reports a failure when retries are exhausted.
- **Priority queue:** HIGH, NORMAL and LOW alerts.
- **Selective messaging:** send to chosen clients.
- **Client output:** colour-coded alerts, with beeps for HIGH priority.

## Architecture

```
                 UDP port 5000
 Server  ── ALERT | seq | priority | data ──>  Clients
         <───────── ACK | seq ──────────────
         <───────── JOIN ──────────────────
```

Packet format: `TYPE|SEQ|PRIORITY|DATA`. Details: [architecture](reports/ARCHITECTURE.md) and [design](reports/DESIGN.md).

## Run
Requires Python 3. From the repository root:

```bash
python -m server.server     # terminal 1
python -m client.client     # one per additional terminal
```

## Testing

```bash
python performance/test_runner.py       # functional checks
python performance/stress_test.py       # concurrent clients on localhost
python performance/comparison_test.py   # simulation of delivery with and without ACKs
```

A recorded localhost run with 15 clients and 20 messages logged 300 acknowledgements and 100% delivery ([results](performance/stress_test_results.json)). The comparison script **simulates** packet loss with random probabilities, so its delivery rates are illustrative and are not network measurements.

## Layout

```
server/        server, reliability, client manager, priority queue
client/        client and helpers
protocol/      packet format
performance/   test and benchmark scripts with results
reports/       design and implementation notes
```

Academic project, PES University.
