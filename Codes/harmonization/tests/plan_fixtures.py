"""The fixture surveys of the plan page tests.

Every survey, file name and number in here is invented. The module
imports no code of the repository, so make_golden.py can build the same
surveys for the c104cea code in another process.

A survey has the GLD layout: a master folder with the questionnaire
PDFs and a harmonized folder (_A_GLD) whose Work folder holds the
records of prep, the encoded questionnaires and the saved benchmark
rates. The PDFs are real, with known page counts: 8, 9 and 6 pages,
which give 23 pages and 7 model calls, the numbers of the GEO capture.
The fixture GLD Schema folder has the section sizes of the GEO capture
too: 176 variables in 7 sections.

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

import csv
import io
import json
from pathlib import Path

SURVEY = "GEO_2024_LFS"
MASTER = "GEO_2024_LFS_V01_M"
HARMONIZED = "GEO_2024_LFS_V01_M_V01_A_GLD"

# The clock time of the plain form in the golden pages.
CLOCK = "11:23:45"

STATES = ("fresh", "prepped", "encoded", "partial", "none",
          "none_prepped")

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


def answering(stream: io.StringIO, *answers: str | None):
    """An ``ask`` that echoes the prompt and the answer on the stream,
    the way a terminal shows them, and returns the answer. The answers
    come in order. None is the end of input: the prompt stays on its
    line and the ask raises EOFError, as ``input`` does."""
    held = list(answers)

    def ask(shown: str) -> str:
        answer = held.pop(0) if held else None
        if answer is None:
            stream.write(shown)
            raise EOFError
        stream.write(shown + answer + "\n")
        return answer
    return ask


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
