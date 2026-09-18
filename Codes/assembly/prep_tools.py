"""The tools the harmonization-prep chat has and the readiness chat does not.

The readiness chat answers one question: can this survey be harmonized.
The prep chat answers the next one: how do the datasets go together. It
reads the two tables the prep run wrote, it measures a key, it changes
the assembly plan, it runs the plan, and it writes assembly.do.

The tools split in two, and the split is the whole point of this module.

READ AND MEASURE. Free, local and silent. ``read_classification`` and
``read_assembly_plan`` read the two tables. ``describe_datasets`` says
what columns each dataset holds and what one of its rows is.
``measure_key``, ``explain_duplicates``, ``compare_columns`` and
``measure_link`` are the counting tools of ``key_tools``, behind the
allowed-column rule of ``key_columns``. No data value is ever returned by
any of them.

CHANGE AND WRITE. Each one prints the exact change and waits for the
person at the keyboard to type yes. ``set_assembly_step`` changes a key,
changes the order, drops a dataset from the plan or puts one back.
``run_assembly`` runs the plan and saves the assembled dataset.
``write_assembly_do`` writes or refreshes assembly.do.

TEST IN STATA. ``test_assembly_do`` is the one place Stata runs. It runs
assembly.do once, at the end, behind one typed yes, and compares Stata's
dataset with the Python assembled dataset. The answer holds counts and
column names, never a value. The chat has no other Stata: the agent
explores with the Python tools, which ask nothing.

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
import os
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
import key_agent  # noqa: E402
import key_columns  # noqa: E402
import key_tools  # noqa: E402
import link_evidence  # noqa: E402
import runlog  # noqa: E402
import stata_exec  # noqa: E402
import ui  # noqa: E402
from survey_paths import find_stata_dir  # noqa: E402

# How much of one answer may reach the model. A survey with 800 columns
# would otherwise fill a turn with column names.
MAX_COLUMNS_SHOWN = 200
MAX_ANSWER_CHARS = 40_000

# What set_assembly_step may do.
ACTIONS = ("set_key", "set_order", "drop", "restore")

# The Stata test of assembly.do. Stata saves its dataset under this name
# in the Work scratch folder, never over the Python assembled dataset.
TEST_DTA_NAME = "assembly_do_test.dta"
# The time limit of one Stata run. On expiry the guard stops Stata.
STATA_TIME_LIMIT_MINUTES = 20
# Two numbers agree when they are this close. Stata stores a float in 4
# bytes, so a value can come back a little different from the double the
# Python run saved.
NUMBER_RTOL = 1e-6
NUMBER_ATOL = 1e-9
# At most this many log lines that name an error reach the answer.
MAX_ERROR_LINES = 10
MAX_ERROR_LINE_CHARS = 200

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
industry, occupation, marital status, migration. An amount of money, a
rate, a characteristic of the dwelling and a number column with
fractional values are refused too, whatever the column name says. A
column that neither its name nor its label explains is refused too. The
rule is enforced in code, not by you. A refused column comes back with
the reason and the whole allowed list, so read the refusal instead of
guessing again.

A PRIMARY KEY AND A JOIN KEY ARE TWO THINGS. A primary key identifies the
rows of one dataset. A join key connects two datasets and may repeat on
the master's side. An industry, occupation or education code never
identifies a person, but it may key a lookup table of its kind and join a
survey file to that lookup. measure_key and explain_duplicates check a
primary key, in the dataset's role from the classification.
compare_columns and measure_link check a join key.

A JOIN KEY MAY CARRY ANOTHER NAME ON EACH SIDE. The plan shows such a step
as "dist_code = subnatid2": the master's column, then the using file's. The
code proposes such a link only with evidence: the same name, a line of a
harmonization do-file that maps one column to the other, or one specific
code concept on both sides of a lookup the classification names. A value
overlap alone is never evidence. read_assembly_plan lists every proposed
link with its status: join_key_names_differ or join_key_names_match for a
confirmed link, and needs_mapping_evidence, no_value_overlap or
unsafe_many_to_many for one the plan did not make. Measure a link with
measure_link before you propose it, and put it in the plan with
set_assembly_step, giving key for the master's columns and using_key for
the using file's.

MEASURE BEFORE YOU PROPOSE, AND MEASURE WITH PYTHON. describe_datasets,
measure_key, explain_duplicates, compare_columns, measure_link and
profile_dataset are free, local and silent: they return counts, column types and yes/no
answers, and never a data value. They ask the person nothing, so use them
as often as the question needs. read_pipeline_file shows how a step
works. Say what you measured.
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

YOU HAVE NO FREE-FORM STATA. Never write Stata code to describe,
codebook, tabulate, check duplicates or try a merge. The Python tools
above measure all of that and ask nothing. Stata runs in one place only:
test_assembly_do, at the end.

YOU NEVER RUN ANYTHING THE PERSON DID NOT ASK FOR. set_assembly_step,
run_assembly, write_assembly_do and test_assembly_do each print the exact
change or run and wait for a typed yes at the keyboard. Propose first, act
when told. A typed no changes nothing on disk, and the plan, the do-file
and the assembled dataset stay as they were.

AFTER A CHANGE the do-file and the assembled dataset are stale until they
are rewritten. read_assembly_plan says so. Offer write_assembly_do and
run_assembly; do not call them on your own.

THE STATA TEST COMES LAST. When the plan is final, assembly.do matches it
and run_assembly has saved the Python assembled dataset, offer
test_assembly_do. It runs that assembly.do once in Stata and says "match",
or names the columns that differ and how many rows differ in each, or
gives Stata's error code and the log lines that name the error. It never
returns a value. A difference means the do-file and the Python run do not
do the same thing: say which columns differ and read the step that makes
them. Do not call it on your own."""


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
             **_extra_shape(step),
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


def _extra_shape(step: dict) -> dict:
    """The fields a step adds to the fingerprint only when they are used.

    A step that joins on the same names on both sides and drops nothing
    gives the fingerprint it gave before a key could carry two names, so
    a plan written then does not read as stale now.
    """
    extra: dict = {}
    left, right = assembly.step_keys(step)
    if right != left:
        extra["right_key"] = right
    dropped = list(step.get("using_columns_dropped") or [])
    if dropped:
        extra["using_columns_dropped"] = dropped
    return extra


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
        left, right = assembly.step_keys(step)
        step["key"] = list(left)
        step["left_key"] = list(left)
        step["right_key"] = list(right)
        step.update(assembly.merge_details(reader, name, left, right,
                                           source_of))
        for column in assembly.using_columns(step, reader):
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
        self._documented: dict | None = None

    # -- the pieces --------------------------------------------------------

    def roles(self) -> dict[str, str]:
        """The role of each dataset, from the classification on disk.

        Read again only when the file changes, because the key rule asks
        for the role of every column it decides.
        """
        path = self._path(dc.JSON_NAME)
        try:
            stamp = path.stat().st_mtime_ns if path else None
        except OSError:
            stamp = None
        cached = getattr(self, "_roles_cache", None)
        if cached is not None and cached[0] == stamp:
            return cached[1]
        blob, _ = self._load_report(dc.JSON_NAME)
        roles: dict[str, str] = {}
        if blob and blob.get("status") == "classified":
            try:
                roles = key_agent.dataset_roles(blob)
            except Exception:  # noqa: BLE001 - an unreadable table is no role
                roles = {}
        self._roles_cache = (stamp, roles)
        return roles

    def role(self, dataset: str) -> str:
        return self.roles().get(dataset, key_columns.OBSERVATIONAL)

    def documented(self) -> dict:
        """The documented partners of each column, from the survey's do-files.

        Read once per chat, read-only, inside the survey folder.
        """
        if self._documented is None:
            try:
                self._documented = link_evidence.partners(
                    link_evidence.mappings(self.root))
            except Exception:  # noqa: BLE001 - no evidence is no partner
                self._documented = {}
        return self._documented

    def decide(self, dataset: str, column: str,
               purpose: str = key_columns.PRIMARY_KEY):
        """The key rule for one column, as the key step applies it."""
        return key_tools.decide_column(self.reader(), dataset, column,
                                       purpose, self.role(dataset),
                                       self.documented().get(column))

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
                 "left_key": assembly.step_keys(step)[0],
                 "right_key": assembly.step_keys(step)[1],
                 "link_evidence": (step.get("link") or {}).get("evidence"),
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
                 "grain": record.get("grain") or record.get("level"),
                 "dataset_role": record.get("dataset_role")
                 or key_columns.OBSERVATIONAL,
                 "primary_key": record.get("primary_key") or [],
                 "link_candidates": record.get("link_candidates") or [],
                 "unique": record.get("unique"),
                 "rows": record.get("rows"),
                 "duplicates": record.get("duplicates"),
                 "status": key_agent.key_status(record)}
                for record in blob.get("keys") or []],
            "links": [
                {"left_dataset": link.get("left_dataset"),
                 "left_key": link.get("left_key") or [],
                 "right_dataset": link.get("right_dataset"),
                 "right_key": link.get("right_key") or [],
                 "expected_cardinality": link.get("expected_cardinality"),
                 "evidence": link.get("evidence"),
                 "status": link.get("status"),
                 "reason": link.get("reason"),
                 "measured": link.get("measured") or {}}
                for link in blob.get("links") or []],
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
                found = self.decide(name, column)
                joins = self.decide(name, column, key_columns.JOIN_KEY)
                entry_column = {
                    "column": column,
                    "label": label,
                    "dtype": str(frame[column].dtype),
                    "a_key_may_use_it": found.allowed,
                    "a_join_key_may_use_it": joins.allowed,
                }
                if found.allowed:
                    entry_column["role"] = found.role
                else:
                    entry_column["why_not"] = found.reason
                if joins.allowed:
                    entry_column["concept"] = joins.concept
                    if not found.allowed:
                        entry_column["join_role"] = joins.role
                columns.append(entry_column)
            entry = {
                "dataset": name,
                "is_the_master": name == master,
                "dataset_role": self.role(name),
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

    def allowed_names(self, dataset: str,
                      purpose: str = key_columns.PRIMARY_KEY) -> list[str]:
        allowed, _ = key_tools.split_dataset(self.reader(), dataset, purpose,
                                             self.role(dataset),
                                             self.documented())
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

    def _check_columns(self, dataset: str, columns: list[str],
                       purpose: str = key_columns.PRIMARY_KEY) -> str:
        """The refusal for a candidate key, or "" when every column may be
        used.

        The same rule the key step enforces: ``key_columns.decide`` on the
        name, the label and the values of every column, for the purpose
        of the key and in the dataset's role. A characteristic of the
        person can never enter a key, whatever the counts would say.
        """
        labels = dict(self.reader().columns(dataset))
        unknown = [c for c in columns if c not in labels]
        if unknown:
            return (f"{dataset} has no column named "
                    + ", ".join(sorted(unknown)) + ". The columns a key may "
                    "use here are: "
                    + ", ".join(self.allowed_names(dataset, purpose)) + ".")
        for column in columns:
            found = self.decide(dataset, column, purpose)
            if not found.allowed:
                return (f"{column} is refused as a key column of {dataset}: "
                        f"{found.reason}.\n\n"
                        + key_columns.describe_allowed()
                        + f"\n\nThe columns of {dataset} a key may use: "
                        + ", ".join(self.allowed_names(dataset, purpose))
                        + ".")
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
        answer = key_tools.explain_duplicates(
            self.reader(), dataset, key, dataset_role=self.role(dataset),
            documented=self.documented())
        return _capped(json.dumps(answer, indent=2, default=str))

    def compare_columns(self, file_a: str, file_b: str, column: str,
                        column_b: str = "") -> str:
        """What one join column looks like on each side. Counts only.

        ``column_b`` names the column in ``file_b`` when it carries
        another name there.
        """
        column_b = str(column_b or column)
        for name in (file_a, file_b):
            problem = self._check_dataset(name)
            if problem:
                return problem
        for name, one in ((file_a, str(column)), (file_b, column_b)):
            problem = self._check_columns(name, [one], key_columns.JOIN_KEY)
            if problem:
                return problem
        answer = key_tools.compare_columns(self.reader(), file_a, file_b,
                                           str(column), column_b)
        return json.dumps(answer, indent=2, default=str)

    def measure_link(self, file_a: str, columns_a, file_b: str,
                     columns_b) -> str:
        """Measure one candidate join, names may differ. Counts only.

        The join-key rule is checked on both sides first. The answer says
        the rows, the distinct combinations and the uniqueness of each
        side, the shared combinations, the matched and unmatched rows, the
        type and leading-zero differences and the cardinality. An m:m
        answer is a join the plan refuses.
        """
        columns_a = [str(c) for c in columns_a or []]
        columns_b = [str(c) for c in columns_b or []] or list(columns_a)
        for name in (file_a, file_b):
            problem = self._check_dataset(name)
            if problem:
                return problem
        if not columns_a or len(columns_a) != len(columns_b):
            return ("measure_link needs the same number of columns on each "
                    "side, and at least one.")
        for name, columns in ((file_a, columns_a), (file_b, columns_b)):
            problem = self._check_columns(name, columns, key_columns.JOIN_KEY)
            if problem:
                return problem
        answer = key_tools.measure_link(self.reader(), file_a, columns_a,
                                        file_b, columns_b)
        if answer["cardinality"] == "m:m":
            answer["refused"] = ("neither side is unique on the key, so the "
                                 "join is m:m and the plan never makes it")
        return _capped(json.dumps(answer, indent=2, default=str))

    # -- change ------------------------------------------------------------

    def _apply(self, plan: dict, action: str, dataset: str,
               key: list[str] | None, position,
               using_key: list[str] | None = None) -> tuple[str, str]:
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
            using = list(using_key or key)
            if step["operation"] == "append" and using != list(key):
                return "", ("an append runs on one key with the same names "
                            "on both sides, so set_key of an append takes "
                            "no using_key.")
            before = assembly.key_cell(step)
            step["key"] = list(key)
            step["left_key"] = list(key)
            step["right_key"] = using
            if using != list(key):
                step["link"] = {"left_key": list(key), "right_key": using,
                                "evidence": "a person set this key in the "
                                            "prep chat"}
            else:
                step.pop("link", None)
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
                    f"{dataset}) becomes {assembly.key_cell(step)}, and was "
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
            using = list(using_key or key)
            step = {
                "n": len(steps) + 1,
                "operation": "merge",
                "input": dataset,
                "key": list(key),
                "left_key": list(key),
                "right_key": using,
                "expected": assembly.MANY_TO_ONE,
                "level": "",
                "fixes": [],
                "reason": ("a person put it back into the plan in the prep "
                           "chat, on the key " + " ".join(key)),
            }
            if using != list(key):
                step["link"] = {"left_key": list(key), "right_key": using,
                                "evidence": "a person set this key in the "
                                            "prep chat"}
            steps.append(step)
            _renumber(steps)
            return (f"{dataset} goes back into the plan as step "
                    f"{len(steps)}, joined on {assembly.key_cell(step)}"), ""
        return "", ("action must be one of " + ", ".join(ACTIONS) + ".")

    def set_assembly_step(self, action: str = "", dataset: str = "",
                          key=None, position=None, confirm=input,
                          using_key=None) -> str:
        """Change the plan, after the change is measured and confirmed.

        The change is applied to a copy, the copy is run locally with the
        same code the assembly step uses, and a change that makes any
        join m:m is refused before anybody is asked about it. What the
        person sees in the panel is the measured consequence, not a
        prediction.

        ``key`` names the master's key columns. ``using_key`` names the
        using file's, when they carry other names there; the two pair by
        position. Both follow the join-key rule.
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
        using = [str(c) for c in (using_key or [])]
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
        if using and len(using) != len(columns):
            return ("key and using_key must name the same number of columns: "
                    "the master's columns in key, the using file's in "
                    "using_key, in the same order.")
        appends = action == "set_key" and any(
            step.get("input") == dataset and step.get("operation") == "append"
            for step in plan_of(result).get("steps") or [])
        if appends and columns:
            # The key of an append becomes plan["append_key"], which
            # identifies the rows of the appended master. It is a primary
            # key, so the rule reads it as one, in the dataset's role. A
            # domain code may join a lookup, but it never identifies a
            # person.
            problem = self._check_columns(dataset, columns,
                                          key_columns.PRIMARY_KEY)
            if problem:
                return problem
        elif using and using != columns:
            problem = self._check_columns(dataset, using,
                                          key_columns.JOIN_KEY)
            if problem:
                return problem
            problem = self._check_master_side(result, columns)
            if problem:
                return problem
        elif columns:
            problem = self._check_columns(dataset, columns,
                                          key_columns.JOIN_KEY)
            if problem:
                return problem

        plan = plan_of(result)
        if not plan.get("master"):
            return ("the plan has no master, so there is no step to change. "
                    + (plan.get("reason") or ""))
        was = fingerprint(plan)
        changed, refusal = self._apply(plan, action, dataset, columns,
                                       position, using or None)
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
        problem = self._unique_side_problem(plan, action, dataset)
        if problem:
            return problem

        lines = [f"CHANGE THE ASSEMBLY PLAN of {result.get('survey') or ''}:",
                 f"  {changed}.", ""]
        for note in measured["changed_expectations"]:
            lines.append(f"  re-measured: {note}")
        if measured["changed_expectations"]:
            lines.append("")
        lines.append("  The plan after the change, measured on this laptop:")
        for step in plan["steps"]:
            lines.append(f"    {step['n']}. {step['operation']} "
                         f"{step['input']} on {assembly.key_cell(step)} "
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

    def _check_master_side(self, result: dict, columns: list[str],
                           purpose: str = key_columns.JOIN_KEY) -> str:
        """The refusal for master key columns, or "" when they may join.

        A master column may come from any dataset the plan already holds:
        the master, an appended slice or a merged file. The rule is read
        in the file that brings the column in, for ``purpose``.
        """
        plan = plan_of(result)
        holders = [plan.get("master") or ""] + [
            step["input"] for step in plan.get("steps") or []]
        for column in columns:
            source = next((name for name in holders if name and column
                           in dict(self.reader().columns(name))), "")
            if not source:
                return (f"no dataset of the plan holds a column named "
                        f"{column}, so the master cannot join on it.")
            problem = self._check_columns(source, [column], purpose)
            if problem:
                return problem
        return ""

    def _unique_side_problem(self, plan: dict, action: str,
                             dataset: str) -> str:
        """The refusal when a changed merge key identifies rows it may not.

        A merge the plan keeps is m:1, 1:1 or 1:m, so one side is unique on
        the key, and on that side the key is a primary key. The rule reads
        it there as a primary key, in that dataset's role: the using file
        of an m:1 or a 1:1 merge, and the running master of a 1:m merge.
        An industry code that joins a person file to an industry lookup
        passes, because it keys the lookup. The same code in a merge of
        two person files is refused, because it would identify a person.

        The check runs after the measured run, because the run decides
        which side is unique.
        """
        if action not in ("set_key", "restore"):
            return ""
        step = next((one for one in plan.get("steps") or []
                     if one.get("input") == dataset
                     and one.get("operation") == "merge"), None)
        if step is None:
            return ""
        left, right = assembly.step_keys(step)
        expected = step.get("expected")
        if expected in (assembly.MANY_TO_ONE, assembly.ONE_TO_ONE):
            side = dataset
            problem = self._check_columns(dataset, right,
                                          key_columns.PRIMARY_KEY)
        elif expected == assembly.ONE_TO_MANY:
            side = "the running master"
            problem = self._check_master_side(plan, left,
                                              key_columns.PRIMARY_KEY)
        else:
            return ""
        if not problem:
            return ""
        return (f"refused: the measured join is {expected}, so {side} is "
                "unique on the key, and the key identifies its rows. A "
                "column that identifies rows follows the primary-key rule. "
                + problem + "\n\nNothing changed.")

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
                + assembly.key_cell(step) + ": "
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

    # -- test in Stata ------------------------------------------------------

    def _stata_exe(self) -> str:
        return stata_exec.find_stata_exe()

    def _data_roots(self) -> list[Path]:
        """Every raw Data folder of this survey, set read-only for a run."""
        found = [self.root / "Data", *sorted(self.root.glob("*/Data"))]
        if self.stata_dir and Path(self.stata_dir).name == "Stata":
            found.append(Path(self.stata_dir).parent)
        roots: list[Path] = []
        for folder in found:
            if folder.is_dir() and folder.resolve() not in roots:
                roots.append(folder.resolve())
        return roots

    def _do_file_problem(self, text: str, plan: dict, survey: str) -> str:
        """Why assembly.do does not match the plan, or "" when it does.

        The do-file is written from the plan, so the plan gives its text
        back. Only the line with the date it was written may differ. The
        folder it reads the datasets from must be this survey's own
        Data/Stata folder, whatever path form the file uses for it.
        """
        folders = _do_file_folders(text)
        raw, out = folders.get("raw"), folders.get("out")
        if raw is None or out is None:
            return "it does not name the folders it reads and writes"
        expected = assembly.do_file_text(plan, Path(raw), Path(out), survey,
                                         stamp="-")
        if _without_stamp(text) != _without_stamp(expected):
            return "its text is not the text the plan gives"
        if not _same_folder(raw, self.stata_dir):
            return ("it reads the datasets from a folder that is not this "
                    "survey's Data/Stata folder")
        return ""

    def test_assembly_do(self, confirm=input) -> str:
        """Run assembly.do once in Stata and compare it with the Python run.

        The last step of prep, behind one typed yes. Stata runs exactly
        the assembly.do on disk, through the guard in stata_exec, with one
        change: the do-file's final save goes to a scratch dataset in the
        Work scratch folder, so the Python assembled dataset is never
        overwritten. The two datasets are then compared in Python. The
        answer holds counts and column names, never a data value.
        """
        if self.metadata_dir is None:
            return _NO_METADATA
        result, problem = self._load_report(assembly.JSON_NAME)
        if result is None:
            return (problem + " Run harmonization-prep first, so the "
                    "assembly plan exists, then write assembly.do and run "
                    "the plan.")
        plan = plan_of(result)
        if not plan.get("steps"):
            return ("the plan holds no step, so assembly.do assembles "
                    "nothing and there is nothing to test. "
                    + (plan.get("reason") or ""))
        do_path = self.metadata_dir / assembly.DO_NAME
        data_path = self.metadata_dir / assembly.DATA_NAME
        if not do_path.is_file():
            return (f"there is no {assembly.DO_NAME} yet. Write it first "
                    "with write_assembly_do, then ask again.")
        if not data_path.is_file():
            return (f"there is no assembled dataset from Python yet "
                    f"({assembly.DATA_NAME}), so there is nothing to compare "
                    "Stata's result with. Run the plan first with "
                    "run_assembly, then ask again.")
        fresh = self._freshness(result)
        survey = str(result.get("survey") or "")
        text = do_path.read_text(encoding="utf-8", errors="replace")
        why = ("it was written for an older plan"
               if not fresh["assembly_do_matches_the_plan"]
               else self._do_file_problem(text, plan, survey))
        if why:
            return (f"{assembly.DO_NAME} no longer matches the assembly plan: "
                    f"{why}. It was changed after write_assembly_do wrote "
                    "it, or the plan changed. Refresh it with "
                    "write_assembly_do, then ask again. Nothing ran.")
        if not fresh["assembled_dataset_matches_the_plan"]:
            return (f"the assembled dataset {assembly.DATA_NAME} was made "
                    "from an older plan, so a comparison would test the "
                    "wrong thing. Run the plan again with run_assembly, then "
                    "ask again. Nothing ran.")

        final_save = f'save "`out\'/{assembly.DATA_NAME}", replace'
        lines_of = text.split("\n")
        if lines_of.count(final_save) != 1:
            return (f"{assembly.DO_NAME} does not end with the one save the "
                    "plan writes, so its save cannot be sent to the scratch "
                    "folder. Refresh it with write_assembly_do. Nothing ran.")
        code = "\n".join(line for line in lines_of if line != final_save)
        flagged = stata_exec.lint(code)
        if flagged:
            listed = "\n".join(f"  line {f['line']}: {f['reason']}"
                               for f in flagged)
            return (f"the guard refuses {assembly.DO_NAME}, so nothing ran:\n"
                    + listed + "\nRefresh it with write_assembly_do.")
        exe = self._stata_exe()
        if not exe:
            return ("Stata was not found on this machine, so nothing ran and "
                    "nothing changed. Set STATA_EXE with "
                    "harmonization-readiness --configure, then ask again.")

        digest = hashlib.sha256(do_path.read_bytes()).hexdigest()
        scratch = stata_exec.scratch_folder(self.root)
        target = scratch / TEST_DTA_NAME
        lines = [
            f"TEST {assembly.DO_NAME} IN STATA for {survey or 'this survey'}:",
            f"  do-file: {do_path}",
            f"  sha256 : {digest}",
            f"  Stata runs this file in batch, with a time limit of "
            f"{STATA_TIME_LIMIT_MINUTES} minutes. On expiry Stata is stopped.",
            f"  One line changes: the final save to {assembly.DATA_NAME} goes "
            f"to {target} instead,",
            "  so the Python assembled dataset is not overwritten.",
            "  The raw Data folders are read-only for the run.",
            f"  The run writes one scratch dataset, {TEST_DTA_NAME}, under "
            "Work, with the staged copy of",
            "  the do-file and its log beside it in the same scratch folder. "
            "It writes nothing else.",
            "  Then Python compares the two datasets: the rows, the columns "
            "and the values of each shared column.",
            "  The answer holds counts and column names, never a value.",
        ]
        if not ui.gate_confirm(f"test {assembly.DO_NAME} in Stata", lines,
                               _eof_is_no(confirm)):
            self._record_decline(f"test {assembly.DO_NAME} in Stata")
            return ("the person at the keyboard did not confirm; Stata did "
                    "not run and nothing changed.")

        python_before = hashlib.sha256(data_path.read_bytes()).hexdigest()
        run = stata_exec.run_guarded(
            self.root, code + "\n", exe,
            timeout_seconds=STATA_TIME_LIMIT_MINUTES * 60,
            data_roots=self._data_roots(), result_dta=TEST_DTA_NAME)
        python_changed = (hashlib.sha256(data_path.read_bytes()).hexdigest()
                          != python_before)
        diff = run.get("inventory_diff") or {}
        window = run.get("data_readonly_window") or {}
        outside = sorted(set(diff.get("added", []))
                         | set(diff.get("removed", []))
                         | set(diff.get("changed", [])))
        details: dict[str, Any] = {
            "do_file": assembly.DO_NAME, "do_sha256": digest,
            "exit": run.get("exit"),
            "r_codes": run.get("r_codes") or None,
            "timed_out": True if run.get("timed_out") else None,
            "log": Path(run["log_path"]).name if run.get("log_path") else None,
            "changed_outside_work": outside,
            "readonly_applied": window.get("applied"),
            "readonly_paths": window.get("paths"),
        }
        tail: list[str] = []
        if outside:
            tail.append("CHANGED OUTSIDE WORK: " + ", ".join(outside))
        if python_changed:
            tail.append(f"WARNING: {assembly.DATA_NAME} changed during the "
                        "run. Run run_assembly again before you trust it.")

        stata_file = run.get("result_dta")
        if run.get("refused") or not stata_file:
            errors = _error_lines(run.get("log_path"))
            self._record("assembly_do_tested", outcome="failed",
                         verdict="stata_failed", **details)
            parts = [f"Stata did not finish {assembly.DO_NAME}, so there is "
                     "nothing to compare."]
            if run.get("refused"):
                parts.append("The guard refused the staged file.")
            if run.get("error"):
                parts.append(str(run["error"]))
            if run.get("timed_out"):
                parts.append(f"Stata ran past the time limit of "
                             f"{STATA_TIME_LIMIT_MINUTES} minutes and was "
                             "stopped.")
            parts.append(f"exit {run.get('exit')} (informational). Error "
                         "codes: " + (", ".join(f"r({c})" for c in
                                                (run.get("r_codes") or []))
                                      or "none in the log") + ".")
            if errors:
                parts.append("The log lines that name the error:")
                parts += [f"  {line}" for line in errors]
            parts.append(f"log: {run.get('log_path') or 'no log was written'}")
            return _capped("\n".join(parts + tail))

        compared = compare_datasets(Path(stata_file), data_path,
                                    final_key(plan))
        verdict = "match" if compared["match"] else "mismatch"
        self._record("assembly_do_tested", outcome="done", verdict=verdict,
                     rows_stata=compared["rows_stata"],
                     rows_python=compared["rows_python"],
                     columns_only_in_stata=compared["columns_only_in_stata"]
                     or None,
                     columns_only_in_python=compared["columns_only_in_python"]
                     or None,
                     columns_differ=compared["columns_differ"] or None,
                     scratch_dataset=TEST_DTA_NAME, **details)
        return _capped("\n".join(compare_sentences(compared, stata_file)
                                 + tail))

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
                                        str(args.get("column", "")),
                                        str(args.get("column_b") or ""))
        if name == "measure_link":
            return self.measure_link(str(args.get("file_a", "")),
                                     args.get("columns_a") or [],
                                     str(args.get("file_b", "")),
                                     args.get("columns_b") or [])
        # The gated verbs read the keyboard through ui.ask, the same door
        # the pack gate uses, so one place decides how a question is put.
        if name == "set_assembly_step":
            return self.set_assembly_step(str(args.get("action", "")),
                                          str(args.get("dataset") or ""),
                                          args.get("key"),
                                          args.get("position"),
                                          confirm=ui.ask,
                                          using_key=args.get("using_key"))
        if name == "run_assembly":
            return self.run_assembly(confirm=ui.ask)
        if name == "write_assembly_do":
            return self.write_assembly_do(confirm=ui.ask)
        if name == "test_assembly_do":
            return self.test_assembly_do(confirm=ui.ask)
        return f"unknown tool: {name}"


# ---------------------------------------------------------------------------
# the Stata test, in pieces a test can call alone
# ---------------------------------------------------------------------------


def _eof_is_no(confirm):
    """A run with no keyboard is a no, and a no is a decision the log keeps."""
    def ask(prompt: str) -> str:
        try:
            return confirm(prompt)
        except EOFError:
            return ""
    return ask


def _do_file_folders(text: str) -> dict[str, str]:
    """The raw and out folders the do-file names in its two local lines."""
    found: dict[str, str] = {}
    for line in text.splitlines():
        match = re.fullmatch(r'local (raw|out) "(.*)"', line.strip())
        if match and match.group(1) not in found:
            found[match.group(1)] = match.group(2)
    return found


# The one line of assembly.do that changes on every write. It must match in
# full: a looser rule would let a line such as "* Written by ... ///" hide
# the next command from the check that the do-file still matches the plan.
# The reference copy the check renders uses the placeholder stamp "-".
_STAMP_LINE = re.compile(
    r"\* Written by harmonization-prep on "
    r"(?:\d{4}-\d{2}-\d{2} \d{2}:\d{2}|-)\.")


def _without_stamp(text: str) -> list[str]:
    """The do-file's lines without the one that says when it was written.

    Only the first line that matches _STAMP_LINE in full is left out. Every
    other line, a second stamp included, stays in the comparison.
    """
    kept: list[str] = []
    dropped = False
    for line in text.strip().splitlines():
        line = line.rstrip()
        if not dropped and _STAMP_LINE.fullmatch(line):
            dropped = True
            continue
        kept.append(line)
    return kept


def _same_folder(one, two) -> bool:
    """Whether two path forms name one folder, a drive alias included."""
    if not one or not two:
        return False
    try:
        return os.path.samefile(str(one), str(two))
    except OSError:
        return Path(str(one)).resolve() == Path(str(two)).resolve()


def final_key(plan: dict) -> list[str]:
    """The columns that identify a row of the assembled dataset.

    The key of the running master grows with every 1:m step, so the key
    of the assembled dataset is every key column the plan names, in the
    order the plan first names it.
    """
    key: list[str] = []
    for column in [*(plan.get("master_key") or []),
                   *(plan.get("append_key") or []),
                   *[c for step in plan.get("steps") or []
                     for c in step.get("key") or []]]:
        if column not in key:
            key.append(str(column))
    return key


def _is_message_line(line: str) -> bool:
    """Whether a log line reads as a Stata message and not as data.

    A listing or a table can end right above an error code. Its rows start
    with a row number and a full stop, with the command prompt, a table
    border or a continuation mark, or hold a column bar. Such a line can
    carry respondent values, so it never leaves the log.
    """
    text = line.strip()
    if not text or "|" in text:
        return False
    if text[0] in ".>+-":
        return False
    return re.match(r"\d+\.", text) is None


def _error_lines(log_path) -> list[str]:
    """The log lines that name an error: each r(NNN); and the line above it.

    Stata writes its error message on the line above the code. Only these
    lines leave the log, so a listing of data in the log never reaches the
    answer.
    """
    if not log_path:
        return []
    try:
        text = Path(log_path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    lines = [line.rstrip() for line in text.splitlines()]
    picked: list[str] = []
    for number, line in enumerate(lines):
        stripped = line.strip()
        if not re.fullmatch(r"r\(\d+\);", stripped):
            continue
        above = number - 1
        while above >= 0 and not lines[above].strip():
            above -= 1
        if above >= 0 and _is_message_line(lines[above]):
            picked.append(lines[above].strip()[:MAX_ERROR_LINE_CHARS])
        picked.append(stripped)
    return picked[:MAX_ERROR_LINES]


def _read_frame(path: Path):
    frame, _ = key_tools._read_dta(Path(path))
    return frame


def _comparable(one, two):
    """Both columns in one comparable form, and whether they are numbers.

    Two number columns stay numbers. Anything else becomes the text a
    merge compares, where a whole number reads "1001" and an empty
    string and a missing value are both "".
    """
    import pandas as pd  # noqa: PLC0415

    numeric = (pd.api.types.is_numeric_dtype(one)
               and pd.api.types.is_numeric_dtype(two)
               and not pd.api.types.is_bool_dtype(one)
               and not pd.api.types.is_bool_dtype(two))
    if numeric:
        return one.astype("float64"), two.astype("float64"), True

    def text(series):
        return key_tools._text_form(series).map(
            lambda value: "" if value is None else str(value)).astype(object)

    return text(one), text(two), False


def compare_frames(stata, python, key: list[str]) -> dict[str, Any]:
    """Compare Stata's dataset with the Python one. Counts and names only.

    The rows are sorted on the plan's final key first and then on every
    other shared column, so two datasets that hold the same rows in a
    different order still agree. Numbers agree within NUMBER_RTOL and
    NUMBER_ATOL, and a missing number agrees with a missing number.
    """
    import numpy as np  # noqa: PLC0415
    import pandas as pd  # noqa: PLC0415

    stata_columns = [str(c) for c in stata.columns]
    python_columns = [str(c) for c in python.columns]
    shared = [c for c in python_columns if c in stata_columns]
    out: dict[str, Any] = {
        "rows_stata": int(len(stata)),
        "rows_python": int(len(python)),
        "columns_stata": len(stata_columns),
        "columns_python": len(python_columns),
        "columns_only_in_stata": sorted(set(stata_columns) - set(shared)),
        "columns_only_in_python": sorted(set(python_columns) - set(shared)),
        "sorted_on": [c for c in key if c in shared],
        "values_compared": False,
        "columns_differ": {},
    }
    if len(stata) == len(python) and shared:
        left, right, numbers = {}, {}, {}
        for column in shared:
            left[column], right[column], numbers[column] = _comparable(
                stata[column].reset_index(drop=True),
                python[column].reset_index(drop=True))
        left = pd.DataFrame(left)
        right = pd.DataFrame(right)
        order = out["sorted_on"] + sorted(c for c in shared
                                          if c not in out["sorted_on"])
        left = left.sort_values(order, na_position="last",
                                kind="mergesort").reset_index(drop=True)
        right = right.sort_values(order, na_position="last",
                                  kind="mergesort").reset_index(drop=True)
        for column in shared:
            if numbers[column]:
                same = np.isclose(left[column].to_numpy(),
                                  right[column].to_numpy(),
                                  rtol=NUMBER_RTOL, atol=NUMBER_ATOL,
                                  equal_nan=True)
            else:
                same = (left[column] == right[column]).to_numpy()
            differ = int((~same).sum())
            if differ:
                out["columns_differ"][column] = differ
        out["values_compared"] = True
    out["match"] = bool(out["values_compared"]
                        and not out["columns_differ"]
                        and not out["columns_only_in_stata"]
                        and not out["columns_only_in_python"])
    return out


def compare_datasets(stata_path: Path, python_path: Path,
                     key: list[str]) -> dict[str, Any]:
    """compare_frames on the two files, each read by the profiler's reader."""
    return compare_frames(_read_frame(stata_path), _read_frame(python_path),
                          key)


def compare_sentences(compared: dict, stata_file) -> list[str]:
    """The answer the agent reads. Counts and column names, never a value."""
    key = " ".join(compared["sorted_on"]) or "every shared column"
    if compared["match"]:
        return [f"match: Stata ran {assembly.DO_NAME} and its dataset agrees "
                f"with the Python assembled dataset: "
                f"{compared['rows_python']} row(s) and "
                f"{compared['columns_python']} column(s), and every column "
                f"holds the same values after both are sorted on {key}.",
                f"Stata's dataset: {stata_file}"]
    lines = [f"mismatch: Stata ran {assembly.DO_NAME}, and its dataset does "
             "not agree with the Python assembled dataset.",
             f"  rows: Stata {compared['rows_stata']}, Python "
             f"{compared['rows_python']}.",
             f"  columns: Stata {compared['columns_stata']}, Python "
             f"{compared['columns_python']}."]
    if compared["columns_only_in_stata"]:
        lines.append("  columns only in Stata: "
                     + ", ".join(compared["columns_only_in_stata"]) + ".")
    if compared["columns_only_in_python"]:
        lines.append("  columns only in Python: "
                     + ", ".join(compared["columns_only_in_python"]) + ".")
    if not compared["values_compared"]:
        lines.append("  The values were not compared, because the row "
                     "counts differ.")
    elif compared["columns_differ"]:
        lines.append(f"  columns whose values differ after both are sorted "
                     f"on {key}, with the number of rows that differ:")
        lines += [f"    {name}: {count} row(s)"
                  for name, count in compared["columns_differ"].items()]
    else:
        lines.append("  Every shared column holds the same values.")
    lines.append(f"Stata's dataset: {stata_file}")
    return lines


# ---------------------------------------------------------------------------
# the schemas
# ---------------------------------------------------------------------------

# The names this module adds to a chat. readiness_chat refuses every one
# of them in the readiness stage and answers with the pointer to prep.
TOOL_NAMES = ("read_classification", "read_assembly_plan",
              "describe_datasets", "measure_key", "explain_duplicates",
              "compare_columns", "measure_link", "set_assembly_step",
              "run_assembly", "write_assembly_do", "test_assembly_do")

# The four that stop and wait for a typed yes at the keyboard.
GATED_NAMES = ("set_assembly_step", "run_assembly", "write_assembly_do",
               "test_assembly_do")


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
                "Compare one join column across two datasets, under one "
                "name, or under column in file_a and column_b in file_b: "
                "the type on each side, whether one side is text and the "
                "other a number, whether one side keeps leading zeros, and "
                "how many distinct values the two sides share. Counts only, "
                "never a value. Free and local."),
            "input_schema": {
                "type": "object",
                "properties": {
                    "file_a": {"type": "string"},
                    "file_b": {"type": "string"},
                    "column": {"type": "string",
                               "description": "the column in file_a"},
                    "column_b": {"type": "string",
                                 "description": "the column in file_b, when "
                                                "it carries another name"},
                },
                "required": ["file_a", "file_b", "column"],
            },
        },
        {
            "name": "measure_link",
            "description": (
                "Measure one candidate join between two datasets, where the "
                "key may carry other names on each side: columns_a in "
                "file_a pair with columns_b in file_b by position. Returns "
                "the rows and distinct combinations of each side, whether "
                "each side is unique, the rows with a missing key value, "
                "the combinations the two sides share, the matched and "
                "unmatched rows of each side, the columns whose types or "
                "leading zeros differ, and the cardinality: 1:1, m:1, 1:m "
                "or m:m. The plan never makes an m:m join. Counts only, "
                "never a value. Free and local."),
            "input_schema": {
                "type": "object",
                "properties": {
                    "file_a": {"type": "string"},
                    "columns_a": {"type": "array",
                                  "items": {"type": "string"}},
                    "file_b": {"type": "string"},
                    "columns_b": {"type": "array",
                                  "items": {"type": "string"},
                                  "description": "the same number of "
                                                 "columns as columns_a"},
                },
                "required": ["file_a", "columns_a", "file_b", "columns_b"],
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
                                           "restore: the master's columns"},
                    "using_key": {"type": "array",
                                  "items": {"type": "string"},
                                  "description": "the using file's key "
                                                 "columns, when they carry "
                                                 "other names than key; "
                                                 "they pair with key by "
                                                 "position"},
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
        {
            "name": "test_assembly_do",
            "description": (
                "The only Stata in this chat, and the last step. Run "
                "assembly.do once in Stata and compare Stata's dataset with "
                "the Python assembled dataset: the rows, the columns, and "
                "the values of each shared column after both are sorted on "
                "the plan's final key. It needs the plan, an assembly.do "
                "that matches it and the dataset run_assembly saved, and it "
                "says what to run first when one is missing. The person at "
                "the keyboard must type yes. The answer is 'match', or the "
                "columns that differ with how many rows differ, or Stata's "
                "error code and the log lines that name the error. Never a "
                "value. Use only when the user asked to test the do-file."),
            "input_schema": {"type": "object", "properties": {},
                             "required": []},
        },
    ]
