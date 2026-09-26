"""The plan choices of `harmonization "<folder>"`: one reader, one writer.

The owner changes the plan through the plan agent (plan_agent.py). The
choices live in one file, <Work>/harmonization/plan.json:

    {
      "version": 1,
      "choices": {
        "skipped_sections": ["MIG"],
        "benchmark_fetch": false,
        "dataset": "GEO_2024_LFS_V01_M/Data/Stata/LFS_Work_2024.dta"
      },
      "history": [
        {"at_utc": "2026-09-26T10:02:11Z", "what": "section",
         "item": "MIG", "old": "included", "new": "skipped"}
      ]
    }

* ``skipped_sections``: the GLD section codes that parts 2 and 3 skip.
* ``benchmark_fetch``: false turns the WDI/ILOSTAT fetch off.
* ``dataset``: an assembled dataset that the owner chose, as a path
  relative to the survey folder. null means the dataset of prep.

The history holds one entry for each saved change: what changed, the
item, the old and the new value, and the UTC time. Each value comes
from a fixed word list, a known section code or a path that the plan
agent checked. The file never holds the owner's typed text, the
model's text or a data value.

The owner stopped the questionnaire encoding on 2026-09-26. A file of
milestone 1 can still hold ``skipped_questionnaires`` and history
entries about a questionnaire. The reader ignores that field, and
``save`` leaves it out. The old history entries stay as they are.

``read`` is the one reader. The plan page (plan_page.PlanTasks) and the
plan agent both read the choices through it. So the page always shows
what the file holds. A missing file gives the default choices, and
then the page shows the full plan. A damaged file raises
PlanFileError, and its ``sentence`` names the file.

``save`` is the one writer. It reads the file first, so it never
writes over a damaged file. It writes a temporary file beside
plan.json and replaces plan.json with it. Then it reads the file back
and returns what the reader sees. The caller claims only that.

No model call and no network call happens here. ``save`` writes only
plan.json and its temporary file, and it creates <Work>/harmonization
when it does not exist.
"""
from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
for _folder in (CODES / "readiness", CODES / "questionnaire_index"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

FILE_NAME = "plan.json"
VERSION = 1

# The words of a history entry. No tool writes "questionnaire" now, but
# a file of milestone 1 can hold it.
WHAT = ("questionnaire", "section", "benchmark_fetch", "dataset")
INCLUDED, SKIPPED = "included", "skipped"
ON, OFF = "on", "off"
# The old or new value of a dataset change that names prep's dataset.
PREP = "prep"

_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_CODE = re.compile(r"[A-Za-z0-9_-]{1,32}")
_UTC = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
_CHOICE_KEYS = ("skipped_sections", "benchmark_fetch", "dataset")
# The removed choice of milestone 1. The reader ignores it.
_OLD_CHOICE = "skipped_questionnaires"
_ENTRY_KEYS = ("at_utc", "what", "item", "old", "new")


class PlanFileError(Exception):
    """plan.json exists but cannot be read as plan choices."""

    def __init__(self, path: Path, reason: str) -> None:
        super().__init__(f"{path}: {reason}")
        self.path = Path(path)
        self.reason = reason

    def sentence(self) -> str:
        """The one plain sentence of the page and of the agent."""
        return (f"The plan file {self.path} is damaged; fix it or remove "
                "it, then run the command again.")


@dataclass(frozen=True)
class Choices:
    """The plan choices that plan.json holds. The defaults are the full
    plan: every section, the benchmark fetch on, and the dataset of
    prep."""

    skipped_sections: tuple[str, ...] = ()
    benchmark_fetch: bool = True
    dataset: str | None = None
    history: tuple[dict, ...] = ()
    exists: bool = False

    def as_json(self) -> dict[str, Any]:
        """The choices part of plan.json (and of the agent's facts)."""
        return {"skipped_sections": list(self.skipped_sections),
                "benchmark_fetch": self.benchmark_fetch,
                "dataset": self.dataset}


def plan_file(survey: Path | str) -> Path:
    """<Work>/harmonization/plan.json of the survey. Nothing is created
    here."""
    import question_index  # noqa: PLC0415

    return question_index.harmonization_folder(survey) / FILE_NAME


def dataset_path(survey: Path | str, relative: str) -> Path:
    """The full path of a dataset choice (a path relative to the survey
    folder)."""
    return Path(survey).resolve().joinpath(*relative.split("/"))


# ---------------------------------------------------------------------------
# the checks of the file
# ---------------------------------------------------------------------------


def _relative_path(value: Any) -> bool:
    if not isinstance(value, str) or not value or "\\" in value:
        return False
    if value.startswith("/") or re.match(r"[A-Za-z]:", value):
        return False
    parts = value.split("/")
    return all(part and part not in (".", "..") for part in parts)


def _strings(value: Any, pattern: re.Pattern) -> bool:
    return (isinstance(value, list)
            and all(isinstance(item, str) and pattern.fullmatch(item)
                    for item in value)
            and len(set(value)) == len(value))


def _entry_problem(entry: Any) -> str | None:
    if not isinstance(entry, dict) or sorted(entry) != sorted(_ENTRY_KEYS):
        return "a history entry does not have the five fields"
    if not all(isinstance(entry[key], str) for key in _ENTRY_KEYS):
        return "a history entry holds a value that is not text"
    if not _UTC.fullmatch(entry["at_utc"]):
        return "a history entry has no UTC time"
    what = entry["what"]
    if what not in WHAT:
        return "a history entry names an unknown change"
    pair = (entry["old"], entry["new"])
    if what == "questionnaire":
        good = (_SLUG.fullmatch(entry["item"])
                and set(pair) == {INCLUDED, SKIPPED})
    elif what == "section":
        good = (_CODE.fullmatch(entry["item"])
                and set(pair) == {INCLUDED, SKIPPED})
    elif what == "benchmark_fetch":
        good = entry["item"] == "" and set(pair) == {ON, OFF}
    else:
        good = (entry["item"] == "" and pair[0] != pair[1]
                and all(value == PREP or _relative_path(value)
                        for value in pair))
    return None if good else "a history entry holds a value out of range"


def _problem(held: Any) -> str | None:
    """Why the parsed file is not plan choices, or None."""
    if not isinstance(held, dict):
        return "it holds no JSON object"
    if sorted(held) != sorted(("version", "choices", "history")):
        return "its fields are not version, choices and history"
    if held["version"] != VERSION or isinstance(held["version"], bool):
        return f"its version is not {VERSION}"
    choices = held["choices"]
    # A file of milestone 1 holds the old choice too. Its value is not
    # checked, because nothing reads it.
    if not isinstance(choices, dict) or sorted(
            set(choices) - {_OLD_CHOICE}) != sorted(_CHOICE_KEYS):
        return "its choices do not have the three fields"
    if not _strings(choices["skipped_sections"], _CODE):
        return "skipped_sections is not a list of section codes"
    if not isinstance(choices["benchmark_fetch"], bool):
        return "benchmark_fetch is not true or false"
    dataset = choices["dataset"]
    if dataset is not None and not _relative_path(dataset):
        return "dataset is not null or a path inside the survey folder"
    if not isinstance(held["history"], list):
        return "its history is not a list"
    for entry in held["history"]:
        problem = _entry_problem(entry)
        if problem:
            return problem
    return None


def _choices(held: dict) -> Choices:
    choices = held["choices"]
    return Choices(
        skipped_sections=tuple(choices["skipped_sections"]),
        benchmark_fetch=choices["benchmark_fetch"],
        dataset=choices["dataset"],
        history=tuple(dict(entry) for entry in held["history"]),
        exists=True)


# ---------------------------------------------------------------------------
# the reader and the writer
# ---------------------------------------------------------------------------


def read(survey: Path | str) -> Choices:
    """The plan choices of the survey. The one reader of plan.json.

    A missing file gives the default choices. A file that cannot be
    read, is not JSON or does not have the shape above raises
    PlanFileError.
    """
    path = plan_file(survey)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return Choices()
    except (OSError, UnicodeDecodeError) as exc:
        raise PlanFileError(path, f"it cannot be read "
                                  f"({type(exc).__name__})") from exc
    try:
        held = json.loads(text)
    except ValueError as exc:
        raise PlanFileError(path, "it is not JSON") from exc
    problem = _problem(held)
    if problem:
        raise PlanFileError(path, problem)
    return _choices(held)


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def save(survey: Path | str, choices: Choices, *, what: str, item: str,
         old: str, new: str) -> Choices:
    """Save the new choices and one history entry. The one writer of
    plan.json.

    It reads the file first, so a damaged file raises PlanFileError
    and stays as it is. It checks the new file with the reader's own
    checks before it writes. Then it replaces plan.json in one step and
    returns the choices that it reads back from the disk.
    """
    current = read(survey)
    entry = {"at_utc": utc_now(), "what": what, "item": item, "old": old,
             "new": new}
    held = {"version": VERSION,
            "choices": {
                "skipped_sections": sorted(set(choices.skipped_sections)),
                "benchmark_fetch": bool(choices.benchmark_fetch),
                "dataset": choices.dataset},
            "history": [dict(e) for e in current.history] + [entry]}
    path = plan_file(survey)
    problem = _problem(held)
    if problem:
        raise ValueError(f"the new plan choices are not valid: {problem}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name("." + FILE_NAME + ".tmp")
    try:
        temporary.write_text(json.dumps(held, indent=1) + "\n",
                             encoding="utf-8")
        os.replace(temporary, path)
    finally:
        try:
            temporary.unlink()
        except OSError:
            pass
    return read(survey)
