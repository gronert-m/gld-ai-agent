#!/usr/bin/env python3
r"""One command for the whole readiness pipeline.

    harmonization-readiness <survey folder>

The survey folder is the container that holds the raw and harmonized pair,
for example GEO_2024_LFS with GEO_2024_LFS_V01_M and
GEO_2024_LFS_V01_M_V01_A_GLD inside it. That is the same folder data-check takes.

The run has TWO PHASES, and the second one starts from the first one's
answer rather than being tangled up in it.

PHASE ONE, harmonization readiness. Are this survey's data and documents
in order? That is the whole question, and nothing else belongs in it.

  1. data-check      compares the dataset copies, reports what needs converting
  2. conversion      offered when .dta files are missing: the plan is shown,
                     a person types yes, Stata writes into Data/Stata, and
                     data-check re-runs so the fresh .dta files are verified
  3. the data agent  offered once the datasets are settled and BEFORE
                     doc-review spends anything, so a person can work on the
                     data without buying document classification first. It
                     closes back into a free re-run of data-check
  4. doc-review      first moves mis-named files back OUT of the
                     Doc/Questionnaires and Doc/Technical subfolders (files
                     whose names do not follow the GFFS standard cannot be
                     trusted as filed), then classifies everything at the top
                     of Doc (billable; after its own question)
  5. the doc agent   the same, over the documents. Not offered when
                     doc-review did not run: there is no report to open, and
                     the person has usually just declined that billable
                     step. It asks before re-checking, because that one
                     sends documents to the model again
  6. the summary     the board and the readiness verdict, over data and
                     documents only

PHASE TWO, the variable and categories work. Offered ONLY when phase one
came out clear on both data-check and doc-review. There is no point
profiling variables in a dataset that is still going to be converted, or
labelling a survey whose documents nobody has filed yet.

  7. the profiles    Stata builds the variable profile and the categories
                     profile from the raw datasets into a workbook. It reads
                     them and writes nothing back
  8. completeness    which variables and which categories have no label;
                     closes what it can from the survey's own do-files,
                     dictionaries and .sav twin. Free, local, report-only
  9. label proposals asks a model to propose the rest from the survey's own
                     documents (billable; after its own question), then
                     offers to write them into the workbook
 10. dataset         which datasets belong in the GLD (one GLD-shaped
     relationships   variable keeps a file; shape speaks every language),
                     which merge, which append, on which keys, and what
                     stands in the way. Free and local. Writes
                     DatasetAssembly_PROPOSED.do, whose save is commented out

 11. the chat        a conversation over everything both phases wrote, with
                     tools that read the survey's own files and a few gated
                     write tools (waive, rename, move) that each wait for a
                     typed yes

A label gap is not an answer to the readiness question. Mixing them meant
a survey with perfect data and documents still read as unfinished because
forty variables had no label, which is a different job entirely.

Everything the run produces lands in ONE place inside the survey:

    <*_A_GLD>/Work/harmonization-readiness/
        metadata/    data-check reports, the variable completeness and label
                     proposal files, and the chat's proposals log
        docreview/   doc-review outputs, when that step ran

If the survey folder has no Work folder yet, it is created. Data and Doc
change only on a typed yes: the conversion writes .dta files into
Data/Stata, and doc-review files documents into the two Doc subfolders
after showing the whole list of renames and asking.

Every step is on by default, so the survey folder is the only argument you
need. The two steps that have a side effect ask before they act:

  * The conversion runs Stata and writes .dta files. It shows the plan and
    waits for a typed yes, and it does not ask at all when nothing is left
    to convert. --no-convert turns the offer off.
  * Doc-review and the label proposals send data to a model, and those calls
    are billable. They share ONE question, asked once, naming what will be
    sent. --no-docs turns them off. --docs-live is the same consent given up
    front, so it does not ask, which is what a script wants. A run whose
    input is closed, as a scheduled run's usually is, skips them; pass
    --no-docs to be certain.

Those model steps use whichever backend the machine has: the bank gateway
when WB_TEAM_NAME is set (the classifier signs in with the bank token, model
from MAIFACTORY_MODEL), otherwise the Anthropic API when ANTHROPIC_API_KEY is
set. With neither, the steps are skipped with a message that names both, and
the chat simply has no document reports to read.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
sys.path.insert(0, str(HERE))
import gld_settings  # noqa: E402 - needs HERE on the path first
import ui  # noqa: E402
OUT_DIRNAME = "harmonization-readiness"

# import name -> pip name, for the self-install preflight. itsai is absent on
# purpose: it comes from the bank's internal index and pip cannot fetch it.
REQUIRED_PACKAGES = {
    "openai": "openai",
    "pandas": "pandas",
    "pyreadstat": "pyreadstat",
    "jsonschema": "jsonschema",
    "pypdf": "pypdf",
    "yaml": "pyyaml",
    "docx": "python-docx",
    "rich": "rich",
    # Reading and writing the harmonizer workbook, so proposed labels can
    # be filled into its blank cells instead of into the raw datasets.
    "openpyxl": "openpyxl",
    # The pre-2007 Excel format. openpyxl cannot open it, and a statistics
    # office that published in 2003 published .xls: every data dictionary
    # and layout in the Thai LFS folders is one.
    "xlrd": "xlrd",
    # What encoding a document is really in. Without these the common code
    # pages are still tried in order, so a Thai file still reads; with them
    # the answer comes from the bytes rather than from a list.
    "chardet": "chardet",
    "charset_normalizer": "charset-normalizer",
}


def ensure_dependencies(auto_install: bool = True) -> None:
    """Install whatever is missing, so the one command sets itself up.

    A fast import-spec check first; pip runs only when something is absent.
    The first run on a fresh machine installs everything and says so; every
    later run costs a few milliseconds here.
    """
    import importlib.util

    missing = [pip_name for module, pip_name in REQUIRED_PACKAGES.items()
               if importlib.util.find_spec(module) is None]
    if not missing:
        return
    if not auto_install:
        sys.exit("missing packages: " + " ".join(missing)
                 + f"\nInstall them with: pip install {' '.join(missing)}")
    print(f"=== first-run setup === installing: {', '.join(missing)}")
    result = subprocess.run(
        [sys.executable, "-m", "pip", "install", "--quiet", *missing]
    )
    if result.returncode != 0:
        sys.exit(f"pip could not install {' '.join(missing)} (exit "
                 f"{result.returncode}). Install them by hand and run again.")
    still = [pip_name for module, pip_name in REQUIRED_PACKAGES.items()
             if importlib.util.find_spec(module) is None]
    if still:
        sys.exit("packages installed but still not importable: "
                 + " ".join(still) + ". Open a fresh terminal and run again.")
    print("=== first-run setup === done\n")


def find_work_folder(survey: Path) -> Path:
    """The Work folder the outputs belong in, created when missing.

    By GLD convention Work lives in the harmonized *_A_GLD folder, so that is
    looked for first. A survey without one falls back to <survey>/Work, which
    keeps the command usable on a half-built folder.
    """
    harm = sorted(p for p in survey.iterdir()
                  if p.is_dir() and p.name.endswith("_A_GLD"))
    if harm:
        work = harm[-1] / "Work"
    else:
        work = survey / "Work"
    work.mkdir(parents=True, exist_ok=True)
    return work


def _verdict_summary(metadata_dir: Path, data: Any) -> None:  # noqa: ARG001
    """One readiness box from THIS run's data-check report.

    ``data`` is the report the run accepted as fresh, or None when data-check
    crashed or wrote nothing. A crash gets not_ready and says so; a verdict
    is never read from an earlier run's file.
    """
    if not isinstance(data, dict):
        ui.verdict_panel("not_ready", [
            "data-check wrote no fresh report this run; any data_check.json "
            "on disk is from an earlier run",
            f"reports: {metadata_dir}",
        ])
        return
    counts = data.get("counts", {})
    can_begin = bool(data.get("harmonization_can_begin"))
    # Every finding data-check reports counts here. Two of them used to be
    # dropped, so a survey holding one dataset twice, or a format nobody
    # could read, was told it was READY. A verdict that ignores a finding
    # the same report prints is worse than no verdict.
    findings = {
        "disagreed": counts.get("names_disagreed", 0),
        "not checked": counts.get("names_not_checked", 0),
        "conversions outstanding": counts.get("conversions_needed", 0),
        "duplicate file groups": counts.get("duplicate_file_groups", 0),
        "formats not read": counts.get("formats_not_read", 0),
    }
    verdict = "data_not_ready" if not can_begin else (
        "data_needs_human" if any(findings.values()) else "data_ready")
    # The scope is in the word. "READY" inside a box titled readiness was
    # read as a verdict on the whole run, and this box judges data-check
    # alone.
    #
    # Only what fired is listed, one per line. Five counts joined by a
    # middle dot put the one number that mattered mid-line among four
    # zeros, and the line wrapped between a name and its number.
    lines: list[str] = [""]
    fired = [(name, value) for name, value in findings.items() if value]
    if not can_begin:
        lines.append("  no .dta in Data/Stata, so there is nothing to harmonize yet")
    for name, value in fired:
        lines.append(f"  {name}: {value}")
    if can_begin and not fired:
        # "every dataset agrees" is only true when datasets were compared.
        # With one copy of everything it claimed an agreement that never
        # happened, and it sat directly under a tally saying 0 agreed.
        lines.append("  every dataset agrees, nothing outstanding"
                     if _names_compared(counts) else
                     "  nothing outstanding; no dataset had a second copy "
                     "to compare against")
    lines += ["", "Documents have their own row on the board above. Labels "
              "are not judged here:", "they are the next phase, and it starts "
              "from this answer."]
    ui.verdict_panel(verdict, lines)


def load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _ago(iso: str | None) -> str:
    """A timestamp as a person reads one: '3 days ago (2026-08-29)'."""
    if not iso:
        return "at an unrecorded time"
    try:
        then = datetime.fromisoformat(iso)
    except ValueError:
        return f"on {iso}"
    if then.tzinfo is None:
        then = then.replace(tzinfo=timezone.utc)
    days = (datetime.now(timezone.utc) - then).days
    stamp = then.date().isoformat()
    if days <= 0:
        return f"today ({stamp})"
    if days == 1:
        return f"yesterday ({stamp})"
    return f"{days} days ago ({stamp})"


# What each planner action means on the screen, and the colour it carries.
# The action word is coloured; the sentence after it stays plain, so the eye
# lands on what will happen and then reads why.
_CONVERSION_STYLES = {
    "convert_to_stata": "bold cyan",
    "already_stata_available": "green",
    "already_stata_available_content_match": "green",
    "already_stata_available_content_ambiguous": "yellow",
    "held_back_unverifiable": "yellow",
    "unsupported_manual_conversion": "yellow",
    "not_converted_richer_format_used": "dim",
}


def conversion_items(rows: list[dict[str, str]]) -> list[tuple[str, str, str]]:
    """(action sentence, style, detail) per source file, convert first.

    Built from stata_input_preparation.csv, which is the planner's own
    record: the source, the .dta it matched, the action and the note. The
    plan JSON carries the lists but not the pairing, and the pairing is the
    thing a reader wants: which file is already which .dta, and how that was
    decided.
    """
    order = {"convert_to_stata": 0, "already_stata_available_content_ambiguous": 1,
             "held_back_unverifiable": 1, "unsupported_manual_conversion": 1,
             "not_converted_richer_format_used": 1}
    items: list[tuple[str, str, str]] = []
    for row in sorted(rows, key=lambda r: (order.get(r.get("action", ""), 2),
                                           r.get("source_file", ""))):
        action = row.get("action", "")
        source = Path(row.get("source_file", "")).name
        matched = Path(row.get("matched_stata_file", "") or "").name
        note = str(row.get("note", "") or "")
        style = _CONVERSION_STYLES.get(action, "")
        if action == "convert_to_stata":
            target = Path(row.get("expected_stata_file", "") or "").name
            sentence = f"Convert {source} into Data/Stata/{target}."
            detail = "No .dta in Data/Stata holds this source's data."
        elif action == "already_stata_available":
            sentence = f"{source} is already converted as {matched}."
            detail = "The names match, ignoring case, punctuation and spacing."
        elif action == "already_stata_available_content_match":
            sentence = f"{source} is already converted as {matched}."
            detail = ("The names differ. Every comparison criterion agrees: row "
                      "count, column count, variable names, text lengths, numeric "
                      "summaries and missing counts.")
        elif action == "not_converted_richer_format_used":
            sentence = f"{source} is not converted."
            detail = _after(note, "superseded:") or note
        elif action == "unsupported_manual_conversion":
            sentence = f"{source} cannot be converted here."
            detail = (_after(note, "unsupported:") or note) + " Convert it by hand."
        else:
            sentence = f"{source} is held back for a person."
            detail = _after(note, "held back:") or note
        items.append((sentence, style, detail))
    return items


def _after(note: str, prefix: str) -> str:
    """The part of a planner note after its label, capitalised."""
    text = note.split(prefix, 1)[1].strip() if prefix in note else ""
    return text[:1].upper() + text[1:] if text else ""


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    """The planner's preparation table, or an empty list when it is absent."""
    try:
        with path.open(newline="", encoding="utf-8") as handle:
            return list(csv.DictReader(handle))
    except Exception:
        return []


def _as_int(text: str) -> int:
    """A table cell as a number, for sorting. A cell that is not a number,
    which is what a FAILED dataset shows, sorts to the top."""
    try:
        return int(text)
    except (TypeError, ValueError):
        return 10 ** 9


def find_stata() -> tuple[str | None, str]:
    """(the Stata to use, why there is none).

    Looked up BEFORE the conversion is offered. It used to run after the
    typed yes, so a reader could weigh a destructive action, decide yes,
    and only then be told the step could not run at all. A decision spent
    on nothing teaches people to stop reading the question.
    """
    stata_exe = gld_settings.get("STATA_EXE")
    if stata_exe:
        if Path(stata_exe).exists():
            return str(stata_exe), ""
        return None, f"STATA_EXE points at {stata_exe}, which does not exist"
    mac = Path("/Applications/Stata/StataMP.app/Contents/MacOS/stata-mp")
    if mac.exists():
        return str(mac), ""
    return None, ("Stata was not found. Point STATA_EXE at your Stata "
                  "executable, for example:\n"
                  '  $env:STATA_EXE = "C:\\Program Files\\Stata18\\'
                  'StataMP-64.exe"')


def conversion_lines(plan: Any, stata_exe: str) -> list[str]:
    """What the conversion box says: how many files, which ones, where they
    land, and what is left alone."""
    items = []
    if isinstance(plan, dict):
        items = [e for e in (plan.get("to_convert") or []) if isinstance(e, dict)]
    lines = [f"CONVERT {len(items)} file(s) into Data/Stata, using Stata at "
             f"{stata_exe}.", ""]
    for entry in items[:DETAIL_ROWS]:
        source = Path(str(entry.get("source") or entry.get("filename") or "?")).name
        target = entry.get("target") or Path(source).with_suffix(".dta").name
        lines.append(f"  {source}  ==>  Data/Stata/{Path(str(target)).name}")
    if len(items) > DETAIL_ROWS:
        lines.append(f"  +{len(items) - DETAIL_ROWS} more, listed in "
                     "stata_input_preparation.md")
    lines += ["", "Nothing existing is overwritten. data-check runs again "
                  "afterwards and judges every new file."]
    return lines


def conversion_prompt_state(plan, history) -> tuple[bool, list[str]]:
    """Whether the typed-yes conversion question is needed, and what to say.

    The question is skipped only when the plan proves there is nothing left
    to convert. A missing or unreadable plan asks, because asking twice is
    cheaper than converting twice. The history supplies the receipt: when a
    conversion last ran and what it converted.
    """
    if not isinstance(plan, dict):
        return True, ["the conversion plan could not be read; asking to be safe."]

    lines: list[str] = []
    runs = (history or {}).get("runs", []) if isinstance(history, dict) else []
    last = runs[-1] if runs else None
    held_back = plan.get("held_back", [])
    if held_back:
        lines.append(f"{len(held_back)} source file(s) are held back for a "
                     "person; see stata_input_preparation.md.")

    to_convert = plan.get("to_convert", [])
    if to_convert:
        if last:
            lines.append(f"a conversion last ran {_ago(last.get('at_utc'))}; "
                         f"{len(to_convert)} file(s) still need converting.")
        return True, lines

    # The status line above the itemised list already says there is nothing
    # to convert, and the list names every file, so repeating the count here
    # said the same thing a third time.
    if last:
        converted = last.get("converted", [])
        when = _ago(last.get("at_utc"))
        if converted:
            lines.append(f"the conversion log records {len(converted)} "
                         f"file(s) converted {when}; see "
                         "conversion_history.json.")
        else:
            lines.append(f"the conversion log last confirmed this {when}; "
                         "see conversion_history.json.")
    else:
        lines.append("no earlier conversion is recorded; the .dta files "
                     "were made outside this pipeline.")
    return False, lines


def detect_model_backend() -> str | None:
    """Which model backend this machine can reach, or None.

    The bank gateway wins when both are available, because at the bank the
    gateway is the allowed path and the personal key is the exception.
    """
    if gld_settings.get("WB_TEAM_NAME"):
        return "wb_gateway"
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    return None


# Said at the foot of every confirmation box. No prompt used to state what
# a no was, and every gate tests for the exact word, so a reader who typed
# "y" was declined by one dim line that scrolled away.
CONSENT_CONTRACT = "Yes, y or yeah all mean yes. Anything else means no, including Enter."


def ask_to(action: str, lines: list[str], title: str) -> bool:
    """Show a confirmation box and read the answer. One shape for every
    gate that spends money or writes a file."""
    ui.confirm_panel(title, [*lines, "", CONSENT_CONTRACT])
    try:
        answer = ui.ask(f"  Type yes to {action}: ")
    except EOFError:
        # A scheduled run has no keyboard, and silence is never consent.
        answer = ""
    return ui.is_yes(answer)


def write_labels_to_workbook(survey: Path, label_gaps: list, override) -> None:
    """Offer to write the proposed labels into the harmonizer workbook.

    The raw datasets are never touched. The workbook is the profiler's
    review artifact, and only a BLANK label cell in it is ever filled. A
    label the NSO delivered stays exactly as delivered, and every row is
    marked with where its label came from, so the sheet can never claim
    the dataset carries a label it does not carry.

    Nothing here is asked unless there is something to write. A run with
    no proposals, or no workbook, says so in one line and moves on: a
    question whose only useful answer is no is not worth a keystroke.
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
    if not proposals["variables"] and not proposals["values"]:
        return

    if override:
        books = [Path(override)]
    else:
        books = workbook_labels.find_workbooks(survey)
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

    lines = [f"WRITE {outcome['filled']} proposed label(s) into {book.name}.",
             ""]
    for name, detail in outcome["sheets"].items():
        if detail["filled"]:
            lines.append(f"  {name}: {detail['filled']} blank cell(s) "
                         f"({detail['sure']} sure, {detail['unsure']} unsure)")
    lines += ["",
              "Only BLANK cells are filled. A label the survey already "
              "carries is",
              "never overwritten, and every row gets a label_source column "
              "saying",
              "whether its label is raw or proposed.",
              "",
              "The raw .dta files are not touched by this."]
    if not ask_to("write the labels", lines, "write labels into the workbook"):
        print("   nothing written.")
        return
    try:
        written = workbook_labels.apply(book, proposals)
    except Exception as exc:  # noqa: BLE001
        print(f"   FAILED to write {book.name}: {type(exc).__name__}: {exc}")
        return
    print(f"   {book.name}: {written['filled']} label(s) written, "
          f"{written['marked_raw']} row(s) marked as raw.")


# What a board mark means when the gate has to explain itself. Whole
# predicates, not adjectives: "doc-review is did not run" is what a
# template plus a bare word produces.
_MARK_WORDS = {"ok": "is clear", "review": "is waiting for a person",
               "skip": "did not run", "FAIL": "failed", "": "did not run"}


def agent_offer_reason(no_chat: bool, backend: str | None,
                       scope: str = "data", ran_docs: bool = True) -> str:
    """Why this agent should not be offered, or "" when it should be.

    Pulled out of the run so it can be tested without a survey, a model or
    a terminal.

    Three reasons. Two are about the machine: the agent was turned off, or
    there is nothing for it to talk to. The third is about the run: the
    document agent has no document report to open when doc-review did not
    run, and in that case the person has usually just declined the
    billable document step, so asking them to spend again in the next
    breath ignores the answer they gave.

    A survey with no FINDINGS is still offered its agent. Nothing to fix
    is not a reason to withhold it, because a person may simply want to
    ask what the run found.
    """
    if no_chat:
        return "--no-chat was given"
    if backend is None:
        return "no model backend"
    if scope != "data" and not ran_docs:
        return "doc-review did not run, so there is nothing here to read"
    return ""


def offer_variable_and_categories(survey: Path, out_root: Path,
                                  phase: Any) -> None:
    """Offer the second phase, and only once readiness has actually cleared.

    Harmonization readiness answers one question: are this survey's data
    and documents in order. The variable and categories work is a
    different job, and it starts from the answer to that question rather
    than being tangled up in it.

    So the gate reads the board the person has just looked at. Both
    data-check and doc-review must be clear. Anything else, and the run
    says which one is not and stops, because there is no point profiling
    variables in a dataset that is still going to be converted, or
    labelling a survey whose documents nobody has filed.

    The phase begins by BUILDING the two profiles, so the completeness
    check and the labels both describe the survey as it is now.
    """
    data_mark = board_mark("data-check")
    doc_mark = board_mark("doc-review")
    waiting = [f"{step} {_MARK_WORDS.get(mark, mark)}"
               for step, mark in (("data-check", data_mark),
                                  ("doc-review", doc_mark))
               if mark != "ok"]
    ui.step("variable and categories completeness")
    if waiting:
        print("   not offered yet: " + "; ".join(waiting) + ".")
        print("   Readiness has to be clear on both before the variable and")
        print("   categories work begins. Settle the findings above, then run")
        print("   this again.")
        return

    lines = [
        "BEGIN the variable and categories work for this survey.",
        "",
        "  1. build the variable profile and the categories profile from",
        "     the raw datasets (Stata reads them; it writes nothing back)",
        "  2. check which variables and which categories have no label",
        "  3. show what is missing",
        "",
        "Proposing labels for what is missing is BILLABLE and is asked",
        "separately, after you have seen the gaps.",
    ]
    if not ask_to("begin", lines, "variable and categories completeness"):
        print("   stopped after readiness. Nothing else was run.")
        return

    build_the_profiles(survey, out_root)
    phase()


def build_the_profiles(survey: Path, out_root: Path) -> None:
    """Build the variable profile and the categories profile.

    A failure here is reported and does NOT stop the phase. The
    completeness check reads the datasets directly and needs no workbook;
    only writing the labels into the workbook does. Stopping the whole
    phase because Stata is missing would withhold the free, local answer
    about what is unlabelled, which is the part that is useful on its own.
    """
    ui.step("variable and categories profile")
    try:
        sys.path.insert(0, str(CODES / "varprofile"))
        import build_profiles  # noqa: PLC0415
    except Exception as exc:  # noqa: BLE001
        print(f"   not built: the module would not load ({exc})")
        return
    stata_exe, why = find_stata()
    if not stata_exe:
        print(f"   not built: {why}")
        print("   The completeness check still runs; it reads the datasets "
              "directly.")
        return
    print("   building from the raw datasets with Stata. Nothing is written "
          "back to them.")
    try:
        result = build_profiles.build(survey, out_root, stata_exe)
    except Exception as exc:  # noqa: BLE001 - a profiler fault is not a crash
        print(f"   not built: {type(exc).__name__}: {exc}")
        return
    if result["status"] == "built":
        print(f"   {len(result.get('datasets', []))} dataset(s) profiled.")
        print(f"   {Path(result['workbook']).name}")
        return
    print(f"   not built: {result['reason'] or result['status']}")
    print("   The completeness check still runs; it reads the datasets "
          "directly.")


def step_consent(action: str, lines: list[str], step: str) -> bool:
    """Show one billable step's plan and get the answer.

    Returns whether the step may spend. "run" means the flag was given by
    hand and that is already the consent, so nothing is asked; "skip" says
    why and asks nothing either.
    """
    if action != "ask":
        ui.step(step)
        for line in lines:
            print("   " + line)
        return action == "run"
    ui.step(step)
    approved = ask_to("run them", lines, f"billable model calls: {step}")
    if not approved:
        print("   skipped: not confirmed. No model call was made.")
    return approved


def model_steps_plan(*, enabled: bool, explicit: bool, backend: str | None,
                     label_gap_count: int, doc_dir: Path | None,
                     documents: int, misfiled: int,
                     labels_reason: str | None = None,
                     scope: str = "all"
                     ) -> tuple[str, list[str], str]:
    """What a billable step should do, and what to say before it runs.

    Two steps in this pipeline spend money: doc-review and the label
    proposals. Each asks its own question, beside the work it does, so
    nobody consents to something several screens away. ``scope`` selects
    which of them this plan is for: "documents", "labels", or "all" for
    both together.

    Returns (action, lines, short). The action is "skip", "ask", or "run",
    where "run" means the flag was given by hand and that is already the
    consent. ``lines`` is said once, in full. ``short`` is the same reason
    in a few words, for the steps further down that must each say they were
    skipped without repeating the whole paragraph.
    """
    if not enabled:
        return "skip", ["--no-docs was given: no model call was made, and no "
                        "document was read or moved."], "--no-docs was given"
    if backend is None:
        # The remedy is printed once in the run header. Repeating it per
        # step made one fact about the machine the largest block on screen.
        return "skip", ["no model backend, so this step is skipped."], \
            "no model backend"

    wants_labels = scope in ("all", "labels")
    wants_docs = scope in ("all", "documents")
    work: list[str] = []
    classifying = wants_docs and doc_dir is not None and bool(documents or misfiled)
    if wants_labels and label_gap_count:
        work.append(f"Propose labels for the variables no exact source "
                    f"explains, in {label_gap_count} dataset(s). One or more "
                    f"calls each.")
    if classifying:
        work.append(f"Classify the documents in {doc_dir.name}. {documents} "
                    f"document(s) are at the top of it now. One or more "
                    f"calls each.")
        if misfiled:
            work.append(f"{misfiled} document(s) are already filed in the "
                        f"folders below {doc_dir.name}. They are read to judge "
                        f"the survey and are not sent to the model.")
    if not work:
        # ``labels_reason`` says why no label gap is on the list when the
        # honest reason is not "every label is resolved".
        if scope == "documents":
            return "skip", ["no document to classify."], "no document to classify"
        labels = labels_reason or "every label is resolved"
        if scope == "labels":
            return "skip", [f"nothing to propose: {labels}."], "nothing to propose"
        return "skip", [f"nothing for a model to do: {labels}, and there is "
                        "no document to classify."], "nothing for a model to do"

    what = "This step sends" if len(work) == 1 else "These steps send"
    lines = [f"{what} data to {backend} and the calls are BILLABLE.", ""]
    lines += [f"  {i}. {item}" for i, item in enumerate(work, 1)]
    if classifying:
        # Said here because a yes to this question buys the model calls and
        # nothing else. Filing is a second, separate yes, typed on the screen
        # doc-check prints when the classifying is done.
        lines += ["",
                  "Classifying proposes names and writes a review table. "
                  "Filing them asks you again, on its own screen, and files "
                  "nothing until you type yes there."]
    return ("run" if explicit else "ask"), lines, ""


def count_documents(doc_dir: Path | None) -> tuple[int, int]:
    """(files at the top of Doc, files in the folders below it).

    The first number is what the classifier sees. The second is what is
    already filed in the folders below, which doc-review reads to judge the
    survey and never sends to the model, so it is context rather than work.
    Hidden files count too, because intake acts on every file and the
    question must name what the approved steps will touch.
    """
    if doc_dir is None or not doc_dir.is_dir():
        return 0, 0
    top = sum(1 for p in doc_dir.iterdir() if p.is_file())
    below = sum(1 for p in doc_dir.rglob("*")
                if p.is_file() and p.parent != doc_dir)
    return top, below


# The run's status board, one row per step, printed together at the end.
# A step appends its own row, so a step that never runs still gets to say so
# rather than vanishing from the screen.
_BOARD: list[tuple[str, str, str, str]] = []
# Set by run_step, read by the caller that wants the duration in its row.
_LAST_ELAPSED = ""


def format_elapsed(seconds: float) -> str:
    """A duration a person reads at a glance: 2.1s, or 1m48s."""
    if seconds < 60:
        return f"{seconds:.1f}s"
    return f"{int(seconds // 60)}m{int(seconds % 60):02d}s"


def board_row(mark: str, step: str, finding: str, elapsed: str = "") -> None:
    _BOARD.append((mark, step, finding, elapsed))


def print_board(start: int = 0) -> None:
    """The board, or only the rows added since ``start``.

    The second phase prints its own two rows rather than reprinting the
    readiness board underneath them, which would say data-check and
    doc-review twice and bury what the phase actually did.
    """
    rows = _BOARD[start:]
    if rows:
        ui.step_table(rows)


def board_mark(step: str) -> str:
    """The latest mark for one step, or "" when it never ran.

    The gate into the second phase reads this rather than recomputing the
    verdict, so what opens the gate is exactly what the person just saw on
    the board.
    """
    for mark, name, _finding, _elapsed in reversed(_BOARD):
        if name == step:
            return mark
    return ""


def board_replace(mark: str, step: str, finding: str, elapsed: str = "") -> None:
    """Replace an earlier row for the same step, IN ITS OWN PLACE.

    data-check runs twice when a conversion happens, and again after the
    agent. Each later run is the one that judged the survey as it then
    was, so only it belongs on the board.

    It keeps its original position. Removing the row and appending a new
    one moved data-check below conversion and doc-review, and a board
    whose rows reorder themselves reads as if the steps ran in that order.
    """
    row = (mark, step, finding, elapsed)
    for index, existing in enumerate(_BOARD):
        if existing[1] == step:
            _BOARD[index] = row
            return
    _BOARD.append(row)


def _names_compared(counts: dict) -> int:
    """How many names had a second format, data-check's own reckoning."""
    try:
        sys.path.insert(0, str(CODES / "datacheck"))
        import data_check  # noqa: PLC0415

        return data_check.names_compared(counts)
    except Exception:  # noqa: BLE001 - the box must still draw
        return int(counts.get("names_agreed", 0)) + \
            int(counts.get("names_disagreed", 0))


def _compared_phrase(counts: dict) -> str:
    """data-check's own wording for how the comparison went.

    Imported rather than copied. The rule ("do not say agreed when
    nothing was compared") lived in two places once already, and two
    copies of one rule is how the board came to contradict the verdict
    box underneath it.
    """
    try:
        sys.path.insert(0, str(CODES / "datacheck"))
        import data_check  # noqa: PLC0415

        return data_check.compared_phrase(counts)
    except Exception:  # noqa: BLE001 - the board must still draw
        return f"{counts.get('names_agreed', 0)} agreed"


def data_check_row(summary: Any, code: int) -> tuple[str, str]:
    """(mark, finding) for the data-check step, read from its own report.

    data-check exits 1 on purpose when nothing has been delivered yet, and
    still writes its report. Only a missing report is a failure of the check.
    """
    if code not in (0, 1):
        return "FAIL", (f"exited with code {code}; any report on disk is "
                        "from an earlier run")
    if not isinstance(summary, dict):
        return "FAIL", f"exited with code {code}; no fresh report was written"
    if summary.get("status") == "no_source_datasets":
        return "review", "nothing delivered yet: Data/Original and Data/Stata are empty"
    counts = summary.get("counts", {})
    findings = [
        ("disagreed", counts.get("names_disagreed", 0)),
        ("not checked", counts.get("names_not_checked", 0)),
        ("to convert", counts.get("conversions_needed", 0)),
        ("duplicate file groups", counts.get("duplicate_file_groups", 0)),
        ("formats not read", counts.get("formats_not_read", 0)),
    ]
    open_items = [f"{n} {label}" for label, n in findings if n]
    # The same phrase data-check prints in its own tally, from the same
    # function, so the board and the tally can never say it differently.
    finding = (f"{counts.get('names_total', 0)} names, "
               f"{_compared_phrase(counts)}")
    if open_items:
        finding += ", " + ", ".join(open_items)
    # The report's own status is the last word, so the board can never say
    # ok about a run data-check itself marked as having findings.
    flagged = bool(open_items) or summary.get("status") == "completed_with_findings"
    return ("review" if flagged else "ok"), finding


def completeness_row(totals: dict, datasets: int) -> tuple[str, str]:
    """(mark, finding) for the variable completeness step over every dataset."""
    checked = datasets - totals.get("failed", 0)
    finding = (f"{checked} of {datasets} dataset(s) checked: "
               f"{totals.get('variables', 0)} variables, "
               f"{totals.get('complete', 0)} complete, "
               f"{totals.get('unresolved', 0)} unresolved")
    if totals.get("failed"):
        finding += f"; {totals['failed']} dataset(s) FAILED"
    if checked <= 0:
        return "FAIL", finding
    if totals.get("failed") or totals.get("unresolved"):
        return "review", finding
    return "ok", finding


def proposals_row(sure: int, unsure: int, failed: int, datasets: int,
                  unreadable: int = 0, empty: int = 0) -> tuple[str, str]:
    """(mark, finding) for the label proposals step.

    An unsure proposal is work for a person, and so is a dataset whose
    documents no reader could open; both mark the row warn. A dataset the
    model read and found nothing in is a plain result, not a warning.
    """
    finding = f"{sure} sure, {unsure} unsure across {datasets} dataset(s)"
    if unreadable:
        finding += f"; {unreadable} with no readable document"
    if empty:
        finding += f"; {empty} where the documents said nothing"
    if failed:
        finding += f"; {failed} FAILED"
    if failed and failed >= datasets:
        return "FAIL", finding
    if failed or unsure or unreadable:
        return "review", finding
    return "ok", finding


def conversion_row(recheck_code: int, report: Any) -> tuple[str, str]:
    """(mark, finding) for a conversion that ran, judged by its re-check.

    Stata exiting 0 proves nothing about the .dta files: the converter does
    not read the Stata log. Only the fresh data-check report says whether
    anything is still left to convert.
    """
    if recheck_code not in (0, 1) or not isinstance(report, dict):
        return "review", "Stata exited 0, but the re-check wrote no fresh report"
    left = report.get("counts", {}).get("conversions_needed", 0)
    if left:
        return "review", f"Stata exited 0, but {left} file(s) still need converting"
    return "ok", "converted; data-check verified the new .dta"


def filed_count(log_path: Path | None) -> int:
    """How many documents this run actually moved, from its own audit log.

    An entry counts only when it says the file was filed AND the run was
    live. A dry run records the intended moves with the same action, and
    counting those would report work that never happened.
    """
    if log_path is None:
        return 0
    entries = load_json(log_path)
    if not isinstance(entries, list):
        return 0
    return sum(1 for e in entries
               if isinstance(e, dict)
               and e.get("action") == "filed" and e.get("mode") == "live")


def doc_review_row(csv_path: Path, log_path: Path | None = None
                   ) -> tuple[str, str, list[list[str]]]:
    """(mark, finding, the rows that need a person) from doc-review's outputs.

    Each detail row is ``[file, why]``. The why is the blocking condition when
    the classifier raised one, and the evidence summary otherwise. The audit
    log is read for a batch halt, which the review table does not carry: a
    halted batch files nothing, however many rows say auto_file.
    """
    try:
        with open(csv_path, newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
    except (OSError, ValueError):
        return "FAIL", "no review table was written", []
    needs = [r for r in rows if r.get("recommended_action") == "needs_human"]
    auto = sum(1 for r in rows if r.get("recommended_action") == "auto_file")
    detail = [[r.get("original_filename", ""),
               r.get("blocking_conditions") or r.get("evidence_summary") or ""]
              for r in needs]
    halts = []
    if log_path is not None:
        entries = load_json(log_path)
        halts = [e for e in (entries if isinstance(entries, list) else [])
                 if isinstance(e, dict) and e.get("action") == "blocked"]
    if halts:
        codes = sorted({str(c) for e in halts
                        for c in (e.get("blocking_conditions") or [])})
        for e in halts:
            why = e.get("review_reason") or ("batch halted: " + ", ".join(codes))
            detail.insert(0, [e.get("file") or "(the whole batch)", why])
        finding = (f"{len(rows)} document(s): batch halted "
                   f"({', '.join(codes) or 'block_batch'}); nothing is filed "
                   f"until a person clears it; {len(needs)} also need a person")
        return "review", finding, detail
    finding = (f"{len(rows)} document(s): {auto} can be filed, "
               f"{len(needs)} need a person")
    return ("review" if needs else "ok"), finding, detail


# Detail rows shown under the board before the reader is sent to the report.
DETAIL_ROWS = 20



def run_step(title: str, cmd: list[str], quiet: bool = False) -> int:
    """Run one step and time it.

    The command used to be echoed before every step. It was 330 characters
    of absolute paths, five wrapped lines at 80 columns, and the first
    thing under every banner. A reader needs it at one moment only, when
    the step failed and they want to run it by hand, so that is where it
    prints now.
    """
    global _LAST_ELAPSED
    if not quiet:
        ui.step(title)
        sys.stdout.flush()
    started = time.perf_counter()
    if quiet:
        # The caller prints something better in its place. The output is
        # still captured, so a failure can show what the step said.
        result = subprocess.run([sys.executable, *cmd], capture_output=True,
                                text=True)
    else:
        result = subprocess.run([sys.executable, *cmd])
    _LAST_ELAPSED = format_elapsed(time.perf_counter() - started)
    if quiet and result.returncode != 0:
        ui.step(title)
        print((result.stdout or "") + (result.stderr or ""), end="")
    if result.returncode != 0:
        print(f"   {title} exited with code {result.returncode}. To run it "
              "by hand:")
        print("   " + " ".join(str(part) for part in cmd))
    return result.returncode


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("survey_dir", type=Path, nargs="?", default=None,
                        help="the survey container folder, e.g. GEO_2024_LFS "
                             "(holding the *_M and *_A_GLD pair)")
    parser.add_argument("--configure", action="store_true",
                        help="run the one-time setup interview (team name, "
                             "Stata path, model) and exit")
    # Both actions are ON by default and each asks before it acts, so the
    # everyday command is just the survey folder. Passing the flag by hand
    # still means what it always meant: it is your consent, given up front.
    parser.add_argument("--convert", dest="convert", action="store_true",
                        help="after data-check, offer to convert what is "
                             "missing from Data/Stata. On by default; it "
                             "shows the plan and asks for a typed yes, and "
                             "needs Stata via STATA_EXE")
    parser.add_argument("--no-convert", dest="convert", action="store_false",
                        help="do not offer the conversion at all")
    parser.add_argument("--docs-live", dest="docs_live", action="store_true",
                        help="run the two model steps, the label proposals "
                             "and doc-review, against the live backend (bank "
                             "gateway when WB_TEAM_NAME is set, else the "
                             "Anthropic API when ANTHROPIC_API_KEY is set). "
                             "On by default, and it asks first because the "
                             "calls are billable. Passing this flag IS the "
                             "consent, so it does not ask")
    parser.add_argument("--no-docs", dest="docs_live", action="store_false",
                        help="skip the label proposals and doc-review; makes "
                             "no model call and moves no document")
    parser.add_argument("--workbook", default=None,
                        help="the harmonizer workbook to write the proposed "
                             "labels into. Only needed when the survey holds "
                             "more than one, or the workbook lives outside "
                             "the survey's Work folder")
    parser.add_argument("--no-chat", action="store_true",
                        help="run the checks and stop; do not open the chat")
    parser.add_argument("--no-install", action="store_true",
                        help="fail on a missing package instead of installing it")
    parser.add_argument("--provider", choices=("company", "anthropic"),
                        default="company", help="which model answers the chat")
    # None means "the default, nobody said anything". It is not the same as
    # True: an explicit --docs-live is consent to spend, and skips the
    # question that the default has to ask.
    parser.set_defaults(convert=None, docs_live=None)
    args = parser.parse_args()

    if args.configure:
        gld_settings.configure()
        return
    if args.survey_dir is None:
        parser.error("give the survey folder, or run --configure for setup")

    survey = args.survey_dir.resolve()
    if not survey.is_dir():
        sys.exit(f"not a folder: {survey}")

    ensure_dependencies(auto_install=not args.no_install)

    out_root = find_work_folder(survey) / OUT_DIRNAME
    metadata_dir = out_root / "metadata"
    docreview_dir = out_root / "docreview"
    metadata_dir.mkdir(parents=True, exist_ok=True)

    # One header, so the survey, the moment and the output folder are said
    # once each. They used to arrive as a 330-character command echo before
    # every step, and the folder was printed five times in one run.
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    ui.styled(f"harmonization readiness · {survey.name} · {stamp}", "bold cyan")
    ui.styled(f"reports: {out_root}", "dim", wrap=False)
    # And one notice about the machine, not the survey. Two steps used to
    # print the whole remedy each, with a banner apiece, so a fact about a
    # laptop took more screen space than the data-check table.
    if detect_model_backend() is None:
        ui.styled("No model backend, so doc-review and the label proposals "
                  "will be skipped.", "yellow")
        ui.styled("Set WB_TEAM_NAME for the bank gateway, or ANTHROPIC_API_KEY "
                  "for the Anthropic API.", "dim")

    # -- step 1: data-check (no model, runs everywhere) --------------------
    # The report this run accepted as fresh. The summary and the verdict read
    # it from here, never from disk, so a crash can never show an old verdict.
    accepted: dict[str, Any] = {"report": None}

    def record_data_check(code: int, elapsed: str, started: float) -> None:
        """The data-check row, from its own report. A re-check replaces it.

        A crash (exit 2) writes nothing, so the report on disk would be the
        previous run's. Only a report newer than this run's start counts.
        The two-second margin covers file systems with coarse timestamps.
        """
        report_path = metadata_dir / "data_check.json"
        fresh = (report_path.exists()
                 and report_path.stat().st_mtime >= started - 2)
        report = load_json(report_path) if fresh else None
        if code not in (0, 1) or not isinstance(report, dict):
            print("data-check failed and wrote no fresh report; the chat can "
                  "still open whatever reports exist, but fix the failure "
                  "first.")
            report = None
        accepted["report"] = report
        mark, finding = data_check_row(report, code)
        board_replace(mark, "data-check", finding, elapsed)

    data_check_started = time.time()
    code = run_step(
        "data-check",
        [str(CODES / "datacheck" / "data_check.py"), str(survey),
         "--metadata-dir", str(metadata_dir)],
    )
    record_data_check(code, _LAST_ELAPSED, data_check_started)

    # -- step 1b: conversion, gated on a typed yes -------------------------
    if args.convert is False:
        board_row("skip", "conversion", "--no-convert was given")
    else:
        converter = CODES / "datacheck" / "ensure_stata_inputs.py"
        # The plan costs nothing and needs no Stata: it only decides what
        # would be converted and what already has its .dta. Its JSON is what
        # lets this step skip the question when the work is already done.
        plan_path = metadata_dir / "conversion_plan.json"
        # Quiet: the planner's own dry-run block listed every file with its
        # raw note, and the itemised list below says the same thing better.
        # A failure still prints everything it said.
        run_step("conversion plan (dry run)",
                 [str(converter), str(survey), "--dry-run",
                  "--plan-json", str(plan_path)], quiet=True)
        ui.step("conversion")
        needs_question, notes = conversion_prompt_state(
            load_json(plan_path),
            load_json(metadata_dir / "conversion_history.json"))
        plan = load_json(plan_path)
        rows = (plan.get("decisions") or []) if isinstance(plan, dict) else []
        if not rows:
            rows = read_csv_rows(metadata_dir / "stata_input_preparation.csv")
        items = conversion_items(rows)
        to_convert = len(plan.get("to_convert", []) if isinstance(plan, dict) else [])
        stata_exe, no_stata = find_stata()

        # The status first, in one word, then the file-by-file reasons under
        # it. A reader wants to know whether there is work before they read
        # about any particular file.
        if not needs_question:
            ui.styled_pair("conversion status", "Nothing to convert", "bold green")
        else:
            ui.styled_pair("conversion status",
                           f"{to_convert} file(s) to convert", "bold cyan")
        ui.numbered(items)
        for note in notes:
            print("   " + note)

        if not needs_question:
            board_row("skip", "conversion", "nothing left to convert")
            # There used to be a courtesy question here, whether to carry
            # on, which changed nothing either way. The agent question a
            # few lines below now asks something real at the same moment,
            # and two questions in a row, the first of them empty, is how
            # people learn to stop reading them. Only the next step is
            # named, and only when the agent will really be offered.
            ui.styled_pair("Nothing to convert", "the data is ready.", "")
            if not agent_offer_reason(args.no_chat, detect_model_backend()):
                ui.styled("Would you like to spawn the data-check agent? "
                          "If not, we go on to doc-check.", "dim")
        elif stata_exe is None:
            # Asked nothing: the step cannot run, so there is no decision
            # to spend. The remedy is the answer, not the question.
            print(f"   conversion skipped: {no_stata}")
            board_row("skip", "conversion", no_stata.splitlines()[0])
        else:
            approved = ask_to(
                "convert these",
                [f"Stata at {stata_exe} writes the {to_convert} file(s) marked "
                 "for conversion above.",
                 "Nothing existing is overwritten. data-check runs again "
                 "afterwards and judges every new file."],
                "convert into Data/Stata")
            if not approved:
                print("   conversion skipped: not confirmed. Nothing was written.")
                board_row("skip", "conversion", "not confirmed")
            else:
                # The converter reads STATA_EXE from the environment; a
                # value that lives only in the settings file must reach
                # the subprocess too.
                if stata_exe:
                    os.environ.setdefault("STATA_EXE", str(stata_exe))
                code = run_step(
                    "conversion",
                    [str(converter), str(survey),
                     "--metadata-dir", str(metadata_dir)])
                if code != 0:
                    board_row("FAIL", "conversion",
                              f"Stata exited with code {code}", _LAST_ELAPSED)
                else:
                    convert_elapsed = _LAST_ELAPSED
                    # Re-check immediately: the converter proves only
                    # that Stata exited cleanly, and data-check comparing
                    # the new .dta against its source is what proves the
                    # conversion is CORRECT.
                    recheck_started = time.time()
                    code = run_step(
                        "data-check (verifying the conversion)",
                        [str(CODES / "datacheck" / "data_check.py"),
                         str(survey), "--metadata-dir", str(metadata_dir)],
                    )
                    record_data_check(code, _LAST_ELAPSED, recheck_started)
                    mark, finding = conversion_row(code, accepted["report"])
                    board_row(mark, "conversion", finding, convert_elapsed)

    ran_docs = False
    needs_person: list[list[str]] = []
    doc_cmd: list[str] = []

    def record_doc_review(code: int) -> None:
        """The doc-review row, from its own outputs. A re-run replaces it.

        ONE function for the first run and for the re-run after the agent.
        A second copy would drift, and the gate into phase two reads the
        row this writes.
        """
        nonlocal ran_docs, needs_person
        # Exit 1 is a per-file filing failure, which still writes the review
        # table and the audit log. Only 2 and 3 mean nothing was produced.
        ran_docs = code in (0, 1)
        if not ran_docs:
            board_replace("FAIL", "doc-review", f"exited with code {code}",
                          _LAST_ELAPSED)
            return
        logs = sorted(docreview_dir.glob("doc_actions_*.log"),
                      key=lambda path: path.stat().st_mtime)
        newest = logs[-1] if logs else None
        mark, finding, needs_person = doc_review_row(
            docreview_dir / "review_table.csv", newest)
        filed = filed_count(newest)
        if filed:
            finding += f"; {filed} filed"
        if code == 1:
            mark, finding = "FAIL", finding + "; a file failed to move"
        board_replace(mark, "doc-review", finding, _LAST_ELAPSED)

    def build_chat_command(with_docs: bool) -> list[str]:
        """The agent's command line, scoped to what it may look at.

        The data agent is given the metadata folder only. Handing it the
        document folder before doc-review has run would point it at
        reports that do not exist yet.
        """
        provider = args.provider
        if (provider == "company" and not gld_settings.get("WB_TEAM_NAME")
                and os.environ.get("ANTHROPIC_API_KEY")):
            # The default provider needs the bank sign-in. On a machine
            # that only has an Anthropic key, launching it anyway would
            # fail after the checks already ran, so it follows the backend
            # that exists.
            print("(WB_TEAM_NAME is not set; the agent uses the anthropic "
                  "provider)")
            provider = "anthropic"
        command = [sys.executable, str(HERE / "readiness_chat.py"),
                   "--data", str(metadata_dir), "--survey", str(survey),
                   "--provider", provider]
        if with_docs and ran_docs:
            command += ["--docs", str(docreview_dir)]
        return command

    def offer_agent(scope: str) -> None:
        """Offer an agent over the check that has just finished.

        One per check, beside the work, which is the same rule every other
        question in this run follows. The data agent opens when the
        datasets are settled and BEFORE doc-review spends anything, so a
        person can look at the data without buying document classification
        first. The document agent opens when the documents are named.

        Each closes back into a re-run of ITS OWN check, so what it
        settles counts on the board the phase-two gate reads.
        """
        reason = agent_offer_reason(args.no_chat, detect_model_backend(),
                                    scope, ran_docs)
        if reason == "--no-chat was given":
            # Turned off for the whole run, so it does not announce itself.
            return
        ui.step("data agent" if scope == "data" else "document agent")
        if reason:
            # Asked nothing: it could not run on a yes, or has nothing to
            # read. The remedy is in the run header, said once for the run.
            print(f"   not offered: {reason}.")
            return
        # HOW TO LEAVE IT is the line that earns its place here. A person
        # who does not know that opens the agent, finishes, and then sits
        # in a prompt wondering whether closing the window loses the run.
        if scope == "data":
            title, subject, after = ("open the data check agent",
                                     "the data check",
                                     "re-checks the data and goes on to "
                                     "doc-review")
            reads = ["  It answers questions about it: which datasets",
                     "  disagree, why one could not be read, and what the",
                     "  conversion did."]
        else:
            title, subject, after = ("open the document agent",
                                     "the document check",
                                     "asks whether to check the documents "
                                     "again")
            reads = ["  It answers questions about it: which documents were",
                     "  filed, which were left for a person, and why each one",
                     "  was named as it was."]
        lines = [
            f"OPEN the harmonization readiness agent over {subject}.",
            "",
            *reads,
            "",
            "  It can act on what it finds: waive a finding, rename a file,",
            "  move one. Every change prints first and waits for a typed yes",
            "  of its own, and each one is written to chat_changes.json.",
            "  Nothing is deleted.",
            "",
            f"Type exit in the agent when you are done. The run then {after}.",
            "",
            "This step is BILLABLE.",
        ]
        if not ask_to("open the agent", lines, title):
            print("   not opened.")
            return
        print()
        subprocess.run(build_chat_command(with_docs=(scope != "data")))

        if scope == "data":
            # Free and local, so it is done rather than asked about. The
            # box above said it would happen.
            started = time.time()
            record_data_check(
                run_step("data-check (after the agent)",
                         [str(CODES / "datacheck" / "data_check.py"), str(survey),
                          "--metadata-dir", str(metadata_dir)]),
                _LAST_ELAPSED, started)
            return
        if not doc_cmd:
            return
        # Re-running doc-review sends documents to the model again, so it
        # is asked for rather than assumed, even though the answers come
        # from the cache and an untouched folder costs nothing.
        ui.step("after the document agent")
        if not ask_to("check the documents again", [
                "CHECK the documents again, so anything you settled in the",
                "agent counts on the board.",
                "",
                "  The answers come from the cache, so a document nobody",
                "  changed costs nothing. doc-review asks again on its own",
                "  screen before it moves any file.",
                "",
                "Say no to keep the board as it is.",
        ], "check the documents again"):
            print("   the board keeps what the earlier run found.")
            return
        record_doc_review(run_step("doc-review (after the agent)", doc_cmd))

    offer_agent("data")

    # -- who the model steps would touch, settled once ---------------------
    # The document step below and the label proposals at the end both need
    # these, and neither may ask anything before they are known.
    doc_dir = None
    for candidate in (*sorted(survey.glob("*_M/Doc")), survey / "Doc",
                      *sorted(survey.glob("*/Doc"))):
        if candidate.is_dir():
            doc_dir = candidate
            break
    backend = detect_model_backend()
    top_docs, below_docs = count_documents(doc_dir)
    classifying = doc_dir is not None and bool(top_docs or below_docs)

    # -- step 2: doc-review (needs a model backend) ------------------------
    # This step asks its own question, covering this step alone. The label
    # proposals ask theirs further down, beside the work they do, so nobody
    # is ever consenting to something several screens away.
    docs_action, docs_lines, docs_skip_reason = model_steps_plan(
        enabled=args.docs_live is not False,
        explicit=args.docs_live is True,
        backend=backend,
        scope="documents",
        label_gap_count=0,
        doc_dir=doc_dir,
        documents=top_docs,
        misfiled=below_docs,
    )
    docs_approved = step_consent(docs_action, docs_lines, "doc-review")
    if docs_action == "ask" and not docs_approved:
        docs_skip_reason = "not confirmed"

    if doc_dir is None:
        print("   skipped: no Doc folder found in this survey.")
        board_row("skip", "doc-review", "no Doc folder found in this survey")
    elif not classifying:
        # The question never named a document, so a yes to it was consent for
        # nothing here. Nothing may move and nothing is sent.
        print(f"   skipped: {doc_dir.name} holds no document.")
        board_row("skip", "doc-review", f"{doc_dir.name} holds no document")
    elif not docs_approved:
        print(f"   skipped: {docs_skip_reason}")
        board_row("skip", "doc-review", docs_skip_reason)
    else:
        # Without an explicit config, run_read_path runs in FIXTURE mode,
        # which replays canned test answers. Real documents must never meet
        # canned answers, so --docs-live writes a live-mode config naming the
        # backend and the committed prompt, and passes it explicitly.
        docreview_dir.mkdir(parents=True, exist_ok=True)
        # The unfiling step used to run here. It moved a mis-named file out of
        # Doc/Questionnaires or Doc/Technical back to the top of Doc so intake
        # would see it, and it moved without asking, on the strength of the
        # billable-calls yes. It is gone because doc-check now proposes the
        # rename and the filing in one visible list and asks before any of it
        # happens: the two steps moved the same files in opposite directions,
        # and the file paths on the screen were stale before it printed.
        # unfile.py itself is untouched and still runs as its own script.
        live_config = docreview_dir / "live_config.yaml"
        prompt_path = (CODES / "docreview" / "classifier_prompt.txt").resolve()
        # json.dumps, not bare f-string quoting: a JSON string is a valid
        # YAML double-quoted scalar WITH the backslashes escaped. A raw
        # Windows path inside YAML double quotes is an escape-sequence error
        # on exactly the platform the bank gateway runs on.
        # The answer cache is keyed by file hash plus model plus prompt, so a
        # document that has not changed is never paid for twice. Without a
        # path here the cache is off, and every run of the one command re-pays
        # for the whole folder.
        cache_path = docreview_dir / "classifier_answers.json"
        lines = [
            "mode: live",
            "prompt:",
            f"  path: {json.dumps(str(prompt_path))}",
            "cache:",
            "  enabled: true",
            f"  responses_path: {json.dumps(str(cache_path))}",
        ]
        if backend == "wb_gateway":
            gateway_model = gld_settings.get("MAIFACTORY_MODEL", "gpt-5.6-sol")
            lines += [
                "model:",
                "  provider: wb_gateway",
                f"  id: {json.dumps(gateway_model)}",
            ]
        live_config.write_text("\n".join(lines) + "\n")
        # run_full, not the read path: it prints the doc-check screen and then
        # asks its own typed yes before filing anything. The question above
        # bought the model calls; it did not buy permission to move a file,
        # and the two consents stay separate. Without --live the filing
        # happens only on a yes typed there, and a run with no keyboard
        # declines and files nothing.
        # Kept, so the re-run after the agent is the SAME command and can
        # never drift from the one that produced the row on the board.
        doc_cmd[:] = [str(CODES / "docreview" / "run_full.py"),
                      "--doc-dir", str(doc_dir), "--out", str(docreview_dir),
                      "--model-config", str(live_config)]
        record_doc_review(run_step("doc-review", doc_cmd))

    offer_agent("documents")


    # -- end-of-run summary ------------------------------------------------
    # The board first, one line per step, then the verdict box. data-check
    # has no table here: its own step printed the tally, the per-dataset
    # table and the footnotes, so a data-check finding the board had to cut
    # is stated in full in that step above. The doc-review detail table
    # under the board serves the same purpose for its row.
    ui.step("summary")
    print_board()
    report = accepted["report"]
    if needs_person:
        ui.detail_table("documents that need a person", ["file", "why"],
                        needs_person[:DETAIL_ROWS])
        if len(needs_person) > DETAIL_ROWS:
            print(f"  +{len(needs_person) - DETAIL_ROWS} more in review_table.md")
    _verdict_summary(metadata_dir, report)


    def variable_and_categories_phase() -> None:
        """The second half: profile, completeness, then proposed labels.

        Deliberately NOT part of harmonization readiness. Readiness asks
        one question, whether the survey's data and documents are in order,
        and a label gap is not an answer to it. Mixing them meant a survey
        with perfect data and documents still read as unfinished because
        forty variables had no label, which is a different job entirely.
        """
        phase_started_at = len(_BOARD)
            # -- profile-driven: which variables and categories have no label --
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
            # A broken proposal module must not read as a skipped completeness
            # step: the free check still runs, and the message says which half
            # is unavailable.
            try:
                import propose_from_documents as varproposals  # noqa: PLC0415
            except Exception as exc:
                print(f"   (label proposals unavailable: "
                      f"{type(exc).__name__}: {exc})")
        # Keep the imports from shadowing later pipeline steps. The proposal
        # module inserts the path once more itself, so remove every copy.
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
                board_row("skip", "variable completeness",
                          "no .dta in Data/Stata yet")
            completeness_root = (metadata_dir / "variable_completeness"
                                 if len(datasets) > 1 else metadata_dir)
            # One row per dataset, collected first and drawn as a table below.
            # A run of sentences hid the one dataset that mattered among the
            # ones that were fine.
            rows: list[list[Any]] = []
            notes: list[str] = []
            for dataset in datasets:
                try:
                    summary = varcomplete.check(survey, dataset)
                    target = varcomplete.output_dir_for(
                        dataset, survey, completeness_root,
                        several=len(datasets) > 1)
                    varcomplete.write_reports(summary, target)
                    do_file = varcomplete.write_apply_labels_do(
                        summary, dataset, target)
                except Exception as exc:
                    # A crash on one dataset is a failure to report, and it must
                    # not hide the remaining datasets or read as a clean skip.
                    totals["failed"] += 1
                    notes.append(f"{dataset.name}: FAILED, "
                                 f"{type(exc).__name__}: {exc}")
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
                    (dataset.name, "bold"),
                    str(counts["variables"]),
                    str(counts["complete"]),
                    str(counts["closed_by_exact_source"]),
                    str(counts["partially_recovered"]),
                    (str(unresolved), "bold red" if unresolved else "green"),
                    mark,
                ])
                if unresolved:
                    label_gaps.append((dataset, target))
                elif varproposals is not None:
                    # Nothing to propose now. Proposal files from an earlier run
                    # would read as today's, so they go.
                    varproposals.remove_stale_outputs(target)
            if rows:
                # A headline, because both sibling tables have one and a reader
                # expects it here. Worst first, because alphabetical order
                # scatters the datasets that need work among the ones that do
                # not; doc-check already sorts this way.
                gapped = sum(1 for r in rows if _as_int(r[5][0]) > 0)
                print(f"{len(datasets)} datasets: {totals['variables']} variables, "
                      f"{totals['complete']} complete, {totals['unresolved']} "
                      f"unresolved in {gapped} dataset(s)")
                rows.sort(key=lambda r: (-_as_int(r[5][0]), r[0][0]))
                ui.flat_table(
                    ["dataset", "variables", "complete", "exact", "partial",
                     "unresolved", "note"],
                    rows,
                    justify={"variables": "right", "complete": "right",
                             "exact": "right", "partial": "right",
                             "unresolved": "right", "note": "right"},
                )
                if notes:
                    ui.footnotes(f"Notes ({len(notes)})", notes)
                ui.styled("complete = every label known · exact = closed from an exact "
                          "source · partial = some labels recovered", "dim")

        if varcomplete is not None and datasets:
            mark, finding = completeness_row(totals, len(datasets))
            board_row(mark, "variable completeness", finding,
                      format_elapsed(time.perf_counter() - completeness_started))

            # -- proposed labels from the survey's own documents (billable) ----
        # Asked here, after the completeness table, because only now is it known
        # how many datasets have a gap worth spending on.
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
            enabled=args.docs_live is not False,
            explicit=args.docs_live is True,
            backend=backend,
            scope="labels",
            label_gap_count=len(label_gaps) if varproposals is not None else 0,
            doc_dir=doc_dir,
            documents=top_docs,
            misfiled=below_docs,
            labels_reason=labels_reason,
        )
        labels_approved = step_consent(labels_action, labels_lines, "label proposals")
        if labels_action == "ask" and not labels_approved:
            labels_skip_reason = "not confirmed"

        if not label_gaps:
            board_row("skip", "label proposals",
                      labels_reason or "every variable is resolved")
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
                print(f"   label proposals FAILED to start: "
                      f"{type(exc).__name__}: {exc}")
                board_row("FAIL", "label proposals",
                          f"could not start: {type(exc).__name__}")
            if adapter is not None:
                budget = getattr(adapter, "budget", None)
                cap = (f"at most {budget.limit} calls" if budget is not None
                       else "one or more calls per dataset")
                print(f"   (backend: {backend}; billable model calls, {cap})")
                sure = unsure = failed = unreadable = empty = 0
                for dataset, target in label_gaps:
                    try:
                        outcome = varproposals.run(
                            survey, target / "variable_completeness.json",
                            target, adapter)
                    except Exception as exc:
                        print(f"   FAILED {dataset.name}: "
                              f"{type(exc).__name__}: {exc}")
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
                    # The cache hits are said out loud. A person who typed yes to
                    # a billable step deserves to know when it cost nothing.
                    free = outcome.get("cache_hits") or 0
                    saved = f", {free} answered from cache" if free else ""
                    print(f"   {dataset.name}: {outcome['status']}, "
                          f"{len(outcome.get('proposals_sure', []))} sure, "
                          f"{len(outcome.get('proposals_unsure', []))} unsure"
                          f"{saved}")
                    if outcome.get("do_file"):
                        print("     proposed labels from documents (NOT run): "
                              f"{Path(outcome['do_file']).name}")
                mark, finding = proposals_row(sure, unsure, failed, len(label_gaps),
                                              unreadable, empty)
                board_row(mark, "label proposals", finding,
                          format_elapsed(time.perf_counter() - proposals_started))

        # -- dataset relationships: consider or dismiss, merge, append ----
        # The last step of the phase, free and local. It reads the same
        # .dta files the profiles were built from and proposes how they
        # assemble; the do-file it writes is a proposal with its save
        # commented out, like the label do-files.
        started = time.perf_counter()
        code = run_step(
            "dataset relationships",
            [str(CODES / "relationships" / "dataset_relationships.py"),
             str(survey), "--out", str(metadata_dir)],
        )
        report = load_json(metadata_dir / "dataset_relationships.json") or {}
        rows_ = report.get("datasets", [])
        if code != 0 or not rows_:
            board_row("FAIL" if code != 0 else "skip", "dataset relationships",
                      f"exited with code {code}" if code != 0
                      else "nothing to relate", _LAST_ELAPSED)
        else:
            dismissed = sum(1 for d in rows_ if d["verdict"] == "DISMISS")
            superseded = sum(1 for d in rows_ if d["verdict"] == "SUPERSEDED")
            issues = len(report.get("issues", []))
            finding = (f"{len(rows_)} datasets, {dismissed} to dismiss, "
                       f"{superseded} superseded, {issues} issue(s)")
            board_row("review" if dismissed or superseded or issues else "ok",
                      "dataset relationships", finding,
                      format_elapsed(time.perf_counter() - started))

        # -- write the labels into the harmonizer workbook -----------------
        # The raw .dta files are NEVER touched. The target is the workbook the
        # variable profiler builds, and only its blank label cells are filled.
        write_labels_to_workbook(survey, label_gaps, getattr(args, "workbook", None))
        print_board(phase_started_at)

    # -- the second phase, offered only when readiness is clear ------------
    offer_variable_and_categories(survey, out_root, variable_and_categories_phase)

    # -- the chat, over everything both phases wrote -----------------------
    if args.no_chat:
        ui.styled(f"\nDone. Reports are under {out_root}", wrap=False)
        return
    print("\n=== readiness chat ===")
    raise SystemExit(subprocess.run(build_chat_command()).returncode)


if __name__ == "__main__":
    main()
