"""The vertical screen of harmonization-readiness (option B1).

CHANGED (2026-10-02, screens build): harmonization-readiness prints the
vertical blocks of blocks.py by default. The owner, 2026-10-02: "can we
please make it minialist sure, but it has to eb organized and colored...
i like how we organized the harmonization console, maybe we can align",
and "can we make this less horizontal, more veritcal.?". The long screens
of before stay behind GLD_SCREEN=long (run_readiness.main).

The screen of one run, in order:

* the blue title box "GLD READINESS · <survey> · <time>" and the back line;
* SIGN-IN, when the run can make a model call;
* DATA: data-check runs quiet, and the block gives its state, the table of
  the datasets (formats, equivalence, issue) with its numbered notes, and
  the time (2026-10-26). For each file that
  needs converting, the conversion flow of the owner (2026-10-02): convert
  it to Stata? If no, move it to Data/Original/Archive? If no, it stays an
  open item, and the data prep agent question names it;
* the data prep agent question, only when data-check has a finding
  (option B2): "data prep agent" and "Type yes to open it (Enter skips):";
* DOCUMENTS: the billable box of the doc-review, with the count of every
  file it sends, the subfolder files included (option F2). doc-review runs
  with GLD_SCREEN=blocks, so its result, its numbered actions (before the
  agent question, option B5) and its questions print inside the block;
* DOC MAP (added 2026-10-06, document map): code saves the free
  outline of each questionnaire, and one billable box states the cost of
  the map of the documents that have no map (ask_map). A numbered table
  lists them, and the typed numbers choose the documents of the paid map
  (CHANGED 2026-11-16, the numbered list). It never blocks readiness;
* one verdict over data and documents from the readiness rule (option
  B4), the numbered open items, next and details.

The screen ends with the verdict. It had a CHAT block after the verdict
that opened the chat again. The owner asked on 2026-11-19 to remove it.

The stage runner of the one harmonization-prep (prep_stages.py) calls
the functions of this file in its own order: doc prep first, then data
prep. This screen keeps its order and its lines.

The answer "back" at a question returns to the question before and undoes
its answer when it can: a move to Data/Original/Archive goes back. A
conversion and a paid step cannot be undone, and their question says so in
one dim line before it runs.

The words of the checks stay in the logs: data-check stores OK and
REVIEW, the doc check stores PROCEED, REVIEW, BLOCKED and NOT RUN. The
screen says OK for PROCEED.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import blocks  # noqa: E402
import child_screen  # noqa: E402
import fresh_checks  # noqa: E402
import gateway_sign_in  # noqa: E402
import gld_settings  # noqa: E402
import prep_screen  # noqa: E402
import runlog  # noqa: E402
from readiness_rule import decide_readiness, find_doc_dir  # noqa: E402
from survey_paths import free_archive_name  # noqa: E402

# The words of the conversion flow (owner, 2026-10-02: "it should ask,
# would you like to convert income.csv to Stata? If no, then it should
# say, would you like to put this file to Data/Original/Archive? Then yes
# would do that. No, then would ask to spawn the agent.").
CONVERT_PROMPT = "Type yes to convert (Enter skips):"
MOVE_PROMPT = "Type yes to move it (Enter skips):"
CONVERT_KEPT = "Back cannot undo the conversion: Stata writes a new .dta."
ARCHIVE_FACT = "It is free. It is recorded, and back can undo it."
ARCHIVE_NAME = "Archive"
# The one question of the paid doc-review, and its back line.
DOCS_KEPT = prep_screen.PAID_KEPT


@dataclass
class Answered:
    """One answered question of the run, for back."""

    kind: str
    name: str = ""
    effect: str = ""
    undo: Callable[[], str] | None = None
    kept: str = ""


@dataclass
class Run:
    """What one run of the vertical screen knows."""

    args: argparse.Namespace
    survey: Path
    out_root: Path
    metadata_dir: Path
    docreview_dir: Path
    view: blocks.Blocks
    report: dict | None = None
    data_code: int = 0
    data_seconds: float = 0.0
    files: list[str] = field(default_factory=list)
    status: dict[str, str] = field(default_factory=dict)
    answered: list[Answered] = field(default_factory=list)
    data_dirty: bool = False
    agent_asked: bool = False
    agent_offered: bool = False
    docs_asked: bool = False
    docs_done: bool = False
    docs_action: str = ""
    docs_approved: bool = False
    docs_skip: str = ""
    ran_docs: bool = False
    docs_started: float = 0.0
    doc_code: int = 0
    stale_doc: bool = False
    held_back: int = 0
    no_stata: str = ""
    conversion_failed: str = ""
    map_line: str = ""


# ---------------------------------------------------------------------------
# small pieces
# ---------------------------------------------------------------------------


def _rr():
    import run_readiness  # noqa: PLC0415

    return run_readiness


def _run(cmd: list[str], *, quiet: bool, env: dict | None = None
         ) -> tuple[int, float, str]:
    """Run one step: (exit code, seconds, the captured output)."""
    started = time.perf_counter()
    environment = None
    if env:
        environment = {**os.environ, **env}
    if quiet:
        result = subprocess.run([sys.executable, *cmd], capture_output=True,
                                text=True, env=environment)
        output = (result.stdout or "") + (result.stderr or "")
    else:
        sys.stdout.flush()
        result = subprocess.run([sys.executable, *cmd], env=environment)
        output = ""
    return result.returncode, time.perf_counter() - started, output


def _open_chat(command: list[str]) -> int:
    """Open the data prep agent and return its exit code."""
    sys.stdout.flush()
    return subprocess.run(command).returncode


def _took(seconds: float) -> str:
    return prep_screen.took(seconds) or ""


def _name(path: Any) -> str:
    return Path(str(path)).name


def _data_check(run: Run) -> None:
    """data-check, quiet. The report this run accepted as fresh."""
    cmd = [str(CODES / "datacheck" / "data_check.py"), str(run.survey),
           "--metadata-dir", str(run.metadata_dir)]
    started = time.time()
    code, seconds, output = _run(cmd, quiet=True)
    report_path = run.metadata_dir / "data_check.json"
    fresh = (report_path.exists()
             and report_path.stat().st_mtime >= started - 2)
    report = _rr().load_json(report_path) if fresh else None
    if code not in (0, 1) or not isinstance(report, dict):
        report = None
        run.view.fail(f"data-check exited with code {code} and wrote no "
                      "fresh report.")
        for line in [text for text in output.splitlines() if text.strip()][-3:]:
            run.view.dim(line.strip()[:200])
    run.report = report
    run.data_code = code
    run.data_seconds = seconds
    run.data_dirty = False


def _data_state(run: Run) -> str:
    mark, _ = _rr().data_check_row(run.report, run.data_code)
    if mark == "FAIL":
        return blocks.BLOCKED
    if mark == "review":
        return blocks.REVIEW
    return blocks.OK


def _conversion_names(report: dict | None) -> list[str]:
    return [_name(path) for path in (report or {}).get("conversions_needed")
            or []]


def _comparison_words(comparison: dict) -> str:
    """data-check's own sentence about one comparison, so the screen and
    data_check.md say it in the same words."""
    try:
        datacheck = str(CODES / "datacheck")
        if datacheck not in sys.path:
            sys.path.insert(0, datacheck)
        import data_check  # noqa: PLC0415

        said = (data_check._comparison_sentence(comparison)
                if str(comparison.get("reason") or "").strip() else "")
    except Exception:  # noqa: BLE001 - the verdict word stands in
        said = ""
    if said:
        return said
    name = str(comparison.get("file") or "")
    return (f"{name} differs from its .dta."
            if comparison.get("verdict") == "disagrees"
            else f"{name} was not checked.")


def _first_sentence(text: str, limit: int = 90) -> str:
    said = " ".join(str(text or "").split())
    end = said.find(". ")
    said = said if end < 0 else said[:end]
    said = said.rstrip(".")
    return said if len(said) <= limit else said[:limit - 3].rstrip() + "..."


# ---------------------------------------------------------------------------
# the archive move of the conversion flow
# ---------------------------------------------------------------------------


def _archive_of(folder: Path) -> Path:
    """The Archive folder directly inside ``folder``, in any capitals.

    An existing folder named archive in any capitals answers, the exact
    name first, so a case-sensitive disk never gets a second one beside a
    lowercase one. Otherwise the answer is ``folder`` / Archive, which
    archive_move creates. It is the lookup of _existing_archive_folder in
    survey_tools.py, done here without importing survey_tools.
    """
    try:
        matches = sorted(child for child in folder.iterdir()
                         if child.is_dir()
                         and child.name.casefold() == ARCHIVE_NAME.casefold())
    except OSError:
        matches = []
    for child in matches:
        if child.name == ARCHIVE_NAME:
            return child
    return matches[0] if matches else folder / ARCHIVE_NAME


def archive_shown(run: Run, name: str) -> str:
    """The archive of one source file as a person reads it.

    The answer is the Archive of the file's own folder, such as
    Data/Original/Archive or Data/Stata/Archive. A file that is gone gives
    Data/Original/Archive, the folder of most sources.
    """
    source = _source_path(run, name)
    folder = source.parent.name if source is not None else "Original"
    return f"Data/{folder}/{ARCHIVE_NAME}"


def archive_move(run: Run, name: str) -> tuple[Path | None, str]:
    """Move one source file into the Archive of its own folder.

    The file sits in Data/Original or Data/Stata, so the archive is
    Data/Original/Archive or Data/Stata/Archive. An existing archive folder
    in any capitals takes the file. CHANGED (2026-10-06, archive rule): the
    folder was always <folder>/Archive, so a case-sensitive disk could get
    a second one beside a lowercase one. The owner, 2026-10-04: "It should
    be permitted to do that for Doc/Technical, Doc/Questionnaire,
    Data/Original, Data/Stata".

    Returns (the new path, "") or (None, the reason). It never
    overwrites, and the data log records the move with its from and to,
    so back can undo it (``archive_undo``).

    CHANGED (2026-10-07, archive rule): a name that the archive already
    holds was refused. Now the file takes the first free numbered name,
    such as oldcopy1.pdf, then oldcopy2.pdf (free_archive_name). The owner
    chose "Number on a name clash". The new path carries that name."""
    source = _source_path(run, name)
    if source is None:
        return None, f"{name} is not in its Data folder any more"
    archive = _archive_of(source.parent)
    free = free_archive_name(archive, source.name)
    if free is None:
        return None, (f"Data/{source.parent.name}/{archive.name} has no free "
                      f"numbered name for {name}")
    target = archive / free
    log = _data_log(run)
    try:
        made = not archive.is_dir()
        archive.mkdir(parents=True, exist_ok=True)
        if made and log is not None:
            log.record("folder_created", actor="person",
                       path=_rel(run, archive))
        shutil.move(str(source), str(target))
    except OSError as exc:
        return None, str(exc)
    if log is not None:
        log.record("moved", actor="person",
                   **{"from": _rel(run, source), "to": _rel(run, target),
                      "why": "the person moved it to the archive"})
    run.data_dirty = True
    return target, ""


def archive_undo(run: Run, target: Path, name: str = "") -> str:
    """Move a file of an archive back to its folder, such as
    Data/Original/Archive back to Data/Original. The data log records the
    move back.

    ``name`` is the name of the file before the move. A file that took a
    numbered name in the archive, such as oldcopy1.pdf, goes back under
    its own name, oldcopy.pdf (added 2026-10-07, archive rule)."""
    back = target.parent.parent / (name or target.name)
    folder = f"Data/{back.parent.name}"
    if back.exists():
        return (f"{back.name} cannot go back: {folder} holds a file "
                "of that name")
    if not target.is_file():
        return f"{target.name} is not in the archive any more"
    shutil.move(str(target), str(back))
    log = _data_log(run)
    if log is not None:
        log.record("moved", actor="person",
                   **{"from": _rel(run, target), "to": _rel(run, back),
                      "why": "undone with back"})
    run.data_dirty = True
    return f"undone: {back.name} is back in {folder}"


def _source_path(run: Run, name: str) -> Path | None:
    for path in (run.report or {}).get("conversions_needed") or []:
        if _name(path) == name and Path(str(path)).is_file():
            return Path(str(path))
    original = (run.report or {}).get("original_dir")
    if original and (Path(str(original)) / name).is_file():
        return Path(str(original)) / name
    return None


def _rel(run: Run, path: Path) -> str:
    for root in (run.survey, *[p for p in run.survey.iterdir()
                               if p.is_dir()]):
        try:
            return Path(path).resolve().relative_to(
                Path(root).resolve()).as_posix()
        except ValueError:
            continue
    return Path(path).name


def _data_log(run: Run) -> Any:
    try:
        return runlog.RunLog(run.metadata_dir, "data", run.survey.name)
    except Exception:  # noqa: BLE001 - a log never stops a run
        return None


def _consent(run: Run, question: str, approved: bool, *,
             answer: str | None = None,
             files: list[str] | None = None) -> None:
    """One consent entry in the data log, as the long screen writes it.

    CHANGED (2026-11-16, the numbered list of the doc map): ``answer`` is
    the typed answer when it is not a yes, for example "1 2", and ``files``
    names the files that the answer chose."""
    log = _data_log(run)
    if log is None:
        return
    log.record("consent", actor="person",
               outcome="done" if approved else "declined",
               answer=answer if answer is not None
               else "yes" if approved else "no", question=question,
               files=files)


# ---------------------------------------------------------------------------
# the blocks
# ---------------------------------------------------------------------------


def _datacheck_module() -> Any:
    """data_check.py, or None when it cannot be imported."""
    try:
        datacheck = str(CODES / "datacheck")
        if datacheck not in sys.path:
            sys.path.insert(0, datacheck)
        import data_check  # noqa: PLC0415

        return data_check
    except Exception:  # noqa: BLE001 - the block still draws
        return None


# The screen color of each rich style of data_check.review_cells.
_STYLE_COLORS = {"bold": "b", "green": "g", "yellow": "y", "bold red": "r",
                 "dim": "dim"}


def data_block(run: Run, *, label: str = "DATA",
               spaced: bool = False) -> None:
    """The DATA block: the state, the table of the datasets, its numbered
    notes and the time.

    CHANGED (2026-10-26, data equivalence table): the block showed counts,
    one a line, and a "file | finding" table. Now it shows the table of
    the long screen (data_check.review_cells): one row for each dataset
    name with its formats, its equivalence and its issue, and the numbered
    notes under it. Each duplicate, each file to convert, each
    disagreement, each file not checked and each possible alternate has a
    note there. The owner asked for this table back on 2026-10-26, and he
    approved its mockup.

    CHANGED (2026-11-20, one harmonization-prep): ``label`` names the
    block. The stage runner of harmonization-prep (prep_stages.py) calls
    it FILES, and this screen keeps DATA. With ``spaced``, one blank line
    stands between the state line and the table, and one between the
    table and the notes. The owner, 2026-11-19: "there should eb more
    white spaces, between FILES REVIEW line and the dataset table, and
    the footnotes". This screen keeps its lines."""
    view = run.view
    state = _data_state(run)
    view.label(label, view.state_text(state))
    if run.report is not None and run.report.get("status") == "no_source_datasets":
        view.line("Nothing is delivered yet: Data/Original and "
                  "Data/Stata are empty.")
    data_check = _datacheck_module()
    if run.report is not None and data_check is None:
        view.dim("data_check.md holds the table of the datasets.")
    elif run.report is not None and run.report.get("rows"):
        cells, notes = data_check.review_cells(run.report)
        rows = [[(cell[0], _STYLE_COLORS.get(cell[1])) if isinstance(cell, tuple)
                 else cell for cell in row] for row in cells]
        if spaced:
            view.blank()
        view.table(data_check.REVIEW_COLUMNS, rows)
        if spaced and notes:
            view.blank()
        for number, note in enumerate(notes, 1):
            mark = f"[{number}] "
            view.line(mark + " ".join(note.split()), hang=len(mark))
    # Added 2026-10-27 (check audit): the flags of data-check, one flag line
    # each. They do not change the state.
    for flag in (run.report or {}).get("flags") or []:
        view.flag(" ".join(str(flag).split()))
    view.fact("time", _took(run.data_seconds))


def plan_conversion(run: Run) -> None:
    """The conversion plan (a free dry run), and the files of the flow."""
    rr = _rr()
    args = run.args
    run.files = []
    if args.convert is False:
        names = _conversion_names(run.report)
        if names:
            run.view.dim("You gave --no-convert, so the run converts "
                         "nothing.")
        return
    converter = CODES / "datacheck" / "ensure_stata_inputs.py"
    plan_path = run.metadata_dir / "conversion_plan.json"
    _run([str(converter), str(run.survey), "--dry-run",
          "--metadata-dir", str(run.metadata_dir),
          "--plan-json", str(plan_path)], quiet=True)
    plan = rr.load_json(plan_path)
    needs, _ = rr.conversion_prompt_state(
        plan, rr.load_json(run.metadata_dir / "conversion_history.json"))
    if not isinstance(plan, dict):
        return
    run.held_back = len(plan.get("held_back") or [])
    if run.held_back:
        run.view.flag(f"{run.held_back} source file(s) are held back for a "
                      "person. stata_input_preparation.md names them.")
    if not needs:
        return
    to_convert = [_name(path) for path in plan.get("to_convert") or []]
    nesstar = [_name(path) for path in plan.get("to_convert_nesstar") or []]
    stata_exe, no_stata = rr.find_stata()
    if stata_exe is None and to_convert:
        run.no_stata = no_stata.splitlines()[0] if no_stata else \
            "Stata was not found"
        run.view.off(f"conversion: {run.no_stata}")
        to_convert = []
    else:
        if stata_exe:
            os.environ.setdefault("STATA_EXE", str(stata_exe))
    run.files = to_convert + nesstar
    for name in run.files:
        run.status.setdefault(name, "")


def ask_convert(run: Run, name: str) -> None:
    """Convert <file> to Stata? (owner, 2026-10-02)."""
    view = run.view
    stem = Path(name).stem
    nesstar = name.lower().endswith(".nesstar")
    view.question(f"Convert {name} to Stata?",
                  [("It is free and local. Python writes the datasets inside "
                    "the container into Data/Stata." if nesstar else
                    f"It is free and local. It writes Data/Stata/{stem}.dta "
                    "and a do-file in Programs/."),
                   "Nothing existing is overwritten.", CONVERT_KEPT])
    answer = view.prompt(CONVERT_PROMPT)
    approved = answer is not None and blocks._is_yes(answer)
    _consent(run, f"convert {name} into Data/Stata", approved)
    if not approved:
        run.status[name] = "not converted"
        run.answered.append(Answered("convert", name, "no"))
        return
    converter = CODES / "datacheck" / "ensure_stata_inputs.py"
    code, seconds, output = _run([str(converter), str(run.survey),
                                  "--metadata-dir", str(run.metadata_dir),
                                  "--only", name], quiet=True)
    _data_check(run)
    left = set(_conversion_names(run.report))
    if code != 0:
        run.conversion_failed = f"the conversion of {name} exited with code {code}"
        view.fail(f"The conversion of {name} failed (exit code {code}).")
        for line in [text for text in output.splitlines() if text.strip()][-2:]:
            view.dim(line.strip()[:200])
    elif name in left:
        view.flag(f"data-check still lists {name} as not converted.")
    else:
        view.done(f"converted to Data/Stata/{stem}.dta"
                  if not nesstar else f"converted {name}")
        view.done("data-check agrees")
    view.fact("time", _took(seconds))
    run.status[name] = "converted" if name not in left else "not converted"
    run.answered.append(Answered(
        "convert", name, "yes",
        kept=f"{name} was converted, and back does not remove a new file"))


def ask_archive(run: Run, name: str) -> None:
    """Move <file> to Data/Original/Archive? (owner, 2026-10-02).

    The question names the Archive of the file's own folder, so a source in
    Data/Stata is asked about Data/Stata/Archive (archive rule,
    2026-10-06)."""
    view = run.view
    shown = archive_shown(run, name)
    view.question(f"Move {name} to {shown}?", [ARCHIVE_FACT])
    answer = view.prompt(MOVE_PROMPT)
    approved = answer is not None and blocks._is_yes(answer)
    _consent(run, f"move {name} to {shown}", approved)
    if not approved:
        run.status[name] = "kept"
        run.answered.append(Answered("archive", name, "no"))
        return
    target, problem = archive_move(run, name)
    if target is None:
        view.fail(f"{name} was not moved: {problem}.")
        run.status[name] = "kept"
        run.answered.append(Answered("archive", name, "failed"))
        return
    view.done(f"moved to {shown}/{target.name}")
    run.status[name] = "archived"
    run.answered.append(Answered(
        "archive", name, "yes",
        undo=lambda target=target: archive_undo(run, target, name)))


def _open_files(run: Run) -> list[str]:
    return [name for name in run.files
            if run.status.get(name) in ("kept", "not converted", "")]


def agent_possible(run: Run) -> bool:
    rr = _rr()
    return not rr.agent_offer_reason(run.args.no_chat,
                                     rr.detect_model_backend())


def rerun_hooks(view: blocks.Blocks, why_not: str
                ) -> tuple[Callable[[str, list[str]], None],
                           Callable[[str], str]]:
    """The panel and the prompt of a paid doc check again
    (fresh_checks.rerun_doc_check), in the block: one question line, the
    cost facts one a line, and the one prompt form.

    CHANGED (2026-10-17, later list): the panel keeps every line that is
    not blank. It also dropped a line that started with "Yes, y or yeah",
    but no box prints that sentence since 2026-10-16 (0700e15c)."""
    def panel(title: str, lines: list[str]) -> None:  # noqa: ARG001
        facts = [line.strip() for line in lines[1:] if line.strip()]
        view.question("Run the doc check again? It is billable, and back "
                      "cannot undo it.", facts)

    def confirm(prompt: str) -> str:  # noqa: ARG001
        return view.prompt(prep_screen.BILLABLE_PROMPT, back=False,
                           why_not=why_not) or ""

    return panel, confirm


def ask_agent(run: Run) -> None:
    """The data prep agent question, when data-check has a finding
    (option B2). The name and one prompt line; SECURITY.md keeps the
    facts. The consent record keeps its old words, so the log reads the
    same."""
    view = run.view
    left = _open_files(run)
    about = ", ".join(left[:3]) + (f" and {len(left) - 3} more"
                                   if len(left) > 3 else "")
    opened = view.agent("data prep agent", about=about)
    run.agent_asked = True
    _consent(run, "open the data check agent", opened)
    run.answered.append(Answered("agent", "", "yes" if opened else "no"))
    if not opened:
        return
    rr = _rr()
    marks = fresh_checks.log_marks(run.metadata_dir)
    command = [sys.executable, str(HERE / "readiness_chat.py"),
               "--data", str(run.metadata_dir), "--survey", str(run.survey),
               "--provider", "company", "--stage", "readiness"]
    if left:
        # The agent opens on the files of the flow (owner, 2026-10-02:
        # "No, then would ask to spawn the agent."). Names only.
        command += ["--ask", (f"Help me with {about}. data-check found no "
                              ".dta for it in Data/Stata, and I did not "
                              "convert it or move it to the Archive of its "
                              "folder. What should I do?")]
    _open_chat(command)
    changes = fresh_checks.changes_since(run.metadata_dir, marks)
    del rr
    if not changes:
        view.dim("The agent changed nothing, so no check runs again.")
        return
    view.dim(fresh_checks.changes_line(changes)
             + " data-check and the doc check run again.")
    run.stale_doc = True
    _data_check(run)
    view.state(_data_state(run), "data-check ran again")


def documents_sent(doc_dir: Path | None) -> tuple[int, int]:
    """(the files at the top of Doc, the subfolder files that doc-review
    also sends): intake's own rule, a file in Doc/Questionnaires or
    Doc/Technical whose name does not follow the naming convention.

    CHANGED (2026-10-02, screens build, option F2): the consent counts
    the subfolder files that the run sends. Until then it said they were
    "not sent to the model", and on GEO the run sent 4 of them."""
    if doc_dir is None or not Path(doc_dir).is_dir():
        return 0, 0
    try:
        docreview = str(CODES / "docreview")
        if docreview not in sys.path:
            sys.path.insert(0, docreview)
        from contracts import load_contracts  # noqa: PLC0415
        import intake  # noqa: PLC0415

        contracts = load_contracts()
        manifest = intake.scan(doc_dir, contracts.readme_filename(),
                               contracts)
    except Exception:  # noqa: BLE001 - every subfolder file then counts
        top, below = _rr().count_documents(doc_dir)
        return top, below
    top = sum(1 for record in manifest.files
              if getattr(record, "location", "Doc") == "Doc")
    below = sum(1 for record in manifest.files
                if getattr(record, "location", "Doc") != "Doc")
    return top, below


def _calls_each() -> int:
    """The model calls one document can cost at most: the repair rounds
    times the transient attempts (classifier_config)."""
    try:
        docreview = str(CODES / "docreview")
        if docreview not in sys.path:
            sys.path.insert(0, docreview)
        import classifier_config  # noqa: PLC0415

        repair = int(classifier_config.DEFAULTS["retry.repair_attempts"]) + 1
        transient = int(classifier_config.DEFAULTS[
            "retry.transient_attempts"]) + 1
        return repair * transient
    except Exception:  # noqa: BLE001 - the figure of the committed config
        return 6


def ask_docs(run: Run, doc_dir: Path | None) -> None:
    """The DOCUMENTS block: the billable box, then doc-review."""
    rr = _rr()
    view = run.view
    args = run.args
    backend = rr.detect_model_backend()
    top, below = documents_sent(doc_dir)
    total = top + below
    held_top, held_below = rr.count_documents(doc_dir)
    run.ran_docs = False
    action, _, skip = rr.model_steps_plan(
        enabled=args.docs_live is not False,
        explicit=args.docs_live is True, backend=backend, scope="documents",
        label_gap_count=0, doc_dir=doc_dir, documents=held_top,
        misfiled=held_below)
    run.docs_action, run.docs_skip = action, skip
    if doc_dir is None:
        view.label("DOCUMENTS", view.state_text(blocks.NOT_RUN))
        view.line("No Doc folder was found in this survey.")
        run.docs_skip = "no Doc folder was found"
        run.docs_asked = True
        return
    if not (held_top or held_below):
        view.label("DOCUMENTS", view.state_text(blocks.NOT_RUN))
        view.line(f"{doc_dir.name} holds no document.")
        run.docs_skip = f"{doc_dir.name} holds no document"
        run.docs_asked = True
        return
    if action == "skip":
        view.label("DOCUMENTS", view.state_text(blocks.NOT_RUN))
        view.line(_skip_words(skip))
        run.docs_asked = True
        return
    if not total:
        # Every document is filed under its convention name: doc-review
        # judges the folder and sends nothing, so it asks nothing. The
        # call budget of 0 holds that promise.
        view.label("DOCUMENTS", "every document is filed")
        view.dim("doc-review sends nothing to the model, so it asks "
                 "nothing.")
        run.docs_asked = True
        run.docs_approved = True
        run.answered.append(Answered("docs", "", "free"))
        code = _doc_review(run, doc_dir, free=True)
        if code == _back_exit():
            raise blocks.Back("doc-review", first=True)
        return
    view.label("DOCUMENTS", f"{total:,} "
               f"{'document' if total == 1 else 'documents'} to classify")
    if action == "ask":
        each = _calls_each()
        sends = (f"It sends the {top:,} "
                 f"{'document' if top == 1 else 'documents'} at the top of "
                 f"{doc_dir.name}"
                 + (f", and {below:,} "
                    f"{'file' if below == 1 else 'files'} in its subfolders "
                    "whose names do not follow the convention." if below
                    else "."))
        view.blank()
        view.box("classify the documents", [
            sends,
            f"The model proposes names. It makes 1 to {each} model calls "
            f"for each document, {each * total:,} at most.",
            "Filing asks its own yes. Nothing is filed before that."])
        view.dim(DOCS_KEPT)
        view._last_question = "billable step: classify the documents"
        answer = view.prompt(prep_screen.BILLABLE_PROMPT)
        run.docs_asked = True
        approved = answer is not None and blocks._is_yes(answer)
        run.docs_approved = approved
        if not approved:
            _consent(run, "billable model calls: doc-review", False)
            run.docs_skip = "not confirmed"
            said = ("You said no." if (answer or "").strip() else
                    "You skipped it." if answer is not None else
                    "The run got no answer.")
            view.dim(f"{said} No model call was made, and no document "
                     "moved.")
            run.answered.append(Answered("docs", "", "no"))
            return
    else:
        run.docs_asked = True
        run.docs_approved = True
        # CHANGED (2026-10-03, verifier round 1): the cost fact of the
        # paid step stays when no box asks (brief item 8, and the M4 mock
        # of BRAINSTORM section 3.1: "3 sent (billable, --docs-live)").
        view.fact("sent", f"{total:,} (billable)")
        view.dim("You gave --docs-live, so doc-review runs with no "
                 "question.")
    run.answered.append(Answered("docs", "", "yes" if action == "ask"
                                 else "explicit", kept=DOCS_KEPT))
    code = _doc_review(run, doc_dir)
    if code == _back_exit():
        # The person typed back at the first question of doc-review.
        raise blocks.Back("doc-review", first=True)


def _skip_words(skip: str) -> str:
    said = {"no model backend": "No model connection.",
            "--no-docs was given": "You gave --no-docs."}.get(skip)
    if said:
        return said
    return (skip[0].upper() + skip[1:] + ("" if skip.endswith(".") else ".")
            if skip else "It did not run.")


def _doc_check() -> Any:
    """The doc check module of docreview."""
    docreview = str(CODES / "docreview")
    if docreview not in sys.path:
        sys.path.insert(0, docreview)
    import doc_check  # noqa: PLC0415

    return doc_check


def _back_exit() -> int:
    try:
        docreview = str(CODES / "docreview")
        if docreview not in sys.path:
            sys.path.insert(0, docreview)
        import doc_check  # noqa: PLC0415

        return int(doc_check.BACK_EXIT)
    except Exception:  # noqa: BLE001 - the number of doc_check
        return 75


def _doc_review(run: Run, doc_dir: Path, *, free: bool = False) -> int:
    """doc-review in the DOCUMENTS block (GLD_SCREEN=blocks). ``free``
    caps the model calls at 0: a send would stop the run (exit 2)."""
    rr = _rr()
    run.docreview_dir.mkdir(parents=True, exist_ok=True)
    live_config = run.docreview_dir / "live_config.yaml"
    prompt_path = (CODES / "docreview" / "classifier_prompt.txt").resolve()
    cache_path = run.docreview_dir / "classifier_answers.json"
    gateway_model = gld_settings.get("MAIFACTORY_MODEL", "gpt-5.6-sol")
    # The same live config as the long screen (run_readiness.main).
    live_config.write_text("\n".join([
        "mode: live", "prompt:", f"  path: {json.dumps(str(prompt_path))}",
        "cache:", "  enabled: true",
        f"  responses_path: {json.dumps(str(cache_path))}",
        "model:", "  provider: wb_gateway",
        f"  id: {json.dumps(gateway_model)}"]) + "\n")
    cmd = rr.doc_review_command(doc_dir, run.docreview_dir, run.metadata_dir,
                                live_config)
    if free:
        cmd += ["--max-model-calls", "0"]
    run.docs_started = time.time()
    marks = fresh_checks.log_marks(run.metadata_dir)
    code, seconds, _ = _run(cmd, quiet=False, env={"GLD_SCREEN": "blocks"})
    run.doc_code = code
    if code == _back_exit():
        return code
    run.ran_docs = code in (0, 1)
    run.docs_done = True
    if not run.ran_docs:
        run.view.fail(f"doc-review exited with code {code}.")
    run.view.fact("time", _took(seconds))
    if run.ran_docs:
        run.stale_doc = False
    changes = fresh_checks.changes_since(run.metadata_dir, marks)
    if changes:
        run.view.dim(fresh_checks.changes_line(changes, "The doc prep agent")
                     + " data-check runs again.")
        _data_check(run)
    return code


# ---------------------------------------------------------------------------
# the document map (Added 2026-10-06, document map)
# ---------------------------------------------------------------------------


def _docmap() -> Any:
    """The mapper module of Codes/docmap."""
    folder = str(CODES / "docmap")
    if folder not in sys.path:
        sys.path.insert(0, folder)
    import docmap_mapper  # noqa: PLC0415

    return docmap_mapper


def map_adapter(limit: int) -> Any:
    """The live adapter of the map step, with a budget of ``limit`` sends.
    The tests replace it with a scripted adapter."""
    return _docmap().build_adapter(limit)


def choose_maps(run: Run, plan: Any) -> list[Any]:
    """The numbered list of the paid map and the typed numbers. It returns
    the chosen documents, or [] after Enter or the end of input.

    Added (2026-11-16, the numbered list of the doc map). The table has one
    row for each document of the paid map: the pages, the most calls and
    the tokens of its map alone. An answer that is not on the list gives
    one flag line, and the prompt asks again. The consent entry of the data
    log names the chosen files."""
    import docmap_view  # noqa: PLC0415

    view = run.view
    offers = _docmap().offers(plan)
    view.table(docmap_view.COLUMNS, docmap_view.offer_rows(offers),
               right=docmap_view.RIGHT)
    view.dim(DOCS_KEPT)
    view._last_question = "billable step: map the documents"
    while True:
        answer = view.prompt(docmap_view.CHOICE_PROMPT, back=False,
                             why_not="the documents are filed")
        if answer is None:
            meaning, numbers = "none", []
            break
        meaning, numbers = docmap_view.read_choice(answer, len(offers))
        if meaning != "invalid":
            break
        view.flag(docmap_view.wrong_line(len(offers)))
    chosen = [offer.document for offer in offers if offer.number in numbers]
    _consent(run, "billable model calls: document map", bool(chosen),
             answer=(answer or "").strip() if chosen else None,
             files=[document.file for document in chosen])
    if not chosen:
        said = ("The run got no answer." if meaning == "none"
                else "You skipped it.")
        view.dim(f"{said} No model call was made. The free outline is kept.")
        run.map_line = "the documents were not mapped"
    return chosen


def ask_map(run: Run, doc_dir: Path | None, backend: str | None) -> None:
    """The DOC MAP block, after the doc check and before the verdict.

    Added (2026-10-06, document map). Owner, 2026-10-06: "maybe we should
    have a step where we instead of reading and reading the document, we
    have a schema that it populates and a description of what it is, what
    it contains so the agent knows if it needs to go in there rather than
    waste time". Code builds and saves the free outline of each document
    (docmap_mapper.prepare). When a document has no map, the billable box
    states the token estimate, and the numbered table of choose_maps asks
    for the documents to map (CHANGED 2026-11-16: it asked one typed yes
    for all of them). The step runs only
    when doc-review ran this run, so the files are in their final folders.
    A map failure never blocks readiness: the block prints its line, and
    the verdict does not read it."""
    if doc_dir is None or not run.ran_docs:
        return
    view = run.view
    try:
        mapper = _docmap()
        plan = mapper.prepare(run.survey)
    except Exception as error:  # noqa: BLE001 - the map never stops readiness
        run.map_line = f"the free outline failed ({type(error).__name__})"
        view.label("DOC MAP", view.state_text(blocks.NOT_RUN))
        view.flag(run.map_line[0].upper() + run.map_line[1:] + ". Read by pages.")
        return
    # CHANGED (2026-10-17, codebook map): a codebook of a survey with no
    # questionnaire file shows too; a row codebook gets its blocks for free.
    mapped = [document for document in plan.documents
              if document.model or getattr(document, "codebook", False)]
    if not mapped:
        return
    view.label("DOC MAP", f"{len(mapped):,} "
               f"{'document' if len(mapped) == 1 else 'documents'}")
    import docmap_view
    for line in docmap_view.decision_lines(plan):
        view.line(line)
    if not plan.groups:
        run.map_line = mapper.summary_line(plan, None)
        for line in docmap_view.plan_lines(plan):
            view.line(line, color="y" if line.startswith("⚑") else "g" if line.startswith("✓") else None)
        view.line(run.map_line[0].upper() + run.map_line[1:] + ".")
        return
    if backend is None or run.args.docs_live is False:
        run.map_line = "only the free outline is kept"
        # CHANGED (2026-10-27, check audit): a sign-in that did not complete
        # has its own reason.
        off = _rr()._MODEL_OFF.get("why")
        view.line("Only the free outline is kept: "
                  + (f"{gateway_sign_in.NOT_SIGNED_IN}." if backend is None
                     and off else "no model connection." if backend is None
                     else "you gave --no-docs."))
        return
    view.blank()
    view.box(docmap_view.consent_title(plan), mapper.consent_lines(plan))
    # CHANGED (2026-11-16, the numbered list of the doc map). Owner,
    # 2026-11-16: "i want to select from the list of proposed codebooks and
    # questionnaire what to create a doc map out of, so like i say 1 2...
    # etc". One numbered row for each PDF of the paid map replaces the one
    # typed yes. The typed numbers are the consent for those documents only.
    # A document that the person did not choose keeps its free outline, so
    # the next run offers it again.
    chosen = choose_maps(run, plan)
    if not chosen:
        return
    plan = mapper.select(plan, chosen)
    view.line(docmap_view.chosen_line(plan))
    started = time.perf_counter()

    def hear(event: str, *, number: int, total: int, files: list[str],
             said: str) -> None:
        if event == "start":
            view.dim(f"call {number} of {total}: {', '.join(files)}")
        elif event == "failed":
            view.flag(f"call {number} of {total}: {said}")

    try:
        adapter = map_adapter(plan.max_calls * (1 + mapper.SERVER_RETRIES))
        result = mapper.run_map(plan, adapter, survey_id=run.survey.name,
                                on_group=hear)
    except Exception as error:  # noqa: BLE001 - the map never stops readiness
        run.map_line = f"the map step failed ({type(error).__name__})"
        view.flag(run.map_line[0].upper() + run.map_line[1:] + ". The free "
                  "outline is kept.")
        return
    run.map_line = mapper.summary_line(plan, result)
    for line in docmap_view.plan_lines(plan):
        view.line(line, color="y" if line.startswith("⚑") else "g" if line.startswith("✓") else None)
    view.fact("map", run.map_line)
    if result.refuted:
        view.fact("refuted", f"{result.refuted:,} claim(s) failed the code "
                             "check; readers treat them as unknown")
    if result.stop_reason:
        view.flag(f"The step stopped: {result.stop_reason}.")
    view.fact("time", _took(time.perf_counter() - started))


# ---------------------------------------------------------------------------
# the verdict
# ---------------------------------------------------------------------------


def data_items(run: Run, *, copies: bool = True,
               command: str = "harmonization-readiness"
               ) -> list[tuple[str, str]]:
    """The open items of the data, from the fresh report and the flow.

    CHANGED (2026-11-20, one harmonization-prep): with ``copies`` False,
    the identical files and the possible alternates give no item here,
    because the FORMATS block of prep_stages.py gives its own item for
    each group. ``command`` is the command that an item tells the person
    to run again."""
    report = run.report
    items: list[tuple[str, str]] = []
    if not isinstance(report, dict):
        return [("data", "data-check wrote no fresh report this run. Run "
                         f"{command} again.")]
    if report.get("status") == "no_source_datasets":
        items.append(("data", "Nothing is delivered yet: Data/Original and "
                              "Data/Stata are empty."))
    elif not report.get("harmonization_can_begin"):
        items.append(("data", "There is no .dta in Data/Stata yet."))
    for group in (report.get("duplicate_files") or []) if copies else []:
        names = sorted({str(entry.get("name") or "")
                        for entry in group.get("files") or []},
                       key=lambda name: (len(name), name))
        if len(names) > 1:
            items.append(("data", "Keep one of " + _and(names) + "."))
    for name in _conversion_names(report):
        if run.args.convert is False:
            items.append(("data", f"Convert {name}. Run again without "
                                  "--no-convert."))
        elif run.no_stata:
            items.append(("data", f"Convert {name}: {run.no_stata}."))
        else:
            items.append(("data", f"Convert {name}, or move it to "
                                  f"{archive_shown(run, name)}."))
    for entry in report.get("names") or []:
        for comparison in entry.get("comparisons") or []:
            verdict = comparison.get("verdict")
            if verdict == "disagrees":
                items.append(("data", _comparison_words(comparison)
                              + " Keep the right copy, and move the other "
                                "to the Archive of its own folder, "
                                "Data/Original/Archive or "
                                "Data/Stata/Archive."))
            elif verdict == "not_checked":
                items.append(("data", _comparison_words(comparison)
                              + f" Check it against {entry.get('filename')}"
                                "."))
    for number, group in enumerate((report.get("possible_variant_groups")
                                    or []) if copies else [], 1):
        items.append(("data", _rr()._variant_item(group, number)))
    if run.held_back:
        items.append(("data", f"{run.held_back} source file(s) are held "
                              "back. stata_input_preparation.md names them."))
    if run.conversion_failed:
        items.append(("data", run.conversion_failed[0].upper()
                      + run.conversion_failed[1:] + "."))
    if not items and report.get("status") == "completed_with_findings":
        items.append(("data", "data-check reports findings. data_check.md "
                              "names them."))
    return items


def _and(names: list[str]) -> str:
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def doc_items(run: Run, doc_dir: Path | None, *,
              command: str = "harmonization-readiness"
              ) -> list[tuple[str, str]]:
    """The open items of the documents, from the doc-check screen that
    this run wrote, or why the documents were not classified.
    ``command`` is the command that an item tells the person to run."""
    rr = _rr()
    items: list[tuple[str, str]] = []
    if not run.ran_docs:
        why = run.docs_skip or "it did not run"
        if why == "no model backend":
            items.append(("documents", "Classify the documents. Run "
                                       f"{command} --configure first."))
        elif why == "--no-docs was given":
            items.append(("documents", "Classify the documents. Run again "
                                       "without --no-docs."))
        elif why == gateway_sign_in.NOT_SIGNED_IN:
            # Added 2026-10-27 (check audit): the sign-in did not complete.
            items.append(("documents", "Classify the documents. Complete "
                                       "the gateway sign-in that the flag "
                                       "names, then run again."))
        elif why == "not confirmed":
            items.append(("documents", "Classify the documents. You said no "
                                       "to doc-review this run."))
        elif run.doc_code not in (0, 1, None) and run.docs_done:
            items.append(("documents", f"doc-review exited with code "
                                       f"{run.doc_code}. Run "
                                       f"{command} again."))
        else:
            items.append(("documents", f"Classify the documents: {why}."))
        return items
    screen = rr.fresh_json(run.docreview_dir / "doc_check_screen.json",
                           run.docs_started)
    proposed = rr.fresh_json(run.docreview_dir / "proposed_actions.json",
                             run.docs_started)
    if not isinstance(screen, dict):
        return [("documents", "doc-review wrote no fresh screen. Treat the "
                              "documents as not settled.")]
    state = str(screen.get("state") or "")
    notes = screen.get("notes") or {}
    answers = {str(item.get("label")): item
               for item in screen.get("answers") or [] if isinstance(item, dict)}
    if state == "BLOCKED":
        # CHANGED (2026-10-03, verifier round 2): each batch code of a
        # BLOCKED doc check is one item, with the BL files that it stops.
        # A missing ReadMe dropped the other codes, and its item said that
        # the next run files the documents. A second code makes that false
        # (BRAINSTORM section 7).
        rows = [row for row in screen.get("rows") or [] if isinstance(row, dict)]
        codes = [code.strip().rstrip(".")
                 for reason in screen.get("reasons") or []
                 for code in str(reason).split(",")
                 if code.strip().rstrip(".")]
        readme = answers.get("ReadMe") or {}
        if str(readme.get("text") or "") in ("MISSING",):
            codes = [code for code in codes
                     if code.casefold() != "readme missing"]
            waiting = sum(1 for row in rows if row.get("action") == "AF")
            note = str(notes.get(str(readme.get("note"))) or "")
            name = note.split(" does not exist")[0] or "the ReadMe"
            items.append(("documents", f"Write {name} in Doc/Technical."
                          + ("" if codes else " Then run again to file the "
                             f"{waiting} document(s).")))
        stopped: dict[str, str] = {}
        for row in rows:
            if row.get("action") == "BL":
                file = str(row.get("file"))
                note = str(notes.get(str(row.get("note"))) or "")
                note = note[len(file) + 2:] if note.startswith(f"{file}: ") \
                    else note
                stopped[file] = note.split(". ")[0].strip().rstrip(".")
        named: set[str] = set()
        for code in codes:
            files = [file for file, said in stopped.items()
                     if code.casefold() in {part.strip().casefold()
                                            for part in said.split(",")}]
            named.update(files)
            items.append(("documents", code[0].upper() + code[1:]
                          + (": " + ", ".join(files) if files else "") + "."))
        for file, said in stopped.items():
            if file not in named:
                items.append(("documents", f"{file}: "
                              + (f"{said}. " if said else "")
                              + "It stops the filing."))
    # CHANGED (2026-10-03, verifier round 1): each REVIEW or NOT RUN
    # reason that no row covers is an item too, for example an unread Doc
    # subfolder (BRAINSTORM section 7).
    for said in _doc_check().review_items(screen):
        items.append(("documents", said))
    for row in screen.get("rows") or []:
        if isinstance(row, dict) and row.get("action") == "HR":
            items.append(("documents", f"Decide what {row.get('file')} is."))
        elif isinstance(row, dict) and row.get("action") == "WA":
            note = str(notes.get(str(row.get("note"))) or "")
            items.append(("waived", f"{row.get('file')}: "
                          + note.split(": waived: ", 1)[-1]))
    actions = (proposed.get("actions") or []) if isinstance(proposed, dict) \
        else []
    if actions:
        items.append(("documents", f"{len(actions)} proposed action(s) are "
                                   "still open. proposed_actions.json lists "
                                   "them."))
    promotion = screen.get("promotion")
    if state == "PROCEED" and isinstance(promotion, dict):
        # CHANGED (2026-10-20, exact mirror): a file that moves to the
        # archive or is replaced waits for the copy too.
        try:
            waiting = sum(int(promotion.get(key) or 0)
                          for key in ("to_copy", "to_replace", "to_archive"))
        except (TypeError, ValueError):
            waiting = 0
        if waiting:
            items.append(("documents", "Copy the settled Doc into the _A_GLD "
                                       "folder."))
    if doc_dir is not None:
        # CHANGED (2026-10-03, verifier round 1): the copy never deletes,
        # so the old names that the adaptation folder keeps stay an item
        # on every run (BRAINSTORM section 3.3).
        old = _doc_check().old_names(doc_dir)
        if old:
            items.append(("documents",
                          _doc_check().old_names_sentence(len(old))))
    if doc_dir is not None:
        # CHANGED (2026-10-27, check audit): the item said that the
        # waiver is void. The waiver of a changed file still counts now.
        for name, reason in sorted(rr.voided_waiver_names(
                run.metadata_dir, doc_dir).items()):
            items.append(("documents", _doc_check().changed_waiver_sentence(
                name, reason)))
    if run.doc_code == 1:
        items.append(("documents", "doc-review: a file failed to move."))
    return items


def verdict(run: Run, doc_dir: Path | None) -> Any:
    """The verdict of the readiness rule, the open items, next and
    details."""
    # The verdict writes the readiness record with its flags (added
    # 2026-10-27, check audit).
    readiness = decide_readiness(run.metadata_dir, run.survey,
                                 doc_dir=doc_dir, record=True)
    items = verdict_items(run, doc_dir, readiness)
    run.view.verdict(
        readiness.ready, "harmonization-prep", items,
        next_command=("harmonization-prep "
                      + blocks.survey_argument(run.survey)
                      if readiness.ready else ""),
        details=blocks.details_path(run.out_root))
    return readiness


def verdict_items(run: Run, doc_dir: Path | None, readiness: Any, *,
                  copies: bool = True, extra: Any = (),
                  command: str = "harmonization-readiness"
                  ) -> list[tuple[str, str]]:
    """The numbered open items of the verdict.

    CHANGED (2026-11-20, one harmonization-prep): the items came from
    ``verdict``. The stage runner of harmonization-prep reads them too.
    It gives ``copies`` False and the items of its FORMATS block as
    ``extra``. They come after the other data items."""
    items = (data_items(run, copies=copies, command=command) + list(extra)
             + doc_items(run, doc_dir, command=command))

    def sentence(reason: str) -> str:
        return (reason[0].upper() + reason[1:]
                + ("" if reason.endswith(".") else "."))

    if not readiness.ready and not items:
        items = [("readiness", sentence(reason))
                 for reason in (readiness.stops or readiness.reasons)]
    if readiness.ready and not run.ran_docs:
        items = [item for item in items if item[0] != "documents"]
        # CHANGED (2026-10-27, check audit): a ready verdict can carry a doc
        # record that is not clean, as a flag. The item then says the
        # state of the record.
        clean = readiness.doc_state == "PROCEED"
        items.append(("documents", "The documents were not classified this "
                                   "run. The last recorded doc check is "
                      + ("clean." if clean else
                         f"{readiness.doc_state or 'missing'}, and that is a "
                         "flag.")))
    if readiness.ready and readiness.flags:
        # Added 2026-10-27 (check audit): each flag of the rule is an item
        # of the READY verdict. prep and the run go on. The owner: "checks
        # flag, never block".
        def same(text: str) -> str:
            # A flag of a check starts with its name, and the item of the
            # check says the same words without it.
            for head in ("data-check: ", "doc check: "):
                if text.startswith(head):
                    text = text[len(head):]
            return text.casefold().rstrip(".")

        shown = {same(text) for _, text in items}
        items += [("readiness", sentence(flag)) for flag in readiness.flags
                  if same(flag) not in shown]
    return items


# ---------------------------------------------------------------------------
# the run
# ---------------------------------------------------------------------------


def _undo_last(run: Run) -> bool:
    """Back: undo the last answer and forget it. False at the first
    question, or when the last answer cannot be undone."""
    view = run.view
    if run.answered and run.answered[-1].kind == "docs" \
            and run.answered[-1].effect in ("free", "explicit"):
        # doc-review ran with no question (--docs-live, or nothing to
        # send), so the question before is the one before doc-review.
        # doc-review runs again after it, free from the cache.
        run.answered.pop()
        run.docs_asked = False
    if not run.answered:
        view.dim("Back cannot go before this question.")
        return False
    last = run.answered[-1]
    if last.kept and last.kind != "docs":
        # A conversion wrote a new file. Back does not remove it, so the
        # question of the conversion does not come back.
        view.dim(f"Back cannot go before this question: {last.kept}.")
        return False
    run.answered.pop()
    said = last.undo() if last.undo is not None else ""
    view.blank()
    if last.kind == "convert":
        run.status[last.name] = ""
        view.undone(said or f"back to the conversion of {last.name}")
    elif last.kind == "archive":
        run.status[last.name] = "not converted"
        view.undone(said or f"back to the archive question of {last.name}")
    elif last.kind == "agent":
        run.agent_asked = False
        view.undone("back to the data prep agent question. What the "
                    "agent changed stays.")
    elif last.kind == "docs":
        # A paid step: its model calls are spent, and its answers stay in
        # the cache of the classifier. The question asks again.
        run.docs_asked = False
        view.undone("back to the doc-review question")
    return True


def next_question(run: Run) -> str:
    """The next question of the run: "convert:<file>", "archive:<file>",
    "agent", "docs" or ""."""
    for name in run.files:
        status = run.status.get(name, "")
        if status == "":
            return f"convert:{name}"
        if status == "not converted":
            return f"archive:{name}"
    if run.data_dirty:
        _data_check(run)
        run.view.state(_data_state(run), "data-check ran again")
    if not run.agent_asked and _data_state(run) != blocks.OK \
            and agent_possible(run):
        return "agent"
    if not run.docs_asked:
        return "docs"
    return ""


def sign_in(run: Run) -> str | None:
    """The line about no model connection, or the SIGN-IN block. Returns
    the model backend, or None when the run makes no model call.

    CHANGED (2026-11-20, one harmonization-prep): this part of run_blocks
    is its own function, so the stage runner (prep_stages.py) signs in
    the same way. The lines stay the same."""
    rr = _rr()
    view = run.view
    args = run.args
    rr._MODEL_OFF.clear()
    backend = rr.detect_model_backend()
    if backend is None:
        view.screen.emit("  " + view.mark_text("flag",
                                               child_screen.NO_CONNECTION))
    if rr.asks_sign_in(args, backend):
        # CHANGED (2026-10-27, check audit): a sign-in that did not
        # complete ended the run with exit code 1, before the free data
        # check. It is a flag now. The SIGN-IN block shows "not set", one
        # flag line names the missing value, and the run skips the model
        # steps and runs the free steps. The owner: "checks flag, never
        # block".
        stopped: dict[str, str] = {}

        def settle(flag, **kwargs):
            method, stop = gateway_sign_in.settle(flag, **kwargs)
            if stop:
                stopped["text"] = stop
                return "", ""
            return method, stop

        def run_settle(flag):
            prep_screen.sign_in_block(view, settle, flag)
            return "", stopped.get("text", "")

        if rr.sign_in_or_flag(args, run_settle, view.flag):
            backend = None
    return backend


def run_blocks(args: argparse.Namespace, survey: Path, out_root: Path,
               metadata_dir: Path, docreview_dir: Path) -> int:
    """harmonization-readiness on the vertical screen. Returns 0."""
    screen = child_screen.Screen(sys.stdout)
    view = blocks.Blocks(screen)
    run = Run(args, survey, out_root, metadata_dir, docreview_dir, view)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    view.title(f"GLD READINESS · {survey.name} · {stamp}")
    backend = sign_in(run)

    _data_check(run)
    data_block(run)
    plan_conversion(run)
    doc_dir = find_doc_dir(survey)
    while True:
        question = next_question(run)
        if not question:
            break
        try:
            if question.startswith("convert:"):
                ask_convert(run, question.split(":", 1)[1])
            elif question.startswith("archive:"):
                ask_archive(run, question.split(":", 1)[1])
            elif question == "agent":
                ask_agent(run)
            elif question == "docs":
                ask_docs(run, doc_dir)
        except blocks.Back:
            _undo_last(run)

    rerun_stale_docs(run, doc_dir, backend, "harmonization-readiness")
    ask_map(run, doc_dir, backend)
    verdict(run, doc_dir)
    return 0


def rerun_stale_docs(run: Run, doc_dir: Path | None, backend: str | None,
                     who: str) -> None:
    """The doc check again, when the data prep agent changed something
    after doc-review read the documents. It runs free from the cache.

    CHANGED (2026-11-20, one harmonization-prep): this part of run_blocks
    is its own function, so the stage runner calls it too. ``who`` is the
    command that the record of the doc check names."""
    if not run.stale_doc:
        return
    view = run.view
    panel, confirm = rerun_hooks(view, "the agent changed the survey")
    rerun = fresh_checks.rerun_doc_check(
        doc_dir=doc_dir, docs_dir=run.docreview_dir,
        metadata_dir=run.metadata_dir, survey_id=run.survey.name, who=who,
        confirm=confirm, panel=panel,
        may_ask=(run.args.docs_live is not False and backend is not None
                 and not (run.docs_action == "ask"
                          and not run.docs_approved)),
        why_not_ask="the billable doc-review was declined this run")
    view.dim(rerun.said)
