#!/usr/bin/env python3
"""Write PowerShell shortcuts for this repo's commands into the profile.

    python setup_shortcuts.py

Runs on the machine whose shortcuts need fixing, usually through a run
request ("setup-shortcuts"), so the Mac can heal the laptop's commands
after a repo move without a person editing files.

One managed block, marked by BEGIN and END lines, is created or
replaced in place on every run. Everything else in the profile is kept
byte for byte. The shortcuts call this repo's own launchers with this
Python, full paths, no reliance on PATH or on the working directory.
A new PowerShell window is needed once, to load them.

Any command-line arguments (the watcher passes the survey slot and
--no-chat) are ignored; this script takes no input at all.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BEGIN = "# >>> gld-ai-agent shortcuts (managed by setup_shortcuts.py) >>>"
END = "# <<< gld-ai-agent shortcuts <<<"


def shortcut_block() -> str:
    """One PowerShell function per allowlisted pipeline command."""
    from watch_and_run import _launchers  # noqa: PLC0415 - same folder

    lines = [BEGIN]
    for command, launcher in sorted(_launchers().items()):
        if command == "setup-shortcuts":
            continue
        exe, script = launcher[0], launcher[1]
        lines += [f"function {command} {{",
                  f'    & "{exe}" "{script}" @args',
                  "}"]
    lines.append(END)
    return "\n".join(lines)


def profile_path() -> Path | None:
    """The profile file, from PowerShell itself, or None.

    Asked rather than guessed: on the work laptops the Documents
    folder is redirected into OneDrive, so building the path by hand
    writes to the wrong place. A plain variable read works even under
    Constrained Language Mode.
    """
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "Write-Output $PROFILE"],
            capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    line = (out.stdout or "").strip().splitlines()
    return Path(line[-1]) if out.returncode == 0 and line else None


def write_shortcuts(profile: Path, block: str) -> str:
    """Create or replace the managed block. Returns what happened."""
    profile.parent.mkdir(parents=True, exist_ok=True)
    text = profile.read_text(encoding="utf-8-sig") if profile.is_file() else ""
    if BEGIN in text and END in text:
        head, rest = text.split(BEGIN, 1)
        _, tail = rest.split(END, 1)
        new = head + block + tail
        did = "updated the managed block"
    else:
        sep = "" if (not text or text.endswith("\n")) else "\n"
        new = text + sep + "\n" + block + "\n"
        did = "added the managed block"
    profile.write_text(new, encoding="utf-8")
    return did


def main() -> int:
    profile = profile_path()
    if profile is None:
        print("could not ask PowerShell for the profile path; nothing "
              "was written.", file=sys.stderr)
        return 1
    did = write_shortcuts(profile, shortcut_block())
    print(f"{did} in {profile}")
    print("Open a NEW PowerShell window to load the shortcuts.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
