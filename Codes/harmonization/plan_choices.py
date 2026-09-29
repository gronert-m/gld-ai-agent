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

``confirmed_dataset_record`` is the one verifying reader. Every later
harmonization step must get its dataset from it. It gives the saved path and
the fingerprint it just checked, so downstream code does not hash the same
large file again. ``confirmed_dataset`` keeps the earlier path-only API.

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


def _link_like(path: Path) -> bool:
    junction = getattr(path, "is_junction", None)
    return path.is_symlink() or bool(junction and junction())


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _lexical_path_inside(path: Path, survey: Path, *, what: str) -> Path:
    """Check containment and links without following them first."""
    lexical = Path(os.path.abspath(path))
    try:
        relative = lexical.relative_to(survey)
    except ValueError:
        # macOS exposes the same temporary folder through /var and
        # /private/var; Windows can likewise expose one survey through a
        # mapped drive. Find the lexical ancestor that is the survey itself,
        # then retain the untouched path below that ancestor. Resolving the
        # whole candidate here would hide a malicious symlink inside Work.
        relative = None
        for ancestor in (lexical, *lexical.parents):
            try:
                if os.path.samefile(ancestor, survey):
                    relative = lexical.relative_to(ancestor)
                    break
            except OSError:
                continue
        if relative is None:
            raise DatasetError(
                f"The {what} is outside the survey folder."
            ) from None
        lexical = survey / relative
    current = survey
    for part in relative.parts:
        current = current / part
        if _link_like(current):
            raise DatasetError(
                f"The {what} path contains a symlink or junction."
            )
    return lexical


def _safe_plan_path(survey: Path | str, *, create_parent: bool) -> tuple[Path, Path]:
    """Return the canonical plan path without permitting linked output."""
    try:
        survey_root = Path(survey).resolve(strict=True)
    except OSError:
        raise DatasetError(f"The survey folder {survey} does not exist.") from None
    path = _lexical_path_inside(plan_file(survey_root), survey_root,
                                what="harmonization plan")
    if create_parent:
        path.parent.mkdir(parents=True, exist_ok=True)
        # Recheck after creation so a linked component cannot be accepted by
        # the write path merely because it did not exist on the first pass.
        path = _lexical_path_inside(path, survey_root,
                                    what="harmonization plan")
    resolved_parent = path.parent.resolve(strict=False)
    if not _inside(resolved_parent, survey_root):
        raise DatasetError(
            "The harmonization plan folder is outside the survey folder."
        )
    return path, survey_root


def _safe_dataset_path(survey: Path, dataset: Path | str) -> Path:
    lexical = _lexical_path_inside(Path(dataset), survey,
                                   what="confirmed dataset")
    try:
        resolved = lexical.resolve(strict=True)
    except OSError:
        raise DatasetError(f"The confirmed dataset {lexical} is missing.") from None
    if not resolved.is_file() or not _inside(resolved, survey):
        raise DatasetError(f"The confirmed dataset {lexical} is missing.")
    return resolved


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

    It validates the survey-confined input and output paths before reading or
    writing. A missing or linked dataset raises DatasetError and plan.json
    stays as it is.
    """
    path, survey_root = _safe_plan_path(survey, create_parent=True)
    safe_dataset = _safe_dataset_path(survey_root, dataset)
    size, sha256 = fingerprint(safe_dataset)
    entry = {"path": str(safe_dataset), "bytes": size, "sha256": sha256,
             "confirmed_at_utc": utc_now()}
    temporary = path.with_name("." + FILE_NAME + ".tmp")
    if temporary.exists() or _link_like(temporary):
        raise DatasetError(
            "The harmonization plan temporary file already exists."
        )
    try:
        with open(temporary, "x", encoding="utf-8") as handle:
            handle.write(json.dumps({"dataset": entry}, indent=1) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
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


def confirmed_dataset_record(survey_dir: Path | str) -> tuple[Path, dict]:
    """Return the verified dataset path and its saved fingerprint record.

    Every later harmonization step must get its dataset from this
    function, and from no other place. It returns the saved path only
    when the file still has the saved bytes and sha256. Otherwise it
    raises DatasetError with one plain sentence that names the file:
    plan.json is missing, cannot be read or holds no dataset, or the
    dataset is missing or changed.
    """
    plan, survey = _safe_plan_path(survey_dir, create_parent=False)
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
        dataset = _safe_dataset_path(survey, dataset)
        size, sha256 = fingerprint(dataset)
    except OSError:
        raise DatasetError(f"The confirmed dataset {dataset} is "
                           "missing.") from None
    if (size, sha256) != (entry["bytes"], entry["sha256"]):
        raise DatasetError(f"The confirmed dataset {dataset} changed after "
                           "the yes on the plan page.")
    return dataset, dict(entry)


def confirmed_dataset(survey_dir: Path | str) -> Path:
    """Return the verified confirmed dataset path.

    Every later harmonization step must get its dataset from this reader or
    from :func:`confirmed_dataset_record`, which returns the same verified path
    together with the fingerprint already checked here.

    ``confirmed_dataset_record`` is the payload builder's entry point because
    it also needs the fingerprint that was just checked.  Keeping this wrapper
    preserves the small path-only API used by the plan page and earlier code.
    """
    dataset, _entry_record = confirmed_dataset_record(survey_dir)
    return dataset
