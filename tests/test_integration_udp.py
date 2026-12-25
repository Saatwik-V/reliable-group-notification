"""Real sockets, real threads, real timers on 127.0.0.1 (ephemeral ports, so no clashes).

Timeouts are shortened so each test takes well under a couple of seconds. The lossy tests wrap the
sockets in LossyUdpSocket so the real code paths see real packet loss.
"""

import logging
import socket
import threading
import time

import pytest

from client.alert_client import AlertClient, ClientConfig
from netsim import LossyUdpSocket, NetworkConditions
from protocol.packet_format import Packet, PacketType, Priority
from server.alert_server import AlertServer
from server.config import ServerConfig
from server.reliability import ReliabilityConfig

FAST = ReliabilityConfig(initial_rto=0.1, min_rto=0.02, max_rto=0.5, max_retries=12)


def udp_socket():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", 0))
    return sock


def client_config(server, **kw):
    return ClientConfig(
        server_host=server.address[0], server_port=server.address[1],
        heartbeat_interval=0.1, server_timeout=0.4, join_first_wait=0.1, sound=False, **kw,
    )


def wait_until(predicate, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def test_end_to_end_alert_priority_and_selective_delivery():
    with AlertServer(ServerConfig(port=0, reliability=FAST)) as server:
        clients = [AlertClient(client_config(server)).start() for _ in range(3)]
        try:
            assert [c.client_id for c in clients] == [1, 2, 3]
            everyone = server.send_alert("all hands", "HIGH")
            only_two = server.send_alert("two only", "NORMAL", client_ids=[2])
            assert everyone.wait(3) and only_two.wait(3)
            assert everyone.delivered_ids == [1, 2, 3] and only_two.delivered_ids == [2]
            # The client ACKs first and records the alert a moment later, so wait for that.
            assert wait_until(lambda: len(clients[1].alerts) == 2)
            assert [a.text for a in clients[0].alerts] == ["all hands"]
            assert [a.text for a in clients[1].alerts] == ["all hands", "two only"]
            assert clients[0].alerts[0].priority is Priority.HIGH
        finally:
            for c in clients:
                c.stop()


def test_alerts_survive_30_percent_loss_in_both_directions_exactly_once():
    cond = NetworkConditions(loss=0.3, duplicate=0.1, reorder=0.2, delay_min=0.0, delay_max=0.01)
    server_sock = LossyUdpSocket(udp_socket(), cond, seed=1, name="server")
    server = AlertServer(ServerConfig(reliability=FAST, client_timeout=None), sock=server_sock)
    server.start()
    clients = []
    try:
        for i in range(3):
            sock = LossyUdpSocket(udp_socket(), cond, seed=1, name=f"client{i}")
            cfg = ClientConfig(
                server_host="127.0.0.1", server_port=server.address[1], heartbeat_interval=0.1,
                server_timeout=0.4, join_attempts=12, join_first_wait=0.1, sound=False,
            )
            clients.append(AlertClient(cfg, sock=sock).start())
        handles = [server.send_alert(f"alert {i}", "NORMAL") for i in range(15)]
        assert all(h.wait(20) for h in handles)
        assert all(h.failed_ids == [] for h in handles)
        assert wait_until(lambda: all(len(c.alerts) == 15 for c in clients))
        for c in clients:
            texts = [a.text for a in c.alerts]
            assert sorted(texts) == sorted(f"alert {i}" for i in range(15))  # all, no repeats
        assert server.sender.stats.retransmissions > 0  # loss really happened and was repaired
        assert server_sock.lost > 0
    finally:
        for c in clients:
            c.stop()
        server.stop()
        server_sock.close()


def test_join_is_retried_when_the_first_packets_are_lost():
    cond = NetworkConditions(loss=0.7)
    with AlertServer(ServerConfig(port=0, reliability=FAST)) as server:
        sock = LossyUdpSocket(udp_socket(), cond, seed=4, name="joiner")
        cfg = ClientConfig(
            server_host="127.0.0.1", server_port=server.address[1], join_attempts=30,
            join_first_wait=0.02, heartbeat_interval=0.1, server_timeout=0.4, sound=False,
        )
        client = AlertClient(cfg, sock=sock)
        try:
            client.start()
            assert client.client_id == 1 and sock.lost > 0
        finally:
            client.stop()
            sock.close()


def test_client_gives_up_cleanly_when_no_server_is_there():
    dead = udp_socket()  # bound but silent, then closed: nothing will answer
    port = dead.getsockname()[1]
    dead.close()
    cfg = ClientConfig(server_port=port, join_attempts=2, join_first_wait=0.05,
                       heartbeat_interval=0.1, server_timeout=0.4, sound=False)
    with pytest.raises(ConnectionError, match="Is it running"):
        AlertClient(cfg).start()


def test_crashed_client_is_evicted_by_heartbeat_timeout():
    with AlertServer(ServerConfig(port=0, reliability=FAST, client_timeout=0.5)) as server:
        client = AlertClient(client_config(server)).start()
        assert wait_until(lambda: len(server.registry) == 1)
        client.abort()  # "crash": no LEAVE, no more heartbeats
        assert wait_until(lambda: len(server.registry) == 0, timeout=3)
        assert server.stats.clients_evicted == 1


def test_healthy_client_with_heartbeats_is_not_evicted():
    with AlertServer(ServerConfig(port=0, reliability=FAST, client_timeout=0.5)) as server:
        with AlertClient(client_config(server)) as client:
            time.sleep(1.2)  # more than twice the timeout
            assert len(server.registry) == 1 and client.client_id == 1


def test_graceful_leave_removes_client_immediately():
    with AlertServer(ServerConfig(port=0, reliability=FAST)) as server:
        client = AlertClient(client_config(server)).start()
        client.stop()
        assert wait_until(lambda: len(server.registry) == 0, timeout=2)
        assert server.stats.clients_evicted == 0


def test_client_rejoins_after_server_restart_and_sees_alert_with_reused_seq():
    """Original bug: after a server restart sequence numbers restart at 1, and the client's
    duplicate filter silently swallowed the new alerts."""
    first = AlertServer(ServerConfig(port=0, reliability=FAST)).start()
    port = first.address[1]
    client = AlertClient(client_config(first)).start()
    try:
        h1 = first.send_alert("before restart")
        assert h1.wait(3) and h1.seq == 1
        first.stop()
        second = AlertServer(ServerConfig(port=port, reliability=FAST)).start()
        try:
            joined = wait_until(lambda: len(second.registry) == 1, timeout=5)
            assert joined, "client did not re-join"
            h2 = second.send_alert("after restart")
            assert h2.seq == 1 and h2.wait(3) and h2.delivered_ids
            assert wait_until(lambda: len(client.alerts) == 2)
            assert [a.text for a in client.alerts] == ["before restart", "after restart"]
        finally:
            second.stop()
    finally:
        client.stop()


def test_garbage_datagrams_do_not_disturb_a_running_server():
    with AlertServer(ServerConfig(port=0, reliability=FAST)) as server:
        attacker = udp_socket()
        for junk in (b"", b"\x00" * 1500, b"UA" + b"\xff" * 40, b"JOIN|0|NORMAL|"):
            attacker.sendto(junk, server.address)
        with AlertClient(client_config(server)) as client:
            handle = server.send_alert("still works")
            assert handle.wait(3) and handle.delivered_ids == [client.client_id]
        assert server.stats.malformed >= 3
        attacker.close()


def test_client_ignores_packets_from_unexpected_sources_and_corrupt_data():
    with AlertServer(ServerConfig(port=0, reliability=FAST)) as server:
        with AlertClient(client_config(server)) as client:
            spoof = udp_socket()
            fake = Packet(PacketType.ALERT, 99, Priority.HIGH, server.session, b"FAKE").encode()
            spoof.sendto(fake, client.address)
            spoof.sendto(b"garbage", client.address)
            time.sleep(0.2)
            assert client.alerts == []
            spoof.close()


def test_server_stop_is_graceful_and_idempotent_and_releases_the_port():
    server = AlertServer(ServerConfig(port=0)).start()
    port = server.address[1]
    server.stop()
    server.stop()
    rebind = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rebind.bind(("127.0.0.1", port))  # would fail if the socket had leaked
    rebind.close()
    assert not any(t.name.startswith("udpalerts-") and t.is_alive() for t in threading.enumerate())


def test_start_twice_and_bind_conflict_are_reported_clearly():
    with AlertServer(ServerConfig(port=0)) as server:
        with pytest.raises(RuntimeError, match="already started"):
            server.start()
        clash = AlertServer(ServerConfig(host="127.0.0.1", port=server.address[1]))
        with pytest.raises(OSError, match="cannot bind UDP"):
            clash.start()
    with pytest.raises(RuntimeError):
        AlertServer().address  # noqa: B018 - not started


def test_drain_queue_with_real_threads_respects_window():
    cfg = ServerConfig(port=0, reliability=FAST, max_in_flight=3)
    with AlertServer(cfg) as server:
        with AlertClient(client_config(server)):
            for i in range(10):
                server.queue_alert(f"n{i}", "NORMAL")
            handles = server.drain_queue(timeout=5)
            assert len(handles) == 10 and all(h.wait(3) for h in handles)
            assert server.status()["queued"] == 0


def test_logging_is_used_instead_of_print(caplog, capsys):
    with caplog.at_level(logging.INFO, logger="udpalerts"):
        with AlertServer(ServerConfig(port=0)) as server:
            with AlertClient(client_config(server)):
                pass
    assert any("server listening" in r.message for r in caplog.records)
    assert capsys.readouterr().out == ""  # the library itself prints nothing
