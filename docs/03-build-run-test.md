# 03 - Build, run and test (step by step)

Everything here was executed on **Ubuntu 24.04** (the sandbox the work was done in) with Python
3.10, 3.11, 3.12 and 3.13. The **macOS (Apple Silicon M4)** steps use the same commands; the only
macOS-specific parts are installing Python with Homebrew and the beep (`osascript`). They could
**not** be run here (no Mac available) - see "What was not verified" at the bottom.

There is nothing to compile and no database or service to install. The runtime uses only the
Python standard library.

## 0. Prerequisites

| Need | Version | macOS (M4) | Ubuntu 24.04 |
|---|---|---|---|
| Python | 3.10 or newer (3.12 ships with Ubuntu 24.04) | `brew install python@3.13` | `sudo apt update && sudo apt install -y python3 python3-venv python3-pip` |
| git | any | preinstalled with Xcode tools (`xcode-select --install`) | `sudo apt install -y git` |
| make | any (optional, only a shortcut) | preinstalled with Xcode tools | `sudo apt install -y make` |

Check:

```bash
python3 --version     # Python 3.10.x or newer
git --version
make --version
```

If `python3 --version` prints 3.9 or older, install a newer Python first; the code uses
`X | None` type syntax that does not exist before 3.10.

## 1. Get the code

```bash
git clone https://github.com/Saatwik-V/reliable-group-notification.git
cd reliable-group-notification
git checkout improve/resume-ready      # skip this line once the branch is merged into main
```

## 2. Create a virtual environment and install the dev tools

The dev tools are only needed for tests, lint and the benchmark chart. On Ubuntu 24.04 you
**must** use a virtual environment (plain `pip install` outside one fails with
"externally-managed-environment", a Debian/Ubuntu protection).

```bash
python3 -m venv .venv
source .venv/bin/activate              # your prompt now starts with (.venv)
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"      # same as: make install
```

Expected: ends with `Successfully installed ... pytest ... ruff ... matplotlib ... udp-alerts-1.0.0`.
(Re-activate the environment in every new terminal with `source .venv/bin/activate`.)

## 3. Run every check with one command

```bash
make check          # = ruff lint + secret scan + the whole test suite
```

Expected output (the test count and time may differ slightly on your machine):

```text
python3 -m ruff check .
All checks passed!
./scripts/check-no-secrets.sh
check-no-secrets: OK (81 files scanned)
python3 -m pytest -q
........................................................................ [ 24%]
........................................................................ [ 49%]
........................................................................ [ 74%]
........................................................................ [ 99%]
.                                                                        [100%]
289 passed in 33s
```

Measured here: 289 tests pass on Python 3.10, 3.11, 3.12 and 3.13 (about 30-35 s each; most of
that is real-socket tests that must wait for real timers).

Individual pieces:

```bash
make test           # tests only
make cov            # tests + coverage table (fails if total coverage < 85 %)
make lint           # ruff
make secrets        # secret scan
python -m pytest tests/test_packet_format.py -v          # one file
python -m pytest -k "loss" -v                            # tests whose name contains "loss"
```

Coverage measured here (`make cov`): **96 %** of statements and branches combined over
`server/ client/ protocol/ netsim/` (96.4 % of statements alone). `server/server.py`
shows 64 % only because its `main()` is exercised in a *subprocess*, which the coverage tool does not
follow; the subprocess behaviour is checked by `tests/test_entrypoints.py`.

## 4. Run the demo (10 seconds, no setup)

```bash
make demo           # = python -m examples.demo
```

It starts a server and three clients on `127.0.0.1` (random free port) and walks through the
features. Client 3 sits behind a link that drops 30 % of packets in both directions. Real output
(trimmed; the full transcript is in [`results/demo_output.txt`](results/demo_output.txt)):

```text
UDP Alerts demo  server on 127.0.0.1:48870
3 clients joined (ids [1, 2, 3]); client 3's link drops 30% of its packets.

== 1. HIGH alert to everyone ==
    client-1 shows: 🔴 [HIGH PRIORITY] Fire drill: leave the building (SEQ=1)
    ...
  -> alert #1 [HIGH] delivered=[1, 2, 3] failed=[] pending=[]
== 2. Priority queue: queued LOW/NORMAL go out most urgent first ==
  queue drained in priority order: NORMAL, NORMAL, LOW, LOW
== 4. Retries on a lossy link (client 3) ==
  5 alerts x 3 clients = 15 deliveries: 15 acknowledged, 3 retransmissions needed, 0 failed
  client 3 displayed 5 of 5 bulletins; shown more than once: 0 (...)
== 5. A client crashes ==
  [log] udpalerts.reliability: alert #13 to client 2 FAILED: no ACK after 9 sends
  -> alert #13 [NORMAL] delivered=[1, 3] failed=[2] pending=[]
  [log] udpalerts.server: client 2 silent for more than 3.5s: evicting
```

Retransmission counts vary a little between runs because the demo uses real timers; the loss
pattern itself is seeded. `python -m examples.demo --beep` makes HIGH alerts really beep.

## 5. Run the real programs by hand (one server, several clients)

Open **four terminals** in the repository folder, and run `source .venv/bin/activate` in each.

Terminal 1 (server):

```bash
python -m server.server            # or: make server
```

```text
22:53:05 INFO    udpalerts.server: server listening on 127.0.0.1:5000 (session a78e9b49)
[SERVER STARTED] 127.0.0.1:5000  (Ctrl-C to stop)

==================================================
=== ALERT MENU ===
==================================================
1. Send single alert (all clients)
2. Send single alert (selective clients)
3. Queue messages (batch mode - with selective option)
4. Process all queued messages
5. View connected clients
6. Show status and statistics
q. Quit

Select mode (1-6, q) [default=1]:
```

Terminals 2-4 (clients; add `--no-sound` if you do not want beeps):

```bash
python -m client.client            # or: make client
```

```text
22:53:06 INFO    udpalerts.client: joined server as client 1
[CONNECTED] client 1 -> 127.0.0.1:5000. Waiting for alerts (Ctrl-C to quit)...
```

In the server terminal try these (type what follows the colon):

| Goal | Keys |
|---|---|
| Alert to everyone | `1`, `1` (HIGH), `Fire drill at 3pm` |
| List clients | `5` |
| Alert to clients 1 and 3 only | `2`, `1,3`, `2` (NORMAL), `Lab moved to 305` |
| Batch + priority queue | `3`, `y`, `all`, message `a` priority `3`; message `b` priority `2`; empty line; then `4` (sends `b` before `a`) |
| Statistics | `6` |
| Stop the server | `q` or Ctrl-C |

After mode 1 the server prints the result when all ACKs are in:

```text
[SEND] alert #1 (HIGH) -> clients [1, 2]
[RESULT] alert #1 [HIGH] delivered=[1, 2] failed=[] pending=[]
```

and each client prints (red for HIGH, yellow NORMAL, cyan LOW; HIGH also beeps five times):

```text
🔴 [HIGH PRIORITY] Fire drill at 3pm (SEQ=1)
```

Try failure: press Ctrl-C in one client (it says LEAVE, the server drops it at once), or kill it with
`kill -9 <pid>` (the server notices after the 10 s heartbeat timeout and logs `evicting`).

### Options

```bash
python -m server.server --help
python -m server.server --host 0.0.0.0 --port 6000      # reachable from other machines (see 04: no authentication!)
UDPALERTS_PORT=6000 UDPALERTS_MAX_RETRIES=8 python -m server.server
python -m client.client --server 192.168.1.20:6000 --heartbeat 1 --no-sound
```

Order of precedence: command-line flag > `UDPALERTS_*` environment variable > default. All variables
are listed in `.env.example` (no secrets are used anywhere in this project).

## 6. Reproduce the benchmarks

```bash
make bench
```

or one at a time:

```bash
python -m benchmarks.loss_sweep            # ~6 s, deterministic; rewrites docs/results/loss_sweep*.{csv,png,txt}
python -m benchmarks.localhost_latency     # ~3 s, real sockets; numbers vary by machine
```

Run `git diff docs/results` afterwards: the loss-sweep files must show **no differences** on any
machine (that is the point of seeds); `localhost_latency.json` will change. How to read them:
[results/README.md](results/README.md).

## 7. Use it as a library

```python
from server.alert_server import AlertServer
from server.config import ServerConfig
from client.alert_client import AlertClient, ClientConfig

with AlertServer(ServerConfig(port=0)) as server:                  # port 0 = pick a free port
    cfg = ClientConfig(server_port=server.address[1], sound=False)
    with AlertClient(cfg) as client:
        handle = server.send_alert("Hello", "HIGH")                # returns immediately
        handle.wait(2)                                             # block until resolved
        print(handle.summary())   # alert #1 [HIGH] delivered=[1] failed=[] pending=[]
```

## 8. Common problems

| Symptom | Cause | Fix |
|---|---|---|
| `error: cannot bind UDP 127.0.0.1:5000: Address already in use` | another server (or program) holds the port | stop it, or use `--port 6000` |
| client prints `error: no answer from server ... Is it running?` | server not started, wrong host/port, firewall | start the server first; check `--server HOST:PORT`; on macOS allow incoming connections if asked |
| `ModuleNotFoundError: No module named 'server'` | running from the wrong folder | `cd` to the repository root; use `python -m server.server`, not `python server/server.py` |
| `externally-managed-environment` when running pip (Ubuntu) | system Python is protected | use the venv from step 2 |
| `ModuleNotFoundError: matplotlib` / `pytest` | dev extras not installed | `python -m pip install -e ".[dev]"` |
| `SyntaxError` on a line with `X | None` | Python older than 3.10 | install Python 3.10+ |
| No beep | the terminal bell is muted (Linux/Windows) or `--no-sound` given | un-mute the terminal bell; on macOS the beep uses `osascript` |
| Server on `0.0.0.0` but other machine cannot connect | OS firewall blocks UDP | allow the port for UDP |
| Tests fail only on a very slow or heavily loaded machine | timing-based tests (heartbeats, retransmit timers) | re-run; if persistent open an issue with `pytest -x -q` output |
| `make: command not found` | make not installed | use the `python -m ...` commands shown above; `make` is only a shortcut |

## 9. What the CI does (and how it was checked)

`.github/workflows/ci.yml` runs on every push to `main` / `improve/**` and on pull requests, for
Python 3.10, 3.11, 3.12 and 3.13 on `ubuntu-latest`:

1. `python -m pip install -e ".[dev]"`
2. `python -m ruff check .`
3. `./scripts/check-no-secrets.sh`
4. `python -m pytest -q --cov --cov-report=term-missing` (fails under 85 % coverage)

GitHub Actions cannot be executed from the sandbox, so the **workflow itself is unverified**; each of
those four commands was run locally in fresh virtual environments for all four Python versions
(and in a fresh `git clone`), and they pass.

## What was not verified

* **macOS / Apple Silicon**: not available in the sandbox. Nothing in the code is Apple-specific
  except the `osascript` beep; the standard library behaves the same. The first run may show a
  firewall prompt.
* **Windows**: the code path for `winsound` exists (from the original) but was never run.
* **A real network** (two machines, Wi-Fi): only loopback and the simulator were used. The
  simulator is the evidence for behaviour under loss.
* **GitHub Actions** (see above).
