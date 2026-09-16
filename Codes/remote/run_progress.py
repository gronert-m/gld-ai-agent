"""Durable progress records for a running mailbox request."""
from __future__ import annotations

import json
import os
import csv
import io
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path


ACTIVE_STATES = frozenset({"running", "collecting_reports"})
# Windows readers, antivirus, and sync tools can briefly deny replacement.
# Keep retries below one second so a progress update cannot hide a deadline.
STATUS_RETRY_DELAYS = (.05, .1, .2, .4)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_status(folder: Path, status: dict) -> None:
    """Atomically save status, retaining the complete scratch on a locked target.

    The watcher can retry that scratch on its next tick without rerunning the
    command or turning a known child exit into an unknown interruption.
    """
    path = folder / "status.json"
    scratch = folder / ".status.json.tmp"
    for attempt in range(len(STATUS_RETRY_DELAYS) + 1):
        try:
            folder.mkdir(parents=True, exist_ok=True)
            with scratch.open("w", encoding="utf-8", newline="\n") as handle:
                json.dump(status, handle, indent=2, default=str)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(scratch, path)
            return
        except OSError as exc:
            transient = isinstance(exc, PermissionError) or getattr(exc, "winerror", None) in {5, 32, 33}
            if not transient or attempt == len(STATUS_RETRY_DELAYS):
                raise
            time.sleep(STATUS_RETRY_DELAYS[attempt])


def update_status(status: dict, sample: dict, *, public_output: bool) -> None:
    status["updated_at"] = now_iso()
    for key in ("pid", "elapsed_seconds", "console_bytes", "last_output_at"):
        if key in sample:
            status[key] = sample[key]
    if public_output:
        if sample.get("stage"):
            status["current_stage"] = str(sample["stage"])[:240]
            status["stage_truncated"] = bool(sample.get("stage_truncated")
                                             or len(str(sample["stage"])) > 240)
        if sample.get("last_output"):
            status["last_output"] = str(sample["last_output"])[-500:]
            status["last_output_truncated"] = bool(sample.get("last_output_truncated")
                                                  or len(str(sample["last_output"])) > 500)
        if "output_scan_truncated" in sample:
            status["output_scan_truncated"] = sample["output_scan_truncated"]


def is_active(status: object) -> bool:
    return isinstance(status, dict) and status.get("state") in ACTIVE_STATES


def process_alive(pid: object) -> bool | None:
    """None means unavailable, so recovery must not assume the child stopped."""
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return None
    if os.name == "nt":
        # os.kill(pid, 0) is not a harmless existence check on Windows.
        try:
            result = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                capture_output=True, timeout=5)
            if result.returncode != 0:
                return None
            text = result.stdout.decode("utf-8", errors="replace")
            return any(len(row) > 1 and row[1] == str(pid)
                       for row in csv.reader(io.StringIO(text)))
        except (OSError, subprocess.TimeoutExpired):
            return None
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except (PermissionError, OSError):
        return None
