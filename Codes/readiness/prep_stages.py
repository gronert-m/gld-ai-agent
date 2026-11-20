"""The stages of the one harmonization-prep: doc prep, then data prep.

The owner, 2026-11-15, approved one command that runs doc prep, then the
data check, then the prep of today. This module runs the first four
blocks of that command, in this order:

* the stage line DOC PREP;
* DOCUMENTS: the doc check, with its billable box (readiness_blocks.ask_docs);
* DOC MAP: the free outline, then the billable map, only after the doc
  check ran (readiness_blocks.ask_map);
* the stage line DATA PREP;
* FILES: data-check and its table of the datasets
  (readiness_blocks.data_block, with the label FILES);
* FORMATS, in four parts: (a) each identical file goes to the Archive of
  its own Data folder with no question (identical_files.archive_identical),
  (b) each conversion asks its typed yes, and after a no the move to the
  Archive asks its typed yes, (c) each group of possible alternates asks
  about each file until one file stays (identical_files.ask_alternates),
  (d) the question of the data prep agent, when data-check still has a
  finding.

The functions of readiness_blocks draw each block, so a question keeps
the words of the screen of harmonization-readiness. The rule of
readiness gets ``copies_stop=False``: a group of copies that stays is a
flag, and it does not stop prep. A missing .dta still stops prep.

The owner asked for more white space on 2026-11-19: "there should eb more
white spaces, between FILES REVIEW line and the dataset table, and the
footnotes... same thing with FORMATS". So one blank line stands between
the state line of FILES and the table, and one between the table and the
notes. FORMATS has one blank line after its state line and one before
each question. The screen of harmonization-readiness keeps its lines.

A person sees the names "data prep agent" and "doc prep agent" (the
owner, 2026-11-19).

A run with no person at the keyboard asks no question in FORMATS. It
moves no file, it converts nothing, and it opens no agent. An identical
file and a group of possible alternates give a flag.

The answer "back" in FORMATS goes back to the question before, in
FORMATS. It does not go back to doc prep, because the doc check is a
billable step that back cannot undo.

The caller gives the screen (a ``blocks.Blocks``). ``run_stages`` runs
the blocks and decides readiness. ``Stages.items`` gives the open items
for the verdict. ``run_alone`` prints the title, the sign-in, the blocks
and a verdict on its own screen.
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import blocks  # noqa: E402
import child_screen  # noqa: E402
import identical_files  # noqa: E402
import readiness_blocks as rb  # noqa: E402
import readiness_rule  # noqa: E402

COMMAND = "harmonization-prep"
DOC_STAGE = "DOC PREP"
DATA_STAGE = "DATA PREP"
FILES_LABEL = "FILES"
FORMATS_LABEL = "FORMATS"
STAGE_ONE = "stage 1 of 2"
STAGE_TWO = "stage 2 of 2"
# The names that a person sees (the owner, 2026-11-19).
DATA_AGENT = "data prep agent"
DOC_AGENT = "doc prep agent"

ALL_FORMATS = "Each dataset has one .dta in Data/Stata."
NO_DTA = "There is no .dta in Data/Stata yet."
NO_KEYBOARD_CONVERT = ("No person is at the keyboard, so the run converts "
                       "nothing.")
NO_DOCS = "You gave --no-docs."


# ---------------------------------------------------------------------------
# the white space of FORMATS
# ---------------------------------------------------------------------------


class Spaced:
    """A screen that puts one blank line before the next output.

    After ``gap()``, the next line of the block comes after one blank
    line. A question, an agent question and a billable box print their
    own blank line, so they take the place of the gap, and the block
    never shows two blank lines. Every other name goes to the screen
    under it."""

    _OUTPUT = frozenset({"line", "dim", "fact", "facts", "state", "mark",
                         "done", "flag", "fail", "off", "undone", "table"})
    _OWN_BLANK = frozenset({"question", "agent", "blank"})

    def __init__(self, view: Any) -> None:
        object.__setattr__(self, "_view", view)
        object.__setattr__(self, "_pending", False)

    def gap(self) -> None:
        object.__setattr__(self, "_pending", True)

    def __getattr__(self, name: str) -> Any:
        found = getattr(self._view, name)
        if name in self._OUTPUT:
            def output(*args: Any, **kwargs: Any) -> Any:
                if self._pending:
                    object.__setattr__(self, "_pending", False)
                    self._view.blank()
                return found(*args, **kwargs)

            return output
        if name in self._OWN_BLANK:
            def own(*args: Any, **kwargs: Any) -> Any:
                object.__setattr__(self, "_pending", False)
                return found(*args, **kwargs)

            return own
        return found

    def __setattr__(self, name: str, value: Any) -> None:
        setattr(self._view, name, value)


# ---------------------------------------------------------------------------
# the state of one run
# ---------------------------------------------------------------------------


@dataclass
class Stages:
    """What one run of the stages knows.

    ``run`` is the run of the readiness blocks. ``identical`` and
    ``alternates`` are the outcomes of the two parts of FORMATS that
    identical_files does. ``readiness`` is the decision of the rule after
    the blocks."""

    run: rb.Run
    doc_dir: Path | None
    backend: str | None
    keyboard: bool
    force: bool = False
    identical: identical_files.Outcome = field(
        default_factory=identical_files.Outcome)
    alternates: identical_files.Outcome = field(
        default_factory=identical_files.Outcome)
    alternates_done: bool = False
    doc_answers: list = field(default_factory=list)
    readiness: Any = None

    @property
    def format_items(self) -> list[tuple[str, str]]:
        """The items of the identical files and of the alternates."""
        return list(self.identical.items) + list(self.alternates.items)

    def items(self) -> list[tuple[str, str]]:
        """The numbered open items of doc prep and data prep, for the
        verdict. ``decide`` must run first."""
        readiness = self.readiness if self.readiness is not None \
            else decide(self)
        return rb.verdict_items(self.run, self.doc_dir, readiness,
                                copies=False, extra=self.format_items,
                                command=COMMAND)


def stage_args(args: argparse.Namespace) -> argparse.Namespace:
    """A copy of ``args`` with each name that the blocks read.

    The flags of harmonization-prep and of harmonization-readiness are
    not the same set, so a name that is missing takes its default."""
    held = argparse.Namespace(**vars(args))
    for name, value in (("convert", None), ("docs_live", None),
                        ("no_chat", False), ("force", False),
                        ("sign_in", None), ("provider", "company")):
        if not hasattr(held, name):
            setattr(held, name, value)
    return held


def start(args: argparse.Namespace, survey: Path, out_root: Path,
          metadata_dir: Path, docreview_dir: Path, *, view: Any,
          backend: str | None, keyboard: bool | None = None) -> Stages:
    """The state of a run before its first block.

    ``out_root`` is Work/harmonization-readiness, with ``metadata_dir``
    and ``docreview_dir`` in it, so the checks write the files that the
    screen of harmonization-readiness writes. ``keyboard`` is None to ask
    the terminal."""
    held = stage_args(args)
    metadata_dir.mkdir(parents=True, exist_ok=True)
    run = rb.Run(held, Path(survey), Path(out_root), Path(metadata_dir),
                 Path(docreview_dir), view)
    if keyboard is None:
        keyboard = identical_files.has_keyboard()
    return Stages(run=run, doc_dir=readiness_rule.find_doc_dir(survey),
                  backend=backend, keyboard=bool(keyboard),
                  force=bool(held.force))


# ---------------------------------------------------------------------------
# doc prep
# ---------------------------------------------------------------------------


def doc_prep(stages: Stages) -> None:
    """The stage line DOC PREP, then DOCUMENTS and DOC MAP."""
    run = stages.run
    view = run.view
    if run.args.docs_live is False:
        view.label(DOC_STAGE, view.state_text(blocks.NOT_RUN))
        view.line(NO_DOCS)
        run.docs_skip = "--no-docs was given"
        run.docs_asked = True
        return
    view.label(DOC_STAGE, STAGE_ONE)
    while not run.docs_asked:
        try:
            rb.ask_docs(run, stages.doc_dir)
        except blocks.Back:
            # The doc check is the first question of the run, so back
            # can only ask it again.
            rb._undo_last(run)
    rb.ask_map(run, stages.doc_dir, stages.backend)
    # Back in data prep does not reach the doc check.
    stages.doc_answers = list(run.answered)
    run.answered = []


# ---------------------------------------------------------------------------
# data prep
# ---------------------------------------------------------------------------


def _groups(report: dict | None) -> list[dict]:
    return [group for group in (report or {}).get("possible_variant_groups")
            or [] if len(group.get("files") or []) >= 2]


def _count(number: int, one: str, many: str) -> str:
    return f"{number:,} {one if number == 1 else many}"


def formats_label(run: rb.Run, plan: identical_files.Plan) -> str:
    """The first text of FORMATS: what the block has to do, or its state.

    The files to convert leave out each identical file that goes to the
    Archive, because the run does not offer to convert a copy."""
    moving = {path.name for folder in plan.folders for path in folder.moving}
    to_convert = [name for name in rb._conversion_names(run.report)
                  if name not in moving]
    parts = []
    if plan.count:
        parts.append(_count(plan.count, "identical file", "identical files"))
    if to_convert:
        parts.append(_count(len(to_convert), "file to convert",
                            "files to convert"))
    groups = len(_groups(run.report))
    if groups:
        parts.append(_count(groups, "group of possible alternates",
                            "groups of possible alternates"))
    if parts:
        return ", ".join(parts)
    state = rb._data_state(run)
    if state == blocks.OK and plan.cross:
        state = blocks.REVIEW
    return run.view.state_text(state)


def _next_question(stages: Stages) -> str:
    """The next question of FORMATS: "convert:<file>", "archive:<file>",
    "alternates", "agent" or ""."""
    run = stages.run
    if stages.keyboard:
        for name in run.files:
            status = run.status.get(name, "")
            if status == "":
                return f"convert:{name}"
            if status == "not converted":
                return f"archive:{name}"
    if run.data_dirty:
        rb._data_check(run)
        run.view.state(rb._data_state(run), "data-check ran again")
    if not stages.alternates_done and _groups(run.report):
        return "alternates"
    if stages.keyboard and not run.agent_asked \
            and rb._data_state(run) != blocks.OK and rb.agent_possible(run):
        return "agent"
    return ""


def _alternates(stages: Stages) -> None:
    run = stages.run
    outcome = identical_files.ask_alternates(
        run.view, run.report, run.answered, survey=run.survey,
        metadata_dir=run.metadata_dir, keyboard=stages.keyboard,
        force=stages.force)
    # A later call after back gives the items of each group again, so the
    # last outcome replaces the one before.
    stages.alternates = outcome
    stages.alternates_done = True
    if outcome.changed:
        run.data_dirty = True


def formats(stages: Stages) -> None:
    """The FORMATS block: identical files, each conversion, each group of
    possible alternates, then the question of the data prep agent."""
    run = stages.run
    base = run.view
    view = Spaced(base)
    run.view = view
    try:
        plan = identical_files.plan_identical(run.report)
        view.label(FORMATS_LABEL, formats_label(run, plan))
        view.gap()
        if plan.folders or plan.cross:
            stages.identical = identical_files.archive_identical(
                view, run.report, survey=run.survey,
                metadata_dir=run.metadata_dir, keyboard=stages.keyboard,
                force=stages.force)
            if stages.identical.changed:
                rb._data_check(run)
                view.state(rb._data_state(run), "data-check ran again")
        rb.plan_conversion(run)
        if run.files and not stages.keyboard:
            view.dim(NO_KEYBOARD_CONVERT)
        report = run.report or {}
        if not (plan.folders or plan.cross or run.files
                or _groups(run.report)) and run.report is not None:
            if not report.get("harmonization_can_begin"):
                view.line(NO_DTA)
            elif rb._data_state(run) == blocks.OK:
                view.line(ALL_FORMATS)
        while True:
            question = _next_question(stages)
            if not question:
                break
            try:
                if question.startswith("convert:"):
                    rb.ask_convert(run, question.split(":", 1)[1])
                elif question.startswith("archive:"):
                    rb.ask_archive(run, question.split(":", 1)[1])
                elif question == "alternates":
                    _alternates(stages)
                elif question == "agent":
                    rb.ask_agent(run)
            except blocks.Back:
                if identical_files.undo_last(view, run.answered):
                    # A file of a group of alternates is back, so its
                    # question comes again.
                    run.data_dirty = True
                    stages.alternates_done = False
                else:
                    rb._undo_last(run)
        rb.rerun_stale_docs(run, stages.doc_dir, stages.backend, COMMAND)
    finally:
        run.view = base


def data_prep(stages: Stages) -> None:
    """The stage line DATA PREP, then FILES and FORMATS."""
    run = stages.run
    run.view.label(DATA_STAGE, STAGE_TWO)
    rb._data_check(run)
    rb.data_block(run, label=FILES_LABEL, spaced=True)
    formats(stages)


# ---------------------------------------------------------------------------
# the decision and the runs
# ---------------------------------------------------------------------------


def decide(stages: Stages) -> Any:
    """The rule of readiness after the blocks. A group of copies that
    stays is a flag. The readiness record goes into the metadata folder,
    as the screen of harmonization-readiness writes it."""
    run = stages.run
    stages.readiness = readiness_rule.decide_readiness(
        run.metadata_dir, run.survey, doc_dir=stages.doc_dir, record=True,
        copies_stop=False)
    return stages.readiness


def run_stages(args: argparse.Namespace, survey: Path, out_root: Path,
               metadata_dir: Path, docreview_dir: Path, *, view: Any,
               backend: str | None,
               keyboard: bool | None = None) -> Stages:
    """Doc prep, then data prep, on ``view``, then the decision.

    The caller prints the title and settles the sign-in first. Returns
    the state of the run, with ``readiness`` set."""
    stages = start(args, survey, out_root, metadata_dir, docreview_dir,
                   view=view, backend=backend, keyboard=keyboard)
    doc_prep(stages)
    data_prep(stages)
    decide(stages)
    return stages


def run_alone(args: argparse.Namespace, survey: Path, out_root: Path,
              metadata_dir: Path, docreview_dir: Path, *,
              keyboard: bool | None = None, stream: Any = None) -> int:
    """The stages on their own screen: the title, the sign-in, the blocks
    and a verdict. Returns 0."""
    screen = child_screen.Screen(stream if stream is not None
                                 else sys.stdout)
    view = blocks.Blocks(screen)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    view.title(f"GLD PREP · {Path(survey).name} · {stamp}")
    stages = start(args, survey, out_root, metadata_dir, docreview_dir,
                   view=view, backend=None, keyboard=keyboard)
    stages.backend = rb.sign_in(stages.run)
    doc_prep(stages)
    data_prep(stages)
    readiness = decide(stages)
    view.verdict(readiness.ready, COMMAND, stages.items(),
                 next_command=(f"{COMMAND} " + blocks.survey_argument(survey)
                               if readiness.ready else ""),
                 details=blocks.details_path(out_root))
    return 0
