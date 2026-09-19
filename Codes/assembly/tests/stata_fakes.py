"""A fake Stata for the assembly tests. No real Stata, no model.

The fake reads the do-file it is given and writes the log real Stata
would write for it: an echo of each command, and for each GLD_STEP,
GLD_MASTER and GLD_FINAL display line the counts the test scripted. It
can stop at one step with an error code and a message, plant a data
listing in the log, and copy a dataset to the save the runner added, the
way Stata's save would write it.

Two forms share one log writer:

- ``fake_exe(folder, script)`` writes a small executable. The real guard
  in ``stata_exec.run_guarded`` starts it as it would start Stata, so the
  read-only window, the scratch folder and the staged do-file are the
  real ones.
- ``InProcessStata(folder, script)`` has the ``run(code, save_to)``
  method of ``stata_run.GuardedStata`` and writes the log in process.

The fake copies bytes for its save. It never builds a dataset.
"""
from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

# What the fake writes for a count the test did not script.
DEFAULTS = {"APPEND": 10, "MERGE1": 0, "MERGE2": 0, "MERGE3": 100,
            "ROWS": 100, "KEPT": 100}


def fake_log(text: str, script: dict) -> tuple[str, str]:
    """(the log Stata would write for ``text``, the path it saved or "").

    ``script`` holds:
      counts       {"<step>": {"MERGE1": n, ...}}; a missing count takes
                   DEFAULTS
      master_rows  the rows of the master (100)
      final        [rows, columns] of the assembled dataset ([100, 10])
      fail_at      the step where Stata stops, with fail_code (198) and
                   fail_message
      listing      log lines of a data listing, planted near the top
      copy_from    a .dta whose bytes the save writes; without it the
                   fake copies the master file the do-file opens
      no_save      true: the save writes no file
      no_mkdir     true: a capture mkdir creates no folder, as when
                   Stata cannot create it
      dup          {"<n>": {"ROWS": n, "RULE 1 DROPPED": n, "AFTER": n,
                   "LEFT": n}}: the GLD_DUP counts of duplicate block n;
                   without it the fake writes no GLD_DUP line
      runs         a list of dicts, one per run in order, each merged over
                   the script for that run (``script_for_run``); the last
                   one serves every later run. Real Stata counts a later
                   merge differently after a keep rule drops rows, and
                   this is how the fake does the same.

    ``fail_message`` may hold a line break: Stata wraps a long message
    over two lines in the log, and the fake can write it that way.
    """
    counts = {str(k): v for k, v in (script.get("counts") or {}).items()}
    fail_at = script.get("fail_at")
    out = ["", "  (fake Stata, for the tests)", "", ". do staged.do", ""]
    listing = list(script.get("listing") or [])
    saved = ""
    stopped = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("*"):
            continue
        out.append(". " + line)
        if listing and line.startswith("use "):
            out += listing
            listing = []
        found = re.match(r'display "GLD_STEP (\d+) (\w+)', line)
        if found:
            number, kind = found.group(1), found.group(2)
            if kind == "BEGIN":
                out.append(f"GLD_STEP {number} BEGIN")
                if fail_at is not None and int(number) == int(fail_at):
                    code = int(script.get("fail_code") or 198)
                    out += [". merge (the command of this step)",
                            str(script.get("fail_message")
                                or "invalid syntax"),
                            f"r({code});", "", "end of do-file",
                            f"r({code});"]
                    stopped = True
                    break
                continue
            value = (counts.get(number) or {}).get(kind, DEFAULTS[kind])
            out.append(f"GLD_STEP {number} {kind} {value}")
            continue
        found = re.match(r'display "GLD_DUP (\d+) (BEGIN|ROWS|AFTER|LEFT|'
                         r'RULE \d+ DROPPED)', line)
        if found:
            # The counts of the duplicate rules, when the test scripted
            # them in "dup": {"<n>": {"ROWS": n, "RULE 1 DROPPED": n,
            # "AFTER": n, "LEFT": n}}. Unscripted, the fake writes none.
            number, kind = found.group(1), found.group(2)
            scripted = (script.get("dup") or {}).get(number)
            if scripted is not None and kind == "BEGIN":
                out.append(f"GLD_DUP {number} BEGIN")
            elif scripted is not None and kind in scripted:
                out.append(f"GLD_DUP {number} {kind} {scripted[kind]}")
            continue
        if line.startswith('display "GLD_MASTER ROWS'):
            out.append(f"GLD_MASTER ROWS {script.get('master_rows', 100)}")
            continue
        if line.startswith('display "GLD_FINAL'):
            rows, columns = script.get("final") or [100, 10]
            out.append(f"GLD_FINAL ROWS {rows} COLUMNS {columns}")
            continue
        found = re.fullmatch(r'capture mkdir "([^`"][^"]*)"', line)
        if found:
            # Stata's mkdir creates one level. capture hides the error of
            # a level that exists or cannot be created.
            if not script.get("no_mkdir"):
                try:
                    Path(found.group(1)).mkdir()
                except OSError:
                    pass
            continue
        found = re.fullmatch(r'save "([^`"][^"]*)", replace', line)
        source = script.get("copy_from") or _master_of(text)
        if found and source and not script.get("no_save"):
            # Stata saves the dataset in memory. The fake copies the
            # bytes of the master file in its place: the tests read the
            # flow and the path, never this file's rows. A save to a
            # folder that does not exist fails, as it does in Stata.
            target = Path(found.group(1))
            if not target.parent.is_dir():
                out += [f"file {target.as_posix()} could not be opened",
                        "r(603);", "", "end of do-file", "r(603);"]
                stopped = True
                break
            shutil.copyfile(source, target)
            saved = str(target)
            out.append(f"file {target.as_posix()} saved")
    if not stopped:
        out.append("end of do-file")
    return "\n".join(out) + "\n", saved


def script_for_run(script: dict, index: int) -> dict:
    """The script of run number ``index`` (0 is the first run)."""
    runs = list(script.get("runs") or [])
    if not runs:
        return script
    merged = {name: value for name, value in script.items()
              if name != "runs"}
    merged.update(runs[min(index, len(runs) - 1)])
    return merged


def _master_of(text: str) -> str:
    """The master file a do-file opens, from its raw folder and its use.

    CHANGED (2026-09-19, the template's locals). The raw folder was the
    `raw' local. It is the template's path_in_stata now, built from the
    locals of section 1.2, so the fake expands the locals in file order,
    the way Stata does.
    """
    known: dict[str, str] = {}
    for match in re.finditer(r'^local\s+(\w+)\s+"([^"]*)"\s*$', text, re.M):
        known[match.group(1)] = re.sub(
            r"`(\w+)'", lambda ref: known.get(ref.group(1), ""),
            match.group(2))
    use = re.search(r'^use "`path_in_stata\'/([^"]+)", clear$', text, re.M)
    if not known.get("path_in_stata") or not use:
        return ""
    path = Path(known["path_in_stata"]) / use.group(1)
    return str(path) if path.is_file() else ""


def main(script_path: str) -> int:
    """The fake executable: the guard calls it as ``stata -b do file.do``."""
    script = json.loads(Path(script_path).read_text())
    # The runs are counted in a file beside the script, because each run
    # starts the fake as a new process.
    counter = Path(script_path).with_suffix(".runs")
    index = int(counter.read_text()) if counter.is_file() else 0
    counter.write_text(str(index + 1))
    script = script_for_run(script, index)
    do_file = Path(sys.argv[-1])
    text = do_file.read_text()
    Path("fake_stata_ran.txt").write_text(text)
    log, _ = fake_log(text, script)
    do_file.with_suffix(".log").write_text(log)
    return 0


def fake_exe(folder: Path, script: dict, name: str = "fake_stata") -> Path:
    """Write a fake Stata executable that follows ``script``. Returns it."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    script_path = folder / f"{name}.json"
    script_path.write_text(json.dumps(script))
    # A new script starts at its first run.
    script_path.with_suffix(".runs").unlink(missing_ok=True)
    wrapper = folder / f"{name}.sh"
    wrapper.write_text(
        "#!/bin/sh\n"
        f'exec "{sys.executable}" -c "import sys; '
        f"sys.path.insert(0, '{HERE}'); import stata_fakes; "
        f"raise SystemExit(stata_fakes.main('{script_path}'))\" \"$@\"\n")
    wrapper.chmod(0o755)
    return wrapper


class InProcessStata:
    """The ``run(code, save_to)`` of GuardedStata, answered by the fake.

    It keeps every code it was given, so a test can read what Stata was
    asked to run.
    """

    def __init__(self, folder: Path, script: dict | None = None) -> None:
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.script = dict(script or {})
        self.codes: list[str] = []
        self.saves: list = []

    def run(self, code: str, save_to=None) -> dict:
        self.codes.append(code)
        self.saves.append(save_to)
        text = code
        if save_to is not None:
            # The runner's own lines, as run_guarded adds them: Stata
            # creates each missing folder of the save, then saves.
            missing = []
            folder = Path(save_to).parent
            while not folder.exists() and folder.parent != folder:
                missing.insert(0, folder)
                folder = folder.parent
            text += "\n" + "".join(f'capture mkdir "{level.as_posix()}"\n'
                                   for level in missing)
            text += f'save "{Path(save_to).as_posix()}", replace\n'
        log, saved = fake_log(text, script_for_run(self.script,
                                                   len(self.codes) - 1))
        log_path = self.folder / f"run_{len(self.codes)}.log"
        log_path.write_text(log)
        result = {"exit": 0, "log_path": str(log_path), "timed_out": False,
                  "refused": False, "flagged_lines": [],
                  "inventory_diff": {"added": [], "removed": [],
                                     "changed": []},
                  "data_readonly_window": {"applied": True}}
        if save_to is not None:
            result["saved_to"] = saved or None
        return result
