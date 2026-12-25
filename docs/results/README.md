# Results: what each file is, how it was made, how to read it

Everything in this folder is produced by a script in this repository; nothing was typed in by hand.

| File | Produced by | Deterministic? | What it shows |
|---|---|---|---|
| `loss_sweep_raw.csv` | `python -m benchmarks.loss_sweep` | **yes** (seeded) | one row per (variant, loss, seed): 420 runs |
| `loss_sweep_summary.csv` | same | yes | averages over 20 seeds per (variant, loss) |
| `loss_sweep_table.txt` | same | yes | the summary as a table (what the README quotes) |
| `loss_sweep.png` | same | yes | chart: delivery rate and latency versus loss |
| `localhost_latency.json` | `python -m benchmarks.localhost_latency` | no (wall clock) | overhead on a perfect network + raw samples + the 15 x 20 stress case |
| `localhost_latency_table.txt` | same | no | the same, as text |
| `demo_output.txt` | `python -m examples.demo --no-color` | roughly (real timers) | transcript of the demo |
| `legacy/` | the **original** `performance/` scripts (commit `b049163`) | - | old outputs kept for the record; see warning below |

## Experiment 1: loss sweep (the main result)

* **Setup:** 5 clients, 40 alerts, one alert every 50 ms, one-way delay uniform 5-15 ms, loss applied
  to every datagram independently in both directions, 20 different random seeds per cell. The real
  `AlertServer` and `ClientCore` run over `SimulatedNetwork` in virtual time (`netsim/scenario.py`).
* **Variants:** `naive` = fire-and-forget UDP (what the project started from: send once, no ACK);
  `fixed-rto` = this protocol but with the original constant 0.5 s timeout (no RTT estimation);
  `reliable` = this protocol with the adaptive timeout.
* **Reading the table** (`loss_sweep_table.txt`): `delivered %` = share of (alert, client) pairs the
  client actually displayed (mean over seeds), `min %` = the worst seed, `lat ms` = mean time from
  the server submitting the alert to the client displaying it, `pkts/deliv` = datagrams on the wire per
  delivery (2.0 = one alert + one ACK, the minimum for the reliable variants), `failed` = deliveries per
  run (of 200) that the server *reported* as failed.

Key numbers (copied from `loss_sweep_table.txt`):

| loss | naive delivered | reliable delivered | reliable mean latency | fixed-timeout mean latency | datagrams per delivery (reliable) |
|---|---|---|---|---|---|
| 0 % | 100 % | 100 % | 10.0 ms | 10.0 ms | 2.00 |
| 10 % | 90.5 % | 100 % | 19.2 ms | 110.4 ms | 2.27 |
| 30 % | 70.9 % | 99.95 % | 101.8 ms | 622.9 ms | 2.69 |
| 50 % | 49.6 % | 99.10 % | 1000.8 ms | 2069.9 ms | 3.28 |

**What this supports:** without ACKs, delivery falls linearly with loss (what you would expect
from independent drops); with ACK + retransmission almost everything arrives up to 30 % loss in each
direction, at the cost of latency (retransmission waits) and about 35 % more packets at 30 % loss;
the adaptive timeout recovers several times faster than a fixed 0.5 s timeout.

**What it does not support:** it is a *simulation*. Real networks lose packets in bursts, delay
varies in other ways, and the machines are not idle Python threads. The delays are virtual seconds. The
"naive" variant never retries by definition. At 50 % loss, 99.10 % of alerts were displayed while
about 2.1 % of deliveries were reported failed: the difference is alerts that arrived but whose
ACKs were all lost (the two generals problem).

Reproduce: `python -m benchmarks.loss_sweep` then `git diff docs/results` (must be empty).

## Experiment 2: localhost overhead

On loopback nothing is lost, so this measures the *cost* of the reliability layer: time from the server
sending one alert until the last of 5 clients displays it, for naive UDP, UDP Alerts and TCP, 200
alerts each. The numbers depend heavily on the machine and on how busy it is (in this sandbox two runs
gave a median of 0.15 ms and 0.43 ms for UDP Alerts, against about 0.02 ms for the other two). Read it
as "sub-millisecond, and clearly more expensive than a bare socket write" - not as a ranking of protocols.
The naive and TCP loops are single-threaded while UDP Alerts crosses threads (receive thread, timer thread,
client threads), so the comparison also includes Python threading cost.

TCP was **not** measured under loss: dropping packets inside the kernel's TCP needs root (`tc netem`),
which this project avoids.

The same file contains the old project's stress scenario (15 clients x 20 simultaneous alerts)
through the new server: 300 of 300 deliveries acknowledged, 300 ACKs, 0 retransmissions, about 0.03 s.

## `legacy/` - read this before quoting anything from it

These are outputs of the original scripts, kept so nothing is lost:
* `comparison_results.json`: produced by `random.random() < 0.95` and `< 0.75` (made-up success
  probabilities) - it **does not measure** the protocol. Its "reliable 100 % vs best effort 78 %" is
  a property of those constants.
* `stress_test_results.json`: a real localhost run of the old code (15 clients, 20 messages, 300 ACKs).
  The `avg_latency` unit was never documented; do not quote it.
* `performance_data.json`, `test_results.md`: report-style files with claims such as "Production
  Ready" and "marks_target: 40/40" and a latency of 0.000 ms from 0 samples. Not evidence.
