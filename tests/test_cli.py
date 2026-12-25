"""The operator menu, driven by scripted answers against a server with simulated clients."""

import time

import pytest

from protocol.packet_format import Packet, PacketType, Priority, decode
from server.alert_server import AlertServer
from server.cli import ServerShell
from server.config import ServerConfig
from server.reliability import ReliabilityConfig


class Wire:
    """A fake socket: records what the server sends; recvfrom just times out."""

    def __init__(self):
        self.sent = []

    def sendto(self, data, addr):
        self.sent.append((decode(data), addr))
        return len(data)

    def settimeout(self, timeout):
        pass

    def recvfrom(self, size):
        time.sleep(0.02)
        raise TimeoutError

    def getsockname(self):
        return ("127.0.0.1", 5000)

    def alerts_to(self, addr):
        return [p.text for p, a in self.sent if a == addr and p.type is PacketType.ALERT]


class Shell:
    def __init__(self, answers, n_clients=3):
        self.wire = Wire()
        self.server = AlertServer(
            ServerConfig(reliability=ReliabilityConfig(0.05, 0.01, 0.5, max_retries=0)),
            sock=self.wire,
        )
        self.addrs = []
        for i in range(n_clients):
            addr = ("127.0.0.1", 9000 + i)
            self.server.handle_datagram(Packet(PacketType.JOIN).encode(), addr)
            self.addrs.append(addr)
        self.answers = iter(answers)
        self.out = []
        self.shell = ServerShell(
            self.server, self._input, lambda *a: self.out.append(" ".join(map(str, a)))
        )

    def _input(self, prompt):
        self.out.append(prompt)
        try:
            return next(self.answers)
        except StopIteration:
            raise EOFError from None

    def run(self):
        self.server.start()
        try:
            self.shell.run()
            time.sleep(0.1)  # let background "[RESULT]" reporters print
        finally:
            self.server.stop()

    @property
    def text(self):
        return "\n".join(self.out)


def test_default_mode_sends_to_all():
    s = Shell(["", "1", "Fire in lab"])  # default mode, HIGH, message
    s.run()
    assert all(s.wire.alerts_to(a) == ["Fire in lab"] for a in s.addrs)
    assert "[SEND] alert #1 (HIGH)" in s.text


def test_empty_message_is_skipped():
    s = Shell(["1", "2", ""])
    s.run()
    assert "[SKIP]" in s.text and not any(s.wire.alerts_to(a) for a in s.addrs)


def test_selective_mode_validates_ids_then_sends():
    s = Shell(["2", "x", "9", "1,3", "2", "just you two"])
    s.run()
    assert "valid integer IDs" in s.text and "Invalid client IDs: [9]" in s.text
    assert [bool(s.wire.alerts_to(a)) for a in s.addrs] == [True, False, True]


def test_selective_all_keyword():
    s = Shell(["2", "all", "2", "hello"])
    s.run()
    assert all(s.wire.alerts_to(a) == ["hello"] for a in s.addrs)


def test_selective_with_no_clients_connected():
    s = Shell(["2", "2", "hi"], n_clients=0)
    s.run()
    assert "No clients connected" in s.text


def test_batch_then_process_sends_by_priority():
    answers = [
        "3", "y", "all",  # batch mode, same clients, all
        "low one", "3",
        "normal one", "2",
        "urgent one", "1",  # HIGH goes out immediately
        "",  # finish batch
        "4",  # process queue
    ]
    s = Shell(answers)
    s.run()
    assert s.wire.alerts_to(s.addrs[0]) == ["urgent one", "normal one", "low one"]
    assert "HIGH sent immediately" in s.text and "All 2 alerts finished" in s.text


def test_batch_per_message_clients():
    s = Shell(["3", "n", "msg a", "2", "1", "msg b", "2", "2,3", "", "4"])
    s.run()
    assert s.wire.alerts_to(s.addrs[0]) == ["msg a"]
    assert s.wire.alerts_to(s.addrs[1]) == ["msg b"]
    assert s.wire.alerts_to(s.addrs[2]) == ["msg b"]


def test_batch_with_nothing_entered():
    s = Shell(["3", "y", "all", ""])
    s.run()
    assert "No messages added" in s.text


def test_process_empty_queue():
    s = Shell(["4"])
    s.run()
    assert "Queue is empty" in s.text


def test_queue_overflow_is_reported_to_operator():
    answers = ["3", "y", "all"] + ["m", "3"] * 201 + [""]
    s = Shell(answers)
    s.run()
    assert "[QUEUE FULL]" in s.text
    assert s.server.queue.stats().overflow_drops[Priority.LOW] == 1


def test_view_clients_status_and_quit():
    s = Shell(["5", "6", "q", "never reached"])
    s.run()
    assert "[1] 127.0.0.1:9000" in s.text and "clients=3" in s.text
    assert "never reached" not in s.text


def test_eof_ends_the_menu_cleanly():
    s = Shell([])
    s.run()  # input() raises EOFError immediately: must return, not crash
    assert "ALERT MENU" in s.text


@pytest.mark.parametrize("quit_word", ["q", "quit", "exit", "Q"])
def test_quit_words(quit_word):
    Shell([quit_word]).run()
