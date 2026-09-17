#!/usr/bin/env python3
r"""The variable, category and dataset-relationship work for one survey.

    harmonization-prep <survey folder>

A SEPARATE command from harmonization-readiness, run independently and by
hand once that one has come out clear. Readiness answers one question,
whether the survey's data and documents are in order; a label gap or an
unsettled merge plan is not an answer to that question, and mixing the
two meant a survey with perfect data and documents still read as
unfinished because forty variables had no label.

So this command does not run inside readiness, and it does not re-run
readiness either. It reads readiness's OWN LOGS, data_log.jsonl and
doc_log.jsonl in the survey's existing metadata folder, for the last
recorded state of data-check and doc-review. Both must be clean, or it
refuses and says which one is not, because there is no point profiling
variables in a dataset that is still going to be converted, or labelling
a survey whose documents nobody has filed. Pass --force to override.

The default workflow stops at relationship classification:

  1. Build raw variable/category profiles in Python, check labels and offer
     document-based label proposals. Raw data are never overwritten.
  2. A paid, read-only agent uses the current workbook and survey documents
     to classify groups as modular, rotation panel, pooled cross-section,
     a combination, or uncertain. Supporting lookup files are distinguished
     from questionnaire modules. Repeated IDs alone do not establish a panel.
  3. Present the dataset inventory, overall judgment, revised/combined-file
     flags and an advisory master with its selection criterion. Shared values
     can be checked locally using documented identifiers; unknown alignment
     stays unverified. No merge keys are searched, no assembly is executed,
     and no GLD matching follows automatically.

--classify-live authorizes paid classification without a keyboard prompt.
--interpret-live is a compatibility alias on this default path.
--assemble-live explicitly selects a separate follow-up assembly workflow.
Only that workflow may build datasets, generate/verify Stata assembly code,
and offer GLD matching. Review the classification before choosing that work.

It writes into the SAME metadata folder harmonization-readiness uses, so
both commands share one data log and one doc log per survey.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
sys.path.insert(0, str(HERE))

import gld_settings  # noqa: E402
import runlog  # noqa: E402
import ui  # noqa: E402
from label_summary import LabelSummary  # noqa: E402
from short_paths import ShortPathError, display_path_text, short_output_path  # noqa: E402
from survey_paths import survey_folder_of  # noqa: E402
from run_readiness import (  # noqa: E402
    CONSENT_CONTRACT, OUT_DIRNAME, ask_to, detect_model_backend,
    ensure_dependencies, find_stata, find_work_folder, format_elapsed,
    load_json, model_steps_plan, run_step, step_consent,
    _as_int,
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
        # Even a profiles-only run replaces evidence used by classification.
        # Retire the old report before a rebuild can change that evidence.
        _remove_current_outputs(out_root / "metadata", CLASSIFICATION_OUTPUTS)
    except OSError as exc:
        print(f"   not built: previous relationship classification could not be retired ({error_text(exc)})")
        board_row("FAIL", "variable and categories profile", "old classification could not be retired")
        return
    try:
        sys.path.insert(0, str(CODES / "varprofile"))
        import build_profiles  # noqa: PLC0415
    except Exception as exc:  # noqa: BLE001
        print(f"   not built: the module would not load ({error_text(exc)})")
        board_row("FAIL", "variable and categories profile", "module could not be imported")
        return
    # Profile generation uses Python on every machine. A failed build is
    # reported once; Stata is reserved for explicit assembly verification.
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
                             metadata_dir: Path,
                             kinds: frozenset = frozenset(
                                 {"variables", "values"}), *,
                             output_roots: tuple[Path, Path] | None = None,
                             apply_proposals: bool = False) -> None:
    """Offer each proposed label for acceptance, grouped per dataset.

    The raw datasets are never touched. The workbook is the profiler's
    review artifact, and only a BLANK label cell in it is ever filled.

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

    if not kinds or not label_gaps:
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
    # The person consented per kind. Emptying the other kind here
    # filters the plan, the chooser, and the write in one move.
    if "variables" not in kinds:
        proposals["variables"] = {}
    if "values" not in kinds:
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
    if not proposals["variables"] and not proposals["values"]:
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
        needed_sheets = ({workbook_labels.PROFILE_SHEET} if proposals["variables"]
                         else set()) | ({workbook_labels.VALUES_SHEET}
                                        if proposals["values"] else set())
        if needed_sheets.intersection(outcome["missing"]):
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


def build_chat_command(metadata_dir: Path, docreview_dir: Path, survey: Path,
                       provider: str, *, stage: str = "prep") -> list[str]:
    if (provider == "company" and not gld_settings.get("WB_TEAM_NAME")
            and __import__("os").environ.get("ANTHROPIC_API_KEY")):
        print("(WB_TEAM_NAME is not set; the agent uses the anthropic provider)")
        provider = "anthropic"
    command = [sys.executable, str(HERE / "readiness_chat.py"),
               "--data", str(metadata_dir), "--survey", str(survey),
               "--provider", provider, "--stage", stage]
    if docreview_dir.is_dir():
        command += ["--docs", str(docreview_dir)]
    return command


# -- the assembly verification pass ----------------------------------------
# A merge verdict earned by RUNNING the merge replaces a verdict inferred
# from value shapes. dataset_relationships emits DatasetAssembly_VERIFY.do
# beside the PROPOSED one; this pass runs the twin in Stata, parses its
# sentinel lines, and writes what it measured into two sidecar reports.
# The static check's verdicts are unchanged; the pass only adds.

VERIFY_STEP = "assembly verification"
VERIFY_DO_NAME = "DatasetAssembly_VERIFY.do"
VERIFICATION_JSON = "assembly_verification.json"
VERIFICATION_MD = "assembly_verification.md"

# The write-assembly amendment. The --write-assembly flag is the consent
# (a remote request records it as file_changes_ok kind "write-assembly").
# With it, the pass replaces the emitted commented save in both do-files
# with a real save into Work/harmonization-readiness/assembly/. Without
# it, the do-files keep the commented save, byte for byte.
PROPOSED_DO_NAME = "DatasetAssembly_PROPOSED.do"
ASSEMBLY_DIRNAME = "assembly"
ASSEMBLY_SAVE_NAME = "assembled_survey.dta"
WRITE_ASSEMBLY_STEP = "assembly save"

# The exact tail the emitter writes. The amendment replaces this pair
# and nothing else, so a hand-edited do-file is never rewritten.
COMMENTED_SAVE_HEAD = "* When you agree with all of the above:"
COMMENTED_SAVE_LINE = '* save "assembled_survey.dta", replace'
WRITE_ASSEMBLY_NOTE = "* --write-assembly was given: the save below is real."

# The per-do time budget. On expiry the runner kills the Stata process,
# the pass marks the run "not verified: timed out", and the pipeline
# keeps going.
VERIFY_TIMEOUT_SECONDS = 20 * 60

# A remote run must finish inside the watcher's own window. The margin
# leaves room for the sidecars, the label offer, and the git push after
# the pass.
VERIFY_MARGIN_SECONDS = 60

# The watcher tells a requested run its whole time budget through this
# environment variable. A local run does not carry it, so a local run
# is never refused for time.
WATCHER_BUDGET_ENV = "GLD_RUN_TIMEOUT_SECONDS"

# The exact sentinel the VERIFY twin displays after each merge or append:
#   VERIFY set=<label> step=<n> matched=<n> master=<n> using=<n>
# The emitter (_verify_sentinel in dataset_relationships.py) and this
# parser share the format; a line that does not match it exactly is
# ordinary log text.
SENTINEL_LINE = re.compile(
    r"^VERIFY\s+set=(?P<set>\S+)\s+step=(?P<step>\d+)"
    r"\s+matched=(?P<matched>\d+)"
    r"\s+master=(?P<master>\d+)\s+using=(?P<using>\d+)$")

# Stata's batch log ends a failed do-file with an r(NNN); line. The line
# right before it is Stata's own error message.
R_CODE_LINE = re.compile(r"^r\((\d+)\);?$")

# What the three expected failure codes mean, in words. Any other code
# is reported by its number alone. Exit zero does not prove a clean do-file:
# the log must also be checked. Nonzero exit means the run did not finish
# successfully, even if earlier steps printed measurements.
R_CODE_MEANING = {
    9: "an assert failed",
    106: "a variable type mismatch",
    459: "the keys do not uniquely identify the observations",
}


def parse_verify_log(text: str) -> dict:
    """The sentinel lines and the failure, read from the console log.

    Returns {"steps": [...], "failure": ...}. Each step carries the set
    name, the step number, and the three merge counts. The failure is
    None on a clean run, or {"r_code", "line", "meaning"} where line is
    the Stata error line right before the first r(NNN) marker.
    """
    steps: list[dict] = []
    failure: dict | None = None
    last_text_line = ""
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        found = SENTINEL_LINE.match(line)
        if found:
            steps.append({
                "set": found["set"],
                "step": int(found["step"]),
                "matched": int(found["matched"]),
                "master_only": int(found["master"]),
                "using_only": int(found["using"]),
            })
            last_text_line = ""
            continue
        marker = R_CODE_LINE.match(line)
        if marker and failure is None:
            code = int(marker.group(1))
            failure = {"r_code": code, "line": last_text_line,
                       "meaning": R_CODE_MEANING.get(code)}
            continue
        last_text_line = line
    return {"steps": steps, "failure": failure}


def step_result_words(step: dict) -> str:
    """One step's measurement, in the report's fixed wording."""
    return (f"verified: {step['matched']} matched, "
            f"{step['master_only']} master-only, "
            f"{step['using_only']} using-only")


def failure_words(failure: dict) -> str:
    """One failed run's classification, in words."""
    code = failure.get("r_code")
    meaning = failure.get("meaning") or "no known meaning"
    line = failure.get("line") or "no error line in the log"
    return f"r({code}): {meaning}. The Stata error line: {line}"


def verification_row(outcome: dict) -> tuple[str, str]:
    """(mark, finding) for the assembly verification board row.

    The counts are additive: the verified steps keep their number even
    when a later step failed or the run timed out, so the board never
    hides work that did complete.
    """
    verified = len(outcome.get("steps") or [])
    kind = outcome.get("outcome")
    if kind == "partial":
        held = len(outcome.get("assembly_skipped") or [])
        return "review", f"{verified} step(s) verified; {held} assembly item(s) held for review"
    if kind == "verified":
        return "ok", f"{verified} step(s) verified"
    if kind == "failed":
        words = failure_words(outcome.get("failure") or {})
        return "FAIL", f"{verified} verified, 1 failed ({words})"
    if kind == "timed_out":
        tail = ("not verified: timed out after "
                + format_elapsed(outcome.get("timeout_seconds")
                                 or VERIFY_TIMEOUT_SECONDS))
        if verified:
            return "FAIL", f"{verified} verified, then {tail}"
        return "FAIL", tail
    if kind == "no_sentinel":
        return "FAIL", "the do-file ran but printed no VERIFY line"
    if kind == "refused":
        return "FAIL", ("the guard refused the do-file: "
                        f"{outcome.get('flagged', 0)} flagged line(s)")
    return "FAIL", f"the runner failed: {outcome.get('error') or 'unknown'}"


def verification_markdown(outcome: dict) -> str:
    """The whole assembly_verification.md, as text."""
    lines = [f"# Assembly verification: {outcome.get('survey', '?')}", "",
             f"Generated {outcome.get('generated_at', '?')}. "
             f"Verifies `{outcome.get('do_file', '?')}` "
             f"(sha256 `{outcome.get('do_sha256', '?')}`).", ""]
    steps = outcome.get("steps") or []
    if steps:
        lines += ["| Set | Step | Result |", "|---|---|---|"]
        for step in steps:
            lines.append(f"| {step['set']} | {step['step']} | "
                         f"{step_result_words(step)} |")
        lines.append("")
    kind = outcome.get("outcome")
    held = outcome.get("assembly_skipped") or []
    if held:
        lines += ["Assembly items held for review (not verified):", ""]
        for item in held:
            lines.append(f"- {item.get('set', '?')}: {item.get('dataset') or item.get('kind', '?')}: "
                         f"{item.get('reason', 'review required')}")
        lines.append("")
    if kind == "failed":
        lines += [f"The run failed. {failure_words(outcome.get('failure') or {})}", ""]
    elif kind == "timed_out":
        lines += ["not verified: timed out after "
                  + format_elapsed(outcome.get("timeout_seconds")
                                   or VERIFY_TIMEOUT_SECONDS)
                  + ". The steps above did complete before the kill.", ""]
    elif kind == "no_sentinel":
        lines += ["The do-file ran but printed no VERIFY line, so nothing "
                  "was measured.", ""]
    elif kind == "refused":
        lines += ["The guard refused the do-file before anything ran: "
                  f"{outcome.get('flagged', 0)} flagged line(s). The "
                  "emitter and the guard disagree; that is a code fault, "
                  "not a data finding.", ""]
    elif kind == "error":
        lines += [f"The runner failed: {outcome.get('error') or 'unknown'}.", ""]
    elif not steps:
        lines += ["Nothing was measured.", ""]
    return "\n".join(lines)


def write_verification_sidecars(outcome: dict, metadata_dir: Path) -> None:
    """assembly_verification.json and .md, beside the relationships report."""
    metadata_dir = Path(metadata_dir)
    (metadata_dir / VERIFICATION_JSON).write_text(
        json.dumps(outcome, indent=2, default=str) + "\n", encoding="utf-8")
    (metadata_dir / VERIFICATION_MD).write_text(
        verification_markdown(outcome), encoding="utf-8")


def _load_stata_exec():
    """(the guarded runner module, why there is none).

    stata_exec is built beside this command and may not be on this
    machine yet. The pass skips with the honest sentence instead of
    crashing the pipeline.
    """
    try:
        import stata_exec  # noqa: PLC0415
        return stata_exec, ""
    except Exception as exc:  # noqa: BLE001 - a missing runner is a skip
        return None, f"{type(exc).__name__}: {exc}"


def watcher_budget_refusal(run_started: float,
                           environ: dict | None = None) -> str:
    """Why the verification does not fit the watcher's window, or "".

    A remote run must stay inside the watcher's timeout. When the run
    so far plus the verification budget would cross it, the pass skips
    and says so. A local run carries no budget variable and never
    refuses for time.
    """
    text = (environ if environ is not None else os.environ).get(
        WATCHER_BUDGET_ENV, "")
    if not text:
        return ""
    try:
        total = float(text)
    except ValueError:
        return ""
    elapsed = time.perf_counter() - run_started
    if total - elapsed >= VERIFY_TIMEOUT_SECONDS + VERIFY_MARGIN_SECONDS:
        return ""
    return (f"the run has used {format_elapsed(elapsed)} of the watcher's "
            f"{int(total)}s window, and the "
            f"{format_elapsed(VERIFY_TIMEOUT_SECONDS)} verification budget "
            "does not fit the rest")


def _skip_verification(reason: str, *, required: bool = False) -> None:
    print(f"   {'not verified' if required else 'skipped'}: {reason}.")
    board_row("FAIL" if required else "skip", VERIFY_STEP, reason)


def verify_assembly_pass(survey: Path, metadata_dir: Path, *,
                         consented_by_flag: bool,
                         run_started: float,
                         write_assembly: bool = False) -> None:
    """The verification run, then the consented write-assembly change.

    Without --write-assembly the pass is the verification run alone and
    behaves exactly as before. With the flag, the amendment runs after
    the verification on every exit path, so the shipped do-files carry
    the real save even when Stata is missing or the run was declined.
    """
    try:
        _verify_assembly_run(survey, metadata_dir,
                             consented_by_flag=consented_by_flag,
                             run_started=run_started)
    finally:
        if write_assembly:
            write_assembly_step(survey, metadata_dir)


def assembly_save_path(metadata_dir: Path) -> Path:
    """Where the consented save lands: <out>/assembly/assembled_survey.dta."""
    return Path(metadata_dir).parent / ASSEMBLY_DIRNAME / ASSEMBLY_SAVE_NAME


def apply_write_assembly(metadata_dir: Path) -> dict:
    """Replace the commented save with a real one in both do-files.

    The real save targets the assembly folder beside the metadata
    folder, never the raw Data folder. The guarded verification runner
    admits only tempfile saves, so the guarded measuring run itself
    still saves nothing; the amended files are for a person to run.
    Returns {"target", "amended", "already", "missing"}.
    """
    metadata_dir = Path(metadata_dir)
    target = assembly_save_path(metadata_dir)
    real_line = f'save "{target.as_posix()}", replace'
    outcome: dict = {"target": str(target), "amended": [], "already": [],
                     "missing": []}
    marker = COMMENTED_SAVE_HEAD + "\n" + COMMENTED_SAVE_LINE
    for name in (PROPOSED_DO_NAME, VERIFY_DO_NAME):
        path = metadata_dir / name
        if not path.is_file():
            outcome["missing"].append(name)
            continue
        text = path.read_text(encoding="utf-8")
        if real_line in text:
            outcome["already"].append(name)
            continue
        amended = text.replace(marker,
                               WRITE_ASSEMBLY_NOTE + "\n" + real_line, 1)
        if amended == text:
            outcome["missing"].append(name)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(amended, encoding="utf-8")
        outcome["amended"].append(name)
    return outcome


def write_assembly_step(survey: Path, metadata_dir: Path) -> None:
    """The consented amendment, with its own board row on every exit."""
    ui.step(WRITE_ASSEMBLY_STEP)
    metadata_dir = Path(metadata_dir)
    try:
        outcome = apply_write_assembly(metadata_dir)
    except OSError as exc:
        print(f"   the do-files could not be amended: {exc}")
        board_row("FAIL", WRITE_ASSEMBLY_STEP,
                  f"could not amend the do-files: {exc}")
        return
    amended = outcome["amended"]
    already = outcome["already"]
    if not amended and not already:
        print("   skipped: no proposed assembly do-file to amend.")
        board_row("skip", WRITE_ASSEMBLY_STEP,
                  "no proposed assembly do-file")
        return
    if amended:
        record_consent = _consent_recorder(metadata_dir, survey.name)
        record_consent("put the real assembly save into "
                       + ", ".join(amended), True,
                       consent_source="--write-assembly",
                       target=outcome["target"])
        for name in amended:
            print(f"   {name}: the save now targets {outcome['target']}.")
    for name in already:
        print(f"   {name}: already carries the real save.")
    print("   The guarded verification run itself saved nothing. Run the "
          "amended do-file to write the assembled dataset.")
    board_row("ok", WRITE_ASSEMBLY_STEP,
              f"{len(amended) + len(already)} do-file(s) carry the real "
              "save")


def _verify_assembly_run(survey: Path, metadata_dir: Path, *,
                         consented_by_flag: bool,
                         run_started: float) -> None:
    """Run DatasetAssembly_VERIFY.do and record what it measured.

    Free and local: no model call. The pass never stops the pipeline;
    every outcome, a failure and a timeout included, is written down
    and the run goes on.
    """
    ui.step(VERIFY_STEP)
    started = time.perf_counter()
    try:
        _remove_current_outputs(metadata_dir, (VERIFICATION_JSON, VERIFICATION_MD))
    except OSError as exc:
        board_row("FAIL", VERIFY_STEP, f"could not invalidate the prior result: {exc}")
        return
    verify_do = Path(metadata_dir) / VERIFY_DO_NAME
    if not verify_do.is_file():
        _skip_verification("no proposed assembly to verify: "
                           f"{VERIFY_DO_NAME} was not written")
        return
    stata_exe, _why = find_stata()
    if not stata_exe:
        _skip_verification("Stata was not found on this machine", required=consented_by_flag)
        return
    stata_exec, why_not = _load_stata_exec()
    if stata_exec is None:
        _skip_verification("the guarded Stata runner is not available "
                           f"yet ({why_not})", required=consented_by_flag)
        return
    budget_refusal = watcher_budget_refusal(run_started)
    if budget_refusal:
        _skip_verification(budget_refusal, required=consented_by_flag)
        return
    if consented_by_flag:
        print("   --verify-assembly was given; the flag is the consent.")
    else:
        approved = ask_to(
            "verify the proposed assembly by running it",
            [f"RUN {VERIFY_DO_NAME} in Stata against the real data.", "",
             "Free and local: no model call is made.",
             "The twin reads the raw datasets and saves nothing real;",
             "every save in it targets a tempfile, and the final save",
             "is a comment.",
             "The run is killed after "
             + format_elapsed(VERIFY_TIMEOUT_SECONDS)
             + " and the pipeline goes on."],
            "verify the proposed assembly (free, local)")
        if not approved:
            print("   skipped: not confirmed. Nothing was run.")
            board_row("skip", VERIFY_STEP, "not confirmed")
            return

    outcome: dict = {
        "generated_at": datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"),
        "survey": survey.name,
        "do_file": verify_do.name,
        "do_sha256": hashlib.sha256(verify_do.read_bytes()).hexdigest(),
        "timeout_seconds": VERIFY_TIMEOUT_SECONDS,
        "steps": [],
        "failure": None,
    }
    relationships = load_json(Path(metadata_dir) / "dataset_relationships.json")
    if isinstance(relationships, dict) and relationships.get("assembly_skipped"):
        outcome["assembly_skipped"] = relationships["assembly_skipped"]
    try:
        # stata_exec.run_guarded runs the staged do-file under the
        # five-part guard (read-only Data, cwd in Work/stata_scratch,
        # the lint, the inventory, the kill on timeout). Its result
        # carries "exit" (informational), "log_path" (the full log,
        # streamed during the run so a kill keeps the evidence),
        # "log_tail", "timed_out", "refused", and "flagged_lines".
        result = stata_exec.run_guarded(
            survey, verify_do, stata_exe,
            timeout_seconds=VERIFY_TIMEOUT_SECONDS)
    except Exception as exc:  # noqa: BLE001 - the pipeline keeps going
        outcome["outcome"] = "error"
        outcome["error"] = f"{type(exc).__name__}: {exc}"
        result = None
    if result is not None and not isinstance(result, dict):
        outcome["outcome"] = "error"
        outcome["error"] = ("the runner returned "
                            f"{type(result).__name__}, not a dict")
        result = None
    if result is not None:
        log_text = ""
        if result.get("log_path"):
            try:
                log_text = Path(str(result["log_path"])).read_text(
                    encoding="utf-8", errors="replace")
            except OSError:
                log_text = ""
        if not log_text:
            log_text = str(result.get("log_tail") or "")
        parsed = parse_verify_log(log_text)
        outcome["steps"] = parsed["steps"]
        outcome["failure"] = parsed["failure"]
        if result.get("exit") is not None:
            outcome["exit_code"] = result.get("exit")
        if result.get("log_path"):
            outcome["log_path"] = str(result["log_path"])
        if result.get("error"):
            outcome["outcome"] = "error"
            outcome["error"] = str(result["error"])
        elif result.get("refused"):
            outcome["outcome"] = "refused"
            outcome["flagged"] = len(result.get("flagged_lines") or [])
        elif result.get("timed_out"):
            outcome["outcome"] = "timed_out"
        elif parsed["failure"] is not None:
            outcome["outcome"] = "failed"
        elif result.get("exit") != 0:
            outcome["outcome"] = "error"
            if result.get("exit") is None:
                outcome["error"] = "the runner did not report Stata process completion"
            else:
                outcome["error"] = (f"Stata exited with code {result['exit']}; "
                                    "the assembly run did not finish successfully")
        elif parsed["steps"]:
            outcome["outcome"] = "verified"
        else:
            outcome["outcome"] = "no_sentinel"

    if (outcome.get("assembly_skipped")
            and outcome.get("outcome") in {"verified", "no_sentinel"}):
        outcome["outcome"] = "partial"

    try:
        write_verification_sidecars(outcome, Path(metadata_dir))
    except OSError as exc:
        print(f"   the sidecars could not be written: {exc}")
        _remove_current_outputs(metadata_dir, (VERIFICATION_JSON, VERIFICATION_MD))
        board_row("FAIL", "assembly verification reports", f"could not write results: {exc}")

    # The measurements go into the data log. RunLog.record never raises.
    log = runlog.RunLog(Path(metadata_dir), "data", survey.name)
    for step in outcome["steps"]:
        log.record("merge_verified", do_file=verify_do.name, **step)
    if outcome.get("failure") is not None:
        failure = outcome["failure"]
        log.record("merge_failed", outcome="failed", do_file=verify_do.name,
                   r_code=failure.get("r_code"), error=failure.get("line"),
                   meaning=failure.get("meaning"))

    mark, finding = verification_row(outcome)
    for step in outcome["steps"]:
        print(f"   {step['set']} step {step['step']}: "
              f"{step_result_words(step)}")
    if outcome["outcome"] == "failed":
        print(f"   {failure_words(outcome['failure'])}")
    elif outcome["outcome"] == "timed_out":
        print("   not verified: timed out after "
              + format_elapsed(VERIFY_TIMEOUT_SECONDS) + ".")
    elif outcome["outcome"] == "refused":
        print(f"   {finding}. See {VERIFICATION_MD}.")
    board_row(mark, VERIFY_STEP, finding,
              format_elapsed(time.perf_counter() - started))


# -- the dataset interpretation step ----------------------------------------
# The static relationships check is free and sees only value shapes. When
# it leaves CONSIDER datasets in separate groups, a model can read the
# survey's own documents and propose keys. The proposals are hypotheses
# only: the static check measures every one, and a proposal that fails
# the measurement creates no edge. The call is billable, so it runs after
# one typed yes, or after the --interpret-live flag, which is the consent.

INTERPRET_STEP = "dataset interpretation"
INTERPRETATION_JSON = "dataset_interpretation.json"
INTERPRETATION_MD = "dataset_interpretation.md"
HYPOTHESES_JSON = "interpretation_hypotheses.json"

RELATIONSHIP_OUTPUTS = (
    "dataset_relationships.json", "dataset_relationships.md",
    "DatasetAssembly_PROPOSED.do", VERIFY_DO_NAME,
    VERIFICATION_JSON, VERIFICATION_MD,
)


def _remove_current_outputs(metadata_dir: Path, names) -> None:
    """Invalidate only replaceable results; keep caches and append-only logs."""
    for name in names:
        (Path(metadata_dir) / name).unlink(missing_ok=True)


def _emit_relationships_in_process(title: str, survey: Path,
                                   metadata_dir: Path,
                                   hypotheses_path: Path | None,
                                   excluded: dict[str, str]) -> int:
    """The emission that honors the session's set-aside ruling.

    Only analyze() takes the excluded mapping; the child process's
    command line has no flag for it. So this run calls the module in
    the prep process and mirrors the command line's own order: read
    the hypotheses, analyze, write the two do-files and the reports,
    record the run entry, print the terminal report. The caller's
    error discipline is unchanged: an exception here reaches the
    same handler a failed child process feeds.
    """
    ui.step(title)
    sys.stdout.flush()
    module, why_not = _load_step_module("dataset_relationships",
                                        "relationships")
    if module is None:
        print("   the relationships module would not load "
              f"({why_not}).")
        return 1
    hypotheses = None
    if hypotheses_path is not None:
        loaded = json.loads(
            Path(hypotheses_path).read_text(encoding="utf-8"))
        hypotheses = (loaded.get("hypotheses")
                      if isinstance(loaded, dict) else loaded)
        if not isinstance(hypotheses, list):
            print("   the hypotheses file must hold a JSON list of "
                  "hypothesis objects.")
            return 2
    stata_dir = _find_stata_dir(survey)
    if stata_dir is None:
        print("   no .dta files under Data/Stata; nothing to relate.")
        module.write_reports({"datasets": [], "merge_sets": [],
                              "appends": [], "links": [],
                              "searched_candidates": [], "issues": []},
                             metadata_dir)
        return 0
    result = module.analyze(stata_dir, hypotheses=hypotheses,
                            excluded=excluded)
    Path(metadata_dir).mkdir(parents=True, exist_ok=True)
    do_path = module.write_assembly_do(result, metadata_dir, stata_dir)
    verify_path = (module.write_assembly_do(result, metadata_dir,
                                            stata_dir, profile="verify")
                   if do_path else None)
    module.write_reports(result, metadata_dir)
    try:
        counts = {d["verdict"]: 0 for d in result["datasets"]}
        for d in result["datasets"]:
            counts[d["verdict"]] += 1
        runlog.RunLog(Path(metadata_dir), "data", survey.name).record(
            "run", check="Dataset relationships",
            files=len(result["datasets"]),
            considered=counts.get("CONSIDER"),
            superseded=counts.get("SUPERSEDED"),
            dismissed=counts.get("DISMISS"),
            unreadable=counts.get("UNREADABLE"),
            issues=len(result["issues"]) or None)
    except Exception:  # noqa: BLE001 - a log must never stop the check
        pass
    module.terminal_report(result)
    print(f"\nSee {Path(metadata_dir) / 'dataset_relationships.md'}")
    if do_path:
        print(f"Proposed assembly: {do_path} (a proposal; its save is "
              "commented out)")
    if verify_path:
        print(f"Verification twin: {verify_path} (the same assembly, "
              "emitted to measure; its save is commented out)")
    return 0


def _run_relationships(survey: Path, metadata_dir: Path, *,
                       hypotheses: Path | None = None,
                       excluded: dict[str, str] | None = None
                       ) -> tuple[int, dict]:
    """Only a successful run's new report can feed another stage.

    ``excluded`` is the agent session's set-aside ruling, one reason
    per file name; only the agent path passes it. With the mapping the
    emission runs in process, because only analyze() accepts it.
    Without it, absent or empty, the child process runs exactly as
    before.
    """
    cmd = [str(CODES / "relationships" / "dataset_relationships.py"),
           str(survey), "--out", str(metadata_dir)]
    if hypotheses is not None:
        cmd += ["--hypotheses", str(hypotheses)]
    title = MEASURE_STEP if hypotheses is not None else "dataset relationships"
    try:
        _remove_current_outputs(metadata_dir, RELATIONSHIP_OUTPUTS)
        if excluded:
            code = _emit_relationships_in_process(title, survey,
                                                  metadata_dir,
                                                  hypotheses, excluded)
        else:
            code = run_step(title, cmd)
        if code == 0:
            report = load_json(Path(metadata_dir) / "dataset_relationships.json")
            if (isinstance(report, dict)
                    and isinstance(report.get("datasets"), list)
                    and isinstance(report.get("merge_sets"), list)):
                return 0, report
            print(f"   {title} produced no valid current report.")
            code = 1
    except Exception as exc:  # a failed step must not expose partial outputs
        print(f"   {title} failed: {type(exc).__name__}: {exc}")
        code = 1
    _remove_current_outputs(metadata_dir, RELATIONSHIP_OUTPUTS)
    return code, {}

# The second relationships run, the one that measures the hypotheses.
# One name for its banner and its board row.
MEASURE_STEP = "dataset relationships (measured)"

# One row per status that applies nothing: (mark, short finding, full
# sentence). The sentences mirror the label step's statuses. The pipeline
# continues on every one, and the shapes verdict stands.
INTERPRET_STATUS_ROWS = {
    "no_readable_documents": (
        "skip", "no readable documents",
        "no readable documents, so no model call was made"),
    "model_call_failed": (
        "FAIL", "the model call failed",
        "the model call failed; nothing was applied, and the shapes "
        "verdict stands"),
    "model_output_invalid": (
        "FAIL", "the model answer failed the schema",
        "the model's answer failed the schema; nothing was applied, and "
        "the shapes verdict stands"),
    "nothing_proposed": (
        "ok", "nothing proposed",
        "the model proposed no relationship; the shapes verdict stands"),
}


def interpretation_status_row(status: str) -> tuple[str, str, str]:
    """(mark, short finding, full sentence) for a run that applied nothing.

    Call it for a failure status, an empty answer, or a proposals_ready
    answer that carried no usable hypothesis.
    """
    row = INTERPRET_STATUS_ROWS.get(status)
    if row is not None:
        return row
    if status == "proposals_ready":
        return ("review", "no usable hypothesis",
                "the answer carried no usable hypothesis; the shapes "
                "verdict stands")
    return ("review", f"status {status or 'missing'}",
            "the interpretation returned status "
            f"{status or 'missing'}; the shapes verdict stands")


def consider_components(report: dict) -> int:
    """The number of connected components in the CONSIDER graph.

    Each merge set in the relationships report is one component over the
    measured links, and a one-member set counts. An append group joins
    its sets, because a measured append already relates its datasets,
    and the offer is only for what stays unrelated.
    """
    labels = [g.get("set") for g in report.get("merge_sets") or []
              if g.get("set")]
    parent = {label: label for label in labels}

    def find(label: str) -> str:
        while parent[label] != label:
            parent[label] = parent[parent[label]]
            label = parent[label]
        return label

    for append in report.get("appends") or []:
        group = [s for s in append.get("sets") or [] if s in parent]
        for other in group[1:]:
            parent[find(other)] = find(group[0])
    return len({find(label) for label in labels})


def interpretation_question(components: int) -> str:
    """The consent question, asked once. A decline logs these exact words."""
    if components >= 2:
        state = (f"The shape check left {components} groups of datasets "
                 "unconnected.")
    else:
        state = ("The shape check connected every dataset on its own.")
    return (state + " Ask the model to read the documents and interpret "
            "each dataset and the relationships between them? This is a "
            "billable call: at most one model call for the whole survey, "
            "plus the adapter's own retry budget.")


def relationships_screen(code: int, report: dict, step_name: str,
                         elapsed: str = "") -> None:
    """The board row for one relationships run.

    The free run and the hypothesis-measuring re-run both report
    through this one path, so the two rows read the same way.
    """
    rows_ = report.get("datasets", [])
    if code != 0 or not rows_:
        board_row("FAIL" if code != 0 else "skip", step_name,
                  f"exited with code {code}" if code != 0
                  else "nothing to relate")
        return
    dismissed = sum(1 for d in rows_ if d["verdict"] == "DISMISS")
    superseded = sum(1 for d in rows_ if d["verdict"] == "SUPERSEDED")
    unreadable = sum(1 for d in rows_ if d["verdict"] == "UNREADABLE")
    set_aside = sum(1 for d in rows_ if d["verdict"] == "set_aside")
    issues = len(report.get("issues", []))
    finding = (f"{len(rows_)} datasets, {dismissed} to dismiss, "
               f"{superseded} superseded, {issues} issue(s)")
    if unreadable:
        finding += f", {unreadable} unreadable"
    if set_aside:
        # Only the agent session sets a file aside, so the phrase
        # appears on the agent-measured row alone; every other row
        # keeps today's exact wording.
        finding += f", {set_aside} set aside by the agent"
    board_row("FAIL" if unreadable else
              "review" if dismissed or superseded or issues else "ok",
              step_name, finding, elapsed)


def _load_interpret_module():
    """(the interpretation module, why there is none).

    interpret_datasets is built beside the relationships check and may
    not be on this machine yet. The step skips with the honest sentence
    instead of crashing the pipeline.
    """
    relationships_dir = str(CODES / "relationships")
    sys.path.insert(0, relationships_dir)
    try:
        import interpret_datasets  # noqa: PLC0415
        return interpret_datasets, ""
    except Exception as exc:  # noqa: BLE001 - a missing module is a skip
        return None, f"{type(exc).__name__}: {exc}"
    finally:
        while relationships_dir in sys.path:
            sys.path.remove(relationships_dir)


def _build_interpretation_adapter(interp, backend: str):
    """The adapter the interpretation spends through.

    The interpretation module carries its own build_adapter when it can.
    The label step's builder is the fallback, because both steps ride
    the same doc-review adapter stack.
    """
    build = getattr(interp, "build_adapter", None)
    if build is not None:
        return build(backend)
    varprofile_dir = str(CODES / "varprofile")
    sys.path.insert(0, varprofile_dir)
    try:
        import propose_from_documents  # noqa: PLC0415
        return propose_from_documents.build_adapter(backend)
    finally:
        while varprofile_dir in sys.path:
            sys.path.remove(varprofile_dir)


def _find_stata_dir(survey: Path) -> Path | None:
    """The Data/Stata folder the relationships step analyzed."""
    from survey_paths import find_stata_dir

    return find_stata_dir(survey)


def _write_hypotheses_file(path: Path, hypotheses: list[dict]) -> None:
    """Write the hypotheses through a temporary file and one rename.

    The measuring re-run reads this file. The rename is one step, so
    the re-run sees the whole file or no file, never a half-written one.
    """
    payload = {
        "generated_at": datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"),
        "hypotheses": hypotheses,
    }
    handle = tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="\n", dir=path.parent,
        prefix=f".{path.name}.", suffix=".tmp", delete=False)
    temporary = Path(handle.name)
    try:
        with handle:
            handle.write(json.dumps(payload, indent=2) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def _remove_stale_interpretation(metadata_dir: Path) -> None:
    """Remove an earlier run's interpretation outputs after a decline.

    The remove_stale_outputs doctrine: a declined run must not leave
    yesterday's proposals standing as if they were today's.
    """
    _remove_current_outputs(metadata_dir,
                            (INTERPRETATION_JSON, INTERPRETATION_MD, HYPOTHESES_JSON))


def _record_investigations(metadata_dir: Path, hypotheses: list[dict],
                           report: dict,
                           source: str = "interpretation") -> None:
    """Write the measured proposals into merge_investigations.json.

    survey_tools owns the record. record_interpretation_results takes
    the hypotheses joined with what the measurement said, and
    survey_tools._measured_results builds that join from the measured
    report, so both the chat verb and this pipeline record one way.
    ``source`` stamps each entry: "interpretation" for the one-call
    step, "agent" for the assembly agent, so the record says who
    proposed the key. The parts are new there and may not be on this
    machine yet; the honest sentence covers the gap, and a record
    fault never stops the pipeline.
    """
    try:
        import survey_tools  # noqa: PLC0415
    except Exception as exc:  # noqa: BLE001 - a missing module is a skip
        print("   the proposals were not recorded in "
              "merge_investigations.json: survey_tools would not load "
              f"({type(exc).__name__}: {exc}).")
        return
    recorder = getattr(survey_tools, "record_interpretation_results", None)
    join = getattr(survey_tools, "_measured_results", None)
    if recorder is None or join is None:
        print("   the proposals were not recorded in "
              "merge_investigations.json: survey_tools does not carry "
              "the interpretation record yet.")
        return
    try:
        reply = recorder(Path(metadata_dir),
                         join(hypotheses, report,
                              accepted_sources=(source,)),
                         source=source)
    except Exception as exc:  # noqa: BLE001 - a record fault is not a crash
        print("   the proposals could not be recorded in "
              f"merge_investigations.json: {type(exc).__name__}: {exc}.")
        return
    if reply:
        print(f"   {reply}")


def interpretation_pass(survey: Path, metadata_dir: Path,
                        backend: str | None, report: dict, *,
                        live_flag: bool | None) -> None:
    """Offer one billable interpretation of the datasets.

    The offer fires on every survey with two or more CONSIDER datasets:
    the model reads the documents and interprets each dataset and the
    relationships between them, whether or not the shape check already
    connected them. On a yes the model proposes key hypotheses,
    the pass writes them to a file, and the relationships check runs
    once more to MEASURE them; a proposal the measurement rejects
    creates no edge. A model failure leaves the current shape results
    available. A failed measuring run clears them and its assembly files,
    so verification cannot consume an older result.
    """
    ui.step(INTERPRET_STEP)
    metadata_dir = Path(metadata_dir)
    try:
        _remove_stale_interpretation(metadata_dir)
    except OSError as exc:
        board_row("FAIL", INTERPRET_STEP, f"could not invalidate the prior result: {exc}")
        return
    if live_flag is False:
        print("   skipped: --no-interpret was given. No model call was "
              "made.")
        board_row("skip", INTERPRET_STEP, "--no-interpret was given")
        return
    if not report.get("merge_sets"):
        print("   skipped: the relationships report holds no CONSIDER "
              "dataset, so there is nothing to interpret.")
        board_row("skip", INTERPRET_STEP, "nothing to interpret")
        return
    datasets = sum(len(g.get("members") or [])
                   for g in report.get("merge_sets") or [])
    if datasets < 2:
        print("   skipped: only one CONSIDER dataset, so there is no "
              "relationship to interpret.")
        board_row("skip", INTERPRET_STEP, "only one dataset")
        return
    components = consider_components(report)
    if backend is None:
        print("   not run: no model backend.")
        board_row("FAIL" if live_flag is True else "skip", INTERPRET_STEP, "no model backend")
        return
    interp, why_not = _load_interpret_module()
    if interp is None:
        print("   skipped: the interpretation module is not available "
              f"yet ({why_not}).")
        board_row("FAIL" if live_flag is True else "skip", INTERPRET_STEP, "module not available")
        return
    stata_dir = _find_stata_dir(survey)
    if stata_dir is None:
        print("   skipped: no .dta under Data/Stata.")
        board_row("skip", INTERPRET_STEP, "no .dta under Data/Stata")
        return

    try:
        consent_log = runlog.RunLog(metadata_dir, "data", survey.name)
    except Exception:  # noqa: BLE001
        consent_log = None

    def record_consent(question: str, approved: bool) -> None:
        # RunLog.record never raises, so a log fault cannot stop the offer.
        if consent_log is not None:
            consent_log.record("consent", actor="person",
                               outcome="done" if approved else "declined",
                               answer="yes" if approved else "no",
                               question=question)

    question = interpretation_question(components)
    if live_flag is True:
        print("   --interpret-live was given; the flag is the consent.")
    else:
        # The same shape as ask_to, drawn by hand for one reason: ask_to
        # reads EOF as a no, and a no here is logged as a person's
        # decline. EOF must stay unlogged, so the two are told apart.
        ui.confirm_panel("billable model call: dataset interpretation",
                         [question, "", CONSENT_CONTRACT])
        try:
            answer = ui.ask("  Type yes to ask the model: ")
        except EOFError:
            print("   skipped: no keyboard, and --interpret-live did "
                  "not arrive. No model call was made.")
            board_row("skip", INTERPRET_STEP, "no keyboard and no flag")
            return
        if not ui.is_yes(answer):
            print("   skipped: not confirmed. No model call was made.")
            record_consent(question, False)
            _remove_stale_interpretation(metadata_dir)
            board_row("skip", INTERPRET_STEP, "not confirmed")
            return
        record_consent(question, True)

    started = time.perf_counter()
    try:
        adapter = _build_interpretation_adapter(interp, backend)
    except Exception as exc:  # noqa: BLE001 - the pipeline keeps going
        print(f"   FAILED to start: {type(exc).__name__}: {exc}. No "
              "model call was made, and the shapes verdict stands.")
        board_row("FAIL", INTERPRET_STEP,
                  f"could not start: {type(exc).__name__}")
        return
    try:
        result = interp.run_interpretation(stata_dir, metadata_dir,
                                           adapter, survey)
    except Exception as exc:  # noqa: BLE001 - the pipeline keeps going
        print(f"   FAILED: {type(exc).__name__}: {exc}. Nothing was "
              "applied, and the shapes verdict stands.")
        _remove_stale_interpretation(metadata_dir)
        board_row("FAIL", INTERPRET_STEP, f"failed: {type(exc).__name__}")
        return
    if not isinstance(result, dict):
        print("   FAILED: run_interpretation returned "
              f"{type(result).__name__}, not a dict. The shapes verdict "
              "stands.")
        _remove_stale_interpretation(metadata_dir)
        board_row("FAIL", INTERPRET_STEP, "bad result shape")
        return

    status = str(result.get("status") or "")
    hypotheses = [h for h in (result.get("hypotheses") or [])
                  if isinstance(h, dict)]
    sure = sum(1 for h in hypotheses if h.get("certainty") == "sure")
    calls = result.get("calls_made")
    log = runlog.RunLog(metadata_dir, "data", survey.name)
    # The fields runlog's interpretation sentence renders, one shape
    # for the chat verb and this pipeline.
    log_fields = {"status": status or None,
                  "datasets": len(report.get("datasets") or []),
                  "proposals": len(hypotheses), "sure": sure,
                  "unsure": len(hypotheses) - sure,
                  "cache_hits": result.get("cache_hits"),
                  "calls_made": calls}

    if status != "proposals_ready" or not hypotheses:
        mark, short, sentence = interpretation_status_row(status)
        print(f"   {sentence}.")
        failed = status in ("model_call_failed", "model_output_invalid")
        log.record("interpretation",
                   outcome="failed" if failed else "done", **log_fields)
        board_row(mark, INTERPRET_STEP, short,
                  format_elapsed(time.perf_counter() - started))
        return

    if calls is not None:
        print(f"   {calls} model call(s) made.")
    print(f"   {len(hypotheses)} hypothesis(es) proposed ({sure} sure, "
          f"{len(hypotheses) - sure} unsure). The static check measures "
          "every one before any edge is made.")
    hyp_file = metadata_dir / HYPOTHESES_JSON
    try:
        _write_hypotheses_file(hyp_file, hypotheses)
    except OSError as exc:
        print(f"   the hypotheses file could not be written: {exc}. "
              "Nothing was measured, and the shapes verdict stands.")
        board_row("FAIL", INTERPRET_STEP, "hypotheses file not written")
        return
    code, new_report = _run_relationships(survey, metadata_dir, hypotheses=hyp_file)
    print("   the measuring run reads the .dta files a second time; "
          "that cost buys the measurement.")
    relationships_screen(code, new_report, MEASURE_STEP)
    if code != 0:
        print("   the measuring run failed, so nothing was recorded. "
              "No current assembly is available to verify.")
        _remove_stale_interpretation(metadata_dir)
        log.record("interpretation", outcome="failed", measured=0,
                   **log_fields)
        board_row("FAIL", INTERPRET_STEP,
                  f"the measuring run exited with code {code}",
                  format_elapsed(time.perf_counter() - started))
        return
    block = new_report.get("hypotheses") or {}
    for line in block.get("lines") or []:
        print(f"   {line}")
    confirmed = int(block.get("confirmed") or 0)
    rejected = int(block.get("rejected") or 0)
    log.record("interpretation", confirmed=confirmed, rejected=rejected,
               **log_fields)
    _record_investigations(metadata_dir, hypotheses, new_report)
    board_row("ok" if confirmed else "review", INTERPRET_STEP,
              f"{len(hypotheses)} proposed, {confirmed} confirmed, "
              f"{rejected} rejected",
              format_elapsed(time.perf_counter() - started))


# -- the applicability sweep, the assembly session, the finalize -------------
# Two billable stages behind their own consent, one integrated order.
# Stage 1 sweeps the open GLD concepts onto each dataset's labelled
# variables, one call per dataset, and writes a triage: the skim for
# the session. Stage 2 runs one three-phase agent session (relevance,
# assembly, pinning) over that triage; analyze() stays the sole judge
# and emitter. After the emission, the finalize step writes the final
# variable_applicability.json once, so a sure acceptance outside the
# assembly membership is reopened, never shipped as accepted. Both
# stages check their own window gate and print the numbers they
# checked.

APPLICABILITY_STEP = "find variables for GLD"
APPLICABILITY_JSON = "variable_applicability.json"
APPLICABILITY_MD = "variable_applicability.md"
APPLICABILITY_TRIAGE_JSON = "applicability_triage.json"
APPLICABILITY_OUTPUTS = (APPLICABILITY_JSON, APPLICABILITY_MD,
                         APPLICABILITY_TRIAGE_JSON)
# Stage 1 needs this much window time per pending call. The pending
# calls are counted as the .dta files; the cache is not probed before
# consent, so a cached re-run may need far less.
APPLICABILITY_SECONDS_PER_CALL = 2 * 60

FINALIZE_STEP = "applicability finalize"

AGENT_STEP = "assembly agent"
AGENT_MEASURE_STEP = "dataset relationships (agent-measured)"
AGENT_JSON = "assembly_agent.json"
AGENT_MD = "assembly_agent.md"
AGENT_JOURNAL_JSON = "assembly_agent_journal.json"
AGENT_HYPOTHESES_JSON = "agent_hypotheses.json"
AGENT_OUTPUTS = (AGENT_JSON, AGENT_MD, AGENT_JOURNAL_JSON,
                 AGENT_HYPOTHESES_JSON)
# The agent gate: the session budget, the emission estimate, and one
# minute of margin. 30 + 35 + 1 = 66 minutes. The verification pass
# keeps its own gate.
AGENT_BUDGET_SECONDS = 30 * 60
EMISSION_ESTIMATE_SECONDS = 35 * 60
AGENT_MARGIN_SECONDS = 60


def _keyboard_available() -> bool:
    """Whether a person can type a consent at this terminal.

    A run with no interactive stdin cannot answer the typed-yes
    question, so the two new offers skip unlogged, the same way EOF at
    the prompt is an unlogged skip. The tests replace this probe.
    """
    try:
        return bool(sys.stdin) and sys.stdin.isatty()
    except Exception:  # noqa: BLE001 - a broken stdin is no keyboard
        return False


def _consent_recorder(metadata_dir: Path, survey_name: str):
    """A record(question, approved, **details) closure over the data log.

    RunLog.record never raises, so a log fault cannot stop an offer.
    """
    try:
        log = runlog.RunLog(Path(metadata_dir), "data", survey_name)
    except Exception:  # noqa: BLE001
        log = None

    def record(question: str, approved: bool, **details) -> None:
        if log is not None:
            log.record("consent", actor="person",
                       outcome="done" if approved else "declined",
                       answer="yes" if approved else "no",
                       question=question, **details)
    return record


def _load_step_module(name: str, folder: str):
    """(the named step module, why there is none).

    The module lives beside the other steps and may not be on this
    machine yet; the caller skips with the honest sentence instead of
    crashing the pipeline. The loader removes only a path entry it
    added itself, so another module's insertion survives.
    """
    step_dir = str(CODES / folder)
    inserted = step_dir not in sys.path
    if inserted:
        sys.path.insert(0, step_dir)
    try:
        return __import__(name), ""
    except Exception as exc:  # noqa: BLE001 - a missing module is a skip
        return None, f"{type(exc).__name__}: {exc}"
    finally:
        if inserted:
            try:
                sys.path.remove(step_dir)
            except ValueError:
                pass


def stage_budget_refusal(run_started: float, need_seconds: float,
                         environ: dict | None = None) -> str:
    """Why a stage does not fit the watcher's window, or "".

    The sentence carries both checked numbers, so the board row and the
    digest can report which stage was refused and why. A local run has
    no budget variable and is never refused for time.
    """
    text = (environ if environ is not None else os.environ).get(
        WATCHER_BUDGET_ENV, "")
    if not text:
        return ""
    try:
        total = float(text)
    except ValueError:
        return ""
    remaining = total - (time.perf_counter() - run_started)
    if remaining >= need_seconds:
        return ""
    return (f"{max(int(remaining // 60), 0)} minutes remain, "
            f"the stage needs {int(-(-need_seconds // 60))}")


def agent_budget_refusal(run_started: float,
                         environ: dict | None = None) -> str:
    """The agent gate: 30 min session + 35 min emission + 60 s margin."""
    return stage_budget_refusal(
        run_started,
        AGENT_BUDGET_SECONDS + EMISSION_ESTIMATE_SECONDS
        + AGENT_MARGIN_SECONDS,
        environ)


def applicability_question(datasets: int, gapped: int) -> str:
    """The sweep consent question. A decline logs these exact words."""
    text = ("Use AI to suggest which survey variables can supply GLD "
            "fields, such as age, sex and wages?\n\n"
            "Result: suggested matches for review. These help the next "
            "step choose which datasets to use and combine.\n\n"
            f"Cost: {datasets} dataset(s) found. Allow one paid request "
            "per dataset. Saved answers can reduce this; retries may "
            "add paid requests.")
    if gapped:
        text += (f"\n\nThe earlier label check flagged {gapped} dataset(s) "
                 "for review, before label filling.")
    text += ("\n\nAvailable proposed variable labels are used too, "
             "including ones you have not written to the workbook.\n\n"
             "Sent to the model: survey and dataset names, GLD field "
             "definitions, variable names and labels, category codes "
             "and labels, counts and format summaries. Individual "
             "survey responses stay on this computer.")
    return text


def applicability_row(result: dict) -> tuple[str, str]:
    """(mark, finding) for the variable applicability board row."""
    status = str(result.get("status") or "")
    counts = result.get("counts") or {}
    if status == "no_schema":
        return "skip", "no GLD field definitions were found"
    if status == "no_datasets":
        return "skip", "no datasets have a variable profile to check"
    if status == "all_calls_failed":
        return "FAIL", f"failed on all {counts.get('datasets', 0)} dataset(s)"
    finding = (f"GLD fields: {counts.get('closed', 0)} matched, "
               f"{counts.get('provisional', 0)} uncertain, "
               f"{counts.get('open', 0)} without a match "
               f"({counts.get('concepts', 0)} checked)")
    failures = len(result.get("failures") or [])
    conflicts = len(result.get("conflicts") or [])
    unprofiled = len(result.get("skipped_datasets") or [])
    if failures:
        finding += f", {failures} dataset call(s) FAILED"
    if conflicts:
        finding += f", {conflicts} conflict(s)"
    if unprofiled:
        finding += f", {unprofiled} dataset(s) without a profile"
    review = bool(failures or conflicts or unprofiled
                  or counts.get("provisional"))
    return ("review" if review else "ok"), finding


def _applicability_acceptances(result: dict) -> list[dict]:
    """The winning acceptance per concept, in the workbook writer's shape.

    The writer needs concept, dataset and variable on one flat entry.
    A closed or provisional concept carries exactly one winning
    acceptance, so the workbook holds one target per row.
    """
    entries: list[dict] = []
    for concept in result.get("concepts") or []:
        if not isinstance(concept, dict):
            continue
        acceptance = concept.get("acceptance")
        if (isinstance(acceptance, dict)
                and concept.get("status") in ("closed", "provisional")):
            entries.append({"concept": concept.get("concept"), **acceptance})
    return entries


def _write_applicability_workbook(survey: Path, result: dict) -> str:
    """Fill the machine rows of the harmonizer workbook, or say why not.

    Returns one short phrase for the board finding, or "" when there is
    no acceptance to write. workbook_applicability touches only the
    machine states; a human decision is never overwritten.
    """
    acceptances = _applicability_acceptances(result)
    if not acceptances:
        return ""
    writer, why_not = _load_step_module("workbook_applicability",
                                        "varprofile")
    if writer is None:
        print(f"   the workbook writer is not available yet ({why_not}).")
        return "workbook not written"
    finder, why_not = _load_step_module("workbook_labels", "varprofile")
    if finder is None:
        print(f"   the workbook finder is not available yet ({why_not}).")
        return "workbook not written"
    try:
        books = finder.find_workbooks(survey)
    except Exception as exc:  # noqa: BLE001 - a scan fault is not a crash
        print(f"   the workbook scan failed: {type(exc).__name__}: {exc}")
        return "workbook not written"
    if not books:
        print("   no harmonizer workbook under this survey's Work folder; "
              "the acceptances stay in the report.")
        return "no workbook to fill"
    if len(books) > 1:
        print(f"   {len(books)} harmonizer workbooks found, so none was "
              "chosen; the acceptances stay in the report.")
        return "several workbooks; none written"
    try:
        outcome = writer.apply(books[0], acceptances)
    except Exception as exc:  # noqa: BLE001 - a write fault is not a crash
        print(f"   the workbook write failed: {type(exc).__name__}: {exc}")
        return "workbook write failed"
    filled = len(outcome.get("changes") or [])
    kept = len(outcome.get("kept_human") or [])
    print(f"   {books[0].name}: {filled} row(s) filled, "
          f"{kept} human decision(s) kept.")
    return f"{filled} workbook row(s) filled"


def applicability_sweep_pass(survey: Path, metadata_dir: Path,
                             backend: str | None, *,
                             live_flag: bool | None,
                             label_gaps: list,
                             run_started: float) -> dict | None:
    """Offer the billable applicability sweep: one call per dataset.

    The model maps the open GLD concepts onto each dataset's labelled
    variables, first match accepted. The sweep is the skim for the
    assembly session: the module writes applicability_triage.json and
    its own runlog entry, and this pass returns the triage for the
    session and the finalize step. The final variable_applicability
    files are NOT written here; finalize_applicability_pass writes
    them once, after the emission. This pass owns the consent, the
    window gate, and a board row on every exit path. It returns None
    on every skip, decline, refusal or failure.
    """
    ui.step(APPLICABILITY_STEP)
    metadata_dir = Path(metadata_dir)
    try:
        _remove_current_outputs(metadata_dir, APPLICABILITY_OUTPUTS)
    except OSError as exc:
        board_row("FAIL", APPLICABILITY_STEP,
                  f"could not invalidate the prior result: {exc}")
        return None
    if live_flag is False:
        print("   skipped: --no-applicability was given. No model call "
              "was made.")
        board_row("skip", APPLICABILITY_STEP, "--no-applicability was given")
        return None
    stata_dir = _find_stata_dir(survey)
    datasets = sorted(stata_dir.glob("*.dta")) if stata_dir else []
    if not datasets:
        print("   skipped: no .dta under Data/Stata.")
        board_row("skip", APPLICABILITY_STEP, "no .dta under Data/Stata")
        return None
    if backend is None:
        print("   not run: no model backend.")
        board_row("FAIL" if live_flag is True else "skip",
                  APPLICABILITY_STEP, "no model backend")
        return None
    step_mod, why_not = _load_step_module("variable_applicability",
                                          "varprofile")
    if step_mod is None:
        print("   skipped: the applicability module is not available "
              f"yet ({why_not}).")
        board_row("FAIL" if live_flag is True else "skip",
                  APPLICABILITY_STEP, "module not available")
        return None
    refusal = stage_budget_refusal(
        run_started, len(datasets) * APPLICABILITY_SECONDS_PER_CALL)
    if refusal:
        print(f"   skipped: {refusal}.")
        board_row("skip", APPLICABILITY_STEP, refusal)
        return None

    record_consent = _consent_recorder(metadata_dir, survey.name)
    question = applicability_question(len(datasets), len(label_gaps))
    if live_flag is True:
        print("   --applicability-live was given; the flag is the consent.")
        record_consent(question, True,
                       consent_source="--applicability-live")
    else:
        # The same shape as ask_to, drawn by hand for one reason: ask_to
        # reads EOF as a no, and a no here is logged as a person's
        # decline. EOF must stay unlogged, so the two are told apart.
        if not _keyboard_available():
            print("   skipped: no keyboard, and --applicability-live did "
                  "not arrive. No model call was made.")
            board_row("skip", APPLICABILITY_STEP, "no keyboard and no flag")
            return None
        ui.confirm_panel("paid AI check: find variables for GLD",
                         [*question.splitlines(), "", CONSENT_CONTRACT])
        try:
            answer = ui.ask("  Type yes to find matching variables: ")
        except (EOFError, OSError):
            print("   skipped: no keyboard, and --applicability-live did "
                  "not arrive. No model call was made.")
            board_row("skip", APPLICABILITY_STEP, "no keyboard and no flag")
            return None
        if not ui.is_yes(answer):
            print("   skipped: not confirmed. No model call was made.")
            record_consent(question, False)
            _remove_current_outputs(metadata_dir, APPLICABILITY_OUTPUTS)
            board_row("skip", APPLICABILITY_STEP, "not confirmed")
            return None
        record_consent(question, True)

    started = time.perf_counter()
    try:
        adapter = step_mod.build_adapter(backend)
    except Exception as exc:  # noqa: BLE001 - the pipeline keeps going
        print(f"   FAILED to start: {type(exc).__name__}: {exc}. No "
              "model call was made.")
        board_row("FAIL", APPLICABILITY_STEP,
                  f"could not start: {type(exc).__name__}")
        return None
    try:
        result = step_mod.run_sweep(stata_dir, metadata_dir, adapter)
    except Exception as exc:  # noqa: BLE001 - the pipeline keeps going
        print(f"   FAILED: {type(exc).__name__}: {exc}. Nothing was "
              "applied.")
        _remove_current_outputs(metadata_dir, APPLICABILITY_OUTPUTS)
        board_row("FAIL", APPLICABILITY_STEP,
                  f"failed: {type(exc).__name__}")
        return None
    if not isinstance(result, dict):
        print("   FAILED: run_sweep returned "
              f"{type(result).__name__}, not a dict.")
        _remove_current_outputs(metadata_dir, APPLICABILITY_OUTPUTS)
        board_row("FAIL", APPLICABILITY_STEP, "bad result shape")
        return None

    calls = result.get("calls_made") or 0
    hits = result.get("cache_hits") or 0
    print(f"   {calls} dataset request(s) attempted; "
          f"{hits} saved answer(s) reused. Retries are not counted here.")
    usage_rows = [c for c in (result.get("calls") or [])
                  if isinstance(c, dict)]
    tokens_in = sum(int(c.get("input_tokens") or 0) for c in usage_rows)
    tokens_out = sum(int(c.get("output_tokens") or 0) for c in usage_rows)
    if tokens_in or tokens_out:
        print(f"   tokens: {tokens_in:,} in, {tokens_out:,} out.")
    mark, finding = applicability_row(result)
    if result.get("status") not in {"no_schema", "no_datasets", "all_calls_failed"}:
        print("   Matches are suggestions for review, not approved GLD mappings.")
    board_row(mark, APPLICABILITY_STEP, finding,
              format_elapsed(time.perf_counter() - started))
    return result


def static_membership(report: dict) -> list[str]:
    """The datasets the current static assembly holds.

    A dataset is in the assembly when its merge set has two or more
    members, or when an append joins its set to another; that is the
    membership the emitted do-file assembles. When the report proposes
    no assembly at all, every merge-set member stands on its own and
    stays. A dismissed or superseded dataset sits in no merge set, so
    it is never a member.
    """
    merge_sets = [g for g in report.get("merge_sets") or []
                  if isinstance(g, dict)]
    appended: set[str] = set()
    for append in report.get("appends") or []:
        if isinstance(append, dict):
            appended.update(str(s) for s in append.get("sets") or [])
    names: list[str] = []
    for group in merge_sets:
        members = [str(m) for m in group.get("members") or []]
        if len(members) > 1 or str(group.get("set")) in appended:
            names.extend(m for m in members if m not in names)
    if names:
        return names
    return [str(m) for g in merge_sets for m in g.get("members") or []]


def session_membership(session: dict) -> dict:
    """The finalize membership from one agent session result.

    The datasets are the relevance ruling's keep and bridge files. The
    renames come from the session's pin entries: an entry whose
    post-assembly name differs from its source column records the
    settled merge's rename for that column.
    """
    relevance = session.get("relevance") or {}
    datasets = ([str(n) for n in relevance.get("keep") or []]
                + [str(n) for n in relevance.get("bridge") or []])
    pins_block = session.get("pins") or {}
    renames: list[dict[str, str]] = []
    for entry in ((pins_block.get("pass_through") or [])
                  + (pins_block.get("pinned") or [])):
        if not isinstance(entry, dict):
            continue
        post = str(entry.get("post_assembly_column") or "")
        column = str(entry.get("column") or "")
        if post and column and post != column:
            rename = {"in": str(entry.get("dataset") or ""),
                      "from": column, "to": post}
            if rename not in renames:
                renames.append(rename)
    return {"datasets": datasets, "renames": renames}


def session_exclusions(session: dict) -> dict[str, str]:
    """The emission's excluded mapping from one agent session result.

    One entry per set_aside file: the file name and the agent's stated
    evidence, read from the relevance ruling's files entries. The
    submit validation refuses an empty evidence string, so the entry
    normally carries the agent's own words. A name that stands only in
    the bare set_aside list gets a plain fallback, so the exclusion
    still happens and the report still says who decided.
    """
    relevance = session.get("relevance") or {}
    out: dict[str, str] = {}
    for entry in relevance.get("files") or []:
        if not isinstance(entry, dict):
            continue
        if str(entry.get("ruling")) != "set_aside":
            continue
        name = str(entry.get("file") or "")
        if name:
            out[name] = (str(entry.get("evidence") or "").strip()
                         or "no recorded evidence")
    for name in relevance.get("set_aside") or []:
        out.setdefault(str(name), "no recorded evidence")
    return out


def session_pins(session: dict) -> list[dict]:
    """The finalize pins from one agent session result.

    Only the agent's own pinned entries become pins. A pass-through
    acceptance stays the sweep's and needs no pin; finalize passes it
    through untouched. The pin's column is the post-assembly name,
    as finalize expects.
    """
    pins_block = session.get("pins") or {}
    out: list[dict] = []
    for entry in pins_block.get("pinned") or []:
        if not isinstance(entry, dict):
            continue
        out.append({
            "concept": str(entry.get("concept") or ""),
            "column": str(entry.get("post_assembly_column")
                          or entry.get("column") or ""),
            "dataset": str(entry.get("dataset") or ""),
            "evidence": str(entry.get("evidence") or ""),
        })
    return out


def session_row(result: dict, confirmed: int,
                rejected: int) -> tuple[str, str]:
    """(mark, finding) for the assembly session board row.

    The finding names the three phases: the files kept, the links
    proven, and the concepts pinned. An unresolved concept or a
    session with no confirmed link needs review.
    """
    relevance = result.get("relevance") or {}
    pins_block = result.get("pins") or {}
    bridge = len(relevance.get("bridge") or [])
    kept = len(relevance.get("keep") or []) + bridge
    aside = len(relevance.get("set_aside") or [])
    links = len(result.get("hypotheses") or [])
    pinned = len(pins_block.get("pinned") or [])
    passed = len(pins_block.get("pass_through") or [])
    unresolved = len(pins_block.get("unresolved") or [])
    finding = (f"{kept} file(s) kept ({bridge} as bridge), "
               f"{aside} set aside; {links} link(s) proven, "
               f"{confirmed} confirmed, {rejected} rejected; "
               f"{pinned} concept(s) pinned, {passed} passed through, "
               f"{unresolved} unresolved")
    mark = "ok" if confirmed and not unresolved else "review"
    return mark, finding


def _amend_board_finding(step: str, phrase: str) -> None:
    """Append one phrase to the newest board row of a step.

    The summary board prints once, at the end of the run, so a later
    stage may extend an earlier row's finding. The workbook write
    lands on the sweep row this way when no finalize row appears.
    """
    for index in range(len(_PREP_BOARD) - 1, -1, -1):
        mark, name, finding, elapsed = _PREP_BOARD[index]
        if name == step:
            _PREP_BOARD[index] = (mark, name, f"{finding}; {phrase}",
                                  elapsed)
            return


def finalize_applicability_pass(survey: Path, metadata_dir: Path,
                                triage: dict | None, membership,
                                pins: list[dict] | None) -> None:
    """Write the final variable_applicability files ONCE, then the
    workbook rows.

    ``membership`` names the datasets the current assembly holds, in
    the shape variable_applicability.finalize accepts. ``pins`` are
    the agent's phase 3 decisions; ``pins=None`` is the deterministic
    fallback. finalize reopens a sure sweep acceptance whose dataset
    is outside the membership; the concept keeps its evidence under
    reopened_out_of_assembly and is never written as accepted. The
    finalize board row appears when a concept was reopened or a pin
    was dropped, and says review. With no triage this pass does
    nothing: no sweep ran, so there is nothing to finalize.
    """
    if triage is None:
        return
    ui.step(FINALIZE_STEP)
    metadata_dir = Path(metadata_dir)
    step_mod, why_not = _load_step_module("variable_applicability",
                                          "varprofile")
    if step_mod is None:
        print("   not finalized: the applicability module is not "
              f"available ({why_not}). The triage stands alone.")
        board_row("FAIL", FINALIZE_STEP, "module not available")
        return
    try:
        result = step_mod.finalize(triage, membership, pins, metadata_dir)
    except Exception as exc:  # noqa: BLE001 - the pipeline keeps going
        print(f"   FAILED: {type(exc).__name__}: {exc}. The final "
              "applicability file was not written.")
        board_row("FAIL", FINALIZE_STEP, f"failed: {type(exc).__name__}")
        return
    if not isinstance(result, dict):
        print(f"   FAILED: finalize returned {type(result).__name__}, "
              "not a dict.")
        board_row("FAIL", FINALIZE_STEP, "bad result shape")
        return
    block = result.get("membership") or {}
    reopened = block.get("reopened_out_of_assembly") or []
    dropped = block.get("pins_dropped") or []
    counts = result.get("counts") or {}
    print(f"   membership: {len(block.get('datasets') or [])} "
          f"dataset(s) in the assembly, "
          f"{len(block.get('dropped_datasets') or [])} outside it; "
          f"{int(counts.get('pinned') or 0)} pin(s) applied.")
    for entry in reopened:
        print(f"   {entry.get('concept')}: the sweep accepted "
              f"{entry.get('variable')} in {entry.get('dataset')}, but "
              "that dataset is not in the assembly. The concept is "
              "reopened for review; the evidence stays in the report.")
    for entry in dropped:
        print(f"   pin dropped: {entry.get('pin')} ({entry.get('note')}).")
    phrase = ""
    if str(result.get("status")) == "applicability_ready":
        phrase = _write_applicability_workbook(survey, result)
    if reopened or dropped:
        finding = (f"{len(reopened)} concept(s) reopened out of the "
                   "assembly")
        if dropped:
            finding += f", {len(dropped)} pin(s) dropped"
        if phrase:
            finding += f"; {phrase}"
        board_row("review", FINALIZE_STEP, finding)
    elif phrase:
        _amend_board_finding(APPLICABILITY_STEP, phrase)


def _remove_stale_agent(metadata_dir: Path) -> None:
    """Remove an earlier run's agent outputs, interpretation included.

    The agent path replaces the interpretation, so a prior run's
    interpretation sidecars must not stand as if they were current.
    """
    _remove_current_outputs(metadata_dir, AGENT_OUTPUTS)
    _remove_stale_interpretation(metadata_dir)


def agent_question(datasets: int, module) -> str:
    """The stage 2 consent question. A decline logs these exact words."""
    requests = getattr(module, "AGENT_REQUEST_CAP", 40)
    minutes = int(getattr(module, "AGENT_BUDGET_SECONDS",
                          AGENT_BUDGET_SECONDS)) // 60
    return (f"run the three-phase assembly session over {datasets} "
            f"datasets? Billable: at most {requests} model requests in "
            f"{minutes} minutes; every payload carries aggregates only")


def agent_ceiling_lines(module, datasets: int) -> list[str]:
    """The honest panel: the ceilings the agent session runs under."""
    requests = getattr(module, "AGENT_REQUEST_CAP", 40)
    merges = getattr(module, "TEST_MERGE_CAP", 40)
    chains = getattr(module, "ASSEMBLE_CAP", 3)
    minutes = int(getattr(module, "AGENT_BUDGET_SECONDS",
                          AGENT_BUDGET_SECONDS)) // 60
    return [f"RUN the three-phase assembly session over {datasets} "
            "datasets: relevance, assembly, pinning.",
            "",
            f"Billable ceilings: at most {requests} model requests, "
            f"{merges} test_merge calls, {chains} assemble_and_count "
            f"calls, and {minutes} minutes of session time.",
            "Every tool payload carries aggregates only: names, labels,",
            "counts, and format descriptors. No data cell value, minimum,",
            "maximum, mean or median leaves the machine.",
            "The agent proposes; the static measurement judges every key",
            "before any edge is made."]


def assembly_agent_pass(survey: Path, metadata_dir: Path,
                        backend: str | None, *,
                        live_flag: bool | None,
                        run_started: float,
                        triage: dict | None = None
                        ) -> tuple[bool, dict | None]:
    """Offer the three-phase assembly session, and emit through it.

    The session reads the sweep ``triage`` and runs relevance,
    assembly and pinning in one billable sitting. Returns (emitted,
    session). ``emitted`` True means the agent path ran the emission,
    so the caller skips today's static path; ``session`` is the
    run_session result when that emission succeeded, or None when it
    failed. (False, None) covers every skip, decline, refusal, empty
    answer, missing ruling, and failure; the caller then takes today's
    exact path (the static run, the interpretation offer, and the
    verification pass), and the finalize step falls back to the static
    membership with no pins.
    """
    ui.step(AGENT_STEP)
    metadata_dir = Path(metadata_dir)
    try:
        _remove_stale_agent(metadata_dir)
    except OSError as exc:
        board_row("FAIL", AGENT_STEP,
                  f"could not invalidate the prior result: {exc}")
        return False, None
    if live_flag is False:
        print("   skipped: --no-assemble was given. No model call was made.")
        board_row("skip", AGENT_STEP, "--no-assemble was given")
        return False, None
    stata_dir = _find_stata_dir(survey)
    datasets = sorted(stata_dir.glob("*.dta")) if stata_dir else []
    if len(datasets) < 2:
        print("   skipped: fewer than 2 datasets, so there is nothing "
              "to assemble.")
        board_row("skip", AGENT_STEP, "fewer than 2 datasets")
        return False, None
    if backend is None:
        print("   not run: no model backend.")
        board_row("FAIL" if live_flag is True else "skip", AGENT_STEP,
                  "no model backend")
        return False, None
    refusal = agent_budget_refusal(run_started)
    if refusal:
        print(f"   skipped: {refusal}.")
        board_row("skip", AGENT_STEP, refusal)
        return False, None
    agent_mod, why_not = _load_step_module("assembly_agent",
                                           "relationships")
    if agent_mod is None:
        print("   skipped: the assembly agent module is not available "
              f"yet ({why_not}).")
        board_row("FAIL" if live_flag is True else "skip", AGENT_STEP,
                  "module not available")
        return False, None

    record_consent = _consent_recorder(metadata_dir, survey.name)
    question = agent_question(len(datasets), agent_mod)
    if live_flag is True:
        print("   --assemble-live was given; the flag is the consent.")
        record_consent(question, True, consent_source="--assemble-live")
    else:
        # The same shape as ask_to, drawn by hand for one reason: ask_to
        # reads EOF as a no, and a no here is logged as a person's
        # decline. EOF must stay unlogged, so the two are told apart.
        if not _keyboard_available():
            print("   skipped: no keyboard, and --assemble-live did not "
                  "arrive. No model call was made.")
            board_row("skip", AGENT_STEP, "no keyboard and no flag")
            return False, None
        ui.confirm_panel("billable model calls: the assembly session",
                         [*agent_ceiling_lines(agent_mod, len(datasets)),
                          "", CONSENT_CONTRACT])
        try:
            answer = ui.ask("  Type yes to run the agent: ")
        except (EOFError, OSError):
            print("   skipped: no keyboard, and --assemble-live did not "
                  "arrive. No model call was made.")
            board_row("skip", AGENT_STEP, "no keyboard and no flag")
            return False, None
        if not ui.is_yes(answer):
            print("   skipped: not confirmed. No model call was made.")
            record_consent(question, False)
            _remove_stale_agent(metadata_dir)
            board_row("skip", AGENT_STEP, "not confirmed")
            return False, None
        record_consent(question, True)

    started = time.perf_counter()
    provider = "company" if backend == "wb_gateway" else "anthropic"
    try:
        result = agent_mod.run_session(survey, metadata_dir,
                                       triage=triage,
                                       provider=provider,
                                       stata_dir=stata_dir)
    except Exception as exc:  # noqa: BLE001 - the fallback path runs
        print(f"   FAILED: {type(exc).__name__}: {exc}. The static path "
              "runs instead.")
        board_row("FAIL", AGENT_STEP, f"failed: {type(exc).__name__}")
        return False, None
    if not isinstance(result, dict):
        print(f"   FAILED: run_session returned {type(result).__name__}, "
              "not a dict. The static path runs instead.")
        board_row("FAIL", AGENT_STEP, "bad result shape")
        return False, None

    status = str(result.get("status") or "")
    hypotheses = [dict(h) for h in (result.get("hypotheses") or [])
                  if isinstance(h, dict)]
    requests = result.get("requests")
    usage = result.get("usage") or {}
    print(f"   {requests if requests is not None else 0} model "
          "request(s) made; tokens: "
          f"{int(usage.get('input_tokens') or 0):,} in, "
          f"{int(usage.get('output_tokens') or 0):,} out.")
    log = runlog.RunLog(metadata_dir, "data", survey.name)
    log_fields = {"status": status or None, "requests": requests,
                  "hypotheses": len(hypotheses),
                  "salvaged": bool(result.get("salvaged"))}

    if status not in ("submitted", "partial_from_journal") or not hypotheses:
        reason = (str(result.get("reason") or "")
                  or f"status {status or 'missing'}")
        print(f"   {reason}. The static path runs instead.")
        failed = status == "agent_failed"
        log.record("assembly_agent",
                   outcome="failed" if failed else "done", **log_fields)
        board_row("FAIL" if failed else
                  "ok" if status == "agent_empty" else "review",
                  AGENT_STEP, reason,
                  format_elapsed(time.perf_counter() - started))
        return False, None

    if result.get("salvaged"):
        print(f"   {len(hypotheses)} unsure hypothesis(es) salvaged from "
              "the journal.")
    for hyp in hypotheses:
        hyp["source"] = "agent"
    hyp_file = metadata_dir / AGENT_HYPOTHESES_JSON
    try:
        _write_hypotheses_file(hyp_file, hypotheses)
    except OSError as exc:
        print(f"   the hypotheses file could not be written: {exc}. The "
              "static path runs instead.")
        log.record("assembly_agent", outcome="failed", **log_fields)
        board_row("FAIL", AGENT_STEP, "hypotheses file not written")
        return False, None
    exclusions = session_exclusions(result)
    code, new_report = _run_relationships(survey, metadata_dir,
                                          hypotheses=hyp_file,
                                          excluded=exclusions or None)
    relationships_screen(code, new_report, AGENT_MEASURE_STEP)
    if code != 0:
        print("   the emission run failed, so nothing was recorded. "
              "No current assembly is available to verify.")
        hyp_file.unlink(missing_ok=True)
        log.record("assembly_agent", outcome="failed", measured=0,
                   **log_fields)
        board_row("FAIL", AGENT_STEP,
                  f"the emission run exited with code {code}",
                  format_elapsed(time.perf_counter() - started))
        return True, None
    block = new_report.get("hypotheses") or {}
    for line in block.get("lines") or []:
        print(f"   {line}")
    confirmed = int(block.get("confirmed") or 0)
    rejected = int(block.get("rejected") or 0)
    log.record("assembly_agent", confirmed=confirmed, rejected=rejected,
               **log_fields)
    _record_investigations(metadata_dir, hypotheses, new_report,
                           source="agent")
    mark, finding = session_row(result, confirmed, rejected)
    board_row(mark, AGENT_STEP, finding,
              format_elapsed(time.perf_counter() - started))
    return True, result


CLASSIFICATION_STEP = "classify dataset relationships"
CLASSIFICATION_OUTPUTS = ("relationship-classification.json", "relationship-classification.md",
                          "relationship-classification-journal.json")
CLASSIFICATION_SECONDS = 10 * 60
RELATIONSHIP_PLAN_STEP = "understand and group datasets"
ASSEMBLY_EXECUTE_STEP = "build dataset assembly"
ASSEMBLED_MAPPING_STEP = "find GLD variables in assembled data"


def _assembly_issues(result: dict) -> None:
    issues = sorted(result.get("issues") or [],
                    key=lambda item: 0 if isinstance(item, dict) and item.get("severity") == "blocking" else 1)
    for issue in issues[:8]:
        if isinstance(issue, dict):
            print(f"   {issue.get('severity', 'review')}: {issue.get('message', '')}",
                  flush=True)
        else:
            print(f"   {issue}", flush=True)
    if len(issues) > 8:
        print(f"   {len(issues) - 8} more issue(s); see the saved plan and assembly reports.", flush=True)


def _retire_assembly_for_classification(metadata_dir: Path) -> None:
    """Keep previous data files, but retire success from a different workflow."""
    assembly_dir = metadata_dir.parent / "assembly"
    errors = []
    for name, method, markers in (
        ("assembly_plan", "invalidate_outputs", ("assembly-manifest.json",)),
        ("assembly_artifacts", "invalidate", ("assembly-stata.json", "DatasetAssembly.do", "assembly-stata.md")),
    ):
        if not any((assembly_dir / marker).exists() or (assembly_dir / marker).is_symlink()
                   for marker in markers):
            continue
        module, reason = _load_step_module(name, "relationships")
        try:
            if module is None:
                raise ValueError(reason)
            options = {"preserve_script": True} if name == "assembly_artifacts" else {}
            getattr(module, method)(assembly_dir, **options)
        except (OSError, ValueError) as exc:
            errors.append(f"{name}: {exc}")
    if errors:
        raise ValueError("; ".join(errors))
    _remove_current_outputs(metadata_dir, (
        "relationship-plan.json", "relationship-plan.md", "relationship-agent.json",
        "relationship-agent-journal.json", "assembled-applicability.json",
        "assembled-applicability.md", "merge_investigations.json",
        *APPLICABILITY_OUTPUTS, *AGENT_OUTPUTS, *RELATIONSHIP_OUTPUTS))
    _remove_stale_interpretation(metadata_dir)
    scoped = metadata_dir / "assembled-applicability"
    for filename in ("variable_applicability.json", "variable_applicability.md",
                     "assembly_lineage.md", "variable_completeness.json",
                     "variable_completeness.csv", "variable_completeness.md"):
        for previous in scoped.rglob(filename):
            previous.unlink()


def _show_classification(result: dict) -> None:
    """Present file roles before the judgment, then decisions needing review."""
    report = result["classification"]
    datasets = report.get("datasets", [])
    facts = {row["file"]: row for row in report.get("inventory", [])}
    ids = {name: f"D{index:02d}" for index, name in enumerate(
        sorted(row["file"] for row in datasets), 1)}

    def short(text, limit=160):
        text = " ".join(str(text or "").split())
        return text if len(text) <= limit else text[:limit - 3] + "..."

    def files(names):
        return ", ".join(ids.get(name, name) for name in names)

    if datasets:
        rows = []
        for dataset in sorted(datasets, key=lambda row: row["file"]):
            name = dataset["file"]
            measured = facts.get(name, {})
            rows.append([ids[name], name, short(dataset.get("description", "Unknown")),
                         dataset.get("period", "Unknown"),
                         str(measured.get("rows")) if measured.get("rows") is not None else "-",
                         str(measured.get("variable_count")) if measured.get("variable_count") is not None else "-"])
        ui.flat_table(["ID", "Dataset", "Type / contents", "Period", "Rows", "Vars"], rows,
                      title="Dataset inventory")
    judgment = report.get("overall_judgment")
    if judgment:
        print("   Overall judgment: " + str(judgment["classification"]).replace("_", " "))
        print("   " + short(judgment["basis"], 240))

    rows = []
    for group in report["relationships"]:
        kind = str(group.get("classification", "uncertain")).replace("_", " ")
        if kind == "combination":
            components = dict.fromkeys(str(part["classification"]).replace("_", " ")
                                       for part in group.get("components", []))
            kind += ": " + " + ".join(components)
        rows.append([group.get("name", ""), kind, files(group.get("files", [])),
                     short(group.get("basis", ""))])
    ui.flat_table(["Group", "Relationship", "Files", "Basis"], rows)

    releases = report.get("release_relationships", [])
    if releases:
        ui.flat_table(["Special case", "Files", "Preferred release", "Evidence status", "Basis"], [
            [item["kind"].replace("_", " "), files(item["files"]),
             ids.get(item.get("preferred_file"), item.get("preferred_file")) or "Not established",
             item["certainty"], short(item["basis"])]
            for item in releases], title="Release and combined-file flags")
        print("   A combined-file flag does not verify coverage of its original files.")

    masters = []
    for group in report["relationships"]:
        master = group.get("master_recommendation")
        if master:
            name = master.get("file")
            masters.append([group["name"], f"{ids.get(name, '')} {name}".strip() if name else "Deferred",
                            master["criterion"].replace("_", " "), short(master["basis"])])
    if masters:
        ui.flat_table(["Group", "Recommended master", "Criterion", "Why"], masters)
        print("   The master is a starting-file recommendation; other samples remain accounted for.")
        for group in report["relationships"]:
            check = group.get("master_recommendation", {}).get("employment_topic_check")
            if check:
                print(f"   {group['name']}: {short(check, 240)}")

    findings = report.get("shared_variable_findings", [])
    if findings:
        retained = sum(item.get("recommendation") == "retain_master" for item in findings)
        review = [item for item in findings if item.get("recommendation") != "retain_master"]
        print(f"   Shared-variable checks: {retained} support keeping the master; "
              f"{len(review)} need review or remain unverified.")
        if review:
            ui.flat_table(["Files", "Variable", "Values", "Recommendation"], [
                [files([item["master"], item["using"]]), item.get("variable", item.get("name", "")),
                 item.get("status", "unverified"), item.get("recommendation", "unverified").replace("_", " ")]
                for item in review[:12]], title="Shared variables needing attention")
            if len(review) > 12:
                print(f"   {len(review) - 12} more shared-variable findings are in the saved report.")
    print("   Full filenames, evidence and review details: relationship-classification.md")
    print("   Assembly is a separate follow-up decision.")


def classification_pass(survey: Path, metadata_dir: Path, backend: str | None,
                        *, live_flag: bool | None, run_started: float,
                        durable_out_root: Path | None = None,
                        workbook_path: Path | str | None = None,
                        profiles_ready: bool = True,
                        consent_source: str = "--classify-live") -> dict | None:
    """Describe relationships and evidence; leave assembly decisions to a human."""
    ui.step(CLASSIFICATION_STEP)
    try:
        _remove_current_outputs(metadata_dir, CLASSIFICATION_OUTPUTS)
        _retire_assembly_for_classification(metadata_dir)
    except (OSError, ValueError) as exc:
        error = display_path_text(exc, metadata_dir.parent,
                                  durable_out_root or metadata_dir.parent)
        board_row("FAIL", CLASSIFICATION_STEP, f"could not retire previous reports: {error}")
        return {"status": "failed", "classification": None}
    if not profiles_ready:
        board_row("skip", CLASSIFICATION_STEP, "the current profile build failed; rebuild it before classifying")
        return None
    if live_flag is False:
        board_row("skip", CLASSIFICATION_STEP, "relationship classification was disabled")
        return None
    stata_dir = _find_stata_dir(survey)
    datasets = sorted(stata_dir.glob("*.dta")) if stata_dir else []
    reason = "no raw Stata datasets found" if not datasets else "no model backend" if backend is None else ""
    if reason:
        board_row("FAIL" if live_flag else "skip", CLASSIFICATION_STEP, reason)
        return {"status": "failed", "classification": None} if live_flag else None
    module, why_not = _load_step_module("classification_agent", "relationships")
    if module is None:
        board_row("FAIL", CLASSIFICATION_STEP, f"module unavailable: {why_not}")
        return {"status": "failed", "classification": None}
    refusal = stage_budget_refusal(run_started, CLASSIFICATION_SECONDS)
    if refusal:
        board_row("FAIL" if live_flag else "skip", CLASSIFICATION_STEP, refusal)
        return {"status": "failed", "classification": None} if live_flag else None
    question = (
        f"Use AI to describe how these {len(datasets)} datasets relate?\n\n"
        "It reads variable labels and survey documents, then classifies groups "
        "as modular, rotation panel, pooled cross-section, a combination, or uncertain. "
        "Questionnaire modules and supporting code/name lookup files are distinguished.\n\n"
        "You receive a dataset table, an overall judgment, flags for revised or "
        "combined files, and a recommended master with its selection criteria. "
        "Shared variables can be compared locally when the identifiers are "
        "documented; otherwise their values remain unverified. "
        "This step does not search for merge keys or combine datasets. A human "
        "decides how to proceed; assembly can be requested separately.\n\n"
        "This uses paid model requests, with checkpoints at 16 requests or 10 minutes. "
        "An active request may finish after a checkpoint. The model sees metadata, "
        "workbook label sources, document text and aggregate comparison counts; "
        "individual responses stay local."
    )
    record = _consent_recorder(metadata_dir, survey.name)
    if live_flag is True:
        record(question, True, consent_source=consent_source)
    else:
        if not _keyboard_available():
            board_row("skip", CLASSIFICATION_STEP, "no keyboard and no --classify-live")
            return None
        ui.confirm_panel("paid AI check: classify dataset relationships",
                         [*question.splitlines(), "", CONSENT_CONTRACT])
        try:
            approved = ui.is_yes(ui.ask("  Type yes to classify the relationships: "))
        except (EOFError, OSError):
            approved = False
        record(question, approved)
        if not approved:
            board_row("skip", CLASSIFICATION_STEP, "not confirmed")
            return None
    started = time.perf_counter()
    try:
        labels, why_not = _load_step_module("workbook_metadata", "varprofile")
        if labels is None:
            raise ValueError(f"Workbook metadata reader unavailable: {why_not}")
        snapshot = labels.load_metadata(survey, workbook_path=workbook_path,
            output_roots=(durable_out_root or metadata_dir.parent, metadata_dir.parent))
        labels.assert_unchanged(snapshot)
        result = module.run_session(survey, metadata_dir, stata_dir=stata_dir,
            provider="company" if backend == "wb_gateway" else "anthropic",
            workbook_metadata=snapshot, budget_seconds=CLASSIFICATION_SECONDS)
        labels.assert_unchanged(snapshot)
    except Exception as exc:
        # A changed workbook cannot leave a classification marked current.
        try:
            module.invalidate(metadata_dir)
        except (OSError, ValueError):
            board_row("FAIL", CLASSIFICATION_STEP,
                      "could not invalidate the classification report; its result must not be used")
        board_row("FAIL", CLASSIFICATION_STEP, f"{type(exc).__name__}: classification did not complete",
                  format_elapsed(time.perf_counter() - started))
        return {"status": "failed", "classification": None}
    report = result.get("classification") if isinstance(result, dict) else None
    if (not isinstance(result, dict) or result.get("status") not in {"classified", "needs_review"}
            or not isinstance(report, dict) or not report.get("relationships")):
        board_row("FAIL", CLASSIFICATION_STEP, "no current classification; see relationship-classification.md",
                  format_elapsed(time.perf_counter() - started))
        return {"status": "failed", "classification": None}
    _show_classification(result)
    board_row("review" if result["status"] == "needs_review" else "ok", CLASSIFICATION_STEP,
              f"{len(report['relationships'])} group(s) described; assembly was not requested",
              format_elapsed(time.perf_counter() - started))
    return result


def relationship_first_pass(survey: Path, metadata_dir: Path, backend: str | None,
                            *, live_flag: bool | None,
                            run_started: float,
                            durable_out_root: Path | None = None,
                            workbook_path: Path | str | None = None) -> dict | None:
    """Understand every source, validate an explicit plan, then publish data.

    None means the optional agent was skipped; a failed/blocked result means
    it ran but did not establish a safe assembly. That result must never be
    replaced by heuristic file selection or used for GLD variable matching.
    """
    ui.step(RELATIONSHIP_PLAN_STEP)
    assembly_dir = metadata_dir.parent / "assembly"
    # Retire completion receipts independently before cleanup can fail on a
    # locked report. One edited/unsafe artifact must not preserve the other's
    # old success marker for this run.
    engine, engine_error = _load_step_module("assembly_plan", "relationships")
    artifacts, artifact_error = _load_step_module("assembly_artifacts", "relationships")
    retirement_errors = []
    for module, method, detail in ((engine, "invalidate_outputs", engine_error),
                                    (artifacts, "invalidate", artifact_error)):
        try:
            if module is None:
                raise ValueError(f"Assembly module unavailable: {detail}")
            getattr(module, method)(assembly_dir)
        except (OSError, ValueError) as exc:
            retirement_errors.append(str(exc))
    if retirement_errors:
        board_row("FAIL", ASSEMBLY_EXECUTE_STEP,
                  "could not retire prior assembly: " + "; ".join(retirement_errors))
        return {"status": "failed", "outputs": []}
    try:
        _remove_current_outputs(metadata_dir, (
            "relationship-plan.json", "relationship-plan.md",
            "relationship-agent.json", "relationship-agent-journal.json",
            "assembled-applicability.json", "assembled-applicability.md",
            *APPLICABILITY_OUTPUTS, *AGENT_OUTPUTS, *RELATIONSHIP_OUTPUTS))
        # Preserve paid caches and workbook reviews, while retiring reports
        # about outputs from the previous run, including skipped/failed runs.
        scoped = metadata_dir / "assembled-applicability"
        for filename in ("variable_applicability.json", "variable_applicability.md",
                         "assembly_lineage.md", "variable_completeness.json",
                         "variable_completeness.csv", "variable_completeness.md"):
            for old in scoped.rglob(filename):
                old.unlink()
    except (OSError, ValueError) as exc:
        board_row("FAIL", ASSEMBLY_EXECUTE_STEP, f"could not retire prior reports: {exc}")
        return {"status": "failed", "outputs": []}
    stata_dir = _find_stata_dir(survey)
    datasets = sorted(stata_dir.glob("*.dta")) if stata_dir else []
    if not datasets:
        board_row("skip", RELATIONSHIP_PLAN_STEP, "no raw Stata datasets found")
        return None
    if live_flag is False:
        board_row("skip", RELATIONSHIP_PLAN_STEP, "--no-assemble was given")
        return None
    if backend is None:
        board_row("FAIL" if live_flag else "skip", RELATIONSHIP_PLAN_STEP,
                  "no model backend")
        return {"status": "failed", "outputs": []} if live_flag else None
    module, why_not = _load_step_module("relationship_agent", "relationships")
    if module is None:
        board_row("FAIL", RELATIONSHIP_PLAN_STEP, f"module unavailable: {why_not}")
        return {"status": "failed", "outputs": []}
    refusal = stage_budget_refusal(run_started, 30 * 60)
    if refusal:
        board_row("FAIL" if live_flag else "skip", RELATIONSHIP_PLAN_STEP, refusal)
        return {"status": "blocked", "outputs": []} if live_flag else None
    question = (
        f"Use AI to understand and combine {len(datasets)} survey datasets?\n\n"
        "It identifies modules, samples and periods, then proposes named groups "
        "with merge keys and append steps. Similar columns do not make a file "
        "redundant. Unclear relationships are reported for review.\n\n"
        "The tools test the full plan locally. A safe plan produces assembled "
        "datasets under Work; raw files stay unchanged. Separate populations "
        "or periods keep their source information.\n\n"
        "This uses paid model requests. The session has a 30-minute budget "
        "and monitors requests between turns; an active request may finish "
        "after that budget. Local assembly can take additional time.\n\n"
        "The model can read survey documents and receives dataset descriptions "
        "and aggregate test results. Workbook labels include their source and review "
        "status. Respondent rows are processed locally."
    )
    record = _consent_recorder(metadata_dir, survey.name)
    if live_flag is True:
        print("   --assemble-live authorizes the agent and local assembly.", flush=True)
        record(question, True, consent_source="--assemble-live")
    else:
        if not _keyboard_available():
            board_row("skip", RELATIONSHIP_PLAN_STEP, "no keyboard and no --assemble-live")
            return None
        ui.confirm_panel("paid AI check and local dataset assembly",
                         [*question.splitlines(), "", CONSENT_CONTRACT])
        try:
            approved = ui.is_yes(ui.ask("  Type yes to plan and build the assembly: "))
        except (EOFError, OSError):
            board_row("skip", RELATIONSHIP_PLAN_STEP, "no keyboard")
            return None
        record(question, approved)
        if not approved:
            board_row("skip", RELATIONSHIP_PLAN_STEP, "not confirmed")
            return None
    started = time.perf_counter()
    try:
        labels, why_not = _load_step_module("workbook_metadata", "varprofile")
        if labels is None:
            raise ValueError(f"Workbook metadata reader unavailable: {why_not}")
        snapshot = labels.load_metadata(survey, workbook_path=workbook_path,
            output_roots=(durable_out_root or metadata_dir.parent, metadata_dir.parent))
        labels.assert_unchanged(snapshot)
        proposed = module.run_session(
            survey, metadata_dir, stata_dir=stata_dir,
            provider="company" if backend == "wb_gateway" else "anthropic",
            workbook_metadata=snapshot)
        labels.assert_unchanged(snapshot)
    except Exception as exc:
        board_row("FAIL", RELATIONSHIP_PLAN_STEP,
                  f"{type(exc).__name__}: {exc}", format_elapsed(time.perf_counter() - started))
        return {"status": "failed", "outputs": []}
    if not isinstance(proposed, dict) or proposed.get("status") != "plan_ready":
        reason = (str(proposed.get("reason") or proposed.get("status"))
                  if isinstance(proposed, dict) else "invalid agent result")
        if isinstance(proposed, dict):
            _assembly_issues(proposed)
        board_row("FAIL", RELATIONSHIP_PLAN_STEP,
                  f"assembly not established: {reason}",
                  format_elapsed(time.perf_counter() - started))
        print("   Review relationship-plan.md; GLD matching will wait for an assembly.")
        return {"status": "blocked", "outputs": []}
    plan = proposed.get("plan")
    if not isinstance(plan, dict):
        board_row("FAIL", RELATIONSHIP_PLAN_STEP, "the agent returned no structured plan")
        return {"status": "failed", "outputs": []}
    preview = proposed.get("preview")
    if (not isinstance(preview, dict) or preview.get("status") != "ready"
            or not preview.get("source_fingerprints")):
        board_row("FAIL", RELATIONSHIP_PLAN_STEP,
                  "the plan has no ready preview tied to the current source files")
        return {"status": "failed", "outputs": []}
    if preview.get("workbook_metadata") != labels.metadata_reference(snapshot):
        board_row("FAIL", RELATIONSHIP_PLAN_STEP, "the plan preview does not match the current label workbook")
        return {"status": "failed", "outputs": []}
    board_row("ok", RELATIONSHIP_PLAN_STEP,
              f"{len(plan.get('groups') or [])} named operation(s); "
              f"{len(plan.get('outputs') or [])} planned output(s)",
              format_elapsed(time.perf_counter() - started))
    ui.step(ASSEMBLY_EXECUTE_STEP)
    started = time.perf_counter()
    print("   Rechecking the plan against the source files and building the outputs.",
          flush=True)
    try:
        labels.assert_unchanged(snapshot)
        metadata_issues = labels.coverage_issues(snapshot, plan.get("coverage_checks", []))
        metadata_issues += labels.assembly_issues(snapshot, preview)
        if any(issue["severity"] == "blocking" for issue in metadata_issues):
            _assembly_issues({"issues": metadata_issues})
            raise ValueError("Workbook definitions conflict across the proposed assembly")
        result = engine.execute_plan(
            plan, stata_dir, assembly_dir,
            expected_source_fingerprints=preview["source_fingerprints"],
            durable_output_dir=(durable_out_root / "assembly"
                                if durable_out_root else assembly_dir))
        labels.assert_unchanged(snapshot)
        actual_issues = labels.assembly_issues(snapshot, result)
        if any(issue["severity"] == "blocking" for issue in actual_issues):
            _assembly_issues({"issues": actual_issues})
            raise ValueError("Workbook definitions conflict in the assembled output")
        result.setdefault("issues", []).extend(actual_issues)
        result["_workbook_metadata"] = snapshot
        result["_plan"] = plan
    except Exception as exc:
        try:
            engine.invalidate_outputs(assembly_dir)
        except (OSError, ValueError):
            board_row("FAIL", ASSEMBLY_EXECUTE_STEP, "could not retire the assembly receipt")
        board_row("FAIL", ASSEMBLY_EXECUTE_STEP, f"{type(exc).__name__}: {exc}")
        return {"status": "failed", "outputs": []}
    if not isinstance(result, dict):
        board_row("FAIL", ASSEMBLY_EXECUTE_STEP, "invalid assembly result")
        return {"status": "failed", "outputs": []}
    _assembly_issues(result)
    if result.get("status") != "assembled" or not result.get("outputs"):
        board_row("FAIL", ASSEMBLY_EXECUTE_STEP,
                  "blocked; no current completed assembly",
                  format_elapsed(time.perf_counter() - started))
        return result
    rows = [[str(o.get("id")), str(o.get("rows")),
             str(len(o.get("columns") or [])), str(len(o.get("sources") or []))]
            for o in result["outputs"]]
    ui.flat_table(["Output", "Rows", "Variables", "Source files"], rows)
    print("   Files and source-column history: assembly/assembly-manifest.json")
    board_row("review" if result.get("issues") else "ok", ASSEMBLY_EXECUTE_STEP,
              f"{len(rows)} assembled output(s) written and checked",
              format_elapsed(time.perf_counter() - started))
    return result


def assembled_applicability_pass(survey: Path, metadata_dir: Path,
                                 backend: str | None, assembly: dict | None,
                                 *, live_flag: bool | None,
                                 durable_metadata_dir: Path | None = None) -> None:
    """Match actual assembled output columns, independently for every output."""
    ui.step(ASSEMBLED_MAPPING_STEP)
    if live_flag is False:
        board_row("skip", ASSEMBLED_MAPPING_STEP, "--no-applicability was given")
        return
    if not assembly or assembly.get("status") != "assembled" or not assembly.get("outputs"):
        board_row("FAIL" if live_flag is True else "skip", ASSEMBLED_MAPPING_STEP,
                  "no current completed assembly; raw-file matching was not run")
        return
    if backend is None:
        board_row("FAIL" if live_flag else "skip", ASSEMBLED_MAPPING_STEP,
                  "no model backend")
        return
    helper, reason = _load_step_module("assembled_applicability", "varprofile")
    matching, why_not = _load_step_module("variable_applicability", "varprofile")
    if helper is None or matching is None:
        board_row("FAIL", ASSEMBLED_MAPPING_STEP, f"module unavailable: {reason or why_not}")
        return
    count = len(assembly["outputs"])
    question = (
        f"Use AI to suggest GLD variables in the {count} assembled output(s)?\n\n"
        "Each output is checked independently, so a match in one sample "
        "does not hide another sample. The report records contributing raw "
        "files and columns. Suggestions go into a separate assembled-data "
        "workbook for review. Available workbook labels are used with their "
        "source and uncertainty; raw data are unchanged.\n\n"
        "Allow one paid request per output; saved answers may be reused and "
        "retries may add requests. The model receives names, labels, category "
        "definitions and profile summaries; individual responses stay local."
    )
    record = _consent_recorder(metadata_dir, survey.name)
    if live_flag is True:
        record(question, True, consent_source="--applicability-live")
    else:
        if not _keyboard_available():
            board_row("skip", ASSEMBLED_MAPPING_STEP, "no keyboard and no --applicability-live")
            return
        ui.confirm_panel("paid AI check: GLD variables after assembly",
                         [*question.splitlines(), "", CONSENT_CONTRACT])
        try:
            approved = ui.is_yes(ui.ask("  Type yes to find GLD variables: "))
        except (EOFError, OSError):
            board_row("skip", ASSEMBLED_MAPPING_STEP, "no keyboard")
            return
        record(question, approved)
        if not approved:
            board_row("skip", ASSEMBLED_MAPPING_STEP, "not confirmed")
            return
    started = time.perf_counter()
    try:
        result = helper.run(
            survey, metadata_dir, assembly, matching.build_adapter(backend),
            durable_metadata_dir=durable_metadata_dir or metadata_dir,
            workbook_metadata=assembly.get("_workbook_metadata"))
    except Exception as exc:
        board_row("FAIL", ASSEMBLED_MAPPING_STEP, f"{type(exc).__name__}: {exc}")
        return
    if not isinstance(result, dict):
        board_row("FAIL", ASSEMBLED_MAPPING_STEP, "invalid matching result")
        return
    _assembly_issues(result)
    status = result.get("status")
    board_row("ok" if status == "complete" else "FAIL", ASSEMBLED_MAPPING_STEP,
              f"{len(result.get('outputs') or [])} assembled output(s) checked; {status}",
              format_elapsed(time.perf_counter() - started))
    if result.get("workbook"):
        print(f"   Proposed mappings: {Path(result['workbook']).name}")


def run_relationship_workflow(args, survey: Path, metadata_dir: Path,
                              backend: str | None, run_started: float,
                              durable_out_root: Path | None = None,
                              *, profiles_ready: bool = True) -> None:
    if args.assemble_live is not True:
        live = getattr(args, "classify_live", None)
        source = "--classify-live"
        if live is None:
            live = args.interpret_live
            source = "--interpret-live"
        classification_pass(survey, metadata_dir, backend, live_flag=live,
                            run_started=run_started, durable_out_root=durable_out_root,
                            workbook_path=getattr(args, "workbook", None),
                            profiles_ready=profiles_ready, consent_source=source)
        return
    # This solver is available only when the user explicitly requests a follow-up.
    _remove_current_outputs(metadata_dir, CLASSIFICATION_OUTPUTS)
    assembly = relationship_first_pass(survey, metadata_dir, backend,
                                       live_flag=args.assemble_live,
                                       run_started=run_started,
                                       durable_out_root=durable_out_root,
                                       workbook_path=getattr(args, "workbook", None))
    if assembly is None:
        board_row("FAIL", ASSEMBLY_EXECUTE_STEP,
                  "the requested assembly did not run; no fallback solution was generated")
    elif assembly.get("status") == "assembled":
        board_row("skip", INTERPRET_STEP, "relationships were tested in the explicit plan")
        module, why_not = _load_step_module("assembly_artifacts", "relationships")
        labels, _ = _load_step_module("workbook_metadata", "varprofile")
        ui.step("reproduce assembly in Stata")
        try:
            if module is None or labels is None:
                raise ValueError(f"Assembly script modules unavailable: {why_not}")
            labels.assert_unchanged(assembly["_workbook_metadata"])
            executable, _ = find_stata() if args.verify_assembly else (None, "")
            reproduced = module.publish(assembly["_plan"], assembly,
                _find_stata_dir(survey), metadata_dir.parent / "assembly",
                durable_output_dir=(durable_out_root or metadata_dir.parent) / "assembly",
                stata_executable=executable, verify=args.verify_assembly,
                timeout=VERIFY_TIMEOUT_SECONDS,
                verification_refusal=watcher_budget_refusal(run_started) if args.verify_assembly else "",
                workbook_reference=labels.metadata_reference(assembly["_workbook_metadata"]))
            labels.assert_unchanged(assembly["_workbook_metadata"])
            _assembly_issues(reproduced)
            status = reproduced["status"]
            board_row("ok" if status == "verified" else "review" if status == "generated" else "FAIL",
                      VERIFY_STEP, f"Stata do-file: {status}; see assembly/assembly-stata.md")
            if status == "failed":
                assembly = {"status": "failed", "outputs": []}
        except Exception as exc:
            board_row("FAIL", VERIFY_STEP, f"Stata reproduction failed: {type(exc).__name__}")
            try:
                if module is not None:
                    module.invalidate(metadata_dir.parent / "assembly")
                engine, _ = _load_step_module("assembly_plan", "relationships")
                if engine is not None:
                    engine.invalidate_outputs(metadata_dir.parent / "assembly")
            except (OSError, ValueError):
                board_row("FAIL", VERIFY_STEP, "could not retire a prior result; edited files were preserved")
            assembly = {"status": "failed", "outputs": []}
    assembled_applicability_pass(survey, metadata_dir, backend, assembly,
                                 live_flag=args.applicability_live,
                                 durable_metadata_dir=(durable_out_root / "metadata"
                                                       if durable_out_root else metadata_dir))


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
                             "skip the readiness gate, model calls, assembly checks, "
                             "and chat")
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
    parser.add_argument("--classify-live", dest="classify_live", action="store_true",
                        help="authorize paid relationship classification from workbook labels "
                             "and documentation; save evidence and questions for human review, "
                             "without finding keys or assembling datasets")
    parser.add_argument("--no-classify", dest="classify_live", action="store_false",
                        help="skip relationship classification; no assembly runs automatically")
    parser.add_argument("--interpret-live", dest="interpret_live",
                        action="store_true",
                        help="compatibility alias for --classify-live in the default workflow")
    parser.add_argument("--no-interpret", dest="interpret_live",
                        action="store_false",
                        help="compatibility alias for --no-classify in the default workflow")
    parser.add_argument("--applicability-live", dest="applicability_live",
                        action="store_true",
                        help="after successful assembly, use AI to suggest "
                             "GLD fields in each output independently. Authorizes "
                             "paid requests without a keyboard prompt; "
                             "saved answers may be reused and retries "
                             "may add requests")
    parser.add_argument("--no-applicability", dest="applicability_live",
                        action="store_false",
                        help="skip the AI search for survey variables "
                             "that match GLD fields; makes no model call")
    parser.add_argument("--assemble-live", dest="assemble_live",
                        action="store_true",
                        help="explicitly select the separate assembly follow-up: "
                             "authorize the paid agent to identify modules, "
                             "samples and periods, test a named merge/append "
                             "plan, and build its outputs locally under Work. "
                             "Raw files stay unchanged")
    parser.add_argument("--no-assemble", dest="assemble_live",
                        action="store_false",
                        help="use the default classification-only workflow; "
                             "assembly and GLD matching require a separate request")
    parser.add_argument("--write-assembly", dest="write_assembly",
                        action="store_true",
                        help="compatibility flag requiring --assemble-live; "
                             "the explicit assembly workflow already publishes its outputs")
    parser.add_argument("--workbook", default=None,
                        help="the harmonizer workbook to write the proposed "
                             "labels into. Only needed when the survey holds "
                             "more than one")
    parser.add_argument("--verify-assembly", dest="verify_assembly",
                        action="store_true",
                        help="verify the generated assembly in Stata and compare its outputs; "
                             "use the VERIFY twin for the legacy fallback. No model "
                             "call, and nothing outside Work is written. "
                             "Passing this flag IS the consent, so it does "
                             "not ask")
    parser.add_argument("--no-chat", action="store_true",
                        help="run the steps and stop; do not open the agent")
    parser.add_argument("--no-install", action="store_true",
                        help="fail on a missing package instead of installing it")
    parser.add_argument("--no-short-paths", action="store_true",
                        help="disable the temporary Windows output-folder drive alias")
    parser.add_argument("--provider", choices=("company", "anthropic"),
                        default="company", help="which model answers the agent")
    parser.set_defaults(labels_live=None, interpret_live=None, classify_live=None,
                        applicability_live=None, assemble_live=None)
    args = parser.parse_args(argv)
    if args.profiles_only and (args.labels_live or args.interpret_live or args.verify_assembly
                              or args.apply_proposed_labels or args.applicability_live
                              or args.assemble_live or args.write_assembly or args.classify_live):
        parser.error("--profiles-only cannot be combined with --labels-live, "
                     "--interpret-live, --verify-assembly, --apply-proposed-labels, "
                     "--applicability-live, --assemble-live, --classify-live, or --write-assembly")
    if (args.verify_assembly or args.write_assembly or args.applicability_live) and args.assemble_live is not True:
        parser.error("--verify-assembly, --write-assembly and --applicability-live require "
                     "--assemble-live; default prep stops after relationship classification")
    if args.classify_live is True and args.assemble_live is True:
        parser.error("--classify-live and --assemble-live are separate workflows; "
                     "review the classification before requesting assembly")
    if (args.classify_live is not None and args.interpret_live is not None
            and args.classify_live != args.interpret_live):
        parser.error("classification and legacy interpretation flags conflict")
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
        ui.styled("No model backend, so label proposals will be skipped.",
                  "yellow")
        ui.styled("Set WB_TEAM_NAME for the bank gateway, or ANTHROPIC_API_KEY "
                  "for the Anthropic API.", "dim")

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
    has_variable_gaps = has_category_gaps = False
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
                no_label, no_cats, _ = simple_gap_blocks(summary)
                has_variable_gaps |= bool(no_label)
                has_category_gaps |= bool(no_cats)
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
    fill_variables = fill_categories = False
    if labels_action != "ask":
        approved = step_consent(labels_action, labels_lines,
                                "label proposals")
        fill_variables = fill_categories = approved
    else:
        ui.step("label proposals")
        for line in labels_lines:
            print("   " + line)
        if has_variable_gaps:
            fill_variables = ask_to(
                "fill in the missing variable labels", [],
                "billable model calls: fill the missing variable labels")
        if has_category_gaps:
            fill_categories = ask_to(
                "fill in the missing category labels", [],
                "billable model calls: fill the missing category labels")
        if not (fill_variables or fill_categories):
            print("   skipped: not confirmed. No model call was made.")
    labels_approved = fill_variables or fill_categories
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

    # Apply current labels before the independent relationship/assembly checks.
    if profile_failed:
        board_row("skip", "labels into the variable profile",
                  "the profile refresh failed; the existing workbook was left unchanged")
    else:
        apply_proposals = getattr(args, "apply_proposed_labels", False)
        write_options = {"apply_proposals": True} if apply_proposals else {}
        write_labels_to_workbook(survey, current_label_sources if apply_proposals else label_gaps,
                                 getattr(args, "workbook", None), metadata_dir,
                                 kinds=frozenset({"variables", "values"}) if apply_proposals else frozenset(
                                     ({"variables"} if fill_variables else set())
                                     | ({"values"} if fill_categories else set())),
                                 output_roots=(durable_out_root, out_root)
                                 if durable_out_root != out_root else None,
                                 **write_options)

    # The default path ends with a description; solving needs an explicit request.
    run_relationship_workflow(args, survey, metadata_dir, backend, run_started,
                              durable_out_root, profiles_ready=not profile_failed)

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
    chat_code = subprocess.run(build_chat_command(
        metadata_dir, docreview_dir, survey, args.provider,
        stage="prep" if args.assemble_live is True else "prep-classification")).returncode
    return status or chat_code


if __name__ == "__main__":
    raise SystemExit(main())
