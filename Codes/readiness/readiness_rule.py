"""The one readiness rule: is a survey ready for harmonization-prep?

Three places ask this question, and all three call decide_readiness:

  * the readiness chat, through assess_readiness;
  * the harmonization-prep gate;
  * the closing lines of harmonization-readiness.

Before this module, each place had its own rule. The chat counted any
active waiver and read report rows. Prep read only the last state word of
each run log. So the chat could say "ready" while prep refused the same
survey. One function now decides, and every caller prints its reasons.

A survey is ready when three things are true:

  1. The last data-check run says OK, and the last doc check says PROCEED.
  2. The last doc check left no classified document unfiled.
  3. The waivers that the last doc check applied are still the active
     waivers. A waiver counts only where a check applies it: the doc
     check applies a waiver to a file directly in Doc. data-check reads
     no waiver, so a waiver on a data file settles nothing.

The module writes nothing. It never reads readiness_assessment.json or
any other saved verdict. It reads the two run logs, waivers.json and the
names of the files directly in Doc. The doc check's own waiver functions
hash the waived files directly in Doc, which is the only file content
that this module causes to be read.

It never imports run_harmonization_prep or survey_tools: prep imports
survey_tools, so either import would make a cycle.
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

import runlog

# The clean top-line state each check logs on a run entry. Different words,
# because the two screens grew their own vocabulary before prep needed to
# compare them: data-check says OK, doc-review says PROCEED.
CLEAN_STATE = {"data": "OK", "doc": "PROCEED"}
CHECK_NAME = {"data": "Data check", "doc": "Doc check"}

# What each open data-check count means, spoken as one item. data-check
# writes these keys into the "stops" field of its run entry.
DATA_STOP_WORDS = {
    "names_disagreed": "dataset name(s) disagreed between the copies",
    "names_not_checked": "dataset name(s) were not checked",
    "conversions_needed": "file(s) still need converting",
    "duplicate_file_groups": "duplicate file group(s) in the data folders",
    "formats_not_read": "format(s) no reader could open",
    "reading_issues": "file(s) need reader investigation before conversion",
    "possible_variant_groups": ("group(s) of possible alternate "
                                "representations of one dataset in Data/Stata"),
}

READY, NEEDS_HUMAN, NOT_READY = "ready", "needs_human", "not_ready"
_STRENGTH = {READY: 0, NEEDS_HUMAN: 1, NOT_READY: 2}

# The text of the chat's assess_readiness answer, field "rule".
RULE_TEXT = ("ready = the last data-check run says OK, the last doc check "
             "says PROCEED and left no document unfiled, and the waivers "
             "it applied are still active; harmonization-prep uses the "
             "same rule")

# Why a waiver does not count. The chat shows these with each target.
# CHANGED (2026-10-06, archive rule): the advice named Data/Archive. A data
# file goes into the Archive of its own folder. The owner, 2026-10-04: "It
# should not create the Archive in Data or Doc top folders".
WHY_DATA = ("data-check does not read waivers. A waiver on a data file does "
            "not let harmonization-prep start. Convert the file or move it "
            "to the Archive of its own folder, Data/Original/Archive or "
            "Data/Stata/Archive.")
WHY_SUBFOLDER = "the doc check reads waivers only for files directly in Doc."
WHY_VOID = "void: the file changed after the waiver."
WHY_SETTLED = ("settled: the file is no longer directly in Doc (filed or "
               "archived).")
WHY_NEWER = "newer than the last doc check. Run the doc check."
WHY_NO_DOC = "no Doc folder was found."
WHY_NO_TOOLS = "the check tools could not be loaded."

# The next steps, in the order the rule adds them. Each step is added once.
STEP_RUN_READINESS = "Run harmonization-readiness on the survey."
STEP_NO_DTA = ("Put a .dta in Data/Stata, or let harmonization-readiness "
               "convert the sources.")
STEP_BY_STOP = {
    "conversions_needed": (
        "Convert each file: harmonization-readiness converts with Stata. Or "
        "move a file the survey does not need to the Archive of its own "
        "folder, Data/Original/Archive or Data/Stata/Archive. A helper "
        "table that the converter skips passes only with --force for now."),
    "names_disagreed": (
        "Read data_check.md for each name. Keep the right copy, and move the "
        "other copy to the Archive of its own folder, Data/Original/Archive "
        "or Data/Stata/Archive."),
    "formats_not_read": (
        "Ask the readiness data agent to inspect the file and propose a "
        "same-format repair if possible. Repair asks for confirmation and "
        "keeps the original in its Archive."),
    "reading_issues": (
        "Ask the readiness data agent to investigate the reading issue. "
        "Approve a same-format repair only after the proposed reader has "
        "passed its checks, then rerun data-check."),
    "duplicate_file_groups": (
        "Move the extra copy in each duplicate group to the Archive of its "
        "own folder, Data/Original/Archive or Data/Stata/Archive."),
    "possible_variant_groups": (
        "Move the alternates in each group to Data/Stata/Archive."),
}
STEP_BY_STOP["names_not_checked"] = STEP_BY_STOP["names_disagreed"]
# The order of the data steps on the screen.
_STEP_ORDER = ("conversions_needed", "names_disagreed", "names_not_checked",
               "formats_not_read", "duplicate_file_groups",
               "possible_variant_groups", "reading_issues")
STEP_DATA_WAIVERS = ("data-check does not read waivers, so a waiver on a "
                     "data file does not let harmonization-prep start.")
STEP_RERUN_DATA = "Rerun data-check (rerun_check in the chat)."
STEP_BLOCKED = ("Fix the block. For a duplicate, archive it "
                "(apply_proposed_action in the chat). A waiver never clears "
                "a block.")
STEP_REVIEW = ("Settle each open document: file it, fix it, or waive a file "
               "directly in Doc that needs a person.")
STEP_FILE = ("File each document: apply_proposed_action in the chat, or "
             "answer yes to the filing in harmonization-readiness.")
STEP_RERUN_DOC = ("Run the doc check again: run_doc_check in the readiness "
                  "chat, or run harmonization-readiness on the survey.")
STEP_REPAIR_STORE = ("Repair waivers.json by hand. The chat does not write "
                     "to a corrupt store.")


@dataclass
class Readiness:
    """The rule's answer. Every field holds names, states and counts only."""

    verdict: str = READY
    data_state: str | None = None
    doc_state: str | None = None
    # The text inside the parentheses after "not clean", per check.
    details: dict[str, str] = field(default_factory=dict)
    # The checks whose recorded state is not clean: "data", "doc" or both.
    unclean: list[str] = field(default_factory=list)
    # The sentences about a recorded state, in readiness_gate's words. The
    # data sentence always comes before the doc sentence.
    state_reasons: list[str] = field(default_factory=list)
    # The other reasons: no .dta under an OK state, unfiled documents,
    # changed waivers, a corrupt store, the tools that did not load.
    other_reasons: list[str] = field(default_factory=list)
    next_steps: list[str] = field(default_factory=list)
    waivers_used: list[str] = field(default_factory=list)
    waivers_not_counted: list[dict[str, str]] = field(default_factory=list)

    @property
    def reasons(self) -> list[str]:
        return self.state_reasons + self.other_reasons

    @property
    def ready(self) -> bool:
        return self.verdict == READY

    def as_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict,
            "reasons": self.reasons,
            "next_steps": list(self.next_steps),
            "data_state": self.data_state,
            "doc_state": self.doc_state,
            "waivers_used": list(self.waivers_used),
            "waivers_not_counted": [dict(item)
                                    for item in self.waivers_not_counted],
        }

    def waiver_line(self) -> str:
        """The one line a ready result prints when it relies on waivers."""
        if not self.waivers_used:
            return ""
        return (f"readiness clear, relying on {len(self.waivers_used)} "
                f"waiver(s): {', '.join(self.waivers_used)}.")

    def _raise(self, verdict: str) -> None:
        if _STRENGTH[verdict] > _STRENGTH[self.verdict]:
            self.verdict = verdict

    def _step(self, step: str) -> None:
        if step not in self.next_steps:
            self.next_steps.append(step)


def last_run(metadata_dir: Path | str, which: str) -> dict[str, Any] | None:
    """The newest run entry of that check, or None when it never ran."""
    history = runlog.History(metadata_dir, which)
    matches = [e for e in history.runs() if e.get("check") == CHECK_NAME[which]]
    return matches[-1] if matches else None


def last_check_state(metadata_dir: Path | str, which: str) -> str | None:
    """The state of the most recent recorded run of a check, or None.

    None means "never recorded", not "found and it was bad": the two read
    differently in the gate's message, and conflating them would tell a
    person who has never run readiness that it failed.
    """
    entry = last_run(metadata_dir, which)
    return entry.get("state") if entry else None


def readiness_gate(data_state: str | None, doc_state: str | None) -> str:
    """Why prep should not proceed on the two states, or "" when both are clean.

    A pure function, so the state part of the rule is testable without a
    survey, a log file or a terminal. decide_readiness uses the same words.
    """
    problems = []
    if data_state != CLEAN_STATE["data"]:
        problems.append(_state_sentence("data", data_state))
    if doc_state != CLEAN_STATE["doc"]:
        problems.append(_state_sentence("doc", doc_state))
    return "; ".join(problems)


def _state_sentence(which: str, state: str | None, detail: str = "") -> str:
    name = "data-check" if which == "data" else "doc-review"
    text = f"{name}'s last recorded run was {state or 'never run'}, not clean"
    return f"{text} ({detail})" if detail else text


def find_doc_dir(survey: Path | str) -> Path | None:
    """The survey's Doc folder: *_M/Doc, then Doc, then */Doc.

    The one search order, used by harmonization-readiness and by the rule,
    so the two cannot look at different Doc folders.
    """
    survey = Path(survey)
    try:
        candidates = (*sorted(survey.glob("*_M/Doc")), survey / "Doc",
                      *sorted(survey.glob("*/Doc")))
        for candidate in candidates:
            if candidate.is_dir():
                return candidate
    except OSError:
        return None
    return None


def _load_doc_check():
    """The doc check module, or None. Imported late, as survey_tools does."""
    try:
        docreview = str(Path(__file__).resolve().parent.parent / "docreview")
        if docreview not in sys.path:
            sys.path.insert(0, docreview)
        import doc_check  # noqa: PLC0415

        return doc_check
    except Exception:  # noqa: BLE001 - the rule then says the tools failed
        return None


def _read_store(path: Path) -> tuple[list[Any], str]:
    """The waiver entries and an error text, "" when the store is usable.

    doc_check.load_waivers reads a corrupt store as empty, so the rule
    parses the file itself first. A corrupt store holds human decisions,
    and "no waivers" is not a safe reading of it.
    """
    if not path.is_file():
        return [], ""
    try:
        blob = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [], f"{type(exc).__name__}: {exc}"
    if not isinstance(blob, dict) or not isinstance(blob.get("waivers"), list):
        return [], 'it does not hold a {"waivers": [...]} object'
    return list(blob["waivers"]), ""


def _data_detail(entry: dict[str, Any]) -> tuple[str, list[str]]:
    """The data detail text and the stop keys, from the entry's stops."""
    stops = entry.get("stops")
    if not isinstance(stops, dict):
        return "", []
    parts, keys = [], []
    for key, words in DATA_STOP_WORDS.items():
        try:
            n = int(stops.get(key) or 0)
        except (TypeError, ValueError):
            continue
        if n > 0:
            parts.append(f"{n} {words}")
            keys.append(key)
    return "; ".join(parts), keys


def _doc_detail(entry: dict[str, Any]) -> str:
    why = entry.get("why")
    if isinstance(why, list):
        return "; ".join(str(item) for item in why if str(item).strip())
    return ""


def _decide_data(result: Readiness, entry: dict[str, Any] | None) -> None:
    if entry is None:
        result.unclean.append("data")
        result.state_reasons.append(_state_sentence("data", None))
        result._raise(NOT_READY)
        result._step(STEP_RUN_READINESS)
        return
    state = entry.get("state")
    result.data_state = state
    detail, keys = _data_detail(entry)
    no_dta = (state == "NOTHING DELIVERED" or entry.get("can_begin") is False)
    if no_dta:
        detail = "; ".join(part for part in ("no .dta in Data/Stata", detail)
                           if part)
    if state != CLEAN_STATE["data"]:
        result.unclean.append("data")
        if detail:
            result.details["data"] = detail
        result.state_reasons.append(_state_sentence("data", state, detail))
        result._raise(NOT_READY if no_dta else NEEDS_HUMAN)
    elif no_dta:
        # An OK state with no .dta: the state words are clean, so this
        # stop is said on its own.
        result.other_reasons.append(
            "data-check's last recorded run found no .dta in Data/Stata")
        result._raise(NOT_READY)
    else:
        return
    if no_dta:
        result._step(STEP_NO_DTA)
    for key in _STEP_ORDER:
        if key in keys:
            result._step(STEP_BY_STOP[key])
    if state != CLEAN_STATE["data"]:
        result._step(STEP_DATA_WAIVERS)
    result._step(STEP_RERUN_DATA)


def _decide_doc(result: Readiness, entry: dict[str, Any] | None) -> bool:
    """The doc rows. True when a doc step asks for the doc check again."""
    if entry is None:
        result.unclean.append("doc")
        result.state_reasons.append(_state_sentence("doc", None))
        result._raise(NOT_READY)
        return True
    state = entry.get("state")
    result.doc_state = state
    rerun = False
    if state != CLEAN_STATE["doc"]:
        detail = _doc_detail(entry)
        result.unclean.append("doc")
        if detail:
            result.details["doc"] = detail
        result.state_reasons.append(_state_sentence("doc", state, detail))
        result._raise(NOT_READY if state == "NOT RUN" else NEEDS_HUMAN)
        if state == "BLOCKED":
            result._step(STEP_BLOCKED)
        elif state != "NOT RUN":
            result._step(STEP_REVIEW)
        rerun = True
    # An entry written before the field existed has no "unfiled". It is
    # read as nothing recorded, so an older record is not stopped by it.
    unfiled = entry.get("unfiled")
    if unfiled == "unknown":
        result.other_reasons.append(
            "the last doc check did not record its unfiled documents")
        result._raise(NEEDS_HUMAN)
        rerun = True
    elif isinstance(unfiled, int) and unfiled > 0:
        result.other_reasons.append(
            f"{unfiled} document(s) are classified but not filed")
        result._raise(NEEDS_HUMAN)
        result._step(STEP_FILE)
        rerun = True
    return rerun


def _decide_waivers(result: Readiness, metadata_dir: Path,
                    doc_dir: Path | None,
                    doc_entry: dict[str, Any] | None) -> bool:
    """Sort each waiver. True when a step asks for the doc check again."""
    store = metadata_dir / "waivers.json"
    entries, store_error = _read_store(store)
    rerun = False
    if store_error:
        result.other_reasons.append(f"waivers.json is corrupt: {store_error}")
        result._raise(NEEDS_HUMAN)
    recorded = doc_entry.get("waived_files") if doc_entry else None
    if not isinstance(recorded, list):
        # An entry written before the field existed: the rule cannot say
        # which waivers that run applied.
        recorded = None
    needs_tools = doc_dir is not None and any(
        isinstance(entry, dict) and _waiver_parent(entry) == "Doc"
        for entry in entries)
    tools = _load_doc_check() if needs_tools else None
    active: dict[str, str] = {}
    voided: dict[str, str] = {}
    if needs_tools and tools is None:
        result.other_reasons.append("the check tools could not be loaded")
        result._raise(NEEDS_HUMAN)
    elif tools is not None:
        try:
            active = tools.load_waivers(store, doc_dir)
            voided = tools.voided_waivers(store, doc_dir)
        except Exception:  # noqa: BLE001 - said, never raised
            tools = None
            result.other_reasons.append("the check tools could not be loaded")
            result._raise(NEEDS_HUMAN)
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        target = _waiver_target(entry)
        parent = _waiver_parent(entry)
        name = PurePosixPath(target).name
        if parent == "Data" or target.startswith("Data/"):
            why = WHY_DATA
        elif parent != "Doc":
            why = WHY_SUBFOLDER
        elif doc_dir is None:
            why = WHY_NO_DOC
        elif not (doc_dir / name).is_file():
            why = WHY_SETTLED
        elif name in voided:
            why = WHY_VOID
        elif tools is None or name not in active:
            why = WHY_NO_TOOLS
        elif recorded is None or name in recorded:
            shown = f"Doc/{name}"
            if shown not in result.waivers_used:
                result.waivers_used.append(shown)
            continue
        else:
            why = WHY_NEWER
        item = {"target": target, "why": why}
        if item not in result.waivers_not_counted:
            result.waivers_not_counted.append(item)
    # The active set is known when the store reads, Doc is found, and the
    # doc tools loaded or no waiver sits directly in Doc. With no waiver
    # directly in Doc, the active set is empty.
    known = (not store_error and doc_dir is not None
             and (tools is not None or not needs_tools))
    if recorded is not None and doc_entry is not None and known:
        changed = sorted(set(active) ^ {str(name) for name in recorded})
        if changed:
            result.other_reasons.append(
                "the waivers changed after the last doc check: "
                + ", ".join(f"Doc/{name}" for name in changed))
            result._raise(NEEDS_HUMAN)
            rerun = True
    if store_error:
        result._step(STEP_REPAIR_STORE)
    return rerun


def _waiver_target(entry: dict[str, Any]) -> str:
    return str(entry.get("target") or "").replace("\\", "/").strip().strip("/")


def _waiver_parent(entry: dict[str, Any]) -> str:
    """The folder of a waiver target, relative to the folder that holds Doc."""
    return str(PurePosixPath(_waiver_target(entry)).parent)


def decide_readiness(metadata_dir: Path | str, survey: Path | str,
                     doc_dir: Path | str | None = None) -> Readiness:
    """The one decision: ready, needs_human or not_ready, with the reasons.

    ``metadata_dir`` is Work/harmonization-readiness/metadata, where the
    two run logs and waivers.json live. ``survey`` is the survey folder,
    used only to find Doc when ``doc_dir`` is not given.
    """
    metadata_dir = Path(metadata_dir)
    result = Readiness()
    data_entry = last_run(metadata_dir, "data")
    doc_entry = last_run(metadata_dir, "doc")
    _decide_data(result, data_entry)
    rerun_doc = _decide_doc(result, doc_entry)
    found = Path(doc_dir) if doc_dir else find_doc_dir(survey)
    if found is not None and not found.is_dir():
        found = None
    rerun_doc = _decide_waivers(result, metadata_dir, found,
                                doc_entry) or rerun_doc
    if rerun_doc:
        result._step(STEP_RERUN_DOC)
    # The store step comes last, the order of the step table.
    if STEP_REPAIR_STORE in result.next_steps:
        result.next_steps.remove(STEP_REPAIR_STORE)
        result.next_steps.append(STEP_REPAIR_STORE)
    return result
