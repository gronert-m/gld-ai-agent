#!/usr/bin/env python3
r"""The profile, label, classification and assembly work for one survey.

    harmonization-prep <survey folder>

THE NEW ORDER. CHANGED (2026-11-21, one harmonization-prep): the owner
approved one command on 2026-11-15. The command runs doc prep (DOCUMENTS,
DOC MAP), then data prep (FILES, FORMATS, PROFILE, LABELS, DATASETS, KEYS,
ASSEMBLY), then one verdict (prep_stages.py, _run_blocks). The stages
replace the readiness gate below: the rule of readiness decides after
FORMATS and again at the verdict, and the verdict writes the readiness
record. One box, "billable step: data prep", asks one typed yes before the
classification, the key search and the joins. --classify-live and
--assemble-live give that yes. An Enter, a no or no answer starts no model
call and keeps each saved result of an earlier run. The prep agent
question comes after each verdict. A run with no person at the keyboard
gives no answer to a billable question, so it makes no model call.
--no-stages keeps the order of release 25 below for one release, and the
long screen (GLD_SCREEN=long) keeps it too. The text below describes that
old order.

A SEPARATE command from harmonization-readiness, run independently and by
hand once that one has come out clear. Readiness answers one question,
whether the survey's data and documents are in order; a label gap is not
an answer to that question, and mixing the two meant a survey with perfect
data and documents still read as unfinished because forty variables had no
label.

So this command does not run inside readiness. It asks the one
readiness rule, readiness_rule.
decide_readiness, which the readiness chat and the closing of
harmonization-readiness also ask. The rule reads readiness's OWN LOGS,
data_log.jsonl and doc_log.jsonl in the survey's
Work/harmonization-readiness/metadata, and waivers.json beside them. Both
checks must be clean, the doc check must have left no document unfiled, and
the waivers it applied must still be active. Otherwise it refuses, gives the
reasons and the next steps, because there is no point profiling variables
in a dataset that is still going to be converted, or labelling a survey
whose documents nobody has filed. Pass --force to override.

THE COURTESY CHECK. Before the rule decides, the gate reads the last
recorded state of each check. When a state is not clean (REVIEW, BLOCKED,
NOT RUN or another word), prep runs data-check again (free) and the doc
check again (free from the answer cache; a paid run asks first, with the
cost text of the chat's run_doc_check), and the rule then decides on the
fresh records (fresh_checks.courtesy_check). One line says what changed.
When a state was never recorded, nothing runs, and prep says to run
harmonization-readiness first. When the doc check cannot run, for
example with no live_config.yaml from an earlier live doc run, one line
says so and the rule decides on the old record.

The steps, in order:

  1. The readiness gate runs the courtesy check, asks the readiness rule
     and stops a run that is early.
  2. ONE QUESTION: "Run the variable and categories profile and the
     labels?" One yes covers the profile, the label check and the label
     proposals. --profile answers yes and --no-profile answers no. A run
     with no person at the keyboard takes no.
  3. On yes, the variable and category profiles are built in Python into
     one workbook, Work/harmonization-prep/varprofile/output/
     <stub>_harmonizer_workbook.xlsx. Raw data are never overwritten.
  4. The label check counts the variables and the categories that carry a
     label and the ones that do not. It reads the datasets itself.
  5. A billable model session proposes missing variable labels from the
     survey's own documents. The yes of step 2 covers it. The model gets a
     list of the files in Doc/Questionnaires and Doc/Technical and fetches
     only the pages and rows that it needs. A table that looks like a data
     export with respondent rows is listed only when you include it, after
     one question. Code first takes every label that an exact source gives,
     such as a DDI codebook, and the model does not get those variables.
  6. A review queue shows the source variable, proposed label, question and
     page. A person can accept, edit, reject or defer each item. Accepted and
     edited labels go into blank workbook cells only and are published in
     Work/harmonization-prep/labels/reviewed-labels.json; accepted variable
     labels are also listed in labels/variable_labels.do. Rejected text and
     deferred proposals do not become labels. The raw data are never opened
     for writing.
  7. On no, THE LABEL QUESTION lists the variables with no real variable
     label before the classification (label_gate.py), at most 15 names and
     then "and N more", and asks "Do you want to add labels? (y/n)" after
     the consent text of what the proposals send. On yes it runs the
     profile and the labels. A no, --no-profile, --no-labels or no person
     at the keyboard goes on with no proposals, and the classification
     reads the names and the labels that the files have. Labels are
     optional (the owner, 2026-10-02). Until then this step was the label
     gate, and a no stopped the classification.
  8. Classification starts automatically, with a billable notice. The
     model says what each dataset is and whether it is relevant to GLD.
     When the profile and the labels ran,
     the call reviews each variable with its proposed label and each
     categorical variable with its category texts. The code, not the
     model, marks one relevant dataset the master; a dataset the model
     finds not relevant is X.
  9. A bounded agent session finds the unique ID key of each relevant
     dataset automatically, with a billable notice. When no key is unique,
     it keeps the best key
     it measured, and the uniqueness table shows that row FLAGGED. Then
     the duplicate step, an agent with its own question, reads the nature
     of the duplicates of each best key and submits rules the code
     measures: drop the exact copies, add a visit or period column to
     the key, keep the most complete row, or number the rows in dup_seq.
     --duplicates-live answers yes and --no-duplicates answers no. Then
     the key agent's session submits the join of each U dataset, measured
     on the data after the rules. The code then builds the assembly plan
     and writes assembly.do, with the rules in section 1.3. Python plans;
     Stata merges. Stata runs assembly.do as a check run and the log gives
     the _merge counts of each merge. You type what each merge keeps, and
     Stata then runs the final assembly.do and saves the
     assembled dataset in the survey's durable Work folder. Python saves
     no dataset. An X dataset gets no key search and is not merged.
 10. The board prints what each step found.
 11. The harmonization-prep agent opens over everything this command
     wrote. It reads the two tables, measures keys for free, and can
     change the plan, set a keep rule, refresh assembly.do and run it in
     Stata, each behind a typed yes. Its variable_profile tool gives the
     variable profile of one dataset on demand, and its
     apply_label_proposals tool writes the accepted variable labels into
     Work/harmonization-prep/labels/variable_labels.do after a typed
     yes. Pass --chat-only to open it again later on a survey that
     already has the reports, without running a single step.

THE VERTICAL SCREEN. CHANGED (2026-10-02, screens build): every run
prints the vertical screen of prep_screen.py and blocks.py, by hand and
with GLD_PILOT=1 (_run_blocks). The owner, 2026-10-02: "can we please
make it minialist sure, but it has to eb organized and colored... i like
how we organized the harmonization console, maybe we can align". The
order of the questions there: the free profile workbook (its own
question), the label check and the preview of the variables with no
variable label, the label question in one billable line, the notices
for classification, key search and the Stata runs, the merge keep choices, and
the prep agent question ("Type yes to open it (Enter skips):"). A step
that does not run prints a NOT RUN block, a stop prints its reason, and
the run ends on one verdict with the numbered open items. The answer
"back" returns to the question before. The prep log keeps every question
in full with its answer, the --force point, the closing, the blocks and
the files written. GLD_SCREEN=long keeps the long screens described in
the steps above.

--profiles-only builds the profile workbook alone. --fresh-workbook
rebuilds it without the labels and notes of the earlier workbook.
--workbook names the workbook the accepted labels go into, and
--apply-proposed-labels writes every eligible label without a question.

THE SIGN-IN QUESTION. After the readiness gate and before any model step,
the run asks once which sign-in to use: App (client credentials, World
Bank network only, not on the VPN) or Desktop (gateway_sign_in.py).
--sign-in app or --sign-in desktop answers with no prompt. A run with no
person at the keyboard takes WB_AUTH_METHOD from the settings. A paid doc
check of the courtesy check asks it after its own typed yes. The answer
reaches the agent and every other child process. --profiles-only, a run
with no team name, a run with every billable step off and the short form
(GLD_PILOT=1, a child form) do not ask.

ONE FOLDER FOR PREP. Every file this command and its agent write goes
into the survey's durable Work/harmonization-prep folder (prep_paths.py):
the reports, the profile workbook with its CSVs, receipt and logs in
varprofile/, assembly.do, the prep log, the Stata logs and scratch, the
assembled dataset in assembly/ and the label do-file in labels/. The
readiness outputs stay in Work/harmonization-readiness. This command
reads them there, for the gate, and only the courtesy check's data-check
and doc check write their run records there. Until 2026-09-19 prep wrote into
Work/harmonization-readiness/metadata. It never moves or deletes a file
there, and --chat-only says so when a survey has prep outputs only there.

On Windows a survey path can pass 260 characters, so the prep folder gets
a temporary drive alias (short_paths.py) for Python's own reads and writes
during the run. The alias is never shown and never written into a file:
every path on the screen and in every file names the durable folder.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
sys.path.insert(0, str(HERE))

import prep_screen  # noqa: E402
import runlog  # noqa: E402
import ui  # noqa: E402
from label_summary import LabelSummary  # noqa: E402
from prep_paths import (  # noqa: E402
    LABELS_FOLDER, PREP_DIRNAME, old_place_sentence,
)
from short_paths import (  # noqa: E402
    ShortPathError, display_path_text, durable_screen, durable_text,
    short_output_path, shown_as,
)
from survey_paths import survey_folder_of  # noqa: E402
from survey_tools import PREVIEW_COLS, PREVIEW_ROWS  # noqa: E402
import gateway_sign_in  # noqa: E402
from wb_auth import NO_TEAM_SENTENCE  # noqa: E402
from run_readiness import (  # noqa: E402
    CONSENT_CONTRACT, OUT_DIRNAME, ask_to, detect_model_backend,
    ensure_dependencies, find_work_folder, format_elapsed,
    model_steps_plan, step_consent,
)

# The readiness rule lives in readiness_rule, the one module that the chat,
# this gate and the closing of harmonization-readiness all call. The names
# stay importable from here for the tests and for other callers.
from readiness_rule import (  # noqa: E402
    CHECK_NAME, CLEAN_STATE, decide_readiness, find_doc_dir,
    last_check_state, readiness_gate,
)
# The courtesy check at the gate: both checks again on a record that is
# not clean.
import fresh_checks  # noqa: E402

# Prep runs independently of readiness, including when main is called twice
# in one process. Only this run's outcomes may decide its exit status.
_PREP_BOARD: list[tuple[str, str, str, str]] = []

# The text of --help before the options. The module docstring above is for
# a person who reads the code, so the help text is a short one of its own.
HELP_TEXT = """\
All work on one survey before the harmonization.

    harmonization-prep <survey folder>

The command has two stages.

  DOC PREP   It checks and files the documents, and it maps them.
  DATA PREP  It checks the data files and converts them to Stata. It
             builds the variable profile and adds labels. It finds the
             function of each dataset, the keys and the joins. It
             assembles one dataset.

One verdict closes the run: READY for harmonization, or NOT READY with
the open items. Then you can open the prep agent.

Each billable step asks a typed yes first. A run with no person at the
keyboard makes no model call.

The command moves a data file with no question in one case. Two files
of one Data folder hold the same bytes. One file stays, and the other
goes to the Archive of that folder. A readme.txt there gives the reason.

harmonization-readiness is now a part of this command."""

# The two dim lines under the title. They show for one release, so a person
# who knows the old order learns of the new one and of the way back.
NEW_ORDER_LINES = (
    "This command now starts with the doc check and the data check.",
    "The flag --no-stages gives the old order.",
)


def board_row(mark: str, step: str, finding: str, elapsed: str = "") -> None:
    _PREP_BOARD.append((mark, step, finding, elapsed))


def print_board() -> None:
    if _PREP_BOARD:
        ui.step_table(_PREP_BOARD)


# ---------------------------------------------------------------------------
# the question, the profile and the label question
# ---------------------------------------------------------------------------

# What a yes to the profile starts, said by the question and by the label
# question.
PROFILE_WORK = ("builds the profile workbook, checks the labels and asks "
                "the model to propose missing variable labels from the "
                "survey's questionnaires and codebooks, which is billable.")
# What the label proposals send, stated in the shared consent text.
PROPOSALS_SEND = ("For each variable that needs a label, the model gets "
                  "the name, the current label and up to 40 distinct "
                  "observed values from the data. When the survey has "
                  "questionnaires or codebooks, the model gets a list of "
                  "them and reads only the pages and rows that it asks for. "
                  "No document is attached in full.")
# The one question before the profile. One yes covers the profile, the
# label check and the label proposals; the proposals ask nothing more.
PROFILE_QUESTION = ("Run the variable and categories profile and the "
                    f"labels? This {PROFILE_WORK} {PROPOSALS_SEND} (y/n)")
# The label question's sentences, said when the profile did not run and
# variables have no variable label. The owner, 2026-10-02: "don't make
# labels mandatory in the data label proposal stage, it should list down,
# these are the variables without a label, truncated only until 15... do
# you want to add labels? It should ask that". Until then this was the
# label gate, and a no stopped the classification.
LABELS_HEAD = "These variables have no variable label:"
LABELS_OPTIONAL = ("Labels are optional. Without them, the dataset "
                   "classification reads the variable names and the labels "
                   "that the files have.")
LABELS_CONSENT = f"A yes {PROFILE_WORK} {PROPOSALS_SEND}"
LABELS_QUESTION = "Do you want to add labels? (y/n)"
LABELS_NO = ("The run goes on without new labels. The dataset "
             "classification reads the variable names and the labels that "
             "the files have.")
NO_KEYBOARD = "no person at the keyboard"


def read_yes_no(question: str) -> bool | None:
    """True for yes, False for no, None when no person is at the keyboard.

    A run with no keyboard reaches EOF, and a run whose input is captured
    raises OSError. Both are no person, and no person is never a yes.
    """
    try:
        answer = ui.ask(f"   {question} ")
    except (EOFError, OSError):
        return None
    return ui.is_yes(answer)


# The prep log of this run, one for each prep folder. CHANGED (2026-10-02,
# screens build, option F4): every entry of one run goes under one run
# heading of prep_log.md. Until then each call made a new log with the run
# id of its second, so one run could split under two headings.
_LOGS: dict[str, Any] = {}


def _prep_log(prep_dir: Path, survey: Path):
    """The prep log in the prep folder, or None. It never stops a run."""
    key = str(Path(prep_dir))
    if key in _LOGS:
        return _LOGS[key]
    try:
        log = runlog.RunLog(prep_dir, "prep", survey.name)
    except Exception:  # noqa: BLE001
        return None
    _LOGS[key] = log
    return log


def _record_answer(log, question: str, approved: bool, how: str) -> None:
    """One consent entry for a person's answer or a flag. No entry for
    no person: EOF has no person behind it."""
    if log is None or how == NO_KEYBOARD:
        return
    # CHANGED (2026-10-02, screens build, option F4): the full question.
    # Until then the log cut it at 120 characters.
    log.record("consent", actor="flag" if how.startswith("--") else "person",
               outcome="done" if approved else "declined",
               answer="yes" if approved else "no",
               question=question, how=how)


def profile_decision(args: argparse.Namespace) -> tuple[bool, str]:
    """(whether the profile and the labels run, why), asking when needed.

    --profile (or --labels-live, the older spelling of the same consent)
    answers yes and --no-profile answers no. Without either the question
    is asked once, and a run with no person at the keyboard takes no.
    """
    print(f"   {PROFILE_QUESTION}")
    given = getattr(args, "profile_live", None)
    if given is True:
        flag = getattr(args, "profile_how", None) or "--profile"
        print(f"   yes: {flag} was given.")
        return True, f"{flag} was given"
    if given is False:
        print("   no: --no-profile was given.")
        return False, "--no-profile was given"
    answer = read_yes_no("Type y or n:")
    if answer is None:
        print(f"   no: {NO_KEYBOARD}.")
        return False, NO_KEYBOARD
    return (True, "confirmed") if answer else (False, "not confirmed")


def labels_decision(args: argparse.Namespace) -> tuple[bool, str]:
    """The answer to the label question: (add labels, why).

    A yes runs the profile and the label proposals, as a yes to the profile
    question does. --no-profile and --no-labels answer no. A run with no
    person at the keyboard takes no. A no never stops the run.
    """
    print(f"   {LABELS_CONSENT}")
    print(f"   {LABELS_QUESTION}")
    if getattr(args, "profile_live", None) is False:
        print("   no: --no-profile was given.")
        return False, "--no-profile was given"
    if getattr(args, "labels_live", None) is False:
        print("   no: --no-labels was given.")
        return False, "--no-labels was given"
    answer = read_yes_no("Type y or n:")
    if answer is None:
        print(f"   no: {NO_KEYBOARD}.")
        return False, NO_KEYBOARD
    return (True, "confirmed") if answer else (False, "not confirmed")


def run_label_gate(datasets: list[Path]) -> dict:
    """List the variables with no variable label. Counts and names only.

    Returns label_gate.check's answer with "lines", the list of at most
    label_gate.LIST_LIMIT names and "and N more", or {"error": text} when
    the check itself will not import.
    """
    varprofile = str(CODES / "varprofile")
    added = varprofile not in sys.path
    if added:
        sys.path.insert(0, varprofile)
    try:
        import label_gate  # noqa: PLC0415
    except Exception as exc:  # noqa: BLE001 - reported by the caller
        return {"error": f"{type(exc).__name__}: {exc}"}
    finally:
        if added and varprofile in sys.path:
            sys.path.remove(varprofile)
    result = label_gate.check(datasets)
    result["lines"] = label_gate.listing(result["unlabelled"])
    result["total"] = sum(int(counts.get("without_label") or 0)
                          for counts in result["unlabelled"])
    return result


def build_the_profiles(survey: Path, out_root: Path,
                       durable_out_root: Path | None = None, *,
                       fresh_workbook: bool = False,
                       view=None, datasets: int = 0) -> dict | None:
    """Build the variable profile and the categories profile.

    ``out_root`` is the prep folder, Work/harmonization-prep, and it may
    be the drive alias of the run. The workbook, the profile CSVs, the
    build receipt and the logs go into its varprofile folder. Every path
    the build returns and saves names the durable folder.

    A failure here is reported and does NOT stop the run. The completeness
    check reads the datasets directly and needs no workbook; only writing
    the labels into the workbook does. Returns the build result, or None
    when the module would not load.

    ``view`` is the short form of the pilot (prep_screen.PilotView), or
    None by hand. ``datasets`` is the number of datasets it names.
    """
    if view is None:
        ui.step("variable and categories profile")
    started = time.perf_counter()

    def error_text(error):
        return durable_text(display_path_text(error, out_root,
                                              durable_out_root or out_root))

    try:
        sys.path.insert(0, str(CODES / "varprofile"))
        import build_profiles  # noqa: PLC0415
    except Exception as exc:  # noqa: BLE001
        if view is not None:
            view.profile_end(None, 0.0, "The profile module cannot load: "
                             f"{type(exc).__name__}.")
        else:
            print(f"   not built: the module would not load ({error_text(exc)})")
        board_row("FAIL", "variable and categories profile", "module could not be imported")
        return None
    # Profile generation uses Python on every machine. A failed build is
    # reported once and the run continues.
    echo = None
    if view is not None:
        # The lines of the build move the live line; they do not print.
        echo = view.profile_start(datasets)
    else:
        print("   Creating the variable and category profiles.")
    path_options = ({"durable_out_root": durable_out_root}
                    if durable_out_root != out_root and durable_out_root else {})
    if fresh_workbook:
        path_options["fresh_workbook"] = True
    try:
        with (contextlib.redirect_stdout(echo) if echo is not None
              else contextlib.nullcontext()):
            result = build_profiles.build(survey, out_root, "",
                                          engine="python", **path_options)
    except Exception as exc:  # noqa: BLE001 - a profiler fault is not a crash
        if view is not None:
            view.profile_end(None, time.perf_counter() - started,
                             f"{type(exc).__name__}: {error_text(exc)}")
        else:
            print(f"   not built: {type(exc).__name__}: {error_text(exc)}")
        board_row("FAIL", "variable and categories profile", f"not built: {error_text(exc)}",
                  format_elapsed(time.perf_counter() - started))
        return {"status": "failed", "reason": error_text(exc)}
    if view is not None:
        view.profile_end(
            {**result, "workbook": error_text(result["workbook"])
             if result.get("workbook") else None},
            time.perf_counter() - started,
            error_text(result.get("reason") or result.get("status") or ""))
    if result["status"] == "built":
        if view is None:
            print(f"   {len(result.get('datasets', []))} dataset(s) "
                  f"profiled. Compiled in {error_text(result['workbook'])}")
        board_row("ok", "variable and categories profile",
                  f"{len(result.get('datasets', []))} dataset(s) profiled",
                  format_elapsed(time.perf_counter() - started))
        return result
    if view is None:
        print(f"   not built: {error_text(result['reason'] or result['status'])}")
        if result.get("log"):
            print(f"   Details: {error_text(result['log'])}")
        print("   No new profile workbook was published.")
    board_row("skip" if result["status"] == "no_datasets" else "FAIL",
              "variable and categories profile",
              error_text(result["reason"] or result["status"]),
              format_elapsed(time.perf_counter() - started))
    return result


def group_label_proposals(outcome: dict) -> list[dict]:
    """The plan's proposed writes as one numbered list, grouped per dataset.

    Returns [{"dataset": name, "items": [...]}, ...]. Each item is
    {"n": number, "key": stable key, "text": one display line}. The
    number exists only for the person at the keyboard. The write itself
    is aimed by key, (dataset, variable) or (dataset, variable, code),
    so a workbook edit between the question and the answer cannot move a
    label onto another row. The order is fixed, datasets alphabetically
    and rows in sheet order, so the same plan shows the same numbers on
    every run.
    """
    by_dataset: dict[str, list[dict]] = {}
    for detail in outcome.get("sheets", {}).values():
        for change in detail.get("changes", []):
            if change.get("label") is None:
                continue
            key = change["key"]
            word = {"proposed (sure)": "sure",
                    "proposed (unsure)": "unsure",
                    "recovered (exact)": "from exact source"}.get(
                        change["mark"], str(change["mark"]))
            if len(key) == 3:
                text = f'{key[1]} = {change.get("raw_value", key[2])}: "{change["label"]}" ({word})'
            else:
                text = f'{key[1]}: "{change["label"]}" ({word})'
            # The variable, the label and the word, for the short form of
            # the pilot (prep_screen), which prints them as columns.
            by_dataset.setdefault(key[0], []).append({
                "key": key, "text": text, "variable": key[1],
                "label": change["label"], "word": word})
    groups: list[dict] = []
    number = 0
    for dataset in sorted(by_dataset):
        items = by_dataset[dataset]
        for item in items:
            number += 1
            item["n"] = number
        groups.append({"dataset": dataset or "(dataset unknown)",
                       "items": items})
    return groups


def read_group_choice(answer: str, valid: set[int]) -> tuple[str, set[int]]:
    """What one group answer means.

    Returns ("all", every number), ("skip", empty), ("some", the chosen
    numbers) or ("invalid", empty). The word all and number lists like
    "1-3,7" are accepted, with spaces ignored. A number outside ``valid``
    makes the whole answer invalid, because writing a different subset
    than the person named is worse than asking again. Enter means skip,
    because silence is no.
    """
    text = str(answer or "").replace(" ", "").lower()
    if not text:
        return "skip", set()
    if text == "all":
        return "all", set(valid)
    numbers: set[int] = set()
    for token in text.split(","):
        first, dash, last = token.partition("-")
        if not dash:
            last = first
        if not (first.isdigit() and last.isdigit()):
            return "invalid", set()
        low, high = int(first), int(last)
        if low > high:
            return "invalid", set()
        numbers.update(range(low, high + 1))
    if not numbers or not numbers <= valid:
        return "invalid", set()
    return "some", numbers


def label_group_question(dataset: str, count: int, book_name: str) -> str:
    """The consent question one skipped dataset group is logged under."""
    return f"write {count} proposed label(s) for {dataset} into {book_name}"


# Said under the chooser and on the confirmation box. One text, so the
# person reads the same rule at both moments.
LABEL_WRITE_EXPLAINER = [
    "Only BLANK cells are filled. A cell whose label only repeats the",
    "variable name counts as blank. A real label the survey carries is",
    "never overwritten, and every row gets a label_source column saying",
    "whether its label is raw or proposed.",
    "",
    "The same yes publishes the accepted workbook labels in",
    "Work/harmonization-prep/labels/reviewed-labels.json for harmonization,",
    "and writes the accepted variable labels into",
    "Work/harmonization-prep/labels/variable_labels.do, one label variable",
    "line per label. The do-file opens and saves no dataset.",
    "",
    "The raw .dta files are not touched by this."]


def _varprofile_import(name: str):
    """A module of Codes/varprofile, or None when it will not import."""
    varprofile = str(CODES / "varprofile")
    added = varprofile not in sys.path
    if added:
        sys.path.insert(0, varprofile)
    try:
        return __import__(name)
    except Exception:  # noqa: BLE001 - reported by the caller
        return None
    finally:
        if added and varprofile in sys.path:
            sys.path.remove(varprofile)


def _questionnaire_label_modules():
    """The optional survey-level label session and review modules."""
    return (_varprofile_import("questionnaire_label_session"),
            _varprofile_import("questionnaire_label_review"))


def _label_sources(survey: Path, book: Path, include=()):
    """The document list of the label fill: (FillSources, None), or (None,
    the reason) when the list failed.

    CHANGED (2026-10-02, label fill build): this replaces the PDF check
    _questionnaire_pdfs_available. The fill reads the files of
    Doc/Questionnaires and Doc/Technical (label_fill_sources), so a survey
    with only codebooks gets a fill. The old check turned every error into
    "no document", and the legacy proposer then sent a whole data .csv
    (spec 5.6, run broken_pdf_fallback). Now an error is a failure with its
    reason. ``include`` names the flagged files that the person included.
    """
    try:
        labels = _varprofile_import("questionnaire_labels")
        fill = _varprofile_import("label_fill_sources")
        if labels is None or fill is None:
            raise RuntimeError("the label fill modules cannot load")
        profiles, _ = labels.read_workbook_context(book)
        return fill.fill_sources(
            survey, [row["variable"] for row in profiles],
            with_readability=True, include=include), None
    except Exception as exc:  # noqa: BLE001 - prep names the reason
        return None, f"{type(exc).__name__}: {durable_text(exc)}"


# The question about the files that look like data exports (owner,
# 2026-10-02). A no, or no person at the keyboard, leaves them out.
EXPORTS_QUESTION = ("These files look like data exports with respondent "
                    "rows: {names}. Include them? (y/n)")
# What prep says about a left-out file of Doc/Questionnaires: the
# harmonization manifest lists every file there.
STILL_READABLE = ("Harmonization agents can still read it. If it holds "
                  "respondent rows, move it out of Doc.")


def _doc_ref(ref: str) -> str:
    """A survey ref from its Doc folder on, such as Doc/Technical/x.csv."""
    parts = Path(ref).parts
    for index, part in enumerate(parts):
        if part.casefold() == "doc":
            return "/".join(parts[index:])
    return ref


def label_source_lines(sources) -> list[str]:
    """The lines about the files that the reader cut and the Technical PDFs
    that do not open. Counts, names and reasons only."""
    lines = [f"The label fill reads only part of {_doc_ref(note.ref)}. "
             f"{note.detail}" for note in sources.partial]
    lines += [f"The label fill did not read {_doc_ref(note.ref)}. "
              f"{note.detail}" for note in sources.not_listed]
    return lines


def left_out_lines(notes) -> list[str]:
    """The lines about the flagged files that the person left out."""
    lines = []
    for note in notes:
        line = (f"The label fill did not read {_doc_ref(note.ref)}. "
                f"{note.detail}, so it can hold respondent rows.")
        if note.folder == "Questionnaires":
            line += " " + STILL_READABLE
        lines.append(line)
    return lines


def _ask_about_exports(survey: Path, prep_dir: Path, book: Path, sources,
                       say, view=None):
    """Ask once about the flagged files. Returns the sources to use.

    A yes lists the flagged files for the session. A no, or no person at
    the keyboard, leaves them out, and prep names them. --profile does not
    answer this question, because a yes can send respondent rows.
    """
    flagged = sources.flagged
    for note in flagged:
        say(f"   {_doc_ref(note.ref)} looks like a data export: "
            f"{note.detail}.",
            f"{_doc_ref(note.ref)} looks like a data export: {note.detail}.")
    question = EXPORTS_QUESTION.format(
        names=", ".join(Path(note.ref).name for note in flagged))
    if view is not None:
        # CHANGED (2026-10-02, screens build): the one prompt form (option
        # C2). The typed-yes rule stays: yes, y or yeah.
        view.question(question.replace(" (y/n)", ""))
        approved, how = view.typed_yes("Type yes to include them (Enter "
                                       "skips):")
    else:
        answer = read_yes_no(question)
        approved = answer is True
        how = (NO_KEYBOARD if answer is None
               else "confirmed" if answer else "not confirmed")
    _record_answer(_prep_log(prep_dir, survey), question, approved, how)
    if approved:
        included, failure = _label_sources(
            survey, book, include=[note.ref for note in flagged])
        if included is not None:
            return included
        say(f"   The included files could not be listed: {failure}",
            f"The included files could not be listed: {failure}")
    for line in left_out_lines(sources.left_out):
        say("   " + line, line)
    return sources


def _exact_label_keys(label_sources) -> tuple:
    """The (dataset, variable) pairs that an exact source labels, from the
    current completeness reports. The model does not get them (spec 5.7).
    A report that does not load gives no pair."""
    workbook_labels = _varprofile_import("workbook_labels")
    try:
        exact = workbook_labels.load_exact_proposals(
            [Path(target) / "variable_completeness.json"
             for _, target in label_sources])
    except Exception:  # noqa: BLE001 - the model then gets the variable
        return ()
    return tuple(sorted(exact["variables"]))


def _questionnaire_label_workbook(profile: dict | None, override,
                                  prep_dir: Path,
                                  output_roots: tuple[Path, Path] | None
                                  ) -> Path | None:
    """The workbook the current profile run authorizes for label review."""
    if not profile or profile.get("status") != "built":
        return None
    candidate = Path(override) if override else \
        Path(profile["workbook"]) if profile.get("workbook") else None
    if candidate is None:
        books = workbooks_in(prep_dir)
        return books[0] if len(books) == 1 else None
    candidate = Path(os.path.abspath(candidate))
    if output_roots:
        durable, short = output_roots
        durable = Path(os.path.abspath(durable))
        short = Path(os.path.abspath(short))
        if candidate.is_relative_to(durable):
            candidate = short / candidate.relative_to(durable)
    return candidate if candidate.is_file() else None


def _run_questionnaire_label_proposals(survey: Path, prep_dir: Path,
                                       book: Path, *, runner_factory=None,
                                       sources=None, exact_variables=(),
                                       progress=None) -> dict:
    """Run the shared proposal session and normalize its result for prep.

    ``sources`` is the document list of _label_sources, and
    ``exact_variables`` the pairs that an exact source labels.
    CHANGED (2026-10-09, labels progress): ``progress`` is the live line of
    the fill (prep_screen.LabelFillProgress), or None."""
    session, _ = _questionnaire_label_modules()
    if session is None:
        return {"status": "unavailable"}
    result = session.run_questionnaire_label_proposals(
        survey, book, Path(prep_dir) / LABELS_FOLDER,
        runner_factory=runner_factory, sources=sources,
        exact_variables=exact_variables, progress=progress)
    return {
        "status": "proposals_written",
        "artifact": result.artifact,
        "path": result.artifact_path,
        "candidate_count": result.candidate_count,
        "batch_count": result.batch_count,
        "planned_batches": getattr(result, "planned_batches", 0),
        "failed_batches": getattr(result, "failed_batches", ()),
        "usage": result.usage,
    }


def _review_questionnaire_label_proposals(
        survey: Path, prep_dir: Path, book: Path, artifact: dict, *,
        apply_all: bool = False, include=(), view=None) -> dict:
    """Run the shared review queue; accepted text alone reaches cells.

    ``include`` names the flagged files that the person included, so the
    freshness check rebuilds the same document list. ``view`` is the
    vertical screen: one line for each item (option A5), the prompts of
    the block, and back between the questions of the queue."""
    session, review = _questionnaire_label_modules()
    if session is None or review is None:
        raise RuntimeError("the questionnaire-label review modules cannot load")

    def validate_current() -> None:
        session.validate_current_questionnaire_label_artifact(
            survey, book, Path(prep_dir) / LABELS_FOLDER, artifact,
            include=tuple(include))

    screen: dict[str, Any] = {}
    if view is not None:
        # CHANGED (2026-10-09, approve all): the line after the write is
        # a done mark.
        screen = {"ask": view.review_ask,
                  "say": lambda line: view.dim(" ".join(str(line).split())),
                  "show_items": view.review_items,
                  "back_errors": (prep_screen._blocks().Back,),
                  "done": lambda line: view.done(" ".join(str(line).split()))}
    else:
        screen = {"ask": ui.ask, "say": lambda line: print("   " + line)}
    result = review.review_and_apply(
        book, artifact=artifact, is_yes=ui.is_yes, apply_all=apply_all,
        validate_current=validate_current,
        receipt_dir=Path(prep_dir) / LABELS_FOLDER, **screen)
    if result.get("confirmed"):
        receipt_path = result.get("review_receipt_path")
        if not receipt_path or not Path(receipt_path).is_file():
            raise RuntimeError(
                "the questionnaire-label decisions were written without their "
                "audit receipt"
            )
    return result


def failed_batches_text(outcome: dict) -> str:
    """"; 1 of 4 batches failed (GatewayError). Its 20 variables stay
    open", or "" when no batch failed. Counts and error types only."""
    failed = [item for item in outcome.get("failed_batches") or ()
              if isinstance(item, dict)]
    if not failed:
        return ""
    planned = outcome.get("planned_batches") or len(failed)
    stopped = [item for item in failed if item.get("error") != "not run"]
    not_run = len(failed) - len(stopped)
    types = ", ".join(sorted({str(item.get("error")) for item in stopped}))
    text = f"; {len(stopped)} of {planned} batches failed"
    if types:
        text += f" ({types})"
    if not_run:
        text += f", and {not_run} did not run"
    stay = sum(int(item.get("variables") or 0) for item in failed)
    owner = "Its" if len(failed) == 1 else "Their"
    return text + f". {owner} {stay} variables stay open"


def _questionnaire_unresolved_text(item: dict) -> str:
    """A concise, human-readable identity and reason for an unresolved source."""
    dataset = durable_text(item.get("source_dataset") or "(dataset unknown)")
    variable = durable_text(item.get("source_variable") or "(variable unknown)")
    reason = durable_text(item.get("reason") or "reason not recorded").replace("_", " ")
    needed = durable_text(item.get("needed_evidence") or "").strip()
    suffix = f"; needs: {needed}" if needed else ""
    return f"{dataset} / {variable}: {reason}{suffix}"


def _file_sha256(path: Path) -> str:
    """Hash one stable file revision or fail if it changes while read."""
    before = path.stat()
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise OSError("file changed while it was read")
    return digest


def workbooks_in(prep_dir: Path) -> list[Path]:
    """The harmonizer workbooks in the prep folder.

    The profile step writes one, in varprofile/output. A workbook in any
    other folder, the readiness folder of an earlier layout included, is
    not a target: this run built its own.
    """
    workbook_labels = _varprofile_import("workbook_labels")
    folder = Path(prep_dir)
    if workbook_labels is None or not folder.is_dir():
        return []
    return sorted(path for path in folder.rglob(workbook_labels.WORKBOOK_GLOB)
                  if path.is_file() and not path.name.startswith("~$"))


def write_label_dofile(book: Path, reports: list[Path],
                       exact_reports: list[Path], prep_dir: Path) -> dict | None:
    """Write every label the workbook accepted into variable_labels.do.

    The do-file holds each label the workbook carries as reviewed, recovered
    (exact), proposed (sure) or proposed (unsure): the labels written now and
    the ones an earlier run wrote, so the do-file and the workbook agree.
    Returns label_dofile.write's answer, or None when there is no label. In
    that case any older do-file is removed so an obsolete script cannot look
    current beside an empty reviewed-label artifact.
    """
    label_dofile = _varprofile_import("label_dofile")
    workbook_labels = _varprofile_import("workbook_labels")
    accepted = workbook_labels.accepted_labels(book)
    target = Path(prep_dir) / LABELS_FOLDER / label_dofile.DOFILE_NAME
    if not accepted:
        target.unlink(missing_ok=True)
        return None
    known = label_dofile.load_proposals(reports,
                                        exact_paths=exact_reports)["datasets"]
    items = [{"key": (dataset, variable), "label": label, "mark": mark,
              "dataset_path": known.get(dataset, dataset)}
             for dataset, variable, label, mark in accepted]
    return label_dofile.write(target, items)


def write_labels_to_workbook(survey: Path, label_gaps: list, override,
                             prep_dir: Path, *,
                             write_variables: bool = True,
                             output_roots: tuple[Path, Path] | None = None,
                             apply_proposals: bool = False,
                             view=None) -> None:
    """Offer each proposed VARIABLE label for acceptance, grouped per dataset.

    The raw datasets are never touched. The workbook is the profiler's
    review artifact, and only a BLANK label cell in it is ever filled. A
    variable label that only repeats the variable name counts as blank
    (workbook_labels). The same typed yes writes the accepted labels into
    the reviewed-label artifact and the do-file in ``prep_dir``/labels.

    ``prep_dir`` is the prep folder, as Python reads and writes it. The
    target workbook is ``override`` when given, or else the one workbook
    in the prep folder. The prep log there records every decision.

    Variable labels and evidence-bound category labels can be written.  A
    category label reaches this function only when the completeness checker
    recovered it from an exact source. Questionnaire proposals use the
    separate accept/edit/reject/defer review queue before this function runs;
    the older broad-document proposer has no category-label output.

    One batch yes used to cover every proposal, which does not scale to
    hundreds of labels. So the offer is grouped: the proposals are shown
    numbered, per dataset, and per group a person writes all of them,
    chooses numbers, or presses Enter to skip. The choice is a selection,
    not a consent. The one typed yes at the end is the consent, and it
    covers exactly the chosen set.

    Every decision lands in the PREP log: one consent entry for the
    confirmed write, and one decline per group for the labels a person
    skipped, with the count.

    Without explicit --apply-proposed-labels consent, a run with no
    keyboard writes nothing and logs nothing. With that consent, all
    eligible sure and unsure proposals are applied with their original
    proposed markers; this does not mark them as reviewed.

    ``view`` is the short form of the pilot (prep_screen.PilotView): the
    same choice and the same typed yes, in the words of the mock.
    """
    def error_text(error):
        text = (display_path_text(error, output_roots[1], output_roots[0])
                if output_roots else str(error))
        return durable_text(text)

    step = "labels into the variable profile"
    if not write_variables:
        if apply_proposals:
            board_row("ok", step, "0 labels written; no eligible label proposals")
        return
    workbook_labels = _varprofile_import("workbook_labels")
    label_dofile = _varprofile_import("label_dofile")

    def say(text: str) -> None:
        """One line of the step: the old words by hand, a flag line in
        the pilot."""
        if view is not None:
            view.flag(text)
        else:
            print("   " + text)

    if workbook_labels is None or label_dofile is None:
        if view is not None:
            view.flag("The labels were not written. The label module "
                      "cannot load.")
        else:
            print("   labels not written: the module would not load")
        board_row("FAIL", step, "module could not be imported")
        return

    reports = [Path(target) / "document_label_proposals.json"
               for _, target in label_gaps]
    exact_reports = [Path(target) / "variable_completeness.json"
                     for _, target in label_gaps]
    try:
        if apply_proposals:
            # The interactive reader can omit damaged reports while offering
            # others. An unattended write must make that omission explicit.
            for document_report, exact_report in zip(reports, exact_reports):
                available = [p for p in (document_report, exact_report)
                             if p.is_file()]
                if not available:
                    raise ValueError(f"no label reports in {exact_report.parent}")
                for report in available:
                    content = json.loads(report.read_text(encoding="utf-8"))
                    if not isinstance(content, dict):
                        raise ValueError(f"{report.name} is not a label report")
                    if not isinstance(content.get("dataset"), str) or not content["dataset"].strip():
                        raise ValueError(f"{report.name} has no dataset identity")
                    fields = (("variables",) if report == exact_report
                              else ("proposals_sure", "proposals_unsure"))
                    if any(not isinstance(content.get(field), list) for field in fields):
                        raise ValueError(f"{report.name} has malformed label entries")
                    if content.get("status") in {
                            "model_call_failed", "model_output_invalid"}:
                        raise ValueError(f"{report.name}: {content['status']}")
        # Exact recoveries are current-run evidence and belong in the same
        # review plan by hand as under --apply-proposed-labels.  The legacy
        # model report contributes variable labels only.
        current_exact_reports = [path for path in exact_reports if path.is_file()]
        proposals = (
            workbook_labels.load_proposals(
                reports, exact_paths=current_exact_reports)
            if current_exact_reports
            else workbook_labels.load_proposals(reports)
        )
    except Exception as exc:  # noqa: BLE001
        if view is not None:
            view.flag("The labels were not written. The label proposals "
                      f"cannot be read: {error_text(exc)}")
        else:
            print(f"   labels not written: proposals could not be read ({error_text(exc)})")
        board_row("FAIL", step, "0 labels written; proposal reports could not be read")
        return
    # Keep exact category recoveries.  The older broad-document report format
    # has no value-label field, while questionnaire-derived values are
    # validated and reviewed through questionnaire_label_review before this
    # point.  Thus no unvalidated model category can enter this plan.
    for name in proposals.get("collided_datasets") or []:
        if view is not None:
            view.flag(f"{name}: two datasets in different folders have this "
                      "file name. The run holds back the labels of both. "
                      "Rename one file")
            continue
        print(f"   {name}: two datasets in different folders share this "
              "file name, and the workbook keys rows by the bare name. "
              "Writing either one's labels could land them in the other's "
              "cells, so BOTH are held back. Rename one file, or run with "
              "one dataset's report at a time.")
    if apply_proposals and proposals.get("collided_datasets"):
        board_row("FAIL", step, "0 labels written; ambiguous dataset names in proposals")
        return
    if override:
        books = [Path(override)]
        if output_roots:
            # A workbook named in its durable spelling is read and written
            # through the alias of the run, which keeps a long Windows path
            # short. The parent segments go first, so ".." cannot carry the
            # name outside the folder it seems to be in.
            durable, short = output_roots
            books = [Path(os.path.abspath(book)) for book in books]
            books = [short / book.relative_to(durable)
                     if book.is_relative_to(durable) else book
                     for book in books]
    else:
        books = workbooks_in(prep_dir)
    if view is None:
        ui.step(step)
    if not books:
        if view is not None:
            view.flag("The labels were not written. The prep folder holds "
                      "no profile workbook")
        else:
            print("   no harmonizer workbook in the prep folder.")
            print("   Run the variable and categories profile first, or pass "
                  "--workbook <path>.")
        if apply_proposals:
            board_row("FAIL", step, "0 labels written; no harmonizer workbook found")
        return
    if len(books) > 1:
        if view is not None:
            view.flag(f"The labels were not written. The prep folder holds "
                      f"{len(books)} profile workbooks. Name one with "
                      "--workbook")
            for book in books:
                view.dim(view.path_text(error_text(book)), 4)
        else:
            print(f"   {len(books)} harmonizer workbooks found, so none was "
                  "chosen. Name the one you mean with --workbook:")
            for book in books:
                print(f"     {error_text(book)}")
        if apply_proposals:
            board_row("FAIL", step, "0 labels written; multiple harmonizer workbooks found")
        return

    book = books[0]
    try:
        outcome = workbook_labels.plan(book, proposals)
    except Exception as exc:  # noqa: BLE001 - a bad workbook is not a crash
        say(f"{book.name} cannot be read: {type(exc).__name__}: "
            f"{error_text(exc)}")
        board_row("FAIL", step, f"could not read {book.name}")
        return
    for sheet in outcome["missing"]:
        if view is not None:
            view.flag(f"{book.name} has no {sheet} sheet. The run leaves "
                      "it as it is")
        else:
            print(f"   {book.name} has no {sheet} sheet, so it was left alone.")
    if apply_proposals:
        if workbook_labels.PROFILE_SHEET in outcome["missing"]:
            board_row("FAIL", step, "0 labels written; required workbook sheets are missing")
            return
    reviewed_labels = _varprofile_import("reviewed_labels")
    reviewed_name = (reviewed_labels.ARTIFACT_NAME if reviewed_labels
                     else "reviewed-labels.json")

    def publish_reviewed_labels():
        """Publish the current workbook revision, including on a retry."""
        if reviewed_labels is None:
            raise RuntimeError("the reviewed-label module cannot load")
        return reviewed_labels.write_artifact(
            survey, workbook_path=book,
            output_roots=output_roots or (),
        )

    if not outcome["filled"]:
        pending_markers = int(outcome.get("marked_raw") or 0) \
            + int(outcome.get("marked_reviewed") or 0) \
            + int(outcome.get("marked_unknown") or 0)
        if pending_markers:
            # An old/unmarked workbook cannot prove whether a populated cell
            # came from the source or a person. Preserve the historical
            # no-write behavior and do not publish guessed provenance.
            if view is not None:
                view.dim(f"{book.name}: no blank label cell matches a "
                         "proposed label. The run writes nothing; "
                         f"{pending_markers} label source marker(s) remain "
                         "unresolved.")
            else:
                print(f"   {book.name}: no eligible blank label cells match "
                      "the proposals. Nothing to write.")
                print(f"   {pending_markers} label source marker(s) remain "
                      f"unresolved, so {reviewed_name} was not published.")
            board_row("ok", step, "0 labels written; no eligible blank cells "
                      f"matched; {pending_markers} source markers unresolved")
            return
        try:
            reviewed_path = publish_reviewed_labels()
        except Exception as exc:  # noqa: BLE001 - the workbook stays intact
            say(f"The run cannot write {reviewed_name}: "
                f"{type(exc).__name__}: {error_text(exc)}")
            board_row("FAIL", step, "0 labels written; "
                      f"{reviewed_name} could not be written")
            return
        if view is not None:
            view.dim(f"{book.name}: no blank label cell matches a proposed "
                     "label. The workbook stays unchanged; its reviewed "
                     "labels were republished.")
        else:
            print(f"   {book.name}: no eligible blank label cells match the "
                  "proposals. Nothing to write.")
            print(f"   {error_text(reviewed_path)}: accepted workbook "
                  "labels published for harmonization.")
        try:
            # The questionnaire review may already have written accepted
            # variable labels before this legacy/exact proposal plan. Refresh
            # the harmless do-file from the workbook even when this plan has
            # no additional blank cell to fill.
            done = write_label_dofile(book, reports, exact_reports, prep_dir)
        except Exception as exc:  # noqa: BLE001 - artifact publication stands
            say(f"The run cannot write {label_dofile.DOFILE_NAME}: "
                f"{type(exc).__name__}: {error_text(exc)}")
            board_row("FAIL", step, "0 labels written; "
                      f"{reviewed_name} published; "
                      f"{label_dofile.DOFILE_NAME} could not be written")
            return
        if done is not None and view is None:
            print(f"   {error_text(done['path'])}: {done['labels']} label(s) "
                  f"for {done['datasets']} dataset(s). No dataset was opened "
                  "or saved.")
        suffix = (f"; {done['labels']} in {label_dofile.DOFILE_NAME}"
                  if done is not None else "")
        board_row("ok", step, "0 labels written; no eligible blank cells "
                  f"matched; {reviewed_name} published{suffix}")
        return

    consent_log = _prep_log(prep_dir, survey)

    def record_consent(question: str, approved: bool, **details) -> None:
        # RunLog.record never raises, so a log fault cannot stop the offer.
        if consent_log is not None:
            consent_log.record("consent", actor="person",
                               outcome="done" if approved else "declined",
                               answer="yes" if approved else "no",
                               question=question, **details)

    groups = group_label_proposals(outcome)
    total = outcome["filled"]

    def apply_selected(chosen_keys: list[tuple]) -> None:
        try:
            written = workbook_labels.apply(book, proposals, keys=chosen_keys)
        except Exception as exc:  # noqa: BLE001
            if view is not None:
                view.flag(f"The run cannot write {book.name}: "
                          f"{type(exc).__name__}: {error_text(exc)}")
            else:
                print(f"   FAILED to write {book.name}: {type(exc).__name__}: {error_text(exc)}")
            board_row("FAIL", step, f"could not write {book.name}")
            return
        if view is None:
            print(f"   {book.name}: {written['filled']} label(s) written, "
                  f"{written['marked_raw']} row(s) marked as raw, "
                  f"{written.get('marked_unknown', 0)} legacy row(s) "
                  "marked as unverified.")
        sure = sum(sheet.get("sure", 0) for sheet in written["sheets"].values())
        unsure = sum(sheet.get("unsure", 0) for sheet in written["sheets"].values())
        exact = sum(change.get("label") is not None
                    and change.get("mark") == "recovered (exact)"
                    for sheet in written["sheets"].values()
                    for change in sheet.get("changes", []))
        finding = (f"{written['filled']} labels written ({sure} sure, "
                   f"{unsure} unsure, {exact} exact); source markers retained")
        reviewed_path = None
        reviewed_error = None
        try:
            # The workbook is the review surface. Publish its accepted
            # labels immediately after the workbook write so downstream
            # harmonization reads the same revision the person just
            # approved, without opening or changing a raw dataset.
            reviewed_path = publish_reviewed_labels()
        except Exception as exc:  # noqa: BLE001 - the workbook write stands
            reviewed_error = exc
            if view is not None:
                view.flag(f"The run cannot write {reviewed_name}: "
                          f"{type(exc).__name__}: {error_text(exc)}")
            else:
                print(f"   FAILED to write {reviewed_name}: "
                      f"{type(exc).__name__}: {error_text(exc)}")
        try:
            done = write_label_dofile(book, reports, exact_reports, prep_dir)
        except Exception as exc:  # noqa: BLE001 - the workbook write stands
            if view is not None:
                view.labels_written(written["filled"], [])
                view.flag(f"The run cannot write {label_dofile.DOFILE_NAME}: "
                          f"{type(exc).__name__}: {error_text(exc)}")
            else:
                print(f"   FAILED to write {label_dofile.DOFILE_NAME}: "
                      f"{type(exc).__name__}: {error_text(exc)}")
            board_row("FAIL", step, finding + f"; {label_dofile.DOFILE_NAME} "
                      "could not be written")
            return
        if reviewed_path is not None:
            if view is None:
                print(f"   {error_text(reviewed_path)}: accepted workbook "
                      "labels published for harmonization.")
            finding += f"; {reviewed_name} published"
        if view is not None:
            view.labels_written(written["filled"],
                                list(done["held_back"]) if done else [])
        if done is not None:
            if view is None:
                print(f"   {error_text(done['path'])}: {done['labels']} label(s) "
                      f"for {done['datasets']} dataset(s). No dataset was opened "
                      "or saved.")
                for held in done["held_back"]:
                    print(f"   held back from the do-file: {held}")
            finding += f"; {done['labels']} in {label_dofile.DOFILE_NAME}"
        if reviewed_error is not None:
            board_row("FAIL", step, finding + f"; "
                      f"{reviewed_name} could not be written")
            return
        board_row("ok", step, finding)
        skipped = total - len(chosen_keys)
        if skipped and view is not None:
            view.dim(f"You skipped {view.count(skipped, 'proposed label')}. "
                     "A later run offers them again.", 4)
        elif skipped:
            print(f"   {skipped} proposed label(s) skipped. They stay in the "
                  "reports, and a later run offers them again.")

    if apply_proposals:
        chosen_keys = [item["key"] for group in groups for item in group["items"]]
        print(f"   --apply-proposed-labels explicitly authorizes writing "
              f"all {len(chosen_keys)} eligible label(s); "
              "proposed confidence and exact-source markers are retained.")
        record_consent(f"write {len(chosen_keys)} of {total} proposed "
                       f"label(s) into {book.name}", True,
                       labels=len(chosen_keys),
                       consent_source="--apply-proposed-labels")
        apply_selected(chosen_keys)
        return

    if view is not None:
        _pilot_label_choice(view, groups, total, book, apply_selected,
                            record_consent)
        return
    print(f"   {total} proposed label(s) for {book.name}, in {len(groups)} "
          "dataset group(s). Choose per group; one typed yes at the end "
          "covers the chosen set.")
    picked: list[tuple[dict, set[int]]] = []
    try:
        for group in groups:
            print(f"\n   {group['dataset']}: "
                  f"{len(group['items'])} proposed label(s)")
            for item in group["items"]:
                print(f"     {item['n']}. {item['text']}")
            valid = {item["n"] for item in group["items"]}
            while True:
                answer = ui.ask(
                    f"  {group['dataset']}: type all to write all "
                    f"{len(valid)}, numbers (like 1-3,7) for some, "
                    "or Enter to skip: ")
                meaning, numbers = read_group_choice(answer, valid)
                if meaning != "invalid":
                    break
                print(f"   The answer is all, numbers between {min(valid)} "
                      f"and {max(valid)} (like 1-3,7), or Enter to skip.")
            picked.append((group, numbers))
    except (EOFError, OSError):
        # A run with no keyboard reaches EOF on the first question.
        print("   nothing written: no keyboard. The proposals wait for a "
              "person at the laptop or in the chat.")
        return

    chosen_keys = [item["key"] for group, numbers in picked
                   for item in group["items"] if item["n"] in numbers]

    def record_group_declines(count_chosen: bool) -> None:
        """One decline per group for the labels not written, with the count.

        count_chosen False treats every label in every group as declined.
        That is the final no: one answer covering the whole write.
        """
        for group, numbers in picked:
            declined = len(group["items"]) - (len(numbers) if count_chosen
                                              else 0)
            if declined:
                record_consent(
                    label_group_question(group["dataset"], declined,
                                         book.name),
                    False, dataset=group["dataset"], labels=declined)

    if not chosen_keys:
        print("   nothing written: every group was skipped.")
        record_group_declines(True)
        return

    lines = [f"WRITE {len(chosen_keys)} of {total} proposed label(s) "
             f"into {book.name}.", ""]
    for group, numbers in picked:
        size = len(group["items"])
        if not numbers:
            lines.append(f"  {group['dataset']}: skipped")
        elif len(numbers) == size:
            lines.append(f"  {group['dataset']}: all {size}")
        else:
            lines.append(f"  {group['dataset']}: {len(numbers)} of {size}")
    lines += ["", *LABEL_WRITE_EXPLAINER]

    # The same shape as ask_to, drawn by hand for one reason: ask_to reads
    # EOF as a no, and a no here is logged as a person's decline. EOF must
    # stay unlogged, so the two are told apart.
    ui.confirm_panel("write labels into the workbook",
                     [*lines, "", CONSENT_CONTRACT])
    try:
        answer = ui.ask("  Type yes to write the chosen labels: ")
    except (EOFError, OSError):
        print("   nothing written: no keyboard. The proposals wait for a "
              "person at the laptop or in the chat.")
        return
    if not ui.is_yes(answer):
        print("   nothing written.")
        record_group_declines(False)
        return

    record_consent(f"write {len(chosen_keys)} of {total} proposed "
                   f"label(s) into {book.name}", True,
                   labels=len(chosen_keys))
    record_group_declines(True)
    apply_selected(chosen_keys)


def _pilot_label_choice(view, groups: list[dict], total: int, book: Path,
                        apply_selected, record_consent) -> None:
    """The choice of the proposed labels in the short form of the pilot
    (the mock, 4.1): the numbered labels of each dataset, the numbers
    the person types, and one typed yes for the chosen set. The prep log
    gets the same entries as by hand: one consent for the write, and one
    decline per dataset for the labels not written. The end of input
    writes nothing and logs nothing."""
    picked = view.label_groups(groups, read_group_choice)
    if picked is None:
        view.dim("The run got no answer. The workbook stays as it is.")
        return
    chosen_keys = [item["key"] for group, numbers in picked
                   for item in group["items"] if item["n"] in numbers]

    def record_group_declines(count_chosen: bool) -> None:
        for group, numbers in picked:
            declined = len(group["items"]) - (len(numbers) if count_chosen
                                              else 0)
            if declined:
                record_consent(
                    label_group_question(group["dataset"], declined,
                                         book.name),
                    False, dataset=group["dataset"], labels=declined)

    if not chosen_keys:
        view.dim("You skipped every label. The workbook stays as it is.")
        record_group_declines(True)
        return
    approved, how = view.write_question(len(chosen_keys))
    if how == prep_screen.NO_KEYBOARD:
        view.dim("The run got no answer. The workbook stays as it is.")
        return
    if not approved:
        view.declined(how, "The workbook stays as it is.")
        record_group_declines(False)
        return
    record_consent(f"write {len(chosen_keys)} of {total} proposed "
                   f"label(s) into {book.name}", True,
                   labels=len(chosen_keys))
    record_group_declines(True)
    apply_selected(chosen_keys)


GAP_NAME_CAP = 8


def simple_gap_blocks(summary: dict) -> tuple[list[str], list[str], list[str]]:
    """The two basic questions, answered with names.

    Returns (variables with no label, categorical variables with codes
    that have no labels, text-coded variables whose storage needs review).
    The two gaps are independent flags on each record, so one variable
    can appear in both lists, and each list feeds its own question.
    """
    no_label: list[str] = []
    no_categories: list[str] = []
    to_encode: list[str] = []
    for record in summary.get("variables", []):
        name = str(record.get("variable"))
        if record.get("needs_variable_label"):
            no_label.append(name)
        if record.get("needs_encoding") or record.get("status") == "string_coded":
            to_encode.append(name)
        elif record.get("needs_value_labels"):
            unlabelled = record.get("unlabelled_count", 0)
            observed = record.get("observed_count", 0)
            no_categories.append(
                f"{name} ({unlabelled} of {observed} codes)")
    return no_label, no_categories, to_encode


def _named_line(dataset: str, count_phrase: str, names: list[str]) -> str:
    shown = ", ".join(names[:GAP_NAME_CAP])
    more = len(names) - GAP_NAME_CAP
    tail = f", and {more} more in the report" if more > 0 else ""
    return f"{dataset}: {len(names)} {count_phrase}: {shown}{tail}"


def completeness_row(totals: dict, datasets: int) -> tuple[str, str]:
    if not datasets:
        return "skip", "no .dta to check"
    finding = (f"{datasets} dataset(s), {totals['unresolved']} unresolved")
    if totals["failed"]:
        return "FAIL", finding + f", {totals['failed']} failed"
    return ("review" if totals["unresolved"] else "ok"), finding


def proposals_row(sure: int, unsure: int, failed: int, datasets: int,
                  unreadable: int, empty: int) -> tuple[str, str]:
    if failed >= datasets and datasets:
        return "FAIL", f"failed on all {datasets} dataset(s)"
    finding = f"{sure} sure, {unsure} unsure"
    if failed:
        finding += f", {failed} FAILED"
    if unreadable:
        finding += f", {unreadable} no readable documents"
    if empty:
        finding += f", {empty} nothing found"
    return ("FAIL" if failed else "ok"), finding


def classification_plan(*, enabled: bool, explicit: bool,
                        backend: str | None, datasets: int
                        ) -> tuple[str, list[str], str]:
    """What the classification step should do, and what to say first.

    Classification is required for assembly and runs without a launch
    question. An explicit opt-out or missing input returns "skip".
    ``explicit`` stays compatible with older callers. ``lines`` is said once, and
    ``short`` is the same reason in a few words, for the board row.
    """
    if not enabled:
        return "skip", ["--no-classify was given: no model call was made."], \
            "--no-classify was given"
    if backend is None:
        return "skip", ["no model backend, so this step is skipped."], \
            "no model backend"
    if not datasets:
        return "skip", ["there is no .dta to classify."], "no .dta to classify"
    lines = [
        f"This step sends data to {backend} and the call is BILLABLE.", "",
        f"  1. Say what each of the {datasets} dataset(s) is, in at most 20 "
        "characters, what it holds, and whether it is relevant to GLD. "
        "ONE call for the whole survey.",
        "",
        "The metadata only: file names, row counts, variable names and "
        "labels, and how many categories each categorical variable has. "
        "When the profile and the labels ran, also the proposed labels, "
        "marked as proposed, and the texts of the value labels. No data "
        "value is sent.",
        "",
        "The answer is kept. The same survey, unchanged, costs nothing "
        "on the next run.",
        "",
        "One call is the question. A reply the schema refuses costs a "
        "repair call, and a call that fails on the way is sent again. "
        "The worst case is six sends for this one question.",
    ]
    return "run", lines, ""


def classification_row(result: dict) -> tuple[str, str]:
    """The board row for the classification step."""
    status = result.get("status")
    if status == "no_datasets":
        return "skip", "no .dta to classify"
    if status == "model_call_failed":
        return "FAIL", "the model call failed"
    if status == "model_output_invalid":
        return "FAIL", "the model's answer did not fit the schema"
    if status == "answer_refused":
        errors = result.get("errors") or [""]
        return "FAIL", f"answer refused: {errors[0]}"
    if status != "classified":
        return "FAIL", f"unexpected status {status}"
    free = " (from the cache, no call)" if result.get("cache_hits") else ""
    outside = len(result.get("not_relevant") or [])
    if result.get("master"):
        finding = (f"{len(result.get('rows', []))} dataset(s), master "
                   f"{result.get('master')}{free}")
    else:
        finding = (f"{len(result.get('rows', []))} dataset(s), none relevant "
                   f"to GLD, so no master{free}")
    if outside and result.get("master"):
        finding += f"; {outside} not relevant to GLD (X)"
    reason = result.get("review_reason") or ""
    if reason:
        return "review", finding + "; " + reason
    return "ok", finding


# The two files the classification step writes, named here as well as in
# the step itself. A run that skips the step still has to remove them,
# and that has to work when the step's own module will not import, so
# this list cannot come from the module. A test holds the two lists
# together.
CLASSIFICATION_OUTPUTS = ("dataset-classification.json",
                          "dataset-classification.md")

_CLASSIFICATION_MODULE = None


def classification_module():
    """The dataset classification module, imported once, or None.

    Imported through a function so the step can report a broken
    environment as one board row instead of stopping the whole run.
    """
    global _CLASSIFICATION_MODULE
    if _CLASSIFICATION_MODULE is None:
        assembly = str(CODES / "assembly")
        if assembly not in sys.path:
            sys.path.insert(0, assembly)
        try:
            import dataset_classification  # noqa: PLC0415
        except Exception:  # noqa: BLE001 - reported by the caller
            return None
        _CLASSIFICATION_MODULE = dataset_classification
    return _CLASSIFICATION_MODULE


def classify_the_datasets(survey: Path, stata_dir: Path | None,
                          prep_dir: Path, backend: str | None,
                          args: argparse.Namespace, *, blocked: str = "",
                          proposed: dict | None = None,
                          categories: bool = False,
                          view=None, notice: bool = True) -> dict | None:
    """Name every dataset, mark one master, and print the table.

    The model says what each dataset IS and whether it is relevant to
    GLD. The master is chosen by a rule in the code among the relevant
    datasets, so two runs on one survey give the same answer.

    ``blocked`` is why the step may not run. The old table still goes, and
    nothing is asked or sent. The prep run passes no reason since the label
    gate went (2026-10-02); the parameter stays for a direct caller.
    ``proposed`` and ``categories`` reach the payload when the profile
    and the labels ran.

    Returns the classification result, or None when the step did not
    produce one. The assembly step needs the master this step chose.

    ``view`` is the short form of the pilot: the required-step notice, the
    live line, the result line and the table of the mock (4.1). A cause
    of a stop that the reports do not name goes to the pilot's stop
    block (progress.record_stop). ``notice`` is False when the box of the
    billable step data prep already said what the step sends, so the
    notice of the step does not say it again.
    """
    # The table from an earlier run goes first, on every path. A report
    # left on disk reads as today's table, and it can name datasets this
    # survey no longer holds.
    try:
        _remove_current_outputs(prep_dir, CLASSIFICATION_OUTPUTS)
    except OSError as exc:
        name = Path(getattr(exc, "filename", "") or "").name
        if view is not None:
            view.flag(f"The run cannot remove the classification table of "
                      f"an earlier run: {type(exc).__name__} on "
                      f"{name or 'it'}")
        else:
            print(f"   The classification table from an earlier run could not "
                  f"be removed: {type(exc).__name__} on {name or 'it'}.")
    if blocked:
        board_row("skip", "dataset classification", f"not run: {blocked}")
        return None

    classify_live = getattr(args, "classify_live", None)
    enabled = classify_live is not False
    explicit = classify_live is True
    module = classification_module()
    datasets = sorted(stata_dir.glob("*.dta")) if stata_dir else []
    if module is None:
        if view is not None:
            view.stop(["The dataset classification cannot start: its "
                       "module cannot load.",
                       "The run made no model call."])
        else:
            ui.step("dataset classification")
            print("   skipped: the module could not be imported.")
        board_row("FAIL" if enabled else "skip", "dataset classification",
                  "module could not be imported")
        return None
    action, lines, short = classification_plan(
        enabled=enabled, explicit=explicit, backend=backend,
        datasets=len(datasets))
    if view is None:
        approved = step_consent(action, lines, "dataset classification")
    else:
        approved = action == "run"
        if approved and notice:
            view.classification_notice(len(datasets), categories)
    if not approved:
        board_row("FAIL" if enabled and backend is None else "skip",
                  "dataset classification", short or "not confirmed")
        return None

    if view is None:
        print("   Now running data classification. Required for assembly; "
              "model calls are billable.", flush=True)
    started = time.perf_counter()
    try:
        adapter = module.build_adapter(backend)
    except Exception as exc:  # noqa: BLE001 - a broken backend is one row
        if view is not None:
            view.stop([f"The dataset classification could not start: "
                       f"{type(exc).__name__}: {exc}",
                       "The run made no model call."])
        else:
            print(f"   dataset classification FAILED to start: "
                  f"{type(exc).__name__}: {exc}")
        board_row("FAIL", "dataset classification",
                  f"could not start: {type(exc).__name__}")
        return None
    if view is not None:
        view.classification_start(adapter)
    try:
        result = module.run(survey, stata_dir, prep_dir, adapter,
                            proposed=proposed, categories=categories)
    except Exception as exc:  # noqa: BLE001 - reported, never a crash
        if view is not None:
            view.stop_live()
            view.stop([f"The dataset classification stopped with an error: "
                       f"{type(exc).__name__}: {exc}"])
        else:
            print(f"   dataset classification FAILED: {type(exc).__name__}: {exc}")
        board_row("FAIL", "dataset classification",
                  f"failed: {type(exc).__name__}")
        return None
    if view is not None:
        # The status of a classification that did not finish goes to the
        # pilot's stop block, which reads it from the report.
        view.classification_end(result, time.perf_counter() - started,
                                prep_screen._calls_of(adapter))
    elif result.get("status") == "classified":
        module.render(result, ui)
        if result.get("no_relevant_dataset"):
            ui.styled("   No dataset is relevant to GLD, so there is no "
                      "master and no assembly plan.", "yellow")
        if result.get("cache_hits"):
            ui.styled("   The answer came from the cache. No model call was "
                      "made, and this step cost nothing.", "dim")
    else:
        for error in result.get("errors") or []:
            print(f"   {error}")
    mark, finding = classification_row(result)
    board_row(mark, "dataset classification", finding,
              format_elapsed(time.perf_counter() - started))
    return result


# ---------------------------------------------------------------------------
# the assembly step
# ---------------------------------------------------------------------------

# The files the assembly step leaves in the prep folder, named here as
# well as in the step itself, for the same reason the classification
# outputs are: a run that skips the step still has to remove them, and
# that has to work when the step's own module will not import. A test
# holds the two lists together. assembled.dta is in the list because an
# older version saved it beside the reports from Python; nothing writes it
# there now.
ASSEMBLY_OUTPUTS = ("assembly-plan.json", "assembly-plan.md",
                    "unique-id-findings.json", "unique-id-findings.md",
                    "duplicate-resolution.json", "duplicate-resolution.md",
                    "assembly.do", "assembled.dta")
# The folder, under the durable prep folder, where Stata saves the
# assembled dataset (stata_run.SAVE_FOLDERS). A test holds the two
# together.
ASSEMBLY_SAVE_FOLDER = "assembly"

_ASSEMBLY_MODULE = None


def assembly_module():
    """The assembly module, imported once, or None."""
    global _ASSEMBLY_MODULE
    if _ASSEMBLY_MODULE is None:
        assembly = str(CODES / "assembly")
        if assembly not in sys.path:
            sys.path.insert(0, assembly)
        try:
            import assembly as assembly_step  # noqa: PLC0415
        except Exception:  # noqa: BLE001 - reported by the caller
            return None
        _ASSEMBLY_MODULE = assembly_step
    return _ASSEMBLY_MODULE


def assembly_plan(*, enabled: bool, explicit: bool, backend: str | None,
                  datasets: int, classified: bool,
                  requests_per_dataset: int = 10,
                  measurements_per_dataset: int = 24,
                  seconds_per_dataset: int = 120,
                  rounds_per_turn: int = 24,
                  joins: int | None = None,
                  not_relevant: int = 0) -> tuple[str, list[str], str]:
    """What the assembly step should do, and what to say first.

    Like classification_plan, the required step runs without a launch
    question. Explicit opt-outs and missing inputs still return "skip".

    The caps are the shares of each dataset times the number of datasets
    the key agent works on. ``joins`` is how many of them are U and need
    a join to the master; None counts every one but the master. The worst
    case adds, for each dataset, one turn of tool rounds, because a share
    is read before a turn, and, for each U dataset, its one extra turn.
    """
    if not enabled:
        return "skip", ["--no-assemble was given: no model call was made."], \
            "--no-assemble was given"
    if backend is None:
        return "skip", ["no model backend, so this step is skipped."], \
            "no model backend"
    if not datasets:
        return "skip", ["there is no .dta to assemble."], "no .dta to assemble"
    if not classified:
        return "skip", ["the dataset classification did not run, so there "
                        "is no master to assemble onto."], \
            "no classification, so no master"
    joins = max(0, datasets - 1) if joins is None else max(0, int(joins))
    worst = ((requests_per_dataset + rounds_per_turn) * datasets
             + rounds_per_turn * joins)
    lines = [
        f"This step sends data to {backend} and the calls are BILLABLE.", "",
        f"  1. One bounded agent session finds the unique ID key of each of "
        f"the {datasets} dataset(s). It proposes a key, the code measures "
        "it, and it reads back counts.",
        f"  2. For each dataset marked U, at most {joins}, the same session "
        "decides the join to the master: which master columns meet which "
        "columns of the dataset. The code measures each join with counts "
        "before it accepts it. A period slice the plan appends to the "
        "master needs no join.",
        "  The joins come after the uniqueness table and the duplicate "
        "step. When a best key leaves duplicates, the duplicate step asks "
        "its own question before it spends anything.",
        "",
        *([f"The {not_relevant} dataset(s) the classification marked not "
           "relevant to GLD (X) get no key search and are not merged.", ""]
          if not_relevant else []),
        "Column names, column labels and counts only. No data value is "
        "sent, and the agent has no tool that returns one.",
        "",
        f"The caps: each dataset gets its own share of at most "
        f"{requests_per_dataset} model requests, at most "
        f"{measurements_per_dataset} key measurements and "
        f"{seconds_per_dataset} seconds, so one hard dataset cannot use up "
        f"the others' share. For these {datasets} dataset(s) that is at most "
        f"{requests_per_dataset * datasets} model requests, at most "
        f"{measurements_per_dataset * datasets} key measurements and "
        f"{seconds_per_dataset * datasets} seconds. The session stops as "
        "soon as every dataset has a key and every U dataset a join.",
        "",
        f"The worst case is {worst} sends. A share is read before each turn, "
        f"and the turn that crosses it can still run up to {rounds_per_turn} "
        "tool rounds before it ends. A U dataset that has no join when its "
        f"share is spent gets one more turn, of up to {rounds_per_turn} tool "
        "rounds. This loop sends every request once: it makes no repair "
        "call and no transport retry, so nothing multiplies that number.",
        "",
        "The plan itself is built in code from the classification and the "
        "joins. A U dataset with no join is left out, and Stata assembles "
        "the others. Then Stata runs assembly.do automatically. "
        "You choose which merge records to keep before the final save. "
        "The Stata runs spend nothing.",
    ]
    return "run", lines, ""


def duplicate_plan(*, enabled: bool, explicit: bool, backend: str | None,
                   lines: list[str]) -> tuple[str, list[str], str]:
    """What the duplicate step should do, and what to say first.

    The contract of the other model steps: "skip", "ask" or "run", where
    "run" means --duplicates-live was given by hand and that is already
    the consent. ``lines`` are the step's own consent lines
    (``duplicate_agent.consent_lines``).
    """
    if not enabled:
        return "skip", ["--no-duplicates was given: no model call was made. "
                        "Each best key keeps its duplicates, FLAGGED."], \
            "--no-duplicates was given"
    if backend is None:
        return "skip", ["no model backend, so this step is skipped."], \
            "no model backend"
    return ("run" if explicit else "ask"), lines, ""


def _left_out_of_merge(result: dict) -> list[tuple[str, int, int]]:
    """(dataset, keys, rows) of each dataset whose repeated keys stay out
    of its merge.

    The plan's duplicate rules (``duplicate_rules``) come first. They hold
    the rules of the duplicate step and the rule the plan adds on the join
    columns of a join measured 1:m, for example after add_sequence. A
    dataset with no rules in the plan is read from the record of the
    duplicate step, when the step resolved it. The keys and the rows are
    the sums over each leave_out_repeated rule that leaves rows out, as
    duplicate_agent.left_out_of counts them.
    """
    def counted(entry: dict) -> tuple[int, int]:
        keys = rows = 0
        for step, rule in zip(entry.get("steps") or [],
                              entry.get("rules") or []):
            if rule.get("rule") == "leave_out_repeated" \
                    and step.get("rows_dropped"):
                keys += int(step.get("keys_dropped") or 0)
                rows += int(step.get("rows_dropped") or 0)
        return keys, rows

    planned = [entry for entry in result.get("duplicate_rules") or []
               if isinstance(entry, dict)]
    names = {str(entry.get("dataset")) for entry in planned}
    records = [record for record in
               (result.get("duplicates") or {}).get("datasets") or []
               if record.get("status") == "resolved"
               and str(record.get("dataset")) not in names]
    out = []
    for entry in planned + records:
        keys, rows = counted(entry)
        if rows:
            out.append((str(entry.get("dataset")), keys, rows))
    return out


def duplicates_row(result: dict) -> tuple[str, str] | None:
    """The board row for the duplicate step, or None when no dataset kept
    duplicates and the plan leaves no key out.

    It names the datasets the agent's rules resolved, the exact copies the
    code dropped with no model call, the keys the code left out of the
    merge, and the datasets that keep duplicates. Rows left out of the
    merge, and duplicates kept, ask for a review. The keys left out come
    from the plan (``_left_out_of_merge``), so a key that the plan leaves
    out after the agent's rules, for example after add_sequence, is named
    too.
    """
    found = result.get("duplicates") or {}
    records = found.get("datasets") or []
    out = _left_out_of_merge(result)
    if not records and not out:
        return None

    agent = [r for r in records if r.get("status") == "resolved"
             and not r.get("by_code")]
    copies = [r for r in records if r.get("by_code")
              and r.get("copies_dropped")]
    kept = [r for r in records if r.get("status") != "resolved"]
    finding = (f"{len(records)} dataset(s) with duplicates; "
               f"{len(agent)} resolved by rules")
    if agent:
        finding += ": " + "; ".join(
            str(r["dataset"]) + " " + "+".join(
                str(rule.get("rule")) for rule in r.get("rules") or [])
            for r in agent)
    if copies:
        dropped = sum(int(r["copies_dropped"]) for r in copies)
        finding += (f"; the code dropped {dropped} exact "
                    + ("copy" if dropped == 1 else "copies")
                    + " with no model call: "
                    + ", ".join(str(r["dataset"]) for r in copies))
    if out:
        finding += "; the code left out of the merge " + "; ".join(
            f"{keys} key(s), {rows} row(s), of {name}"
            for name, keys, rows in out)
    if kept:
        finding += "; " + str(found.get("stop_reason") or "not resolved")
    return ("review" if kept or out else "ok"), finding


def duplicate_callback(module, args: argparse.Namespace,
                       backend: str | None, view=None):
    """The duplicate step's question, as the callback assembly.run calls.

    The callback gets the step's session. It asks the step's own question
    (``duplicate_plan``), and returns the step's runner after a yes, or
    None. --duplicates-live is the yes, --no-duplicates the no, and a run
    with no person at the keyboard takes no. The reason for a None goes
    to the session, so the screen says why the step did not run.

    ``view`` is the assembly view of the pilot (prep_screen.AssemblyView):
    the yellow box of the mock (4.2), the dim line after a no, and the
    live line of the step.
    """
    duplicates_live = getattr(args, "duplicates_live", None)

    def duplicates(dsession):
        """The duplicate step's own question, then its runner, or None."""
        dup = module.duplicate_agent
        action, lines, short = duplicate_plan(
            enabled=duplicates_live is not False,
            explicit=duplicates_live is True, backend=backend,
            lines=dup.consent_lines(dsession, backend or ""))
        if action == "ask" and view is not None:
            approved, how = view.duplicates_box(list(dsession.targets), dup)
            if not approved:
                view.duplicates_declined(how)
        elif action == "ask":
            approved = ask_to("run them", lines,
                              "billable model calls: duplicates")
            if not approved:
                print("   skipped: not confirmed. No model call was made.")
        elif view is not None:
            approved = action == "run"
        else:
            for line in lines:
                print("   " + line if line else "")
            approved = action == "run"
        if not approved:
            dsession.skip_reason = (
                f"the duplicate step did not run ({short or 'not confirmed'}"
                "), so no model call was made")
            return None
        # "company" is the World Bank gateway, the only model route.
        runner = dup.build_runner("company", dup.TOOL_SCHEMAS,
                                  dsession.dispatch)
        if view is not None:
            view.duplicates_start(list(dsession.targets), runner)
        return runner

    return duplicates


def uniqueness_row(result: dict) -> tuple[str, str]:
    """The board row for the key findings shown before assembly.

    The row is ok when every key is unique, or when the duplicate rules
    resolved every duplicate it leaves: the agent's rules or the code's
    drop of the exact copies. The text keeps the raw count. Rows left out
    of the merge do not resolve a duplicate, also when the plan leaves
    them out after the agent's rules (``_left_out_of_merge``): the row
    then asks for a review, and the duplicates row names the keys.
    """
    keys = result.get("keys") or []
    confirmed = sum(bool(record.get("unique")) for record in keys)
    duplicates = sum(int(record.get("duplicates") or 0) for record in keys)
    finding = (f"{len(keys)} dataset(s); {confirmed} unique ID(s) confirmed; "
               f"{duplicates} duplicate case(s)")

    def resolved(record: dict) -> bool:
        found = record.get("duplicate_resolution") or {}
        return bool(found.get("status") == "resolved" and found.get("rules")
                    and not int(found.get("duplicates_after") or 0)
                    and not any(rule.get("rule") == "leave_out_repeated"
                                for rule in found.get("rules") or []))

    open_keys = [record for record in keys if not record.get("unique")
                 and not (int(record.get("duplicates") or 0)
                          and resolved(record))]
    left_out = _left_out_of_merge(result)
    if duplicates and not open_keys and not left_out:
        finding += ", all resolved by the duplicate rules"
    return ("ok" if keys and not open_keys and not left_out
            else "review"), finding


def assembly_row(result: dict) -> tuple[str, str]:
    """The board row for the assembly step."""
    status = result.get("status")
    if status == "no_datasets":
        return "skip", "no .dta to assemble"
    if status == "no_classification":
        return "skip", "no classification, so no master"
    reason = result.get("review_reason") or ""
    if status == "no_plan":
        # The plan is empty, so the board is the only place the
        # uniqueness work can still reach: it says which dataset keeps
        # duplicates after the best key.
        finding = result.get("reason") or "no plan was built"
        return "review", (finding + "; " + reason) if reason else finding
    steps = len(result.get("steps") or [])
    # A master and no step is a one-dataset plan: the statuses that stop
    # a plan returned above. With datasets left out, it is the master
    # alone, and the review reason names them.
    finding = (f"one dataset, nothing to merge: master {result.get('master')}"
               if not steps and result.get("master")
               and not result.get("no_join") else
               f"{steps} step(s), master {result.get('master')}")
    stata = result.get("stata") or {}
    if status == "planned":
        finding += ("; Stata was not found, so assembly.do was not run"
                    if stata.get("status") == "no_stata" else
                    "; planned, Stata did not run")
    elif status == "checked":
        finding += "; Stata ran the check run, nothing saved"
    elif status == "keep_not_chosen" and stata.get("recount_declined"):
        finding += (f"; Stata did not count step "
                    f"{stata.get('stopped_at_step', '?')} again after an "
                    "earlier keep rule, nothing saved")
    elif status == "keep_not_chosen":
        finding += (f"; no keep rule was typed for step "
                    f"{stata.get('stopped_at_step', '?')}, nothing saved")
    elif status == "keep_chosen":
        finding += "; keep rules typed, the final Stata run was not confirmed"
    elif status == "assembled":
        final = (stata.get("final_run") or {}).get("final") or {}
        finding += (f"; Stata saved {final.get('rows', 0)} rows and "
                    f"{final.get('columns', 0)} columns")
    elif status == "stata_failed":
        errors = result.get("errors") or ["Stata stopped"]
        return "FAIL", errors[-1]
    else:
        return "FAIL", f"unexpected status {status}"
    if reason:
        return "review", finding + "; " + reason
    return "ok", finding


def assemble_the_datasets(survey: Path, stata_dir: Path | None,
                          prep_dir: Path, backend: str | None,
                          args: argparse.Namespace,
                          classification: dict | None, *,
                          blocked: str = "",
                          proposed: dict | None = None,
                          view=None) -> None:
    """Find the keys, build the plan, write the do-file, and run it in Stata.

    ``prep_dir`` is the prep folder, Work/harmonization-prep, and it
    may sit on the short drive alias. Stata saves the assembled dataset in
    the durable Work/harmonization-prep/assembly, found from the survey
    folder, never on the alias.

    The key agent gets the relevant datasets only. A dataset the
    classification marked X gets no key search. When no dataset is
    relevant, nothing is asked and nothing is sent, and there is no plan.
    ``blocked`` is why the step may not run at all.

    ``view`` is the short form of the pilot (prep_screen.PilotView): the
    notices for the key search and the Stata runs, the keep
    questions and the result lines of the mock (4.1 and 4.2). assembly.run
    then prints through prep_screen.AssemblyView.
    """
    try:
        _remove_current_outputs(prep_dir, ASSEMBLY_OUTPUTS)
    except OSError as exc:
        name = Path(getattr(exc, "filename", "") or "").name
        if view is not None:
            view.flag(f"The run cannot remove the assembly plan of an "
                      f"earlier run: {type(exc).__name__} on {name or 'it'}")
        else:
            print(f"   The assembly plan from an earlier run could not be "
                  f"removed: {type(exc).__name__} on {name or 'it'}.")

    assemble_live = getattr(args, "assemble_live", None)
    enabled = assemble_live is not False
    explicit = assemble_live is True
    module = assembly_module()
    datasets = sorted(stata_dir.glob("*.dta")) if stata_dir else []
    classified = bool(classification
                      and classification.get("status") == "classified")
    if module is None:
        if view is not None:
            if classified:
                view.stop(["The search for ID keys cannot start: its module "
                           "cannot load.", "The run made no model call."])
        else:
            ui.step("uniqueness")
            print("   skipped: the module could not be imported.")
        board_row("FAIL" if enabled else "skip", "uniqueness",
                  "module could not be imported")
        return
    save_dir = module.stata_run.durable_save_dir(survey)
    try:
        # The dataset of an earlier run reads as today's, so it goes with
        # the plan it was made from.
        (save_dir / module.DATA_NAME).unlink(missing_ok=True)
    except OSError as exc:
        if view is not None:
            view.flag("The run cannot remove the assembled dataset of an "
                      f"earlier run: {type(exc).__name__}")
        else:
            print(f"   The assembled dataset of an earlier run could not be "
                  f"removed: {type(exc).__name__}.")
    if blocked:
        board_row("skip", "uniqueness", "not run: no classification")
        return
    relevant = [path.name for path in datasets]
    outside: list[dict] = []
    if classified:
        relevant = module.dc.relevant_datasets(classification, relevant)
        outside = module.dc.not_relevant(classification)
        if not relevant:
            if view is None:
                ui.step("assembly")
                print("   There is no assembly plan: "
                      f"{module.dc.NO_RELEVANT_SENTENCE}. No key was searched "
                      "and no model call was made.")
            board_row("skip", "assembly", module.dc.NO_RELEVANT_SENTENCE)
            return
    caps = module.key_agent
    action, lines, short = assembly_plan(
        enabled=enabled, explicit=explicit, backend=backend,
        datasets=len(relevant), classified=classified,
        not_relevant=len(outside),
        requests_per_dataset=caps.REQUESTS_PER_DATASET,
        measurements_per_dataset=caps.MEASUREMENTS_PER_DATASET,
        seconds_per_dataset=int(caps.SECONDS_PER_DATASET),
        rounds_per_turn=caps.MAX_TOOL_ROUNDS_PER_TURN,
        joins=max(0, len(relevant) - 1))
    if view is None:
        approved = step_consent(action, lines, "uniqueness")
    else:
        approved = action == "run"
        if approved:
            view.keys_notice(len(relevant), max(0, len(relevant) - 1),
                             len(outside), caps)
    if not approved:
        board_row("FAIL" if enabled and backend is None else "skip",
                  "uniqueness", short or "not confirmed")
        return

    if view is None:
        print("   Now finding dataset IDs and joins. Required for assembly; "
              "model calls are billable.", flush=True)
    started = time.perf_counter()
    session = None
    try:
        reader = module.key_tools.DatasetReader(stata_dir)
        names = [name for name in reader.names() if name in relevant]
        session = module.key_agent.KeySession(reader, names)
        # "company" is the chat's name for the World Bank gateway, the
        # only model route.
        runner = module.key_agent.build_runner(
            "company", module.key_agent.TOOL_SCHEMAS, session.dispatch)
    except Exception as exc:  # noqa: BLE001 - a broken backend is one row
        if view is not None:
            view.stop([f"The search for ID keys could not start: "
                       f"{type(exc).__name__}: {exc}",
                       "The run made no model call."])
        else:
            print(f"   assembly FAILED to start: {type(exc).__name__}: {exc}")
        board_row("FAIL", "assembly", f"could not start: {type(exc).__name__}")
        return

    def confirm(question_lines: list[str]) -> bool:
        # The normal prep run includes Stata. The engine still asks for
        # keep rules; this callback only starts a check or final save.
        print("   Now running data assembly in Stata.", flush=True)
        for line in question_lines:
            print("   " + line, flush=True)
        return True

    def ask(prompt: str) -> str:
        try:
            return ui.ask(prompt)
        except EOFError:
            # A scheduled run has no keyboard, and silence is no answer.
            return ""

    exe = module.stata_run.stata_exec.find_stata_exe()
    stata = (module.stata_run.GuardedStata(survey, exe, stata_dir=stata_dir)
             if exe else None)
    shown: Any = ui
    extra: dict[str, Any] = {}
    if view is not None:
        # The pilot's short form: assembly.run prints through the view.
        shown = prep_screen.AssemblyView(view, module, prep_dir,
                                         session=session, runner=runner,
                                         datasets=len(names))
        confirm, ask = shown.confirm, shown.ask
        extra["say"] = shown.say
        # Back at a keep-rule question can rerun the Stata check.
        extra["back_errors"] = (prep_screen._blocks().Back,)
        shown.start_keys()
    try:
        result = module.run(survey.name, stata_dir, prep_dir,
                            classification, runner, confirm=confirm,
                            ask=ask, stata=stata, save_dir=save_dir,
                            reader=reader, session=session,
                            survey_root=survey, ui=shown,
                            proposed_labels=proposed,
                            duplicates=duplicate_callback(
                                module, args, backend,
                                shown if view is not None else None),
                            **extra)
    except Exception as exc:  # noqa: BLE001 - reported, never a crash
        if view is not None:
            view.stop_live()
            view.stop([f"The search for ID keys and joins stopped with an "
                       f"error: {type(exc).__name__}: {exc}"])
        else:
            print(f"   assembly FAILED: {type(exc).__name__}: {exc}")
        board_row("FAIL", "assembly", f"failed: {type(exc).__name__}")
        return
    if view is not None:
        shown.finish(result)
    else:
        module.render(result, ui)
    unique_mark, unique_finding = uniqueness_row(result)
    board_row(unique_mark, "uniqueness", unique_finding)
    found = duplicates_row(result)
    if found:
        board_row(found[0], "duplicates", found[1])
    for error in ([] if view is not None else result.get("errors") or []):
        print(f"   {error}")
    if stata is None and module.saves_a_dataset(result) and view is None:
        print(f"   Stata was not found on this machine, so {module.DO_NAME} "
              "was written and not run. Set STATA_EXE with "
              "harmonization-readiness --configure.")
    mark, finding = assembly_row(result)
    board_row(mark, "assembly", finding,
              format_elapsed(time.perf_counter() - started))


def prep_agent_lines(prep_dir: Path) -> list[str]:
    """What the prep agent can do, said before it opens.

    A pure function so the words can be tested without a survey, a model
    or a terminal. It names the reports the agent reads, because an agent
    opened on a survey whose steps were skipped can only read what is
    there.
    """
    present = [name for name in ("dataset-classification.json",
                                 "assembly-plan.json")
               if (Path(prep_dir) / name).is_file()]
    lines = [
        "OPEN the harmonization-prep agent over what this command wrote.",
        "",
        "  It reads the dataset classification and the assembly plan, and",
        "  it measures a key, explains the duplicates a key leaves, or",
        "  compares a column on this laptop, for free. Those two readings",
        "  and those three measurements give counts and column types,",
        "  never a data value.",
        "",
        "  It keeps the readiness tools too. describe_dataset and",
        "  value_shapes send no data value: they show the names, types,",
        "  labels and value labels, and the shapes of the values with",
        "  counts. Other tools do send values:",
        "  - preview_rows sends the first rows of a dataset, actual values,",
        f"    at most {PREVIEW_ROWS} rows and {PREVIEW_COLS} columns: the "
        "sneak peek at real rows.",
        "  - tabulate_column sends a column's values with their counts,",
        "    and analyze_gld_classification sends the ISIC or ISCO codes",
        "    of a column that match no code list, its smallest and",
        "    largest code, and at most 20 codes whose division depends",
        "    on the pad direction.",
        "  - profile_dataset and compare_datasets send a column's",
        "    smallest, largest, mean and median.",
        "  - variable_profile sends what the profile workbook holds:",
        "    each variable's mean, smallest and largest value, and the",
        "    codes of each categorical variable with their counts.",
        "  - read_document sends a .csv, .tsv or .txt file as it is and",
        "    search_document sends the text around each match, so they",
        "    send the rows of such a dataset. read_document also sends the",
        "    rows of an .asc file. inspect_file sends the first bytes of a",
        "    text file or a document outside a Data folder.",
        "  - run_calculation sends what a short Python calculation prints:",
        "    any value or row of one dataset, at most 6,000 bytes per call.",
        "  - The tools that read the reports send what the reports hold.",
        "    dataset_profiles.json holds each column's smallest, largest,",
        "    mean and median, and the variable_completeness reports hold",
        "    the distinct values of the categorical columns.",
        "  The agent picks its tools itself. Ask a question that needs",
        "  values only when you want the values to leave this laptop.",
        "",
        "  It can act: change a key, change the order, set the join of a",
        "  relevant dataset that has none, drop a dataset from the plan,",
        "  which marks it X (not relevant to GLD), or put one back, which",
        "  makes it U, set what a merge keeps, refresh assembly.do, and run",
        "  assembly.do in Stata. A relevant dataset with no join is left",
        "  out of the assembled dataset and flagged. Stata does every merge",
        "  and saves the assembled dataset; Python saves no dataset.",
        "  read_duplicate_rules shows the rules the duplicate step set, and",
        "  set_duplicate_rules changes the rules of one dataset. Stata runs",
        "  the rules before each dataset is used.",
        "  apply_label_proposals writes the variable labels you accept into",
        "  Work/harmonization-prep/labels/variable_labels.do, a do-file that",
        "  opens and saves no dataset.",
        "  Every change prints first and waits for a typed yes of its own,",
        "  and each one is written to the run log. Nothing is deleted.",
        "",
        "  The master is chosen by a fixed rule in code. The agent cannot",
        "  change it, and neither can you from inside the agent.",
        "",
    ]
    lines.append("  Reports it can read: "
                 + (", ".join(present) if present
                    else "neither table was written by this run"))
    lines += [
        "",
        "Press Enter in the empty chat box when you are done.",
        "",
        "This step is BILLABLE.",
    ]
    return lines


def build_chat_command(metadata_dir: Path, docreview_dir: Path, survey: Path,
                       provider: str = "company", *,
                       stage: str = "prep",
                       prep_dir: Path | None = None) -> list[str]:
    """The prep agent's command line. The World Bank gateway is its only
    route, so ``provider`` can only be "company".

    ``metadata_dir`` and ``docreview_dir`` are the readiness folders, each
    passed when it exists. ``prep_dir`` is the prep folder the chat reads
    and writes through, which may be the drive alias of the run. The chat
    shows every path under it as the durable prep folder.
    """
    if provider != "company":
        raise ValueError(f"unknown provider: {provider!r}. The only model "
                         "route is the World Bank gateway (company).")
    command = [sys.executable, str(HERE / "readiness_chat.py")]
    if Path(metadata_dir).is_dir():
        command += ["--data", str(metadata_dir)]
    command += ["--survey", str(survey), "--provider", "company",
                "--stage", stage]
    if prep_dir is not None and Path(prep_dir).is_dir():
        command += ["--prep", str(prep_dir)]
    if docreview_dir.is_dir():
        command += ["--docs", str(docreview_dir)]
        # The Doc folder, so the chat's run_doc_check and filing tools act
        # on the folder the checks read. Without it, run_doc_check refuses.
        doc_dir = find_doc_dir(survey)
        if doc_dir is not None:
            command += ["--doc-dir", str(doc_dir)]
    return command


def _remove_current_outputs(prep_dir: Path, names) -> None:
    """Invalidate only replaceable results; keep caches and append-only logs."""
    for name in names:
        (Path(prep_dir) / name).unlink(missing_ok=True)


def _retire_questionnaire_proposal_for_new_profile(
        profile: dict | None, prep_dir: Path) -> bool:
    """Retire a packet only after a replacement workbook was published."""
    if not profile or profile.get("status") != "built":
        return True
    session, _ = _questionnaire_label_modules()
    name = getattr(session, "ARTIFACT_NAME",
                   "questionnaire-label-proposals.json")
    path = Path(prep_dir) / LABELS_FOLDER / name
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        board_row(
            "FAIL", "questionnaire label proposals",
            "a new profile workbook was published, but the proposal bound to "
            f"the older workbook could not be retired: {type(exc).__name__}",
        )
        return False
    return True


def asks_sign_in(args: argparse.Namespace, backend: str | None) -> bool:
    """Whether this launch can make a model call, so it asks the sign-in
    question.

    No backend means no model step. --profiles-only runs no model step.
    --chat-only opens the agent, which is a model step. Otherwise the run
    makes no model call only when every billable step is off: --no-chat,
    --no-classify, --no-assemble, and --no-profile or --no-labels.
    """
    if backend is None or getattr(args, "profiles_only", False):
        return False
    if getattr(args, "chat_only", False):
        return True
    labels = (getattr(args, "profile_live", None) is not False
              and getattr(args, "labels_live", None) is not False)
    # The doc check of the new order is a model step too. A caller that
    # names no docs_live or no no_stages runs the old order, with no doc
    # check.
    if (getattr(args, "no_stages", True) is False
            and getattr(args, "docs_live", False) is not False):
        return True
    return not (getattr(args, "no_chat", False)
                and getattr(args, "classify_live", None) is False
                and getattr(args, "assemble_live", None) is False
                and not labels)


def settle_sign_in(args: argparse.Namespace, backend: str | None,
                   view=None) -> bool:
    """Ask the sign-in question when this launch can make a model call.

    Returns False when the launch must stop: App was chosen and a value is
    missing. The text names it, and no model call is made. The answer
    reaches the agent and every other child process through the
    environment, so none of them asks again.

    The short form (GLD_PILOT=1) asks nothing and prints nothing. In that
    form prep is a child of the pilot, and the agent opens with no text of
    this command. Its model calls take the answer of the parent from the
    environment, or WB_AUTH_METHOD.
    """
    if prep_screen.pilot_mode() or not asks_sign_in(args, backend):
        return True
    if view is not None:
        # CHANGED (2026-10-02, screens build): the SIGN-IN block of the
        # vertical screen.
        _, stop = view.sign_in(gateway_sign_in.settle,
                               getattr(args, "sign_in", None))
        return not stop
    _, stop = gateway_sign_in.settle(getattr(args, "sign_in", None),
                                     ask=ui.ask)
    if stop:
        print(stop)
        return False
    return True


def _find_stata_dir(survey: Path) -> Path | None:
    """The Data/Stata folder that holds the survey's datasets."""
    from survey_paths import find_stata_dir

    return find_stata_dir(survey)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="harmonization-prep", description=HELP_TEXT,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("survey_dir", type=Path, nargs="?", default=None,
                        help="the survey container folder, e.g. GEO_2024_LFS")
    parser.add_argument("--configure", action="store_true",
                        help="run the one-time setup interview (team name, "
                             "Stata path, model, gateway sign-in) and exit")
    parser.add_argument("--no-docs", dest="docs_live", action="store_false",
                        help="skip doc prep; makes no model call and moves "
                             "no document")
    parser.add_argument("--docs-live", dest="docs_live", action="store_true",
                        help="run the doc check against the World Bank "
                             "gateway with no question. Passing this flag "
                             "IS the consent")
    parser.add_argument("--convert", dest="convert", action="store_true",
                        help="offer to convert what is missing from "
                             "Data/Stata. On by default; it asks for a typed "
                             "yes for each file, and needs Stata via "
                             "STATA_EXE")
    parser.add_argument("--no-convert", dest="convert", action="store_false",
                        help="do not offer the conversion at all")
    parser.add_argument("--force", action="store_true",
                        help="keep identical files and possible alternates "
                             "of one dataset with no question; nothing "
                             "moves, and the verdict shows a flag")
    parser.add_argument("--no-stages", action="store_true",
                        help="run the old order of release 25: the "
                             "readiness gate, then the prep steps. It has no "
                             "doc prep, no FORMATS block and no question "
                             "before the model steps. This flag goes away "
                             "in the next release")
    parser.add_argument("--profile", dest="profile_live", action="store_true",
                        help="answer yes to the question before the profile: "
                             "build the variable and categories profile, "
                             "check the labels and propose missing variable "
                             "labels "
                             "(billable). For each variable that needs a "
                             "label, the model gets the name, the current "
                             "label and up to 40 distinct observed values "
                             "from the data; it reads only the pages and "
                             "rows of the survey's documents that it asks "
                             "for. Passing this flag IS the "
                             "consent")
    parser.add_argument("--no-profile", dest="profile_live",
                        action="store_false",
                        help="answer no: skip the profile and the labels, and "
                             "answer no to the label question. The "
                             "classification runs on the variable names and "
                             "the labels that the files have")
    parser.add_argument("--profiles-only", action="store_true",
                        help="build only the Python variable and category profiles; "
                             "skip the readiness gate, the model calls and the chat")
    parser.add_argument("--fresh-workbook", action="store_true",
                        help="rebuild the workbook from raw datasets without carrying "
                             "forward old labels, notes or approvals; replace the old "
                             "workbook only after the new build validates")
    parser.add_argument("--apply-proposed-labels", action="store_true",
                        help="write recovered and generated label proposals into empty "
                             "workbook cells and into variable_labels.do without "
                             "keyboard prompts; keep source and uncertainty marks. "
                             "Requires --profile or --labels-live")
    parser.add_argument("--workbook", default=None,
                        help="the harmonizer workbook to write the proposed "
                             "labels into. Only needed when the prep folder "
                             "holds more than one")
    parser.add_argument("--labels-live", dest="labels_live", action="store_true",
                        help="the older spelling of --profile: run the profile "
                             "and the labels, and propose labels against the "
                             "live model backend without asking. The model "
                             "gets up to 40 distinct observed values of each "
                             "variable that needs a label")
    parser.add_argument("--no-labels", dest="labels_live", action="store_false",
                        help="when the profile runs, skip the label proposals; "
                             "makes no model call")
    parser.add_argument("--classify-live", dest="classify_live",
                        action="store_true",
                        help="run the dataset classification (billable) "
                             "with no question. Passing this flag IS the "
                             "consent")
    parser.add_argument("--no-classify", dest="classify_live",
                        action="store_false",
                        help="partial run: skip classification and assembly; "
                             "no assembled dataset will be produced")
    parser.add_argument("--assemble-live", dest="assemble_live",
                        action="store_true",
                        help="run the ID key search and the joins (model "
                             "calls are billable) with no question. Passing "
                             "this flag IS the consent")
    parser.add_argument("--no-assemble", dest="assemble_live",
                        action="store_false",
                        help="partial run: skip assembly; no assembled "
                             "dataset will be produced")
    parser.add_argument("--duplicates-live", dest="duplicates_live",
                        action="store_true",
                        help="run the duplicate step against the live model "
                             "backend when a best key leaves duplicates. On "
                             "by default, and it asks first because the "
                             "calls are billable. Passing this flag IS the "
                             "consent, so it does not ask")
    parser.add_argument("--no-duplicates", dest="duplicates_live",
                        action="store_false",
                        help="skip the duplicate step; makes no model call, "
                             "and each best key keeps its duplicates")
    parser.add_argument("--no-chat", action="store_true",
                        help="run the steps and stop; do not open the agent")
    parser.add_argument("--chat-only", action="store_true",
                        help="open the harmonization-prep agent on a survey "
                             "that already has the reports. It runs no step, "
                             "makes no check and rewrites nothing")
    parser.add_argument("--no-install", action="store_true",
                        help="fail on a missing package instead of installing it")
    parser.add_argument("--no-short-paths", action="store_true",
                        help="disable the temporary Windows drive alias of "
                             "the prep folder")
    gateway_sign_in.add_flag(parser)
    # One choice left. The option stays so a command line that already
    # says --provider company keeps working.
    parser.add_argument("--provider", choices=("company",),
                        default="company",
                        help="the model route for the agent; the World Bank "
                             "gateway is the only one")
    parser.set_defaults(labels_live=None, classify_live=None,
                        assemble_live=None, profile_live=None,
                        duplicates_live=None, docs_live=None, convert=None)
    args = parser.parse_args(argv)
    if args.configure:
        import gld_settings  # noqa: PLC0415

        gld_settings.configure()
        return 0
    if args.survey_dir is None:
        parser.error("give the survey folder, or run --configure for setup")
    if args.chat_only and (args.profiles_only or args.no_chat):
        parser.error("--chat-only cannot be combined with --profiles-only or "
                     "--no-chat")
    if args.profiles_only and (args.labels_live or args.apply_proposed_labels
                               or args.classify_live or args.assemble_live
                               or args.duplicates_live):
        parser.error("--profiles-only cannot be combined with --labels-live, "
                     "--apply-proposed-labels, --classify-live or "
                     "--assemble-live")
    if args.fresh_workbook and args.workbook:
        parser.error("--fresh-workbook cannot be combined with --workbook; "
                     "label completion must target the newly built workbook")
    if args.profile_live is False:
        needs = [flag for flag, given in (
            ("--profiles-only", args.profiles_only),
            ("--fresh-workbook", args.fresh_workbook),
            ("--workbook", args.workbook),
            ("--apply-proposed-labels", args.apply_proposed_labels),
            ("--labels-live", args.labels_live is True)) if given]
        if needs:
            parser.error(f"--no-profile cannot be combined with "
                         f"{', '.join(needs)}: the labels and the workbook "
                         "run only with the profile")
    # --labels-live was the consent to the label proposals. The labels
    # run only inside the profile now, so it answers the one question.
    args.profile_how = None
    if args.labels_live is True and args.profile_live is None:
        args.profile_live = True
        args.profile_how = "--labels-live"
    elif args.profile_live is True:
        args.profile_how = "--profile"
    if args.apply_proposed_labels and (args.profile_live is not True
                                       or args.labels_live is False):
        parser.error("--apply-proposed-labels requires --profile or "
                     "--labels-live, without --no-labels")
    survey = args.survey_dir.resolve()
    if not survey.is_dir():
        sys.exit(f"not a folder: {survey}")
    # A run started at the master or harmonized folder must climb to the
    # survey folder before find_work_folder picks the reports home.
    normalized = survey_folder_of(survey)
    if normalized != survey:
        kind = "harmonized" if survey.name.endswith("_A_GLD") else "master"
        print(f"the given folder is the {kind} folder; using its parent "
              f"{normalized.name} as the survey folder")
        survey = normalized

    ensure_dependencies(auto_install=not args.no_install)

    # The prep folder, Work/harmonization-prep. The readiness folder beside
    # it is only read.
    durable_out_root = find_work_folder(survey) / PREP_DIRNAME
    # CHANGED (2026-10-02, screens build, option A1): every run prints the
    # vertical blocks of prep_screen, by hand too. Until then only the
    # pilot (GLD_PILOT=1) printed the short form. The long screens stay
    # behind GLD_SCREEN=long (prep_screen.long_form).
    view = (None if prep_screen.long_form()
            else prep_screen.PilotView(survey, durable_out_root))
    try:
        with short_output_path(durable_out_root,
                               enabled=not args.no_short_paths) as out_root, \
                shown_as(out_root, durable_out_root), durable_screen():
            if out_root != durable_out_root and view is not None:
                view.long_paths()
            elif out_root != durable_out_root:
                print("Windows long-path protection is on. Files stay in "
                      f"{durable_out_root}.", flush=True)
            # The view goes only to a run inside the pilot, so the
            # four-argument form of _run_prep stays the form of a run by
            # hand.
            return _run_prep(args, survey, out_root, durable_out_root,
                             **({"view": view} if view is not None else {}))
    except ShortPathError as exc:
        print(f"Preparation failed: {durable_text(exc)}", file=sys.stderr)
        return 1


def _run_prep(args: argparse.Namespace, survey: Path, out_root: Path,
              durable_out_root: Path, view=None) -> int:
    """The steps. ``out_root`` is the prep folder as Python reads and
    writes it, which may be a drive alias; ``durable_out_root`` is the
    real Work/harmonization-prep. Every path shown and every path written
    into a file is the durable one (short_paths.durable_text). ``view``
    is the short form of the pilot, or None by hand."""
    with shown_as(out_root, durable_out_root):
        return _run_steps(args, survey, out_root, durable_out_root,
                          **({"view": view} if view is not None else {}))


class PilotLabelSummary(LabelSummary):
    """The label summary of the pilot: the same file, and no screen line.

    The short form of the pilot (prep_screen.PilotView) prints the label
    check and the label proposals in the words of the mock. ``holder``
    is the live holder of the proposals: ``proposing`` names the dataset
    that the step works on. ``reasons`` keeps the failure of each
    dataset for the result line.
    """

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.holder: dict | None = None
        self.reasons: list[str] = []

    def show_checks(self) -> None:
        self._save(announce=False)

    def show_proposals(self) -> None:
        self._save(announce=False)

    def proposing(self, dataset: Path, index: int, total: int) -> None:
        if self.holder is not None:
            self.holder.update(index=index, name=Path(dataset).stem)

    def _say_failure(self, entry: dict, what: str, error: object) -> None:
        reason = " ".join(str(error).split())[:200]
        self.reasons.append(f"{entry['dataset'].name}: {what}: {reason}")

    def rows(self) -> list[dict]:
        """One row per dataset for the label check table."""
        out = []
        for entry in self.entries.values():
            row: dict = {"dataset": entry["dataset"].stem}
            if "check_error" in entry or "summary" not in entry:
                row["error"] = entry.get("check_error") or "not run"
            else:
                row.update(no_label=len(entry["variable_gaps"]),
                           no_value_labels=len(entry["category_gaps"]),
                           text_codes=len(entry["text_codes"]))
            out.append(row)
        return out


def check_and_propose_labels(args: argparse.Namespace, survey: Path,
                             prep_dir: Path, backend: str | None,
                             profile: dict | None,
                             output_roots: tuple[Path, Path] | None,
                             view=None) -> None:
    """The label check, the label proposals and the label writes.

    Runs only after the profile, under the one yes that covered it. The
    proposals ask nothing more: that yes, or --profile, is the consent.
    --no-labels skips the proposals and makes no model call.

    Inside the pilot (``view``, the short form of prep_screen) the profile
    question covers the free workbook only. The label proposals then ask
    their own yes in a yellow billable box (the mock, 4.1), and the log
    keeps the answer. --profile stays the consent of both.
    """
    def error_text(error):
        return durable_text(error)

    def say(by_hand: str, pilot: str) -> None:
        if view is not None:
            view.flag(pilot)
        else:
            print(by_hand)

    # -- variable and category completeness ---------------------------------
    if view is None:
        ui.step("variable completeness")
    try:
        _remove_current_outputs(prep_dir, ("label-summary.md",))
    except OSError as exc:
        say(f"   Previous label summary could not be removed: {error_text(exc)}",
            f"The run cannot remove the earlier label summary: "
            f"{error_text(exc)}")
    varcomplete = None
    varproposals = None
    varprofile_dir = str(CODES / "varprofile")
    added_varprofile = varprofile_dir not in sys.path
    if added_varprofile:
        sys.path.insert(0, varprofile_dir)
    try:
        import completeness as varcomplete  # noqa: PLC0415
    except Exception as exc:
        say(f"   skipped (environment): {type(exc).__name__}: {exc}",
            f"The label check cannot run: {type(exc).__name__}: {exc}")
    if varcomplete is not None:
        try:
            import propose_from_documents as varproposals  # noqa: PLC0415
        except Exception as exc:
            say(f"   (label proposals unavailable: {type(exc).__name__}: {exc})",
                f"The label proposals cannot run: {type(exc).__name__}: "
                f"{exc}")
    if added_varprofile and varprofile_dir in sys.path:
        sys.path.remove(varprofile_dir)

    questionnaire_session, questionnaire_review = _questionnaire_label_modules()
    # Keep a pending packet until a current profile build is ready to replace
    # it.  A failed profile refresh must not destroy review work from the last
    # successful revision.
    questionnaire_artifact_path = Path(prep_dir) / LABELS_FOLDER / getattr(
        questionnaire_session, "ARTIFACT_NAME", "questionnaire-label-proposals.json")

    label_gaps: list[tuple[Path, Path]] = []
    current_label_sources: list[tuple[Path, Path]] = []
    completeness_started = time.perf_counter()
    totals = {"variables": 0, "complete": 0, "unresolved": 0, "failed": 0}
    datasets: list[Path] = []
    label_view = None
    variable_gaps = 0
    questionnaire_gap_variables = 0
    if varcomplete is None:
        board_row("FAIL", "variable completeness",
                  "not run: the module could not be imported")
    else:
        stata_dir = _find_stata_dir(survey)
        datasets = sorted(stata_dir.glob("*.dta")) if stata_dir else []
        if not datasets:
            if view is None:
                print("   skipped: no .dta in Data/Stata yet.")
            board_row("skip", "variable completeness", "no .dta in Data/Stata yet")
        completeness_root = (prep_dir / "variable_completeness"
                             if len(datasets) > 1 else prep_dir)
        summary_kind = PilotLabelSummary if view is not None else LabelSummary
        label_view = summary_kind(datasets, prep_dir / "label-summary.md",
                                  survey.name)
        for dataset in datasets:
            try:
                summary = varcomplete.check(survey, dataset)
                target = varcomplete.output_dir_for(
                    dataset, survey, completeness_root, several=len(datasets) > 1)
                # Invalidate earlier proposals before any model setup can fail.
                _remove_current_outputs(target, ("document_label_proposals.json",
                                                 "document_label_proposals.md",
                                                 "apply_labels_FROM_DOCS_PROPOSED.do"))
                varcomplete.write_reports(summary, target)
                do_file = varcomplete.write_apply_labels_do(summary, dataset, target)
            except Exception as exc:
                totals["failed"] += 1
                label_view.failed_check(dataset, f"{type(exc).__name__}: {error_text(exc)}")
                continue
            current_label_sources.append((dataset, target))
            # The variables that the label proposals send: the ones with
            # no variable label.
            variable_gaps += (len(varproposals.unresolved_records(summary))
                              if varproposals is not None else
                              sum(bool(record.get("needs_variable_label"))
                                  for record in summary.get("variables", [])))
            # CHANGED (2026-10-02, label fill build): the fill proposes
            # variable labels only, so only a variable gap counts. A
            # dataset with category gaps only no longer asks a billable yes
            # for 0 variables.
            questionnaire_gap_variables += sum(
                bool(record.get("needs_variable_label"))
                for record in summary.get("variables", [])
                if isinstance(record, dict))
            counts = summary["counts"]
            totals["variables"] += counts["variables"]
            totals["complete"] += counts["complete"]
            totals["unresolved"] += counts["unresolved"]
            label_view.checked(dataset, summary, target, do_file)
            if counts["unresolved"]:
                label_gaps.append((dataset, target))
        if datasets and view is None:
            print(f"{len(datasets)} datasets: {totals['variables']} variables, "
                  f"{totals['complete']} complete, {totals['unresolved']} "
                  f"unresolved in {len(label_gaps)} checked dataset(s)")
        label_view.show_checks()
        if datasets and view is not None:
            # CHANGED (2026-10-02, screens build): the LABELS block shows
            # the variables with no variable label, with their dataset.
            gap_names = [(str(record.get("variable") or ""),
                          Path(entry["dataset"]).name)
                         for entry in label_view.entries.values()
                         for record in entry.get("variable_gaps") or []]
            view.label_check(totals, label_view.rows(),
                             time.perf_counter() - completeness_started,
                             Path(durable_text(prep_dir / "label-summary.md")),
                             gaps=gap_names)
    if varcomplete is not None and datasets:
        mark, finding = completeness_row(totals, len(datasets))
        board_row(mark, "variable completeness", finding,
                  format_elapsed(time.perf_counter() - completeness_started))

    # -- label proposals from the survey's own documents (billable) ---------
    questionnaire_book = _questionnaire_label_workbook(
        profile, getattr(args, "workbook", None), prep_dir, output_roots)
    fill_ready = bool(
        questionnaire_book is not None
        and questionnaire_session is not None
        and questionnaire_review is not None
        and totals["failed"] == 0
    )
    # CHANGED (2026-10-02, label fill build): the fill runs when its
    # document list names one file of Doc/Questionnaires or Doc/Technical,
    # or a flagged file that waits for the person's answer. It no longer
    # needs a PDF. A list that fails stops the label proposals with its
    # reason, and the legacy proposer does not run.
    sources, sources_failure = None, None
    if fill_ready and label_gaps and args.labels_live is not False:
        sources, sources_failure = _label_sources(survey, questionnaire_book)
    questionnaire_mode = bool(
        fill_ready and sources is not None
        and (sources.listed or sources.flagged)
    )
    if varcomplete is None:
        labels_reason = "no label check ran"
    elif not datasets:
        labels_reason = "there is no .dta to check"
    elif sources_failure is not None:
        labels_reason = f"the document list failed: {sources_failure}"
    elif varproposals is None and not questionnaire_mode and label_gaps:
        labels_reason = "no label proposal module could be imported"
    elif totals["failed"] >= len(datasets):
        labels_reason = "the label check failed on every dataset"
    elif totals["failed"]:
        labels_reason = (f"no gap in the datasets that were checked, and "
                         f"{totals['failed']} dataset(s) FAILED the label check")
    else:
        labels_reason = None
    # The yes of the one question covers the proposals, so the plan is
    # "run" or "skip" and never "ask".
    labels_action, labels_lines, labels_skip_reason = model_steps_plan(
        enabled=args.labels_live is not False, explicit=True,
        backend=backend, scope="labels", off_flag="--no-labels",
        label_gap_count=(len(label_gaps)
                         if varproposals is not None or questionnaire_mode else 0),
        doc_dir=None, documents=0, misfiled=0, labels_reason=labels_reason,
    )
    if view is None:
        fill_variables = step_consent(labels_action, labels_lines,
                                      "label proposals")
    else:
        # The yellow box below asks, after the adapter tells the cap.
        fill_variables = labels_action == "run"

    questionnaire_outcome = None
    # The files that the person left out of the fill. No path sends them,
    # the legacy proposer included (owner decision, 2026-10-02).
    left_out_sha256: tuple[str, ...] = ()
    if (fill_variables and questionnaire_mode and questionnaire_gap_variables
            and sources is not None):
        # Prep prints these lines before the proposals box, and the prep
        # log keeps them. They hold counts, names and reasons only.
        notes: list[str] = []

        def note(by_hand: str, pilot: str) -> None:
            notes.append(pilot)
            say(by_hand, pilot)

        for line in label_source_lines(sources):
            note("   " + line, line)
        if sources.flagged:
            sources = _ask_about_exports(survey, prep_dir, questionnaire_book,
                                         sources, note, view)
            left_out_sha256 = tuple(item.sha256 for item in sources.left_out)
            # With every file left out, the fill has no document to read,
            # and the legacy proposer runs as before (owner, "Yes, just
            # keep B then"), without the left-out files.
            questionnaire_mode = sources.listed
        if notes:
            notes_log = _prep_log(prep_dir, survey)
            if notes_log is not None:
                notes_log.record("label_fill_notes", lines=notes)
    if not label_gaps:
        board_row("skip", "label proposals", labels_reason or "every variable is resolved")
    elif sources_failure is not None:
        say(f"   The label fill did not run. The document list failed: "
            f"{sources_failure}",
            f"The label fill did not run. The document list failed: "
            f"{sources_failure}")
        board_row("skip", "label proposals",
                  f"the document list failed: {sources_failure}")
    elif varproposals is None and not questionnaire_mode:
        if view is None:
            print("   label proposals skipped: no proposal module could be imported")
        board_row("FAIL" if args.labels_live is True else "skip",
                  "label proposals", "module could not be imported")
    elif not fill_variables:
        if view is not None and backend is None:
            view.b.off("label proposals: no model connection")
        elif view is not None and args.labels_live is False:
            view.b.off("label proposals: you gave --no-labels")
        board_row("FAIL" if args.labels_live is True and backend is None else "skip",
                  "label proposals", labels_skip_reason)
    elif view is not None and not variable_gaps and not questionnaire_mode:
        # Every variable has a label, so the step has nothing to send.
        board_row("skip", "label proposals", "every variable has a label")
    elif questionnaire_mode and not questionnaire_gap_variables:
        # Only categories are open. The fill proposes variable labels
        # only, so it starts no session.
        board_row("skip", "label proposals", "every variable has a label")
    elif questionnaire_mode:
        if view is None:
            ui.step("questionnaire label proposals")
        run_questionnaire = True
        if view is not None and getattr(args, "profile_live", None) is not True \
                and not getattr(args, "labels_consent", False):
            # The label fill sends no observed value (0).
            approved, how = view.proposals_box(
                questionnaire_gap_variables, 0, None)
            _record_answer(_prep_log(prep_dir, survey),
                           prep_screen.PROPOSALS_QUESTION, approved, how)
            if not approved:
                view.declined(how, "The labels stay as they are.")
                board_row("skip", "label proposals", "not confirmed")
                run_questionnaire = False
        proposals_started = time.perf_counter()
        if run_questionnaire:
            try:
                # This current profile revision is about to create a new
                # packet. Retire the older packet only at this replacement
                # boundary, never merely because prep started.
                _remove_current_outputs(
                    questionnaire_artifact_path.parent,
                    (questionnaire_artifact_path.name,),
                )
            except OSError as exc:
                say(
                    "   Previous questionnaire-label proposals could not be "
                    f"removed: {error_text(exc)}",
                    "The run cannot replace the earlier questionnaire-label "
                    f"proposals: {error_text(exc)}",
                )
                board_row(
                    "FAIL", "label proposals",
                    "the previous questionnaire-label proposal could not be "
                    "retired; no label writer ran",
                )
                return
            try:
                # CHANGED (2026-10-09, labels progress): the live line of
                # the fill names the batch, the request and the step.
                fill_progress = view.fill_start() if view is not None else None
                questionnaire_outcome = _run_questionnaire_label_proposals(
                    survey, prep_dir, questionnaire_book, sources=sources,
                    exact_variables=_exact_label_keys(current_label_sources),
                    progress=fill_progress)
            except Exception as exc:  # noqa: BLE001 - a failed call saves nothing
                say(f"   questionnaire label proposals FAILED: "
                    f"{type(exc).__name__}: {error_text(exc)}",
                    "The questionnaire label proposals failed: "
                    f"{type(exc).__name__}: {error_text(exc)}")
                board_row("FAIL", "label proposals",
                          f"questionnaire pass failed: {type(exc).__name__}",
                          format_elapsed(time.perf_counter() - proposals_started))
            else:
                artifact = questionnaire_outcome.get("artifact") or {}
                proposals = artifact.get("proposals") or []
                conflicts = artifact.get("conflicts") or []
                unresolved_questions = artifact.get("unresolved") or []
                variable_count = sum(
                    item.get("proposed_variable_label") is not None
                    for item in proposals)
                mark = ("review" if variable_count or conflicts
                        or unresolved_questions else "skip")
                # CHANGED (2026-10-02, label fill build): no category count,
                # and the line names the batches that failed.
                finding = (f"{variable_count} variable label proposal(s); "
                           f"{len(conflicts)} conflict(s); "
                           f"{len(unresolved_questions)} unresolved"
                           + failed_batches_text(questionnaire_outcome))
                if left_out_sha256:
                    finding += (f"; {len(left_out_sha256)} data export(s) "
                                "left out")
                board_row(mark, "label proposals", finding,
                          format_elapsed(time.perf_counter() - proposals_started))
                if view is not None:
                    # CHANGED (2026-10-02, screens build): one result with
                    # its counts. The open variables are one line each in
                    # the review below, and every reason stays in the
                    # proposal file and the prep log.
                    view.fill_end(variable_count, questionnaire_gap_variables,
                                  len(conflicts), len(unresolved_questions),
                                  time.perf_counter() - proposals_started,
                                  failed_batches_text(questionnaire_outcome))
                    view.detail([_questionnaire_unresolved_text(item)
                                 for item in unresolved_questions
                                 if isinstance(item, dict)])
                    if unresolved_questions:
                        view.items.append((
                            "labels",
                            f"{view.count(len(unresolved_questions), 'variable')} "
                            "got no label from the documents. prep_log.md "
                            "gives the reasons."))
                for unresolved in ([] if view is not None
                                   else unresolved_questions):
                    if not isinstance(unresolved, dict):
                        continue
                    detail = _questionnaire_unresolved_text(unresolved)
                    say(f"   unresolved questionnaire label: {detail}",
                        f"Unresolved questionnaire label: {detail}")
    else:
        if view is None:
            ui.step("label proposals")
        proposals_started = time.perf_counter()
        try:
            adapter = varproposals.build_adapter(backend)
        except Exception as exc:
            adapter = None
            say(f"   label proposals FAILED to start: {type(exc).__name__}: {exc}",
                f"The label proposals cannot start: {type(exc).__name__}: "
                f"{exc}")
            board_row("FAIL", "label proposals", f"could not start: {type(exc).__name__}")
            for dataset, _ in label_gaps:
                label_view.failed_proposal(dataset, f"{type(exc).__name__}: {exc}")
            label_view.show_proposals()
        if adapter is not None and view is not None:
            budget = getattr(adapter, "budget", None)
            limit = getattr(budget, "limit", None)
            # The yes of the label question covers the label fill only:
            # this proposer sends observed values, so it asks its own
            # question with the disclosure.
            if getattr(args, "profile_live", None) is True:
                view.dim(f"You gave {getattr(args, 'profile_how', None) or '--profile'}"
                         ", so the label proposals run without a question.")
            else:
                approved, how = view.proposals_box(
                    variable_gaps, varproposals.VALUE_SAMPLE,
                    limit if isinstance(limit, int) else None)
                _record_answer(_prep_log(prep_dir, survey),
                               prep_screen.PROPOSALS_QUESTION, approved, how)
                if not approved:
                    view.declined(how, "The labels stay as they are.")
                    board_row("skip", "label proposals", "not confirmed")
                    adapter = None
        if adapter is not None:
            if view is not None:
                label_view.holder = view.proposals_start(len(label_gaps),
                                                         adapter)
                proposals_started = time.perf_counter()
            else:
                budget = getattr(adapter, "budget", None)
                cap = f"at most {budget.limit} calls" if budget is not None else \
                    "one or more calls per dataset"
                print(f"   (backend: {backend}; billable model calls, {cap})")
            sure = unsure = failed = unreadable = empty = 0
            for index, (dataset, target) in enumerate(label_gaps, 1):
                label_view.proposing(dataset, index, len(label_gaps))
                try:
                    # A failed current model call must not leave an earlier
                    # report available for unattended label application.
                    varproposals.remove_stale_outputs(target)
                    # A file that the person left out is never sent. With
                    # no such file, the call is the call of before.
                    left_out = ({"exclude_sha256": left_out_sha256}
                                if left_out_sha256 else {})
                    outcome = varproposals.run(
                        survey, target / "variable_completeness.json", target,
                        adapter, **left_out)
                except Exception as exc:
                    label_view.failed_proposal(dataset, f"{type(exc).__name__}: {error_text(exc)}")
                    failed += 1
                    continue
                status = outcome.get("status")
                if status in ("model_output_invalid", "model_call_failed"):
                    failed += 1
                elif status == "no_readable_documents":
                    unreadable += 1
                elif status == "nothing_found":
                    empty += 1
                sure += len(outcome.get("proposals_sure", []))
                unsure += len(outcome.get("proposals_unsure", []))
                label_view.proposed(dataset, outcome)
            label_view.show_proposals()
            if view is not None:
                view.proposals_end(sure, unsure, failed, len(label_gaps),
                                   time.perf_counter() - proposals_started,
                                   prep_screen._calls_of(adapter),
                                   label_view.reasons, unreadable)
            mark, finding = proposals_row(sure, unsure, failed, len(label_gaps),
                                          unreadable, empty)
            board_row(mark, "label proposals", finding,
                      format_elapsed(time.perf_counter() - proposals_started))

    # -- the accepted labels: the workbook and variable_labels.do -----------
    if not profile or profile.get("status") != "built":
        board_row("skip", "labels into the variable profile",
                  "the profile refresh failed; the existing workbook was left unchanged"
                  if profile and profile.get("status") not in ("no_datasets",)
                  else "no profile workbook was built")
        return
    apply_proposals = getattr(args, "apply_proposed_labels", False)
    if questionnaire_outcome and questionnaire_outcome.get("artifact") is not None:
        try:
            reviewed = _review_questionnaire_label_proposals(
                survey, prep_dir, questionnaire_book,
                questionnaire_outcome["artifact"],
                apply_all=apply_proposals,
                include=sources.included if sources is not None else (),
                view=view)
        except Exception as exc:  # noqa: BLE001 - proposed text remains separate
            say(f"   questionnaire labels were not applied: "
                f"{type(exc).__name__}: {error_text(exc)}",
                "The questionnaire labels were not applied: "
                f"{type(exc).__name__}: {error_text(exc)}")
            board_row("FAIL", "questionnaire label review",
                      f"review failed: {type(exc).__name__}")
        else:
            counts = reviewed.get("counts") or {}
            accepted = int(counts.get("accept", 0)) + int(counts.get("edit", 0))
            rejected = int(counts.get("reject", 0))
            deferred = int(counts.get("defer", 0))
            finding = (f"{accepted} accepted or edited; {rejected} rejected; "
                       f"{deferred} deferred")
            if reviewed.get("confirmed"):
                retirement_error = None
                try:
                    # The workbook now holds a newer decision state than this
                    # proposal packet. Remove it before publishing downstream
                    # labels so nobody can mistake it for a current proposal.
                    questionnaire_artifact_path.unlink(missing_ok=True)
                except OSError as exc:
                    retirement_error = exc
                    say("   The questionnaire review was saved, but the stale "
                        "questionnaire-label proposal could not be retired: "
                        f"{type(exc).__name__}: {error_text(exc)}",
                        "The questionnaire review was saved, but its stale "
                        "proposal file could not be retired: "
                        f"{type(exc).__name__}: {error_text(exc)}")
                reviewed_labels = _varprofile_import("reviewed_labels")
                try:
                    if reviewed_labels is None:
                        raise RuntimeError("the reviewed-label module cannot load")
                    reviewed_labels.write_artifact(
                        survey, workbook_path=questionnaire_book,
                        output_roots=output_roots or ())
                except Exception as exc:  # noqa: BLE001 - workbook edit stands
                    say("   The questionnaire review was saved in the workbook, "
                        "but reviewed-labels.json could not be published: "
                        f"{type(exc).__name__}: {error_text(exc)}",
                        "The questionnaire review was saved, but its harmonization "
                        f"artifact could not be published: {type(exc).__name__}: "
                        f"{error_text(exc)}")
                    board_row("FAIL", "questionnaire label review",
                              finding + "; reviewed-labels.json was not published")
                else:
                    if retirement_error is not None:
                        board_row("FAIL", "questionnaire label review",
                                  finding + "; reviewed-labels.json published; "
                                  "stale proposal file was not retired")
                    else:
                        board_row("ok", "questionnaire label review",
                                  finding + "; reviewed-labels.json published; "
                                  "proposal file retired")
            else:
                board_row("review", "questionnaire label review", finding)
    write_options = {"apply_proposals": True} if apply_proposals else {}
    if view is not None:
        write_options["view"] = view
    # A deferred questionnaire review can be followed by exact/legacy label
    # writes.  Those writes change the workbook revision too, so the earlier
    # questionnaire proposal must be retired whenever this final publisher
    # mutates its bound workbook.
    proposal_was_current = bool(
        questionnaire_book is not None
        and questionnaire_book.is_file()
        and questionnaire_artifact_path.is_file()
    )
    before_workbook = None
    if proposal_was_current:
        try:
            before_workbook = _file_sha256(questionnaire_book)
        except OSError:
            before_workbook = "unverifiable"
    try:
        write_labels_to_workbook(survey, current_label_sources,
                                 getattr(args, "workbook", None), prep_dir,
                                 write_variables=True, output_roots=output_roots,
                                 **write_options)
    finally:
        retire = False
        if proposal_was_current:
            try:
                after_workbook = (_file_sha256(questionnaire_book)
                                  if questionnaire_book.is_file() else None)
            except OSError:
                after_workbook = "unverifiable-after"
            retire = before_workbook != after_workbook
        if retire and questionnaire_artifact_path.exists():
            try:
                questionnaire_artifact_path.unlink()
            except OSError as exc:
                say("   The workbook changed, but its stale questionnaire-label "
                    f"proposal could not be retired: {type(exc).__name__}: "
                    f"{error_text(exc)}",
                    "The workbook changed, but its stale questionnaire-label "
                    f"proposal could not be retired: {type(exc).__name__}: "
                    f"{error_text(exc)}")
                board_row("FAIL", "questionnaire label proposals",
                          "workbook changed; stale proposal file was not retired")


def proposed_label_map(prep_dir: Path) -> dict[str, dict[str, str]]:
    """{dataset: {variable: label}} the labels step supplied, for the
    classification and the key agent. {} when there is none."""
    label_dofile = _varprofile_import("label_dofile")
    if label_dofile is None:
        return {}
    try:
        return label_dofile.proposed_labels(prep_dir)
    except Exception:  # noqa: BLE001 - no proposed label is no label
        return {}


def _pilot_profile_decision(args: argparse.Namespace, view, datasets: int
                            ) -> tuple[bool, str]:
    """The profile question of the vertical screen: the free profile
    workbook. The flags answer it as by hand."""
    given = getattr(args, "profile_live", None)
    if given is True:
        flag = getattr(args, "profile_how", None) or "--profile"
        view.open("PROFILE", view.count(datasets, "dataset") + " to profile")
        view.dim(f"You gave {flag}, so the run builds the profile workbook.")
        return True, f"{flag} was given"
    if given is False:
        view.open("PROFILE", view.b.state_text("NOT RUN"))
        view.dim("You gave --no-profile, so the run does not build the "
                 "profile workbook.")
        return False, "--no-profile was given"
    return view.profile_question(datasets)


def _gate_names(listed: dict) -> list[tuple[str, str]]:
    """(variable, dataset) for each variable with no variable label, in
    the order of the label list."""
    return [(str(name), str(counts.get("file") or ""))
            for counts in listed.get("unlabelled") or []
            for name in counts.get("names") or []]


def _pilot_labels_decision(args: argparse.Namespace, view,
                           listed: dict) -> tuple[bool, str]:
    """The label question of the vertical screen, when the profile did not
    run: the flag, the preview of the variables with no variable label,
    and the one line that says the label fill is billable.

    CHANGED (2026-10-02, screens build): a yes builds the free profile
    workbook and runs the label fill with no second question, because this
    question already says that the fill is billable (owner, 2026-10-02:
    "Yes label fill should say this is billable. Thats it no need to
    detail."). The earlier proposer, which sends observed values, still
    asks its own question with the line of the values. A no never stops
    the run."""
    total = int(listed.get("total") or 0)
    view.open("LABELS", view.b.mark_text(
        "flag", f"{view.count(total, 'variable')} "
                f"{'has' if total == 1 else 'have'} no variable label"))
    view.label_preview(_gate_names(listed), total)
    if getattr(args, "profile_live", None) is False:
        view.dim("You gave --no-profile, so the run adds no labels.")
        return False, "--no-profile was given"
    if getattr(args, "labels_live", None) is False:
        view.dim("You gave --no-labels, so the run adds no labels.")
        return False, "--no-labels was given"
    approved, how = view.label_question(total)
    if approved:
        args.labels_consent = True
    return approved, how


def _pilot_end(args: argparse.Namespace, view, survey: Path,
               durable_out_root: Path, backend: str | None,
               metadata_dir: Path, docreview_dir: Path,
               prep_dir: Path, not_run=(), stages=None,
               keyboard: bool = True) -> int:
    """The closing of the vertical screen: the verdict, the numbered open
    items, next and details, then the prep agent question.

    CHANGED (2026-10-02, screens build, option F3): a run that the
    sections cannot use ends on NOT READY with its stops, the steps that
    did not run and the --force point. Until then it printed nothing.

    CHANGED (2026-11-21, one harmonization-prep): with ``stages``, the run
    of the new order, the rule of readiness decides again here and writes
    the readiness record. The verdict is READY only when the rule says
    ready and the sections can use the prep. The open items of doc prep
    and data prep come first. The prep agent question comes after each
    verdict, but a run with no person at the keyboard opens no agent."""
    # progress.prep_done takes Work/harmonization and reads the prep
    # files in its sibling Work/harmonization-prep (durable_out_root).
    # Nothing is read or written in Work/harmonization itself.
    work = durable_out_root.parent / "harmonization"
    try:
        done = bool(view.progress.prep_done(work))
    except Exception:  # noqa: BLE001 - the verdict is then NOT READY
        done = False
    first: list[tuple[str, str]] = []
    if stages is not None:
        readiness = _prep_stages().decide(stages)
        done = done and bool(getattr(readiness, "ready", False))
        first = list(stages.items())
    opener = None
    asks = done if stages is None else keyboard
    if asks and not args.no_chat and backend is not None \
            and not prep_screen.pilot_mode():
        def opener() -> int:
            return subprocess.run(build_chat_command(
                metadata_dir, docreview_dir, survey, args.provider,
                prep_dir=prep_dir)).returncode
    return prep_screen.closing(view, done=done, not_run=not_run,
                               open_agent=opener, first=first)


def run_the_stages(args: argparse.Namespace, survey: Path,
                   readiness_root: Path, metadata_dir: Path,
                   docreview_dir: Path, *, view, backend: str | None,
                   keyboard: bool):
    """Doc prep and the first two blocks of data prep (prep_stages).

    The blocks print on the screen of the run (``view.b``), so the
    questions keep the words of harmonization-readiness. The checks write
    their files in Work/harmonization-readiness, as that command does. The
    lines of the blocks go into the prep log under one block name."""
    view.stop_live()
    view._flush()
    view._block = "DOC PREP, DATA PREP"
    return _prep_stages().run_stages(args, survey, readiness_root,
                                     metadata_dir, docreview_dir,
                                     view=view.b, backend=backend,
                                     keyboard=keyboard)


def _prep_stages():
    """The stage runner. It loads the readiness blocks, so it is imported
    only when a run of the new order starts."""
    import prep_stages  # noqa: PLC0415

    return prep_stages


def data_prep_sends(datasets: int) -> int | None:
    """The most sends of the key search and the joins for ``datasets``
    datasets, by the formula of the key search, or None when its module
    cannot load."""
    module = assembly_module()
    if module is None:
        return None
    caps = module.key_agent
    joins = max(0, datasets - 1)
    return ((caps.REQUESTS_PER_DATASET + caps.MAX_TOOL_ROUNDS_PER_TURN)
            * datasets + caps.MAX_TOOL_ROUNDS_PER_TURN * joins)


def data_prep_answer(args: argparse.Namespace, view, backend: str | None,
                     datasets: int) -> dict:
    """The one typed yes before the model steps of data prep.

    --classify-live gives the yes to the classification and
    --assemble-live gives it to the key search and the joins. With both,
    no box shows. --no-classify and --no-assemble say no to their own
    step, and no model connection is no model step, so these take no box.
    Returns {"classify", "assemble", "boxed", "how"}: the two answers,
    whether the box showed, and how the box was answered."""
    classify_live = getattr(args, "classify_live", None)
    assemble_live = getattr(args, "assemble_live", None)
    answer = {"classify": classify_live is not False,
              "assemble": assemble_live is not False,
              "boxed": False, "how": ""}
    if backend is None or classify_live is False:
        return answer
    ask = classify_live is None or assemble_live is None
    if not ask:
        return answer
    approved, how = view.data_prep_box(datasets, data_prep_sends(datasets))
    _record_answer(view.log, prep_screen.DATA_PREP_QUESTION, approved, how)
    answer["boxed"], answer["how"] = True, how
    if classify_live is None:
        answer["classify"] = approved
    if assemble_live is None:
        answer["assemble"] = approved and answer["classify"]
    if not approved:
        view.declined(how, "No model call was made.")
    return answer


def kept_or_item(view, durable_out_root: Path, how: str) -> None:
    """After a no at the box of data prep: the line that the saved results
    stay, or the open item of the step.

    A survey whose earlier run left a whole prep keeps it, so harmonization
    can still use it. A survey with no whole prep gets the item that asks
    for the yes."""
    work = durable_out_root.parent / "harmonization"
    try:
        kept = bool(view.progress.prep_done(work))
    except Exception:  # noqa: BLE001 - then the item asks for the yes
        kept = False
    if kept:
        view.dim(prep_screen.SAVED_KEPT)
    else:
        view.declined_step("datasets", "The data prep step", how)


# The block of each step of the board, for the ○ NOT RUN blocks.
_STEP_BLOCKS = {
    "variable and categories profile": "PROFILE",
    "missing labels": "LABELS", "variable completeness": "LABELS",
    "label proposals": "LABELS", "labels": "LABELS",
    "dataset classification": "DATASETS",
    "uniqueness": "KEYS", "duplicates": "KEYS", "assembly": "ASSEMBLY",
}
# The words of a NOT RUN block, for a board reason in the words of the
# code.
_NOT_RUN_WORDS = (
    ("no model backend", "no model connection"),
    ("no classification, so no master", "it needs the classification"),
    ("not run: no classification", "it needs the classification"),
    ("the labels run only after the profile", "it needs the profile"),
)


def _not_run_reason(label: str, since: int = 0) -> str:  # noqa: ARG001
    """The reason of a step that printed no block, from its last board
    row."""
    for mark, step, finding, _ in reversed(_PREP_BOARD):
        if _STEP_BLOCKS.get(step) == label and finding:
            said = str(finding)
            for old, new in _NOT_RUN_WORDS:
                said = said.replace(old, new)
            return said[0].upper() + said[1:] + ("" if said.endswith(".")
                                                  else ".")
    return ""


# The reason of a NOT RUN block when its step left no board row.
_NOT_RUN_FALLBACK = {"PROFILE": "It did not run.",
                     "LABELS": "It needs the profile.",
                     "DATASETS": "It did not run.",
                     "KEYS": "It needs the classification.",
                     "ASSEMBLY": "It needs the unique ID."}


def _blocks_not_run(view, labels: tuple[str, ...], since: int,
                    fallback: str, not_run: list) -> None:
    """A ○ NOT RUN block for each step of ``labels`` that printed none.
    The reason comes from the step's board row, or the fallback of the
    step."""
    for label in labels:
        if label in view.shown:
            continue
        reason = (_not_run_reason(label, since)
                  or _NOT_RUN_FALLBACK.get(label) or fallback)
        if label == "ASSEMBLY" and "KEYS" in [area.upper() for area, _ in
                                              not_run]:
            reason = _NOT_RUN_FALLBACK["ASSEMBLY"]
        view.not_run(label, reason)
        not_run.append((label.lower(), reason))


def _run_blocks(args: argparse.Namespace, survey: Path, out_root: Path,
                durable_out_root: Path, view) -> int:
    """The steps of harmonization-prep on the vertical screen.

    CHANGED (2026-10-02, screens build): the order of the screen of the
    mockup, with one block for each step, a ○ NOT RUN block for each step
    that does not run, and one verdict at the end. The answer "back" at a
    question returns to the question before (blocks.Back): inside a step
    the step handles it, and at the first question of a step the run goes
    back to the step before, which asks its questions again."""
    blocks = prep_screen._blocks()
    _PREP_BOARD.clear()
    prep_dir = out_root
    readiness_root = durable_out_root.parent / OUT_DIRNAME
    metadata_dir = readiness_root / "metadata"
    docreview_dir = readiness_root / "docreview"
    output_roots = ((durable_out_root, out_root)
                    if durable_out_root != out_root else None)
    profile_options = ({"fresh_workbook": True}
                       if getattr(args, "fresh_workbook", False) else {})
    args.labels_consent = False
    if not (getattr(args, "chat_only", False) and prep_screen.pilot_mode()):
        # The pilot printed the warnings and the instruction before it
        # started a --chat-only child, so the agent opens with no text of
        # this command.
        view.title()

    if getattr(args, "chat_only", False):
        old_place = old_place_sentence(durable_out_root, prep_dir)
        if old_place:
            view.notice(old_place)
        if detect_model_backend() is None:
            view.no_connection()
            return 1
        if not settle_sign_in(args, "wb_gateway", view=view):
            return 1
        return subprocess.run(build_chat_command(
            metadata_dir, docreview_dir, survey, args.provider,
            prep_dir=prep_dir)).returncode

    if getattr(args, "profiles_only", False):
        prep_dir.mkdir(parents=True, exist_ok=True)
        stata_dir = _find_stata_dir(survey)
        count = len(sorted(stata_dir.glob("*.dta"))) if stata_dir else 0
        view.open("PROFILE", view.count(count, "dataset") + " to profile")
        profile = build_the_profiles(survey, out_root, durable_out_root,
                                     **profile_options, view=view,
                                     datasets=count)
        _retire_questionnaire_proposal_for_new_profile(profile, prep_dir)
        failed = any(mark == "FAIL" for mark, _, _, _ in _PREP_BOARD)
        view.blank()
        view.screen.emit(view.c("dim", "  details  "
                                + blocks.details_path(durable_out_root)))
        return 1 if failed else 0

    # The new order (2026-11-15): doc prep and the data check come first,
    # and one typed yes starts the model steps of data prep. --no-stages
    # keeps the readiness gate of release 25 for one release. A caller
    # that names no no_stages is a caller of release 25, so it gets the
    # old order.
    staged = getattr(args, "no_stages", True) is False
    if staged:
        for text in NEW_ORDER_LINES:
            view.notice(text, "dim")
    backend = detect_model_backend()
    if backend is None:
        view.no_connection()
    stages = None
    keyboard = True
    if staged:
        keyboard = bool(gateway_sign_in.has_keyboard())
        if not keyboard:
            # No person can answer, so each question reads the end of
            # input. A pipe that holds text is no answer either.
            view.no_keyboard()
        prep_dir.mkdir(parents=True, exist_ok=True)
        log = _prep_log(prep_dir, survey)
        view.attach_log(log)
        if backend is not None and not settle_sign_in(args, backend,
                                                      view=view):
            return 1
        stages = run_the_stages(args, survey, readiness_root, metadata_dir,
                                docreview_dir, view=view, backend=backend,
                                keyboard=keyboard)
        readiness = stages.readiness
    else:
        # The courtesy check: a recorded state that is not clean makes both
        # checks run again first, so the rule decides on fresh records.
        courtesy = run_courtesy_check(args, survey, metadata_dir,
                                      docreview_dir, view)
        # Added (2026-10-09, ReadMe writer): a missing ReadMe can be
        # written here, and the doc check then runs again before the rule
        # decides.
        wrote = offer_readme_at_gate(args, survey, metadata_dir,
                                     docreview_dir, view)
        readiness = decide_readiness(metadata_dir, survey)
        view.readiness(readiness, forced=bool(args.force),
                       recheck=(getattr(courtesy, "lines", []) or [])
                       + wrote)
        if not readiness.ready and not args.force:
            return 1
        if readiness.waivers_used:
            view.dim(readiness.waiver_line())
        prep_dir.mkdir(parents=True, exist_ok=True)
        log = _prep_log(prep_dir, survey)
        view.attach_log(log)
        if log is not None and not readiness.ready and args.force:
            # CHANGED (2026-10-02, screens build, option F4): the prep log
            # records --force with the reasons it went past.
            log.record("force", actor="flag", how="--force was given",
                       reasons=list(readiness.reasons))
        if backend is not None and not settle_sign_in(args, backend,
                                                      view=view):
            return 1

    stata_dir = _find_stata_dir(survey)
    datasets = sorted(stata_dir.glob("*.dta")) if stata_dir else []
    not_run: list[tuple[str, str]] = []
    if not datasets and staged:
        # FORMATS left no .dta, so data prep has nothing to read.
        for label in ("PROFILE", "LABELS", "DATASETS", "KEYS", "ASSEMBLY"):
            view.not_run(label, "There is no .dta in Data/Stata.")
        return max(_pilot_end(args, view, survey, durable_out_root, backend,
                              metadata_dir, docreview_dir, prep_dir,
                              stages=stages, keyboard=keyboard), 1)
    if not datasets:
        view.open("PROFILE", view.b.state_text(blocks.BLOCKED))
        view.stop(["The survey has no .dta file in its Data/Stata folder, "
                   "so the run cannot prepare the data.",
                   "Put the .dta files in Data/Stata, or convert the data "
                   "with harmonization-readiness."])
        for label in ("LABELS", "DATASETS", "KEYS", "ASSEMBLY"):
            view.not_run(label, "There is no .dta in Data/Stata.")
        return max(_pilot_end(args, view, survey, durable_out_root, backend,
                              metadata_dir, docreview_dir, prep_dir), 1)
    if backend is None:
        not_run.append(("model steps", "no model connection"))

    # The steps, each a region of the back feature. A step that printed a
    # question keeps the number of its questions, so back at the first
    # question of a step goes to the nearest step before that asked one.
    held: dict[str, Any] = {"profiled": False, "profile": None,
                            "classification": None, "proposed": None,
                            "classify": True, "assemble": True,
                            "boxed": False, "how": ""}

    def profile_step() -> None:
        held.update(profiled=False, profile=None)
        profiled, why = _pilot_profile_decision(args, view, len(datasets))
        _record_answer(log, prep_screen.PROFILE_QUESTION, profiled, why)
        if not profiled:
            if why in ("skipped", "not confirmed", NO_KEYBOARD):
                view.declined(why, "The run goes on without the workbook.")
            classifies = (getattr(args, "classify_live", None) is not False
                          and backend is not None)
            if classifies:
                listed = run_label_gate(datasets)
                if listed.get("error"):
                    view.gate_error(listed["error"])
                    board_row("FAIL", "missing labels", "could not run: "
                              + listed["error"].split(":")[0])
                else:
                    for gone in listed["unreadable"]:
                        view.gate_unreadable(gone["file"], gone["error"])
                    if not listed["unlabelled"]:
                        view.gate_passed(len(listed["datasets"]))
                        board_row("ok", "missing labels",
                                  f"{len(listed['datasets'])} dataset(s); "
                                  "every variable has a label")
                    else:
                        added, how = _pilot_labels_decision(args, view,
                                                            listed)
                        _record_answer(log, LABELS_QUESTION, added, how)
                        if added:
                            profiled, why = True, "confirmed at the label question"
                        else:
                            view.declined(how, LABELS_NO)
                            board_row("skip", "missing labels",
                                      f"{listed['total']} variable(s) have no "
                                      "label; no labels added")
            if not profiled:
                board_row("skip", "variable and categories profile", why, "")
                board_row("skip", "labels", "--no-labels was given"
                          if args.labels_live is False
                          else "the labels run only after the profile", "")
        held["profiled"] = profiled
        if profiled:
            held["profile"] = build_the_profiles(
                survey, out_root, durable_out_root, **profile_options,
                view=view, datasets=len(datasets))

    def labels_step() -> None:
        if not held["profiled"]:
            return
        if _retire_questionnaire_proposal_for_new_profile(held["profile"],
                                                          prep_dir):
            check_and_propose_labels(args, survey, prep_dir, backend,
                                     held["profile"], output_roots,
                                     view=view)

    def classify_step() -> None:
        held["proposed"] = (proposed_label_map(prep_dir)
                            if held["profiled"] else None)
        held.update(classification=None, classify=True, assemble=True,
                    boxed=False)
        if staged:
            answer = data_prep_answer(args, view, backend, len(datasets))
            held.update(answer)
            if answer["boxed"] and not answer["classify"]:
                # No yes, so no model call starts and each saved result
                # of an earlier run stays as it is.
                kept_or_item(view, durable_out_root, answer["how"])
                return
        held["classification"] = classify_the_datasets(
            survey, stata_dir, prep_dir, backend, args,
            proposed=held["proposed"], categories=held["profiled"],
            view=view, notice=not held["boxed"])

    def assemble_step() -> None:
        declined = staged and held["boxed"] and (
            not held["classify"]
            or (not held["assemble"]
                and getattr(args, "assemble_live", None) is None))
        if declined:
            if held["classify"]:
                # The classification ran again, so the plan of an earlier
                # run does not match it. assemble_the_datasets removes the
                # old plan and the old dataset, and it asks nothing.
                assemble_the_datasets(survey, stata_dir, prep_dir, backend,
                                      args, held["classification"],
                                      blocked=prep_screen.NEEDS_DATA_YES,
                                      view=view)
            for label in ("KEYS", "ASSEMBLY"):
                view.not_run(label, prep_screen.NEEDS_DATA_YES)
            return
        assemble_the_datasets(survey, stata_dir, prep_dir, backend, args,
                              held["classification"],
                              proposed=held["proposed"], view=view)

    steps = [("profile", profile_step, ("PROFILE",)),
             ("labels", labels_step, ("LABELS",)),
             ("classify", classify_step, ("DATASETS",)),
             ("assemble", assemble_step, ("KEYS", "ASSEMBLY"))]
    asked = [0] * len(steps)
    marks: list[tuple[int, int, int, int, int]] = [(0, 0, 0, 0, 0)] * len(steps)
    index = 0
    while index < len(steps):
        name, run, labels = steps[index]
        marks[index] = (len(_PREP_BOARD), len(view.items), len(view.stops),
                        len(view.shown), len(not_run))
        view.asked = 0
        try:
            run()
        except blocks.Back:
            here = view.asked
            target = index
            if here <= 1:
                # Back at the first question of this step: the nearest
                # step before it that asked a question.
                target = next((j for j in range(index - 1, -1, -1)
                               if asked[j]), index)
                if target == index:
                    view.dim("Back cannot go before this question.")
            if target != index or here > 1:
                view.b.blank()
                view.b.undone(f"back to {_STEP_WORDS[steps[target][0]]}")
            board, items, stops, shown, gone = marks[target]
            del _PREP_BOARD[board:]
            del view.items[items:]
            del view.stops[stops:]
            del view.shown[shown:]
            del not_run[gone:]
            for later in range(target, len(steps)):
                asked[later] = 0
            index = target
            continue
        asked[index] = view.asked
        _blocks_not_run(view, labels, marks[index][0],
                        "It did not run.", not_run)
        index += 1

    failed = {row[1] for row in _PREP_BOARD if row[0] == "FAIL"}
    status = 1 if failed else 0
    ended = _pilot_end(args, view, survey, durable_out_root, backend,
                       metadata_dir, docreview_dir, prep_dir,
                       not_run=_not_run_items(
                           not_run, command=("harmonization-prep" if staged
                                             else "harmonization-readiness")),
                       stages=stages, keyboard=keyboard)
    if log is not None:
        try:
            written = sorted(
                str(path.relative_to(prep_dir)) for path in prep_dir.rglob("*")
                if path.is_file() and path.stat().st_mtime >= _RUN_STARTED - 2
                and not path.name.startswith("prep_log."))
            log.record("files_written", files=written[:200],
                       count=len(written))
        except OSError:
            pass
    return status or ended


def _not_run_items(not_run: list[tuple[str, str]], *,
                   command: str = "harmonization-readiness"
                   ) -> list[tuple[str, str]]:
    """The open items of the steps that did not run.

    A step with no model connection joins the one "model steps" item. A
    step whose reason is "It needs the ..." is the consequence of an
    earlier step that did not run, so it adds no item of its own when an
    earlier item already stands. ``command`` is the command whose
    --configure sets the model connection."""
    items: list[tuple[str, str]] = []
    def no_model(area: str, reason: str) -> bool:
        return (area == "model steps"
                or "no model connection" in reason.casefold())

    model = [area for area, reason in not_run if no_model(area, reason)]
    for area, reason in not_run:
        if no_model(area, reason):
            continue
        if reason.startswith("It needs the") and (items or model):
            continue
        step = _STEP_NAMES.get(area, area.capitalize())
        items.append((area, f"{step} did not run. {reason}"))
    if model:
        items.insert(0, ("model steps", f"Run {command} --configure, then "
                         "run harmonization-prep again."))
    return items


# The name of each step, for the item of a step that did not run.
_STEP_NAMES = {"profile": "The profile workbook", "labels": "The labels",
               "datasets": "The dataset classification",
               "keys": "The search for the unique IDs",
               "assembly": "The assembly"}
# The words of each step, for the line that back prints.
_STEP_WORDS = {"profile": "the profile workbook", "labels": "the labels",
               "classify": "the dataset classification",
               "assemble": "the unique ID and the assembly"}
# The start of this process, for the files that a run wrote.
_RUN_STARTED = time.time()


def run_courtesy_check(args: argparse.Namespace, survey: Path,
                       metadata_dir: Path, docreview_dir: Path,
                       view=None) -> fresh_checks.Courtesy:
    """The courtesy check at the readiness gate (fresh_checks).

    The owner, 2026-10-02: "whne harmonization-prep runs, it should do a
    courtesy data and doc check, only if BLOCKED/Review". When the last
    recorded state of a check is not clean, data-check and the doc check
    run again, so the rule decides on fresh records. A paid doc check
    asks first, and the sign-in question comes after the yes. Nothing
    runs when both records are clean or a record is missing. The lines
    go on the screen, through the pilot view when there is one.
    """
    backend = detect_model_backend()
    confirm, panel, say = _doc_rerun_io(view)
    result = fresh_checks.courtesy_check(
        survey, metadata_dir, docreview_dir, confirm=confirm, panel=panel,
        may_ask=backend is not None, why_not_ask="no model route is set",
        before_paid=lambda: settle_sign_in(args, backend))
    for line in result.lines:
        say(line)
    return result


def _doc_rerun_io(view=None) -> tuple[Any, Any, Any]:
    """(confirm, panel, say) of a doc check that runs again at the gate.

    CHANGED (2026-10-09, ReadMe writer): taken out of run_courtesy_check,
    so the run after a written ReadMe asks in the same way."""
    if view is not None:
        # CHANGED (2026-10-02, screens build): the question of a paid doc
        # check prints in a READINESS block, and the lines of the result
        # go to the READINESS block of the rule (PilotView.readiness).
        def confirm(prompt: str) -> str:  # noqa: ARG001
            return view.ask(prep_screen.BILLABLE_PROMPT, back=False,
                            why_not="it is the first question") or ""

        def panel(title: str, lines: list[str]) -> None:  # noqa: ARG001
            view.open("READINESS", "the doc check runs again")
            view.question("Run the doc check again? It is billable, and "
                          "back cannot undo it.",
                          [line.strip() for line in lines[1:]
                           if line.strip()
                           and not line.startswith("Yes, y or yeah")])

        def say(text: str) -> None:  # noqa: ARG001
            return None
    else:
        confirm, panel = ui.ask, None

        def say(text: str) -> None:
            ui.styled(text, "dim")
    return confirm, panel, say


class _PrepReadmeIO:
    """The questions of the ReadMe writer at the gate of prep: the
    READINESS block of the vertical screen, or the long screen."""

    def __init__(self, view=None) -> None:
        self.view = view

    def line(self, text: str) -> None:
        if self.view is not None:
            self.view.line(text)
        else:
            print(f"   {text}" if text else "")

    def ask(self, prompt: str) -> str | None:
        if self.view is not None:
            return self.view.ask(prompt, back=False,
                                 why_not="the ReadMe questions do not go "
                                         "back")
        try:
            return str(ui.ask(f"   {prompt} "))
        except EOFError:
            return None

    def done(self, text: str) -> None:
        if self.view is not None:
            self.view.done(text)
        else:
            ui.styled(f"   ok: {text}", "green")

    def flag(self, text: str) -> None:
        if self.view is not None:
            self.view.flag(text)
        else:
            ui.styled(f"   {text}", "yellow")

    def dim(self, text: str) -> None:
        if self.view is not None:
            self.view.dim(text)
        else:
            ui.styled(f"   {text}", "dim")


def offer_readme_at_gate(args: argparse.Namespace, survey: Path,
                         metadata_dir: Path, docreview_dir: Path,
                         view=None) -> list[str]:
    """Offer to write a missing provenance ReadMe at the gate.

    Added (2026-10-09, ReadMe writer). The owner, 2026-10-09: "when there
    is a missing Readme, can you allow an agent to write it?". The offer
    comes when the last doc check is BLOCKED by a missing ReadMe and the
    file is still not in Doc/Technical. Code asks the questions of the doc
    check (doc_check.offer_readme); no model is called. After a write the
    doc check runs again (free from the answer cache), so the rule decides
    on a fresh record. Returns the lines for the screen, [] when nothing
    was written. A closed keyboard writes nothing.
    """
    import readiness_rule  # noqa: PLC0415
    import survey_tools  # noqa: PLC0415

    entry = readiness_rule.last_run(metadata_dir, "doc")
    if not entry or entry.get("state") != "BLOCKED":
        return []
    why = entry.get("why") or []
    if not any("readme missing" in str(item).casefold() for item in why):
        return []
    doc_dir = find_doc_dir(survey)
    doc_check = readiness_rule._load_doc_check()
    name = survey_tools.PROTECTED_FILENAME
    if doc_dir is None or doc_check is None \
            or (doc_dir / "Technical" / name).exists():
        return []
    io = _PrepReadmeIO(view)
    shown = f"Doc/Technical/{name}"
    if view is not None:
        view.open("READINESS", "the ReadMe is missing")
    io.line(f"No ReadMe. Write {name} and put it in Doc/Technical.")
    io.line("Nothing is filed until it is there.")
    try:
        log = runlog.RunLog(metadata_dir, "doc", doc_dir.parent.name)
    except Exception:  # noqa: BLE001 - a log never stops a run
        log = None
    if not doc_check.offer_readme(doc_dir, name, io, log):
        return []
    backend = detect_model_backend()
    confirm, panel, _ = _doc_rerun_io(view)
    doc = fresh_checks.rerun_doc_check(
        doc_dir=doc_dir, docs_dir=docreview_dir, metadata_dir=metadata_dir,
        survey_id=survey.name, who="harmonization-prep", confirm=confirm,
        panel=panel, may_ask=backend is not None,
        why_not_ask="no model route is set",
        before_paid=lambda: settle_sign_in(args, backend))
    return [f"The ReadMe is in {shown}. {doc.said}"]


def _run_steps(args: argparse.Namespace, survey: Path, out_root: Path,
               durable_out_root: Path, view=None) -> int:
    # A new run: a new run heading in the prep log.
    _LOGS.clear()
    if view is not None:
        # CHANGED (2026-10-02, screens build): the vertical screen has its
        # own order of steps (_run_blocks). The rest of this function is
        # the long form of GLD_SCREEN=long.
        return _run_blocks(args, survey, out_root, durable_out_root, view)
    run_started = time.perf_counter()
    _PREP_BOARD.clear()
    # prep_dir is where every prep output goes. The readiness folders are
    # read, for the gate and for the agent, and never written.
    prep_dir = out_root
    readiness_root = durable_out_root.parent / OUT_DIRNAME
    metadata_dir = readiness_root / "metadata"
    docreview_dir = readiness_root / "docreview"
    output_roots = ((durable_out_root, out_root)
                    if durable_out_root != out_root else None)

    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    if view is None:
        # Inside the pilot the part rule of the pilot stands in for the
        # header, and the reports path waits for the "part 1 done" block.
        ui.styled(f"harmonization prep · {survey.name} · {stamp}", "bold cyan")
        ui.styled(f"reports: {durable_out_root}", "dim", wrap=False)
    profile_options = ({"fresh_workbook": True}
                       if getattr(args, "fresh_workbook", False) else {})

    if getattr(args, "chat_only", False) and view is not None:
        # The pilot printed the warnings and the instruction before it
        # started this child (the mock, 4.1), so the agent opens with no
        # text of this command.
        old_place = old_place_sentence(durable_out_root, prep_dir)
        if old_place:
            view.flag(old_place)
        if detect_model_backend() is None:
            view.no_connection()
            return 1
        if not settle_sign_in(args, "wb_gateway"):
            return 1
        return subprocess.run(build_chat_command(
            metadata_dir, docreview_dir, survey, args.provider,
            prep_dir=prep_dir)).returncode

    if getattr(args, "chat_only", False):
        # A second visit to a survey the run already wrote reports for.
        # Nothing is checked, nothing is rebuilt and nothing is removed;
        # the agent reads what is on disk.
        print("\n=== harmonization-prep agent ===")
        old_place = old_place_sentence(durable_out_root, prep_dir)
        if old_place:
            # Said before anything else, and the old files stay.
            ui.styled("   " + old_place, "yellow")
        if detect_model_backend() is None:
            # Stopped before the agent starts: without the team name there
            # is no model route, and nothing is sent.
            print(f"   not opened: {NO_TEAM_SENTENCE}")
            return 1
        if not settle_sign_in(args, "wb_gateway"):
            return 1
        for line in prep_agent_lines(prep_dir):
            print("   " + line if line else "")
        print()
        return subprocess.run(build_chat_command(
            metadata_dir, docreview_dir, survey, args.provider,
            prep_dir=prep_dir)).returncode

    if getattr(args, "profiles_only", False):
        prep_dir.mkdir(parents=True, exist_ok=True)
        profile = build_the_profiles(
            survey, out_root, durable_out_root, **profile_options
        )
        _retire_questionnaire_proposal_for_new_profile(profile, prep_dir)
        ui.step("summary")
        print_board()
        failed = any(mark == "FAIL" for mark, _, _, _ in _PREP_BOARD)
        built = any(mark == "ok" for mark, _, _, _ in _PREP_BOARD)
        ending = ("Profile generation failed." if failed else
                  "Profile generation completed." if built else
                  "Profile generation skipped; no workbook was built.")
        ui.styled(f"\n{ending} Reports are under {durable_out_root}", wrap=False)
        return 1 if failed else 0

    # The courtesy check: a recorded state that is not clean makes both
    # checks run again first, so the rule decides on fresh records.
    run_courtesy_check(args, survey, metadata_dir, docreview_dir, view)
    # Added (2026-10-09, ReadMe writer): a missing ReadMe can be written
    # here, and the doc check then runs again before the rule decides.
    for line in offer_readme_at_gate(args, survey, metadata_dir,
                                     docreview_dir, view):
        ui.styled("   " + line, "dim")
    # The one readiness rule, computed again on every run. It writes
    # nothing, so a refused run leaves the Work folder as it was.
    readiness = decide_readiness(metadata_dir, survey)
    reason = "; ".join(readiness.reasons)
    if not readiness.ready and view is not None:
        view.readiness(readiness, forced=bool(args.force))
        if not args.force:
            return 1
    elif not readiness.ready and not args.force:
        print(f"not run: {reason}.")
        for step in readiness.next_steps:
            print(f"  - {step}")
        print(f"Run harmonization-readiness {survey} first, or pass --force "
              "to override.")
        return 1
    elif not readiness.ready and args.force:
        ui.styled(f"--force given, proceeding anyway: {reason}.", "yellow")
    elif readiness.waivers_used and view is not None:
        view.dim(readiness.waiver_line())
    elif readiness.waivers_used:
        ui.styled(readiness.waiver_line(), "dim")
    prep_dir.mkdir(parents=True, exist_ok=True)

    backend = detect_model_backend()
    if backend is None and view is not None:
        # The pilot checks the connection before its plan, so this is
        # rare. The stop block then names the cause.
        view.no_connection()
        view.stop([prep_screen.modules()[1].NO_CONNECTION])
    elif backend is None:
        ui.styled("No model backend, so the label proposals, the dataset "
                  "classification, the assembly and the agent will be "
                  "skipped.", "yellow")
        ui.styled(NO_TEAM_SENTENCE, "dim")
    # The sign-in question, once per launch and before any model step.
    # The readiness gate above reads logs only.
    if not settle_sign_in(args, backend):
        return 1

    stata_dir = _find_stata_dir(survey)
    datasets = sorted(stata_dir.glob("*.dta")) if stata_dir else []
    log = _prep_log(prep_dir, survey)
    if view is not None and not datasets:
        # With no dataset, every step skips. The pilot's stop block
        # names this cause, not a no to the classification.
        said = ("The survey has no .dta file in its Data/Stata folder, so "
                "the run cannot prepare the data.")
        view.flag(said)
        view.stop([said, "Put the .dta files in Data/Stata, or convert the "
                         "data with harmonization-readiness."])

    # -- the one question: the profile and the labels -----------------------
    profiled = False
    why = "no .dta in Data/Stata yet"
    if datasets and view is not None:
        # The pilot's first question: the free workbook alone. The label
        # proposals ask their own yes after the label check (the mock,
        # 4.1).
        profiled, why = _pilot_profile_decision(args, view, len(datasets))
        _record_answer(log, prep_screen.PROFILE_QUESTION, profiled, why)
    elif datasets:
        ui.step("the profile question")
        profiled, why = profile_decision(args)
        _record_answer(log, PROFILE_QUESTION, profiled, why)
        if not profiled:
            print("   The profile and the labels are skipped.")
    skipped_rows: list[tuple] = []
    if not profiled:
        # Said where the question was answered. The label question can
        # still run the profile, and then these two rows go.
        skipped_rows = [
            ("skip", "variable and categories profile", why, ""),
            ("skip", "labels", "--no-labels was given"
             if args.labels_live is False
             else "the labels run only after the profile", "")]
        _PREP_BOARD.extend(skipped_rows)

    # -- the label question, when the profile did not run -------------------
    # The owner, 2026-10-02: "don't make labels mandatory in the data label
    # proposal stage, it should list down, these are the variables without
    # a label, truncated only until 15... do you want to add labels? It
    # should ask that". The list and the question stop nothing: a no, or no
    # person at the keyboard, goes on to the classification.
    classifies = (getattr(args, "classify_live", None) is not False
                  and backend is not None and bool(datasets))
    if not profiled and classifies:
        if view is None:
            ui.step("missing labels")
        listed = run_label_gate(datasets)
        if listed.get("error"):
            if view is not None:
                view.gate_error(listed["error"])
            else:
                print(f"   the label list could not run: {listed['error']}")
            board_row("FAIL", "missing labels", "could not run: "
                      + listed["error"].split(":")[0])
        else:
            for gone in listed["unreadable"]:
                if view is not None:
                    view.gate_unreadable(gone["file"], gone["error"])
                else:
                    print(f"   {gone['file']}: the labels could not be read "
                          f"({gone['error']}).")
            counted = len(listed["datasets"])
            if not listed["unlabelled"]:
                if view is not None:
                    view.gate_passed(counted)
                else:
                    print(f"   {counted} dataset(s) carry their variable labels. "
                          "The classification reads them.")
                board_row("ok", "missing labels",
                          f"{counted} dataset(s); every variable has a label")
            else:
                if view is not None:
                    added, labels_how = _pilot_labels_decision(args, view,
                                                               listed)
                else:
                    print(f"   {LABELS_HEAD}")
                    for line in listed["lines"]:
                        print(f"     {line}")
                    print(f"   {LABELS_OPTIONAL}")
                    added, labels_how = labels_decision(args)
                _record_answer(log, LABELS_QUESTION, added, labels_how)
                share = (f"{listed['total']} variable(s) in "
                         f"{len(listed['unlabelled'])} of {counted} "
                         "dataset(s) have no label")
                if added:
                    for row in skipped_rows:
                        _PREP_BOARD.remove(row)
                    board_row("ok", "missing labels",
                              f"{share}; labels were requested")
                    profiled, why = True, "confirmed at the label question"
                else:
                    if view is not None:
                        view.dim(LABELS_NO, 4)
                    else:
                        print(f"   {LABELS_NO}")
                    board_row("skip", "missing labels",
                              f"{share}; no labels added"
                              + ("" if labels_how == "not confirmed"
                                 else f" ({labels_how})"))

    if profiled:
        profile = build_the_profiles(survey, out_root, durable_out_root,
                                     **profile_options, view=view,
                                     datasets=len(datasets))
        if _retire_questionnaire_proposal_for_new_profile(profile, prep_dir):
            check_and_propose_labels(args, survey, prep_dir, backend, profile,
                                     output_roots, view=view)

    # -- dataset classification (billable) ----------------------------------
    proposed = proposed_label_map(prep_dir) if profiled else None
    classification = classify_the_datasets(
        survey, stata_dir, prep_dir, backend, args,
        proposed=proposed, categories=profiled, view=view)

    # -- assembly: the keys, the plan, the run (billable) -------------------
    assemble_the_datasets(survey, stata_dir, prep_dir, backend, args,
                          classification, proposed=proposed, view=view)

    failed = {row[1] for row in _PREP_BOARD if row[0] == "FAIL"}
    review = sum(row[0] == "review" for row in _PREP_BOARD)
    skipped = sum(row[0] == "skip" for row in _PREP_BOARD)
    status = 1 if failed else 0
    if view is not None:
        # The "part 1 done" block prints also after a step that the
        # sections do not need failed: its line is above.
        ended = _pilot_end(args, view, survey, durable_out_root, backend,
                           metadata_dir, docreview_dir, prep_dir)
        return status or ended
    ui.step("summary")
    print_board()
    if failed:
        ending = (f"Preparation finished with {len(failed)} failed step(s): "
                  + ", ".join(sorted(failed)) + ".")
    else:
        ending = "Preparation checks completed."
    ui.styled(f"\n{ending} {review} step(s) need review; {skipped} skipped. "
              f"Reports are under {durable_out_root}", wrap=False)
    if args.no_chat:
        return status
    print("\n=== harmonization-prep agent ===")
    if backend is None:
        print(f"   not opened: {NO_TEAM_SENTENCE}")
        return status
    for line in prep_agent_lines(prep_dir):
        print("   " + line if line else "")
    print()
    chat_code = subprocess.run(build_chat_command(
        metadata_dir, docreview_dir, survey, args.provider,
        prep_dir=prep_dir)).returncode
    return status or chat_code


if __name__ == "__main__":
    if prep_screen.pilot_mode():
        # Inside the pilot a Ctrl-C ends the child with exit code 130 and
        # no traceback. The pilot prints the stop block.
        raise SystemExit(prep_screen.modules()[1].guarded(main))
    raise SystemExit(main())
