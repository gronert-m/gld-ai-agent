#!/usr/bin/env python3
"""Show the state of the runs/ mailbox, from local files only.

    python3 mailbox_status.py
    python3 mailbox_status.py --watcher 50

Four sections: the pending requests (with their age), the arrived
results (with the one-line verdict from each brief.md), the watcher
log that each laptop pushed, and the watcher's heartbeat. The script
reads files and never runs git, so it is safe on any machine at any
time.

The watcher log section reads runs/watcher/<machine>.log. The laptop
commits that file, so it arrives with a pull. It is the only record
on the Mac of a tick that failed before it could push a result. For
each machine the section shows the age of the last "=== tick start
===" line and the last 15 lines. The --watcher flag changes the
number of lines. The laptop does not copy a quiet tick (a clean pull
and nothing to run), so the last tick in the file can be older than
the laptop's real last tick.

Two machines share the mailbox through git, and this script cannot
see past the local checkout. So every request and result line is true
"as of the last pull": the laptop may hold newer ones. The heartbeat
file (runs/.last_tick.txt) is written by the watcher and never
pushed. On a machine that runs no watcher the file does not exist,
and that absence means "this machine runs no watcher", never "the
watcher is dead". The header reports the age of .git/FETCH_HEAD, when
one exists, so the reader knows how stale "the last pull" is.
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime
from pathlib import Path

from digest import timeout_reason
from run_progress import is_active

REPO = Path(__file__).resolve().parents[2]

# How many arrived results the report lists, newest first.
RESULTS_SHOWN = 10

# How many of the last lines of each machine log the report shows.
WATCHER_LINES_SHOWN = 15

# The first line of every tick in a watcher log, after the time.
TICK_START = "=== tick start ==="

NO_WATCHER_LOG = ("No watcher log has arrived yet. It appears after the "
                  "laptop runs the new watcher and pushes.")


def _age_words(seconds: float) -> str:
    """A time span in words: 45s, 3m, 2h 5m, 3d."""
    seconds = max(0, int(seconds))
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m"
    if seconds < 48 * 3600:
        return f"{seconds // 3600}h {(seconds % 3600) // 60}m"
    return f"{seconds // 86400}d"


def _parse_when(value) -> float | None:
    try:
        return datetime.fromisoformat(str(value)).timestamp()
    except (TypeError, ValueError):
        return None


def _load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _fetch_head(repo: Path) -> Path | None:
    """The FETCH_HEAD file for this checkout, without running git.

    .git is a folder in a plain clone and a one-line "gitdir: <path>"
    file in a worktree. A worktree keeps its own FETCH_HEAD inside
    its private gitdir; when that is absent the shared common dir may
    hold one (its path sits in the gitdir's commondir file).
    """
    dot_git = repo / ".git"
    if dot_git.is_dir():
        candidate = dot_git / "FETCH_HEAD"
        return candidate if candidate.exists() else None
    if dot_git.is_file():
        try:
            text = dot_git.read_text(encoding="utf-8").strip()
        except OSError:
            return None
        if not text.startswith("gitdir:"):
            return None
        gitdir = Path(text.split(":", 1)[1].strip())
        candidate = gitdir / "FETCH_HEAD"
        if candidate.exists():
            return candidate
        common = gitdir / "commondir"
        if common.exists():
            try:
                rel = common.read_text(encoding="utf-8").strip()
            except OSError:
                return None
            candidate = (gitdir / rel).resolve() / "FETCH_HEAD"
            if candidate.exists():
                return candidate
    return None


def _pending_lines(repo: Path, now: float) -> list[str]:
    requests_dir = repo / "runs" / "requests"
    results_dir = repo / "runs" / "results"
    lines: list[str] = []
    if not requests_dir.is_dir():
        return lines
    for path in sorted(requests_dir.glob("*.json")):
        request = _load_json(path)
        if not isinstance(request, dict):
            lines.append(f"- {path.name}: does not parse.")
            continue
        run_id = str(request.get("id") or path.stem)
        if (results_dir / run_id / "status.json").exists():
            continue
        asked = _parse_when(request.get("requested_at"))
        if asked is None:
            try:
                asked = path.stat().st_mtime
            except OSError:
                asked = now
        who = request.get("requested_by")
        tail = f" (requested by {who})" if who else ""
        lines.append(f"- {run_id}: waiting for "
                     f"{_age_words(now - asked)}{tail}")
    return lines


def _brief_verdict(result_dir: Path) -> str:
    """The first content line of brief.md, or a placeholder."""
    brief = result_dir / "brief.md"
    if not brief.exists():
        return "(no brief.md in this result)"
    try:
        text = brief.read_text(encoding="utf-8")
    except OSError:
        return "(brief.md is unreadable)"
    for line in text.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            return stripped
    return "(brief.md is empty)"


def _result_lines(repo: Path, now: float) -> list[str]:
    results_dir = repo / "runs" / "results"
    lines: list[str] = []
    if not results_dir.is_dir():
        return lines
    folders = sorted((p for p in results_dir.iterdir() if p.is_dir()
                      and not is_active(_load_json(p / "status.json"))),
                     key=lambda p: p.name, reverse=True)
    for folder in folders[:RESULTS_SHOWN]:
        status = _load_json(folder / "status.json")
        if isinstance(status, dict):
            finished = _parse_when(status.get("finished_at"))
            age = (f", {_age_words(now - finished)} ago"
                   if finished else "")
            timed_out = timeout_reason(status)
            if status.get("state") == "interrupted":
                word = "interrupted"
            elif timed_out:
                word = "timed out"
            elif status.get("error"):
                word = "failed"
            elif status.get("refused"):
                word = "refused"
            elif status.get("exit_code") is not None:
                word = f"exit {status['exit_code']}"
            else:
                word = "no exit code"
            lines.append(f"- {folder.name}: {word}{age}")
        else:
            lines.append(f"- {folder.name}: no readable status.json "
                         "(incomplete or in progress)")
        if isinstance(status, dict) and status.get("state") == "interrupted":
            lines.append("  " + str(status.get("error") or "The run did not finalize."))
        elif isinstance(status, dict) and timeout_reason(status):
            # Saved briefs from older versions can wrongly say nothing ran.
            lines.append(f"  {timeout_reason(status)}. The run is incomplete.")
        else:
            lines.append(f"  {_brief_verdict(folder)}")
    hidden = len(folders) - RESULTS_SHOWN
    if hidden > 0:
        lines.append(f"- and {hidden} older result(s) not listed.")
    return lines


def _active_lines(repo: Path, now: float) -> list[str]:
    lines = []
    for path in sorted((repo / "runs" / "results").glob("*/status.json")):
        status = _load_json(path)
        if not is_active(status):
            continue
        updated = _parse_when(status.get("updated_at"))
        age = f"{_age_words(now - updated)} ago" if updated else "time unavailable"
        phase = ("collecting reports" if status.get("state") == "collecting_reports"
                 else "running")
        lines.append(f"- {path.parent.name}: {phase} at last update ({age}).")
        if status.get("current_stage"):
            lines.append(f"  Last reported stage: {status['current_stage']}")
        output = _parse_when(status.get("last_output_at"))
        if output is not None:
            lines.append(f"  Last console change: {_age_words(now - output)} ago.")
        else:
            lines.append("  No console output was recorded yet.")
        if status.get("last_output"):
            lines.append(f"  Last output: {status['last_output']}")
        if any(status.get(key) for key in ("stage_truncated", "last_output_truncated",
                                           "output_scan_truncated")):
            lines.append("  The preview is shortened; read console.log for the full output.")
        lines.append("  Silence alone does not prove the command is stuck; "
                     "this is a saved observation, not a live connection.")
    return lines


def _heartbeat_lines(repo: Path, now: float) -> list[str]:
    beat = repo / "runs" / ".last_tick.txt"
    if not beat.exists():
        return ["No heartbeat on this machine; the watcher and its "
                "heartbeat live on the laptop."]
    try:
        text = beat.read_text(encoding="utf-8").strip()
        age = _age_words(now - beat.stat().st_mtime)
    except OSError:
        return ["The heartbeat file exists but cannot be read."]
    lines = [f"Written {age} ago:"]
    lines += [f"  {line}" for line in text.splitlines()]
    return lines


def _last_tick_words(entries: list[str], now: float) -> str:
    """The age of the last tick start line in one machine log.

    Each line starts with the laptop's local time, "<ISO time> <text>".
    A time with a zone offset gives an exact age. A time with no
    offset is read in this machine's zone, and the words say so.
    """
    for entry in reversed(entries):
        head, _, text = entry.partition(" ")
        if text.strip() != TICK_START:
            continue
        try:
            when = datetime.fromisoformat(head)
        except ValueError:
            continue
        zoned = when.tzinfo is not None
        seconds = now - when.timestamp()
        if seconds < -120:
            words = (f"the last tick start is dated "
                     f"{_age_words(-seconds)} after this machine's "
                     "clock; the two clocks disagree")
        else:
            words = f"the last tick start was {_age_words(seconds)} ago"
        if not zoned:
            words += (" (the log records no time zone, so the age uses "
                      "this machine's zone)")
        return words + "."
    return "the log holds no tick start line."


def _watcher_log_lines(repo: Path, now: float, shown: int) -> list[str]:
    """One block per runs/watcher/<machine>.log: its age and last lines."""
    folder = repo / "runs" / "watcher"
    logs = (sorted(p for p in folder.glob("*.log") if p.is_file())
            if folder.is_dir() else [])
    if not logs:
        return [NO_WATCHER_LOG]
    lines = ["The laptop commits this log, so it shows the state as of "
             "the last pull. A quiet tick (a clean pull and nothing to "
             "run) is not copied, so the last tick here can be older "
             "than the laptop's real last tick."]
    for path in logs:
        lines.append("")
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            lines.append(f"Machine {path.stem}: the log file exists but "
                         "cannot be read.")
            continue
        entries = text.splitlines()
        if not entries:
            lines.append(f"Machine {path.stem}: the log file is empty.")
            continue
        lines.append(f"Machine {path.stem}: "
                     + _last_tick_words(entries, now))
        tail = entries[-shown:] if shown > 0 else []
        if tail:
            lines.append(f"Last {len(tail)} of {len(entries)} line(s):")
            lines += [f"  {entry}" for entry in tail]
    return lines


def status_text(repo: Path | None = None,
                now: float | None = None,
                watcher_lines: int = WATCHER_LINES_SHOWN) -> str:
    """The whole mailbox report, as plain text."""
    repo = Path(repo) if repo else REPO
    now = time.time() if now is None else now

    fetched = _fetch_head(repo)
    if fetched is not None:
        try:
            fetch_line = ("Last git fetch on this machine: "
                          + _age_words(now - fetched.stat().st_mtime)
                          + " ago.")
        except OSError:
            fetch_line = "The fetch record cannot be read."
    else:
        fetch_line = "No git fetch is recorded on this machine."

    lines = ["# Mailbox status", "",
             "Read from local files only. The requests and results "
             "show the state as of the last pull; the other machine "
             "may hold newer ones.",
             fetch_line, ""]

    pending = _pending_lines(repo, now)
    lines.append("## Pending requests (as of the last pull)")
    lines += pending or ["(none)"]
    lines.append("")

    lines.append("## Runs in progress (as of the last update)")
    lines += _active_lines(repo, now) or ["(none)"]
    lines.append("")

    results = _result_lines(repo, now)
    lines.append("## Arrived results, newest first "
                 "(as of the last pull)")
    lines += results or ["(none)"]
    lines.append("")

    lines.append("## Watcher log (laptop, as of its last push)")
    lines += _watcher_log_lines(repo, now, watcher_lines)
    lines.append("")

    lines.append("## Watcher heartbeat (local file, never pushed)")
    lines += _heartbeat_lines(repo, now)
    return "\n".join(lines).rstrip() + "\n"


def _line_count(value: str) -> int:
    """A --watcher value: a whole number, zero or more."""
    try:
        count = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"{value!r} is not a whole number") from None
    if count < 0:
        raise argparse.ArgumentTypeError(
            f"{count} is below zero; give zero or more lines")
    return count


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", default=None,
                        help="Repository root (default: this "
                             "checkout).")
    parser.add_argument("--watcher", type=_line_count,
                        default=WATCHER_LINES_SHOWN, metavar="N",
                        help="Show the last N lines of each machine's "
                             "watcher log (default: "
                             f"{WATCHER_LINES_SHOWN}).")
    args = parser.parse_args(argv)
    print(status_text(Path(args.repo) if args.repo else None,
                      watcher_lines=args.watcher), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
