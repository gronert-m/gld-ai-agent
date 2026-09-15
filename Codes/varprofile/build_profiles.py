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
import tempfile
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
    readiness = str(CODES / "readiness")
    if readiness not in sys.path:
        sys.path.insert(0, readiness)
    from survey_paths import find_stata_dir

    return find_stata_dir(Path(survey_root))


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
            _remove_tree(target)
        shutil.copytree(source, target)
    return project_root


def _remove_tree(target: Path) -> None:
    """rmtree that survives a synced folder.

    OneDrive marks synced files read-only and holds short locks while
    it uploads, so a plain rmtree dies with access denied. The
    read-only bit is cleared on the failing path and the whole
    removal retries briefly; a folder that stays held still fails,
    with the real error.
    """
    import stat  # noqa: PLC0415
    import time  # noqa: PLC0415

    def clear_and_retry(func, path, exc_info):  # noqa: ARG001
        Path(path).chmod(stat.S_IWRITE)
        func(path)

    for attempt in range(4):
        try:
            shutil.rmtree(target, onerror=clear_and_retry)
            return
        except PermissionError:
            if attempt == 3:
                raise
            time.sleep(0.5)


def _stata_path(path: Path) -> str:
    """A path Stata will read on either platform.

    Forward slashes throughout. Stata accepts them on Windows, and a
    backslash inside a Stata string is an escape waiting to happen.
    """
    return Path(path).as_posix()


def write_config(project_root: Path | str, stata_dir: Path | str, stub: str,
                 workbook: Path | str, files: list[str], *,
                 output_path: Path | str | None = None) -> Path:
    """The five globals the profiler reads, all absolute.

    The shipped 00_config.do infers the project root from the working
    directory. This one states it, so the run does not depend on where it
    was started from. ``output_path`` can write through a temporary drive
    alias while the configured paths retain their durable names.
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
    path = Path(output_path) if output_path is not None else project_root / CONFIG_NAME
    path.write_text(text, encoding="utf-8")
    return path


def _stata_batch_log(project_root: Path, config: Path | None = None) -> Path | None:
    """The log a Stata batch run of run_all.do actually wrote.

    Stata names the batch log after a do-argument, and the platforms
    disagree: macOS names it after the LAST argument (config.do ->
    config.log, verified on a live staged run), Windows after the
    do-file (run_all.log, seen in a laptop run). Both names are
    checked; when both exist, the newer one is the one this run wrote.
    An alias run supplies its temporary config name for the same rule.
    """
    config_log = (config or project_root / CONFIG_NAME).with_suffix(".log")
    found = [p for p in (config_log,
                         project_root / "run_all.log") if p.is_file()]
    if not found:
        return None
    return max(found, key=lambda p: p.stat().st_mtime)


def build(survey_root: Path | str, out_root: Path | str, stata_exe: str,
          runner: Callable[..., Any] = subprocess.run,
          engine: str = "stata", *,
          durable_out_root: Path | str | None = None) -> dict:
    """Build both profiles for one survey. Returns what happened.

    ``runner`` is injected so the tests drive the Stata path without
    Stata.

    ``engine`` picks who computes: "stata" (the default, and the
    primary engine), "python" (the pyreadstat twin in
    python_profiles.py), or "auto" (Stata when ``stata_exe`` is set,
    the twin when it is not). The twin exists for machines without
    Stata; where both engines are available, Stata stays primary. The
    result says which engine built under the "engine" key, and only
    there: the workbook itself carries no engine marker, because the
    two engines' workbooks must match cell for cell.

    ``durable_out_root`` is the canonical location when ``out_root`` is a
    temporary Windows drive alias for that same folder. Saved config.do
    retains the canonical paths; only the live Stata config uses the alias.

    Success is decided by the WORKBOOK BEING THERE, not by the exit code.
    Stata in batch mode reports 0 for a do-file that stopped early, so the
    only honest question is whether the thing we asked for exists.
    """
    survey_root = Path(survey_root)
    result: dict[str, Any] = {"status": "failed", "workbook": None,
                              "returncode": None, "reason": "", "log": None,
                              "engine": None}
    if engine == "auto":
        engine = "stata" if stata_exe else "python"
    if engine not in ("stata", "python"):
        result.update(reason=f"unknown engine {engine!r}")
        return result
    if engine == "stata" and not stata_exe:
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
    durable_project_root = (Path(durable_out_root) / STAGE_DIRNAME
                            if durable_out_root is not None else project_root)
    config = write_config(durable_project_root, stata_dir, stub,
                          workbook_path(durable_project_root, stub), files,
                          output_path=project_root / CONFIG_NAME)
    result["workbook"] = str(workbook)
    result["datasets"] = files
    result["engine"] = engine

    before = workbook.stat().st_mtime if workbook.is_file() else None

    if engine == "python":
        import python_profiles
        log = project_root / "logs" / f"{stub}_python_engine.log"
        try:
            reason = python_profiles.build_from_datasets(
                project_root, stata_dir, stub, workbook, files, log)
        except Exception as exc:  # noqa: BLE001 - reported, not raised
            reason = f"{type(exc).__name__}: {exc}"
        result["log"] = str(log) if log.is_file() else None
        if reason:
            result["reason"] = reason
            return result
    else:
        runtime_config = None
        try:
            if durable_project_root != project_root:
                # Close the handle before Stata opens it on Windows. A unique
                # name keeps the durable config intact throughout the run.
                with tempfile.NamedTemporaryFile(
                    prefix="config-runtime-", suffix=".do", dir=project_root,
                    delete=False,
                ) as temporary:
                    runtime_config = Path(temporary.name)
                config = write_config(project_root, stata_dir, stub, workbook,
                                      files, output_path=runtime_config)
            completed = runner(
                [stata_exe, "-b", "do",
                 _stata_path(project_root / "do" / "run_all.do"),
                 _stata_path(config)],
                cwd=str(project_root), text=True, capture_output=True,
            )
            result["returncode"] = getattr(completed, "returncode", None)
            log = _stata_batch_log(project_root, config)
            result["log"] = str(log) if log else None
        finally:
            if runtime_config is not None:
                runtime_config.unlink(missing_ok=True)

    where = (f"{result['log']} and the step logs under "
             f"{project_root / 'logs'}" if result["log"]
             else f"the logs under {project_root / 'logs'}")
    if not workbook.is_file():
        result["reason"] = (result["reason"] or
                            f"the profiler ran but wrote no workbook; "
                            f"see {where}")
        return result
    if before is not None and workbook.stat().st_mtime == before:
        result.update(status="stale",
                      reason=("the workbook on disk was not rewritten; "
                              f"see {where}"))
        return result
    result["status"] = "built"
    return result
