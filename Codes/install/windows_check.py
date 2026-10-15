"""Install a development export or the exact published checkout in isolation."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import tempfile

from gld import COMMANDS, current, env_python, release_dir
from release import export


def main():
    if sys.platform != "win32":
        raise SystemExit("This check must run on Windows.")
    repo = Path(__file__).resolve().parents[2]
    published = (repo / "release.json").is_file()
    with tempfile.TemporaryDirectory(prefix="GLD installer CI é ") as scratch:
        base = Path(scratch)
        if published:
            # Rebuilding would hide a stale release manifest. Install the
            # committed package exactly as a person's fresh clone receives it.
            source = repo
        else:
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
        export_help = subprocess.run(
            ["cmd.exe", "/d", "/c", "harmonization", "--help"],
            env=env, check=True, capture_output=True, text=True)
        for flag in ("--export-do", "--section", "--tier"):
            if flag not in export_help.stdout:
                raise SystemExit(f"The installed harmonization command lacks {flag}.")
        subprocess.run(["cmd.exe", "/d", "/c", "gld", "--version"], env=env, check=True)
        doctor = subprocess.run(["cmd.exe", "/d", "/c", "gld", "doctor"], env=env)
        if doctor.returncode != 2:
            raise SystemExit(f"Expected doctor to report missing setup (2), got {doctor.returncode}")
        # Exercise the exporter on both supported Windows Python versions,
        # using the installed dependencies and synthetic saved approvals.
        # Tests requiring licensed Stata skip when it is unavailable in CI.
        root = local / "GLD"
        python = env_python(release_dir(root, current(root)["active"]))
        installed = release_dir(root, current(root)["active"]) / "code"
        export_check = subprocess.run(
            [str(python), str(installed / "Codes/harmonization/harmonize.py"),
             str(base / "no-survey-here"), "--export-do", "--plain"],
            env=env, capture_output=True, text=True, timeout=60)
        if export_check.returncode != 1 or "Do-file export stopped:" not in export_check.stdout:
            raise SystemExit("The installed exporter did not reject a missing survey cleanly.\n"
                             f"Exit: {export_check.returncode}\n"
                             f"{export_check.stdout}{export_check.stderr}")
        if not published:
            # Runtime-resource tests need the just-installed locked packages.
            # Tests belong to the development tree, not the installed package.
            subprocess.run([str(python), "-m", "unittest", "discover", "-s",
                            str(repo / "Codes/install/tests"), "-v"],
                           env=env, check=True)
            subprocess.run([str(python), "-m", "pytest", "-q",
                            str(repo / "Codes/datacheck/tests/test_data_repair.py")],
                           env=env, check=True)
            subprocess.run([str(python), "-m", "unittest", "discover", "-s",
                            str(repo / "Codes/readiness/tests"), "-p", "test_data_repair*.py", "-v"],
                           env=env, check=True)
            for pattern in ("test_arithmetic*.py", "test_weight*.py",
                            "test_run_selection.py", "test_tier*.py"):
                subprocess.run([str(python), "-m", "unittest", "discover", "-s",
                                str(repo / "Codes/harmonization/tests"), "-p", pattern, "-v"],
                               env=env, check=True)
            subprocess.run([str(python), "-m", "unittest", "discover", "-s",
                            str(repo / "Codes/harmonization/tests"), "-p", "test_export_*.py", "-v"],
                           env=env, check=True)
        subprocess.run(["cmd.exe", "/d", "/c", "gld", "uninstall"], env=env, check=True)
        if (local / "GLD/current.json").exists():
            raise SystemExit("Uninstall did not deactivate the installation.")
        print("Windows install, command dispatch and uninstall passed. No paid calls.")


if __name__ == "__main__":
    main()
