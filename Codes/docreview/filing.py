"""Step 2.9 - Filing (the WRITE PATH).

This is the only module that MOVES survey files. It renames each ``auto_file``
document into its Doc subfolder using a safe copy -> verify -> remove sequence,
and it never overwrites an existing file.

Safety contract (workplan section 34):
  * Copy the source to a temp file in the destination folder.
  * Atomically rename the temp file into place; never overwrite an existing
    target (reserve_target guards this on both sides of the copy).
  * Verify by sha256 that the landed file matches the source.
  * Only then remove the source. If verification fails, the source is left in
    place and the batch stops.

Dry-run is the default at the runner level; ``run_filing(..., live=False)``
computes and reports the intended moves but touches nothing on disk.
"""
from __future__ import annotations

import os
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from vendored import locked_file_message, sha256_file


class FilingError(RuntimeError):
    """Raised when a filing operation cannot be completed safely."""


class TargetExistsError(FilingError):
    """Raised when a destination path already exists (never overwrite)."""


class VerificationError(FilingError):
    """Raised when the landed file does not match the source by sha256."""


@dataclass
class FilingReport:
    mode: str  # "live" | "dry_run"
    halted: bool  # True only when the whole batch was halted (blocking_halt)
    records: list[dict[str, Any]] = field(default_factory=list)
    # Set when a live per-file filing failed mid-batch. Shape:
    #   {"from_name": <src.name>, "original_path": <str>, "error": <message>}
    # None when no per-file failure occurred.
    failed: dict[str, Any] | None = None
    # Source file names of the auto_file rows that were NOT attempted because a
    # per-file failure stopped the batch first. Left in place, unrecorded as
    # filed. Empty unless a per-file failure occurred.
    not_attempted: list[str] = field(default_factory=list)

    @property
    def filed_files(self) -> set[str]:
        """Names of source files that were actually filed (verified)."""
        return {
            r["from_name"]
            for r in self.records
            if r.get("verified") is True
        }


def reserve_target(dst: Path | str) -> None:
    """Refuse to file onto an existing path.

    Raises TargetExistsError if ``dst`` already exists. This is the single
    guard that makes filing non-destructive: we never overwrite.
    """
    dst = Path(dst)
    if dst.exists():
        raise TargetExistsError(f"Target already exists, refusing to overwrite: {dst}")


# Indirection so tests can simulate a corrupted copy without patching stdlib.
def _copy_file(src: Path, tmp: Path) -> None:
    shutil.copyfile(src, tmp)


def file_one(src: Path | str, dst: Path | str) -> dict[str, Any]:
    """Safely file one document from ``src`` to ``dst``.

    Copy src to a temp file, atomically rename it into ``dst`` (never
    overwriting), verify by sha256 that ``dst`` matches ``src``, then remove
    ``src``. Returns a record:
        {from, to, from_name, to_name, verified: True, from_hash, to_hash}

    On a verification mismatch the source is NOT removed; the just-created
    (bad) destination is cleaned up and a VerificationError is raised so the
    batch can stop and a human can look.
    """
    src = Path(src)
    dst = Path(dst)

    if not src.is_file():
        raise FilingError(f"Source file not found: {src}")

    # Never overwrite: guard before we do any work.
    reserve_target(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)

    from_hash = sha256_file(src)

    handle_fd, tmp_name = tempfile.mkstemp(
        dir=str(dst.parent), prefix=f".{dst.name}.", suffix=".tmp"
    )
    os.close(handle_fd)
    tmp = Path(tmp_name)

    try:
        _copy_file(src, tmp)
        # Flush the copy to disk before the rename. The handle is opened
        # WRITABLE ("rb+", which never truncates) because os.fsync maps to
        # _commit on Windows, and _commit rejects a read-only descriptor
        # with EBADF. Opened "rb", this line filed nothing on the first
        # real Windows run while every POSIX test passed, because POSIX
        # allows fsync on a read-only fd and Windows does not.
        with open(tmp, "rb+") as fh:
            os.fsync(fh.fileno())
        # Re-check right before the rename; still never overwrite.
        reserve_target(dst)
        os.rename(tmp, dst)
    except Exception:
        if tmp.exists():
            tmp.unlink()
        raise

    # Verify the landed file byte-for-byte via sha256. Source still present.
    to_hash = sha256_file(dst)
    if to_hash != from_hash:
        # Do NOT remove the source. Clean up our own bad destination so the
        # tree is left with the original intact, then stop the batch.
        if dst.exists():
            dst.unlink()
        raise VerificationError(
            f"Verification failed for {src} -> {dst}: "
            f"source sha256 {from_hash} != landed sha256 {to_hash}; source kept."
        )

    try:
        src.unlink()
    except PermissionError:
        # The verified copy already landed; only the original could not
        # be removed. Saying WHO holds it beats a Windows error code,
        # and the next doc-check run offers to archive the leftover
        # copy, since its bytes now match a filed file.
        raise FilingError(
            f"a verified copy landed at {dst.name}, but "
            + locked_file_message(src))
    return {
        "from": str(src),
        "to": str(dst),
        "from_name": src.name,
        "to_name": dst.name,
        "verified": True,
        "from_hash": from_hash,
        "to_hash": to_hash,
    }


def _dest_bare(destination: str) -> str:
    """'Doc/Questionnaires' -> 'Doc/Questionnaires' (kept as a relative path)."""
    return destination.strip().strip("/")


def run_filing(
    rows: list[dict[str, Any]],
    blocking_halt: bool,
    doc_root: Path | str,
    live: bool,
) -> FilingReport:
    """File every ``auto_file`` row, or report the intended moves in dry-run.

    * If ``blocking_halt`` is True: file NOTHING. Everything stays in place.
    * Otherwise, for each row whose ``recommended_action`` is ``auto_file``:
        dst = doc_root / <destination> / <proposed_filename>
        reserve_target(dst); file_one(src, dst)
      Rows marked ``needs_human`` are left untouched.
    * On the FIRST live per-file failure, stop attempting further files and
      leave the remaining files in place. The failure is CAUGHT here (not
      raised out of the batch) so partial progress and the failure are both
      reported: ``report.failed`` carries the failing file and its error
      message, ``report.records`` still holds the files filed before it, and
      ``report.not_attempted`` lists the auto_file files left untouched.
    * In dry-run (live=False), compute and report the intended moves but move
      nothing.

    Returns a FilingReport whose ``records`` mirror the filed (or would-be
    filed) documents.
    """
    doc_root = Path(doc_root)
    mode = "live" if live else "dry_run"
    report = FilingReport(mode=mode, halted=bool(blocking_halt))

    if blocking_halt:
        # The batch halted: nothing moves, no records.
        return report

    # The auto_file rows, in order, so we can list the ones left unattempted
    # after a mid-batch failure.
    auto_rows = [r for r in rows if r.get("recommended_action") == "auto_file"]

    for idx, row in enumerate(auto_rows):
        src = Path(row["original_path"])
        destination = _dest_bare(str(row.get("destination") or ""))
        proposed = str(row.get("proposed_filename") or "")
        if not destination or not proposed:
            # Recorded like every other per-file failure, NOT raised out of the
            # batch. Raising here would escape past the caller's report and
            # leave any file already moved on this run renamed on disk with no
            # audit entry naming it. Nothing is lost either way, but a move with
            # no audit trail is the one outcome this pipeline must not produce.
            report.failed = {
                "from_name": src.name,
                "original_path": str(src),
                "error": (
                    "Auto-file row missing destination/proposed name: "
                    f"{row.get('original_filename')!r}"
                ),
            }
            report.not_attempted = [
                Path(r["original_path"]).name for r in auto_rows[idx + 1:]
            ]
            break
        dst = doc_root / destination / proposed

        if not live:
            # Dry-run: report the intended move, touch nothing.
            report.records.append({
                "from": str(src),
                "to": str(dst),
                "from_name": src.name,
                "to_name": dst.name,
                "verified": None,
                "from_hash": None,
                "to_hash": None,
            })
            continue

        # Live: reserve then file. On the FIRST failure we stop attempting more
        # files, but we do NOT let the exception escape: we record the failure
        # and the files not attempted, so the caller can still write an honest
        # audit trail and outputs. file_one keeps the failed source in place.
        try:
            reserve_target(dst)
            record = file_one(src, dst)
        except (FilingError, OSError) as exc:
            # Catch real I/O errors (full disk, permission denied) too, not just
            # our own FilingError. file_one only removes the source AFTER a
            # verified copy, so on any failure here the source is still in place.
            report.failed = {
                "from_name": src.name,
                "original_path": str(src),
                "error": str(exc),
            }
            report.not_attempted = [
                Path(r["original_path"]).name for r in auto_rows[idx + 1:]
            ]
            break
        report.records.append(record)

    return report
