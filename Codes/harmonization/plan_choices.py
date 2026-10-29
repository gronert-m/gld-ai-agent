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
harmonization step must get its dataset from it. It gives the path,
fingerprint and current file identity, so downstream code does not hash the
same large file again. ``confirmed_dataset_record`` and
``confirmed_dataset`` keep the earlier APIs.

CHANGED (2026-10-18, dataset record): the file decides. On the work laptop
a run stopped with "A trusted payload input is outside the survey folder:
assembled.dta", while the file was in its place. The owner, 2026-10-17: "I
think we're too strict, because obviously the assembled that data is
there... The record should just be automatically created from there." He
approved the plan with "Yes":

* Every step uses the canonical file, <prep folder>/assembly/assembled.dta
  (``canonical_dataset``). The reader no longer reads the saved path and no
  longer compares the file with the saved record.
* The dataset entry of plan.json is a record. ``save_current_dataset``
  (the yes of the plan page) writes it again from the canonical file and
  gives the change of the record, so the run shows one flag line.
* Two things stop: a missing canonical file (MISSING_DATASET) and a symlink
  or junction in its path. A file that changes during one read still stops.
* The checks of a path inside the survey compare file identity and the
  plain text of the paths (``same_place``, ``part_below``). Windows can give
  one folder in another form: another case, the \\\\?\\ prefix, or another
  root that leads to the same folder.

The plan agent of milestone 1 is gone, and with it the plan choices (a
skipped section, the benchmark fetch and a chosen dataset). A plan.json
of that time still loads: the reader ignores those fields.

No model call and no network call happens here.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
for _folder in (HERE, CODES / "readiness", CODES / "questionnaire_index"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import file_retry  # noqa: E402

FILE_NAME = "plan.json"
# The canonical assembled dataset below the prep folder (Added 2026-10-18,
# dataset record).
ASSEMBLED_PARTS = ("assembly", "assembled.dta")
# The one stop for a missing canonical file. It names the file and the step
# that makes it.
MISSING_DATASET = ("The assembled dataset {path} is missing. Run "
                   "harmonization-prep on this survey first.")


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


# The prefixes of the Windows extended form of a path, and their plain form.
_EXTENDED = (("\\\\?\\UNC\\", "\\\\"), ("\\\\?\\", ""),
             ("//?/UNC/", "//"), ("//?/", ""))


def plain_path(path: Path | str) -> Path:
    """The path without the Windows extended prefix (\\\\?\\ or
    \\\\?\\UNC\\). Added 2026-10-18 (dataset record): Windows can give the
    final path of one folder in this form."""
    text = os.fspath(path)
    for prefix, plain in _EXTENDED:
        if text.startswith(prefix):
            return Path(plain + text[len(prefix):])
    return Path(text)


def _identity(path: Path) -> tuple[int, int] | None:
    """(st_dev, st_ino) of an existing path, or None. An inode number of 0
    proves nothing (some network file systems give 0), so it gives None."""
    try:
        found = os.stat(path)
    except (OSError, ValueError):
        return None
    if not found.st_ino:
        return None
    return int(found.st_dev), int(found.st_ino)


def same_place(first: Path | str, second: Path | str) -> bool:
    """Whether two paths name one file or folder: the same plain text in the
    case rule of this system (os.path.normcase), or the same file identity
    (os.path.samefile compares the same st_dev and st_ino). Added 2026-10-18
    (dataset record)."""
    one, two = plain_path(first), plain_path(second)
    if os.path.normcase(os.path.abspath(one)) \
            == os.path.normcase(os.path.abspath(two)):
        return True
    found = _identity(one)
    return found is not None and found == _identity(two)


def part_below(path: Path | str, root: Path | str) -> Path | None:
    """The part of ``path`` below ``root``, or None when ``path`` is not
    inside ``root``. The ancestor of ``path`` that is ``root`` is found by
    ``same_place``, so another form of the same folder counts (/var and
    /private/var on macOS; another case, the \\\\?\\ prefix or a drive
    alias on Windows). Nothing is resolved, so a symlink inside ``root``
    stays visible to the caller. Added 2026-10-18 (dataset record)."""
    lexical = plain_path(os.path.abspath(plain_path(path)))
    top = plain_path(root)
    try:
        return lexical.relative_to(top)
    except ValueError:
        pass
    for ancestor in (lexical, *lexical.parents):
        if same_place(ancestor, top):
            return lexical.relative_to(ancestor)
    return None


def _inside(path: Path, root: Path) -> bool:
    """CHANGED (2026-10-18, dataset record): by ``part_below``. It compared
    the text of the two paths only."""
    return part_below(path, root) is not None


def _lexical_path_inside(path: Path, survey: Path, *, what: str) -> Path:
    """Check containment and links without following them first.

    CHANGED (2026-10-18, dataset record): the survey is found by
    ``part_below`` (text or file identity), and the path keeps its own form.
    It was rebuilt below the resolved survey. The link check of each part
    below the survey stays."""
    lexical = plain_path(os.path.abspath(plain_path(path)))
    # macOS exposes the same temporary folder through /var and /private/var;
    # Windows can expose one survey in another form. Find the lexical
    # ancestor that is the survey itself, then check the untouched path below
    # that ancestor. Resolving the whole candidate here would hide a
    # malicious symlink inside Work.
    relative = part_below(lexical, survey)
    if relative is None:
        raise DatasetError(f"The {what} is outside the survey folder.")
    current = lexical.parents[len(relative.parts) - 1] if relative.parts \
        else lexical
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
    """CHANGED (2026-10-18, dataset record): a missing file gives
    MISSING_DATASET, which says to run harmonization-prep."""
    lexical = _lexical_path_inside(Path(dataset), survey,
                                   what="confirmed dataset")
    try:
        resolved = lexical.resolve(strict=True)
    except OSError:
        raise DatasetError(MISSING_DATASET.format(path=lexical)) from None
    if not resolved.is_file() or not _inside(resolved, survey):
        raise DatasetError(MISSING_DATASET.format(path=lexical))
    return resolved


def plan_file(survey: Path | str) -> Path:
    """<Work>/harmonization/plan.json of the survey. Nothing is created
    here."""
    import question_index  # noqa: PLC0415

    return question_index.harmonization_folder(survey) / FILE_NAME


def canonical_dataset(survey: Path | str) -> Path:
    """<prep folder>/assembly/assembled.dta of the survey: the one file
    that every harmonization step uses. Nothing is read or created here.
    Added 2026-10-18 (dataset record): the file decides, not the text of
    the saved path."""
    import prep_paths  # noqa: PLC0415

    return prep_paths.prep_folder(survey).joinpath(*ASSEMBLED_PARTS)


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
    # CHANGED (2026-10-27, check audit): each yes writes through a unique
    # temporary name in the same folder. Before, the name was always
    # .plan.json.tmp, so a file left by a crash stopped every later yes
    # until the person deleted it. A link at the name is still refused, and
    # the "x" mode never opens a file that exists. Owner, 2026-10-26: "Stop
    # being so anal."
    temporary = path.with_name(
        f".{FILE_NAME}.{os.getpid()}.{secrets.token_hex(8)}.tmp")
    if _link_like(temporary):
        raise DatasetError(
            "The harmonization plan temporary file is a link."
        )
    try:
        with open(temporary, "x", encoding="utf-8") as handle:
            handle.write(json.dumps({"dataset": entry}, indent=1) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        file_retry.replace(temporary, path)
    finally:
        file_retry.remove(temporary)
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


def _saved_entry(survey: Path | str) -> tuple[bool, dict | None]:
    """(plan.json exists, its dataset entry or None). A plan.json that
    cannot be read, or that holds no valid entry, gives None. It never
    raises and never writes. Added 2026-10-18 (dataset record)."""
    try:
        plan, _survey = _safe_plan_path(survey, create_parent=False)
        held = json.loads(plan.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return False, None
    except (DatasetError, OSError, UnicodeDecodeError, ValueError):
        return True, None
    return True, _entry(held)


def confirmed_dataset_confirmation(
    survey_dir: Path | str,
) -> DatasetConfirmation:
    """Return the verified canonical dataset and its fingerprint.

    Every later harmonization step must get its dataset from this
    function, and from no other place. It hashes the canonical file
    (``canonical_dataset``) once, with the double read of
    ``_confirmed_fingerprint``. It raises DatasetError with one plain
    sentence that names the file: the file is missing, its path holds a
    symlink or junction, it cannot be read, or it kept changing during the
    read.

    CHANGED (2026-10-18, dataset record): it read the saved path of
    plan.json and stopped when plan.json was missing, held no dataset, or
    held another size or sha256. Now the file decides. The record of
    plan.json gives only its confirmation time, when it holds this file.
    The reader writes nothing; the yes of the plan page writes the record
    (``save_current_dataset``)."""
    try:
        survey = Path(survey_dir).resolve(strict=True)
    except OSError:
        raise DatasetError(
            f"The survey folder {survey_dir} does not exist.") from None
    dataset = canonical_dataset(survey)
    try:
        dataset = _safe_dataset_path(survey, dataset)
        size, sha256, signature = _confirmed_fingerprint(dataset)
    except DatasetChangedDuringRead:
        raise DatasetError(
            f"The confirmed dataset {dataset} was still changing while it "
            "was verified."
        ) from None
    except DatasetError:
        raise
    except OSError as error:
        raise DatasetError(f"The confirmed dataset {dataset} is "
                           f"not readable ({type(error).__name__}).") from None
    _exists, entry = _saved_entry(survey)
    same = entry is not None and (entry["bytes"], entry["sha256"]) \
        == (size, sha256) and same_place(entry["path"], dataset)
    return DatasetConfirmation(
        path=dataset,
        bytes=size,
        sha256=sha256,
        confirmed_at_utc=str(entry.get("confirmed_at_utc") or "")
        if same else "",
        stat_signature=signature,
    )


def save_current_dataset(
    survey: Path | str,
) -> tuple[DatasetConfirmation, dict | None]:
    """Write the record of the canonical dataset and give its change.

    Added 2026-10-18 (dataset record). The yes of the plan page calls it.
    It reads the old entry of plan.json, then ``save_dataset`` hashes the
    canonical file once and writes the entry again. The change is None when
    no plan.json existed (the first yes) or when the old entry holds the
    same file, size and sha256. Otherwise it is a value-free dict:

    * ``why``: "missing" (plan.json holds no valid entry), "changed" (other
      bytes or sha256) or "moved" (the same bytes in another place);
    * ``old``: the sha256 and bytes of the old entry (not for "missing");
    * ``new``: the sha256 and bytes of the file now.

    A path in another form of the same file is no change. A missing file
    and a link raise DatasetError, and plan.json stays as it is."""
    existed, old = _saved_entry(survey)
    token = save_dataset(survey, canonical_dataset(survey),
                         retain_confirmation=True)
    if not isinstance(token, DatasetConfirmation):  # pragma: no cover
        raise DatasetError("The assembled dataset confirmation could not "
                           "be retained.")
    new = {"sha256": token.sha256, "bytes": token.bytes}
    if not existed:
        return token, None
    if old is None:
        return token, {"why": "missing", "new": new}
    before = {"sha256": old["sha256"], "bytes": old["bytes"]}
    if before != new:
        return token, {"why": "changed", "old": before, "new": new}
    if not same_place(old["path"], token.path):
        return token, {"why": "moved", "old": before, "new": new}
    return token, None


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
