"""Capture a child continuously to disk without stdout/stderr pipe lifetimes.

The console file is authoritative. Results and timeout exceptions deliberately
do not carry a second, potentially large copy of it. Progress is a bounded
snapshot of the last observed output, not a claim that a stage has completed.
"""
from __future__ import annotations

import math
import os
import re
import signal
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Mapping, Sequence


MAX_TAIL_BYTES = 64 * 1024
MAX_LAST_OUTPUT_CHARS = 2048
MAX_STAGE_CHARS = 512
CLEANUP_TIMEOUT = 5.0
IS_WINDOWS = os.name == "nt"
STAGE = re.compile(r"^\s*===\s+(.+?)\s+===\s*$")


class _Progress:
    def __init__(self, path: Path, started: float):
        self.path = path
        self.started = started
        self.size = 0
        self.stage = None
        self.stage_truncated = False
        self.last_output = None
        self.last_output_truncated = False
        self.last_output_at = None

    def snapshot(self, process: subprocess.Popen) -> dict:
        running = process.poll() is None
        size = self.path.stat().st_size
        if size < self.size:
            raise OSError("Console log shrank while capture was running")
        changed = size > self.size
        scan_truncated = size - self.size > MAX_TAIL_BYTES
        if changed:
            start = max(0, size - MAX_TAIL_BYTES)
            with self.path.open("rb") as handle:
                handle.seek(start)
                data = handle.read(size - start)
            lines = data.decode("utf-8", errors="replace").splitlines()
            # A tail may begin in the middle of a line. Only whole observed
            # lines can establish a stage; the last fragment can still show
            # progress, with its truncation made explicit.
            for line in lines[1:] if start else lines:
                if match := STAGE.fullmatch(line):
                    title = match[1]
                    self.stage = title[:MAX_STAGE_CHARS]
                    self.stage_truncated = len(title) > MAX_STAGE_CHARS
            for index in range(len(lines) - 1, -1, -1):
                if lines[index].strip():
                    self.last_output = lines[index][:MAX_LAST_OUTPUT_CHARS]
                    self.last_output_truncated = (
                        len(lines[index]) > MAX_LAST_OUTPUT_CHARS or bool(start and not index))
                    break
            self.last_output_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            self.size = size
        return {"pid": process.pid, "running": running,
                "elapsed_seconds": round(time.monotonic() - self.started, 3),
                "console_bytes": size, "stage": self.stage,
                "stage_truncated": self.stage_truncated,
                "last_output": self.last_output,
                "last_output_truncated": self.last_output_truncated,
                "new_output": changed, "last_output_at": self.last_output_at,
                "output_scan_truncated": scan_truncated}


def _stop_process(process: subprocess.Popen) -> None:
    """Stop the launched process and its ordinary descendants, with bounded waits."""
    if IS_WINDOWS:
        if process.poll() is None:
            taskkill = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "taskkill.exe"
            try:
                subprocess.run([str(taskkill), "/PID", str(process.pid), "/T", "/F"],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, timeout=CLEANUP_TIMEOUT, check=False)
            except (OSError, subprocess.TimeoutExpired):
                # The direct child can still be stopped if taskkill is
                # unavailable. File redirection never waits for pipe EOF.
                pass
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if process.poll() is None:
        try:
            process.kill()
        except ProcessLookupError:
            pass
    try:
        process.wait(timeout=CLEANUP_TIMEOUT)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"Could not confirm child {process.pid} stopped within the cleanup limit") from exc


def _positive(value, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be a finite positive number")
    return float(value)


def run_capture(command: Sequence[str], console_path: Path, *, timeout: float,
                env: Mapping[str, str] | None, on_progress: Callable[[dict], None] | None,
                poll_interval: float = 1.0) -> subprocess.CompletedProcess:
    """Run with no stdin and a continuously written, merged binary console.

    The callback runs immediately, after each polling interval (including
    silent periods), and on observed child exit. It must return promptly.
    Its exceptions propagate after child cleanup, so a failed progress write
    cannot silently leave the watcher appearing healthy.

    A TimeoutExpired or interruption leaves all bytes already written by the
    child in console_path. Normal completion waits only for the launched
    process; descendants holding inherited file handles cannot cause a pipe
    EOF hang. Python children receive unbuffered UTF-8 output settings.
    """
    timeout = _positive(timeout, "timeout")
    poll_interval = _positive(poll_interval, "poll_interval")
    if poll_interval > 60:
        raise ValueError("poll_interval must not exceed 60 seconds")
    if isinstance(command, (str, bytes)):
        raise TypeError("command must be an argument sequence, not a shell string")
    args = list(command)
    if not args:
        raise ValueError("command must not be empty")
    if on_progress is not None and not callable(on_progress):
        raise TypeError("on_progress must be callable or None")
    path = Path(console_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    child_env = dict(os.environ if env is None else env)
    child_env.update(PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    started = time.monotonic()
    progress = _Progress(path, started)
    spawn = {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200)} if IS_WINDOWS else {"start_new_session": True}
    with path.open("wb", buffering=0) as console:
        process = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=console,
            stderr=subprocess.STDOUT, env=child_env, **spawn)
        stopped = False
        try:
            while True:
                event = progress.snapshot(process)
                if on_progress is not None:
                    on_progress(event)
                returncode = process.poll()
                if returncode is not None:
                    # The process may have exited during a callback. Read
                    # once more so its last writes are included in progress.
                    if event["running"]:
                        event = progress.snapshot(process)
                        if on_progress is not None:
                            on_progress(event)
                    return subprocess.CompletedProcess(args, returncode, stdout=None, stderr=None)
                remaining = timeout - (time.monotonic() - started)
                if remaining <= 0:
                    error = subprocess.TimeoutExpired(args, timeout)
                    _stop_process(process)
                    stopped = True
                    if on_progress is not None:
                        try:
                            on_progress(progress.snapshot(process))
                        except Exception as callback_error:
                            # A timeout remains a timeout, with a secondary
                            # progress failure retained as its explicit cause.
                            raise error from callback_error
                    raise error
                try:
                    process.wait(timeout=min(poll_interval, remaining))
                except subprocess.TimeoutExpired:
                    pass
        except BaseException as failure:
            try:
                if not stopped:
                    _stop_process(process)
            except Exception as cleanup_error:
                raise RuntimeError(f"Capture failed ({type(failure).__name__}: {failure}); "
                                   f"child cleanup also failed: {cleanup_error}") from failure
            raise
