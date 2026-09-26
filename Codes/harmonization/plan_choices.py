"""The confirmed dataset of `harmonization "<folder>"`: one writer, one reader.

The owner ruled on 2026-09-26: "Make sure we save that dataset location
and the harmonization will only use that dataset." A yes on the plan
page saves the assembled dataset that the page shows. It goes in one
file, <Work>/harmonization/plan.json (the numbers here are invented):

    {
      "dataset": {
        "path": "/.../Work/harmonization-prep/assembly/assembled.dta",
        "bytes": 48213377,
        "sha256": "9f2c...",
        "confirmed_at_utc": "2026-09-26T10:02:11Z"
      }
    }

``save_dataset`` is the one writer. It writes a temporary file beside
plan.json and replaces plan.json with it in one step. It writes no
other file, and it creates <Work>/harmonization when it does not exist.

``confirmed_dataset`` is the one reader. Every later harmonization step
must get its dataset from it. It gives the saved path only while the
file still has the saved size and sha256.

The plan agent of milestone 1 is gone, and with it the plan choices (a
skipped section, the benchmark fetch and a chosen dataset). A plan.json
of that time still loads: the reader ignores those fields.

No model call and no network call happens here.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
for _folder in (CODES / "readiness", CODES / "questionnaire_index"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

FILE_NAME = "plan.json"


class DatasetError(Exception):
    """The confirmed dataset cannot be used. The message is one plain
    sentence that names the file."""


def plan_file(survey: Path | str) -> Path:
    """<Work>/harmonization/plan.json of the survey. Nothing is created
    here."""
    import question_index  # noqa: PLC0415

    return question_index.harmonization_folder(survey) / FILE_NAME


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fingerprint(path: Path | str) -> tuple[int, str]:
    """The size in bytes and the sha256 of a file. OSError when the file
    cannot be read."""
    digest = hashlib.sha256()
    size = 0
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
            size += len(block)
    return size, digest.hexdigest()


def save_dataset(survey: Path | str, dataset: Path | str) -> dict:
    """Save the dataset as the confirmed dataset of the survey, and return
    the saved entry. The one writer of plan.json.

    It reads the dataset first, so a missing dataset raises OSError and
    plan.json stays as it is.
    """
    size, sha256 = fingerprint(dataset)
    entry = {"path": str(dataset), "bytes": size, "sha256": sha256,
             "confirmed_at_utc": utc_now()}
    path = plan_file(survey)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name("." + FILE_NAME + ".tmp")
    try:
        temporary.write_text(json.dumps({"dataset": entry}, indent=1) + "\n",
                             encoding="utf-8")
        os.replace(temporary, path)
    finally:
        try:
            temporary.unlink()
        except OSError:
            pass
    return entry


def _entry(held: object) -> dict | None:
    """The saved dataset entry of the parsed file, or None."""
    entry = held.get("dataset") if isinstance(held, dict) else None
    if not isinstance(entry, dict):
        return None
    size = entry.get("bytes")
    if not (isinstance(entry.get("path"), str) and entry["path"]
            and isinstance(size, int) and not isinstance(size, bool)
            and isinstance(entry.get("sha256"), str)):
        return None
    return entry


def confirmed_dataset(survey_dir: Path | str) -> Path:
    """The dataset that the owner confirmed with yes on the plan page.

    Every later harmonization step must get its dataset from this
    function, and from no other place. It returns the saved path only
    when the file still has the saved bytes and sha256. Otherwise it
    raises DatasetError with one plain sentence that names the file:
    plan.json is missing, cannot be read or holds no dataset, or the
    dataset is missing or changed.
    """
    plan = plan_file(survey_dir)
    try:
        held = json.loads(plan.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise DatasetError(f"The plan file {plan} does not exist, so no "
                           "dataset is confirmed.") from None
    except (OSError, UnicodeDecodeError, ValueError):
        raise DatasetError(f"The plan file {plan} cannot be read, so no "
                           "dataset is confirmed.") from None
    entry = _entry(held)
    if entry is None:
        raise DatasetError(f"The plan file {plan} holds no confirmed "
                           "dataset.")
    dataset = Path(entry["path"])
    try:
        size, sha256 = fingerprint(dataset)
    except OSError:
        raise DatasetError(f"The confirmed dataset {dataset} is "
                           "missing.") from None
    if (size, sha256) != (entry["bytes"], entry["sha256"]):
        raise DatasetError(f"The confirmed dataset {dataset} changed after "
                           "the yes on the plan page.")
    return dataset
