#!/usr/bin/env python3
"""Set up the harmonization-2 checkout on this machine.

    python setup_harmonization_2.py ["<survey folder>"]

The mailbox command "setup-harmonization-2" runs this script on the
laptop. The watcher passes the request's survey slot as the argument.
The script does four steps and prints one line for each step:

1. Fetch the branch harmonization-2 from origin into
   refs/remotes/origin/harmonization-2, in this repository.
2. Make the checkout folder <repository>-h2 beside this repository.
   A new folder becomes a git worktree on the local branch
   harmonization-2, which tracks origin/harmonization-2. An existing
   worktree on that branch moves forward to origin/harmonization-2
   with a fast-forward merge. A folder with changes to tracked files,
   on another branch, or with commits that origin does not have stays
   as it is. The script then exits 1.
3. Run the checkout's own Codes/remote/setup_shortcuts.py. It writes
   the launchers, so that `harmonization "<folder>"` opens the plan
   page of harmonization-2.
4. If the argument names a folder, show the plan page of that folder
   with the input closed. The page ends with "Nothing ran.", so it
   gets no answer, makes no model call and writes no file.

The script never runs a billable step, never answers the prompt, and
never deletes a file or folder.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path, PurePath

REPO = Path(__file__).resolve().parents[2]
BRANCH = "harmonization-2"
REMOTE_REF = f"refs/remotes/origin/{BRANCH}"
GIT_TIMEOUT_SECONDS = 600
SCRIPT_TIMEOUT_SECONDS = 600


def checkout_path(repo: PurePath) -> PurePath:
    """The checkout folder beside the repository: <name>-h2."""
    return repo.parent / (repo.name + "-h2")


def _run(runner, command: list[str], cwd: Path,
         timeout: int) -> subprocess.CompletedProcess:
    """Run one command with no input, and capture what it prints.

    A timeout or a missing program becomes a result that is not 0, so
    the caller prints the reason and stops.
    """
    env = {**os.environ, "GIT_ASK_YESNO": "false",
           "GIT_TERMINAL_PROMPT": "0", "PYTHONIOENCODING": "utf-8"}
    try:
        return runner(command, cwd=str(cwd), env=env, capture_output=True,
                      text=True, encoding="utf-8", errors="replace",
                      timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(
            command, 124, "", f"stopped after {timeout} seconds\n")
    except OSError as exc:
        return subprocess.CompletedProcess(command, 127, "", f"{exc}\n")


def _git(runner, cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return _run(runner, ["git", "-c", "gc.auto=0", *args], cwd,
                GIT_TIMEOUT_SECONDS)


def _said(result: subprocess.CompletedProcess) -> str:
    """What a command printed, in one line."""
    text = ((result.stderr or "") + (result.stdout or "")).strip()
    return " ".join(text.split()) or f"exit code {result.returncode}"


def _show(result: subprocess.CompletedProcess) -> None:
    """Print the output of a child script, indented."""
    for stream in (result.stdout, result.stderr):
        for line in (stream or "").splitlines():
            print(f"   {line}".rstrip())


def _same(a: PurePath | str, b: PurePath | str) -> bool:
    """True when two paths name the same folder."""
    return (os.path.normcase(str(Path(a).resolve()))
            == os.path.normcase(str(Path(b).resolve())))


class Refused(Exception):
    """A step that stops the setup. The text says why."""


def check_push_default(repo: Path, runner) -> None:
    """Refuse when git pushes every matching branch.

    The watcher pushes with a bare "git push". With push.default=matching,
    that push also sends the local harmonization-2, which falls behind
    origin after the next change there. The push is then rejected, and
    the mailbox results cannot come back. The default, simple, pushes the
    current branch only.
    """
    result = _git(runner, repo, "config", "--get", "push.default")
    if (result.stdout or "").strip().lower() == "matching":
        raise Refused(
            "This repository pushes with push.default=matching. A second "
            "local branch would make the watcher's push fail. Run this "
            "first, then send the request again: git -C "
            f"\"{repo}\" config push.default simple")


def fetch(repo: Path, runner) -> str:
    """Step 1. Returns the commit of origin/harmonization-2."""
    result = _git(runner, repo, "fetch", "origin",
                  f"+refs/heads/{BRANCH}:{REMOTE_REF}")
    if result.returncode != 0:
        raise Refused(f"The fetch of {BRANCH} from origin failed: "
                      f"{_said(result)}")
    return _rev(repo, REMOTE_REF, runner)


def _rev(cwd: Path, ref: str, runner) -> str:
    result = _git(runner, cwd, "rev-parse", "--verify", "--quiet",
                  f"{ref}^{{commit}}")
    return result.stdout.strip() if result.returncode == 0 else ""


def _is_ancestor(cwd: Path, old: str, new: str, runner) -> bool:
    return _git(runner, cwd, "merge-base", "--is-ancestor",
                old, new).returncode == 0


def _holder(repo: Path, runner) -> str | None:
    """The worktree folder that has the local branch checked out."""
    result = _git(runner, repo, "worktree", "list", "--porcelain")
    folder = None
    for line in result.stdout.splitlines():
        if line.startswith("worktree "):
            folder = line[len("worktree "):]
        elif line == f"branch refs/heads/{BRANCH}":
            return folder
    return None


def _fast_forward(checkout: Path, target: str, runner) -> str:
    """Move the checkout to target. Returns "" or what git said."""
    result = _git(runner, checkout, "merge", "--ff-only", target)
    return "" if result.returncode == 0 else _said(result)


def make_checkout(repo: Path, checkout: Path, target: str, runner) -> str:
    """Step 2 for a new folder. Returns the line to print."""
    holder = _holder(repo, runner)
    if holder is not None:
        text = (f"The branch {BRANCH} is checked out in another worktree: "
                f"{holder}. Nothing changed.")
        if not Path(holder).exists():
            text += (" That folder is missing. `git worktree prune` in "
                     f"{repo} clears the old entry.")
        raise Refused(text)
    local = _rev(repo, f"refs/heads/{BRANCH}", runner)
    if not local:
        add = ("worktree", "add", "--track", "-b", BRANCH, str(checkout),
               f"origin/{BRANCH}")
    elif _is_ancestor(repo, local, target, runner):
        add = ("worktree", "add", str(checkout), BRANCH)
    else:
        raise Refused(f"The local branch {BRANCH} has commits that "
                      f"origin/{BRANCH} does not have, so it cannot move "
                      "forward. Nothing changed.")
    result = _git(runner, repo, *add)
    if result.returncode != 0:
        raise Refused(f"git worktree add failed: {_said(result)}")
    failed = _fast_forward(checkout, target, runner) if local else ""
    if failed:
        raise Refused(f"The checkout {checkout} is made, but it did not "
                      f"move forward to {target[:7]}: {failed}")
    return (f"2. Made the checkout {checkout} on {BRANCH} at "
            f"{target[:7]}.")


def update_checkout(repo: Path, checkout: Path, target: str,
                    runner) -> str:
    """Step 2 for a folder that exists. Returns the line to print."""
    top = _git(runner, checkout, "rev-parse", "--show-toplevel")
    common = _git(runner, checkout, "rev-parse", "--git-common-dir")
    ours = _git(runner, repo, "rev-parse", "--git-common-dir")
    if (top.returncode != 0 or common.returncode != 0
            or not _same(top.stdout.strip(), checkout)
            or not _same(checkout / common.stdout.strip(),
                         repo / ours.stdout.strip())):
        raise Refused(f"{checkout} exists but is not a worktree of {repo}. "
                      "Nothing changed.")
    head = _git(runner, checkout, "symbolic-ref", "--quiet", "--short",
                "HEAD")
    branch = head.stdout.strip() if head.returncode == 0 else "no branch"
    if branch != BRANCH:
        raise Refused(f"{checkout} is on the branch {branch}, not on "
                      f"{BRANCH}. Nothing changed.")
    status = _git(runner, checkout, "status", "--porcelain",
                  "--untracked-files=no")
    if status.returncode != 0 or status.stdout.strip():
        raise Refused(f"{checkout} has uncommitted changes. Nothing "
                      "changed.")
    current = _rev(checkout, "HEAD", runner)
    if current == target:
        return f"2. The checkout {checkout} is already at {target[:7]}."
    if not _is_ancestor(checkout, current, target, runner):
        raise Refused(f"{checkout} has commits that origin/{BRANCH} does "
                      "not have, so it cannot fast-forward. Nothing "
                      "changed.")
    failed = _fast_forward(checkout, target, runner)
    if failed:
        raise Refused(f"The fast-forward of {checkout} failed: {failed} "
                      "Nothing changed.")
    return (f"2. Moved the checkout {checkout} forward from "
            f"{current[:7]} to {target[:7]}.")


def write_launchers(checkout: Path, runner) -> None:
    """Step 3: the checkout's own shortcut writer."""
    script = checkout / "Codes" / "remote" / "setup_shortcuts.py"
    if not script.is_file():
        raise Refused(f"There is no {script}.")
    print(f"3. Writing the launchers with {script}.")
    result = _run(runner, [sys.executable, str(script)], checkout,
                  SCRIPT_TIMEOUT_SECONDS)
    _show(result)
    if result.returncode != 0:
        raise Refused(f"setup_shortcuts.py exited {result.returncode}.")


def _names_folder(survey: str) -> bool:
    # The watcher turns an empty survey slot into ".", its own folder.
    return survey.strip() not in ("", ".") and Path(survey).is_dir()


def show_page(checkout: Path, survey: str, runner) -> None:
    """Step 4: the plan page with the input closed."""
    if not _names_folder(survey):
        print("4. Skipped the plan page, because the survey slot names "
              "no folder.")
        return
    page = checkout / "Codes" / "harmonization" / "harmonize.py"
    print(f"4. Showing the plan page of {survey} with the input closed.")
    result = _run(runner, [sys.executable, str(page), survey, "--plain"],
                  checkout, SCRIPT_TIMEOUT_SECONDS)
    _show(result)
    if result.returncode != 0:
        raise Refused(f"The plan page exited {result.returncode}.")


def main(argv: list[str] | None = None, repo: Path = REPO,
         runner=subprocess.run) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("survey", nargs="?", default="",
                        help="optional survey folder for the plan page")
    args = parser.parse_args(argv)
    checkout = Path(checkout_path(repo))
    try:
        check_push_default(repo, runner)
        target = fetch(repo, runner)
        if not target:
            raise Refused(f"origin/{BRANCH} has no commit after the fetch.")
        print(f"1. Fetched {BRANCH} from origin: it is at {target[:7]}.")
        if checkout.exists():
            line = update_checkout(repo, checkout, target, runner)
        else:
            line = make_checkout(repo, checkout, target, runner)
        print(line)
        write_launchers(checkout, runner)
        show_page(checkout, args.survey, runner)
    except Refused as exc:
        print(f"Stopped: {exc}")
        return 1
    print('Done. Open a NEW window and type: harmonization "<folder>"')
    return 0


if __name__ == "__main__":
    # A console that cannot show a character of the page shows "?".
    sys.stdout.reconfigure(errors="replace")
    raise SystemExit(main())
