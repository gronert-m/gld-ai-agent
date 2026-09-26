"""The plan choices of `harmonization "<folder>"`: one reader, one writer.

The owner changes the plan through the plan agent (plan_agent.py). The
choices live in one file, <Work>/harmonization/plan.json:

    {
      "version": 1,
      "choices": {
        "skipped_questionnaires": ["lfs-refusal-sheet"],
        "skipped_sections": ["MIG"],
        "benchmark_fetch": false,
        "dataset": "GEO_2024_LFS_V01_M/Data/Stata/LFS_Work_2024.dta"
      },
      "history": [
        {"at_utc": "2026-09-26T10:02:11Z", "what": "questionnaire",
         "item": "lfs-refusal-sheet", "old": "included", "new": "skipped"}
      ]
    }

* ``skipped_questionnaires``: the keys of the questionnaires that the
  run does not encode. A key is ``slug(file name)``, and
  ``questionnaire_keys`` makes each key unique.
* ``skipped_sections``: the GLD section codes that parts 3 and 4 skip.
* ``benchmark_fetch``: false turns the WDI/ILOSTAT fetch off.
* ``dataset``: an assembled dataset that the owner chose, as a path
  relative to the survey folder. null means the dataset of prep.

The history holds one entry for each saved change: what changed, the
item, the old and the new value, and the UTC time. Each value comes
from a fixed word list, a known slug, a known section code or a path
that the plan agent checked. The file never holds the owner's typed
text, the model's text or a data value.

``read`` is the one reader. The plan page (plan_page.PlanTasks) and the
plan agent both read the choices through it, so the page always shows
what the file holds. A missing file gives the default choices, and the
page is then the page of c104cea. A damaged file raises PlanFileError,
and its ``sentence`` names the file.

``save`` is the one writer. It reads the file first, so it never
writes over a damaged file. It writes a temporary file beside
plan.json and replaces plan.json with it, then reads the file back and
returns what the reader sees. The caller claims only that.

No model call and no network call happens here. ``save`` writes only
plan.json and its temporary file, and it creates <Work>/harmonization
when it does not exist.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from collections import Counter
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

# The words of a history entry.
WHAT = ("questionnaire", "section", "benchmark_fetch", "dataset")
INCLUDED, SKIPPED = "included", "skipped"
ON, OFF = "on", "off"
# The old or new value of a dataset change that names prep's dataset.
PREP = "prep"

_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_CODE = re.compile(r"[A-Za-z0-9_-]{1,32}")
_UTC = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
_CHOICE_KEYS = ("skipped_questionnaires", "skipped_sections",
                "benchmark_fetch", "dataset")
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
    """The plan choices that plan.json holds. The defaults are the plan
    of c104cea: every questionnaire, every section, the benchmark fetch
    on, and the dataset of prep."""

    skipped_questionnaires: tuple[str, ...] = ()
    skipped_sections: tuple[str, ...] = ()
    benchmark_fetch: bool = True
    dataset: str | None = None
    history: tuple[dict, ...] = ()
    exists: bool = False

    def as_json(self) -> dict[str, Any]:
        """The choices part of plan.json (and of the agent's facts)."""
        return {"skipped_questionnaires": list(self.skipped_questionnaires),
                "skipped_sections": list(self.skipped_sections),
                "benchmark_fetch": self.benchmark_fetch,
                "dataset": self.dataset}


def slug(name: str) -> str:
    """The slug of a questionnaire file name (question_index.slugify),
    for example "lfs-refusal-sheet" for "LFS-Refusal-Sheet.pdf"."""
    import question_index  # noqa: PLC0415

    return question_index.slugify(name)


def _short_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


def questionnaire_keys(survey: Path | str,
                       paths: list[Path]) -> list[str]:
    """The key of each questionnaire in plan.json, in the order of
    ``paths``. The page and the plan agent both get the keys here.

    The key is the slug of the file name. Two rules make each key
    unique, and each key fits the slug check of the reader:

    * A name with no ASCII letter or digit has an empty slug. Its key
      is "q-" and the first 8 hex digits of the SHA-256 of the name.
    * Two files with one slug (for example LFS-Main.pdf and
      LFS_Main.pdf) each get "-" and the 8 hex digits of the name.
      Two files with one name in two folders then get "-" and the 8
      hex digits of the path relative to the survey folder.

    A new file with the same slug changes the key of the older file.
    A skip that plan.json holds for the old key then names no file,
    and the page shows the file as included.
    """
    survey = Path(survey).resolve()

    def relative(path: Path) -> str:
        try:
            return Path(path).resolve().relative_to(survey).as_posix()
        except ValueError:
            return Path(path).as_posix()

    keys = [slug(path.name) or "q-" + _short_hash(path.name)
            for path in paths]
    for source in (lambda path: path.name, relative):
        counts = Counter(keys)
        if all(count == 1 for count in counts.values()):
            break
        keys = [f"{key}-{_short_hash(source(path))}" if counts[key] > 1
                else key for key, path in zip(keys, paths)]
    return keys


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
    if not isinstance(choices, dict) or sorted(choices) != sorted(
            _CHOICE_KEYS):
        return "its choices do not have the four fields"
    if not _strings(choices["skipped_questionnaires"], _SLUG):
        return "skipped_questionnaires is not a list of slugs"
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
        skipped_questionnaires=tuple(choices["skipped_questionnaires"]),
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
    checks before it writes, then replaces plan.json in one step, and
    returns the choices that it reads back from the disk.
    """
    current = read(survey)
    entry = {"at_utc": utc_now(), "what": what, "item": item, "old": old,
             "new": new}
    held = {"version": VERSION,
            "choices": {
                "skipped_questionnaires": sorted(
                    set(choices.skipped_questionnaires)),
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
