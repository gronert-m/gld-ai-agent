#!/usr/bin/env python3
"""Summarize one remote run result into a small brief.md.

    python3 digest.py runs/results/20260910-224505-harmonization-prep

The watcher calls write_brief() on every result before it commits, so
each result arrives pre-summarized. A person (or the Mac's chat agent)
reads brief.md first and opens console.log only when the brief points
at a problem.

The brief reads its facts in this order:

  1. status.json: id, machine, command, exit code, refusal, times,
     and the billable consent the run carried.
  2. The run's own report files in JSON form: doc_check_screen.json
     (the doc state word), proposed_actions.json (pending actions),
     variable_completeness.json (unresolved counts, both the flat
     and the per-dataset layout), dataset_relationships.json
     (issues), assembly_verification.json, merge_investigations.json,
     dataset_interpretation.json, variable_applicability.json
     (the finalized file's membership section gives accepted,
     reopened, and not-used counts; the older one-shot shape gives
     accepted against unmatched), and assembly_agent.json (the
     status; a three-phase session summary adds files kept, links
     proven, and concepts pinned, the older shape the hypothesis
     count).
     Default prep uses relationship-classification.json for dataset and
     relationship counts. It does not summarize prior assembly or matches.
     Explicit assembly runs use relationship-agent.json for
     planning, assembly-manifest.json for published output counts, and
     assembled-applicability.json for each output's matching status.
     Intermediate and legacy mappings cannot replace a failed current pass.
  3. console.log, only for the stable lines the reports do not carry:
     "Data check for <survey>: <STATE>", "Doc check for <survey>:
     <STATE>", "readiness: <verdict>", and the first error line after
     the "--- stderr ---" marker.

data_check.json is not on the watcher's artifact list, on purpose:
the data-check line of the brief comes from the console line and from
data_check.md, so the artifact list does not grow for the digest.

The artifact folder is copied BY NAME from the whole survey tree, so
it can hold files an earlier run wrote. shutil.copy2 keeps the source
file's date, and status.json records when this run started and
finished. The brief compares the two and labels every file "this
run", "from an earlier run", or "dates rewritten" (a git checkout or
a sync client stamped a new date after the run; freshness cannot be
judged). Headline numbers come ONLY from files this run wrote.

A refused request writes no console.log at all. The brief then reports
the refusal from status.json and does not treat the missing log as a
fault. The digest reads local files only and never runs git.

The watcher also writes watcher.log into the result folder. It holds
the watcher's own lines around this run: the tick start, the pull
output, and the watcher lines for this request. The watcher writes it
before git add, so it holds no output of git add, commit, or push. It
never holds the pipeline output. console.log holds that. The brief
takes no facts from it. When the run timed
out, failed, was refused, exited nonzero, or recorded no exit code,
the brief quotes its last 40 lines, because the reason can be there
and not in console.log. A clean exit-0 run gets one pointer line.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from run_progress import is_active

# The report files whose numbers the brief may quote.
HEADLINE_JSON_NAMES = ("doc_check_screen.json", "proposed_actions.json",
                       "variable_completeness.json",
                       "dataset_relationships.json",
                       "assembly_verification.json",
                       "merge_investigations.json",
                       "dataset_interpretation.json",
                       "variable_applicability.json",
                       "assembly_agent.json",
                       "relationship-classification.json",
                       "relationship-agent.json",
                       "assembly-manifest.json", "assembly-stata.json",
                       "assembled-applicability.json")
RELATIONSHIP_REPORTS = frozenset({"relationship-agent.json",
                                 "assembly-manifest.json", "assembly-stata.json",
                                 "assembled-applicability.json"})

# The digest's own outputs and the watcher's bookkeeping files. They
# are not "files that rode back" and stay out of the file lists.
OWN_FILES = ("status.json", "console.log", "console.local.log",
             "brief.md", "watcher.log", "watcher.local.log", "progress.local.json")

# The watcher's record of one run, and how many of its last lines a
# brief quotes when the run went wrong.
WATCHER_LOG_NAME = "watcher.log"
WATCHER_LINES_QUOTED = 40

# A file dated up to this many seconds outside the run window still
# counts as this run's: some filesystems keep dates in 2-second
# steps. The window is tight on purpose. The watcher copies the
# artifacts BEFORE it stamps finished_at, and copy2 keeps the source
# file's date, so a genuine copy always dates inside the run. A date
# later than that means a git checkout or a sync client re-stamped
# the file, and even a pull one minute after the run must read as
# "dates rewritten", not as fresh.
CLOCK_SLACK_SECONDS = 5


def _parse_when(value) -> float | None:
    """An ISO timestamp from status.json, as an epoch number."""
    try:
        return datetime.fromisoformat(str(value)).timestamp()
    except (TypeError, ValueError):
        return None


def _load_json(path: Path):
    """The parsed file, or None when it is missing or half-written."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _survey_name(status: dict) -> str:
    """The survey folder's name, from the recorded command line.

    The watcher builds every command as [python, script, survey,
    flags...], so the survey is the third element. The path may be a
    Windows path read on a Mac, so the split handles both separators.
    """
    command = status.get("command") or []
    if len(command) >= 3 and not str(command[2]).startswith("-"):
        path = str(command[2]).replace("\\", "/").rstrip("/")
        return path.rsplit("/", 1)[-1]
    return ""


def _command_name(status: dict) -> str:
    """The requested command, parsed from the run id.

    Run ids look like 20260910-224505-harmonization-prep: a stamp,
    then the command. A stem that does not fit falls back to the
    launcher script's name.
    """
    run_id = str(status.get("id") or "")
    parts = run_id.split("-", 2)
    if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit():
        return parts[2]
    command = status.get("command") or []
    if len(command) >= 2:
        return Path(str(command[1])).stem
    return "(unknown command)"


def _duration(status: dict) -> str:
    started = _parse_when(status.get("started_at"))
    finished = _parse_when(status.get("finished_at"))
    if started is None or finished is None or finished < started:
        return ""
    seconds = int(finished - started)
    if seconds < 60:
        return f"{seconds}s"
    return f"{seconds // 60}m {seconds % 60}s"


def timeout_reason(status: dict) -> str:
    """Recognize current timeout records and the old refused-shaped ones."""
    if status.get("timed_out"):
        return str(status.get("error") or "the run exceeded its time limit")
    legacy = str(status.get("refused") or "")
    if legacy.startswith("still running after ") and legacy.endswith("; killed"):
        return legacy
    return ""


def _freshness(path: Path, started: float | None,
               finished: float | None) -> str:
    """'this run', 'earlier', or 'unknown' for one carried-back file."""
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return "unknown"
    if started is None:
        return "unknown"
    if mtime < started - CLOCK_SLACK_SECONDS:
        return "earlier"
    if finished is not None and \
            mtime > finished + CLOCK_SLACK_SECONDS:
        return "unknown"
    return "this run"


def _carried_files(result_dir: Path) -> list[Path]:
    """Every file that rode back beside the watcher's own files."""
    out = []
    for path in sorted(result_dir.rglob("*")):
        if path.is_file() and path.name not in OWN_FILES:
            out.append(path)
    return out


def _console_facts(console: str) -> dict:
    """The stable lines of console.log, keyed by what they state.

    The last occurrence wins: when a step runs twice, the newer state
    is the one that stands.
    """
    facts: dict = {}
    lines = console.splitlines()
    for line in lines:
        text = line.strip()
        if text.startswith("Data check for ") and ": " in text:
            facts["data"] = text
        elif text.startswith("Doc check for ") and ": " in text:
            facts["doc"] = text
        elif text.startswith("readiness: "):
            facts["readiness"] = text
    for index, line in enumerate(lines):
        if line.strip() == "--- stderr ---":
            for later in lines[index + 1:]:
                if later.strip():
                    facts["first_error"] = later.strip()
                    break
            break
    if "first_error" not in facts:
        for line in reversed(lines):
            if line.strip():
                facts["last_line"] = line.strip()
                break
    return facts


def _unresolved_count(data: dict):
    """The unresolved count from either completeness layout.

    A per-dataset file carries counts at the top. The flat
    single-dataset file under metadata/ carries them under
    summary.counts.
    """
    for holder in (data, data.get("summary") or {}):
        counts = holder.get("counts")
        if isinstance(counts, dict) and "unresolved" in counts:
            return counts.get("unresolved")
    return None


def _headline_lines(fresh_reports: list[tuple[Path, dict]], *,
                    relationship_first: bool = False,
                    classification_only: bool = False) -> list[str]:
    """One sentence per headline number, from this run's files only."""
    lines: list[str] = []
    unresolved_total = 0
    unresolved_files = 0
    relationship_first = relationship_first or any(
        path.name in RELATIONSHIP_REPORTS for path, _ in fresh_reports)
    classification_only = classification_only or any(
        path.name == "relationship-classification.json" for path, _ in fresh_reports)
    if classification_only:
        fresh_reports = [(path, data) for path, data in fresh_reports if path.name not in {
                "dataset_relationships.json", "assembly_verification.json",
                "merge_investigations.json", "dataset_interpretation.json",
                "variable_applicability.json", "assembly_agent.json",
                *RELATIONSHIP_REPORTS}]
    for path, data in fresh_reports:
        if path.name != "variable_completeness.json":
            continue
        if "assembled-applicability" in path.parts:
            continue  # These describe outputs, not another set of raw label gaps.
        count = _unresolved_count(data)
        if isinstance(count, int):
            unresolved_total += count
            unresolved_files += 1
    if unresolved_files:
        lines.append(f"- {unresolved_total} unresolved label(s) across "
                     f"{unresolved_files} dataset file(s).")
    for path, data in fresh_reports:
        if relationship_first and path.name in {
                "variable_applicability.json", "assembly_agent.json",
                "dataset_interpretation.json"}:
            # The aggregate below records the current per-output result, even
            # when failed. Old raw mappings and intermediate matches cannot
            # substitute for a failed or invalidated final matching pass.
            continue
        if path.name == "doc_check_screen.json" and data.get("state"):
            lines.append(f"- Doc check screen state: {data['state']}.")
        elif path.name == "proposed_actions.json":
            actions = data.get("actions")
            if isinstance(actions, list):
                lines.append(f"- {len(actions)} proposed document "
                             "action(s).")
        elif path.name == "dataset_relationships.json":
            issues = data.get("issues")
            if isinstance(issues, list):
                lines.append(f"- {len(issues)} dataset relationship "
                             "issue(s).")
        elif path.name == "assembly_verification.json":
            lines.append("- " + _verification_phrase(data))
        elif path.name == "merge_investigations.json":
            phrase = _investigations_phrase(data)
            if phrase:
                lines.append("- " + phrase)
        elif path.name == "dataset_interpretation.json":
            phrase = _interpretation_phrase(data)
            if phrase:
                lines.append("- " + phrase)
        elif path.name == "variable_applicability.json":
            phrase = _applicability_phrase(data)
            if phrase:
                lines.append("- " + phrase)
        elif path.name == "assembly_agent.json":
            phrase = _agent_phrase(data)
            if phrase:
                lines.append("- " + phrase)
        elif path.name == "relationship-classification.json":
            lines.extend(_classification_lines(data))
        elif path.name == "relationship-agent.json":
            lines.extend(_relationship_lines(data))
        elif path.name == "assembly-stata.json":
            status = data.get("status", "unknown")
            description = {"verified": "ran in Stata and matched the Python outputs",
                           "generated": "do-file generated; Stata has not verified it",
                           "failed": "generation or verification failed",
                           "not_run": "no current Stata verification"}.get(status, "unknown verification state")
            lines.append(f"- Stata assembly: {status}; {description}.")
        elif path.name == "assembly-manifest.json":
            lines.extend(_assembly_lines(data))
        elif path.name == "assembled-applicability.json":
            lines.extend(_assembled_applicability_lines(data))
    return lines


def _classification_lines(data: dict) -> list[str]:
    status = data.get("status", "unknown")
    line = f"- Relationship classification: {status}."
    classification = data.get("classification")
    if status in {"classified", "needs_review"} and isinstance(classification, dict):
        datasets = classification.get("datasets")
        relationships = classification.get("relationships")
        if isinstance(datasets, list) and isinstance(relationships, list):
            line += f" {len(datasets)} dataset(s), {len(relationships)} relationship(s) described."
    lines = [line + " Classification only; a person decides the assembly approach."]
    if status in {"classified", "needs_review"} and isinstance(classification, dict):
        judgment = classification.get("overall_judgment")
        if isinstance(judgment, dict) and isinstance(judgment.get("classification"), str):
            lines.append("- Overall relationship: " + judgment["classification"].replace("_", " ") + ".")
        if classification.get("schema_version") == 2:
            releases = classification.get("release_relationships", [])
            groups = classification.get("relationships", [])
            findings = classification.get("shared_variable_findings", [])
            if all(isinstance(items, list) for items in (releases, groups, findings)):
                masters = sum(isinstance(group.get("master_recommendation"), dict)
                              and bool(group["master_recommendation"].get("file"))
                              for group in groups if isinstance(group, dict))
                differences = sum(item.get("status") == "different" for item in findings if isinstance(item, dict))
                unverified = sum(item.get("status") == "unverified" for item in findings if isinstance(item, dict))
                review = sum(item.get("recommendation") == "review" for item in findings if isinstance(item, dict))
                lines.append(f"- File review: {len(releases)} release flag(s); {masters} advisory master(s). "
                             f"Shared variables: {differences} differing, {unverified} unverified, {review} requiring review "
                             "(counts may overlap).")
    return lines


def _issue_suffix(data: dict) -> str:
    issues = data.get("issues")
    if not isinstance(issues, list) or not issues:
        return ""
    return f" {len(issues)} issue(s) recorded."


def _relationship_lines(data: dict) -> list[str]:
    status = data.get("status")
    if not status:
        return []
    line = f"- Relationship planner: {status}."
    if status == "plan_ready":
        line += " Plan measured; assembly is a separate step."
    lines = [line + _issue_suffix(data)]
    plan = data.get("plan")
    if isinstance(plan, dict) and isinstance(plan.get("files"), list):
        files = plan["files"]
        counts = {decision: sum(isinstance(f, dict) and f.get("disposition") == decision
                                for f in files)
                  for decision in ("include", "exclude", "unresolved")}
        lines.append(f"- File decisions: {counts['include']} included, "
                     f"{counts['exclude']} excluded, {counts['unresolved']} unresolved.")
    if isinstance(plan, dict) and isinstance(plan.get("groups"), list):
        lines.append(f"- {len(plan['groups'])} named assembly group(s) proposed.")
    return lines


def _assembly_lines(data: dict) -> list[str]:
    status = data.get("status")
    if not status:
        return []
    outputs = data.get("outputs")
    if status != "assembled" or not isinstance(outputs, list):
        return [f"- Assembly: {status}; no completed publication confirmed."
                + _issue_suffix(data)]
    lines = [f"- Assembly: assembled, {len(outputs)} output dataset(s) published."]
    for output in outputs:
        if not isinstance(output, dict):
            continue
        rows, columns = output.get("rows"), output.get("columns")
        details = []
        if type(rows) is int:
            details.append(f"{rows:,} rows")
        if isinstance(columns, list):
            details.append(f"{len(columns)} columns")
        if details:
            lines.append(f"- Assembled output {output.get('id', '(unnamed)')}: "
                         + ", ".join(details) + ".")
    return lines


def _assembled_applicability_lines(data: dict) -> list[str]:
    status = data.get("status")
    if not status:
        return []
    outputs = data.get("outputs")
    outputs = outputs if isinstance(outputs, list) else []
    complete = (sum(isinstance(o, dict) and o.get("status") == "complete" for o in outputs)
                if status in {"complete", "partial"} else 0)
    line = f"- Matching assembled outputs: {status}"
    if outputs:
        line += f", {complete}/{len(outputs)} output(s) completed"
    lines = [line + "." + _issue_suffix(data)]
    for output in outputs:
        if not isinstance(output, dict):
            continue
        state = output.get("status") or "unknown"
        display_state = (f"not current (aggregate {status})"
                         if state == "complete" and status not in {"complete", "partial"}
                         else state)
        line = f"- Output matching {output.get('id', '(unnamed)')}: {display_state}"
        # Counts left in an invalidated output are historical, not usable matches.
        if status in {"complete", "partial"} and state == "complete":
            counts = output.get("counts")
            if isinstance(counts, dict):
                details = [f"{counts[key]} {label}" for key, label in
                           (("closed", "matched"), ("provisional", "uncertain"),
                            ("open", "without a match")) if type(counts.get(key)) is int]
                if details:
                    line += "; " + ", ".join(details) + " GLD concept(s)"
        lines.append(line + ".")
    if status in {"complete", "partial"} and complete:
        lines.append("- GLD matches are proposals for review, not completed harmonization.")
    return lines


def _verification_phrase(data: dict) -> str:
    """The assembly verification outcome, counted additively.

    The verified steps keep their number even when a later step failed
    or the run timed out, so the brief never hides work that did
    complete.
    """
    steps = data.get("steps")
    verified = len(steps) if isinstance(steps, list) else 0
    outcome = str(data.get("outcome") or "")
    phrase = f"Assembly verification: {verified} step(s) verified"
    if outcome == "failed":
        phrase += ", 1 failed"
    elif outcome == "timed_out":
        phrase += ", then not verified: timed out"
    elif outcome == "error":
        phrase += "; the runner failed"
    elif outcome == "no_sentinel":
        phrase += "; the do-file printed no VERIFY line"
    return phrase + "."


def _investigations_phrase(data: dict) -> str:
    """The merge investigations, counted per pair.

    A pair is verified when any hypothesis outcome is "verified",
    dead-ended when every recorded hypothesis is "dead_end", and open
    otherwise. The counts are additive: a verified pair stays counted
    beside an open one. An empty record returns "" and the brief says
    nothing, because a sidecar with no investigations is not news.
    """
    pairs = data.get("investigations")
    if not isinstance(pairs, list) or not pairs:
        return ""
    verified = dead = open_count = 0
    for pair in pairs:
        if not isinstance(pair, dict):
            continue
        hypotheses = pair.get("hypotheses")
        outcomes = [h.get("outcome") for h in hypotheses
                    if isinstance(h, dict)] \
            if isinstance(hypotheses, list) else []
        if "verified" in outcomes:
            verified += 1
        elif outcomes and all(o == "dead_end" for o in outcomes):
            dead += 1
        else:
            open_count += 1
    total = verified + dead + open_count
    if total == 0:
        return ""
    parts = []
    if verified:
        parts.append(f"{verified} verified")
    if dead:
        parts.append(f"{dead} dead-ended")
    if open_count:
        parts.append(f"{open_count} open")
    return (f"Merge investigations: {total} pair(s), "
            + ", ".join(parts) + ".")


def _interpretation_phrase(data: dict) -> str:
    """The interpretation outcome, counted from the measured results.

    A proposal counts as confirmed or rejected only when its own
    measured outcome says so; a proposal the measurement never reached
    stays in the total alone. An empty record returns "" and the brief
    says nothing, because a sidecar with no proposals is not news.
    """
    proposals = data.get("hypotheses")
    if not isinstance(proposals, list):
        proposals = data.get("proposals")
    if not isinstance(proposals, list) or not proposals:
        return ""
    confirmed = rejected = 0
    for item in proposals:
        if not isinstance(item, dict):
            continue
        outcome = str(item.get("outcome") or "")
        if outcome == "confirmed":
            confirmed += 1
        elif outcome in ("rejected", "dead_end"):
            rejected += 1
    return (f"Interpretation: {len(proposals)} proposal(s), {confirmed} "
            f"confirmed by measurement, {rejected} rejected.")


def _applicability_count(data: dict, key: str, list_name: str):
    """One applicability count, from either layout.

    A counts dict entry wins. When the file carries no counts dict,
    the length of the named top-level list stands in. None means the
    file holds neither, and the caller decides what that means.
    """
    counts = data.get("counts")
    if isinstance(counts, dict) and isinstance(counts.get(key), int):
        return counts[key]
    section = data.get(list_name)
    if isinstance(section, list):
        return len(section)
    return None


def _applicability_phrase(data: dict) -> str:
    """The applicability outcome, from either era of the file.

    A finalized file carries a "membership" dict, and the phrase then
    gives the accepted, reopened, and not-used counts. A file without
    that dict is read the build-one way: accepted concepts against
    unmatched. Zero counts still render, because a pass that accepted
    nothing is news. A record with no readable count returns "" and
    the brief says nothing.
    """
    membership = data.get("membership")
    if isinstance(membership, dict):
        return _final_applicability_phrase(data, membership)
    accepted = _applicability_count(data, "accepted", "acceptances")
    unmatched = _applicability_count(data, "unmatched", "unmatched")
    if accepted is None and unmatched is None:
        return ""
    return (f"Applicability: {accepted or 0} concept(s) accepted, "
            f"{unmatched or 0} unmatched.")


def _final_applicability_phrase(data: dict, membership: dict) -> str:
    """The finalized file's counts: accepted, reopened, not used.

    Accepted is closed plus provisional from the counts dict; when
    either number is missing, the concept list's statuses stand in.
    Reopened falls back to the membership's reopened_out_of_assembly
    list, not used to the not_used dict. A half-shaped file with no
    readable count returns "" and the brief says nothing.
    """
    counts = data.get("counts")
    counts = counts if isinstance(counts, dict) else {}

    accepted = None
    closed = counts.get("closed")
    provisional = counts.get("provisional")
    if isinstance(closed, int) and isinstance(provisional, int):
        accepted = closed + provisional
    else:
        concepts = data.get("concepts")
        if isinstance(concepts, list):
            accepted = sum(1 for c in concepts if isinstance(c, dict)
                           and c.get("status") in ("closed",
                                                   "provisional"))

    reopened = counts.get("reopened")
    if not isinstance(reopened, int):
        reopened_list = membership.get("reopened_out_of_assembly")
        reopened = len(reopened_list) \
            if isinstance(reopened_list, list) else None

    not_used = counts.get("not_used")
    if not isinstance(not_used, int):
        pool = data.get("not_used")
        not_used = sum(len(v) for v in pool.values()
                       if isinstance(v, list)) \
            if isinstance(pool, dict) else None

    if accepted is None and reopened is None and not_used is None:
        return ""
    return (f"Applicability: {accepted or 0} concept(s) accepted, "
            f"{reopened or 0} reopened out of the assembly, "
            f"{not_used or 0} variable(s) not used.")


def _agent_phrase(data: dict) -> str:
    """The assembly agent outcome, from either era of the file.

    A three-phase session record (it carries a relevance, pins, or
    phases key) reads as the status plus the phase results: files
    kept, links proven, concepts pinned. A build-one record reads as
    the status and the hypothesis count. A record with no status
    returns "" and the brief says nothing.
    """
    status = str(data.get("status") or "").strip()
    if not status:
        return ""
    head = f"Assembly agent: {status.replace('_', ' ')}"
    proven = _hypothesis_count(data)
    if not any(key in data for key in ("relevance", "pins", "phases")):
        return f"{head}, {proven} hypothesis(es)."
    parts = []
    kept = _kept_file_count(data.get("relevance"))
    if kept is not None:
        parts.append(f"{kept} file(s) kept")
    parts.append(f"{proven} link(s) proven")
    pinned = _pinned_concept_count(data.get("pins"))
    if pinned is not None:
        parts.append(f"{pinned} concept(s) pinned")
    return head + ", " + ", ".join(parts) + "."


def _hypothesis_count(data: dict) -> int:
    """The accepted hypotheses: the submission's list first, then a
    top-level list. Each accepted hypothesis is one proven link."""
    submission = data.get("submission")
    hypotheses = submission.get("hypotheses") \
        if isinstance(submission, dict) else None
    if not isinstance(hypotheses, list):
        hypotheses = data.get("hypotheses")
    return len(hypotheses) if isinstance(hypotheses, list) else 0


def _kept_file_count(relevance) -> int | None:
    """The phase 1 result: how many files enter the assembly.

    A keep ruling and a bridge ruling both count, because a bridge
    file is kept to link the others. The keep and bridge lists win;
    the files list with its per-file rulings stands in. None means
    no ruling is readable, and the phrase skips the part.
    """
    if not isinstance(relevance, dict):
        return None
    keep = relevance.get("keep")
    bridge = relevance.get("bridge")
    if isinstance(keep, list) and isinstance(bridge, list):
        return len(keep) + len(bridge)
    files = relevance.get("files")
    if isinstance(files, list):
        return sum(1 for f in files if isinstance(f, dict)
                   and f.get("ruling") in ("keep", "bridge"))
    return None


def _pinned_concept_count(pins) -> int | None:
    """The phase 3 result: how many concepts ended pinned.

    The agent's pins and the pass-through pins both count, because
    both name one column of the assembled output. None means no pin
    record is readable, and the phrase skips the part.
    """
    if not isinstance(pins, dict):
        return None
    total = None
    for key in ("pinned", "pass_through"):
        section = pins.get(key)
        if isinstance(section, list):
            total = (total or 0) + len(section)
    return total


def build_brief(result_dir: Path) -> str:
    """The whole brief for one runs/results/<id> folder, as text."""
    result_dir = Path(result_dir)
    status = _load_json(result_dir / "status.json")
    if not isinstance(status, dict):
        return (f"# Brief: {result_dir.name}\n\n"
                "This result has no readable status.json. The run is "
                "incomplete or still in progress.\n")
    if is_active(status):
        return (f"# Brief: {result_dir.name}\n\n"
                f"The run was {status['state'].replace('_', ' ')} at its last "
                f"update ({status.get('updated_at', 'time unavailable')}). "
                "A final result has not been recorded. Silence alone does not "
                "prove it is stuck.\n")

    started = _parse_when(status.get("started_at"))
    finished = _parse_when(status.get("finished_at"))
    command = _command_name(status)
    survey = _survey_name(status)
    machine = str(status.get("machine") or "an unknown machine")
    exit_code = status.get("exit_code")
    timed_out = timeout_reason(status)
    refused = status.get("refused") if not timed_out else None
    error_reason = status.get("error")

    console_path = result_dir / "console.log"
    console = ""
    if console_path.exists():
        try:
            console = console_path.read_text(encoding="utf-8",
                                             errors="replace")
        except OSError:
            console = ""
    facts = _console_facts(console)

    # Sort every carried-back file by freshness, and parse the fresh
    # report JSONs for the headline numbers.
    files: dict[str, list[Path]] = {"this run": [], "earlier": [],
                                    "unknown": []}
    fresh_reports: list[tuple[Path, dict]] = []
    unreadable: list[Path] = []
    for path in _carried_files(result_dir):
        label = _freshness(path, started, finished)
        files[label].append(path)
        if label == "this run" and path.name in HEADLINE_JSON_NAMES:
            data = _load_json(path)
            if isinstance(data, dict):
                fresh_reports.append((path, data))
            else:
                unreadable.append(path)

    lines: list[str] = [f"# Brief: {result_dir.name}", ""]

    # The verdict line. mailbox_status quotes it, so it stands alone.
    subject = f"{command} on {survey}" if survey else command
    if status.get("state") == "interrupted":
        lines.append(f"{subject}: INTERRUPTED on {machine}. {error_reason or 'No final result was recorded.'}")
    elif timed_out:
        lines.append(f"{subject}: TIMED OUT on {machine}. {timed_out}.")
    elif error_reason:
        lines.append(f"{subject}: FAILED on {machine}. {error_reason}")
    elif refused:
        lines.append(f"{subject}: refused on {machine}. {refused}")
    elif exit_code == 0:
        word = facts.get("readiness", "")
        tail = f" ({word})" if word else ""
        lines.append(f"{subject}: exit 0 on {machine}.{tail}")
    elif exit_code is not None:
        lines.append(f"{subject}: FAILED with exit code {exit_code} "
                     f"on {machine}.")
    else:
        lines.append(f"{subject}: incomplete on {machine}; "
                     "no exit code was recorded.")
    when = str(status.get("started_at") or "")[:16].replace("T", " ")
    took = _duration(status)
    if when:
        lines.append(f"Started {when} UTC"
                     + (f", took {took}." if took else "."))
    if status.get("billable_ok"):
        lines.append("The request carried billable consent for: "
                     + ", ".join(status["billable_ok"]) + ".")
    lines.append("")

    # The state words, exactly as the pipeline printed or wrote them.
    state_lines = [facts[key] for key in ("data", "doc", "readiness")
                   if key in facts]
    if state_lines:
        lines.append("## State words")
        lines += [f"- {text}" for text in state_lines]
        lines.append("")

    current_names = {path.name for path in files["this run"]}
    headline = _headline_lines(
        fresh_reports,
        classification_only=(status.get("prep_mode") == "classification"
                             or "relationship-classification.json" in current_names),
        relationship_first=bool(current_names & (RELATIONSHIP_REPORTS | {"relationship-plan.json"})))
    if headline:
        lines.append("## Headline numbers")
        lines.append("The numbers come only from files this run wrote.")
        lines += headline
        lines.append("")

    if timed_out:
        lines.append("## Run stopped before completion")
        lines.append("The command started but did not complete. Some steps "
                     "may have run; review the available reports and log "
                     "before retrying.")
        lines.append("Partial console output is preserved in console.log."
                     if console else "No partial console output was captured.")
        lines.append("")
    elif refused:
        lines.append("## Why nothing ran")
        lines.append("The watcher refused the request before running "
                     "anything, so there is no console log.")
        lines.append(f"Reason: {refused}")
        lines.append("")
    elif error_reason or exit_code not in (0, None):
        lines.append("## Error")
        if error_reason:
            lines.append(f"Reason: {error_reason}")
        error = facts.get("first_error") or facts.get("last_line")
        if error:
            lines.append("First error line from the console:")
            lines.append(f"    {error}")
        else:
            lines.append("The console log holds no error line. Read "
                         "console.log in full.")
        lines.append("")

    clean = (not timed_out and not error_reason and not refused
             and exit_code == 0)
    lines += _watcher_log_section(result_dir, clean)

    any_files = any(files.values())
    if any_files:
        lines.append("## Files that rode back")
        if files["this run"]:
            lines.append("This run wrote:")
            lines += _file_list(files["this run"], result_dir)
        if files["earlier"]:
            lines.append("From an earlier run (the numbers above "
                         "exclude these):")
            lines += _file_list(files["earlier"], result_dir)
        if files["unknown"]:
            lines.append("Dates rewritten after the run; age unknown "
                         "(the numbers above exclude these):")
            lines += _file_list(files["unknown"], result_dir)
        lines.append("")
    if unreadable:
        lines.append("These report files did not parse; they may be "
                     "half-written:")
        lines += _file_list(unreadable, result_dir)
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def _watcher_log_section(result_dir: Path, clean: bool) -> list[str]:
    """The brief's lines about watcher.log, with a blank line after.

    A clean run gets one pointer line. Any other run gets a section
    that quotes the last lines in a fenced block. The fence is longer
    than the longest run of backticks in the quote, so a log line
    cannot close it early.
    """
    path = result_dir / WATCHER_LOG_NAME
    if not path.is_file():
        missing = ("The result folder held no watcher.log when this "
                   "brief was written.")
        if clean:
            return [missing, ""]
        return ["## Watcher log for this run", missing, ""]
    if clean:
        return ["The watcher log for this run is in watcher.log.", ""]
    lines = ["## Watcher log for this run"]
    try:
        entries = path.read_text(encoding="utf-8",
                                 errors="replace").splitlines()
    except OSError:
        return lines + ["watcher.log exists but cannot be read.", ""]
    if not entries:
        return lines + ["watcher.log is empty.", ""]
    quoted = entries[-WATCHER_LINES_QUOTED:]
    if len(quoted) < len(entries):
        lines.append(f"The last {len(quoted)} of {len(entries)} lines "
                     "of watcher.log, the watcher's own record of this "
                     "run:")
    else:
        lines.append(f"All {len(quoted)} line(s) of watcher.log, the "
                     "watcher's own record of this run:")
    longest = 0
    for entry in quoted:
        run = 0
        for char in entry:
            run = run + 1 if char == "`" else 0
            longest = max(longest, run)
    fence = "`" * max(3, longest + 1)
    lines.append(fence)
    lines += quoted
    lines.append(fence)
    lines.append("")
    return lines


def _file_list(paths: list[Path], result_dir: Path,
               cap: int = 40) -> list[str]:
    shown = [f"- {p.relative_to(result_dir).as_posix()}"
             for p in paths[:cap]]
    if len(paths) > cap:
        shown.append(f"- and {len(paths) - cap} more.")
    return shown


def write_brief(result_dir: Path) -> Path:
    """Write brief.md into the result folder and return its path."""
    result_dir = Path(result_dir)
    path = result_dir / "brief.md"
    path.write_text(build_brief(result_dir), encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", nargs="+",
                        help="One or more runs/results/<id> folders.")
    parser.add_argument("--stdout", action="store_true",
                        help="Print each brief instead of writing "
                             "brief.md.")
    args = parser.parse_args(argv)
    bad = 0
    for name in args.results:
        folder = Path(name)
        if not folder.is_dir():
            print(f"no result folder at {folder}", file=sys.stderr)
            bad += 1
            continue
        if args.stdout:
            print(build_brief(folder))
        else:
            print(f"brief written: {write_brief(folder)}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
