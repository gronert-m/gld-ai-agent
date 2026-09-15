"""Check hidden Windows launch contracts without starting a worker."""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import quiet_task


@pytest.fixture
def installation(tmp_path, monkeypatch):
    repo = tmp_path / "Repository with spaces"
    remote = repo / "Codes" / "remote"
    remote.mkdir(parents=True)
    wrapper = remote / "quiet_task.py"
    wrapper.touch()
    for script in quiet_task.WORKERS.values():
        (remote / script).touch()
    python_dir = tmp_path / "Python installation"
    python_dir.mkdir()
    pythonw = python_dir / "pythonw.exe"
    pythonw.touch()
    python = python_dir / "python.exe"
    python.touch()
    monkeypatch.setattr(quiet_task, "__file__", str(wrapper))
    monkeypatch.setattr(quiet_task.sys, "executable", str(pythonw))
    monkeypatch.setattr(quiet_task.subprocess, "STARTUPINFO",
                        lambda: SimpleNamespace(dwFlags=0, wShowWindow=None), raising=False)
    monkeypatch.setattr(quiet_task.subprocess, "STARTF_USESHOWWINDOW", 1, raising=False)
    monkeypatch.setattr(quiet_task.subprocess, "SW_HIDE", 0, raising=False)
    monkeypatch.setattr(quiet_task.subprocess, "CREATE_NEW_CONSOLE", 16, raising=False)
    return repo, python


@pytest.mark.parametrize("worker", ["watcher", "diagnostics"])
def test_hidden_console_uses_only_fixed_worker_and_explicit_handles(installation, worker, monkeypatch):
    repo, python = installation
    monkeypatch.setenv("SYSTEMROOT", "C:\\Windows")
    monkeypatch.setenv("PYTHONIOENCODING", "ascii")
    seen = {}

    def run(command, **kwargs):
        seen.update(command=command, **kwargs)
        kwargs["stdout"].write("worker console: café\n".encode("utf-8"))
        return SimpleNamespace(returncode=0)

    assert quiet_task.main(["--worker", worker, "--repo", str(repo)],
                           runner=run, os_name="nt") == 0

    command = [str(python), str(repo / "Codes" / "remote" / quiet_task.WORKERS[worker])]
    if worker == "diagnostics":
        command += ["--repo", str(repo)]
    assert seen["command"] == command
    assert seen["creationflags"] == 16
    assert seen["startupinfo"].dwFlags & 1
    assert seen["startupinfo"].wShowWindow == 0
    assert seen["stdin"] == subprocess.DEVNULL
    assert seen["stderr"] == subprocess.STDOUT
    assert seen["shell"] is False
    assert seen["check"] is False
    assert seen["cwd"] == str(repo)
    assert seen["env"]["SYSTEMROOT"] == "C:\\Windows"
    assert {name: seen["env"][name] for name in (
        "PYTHONUNBUFFERED", "PYTHONUTF8", "PYTHONIOENCODING",
    )} == {"PYTHONUNBUFFERED": "1", "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    assert seen["stdout"].closed
    assert (repo / "runs" / f".quiet-{worker}.log").read_text() == "worker console: café\n"


@pytest.mark.parametrize("exit_code", [0, 1, 37, -9])
def test_actual_worker_exit_is_returned(installation, exit_code):
    repo, _ = installation
    run = mock.Mock(return_value=SimpleNamespace(returncode=exit_code))

    assert quiet_task.main(["--worker", "watcher", "--repo", str(repo)],
                           runner=run, os_name="nt") == exit_code
    run.assert_called_once()


def test_only_latest_tick_is_logged_without_touching_other_worker_log(installation):
    repo, _ = installation
    runs = repo / "runs"
    runs.mkdir()
    (runs / ".quiet-watcher.log").write_text("old tick with long output")
    (runs / ".quiet-diagnostics.log").write_text("other worker")

    def run(command, **kwargs):
        kwargs["stdout"].write(b"new tick")
        return SimpleNamespace(returncode=0)

    assert quiet_task.main(["--worker", "watcher", "--repo", str(repo)],
                           runner=run, os_name="nt") == 0

    assert (runs / ".quiet-watcher.log").read_text() == "new tick"
    assert (runs / ".quiet-diagnostics.log").read_text() == "other worker"


def test_launch_failure_is_logged_with_pythonw_missing_standard_streams(installation):
    repo, _ = installation
    run = mock.Mock(side_effect=OSError("could not start worker"))
    with mock.patch.object(sys, "stdout", None), mock.patch.object(sys, "stderr", None):
        result = quiet_task.main(["--worker", "diagnostics", "--repo", str(repo)],
                                 runner=run, os_name="nt")

    assert result == 1
    log = (repo / "runs" / ".quiet-diagnostics.log").read_text()
    assert "OSError" in log
    assert "could not start worker" in log


@pytest.mark.parametrize("missing", ["python", "script"])
def test_missing_dependency_fails_before_launch_and_logs_locally(installation, missing):
    repo, python = installation
    target = python if missing == "python" else repo / "Codes" / "remote" / "watch_and_run.py"
    target.unlink()
    run = mock.Mock()

    assert quiet_task.main(["--worker", "watcher", "--repo", str(repo)],
                           runner=run, os_name="nt") == 1

    run.assert_not_called()
    assert "FileNotFoundError" in (repo / "runs" / ".quiet-watcher.log").read_text()


def test_foreign_repo_is_never_launched_or_written(installation, tmp_path):
    repo, _ = installation
    foreign = tmp_path / "Other repository"
    foreign.mkdir()
    run = mock.Mock()

    assert quiet_task.main(["--worker", "watcher", "--repo", str(foreign)],
                           runner=run, os_name="nt") == 1

    run.assert_not_called()
    assert not list(foreign.iterdir())
    assert "absolute repository containing this wrapper" in (
        repo / "runs" / ".quiet-watcher.log").read_text()


@pytest.mark.parametrize("arguments", [
    ["--worker", "powershell", "--repo", "unused"],
    ["--worker", "watcher", "--repo", "unused", "--force"],
])
def test_invalid_worker_or_extra_arguments_cannot_launch_under_pythonw(arguments):
    run = mock.Mock()
    with mock.patch.object(sys, "stdout", None), mock.patch.object(sys, "stderr", None):
        assert quiet_task.main(arguments, runner=run, os_name="nt") == 2
    run.assert_not_called()


def test_relative_repo_is_refused_even_when_it_resolves_to_installation(installation, monkeypatch):
    repo, _ = installation
    monkeypatch.chdir(repo)
    run = mock.Mock()

    assert quiet_task.main(["--worker", "watcher", "--repo", "."],
                           runner=run, os_name="nt") == 1
    run.assert_not_called()


def test_non_windows_host_does_not_start_worker(installation):
    repo, _ = installation
    run = mock.Mock()

    assert quiet_task.main(["--worker", "watcher", "--repo", str(repo)],
                           runner=run, os_name="posix") == 1
    run.assert_not_called()


def test_worker_symlink_outside_installation_is_refused(installation, tmp_path):
    repo, _ = installation
    script = repo / "Codes" / "remote" / "watch_and_run.py"
    script.unlink()
    foreign = tmp_path / "foreign.py"
    foreign.touch()
    script.symlink_to(foreign)
    run = mock.Mock()

    assert quiet_task.main(["--worker", "watcher", "--repo", str(repo)],
                           runner=run, os_name="nt") == 1
    run.assert_not_called()


def test_local_log_symlink_cannot_truncate_another_file(installation, tmp_path):
    repo, _ = installation
    runs = repo / "runs"
    runs.mkdir()
    foreign = tmp_path / "preserve.txt"
    foreign.write_text("preserve")
    (runs / ".quiet-watcher.log").symlink_to(foreign)
    run = mock.Mock()

    assert quiet_task.main(["--worker", "watcher", "--repo", str(repo)],
                           runner=run, os_name="nt") == 1
    run.assert_not_called()
    assert foreign.read_text() == "preserve"


@pytest.mark.parametrize("python", [
    r"C:\Python 313\python.exe", r"C:/Python 313/pythonw.exe",
    r'"C:\Python 313\subdir\..\PYTHON.EXE"',
])
def test_expected_action_uses_normalized_pythonw_sibling_and_quoted_fixed_args(python):
    repo = Path("Repository with spaces")

    action = quiet_task.expected_action(repo, python, "diagnostics")

    assert action["command"] == r"C:\Python 313\pythonw.exe"
    assert action["arguments"] == subprocess.list2cmdline([
        str(repo / "Codes" / "remote" / "quiet_task.py"),
        "--worker", "diagnostics", "--repo", str(repo),
    ])
    assert action["working_directory"] == str(repo)


@pytest.mark.parametrize("python, worker", [
    (r"C:\Python\python.exe", "powershell"),
    (r"C:\Windows\cmd.exe", "watcher"),
    ("python.exe", "watcher"),
])
def test_expected_action_rejects_nonfixed_executables_and_workers(python, worker):
    with pytest.raises(ValueError):
        quiet_task.expected_action(Path("repo"), python, worker)
