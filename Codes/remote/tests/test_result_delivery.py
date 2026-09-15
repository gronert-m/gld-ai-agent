"""Saved results survive failed delivery without another pipeline execution."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from result_delivery import commit_saved_results, push_pending_commits


GIT = shutil.which("git")
STAMP = "2026-09-15T14:05:00+00:00"


@pytest.fixture
def mailbox(tmp_path, monkeypatch):
    if GIT is None:
        pytest.skip("Git is not installed")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")

    def capture_at(folder, *args):
        return subprocess.run([GIT, *args], cwd=folder, capture_output=True,
                              text=True, encoding="utf-8", errors="replace")

    def must(folder, *args):
        done = capture_at(folder, *args)
        assert done.returncode == 0, done.stdout + done.stderr
        return done.stdout

    remote, mac, repo = (tmp_path / name for name in ("remote.git", "mac", "laptop"))
    must(tmp_path, "init", "--bare", "-q", str(remote))
    must(remote, "symbolic-ref", "HEAD", "refs/heads/main")
    must(tmp_path, "clone", "-q", str(remote), str(mac))

    def identify(folder):
        must(folder, "config", "user.name", "Delivery Test")
        must(folder, "config", "user.email", "delivery@example.invalid")
        must(folder, "config", "commit.gpgsign", "false")

    identify(mac)
    (mac / ".gitignore").write_text(
        (Path(__file__).resolve().parents[3] / ".gitignore").read_text())
    (mac / "unrelated.txt").write_text("original\n")
    (mac / "runs/results").mkdir(parents=True)
    (mac / "runs/results/.gitkeep").touch()
    must(mac, "add", "--", ".gitignore", "unrelated.txt", "runs/results/.gitkeep")
    must(mac, "commit", "-q", "-m", "Seed")
    must(mac, "push", "-q", "-u", "origin", "main")
    must(tmp_path, "clone", "-q", str(remote), str(repo))
    identify(repo)
    return SimpleNamespace(
        repo=repo, mac=mac, remote=remote, results=repo / "runs/results", must=must,
        capture=lambda *args: capture_at(repo, *args),
        git=lambda *args: capture_at(repo, *args).returncode,
    )


def save(box, name="prep", status=None):
    folder = box.results / name
    folder.mkdir(parents=True, exist_ok=True)
    status = {"state": "completed", "exit_code": 0, "finished_at": STAMP} if status is None else status
    (folder / "status.json").write_text(json.dumps(status))
    (folder / "console.log").write_text("The pipeline already finished.\n")
    return folder


def commit(box, **kwargs):
    return commit_saved_results(box.repo, box.results, git_capture=box.capture,
                                git=box.git, **kwargs)


def remote_files(box):
    return box.must(box.remote, "ls-tree", "-r", "--name-only", "main").splitlines()


def push(box):
    return push_pending_commits(git_capture=box.capture,
                                push=lambda: box.git("push", "origin", "main"))


def test_failed_result_commit_is_retried_without_running_pipeline(mailbox):
    box = mailbox
    folder = save(box)
    hook = box.repo / ".git/hooks/pre-commit"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    failed = commit(box)
    assert not failed.ok and not failed.committed
    assert failed.result_ids == ("prep",)
    assert "commit failed" in failed.error
    assert box.must(box.repo, "diff", "--cached", "--name-only").strip()
    before = (folder / "console.log").read_bytes()

    hook.unlink()
    retried = commit(box)
    assert retried.ok and retried.committed
    assert push(box).ok
    assert "runs/results/prep/console.log" in remote_files(box)
    assert (folder / "console.log").read_bytes() == before
    assert commit(box).ok and not commit(box).committed


def test_recovery_commit_before_pull_allows_rebase_of_saved_results(mailbox):
    box = mailbox
    save(box)
    box.must(box.repo, "add", "runs/results")  # state left by a failed commit
    (box.mac / "request.txt").write_text("new request from Mac\n")
    box.must(box.mac, "add", "request.txt")
    box.must(box.mac, "commit", "-q", "-m", "Request")
    box.must(box.mac, "push", "-q")
    assert box.git("pull", "--rebase") != 0  # saved staged results obstruct it

    assert commit(box).committed
    box.must(box.repo, "pull", "--rebase")
    assert push(box).ok
    assert "request.txt" in remote_files(box)
    assert "runs/results/prep/status.json" in remote_files(box)


def test_scoped_commit_keeps_unrelated_staged_content_and_includes_machine_log(mailbox):
    box = mailbox
    save(box, "prep-[1]")
    (box.repo / "unrelated.txt").write_text("unrelated staged edit\n")
    box.must(box.repo, "add", "unrelated.txt")
    machine = box.repo / "runs/watcher/laptop.log"
    settled = []

    def stage():
        machine.parent.mkdir(parents=True)
        machine.write_text("finished prep\n")
        return SimpleNamespace(path=machine)

    result = commit(box, stage_machine_log=stage,
                    settle_machine_log=lambda staged, success: settled.append(success))
    assert result.ok and result.result_ids == ("prep-[1]",)
    assert settled == [True]
    assert box.must(box.repo, "show", "HEAD:unrelated.txt") == "original\n"
    assert box.must(box.repo, "diff", "--cached", "--name-only").splitlines() == ["unrelated.txt"]
    assert box.must(box.repo, "show", "HEAD:runs/watcher/laptop.log") == "finished prep\n"
    assert box.must(box.repo, "show", "HEAD:runs/results/prep-[1]/console.log")


def test_local_only_logs_are_not_added_or_committed(mailbox):
    box = mailbox
    folder = save(box)
    (folder / "console.log").unlink()
    for name in ("console.local.log", "watcher.local.log", "progress.local.json", ".status.json.tmp"):
        (folder / name).write_text("private console\n")
    (folder / "local_reports").mkdir()
    (folder / "local_reports/report.md").write_text("private report\n")
    assert commit(box).committed
    assert push(box).ok
    files = remote_files(box)
    assert "runs/results/prep/status.json" in files
    assert not any(".local.log" in name or "local_reports" in name for name in files)
    assert not any(name.endswith(("progress.local.json", ".status.json.tmp")) for name in files)


def test_previously_tracked_local_log_edits_stay_out_of_result_commit(mailbox):
    box = mailbox
    folder = box.results / "prep"
    folder.mkdir()
    local = folder / "console.local.log"
    local.write_text("old accidentally tracked text\n")
    box.must(box.repo, "add", "-f", "--", str(local))
    box.must(box.repo, "commit", "-q", "-m", "Legacy tracked private log")
    local.write_text("new private text\n")
    box.must(box.repo, "add", "-f", "--", str(local))
    save(box)
    assert commit(box).committed
    assert box.must(box.repo, "show", "HEAD:runs/results/prep/console.local.log") == "old accidentally tracked text\n"
    assert box.must(box.repo, "diff", "--cached", "--name-only").splitlines() == ["runs/results/prep/console.local.log"]


@pytest.mark.parametrize("status", [
    {}, {"exit_code": None}, {"exit_code": False}, {"error": ""},
    {"state": "running", "exit_code": 0, "finished_at": STAMP},
    {"state": "completed", "exit_code": 0},
    {"state": "pending", "refused": "old failure", "finished_at": STAMP},
    {"exit_code": 0, "finished_at": "invalid"},
])
def test_unfinished_or_unreadable_records_never_enter_delivery(mailbox, status):
    box = mailbox
    save(box, status=status)
    result = commit(box)
    assert result.ok and not result.committed and not result.result_ids
    assert box.must(box.repo, "ls-tree", "-r", "--name-only", "HEAD").splitlines() == [
        ".gitignore", "runs/results/.gitkeep", "unrelated.txt"]


@pytest.mark.parametrize("status", [
    {"exit_code": 0}, {"exit_code": 2}, {"refused": "no survey folder"},
    {"error": "process launch failed"}, {"timed_out": True},
    {"state": "failed", "exit_code": 2, "finished_at": STAMP},
    {"state": "interrupted", "error": "watcher stopped", "finished_at": STAMP},
])
def test_meaningful_legacy_and_terminal_records_are_recoverable(mailbox, status):
    box = mailbox
    save(box, status=status)
    assert commit(box).committed


def test_failed_add_returns_failure_and_settles_machine_log_without_commit(mailbox):
    box = mailbox
    save(box)
    machine = box.repo / "runs/watcher/laptop.log"
    machine.parent.mkdir(parents=True)
    machine.write_text("attempt\n")
    calls, settled = [], []

    def failed_git(*args):
        calls.append(args)
        return 1

    result = commit_saved_results(box.repo, box.results, git_capture=box.capture, git=failed_git,
                                  stage_machine_log=lambda: SimpleNamespace(path=machine),
                                  settle_machine_log=lambda staged, ok: settled.append(ok))
    assert not result.ok and "git add failed" in result.error
    assert len(calls) == 1 and "add" in calls[0]
    assert settled == [False]


def test_push_failure_is_explicit_and_retries_without_new_result_or_log(mailbox):
    box = mailbox
    save(box)
    assert commit(box).committed
    hook = box.remote / "hooks/pre-receive"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    failed = push(box)
    assert not failed.ok and not failed.pushed and failed.ahead == 1
    assert "git push failed" in failed.error
    assert "runs/results/prep/status.json" not in remote_files(box)

    hook.unlink()
    assert not commit(box).committed  # no dirty result or machine log is needed
    sent = push(box)
    assert sent.ok and sent.pushed
    assert "runs/results/prep/console.log" in remote_files(box)
    assert push(box).ok and not push(box).pushed


def test_upstream_or_status_query_failure_is_explicit(mailbox):
    box = mailbox
    save(box)
    broken = lambda *args: SimpleNamespace(returncode=128, stdout="")
    result = commit_saved_results(box.repo, box.results, git_capture=broken, git=box.git)
    assert not result.ok and "status failed" in result.error
    result = push_pending_commits(git_capture=broken, push=lambda: pytest.fail("must not push"))
    assert not result.ok and "upstream query failed" in result.error


def test_result_internal_rename_commits_both_names_without_outside_changes(mailbox):
    box = mailbox
    folder = save(box)
    assert commit(box).committed
    box.must(box.repo, "mv", "runs/results/prep/console.log", "runs/results/prep/old-console.log")
    assert commit(box).committed
    files = box.must(box.repo, "ls-tree", "-r", "--name-only", "HEAD").splitlines()
    assert "runs/results/prep/console.log" not in files
    assert "runs/results/prep/old-console.log" in files


def test_finished_recovery_does_not_include_an_active_result(mailbox):
    box = mailbox
    save(box, "finished")
    save(box, "active", {"state": "running", "started_at": STAMP})
    box.must(box.repo, "add", "runs/results/active")
    result = commit(box)
    assert result.ok and result.result_ids == ("finished",)
    files = box.must(box.repo, "ls-tree", "-r", "--name-only", "HEAD").splitlines()
    assert "runs/results/finished/status.json" in files
    assert not any(name.startswith("runs/results/active/") for name in files)
    assert box.must(box.repo, "diff", "--cached", "--name-only").splitlines() == [
        "runs/results/active/console.log", "runs/results/active/status.json"]


def test_log_bookkeeping_failure_retains_truthful_commit_outcome(mailbox):
    box = mailbox
    save(box)
    machine = box.repo / "runs/watcher/laptop.log"
    machine.parent.mkdir(parents=True)
    machine.write_text("completed prep\n")

    def fail_settle(staged, committed):
        assert committed
        raise OSError("marker locked")

    result = commit(box, stage_machine_log=lambda: SimpleNamespace(path=machine),
                    settle_machine_log=fail_settle)
    assert not result.ok and result.committed
    assert "marker locked" in result.error
    assert box.must(box.repo, "show", "HEAD:runs/results/prep/status.json")
