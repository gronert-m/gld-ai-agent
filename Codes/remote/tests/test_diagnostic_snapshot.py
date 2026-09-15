"""Diagnostic commands are fixed, bounded and independent of pipeline runs."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import diagnostic_snapshot as diagnostic


RUN = "20260915-140500-harmonization-prep"


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    (root / "runs/requests").mkdir(parents=True)
    (root / "runs/results" / RUN).mkdir(parents=True)
    return root


def successful_git(monkeypatch):
    monkeypatch.setattr(diagnostic, "IS_WINDOWS", False)
    monkeypatch.setattr(diagnostic, "_command", lambda *args, **kwargs: {
        "exit_code": 0, "text": "## main\n", "truncated": False, "timed_out": False})


def process(pid=10, created="2026-09-15T14:35:16Z", cpu=1):
    return {"pid": pid, "parent_pid": 1, "created_at": created, "name": "python.exe",
            "role": "harmonization-prep", "cpu_seconds": cpu, "working_set_bytes": 500000}


def ps_sample(rows, **extra):
    return {"sampled_at": "2026-09-15T16:00:00Z", "processes": rows, "process_count": len(rows),
            "scheduled_task": {"name": "GLD watcher", "state": "Running", "last_task_result": 267009},
            "task_error": None, **extra}


def fake_windows(monkeypatch, payloads):
    monkeypatch.setattr(diagnostic, "IS_WINDOWS", True)
    sleeps = []
    monkeypatch.setattr(diagnostic.time, "sleep", sleeps.append)
    calls = []
    payloads = iter(payloads)

    def run(command, **kwargs):
        calls.append((command, kwargs))
        if command[0] == "git":
            kwargs["stdout"].write(b"## main\n")
            return subprocess.CompletedProcess(command, 0)
        payload = next(payloads)
        if isinstance(payload, BaseException):
            raise payload
        kwargs["stdout"].write(json.dumps(payload).encode("utf-8"))
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(diagnostic.subprocess, "run", run)
    return calls, sleeps


@pytest.mark.parametrize("run_id", ["../other", "..", ".hidden", "/etc/passwd", "a/b", "a\\b", "x:stream", "x\n", "x;Stop-Process", "CON", "nul.txt", "trailing.", "x" * 129, 3])
def test_invalid_run_ids_fail_before_subprocess_or_reads(repo, monkeypatch, run_id):
    monkeypatch.setattr(diagnostic.subprocess, "run", lambda *a, **k: pytest.fail("must not execute"))
    with pytest.raises(ValueError, match="run_id"):
        diagnostic.collect_snapshot(repo, run_id, 0)


@pytest.mark.parametrize("seconds", [-1, 31, True, 1.5, "20", None])
def test_invalid_sample_intervals_fail_early(repo, seconds):
    with pytest.raises(ValueError, match="sample_seconds"):
        diagnostic.collect_snapshot(repo, RUN, seconds)


def test_non_windows_files_are_useful_without_sleep_or_process_claims(repo, monkeypatch):
    successful_git(monkeypatch)
    monkeypatch.setattr(diagnostic.time, "sleep", lambda seconds: pytest.fail("no unsupported sample delay"))
    log = repo / "runs/watcher.log"
    log.write_text("\n".join(f"line {i}" for i in range(100)), encoding="utf-8")
    status = repo / "runs/results" / RUN / "status.json"
    status.write_text(json.dumps({"state": "running", "pid": 47700,
                                  "command": ["python", "--password=do-not-disclose"]}))
    console = status.with_name("console.log")
    console.write_text("=== relationships ===\n", encoding="utf-8")
    before = {path: (path.stat().st_size, path.stat().st_mtime_ns) for path in (log, status, console)}
    result = diagnostic.collect_snapshot(repo, RUN)
    assert result["exit_code"] == 0
    assert result["processes"]["availability"] == "unavailable"
    assert result["scheduled_task"] is None
    assert "relationships" in result["console"]
    watcher = next(item for item in result["files"] if item["path"] == "runs/watcher.log")
    assert watcher["text"].splitlines() == [f"line {i}" for i in range(40, 100)]
    assert watcher["truncated"]
    assert "do-not-disclose" not in json.dumps(result)
    assert before == {path: (path.stat().st_size, path.stat().st_mtime_ns) for path in before}


def test_fixed_powershell_argv_does_not_interpolate_repo_or_run_id(tmp_path, monkeypatch):
    repo = tmp_path / "repo'; Stop-Process -Id 1; $(secret)"
    repo.mkdir()
    calls, sleeps = fake_windows(monkeypatch, [ps_sample([process()]), ps_sample([process(cpu=3.5)])])
    result = diagnostic.collect_snapshot(repo, RUN, 20)
    powershell = [(args, kwargs) for args, kwargs in calls if args[0] != "git"]
    assert len(powershell) == 2 and sleeps == [20]
    for argv, kwargs in powershell:
        assert argv == ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", diagnostic.WINDOWS_SCRIPT]
        assert str(repo) not in argv[-1] and RUN not in argv[-1]
        assert kwargs["env"]["GLD_DIAGNOSTIC_REPO"] == str(repo.resolve())
        assert kwargs["env"]["GIT_OPTIONAL_LOCKS"] == "0"
        assert kwargs["timeout"] == 10 and kwargs["stdin"] == subprocess.DEVNULL
        assert not kwargs.get("shell")
    assert result["processes"]["changes"][0]["cpu_delta_seconds"] == 2.5
    assert "PID 10" in result["console"] and "CPU +2.5 seconds between samples" in result["console"]
    assert result["scheduled_task"]["state"] == "Running"
    assert "do not establish a hang" in result["console"]


def test_process_exit_new_child_and_reused_pid_refresh_identity(repo, monkeypatch):
    fake_windows(monkeypatch, [ps_sample([process(), process(pid=20)]),
                              ps_sample([process(cpu=2), process(pid=20, created="later", cpu=.2), process(pid=30)])])
    result = diagnostic.collect_snapshot(repo, RUN, 0)
    changes = result["processes"]["changes"]
    assert any(row["pid"] == 20 and row["created_at"] != "later" and row["change"] == "not_seen_in_second_sample" for row in changes)
    assert any(row["pid"] == 20 and row["created_at"] == "later" and row["change"] == "appeared_in_second_sample" for row in changes)
    assert any(row["pid"] == 30 and row["change"] == "appeared_in_second_sample" for row in changes)
    assert all("cpu_delta_seconds" not in row for row in changes if row["pid"] == 20)
    assert result["exit_code"] == 0


def test_missing_second_sample_is_not_reported_as_process_exit(repo, monkeypatch):
    fake_windows(monkeypatch, [ps_sample([process()]), subprocess.TimeoutExpired(["powershell"], 10)])
    result = diagnostic.collect_snapshot(repo, RUN, 0)
    assert result["exit_code"] == 1
    assert result["processes"]["changes"] == []
    assert result["processes"]["samples"][1]["timed_out"]
    assert result["scheduled_task"]["state"] == "Running"


def test_task_query_error_is_explicit_without_discarding_processes(repo, monkeypatch):
    fake_windows(monkeypatch, [ps_sample([process()], scheduled_task=None, task_error="access denied")] * 2)
    result = diagnostic.collect_snapshot(repo, None, 0)
    assert result["exit_code"] == 1
    assert result["processes"]["samples"][0]["processes"]
    assert result["scheduled_task"] is None
    assert any("access denied" in issue for issue in result["issues"])


@pytest.mark.parametrize("failure", [OSError("unavailable"), subprocess.TimeoutExpired(["git"], 10, output=b"partial git output")])
def test_subprocess_failures_are_structured_and_preserve_partial_text(repo, monkeypatch, failure):
    monkeypatch.setattr(diagnostic, "IS_WINDOWS", False)

    def fail(*args, **kwargs):
        if isinstance(failure, subprocess.TimeoutExpired) and failure.stdout:
            kwargs["stdout"].write(failure.stdout)
        raise failure

    monkeypatch.setattr(diagnostic.subprocess, "run", fail)
    result = diagnostic.collect_snapshot(repo, None, 0)
    assert result["exit_code"] == 1
    assert result["git"]["exit_code"] is None
    if isinstance(failure, subprocess.TimeoutExpired):
        assert "partial git output" in result["console"]


@pytest.mark.parametrize("location", ["log", "result", "request"])
def test_symlink_paths_do_not_disclose_external_files(repo, tmp_path, monkeypatch, location):
    successful_git(monkeypatch)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.log").write_text("outside secret")
    (outside / "console.log").write_text("outside secret")
    (outside / "request.json").write_text(json.dumps({"id": RUN, "survey": str(outside)}))
    if location == "log":
        (repo / "runs/watcher.log").symlink_to(outside / "secret.log")
    elif location == "result":
        (repo / "runs/results" / RUN).rmdir()
        (repo / "runs/results" / RUN).symlink_to(outside, target_is_directory=True)
    else:
        (repo / "runs/requests" / f"{RUN}.json").symlink_to(outside / "request.json")
    result = diagnostic.collect_snapshot(repo, RUN, 0)
    assert "outside secret" not in json.dumps(result)
    assert any("Symlink" in line for line in result["issues"] + result["notes"])


def test_metadata_uses_validated_request_and_stats_only(repo, tmp_path, monkeypatch):
    successful_git(monkeypatch)
    survey = tmp_path / "AAA_2020_LFS"
    metadata = survey / "AAA_2020_LFS_V01_M_V01_A_GLD/Work/harmonization-readiness/metadata"
    metadata.mkdir(parents=True)
    hypothesis = metadata / "interpretation_hypotheses.json"
    hypothesis.write_text("private contents must not be read")
    (repo / "runs/requests" / f"{RUN}.json").write_text(json.dumps({"id": RUN, "survey": str(survey)}))
    result = diagnostic.collect_snapshot(repo, RUN, 0)
    record = next(row for row in result["files"] if row["path"] == str(hypothesis))
    assert record["available"] and record["bytes"] == hypothesis.stat().st_size
    assert "text" not in record
    assert "private contents" not in json.dumps(result)
    assert not (metadata / "dataset_relationships.json").exists()


def test_top_level_metadata_inventory_is_bounded(repo, tmp_path, monkeypatch):
    successful_git(monkeypatch)
    monkeypatch.setattr(diagnostic, "MAX_DIRECTORY_ENTRIES", 2)
    survey = tmp_path / "survey"
    survey.mkdir()
    for name in ("one", "two", "three"):
        (survey / name).mkdir()
    (repo / "runs/requests" / f"{RUN}.json").write_text(json.dumps({"id": RUN, "survey": str(survey)}))
    result = diagnostic.collect_snapshot(repo, RUN, 0)
    assert any("inventory limit" in note for note in result["notes"])


def test_long_logs_process_rows_and_git_output_have_explicit_bounds(repo, monkeypatch):
    payload = ps_sample([{**process(pid=i), "name": "x" * 10000} for i in range(1, 90)])
    fake_windows(monkeypatch, [payload, payload])
    (repo / "runs/watcher.log").write_text("a" * 100000)
    (repo / "runs/results" / RUN / "console.log").write_text("b" * 100000)
    result = diagnostic.collect_snapshot(repo, RUN, 0)
    # Oversize command JSON is rejected, rather than parsed as a full inventory.
    assert result["exit_code"] == 1
    assert result["processes"]["availability"] == "unavailable"
    assert all(not sample["available"] for sample in result["processes"]["samples"])
    assert len(json.dumps(result, ensure_ascii=False)) <= diagnostic.MAX_RESULT_CHARS
    assert all(len(row.get("text", "")) <= 4000 for row in result["files"])
    assert next(row for row in result["files"] if row["path"] == "runs/watcher.log")["truncated"]


def test_junction_components_are_not_followed(repo, monkeypatch):
    successful_git(monkeypatch)
    monkeypatch.setattr(Path, "is_junction", lambda path: path.name == "results", raising=False)
    (repo / "runs/results" / RUN / "console.log").write_text("must not read junction contents")
    result = diagnostic.collect_snapshot(repo, RUN, 0)
    assert "must not read junction contents" not in json.dumps(result)
    assert any("junction" in issue for issue in result["issues"])


def test_oversize_status_is_rejected_and_unknown_fields_are_never_emitted(repo, monkeypatch):
    successful_git(monkeypatch)
    (repo / "runs/results" / RUN / "status.json").write_text("x" * (diagnostic.MAX_REQUEST_BYTES + 1))
    result = diagnostic.collect_snapshot(repo, RUN, 0)
    status = next(item for item in result["files"] if item["path"].endswith("status.json"))
    assert not status["available"] and "read limit" in status["error"]
    assert result["exit_code"] == 1


def test_final_json_budget_does_not_silently_return_an_incomplete_snapshot(repo, monkeypatch):
    successful_git(monkeypatch)
    monkeypatch.setattr(diagnostic, "MAX_RESULT_CHARS", 1000)
    (repo / "runs/watcher.log").write_text("z" * 4000)
    result = diagnostic.collect_snapshot(repo, None, 0)
    assert len(json.dumps(result, ensure_ascii=False)) <= 1000
    assert result["exit_code"] == 1 and result["response_truncated"]
    assert "No complete snapshot is claimed" in result["console"]


def test_known_credential_patterns_are_redacted(repo, monkeypatch):
    successful_git(monkeypatch)
    (repo / "runs/watcher.log").write_text("https://user:password@example.test/repo\n"
                                         "Authorization: Bearer secrettoken\napi_key=secretvalue\n"
                                         "ghp_" + "a" * 30)
    result = diagnostic.collect_snapshot(repo, None, 0)
    serialized = json.dumps(result)
    assert "password@example" not in serialized
    assert "secrettoken" not in serialized and "secretvalue" not in serialized
    assert "ghp_" not in serialized


def test_real_git_status_keeps_staged_content_and_worktree_unchanged(repo, monkeypatch):
    git = shutil.which("git")
    if git is None:
        pytest.skip("Git unavailable")
    monkeypatch.setattr(diagnostic, "IS_WINDOWS", False)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    subprocess.run([git, "init", "-q", str(repo)], check=True)
    path = repo / "staged.txt"
    path.write_text("keep this staged\n")
    subprocess.run([git, "-C", str(repo), "add", "staged.txt"], check=True)
    index = repo / ".git/index"
    before = index.read_bytes()
    result = diagnostic.collect_snapshot(repo, None, 0)
    assert result["exit_code"] == 0
    assert "A  staged.txt" in result["git"]["text"]
    assert index.read_bytes() == before
    assert path.read_text() == "keep this staged\n"
