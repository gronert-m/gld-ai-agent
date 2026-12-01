#!/usr/bin/env python3
"""Run requested pipeline commands on THIS machine, through git.

    python3 watch_and_run.py            one tick: pull, run, push
    python3 watch_and_run.py --status-only
                                        push status.json and the machine
                                        log; keep the console, the
                                        reports, and watcher.log local

Meant to be called every few minutes by the operating system's own
scheduler (Windows Task Scheduler, or cron). Each tick:

  1. Recover saved results, then git pull. New requests arrive as
     files under runs/requests/.
  2. For each request with no result yet: run the named command on the
     named survey, with NO keyboard attached. Every consent question in
     the pipeline treats no answer as no. Requests can explicitly
     record consent for the allowed billable steps.
  3. Save console output continuously and publish progress snapshots.
     After each request, write what happened under runs/results/<id>/: the full console
     output, a small status file, copies of the run logs and key
     reports, the watcher's own lines for that request (watcher.log),
     and a one-page brief.md summary (see digest.py).
     Commit and push, so the requesting machine can pull and read
     the trace.
  4. Rewrite runs/.last_tick.txt: the time and what the tick did,
     including a crash. The file stays local, never pushed. It is the
     robot's proof of life; a glance at it answers "is the watcher
     alive?". A tick that leaves because another tick still holds the
     lock does not touch the file; the running tick owns it.

The watcher's own output also goes into logs. Every line it prints
and every line git prints goes into runs/watcher.log, with a time
stamp. That file stays on this machine. The lines of ticks that did
something go into runs/watcher/<machine>.log, which is committed and
pushed. Thus the requesting machine can read why a request never
arrived. A quiet tick (a clean pull and nothing to run) is not copied.
Under --status-only the tick still pushes the machine log. That log
holds the request ids and the refusal texts, which can name a survey
path.

Only the commands on the allowlist run, with their own launchers; a
request never carries a program of its own. --no-chat is always added
for the two pipeline commands: a chat with no keyboard is a hang.

Windows Task Scheduler setup (run once; spell the repo path out in
full, and keep the repo at a path WITHOUT spaces, because %CD% does
not expand in PowerShell and a spaced path breaks schtasks quoting):

  schtasks /Create /TN "GLD watcher" /SC MINUTE /MO 5
    /TR "cmd /c cd /d C:\\path\\to\\gld-ai-agent && python Codes\\remote\\watch_and_run.py"

To change the interval later from the Mac, send the maintenance
command set-watch-interval, for example with --arg=--minutes=1.
It changes the task in place and reads it back to prove the change.
After installing GLD diagnostics, setup-quiet-tasks changes both task
actions to run in the background while preserving their schedules.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import time
import platform
import shutil
import subprocess
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit, urlunsplit

from console_capture import run_capture
from result_delivery import commit_saved_results, push_pending_commits
from run_progress import is_active, now_iso, process_alive, update_status, write_status

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "Codes" / "readiness"))
from short_paths import short_output_path
REQUESTS = REPO / "runs" / "requests"
RESULTS = REPO / "runs" / "results"
LOCK = REPO / "runs" / ".watcher.lock"
HEARTBEAT = REPO / "runs" / ".last_tick.txt"
RUN_TIMEOUT_SECONDS = 2 * 60 * 60
PROGRESS_PUSH_SECONDS = 60
GIT_TIMEOUT_SECONDS = 30

# The watcher's own log files. WATCHER_LOG (runs/watcher.log) and
# SHIPPED_MARKER (runs/.watcher.shipped) stay on this machine.
# MACHINE_LOG_DIR (runs/watcher/) is committed and pushed. The value
# None means "in the folder that holds HEARTBEAT", which is runs/ in a
# real checkout. A test that moves the heartbeat to a scratch folder
# thus moves these files too, and never writes into the real runs/.
WATCHER_LOG: Path | None = None
SHIPPED_MARKER: Path | None = None
MACHINE_LOG_DIR: Path | None = None
MAX_MACHINE_LOG_LINES = 2000

# A log-only commit happens at most once in this many seconds. A git
# warning that repeats on every tick is not quiet, so without this
# limit a one-minute schedule makes a commit every minute. The file
# LAST_LOG_COMMIT (runs/.watcher.last_log_commit) holds the time of
# the last one and stays on this machine. None has the same meaning
# as for WATCHER_LOG. Results commits have no limit.
LOG_ONLY_MIN_SECONDS = 15 * 60
# A record up to this many seconds in the future still counts as
# recent. Only a record further ahead means that the clock moved back.
CLOCK_SLACK_SECONDS = 60
LAST_LOG_COMMIT: Path | None = None

TICK_START = "=== tick start ==="
TICK_END_PREFIX = "=== tick end: "
TICK_END_SUFFIX = " ==="

# What a request may run, and how this machine launches it. A request
# names one of these keys and nothing else; the request file itself is
# data, never a program.
def _launchers() -> dict[str, list[str]]:
    codes = REPO / "Codes"
    return {
        "harmonization-readiness":
            [sys.executable, str(codes / "readiness" / "run_readiness.py")],
        "harmonization-prep":
            [sys.executable,
             str(codes / "readiness" / "run_harmonization_prep.py")],
        "harmonization":
            [sys.executable,
             str(codes / "harmonization" / "harmonize.py")],
        "harmonization-diagnose":
            [sys.executable,
             str(codes / "harmonization" / "request_log.py")],
        "survey-board":
            [sys.executable,
             str(codes / "readiness" / "survey_board.py")],
        "setup-shortcuts":
            [sys.executable, str(codes / "remote" / "setup_shortcuts.py")],
        "set-watch-interval":
            [sys.executable,
             str(codes / "remote" / "set_watch_interval.py")],
        "setup-diagnostics":
            [sys.executable, str(codes / "remote" / "setup_diagnostics.py")],
        "setup-quiet-tasks":
            [sys.executable, str(codes / "remote" / "setup_quiet_tasks.py")],
        "setup-harmonization-2":
            [sys.executable,
             str(codes / "remote" / "setup_harmonization_2.py")],
        "verify-folder-alias":
            [sys.executable, str(codes / "remote" / "verify_folder_alias.py")],
        "profile-identity-check":
            [sys.executable, str(codes / "remote" / "profile_identity_check.py")],
        # --no-report: the console that rides back is the whole result.
        "fastapi-check":
            [sys.executable, str(codes / "remote" / "fastapi_check.py"),
             "--no-report"],
        # Added (2026-10-09, step K4 of the knowledge-base change tool):
        # the free dry run of kb_change.py in the harmonization-2 checkout.
        "kb-dry-run":
            [sys.executable, str(codes / "remote" / "kb_dry_run.py")],
        # Added (2026-11-19): the timings of the installed release's
        # calculation. The watcher adds --out, so calc_check.json rides back.
        "calc-check":
            [sys.executable, str(codes / "remote" / "calc_check.py")],
        # Added (2026-11-19): which reads of assembled.dta work with the
        # installed release. The watcher adds --out, so read_check.json
        # rides back.
        "read-check":
            [sys.executable, str(codes / "remote" / "read_check.py")],
        # Added (2026-11-30): the in-process PDF conversion of Survey
        # Scribe, with its full traceback. The console is the result.
        "survey-scribe-check":
            [sys.executable, str(codes / "remote" / "survey_scribe_check.py")],
        # Added (2026-11-30): the paid Survey Scribe batch. It runs only
        # with the recorded consent survey-scribe. The watcher adds --out,
        # so the SVIS files ride back under artifacts/.
        "survey-scribe":
            [_scribe_python(),
             str(codes / "survey_scribe" / "batch_survey_scribe.py")],
        # Added (2026-11-30): the answer key. The SVIS harness of the Survey
        # Scribe fork encodes each questionnaire PDF with mAI Factory. It is
        # billable, so it runs only with the recorded consent "answer-key".
        "answer-key":
            [_scribe_python(), str(codes / "answer_key" / "run_answer_key.py")],
    }


def _scribe_python() -> str:
    """The Python that runs the Survey Scribe batch.

    On the laptop, survey-scribe is installed for the watcher's own Python
    (the survey-scribe-check result of 2026-11-30 shows it).
    """
    return sys.executable


# Maintenance commands act on this machine's own setup, not on a
# survey: no --no-chat, and no survey reports to carry back.
MAINTENANCE_COMMANDS = frozenset({"setup-shortcuts", "set-watch-interval", "setup-diagnostics", "setup-quiet-tasks",
                                  "setup-harmonization-2", "fastapi-check",
                                  "kb-dry-run", "calc-check",
                                  "read-check", "survey-scribe-check"})

# These commands accept a file in the survey slot as well as a folder.
FILE_SURVEY_COMMANDS = frozenset({"survey-scribe-check"})

# These commands have no chat, so --no-chat would be an unknown
# argument and an instant error.
NO_CHAT_EXEMPT = frozenset({"survey-board", "verify-folder-alias",
                            "profile-identity-check", "survey-scribe",
                            "answer-key",
                            "harmonization",
                            "harmonization-diagnose"}) | MAINTENANCE_COMMANDS

# These commands get an --out folder inside the result, so their own
# reports ride back with the console.
OUT_SUBDIR = {"survey-board": "board", "calc-check": "calc-check",
              "read-check": "read-check", "survey-scribe": "artifacts",
              "answer-key": "artifacts"}

# The --out folder of these commands is pushed with each progress
# snapshot, so finished parts of a long batch arrive during the run.
LIVE_OUT_COMMANDS = frozenset({"survey-scribe", "answer-key"})

# Under --status-only the --out folder goes under this name inside the
# result. The .gitignore line runs/results/**/local_reports/ keeps it
# on this machine.
LOCAL_REPORTS = "local_reports"

# The artifact copy sweeps the WHOLE tree under the request's survey
# path for files with artifact names. The board's survey path is a
# contributor root holding many surveys, so that sweep would push
# every survey's reports and collapse same-named files onto one
# target path. The board carries back only its own --out files.
# The diagnosis prints everything it reads, so its console is the whole
# result.
# The answer key writes its own copies into its --out folder, artifacts/.
NO_ARTIFACT_COPY = MAINTENANCE_COMMANDS | frozenset({"survey-board", "verify-folder-alias", "profile-identity-check",
                                                     "survey-scribe",
                                                     "harmonization-diagnose",
                                                     "answer-key"})


# The flags a request may carry, per command. A remote run can look
# and report, never spend or change, so every flag that pre-consents
# a billable step or a file change (--live, --labels-live, --force)
# stays off this list. A flag with a value glued on ("--x=y") is
# judged by the name before the "=".
#
# Prep's --force is on the list because it only overrides the readiness
# gate: it makes no model call and changes nothing outside Work.
# --profiles-only builds the profile workbook in Work/harmonization-prep
# and makes no model call. --no-profile answers no to the question before
# the profile, as a run with no keyboard does anyway.
ALLOWED_REQUEST_FLAGS = {
    "harmonization-readiness": frozenset({"--no-chat", "--no-docs"}),
    "harmonization-prep": frozenset({"--no-chat", "--force",
                                     "--profiles-only", "--no-labels",
                                     "--no-profile"}),
    "harmonization": frozenset({"--plain"}),
    # The diagnosis reads and prints. It needs no consent and takes no
    # flag; the watcher adds --diagnose itself.
    "harmonization-diagnose": frozenset(),
    "survey-board": frozenset(),
    "setup-shortcuts": frozenset(),
    "set-watch-interval": frozenset({"--minutes", "--check"}),
    "setup-diagnostics": frozenset({"--check"}),
    "setup-quiet-tasks": frozenset({"--check"}),
    # The setup of the harmonization-2 checkout takes only the survey
    # slot, for its plan page.
    "setup-harmonization-2": frozenset(),
    "verify-folder-alias": frozenset(),
    "profile-identity-check": frozenset({"--dataset", "--variable"}),
    # --install puts the packages into a temporary environment that the
    # check deletes at the end, so the user's own packages do not change.
    "fastapi-check": frozenset({"--install", "--server"}),
    # The dry run takes no flag: it always drafts the same INVENTED change.
    "kb-dry-run": frozenset(),
    # The calc check takes no flag. It reads the survey file and writes
    # only a temporary copy, which it deletes at the end.
    "calc-check": frozenset(),
    # The read check takes no flag. It reads the survey file in place and
    # writes only its temporary folder, which it deletes at the end.
    "read-check": frozenset(),
    # The Survey Scribe check takes no flag. It reads the PDF and the model
    # folder and writes no file.
    "survey-scribe-check": frozenset(),
    # The paid batch. The flags set its pace and size; the consent is
    # the recorded billable_ok entry survey-scribe, never a flag.
    "survey-scribe": frozenset({"--workers", "--deadline", "--limit",
                                "--max-output-tokens", "--redo"}),
    # The answer key runs only with the consent "answer-key" (see
    # BILLABLE_COMMANDS). These flags choose how many PDFs run, how, and
    # until when. --redo runs a PDF again that already has an SVIS.
    "answer-key": frozenset({"--workers", "--deadline", "--limit", "--redo"}),
}

# A command that spends money in each run. It runs ONLY when the request
# records the consent of the same name in billable_ok. The watcher then adds
# --consent-recorded, and the command refuses to start without that flag.
BILLABLE_COMMANDS = {"answer-key": "answer-key"}


def _identity_args_error(request: dict, extra: list[str]) -> str | None:
    if request.get("command") != "profile-identity-check":
        return None
    from profile_identity_check import validate_request_args
    return validate_request_args(extra)

# A flag that spends money runs ONLY when the request itself records
# the person's consent for it. The request is written by a person,
# committed under their name, and kept in git, so the consent has an
# author and a date the way a typed yes has a keyboard. These flags
# never join ALLOWED_REQUEST_FLAGS; the recorded consent is the only
# door.
#
# --profile answers yes to the question before the profile, and that yes
# covers the billable label proposals, so it needs the same consent
# --labels-live needs.
BILLABLE_FLAGS = {"--labels-live": "labels", "--profile": "labels"}
# The flags that change the profile workbook. Each needs its own entry in
# file_changes_ok; a billable consent never admits one.
WORKBOOK_CHANGE_FLAGS = {"--fresh-workbook": "fresh-workbook",
                         "--apply-proposed-labels": "apply-proposed-labels"}


def _recorded_consents(request: dict, field: str) -> set[str]:
    values = request.get(field) or []
    return set(values) if isinstance(values, list) and all(isinstance(v, str) for v in values) else set()


def _allowed_flags(request: dict) -> frozenset:
    base = ALLOWED_REQUEST_FLAGS.get(str(request.get("command") or ""),
                                     frozenset())
    consented = _recorded_consents(request, "billable_ok")
    extra = {flag for flag, kind in BILLABLE_FLAGS.items()
             if kind in consented}
    if request.get("command") == "harmonization-prep":
        changes = _recorded_consents(request, "file_changes_ok")
        extra.update(flag for flag, kind in WORKBOOK_CHANGE_FLAGS.items() if kind in changes)
    return frozenset(base | extra)


# Reports worth carrying back beside the console output. Metadata about
# the survey (names, counts, verdicts), never the data itself. The prep
# results come from harmonization-prep's own folder, Work/harmonization-
# prep: the label reports, the classification table, the assembly plan,
# assembly.do, the label do-file and the prep log. They hold names,
# counts, keys and Stata code, never a data value.
ARTIFACT_NAMES = ("data_log.md", "doc_log.md", "data_check.md",
                  "variable_completeness.md",
                  "proposed_actions.json", "stata_input_preparation.md",
                  "review_table.md", "doc_check_screen.json",
                  "run_all.log", "variable_completeness.json",
                  "document_label_proposals.json",
                  "document_label_proposals.md",
                  "label-summary.md",
                  "apply_labels_FROM_DOCS_PROPOSED.do",
                  "apply_labels_PROPOSED.do",
                  "merge_investigations.json",
                  "merge_investigations.md",
                  "dataset-classification.md", "assembly-plan.md",
                  "assembly.do", "variable_labels.do", "prep_log.md")


# ---------------------------------------------------------------------
# The watcher's own record: the local log, the per-result log, and the
# machine log that rides to the other machine.
# ---------------------------------------------------------------------

class _Tick:
    """The lines of the tick in progress, for the per-result logs."""

    def __init__(self) -> None:
        self.header: list[str] = []      # tick start through the pull
        self.in_header = True
        self.request: list[str] | None = None
        self.heartbeat = "tick in progress."
        self.log_failed = False
        self.publish_progress = False
        self.progress_git = False


_tick: _Tick | None = None

# The first form is "user:password@". Its password can hold "/", which
# a pasted secret can do, and git prints such a URL in full when it
# rejects it. The second form is "user@", with no "/" in it.
_USERINFO = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*://)"
                       r"(?:[^\s/@:'\"]+:[^\s'\"@]+|[^/\s@]+)@")
_TOKENS = (re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
           re.compile(r"github_pat_[A-Za-z0-9_]{20,}"))
_GIT_LINE = re.compile(r"git [A-Za-z0-9-]+: ")

# A git line that says git could not remove a file from the work tree.
# The pull still exits 0, so no "exited" line marks the fault. On
# Windows, a sync client or a virus scanner that holds a file causes
# it. The pattern is narrow on purpose: a warning that git prints on
# every fetch would otherwise make a log commit on every tick.
_GIT_TREE_FAULT = re.compile(r"git [A-Za-z0-9-]+: (?:warning|error): "
                             r"(?:unable to (?:unlink|rmdir)|"
                             r"failed to remove)")

# _committed_text returns this when git cannot tell what HEAD holds.
_UNKNOWN = object()


def _redact(text: str) -> str:
    """Remove credentials from a line before it goes into a log.

    A URL keeps its scheme and host but loses "user:password@". A
    GitHub token becomes "***".
    """
    text = _USERINFO.sub(r"\1***@", text)
    for pattern in _TOKENS:
        text = pattern.sub("***", text)
    return text


def _local_log() -> Path:
    return WATCHER_LOG or HEARTBEAT.parent / "watcher.log"


def _shipped_marker() -> Path:
    return SHIPPED_MARKER or HEARTBEAT.parent / ".watcher.shipped"


def _machine_name() -> str:
    """The node name, with only letters, digits, dot, _ and -."""
    name = re.sub(r"[^A-Za-z0-9._-]", "", platform.node() or "")
    return name or "unknown-machine"


def _machine_log() -> Path:
    folder = MACHINE_LOG_DIR or HEARTBEAT.parent / "watcher"
    return folder / f"{_machine_name()}.log"


def _last_log_commit_file() -> Path:
    return LAST_LOG_COMMIT or HEARTBEAT.parent / ".watcher.last_log_commit"


def _log_commit_due(now: float | None = None) -> bool:
    """True when a log-only commit may happen now.

    A missing or unreadable record allows the commit. A record more
    than CLOCK_SLACK_SECONDS in the future also allows it. The clock
    moved back then, and a clock change must not stop the log for good.
    """
    if LOG_ONLY_MIN_SECONDS <= 0:
        return True
    try:
        last = float(_last_log_commit_file().read_text(
            encoding="utf-8").strip())
    except (OSError, ValueError):
        return True
    now = time.time() if now is None else now
    return not -CLOCK_SLACK_SECONDS <= now - last < LOG_ONLY_MIN_SECONDS


def _note_log_commit() -> None:
    try:
        _last_log_commit_file().write_text(f"{time.time():.3f}\n",
                                           encoding="utf-8")
    except OSError as exc:
        _warn(f"could not record the time of the log commit: {exc}")


def _warn(sentence: str) -> None:
    """Print one sentence about a log fault to stderr. Never raises."""
    try:
        print(sentence, file=sys.stderr)
    except Exception:  # noqa: BLE001 - the tick must go on
        pass


def _echo(text: str, stream) -> None:
    """Show text on a real stream. A stream fault never stops a tick."""
    try:
        try:
            print(text, end="", file=stream)
        except UnicodeEncodeError:
            encoding = getattr(stream, "encoding", None) or "ascii"
            print(text.encode(encoding, "replace").decode(encoding),
                  end="", file=stream)
    except Exception:  # noqa: BLE001 - the log still holds the text
        pass


def _log(text: str) -> None:
    """Append text to the local log, one stamped line per text line.

    The tick keeps the same lines for the per-result log. A write
    failure prints one sentence per tick and the tick goes on.
    """
    stamp = datetime.now().astimezone().isoformat(timespec="seconds")
    lines = [f"{stamp} {_redact(part.rstrip(chr(13)))}"
             for part in str(text).split("\n") if part.rstrip("\r")]
    if not lines:
        return
    tick = _tick
    if tick is not None:
        if tick.request is not None:
            tick.request.extend(lines)
        elif tick.in_header:
            tick.header.extend(lines)
    try:
        path = _local_log()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write("".join(line + "\n" for line in lines))
    except Exception as exc:  # noqa: BLE001 - the tick must go on
        if tick is None or not tick.log_failed:
            _warn(f"could not write the watcher log: "
                  f"{type(exc).__name__}: {exc}")
        if tick is not None:
            tick.log_failed = True


def _say(text: str, err: bool = False) -> None:
    """Print a watcher line as before, and append it to the local log."""
    _echo(text + "\n", sys.stderr if err else sys.stdout)
    _log(text)


def _open_tick() -> None:
    global _tick
    _tick = _Tick()
    _say(TICK_START)


def _close_tick() -> None:
    """Write the tick end line with the last heartbeat text."""
    global _tick
    try:
        if _tick is not None:
            _say(f"{TICK_END_PREFIX}{_tick.heartbeat}{TICK_END_SUFFIX}")
    except Exception as exc:  # noqa: BLE001 - the lock must be released
        _warn(f"could not close the watcher log: {exc}")
    finally:
        _tick = None


def _begin_request() -> None:
    if _tick is not None:
        _tick.in_header = False
        _tick.request = []


def _end_request() -> None:
    if _tick is not None:
        _tick.request = None


def _write_result_log(out_dir: Path, local_only: bool) -> None:
    """Write the header and this request's watcher lines into the result.

    The file holds no child output; console.log holds that. Under
    --status-only the name is watcher.local.log, which git ignores.
    """
    tick = _tick
    if tick is None or not out_dir.is_dir():
        return
    name = "watcher.local.log" if local_only else "watcher.log"
    try:
        lines = tick.header + (tick.request or [])
        with (out_dir / name).open("w", encoding="utf-8",
                                   newline="\n") as handle:
            handle.write("".join(line + "\n" for line in lines))
    except Exception as exc:  # noqa: BLE001 - the tick must go on
        _warn(f"could not write {name} for {out_dir.name}: "
              f"{type(exc).__name__}: {exc}")


def _line_text(line: str) -> str:
    """The text of a log line, after its time stamp."""
    return line.split(" ", 1)[1] if " " in line else line


def _quiet(text: str) -> bool:
    """True for a line that a quiet tick holds.

    A quiet tick has its start and end lines, "nothing to run.", and
    lines that git printed. A "git <subcommand> exited <code>" line is
    never quiet. A git line about a file that git could not remove is
    never quiet either. The end line of a tick that ran requests is
    quiet only when it arrives after the rest of that tick already
    shipped.
    """
    if text in (TICK_START, "nothing to run."):
        return True
    if text.startswith(TICK_END_PREFIX):
        said = text[len(TICK_END_PREFIX):].removesuffix(TICK_END_SUFFIX)
        return said == "nothing to run." or said.startswith("processed ")
    if _GIT_TREE_FAULT.match(text):
        return False
    return bool(_GIT_LINE.match(text))


def _read_marker() -> int:
    """The byte offset of the local log that already shipped.

    The marker file holds the offset. The file can be missing or
    damaged, or the offset can point past the end of the local log or
    into the middle of a line. Then the offset comes from the machine
    log: the scan starts after the last line that the machine log
    already holds. Thus a deleted marker or a shortened local log
    ships no line twice.
    """
    try:
        text = _shipped_marker().read_text(encoding="utf-8").strip()
        marker: int | None = int(text) if text else None
    except (FileNotFoundError, ValueError):
        marker = None
    if marker is not None and marker < 0:
        marker = None
    local = _local_log()
    if not local.exists():
        return marker or 0
    if marker is not None and marker <= local.stat().st_size:
        if marker == 0:
            return 0
        with local.open("rb") as handle:
            handle.seek(marker - 1)
            if handle.read(1) == b"\n":
                return marker
    return _resume_offset(local)


def _resume_offset(local: Path) -> int:
    """The offset in the local log after the lines that already shipped.

    The first needle is the machine log's last tick group, from its
    last tick start line to its end. The watcher copies a group whole,
    so the group stands in the local log as one block. If the local log
    does not hold that block, the needle is the machine log's last
    line. With an empty machine log, or with no match, the scan starts
    at the top of the local log (offset 0).

    Every line carries a time stamp to the second, and ticks run
    minutes apart, so a needle has one copy in a real run. Two ticks in
    one second can write the same lines, for example in a test. Then
    the first copy counts. A later copy could skip lines that never
    shipped, and a lost line is worse than a line that ships twice.
    """
    base = _machine_log_base(_machine_log()) or ""
    lines = [line.rstrip("\r") for line in base.split("\n")
             if line.strip()]
    if not lines:
        return 0
    starts = [index for index, line in enumerate(lines)
              if _line_text(line) == TICK_START]
    needles = ([lines[starts[-1]:]] if starts else []) + [lines[-1:]]
    data = local.read_bytes()
    for block in needles:
        needle = "".join(line + "\n" for line in block).encode("utf-8")
        at = data.find(needle)
        while at > 0 and data[at - 1:at] != b"\n":
            at = data.find(needle, at + 1)
        if at >= 0:
            return at + len(needle)
    return 0


def _unshipped() -> tuple[list[str], int]:
    """Return the local-log lines to copy, and the next marker offset.

    The scan starts at the marker. The lines form groups: each group
    starts at a tick start line and stops at its tick end line. Lines
    after an end line and before the next start form a group of their
    own. A quiet group is skipped. A tick that stopped with no end line
    is copied. The last group is the tick in progress. While it is
    quiet, it is held back and the marker stops at its start, so a
    later scan sees the tick whole.
    """
    marker = _read_marker()
    path = _local_log()
    if not path.exists():
        return [], 0
    if marker > path.stat().st_size:
        marker = 0  # the local log shrank during the scan
    with path.open("rb") as handle:
        handle.seek(marker)
        data = handle.read()
    end = data.rfind(b"\n") + 1
    groups: list[dict] = []
    current: dict | None = None
    offset = marker
    for raw in data[:end].split(b"\n")[:-1]:
        line = raw.decode("utf-8", errors="replace").rstrip("\r")
        text = _line_text(line)
        if text == TICK_START or current is None or current["ended"]:
            current = {"offset": offset, "started": text == TICK_START,
                       "ended": False, "lines": []}
            groups.append(current)
        current["lines"].append(line)
        if text.startswith(TICK_END_PREFIX):
            current["ended"] = True
        offset += len(raw) + 1
    keep: list[str] = []
    next_marker = marker + end
    for index, group in enumerate(groups):
        quiet = all(_quiet(_line_text(line)) for line in group["lines"])
        last = index == len(groups) - 1
        if last and not group["ended"]:
            if quiet:
                next_marker = group["offset"]
            else:
                keep.extend(group["lines"])
        elif (group["started"] and not group["ended"]) or not quiet:
            keep.extend(group["lines"])
    return [_redact(line) for line in keep], next_marker


def _write_marker(offset: int, path: Path | None = None) -> None:
    target = path or _shipped_marker()
    scratch = target.with_name(target.name + ".tmp")
    scratch.parent.mkdir(parents=True, exist_ok=True)
    scratch.write_text(f"{offset}\n", encoding="utf-8")
    os.replace(scratch, target)


def _committed_text(path: Path):
    """The text of a file as HEAD holds it.

    Returns None when HEAD has no such file. Returns _UNKNOWN when git
    cannot tell, for example with no commit yet or a file outside the
    repository. The git output is not logged: it is the file itself.
    """
    try:
        rel = path.resolve().relative_to(REPO.resolve()).as_posix()
        listed = _git_capture("ls-tree", "--name-only", "HEAD", "--", rel)
        if listed.returncode != 0:
            return _UNKNOWN
        if not (listed.stdout or "").strip():
            return None
        shown = _git_capture("show", f"HEAD:./{rel}")
        if shown.returncode != 0:
            return _UNKNOWN
        return shown.stdout or ""
    except Exception:  # noqa: BLE001 - the working file is the fallback
        return _UNKNOWN


def _machine_log_base(path: Path) -> str | None:
    """The machine log text that new lines go after. None: no file.

    The base is the committed text. A tick that died after it added
    lines and before its commit leaves those lines in the working
    file. The committed text does not hold them, so they never ship
    twice. When git cannot tell, the working file is the base.
    """
    committed = _committed_text(path)
    if committed is not _UNKNOWN:
        return committed
    if path.exists():
        return path.read_text(encoding="utf-8", errors="replace")
    return None


def _append_machine_log(path: Path, lines: list[str],
                        old_text: str | None = None) -> None:
    """Add lines to the machine log. Keep only the newest lines.

    The lines go after old_text. With no old_text, they go after the
    text of the working file.
    """
    if old_text is None:
        old_text = (path.read_text(encoding="utf-8", errors="replace")
                    if path.exists() else "")
    old = old_text.split("\n") if old_text else []
    if old and old[-1] == "":
        old.pop()
    kept = (old + list(lines))[-MAX_MACHINE_LOG_LINES:]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write("".join(line + "\n" for line in kept))


class _Staged:
    """A machine log with new lines, waiting for its commit."""

    def __init__(self, path: Path, before: bytes | None,
                 offset: int) -> None:
        self.path = path
        self.before = before
        self.offset = offset


def _stage_machine_log() -> _Staged | None:
    """Append the unshipped lines to the machine log for the commit.

    Returns None when no line needs to ship. When only quiet lines
    wait, the marker moves past them now, because nothing needs a
    commit. Before the append, the marker is written again with its
    own value. That write uses the same os.replace step as the write
    after the commit. So a marker that cannot be replaced (a read-only
    file, or a file that a scanner holds open) stops the ship here,
    before any commit. Otherwise the same lines would ship again in
    every tick.
    """
    lines, offset = _unshipped()
    if not lines:
        if offset != _read_marker():
            _write_marker(offset)
        return None
    _write_marker(_read_marker())
    path = _machine_log()
    base = _machine_log_base(path)
    before = None if base is None else base.encode("utf-8")
    _append_machine_log(path, lines, base or "")
    return _Staged(path, before, offset)


def _stage_machine_log_safely() -> _Staged | None:
    try:
        return _stage_machine_log()
    except Exception as exc:  # noqa: BLE001 - the tick must go on
        _warn(f"could not prepare the watcher log for the commit: "
              f"{type(exc).__name__}: {exc}")
        return None


def _settle_machine_log(staged: _Staged | None, committed: bool) -> None:
    """Move the marker after a commit, or take the new lines back out.

    After a failed commit the working file returns to its old content,
    so the lines wait in the local log and never ship twice.
    """
    if staged is None:
        return
    try:
        if committed:
            _write_marker(staged.offset)
        elif staged.before is None:
            staged.path.unlink(missing_ok=True)
        else:
            staged.path.write_bytes(staged.before)
    except Exception as exc:  # noqa: BLE001 - the tick must go on
        _warn(f"could not settle the watcher log after the commit: "
              f"{type(exc).__name__}: {exc}")


def _commits_ahead() -> int | None:
    """Commits on this branch that its upstream does not have yet.

    None when git cannot tell, for example with no upstream set.
    """
    code, out = _git_output("rev-list", "--count", "@{u}..HEAD")
    if code != 0:
        return None
    try:
        return int(out.strip())
    except ValueError:
        return None


def _abort_stale_rebase() -> bool:
    """Abort a rebase that an earlier tick left in progress.

    Returns True when a rebase was found. A crash or a kill during a
    rebase leaves it open, and then every later pull fails. One git
    call asks for both places where git keeps an open rebase.
    """
    try:
        done = _git_capture("rev-parse", "--git-path", "rebase-merge",
                            "--git-path", "rebase-apply")
    except Exception:  # noqa: BLE001 - the tick must go on
        return False
    if done.returncode != 0:
        return False
    for text in (done.stdout or "").splitlines():
        text = text.strip()
        if not text:
            continue
        path = Path(text)
        if not path.is_absolute():
            path = REPO / path
        if path.is_dir():
            _say("a rebase is still in progress from an earlier tick; "
                 "aborting it.", err=True)
            _git("rebase", "--abort")
            return True
    return False


def _pull() -> bool:
    """Bring this branch up to date. True when the tree is current.

    A push that failed leaves this branch ahead of its upstream. If the
    other machine then pushes, a fast-forward pull fails on every later
    tick, and nothing runs until a person repairs the branch. So when
    the fast-forward fails and this branch is ahead, the watcher
    rebases its own commits once. This machine commits only results and
    its machine log, and the Mac commits requests, so the two sides
    change different files. A rebase that stops is aborted, and the
    tick fails as before.
    """
    _abort_stale_rebase()
    if _git("pull", "--ff-only") == 0:
        return True
    ahead = _commits_ahead()
    if not ahead:
        return False
    _say(f"this branch holds {ahead} commit(s) that did not push. "
         "Rebasing them onto the new commits of the other side.")
    if _git("pull", "--rebase") == 0:
        return True
    _say("the rebase stopped; aborting it.", err=True)
    _abort_stale_rebase()
    return False


def _push() -> int:
    """Push. If that fails, take the other side's commits, then push."""
    code = _git("push")
    if code != 0:
        # Someone pushed meanwhile; take theirs, then ours.
        _git("pull", "--rebase")
        code = _git("push")
    return code


def _ship_log_only() -> bool:
    """Commit and push the machine log alone, for a tick that ran nothing.

    A branch that is already ahead of its upstream holds a commit that
    did not push. The tick then makes no new commit: it only tries the
    push again. If that push works, the waiting lines ship in a new
    commit. If it fails, the lines wait in the local log. Thus a broken
    push never makes a commit per tick.
    """
    staged = None
    committed = False
    try:
        lines, offset = _unshipped()
        if not lines:
            if offset != _read_marker():
                _write_marker(offset)
            return True
        ahead = _commits_ahead()
        if ahead is None:
            return False
        if ahead > 0 and _push() != 0:
            return False
        if not _log_commit_due():
            # The lines wait in the local log for the next commit.
            return True
        staged = _stage_machine_log()
        if staged is None:
            return True
        if _git("add", "--", str(staged.path)) != 0:
            _settle_machine_log(staged, False)
            staged = None
            return False
        committed = _git("commit", "-m",
                         f"Watcher log: {_machine_name()}",
                         "--", str(staged.path)) == 0
        _settle_machine_log(staged, committed)
        staged = None
        if committed:
            _note_log_commit()
            return _push() == 0
        return False
    except Exception as exc:  # noqa: BLE001 - the tick must go on
        _settle_machine_log(staged, committed)
        _warn(f"could not ship the watcher log: "
              f"{type(exc).__name__}: {exc}")
        return False


def pending_requests() -> list[dict]:
    """Requests with no result yet, oldest first."""
    out: list[dict] = []
    if not REQUESTS.is_dir():
        return out
    for path in sorted(REQUESTS.glob("*.json")):
        try:
            request = json.loads(path.read_text(encoding="utf-8"))
        except OSError:
            continue  # a locked file can be read on a later tick
        except ValueError:
            request = {"id": path.stem,
                       "malformed": "the request file is not valid JSON"}
        if not isinstance(request, dict):
            # Without a result, a file like this crashes every tick.
            request = {"id": path.stem,
                       "malformed": "the request file is not a JSON object"}
        run_id = str(request.get("id") or path.stem)
        request["id"] = run_id
        if not (RESULTS / run_id / "status.json").exists():
            out.append(request)
    return out


def _console_output(stdout, stderr) -> str:
    # TimeoutExpired can carry bytes even when the runner uses text=True.
    def as_text(value) -> str:
        if isinstance(value, bytes):
            return value.decode("utf-8", errors="replace")
        return value or ""

    out, err = as_text(stdout), as_text(stderr)
    return out + ("\n--- stderr ---\n" + err if err else "")


def _diagnostics_only_diff(before: str, after: str) -> bool:
    """Allow regular diagnostic files only, including an empty net diff.

    Disable rename detection so both sides of a move remain visible. Raw
    modes also exclude symlinks and submodules; Git control files are not
    diagnostic messages, even when placed inside the mailbox directory.
    """
    result = _git_capture("diff", "--raw", "--no-abbrev", "--no-renames",
                          "-z", before, after, "--")
    if result.returncode != 0:
        return False
    fields = result.stdout.split("\0")
    if fields.pop() != "" or len(fields) % 2:
        return False
    for header, path in zip(fields[::2], fields[1::2]):
        parts = header.split()
        if (len(parts) != 5 or not parts[0].startswith(":")):
            return False
        if parts[0][1:] not in {"000000", "100644"} or parts[1] not in {"000000", "100644"}:
            return False
        if (not path.startswith("runs/diagnostics/") or "\\" in path
                or any(part.startswith(".") or not part for part in path.split("/"))):
            return False
    return True


def _push_progress_over_diagnostics() -> bool:
    """Reconcile a diagnostic-only remote update without touching live files.

    merge-tree and commit-tree create objects only: no checkout, index,
    MERGE_HEAD, hooks or merge-abort recovery. The remote receives the merge,
    while this branch stays on its own progress commits until the child ends.
    Each later snapshot can merge the same way because the prior snapshot is
    a parent of the published merge. Older Git versions simply defer delivery.
    """
    code, branch = _git_output("symbolic-ref", "--quiet", "HEAD")
    branch = branch.strip()
    if code != 0 or not branch.startswith("refs/heads/"):
        return False
    result = _git_capture("for-each-ref",
                          "--format=%(refname)%00%(upstream:remotename)%00%(upstream:remoteref)%00%(objectname)%00%(upstream)",
                          branch)
    records = [line.split("\0") for line in result.stdout.splitlines()]
    records = [row for row in records if len(row) == 5 and row[0] == branch]
    if result.returncode != 0 or len(records) != 1:
        return False
    _, remote, remote_branch, head, upstream_ref = records[0]
    oid = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
    if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", remote)
            or not remote_branch.startswith("refs/heads/")
            or not upstream_ref.startswith("refs/remotes/")
            or not oid.fullmatch(head)):
        return False
    # Fetch objects and refs only. In particular, never recurse into a
    # submodule's working tree while the command is still running.
    if _git("fetch", "--no-tags", "--recurse-submodules=no", "--", remote) != 0:
        return False
    code, upstream = _git_output("rev-parse", "--verify", upstream_ref + "^{commit}")
    upstream = upstream.strip()
    if code != 0 or not oid.fullmatch(upstream):
        return False
    code, bases = _git_output("merge-base", "--all", head, upstream)
    bases = bases.splitlines()
    if code != 0 or len(bases) != 1 or not oid.fullmatch(bases[0]):
        return False
    base = bases[0]
    if not _diagnostics_only_diff(base, upstream):
        _say("progress upload deferred: incoming changes extend beyond the "
             "diagnostic mailbox; the live checkout is unchanged.")
        return False
    if base == head:
        # A timed-out push may already have delivered this snapshot.
        _say("saved progress is already present upstream; live files unchanged.")
        return True
    if base == upstream:
        # There is no foreign history to merge; retry the pinned snapshot.
        return _git("push", "--", remote, f"{head}:{remote_branch}") == 0
    # Local diagnostic edits could conflict or invoke a configured merge
    # driver. Those are left for normal reconciliation after the child exits.
    if _git_capture("diff", "--quiet", base, head, "--", "runs/diagnostics/").returncode != 0:
        _say("progress upload deferred: local diagnostic changes need "
             "reconciliation after the command ends.")
        return False
    merged = _git_capture("-c", "merge.renames=false", "merge-tree",
                          "--write-tree", "--no-messages", head, upstream)
    tree = merged.stdout.strip()
    if merged.returncode != 0 or not oid.fullmatch(tree):
        _say("progress upload deferred: this Git could not build the "
             "diagnostic-only merge; the live checkout is unchanged.")
        return False
    # Validate the actual merge output, not just the incoming changes.
    if not _diagnostics_only_diff(head, tree):
        _say("progress upload deferred: the merged tree would change files "
             "outside the diagnostic mailbox.")
        return False
    committed = _git_capture("-c", "commit.gpgSign=false", "commit-tree", tree,
                             "-p", head, "-p", upstream, "-m",
                             "Reconcile diagnostics with live run progress")
    commit = committed.stdout.strip()
    if committed.returncode != 0 or not oid.fullmatch(commit):
        return False
    # Pin both reviewed parents. A concurrent remote update makes this
    # ordinary, non-forced push fail; the next observation retries afresh.
    code, current_head = _git_output("rev-parse", "--verify", "HEAD")
    if code != 0 or current_head.strip() != head:
        return False
    if _git("push", "--", remote, f"{commit}:{remote_branch}") != 0:
        _say("progress merge is saved as a Git object; upload will be retried.", err=True)
        return False
    _say("progress uploaded with concurrent diagnostics; live files and index unchanged.")
    return True


def _publish_progress(folder: Path, push_logs: bool,
                      live_dir: Path | None = None) -> None:
    """Push an observed snapshot without changing code under a live child."""
    if _tick is None or not _tick.publish_progress:
        return
    paths = [folder / "status.json"]
    if push_logs:
        paths += [folder / "console.log", folder / "watcher.log"]
    paths = [str(path) for path in paths if path.is_file()]
    if push_logs and live_dir is not None and live_dir.is_dir() and any(live_dir.iterdir()):
        paths.append(str(live_dir))
    _tick.progress_git = True
    try:
        # Retry a rejected snapshot before making another commit. A normal
        # pull/rebase could replace modules that the child has yet to import.
        ahead = _commits_ahead()
        if ahead is None:
            return
        if ahead and _git("push") != 0:
            _push_progress_over_diagnostics()
            return
        if _git("add", "--", *paths) != 0:
            return
        if _git("commit", "--only", "-m",
                f"Run progress: {folder.name}", "--", *paths) != 0:
            return
        if _git("push") != 0:
            if not _push_progress_over_diagnostics():
                _say("progress is saved locally; upload will be retried.", err=True)
    except Exception as exc:
        _say(f"progress upload failed: {type(exc).__name__}: {exc}; "
             "the command continues and its console stays local.", err=True)
    finally:
        _tick.progress_git = False


def _progress_callback(folder: Path, status: dict, push_logs: bool,
                       live_dir: Path | None = None):
    last_publish = float("-inf")
    last_stage = None
    warned: set[str] = set()

    def io_warning(operation: str, exc: OSError) -> None:
        status["progress_write_failures"] = status.get("progress_write_failures", 0) + 1
        status["last_progress_write_error"] = f"{operation}: {type(exc).__name__}: {exc}"
        if operation not in warned:
            _say(f"{status['id']}: {operation} could not be saved: "
                 f"{type(exc).__name__}: {exc}; the command continues and "
                 "the next observation will retry.", err=True)
            warned.add(operation)

    def record(sample: dict) -> None:
        nonlocal last_publish, last_stage
        update_status(status, sample, public_output=push_logs)
        status_saved = True
        try:
            write_status(folder, status)
            warned.discard("progress status")
        except OSError as exc:
            status_saved = False
            io_warning("progress status", exc)
        if not push_logs:
            try:
                (folder / "progress.local.json").write_text(
                    json.dumps(sample, indent=2) + "\n", encoding="utf-8")
            except OSError as exc:
                io_warning("private progress snapshot", exc)
        # A quiet child is still observed. Refresh the lock while it runs;
        # another scheduled tick must not mistake a long run for an old lock.
        try:
            if LOCK.exists():
                os.utime(LOCK)
        except OSError as exc:
            io_warning("watcher lock timestamp", exc)
        stage = status.get("current_stage")
        if stage and stage != last_stage:
            _say(f"{status['id']}: stage {stage}")
            last_stage = stage
        elapsed = int(sample.get("elapsed_seconds", 0))
        _write_heartbeat(f"running {status['id']}: {stage or 'waiting for output'}; "
                         f"{elapsed}s elapsed")
        now = time.monotonic()
        if status_saved and now - last_publish >= PROGRESS_PUSH_SECONDS:
            last_publish = now
            try:
                _write_result_log(folder, local_only=not push_logs)
                if live_dir is None:
                    _publish_progress(folder, push_logs)
                else:
                    _publish_progress(folder, push_logs, live_dir)
            except OSError as exc:
                io_warning("progress publication", exc)

    return record


def run_request(request: dict, runner=None,
                push_logs: bool = True) -> dict:
    """Run one request. Writes runs/results/<id>/ and returns the status.

    A request that the watcher cannot process (for example a field of
    the wrong type) gets a status with an error. The traceback goes
    into the watcher log. Without this, the request would have no
    status.json, so it would crash every later tick and block the
    requests after it.
    """
    run_id = request["id"]
    out_dir = RESULTS / run_id
    out_dir.mkdir(parents=True, exist_ok=True)
    status: dict = {
        "id": run_id,
        "machine": platform.node(),
        "platform": platform.platform(),
        "started_at": datetime.now(timezone.utc).isoformat(),
        "updated_at": now_iso(),
        "state": "running",
        "watcher_pid": os.getpid(),
        "push_logs": push_logs,
    }
    write_status(out_dir, status)
    try:
        _run_request_steps(request, out_dir, status, runner, push_logs)
    except Exception as exc:  # noqa: BLE001 - the status must be written
        status.setdefault("exit_code", None)
        status["error"] = (f"the watcher could not process this request: "
                           f"{type(exc).__name__}: {exc}")
        _say(traceback.format_exc().rstrip(), err=True)
    status["finished_at"] = now_iso()
    status["updated_at"] = status["finished_at"]
    status["state"] = ("completed" if status.get("exit_code") == 0
                       and not status.get("error") else "failed")
    try:
        write_status(out_dir, status)
    except OSError as exc:
        # write_status retains its fsynced scratch after a failed replace.
        # Recovery publishes that same outcome; it never reruns the pipeline.
        status["status_write_pending"] = True
        _say(f"{run_id}: final status publication failed: {type(exc).__name__}: {exc}; "
             f"observed child exit={status.get('exit_code')!r}, state={status['state']}. "
             "Saved status publication will be retried before new work.", err=True)
    return status


def _run_request_steps(request: dict, out_dir: Path, status: dict,
                       runner, push_logs: bool) -> None:
    """Check the request, run it, and fill in status. See run_request."""
    if request.get("malformed"):
        status["exit_code"] = None
        status["refused"] = str(request["malformed"])
        return
    if request.get("billable_ok"):
        # The result echoes the consent it ran under, so the record
        # of who authorized the spend travels with the output.
        status["billable_ok"] = list(request["billable_ok"])
        status["requested_by"] = request.get("requested_by")
    changes = _recorded_consents(request, "file_changes_ok")
    if changes:
        status["file_changes_ok"] = sorted(changes)
        status["requested_by"] = request.get("requested_by")
    launcher = _launchers().get(str(request.get("command") or ""))
    survey = Path(str(request.get("survey") or ""))
    extra = [str(a) for a in (request.get("args") or [])]
    if launcher is None:
        status["exit_code"] = None
        status["refused"] = (f"{request.get('command')!r} is not a command "
                            "requests may run")
    elif not (survey.is_dir() or (survey.is_file() and str(
            request.get("command")) in FILE_SURVEY_COMMANDS)):
        status["exit_code"] = None
        status["refused"] = f"no folder at {survey} on this machine"
    elif any(not a.startswith("-") for a in extra):
        status["exit_code"] = None
        status["refused"] = "request args must be flags (start with -)"
    elif any(a.split("=", 1)[0] not in _allowed_flags(request)
             for a in extra):
        allowed = sorted(_allowed_flags(request))
        status["exit_code"] = None
        status["refused"] = (
            "without recorded consent, requests are look-and-report; "
            "this request permits only these flags: "
            + (", ".join(allowed) if allowed else "none for this command")
            + ". Billable steps require billable_ok; workbook changes require "
            "the matching file_changes_ok entry in the request.")
    elif _identity_args_error(request, extra):
        status["exit_code"] = None
        status["refused"] = _identity_args_error(request, extra)
    elif (str(request.get("command")) in BILLABLE_COMMANDS
          and BILLABLE_COMMANDS[str(request.get("command"))]
          not in _recorded_consents(request, "billable_ok")):
        kind = BILLABLE_COMMANDS[str(request.get("command"))]
        status["exit_code"] = None
        status["refused"] = (
            f"{request.get('command')} makes billable model calls, so the "
            f"request must record the consent {kind!r} in billable_ok "
            f"(request_run.py --allow-billable {kind}). No model call was made.")
    else:
        command = [*launcher, str(survey), *extra]
        name = str(request.get("command") or "")
        if name not in NO_CHAT_EXEMPT and "--no-chat" not in extra:
            # A chat with no keyboard is a hang, not a conversation.
            command.append("--no-chat")
        if name == "harmonization":
            # A requested run has no keyboard, so the front door runs
            # headless. The consent flag rides ONLY when the request
            # itself recorded the harmonization billable consent.
            command.append("--headless")
            if "harmonization" in _recorded_consents(request,
                                                     "billable_ok"):
                command.append("--consent-recorded")
        if name == "survey-scribe":
            # The batch is paid. It runs only with the recorded consent;
            # without it the watcher refuses and nothing starts.
            if "survey-scribe" not in _recorded_consents(request, "billable_ok"):
                status["exit_code"] = None
                status["refused"] = ("survey-scribe is paid; the request records no "
                                     "consent for it (--allow-billable survey-scribe)")
                return
            command.append("--consent-recorded")
        if name in BILLABLE_COMMANDS:
            # Only a request with the recorded consent gets here.
            command.append("--consent-recorded")
        if name == "harmonization-diagnose":
            # The free, read-only diagnosis: the chain status, the
            # failed attempts and the request log, printed to the
            # console that rides back through git. No consent flag.
            command.append("--diagnose")
        subdir = OUT_SUBDIR.get(name)
        reports: Path | None = None
        if subdir and "--out" not in extra:
            # Under --status-only the reports stay on this machine, in
            # a folder that git ignores.
            reports = (out_dir / subdir if push_logs
                       else out_dir / LOCAL_REPORTS / subdir)
            reports.parent.mkdir(parents=True, exist_ok=True)
            command += ["--out", str(reports)]
        status["command"] = command
        console_path = out_dir / ("console.log" if push_logs else "console.local.log")
        streamed = runner is None
        live = reports if name in LIVE_OUT_COMMANDS else None
        observer = (_progress_callback(out_dir, status, push_logs, live)
                    if streamed else None)
        capture_started = time.monotonic()
        timeout_seconds = 180 if name == "profile-identity-check" else RUN_TIMEOUT_SECONDS
        try:
            # The child learns its whole time budget from the
            # environment, so a long step near the end of the window
            # can skip itself honestly instead of being killed mid-run.
            env = {**os.environ,
                   "GLD_RUN_TIMEOUT_SECONDS": str(timeout_seconds)}
            if streamed:
                completed = run_capture(
                    command, console_path, timeout=timeout_seconds, env=env,
                    on_progress=observer)
            else:
                completed = runner(command, capture_output=True, text=True,
                                   encoding="utf-8", errors="replace",
                                   timeout=timeout_seconds,
                                   stdin=subprocess.DEVNULL, env=env)
            status["exit_code"] = completed.returncode
            console = _console_output(completed.stdout, completed.stderr)
        except subprocess.TimeoutExpired as exc:
            status["exit_code"] = None
            status["timed_out"] = True
            status["timeout_seconds"] = timeout_seconds
            status["error"] = (f"run exceeded {timeout_seconds}s timeout; "
                               "stopped before completion")
            console = _console_output(exc.output, exc.stderr)
        except Exception as exc:  # noqa: BLE001 - the status must be written
            status["exit_code"] = None
            status["error"] = f"{type(exc).__name__}: {exc}"
            console = ""
            if streamed and status.get("pid") is not None:
                status["requires_process_check"] = process_alive(status["pid"]) is not False
                if status["requires_process_check"]:
                    status["error"] += "; child termination could not be confirmed"
        if push_logs:
            if not streamed:
                console_path.write_text(console, encoding="utf-8")
            if name not in NO_ARTIFACT_COPY:
                status["state"] = "collecting_reports"
                status["current_stage"] = "collecting reports"
                status["updated_at"] = now_iso()
                if observer:
                    def collecting():
                        observer({"stage": "collecting reports",
                                  "elapsed_seconds": time.monotonic() - capture_started})
                    collecting()
                    _copy_artifacts(survey, out_dir, on_progress=collecting)
                else:
                    try:
                        write_status(out_dir, status)
                    except OSError as exc:
                        _say(f"{status['id']}: report-collection status could not be saved: "
                             f"{type(exc).__name__}: {exc}; keeping the observed child exit.", err=True)
                    _copy_artifacts(survey, out_dir)
            if name == "harmonization":
                _write_chain_status(survey, out_dir, runner)
        else:
            local = out_dir / "console.local.log"
            if not streamed:
                local.write_text(console, encoding="utf-8")
            status["note"] = ("--status-only: the console log stays on "
                             "this machine at " + str(local))
            if reports is not None:
                status["note"] += ("; the command's own reports stay at "
                                   + str(reports))


def _write_chain_status(survey: Path, out_dir: Path, runner) -> None:
    """Copy the chain-status screen into the result as status.txt.

    The mailbox reader then sees where the chain stands without
    opening the survey. The capture goes through the same runner as
    the main run, so a test's fake runner records it and nothing
    real spawns. A capture problem writes one sentence and never
    fails the run.
    """
    module = REPO / "Codes" / "harmonization" / "harmonize.py"
    command = [sys.executable, str(module), str(survey),
               "--status", "--plain"]
    run = runner if runner is not None else subprocess.run
    try:
        completed = run(command, capture_output=True, text=True,
                        encoding="utf-8", errors="replace",
                        timeout=300, stdin=subprocess.DEVNULL)
        text = completed.stdout or ""
        if completed.stderr:
            text += completed.stderr
        (out_dir / "status.txt").write_text(text, encoding="utf-8")
    except Exception as exc:  # noqa: BLE001 - the run already finished
        _say(f"status.txt could not be written: {exc}", err=True)


def _copy_artifacts(survey: Path, out_dir: Path, on_progress=None) -> None:
    """Copy the run's own reports beside the console output."""
    # Prep has already released its temporary drive. Use a fresh mapping
    # so reports it wrote through short paths can still be read here.
    with short_output_path(survey) as source:
        _copy_artifacts_from(source, out_dir, on_progress)


def _copy_artifacts_from(survey: Path, out_dir: Path, on_progress=None) -> None:
    artifacts = out_dir / "artifacts"
    copied: dict[Path, Path] = {}
    last_progress = time.monotonic()
    # Yield files as they are found; sorting first hides all progress until
    # the entire (possibly cloud-backed) survey has been traversed.
    for path in survey.rglob("*"):
        if on_progress and time.monotonic() - last_progress >= 1:
            on_progress()
            last_progress = time.monotonic()
        python_profile_log = (path.name.endswith("_python_engine.log")
                              and path.parent.name == "logs"
                              and path.parent.parent.name == "varprofile")
        if (path.name in ARTIFACT_NAMES or python_profile_log) and path.is_file():
            rel = path.relative_to(survey)
            target = artifacts / Path(*rel.parts[-3:])
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copy2(path, target)
            except OSError:
                continue
            # Only the last successful copy exists if the legacy layout collides.
            copied = {source: destination for source, destination in copied.items()
                      if destination != target}
            copied[Path(os.path.abspath(path))] = target
    _rewrite_label_summary_links(copied)


def _rewrite_label_summary_links(copied: dict[Path, Path]) -> None:
    """Point copied summaries at copied reports; leave survey files untouched."""
    for source, destination in copied.items():
        if source.name != "label-summary.md":
            continue

        def rewrite(match: re.Match) -> str:
            try:
                link = urlsplit(match.group(1))
            except ValueError:
                return match.group(0)
            if link.scheme or link.netloc or not link.path:
                return match.group(0)
            relative = unquote(link.path)
            if relative.startswith(("/", "\\")) or Path(relative).anchor:
                return match.group(0)
            original = Path(os.path.abspath(source.parent / relative))
            target = copied.get(original)
            if target is None:
                return match.group(0)
            adjusted = os.path.relpath(target, destination.parent).replace(os.sep, "/")
            url = urlunsplit(("", "", quote(adjusted, safe="/"), link.query, link.fragment))
            return f"]({url})"

        try:
            text = destination.read_text(encoding="utf-8")
            adjusted = re.sub(r"\]\(([^\s)]+)\)", rewrite, text)
            if adjusted != text:
                destination.write_text(adjusted, encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            print(f"Label summary links remain survey-local: {type(exc).__name__}: {exc}")


def _write_brief(out_dir: Path) -> None:
    """Summarize the result into brief.md before it is committed.

    A digest fault must not stop the tick: the result still carries
    status.json and console.log, so the error is only printed. The
    import sits inside the function so a broken or missing digest
    module cannot stop the watcher from starting.
    """
    try:
        import digest
        digest.write_brief(out_dir)
    except Exception as exc:  # noqa: BLE001 - the tick must go on
        _say(f"could not write brief.md for {out_dir.name}: "
             f"{type(exc).__name__}: {exc}", err=True)


def _git_capture(*args: str) -> subprocess.CompletedProcess:
    """Run git the unattended way, and capture what it prints.

    GIT_ASK_YESNO=false: on Windows, git asks "Deletion of directory
    failed. Should I try again?" when another program holds a lock on
    a file git is tidying up. The repository once lived in a
    OneDrive-synced folder and hit exactly this; any sync client or
    virus scanner can do the same. A scheduled tick has nobody to
    answer, so git must take no and move on; the leftover is
    harmless. gc.auto=0 skips that tidy-up during ticks entirely.
    A person runs git gc by hand when needed.
    """
    env = {**os.environ, "GIT_ASK_YESNO": "false",
           "GIT_TERMINAL_PROMPT": "0"}
    command = ["git", "-c", "gc.auto=0", *args]
    timeout = 5 if _tick is not None and _tick.progress_git else GIT_TIMEOUT_SECONDS
    try:
        return subprocess.run(command, cwd=REPO, env=env, capture_output=True,
                              text=True, encoding="utf-8", errors="replace",
                              timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(command, 124, "",
                                           f"git exceeded {timeout}s; delivery is pending\n")
    except OSError as exc:
        return subprocess.CompletedProcess(command, 127, "", str(exc) + "\n")


def _git_output(*args: str) -> tuple[int, str]:
    """Run git, show its output, log it, and return (code, stdout).

    Each non-empty output line goes into the log as
    "git <subcommand>: <line>". A nonzero exit also logs
    "git <subcommand> exited <code>".
    """
    done = _git_capture(*args)
    sub = next((arg for arg in args if not arg.startswith("-")), "git")
    for text, stream in ((done.stdout, sys.stdout),
                         (done.stderr, sys.stderr)):
        if not text:
            continue
        _echo(text if text.endswith("\n") else text + "\n", stream)
        lines = [f"git {sub}: {line}" for line in text.splitlines()
                 if line.strip()]
        if lines:
            _log("\n".join(lines))
    if done.returncode != 0:
        _log(f"git {sub} exited {done.returncode}")
    return done.returncode, done.stdout or ""


def _git(*args: str) -> int:
    """Run git the unattended way (see _git_capture). Returns the code."""
    return _git_output(*args)[0]


def _write_heartbeat(text: str) -> None:
    """One line of proof that the robot ticked. Local only, never pushed.

    The write goes to a scratch file first and then replaces the real
    one in a single step, so a reader (or the sync client) never sees
    a half-written heartbeat.
    """
    if _tick is not None:
        _tick.heartbeat = text
    try:
        stamp = datetime.now(timezone.utc).astimezone().isoformat(
            timespec="seconds")
        scratch = HEARTBEAT.with_name(HEARTBEAT.name + ".tmp")
        scratch.write_text(f"last tick: {stamp}\n{text}\n",
                           encoding="utf-8")
        os.replace(scratch, HEARTBEAT)
    except OSError as exc:
        _say(f"could not write the heartbeat: {exc}", err=True)


def _acquire_lock():
    """Take the one-tick-at-a-time lock, or return None.

    A tick killed mid-run (power loss, a forced stop) skips its
    cleanup and leaves the lock behind, and every later tick would
    bounce off it forever. So a lock older than the run limit plus a
    margin counts as abandoned and is removed. A live long tick
    refreshes the lock's timestamp between requests, so it is never
    mistaken for a dead one.
    """
    for _ in range(2):
        try:
            return LOCK.open("x")
        except FileExistsError:
            try:
                age = time.time() - LOCK.stat().st_mtime
            except OSError:
                continue  # the lock vanished under us; try once more
            if age <= RUN_TIMEOUT_SECONDS + 600:
                return None
            _say("removing an abandoned lock; a previous tick died "
                 "holding it.")
            LOCK.unlink(missing_ok=True)
    return None


def _commit_results() -> bool:
    outcome = commit_saved_results(
        REPO, RESULTS, git_capture=_git_capture, git=_git,
        stage_machine_log=_stage_machine_log_safely,
        settle_machine_log=_settle_machine_log)
    if not outcome.ok:
        _say(f"results are saved locally; delivery pending: {outcome.error}", err=True)
    return outcome.ok


def _push_results() -> bool:
    outcome = push_pending_commits(git_capture=_git_capture, push=_push)
    if not outcome.ok:
        _say(f"results are saved locally; delivery pending: {outcome.error}", err=True)
    return outcome.ok


def _recover_incomplete_results() -> bool:
    """Keep interrupted output without repeating a potentially billable run."""
    if not _recover_pending_statuses():
        return False
    ready = True
    for path in sorted(RESULTS.glob("*/status.json")):
        try:
            status = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if (not isinstance(status, dict) or
                not (is_active(status) or status.get("requires_process_check")) or
                status.get("machine") != platform.node()):
            continue
        identities = [status.get("watcher_pid"), status.get("pid")]
        states = [process_alive(pid) for pid in identities if pid is not None]
        if not states or any(alive is not False for alive in states):
            _say(f"{path.parent.name}: the earlier process is alive or could not "
                 "be checked; no new work will start.", err=True)
            ready = False
            continue
        status.update(state="interrupted", exit_code=None, finished_at=now_iso(),
                      updated_at=now_iso(), error="The watcher stopped before "
                      "recording a final result. Saved output may be incomplete; "
                      "this request was not automatically restarted.",
                      requires_process_check=False)
        write_status(path.parent, status)
        if status.get("push_logs", True):
            _write_brief(path.parent)
        _say(f"{path.parent.name}: retained interrupted output; no automatic rerun.")
    return ready


def _recover_pending_statuses() -> bool:
    """Publish the last intact snapshot that a Windows file lock held back."""
    ready = True
    for scratch in sorted(RESULTS.glob("*/.status.json.tmp")):
        try:
            if scratch.is_symlink() or scratch.stat().st_size > 1024 * 1024:
                continue
            status = json.loads(scratch.read_text(encoding="utf-8"))
            if (not isinstance(status, dict) or status.get("id") != scratch.parent.name
                    or status.get("machine") != platform.node()
                    or status.get("state") not in {"running", "collecting_reports", "completed", "failed", "interrupted"}):
                continue
            stamp = datetime.fromisoformat(status["updated_at"])
            path = scratch.parent / "status.json"
            if path.exists():
                current = json.loads(path.read_text(encoding="utf-8"))
                if (not isinstance(current, dict) or current.get("id") != status["id"]
                        or current.get("machine") != status["machine"]
                        or current.get("started_at") != status.get("started_at")):
                    continue
                if datetime.fromisoformat(current["updated_at"]) > stamp:
                    continue
            if not is_active(status) and not status.get("finished_at"):
                continue
            write_status(scratch.parent, status)
            if not is_active(status) and status.get("push_logs", True):
                _write_brief(scratch.parent)
            _say(f"{status['id']}: recovered saved {status['state']} status; no automatic rerun.")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            _say(f"{scratch.parent.name}: saved status cannot be recovered yet: "
                 f"{type(exc).__name__}: {exc}; no new work will start.", err=True)
            ready = False
    return ready


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--status-only", action="store_true",
                        help="Push status.json and the machine log "
                             "runs/watcher/<machine>.log. The console "
                             "log, the reports, the artifacts, and "
                             "watcher.log stay on this machine.")
    parser.add_argument("--no-git", action="store_true",
                        help="Process requests already on disk; no pull, "
                             "no push (for tests and dry tries).")
    args = parser.parse_args(argv)

    # One watcher at a time: overlapping scheduler ticks must not run
    # the same request twice.
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    lock = _acquire_lock()
    if lock is None:
        _say("another tick is still running; leaving.")
        return 0
    _open_tick()
    _tick.publish_progress = not args.no_git
    crashed = False
    try:
        _write_heartbeat("tick in progress.")
        if not _recover_incomplete_results():
            _write_heartbeat("previous run recovery cannot safely finish yet; "
                             "no new work started")
            return 1
        if not args.no_git:
            # An interrupted reconciliation may otherwise prevent the saved
            # result commit that must precede our next pull.
            _abort_stale_rebase()
        if not args.no_git and not _commit_results():
            _write_heartbeat("saved results could not be committed; delivery pending")
            return 1
        if not args.no_git and not _pull():
            _say("git pull failed; not running anything on a stale tree.",
                 err=True)
            _write_heartbeat("git pull failed; did not run.")
            return 1
        delivery_ok = True
        if not args.no_git:
            delivery_ok = _push_results()
        ran = []
        failed = False
        for request in pending_requests():
            _begin_request()
            _say(f"running {request['id']} ...")
            status = run_request(request,
                                 push_logs=not args.status_only)
            if status.get("timed_out"):
                word = f"timed out: {status.get('error')}"
            elif status.get("refused"):
                word = f"refused: {status['refused']}"
            elif status.get("error"):
                word = f"failed: {status['error']}"
            elif status.get("exit_code") is not None:
                word = f"exit {status['exit_code']}"
            else:
                word = "incomplete: no exit code"
            if status.get("status_write_pending"):
                word += "; final status publication pending"
            failed = failed or status.get("exit_code") != 0 or bool(
                status.get("timed_out") or status.get("refused")
                or status.get("error"))
            _say(f"  {word}")
            out_dir = RESULTS / request["id"]
            # The watcher log is written before the brief, so the
            # brief can quote it, and again after the brief, so it
            # also holds a brief failure.
            _write_result_log(out_dir, local_only=args.status_only)
            if not args.status_only:
                # A brief quotes console lines and report numbers, so
                # --status-only (keep the logs local) skips it too.
                if not status.get("status_write_pending"):
                    _write_brief(out_dir)
                _write_result_log(out_dir, local_only=False)
            _end_request()
            ran.append((request["id"], word))
            if status.get("status_write_pending"):
                delivery_ok = False
                _say("the final status could not be published; its saved snapshot "
                     "will be retried before further requests start.", err=True)
                break
            if status.get("requires_process_check"):
                failed = True
                delivery_ok = False
                # Only the snapshot path is safe with a possibly live child:
                # normal push recovery may pull/rebase and replace its code.
                _publish_progress(out_dir, not args.status_only)
                _say("the command's process could not be confirmed stopped; "
                     "no further requests will start.", err=True)
                break
            if not args.no_git:
                # Save each completed request before pulling/rebasing. An
                # earlier progress snapshot may already have tracked its log.
                committed = _commit_results()
                delivered = _push_results() if committed else False
                delivery_ok = committed and delivered
            try:
                os.utime(LOCK)  # a long tick must not look abandoned
            except OSError:
                pass
        summary = "; ".join(f"{rid}: {word}" for rid, word in ran)
        if ran:
            _write_heartbeat(f"processed {summary}" + (
                "; results saved locally; GitHub delivery pending" if not delivery_ok else ""))
        else:
            _say("nothing to run.")
            _write_heartbeat("nothing to run.")
            if not args.no_git:
                log_delivered = _ship_log_only()
                delivery_ok = delivery_ok and log_delivered
                if not delivery_ok:
                    _write_heartbeat("nothing to run; GitHub delivery pending")
    except Exception as exc:
        crashed = True
        # The heartbeat must not miss the one outcome it exists for.
        _write_heartbeat(f"tick crashed: {type(exc).__name__}: {exc}")
        # The interpreter prints the traceback when the error leaves
        # main(). So the traceback goes into the log only, and the
        # window does not show it twice.
        _log(traceback.format_exc().rstrip())
        raise
    finally:
        _close_tick()
        if crashed and not args.no_git:
            # A crash skips the normal ship. The log still goes to the
            # other machine, so the reason for the crash reaches it.
            # The ship comes after the tick end line, so the crashed
            # tick ships whole in this tick.
            _ship_log_only()
        lock.close()
        LOCK.unlink(missing_ok=True)
    return 1 if failed or not delivery_ok else 0


if __name__ == "__main__":
    raise SystemExit(main())
