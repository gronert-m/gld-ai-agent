"""Real child processes establish that console bytes survive before completion."""
from __future__ import annotations

import os
from pathlib import Path
import signal
import subprocess
import sys
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import console_capture as capture


def run_child(tmp_path, code, callback=None, *, timeout=3, interval=.02, env=None):
    return capture.run_capture([sys.executable, "-c", code], tmp_path / "console.log",
                               timeout=timeout, env=env, on_progress=callback,
                               poll_interval=interval)


def tracked_children(monkeypatch):
    children = []
    original = subprocess.Popen

    def launch(*args, **kwargs):
        child = original(*args, **kwargs)
        children.append(child)
        return child

    monkeypatch.setattr(capture.subprocess, "Popen", launch)
    return children


def test_console_is_written_before_exit_with_merged_utf8_output(tmp_path):
    marker = tmp_path / "continue"
    log = tmp_path / "console.log"
    events = []
    observed_before_exit = []
    supplied_env = dict(os.environ, PYTHONUNBUFFERED="0", PYTHONIOENCODING="ascii")
    code = f'''import pathlib, sys, time
print("=== profiles ===")
print("stdout café")
print("stderr 日本語", file=sys.stderr)
marker = pathlib.Path({str(marker)!r})
deadline = time.monotonic() + 2
while not marker.exists() and time.monotonic() < deadline:
    time.sleep(.01)
if not marker.exists():
    raise RuntimeError("console was not visible while running")
print("finished")
'''

    def progress(event):
        events.append(event)
        if event["running"] and "stderr 日本語" in log.read_text(encoding="utf-8"):
            observed_before_exit.append(log.read_bytes())
            marker.touch()

    result = run_child(tmp_path, code, progress, env=supplied_env)
    assert result.returncode == 0
    assert result.stdout is None and result.stderr is None
    assert observed_before_exit
    assert log.read_text(encoding="utf-8").splitlines() == [
        "=== profiles ===", "stdout café", "stderr 日本語", "finished"]
    assert events[-1]["running"] is False
    assert events[-1]["last_output"] == "finished"
    assert events[-1]["stage"] == "profiles"
    assert events[-1]["console_bytes"] == log.stat().st_size
    assert events[-1]["last_output_at"]
    assert supplied_env["PYTHONUNBUFFERED"] == "0"
    assert supplied_env["PYTHONIOENCODING"] == "ascii"


def test_progress_continues_when_child_is_silent(tmp_path):
    events = []
    result = run_child(tmp_path, "import time; time.sleep(.16)", events.append)
    assert result.returncode == 0
    assert len(events) >= 4
    assert (tmp_path / "console.log").read_bytes() == b""
    assert all(event["console_bytes"] == 0 and not event["new_output"] for event in events)
    assert all(event["last_output"] is None and event["stage"] is None for event in events)
    assert events[-1]["elapsed_seconds"] > events[0]["elapsed_seconds"]
    assert events[0]["running"] and not events[-1]["running"]


def test_only_observed_banners_update_stage(tmp_path):
    events = []
    run_child(tmp_path, '''import time
print("=== labels ===")
time.sleep(.1)
print("waiting for a response")
time.sleep(.1)
print("=== relationships ===")
time.sleep(.1)
print("still running")
''', events.append)
    assert any(event["stage"] == "labels" for event in events)
    assert any(event["last_output"] == "waiting for a response" and
               event["stage"] == "labels" for event in events)
    assert events[-1]["stage"] == "relationships"
    assert events[-1]["last_output"] == "still running"


def test_nonzero_exit_is_returned_with_final_output(tmp_path):
    events = []
    result = run_child(tmp_path, 'import sys; print("failed", file=sys.stderr); sys.exit(7)',
                       events.append)
    assert result.returncode == 7
    assert events[-1]["running"] is False
    assert events[-1]["last_output"] == "failed"
    assert (tmp_path / "console.log").read_text(encoding="utf-8").splitlines() == ["failed"]


def test_timeout_preserves_console_and_reaps_child(tmp_path, monkeypatch):
    children = tracked_children(monkeypatch)
    events = []
    started = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired) as exc:
        run_child(tmp_path, 'import time; print("partial output"); time.sleep(10)',
                  events.append, timeout=.25)
    assert time.monotonic() - started < 3
    assert exc.value.output is None
    assert (tmp_path / "console.log").read_text(encoding="utf-8").splitlines() == ["partial output"]
    assert children[0].poll() is not None
    assert events[-1]["running"] is False
    assert events[-1]["last_output"] == "partial output"


@pytest.mark.parametrize("error", [KeyboardInterrupt, OSError])
def test_interruption_or_progress_failure_preserves_output(tmp_path, monkeypatch, error):
    children = tracked_children(monkeypatch)

    def fail_after_output(event):
        if event["last_output"] == "ready":
            raise error("progress interrupted")

    with pytest.raises(error, match="progress interrupted"):
        run_child(tmp_path, 'import time; print("ready"); time.sleep(10)', fail_after_output)
    assert children[0].poll() is not None
    assert (tmp_path / "console.log").read_text(encoding="utf-8").splitlines() == ["ready"]


def test_timeout_retains_secondary_progress_failure(tmp_path):
    def fail_when_stopped(event):
        if not event["running"]:
            raise OSError("status could not be persisted")

    with pytest.raises(subprocess.TimeoutExpired) as exc:
        run_child(tmp_path, 'import time; print("ready"); time.sleep(10)',
                  fail_when_stopped, timeout=.25)
    assert isinstance(exc.value.__cause__, OSError)
    assert (tmp_path / "console.log").read_text(encoding="utf-8").splitlines() == ["ready"]


def test_inherited_descendant_file_handle_does_not_delay_parent_completion(tmp_path):
    code = '''import subprocess, sys
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(4)"])
print(child.pid)
'''
    started = time.monotonic()
    try:
        result = run_child(tmp_path, code, timeout=1)
        assert result.returncode == 0
        assert time.monotonic() - started < 1.5
    finally:
        log = tmp_path / "console.log"
        if log.exists() and log.read_text().strip().isdigit():
            try:
                os.kill(int(log.read_text().strip()), signal.SIGTERM)
            except ProcessLookupError:
                pass


@pytest.mark.skipif(os.name == "nt", reason="POSIX process-group cleanup; Windows fallback tested separately")
def test_timeout_stops_ordinary_descendants(tmp_path):
    marker = tmp_path / "descendant-survived"
    grandchild = f'import time, pathlib; time.sleep(.6); pathlib.Path({str(marker)!r}).touch()'
    code = f'''import subprocess, sys, time
subprocess.Popen([sys.executable, "-c", {grandchild!r}])
print("spawned")
time.sleep(10)
'''
    with pytest.raises(subprocess.TimeoutExpired):
        run_child(tmp_path, code, timeout=.25)
    time.sleep(.5)
    assert not marker.exists()
    assert (tmp_path / "console.log").read_bytes() == b"spawned\n"


def test_progress_tail_is_bounded_but_console_is_complete(tmp_path, monkeypatch):
    monkeypatch.setattr(capture, "MAX_TAIL_BYTES", 256)
    monkeypatch.setattr(capture, "MAX_LAST_OUTPUT_CHARS", 32)
    events = []
    run_child(tmp_path, 'print("a" * 5000); print("=== actual stage ==="); print("b" * 100)',
              events.append)
    assert (tmp_path / "console.log").stat().st_size > 5000
    assert any(event["output_scan_truncated"] for event in events)
    assert events[-1]["stage"] == "actual stage"
    assert events[-1]["last_output"] == "b" * 32
    assert events[-1]["last_output_truncated"]


@pytest.mark.parametrize("kwargs", [
    {"timeout": 0}, {"timeout": float("inf")}, {"timeout": True},
    {"poll_interval": -1}, {"poll_interval": 61}, {"on_progress": 1},
])
def test_invalid_options_fail_before_creating_console(tmp_path, kwargs):
    options = {"timeout": 1, "env": None, "on_progress": None, "poll_interval": .02}
    options.update(kwargs)
    with pytest.raises((TypeError, ValueError)):
        capture.run_capture([sys.executable, "-c", ""], tmp_path / "console.log", **options)
    assert not (tmp_path / "console.log").exists()


def test_shell_string_is_rejected(tmp_path):
    with pytest.raises(TypeError, match="argument sequence"):
        capture.run_capture("echo unsafe", tmp_path / "console.log", timeout=1,
                            env=None, on_progress=None)


def test_windows_taskkill_timeout_falls_back_to_bounded_direct_child_cleanup(monkeypatch):
    class Process:
        pid = 1234
        killed = False
        waited = None

        def poll(self):
            return -9 if self.killed else None

        def kill(self):
            self.killed = True

        def wait(self, timeout):
            self.waited = timeout
            return -9

    called = []

    def unavailable(command, **kwargs):
        called.append((command, kwargs))
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(capture, "IS_WINDOWS", True)
    monkeypatch.setattr(capture.subprocess, "run", unavailable)
    process = Process()
    capture._stop_process(process)
    assert process.killed and process.waited == capture.CLEANUP_TIMEOUT
    assert called[0][0][-4:] == ["/PID", "1234", "/T", "/F"]
    assert called[0][1]["timeout"] == capture.CLEANUP_TIMEOUT
    assert called[0][1]["stdout"] == subprocess.DEVNULL
