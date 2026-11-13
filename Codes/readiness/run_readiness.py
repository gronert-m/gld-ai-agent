#!/usr/bin/env python3
r"""One command for the whole readiness pipeline.

    harmonization-readiness <survey folder>

The survey folder is the container that holds the raw and harmonized pair,
for example GEO_2024_LFS with GEO_2024_LFS_V01_M and
GEO_2024_LFS_V01_M_V01_A_GLD inside it. That is the same folder data-check takes.

This command answers ONE question: are this survey's data and documents
in order. Nothing else belongs in it.

  1. data-check      compares the dataset copies, reports what needs converting
  2. conversion      offered when .dta files are missing: the plan is shown,
                     a person types yes, Stata writes into Data/Stata, and
                     data-check re-runs so the fresh .dta files are verified
  3. the data agent  offered once the datasets are settled and BEFORE
                     doc-review spends anything, so a person can work on the
                     data without buying document classification first.
                     When it changed something, data-check runs again, and
                     the doc check runs again before the closing
  4. doc-review      classifies everything at the top of Doc (billable;
                     after its own question), prints the doc-check screen
                     with its proposed actions, offers the doc-check agent,
                     and asks one typed yes per action before anything moves
  5. the summary     the board and the readiness verdict, over data and
                     documents only
  6. the chat        a conversation over everything this command wrote, with
                     tools that read the survey's own files and a few gated
                     write tools (waive, rename, move) that each wait for a
                     typed yes. When it changed something, data-check and
                     the doc check run again, and the closing prints the
                     verdict of the readiness rule on the fresh records

THE VERTICAL SCREEN. CHANGED (2026-10-02, screens build): the run prints
the vertical screen of readiness_blocks.py by default: a blue title box,
the blocks SIGN-IN, DATA and DOCUMENTS with one fact a line, and one
verdict over data and documents. For each file that needs converting, it
asks to convert it, then to move it to the Archive of its folder (such as
Data/Original/Archive), and the data
agent question names a file that stays. The data agent question shows only
when data-check has a finding. The answer "back" returns to the question
before. GLD_SCREEN=long keeps the long screens that main() prints below.

A change is read from the change records of the session (fresh_checks):
a move, rename, copy, waiver, filing, conversion, archive or note write
of the agent. The doc check runs again free from the answer cache. When
it needs fresh paid calls, it asks first with the cost text of the chat's
run_doc_check, and a no leaves the old record. The doc-check agent runs
inside doc-review, which reads the documents again after it, so only
data-check runs again after that agent.

THE LABEL CHECK, THE VARIABLE LABELS, THE DATASET CLASSIFICATION AND THE
ASSEMBLY ARE A SEPARATE COMMAND, harmonization-prep, run independently and
by hand once this one has come out clear. A label gap is not an answer to
the readiness question, and mixing the two meant a survey with perfect
data and documents still read as unfinished because forty variables had
no label. harmonization-prep reads this command's own logs to make sure
it never checks a dataset still mid-conversion or labels a survey whose
documents were never filed.

Everything this run produces lands in ONE place inside the survey:

    <*_A_GLD>/Work/harmonization-readiness/
        metadata/    data-check reports and the chat's proposals log
        docreview/   doc-review outputs, when that step ran

harmonization-prep reads the data log and the doc log here, for its gate,
and writes nothing here. It keeps every output of its own in the
survey's Work/harmonization-prep folder.

If the survey folder has no Work folder yet, it is created. Data and Doc
change only on a typed yes: the conversion writes .dta files into
Data/Stata, and doc-review files documents into the two Doc subfolders
after showing the whole list of renames and asking.

Every step is on by default, so the survey folder is the only argument you
need. The two steps that have a side effect ask before they act:

  * The conversion runs Stata and writes .dta files. It shows the plan and
    waits for a typed yes, and it does not ask at all when nothing is left
    to convert. --no-convert turns the offer off.
  * Doc-review sends data to a model, and those calls are billable. It asks
    once, naming what will be sent. --no-docs turns it off. --docs-live is
    the same consent given up front, so it does not ask, which is what a
    script wants. A run whose input is closed, as a scheduled run's usually
    is, skips it; pass --no-docs to be certain.

--auto runs the whole command with no question (added 2026-11-12). The
flag is the consent: each question of the vertical screen prints with its
automatic answer (auto_run.py), so the run converts the files, runs the
billable document check and the billable document map, files the
documents and copies Doc into the adaptation folder. One block at the
start lists the paid steps with their request limits. No agent and no
chat opens. --no-convert and --no-docs still turn their step off. A
question that needs a real choice gets no answer, and the run lists it at
the end under "POINTS FOR A PERSON" and ends with exit code 4.

That model step, the data agent and the chat use one route: the World
Bank gateway. It needs WB_TEAM_NAME (the classifier signs in with the bank
token, model from MAIFACTORY_MODEL). Without WB_TEAM_NAME, data-check and
the conversion still run, because they call no model. Every model step is
skipped, the agent and the chat are not opened, and the run says once to
set WB_TEAM_NAME. There is no other model route, and no personal API key is
ever read.

Before any model step, the run asks once which sign-in to use: App
(client credentials, World Bank network only, not on the VPN) or Desktop
(gateway_sign_in.py). --sign-in app or --sign-in desktop answers with no
prompt. A run with no person at the keyboard takes WB_AUTH_METHOD from the
settings. The answer reaches every child process. A run that cannot make a
model call (no team name, or --no-docs with --no-chat) does not ask.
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
import gateway_sign_in  # noqa: E402
from wb_auth import NO_TEAM_SENTENCE, team_name  # noqa: E402
from survey_paths import survey_folder_of  # noqa: E402
# The one readiness rule. The closing lines ask it, and so do the chat and
# the harmonization-prep gate.
from readiness_rule import (  # noqa: E402
    DATA_STOP_WORDS as _DATA_COUNT_ITEMS, decide_readiness, find_doc_dir,
)
# The reruns after an agent session that changed something.
import fresh_checks  # noqa: E402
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
    # Reading .xlsx documents and datasets: describe_dataset, the document
    # check and the label proposals open them.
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
    # The code-change tools of the prep chat run the tests with it. Without
    # it, run_code_tests refuses and runs nothing.
    "pytest": "pytest",
}
if sys.platform == "win32":
    # The Python COM driver for the .doc/.xls/.ppt upgrades. The bank
    # laptops block every scripting route to Office: PowerShell runs in
    # Constrained Language Mode (New-Object -ComObject refused) and the
    # application control policy blocks the Windows Script Host outright.
    # pywin32 needs no shell, so no shell policy can touch it.
    REQUIRED_PACKAGES["win32com"] = "pywin32"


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
    if os.environ.get("GLD_INSTALL_ROOT"):
        sys.exit("This GLD installation is missing packages. Run gld doctor. "
                 "The installed release never adds unpinned packages during a survey run.")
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
        # One dataset stored in two ways in Data/Stata. prep would merge or
        # append the copies, so a person chooses one first.
        "possible alternate representation groups":
            counts.get("possible_variant_groups", 0),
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


def fresh_json(path: Path, started: float) -> Any:
    """The file's JSON, only when it was written at ``started`` or later.

    A file from an earlier run must read as absent, the same rule
    record_data_check applies to the data-check report. The two-second
    margin covers file systems with coarse timestamps.
    """
    try:
        if path.stat().st_mtime < started - 2:
            return None
    except OSError:
        return None
    return load_json(path)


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
    "convert_nesstar": "bold cyan",
    "already_converted_from_nesstar": "green",
    "already_stata_available": "green",
    "already_stata_available_content_match": "green",
    "already_stata_available_content_ambiguous": "yellow",
    "held_back_unverifiable": "yellow",
    "held_back_possible_dataset_variant": "yellow",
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
    order = {"convert_to_stata": 0, "convert_nesstar": 0,
             "already_stata_available_content_ambiguous": 1,
             "held_back_unverifiable": 1, "unsupported_manual_conversion": 1,
             "held_back_possible_dataset_variant": 1,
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
        elif action == "convert_nesstar":
            sentence = (f"Convert {source} with Python (nesstar-converter), "
                        "one .dta per dataset inside it.")
            detail = note
        elif action == "already_converted_from_nesstar":
            sentence = f"{source} is already converted from this container."
            detail = note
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
        elif action == "held_back_possible_dataset_variant":
            # A safety hold: the source may already be in Data/Stata,
            # stored another way. The note names every candidate.
            sentence = (f"{source} is held back: it may be an alternate "
                        "representation of a .dta in Data/Stata.")
            detail = _after(note, "Held back:") or note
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

    to_convert = (list(plan.get("to_convert", []))
                  + list(plan.get("to_convert_nesstar", [])))
    if to_convert:
        if last:
            lines.append(f"a conversion last ran {_ago(last.get('at_utc'))}; "
                         f"{len(to_convert)} file(s) still need converting.")
        return True, lines

    # The status line above the itemised list already says there is nothing
    # to convert, and the list names every file, so repeating the count here
    # said the same thing a third time.
    if last:
        when = _ago(last.get("at_utc"))
        # A failed run records its planned files under "converted" with
        # target_exists false. Only a record whose target was written is
        # real work, so a failed run gets no credit for .dta files that
        # somebody made by hand afterwards.
        converted = [record for record in last.get("converted", [])
                     if not isinstance(record, dict)
                     or record.get("target_exists", True)]
        failed = (last.get("status") == "conversion_failed"
                  or last.get("returncode") not in (0, None))
        if failed:
            if converted:
                lines.append(f"the last conversion run failed {when}, but it "
                             f"wrote {len(converted)} file(s) before it "
                             "failed; see conversion_history.json.")
            else:
                lines.append(f"the last conversion run failed {when} and "
                             "wrote nothing; the .dta files present were "
                             "made outside that run. See "
                             "conversion_history.json.")
        elif converted:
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
    """The World Bank gateway ("wb_gateway") when WB_TEAM_NAME is set.

    The gateway is the only model route. There is no fallback: a machine
    without the team name gets None, and every model step says so and
    makes no call. MAI_TEAM_NAME counts as the team name too
    (wb_auth.team_name). CHANGED (2026-10-27, check audit): after a sign-in
    that did not complete (model_off), the answer is None for the rest of
    the launch.
    """
    if _MODEL_OFF.get("why"):
        return None
    if team_name():
        return "wb_gateway"
    return None


# Added 2026-10-27 (check audit): the stop text of a sign-in that did not
# complete. The launch then runs its free steps and skips the model steps.
# The owner: "checks flag, never block".
_MODEL_OFF: dict[str, str] = {}


def model_off(why: str) -> None:
    """Skip every model step of this launch, because the sign-in did not
    complete. ``why`` is the stop text of gateway_sign_in.settle."""
    _MODEL_OFF["why"] = why or gateway_sign_in.NOT_SIGNED_IN


def sign_in_or_flag(args: argparse.Namespace, settle_with, say) -> str:
    """Settle the sign-in. On a stop text, flag it and skip the model steps.

    ``settle_with`` calls gateway_sign_in.settle and returns (method,
    stop). ``say`` shows the one flag line. Returns the stop text, "" when
    the sign-in completed. CHANGED (2026-10-27, check audit): the launch
    ended with exit code 1 on a stop text, before the free data check.
    """
    _MODEL_OFF.clear()
    _, stop = settle_with(args.sign_in)
    if stop:
        model_off(stop)
        say(f"{stop} {gateway_sign_in.SKIP_MODEL_STEPS}")
    return stop


def asks_sign_in(args: argparse.Namespace, backend: str | None) -> bool:
    """Whether this launch can make a model call, so it asks the sign-in
    question. No backend means no model step. --no-docs with --no-chat
    leaves no model step either: doc-review, the data agent and the chat
    are all off."""
    if backend is None:
        return False
    return not (args.docs_live is False and args.no_chat)


# CHANGED (2026-10-16): the confirmation boxes of this file no longer show
# this sentence. The owner, 2026-10-15: "No need to mention that in the
# console (like anyhting yes, y, yeah is recognized... tahts so ai)".
# Every gate reads the answer with ui.is_yes. The constant stays only for
# run_harmonization_prep.py, which imports it and belongs to the prep agent.
CONSENT_CONTRACT = "Yes, y or yeah all mean yes. Anything else means no, including Enter."


def ask_to(action: str, lines: list[str], title: str) -> bool:
    """Show a confirmation box and read the answer. One shape for every
    gate that spends money or writes a file."""
    ui.confirm_panel(title, list(lines))
    try:
        answer = ui.ask(f"  Type yes to {action}: ")
    except EOFError:
        # A scheduled run has no keyboard, and silence is never consent.
        answer = ""
    return ui.is_yes(answer)


def agent_offer_reason(no_chat: bool, backend: str | None) -> str:
    """Why the data agent should not be offered, or "" when it should be.

    Pulled out of the run so it can be tested without a survey, a model or
    a terminal.

    Two reasons, both about the machine: the agent was turned off, or
    there is nothing for it to talk to. The document agent used to be
    gated here too; doc-review asks its own agent question in-flow now,
    inside run_full, so this function only guards the data agent.

    A survey with no FINDINGS is still offered its agent. Nothing to fix
    is not a reason to withhold it, because a person may simply want to
    ask what the run found.
    """
    if no_chat:
        return "--no-chat was given"
    if backend is None and _MODEL_OFF.get("why"):
        # Added 2026-10-27 (check audit).
        return gateway_sign_in.NOT_SIGNED_IN
    if backend is None:
        return "no model backend"
    return ""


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
                     scope: str = "all", off_flag: str = "--no-docs"
                     ) -> tuple[str, list[str], str]:
    """What a billable step should do, and what to say before it runs.

    Two steps spend money across the two commands: doc-review in
    harmonization-readiness, the label proposals in harmonization-prep.
    Each asks its own question, beside the work it does, so nobody
    consents to something several screens away. ``scope`` selects which
    step this plan is for: "documents", "labels", or "all" for both
    together. ``off_flag`` is the CALLER's own name for "enabled" is
    False, since the two commands spell it differently (--no-docs here,
    --no-labels in harmonization-prep) and naming the wrong one would
    send a person looking for a flag that does not exist.

    Returns (action, lines, short). The action is "skip", "ask", or "run",
    where "run" means the flag was given by hand and that is already the
    consent. ``lines`` is said once, in full. ``short`` is the same reason
    in a few words, for the steps further down that must each say they were
    skipped without repeating the whole paragraph.
    """
    if not enabled:
        return "skip", [f"{off_flag} was given: no model call was made, and "
                        "no document was read or moved."], f"{off_flag} was given"
    if backend is None and _MODEL_OFF.get("why"):
        # Added 2026-10-27 (check audit): the sign-in did not complete.
        why = gateway_sign_in.NOT_SIGNED_IN
        return "skip", [f"{why}, so this step is skipped."], why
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


def print_board() -> None:
    if _BOARD:
        ui.step_table(_BOARD)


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
        ("possible alternate representation groups",
         counts.get("possible_variant_groups", 0)),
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



def nothing_to_convert_lines(report: Any, code: int) -> list[str]:
    """What the conversion step says when no conversion is left.

    It speaks for the conversion alone and never calls the data ready.
    Data-check judges readiness, and the verdict at the end of the run says
    it. This line once printed "the data is ready" from the conversion plan
    alone, so a person read ready here and then "needs a person" at the end,
    from the same report. When data-check flagged anything, the finding the
    board carries is named here too, from the same function.
    """
    lines = ["every source file already has its .dta."]
    mark, finding = data_check_row(report, code)
    if mark == "FAIL":
        lines.append(f"data-check did not finish: {finding}. Nothing about the "
                     "data can be called ready until it runs.")
    elif mark != "ok":
        lines.append(f"data-check still has open findings: {finding}. The "
                     "verdict at the end of the run says what needs a person.")
    return lines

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


def conversion_failure_finding(code: int, prep: Any) -> str:
    """The board's line for a conversion run that exited nonzero.

    The exit code alone cannot name the converter that failed. A failed
    Nesstar container makes the whole run exit 1 while Stata itself
    exited 0, and Python (nesstar-converter) writes those containers.
    The run's own summary carries both facts, so the line reads them
    from it. Without a fresh summary only the exit code is known.
    """
    if not isinstance(prep, dict):
        return f"the conversion exited with code {code}"
    parts: list[str] = []
    stata_code = prep.get("returncode")
    stata_ran = bool(prep.get("converted_count"))
    if stata_ran and stata_code not in (0, None):
        parts.append(f"Stata exited with code {stata_code}")
    nesstar_errors = prep.get("nesstar_errors") or []
    if nesstar_errors:
        parts.append("Python (nesstar-converter) failed on "
                     f"{len(nesstar_errors)} container(s)")
        if stata_ran and stata_code == 0:
            parts.append("Stata itself exited 0")
    if not parts:
        return f"the conversion exited with code {code}"
    return "; ".join(parts)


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


def active_waiver_names(metadata_dir: Path, doc_dir: Path) -> set[str]:
    """The files whose HR finding a person waived, still binding.

    The same rule doc_check.load_waivers applies: a waiver counts for each
    file that the intake takes in, also when the file changed after the
    waiver (voided_waiver_names names those files for their flag). Read
    here too, so the board and the doc-check screen printed in the same
    run cannot disagree about who still needs a person. CHANGED
    (2026-10-28, stale texts): this said that a waiver dies with the
    content it described, which was the rule before 2026-10-27.

    CHANGED (2026-10-27, check audit): this function had its own copy of
    the rule, and the copy counted a waiver only on a file directly in
    Doc. It now calls doc_check.load_waivers, so a waiver on a file that
    the intake took from Doc/Questionnaires or Doc/Technical counts on the
    board too. The owner: "Override that! I'm already telling you what to
    do."
    """
    import readiness_rule  # noqa: PLC0415

    try:
        tools = readiness_rule._load_doc_check()
        if tools is None:
            return set()
        return set(tools.load_waivers(Path(metadata_dir) / "waivers.json",
                                      Path(doc_dir)))
    except Exception:
        return set()


def voided_waiver_names(metadata_dir: Path, doc_dir: Path) -> dict[str, str]:
    """{file name: the waiver's reason} for waivers whose file changed.

    The sha256 that the waive tool recorded, compared with the file: an
    entry whose target still sits at its place with different bytes is a
    waiver of a changed file. The waiver still counts, and the closing
    summary names the file with the flag "changed after your waiver". A
    target that is gone is not named, because filing and archiving remove
    files legitimately. The function keeps its name for its callers.
    CHANGED (2026-10-28, stale texts): this said that such a waiver is
    dead and no longer covers the file, which was the rule before
    2026-10-27.

    CHANGED (2026-10-27, check audit): the function calls
    doc_check.voided_waivers in place of its own copy of the rule, as
    active_waiver_names does.
    """
    import readiness_rule  # noqa: PLC0415

    try:
        tools = readiness_rule._load_doc_check()
        if tools is None:
            return {}
        return dict(tools.voided_waivers(
            Path(metadata_dir) / "waivers.json", Path(doc_dir)))
    except Exception:
        return {}


def _needs_person_why(row: dict) -> str:
    """The reason a document needs a person, for the summary table.

    The blocking condition wins over the evidence. An unreadable file keeps
    its evidence beside the condition, because "file_unreadable" alone does
    not say what is wrong with the file, and the evidence does: for example
    "Corrupted: the PDF does not open: EOF marker not found."
    """
    codes = row.get("blocking_conditions") or ""
    evidence = row.get("evidence_summary") or ""
    if codes and evidence and "file_unreadable" in codes:
        return f"{codes}: {evidence}"
    return codes or evidence


def doc_review_row(csv_path: Path, log_path: Path | None = None,
                   waived: set[str] | None = None
                   ) -> tuple[str, str, list[list[str]]]:
    """(mark, finding, the rows that need a person) from doc-review's outputs.

    Each detail row is ``[file, why]``. The why is the blocking condition when
    the classifier raised one, and the evidence summary otherwise. An
    unreadable file shows both (see _needs_person_why). The audit
    log is read for a batch halt, which the review table does not carry: a
    halted batch files nothing, however many rows say auto_file.
    """
    try:
        with open(csv_path, newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
    except (OSError, ValueError):
        return "FAIL", "no review table was written", []
    needs = [r for r in rows
             if r.get("recommended_action") == "needs_human"
             and r.get("original_filename") not in (waived or set())]
    waived_count = sum(1 for r in rows
                       if r.get("recommended_action") == "needs_human"
                       and r.get("original_filename") in (waived or set()))
    auto = sum(1 for r in rows if r.get("recommended_action") == "auto_file")
    detail = [[r.get("original_filename", ""), _needs_person_why(r)]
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
               f"{len(needs)} need a person"
               + (f", {waived_count} waived" if waived_count else ""))
    return ("review" if needs else "ok"), finding, detail


# What each open data-check count means, spoken as one pending item, is
# _DATA_COUNT_ITEMS, imported from readiness_rule.DATA_STOP_WORDS above, so
# the closing and the rule say a count in the same words.


def _variant_item(group: dict, number: int) -> str:
    """One possible-variant group as a pending item, in data-check's words.

    Imported rather than copied, the same rule as _compared_phrase. When
    the module cannot load, the item still names the files.
    """
    try:
        sys.path.insert(0, str(CODES / "datacheck"))
        import data_check  # noqa: PLC0415

        return data_check.variant_summary_sentence(group, number)
    except Exception:  # noqa: BLE001 - the closing must still draw
        files = ", ".join(str(entry.get("name", ""))
                          for entry in group.get("files", []) or [])
        return (f"Group {number} of possible alternate representations: "
                f"{files}.")


def data_pending_items(report: Any,
                       board: list[tuple[str, str, str, str]]) -> list[str]:
    """The data-side items that keep harmonization-prep waiting.

    An empty list means the data check is settled: this run wrote a
    fresh report, harmonization can begin, and every count is zero.
    ``report`` is the report this run accepted as fresh, never one read
    from disk, so a crash can never look settled.
    """
    items: list[str] = []
    if not isinstance(report, dict):
        items.append("data-check wrote no fresh report this run; any "
                     "data_check.json on disk is from an earlier run")
    else:
        if report.get("status") == "no_source_datasets":
            items.append("nothing delivered yet: Data/Original and "
                         "Data/Stata are empty")
        elif not report.get("harmonization_can_begin"):
            items.append("no .dta in Data/Stata, so there is nothing to "
                         "harmonize yet")
        counts = report.get("counts", {})
        for key, words in _DATA_COUNT_ITEMS.items():
            n = counts.get(key, 0)
            if n:
                items.append(f"{n} {words}")
        for number, group in enumerate(
                report.get("possible_variant_groups") or [], 1):
            items.append(_variant_item(group, number))
        if not items and report.get("status") == "completed_with_findings":
            # The report's own status is the last word, the same rule
            # data_check_row follows: the closing must never read as
            # settled over a run data-check itself marked as having
            # findings.
            items.append("data-check reports findings; see its row on "
                         "the board")
    for mark, step, finding, _ in board:
        # A conversion row marked review repeats a count already listed
        # (files still to convert, or no fresh report), so only a failed
        # conversion adds an item: its finding names the converter that
        # failed, which no count carries.
        if step == "conversion" and mark == "FAIL":
            items.append(f"the conversion failed: {finding}")
    return items


def doc_pending_items(ran_docs: bool,
                      board: list[tuple[str, str, str, str]],
                      screen: Any, proposed: Any,
                      voided: dict[str, str] | None = None) -> list[str]:
    """The document-side items that keep harmonization-prep waiting.

    An empty list means the document check ran this run, ended PROCEED,
    left no proposed action open, no waived file changed after its waiver,
    and no settled-Doc promotion is waiting. CHANGED (2026-10-28, stale
    texts): "no waiver died" was the rule before 2026-10-27. A waiver of a
    changed file still counts, and its item is a flag. A waived finding
    adds no item: the doc check
    already reads a waived file as settled, so a survey whose every
    remaining finding is waived ends PROCEED.

    ``screen`` and ``proposed`` are doc_check_screen.json and
    proposed_actions.json as this run left them, or None when doc-review
    wrote no fresh copy.
    """
    items: list[str] = []
    if not ran_docs:
        row = next((r for r in board if r[1] == "doc-review"), None)
        why = row[2] if row else "the billable step was declined or skipped"
        items.append(f"the documents were not classified this run: {why}")
        return items
    if not isinstance(screen, dict):
        items.append("doc-review ran, but wrote no fresh doc-check screen "
                     "this run; treat the documents as unsettled")
        return items
    state = str(screen.get("state") or "")
    if state != "PROCEED":
        reasons = [str(reason) for reason in (screen.get("reasons") or [])]
        said = "; ".join(reasons) if reasons else "no reason was recorded"
        items.append(f"the doc check ended {state}: {said}")
    hr_files = [str(row.get("file")) for row in (screen.get("rows") or [])
                if isinstance(row, dict) and row.get("action") == "HR"]
    if hr_files:
        shown = ", ".join(hr_files[:DETAIL_ROWS])
        if len(hr_files) > DETAIL_ROWS:
            shown += f", +{len(hr_files) - DETAIL_ROWS} more"
        items.append(f"the file(s) that need a person: {shown}")
    # The promotion block is written by run_full's closing offer. The
    # sentence matches the session recap's pending line word for word,
    # so the board and the recap tell one story. Reading the block here
    # (instead of hashing the target tree) keeps this computation free
    # of OneDrive hydration.
    promotion = screen.get("promotion") if isinstance(screen, dict) else None
    if state == "PROCEED" and isinstance(promotion, dict):
        # CHANGED (2026-10-20, exact mirror): a file that moves to the
        # archive or is replaced waits for the copy too.
        try:
            waiting = sum(int(promotion.get(key) or 0)
                          for key in ("to_copy", "to_replace", "to_archive"))
        except (TypeError, ValueError):
            waiting = 0
        if waiting > 0:
            items.append("the settled Doc is not yet copied to the "
                         "_A_GLD folder")
    open_actions = (proposed.get("actions") or []) \
        if isinstance(proposed, dict) else []
    if open_actions:
        items.append(f"{len(open_actions)} proposed action(s) are still "
                     "open; see proposed_actions.json")
    # CHANGED (2026-10-27, check audit): the item said that the waiver is
    # void. The waiver of a changed file still counts now, with a flag.
    for name, reason in sorted((voided or {}).items()):
        items.append(f"{name} changed after your waiver, and the waiver "
                     f"still counts; it said: {reason}")
    for mark, step, finding, _ in board:
        # ran_docs is true on exit 1 too, and exit 1 means a file failed
        # to move. The screen alone cannot say that.
        if step == "doc-review" and mark == "FAIL":
            items.append(f"doc-review: {finding}")
    return items


def closing_lines(doc_items: list[str], data_items: list[str],
                  survey: Path | str, readiness: Any = None
                  ) -> list[tuple[str, str]]:
    """The closing lines under the verdict box, as (text, style) pairs.

    ``readiness`` is the readiness rule's answer for the survey
    (readiness_rule.Readiness), the same answer harmonization-prep uses.
    The closing never points at prep when prep would refuse, and it never
    says "Not ready" when prep would pass:

      not ready, items      the review instruction with this run's items,
                            documents first, because the doc check gates
                            more of the downstream work
      not ready, no item    "Not ready for harmonization-prep:" and the
                            rule's reasons
      ready, no item        the next-step line
      ready, items          the next-step line, then "Also open" with the
                            items, which do not stop prep

    A call with no ``readiness`` gives the closing of earlier versions:
    the next-step line only when both item lists are empty.
    """
    ready = bool(getattr(readiness, "ready", False))
    next_line = (f"next: harmonization-prep {survey} for the label check, "
                 "the variable labels, the dataset classification and the "
                 "assembly", "dim")
    # Added 2026-10-15 (data waiver): the data files that a waiver moved to
    # Data/Original/Archive, with the reason, under a ready verdict.
    caveats = list(getattr(readiness, "caveats", []) or [])
    if ready:
        lines = [next_line]
        if caveats:
            lines.append(("Waived data files, in the archive and out of "
                          "every check:", "yellow"))
            lines += [(f"  - {caveat}", "") for caveat in caveats]
        # CHANGED (2026-10-27, check audit): the header said that the last
        # recorded runs of both checks are clean. A ready verdict can now
        # carry flags of the rule, for example a doc check that did not
        # run, and the flags come first in the list. The owner: "checks
        # flag, never block".
        flags = [flag for flag in getattr(readiness, "flags", []) or []
                 if flag]
        items = [*flags, *[item for item in [*doc_items, *data_items]
                           if item not in flags]]
        if items:
            lines.append(("Also open. These do not stop harmonization-prep:",
                          "yellow"))
            lines += [(f"  - {item}", "") for item in items]
        return lines
    if not doc_items and not data_items:
        if readiness is None:
            return [next_line]
        # CHANGED (2026-10-27, check audit): the stops come first. A
        # verdict from before the flags has no stops, so its reasons
        # follow as before.
        shown = (list(getattr(readiness, "stops", []) or [])
                 or list(readiness.reasons))
        return ([("Not ready for harmonization-prep:", "yellow")]
                + [(f"  - {reason}", "") for reason in shown])
    lines: list[tuple[str, str]] = []
    if doc_items:
        lines.append(("Not ready for harmonization-prep. Please review the "
                      "doc check for the pending issues:", "yellow"))
        lines += [(f"  - {item}", "") for item in doc_items]
    if data_items:
        head = ("Please review the data check too, for the pending issues:"
                if doc_items else
                "Not ready for harmonization-prep. Please review the data "
                "check for the pending issues:")
        lines.append((head, "yellow"))
        lines += [(f"  - {item}", "") for item in data_items]
    return lines


def doc_review_command(doc_dir: Path, out_dir: Path, metadata_dir: Path,
                       model_config: Path) -> list[str]:
    """The doc-review command line, with a fresh run id.

    run_full names its audit file doc_actions_<run id>.log and replaces
    the file each run. Without a unique id every run falls back to
    RUN_LOCAL, and one run's audit trail overwrites the last one's. The
    id comes from runlog.new_run_id, so the audit file and the log
    entries of a run group under the same id.
    """
    import runlog  # noqa: PLC0415

    return [str(CODES / "docreview" / "run_full.py"),
            "--doc-dir", str(doc_dir), "--out", str(out_dir),
            "--metadata-dir", str(metadata_dir),
            "--model-config", str(model_config),
            "--run-id", runlog.new_run_id()]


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


def rerun_the_doc_check(args: argparse.Namespace, docs_action: str,
                        docs_approved: bool, doc_dir: Path | None,
                        docreview_dir: Path, metadata_dir: Path,
                        survey: Path) -> Any:
    """The doc check again after an agent change (fresh_checks).

    Free from the answer cache. A paid run asks first with the cost text
    of the chat's run_doc_check, except when the person said no to
    doc-review this run, or gave --no-docs, or no model route is set. A
    run that does not happen leaves the old record.
    """
    if args.docs_live is False:
        may_ask, why = False, "--no-docs was given"
    elif docs_action == "ask" and not docs_approved:
        may_ask, why = False, "the billable doc-review was declined this run"
    elif detect_model_backend() is None:
        may_ask, why = False, "no model route is set"
    else:
        may_ask, why = True, ""
    return fresh_checks.rerun_doc_check(
        doc_dir=doc_dir, docs_dir=docreview_dir, metadata_dir=metadata_dir,
        survey_id=survey.name, who="harmonization-readiness",
        confirm=ui.ask, may_ask=may_ask, why_not_ask=why)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("survey_dir", type=Path, nargs="?", default=None,
                        help="the survey container folder, e.g. GEO_2024_LFS "
                             "(holding the *_M and *_A_GLD pair)")
    parser.add_argument("--configure", action="store_true",
                        help="run the one-time setup interview (team name, "
                             "Stata path, model, gateway sign-in) and exit")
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
                        help="run doc-review against the World Bank "
                             "gateway, which needs WB_TEAM_NAME. On by "
                             "default, and it asks first because the calls "
                             "are billable. Passing this flag IS the "
                             "consent, so it does not ask")
    parser.add_argument("--no-docs", dest="docs_live", action="store_false",
                        help="skip doc-review; makes no model call and "
                             "moves no document")
    parser.add_argument("--no-chat", action="store_true",
                        help="run the checks and stop; do not open the chat")
    parser.add_argument("--auto", action="store_true",
                        help="run each step with no question. This flag IS "
                             "the consent: the run converts the files, "
                             "runs the billable document check and the "
                             "billable document map, files the documents "
                             "and copies Doc into the adaptation folder. "
                             "No agent and no chat opens. --no-convert and "
                             "--no-docs still turn their step off. A point "
                             "that needs a person goes on a list at the "
                             "end, and the exit code is then 4")
    parser.add_argument("--no-install", action="store_true",
                        help="fail on a missing package instead of installing it")
    gateway_sign_in.add_flag(parser)
    # One choice left. The option stays so a command line that already
    # says --provider company keeps working.
    parser.add_argument("--provider", choices=("company",),
                        default="company",
                        help="the model route for the chat; the World Bank "
                             "gateway is the only one")
    # None means "the default, nobody said anything". It is not the same as
    # True: an explicit --docs-live is consent to spend, and skips the
    # question that the default has to ask.
    parser.set_defaults(convert=None, docs_live=None)
    args = parser.parse_args()
    # Only the flag --auto starts an automatic run. A mark that is left in
    # the environment must not answer a paid question in a normal run.
    if not args.auto:
        os.environ.pop("GLD_AUTO", None)
        os.environ.pop("GLD_AUTO_POINTS", None)

    if args.configure:
        gld_settings.configure()
        return
    if args.survey_dir is None:
        parser.error("give the survey folder, or run --configure for setup")

    survey = args.survey_dir.resolve()
    if not survey.is_dir():
        sys.exit(f"not a folder: {survey}")
    # A run started at the master or harmonized folder must climb to the
    # survey folder BEFORE find_work_folder runs, or Work would be created
    # inside the master folder.
    normalized = survey_folder_of(survey)
    if normalized != survey:
        kind = "harmonized" if survey.name.endswith("_A_GLD") else "master"
        print(f"the given folder is the {kind} folder; using its parent "
              f"{normalized.name} as the survey folder")
        survey = normalized

    ensure_dependencies(auto_install=not args.no_install)

    out_root = find_work_folder(survey) / OUT_DIRNAME
    metadata_dir = out_root / "metadata"
    docreview_dir = out_root / "docreview"
    metadata_dir.mkdir(parents=True, exist_ok=True)

    if args.auto:
        # Added (2026-11-12, --auto): the command line is the consent.
        # Each question gets its automatic answer (auto_run), no chat
        # opens, and the run uses the vertical screen.
        import auto_run  # noqa: PLC0415

        auto_run.start()
        args.no_chat = True

    # CHANGED (2026-10-02, screens build, option B1): the vertical screen
    # of readiness_blocks is the default. The long screens below stay
    # behind GLD_SCREEN=long.
    if args.auto or \
            os.environ.get("GLD_SCREEN", "").strip().casefold() != "long":
        import readiness_blocks  # noqa: PLC0415

        try:
            raise SystemExit(readiness_blocks.run_blocks(
                args, survey, out_root, metadata_dir, docreview_dir))
        finally:
            if args.auto:
                auto_run.finish()

    def data_consent(question: str, approved: bool) -> None:
        """One consent entry in the data log. Never stops the run.

        The disk cannot hold a decline: a survey where somebody refused
        the conversion looks exactly like one nobody opened. The agent
        yes is logged too, because an agent session leaves no action
        record of its own in this log to serve as proof.
        """
        try:
            import runlog  # noqa: PLC0415

            runlog.RunLog(metadata_dir, "data", survey.name).record(
                "consent", actor="person",
                outcome="done" if approved else "declined",
                answer="yes" if approved else "no", question=question)
        except Exception:
            pass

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
        ui.styled("No model backend, so doc-review, the agent and the chat "
                  "will be skipped.", "yellow")
        ui.styled(NO_TEAM_SENTENCE, "dim")
    # The sign-in question, once per launch and before any model step. The
    # answer reaches doc-review, the data agent and the chat through the
    # environment, so none of them asks again. CHANGED (2026-10-27, check
    # audit): an App answer with a missing value ended the launch here.
    # It is a flag now: the run makes no model call and runs the free
    # steps (sign_in_or_flag).
    _MODEL_OFF.clear()
    if asks_sign_in(args, detect_model_backend()):
        sign_in_or_flag(
            args, lambda flag: gateway_sign_in.settle(flag, ask=ui.ask),
            lambda text: ui.styled(text, "yellow"))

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
        # --metadata-dir matters even on a dry run: the planner reads
        # the Nesstar receipt from it, and without the flag it looks in
        # the old ai_run default and re-offers containers already done.
        run_step("conversion plan (dry run)",
                 [str(converter), str(survey), "--dry-run",
                  "--metadata-dir", str(metadata_dir),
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
        nesstar_count = len(plan.get("to_convert_nesstar", [])
                            if isinstance(plan, dict) else [])
        stata_exe, no_stata = find_stata()
        # A held-back source is not converted and is not done either: a
        # person decides first. The status and the board say so.
        held = len(plan.get("held_back") or []) if isinstance(plan, dict) else 0
        held_words = f"nothing converted; {held} source file(s) held back for a person"

        # The status first, in one word, then the file-by-file reasons under
        # it. A reader wants to know whether there is work before they read
        # about any particular file.
        if not needs_question and held:
            ui.styled_pair("conversion status", held_words[:1].upper() + held_words[1:],
                           "bold yellow")
        elif not needs_question:
            ui.styled_pair("conversion status", "Nothing to convert", "bold green")
        else:
            ui.styled_pair("conversion status",
                           f"{to_convert + nesstar_count} file(s) to convert",
                           "bold cyan")
        ui.numbered(items)
        for note in notes:
            print("   " + note)

        if not needs_question:
            board_row("review" if held else "skip", "conversion",
                      held_words if held else "nothing left to convert")
            # There used to be a courtesy question here, whether to carry
            # on, which changed nothing either way. The agent question a
            # few lines below now asks something real at the same moment,
            # and two questions in a row, the first of them empty, is how
            # people learn to stop reading them. Only the next step is
            # named, and only when the agent will really be offered.
            first, *rest = nothing_to_convert_lines(accepted["report"], code)
            if held:
                first = (f"no source file was converted; {held} held back for a "
                         "person, as listed above.")
            ui.styled_pair("Nothing to convert", first, "")
            for line in rest:
                ui.styled("   " + line, "yellow")
            if not agent_offer_reason(args.no_chat, detect_model_backend()):
                ui.styled("Would you like to spawn the data-check agent? "
                          "If not, we go on to doc-check.", "dim")
        elif stata_exe is None and to_convert:
            # Asked nothing: the step cannot run, so there is no decision
            # to spend. The remedy is the answer, not the question. A
            # Nesstar-only plan does NOT land here: Python converts those
            # and needs no Stata.
            print(f"   conversion skipped: {no_stata}")
            if nesstar_count:
                print(f"   the {nesstar_count} Nesstar container(s) wait "
                      "with them; one run converts both.")
            board_row("skip", "conversion", no_stata.splitlines()[0])
        else:
            what = []
            if to_convert:
                what.append(f"Stata at {stata_exe} writes the {to_convert} "
                            "file(s) marked for conversion above.")
            if nesstar_count:
                what.append(f"Python (nesstar-converter) writes the datasets "
                            f"inside {nesstar_count} Nesstar container(s); "
                            "Stata cannot open those.")
            approved = ask_to(
                "convert these",
                what + ["Nothing existing is overwritten. data-check runs "
                        "again afterwards and judges every new file."],
                "convert into Data/Stata")
            if not approved:
                data_consent("convert into Data/Stata", False)
                print("   conversion skipped: not confirmed. Nothing was written.")
                board_row("skip", "conversion", "not confirmed")
            else:
                # The converter reads STATA_EXE from the environment; a
                # value that lives only in the settings file must reach
                # the subprocess too.
                if stata_exe:
                    os.environ.setdefault("STATA_EXE", str(stata_exe))
                convert_started = time.time()
                code = run_step(
                    "conversion",
                    [str(converter), str(survey),
                     "--metadata-dir", str(metadata_dir)])
                convert_elapsed = _LAST_ELAPSED
                # Re-check immediately, on success and on failure alike.
                # On success, data-check comparing the new .dta against
                # its source is what proves the conversion is CORRECT.
                # On failure, the run can still have written .dta files
                # (each Nesstar container converts on its own), and the
                # consent box promised that data-check judges every new
                # file.
                recheck_started = time.time()
                recheck_code = run_step(
                    "data-check (verifying the conversion)",
                    [str(CODES / "datacheck" / "data_check.py"),
                     str(survey), "--metadata-dir", str(metadata_dir)],
                )
                record_data_check(recheck_code, _LAST_ELAPSED,
                                  recheck_started)
                if code != 0:
                    # The failure line must name the converter that failed,
                    # read from a summary this run wrote. A stale summary
                    # would describe an earlier run, so only a file newer
                    # than this step's start is read.
                    prep_path = metadata_dir / "stata_input_preparation.json"
                    fresh = (prep_path.exists() and
                             prep_path.stat().st_mtime >= convert_started - 2)
                    board_row("FAIL", "conversion",
                              conversion_failure_finding(
                                  code,
                                  load_json(prep_path) if fresh else None),
                              convert_elapsed)
                else:
                    mark, finding = conversion_row(recheck_code,
                                                   accepted["report"])
                    board_row(mark, "conversion", finding, convert_elapsed)

    ran_docs = False
    docs_started = 0.0
    needs_person: list[list[str]] = []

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
            docreview_dir / "review_table.csv", newest,
            waived=active_waiver_names(metadata_dir, doc_dir))
        filed = filed_count(newest)
        if filed:
            finding += f"; {filed} filed"
        if code == 1:
            mark, finding = "FAIL", finding + "; a file failed to move"
        board_replace(mark, "doc-review", finding, _LAST_ELAPSED)

    def build_chat_command(with_docs: bool = True) -> list[str]:
        """The agent's command line, scoped to what it may look at.

        The data agent is given the metadata folder only. Handing it the
        document folder before doc-review has run would point it at
        reports that do not exist yet.
        """
        command = [sys.executable, str(HERE / "readiness_chat.py"),
                   "--data", str(metadata_dir), "--survey", str(survey),
                   "--provider", "company",
                   # This chat belongs to the readiness stage: the
                   # merge-investigation verbs answer with a pointer to
                   # harmonization-prep instead of starting prep's work.
                   "--stage", "readiness"]
        # The final chat also gets the doc folders when an earlier live
        # run wrote the doc reports and live_config.yaml. The readiness
        # rule then may ask for run_doc_check, and the chat can run it.
        if with_docs and doc_dir is not None and (
                ran_docs or (docreview_dir / "live_config.yaml").is_file()):
            command += ["--docs", str(docreview_dir),
                        "--doc-dir", str(doc_dir)]
        return command

    def offer_data_agent() -> None:
        """Offer the data agent when the datasets are settled.

        Beside the work, which is the same rule every other question in
        this run follows: it opens BEFORE doc-review spends anything, so
        a person can look at the data without buying document
        classification first. When the agent changed something, data-check
        runs again here and the doc check runs again before the closing,
        so what it settles counts on the board the prep gate reads. With
        no change, nothing runs again.

        The document agent is not offered here any more. doc-review asks
        its own agent question in-flow, inside run_full, right where the
        proposed actions are approved one by one.
        """
        reason = agent_offer_reason(args.no_chat, detect_model_backend())
        if reason == "--no-chat was given":
            # Turned off for the whole run, so it does not announce itself.
            return
        ui.step("data agent")
        if reason:
            # Asked nothing: it could not run on a yes, or has nothing to
            # read. The remedy is in the run header, said once for the run.
            print(f"   not offered: {reason}.")
            return
        # HOW TO LEAVE IT is the line that earns its place here. A person
        # who does not know that opens the agent, finishes, and then sits
        # in a prompt wondering whether closing the window loses the run.
        lines = [
            "OPEN the harmonization readiness agent over the data check.",
            "",
            "  It answers questions about it: which datasets",
            "  disagree, why one could not be read, and what the",
            "  conversion did.",
            "",
            "  It sends report text to the World Bank gateway, and the tools",
            "  it picks send what they read. describe_dataset and",
            "  value_shapes send no data value. preview_rows,",
            "  tabulate_column, analyze_gld_classification, profile_dataset",
            "  and compare_datasets send data values.",
            "  read_document and search_document send the rows of a .csv,",
            "  .tsv or .txt dataset. read_document also sends the rows of an",
            "  .asc dataset. inspect_file sends the first bytes of a text",
            "  file or a document outside a Data folder.",
            "",
            "  It can act on what it finds: waive a finding, rename a file,",
            "  move one. Every change prints first and waits for a typed yes",
            "  of its own, and each one is written to the run log.",
            "  Nothing is deleted.",
            "",
            "Type exit in the agent when you are done. When the agent "
            "changed something, the run checks the data and the "
            "documents again. Then it goes on to doc-review.",
            "",
            "This step is BILLABLE.",
        ]
        if not ask_to("open the agent", lines, "open the data check agent"):
            data_consent("open the data check agent", False)
            print("   not opened.")
            return
        data_consent("open the data check agent", True)
        print()
        marks = fresh_checks.log_marks(metadata_dir)
        subprocess.run(build_chat_command(with_docs=False))
        # The owner, 2026-10-02: a change made with the agent re-runs the
        # checks, so the recorded runs are up to date. data-check is free
        # and local, so it runs here. The doc check runs before the
        # closing: doc-review below reads the documents again when it
        # runs, and otherwise the closing runs the doc check from the
        # answer cache. With no change, nothing runs again.
        changes = fresh_checks.changes_since(metadata_dir, marks)
        if not changes:
            ui.styled("   The agent changed nothing, so no check runs "
                      "again.", "dim")
            return
        ui.styled("   " + fresh_checks.changes_line(changes)
                  + " data-check and the doc check run again.", "dim")
        stale["doc"] = True
        started = time.time()
        record_data_check(
            run_step("data-check (after the agent)",
                     [str(CODES / "datacheck" / "data_check.py"), str(survey),
                      "--metadata-dir", str(metadata_dir)]),
            _LAST_ELAPSED, started)

    # A record that an agent change made stale. "doc" is True when the
    # data agent changed something and the doc check has not read the
    # survey since.
    stale = {"doc": False}
    offer_data_agent()

    # -- who the model steps would touch, settled once ---------------------
    # The document step below and the label proposals at the end both need
    # these, and neither may ask anything before they are known.
    doc_dir = find_doc_dir(survey)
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
        # The decline is a decision a person made, and only the run log
        # can hold it. The conversion decline and the agent decline land
        # there the same way. A yes needs no entry here: an approved
        # doc-review writes its own records into the doc log.
        data_consent("billable model calls: doc-review", False)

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
        # json.dumps, not bare f-string quoting: a JSON string is a valid
        # YAML double-quoted scalar WITH the backslashes escaped. A raw
        # Windows path inside YAML double quotes is an escape-sequence error
        # on exactly the platform the bank gateway runs on.
        # The answer cache is keyed by file hash plus model plus prompt, so a
        # document that has not changed is never paid for twice. Without a
        # path here the cache is off, and every run of the one command re-pays
        # for the whole folder.
        # The gateway is the only backend this step can reach here:
        # model_steps_plan skipped it when there was none.
        # CHANGED (2026-10-27, check audit): the lines are built by
        # fresh_checks.live_config_text, which the doc check rerun also uses
        # when no live doc-review run wrote the file. The text is the same.
        live_config.write_text(fresh_checks.live_config_text(docreview_dir))
        # run_full, not the read path: it prints the doc-check screen,
        # offers the doc-check agent, and asks one typed yes per proposed
        # action before anything moves. The question above bought the
        # model calls; it did not buy permission to move a file, and the
        # two consents stay separate. A run with no keyboard declines
        # every action and files nothing.
        # --metadata-dir routes doc_log.jsonl and the waivers into the
        # metadata folder, beside data_log.jsonl. The harmonization-prep
        # gate reads both logs from there; without this flag the doc log
        # landed in docreview/ and the gate read doc-review as never run.
        doc_cmd = doc_review_command(doc_dir, docreview_dir, metadata_dir,
                                     live_config)
        docs_started = time.time()
        marks = fresh_checks.log_marks(metadata_dir)
        record_doc_review(run_step("doc-review", doc_cmd))
        if ran_docs:
            # doc-review read the whole Doc folder after the data agent.
            stale["doc"] = False
        # The doc-check agent runs inside doc-review. doc-review reads the
        # survey again after the agent and records that state, so the doc
        # record is fresh. The agent can also move a data file, so
        # data-check runs again when the agent changed something.
        changes = fresh_checks.changes_since(metadata_dir, marks)
        if changes:
            ui.styled("   " + fresh_checks.changes_line(
                changes, "The doc-check agent") + " doc-review read the "
                "documents again after the agent, and data-check runs "
                "again.", "dim")
            started = time.time()
            record_data_check(
                run_step("data-check (after the doc-check agent)",
                         [str(CODES / "datacheck" / "data_check.py"),
                          str(survey), "--metadata-dir", str(metadata_dir)]),
                _LAST_ELAPSED, started)

    # The document agent question moved INTO doc-review: run_full asks
    # "Spawn the doc-check agent?" before the per-action approvals, and
    # again when an action fails. Offering it a second time here would
    # ask about the same screen twice in a row.

    # -- the doc check again, after a data agent change --------------------
    # The data agent changed something and doc-review did not read the
    # documents after it. The doc check runs free from the answer cache.
    # A paid run asks first, unless the person said no to doc-review this
    # run or gave --no-docs.
    if stale["doc"]:
        ui.step("doc check (after the agent)")
        started = time.time()
        rerun = rerun_the_doc_check(args, docs_action, docs_approved,
                                    doc_dir, docreview_dir, metadata_dir,
                                    survey)
        print("   " + rerun.said)
        if rerun.ran:
            ran_docs, docs_started = True, started
            board_row("ok" if rerun.state == "PROCEED" else "review",
                      "doc check again", f"after the agent: {rerun.state}")
        else:
            board_row("skip", "doc check again", "the old record stands")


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

    # -- the honest closing ------------------------------------------------
    # The next-step line is a claim that harmonization-prep will start, so
    # it prints only when the readiness rule says ready. The rule reads the
    # last recorded run of each check, and this run's own open items print
    # under it. A run that did not classify the documents can therefore
    # point at prep when the last recorded doc check is clean; the yellow
    # line then says where the verdict comes from. This block is display
    # only: no recorded state word changes here. The doc files are read
    # only when this run wrote them, which fresh_json enforces.
    screen = fresh_json(docreview_dir / "doc_check_screen.json",
                        docs_started) if ran_docs else None
    proposed = fresh_json(docreview_dir / "proposed_actions.json",
                          docs_started) if ran_docs else None
    voided = (voided_waiver_names(metadata_dir, doc_dir)
              if ran_docs and doc_dir is not None else {})
    # The one readiness rule decides whether prep can start, so the
    # closing and the prep gate cannot disagree. The closing writes the
    # readiness record with its flags (added 2026-10-27, check audit).
    readiness = decide_readiness(metadata_dir, survey, doc_dir=doc_dir,
                                 record=True)
    for text, style in closing_lines(
            doc_pending_items(ran_docs, _BOARD, screen, proposed, voided),
            data_pending_items(report, _BOARD), survey, readiness):
        ui.styled(text, style)

    # -- the chat -----------------------------------------------------------
    if args.no_chat:
        ui.styled(f"\nDone. Reports are under {out_root}", wrap=False)
        return
    if detect_model_backend() is None:
        # The chat would stop on its own without the team name. It is not
        # opened, so the run ends on the one sentence the header gave.
        ui.styled(f"\nThe chat was not opened. {NO_TEAM_SENTENCE}", "yellow")
        ui.styled(f"Done. Reports are under {out_root}", wrap=False)
        return
    print("\n=== readiness chat ===")
    # No argument: the final chat is over everything the run wrote, and
    # the default (with_docs=True) says exactly that. build_chat_command
    # still withholds --docs on its own when doc-review did not run.
    marks = fresh_checks.log_marks(metadata_dir)
    returncode = subprocess.run(build_chat_command()).returncode
    # A change in the chat makes the recorded runs stale. Both checks run
    # again, and the closing prints the verdict of the one readiness rule
    # on the fresh records. With no change, nothing runs again.
    changes = fresh_checks.changes_since(metadata_dir, marks)
    if not changes:
        ui.styled("The chat changed nothing, so no check runs again.", "dim")
        raise SystemExit(returncode)
    ui.step("the checks again, after the chat")
    ui.styled(fresh_checks.changes_line(changes, "The chat")
              + " data-check and the doc check run again.", "dim")
    run_step("data-check (after the chat)",
             [str(CODES / "datacheck" / "data_check.py"), str(survey),
              "--metadata-dir", str(metadata_dir)])
    rerun = rerun_the_doc_check(args, docs_action, docs_approved, doc_dir,
                                docreview_dir, metadata_dir, survey)
    print("   " + rerun.said)
    readiness = decide_readiness(metadata_dir, survey, doc_dir=doc_dir,
                                 record=True)
    for text, style in closing_lines([], [], survey, readiness):
        ui.styled(text, style)
    raise SystemExit(returncode)


if __name__ == "__main__":
    main()
