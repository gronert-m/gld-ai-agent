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
    assert seen["kwargs"]["stdin"] is subprocess.DEVNULL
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
