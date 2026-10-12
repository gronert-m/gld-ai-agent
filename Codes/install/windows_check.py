"""CI-only Windows installation proof, in a temporary LOCALAPPDATA."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import tempfile

from gld import COMMANDS
from release import export


def main():
    if sys.platform != "win32":
        raise SystemExit("This check must run on Windows.")
    repo = Path(__file__).resolve().parents[2]
    with tempfile.TemporaryDirectory(prefix="GLD installer CI é ") as scratch:
        base = Path(scratch)
        source = base / "release source"
        export(repo, source, "0.0.0-ci", ["Installer CI fixture; do not publish."])
        for args in (["init", "-b", "gld-stable"], ["add", "."],
                     ["-c", "user.name=GLD CI", "-c", "user.email=gld-ci@example.invalid",
                      "commit", "-m", "CI release"]):
            subprocess.run(["git", "-c", "core.autocrlf=false", "-C", str(source), *args],
                           check=True, stdout=subprocess.DEVNULL)
        local = base / "Local AppData"
        bin_dir = local / "Microsoft/WindowsApps"
        bin_dir.mkdir(parents=True)
        env = dict(os.environ, LOCALAPPDATA=str(local),
                   GLD_READINESS_CONFIG=str(base / "settings/config.json"),
                   PATH=str(bin_dir) + os.pathsep + os.environ["PATH"])
        result = subprocess.run([sys.executable, str(source / "install.py"), "--non-interactive"], env=env)
        # CI has neither Stata nor a bank sign-in. Software must install, with
        # missing personal setup reported separately from installation failure.
        if result.returncode != 2:
            raise SystemExit(f"Expected installed/incomplete setup (2), got {result.returncode}")
        # Resolve the commands through PATH, exactly as a person does in
        # PowerShell. Passing a quoted path inside a Python argv list adds
        # backslash escapes that cmd.exe treats as literal path characters.
        for command in COMMANDS:
            subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                            f"{command} --help; exit $LASTEXITCODE"], env=env, check=True)
        subprocess.run(["cmd.exe", "/d", "/c", "gld", "--version"], env=env, check=True)
        doctor = subprocess.run(["cmd.exe", "/d", "/c", "gld", "doctor"], env=env)
        if doctor.returncode != 2:
            raise SystemExit(f"Expected doctor to report missing setup (2), got {doctor.returncode}")
        subprocess.run(["cmd.exe", "/d", "/c", "gld", "uninstall"], env=env, check=True)
        if (local / "GLD/current.json").exists():
            raise SystemExit("Uninstall did not deactivate the installation.")
        print("Windows install, command dispatch and uninstall passed. No paid calls.")


if __name__ == "__main__":
    main()
