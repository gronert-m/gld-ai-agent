#!/usr/bin/env python3
"""Write .bat launchers for this repo's commands onto the PATH.

    python setup_shortcuts.py

Runs on the machine whose shortcuts need fixing, usually through a run
request ("setup-shortcuts"), so the Mac can heal the laptop's commands
after a repo move without a person editing files.

Why batch files and not PowerShell profile functions: the work laptops
enforce an application-control policy, and the profile is refused at
load with "defined in a different language mode", so a profile
function can never come to life there. A .bat is plain cmd and runs as
an external program, the same way the scheduler's own command line
runs. The launchers land in %LOCALAPPDATA%\\Microsoft\\WindowsApps,
which is on the user's PATH by default, one file per command,
overwritten in place on every run.

This script also removes the managed profile block an earlier version
wrote, so new PowerShell windows stop complaining about it.

Any command-line arguments (the watcher passes the survey slot) are
ignored; this script takes no input at all.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BEGIN = "# >>> gld-ai-agent shortcuts (managed by setup_shortcuts.py) >>>"
END = "# <<< gld-ai-agent shortcuts <<<"


def local_commands() -> dict[str, list[str]]:
    """The commands that a person types on this machine but that the
    mailbox does not run.

    harmonization is one. Up to c104cea the launcher list came from the
    mailbox commands of watch_and_run, and harmonization was one of
    them. harmonization-2 removed that mailbox command, and milestone 1
    (2026-09-26) brings back only the command that a person types. The
    launcher calls the same file with the full Python path, as before.

    wba is the other one (2026-09-28). Its launcher calls wba/wba.py
    with the full Python path, so wba "C:\\folder" works in any window.

    harmonize-compare is the third (2026-10-07). Owner, 2026-10-06: "i
    also want to create a command called harmonize-compare [survey 1]
    [survey 2]". It is not a mailbox command either.
    """
    codes = REPO / "Codes"
    return {"harmonization":
            [sys.executable, str(codes / "harmonization" / "harmonize.py")],
            "harmonize-compare":
            [sys.executable,
             str(codes / "harmonization" / "harmonize_compare.py")],
            "wba": [sys.executable, str(REPO / "wba" / "wba.py")]}


def commands() -> dict[str, list[str]]:
    from watch_and_run import (  # noqa: PLC0415 - same folder
        MAINTENANCE_COMMANDS, _launchers)

    # Setup and fixed mailbox diagnostics are not survey pipeline commands.
    held = {name: launcher for name, launcher in _launchers().items()
            if name not in MAINTENANCE_COMMANDS
            and name not in {"verify-folder-alias", "profile-identity-check"}}
    held.update(local_commands())
    return held


def bat_text(exe: str, script: str, *, copy_safe: bool = False) -> str:
    """One launcher, optionally reserving Ctrl-C for terminal copying.

    ``start /wait /b`` keeps the program in this window and returns its exit
    code, while Windows documents that Ctrl-C handling is ignored for the
    started application unless it explicitly enables it. Harmonization also
    installs its own process-level guard; the launcher protects the wrapping
    ``cmd.exe`` boundary that a normal ``.bat`` invocation adds.
    """
    command = f'"{exe}" "{script}" %*'
    if copy_safe:
        command = f'start "" /wait /b {command}\nexit /b %ERRORLEVEL%'
    return f"@echo off\n{command}\n"


def launcher_dir() -> Path | None:
    """The user-writable PATH folder for the launchers, or None."""
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        return None
    return Path(local) / "Microsoft" / "WindowsApps"


def write_launchers(target: Path) -> list[str]:
    """One .bat per command, overwritten in place. Returns the names."""
    target.mkdir(parents=True, exist_ok=True)
    written = []
    for name, launcher in sorted(commands().items()):
        path = target / f"{name}.bat"
        path.write_text(bat_text(
            launcher[0], launcher[1],
            copy_safe=name in ("harmonization", "harmonize-compare")
        ),
                        encoding="ascii")
        written.append(path.name)
    return written


def profile_path() -> Path | None:
    """The profile file, from PowerShell itself, or None."""
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "Write-Output $PROFILE"],
            capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    line = (out.stdout or "").strip().splitlines()
    return Path(line[-1]) if out.returncode == 0 and line else None


def remove_profile_block(profile: Path) -> str:
    """Take the managed block back out of the profile. "" when absent."""
    if not profile.is_file():
        return ""
    text = profile.read_text(encoding="utf-8-sig")
    if BEGIN not in text or END not in text:
        return ""
    head, rest = text.split(BEGIN, 1)
    _, tail = rest.split(END, 1)
    profile.write_text(head.rstrip("\n") + "\n" + tail.lstrip("\n"),
                       encoding="utf-8")
    return f"removed the managed block from {profile}"


def main() -> int:
    target = launcher_dir()
    if target is None:
        print("LOCALAPPDATA is not set; nothing was written.",
              file=sys.stderr)
        return 1
    written = write_launchers(target)
    print(f"wrote {', '.join(written)} into {target}")
    profile = profile_path()
    if profile is not None:
        note = remove_profile_block(profile)
        if note:
            print(note)
    print("Open a NEW window (PowerShell or cmd); the commands are on "
          "the PATH.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
