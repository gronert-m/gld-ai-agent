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
     check applies a waiver to each file that its intake takes in, at the
     top of Doc, in Doc/Questionnaires or in Doc/Technical.

A waiver on a data file applies to a file in Data/Original or Data/Stata,
and it moves the file into the Archive of its own folder
(survey_tools.waive). No check reads an archive (survey_paths.is_archived),
so the rule needs no list of waived files: the next data-check run does
not see the file. The verdict names each moved file in ``caveats`` with
its reason. CHANGED (2026-10-15, data waiver): data-check read no waiver,
and a waiver on a data file settled nothing. The owner, 2026-10-15: "the
waived data file is only in Original... and the waived data file goes to
Archive, that should be ensured... so tahat it doesnt affect
harmonization-prep". CHANGED (2026-10-27, check audit): a waiver on a
file in Data/Stata moves it into Data/Stata/Archive, and a waiver on a
document in Doc/Questionnaires or Doc/Technical counts. The owner:
"Override that! I'm already telling you what to do."

The module writes nothing. It never reads readiness_assessment.json or
any other saved verdict. It reads the two run logs, waivers.json, the
names of the waived files in Doc and its two subfolders and the names of
the waived files in the data archives. The doc check's own waiver
functions hash the waived files in Doc, which is the only file content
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
    "possible_variant_groups": ("group(s) of possible alternate "
                                "representations of one dataset in Data/Stata"),
}

READY, NEEDS_HUMAN, NOT_READY = "ready", "needs_human", "not_ready"

# The folders of the files that the intake of the doc check takes in, as a
# waiver target names them. A waiver counts on a file in these folders
# only. Added 2026-10-27 (check audit): before, only "Doc" counted.
DOC_WAIVER_FOLDERS = ("Doc", "Doc/Questionnaires", "Doc/Technical")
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
# CHANGED (2026-10-15, data waiver): WHY_DATA said that data-check reads no
# waiver and that a waiver on a data file does not let harmonization-prep
# start. A waiver on a data file in Data/Original now moves the file to
# Data/Original/Archive. WHY_DATA is for a recorded data waiver that moved
# nothing, such as a waiver from before this change.
# CHANGED (2026-10-27, check audit): WHY_DATA said that a waiver applies
# to a data file in Data/Original only. A waiver on a file in Data/Stata
# now moves it too. WHY_SUBFOLDER said that the doc check reads waivers
# only for files directly in Doc, and WHY_SETTLED said "directly in Doc".
# The doc check now counts a waiver on each file that its intake takes in.
# WHY_SHADOWED is new: the intake reads one file of each name. The owner:
# "Override that! I'm already telling you what to do."
WHY_DATA = ("this waiver moved nothing, so it changes nothing. A waiver on "
            "a data file in Data/Original or Data/Stata moves the file to "
            "the Archive of its own folder, Data/Original/Archive or "
            "Data/Stata/Archive.")
# A waiver that moved a data file, whose file is not in the archive now.
WHY_DATA_GONE = ("the waived file is no longer in the archive, so the "
                 "waiver changes nothing.")
WHY_SUBFOLDER = ("the doc check reads waivers only for the files in Doc, "
                 "Doc/Questionnaires and Doc/Technical.")
WHY_SHADOWED = ("the doc check reads another file of the same name, at the "
                "top of Doc or in Doc/Questionnaires, so this waiver changes "
                "nothing.")
WHY_VOID = "void: the file changed after the waiver."
WHY_SETTLED = ("settled: the file is no longer at the place of the waiver "
               "(filed or archived).")
WHY_NEWER = "newer than the last doc check. Run the doc check."
WHY_NO_DOC = "no Doc folder was found."
WHY_NO_TOOLS = "the check tools could not be loaded."

# The next steps, in the order the rule adds them. Each step is added once.
STEP_RUN_READINESS = "Run harmonization-readiness on the survey."
STEP_NO_DTA = ("Put a .dta in Data/Stata, or let harmonization-readiness "
               "convert the sources.")
# CHANGED (2026-10-27, check audit): the conversion step ended with "A
# helper table that the converter skips passes only with --force for now."
# The converter plans a helper table like any other source now, so the
# sentence is gone. The formats step said that a waiver works on a file in
# Data/Original only. The owner: "checks flag, never block".
STEP_BY_STOP = {
    "conversions_needed": (
        "Convert each file: harmonization-readiness converts with Stata. Or "
        "move a file the survey does not need to the Archive of its own "
        "folder, Data/Original/Archive or Data/Stata/Archive."),
    "names_disagreed": (
        "Read data_check.md for each name. Keep the right copy, and move the "
        "other copy to the Archive of its own folder, Data/Original/Archive "
        "or Data/Stata/Archive."),
    # CHANGED (2026-10-15, data waiver): the step said that a companion is
    # never moved and that only --force passes this stop. The owner,
    # 2026-10-15: "the waived data file goes to Archive". A waiver with
    # the person's reason now moves the file out of the checks.
    "formats_not_read": (
        "Waive each file in Data/Original or Data/Stata that no reader "
        "opens and that the survey does not need, with your reason (waive "
        "in the chat). The waiver moves the file to the Archive of its own "
        "folder, Data/Original/Archive or Data/Stata/Archive, which no "
        "check reads."),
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
               "possible_variant_groups")
# CHANGED (2026-10-15, data waiver): the step said that data-check reads no
# waiver, so a waiver on a data file does not let harmonization-prep start.
# CHANGED (2026-10-27, check audit): the step said "in Data/Original only".
STEP_DATA_WAIVERS = ("A waiver on a data file in Data/Original or Data/Stata "
                     "moves the file to the Archive of its own folder, which "
                     "no check reads, and the verdict names the file with "
                     "your reason.")
STEP_RERUN_DATA = "Rerun data-check (rerun_check in the chat)."
STEP_BLOCKED = ("Fix the block. For a duplicate, archive it "
                "(apply_proposed_action in the chat). A waiver never clears "
                "a block.")
# CHANGED (2026-10-27, check audit): the step said "waive a file directly
# in Doc". A waiver on a document in Doc/Questionnaires or Doc/Technical
# counts now.
STEP_REVIEW = ("Settle each open document: file it, fix it, or waive a "
               "document that needs a person.")
STEP_FILE = ("File each document: apply_proposed_action in the chat, or "
             "answer yes to the filing in harmonization-readiness.")
STEP_RERUN_DOC = ("Run the doc check again: run_doc_check in the readiness "
                  "chat, or run harmonization-readiness on the survey.")
STEP_REPAIR_STORE = ("Repair waivers.json by hand. The chat does not write "
                     "to a corrupt store.")
# Added 2026-10-17 (owner's report): the step of a run log that the run
# cannot read (runlog.LogReadError). The reason names the file.
STEP_READ_LOG = ("Make sure that the run can read the run log that the "
                 "reason names. Then run harmonization-readiness again.")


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
    # One line per data file that a waiver moved to Data/Original/Archive
    # (added 2026-10-15, data waiver), from waiver_caveat.
    caveats: list[str] = field(default_factory=list)
    # The reasons of the run logs that the run could not read (added
    # 2026-10-17, owner's report). Each one is also in state_reasons.
    unreadable: list[str] = field(default_factory=list)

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
            "caveats": list(self.caveats),
        }

    def waiver_line(self) -> str:
        """The one line a ready result prints when it relies on waivers."""
        if not self.waivers_used:
            return ""
        line = (f"readiness clear, relying on {len(self.waivers_used)} "
                f"waiver(s): {', '.join(self.waivers_used)}.")
        # Added 2026-10-15 (data waiver): the moved data files, with the
        # reason. harmonization-prep prints this line under a ready gate.
        return " ".join([line, *self.caveats])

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


def _read_last_run(metadata_dir: Path, which: str
                   ) -> tuple[dict[str, Any] | None,
                              runlog.LogReadError | None]:
    """(the newest run entry, None), or (None, the error) when the run
    cannot read the log. Added 2026-10-17 (owner's report)."""
    try:
        return last_run(metadata_dir, which), None
    except runlog.LogReadError as error:
        return None, error


def _decide_unreadable(result: Readiness, which: str,
                       error: runlog.LogReadError) -> None:
    """The rows of a run log that the run cannot read: not ready.

    The rule cannot see the last run of that check, so it never says
    ready. The reason and the detail name the file and the error, and the
    OneDrive sentences when they apply (runlog.online_only_note). Before
    this, the error stopped the run before its verdict.
    """
    name = "data-check" if which == "data" else "doc-review"
    text = error.strerror or str(error)
    reason = f"{name}'s last recorded run is unknown. {text}"
    result.unclean.append(which)
    result.details[which] = text
    result.state_reasons.append(reason)
    result.unreadable.append(reason)
    result._raise(NOT_READY)
    result._step(STEP_READ_LOG)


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
                    doc_entry: dict[str, Any] | None,
                    master: Path | None = None) -> bool:
    """Sort each waiver. True when a step asks for the doc check again.

    ``master`` is the folder that holds Data (find_master). The rule tests
    only that a moved data file is in the archive. It reads no data file.
    """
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
        isinstance(entry, dict) and _waiver_parent(entry) in DOC_WAIVER_FOLDERS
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
            # CHANGED (2026-10-15, data waiver): every data waiver had
            # WHY_DATA. A waiver that moved its file to the archive is a
            # caveat while the file is there.
            if not moved_data_waiver(entry):
                why = WHY_DATA
            elif master is not None and (master / target).is_file():
                if target not in result.waivers_used:
                    result.waivers_used.append(target)
                    result.caveats.append(waiver_caveat(entry))
                continue
            else:
                why = WHY_DATA_GONE
        # CHANGED (2026-10-27, check audit): a waiver counted only on a
        # file directly in Doc. It now counts on each file that the intake
        # of the doc check takes in (doc_check.intake_file). The owner:
        # "Override that! I'm already telling you what to do."
        elif parent not in DOC_WAIVER_FOLDERS:
            why = WHY_SUBFOLDER
        elif doc_dir is None:
            why = WHY_NO_DOC
        elif not _doc_file(doc_dir, target).is_file():
            why = WHY_SETTLED
        elif (tools is not None
              and tools.intake_file(doc_dir, name)
              != _doc_file(doc_dir, target)):
            why = WHY_SHADOWED
        elif name in voided:
            why = WHY_VOID
        elif tools is None or name not in active:
            why = WHY_NO_TOOLS
        elif recorded is None or name in recorded:
            if target not in result.waivers_used:
                result.waivers_used.append(target)
            continue
        else:
            why = WHY_NEWER
        item = {"target": target, "why": why}
        if item not in result.waivers_not_counted:
            result.waivers_not_counted.append(item)
    # The active set is known when the store reads, Doc is found, and the
    # doc tools loaded or no waiver sits in Doc. With no waiver in Doc,
    # the active set is empty.
    known = (not store_error and doc_dir is not None
             and (tools is not None or not needs_tools))
    if recorded is not None and doc_entry is not None and known:
        changed = sorted(set(active) ^ {str(name) for name in recorded})
        if changed:
            # The place of each name, from the store. The entry of the file
            # that the intake reads wins over a shadowed entry of the same
            # name. A name with no entry (a revoked waiver) is shown at the
            # top of Doc, as before.
            places: dict[str, str] = {}
            for entry in entries:
                if (not isinstance(entry, dict)
                        or _waiver_parent(entry) not in DOC_WAIVER_FOLDERS):
                    continue
                target = _waiver_target(entry)
                name = PurePosixPath(target).name
                if (tools is not None and tools.intake_file(doc_dir, name)
                        == _doc_file(doc_dir, target)):
                    places[name] = target
                else:
                    places.setdefault(name, target)
            result.other_reasons.append(
                "the waivers changed after the last doc check: "
                + ", ".join(places.get(name, f"Doc/{name}")
                            for name in changed))
            result._raise(NEEDS_HUMAN)
            rerun = True
    if store_error:
        result._step(STEP_REPAIR_STORE)
    return rerun


def moved_data_waiver(entry: dict[str, Any]) -> bool:
    """True for a waiver that moved its data file to Data/Original/Archive.

    survey_tools.waive writes moved_from and moved_to on such an entry, and
    the target is the new path (added 2026-10-15, data waiver)."""
    return bool(entry.get("moved_from")) and bool(entry.get("moved_to"))


def waiver_caveat(entry: dict[str, Any]) -> str:
    """The one line about a data file that a waiver moved to the archive.

    For example "LFS_2019.sav: waived by you on 2026-10-15 and moved to
    Data/Original/Archive: unreadable copy of the Stata file." Only
    printable characters of the record reach the line. Added 2026-10-15
    (data waiver).
    """
    def plain(value: Any) -> str:
        text = " ".join(str(value or "").split())
        return "".join(ch for ch in text if ch.isprintable())

    before = PurePosixPath(plain(entry.get("moved_from")).replace("\\", "/"))
    after = PurePosixPath(_waiver_target(entry))
    name = plain(entry.get("file")) or before.name
    date = plain(entry.get("recorded_on"))[:10] or "an unknown date"
    renamed = f" as {after.name}" if after.name != name else ""
    reason = plain(entry.get("reason")).rstrip(".") or "no reason recorded"
    return (f"{name}: waived by you on {date} and moved to "
            f"{after.parent}{renamed}: {reason}.")


def data_waiver_caveats(metadata_dir: Path | str,
                        master: Path | str | None) -> list[str]:
    """The caveat of each moved data file that is in the archive now.

    data-check prints these lines in its report. ``master`` is the folder
    that holds Data. A corrupt store gives no line: the readiness rule
    says that the store is corrupt. Added 2026-10-15 (data waiver).
    """
    if master is None:
        return []
    entries, error = _read_store(Path(metadata_dir) / "waivers.json")
    if error:
        return []
    lines: list[str] = []
    for entry in entries:
        if (isinstance(entry, dict) and moved_data_waiver(entry)
                and _waiver_target(entry).startswith("Data/")
                and (Path(master) / _waiver_target(entry)).is_file()):
            line = waiver_caveat(entry)
            if line not in lines:
                lines.append(line)
    return lines


def find_master(survey: Path | str) -> Path | None:
    """The folder that holds Data: *_M, then the survey, then */.

    The search order of find_doc_dir, for Data. Added 2026-10-15 (data
    waiver)."""
    survey = Path(survey)
    try:
        candidates = (*sorted(survey.glob("*_M/Data")), survey / "Data",
                      *sorted(survey.glob("*/Data")))
        for candidate in candidates:
            if candidate.is_dir():
                return candidate.parent
    except OSError:
        return None
    return None


def _waiver_target(entry: dict[str, Any]) -> str:
    return str(entry.get("target") or "").replace("\\", "/").strip().strip("/")


def _waiver_parent(entry: dict[str, Any]) -> str:
    """The folder of a waiver target, relative to the folder that holds Doc."""
    return str(PurePosixPath(_waiver_target(entry)).parent)


def _doc_file(doc_dir: Path, target: str) -> Path:
    """The file of a doc waiver target such as Doc/Technical/x.csv.

    The first part of the target names the Doc folder itself, so the rest
    is joined under ``doc_dir``. Added 2026-10-27 (check audit)."""
    return doc_dir.joinpath(*PurePosixPath(target).parts[1:])


def decide_readiness(metadata_dir: Path | str, survey: Path | str,
                     doc_dir: Path | str | None = None) -> Readiness:
    """The one decision: ready, needs_human or not_ready, with the reasons.

    ``metadata_dir`` is Work/harmonization-readiness/metadata, where the
    two run logs and waivers.json live. ``survey`` is the survey folder,
    used only to find Doc when ``doc_dir`` is not given.
    """
    metadata_dir = Path(metadata_dir)
    result = Readiness()
    # CHANGED (2026-10-17, owner's report): a run log that the run cannot
    # read gives a not ready verdict that names the file. Before, the
    # LogReadError stopped the run before its verdict.
    data_entry, data_error = _read_last_run(metadata_dir, "data")
    doc_entry, doc_error = _read_last_run(metadata_dir, "doc")
    if data_error is None:
        _decide_data(result, data_entry)
    else:
        _decide_unreadable(result, "data", data_error)
    if doc_error is None:
        rerun_doc = _decide_doc(result, doc_entry)
    else:
        _decide_unreadable(result, "doc", doc_error)
        rerun_doc = False
    found = Path(doc_dir) if doc_dir else find_doc_dir(survey)
    if found is not None and not found.is_dir():
        found = None
    # The folder that holds Data: the one beside Doc, else find_master.
    master = (found.parent if found is not None
              and (found.parent / "Data").is_dir() else find_master(survey))
    rerun_doc = _decide_waivers(result, metadata_dir, found,
                                doc_entry, master) or rerun_doc
    if rerun_doc:
        result._step(STEP_RERUN_DOC)
    # The store step comes last, the order of the step table.
    if STEP_REPAIR_STORE in result.next_steps:
        result.next_steps.remove(STEP_REPAIR_STORE)
        result.next_steps.append(STEP_REPAIR_STORE)
    return result
