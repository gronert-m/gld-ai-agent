"""Time the calculation of the installed GLD release on this machine.

    python calc_check.py <survey folder> [--out <folder>]

The mailbox command calc-check runs this file (watch_and_run.py). The
watcher gives the survey folder and an --out folder inside the result.

The command finds the newest installed release under %LOCALAPPDATA%\\GLD
and the assembled.dta of the survey. Then it times one calculation (a
weighted sum on the columns s1aq4y, s2aq3 and pop_weight) and one frequency
table of s2aq3 in four ways:

A. calc.run_python of the release, as a chat calls it, on the survey file.
B. calc.run_python on a local copy in %TEMP%\\gld-calc-check.
C. the child of run_python (calc_child.py) with no stdin pipe, on the
   survey file and on the copy. A worker repeats the Popen call of
   run_python with two changes: stdin is DEVNULL, and the job file says
   "watch_parent": false. No installed file changes.
D. a plain pyreadstat.read_dta of the 3 columns, on the survey file and on
   the copy, the first import of numpy, pandas and pyreadstat, and the
   start of an empty Python.

Each measured step runs in its own worker process with the Python of the
release: python -B calc_check.py --worker <spec.json>. The worker writes
one "EVENT {json}" line at each step, and the parent stamps its own clock
on each line. So a worker that the parent stops keeps the steps it wrote.

The limits: a worker gets CALL_LIMIT_SECONDS (400 s). After that the
parent ends the worker and the calculation child, and goes on. After
TOTAL_LIMIT_SECONDS (30 minutes) the command starts no new step.

The output holds only timings, statuses, step names, file sizes, row and
column counts, Python and package versions, and the paths of the tool.
The parent keeps only the keys of an allowed list from each worker line,
so no printed value, error text or value label reaches the console or
calc_check.json. The command reads the survey file and writes only the
temporary folder, which it deletes at the end, also after an error. It
makes no model call and no network call, and it needs no keyboard.

A failed write of calc_check.json does not stop the measurement. The
payload counts the failed writes. If the last write fails after
WRITE_TRIES tries, the JSON goes to the console.

Exit 0: the measurements ran (a stopped call is a result). Exit 1: no
release, no assembled.dta, a temporary folder that could not be deleted,
or a fault of the command.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve()
CHECK_VERSION = 1
TEMP_NAME = "gld-calc-check"
COPY_NAME = "assembled.dta"
CALL_LIMIT_SECONDS = 400.0
TOTAL_LIMIT_SECONDS = 30 * 60.0
SEARCH_LIMIT_SECONDS = 60.0
EMPTY_RUNS = 3
COLUMNS = ["s1aq4y", "s2aq3", "pop_weight"]
# The two calculations, written the way a chat writes them. The output of
# the code stays inside the worker.
CODES = {
    "sum": ("sub = df[(df['s1aq4y'] >= 25) & (df['s2aq3'].isin([1, 2]))]\n"
            "print(round(float(sub['pop_weight'].sum()), 4))"),
    "freq": "df['s2aq3'].value_counts(dropna=False).sort_index()",
}
PHASES = ("started", "numpy", "pandas", "pyreadstat", "loaded", "armed",
          "finished")
STATUSES = ("ok", "error", "blocked", "timed_out", "cancelled", "load_error")
LIBRARIES = ("numpy", "pandas", "pyreadstat")
# The steps in their order: (name, way, file, calculation). Round 2 (the
# frequency table) has the reverse order of the ways, so the order of the
# calls cannot explain a difference between A and C.
STEPS = (
    ("starts", "starts", None, None),
    ("imports", "imports", None, None),
    ("A sum, survey", "A", "survey", "sum"),
    ("C sum, survey", "C", "survey", "sum"),
    ("D read, survey", "read", "survey", None),
    ("copy", "copy", None, None),
    ("B sum, copy", "B", "copy", "sum"),
    ("C sum, copy", "C", "copy", "sum"),
    ("D read, copy", "read", "copy", None),
    ("C freq, survey", "C", "survey", "freq"),
    ("A freq, survey", "A", "survey", "freq"),
    ("C freq, copy", "C", "copy", "freq"),
    ("B freq, copy", "B", "copy", "freq"),
)
CALL_WAYS = ("A", "B", "C")
MAX_EVENTS = 500
# The last write of calc_check.json tries this many times, with a pause of
# WRITE_PAUSE_SECONDS times the try number between two tries.
WRITE_TRIES = 3
WRITE_PAUSE_SECONDS = 0.5


def now() -> float:
    return time.monotonic()


def say(text: str = "") -> None:
    print(text, flush=True)


def windows() -> bool:
    """True on Windows. A function, so a test can give the Windows forms."""
    return os.name == "nt"


def temp_root() -> Path:
    """The temporary folder of the command: %TEMP%\\gld-calc-check."""
    return Path(tempfile.gettempdir()) / TEMP_NAME


# ---------------------------------------------------------------------------
# the allowed list of the worker lines
# ---------------------------------------------------------------------------

_TYPE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]{0,79}$")
_VERSION = re.compile(r"^[0-9A-Za-z.+_-]{1,40}$")
# A code place of a stack dump, as calc.stack_place gives it: a short file
# name, a line number and a function name.
_PLACE = re.compile(r"^[\w.<>/ -]{1,120}, line \d{1,6} in [\w.<>]{1,80}$")


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value != value or value in (float("inf"), float("-inf")):
        return None
    return value


def _integer(value):
    return value if isinstance(value, int) and not isinstance(value, bool) \
        else None


def _text(pattern):
    def check(value):
        return value if isinstance(value, str) and pattern.match(value) \
            else None
    return check


def _choice(names):
    def check(value):
        return value if value in names else None
    return check


def _path(value):
    return value if isinstance(value, str) and 0 < len(value) <= 400 \
        else None


def _flag(value):
    return value if isinstance(value, bool) else None


def _times(value):
    if not isinstance(value, list):
        return None
    kept = []
    for item in value[:10]:
        number = _number(item)
        if number is not None:
            kept.append(number)
        elif isinstance(item, str) and _TYPE.match(item.replace(" ", "_")):
            kept.append(item)
    return kept


def _names(value):
    if not isinstance(value, list):
        return None
    return [item for item in value if item in LIBRARIES]


_SIZE = {"seconds": _number, "rows": _integer, "columns": _integer}
EVENT_KEYS = {
    "worker": {"python": _text(_VERSION), "executable": _path},
    "import_calc": {"seconds": _number, "loaded": _names,
                    "time_limit": _number},
    "empty_child": {"which": _choice(("executable", "base_executable")),
                    "path": _path, "seconds": _times,
                    "env": _choice(("calc", "worker"))},
    "import": {"name": _choice(LIBRARIES), "seconds": _number,
               "version": _text(_VERSION), "already_loaded": _flag},
    "read_header": _SIZE,
    "read_columns": _SIZE,
    "copy": {"seconds": _number, "bytes": _integer},
    "popen": {},
    "child_pid": {"pid": _integer},
    "phase": {"phase": _choice(PHASES), "seconds": _number,
              "rows": _integer, "columns": _integer, "read": _number},
    "child_end": {},
    "result": {"status": _choice(STATUSES), "seconds": _number,
               "exit": _integer, "rows": _integer, "columns": _integer,
               "load_seconds": _number, "run_seconds": _number,
               "blocked": _integer, "stack_place": _text(_PLACE)},
    "error": {"type": _text(_TYPE)},
    "done": {},
}


def clean_event(raw) -> dict | None:
    """One worker line with only the keys of EVENT_KEYS, or None. A key
    outside the list, or a value of the wrong form, is dropped."""
    if not isinstance(raw, dict):
        return None
    name = raw.get("event")
    rules = EVENT_KEYS.get(name) if isinstance(name, str) else None
    if rules is None:
        return None
    kept: dict = {"event": name}
    t = _number(raw.get("t"))
    if t is not None:
        kept["t"] = t
    for key, rule in rules.items():
        if key in raw:
            value = rule(raw[key])
            if value is not None:
                kept[key] = value
    return kept


# ---------------------------------------------------------------------------
# the release and the dataset
# ---------------------------------------------------------------------------

def env_python(release: Path) -> Path:
    """The Python of a release environment, as gld.env_python."""
    return release / "env" / ("Scripts/python.exe" if windows()
                              else "bin/python")


def version_key(version) -> tuple:
    """The numbers of a version as numbers, so rc25 is above rc9."""
    if not isinstance(version, str):
        return ()
    return tuple(int(part) for part in re.findall(r"\d+", version))


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def file_hash(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    except OSError:
        return ""


def find_release(root: Path) -> dict:
    """The newest complete release under <root>/releases.

    A complete release holds code/Codes/tools/calc.py, calc_child.py and
    the env Python. The highest version of code/release.json wins, and a
    tie goes to the newer folder time. The answer also names the active
    release of current.json."""
    found: dict = {"root": str(root), "candidates": [], "chosen": None,
                   "active": None}
    current = _read_json(root / "current.json")
    if isinstance(current, dict) and isinstance(current.get("active"), str):
        found["active"] = current["active"]
    folder = root / "releases"
    try:
        entries = sorted(p for p in folder.iterdir() if p.is_dir())
    except OSError:
        return found
    complete = []
    for release in entries:
        tools = release / "code" / "Codes" / "tools"
        python = env_python(release)
        missing = [label for label, path in (
            ("calc.py", tools / "calc.py"),
            ("calc_child.py", tools / "calc_child.py"),
            ("env python", python)) if not path.is_file()]
        manifest = _read_json(release / "code" / "release.json")
        version = (manifest.get("version") if isinstance(manifest, dict)
                   else None)
        version = version if isinstance(version, str) else None
        try:
            mtime = release.stat().st_mtime
        except OSError:
            mtime = 0.0
        entry = {"name": release.name, "version": version,
                 "complete": not missing, "missing": missing}
        found["candidates"].append(entry)
        if not missing:
            complete.append((version_key(version), mtime, release, entry,
                             python))
    if complete:
        _key, _mtime, release, entry, python = max(
            complete, key=lambda item: (item[0], item[1]))
        tools = release / "code" / "Codes" / "tools"
        found["chosen"] = {
            "folder": str(release), "name": release.name,
            "version": entry["version"], "python": str(python),
            "tools": str(tools),
            "is_active": found["active"] == release.name,
            "calc_py_sha256_16": file_hash(tools / "calc.py"),
            "calc_child_py_sha256_16": file_hash(tools / "calc_child.py"),
        }
    return found


def work_folder(survey: Path) -> Path:
    """The Work folder of the survey, by the rule of stata_exec._work_path:
    Work in the last *_A_GLD folder by name, or <survey>/Work."""
    try:
        harmonized = sorted(p for p in survey.iterdir()
                            if p.is_dir() and p.name.endswith("_A_GLD"))
    except OSError:
        harmonized = []
    return (harmonized[-1] / "Work") if harmonized else (survey / "Work")


def find_dataset(survey: Path,
                 search_limit: float = SEARCH_LIMIT_SECONDS) -> dict:
    """Where assembled.dta is. First the place where release 25 writes it,
    <Work>/harmonization-prep/assembly/assembled.dta. Then a search of the
    survey folder for at most ``search_limit`` seconds; the newest wins."""
    usual = work_folder(survey) / "harmonization-prep" / "assembly" / \
        "assembled.dta"
    found: dict = {"path": None, "usual_place": False, "searched": False,
                   "search_complete": None, "search_seconds": None,
                   "matches": 0}
    if usual.is_file():
        found.update(path=usual, usual_place=True)
        return found
    began = now()
    matches = []
    complete = True
    for folder, _dirs, files in os.walk(survey):
        if now() - began > search_limit:
            complete = False
            break
        for name in files:
            if name.lower() == "assembled.dta":
                path = Path(folder) / name
                try:
                    matches.append((path.stat().st_mtime, str(path), path))
                except OSError:
                    continue
    found.update(searched=True, search_complete=complete,
                 search_seconds=round(now() - began, 2),
                 matches=len(matches))
    if matches:
        found["path"] = max(matches)[2]
    return found


def place_in(path: Path, survey: Path) -> str:
    try:
        return path.relative_to(survey).as_posix()
    except ValueError:
        return path.name


# ---------------------------------------------------------------------------
# the worker processes, as the parent sees them
# ---------------------------------------------------------------------------

def popen_options() -> dict:
    """Each worker and each calculation child runs in its own process group,
    as run_python starts its child."""
    if windows():
        return {"creationflags": getattr(subprocess,
                                         "CREATE_NEW_PROCESS_GROUP", 0x200)}
    return {"start_new_session": True}


def stop_tree(pid: int, run=subprocess.run) -> None:
    """End a process and the processes it started. On Windows this is
    taskkill /T /F, as calc._kill_tree does."""
    try:
        if windows():
            run(["taskkill", "/T", "/F", "/PID", str(pid)],
                capture_output=True, timeout=30)
        else:
            os.killpg(pid, signal.SIGKILL)
    except Exception:  # noqa: BLE001 - the process can be gone already
        pass


def worker_env() -> dict:
    env = dict(os.environ)
    env.update(PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8",
               PYTHONDONTWRITEBYTECODE="1")
    return env


_ERROR_LINE = re.compile(
    r"^([A-Za-z_][\w.]*(?:Error|Exception|Interrupt|Exit))\b")


def run_worker(python: str, spec: dict, temp: Path, limit: float,
               number: int, popen=subprocess.Popen) -> dict:
    """Run one worker and collect its lines, each with the parent clock
    ("at", seconds from the start of the worker). At ``limit`` seconds the
    parent ends the worker tree and each calculation child that has not
    ended."""
    spec_path = temp / f"spec_{number}.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    argv = [python, "-B", str(HERE), "--worker", str(spec_path)]
    events: list = []
    tail = bytearray()
    lock = threading.Lock()
    began = now()
    proc = popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                 stderr=subprocess.PIPE, cwd=str(temp), env=worker_env(),
                 **popen_options())

    def read_out() -> None:
        for raw in iter(proc.stdout.readline, b""):
            at = now() - began
            if not raw.startswith(b"EVENT "):
                continue
            try:
                event = clean_event(json.loads(raw[6:].decode("utf-8",
                                                              "replace")))
            except ValueError:
                continue
            if event is None:
                continue
            event["at"] = round(at, 3)
            with lock:
                if len(events) < MAX_EVENTS:
                    events.append(event)

    def read_err() -> None:
        for raw in iter(proc.stderr.readline, b""):
            tail.extend(raw)
            del tail[:-2000]

    readers = [threading.Thread(target=read_out, daemon=True),
               threading.Thread(target=read_err, daemon=True)]
    for reader in readers:
        reader.start()
    stopped = False
    try:
        proc.wait(timeout=limit)
    except subprocess.TimeoutExpired:
        stopped = True
    finally:
        if proc.poll() is None:
            stopped = True
            stop_tree(proc.pid)
            try:
                proc.kill()
            except Exception:  # noqa: BLE001
                pass
            try:
                proc.wait(timeout=30)
            except Exception:  # noqa: BLE001
                pass
        with lock:
            pids = [e["pid"] for e in events if e["event"] == "child_pid"
                    and "pid" in e]
            ended = sum(e["event"] == "child_end" for e in events)
        # A calculation child that did not end with its worker. run_python
        # starts it in its own session, so the stop of the worker group
        # does not reach it off Windows.
        for pid in pids[ended:]:
            stop_tree(pid)
    for reader in readers:
        reader.join(timeout=5)
    seconds = round(now() - began, 3)
    error_type = None
    for line in reversed(tail.decode("utf-8", "replace").splitlines()):
        match = _ERROR_LINE.match(line.strip())
        if match:
            error_type = match.group(1)[:80]
            break
    try:
        spec_path.unlink()
    except OSError:
        pass
    with lock:
        kept = list(events)
    return {"events": kept, "stopped": stopped, "seconds": seconds,
            "exit": proc.returncode, "stderr_bytes": len(tail),
            "stderr_type": error_type, "limit": limit}


def _first(events: list, name: str) -> dict | None:
    for event in events:
        if event["event"] == name:
            return event
    return None


def _last(events: list, name: str) -> dict | None:
    for event in reversed(events):
        if event["event"] == name:
            return event
    return None


def _base(step: tuple, run: dict) -> dict:
    name, way, file, calc = step
    events = run["events"]
    start = _first(events, "worker")
    error = _last(events, "error")
    record = {"step": name, "way": way, "file": file, "calc": calc,
              "worker_seconds": run["seconds"],
              "worker_start_seconds": start["at"] if start else None,
              "worker_exit": run["exit"]}
    if error or run["stderr_type"]:
        record["error_type"] = (error or {}).get("type") or \
            run["stderr_type"]
    if run["stopped"]:
        record["status"] = "stopped"
        record["note"] = f"stopped at {run['limit']:g} s"
    elif error or (run["exit"] not in (0, None)
                   and not _first(events, "done")):
        record["status"] = "failed"
        record["note"] = record.get("error_type") or \
            f"worker exit {run['exit']}"
    else:
        record["status"] = "ok"
    return record


def summarize_call(step: tuple, run: dict) -> dict:
    """The record of one A, B or C call from its worker lines."""
    record = _base(step, run)
    events = run["events"]
    imported = _first(events, "import_calc")
    record["import_calc_seconds"] = (imported or {}).get("seconds")
    record["calculation_limit_seconds"] = (imported or {}).get("time_limit")
    popen = _first(events, "popen")
    origin = popen["at"] if popen else None
    record["popen_at"] = origin
    phases = []
    for event in events:
        if event["event"] != "phase" or "phase" not in event:
            continue
        entry = {"phase": event["phase"],
                 "child_seconds": event.get("seconds"),
                 "seconds": (round(event["at"] - origin, 3)
                             if origin is not None else None)}
        for key in ("rows", "columns", "read"):
            if key in event:
                entry[key] = event[key]
        phases.append(entry)
    record["phases"] = phases
    record["first_phase_seconds"] = phases[0]["seconds"] if phases else None
    record["last_step"] = phases[-1]["phase"] if phases else None
    result = _last(events, "result")
    if result and not run["stopped"]:
        record["status"] = result.get("status", "error")
        for key in ("seconds", "exit", "rows", "columns", "load_seconds",
                    "run_seconds", "blocked", "stack_place"):
            if key in result:
                record[key] = result[key]
    elif result is None and record["status"] == "ok":
        record["status"] = "failed"
        record["note"] = "no result line"
    if record["status"] == "stopped":
        record["seconds"] = run["seconds"]
    return record


def summarize_other(step: tuple, run: dict) -> dict:
    """The record of a start, import, read or copy step."""
    record = _base(step, run)
    events = run["events"]
    way = step[1]
    if way == "starts":
        start = _first(events, "worker")
        record["python_version"] = (start or {}).get("python")
        imported = _first(events, "import_calc")
        record["import_calc_seconds"] = (imported or {}).get("seconds")
        record["import_calc_loaded"] = (imported or {}).get("loaded")
        record["empty_children"] = {
            e.get("which"): {"path": e.get("path"),
                             "seconds": e.get("seconds"),
                             "env": e.get("env")}
            for e in events if e["event"] == "empty_child"}
    elif way == "imports":
        record["imports"] = {
            e.get("name"): {"seconds": e.get("seconds"),
                            "version": e.get("version"),
                            "already_loaded": e.get("already_loaded")}
            for e in events if e["event"] == "import"}
    elif way == "read":
        imported = _first(events, "import")
        record["import_pyreadstat_seconds"] = (imported or {}).get("seconds")
        for name in ("read_header", "read_columns"):
            event = _first(events, name)
            record[name] = ({k: event[k] for k in ("seconds", "rows",
                                                   "columns") if k in event}
                            if event else None)
        if record["status"] == "ok" and not record["read_columns"]:
            record["status"] = "failed"
            record["note"] = "no read line"
    elif way == "copy":
        event = _first(events, "copy")
        record["seconds"] = (event or {}).get("seconds")
        record["bytes"] = (event or {}).get("bytes")
        if record["status"] == "ok" and not event:
            record["status"] = "failed"
            record["note"] = "no copy line"
    if record["status"] == "stopped":
        record["seconds"] = run["seconds"]
    return record


def skipped(step: tuple, why: str) -> dict:
    name, way, file, calc = step
    return {"step": name, "way": way, "file": file, "calc": calc,
            "status": "skipped", "note": why}


# ---------------------------------------------------------------------------
# the lines and the tables
# ---------------------------------------------------------------------------

def number(value, places: int = 2) -> str:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f"{value:.{places}f}"
    return "-" if value is None else str(value)


def _shape(record: dict) -> str:
    rows, columns = record.get("rows"), record.get("columns")
    if isinstance(rows, int) and isinstance(columns, int):
        return f"{rows:,} rows x {columns} columns"
    return ""


def _empty_text(record: dict) -> str:
    """The start times of the empty Python of a "starts" step."""
    kids = record.get("empty_children") or {}
    return "; ".join(
        f"empty {which} " + ", ".join(number(x, 3) for x in
                                      (info.get("seconds") or []))
        + " s" + (" (worker environment)" if info.get("env") == "worker"
                  else "")
        for which, info in kids.items())


def _empty_rows(record: dict) -> list:
    return [[f"empty python ({which})"
             + (", worker environment" if info.get("env") == "worker"
                else ""),
             ", ".join(number(x, 3) for x in (info.get("seconds") or []))]
            for which, info in (record.get("empty_children") or {}).items()]


def step_line(record: dict) -> str:
    """One line for a step that ended."""
    name, status, way = record["step"], record["status"], record["way"]
    if status == "skipped":
        return f"{name}: skipped, {record.get('note')}"
    if status in ("stopped", "failed") and way not in CALL_WAYS:
        empty = _empty_text(record) if way == "starts" else ""
        return f"{name}: {status}, {record.get('note')}" + (
            f"; {empty}" if empty else "")
    if way in CALL_WAYS:
        lead = (record.get("note") if status == "stopped"
                else f"{status} in {number(record.get('seconds'))} s")
        parts = [lead,
                 f"first step after "
                 f"{number(record.get('first_phase_seconds'))} s",
                 f"last step: {record.get('last_step') or 'none'}"]
        shape = _shape(record)
        if shape:
            parts.append(shape)
        if record.get("exit") is not None:
            parts.append(f"exit {record['exit']}")
        if record.get("note") and status != "stopped":
            parts.append(record["note"])
        if record.get("stack_place"):
            parts.append(f"waiting at {record['stack_place']}")
        return f"{name}: " + ", ".join(parts)
    if way == "starts":
        return (f"{name}: python {record.get('python_version') or '?'}, "
                f"import calc {number(record.get('import_calc_seconds'), 3)}"
                f" s; {_empty_text(record)}")
    if way == "imports":
        return f"{name}: " + ", ".join(
            f"{lib} {number(info.get('seconds'), 3)} s "
            f"({info.get('version') or '?'})"
            for lib, info in (record.get("imports") or {}).items())
    if way == "read":
        header = record.get("read_header") or {}
        columns = record.get("read_columns") or {}
        return (f"{name}: header {number(header.get('seconds'), 3)} s, "
                f"3 columns {number(columns.get('seconds'), 3)} s, "
                f"{_shape(columns)}")
    if way == "copy":
        size = record.get("bytes")
        return (f"{name}: {number(record.get('seconds'))} s, "
                + (f"{size:,} bytes" if isinstance(size, int) else "no size"))
    return f"{name}: {status}"


CALL_HEAD = ["step", "status", "total", "first", "numpy", "pandas",
             "pyreadstat", "loaded", "read", "armed", "finished", "exit",
             "note"]


def _phase_at(record: dict, name: str):
    for entry in record.get("phases") or []:
        if entry.get("phase") == name:
            return entry.get("seconds")
    return None


def _read_of(record: dict):
    for entry in record.get("phases") or []:
        if entry.get("phase") == "loaded":
            return entry.get("read")
    return None


def call_row(record: dict) -> list:
    return [record["step"], record["status"], number(record.get("seconds")),
            number(record.get("first_phase_seconds")),
            *[number(_phase_at(record, p)) for p in ("numpy", "pandas",
                                                     "pyreadstat", "loaded")],
            number(_read_of(record)), number(_phase_at(record, "armed")),
            number(_phase_at(record, "finished")),
            "-" if record.get("exit") is None else str(record["exit"]),
            record.get("note") or ""]


def other_rows(records: list) -> list:
    rows = []
    for record in records:
        way, name = record["way"], record["step"]
        if way in CALL_WAYS:
            continue
        if record["status"] != "ok":
            rows.append([name, f"{record['status']}: "
                               f"{record.get('note') or ''}".strip()])
            if way == "starts":
                rows.extend(_empty_rows(record))
            continue
        if way == "starts":
            rows.append(["import calc (worker)",
                         number(record.get("import_calc_seconds"), 3)])
            rows.extend(_empty_rows(record))
        elif way == "imports":
            for lib, info in (record.get("imports") or {}).items():
                rows.append([f"first import {lib}",
                             number(info.get("seconds"), 3)])
        elif way == "read":
            rows.append([f"{name}: import pyreadstat (with numpy, pandas)",
                         number(record.get("import_pyreadstat_seconds"), 3)])
            rows.append([f"{name}: header only", number(
                (record.get("read_header") or {}).get("seconds"), 3)])
            rows.append([f"{name}: 3 columns", number(
                (record.get("read_columns") or {}).get("seconds"), 3)])
        elif way == "copy":
            size = record.get("bytes")
            rows.append([f"copy ({size:,} bytes)" if isinstance(size, int)
                         else "copy", number(record.get("seconds"), 3)])
    starts = [r["worker_start_seconds"] for r in records
              if isinstance(r.get("worker_start_seconds"), (int, float))]
    if starts:
        rows.append(["start of a worker to its first line (min, max)",
                     f"{min(starts):.3f}, {max(starts):.3f}"])
    return rows


def ascii_table(head: list, rows: list) -> str:
    widths = [max(len(str(x)) for x in [h, *[r[i] for r in rows]])
              for i, h in enumerate(head)]
    line = "+" + "+".join("-" * (w + 2) for w in widths) + "+"

    def show(cells):
        return "| " + " | ".join(str(c).ljust(w)
                                 for c, w in zip(cells, widths)) + " |"
    return "\n".join([line, show(head), line, *[show(r) for r in rows], line])


def write_json(out: Path | None, payload: dict) -> None:
    """Write calc_check.json into ``out`` with an atomic replace. An error
    of the file system goes to the caller."""
    if out is None:
        return
    out.mkdir(parents=True, exist_ok=True)
    scratch = out / "calc_check.json.tmp"
    scratch.write_text(json.dumps(payload, indent=1), encoding="utf-8")
    os.replace(scratch, out / "calc_check.json")


def _write_failed(out: Path, payload: dict, exc: OSError) -> int:
    """Count one failed write in the payload and delete the scratch file
    of the write if it is there. Gives the new count."""
    count = payload.get("json_write_failures", 0) + 1
    payload["json_write_failures"] = count
    payload["json_write_error"] = type(exc).__name__
    try:
        (out / "calc_check.json.tmp").unlink()
    except OSError:
        pass
    return count


def save_json(out: Path | None, payload: dict) -> bool:
    """Write calc_check.json after a step. A failed write does not stop the
    measurement. Windows can deny the replacement of a file that another
    process holds for a moment (CHANGELOG.md, 2026-09-16). The next step
    writes the whole JSON again. True when the write worked."""
    if out is None:
        return True
    try:
        write_json(out, payload)
        return True
    except OSError as exc:
        if _write_failed(out, payload, exc) == 1:
            say(f"calc_check.json could not be written ({type(exc).__name__})"
                f". The measurement goes on. The next step tries again.")
        return False


def save_json_last(out: Path, payload: dict) -> bool:
    """The last write of calc_check.json, with WRITE_TRIES tries. True when
    the write worked. It does not raise an error of the file system."""
    for attempt in range(WRITE_TRIES):
        if attempt:
            time.sleep(WRITE_PAUSE_SECONDS * attempt)
        try:
            write_json(out, payload)
            return True
        except OSError as exc:
            _write_failed(out, payload, exc)
    say(f"calc_check.json could not be written into {out} "
        f"({payload.get('json_write_error')}, {WRITE_TRIES} tries). The "
        f"console below shows the JSON.")
    return False


def delete_folder(folder: Path) -> bool:
    """Delete the temporary folder. True when it is gone. A file that a
    process still holds can need a second try on Windows."""
    for attempt in range(5):
        if not folder.exists():
            return True
        shutil.rmtree(folder, ignore_errors=True)
        if not folder.exists():
            return True
        time.sleep(0.5 * (attempt + 1))
    return not folder.exists()


# ---------------------------------------------------------------------------
# the command
# ---------------------------------------------------------------------------

def _spec(step: tuple, release: dict, dataset: Path, copy: Path,
          survey: Path, temp: Path) -> dict:
    _name, way, file, calc = step
    spec: dict = {"kind": way, "tools": release["tools"],
                  "dataset": str(copy if file == "copy" else dataset),
                  "columns": COLUMNS, "root": str(survey),
                  "scratch": str(temp / "scratch")}
    if calc:
        spec["code"] = CODES[calc]
    if way == "copy":
        spec.update(dataset=str(dataset), target=str(copy))
    return spec


def run_steps(release: dict, survey: Path, dataset: Path, temp: Path,
              payload: dict, out: Path | None, began: float,
              call_limit: float, total_limit: float,
              steps: tuple = STEPS) -> None:
    copy = temp / COPY_NAME
    copy_ok = True
    for number_, step in enumerate(steps, start=1):
        name, way, file, _calc = step
        if now() - began >= total_limit:
            record = skipped(step, f"the total limit of {total_limit:g} s")
            payload["total_limit_hit"] = True
        elif file == "copy" and not copy_ok:
            record = skipped(step, "no copy")
        else:
            say(f"start: {name}")
            run = run_worker(release["python"],
                             _spec(step, release, dataset, copy, survey,
                                   temp), temp, call_limit, number_)
            record = (summarize_call(step, run) if way in CALL_WAYS
                      else summarize_other(step, run))
            if way == "copy" and record["status"] != "ok":
                copy_ok = False
        if way == "copy" and record["status"] == "skipped":
            copy_ok = False
        payload["steps"].append(record)
        payload["seconds"] = round(now() - began, 3)
        say(step_line(record))
        save_json(out, payload)


def parse(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("survey", nargs="?", help="the survey folder")
    parser.add_argument("--out", help="the folder for calc_check.json")
    parser.add_argument("--worker", help=argparse.SUPPRESS)
    return parser.parse_args(argv)


def main(argv=None, *, call_limit: float = CALL_LIMIT_SECONDS,
         total_limit: float = TOTAL_LIMIT_SECONDS,
         steps: tuple = STEPS) -> int:
    args = parse(argv)
    if args.worker:
        return worker_main(args.worker)
    if not args.survey:
        say("calc-check: give the survey folder.")
        return 1
    began = now()
    survey = Path(args.survey)
    out = Path(args.out) if args.out else None
    temp = temp_root()
    payload: dict = {
        "command": "calc-check", "version": CHECK_VERSION,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "machine": {"platform": platform.platform(),
                    "watcher_python": platform.python_version()},
        "limits": {"call_seconds": call_limit, "total_seconds": total_limit},
        "temp_folder": str(temp), "release": None, "dataset": None,
        "steps": [], "total_limit_hit": False, "seconds": None,
        "temp_deleted": None, "exit": None,
    }
    say(f"calc-check {CHECK_VERSION}: timings only. No data value, no "
        "result and no value label is shown.")
    code = 1
    try:
        if not delete_folder(temp):
            say(f"calc-check stopped: a leftover temporary folder could not "
                f"be deleted: {temp}")
        else:
            temp.mkdir(parents=True)
            code = _measure(survey, out, temp, payload, began, call_limit,
                            total_limit, steps)
    except Exception as exc:  # noqa: BLE001 - a fault of the command
        payload["fault"] = type(exc).__name__
        say(f"calc-check stopped: a fault of the command "
            f"({type(exc).__name__}).")
        code = 1
    finally:
        deleted = delete_folder(temp)
        payload["temp_deleted"] = deleted
        if not deleted:
            say(f"The temporary folder could not be deleted: {temp}")
            code = 1
        else:
            say(f"The temporary folder is deleted: {temp}")
        payload["seconds"] = round(now() - began, 3)
        payload["exit"] = code
        # A failed last write does not change the exit code. The JSON then
        # goes to the console, as it does with no --out.
        saved = save_json_last(out, payload) if out is not None else False
    if out is not None and saved:
        say(f"The JSON is in {out / 'calc_check.json'}")
    elif out is not None or payload["steps"]:
        say("")
        say("calc_check.json:")
        say(json.dumps(payload, indent=1))
    return code


def _measure(survey: Path, out: Path | None, temp: Path, payload: dict,
             began: float, call_limit: float, total_limit: float,
             steps: tuple) -> int:
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        say("calc-check stopped: LOCALAPPDATA is not set, so there is no "
            "installed release to find.")
        return 1
    found = find_release(Path(local) / "GLD")
    release = found["chosen"]
    payload["release"] = found
    for entry in found["candidates"]:
        state = ("complete" if entry["complete"]
                 else "missing " + ", ".join(entry["missing"]))
        say(f"release folder {entry['name']} "
            f"(version {entry['version'] or '?'}): {state}")
    if release is None:
        say(f"calc-check stopped: no installed release with calc.py, "
            f"calc_child.py and its env python under {found['root']}.")
        return 1
    say(f"release: {release['folder']}")
    say(f"version: {release['version'] or '?'}; active in current.json: "
        f"{found['active'] or 'none'}"
        + ("" if release["is_active"] else " (not the chosen folder)"))
    say(f"python: {release['python']}")
    say(f"calc.py {release['calc_py_sha256_16']}, calc_child.py "
        f"{release['calc_child_py_sha256_16']} (SHA-256, first 16 hex)")
    if not survey.is_dir():
        say(f"calc-check stopped: no survey folder at {survey}.")
        return 1
    where = find_dataset(survey)
    path = where["path"]
    payload["dataset"] = {k: v for k, v in where.items() if k != "path"}
    if path is None:
        searched = ("the search found none" if where["search_complete"]
                    else f"the search stopped at "
                         f"{SEARCH_LIMIT_SECONDS:g} s and found none")
        say(f"calc-check stopped: no assembled.dta in the survey folder; "
            f"{searched}.")
        return 1
    size = path.stat().st_size
    payload["dataset"].update(place=place_in(path, survey), bytes=size)
    say(f"dataset: {place_in(path, survey)}, {size:,} bytes"
        + ("" if where["usual_place"]
           else f" (not in the usual place; {where['matches']} found, the "
                "newest is used)"))
    say(f"survey = the file in the survey folder; copy = the local copy in "
        f"{temp}. Limit of a call: {call_limit:g} s. Total limit: "
        f"{total_limit:g} s.")
    say("Way C starts calc_child.py as run_python does, with stdin DEVNULL "
        "and \"watch_parent\": false in the job file. No installed file "
        "changes.")
    say(f"The scratch folder of each call is {temp / 'scratch'}. A chat "
        f"uses Work/calc_scratch in the survey folder.")
    save_json(out, payload)
    run_steps(release, survey, path, temp, payload, out, began, call_limit,
              total_limit, steps)
    records = payload["steps"]
    calls = [r for r in records if r["way"] in CALL_WAYS]
    say("")
    say("The calls (seconds; a step column is the parent clock at the "
        "arrival of the step line, counted from the line before Popen):")
    say(ascii_table(CALL_HEAD, [call_row(r) for r in calls]))
    say("")
    say("The starts, the imports, the reads and the copy (seconds):")
    say(ascii_table(["what", "seconds"], other_rows(records) or [["-", "-"]]))
    return 0


# ---------------------------------------------------------------------------
# the worker (runs with the Python of the release)
# ---------------------------------------------------------------------------

_EMIT_LOCK = threading.Lock()
_WORKER_BEGAN = time.perf_counter()


def emit(event: str, **fields) -> None:
    """One line for the parent. Only names, counts and seconds."""
    line = json.dumps({"event": event,
                       "t": round(time.perf_counter() - _WORKER_BEGAN, 4),
                       **fields})
    with _EMIT_LOCK:
        sys.__stdout__.write("EVENT " + line + "\n")
        sys.__stdout__.flush()


class Stamped(dict):
    """The live dict of run_python. It sends a line when run_python sets
    "out" (the line before Popen) and at each "phase" (one step line of
    the child). The idea comes from probes/windows_calc/probe.py."""

    def __init__(self) -> None:
        super().__init__()
        self.opened = False

    def __setitem__(self, key, value) -> None:
        if key == "out" and not self.opened:
            self.opened = True
            emit("popen")
        elif key == "phase" and isinstance(value, dict):
            emit("phase", **{k: value[k] for k in ("phase", "seconds", "rows",
                                                   "columns", "read")
                             if k in value})
        super().__setitem__(key, value)


def _import_calc():
    began = time.perf_counter()
    import calc  # noqa: PLC0415 - the module of the installed release
    emit("import_calc", seconds=round(time.perf_counter() - began, 4),
         loaded=[m for m in LIBRARIES if m in sys.modules],
         time_limit=getattr(calc, "TIME_LIMIT_SECONDS", None))
    return calc


def _stack_place(calc, dump: str) -> str | None:
    try:
        place = calc.stack_place(dump or "")
    except Exception:  # noqa: BLE001
        return None
    return place if place and _PLACE.match(place) else None


def _result(calc, result: dict) -> None:
    fields = {key: result.get(key) for key in (
        "status", "seconds", "exit", "rows", "columns", "load_seconds",
        "run_seconds") if result.get(key) is not None}
    blocked = result.get("blocked")
    if isinstance(blocked, list):
        fields["blocked"] = len(blocked)
    if result.get("status") != "ok":
        place = _stack_place(calc, result.get("stack") or "")
        if place:
            fields["stack_place"] = place
    emit("result", **fields)


def _watch_child(calc, stop: threading.Event) -> None:
    """Send the pid of the child of run_python once it runs, so the parent
    can end it when it stops this worker."""
    lock = getattr(calc, "_LIVE_LOCK", None)
    procs = getattr(calc, "_LIVE_PROCS", None)
    if lock is None or procs is None:
        return
    while not stop.is_set():
        with lock:
            running = list(procs)
        if running:
            emit("child_pid", pid=running[0].pid)
            return
        stop.wait(0.02)


def work_run_python(spec: dict) -> None:
    """Ways A and B: calc.run_python with the arguments of a chat
    (Calculator.run, calc.py:1314)."""
    calc = _import_calc()
    live = Stamped()
    stop = threading.Event()
    watcher = threading.Thread(target=_watch_child, args=(calc, stop),
                               daemon=True)
    watcher.start()
    try:
        result = calc.run_python(
            Path(spec["dataset"]), spec["code"], Path(spec["scratch"]),
            columns=spec["columns"], read_roots=[], mask=[], masked=False,
            root=Path(spec["root"]), time_limit=calc.TIME_LIMIT_SECONDS,
            live=live)
    finally:
        # run_python ends its child in its own finally, also on an error.
        stop.set()
        watcher.join(timeout=1)
        emit("child_end")
    _result(calc, result)


def c_job(calc, spec: dict, scratch: Path, time_limit: float) -> dict:
    """The job file of run_python (calc.py:791), with watch_parent false.
    With DEVNULL and watch_parent true, the watch thread reads the end of
    the input at once and ends the child."""
    return {"dataset": spec["dataset"], "columns": spec["columns"] or None,
            "code": spec["code"], "scratch": str(scratch),
            "read_roots": [], "mask": [], "masked": False,
            "root": spec["root"], "readiness": str(calc.READINESS),
            "output_cap": calc.CHILD_OUTPUT_CAP,
            "child_limit": time_limit + calc.CHILD_GRACE_SECONDS,
            "watch_parent": False}


def c_command(calc, job_path: Path) -> list:
    """The argv of run_python (calc.py:824), with no processor report."""
    return [sys.executable, "-B", str(calc.CHILD), str(job_path),
            str(float(0)), str(float(calc.STACK_DUMP_SECONDS))]


def c_popen_kwargs(calc, scratch: Path) -> dict:
    """The Popen options of run_python with one change: stdin is DEVNULL,
    so the child has no stdin pipe and no pending read on it."""
    return {"cwd": str(scratch), "env": calc._child_env(),
            "stdin": subprocess.DEVNULL, "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE, **popen_options()}


def work_no_stdin(spec: dict, popen=subprocess.Popen) -> None:
    """Way C: the child of run_python with no stdin pipe. The wait ends as
    in run_python: at the exit, READY_GRACE_SECONDS after the status line,
    or at the time limit."""
    calc = _import_calc()
    scratch = Path(spec["scratch"])
    scratch.mkdir(parents=True, exist_ok=True)
    time_limit = float(calc.TIME_LIMIT_SECONDS)
    job_path = calc._job_path(scratch)
    stack_path = job_path.with_name(job_path.stem + "_stack.txt")
    with open(job_path, "x", encoding="utf-8") as handle:
        json.dump(c_job(calc, spec, scratch, time_limit), handle)
    live = Stamped()
    out, err = bytearray(), bytearray()
    live["out"] = out
    ready = threading.Event()
    ready_at = None
    outcome = "done"
    proc = None
    readers: list = []
    started = time.monotonic()
    stack = ""
    try:
        proc = popen(c_command(calc, job_path),
                     **c_popen_kwargs(calc, scratch))
        emit("child_pid", pid=proc.pid)
        readers = [
            threading.Thread(target=calc._read_capped,
                             args=(proc.stdout, calc.STDOUT_CAP_BYTES, out),
                             daemon=True),
            threading.Thread(target=calc._read_status,
                             args=(proc.stderr, calc.STDERR_CAP_BYTES, err,
                                   live, ready), daemon=True)]
        for reader in readers:
            reader.start()
        deadline = started + time_limit
        while True:
            try:
                proc.wait(timeout=calc.POLL_SECONDS)
                break
            except subprocess.TimeoutExpired:
                pass
            if ready.is_set():
                ready_at = ready_at or time.monotonic()
                if time.monotonic() - ready_at >= calc.READY_GRACE_SECONDS:
                    break
                continue
            if time.monotonic() >= deadline:
                outcome = "timed_out"
                break
    finally:
        if proc is not None:
            calc._kill_tree(proc)
            try:
                proc.wait(timeout=10)
            except Exception:  # noqa: BLE001
                pass
            emit("child_end")
        stack = calc.last_stack(stack_path)
        for path in (job_path, stack_path):
            try:
                os.remove(path)
            except OSError:
                pass
    for reader in readers:
        reader.join(timeout=5)
    status: dict = {}
    for line in err.decode("utf-8", "replace").splitlines():
        if line.startswith("CALC_STATUS "):
            try:
                status = json.loads(line[len("CALC_STATUS "):])
            except ValueError:
                status = {}
            if not isinstance(status, dict):
                status = {}
    if outcome != "done":
        status = {"status": outcome, "rows": status.get("rows"),
                  "columns": status.get("columns")}
    elif not status:
        status = {"status": "error"}
    status.update(seconds=round(time.monotonic() - started, 2),
                  exit=proc.returncode if proc is not None else None,
                  stack=stack)
    _result(calc, status)


def work_starts(spec: dict) -> None:
    """The start of an empty Python, 3 times for sys.executable and 3 times
    for sys._base_executable, with the child environment of calc. If the
    import of calc fails, the starts use the environment of the worker,
    and the worker reports the error after the start times."""
    failure = None
    try:
        calc = _import_calc()
        env, env_name = calc._child_env(), "calc"
    except Exception as exc:  # noqa: BLE001 - only the type name goes
        failure = exc
        env, env_name = worker_env(), "worker"
    for which, exe in (("executable", sys.executable),
                       ("base_executable",
                        getattr(sys, "_base_executable", None))):
        times: list = []
        for _ in range(EMPTY_RUNS if exe else 0):
            began = time.perf_counter()
            try:
                done = subprocess.run([exe, "-B", "-c", "pass"], env=env,
                                      stdin=subprocess.DEVNULL,
                                      capture_output=True, timeout=120)
                times.append(round(time.perf_counter() - began, 4)
                             if done.returncode == 0
                             else f"exit {done.returncode}")
            except (OSError, subprocess.TimeoutExpired) as exc:
                times.append(type(exc).__name__)
        emit("empty_child", which=which, path=exe or "", seconds=times,
             env=env_name)
    if failure is not None:
        raise failure


def work_imports(spec: dict) -> None:
    """The first import of numpy, pandas and pyreadstat in a new process."""
    import importlib  # noqa: PLC0415
    for name in LIBRARIES:
        loaded = name in sys.modules
        began = time.perf_counter()
        module = importlib.import_module(name)
        emit("import", name=name, seconds=round(time.perf_counter() - began,
                                                4),
             version=str(getattr(module, "__version__", "") or "?"),
             already_loaded=loaded)


def work_read(spec: dict) -> None:
    """The read of calc_child.load: the header, then the 3 columns."""
    began = time.perf_counter()
    import pyreadstat  # noqa: PLC0415
    emit("import", name="pyreadstat",
         seconds=round(time.perf_counter() - began, 4))
    path = spec["dataset"]
    began = time.perf_counter()
    _frame, meta = pyreadstat.read_dta(path, metadataonly=True)
    emit("read_header", seconds=round(time.perf_counter() - began, 4),
         rows=meta.number_rows if isinstance(meta.number_rows, int) else None,
         columns=meta.number_columns)
    began = time.perf_counter()
    frame, _meta = pyreadstat.read_dta(path, usecols=spec["columns"],
                                       apply_value_formats=False)
    emit("read_columns", seconds=round(time.perf_counter() - began, 4),
         rows=int(frame.shape[0]), columns=int(frame.shape[1]))


def work_copy(spec: dict) -> None:
    began = time.perf_counter()
    shutil.copyfile(spec["dataset"], spec["target"])
    emit("copy", seconds=round(time.perf_counter() - began, 4),
         bytes=os.path.getsize(spec["target"]))


WORKERS = {"A": work_run_python, "B": work_run_python, "C": work_no_stdin,
           "starts": work_starts, "imports": work_imports,
           "read": work_read, "copy": work_copy}


def worker_main(spec_path: str) -> int:
    """Run one measured step. The worker takes its own folder out of
    sys.path and puts Codes/tools of the release first."""
    with open(spec_path, encoding="utf-8") as handle:
        spec = json.load(handle)
    here = os.path.normcase(os.path.realpath(HERE.parent))
    sys.path[:] = [p for p in sys.path
                   if os.path.normcase(os.path.realpath(p or ".")) != here]
    sys.path.insert(0, spec["tools"])
    emit("worker", python=platform.python_version(),
         executable=sys.executable)
    try:
        WORKERS[spec["kind"]](spec)
    except BaseException as exc:  # noqa: BLE001 - only the type name goes
        emit("error", type=type(exc).__name__)
        return 1
    emit("done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
