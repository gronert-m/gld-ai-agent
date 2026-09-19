#!/usr/bin/env python3
r"""The label, classification and assembly work for one survey.

    harmonization-prep <survey folder>

A SEPARATE command from harmonization-readiness, run independently and by
hand once that one has come out clear. Readiness answers one question,
whether the survey's data and documents are in order; a label gap is not
an answer to that question, and mixing the two meant a survey with perfect
data and documents still read as unfinished because forty variables had no
label.

So this command does not run inside readiness, and it does not re-run
readiness either. It reads readiness's OWN LOGS, data_log.jsonl and
doc_log.jsonl in the survey's Work/harmonization-readiness/metadata, for the last
recorded state of data-check and doc-review. Both must be clean, or it
refuses and says which one is not, because there is no point checking
the labels of a dataset that is still going to be converted, or labelling
a survey whose documents nobody has filed. Pass --force to override.

The steps, in order:

  1. The readiness gate reads the two logs and stops a run that is early.
  2. The label check counts the variables and the categories that carry a
     label and the ones that do not. It reads the datasets itself.
  3. A billable model call proposes VARIABLE labels from the survey's own
     documents. It asks first. Category labels are never proposed.
  4. A billable model call says what each dataset is. It asks first. The
     code, not the model, marks one dataset the master.
  5. A bounded agent session finds the unique ID key of each dataset. It
     asks first. The code then builds the assembly plan and writes
     assembly.do. Python plans; Stata merges. After a typed yes Stata
     runs assembly.do as a check run and the log gives the _merge counts
     of each merge. You type what each merge keeps, and after one more
     typed yes Stata runs the final assembly.do and saves the assembled
     dataset in the survey's durable Work folder. Python saves no dataset.
  6. The board prints what each step found.
  7. The harmonization-prep agent opens over everything this command
     wrote. It reads the two tables, measures keys for free, and can
     change the plan, set a keep rule, refresh assembly.do and run it in
     Stata, each behind a typed yes. Its variable_profile tool gives the
     variable profile of one dataset on demand, and its
     apply_label_proposals tool writes the accepted variable labels into
     Work/harmonization-prep/labels/variable_labels.do after a typed
     yes. Pass --chat-only to open it again later on a survey that
     already has the reports, without running a single step.

This command builds no variable profile workbook and writes no label into
one. The owner removed that step on 2026-09-18: no agent read the
workbook, and the agent's tools give the same numbers on demand.

ONE FOLDER FOR PREP. Every file this command and its agent write goes
into the survey's durable Work/harmonization-prep folder (prep_paths.py):
the reports, assembly.do, the prep log, the Stata logs and scratch, the
assembled dataset in assembly/ and the label do-file in labels/. The
readiness outputs stay in Work/harmonization-readiness, and this command
only reads them there, for the gate. Until 2026-09-19 prep wrote into
Work/harmonization-readiness/metadata. It never moves or deletes a file
there, and --chat-only says so when a survey has prep outputs only there.

On Windows a survey path can pass 260 characters, so the prep folder gets
a temporary drive alias (short_paths.py) for Python's own reads and writes
during the run. The alias is never shown and never written into a file:
every path on the screen and in every file names the durable folder.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
sys.path.insert(0, str(HERE))

import runlog  # noqa: E402
import ui  # noqa: E402
from label_summary import LabelSummary  # noqa: E402
from prep_paths import PREP_DIRNAME, old_place_sentence  # noqa: E402
from short_paths import (  # noqa: E402
    ShortPathError, durable_screen, durable_text, short_output_path, shown_as,
)
from survey_paths import survey_folder_of  # noqa: E402
from survey_tools import PREVIEW_COLS, PREVIEW_ROWS  # noqa: E402
from wb_auth import NO_TEAM_SENTENCE  # noqa: E402
from run_readiness import (  # noqa: E402
    OUT_DIRNAME, ask_to, detect_model_backend,
    ensure_dependencies, find_work_folder, format_elapsed,
    model_steps_plan, step_consent,
)

# The clean top-line state each check logs on a run entry. Different words,
# because the two screens grew their own vocabulary before this command
# needed to compare them: data-check says OK, doc-review says PROCEED.
CLEAN_STATE = {"data": "OK", "doc": "PROCEED"}
CHECK_NAME = {"data": "Data check", "doc": "Doc check"}

# Prep runs independently of readiness, including when main is called twice
# in one process. Only this run's outcomes may decide its exit status.
_PREP_BOARD: list[tuple[str, str, str, str]] = []


def board_row(mark: str, step: str, finding: str, elapsed: str = "") -> None:
    _PREP_BOARD.append((mark, step, finding, elapsed))


def print_board() -> None:
    if _PREP_BOARD:
        ui.step_table(_PREP_BOARD)


def last_check_state(metadata_dir: Path, which: str) -> str | None:
    """The state of the most recent recorded run of a check, or None.

    None means "never recorded", not "found and it was bad": the two read
    differently in the gate's message, and conflating them would tell a
    person who has never run readiness that it failed.
    """
    history = runlog.History(metadata_dir, which)
    matches = [e for e in history.runs() if e.get("check") == CHECK_NAME[which]]
    return matches[-1].get("state") if matches else None


def readiness_gate(data_state: str | None, doc_state: str | None) -> str:
    """Why prep should not proceed, or "" when both checks are clean.

    Pulled out as a pure function so the rule ("both must be clean") is
    testable without a survey, a log file, or a terminal.
    """
    problems = []
    if data_state != CLEAN_STATE["data"]:
        problems.append(f"data-check's last recorded run was "
                        f"{data_state or 'never run'}, not clean")
    if doc_state != CLEAN_STATE["doc"]:
        problems.append(f"doc-review's last recorded run was "
                        f"{doc_state or 'never run'}, not clean")
    return "; ".join(problems)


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

    The same contract as model_steps_plan in run_readiness: the action is
    "skip", "ask" or "run", where "run" means the flag was given by hand
    and that is already the consent. ``lines`` is said once, in full, and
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
        "characters, and what it holds. ONE call for the whole survey.",
        "",
        "The metadata only: file names, row counts, variable names and "
        "labels, and how many categories each categorical variable has. "
        "No data value is sent.",
        "",
        "The answer is kept. The same survey, unchanged, costs nothing "
        "on the next run.",
        "",
        "One call is the question. A reply the schema refuses costs a "
        "repair call, and a call that fails on the way is sent again. "
        "The worst case is six sends for this one question.",
    ]
    return ("run" if explicit else "ask"), lines, ""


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
    finding = (f"{len(result.get('rows', []))} dataset(s), master "
               f"{result.get('master')}{free}")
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
                          args: argparse.Namespace) -> dict | None:
    """Name every dataset, mark one master, and print the table.

    The model says what each dataset IS. The master is chosen by a rule
    in the code, so two runs on one survey give the same answer.

    Returns the classification result, or None when the step did not
    produce one. The assembly step needs the master this step chose.
    """
    # The table from an earlier run goes first, on every path. A report
    # left on disk reads as today's table, and it can name datasets this
    # survey no longer holds.
    try:
        _remove_current_outputs(prep_dir, CLASSIFICATION_OUTPUTS)
    except OSError as exc:
        name = Path(getattr(exc, "filename", "") or "").name
        print(f"   The classification table from an earlier run could not "
              f"be removed: {type(exc).__name__} on {name or 'it'}.")

    classify_live = getattr(args, "classify_live", None)
    enabled = classify_live is not False
    explicit = classify_live is True
    module = classification_module()
    datasets = sorted(stata_dir.glob("*.dta")) if stata_dir else []
    if module is None:
        ui.step("dataset classification")
        print("   skipped: the module could not be imported.")
        board_row("FAIL" if explicit else "skip", "dataset classification",
                  "module could not be imported")
        return None
    action, lines, short = classification_plan(
        enabled=enabled, explicit=explicit, backend=backend,
        datasets=len(datasets))
    approved = step_consent(action, lines, "dataset classification")
    if not approved:
        board_row("FAIL" if explicit and backend is None else "skip",
                  "dataset classification", short or "not confirmed")
        return None

    started = time.perf_counter()
    try:
        adapter = module.build_adapter(backend)
    except Exception as exc:  # noqa: BLE001 - a broken backend is one row
        print(f"   dataset classification FAILED to start: "
              f"{type(exc).__name__}: {exc}")
        board_row("FAIL", "dataset classification",
                  f"could not start: {type(exc).__name__}")
        return None
    try:
        result = module.run(survey, stata_dir, prep_dir, adapter)
    except Exception as exc:  # noqa: BLE001 - reported, never a crash
        print(f"   dataset classification FAILED: {type(exc).__name__}: {exc}")
        board_row("FAIL", "dataset classification",
                  f"failed: {type(exc).__name__}")
        return None
    if result.get("status") == "classified":
        module.render(result, ui)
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
                  max_requests: int = 40, max_measurements: int = 120,
                  deadline_seconds: int = 600,
                  rounds_per_turn: int = 24) -> tuple[str, list[str], str]:
    """What the assembly step should do, and what to say first.

    The same contract as classification_plan: the action is "skip", "ask"
    or "run", where "run" means the flag was given by hand and that is
    already the consent.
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
    lines = [
        f"This step sends data to {backend} and the calls are BILLABLE.", "",
        f"  1. One bounded agent session finds the unique ID key of each of "
        f"the {datasets} dataset(s). It proposes a key, the code measures "
        "it, and it reads back counts.",
        "",
        "Column names, column labels and counts only. No data value is "
        "sent, and the agent has no tool that returns one.",
        "",
        f"The caps: at most {max_requests} model requests, at most "
        f"{max_measurements} key measurements, and a time limit of "
        f"{deadline_seconds} seconds. The session stops as soon as every "
        "dataset has a key.",
        "",
        f"The worst case is {max_requests + rounds_per_turn} sends. The "
        f"request cap is read before each turn, and the turn that crosses "
        f"it can still run up to {rounds_per_turn} tool rounds before it "
        "ends. This loop sends every request once: it makes no repair call "
        "and no transport retry, so nothing multiplies that number.",
        "",
        "The plan itself is built in code from the classification and the "
        "keys. Then Stata runs assembly.do, and each Stata run asks again. "
        "Those questions spend nothing.",
    ]
    return ("run" if explicit else "ask"), lines, ""


def uniqueness_row(result: dict) -> tuple[str, str]:
    """The board row for the key findings shown before assembly."""
    keys = result.get("keys") or []
    confirmed = sum(bool(record.get("unique")) for record in keys)
    duplicates = sum(int(record.get("duplicates") or 0) for record in keys)
    finding = (f"{len(keys)} dataset(s); {confirmed} unique ID(s) confirmed; "
               f"{duplicates} duplicate case(s)")
    return ("ok" if keys and confirmed == len(keys) and duplicates == 0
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
    finding = f"{steps} step(s), master {result.get('master')}"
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
                          classification: dict | None) -> None:
    """Find the keys, build the plan, write the do-file, and run it in Stata.

    ``prep_dir`` is the prep folder, Work/harmonization-prep, and it
    may sit on the short drive alias. Stata saves the assembled dataset in
    the durable Work/harmonization-prep/assembly, found from the survey
    folder, never on the alias.
    """
    try:
        _remove_current_outputs(prep_dir, ASSEMBLY_OUTPUTS)
    except OSError as exc:
        name = Path(getattr(exc, "filename", "") or "").name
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
        ui.step("uniqueness")
        print("   skipped: the module could not be imported.")
        board_row("FAIL" if explicit else "skip", "uniqueness",
                  "module could not be imported")
        return
    save_dir = module.stata_run.durable_save_dir(survey)
    try:
        # The dataset of an earlier run reads as today's, so it goes with
        # the plan it was made from.
        (save_dir / module.DATA_NAME).unlink(missing_ok=True)
    except OSError as exc:
        print(f"   The assembled dataset of an earlier run could not be "
              f"removed: {type(exc).__name__}.")
    caps = module.key_agent
    action, lines, short = assembly_plan(
        enabled=enabled, explicit=explicit, backend=backend,
        datasets=len(datasets), classified=classified,
        max_requests=caps.MAX_REQUESTS,
        max_measurements=caps.MAX_MEASUREMENTS,
        deadline_seconds=int(caps.DEADLINE_SECONDS),
        rounds_per_turn=caps.MAX_TOOL_ROUNDS_PER_TURN)
    approved = step_consent(action, lines, "uniqueness")
    if not approved:
        board_row("FAIL" if explicit and backend is None else "skip",
                  "uniqueness", short or "not confirmed")
        return

    started = time.perf_counter()
    session = None
    try:
        reader = module.key_tools.DatasetReader(stata_dir)
        names = reader.names()
        session = module.key_agent.KeySession(reader, names)
        # "company" is the chat's name for the World Bank gateway, the
        # only model route.
        runner = module.key_agent.build_runner(
            "company", module.key_agent.TOOL_SCHEMAS, session.dispatch)
    except Exception as exc:  # noqa: BLE001 - a broken backend is one row
        print(f"   assembly FAILED to start: {type(exc).__name__}: {exc}")
        board_row("FAIL", "assembly", f"could not start: {type(exc).__name__}")
        return

    def confirm(question_lines: list[str]) -> bool:
        return ask_to("run assembly.do in Stata", question_lines,
                      "run assembly.do in Stata")

    def ask(prompt: str) -> str:
        try:
            return ui.ask(prompt)
        except EOFError:
            # A scheduled run has no keyboard, and silence is no answer.
            return ""

    exe = module.stata_run.stata_exec.find_stata_exe()
    stata = (module.stata_run.GuardedStata(survey, exe, stata_dir=stata_dir)
             if exe else None)
    try:
        result = module.run(survey.name, stata_dir, prep_dir,
                            classification, runner, confirm=confirm,
                            ask=ask, stata=stata, save_dir=save_dir,
                            reader=reader, session=session,
                            survey_root=survey, ui=ui)
    except Exception as exc:  # noqa: BLE001 - reported, never a crash
        print(f"   assembly FAILED: {type(exc).__name__}: {exc}")
        board_row("FAIL", "assembly", f"failed: {type(exc).__name__}")
        return
    module.render(result, ui)
    unique_mark, unique_finding = uniqueness_row(result)
    board_row(unique_mark, "uniqueness", unique_finding)
    for error in result.get("errors") or []:
        print(f"   {error}")
    if stata is None and result.get("steps"):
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
        "    of a column that match no code list.",
        "  - profile_dataset and compare_datasets send a column's",
        "    smallest, largest, mean and median.",
        "  - variable_profile sends what the old profile workbook held:",
        "    each variable's mean, smallest and largest value, and the",
        "    codes of each categorical variable with their counts.",
        "  - read_document sends a .csv, .tsv or .txt file as it is and",
        "    search_document sends the text around each match, so they",
        "    send the rows of such a dataset. read_document also sends the",
        "    rows of an .asc file. inspect_file sends the first bytes of a",
        "    text file or a document outside a Data folder.",
        "  - The tools that read the reports send what the reports hold.",
        "    dataset_profiles.json holds each column's smallest, largest,",
        "    mean and median, and the variable_completeness reports hold",
        "    the distinct values of the categorical columns.",
        "  The agent picks its tools itself. Ask a question that needs",
        "  values only when you want the values to leave this laptop.",
        "",
        "  It can act: change a key, change the order, drop a dataset from",
        "  the plan or put one back, set what a merge keeps, refresh",
        "  assembly.do, and run assembly.do in Stata. Stata does every merge",
        "  and saves the assembled dataset; Python saves no dataset.",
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
        "Type exit in the agent when you are done.",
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
    return command


def _remove_current_outputs(prep_dir: Path, names) -> None:
    """Invalidate only replaceable results; keep caches and append-only logs."""
    for name in names:
        (Path(prep_dir) / name).unlink(missing_ok=True)


def _find_stata_dir(survey: Path) -> Path | None:
    """The Data/Stata folder that holds the survey's datasets."""
    from survey_paths import find_stata_dir

    return find_stata_dir(survey)


# The options of the workbook step, removed with it on 2026-09-18, and
# whether each one took a value.
REMOVED_OPTIONS = {"--profiles-only": False, "--fresh-workbook": False,
                   "--workbook": True, "--apply-proposed-labels": False}
REMOVED_DEST = "removed_"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("survey_dir", type=Path,
                        help="the survey container folder, e.g. GEO_2024_LFS")
    parser.add_argument("--force", action="store_true",
                        help="run even when data-check or doc-review's last "
                             "recorded run was not clean")
    # The workbook step is gone, and so are its four options. Each one is
    # still parsed, so an old command line gets one plain sentence instead
    # of argparse's "unrecognized arguments".
    for flag, takes_value in REMOVED_OPTIONS.items():
        parser.add_argument(flag, dest=REMOVED_DEST + flag.strip("-"),
                            default=None, help=argparse.SUPPRESS, const=True,
                            **({"nargs": "?"} if takes_value
                               else {"action": "store_const"}))
    parser.add_argument("--labels-live", dest="labels_live", action="store_true",
                        help="propose labels against the live model backend. "
                             "On by default, and it asks first because the "
                             "calls are billable. Passing this flag IS the "
                             "consent, so it does not ask")
    parser.add_argument("--no-labels", dest="labels_live", action="store_false",
                        help="skip the label proposals; makes no model call")
    parser.add_argument("--classify-live", dest="classify_live",
                        action="store_true",
                        help="classify the datasets against the live model "
                             "backend. On by default, and it asks first "
                             "because the call is billable. Passing this flag "
                             "IS the consent, so it does not ask")
    parser.add_argument("--no-classify", dest="classify_live",
                        action="store_false",
                        help="skip the dataset classification; makes no "
                             "model call")
    parser.add_argument("--assemble-live", dest="assemble_live",
                        action="store_true",
                        help="find the ID keys against the live model "
                             "backend and build the assembly plan. On by "
                             "default, and it asks first because the calls "
                             "are billable. Passing this flag IS the "
                             "consent, so it does not ask")
    parser.add_argument("--no-assemble", dest="assemble_live",
                        action="store_false",
                        help="skip the assembly step; makes no model call")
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
    # One choice left. The option stays so a command line that already
    # says --provider company keeps working.
    parser.add_argument("--provider", choices=("company",),
                        default="company",
                        help="the model route for the agent; the World Bank "
                             "gateway is the only one")
    parser.set_defaults(labels_live=None, classify_live=None,
                        assemble_live=None)
    args = parser.parse_args(argv)
    for flag in REMOVED_OPTIONS:
        if getattr(args, REMOVED_DEST + flag.strip("-")) is not None:
            parser.error(f"{flag} was removed: the workbook step is gone; ask "
                         "the agent. variable_profile gives the variable "
                         "profile of a dataset, and apply_label_proposals "
                         "writes the accepted labels into "
                         "Work/harmonization-prep/labels/variable_labels.do.")
    if args.chat_only and args.no_chat:
        parser.error("--chat-only cannot be combined with --no-chat")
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
    try:
        with short_output_path(durable_out_root,
                               enabled=not args.no_short_paths) as out_root, \
                shown_as(out_root, durable_out_root), durable_screen():
            if out_root != durable_out_root:
                print("Windows long-path protection is on. Files stay in "
                      f"{durable_out_root}.", flush=True)
            return _run_prep(args, survey, out_root, durable_out_root)
    except ShortPathError as exc:
        print(f"Preparation failed: {durable_text(exc)}", file=sys.stderr)
        return 1


def _run_prep(args: argparse.Namespace, survey: Path, out_root: Path,
              durable_out_root: Path) -> int:
    """The steps. ``out_root`` is the prep folder as Python reads and
    writes it, which may be a drive alias; ``durable_out_root`` is the
    real Work/harmonization-prep. Every path shown and every path written
    into a file is the durable one (short_paths.durable_text)."""
    with shown_as(out_root, durable_out_root):
        return _run_steps(args, survey, out_root, durable_out_root)


def _run_steps(args: argparse.Namespace, survey: Path, out_root: Path,
               durable_out_root: Path) -> int:
    run_started = time.perf_counter()
    _PREP_BOARD.clear()
    # prep_dir is where every prep output goes. The readiness folders are
    # read, for the gate and for the agent, and never written.
    prep_dir = out_root
    readiness_root = durable_out_root.parent / OUT_DIRNAME
    metadata_dir = readiness_root / "metadata"
    docreview_dir = readiness_root / "docreview"

    def error_text(error):
        return durable_text(error)

    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    ui.styled(f"harmonization prep · {survey.name} · {stamp}", "bold cyan")
    ui.styled(f"reports: {durable_out_root}", "dim", wrap=False)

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
        for line in prep_agent_lines(prep_dir):
            print("   " + line if line else "")
        print()
        return subprocess.run(build_chat_command(
            metadata_dir, docreview_dir, survey, args.provider,
            prep_dir=prep_dir)).returncode

    data_state = last_check_state(metadata_dir, "data")
    doc_state = last_check_state(metadata_dir, "doc")
    reason = readiness_gate(data_state, doc_state)
    if reason and not args.force:
        print(f"not run: {reason}.")
        print(f"Run harmonization-readiness {survey} first, or pass --force "
              "to override.")
        return 1
    if reason and args.force:
        ui.styled(f"--force given, proceeding anyway: {reason}.", "yellow")
    prep_dir.mkdir(parents=True, exist_ok=True)

    backend = detect_model_backend()
    if backend is None:
        ui.styled("No model backend, so the label proposals, the dataset "
                  "classification, the assembly and the agent will be "
                  "skipped.", "yellow")
        ui.styled(NO_TEAM_SENTENCE, "dim")

    # -- variable and category completeness ---------------------------------
    ui.step("variable completeness")
    try:
        _remove_current_outputs(prep_dir, ("label-summary.md",))
    except OSError as exc:
        print(f"   Previous label summary could not be removed: {error_text(exc)}")
    varcomplete = None
    varproposals = None
    varprofile_dir = str(CODES / "varprofile")
    sys.path.insert(0, varprofile_dir)
    try:
        import completeness as varcomplete  # noqa: PLC0415
    except Exception as exc:
        print(f"   skipped (environment): {type(exc).__name__}: {exc}")
    if varcomplete is not None:
        try:
            import propose_from_documents as varproposals  # noqa: PLC0415
        except Exception as exc:
            print(f"   (label proposals unavailable: {type(exc).__name__}: {exc})")
    while varprofile_dir in sys.path:
        sys.path.remove(varprofile_dir)

    label_gaps: list[tuple[Path, Path]] = []
    completeness_started = time.perf_counter()
    totals = {"variables": 0, "complete": 0, "unresolved": 0, "failed": 0}
    datasets: list[Path] = []
    has_variable_gaps = False
    label_view = None
    if varcomplete is None:
        board_row("FAIL", "variable completeness",
                  "not run: the module could not be imported")
    else:
        stata_dir = _find_stata_dir(survey)
        datasets = sorted(stata_dir.glob("*.dta")) if stata_dir else []
        if not datasets:
            print("   skipped: no .dta in Data/Stata yet.")
            board_row("skip", "variable completeness", "no .dta in Data/Stata yet")
        completeness_root = (prep_dir / "variable_completeness"
                             if len(datasets) > 1 else prep_dir)
        label_view = LabelSummary(datasets, prep_dir / "label-summary.md", survey.name)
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
            counts = summary["counts"]
            totals["variables"] += counts["variables"]
            totals["complete"] += counts["complete"]
            totals["unresolved"] += counts["unresolved"]
            label_view.checked(dataset, summary, target, do_file)
            unresolved = counts["unresolved"]
            if unresolved:
                label_gaps.append((dataset, target))
                no_label, _, _ = simple_gap_blocks(summary)
                has_variable_gaps |= bool(no_label)
        if datasets:
            print(f"{len(datasets)} datasets: {totals['variables']} variables, "
                  f"{totals['complete']} complete, {totals['unresolved']} "
                  f"unresolved in {len(label_gaps)} checked dataset(s)")
        label_view.show_checks()
    if varcomplete is not None and datasets:
        mark, finding = completeness_row(totals, len(datasets))
        board_row(mark, "variable completeness", finding,
                  format_elapsed(time.perf_counter() - completeness_started))

    # -- label proposals from the survey's own documents (billable) ---------
    if varcomplete is None:
        labels_reason = "no label check ran"
    elif not datasets:
        labels_reason = "there is no .dta to check"
    elif varproposals is None and label_gaps:
        labels_reason = "the label proposal module could not be imported"
    elif totals["failed"] >= len(datasets):
        labels_reason = "the label check failed on every dataset"
    elif totals["failed"]:
        labels_reason = (f"no gap in the datasets that were checked, and "
                         f"{totals['failed']} dataset(s) FAILED the label check")
    else:
        labels_reason = None
    labels_action, labels_lines, labels_skip_reason = model_steps_plan(
        enabled=args.labels_live is not False,
        explicit=args.labels_live is True,
        backend=backend, scope="labels", off_flag="--no-labels",
        label_gap_count=len(label_gaps) if varproposals is not None else 0,
        doc_dir=None, documents=0, misfiled=0, labels_reason=labels_reason,
    )
    fill_variables = False
    if labels_action != "ask":
        fill_variables = step_consent(labels_action, labels_lines,
                                      "label proposals")
    else:
        ui.step("label proposals")
        for line in labels_lines:
            print("   " + line)
        if has_variable_gaps:
            fill_variables = ask_to(
                "fill in the missing variable labels", [],
                "billable model calls: fill the missing variable labels")
        if not fill_variables:
            print("   skipped: not confirmed. No model call was made.")
    labels_approved = fill_variables
    if labels_action == "ask" and not labels_approved:
        labels_skip_reason = "not confirmed"

    if not label_gaps:
        board_row("skip", "label proposals", labels_reason or "every variable is resolved")
    elif varproposals is None:
        print("   label proposals skipped: the module could not be imported")
        board_row("FAIL" if args.labels_live is True else "skip",
                  "label proposals", "module could not be imported")
    elif not labels_approved:
        board_row("FAIL" if args.labels_live is True and backend is None else "skip",
                  "label proposals", labels_skip_reason)
    else:
        ui.step("label proposals")
        proposals_started = time.perf_counter()
        try:
            adapter = varproposals.build_adapter(backend)
        except Exception as exc:
            adapter = None
            print(f"   label proposals FAILED to start: {type(exc).__name__}: {exc}")
            board_row("FAIL", "label proposals", f"could not start: {type(exc).__name__}")
            for dataset, _ in label_gaps:
                label_view.failed_proposal(dataset, f"{type(exc).__name__}: {exc}")
            label_view.show_proposals()
        if adapter is not None:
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
                    outcome = varproposals.run(
                        survey, target / "variable_completeness.json", target, adapter)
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
            if sure or unsure:
                # Prep writes no label. The agent's tool writes the
                # accepted ones into a do-file, behind a typed yes.
                print("   To write the accepted labels, ask the agent: "
                      "apply_label_proposals lists them and writes the "
                      "chosen ones into Work/harmonization-prep/labels/"
                      "variable_labels.do after a typed yes.")
            mark, finding = proposals_row(sure, unsure, failed, len(label_gaps),
                                          unreadable, empty)
            board_row(mark, "label proposals", finding,
                      format_elapsed(time.perf_counter() - proposals_started))

    # -- dataset classification (billable) ----------------------------------
    stata_dir = _find_stata_dir(survey)
    classification = classify_the_datasets(survey, stata_dir, prep_dir,
                                           backend, args)

    # -- assembly: the keys, the plan, the run (billable) -------------------
    assemble_the_datasets(survey, stata_dir, prep_dir, backend, args,
                          classification)

    ui.step("summary")
    print_board()
    failed = {row[1] for row in _PREP_BOARD if row[0] == "FAIL"}
    review = sum(row[0] == "review" for row in _PREP_BOARD)
    skipped = sum(row[0] == "skip" for row in _PREP_BOARD)
    status = 1 if failed else 0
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
    raise SystemExit(main())
