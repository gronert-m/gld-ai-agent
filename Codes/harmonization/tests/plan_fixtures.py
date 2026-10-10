"""The fixture surveys of the plan page tests.

Every survey, file name and number in here is invented. The module
imports no code of the repository.

A survey has the GLD layout: a master folder with the questionnaire
PDFs and a harmonized folder (_A_GLD) whose Work folder holds the
records of prep, the encoded questionnaires and the saved benchmark
rates. The PDFs are real, with known page counts: 8, 9 and 6 pages.
These are the 23 pages of the GEO capture.
The fixture GLD Schema folder has the section sizes of the GEO capture
too: 176 variables in 7 sections.

The owner stopped the questionnaire encoding on 2026-09-26. The page
shows no questionnaire now. The states keep their files, so each state
still tests the page on the same disk.

The scripted answers of the tests have two guards. ``limited`` gives
each scripted prompt a limit, so a yes that does not end the command
fails at once. ``no_process`` fails a run that starts a process.

The states:

* "fresh": 3 questionnaire PDFs, no prep output.
* "prepped": "fresh" with the output of part 1 (the state of the GEO
  capture in dec/screen.txt).
* "encoded": "prepped" with each questionnaire encoded and the saved
  benchmark rates (the state of THA: no billable encode).
* "partial": "prepped" with a doc-review filed list that names two of
  the PDFs, one of them encoded in part, and a saved survey context.
* "none": no questionnaire and no prep output.
* "none_prepped": no questionnaire, and part 1 is done.
"""
from __future__ import annotations

import contextlib
import csv
import importlib
import io
import json
import os
import platform
import sys
from pathlib import Path

SURVEY = "GEO_2024_LFS"
MASTER = "GEO_2024_LFS_V01_M"
HARMONIZED = "GEO_2024_LFS_V01_M_V01_A_GLD"

# The clock time of the plain form in the golden pages.
CLOCK = "11:23:45"

STATES = ("fresh", "prepped", "encoded", "partial", "none",
          "none_prepped")
# The states with an assembled dataset (plant_prep). A yes saves it and
# exits 0. In the other states a yes saves nothing and exits 1.
ASSEMBLED_STATES = ("prepped", "encoded", "partial", "none_prepped")

# The section sizes of the GEO capture (176 variables).
SECTION_SIZES = {"SUR": 23, "GEO": 12, "DEM": 12, "EDU": 9, "TRN": 6,
                 "LAB": 105, "MIG": 9}

# The questionnaire PDFs and their page counts.
PDF_PAGES = {"LFS-Main-Questionnaire.pdf": 8,
             "LFS-Household-Roster.pdf": 9,
             "LFS-Refusal-Sheet.pdf": 6}

# The invented assembly: the master, one merge, the Stata result.
MASTER_DATASET = "LFS_Persons_2024.dta"
MERGED_DATASET = "LFS_Work_2024.dta"
KEY = ["HouseholdID", "LineNo", "Quarter"]
ROWS = 70816
COLUMNS = 141
ASSEMBLED_AT = "2026-09-24T11:52:08.869023+00:00"


class Capture(io.StringIO):
    """A text stream that says whether it is a terminal."""

    def __init__(self, tty: bool) -> None:
        super().__init__()
        self._tty = tty

    def isatty(self) -> bool:
        return self._tty


def limited(ask, limit: int):
    """The scripted ``ask`` with a limit of ``limit`` prompts. One more
    prompt raises AssertionError. So a yes that does not end the command
    fails the test at once, and the test never hangs."""
    count = [0]

    def held(shown: str) -> str:
        count[0] += 1
        if count[0] > limit:
            raise AssertionError(f"the command asked {count[0]} times; "
                                 f"the limit of the test is {limit}")
        return ask(shown)
    return held


def answering(stream: io.StringIO, *answers: str | None):
    """An ``ask`` that echoes the prompt and the answer on the stream,
    the way a terminal shows them, and returns the answer. The answers
    come in order. None is the end of input: the prompt stays on its
    line and the ask raises EOFError, as ``input`` does. The ask has a
    limit: the answers and one end of input."""
    held = list(answers)

    def ask(shown: str) -> str:
        answer = held.pop(0) if held else None
        if answer is None:
            stream.write(shown)
            raise EOFError
        stream.write(shown + answer + "\n")
        return answer
    return limited(ask, len(answers) + 1)


# The audit events of a process start, each with the place of the command
# in the audit arguments. os.fork and os.forkpty have no command.
_STARTS = {"subprocess.Popen": 1, "os.system": 0, "os.exec": 1,
           "os.posix_spawn": 1, "os.spawn": 2, "os.fork": None,
           "os.forkpty": None, "os.startfile": 0}
_REFUSING = {"on": False, "hooked": False, "started": [], "warm": False}
# The root of the repository: this file is Codes/harmonization/tests.
_REPOSITORY = Path(__file__).resolve().parents[3]


def _in_repository(filename: str) -> str | None:
    """The path of a code file from the repository root, or None when the
    file is outside the repository."""
    if not filename or filename.startswith("<"):
        return None
    try:
        path = str(Path(filename).resolve())
    except (OSError, RuntimeError, ValueError):
        return None
    root = str(_REPOSITORY) + os.sep
    if not os.path.normcase(path).startswith(os.path.normcase(root)):
        return None
    return path[len(root):].replace(os.sep, "/")


def _start_text(event: str, args: tuple, frame) -> str:
    """One refused start: the event, the command, the innermost frame
    inside the repository, and the frames outside the repository below
    it, the innermost last. A frame shows as the file and the line. A file
    outside the repository shows as its folder and its name."""
    place = _STARTS[event]
    text = event
    if place is not None and len(args) > place:
        command = args[place]
        # os.system gives bytes on macOS and Linux, and a str on Windows.
        if isinstance(command, bytes):
            command = os.fsdecode(command)
        text += f" {command!r}"
    inside = "none"
    outside: list[str] = []
    while frame is not None:
        filename = frame.f_code.co_filename
        where = _in_repository(filename)
        if where is not None:
            inside = f"{where}:{frame.f_lineno}"
            break
        outside.insert(0, "/".join(Path(filename).parts[-2:])
                       + f":{frame.f_lineno}")
        frame = frame.f_back
    return (f"{text}; repository frame {inside}; outside frames "
            + (" > ".join(outside) or "none"))


def _refuse_start(event: str, args: tuple) -> None:
    """CHANGED (2026-10-10, kb-c7-win2): the record of a refused start was
    the event name only. In K4 run 7 on the owner's Windows laptop the plan
    page tests failed with "subprocess.Popen, subprocess.Popen", and on the
    Mac no process starts. The record now names the command and the frames
    (_start_text), so the laptop shows which code started what. The rule
    did not change: the start fails at once, and the block fails at its
    end."""
    if _REFUSING["on"] and event in _STARTS:
        try:
            text = _start_text(event, args, sys._getframe(1))
        except Exception as error:  # noqa: BLE001 - the refusal must still come
            text = f"{event} (no detail: {error!r})"
        _REFUSING["started"].append(text)
        raise AssertionError(f"the command started a process ({text})")


def _warm_up() -> None:
    """Run the one-time library setup of the plan page before a block
    refuses process starts.

    CHANGED (2026-10-10, K4 run 9): on the owner's Windows laptop, the first
    import of pandas (through pyreadstat, plan_page.py:553) asked
    platform.uname() for the Windows version. The WMI query of platform
    failed there, so platform ran 'cmd.exe /c "ver"', and no_process refused
    that start. The command itself started no process. Only this one-time
    setup runs before the block; the block still refuses every start of the
    command, as before."""
    if _REFUSING["warm"]:
        return
    platform.uname()
    for name in ("pandas", "pyreadstat"):
        try:
            importlib.import_module(name)
        except ImportError:
            pass
    _REFUSING["warm"] = True


@contextlib.contextmanager
def no_process():
    """Refuse every process start while the block runs. An audit hook
    sees each start, also one that the code catches. So the block also
    fails at its end when the code started a process. The message has one
    line for each start (_start_text)."""
    _warm_up()
    if not _REFUSING["hooked"]:
        sys.addaudithook(_refuse_start)
        _REFUSING["hooked"] = True
    _REFUSING["started"] = []
    _REFUSING["on"] = True
    try:
        yield
    finally:
        _REFUSING["on"] = False
    if _REFUSING["started"]:
        raise AssertionError("the command started a process:\n"
                             + "\n".join(_REFUSING["started"]))


def build_schema(root: Path) -> Path:
    """A GLD Schema folder with the section sizes of the GEO capture."""
    schema = Path(root) / "GLD Schema"
    for code, size in SECTION_SIZES.items():
        folder = schema / code
        folder.mkdir(parents=True)
        for number in range(1, size + 1):
            name = f"{code.lower()}{number:03d}"
            (folder / f"VAR-{name}.md").write_text(f"# {name}\n",
                                                   encoding="utf-8")
    return schema


def write_pdf(path: Path, pages: int) -> None:
    """A real PDF with blank pages (pypdf)."""
    from pypdf import PdfWriter

    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=612, height=792)
    with open(path, "wb") as handle:
        writer.write(handle)


def work_folder(survey: Path) -> Path:
    return Path(survey) / HARMONIZED / "Work"


def assembly_plan(**changes) -> dict:
    """An invented assembly plan in the form that prep writes."""
    plan = {
        "survey": SURVEY,
        "assembled_at_utc": ASSEMBLED_AT,
        "status": "assembled",
        "master": MASTER_DATASET,
        "master_key": list(KEY),
        "append_key": list(KEY),
        "steps": [{"n": 1, "operation": "merge", "input": MERGED_DATASET,
                   "key": list(KEY), "left_key": list(KEY),
                   "right_key": list(KEY), "expected": "1:1",
                   "level": "person"}],
        "left_out": [],
        "no_join": [],
        "incomplete": False,
        "keys": [{"dataset": MASTER_DATASET, "key": list(KEY),
                  "level": "person", "grain": "person"},
                 {"dataset": MERGED_DATASET, "key": list(KEY),
                  "level": "person", "grain": "person"}],
        "stata": {"status": "saved",
                  "final_run": {"ok": True, "saves": True,
                                "final": {"rows": ROWS,
                                          "columns": COLUMNS}}},
    }
    plan.update(changes)
    return plan


def plant_prep(survey: Path, *, plan: dict | None = None,
               dataset: bool = True) -> Path:
    """The output of part 1: the dataset classification, the assembly
    plan and the assembled dataset (an empty stand-in file)."""
    prep = work_folder(survey) / "harmonization-prep"
    prep.mkdir(parents=True, exist_ok=True)
    (prep / "dataset-classification.json").write_text(
        json.dumps({"status": "classified", "datasets": []}),
        encoding="utf-8")
    (prep / "assembly-plan.json").write_text(
        json.dumps(plan if plan is not None else assembly_plan()),
        encoding="utf-8")
    if dataset:
        (prep / "assembly").mkdir(exist_ok=True)
        (prep / "assembly" / "assembled.dta").write_bytes(b"")
    return prep


def _slug(name: str) -> str:
    return "-".join(part for part in "".join(
        char if char.isalnum() else " "
        for char in Path(name).stem.casefold()).split())


def plant_index(survey: Path, document: Path, pages: int,
                unread: list[int] | None = None) -> Path:
    """One saved question index, complete or with unread pages."""
    folder = work_folder(survey) / "harmonization" / "question_index"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{_slug(document.name)}.json"
    path.write_text(json.dumps({"document": str(document), "pages": pages,
                                "unread_pages": list(unread or []),
                                "entries": [], "language": "en"}),
                    encoding="utf-8")
    return path


def plant_filed(survey: Path, names: list[str]) -> Path:
    """The doc-review filed list (review_table.csv) naming ``names`` as
    questionnaires."""
    folder = (work_folder(survey) / "harmonization-readiness"
              / "docreview")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "review_table.csv"
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=[
            "type", "proposed_filename", "original_filename"])
        writer.writeheader()
        for name in names:
            writer.writerow({"type": "questionnaire",
                             "proposed_filename": "",
                             "original_filename": name})
    return path


def build_survey(root: Path, state: str) -> Path:
    """One invented GEO-shaped survey in the named state."""
    if state not in STATES:
        raise ValueError(f"unknown state {state}")
    survey = Path(root) / SURVEY
    master = survey / MASTER
    (master / "Data" / "Original").mkdir(parents=True)
    for name in ("LFS_Persons_2024.sav", "LFS_Work_2024.sav"):
        (master / "Data" / "Original" / name).write_bytes(b"")
    questionnaires = master / "Doc" / "Questionnaires"
    questionnaires.mkdir(parents=True)
    work_folder(survey).mkdir(parents=True)
    if not state.startswith("none"):
        for name, pages in PDF_PAGES.items():
            write_pdf(questionnaires / name, pages)
    if state in ("fresh", "none"):
        return survey
    plant_prep(survey)
    if state == "encoded":
        for name, pages in PDF_PAGES.items():
            plant_index(survey, questionnaires / name, pages)
        harmonization = work_folder(survey) / "harmonization"
        (harmonization / "benchmarks.json").write_text(
            json.dumps({"sources": {}}), encoding="utf-8")
    if state == "partial":
        roster = "LFS-Household-Roster.pdf"
        plant_filed(survey, ["LFS-Main-Questionnaire.pdf", roster])
        plant_index(survey, questionnaires / roster, 9,
                    unread=[5, 6, 7, 8, 9])
        (work_folder(survey) / "harmonization" / "survey_context.json") \
            .write_text(json.dumps({"country": "XKX", "year": "2023"}),
                        encoding="utf-8")
    return survey
