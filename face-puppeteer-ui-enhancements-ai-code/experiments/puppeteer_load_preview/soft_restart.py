"""Soft restart: replace this process when its GPU context can no longer work (f-076).

After the display driver resets the card (Windows event "Display 4101", TDR), or
while graphics memory stays full, every CUDA call of this process fails at once.
The infer worker then looks alive and is never "stuck", and reloading the model
in the same process fails as well. Only a new process gets a new CUDA context.

- ``InferHealth``  decides from real inference results; no torch, no wx.
- ``Budget``       limits restarts across processes, so a broken card cannot loop.
- run as a script  waits for the old process, then for the card, then starts EVS.

EVS_SOFT_RESTART=0 turns the automatic restart off.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from typing import Callable, Optional

BOOT_ENV = "EVS_SOFT_RESTART_BOOT"

LOST, OOM, OTHER, OK, HANG = "device_lost", "out_of_memory", "other", "ok", "hang"


def enabled() -> bool:
    return os.environ.get("EVS_SOFT_RESTART", "1").strip().lower() not in ("0", "false", "no", "off")


def classify(exc: BaseException) -> str:
    text = ("%s %s" % (type(exc).__name__, exc)).lower()
    if "out of memory" in text or "outofmemory" in text or "alloc_failed" in text:
        return OOM
    if any(word in text for word in ("cuda error", "cuda_error", "device_lost", "device lost",
                                     "device-side", "cublas_status", "cudnn_status")):
        return LOST
    return OTHER


def run_probe(probe: Callable[[], None], timeout: float = 5.0) -> str:
    """Run a tiny GPU job on its own thread; a call that never returns is HANG."""
    result = [HANG]

    def job():
        try:
            probe()
            result[0] = OK
        except Exception as exc:
            kind = classify(exc)
            result[0] = LOST if kind == OTHER else kind

    thread = threading.Thread(target=job, name="gpu-probe", daemon=True)
    thread.start()
    thread.join(timeout)
    return result[0]


class InferHealth:
    """Call ``failed`` from the infer worker and ``step`` about once a second."""

    MIN_FAILURES = 5
    FAILING_SEC = 5.0     # failing without one good frame, before the card is probed
    OOM_SEC = 20.0        # memory may be freed by another program: wait this long
    SILENT_SEC = 30.0     # fed with fresh poses, no result and no error either
    PREPARE_SEC = 75.0    # one-time CUDA Graph / TensorRT preparation

    def __init__(self):
        self._lock = threading.Lock()
        self._count = 0
        self._since: Optional[float] = None
        self._fed_since: Optional[float] = None
        self._kind = OTHER
        self._freed = False
        self.last_error = ""

    def failed(self, exc: BaseException, now: float) -> int:
        with self._lock:
            if self._since is None:
                self._since = now
            self._count += 1
            self._kind = classify(exc)
            self.last_error = ("%s: %s" % (type(exc).__name__, exc))[:400]
            return self._count

    def step(self, now: float, *, last_ok: float, fed: bool, preparing: bool,
             probe: Callable[[], str]) -> Optional[str]:
        """None, "free_memory", or "restart:<reason>"."""
        with self._lock:
            if self._since is not None and last_ok >= self._since:
                self._since, self._count, self._freed = None, 0, False
            if not fed or self._fed_since is None or last_ok >= self._fed_since:
                self._fed_since = now if fed else None
            since, count, kind, fed_since = self._since, self._count, self._kind, self._fed_since
        if since is not None and count >= self.MIN_FAILURES and now - since >= self.FAILING_SEC:
            state = probe()
            if state in (LOST, HANG):
                return "restart:" + state
            if state == OOM or kind == OOM:
                if not self._freed:
                    self._freed = True
                    return "free_memory"
                if now - since >= self.OOM_SEC:
                    return "restart:" + OOM
                return None
        limit = self.PREPARE_SEC if preparing else self.SILENT_SEC
        if fed_since is not None and now - fed_since >= limit:
            return "restart:no_inference"
        return None


class Budget:
    """At most ``limit`` restarts in ``window`` seconds, remembered on disk."""

    def __init__(self, path: str, limit: int = 3, window: float = 600.0):
        self.path, self.limit, self.window = path, limit, window

    def _recent(self, now: float) -> list:
        try:
            with open(self.path, encoding="utf-8") as handle:
                times = json.load(handle)["times"]
            return [float(t) for t in times if 0.0 <= now - float(t) < self.window]
        except Exception:
            return []

    def take(self, now: Optional[float] = None) -> bool:
        now = time.time() if now is None else now
        times = self._recent(now)
        if len(times) >= self.limit:
            return False
        try:
            with open(self.path, "w", encoding="utf-8") as handle:
                json.dump({"times": times + [now]}, handle)
        except OSError:
            return False  # without a record it could loop: do not restart
        return True


def state_path() -> str:
    from portable_process_env import debug_log_path
    return os.path.join(os.path.dirname(debug_log_path("soft-restart")), "soft-restart.json")


def log(message: str, **data) -> None:
    try:
        from perf_diag import append_line
        from portable_process_env import debug_log_path
        append_line(debug_log_path("soft-restart"), json.dumps(dict(
            time=time.strftime("%Y-%m-%d %H:%M:%S"), pid=os.getpid(), message=message, **data),
            ensure_ascii=False))
    except Exception:
        pass


def spawn_helper(reason: str) -> bool:
    """Start the helper that outlives this process. False: do not close."""
    flags = 0x08000000 | 0x00000200  # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
    try:
        child = subprocess.Popen(
            [sys.executable, os.path.abspath(__file__), "--pid", str(os.getpid()), "--reason", reason],
            cwd=os.path.dirname(os.path.abspath(__file__)), creationflags=flags,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1.0)
        return child.poll() is None
    except Exception as exc:
        log("helper failed to start", error=repr(exc))
        return False


# ------------------------------------------------------------------ helper
def wait_for_exit(pid: int, patience: float) -> str:
    """Wait for ``pid``; end it when it does not go by itself.

    The handle is opened while the old EVS still runs, so a reused PID cannot be hit.
    """
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel32.OpenProcess(0x00100000 | 0x0001, False, pid)  # SYNCHRONIZE | TERMINATE
    if not handle:
        return "gone"
    try:
        if kernel32.WaitForSingleObject(handle, int(patience * 1000)) == 0:
            return "closed"
        kernel32.TerminateProcess(handle, 1)
        return "terminated" if kernel32.WaitForSingleObject(handle, 15000) == 0 else "alive"
    finally:
        kernel32.CloseHandle(handle)


def free_memory_mb() -> Optional[int]:
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10, creationflags=0x08000000).stdout
        return int(out.strip().splitlines()[0])
    except Exception:
        return None


def wait_for_card(need_mb: int, patience: float, read=free_memory_mb, sleep=time.sleep) -> Optional[int]:
    """Until the card answers with enough free memory twice in a row, or patience ends."""
    deadline = time.monotonic() + patience
    good, free = 0, None
    while time.monotonic() < deadline:
        free = read()
        good = good + 1 if free is not None and free >= need_mb else 0
        if good >= 2:
            break
        sleep(1.5)
    return free


def launch(reason: str) -> subprocess.Popen:
    from start_with_splash import _demo_root, _preview_script, _repo_root
    repo = _repo_root()
    demo = _demo_root(repo)
    env = os.environ.copy()
    # EVS_EARLY_SPLASH=1 without a splash host: comes back quietly, no start picture.
    env.update({BOOT_ENV: reason, "EVS_EARLY_SPLASH": "1", "THA4_PORTABLE_ROOT": repo,
                "THA4_WORKSPACE": os.path.join(repo, "workspace"),
                "PYTHONPATH": os.path.join(demo, "src")})
    return subprocess.Popen([sys.executable, _preview_script()], cwd=demo, env=env,
                            creationflags=0x08000000)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--reason", default="manual")
    args = parser.parse_args()
    old = wait_for_exit(args.pid, 25.0)
    log("old process", old_pid=args.pid, state=old, reason=args.reason)
    if old == "alive":
        return 1  # it still owns the camera and the memory: a second one would not work
    free = wait_for_card(int(os.environ.get("EVS_SOFT_RESTART_NEED_MB", "2000")), 60.0)
    for attempt in (1, 2):
        child = launch(args.reason)
        log("started", child_pid=child.pid, attempt=attempt, free_mb=free)
        try:
            code = child.wait(timeout=30.0)
        except subprocess.TimeoutExpired:
            return 0
        log("ended early", code=code)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
