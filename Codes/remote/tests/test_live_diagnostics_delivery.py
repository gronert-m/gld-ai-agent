"""Local bare-remotes prove diagnostics cannot rewrite a live checkout."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

from test_progress_delivery import mailbox  # noqa: F401 - shared real Git fixture

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import watch_and_run as watcher


DIAGNOSTIC = "runs/diagnostics/requests/one.json"
STATUS = "runs/results/live/status.json"
CONSOLE = "runs/results/live/console.log"
CODE = "Codes/child.py"


@pytest.fixture
def live_box(mailbox, monkeypatch):
    box = mailbox
    code = box.sender / CODE
    code.parent.mkdir()
    code.write_text("print('unchanged child code')\n")
    box.git(box.sender, "add", "--", CODE)
    box.git(box.sender, "commit", "-q", "-m", "Seed child code")
    box.git(box.sender, "push", "-q")
    box.git(box.worker, "pull", "--ff-only", "-q")
    for name, value in {
        "REPO": box.worker, "RESULTS": box.worker / "runs/results",
        "HEARTBEAT": box.worker / "runs/.last_tick.txt",
        "WATCHER_LOG": box.worker / "runs/watcher.log",
    }.items():
        monkeypatch.setattr(watcher, name, value)
    tick = watcher._Tick()
    tick.publish_progress = tick.progress_git = True
    monkeypatch.setattr(watcher, "_tick", tick)
    box.folder = box.worker / "runs/results/live"
    box.folder.mkdir(parents=True)
    return box


def save_snapshot(box, number, *, completed=False):
    (box.worker / STATUS).write_text(json.dumps({
        "state": "completed" if completed else "running", "sequence": number,
        **({"exit_code": 0} if completed else {}),
    }))
    (box.worker / CONSOLE).write_text(f"observed output {number}\n")


def commit_snapshot(box):
    box.git(box.worker, "add", "--", STATUS, CONSOLE)
    box.git(box.worker, "commit", "--only", "-q", "-m", "Local progress",
            "--", STATUS, CONSOLE)


def send_change(box, path=DIAGNOSTIC, text='{"request":1}\n', *, symlink=False):
    file = box.sender / path
    file.parent.mkdir(parents=True, exist_ok=True)
    if symlink:
        file.symlink_to(text)
    else:
        file.write_text(text)
    box.git(box.sender, "add", "--", path)
    box.git(box.sender, "commit", "-q", "-m", "Concurrent mailbox change")
    box.git(box.sender, "push", "-q")


def head(box, folder=None):
    return box.git(folder or box.worker, "rev-parse", "HEAD").stdout.strip()


def remote_text(box, path):
    return box.git(box.remote, "show", f"main:{path}").stdout


def assert_no_merge_state(box):
    for name in ("MERGE_HEAD", "MERGE_MSG", "index.lock"):
        path = Path(box.git(box.worker, "rev-parse", "--git-path", name).stdout.strip())
        assert not (path if path.is_absolute() else box.worker / path).exists(), name


def test_two_live_publish_cycles_and_normal_final_delivery(live_box):
    box = live_box
    original_code = (box.worker / CODE).read_bytes()
    send_change(box)
    save_snapshot(box, 1)
    watcher._publish_progress(box.folder, True)
    first_head = head(box)
    first_remote = head(box, box.remote)
    assert first_remote != first_head
    assert json.loads(remote_text(box, STATUS))["sequence"] == 1
    assert box.git(box.remote, "rev-list", "--parents", "-n", "1", "main").stdout.split()[1] == first_head
    assert not (box.worker / DIAGNOSTIC).exists()

    # The next remote tip includes our first snapshot as a merge parent.
    box.git(box.sender, "pull", "--ff-only", "-q")
    send_change(box, "runs/diagnostics/results/one.json", '{"reply":1}\n')
    save_snapshot(box, 2)
    watcher._publish_progress(box.folder, True)
    second_head = head(box)
    assert second_head != first_head
    assert box.git(box.worker, "rev-parse", "HEAD^").stdout.strip() == first_head
    assert json.loads(remote_text(box, STATUS))["sequence"] == 2
    assert remote_text(box, CONSOLE) == "observed output 2\n"
    assert remote_text(box, "runs/diagnostics/results/one.json") == '{"reply":1}\n'
    assert watcher._commits_ahead() == 0
    assert (box.worker / CODE).read_bytes() == original_code
    assert not (box.worker / DIAGNOSTIC).exists()
    assert_no_merge_state(box)

    # Only after the child ends does the normal final pull/rebase update
    # this checkout to include the already-published diagnostic files.
    watcher._tick.progress_git = False
    save_snapshot(box, 3, completed=True)
    commit_snapshot(box)
    assert watcher._push() == 0
    assert json.loads(remote_text(box, STATUS)) == {
        "state": "completed", "sequence": 3, "exit_code": 0}
    assert (box.worker / DIAGNOSTIC).exists()
    assert head(box) == head(box, box.remote)
    assert (box.worker / CODE).read_bytes() == original_code
    assert_no_merge_state(box)


def test_object_merge_preserves_open_dirty_output_and_unrelated_staged_edit(live_box):
    box = live_box
    save_snapshot(box, 1)
    commit_snapshot(box)
    send_change(box)
    save_snapshot(box, 2)
    (box.worker / "unrelated.txt").write_text("user staged edit\n")
    box.git(box.worker, "add", "--", "unrelated.txt")
    before_head = head(box)
    index = box.worker / ".git/index"
    before_index = index.read_bytes()
    before_status = (box.worker / STATUS).read_bytes()
    before_code = (box.worker / CODE).stat()
    with (box.worker / CONSOLE).open("ab") as active_output:
        assert watcher._push_progress_over_diagnostics()
        active_output.write(b"child continues on the same open file\n")
    assert head(box) == before_head
    assert index.read_bytes() == before_index
    assert (box.worker / STATUS).read_bytes() == before_status
    assert (box.worker / CONSOLE).read_bytes() == (
        b"observed output 2\nchild continues on the same open file\n")
    assert (box.worker / CODE).stat().st_mtime_ns == before_code.st_mtime_ns
    assert json.loads(remote_text(box, STATUS))["sequence"] == 1
    assert remote_text(box, "unrelated.txt") == "original\n"
    assert box.git(box.worker, "show", ":unrelated.txt").stdout == "user staged edit\n"
    assert_no_merge_state(box)


@pytest.mark.parametrize("path", [
    CODE, "config.json", STATUS, "runs/requests/next.json",
    "runs/diagnostics/.gitattributes", "runs/diagnostics/requests/.gitignore",
    "runs/diagnostics-extra/request.json",
])
def test_non_diagnostic_or_control_file_update_is_deferred(live_box, path):
    box = live_box
    save_snapshot(box, 1)
    commit_snapshot(box)
    send_change(box, path, "foreign change\n")
    save_snapshot(box, 2)
    before_head = head(box)
    before_index = (box.worker / ".git/index").read_bytes()
    before_code = (box.worker / CODE).read_bytes()
    assert not watcher._push_progress_over_diagnostics()
    assert head(box) == before_head
    assert (box.worker / ".git/index").read_bytes() == before_index
    assert (box.worker / CODE).read_bytes() == before_code
    assert json.loads((box.worker / STATUS).read_text())["sequence"] == 2
    assert_no_merge_state(box)


def test_diagnostic_symlink_is_deferred(live_box):
    box = live_box
    save_snapshot(box, 1)
    commit_snapshot(box)
    try:
        send_change(box, DIAGNOSTIC, "../../../Codes/child.py", symlink=True)
    except (OSError, NotImplementedError):
        pytest.skip("Symlinks unavailable on this host")
    before = head(box)
    assert not watcher._push_progress_over_diagnostics()
    assert head(box) == before
    assert not (box.worker / DIAGNOSTIC).exists()
    assert_no_merge_state(box)


def test_empty_net_diff_after_diagnostic_cleanup_is_safe(live_box):
    box = live_box
    save_snapshot(box, 1)
    commit_snapshot(box)
    send_change(box)
    (box.sender / DIAGNOSTIC).unlink()
    box.git(box.sender, "add", "--", DIAGNOSTIC)
    box.git(box.sender, "commit", "-q", "-m", "Remove retrieved diagnostic")
    box.git(box.sender, "push", "-q")
    before = head(box)
    assert watcher._push_progress_over_diagnostics()
    assert head(box) == before
    assert json.loads(remote_text(box, STATUS))["sequence"] == 1
    assert_no_merge_state(box)


def test_push_that_arrived_before_timeout_needs_no_extra_merge(live_box):
    box = live_box
    save_snapshot(box, 1)
    commit_snapshot(box)
    box.git(box.worker, "push", "-q")
    box.git(box.sender, "pull", "--ff-only", "-q")
    send_change(box)
    before_remote = head(box, box.remote)
    before_local = head(box)
    assert watcher._push_progress_over_diagnostics()
    assert head(box, box.remote) == before_remote
    assert head(box) == before_local
    assert_no_merge_state(box)


@pytest.mark.parametrize("returncode", [1, 124, 129])
def test_merge_conflict_timeout_or_old_git_leaves_no_recovery_state(live_box, monkeypatch, returncode):
    box = live_box
    save_snapshot(box, 1)
    commit_snapshot(box)
    send_change(box)
    save_snapshot(box, 2)
    before = head(box)
    before_index = (box.worker / ".git/index").read_bytes()
    capture = watcher._git_capture

    def failed_merge(*args):
        if "merge-tree" in args:
            return subprocess.CompletedProcess(args, returncode, "", "merge unavailable")
        return capture(*args)

    monkeypatch.setattr(watcher, "_git_capture", failed_merge)
    assert not watcher._push_progress_over_diagnostics()
    assert head(box) == before
    assert (box.worker / ".git/index").read_bytes() == before_index
    assert json.loads((box.worker / STATUS).read_text())["sequence"] == 2
    assert_no_merge_state(box)
    # A later healthy observation requires no abort, unlock or rerun.
    monkeypatch.setattr(watcher, "_git_capture", capture)
    assert watcher._push_progress_over_diagnostics()


def test_real_conflicting_local_diagnostic_edit_is_deferred_before_merge(live_box):
    box = live_box
    send_change(box)
    box.git(box.worker, "pull", "--ff-only", "-q")
    (box.worker / DIAGNOSTIC).write_text("local diagnostic edit\n")
    box.git(box.worker, "add", "--", DIAGNOSTIC)
    box.git(box.worker, "commit", "-q", "-m", "Local diagnostic edit")
    send_change(box, DIAGNOSTIC, "remote conflicting edit\n")
    before = head(box)
    assert not watcher._push_progress_over_diagnostics()
    assert head(box) == before
    assert (box.worker / DIAGNOSTIC).read_text() == "local diagnostic edit\n"
    assert_no_merge_state(box)


def test_remote_race_is_rejected_then_unsafe_new_tip_is_deferred(live_box, monkeypatch):
    box = live_box
    save_snapshot(box, 1)
    commit_snapshot(box)
    send_change(box)
    capture = watcher._git_capture
    raced = False

    def race_after_merge_validation(*args):
        nonlocal raced
        if "commit-tree" in args and not raced:
            raced = True
            send_change(box, CODE, "foreign code must wait\n")
        return capture(*args)

    monkeypatch.setattr(watcher, "_git_capture", race_after_merge_validation)
    before = head(box)
    assert not watcher._push_progress_over_diagnostics()
    assert raced and head(box) == before
    assert not watcher._push_progress_over_diagnostics()
    assert (box.worker / CODE).read_text() == "print('unchanged child code')\n"
    assert remote_text(box, CODE) == "foreign code must wait\n"
    assert_no_merge_state(box)


def test_existing_unrelated_lock_and_merge_state_are_not_removed(live_box):
    box = live_box
    save_snapshot(box, 1)
    commit_snapshot(box)
    send_change(box)
    files = {"index.lock": b"another Git operation owns this lock\n",
             "MERGE_HEAD": (head(box) + "\n").encode()}
    for name, content in files.items():
        (box.worker / ".git" / name).write_bytes(content)
    watcher._push_progress_over_diagnostics()
    for name, content in files.items():
        assert (box.worker / ".git" / name).read_bytes() == content
