"""The kb-dry-run mailbox command: the launch, the flags and the wrapper.

No test here runs the real dry run, opens a network connection or calls a
model.
"""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kb_dry_run as dry
import request_run
import watch_and_run as watcher


@pytest.fixture
def folder(tmp_path):
    survey = tmp_path / "THA_2003_LFS"
    survey.mkdir()
    return survey


def test_the_watcher_launches_the_wrapper_with_no_flag(folder, tmp_path, monkeypatch):
    monkeypatch.setattr(watcher, "RESULTS", tmp_path / "results")
    monkeypatch.setattr(watcher, "_copy_artifacts",
                        lambda *a, **k: pytest.fail("no artifact sweep"))
    seen = {}

    def run(command, **kwargs):
        seen.update(command=command)
        return subprocess.CompletedProcess(command, 0, "PASSED.", "")
    status = watcher.run_request({"id": "kb", "command": "kb-dry-run",
                                  "survey": str(folder), "args": []},
                                 runner=run)
    assert status["exit_code"] == 0
    assert Path(seen["command"][1]).name == "kb_dry_run.py"
    assert seen["command"][2:] == [str(folder)]
    assert "--no-chat" not in seen["command"]
    assert "kb-dry-run" in request_run.COMMANDS
    assert "kb-dry-run" in watcher.MAINTENANCE_COMMANDS


@pytest.mark.parametrize("args", [["--push"], ["--redraft"], ["--live"],
                                  ["--labels-live"]])
def test_the_watcher_refuses_every_flag(folder, tmp_path, monkeypatch, args):
    monkeypatch.setattr(watcher, "RESULTS", tmp_path / "results")
    status = watcher.run_request({"id": "bad", "command": "kb-dry-run",
                                  "survey": str(folder), "args": args},
                                 runner=lambda *a, **k: pytest.fail("must not launch"))
    assert status["refused"] and status["exit_code"] is None


def _repo_with_tool(tmp_path: Path, with_tool: bool) -> Path:
    repo = tmp_path / "gld-ai-agent"
    repo.mkdir()
    checkout = tmp_path / "gld-ai-agent-h2" / "Codes" / "harmonization"
    checkout.mkdir(parents=True)
    if with_tool:
        (checkout / "kb_change.py").write_text("# invented\n", encoding="utf-8")
    return repo


def test_the_wrapper_runs_the_dry_run_of_the_h2_checkout(tmp_path, capsys):
    repo = _repo_with_tool(tmp_path, with_tool=True)
    seen = {}

    def run(command, **kwargs):
        seen.update(command=command, kwargs=kwargs)
        return subprocess.CompletedProcess(command, 0)
    assert dry.main(["C:/any/survey"], runner=run, repo=repo) == 0
    tool = tmp_path / "gld-ai-agent-h2" / "Codes" / "harmonization" / "kb_change.py"
    assert seen["command"] == [sys.executable, str(tool), "--dry-run"]
    assert seen["kwargs"]["cwd"] == str(tmp_path / "gld-ai-agent-h2")
    assert seen["kwargs"]["timeout"] == dry.TIMEOUT_SECONDS
    assert "free" in capsys.readouterr().out


def test_the_wrapper_passes_the_exit_code_of_a_failed_dry_run(tmp_path):
    repo = _repo_with_tool(tmp_path, with_tool=True)
    assert dry.main([], runner=lambda c, **k: subprocess.CompletedProcess(c, 1),
                    repo=repo) == 1


def test_the_wrapper_stops_with_a_message_when_the_tool_is_missing(tmp_path, capsys):
    repo = _repo_with_tool(tmp_path, with_tool=False)
    assert dry.main([], runner=lambda *a, **k: pytest.fail("must not launch"),
                    repo=repo) == 1
    assert "setup-harmonization-2 first" in capsys.readouterr().out


def test_the_wrapper_reports_a_timeout(tmp_path, capsys):
    repo = _repo_with_tool(tmp_path, with_tool=True)

    def run(command, **kwargs):
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])
    assert dry.main([], runner=run, repo=repo) == 124
    assert "did not end" in capsys.readouterr().out


# DRY_RUN_SECONDS of Codes/harmonization/kb_change.py on harmonization-2.
# That file is not on this branch, so the test holds the number.
KB_CHANGE_DRY_RUN_SECONDS = 3000


def test_the_limit_is_above_the_dry_run_and_below_the_watcher():
    # K4 run 5: the wrapper limit must let the dry run end with its own
    # report, and the watcher must not stop the wrapper first.
    assert KB_CHANGE_DRY_RUN_SECONDS < dry.TIMEOUT_SECONDS < watcher.RUN_TIMEOUT_SECONDS


def test_run_tree_gives_no_input_and_returns_the_exit_code(tmp_path):
    code = "import sys; data = sys.stdin.read(); sys.exit(3 if data == '' else 4)"
    assert dry.run_tree([sys.executable, "-c", code], cwd=str(tmp_path),
                        timeout=30) == 3


@pytest.mark.skipif(sys.platform.startswith("win"), reason="POSIX process groups")
def test_a_timeout_ends_the_child_and_the_grandchild(tmp_path):
    marker = tmp_path / "grandchild.pid"
    grandchild = ("import time, pathlib, os; "
                  f"pathlib.Path({str(marker)!r}).write_text(str(os.getpid())); "
                  "time.sleep(60)")
    child = ("import subprocess, sys, time; "
             f"subprocess.Popen([sys.executable, '-c', {grandchild!r}]); "
             "time.sleep(60)")
    with pytest.raises(subprocess.TimeoutExpired):
        dry.run_tree([sys.executable, "-c", child], cwd=str(tmp_path), timeout=3)
    pid = int(marker.read_text())
    import os, time
    for _ in range(50):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.1)
    else:
        pytest.fail("the grandchild still runs after the timeout")


def test_run_tree_starts_the_child_with_no_input_in_its_own_group(tmp_path, monkeypatch):
    # CHANGED (2026-10-10, tree kill): the wrapper test asserted
    # stdin=DEVNULL on the runner call. The runner is now run_tree, which
    # starts the process itself, so this test records the Popen arguments
    # and asserts DEVNULL there, with the own process group or session.
    seen = {}

    class FakePopen:
        def __init__(self, command, **kwargs):
            seen.update(kwargs)
            self.pid = 4242

        def wait(self, timeout=None):
            return 0
    monkeypatch.setattr(dry.subprocess, "Popen", FakePopen)
    assert dry.run_tree(["x"], cwd=str(tmp_path), timeout=5) == 0
    assert seen["stdin"] is subprocess.DEVNULL
    if dry.os.name == "nt":
        assert seen["creationflags"] == subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        assert seen["start_new_session"] is True


def test_the_windows_kill_uses_taskkill_and_then_kills_the_child(monkeypatch):
    calls = []

    class FakeProc:
        pid = 4242
        killed = False

        def poll(self):
            return None if not self.killed else -9

        def kill(self):
            self.killed = True
            calls.append("kill")

        def wait(self, timeout=None):
            return -9

    def failing_run(command, **kwargs):
        calls.append(list(command))
        raise OSError("taskkill missing")
    import pathlib
    monkeypatch.setattr(dry.os, "name", "nt")
    monkeypatch.setattr(dry, "Path", pathlib.PureWindowsPath)
    monkeypatch.setattr(dry.subprocess, "run", failing_run)
    monkeypatch.setenv("SystemRoot", r"C:\Windows")
    dry._kill_tree(FakeProc())
    assert calls[0] == [r"C:\Windows\System32\taskkill.exe", "/PID", "4242", "/T", "/F"]
    assert calls[1] == "kill"
