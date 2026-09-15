"""Bounded, read-only evidence for a mailbox run; never a pipeline launcher."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time


IS_WINDOWS = os.name == "nt"
MAX_RESULT_CHARS = 50_000
MAX_COMMAND_CHARS = 24_000
GIT_TIMEOUT_SECONDS = 10
WINDOWS_SAMPLE_TIMEOUT_SECONDS = 30
MAX_TAIL_BYTES = 4096
MAX_TAIL_LINES = 60
MAX_PROCESSES = 32
MAX_REQUEST_BYTES = 16_384
MAX_DIRECTORY_ENTRIES = 256
RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")
RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL", *[f"{prefix}{n}" for prefix in ("COM", "LPT") for n in range(1, 10)]}

# Repository input is an environment value, never part of PowerShell source.
# Raw command lines are used only for attribution and are never returned.
# Keep this script within ConstrainedLanguage's permitted types and cmdlets:
# https://learn.microsoft.com/powershell/module/microsoft.powershell.core/about/about_language_modes
WINDOWS_SCRIPT = r'''
$ErrorActionPreference = 'Stop'
# Python has already resolved the repository and owns the temporary output.
$repo = ([string]$env:GLD_DIAGNOSTIC_REPO).TrimEnd('\','/').Replace('/','\')
$roles = @{
 'Codes\remote\watch_and_run.py' = 'watcher'
 'Codes\readiness\run_harmonization_prep.py' = 'harmonization-prep'
 'Codes\readiness\run_readiness.py' = 'harmonization-readiness'
 'Codes\relationships\dataset_relationships.py' = 'dataset-relationships'
}
Write-Output 'Reading process inventory'
$all = @(Get-CimInstance Win32_Process -Property ProcessId,ParentProcessId,Name,CommandLine,CreationDate,KernelModeTime,UserModeTime,WorkingSetSize)
Write-Output 'Matching processes'
$selected = @{}
foreach ($p in $all) {
 $line = [string]$p.CommandLine
 $line = $line.Replace('/','\')
 foreach ($relative in $roles.Keys) {
  $scriptPath = $repo + '\' + $relative
  $at = $line.ToLowerInvariant().IndexOf($scriptPath.ToLowerInvariant())
  if ($at -lt 0) { continue }
  $after = $at + $scriptPath.Length
  $leftOK = $at -eq 0 -or [char]::IsWhiteSpace($line[$at-1]) -or $line[$at-1] -eq [char]34 -or $line[$at-1] -eq [char]39
  $rightOK = $after -eq $line.Length -or [char]::IsWhiteSpace($line[$after]) -or $line[$after] -eq [char]34 -or $line[$after] -eq [char]39
  if ($leftOK -and $rightOK) { $selected[[string]$p.ProcessId] = $roles[$relative] }
 }
}
# A scheduled watcher may use a relative script path. Include a watcher
# ancestor only when an absolute-path pipeline already identifies this repo.
foreach ($seed in @($all | Where-Object { $selected.ContainsKey([string]$_.ProcessId) })) {
 $parentId = $seed.ParentProcessId
 for ($depth = 0; $depth -lt 6; $depth++) {
  $parent = $all | Where-Object { $_.ProcessId -eq $parentId } | Select-Object -First 1
  if ($null -eq $parent) { break }
  if ([string]$parent.CommandLine -match '(?i)(^|[ /\\])watch_and_run\.py([\s"\x27]|$)') {
   $selected[[string]$parent.ProcessId] = 'watcher ancestor'
  }
  $parentId = $parent.ParentProcessId
 }
}
for ($depth = 0; $depth -lt 8; $depth++) {
 $added = $false
 foreach ($p in $all) {
  if (-not $selected.ContainsKey([string]$p.ProcessId) -and $selected.ContainsKey([string]$p.ParentProcessId)) {
   $selected[[string]$p.ProcessId] = 'pipeline descendant'
   $added = $true
  }
 }
 if (-not $added) { break }
}
$matching = @($all | Where-Object { $selected.ContainsKey([string]$_.ProcessId) } | Sort-Object ProcessId)
$rows = @($matching | Select-Object -First 32 | ForEach-Object {
 $created = if ($null -ne $_.CreationDate) { ([datetime]$_.CreationDate).ToUniversalTime().ToString('o') } else { $null }
 @{
  pid = [int]$_.ProcessId; parent_pid = [int]$_.ParentProcessId
  name = [string]$_.Name; role = $selected[[string]$_.ProcessId]; created_at = $created
  cpu_seconds = ([double]$_.KernelModeTime + [double]$_.UserModeTime) / 10000000
  working_set_bytes = [long]$_.WorkingSetSize
 }
})
$task = $null; $taskError = $null
Write-Output 'Reading watcher task'
try {
 $scheduled = Get-ScheduledTask -TaskPath '\' -TaskName 'GLD watcher' -ErrorAction Stop
 $info = Get-ScheduledTaskInfo -InputObject $scheduled -ErrorAction Stop
 $task = @{ name = 'GLD watcher'; state = [string]$scheduled.State
  last_run_time = ([datetime]$info.LastRunTime).ToUniversalTime().ToString('o')
  next_run_time = ([datetime]$info.NextRunTime).ToUniversalTime().ToString('o')
  last_task_result = $info.LastTaskResult }
} catch {
 $taskError = [string]$_.Exception.Message
 if ($taskError.Length -gt 400) { $taskError = $taskError.Substring(0, 400) }
}
Write-Output 'Writing snapshot'
@{ sampled_at = [datetime]::UtcNow.ToString('o'); processes = $rows
 process_count = $matching.Count; truncated = $matching.Count -gt 32
 scheduled_task = $task; task_error = $taskError } | ConvertTo-Json -Depth 5 -Compress |
 Out-File -LiteralPath $env:GLD_DIAGNOSTIC_OUTPUT -Encoding utf8 -Width 32768 -NoClobber
'''.strip()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _redact(text: str) -> str:
    text = re.sub(r"([A-Za-z][A-Za-z0-9+.-]{0,31}://)[^\s'\"@]+@", r"\1***@", text)
    text = re.sub(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})", "***", text)
    text = re.sub(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]+", r"\1***", text)
    return re.sub(r'''(?i)((?:api[_-]?key|access[_-]?token|password|secret)["']?\s*[:=]\s*["']?)[^\s,"']+''', r"\1***", text)


def _text(value, cap=MAX_COMMAND_CHARS) -> str:
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    return _redact(str(value or "")[:cap])[:cap]


def _command(command, *, repo: Path, extra_env=None, timeout_seconds=GIT_TIMEOUT_SECONDS) -> dict:
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0", **(extra_env or {})}
    try:
        # Redirect to an automatically removed scratch file outside the repo:
        # a large Git status cannot accumulate unbounded stdout in memory, and
        # inherited file handles cannot keep a communicate() pipe open.
        with tempfile.TemporaryFile(mode="w+b") as output:
            timed_out = False
            try:
                done = subprocess.run(command, cwd=repo, env=env, stdin=subprocess.DEVNULL,
                                      stdout=output, stderr=subprocess.STDOUT, timeout=timeout_seconds)
                code = done.returncode
            except subprocess.TimeoutExpired:
                code, timed_out = None, True
            output.seek(0)
            raw = output.read(MAX_COMMAND_CHARS + 1)
            output.seek(0, os.SEEK_END)
            output.seek(max(0, output.tell() - 1024))
            last_output = _text(output.read(1024), 1024)[-500:].strip()
        result = {"exit_code": code, "text": _text(raw[:MAX_COMMAND_CHARS]),
                  "truncated": len(raw) > MAX_COMMAND_CHARS, "timed_out": timed_out,
                  "last_output": last_output}
        if timed_out:
            result["error"] = f"Read-only diagnostic command exceeded {timeout_seconds} seconds."
            if last_output:
                result["error"] += " Last output: " + last_output
        return result
    except OSError as exc:
        return {"exit_code": None, "text": "", "error": _text(f"{type(exc).__name__}: {exc}", 500)}


def _safe_path(root: Path, relative: str) -> Path:
    parts = Path(relative).parts
    if Path(relative).is_absolute() or not parts or any(p in {".", ".."} for p in parts):
        raise ValueError("Expected a confined relative path")
    path = root
    for part in parts:
        path = path / part
        try:
            # Python versions before Path.is_junction still expose the
            # Windows reparse tag. Cloud-file placeholders are not junctions.
            tag = getattr(path.lstat(), "st_reparse_tag", 0)
        except FileNotFoundError:
            tag = 0
        if (path.is_symlink() or tag in {0xA0000003, 0xA000000C}
                or (hasattr(path, "is_junction") and path.is_junction())):
            raise ValueError("Symlink or junction diagnostic paths are not read")
    path.resolve().relative_to(root.resolve())
    return path


def _file(root: Path, relative: str, *, status=False, metadata_only=False) -> dict:
    record = {"path": relative, "available": False}
    try:
        path = _safe_path(root, relative)
        if not path.exists():
            record["reason"] = "not present"
            return record
        if not path.is_file():
            raise ValueError("Expected a regular file")
        stat = path.stat()
        record.update(available=True, bytes=stat.st_size,
                      modified_at=datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat())
        if metadata_only:
            return record
        if status:
            if stat.st_size > MAX_REQUEST_BYTES:
                raise ValueError("Status exceeds the diagnostic read limit")
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("Status is not an object")
            allowed = ("id", "state", "started_at", "finished_at", "updated_at", "exit_code", "error", "refused",
                       "timed_out", "current_stage", "elapsed_seconds", "pid", "watcher_pid", "console_bytes")
            record["status"] = {key: (_text(data[key], 500) if isinstance(data[key], str) else data[key])
                                for key in allowed if key in data and isinstance(data[key], (str, int, float, bool, type(None)))}
            record["text"] = json.dumps(record["status"], ensure_ascii=False)
        else:
            with path.open("rb") as handle:
                handle.seek(max(0, stat.st_size - MAX_TAIL_BYTES))
                raw = handle.read(MAX_TAIL_BYTES)
            lines = raw.decode("utf-8", errors="replace").splitlines()
            if stat.st_size > MAX_TAIL_BYTES and len(lines) > 1:
                lines = lines[1:]
            tail = "\n".join(lines[-MAX_TAIL_LINES:])
            record["text"] = _text(tail, 4000)
            record["truncated"] = stat.st_size > MAX_TAIL_BYTES or len(lines) > MAX_TAIL_LINES or len(tail) > 4000
    except (OSError, ValueError) as exc:
        record.update(available=False, error=_text(f"{type(exc).__name__}: {exc}", 500))
    return record


def _metadata_files(repo: Path, run_id: str) -> tuple[list, list]:
    """Stat a few known report names only, using the existing request's survey."""
    notes = []
    try:
        request_path = _safe_path(repo, f"runs/requests/{run_id}.json")
        if not request_path.is_file():
            return [], ["No existing request is available to identify survey metadata."]
        if request_path.stat().st_size > MAX_REQUEST_BYTES:
            raise ValueError("Request exceeds the diagnostic read limit")
        request = json.loads(request_path.read_text(encoding="utf-8"))
        if not isinstance(request, dict) or request.get("id") != run_id:
            raise ValueError("Request identity does not match the requested run")
        survey = Path(request.get("survey") or "")
        if not survey.is_absolute() or ".." in survey.parts or not survey.is_dir():
            raise ValueError("Request does not identify an existing absolute survey directory")
        survey = _safe_path(Path(survey.anchor), str(survey.relative_to(survey.anchor)))
        children = []
        with os.scandir(survey) as entries:
            for index, entry in enumerate(entries):
                if index >= MAX_DIRECTORY_ENTRIES:
                    raise ValueError("Survey top-level directory exceeds the diagnostic inventory limit")
                if entry.name.endswith("_A_GLD"):
                    candidate = _safe_path(survey, entry.name)
                    if candidate.is_dir():
                        children.append(candidate)
        base = sorted(children)[-1] if children else survey
        relative = "Work/harmonization-readiness/metadata/"
        files = [_file(base, relative + name, metadata_only=True) for name in (
            "interpretation_hypotheses.json", "dataset_relationships.json", "assembly_verification.json")]
        for record in files:
            record["scope"] = "survey metadata timestamps only"
            record["path"] = str(base / record["path"])
        notes.append("Metadata timestamps mark saved boundaries, not progress within a scan; old outputs may have been invalidated.")
        return files, notes
    except (OSError, ValueError, TypeError) as exc:
        return [], ["Survey metadata unavailable: " + _text(str(exc), 400)]


def _windows_sample(repo: Path) -> dict:
    command = ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", WINDOWS_SCRIPT]
    try:
        # Out-File writes UTF-8 without changing Console.OutputEncoding, a
        # .NET property that managed PowerShell sessions may forbid. The
        # collector supplies this fresh literal path; requests cannot choose it.
        with tempfile.TemporaryDirectory(prefix="gld-diagnostic-") as scratch:
            output = Path(scratch) / "snapshot.json"
            result = _command(command, repo=repo, timeout_seconds=WINDOWS_SAMPLE_TIMEOUT_SECONDS,
                              extra_env={"GLD_DIAGNOSTIC_REPO": str(repo),
                                         "GLD_DIAGNOSTIC_OUTPUT": str(output)})
            if result["exit_code"] != 0 or result.get("truncated"):
                return {"available": False, "sampled_at": _now(), "error": result.get("error") or _text(result["text"], 500)
                        or "PowerShell snapshot failed or exceeded its output limit", "timed_out": result.get("timed_out", False)}
            output = _safe_path(Path(scratch), "snapshot.json")
            if not output.is_file():
                raise ValueError("PowerShell did not write its diagnostic snapshot")
            with output.open("rb") as handle:
                raw = handle.read(MAX_COMMAND_CHARS + 1)
            if len(raw) > MAX_COMMAND_CHARS:
                raise ValueError("PowerShell snapshot exceeded its output limit")
            data = json.loads(raw.decode("utf-8-sig"))
        if not isinstance(data, dict) or not isinstance(data.get("processes"), list):
            raise ValueError("Snapshot did not contain a process list")
        rows = []
        for row in data["processes"][:MAX_PROCESSES]:
            if (not isinstance(row, dict) or not isinstance(row.get("pid"), int)
                    or isinstance(row["pid"], bool) or row["pid"] <= 0):
                raise ValueError("Invalid process identity")
            for key in ("cpu_seconds", "working_set_bytes", "parent_pid"):
                value = row.get(key)
                if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))
                                          or not math.isfinite(value) or value < 0):
                    raise ValueError("Invalid process measurement")
            rows.append({key: (_text(value, 160) if isinstance(value, str) else value)
                         for key, value in row.items() if key in {
                             "pid", "parent_pid", "name", "role", "created_at", "cpu_seconds", "working_set_bytes"}
                         and isinstance(value, (str, int, float, bool, type(None)))})
        task = data.get("scheduled_task")
        task = ({key: (_text(value, 160) if isinstance(value, str) else value) for key, value in task.items()
                 if key in {"name", "state", "last_run_time", "next_run_time", "last_task_result"}
                 and isinstance(value, (str, int, float, bool, type(None)))} if isinstance(task, dict) else None)
        return {"available": True, "sampled_at": _text(data.get("sampled_at"), 80), "processes": rows,
                "process_count": data.get("process_count", len(rows)) if isinstance(data.get("process_count", len(rows)), int) else len(rows),
                "truncated": bool(data.get("truncated")) or len(data["processes"]) > MAX_PROCESSES,
                "scheduled_task": task, "task_error": _text(data.get("task_error"), 400) or None}
    except (OSError, ValueError, TypeError) as exc:
        return {"available": False, "sampled_at": _now(), "error": "Unreadable PowerShell snapshot: " + _text(str(exc), 300)}


def _process_changes(samples: list[dict]) -> list[dict]:
    if len(samples) != 2 or not all(sample["available"] for sample in samples):
        return []
    maps = [{(p["pid"], p.get("created_at")): p for p in sample["processes"] if p.get("created_at")} for sample in samples]
    changes = []
    for key in sorted(maps[0].keys() | maps[1].keys()):
        before, after = maps[0].get(key), maps[1].get(key)
        change = {"pid": key[0], "created_at": key[1]}
        if before is None or after is None:
            change["change"] = "appeared_in_second_sample" if before is None else "not_seen_in_second_sample"
        else:
            change["change"] = "present_in_both_samples"
            cpu = [p.get("cpu_seconds") for p in (before, after)]
            if all(isinstance(n, (int, float)) and not isinstance(n, bool) for n in cpu) and cpu[1] >= cpu[0]:
                change["cpu_delta_seconds"] = round(cpu[1] - cpu[0], 3)
        changes.append(change)
    return changes


def collect_snapshot(repo: Path, run_id: str | None = None, sample_seconds: int = 20) -> dict:
    """Return bounded evidence and console; validation errors raise ValueError.

    A nonzero exit_code means some diagnostics failed, not that the pipeline
    failed. No pipeline process is stopped, task is changed, repository or
    survey file is created, or paid call is made. Process snapshots are
    available only on Windows. Diagnostic subprocesses have their own timeout.
    """
    if run_id is not None and (not isinstance(run_id, str) or not RUN_ID.fullmatch(run_id)
                              or run_id.endswith(".") or run_id.split(".")[0].upper() in RESERVED_NAMES):
        raise ValueError("run_id must be a safe mailbox identifier of at most 128 characters")
    if isinstance(sample_seconds, bool) or not isinstance(sample_seconds, int) or not 0 <= sample_seconds <= 30:
        raise ValueError("sample_seconds must be an integer from 0 to 30")
    repo = Path(repo).expanduser().resolve()
    if not repo.is_dir():
        raise ValueError("Repository directory does not exist")
    started = time.monotonic()
    result = {"collected_at": _now(), "repo": str(repo), "run_id": run_id, "exit_code": 0, "issues": [], "notes": []}
    result["git"] = _command(["git", "-c", "core.fsmonitor=false", "status", "--short", "--branch", "--untracked-files=normal"], repo=repo)
    result["git"]["truncated"] = result["git"].get("truncated", False) or len(result["git"]["text"]) > 4000
    result["git"]["text"] = result["git"]["text"][:4000]
    if result["git"]["exit_code"] != 0:
        result["issues"].append("Git status was unavailable or timed out.")
    result["files_sampled_at"] = _now()
    files = [_file(repo, "runs/watcher.log"), _file(repo, "runs/.last_tick.txt")]
    if run_id is not None:
        files += [_file(repo, f"runs/results/{run_id}/status.json", status=True),
                  _file(repo, f"runs/results/{run_id}/console.log")]
        metadata, notes = _metadata_files(repo, run_id)
        files += metadata
        result["notes"].extend(notes)
    result["files"] = files
    result["issues"].extend(f"{item['path']}: {item['error']}" for item in files if item.get("error"))
    if IS_WINDOWS:
        samples = [_windows_sample(repo)]
        time.sleep(sample_seconds)
        samples.append(_windows_sample(repo))
        availability = "available" if all(s["available"] for s in samples) else ("partial" if any(s["available"] for s in samples) else "unavailable")
        result["processes"] = {"availability": availability,
                               "requested_sample_seconds": sample_seconds, "samples": samples,
                               "changes": _process_changes(samples)}
        result["scheduled_task"] = samples[-1].get("scheduled_task") or samples[0].get("scheduled_task")
        result["scheduled_task_sampled_at"] = next((s.get("sampled_at") for s in reversed(samples) if s.get("scheduled_task")), None)
        for sample in samples:
            if not sample["available"]:
                result["issues"].append(sample["error"])
            elif sample.get("task_error"):
                result["issues"].append("GLD watcher task query: " + sample["task_error"])
        result["notes"].extend([
            "Process attribution requires repository-qualified pipeline script paths or their process tree; relative-path-only launches may be unavailable.",
            "CPU is cumulative per process. Deltas use PID plus creation time; a missing second observation may mean exit or changed visibility.",
            "No CPU change, quiet logs, or unchanged timestamps alone do not establish a hang."])
    else:
        result["processes"] = {"availability": "unavailable", "samples": [], "changes": [],
                               "reason": "Windows process and scheduled-task checks are unavailable on this platform."}
        result["scheduled_task"] = None
        result["notes"].append(result["processes"]["reason"])
    result["elapsed_seconds"] = round(time.monotonic() - started, 3)
    result["exit_code"] = 1 if result["issues"] else 0
    lines = [f"Read-only mailbox diagnostic at {result['collected_at']}",
             f"Run: {run_id or 'watcher overview'}",
             "CPU deltas describe observed activity; no increase alone does not establish a hang.",
             f"Git status:\n{result['git']['text']}"]
    changes = result["processes"]["changes"]
    for change in changes[:16]:
        identity = f"PID {change['pid']} (created {change['created_at']})"
        if change["change"] == "present_in_both_samples":
            delta = change.get("cpu_delta_seconds")
            lines.append(f"{identity}: CPU +{delta:g} seconds between samples." if delta is not None
                         else f"{identity}: seen in both samples; CPU delta unavailable.")
        elif change["change"] == "not_seen_in_second_sample":
            lines.append(f"{identity}: not seen in the second sample (exit or changed visibility).")
        else:
            lines.append(f"{identity}: appeared in the second sample.")
    if len(changes) > 16:
        lines.append("Additional process observations are in the structured changes field.")
    for sample in result["processes"]["samples"]:
        lines.append("Process sample: " + json.dumps(sample, ensure_ascii=False))
    for item in files:
        lines.append(f"{item['path']}: " + (item.get("text") or item.get("modified_at") or item.get("error") or item.get("reason", "unavailable")))
    lines.extend(result["notes"] + result["issues"])
    console = "\n\n".join(lines)
    result["console"] = _text(console, 12_000)
    if len(console) > 12_000:
        result["console_truncated"] = True
        result["console"] = result["console"][:11_900] + "\n[Console excerpt truncated; bounded structured fields are available.]"
    # The same evidence also appears in structured fields. Shrink only the
    # duplicate console if JSON escaping makes an unusually large response.
    while len(json.dumps(result, ensure_ascii=False)) > MAX_RESULT_CHARS and result["console"]:
        result["console"] = result["console"][:len(result["console"]) // 2]
        result["console_truncated"] = True
    if len(json.dumps(result, ensure_ascii=False)) > MAX_RESULT_CHARS:
        for sample in result["processes"]["samples"]:
            if sample.get("processes"):
                sample["processes"] = sample["processes"][:8]
                sample["truncated"] = True
        result["processes"]["changes"] = []
        result["notes"].append("Process detail was reduced to satisfy the response limit; no complete process inventory is claimed.")
    if len(json.dumps(result, ensure_ascii=False)) > MAX_RESULT_CHARS:
        # Extremely long paths or heavily escaped text must not turn a bounded
        # diagnostic request into an unbounded mailbox response.
        return {"collected_at": result["collected_at"], "run_id": run_id, "exit_code": 1,
                "response_truncated": True, "console": "Diagnostic detail exceeded the response limit. "
                "No complete snapshot is claimed; request a narrower run-specific snapshot.",
                "issues": ["Snapshot exceeded the bounded response size."]}
    return result
