#!/usr/bin/env python3
"""Run one fixed mailbox worker in a hidden Windows console and keep its exit code.

Task Scheduler launches this small wrapper with pythonw.exe. The actual worker
runs with python.exe, so its own console children inherit an existing console.
Only the latest wrapper tick is kept in its local, ignored log.
"""
from __future__ import annotations

import argparse
import ntpath
import os
from pathlib import Path
import subprocess
import sys


WORKERS = {"watcher": "watch_and_run.py", "diagnostics": "watch_diagnostics.py"}


def expected_action(repo: Path, python: str, worker: str) -> dict[str, str]:
    """Describe the fixed quiet action without inspecting or changing a task."""
    if worker not in WORKERS:
        raise ValueError("worker must be watcher or diagnostics")
    executable = ntpath.normpath(str(python).strip().strip('"'))
    if not ntpath.isabs(executable) or ntpath.basename(executable).casefold() not in {
        "python.exe", "pythonw.exe",
    }:
        raise ValueError("the task requires an absolute python.exe or pythonw.exe path")
    quiet_python = ntpath.join(ntpath.dirname(executable), "pythonw.exe")
    wrapper = repo / "Codes" / "remote" / "quiet_task.py"
    return {
        "command": quiet_python,
        "arguments": subprocess.list2cmdline([
            str(wrapper), "--worker", worker, "--repo", str(repo),
        ]),
        "working_directory": str(repo),
    }


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # pythonw may have no standard streams for argparse to write to.
        raise ValueError(message)


def _report_error(error: Exception, log=None) -> None:
    message = f"Quiet mailbox worker failed ({type(error).__name__}): {error}"[:2000] + "\n"
    try:
        if log is not None:
            log.write(message.encode("utf-8", errors="replace"))
        elif sys.stderr is not None:
            sys.stderr.write(message)
    except (OSError, ValueError):
        # A failed log must not turn the wrapper's nonzero result into success.
        pass


def _open_log(repo: Path, worker: str):
    runs = repo / "runs"
    if runs.is_symlink():
        raise ValueError("the local log directory must not be a symbolic link")
    runs.mkdir(exist_ok=True)
    path = runs / f".quiet-{worker}.log"
    if path.is_symlink():
        raise ValueError("the local worker log must not be a symbolic link")
    return path.open("wb", buffering=0)


def main(argv=None, *, runner=None, os_name=None) -> int:
    parser = _Parser(description=__doc__)
    parser.add_argument("--worker", choices=tuple(WORKERS), required=True)
    parser.add_argument("--repo", type=Path, required=True)
    try:
        args = parser.parse_args(argv)
    except ValueError as exc:
        _report_error(exc)
        return 2
    except SystemExit as exc:
        return int(exc.code or 0)

    log = None
    try:
        installation = Path(__file__).resolve().parents[2]
        log = _open_log(installation, args.worker)
        if (os_name if os_name is not None else os.name) != "nt":
            raise ValueError("quiet mailbox tasks require Windows")
        if not args.repo.is_absolute() or args.repo.resolve() != installation:
            raise ValueError("--repo must be the absolute repository containing this wrapper")
        python = Path(sys.executable)
        if python.name.casefold() not in {"python.exe", "pythonw.exe"}:
            raise ValueError("the wrapper requires python.exe or pythonw.exe")
        python = python.parent / "python.exe"
        script = installation / "Codes" / "remote" / WORKERS[args.worker]
        if not python.is_absolute() or not python.is_file():
            raise FileNotFoundError("the sibling python.exe is missing")
        if not script.is_file() or script.resolve().parent != Path(__file__).resolve().parent:
            raise FileNotFoundError("the worker script is missing or outside this installation")

        # CREATE_NEW_CONSOLE supplies the console inherited by worker children;
        # STARTF_USESHOWWINDOW/SW_HIDE hides it. Redirect all standard handles
        # because pythonw has none: https://docs.python.org/3/library/subprocess.html
        # https://learn.microsoft.com/en-us/windows/console/creation-of-a-console
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = subprocess.SW_HIDE
        command = [str(python), str(script)]
        if args.worker == "diagnostics":
            command.extend(["--repo", str(installation)])
        env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONUTF8="1",
                   PYTHONIOENCODING="utf-8")
        done = (runner or subprocess.run)(
            command, cwd=str(installation), stdin=subprocess.DEVNULL,
            stdout=log, stderr=subprocess.STDOUT, shell=False, check=False,
            startupinfo=startup, creationflags=subprocess.CREATE_NEW_CONSOLE,
            env=env,
        )
        return int(done.returncode)
    except Exception as exc:
        _report_error(exc, log)
        return 1
    finally:
        if log is not None:
            log.close()


if __name__ == "__main__":
    raise SystemExit(main())
