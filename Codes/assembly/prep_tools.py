"""The tools the harmonization-prep chat has and the readiness chat does not.

The readiness chat answers one question: can this survey be harmonized.
The prep chat answers the next one: how do the datasets go together. It
reads the two tables the prep run wrote, it measures a key, it changes
the assembly plan, it runs the plan, and it writes assembly.do.

The tools split in two, and the split is the whole point of this module.

READ AND MEASURE. Free, local and silent. ``read_classification`` and
``read_assembly_plan`` read the two tables. ``describe_datasets`` says
what columns each dataset holds and what one of its rows is.
``measure_key``, ``explain_duplicates`` and ``compare_columns`` are the
three counting tools of ``key_tools``, behind the allowed-column rule of
``key_columns``. No data value is ever returned by any of them.

CHANGE AND WRITE. Each one prints the exact change and waits for the
person at the keyboard to type yes. ``set_assembly_step`` changes a key,
changes the order, drops a dataset from the plan or puts one back.
``run_assembly`` runs the plan and saves the assembled dataset.
``write_assembly_do`` writes or refreshes assembly.do.

Every change is measured BEFORE it is proposed. ``set_assembly_step``
runs the changed plan with ``assembly.run_plan``, which is the same code
the step itself uses, and refuses a change that makes any join m:m. An
m:m join pairs every row of one side with every row of the other and
invents rows that neither file holds, so it is refused and not asked
about.

The master is not a tool. The classification step chooses it by a fixed
rule, and this chat cannot change it.

The plan on disk, the do-file and the assembled dataset carry the same
fingerprint when they agree. A change to the plan gives the plan a new
fingerprint, and the plan then says the two other files are stale until
``write_assembly_do`` and ``run_assembly`` refresh them.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CODES = HERE.parent

for _folder in (HERE, CODES / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import assembly  # noqa: E402
import dataset_classification as dc  # noqa: E402
import key_columns  # noqa: E402
import key_tools  # noqa: E402
import runlog  # noqa: E402
import ui  # noqa: E402
from survey_paths import find_stata_dir  # noqa: E402

# How much of one answer may reach the model. A survey with 800 columns
# would otherwise fill a turn with column names.
MAX_COLUMNS_SHOWN = 200
MAX_ANSWER_CHARS = 40_000

# What set_assembly_step may do.
ACTIONS = ("set_key", "set_order", "drop", "restore")

_NO_METADATA = ("no metadata folder was given to this chat, so the "
                "assembly plan cannot be read or changed. Start the chat "
                "with --data pointing at the survey's metadata folder.")


# ---------------------------------------------------------------------------
# what the agent is told about this stage
# ---------------------------------------------------------------------------

SYSTEM_NOTE = """

THE STAGE YOU ARE IN. This chat is harmonization-prep, the stage after
readiness. Readiness decided that the datasets and the documents are in
order. Your question is how the datasets go together.

THE TWO TABLES the prep run already wrote, and what they mean:

- The dataset classification (read_classification) says what each dataset
  IS, in the project's own vocabulary: the module words, the subset words
  and the period word. One dataset is marked M, the master. The master is
  chosen by a fixed rule in code, from the classification, and neither you
  nor the person in this chat can change it. Read the rule in the table's
  own master_rule field and quote it; do not offer to pick another master.
- The assembly plan (read_assembly_plan) is the ordered list of steps that
  turns the separate files into one dataset. An append adds the rows of a
  period slice of the master's own module. A merge joins another dataset
  on the columns both sides carry. Each step names its key and what it
  expects to do to the row count: 1:1, m:1, 1:m, or rows add. A dataset
  the plan could not join is in left_out with the reason.

A KEY MAY USE SAMPLING AND HOUSEHOLD IDENTIFICATION COLUMNS ONLY. The
sampling unit, the stratum, the geography, the household serial, the
schedule or interview number, the visit or round, the period slice, and
the roster line number inside the household. A characteristic of the
person is never a key column: sex, age, education, employment, wages,
industry, occupation, marital status, migration. A column that neither
its name nor its label explains is refused too. The rule is enforced in
code, not by you. A refused column comes back with the reason and the
whole allowed list, so read the refusal instead of guessing again.

MEASURE BEFORE YOU PROPOSE. measure_key, explain_duplicates and
compare_columns are free, local and silent: they return counts, column
types and yes/no answers, and never a data value. Say what you measured.
Do not describe what the data says, do not guess a row count, and do not
propose a key you have not measured on both sides of the join. When a
person asks why a key leaves duplicates, or before you propose a deeper
key, call explain_duplicates: it counts the rows that repeat another row
whole, the rows that share the key only because a key column is missing,
and which allowed column would split the rest.

WHAT M:M MEANS. A join where neither side identifies the shared columns
pairs every row of one side with every row of the other and invents rows
that neither file holds. set_assembly_step measures the changed plan
first and refuses such a change. That refusal is not negotiable; find a
deeper key instead.

EVERY APPEND RUNS ON ONE KEY. The plan stores the key after the appends
once, and the run counts the repeated rows with it. Setting the key of
one append step therefore sets it for every append step and for the plan.
Say that before you propose such a change.

YOU NEVER RUN ANYTHING THE PERSON DID NOT ASK FOR. set_assembly_step,
run_assembly, write_assembly_do and run_stata each print the exact change
and wait for a typed yes at the keyboard. Propose first, act when told.
A typed no changes nothing on disk, and the plan, the do-file and the
assembled dataset stay as they were.

AFTER A CHANGE the do-file and the assembled dataset are stale until they
are rewritten. read_assembly_plan says so. Offer write_assembly_do and
run_assembly; do not call them on your own."""


# ---------------------------------------------------------------------------
# the plan on disk
# ---------------------------------------------------------------------------

# The fields of the report that make up the plan. assembly.run copies
# them out of build_plan's answer, and do_file_text, run_plan and
# confirm_lines read them back under these names.
PLAN_FIELDS = ("master", "master_key", "append_key", "steps", "left_out",
               "reason", "shared_period_column", "period_order_read")


def plan_of(result: dict) -> dict:
    """The plan fields of one assembly report, as build_plan returns them."""
    plan = {name: result.get(name) for name in PLAN_FIELDS}
    plan["steps"] = list(plan.get("steps") or [])
    plan["left_out"] = list(plan.get("left_out") or [])
    plan["master_key"] = list(plan.get("master_key") or [])
    plan["append_key"] = list(plan.get("append_key") or [])
    return json.loads(json.dumps(plan, default=str))


def fingerprint(plan: dict) -> str:
    """One checksum over everything that decides what the plan does.

    The do-file and the assembled dataset carry the fingerprint of the
    plan they were made from. Three equal fingerprints mean the three
    files agree; a different one means a file is stale.
    """
    shape = {
        "master": plan.get("master") or "",
        "master_key": list(plan.get("master_key") or []),
        "append_key": list(plan.get("append_key") or []),
        "steps": [
            {"n": step.get("n"), "operation": step.get("operation"),
             "input": step.get("input"), "key": list(step.get("key") or []),
             "expected": step.get("expected"),
             "fixes": [{"column": fix.get("column"),
                        "width": fix.get("width"),
                        "type_mismatch": fix.get("type_mismatch"),
                        "leading_zero_mismatch": fix.get(
                            "leading_zero_mismatch")}
                       for fix in step.get("fixes") or []],
             "columns_not_filled": [left.get("column") for left
                                    in step.get("columns_not_filled") or []]}
            for step in plan.get("steps") or []],
        "left_out": sorted(str(gone.get("dataset"))
                           for gone in plan.get("left_out") or []),
    }
    text = json.dumps(shape, sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _renumber(steps: list[dict]) -> list[dict]:
    for number, step in enumerate(steps, 1):
        step["n"] = number
    return steps


def rebuild_step_details(plan: dict, reader) -> None:
    """Recompute every field of a step that its key decides.

    A changed key changes the type fixes the do-file carries and the
    columns a merge may fill. Both are measured from the data at plan
    time, exactly as build_plan measures them, so a changed key that
    kept the old measurements would give Stata the wrong instruction.
    """
    master = str(plan.get("master") or "")
    if not master:
        return
    source_of: dict[str, str] = {}
    for column, _ in reader.columns(master):
        source_of.setdefault(column, master)
    steps = plan.get("steps") or []
    for step in steps:
        if step.get("operation") != "append":
            continue
        try:
            for column, _ in reader.columns(step["input"]):
                source_of.setdefault(column, step["input"])
        except Exception:  # noqa: BLE001 - a file the run will report
            continue
    for step in steps:
        name = step["input"]
        try:
            here = [column for column, _ in reader.columns(name)]
        except Exception:  # noqa: BLE001
            continue
        if step.get("operation") == "append":
            columns = [c for c in step["key"] if c in here]
            step["fixes"] = assembly._type_fixes(reader, name, columns,
                                                 source_of)
            continue
        shared = list(step["key"])
        both = [c for c in here if c in source_of and c not in shared]
        step.update(assembly._fillable_columns(reader, name, both, source_of))
        step["fixes"] = assembly._type_fixes(reader, name, shared, source_of)
        for column in here:
            source_of.setdefault(column, name)
    assembly._carry_fixes(steps, reader)


def cardinality_of(measured: dict) -> str:
    """What one measured merge step really is, in the plan's own words.

    The same mapping ``_decide_merge`` uses when it builds a step. It is
    applied here to the measurement of the RUNNING master, which is the
    dataset the earlier steps leave behind, so a changed key is judged
    against what the plan actually produces.
    """
    master_unique = bool(measured.get("master_unique_on_the_key"))
    using_unique = bool(measured.get("using_unique_on_the_key"))
    if master_unique and using_unique:
        return assembly.ONE_TO_ONE
    if using_unique:
        return assembly.MANY_TO_ONE
    if master_unique:
        return assembly.ONE_TO_MANY
    return "m:m"


def remeasure(plan: dict, reader) -> dict:
    """Run the plan locally, set each step's cardinality, and say what broke.

    Returns ``{"run", "m_to_m", "errors", "changed_expectations"}``. The
    run is ``assembly.run_plan``'s own answer with the assembled frame
    removed, so nothing is held and nothing is written. The plan's steps
    are updated in place with the measured cardinality, because an
    expectation nobody measured is a guess.

    The plan is run twice when a cardinality changed: run_plan reads
    ``expected`` while it accounts for a step, so the numbers a person
    reads have to come from a run that already knew the right word.
    """
    result = assembly.run_plan(plan, reader)
    result.pop("frame", None)
    changed: list[str] = []
    for measured in result.get("steps") or []:
        if measured.get("operation") != "merge":
            continue
        word = cardinality_of(measured)
        for step in plan.get("steps") or []:
            if step["n"] != measured["n"]:
                continue
            if word != "m:m" and step.get("expected") != word:
                changed.append(f"{step['input']} is {word}, not "
                               f"{step.get('expected')}")
                step["expected"] = word
    if changed:
        result = assembly.run_plan(plan, reader)
        result.pop("frame", None)
    m_to_m = [step for step in result.get("steps") or []
              if step.get("did_not_run")]
    broken = [step for step in result.get("steps") or []
              if step.get("error") and not step.get("did_not_run")]
    return {"run": result, "m_to_m": m_to_m, "broken": broken,
            "errors": list(result.get("errors") or []),
            "changed_expectations": changed}


def _capped(text: str) -> str:
    if len(text) <= MAX_ANSWER_CHARS:
        return text
    return text[:MAX_ANSWER_CHARS] + (
        f"\n[truncated, {len(text) - MAX_ANSWER_CHARS} more characters]")


# ---------------------------------------------------------------------------
# the tools
# ---------------------------------------------------------------------------


class PrepTools:
    """The prep chat's own tools for one survey. Construct once per session."""

    def __init__(self, survey_root: Path, metadata_dir: Path | None = None,
                 stata_dir: Path | None = None, reader=None) -> None:
        self.root = Path(survey_root).resolve()
        if not self.root.is_dir():
            raise NotADirectoryError(f"not a folder: {self.root}")
        self.metadata_dir = Path(metadata_dir).absolute() if metadata_dir \
            else None
        self.stata_dir = Path(stata_dir) if stata_dir \
            else find_stata_dir(self.root)
        self._reader = reader
        self._log = None

    # -- the pieces --------------------------------------------------------

    def reader(self):
        if self._reader is None:
            if not self.stata_dir or not Path(self.stata_dir).is_dir():
                raise FileNotFoundError(
                    "this survey has no Data/Stata folder with datasets in "
                    "it, so nothing can be measured.")
            self._reader = key_tools.DatasetReader(self.stata_dir)
        return self._reader

    def datasets(self) -> list[str]:
        return self.reader().names()

    def _survey_id(self) -> str:
        match = re.match(r"([A-Za-z]{3}_\d{4}_[A-Za-z0-9-]+)_V\d+",
                         self.root.name)
        return match.group(1) if match else self.root.name

    def _run_log(self):
        """The survey's data log, which is where an assembly change belongs."""
        if self.metadata_dir is None:
            return None
        if self._log is None:
            try:
                self._log = runlog.RunLog(self.metadata_dir, "data",
                                          self._survey_id())
            except Exception:  # noqa: BLE001 - a log never stops the work
                return None
        return self._log

    def _record(self, kind: str, **details) -> None:
        log = self._run_log()
        if log is not None:
            log.record(kind, actor="person via chat", **details)

    def _record_decline(self, question: str) -> None:
        log = self._run_log()
        if log is not None:
            log.record("consent", actor="person", outcome="declined",
                       answer="no", question=question[:120])

    def _path(self, name: str) -> Path | None:
        if self.metadata_dir is None:
            return None
        return self.metadata_dir / name

    def _load_report(self, name: str) -> tuple[dict | None, str]:
        path = self._path(name)
        if path is None:
            return None, _NO_METADATA
        if not path.is_file():
            return None, (f"{name} is not in the metadata folder. The step "
                          "that writes it has not run for this survey yet.")
        try:
            return json.loads(path.read_text(encoding="utf-8")), ""
        except (OSError, ValueError) as exc:
            return None, f"{name} could not be read: {type(exc).__name__}: {exc}"

    # -- read --------------------------------------------------------------

    def read_classification(self) -> str:
        """What each dataset is, and which one the code marked the master."""
        blob, problem = self._load_report(dc.JSON_NAME)
        if blob is None:
            return problem
        out = {
            "survey": blob.get("survey"),
            "status": blob.get("status"),
            "master": blob.get("master"),
            "master_rule": blob.get("master_rule"),
            "datasets_seen": blob.get("datasets_seen"),
            "rows": blob.get("rows") or [],
            "notes": blob.get("notes") or [],
            "words_outside_the_vocabulary": blob.get("own_words") or [],
            "review_reason": blob.get("review_reason") or "",
            "the_master_rule_is_fixed": (
                "the code chooses the master from the classification. This "
                "chat cannot change it."),
        }
        return _capped(f'<report name="{dc.JSON_NAME}">\n'
                       + json.dumps(out, indent=2, default=str)
                       + "\n</report>")

    def _stamp(self, result: dict, plan: dict, *, was: str = "",
               do_file: bool = False, assembled: bool = False) -> dict:
        """The fingerprint block, kept true after one write.

        A report with no block was written by the prep run itself, which
        wrote the plan, the do-file and the dataset in one go, so the
        three agreed at that moment. ``was`` is the fingerprint of the
        plan as it was before this call changed it, which is what the two
        other files were built from.
        """
        stamp = dict(result.get("prep_chat") or {})
        if "plan_fingerprint" not in stamp:
            seed = was or fingerprint(plan)
            stamp.setdefault("do_file_fingerprint", seed)
            stamp.setdefault("assembled_fingerprint", seed)
        now = fingerprint(plan)
        stamp["plan_fingerprint"] = now
        if do_file:
            stamp["do_file_fingerprint"] = now
        if assembled:
            stamp["assembled_fingerprint"] = now
        return stamp

    def _freshness(self, result: dict) -> dict:
        """Whether the do-file and the assembled dataset match the plan."""
        now = fingerprint(plan_of(result))
        stamp = self._stamp(result, plan_of(result))
        do_path = self._path(assembly.DO_NAME)
        data_path = self._path(assembly.DATA_NAME)
        return {
            "plan_fingerprint": now,
            "assembly_do_on_disk": bool(do_path and do_path.is_file()),
            "assembly_do_matches_the_plan":
                bool(do_path and do_path.is_file()
                     and stamp.get("do_file_fingerprint") == now),
            "assembled_dataset_on_disk": bool(data_path and data_path.is_file()),
            "assembled_dataset_matches_the_plan":
                bool(data_path and data_path.is_file()
                     and stamp.get("assembled_fingerprint") == now),
        }

    def read_assembly_plan(self) -> str:
        """The ordered steps, what each one expects, and what was left out."""
        blob, problem = self._load_report(assembly.JSON_NAME)
        if blob is None:
            return problem
        out = {
            "survey": blob.get("survey"),
            "status": blob.get("status"),
            "master": blob.get("master"),
            "master_key": blob.get("master_key") or [],
            "key_after_the_appends": blob.get("append_key") or [],
            "steps": [
                {"n": step.get("n"), "operation": step.get("operation"),
                 "input": step.get("input"), "key": step.get("key") or [],
                 "expected": step.get("expected"),
                 "level": step.get("level"),
                 "reason": step.get("reason"),
                 "key_columns_the_run_has_to_fix":
                     [fix.get("column") for fix in step.get("fixes") or []]}
                for step in blob.get("steps") or []],
            "left_out": blob.get("left_out") or [],
            "keys": [
                {"dataset": record.get("dataset"),
                 "key": record.get("key") or [],
                 "level": record.get("level"),
                 "unique": record.get("unique"),
                 "rows": record.get("rows"),
                 "duplicates": record.get("duplicates"),
                 "status": record.get("status")}
                for record in blob.get("keys") or []],
            "run": {k: v for k, v in (blob.get("run") or {}).items()
                    if k != "steps"},
            "assembled_dataset": blob.get("saved") or "not saved",
            "do_file": blob.get("do_file") or "",
            "reason": blob.get("reason") or "",
            "review_reason": blob.get("review_reason") or "",
            "changes_made_in_this_chat":
                (blob.get("prep_chat") or {}).get("changes") or [],
        }
        out.update(self._freshness(blob))
        return _capped(f'<report name="{assembly.JSON_NAME}">\n'
                       + json.dumps(out, indent=2, default=str)
                       + "\n</report>")

    def describe_datasets(self, dataset: str = "") -> str:
        """The columns of each dataset and what one of its rows is.

        The columns and their labels come from the same reader the
        variable profile uses. The level and the key come from the
        assembly plan's own key records, which the key step measured.
        No data value is returned.
        """
        try:
            names = self.datasets()
        except FileNotFoundError as exc:
            return str(exc)
        wanted = str(dataset or "").strip()
        if wanted:
            if wanted not in names:
                return (f"{wanted!r} is not a dataset of this survey. The "
                        "datasets are: " + ", ".join(names) + ".")
            names = [wanted]
        blob, _ = self._load_report(assembly.JSON_NAME)
        by_key = {record.get("dataset"): record
                  for record in ((blob or {}).get("keys") or [])}
        master = (blob or {}).get("master") or ""
        out = []
        for name in names:
            frame = self.reader().frame(name)
            record = by_key.get(name) or {}
            columns = []
            for column, label in self.reader().columns(name)[:MAX_COLUMNS_SHOWN]:
                found = key_columns.decide(column, label)
                entry_column = {
                    "column": column,
                    "label": label,
                    "dtype": str(frame[column].dtype),
                    "a_key_may_use_it": found.allowed,
                }
                if found.allowed:
                    entry_column["role"] = found.role
                else:
                    entry_column["why_not"] = found.reason
                columns.append(entry_column)
            entry = {
                "dataset": name,
                "is_the_master": name == master,
                "rows": int(len(frame)),
                "columns": int(len(frame.columns)),
                "level": record.get("level") or "not measured yet",
                "key": record.get("key") or [],
                "key_is_unique": record.get("unique"),
                "duplicates_on_the_key": record.get("duplicates"),
                "columns_shown": columns,
            }
            if len(frame.columns) > MAX_COLUMNS_SHOWN:
                entry["note"] = (f"only the first {MAX_COLUMNS_SHOWN} of "
                                 f"{len(frame.columns)} columns are shown.")
            out.append(entry)
        return _capped(json.dumps(out, indent=2, default=str))

    # -- the allowed-column rule -------------------------------------------

    def _check_dataset(self, name: str) -> str:
        try:
            names = self.datasets()
        except FileNotFoundError as exc:
            return str(exc)
        if name not in names:
            return (f"{name!r} is not a dataset of this survey. The datasets "
                    "are: " + ", ".join(names) + ".")
        return ""

    def allowed_names(self, dataset: str) -> list[str]:
        allowed, _ = key_columns.split_columns(self.reader().columns(dataset))
        return [found.column for found in allowed]

    def _master_size(self, plan: dict) -> tuple[int, int]:
        """The rows and the columns of the master file itself.

        A plan with no step assembles to the master alone, so this is
        what the person is really approving. It reads the file locally
        and returns two counts, never a value.
        """
        master = str(plan.get("master") or "")
        try:
            frame = self.reader().frame(master)
        except Exception:  # noqa: BLE001 - a missing file, reported as 0
            return 0, 0
        return int(len(frame)), int(len(frame.columns))

    def _check_columns(self, dataset: str, columns: list[str]) -> str:
        """The refusal for a candidate key, or "" when every column may be
        used.

        The same rule the key step enforces: ``key_columns.decide`` on the
        name AND the label of every column. A characteristic of the person
        can never enter a key, whatever the counts would say.
        """
        labels = dict(self.reader().columns(dataset))
        unknown = [c for c in columns if c not in labels]
        if unknown:
            return (f"{dataset} has no column named "
                    + ", ".join(sorted(unknown)) + ". The columns a key may "
                    "use here are: " + ", ".join(self.allowed_names(dataset))
                    + ".")
        for column in columns:
            found = key_columns.decide(column, labels.get(column, ""))
            if not found.allowed:
                return (f"{column} is refused as a key column of {dataset}: "
                        f"{found.reason}.\n\n"
                        + key_columns.describe_allowed()
                        + f"\n\nThe columns of {dataset} a key may use: "
                        + ", ".join(self.allowed_names(dataset)) + ".")
        return ""

    def measure_key(self, dataset: str, columns: list[str]) -> str:
        """Count the rows, the distinct combinations and the duplicates."""
        problem = self._check_dataset(dataset)
        if problem:
            return problem
        columns = [str(c) for c in columns or []]
        if not columns:
            return "measure_key needs at least one column."
        problem = self._check_columns(dataset, columns)
        if problem:
            return problem
        answer = key_tools.measure_key(self.reader(), dataset, columns)
        return json.dumps(answer, indent=2, default=str)

    def explain_duplicates(self, dataset: str, key: list[str]) -> str:
        """Look into the duplicates one key leaves. Counts only."""
        problem = self._check_dataset(dataset)
        if problem:
            return problem
        key = [str(c) for c in key or []]
        if not key:
            return "explain_duplicates needs at least one key column."
        problem = self._check_columns(dataset, key)
        if problem:
            return problem
        answer = key_tools.explain_duplicates(self.reader(), dataset, key)
        return _capped(json.dumps(answer, indent=2, default=str))

    def compare_columns(self, file_a: str, file_b: str, column: str) -> str:
        """What one column looks like on each side of a join. Counts only."""
        for name in (file_a, file_b):
            problem = self._check_dataset(name)
            if problem:
                return problem
        for name in (file_a, file_b):
            problem = self._check_columns(name, [str(column)])
            if problem:
                return problem
        answer = key_tools.compare_columns(self.reader(), file_a, file_b,
                                           str(column))
        return json.dumps(answer, indent=2, default=str)

    # -- change ------------------------------------------------------------

    def _apply(self, plan: dict, action: str, dataset: str,
               key: list[str] | None, position) -> tuple[str, str]:
        """Change the plan in place. Returns (what changed, the refusal)."""
        steps = plan["steps"]
        by_input = {step["input"]: step for step in steps}
        left_out = plan["left_out"]
        if action == "set_key":
            step = by_input.get(dataset)
            if step is None:
                return "", (f"{dataset} is not a step of the plan. The steps "
                            "are: " + ", ".join(by_input) + ".")
            if not key:
                return "", "set_key needs the columns of the new key."
            before = " ".join(step["key"])
            step["key"] = list(key)
            if step["operation"] == "append":
                # Every append runs on one key, and the run counts the
                # duplicates after an append with plan["append_key"].
                # A step key that walked away from it would make the
                # report state a count nobody asked for.
                plan["append_key"] = list(key)
                for other in steps:
                    if other["operation"] == "append":
                        other["key"] = list(key)
                return (f"the key of step {step['n']} (append {dataset}) "
                        f"becomes {' '.join(key)}, and was "
                        f"{before or '(none)'}. Every append runs on one "
                        "key, so the plan's key after the appends becomes "
                        f"{' '.join(key)} too"), ""
            return (f"the key of step {step['n']} ({step['operation']} "
                    f"{dataset}) becomes {' '.join(key)}, and was "
                    f"{before or '(none)'}"), ""
        if action == "set_order":
            step = by_input.get(dataset)
            if step is None:
                return "", (f"{dataset} is not a step of the plan. The steps "
                            "are: " + ", ".join(by_input) + ".")
            try:
                place = int(position)
            except (TypeError, ValueError):
                return "", "set_order needs position, a whole number from 1."
            if place < 1 or place > len(steps):
                return "", (f"position must be between 1 and {len(steps)}; "
                            f"{place} is outside the plan.")
            before = step["n"]
            steps.remove(step)
            steps.insert(place - 1, step)
            _renumber(steps)
            return (f"{dataset} moves from step {before} to step {place}"), ""
        if action == "drop":
            step = by_input.get(dataset)
            if step is None:
                return "", (f"{dataset} is not a step of the plan. The steps "
                            "are: " + ", ".join(by_input) + ".")
            steps.remove(step)
            _renumber(steps)
            left_out.append({
                "dataset": dataset,
                "reason": "a person dropped it from the plan in the prep chat"})
            return f"{dataset} is dropped from the plan", ""
        if action == "restore":
            gone = [entry for entry in left_out
                    if entry.get("dataset") == dataset]
            if not gone:
                return "", (f"{dataset} is not in left_out. The datasets left "
                            "out are: "
                            + (", ".join(str(entry.get("dataset"))
                                         for entry in left_out) or "(none)")
                            + ".")
            if not key:
                return "", ("restore needs the key the merge joins on. "
                            "Measure it first with measure_key.")
            for entry in gone:
                left_out.remove(entry)
            steps.append({
                "n": len(steps) + 1,
                "operation": "merge",
                "input": dataset,
                "key": list(key),
                "expected": assembly.MANY_TO_ONE,
                "level": "",
                "fixes": [],
                "reason": ("a person put it back into the plan in the prep "
                           "chat, on the key " + " ".join(key)),
            })
            _renumber(steps)
            return (f"{dataset} goes back into the plan as step "
                    f"{len(steps)}, joined on {' '.join(key)}"), ""
        return "", ("action must be one of " + ", ".join(ACTIONS) + ".")

    def set_assembly_step(self, action: str = "", dataset: str = "",
                          key=None, position=None, confirm=input) -> str:
        """Change the plan, after the change is measured and confirmed.

        The change is applied to a copy, the copy is run locally with the
        same code the assembly step uses, and a change that makes any
        join m:m is refused before anybody is asked about it. What the
        person sees in the panel is the measured consequence, not a
        prediction.
        """
        if self.metadata_dir is None:
            return _NO_METADATA
        result, problem = self._load_report(assembly.JSON_NAME)
        if result is None:
            return problem
        action = str(action or "").strip()
        if action not in ACTIONS:
            return "action must be one of " + ", ".join(ACTIONS) + "."
        dataset = str(dataset or "").strip()
        columns = [str(c) for c in (key or [])]
        if not dataset:
            # The allowed-column rule reads the columns of one dataset,
            # so a key with no dataset has nothing to check against.
            # Answer with a sentence instead of reading a file named "".
            return (f"{action} needs the dataset whose step you want to "
                    "change.")
        # Every action names a dataset of this survey, whether it is in
        # the plan or in left_out.
        problem = self._check_dataset(dataset)
        if problem:
            return problem
        if columns:
            problem = self._check_columns(dataset, columns)
            if problem:
                return problem

        plan = plan_of(result)
        if not plan.get("master"):
            return ("the plan has no master, so there is no step to change. "
                    + (plan.get("reason") or ""))
        was = fingerprint(plan)
        changed, refusal = self._apply(plan, action, dataset, columns,
                                       position)
        if refusal:
            return refusal

        reader = self.reader()
        rebuild_step_details(plan, reader)
        measured = remeasure(plan, reader)
        if measured["m_to_m"]:
            named = ", ".join(str(step["input"])
                              for step in measured["m_to_m"])
            return ("refused: that change makes the join with " + named
                    + " m:m. Neither the running master nor that file "
                    "identifies the shared key columns, so the join would "
                    "pair every row of one side with every row of the other "
                    "and invent rows that neither file holds. Nothing "
                    "changed. Measure a deeper key and try again.")
        if measured["broken"]:
            said = "; ".join(f"{step['input']}: {step['error']}"
                             for step in measured["broken"])
            return ("refused: that change stops a step of the plan. " + said
                    + ". Nothing changed.")

        lines = [f"CHANGE THE ASSEMBLY PLAN of {result.get('survey') or ''}:",
                 f"  {changed}.", ""]
        for note in measured["changed_expectations"]:
            lines.append(f"  re-measured: {note}")
        if measured["changed_expectations"]:
            lines.append("")
        lines.append("  The plan after the change, measured on this laptop:")
        for step in plan["steps"]:
            lines.append(f"    {step['n']}. {step['operation']} "
                         f"{step['input']} on {' '.join(step['key'])} "
                         f"({step['expected']})")
        for gone in plan["left_out"]:
            lines.append(f"    -  {gone['dataset']} is left out: "
                         f"{gone['reason']}")
        run = measured["run"]
        if run.get("status") == "nothing_to_run":
            # run_plan runs nothing for a plan with no step and reports
            # no row. The master is still a dataset, so the consequence
            # of the change is the master alone, not an empty file.
            master_rows, master_columns = self._master_size(plan)
            lines += ["",
                      "  After this change no step is left in the plan. The "
                      "assembled dataset would be the master "
                      f"{plan.get('master')} alone, which holds "
                      f"{master_rows} row(s) and {master_columns} column(s)."]
        else:
            lines += ["",
                      f"  The measured run gives {run.get('rows', 0)} row(s) "
                      f"and {run.get('columns', 0)} column(s)."]
        lines.append(f"  {assembly.JSON_NAME} and {assembly.MD_NAME} are "
                     "rewritten. No dataset is written by this question, and "
                     f"{assembly.DO_NAME} is not rewritten either.")
        for error in measured["errors"]:
            lines.append(f"  error in the measured run: {error}")

        if not ui.gate_confirm("change the assembly plan", lines, confirm):
            self._record_decline(f"change the assembly plan: {changed}")
            return ("the person at the keyboard did not confirm; nothing "
                    "changed.")

        for name in PLAN_FIELDS:
            result[name] = plan[name]
        rows, notes = assembly.screen(plan, None, result.get("keys") or [])
        result["rows"] = rows
        result["notes"] = notes
        result["status"] = "planned" if plan["steps"] else "no_plan"
        result["run"] = {"status": "not run since the plan changed"}
        result["saved"] = ""
        result["review_reason"] = assembly.needs_review(result)
        stamp = self._stamp(result, plan, was=was)
        stamp["changes"] = list(stamp.get("changes") or []) + [{
            "action": action, "dataset": dataset, "key": columns,
            "position": position, "what_changed": changed,
            "at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        }]
        result["prep_chat"] = stamp
        assembly.write_reports(result, self.metadata_dir)
        # A plan with no step runs nothing and reports no row. What the
        # person approved is the master alone, so the log, the answer and
        # the panel all carry the master's own count instead of zero.
        if run.get("status") == "nothing_to_run":
            rows_now = self._master_size(plan)[0]
            said = ("No step is left in the plan, so the assembled dataset "
                    f"would be the master {plan.get('master')} alone, which "
                    f"holds {rows_now} row(s).")
        else:
            rows_now = run.get("rows")
            said = f"The measured run gives {run.get('rows', 0)} row(s)."
        self._record("assembly_plan_changed", action=action,
                     dataset=dataset or None, key=" ".join(columns) or None,
                     what=changed, steps=len(plan["steps"]),
                     measured_rows=rows_now)
        return (f"changed: {changed}. {assembly.JSON_NAME} and "
                f"{assembly.MD_NAME} are rewritten. {said} "
                f"{assembly.DO_NAME} and {assembly.DATA_NAME} are now stale: "
                f"write_assembly_do refreshes the do-file and run_assembly "
                "rebuilds the dataset. Both ask before they write.")

    # -- write -------------------------------------------------------------

    def run_assembly(self, confirm=input) -> str:
        """Run the plan and save the assembled dataset, after a typed yes."""
        if self.metadata_dir is None:
            return _NO_METADATA
        result, problem = self._load_report(assembly.JSON_NAME)
        if result is None:
            return problem
        plan = plan_of(result)
        if not plan.get("steps"):
            return ("the plan holds no step, so there is nothing to assemble "
                    "and nothing to save. " + (plan.get("reason") or ""))
        # This call runs the plan and saves the dataset. It does not
        # write assembly.do, so the panel must not say that it does.
        lines = assembly.confirm_lines(plan, self.metadata_dir,
                                       writes_do_file=False)
        if not ui.gate_confirm("run the assembly plan and save the dataset",
                               lines, confirm):
            self._record_decline("run the assembly plan and save the dataset")
            return ("the person at the keyboard did not confirm; nothing ran "
                    "and nothing was saved.")

        reader = self.reader()
        run_result = assembly.run_plan(plan, reader)
        frame = run_result.pop("frame", None)
        result["run"] = run_result
        errors = list(run_result.get("errors") or [])
        saved = ""
        if frame is None:
            result["status"] = "run_failed"
        else:
            trouble = assembly.save_assembled(frame,
                                              self.metadata_dir
                                              / assembly.DATA_NAME)
            if trouble:
                errors.append("the assembled dataset could not be written: "
                              + trouble)
                result["status"] = "save_failed"
            else:
                saved = str(self.metadata_dir / assembly.DATA_NAME)
                result["saved"] = saved
                result["status"] = ("assembled"
                                    if run_result["status"] == "ran"
                                    else "assembled_with_errors")
        result["errors"] = errors
        rows, notes = assembly.screen(plan, run_result,
                                      result.get("keys") or [])
        result["rows"] = rows
        result["notes"] = notes
        result["review_reason"] = assembly.needs_review(result)
        result["prep_chat"] = self._stamp(result, plan,
                                          assembled=bool(saved))
        assembly.write_reports(result, self.metadata_dir)
        self._record("assembly_run", outcome=run_result.get("status", "done"),
                     rows=run_result.get("rows"),
                     columns=run_result.get("columns"),
                     saved=saved or None, errors=errors or None)
        parts = [f"the run is {run_result.get('status')}: "
                 f"{run_result.get('rows', 0)} row(s), "
                 f"{run_result.get('columns', 0)} column(s)."]
        for step in run_result.get("steps") or []:
            parts.append(
                f"  {step['n']}. {step['operation']} {step['input']} on "
                + " ".join(step["key"]) + ": "
                + (f"{step.get('rows_added', 0)} row(s) added"
                   if step["operation"] == "append" else
                   f"{step.get('matched_rows', 0)} matched, "
                   f"{step.get('unmatched_master_rows', 0)} master-only, "
                   f"{step.get('unmatched_using_rows', 0)} using-only"))
        parts.append("saved: " + (saved or "nothing was saved"))
        for error in errors:
            parts.append("error: " + error)
        return _capped("\n".join(parts))

    def write_assembly_do(self, confirm=input) -> str:
        """Write or refresh assembly.do from the plan, after a typed yes."""
        if self.metadata_dir is None:
            return _NO_METADATA
        result, problem = self._load_report(assembly.JSON_NAME)
        if result is None:
            return problem
        if not self.stata_dir:
            return ("this survey has no Data/Stata folder, so the do-file "
                    "would name no dataset to open.")
        plan = plan_of(result)
        path = self.metadata_dir / assembly.DO_NAME
        text = assembly.do_file_text(plan, Path(self.stata_dir),
                                     self.metadata_dir,
                                     str(result.get("survey") or ""))
        lines = [f"WRITE {assembly.DO_NAME} for "
                 f"{result.get('survey') or 'this survey'}:",
                 f"  to  : {path}",
                 f"  from: the plan as it stands, "
                 f"{len(plan.get('steps') or [])} step(s) on the master "
                 f"{plan.get('master') or '(none)'}",
                 f"  {'the file on disk is replaced' if path.is_file() else 'the file does not exist yet'}.",
                 f"  {len(text.splitlines())} line(s) of Stata. It writes no "
                 "dataset and runs nothing."]
        if not ui.gate_confirm(f"write {assembly.DO_NAME}", lines, confirm):
            self._record_decline(f"write {assembly.DO_NAME}")
            return ("the person at the keyboard did not confirm; "
                    f"{assembly.DO_NAME} was not written.")
        path.write_text(text, encoding="utf-8")
        result["do_file"] = str(path)
        result["prep_chat"] = self._stamp(result, plan, do_file=True)
        assembly.write_reports(result, self.metadata_dir)
        self._record("assembly_do_written", path=str(path),
                     steps=len(plan.get("steps") or []))
        return (f"written: {path}. It holds "
                f"{len(plan.get('steps') or [])} step(s) in the plan's own "
                "order, with the plan's own keys.")

    # -- the dispatch ------------------------------------------------------

    def dispatch(self, name: str, args: dict) -> str:
        if name == "read_classification":
            return self.read_classification()
        if name == "read_assembly_plan":
            return self.read_assembly_plan()
        if name == "describe_datasets":
            return self.describe_datasets(str(args.get("dataset") or ""))
        if name == "measure_key":
            return self.measure_key(str(args.get("dataset", "")),
                                    args.get("columns") or [])
        if name == "explain_duplicates":
            return self.explain_duplicates(
                str(args.get("dataset", "")),
                args.get("key") or args.get("columns") or [])
        if name == "compare_columns":
            return self.compare_columns(str(args.get("file_a", "")),
                                        str(args.get("file_b", "")),
                                        str(args.get("column", "")))
        # The gated verbs read the keyboard through ui.ask, the same door
        # the pack gate uses, so one place decides how a question is put.
        if name == "set_assembly_step":
            return self.set_assembly_step(str(args.get("action", "")),
                                          str(args.get("dataset") or ""),
                                          args.get("key"),
                                          args.get("position"),
                                          confirm=ui.ask)
        if name == "run_assembly":
            return self.run_assembly(confirm=ui.ask)
        if name == "write_assembly_do":
            return self.write_assembly_do(confirm=ui.ask)
        return f"unknown tool: {name}"


# ---------------------------------------------------------------------------
# the schemas
# ---------------------------------------------------------------------------

# The names this module adds to a chat. readiness_chat refuses every one
# of them in the readiness stage and answers with the pointer to prep.
TOOL_NAMES = ("read_classification", "read_assembly_plan",
              "describe_datasets", "measure_key", "explain_duplicates",
              "compare_columns", "set_assembly_step", "run_assembly",
              "write_assembly_do")

# The three that stop and wait for a typed yes at the keyboard.
GATED_NAMES = ("set_assembly_step", "run_assembly", "write_assembly_do")


def tool_schemas() -> list[dict]:
    """The prep tools in the chat's provider-neutral schema shape."""
    return [
        {
            "name": "read_classification",
            "description": (
                "Read the dataset classification table: what each dataset "
                "is, in the project vocabulary, and which one the code "
                "marked the master. The master rule is fixed and this chat "
                "cannot change it. Start here before you touch the plan."),
            "input_schema": {"type": "object", "properties": {},
                             "required": []},
        },
        {
            "name": "read_assembly_plan",
            "description": (
                "Read the assembly plan: the ordered appends and merges, "
                "the key and the expected cardinality of each step, the "
                "datasets left out with their reason, the measured key of "
                "every dataset, and whether assembly.do and the assembled "
                "dataset still match the plan."),
            "input_schema": {"type": "object", "properties": {},
                             "required": []},
        },
        {
            "name": "describe_datasets",
            "description": (
                "The columns of each dataset with their labels and types, "
                "whether a key may use each column and why, and the level "
                "and key the key step measured. Row and column counts only, "
                "never a data value."),
            "input_schema": {
                "type": "object",
                "properties": {"dataset": {
                    "type": "string",
                    "description": "one dataset file name; omit for all"}},
                "required": [],
            },
        },
        {
            "name": "measure_key",
            "description": (
                "Count the rows, the distinct combinations, the duplicate "
                "rows and the rows with a missing key value for one "
                "candidate key in one dataset. Counts and column types "
                "only, never a value. Free and local. A key column must be "
                "a sampling or identification variable; a characteristic of "
                "the person is refused in code."),
            "input_schema": {
                "type": "object",
                "properties": {
                    "dataset": {"type": "string"},
                    "columns": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["dataset", "columns"],
            },
        },
        {
            "name": "explain_duplicates",
            "description": (
                "Look into the duplicates one key leaves in one dataset: "
                "the sizes of the duplicate groups, how many duplicate rows "
                "repeat another row whole (a record to drop, which no "
                "column can split), how many share the key only because a "
                "key column is missing or blank in them, which allowed "
                "column not in the key yet would split the rest (in how "
                "many groups it varies and how many duplicates would "
                "remain, best first, at most 10), and in how many sampling "
                "units the duplicates sit. Counts only, never a value or a "
                "unit code. Free and local. A key column must be a sampling "
                "or identification variable; a characteristic of the person "
                "is refused in code."),
            "input_schema": {
                "type": "object",
                "properties": {
                    "dataset": {"type": "string"},
                    "key": {"type": "array", "items": {"type": "string"},
                            "description": "the key that leaves duplicates"},
                },
                "required": ["dataset", "key"],
            },
        },
        {
            "name": "compare_columns",
            "description": (
                "Compare one column across two datasets: the type on each "
                "side, whether one side is text and the other a number, "
                "whether one side keeps leading zeros, and how many "
                "distinct values the two sides share. Counts only, never a "
                "value. Free and local."),
            "input_schema": {
                "type": "object",
                "properties": {
                    "file_a": {"type": "string"},
                    "file_b": {"type": "string"},
                    "column": {"type": "string"},
                },
                "required": ["file_a", "file_b", "column"],
            },
        },
        {
            "name": "set_assembly_step",
            "description": (
                "Change the assembly plan: set_key changes the key of one "
                "step, set_order moves a step to another position, drop "
                "takes a dataset out of the plan, and restore puts a "
                "left-out dataset back. The changed plan is run locally "
                "first, every cardinality is re-measured, and a change that "
                "makes any join m:m is refused. The person at the keyboard "
                "sees the measured plan and must type yes. Use only when "
                "the user explicitly asked for that change."),
            "input_schema": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": list(ACTIONS)},
                    "dataset": {"type": "string",
                                "description": "the dataset the step reads"},
                    "key": {"type": "array", "items": {"type": "string"},
                            "description": "the new key, for set_key and "
                                           "restore"},
                    "position": {"type": "integer",
                                 "description": "the new step number, for "
                                                "set_order; 1 is first"},
                },
                "required": ["action", "dataset"],
            },
        },
        {
            "name": "run_assembly",
            "description": (
                "Run the plan as it stands and save the assembled dataset "
                "beside the reports. The raw datasets are not touched. The "
                "person at the keyboard sees every step and must type yes. "
                "Use only when the user asked to run the plan."),
            "input_schema": {"type": "object", "properties": {},
                             "required": []},
        },
        {
            "name": "write_assembly_do",
            "description": (
                "Write or refresh assembly.do from the plan as it stands, "
                "so a person can run the same steps in Stata. It writes one "
                "text file, runs nothing, and the person at the keyboard "
                "must type yes. Use it after a change to the plan."),
            "input_schema": {"type": "object", "properties": {},
                             "required": []},
        },
    ]
