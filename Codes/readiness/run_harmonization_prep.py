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

Four steps, in order, each building on the last, all free and local
except the label proposals:

  1. the profiles     Stata builds the variable profile and the categories
                      profile from the raw datasets into a workbook. It
                      reads them and writes nothing back
  2. completeness     which variables and which categories have no label;
                      closes what it can from the survey's own do-files,
                      dictionaries and .sav twin
  3. label proposals  asks a model to propose the rest from the survey's
                      own documents (billable; after its own question),
                      then offers to write them into the workbook
  4. dataset          which datasets belong in the GLD (one GLD-shaped
     relationships    variable keeps a file; shape speaks every language),
                      which merge, which append, on which keys, and what
                      stands in the way. Writes DatasetAssembly_PROPOSED.do,
                      whose save is commented out

It writes into the SAME metadata folder harmonization-readiness uses, so
both commands share one data log and one doc log per survey.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
sys.path.insert(0, str(HERE))

import gld_settings  # noqa: E402
import runlog  # noqa: E402
import ui  # noqa: E402
from run_readiness import (  # noqa: E402
    CONSENT_CONTRACT, OUT_DIRNAME, ask_to, board_row, detect_model_backend,
    ensure_dependencies, find_stata, find_work_folder, format_elapsed,
    load_json, model_steps_plan, print_board, run_step, step_consent,
    _as_int,
)

# The clean top-line state each check logs on a run entry. Different words,
# because the two screens grew their own vocabulary before this command
# needed to compare them: data-check says OK, doc-review says PROCEED.
CLEAN_STATE = {"data": "OK", "doc": "PROCEED"}
CHECK_NAME = {"data": "Data check", "doc": "Doc check"}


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


def build_the_profiles(survey: Path, out_root: Path) -> None:
    """Build the variable profile and the categories profile.

    A failure here is reported and does NOT stop the run. The completeness
    check reads the datasets directly and needs no workbook; only writing
    the labels into the workbook does.
    """
    ui.step("variable and categories profile")
    try:
        sys.path.insert(0, str(CODES / "varprofile"))
        import build_profiles  # noqa: PLC0415
    except Exception as exc:  # noqa: BLE001
        print(f"   not built: the module would not load ({exc})")
        return
    stata_exe, why = find_stata()
    # The Python engine is primary, on Angelo's direction, with the
    # equivalence tests in varprofile/tests holding it cell for cell
    # equal to Stata's output. Stata stays as the fallback engine and
    # as the verifier inside those tests.
    print("   Creating the variable and category profiles.")
    try:
        result = build_profiles.build(survey, out_root, stata_exe or "",
                                      engine="python")
        if result["status"] != "built" and stata_exe:
            print(f"   the Python engine did not build "
                  f"({result['reason'] or result['status']}); trying "
                  "Stata.")
            result = build_profiles.build(survey, out_root, stata_exe,
                                          engine="stata")
    except Exception as exc:  # noqa: BLE001 - a profiler fault is not a crash
        print(f"   not built: {type(exc).__name__}: {exc}")
        return
    if result["status"] == "built":
        print(f"   {len(result.get('datasets', []))} dataset(s) "
              f"profiled. Compiled in {result['workbook']}")
        return
    print(f"   not built: {result['reason'] or result['status']}")
    print("   The completeness check still runs; it reads the datasets "
          "directly.")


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
            # The mark words come from workbook_labels.SURE and UNSURE.
            word = "sure" if change["mark"] == "proposed (sure)" else "unsure"
            if len(key) == 3:
                text = f'{key[1]} = {key[2]}: "{change["label"]}" ({word})'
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
                                 {"variables", "values"})) -> None:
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

    A run with no keyboard writes nothing and logs nothing. A logged
    decline is a person's decision, and silence has no person behind it.
    """
    try:
        sys.path.insert(0, str(CODES / "varprofile"))
        import workbook_labels  # noqa: PLC0415
    except Exception as exc:  # noqa: BLE001
        print(f"   labels not written: the module would not load ({exc})")
        return

    reports = [Path(target) / "document_label_proposals.json"
               for _, target in label_gaps]
    proposals = workbook_labels.load_proposals(reports)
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
    if not proposals["variables"] and not proposals["values"]:
        return

    books = [Path(override)] if override else workbook_labels.find_workbooks(survey)
    ui.step("labels into the variable profile")
    if not books:
        print("   no harmonizer workbook under this survey's Work folder.")
        print("   Run the variable profiler first, or pass --workbook <path>.")
        return
    if len(books) > 1:
        print(f"   {len(books)} harmonizer workbooks found, so none was "
              "chosen. Name the one you mean with --workbook:")
        for book in books:
            print(f"     {book}")
        return

    book = books[0]
    try:
        outcome = workbook_labels.plan(book, proposals)
    except Exception as exc:  # noqa: BLE001 - a bad workbook is not a crash
        print(f"   {book.name} could not be read: {type(exc).__name__}: {exc}")
        return
    for sheet in outcome["missing"]:
        print(f"   {book.name} has no {sheet} sheet, so it was left alone.")
    if not outcome["filled"]:
        print(f"   {book.name}: every label cell the proposals cover is "
              "already filled. Nothing to write.")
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
    try:
        written = workbook_labels.apply(book, proposals, keys=chosen_keys)
    except Exception as exc:  # noqa: BLE001
        print(f"   FAILED to write {book.name}: {type(exc).__name__}: {exc}")
        return
    print(f"   {book.name}: {written['filled']} label(s) written, "
          f"{written['marked_raw']} row(s) marked as raw.")
    skipped = total - len(chosen_keys)
    if skipped:
        print(f"   {skipped} proposed label(s) skipped. They stay in the "
              "reports, and a later run offers them again.")


GAP_NAME_CAP = 8


def simple_gap_blocks(summary: dict) -> tuple[list[str], list[str], list[str]]:
    """The two basic questions, answered with names.

    Returns (variables with no label, categorical variables with codes
    that have no labels, text-coded variables whose fix is to encode).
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
        if record.get("status") == "string_coded":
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
    return ("review" if totals["unresolved"] or totals["failed"] else "ok"), finding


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
                       provider: str) -> list[str]:
    if (provider == "company" and not gld_settings.get("WB_TEAM_NAME")
            and __import__("os").environ.get("ANTHROPIC_API_KEY")):
        print("(WB_TEAM_NAME is not set; the agent uses the anthropic provider)")
        provider = "anthropic"
    command = [sys.executable, str(HERE / "readiness_chat.py"),
               "--data", str(metadata_dir), "--survey", str(survey),
               "--provider", provider]
    if docreview_dir.is_dir():
        command += ["--docs", str(docreview_dir)]
    return command


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("survey_dir", type=Path,
                        help="the survey container folder, e.g. GEO_2024_LFS")
    parser.add_argument("--force", action="store_true",
                        help="run even when data-check or doc-review's last "
                             "recorded run was not clean")
    parser.add_argument("--labels-live", dest="labels_live", action="store_true",
                        help="propose labels against the live model backend. "
                             "On by default, and it asks first because the "
                             "calls are billable. Passing this flag IS the "
                             "consent, so it does not ask")
    parser.add_argument("--no-labels", dest="labels_live", action="store_false",
                        help="skip the label proposals; makes no model call")
    parser.add_argument("--workbook", default=None,
                        help="the harmonizer workbook to write the proposed "
                             "labels into. Only needed when the survey holds "
                             "more than one")
    parser.add_argument("--no-chat", action="store_true",
                        help="run the steps and stop; do not open the agent")
    parser.add_argument("--no-install", action="store_true",
                        help="fail on a missing package instead of installing it")
    parser.add_argument("--provider", choices=("company", "anthropic"),
                        default="company", help="which model answers the agent")
    parser.set_defaults(labels_live=None)
    args = parser.parse_args(argv)

    survey = args.survey_dir.resolve()
    if not survey.is_dir():
        sys.exit(f"not a folder: {survey}")

    ensure_dependencies(auto_install=not args.no_install)

    out_root = find_work_folder(survey) / OUT_DIRNAME
    metadata_dir = out_root / "metadata"
    docreview_dir = out_root / "docreview"
    metadata_dir.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    ui.styled(f"harmonization prep · {survey.name} · {stamp}", "bold cyan")
    ui.styled(f"reports: {out_root}", "dim", wrap=False)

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

    build_the_profiles(survey, out_root)

    # -- variable and category completeness ---------------------------------
    ui.step("variable completeness")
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
    if varcomplete is None:
        board_row("skip", "variable completeness",
                  "not run: the module could not be imported")
    else:
        datasets = sorted(survey.rglob("Data/Stata/*.dta"))
        if not datasets:
            print("   skipped: no .dta in Data/Stata yet.")
            board_row("skip", "variable completeness", "no .dta in Data/Stata yet")
        completeness_root = (metadata_dir / "variable_completeness"
                             if len(datasets) > 1 else metadata_dir)
        rows: list[list[Any]] = []
        notes: list[str] = []
        var_gap_lines: list[str] = []
        cat_gap_lines: list[str] = []
        encode_lines: list[str] = []
        for dataset in datasets:
            try:
                summary = varcomplete.check(survey, dataset)
                target = varcomplete.output_dir_for(
                    dataset, survey, completeness_root, several=len(datasets) > 1)
                varcomplete.write_reports(summary, target)
                do_file = varcomplete.write_apply_labels_do(summary, dataset, target)
            except Exception as exc:
                totals["failed"] += 1
                notes.append(f"{dataset.name}: FAILED, {type(exc).__name__}: {exc}")
                rows.append([(dataset.name, "bold"), "-", "-", "-", "-",
                             ("FAILED", "bold red"), f"[{len(notes)}]"])
                continue
            counts = summary["counts"]
            totals["variables"] += counts["variables"]
            totals["complete"] += counts["complete"]
            totals["unresolved"] += counts["unresolved"]
            mark = ""
            if do_file:
                notes.append(f"{dataset.name}: proposed label recovery, NOT run: "
                             f"{do_file.name}")
                mark = f"[{len(notes)}]"
            unresolved = counts["unresolved"]
            rows.append([
                (dataset.name, "bold"), str(counts["variables"]),
                str(counts["complete"]), str(counts["closed_by_exact_source"]),
                str(counts["partially_recovered"]),
                (str(unresolved), "bold red" if unresolved else "green"), mark,
            ])
            if unresolved:
                label_gaps.append((dataset, target))
                no_label, no_cats, encode = simple_gap_blocks(summary)
                if no_label:
                    var_gap_lines.append(_named_line(
                        dataset.name, "variable(s) without a label",
                        no_label))
                if no_cats:
                    cat_gap_lines.append(_named_line(
                        dataset.name,
                        "categorical variable(s) with codes that have "
                        "no labels", no_cats))
                if encode:
                    encode_lines.append(_named_line(
                        dataset.name,
                        "text-coded variable(s); the fix is to encode",
                        encode))
            elif varproposals is not None:
                varproposals.remove_stale_outputs(target)
        if rows:
            gapped = sum(1 for r in rows if _as_int(r[5][0]) > 0)
            print(f"{len(datasets)} datasets: {totals['variables']} variables, "
                  f"{totals['complete']} complete, {totals['unresolved']} "
                  f"unresolved in {gapped} dataset(s)")
            # The full accounting table lives in the report. The screen
            # answers the two basic questions with names.
            for line in var_gap_lines:
                print(f"  {line}")
            for line in cat_gap_lines:
                print(f"  {line}")
            for line in encode_lines:
                print(f"  {line}")
            if notes:
                ui.footnotes(f"Notes ({len(notes)})", notes)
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
        if var_gap_lines:
            fill_variables = ask_to(
                "fill in the missing variable labels", [],
                "billable model calls: fill the missing variable labels")
        if cat_gap_lines:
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
        board_row("skip", "label proposals", "module could not be imported")
    elif not labels_approved:
        board_row("skip", "label proposals", labels_skip_reason)
    else:
        ui.step("label proposals")
        proposals_started = time.perf_counter()
        try:
            adapter = varproposals.build_adapter(backend)
        except Exception as exc:
            adapter = None
            print(f"   label proposals FAILED to start: {type(exc).__name__}: {exc}")
            board_row("FAIL", "label proposals", f"could not start: {type(exc).__name__}")
        if adapter is not None:
            budget = getattr(adapter, "budget", None)
            cap = f"at most {budget.limit} calls" if budget is not None else \
                "one or more calls per dataset"
            print(f"   (backend: {backend}; billable model calls, {cap})")
            sure = unsure = failed = unreadable = empty = 0
            for dataset, target in label_gaps:
                try:
                    outcome = varproposals.run(
                        survey, target / "variable_completeness.json", target, adapter)
                except Exception as exc:
                    print(f"   FAILED {dataset.name}: {type(exc).__name__}: {exc}")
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
                free = outcome.get("cache_hits") or 0
                saved = f", {free} answered from cache" if free else ""
                print(f"   {dataset.name}: {outcome['status']}, "
                      f"{len(outcome.get('proposals_sure', []))} sure, "
                      f"{len(outcome.get('proposals_unsure', []))} unsure{saved}")
                if outcome.get("do_file"):
                    print("     proposed labels from documents (NOT run): "
                          f"{Path(outcome['do_file']).name}")
            mark, finding = proposals_row(sure, unsure, failed, len(label_gaps),
                                          unreadable, empty)
            board_row(mark, "label proposals", finding,
                      format_elapsed(time.perf_counter() - proposals_started))

    # -- dataset relationships: consider or dismiss, merge, append ----------
    started = time.perf_counter()
    code = run_step(
        "dataset relationships",
        [str(CODES / "relationships" / "dataset_relationships.py"),
         str(survey), "--out", str(metadata_dir)])
    report = load_json(metadata_dir / "dataset_relationships.json") or {}
    rows_ = report.get("datasets", [])
    if code != 0 or not rows_:
        board_row("FAIL" if code != 0 else "skip", "dataset relationships",
                  f"exited with code {code}" if code != 0 else "nothing to relate")
    else:
        dismissed = sum(1 for d in rows_ if d["verdict"] == "DISMISS")
        superseded = sum(1 for d in rows_ if d["verdict"] == "SUPERSEDED")
        issues = len(report.get("issues", []))
        finding = (f"{len(rows_)} datasets, {dismissed} to dismiss, "
                   f"{superseded} superseded, {issues} issue(s)")
        board_row("review" if dismissed or superseded or issues else "ok",
                  "dataset relationships", finding,
                  format_elapsed(time.perf_counter() - started))

    write_labels_to_workbook(survey, label_gaps,
                             getattr(args, "workbook", None), metadata_dir,
                             kinds=frozenset(
                                 ({"variables"} if fill_variables else set())
                                 | ({"values"} if fill_categories else set())))

    ui.step("summary")
    print_board()
    ui.styled(f"\nDone. Reports are under {out_root}", wrap=False)
    if args.no_chat:
        return 0
    print("\n=== harmonization-prep agent ===")
    return subprocess.run(build_chat_command(
        metadata_dir, docreview_dir, survey, args.provider)).returncode


if __name__ == "__main__":
    raise SystemExit(main())
