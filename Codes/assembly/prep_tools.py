"""The tools the harmonization-prep chat has and the readiness chat does not.

The readiness chat answers one question: can this survey be harmonized.
The prep chat answers the next one: how do the datasets go together. It
reads the two tables the prep run wrote, it measures a key, it changes
the assembly plan, it writes assembly.do, and it runs assembly.do in
Stata.

Python plans and Stata merges. No tool here appends, merges or saves a
dataset in Python. The owner wants the Stata code tested in Stata.

The tools split in three.

READ AND MEASURE. Free, local and silent. ``read_classification`` and
``read_assembly_plan`` read the two tables. ``describe_datasets`` says
what columns each dataset holds and what one of its rows is.
``measure_key``, ``explain_duplicates``, ``compare_columns`` and
``measure_link`` are the counting tools of ``key_tools``, behind the
allowed-column rule of ``key_columns``. They read the key agent's
identification universe from the plan's key records, and each answer
names the flagged columns. No data value is ever returned by any of
them. Every counting tool reads each dataset after its duplicate rules,
which is what Stata merges (``duplicate_agent.ResolvedReader``).
``read_duplicate_rules`` reads the rules of each dataset and what the
duplicate step found.

CHANGE AND WRITE. Each one prints the exact change and waits for the
person at the keyboard to type yes. ``set_assembly_step`` changes a key,
changes the order, drops a dataset from the plan, which marks it X, or
sets the join of a U dataset that has none: the master's columns in key
and the dataset's columns in using_key. The join is measured first, and
the plan is complete when every U dataset has one. It also puts back a
dataset the classification marked X, not relevant to GLD, and the
classification then shows it as U.
``set_merge_keep`` sets what one merge keeps: _merge == 3 alone, or with
the rows of one side or both. ``set_duplicate_rules`` changes the
duplicate rules of one dataset: the code applies them in memory and
accepts them only when no duplicate of the resolved key remains, as the
duplicate step does, then measures the plan again. ``write_assembly_do``
writes or refreshes assembly.do. Each panel, and the panel of ``run_assembly_do``, lists the
flagged key columns of the steps it approves, with the flag and the
model's reason, so a flagged column in an accepted key is never hidden
from the person.

RUN IN STATA. ``run_assembly_do`` is the one place Stata runs. It does
not run an incomplete plan: a U dataset with no join stops it before it
asks. Behind one typed yes it runs assembly.do through the guard in
``stata_exec``, reads
the log, and answers with the _merge counts of each merge, the rows
after each step, and whether the run succeeded. When every merge has a
keep rule, Stata saves the assembled dataset in the survey's durable
Work folder. The answer holds counts, codes and paths, never a value.

Every change is measured BEFORE it is proposed, with counts only.
``set_assembly_step`` walks the changed plan with
``assembly.measure_plan`` and refuses a change that makes any join m:m.
An m:m join pairs every row of one side with every row of the other and
invents rows that neither file holds, so it is refused and not asked
about.

The master is not a tool. The classification step chooses it by a fixed
rule, and this chat cannot change it.

The plan on disk, the do-file and each Stata run carry the fingerprint
of the plan they were made from. A change to the plan gives the plan a
new fingerprint, and the plan then says the do-file and the Stata counts
are stale until ``write_assembly_do`` and ``run_assembly_do`` refresh
them.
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
import duplicate_agent  # noqa: E402
import household_guard  # noqa: E402
import key_agent  # noqa: E402
import key_columns  # noqa: E402
import key_tools  # noqa: E402
import link_evidence  # noqa: E402
import runlog  # noqa: E402
import stata_exec  # noqa: E402
import stata_run  # noqa: E402
import prep_paths  # noqa: E402
import template_locals  # noqa: E402
import ui  # noqa: E402
from short_paths import display_path_text, durable_text, resolved  # noqa: E402
from survey_paths import find_stata_dir, survey_folder_of  # noqa: E402

# How much of one answer may reach the model. A survey with 800 columns
# would otherwise fill a turn with column names.
MAX_COLUMNS_SHOWN = 200
MAX_ANSWER_CHARS = 40_000

# What set_assembly_step may do.
ACTIONS = ("set_key", "set_order", "drop", "restore")

# The time limit of one Stata run. On expiry the guard stops Stata.
STATA_TIME_LIMIT_MINUTES = stata_run.TIME_LIMIT_MINUTES

# What an answer adds when a column it names carries a flag.
FLAG_NOTE = ("A flag never stops a column. When a key of the plan keeps a "
             "flagged column, the person reads the flag with the reason "
             "before every typed yes. Say why the key needs the column.")

_NO_METADATA = ("no prep folder was given to this chat, so the "
                "assembly plan cannot be read or changed. Start the chat "
                "with --prep pointing at the survey's "
                "Work/harmonization-prep folder.")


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
  A dataset marked X is not relevant to GLD: the classification's model
  found that no GLD variable can come from it and no merge needs it, and
  its note gives the reason. An X dataset got no key search and is not
  merged. restore in set_assembly_step puts it back as a merge step after
  a typed yes, and the classification then shows it as U. Measure its key
  with measure_key first.
- The assembly plan (read_assembly_plan) is the ordered list of steps that
  turns the separate files into one dataset. An append adds the rows of a
  period slice of the master's own module. A merge joins a U dataset on
  its JOIN: the master's columns = the dataset's columns, which the key
  agent's model submitted and the code measured with counts. Each step
  names its key, its join with the model's reason, and what it expects
  to do to the row count: 1:1, m:1, 1:m, or rows add. Every U dataset
  must join the master. A U dataset with no join, or with a join that
  does not fit the running master, is in no_join with the measured
  reason, and the plan is INCOMPLETE: Stata does not run it. Set its
  join: measure it with measure_link, then give it with set_assembly_step
  restore, key for the master's columns and using_key for the dataset's
  columns. A dataset the classification marked X is in not_relevant with
  the model's reason; it was never planned. drop takes a dataset out of
  the plan and marks it X, with the person's decision as the reason.

THE KEY RULE. The code states it, and the key agent read the same rule:

""" + key_columns.describe_rule(prep_chat=True) + """

A refused column comes back with the reason and this rule, so read the
refusal instead of guessing again. measure_key, explain_duplicates,
compare_columns and measure_link name each flagged column in
flagged_columns. A flag is advice: say it to the person, and never
treat it as a refusal.

A PRIMARY KEY AND A JOIN KEY ARE TWO THINGS. A primary key identifies the
rows of one dataset. A join key connects two datasets and may repeat on
the master's side. An industry, occupation or education code rarely
identifies a person, so in the primary key of a survey file it carries
flag (b). It may key a lookup table of its kind and join a survey file to
that lookup with no flag. measure_key and explain_duplicates read the
flags of a primary key, in the dataset's role from the classification.
compare_columns and measure_link read the flags of a join key.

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
measure_key, explain_duplicates, compare_columns, measure_link,
describe_dataset and value_shapes are free, local and silent: they return
counts, column types, labels, shapes and yes/no answers, and never a data
value. They ask the person nothing, so use them as often as the question
needs. preview_rows sends the first rows of a dataset with actual values;
use it when the person wants a sneak peek at real rows. tabulate_column,
profile_dataset, variable_profile and compare_datasets send values, and
read_document and search_document send the rows of a .csv, .tsv or .txt
dataset. read_document also sends the rows of an .asc dataset, and
inspect_file sends the first bytes of a text file outside a Data folder.
Use them on a dataset only when the question needs a value.
read_pipeline_file shows how a step works. Say what you measured.
Do not describe what the data says, do not guess a row count, and do not
propose a key you have not measured on both sides of the join. When a
person asks why a key leaves duplicates, or before you propose a deeper
key, call explain_duplicates: it counts the rows that repeat another row
whole, the rows that share the key only because a key column is missing,
and which column of the key agent's identification universe would split
the rest.

A NEW NUMBER OF THE DATA. When no tool above answers a question about the
data, run_calculation runs a short Python calculation on one dataset as it
is on disk, before the duplicate rules, and sends what the code prints.
Code that only reads asks nothing. Measure keys, duplicates and joins with
the key tools, because they apply the key rule.

THE DUPLICATE RULES. When no key of a dataset is unique, the key record
keeps the best key the key agent measured, and the uniqueness table shows
it FLAGGED. The duplicate step then reads the nature of the duplicates
and sets rules that run in Stata before the dataset is used: drop_exact,
add_to_key, keep_most_complete and add_sequence (dup_seq). read_duplicate_rules
shows them. Every counting tool of this chat reads each dataset after its
rules, which is what Stata merges. set_duplicate_rules changes the rules
of one dataset behind a typed yes, measured the same way.

WHAT M:M MEANS. A join where neither side identifies the shared columns
pairs every row of one side with every row of the other and invents rows
that neither file holds. set_assembly_step measures the changed plan
first and refuses such a change. That refusal is not negotiable; find a
deeper key instead.

EVERY APPEND RUNS ON ONE KEY. The plan stores the key after the appends
once, and every later merge is judged against it. Setting the key of
one append step therefore sets it for every append step and for the plan.
Say that before you propose such a change.

YOU HAVE NO FREE-FORM STATA. Never write Stata code to describe,
codebook, tabulate, check duplicates or try a merge. The Python tools
above measure all of that and ask nothing. Stata runs in one place only:
run_assembly_do.

PYTHON PLANS AND STATA MERGES. No tool of this chat appends, merges or
saves a dataset in Python. assembly.do holds every append and merge, and
Stata runs it. Stata saves the assembled dataset in the survey's durable
Work/harmonization-prep/assembly folder, and only Stata writes it.

ASSEMBLY.DO FOLLOWS THE GLD TEMPLATE. It opens with the template's section
1.1 and section 1.2, with the template's locals (server, country, year,
survey, vermast, veralt, level_1, level_2_mast, level_2_harm,
path_in_stata, path_in_other, path_output, out_file) and this survey's
real folders as values. Section 1.3 adds path_prep, the survey's
Work/harmonization-prep folder, then the steps. Every raw file is read as
"`path_in_stata'/<file>.dta", and the save goes to "`path_prep'/assembly".
A harmonizer can paste section 1.3 into a template do-file unchanged.
Every prep output is in Work/harmonization-prep; the readiness reports
stay in Work/harmonization-readiness.

YOU NEVER RUN ANYTHING THE PERSON DID NOT ASK FOR. set_assembly_step,
set_merge_keep, write_assembly_do and run_assembly_do each print the
exact change or run and wait for a typed yes at the keyboard. Propose
first, act when told. A typed no changes nothing on disk. Each of those
panels lists every flagged key column of the steps involved, with its
flag and the model's reason, so the person reads the flags before the
yes.

AFTER A CHANGE the do-file and the Stata counts are stale until they are
refreshed. read_assembly_plan says so. Offer write_assembly_do, then
run_assembly_do; do not call them on your own.

THE STATA RUN. run_assembly_do runs assembly.do once in Stata and reads
the log. It answers whether the run succeeded, with the error code and
Stata's own error line when it did not; for each merge, the rows with
_merge == 1, _merge == 2 and _merge == 3 and the rows after it; and for
each append, the rows it added. A 1:1 or m:1 merge whose key is not
unique stops Stata with r(459), and the answer names the step and the
file: the merge is not appropriate, so measure a better key. The answer
also says where Stata's counts differ from what the plan expected.

THE KEEP RULE. After each merge the person decides which rows stay: 3
keeps the matched rows only, 1 3 keeps every row of the master, 2 3
keeps every row of the using file, and 1 2 3 keeps them all. Show the
three counts from run_assembly_do and a suggestion, and let the person
choose. An m:1 join to a lookup usually keeps 1 3: every survey row
stays, and the lookup rows with no survey row go. Never set a keep rule
the person did not type; set_merge_keep asks for a typed yes and writes
the rule into assembly.do. When every merge has a keep rule,
run_assembly_do saves the assembled dataset; before that it is a check
run that saves nothing. It never returns a value.

THE COUNTS BEHIND A RULE. A keep rule that drops rows changes the counts
of every later merge. Ask about the merges in order, and run
run_assembly_do again after a rule that drops rows, so the next question
shows counts that hold. A rule typed from counts that an earlier rule can
change waits: run_assembly_do then runs a check run with every rule
applied and saves nothing. When its answer says CHANGED for a step, show
the person the new counts and ask again what to keep."""


# ---------------------------------------------------------------------------
# the plan on disk
# ---------------------------------------------------------------------------

# The fields of the report that make up the plan. assembly.run copies
# them out of build_plan's answer, and do_file_text and measure_plan
# read them back under these names.
PLAN_FIELDS = ("master", "master_key", "append_key", "steps", "left_out",
               "reason", "shared_period_column", "period_order_read",
               "not_relevant", "no_join", "duplicate_rules")


def plan_of(result: dict) -> dict:
    """The plan fields of one assembly report, as build_plan returns them."""
    plan = {name: result.get(name) for name in PLAN_FIELDS}
    plan["steps"] = list(plan.get("steps") or [])
    plan["left_out"] = list(plan.get("left_out") or [])
    plan["not_relevant"] = list(plan.get("not_relevant") or [])
    plan["no_join"] = list(plan.get("no_join") or [])
    # An empty list adds nothing to the fingerprint, so a plan with no
    # duplicate rule keeps the fingerprint it had before the rules existed.
    plan["duplicate_rules"] = list(plan.get("duplicate_rules") or [])
    plan["master_key"] = list(plan.get("master_key") or [])
    plan["append_key"] = list(plan.get("append_key") or [])
    return json.loads(json.dumps(plan, default=str))


def fingerprint(plan: dict) -> str:
    """One checksum over everything that decides what the plan does.

    The same checksum as ``assembly.plan_fingerprint``, which the prep
    run itself stamps on each Stata run.
    """
    return assembly.plan_fingerprint(plan)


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
        except Exception:  # noqa: BLE001 - a file Stata will report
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
                 stata_dir: Path | None = None, reader=None, *,
                 prep_dir: Path | None = None) -> None:
        """``prep_dir`` is the folder of the prep reports, the survey's
        Work/harmonization-prep, or a drive alias of it. ``metadata_dir``
        is its old name and means the same folder; the tools read no
        readiness report."""
        self.root = Path(survey_root).resolve()
        if not self.root.is_dir():
            raise NotADirectoryError(f"not a folder: {self.root}")
        folder = prep_dir if prep_dir is not None else metadata_dir
        self.prep_dir = Path(folder).absolute() if folder else None
        # The raw folder in the resolved spelling, like the survey folder,
        # so assembly.do's path_in_stata and the guard's check agree.
        self.stata_dir = resolved(stata_dir) if stata_dir \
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

    def key_records(self) -> dict[str, dict]:
        """The key records of the assembly plan on disk, by dataset.

        Read again only when the file changes. Each record carries the
        model's identification universe, its test plan, its path and the
        flags of its key with the model's reasons. {} when there is no
        plan.
        """
        path = self._path(assembly.JSON_NAME)
        try:
            stamp = path.stat().st_mtime_ns if path else None
        except OSError:
            stamp = None
        cached = getattr(self, "_keys_cache", None)
        if cached is not None and cached[0] == stamp:
            return cached[1]
        blob, _ = self._load_report(assembly.JSON_NAME)
        records = {str(record.get("dataset")): record
                   for record in (blob or {}).get("keys") or []
                   if isinstance(record, dict)}
        self._keys_cache = (stamp, records)
        return records

    def universe_rows(self, dataset: str) -> dict[str, dict] | None:
        """The universe of one dataset's key record, by variable.

        None when the plan holds no key record with a universe for the
        dataset. An empty universe gives {}.
        """
        record = self.key_records().get(dataset)
        if not record or not isinstance(record.get("universe"), list):
            return None
        return {str(row.get("variable")): row
                for row in record["universe"] if isinstance(row, dict)}

    def decide(self, dataset: str, column: str,
               purpose: str = key_columns.PRIMARY_KEY):
        """The key rule for one column, as the key step applies it.

        The role comes from the key agent's universe, when the column is
        in it, so the flags read what the key step read. The role never
        changes whether a block stops the column.
        """
        row = (self.universe_rows(dataset) or {}).get(column) or {}
        return key_tools.decide_column(self.reader(), dataset, column,
                                       purpose, self.role(dataset),
                                       self.documented().get(column),
                                       role=str(row.get("role") or ""))

    def flagged(self, dataset: str, columns,
                purposes=(key_columns.PRIMARY_KEY,)) -> list[dict]:
        """The flagged columns among ``columns``, as the answers name them.

        ``[{"column", "flags": [reason, ...]}]``, with the key agent's
        reason when the dataset's key keeps the column
        (``key_agent_reason``). The flags of every purpose in
        ``purposes``, each once. A column the dataset does not hold is
        left out. Names and the model's words only.
        """
        present = {name for name, _ in self.reader().columns(dataset)}
        kept = {str(row.get("column")): row for row in
                (self.key_records().get(dataset) or {}).get("flags") or []}
        out = []
        for column in columns:
            if column not in present:
                continue
            reasons: list[str] = []
            for purpose in purposes:
                for flag in self.decide(dataset, column, purpose).flags:
                    if flag.reason not in reasons:
                        reasons.append(flag.reason)
            if not reasons:
                continue
            entry: dict[str, Any] = {"column": column, "flags": reasons}
            said = str((kept.get(column) or {}).get("model_reason") or "")
            if said:
                entry["key_agent_reason"] = said
            out.append(entry)
        return out

    def base_reader(self):
        """The reader of the raw files, as they sit in Data/Stata."""
        if self._reader is None:
            if not self.stata_dir or not Path(self.stata_dir).is_dir():
                raise FileNotFoundError(
                    "this survey has no Data/Stata folder with datasets in "
                    "it, so nothing can be measured.")
            self._reader = key_tools.DatasetReader(self.stata_dir)
        return self._reader

    def duplicate_entries(self) -> dict[str, dict]:
        """{dataset: its duplicate rules}, from the plan on disk."""
        path = self._path(assembly.JSON_NAME)
        try:
            stamp = path.stat().st_mtime_ns if path else None
        except OSError:
            stamp = None
        cached = getattr(self, "_rules_cache", None)
        if cached is not None and cached[0] == stamp:
            return cached[1]
        blob, _ = (self._load_report(assembly.JSON_NAME) if path
                   else (None, ""))
        entries = {str(entry.get("dataset")): entry
                   for entry in (blob or {}).get("duplicate_rules") or []
                   if isinstance(entry, dict)}
        self._rules_cache = (stamp, entries)
        return entries

    def reader(self):
        """The reader every counting tool uses: each dataset after its
        duplicate rules, as Stata merges it. A plan with no rule reads the
        raw files."""
        base = self.base_reader()
        entries = self.duplicate_entries()
        if not entries:
            return base
        here = json.dumps(entries, sort_keys=True, default=str)
        cached = getattr(self, "_resolved_cache", None)
        if cached is None or cached[0] != here:
            cached = (here, duplicate_agent.ResolvedReader(base, entries))
            self._resolved_cache = cached
        return cached[1]

    def datasets(self) -> list[str]:
        return self.reader().names()

    def _survey_id(self) -> str:
        match = re.match(r"([A-Za-z]{3}_\d{4}_[A-Za-z0-9-]+)_V\d+",
                         self.root.name)
        return match.group(1) if match else self.root.name

    def _run_log(self):
        """The prep log, in the prep folder, where an assembly change belongs."""
        if self.prep_dir is None:
            return None
        if self._log is None:
            try:
                self._log = runlog.RunLog(self.prep_dir, "prep",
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
        if self.prep_dir is None:
            return None
        return self.prep_dir / name

    def durable_prep_dir(self) -> Path:
        """The survey's durable Work/harmonization-prep folder.

        The folder the tools were given when it carries that name, or else
        the one found from the survey folder.
        """
        if (self.prep_dir is not None
                and self.prep_dir.name == prep_paths.PREP_DIRNAME):
            return self.prep_dir
        return prep_paths.prep_folder(survey_folder_of(self.root))

    def shown(self, value) -> str:
        """``value`` as a person reads it: every path under the prep folder
        names the durable folder, never a drive alias of it.

        The prep folder is mapped only when it IS the durable folder under
        another name. A folder elsewhere keeps its own name.
        """
        text = durable_text(value)
        if self.prep_dir is None:
            return text
        durable = self.durable_prep_dir()
        if (str(self.prep_dir) != str(durable)
                and prep_paths.same_folder(self.prep_dir, durable)):
            text = display_path_text(text, self.prep_dir, durable)
        return text

    def _load_report(self, name: str) -> tuple[dict | None, str]:
        path = self._path(name)
        if path is None:
            old_place = prep_paths.old_place_sentence(self.durable_prep_dir())
            return None, (f"{name} is not in the prep folder. {old_place}"
                          if old_place else _NO_METADATA)
        if not path.is_file():
            old_place = prep_paths.old_place_sentence(self.durable_prep_dir(),
                                                      self.prep_dir)
            if old_place:
                return None, f"{name} is not in the prep folder. {old_place}"
            return None, (f"{name} is not in the prep folder. The step "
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
            "not_relevant_to_gld": [
                {"dataset": gone.get("dataset"), "position": dc.NOT_RELEVANT,
                 "reason": gone.get("reason")}
                for gone in blob.get("not_relevant") or []],
            "review_reason": blob.get("review_reason") or "",
            "the_master_rule_is_fixed": (
                "the code chooses the master from the classification, among "
                "the datasets relevant to GLD. This chat cannot change it. "
                "An X dataset is not relevant to GLD; restore in "
                "set_assembly_step puts one back, and it becomes U."),
        }
        return _capped(f'<report name="{dc.JSON_NAME}">\n'
                       + json.dumps(out, indent=2, default=str)
                       + "\n</report>")

    def _stamp(self, result: dict, plan: dict, *, was: str = "",
               do_file: bool = False) -> dict:
        """The fingerprint block, kept true after one write.

        A report with no block was written by the prep run itself, which
        wrote the plan and the do-file in one go, so the two agreed at
        that moment. ``was`` is the fingerprint of the plan as it was
        before this call changed it, which is what the do-file was built
        from. Each Stata run carries the fingerprint of its own plan in
        its record, so it needs no field here.
        """
        stamp = dict(result.get("prep_chat") or {})
        if "plan_fingerprint" not in stamp:
            stamp.setdefault("do_file_fingerprint", was or fingerprint(plan))
        now = fingerprint(plan)
        stamp["plan_fingerprint"] = now
        if do_file:
            stamp["do_file_fingerprint"] = now
        return stamp

    def save_path(self) -> Path:
        """Where Stata saves the assembled dataset: the durable Work folder."""
        return stata_run.durable_save_dir(self.root) / assembly.DATA_NAME

    def _freshness(self, result: dict) -> dict:
        """Whether the do-file, the Stata counts and the dataset match the plan."""
        now = fingerprint(plan_of(result))
        stamp = self._stamp(result, plan_of(result))
        do_path = self._path(assembly.DO_NAME)
        stata = result.get("stata") or {}
        last = stata.get("final_run") or stata.get("check_run") or {}
        final = stata.get("final_run") or {}
        saved = Path(str(result.get("saved") or self.save_path()))
        return {
            "plan_fingerprint": now,
            "assembly_do_on_disk": bool(do_path and do_path.is_file()),
            "assembly_do_matches_the_plan":
                bool(do_path and do_path.is_file()
                     and stamp.get("do_file_fingerprint") == now),
            "stata_counts_match_the_plan":
                bool(last and last.get("plan_fingerprint") == now),
            "assembled_dataset": str(saved),
            "assembled_dataset_on_disk": saved.is_file(),
            "assembled_dataset_matches_the_plan":
                bool(saved.is_file() and final.get("ok")
                     and final.get("plan_fingerprint") == now),
        }

    def read_assembly_plan(self) -> str:
        """The ordered steps, what each one expects, and what Stata counted."""
        blob, problem = self._load_report(assembly.JSON_NAME)
        if blob is None:
            return problem
        plan = plan_of(blob)
        stata = blob.get("stata") or {}
        last = stata.get("final_run") or stata.get("check_run")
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
                 "expected_merge_counts": step.get("expected_counts"),
                 "keep": (assembly.keep_text(assembly.step_keep(step))
                          if assembly.step_keep(step) else
                          ("not set" if step.get("operation") == "merge"
                           else None)),
                 "keep_typed_from_counts": step.get("keep_counts"),
                 "stata_counts": {
                     name: value for name, value in
                     assembly.run_counts(last, step.get("n")).items()
                     if name != "n"} or None,
                 "level": step.get("level"),
                 "reason": step.get("reason"),
                 "join": ({name: (step.get("join") or {}).get(name)
                           for name in ("from_dataset", "master_columns",
                                        "columns", "cardinality", "reason",
                                        "measured")}
                          if step.get("join") else None),
                 "key_columns_stata_fixes":
                     [fix.get("column") for fix in step.get("fixes") or []]}
                for step in blob.get("steps") or []],
            "incomplete": bool(blob.get("no_join")),
            "no_join": [
                {"dataset": gone.get("dataset"),
                 "status": gone.get("status"),
                 "reason": gone.get("reason"),
                 "said": assembly.no_join_sentence(gone)}
                for gone in blob.get("no_join") or []],
            "left_out": blob.get("left_out") or [],
            "not_relevant": [
                {"dataset": gone.get("dataset"),
                 "position": dc.NOT_RELEVANT,
                 "reason": gone.get("reason"),
                 "said": assembly.not_relevant_sentence(gone)}
                for gone in blob.get("not_relevant") or []],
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
            "stata": {
                "status": stata.get("status") or "not_run",
                "last_run": (None if not last else {
                    "kind": "final run" if last.get("saves") else "check run",
                    "succeeded": bool(last.get("ok")),
                    "failure": assembly.failure_sentence(plan, last) or None,
                    "master_rows": last.get("master_rows"),
                    "final": last.get("final"),
                    "saved": last.get("saved") or None,
                    "merges_that_differ_from_the_plan":
                        assembly.differs_from_expected(plan, last)}),
            },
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
        So do the role the model gave each column in its identification
        universe, its reason for it, and the flags the code read on it.
        A column outside the universe has the role "" and the flags the
        code reads for either purpose. A flagged key column carries the
        model's reason for keeping it. No data value is returned.
        """
        try:
            names = self.datasets()
        except FileNotFoundError as exc:
            return str(exc)
        wanted = str(dataset or "").strip()
        if household_guard.named(wanted):
            return household_guard.REFUSAL
        if wanted:
            if wanted not in names:
                return (f"{wanted!r} is not a dataset of this survey. The "
                        "datasets are: " + ", ".join(names) + ".")
            if self._is_household_list(wanted):
                return household_guard.REFUSAL
            names = [wanted]
        else:
            names = [name for name in names
                     if not self._is_household_list(name)]
        blob, _ = self._load_report(assembly.JSON_NAME)
        by_key = {record.get("dataset"): record
                  for record in ((blob or {}).get("keys") or [])}
        master = (blob or {}).get("master") or ""
        out = []
        for name in names:
            frame = self.reader().frame(name)
            record = by_key.get(name) or {}
            universe = {str(row.get("variable")): row
                        for row in record.get("universe") or []
                        if isinstance(row, dict)}
            kept = {str(row.get("column")): row
                    for row in record.get("flags") or []}
            columns = []
            for column, label in self.reader().columns(name)[:MAX_COLUMNS_SHOWN]:
                found = self.decide(name, column)
                joins = self.decide(name, column, key_columns.JOIN_KEY)
                row = universe.get(column)
                if row is not None:
                    flags = [str(flag.get("reason")) for flag in
                             row.get("flags") or []]
                else:
                    flags = []
                    for flag in found.flags + joins.flags:
                        if flag.reason not in flags:
                            flags.append(flag.reason)
                entry_column = {
                    "column": column,
                    "label": label,
                    "dtype": str(frame[column].dtype),
                    "a_key_may_use_it": found.allowed,
                    "a_join_key_may_use_it": joins.allowed,
                    "in_the_identification_universe": row is not None,
                    "role": str((row or {}).get("role") or ""),
                    "flags": flags,
                }
                if row is not None:
                    entry_column["universe_reason"] = str(row.get("reason")
                                                          or "")
                said = str((kept.get(column) or {}).get("model_reason")
                           or "")
                if said:
                    entry_column["key_agent_reason"] = said
                if not found.allowed:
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
                "key_status": key_agent.key_status(record) if record
                else "no key record",
                "columns_shown": columns,
            }
            if len(frame.columns) > MAX_COLUMNS_SHOWN:
                entry["note"] = (f"only the first {MAX_COLUMNS_SHOWN} of "
                                 f"{len(frame.columns)} columns are shown.")
            out.append(entry)
        return _capped(json.dumps(out, indent=2, default=str))

    # -- the allowed-column rule -------------------------------------------

    def _is_household_list(self, name: str) -> bool:
        """True when the dataset ``name`` is the household list, by its name
        or by its header line (household_guard). The guard reads the first
        line of the file only.

        Added (2026-10-03, guard round 2). A copy of the list with another
        name is refused as the list is."""
        if household_guard.named(name):
            return True
        try:
            path = Path(self.base_reader().path(name)).absolute()
        except (FileNotFoundError, OSError):
            return False
        return household_guard.refused(path)

    def _check_dataset(self, name: str) -> str:
        # CHANGED (2026-10-03, household list): the household list is never
        # a dataset of these tools. They read the .dta files of Data/Stata
        # only, and household-heads.csv gets household_guard.REFUSAL.
        # CHANGED (2026-10-03, guard round 2): a dataset whose first line is
        # the header of the list gets the same answer, whatever its name.
        if household_guard.named(name):
            return household_guard.REFUSAL
        try:
            names = self.datasets()
        except FileNotFoundError as exc:
            return str(exc)
        if name not in names:
            return (f"{name!r} is not a dataset of this survey. The datasets "
                    "are: " + ", ".join(names) + ".")
        if self._is_household_list(name):
            return household_guard.REFUSAL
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
        of the key and in the dataset's role. Only a measured fact
        refuses a column here: values with a fractional part. What the
        code reads from the words is a flag, and a flag never refuses a
        column (``flagged``).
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
        flagged = self.flagged(dataset, columns)
        if flagged:
            answer["flagged_columns"] = flagged
            answer["flag_note"] = FLAG_NOTE
        return json.dumps(answer, indent=2, default=str)

    def _universe_decisions(self, dataset: str,
                            key: list[str]) -> list | None:
        """The candidate decisions explain_duplicates ranks, or None.

        The universe of the dataset's key record, with the model's roles,
        so the answer names the sampling unit and ranks universe columns
        only. A key column the chat measures outside the universe joins
        the list, so the key itself can be read. None when the plan
        holds no universe for the dataset: then every column no block
        stops is a candidate, as before.
        """
        rows = self.universe_rows(dataset)
        if rows is None:
            return None
        present = {name for name, _ in self.reader().columns(dataset)}
        decisions = []
        for column, row in rows.items():
            if column not in present:
                continue
            decisions.append(key_tools.decide_column(
                self.reader(), dataset, column, key_columns.PRIMARY_KEY,
                self.role(dataset), self.documented().get(column),
                role=str(row.get("role") or ""),
                reason=str(row.get("reason") or ""),
                overridden=bool(row.get("person_decision")
                                or row.get("source") == key_agent.FROM_PERSON)))
        for column in key:
            if column not in rows:
                decisions.append(self.decide(dataset, column))
        return decisions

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
            documented=self.documented(),
            allowed=self._universe_decisions(dataset, key))
        flagged = self.flagged(dataset, key)
        if flagged:
            answer["flagged_columns"] = flagged
            answer["flag_note"] = FLAG_NOTE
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
        flagged = [dict(row, dataset=name) for name, one in
                   ((file_a, str(column)), (file_b, column_b))
                   for row in self.flagged(name, [one],
                                           (key_columns.JOIN_KEY,))]
        if flagged:
            answer["flagged_columns"] = flagged
            answer["flag_note"] = FLAG_NOTE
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
        elif not answer["distinct_shared"]:
            answer["refused"] = ("the two sides share no value of the key, "
                                 "so the join would match no row and the "
                                 "plan never makes it")
        flagged = [dict(row, dataset=name) for name, columns in
                   ((file_a, columns_a), (file_b, columns_b))
                   for row in self.flagged(name, columns,
                                           (key_columns.JOIN_KEY,))]
        if flagged:
            answer["flagged_columns"] = flagged
            answer["flag_note"] = FLAG_NOTE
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
                # Every append runs on one key, and the count walk counts
                # the rows the appends repeat with plan["append_key"].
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
            # A relevant dataset is never left out of the plan: a person
            # who drops it marks it not relevant to GLD (X), with this
            # reason, and restore puts it back as U.
            plan.setdefault("not_relevant", []).append({
                "dataset": dataset,
                "reason": "a person dropped it from the plan in the prep chat"})
            return (f"{dataset} is dropped from the plan and marked not "
                    "relevant to GLD (X)"), ""
        if action == "restore":
            not_relevant = plan.setdefault("not_relevant", [])
            no_join = plan.setdefault("no_join", [])
            gone = [entry for entry in left_out
                    if entry.get("dataset") == dataset]
            outside = [entry for entry in not_relevant
                       if entry.get("dataset") == dataset]
            unjoined = [entry for entry in no_join
                        if entry.get("dataset") == dataset]
            if not gone and not outside and not unjoined:
                return "", (f"{dataset} has no join to set and is not "
                            "marked X. The datasets with no join are: "
                            + (", ".join(str(entry.get("dataset"))
                                         for entry in no_join + left_out)
                               or "(none)")
                            + ". The datasets not relevant to GLD (X) are: "
                            + (", ".join(str(entry.get("dataset"))
                                         for entry in not_relevant)
                               or "(none)") + ".")
            if not key:
                return "", ("restore needs the join: key for the master's "
                            "columns and, when the names differ, using_key "
                            "for the columns of " + dataset + ". Measure it "
                            "first with measure_link.")
            for entry in gone:
                left_out.remove(entry)
            for entry in outside:
                not_relevant.remove(entry)
            for entry in unjoined:
                no_join.remove(entry)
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
            if outside:
                step["reason"] = ("a person put it back into the plan in the "
                                  "prep chat, on the key " + " ".join(key)
                                  + "; the classification had marked it not "
                                  "relevant to GLD (X)")
            step["join"] = {"master_columns": list(key),
                            "columns": list(using),
                            "reason": "a person set this join in the prep "
                                      "chat"}
            steps.append(step)
            _renumber(steps)
            said = (f"{dataset} goes back into the plan as step "
                    f"{len(steps)}, joined on {assembly.key_cell(step)}")
            if unjoined:
                said = (f"{dataset} gets its join, "
                        f"{assembly.key_cell(step)}, as step {len(steps)}")
            if outside:
                said += (". The classification marked it not relevant to "
                         "GLD (X): " + " ".join(str(outside[0].get("reason")
                                                    or "").split()).rstrip(".")
                         + ". It becomes U in the dataset classification")
            return said, ""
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
        if self.prep_dir is None:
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
        measured = assembly.measure_plan(plan, reader,
                                         result.get("keys") or [])
        if measured["m_to_m"]:
            named = ", ".join(str(step["input"])
                              for step in measured["m_to_m"])
            return ("refused: that change makes the join with " + named
                    + " m:m. Neither the running master nor that file "
                    "identifies the shared key columns, so the join would "
                    "pair every row of one side with every row of the other "
                    "and invent rows that neither file holds. Nothing "
                    "changed. Measure a deeper key and try again.")
        if measured["no_overlap"]:
            said = "; ".join(f"{step['input']}: {step['error']}"
                             for step in measured["no_overlap"])
            return ("refused: after that change a merge matches no row. "
                    + said + ". Nothing changed.")
        if measured["broken"]:
            said = "; ".join(f"{step['input']}: {step['error']}"
                             for step in measured["broken"])
            return ("refused: that change stops a step of the plan. " + said
                    + ". Nothing changed.")
        problem = self._unique_side_problem(plan, action, dataset)
        if problem:
            return problem
        if action in ("restore", "set_key"):
            self._measure_join(plan, dataset)
        # A keep rule was typed against the counts of the old plan, and a
        # changed plan changes those counts. Every rule is cleared, and
        # the person types them again after the next Stata run.
        cleared = [step["n"] for step in plan["steps"]
                   if assembly.step_keep(step)]
        for step in plan["steps"]:
            for name in ("keep", "keep_counts", "first_check_counts"):
                step.pop(name, None)

        lines = [f"CHANGE THE ASSEMBLY PLAN of {result.get('survey') or ''}:",
                 f"  {changed}.", ""]
        for note in measured["changed_expectations"]:
            lines.append(f"  re-measured: {note}")
        if measured["changed_expectations"]:
            lines.append("")
        lines.append("  The plan after the change, measured with counts on "
                     "this laptop:")
        for step in plan["steps"]:
            expected = step.get("expected_counts") or {}
            lines.append(
                f"    {step['n']}. {step['operation']} {step['input']} on "
                f"{assembly.key_cell(step)} ({step['expected']})"
                + (f", expected _merge == 1, 2, 3: {expected['merge1']}, "
                   f"{expected['merge2']}, {expected['merge3']}"
                   if expected else ""))
        for gone in plan["left_out"]:
            lines.append(f"    -  {gone['dataset']} is left out: "
                         f"{gone['reason']}")
        for gone in plan.get("no_join") or []:
            lines.append(f"    -  {gone['dataset']} has no join yet: "
                         f"{gone.get('reason')}")
        for gone in plan.get("not_relevant") or []:
            lines.append("    -  " + assembly.not_relevant_sentence(gone))
        if plan.get("no_join"):
            lines += ["", "  The plan stays incomplete after this change: "
                      + assembly.incomplete_text(plan) + ". Stata does not "
                      "run it until each has a join."]
        elif plan_of(result).get("no_join"):
            lines += ["", "  After this change every relevant dataset has a "
                      "join, and the plan is complete."]
        repeats = [step for step in plan["steps"]
                   if step.get("operation") == "append"
                   and step.get("duplicates_on_the_key")]
        if repeats:
            last = repeats[-1]
            lines += ["",
                      f"  After the appends, {last['duplicates_on_the_key']} "
                      "row(s) repeat the key "
                      + " ".join(plan.get("append_key") or []) + "."]
        if not plan["steps"]:
            # The master is still a dataset, so the consequence of the
            # change is the master alone, not an empty file.
            master_rows, master_columns = self._master_size(plan)
            lines += ["",
                      "  After this change no step is left in the plan. The "
                      "assembled dataset would be the master "
                      f"{plan.get('master')} alone, which holds "
                      f"{master_rows} row(s) and {master_columns} column(s)."]
        flagged = self._change_flag_lines(result, plan, action, dataset,
                                          columns, using)
        if flagged:
            lines += [""] + flagged
        if cleared:
            lines += ["",
                      "  The keep rules of step(s) "
                      + ", ".join(str(n) for n in cleared) + " are cleared, "
                      "because the counts they were chosen from change."]
        restores_x = action == "restore" and any(
            str(gone.get("dataset")) == dataset
            for gone in plan_of(result).get("not_relevant") or [])
        drops_x = action == "drop"
        lines += ["",
                  f"  {assembly.JSON_NAME} and {assembly.MD_NAME} are "
                  "rewritten"
                  + (f", and so are {dc.JSON_NAME} and {dc.MD_NAME}, where "
                     f"{dataset} becomes U" if restores_x else
                     f", and so are {dc.JSON_NAME} and {dc.MD_NAME}, where "
                     f"{dataset} becomes X" if drops_x else "")
                  + ". Stata does not run, no dataset is written, and "
                  f"{assembly.DO_NAME} is not rewritten either."]

        if not ui.gate_confirm("change the assembly plan", lines, confirm):
            self._record_decline(f"change the assembly plan: {changed}")
            return ("the person at the keyboard did not confirm; nothing "
                    "changed.")

        before_x = {str(gone.get("dataset")) for gone in
                    plan_of(result).get("not_relevant") or []}
        after_x = {str(gone.get("dataset")) for gone in plan["not_relevant"]}
        was_x = before_x - after_x
        now_x = after_x - before_x
        for name in PLAN_FIELDS:
            result[name] = plan[name]
        result["incomplete"] = bool(plan.get("no_join"))
        if was_x:
            self._make_used(was_x)
        if now_x:
            self._make_not_relevant(now_x)
        rows, notes = assembly.screen(plan, None, result.get("keys") or [])
        result["rows"] = rows
        result["notes"] = notes
        result["status"] = ("incomplete" if plan.get("no_join") else
                            "planned" if plan["steps"]
                            or assembly.one_dataset(plan) else "no_plan")
        result["stata"] = {"status": ("not_run_incomplete"
                                      if plan.get("no_join") else
                                      "not run since the plan changed"),
                           "check_run": None, "final_run": None}
        result["saved"] = ""
        result["review_reason"] = assembly.needs_review(result)
        stamp = self._stamp(result, plan, was=was)
        stamp["changes"] = list(stamp.get("changes") or []) + [{
            "action": action, "dataset": dataset, "key": columns,
            "position": position, "what_changed": changed,
            "at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        }]
        result["prep_chat"] = stamp
        assembly.write_reports(result, self.prep_dir)
        said = ""
        master_rows = None
        if not plan["steps"]:
            # The person approved the master alone, so the log and the
            # answer carry the master's own count instead of zero.
            master_rows = self._master_size(plan)[0]
            said = (" No step is left in the plan, so the assembled dataset "
                    f"would be the master {plan.get('master')} alone, which "
                    f"holds {master_rows} row(s).")
        self._record("assembly_plan_changed", action=action,
                     dataset=dataset or None, key=" ".join(columns) or None,
                     what=changed, steps=len(plan["steps"]),
                     measured_rows=master_rows,
                     keep_rules_cleared=cleared or None)
        if repeats:
            said += (f" After the appends, "
                     f"{repeats[-1]['duplicates_on_the_key']} row(s) repeat "
                     "the key " + " ".join(plan.get("append_key") or [])
                     + ".")
        return (f"changed: {changed}. {assembly.JSON_NAME} and "
                f"{assembly.MD_NAME} are rewritten.{said} "
                f"{assembly.DO_NAME} and the Stata counts are now stale: "
                "write_assembly_do refreshes the do-file and run_assembly_do "
                "runs it in Stata. Both ask before they act."
                + (" The keep rules were cleared; set them again with "
                   "set_merge_keep after the next Stata run." if cleared
                   else ""))

    def _make_used(self, datasets: set[str]) -> None:
        """Mark datasets the classification had as X used (U), on disk.

        Called after the typed yes of a restore. The row keeps the
        model's reason, and its note says a person put it back. The master
        does not change: the master rule chose it among the relevant
        datasets, and a restored dataset joins onto it.
        """
        blob, _ = self._load_report(dc.JSON_NAME)
        if not blob:
            return
        notes = list(blob.get("notes") or [])
        for row in blob.get("rows") or []:
            if str(row.get("dataset")) not in datasets:
                continue
            row["position"] = "U"
            row["relevant"] = True
            row["restored_by_person"] = True
            said = (f"A person put {row.get('dataset')} back into the plan "
                    "in the prep chat, so it is used (U).")
            number = row.get("note")
            if isinstance(number, int) and 0 < number <= len(notes):
                notes[number - 1] = f"{notes[number - 1]} {said}".strip()
            else:
                notes.append(said)
                row["note"] = len(notes)
        blob["notes"] = notes
        blob["not_relevant"] = [gone for gone in blob.get("not_relevant") or []
                                if str(gone.get("dataset")) not in datasets]
        if blob.get("rows") and any(row.get("position") != dc.NOT_RELEVANT
                                    for row in blob["rows"]):
            blob.pop("no_relevant_dataset", None)
        blob["review_reason"] = dc.needs_review(blob)
        try:
            dc.write_reports(blob, self.prep_dir)
        except OSError:
            return
        self._roles_cache = None

    def _make_not_relevant(self, datasets: set[str]) -> None:
        """Mark datasets a person dropped as not relevant (X), on disk.

        Called after the typed yes of a drop. The row says a person
        dropped it, and the classification lists it with that reason.
        The master does not change: a person cannot drop the master.
        """
        blob, _ = self._load_report(dc.JSON_NAME)
        if not blob:
            return
        reason = "a person dropped it from the plan in the prep chat"
        notes = list(blob.get("notes") or [])
        listed = {str(gone.get("dataset"))
                  for gone in blob.get("not_relevant") or []}
        for row in blob.get("rows") or []:
            name = str(row.get("dataset"))
            if name not in datasets or row.get("position") == "M":
                continue
            row["position"] = dc.NOT_RELEVANT
            row["relevant"] = False
            row["relevance_reason"] = reason
            row["dropped_by_person"] = True
            said = (f"A person dropped {name} from the plan in the prep "
                    "chat, so it is not relevant to GLD (X).")
            number = row.get("note")
            if isinstance(number, int) and 0 < number <= len(notes):
                notes[number - 1] = f"{notes[number - 1]} {said}".strip()
            else:
                notes.append(said)
                row["note"] = len(notes)
            if name not in listed:
                blob.setdefault("not_relevant", []).append(
                    {"dataset": name, "reason": reason})
        blob["notes"] = notes
        blob["review_reason"] = dc.needs_review(blob)
        try:
            dc.write_reports(blob, self.prep_dir)
        except OSError:
            return
        self._roles_cache = None

    def _measure_join(self, plan: dict, dataset: str) -> None:
        """Measure the join of one merge step, as the key agent's joins are.

        The master side is the first dataset of the plan, before the
        step, that holds every master column: the master with its
        appended slices, or an earlier merged dataset. Counts only.
        """
        step = next((one for one in plan.get("steps") or []
                     if one.get("input") == dataset
                     and one.get("operation") == "merge"), None)
        if step is None:
            return
        left, right = assembly.step_keys(step)
        reader = self.reader()
        master = str(plan.get("master") or "")
        stack = [master] + [one["input"] for one in plan.get("steps") or []
                            if one.get("operation") == "append"]
        earlier = [one["input"] for one in plan.get("steps") or []
                   if one.get("operation") == "merge"
                   and one["n"] < step["n"]]

        def holds(name: str) -> bool:
            try:
                present = dict(reader.columns(name))
            except Exception:  # noqa: BLE001 - a file Stata will report
                return False
            return all(column in present for column in left)

        files = [name for name in stack if name and holds(name)]
        source = master
        if not files:
            source = next((name for name in earlier if holds(name)), "")
            files = [source] if source else []
        if not files:
            return
        try:
            measured = key_tools.measure_link(reader, files, left, dataset,
                                              right)
        except (KeyError, ValueError):
            return
        join = dict(step.get("join") or {})
        join.update({"from_dataset": source, "master_side": files,
                     "master_columns": list(left), "columns": list(right),
                     "cardinality": measured["cardinality"],
                     "measured": key_agent._join_counts(measured)})
        join.setdefault("reason", "a person set this join in the prep chat")
        step["join"] = join

    def _change_flag_lines(self, result: dict, plan: dict, action: str,
                           dataset: str, columns: list[str],
                           using: list[str]) -> list[str]:
        """The flag lines of the panel of one plan change, or [].

        The step the change touches is the step of ``dataset`` in the
        changed plan. Its flagged key columns come from the key records,
        with the model's reasons (``assembly.flag_items``). A key this
        chat sets is read again column by column: each of its columns
        that carries a flag is listed, on the using file's side and on
        the side of the file that brings the column into the master. No
        model reason exists for a key the chat set, and the item says so.
        """
        step = next((one for one in plan.get("steps") or []
                     if one.get("input") == dataset), None)
        if step is None:
            return []
        items = assembly.flag_items(plan, result.get("keys") or [],
                                    [step["n"]])
        if action in ("set_key", "restore") and columns:
            holders = [plan.get("master") or ""] + [
                one["input"] for one in plan.get("steps") or []
                if one["n"] < step["n"]]
            pairs = [(dataset, column) for column in (using or columns)]
            for column in columns:
                source = next((name for name in holders if name and column
                               in dict(self.reader().columns(name))), "")
                if source and (source, column) not in pairs:
                    pairs.append((source, column))
            records = {str(record.get("dataset")): record
                       for record in result.get("keys") or []}
            for name, column in pairs:
                listed = {str(row.get("column")) for row in
                          (records.get(name) or {}).get("flags") or []}
                if column in listed:
                    # The key record's own item, with the model's reason,
                    # is in the list already.
                    continue
                for row in self.flagged(name, [column], key_columns.PURPOSES):
                    item = assembly.key_flag_item(
                        name, {"column": column, "flags": row["flags"],
                               "model_reason": row.get("key_agent_reason")},
                        no_reason="This chat sets the key, and no model "
                                  "gave a reason for the flag.")
                    if item not in items:
                        items.append(item)
        return assembly.flag_block(items)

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

        The check runs after the count walk, because the walk decides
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

    # -- the duplicate rules ----------------------------------------------

    def read_duplicate_rules(self, dataset: str = "") -> str:
        """What the duplicate step found and the rules of each dataset.

        Names, counts, the rules and the model's words. No data value.
        """
        blob, problem = self._load_report(assembly.JSON_NAME)
        if blob is None:
            return problem
        step = blob.get("duplicates") or {}
        found = [record for record in step.get("datasets") or []
                 if not dataset or record.get("dataset") == dataset]
        entries = [entry for entry in blob.get("duplicate_rules") or []
                   if not dataset or entry.get("dataset") == dataset]
        if dataset and not found and not entries:
            return (f"{dataset} kept no duplicate on its key, so it has no "
                    "duplicate rule.")
        out = {
            "the_step": {"status": step.get("status"),
                         "stop_reason": step.get("stop_reason")},
            "datasets": [{
                "dataset": record.get("dataset"),
                "best_key": record.get("key"),
                "duplicate_rows": record.get("duplicates"),
                "duplicate_groups": record.get("duplicate_groups"),
                "status": record.get("status"),
                "nature": record.get("nature"),
                "the_agent_s_reason": record.get("reason"),
                "rules": [duplicate_agent.rule_sentence(rule)
                          for rule in record.get("rules") or []],
                "rows_each_rule_drops": [
                    {"rule": s.get("rule"), "rows_dropped": s.get(
                        "rows_dropped"), "duplicates_left": s.get(
                        "duplicates_left")}
                    for s in record.get("steps") or []],
                "resolved_key": record.get("resolved_key"),
                "rows_after": record.get("rows_after"),
                "refused_rule_sets": len(record.get("attempts") or []),
            } for record in found],
            "in_the_plan": [{"dataset": entry.get("dataset"),
                             "resolved_key": entry.get("resolved_key"),
                             "rules": [duplicate_agent.rule_short(rule)
                                       for rule in entry.get("rules") or []]}
                            for entry in entries],
            "how_the_chat_measures": (
                "Every counting tool of this chat reads each dataset after "
                "its duplicate rules, which is what Stata merges. "
                "set_duplicate_rules changes the rules of one dataset "
                "behind a typed yes."),
        }
        return _capped('<report name="duplicate rules">\n'
                       + json.dumps(out, indent=2, default=str)
                       + "\n</report>")

    def read_duplicate_buckets(self, dataset: str = "") -> str:
        """Read bucket types, counts and reasons without raw values."""
        blob, problem = self._load_report(assembly.JSON_NAME)
        if blob is None:
            return problem
        records = [record for record in
                   (blob.get("duplicates") or {}).get("datasets") or []
                   if not dataset or record.get("dataset") == dataset]
        rows = []
        for record in records:
            scan = record.get("bucket_resolution") or {}
            if not scan:
                continue
            rows.append({
                "dataset": record.get("dataset"),
                "storage_key_unique": record.get("storage_key_unique"),
                "identity_review_complete": record.get(
                    "identity_review_complete"),
                "provisional_pid": record.get("provisional_pid"),
                "exact_copies": scan.get("exact_copies"),
                "buckets": [{
                    "bucket_id": bucket.get("bucket_id"),
                    "groups": bucket.get("groups"), "rows": bucket.get("rows"),
                    "signature": bucket.get("signature"),
                    "ruling": bucket.get("ruling"),
                } for bucket in scan.get("buckets") or []],
            })
        if dataset and not rows:
            return f"{dataset} has no v2 duplicate buckets."
        return _capped('<report name="duplicate buckets">\n'
                       + json.dumps(rows, indent=2, default=str)
                       + "\n</report>")

    def set_duplicate_bucket_ruling(self, dataset: str = "",
                                    bucket_id: str = "", kind: str = "",
                                    confidence: str = "", reason: str = "",
                                    period_columns=None, confirm=input) -> str:
        """Change one bucket ruling after an exact typed confirmation."""
        if self.prep_dir is None:
            return _NO_METADATA
        result, problem = self._load_report(assembly.JSON_NAME)
        if result is None:
            return problem
        step_record = dict(result.get("duplicates") or {})
        old = next((record for record in step_record.get("datasets") or []
                    if record.get("dataset") == dataset), None)
        if old is None or not old.get("bucket_resolution"):
            return f"{dataset or 'that dataset'} has no v2 duplicate buckets. Nothing changed."
        base = self.base_reader()
        scan = json.loads(json.dumps(old["bucket_resolution"], default=str))
        try:
            previous = next(bucket for bucket in scan["buckets"]
                            if bucket["bucket_id"] == bucket_id).get("ruling")
            duplicate_agent.duplicate_buckets.rule_bucket(
                base.frame(dataset), scan, bucket_id, kind, confidence,
                reason, list(period_columns or []))
            duplicate_agent.duplicate_buckets.finalize(base.frame(dataset), scan)
        except (StopIteration, ValueError, AssertionError) as exc:
            return f"refused: {exc}. Nothing changed."
        key_record = next((record for record in result.get("keys") or []
                           if record.get("dataset") == dataset), None)
        if not key_record:
            return f"{dataset} has no key record. Nothing changed."
        session = duplicate_agent.DuplicateSession(base, [key_record])
        session.bucket_scans[dataset] = scan
        session.accepted[dataset] = {"bucket_scan": scan}
        new = session.record_for(dataset)
        new["set_by"] = "person via prep chat"
        preview_entry = duplicate_agent.plan_entry(new)
        preview_entry["action_map"] = {
            "path": f"{duplicate_agent.ACTION_DIR}/{dataset}.csv",
            "rows": len(scan.get("actions") or [])}
        plan = plan_of(result)
        entries = dict(self.duplicate_entries())
        entries[dataset] = preview_entry
        plan["duplicate_rules"] = duplicate_agent.ordered_entries(
            entries, plan.get("master") or "", plan.get("steps") or [])
        reader = duplicate_agent.ResolvedReader(base, entries)
        rebuild_step_details(plan, reader)
        measured = assembly.measure_plan(plan, reader, result.get("keys") or [])
        problems = measured["m_to_m"] + measured["no_overlap"] + measured["broken"]
        if problems:
            return ("refused: the changed bucket makes the assembly unsafe: "
                    + "; ".join(f"{item['input']}: {item['error']}"
                                for item in problems) + ". Nothing changed.")
        old_type = (previous or {}).get("type") or "unruled"
        ruling = next(bucket for bucket in scan["buckets"]
                      if bucket["bucket_id"] == bucket_id)["ruling"]
        lines = [f"CHANGE DUPLICATE BUCKET {bucket_id} of {dataset}:",
                 f"  {old_type} -> {ruling['type']} ({ruling['confidence']})",
                 f"  Reason: {ruling['reason']}",
                 f"  Rows after: {scan['rows_after']}; rows removed: "
                 f"{scan['rows_dropped']}.",
                 "  The action map, reports and assembly.do will be rebuilt; "
                 "earlier Stata results become stale."]
        if not ui.gate_confirm(f"change duplicate bucket {bucket_id}", lines,
                               confirm):
            return "the person at the keyboard did not confirm; nothing changed."
        records = [new if record.get("dataset") == dataset else record
                   for record in step_record.get("datasets") or []]
        step_record["datasets"] = records
        duplicate_agent.write_reports(step_record, self.prep_dir)
        entries[dataset] = duplicate_agent.plan_entry(new)
        plan["duplicate_rules"] = duplicate_agent.ordered_entries(
            entries, plan.get("master") or "", plan.get("steps") or [])
        for name in PLAN_FIELDS:
            result[name] = plan[name]
        result["duplicates"] = step_record
        result["keys"] = [dict(record, duplicate_resolution=new)
                          if record.get("dataset") == dataset else record
                          for record in result.get("keys") or []]
        result["stata"] = {"status": "not run since a bucket changed",
                           "check_run": None, "final_run": None}
        result["saved"] = ""
        assembly.write_reports(result, self.prep_dir)
        do_path = self.prep_dir / assembly.DO_NAME
        do_path.write_text(assembly.do_file_text(
            plan, self.stata_dir, assembly.stata_run.durable_save_dir(self.root),
            self.root.name), encoding="utf-8")
        self._rules_cache = None
        return (f"set: {dataset} bucket {bucket_id} is {ruling['type']}. "
                "The action map, reports and assembly.do were refreshed; "
                "run_assembly_do will ask before running Stata.")

    def set_duplicate_rules(self, dataset: str = "", rules=None,
                            nature: str = "", reason: str = "",
                            confirm=input) -> str:
        """Change the duplicate rules of one dataset, after a typed yes.

        The rules are measured the way the duplicate step measures them:
        applied in memory to the raw file on the best key, and accepted
        only when no duplicate of the resolved key remains. Then the plan
        is measured again on the data after the new rules, and a change
        that makes a join m:m, matches no row or stops a step is refused
        before anybody is asked. Nothing is written until the typed yes.
        Stata does not run.
        """
        if self.prep_dir is None:
            return _NO_METADATA
        result, problem = self._load_report(assembly.JSON_NAME)
        if result is None:
            return problem
        dataset = str(dataset or "").strip()
        record = next((r for r in result.get("keys") or []
                       if r.get("dataset") == dataset), None)
        if not record or not record.get("key") \
                or not int(record.get("duplicates") or 0):
            return (f"{dataset or 'that dataset'} keeps no duplicate on its "
                    "best key in the plan, so it takes no duplicate rule. "
                    "Nothing changed.")
        base = self.base_reader()
        session = duplicate_agent.DuplicateSession(
            base, [record], roles=result.get("dataset_roles") or {})
        checked, refusal = session.check_rules(dataset, rules)
        if refusal:
            return f"refused: {refusal}. Nothing changed."
        found = duplicate_agent.apply_rules(base.frame(dataset),
                                            list(record["key"]), checked)
        if found["refused"]:
            return f"refused: {found['refused']} Nothing changed."
        counts = duplicate_agent.rule_counts_sentence(found)
        if found["after"]["duplicates"]:
            return (f"refused: the resolved key {' '.join(found['key'])} "
                    f"still repeats in {found['after']['duplicates']} "
                    f"row(s). {counts} Nothing changed.")
        session.accepted[dataset] = {
            "rules": checked,
            "nature": " ".join(str(nature or "").split())[:80]
            or "not named",
            "reason": " ".join(str(reason or "").split())[:400]
            or "the person's decision in the prep chat",
            "found": found}
        new = session.record_for(dataset)
        new["set_by"] = "person via chat"

        plan = plan_of(result)
        if not plan.get("master"):
            return ("the plan has no master, so no rule can be placed. "
                    "Nothing changed.")
        was = fingerprint(plan)
        entries = dict(self.duplicate_entries())
        old = entries.get(dataset)
        entries[dataset] = duplicate_agent.plan_entry(new)
        keys = [dict(r, duplicate_resolution=new)
                if r.get("dataset") == dataset else dict(r)
                for r in result.get("keys") or []]
        if dataset == plan.get("master"):
            appended = [c for c in plan.get("append_key") or []
                        if c not in (old or {}).get("resolved_key",
                                                    record["key"])]
            plan["master_key"] = list(new["resolved_key"])
            plan["append_key"] = list(new["resolved_key"]) + [
                c for c in appended if c not in new["resolved_key"]]
        plan["duplicate_rules"] = duplicate_agent.ordered_entries(
            {name: dict(entry) for name, entry in entries.items()},
            plan["master"], plan.get("steps") or [])
        reader = duplicate_agent.ResolvedReader(base, {
            str(entry["dataset"]): entry
            for entry in plan["duplicate_rules"]})
        rebuild_step_details(plan, reader)
        measured = assembly.measure_plan(plan, reader, keys)
        for kind, said in (("m_to_m", "makes a join m:m"),
                           ("no_overlap", "makes a merge match no row"),
                           ("broken", "stops a step of the plan")):
            if measured[kind]:
                return ("refused: the rules measure well on their own, but "
                        f"the plan after them {said}: "
                        + "; ".join(f"{step['input']}: {step['error']}"
                                    for step in measured[kind])
                        + ". Nothing changed.")
        cleared = [step["n"] for step in plan["steps"]
                   if assembly.step_keep(step)]
        for step in plan["steps"]:
            for name in ("keep", "keep_counts", "first_check_counts"):
                step.pop(name, None)
        lines = [f"SET THE DUPLICATE RULES of {dataset}, best key "
                 f"{' '.join(record['key'])}, "
                 f"{record.get('duplicates')} duplicate row(s) in "
                 f"{record.get('duplicate_groups')} group(s):"]
        for step, rule in zip(new["steps"], new["rules"]):
            lines.append(f"  {step['number']}. "
                         f"{duplicate_agent.rule_sentence(rule)}; it drops "
                         f"{step['rows_dropped']} row(s) and leaves "
                         f"{step['duplicates_left']} duplicate row(s).")
        lines.append(f"  The resolved key is {' '.join(new['resolved_key'])}"
                     f": {new['rows']} row(s) before, {new['rows_after']} "
                     "after, 0 duplicates, measured on this laptop.")
        if old:
            lines.append("  It was: " + "; ".join(
                duplicate_agent.rule_short(rule)
                for rule in old.get("rules") or []) + ", resolved key "
                + " ".join(old.get("resolved_key") or []) + ".")
        else:
            lines.append("  It had no rule: its best key kept the "
                         "duplicates.")
        lines.append(f"  Nature: {new['nature']}. Reason: {new['reason']}")
        lines += ["", "  The plan after the change, measured with counts on "
                  "this laptop:"]
        for step in plan["steps"]:
            lines.append(f"    {step['n']}. {step['operation']} "
                         f"{step['input']} on {assembly.key_cell(step)} "
                         f"({step['expected']})")
        for note in measured["changed_expectations"]:
            lines.append(f"    re-measured: {note}")
        if cleared:
            lines += ["", "  The keep rules of step(s) "
                      + ", ".join(str(n) for n in cleared) + " are cleared, "
                      "because the counts they were chosen from change."]
        lines += ["", f"  {assembly.JSON_NAME}, {assembly.MD_NAME} and "
                  f"{duplicate_agent.MD_NAME} are rewritten. Stata does not "
                  f"run, no dataset is written, and {assembly.DO_NAME} is "
                  "not rewritten either."]
        if not ui.gate_confirm(f"set the duplicate rules of {dataset}", lines,
                               confirm):
            self._record_decline(f"set the duplicate rules of {dataset}")
            return ("the person at the keyboard did not confirm; nothing "
                    "changed.")
        for name in PLAN_FIELDS:
            result[name] = plan[name]
        result["keys"] = keys
        step_record = dict(result.get("duplicates") or {})
        step_record["datasets"] = [
            new if r.get("dataset") == dataset else r
            for r in step_record.get("datasets") or []]
        if all(r.get("dataset") != dataset
               for r in step_record["datasets"]):
            step_record["datasets"].append(new)
        result["duplicates"] = step_record
        rows, notes = assembly.screen(plan, None, keys)
        result["rows"] = rows
        result["notes"] = notes
        result["stata"] = {"status": "not run since the plan changed",
                           "check_run": None, "final_run": None}
        result["saved"] = ""
        result["review_reason"] = assembly.needs_review(result)
        stamp = self._stamp(result, plan, was=was)
        stamp["changes"] = list(stamp.get("changes") or []) + [{
            "action": "set_duplicate_rules", "dataset": dataset,
            "rules": [rule.get("rule") for rule in new["rules"]],
            "at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        }]
        result["prep_chat"] = stamp
        assembly.write_reports(result, self.prep_dir)
        self._record("duplicate_rules_set", dataset=dataset,
                     rules=[rule.get("rule") for rule in new["rules"]],
                     resolved_key=" ".join(new["resolved_key"]),
                     rows_dropped=int(new["rows"]) - int(new["rows_after"]),
                     keep_rules_cleared=cleared or None)
        return (f"set: the duplicate rules of {dataset} are "
                + ", ".join(rule.get("rule") for rule in new["rules"])
                + f". {counts} {assembly.JSON_NAME}, {assembly.MD_NAME} and "
                f"{duplicate_agent.MD_NAME} are rewritten. "
                f"{assembly.DO_NAME} and the Stata counts are now stale: "
                "write_assembly_do refreshes the do-file and run_assembly_do "
                "runs it in Stata. Both ask before they act.")

    # -- write -------------------------------------------------------------

    def write_assembly_do(self, confirm=input) -> str:
        """Write or refresh assembly.do from the plan, after a typed yes."""
        if self.prep_dir is None:
            return _NO_METADATA
        result, problem = self._load_report(assembly.JSON_NAME)
        if result is None:
            return problem
        if not self.stata_dir:
            return ("this survey has no Data/Stata folder, so the do-file "
                    "would name no dataset to open.")
        plan = plan_of(result)
        path = self.prep_dir / assembly.DO_NAME
        text = assembly.do_file_text(plan, Path(self.stata_dir),
                                     self.save_path().parent,
                                     str(result.get("survey") or ""))
        lines = [f"WRITE {assembly.DO_NAME} for "
                 f"{result.get('survey') or 'this survey'}:",
                 f"  to  : {self.shown(path)}",
                 f"  from: the plan as it stands, "
                 f"{len(plan.get('steps') or [])} step(s) on the master "
                 f"{plan.get('master') or '(none)'}",
                 f"  {'the file on disk is replaced' if path.is_file() else 'the file does not exist yet'}.",
                 f"  {len(text.splitlines())} line(s) of Stata. Writing it "
                 "runs nothing and writes no dataset.",
                 f"  When Stata runs it, Stata saves the assembled dataset to "
                 f"{self.save_path()}."]
        flagged = assembly.flag_lines(plan, result.get("keys") or [])
        if flagged:
            lines += [""] + flagged
        if not ui.gate_confirm(f"write {assembly.DO_NAME}", lines, confirm):
            self._record_decline(f"write {assembly.DO_NAME}")
            return ("the person at the keyboard did not confirm; "
                    f"{assembly.DO_NAME} was not written.")
        path.write_text(text, encoding="utf-8")
        result["do_file"] = self.shown(path)
        result["save_dir"] = self.shown(self.save_path().parent)
        result["prep_chat"] = self._stamp(result, plan, do_file=True)
        assembly.write_reports(result, self.prep_dir)
        self._record("assembly_do_written", path=self.shown(path),
                     steps=len(plan.get("steps") or []))
        return (f"written: {self.shown(path)}. It holds "
                f"{len(plan.get('steps') or [])} step(s) in the plan's own "
                "order, with the plan's own keys and keep rules.")

    # -- the keep rule of one merge ------------------------------------------

    def set_merge_keep(self, step=None, keep="", confirm=input) -> str:
        """Set what one merge keeps, and rewrite assembly.do, after a yes.

        ``keep`` is one of the four forms a person types: 3, 1 3, 2 3 or
        1 2 3, in any order, with spaces or commas. The panel shows the
        counts of the last Stata run for that step, when that run ran
        this plan, and the suggestion. Nothing runs in Stata.
        """
        if self.prep_dir is None:
            return _NO_METADATA
        result, problem = self._load_report(assembly.JSON_NAME)
        if result is None:
            return problem
        plan = plan_of(result)
        merges = [one for one in plan.get("steps") or []
                  if one.get("operation") == "merge"]
        listed = ", ".join(str(one["n"]) for one in merges) or "(none)"
        try:
            number = int(step)
        except (TypeError, ValueError):
            return ("set_merge_keep needs step, the number of a merge step. "
                    f"The merge steps are: {listed}.")
        target = next((one for one in plan.get("steps") or []
                       if one.get("n") == number), None)
        if target is None:
            return f"there is no step {number}. The merge steps are: {listed}."
        if target.get("operation") != "merge":
            return (f"step {number} is an append, and only a merge has a "
                    f"keep rule. The merge steps are: {listed}.")
        typed = keep if isinstance(keep, str) else " ".join(
            str(part) for part in (keep or []))
        rule = assembly.parse_keep(typed)
        if rule is None:
            return (f"{typed!r} is not a keep rule. It must be one of "
                    f"{assembly.KEEP_FORMS}, in any order, with spaces or "
                    "commas. Nothing changed.")
        if not self.stata_dir:
            return ("this survey has no Data/Stata folder, so assembly.do "
                    "would name no dataset to open.")
        stata = result.get("stata") or {}
        last = stata.get("final_run") or stata.get("check_run") or {}
        counts = (assembly.run_counts(last, number)
                  if last.get("shape_fingerprint")
                  == assembly.plan_fingerprint(plan, keep=False) else {})
        # The counts hold only while the merges before this one keep the
        # rows they kept in that run. When an earlier rule changed since,
        # the counts are shown with a warning, and run_assembly_do counts
        # again before it saves anything.
        holds = assembly.counts_hold(plan, last, number)
        dropping = assembly.rules_that_drop(plan, last, number)
        suggested, why = assembly.suggest_keep(
            target, result.get("dataset_roles") or self.roles())
        before = assembly.step_keep(target)
        survey = str(result.get("survey") or "")
        lines = [f"SET THE KEEP RULE of step {number}, merge "
                 f"{target['input']} on {assembly.key_cell(target)} "
                 f"({target.get('expected')}):",
                 f"  keep {assembly.keep_text(rule)}: "
                 f"{assembly.keep_command(rule)}",
                 f"  It was {assembly.keep_text(before) if before else 'not set'}.",
                 ""]
        if all(name in counts for name in ("merge1", "merge2", "merge3")):
            stays = sum(counts[f"merge{side}"] for side in rule)
            lines += [f"  The last Stata run counted _merge == 1: "
                      f"{counts['merge1']}, _merge == 2: {counts['merge2']}, "
                      f"_merge == 3: {counts['merge3']}."]
            if holds:
                lines.append(f"  With keep {assembly.keep_text(rule)}, "
                             f"{stays} row(s) of this step stay.")
            else:
                lines += [
                    "  These counts may no longer hold. That run had other "
                    "keep rules before this step"
                    + (f": now {assembly.drops_text(dropping)}."
                       if dropping else "."),
                    "  run_assembly_do counts this step again before it "
                    "saves anything."]
        else:
            lines += ["  Stata has not counted this step for the plan as "
                      "it stands. run_assembly_do runs a check run",
                      "  that counts it and saves nothing. Then type the "
                      "rule again from those counts."]
        lines += assembly.flag_lines(plan, result.get("keys") or [],
                                     [number])
        lines += [f"  Suggested: {assembly.keep_text(suggested)}. {why}", "",
                  f"  {assembly.DO_NAME}, {assembly.JSON_NAME} and "
                  f"{assembly.MD_NAME} are rewritten with the rule. Stata "
                  "does not run, and no dataset is written."]
        if not ui.gate_confirm(f"set the keep rule of step {number}", lines,
                               confirm):
            self._record_decline(f"set the keep rule of step {number}")
            return ("the person at the keyboard did not confirm; nothing "
                    "changed.")
        was = fingerprint(plan)
        target["keep"] = list(rule)
        # The counts the person saw. A final run saves only when Stata's
        # counts of this step, with every rule as it stands, are these.
        typed_from = assembly.merge_counts(counts)
        if typed_from:
            target["keep_counts"] = typed_from
        else:
            target.pop("keep_counts", None)
        target.pop("first_check_counts", None)
        path = self.prep_dir / assembly.DO_NAME
        path.write_text(assembly.do_file_text(plan, Path(self.stata_dir),
                                              self.save_path().parent,
                                              survey), encoding="utf-8")
        for name in PLAN_FIELDS:
            result[name] = plan[name]
        result["do_file"] = self.shown(path)
        result["save_dir"] = self.shown(self.save_path().parent)
        rows, notes = assembly.screen(plan, None, result.get("keys") or [])
        result["rows"] = rows
        result["notes"] = notes
        result["review_reason"] = assembly.needs_review(result)
        result["prep_chat"] = self._stamp(result, plan, was=was,
                                          do_file=True)
        assembly.write_reports(result, self.prep_dir)
        self._record("merge_keep_set", step=number, dataset=target["input"],
                     keep=assembly.keep_text(rule),
                     was=assembly.keep_text(before) if before else None)
        unset = [one["n"] for one in merges
                 if one["n"] != number and not assembly.step_keep(one)]
        problems = assembly.keep_problems(plan, last or None)
        blind = sorted(n for n, problem in problems.items()
                       if assembly.typed_before_count(problem))
        waiting = sorted(n for n in problems if n not in blind)
        if unset:
            then = (f"Step(s) {', '.join(str(n) for n in unset)} still have "
                    "no keep rule.")
        elif blind or waiting:
            said = []
            if blind:
                said.append(f"the rule(s) of step(s) "
                            f"{', '.join(str(n) for n in blind)} were typed "
                            "before Stata counted the step")
            if waiting:
                said.append(f"the rule(s) of step(s) "
                            f"{', '.join(str(n) for n in waiting)} were "
                            "typed from counts that Stata has not counted "
                            "with the keep rules before them")
            then = ("Every merge has a keep rule now, but "
                    + ", and ".join(said) + ". run_assembly_do runs a check "
                    "run with every rule applied first, and saves nothing. "
                    "Then show the person the counts and set the rule(s) "
                    "again.")
        else:
            then = ("Every merge has a keep rule now, so run_assembly_do "
                    "runs the final run and saves the assembled dataset.")
        return (f"set: step {number} keeps {assembly.keep_text(rule)}. "
                f"{assembly.DO_NAME}, {assembly.JSON_NAME} and "
                f"{assembly.MD_NAME} are rewritten. " + then)

    # -- run in Stata -------------------------------------------------------

    def _stata_exe(self) -> str:
        return stata_exec.find_stata_exe()

    def _do_file_problem(self, text: str, plan: dict, survey: str) -> str:
        """Why assembly.do does not match the plan, or "" when it does.

        The do-file is written from the plan, so the plan gives its text
        back. Only the line with the date it was written may differ. The
        folders come first, read from the template's locals the way Stata
        expands them (``template_locals.folders``): path_in_stata must be
        this survey's own Data/Stata folder, and path_prep must be this
        survey's durable Work/harmonization-prep folder, by their
        spelling. A drive alias of either folder is refused.
        """
        found, problem = _do_file_folders(text)
        if problem:
            return problem
        # The folders come first. The locals of section 1.2 follow the
        # folders, so a do-file with other folders also has another text,
        # and the folder is the plainer reason.
        if not template_locals.same_path(found.get("path_in_stata"),
                                         self.stata_dir):
            return ("it reads the datasets from a folder that is not this "
                    "survey's Data/Stata folder")
        if not template_locals.same_path(
                found.get(template_locals.PREP_LOCAL),
                self.save_path().parent.parent):
            return ("it saves the assembled dataset in a folder that is not "
                    "this survey's durable Work/harmonization-prep folder")
        expected = assembly.do_file_text(plan, Path(self.stata_dir),
                                         self.save_path().parent, survey,
                                         stamp="-")
        if _without_stamp(text) != _without_stamp(expected):
            return "its text is not the text the plan gives"
        return ""

    def _duplicate_inputs_problem(self, plan: dict) -> str:
        """Why a v2 source or action map changed since bucket approval."""
        for entry in plan.get("duplicate_rules") or []:
            if int(entry.get("schema_version") or 0) < 2:
                continue
            source = Path(self.stata_dir) / str(entry.get("dataset") or "")
            action = self.prep_dir / str((entry.get("action_map") or {}).get(
                "path") or "")
            expected_source = str((entry.get("bucket_resolution") or {}).get(
                "source_sha256") or "")
            expected_action = str((entry.get("action_map") or {}).get(
                "sha256") or "")
            for label, path, expected in (("source dataset", source,
                                           expected_source),
                                          ("duplicate action map", action,
                                           expected_action)):
                if not path.is_file() or not expected:
                    return f"the {label} of {entry.get('dataset')} is missing"
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                if digest != expected:
                    return f"the {label} of {entry.get('dataset')} changed"
        return ""

    def run_assembly_do(self, confirm=input) -> str:
        """Run assembly.do once in Stata, and read the counts from its log.

        Behind one typed yes. Stata runs exactly the assembly.do on disk,
        through the guard in stata_exec. When every merge has a keep rule
        that the person typed from Stata's counts, and those counts still
        hold, the run saves the assembled dataset in the survey's durable
        Work folder. Otherwise it is a check run that saves nothing: a rule
        typed before Stata counted its step never reaches a save. The
        answer holds counts, codes and paths, never a data value.
        """
        if self.prep_dir is None:
            return _NO_METADATA
        result, problem = self._load_report(assembly.JSON_NAME)
        if result is None:
            return (problem + " Run harmonization-prep first, so the "
                    "assembly plan exists, then write assembly.do.")
        plan = plan_of(result)
        if plan.get("no_join"):
            return ("the plan is incomplete: "
                    + assembly.incomplete_text(plan) + " ("
                    + ", ".join(str(gone.get("dataset"))
                                for gone in plan["no_join"])
                    + "). Stata does not run an incomplete plan, so nothing "
                    "ran. Measure each join with measure_link, then set it "
                    "with set_assembly_step restore, key and using_key.")
        if not plan.get("steps") and not assembly.one_dataset(plan):
            # A one-dataset plan runs: Stata saves the one dataset as the
            # assembled dataset. It has no merge, so no keep rule waits.
            return ("the plan holds no step, so assembly.do assembles "
                    "nothing and there is nothing to run. "
                    + (plan.get("reason") or ""))
        do_path = self.prep_dir / assembly.DO_NAME
        if not do_path.is_file():
            return (f"there is no {assembly.DO_NAME} yet. Write it first "
                    "with write_assembly_do, then ask again.")
        fresh = self._freshness(result)
        changed = self._duplicate_inputs_problem(plan)
        if changed:
            return (f"The duplicate resolution is stale: {changed}. Rerun "
                    "harmonization-prep before Stata. Nothing ran.")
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
        folders = {"stata_dir": self.stata_dir,
                   "prep_dir": self.save_path().parent.parent}
        _, refusal = stata_run.code_to_run(text, **folders)
        if refusal:
            return (f"{refusal}\nRefresh it with write_assembly_do. Nothing "
                    "ran.")
        exe = self._stata_exe()
        if not exe:
            return ("Stata was not found on this machine, so nothing ran and "
                    "nothing changed. Set STATA_EXE with "
                    "harmonization-readiness --configure, then ask again.")

        merges = [step for step in plan["steps"]
                  if step["operation"] == "merge"]
        unset = [step["n"] for step in merges
                 if not assembly.step_keep(step)]
        stata_record = result.get("stata") or {}
        last = stata_record.get("final_run") or stata_record.get("check_run")
        # A keep rule typed from counts that the rules before it can
        # change is not saved on trust: this run counts with every rule
        # applied, and the answer says whether the counts still hold.
        problems = assembly.keep_problems(plan, last)
        blind = sorted(n for n, problem in problems.items()
                       if assembly.typed_before_count(problem))
        waiting = sorted(n for n in problems if n not in blind)
        save_to = None if unset or problems else self.save_path()
        lines = assembly.stata_run_lines(plan, Path(self.shown(do_path)),
                                         text,
                                         survey_id=survey, save_path=save_to,
                                         keys=result.get("keys") or [])
        if unset:
            lines += ["",
                      "  Step(s) " + ", ".join(str(n) for n in unset)
                      + " have no keep rule yet, so this is a check run. "
                      "Set each rule with set_merge_keep, then run again to "
                      "save."]
        elif problems:
            lines.append("")
            if blind:
                lines.append("  The keep rule(s) of step(s) "
                             + ", ".join(str(n) for n in blind)
                             + " were typed before Stata counted the step.")
            if waiting:
                lines.append("  The keep rule(s) of step(s) "
                             + ", ".join(str(n) for n in waiting)
                             + " were typed from counts that Stata has not "
                             "counted with the keep rules before them.")
            lines.append("  So this is a check run with every keep rule "
                         "applied. It shows the counts the rules must be "
                         "typed from, and saves nothing.")
        if not ui.gate_confirm(f"run {assembly.DO_NAME} in Stata", lines,
                               _eof_is_no(confirm)):
            self._record_decline(f"run {assembly.DO_NAME} in Stata")
            return ("the person at the keyboard did not confirm; Stata did "
                    "not run and nothing changed.")

        stata = stata_run.GuardedStata(self.root, exe,
                                       stata_dir=self.stata_dir)
        outcome = assembly._outcome_record(
            stata_run.run_do_file(stata, text, save_to=save_to, **folders),
            plan)
        record = dict(result.get("stata") or {})
        if save_to is None:
            record.update({"check_run": outcome, "final_run": None})
        else:
            record["final_run"] = outcome
        record["status"] = (("saved" if save_to else "checked")
                            if outcome["ok"] else "failed")
        result["stata"] = record
        result["saved"] = outcome["saved"] if outcome["ok"] else ""
        result["status"] = ({"saved": "assembled", "checked": "checked"}
                            .get(record["status"], "stata_failed"))
        rows, notes = assembly.screen(plan, outcome,
                                      result.get("keys") or [])
        result["rows"] = rows
        result["notes"] = notes
        result["review_reason"] = assembly.needs_review(result)
        assembly.write_reports(result, self.prep_dir)
        self._record(
            "assembly_do_ran", outcome="done" if outcome["ok"] else "failed",
            which_run="final run" if save_to else "check run",
            do_file=assembly.DO_NAME, do_sha256=outcome["do_sha256"],
            exit=outcome.get("exit"), r_codes=outcome.get("r_codes") or None,
            timed_out=True if outcome.get("timed_out") else None,
            failed_step=(outcome.get("last_step")
                         if not outcome["ok"] else None),
            steps=[{key: value for key, value in entry.items()}
                   for entry in outcome.get("steps") or []] or None,
            final=outcome.get("final"), saved=outcome.get("saved") or None,
            log=Path(outcome["log"]).name if outcome.get("log") else None,
            changed_outside_work=outcome.get("changed_outside_work"),
            readonly_applied=outcome.get("readonly_applied"))
        return _capped("\n".join(run_sentences(plan, outcome)))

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
        if name == "read_duplicate_rules":
            return self.read_duplicate_rules(str(args.get("dataset") or ""))
        if name == "read_duplicate_buckets":
            return self.read_duplicate_buckets(str(args.get("dataset") or ""))
        if name == "set_duplicate_bucket_ruling":
            return self.set_duplicate_bucket_ruling(
                str(args.get("dataset") or ""),
                str(args.get("bucket_id") or ""),
                str(args.get("type") or ""),
                str(args.get("confidence") or ""),
                str(args.get("reason") or ""), args.get("period_columns"),
                confirm=ui.ask)
        if name == "set_duplicate_rules":
            return self.set_duplicate_rules(str(args.get("dataset") or ""),
                                            args.get("rules"),
                                            str(args.get("nature") or ""),
                                            str(args.get("reason") or ""),
                                            confirm=ui.ask)
        # The gated verbs read the keyboard through ui.ask, the same door
        # the pack gate uses, so one place decides how a question is put.
        if name == "set_assembly_step":
            return self.set_assembly_step(str(args.get("action", "")),
                                          str(args.get("dataset") or ""),
                                          args.get("key"),
                                          args.get("position"),
                                          confirm=ui.ask,
                                          using_key=args.get("using_key"))
        if name == "set_merge_keep":
            return self.set_merge_keep(args.get("step"),
                                       args.get("keep") or "",
                                       confirm=ui.ask)
        if name == "write_assembly_do":
            return self.write_assembly_do(confirm=ui.ask)
        if name == "run_assembly_do":
            return self.run_assembly_do(confirm=ui.ask)
        return f"unknown tool: {name}"


# ---------------------------------------------------------------------------
# the Stata run, in pieces a test can call alone
# ---------------------------------------------------------------------------


def _eof_is_no(confirm):
    """A run with no keyboard is a no, and a no is a decision the log keeps."""
    def ask(prompt: str) -> str:
        try:
            return confirm(prompt)
        except EOFError:
            return ""
    return ask


def _do_file_folders(text: str) -> tuple[dict[str, str], str]:
    """(the do-file's expanded locals, the problem) for the guard.

    The folders are path_in_stata, where Stata reads the raw files, and
    path_prep, above the folder Stata saves in. Both are read from the
    template's locals, expanded the way Stata expands them. The problem
    is "" when each is defined once.
    """
    found, problem = template_locals.folders(text)
    if problem:
        return found, problem + ", the way the GLD template's locals do"
    return found, ""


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


def run_sentences(plan: dict, outcome: dict) -> list[str]:
    """The answer the agent reads after one Stata run.

    Whether the run succeeded, the counts of each step, the steps whose
    counts differ from the plan's, and where Stata saved the dataset.
    Counts, codes and paths only, never a value.
    """
    kind = "final run" if outcome.get("saves") else "check run"
    lines: list[str] = []
    if outcome.get("ok"):
        lines.append(f"Stata ran {assembly.DO_NAME} to the end ({kind}).")
    else:
        lines.append(f"Stata FAILED in the {kind}. "
                     + assembly.failure_sentence(plan, outcome))
        codes = outcome.get("r_codes") or []
        lines.append(f"exit {outcome.get('exit')} (informational). Error "
                     "codes: " + (", ".join(f"r({c})" for c in codes)
                                  or "none in the log") + ".")
        errors = outcome.get("error_lines") or []
        if errors:
            lines.append("The log lines that name the error:")
            lines += [f"  {line}" for line in errors]
    if outcome.get("master_rows") is not None:
        lines.append(f"  master {plan.get('master')}: "
                     f"{outcome['master_rows']} row(s)")
    keeps = assembly._keeps_used(outcome)
    for step in plan.get("steps") or []:
        counts = assembly.run_counts(outcome, step["n"])
        head = (f"  {step['n']}. {step['operation']} {step['input']} on "
                f"{assembly.key_cell(step)}")
        if not counts:
            lines.append(head + ": not run")
            continue
        if step["operation"] == "append":
            lines.append(head + f": {counts.get('added', '?')} row(s) added, "
                         f"{counts.get('rows', '?')} row(s) after it")
            continue
        keep = keeps.get(step["n"])
        lines.append(
            head + f" ({step.get('expected')}): _merge == 1: "
            f"{counts.get('merge1', '?')}, _merge == 2: "
            f"{counts.get('merge2', '?')}, _merge == 3: "
            f"{counts.get('merge3', '?')}, rows after the merge: "
            f"{counts.get('rows', '?')}, keep: "
            + (assembly.keep_text(keep) if keep else "not set")
            + f", rows after the keep rule: {counts.get('kept', '?')}")
        differ = assembly.expected_sentence(plan, step, outcome)
        if differ:
            lines.append("     " + differ)
    lines += ["  " + line for line
              in assembly.duplicate_rule_lines(plan, outcome)]
    lines += ["  " + line for line
              in duplicate_agent.stata_differences(plan, outcome)]
    final = outcome.get("final")
    if final:
        lines.append(f"The assembled dataset holds {final['rows']} row(s) and "
                     f"{final['columns']} column(s).")
    problems = assembly.keep_problems(plan, outcome)
    changed = [number for number, problem in problems.items()
               if problem["kind"] == "changed"]
    for number in changed:
        lines.append("CHANGED: " + assembly.changed_sentence(
            assembly._step_of(plan, number), problems[number]))
    # A rule typed before Stata counted its step: this run's counts of the
    # step hold, and the person types the rule again from them.
    blind = [number for number, problem in sorted(problems.items())
             if assembly.typed_before_count(problem)
             and assembly.counts_hold(plan, outcome, number)]
    for number in blind:
        lines.append("NOT COUNTED: " + assembly.blind_sentence(
            assembly._step_of(plan, number),
            assembly.run_counts(outcome, number)))
    if outcome.get("saves"):
        lines.append("saved: " + (outcome.get("saved")
                                  or "nothing was saved"))
    else:
        lines.append("The check run saves no dataset.")
        unset = [step["n"] for step in plan.get("steps") or []
                 if step["operation"] == "merge"
                 and not assembly.step_keep(step)]
        if outcome.get("ok") and unset:
            lines.append("Next: ask the person what to keep after step(s) "
                         + ", ".join(str(n) for n in unset)
                         + f" ({assembly.KEEP_FORMS}), and set each rule "
                         "with set_merge_keep.")
        elif outcome.get("ok") and (changed or blind):
            if changed:
                lines.append("Next: show the person the new counts of "
                             "step(s) " + ", ".join(str(n) for n in changed)
                             + ", ask again what to keep, and set each rule "
                             "with set_merge_keep. Then run run_assembly_do "
                             "again.")
            if blind:
                lines.append("Next: show the person the counts of step(s) "
                             + ", ".join(str(n) for n in blind)
                             + ", ask what to keep, and set each rule again "
                             "with set_merge_keep. Then run run_assembly_do "
                             "again to save.")
        elif outcome.get("ok") and not problems:
            lines.append("Every keep rule holds for these counts. Run "
                         "run_assembly_do again to save the assembled "
                         "dataset.")
    if outcome.get("changed_outside_work"):
        lines.append("CHANGED OUTSIDE WORK: "
                     + ", ".join(outcome["changed_outside_work"]))
    if outcome.get("log"):
        lines.append(f"log: {outcome['log']}")
    return lines


# ---------------------------------------------------------------------------
# the schemas
# ---------------------------------------------------------------------------

# The names this module adds to a chat. readiness_chat refuses every one
# of them in the readiness stage and answers with the pointer to prep.
TOOL_NAMES = ("read_classification", "read_assembly_plan",
              "describe_datasets", "measure_key", "explain_duplicates",
              "compare_columns", "measure_link", "set_assembly_step",
              "set_merge_keep", "write_assembly_do", "run_assembly_do",
              "read_duplicate_rules", "set_duplicate_rules",
              "read_duplicate_buckets", "set_duplicate_bucket_ruling")

# The five that stop and wait for a typed yes at the keyboard.
GATED_NAMES = ("set_assembly_step", "set_merge_keep", "write_assembly_do",
               "run_assembly_do", "set_duplicate_rules",
               "set_duplicate_bucket_ruling")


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
                "the key, the join and the expected cardinality of each "
                "step, the U datasets with no join and their measured "
                "reason (the plan is then incomplete), the measured key of "
                "every dataset, and whether assembly.do and the assembled "
                "dataset still match the plan."),
            "input_schema": {"type": "object", "properties": {},
                             "required": []},
        },
        {
            "name": "describe_datasets",
            "description": (
                "The columns of each dataset with their labels and types, "
                "whether a key may use each column and why, the role the "
                "key agent's model gave it in the identification universe, "
                "its flags, and the level and key the key step measured. "
                "Row and column counts only, never a data value."),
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
                "only, never a value. Free and local. The answer names each "
                "flagged column in flagged_columns. A flag never stops a "
                "column: only a measured fact blocks one, such as values "
                "with a fractional part."),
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
                "key column is missing or blank in them, which column of "
                "the key agent's identification universe not in the key "
                "yet would split the rest (in how many groups it varies and "
                "how many duplicates would remain, best first, at most 10), "
                "and in how many sampling units the duplicates sit. Counts "
                "only, never a value or a unit code. Free and local. The "
                "answer names each flagged key column. A flag never stops a "
                "column: only a measured fact blocks one."),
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
                "other a number, whether one side keeps leading zeros, how "
                "many distinct values the two sides share, and the flags of "
                "the two columns. Counts only, never a value. Free and "
                "local."),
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
                "leading zeros differ, the cardinality: 1:1, m:1, 1:m "
                "or m:m, and the flags of the key columns. The plan never "
                "makes an m:m join. Counts only, never a value. Free and "
                "local."),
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
                "takes a dataset out of the plan and marks it X (not "
                "relevant to GLD), and restore sets the join of a U dataset "
                "that has none (key for the master's columns, using_key for "
                "the dataset's), or puts back a dataset marked X, which then "
                "becomes U. The changed plan is measured first "
                "with counts only, every cardinality is measured again, and "
                "a change that makes any join m:m is refused. A change "
                "clears the keep rules. The person at the keyboard sees the "
                "measured plan and must type yes. Use only when the user "
                "explicitly asked for that change."),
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
            "name": "set_merge_keep",
            "description": (
                "Set what one merge keeps, after the person typed it: 3 "
                "keeps the matched rows only, 1 3 every row of the master, "
                "2 3 every row of the using file, and 1 2 3 every row. It "
                "rewrites assembly.do with keep if inlist(_merge, ...) "
                "after that merge. The person at the keyboard sees the "
                "counts of the last Stata run and the suggestion, and must "
                "type yes. Never choose the rule yourself."),
            "input_schema": {
                "type": "object",
                "properties": {
                    "step": {"type": "integer",
                             "description": "the number of a merge step"},
                    "keep": {"type": "string",
                             "description": "3, 1 3, 2 3 or 1 2 3, as the "
                                            "person typed it"},
                },
                "required": ["step", "keep"],
            },
        },
        {
            "name": "write_assembly_do",
            "description": (
                "Write or refresh assembly.do from the plan as it stands, "
                "with its keep rules. It writes one text file, runs nothing, "
                "and the person at the keyboard must type yes. Use it after "
                "a change to the plan."),
            "input_schema": {"type": "object", "properties": {},
                             "required": []},
        },
        {
            "name": "run_assembly_do",
            "description": (
                "The only Stata in this chat. Run assembly.do once in "
                "Stata and read the counts back from the log: whether the "
                "run succeeded, with the error code and Stata's error line; "
                "for each merge, the rows with _merge == 1, _merge == 2 and "
                "_merge == 3 and the rows after it; for each append, the "
                "rows it added; and the merges whose counts differ from "
                "what the plan expected. A key that is not unique in a 1:1 "
                "or m:1 merge stops Stata with r(459), and the answer names "
                "the step and the file. When every merge has a keep rule "
                "and every rule was typed from counts that still hold, "
                "Stata saves the assembled dataset in the survey's durable "
                "Work/harmonization-prep/assembly folder; otherwise it is a "
                "check run that saves "
                "nothing and names each step whose counts changed. It "
                "needs an assembly.do that matches the plan. "
                "The person at the keyboard must type yes. Never a value."),
            "input_schema": {"type": "object", "properties": {},
                             "required": []},
        },
        {
            "name": "read_duplicate_rules",
            "description": (
                "Read what the duplicate step found and the duplicate rules "
                "of each dataset: the best key, the duplicate rows, the "
                "nature the agent found, its reason, the rules with the "
                "rows each one drops, and the resolved key. Free and local. "
                "Names, counts and the model's words, never a value."),
            "input_schema": {"type": "object", "properties": {
                "dataset": {"type": "string",
                            "description": "one dataset; omit for all"}},
                "required": []},
        },
        {
            "name": "read_duplicate_buckets",
            "description": ("Read the v2 duplicate buckets: their measured "
                            "patterns, group and row counts, ruling, confidence "
                            "and reason. It returns no raw values."),
            "input_schema": {"type": "object", "properties": {
                "dataset": {"type": "string"}}, "required": []},
        },
        {
            "name": "set_duplicate_bucket_ruling",
            "description": ("Change one duplicate bucket ruling after a typed "
                            "yes. Code rechecks deletion safety and the assembly, "
                            "then refreshes the action map, reports and assembly.do."),
            "input_schema": {"type": "object", "properties": {
                "dataset": {"type": "string"},
                "bucket_id": {"type": "string"},
                "type": {"type": "string", "enum": list(
                    duplicate_agent.duplicate_buckets.TYPES)},
                "confidence": {"type": "string", "enum": ["sure", "unsure"]},
                "reason": {"type": "string"},
                "period_columns": {"type": "array", "items": {"type": "string"}}},
                "required": ["dataset", "bucket_id", "type", "confidence", "reason"]},
        },
        {
            "name": "set_duplicate_rules",
            "description": (
                "Change the duplicate rules of one dataset whose best key "
                "leaves duplicates. rules is a list, in the order they "
                "apply: drop_exact; add_to_key with columns; "
                "keep_most_complete with missing_tokens, missing_labels, "
                "missing_codes, date_column and panel_columns; "
                "add_sequence. The code applies them in memory, accepts them "
                "only when no duplicate of the resolved key remains, and "
                "measures the plan again. The person at the keyboard sees "
                "the counts and must type yes. Use only when the user asked "
                "for that change."),
            "input_schema": {"type": "object", "properties": {
                "dataset": {"type": "string"},
                "rules": {"type": "array", "items": {
                    "type": "object", "properties": {
                        "rule": {"type": "string",
                                 "enum": list(duplicate_agent.RULES)}},
                    "required": ["rule"]}},
                "nature": {"type": "string"},
                "reason": {"type": "string"}},
                "required": ["dataset", "rules"]},
        },
    ]
