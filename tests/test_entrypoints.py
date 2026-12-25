"""The two command-line programs, run as real subprocesses exactly as a user would run them."""

import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from client.client import main as client_main
from client.client import parse_server
from server.server import main as server_main

ROOT = Path(__file__).resolve().parent.parent
ENV = {**os.environ, "PYTHONPATH": str(ROOT), "PYTHONUNBUFFERED": "1"}


def free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def spawn(module, *args, stdin=subprocess.PIPE):
    return subprocess.Popen(
        [sys.executable, "-m", module, *args], cwd=ROOT, env=ENV, stdin=stdin,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )


def read_until(proc, needle, timeout=10):
    """Read stdout lines until ``needle`` appears (or time runs out)."""
    seen, end = [], time.monotonic() + timeout
    while time.monotonic() < end:
        line = proc.stdout.readline()
        if not line:
            break
        seen.append(line)
        if needle in line:
            return "".join(seen)
    raise AssertionError(f"{needle!r} not seen; got:\n{''.join(seen)}")


def test_full_cli_session_server_menu_to_client_screen():
    port = str(free_port())
    server = spawn("server.server", "--port", port)
    client = None
    try:
        read_until(server, "SERVER STARTED")
        client = spawn("client.client", "--server", f"127.0.0.1:{port}", "--no-sound")
        read_until(client, "CONNECTED")
        # menu: default mode (all clients), priority 1 = HIGH, then the message
        server.stdin.write("1\n1\nFire in Lab 3\n")
        server.stdin.flush()
        out = read_until(client, "Fire in Lab 3")
        assert "[HIGH PRIORITY]" in out and "SEQ=1" in out
        read_until(server, "delivered=[1]")
    finally:
        for proc in (client, server):
            if proc is not None:
                proc.send_signal(signal.SIGTERM)
        for proc in (client, server):
            if proc is not None:
                assert proc.wait(timeout=10) == 0  # clean exit on SIGTERM
                proc.stdout.close()
                proc.stderr.close()


def test_server_without_a_terminal_keeps_serving_and_does_not_spin_the_cpu():
    port = str(free_port())
    proc = spawn("server.server", "--port", port, stdin=subprocess.DEVNULL)
    try:
        read_until(proc, "SERVER STARTED")
        time.sleep(1.5)
        assert proc.poll() is None  # still running although stdin is closed
        import resource  # noqa: PLC0415

        before = resource.getrusage(resource.RUSAGE_CHILDREN)
        time.sleep(1.0)
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=10)
        used = resource.getrusage(resource.RUSAGE_CHILDREN)
        cpu = (used.ru_utime + used.ru_stime) - (before.ru_utime + before.ru_stime)
        # (The original server used ~100 % of a core here: see docs/00-gap-analysis.md, G6.)
        assert cpu < 0.5, f"idle server used {cpu:.2f}s CPU in about 2.5s"
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.stdout.close()
        proc.stderr.close()


def test_server_help_and_bad_configuration(capsys):
    with pytest.raises(SystemExit) as exc:
        server_main(["--help"])
    assert exc.value.code == 0 and "UDPALERTS_" in capsys.readouterr().out
    assert server_main(["--port", "99999"]) == 2
    assert "configuration error" in capsys.readouterr().err


def test_server_reports_port_in_use_without_a_traceback(capsys):
    blocker = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    blocker.bind(("127.0.0.1", 0))
    port = blocker.getsockname()[1]
    assert server_main(["--port", str(port)]) == 1
    err = capsys.readouterr().err
    assert "cannot bind UDP" in err and "Traceback" not in err
    blocker.close()


def test_client_without_server_exits_1_with_a_helpful_message(capsys):
    port = free_port()
    code = client_main(
        ["--server", f"127.0.0.1:{port}", "--heartbeat", "0.1", "--join-attempts", "2"], env={}
    )
    assert code == 1
    assert "Is it running" in capsys.readouterr().err


def test_client_rejects_bad_arguments(capsys):
    with pytest.raises(SystemExit):
        client_main(["--server", "host:notaport"], env={})
    assert client_main(["--heartbeat", "0"], env={}) == 2


@pytest.mark.parametrize(
    "text, expected",
    [("localhost:6000", ("localhost", 6000)), ("example.org", ("example.org", 5000)),
     ("10.0.0.5:1", ("10.0.0.5", 1))],
)
def test_parse_server(text, expected):
    assert parse_server(text) == expected


@pytest.mark.parametrize("bad", [":5000", "h:0", "h:70000", "h:x"])
def test_parse_server_rejects(bad):
    import argparse

    with pytest.raises(argparse.ArgumentTypeError):
        parse_server(bad)


def test_server_env_var_default_for_client():
    from client.client import build_parser

    args = build_parser({"UDPALERTS_SERVER": "10.1.2.3:7000"}).parse_args([])
    assert args.server == ("10.1.2.3", 7000)


@pytest.mark.parametrize("round_number", range(12))
def test_sigterm_stops_a_busy_session_every_time(round_number):
    """Regression: SIGTERM used to be lost about 1 run in 100 (see protocol/shutdown.py).

    Stop a connected server and client right after an alert has been delivered, twelve times over.
    Each run must exit with status 0 well inside the timeout.
    """
    port = str(free_port())
    server = spawn("server.server", "--port", port)
    client = None
    try:
        read_until(server, "SERVER STARTED")
        client = spawn("client.client", "--server", f"127.0.0.1:{port}", "--no-sound")
        read_until(client, "CONNECTED")
        server.stdin.write("1\n2\nping\n")
        server.stdin.flush()
        read_until(client, "ping")
        read_until(server, "delivered=[1]")
    finally:
        for proc in (client, server):
            if proc is not None:
                proc.send_signal(signal.SIGTERM)
        for proc in (client, server):
            if proc is not None:
                assert proc.wait(timeout=10) == 0
                proc.stdout.close()
                proc.stderr.close()
