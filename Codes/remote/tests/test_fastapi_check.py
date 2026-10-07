"""The fastapi-check mailbox command: the launch, the flags and the masks.

No test here opens a network connection or installs a package.
"""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fastapi_check as check
import request_run
import watch_and_run as watcher


@pytest.fixture
def folder(tmp_path):
    survey = tmp_path / "THA_2003_LFS"
    survey.mkdir()
    return survey


def test_the_watcher_launches_the_check_with_the_allowed_flags(folder, tmp_path, monkeypatch):
    monkeypatch.setattr(watcher, "RESULTS", tmp_path / "results")
    monkeypatch.setattr(watcher, "_copy_artifacts",
                        lambda *a, **k: pytest.fail("no artifact sweep"))
    seen = {}

    def run(command, **kwargs):
        seen.update(command=command)
        return subprocess.CompletedProcess(command, 0, "[PASS] x: y", "")
    args = ["--install", "--server=https://example.org/health"]
    status = watcher.run_request({"id": "check", "command": "fastapi-check",
                                  "survey": str(folder), "args": args},
                                 runner=run)
    assert status["exit_code"] == 0
    assert Path(seen["command"][1]).name == "fastapi_check.py"
    assert seen["command"][2:] == ["--no-report", str(folder), *args]
    assert "--no-chat" not in seen["command"]
    assert "fastapi-check" in request_run.COMMANDS


@pytest.mark.parametrize("args", [["--live"], ["--force"], ["install"],
                                  ["--labels-live"]])
def test_the_watcher_refuses_other_flags(folder, tmp_path, monkeypatch, args):
    monkeypatch.setattr(watcher, "RESULTS", tmp_path / "results")
    status = watcher.run_request({"id": "bad", "command": "fastapi-check",
                                  "survey": str(folder), "args": args},
                                 runner=lambda *a, **k: pytest.fail("must not launch"))
    assert status["refused"] and status["exit_code"] is None


def test_mask_hides_a_user_name_and_password_in_an_address():
    assert check.mask("http://alice:secret@proxy.example:8080") == \
        "http://***@proxy.example:8080"
    assert check.mask("https://pypi.org/simple/") == "https://pypi.org/simple/"


def test_main_runs_offline_and_writes_no_report_with_no_report(folder, monkeypatch, capsys):
    for name in ("check_package_index", "check_public_https",
                 "check_local_server"):
        monkeypatch.setattr(check, name, lambda: None)
    monkeypatch.setattr(check, "RESULTS", [])
    monkeypatch.setattr(check, "REPORT", folder / "report.txt")
    assert check.main([str(folder), "--no-report"]) == 0
    assert not (folder / "report.txt").exists()
    out = capsys.readouterr().out
    assert "[INFO] python:" in out and "0 check(s) failed." in out


def test_a_failed_hosted_server_gives_exit_1(folder, monkeypatch):
    for name in ("check_package_index", "check_public_https",
                 "check_local_server"):
        monkeypatch.setattr(check, name, lambda: None)
    monkeypatch.setattr(check, "RESULTS", [])

    def refuse(*a, **k):
        raise OSError("no route")
    monkeypatch.setattr(check.urllib.request, "urlopen", refuse)
    assert check.main([str(folder), "--no-report",
                       "--server=https://example.invalid/"]) == 1
    assert check.RESULTS[-1][:2] == ("hosted server", "FAIL")
