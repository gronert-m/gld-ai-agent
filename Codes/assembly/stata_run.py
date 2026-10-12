"""Run assembly.do in Stata, and read the counts back from its log.

Stata does every append and every merge. Python writes the do-file,
starts Stata through the guard in ``stata_exec``, and reads the log. It
never holds the assembled dataset and never writes one.

assembly.do writes its counts on lines of a fixed form, so the log can
be read without reading a data row:

    GLD_MASTER ROWS <n>                 the rows of the master
    GLD_STEP <k> BEGIN                  step k starts
    GLD_STEP <k> APPEND <n>             the rows an append added
    GLD_STEP <k> MERGE1 <n>             rows with _merge == 1
    GLD_STEP <k> MERGE2 <n>             rows with _merge == 2
    GLD_STEP <k> MERGE3 <n>             rows with _merge == 3
    GLD_STEP <k> ROWS <n>               the rows after the append or merge
    GLD_STEP <k> KEPT <n>               the rows after the keep rule
    GLD_FINAL ROWS <n> COLUMNS <m>      the assembled dataset
    GLD_DUP <d> BEGIN                   the duplicate rules of dataset d
    GLD_DUP <d> ROWS <n>                its rows before the rules
    GLD_DUP <d> RULE <i> DROPPED <n>    the rows rule i dropped
    GLD_DUP <d> AFTER <n>               its rows after the rules
    GLD_DUP <d> LEFT <n>                the duplicates its resolved key has

The duplicate rules sit in blocks from the BEGIN line to the LEFT line.
The guard accepts only the lines ``duplicate_agent.do_lines`` writes
inside a block, and refuses a duplicate rule line outside one
(``duplicate_agent.block_problems``).

A line is read only when it matches one of these forms in full, from the
first character. A listing, a table or a value that Stata prints never
does, so no data value leaves the log. The error lines are read by the
same rule the prep chat used before: the r(NNN) code and the message
line above it, and never a line that looks like a data row.

Stata wraps a long message in the log. The guard sets the line size to
255, so a message wraps less often, but a long list of key columns can
still run over two lines. The message is therefore read as one block,
from its first line down to the r(NNN) line, before it is matched.
"""
from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
if str(CODES / "readiness") not in sys.path:
    sys.path.insert(0, str(CODES / "readiness"))

import stata_exec  # noqa: E402

DATA_NAME = "assembled.dta"
# The folder of the assembled dataset, under the survey's Work folder.
# The first part is harmonization-prep's own folder (prep_paths
# .PREP_DIRNAME) and the second its assembly folder. A test holds the
# names together.
SAVE_FOLDERS = ("harmonization-prep", "assembly")

# The time limit of one Stata run. On expiry the guard stops Stata.
TIME_LIMIT_MINUTES = 20
# At most this many log lines that name an error reach an answer.
MAX_ERROR_LINES = 10
MAX_ERROR_LINE_CHARS = 200

# The final save of assembly.do. It names the path_prep local, the
# survey's durable Work/harmonization-prep folder, which the do-file
# builds from the GLD template's chunks (template_locals.py).
FINAL_SAVE = (f'save "`path_prep\'/{SAVE_FOLDERS[-1]}/{DATA_NAME}", '
              'replace')
# The lines that create the save folder when it is missing, one level per
# line, right above the final save.
MKDIR_LINES = ('capture mkdir "`path_prep\'"',
               f'capture mkdir "`path_prep\'/{SAVE_FOLDERS[-1]}"')

_STEP = re.compile(r"GLD_STEP (\d+) (BEGIN|APPEND|MERGE1|MERGE2|MERGE3|"
                   r"ROWS|KEPT)(?: (\d+))?")
_MASTER = re.compile(r"GLD_MASTER ROWS (\d+)")
_FINAL = re.compile(r"GLD_FINAL ROWS (\d+) COLUMNS (\d+)")
_DUP = re.compile(r"GLD_DUP (\d+) (?:(BEGIN)|(ROWS|AFTER|LEFT) (-?\d+)|"
                  r"RULE (\d+) DROPPED (-?\d+))")
# Stata's r(459) message of a merge. The word "data" after "master" or
# "using" is left out on purpose: Stata can wrap it onto the next line.
_NOT_UNIQUE = re.compile(
    r"variables? (.+?) (?:does|do) not uniquely identify observations "
    r"in the (master|using)\b")
_FIELD = {"APPEND": "added", "MERGE1": "merge1", "MERGE2": "merge2",
          "MERGE3": "merge3", "ROWS": "rows", "KEPT": "kept"}


# ---------------------------------------------------------------------------
# where the assembled dataset goes
# ---------------------------------------------------------------------------


def durable_save_dir(survey_root: Path | str) -> Path:
    """The folder Stata saves the assembled dataset in.

    The survey's REAL Work folder: Work/harmonization-prep/assembly, found
    from the survey folder. It is never the short drive alias that prep
    may use for its own reads and writes on Windows. The alias exists only
    while prep runs, so a do-file that saved there would name a drive that
    is gone the next day.
    """
    work = stata_exec._work_path(Path(survey_root).resolve())
    return work.joinpath(*SAVE_FOLDERS)


def mkdir_lines(work: str = "") -> list[str]:
    """The lines of assembly.do that create its save folder, top first.

    A person can run assembly.do by hand before any final run created the
    folder, and Stata's save does not create a folder. The save folder is
    "`path_prep'/assembly", so Stata creates the Work folder, then
    harmonization-prep, then assembly, one "capture mkdir" per level.
    ``work`` is the Work folder above path_prep, written in the same
    locals as path_prep (template_locals.lines); without it the Work line
    is left out. capture hides the error of a level that exists. The
    guard takes these lines out with the final save (``code_to_run``),
    and the runner adds its own for the levels that are missing.
    """
    return ([f'capture mkdir "{work}"'] if work else []) + list(MKDIR_LINES)


def _is_work_mkdir(line: str, do_text: str) -> bool:
    """Whether ``line`` is the do-file's own line that creates Work.

    It must be one "capture mkdir" whose folder, expanded with the
    do-file's locals, is the folder right above path_prep. Any other
    mkdir stays in the code, and the lint refuses it.
    """
    import template_locals  # noqa: PLC0415

    match = re.fullmatch(r'capture mkdir "([^"]*)"', line.strip())
    if not match:
        return False
    found, problem = template_locals.folders(do_text)
    prep = found.get(template_locals.PREP_LOCAL)
    if problem or not prep:
        return False
    return template_locals.same_path(
        template_locals.expand(match.group(1), found),
        str(Path(prep).parent))


def data_roots(survey_root: Path | str, stata_dir: Path | str | None
               ) -> list[Path]:
    """Every raw Data folder of the survey, set read-only for a run."""
    root = Path(survey_root)
    found = [root / "Data", *sorted(root.glob("*/Data"))]
    if stata_dir and Path(stata_dir).name == "Stata":
        found.append(Path(stata_dir).parent)
    roots: list[Path] = []
    for folder in found:
        if folder.is_dir() and folder.resolve() not in roots:
            roots.append(folder.resolve())
    return roots


# ---------------------------------------------------------------------------
# the log
# ---------------------------------------------------------------------------


def _is_message_line(line: str) -> bool:
    """Whether a log line reads as a Stata message and not as data.

    A listing or a table can end right above an error code. Its rows start
    with a row number and a full stop, with the command prompt, a table
    border or a continuation mark, or hold a column bar. Such a line can
    carry respondent values, so it never leaves the log.
    """
    text = line.strip()
    if not text or "|" in text:
        return False
    if text[0] in ".>+-":
        return False
    return re.match(r"\d+\.", text) is None


def _is_boundary(line: str) -> bool:
    """A line the walk up to an error message stops at: an earlier error
    code, the end of the do-file, or a count line of assembly.do."""
    text = line.strip()
    return (bool(re.fullmatch(r"r\(\d+\);", text))
            or text == "end of do-file" or text.startswith("GLD_"))


def _message_blocks(text: str) -> list[tuple[str, list[str]]]:
    """(the r(NNN); line, the message lines above it) for each code.

    Stata writes its error message right above the code, sometimes over
    several lines: a long message wraps, and some messages add an
    indented explanation. The walk goes up from the code over message
    lines and stops at the command echo, a blank line, an earlier code,
    a GLD_ line or anything that could be a data row. The block is the
    lines from the first message line down to the code, in log order.
    """
    lines = [line.rstrip() for line in text.splitlines()]
    blocks: list[tuple[str, list[str]]] = []
    for number, line in enumerate(lines):
        stripped = line.strip()
        if not re.fullmatch(r"r\(\d+\);", stripped):
            continue
        above = number - 1
        while above >= 0 and not lines[above].strip():
            above -= 1
        block: list[str] = []
        while above >= 0 and _is_message_line(lines[above]) \
                and not _is_boundary(lines[above]):
            block.insert(0, lines[above].strip())
            above -= 1
        blocks.append((stripped, block))
    return blocks


def error_lines(text: str) -> list[str]:
    """The log lines that name an error: each r(NNN); and its message.

    The message is the first line of the block above the code (see
    ``_message_blocks``). Only these lines leave the log, so a listing of
    data never reaches the answer.
    """
    picked: list[str] = []
    for code, block in _message_blocks(text):
        if block:
            message = block[0][:MAX_ERROR_LINE_CHARS]
            if message not in picked and message != "end of do-file":
                picked.append(message)
        if code not in picked:
            picked.append(code)
    return picked[:MAX_ERROR_LINES]


def not_unique(text: str) -> dict[str, Any] | None:
    """The key and the side Stata named in an r(459) message, or None.

    The whole message block is joined before the match, so a message that
    Stata wrapped over two lines ("... in the master" and then "data") is
    still read. Only the column names and the side leave the log.
    """
    for code, block in _message_blocks(text):
        if code != "r(459);" or not block:
            continue
        joined = " ".join(" ".join(block).split())
        match = _NOT_UNIQUE.search(joined)
        if match:
            return {"columns": match.group(1).split(),
                    "side": match.group(2)}
    return None


def r_codes(text: str) -> list[int]:
    """Every r(NNN) code in the log, each once, in order of appearance."""
    codes: list[int] = []
    for line in text.splitlines():
        match = re.fullmatch(r"r\((\d+)\);", line.strip())
        if match and int(match.group(1)) not in codes:
            codes.append(int(match.group(1)))
    return codes


def parse_log(text: str) -> dict[str, Any]:
    """The counts assembly.do wrote, and nothing else from the log.

    Returns ``{"master_rows", "steps", "final", "r_codes", "error_lines",
    "not_unique", "last_step"}``. ``steps`` maps a step number to its
    counts. ``last_step`` is the highest step that began, which is the
    step Stata stopped in when the log holds an error code.
    """
    out: dict[str, Any] = {"master_rows": None, "steps": {}, "final": None,
                           "r_codes": r_codes(text),
                           "error_lines": error_lines(text),
                           "not_unique": None, "last_step": None,
                           "duplicates": []}
    blocks: dict[int, dict[str, Any]] = {}
    for raw in text.splitlines():
        line = raw.rstrip()
        match = _STEP.fullmatch(line)
        if match:
            number = int(match.group(1))
            step = out["steps"].setdefault(number, {})
            if match.group(2) == "BEGIN":
                if match.group(3) is None:
                    out["last_step"] = number
                continue
            if match.group(3) is not None:
                step[_FIELD[match.group(2)]] = int(match.group(3))
            continue
        match = _MASTER.fullmatch(line)
        if match:
            out["master_rows"] = int(match.group(1))
            continue
        match = _DUP.fullmatch(line)
        if match:
            block = blocks.setdefault(int(match.group(1)),
                                      {"n": int(match.group(1)), "rules": []})
            if match.group(3):
                block[match.group(3).lower()] = int(match.group(4))
            elif match.group(5):
                block["rules"].append({"rule": int(match.group(5)),
                                       "dropped": int(match.group(6))})
            continue
        match = _FINAL.fullmatch(line)
        if match:
            out["final"] = {"rows": int(match.group(1)),
                            "columns": int(match.group(2))}
    out["not_unique"] = not_unique(text)
    out["duplicates"] = [blocks[number] for number in sorted(blocks)]
    return out


# ---------------------------------------------------------------------------
# one run
# ---------------------------------------------------------------------------


class GuardedStata:
    """Real Stata behind the guard. ``run(code, save_to)`` runs one file.

    The guard sets the raw Data folders read-only, keeps the run in the
    scratch folder under Work, stops Stata at the time limit, and on
    Windows starts it with /e so it exits unattended.
    """

    def __init__(self, survey_root: Path | str, exe: str, *,
                 stata_dir: Path | str | None = None,
                 timeout_seconds: float = TIME_LIMIT_MINUTES * 60) -> None:
        self.survey_root = Path(survey_root)
        self.exe = str(exe or "")
        self.stata_dir = stata_dir
        self.timeout_seconds = timeout_seconds

    def run(self, code: str, save_to: Path | None = None) -> dict:
        return stata_exec.run_guarded(
            self.survey_root, code, self.exe,
            timeout_seconds=self.timeout_seconds,
            data_roots=data_roots(self.survey_root, self.stata_dir),
            save_to=save_to)


def code_to_run(do_text: str, *, stata_dir: Path | str | None = None,
                prep_dir: Path | str | None = None) -> tuple[str, str]:
    """(the code Stata runs, the refusal) for one assembly.do text.

    The final save of assembly.do names the `path_prep' folder, which the
    guard's save rule refuses. That line is taken out, and the runner adds
    a save of its own when the run is to save. The "capture mkdir" lines
    right above the final save go too, because the guard refuses mkdir:
    they must be the lines ``mkdir_lines`` gives, and the Work line must
    name the folder right above path_prep. The runner creates the folder
    of its own save. Every other line runs as it
    is on disk, so a mkdir in any other place stays in and the lint
    refuses it.

    With ``stata_dir`` and ``prep_dir`` the folders are checked first.
    The do-file's path_in_stata must be ``stata_dir``, the survey's
    Data/Stata folder, and its path_prep must be ``prep_dir``, the
    survey's durable Work/harmonization-prep folder, both by their
    spelling. A drive alias of either folder is refused like any other
    folder.
    """
    if stata_dir is not None or prep_dir is not None:
        refusal = folder_refusal(do_text, stata_dir, prep_dir)
        if refusal:
            return "", refusal
    lines = do_text.split("\n")
    if lines.count(FINAL_SAVE) > 1:
        return "", ("assembly.do holds more than one final save, so the "
                    "save cannot be sent to the Work folder")
    if FINAL_SAVE in lines:
        at = lines.index(FINAL_SAVE)
        block = mkdir_lines()
        start = at - len(block)
        if start >= 0 and lines[start:at] == block:
            if start >= 1 and _is_work_mkdir(lines[start - 1], do_text):
                start -= 1
            lines = lines[:start] + lines[at:]
    code = "\n".join(line for line in lines if line != FINAL_SAVE)
    rules = _duplicate_block_problems(code)
    if rules:
        return "", ("the guard refuses assembly.do:\n" + "\n".join(
            f"  {problem}" for problem in rules))
    flagged = stata_exec.lint(code)
    if flagged:
        return "", ("the guard refuses assembly.do:\n" + "\n".join(
            f"  line {flag['line']}: {flag['reason']}" for flag in flagged))
    return code + "\n", ""


def _duplicate_block_problems(code: str) -> list[str]:
    """The duplicate rule lines the guard refuses (see the module text)."""
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    import duplicate_agent  # noqa: PLC0415 - it imports this module's peers

    return duplicate_agent.block_problems(code)


def folder_refusal(do_text: str, stata_dir: Path | str | None,
                   prep_dir: Path | str | None) -> str:
    """Why the do-file's folders are refused, or "" when they are right.

    The do-file's locals are read and expanded the way Stata expands them
    (``template_locals.folders``). path_in_stata must name ``stata_dir``
    and path_prep must name ``prep_dir``, by their spelling.
    """
    import template_locals  # noqa: PLC0415 - it imports this module's peers

    found, problem = template_locals.folders(do_text)
    if problem:
        return f"the guard refuses assembly.do: {problem}"
    if stata_dir is not None and not template_locals.same_path(
            found.get("path_in_stata"), stata_dir):
        return ("the guard refuses assembly.do: its path_in_stata is "
                f"{found.get('path_in_stata') or '(empty)'}, and this "
                f"survey's Data/Stata folder is {Path(stata_dir).as_posix()}")
    if prep_dir is not None and not template_locals.same_path(
            found.get(template_locals.PREP_LOCAL), prep_dir):
        return ("the guard refuses assembly.do: its path_prep is "
                f"{found.get(template_locals.PREP_LOCAL) or '(empty)'}, and "
                "this survey's durable Work/harmonization-prep folder is "
                f"{Path(prep_dir).as_posix()}")
    return ""


def run_do_file(stata, do_text: str, *, save_to: Path | None = None,
                stata_dir: Path | str | None = None,
                prep_dir: Path | str | None = None) -> dict[str, Any]:
    """Run one assembly.do text in Stata and read its log.

    ``stata`` is any object with ``run(code, save_to)`` that returns the
    result dict of ``stata_exec.run_guarded``: the guard in the pipeline,
    a fake in the tests. With ``save_to`` the run saves the assembled
    dataset there. Without it the run is a check run and saves nothing.
    ``stata_dir`` and ``prep_dir`` are the folders the do-file's
    path_in_stata and path_prep must name (``code_to_run``).

    The answer holds counts, codes, error messages and paths. It never
    holds a data value.
    """
    outcome: dict[str, Any] = {
        "ok": False, "saves": bool(save_to), "exit": None, "r_codes": [],
        "error_lines": [], "timed_out": False, "refused": "",
        "master_rows": None, "steps": [], "final": None, "not_unique": None,
        "last_step": None, "saved": "", "log": "", "duplicates": [],
        "do_sha256": hashlib.sha256(do_text.encode("utf-8")).hexdigest(),
        "changed_outside_work": [], "readonly_applied": None,
        "error": "",
    }
    code, refusal = code_to_run(do_text, stata_dir=stata_dir,
                                prep_dir=prep_dir)
    if refusal:
        outcome["refused"] = refusal
        return outcome
    try:
        run = stata.run(code, save_to=save_to)
    except ValueError as exc:
        outcome["refused"] = str(exc)
        return outcome
    outcome["exit"] = run.get("exit")
    outcome["timed_out"] = bool(run.get("timed_out"))
    outcome["log"] = str(run.get("log_path") or "")
    if run.get("refused"):
        flagged = run.get("flagged_lines") or []
        outcome["refused"] = "the guard refused the staged file: " + "; ".join(
            str(flag.get("reason")) for flag in flagged)
        return outcome
    if run.get("error"):
        outcome["error"] = str(run["error"])
    diff = run.get("inventory_diff") or {}
    outcome["changed_outside_work"] = sorted(
        set(diff.get("added", [])) | set(diff.get("removed", []))
        | set(diff.get("changed", [])))
    outcome["readonly_applied"] = (run.get("data_readonly_window")
                                   or {}).get("applied")
    text = ""
    if run.get("log_path"):
        try:
            text = Path(run["log_path"]).read_text(encoding="utf-8",
                                                   errors="replace")
        except OSError:
            text = ""
    parsed = parse_log(text)
    for name in ("master_rows", "final", "r_codes", "error_lines",
                 "not_unique", "last_step", "duplicates"):
        outcome[name] = parsed[name]
    # A list and not a dict keyed by number, so the counts read the same
    # after the report goes through JSON.
    outcome["steps"] = [{"n": number, **counts} for number, counts
                        in sorted(parsed["steps"].items())]
    if save_to is not None:
        outcome["saved"] = str(run.get("saved_to") or "")
    outcome["ok"] = bool(
        not outcome["timed_out"] and not outcome["error"]
        and not outcome["r_codes"] and outcome["final"] is not None
        and (save_to is None or outcome["saved"]))
    return outcome
