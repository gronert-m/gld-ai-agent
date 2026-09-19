"""Diagnostic commands are fixed, bounded and independent of pipeline runs."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import re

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
        Path(kwargs["env"]["GLD_DIAGNOSTIC_OUTPUT"]).write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8-sig")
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
    console.write_text("=== summary ===\n", encoding="utf-8")
    before = {path: (path.stat().st_size, path.stat().st_mtime_ns) for path in (log, status, console)}
    result = diagnostic.collect_snapshot(repo, RUN)
    assert result["exit_code"] == 0
    assert result["processes"]["availability"] == "unavailable"
    assert result["scheduled_task"] is None
    assert "summary" in result["console"]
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
        output = Path(kwargs["env"]["GLD_DIAGNOSTIC_OUTPUT"])
        assert output.name == "snapshot.json" and not output.exists()
        assert not output.parent.exists()
        assert not output.is_relative_to(repo)
        assert kwargs["env"]["GIT_OPTIONAL_LOCKS"] == "0"
        assert kwargs["timeout"] == 30 and kwargs["stdin"] == subprocess.DEVNULL
        assert not kwargs.get("shell")
    assert all(kwargs["timeout"] == 10 for argv, kwargs in calls if argv[0] == "git")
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
        assert "exceeded 10 seconds" in result["git"]["error"]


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
    # CHANGED (2026-09-19, one folder for prep): the label reports are in
    # the prep folder, Work/harmonization-prep, where they were in the
    # readiness metadata folder, and the snapshot reads their dates there.
    metadata = survey / "AAA_2020_LFS_V01_M_V01_A_GLD/Work/harmonization-prep"
    metadata.mkdir(parents=True)
    report = metadata / "variable_completeness.json"
    report.write_text("private contents must not be read")
    (repo / "runs/requests" / f"{RUN}.json").write_text(json.dumps({"id": RUN, "survey": str(survey)}))
    result = diagnostic.collect_snapshot(repo, RUN, 0)
    record = next(row for row in result["files"] if row["path"] == str(report))
    assert record["available"] and record["bytes"] == report.stat().st_size
    assert "text" not in record
    assert "private contents" not in json.dumps(result)
    assert not (metadata / "label-summary.md").exists()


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


def test_windows_snapshot_reads_utf8_file_not_the_console_code_page(repo, monkeypatch):
    payload = ps_sample([{**process(), "name": "pythön日本語.exe"}])
    calls, _ = fake_windows(monkeypatch, [payload, payload])
    fake_run = diagnostic.subprocess.run

    def noisy_console(command, **kwargs):
        result = fake_run(command, **kwargs)
        if command[0] != "git":
            kwargs["stdout"].write(b"A console message that is not JSON: \x82\xa0\n")
        return result

    monkeypatch.setattr(diagnostic.subprocess, "run", noisy_console)
    result = diagnostic.collect_snapshot(repo, RUN, 0)
    assert result["exit_code"] == 0
    assert result["processes"]["samples"][0]["processes"][0]["name"] == "pythön日本語.exe"
    assert all(not Path(kwargs["env"]["GLD_DIAGNOSTIC_OUTPUT"]).parent.exists()
               for args, kwargs in calls if args[0] != "git")


@pytest.mark.parametrize("mode", ["missing", "invalid_json", "invalid_encoding", "symlink", "failed_exit", "timeout"])
def test_temporary_snapshot_failures_are_explicit_and_cleaned(repo, tmp_path, monkeypatch, mode):
    outputs = []
    outside = tmp_path / "outside.json"
    outside.write_text(json.dumps(ps_sample([process()])), encoding="utf-8")

    def run(command, **kwargs):
        output = Path(kwargs["env"]["GLD_DIAGNOSTIC_OUTPUT"])
        outputs.append(output)
        if mode == "invalid_json":
            output.write_text("partial {", encoding="utf-8")
        elif mode == "invalid_encoding":
            output.write_bytes(b"\xff\xfeinvalid")
        elif mode == "symlink":
            output.symlink_to(outside)
        elif mode in {"failed_exit", "timeout"}:
            output.write_text(json.dumps(ps_sample([process()])), encoding="utf-8")
        if mode == "timeout":
            raise subprocess.TimeoutExpired(command, 10)
        return subprocess.CompletedProcess(command, 1 if mode == "failed_exit" else 0)

    monkeypatch.setattr(diagnostic.subprocess, "run", run)
    result = diagnostic._windows_sample(repo)
    assert not result["available"] and result["error"]
    assert all(not path.parent.exists() for path in outputs)
    assert outside.exists()


def test_powershell_source_uses_documented_constrained_language_types():
    # This guard complements the executable flow tests below. Keep it aligned
    # with Microsoft's about_Language_Modes permitted-type list, not exceptions
    # that happen to work in an unrestricted local shell.
    types = {name.lower() for name in re.findall(r"\[([A-Za-z][A-Za-z0-9_.]*)\]", diagnostic.WINDOWS_SCRIPT)}
    assert types <= {"string", "char", "datetime", "int", "double", "long"}
    assert not re.search(r"(?i)(new-object|executionpolicy|languagemode\s*=|invoke-expression|add-type)", diagnostic.WINDOWS_SCRIPT)


def test_windows_timeout_reports_bounded_latest_stage_and_cleans_output(repo, monkeypatch):
    outputs = []

    def timeout(command, **kwargs):
        assert kwargs["timeout"] == 30
        outputs.append(Path(kwargs["env"]["GLD_DIAGNOSTIC_OUTPUT"]))
        kwargs["stdout"].write(b"x" * (diagnostic.MAX_COMMAND_CHARS * 2))
        kwargs["stdout"].write(b"\nReading process inventory\nMatching processes\nReading watcher task\n")
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(diagnostic.subprocess, "run", timeout)
    result = diagnostic._windows_sample(repo)
    assert not result["available"] and result["timed_out"]
    assert "exceeded 30 seconds" in result["error"]
    assert "Reading watcher task" in result["error"]
    assert len(result["error"]) < 600
    assert all(not output.parent.exists() for output in outputs)


POWERSHELL = shutil.which("pwsh") or shutil.which("powershell.exe") or shutil.which("powershell")


@pytest.mark.skipif(POWERSHELL is None, reason="PowerShell is not installed; no runtime is installed by the tests")
@pytest.mark.parametrize("scenario", ["tree", "empty", "many", "task_error"])
def test_actual_powershell_script_runs_in_constrained_language_with_fixture_processes(tmp_path, scenario):
    """Run the production script's real flow with fake read-only OS cmdlets.

    The disposable test session only tightens language mode. All fixture
    functions and the production script execute after that restriction.
    No policy is relaxed and no real process/task inventory is queried.
    """
    repo = r"C:\GLD\repo"

    def row(pid, parent, command, name="python.exe"):
        return {"ProcessId": pid, "ParentProcessId": parent, "Name": name,
                "CommandLine": command, "CreationDate": "2026-09-15T14:35:16Z",
                "KernelModeTime": "12000000", "UserModeTime": "34000000", "WorkingSetSize": "500000"}

    own = f'python "{repo}\\Codes\\readiness\\run_harmonization_prep.py" --no-chat'
    rows = [row(101, 100, own, "pythön日本語.exe"),
            row(100, 1, r"python Codes\remote\watch_and_run.py"),
            row(102, 101, r"StataMP-64.exe -b do verify.do", "StataMP-64.exe"),
            row(103, 101, f'python "{repo}\\Codes\\varprofile\\build_profiles.py"'),
            row(200, 1, r"python C:\GLD\repo-extra\Codes\readiness\run_harmonization_prep.py"),
            row(201, 1, r"python C:\other\Codes\remote\watch_and_run.py"),
            row(202, 1, f'python "prefix{repo}\\Codes\\readiness\\run_harmonization_prep.py"'),
            row(203, 1, f'python "{repo}\\Codes\\readiness\\run_harmonization_prep.py.extra"')]
    if scenario == "empty":
        rows = rows[4:]
    elif scenario == "many":
        rows += [row(pid, 101, "fixture child", "child.exe") for pid in range(300, 340)]
    fixture = tmp_path / "processes.json"
    fixture.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8-sig")
    output = tmp_path / "snapshot.json"
    harness = r'''
$ErrorActionPreference = 'Stop'
if ($ExecutionContext.SessionState.LanguageMode -eq 'FullLanguage') {
 $ExecutionContext.SessionState.LanguageMode = 'ConstrainedLanguage'
}
if ($ExecutionContext.SessionState.LanguageMode -ne 'ConstrainedLanguage') { throw 'Test must remain constrained' }
function Get-CimInstance {
 param($ClassName, $Property)
 if ($ClassName -ne 'Win32_Process') { throw 'Unexpected CIM query' }
 Get-Content -LiteralPath $env:GLD_DIAGNOSTIC_FIXTURE -Raw -Encoding utf8 | ConvertFrom-Json
}
function Get-ScheduledTask {
 param($TaskPath, $TaskName, $ErrorAction)
 if ($TaskPath -ne '\' -or $TaskName -ne 'GLD watcher') { throw 'Unexpected task query' }
 if ($env:GLD_DIAGNOSTIC_TEST_SCENARIO -eq 'task_error') { throw 'fixture task access denied' }
 @{ State = 'Running' }
}
function Get-ScheduledTaskInfo {
 param($InputObject, $ErrorAction)
 @{ LastRunTime = [datetime]'2026-09-15T14:35:00Z'; NextRunTime = [datetime]'2026-09-15T14:36:00Z'; LastTaskResult = 267009 }
}
'''
    env = {**os.environ, "GLD_DIAGNOSTIC_REPO": repo, "GLD_DIAGNOSTIC_OUTPUT": str(output),
           "GLD_DIAGNOSTIC_FIXTURE": str(fixture), "GLD_DIAGNOSTIC_TEST_SCENARIO": scenario}
    result = subprocess.run([POWERSHELL, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command",
                             harness + "\n" + diagnostic.WINDOWS_SCRIPT], env=env, capture_output=True, timeout=15)
    assert result.returncode == 0, result.stdout.decode(errors="replace") + result.stderr.decode(errors="replace")
    assert result.stdout.decode(errors="replace").splitlines() == [
        "Reading process inventory", "Matching processes", "Reading watcher task", "Writing snapshot"]
    data = json.loads(output.read_text(encoding="utf-8-sig"))
    assert not any("CommandLine" in row for row in data["processes"])
    if scenario == "empty":
        assert data["processes"] == [] and data["process_count"] == 0
    else:
        assert {row["pid"] for row in data["processes"]} >= {100, 101, 102, 103}
        assert not {200, 201, 202, 203} & {row["pid"] for row in data["processes"]}
        prep = next(row for row in data["processes"] if row["pid"] == 101)
        assert prep["name"] == "pythön日本語.exe" and prep["cpu_seconds"] == 4.6
        assert prep["working_set_bytes"] == 500000 and prep["created_at"].startswith("2026-09-15")
    if scenario == "many":
        assert len(data["processes"]) == 32 and data["process_count"] == 44 and data["truncated"]
    if scenario == "task_error":
        assert data["scheduled_task"] is None and "fixture task access denied" in data["task_error"]
    else:
        assert data["scheduled_task"]["state"] == "Running"
