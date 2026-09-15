"""Retry saved mailbox results without running their pipeline commands again.

Commit recovery can run before a pull: a failed prior commit may have left
finished result files staged, which would prevent a rebase. Push recovery is
separate so the watcher can first reconcile its branch with the other machine.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path, PurePosixPath


@dataclass(frozen=True)
class DeliveryResult:
    ok: bool
    error: str = ""
    result_ids: tuple[str, ...] = ()
    committed: bool = False
    pushed: bool = False
    ahead: int | None = None


_ACTIVE_STATES = {"running", "pending", "queued", "starting", "in_progress"}
_FINAL_STATES = {"completed", "complete", "finished", "failed", "interrupted",
                 "refused", "timed_out", "cancelled", "canceled", "error"}
_LOCAL_LOGS = {"console.local.log", "watcher.local.log", "progress.local.json", ".status.json.tmp"}


def _finished(status: object) -> bool:
    if not isinstance(status, dict) or not status:
        return False
    state = status.get("state")
    if state is not None:
        if not isinstance(state, str) or state.lower() in _ACTIVE_STATES:
            return False
        if state.lower() not in _FINAL_STATES:
            return False
        # A final state is written only after the streaming child has stopped.
        # Require its timestamp as well, so an unfinished snapshot cannot ship.
        if not _valid_time(status.get("finished_at")):
            return False
    elif status.get("finished_at") is not None and not _valid_time(status["finished_at"]):
        return False
    code = status.get("exit_code")
    return ((isinstance(code, int) and not isinstance(code, bool))
            or any(isinstance(status.get(key), str) and status[key].strip()
                   for key in ("error", "refused"))
            or status.get("timed_out") is True)


def _valid_time(value: object) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def _completed_folders(repo: Path, results_dir: Path) -> dict[str, str]:
    """Map each finished result's repository-relative folder to its run id."""
    repo = repo.resolve()
    results_dir = results_dir.resolve()
    results_dir.relative_to(repo)
    if not results_dir.exists():
        return {}
    found = {}
    for folder in sorted(results_dir.iterdir()):
        if folder.is_symlink() or not folder.is_dir():
            continue
        status_file = folder / "status.json"
        if status_file.is_symlink():
            continue
        try:
            # Status is a small bookkeeping record, not a pipeline artifact.
            if status_file.stat().st_size > 1024 * 1024:
                continue
            status = json.loads(status_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if _finished(status):
            found[folder.relative_to(repo).as_posix()] = folder.name
    return found


def _changed_paths(output: str, folders: dict[str, str]) -> dict[str, tuple[str, bool]]:
    """Select literal changed filenames from Git's NUL-delimited status."""
    records = iter(output.split("\0"))
    selected = {}

    def select(path, needs_add):
        parts = PurePosixPath(path).parts
        if not parts or parts[-1] in _LOCAL_LOGS or "local_reports" in parts:
            return
        for folder, run_id in folders.items():
            if path.startswith(folder + "/"):
                selected[path] = (run_id, needs_add)
                return

    for record in records:
        if not record:
            continue
        if len(record) < 4 or record[2] != " ":
            raise ValueError("Git returned an unreadable file-status record")
        # A staged deletion is already absent from the index, so git add of
        # that literal filename would fail. Its deletion still enters commit.
        select(record[3:], record[0] != "D")
        if "R" in record[:2] or "C" in record[:2]:
            # -z reports destination first, followed by the original pathname.
            # The original may be unrelated work outside this result folder.
            original = next(records, None)
            if original is not None:
                select(original, False)
    return selected


def commit_saved_results(repo: Path, results_dir: Path, *, git_capture, git,
                         stage_machine_log=None, settle_machine_log=None,
                         message_prefix: str = "Run results") -> DeliveryResult:
    """Commit changed finished results, leaving unrelated staged work intact.

    ``git_capture(*args)`` returns a CompletedProcess-like object; ``git``
    returns an exit code. Optional machine-log callbacks use the watcher's
    existing staged object with a ``path`` attribute and ``settle(obj, bool)``.
    No pipeline, pull, or push is invoked here. A failed commit leaves the
    results available for this same recovery scan on the next tick.
    """
    staged = None
    committed = False
    ids: tuple[str, ...] = ()
    phase = "commit saved results"
    try:
        try:
            repo = Path(repo).resolve()
            folders = _completed_folders(repo, Path(results_dir))
            if not folders:
                return DeliveryResult(True)
            done = git_capture("--literal-pathspecs", "status", "--porcelain=v1", "-z",
                               "--untracked-files=all", "--", *folders)
            if done.returncode != 0:
                return DeliveryResult(False, "Could not inspect saved result changes (git status failed).")
            paths = _changed_paths(done.stdout or "", folders)
            if not paths:
                return DeliveryResult(True)
            ids = tuple(sorted({value[0] for value in paths.values()}))
            intended = list(paths)
            to_add = [path for path, (_, needs_add) in paths.items() if needs_add]
            if stage_machine_log is not None:
                staged = stage_machine_log()
                if staged is not None:
                    machine_path = Path(staged.path).resolve().relative_to(repo).as_posix()
                    intended.append(machine_path)
                    to_add.append(machine_path)
            # Explicit filenames preserve gitignored local logs, even when a
            # local log happened to be tracked in an older checkout.
            if to_add and git("--literal-pathspecs", "add", "--", *to_add) != 0:
                return DeliveryResult(False, "Could not stage saved results (git add failed).", ids)
            message = f"{message_prefix}: {', '.join(ids)}"[:200]
            committed = git("--literal-pathspecs", "commit", "--only", "-m", message,
                            "--", *intended) == 0
            if not committed:
                return DeliveryResult(False, "Saved results remain local (git commit failed); they will be retried.", ids)
            return DeliveryResult(True, result_ids=ids, committed=True)
        finally:
            if staged is not None and settle_machine_log is not None:
                phase = "settle the watcher log"
                settle_machine_log(staged, committed)
    except Exception as exc:
        return DeliveryResult(False, f"Could not {phase}: {type(exc).__name__}: {exc}",
                              ids, committed=committed)


def push_pending_commits(*, git_capture, push) -> DeliveryResult:
    """Retry unpushed commits even when there are no new requests or log lines."""
    try:
        done = git_capture("rev-list", "--count", "@{u}..HEAD")
        if done.returncode != 0:
            return DeliveryResult(False, "Could not check pending delivery (git upstream query failed).")
        ahead = int((done.stdout or "").strip())
        if ahead < 0:
            raise ValueError("negative ahead count")
        if ahead == 0:
            return DeliveryResult(True, ahead=0)
        code = push()
        if code != 0:
            return DeliveryResult(False, "Saved results remain local (git push failed); delivery will be retried.",
                                  ahead=ahead)
        return DeliveryResult(True, pushed=True, ahead=ahead)
    except Exception as exc:
        return DeliveryResult(False, f"Could not deliver saved commits: {type(exc).__name__}: {exc}")
