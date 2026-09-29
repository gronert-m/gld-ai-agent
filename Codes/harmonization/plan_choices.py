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

``confirmed_dataset_confirmation`` is the verifying reader. Every later
harmonization step must get its dataset from it. It gives the saved path,
fingerprint and current file identity, so downstream code does not hash the
same large file again. ``confirmed_dataset_record`` and
``confirmed_dataset`` keep the earlier APIs.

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


class DatasetError(Exception):
    """The confirmed dataset cannot be used. The message is one plain
    sentence that names the file."""


class DatasetChangedDuringRead(OSError):
    """The dataset's identity or version changed during one complete read."""


class DatasetContentChanged(OSError):
    """The dataset's bytes no longer match its confirmed fingerprint."""


FileStatSignature = tuple[int, int, int, int, int]


@dataclass(frozen=True)
class DatasetConfirmation:
    """One in-process proof of a fully hashed, unchanged dataset.

    The token is deliberately not written to disk.  The saved plan keeps the
    durable bytes and SHA-256 record; this token also retains the file identity
    observed immediately before and after that hash so the next stage can
    avoid hashing a large ``assembled.dta`` a second time in the same run.
    """

    path: Path
    bytes: int
    sha256: str
    confirmed_at_utc: str
    stat_signature: FileStatSignature

    def record(self) -> dict[str, Any]:
        return {
            "path": str(self.path),
            "bytes": self.bytes,
            "sha256": self.sha256,
            "confirmed_at_utc": self.confirmed_at_utc,
        }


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


def _stat_signature(value: os.stat_result) -> FileStatSignature:
    return (
        int(value.st_dev),
        int(value.st_ino),
        int(value.st_size),
        int(value.st_mtime_ns),
        int(value.st_ctime_ns),
    )


def dataset_stat_signature(path: Path | str) -> FileStatSignature:
    """Return the cheap identity used around each trusted dataset read."""
    return _stat_signature(Path(path).stat())


def _same_cross_api_snapshot(
    path_stat: FileStatSignature,
    handle_stat: FileStatSignature,
) -> bool:
    """Compare one path stat with one handle stat without Windows ``ctime``.

    CPython 3.14 on Windows can expose creation time through ``stat(path)``
    and change time through ``fstat(handle)`` for the same NTFS file.  The
    object identity, size and modification time still describe the same
    snapshot.  Path-to-path and handle-to-handle comparisons below retain the
    full signature, including ``ctime``, so a real change during the read is
    still detected.
    """
    return path_stat[:4] == handle_stat[:4]


def _fingerprint_with_signature(
    path: Path | str,
) -> tuple[int, str, FileStatSignature]:
    """Hash one stable path and retain the identity on both sides of the read."""
    candidate = Path(path)
    before_path = dataset_stat_signature(candidate)
    digest = hashlib.sha256()
    size = 0
    with candidate.open("rb") as handle:
        before_handle = _stat_signature(os.fstat(handle.fileno()))
        if not _same_cross_api_snapshot(before_path, before_handle):
            raise DatasetChangedDuringRead(
                "file identity changed before hashing"
            )
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
            size += len(block)
        after_handle = _stat_signature(os.fstat(handle.fileno()))
    after_path = dataset_stat_signature(candidate)
    if before_path != after_path or before_handle != after_handle \
            or not _same_cross_api_snapshot(before_path, before_handle) \
            or not _same_cross_api_snapshot(after_path, after_handle) \
            or size != after_path[2]:
        raise DatasetChangedDuringRead(
            "file identity changed while hashing"
        )
    return size, digest.hexdigest(), after_path


def fingerprint(path: Path | str) -> tuple[int, str]:
    """The size in bytes and the sha256 of a file. OSError when the file
    cannot be read."""
    size, sha256, _signature = _fingerprint_with_signature(path)
    return size, sha256


def _confirmed_fingerprint(
    path: Path | str,
) -> tuple[int, str, FileStatSignature]:
    """Hash a confirmed dataset, retrying one transient metadata transition.

    Opening a Files On-Demand or network-backed file can hydrate it and change
    metadata during the first read.  A second complete, stable read is safe to
    accept.  Continued change is rejected.  Ordinary I/O failures are never
    retried or mislabeled as a data change.
    """
    for attempt in range(2):
        try:
            return _fingerprint_with_signature(path)
        except DatasetChangedDuringRead:
            if attempt:
                raise
    raise AssertionError("unreachable dataset fingerprint retry")


def verified_dataset_signature(
    path: Path | str,
    *,
    expected_bytes: int,
    expected_sha256: str,
    expected_signature: FileStatSignature,
) -> FileStatSignature:
    """Return a current signature, rehashing only after metadata drift.

    The ordinary path is one cheap stat.  If OneDrive or another filesystem
    changes metadata, a content hash distinguishes an unchanged file from a
    same-size data edit.  Callers can then carry the refreshed signature into
    their next guarded read.
    """
    current = dataset_stat_signature(path)
    if current == expected_signature:
        return current
    size, sha256, signature = _confirmed_fingerprint(path)
    if (size, sha256) != (expected_bytes, expected_sha256):
        raise DatasetContentChanged(
            "dataset bytes differ from the confirmed fingerprint"
        )
    return signature


def save_dataset(
    survey: Path | str,
    dataset: Path | str,
    *,
    retain_confirmation: bool = False,
) -> dict | DatasetConfirmation:
    """Save the dataset as the confirmed dataset of the survey.

    The default return is the saved entry. ``retain_confirmation=True``
    returns the same record plus its in-process file identity. This is the one
    writer of plan.json.

    It validates the survey-confined input and output paths before reading or
    writing. A missing or linked dataset raises DatasetError and plan.json
    stays as it is.
    """
    path, survey_root = _safe_plan_path(survey, create_parent=True)
    safe_dataset = _safe_dataset_path(survey_root, dataset)
    try:
        size, sha256, signature = _confirmed_fingerprint(safe_dataset)
    except DatasetChangedDuringRead:
        raise DatasetError(
            f"The confirmed dataset {safe_dataset} was still changing after "
            "a second read. No payload or model request started; nothing was "
            "billed."
        ) from None
    except OSError as error:
        raise DatasetError(
            f"The confirmed dataset {safe_dataset} could not be read "
            f"({type(error).__name__}). No payload or model request started; "
            "nothing was billed."
        ) from None
    confirmed_at = utc_now()
    entry = {"path": str(safe_dataset), "bytes": size, "sha256": sha256,
             "confirmed_at_utc": confirmed_at}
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
    if retain_confirmation:
        return DatasetConfirmation(
            path=safe_dataset,
            bytes=size,
            sha256=sha256,
            confirmed_at_utc=confirmed_at,
            stat_signature=signature,
        )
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


def confirmed_dataset_confirmation(
    survey_dir: Path | str,
) -> DatasetConfirmation:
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
        size, sha256, signature = _confirmed_fingerprint(dataset)
    except DatasetChangedDuringRead:
        raise DatasetError(
            f"The confirmed dataset {dataset} was still changing while it "
            "was verified."
        ) from None
    except OSError as error:
        raise DatasetError(f"The confirmed dataset {dataset} is "
                           f"not readable ({type(error).__name__}).") from None
    if (size, sha256) != (entry["bytes"], entry["sha256"]):
        raise DatasetError(f"The confirmed dataset {dataset} changed after "
                           "the yes on the plan page.")
    return DatasetConfirmation(
        path=dataset,
        bytes=size,
        sha256=sha256,
        confirmed_at_utc=str(entry.get("confirmed_at_utc") or ""),
        stat_signature=signature,
    )


def confirmed_dataset_record(survey_dir: Path | str) -> tuple[Path, dict]:
    """Return the verified path and durable record, hashing the file once."""
    confirmation = confirmed_dataset_confirmation(survey_dir)
    return confirmation.path, confirmation.record()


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
