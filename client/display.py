"""How a client shows an alert: colour-coded line plus (for HIGH) five beeps.

This keeps the behaviour of the original client (red / yellow / cyan labels, five beeps for HIGH
priority, macOS ``osascript`` beep, Windows ``winsound``, terminal bell elsewhere) but separates it
from the networking so it can be tested and switched off (``--no-sound``).
"""

from __future__ import annotations

import platform
import subprocess
import sys
import threading
import time
from collections.abc import Callable

from client.core import Alert
from protocol.packet_format import Priority


class Colors:
    RED = "\033[91m"
    YELLOW = "\033[93m"
    CYAN = "\033[96m"
    GREEN = "\033[92m"
    RESET = "\033[0m"
    BOLD = "\033[1m"


# priority -> (coloured label, number of beeps)
PRIORITY_DISPLAY: dict[Priority, tuple[str, int]] = {
    Priority.HIGH: (f"{Colors.RED}🔴 [HIGH PRIORITY]{Colors.RESET}", 5),
    Priority.NORMAL: (f"{Colors.YELLOW}🟡 [NORMAL]{Colors.RESET}", 0),
    Priority.LOW: (f"{Colors.CYAN}🔵 [LOW]{Colors.RESET}", 0),
}
BEEP_GAP = 0.15  # seconds between beeps


def format_alert(alert: Alert) -> str:
    label, _ = PRIORITY_DISPLAY[alert.priority]
    return f"{label} {alert.text} (SEQ={alert.seq})"


def play_alert_sound(
    priority: Priority,
    system: str | None = None,
    sleep: Callable[[float], None] = time.sleep,
    run: Callable[..., object] = subprocess.run,
    out=None,
) -> int:
    """Beep for HIGH alerts. Returns how many beeps were attempted. Never raises."""
    count = PRIORITY_DISPLAY[priority][1]
    system = system or platform.system()
    out = out or sys.stdout
    for _ in range(count):
        try:
            if system == "Darwin":
                run(["osascript", "-e", "beep"], check=False, capture_output=True)
            elif system == "Windows":
                import winsound  # standard library, Windows only

                winsound.Beep(1000, 100)
            else:
                out.write("\a")  # terminal bell
                out.flush()
        except Exception:  # a missing sound system must never break alert delivery
            out.write("\a")
            out.flush()
        sleep(BEEP_GAP)
    return count


def show_alert(alert: Alert, sound: bool = True, out=None) -> None:
    """Print the alert and beep in a background thread (so ACK/receive handling is not delayed)."""
    out = out or sys.stdout
    print(f"\n{format_alert(alert)}", file=out, flush=True)
    if sound and PRIORITY_DISPLAY[alert.priority][1] > 0:
        threading.Thread(
            target=play_alert_sound, args=(alert.priority,), daemon=True, name="beep"
        ).start()
