"""Turn SIGTERM into the same clean shutdown path as Ctrl-C, reliably.

Why this is not just ``signal.signal(SIGTERM, handler)``: a signal sent to a process may be
delivered to *any* of its threads. If it lands on a worker thread while the main thread is blocked
reading the keyboard, Python never runs the handler and the program keeps running (a rare hang,
about 1 run in 100, found when a test stopped a server with SIGTERM). Also, CPython drops an
exception raised by a handler that happens to run inside a garbage-collection callback.

The fix: block SIGTERM in every thread, let one small thread wait for it with ``sigwait``, and have
that thread interrupt the *main* thread (as if Ctrl-C was pressed) until the main thread notices.
Call ``install()`` before starting any other thread, so they inherit the block.
"""

from __future__ import annotations

import signal
import threading

_HAS_SIGWAIT = hasattr(signal, "pthread_sigmask") and hasattr(signal, "sigwait")


class GracefulSigterm:
    RETRY_SECONDS = 0.5

    def __init__(self) -> None:
        self._handled = threading.Event()
        self._main_ident = threading.main_thread().ident

    def install(self) -> None:
        if not _HAS_SIGWAIT:  # not POSIX: fall back to a plain handler
            signal.signal(signal.SIGTERM, self._raise)
            return
        signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM})
        threading.Thread(target=self._wait_for_sigterm, daemon=True, name="sigterm").start()

    def mark_handled(self) -> None:
        """Call this first thing in ``except KeyboardInterrupt`` (and in ``finally``)."""
        self._handled.set()

    @staticmethod
    def _raise(signum, frame) -> None:
        raise KeyboardInterrupt

    def _wait_for_sigterm(self) -> None:
        signal.sigwait({signal.SIGTERM})
        while not self._handled.is_set():
            signal.pthread_kill(self._main_ident, signal.SIGINT)  # wakes a blocked read, too
            self._handled.wait(self.RETRY_SECONDS)
