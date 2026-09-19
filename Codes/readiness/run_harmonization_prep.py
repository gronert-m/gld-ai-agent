#!/usr/bin/env python3
r"""The variable and category profile work for one survey.

    harmonization-prep <survey folder>

A SEPARATE command from harmonization-readiness, run independently and by
hand once that one has come out clear. Readiness answers one question,
whether the survey's data and documents are in order; a label gap is not
an answer to that question, and mixing the two meant a survey with perfect
data and documents still read as unfinished because forty variables had no
label.

So this command does not run inside readiness, and it does not re-run
readiness either. It reads readiness's OWN LOGS, data_log.jsonl and
doc_log.jsonl in the survey's existing metadata folder, for the last
recorded state of data-check and doc-review. Both must be clean, or it
refuses and says which one is not, because there is no point profiling
variables in a dataset that is still going to be converted, or labelling
a survey whose documents nobody has filed. Pass --force to override.

The steps, in order:

  1. The readiness gate reads the two logs and stops a run that is early.
  2. The variable and category profiles are built in Python into one
     workbook. Raw data are never overwritten.
  3. The label check counts the variables and the categories that carry a
     label and the ones that do not.
  4. A billable model call proposes VARIABLE labels from the survey's own
     documents. It asks first. Category labels are never proposed.
  5. The accepted labels are written into blank workbook cells only.
  6. A billable model call says what each dataset is. It asks first. The
     code, not the model, marks one dataset the master.
  7. A bounded agent session finds the unique ID key of each dataset. It
     asks first. The code then builds the assembly plan and writes
     assembly.do. Python plans; Stata merges. After a typed yes Stata
     runs assembly.do as a check run and the log gives the _merge counts
     of each merge. You type what each merge keeps, and after one more
     typed yes Stata runs the final assembly.do and saves the assembled
     dataset in the survey's durable Work folder. Python saves no dataset.
  8. The board prints what each step found.
  9. The harmonization-prep agent opens over everything this command
     wrote. It reads the two tables, measures keys for free, and can
     change the plan, set a keep rule, refresh assembly.do and run it in
     Stata, each behind a typed yes. Pass --chat-only to open it again
     later on a survey that already has the reports, without running a
     single step.

It writes into the SAME metadata folder harmonization-readiness uses, so
both commands share one data log and one doc log per survey.
"""
from __future__ import annotations

import argparse
import json
import os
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
from short_paths import ShortPathError, display_path_text, short_output_path  # noqa: E402
from survey_paths import survey_folder_of  # noqa: E402
from survey_tools import PREVIEW_COLS, PREVIEW_ROWS  # noqa: E402
from wb_auth import NO_TEAM_SENTENCE  # noqa: E402
from run_readiness import (  # noqa: E402
    CONSENT_CONTRACT, OUT_DIRNAME, ask_to, detect_model_backend,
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


def build_the_profiles(survey: Path, out_root: Path,
                       durable_out_root: Path | None = None, *,
                       fresh_workbook: bool = False) -> None:
    """Build the variable profile and the categories profile.

    A failure here is reported and does NOT stop the run. The completeness
    check reads the datasets directly and needs no workbook; only writing
    the labels into the workbook does.
    """
    ui.step("variable and categories profile")
    started = time.perf_counter()

    def error_text(error):
        return display_path_text(error, out_root, durable_out_root or out_root)

    try:
        sys.path.insert(0, str(CODES / "varprofile"))
        import build_profiles  # noqa: PLC0415
    except Exception as exc:  # noqa: BLE001
        print(f"   not built: the module would not load ({error_text(exc)})")
        board_row("FAIL", "variable and categories profile", "module could not be imported")
        return
    # Profile generation uses Python on every machine. A failed build is
    # reported once and the run continues.
    print("   Creating the variable and category profiles.")
    path_options = ({"durable_out_root": durable_out_root}
                    if durable_out_root != out_root and durable_out_root else {})
    if fresh_workbook:
        path_options["fresh_workbook"] = True
    try:
        result = build_profiles.build(survey, out_root, "",
                                      engine="python", **path_options)
    except Exception as exc:  # noqa: BLE001 - a profiler fault is not a crash
        print(f"   not built: {type(exc).__name__}: {error_text(exc)}")
        board_row("FAIL", "variable and categories profile", f"not built: {error_text(exc)}",
                  format_elapsed(time.perf_counter() - started))
        return
    if result["status"] == "built":
        print(f"   {len(result.get('datasets', []))} dataset(s) "
              f"profiled. Compiled in {result['workbook']}")
        board_row("ok", "variable and categories profile",
                  f"{len(result.get('datasets', []))} dataset(s) profiled",
                  format_elapsed(time.perf_counter() - started))
        return
    print(f"   not built: {result['reason'] or result['status']}")
    if result.get("log"):
        print(f"   Details: {result['log']}")
    print("   No new profile workbook was published.")
    board_row("skip" if result["status"] == "no_datasets" else "FAIL",
              "variable and categories profile", result["reason"] or result["status"],
              format_elapsed(time.perf_counter() - started))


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
            by_dataset.setdefault(key[0], []).append({"key": key, "text": text})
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
    "Only BLANK cells are filled. A label the survey already carries is",
    "never overwritten, and every row gets a label_source column saying",
    "whether its label is raw or proposed.",
    "",
    "The raw .dta files are not touched by this."]


def write_labels_to_workbook(survey: Path, label_gaps: list, override,
                             metadata_dir: Path, *,
                             write_variables: bool = True,
                             output_roots: tuple[Path, Path] | None = None,
                             apply_proposals: bool = False) -> None:
    """Offer each proposed VARIABLE label for acceptance, grouped per dataset.

    The raw datasets are never touched. The workbook is the profiler's
    review artifact, and only a BLANK label cell in it is ever filled.

    Only variable labels are written. A category label is counted, never
    proposed and never filled in, because a proposed category label costs
    a model call for a guess a person still has to check one code at a
    time.

    One batch yes used to cover every proposal, which does not scale to
    hundreds of labels. So the offer is grouped: the proposals are shown
    numbered, per dataset, and per group a person writes all of them,
    chooses numbers, or presses Enter to skip. The choice is a selection,
    not a consent. The one typed yes at the end is the consent, and it
    covers exactly the chosen set.

    Every decision lands in the DATA log: one consent entry for the
    confirmed write, and one decline per group for the labels a person
    skipped, with the count. The data log on purpose: the doc screen
    counts doc-log consent declines as declined document actions, and a
    skipped label group is not one. SPEND_QUESTION declines go to the
    data log for the same reason.

    Without explicit --apply-proposed-labels consent, a run with no
    keyboard writes nothing and logs nothing. With that consent, all
    eligible sure and unsure proposals are applied with their original
    proposed markers; this does not mark them as reviewed.
    """
    def error_text(error):
        return (display_path_text(error, output_roots[1], output_roots[0])
                if output_roots else str(error))

    if not write_variables or not label_gaps:
        if apply_proposals:
            board_row("ok", "labels into the variable profile",
                      "0 labels written; no eligible label proposals")
        return
    try:
        sys.path.insert(0, str(CODES / "varprofile"))
        import workbook_labels  # noqa: PLC0415
    except Exception as exc:  # noqa: BLE001
        print(f"   labels not written: the module would not load ({error_text(exc)})")
        board_row("FAIL", "labels into the variable profile", "module could not be imported")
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
        proposals = (workbook_labels.load_proposals(reports, exact_paths=exact_reports)
                     if apply_proposals else workbook_labels.load_proposals(reports))
    except Exception as exc:  # noqa: BLE001
        print(f"   labels not written: proposals could not be read ({error_text(exc)})")
        board_row("FAIL", "labels into the variable profile",
                  "0 labels written; proposal reports could not be read")
        return
    # Category labels are never written. Emptying them here filters the
    # plan, the chooser, and the write in one move.
    proposals["values"] = {}
    for name in proposals.get("collided_datasets") or []:
        print(f"   {name}: two datasets in different folders share this "
              "file name, and the workbook keys rows by the bare name. "
              "Writing either one's labels could land them in the other's "
              "cells, so BOTH are held back. Rename one file, or run with "
              "one dataset's report at a time.")
    if apply_proposals and proposals.get("collided_datasets"):
        board_row("FAIL", "labels into the variable profile",
                  "0 labels written; ambiguous dataset names in proposals")
        return
    if not proposals["variables"]:
        if apply_proposals:
            board_row("ok", "labels into the variable profile",
                      "0 labels written; no eligible label proposals")
        return

    books = [Path(override)] if override else workbook_labels.find_workbooks(survey)
    if output_roots:
        durable, short = output_roots
        # Keep the existing ambiguity check, including workbooks elsewhere
        # in Work. The short scan also finds files Windows omitted while
        # traversing the original long output path.
        books = [Path(os.path.abspath(p)) for p in books]
        books = [short / p.relative_to(durable)
                 if p.is_relative_to(durable) else p for p in books]
        if not override:
            books += [p for p in short.rglob(workbook_labels.WORKBOOK_GLOB)
                      if p.is_file() and not p.name.startswith("~$")]
        books = sorted(set(books))
    ui.step("labels into the variable profile")
    if not books:
        print("   no harmonizer workbook under this survey's Work folder.")
        print("   Run the variable profiler first, or pass --workbook <path>.")
        if apply_proposals:
            board_row("FAIL", "labels into the variable profile",
                      "0 labels written; no harmonizer workbook found")
        return
    if len(books) > 1:
        print(f"   {len(books)} harmonizer workbooks found, so none was "
              "chosen. Name the one you mean with --workbook:")
        for book in books:
            display_book = (durable / book.relative_to(short)
                            if output_roots and book.is_relative_to(short)
                            else book)
            print(f"     {display_book}")
        if apply_proposals:
            board_row("FAIL", "labels into the variable profile",
                      "0 labels written; multiple harmonizer workbooks found")
        return

    book = books[0]
    try:
        outcome = workbook_labels.plan(book, proposals)
    except Exception as exc:  # noqa: BLE001 - a bad workbook is not a crash
        print(f"   {book.name} could not be read: {type(exc).__name__}: {error_text(exc)}")
        board_row("FAIL", "labels into the variable profile", f"could not read {book.name}")
        return
    for sheet in outcome["missing"]:
        print(f"   {book.name} has no {sheet} sheet, so it was left alone.")
    if apply_proposals:
        if workbook_labels.PROFILE_SHEET in outcome["missing"]:
            board_row("FAIL", "labels into the variable profile",
                      "0 labels written; required workbook sheets are missing")
            return
    if not outcome["filled"]:
        print(f"   {book.name}: no eligible blank label cells match the "
              "proposals. Nothing to write.")
        board_row("ok", "labels into the variable profile",
                  "0 labels written; no eligible blank cells matched")
        return

    try:
        consent_log = runlog.RunLog(metadata_dir, "data", survey.name)
    except Exception:  # noqa: BLE001
        consent_log = None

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
            print(f"   FAILED to write {book.name}: {type(exc).__name__}: {error_text(exc)}")
            board_row("FAIL", "labels into the variable profile",
                      f"could not write {book.name}")
            return
        print(f"   {book.name}: {written['filled']} label(s) written, "
              f"{written['marked_raw']} row(s) marked as raw.")
        sure = sum(sheet.get("sure", 0) for sheet in written["sheets"].values())
        unsure = sum(sheet.get("unsure", 0) for sheet in written["sheets"].values())
        exact = sum(change.get("label") is not None
                    and change.get("mark") == "recovered (exact)"
                    for sheet in written["sheets"].values()
                    for change in sheet.get("changes", []))
        board_row("ok", "labels into the variable profile",
                  f"{written['filled']} labels written ({sure} sure, "
                  f"{unsure} unsure, {exact} exact); source markers retained")
        skipped = total - len(chosen_keys)
        if skipped:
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
    except EOFError:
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
    except EOFError:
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
                          metadata_dir: Path, backend: str | None,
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
        _remove_current_outputs(metadata_dir, CLASSIFICATION_OUTPUTS)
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
        result = module.run(survey, stata_dir, metadata_dir, adapter)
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

# The files the assembly step leaves in the metadata folder, named here as
# well as in the step itself, for the same reason the classification
# outputs are: a run that skips the step still has to remove them, and
# that has to work when the step's own module will not import. A test
# holds the two lists together. assembled.dta is in the list because an
# older version saved it there from Python; nothing writes it there now.
ASSEMBLY_OUTPUTS = ("assembly-plan.json", "assembly-plan.md", "assembly.do",
                    "assembled.dta")
# The folder, under the durable Work output root, where Stata saves the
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
                          metadata_dir: Path, backend: str | None,
                          args: argparse.Namespace,
                          classification: dict | None) -> None:
    """Find the keys, build the plan, write the do-file, and run it in Stata.

    Stata saves the assembled dataset in the survey's durable Work
    folder, found from the survey folder. It is never ``metadata_dir``,
    which sits on the short drive alias when prep runs on one.
    """
    try:
        _remove_current_outputs(metadata_dir, ASSEMBLY_OUTPUTS)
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
        ui.step("assembly")
        print("   skipped: the module could not be imported.")
        board_row("FAIL" if explicit else "skip", "assembly",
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
    approved = step_consent(action, lines, "assembly")
    if not approved:
        board_row("FAIL" if explicit and backend is None else "skip",
                  "assembly", short or "not confirmed")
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
        result = module.run(survey.name, stata_dir, metadata_dir,
                            classification, runner, confirm=confirm,
                            ask=ask, stata=stata, save_dir=save_dir,
                            reader=reader, session=session,
                            survey_root=survey, ui=ui)
    except Exception as exc:  # noqa: BLE001 - reported, never a crash
        print(f"   assembly FAILED: {type(exc).__name__}: {exc}")
        board_row("FAIL", "assembly", f"failed: {type(exc).__name__}")
        return
    module.render(result, ui)
    for error in result.get("errors") or []:
        print(f"   {error}")
    if stata is None and result.get("steps"):
        print(f"   Stata was not found on this machine, so {module.DO_NAME} "
              "was written and not run. Set STATA_EXE with "
              "harmonization-readiness --configure.")
    mark, finding = assembly_row(result)
    board_row(mark, "assembly", finding,
              format_elapsed(time.perf_counter() - started))


def prep_agent_lines(metadata_dir: Path) -> list[str]:
    """What the prep agent can do, said before it opens.

    A pure function so the words can be tested without a survey, a model
    or a terminal. It names the reports the agent reads, because an agent
    opened on a survey whose steps were skipped can only read what is
    there.
    """
    present = [name for name in ("dataset-classification.json",
                                 "assembly-plan.json")
               if (Path(metadata_dir) / name).is_file()]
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
                       stage: str = "prep") -> list[str]:
    """The prep agent's command line. The World Bank gateway is its only
    route, so ``provider`` can only be "company"."""
    if provider != "company":
        raise ValueError(f"unknown provider: {provider!r}. The only model "
                         "route is the World Bank gateway (company).")
    command = [sys.executable, str(HERE / "readiness_chat.py"),
               "--data", str(metadata_dir), "--survey", str(survey),
               "--provider", "company", "--stage", stage]
    if docreview_dir.is_dir():
        command += ["--docs", str(docreview_dir)]
    return command


def _remove_current_outputs(metadata_dir: Path, names) -> None:
    """Invalidate only replaceable results; keep caches and append-only logs."""
    for name in names:
        (Path(metadata_dir) / name).unlink(missing_ok=True)


def _find_stata_dir(survey: Path) -> Path | None:
    """The Data/Stata folder that holds the survey's datasets."""
    from survey_paths import find_stata_dir

    return find_stata_dir(survey)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("survey_dir", type=Path,
                        help="the survey container folder, e.g. GEO_2024_LFS")
    parser.add_argument("--force", action="store_true",
                        help="run even when data-check or doc-review's last "
                             "recorded run was not clean")
    parser.add_argument("--profiles-only", action="store_true",
                        help="build only the Python variable and category profiles; "
                             "skip the readiness gate, the model calls and the chat")
    parser.add_argument("--fresh-workbook", action="store_true",
                        help="rebuild the workbook from raw datasets without carrying "
                             "forward old labels, notes or approvals; replace the old "
                             "workbook only after the new build validates")
    parser.add_argument("--apply-proposed-labels", action="store_true",
                        help="write recovered and generated label proposals into empty "
                             "workbook cells without keyboard prompts; keep source and "
                             "uncertainty marks. Requires --labels-live")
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
    parser.add_argument("--workbook", default=None,
                        help="the harmonizer workbook to write the proposed "
                             "labels into. Only needed when the survey holds "
                             "more than one")
    parser.add_argument("--no-chat", action="store_true",
                        help="run the steps and stop; do not open the agent")
    parser.add_argument("--chat-only", action="store_true",
                        help="open the harmonization-prep agent on a survey "
                             "that already has the reports. It runs no step, "
                             "makes no check and rewrites nothing")
    parser.add_argument("--no-install", action="store_true",
                        help="fail on a missing package instead of installing it")
    parser.add_argument("--no-short-paths", action="store_true",
                        help="disable the temporary Windows output-folder drive alias")
    # One choice left. The option stays so a command line that already
    # says --provider company keeps working.
    parser.add_argument("--provider", choices=("company",),
                        default="company",
                        help="the model route for the agent; the World Bank "
                             "gateway is the only one")
    parser.set_defaults(labels_live=None, classify_live=None,
                        assemble_live=None)
    args = parser.parse_args(argv)
    if args.chat_only and (args.profiles_only or args.no_chat):
        parser.error("--chat-only cannot be combined with --profiles-only or "
                     "--no-chat")
    if args.profiles_only and (args.labels_live or args.apply_proposed_labels
                               or args.classify_live or args.assemble_live):
        parser.error("--profiles-only cannot be combined with --labels-live, "
                     "--apply-proposed-labels, --classify-live or "
                     "--assemble-live")
    if args.fresh_workbook and args.workbook:
        parser.error("--fresh-workbook cannot be combined with --workbook; "
                     "label completion must target the newly built workbook")
    if args.apply_proposed_labels and args.labels_live is not True:
        parser.error("--apply-proposed-labels requires --labels-live")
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

    durable_out_root = find_work_folder(survey) / OUT_DIRNAME
    try:
        with short_output_path(durable_out_root,
                               enabled=not args.no_short_paths) as out_root:
            if out_root != durable_out_root:
                print("Windows long-path protection is on. Files stay in "
                      "the Work folder shown below.", flush=True)
            return _run_prep(args, survey, out_root, durable_out_root)
    except ShortPathError as exc:
        print(f"Preparation failed: {exc}", file=sys.stderr)
        return 1



def _run_prep(args: argparse.Namespace, survey: Path, out_root: Path,
              durable_out_root: Path) -> int:
    run_started = time.perf_counter()
    _PREP_BOARD.clear()
    metadata_dir = out_root / "metadata"
    docreview_dir = out_root / "docreview"
    metadata_dir.mkdir(parents=True, exist_ok=True)

    def error_text(error):
        return display_path_text(error, out_root, durable_out_root)

    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    ui.styled(f"harmonization prep · {survey.name} · {stamp}", "bold cyan")
    ui.styled(f"reports: {durable_out_root}", "dim", wrap=False)
    profile_options = ({"fresh_workbook": True}
                       if getattr(args, "fresh_workbook", False) else {})

    if getattr(args, "chat_only", False):
        # A second visit to a survey the run already wrote reports for.
        # Nothing is checked, nothing is rebuilt and nothing is removed;
        # the agent reads what is on disk.
        print("\n=== harmonization-prep agent ===")
        if detect_model_backend() is None:
            # Stopped before the agent starts: without the team name there
            # is no model route, and nothing is sent.
            print(f"   not opened: {NO_TEAM_SENTENCE}")
            return 1
        for line in prep_agent_lines(metadata_dir):
            print("   " + line if line else "")
        print()
        return subprocess.run(build_chat_command(
            metadata_dir, docreview_dir, survey, args.provider)).returncode

    if getattr(args, "profiles_only", False):
        build_the_profiles(survey, out_root, durable_out_root, **profile_options)
        ui.step("summary")
        print_board()
        failed = any(mark == "FAIL" for mark, _, _, _ in _PREP_BOARD)
        built = any(mark == "ok" for mark, _, _, _ in _PREP_BOARD)
        ending = ("Profile generation failed." if failed else
                  "Profile generation completed." if built else
                  "Profile generation skipped; no workbook was built.")
        ui.styled(f"\n{ending} Reports are under {durable_out_root}", wrap=False)
        return 1 if failed else 0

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

    backend = detect_model_backend()
    if backend is None:
        ui.styled("No model backend, so the label proposals, the dataset "
                  "classification, the assembly and the agent will be "
                  "skipped.", "yellow")
        ui.styled(NO_TEAM_SENTENCE, "dim")

    build_the_profiles(survey, out_root, durable_out_root, **profile_options)
    profile_failed = any(mark == "FAIL" and step == "variable and categories profile"
                         for mark, step, _, _ in _PREP_BOARD)

    # -- variable and category completeness ---------------------------------
    ui.step("variable completeness")
    try:
        _remove_current_outputs(metadata_dir, ("label-summary.md",))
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
    current_label_sources: list[tuple[Path, Path]] = []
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
        completeness_root = (metadata_dir / "variable_completeness"
                             if len(datasets) > 1 else metadata_dir)
        label_view = LabelSummary(datasets, metadata_dir / "label-summary.md", survey.name)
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
            mark, finding = proposals_row(sure, unsure, failed, len(label_gaps),
                                          unreadable, empty)
            board_row(mark, "label proposals", finding,
                      format_elapsed(time.perf_counter() - proposals_started))

    # Write the accepted labels into the workbook and the variable profile.
    if profile_failed:
        board_row("skip", "labels into the variable profile",
                  "the profile refresh failed; the existing workbook was left unchanged")
    else:
        apply_proposals = getattr(args, "apply_proposed_labels", False)
        write_options = {"apply_proposals": True} if apply_proposals else {}
        write_labels_to_workbook(survey, current_label_sources if apply_proposals else label_gaps,
                                 getattr(args, "workbook", None), metadata_dir,
                                 write_variables=apply_proposals or fill_variables,
                                 output_roots=(durable_out_root, out_root)
                                 if durable_out_root != out_root else None,
                                 **write_options)

    # -- dataset classification (billable) ----------------------------------
    stata_dir = _find_stata_dir(survey)
    classification = classify_the_datasets(survey, stata_dir, metadata_dir,
                                           backend, args)

    # -- assembly: the keys, the plan, the run (billable) -------------------
    assemble_the_datasets(survey, stata_dir, metadata_dir, backend, args,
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
    for line in prep_agent_lines(metadata_dir):
        print("   " + line if line else "")
    print()
    chat_code = subprocess.run(build_chat_command(
        metadata_dir, docreview_dir, survey, args.provider)).returncode
    return status or chat_code


if __name__ == "__main__":
    raise SystemExit(main())
