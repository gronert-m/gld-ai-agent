"""run_calculation: a short read-only Python calculation on one dataset.

The agent writes the code. The tool checks it, runs it in a child process
(calc_child.py), and gives back what it prints, at most 6,000 UTF-8 bytes.
A run with no check interval ends after 360 seconds. A run with a check
interval (``check_seconds``) has no time limit: the person gets a line at
each check, and a stalled run waits for stop_calculation. The owner,
2026-10-07: "We need that for sure and maybe we should prioritize that
before the others".

The rule of flagged code (``flagged``):

* Code that only reads runs with no question. One dim screen line names
  each run.
* With ``flagged`` "run", code with a calculation flag (a write, a read of
  another file, another program, the network or native code) also runs
  with no question, and the root folder is a read root of each run. The
  log keeps the answer "not asked". The owner, 2026-11-15: "Calculations
  should just run". The data, doc, prep and plan chats of the survey use
  this rule (readiness_chat).
* With ``flagged`` "ask" (the default), such code asks for a typed yes when
  a person is at the keyboard (``ask``). With no person (``ask`` is None,
  or the ask gives None), it does not run, and the answer names the flag.
  After a yes the root folder is a read root of the run.
* In both forms the code writes only into the calculation scratch folder.
  The audit hook of the child blocks every other write, a delete, a read
  outside the root folder, the household list, a file of approved values,
  another program, the network and native code. The helper read_data(path)
  of the code loads another data file of the root folder through the same
  hook.

Each call writes one line into the calculation log (calc_log.jsonl and
calc_log.md, runlog kind "calc"), refusals included. The log keeps the code
and a checksum of the reply, never the output.

The calculation process stays open (run_python, the open processes). It
loads the data one time from a local copy of the data file (calc_local),
and each later call on the same dataset and mask runs in it. Each run gets
its own copy of the frame. The copy and the processes end with the program
(close_processes). A watched run whose code did not start yet is loading,
not stalled. A run that ended after its stalled answer gives its result at
the next call of stop_calculation or run_calculation.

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
import itertools
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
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
import calc_helpers  # noqa: E402
import calc_local  # noqa: E402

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
    # Added (2026-11-20, read_data): the helper reads another file of the
    # root folder, so it is a flag like read_csv.
    "read_data": "read_data reads another data file",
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
                "Last step: {step}. It waits for you. Call stop_calculation "
                "to end it, or call run_calculation with new code. New code "
                "ends it first."),
    "stopped": "The agent stopped the calculation. The run stopped there.",
    "idle": "No calculation runs now. Nothing to stop.",
    "stack": ("The last stack dump of the calculation process (code places "
              "only):"),
    "state_working": "The code is working.",
    "state_idle": "The code used no processor time since the last check.",
    "state_silent": ("The code gave no report since the last check. A "
                     "library call can hold it."),
    # Added (2026-11-20, a load is not a stall): the line of a run whose
    # code did not start yet.
    "state_loading": "The data is loading.",
    # Added (2026-11-20, a finished result is never dropped): the first
    # line of a result that ended after the stalled answer.
    "ended_before_stop": ("The calculation ended before the stop. This is "
                          "its result."),
    "ended_itself": ("The calculation that stalled ended by itself. This "
                     "is its result. Your new code did not run. Send it "
                     "again if you still need it."),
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
}
# Added (2026-11-19, a .dta that is not UTF-8): the dim line of a dataset
# that the child read with a fallback encoding (calc_child.read_stata). It
# shows one time for each dataset in a program (_ENCODING_SHOWN).
ENCODING_LINE = ("calculation: {path} is not in UTF-8. The tool read its "
                 "text as {encoding}. A label can show a wrong character.")
_ENCODING_SHOWN: set[str] = set()
# INVENTED limit: the files of read_data with a fallback encoding that one
# result names at most (calc_child.READ_ENCODINGS_KEPT has the same value).
READ_ENCODINGS_KEPT = 10
# The run log outcome of each status.
OUTCOMES = {"ok": "done", "declined": "declined", "blocked": "blocked",
            "refused": "skipped", "refused_no_person": "skipped",
            "syntax_error": "skipped", "capped": "skipped",
            "off": "skipped"}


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
    # The open processes end, and the local copies go.
    close_processes()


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
    # CHANGED (2026-11-14, card text is never cut): the line shows the
    # first code line whole. It showed only its first 80 characters.
    return _shown(f"calculation: {LANGUAGE} on {rel}, {status}, "
                  f"{seconds:.1f} s{last}: {first}")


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


# The form of an encoding name in a step line: a short name, no data value.
_ENCODING_NAME = re.compile(r"[A-Za-z0-9_-]{1,20}")


def _encoding_of(result: Mapping[str, Any]) -> str | None:
    """The encoding name of a run result, or None. Code can write its own
    status line, so only a short name stays."""
    value = result.get("encoding")
    return value if isinstance(value, str) and _ENCODING_NAME.fullmatch(
        value) else None


def _phase_info(line: bytes) -> dict | None:
    """One CALC_PHASE line as {phase, seconds, rows, columns, read,
    encoding}, or None. Code can write such a line too, so only names and
    numbers stay. The encoding is a short name such as cp1252."""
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
    encoding = info.get("encoding")
    if isinstance(encoding, str) and _ENCODING_NAME.fullmatch(encoding):
        kept["encoding"] = encoding
    return kept


def phase_words(live: Mapping[str, Any] | None) -> str:
    """The last step of a child in words, for example "data loaded (5 rows,
    0.4 s), calculation started"."""
    last = (live or {}).get("phase") or {}
    name = last.get("phase")
    if name is None:
        # CHANGED (2026-11-20, the local copy): a new process starts after
        # the copy of the data file.
        return ("copying the data" if (live or {}).get("copying")
                else "no step yet")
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


# --------------------------------------------------------------------------
# the open processes
# --------------------------------------------------------------------------

# CHANGED (2026-11-20, one process for each dataset): a calculation process
# stays open. It imports the libraries and loads the data one time, and each
# later calculation on the same dataset and mask runs in it. Before, each
# call started a new process, and on a laptop the imports alone took about
# 6 s. The data file is copied one time to a local folder (calc_local), and
# the process loads the copy.
#
# The key of a process is the program of the child, the real path of the
# dataset, the mask columns, the masked flag and the two report intervals.
# So two card talks of one run share one process, and a masked mount never
# shares a frame with a mount that is not masked.
#
# INVENTED limit: at most this many processes stay open. The one that was
# used least recently ends first. A process that runs a job never ends for
# the limit; the pool trims itself when the job is done.
MAX_PROCESSES = 2
# The base folder of the local copies. None is the temporary folder of the
# account (calc_local.base_folder). A test sets its own folder.
LOCAL_BASE: Path | None = None
# The job file of a process, in the folder of that process. The child
# deletes it when it reads it, so one name serves each job in turn.
JOB_NAME = "job.json"

_POOL_LOCK = threading.RLock()
# The open processes, the one used least recently first.
_POOL: list["_Process"] = []
# One local copy session for each root folder of this program.
_SESSIONS: dict[str, calc_local.Session] = {}
_SWEPT = False
_NUMBER = itertools.count(1)


class _Job:
    """The output, the error lines and the state of one job of a process.

    The child writes the end line "CALC_END <token>" on stdout after the
    output of the job, and then its status line on stderr. The output of
    the job is what comes before the end line, so the output of one job
    never holds a part of another job."""

    def __init__(self, token: str, live: dict) -> None:
        self.marker = f"CALC_END {token}\n".encode("ascii")
        self.live = live
        self.out = bytearray()
        self.err = bytearray()
        self.carry = b""
        self.ended = threading.Event()
        self.ready = threading.Event()
        self.wake = threading.Event()

    def _keep(self, data: bytes) -> None:
        if len(self.out) < STDOUT_CAP_BYTES:
            self.out.extend(data[: STDOUT_CAP_BYTES - len(self.out)])

    def feed(self, chunk: bytes) -> None:
        """A part of stdout. The end line can come in two parts, so the
        last bytes wait in ``carry`` until the next part shows what they
        are."""
        if self.ended.is_set():
            return
        window = self.carry + chunk
        at = window.find(self.marker)
        if at >= 0:
            self._keep(window[:at])
            self.carry = b""
            self.ended.set()
            self.wake.set()
            return
        hold = len(self.marker) - 1
        if len(window) > hold:
            self._keep(window[:-hold])
            self.carry = window[-hold:]
        else:
            self.carry = window

    def flush(self) -> None:
        """The process ended with no end line: the bytes that wait are
        output too."""
        if not self.ended.is_set() and self.carry:
            self._keep(self.carry)
            self.carry = b""

    def line(self, line: bytes) -> None:
        """One line of stderr: the step lines, the processor reports and
        the status line of the child."""
        live = self.live
        if line.startswith(b"CALC_CPU "):
            # A report of the processor seconds. It stays out of the sink,
            # so a long run cannot fill the sink before the status line.
            try:
                value = float(line[len(b"CALC_CPU "):])
            except ValueError:
                return
            count, _, first = live.get("cpu") or (0, value, value)
            live["cpu"] = (count + 1, value, first)
            return
        if len(self.err) < STDERR_CAP_BYTES:
            self.err.extend(line[: STDERR_CAP_BYTES - len(self.err)])
        if line.startswith(b"CALC_PHASE "):
            info = _phase_info(line)
            if info is not None:
                live["phase"] = info
                live.setdefault("phases", []).append(info)
                if info["phase"] == "loaded":
                    live["loaded"] = info
        elif line.startswith(b"CALC_STATUS "):
            self.ready.set()
            self.wake.set()


class _Process:
    """One open calculation process and the folder of its files."""

    def __init__(self, key: tuple, folder: Path, source: Path,
                 load_path: Path, state: tuple | None) -> None:
        self.key = key
        self.folder = folder
        self.job_path = folder / JOB_NAME
        self.stack_path = folder / (Path(JOB_NAME).stem + "_stack.txt")
        self.source = source
        self.load_path = load_path
        self.state = state
        self.proc: subprocess.Popen | None = None
        self.busy = True
        self.current: _Job | None = None
        self.lock = threading.Lock()
        self.readers: list[threading.Thread] = []

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def job(self) -> _Job | None:
        with self.lock:
            return self.current

    def send(self, job: dict, record: _Job) -> None:
        """Write the job file. The rename makes the file whole at once, so
        the child never reads a part of it."""
        with self.lock:
            self.current = record
        part = self.job_path.with_name(JOB_NAME + ".part")
        with open(part, "w", encoding="utf-8") as handle:
            json.dump(job, handle)
        os.replace(part, self.job_path)

    def start(self, report: float, dump: float) -> None:
        kwargs: dict[str, Any] = {}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess,
                                              "CREATE_NEW_PROCESS_GROUP", 0)
        else:
            kwargs["start_new_session"] = True
        # The child gets no stdin pipe. When a signal ends this program
        # with no clean-up, the child sees that its parent is gone and ends
        # itself (calc_child.own_end).
        self.proc = subprocess.Popen(
            [sys.executable, "-B", str(CHILD), str(self.job_path),
             str(float(report)), str(float(dump))],
            cwd=str(self.folder), env=_child_env(),
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, **kwargs)
        self.readers = [
            threading.Thread(target=self._pump_out, daemon=True),
            threading.Thread(target=self._pump_err, daemon=True)]
        for reader in self.readers:
            reader.start()

    def _pump_out(self) -> None:
        # CHANGED (2026-11-14, read as the output comes): read1 gives what
        # the pipe holds now.
        stream = self.proc.stdout
        read = getattr(stream, "read1", stream.read)
        while True:
            chunk = read(65536)
            if not chunk:
                break
            record = self.job()
            if record is not None:
                record.feed(chunk)
        record = self.job()
        if record is not None:
            record.flush()
            record.wake.set()

    def _pump_err(self) -> None:
        stream = self.proc.stderr
        while True:
            line = stream.readline(65536)
            if not line:
                break
            record = self.job()
            if record is not None:
                record.line(line)
        record = self.job()
        if record is not None:
            record.wake.set()


def _real(path: Path | str) -> str:
    return os.path.normcase(os.path.realpath(str(path)))


def _source_state(path: Path) -> tuple | None:
    """The size and the modification time of the source file, or None."""
    try:
        info = os.stat(path)
    except OSError:
        return None
    return info.st_size, info.st_mtime_ns


def _session_for(folder: Path) -> calc_local.Session:
    """The copy session of a root folder. The pool lock is held."""
    key = _real(folder)
    session = _SESSIONS.get(key)
    if session is None:
        session = calc_local.Session(Path(folder).name or "survey",
                                     root=folder, base=LOCAL_BASE)
        _SESSIONS[key] = session
    return session


def _end(process: _Process) -> None:
    """End a process tree, take it out of the pool and delete its folder.
    A second call does nothing more."""
    with _POOL_LOCK:
        if process in _POOL:
            _POOL.remove(process)
    proc = process.proc
    if proc is not None:
        _kill_tree(proc)
        with _LIVE_LOCK:
            _LIVE_PROCS.discard(proc)
        try:
            proc.wait(timeout=10)
        except Exception:  # noqa: BLE001
            pass
        for reader in process.readers:
            reader.join(timeout=5)
        for stream in (proc.stdout, proc.stderr):
            try:
                stream.close()
            except Exception:  # noqa: BLE001
                pass
    shutil.rmtree(process.folder, ignore_errors=True)


def _trim() -> list[_Process]:
    """The idle processes above MAX_PROCESSES, the one used least recently
    first. They leave the pool here. The pool lock is held."""
    ending = []
    idle = [process for process in _POOL if not process.busy]
    while len(_POOL) > MAX_PROCESSES and idle:
        process = idle.pop(0)
        process.busy = True
        _POOL.remove(process)
        ending.append(process)
    return ending


def _acquire(key: tuple, source: Path, root: Path, live: dict) -> _Process:
    """An idle open process of the key, or a new one that is not started.

    An open process whose source file changed since its load ends, and the
    new process loads a new copy."""
    global _SWEPT
    state = _source_state(source)
    stale: list[_Process] = []
    with _POOL_LOCK:
        if not _SWEPT:
            # A copy that a crash left behind goes at the first calculation
            # of the program.
            _SWEPT = True
            calc_local.sweep(LOCAL_BASE)
        for process in list(_POOL):
            if process.key != key or process.busy:
                continue
            if state is not None and process.state == state \
                    and process.alive():
                process.busy = True
                _POOL.remove(process)
                _POOL.append(process)
                return process
            process.busy = True
            _POOL.remove(process)
            stale.append(process)
        session = _session_for(root)
    for process in stale:
        _end(process)
    live["copying"] = True
    copy = session.copy_of(source)
    folder = session.work_folder(f"process-{next(_NUMBER)}")
    if folder is None:
        folder = Path(tempfile.mkdtemp(prefix="gld-calc-"))
    process = _Process(key, folder, source, copy or source, state)
    with _POOL_LOCK:
        _POOL.append(process)
        ending = _trim()
    for old in ending:
        _end(old)
    return process


def _give_back(process: _Process) -> None:
    """A job is done and the process is well: it waits for the next job."""
    with process.lock:
        process.current = None
    with _POOL_LOCK:
        process.busy = False
        ending = _trim()
    for old in ending:
        _end(old)


def close_processes() -> None:
    """End each open calculation process and delete the local copies of
    this program. The end of the program calls it (_at_exit). A later call
    of run_python starts a new process."""
    with _POOL_LOCK:
        processes = list(_POOL)
        _POOL.clear()
        sessions = list(_SESSIONS.values())
        _SESSIONS.clear()
    for process in processes:
        _end(process)
    for session in sessions:
        try:
            session.close()
        except Exception:  # noqa: BLE001 - the program ends anyway
            pass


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
    """Run the code in the open process of the dataset and return what
    happened.

    The keys: status (ok, error, blocked, timed_out, cancelled or
    load_error), output, rows, columns, blocked, printed_chars, cut_child,
    error, seconds, exit and phase (the last step in words). exit is None
    while the process stays open. The first call of a dataset copies the
    file and starts the process. A ``finally`` ends the process tree on any
    exception, a Ctrl-C included. A timeout, ``cancelled`` and a process
    that ends with no status end the process too, and the next call starts
    a new one. ``live`` gets the output so far ("out") and the last step
    ("phase") while the job runs. The run ends at most READY_GRACE_SECONDS
    after the status line of the child. With ``time_limit`` None the run
    has no time limit. ``live["cpu"]`` holds (the number of processor
    reports of this job, the last value, the first value). ``cpu_every``
    sets the report interval of a new process.
    """
    live = {} if live is None else live
    scratch = Path(scratch)
    scratch.mkdir(parents=True, exist_ok=True)
    source = Path(dataset)
    report = float(cpu_every) if cpu_every else float(CPU_REPORT_SECONDS)
    dump = float(STACK_DUMP_SECONDS)
    key = (str(CHILD), _real(source), tuple(mask or ()), bool(masked),
           report, dump)
    token = secrets.token_hex(16)
    job = {"code": code, "columns": columns or None,
           "scratch": str(scratch), "read_roots": list(read_roots or []),
           "root": str(root or ""), "output_cap": CHILD_OUTPUT_CAP,
           "child_limit": (None if time_limit is None
                           else time_limit + CHILD_GRACE_SECONDS),
           "token": token}
    record = _Job(token, live)
    live["out"] = record.out
    ready_at = None
    outcome = "done"
    clean = False
    process: _Process | None = None
    stack = ""
    started = time.monotonic()
    try:
        process = _acquire(key, source,
                           Path(root) if root else source.parent, live)
        live["stack_path"] = process.stack_path
        if process.proc is None:
            # CHANGED (2026-11-19, a frozen start on Windows): the child
            # watches this process by its id. It got a stdin pipe before,
            # and its pending read of the pipe froze it in an import.
            job.update(dataset=str(process.load_path), source=str(source),
                       mask=list(mask or []), masked=bool(masked),
                       readiness=str(READINESS), parent_pid=os.getpid(),
                       serve=True)
            process.send(job, record)
            process.start(report, dump)
        else:
            process.send(job, record)
        proc = process.proc
        with _LIVE_LOCK:
            _LIVE_PROCS.add(proc)
        deadline = None if time_limit is None else started + time_limit
        while True:
            if record.ended.is_set() and record.ready.is_set():
                clean = True
                break
            if proc.poll() is not None:
                for reader in process.readers:
                    reader.join(timeout=5)
                break
            if cancelled is not None and cancelled():
                outcome = "cancelled"
                break
            if record.ready.is_set():
                # The result is ready. A child that does not write its end
                # line soon after ends in the finally below.
                ready_at = ready_at or time.monotonic()
                if time.monotonic() - ready_at >= READY_GRACE_SECONDS:
                    break
            elif deadline is not None and time.monotonic() >= deadline:
                outcome = "timed_out"
                break
            record.wake.wait(POLL_SECONDS)
            record.wake.clear()
    finally:
        if process is not None:
            stack = last_stack(process.stack_path)
            if process.proc is not None:
                with _LIVE_LOCK:
                    _LIVE_PROCS.discard(process.proc)
            if clean and process.alive():
                _give_back(process)
            else:
                _end(process)
    record.flush()
    seconds = round(time.monotonic() - started, 2)
    proc = process.proc if process is not None else None
    status: dict = {}
    for line in record.err.decode("utf-8", "replace").splitlines():
        if line.startswith("CALC_STATUS "):
            try:
                status = json.loads(line[len("CALC_STATUS "):])
            except ValueError:
                status = {}
            # Code can write its own status line. A line that is not an
            # object counts as no status.
            if not isinstance(status, dict):
                status = {}
    output = record.out.decode("utf-8", "replace")
    if outcome != "done":
        status = {"status": outcome, "printed_chars": len(output),
                  "rows": status.get("rows"), "columns": status.get("columns")}
    elif not status:
        tail = record.err.decode("utf-8", "replace").strip()[-300:]
        status = {"status": "error", "printed_chars": len(output),
                  "error": (f"the calculation process ended with no status "
                            f"(exit {proc.returncode if proc else '?'})"
                            + (f": {tail}" if tail else ""))}
        output = (output + "\n" + status["error"]).strip("\n")
    # A run that did not end keeps the encoding of its load step.
    loaded = live.get("loaded") or {}
    if "encoding" not in status and loaded.get("encoding"):
        status["encoding"] = loaded["encoding"]
    status.update(output=output, seconds=seconds,
                  exit=proc.returncode if proc is not None else None,
                  cut_child=bool(status.get("cut")),
                  phase=phase_words(live), stack=stack)
    return status


# --------------------------------------------------------------------------
# the tool
# --------------------------------------------------------------------------

# CHANGED (2026-11-14, any aggregate calculation): the helpers of the code.
# The text holds no brace, so format() keeps it.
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
    f"{calc_helpers.SMALL_CELL} rows into one other line.")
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
# Added (2026-11-20, flagged code runs): the rule of the form "run". The
# text holds the place of the root, so it is formatted with place.
RUN_RULE = (
    "Code that writes, deletes or reads another file runs at once, with no "
    "question. read_data(path, columns=None) loads another data file of "
    "the {place} by its path inside the {place} and gives a frame of the "
    "codes. A write lands only in the scratch folder. The guard still "
    "blocks a write or a delete outside the scratch folder, a read outside "
    "the {place}, the household list, a file of approved values, another "
    "program, the network and native code.")
CHAT_RUN_DESCRIPTION = (
    "Run a short read-only Python calculation on one dataset and get what it "
    "prints. The code gets df (the codes), labels and varlabels. "
    + HELPER_DESCRIPTION + " " + RUN_RULE + " It sends what the code prints "
    "to the World Bank gateway.")
FIXED_RUN_DESCRIPTION = (
    "Run a short read-only Python calculation on the confirmed assembled "
    "dataset and get what it prints. The code gets df (the codes), labels "
    "and varlabels. Row keys and identifiers hold the numbers 1 to N. "
    + HELPER_DESCRIPTION + " Print counts and summaries, never a row or an "
    "identifier. " + RUN_RULE)
# The last sentence of the form "run" in a masked mount.
MASKED_NOTE = " The code cannot read the confirmed dataset again."
# The two forms of the option flagged of a Calculator.
FLAGGED_FORMS = ("ask", "run")
CODE_PROPERTY = {"type": "string",
                 "description": "Python; the last expression prints"}
COLUMNS_PROPERTY = {"type": "array", "items": {"type": "string"},
                    "description": "load only these columns"}
# CHANGED (2026-11-18, the stop tool): a stalled run of the talk mode stops
# with its own tool. The schema of run_calculation has no action property,
# and code is required again. With action in that schema, a call with code
# and action "stop" ran no code.
STOP_TOOL_NAME = "stop_calculation"
STOP_DESCRIPTION = ("Stop the run_calculation run that stalled. It takes no "
                    "input. Use it only after a run_calculation answer with "
                    "status stalled.")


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
    shows the WARNING line. ``flagged`` is "ask" (the default) or "run".
    With "run", flagged code runs with no question and ``ask`` is never
    called. The root folder is then a read root of each run, and the log
    keeps the answer "not asked". A masked mount takes "run" too: the
    guard still refuses a read of the dataset and of its local copy.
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
                 check_seconds: float | None = None,
                 flagged: str = "ask") -> None:
        if flagged not in FLAGGED_FORMS:
            raise ValueError(f"flagged must be one of {FLAGGED_FORMS}, not "
                             f"{flagged!r}")
        self.flagged = flagged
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
        # Escape. A stalled child waits for stop_calculation (stop_call) or
        # new code.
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
        run = self.flagged == "run"
        if self.dataset is None:
            description = (CHAT_RUN_DESCRIPTION.format(place=self.place)
                           if run else CHAT_DESCRIPTION)
            return {"name": TOOL_NAME, "description": description,
                    "input_schema": {
                        "type": "object",
                        "properties": {"path": {"type": "string"},
                                       "code": dict(CODE_PROPERTY),
                                       "columns": dict(COLUMNS_PROPERTY)},
                        "required": ["path", "code"],
                        "additionalProperties": False}}
        if run:
            description = FIXED_RUN_DESCRIPTION.format(place=self.place) + (
                MASKED_NOTE if self.mask else "")
        else:
            description = FIXED_DESCRIPTION.format(gate=GATES[self.person])
        schema = {"name": TOOL_NAME,
                  "description": description,
                  "input_schema": {
                      "type": "object",
                      "properties": {"code": dict(CODE_PROPERTY),
                                     "columns": dict(COLUMNS_PROPERTY)},
                      "required": ["code"],
                      "additionalProperties": False}}
        return schema

    def stop_schema(self) -> dict | None:
        """The schema of stop_calculation in the talk mode, else None. A
        chat form with no fixed dataset gets it too, because a run of a
        chat can stall as well."""
        if self.check_seconds is None:
            return None
        return {"name": STOP_TOOL_NAME, "description": STOP_DESCRIPTION,
                "input_schema": {"type": "object", "properties": {},
                                 "additionalProperties": False}}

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
                        cancelled=cancelled, progress=progress)

    def stop_call(self) -> Answer:
        """The call of stop_calculation. It does not count against the
        cap of the turn. A run that ended by itself after its stalled
        answer gives its result, after one line that says so."""
        pending = self._pending
        if pending is None:
            return Answer(TEXTS["idle"], "refused")
        answer = self.stop("agent")
        if answer is None:
            return Answer(TEXTS["stopped"], "cancelled")
        return self._lead(pending, answer, "ended_before_stop")

    @staticmethod
    def _lead(pending: dict, answer: Answer, text: str) -> Answer:
        """``answer`` with the line ``text`` first when its run ended by
        itself, else ``answer``."""
        if not pending.get("ended_itself"):
            return answer
        return Answer(TEXTS[text] + "\n" + answer.text, answer.status,
                      answer.key)

    def stop(self, by: str = "person") -> Answer | None:
        """End the run that goes on after its call, if there is one, and
        report it. ``by`` is "person" (Escape, the end of the message) or
        "agent" (stop_calculation)."""
        pending = self._pending
        if pending is None:
            return None
        pending["by"] = by
        pending["stop"].set()
        pending["thread"].join(30)
        return self._finish(pending)

    def _check(self, pending: dict, last: tuple | None) -> tuple:
        """One check of the processor time of the child: (state, sample).
        The state is "loading", "idle", "working" or "silent". Loading is a
        run whose code did not start yet (no step "armed" in this job): the
        imports and the load of the data are not a stall. Silent is no
        report since the last check: a library call can hold the
        interpreter, and then the report thread waits. Neither counts as
        idle. A run with no report at all after its code started is
        idle."""
        phases = pending["live"].get("phases") or []
        if not any(item.get("phase") == "armed" for item in phases):
            return "loading", last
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
        # A stop gives the status cancelled only. Any other status is a run
        # that ended by itself, and its result counts as it is.
        pending["ended_itself"] = result.get("status") != "cancelled"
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
            progress: Any = None) -> Answer:
        """One call, from the turn cap to the record."""
        if self.check_seconds is not None:
            # A call with code ends a stalled run first. CHANGED
            # (2026-11-20, a finished result is never dropped): a stalled
            # run that ended by itself gives its result, and the new code
            # does not run.
            pending = self._pending
            previous = self.stop("agent")
            if previous is not None and pending is not None \
                    and pending.get("ended_itself"):
                return self._lead(pending, previous, "ended_itself")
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
        # CHANGED (2026-11-20, flagged code runs): with "run" the code runs
        # with no question, and the log keeps the answer "not asked". The
        # owner, 2026-11-16: "rc25 should change all involving calculation,
        # so thats for all chats!!"
        if flags and self.flagged != "run":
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
                read_roots=self._read_roots(call),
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

    def _read_roots(self, call: dict) -> list[str]:
        """The read roots of one run: the root folder with "run", or after
        a typed yes, else none."""
        if self.flagged == "run" or call["answer"] == "yes":
            return [str(self.root)]
        return []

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
                    read_roots=self._read_roots(call),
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

    def _encoding_line(self, call: dict, result: dict) -> None:
        """The dim line of a dataset that is not UTF-8, one time for each
        dataset in a program. A Calculator with no screen shows nothing,
        and a later one with a screen still shows the line."""
        encoding = _encoding_of(result)
        target = call.get("target")
        if encoding in (None, "default") or self.show is None \
                or not isinstance(target, Path):
            return
        self._encoding_once(target, call["rel"] or target.name, encoding)

    def _encoding_once(self, target: Path, rel: str, encoding: str) -> None:
        key = os.path.normcase(str(target.resolve()))
        with _LIVE_LOCK:
            if key in _ENCODING_SHOWN:
                return
            _ENCODING_SHOWN.add(key)
        self._say(ENCODING_LINE.format(path=rel, encoding=encoding))

    def _read_encodings(self, result: Mapping[str, Any]) -> list[list[str]]:
        """The files that read_data read with a fallback encoding, as
        [path inside the root, encoding]. Code can write its own status
        line, so only a short encoding name and a path inside the root
        stay."""
        kept: list[list[str]] = []
        items = result.get("read_encodings")
        for item in items if isinstance(items, list) else []:
            if not (isinstance(item, list) and len(item) == 2
                    and all(isinstance(part, str) for part in item)):
                continue
            rel, encoding = item
            if encoding == "default" or not _ENCODING_NAME.fullmatch(
                    encoding) or len(rel) > 200:
                continue
            try:
                safety.resolve_inside_workspace(self.root, rel)
            except Exception:  # noqa: BLE001 - a path outside, or refused
                continue
            kept.append([rel, encoding])
            if len(kept) >= READ_ENCODINGS_KEPT:
                break
        return kept

    def _read_encoding_lines(self, result: Mapping[str, Any]) -> None:
        """The dim line of each file that read_data read with a fallback
        encoding, one time for each file in a program."""
        if self.show is None:
            return
        for rel, encoding in self._read_encodings(result):
            self._encoding_once(self.root / rel, rel, encoding)

    def _ran(self, call: dict, result: dict) -> Answer:
        changes = result.get("changed") or []
        if changes:
            return self._changed(call, result, changes)
        self._encoding_line(call, result)
        self._read_encoding_lines(result)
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
        text, cut = fit(header, body, footer)
        key = None
        if status == "ok":
            key = (TOOL_NAME, hashlib.sha256(call["code"].encode()).hexdigest(),
                   tuple(call["columns"] or ()))
        return self._done(call, status, text, result=result, cut=cut,
                          key=key)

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
            "encoding": _encoding_of(result),
            "read_encodings": self._read_encodings(result) or None,
        }
        runlog.RunLog(self.log_dir, "calc", self.survey_id,
                      run_id=self.run_id).record(
            "calculation", outcome=OUTCOMES.get(status, "failed"), **fields)
