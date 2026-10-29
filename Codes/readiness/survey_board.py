#!/usr/bin/env python3
"""The survey board: one row per survey, read from what already exists.

The board answers "where does each survey stand" for one survey or for a
contributor root that holds many. It reads the run logs, the doc-review
reports and the completeness reports. The readiness logs and reports are
in Work/harmonization-readiness. The label completeness reports and the
prep log are harmonization-prep's, in Work/harmonization-prep. It makes
no model call. It writes nothing into any survey. The only file it writes
is board.md, into --out.

The board reads three kinds of state, and it names each honestly:

  * "never run" means the log holds no run entry for that check.
  * "unreadable right now" means a report file exists but does not parse.
    doc_check_screen.json and data_check.json are written with a plain
    write_text, so a read during a run can see a truncated file. That
    survey has history, so the board must not call it "never run".
  * A state word (OK, PROCEED, REVIEW, ...) is rendered exactly as the
    check recorded it. The board never rewords a gate state.

The .jsonl logs are safe to read during a run. Each entry is one appended
line, and runlog.read_entries skips a partial line. The log columns stay
truthful even while a run writes.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import runlog  # noqa: E402

# The same folder name run_readiness.OUT_DIRNAME declares. Spelled here so
# an import of this module never runs run_readiness's setup code.
OUT_DIRNAME = "harmonization-readiness"
# harmonization-prep's own folder (prep_paths.PREP_DIRNAME), spelled here
# for the same reason. A test holds the names together.
PREP_DIRNAME = "harmonization-prep"
# A file that only prep writes (prep_paths.PREP_MARKERS).
PREP_MARKERS = ("dataset-classification.json", "assembly-plan.json",
                "assembly.do", "label-summary.md")

# A contributor root is two levels deep: root/<country>/<survey>. The cap
# stops a walk into an unrelated deep tree.
MAX_DEPTH = 3

BOARD_FILENAME = "board.md"


# --- finding the surveys --------------------------------------------------

def is_survey(folder: Path) -> bool:
    """A folder counts as a survey when it holds a *_M or *_A_GLD child,
    or an existing Work folder. Any other folder is not a survey."""
    try:
        children = list(folder.iterdir())
    except OSError:
        return False
    for child in children:
        if not child.is_dir():
            continue
        if child.name.endswith("_M") or child.name.endswith("_A_GLD"):
            return True
        if child.name == "Work":
            return True
    return False


def discover_surveys(root: Path, depth: int = MAX_DEPTH) -> list[Path]:
    """Every survey at or under ``root``, sorted by path.

    A folder that is neither a survey nor a container of surveys renders
    nothing. A country folder printed as "never run" would be a false row.
    """
    if is_survey(root):
        return [root]
    if depth <= 0:
        return []
    found: list[Path] = []
    try:
        children = sorted(p for p in root.iterdir() if p.is_dir())
    except OSError:
        return []
    for child in children:
        # A dot folder such as .git is bookkeeping, never a survey or a
        # container of surveys.
        if child.name.startswith("."):
            continue
        found.extend(discover_surveys(child, depth - 1))
    return found


# --- resolving the metadata, read-only ------------------------------------

def resolve_work_folder(survey: Path) -> Path:
    """Where the pipeline's Work folder lives. Never created here.

    run_readiness.find_work_folder makes this same choice and then calls
    mkdir. The board repeats the choice instead of calling that function,
    because a board pass over a never-run survey must not write a Work
    folder into it. The sort must stay identical to find_work_folder's
    lexicographic sort, so the board reads the folder the pipeline writes.
    """
    harm = sorted(p for p in survey.iterdir()
                  if p.is_dir() and p.name.endswith("_A_GLD"))
    if harm:
        return harm[-1] / "Work"
    return survey / "Work"


def stale_work_note(survey: Path, work: Path) -> str:
    """A note when old metadata sits at <survey>/Work.

    A survey that gained its _A_GLD folder later can hold old metadata
    under <survey>/Work. The pipeline no longer writes there. The board
    reads the current location and points at the stale one.
    """
    old = survey / "Work" / OUT_DIRNAME
    if work != survey / "Work" and old.is_dir():
        return (f"stale metadata under {survey.name}/Work/{OUT_DIRNAME}; "
                f"the pipeline now writes under {work.parent.name}/Work")
    return ""


def old_prep_note(work: Path) -> str:
    """A note when prep outputs sit only in the old place.

    Until 2026-09-19 prep wrote into Work/harmonization-readiness/metadata.
    It writes into Work/harmonization-prep now, and the board reads the
    label counts there. The old files stay, and the board says so.
    """
    def has(folder: Path) -> bool:
        return any((folder / name).is_file() for name in PREP_MARKERS)

    if has(work / PREP_DIRNAME) or not has(work / OUT_DIRNAME / "metadata"):
        return ""
    return (f"prep outputs only in the old place, Work/{OUT_DIRNAME}/metadata; "
            f"run harmonization-prep again to write them in Work/{PREP_DIRNAME}")


# --- reading one file, three honest outcomes ------------------------------

def load_json(path: Path) -> tuple[str, dict[str, Any] | None]:
    """Read one report file. Returns (status, value).

    status is "ok", "missing", or "unreadable". "unreadable" covers a file
    that exists but does not parse, and a file whose content is not a JSON
    object. Both usually mean a run is writing the file now.
    """
    if not path.is_file():
        return "missing", None
    try:
        value = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except ValueError:
        return "unreadable", None
    if not isinstance(value, dict):
        return "unreadable", None
    return "ok", value


# --- the columns ----------------------------------------------------------

def last_run_entry(entries: list[dict[str, Any]],
                   check_name: str) -> dict[str, Any] | None:
    """The newest run entry of ONE named check, or None.

    The data log holds run entries from more than one check, and an entry
    can carry no state. The newest run entry without the name filter
    would then blank the data column.
    run_harmonization_prep.last_check_state filters the same way for the
    same reason.
    """
    matches = [e for e in entries
               if e.get("kind") == "run" and e.get("check") == check_name]
    return matches[-1] if matches else None


def state_cell(entry: dict[str, Any] | None) -> str:
    """The recorded state word, untouched, or "never run"."""
    if entry is None:
        return "never run"
    state = entry.get("state")
    return str(state) if state else "run recorded, no state"


def actions_cell(docreview_dir: Path) -> str:
    """Pending proposed actions and HR files, from the doc-review reports."""
    p_status, proposed = load_json(docreview_dir / "proposed_actions.json")
    s_status, screen = load_json(docreview_dir / "doc_check_screen.json")
    if "unreadable" in (p_status, s_status):
        return "unreadable right now"
    if proposed is None and screen is None:
        return "-"
    parts: list[str] = []
    if proposed is not None:
        actions = proposed.get("actions")
        count = len(actions) if isinstance(actions, list) else 0
        parts.append(f"{count} proposed")
    if screen is not None:
        rows = screen.get("rows")
        hr = sum(1 for r in rows if r.get("action") == "HR") \
            if isinstance(rows, list) else 0
        parts.append(f"{hr} HR")
    return ", ".join(parts)


def completeness_cell(metadata_dir: Path) -> str:
    """Unresolved label counts, summed across BOTH layouts.

    The folder is harmonization-prep's own, Work/harmonization-prep. One
    dataset puts the report at variable_completeness.json there. Several
    datasets put one report per dataset under
    variable_completeness/<mirrored dataset path>/. A board that
    reads only the flat file shows a multi-dataset survey as having no
    completeness data, so this reads both and sums counts["unresolved"].
    """
    files: list[Path] = []
    flat = metadata_dir / "variable_completeness.json"
    if flat.is_file():
        files.append(flat)
    nested_root = metadata_dir / "variable_completeness"
    if nested_root.is_dir():
        files.extend(sorted(nested_root.rglob("variable_completeness.json")))
    if not files:
        return "-"
    unresolved = 0
    unreadable = 0
    for path in files:
        status, report = load_json(path)
        if status != "ok":
            unreadable += 1
            continue
        counts = report.get("counts")
        if isinstance(counts, dict):
            try:
                unresolved += int(counts.get("unresolved") or 0)
            except (TypeError, ValueError):
                pass
    if unreadable:
        return "unreadable right now"
    cell = f"{unresolved} unresolved"
    if len(files) > 1:
        cell += f" across {len(files)} datasets"
    return cell


def investigations_cell(metadata_dir: Path) -> str:
    """Merge investigation pairs from merge_investigations.json.

    A pair is verified when any hypothesis outcome is "verified",
    dead-ended when every recorded hypothesis is "dead_end", and open
    otherwise. The counts are additive, so a verified pair stays
    visible beside an open one.
    """
    status, blob = load_json(metadata_dir / "merge_investigations.json")
    if status == "unreadable":
        return "unreadable right now"
    if blob is None:
        return "-"
    pairs = blob.get("investigations")
    if not isinstance(pairs, list) or not pairs:
        return "-"
    verified = dead = open_count = 0
    for pair in pairs:
        if not isinstance(pair, dict):
            continue
        hypotheses = pair.get("hypotheses")
        outcomes = [h.get("outcome") for h in hypotheses
                    if isinstance(h, dict)] \
            if isinstance(hypotheses, list) else []
        if "verified" in outcomes:
            verified += 1
        elif outcomes and all(o == "dead_end" for o in outcomes):
            dead += 1
        else:
            open_count += 1
    if verified + dead + open_count == 0:
        return "-"
    parts = []
    if verified:
        parts.append(f"{verified} verified")
    if dead:
        parts.append(f"{dead} dead-ended")
    if open_count:
        parts.append(f"{open_count} open")
    return ", ".join(parts)

def waived_cell(doc_run: dict[str, Any] | None) -> str:
    """The waived count the last doc-check run recorded.

    The board does not re-verify waivers. Re-verification hashes every
    waived file, which is slow over a synced portfolio. The column header
    labels the count "as of the last doc run". A waiver whose file changed
    later still counts, and the doc check flags the file. This cell cannot
    see that flag. CHANGED (2026-10-28, stale texts): this said that such a
    waiver is void, which was the rule before 2026-10-27.
    """
    if doc_run is None:
        return "-"
    waived = doc_run.get("waived")
    return str(waived) if waived else "0"


def newest_activity(metadata_dir: Path, docreview_dir: Path,
                    prep_dir: Path | None = None) -> str:
    """The newest UTC "at" across the logs, as a date.

    The data log and the doc log of the readiness folder, and the prep log
    of the prep folder when ``prep_dir`` is given.

    Log entries carry a reliable UTC stamp. Tree mtimes do not: sync
    clients rewrite them, and a whole-tree scan is slow over OneDrive. So
    this reads the logs first and falls back to the mtime of the few known
    report files only when both logs are absent. No survey-wide walk.
    """
    stamps: list[str] = []
    logs = [metadata_dir / f"{which}_log.jsonl" for which in ("data", "doc")]
    if prep_dir is not None:
        logs.append(prep_dir / "prep_log.jsonl")
    for log in logs:
        for entry in runlog.read_entries(log):
            at = entry.get("at")
            if isinstance(at, str) and at:
                stamps.append(at)
    if stamps:
        # The stamps are "%Y-%m-%dT%H:%M:%SZ", so max() is the newest.
        return max(stamps)[:10]
    known = [
        metadata_dir / "data_check.json",
        (prep_dir or metadata_dir) / "variable_completeness.json",
        metadata_dir / "waivers.json",
        docreview_dir / "doc_check_screen.json",
        docreview_dir / "proposed_actions.json",
    ]
    times = []
    for path in known:
        try:
            if path.is_file():
                times.append(path.stat().st_mtime)
        except OSError:
            continue
    if times:
        stamp = datetime.fromtimestamp(max(times), timezone.utc)
        return stamp.strftime("%Y-%m-%d")
    return "-"


# --- one row per survey ---------------------------------------------------

def read_survey(survey: Path) -> dict[str, str]:
    """One board row for one survey. Reading only; nothing is created."""
    work = resolve_work_folder(survey)
    out_root = work / OUT_DIRNAME
    metadata_dir = out_root / "metadata"
    docreview_dir = out_root / "docreview"
    prep_dir = work / PREP_DIRNAME

    data_entries = list(runlog.read_entries(metadata_dir / "data_log.jsonl"))
    doc_entries = list(runlog.read_entries(metadata_dir / "doc_log.jsonl"))
    data_run = last_run_entry(data_entries, "Data check")
    doc_run = last_run_entry(doc_entries, "Doc check")

    return {
        "survey": survey.name,
        "data": state_cell(data_run),
        "doc": state_cell(doc_run),
        "actions": actions_cell(docreview_dir),
        "unresolved": completeness_cell(prep_dir),
        "investigations": investigations_cell(metadata_dir),
        "waived": waived_cell(doc_run),
        "activity": newest_activity(metadata_dir, docreview_dir, prep_dir),
        "note": "; ".join(note for note in (stale_work_note(survey, work),
                                            old_prep_note(work)) if note),
    }


def build_board(paths: Iterable[Path | str]) -> list[dict[str, str]]:
    """One row per survey found under the given paths.

    Each path can be one survey folder or a container that holds surveys,
    such as a contributor root. The rows are dicts with the keys survey,
    data, doc, actions, unresolved, investigations, waived, activity,
    and note. Every value is a string. This function only reads.
    """
    rows: list[dict[str, str]] = []
    seen: set[Path] = set()
    for path in paths:
        for survey in discover_surveys(Path(path)):
            key = survey.resolve()
            if key in seen:
                continue
            seen.add(key)
            rows.append(read_survey(survey))
    return rows


# --- rendering ------------------------------------------------------------

_COLUMNS = [
    ("survey", "survey"),
    ("data", "data"),
    ("doc", "doc"),
    ("actions", "doc actions"),
    ("unresolved", "labels"),
    ("investigations", "merge inv. [2]"),
    ("waived", "waived [1]"),
    ("activity", "last activity"),
]

_LEGEND = [
    "The data column shows the words the data check recorded: "
    "OK, REVIEW, or NOTHING DELIVERED.",
    "The doc column shows the words the doc check recorded: "
    "PROCEED, REVIEW, BLOCKED, or NOT RUN.",
    '"never run" means the log holds no run entry for that check.',
    '"unreadable right now" means a report file exists but does not parse. '
    "A run may be writing it. Look again after the run.",
    'A "-" cell means the file for that column does not exist.',
    # CHANGED (2026-10-28, stale texts): the note said that the waiver of a
    # file that changed later is void. It still counts, with a flag.
    "[1] as of the last doc run. A waiver still counts when its file "
    "changes later, and the doc check then flags the file. This count does "
    "not show that flag.",
    "[2] merge investigation pairs from merge_investigations.json. "
    '"open" means a recorded hypothesis has not yet run.',
]


def render_board(rows: list[dict[str, str]]) -> str:
    """The board as plain Markdown text. The same text serves the CLI,
    the board.md file, and the chat tool."""
    built = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    lines = [
        "# Survey board",
        "",
        f"Built {built}. One row per survey. The board reads the existing "
        "reports and logs and writes nothing into any survey.",
        "",
    ]
    if not rows:
        lines += [
            "No surveys found. A folder counts as a survey when it holds "
            "a *_M or *_A_GLD child, or a Work folder.",
            "",
        ]
        return "\n".join(lines)

    widths = {key: len(header) for key, header in _COLUMNS}
    for row in rows:
        for key, _header in _COLUMNS:
            widths[key] = max(widths[key], len(row.get(key, "")))
    header = "| " + " | ".join(h.ljust(widths[k]) for k, h in _COLUMNS) + " |"
    rule = "|" + "|".join("-" * (widths[k] + 2) for k, _h in _COLUMNS) + "|"
    lines += [header, rule]
    for row in rows:
        lines.append("| " + " | ".join(
            row.get(k, "").ljust(widths[k]) for k, _h in _COLUMNS) + " |")
    lines.append("")
    for item in _LEGEND:
        lines.append(f"- {item}")
    notes = [(row["survey"], row["note"]) for row in rows if row.get("note")]
    if notes:
        lines += ["", "Survey notes:"]
        for survey, note in notes:
            lines.append(f"- {survey}: {note}")
    lines.append("")
    return "\n".join(lines)


# --- the short screen -----------------------------------------------------
# CHANGED (2026-10-02, screens build): the command prints a short table,
# and board.md keeps the full board with its legend (BRAINSTORM section
# 4.3). Owner, 2026-10-02: "can we please make it minialist sure, but it
# has to eb organized and colored". The screen says the words of the
# ladder (OK, REVIEW, BLOCKED, NOT RUN), the stored words stay in the logs
# and in board.md, and the time is local. GLD_SCREEN=long prints the full
# board as before.

_SCREEN_COLUMNS = [("survey", "survey"), ("data", "data"), ("doc", "doc"),
                   ("labels", "labels"), ("waived", "waived [1]"),
                   ("activity", "last activity")]
# CHANGED (2026-10-28, stale texts): the footnote said that the waiver of a
# file that changed later is void. It still counts, with a flag.
FOOTNOTE = ("[1] As of the last doc run. A waiver of a changed file still "
            "counts here, with no flag.")


def _ladder(word: str) -> str:
    """A stored state word in the words of the screen."""
    text = str(word or "").strip()
    folded = text.casefold()
    if folded in ("ok", "proceed"):
        return "OK"
    if folded in ("never run", "-", "run recorded, no state"):
        return "NOT RUN"
    return text


def _doc_cell(row: dict[str, str]) -> str:
    """The doc state, with the documents a person decides and the open
    actions: "REVIEW, 1 to decide"."""
    said = _ladder(row.get("doc", ""))
    counts: dict[str, str] = {}
    for piece in row.get("actions", "").split(", "):
        number, _, kind = piece.partition(" ")
        if number.isdigit() and number != "0":
            counts[kind] = number
    parts = [said]
    if "HR" in counts:
        parts.append(f"{counts['HR']} to decide")
    if "proposed" in counts:
        parts.append(f"{counts['proposed']} proposed")
    return ", ".join(parts)


def _labels_cell(row: dict[str, str]) -> str:
    text = row.get("unresolved", "")
    if text in ("", "-"):
        return "NOT RUN"
    number = text.split(" ")[0]
    if number.isdigit():
        return f"{number} not complete"
    return text


def render_screen(rows: list[dict[str, str]], board_path: Path | str | None
                  = None, now: datetime | None = None) -> str:
    """The short board of the screen: one line for each survey."""
    stamp = (now or datetime.now()).strftime("%Y-%m-%d %H:%M")
    count = len(rows)
    lines = [f"Survey board · {count} {'survey' if count == 1 else 'surveys'}"
             f" · {stamp}"]
    if not rows:
        lines.append(" No surveys found. A folder counts as a survey when it "
                     "holds a *_M or *_A_GLD child, or a Work folder.")
        return "\n".join(lines)
    cells = [{"survey": row.get("survey", ""), "data": _ladder(row.get("data",
                                                                     "")),
              "doc": _doc_cell(row), "labels": _labels_cell(row),
              "waived": row.get("waived", ""),
              "activity": row.get("activity", "")} for row in rows]
    widths = {key: max(len(header), *(len(cell[key]) for cell in cells))
              for key, header in _SCREEN_COLUMNS}
    lines.append(" " + "   ".join(header.ljust(widths[key])
                                   for key, header in _SCREEN_COLUMNS).rstrip())
    for cell in cells:
        lines.append(" " + "   ".join(cell[key].ljust(widths[key])
                                       for key, _ in _SCREEN_COLUMNS).rstrip())
    lines.append(" " + FOOTNOTE)
    where = (f"{BOARD_FILENAME} in this folder"
             if board_path is None or Path(board_path).parent.resolve()
             == Path.cwd().resolve() else str(board_path))
    lines.append(f" The legend and the other notes: {where}.")
    return "\n".join(lines)


# --- the CLI --------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="One read-only board row per survey. The board file "
                    "lands in --out, never inside a survey.")
    parser.add_argument(
        "path", nargs="+", type=Path,
        help="a survey folder, or a contributor root that holds surveys "
             f"(searched at most {MAX_DEPTH} levels down)")
    parser.add_argument(
        "--out", type=Path, default=Path.cwd(),
        help="the folder that receives board.md (default: the current "
             "folder)")
    # The mailbox watcher appends --no-chat to every command it does not
    # know. The board has no chat, so the flag is accepted and ignored.
    parser.add_argument("--no-chat", action="store_true",
                        help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    for path in args.path:
        if not path.is_dir():
            parser.error(f"not a folder: {path}")

    rows = build_board(args.path)
    text = render_board(rows)
    args.out.mkdir(parents=True, exist_ok=True)
    board_path = args.out / BOARD_FILENAME
    long = os.environ.get("GLD_SCREEN", "").strip().casefold() == "long"
    if long:
        print(text)
    board_path.write_text(text, encoding="utf-8")
    if long:
        print(f"Board written to {board_path}")
    else:
        print(render_screen(rows, board_path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
