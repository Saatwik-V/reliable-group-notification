# 00 - Gap analysis (written before any code was changed)

This is the audit of the repository as it stood at commit `b049163` (the `main` branch before the
`improve/resume-ready` branch). Everything below was checked by reading the code and, where it
matters, by running a small throw-away script. The commands and their output are quoted so you can
repeat them yourself.

Ranking: **P0** = wrong behaviour or a bug that would be embarrassing in an interview,
**P1** = serious engineering gap, **P2** = polish and hygiene.
The last column ("Status") is filled in at the end of the work; see the bottom of this file.

## What the project was

A Python-standard-library UDP "group alert" system. A server sends alerts (HIGH / NORMAL / LOW) to
clients; clients ACK; the server retransmits when an ACK is missing. It was a 3-person course
project for the Computer Networks course at PES University (commit authors: Ritu Ravish 16,
Saatwik 25, Varshit Gude 3). Saatwik's part: the server reliability layer, the priority queue,
queue-full handling, selective messaging and the performance scripts.

Original layout: `server/` (server.py, reliability.py, priority_queue.py, client_manager.py),
`client/` (client.py, client_utils.py), `protocol/packet_format.py`, `performance/` (scripts + JSON/MD
results), `reports/` (long design notes), `diagrams/architecture.png`.

## Evidence-backed findings

### P0 - correctness bugs

| # | Finding | Evidence |
|---|---|---|
| G1 | **The client never ACKs a duplicate ALERT.** When the client has already seen a sequence number it `continue`s *before* sending an ACK. If the first ACK was lost on the network, the server retransmits, the client ignores the copy, and no ACK ever arrives. The server then gives up and evicts a perfectly healthy client. This defeats the whole point of the reliability layer. | `client/client.py:137-139`. Reproduced: a fake server sent the same `ALERT\|7\|NORMAL\|hello` twice to the real client module; `copies sent=2, ACKs received by server=1`. |
| G2 | **Duplicate memory expires after 10 s and is not tied to a server session.** `DUPLICATE_TIMEOUT = 10` forgets a sequence number after 10 s, so a late retransmission is shown a second time; and if the server restarts, its sequence numbers start again at 1, which the client may silently discard as "duplicates" (or accept as new, depending on timing). | `client/client.py:12-14`. |
| G3 | **The receive loop dies on the first exception.** Any error inside the loop executes `break`, after which the client is deaf but still looks alive (the main thread spins on `while True: pass`). | `client/client.py:167-168`, `190-192`. |
| G4 | **The JOIN is sent once and never retried.** One lost datagram and the client sits forever "waiting for alerts" without being registered. | `client/client.py:57-70`. |
| G5 | **Parser accepts malformed input and can be fooled.** Text format `TYPE\|SEQ\|PRIORITY\|DATA`: no version, no length, no checksum, so a corrupted byte inside the message is delivered as if valid; a negative or 20-digit sequence number parses; an unknown priority is silently turned into NORMAL; the parser `print`s from inside the library. | `protocol/packet_format.py:36-78`. Reproduced: `parse_packet(b"ALERT\|-5\|HIGH\|x")` returns `('ALERT', -5, 'HIGH', 'x')`; `create_packet("ALERT",1,"x","URGENT")` returns `b'ALERT\|1\|NORMAL\|x'`. |
| G6 | **Server burns a full CPU core while idle.** The main thread ends with `while True: pass`. | `server/server.py:292-293`. Measured: running `python -m server.server < /dev/null` for 3 s wall-clock used 2.97 s of CPU time. |

### P1 - design and engineering gaps

| # | Finding | Evidence |
|---|---|---|
| G7 | **Reliability layer is module-level global state and blocking.** `seq_number` and `pending_acks` are globals; `wait_for_acks` polls with `time.sleep(0.1)`; an alert occupies the calling thread until it is fully ACKed or abandoned, so alerts go out strictly one at a time, and the `seq_number += 1` read-modify-write is not protected by any lock. | `server/reliability.py:5-6, 18-31, 83-114`. Reproduced: one alert to one silent client blocked the caller for 1.00 s. |
| G8 | **Fixed timeout, almost no retries.** `timeout = 0.5` and `max_retries = 2` which, because of how the loop counts, means exactly one retransmission (2 packets total: confirmed - the silent test client received 2 packets). No RTT measurement, no backoff. After that the client is removed from the registry. | `server/reliability.py:84-114`. |
| G9 | **Import has side effects.** `server/server.py` creates and binds the socket and starts threads at import time, so it cannot be imported by a test, and host/port are hard-coded (`127.0.0.1:5000`). There is no graceful shutdown (daemon threads, Ctrl-C kills everything). | `server/server.py:9-15, 289-293`. |
| G10 | **Mutable globals everywhere.** `clients`, `client_counter` (client_manager.py), `message_queue`, `OVERFLOW_STATS` (priority_queue.py). Tests share state, nothing is thread-safe, and the registry is mutated while other threads iterate it. | `server/client_manager.py:5-7`, `server/priority_queue.py:20-31`. |
| G11 | **No real automated tests, no CI.** Files named `performance/test_*.py` are demo scripts that print "PASSED"; `pytest performance` gives `16 passed, 4 errors` (the 4 selective-messaging "tests" are helper functions that pytest mistakes for tests and cannot supply arguments to). Nothing checks packet parsing under garbage input, queue limits are tested only by prints, and nothing tests behaviour under packet loss. No `.github/workflows`. | `python -m pytest performance -q` -> `16 passed, 11 warnings, 4 errors`. |
| G12 | **The "with vs without ACK" comparison does not run the real code.** `comparison_test.py` draws `random.random() < 0.95` and `< 0.75` and reports the result as delivery rates; the numbers are constants chosen by the author, not measurements of the protocol. The README says so honestly, but the committed JSON still looks like data. | `performance/comparison_test.py:13-135`, `performance/comparison_results.json`. |
| G13 | **No client liveness.** The server only learns a client is gone when a delivery fails; there is no heartbeat or timeout. | whole `server/` package. |
| G14 | **Queue is O(n log n) per insert and carries a dummy sequence number.** Every `enqueue_message` re-sorts the whole list; callers pass `seq=0` because the real sequence is assigned later. HIGH has an "infinite" limit. Queue limits are not configurable. | `server/priority_queue.py:80-87`, `server/server.py:249`. |
| G15 | **Alert text is not bounded.** No maximum payload; `BUFFER_SIZE = 1024` on receive silently truncates a longer datagram. | `server/server.py:11`, `client/client.py:35`. |

### P2 - hygiene and documentation

| # | Finding | Evidence |
|---|---|---|
| G16 | `print` instead of `logging` throughout (96 `print(` calls in `server/`, `client/`, `protocol/`), including inside library functions. | `grep -rn "print(" server client protocol \| wc -l` |
| G17 | Hard-coded absolute paths from the author's laptop in the stress test (`/Users/saatwik/...`), so the committed script cannot run anywhere else. | `performance/stress_test.py:13, 336` |
| G18 | `diagrams/architecture.png` is a 0-byte file. | `ls -l diagrams/architecture.png` |
| G19 | `.gitignore` lists `reports/` and `.DS_Store`, yet `reports/*.md` are tracked (the ignore rule is misleading) and `performance/test_results.md` is regenerated (and dirtied) every time the runner is executed. | `.gitignore:181-182`; running `performance/test_runner.py` modified a tracked file. |
| G20 | Results JSON/Markdown were produced "ad hoc" (no script + command recorded); some of the older reports contain unverifiable hype ("Production Ready", "marks_target: 40/40", "all tests passed, system is production-ready"). | `performance/performance_data.json`, `performance/test_results.md`, `reports/*.md` |
| G21 | Client beep for Linux uses `os.system('echo -e ...')` (shell string, `-e` is not portable between `sh` implementations). | `client/client.py:109` |
| G22 | No type hints, no lint config, no `pyproject.toml`, no dependency/Python-version statement, no `LICENSE`. | repo root |
| G23 | No secrets were found (grep for password / secret / token / api_key / key files returned nothing; no `.env`; no compiled binaries tracked) - good. There is, however, no secret scan to keep it that way, and the protocol has no authentication at all (anyone who can reach the UDP port can JOIN). | `git ls-files`; see G24 |
| G24 | Security posture of the protocol: CRC (once added) detects accidental corruption, not tampering. There is no authentication or encryption, and the server default must stay on loopback. | design limitation |

## What the project did well (kept)

* The idea and the user-visible behaviour: priorities, colour-coded client output with beeps for HIGH, selective messaging, queue limits with drop-oldest overflow, the walkthrough video, banner and flow SVGs.
* The README was already honest about what the comparison script measures.
* Pure standard library (no dependencies) - kept at runtime.
* Selective messaging semantics (explicit client ids; per-client priority filter) and the queue
  limit numbers (NORMAL 500, LOW 200, HIGH unlimited).
* The design notes in `reports/` (kept; the new `docs/` folder is the authoritative, verified set).

## Plan (what I decided to do about each finding)

| Finding(s) | Plan |
|---|---|
| G1, G2, G3, G4, G13 | New client: always ACK (including duplicates); session-aware bounded dedupe window; resilient receive loop; JOIN with retry; heartbeat + server-silence detection with re-JOIN. |
| G5, G15, G24 | New binary packet format with magic, version, type, priority, session, seq, length, CRC32. Corrupt or unknown packets are rejected without raising out of the receive loop. Payload size limited. Authentication stays out of scope (documented). |
| G7, G8, G10 | Replace globals with classes. `ReliableSender` engine: many alerts in flight at once, per-client retransmission state, RFC 6298-style adaptive RTO with exponential backoff, Karn's rule, bounded retries, selective-ACK style redundancy. Injected clock and send function so it is deterministic to test. |
| G9, G6, G16 | `AlertServer` class with no import side effects, argparse + environment configuration, `logging`, threads with clean shutdown, no busy loop. |
| G14 | `AlertQueue` with one FIFO per priority (O(1) enqueue and dequeue), configurable limits, drop-oldest overflow, statistics. |
| G11, G12, G20 | `tests/` with pytest; deterministic network simulator (`netsim/`); `benchmarks/` that run the real protocol through the simulator and keep raw CSV/JSON. Old simulated-probability script is kept but clearly labelled. CI on Python 3.10 - 3.13. |
| G17, G18, G19, G21, G22 | Remove absolute paths, replace the empty PNG with a rendered diagram, fix `.gitignore`, `pyproject.toml`, ruff config, `LICENSE`-question for the owner. |
| G23 | `scripts/check-no-secrets.sh`, run in CI. |

## Final status

(Filled in at the end of the work - see the table at the bottom of [`02-what-changed.md`](02-what-changed.md).)
