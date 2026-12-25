"""Interactive operator menu for the server (the original five modes, plus status and quit).

``ServerShell`` takes its input and output functions as parameters, so tests can drive the whole
menu with a scripted list of answers.
"""

from __future__ import annotations

import threading
from collections.abc import Callable

from protocol.packet_format import Priority
from server.alert_server import AlertServer
from server.reliability import AlertHandle

MENU = """
==================================================
=== ALERT MENU ===
==================================================
1. Send single alert (all clients)
2. Send single alert (selective clients)
3. Queue messages (batch mode - with selective option)
4. Process all queued messages
5. View connected clients
6. Show status and statistics
q. Quit"""

PRIORITY_CHOICES = {
    "1": Priority.HIGH,
    "2": Priority.NORMAL,
    "3": Priority.LOW,
    "": Priority.NORMAL,
}


class ShellExit(Exception):
    """Raised when the operator quits or input ends (EOF)."""


class ServerShell:
    def __init__(
        self,
        server: AlertServer,
        input_fn: Callable[[str], str] = input,
        print_fn: Callable[..., None] = print,
    ) -> None:
        self.server = server
        self._input = input_fn
        self._print = print_fn

    # -- plumbing ---------------------------------------------------------------------------
    def ask(self, prompt: str) -> str:
        try:
            return self._input(prompt).strip()
        except EOFError:
            raise ShellExit from None

    def run(self) -> None:
        """Loop until the operator quits or stdin closes."""
        try:
            while True:
                self._print(MENU)
                choice = self.ask("\nSelect mode (1-6, q) [default=1]: ").lower()
                if choice in ("q", "quit", "exit"):
                    raise ShellExit
                {
                    "2": self.send_selective,
                    "3": self.batch_queue,
                    "4": self.process_queue,
                    "5": self.view_clients,
                    "6": self.show_status,
                }.get(choice, self.send_to_all)()
        except ShellExit:
            return

    # -- shared prompts ---------------------------------------------------------------------
    def ask_priority(self, prompt: str = "Select priority (1=HIGH, 2=NORMAL, 3=LOW) [default=2]: "):
        return PRIORITY_CHOICES.get(self.ask(prompt), Priority.NORMAL)

    def ask_clients(self, prompt: str) -> list[int] | None:
        """Ask which clients; None means all. Re-asks until the ids are valid."""
        connected = {c.id for c in self.server.registry.snapshot()}
        if not connected:
            self._print("[ERROR] No clients connected!")
            return None
        self._print("\n--- SELECT CLIENTS ---")
        self._print(self.server.registry.describe())
        while True:
            answer = self.ask(prompt).lower()
            if answer in ("", "all"):
                return None
            try:
                ids = [int(part) for part in answer.split(",")]
            except ValueError:
                self._print("[ERROR] Please enter valid integer IDs or 'all'")
                continue
            invalid = [i for i in ids if i not in connected]
            if invalid:
                self._print(f"[ERROR] Invalid client IDs: {invalid}")
                continue
            return ids

    def report_when_done(self, handle: AlertHandle) -> None:
        """Print the outcome of an alert from a background thread (the menu stays usable)."""

        def wait_and_report() -> None:
            handle.wait()
            self._print(f"[RESULT] {handle.summary()}")

        threading.Thread(target=wait_and_report, daemon=True, name="report").start()

    # -- menu modes -------------------------------------------------------------------------
    def send_to_all(self) -> None:
        self._send(selective=False)

    def send_selective(self) -> None:
        self._send(selective=True)

    def _send(self, selective: bool) -> None:
        self._print("\n--- ENTER ALERT ---")
        client_ids = None
        if selective:
            client_ids = self.ask_clients("\nEnter client IDs (comma-separated, or 'all'): ")
        priority = self.ask_priority()
        text = self.ask("Enter ALERT: ")
        if not text:
            self._print("[SKIP] No message entered")
            return
        handle = self.server.send_alert(text, priority, client_ids)
        self._print(
            f"[SEND] alert #{handle.seq} ({priority.name}) -> clients {sorted(handle.deliveries)}"
        )
        if handle.unknown_ids:
            self._print(f"[WARN] not connected: {handle.unknown_ids}")
        self.report_when_done(handle)

    def batch_queue(self) -> None:
        self._print("\n=== Batch Queue Mode ===")
        self._print("HIGH alerts are sent at once; NORMAL and LOW wait in the priority queue.")
        same = self.ask("Use same clients for all messages? (y/n) [default=y]: ").lower() != "n"
        default_ids = (
            self.ask_clients("Enter client IDs (comma-separated, or 'all') [default=all]: ")
            if same
            else None
        )
        added = 0
        while True:
            text = self.ask("\nEnter message (or press Enter to finish): ")
            if not text:
                break
            priority = self.ask_priority("  Priority (1=HIGH, 2=NORMAL, 3=LOW) [default=2]: ")
            ids = default_ids
            if not same:
                ids = self.ask_clients("  Client IDs (comma-separated/'all'): ")
            outcome = self.server.queue_alert(text, priority, ids)
            if outcome.handle is not None:
                self._print(f"  HIGH sent immediately as alert #{outcome.handle.seq}")
                self.report_when_done(outcome.handle)
            else:
                if outcome.queued.dropped is not None:
                    self._print("  [QUEUE FULL] oldest alert of this priority was dropped")
                self._print(f"  Queued: {priority.name} -> {'all' if not ids else ids}")
            added += 1
        if added:
            self._print(f"\n[BATCH] {len(self.server.queue)} messages waiting. Use mode 4 to send.")
        else:
            self._print("[BATCH] No messages added")

    def process_queue(self) -> None:
        total = len(self.server.queue)
        if total == 0:
            self._print("[QUEUE] Queue is empty!")
            return
        self._print(f"\n[QUEUE] Sending {total} queued alerts, most urgent first...")
        handles = self.server.drain_queue()
        for i, handle in enumerate(handles, 1):
            self._print(f"[SEND {i}/{total}] #{handle.seq} {handle.priority.name}: {handle.text}")
        for handle in handles:
            handle.wait()
        self._print(f"[QUEUE] All {len(handles)} alerts finished.")
        for handle in handles:
            self._print(f"  {handle.summary()}")

    def view_clients(self) -> None:
        self._print("\n" + "-" * 50 + "\nCONNECTED CLIENTS:\n" + "-" * 50)
        self._print(self.server.registry.describe())
        self._print("-" * 50)

    def show_status(self) -> None:
        st = self.server.status()
        sender, srv = st["sender"], st["server"]
        self._print(
            f"\nclients={st['clients']} in-flight={st['in_flight']} queued={st['queued']} "
            f"overflow-drops={st['queue_overflow_drops'] or 0}\n"
            f"sent={sender['first_transmissions']} retransmitted={sender['retransmissions']} "
            f"acks={sender['acks_received']} delivered={sender['deliveries_ok']} "
            f"failed={sender['deliveries_failed']}\n"
            f"malformed-packets={srv['malformed']} evicted-clients={srv['clients_evicted']}"
        )
