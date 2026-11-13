"""Install the verified stable chat release on macOS, without copying secrets."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shlex
import shutil
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Codes/install"))
import gld


def shell_text(python, bootstrap):
    return ("#!/bin/sh\n# GLD managed browser chat launcher\nexec " + shlex.quote(str(python)) + " "
            + shlex.quote(str(bootstrap)) + ' wba-chat "$@"\n')


def main():
    if sys.platform != "darwin":
        raise SystemExit("On Windows, use the release's install.py.")
    gld.platform_check()
    gld.verify_release(ROOT)
    home = Path.home() / "Library/Application Support/GLDChat"
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = Path.home() / ".local/bin/wba-chat"
    target.parent.mkdir(parents=True, exist_ok=True)
    marker = "# GLD managed browser chat launcher"
    if target.exists() and marker not in target.read_text():
        raise SystemExit(f"{target} belongs to another program; nothing was replaced.")
    python = Path(getattr(sys, "_base_executable", sys.executable)).resolve()
    with gld.maintenance(home):
        previous = gld.current(home)["active"] if (home / "current.json").exists() else None
        name, _ = gld.prepare(home, ROOT, str(python))
        release = gld.release_dir(home, name)
        shutil.copyfile(release / "code/Codes/install/launcher.py", home / "launcher.py")
        text = shell_text(python, home / "launcher.py")
        # The stable bootstrap resolves the active release, so upgrades never
        # embed a deleted venv path in the user's command.
        temporary = target.with_name(".wba-chat-install")
        temporary.write_text(text)
        temporary.chmod(0o700)
        os.replace(temporary, target)
        gld.activate(home, name, bootstrap_python=str(python), previous=previous)
        gld.atomic_json(home / "launchers.json", {str(target): {"backup": None,
            "installed_sha256": hashlib.sha256(text.encode()).hexdigest()}})
    print(f'Installed. Run: {target} "$HOME/Downloads"')
    print("Gateway settings and credentials are shared with WBA. Chat history is kept outside the installed release.")


if __name__ == "__main__":
    main()
