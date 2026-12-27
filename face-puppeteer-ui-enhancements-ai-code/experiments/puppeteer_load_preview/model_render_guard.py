"""Lock around THA4 rendering whose stuck holder can be left behind.

A native CUDA / TensorRT call that never returns keeps its lock forever. With a
plain RLock the replacement worker, model reload, source switch and window close
all waited on it, the last three on the wx thread.
"""
from __future__ import annotations

import threading
import time
from typing import Callable, Optional


class ModelRenderGuard:
    """Re-entrant ``with`` lock. The main thread never waits past the stuck limit."""

    _POLL_SEC = 0.1

    def __init__(self, stuck_limit_sec: Callable[[], float],
                 on_abandon: Optional[Callable[[], None]] = None):
        self._stuck_limit_sec = stuck_limit_sec
        self._on_abandon = on_abandon
        self._meta = threading.Lock()
        self._lock = threading.RLock()
        self._held_since = 0.0
        self._local = threading.local()
        self.abandoned = 0

    def _stack(self) -> list:
        stack = getattr(self._local, "stack", None)
        if stack is None:
            stack = self._local.stack = []
        return stack

    def held_seconds(self) -> float:
        since = self._held_since
        return time.monotonic() - since if since > 0.0 else 0.0

    def abandon_if_stuck(self) -> bool:
        """Swap in a fresh lock when the holder is over the limit."""
        limit = float(self._stuck_limit_sec())
        with self._meta:
            if self._held_since <= 0.0 or time.monotonic() - self._held_since < limit:
                return False
            self._lock = threading.RLock()
            self._held_since = 0.0
            self.abandoned += 1
        if self._on_abandon is not None:
            self._on_abandon()
        return True

    def __enter__(self) -> "ModelRenderGuard":
        stack = self._stack()
        on_main = threading.current_thread() is threading.main_thread()
        while True:
            lock = self._lock
            if lock.acquire(timeout=self._POLL_SEC):
                with self._meta:
                    if lock is self._lock:
                        if lock not in stack:
                            self._held_since = time.monotonic()
                        stack.append(lock)
                        return self
                lock.release()  # abandoned while we waited; use the new one
            elif on_main:
                self.abandon_if_stuck()

    def __exit__(self, *exc) -> None:
        stack = self._stack()
        lock = stack.pop()
        with self._meta:
            if lock is self._lock and lock not in stack:
                self._held_since = 0.0
        lock.release()
