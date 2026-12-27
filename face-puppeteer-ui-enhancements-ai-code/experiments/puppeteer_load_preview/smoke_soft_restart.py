"""Smoke tests for the soft restart (f-076). No window; ``--gpu`` adds a real dead CUDA context."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time

_ROOT = os.path.dirname(os.path.abspath(__file__))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import soft_restart as S


def drive(seconds, *, fails=0, error="CUDA error: unknown error", probe=S.OK, fed=True,
          ok_every=0.0, preparing=False):
    """Simulated clock; returns [(second, action)] until a restart is asked for."""
    health, last_ok, seen = S.InferHealth(), 0.0, []
    for second in range(1000, 1000 + seconds):
        for _ in range(fails):
            health.failed(RuntimeError(error), float(second))
        if ok_every and (second - 1000) % ok_every == 0:
            last_ok = second + .5
        action = health.step(second + .9, last_ok=last_ok, fed=fed, preparing=preparing,
                             probe=lambda: probe)
        if action:
            seen.append((second - 1000, action))
            if action.startswith("restart"):
                break
    return seen


def test_decisions():
    assert drive(60, fails=3, probe=S.LOST) == [(5, "restart:device_lost")]
    assert drive(60, fails=3, probe=S.HANG)[0][1] == "restart:hang"
    oom = drive(60, fails=3, error="CUDA out of memory. Tried to allocate 20.00 MiB", probe=S.OOM)
    assert oom[0][1] == "free_memory" and oom[-1] == (20, "restart:out_of_memory"), oom
    # A single bad frame, slow frames, no face, one-time preparation: leave it alone.
    assert drive(300, fails=1, ok_every=3, probe=S.LOST) == []
    assert drive(300, ok_every=10) == []
    assert drive(300, fed=False) == []
    assert drive(60, preparing=True) == []
    assert drive(60)[0][1] == "restart:no_inference"
    # Failing although the card is fine (a bug in the model): not at once, the budget limits it.
    assert drive(60, fails=3, error="shape mismatch", probe=S.OK)[0] == (30, "restart:no_inference")


def test_face_returns_after_a_pause():
    health = S.InferHealth()
    health.step(100., last_ok=99., fed=True, preparing=False, probe=lambda: S.OK)
    for t in range(101, 400):
        assert health.step(float(t), last_ok=99., fed=False, preparing=False, probe=lambda: S.OK) is None
    # Last result is minutes old, but the face is back only now.
    assert health.step(400., last_ok=99., fed=True, preparing=False, probe=lambda: S.OK) is None


def test_budget():
    with tempfile.TemporaryDirectory() as folder:
        budget = S.Budget(os.path.join(folder, "b.json"))
        assert [budget.take(1000. + i) for i in range(5)] == [True, True, True, False, False]
        assert budget.take(1700.)
        assert not S.Budget(os.path.join(folder, "missing", "b.json")).take(1.)


def test_helper_waits_and_ends():
    quick = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1)"])
    assert S.wait_for_exit(quick.pid, 10.) == "closed"
    hung = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    began = time.monotonic()
    assert S.wait_for_exit(hung.pid, 1.) == "terminated" and time.monotonic() - began < 8.
    reads = iter([None, 100, 5000, 5000, 5000])
    assert S.wait_for_card(2000, 30., read=lambda: next(reads), sleep=lambda s: None) == 5000


def test_probe_timeout():
    assert S.run_probe(lambda: time.sleep(5), timeout=.2) == S.HANG
    assert S.run_probe(lambda: None) == S.OK


GPU_CHILD = r'''
import sys, time
import torch, soft_restart as S
def job():
    if torch.ones(16, device="cuda:0").sum().item() != 16.: raise RuntimeError("CUDA error: wrong")
a = torch.ones((256, 256), device="cuda:0"); (a @ a).sum().item()
print("before", S.run_probe(job))
torch.cuda.set_per_process_memory_fraction(1e-4)
try: torch.zeros(2 ** 28, device="cuda:0"); print("oom none")
except Exception as exc: print("oom", S.classify(exc))
torch.cuda.set_per_process_memory_fraction(1.0)
# An index far out of range makes the card refuse all further work of this process only:
# the same state as after a driver reset, without touching any other program.
try: a[torch.tensor([10 ** 9], device="cuda:0")].sum().item()
except Exception: pass
health = S.InferHealth(); began = time.monotonic(); action = None; error = ""
while action is None and time.monotonic() - began < 40:
    try: (a @ a).sum().item(); last_ok = time.monotonic()
    except Exception as exc: last_ok = 0.; health.failed(exc, time.monotonic()); error = str(exc).splitlines()[0]
    action = health.step(time.monotonic(), last_ok=last_ok, fed=True, preparing=False, probe=lambda: S.run_probe(job)); time.sleep(.25)
print("after", S.run_probe(job), "|", action, "| %.0f s |" % (time.monotonic() - began), error)
try: torch.zeros(8).to("cuda:0").sum().item(); print("same process reload works")
except Exception as exc: print("same process reload fails")
sys.stdout.flush(); import os; os._exit(0)
'''


def test_dead_context():
    run = lambda code: subprocess.run([sys.executable, "-c", code], cwd=_ROOT, capture_output=True,
                                      text=True, timeout=100)
    first = run(GPU_CHILD)
    print(first.stdout, first.stderr[-600:])
    assert "before ok" in first.stdout and "oom out_of_memory" in first.stdout
    assert "restart:" in first.stdout and "same process reload fails" in first.stdout
    fresh = run("import torch; print(torch.ones(4, device='cuda:0').sum().item())")
    assert fresh.stdout.strip() == "4.0", fresh.stderr


def test_main_frame():
    """The real MainFrame methods on a stand-in: healthy, failing, budget used up, switched off."""
    import threading
    import types
    import torch
    import character_model_mediapipe_puppeteer_load_preview as app
    calls = []
    keep = (app.wx.CallAfter, S.spawn_helper, S.state_path, S.log, app.os._exit, app.time.sleep)
    with tempfile.TemporaryDirectory() as folder:
        app.wx.CallAfter = lambda f, *a: calls.append(getattr(f, "__name__", str(f)))
        S.spawn_helper = lambda reason: calls.append("helper:" + reason) or True
        S.state_path = lambda: os.path.join(folder, "b.json")
        S.log = lambda *a, **k: None
        app.os._exit = lambda code: None
        app.time.sleep = lambda s: None
        try:
            def frame(probe):
                f = types.SimpleNamespace(
                    device=torch.device("cuda:0"), _soft_restart_state="", _infer_health=S.InferHealth(),
                    _soft_restart_lock=threading.Lock(), _infer_free_memory=False,
                    _latest_infer_input_snapshot=((0.,), (1, 1.)), is_model_loaded=lambda: True,
                    is_mocap_sample_fresh=lambda meta: True, _probe_gpu=lambda: probe,
                    _tha4_infer_runtime=types.SimpleNamespace(preparing=False),
                    _osf_runtime=types.SimpleNamespace(stop=lambda: None), Close=lambda force: None)
                for name in ("request_soft_restart", "_report_soft_restart_refused", "_check_infer_health"):
                    setattr(f, name, types.MethodType(getattr(app.MainFrame, name), f))
                return f

            def run(probe, seconds=12, broken=True):
                calls.clear()
                f = frame(probe)
                for second in range(seconds):
                    if broken:
                        for _ in range(3):
                            f._infer_health.failed(RuntimeError("CUDA error: unknown error"), 100. + second)
                    f._check_infer_health(100.5 + second, 0. if broken else 100.4 + second, .02)
                return f._soft_restart_state, list(calls)
            assert run(S.OK, 60, broken=False) == ("", [])
            for _ in range(3):
                state, seen = run(S.LOST)
                assert state == "restarting" and seen[0] == "helper:device_lost" and len(seen) == 2, seen
            assert run(S.LOST) == ("refused", ["_report_soft_restart_refused"])
            os.environ["EVS_SOFT_RESTART"] = "0"
            assert run(S.LOST) == ("off", [])
        finally:
            os.environ.pop("EVS_SOFT_RESTART", None)
            (app.wx.CallAfter, S.spawn_helper, S.state_path, S.log, app.os._exit, app.time.sleep) = keep


def test_handover():
    """The real helper process: the old one hangs, is ended, and a new one starts with the marker."""
    with tempfile.TemporaryDirectory() as folder:
        out = os.path.join(folder, "new.txt")
        new = os.path.join(folder, "new.py")
        with open(new, "w", encoding="utf-8") as handle:
            handle.write("import os,sys,time\nopen(%r,'w').write(os.environ[%r])\ntime.sleep(4)\n" % (out, S.BOOT_ENV))
        old = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(90)"])
        code = ("import sys, soft_restart as S, start_with_splash as W\n"
                "W._preview_script = lambda: %r\nS.log = lambda *a, **k: None\n"
                "wait = S.wait_for_exit; S.wait_for_exit = lambda pid, patience: wait(pid, 1.)\n"
                "S.wait_for_card = lambda *a: 5000\n"
                "sys.argv = ['x', '--pid', '%d', '--reason', 'device_lost']\nS.main()" % (new, old.pid))
        helper = subprocess.Popen([sys.executable, "-c", code], cwd=_ROOT)
        deadline = time.monotonic() + 25.
        while not os.path.isfile(out) and time.monotonic() < deadline:
            time.sleep(.2)
        time.sleep(.3)
        assert open(out).read() == "device_lost"
        assert old.poll() is not None
        helper.wait(40)


def main():
    if "--app" in sys.argv:
        test_main_frame()
        print("smoke_soft_restart_app_ok")
        return
    if "--handover" in sys.argv:
        test_handover()
        print("smoke_soft_restart_handover_ok")
        return
    test_decisions()
    test_face_returns_after_a_pause()
    test_budget()
    test_helper_waits_and_ends()
    test_probe_timeout()
    if "--gpu" in sys.argv:
        test_dead_context()
    print("smoke_soft_restart_ok")


if __name__ == "__main__":
    main()
