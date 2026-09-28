#!/usr/bin/env python3
"""The promises of setup-harmonization-2 (2026-09-28).

The git steps run for real against local bare repositories in a
temporary folder. The two Python steps (the launcher writer and the
plan page) go to a fake runner. Thus no test starts a real script,
calls a model or uses the network.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path, PurePosixPath, PureWindowsPath
from types import SimpleNamespace
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import request_run
import setup_harmonization_2 as setup
import setup_shortcuts
import watch_and_run as watcher

GIT_ENV = {"GIT_AUTHOR_NAME": "test", "GIT_AUTHOR_EMAIL": "test@invalid",
           "GIT_COMMITTER_NAME": "test",
           "GIT_COMMITTER_EMAIL": "test@invalid"}


def git(cwd: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main",
         *args], cwd=cwd, env={**os.environ, **GIT_ENV},
        capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def commit(folder: Path, files: dict[str, str], message: str) -> str:
    for name, text in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    git(folder, "add", "-A")
    git(folder, "commit", "-q", "-m", message)
    return git(folder, "rev-parse", "HEAD")


class Runner:
    """Real git, fake Python scripts. Records every script call."""

    def __init__(self, code: int = 0):
        self.code = code
        self.calls: list[tuple[list[str], dict]] = []

    def __call__(self, command, **kwargs):
        if command[0] == "git":
            return subprocess.run(command, **kwargs)
        self.calls.append((list(command), kwargs))
        return subprocess.CompletedProcess(command, self.code,
                                           "wrote harmonization.bat\n", "")


@pytest.fixture
def world(tmp_path):
    """A bare origin with harmonization-prep-2 and harmonization-2, and
    a clone of it on harmonization-prep-2 as the watcher's REPO."""
    origin = tmp_path / "origin.git"
    git(tmp_path, "init", "--bare", "-q", str(origin))
    seed = tmp_path / "seed"
    git(tmp_path, "init", "-q", str(seed))
    git(seed, "remote", "add", "origin", str(origin))
    git(seed, "switch", "-q", "-c", "harmonization-prep-2")
    commit(seed, {"README.md": "prep-2\n"}, "prep-2")
    git(seed, "push", "-q", "origin", "harmonization-prep-2")
    git(seed, "switch", "-q", "-c", "harmonization-2")
    first = commit(seed, {
        "Codes/remote/setup_shortcuts.py": "# h2 writer\n",
        "Codes/harmonization/harmonize.py": "# h2 page\n"}, "h2")
    git(seed, "push", "-q", "origin", "harmonization-2")
    repo = tmp_path / "gld-ai-agent"
    git(tmp_path, "clone", "-q", "-b", "harmonization-prep-2", str(origin),
        str(repo))
    return SimpleNamespace(tmp=tmp_path, origin=origin, seed=seed,
                           repo=repo, first=first,
                           checkout=tmp_path / "gld-ai-agent-h2")


def advance(world, text: str = "# h2 page, newer\n") -> str:
    """One new commit on origin's harmonization-2. Returns its hash."""
    new = commit(world.seed, {"Codes/harmonization/harmonize.py": text},
                 "newer")
    git(world.seed, "push", "-q", "origin", "harmonization-2")
    return new


def run(world, argv=(), runner=None):
    runner = runner or Runner()
    code = setup.main(list(argv), repo=world.repo, runner=runner)
    return code, runner


def head(folder: Path) -> str:
    return git(folder, "rev-parse", "HEAD")


def branch(folder: Path) -> str:
    return git(folder, "symbolic-ref", "--short", "HEAD")


# ---- the checkout folder ---------------------------------------------

def test_the_checkout_path_is_built_from_the_repository():
    assert (setup.checkout_path(
        PureWindowsPath(r"C:\Users\wb510859\GitHub\gld-ai-agent"))
        == PureWindowsPath(r"C:\Users\wb510859\GitHub\gld-ai-agent-h2"))
    assert (setup.checkout_path(PurePosixPath("/Users/a/gld-ai-agent"))
            == PurePosixPath("/Users/a/gld-ai-agent-h2"))


def test_a_new_folder_becomes_a_worktree_on_harmonization_2(world, capsys):
    new = advance(world)
    code, runner = run(world)
    out = capsys.readouterr().out
    assert code == 0, out
    assert branch(world.checkout) == "harmonization-2"
    assert head(world.checkout) == new, "the fetch brought the new commit"
    assert git(world.checkout, "rev-parse", "--abbrev-ref",
               "harmonization-2@{upstream}") == "origin/harmonization-2"
    assert branch(world.repo) == "harmonization-prep-2", \
        "the watcher's own checkout stays on its branch"
    for step in ("1. Fetched", "2. Made the checkout", "3. Writing",
                 "4. Skipped", "Done."):
        assert step in out


def test_an_existing_local_branch_is_used_and_moved_forward(world):
    git(world.repo, "branch", "-q", "--no-track", "harmonization-2",
        "origin/harmonization-2")
    new = advance(world)
    code, _ = run(world)
    assert code == 0
    assert branch(world.checkout) == "harmonization-2"
    assert head(world.checkout) == new


def test_a_local_branch_with_its_own_commits_is_refused(world, capsys):
    git(world.repo, "branch", "-q", "harmonization-2",
        "origin/harmonization-2")
    side = world.tmp / "side"
    git(world.repo, "worktree", "add", "-q", str(side), "harmonization-2")
    commit(side, {"local.txt": "mine\n"}, "local work")
    git(world.repo, "worktree", "remove", str(side))
    advance(world)
    local = git(world.repo, "rev-parse", "harmonization-2")
    code, runner = run(world)
    assert code == 1
    assert "cannot move forward" in capsys.readouterr().out
    assert not world.checkout.exists()
    assert git(world.repo, "rev-parse", "harmonization-2") == local
    assert runner.calls == []


def test_a_branch_held_by_another_worktree_is_refused(world, capsys):
    elsewhere = world.tmp / "elsewhere"
    git(world.repo, "worktree", "add", "-q", "-b", "harmonization-2",
        str(elsewhere), "origin/harmonization-2")
    code, runner = run(world)
    assert code == 1
    assert "checked out in another worktree" in capsys.readouterr().out
    assert not world.checkout.exists()
    assert runner.calls == []


# ---- an existing checkout ---------------------------------------------

def test_an_existing_clean_worktree_fast_forwards(world, capsys):
    assert run(world)[0] == 0
    new = advance(world)
    code, runner = run(world)
    assert code == 0
    assert head(world.checkout) == new
    assert "2. Moved the checkout" in capsys.readouterr().out
    assert len(runner.calls) == 1, "the launchers are written again"


def test_an_up_to_date_worktree_stays_and_the_launchers_run(world, capsys):
    assert run(world)[0] == 0
    code, runner = run(world)
    assert code == 0
    assert head(world.checkout) == world.first
    assert "is already at" in capsys.readouterr().out
    assert len(runner.calls) == 1


def test_an_untracked_file_does_not_block_the_fast_forward(world):
    assert run(world)[0] == 0
    stray = world.checkout / "notes.txt"
    stray.write_text("keep me\n")
    new = advance(world)
    assert run(world)[0] == 0
    assert head(world.checkout) == new
    assert stray.read_text() == "keep me\n"


def test_a_dirty_worktree_is_refused_with_no_change(world, capsys):
    assert run(world)[0] == 0
    # The edited file is not in the new commit, so git alone would
    # fast-forward and keep the edit. The setup must refuse anyway.
    edited = world.checkout / "Codes" / "remote" / "setup_shortcuts.py"
    edited.write_text("# my edit\n")
    advance(world)
    code, runner = run(world)
    assert code == 1
    assert "uncommitted changes" in capsys.readouterr().out
    assert head(world.checkout) == world.first
    assert edited.read_text() == "# my edit\n"
    assert runner.calls == [], "no launcher is written after a refusal"


def test_a_worktree_on_another_branch_is_refused(world, capsys):
    assert run(world)[0] == 0
    git(world.checkout, "switch", "-q", "-c", "other")
    advance(world)
    code, runner = run(world)
    assert code == 1
    assert "on the branch other" in capsys.readouterr().out
    assert branch(world.checkout) == "other"
    assert head(world.checkout) == world.first
    assert runner.calls == []


def test_a_diverged_branch_is_refused(world, capsys):
    assert run(world)[0] == 0
    mine = commit(world.checkout, {"local.txt": "mine\n"}, "local work")
    advance(world)
    code, runner = run(world)
    assert code == 1
    assert "cannot fast-forward" in capsys.readouterr().out
    assert head(world.checkout) == mine
    assert runner.calls == []


def test_a_folder_that_is_not_a_worktree_is_refused(world, capsys):
    world.checkout.mkdir()
    (world.checkout / "notes.txt").write_text("keep me\n")
    code, runner = run(world)
    assert code == 1
    assert "is not a worktree of" in capsys.readouterr().out
    assert [p.name for p in world.checkout.iterdir()] == ["notes.txt"]
    assert runner.calls == []


def test_a_separate_clone_at_the_folder_is_refused(world, capsys):
    # A clone has its own origin refs, which this fetch does not move.
    git(world.tmp, "clone", "-q", "-b", "harmonization-2",
        str(world.origin), str(world.checkout))
    advance(world)
    code, runner = run(world)
    assert code == 1
    assert "is not a worktree of" in capsys.readouterr().out
    assert head(world.checkout) == world.first
    assert runner.calls == []


def test_a_failed_fetch_stops_before_any_change(world, capsys):
    git(world.repo, "remote", "set-url", "origin",
        str(world.tmp / "missing.git"))
    code, runner = run(world)
    assert code == 1
    assert "The fetch of harmonization-2 from origin failed" in \
        capsys.readouterr().out
    assert not world.checkout.exists()
    assert runner.calls == []


# ---- the two script steps ---------------------------------------------

def test_the_launcher_writer_runs_from_the_checkout(world):
    code, runner = run(world)
    assert code == 0
    command, kwargs = runner.calls[0]
    assert command == [sys.executable, str(world.checkout / "Codes" /
                                          "remote" / "setup_shortcuts.py")]
    assert kwargs["stdin"] == subprocess.DEVNULL


def test_a_failed_launcher_writer_stops_before_the_page(world, capsys):
    survey = world.tmp / "GEO_2024_LFS"
    survey.mkdir()
    code, runner = run(world, [str(survey)], Runner(code=1))
    assert code == 1
    assert "setup_shortcuts.py exited 1" in capsys.readouterr().out
    assert len(runner.calls) == 1


def test_the_page_runs_with_the_input_closed(world, capsys):
    survey = world.tmp / "GEO_2024_LFS"
    survey.mkdir()
    code, runner = run(world, [str(survey)])
    assert code == 0
    assert len(runner.calls) == 2
    command, kwargs = runner.calls[1]
    assert command == [sys.executable,
                       str(world.checkout / "Codes" / "harmonization" /
                           "harmonize.py"),
                       str(survey), "--plain"]
    assert kwargs["stdin"] == subprocess.DEVNULL, "no answer is given"
    assert kwargs["timeout"] > 0
    assert "4. Showing the plan page" in capsys.readouterr().out


@pytest.mark.parametrize("slot", ["", ".", "missing"])
def test_the_page_is_skipped_without_a_survey_folder(world, capsys, slot):
    if slot == "missing":
        slot = str(world.tmp / "missing")
    code, runner = run(world, [slot])
    assert code == 0
    assert len(runner.calls) == 1, "only the launcher writer runs"
    assert "4. Skipped the plan page" in capsys.readouterr().out


# ---- the mailbox command ----------------------------------------------

def test_request_run_accepts_the_command(tmp_path):
    survey = tmp_path / "GEO_2024_LFS"
    survey.mkdir()
    requests = tmp_path / "runs" / "requests"
    with mock.patch.object(request_run, "REPO", tmp_path), \
            mock.patch.object(request_run, "REQUESTS", requests):
        code = request_run.main([str(survey), "--command",
                                 "setup-harmonization-2", "--no-push"])
    assert code == 0
    saved = json.loads(next(requests.glob("*.json")).read_text())
    assert saved["command"] == "setup-harmonization-2"
    assert saved["billable_ok"] == [] and saved["args"] == []


def test_the_watcher_dispatches_the_command(tmp_path, monkeypatch):
    survey = tmp_path / "GEO_2024_LFS"
    (survey / "Work").mkdir(parents=True)
    (survey / "Work" / "data_log.md").write_text("# stays put")
    monkeypatch.setattr(watcher, "RESULTS", tmp_path / "results")
    assert "setup-harmonization-2" in watcher.MAINTENANCE_COMMANDS
    assert set(request_run.COMMANDS) == set(watcher._launchers())
    seen = []

    def fake(command, **kwargs):
        seen.append(list(command))
        return SimpleNamespace(returncode=0, stdout="Done.", stderr="")

    status = watcher.run_request(
        {"id": "r1", "command": "setup-harmonization-2",
         "survey": str(survey), "args": []}, runner=fake)
    assert status["exit_code"] == 0
    assert seen == [[sys.executable,
                     str(watcher.REPO / "Codes" / "remote" /
                         "setup_harmonization_2.py"),
                     str(survey)]], "no --no-chat and no other flag"
    assert not (tmp_path / "results" / "r1" / "artifacts").exists()


def test_the_watcher_refuses_a_flag_for_the_command(tmp_path, monkeypatch):
    survey = tmp_path / "GEO_2024_LFS"
    survey.mkdir()
    monkeypatch.setattr(watcher, "RESULTS", tmp_path / "results")
    status = watcher.run_request(
        {"id": "r1", "command": "setup-harmonization-2",
         "survey": str(survey), "args": ["--plain"]},
        runner=lambda *a, **k: pytest.fail("must not run"))
    assert "look-and-report" in status["refused"]


def test_the_prep_2_shortcuts_skip_both_harmonization_launchers(tmp_path):
    written = setup_shortcuts.write_launchers(tmp_path / "WindowsApps")
    assert "harmonization.bat" not in written
    assert "harmonization-diagnose.bat" not in written
    assert "setup-harmonization-2.bat" not in written


# ---- the push setting of the watcher's repository -------------------

def test_push_default_matching_is_refused_with_no_change(world, capsys):
    git(world.repo, "config", "push.default", "matching")
    before = git(world.repo, "worktree", "list", "--porcelain")
    branches = git(world.repo, "branch", "--list")
    code, runner = run(world)
    out = capsys.readouterr().out
    assert code == 1
    assert "push.default=matching" in out
    assert "config push.default simple" in out
    assert not world.checkout.exists()
    assert git(world.repo, "worktree", "list", "--porcelain") == before
    assert git(world.repo, "branch", "--list") == branches
    assert runner.calls == [], "no launcher and no page after a refusal"


def test_push_default_simple_goes_on(world, capsys):
    git(world.repo, "config", "push.default", "simple")
    code, _ = run(world)
    assert code == 0, capsys.readouterr().out
    assert branch(world.checkout) == "harmonization-2"
