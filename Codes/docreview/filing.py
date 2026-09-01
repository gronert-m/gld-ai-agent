"""Create the filing report and, in live mode, move approved documents.

This is the ninth and final stage of the ``docreview`` pipeline: intake,
readability, handover, classify, assemble, blocking, decide, review, filing.
It consumes only rows marked ``auto_file`` (the decision-stage recommendation
that permits filing). Dry-run records where each file would go without changing
the survey folder; live mode copies the file to its proposed name, verifies the
copy by SHA-256, and only then removes the original. Rows marked
``needs_human`` remain untouched.

The returned ``FilingReport`` tells ``run_full`` which moves were planned or
completed, whether blocking stopped the whole batch, and where a live batch
stopped after a per-file failure. This module refuses existing targets, cleans
up temporary or failed verification copies, and keeps completed moves in the
report if a later file fails.
"""
from __future__ import annotations

import os
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from vendored import sha256_file


class FilingError(RuntimeError):
    """Raised when a filing operation cannot be completed safely."""


class TargetExistsError(FilingError):
    """Raised when a destination path already exists (never overwrite)."""


class VerificationError(FilingError):
    """Raised when the landed file does not match the source by sha256."""


@dataclass
class FilingReport:
    """Outcome returned for one filing batch.

    ``records`` contains verified moves in live mode and planned moves in
    dry-run. ``halted`` means the blocking stage prevented every move.
    ``failed`` identifies the first row that could not be processed, while
    ``not_attempted`` names later automatic rows left in place after that stop.
    """

    mode: str  # "live" or "dry_run"
    halted: bool  # True only when blocking stopped the batch before filing.
    records: list[dict[str, Any]] = field(default_factory=list)
    # Set when one row cannot be processed. Shape:
    #   {"from_name": <src.name>, "original_path": <str>, "error": <message>}
    # Earlier successful records remain available for the audit.
    failed: dict[str, Any] | None = None
    # Automatic rows after ``failed`` are not tried and remain at their sources.
    not_attempted: list[str] = field(default_factory=list)

    @property
    def filed_files(self) -> set[str]:
        """Return source names whose live moves completed and were verified."""
        return {
            r["from_name"]
            for r in self.records
            if r.get("verified") is True
        }


def reserve_target(dst: Path | str) -> None:
    """Raise ``TargetExistsError`` rather than replace an existing target."""
    dst = Path(dst)
    if dst.exists():
        raise TargetExistsError(f"Target already exists, refusing to overwrite: {dst}")


# Keep copying behind one function so tests can verify the corruption path.
def _copy_file(src: Path, tmp: Path) -> None:
    shutil.copyfile(src, tmp)


def file_one(src: Path | str, dst: Path | str) -> dict[str, Any]:
    """File one document with copy, reserve, verify, and remove safeguards.

    The returned record contains the source and target paths and names, a true
    ``verified`` flag, and matching source and target hashes. A missing source
    or existing target raises ``FilingError`` before the source is changed. If
    verification fails, the new target is removed, the source is kept, and
    ``VerificationError`` stops the caller's batch.
    """
    src = Path(src)
    dst = Path(dst)

    # Confirm there is a source to preserve and no existing target to replace
    # before creating the destination folder or temporary copy.
    if not src.is_file():
        raise FilingError(f"Source file not found: {src}")

    reserve_target(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)

    # Hash the original before copying so the landed file can be checked while
    # the original still exists.
    from_hash = sha256_file(src)

    # Create the temporary file beside the target. This keeps final placement
    # on the same filesystem, where the rename is atomic.
    handle_fd, tmp_name = tempfile.mkstemp(
        dir=str(dst.parent), prefix=f".{dst.name}.", suffix=".tmp"
    )
    os.close(handle_fd)
    tmp = Path(tmp_name)

    try:
        # Copy into the temporary path and flush it before making it visible at
        # the final name. Recheck the target immediately before placement.
        _copy_file(src, tmp)
        with open(tmp, "rb") as fh:
            fh.flush()
            os.fsync(fh.fileno())
        reserve_target(dst)
        os.rename(tmp, dst)
    except Exception:
        # A failed copy or placement should not leave a temporary file behind.
        if tmp.exists():
            tmp.unlink()
        raise

    # Compare hashes before deleting the source. A mismatch removes only the
    # destination created by this call, leaving the original available.
    to_hash = sha256_file(dst)
    if to_hash != from_hash:
        if dst.exists():
            dst.unlink()
        raise VerificationError(
            f"Verification failed for {src} -> {dst}: "
            f"source sha256 {from_hash} != landed sha256 {to_hash}; source kept."
        )

    # The matching destination is now the durable copy, so removing the source
    # completes the rename-and-move operation.
    src.unlink()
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
    """Return the relative destination path used under the survey root."""
    return destination.strip().strip("/")


def run_filing(
    rows: list[dict[str, Any]],
    blocking_halt: bool,
    doc_root: Path | str,
    live: bool,
) -> FilingReport:
    """Process the batch's ``auto_file`` rows and return a ``FilingReport``.

    ``doc_root`` is the survey root, the parent of the survey ``Doc`` folder.
    Each row's review-stage destination and proposed filename are joined below
    that root. A blocking halt returns an empty report before any row is
    considered. Dry-run records intended moves with empty verification fields;
    live mode calls ``file_one`` in row order.

    The first malformed row or live filing error stops the batch without
    discarding earlier records. The error is captured in ``failed`` instead of
    escaping so ``run_full`` can write an audit of partial progress, and later
    automatic rows are listed in ``not_attempted``.
    """
    doc_root = Path(doc_root)
    mode = "live" if live else "dry_run"
    report = FilingReport(mode=mode, halted=bool(blocking_halt))

    # A run-level blocking condition forbids every move. Return immediately so
    # live and dry-run reports agree that no file was considered for filing.
    if blocking_halt:
        return report

    # Build the ordered worklist from approved rows only. Keeping the order
    # lets the report identify exactly which later files a failure skipped.
    auto_rows = [r for r in rows if r.get("recommended_action") == "auto_file"]

    for idx, row in enumerate(auto_rows):
        src = Path(row["original_path"])
        destination = _dest_bare(str(row.get("destination") or ""))
        proposed = str(row.get("proposed_filename") or "")
        # A move without both target fields cannot be audited reliably. Record
        # it as the batch's first failure and leave this and later sources alone.
        if not destination or not proposed:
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

        # Dry-run records the same source and destination names a live run would
        # use, but leaves verification and hashes empty because no copy occurs.
        if not live:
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

        # Live mode reserves once at the batch boundary, then ``file_one``
        # rechecks around its copy. Stop on the first filing or I/O error so no
        # later row can move after the audit outcome becomes uncertain.
        try:
            reserve_target(dst)
            record = file_one(src, dst)
        except (FilingError, OSError) as exc:
            # Capture expected safety and filesystem failures in the report.
            # ``file_one`` never requests source removal before verification.
            report.failed = {
                "from_name": src.name,
                "original_path": str(src),
                "error": str(exc),
            }
            report.not_attempted = [
                Path(r["original_path"]).name for r in auto_rows[idx + 1:]
            ]
            break
        # Append only completed, hash-verified moves. These records remain true
        # even if a later file stops the batch.
        report.records.append(record)

    return report
