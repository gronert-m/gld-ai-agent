"""run_calculation: a short read-only Python calculation on one dataset.

The agent writes the code. The tool checks it, runs it in a child process
(calc_child.py) for at most 360 seconds, and gives back what it prints, at
most 6,000 UTF-8 bytes. The owner, 2026-10-07: "We need that for sure and
maybe we should prioritize that before the others".

The gate (the owner's answer "Reads free, writes ask"):

* Code that only reads runs with no question. One dim screen line names
  each run.
* Code with a calculation flag (a write, a read of another file, another
  program, the network or native code) asks for a typed yes when a person
  is at the keyboard (``ask``). With no person (``ask`` is None, or the ask
  gives None), it does not run, and the answer names the flag.
* After a yes the code can read the other files of the survey (the owner's
  answer "a scratch folder in Work") and write only into the calculation
  scratch folder. The audit hook of the child blocks every other write, a
  delete, another program, the network and native code, also after a yes.

Each call writes one line into the calculation log (calc_log.jsonl and
calc_log.md, runlog kind "calc"), refusals included. The log keeps the code
and a checksum of the reply, never the output.

At most MAX_PER_TURN calculations run in one turn. The mount calls
new_turn() when a person sends a message. A session with no person (the
harmonization find and fill) builds one Calculator per session.

The guard is a guard against model mistakes and plain injections from
survey documents, not a sandbox. Deliberate, obfuscated code can get past
an audit hook.
"""
from __future__ import annotations

import ast
import atexit
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping

HERE = Path(__file__).resolve().parent
CHILD = HERE / "calc_child.py"

import safety  # noqa: E402 - it appends Codes/readiness to sys.path

READINESS = Path(safety._READINESS)

import household_guard  # noqa: E402
import row_values_guard  # noqa: E402
import pipeline_source  # noqa: E402
import runlog  # noqa: E402
import calc_output_guard  # noqa: E402

TOOL_NAME = "run_calculation"
LANGUAGE = "python"
# CHANGED (2026-10-09): 360 seconds, not 120. On the WB laptop two
# calculations on BGD 2016 QLFS (493,886 people, data in OneDrive) both
# stopped at about 122 seconds. The owner: "ok i think you should first
# increase the limit to 6 minutes."
TIME_LIMIT_SECONDS = 360
# The child keeps its own limit, this long after the limit of the parent.
# It ends a child whose parent cannot (a stopped program). The parent
# starts first, so its limit always comes first while it runs.
CHILD_GRACE_SECONDS = 10
# What the child writes at most. The rest is only counted.
CHILD_OUTPUT_CAP = 64_000
# What the model gets at most, in UTF-8 bytes: the header, the first
# HEAD_BYTES, the cut line and the last TAIL_BYTES.
REPLY_CAP_BYTES = 6_000
HEAD_BYTES = 4_500
TAIL_BYTES = 1_000
# The calculations of one turn. A sixth call in the turn runs nothing.
MAX_PER_TURN = 5
MAX_CODE_CHARS = 20_000
MAX_COLUMNS = 500
SCRATCH_NAME = "calc_scratch"
POLL_SECONDS = 0.2
# CHANGED (2026-11-14, answer when the result is ready): the child writes
# its status line after it flushes the result. After that line the parent
# waits at most this long for the exit, then ends the child.
READY_GRACE_SECONDS = 3.0
# CHANGED (2026-11-14, no hard limit in the card talk): the child of a
# watched run writes its processor seconds this often (calc_child.
# report_cpu). A check with less growth than STALL_CPU_SECONDS is idle, and
# STALL_CHECKS idle checks in a row are a stall.
CPU_REPORT_SECONDS = 5.0
STALL_CPU_SECONDS = 0.1
STALL_CHECKS = 2
# Added (2026-11-14, a hang on a laptop): the child writes the Python stack
# of every thread into a file this often (calc_child.arm_diagnosis). A
# stalled answer and the run log carry the last dump, at most
# STACK_CHARS characters, with short file names.
STACK_DUMP_SECONDS = 60.0
STACK_CHARS = 2_500
# The steps of the child (calc_child._phase), in order. CHANGED
# (2026-11-14): one step for each large import.
PHASE_NAMES = ("started", "numpy", "pandas", "pyreadstat", "loaded",
               "armed", "finished")
STDERR_CAP_BYTES = 200_000
STDOUT_CAP_BYTES = CHILD_OUTPUT_CAP * 4 + 4_096

DATA_SUFFIXES = (".dta", ".sav", ".csv", ".txt", ".tsv", ".tab", ".xlsx",
                 ".xls")

# The child gets a small environment, not the whole environment of the
# parent. The parent environment can hold a gateway token or an AZURE_*
# value, and unflagged code can read os.environ. These are the variables
# that Python, pandas, pyreadstat and numpy need to start and run on macOS,
# Linux and Windows. The two PYTHON* variables below are added after.
ALLOWED_ENV_VARS = frozenset({
    # the common ones
    "PATH", "LANG", "LC_ALL", "LC_CTYPE", "LC_NUMERIC", "TZ",
    # macOS and Linux
    "HOME", "TMPDIR", "USER", "SHELL", "DYLD_LIBRARY_PATH", "LD_LIBRARY_PATH",
    # Windows: the C runtime, the DLL search and the temp folder need these
    "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "HOMEDRIVE", "HOMEPATH",
    "USERPROFILE", "TEMP", "TMP", "PATHEXT", "COMSPEC",
    "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "PROGRAMFILES",
    "PROGRAMFILES(X86)", "PROGRAMDATA", "COMMONPROGRAMFILES", "APPDATA",
    "LOCALAPPDATA",
})


def _child_env() -> dict[str, str]:
    """A small environment for the child: only the variables of
    ALLOWED_ENV_VARS, plus the two PYTHON* variables the run needs. A name
    that holds a secret (a token, an AZURE_* value) is not in the list, so
    the child never sees it."""
    env = {key: value for key, value in os.environ.items()
           if key.upper() in ALLOWED_ENV_VARS}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env

# --------------------------------------------------------------------------
# the static check
# --------------------------------------------------------------------------

ALLOWED_IMPORTS = frozenset({
    "math", "statistics", "collections", "itertools", "functools", "re",
    "json", "datetime", "decimal", "fractions", "string", "textwrap",
    "operator", "random", "numpy", "pandas",
})
FLAGGED_NAMES = {
    "open": "open reads or writes a file",
    "exec": "exec runs code the check has not seen",
    "eval": "eval runs code the check has not seen",
    "compile": "compile makes code the check has not seen",
    "__import__": "__import__ imports a module the check has not seen",
    "getattr": "getattr can reach a function the check has not seen",
    "setattr": "setattr changes an object the check has not seen",
    "delattr": "delattr changes an object the check has not seen",
    "globals": "globals reaches the runner's own names",
    "locals": "locals reaches the runner's own names",
    "vars": "vars reaches the runner's own names",
    "breakpoint": "breakpoint waits for a keyboard",
    "input": "input waits for a keyboard",
    "exit": "exit stops the runner",
    "quit": "quit stops the runner",
}
WRITE_METHODS = frozenset({
    "to_csv", "to_stata", "to_excel", "to_parquet", "to_pickle", "to_json",
    "to_feather", "to_hdf", "to_sql", "to_html", "to_latex", "to_markdown",
    "to_xml", "to_orc", "savefig", "save", "savez", "savez_compressed",
    "savetxt", "tofile", "write_text", "write_bytes", "unlink", "rmdir",
    "mkdir", "touch", "chmod", "ExcelWriter", "HDFStore",
})
READ_METHODS = frozenset({
    "read_csv", "read_stata", "read_excel", "read_parquet", "read_pickle",
    "read_sas", "read_spss", "read_table", "read_json", "read_fwf",
    "read_html", "read_xml", "read_sql", "read_feather", "read_hdf",
    "read_orc", "load", "loadtxt", "genfromtxt", "fromfile", "memmap",
    "read_text", "read_bytes",
})
# A to_* method with no target returns text and writes nothing. The target
# is the first positional argument or one of TARGET_KEYWORDS, so
# to_csv(index=False) only returns text.
TEXT_WHEN_EMPTY = frozenset({"to_csv", "to_json", "to_html", "to_latex",
                             "to_markdown", "to_xml"})
TARGET_KEYWORDS = frozenset({"path_or_buf", "buf", "path_or_buffer", "path"})
# The functions that import a module by its name, with no import statement
# for the check to read. pandas names one in many public modules
# (pd.io.parquet.import_optional_dependency).
IMPORT_BY_NAME = frozenset({"import_optional_dependency", "import_module"})
# The attributes of a frame or a traceback. They reach the runner's own
# names, the hook among them.
FRAME_ATTRIBUTES = frozenset({
    "f_locals", "f_globals", "f_back", "f_builtins", "f_code", "tb_frame",
    "tb_next", "gi_frame", "gi_code", "cr_frame", "cr_code", "ag_frame",
    "ag_code",
})


def python_check(code: str) -> tuple[dict | None, list[dict]]:
    """(syntax error, flags). The syntax error is {"line", "message"} or
    None. Each flag is {"line", "text", "reason"}: [] for code that only
    reads the data in memory and prints."""
    try:
        tree = ast.parse(code, filename="<calculation>")
    except SyntaxError as exc:
        return {"line": exc.lineno or 0, "message": exc.msg}, []
    except (ValueError, MemoryError, RecursionError) as exc:
        return {"line": 0, "message": type(exc).__name__}, []
    lines = code.splitlines()
    flags: list[dict] = []

    def add(node: ast.AST, reason: str) -> None:
        number = getattr(node, "lineno", 0)
        text = lines[number - 1].strip() if 0 < number <= len(lines) else ""
        flags.append({"line": number, "text": text[:160], "reason": reason})

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] not in ALLOWED_IMPORTS:
                    add(node, f"it imports {alias.name}, which can reach "
                              "files, programs or the network")
        elif isinstance(node, ast.ImportFrom):
            top = (node.module or "").split(".")[0]
            if node.level or top not in ALLOWED_IMPORTS:
                add(node, f"it imports from {node.module or '.'}, which can "
                          "reach files, programs or the network")
        elif isinstance(node, ast.Name):
            if node.id in FLAGGED_NAMES:
                add(node, FLAGGED_NAMES[node.id])
            elif node.id.startswith("__"):
                add(node, f"{node.id} reaches the runner's own names")
            elif node.id in IMPORT_BY_NAME:
                add(node, f"{node.id} imports a module by its name, which "
                          "can reach files, programs or the network")
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__") and node.attr.endswith("__"):
                add(node, f"{node.attr} reaches the inside of an object")
            elif node.attr.startswith("_"):
                add(node, f"{node.attr} reaches a private part of a module")
            elif node.attr in FRAME_ATTRIBUTES:
                add(node, f"{node.attr} reaches the runner's own frames")
            elif node.attr in IMPORT_BY_NAME:
                add(node, f"{node.attr} imports a module by its name, which "
                          "can reach files, programs or the network")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            name = node.func.attr
            empty = not node.args and not any(
                keyword.arg is None or keyword.arg in TARGET_KEYWORDS
                for keyword in node.keywords)
            if name in WRITE_METHODS and not (name in TEXT_WHEN_EMPTY
                                              and empty):
                add(node, f"{name} writes a file")
            elif name in READ_METHODS:
                add(node, f"{name} reads another file")
    seen, unique = set(), []
    for flag in flags:
        key = (flag["line"], flag["reason"])
        if key not in seen:
            seen.add(key)
            unique.append(flag)
    return None, sorted(unique, key=lambda f: f["line"])


def secret_kind(code: str) -> str | None:
    """The kind of secret-shaped text in the code, never the text."""
    found = pipeline_source._secret_kind(str(code or ""))
    return found[0] if found else None


# --------------------------------------------------------------------------
# the reply
# --------------------------------------------------------------------------

CUT_LINE = "[cut: {count:,} bytes in the middle. Print fewer rows or a summary.]"
CHILD_CUT_LINE = ("[cut: the code printed {printed:,} characters, and only the "
                  "first {cap:,} came back.]")
TEXTS = {
    "error": "The code stopped with an error. Fix the code and run it again.",
    "blocked": ("The guard blocked: {reason} ({detail}). The run stopped "
                "there, and nothing changed."),
    "timed_out": ("The run stopped at the time limit of {limit} seconds. "
                  "Load fewer columns or compute less."),
    "cancelled": "The person stopped the message. The run stopped there.",
    # CHANGED (2026-11-14, no hard limit in the card talk): the texts of a
    # watched run (Calculator check_seconds).
    "step": " Last step: {step}.",
    "stalled": ("Status: stalled. The calculation used no processor time in "
                "{checks} checks in a row, {seconds:.0f} s after its start. "
                "Last step: {step}. It waits for you. Call run_calculation "
                "with action \"stop\" to end it, or send new code. New code "
                "ends it first."),
    "stopped": "The agent stopped the calculation. The run stopped there.",
    "idle": "No calculation runs now. Nothing to stop.",
    "stack": ("The last stack dump of the calculation process (code places "
              "only):"),
    "state_working": "The code is working.",
    "state_idle": "The code used no processor time since the last check.",
    "state_silent": ("The code gave no report since the last check. A "
                     "library call can hold it."),
    "refused_no_person": ("Not run. The guard flagged line {line}: {reason}. "
                          "No person is here to type yes. Write code that "
                          "only reads the data and prints."),
    "declined": "The person did not confirm. Nothing ran.",
    "refused": "Not run. {reason}.",
    "secret": ("Not run. The code holds text shaped like {kind}. This tool "
               "never takes a password, a token or a key."),
    "syntax_error": "Not run. Line {line}: {message}.",
    "load_error": "The dataset could not be loaded: {error}. Nothing ran.",
    "capped": ("Not run. This turn already ran {cap} calculations, the most "
               "for one turn. Answer with what you have."),
    "changed": ("WARNING: {count} file(s) of the {place} changed during this "
                "calculation, and the guard did not stop it: {files}. The "
                "calculation tool is off for the rest of this session. Tell "
                "the person to check these files."),
    "off": ("Not run. The calculation tool is off for this session, because "
            "an earlier calculation changed files of the {place}."),
    # CHANGED (2026-11-14, the output check): the texts of a held output.
    "held": ("The tool held the output back. It holds {what}. Such a value "
             "can point to one person, and nobody typed yes to send it. "
             "Print counts, shares or means instead, and put each group of "
             "fewer than {limit} rows into an other line with fold_small."),
    "unchecked": ("[The output is not shown. The run ended before the check "
                  "of the output.]"),
}
# The run log outcome of each status.
OUTCOMES = {"ok": "done", "declined": "declined", "blocked": "blocked",
            "refused": "skipped", "refused_no_person": "skipped",
            "syntax_error": "skipped", "capped": "skipped",
            "off": "skipped", "held": "held"}


# The change check reads at most this many entries of the root folder. A
# survey folder holds far fewer. Above the limit it reads only the folder of
# the dataset, and the docs name this limit.
MAX_WATCHED = 100_000
MAX_CHANGES_SHOWN = 10
# A process cannot set the change time (st_ctime) of a file on macOS and
# Linux, so code that puts the old modification time back still changes it.
# On Windows st_ctime is the creation time, so it is left out there.
WATCH_CTIME = os.name != "nt"
# The program writes its own request logs, cards and reports in the Work
# folders during a run, also while a calculation runs in another thread. So
# the change check leaves every folder of this name out. It still watches
# the dataset file of the calculation, also when that file is in Work.
UNWATCHED_FOLDERS = frozenset({"work"})


def _file_state(kind: str, info: os.stat_result) -> tuple:
    """The state of one file: the kind, the size, the modification time,
    the mode, the inode and (WATCH_CTIME) the change time."""
    state = (kind, info.st_size, info.st_mtime_ns, info.st_mode, info.st_ino)
    return state + (info.st_ctime_ns,) if WATCH_CTIME else state


def watch_state(root: Path, scratch: Path, near: Path,
                mode: str | None = None) -> tuple[str, dict]:
    """The state of the entries below ``root`` that a calculation must not
    change: the kind, and for a file its size, modification time, mode,
    inode and change time (_file_state), by path. The scratch folder is
    left out. A folder counts only by being there, because a new scratch
    folder changes the time of its parent.

    The main program reads this before and after each run. The code of the
    calculation runs in the child process and cannot reach it, so a change
    that got past the guard of the child is still seen. ``mode`` "root"
    reads the whole root; "near" reads only the folder of ``near``. With no
    mode, the root is read, and "near" is used when the root holds more
    than MAX_WATCHED entries. Folders named Work (UNWATCHED_FOLDERS) are
    left out, but the dataset file ``near`` always counts."""
    skip = os.path.normcase(str(Path(scratch).resolve()))
    state: dict[str, tuple] = {}

    def walk(folder: str) -> bool:
        try:
            entries = list(os.scandir(folder))
        except OSError:
            return True
        for entry in entries:
            if os.path.normcase(entry.path) == skip:
                continue
            try:
                info = entry.stat(follow_symlinks=False)
                is_dir = entry.is_dir(follow_symlinks=False)
            except OSError:
                continue
            if is_dir and entry.name.lower() in UNWATCHED_FOLDERS:
                continue
            if is_dir:
                state[entry.path] = ("folder",)
            elif entry.is_file(follow_symlinks=False):
                state[entry.path] = _file_state("file", info)
            else:
                state[entry.path] = _file_state("other", info)
            if len(state) > MAX_WATCHED:
                return False
            if is_dir and not walk(entry.path):
                return False
        return True

    def add_dataset() -> None:
        try:
            info = os.stat(near, follow_symlinks=False)
        except OSError:
            return
        state.setdefault(str(Path(near).resolve()),
                         _file_state("file", info))

    if mode in (None, "root"):
        if walk(str(root)) or mode == "root":
            add_dataset()
            return "root", state
        state.clear()
    walk(str(Path(near).parent))
    add_dataset()
    return "near", state


def watch_changes(root: Path, before: dict, after: dict) -> list[str]:
    """The entries that are new, gone or changed, as paths inside ``root``."""
    out = []
    for path in sorted(set(before) | set(after)):
        old, new = before.get(path), after.get(path)
        if old == new:
            continue
        word = "new" if old is None else "gone" if new is None else "changed"
        rel = runlog.within(Path(path), root) or os.path.basename(path)
        out.append(f"{word} {rel}")
    return out


class RunBinding:
    """The calculation state of one run that builds several Calculators on
    one root: the find, the fill and the card conversations of a
    harmonization run (section_run.run_agent binds it). ``off`` is True
    after a run changed files of the root, and then every Calculator of the
    binding is off. ``warn(line)`` shows the WARNING line on the screen of
    the run."""

    def __init__(self, warn: Callable[[str], None] | None = None) -> None:
        self.off = False
        self.warn = warn


_RUNS: dict[str, RunBinding] = {}


def _root_key(root: Path | str) -> str:
    return os.path.normcase(str(Path(root).resolve()))


def bind_run(root: Path | str, binding: RunBinding | None = None, *,
             warn: Callable[[str], None] | None = None) -> RunBinding:
    """Bind ``binding`` (a new one when None) to ``root`` and return it.
    A new binding replaces the binding of an earlier run of the root, so a
    new run starts with the tool on. ``warn`` replaces its WARNING line
    printer."""
    binding = binding if binding is not None else RunBinding()
    if warn is not None:
        binding.warn = warn
    _RUNS[_root_key(root)] = binding
    return binding


def run_of(root: Path | str) -> RunBinding | None:
    """The binding of ``root``, or None outside a bound run."""
    return _RUNS.get(_root_key(root))


# The calculations that run now: the child processes, and the change checks
# that wait for their report. A Ctrl-C in a worker thread (the fill, the
# [s] card conversation) can end the program before the worker reports,
# and the end of the interpreter then stops the daemon worker, also during
# its after scan. So a check stays in _ACTIVE until its log entry is
# written. The worker and _at_exit each claim it under _LIVE_LOCK, and only
# the one that claims it first reports.
_LIVE_LOCK = threading.Lock()
_LIVE_PROCS: set = set()
_ACTIVE: dict[int, dict] = {}
# The time that the end of the program waits for a worker that claimed its
# check and writes its log entry.
EXIT_WAIT_SECONDS = 10


def _claim(key: int, owner: str) -> dict | None:
    """Claim the waiting check ``key`` for ``owner`` ("worker" or "exit").
    The entry, or None when the other one claimed it first."""
    with _LIVE_LOCK:
        entry = _ACTIVE.get(key)
        if entry is None or entry["owner"] is not None:
            return None
        entry["owner"] = owner
        return entry


def _release(key: int) -> None:
    """The check ``key`` is done: it leaves _ACTIVE, and _at_exit stops
    waiting for it."""
    with _LIVE_LOCK:
        entry = _ACTIVE.pop(key, None)
    if entry is not None:
        entry["done"].set()


def _to_error_stream(answer: "Answer | None") -> None:
    """The WARNING line of a change, on the error stream, because the
    screen of the run may be gone at the end of the program."""
    if answer is None or answer.status != "changed":
        return
    try:
        sys.__stderr__.write(answer.text.splitlines()[-1] + "\n")
        sys.__stderr__.flush()
    except Exception:  # noqa: BLE001 - the log entry is written
        pass


def _kill_live() -> None:
    """Kill the process tree of each calculation that still runs, and wait
    for its end, so the after state is read after the last write."""
    with _LIVE_LOCK:
        procs = list(_LIVE_PROCS)
    for proc in procs:
        try:
            _kill_tree(proc)
            proc.wait(timeout=5)
        except Exception:  # noqa: BLE001 - the next one still goes
            pass


def _at_exit() -> None:
    """At the end of the program: kill each calculation that still runs,
    then report each change check that still waits. A check that no
    worker claimed gets its after state here. A change gets its log entry,
    its WARNING and the tool off, as after a normal run. A worker that
    claimed its check writes its log entry now, so the end waits for it, at
    most EXIT_WAIT_SECONDS."""
    _kill_live()
    with _LIVE_LOCK:
        entries = list(_ACTIVE.values())
        mine = [entry for entry in entries if entry["owner"] is None]
        for entry in mine:
            entry["owner"] = "exit"
        theirs = [entry for entry in entries if entry["owner"] == "worker"]
    for entry in mine:
        tool, call, target, mode, before = entry["check"]
        try:
            tool._report_at_exit(call, target, mode, before)
        except Exception:  # noqa: BLE001 - the program ends anyway
            pass
    for entry in theirs:
        entry["done"].wait(EXIT_WAIT_SECONDS)
        _to_error_stream(entry.get("answer"))


atexit.register(_at_exit)


def _refusal(reason: str) -> str:
    """The reply of a call that the tool refuses before any run."""
    return TEXTS["refused"].format(reason=str(reason).strip().rstrip("."))


def fit(header: str, body: str, footer: str = "") -> tuple[str, bool]:
    """The reply in at most REPLY_CAP_BYTES UTF-8 bytes, and whether the
    body was cut. A cut keeps the first HEAD_BYTES and the last TAIL_BYTES
    of the body, at character boundaries, with one cut line between them."""
    body = body.strip("\n")
    parts = [part for part in (header, body, footer) if part]
    whole = "\n".join(parts)
    if len(whole.encode("utf-8")) <= REPLY_CAP_BYTES:
        return whole, False
    data = body.encode("utf-8")
    fixed = len("\n".join(p for p in (header, footer) if p).encode("utf-8"))
    widest = len(CUT_LINE.format(count=10 ** 12).encode("utf-8")) + 3
    tail = data[-TAIL_BYTES:].decode("utf-8", "ignore")
    tail_bytes = len(tail.encode("utf-8"))
    room = REPLY_CAP_BYTES - fixed - widest - tail_bytes
    head = data[:max(0, min(HEAD_BYTES, room))].decode("utf-8", "ignore")
    middle = len(data) - len(head.encode("utf-8")) - tail_bytes
    cut_body = "\n".join((head, CUT_LINE.format(count=middle), tail))
    return "\n".join(p for p in (header, cut_body, footer) if p), True


def _shown(text: str) -> str:
    """Text for one screen line: control characters as escapes, the way
    ui.gate_confirm shows them, and no line break."""
    out = []
    for ch in str(text):
        if ch == "\t" or ch.isprintable():
            out.append(ch)
        else:
            out.append(repr(ch)[1:-1])
    return "".join(out)


def screen_line(rel: str, status: str, seconds: float, code: str,
                step: str = "") -> str:
    """The one dim line of a call. The model never gets it."""
    first = next((line.strip() for line in str(code or "").splitlines()
                  if line.strip()), "")
    # CHANGED (2026-11-14, the line of a stopped run names its last step)
    last = f", last step: {step}" if step else ""
    return _shown(f"calculation: {LANGUAGE} on {rel}, {status}, "
                  f"{seconds:.1f} s{last}: {first[:80]}")


# --------------------------------------------------------------------------
# the run
# --------------------------------------------------------------------------


def _kill_tree(proc: subprocess.Popen) -> None:
    """Kill the child and every process it started, as wba._kill_tree."""
    if proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                           capture_output=True, timeout=30)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except Exception:  # noqa: BLE001 - the plain kill below
        pass
    try:
        proc.kill()
    except Exception:  # noqa: BLE001
        pass


def _read_capped(stream, cap: int, sink: bytearray) -> None:
    # CHANGED (2026-11-14, read as the output comes): read1 gives what the
    # pipe holds now. read(65536) waited for 64 KiB or for the end.
    read = getattr(stream, "read1", stream.read)
    while True:
        chunk = read(65536)
        if not chunk:
            break
        if len(sink) < cap:
            sink.extend(chunk[: cap - len(sink)])


def _phase_info(line: bytes) -> dict | None:
    """One CALC_PHASE line as {phase, seconds, rows, columns}, or None.
    Code can write such a line too, so only names and numbers stay."""
    try:
        info = json.loads(line[len(b"CALC_PHASE "):].decode("utf-8",
                                                             "replace"))
    except ValueError:
        return None
    if not isinstance(info, dict) or info.get("phase") not in PHASE_NAMES:
        return None
    kept = {"phase": info["phase"]}
    for name in ("seconds", "rows", "columns", "read"):
        value = info.get(name)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            kept[name] = value
    return kept


def _read_status(stream, cap: int, sink: bytearray, live: dict,
                 ready: threading.Event) -> None:
    """The reader of the error stream, line by line. It keeps the last step
    in ``live`` and sets ``ready`` at the status line of the child."""
    while True:
        line = stream.readline(65536)
        if not line:
            break
        if line.startswith(b"CALC_CPU "):
            # A report of the processor seconds. It stays out of the sink,
            # so a long run cannot fill the sink before the status line.
            try:
                value = float(line[len(b"CALC_CPU "):])
            except ValueError:
                continue
            count, _, first = live.get("cpu") or (0, value, value)
            live["cpu"] = (count + 1, value, first)
            continue
        if len(sink) < cap:
            sink.extend(line[: cap - len(sink)])
        if line.startswith(b"CALC_PHASE "):
            info = _phase_info(line)
            if info is not None:
                live["phase"] = info
                live.setdefault("phases", []).append(info)
                if info["phase"] == "loaded":
                    live["loaded"] = info
        elif line.startswith(b"CALC_STATUS "):
            ready.set()


def phase_words(live: Mapping[str, Any] | None) -> str:
    """The last step of a child in words, for example "data loaded (5 rows,
    0.4 s), calculation started"."""
    last = (live or {}).get("phase") or {}
    name = last.get("phase")
    if name is None:
        return "no step yet"
    words = {"started": "Python started", "numpy": "numpy imported",
             "pandas": "pandas imported", "pyreadstat": "pyreadstat imported",
             "loaded": "", "armed": "calculation started",
             "finished": "calculation done"}[name]
    loaded = (live or {}).get("loaded")
    if not loaded:
        seconds = last.get("seconds")
        words = words or "data loaded"
        return (f"{words} ({float(seconds):.1f} s)"
                if isinstance(seconds, (int, float)) else words)
    parts = []
    if "rows" in loaded:
        parts.append(f"{int(loaded['rows']):,} rows")
    if "seconds" in loaded:
        parts.append(f"{float(loaded['seconds']):.1f} s")
    data = "data loaded" + (f" ({', '.join(parts)})" if parts else "")
    return ", ".join(part for part in (data, words) if part)


_STACK_FILE = re.compile(r'File "([^"]*)"')


def last_stack(path: Path | str | None) -> str:
    """The last stack dump of a child (calc_child.arm_diagnosis), or "".
    A dump names code places only. Each file keeps its last two parts, so
    no folder of the person shows."""
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            text = handle.read()
    except (OSError, TypeError, ValueError):
        return ""
    start = text.rfind("Stack dump at ")
    if start < 0:
        return ""

    def short(match: re.Match) -> str:
        parts = re.split(r"[\\/]", match.group(1))
        return f'File "{"/".join(parts[-2:])}"'

    dump = _STACK_FILE.sub(short, text[start:]).strip()
    return dump if len(dump) <= STACK_CHARS else (
        dump[:STACK_CHARS] + "\n[the rest of the dump is cut]")


def stack_place(dump: str) -> str:
    """The newest frame of the main thread in a dump, for example
    'pandas/frame.py, line 12 in sum'. faulthandler lists the main thread
    last."""
    blocks = dump.split("\nThread ") if dump else []
    for line in (blocks[-1].splitlines() if blocks else []):
        match = re.match(r'\s*File "([^"]*)", line (\d+) in (\S+)', line)
        if match:
            return f"{match.group(1)}, line {match.group(2)} in " \
                   f"{match.group(3)}"
    return ""


def _job_path(scratch: Path) -> Path:
    stem = f"calc_job_{os.getpid()}_{time.strftime('%Y%m%d_%H%M%S')}"
    number = 0
    while (scratch / f"{stem}_{number}.json").exists():
        number += 1
    return scratch / f"{stem}_{number}.json"


def run_python(dataset: Path, code: str, scratch: Path, *,
               columns: list[str] | None = None,
               read_roots: list[str] | None = None,
               mask: list[str] | None = None,
               masked: bool = False,
               root: Path | None = None,
               time_limit: float | None = TIME_LIMIT_SECONDS,
               cancelled: Callable[[], bool] | None = None,
               live: dict | None = None,
               cpu_every: float | None = None) -> dict:
    """Run the code in a child process and return what happened.

    The keys: status (ok, error, blocked, timed_out, cancelled or
    load_error), output, rows, columns, blocked, printed_chars, cut_child,
    error, seconds, exit and phase (the last step in words). The job file
    is removed after the run. A ``finally`` kills the process tree on any
    exception, a Ctrl-C included. ``live`` gets the output so far ("out")
    and the last step ("phase") while the child runs. The run ends at most
    READY_GRACE_SECONDS after the status line of the child. With
    ``time_limit`` None the run has no time limit. With ``cpu_every`` the
    child reports its processor seconds, and ``live["cpu"]`` holds (the
    number of reports, the last value, the first value).
    """
    live = {} if live is None else live
    scratch = Path(scratch)
    scratch.mkdir(parents=True, exist_ok=True)
    job_path = _job_path(scratch)
    job = {"dataset": str(dataset), "columns": columns or None, "code": code,
           "scratch": str(scratch), "read_roots": list(read_roots or []),
           "mask": list(mask or []), "masked": bool(masked),
           "root": str(root or ""),
           "readiness": str(READINESS), "output_cap": CHILD_OUTPUT_CAP,
           "child_limit": (None if time_limit is None
                           else time_limit + CHILD_GRACE_SECONDS),
           "watch_parent": True}
    # Added (2026-11-14, a hang on a laptop): the stack dumps of the child.
    stack_path = job_path.with_name(job_path.stem + "_stack.txt")
    live["stack_path"] = stack_path
    with open(job_path, "x", encoding="utf-8") as handle:
        json.dump(job, handle)
    env = _child_env()
    kwargs: dict[str, Any] = {}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess,
                                          "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        kwargs["start_new_session"] = True
    out, err = bytearray(), bytearray()
    live["out"] = out
    ready = threading.Event()
    ready_at = None
    outcome = "done"
    proc = None
    readers: list[threading.Thread] = []
    started = time.monotonic()
    try:
        # The parent never writes to stdin. When a signal ends the parent
        # with no clean-up, the operating system closes the pipe, and the
        # child ends itself (calc_child.watch_parent).
        proc = subprocess.Popen(
            [sys.executable, "-B", str(CHILD), str(job_path),
             str(float(cpu_every or 0)), str(float(STACK_DUMP_SECONDS))],
            cwd=str(scratch), env=env, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kwargs)
        with _LIVE_LOCK:
            _LIVE_PROCS.add(proc)
        readers = [
            threading.Thread(target=_read_capped,
                             args=(proc.stdout, STDOUT_CAP_BYTES, out),
                             daemon=True),
            threading.Thread(target=_read_status,
                             args=(proc.stderr, STDERR_CAP_BYTES, err,
                                   live, ready),
                             daemon=True)]
        for reader in readers:
            reader.start()
        deadline = None if time_limit is None else started + time_limit
        while True:
            try:
                proc.wait(timeout=POLL_SECONDS)
                break
            except subprocess.TimeoutExpired:
                pass
            if cancelled is not None and cancelled():
                outcome = "cancelled"
                break
            if ready.is_set():
                # The result is ready. A child that does not exit soon
                # after it ends in the finally below.
                ready_at = ready_at or time.monotonic()
                if time.monotonic() - ready_at >= READY_GRACE_SECONDS:
                    break
                continue
            if deadline is not None and time.monotonic() >= deadline:
                outcome = "timed_out"
                break
    finally:
        if proc is not None:
            _kill_tree(proc)
            with _LIVE_LOCK:
                _LIVE_PROCS.discard(proc)
            try:
                proc.wait(timeout=10)
            except Exception:  # noqa: BLE001
                pass
            try:
                proc.stdin.close()
            except Exception:  # noqa: BLE001
                pass
        try:
            os.remove(job_path)
        except OSError:
            pass
        stack = last_stack(stack_path)
        try:
            os.remove(stack_path)
        except OSError:
            pass
    for reader in readers:
        reader.join(timeout=5)
    seconds = round(time.monotonic() - started, 2)
    status: dict = {}
    for line in err.decode("utf-8", "replace").splitlines():
        if line.startswith("CALC_STATUS "):
            try:
                status = json.loads(line[len("CALC_STATUS "):])
            except ValueError:
                status = {}
            # Code can write its own status line. A line that is not an
            # object counts as no status.
            if not isinstance(status, dict):
                status = {}
    output = out.decode("utf-8", "replace")
    # CHANGED (2026-11-14, the output check): a status that the main
    # program makes has "scanned" False, so _ran sends no output of it.
    if outcome != "done":
        status = {"status": outcome, "printed_chars": len(output),
                  "rows": status.get("rows"), "columns": status.get("columns"),
                  "scanned": False}
    elif not status:
        tail = err.decode("utf-8", "replace").strip()[-300:]
        status = {"status": "error", "printed_chars": len(output),
                  "scanned": False,
                  "error": (f"the calculation process ended with no status "
                            f"(exit {proc.returncode if proc else '?'})"
                            + (f": {tail}" if tail else ""))}
        output = (output + "\n" + status["error"]).strip("\n")
    status.update(output=output, seconds=seconds,
                  exit=proc.returncode if proc is not None else None,
                  cut_child=bool(status.get("cut")),
                  phase=phase_words(live), stack=stack)
    return status


def held_what(result: dict) -> str:
    """What the output check of the child found, in words. It names columns
    and counts, never a value. A blank text means nothing was found."""
    parts = []
    rows = result.get("held_rows")
    if isinstance(rows, int) and not isinstance(rows, bool) and rows > 0:
        parts.append(f"rows of the data ({rows:,} "
                     + ("row)" if rows == 1 else "rows)"))
    found = result.get("held_values")
    if isinstance(found, list) and found:
        entries = [entry for entry in found if isinstance(entry, dict)]
        count = sum(int(entry.get("values") or 0) for entry in entries
                    if isinstance(entry.get("values"), int))
        names = ", ".join(str(entry.get("column"))[:60] for entry in entries)
        parts.append(f"{count or len(found)} value(s) that fewer than "
                     f"{calc_output_guard.SMALL_CELL} rows have"
                     + (f" (columns {names})" if names else ""))
    elif found:
        parts.append(f"values that fewer than {calc_output_guard.SMALL_CELL} "
                     "rows have")
    return " and ".join(parts)


# --------------------------------------------------------------------------
# the tool
# --------------------------------------------------------------------------

# CHANGED (2026-11-14, any aggregate calculation): the helpers of the code
# and the output check. The text holds no brace, so format() keeps it.
HELPER_DESCRIPTION = (
    "Any aggregate calculation works: counts, weighted counts and shares, "
    "cross-tabs, means, medians, percentiles, recodes, household "
    "aggregates, joins, correlations and regressions with numpy. Helpers "
    "in the code: valid_codes(classification, version, digits) gives the "
    "valid ISIC or ISCO codes of a version; cut_code(values, digits, width) "
    "cuts codes to a level and puts back lost leading zeros; "
    "section_of(codes, version) gives the ISIC section letter; "
    "version_fit(codes) gives the share of rows with a valid code for each "
    "version; crosswalk(table) gives the table isic31_isic4, nace2_isic4 or "
    "isco88_isco08; fold_small(counts) puts each group of fewer than "
    f"{calc_output_guard.SMALL_CELL} rows into one other line. Output that "
    "shows rows of the data, or a value that fewer than "
    f"{calc_output_guard.SMALL_CELL} rows have, is held back until the "
    "person types yes.")
CHAT_DESCRIPTION = (
    "Run a short read-only Python calculation on one dataset and get what it "
    "prints. The code gets df (the codes), labels and varlabels. "
    + HELPER_DESCRIPTION + " Code that writes, deletes, reads another file "
    "or starts a program is flagged and needs a typed yes. It sends what the "
    "code prints to the World Bank gateway.")
FIXED_DESCRIPTION = (
    "Run a short read-only Python calculation on the confirmed assembled "
    "dataset and get what it prints. The code gets df (the codes), labels "
    "and varlabels. Row keys and identifiers hold the numbers 1 to N. "
    + HELPER_DESCRIPTION + " Print counts and summaries, never a row or an identifier. "
    "Code that writes, deletes, reads another file or starts a program is "
    "flagged and {gate}.")
GATES = {True: "needs a typed yes", False: "does not run"}
CODE_PROPERTY = {"type": "string",
                 "description": "Python; the last expression prints"}
COLUMNS_PROPERTY = {"type": "array", "items": {"type": "string"},
                    "description": "load only these columns"}


@dataclass(frozen=True)
class Answer:
    """One call: the text for the model, the status, and the progress key
    (a new calculation that ran with status ok), or None."""

    text: str
    status: str
    key: tuple | None = None


_ASK = object()


class Calculator:
    """run_calculation bound to one root folder.

    ``root`` is the survey folder (or the wba workspace). A chat form takes
    a ``path`` inside it. With ``dataset`` the tool always reads that file
    (the harmonization form): ``verify`` runs before each run and raises
    when the file changed, and the columns of ``mask`` get the numbers 1 to
    N. ``scratch`` is the calculation scratch folder, the only folder a
    calculation can write in; the first run makes it. ``log_dir`` holds
    calc_log.jsonl. ``ask(lines)`` asks the person a typed yes and returns
    True, False, or None for no person. ``show(line)`` prints the dim line
    of each call. ``person`` sets the words of the schema; it defaults to
    whether ``ask`` is given. ``place`` names the root in the panel.
    ``binding`` is the RunBinding of a run with several sessions (run_of):
    its off state holds for each Calculator of the run, and its ``warn``
    shows the WARNING line.
    """

    def __init__(self, root: Path | str, *, scratch: Path | str,
                 log_dir: Path | str, survey_id: str = "",
                 ask: Callable[[list[str]], bool | None] | None = None,
                 show: Callable[[str], None] | None = None,
                 dataset: Path | str | None = None,
                 verify: Callable[[], Any] | None = None,
                 mask: list[str] | tuple[str, ...] = (),
                 person: bool | None = None,
                 place: str = "survey",
                 time_limit: float = TIME_LIMIT_SECONDS,
                 per_turn: int = MAX_PER_TURN,
                 binding: RunBinding | None = None,
                 check_seconds: float | None = None) -> None:
        self.root = Path(root).resolve()
        self.scratch = Path(scratch)
        self.log_dir = Path(log_dir)
        self.survey_id = survey_id or self.root.name
        self.ask = ask
        self.show = show
        self.dataset = Path(dataset) if dataset is not None else None
        self.verify = verify
        self.mask = list(mask)
        self.person = (ask is not None) if person is None else bool(person)
        self.place = place
        self.time_limit = time_limit
        self.per_turn = per_turn
        self.calls = 0
        self.run_id = runlog.new_run_id()
        self.binding = binding
        # True after a run changed files of the root: the tool is off then.
        self._off = False
        # CHANGED (2026-11-14, no hard limit in the card talk): with
        # check_seconds the run has no time limit. Every check_seconds the
        # person gets an update line, and code checks the processor time of
        # the child. The call returns at the result, an error, a stall or
        # Escape. A stalled child waits for action "stop" or new code.
        # None keeps one run per call with time_limit (the wba).
        self.check_seconds = check_seconds
        self._pending: dict | None = None
        self._lock = threading.Lock()

    @property
    def off(self) -> bool:
        """True after a run of this Calculator, or of another Calculator of
        the same RunBinding, changed files of the root."""
        return self._off or (self.binding is not None
                              and self.binding.off)

    @off.setter
    def off(self, value: bool) -> None:
        self._off = bool(value)
        if value and self.binding is not None:
            self.binding.off = True

    # -- the turn --------------------------------------------------------

    def new_turn(self) -> None:
        """A new message of the person: the cap of the turn starts again,
        and a run of the last message ends."""
        self.stop()
        self.calls = 0

    # -- the schema ------------------------------------------------------

    def schema(self) -> dict:
        """The neutral schema: {name, description, input_schema}."""
        if self.dataset is None:
            return {"name": TOOL_NAME, "description": CHAT_DESCRIPTION,
                    "input_schema": {
                        "type": "object",
                        "properties": {"path": {"type": "string"},
                                       "code": dict(CODE_PROPERTY),
                                       "columns": dict(COLUMNS_PROPERTY)},
                        "required": ["path", "code"],
                        "additionalProperties": False}}
        schema = {"name": TOOL_NAME,
                  "description": FIXED_DESCRIPTION.format(
                      gate=GATES[self.person]),
                  "input_schema": {
                      "type": "object",
                      "properties": {"code": dict(CODE_PROPERTY),
                                     "columns": dict(COLUMNS_PROPERTY)},
                      "required": ["code"],
                      "additionalProperties": False}}
        if self.check_seconds is not None:
            # A stop call sends no code.
            schema["input_schema"]["properties"]["action"] = {
                "type": "string", "enum": ["stop"],
                "description": "stop the calculation that stalled"}
            schema["input_schema"]["required"] = []
        return schema

    # -- the calls -------------------------------------------------------

    def __call__(self, path: str | None = None, code: str | None = None,
                 columns: list[str] | None = None) -> str:
        """The registry form: the text for the model."""
        return self.run(path, code, columns).text

    def call(self, arguments: Mapping[str, Any] | None, *, ask: Any = _ASK,
             cancelled: Callable[[], bool] | None = None,
             progress: Callable[[float, str], None] | None = None
             ) -> Answer:
        """The session form: the arguments of the model as one mapping.
        ``progress(seconds, step)`` gets called about once a second while a
        watched run goes on."""
        arguments = arguments if isinstance(arguments, Mapping) else {}
        return self.run(arguments.get("path"), arguments.get("code"),
                        arguments.get("columns"), ask=ask,
                        cancelled=cancelled, action=arguments.get("action"),
                        progress=progress)

    def stop(self, by: str = "person") -> Answer | None:
        """End the run that goes on after its call, if there is one, and
        report it. ``by`` is "person" (Escape, the end of the message) or
        "agent" (action stop)."""
        pending = self._pending
        if pending is None:
            return None
        pending["by"] = by
        pending["stop"].set()
        pending["thread"].join(30)
        return self._finish(pending)

    def _check(self, pending: dict, last: tuple | None) -> tuple:
        """One check of the processor time of the child: (state, sample).
        The state is "idle", "working" or "silent". Silent is no report
        since the last check: a library call can hold the interpreter, and
        then the report thread waits. Silent does not count as idle. A
        child with no report at all is idle: the report thread is its first
        action, so its Python code did not start."""
        sample = pending["live"].get("cpu")
        if sample is None:
            return "idle", last
        count, value, first = sample
        base = last or (1, first)
        if count == base[0]:
            return "silent", base
        return ("idle" if value - base[1] < STALL_CPU_SECONDS
                else "working"), (count, value)

    def _watch(self, pending: dict, progress: Any) -> Answer:
        """Follow the run until it ends or stalls. Every check_seconds the
        person gets an update line. This costs no model request."""
        every = float(self.check_seconds or 0)
        thread = pending["thread"]
        rel = pending["check"][0]["rel"] or "?"
        next_check = pending["started"] + every
        idle, last = 0, None
        try:
            while thread.is_alive():
                thread.join(min(1.0, max(0.05,
                                         next_check - time.monotonic())))
                if not thread.is_alive():
                    break
                seconds = time.monotonic() - pending["started"]
                step = phase_words(pending["live"])
                if progress is not None:
                    try:
                        progress(seconds, step)
                    except Exception:  # noqa: BLE001 - the line is a courtesy
                        pass
                if time.monotonic() < next_check:
                    continue
                next_check += every
                state, last = self._check(pending, last)
                idle = idle + 1 if state == "idle" else 0
                stack = last_stack(pending["live"].get("stack_path"))
                place = stack_place(stack)
                where = f" Place: {place}." if place else ""
                if idle >= STALL_CHECKS:
                    self._say(f"calculation: stalled after {seconds:.0f} s. "
                              f"Last step: {step}.{where} The code used no "
                              f"processor time in {idle} checks. The agent "
                              f"decides.")
                    text, _ = fit(TEXTS["stalled"].format(
                        checks=idle, seconds=seconds, step=step),
                        ("\n" + TEXTS["stack"] + "\n" + stack)
                        if stack else "")
                    return Answer(text, "stalled")
                self._say(f"calculation: running for {seconds:.0f} s, "
                          f"{LANGUAGE} on {rel}. Last step: {step}.{where} "
                          f"{TEXTS['state_' + state]}")
        except BaseException:
            # A Ctrl-C: the run ends and gets its report, then it goes up.
            pending["stop"].set()
            thread.join(30)
            self._finish(pending)
            raise
        return self._finish(pending) or Answer(TEXTS["stopped"], "cancelled")

    def _say(self, line: str) -> None:
        if self.show is not None:
            try:
                self.show(_shown(line))
            except Exception:  # noqa: BLE001 - the line is a courtesy
                pass

    def _finish(self, pending: dict) -> Answer | None:
        """The change check, the report and the release of a run that went
        on after its call. None when another thread finished it first."""
        with self._lock:
            if self._pending is not pending:
                return None
            self._pending = None
        call, target, mode, before, key = pending["check"]
        result = pending["box"].get("result") or {
            "status": "cancelled", "output": "",
            "seconds": round(time.monotonic() - pending["started"], 2),
            "phase": phase_words(pending["live"])}
        if result.get("status") == "cancelled" and pending.get("by") == "agent":
            result["status"] = "stopped"
        try:
            return self._report(key, call,
                                self._checked(target, mode, before, result))
        finally:
            _release(key)

    def run(self, path: Any = None, code: Any = None, columns: Any = None, *,
            ask: Any = _ASK,
            cancelled: Callable[[], bool] | None = None,
            action: Any = None, progress: Any = None) -> Answer:
        """One call, from the turn cap to the record."""
        if self.check_seconds is not None:
            # A stop call does not count against the cap.
            if action == "stop":
                if self._pending is None:
                    return Answer(TEXTS["idle"], "refused")
                return self.stop("agent") or Answer(TEXTS["stopped"],
                                                    "cancelled")
            # A call with code ends a stalled run first.
            self.stop("agent")
        asker = self.ask if ask is _ASK else ask
        code = code if isinstance(code, str) else ""
        # Look for a secret shape before the first refusal. Then no log
        # entry keeps code that holds a secret.
        kind = secret_kind(code)
        call = {"code": code, "columns": None, "flags": [],
                "answer": "not asked", "secret": bool(kind), "target": None,
                "rel": (runlog.within(self.dataset, self.root)
                        if self.dataset is not None
                        else str(path)[:200] if isinstance(path, str)
                        else "")}
        self.calls += 1
        # CHANGED (2026-11-14, the output check asks the person of the call).
        call["asker"] = asker
        if self.off:
            return self._done(call, "off",
                              TEXTS["off"].format(place=self.place))
        if self.calls > self.per_turn:
            return self._done(call, "capped",
                              TEXTS["capped"].format(cap=self.per_turn))
        try:
            target = self._target(path)
        except household_guard.Refused:
            return self._done(call, "refused", household_guard.REFUSAL,
                              answer="refused")
        except row_values_guard.Refused:
            # The path names a file that holds row values (2026-11-12).
            return self._done(call, "refused", row_values_guard.REASON,
                              answer="refused")
        except ValueError as exc:
            return self._done(call, "refused",
                              _refusal(str(exc)),
                              answer="refused")
        call["target"] = target
        call["rel"] = runlog.within(target, self.root) or str(path or "")
        if columns is not None and (
                not isinstance(columns, list) or len(columns) > MAX_COLUMNS
                or not all(isinstance(c, str) and c for c in columns)):
            return self._done(call, "refused", _refusal(
                "The columns must be a list of column names"),
                answer="refused")
        call["columns"] = list(columns) if columns else None
        if not code.strip():
            return self._done(call, "refused", _refusal(
                "The code is empty"), answer="refused")
        if len(code) > MAX_CODE_CHARS:
            return self._done(call, "refused", _refusal(
                f"The code holds more than {MAX_CODE_CHARS:,} characters"),
                answer="refused")
        if not target.is_file():
            return self._done(call, "load_error", TEXTS["load_error"].format(
                error=f"there is no file at {call['rel']}"))
        if target.suffix.lower() not in DATA_SUFFIXES:
            return self._done(call, "load_error", TEXTS["load_error"].format(
                error=f"this tool reads only {', '.join(DATA_SUFFIXES)}"))
        syntax, flags = python_check(code)
        if syntax is not None:
            return self._done(call, "syntax_error",
                              TEXTS["syntax_error"].format(**syntax))
        if kind:
            return self._done(call, "refused",
                              TEXTS["secret"].format(kind=kind),
                              answer="refused")
        call["flags"] = flags
        if flags:
            answer = None
            if asker is not None:
                try:
                    answer = asker(self.panel(call["rel"], code, flags))
                except Exception:  # noqa: BLE001 - no keyboard is no person
                    answer = None
            first = flags[0]
            if answer is None:
                return self._done(call, "refused_no_person",
                                  TEXTS["refused_no_person"].format(
                                      line=first["line"],
                                      reason=first["reason"]),
                                  answer="no person")
            if not answer:
                return self._done(call, "declined", TEXTS["declined"],
                                  answer="no")
            call["answer"] = "yes"
        if self.verify is not None:
            try:
                self.verify()
            except Exception as exc:  # noqa: BLE001 - said to the model
                return self._done(call, "load_error",
                                  TEXTS["load_error"].format(error=str(exc)))
        # The change check: the guard of the child is not a sandbox, so the
        # main program compares the root folder before and after the run.
        self.scratch.mkdir(parents=True, exist_ok=True)
        mode, before = watch_state(self.root, self.scratch, target)
        key = id(call)
        with _LIVE_LOCK:
            _ACTIVE[key] = {"check": (self, call, target, mode, before),
                            "owner": None, "done": threading.Event()}
        started = time.monotonic()
        if self.check_seconds is not None:
            return self._watch(self._start(call, target, mode, before, key,
                                           cancelled), progress)
        try:
            result = run_python(
                target, code, self.scratch, columns=call["columns"],
                read_roots=[str(self.root)] if call["answer"] == "yes" else [],
                mask=self.mask, masked=bool(self.mask), root=self.root,
                time_limit=self.time_limit, cancelled=cancelled)
        except BaseException:
            # A Ctrl-C (or an error) during the run. The check still reads
            # the after state, and a change gets its reply, its log entry
            # and its WARNING, and turns the tool off, before the exception
            # goes up. A failure of the report keeps the first exception.
            try:
                result = self._checked(target, mode, before, {
                    "status": "cancelled", "output": "",
                    "seconds": round(time.monotonic() - started, 2)})
                if result.get("changed"):
                    self._report(key, call, result)
            except Exception:  # noqa: BLE001 - the first exception goes up
                pass
            finally:
                _release(key)
            raise
        try:
            return self._report(key, call,
                                self._checked(target, mode, before, result))
        finally:
            _release(key)

    def _start(self, call: dict, target: Path, mode: str, before: dict,
               key: int, cancelled: Any) -> dict:
        """Start run_python in a thread. The child can go on after this
        call; _finish reports it and releases the change check."""
        stop = threading.Event()
        live: dict = {}
        box: dict = {}

        def ended() -> bool:
            return stop.is_set() or (cancelled is not None and cancelled())

        def work() -> None:
            try:
                box["result"] = run_python(
                    target, call["code"], self.scratch,
                    columns=call["columns"],
                    read_roots=([str(self.root)] if call["answer"] == "yes"
                                else []),
                    mask=self.mask, masked=bool(self.mask), root=self.root,
                    time_limit=None, cancelled=ended, live=live,
                    cpu_every=CPU_REPORT_SECONDS)
            except BaseException as exc:  # noqa: BLE001 - said to the model
                box["result"] = {"status": "error", "output": str(exc),
                                 "seconds": 0.0}

        pending = {"check": (call, target, mode, before, key), "stop": stop,
                   "live": live, "box": box, "started": time.monotonic(),
                   "thread": threading.Thread(target=work, daemon=True)}
        with self._lock:
            self._pending = pending
        pending["thread"].start()
        return pending

    def _report(self, key: int, call: dict, result: dict) -> Answer:
        """The reply and the log entry of a run, after the worker claims
        its change check. When _at_exit claimed the check first, the end of
        the program reports the run, and this writes nothing."""
        entry = _claim(key, "worker")
        if entry is None:
            return Answer(TEXTS["cancelled"], "cancelled")
        entry["answer"] = self._ran(call, result)
        return entry["answer"]

    def _report_at_exit(self, call: dict, target: Path, mode: str,
                        before: dict) -> None:
        """The change check of a run that the end of the program cut
        (_at_exit). A change gets the log entry, the WARNING and the tool
        off, and the WARNING also goes to the error stream, because the
        screen of the run may be gone."""
        result = self._checked(target, mode, before, {
            "status": "cancelled", "output": "", "seconds": 0.0})
        if not result.get("changed"):
            return
        _to_error_stream(self._ran(call, result))

    def _checked(self, target: Path, mode: str, before: dict,
                 result: dict) -> dict:
        """``result`` with the key ``changed`` when the root changed during
        the run. A change turns the tool off."""
        _, after = watch_state(self.root, self.scratch, target, mode)
        changes = watch_changes(self.root, before, after)
        if not changes:
            return result
        self.off = True
        return dict(result, changed=changes)

    def _target(self, path: Any) -> Path:
        if self.dataset is not None:
            return self.dataset
        if not isinstance(path, str) or not path.strip():
            raise ValueError("Give the path of one dataset")
        try:
            return safety.resolve_inside_workspace(self.root, path)
        except ValueError:
            raise ValueError(f"{path} is outside the {self.place} "
                             "folder") from None

    def panel(self, rel: str, code: str, flags: list[dict]) -> list[str]:
        """The lines of the red box of flagged code."""
        scratch = runlog.within(self.scratch, self.root) or self.scratch.name
        lines = [f"RUN a Python calculation on {rel}"]
        lines += ["  " + line for line in code.splitlines()]
        lines.append("The guard flagged:")
        lines += [f"  line {flag['line']}: {flag['reason']}" for flag in flags]
        lines += [f"After a yes, the code can read the files of this "
                  f"{self.place} and write into {scratch}. The guard still "
                  "blocks a write elsewhere, a delete, another program, the "
                  "network and native code."]
        return lines

    def _ran(self, call: dict, result: dict) -> Answer:
        changes = result.get("changed") or []
        if changes:
            return self._changed(call, result, changes)
        status = result.get("status", "error")
        if status == "load_error":
            return self._done(call, "load_error", TEXTS["load_error"].format(
                error=result.get("error") or "unknown"), result=result)
        rows, cols = result.get("rows"), result.get("columns")
        size = (f", {rows:,} rows, {cols:,} columns"
                if isinstance(rows, int) and isinstance(cols, int) else "")
        header = f"{LANGUAGE}, {call['rel']}{size}, {result['seconds']:.1f} s"
        footer = ""
        if status == "error":
            footer = TEXTS["error"]
        elif status == "blocked":
            first = (result.get("blocked") or [{}])[0]
            footer = TEXTS["blocked"].format(
                reason=first.get("reason", "a blocked action"),
                detail=first.get("detail", ""))
        elif status == "timed_out":
            footer = TEXTS["timed_out"].format(limit=round(self.time_limit))
        elif status in ("cancelled", "stopped"):
            footer = TEXTS[status]
        if status in ("timed_out", "cancelled", "stopped") and result.get(
                "phase"):
            footer += TEXTS["step"].format(step=result["phase"])
        body = result.get("output", "")
        if result.get("cut_child"):
            body = body.rstrip("\n") + "\n" + CHILD_CUT_LINE.format(
                printed=int(result.get("printed_chars") or 0),
                cap=CHILD_OUTPUT_CAP)
        # CHANGED (2026-11-14, the output check). A run with no check of its
        # output (time limit, stop, crash, a failed check) has "scanned"
        # False and sends no output. A flagged output goes to the agent only
        # after a typed yes. A status line with no "scanned" field comes
        # from a child that has no check (a test double).
        if result.get("scanned") is False:
            if body.strip():
                body = TEXTS["unchecked"]
                # The main program wrote the first part of an error with no
                # status. The part after the colon is output of the child.
                error = result.get("error")
                if isinstance(error, str) and error.strip():
                    body += "\n" + error.split(":", 1)[0][:200]
        elif result.get("scanned") is True:
            what = held_what(result)
            if what and not self._send_held(call, what):
                text, _ = fit(header, "", TEXTS["held"].format(
                    what=what, limit=calc_output_guard.SMALL_CELL))
                return self._done(call, "held", text, result=result,
                                  answer=call.get("answer", "not asked")
                                  + "; output held", why="output held")
        text, cut = fit(header, body, footer)
        key = None
        if status == "ok":
            key = (TOOL_NAME, hashlib.sha256(call["code"].encode()).hexdigest(),
                   tuple(call["columns"] or ()))
        return self._done(call, status, text, result=result, cut=cut,
                          key=key)

    def _send_held(self, call: dict, what: str) -> bool:
        """True when the person types yes to send a held output."""
        asker = call.get("asker")
        if asker is None:
            return False
        lines = [f"SEND the output of a calculation on {call['rel']} to the "
                 "agent?"]
        lines += ["  " + line for line in call["code"].splitlines()]
        lines += [f"The check of the output found {what}.",
                  "Such a value can point to one person. A yes sends the "
                  "output to the agent through the gateway. Any other answer "
                  "keeps it back."]
        try:
            yes = bool(asker(lines))
        except Exception:  # noqa: BLE001 - no keyboard is no person
            return False
        if yes:
            call["answer"] = call.get("answer", "not asked") + "; output sent"
        return yes

    def _changed(self, call: dict, result: dict, changes: list[str]) -> Answer:
        """The reply of a run that changed files of the root. Code that got
        past the guard can also write the status line of the child, so this
        reply reads no field of that line: only the output, the time and
        the changes, which the main program made."""
        seconds = result.get("seconds")
        seconds = (float(seconds) if isinstance(seconds, (int, float))
                   and not isinstance(seconds, bool) else 0.0)
        body = result.get("output")
        body = body if isinstance(body, str) else ""
        shown = changes[:MAX_CHANGES_SHOWN]
        files = "; ".join(shown) + (
            f"; and {len(changes) - len(shown)} more"
            if len(changes) > len(shown) else "")
        footer = TEXTS["changed"].format(count=len(changes),
                                         place=self.place, files=files)
        text, cut = fit(f"{LANGUAGE}, {call['rel']}, {seconds:.1f} s", body,
                        footer)
        return self._done(call, "changed", text, cut=cut,
                          result={"seconds": seconds, "changed": changes})

    def _done(self, call: dict, status: str, text: str, *,
              answer: str | None = None, result: dict | None = None,
              cut: bool = False, key: tuple | None = None,
              why: str = "") -> Answer:
        result = result or {}
        if answer is not None:
            call["answer"] = answer
        seconds = float(result.get("seconds") or 0.0)
        self._record(call, status, text, result, cut, seconds)
        if self.show is not None:
            try:
                # CHANGED (2026-11-14, the person sees the last step of a
                # run that did not end, and the reason of a refusal)
                step = (str(result.get("phase") or "") if status in (
                    "timed_out", "cancelled", "stopped") else "")
                self.show(screen_line(call["rel"] or "?",
                                      f"{status} ({why})" if why else status,
                                      seconds, call["code"], step))
            except Exception:  # noqa: BLE001 - the line is a courtesy
                pass
        if status == "changed":
            # The WARNING line goes to the screen of the run when the run
            # bound one (the find and the fill have no show), else to show.
            warn = (self.binding.warn if self.binding is not None
                    and self.binding.warn is not None else self.show)
            if warn is not None:
                try:
                    warn(_shown(text.splitlines()[-1]))
                except Exception:  # noqa: BLE001 - the reply and log keep it
                    pass
        return Answer(text, status, key)

    def _record(self, call: dict, status: str, text: str, result: dict,
                cut: bool, seconds: float) -> None:
        target = call.get("target")
        size = mtime = None
        if isinstance(target, Path):
            try:
                info = target.stat()
                size, mtime = info.st_size, round(info.st_mtime, 3)
            except OSError:
                pass
        code = call["code"]
        fields = {
            "language": LANGUAGE, "path": call["rel"] or None,
            "size": size, "mtime": mtime, "columns": call["columns"],
            "code": None if call["secret"] else code,
            "code_sha256": hashlib.sha256(code.encode()).hexdigest(),
            "flags": [f"line {f['line']}: {f['reason']}"
                      for f in call["flags"]] or None,
            "answer": call["answer"], "status": status,
            "blocked": [b.get("reason") for b in result.get("blocked") or []]
            or None,
            "output_sha256": hashlib.sha256(text.encode()).hexdigest(),
            "printed_chars": result.get("printed_chars"), "cut": cut,
            "seconds": seconds,
            "changed": (result.get("changed") or [])[:50] or None,
            "phase": result.get("phase"),
            "stack": result.get("stack") or None,
        }
        runlog.RunLog(self.log_dir, "calc", self.survey_id,
                      run_id=self.run_id).record(
            "calculation", outcome=OUTCOMES.get(status, "failed"), **fields)
