"""Progress survives failures without becoming an execution or delivery claim."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import console_capture
import digest
import mailbox_status
import run_progress
import watch_and_run as watcher


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    runs = tmp_path / "runs"
    requests, results = runs / "requests", runs / "results"
    requests.mkdir(parents=True)
    results.mkdir()
    survey = tmp_path / "scratch survey"
    survey.mkdir()
    for name, value in {
        "REPO": tmp_path, "REQUESTS": requests, "RESULTS": results,
        "LOCK": runs / ".watcher.lock", "HEARTBEAT": runs / ".last_tick.txt",
        "WATCHER_LOG": runs / "watcher.log", "SHIPPED_MARKER": runs / ".watcher.shipped",
        "MACHINE_LOG_DIR": runs / "watcher", "LAST_LOG_COMMIT": runs / ".last_log_commit",
        "RUN_TIMEOUT_SECONDS": 3, "PROGRESS_PUSH_SECONDS": .02,
    }.items():
        monkeypatch.setattr(watcher, name, value)
    monkeypatch.setattr(watcher, "_tick", watcher._Tick())
    monkeypatch.setattr(watcher.platform, "node", lambda: "test-laptop")
    monkeypatch.setattr(watcher, "run_capture", lambda *args, **kwargs:
                        console_capture.run_capture(*args, **kwargs, poll_interval=.02))
    request = {"id": "r1", "command": "harmonization-readiness", "survey": str(survey), "args": []}
    (requests / "r1.json").write_text(json.dumps(request), encoding="utf-8")
    return SimpleNamespace(repo=tmp_path, runs=runs, results=results, request=request,
                           folder=results / "r1", survey=survey)


def load_status(folder):
    return json.loads((folder / "status.json").read_text(encoding="utf-8"))


def launch_script(workspace, monkeypatch, code):
    script = workspace.repo / "short_child.py"
    script.write_text(code, encoding="utf-8")
    monkeypatch.setattr(watcher, "_launchers", lambda: {
        "harmonization-readiness": [sys.executable, str(script)]})


@pytest.mark.parametrize("public", [True, False])
def test_real_child_streams_before_exit_and_persists_initial_and_final_state(workspace, monkeypatch, public):
    observed = workspace.repo / "output_observed"
    launch_script(workspace, monkeypatch, "\n".join([
        "import json, pathlib, sys, time",
        f"status = json.loads(pathlib.Path({str(workspace.folder / 'status.json')!r}).read_text())",
        "assert status['state'] == 'running' and 'finished_at' not in status",
        "assert sys.stdin.read() == ''",
        "print('=== profiles ===', flush=True)",
        "sys.stderr.write('partial warning'); sys.stderr.flush()",
        f"observed = pathlib.Path({str(observed)!r})",
        "deadline = time.monotonic() + 2",
        "while not observed.exists() and time.monotonic() < deadline: time.sleep(.01)",
        "assert observed.exists(), 'progress was not observed before child exit'",
        "print('\\nfinished child', flush=True)",
    ]))
    observations = []
    durable_states = []
    save = watcher.write_status

    def write_status(folder, status):
        save(folder, status)
        durable_states.append(load_status(folder)["state"])

    def snapshot(folder, push_logs):
        path = folder / ("console.log" if push_logs else "console.local.log")
        console = path.read_bytes() if path.exists() else b""
        observations.append((load_status(folder), console))
        if b"partial warning" in console:
            observed.touch()

    monkeypatch.setattr(watcher, "_publish_progress", snapshot)
    monkeypatch.setattr(watcher, "write_status", write_status)
    final = watcher.run_request(workspace.request, push_logs=public)
    assert final["state"] == "completed" and final["exit_code"] == 0
    assert final == load_status(workspace.folder)
    assert final["finished_at"] and final["pid"] > 0
    assert durable_states[0] == "running" and durable_states[-1] == "completed"
    assert any(status["state"] == "running" and b"partial warning" in console
               and b"finished child" not in console for status, console in observations)
    console = workspace.folder / ("console.log" if public else "console.local.log")
    assert console.read_bytes().endswith(b"finished child\n")
    if public:
        assert any(status.get("current_stage") == "profiles" for status, _ in observations)
        assert "collecting_reports" in durable_states
    else:
        assert not (workspace.folder / "console.log").exists()
        assert all("current_stage" not in status and "last_output" not in status for status, _ in observations)
        assert "current_stage" not in final and "last_output" not in final
        private = json.loads((workspace.folder / "progress.local.json").read_text())
        assert private["last_output"] == "finished child"


def test_real_timeout_keeps_partial_binary_console_and_terminal_failure(workspace, monkeypatch):
    launch_script(workspace, monkeypatch,
                  "import os,time\nos.write(1,b'partial\\xff no newline')\ntime.sleep(2)\n")
    monkeypatch.setattr(watcher, "RUN_TIMEOUT_SECONDS", .5)
    final = watcher.run_request(workspace.request)
    assert final["state"] == "failed" and final["timed_out"]
    assert final["exit_code"] is None and "refused" not in final
    assert final == load_status(workspace.folder)
    assert (workspace.folder / "console.log").read_bytes() == b"partial\xff no newline"
    assert run_progress.process_alive(final["pid"]) is False


def test_real_interruption_keeps_running_snapshot_and_console_without_rerun(workspace, monkeypatch):
    launch_script(workspace, monkeypatch, "import time\nprint('before interruption',flush=True)\ntime.sleep(2)\n")

    def interrupted_capture(*args, on_progress, **kwargs):
        def observe(sample):
            on_progress(sample)
            if sample.get("last_output") == "before interruption":
                raise KeyboardInterrupt()
        return console_capture.run_capture(*args, on_progress=observe, poll_interval=.02, **kwargs)

    monkeypatch.setattr(watcher, "run_capture", interrupted_capture)
    with pytest.raises(KeyboardInterrupt):
        watcher.run_request(workspace.request)
    saved = load_status(workspace.folder)
    assert saved["state"] == "running" and "finished_at" not in saved
    assert (workspace.folder / "console.log").read_text() == "before interruption\n"
    assert run_progress.process_alive(saved["pid"]) is False
    assert watcher.pending_requests() == []


@pytest.mark.parametrize("state", ["running", "collecting_reports"])
def test_running_readers_do_not_quote_old_success_brief(workspace, state):
    run_progress.write_status(workspace.folder, {"id": "r1", "state": state,
                              "updated_at": "2026-09-15T12:00:00+00:00", "last_output_at": None})
    (workspace.folder / "brief.md").write_text("# Old result\n\nSUCCESS FROM AN EARLIER RUN\n")
    (workspace.folder / "console.log").write_text("readiness: data_ready\n")
    report = mailbox_status.status_text(workspace.repo)
    brief = digest.build_brief(workspace.folder)
    assert "SUCCESS FROM AN EARLIER RUN" not in report + brief
    assert "no exit code" not in report
    assert "at last update" in report
    assert "No console output was recorded yet" in report
    assert "saved observation, not a live connection" in report
    assert "A final result has not been recorded" in brief
    assert "data_ready" not in brief


def test_private_progress_publishes_only_status_and_keeps_output_in_local_snapshot(workspace, monkeypatch):
    status = {"id": "r1", "state": "running", "push_logs": False}
    workspace.folder.mkdir()
    for name in ("console.log", "watcher.log", "console.local.log", "brief.md"):
        (workspace.folder / name).write_text("private report contents")
    calls = []
    watcher._tick.publish_progress = True
    monkeypatch.setattr(watcher, "_commits_ahead", lambda: 0)
    monkeypatch.setattr(watcher, "_git", lambda *args: calls.append(args) or 0)
    watcher._progress_callback(workspace.folder, status, False)({
        "pid": 12345, "elapsed_seconds": 5, "console_bytes": 42,
        "stage": "private survey question", "last_output": "private sample line",
        "last_output_at": "2026-09-15T12:00:00+00:00"})
    saved = load_status(workspace.folder)
    assert "current_stage" not in saved and "last_output" not in saved
    private = (workspace.folder / "progress.local.json").read_text()
    assert "private survey question" in private and "private sample line" in private
    for call in calls:
        if call[0] in {"add", "commit"}:
            assert call[call.index("--") + 1:] == (str(workspace.folder / "status.json"),)
    assert not any(call[0] in {"pull", "rebase"} for call in calls)
    log = workspace.runs / "watcher.log"
    assert "private survey question" not in (log.read_text() if log.exists() else "")


@pytest.mark.parametrize("ahead", [0, 1])
def test_snapshot_git_failure_keeps_local_record_and_never_pulls_or_rebases(workspace, monkeypatch, ahead):
    run_progress.write_status(workspace.folder, {"id": "r1", "state": "running"})
    (workspace.folder / "console.log").write_text("saved partial output\n")
    before = load_status(workspace.folder)
    calls = []
    watcher._tick.publish_progress = True
    monkeypatch.setattr(watcher, "_commits_ahead", lambda: ahead)

    def git(*args):
        calls.append(args)
        return 1 if args[0] == "push" else 0

    monkeypatch.setattr(watcher, "_git", git)
    watcher._publish_progress(workspace.folder, True)
    assert load_status(workspace.folder) == before
    assert (workspace.folder / "console.log").read_text() == "saved partial output\n"
    assert any(call[0] == "push" for call in calls)
    assert not any(call[0] in {"pull", "rebase"} for call in calls)
    if ahead:
        assert not any(call[0] == "commit" for call in calls)
    assert watcher._tick.progress_git is False


def test_progress_git_timeout_is_bounded_and_returns_delivery_failure(workspace, monkeypatch):
    watcher._tick.progress_git = True
    seen = {}

    def timeout(command, **kwargs):
        seen.update(kwargs)
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(watcher.subprocess, "run", timeout)
    result = watcher._git_capture("push")
    assert 0 < seen["timeout"] <= 5
    assert seen["stdin"] == subprocess.DEVNULL
    assert result.returncode != 0 and "delivery is pending" in result.stderr


def test_rejected_progress_upload_does_not_stop_real_child(workspace, monkeypatch):
    launch_script(workspace, monkeypatch,
                  "import time\nprint('starting',flush=True)\ntime.sleep(.08)\nprint('completed',flush=True)\n")
    watcher._tick.publish_progress = True
    calls = []
    monkeypatch.setattr(watcher, "_commits_ahead", lambda: 0)
    monkeypatch.setattr(watcher, "_git", lambda *args: calls.append(args) or (1 if args[0] == "push" else 0))
    final = watcher.run_request(workspace.request)
    assert final["state"] == "completed" and final["exit_code"] == 0
    assert (workspace.folder / "console.log").read_text() == "starting\ncompleted\n"
    assert any(call[0] == "push" for call in calls)
    assert not any(call[0] in {"pull", "rebase"} for call in calls)


@pytest.mark.parametrize("public", [True, False])
def test_recovery_preserves_partial_output_and_never_restarts_request(workspace, monkeypatch, public):
    saved = {"id": "r1", "state": "running", "machine": "test-laptop",
             "watcher_pid": 111, "pid": 222, "push_logs": public}
    run_progress.write_status(workspace.folder, saved)
    console = workspace.folder / ("console.log" if public else "console.local.log")
    console.write_bytes(b"partial output\xff")
    monkeypatch.setattr(watcher, "process_alive", lambda pid: False)
    monkeypatch.setattr(watcher, "run_request", lambda *args, **kwargs: pytest.fail("must not restart"))
    assert watcher._recover_incomplete_results()
    recovered = load_status(workspace.folder)
    assert recovered["state"] == "interrupted" and recovered["exit_code"] is None
    assert "not automatically restarted" in recovered["error"]
    assert console.read_bytes() == b"partial output\xff"
    assert watcher.pending_requests() == []
    if not public:
        assert not (workspace.folder / "brief.md").exists()
        assert not (workspace.folder / "console.log").exists()


@pytest.mark.parametrize("alive", [True, None])
def test_live_or_unknown_previous_process_blocks_new_work_and_keeps_snapshot(workspace, monkeypatch, alive):
    saved = {"id": "r1", "state": "running", "machine": "test-laptop", "watcher_pid": 111, "pid": 222}
    run_progress.write_status(workspace.folder, saved)
    fresh = {**workspace.request, "id": "r2"}
    (workspace.runs / "requests" / "r2.json").write_text(json.dumps(fresh))
    monkeypatch.setattr(watcher, "process_alive", lambda pid: alive)
    monkeypatch.setattr(watcher, "run_request", lambda *args, **kwargs: pytest.fail("must not start new work"))
    assert watcher.main(["--no-git"]) == 1
    assert load_status(workspace.folder) == saved
    assert not (workspace.results / "r2").exists()
    assert "no new work started" in watcher.HEARTBEAT.read_text()


def test_recovery_does_not_modify_another_machines_active_snapshot(workspace, monkeypatch):
    saved = {"id": "r1", "state": "running", "machine": "other-laptop", "pid": 222}
    run_progress.write_status(workspace.folder, saved)
    monkeypatch.setattr(watcher, "process_alive", lambda pid: pytest.fail("remote PID is not local evidence"))
    assert watcher._recover_incomplete_results()
    assert load_status(workspace.folder) == saved


def test_failed_status_replace_keeps_last_complete_json_and_suppresses_rerun(workspace, monkeypatch):
    old = {"id": "r1", "state": "running", "updated_at": "old snapshot"}
    run_progress.write_status(workspace.folder, old)

    def locked(source, target):
        raise PermissionError("status file temporarily locked")

    monkeypatch.setattr(run_progress.os, "replace", locked)
    with pytest.raises(PermissionError):
        run_progress.write_status(workspace.folder, {"id": "r1", "state": "completed", "exit_code": 0})
    assert load_status(workspace.folder) == old
    assert watcher.pending_requests() == []


def test_uncertain_child_cleanup_never_enters_normal_push_reconciliation(workspace, monkeypatch):
    child_may_be_alive = False
    normal_pushes = []
    monkeypatch.setattr(watcher, "_abort_stale_rebase", lambda: False)
    monkeypatch.setattr(watcher, "_commit_results", lambda: True)
    monkeypatch.setattr(watcher, "_pull", lambda: True)
    monkeypatch.setattr(watcher, "_write_brief", lambda folder: None)

    def push_results():
        normal_pushes.append(child_may_be_alive)
        return True

    def failed_cleanup(request, **kwargs):
        nonlocal child_may_be_alive
        child_may_be_alive = True
        return {"exit_code": None, "error": "Could not confirm child stopped",
                "requires_process_check": True}

    monkeypatch.setattr(watcher, "_push_results", push_results)
    monkeypatch.setattr(watcher, "run_request", failed_cleanup)
    assert watcher.main([]) == 1
    assert normal_pushes == [False], "normal push may pull/rebase; it must not run while child cleanup is uncertain"
