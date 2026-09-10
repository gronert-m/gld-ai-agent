"""Build the variable profile and the categories profile for one survey.

This drives the Stata profiler under ``Codes/Summarized Data/gld_var_profile``
and produces the harmonizer workbook the completeness step and the label
step both read:

    raw_variable_profile   one row per dataset + variable
    categorical_values     one row per dataset + variable + observed code

WHY THE PROFILER IS COPIED PER SURVEY. Its ``GLDVP_project_root`` is used
for two different things: finding the ``do/`` and ``scripts/`` folders,
AND writing ``output/`` and ``logs/``. Pointing it at the repo would write
one survey's workbook, intermediates and logs into the checkout, where the
next survey would overwrite them. So each survey gets its own copy of the
code under its own Work folder, and everything it produces stays with the
survey it describes.

Copied, not symlinked. Stata here runs on Windows as often as on macOS,
and a symlink is the kind of thing that works on one and not the other.

Nothing here touches the raw datasets. The profiler only reads them.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
PROFILER_SOURCE = CODES / "Summarized Data" / "gld_var_profile"
STAGE_DIRNAME = "varprofile"
CONFIG_NAME = "config.do"
COPIED = ("do", "scripts")


def raw_stata_dir(survey_root: Path | str) -> Path | None:
    """The ``_M`` folder's Data/Stata, which is what the profiler reads."""
    candidates = sorted(Path(survey_root).rglob("Data/Stata"))
    for path in candidates:
        if path.is_dir() and any(path.glob("*.dta")):
            return path
    return None


def raw_files(stata_dir: Path | str) -> list[str]:
    """Every .dta the profiler should describe, by name.

    Sorted so a rebuild produces the same config, and a config that does
    not change is one less thing to explain when a workbook differs.
    """
    return sorted(p.name for p in Path(stata_dir).glob("*.dta") if p.is_file())


def output_stub(survey_root: Path | str) -> str:
    """A short, file-safe name for this survey's outputs."""
    name = Path(survey_root).name or "survey"
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_").lower()
    return f"{cleaned or 'survey'}_raw"


def workbook_path(project_root: Path | str, stub: str) -> Path:
    return Path(project_root) / "output" / f"{stub}_harmonizer_workbook.xlsx"


def stage_profiler(out_root: Path | str) -> Path:
    """Put a copy of the profiler under the survey's Work folder.

    Refreshed on every build, so a fix to the profiler in the repo reaches
    the next run instead of being shadowed by last month's copy. Only the
    CODE folders are replaced; ``output`` and ``logs`` are left alone, so
    a rebuild never destroys the workbook a person is holding open.
    """
    project_root = Path(out_root) / STAGE_DIRNAME
    project_root.mkdir(parents=True, exist_ok=True)
    for name in COPIED:
        source = PROFILER_SOURCE / name
        if not source.is_dir():
            raise FileNotFoundError(f"the profiler has no {name} folder: {source}")
        target = project_root / name
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(source, target)
    return project_root


def _stata_path(path: Path) -> str:
    """A path Stata will read on either platform.

    Forward slashes throughout. Stata accepts them on Windows, and a
    backslash inside a Stata string is an escape waiting to happen.
    """
    return Path(path).as_posix()


def write_config(project_root: Path | str, stata_dir: Path | str, stub: str,
                 workbook: Path | str, files: list[str]) -> Path:
    """The five globals the profiler reads, all absolute.

    The shipped 00_config.do infers the project root from the working
    directory. This one states it, so the run does not depend on where it
    was started from.
    """
    project_root = Path(project_root)
    listed = " ".join(f'"{name}"' for name in files)
    text = "\n".join([
        "version 16.0",
        "",
        "* Written by the readiness pipeline. Edits here are overwritten on",
        "* the next run; change the pipeline, not this file.",
        "",
        # The do-suite shells Python for the workbook step. On Windows
        # the bare name "python3" is the Microsoft Store stub, not an
        # interpreter, so the config carries the SAME Python that runs
        # this pipeline, by full path.
        f'global GLDVP_python_exe "{_stata_path(Path(sys.executable))}"',
        f'global GLDVP_project_root "{_stata_path(project_root)}"',
        f'global GLDVP_raw_stata_dir "{_stata_path(stata_dir)}"',
        f'global GLDVP_output_stub "{stub}"',
        f'global GLDVP_workbook_xlsx "{_stata_path(workbook)}"',
        "",
        "global GLDVP_raw_files ///",
        f"    `\" {listed} \"'",
        "",
    ])
    path = project_root / CONFIG_NAME
    path.write_text(text, encoding="utf-8")
    return path


def build(survey_root: Path | str, out_root: Path | str, stata_exe: str,
          runner: Callable[..., Any] = subprocess.run) -> dict:
    """Build both profiles for one survey. Returns what happened.

    ``runner`` is injected so the tests drive the whole path without Stata.

    Success is decided by the WORKBOOK BEING THERE, not by the exit code.
    Stata in batch mode reports 0 for a do-file that stopped early, so the
    only honest question is whether the thing we asked for exists.
    """
    survey_root = Path(survey_root)
    result: dict[str, Any] = {"status": "failed", "workbook": None,
                              "returncode": None, "reason": "", "log": None}
    if not stata_exe:
        result.update(status="no_stata", reason="Stata was not found")
        return result

    stata_dir = raw_stata_dir(survey_root)
    if stata_dir is None:
        result.update(status="no_datasets",
                      reason="no .dta files in Data/Stata to profile")
        return result
    files = raw_files(stata_dir)

    stub = output_stub(survey_root)
    project_root = stage_profiler(out_root)
    workbook = workbook_path(project_root, stub)
    config = write_config(project_root, stata_dir, stub, workbook, files)
    result["workbook"] = str(workbook)
    result["datasets"] = files

    before = workbook.stat().st_mtime if workbook.is_file() else None
    completed = runner(
        [stata_exe, "-b", "do",
         _stata_path(project_root / "do" / "run_all.do"), _stata_path(config)],
        cwd=str(project_root), text=True, capture_output=True,
    )
    result["returncode"] = getattr(completed, "returncode", None)
    log = project_root / "run_all.log"
    result["log"] = str(log) if log.is_file() else None

    if not workbook.is_file():
        result["reason"] = ("the profiler ran but wrote no workbook; see "
                            f"{result['log'] or 'the Stata log'}")
        return result
    if before is not None and workbook.stat().st_mtime == before:
        result.update(status="stale",
                      reason=("the workbook on disk was not rewritten; see "
                              f"{result['log'] or 'the Stata log'}"))
        return result
    result["status"] = "built"
    return result
