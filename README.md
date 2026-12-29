<picture>
  <source media="(max-width: 640px)" srcset="docs/assets/banner-phone.svg">
  <img src="docs/assets/banner.svg" width="100%" alt="UDP Alerts: priority-aware group alerts over UDP that retry until clients acknowledge">
</picture>

<p align="center">
<br>
<b>Computer Networks project, PES University</b> &nbsp;·&nbsp; <b>MIT licence</b> &nbsp;·&nbsp; <a href="https://udp-alerts-demo.vercel.app"><b>Live demo</b></a> &nbsp;·&nbsp; <a href="#quick-start">Quick start</a> &nbsp;·&nbsp; <a href="docs/README.md">Docs</a>
</p>

# UDP Alerts

**Priority-aware group alerts over UDP, with acknowledgements, adaptive retransmission and duplicate suppression, written in pure Python (standard library only).**

UDP never tells you whether a packet arrived. This project sends alerts (HIGH / NORMAL / LOW) from one server to many clients and makes sure they arrive, or reports honestly that they did not, even when the network drops, duplicates or reorders packets. A seeded network simulator lets the tests *prove* that, instead of hoping.

## Why it matters

Localhost never loses packets, so a naive UDP program looks perfect until it meets a real network. At 30 % packet loss in each direction, plain fire-and-forget UDP delivered **70.9 %** of alerts in the simulation; this protocol delivered **99.95 %** (mean of 20 random networks, [details](docs/results/README.md)). Getting from the first number to the second is the project: timers, RTT estimation, retransmission, de-duplication, liveness and a test setup that can reproduce bad networks exactly.

## Try it in your browser

**[Open the live demo](https://udp-alerts-demo.vercel.app)**: drag the packet loss and watch the same alerts cross the same bad network twice, once as plain UDP and once with this protocol's acknowledgements and retries. It is six short sections you move through with tabs, Back/Next or the arrow keys (a "Guide me" tour walks through them), and each one is built so you can check that it is not just an animation:

<a href="https://udp-alerts-demo.vercel.app"><img src="docs/assets/web-demo.jpg" width="100%" alt="The demo's first section: at 30% loss plain UDP shows 20 of 32 alerts and UDP Alerts shows 32 of 32"></a>

| Section | What you do |
|---|---|
| **Race** | Drag the loss, change the number of clients, crash the last one, or change the protocol's own settings (`ReliabilityConfig`: first timeout, retries, adaptive timeout) and add duplicated packets. |
| **One alert** | Step through one real alert's datagrams, or play them all: lost, timed out, resent, acknowledged. |
| **Crash** | Switch a client off and change the number of resends and the first timeout: the bars show how long the server waits, then it reports what it could not deliver. |
| **Packets** | Every datagram of the run is drawn and listed; click one to see its real bytes, decoded by [`protocol/packet_format.py`](protocol/packet_format.py), with the CRC-32 recomputed in JavaScript. Flip a bit and the real decoder rejects it. **Break it:** turn off duplicate suppression and alerts are shown twice. |
| **Loss rates** | Five random networks at every loss rate, computed in your browser as you watch. |
| **Proof** | The CI evidence, the 24 Python files the page loaded with SHA-256 hashes computed in your browser (they match the repository at the commit shown), and a Python prompt connected to the loaded modules. |

<a href="https://udp-alerts-demo.vercel.app"><img src="docs/assets/web-stages.jpg" width="100%" alt="Four sections of the demo: following one alert, a crashed client, an opened datagram, and the proof tiles"></a>

<sub>One alert, Crash, Packets and Proof.</sub>

The code in [`protocol/`](protocol/), [`server/`](server/), [`client/`](client/) and [`netsim/`](netsim/) runs unchanged in the page through Python compiled to WebAssembly, and a CI job checks that it gives byte-for-byte the same results as CPython. The network is the project's simulator, not a real one; the section below on real packet loss is the real-socket test. Page source: [`web/`](web/).

https://github.com/user-attachments/assets/7d45db29-dfe9-4e45-abcf-3465a089d8d2

<sub>About 70 seconds, no sound, a screen recording of the demo as it is now: the race at 30 % then 50 % loss, one alert played through its retries, a crashed client with fewer resends, a packet opened and a bit flipped, the loss sweep, and the proof tiles.</sub>

## Watch the walkthrough

https://github.com/user-attachments/assets/dc38fa90-c962-46d6-aa32-beeca90e518d

<sub>About 90 seconds: the problem, the approach, how it fits together, a recorded `make demo` run (priority queue, selective messaging, retries on a lossy link, a crashed client) and the loss sweep. Every log line and number comes from [docs/results/](docs/results/).</sub>

## Features

<table>
  <tr>
    <td width="33%" valign="top"><h3>Retries until heard</h3>Per-client adaptive timeout (RFC 6298 style) with exponential back-off, Karn's rule and a bounded number of retries. Failures are <i>reported</i>, never hidden.</td>
    <td width="33%" valign="top"><h3>Shown exactly once</h3>Clients ACK every copy but display each alert once (bounded dedupe window + server session id), so a lost ACK cannot cause a double alert or an endless retry.</td>
    <td width="33%" valign="top"><h3>Urgent first</h3>HIGH goes out immediately; NORMAL and LOW wait in a bounded O(1) priority queue (oldest dropped when full) behind a flow-control window.</td>
  </tr>
  <tr>
    <td valign="top"><h3>Send to some</h3>Alerts to everyone, chosen client ids, or per-client priority filters. Unknown ids are reported.</td>
    <td valign="top"><h3>Robust protocol</h3>Versioned binary packets with CRC32. Corrupt, truncated or unknown packets are dropped safely (fuzz-tested).</td>
    <td valign="top"><h3>Self-healing</h3>JOIN retries, heartbeats, eviction of silent clients, automatic re-join after a server restart. Colour-coded alerts and HIGH beeps as before.</td>
  </tr>
</table>

Also: concurrent in-flight alerts, `logging`, command-line / environment configuration, graceful shutdown, no import side effects, no secrets, CI on Python 3.10-3.13.

## How it works

<picture>
  <source media="(max-width: 640px)" srcset="docs/assets/flow-phone.svg">
  <img src="docs/assets/flow.svg" width="100%" alt="Server with a priority queue sends ALERT packets to clients, clients answer with ACK, and unacknowledged alerts are retransmitted after an adaptive timeout">
</picture>

```mermaid
flowchart LR
  OP["Operator menu"] --> S
  subgraph S["AlertServer"]
    Q["priority queue<br/>HIGH / NORMAL / LOW"] --> RS["ReliableSender<br/>timers, RTO, retries"]
    REG["client registry<br/>heartbeats"] --> RS
  end
  RS -- "ALERT seq=7" --> C1["Client 1"]
  RS -- "ALERT seq=7" --> C2["Client 2"]
  C1 -- "ACK 7" --> RS
  C2 -. "ACK lost: server resends,<br/>client re-ACKs, shows once" .-> RS
```

A walk-through with sequence diagrams, the packet layout and every design decision is in [docs/01-overview-and-architecture.md](docs/01-overview-and-architecture.md).

## Quick start

Needs Python 3.10 or newer (tested on Ubuntu 24.04 with 3.10-3.13; the same commands are expected to work on macOS, which could not be tested here). No runtime dependencies.

```bash
git clone https://github.com/Saatwik-V/reliable-group-notification.git
cd reliable-group-notification
python3 -m venv .venv && source .venv/bin/activate
python -m pip install -e ".[dev]"      # only needed for tests, lint and the chart

make demo                              # 10 s: server + 3 clients, one on a 30 %-loss link
```

By hand, in separate terminals:

```bash
python -m server.server                # prints a menu: send to all, selective, batch queue, status...
python -m client.client                # run in 2-3 more terminals (add --no-sound to silence beeps)
```

Options: `python -m server.server --help` (host, port, timeouts, retries; also `UDPALERTS_*` environment variables, see [`.env.example`](.env.example)). The server listens on `127.0.0.1:5000` by default. There is **no authentication**: do not expose it to an untrusted network.

Step-by-step guide for macOS and Ubuntu with expected output and troubleshooting: [docs/03-build-run-test.md](docs/03-build-run-test.md).

## Testing

```bash
make check      # ruff lint + secret scan + 301 tests (about 35 s)
make cov        # coverage: about 96 % of statements and branches (95.6 % in CI; fails under 85 %)
```

What is tested: packet round trips, every single-bit corruption rejected, 45 000 fuzz inputs; the queue's ordering and overflow; RTT maths; the sender's timers against a hand-cranked clock; **the real server and client under 0 / 10 / 30 / 50 % packet loss, duplication, reordering and delay with fixed seeds** (every delivery resolves, nothing is displayed twice, failures are reported); real UDP sockets with injected loss, server restarts and crashed clients; the two programs as subprocesses; the secret scanner itself.

## Results

Measured by `make bench` (raw CSV, chart and scripts are in [`docs/results/`](docs/results/README.md)). Simulated network: 5 clients, 40 alerts, one-way delay 5-15 ms, loss in both directions, 20 random seeds per point.

| packet loss | plain UDP delivered | UDP Alerts delivered | mean time to display | same with the original fixed 0.5 s timeout |
|---|---|---|---|---|
| 0 % | 100 % | 100 % | 10 ms | 10 ms |
| 10 % | 90.5 % | 100 % | 19 ms | 110 ms |
| 30 % | 70.9 % | 99.95 % | 102 ms | 623 ms |
| 50 % | 49.6 % | 99.10 % | 1.0 s | 2.1 s |

![delivery rate and latency versus packet loss](docs/results/loss_sweep.png)

### The same test with real packet loss

The table above is simulated. [`tools/real-loss-ci.sh`](tools/real-loss-ci.sh) repeats the comparison on a GitHub Actions runner with the real `AlertServer` and `AlertClient` over real UDP sockets on the loopback interface, while the Linux kernel drops packets in both directions with `tc netem` (CI job *Real packet loss*, [`benchmarks/real_loss.py`](benchmarks/real_loss.py), [the run these numbers come from](https://github.com/Saatwik-V/reliable-group-notification/actions/runs/52326037004)). 4 clients, 30 alerts, 5 repeats per row, so 600 alerts per row; the kernel's own counters say it dropped 10.9 %, 31.7 % and 50.7 % of the packets on the interface.

| netem loss rule | plain UDP shown | UDP Alerts shown | UDP Alerts retransmissions |
|---|---|---|---|
| 10 % | 531 / 600 (88.5 %) | 600 / 600 | 72 |
| 30 % | 418 / 600 (69.7 %) | 600 / 600 | 315 |
| 50 % | 272 / 600 (45.3 %) | 596 / 600 (99.3 %) | 653 |

One CI run, not a benchmark suite: the numbers move from run to run, and at 50 % loss the slowest repeat took 34 s. Nothing was displayed twice.

Caveats, stated plainly: the first table is a **simulation** (virtual time, independent random loss); the second is real kernel loss on one machine's loopback interface, not a real multi-host network. At 50 % loss about 2 % of deliveries are *reported* failed although some of those alerts were in fact displayed (every ACK was lost; the "two generals" problem). On a perfect localhost the reliability layer costs about 0.15-0.4 ms per alert versus about 0.02 ms for a bare socket or TCP (wall-clock, machine dependent). The old project's recorded results are kept under `docs/results/legacy/` with a warning; one of them came from invented probabilities.

## Limitations

No authentication or encryption (CRC32 detects accidents, not attackers); server state is in memory; no store-and-forward for offline clients; no ordering guarantee between alerts; IPv4 only; payload up to 1024 bytes; scale tested only to 15 real clients; not tested on macOS, Windows or a real multi-host network. Details and rationale: [docs/04-design-decisions.md](docs/04-design-decisions.md).

## Project structure

```text
protocol/packet_format.py   wire format: encode / strict decode / CRC32 / SACK payload
server/
  alert_server.py           AlertServer: sockets, threads, JOIN/ACK/heartbeat handling, queue dispatch
  reliability.py            ReliableSender: timers, retransmission, give-up, stats (no I/O)
  rtt.py                    RTT / RTO estimator (RFC 6298 style)
  client_manager.py         ClientRegistry (liveness, filters, recipient resolution)
  priority_queue.py         AlertQueue (bounded multi-level queue)
  config.py  cli.py  server.py   configuration, operator menu, entry point
client/
  core.py  dedupe.py        client protocol logic: always ACK, show once (no I/O)
  alert_client.py           sockets, JOIN retry, heartbeat, re-join
  display.py  client.py     colours + beeps, entry point
netsim/                     seeded network simulator + scenario runner
benchmarks/                 loss_sweep.py, localhost_latency.py
examples/demo.py            `make demo`
tests/                      301 tests
docs/                       00-05 documentation, results/, assets/
scripts/check-no-secrets.sh offline secret scan (also run in CI)
reports/                    original course reports, kept as written
.github/workflows/ci.yml    ruff + secret scan + pytest on Python 3.10-3.13
```

## Documentation

Start at [docs/README.md](docs/README.md): gap analysis, architecture, every change and why, build/run/test guide, design decisions, and an interview guide.

## Credits

A Computer Networks course project at PES University by **Ritu Ravish**, **Saatwik V** and **Varshit Gude**. The original design, client, queue limits, selective messaging and performance scripts come from that project. The reliability redesign, network simulator, tests, benchmarks, CI and documentation in this version are listed in [docs/02-what-changed.md](docs/02-what-changed.md).

## Licence

MIT, see [LICENSE](LICENSE).
