"""The guarded Stata runner behind the assembly step and run_assembly_do.

The chat has no free-form Stata. The agent explores the data with the
Python tools, and Stata runs only one file: assembly.do. The assembly
step of harmonization-prep runs it, and the prep chat runs it again
through run_assembly_do. Stata does every append and merge, and Stata
alone saves the assembled dataset.

``run_guarded`` runs one piece of Stata code against one survey and returns a
result dict. The guard has five parts, per amendment 1 of the design of
record (stata_loop_proposal.md):

1. Prevention. Every file and folder under Data/** loses its write bits for
   the duration of the run. The exact pre-run mode bits come back in a
   ``finally`` block, so an unusual mode is restored bit for bit.
2. Detection. A before and after inventory of the whole survey tree minus
   the Work folder, plus the Data/Stata file listing, both in the result.
3. Confinement. The run's working directory and STATATMP both point at
   Work/harmonization-prep/<scratch_name>, so tempfile saves, the Stata
   logs and crash debris land in prep's own folder, where cleanup sees
   them.
4. Lint. The cheap escape vectors are refused before anything runs:
   shell escapes, package installation, do-file chains, embedded language
   blocks, cd, and the file verbs. A do-file path input is read, linted as
   text, and staged into scratch. It is never executed in place.
5. Honesty. The lint names every flagged line. The caller shows the full
   code and the residual risk, and the typed yes covers that residual.

The save rule, per amendment 2: an uncommented ``save`` is legal only when
its target is a backtick macro that a preceding ``tempfile`` line in the
same file declares. Those saves land in STATATMP, which is the scratch.

Timeouts, per amendment 6: the budget default is 20 minutes. On expiry the
runner kills the Stata child itself. The batch log streams to a file during
the run (proven live on macOS Stata 19), so a kill keeps the evidence.

The lint strips comments lexically and does not model quoted strings. A
crafted string could hide a token from it. The read-only window and the
inventory cover what the lint misses, which is why the guard has five parts
and not one.

The exit code from Stata batch mode is informational. Some platforms report
0 for a do-file that stopped early (the build_profiles lesson). Callers
must read the r(NNN) codes and the log, not the exit code alone.
"""
from __future__ import annotations

import hashlib
import os
import stat
import subprocess
import time
from pathlib import Path

# Amendment 6 sets the default per-do budget at 20 minutes.
DEFAULT_TIMEOUT_SECONDS = 1200

DEFAULT_SCRATCH_NAME = "stata_scratch"
# The scratch folder sits in harmonization-prep's own folder under Work
# (prep_paths.PREP_DIRNAME). Stata runs only for prep, so its logs and its
# scratch are prep outputs. A test holds the two names together.
SCRATCH_PARENT = "harmonization-prep"

# How much of the end of the log the result carries inline.
LOG_TAIL_CHARS = 6000

# Command tokens the lint refuses, with the shortest abbreviation that
# still means that command, and the reason the refusal shows. A token in
# command position matches a banned command when the command starts with
# the token and the token is at least the minimum length.
BANNED_COMMANDS: dict[str, tuple[int, str]] = {
    "shell": (2, "a shell escape can run any program"),
    "winexec": (7, "winexec can run any program"),
    "xshell": (6, "xshell can run any program"),
    "ssc": (3, "package installation changes the machine"),
    "net": (3, "net can install or fetch code"),
    "update": (6, "update changes the Stata installation"),
    "sysdir": (6, "moving system directories defeats the guard"),
    "do": (2, "a do chain runs code the lint has not seen"),
    "run": (2, "a run chain runs code the lint has not seen"),
    "include": (7, "an include chain runs code the lint has not seen"),
    "python": (6, "an embedded python block escapes the lint"),
    "mata": (4, "an embedded mata block escapes the lint"),
    "java": (4, "an embedded java block escapes the lint"),
    "cd": (2, "the run must stay in the scratch folder"),
    "erase": (3, "erase deletes files"),
    "rm": (2, "rm deletes files"),
    "copy": (4, "copy writes files outside the save rule"),
    "mkdir": (5, "mkdir creates folders outside the scratch"),
}

# Prefix commands. A token in command position that matches one of these
# passes command position on to the next token, so "capture shell x" and
# "qui: shell x" are both caught. by and bysort need a colon, and the
# colon rule already covers every colon prefix.
PREFIXES = {"quietly", "quiet", "qui", "capture", "capt", "cap",
            "noisily", "nois", "noi", "n", "version"}


def find_stata_exe() -> str:
    """Where Stata lives: the STATA_EXE setting, then the macOS default.

    Returns "" when neither is a file. The caller says so plainly and
    runs nothing.
    """
    import gld_settings  # noqa: PLC0415 - read only when Stata is needed

    exe = str(gld_settings.get("STATA_EXE", "") or "").strip()
    if exe and Path(exe).is_file():
        return exe
    mac = Path("/Applications/Stata/StataMP.app/Contents/MacOS/stata-mp")
    return str(mac) if mac.is_file() else ""


def scratch_folder(survey_root: str | Path,
                   scratch_name: str = DEFAULT_SCRATCH_NAME) -> Path:
    """The scratch folder run_guarded uses. Nothing is created here.

    A caller shows this path in its confirmation panel before the typed
    yes, so the question itself must not create a folder.
    """
    return _work_path(Path(survey_root).resolve()) / SCRATCH_PARENT / scratch_name


def _work_path(survey_root: Path) -> Path:
    """The Work folder the scratch belongs in. Nothing is created here.

    This repeats the run_readiness.find_work_folder convention. By GLD
    convention Work lives in the harmonized *_A_GLD folder when one
    exists, and in <survey>/Work otherwise. The logic is repeated here
    because run_readiness must stay free to import this module without a
    cycle.
    """
    harm = sorted(p for p in survey_root.iterdir()
                  if p.is_dir() and p.name.endswith("_A_GLD"))
    return (harm[-1] / "Work") if harm else (survey_root / "Work")


def _work_folder(survey_root: Path) -> Path:
    """The Work folder the scratch belongs in, created when missing."""
    work = _work_path(survey_root)
    work.mkdir(parents=True, exist_ok=True)
    return work


def _logical_lines(code: str) -> list[tuple[int, str]]:
    """The code as logical lines, comments removed, continuations joined.

    Each entry is (first physical line number, code text). Block comments
    nest, as they do in Stata. A ``//`` comment counts only at the line
    start or after whitespace. A ``///`` continuation joins the next
    physical line. A logical line whose first character is ``*`` is a
    comment line and is dropped.
    """
    depth = 0
    logical: list[tuple[int, str]] = []
    pending: str | None = None
    pending_line = 0
    for lineno, raw in enumerate(code.splitlines(), start=1):
        out: list[str] = []
        i = 0
        joined = False
        while i < len(raw):
            if depth > 0:
                if raw.startswith("*/", i):
                    depth -= 1
                    i += 2
                elif raw.startswith("/*", i):
                    depth += 1
                    i += 2
                else:
                    i += 1
                continue
            if raw.startswith("/*", i):
                depth += 1
                i += 2
                continue
            at_break = i == 0 or raw[i - 1].isspace()
            if raw.startswith("///", i) and at_break:
                joined = True
                break
            if raw.startswith("//", i) and at_break:
                break
            out.append(raw[i])
            i += 1
        piece = "".join(out)
        if pending is not None:
            text = pending + " " + piece
            first = pending_line
        else:
            text = piece
            first = lineno
        if joined:
            pending = text
            pending_line = first
            continue
        pending = None
        stripped = text.strip()
        if not stripped or stripped.startswith("*"):
            continue
        logical.append((first, stripped))
    if pending is not None and pending.strip():
        logical.append((pending_line, pending.strip()))
    return logical


def _matches(token: str, command: str, min_len: int) -> bool:
    """True when the token is a legal abbreviation of the command."""
    return len(token) >= min_len and command.startswith(token)


def _command_positions(tokens: list[str]) -> list[int]:
    """The indexes that can hold a command in one statement.

    The first token holds a command. A prefix token or any token that
    ends with a colon passes command position to the next token.
    """
    positions: list[int] = []
    expect = True
    for i, tok in enumerate(tokens):
        low = tok.lower().rstrip(":,")
        if expect:
            positions.append(i)
            expect = low in PREFIXES
        if tok.endswith(":"):
            expect = True
    return positions


def lint(code: str) -> list[dict]:
    """Every line the guard refuses, each with its reason.

    The list is empty when the code is clean. Line numbers refer to the
    code as given, before the runner prepends its header.
    """
    flagged: list[dict] = []
    declared_tempfiles: set[str] = set()
    for lineno, line in _logical_lines(code):
        # #delimit would let one physical line carry many statements, so
        # every statement separated by a semicolon is linted on its own.
        for segment in line.split(";"):
            segment = segment.strip()
            if not segment:
                continue
            if segment.startswith("!"):
                flagged.append({"line": lineno, "text": line,
                                "reason": "a shell escape can run any "
                                          "program"})
                continue
            tokens = segment.split()
            for pos in _command_positions(tokens):
                tok = tokens[pos]
                low = tok.lower().rstrip(":,")
                if tok.startswith("!"):
                    flagged.append({"line": lineno, "text": line,
                                    "reason": "a shell escape can run "
                                              "any program"})
                    continue
                for command, (min_len, reason) in BANNED_COMMANDS.items():
                    if _matches(low, command, min_len):
                        flagged.append({"line": lineno, "text": line,
                                        "reason": reason})
                        break
                if _matches(low, "tempfile", 5):
                    declared_tempfiles |= {t.strip(",").lower()
                                           for t in tokens[pos + 1:]}
                if (_matches(low, "save", 2)
                        or _matches(low, "saveold", 5)):
                    flag = _check_save(tokens, pos, declared_tempfiles)
                    if flag:
                        flagged.append({"line": lineno, "text": line,
                                        "reason": flag})
    return flagged


def _check_save(tokens: list[str], pos: int,
                declared: set[str]) -> str | None:
    """The save-rule violation on this statement, or None.

    Amendment 2: an uncommented save is legal only when its target is a
    backtick macro that a preceding tempfile line in the same file
    declares. That target resolves inside STATATMP, which is the scratch.
    """
    rest = tokens[pos + 1:]
    if not rest or rest[0].startswith(","):
        return ("save has no filename, so it would write the current "
                "dataset name into the working folder")
    target = rest[0].strip('"').rstrip(",").rstrip('"')
    if (target.startswith("`") and target.endswith("'")
            and target[1:-1].lower() in declared):
        return None
    return ("save may target only a backtick macro that a preceding "
            "tempfile line in this file declares")


def _read_code(survey_root: Path,
               code_or_path: str | Path) -> tuple[str | None, str | None]:
    """The code text to run, or a refusal reason.

    Returns (code, None) on success and (None, reason) on refusal. A
    string with no newline that names an existing .do file is a path.
    The file must sit under the survey folder. Its text is read here and
    staged later. The file itself is never executed in place.
    """
    candidate: Path | None = None
    if isinstance(code_or_path, Path):
        candidate = code_or_path
    elif ("\n" not in code_or_path
          and code_or_path.strip().lower().endswith(".do")):
        candidate = Path(code_or_path)
    if candidate is None:
        return str(code_or_path), None
    candidate = candidate.expanduser().absolute()
    canonical = candidate.resolve()
    if not canonical.is_relative_to(survey_root):
        return None, ("the do-file must sit under the survey folder, "
                      f"but {canonical} does not")
    # Validate the real target above, but read through an existing short
    # drive alias. Resolving before I/O restores the Windows path limit.
    if not candidate.is_file():
        return None, f"the do-file does not exist: {candidate}"
    return candidate.read_text(encoding="utf-8", errors="replace"), None


def _apply_readonly(data_root: Path) -> list[tuple[Path, int]]:
    """Drop the write bits under Data/** and record the exact prior modes.

    The returned list drives the restore. Symlinks are skipped so the
    chmod cannot reach through one to a file outside the survey.
    """
    recorded: list[tuple[Path, int]] = []
    for path in [data_root, *sorted(data_root.rglob("*"))]:
        try:
            st = os.lstat(path)
        except OSError:
            continue
        if stat.S_ISLNK(st.st_mode):
            continue
        recorded.append((path, stat.S_IMODE(st.st_mode)))
    for path, mode in recorded:
        os.chmod(path, mode & ~0o222)
    return recorded


def _restore_modes(recorded: list[tuple[Path, int]]) -> list[str]:
    """Put the exact recorded mode bits back. Returns the failures."""
    errors: list[str] = []
    for path, mode in recorded:
        try:
            os.chmod(path, mode)
        except OSError as exc:
            errors.append(f"{path}: {exc}")
    return errors


def _inventory(survey_root: Path, exclude: Path) -> dict[str, tuple[int, int]]:
    """Every file in the survey tree minus the Work folder.

    The value is (size, mtime in nanoseconds). The read-only window
    changes only ctime, so applying and restoring it never shows up here.
    """
    inv: dict[str, tuple[int, int]] = {}
    for path in survey_root.rglob("*"):
        if path == exclude or exclude in path.parents:
            continue
        if path.is_symlink() or not path.is_file():
            continue
        try:
            st = path.stat()
        except OSError:
            continue
        inv[str(path.relative_to(survey_root))] = (st.st_size, st.st_mtime_ns)
    return inv


def _listing(folder: Path) -> list[str]:
    """The sorted file names in one folder, empty when it is missing."""
    if not folder.is_dir():
        return []
    return sorted(p.name for p in folder.iterdir() if p.is_file())


def _log_tail(log_path: Path) -> str:
    """The end of the log, capped, empty when the log never appeared."""
    try:
        text = log_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return text[-LOG_TAIL_CHARS:]


def _r_codes(log_path: Path) -> list[int]:
    """Every r(NNN) error code in the log, in order of appearance."""
    codes: list[int] = []
    try:
        text = log_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return codes
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("r(") and line.endswith(");"):
            digits = line[2:-2]
            if digits.isdigit():
                codes.append(int(digits))
    return codes


def _save_target(survey_root: Path, save_to: str | Path) -> Path:
    """The checked path of a ``save_to`` dataset. Raises ValueError.

    The path must be absolute, end in .dta, and sit inside the survey's
    Work folder. The folders that exist are resolved before the check, so
    a link cannot carry the save out of Work. Nothing is created here.
    """
    from short_paths import plain_path_text  # noqa: PLC0415

    target = Path(save_to)
    if not target.is_absolute() or target.suffix.lower() != ".dta":
        raise ValueError("save_to must be a full path to a .dta file, "
                         f"not {str(save_to)!r}")
    work = Path(plain_path_text(str(_work_path(survey_root).resolve())))
    parent = Path(plain_path_text(str(target.parent.resolve())))
    if not parent.is_relative_to(work):
        raise ValueError("save_to must sit inside the survey's Work folder "
                         f"{work}, and {target} does not")
    return target


def _mkdir_lines(folder: Path) -> list[str]:
    """The runner's lines that create the missing levels of ``folder``.

    Stata creates the folder of a save, and Python does not. One
    "capture mkdir" per missing level, top first. The lint refuses mkdir
    in the caller's code. These lines are the runner's own, like its
    save, and _save_target has checked that the save sits inside Work.
    The scratch folder exists, so a result_dta save needs no line.
    """
    missing: list[Path] = []
    while not folder.exists() and folder.parent != folder:
        missing.insert(0, folder)
        folder = folder.parent
    return [f'capture mkdir "{level.as_posix()}"' for level in missing]


def _kill(proc: subprocess.Popen) -> None:
    """Kill the Stata child itself.

    The runner starts Stata without a shell, so the Popen child is the
    Stata process. On Windows taskkill /T takes the process tree, which
    is the amendment 6 semantics there.
    """
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                       capture_output=True)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        return
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def _refusal(flagged: list[dict], code_sha256: str | None) -> dict:
    """The result shape for a run the guard refused before starting."""
    return {
        "exit": None,
        "log_path": None,
        "log_tail": "",
        "flagged_lines": flagged,
        "data_readonly_window": {"applied": False, "paths": 0,
                                 "restored": None, "restore_errors": []},
        "inventory_diff": None,
        "timed_out": False,
        "refused": True,
        "code_sha256": code_sha256,
        "staged_do": None,
        "r_codes": [],
        "scratch_created": [],
        "duration_seconds": 0.0,
    }


def _batch_command(stata_exe: str, do_name: str, *, platform: str | None = None) -> list[str]:
    """Windows /e exits unattended; /b waits for a confirmation dialog."""
    flag = "/e" if (platform or os.name) == "nt" else "-b"
    return [stata_exe, flag, "do", do_name]


def run_guarded(survey_root: str | Path, code_or_path: str | Path,
                stata_exe: str,
                timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
                scratch_name: str = DEFAULT_SCRATCH_NAME,
                data_roots: list[Path] | None = None,
                result_dta: str = "",
                save_to: str | Path | None = None) -> dict:
    """Run Stata code against one survey under the five-part guard.

    The result dict always carries: exit (the informational batch exit
    code, None when nothing ran), log_path, log_tail, flagged_lines,
    data_readonly_window, inventory_diff, and timed_out. It also carries
    refused, code_sha256, staged_do, r_codes, scratch_created, and
    duration_seconds for the caller's log entry.

    ``data_roots`` are the folders the run sets read-only. The default is
    the survey's own Data folder. A caller whose survey root is the
    container of the master folder passes the Data folders it found.

    ``result_dta`` is a plain file name. When it is given, the runner
    itself adds one line after the caller's code: a save of the data in
    memory to that file in the scratch folder. The lint reads only the
    caller's code, so the caller cannot save anywhere else. An earlier
    file of that name is removed first, so a failed run leaves no old
    result behind. The result dict then carries result_dta, the full
    path, or None when Stata wrote no such file.

    ``save_to`` is the other form: a full path to a .dta file inside the
    survey's Work folder. The assembly step uses it for the assembled
    dataset, which belongs in the durable Work folder and not in the
    scratch. The runner adds the save line itself, as for ``result_dta``,
    and refuses a path outside Work before anything runs. Stata creates
    the missing folders of that path: the runner adds one "capture mkdir"
    line per missing level before its save. The result dict then carries
    saved_to, the full path, or None when Stata wrote no such file.
    """
    survey_root = Path(survey_root).resolve()
    if not survey_root.is_dir():
        raise ValueError(f"the survey folder does not exist: {survey_root}")
    result_dta = str(result_dta or "")
    if result_dta and (Path(result_dta).name != result_dta
                       or not result_dta.lower().endswith(".dta")):
        raise ValueError("result_dta must be a plain .dta file name, "
                         f"not {result_dta!r}")
    if result_dta and save_to:
        raise ValueError("give result_dta or save_to, not both")
    save_target = _save_target(survey_root, save_to) if save_to else None

    code, refusal_reason = _read_code(survey_root, code_or_path)
    if code is None:
        return _refusal([{"line": 0, "text": str(code_or_path),
                          "reason": refusal_reason}], None)
    code_sha256 = hashlib.sha256(code.encode("utf-8")).hexdigest()

    flagged = lint(code)
    if flagged:
        return _refusal(flagged, code_sha256)

    work = _work_folder(survey_root)
    scratch = work / SCRATCH_PARENT / scratch_name
    scratch.mkdir(parents=True, exist_ok=True)
    stem = f"guarded_{time.strftime('%Y%m%d_%H%M%S')}_{os.getpid()}"
    n = 0
    while (scratch / f"{stem}_{n}.do").exists():
        n += 1
    do_path = scratch / f"{stem}_{n}.do"
    log_path = do_path.with_suffix(".log")
    # The staged file gets a short header. Line numbers in flagged_lines
    # always refer to the code before this header. Batch Stata wraps its
    # log at 79 characters, and a wrapped error message is harder to
    # read back, so the header sets the widest line size Stata allows.
    staged = ("* Staged by stata_exec.run_guarded.\n"
              "set more off\n"
              "set linesize 255\n" + code.rstrip("\n") + "\n")
    result_path = scratch / result_dta if result_dta else save_target
    if result_path is not None:
        # An earlier file of this name goes first, so a failed run
        # leaves no old result that reads as this run's.
        if result_path.exists():
            result_path.unlink()
        where = ("the scratch folder only" if result_dta
                 else "the survey's Work folder only")
        staged += (f"* The runner adds this save. It writes into {where}.\n"
                   + "".join(line + "\n"
                             for line in _mkdir_lines(result_path.parent))
                   + f'save "{result_path.as_posix()}", replace\n')
    do_path.write_text(staged, encoding="utf-8")

    data_root = survey_root / "Data"
    roots = [Path(p) for p in data_roots] if data_roots is not None \
        else [data_root]
    # A folder inside another root would have its mode recorded twice, the
    # second time already read-only, and the restore would keep it so.
    roots = [root for root in roots
             if not any(other != root and other in root.parents
                        for other in roots)]
    roots = list(dict.fromkeys(roots))
    before = _inventory(survey_root, exclude=work)
    stata_dir = data_root / "Stata"
    if not stata_dir.is_dir():
        for root in roots:
            if (Path(root) / "Stata").is_dir():
                stata_dir = Path(root) / "Stata"
                break
    listing_before = _listing(stata_dir)
    scratch_before = {p.name for p in scratch.iterdir()}

    recorded: list[tuple[Path, int]] = []
    window = {"applied": False, "paths": 0, "restored": None,
              "restore_errors": []}
    exit_code: int | None = None
    timed_out = False
    error: str | None = None
    started = time.monotonic()
    try:
        for root in roots:
            if Path(root).is_dir():
                recorded += _apply_readonly(Path(root))
                window["applied"] = True
        window["paths"] = len(recorded)
        env = dict(os.environ)
        env["STATATMP"] = str(scratch)
        try:
            # Batch mode writes <stem>.log in the cwd during the run, so
            # a kill on timeout keeps the partial log as evidence.
            proc = subprocess.Popen(
                _batch_command(stata_exe, do_path.name),
                cwd=scratch, env=env,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as exc:
            error = f"Stata did not start: {exc}"
            proc = None
        if proc is not None:
            try:
                exit_code = proc.wait(timeout=timeout_seconds)
            except subprocess.TimeoutExpired:
                timed_out = True
                _kill(proc)
                exit_code = proc.returncode
            except KeyboardInterrupt:
                # Finish stopping the child before restoring Data permissions.
                # Its partial log stays in scratch for the caller's report.
                _kill(proc)
                raise
    finally:
        errors = _restore_modes(recorded)
        if recorded:
            window["restored"] = not errors
            window["restore_errors"] = errors
    duration = time.monotonic() - started

    after = _inventory(survey_root, exclude=work)
    diff = {
        "added": sorted(set(after) - set(before)),
        "removed": sorted(set(before) - set(after)),
        "changed": sorted(k for k in set(before) & set(after)
                          if before[k] != after[k]),
        "data_stata_before": listing_before,
        "data_stata_after": _listing(stata_dir),
    }
    scratch_created = sorted({p.name for p in scratch.iterdir()}
                             - scratch_before)

    result = {
        "exit": exit_code,
        "log_path": str(log_path) if log_path.exists() else None,
        "log_tail": _log_tail(log_path),
        "flagged_lines": [],
        "data_readonly_window": window,
        "inventory_diff": diff,
        "timed_out": timed_out,
        "refused": False,
        "code_sha256": code_sha256,
        "staged_do": str(do_path),
        "r_codes": _r_codes(log_path),
        "scratch_created": scratch_created,
        "duration_seconds": round(duration, 3),
    }
    if result_dta:
        result["result_dta"] = (str(result_path) if result_path.is_file()
                                else None)
    if save_target is not None:
        result["saved_to"] = (str(save_target) if save_target.is_file()
                              else None)
    if error:
        result["error"] = error
    return result
