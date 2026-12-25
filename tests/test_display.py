import io

from client.core import Alert
from client.display import (
    BEEP_GAP,
    PRIORITY_DISPLAY,
    format_alert,
    play_alert_sound,
    show_alert,
)
from protocol.packet_format import Priority


def test_format_alert_keeps_original_labels_and_seq():
    assert "[HIGH PRIORITY]" in format_alert(Alert(3, Priority.HIGH, "Fire"))
    assert "\033[91m" in format_alert(Alert(3, Priority.HIGH, "Fire"))  # red
    assert "\033[93m" in format_alert(Alert(3, Priority.NORMAL, "x"))  # yellow
    assert "\033[96m" in format_alert(Alert(3, Priority.LOW, "x"))  # cyan
    assert format_alert(Alert(9, Priority.LOW, "hello")).endswith("hello (SEQ=9)")


def test_only_high_priority_beeps_five_times():
    assert [PRIORITY_DISPLAY[p][1] for p in Priority] == [5, 0, 0]


def run_beeps(priority, system):
    sleeps, runs, out = [], [], io.StringIO()
    n = play_alert_sound(priority, system, sleeps.append, lambda *a, **k: runs.append(a[0]), out)
    return n, sleeps, runs, out.getvalue()


def test_high_beeps_five_times_with_gap_on_linux_terminal_bell():
    n, sleeps, runs, out = run_beeps(Priority.HIGH, "Linux")
    assert n == 5 and sleeps == [BEEP_GAP] * 5 and out == "\a" * 5 and runs == []


def test_macos_uses_osascript_without_a_shell():
    n, _, runs, _ = run_beeps(Priority.HIGH, "Darwin")
    assert n == 5 and runs == [["osascript", "-e", "beep"]] * 5


def test_normal_and_low_are_silent():
    for prio in (Priority.NORMAL, Priority.LOW):
        n, sleeps, runs, out = run_beeps(prio, "Linux")
        assert (n, sleeps, runs, out) == (0, [], [], "")


def test_sound_failure_never_raises():
    def boom(*a, **k):
        raise OSError("no audio")

    out = io.StringIO()
    assert play_alert_sound(Priority.HIGH, "Darwin", lambda s: None, boom, out) == 5
    assert out.getvalue() == "\a" * 5  # falls back to the terminal bell


def test_show_alert_prints_and_respects_no_sound(capsys):
    show_alert(Alert(1, Priority.HIGH, "Evacuate"), sound=False)
    assert "Evacuate" in capsys.readouterr().out
