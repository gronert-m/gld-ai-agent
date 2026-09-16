"""Exercise live snapshots and final delivery against a local bare Git remote."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest


GIT = shutil.which("git")
REMOTE_MODULES = Path(__file__).resolve().parents[1]
RUN_ID = "20260915-140500-harmonization-prep"
STATUS_PATH = f"runs/results/{RUN_ID}/status.json"
CONSOLE_PATH = f"runs/results/{RUN_ID}/console.log"


@pytest.fixture
def mailbox(tmp_path, monkeypatch):
    if GIT is None:
        pytest.skip("Git is not installed")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_TERMINAL_PROMPT", "0")

    def git(folder, *args, check=True):
        result = subprocess.run([GIT, *args], cwd=folder, capture_output=True,
                                text=True, encoding="utf-8", errors="replace", timeout=5)
        if check:
            assert result.returncode == 0, result.stdout + result.stderr
        return result

    remote, sender, worker = (tmp_path / name for name in ("remote.git", "sender", "worker"))
    git(tmp_path, "init", "--bare", "-q", str(remote))
    git(remote, "symbolic-ref", "HEAD", "refs/heads/main")
    git(tmp_path, "clone", "-q", str(remote), str(sender))

    def identify(folder):
        git(folder, "config", "user.name", "Progress Delivery Test")
        git(folder, "config", "user.email", "progress@example.invalid")
        git(folder, "config", "commit.gpgsign", "false")

    identify(sender)
    (sender / ".gitignore").write_text((REMOTE_MODULES.parents[1] / ".gitignore").read_text())
    (sender / "unrelated.txt").write_text("original\n")
    (sender / "runs/requests").mkdir(parents=True)
    survey = tmp_path / "survey"
    survey.mkdir()
    request = {"id": RUN_ID, "command": "harmonization-prep", "survey": str(survey)}
    (sender / "runs/requests" / f"{RUN_ID}.json").write_text(json.dumps(request))
    git(sender, "add", ".")
    git(sender, "commit", "-q", "-m", "Seed request")
    git(sender, "push", "-q", "-u", "origin", "main")
    git(tmp_path, "clone", "-q", str(remote), str(worker))
    identify(worker)
    return SimpleNamespace(root=tmp_path, remote=remote, sender=sender, worker=worker,
                           survey=survey, git=git)


def wait_until(predicate, *, timeout=12, description):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(.02)
    pytest.fail(f"Timed out waiting for {description}")


def remote_text(box, path):
    result = box.git(box.remote, "show", f"main:{path}", check=False)
    return result.stdout if result.returncode == 0 else None


def git_events(box):
    path = box.root / "git-events.jsonl"
    if not path.exists():
        return []
    # The writer appends one complete line. Ignore a last line read mid-write.
    text = path.read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines(keepends=True) if line.endswith("\n")]


def start_watcher(box):
    child = box.root / "child.py"
    child.write_text(f'''import pathlib, time
root = pathlib.Path({str(box.root)!r})
(root / "child-started").touch()
print("=== fixture stage ===")
print("visible before completion: café")
deadline = time.monotonic() + 15
while not (root / "release-child").exists():
    if time.monotonic() > deadline:
        raise RuntimeError("test did not release child")
    time.sleep(.01)
print("child finished")
(root / "child-done").touch()
''', encoding="utf-8")
    bootstrap = box.root / "watcher_fixture.py"
    bootstrap.write_text(f'''import json, pathlib, sys, time
sys.path.insert(0, {str(REMOTE_MODULES)!r})
import watch_and_run as watcher
root = pathlib.Path({str(box.root)!r})
repo = pathlib.Path({str(box.worker)!r})
watcher.REPO = repo
watcher.REQUESTS = repo / "runs/requests"
watcher.RESULTS = repo / "runs/results"
watcher.LOCK = repo / "runs/.watcher.lock"
watcher.HEARTBEAT = repo / "runs/.last_tick.txt"
watcher.WATCHER_LOG = watcher.SHIPPED_MARKER = None
watcher.MACHINE_LOG_DIR = watcher.LAST_LOG_COMMIT = None
watcher.PROGRESS_PUSH_SECONDS = .2
watcher.GIT_TIMEOUT_SECONDS = 5
watcher.RUN_TIMEOUT_SECONDS = 18
watcher._launchers = lambda: {{"harmonization-prep": [sys.executable, {str(child)!r}]}}
original_capture = watcher.run_capture
def fast_capture(*args, **kwargs):
    kwargs["poll_interval"] = .02
    return original_capture(*args, **kwargs)
watcher.run_capture = fast_capture
original_git = watcher._git_capture
def tracked_git(*args):
    active = (root / "child-started").exists() and not (root / "child-done").exists()
    progress = watcher._tick is not None and watcher._tick.progress_git
    result = original_git(*args)
    record = {{"args": list(args), "child_active": active,
              "progress": progress, "returncode": result.returncode}}
    with (root / "git-events.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\\n")
    return result
watcher._git_capture = tracked_git
raise SystemExit(watcher.main([]))
''', encoding="utf-8")
    output = (box.root / "watcher-output.log").open("wb")
    process = subprocess.Popen([sys.executable, str(bootstrap)], cwd=box.worker,
                               stdout=output, stderr=subprocess.STDOUT)
    output.close()
    return process


def release_and_finish(box, process):
    (box.root / "release-child").touch()
    try:
        return process.wait(timeout=12)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=3)
        pytest.fail("Watcher did not finish after the child was released; " +
                    (box.root / "watcher-output.log").read_text(encoding="utf-8", errors="replace"))


def running_snapshot(box):
    text = remote_text(box, STATUS_PATH)
    console = remote_text(box, CONSOLE_PATH)
    if text is None or console is None:
        return False
    status = json.loads(text)
    if (status.get("state") == "running" and status.get("current_stage") == "fixture stage"
            and "visible before completion: café" in console and status.get("console_bytes", 0) > 0):
        assert not (box.root / "child-done").exists()
        assert "child finished" not in console
        return status
    return False


def test_running_snapshot_survives_concurrent_request_and_final_reconciliation(mailbox):
    box = mailbox
    process = start_watcher(box)
    try:
        wait_until(lambda: running_snapshot(box), description="remote running status and console")
        assert process.poll() is None
        box.git(box.sender, "pull", "--ff-only", "-q")
        next_id = "20260915-150000-next-request"
        next_path = f"runs/requests/{next_id}.json"
        request_text = json.dumps({"id": next_id, "command": "survey-board", "survey": str(box.survey)})
        (box.sender / next_path).write_text(request_text)
        box.git(box.sender, "add", "--", next_path)
        box.git(box.sender, "commit", "-q", "-m", "Queue next request while worker is running")

        def send_request():
            if box.git(box.sender, "push", "-q", check=False).returncode == 0:
                return True
            box.git(box.sender, "pull", "--rebase", "-q")
            return False

        wait_until(send_request, description="concurrent request push")
        wait_until(lambda: any(event["args"] == ["push"] and event["progress"]
                               and event["child_active"] and event["returncode"] != 0
                               for event in git_events(box)),
                   description="a progress push rejected by the concurrent remote commit")
        assert not (box.root / "child-done").exists()
        assert remote_text(box, next_path) == request_text
        assert not any(event["child_active"] and
                       any(arg in {"pull", "rebase"} for arg in event["args"])
                       for event in git_events(box))
    finally:
        exit_code = release_and_finish(box, process)
    assert exit_code == 0, (box.root / "watcher-output.log").read_text(encoding="utf-8")
    status = json.loads(remote_text(box, STATUS_PATH))
    assert status["state"] == "completed" and status["exit_code"] == 0
    assert status["finished_at"]
    assert remote_text(box, CONSOLE_PATH).splitlines()[-1] == "child finished"
    assert remote_text(box, next_path) == request_text
    assert (box.worker / next_path).read_text() == request_text
    assert not (box.worker / "runs/results" / next_id / "status.json").exists()
    events = git_events(box)
    assert any(event["args"] == ["pull", "--rebase"] and not event["child_active"]
               and event["returncode"] == 0 for event in events)
    assert not any(event["child_active"] and
                   any(arg in {"pull", "rebase"} for arg in event["args"]) for event in events)


def test_progress_and_final_commits_preserve_unrelated_staged_edit(mailbox):
    box = mailbox
    (box.worker / "unrelated.txt").write_text("unrelated staged edit\n")
    box.git(box.worker, "add", "--", "unrelated.txt")
    process = start_watcher(box)
    try:
        wait_until(lambda: running_snapshot(box), description="running snapshot with unrelated staged edit")
        # A simultaneous snapshot may briefly stage its own result paths.
        assert "unrelated.txt" in box.git(box.worker, "diff", "--cached", "--name-only").stdout.splitlines()
        assert remote_text(box, "unrelated.txt") == "original\n"
    finally:
        exit_code = release_and_finish(box, process)
    assert exit_code == 0, (box.root / "watcher-output.log").read_text(encoding="utf-8")
    assert json.loads(remote_text(box, STATUS_PATH))["state"] == "completed"
    assert box.git(box.worker, "diff", "--cached", "--name-only").stdout.splitlines() == ["unrelated.txt"]
    assert box.git(box.worker, "show", ":unrelated.txt").stdout == "unrelated staged edit\n"
    assert remote_text(box, "unrelated.txt") == "original\n"


def test_concurrent_diagnostic_does_not_block_new_live_snapshots(mailbox):
    box = mailbox
    process = start_watcher(box)
    try:
        initial = wait_until(lambda: running_snapshot(box),
                             description="first live snapshot")
        box.git(box.sender, "pull", "--ff-only", "-q")
        path = "runs/diagnostics/requests/current.json"
        diagnostic = box.sender / path
        diagnostic.parent.mkdir(parents=True)
        diagnostic.write_text('{"read_only": true}\n')
        box.git(box.sender, "add", "--", path)
        box.git(box.sender, "commit", "-q", "-m", "Concurrent diagnostic")

        def send_diagnostic():
            if box.git(box.sender, "push", "-q", check=False).returncode == 0:
                return True
            box.git(box.sender, "pull", "--rebase", "-q")
            return False

        wait_until(send_diagnostic, description="concurrent diagnostic push")

        def newer_snapshot_after_merge():
            events = git_events(box)
            if not any("commit-tree" in event["args"] and event["returncode"] == 0
                       and event["child_active"] for event in events):
                return False
            status = running_snapshot(box)
            return status and status["elapsed_seconds"] > initial["elapsed_seconds"]

        wait_until(newer_snapshot_after_merge, description="new live snapshot after diagnostic merge")
        assert process.poll() is None
        assert not (box.worker / path).exists()
        assert remote_text(box, path) == '{"read_only": true}\n'
        assert not any(event["child_active"] and any(
            arg in {"pull", "rebase", "merge", "reset", "checkout", "stash"}
            for arg in event["args"]) for event in git_events(box))
    finally:
        exit_code = release_and_finish(box, process)
    assert exit_code == 0, (box.root / "watcher-output.log").read_text(encoding="utf-8")
    assert json.loads(remote_text(box, STATUS_PATH))["state"] == "completed"
    assert remote_text(box, CONSOLE_PATH).splitlines()[-1] == "child finished"
    assert remote_text(box, path) == '{"read_only": true}\n'
