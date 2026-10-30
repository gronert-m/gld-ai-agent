"""Step 2.10 - The doc-check screen.

One screen that says whether a survey's Doc folder is ready, in this order:

  1. The state: PROCEED, REVIEW, BLOCKED or NOT RUN.
  2. Four answers a reader wants before anything else: is there a
     questionnaire, is the ReadMe where it belongs, do the folders follow the
     GLD structure, and which classifier answered.
  3. A tally, then one row per file that is NOT already filed correctly, in
     letter codes: type, destination, readability, action.
  4. Numbered notes, one per thing that needs saying.
  5. The renames that would be made, and the path of the written report.

Three rules govern the state, and they are not the same rule:

  * BLOCKED means a blocking condition with the contract action
    ``block_batch`` fired. Nothing is filed. This is the contract's own
    definition, taken from blocking_conditions.yaml, and this module never
    invents a reason to block.
  * REVIEW means the run has something a person must look at, but filing the
    auto-file rows is still allowed.
  * PROCEED means every file is filed correctly and nothing is outstanding.

A missing questionnaire is a FLAG, never a block. No contract names the
questionnaire as mandatory; the ReadMe is the only mandatory file. Blocking a
survey because a questionnaire is absent would refuse to file a perfectly good
report and leave no code in the audit trail to explain why.

The screen never claims what the run did not measure. Readability is rated for
the files intake actually opened, which are the files at the top of Doc. A file
already filed in a Doc subfolder shows no readability, because none was taken.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import filing as filing_mod
from intake import FOLDER_RE, QUESTIONNAIRES, TECHNICAL, IntakeManifest, \
    parse_folder_name
from intake import scan as intake_scan
# intake puts Codes/readiness on the path for the guard of the household list.
import household_guard  # noqa: E402
# The one rule for a name clash in an archive, shared with the chat and the
# archive question of harmonization-readiness.
from survey_paths import free_archive_name  # noqa: E402

# The readiness ui layer, reached by path because docreview runs both as its
# own script and under run_readiness.py. Without it the same words print
# through plain fallbacks; see _ui.
READINESS_DIR = Path(__file__).resolve().parents[1] / "readiness"

# --- the code books -------------------------------------------------------
# Readability, from readability_statuses.yaml. Two letters each, because the
# column holds one file's answer and the legend under the table spells out
# every code that appeared.
READ_CODES = {
    "machine_readable": "MR",
    "image_scan": "IS",
    "partial": "PA",
    "encrypted": "EN",
    "corrupted": "CO",
    "unsupported": "UN",
    "empty": "EM",
}
# Short words, because the legend has to fit the screen. The report spells
# each status out in full.
READ_WORDS = {
    "MR": "machine readable", "IS": "scan", "PA": "partial",
    "EN": "encrypted", "CO": "corrupt", "UN": "unsupported", "EM": "empty",
}
READ_STYLES = {
    "MR": "green", "IS": "yellow", "PA": "yellow",
    "EN": "bold red", "CO": "bold red", "UN": "bold red", "EM": "bold red",
}

# What the run decided to do with a file. AF and HR are decide.py's two
# answers; BL is added here for a file that fired a block_batch code, because
# the reader needs to see which file stopped the batch.
ACTION_WORDS = {"AF": "file it", "HR": "person decides",
                "BL": "blocks the batch", "WA": "waived by a person"}

# The legend has to fit the screen, so a few type names are shortened here.
# Anything not listed falls back to the taxonomy's own type_code with its
# underscores opened out.
TYPE_WORDS = {
    "industry_classification_isic": "ISIC industry",
    "industry_classification_other": "other industry",
    "occupation_classification_isco": "ISCO occupation",
    "occupation_classification_other": "other occupation",
    "subnational_classification": "subnational",
    "questionnaire_support": "questionnaire support",
    "data_layout": "data layout",
}
ACTION_STYLES = {"AF": "green", "HR": "yellow", "BL": "bold red",
                 "WA": "cyan"}

# The destination, one letter. Taken from the row's own resolved destination,
# never from the type: the taxonomy sets a default per type and the run may
# resolve a different one, and the file goes where the row says.
DEST_CODES = {"Questionnaires": "Q", "Technical": "T"}

STATE_STYLES = {
    "PROCEED": "green", "REVIEW": "yellow", "BLOCKED": "bold red", "NOT RUN": "bold red",
}

# A screen code may repeat across columns. MR is a monthly report under `type`
# and machine readable under `read`; Q is a questionnaire under `type` and
# Doc/Questionnaires under `dest`. The columns are different fields, the
# legend names every code that appeared, and shortening one of them would make
# it stop matching the filename prefix it comes from.


def _ui():
    """The readiness ui module, or None when it cannot be imported."""
    try:
        if str(READINESS_DIR) not in sys.path:
            sys.path.insert(0, str(READINESS_DIR))
        import ui  # noqa: PLC0415

        return ui
    except Exception:
        return None


def _yes(answer: Any) -> bool:
    """Whether a typed answer is a yes, by the pipeline's one rule.

    Delegates to ui.YES_WORDS so this screen and every readiness gate
    accept exactly the same words. A person who learns "y" works at one
    prompt will type it at the next, and a gate that reads that as no is
    a trap.
    """
    ui = _ui()
    if ui is not None:
        return ui.is_yes(answer)
    # The ui layer is optional everywhere else in this file, so it has to
    # be optional here too. Same rule, spelled out, and a test compares
    # the two so they cannot drift.
    # CHANGED (2026-10-15, reply style): the copy of ui.YES_WORDS and
    # of ui.yes_text.
    text = " ".join(str(answer or "").lower().replace(",", " ")
                    .split()).rstrip(".!, ")
    return text in {
        "y", "ye", "yes", "yeas", "yess", "yesss", "ys", "yse", "yes'",
        "yea", "yeah", "yeh", "yep", "yup", "yah", "yuh",
        "sure", "ok", "okay", "yes please"}


# --- the vertical screen of harmonization-readiness ------------------------
# CHANGED (2026-10-02, screens build): harmonization-readiness runs
# doc-review with GLD_SCREEN=blocks. The doc check then prints inside the
# DOCUMENTS block of the vertical screen (Codes/readiness/blocks.py): the
# state, one fact a line, the numbered actions, the files for a person,
# then the questions. The long screen, the table, the notes and the legend
# stay in doc_check_screen.json, review_table.md and the logs. Owner,
# 2026-10-02: "can we make this less horizontal, more veritcal.?".

ENV_SCREEN = "GLD_SCREEN"
# The exit code of run_full when the person typed back at its first
# question. harmonization-readiness then asks its question before again.
BACK_EXIT = 75
_BLOCKS: dict[str, Any] = {}
# The questions the block screen asked in this process, and the sentences
# of the numbered actions it printed, so a question names the number the
# person saw. CHANGED (2026-10-29, next steps): the long screen fills
# _SHOWN_PLAN too, and an action that comes after the screen gets the next
# number (action_number). The screen, the questions, proposed_actions.json
# and the next steps of the doc agent then give one action one number. A
# next step for a finding takes its number from this list too
# (finding_number), so a later action never gets the number of a finding.
# The entry of a finding is a tuple, so it never equals a sentence.
_ASKED = [0]
_SHOWN_PLAN: list[Any] = []
_LAST_SCREEN: dict[str, Any] = {}


def blocks_mode() -> bool:
    """True when harmonization-readiness asked for the vertical screen."""
    return os.environ.get(ENV_SCREEN, "").strip().casefold() == "blocks"


def block_view() -> Any:
    """The blocks.Blocks of this process, on the standard output."""
    if "view" not in _BLOCKS:
        if str(READINESS_DIR) not in sys.path:
            sys.path.insert(0, str(READINESS_DIR))
        import blocks  # noqa: PLC0415
        import child_screen  # noqa: PLC0415

        def counted(shown: str) -> str:
            _ASKED[0] += 1
            ui = _ui()
            if ui is not None:
                ui._drop_pending_input()
            return input(shown)

        view = blocks.Blocks(child_screen.Screen(sys.stdout), ask=counted)
        # The parent printed the label of the DOCUMENTS block.
        view.opened = True
        _BLOCKS["view"] = view
        _BLOCKS["module"] = blocks
    return _BLOCKS["view"]


def block_module() -> Any:
    block_view()
    return _BLOCKS["module"]


_KIND_VERBS = {"rename": "File", "archive_duplicate": "Archive",
               "archive_file": "Archive", "convert": "Convert",
               "move_readme": "Move"}


def _action_lines(step: dict[str, Any]) -> list[str]:
    """One numbered action in two lines: the file, then where it goes."""
    kind = step.get("kind")
    name = str(step.get("file") or "")
    location = str(step.get("location") or "")
    here = (f"Doc/{Path(location).name}/{name}" if location
            else f"Doc/{name}")
    if kind == "rename":
        target = str(step.get("target") or "")
        dest = Path(str(step.get("destination") or "")).name
        return [f"{here}", f"   → {dest + '/' if dest else ''}{target}"]
    if kind in ("archive_duplicate", "archive_file"):
        keep = str(step.get("duplicate_of") or "")
        home = step_archive_home(step)[0] or DEFAULT_ARCHIVE_HOME
        return [f"{here}", f"   → {archive_shown(home)}/"
                + (f", a copy of Doc/{keep}" if keep else "")]
    if kind == "convert":
        home = step_archive_home(step)[0] or DEFAULT_ARCHIVE_HOME
        return [f"{here}", f"   → Doc/{step.get('target') or ''}, and the "
                           f"original moves to {archive_shown(home)}"]
    if kind == "move_readme":
        return [f"{here}", f"   → Doc/{Path(TECHNICAL).name}/{name}"]
    return [str(step.get("sentence") or here)]


def _first_sentence(text: str) -> str:
    said = " ".join(str(text or "").split())
    end = said.find(". ")
    return said if end < 0 else said[:end + 1]


def review_items(screen: dict[str, Any], flags: bool = True) -> list[str]:
    """One sentence, with what to do, for each reason of a REVIEW or NOT
    RUN doc check that no row of the screen covers. The rows of the files
    for a person have their own lines, so "N file(s) need a person" adds
    no sentence.

    CHANGED (2026-10-03, screens build, verifier round 1): the block screen
    showed REVIEW with no reason for an unread Doc subfolder, folders
    outside the GLD structure and a subfolder name clash, and the closing
    of harmonization-readiness dropped them. BRAINSTORM section 7: "A test
    checks that each REVIEW, BLOCKED and NOT RUN finding shows in the
    closing." harmonization-readiness uses the same sentences.

    CHANGED (2026-10-27, check audit): the folder findings are flags now,
    with their own sentences in screen["flags"]. With ``flags`` True, the
    items end with those flags, so the closing of harmonization-readiness
    names them for any state."""
    found = [str(flag) for flag in screen.get("flags") or [] if flag] \
        if flags else []
    if str(screen.get("state") or "") not in ("REVIEW", "NOT RUN"):
        return found
    rows = [row for row in screen.get("rows") or [] if isinstance(row, dict)]
    people = any(row.get("action") == "HR" for row in rows)
    notes = screen.get("notes") or {}
    folders = next((item for item in screen.get("answers") or []
                    if isinstance(item, dict)
                    and item.get("label") == "folders"), {})
    items: list[str] = []
    for reason in screen.get("reasons") or []:
        said = " ".join(str(reason).split()).rstrip(".")
        if not said or (people and said.endswith("need a person")):
            continue
        said = said[0].upper() + said[1:]
        if "subfolder(s) were not read" in said:
            names = [str(name) for name in screen.get("not_looked_in") or []]
            said += ((": " + ", ".join(names)) if names else "") + (
                ". Move their files to the top of Doc, so that doc-review "
                "reads them")
        elif "share a name with a top-of-Doc file" in said:
            said += ". Settle the top-of-Doc file first"
        elif said.startswith("The folders do not follow the GLD structure"):
            note = str(notes.get(str(folders.get("note"))) or "")
            first = " ".join(note.split()).split(". ")[0].rstrip(".")
            said += f": {first}" if first else ""
        items.append(said + ".")
    return items + [flag for flag in found if flag not in items]


def _print_block_report(screen: dict[str, Any],
                        plan: list[dict[str, Any]] | None) -> None:
    """The DOCUMENTS block of the vertical screen, from the saved screen."""
    view = block_view()
    blocks = block_module()
    state = str(screen.get("state") or "")
    word = blocks.state_word(state)
    rows = [row for row in screen.get("rows") or [] if isinstance(row, dict)]
    actions = [str(row.get("action") or "") for row in rows]
    notes = screen.get("notes") or {}
    answers = {str(item.get("label")): item
               for item in screen.get("answers") or [] if isinstance(item, dict)}
    tally = str(screen.get("tally") or "")
    filed = 0
    try:
        filed = int(tally.split(" filed")[0].split(": ")[-1])
    except (ValueError, IndexError):
        filed = 0
    view.blank()
    view.state(word)
    view.fact("documents", f"{filed + len(rows):,}")
    if filed:
        view.fact("filed", f"{filed:,}")
    for code, name in (("AF", "to file"), ("HR", "to decide"),
                       ("BL", "blocked"), ("WA", "waived")):
        count = actions.count(code)
        if count:
            view.fact(name, f"{count:,}")
    classifier = str((answers.get("classifier") or {}).get("text") or "")
    if classifier and not classifier.startswith("live"):
        view.fact("classifier", classifier.replace(
            "fixture: canned answers, no model was called",
            "fixture answers, no model was called"))
    questionnaire = answers.get("questionnaire") or {}
    text = str(questionnaire.get("text") or "")
    if text and not text.startswith("yes"):
        view.fact("questionnaire", text.lower())
    readme = answers.get("ReadMe") or {}
    readme_text = str(readme.get("text") or "")
    readme_note = str(notes.get(str(readme.get("note"))) or "") \
        if readme.get("note") is not None else ""
    if readme and readme_text == "MISSING":
        # CHANGED (2026-10-27, check audit): the missing ReadMe stopped the
        # filing, and the line was red. It is a flag now, and the flag
        # lines below name it.
        view.fact("ReadMe", "missing", "y")
    elif readme and readme_text != "in Doc/Technical":
        view.fact("ReadMe", readme_text, "r")
        if readme_note:
            view.dim(_first_sentence(readme_note))
    if word == blocks.BLOCKED:
        for reason in screen.get("reasons") or []:
            if "readme" in str(reason).casefold() and readme_text == "MISSING":
                continue
            view.line(str(reason)[0].upper() + str(reason)[1:]
                      + ("" if str(reason).endswith(".") else "."), "r")
    review = review_items(screen, flags=False)
    if review:
        view.blank()
    for said in review:
        view.line(said, "y")
    # Added 2026-10-27 (check audit): the flags of the doc check, one flag
    # line each. They do not change the state.
    flags = [str(flag) for flag in screen.get("flags") or [] if flag]
    if flags:
        view.blank()
    for flag in flags:
        view.flag(flag)
    _SHOWN_PLAN.clear()
    if plan:
        view.blank()
        for number, step in enumerate(plan, 1):
            _SHOWN_PLAN.append(str(step.get("sentence") or ""))
            first, *rest = _action_lines(step)
            view.line(f"{number}  {first}")
            for line in rest:
                view.line(line)
    held = [row for row in rows if row.get("action") in ("HR", "BL")]
    if held:
        view.blank()
        width = max(len(str(row.get("file") or "")) for row in held) + 2
        for row in held:
            note = notes.get(str(row.get("note"))) if row.get("note") else ""
            reason = _first_sentence(str(note or "").split(": ", 1)[-1])
            reason = reason.rstrip(".")
            tail = ("you decide" if row.get("action") == "HR"
                    else "it stops the filing")
            view.line(f"{str(row.get('file')).ljust(width)}"
                      f"{reason + ', ' if reason else ''}{tail}")
    for row in rows:
        if row.get("action") == "WA" and row.get("note"):
            note = str(notes.get(str(row.get("note"))) or "")
            view.line(f"{row.get('file')}  {note.split(': ', 1)[-1]}")


# --- the four answers -----------------------------------------------------


@dataclass
class Answer:
    """One line of the answers block: a label, a short answer, and a note."""

    label: str
    text: str
    style: str = ""
    note: str = ""


@dataclass
class FolderReport:
    ok: bool
    survey_id: str | None
    context: str | None          # "master" | "harmonized" | None
    notes: list[str] = field(default_factory=list)
    unread_subfolders: list[tuple[str, int]] = field(default_factory=list)
    # The files of every document archive together.
    archived_files: int = 0
    # (the archive as a person reads it, its file count), one for each
    # document archive that exists: an old Doc/Archive first, then
    # Doc/Questionnaires/Archive and Doc/Technical/Archive.
    archives: list[tuple[str, int]] = field(default_factory=list)


def folder_report(doc_dir: Path, contracts: Any) -> FolderReport:
    """Judge the folder names against the GFFS contract.

    Three things are checked, and each one is reported by name rather than as
    a bare no: the folder that holds Doc must match the master or harmonized
    pattern, both Doc subfolders must exist, and any other subfolder of Doc is
    named as a place this run did not look.

    A folder name that does not parse is not a hard stop. The contract gives
    ``survey_identifier_unparseable`` the action ``route_to_human_review``, so
    the files land on a person instead of halting the batch.
    """
    doc_dir = Path(doc_dir)
    holder = doc_dir.parent
    survey_id, context = parse_folder_name(holder.name)
    notes: list[str] = []
    ok = survey_id is not None
    if not ok:
        notes.append(
            f"{holder.name} does not match the GLD pattern "
            f"CCC_YYYY_SurveyName_V##_M, so no file name can be built from it. "
            "Rename the folder, then run again."
        )

    for rel in (QUESTIONNAIRES, TECHNICAL):
        if not (doc_dir / Path(rel).name).is_dir():
            ok = False
            notes.append(f"{rel} does not exist. The two Doc subfolders are the only "
                         "places a document may be filed, so this one has to be created.")

    # Every subfolder of Doc that is neither Questionnaires nor Technical. The
    # run does not read them, and a reader who is not told will assume it did.
    # An old Doc/Archive is different: this pipeline put byte-identical
    # copies there before 2026-10-06, and the log records each one. Counting
    # it as unread would hold a survey in REVIEW for the check's own action,
    # so it is reported on its own line instead. A survey archived before
    # the name took its capital A holds a lowercase folder. That folder is
    # the archive too, and it gets a note, never a REVIEW reason.
    # CHANGED (2026-10-06, archive rule): the archives inside
    # Doc/Questionnaires and Doc/Technical are counted the same way. The
    # owner, 2026-10-04: "It should be permitted to do that for
    # Doc/Technical, Doc/Questionnaire, Data/Original, Data/Stata".
    expected = {Path(QUESTIONNAIRES).name, Path(TECHNICAL).name}
    unread: list[tuple[str, int]] = []
    archives: list[tuple[str, int]] = []
    if doc_dir.is_dir():
        archive_name = archive_dir(doc_dir).name
        for child in sorted(doc_dir.iterdir()):
            if not child.is_dir() or child.name in expected:
                continue
            count = sum(1 for p in child.iterdir() if p.is_file())
            if child.name == archive_name:
                archives.append((f"Doc/{ARCHIVE_DIRNAME}", count))
                if child.name != ARCHIVE_DIRNAME:
                    notes.append(archive_case_note(child.name))
            else:
                unread.append((child.name, count))
        for home in ARCHIVE_HOMES:
            archive = archive_dir(doc_dir / home)
            if not archive.is_dir():
                continue
            count = sum(1 for p in archive.iterdir() if p.is_file())
            archives.append((archive_shown(home), count))
            if archive.name != ARCHIVE_DIRNAME:
                notes.append(archive_case_note(archive.name, f"Doc/{home}"))

    return FolderReport(ok=ok, survey_id=survey_id, context=context, notes=notes,
                        unread_subfolders=unread,
                        archived_files=sum(count for _, count in archives),
                        archives=archives)


def readme_answer(manifest: IntakeManifest, contracts: Any) -> Answer:
    """Where the provenance ReadMe is, or that it is missing.

    A ReadMe sitting at the top of Doc, or in Questionnaires, is a different
    problem from an absent one: the file exists and only has to move. Saying
    MISSING for it would send a person off to write a file they already have.
    """
    name = contracts.readme_filename()
    if manifest.readme_present:
        return Answer("ReadMe", "in Doc/Technical", "green")
    at_top = any(rec.name == name for rec in manifest.files)
    in_questionnaires = name in manifest.subfolder_files.get(QUESTIONNAIRES, [])
    if at_top or in_questionnaires:
        where = "the top of Doc" if at_top else QUESTIONNAIRES
        return Answer("ReadMe", "in the wrong folder", "bold red",
                      f"{name} is in {where}. It belongs in Doc/Technical, "
                      "and the action plan offers the move.")
    # CHANGED (2026-10-27, check audit): the note said that nothing is
    # filed until the ReadMe is in Doc/Technical. The other documents can
    # be filed now, and the missing ReadMe is a flag. The owner: "checks
    # flag, never block".
    return Answer("ReadMe", "MISSING", "yellow",
                  f"{name} does not exist. A person writes it in "
                  "Doc/Technical. The doc check can file the other "
                  "documents without it.")


# --- the ReadMe writer ------------------------------------------------------
# Added (2026-10-09, ReadMe writer). The owner, 2026-10-09: "when there is a
# missing Readme, can you allow an agent to write it? Like it iwll just ask
# me for the classification, data access and additioanl information". Code
# asks the questions and fills the repository template. No model is called.
# The classification code follows from the classification, the date is
# today, and the additional information is optional.

# (classification, its code), in the order of the question.
README_CLASSIFICATIONS = (("OFFICIAL_USE", "OUO"), ("CONFIDENTIAL", "CONF"))
README_ACCESS = ("datalibweb", "official website", "other")
README_QUESTION = "write the missing provenance ReadMe (three questions)"
README_WRITE_QUESTION = "write the provenance ReadMe as shown"
# The labels of the template, in the order of the file.
_README_LABELS = ("Classification", "Classification_code",
                  "Classification_last_updated", "Data access",
                  "Additional Information")


def _today() -> str:
    """Today as YYYY-MM-DD. The tests replace it with a fixed date."""
    import datetime  # noqa: PLC0415

    return datetime.date.today().isoformat()


def readme_template(name: str) -> str:
    """The text of the repository template of the ReadMe."""
    from contracts import DEFAULT_CONTRACTS_DIR  # noqa: PLC0415

    return (Path(DEFAULT_CONTRACTS_DIR) / name).read_text(encoding="utf-8")


def readme_text(classification: str, access: str, info: str, today: str,
                template: str) -> str:
    """The file text: the template, filled line by line.

    The layout and the blank lines of the template stay. The bracketed
    placeholder of the template is never written: the person's text takes
    its place, and with no text the file ends at the label. Raises
    ValueError when a value is not allowed or the template has no line for
    a field, so a file with a missing field is never written.
    """
    codes = dict(README_CLASSIFICATIONS)
    if classification not in codes or access not in README_ACCESS:
        raise ValueError("the classification or the data access is not "
                         "an allowed value")
    values = {"Classification": classification,
              "Classification_code": codes[classification],
              "Classification_last_updated": today,
              "Data access": access, "Additional Information": ""}
    info = " ".join(str(info or "").split())
    out: list[str] = []
    seen: set[str] = set()
    for raw in template.splitlines():
        line = raw.strip()
        if line.startswith("[") and line.endswith("]"):
            if info:
                out.append(info)
            continue
        label = line.split(":", 1)[0].strip() if ":" in line else ""
        if label in values:
            seen.add(label)
            out.append(f"{label}: {values[label]}".rstrip())
        else:
            out.append(raw.rstrip())
    missing = [label for label in _README_LABELS if label not in seen]
    if missing:
        raise ValueError("the template has no line for "
                         + ", ".join(missing))
    while out and not out[-1].strip():
        out.pop()
    return "\n".join(out) + "\n"


def write_readme_file(doc_dir: Path | str, name: str, text: str) -> str:
    """Write Doc/Technical/<name>. Returns "" or the reason it failed.

    The create is exclusive, so an existing file is never overwritten,
    even one that appeared after the questions. UTF-8, with the line ends
    of the template.
    """
    technical = Path(doc_dir) / Path(TECHNICAL).name
    target = technical / name
    if target.exists():
        return (f"Doc/{technical.name}/{name} already exists, and nothing "
                "is ever overwritten")
    try:
        technical.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as handle:
            handle.write(text.encode("utf-8"))
    except FileExistsError:
        return (f"Doc/{technical.name}/{name} already exists, and nothing "
                "is ever overwritten")
    except OSError as exc:
        return str(exc)
    return ""


class ReadmeIO:
    """The questions of the ReadMe writer on the doc check's own screen:
    the DOCUMENTS block of the vertical screen, or the long screen."""

    def __init__(self, confirm: Any = None) -> None:
        self.confirm = confirm or input

    def line(self, text: str) -> None:
        if blocks_mode():
            block_view().line(text)
        else:
            print(f"  {text}" if text else "")

    def ask(self, prompt: str) -> str | None:
        """The typed answer, or None when the keyboard is closed."""
        if blocks_mode():
            return block_view().prompt(
                prompt, back=False,
                why_not="the ReadMe questions do not go back")
        try:
            return str(self.confirm(f"  {prompt} "))
        except EOFError:
            return None

    def done(self, text: str) -> None:
        say_done(text)

    def flag(self, text: str) -> None:
        say_warn(text)

    def dim(self, text: str) -> None:
        say_skipped(text)


def _choose(io: Any, title: str, options: list[str]) -> int | None:
    """One numbered question. The index chosen, or None when the keyboard
    is closed. An answer that is not a number of the list asks again."""
    io.line("")
    io.line(title)
    for number, option in enumerate(options, 1):
        io.line(f"    [{number}] {option}")
    numbers = [str(n) for n in range(1, len(options) + 1)]
    words = ", ".join(numbers[:-1]) + f" or {numbers[-1]}"
    while True:
        answer = io.ask(f"  Choose {words}:")
        if answer is None:
            return None
        if answer.strip() in numbers:
            return int(answer.strip()) - 1


def offer_readme(doc_dir: Path | str, name: str, io: Any = None,
                 log: Any = None, today: str | None = None) -> bool:
    """Offer to write the missing provenance ReadMe. True when it wrote it.

    Asked only when a person is at the keyboard. Enter or any answer that
    is not a yes, at the first question or at "Write this file?", writes
    nothing. A closed keyboard writes nothing. The file shows in full
    before the last question, and an existing file is never overwritten.
    A decline is a consent entry in the log; a yes is a consent entry and
    the record of the file.
    """
    io = io or ReadmeIO()
    shown = f"Doc/{Path(TECHNICAL).name}/{name}"

    def declined(question: str) -> bool:
        if log is not None:
            log.record("consent", actor="person", outcome="declined",
                       answer="no", question=question)
        # CHANGED (2026-10-27, check audit): the line said that nothing is
        # filed until the ReadMe is there. A missing ReadMe is a flag now,
        # and the other documents are filed.
        io.dim("not written. The missing ReadMe stays a flag.")
        return False

    if (Path(doc_dir) / Path(TECHNICAL).name / name).exists():
        io.flag(f"{shown} already exists, and nothing is ever overwritten.")
        return False
    io.line("")
    answer = io.ask("Write the ReadMe now? I ask three short questions. "
                    "(y / Enter):")
    if answer is None or not _yes(answer):
        return declined(README_QUESTION)
    pick = _choose(io, "1. Classification",
                   [f"{word:<14} (code {code})"
                    for word, code in README_CLASSIFICATIONS])
    if pick is None:
        return declined(README_QUESTION)
    classification = README_CLASSIFICATIONS[pick][0]
    pick = _choose(io, "2. Data access", list(README_ACCESS))
    if pick is None:
        return declined(README_QUESTION)
    access = README_ACCESS[pick]
    io.line("")
    io.line("3. Additional information (optional; Enter skips):")
    info = io.ask("  ")
    if info is None:
        return declined(README_QUESTION)
    try:
        text = readme_text(classification, access, info,
                           today or _today(), readme_template(name))
    except (OSError, ValueError) as exc:
        io.flag(f"{shown} was not written: the template could not be "
                f"used ({exc}).")
        return False
    io.line("")
    io.line(f"{shown} will hold:")
    io.line("+" + "-" * 60)
    for part in text.splitlines():
        io.line(f"| {part}".rstrip())
    io.line("+" + "-" * 60)
    answer = io.ask("Write this file? (y / Enter):")
    if answer is None or not _yes(answer):
        return declined(README_WRITE_QUESTION)
    if log is not None:
        log.record("consent", actor="person", outcome="done", answer="yes",
                   question=README_WRITE_QUESTION)
    existed = (Path(doc_dir) / Path(TECHNICAL).name).is_dir()
    problem = write_readme_file(doc_dir, name, text)
    if not problem and not existed and log is not None:
        log.record("folder_created", path=TECHNICAL, actor="person")
    if problem:
        io.flag(f"{shown} was not written: {problem}.")
        if log is not None:
            log.record("provenance_readme_written", outcome="failed",
                       actor="person", path=shown, why=problem)
        return False
    if log is not None:
        log.record("provenance_readme_written", actor="person", path=shown,
                   classification=classification, data_access=access)
    io.done(f"Wrote {shown}")
    return True


def questionnaire_answer(rows: list[dict[str, Any]], manifest: IntakeManifest,
                         actions: dict[str, str]) -> Answer:
    """Is there a questionnaire, and can it be used?

    A questionnaire counts when it is already filed in Doc/Questionnaires
    under a Q- name, or when this run classified one and can file it. A file
    the run cannot file is named as pending rather than counted, because a
    reader who sees "yes" stops looking.

    When nothing counts, the answer says so and the note names whatever else
    on the row could carry the same information: a codebook, a data layout, a
    report that may hold the instrument as an annex. That is a suggestion for
    a person to check, never a claim that the document contains it.
    """
    # A subfolder file taken into intake is treated as unfiled until it is
    # settled, so it must not also count as filed here: its row below is
    # the one place it counts.
    located = {rec.name for rec in manifest.files
               if getattr(rec, "location", "Doc") == QUESTIONNAIRES}
    filed = [n for n in manifest.subfolder_files.get(QUESTIONNAIRES, [])
             if "_Q-" in n and n not in located]
    classified = [r for r in rows if r.get("type") == "questionnaire"]
    usable = [r for r in classified if actions.get(r["original_filename"]) == "AF"]
    pending = [r for r in classified if actions.get(r["original_filename"]) != "AF"]

    names = filed + [r["original_filename"] for r in usable]
    if names:
        tail = ""
        if pending:
            tail = (f" {len(pending)} more look like questionnaires and are not "
                    "settled: see the table.")
        scans = [r for r in usable
                 if r.get("readability_status") == "image_scan"]
        if scans:
            return Answer("questionnaire", f"yes, {len(names)}", "yellow",
                          f"{scans[0]['original_filename']} is an image scan. It can be "
                          "filed, and its questions cannot be pulled out as text without "
                          f"OCR.{tail}")
        return Answer("questionnaire", f"yes, {len(names)}: {', '.join(names)}", "green",
                      tail.strip())
    if pending:
        return Answer("questionnaire", "none settled", "yellow",
                      f"{', '.join(r['original_filename'] for r in pending)} look like "
                      "questionnaires and cannot be filed yet. See the table.")

    stand_ins = _stand_ins(rows, manifest)
    if stand_ins:
        return Answer("questionnaire", "NONE", "yellow",
                      "No questionnaire was found. These may carry the same information, "
                      f"and a person has to open them to know: {', '.join(stand_ins)}.")
    return Answer("questionnaire", "NONE", "bold red",
                  "No questionnaire was found, and nothing on the row looks like it "
                  "could stand in for one. Ask the NSO for the instrument.")


# Types whose content often carries the questionnaire, or enough of it to
# harmonize from. This is a list of places to LOOK, decided by type alone. No
# contract says a codebook contains a questionnaire, and this module does not
# claim it does.
_STAND_IN_TYPES = ("codebook", "data_layout", "questionnaire_support",
                   "annual_report", "quarterly_report", "monthly_report", "manual")


def _stand_ins(rows: list[dict[str, Any]], manifest: IntakeManifest) -> list[str]:
    found = [r["original_filename"] for r in rows if r.get("type") in _STAND_IN_TYPES]
    for name in manifest.subfolder_files.get(TECHNICAL, []):
        if any(tok in name for tok in ("_Codebook-", "_DataLayout-", "_AR-", "_QR-", "_MR-",
                                       "_Manual-", "_QSup-")):
            found.append(name)
    return sorted(dict.fromkeys(found))


def classifier_answer(summary: dict[str, Any]) -> Answer:
    """Which classifier produced the types, so a fixture run is never read as
    a real one."""
    mode = summary.get("classifier_mode")
    attribution = summary.get("attribution") or {}
    if mode == "live":
        model = attribution.get("model") or "unknown model"
        version = attribution.get("prompt_version") or "unknown prompt"
        return Answer("classifier", f"live: {model}, prompt {version}", "")
    if mode is None:
        reason = summary.get("not_run_reason")
        text = f"did not run: {reason}" if reason else "did not run"
        return Answer("classifier", text, "bold red")
    return Answer("classifier", "fixture: canned answers, no model was called", "yellow")


AGENT_QUESTION = "spawn the doc-check agent"

# The typed-yes question for the in-session classify gate. run_full asks
# it after a conversion, when unclassified files need billable model
# calls. doc_check owns the constant because run_full already imports
# doc_check, and the other direction would make a cycle.
CLASSIFY_GATE_QUESTION = "billable model calls: classify the new files"


def declines_in_last_run(history: Any) -> int:
    """How many proposed actions a person declined on the most recent run.

    Consent is logged per action: a decline writes one consent entry with
    answer "no". The entries for the latest run sit after the previous
    run's "run" entry, so the count reads that tail. An old log's single
    batch decline lands in the same tail and counts as one.

    The agent offer and the classify gate are excluded: a no to either
    is a spend or help refusal, never a declined proposed action.
    """
    entries = getattr(history, "entries", None) or []
    run_idx = [i for i, e in enumerate(entries) if e.get("kind") == "run"]
    start = run_idx[-2] + 1 if len(run_idx) >= 2 else 0
    return sum(1 for e in entries[start:]
               if e.get("kind") == "consent"
               and str(e.get("answer") or "") == "no"
               and e.get("question") not in (AGENT_QUESTION,
                                             CLASSIFY_GATE_QUESTION))


def history_answer(history: Any, rows: list[dict[str, Any]],
                   survey_root: Path | str,
                   waivers: dict[str, str] | None = None) -> Answer:
    """What earlier runs already did, read from the document log.

    The disk cannot say how many runs a file has been stuck for, and it
    cannot say that somebody declined the filing last time. Both change
    what a reviewer does next.

    Neither changes what this run FLAGS. Age is context for the reader,
    never permission to go quiet about a finding that is still true. The
    one line here that is a fault in itself is the last: a filing the log
    claims and the disk does not have means the two have diverged, and
    the disk is the one that is right.
    """
    if history is None or not history:
        return Answer("history", "first run for this survey", "dim")
    runs = history.run_count()
    notes: list[str] = []

    stale = []
    for row in rows:
        if row.get("recommended_action") != "needs_human":
            continue
        name = str(row.get("original_filename") or "")
        if waivers and name in waivers:
            # A waived finding is settled. "Still waiting" would call
            # the person's recorded decision a delay, forever.
            continue
        count, since = history.stuck(name)
        if count >= 1:
            stale.append(f"{name}, {count + 1} runs now, first on {since[:10]}")
    if stale:
        notes.append("Still waiting for a person: " + "; ".join(stale) + ".")
    declined = declines_in_last_run(history)
    if declined:
        word = "action" if declined == 1 else "actions"
        notes.append(f"A person declined {declined} {word} on the last run.")

    gone = history.missing_from_disk(survey_root)
    style = "dim"
    if gone:
        style = "yellow"
        notes.append("The log says these were filed and they are not there: "
                     + ", ".join(gone)
                     + ". They are treated as unfiled, because the disk is right.")
    return Answer("history", f"{runs} earlier run(s)", style, " ".join(notes))


# --- the table ------------------------------------------------------------


def type_code(type_code_value: str | None, contracts: Any) -> str:
    """The screen code for a document type: its filename prefix without the
    hyphen, so what the reader sees matches what the file gets named."""
    if not type_code_value:
        return "??"
    if type_code_value in {"unknown", "unreadable"}:
        return "??" if type_code_value == "unknown" else "--"
    try:
        prefix, _ = contracts.type_prefix_and_destination(type_code_value)
    except Exception:
        return "??"
    return prefix.rstrip("-") or "??"


def dest_code(destination: str | None) -> str:
    """Q or T, from the row's own destination. ? when the run set none."""
    if not destination:
        return "?"
    return DEST_CODES.get(Path(destination).name, "?")


def read_code(status: str | None) -> str:
    return READ_CODES.get(status or "", "??")


def intake_file(doc_dir: Path | str, name: str) -> Path | None:
    """The file of this name that the intake takes in, or None.

    The intake reads the top of Doc first, then Doc/Questionnaires, then
    Doc/Technical (intake.scan). A name in two of these places is a row of
    the first place only, so a waiver binds to that one file. The intake
    never reads a symlink in a subfolder, so this function skips it too.
    Added 2026-10-27 (check audit).
    """
    doc_dir = Path(doc_dir)
    top = doc_dir / name
    if top.is_file():
        return top
    for rel in (QUESTIONNAIRES, TECHNICAL):
        candidate = doc_dir / Path(rel).name / name
        if candidate.is_file() and not candidate.is_symlink():
            return candidate
    return None


def _waiver_file(root: Path, doc_dir: Path, entry: dict[str, Any]
                 ) -> Path | None:
    """The file of one waiver entry, when the intake takes that file in."""
    target = root / str(entry.get("target") or "")
    if not target.is_file():
        return None
    return target if intake_file(doc_dir, target.name) == target else None


def load_waivers(waivers_path: Path | str | None,
                 doc_dir: Path | str) -> dict[str, str]:
    """{file name: reason} for the ACTIVE waivers.

    Waivers are the agent's waive tool's records in metadata/waivers.json:
    a person looked at a finding and set it aside, with a reason ("this is
    fine because the questionnaire is reused"). That tool records the
    file's sha256 with each waiver, and voided_waivers compares it with
    the file. The rule mirrors survey_tools.waiver_status, and a test
    writes through the real waive tool so the two cannot drift apart.

    CHANGED (2026-10-27, check audit): a waiver counted only for a file
    directly in Doc. The intake also takes in a file from Doc/Questionnaires
    or Doc/Technical whose name does not follow the convention, so the
    waive tool said "waiver recorded" and the verdict did not count it. A
    waiver now counts for every file that the intake takes in, at its own
    place (intake_file). The rows are keyed by the file name, so the key
    stays the file name. The owner: "Override that! I'm already telling you
    what to do."

    CHANGED (2026-10-27, check audit): a waiver whose file changed after
    the waiver was dropped, and the finding came back. The waiver now
    stays active, and voided_waivers names the file, so the screen and the
    readiness verdict show the flag "the file changed after your waiver".
    The owner's rule of 2026-10-17: a record follows its file, with a
    flag.
    """
    if not waivers_path:
        return {}
    path = Path(waivers_path)
    if not path.is_file():
        return {}
    try:
        blob = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    # The waive tool writes {"waivers": [...]}; the list is inside.
    entries = blob.get("waivers") if isinstance(blob, dict) else blob
    if not isinstance(entries, list):
        return {}
    from vendored import sha256_file  # noqa: PLC0415

    doc_dir = Path(doc_dir)
    root = doc_dir.parent
    active: dict[str, str] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        target = _waiver_file(root, doc_dir, entry)
        if target is None:
            continue
        active[target.name] = str(entry.get("reason") or "waived")
    return active


def changed_waiver_sentence(name: str, reason: str) -> str:
    """The flag of a waiver whose file changed after the waiver.

    One sentence for the doc screen, the readiness board and the closing
    of harmonization-readiness. Added 2026-10-27 (check audit)."""
    return (f"{name} changed after your waiver. The waiver still counts. "
            f"It said: {reason}")


def voided_waivers(waivers_path: Path | str | None,
                   doc_dir: Path | str) -> dict[str, str]:
    """{file name: the waiver's reason} for waivers whose file changed.

    A waiver records the file's sha256. CHANGED (2026-10-27, check audit):
    when the file's content changed, load_waivers dropped the waiver and
    the finding came back. The waiver now stays active (load_waivers),
    and this function names each such file, so the run logs it and the
    screen and the readiness verdict show the flag "the file changed
    after your waiver". The owner's rule of 2026-10-17: a record follows
    its file, with a flag. The function keeps its name for its callers.

    A waiver whose file is GONE from its place is not voided here:
    filing and archiving both remove files legitimately, and calling a
    settled file's waiver "dead" would flag the pipeline's own work.
    CHANGED (2026-10-27, check audit): the places are the places of
    load_waivers, the top of Doc, Doc/Questionnaires and Doc/Technical.
    """
    if not waivers_path:
        return {}
    path = Path(waivers_path)
    if not path.is_file():
        return {}
    try:
        blob = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    entries = blob.get("waivers") if isinstance(blob, dict) else blob
    if not isinstance(entries, list):
        return {}
    from vendored import sha256_file  # noqa: PLC0415

    doc_dir = Path(doc_dir)
    root = doc_dir.parent
    voided: dict[str, str] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        target = _waiver_file(root, doc_dir, entry)
        if target is None:
            continue
        try:
            if sha256_file(target) != entry.get("sha256"):
                voided[target.name] = str(entry.get("reason") or "waived")
        except OSError:
            continue
    return voided


def row_action(row: dict[str, Any], contracts: Any,
               waivers: dict[str, str] | None = None) -> str:
    """AF, HR, BL or WA for one review row.

    BL wins over everything: a file that fired a block_batch code is why
    nothing is being filed, and it has to be findable on the screen. A
    waiver downgrades ONLY an HR: a person can set aside a finding that
    was theirs to decide, and cannot wave away a contract-level block.

    A waiver-cleared row files, and it still shows WA: the person's
    waiver is why it files, and the screen must keep that reason
    visible. The check sits before the AF branch because the clearing
    already flipped the row's recommended_action to auto_file.
    """
    codes = [c for c in _codes_of(row) if c]
    for code in codes:
        try:
            if contracts.blocking_action(code) == "block_batch":
                return "BL"
        except Exception:
            continue
    if row.get("waiver_cleared"):
        return "WA"
    if row.get("recommended_action") == "auto_file":
        return "AF"
    if waivers and row.get("original_filename") in waivers:
        return "WA"
    return "HR"


def _codes_of(row: dict[str, Any]) -> list[str]:
    raw = row.get("blocking_conditions") or ""
    if isinstance(raw, str):
        return [c.strip() for c in raw.replace(";", ",").split(",") if c.strip()]
    return [str(c).strip() for c in raw if str(c).strip()]


def _reason_of(row: dict[str, Any], action: str) -> str:
    """Why this row is not simply filed, or "" when it is.

    An AF row never gets a note. It is being filed, the rename line under the
    table says where, and a note repeating what the file is would bury the
    rows that need reading.
    """
    if action == "AF":
        return ""
    codes = _codes_of(row)
    evidence = str(row.get("evidence_summary") or "").strip()
    if codes:
        spoken = ", ".join(code.replace("_", " ") for code in codes)
        return f"{spoken}." if not evidence else f"{spoken}. {evidence.rstrip('.')}."
    if evidence:
        return f"{evidence.rstrip('.')}."
    if row.get("certainty") == "review":
        return "the classifier was not sure enough to file it on its own."
    return "a person has to decide."


def actions_of(rows: list[dict[str, Any]], contracts: Any,
               waivers: dict[str, str] | None = None) -> dict[str, str]:
    """AF, HR, BL or WA per file name."""
    return {r["original_filename"]: row_action(r, contracts, waivers)
            for r in rows}


def duplicate_sets(rows: list[dict[str, Any]]) -> dict[str, str]:
    """A letter for every file that wants a name another file also wants.

    Two documents proposed for one name is a real fault, and the contract
    calls it ``duplicate_proposed_filename`` and blocks the whole batch
    for it. The letter is what turns "something collided" into "THESE two
    collided", which is what a person needs to settle it.

    Grouped by the proposed name rather than read off the blocking codes,
    because a colliding row is never an auto-file row, so grouping by
    action would leave the column empty on exactly the runs it is for.

    Letters run A, B, C in the order the sets first appear.
    """
    by_target: dict[str, list[str]] = {}
    for row in rows:
        proposed = row.get("proposed_filename")
        if not proposed:
            continue
        target = f"{row.get('destination') or 'Doc'}/{proposed}"
        by_target.setdefault(target, []).append(row["original_filename"])
    letters: dict[str, str] = {}
    letter = ord("A")
    for names in by_target.values():
        if len(names) < 2:
            continue
        for name in names:
            letters[name] = chr(letter)
        letter += 1
    return letters


def rename_table(rows: list[dict[str, Any]],
                 actions: dict[str, str]) -> list[tuple[str, str, str]]:
    """(current name, proposed name, duplicate letter) for the screen.

    EVERY file with a proposal is here, not only the ones that would be
    filed. A file blocked by a collision has a proposal too, and hiding it
    would hide the collision.

    The proposed name is the FILE NAME, without its folder. The folder is
    already the ``dest`` column of the table above, and repeating it here
    doubled the width of the widest column in the run for no new fact.
    """
    out = []
    letters = duplicate_sets(rows)
    for row in rows:
        name = row["original_filename"]
        proposed = row.get("proposed_filename")
        action = actions.get(name)
        # CHANGED (2026-10-27, check audit): a file that collides waits as
        # HR now, where it was BL. Its row stays in the table, so the
        # letters still say which files collide.
        collides = bool(set(NAME_TAKEN_CODES) & set(_codes_of(row)))
        if not proposed or (action == "HR" and not collides):
            continue
        if action == "WA" and not row.get("waiver_cleared"):
            # A waived file stays exactly where the person left it; that
            # is what the waiver means. A waiver-cleared file is the
            # exception: the waiver covers every finding that froze it,
            # so its filing steps come back.
            continue
        out.append((name, proposed, letters.get(name, "")))
    return out


def filed_file_hashes(doc_dir: Path | str) -> dict[str, str]:
    """sha256 -> "Subfolder/name" for the files already filed in Doc.

    Only the files directly in the two destination subfolders count, never
    a file in an archive folder such as Doc/Technical/Archive. On a tie
    (two filed files with the same bytes) the first in sorted order wins
    (Questionnaires before Technical, then by name), so the keep a
    proposal names is the same on every run.
    """
    from vendored import sha256_file  # noqa: PLC0415

    out: dict[str, str] = {}
    for sub in (Path(QUESTIONNAIRES).name, Path(TECHNICAL).name):
        folder = Path(doc_dir) / sub
        if not folder.is_dir():
            continue
        for child in sorted(folder.iterdir()):
            if not child.is_file():
                continue
            try:
                out.setdefault(sha256_file(child), f"{sub}/{child.name}")
            except OSError:
                continue
    return out


def _bad_archive_names(name: str, keep_rel: str | None) -> bool:
    """True when an archive step's names are not plain file names.

    A step can arrive from a JSON file a person edited, so the shape is
    checked before any path is joined under Doc: the file must be a bare
    name, and the keep either a bare name or exactly one known
    subfolder down.
    """
    if not name or name != Path(name).name:
        return True
    if keep_rel is None:
        return False
    parts = Path(keep_rel).parts
    if len(parts) == 1:
        return keep_rel != Path(keep_rel).name
    return not (len(parts) == 2
                and parts[0] in (Path(QUESTIONNAIRES).name,
                                 Path(TECHNICAL).name)
                and parts[1] == Path(parts[1]).name)


def action_plan(rows: list[dict[str, Any]], actions: dict[str, str],
                doc_dir: Path | str, contracts: Any = None) -> list[dict[str, Any]]:
    """Every action this run proposes, as numbered plain sentences.

    The screen used to end in a table and a question about "these
    documents", and what would actually happen lived across three
    different blocks. This is the one list a person reads before the one
    yes: convert this, archive that copy, rename these.

    Order matters and is the order of execution: conversions first,
    duplicate copies into the archive second, renames last, because a
    rename of the kept copy only makes sense once its double is gone.

    CHANGED (2026-10-06, archive rule): each archive step names its
    archive in "archive_folder", and no step goes to Doc/Archive. The
    owner, 2026-10-04: "It should be permitted to do that for
    Doc/Technical, Doc/Questionnaire, Data/Original, Data/Stata. It should
    not create the Archive in Data or Doc top folders". The original of a
    conversion goes to Doc/Technical/Archive, because its folder is not
    known yet (the owner chose "Doc/Technical/Archive"). A copy of a filed
    document goes to the Archive of the folder of the filed copy. Of two
    unfiled copies, the spare goes to the Archive of the destination of
    the kept copy, or to Doc/Technical/Archive when it has none.
    """
    plan: list[dict[str, Any]] = []

    # 1) documents nobody can read that a converter could fix. Each is
    #    offered ONLY when a converter for ITS format exists: this plan
    #    once proposed two .doc conversions on a machine with no
    #    converter at all, the person paid a yes, and both steps failed
    #    without a word on screen. A decision spent on nothing teaches
    #    people to stop reading the question, so everything refusable is
    #    refused before it is asked.
    for source, target in convertible_documents(Path(doc_dir)):
        if converter_for(source.suffix) is None:
            continue
        plan.append({
            "kind": "convert", "file": source.name, "target": target.name,
            "archive_folder": DEFAULT_ARCHIVE_HOME,
            "sentence": (f"Convert {source.name} into {target.name}. The "
                         f"original moves to {archive_shown()}; the "
                         "new file is classified this session after its "
                         "own billable yes, and otherwise waits for the "
                         "next run."),
        })

    # 1b) originals a finished conversion left behind. A convert whose
    #     tidy-up move failed strands the source at the top of Doc: the
    #     convert offer is suppressed because the target exists, and the
    #     same-bytes duplicate offer cannot fire because a .doc never
    #     shares bytes with its .docx. Without this offer the original
    #     has no path back, and the survey waits in review over a file
    #     that is already converted. The kind stays "archive_duplicate"
    #     so every consumer (the phase loops, the stale checks, the chat
    #     shape checks) keeps routing the step; the marker switches the
    #     act-time re-proof from same-bytes to same-conversion.
    stranded: set[str] = set()
    for original, product in stranded_originals(Path(doc_dir)):
        stranded.add(original.name)
        plan.append({
            "kind": "archive_duplicate", "file": original.name,
            "duplicate_of": product.name,
            "already_converted": True,
            "archive_folder": DEFAULT_ARCHIVE_HOME,
            "sentence": (f"{original.name} is already converted: "
                         f"{product.name} sits beside it and is "
                         "readable. The original moves to "
                         f"{archive_shown()}."),
        })

    readme = (contracts.readme_filename() if contracts
              else "Where is this data from - ReadMe.txt")

    # 2) unfiled copies of files ALREADY FILED in Doc's subfolders. The
    #    filed copy is always the keep. Only rows that sit at the top of
    #    Doc take part: the stray ReadMe row lives in a subfolder and
    #    would otherwise match itself. A waived row stays put; that is
    #    what the waiver means.
    # A stranded original already leaving for the archive above must not
    # collect a second archive offer or a rename below.
    archived: set[str] = set(stranded)
    filed_by_hash = filed_file_hashes(doc_dir)
    doc_top = Path(doc_dir).resolve()
    for row in sorted(rows,
                      key=lambda r: str(r.get("original_filename") or "")):
        name = str(row.get("original_filename") or "")
        keep = filed_by_hash.get(str(row.get("file_hash") or ""))
        if not name or not keep or name == readme or name in archived:
            # A name in archived already has the stranded-original
            # offer from 1b. A second offer here would fail at act
            # time after the first one moves the file.
            continue
        if actions.get(name) == "WA" and not row.get("waiver_cleared"):
            # A plain waived row stays put; that is what the waiver
            # means. A waiver-cleared copy of a filed file takes this
            # archive offer, never a rename of the same bytes.
            continue
        parent = Path(str(row.get("original_path") or "")).resolve().parent
        if parent != doc_top:
            continue
        archived.add(name)
        # The keep is "Questionnaires/<name>" or "Technical/<name>", and
        # the copy goes to the Archive of that folder.
        home = Path(keep).parts[0]
        plan.append({
            "kind": "archive_duplicate", "file": name,
            "duplicate_of": keep,
            "archive_folder": home,
            "sentence": (f"{name} holds the same bytes as the filed "
                         f"{keep}. {name} moves to "
                         f"{archive_shown(home)}."),
        })

    # 3) byte-identical duplicates among the unfiled: keep one, archive
    #    the rest. Grouped by the name both want, then by hash, so only
    #    files that really hold the same bytes are called copies. A row
    #    already leaving for the archive above is skipped, so no file
    #    carries two archive offers.
    by_target: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        if row.get("original_filename") in archived:
            continue
        conditions = row.get("blocking_conditions") or []
        if "duplicate_proposed_filename" not in conditions:
            continue
        if not row.get("proposed_filename") or not row.get("file_hash"):
            continue
        by_target.setdefault(row["proposed_filename"], []).append(row)
    for target, group in sorted(by_target.items()):
        by_hash: dict[str, list[dict[str, Any]]] = {}
        for row in sorted(group, key=lambda r: r["original_filename"]):
            by_hash.setdefault(row["file_hash"], []).append(row)
        for twins in by_hash.values():
            if len(twins) < 2:
                continue
            keep = twins[0]["original_filename"]
            # CHANGED (2026-10-06, archive rule, check round 2): the intake
            # sweep takes a twin from Doc/Technical or Doc/Questionnaires
            # too. The step named only the bare file, and the act-time
            # checks looked for it at the top of Doc, so the owner's own
            # case, two copies in Doc/Technical, could never move. The
            # keep now names its subfolder in duplicate_of, and the spare
            # carries its "location", as a rename step does.
            keep_at = str(twins[0].get("location") or "Doc")
            keep_rel = (f"{Path(keep_at).name}/{keep}"
                        if keep_at in (QUESTIONNAIRES, TECHNICAL) else keep)
            keep_shown = keep if keep_rel == keep else f"Doc/{keep_rel}"
            # The spare goes to the Archive of the folder the kept copy
            # is filed into. A keep with no destination of the two gives
            # the default.
            dest_home = Path(str(twins[0].get("destination") or "")).name
            if dest_home not in ARCHIVE_HOMES:
                dest_home = DEFAULT_ARCHIVE_HOME
            for row in twins[1:]:
                name = row["original_filename"]
                archived.add(name)
                location = str(row.get("location") or "Doc")
                # A spare already in Doc/Technical or Doc/Questionnaires
                # goes into the Archive of that folder.
                home = (Path(location).name
                        if location in (QUESTIONNAIRES, TECHNICAL)
                        else dest_home)
                shown = name if location == "Doc" else f"{location}/{name}"
                step = {
                    "kind": "archive_duplicate", "file": name,
                    "duplicate_of": keep_rel,
                    "archive_folder": home,
                    "sentence": (f"{shown} holds the same bytes as "
                                 f"{keep_shown}. {name} moves to "
                                 f"{archive_shown(home)}."),
                }
                if location != "Doc":
                    step["location"] = location
                plan.append(step)

    # 4) the provenance ReadMe, when it sits outside Doc/Technical. Its
    #    move is NOT a rename: the name is fixed, the destination is the
    #    contract's, and no model judgment is involved, so this step
    #    stays on the plan even when a halt takes the renames off. It
    #    used to ride as an ordinary rename row, and the first halted
    #    survey silently lost the offer along with them.
    technical = Path(doc_dir) / Path(TECHNICAL).name
    if not (technical / readme).is_file():
        for spot in (Path(doc_dir) / readme,
                     Path(doc_dir) / Path(QUESTIONNAIRES).name / readme):
            if spot.is_file():
                plan.append({
                    "kind": "move_readme", "file": readme,
                    "sentence": (f"Move {readme} into "
                                 f"Doc/{Path(TECHNICAL).name} (created if "
                                 "it is missing). The contract fixes its "
                                 "place, and it is never renamed."),
                })
                break

    # 5) the renames, minus the copies that just left for the archive and
    #    the ReadMe, whose move is the dedicated step above.
    for current, proposed, _flag in rename_table(rows, actions):
        if current in archived or current == readme:
            continue
        # Added 2026-10-27 (check audit): a file that collides is in the
        # rename table for its letter, and it waits for a person. It gets
        # no rename step, so nothing is overwritten.
        if actions.get(current) == "HR":
            continue
        row = next((r for r in rows if r["original_filename"] == current), {})
        dest = row.get("destination") or "Doc"
        step = {
            "kind": "rename", "file": current, "target": proposed,
            "destination": dest,
            "sentence": f"Rename {current} to {proposed} and file it into {dest}.",
        }
        location = str(row.get("location") or "Doc")
        if location != "Doc":
            # A file intake took from a Doc subfolder because its name
            # does not follow the naming convention. The kind stays
            # "rename" so every consumer keeps routing the step; the
            # location rides along so the stale check and the chat look
            # in the right folder, and the sentence says what really
            # happens: a rename in place, or a move to the other folder.
            step["location"] = location
            if Path(dest).name == Path(location).name:
                step["sentence"] = (f"Rename {location}/{current} to "
                                    f"{proposed} in place: the name does "
                                    "not follow the naming convention.")
            else:
                step["sentence"] = (f"Move {location}/{current} to {dest} "
                                    f"as {proposed}: it is filed in the "
                                    "wrong folder.")
        if row.get("name_already_aligned"):
            # The kind stays "rename" so the stale checks, the consent
            # loop, the executor, and the suppression logic keep
            # working. Only the words and the flag change, and the flag
            # is absent on every other step, so non-aligned plans stay
            # byte-identical.
            step["name_already_aligned"] = True
            step["sentence"] = (f"File {current} into {dest}. The name "
                                "already follows the GFFS naming "
                                "convention.")
        plan.append(step)
    return plan


def ask_agent_first(confirm: Any = None, brief: bool = False,
                    first: bool | None = None) -> bool:
    """The question that now comes before any action: open the agent?

    Asked INSTEAD of a batch confirmation. A yes opens the doc-check
    agent over what the run just wrote; a no goes on to approving the
    proposed actions one by one. A closed input is a no, because a
    scheduled run has no keyboard and silence is never consent.
    """
    confirm = confirm or input
    if blocks_mode():
        # CHANGED (2026-10-02, screens build): the agent name and one
        # prompt line. Owner, 2026-10-02: "just say type yes to open
        # it". SECURITY.md keeps the facts. Back works at the first
        # question of doc-review only.
        view = block_view()
        if first is None:
            first = _ASKED[0] == 0
        view.blank()
        view.line("doc agent", "y")
        view._last_question = "Open the doc agent?"
        answer = view.prompt(block_module().AGENT_PROMPT, back=first,
                             first=first,
                             why_not="the actions before it ran")
        return answer is not None and _yes(answer)
    ui = _ui()
    line = ("The agent can help with this."
            if brief else
            "Would you like to spawn the doc-check agent? It answers "
            "questions about this screen, does the proposed actions by "
            "number, and can waive, rename, move and convert, each behind "
            "its own typed yes.")
    if ui:
        ui.styled(line, "cyan")
    else:
        print(line)
    try:
        answer = confirm("  Spawn the doc-check agent? (y/n): ")
    except EOFError:
        answer = ""
    return _yes(answer)


def action_number(step: dict[str, Any]) -> int:
    """The number of one proposed action in this run of doc-review.

    It is the number that the last screen printed for the action. An
    action that came after that screen gets the next free number, and it
    keeps that number for the rest of the run. Added 2026-10-29 (next
    steps): proposed_actions.json numbered its actions again on each
    write, so after an action left the list, "action 2" in the chat could
    be another action than the 2 on the screen.
    """
    sentence = str(step.get("sentence") or "")
    if sentence not in _SHOWN_PLAN:
        _SHOWN_PLAN.append(sentence)
    return _SHOWN_PLAN.index(sentence) + 1


def finding_number(file: str, finding: str) -> int:
    """The number of the next step for one finding in this run of
    doc-review.

    The finding takes the next free number the first time the doc agent
    lists it, and it keeps that number for the rest of the run. An action
    that comes later gets a number after it. Added 2026-10-30 (next
    steps). Before, the list did not keep the number of a finding, so the
    next new action took the same number. The screen then asked "File 5?"
    about a new rename, and the agent had shown "5. Decide on empty.pdf".
    """
    key = ("finding", str(file), str(finding))
    if key not in _SHOWN_PLAN:
        _SHOWN_PLAN.append(key)
    return _SHOWN_PLAN.index(key) + 1


def ask_action(step: dict[str, Any], index: int, total: int,
               confirm: Any = None, number: int | None = None) -> bool:
    """One proposed action, one question, one answer.

    The batch confirmation used to buy the whole list with one yes. Each
    action is its own decision now, so a person can convert the .doc,
    decline the rename beside it, and both answers land in the log.

    ``number`` is the number of the short question on the vertical screen
    when the action is not on the list of the run, for example the archive
    of a next step for a finding (finding_number). Added 2026-10-30: that
    archive asked "Archive 1?", and 1 was the number of another action.
    """
    confirm = confirm or input
    if blocks_mode():
        # CHANGED (2026-10-02, screens build): one short question for each
        # numbered action, with the number the person saw. The answer
        # "back" raises blocks.Back, and run_full goes back.
        view = block_view()
        sentence = str(step.get("sentence") or "")
        if sentence in _SHOWN_PLAN:
            number = _SHOWN_PLAN.index(sentence) + 1
        elif number is None:
            number = index
        verb = _KIND_VERBS.get(str(step.get("kind")), "Do")
        view._last_question = sentence
        answer = view.prompt(f"{verb} {number}? (y/n):")
        return answer is not None and _yes(answer)
    ui = _ui()
    line = f"[{index}/{total}] {step['sentence']}"
    if ui:
        ui.styled(line, "bold")
    else:
        print(line)
    try:
        answer = confirm("  Do this? (y/n): ")
    except EOFError:
        answer = ""
    return _yes(answer)


def say_done(text: str) -> None:
    if blocks_mode():
        block_view().done(text)
        return
    ui = _ui()
    if ui:
        ui.styled(f"   done: {text}", "green")
    else:
        print(f"   done: {text}")


def say_warn(text: str) -> None:
    """A partial outcome: something landed, something did not."""
    if blocks_mode():
        block_view().flag(text)
        return
    ui = _ui()
    if ui:
        ui.styled(f"   {text}", "yellow")
    else:
        print(f"   {text}")


def say_skipped(text: str) -> None:
    """The quiet acknowledgment: a no, or a step that no longer applies.
    Without it a decline prints nothing at all, and the person cannot
    tell a registered no from a swallowed keystroke."""
    if blocks_mode():
        block_view().dim(text)
        return
    ui = _ui()
    if ui:
        ui.styled(f"   {text}", "dim")
    else:
        print(f"   {text}")


def step_stale(step: dict[str, Any], doc_dir: Path | str) -> str:
    """Why this plan step no longer applies, or "" when it still does.

    The plan is judged against the disk AT ASK TIME, because an agent
    session or an earlier action can settle a step between the screen
    and the question. Asking about work that is already done spends a
    yes on nothing and then logs a false failure.
    """
    doc_dir = Path(doc_dir)
    kind = step.get("kind")
    name = str(step.get("file") or "")
    if kind == "convert":
        if (doc_dir / str(step.get("target") or "")).exists():
            return f"{step.get('target')} is already there"
        if not (doc_dir / name).is_file():
            return f"{name} is not at the top of Doc any more"
    elif kind in ("archive_duplicate", "archive_file"):
        keep_rel = str(step.get("duplicate_of") or "")
        if _bad_archive_names(name, keep_rel
                              if kind == "archive_duplicate" else None):
            return ("the step does not name a plain file; run doc-check "
                    "again for a fresh list")
        home, problem = step_archive_home(step)
        if problem:
            return problem
        folder, gone = step_folder(step, doc_dir)
        if folder is None:
            return gone
        if not (folder / name).is_file():
            if (doc_archive(doc_dir, home) / name).is_file():
                return f"{name} is already in the archive"
            return gone
        if kind == "archive_duplicate" \
                and not (doc_dir / Path(keep_rel)).is_file():
            return f"the keep {keep_rel} is not there any more"
    elif kind == "move_readme":
        if (doc_dir / Path(TECHNICAL).name / name).is_file():
            return f"{name} is already in Doc/{Path(TECHNICAL).name}"
        if not (doc_dir / name).is_file() and not (
                doc_dir / Path(QUESTIONNAIRES).name / name).is_file():
            return f"{name} is not there any more"
    elif kind == "rename":
        location = str(step.get("location") or "")
        if not location:
            if not (doc_dir / name).is_file():
                return f"{name} is not at the top of Doc any more"
        elif location not in (QUESTIONNAIRES, TECHNICAL):
            # The step can arrive from a JSON file a person edited, and a
            # location must never be joined under Doc unchecked.
            return ("the step does not name a Doc subfolder; run doc-check "
                    "again for a fresh list")
        elif not (doc_dir / Path(location).name / name).is_file():
            return f"{name} is not in {location} any more"
    return ""


def _replace_with_retry(source: Path, target: Path) -> None:
    """source.replace(target), retried briefly on a Windows file lock.

    The surveys live in folders a sync client watches (OneDrive holds
    the GLD library), and a sync upload, an open Excel window, or the
    Explorer preview pane can hold a file for a moment. WinError 32
    surfaces as PermissionError. Three short retries outlast a
    transient lock; a real hold still fails, honestly, in under two
    seconds.
    """
    for attempt in range(4):
        try:
            source.replace(target)
            return
        except PermissionError:
            if attempt == 3:
                raise
            time.sleep(0.5)


def say_failed(text: str) -> None:
    """The red line the person asked for, word for word."""
    if blocks_mode():
        block_view().fail(f"action cannot be done: {text}")
        return
    ui = _ui()
    if ui:
        ui.styled(f"   action cannot be done: {text}", "bold red")
    else:
        print(f"   action cannot be done: {text}")


def execute_plan(plan: list[dict[str, Any]], doc_dir: Path | str,
                 log: Any = None) -> dict[str, Any]:
    """Do the confirmed disk actions: conversions and duplicate archiving.

    Renames are NOT done here; the filing step owns them, with its audit
    and its verify pass. This does only what filing cannot: turn an
    unreadable file into a readable one, and move a spare copy aside.

    Every action is logged the moment it lands, never at the end, so a
    stop halfway loses notes about nothing that actually happened. Each
    failure is recorded and the rest of the plan still runs: one stuck
    file must not hold the other actions hostage.
    """
    doc_dir = Path(doc_dir)
    outcome: dict[str, Any] = {"converted": [], "archived": [], "failed": []}

    def to_archive(source: Path, why: str,
                   home: str = DEFAULT_ARCHIVE_HOME) -> str:
        """Move one file into Doc/<home>/Archive. Returns "" or the reason
        not.

        A failure is logged HERE, not only printed: the person's yes has
        no twin entry by design, so a failed move with no record would
        erase the decision and the attempt together.

        CHANGED (2026-10-07, archive rule): a name that the archive already
        holds was refused. Now the file takes the first free numbered name,
        such as oldcopy1.pdf (free_archive_name), and
        outcome["archived_as"] maps the old name to the new one. The owner
        chose "Number on a name clash". Nothing is overwritten.
        """
        archive = doc_archive(doc_dir, home)
        shown = archive_shown(home)
        free = free_archive_name(archive, source.name)
        target = archive / (free or source.name)
        problem = ""
        if free is None:
            problem = f"{shown} has no free numbered name for {source.name}"
        else:
            try:
                existed = archive.is_dir()
                archive.mkdir(parents=True, exist_ok=True)
                if not existed and log is not None:
                    # Every other path that makes a Doc archive records
                    # the folder's appearance (archive_originals, the
                    # move_readme branch). Without the same record here
                    # the doc log never shows when or why the archive
                    # folder appeared on the live path.
                    log.record("folder_created", path=shown,
                               actor="person")
                _replace_with_retry(source, target)
            except PermissionError:
                from vendored import locked_file_message  # noqa: PLC0415
                problem = locked_file_message(source)
            except OSError as exc:
                problem = str(exc)
        if problem:
            if log is not None:
                log.record("not_archived", outcome="failed", actor="person",
                           file=source.name, to=shown, why=problem)
            return problem
        outcome["archived"].append(source.name)
        renamed = {}
        if target.name != source.name:
            outcome.setdefault("archived_as", {})[source.name] = target.name
            renamed = {"as_name": target.name}
        if log is not None:
            log.record("archived", actor="person",
                       **{"file": source.name, "to": shown, "why": why},
                       **renamed)
        return ""

    for step in plan:
        if step["kind"] == "convert":
            source = doc_dir / step["file"]
            target = doc_dir / step["target"]
            # The step can come from a JSON file a person edited, and on
            # the textutil and soffice routes the target suffix decides
            # the output format. The pair is re-proven against the
            # pipeline's own offer list at act time, never trusted from
            # the plan: a crafted target such as report.txt would turn a
            # consented convert into a transcode to an arbitrary format.
            offered = {(s.name, t.name)
                       for s, t in convertible_documents(doc_dir)}
            home, why = step_archive_home(step)
            if why or (source.name, target.name) not in offered:
                why = why or (f"{step['file']} to {step['target']} is not a "
                              "conversion this pipeline offers; run doc-check "
                              "again for a fresh list")
                outcome["failed"].append((step["file"], why))
                if log is not None:
                    log.record("not_converted", outcome="failed",
                               file=step["file"], why=why)
                continue
            converter = converter_for(source.suffix)
            if converter is None:
                why = f"no converter installed for {source.suffix or 'it'}"
                outcome["failed"].append((step["file"], why))
                if log is not None:
                    log.record("not_converted", outcome="failed",
                               file=step["file"], why=why)
                continue
            problem = convert_one(source, target, converter)
            if problem:
                outcome["failed"].append((step["file"], problem))
                if log is not None:
                    log.record("not_converted", outcome="failed",
                               file=step["file"], why=problem)
                continue
            outcome["converted"].append(step["file"])
            if log is not None:
                log.record("converted", **{"from": step["file"],
                                           "to": step["target"],
                                           "converter": converter[0],
                                           "actor": "person"})
            problem = to_archive(source, "converted to a readable format",
                                 home)
            if problem:
                # The conversion SUCCEEDED; only the tidy-up move did
                # not. Reporting it under "failed" made both consumers
                # tell the person the whole action failed while the new
                # readable copy sat on disk.
                outcome.setdefault("archive_failed", []).append(
                    (step["file"], problem))
        elif step["kind"] == "archive_duplicate":
            # Re-proven at act time, never trusted from the plan: a stale
            # or tampered step could otherwise archive the ONLY remaining
            # copy under a false "same bytes" reason. The names are
            # shape-checked FIRST: the step can come from a JSON file a
            # person edited, and a path where a name belongs must never
            # be joined under Doc.
            from vendored import sha256_file  # noqa: PLC0415

            name = str(step.get("file") or "")
            keep_rel = str(step.get("duplicate_of") or "")
            # The archive the step names is checked first, by the same
            # rule as the names: it must be Questionnaires or Technical.
            home, problem = step_archive_home(step)
            folder, gone = step_folder(step, doc_dir)
            if not problem and _bad_archive_names(name, keep_rel):
                problem = ("the step does not name a plain file; run "
                           "doc-check again for a fresh list")
            elif not problem and folder is None:
                problem = gone
            elif not problem:
                # The spare sits where its "location" says: the top of
                # Doc, or the Doc subfolder the intake sweep took it from.
                dup = folder / name
                keep = doc_dir / Path(keep_rel)
                if not keep.is_file():
                    problem = (f"{keep_rel} is not there any more; run "
                               "doc-check again for a fresh list")
                elif not dup.is_file():
                    problem = (f"{gone}; run doc-check again for a "
                               "fresh list")
                elif step.get("already_converted"):
                    # The stranded-original offer: the keep is not a
                    # byte-twin but the file's own readable conversion
                    # product. The pair is re-proven from the disk with
                    # the same tests the offer uses, so a tampered
                    # marker can at most archive a file whose readable
                    # product truly sits beside it.
                    problem = _conversion_pair_problem(dup, keep)
                elif sha256_file(dup) != sha256_file(keep):
                    problem = (f"{name} and {keep_rel} no longer hold "
                               "the same bytes; run doc-check again")
            if problem:
                # A pre-check failure never reaches to_archive, so this
                # branch must write the not_archived record. The run log
                # must keep both the yes and the failed attempt.
                if log is not None:
                    log.record("not_archived", outcome="failed",
                               actor="person", file=name,
                               to=archive_shown(home or DEFAULT_ARCHIVE_HOME),
                               why=problem)
            else:
                problem = to_archive(dup, f"same bytes as {keep_rel}", home)
            if problem:
                outcome["failed"].append((str(step.get("file")), problem))
        elif step["kind"] == "archive_file":
            # A person chose to set this one file aside. Same rules as
            # every archive: shape checked, presence proven at act time,
            # nothing overwritten, logged the moment it lands.
            name = str(step.get("file") or "")
            home, problem = step_archive_home(step)
            folder, gone = step_folder(step, doc_dir)
            if not problem and _bad_archive_names(name, None):
                problem = ("the step does not name a plain file; run "
                           "doc-check again for a fresh list")
            elif not problem and folder is None:
                problem = gone
            elif not problem and not (folder / name).is_file():
                problem = f"{gone}; run doc-check again for a fresh list"
            if problem:
                # The same rule as archive_duplicate applies. A pre-check
                # failure never reaches to_archive, so this branch must
                # write the not_archived record.
                if log is not None:
                    log.record("not_archived", outcome="failed",
                               actor="person", file=name,
                               to=archive_shown(home or DEFAULT_ARCHIVE_HOME),
                               why=problem)
            else:
                problem = to_archive(folder / name,
                                     str(step.get("why") or
                                         "a person chose to archive it"),
                                     home)
            if problem:
                outcome["failed"].append((name, problem))
        elif step["kind"] == "move_readme":
            name = step["file"]
            technical = doc_dir / Path(TECHNICAL).name
            source = doc_dir / name
            came_from = "Doc"
            if not source.is_file():
                source = doc_dir / Path(QUESTIONNAIRES).name / name
                came_from = f"Doc/{Path(QUESTIONNAIRES).name}"
            problem = ""
            if not source.is_file():
                problem = f"{name} is not there any more"
            elif (technical / name).exists():
                problem = (f"{Path(TECHNICAL).name}/{name} already exists, "
                           "and nothing is ever overwritten")
            else:
                try:
                    existed = technical.is_dir()
                    technical.mkdir(parents=True, exist_ok=True)
                    if not existed and log is not None:
                        log.record("folder_created",
                                   path=f"Doc/{Path(TECHNICAL).name}",
                                   actor="person")
                    _replace_with_retry(source, technical / name)
                except PermissionError:
                    from vendored import locked_file_message  # noqa: PLC0415
                    problem = locked_file_message(source)
                except OSError as exc:
                    problem = str(exc)
            if problem:
                outcome["failed"].append((name, problem))
                if log is not None:
                    log.record("not_filed", outcome="failed",
                               **{"from": name, "why": problem})
            else:
                outcome.setdefault("moved", []).append(name)
                if log is not None:
                    log.record("readme_moved", actor="person",
                               **{"from": f"{came_from}/{name}",
                                  "to": f"Doc/{Path(TECHNICAL).name}/{name}"})
    return outcome


def state_of(folders: FolderReport, manifest: IntakeManifest, rows: list[dict[str, Any]],
             actions: dict[str, str], summary: dict[str, Any],
             questionnaire: Answer) -> tuple[str, list[str]]:
    """The one word at the top, and the reasons behind it.

    BLOCKED comes from the contract alone: a block_batch code fired. The
    other two states are this module's reading of what is left.
    """
    if summary.get("classifier_mode") is None:
        why = "the classifier did not run, so no file was typed and no table was built"
        located = sum(1 for rec in manifest.files
                      if getattr(rec, "location", "Doc") != "Doc")
        top = len(manifest.files) - located
        # "At the top of Doc" stays true only for the files intake found
        # there; a swept subfolder file gets its own honest count.
        if top and located:
            why += (f"; {top} file(s) at the top of Doc and {located} in "
                    "Doc subfolders are still unfiled")
        elif located:
            why += f"; {located} file(s) in Doc subfolders are still unfiled"
        elif top:
            why += f"; {top} file(s) at the top of Doc are still unfiled"
        return "NOT RUN", [why]

    batch = list(summary.get("batch_conditions") or [])
    if summary.get("halted") or batch:
        spoken = ", ".join(code.replace("_", " ") for code in batch) or "a batch condition fired"
        return "BLOCKED", [spoken]

    reasons: list[str] = []
    # CHANGED (2026-10-27, check audit): the folders outside the GLD
    # structure, an unread Doc subfolder and a name clash with a top-of-Doc
    # file were REVIEW reasons. They are flags now (flags_of), and they do
    # not change the state. The owner: "checks flag, never block".
    if any(action == "HR" for action in actions.values()):
        n = sum(1 for a in actions.values() if a == "HR")
        reasons.append(f"{n} file(s) need a person")
    # The questionnaire is a flag on the screen and never a reason. No
    # questionnaire: some surveys have none, and the agents then decide
    # where to look: a codebook, a data layout, or the dataset labels. The
    # owner, 2026-10-01: "we have to let the agent decide where to look not
    # impose that it should look for the questionnaire". An image-scan
    # questionnaire, or one a person waived, is a flag too: the agents read
    # a scanned page as an image, from the attached PDF. The owner,
    # 2026-10-02: "the missing questionnaire is a bit of a problem, we
    # should allow that to be waived!" The questionnaire line of the screen
    # keeps its words (NONE, or the image-scan note) and its color. A
    # questionnaire file that needs a person still counts in "file(s) need
    # a person" above, as every such file does. ``questionnaire`` stays a
    # parameter for the callers.
    del questionnaire
    return ("REVIEW", reasons) if reasons else ("PROCEED", [])


# The codes of the doc flags, in the doc record (added 2026-10-27, check
# audit). harmonization-prep reads "readme_missing" for its ReadMe offer.
FLAG_FOLDERS = "folders_not_gld"
FLAG_SUBFOLDERS = "subfolders_not_read"
FLAG_NAME_CLASH = "subfolder_name_clash"
FLAG_README = "readme_missing"
FLAG_YEAR = "document_year_mismatch"
FLAG_NAME_TAKEN = "proposed_name_taken"
# The codes of a file that waits because its proposed name is taken. The
# file is not filed, and nothing is overwritten.
NAME_TAKEN_CODES = ("duplicate_proposed_filename", "target_filename_exists")


def flags_of(folders: FolderReport, manifest: IntakeManifest,
             rows: list[dict[str, Any]], summary: dict[str, Any],
             contracts: Any) -> list[tuple[str, str]]:
    """The flags of the doc check, as (code, sentence) pairs.

    A flag does not change the state, and it holds no file. Added
    2026-10-27 (check audit): these findings were REVIEW reasons or batch
    stops. The owner: "checks flag, never block". The sentences hold file
    names, years and counts, never document text.
    """
    flags: list[tuple[str, str]] = []
    if not folders.ok:
        first = " ".join(" ".join(folders.notes).split()).split(". ")[0]
        flags.append((FLAG_FOLDERS, "The folders do not follow the GLD "
                      "structure" + (f": {first.rstrip('.')}." if first
                                     else ".")))
    if folders.unread_subfolders:
        names = ", ".join(f"Doc/{name}" for name, _ in folders.unread_subfolders)
        flags.append((FLAG_SUBFOLDERS, (
            f"{len(folders.unread_subfolders)} Doc subfolder(s) were not "
            f"read: {names}. Move their files to the top of Doc, so that "
            "doc-review reads them.")))
    conflicts = getattr(manifest, "location_conflicts", None) or []
    if conflicts:
        flags.append((FLAG_NAME_CLASH, (
            f"{len(conflicts)} subfolder file(s) share a name with a "
            "top-of-Doc file and were not classified. Settle the top-of-Doc "
            "file first.")))
    if FLAG_README in (summary.get("batch_flags") or []):
        name = contracts.readme_filename()
        flags.append((FLAG_README, (
            f"The provenance ReadMe is missing. Write {name} in "
            "Doc/Technical. The doc check can file the other documents "
            "without it.")))
    try:
        from handover import parse_folder_year  # noqa: PLC0415

        folder_year = parse_folder_year(manifest.survey_id)
    except Exception:  # noqa: BLE001 - the sentence then names no year
        folder_year = None
    for row in sorted(rows, key=lambda r: str(r.get("original_filename"))):
        if FLAG_YEAR not in (row.get("flags") or []):
            continue
        location = str(row.get("location") or "Doc")
        name = str(row.get("original_filename") or "")
        shown = name if location == "Doc" else f"{Path(location).name}/{name}"
        stated = row.get("document_year_stated")
        folder = f" and the survey folder says {folder_year}" \
            if folder_year is not None else ""
        flags.append((FLAG_YEAR, (
            f"{shown}: the document says {stated}{folder}. It is filed under "
            "the year of the survey folder.")))
    taken = sorted(str(row.get("original_filename") or "") for row in rows
                   if set(NAME_TAKEN_CODES)
                   & set(row.get("blocking_conditions") or []))
    if taken:
        flags.append((FLAG_NAME_TAKEN, (
            f"{len(taken)} file(s) wait, because another file has their "
            f"proposed name: {', '.join(taken)}. No file is overwritten, and "
            "the doc check can file the other documents.")))
    return flags


# --- the screen -----------------------------------------------------------


SCREEN_FILENAME = "doc_check_screen.json"


def terminal_report(manifest: IntakeManifest, rows: list[dict[str, Any]],
                    summary: dict[str, Any], contracts: Any, doc_dir: Path,
                    report_path: Path | None = None,
                    history: Any = None,
                    save_to: Path | str | None = None,
                    waivers_path: Path | str | None = None,
                    plan: list[dict[str, Any]] | None = None,
                    closing: bool = False) -> str:
    """Print the doc-check screen. Returns the state, so a caller can act on it.

    Every block goes through the ui layer, which draws it with rich on a
    terminal and prints the same words plainly everywhere else.

    CHANGED (2026-10-02, screens build): with GLD_SCREEN=blocks the long
    screen is computed and saved as before, and the DOCUMENTS block of the
    vertical screen prints in its place. ``closing`` is the screen after
    the actions: the vertical screen prints nothing for it, because the
    verdict of harmonization-readiness gives the state after the actions.
    """
    if not (blocks_mode() and closing):
        # This screen prints the actions from 1, so the numbers of the run
        # start again here. The closing block screen prints nothing, so the
        # numbers the person saw stay. CHANGED (2026-10-30, next steps):
        # doc_check_screen.json numbers its actions with action_number now.
        # Before, it numbered them from 1 on the closing block screen, and
        # proposed_actions.json kept the numbers of the run.
        _SHOWN_PLAN[:] = [str(step.get("sentence") or "")
                          for step in plan or []]
    if not blocks_mode():
        return _terminal_report_long(
            manifest, rows, summary, contracts, doc_dir, report_path,
            history, save_to, waivers_path, plan)
    import contextlib  # noqa: PLC0415
    import io  # noqa: PLC0415

    with contextlib.redirect_stdout(io.StringIO()):
        state = _terminal_report_long(
            manifest, rows, summary, contracts, doc_dir, report_path,
            history, save_to, waivers_path, plan, use_ui=False)
    if not closing:
        _print_block_report(dict(_LAST_SCREEN), plan)
    return state


def _terminal_report_long(manifest: IntakeManifest,
                          rows: list[dict[str, Any]],
                          summary: dict[str, Any], contracts: Any,
                          doc_dir: Path, report_path: Path | None = None,
                          history: Any = None,
                          save_to: Path | str | None = None,
                          waivers_path: Path | str | None = None,
                          plan: list[dict[str, Any]] | None = None,
                          use_ui: bool = True) -> str:
    """The long doc-check screen of before. ``use_ui`` False prints it
    plainly, for the vertical screen that keeps it off the screen."""
    ui = _ui() if use_ui else None
    folders = folder_report(Path(doc_dir), contracts)
    waivers = load_waivers(waivers_path, doc_dir)
    voided = voided_waivers(waivers_path, doc_dir)
    actions = actions_of(rows, contracts, waivers)
    # The files intake took from a Doc subfolder because their names do
    # not follow the naming convention. They are rows now, not filed
    # files, and the folders answer says so in as many words, so the
    # questionnaire flag can never read NONE while a questionnaire sits
    # in the folder unclassified and unnamed.
    located = [rec for rec in manifest.files
               if getattr(rec, "location", "Doc") != "Doc"]
    readme_name = contracts.readme_filename()
    treated_notes: list[str] = []
    for rel in (QUESTIONNAIRES, TECHNICAL):
        count = sum(1 for rec in located
                    if rec.location == rel and rec.name != readme_name)
        if count:
            treated_notes.append(
                f"{count} file(s) in {rel} do not follow the naming "
                "convention; treated as unfiled.")
    for shown in getattr(manifest, "location_conflicts", None) or []:
        treated_notes.append(
            f"{shown} does not follow the naming convention and was not "
            "classified: a file of the same name sits at the top of Doc. "
            "Settle the top-of-Doc file first.")
    answers = [
        questionnaire_answer(rows, manifest, actions),
        readme_answer(manifest, contracts),
        # CHANGED (2026-10-27, check audit): yellow, the color of a flag. It
        # was bold red, and it no longer changes the state.
        Answer("folders", "GLD structure" if folders.ok else "NOT the GLD structure",
               "green" if folders.ok else "yellow",
               " ".join(folders.notes + treated_notes)),
        classifier_answer(summary),
        history_answer(history, rows, Path(doc_dir).parent, waivers),
    ]
    state, why = state_of(folders, manifest, rows, actions, summary, answers[0])
    flagged = (flags_of(folders, manifest, rows, summary, contracts)
               if summary.get("classifier_mode") is not None
               else flags_of(folders, manifest, [], {}, contracts))

    survey = folders.survey_id or Path(doc_dir).parent.name
    _line(ui, f"Doc check for {survey}: ", state, STATE_STYLES.get(state, ""))
    if why:
        _say(ui, "  " + "; ".join(why) + ".", "dim")
    # Added 2026-10-27 (check audit): the flags, under the state. They do
    # not change the state.
    for _, sentence in flagged:
        _say(ui, f"  Flag: {sentence}", "yellow")
    for name, reason in sorted(voided.items()):
        # CHANGED (2026-10-27, check audit): the waiver of a changed file
        # was void, and the finding came back. The waiver still counts,
        # and this yellow line is its flag. The owner's rule of
        # 2026-10-17: a record follows its file, with a flag.
        _say(ui, "  " + changed_waiver_sentence(name, reason), "yellow")

    # The solutions, directly under the issues. A person reads what is
    # wrong and what this run can do about it BEFORE the detail table,
    # instead of finding the offers below nineteen rows of evidence.
    if plan:
        _say(ui, f"Proposed actions for {survey} ({len(plan)}):")
        for number, step in enumerate(plan, 1):
            _say(ui, f"  {number}. {step['sentence']}")
        _say(ui, "Nothing is deleted and nothing is overwritten. Every "
                 "action done is written to the document log.")
        planned = {step.get("file") for step in plan}
        # A keep in a Doc subfolder is named "Technical/<name>", and the
        # rows are named by the file name alone.
        planned |= {Path(str(step.get("duplicate_of") or "")).name
                    for step in plan
                    if step.get("kind") == "archive_duplicate"}
        held = sum(1 for name, action in actions.items()
                   if action not in ("AF", "WA") and name not in planned)
        hr_count = sum(1 for action in actions.values() if action == "HR")
        if held and held != hr_count:
            # When the counts match, the status reason above already said
            # "N file(s) need a person"; a third phrasing of the same
            # number teaches people to skim.
            _say(ui, f"{held} file(s) are on no proposed action and stay "
                     "where they are.")

    # The screen writes itself down as it prints, note numbers included,
    # because those numbers exist nowhere else. A person says "note 4" to
    # the agent, the agent reads review_table.csv, which has no note 4,
    # and answers about the wrong thing while sounding sure.
    screen: dict[str, Any] = {
        "what": "the doc-check screen, exactly as the person saw it; "
                "the note numbers a person quotes are THESE numbers",
        "state": state, "reasons": why, "answers": [], "rows": [],
        "notes": {}, "renames": [],
        # Added 2026-10-27 (check audit): the flags and their codes.
        "flags": [sentence for _, sentence in flagged],
        "flag_codes": sorted({code for code, _ in flagged}),
    }
    notes: list[str] = []
    pair_rows: list[tuple[str, Any]] = []
    for answer in answers:
        text = answer.text
        number = None
        if answer.note:
            notes.append(answer.note)
            number = len(notes)
            text += f"  [{number}]"
        pair_rows.append((answer.label, (text, answer.style)))
        screen["answers"].append({"label": answer.label, "text": answer.text,
                                  "note": number})
    if ui:
        ui.pairs(pair_rows)
    else:
        width = max(len(label) for label, _ in pair_rows)
        for label, cell in pair_rows:
            print(f"  {label.ljust(width)}  {cell[0]}")

    # --- the tally and the table ------------------------------------------
    # A subfolder file taken into intake is a row, not a filed file, so it
    # comes off the filed count. Counting it in both places would report
    # one document as two.
    filed = len(manifest.subfolder_files.get(QUESTIONNAIRES, [])) + \
        len(manifest.subfolder_files.get(TECHNICAL, [])) - len(located)
    counts = {code: sum(1 for a in actions.values() if a == code)
              for code in ("BL", "HR", "WA", "AF")}
    # When the classifier never ran there are no rows, and the files at the
    # top of Doc are still there. Saying "2 files: 2 filed" would report a
    # tidy folder that is nothing of the kind.
    waiting = len(manifest.files) if state == "NOT RUN" else len(rows)
    parts = [f"{filed + waiting} files: {filed} filed"]
    if state == "NOT RUN" and waiting:
        parts.append(f"{waiting} not typed")
    parts += [f"{n} {code}" for code, n in counts.items() if n]
    _say(ui, ", ".join(parts) + ".")
    screen["tally"] = ", ".join(parts)

    order = {"BL": 0, "HR": 1, "WA": 2, "AF": 3}
    listed = sorted(rows, key=lambda r: (order[actions[r["original_filename"]]],
                                         r["original_filename"]))
    if listed:
        cells = []
        for row in listed:
            name = row["original_filename"]
            action = actions[name]
            # A row for a file intake took from a Doc subfolder shows
            # where the file sits, so nobody hunts for it at the top of
            # Doc. The bare name stays the key everywhere else.
            location = str(row.get("location") or "Doc")
            shown = name if location == "Doc" \
                else f"{Path(location).name}/{name}"
            reason = _reason_of(row, action)
            if action == "WA":
                # The waiver's own words, because "waived" without the
                # reason reads as a finding that vanished on its own.
                reason = f"waived: {waivers.get(name, '')}"
            mark = ""
            number = None
            if reason:
                notes.append(f"{shown}: {reason}")
                number = len(notes)
                mark = f"[{number}]"
            screen["rows"].append({
                "file": name,
                **({"location": location} if location != "Doc" else {}),
                "type": type_code(row.get("type"), contracts),
                "dest": dest_code(row.get("destination")),
                "read": read_code(row.get("readability_status")),
                "action": actions[name],
                "note": number,
            })
            cells.append([
                (shown, "bold"),
                type_code(row.get("type"), contracts),
                dest_code(row.get("destination")),
                (read_code(row.get("readability_status")),
                 READ_STYLES.get(read_code(row.get("readability_status")), "")),
                (action, ACTION_STYLES[action]),
                mark,
            ])
        columns = ["file", "type", "dest", "read", "action", "note"]
        justify = {"type": "center", "dest": "center", "read": "center",
                   "action": "center", "note": "right"}
        if ui:
            ui.flat_table(columns, cells, justify=justify)
        else:
            _plain_table(columns, cells)

    if notes:
        _footnotes(ui, f"Notes ({len(notes)})", notes)
    if listed:
        _say(ui, _legend(listed, actions, contracts), "dim")
    for name, count in folders.unread_subfolders:
        _say(ui, f"Not looked in: Doc/{name} ({count} file(s) inside)")
    for shown, count in folders.archives:
        if count:
            _say(ui, f"{shown} holds {count} archived file(s), each "
                     "recorded in the document log.", "dim")
    screen["notes"] = {str(i): note for i, note in enumerate(notes, 1)}
    if plan:
        # The number of each action in this run (action_number): the
        # number that proposed_actions.json gives it too.
        screen["proposed_actions"] = [
            {"n": action_number(step), **step} for step in plan]
    if listed:
        screen["legend"] = _legend(listed, actions, contracts)
    screen["not_looked_in"] = [f"Doc/{name}" for name, _ in
                               folders.unread_subfolders]

    # --- the renames --------------------------------------------------------
    # Skipped when it would repeat the plan sentence for sentence: every
    # rename on the plan, no name collision letters, nothing blocked. It
    # still prints whenever it carries something the plan list did not.
    renames = rename_table(listed, actions)
    aligned = {row["original_filename"] for row in listed
               if row.get("name_already_aligned")}
    if renames and plan is not None and state != "BLOCKED":
        planned_renames = {step.get("file") for step in plan
                           if step.get("kind") == "rename"}
        if (all(not flag for _, _, flag in renames)
                and {current for current, _, _ in renames}
                <= planned_renames):
            renames = []
    if renames:
        if state == "BLOCKED":
            # The table is printed here TOO, not instead. A blocked batch is
            # usually blocked because two files want one name, and the
            # letters in the table are what say which two.
            _say(ui, f"{len(renames)} file(s) could be filed. Nothing is filed "
                     "while the batch is blocked.", "bold red")
        _renames(ui, renames, aligned=aligned)
    screen["renames"] = [
        {"file_now": current, "proposed_name": proposed,
         "duplicate_set": flag or None,
         **({"name_already_aligned": True} if current in aligned else {})}
        for current, proposed, flag in renames]
    if report_path:
        _say(ui, f"See {report_path}", "dim")
    _LAST_SCREEN.clear()
    _LAST_SCREEN.update(screen)
    if save_to:
        # Best effort, never fatal: the screen already printed, and losing
        # the copy of it must not lose the run.
        try:
            target = Path(save_to) / SCREEN_FILENAME
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(screen, indent=2, default=str) + "\n",
                              encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
    return state


# --- offering to convert a format this pipeline cannot open ---------------

# Formats a general-purpose converter turns into something readable, and
# what it turns them into. Only formats whose conversion is lossless enough
# to classify from: a .doc becomes a .docx with its text and tables intact.
# Legacy format -> the modern one the same content should live in. What
# triggers an offer is NOT the extension alone but READABILITY: a .doc
# can never be read here, so every .doc is offered; a .xls usually reads
# fine and is offered only when THAT file does not. One rule for all of
# them: if the pipeline cannot read it and an Office app could, upgrade.
# .ppt deliberately upgrades to .pdf, not .pptx. A .pptx reads since
# 2026-09-17, but only its text reaches the model, while a PDF goes to the
# model whole, slide layout and pictures included. The rule is "turn it
# into something the next check can read", and for slides that is a PDF.
# A valid .rtf or .odt reads since 2026-09-17 too, so the readability rule
# below leaves it alone, and only a damaged one is offered.
CONVERTIBLE = {".doc": ".docx", ".rtf": ".docx", ".odt": ".docx",
               ".xls": ".xlsx", ".ppt": ".pdf"}
# Which Office application owns which source, for the COM drivers.
_OFFICE_FAMILY = {".doc": "word", ".rtf": "word", ".odt": "word",
                  ".xls": "excel", ".ppt": "powerpoint"}
_OFFICE_PROGID = {"word": "Word.Application", "excel": "Excel.Application",
                  "powerpoint": "PowerPoint.Application"}
# Conversion cannot help these readability states: no Office app fills
# an empty file or knows a password the person did not give.
_UNCONVERTIBLE_STATES = {"machine_readable", "image_scan", "empty",
                         "encrypted"}


# One probe per route per process. The probes exist because the bank
# laptops taught the same lesson twice: a route that LOOKS available
# (the executable is on PATH) can be killed by policy the moment it
# runs, and the person has already paid a yes by then.
_ROUTE_PROBES: dict[str, bool] = {}


def _cscript_usable(executable: str) -> bool:
    """Whether the Windows Script Host may actually run a script here.

    An application control policy (WDAC/AppLocker) can block cscript, or
    every unsigned script, outright: "An application control policy has
    blocked this file." One tiny probe script proves the route before it
    is ever offered.
    """
    cached = _ROUTE_PROBES.get("cscript")
    if cached is not None:
        return cached
    ok = False
    try:
        with tempfile.TemporaryDirectory() as work:
            probe = Path(work) / "probe.vbs"
            probe.write_text("WScript.Quit 0\n", encoding="utf-16")
            result = subprocess.run([executable, "//NoLogo", str(probe)],
                                    capture_output=True, text=True,
                                    timeout=30)
            ok = result.returncode == 0
    except Exception:
        ok = False
    _ROUTE_PROBES["cscript"] = ok
    return ok


def _powershell_usable(executable: str) -> bool:
    """FullLanguage PowerShell only.

    Constrained Language Mode refuses New-Object -ComObject, so a
    constrained PowerShell can never drive Word, and offering it buys a
    yes that must fail. The language mode is asked for directly, which
    works in every mode.
    """
    cached = _ROUTE_PROBES.get("powershell")
    if cached is not None:
        return cached
    ok = False
    try:
        result = subprocess.run(
            [executable, "-NoProfile", "-NonInteractive", "-Command",
             "$ExecutionContext.SessionState.LanguageMode"],
            capture_output=True, text=True, timeout=30)
        ok = result.returncode == 0 and "FullLanguage" in (result.stdout or "")
    except Exception:
        ok = False
    _ROUTE_PROBES["powershell"] = ok
    return ok


def converter_for(suffix: str) -> tuple[str, str] | None:
    """(name, executable) of a converter for this SOURCE format, or None.

    textutil ships with every macOS but only speaks the Word family.
    soffice is LibreOffice and converts everything here. Neither exists
    on a bank Windows laptop, which is exactly the machine this pipeline
    targets, but MICROSOFT OFFICE does, and the owning application
    opening its own legacy file and saving the modern copy is the
    highest-fidelity conversion there is. Office is driven three
    possible ways, best first: Python COM through pywin32 (no shell, so
    no shell policy can touch it), cscript with VBScript (the Script
    Host is a separate engine the PowerShell policy does not constrain),
    and PowerShell last, Word family only, because bank machines run it
    in Constrained Language Mode where New-Object -ComObject fails.
    Office is detected via the registry rather than by launching it,
    because a probe that opens an app costs seconds and leaves a process.
    """
    family = _OFFICE_FAMILY.get(suffix.lower())
    if family is None:
        return None
    if family == "word":
        found = shutil.which("textutil")
        if found:
            return "textutil", found
    for name in ("soffice", "libreoffice"):
        found = shutil.which(name)
        if found:
            return name, found
    if _office_installed(family):
        import importlib.util  # noqa: PLC0415

        if importlib.util.find_spec("win32com") is not None:
            return "office_python", sys.executable
        cscript = shutil.which("cscript")
        if cscript and _cscript_usable(cscript):
            return "office_script", cscript
        if family == "word":
            powershell = shutil.which("powershell") or shutil.which("pwsh")
            if powershell and _powershell_usable(powershell):
                return "word_powershell", powershell
    return None


def find_converter() -> tuple[str, str] | None:
    """The Word-family converter, or None. Kept because "can this
    machine convert a .doc" is the question most callers ask."""
    return converter_for(".doc")


def _office_installed(family: str) -> bool:
    """Whether this family's Office app is registered on this machine."""
    try:
        import winreg  # noqa: PLC0415 - Windows only, by design

        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT,
                            _OFFICE_PROGID[family]):
            return True
    except ImportError:
        return False  # not Windows
    except OSError:
        return False  # Windows, app not installed


def _word_installed() -> bool:
    return _office_installed("word")


def _powershell_quote(path: Path) -> str:
    """A path inside a PowerShell single-quoted string.

    Single quotes are the only character that ends such a string, and
    doubling is how one is written inside it. Bank paths carry spaces
    ("GLD - Current Contributors") and sometimes apostrophes, and an
    unescaped quote here would hand path text to the shell as code.
    """
    return str(path).replace("'", "''")


def _office_vbs(source: Path, staged: Path) -> str:
    """The VBScript that has the owning Office app save ``source`` as
    ``staged``.

    Same contract as the Python tool: the document opens READ-ONLY so
    the original cannot be touched, AutomationSecurity 3 force-disables
    document macros before anything opens (these files come from
    outside, and a conversion must never run what a document carries),
    the app stays invisible with alerts off where the API allows it
    (PowerPoint refuses Visible=False, so its window is suppressed on
    Open instead), and every failure prints its reason and exits
    nonzero, so convert_one can show it. Paths are embedded directly: a
    double quote is illegal in a Windows file name, and the caller
    checks anyway before writing this script.
    """
    family = _OFFICE_FAMILY[source.suffix.lower()]
    app = _OFFICE_PROGID[family]
    src = str(source)
    dst = str(staged)
    if family == "word":
        prepare = ['w.Visible = False', 'w.DisplayAlerts = 0',
                   "w.AutomationSecurity = 3    ' force-disable document macros"]
        open_line = f'Set d = w.Documents.Open("{src}", False, True)'
        # 12 is wdFormatXMLDocument: ALWAYS .docx. 16 follows whatever
        # default save format the machine is configured with.
        save_line = f'd.SaveAs2 "{dst}", 12'
        close_line = 'd.Close False'
    elif family == "excel":
        prepare = ['w.Visible = False', 'w.DisplayAlerts = False',
                   "w.AutomationSecurity = 3    ' force-disable document macros"]
        open_line = f'Set d = w.Workbooks.Open("{src}", 0, True)'
        save_line = f'd.SaveAs "{dst}", 51'
        close_line = 'd.Close False'
    else:
        prepare = ["w.AutomationSecurity = 3    ' force-disable document macros"]
        open_line = f'Set d = w.Presentations.Open("{src}", -1, 0, 0)'
        # 32 is ppSaveAsPDF: the pipeline reads PDFs, not .pptx.
        save_line = f'd.SaveAs "{dst}", 32'
        close_line = 'd.Close'
    return "\n".join([
        'Option Explicit',
        'Dim w, d',
        'On Error Resume Next',
        f'Set w = CreateObject("{app}")',
        'If Err.Number <> 0 Then',
        f'    WScript.Echo "{app} could not be started: " & Err.Description',
        '    WScript.Quit 1',
        'End If',
        *prepare,
        open_line,
        'If Err.Number <> 0 Then',
        f'    WScript.Echo "{app} could not open it: " & Err.Description',
        '    w.Quit',
        '    WScript.Quit 1',
        'End If',
        save_line,
        'If Err.Number <> 0 Then',
        f'    WScript.Echo "{app} could not save the copy: " '
        '& Err.Description',
        f'    {close_line}',
        '    w.Quit',
        '    WScript.Quit 1',
        'End If',
        close_line,
        'w.Quit',
        'WScript.Quit 0',
        '',
    ])


def _word_command(executable: str, source: Path, staged: Path) -> list[str]:
    """The PowerShell command that has Word save ``source`` as ``staged``.

    The document is opened READ-ONLY, so the original cannot be touched,
    and SaveAs2 writes the new .docx under the staged name. FileFormat 16
    is wdFormatDocumentDefault, the modern .docx. DisplayAlerts off and
    Visible false, because a hidden prompt inside a headless Word is a
    hang, not a question.
    """
    script = (
        "$ErrorActionPreference='Stop';"
        "$w=New-Object -ComObject Word.Application;"
        "$w.Visible=$false;$w.DisplayAlerts=0;"
        "$w.AutomationSecurity=3;"
        f"try{{$d=$w.Documents.Open('{_powershell_quote(source)}',$false,$true);"
        f"$d.SaveAs2('{_powershell_quote(staged)}',16);"
        "$d.Close($false)}finally{$w.Quit()}"
    )
    return [executable, "-NoProfile", "-NonInteractive", "-Command", script]


def convertible_documents(doc_dir: Path) -> list[tuple[Path, Path]]:
    """(source, target) for each file at the top of Doc worth converting.

    A file whose target already exists is left out: the conversion has been
    done, and offering it again would invite overwriting the result.
    """
    doc_dir = Path(doc_dir)
    out: list[tuple[Path, Path]] = []
    if not doc_dir.is_dir():
        return out
    import readability  # noqa: PLC0415 - sibling module, imported late

    for child in sorted(doc_dir.iterdir()):
        if not child.is_file():
            continue
        if child.name.startswith("~$"):
            # An Office lock dropping, not a document. Offering to
            # convert one would spend a yes on Office's own litter.
            continue
        # CHANGED (2026-10-03, guard round 2): the household list is never
        # offered, by its name or by its header line. A copy named q1.doc
        # converts to a .docx whose first bytes are not the header, and the
        # read tools would read it. Owner, 2026-10-03: "the household id
        # should he stored somewhere but not in the output".
        if household_guard.refused(child, child.absolute()):
            continue
        target_ext = CONVERTIBLE.get(child.suffix.lower())
        if not target_ext:
            continue
        target = child.with_suffix(target_ext)
        if target.exists():
            continue
        # One rule for every format: offer the upgrade when THIS file
        # cannot be read. A .doc never can, so every .doc is offered; a
        # healthy .xls, .rtf or .odt reads fine and is left alone; a
        # corrupted one is offered, because Office opens files the Python
        # readers cannot.
        # Empty and encrypted files are excluded: no Office app fills an
        # empty file or knows a password the person did not give.
        if readability.rate(child) in _UNCONVERTIBLE_STATES:
            continue
        out.append((child, target))
    return out


def _conversion_pair_problem(original: Path, product: Path) -> str:
    """Why product is not original's own readable conversion, or "".

    The stranded-original offer archives a file whose conversion is
    already done. The pair is proven from the disk, never trusted from
    the plan: a tampered step could otherwise archive a live file under
    a false "already converted" reason.
    """
    issued = CONVERTIBLE.get(original.suffix.lower())
    if issued is None or product.name != original.with_suffix(issued).name:
        return (f"{product.name} is not the conversion this pipeline "
                f"issues for {original.name}; run doc-check again for a "
                "fresh list")
    if not product.is_file():
        return (f"{product.name} is not there any more; run doc-check "
                "again for a fresh list")
    import readability  # noqa: PLC0415 - sibling module, imported late

    if readability.rate(original) in _UNCONVERTIBLE_STATES:
        return (f"{original.name} is not a file this pipeline offers to "
                "convert; run doc-check again for a fresh list")
    if readability.rate(product) != "machine_readable":
        return (f"{product.name} does not read as machine_readable, and "
                f"archiving {original.name} beside a bad copy could set "
                "aside the only real content")
    return ""


def stranded_originals(doc_dir: Path) -> list[tuple[Path, Path]]:
    """(original, product) for each source a finished conversion left.

    A convert whose tidy-up move failed leaves the original at the top
    of Doc beside its readable product. convertible_documents then
    suppresses the convert offer (the target exists), and the duplicate
    offer cannot fire (the two files never share bytes), so the original
    is stranded unless a fresh offer names it.
    """
    doc_dir = Path(doc_dir)
    out: list[tuple[Path, Path]] = []
    if not doc_dir.is_dir():
        return out
    for child in sorted(doc_dir.iterdir()):
        if not child.is_file() or child.name.startswith("~$"):
            continue
        issued = CONVERTIBLE.get(child.suffix.lower())
        if issued is None:
            continue
        product = child.with_suffix(issued)
        if product.is_file() and not _conversion_pair_problem(child, product):
            out.append((child, product))
    return out


# What the first bytes of a good conversion product look like. The
# transcoding converters exit 0 on input that is not a real document:
# textutil decodes arbitrary bytes as text and writes a well-formed file
# of mojibake, and the classify gate later pays a billable call for it.
_MAGIC_BYTES = {".docx": b"PK", ".xlsx": b"PK", ".pdf": b"%PDF"}
# The Office routes are exempt from the signature check: the owning
# application refuses input it cannot open, so a zero exit there already
# proves the input was genuine.
_APP_ROUTES = ("office_python", "office_script", "word_powershell")


def _wrong_signature(staged: Path, source: Path, target: Path,
                     route: str) -> str:
    """Why the staged output is not a real file of target's type, or ""."""
    if route in _APP_ROUTES:
        return ""
    expected = _MAGIC_BYTES.get(target.suffix.lower())
    if expected is None:
        return ""
    try:
        head = staged.read_bytes()[:len(expected)]
    except OSError as exc:
        return f"the converted file could not be read back: {exc}"
    if head != expected:
        return (f"the converter reported success, but the output does "
                f"not start with the {expected.decode('ascii')} "
                f"signature of a real {target.suffix} file; "
                f"{source.name} probably does not hold real "
                f"{source.suffix} content")
    return ""


def _remove_partial(target: Path) -> None:
    """Remove a half-written file at the promised target name.

    shutil.move falls back to a copy across devices, and a fault
    mid-copy leaves a partial file where a good one was promised. The
    contract is that a failed conversion leaves nothing at that name.
    """
    try:
        if target.exists():
            target.unlink()
    except OSError:
        pass


def convert_one(source: Path, target: Path, converter: tuple[str, str]) -> str:
    """Convert one file. Returns "" on success, or why it failed.

    The output is written into a temporary folder and moved into place only
    when it is there, so a converter that fails halfway leaves nothing at
    the name the reader was promised. The source is never touched.
    """
    name, executable = converter
    with tempfile.TemporaryDirectory() as work:
        staged = Path(work) / target.name
        if name == "textutil":
            cmd = [executable, "-convert", target.suffix.lstrip("."),
                   "-output", str(staged), str(source)]
        elif name == "office_python":
            # The Python tool: open in the owning Office app, save the
            # modern copy, close. A subprocess rather than an import, so
            # a hung app dies with the 120-second timeout instead of
            # hanging the run.
            cmd = [executable,
                   str(Path(__file__).resolve().parent / "office_convert.py"),
                   str(source.resolve()), str(staged)]
        elif name == "office_script":
            resolved = source.resolve()
            if '"' in f"{resolved}{staged}":
                return "the path holds a double quote, which VBScript cannot carry"
            vbs = Path(work) / "office_convert.vbs"
            # UTF-16 with its BOM, never BOM-less UTF-8: the Windows
            # Script Host reads a BOM-less file through the ANSI code
            # page, and a Thai file name or a non-ASCII Windows user
            # name in the temp path would mis-decode and fail the Open.
            vbs.write_text(_office_vbs(resolved, staged), encoding="utf-16")
            cmd = [executable, "//NoLogo", str(vbs)]
        elif name == "word_powershell":
            cmd = _word_command(executable, source.resolve(), staged)
        else:
            cmd = [executable, "--headless", "--convert-to",
                   target.suffix.lstrip("."), "--outdir", work, str(source)]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        except Exception as exc:
            return f"{type(exc).__name__}: {exc}"
        if result.returncode != 0:
            return (result.stderr or result.stdout or "").strip()[:200] or \
                f"the converter exited with code {result.returncode}"
        if not staged.exists():
            # soffice names its output after the source stem.
            candidates = list(Path(work).glob(f"*{target.suffix}"))
            if not candidates:
                return "the converter wrote nothing"
            staged = candidates[0]
        problem = _wrong_signature(staged, source, target, name)
        if problem:
            return problem
        if target.exists():
            return "a file appeared at that name in the meantime"
        try:
            shutil.move(str(staged), str(target))
        except PermissionError:
            # The same hazard to_archive guards: a sync client or an
            # open program can hold the destination. A raise here would
            # escape execute_plan, lose the not_converted record, and
            # stop the remaining plan steps.
            from vendored import locked_file_message  # noqa: PLC0415
            _remove_partial(target)
            return locked_file_message(target)
        except OSError as exc:
            _remove_partial(target)
            return str(exc)
    return ""


ARCHIVE_DIRNAME = "Archive"
# CHANGED (2026-10-06, archive rule): an Archive folder sits directly inside
# the folder of the files it holds, so the document archives are
# Doc/Questionnaires/Archive and Doc/Technical/Archive. No step creates a new
# Doc/Archive. An old Doc/Archive that a survey already has stays: the
# checks skip it, and nothing moves out of it. The owner, 2026-10-04: "It
# should be permitted to do that for Doc/Technical, Doc/Questionnaire,
# Data/Original, Data/Stata. It should not create the Archive in Data or Doc
# top folders". The Doc subfolders whose Archive takes a document:
ARCHIVE_HOMES = (Path(QUESTIONNAIRES).name, Path(TECHNICAL).name)
# The archive of a document whose folder is not known, such as the original
# of a document converted at the top of Doc. The owner chose
# "Doc/Technical/Archive" (2026-10-04).
DEFAULT_ARCHIVE_HOME = Path(TECHNICAL).name


def doc_archive(doc_dir: Path | str,
                home: str = DEFAULT_ARCHIVE_HOME) -> Path:
    """The Archive folder of one Doc subfolder: Doc/<home>/Archive.

    ``home`` is Questionnaires or Technical. The folder is found without
    regard to case (archive_dir), and the caller creates it when it needs
    it.
    """
    return archive_dir(Path(doc_dir) / home)


def archive_shown(home: str = DEFAULT_ARCHIVE_HOME) -> str:
    """The archive of a Doc subfolder as a person reads it."""
    return f"Doc/{home}/{ARCHIVE_DIRNAME}"


def step_archive_home(step: dict[str, Any]) -> tuple[str, str]:
    """(the Doc subfolder whose Archive takes the file of a step, problem).

    The plan writes the subfolder into the step as "archive_folder". The
    step can arrive from a JSON file a person edited, so the value must be
    Questionnaires or Technical exactly; anything else gives a problem and
    no subfolder. A step written before 2026-10-06 has no archive_folder:
    a copy of a filed document goes to the folder of its keep, and any
    other step goes to DEFAULT_ARCHIVE_HOME.
    """
    value = step.get("archive_folder")
    if value in (None, ""):
        keep = Path(str(step.get("duplicate_of") or "")).parts
        if (step.get("kind") == "archive_duplicate" and len(keep) == 2
                and keep[0] in ARCHIVE_HOMES):
            return keep[0], ""
        return DEFAULT_ARCHIVE_HOME, ""
    if value not in ARCHIVE_HOMES:
        return "", ("the step does not name Questionnaires or Technical "
                    "for its archive; run doc-check again for a fresh list")
    return str(value), ""


def step_folder(step: dict[str, Any],
                doc_dir: Path | str) -> tuple[Path | None, str]:
    """(the folder that holds the file of an archive step, the words).

    A step with no "location" names a file at the top of Doc. A step whose
    "location" is Doc/Questionnaires or Doc/Technical names a file that the
    intake sweep took from that subfolder. The words are the sentence that
    says the file is not there any more. The step can arrive from a JSON
    file a person edited, so any other location gives None and a refusal,
    and nothing is joined under Doc. Added 2026-10-06 (archive rule, check
    round 2): two copies in Doc/Technical could not move into
    Doc/Technical/Archive.
    """
    name = str(step.get("file") or "")
    location = str(step.get("location") or "")
    if not location:
        return Path(doc_dir), f"{name} is not at the top of Doc any more"
    if location not in (QUESTIONNAIRES, TECHNICAL):
        return None, ("the step does not name a Doc subfolder; run "
                      "doc-check again for a fresh list")
    return (Path(doc_dir) / Path(location).name,
            f"{name} is not in {location} any more")


def archive_dir(doc_dir: Path | str) -> Path:
    """The archive folder under ``doc_dir``, found without regard to case.

    Every place that joins the archive path calls this. A survey archived
    before the name took its capital A holds a lowercase ``archive``
    folder. Windows NTFS and default macOS APFS ignore case, but a
    case-sensitive disk would make a second folder beside the old one.

    An existing child folder with the name in any case is returned. If
    two exist, the exact name wins. With none, the result is
    ``doc_dir / ARCHIVE_DIRNAME``, which the caller creates when it needs
    it.
    """
    doc_dir = Path(doc_dir)
    exact = doc_dir / ARCHIVE_DIRNAME
    wanted = ARCHIVE_DIRNAME.casefold()
    try:
        matches = sorted(child for child in doc_dir.iterdir()
                         if child.name.casefold() == wanted
                         and child.is_dir())
    except OSError:
        return exact
    if not matches or any(child.name == ARCHIVE_DIRNAME for child in matches):
        return exact
    return matches[0]


def archive_case_note(name: str, where: str = "Doc") -> str:
    """The folder-check note for an archive folder with the wrong capitals.

    ``where`` is the folder that holds it, such as Doc or Doc/Technical.
    It is a note only. The folder holds the pipeline's own moves, so it
    must never put a survey in REVIEW.
    """
    how = "in lowercase" if name.islower() else "with other capitals"
    return (f"{where}/{name} is named {how}; the convention is "
            f"{where}/{ARCHIVE_DIRNAME}. Rename the folder when convenient.")


def _ask(ui: Any, lines: list[str], title: str, prompt: str,
         confirm: Any) -> bool:
    """One confirmation box and one typed yes. Used by both questions in
    the conversion, so they look and behave the same.

    CHANGED (2026-10-16): the box no longer lists the yes words. The
    owner, 2026-10-15: "No need to mention that in the console"."""
    if ui:
        ui.confirm_panel(title, list(lines))
    else:
        for line in lines:
            print(line)
    confirm = confirm or input
    try:
        answer = confirm(prompt)
    except EOFError:
        # A scheduled run has no keyboard, and silence is never consent.
        answer = ""
    return _yes(answer)


def archive_originals(doc_dir: Path, originals: list[Path],
                      confirm: Any = None, log: Any = None) -> dict[str, Any]:
    """Move the originals of converted documents into Doc/Technical/Archive.

    Asked SEPARATELY from the conversion. Writing a new file beside an old
    one changes nothing that was there; creating a folder inside the
    survey's Doc and moving delivered files into it is a different thing,
    and it deserves its own yes.

    ON THE CONTRACT: ``gffs_folder_schema.yaml`` names
    Doc/Technical/Archive in fixed_folder_names and leaves it out of
    doc_filing_destinations. It is created only on a typed yes, nothing is
    ever filed into it, and the folder check counts its files on a line of
    its own. The originals sit at the top of Doc, so their folder is not
    known yet, and they go to Doc/Technical/Archive (the owner chose
    "Doc/Technical/Archive", 2026-10-04). CHANGED (2026-10-06, archive
    rule): they went to Doc/Archive. The owner, 2026-10-04: "It should not
    create the Archive in Data or Doc top folders".

    A no leaves every original exactly where it is. Nothing is overwritten
    and nothing is deleted. CHANGED (2026-10-07, archive rule): an original
    whose name was already taken in the archive stayed put. Now it takes
    the first free numbered name, such as report1.doc (free_archive_name).
    The owner chose "Number on a name clash".
    """
    doc_dir = Path(doc_dir)
    result: dict[str, Any] = {"asked": False, "created": False,
                              "archived": [], "kept": []}
    if not originals:
        return result
    ui = _ui()
    archive = doc_archive(doc_dir)
    shown = archive_shown()
    result["asked"] = True
    lines = [f"CREATE {shown} and move "
             f"{len(originals)} original(s) into it.", ""]
    lines += [f"  {path.name}" for path in originals]
    lines += ["",
              "The readable copies stay where they are. Say no and the "
              "originals stay at",
              "the top of Doc, where they will keep being reported as "
              "unreadable."]
    if not _ask(ui, lines, f"create {shown}",
                f"  Type yes to create {ARCHIVE_DIRNAME} and move them: ",
                confirm):
        if log is not None:
            log.record("consent", actor="person", outcome="declined",
                       answer="no",
                       question=f"create {shown} and move "
                                f"{len(originals)} original(s)",
                       count=len(originals))
        _say(ui, "   not archived. The originals stay where they are.")
        return result

    existed = archive.is_dir()
    try:
        archive.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        if log is not None:
            log.record("not_archived", outcome="failed", to=shown,
                       why=f"the folder could not be created: {exc}")
        _say(ui, f"   {shown} could not be created: {exc}", "yellow")
        return result
    result["created"] = not existed
    if result["created"]:
        _say(ui, f"   created {shown}", "green")
        if log is not None:
            log.record("folder_created", path=shown, actor="person")

    for source in originals:
        free = free_archive_name(archive, source.name)
        if free is None:
            # Never overwrite. Every numbered name is taken, so the
            # original stays where it is.
            why = "the archive has no free numbered name for it"
            result["kept"].append((source.name, why))
            if log is not None:
                log.record("not_archived", outcome="skipped",
                           file=source.name, to=shown, why=why)
            _say(ui, f"   {source.name} kept in place: {why}", "yellow")
            continue
        target = archive / free
        try:
            shutil.move(str(source), str(target))
        except OSError as exc:
            result["kept"].append((source.name, str(exc)))
            if log is not None:
                log.record("not_archived", outcome="failed",
                           file=source.name, to=shown, why=str(exc))
            _say(ui, f"   {source.name} could not be moved: {exc}", "yellow")
            continue
        result["archived"].append(source.name)
        renamed = {}
        if free != source.name:
            # The person sees the new name, and the log keeps it.
            renamed = {"as_name": free}
            _say(ui, f"   {source.name} already in {shown}: moved as "
                     f"{free}", "green")
        if log is not None:
            log.record("archived", actor="person",
                       **{"file": source.name, "to": shown,
                          "why": "converted to a readable format"},
                       **renamed)
    if result["archived"]:
        _say(ui, f"   {len(result['archived'])} original(s) moved into "
                 f"{shown}", "green")
    return result


# This function has no production caller since the sequenced session
# absorbed the pre-read conversion offer into phase 1. Its tests still
# pin convert_one consent seams, so it stays until a considered pass
# verifies the plan-loop tests cover every one of those pins.
def offer_conversion(doc_dir: Path, confirm: Any = None,
                     log: Any = None) -> dict[str, Any]:
    """Offer to convert the documents this pipeline cannot open, and do it.

    Runs BEFORE the documents are rated, so a file converted here is read
    and classified in the same run rather than reported as unreadable and
    left for next time.

    Nothing is overwritten and no original is deleted. Everything refusable
    is refused before the question, so a typed yes is never spent on a
    conversion that cannot happen.
    """
    all_pending = convertible_documents(Path(doc_dir))
    if not all_pending:
        return {"asked": False, "converted": [], "failed": []}
    ui = _ui()
    pending = [(s_, t_) for s_, t_ in all_pending
               if converter_for(s_.suffix) is not None]
    missing = [(s_, t_) for s_, t_ in all_pending
               if converter_for(s_.suffix) is None]
    if missing:
        _say(ui, f"{len(missing)} document(s) are in a format this pipeline "
                 "cannot open, and no converter for them is installed here:",
             "yellow")
        for source, target in missing:
            _say(ui, f"   {source.name} would become {target.name}")
        families = {_OFFICE_FAMILY.get(s_.suffix.lower())
                    for s_, _ in missing} - {None}
        if any(_office_installed(f) for f in families):
            # Office is right there and every scripting route to it is
            # blocked or absent. pywin32 needs no shell, so no shell
            # policy can touch it.
            _say(ui, "   Microsoft Office is installed, but no usable "
                     "route to it exists on this machine.", "dim")
            _say(ui, "   Run: pip install pywin32, then run this again. "
                     "Or save them by hand.", "dim")
        else:
            _say(ui, "   Save them by hand, or install LibreOffice.", "dim")
    if not pending:
        return {"asked": False, "converted": [], "failed": []}

    lines = [f"CONVERT {len(pending)} document(s) so they can be read.", ""]
    lines += [f"  {source.name}  ==>  {target.name}  "
              f"(via {converter_for(source.suffix)[0]})"
              for source, target in pending]
    lines += ["", "Every original is kept and nothing is overwritten. You "
                  "are asked next",
              "whether to move the originals into an archive folder. Without "
              "converting",
              "them they stay unreadable and a person has to open each one by "
              "hand."]
    if not _ask(ui, lines, "convert these documents",
                "  Type yes to convert them: ", confirm):
        if log is not None:
            log.record("consent", actor="person", outcome="declined",
                       answer="no",
                       question=f"convert {len(pending)} document(s)",
                       count=len(pending))
        _say(ui, "   not converted. They will be reported as unreadable.")
        return {"asked": True, "converted": [], "failed": [],
                "archive": {"asked": False, "created": False,
                            "archived": [], "kept": []}}

    converted, failed, originals = [], [], []
    for source, target in pending:
        problem = convert_one(source, target, converter_for(source.suffix))
        if problem:
            failed.append((source.name, problem))
            if log is not None:
                log.record("not_converted", outcome="failed",
                           file=source.name, why=problem)
            continue
        converted.append((source.name, target.name))
        originals.append(source)
        # Recorded as it happens, not at the end of the run. The file is
        # already changed on disk by this line, and a run that dies before
        # its summary must not lose the note about it.
        if log is not None:
            log.record("converted", **{"from": source.name, "to": target.name,
                                       "converter": converter_for(source.suffix)[0],
                                       "actor": "person"})
    for name, target in converted:
        _say(ui, f"   converted {name} to {target}", "green")
    for name, problem in failed:
        _say(ui, f"   {name} could not be converted: {problem}", "yellow")
    # The originals are unreadable by definition, so leaving them at the top
    # of Doc means every later run reports them again. Moving them is its
    # own question.
    archive = archive_originals(doc_dir, originals, confirm=confirm, log=log)
    return {"asked": True, "converted": converted, "failed": failed,
            "archive": archive}


def local_report(doc_dir: Path | str, contracts: Any, reason: str) -> str:
    """The screen for a run the classifier never reached.

    Three of the four answers cost nothing: whether a questionnaire is
    already filed under a Q- name, whether the ReadMe is in Doc/Technical,
    and whether the folders follow the GLD structure. None of them needs a
    model, and a run that cannot classify still owes the reader those.
    Printing nothing at all, which is what used to happen, hides a missing
    ReadMe behind an unrelated sign-in failure.

    There is no table and no rename list, because nothing was typed.
    """
    doc_dir = Path(doc_dir)
    manifest = intake_scan(doc_dir, contracts.readme_filename(), contracts)
    summary = {"classifier_mode": None, "attribution": {}, "halted": False,
               "batch_conditions": [], "not_run_reason": reason}
    return terminal_report(manifest, [], summary, contracts, doc_dir, None)


def _legend(listed: list[dict[str, Any]], actions: dict[str, str], contracts: Any) -> str:
    """Spell out only the codes that appeared, in the order of the columns."""
    types, reads, acts = [], [], []
    for row in listed:
        code = type_code(row.get("type"), contracts)
        if code not in types:
            types.append(code)
        read = read_code(row.get("readability_status"))
        if read not in reads:
            reads.append(read)
        action = actions[row["original_filename"]]
        if action not in acts:
            acts.append(action)
    dests = sorted({dest_code(row.get("destination")) for row in listed})
    # The type code IS the filename prefix, which this team reads every day
    # and which the rename line below spells out again. Saying so once costs
    # one line; naming all sixteen types costs four.
    parts = ["type = the filename prefix",
             "dest Q Questionnaires, T Technical" + (", ? not set" if "?" in dests else "")]
    if reads:
        parts.append("read " + ", ".join(f"{c} {READ_WORDS.get(c, c)}" for c in reads))
    if acts:
        parts.append("action " + ", ".join(f"{c} {ACTION_WORDS[c]}" for c in acts))
    return " | ".join(parts)


def _type_word(code: str, contracts: Any) -> str:
    """The type behind a screen code, read back from the taxonomy."""
    if code == "??":
        return "unknown"
    if code == "--":
        return "unreadable"
    for type_name in contracts.type_codes():
        try:
            prefix, _ = contracts.type_prefix_and_destination(type_name)
        except Exception:
            continue
        if prefix.rstrip("-") == code:
            return TYPE_WORDS.get(type_name, type_name.replace("_", " "))
    return code


# --- printing, with a plain fallback for every block ----------------------


def _line(ui: Any, head: str, tail: str, style: str) -> None:
    """The headline. The whole line carries the state's colour, which is the
    convention data-check set for its own status line."""
    if ui:
        ui.styled(head + tail, style)
        return
    print(head + tail)


def _say(ui: Any, text: str, style: str = "") -> None:
    if ui:
        ui.styled(text, style)
    else:
        print(text)


def _footnotes(ui: Any, title: str, notes: list[str]) -> None:
    if ui:
        ui.footnotes(title, notes)
        return
    print(title)
    for i, note in enumerate(notes, 1):
        print(f"  [{i}] {' '.join(note.split())}")


def _plain_table(columns: list[str], cells: list[list[Any]]) -> None:
    texts = [[" ".join(str(c[0] if isinstance(c, tuple) else c).split()) for c in row]
             for row in cells]
    widths = [max(len(columns[i]), *(len(r[i]) for r in texts)) for i in range(len(columns))]
    print()
    print("  " + "  ".join(columns[i].ljust(widths[i]) for i in range(len(columns))).rstrip())
    print("  " + "  ".join("-" * w for w in widths))
    for row in texts:
        line = "  ".join(row[i].ljust(widths[i]) for i in range(len(columns)))
        print("  " + line.rstrip())


def _renames(ui: Any, renames: list[tuple[str, str, str]],
             aligned: set[str] | None = None) -> None:
    """One row per rename: the name now, the name proposed, and the letter
    of the set it collides with.

    The ``dup`` column is empty on almost every run, which is the point.
    A letter in it means two documents want one name, and the pair that
    share a letter are the pair to look at.

    ``aligned`` names the files whose name already follows the GFFS.
    The phrase for them lives ONLY here, in the rendering: the tuple
    keeps the real proposed file name, because the plan, the consent
    matching, and the filing all compare real names.
    """
    aligned = aligned or set()
    duplicated = sum(1 for _, _, flag in renames if flag)
    headline = f"Proposed renames ({len(renames)})"
    if duplicated:
        headline += f", {duplicated} of them wanting a name another file wants"
    _say(ui, headline, "bold")
    columns = ["file now", "proposed name", "dup"]
    cells = [[(current, "bold"),
              (("no need; the name follows the GFFS", "green")
               if current in aligned else (proposed, "cyan")),
              ((flag, "bold red") if flag else "")]
             for current, proposed, flag in renames]
    # The table ends the section. What a shared letter means is said once,
    # in the headline above the table; an explainer under it as well said
    # the same thing twice and pushed the next question further away.
    if ui:
        ui.flat_table(columns, cells, justify={"dup": "center"})
    else:
        _plain_table(columns, cells)


# --- promoting the settled Doc into the harmonized folder -----------------
# The promotion COPIES the settled Doc tree from the master (_M) folder
# into the harmonized (_A_GLD) sibling, after the doc check ends PROCEED
# and a person types yes. Every copy runs the filing discipline (temp
# copy, fsync, atomic rename, sha256 verify) and then STOPS. The one
# difference from filing.file_one is deliberate: file_one removes its
# source after the verify, and a promotion must not. The master is
# read-only throughout. Nothing is ever overwritten, and nothing in the
# target is ever deleted.
#
# CHANGED (2026-10-20, exact mirror): after the yes, Doc/Questionnaires
# and Doc/Technical of the adaptation hold exactly the files of the
# master. A file there only, and a file with the same name and other
# bytes, move to <subfolder>/Archive/<YYYYMMDD-HHMMSS>/ of the
# adaptation, and the master file is then copied. Before, the copy left
# both alone. The owner, 2026-10-19: "if there are files that are in
# harmonization doc, then they should be removed"; 2026-10-20: "Yes
# exact mirror". The archive sits inside the folder of the files, by the
# owner's archive rule of 2026-10-04 ("It should not create the Archive
# in Data or Doc top folders"). The top of Doc keeps the copy rules: a
# file there only stays and is named "in the adaptation only".

PROMOTION_QUESTION = "copy the settled Doc into the harmonized folder"
PROMOTION_PENDING_REASON = ("the settled Doc is not yet copied to the "
                            "_A_GLD folder")


@dataclass
class PromotionManifest:
    """What a promotion would do, computed read-only at offer time."""

    target: Path
    # (source file, target file, path shown to the person). The shown
    # path is relative to Doc, for example "Questionnaires/x.pdf".
    to_copy: list[tuple[Path, Path, str]] = field(default_factory=list)
    already_there: list[str] = field(default_factory=list)
    # (shown path, why). A held file is reported and never copied.
    held: list[tuple[str, str]] = field(default_factory=list)
    # The files at the top of the adaptation Doc that the master does not
    # copy. They stay.
    target_only: list[str] = field(default_factory=list)
    # (source file, target file, shown path): a file of Doc/Questionnaires
    # or Doc/Technical whose adaptation copy has other bytes. The old file
    # moves to the archive, then the master file is copied.
    to_replace: list[tuple[Path, Path, str]] = field(default_factory=list)
    # (target file, shown path): a file of Doc/Questionnaires or
    # Doc/Technical that is in the adaptation only. It moves to the
    # archive.
    to_archive: list[tuple[Path, str]] = field(default_factory=list)

    @property
    def outstanding(self) -> bool:
        """True when the yes would copy, replace or move a file."""
        return bool(self.to_copy or self.to_replace or self.to_archive)


def find_promotion_target(doc_dir: Path | str,
                          chosen: Path | str | None = None
                          ) -> tuple[Path | None, str]:
    """Find the one harmonized folder the settled Doc copies into.

    Returns (target, "") or (None, problem sentence). This rule is NEW
    and stricter than find_work_folder's, on purpose: a write target
    must not be guessed. The parent of ``doc_dir`` must parse as a
    master folder, the target must be a sibling whose name full-matches
    the harmonized pattern with the same country, year, survey and
    master version, and zero or several matches refuse with a plain
    sentence. Discovery is read-only: nothing is created here.
    """
    doc_dir = Path(doc_dir).resolve()
    master = doc_dir.parent
    want = FOLDER_RE.fullmatch(master.name)
    if want is None or want.group("veralt") is not None:
        return None, (f"{master.name} is not a master (_M) folder, so "
                      "there is no harmonized sibling to copy the Doc "
                      "into.")
    candidates: list[Path] = []
    for child in sorted(master.parent.iterdir(), key=lambda p: p.name):
        # A symlinked folder is never a write target: it can point
        # anywhere, and the copy would land outside the survey.
        if not child.is_dir() or child.is_symlink() \
                or child.name == master.name:
            continue
        got = FOLDER_RE.fullmatch(child.name)
        if got is None or got.group("veralt") is None:
            continue
        same = all(got.group(part) == want.group(part)
                   for part in ("country", "year", "survey", "vermast"))
        if same:
            candidates.append(child)
    if chosen is not None:
        chosen = Path(chosen).resolve()
        for candidate in candidates:
            if candidate.resolve() == chosen:
                return candidate, ""
        names = ", ".join(c.name for c in candidates) or "none"
        return None, (f"--gld-dir does not name a matching harmonized "
                      f"sibling of {master.name}. The candidates are: "
                      f"{names}.")
    if not candidates:
        return None, (f"no harmonized folder was found beside "
                      f"{master.name}; looked for a sibling named "
                      f"{master.name}_V##_A_GLD.")
    if len(candidates) > 1:
        names = ", ".join(c.name for c in candidates)
        return None, (f"more than one harmonized folder matches: {names}. "
                      "Choose one with --gld-dir.")
    return candidates[0], ""


def promotion_manifest(doc_dir: Path | str, target: Path | str,
                       waivers: dict[str, str] | None
                       ) -> PromotionManifest:
    """What a promotion into ``target`` would copy, hold, and skip.

    WHAT COPIES, precisely: regular files at the top of
    Doc/Questionnaires and Doc/Technical, plus waived regular files at
    the top of Doc. An old Doc/Archive stays behind. The Archive folder
    of each subfolder (Archive in any capitals) stays behind too, and it
    is not reported: it holds the originals and spare copies the doc
    check set aside, and no check reads it. CHANGED (2026-10-06, archive
    rule): the owner, 2026-10-04: "It should be permitted to do that for
    Doc/Technical, Doc/Questionnaire". Any other nested folder inside
    the two subfolders holds content nobody reviewed, and a symlink can
    pull in bytes from outside the reviewed tree, so both are held and
    reported by name, never followed and never copied.

    "Already there and identical" means: the target has a file at the
    same path with the same size AND the same sha256. Size is compared
    first, and only a same-size pair is hashed, so an offer does not
    hydrate cloud-only OneDrive placeholders for files that already
    differ by size.

    CHANGED (2026-10-20, exact mirror): in Doc/Questionnaires and
    Doc/Technical, a regular file at the target with other bytes goes to
    ``to_replace``, and a regular file that is in the adaptation only
    goes to ``to_archive``. Before, the first was held and the second
    was only named. A dot file and an Office owner file ("~$...") of the
    adaptation stay: the harmonization walk does not list them either
    (progress._listed_digests). A name that the master holds as a
    symlink or a nested folder stays too, because those keep their hold.
    At the top of Doc the rules do not change.

    Read-only: nothing is created, hashed sources are only read.
    """
    from vendored import sha256_file  # noqa: PLC0415

    doc_dir = Path(doc_dir)
    target_doc = Path(target) / "Doc"
    manifest = PromotionManifest(target=Path(target))

    sources: list[tuple[Path, str]] = []
    for rel in (QUESTIONNAIRES, TECHNICAL):
        sub = doc_dir / Path(rel).name
        if not sub.is_dir():
            continue
        for child in sorted(sub.iterdir(), key=lambda p: p.name):
            shown = f"{Path(rel).name}/{child.name}"
            if child.is_symlink():
                manifest.held.append(
                    (shown, "a symlink is never followed or copied"))
            elif (child.is_dir() and child.name.casefold()
                  == ARCHIVE_DIRNAME.casefold()):
                # The archive of the subfolder stays in the master.
                continue
            elif child.is_dir():
                manifest.held.append(
                    (shown, "a nested folder was not reviewed by the "
                            "doc check"))
            elif child.is_file():
                sources.append((child, shown))
    for name in sorted(waivers or {}):
        child = doc_dir / name
        if child.is_symlink():
            manifest.held.append(
                (name, "a symlink is never followed or copied"))
        elif child.is_file():
            sources.append((child, name))

    for src, shown in sources:
        dst = target_doc / shown
        mirrored = "/" in shown
        # is_symlink() catches a broken link that exists() misses.
        if dst.is_symlink() or dst.exists():
            identical = False
            regular = dst.is_file() and not dst.is_symlink()
            if regular:
                try:
                    if dst.stat().st_size == src.stat().st_size:
                        identical = sha256_file(dst) == sha256_file(src)
                except OSError:
                    identical = False
            if identical:
                manifest.already_there.append(shown)
            elif regular and mirrored:
                manifest.to_replace.append((src, dst, shown))
            else:
                manifest.held.append(
                    (shown, "a different file is already at the target"))
        else:
            manifest.to_copy.append((src, dst, shown))

    # A file of Doc/Questionnaires or Doc/Technical that is in the
    # adaptation only moves to the archive. A file at the top of Doc that
    # is in the adaptation only stays and is named "in the adaptation
    # only". The names are compared in any capitals: Windows and macOS
    # see q.pdf and Q.pdf as one file, and the copy of the master has
    # already compared that file above.
    covered = {shown.casefold() for _, shown in sources}
    covered |= {shown.casefold() for shown, _ in manifest.held}
    spots = [(target_doc, "")]
    spots += [(target_doc / Path(rel).name, Path(rel).name + "/")
              for rel in (QUESTIONNAIRES, TECHNICAL)]
    for folder, prefix in spots:
        if not folder.is_dir():
            continue
        for child in sorted(folder.iterdir(), key=lambda p: p.name):
            if not child.is_file() or child.is_symlink():
                continue
            shown = prefix + child.name
            if shown.casefold() in covered:
                continue
            if not prefix:
                manifest.target_only.append(shown)
            elif not child.name.startswith((".", "~$")):
                manifest.to_archive.append((child, shown))
    return manifest


def promotion_copy(src: Path, dst: Path) -> dict[str, Any]:
    """Copy one file with the filing discipline, and KEEP the source.

    The steps are filing.file_one's: reserve the target, copy to a temp
    file, fsync through a writable handle, re-check the target, atomic
    rename, sha256 verify. Then stop. There is no unlink: the master
    stays read-only. shutil.copytree is never used for a promotion,
    because with dirs_exist_ok=True it overwrites same-path files.
    """
    from vendored import sha256_file  # noqa: PLC0415

    src, dst = Path(src), Path(dst)
    if not src.is_file():
        raise filing_mod.FilingError(f"Source file not found: {src}")
    filing_mod.reserve_target(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    from_hash = sha256_file(src)
    handle_fd, tmp_name = tempfile.mkstemp(
        dir=str(dst.parent), prefix=f".{dst.name}.", suffix=".tmp")
    os.close(handle_fd)
    tmp = Path(tmp_name)
    try:
        shutil.copyfile(src, tmp)
        # "rb+" for the same Windows fsync reason filing.file_one names:
        # _commit rejects a read-only descriptor.
        with open(tmp, "rb+") as handle:
            os.fsync(handle.fileno())
        filing_mod.reserve_target(dst)
        os.rename(tmp, dst)
    except Exception:
        if tmp.exists():
            tmp.unlink()
        raise
    to_hash = sha256_file(dst)
    if to_hash != from_hash:
        # The source was never touched. Remove only our own bad copy.
        if dst.exists():
            dst.unlink()
        raise filing_mod.VerificationError(
            f"Verification failed for {src} -> {dst}: source sha256 "
            f"{from_hash} != landed sha256 {to_hash}; source kept.")
    return {"from": str(src), "to": str(dst), "from_name": src.name,
            "to_name": dst.name, "verified": True, "sha256": from_hash}


def _container_rel(path: Path, container: Path) -> str:
    """A path as the survey container sees it, with forward slashes."""
    try:
        return Path(path).resolve().relative_to(
            Path(container).resolve()).as_posix()
    except ValueError:
        return Path(path).name


def promotion_question(manifest: PromotionManifest, *,
                       settled: bool = True) -> str:
    """The one offer sentence, shared by the close and the chat verb.

    CHANGED (2026-10-20, exact mirror): the sentence also counts the files
    that move to the archive and the files that are replaced, so one yes
    covers the copies and the moves. promotion_move_lines names each
    file.

    CHANGED (2026-10-28, panel words): ``settled`` False leaves out "The
    doc check is settled." The chat verb gives False when the last doc
    check did not end PROCEED, because its panel then shows a flag that
    says so. Before, the panel said "settled" above that flag."""
    head = "The doc check is settled. " if settled else ""
    text = (f"{head}Copy Doc into "
            f"{manifest.target.name}/Doc? {len(manifest.to_copy)} "
            f"file(s) to copy, {len(manifest.already_there)} already "
            "there and identical.")
    if manifest.to_archive:
        text += (f" {len(manifest.to_archive)} file(s) are in the "
                 "adaptation only and move to the Archive of their "
                 "folder.")
    if manifest.to_replace:
        text += (f" {len(manifest.to_replace)} file(s) differ from the "
                 "master. The master file replaces each one, and the old "
                 "file moves to the Archive of its folder.")
    text += " Nothing in the master moves or changes."
    if manifest.to_archive or manifest.to_replace:
        text += " Nothing is deleted."
    return text


def promotion_move_lines(manifest: PromotionManifest) -> list[str]:
    """One line for each file that the yes moves to the archive, shown
    before the yes. Added 2026-10-20 (exact mirror)."""
    lines = [f"in the adaptation only, moves to the Archive: {shown}"
             for _, shown in manifest.to_archive]
    lines += [f"differs from the master, the old file moves to the "
              f"Archive: {shown}" for _, _, shown in manifest.to_replace]
    return lines


def mirror_incomplete_sentence(held_now: list[tuple[str, str]]) -> str:
    """The flag after a promotion that could not move or copy every file.
    Added 2026-10-20 (exact mirror)."""
    names = ", ".join(shown for shown, _ in held_now)
    return (f"The mirror is not complete: {len(held_now)} file(s) did not "
            f"move or copy: {names}. The offer returns on the next "
            "settled run.")


def promotion_outstanding(doc_dir: Path | str,
                          waivers: dict[str, str] | None,
                          chosen: Path | str | None = None) -> bool:
    """Whether a settled survey still owes the promotion copy.

    True only when exactly one harmonized sibling is found and it is
    missing settled files. Read-only, so screen_and_ask can call it to
    make an already-settled run interactive, which is what lets the
    offer return after a decline.

    CHANGED (2026-10-20, exact mirror): a file in the adaptation only and
    a file that differs from the master count too.
    """
    target, _ = find_promotion_target(doc_dir, chosen)
    if target is None:
        return False
    try:
        manifest = promotion_manifest(doc_dir, target, waivers)
    except OSError:
        return False
    return manifest.outstanding


def old_names(doc_dir: Path | str,
              chosen: Path | str | None = None) -> list[str]:
    """The old names that the adaptation folder keeps, read from the disk.

    An old name is a file of the adaptation Doc (its top, Questionnaires or
    Technical) whose path the master Doc does not have, and whose bytes
    are the bytes of a master file that the adaptation has under the
    master's own path. After a rename in the master and a copy, the
    adaptation holds both names, because a copy never deletes. CHANGED
    (2026-10-20, exact mirror): the yes of the promotion now moves an old
    name of Doc/Questionnaires or Doc/Technical to the Archive of its
    folder, so an old name stays there only until that yes. Read-only.
    Nothing is hashed unless the adaptation holds a file that the master
    does not have, and then only a same-size pair, so a settled survey
    does not hydrate cloud-only OneDrive files."""
    from vendored import sha256_file  # noqa: PLC0415

    target, _ = find_promotion_target(doc_dir, chosen)
    if target is None:
        return []

    def files(root: Path) -> dict[str, Path]:
        found: dict[str, Path] = {}
        spots = [(root, "")] + [(root / Path(rel).name, Path(rel).name + "/")
                                for rel in (QUESTIONNAIRES, TECHNICAL)]
        for folder, prefix in spots:
            if not folder.is_dir():
                continue
            for child in sorted(folder.iterdir(), key=lambda p: p.name):
                if child.is_file() and not child.is_symlink():
                    found[prefix + child.name] = child
        return found

    try:
        master = files(Path(doc_dir))
        kept = files(Path(target) / "Doc")
        only = {shown: path for shown, path in kept.items()
                if shown not in master}
        if not only:
            return []
        by_size: dict[int, list[Path]] = {}
        for shown, path in master.items():
            if shown in kept:
                by_size.setdefault(path.stat().st_size, []).append(path)
    except OSError:
        return []
    hashes: dict[Path, str] = {}
    found: list[str] = []
    for shown, path in only.items():
        try:
            same = by_size.get(path.stat().st_size) or []
            if not same:
                continue
            digest = sha256_file(path)
            for source in same:
                if source not in hashes:
                    hashes[source] = sha256_file(source)
                if hashes[source] == digest:
                    found.append(shown)
                    break
        except OSError:
            continue
    return found


def old_names_sentence(count: int) -> str:
    """The flag after the copy, and the open item of the closing
    (BRAINSTORM section 3.3): the copy never deletes."""
    if count == 1:
        return ("The adaptation folder keeps the 1 document under its old "
                "name too. Remove the old name by hand.")
    return (f"The adaptation folder keeps the {count} documents under their "
            "old names too. Remove the old names by hand.")


ONLY_IN_ADAPTATION = "in the adaptation only"
REPLACED_BY_MASTER = "replaced by the master file"


def _mirror_archive(target_file: Path, stamp: str) -> Path:
    """The folder that takes an old file of the adaptation:
    <subfolder>/Archive/<stamp>, inside the folder of the file. The
    Archive is found in any capitals (archive_dir). Added 2026-10-20
    (exact mirror)."""
    return archive_dir(Path(target_file).parent) / stamp


def _set_aside(target_file: Path, stamp: str) -> Path:
    """Move one file of the adaptation into its archive folder. Returns
    the new place. A taken name gets the numbered name
    (free_archive_name), so nothing is overwritten. Raises OSError, and
    PermissionError for a held file."""
    folder = _mirror_archive(target_file, stamp)
    folder.mkdir(parents=True, exist_ok=True)
    free = free_archive_name(folder, target_file.name)
    if free is None:
        raise OSError(f"{folder.name} has no free numbered name for "
                      f"{target_file.name}")
    landed = folder / free
    _replace_with_retry(target_file, landed)
    return landed


def run_promotion(manifest: PromotionManifest, log: Any = None,
                  actor: str = "pipeline",
                  stamp: str | None = None) -> dict[str, Any]:
    """Move, replace and copy, one file at a time, and record each one.

    A PermissionError on a per-file step is reported with the locked
    file sentence, the file is counted as held, and the REST STILL
    COPY. This is a deliberate divergence from filing.run_filing, which
    stops on the first failure: filing's next step removes a source, so
    it must stop, and a promotion removes nothing, so one locked file
    must not hold the other copies back.

    CHANGED (2026-10-20, exact mirror): first each to_archive file moves
    to <subfolder>/Archive/<stamp> of the adaptation. Then for each
    to_replace file the old file moves there, and the master file is
    copied with promotion_copy. Then the to_copy files are copied. A file
    whose move fails is held, and its master file is not copied, so
    nothing is overwritten. ``stamp`` is YYYYMMDD-HHMMSS of this run.

    Writes one "doc_set_aside" entry per moved file, one "doc_promoted"
    entry per copied file and one "doc_promotion" summary entry. The
    summary kind is NEVER "run": the harmonization-prep gate reads the
    newest kind=="run" entry's state, and a promotion entry must not
    shadow the doc check's own state word.
    """
    from vendored import locked_file_message  # noqa: PLC0415

    stamp = stamp or time.strftime("%Y%m%d-%H%M%S")
    container = manifest.target.parent
    copied: list[dict[str, Any]] = []
    archived: list[dict[str, Any]] = []
    held_now: list[tuple[str, str]] = []

    def set_aside(old: Path, shown: str, why: str) -> bool:
        try:
            landed = _set_aside(old, stamp)
        except PermissionError:
            # The old file of the adaptation is the one that moves, so
            # the sentence names it.
            held_now.append((shown, locked_file_message(old)))
            return False
        except OSError as exc:
            held_now.append((shown, str(exc)))
            return False
        record = {"from": _container_rel(old, container),
                  "to": _container_rel(landed, container),
                  "shown": shown, "why": why}
        archived.append(record)
        if log is not None:
            log.record("doc_set_aside", actor=actor, why=why,
                       **{"from": record["from"], "to": record["to"]})
        return True

    def copy(src: Path, dst: Path, shown: str) -> None:
        try:
            record = promotion_copy(src, dst)
        except PermissionError:
            # The read side (the master file open in Excel or held by
            # the OneDrive sync) is the usual holder, so the sentence
            # names the source.
            held_now.append((shown, locked_file_message(src)))
            return
        except (filing_mod.FilingError, OSError) as exc:
            held_now.append((shown, str(exc)))
            return
        copied.append(record)
        if log is not None:
            log.record("doc_promoted", actor=actor,
                       **{"from": _container_rel(src, container),
                          "to": _container_rel(dst, container),
                          "sha256": record["sha256"],
                          "verified": True})

    for old, shown in manifest.to_archive:
        set_aside(old, shown, ONLY_IN_ADAPTATION)
    replaced = 0
    for src, dst, shown in manifest.to_replace:
        if set_aside(dst, shown, REPLACED_BY_MASTER):
            before = len(copied)
            copy(src, dst, shown)
            replaced += len(copied) - before
    for src, dst, shown in manifest.to_copy:
        copy(src, dst, shown)
    held_all = list(manifest.held) + held_now
    if log is not None:
        log.record("doc_promotion", actor=actor,
                   target=manifest.target.name,
                   copied=len(copied),
                   already_there=len(manifest.already_there) or None,
                   held=len(held_all) or None,
                   target_only=len(manifest.target_only) or None,
                   archived=len(archived) or None,
                   replaced=replaced or None,
                   incomplete=len(held_now) or None)
    return {"records": copied, "held_now": held_now,
            "held_files": held_all,
            "already_there": list(manifest.already_there),
            "target_only": list(manifest.target_only),
            "archived": archived, "replaced": replaced,
            "target": manifest.target}
