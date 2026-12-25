# 02 - What changed (and why)

Every change made on the `improve/resume-ready` branch, grouped by theme. Commit hashes refer to this
branch (`git log --oneline b049163..HEAD`). The starting point was `main` at `b049163`.

**Background.** The original project (three students, Computer Networks course) had the idea, the single-port UDP design, the priority levels, the colour/beep client, the queue limits, selective messaging and the demo video. The rework below turns that course submission into an engineering project: a reliable, tested and measured protocol with a simulator, benchmarks, CI and documentation. [05-interview-guide.md](05-interview-guide.md) explains every module.

## Summary table

| # | Theme | Commit | Why (short) |
|---|---|---|---|
| 1 | Gap analysis | `00cc02e` | Find real problems before touching code |
| 2 | Scaffolding, secret scan, `.gitignore` | `c71f006` | Repo hygiene, no secrets |
| 3 | Binary packet format v1 + CRC32 | `47a7673` | Reject corrupt/unknown packets; carry session id |
| 4 | RTT estimator, client registry, queue | `5234199` | Replace module globals with testable classes |
| 5 | Network simulator | `b72c02f` | Make loss reproducible so reliability can be tested |
| 6 | Concurrent reliable sender, `AlertServer`, config, client core | `dfc74af` | The protocol upgrade |
| 7 | Switch-over, CLI, client, removal of legacy code | `9ca41ec` | Entry points, real-socket tests |
| 8 | Benchmarks and results | `0b0f147`, `c521545` | Measured evidence |
| 9 | Demo | `9cc8625` | `make demo` |
| 10 | CI and secret-scan tests | `a6dc239` | Automatic checking on 3.10-3.13 |
| 11 | Documentation and README | `5fd9ff5`, `68d9716`, `e0aa0e2` (and `b93a1c3`, a results refresh) | You can read, run and explain it |

## 1. Gap analysis - `00cc02e`
* **Files:** `docs/00-gap-analysis.md`
* **What/why:** 24 findings with evidence (file:line, commands, measured numbers), ranked P0/P1/P2.
  Two of them were reproduced with throw-away scripts before any change: the client does not ACK a
  duplicate alert (G1) and an idle server burns a full CPU core (G6).

## 2. Scaffolding and hygiene - `c71f006`
* **Files:** `pyproject.toml`, `.env.example`, `.gitignore`, `Makefile`, `scripts/check-no-secrets.sh`;
  deleted the 0-byte `diagrams/architecture.png`.
* `pyproject.toml`: runtime has **no dependencies**; dev extras are pytest, pytest-cov, ruff,
  matplotlib (only for the chart). Python >= 3.10.
* `.gitignore` no longer ignores the tracked `reports/` folder (it contradicted itself) and now
  ignores `.env*` (except `.env.example`), keys, coverage output.
* `.env.example` documents the optional `UDPALERTS_*` settings. The project has **no secrets**; this file
  explains how to add one safely if that ever changes.
* `scripts/check-no-secrets.sh`: offline grep scan for private keys, cloud/GitHub/Slack-style tokens,
  `password = "..."`-style assignments and forbidden files (`.env`, `*.pem`, `.DS_Store`, `.pyc` ...).

## 3. Packet format - `47a7673`
* **Files:** `protocol/packet_format.py`, `tests/test_packet_format.py`
* **Before:** text line `TYPE|SEQ|PRIORITY|DATA`; `|` in a message broke nothing only by luck of
  `split("|", 3)`; unknown priority silently became NORMAL; negative or huge sequence numbers parsed;
  no integrity check; `print` inside the parser.
* **After:** fixed 15-byte binary header (magic `UA`, version, type, priority, **session**, seq,
  length) + payload (<= 1024 B) + **CRC32**. `decode()` validates everything and raises only
  `PacketError`; `try_decode()` returns `None`. New types HEARTBEAT, HEARTBEAT_ACK, LEAVE. ACK
  payload may list recently received sequence numbers (selective ACK).
* **Why:** a receive loop that must survive hostile or corrupt input needs a strict parser; the
  session id fixes the "server restarted, numbers reused" problem; CRC detects corruption.
* **Tests:** round trips for every type/priority/seq boundary, every single-bit flip of a real packet
  is rejected, truncation and trailing bytes rejected, 45 000 fuzz inputs never raise.
  (Mutation check: disabling the CRC comparison makes the bit-flip test fail.)

## 4. RTT estimator, registry, queue - `5234199`
* **Files:** `server/rtt.py`, `server/client_manager.py`, `server/priority_queue.py`,
  `tests/test_rtt.py`, `tests/test_client_registry.py`, `tests/test_priority_queue.py`
* `RttEstimator`: srtt/rttvar/RTO per RFC 6298 (simplified), back-off, clamps.
* `ClientRegistry`: replaces the global `clients` dict. Thread-safe; JOIN is idempotent (a retried
  JOIN gets the same id); ids never reused; last-seen time for liveness; per-client priority
  filter; `resolve()` reports unknown and filtered ids.
* `AlertQueue`: replaces the global list that was re-sorted on every insert. Same limits
  (HIGH unlimited, NORMAL 500, LOW 200), same drop-oldest policy, now O(1), configurable, with stats.
* **Tests:** includes thread-safety (8 threads x 500 puts, nothing lost or duplicated, FIFO kept per
  producer). Mutation checks: dropping the newest instead of the oldest, or reversing priority
  order, make tests fail.

## 5. Network simulator - `b72c02f`
* **Files:** `netsim/conditions.py`, `netsim/virtual.py`, `netsim/lossy_socket.py`, `tests/test_netsim.py`
* Seeded drop / duplicate / reorder / delay. Virtual-time `SimulatedNetwork` for fast deterministic
  tests; `LossyUdpSocket` wraps a real socket. Tests prove the observed rates match the settings and
  that the same seed reproduces the same run.

## 6. The protocol upgrade - `dfc74af`
* **Files:** `server/reliability.py`, `server/alert_server.py`, `server/config.py`,
  `client/core.py`, `client/dedupe.py`, `netsim/scenario.py`, and tests
  (`test_reliability_engine.py`, `test_reliability_under_loss.py`, `test_server_logic.py`,
  `test_client_core.py`)
* **ReliableSender** (replaces `reliable_broadcast` / `selective_broadcast` / `wait_for_acks`):
  * many alerts in flight at once; a timer per (alert, client), kept in a heap;
  * per-client adaptive RTO, exponential back-off per delivery, Karn's rule;
  * bounded retries (default 6 retransmissions; the original sent exactly one);
  * outcome per client is DELIVERED or FAILED and is returned on the alert's handle;
  * selective-ACK entries complete other alerts; late/duplicate/unknown ACKs are counted, not trusted;
  * takes `send()` and `clock()` as parameters, so it runs identically in production and in tests.
* **AlertServer:** `handle_datagram`, `tick`, `send_alert`, `queue_alert`, `dispatch_ready`,
  `drain_queue`, start/stop with a receive thread and a timer thread. Session id, liveness eviction,
  flow-control window.
* **ServerConfig:** defaults < `UDPALERTS_*` environment < command-line flags; validated at start-up
  with readable errors.
* **ClientCore:** *always* ACK (fixes G1), bounded dedupe by count not time (fixes G2), session-aware reset.
* **Tests highlight:** `test_lost_acks_do_not_cause_double_display_or_failure` is the regression test
  for the original bug; under 0/10/30/50 % loss x 5 seeds the invariants of
  [01](01-overview-and-architecture.md) hold. Mutation checks: not ACKing duplicates (8 tests fail),
  disabling dedupe (46 fail), disabling retransmission (19 fail).

## 7. Switch-over, CLI and client - `9ca41ec`
* **Files:** `server/server.py` (now only `main()`), `server/cli.py`, `client/client.py`,
  `client/alert_client.py`, `client/display.py`; tests `test_cli.py`, `test_config.py`,
  `test_display.py`, `test_integration_udp.py`, `test_entrypoints.py`.
* **Server:** no import side effects (the old module bound a socket and started threads on import),
  no `while True: pass` busy loop (measured 2.97 s CPU in 3 s before), argparse + env config, `logging`,
  graceful shutdown on Ctrl-C and SIGTERM, clear error for "port in use" and bad config.
* **Menu:** the original five modes are kept; added 6 (status) and q (quit); alerts are sent
  without blocking the menu and the result is printed when it completes (the old menu blocked while
  waiting for ACKs).
* **Client:** JOIN retry, heartbeats, re-join, survives bad packets, ignores packets from addresses
  other than the server's, clean exit. Colours, emoji labels and the five beeps for HIGH are kept; the
  beep now runs in its own thread so it cannot delay ACKs, and the macOS beep uses `subprocess`
  with an argument list instead of `os.system` with a shell string.
* **Removed:** the module-level globals, the old text-format helpers, `client/client_utils.py`
  and the `performance/` scripts. Reasons: they exercised the removed API; `stress_test.py` had
  `/Users/saatwik/...` paths hard-coded; `comparison_test.py` drew results from made-up probabilities
  (G12); `test_runner.py` rewrote a tracked file every run. Their recorded outputs are kept in
  `docs/results/legacy/`; the scripts are in git history (`git show b049163:performance/...`).
* **Tests:** real sockets on 127.0.0.1 with 30 % loss in both directions (15 alerts x 3 clients:
  all delivered, none displayed twice), JOIN under 70 % loss, crashed-client eviction, server restart
  with reused sequence numbers, garbage datagrams, port released after stop, and the two programs run as
  real subprocesses (menu input -> alert appears on the client's screen; SIGTERM -> exit code 0;
  idle server uses < 0.5 s CPU).

## 8. Benchmarks and results - `0b0f147`, `c521545`
* **Files:** `benchmarks/loss_sweep.py`, `benchmarks/localhost_latency.py`, `docs/results/*`
* Raw CSV, summaries and a chart, all regenerated by `make bench`. See
  [`docs/results/README.md`](results/README.md) for how to read them and what they do **not** show.

## 9. Demo - `9cc8625`
* **Files:** `examples/demo.py`, `docs/results/demo_output.txt`; `AlertClient.abort()`;
  `LossyUdpSocket.set_link()`.
* `make demo`: server + 3 clients; client 3 sits behind a 30 %-loss link in both directions.

## 10. CI - `a6dc239`
* **Files:** `.github/workflows/ci.yml`, `tests/test_secret_scan.py`, `Makefile`
* ruff, the secret scan, and pytest with coverage (fails under 85 %) on Python 3.10-3.13.
  The workflow could not be run here (no GitHub Actions access from the sandbox); every command in
  it was run locally on all four Python versions (see [03](03-build-run-test.md)).

## 11. Documentation - `5fd9ff5`, `68d9716`, `e0aa0e2`
* **Files:** `docs/*`, `README.md`, `reports/README.md`, `docs/assets/flow*.svg` (labels updated: the
  packet is now binary with a CRC, and the timeout is adaptive).

## 12. Shutdown race found by CI after the merge

The first GitHub Actions run on `main` failed one test on Python 3.13 (`test_full_cli_session_server_menu_to_client_screen`): the server did not stop within 10 seconds after SIGTERM. It passed on the pull request run and on my machine at first, so it looked like noise. It was not: repeating the test 25 times locally failed 4 times. Two real bugs, both in how SIGTERM was handled:

1. **A signal at the wrong instant killed the client.** The handler was installed, then "CONNECTED" was printed *outside* the `try`. A SIGTERM arriving during that print raised `KeyboardInterrupt` where nothing caught it (exit status -2, traceback). Fix: everything after the handler is installed now sits inside one `try`.
2. **A signal could be lost completely, leaving the server running.** A signal sent to a process may be delivered to *any* thread. If it lands on a worker thread while the main thread waits in `input()`, Python never runs the handler. Separately, CPython throws away an exception raised by a handler that runs inside a garbage-collection callback ("Exception ignored in ..."). Fix: new module `protocol/shutdown.py`. It blocks SIGTERM in every thread, waits for it in one small thread with `sigwait`, and then interrupts the *main* thread, repeating every 0.5 s until the main thread has noticed. It is installed before any other thread starts, so the workers inherit the block.

Evidence: before the fix the stress script (server + client, deliver one alert, SIGTERM both) failed about 1 run in 100; after it, 500 consecutive runs and 40 repeats of the whole entry-point test file all passed. A new regression test (`test_sigterm_stops_a_busy_session_every_time`, 12 rounds) is part of the suite, which now has 301 tests.

Interview version: "A signal handler in Python only runs in the main thread, and a signal can be delivered to any thread. So I mask it everywhere and have one thread wait for it explicitly."

## 13. Licence

* **Files:** `LICENSE`, `README.md`. The project is released under the MIT licence ("Saatwik V and the project contributors"); the other two authors of the original course project agreed to this.

## Behaviour that changed on purpose (compatibility notes)

| Before | After |
|---|---|
| Wire format: text lines (type, seq, priority, data separated by pipe characters) | Binary v1 packets; old clients/servers cannot talk to new ones |
| Failed delivery removes the client immediately | A failed delivery is reported; the client is removed only when it stops sending heartbeats for 10 s (or says LEAVE) |
| One retransmission after 0.5 s | Up to 6 retransmissions, adaptive timeout, back-off |
| Alerts sent one at a time; menu blocks | Many alerts in flight; menu stays responsive |
| Unknown client ids silently ignored | Reported to the operator |
| Server/clients printed `[TAG]` lines | `logging` (levels, timestamps); alerts themselves still print as before |
| `python -m server.server` binds 127.0.0.1:5000 | same default; `--host/--port` or env to change |

## Final status of the gap-analysis items

| Gap | Status | Where |
|---|---|---|
| G1 duplicate not ACKed | Fixed | `client/core.py`; regression test in `test_reliability_under_loss.py`, `test_client_core.py` |
| G2 dedupe by time, no session | Fixed | `client/dedupe.py`, session id in header |
| G3 receive loop dies | Fixed | `AlertClient._recv_loop`, `handle_datagram` never raises |
| G4 JOIN sent once | Fixed | `AlertClient.join` |
| G5 weak parser | Fixed | `protocol/packet_format.py` |
| G6 idle CPU spin | Fixed | `server/server.py`; test measures CPU |
| G7 blocking global reliability | Fixed | `ReliableSender` |
| G8 fixed timeout, 1 retry | Fixed | adaptive RTO, back-off, 6 retries |
| G9 import side effects, hard-coded port | Fixed | `AlertServer`, `ServerConfig` |
| G10 mutable globals | Fixed | classes in `server/` |
| G11 no real tests / CI | Fixed | `tests/` (301 tests), `.github/workflows/ci.yml` |
| G12 fake comparison | Replaced | `benchmarks/loss_sweep.py` runs the real code |
| G13 no liveness | Fixed | heartbeats, eviction |
| G14 O(n log n) queue, dummy seq | Fixed | `AlertQueue` |
| G15 unbounded payload | Fixed | `MAX_PAYLOAD`, `RECV_BUFFER` |
| G16 `print` everywhere | Fixed: the library code logs via `logging`; `print` remains only for user-facing output (operator menu, alert display, start-up lines) | `logging` |
| G17 absolute paths | Removed with the old scripts | - |
| G18 0-byte PNG | Removed; diagrams are Mermaid in the docs | - |
| G19 `.gitignore` / dirty results | Fixed | `.gitignore`, results written only by `make bench` |
| G20 ad-hoc, hyped results | Legacy files kept but labelled; new results have scripts | `docs/results/` |
| G21 shell beep | Fixed | `client/display.py` |
| G22 no tooling | Fixed | `pyproject.toml`, ruff, `Makefile` |
| G23 no secret scan | Added | `scripts/check-no-secrets.sh`, CI |
| G24 no authentication | **Not fixed on purpose** | documented in [04](04-design-decisions.md); loopback is the default |
