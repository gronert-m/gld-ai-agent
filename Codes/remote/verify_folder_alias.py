#!/usr/bin/env python3
"""Check Python and Stata writes through a Windows folder alias, then clean up.

Only a unique scratch directory under an existing survey Work folder is used.
The fixed Stata program writes a token; it never opens a dataset or calls a model.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import uuid


STATA_TIMEOUT_SECONDS = 60
TOKEN = "GLD_FOLDER_ALIAS_CHECK_OK"
MIN_CANONICAL_CHARS = 280
MAX_ALIAS_CHARS = 200
READINESS = Path(__file__).resolve().parents[1] / "readiness"


def _find_stata():
    sys.path.insert(0, str(READINESS))
    try:
        from run_readiness import find_stata
        return find_stata()
    finally:
        sys.path.remove(str(READINESS))


def _copy_artifacts(survey, result):
    from watch_and_run import _copy_artifacts as copy_artifacts
    copy_artifacts(survey, result)


@contextmanager
def _short_output_path(root, *, enabled=True):
    sys.path.insert(0, str(READINESS))
    try:
        from short_paths import short_output_path
    finally:
        sys.path.remove(str(READINESS))
    with short_output_path(root, enabled=enabled) as alias:
        yield alias


def _chars(path: Path) -> int:
    """Count Windows UTF-16 path characters, excluding the terminating null."""
    return len(str(path).encode("utf-16-le")) // 2


def _existing_work(survey: Path) -> Path:
    if not survey.is_dir():
        raise ValueError("the survey folder does not exist")
    harmonized = sorted(p for p in survey.iterdir()
                        if p.is_dir() and p.name.endswith("_A_GLD"))
    candidates = [p / "Work" for p in reversed(harmonized)] + [survey / "Work"]
    for candidate in candidates:
        if candidate.is_dir():
            resolved = candidate.resolve()
            if not resolved.is_relative_to(survey):
                raise ValueError("the existing Work folder resolves outside the survey")
            return resolved
    raise ValueError("no existing Work folder; the check will not create one")


def _new_scratch(work: Path) -> Path:
    prefix = ".gld-alias-check-" + uuid.uuid4().hex
    # Give even a shallow Work folder enough prefix for the alias to shorten.
    padding = max(0, 120 - (_chars(work) + 1 + len(prefix)))
    scratch = work / (prefix + "p" * padding)
    if _chars(scratch) > 240:
        raise ValueError("Work is too deep to create the initial smoke-check folder safely")
    scratch.mkdir()  # No exist_ok: only this invocation may own this directory.
    return scratch


def _probe_path(canonical: Path, alias: Path) -> Path:
    relative = Path("output")
    while _chars(canonical / relative / "stata-token.txt") <= MIN_CANONICAL_CHARS:
        relative /= "path_segment_" + "p" * 20
    if _chars(alias / relative / "variable_completeness.json") >= MAX_ALIAS_CHARS:
        raise ValueError("the folder alias did not shorten the smoke-check path below 200 characters")
    return relative


def _clear_contents(alias: Path) -> None:
    # The root is exclusively owned. Remove through the active alias, never
    # follow links out of it, and keep the mapped root until SUBST is removed.
    for child in alias.iterdir():
        if child.is_symlink() or (hasattr(child, "is_junction") and child.is_junction()):
            child.unlink() if child.is_symlink() else child.rmdir()
        elif child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()


def _stata_program(output: Path) -> str:
    path = output.as_posix()
    # Stata expands these inside quoted strings. A fixed program must not
    # interpret user path characters as macros or terminate its string.
    if any(char in path for char in ('"', '`', '$', '\n', '\r')):
        raise ValueError("the alias path contains characters unsafe in a Stata string")
    return ("version 16.0\nset more off\n"
            f'file open probe using "{path}", write text replace\n'
            f'file write probe "{TOKEN}" _n\n'
            "file close probe\nexit, clear\n")


def main(argv=None, *, os_name=None, alias_context=None, stata_finder=None,
         runner=None, artifact_copier=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("survey", type=Path)
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0)
    if (os_name if os_name is not None else os.name) != "nt":
        print("Folder alias verification requires Windows. Nothing changed.")
        return 2

    scratch = None
    success = False
    contents_created = False
    stata_timed_out = False
    aliases = alias_context or _short_output_path
    try:
        survey = args.survey.resolve()
        work = _existing_work(survey)
        executable, reason = (stata_finder or _find_stata)()
        if not executable:
            raise ValueError(reason or "Stata was not found")
        stata = Path(executable).resolve(strict=True)
        if not stata.is_file() or stata.suffix.lower() != ".exe":
            raise ValueError("the configured Stata executable is not a Windows executable file")
        scratch = _new_scratch(work)
        with aliases(scratch, enabled=True) as mapped:
            alias = Path(mapped)
            if not alias.samefile(scratch):
                raise ValueError("the folder alias does not refer to this check's scratch directory")
            relative = _probe_path(scratch, alias)
            target = alias / relative
            contents_created = True
            target.mkdir(parents=True)
            python_token = target / "python-token.txt"
            python_token.write_text(TOKEN + "\n", encoding="utf-8")
            if python_token.read_text(encoding="utf-8") != TOKEN + "\n":
                raise ValueError("Python did not read back the exact token")
            stata_token = target / "stata-token.txt"
            print(f"Canonical output: {scratch / relative / 'stata-token.txt'}")
            print(f"Canonical length: {_chars(scratch / relative / 'stata-token.txt')} characters")
            print(f"Temporary alias output: {stata_token}")
            print(f"Alias length: {_chars(stata_token)} characters")
            print("Python write/read: verified")
            do_file = alias / "check.do"
            do_file.write_text(_stata_program(stata_token), encoding="utf-8")
            with (alias / "process.log").open("wb") as log:
                try:
                    done = (runner or subprocess.run)(
                        [str(stata), "/e", "do", str(do_file)], cwd=str(alias),
                        stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                        timeout=STATA_TIMEOUT_SECONDS, check=False, shell=False,
                    )
                except subprocess.TimeoutExpired:
                    stata_timed_out = True
                    raise
            if done.returncode != 0:
                raise ValueError(f"Stata exited with code {done.returncode}")
            if not stata_token.is_file() or stata_token.read_text(encoding="utf-8").splitlines() != [TOKEN]:
                raise ValueError("Stata did not write the exact token")
            print("Stata /e do write/read: verified")
            sentinel = json.dumps({"folder_alias_check": TOKEN}) + "\n"
            (target / "variable_completeness.json").write_text(sentinel, encoding="utf-8")

        # The watcher must be able to recover reports after the prep process
        # releases its mapping. Its copier creates a new alias from this real path.
        with tempfile.TemporaryDirectory(prefix="gld-alias-results-") as temporary:
            result = Path(temporary)
            copied = result / "artifacts" / Path(*(relative / "variable_completeness.json").parts[-3:])
            if _chars(copied) >= 240:
                raise ValueError("the temporary result folder is too deep for this smoke check")
            (artifact_copier or _copy_artifacts)(scratch, result)
            if not copied.is_file() or copied.read_text(encoding="utf-8") != sentinel:
                raise ValueError("watcher artifact retrieval did not copy the exact sentinel after alias removal")
        print("Watcher artifact retrieval after alias removal: verified")
        success = True
    except subprocess.TimeoutExpired:
        # subprocess.run kills and waits for the one process it started before
        # raising; this fixed program cannot launch descendants.
        message = (f"Stata exceeded {STATA_TIMEOUT_SECONDS}s; its child process was stopped."
                   if stata_timed_out else "a folder alias command timed out.")
        print(f"Folder alias verification failed: {message}")
    except Exception as exc:
        print(f"Folder alias verification failed: {type(exc).__name__}: {exc}")
    finally:
        if scratch is not None:
            try:
                if contents_created:
                    with aliases(scratch, enabled=True) as mapped:
                        alias = Path(mapped)
                        if not alias.samefile(scratch):
                            raise ValueError("cleanup alias does not refer to the owned scratch directory")
                        _clear_contents(alias)
                scratch.rmdir()  # Empty root only; no long-path fallback sweep.
            except Exception as exc:
                success = False
                print(f"Scratch cleanup incomplete at {scratch}: {type(exc).__name__}: {exc}")
    if success:
        print("Verified Python and Stata access. Scratch files and the temporary alias were cleaned up.")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
