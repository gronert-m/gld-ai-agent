"""The one readiness rule: is a survey ready for harmonization-prep?

Three places ask this question, and all three call decide_readiness:

  * the readiness chat, through assess_readiness;
  * the harmonization-prep gate;
  * the closing lines of harmonization-readiness.

Before this module, each place had its own rule. The chat counted any
active waiver and read report rows. Prep read only the last state word of
each run log. So the chat could say "ready" while prep refused the same
survey. One function now decides, and every caller prints its reasons.

CHANGED (2026-10-27, check audit): the rule stops harmonization-prep for
two things only. Every other open item is a flag: the verdict names it in
``flags``, and prep and the run go on. The owner, 2026-10-26: "Stop being
so anal", and his rule "checks flag, never block". The two stops:

  1. No .dta in Data/Stata (not_ready). The profile, the classification
     and assembly.do have no dataset to read, so Stata would fail.
  2. data-check found two copies of one dataset: a duplicate file group or
     a group of possible alternate representations in Data/Stata
     (needs_human). Prep can merge or append the same records twice. This
     stop waits for the owner's decision.

CHANGED (2026-10-28, the stop for two copies): the second stop also comes
from counts that prep's courtesy check found in the same process, when
data-check ran again and left no record that the rule can read (an
unreadable data log, a crash or a timeout). The courtesy check keeps them
with hold_found_copies. A record that can tell two copies wins over them.
Before, the rule then had no record, and two copies gave only a flag.

CHANGED (2026-11-20, identical files): decide_readiness has the keyword
copies_stop, True by default. With copies_stop=False, a group that stays
is a flag and not a stop. This holds for a group of identical files, for a
group of possible alternate representations, and for the held counts of
the courtesy check. The flag has the same words as the stop, and the
next steps stay. A missing .dta still stops prep with both values. The
owner said on 2026-11-15, about identical files: "Then flag to the
person". The readiness chat gives False. Each other caller keeps True.

The flags are the items that stopped prep before: a data-check run that
is not OK for another reason, a doc check that is not PROCEED or never
ran, documents that the doc check left unfiled, waivers that changed after
the last doc check, a file that changed after its waiver, a corrupt
waivers.json, the doc tools that did not load, and a run log that the run
cannot read. A waiver counts only where a check applies it: the doc check
applies a waiver to each file that its intake takes in, at the top of Doc,
in Doc/Questionnaires or in Doc/Technical. A waiver still counts when its
file changed after the waiver, and a flag says so.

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

The module writes one file: the readiness record, readiness_assessment.json
in the metadata folder (write_record). decide_readiness writes it when the
caller gives record=True. The chat and harmonization-readiness give it, so
the record holds the flags of the last readiness decision for a later
step, such as the plan page of the harmonization run. harmonization-prep
uses the default, record=False, so prep writes nothing into the folder of
harmonization-readiness. CHANGED (2026-10-27, check audit): the module
wrote nothing, and only the chat wrote the record. The module never reads readiness_assessment.json or any other
saved verdict. It reads the two run logs, waivers.json, the names of the
waived files in Doc and its two subfolders, the names of the waived files
in the data archives, and the names of the .dta files in Data/Stata when
the data log gives no state. The doc check's own waiver functions hash
the waived files in Doc, which is the only file content that this module
causes to be read. The record holds states, counts, names and the rule's
sentences, never a data value.

It never imports run_harmonization_prep or survey_tools: prep imports
survey_tools, so either import would make a cycle.
"""
from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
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

# Added 2026-10-27 (check audit): the data-check counts that still stop
# harmonization-prep. Two copies of one dataset can reach the assembly
# twice. This stop waits for the owner's decision. Every other count is a
# flag. CHANGED (2026-11-20, identical files): decide_readiness turns these
# counts into a flag when the caller gives copies_stop=False.
STOP_KEYS = ("duplicate_file_groups", "possible_variant_groups")
# Added 2026-10-28 (the stop for two copies): the counts of STOP_KEYS that
# the courtesy check of prep found in this process, by the metadata folder
# (hold_found_copies). The courtesy check holds them when data-check ran
# again and left no record that the rule can read: an unreadable data log,
# a crash or a timeout. Before, the rule then had no record, and two copies
# of one dataset gave only a flag. The counts live in this process only,
# because prep calls the courtesy check and then decide_readiness in one
# process, and the rule reads no file for them.
_FOUND_COPIES: dict[str, dict[str, int]] = {}
# The stop sentence of held counts (added 2026-10-28).
FOUND_COPIES_REASON = ("a copy count found {detail} after a data-check run "
                       "that left no record that this rule can read")
# The readiness record in the metadata folder (write_record).
RECORD_FILENAME = "readiness_assessment.json"

# The folders of the files that the intake of the doc check takes in, as a
# waiver target names them. A waiver counts on a file in these folders
# only. Added 2026-10-27 (check audit): before, only "Doc" counted.
DOC_WAIVER_FOLDERS = ("Doc", "Doc/Questionnaires", "Doc/Technical")
_STRENGTH = {READY: 0, NEEDS_HUMAN: 1, NOT_READY: 2}

# The text of the chat's assess_readiness answer, field "rule".
# CHANGED (2026-10-27, check audit): ready needed a clean record of both
# checks, no unfiled document and the same waivers. Those items are flags
# now. The owner: "checks flag, never block".
RULE_TEXT = ("ready = a .dta is in Data/Stata, and data-check found no "
             "second copy of one dataset. Every other open item is a flag: "
             "the verdict names it, and harmonization-prep goes on. "
             "harmonization-prep uses the same rule.")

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
# CHANGED (2026-10-27, check audit): WHY_VOID ("void: the file changed
# after the waiver.") is gone. A waiver counts when its file changed, and
# FLAG_CHANGED_FILE says so. The owner's rule of 2026-10-17: a record
# follows its file, with a flag.
FLAG_CHANGED_FILE = ("the file changed after your waiver, and the waiver "
                     "still counts: {target}")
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
# Added 2026-10-27 (check audit): the step of a data disagreement that the
# person settles with a decision. data-check reads the decision entries of
# manual_conversions.json (data_check.decisions_for). A conversion record
# there is a note only, and it settles nothing.
STEP_BY_STOP["names_disagreed"] += (
    " Or record your decision that the .dta is right: for each source that "
    "disagrees, an entry in manual_conversions.json with the .dta in "
    "\"produced\", the source in \"dta_is_right_over\" and the sha256 of "
    "that source in \"source_sha256\".")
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
    # or Data/Stata/Archive (added 2026-10-15, data waiver), from
    # waiver_caveat.
    caveats: list[str] = field(default_factory=list)
    # The reasons of the run logs that the run could not read (added
    # 2026-10-17, owner's report). Each one is also in state_reasons.
    unreadable: list[str] = field(default_factory=list)
    # Added 2026-10-27 (check audit). ``reasons`` holds every open item.
    # ``stops`` holds the items that stop harmonization-prep (no .dta, two
    # copies of one dataset), and ``flags`` holds the sentence of each
    # other item. prep and the run go on with flags. Each flag goes into
    # the readiness record, for the plan page of the harmonization run.
    # With copies_stop=False, two copies of one dataset are a flag.
    flags: list[str] = field(default_factory=list)
    stops: list[str] = field(default_factory=list)
    # True when the doc check should run again before a decision, for
    # example after a change of the waivers. The verdict then names the
    # step STEP_RERUN_DOC. CHANGED (2026-10-28, stale comments): this
    # comment said that the courtesy check of prep reads the field. It
    # does not. The courtesy check runs the doc check only when both
    # records exist and one is not clean (fresh_checks.courtesy_check).
    rerun_doc: bool = False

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
            "stops": list(self.stops),
            "flags": list(self.flags),
            "next_steps": list(self.next_steps),
            "data_state": self.data_state,
            "doc_state": self.doc_state,
            "waivers_used": list(self.waivers_used),
            "waivers_not_counted": [dict(item)
                                    for item in self.waivers_not_counted],
            "caveats": list(self.caveats),
        }

    def _flag(self, text: str) -> None:
        """One item that does not stop prep (added 2026-10-27)."""
        if text and text not in self.flags:
            self.flags.append(text)

    def _stop(self, text: str, verdict: str) -> None:
        """One item that stops prep, with its verdict (added 2026-10-27)."""
        if text and text not in self.stops:
            self.stops.append(text)
        self._raise(verdict)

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
                       error: runlog.LogReadError,
                       master: Path | None = None) -> None:
    """The rows of a run log that the run cannot read.

    The reason and the detail name the file and the error, and the
    OneDrive sentences when they apply (runlog.online_only_note). Before
    2026-10-17, the error stopped the run before its verdict.

    CHANGED (2026-10-27, check audit): the rows gave not_ready. The rows
    are a flag now. The data log is the only record of a .dta in
    Data/Stata, so the rule then looks for a .dta itself (_no_dta_stop),
    and no .dta still stops prep. The owner: "checks flag, never block".
    """
    name = "data-check" if which == "data" else "doc-review"
    text = error.strerror or str(error)
    reason = f"{name}'s last recorded run is unknown. {text}"
    result.unclean.append(which)
    result.details[which] = text
    result.state_reasons.append(reason)
    result.unreadable.append(reason)
    result._step(STEP_READ_LOG)
    if which == "data" and _no_dta_stop(result, reason, master):
        return
    result._flag(reason)
    if which == "doc":
        result.rerun_doc = True


def has_stata_dta(master: Path | None) -> bool:
    """Whether Data/Stata of the survey holds a .dta, by its file names.

    The search of harmonization-prep (survey_paths.find_stata_dir) with the
    folder that holds Data as the root. Added 2026-10-27 (check audit), for
    a data log that gives no state.
    """
    if master is None:
        return False
    try:
        from survey_paths import find_stata_dir  # noqa: PLC0415

        return find_stata_dir(master) is not None
    except Exception:  # noqa: BLE001 - no answer is no .dta
        return False


def _no_dta_stop(result: Readiness, reason: str,
                 master: Path | None) -> bool:
    """With no data-check state: stop when Data/Stata holds no .dta.

    True when the rule stopped. The stop keeps the guard of a Stata fault:
    prep has no dataset to read. Added 2026-10-27 (check audit)."""
    if has_stata_dta(master):
        return False
    result._stop(f"{reason} Data/Stata holds no .dta.", NOT_READY)
    result._step(STEP_NO_DTA)
    return True


def last_check_state(metadata_dir: Path | str, which: str) -> str | None:
    """The state of the most recent recorded run of a check, or None.

    None means "never recorded", not "found and it was bad": the two read
    differently in the gate's message, and conflating them would tell a
    person who has never run readiness that it failed.
    """
    entry = last_run(metadata_dir, which)
    return entry.get("state") if entry else None


def readiness_gate(data_state: str | None, doc_state: str | None) -> str:
    """The sentence of each state that is not clean, or "" when both are clean.

    A pure function, so the state part of the rule is testable without a
    survey, a log file or a terminal. decide_readiness uses the same words.

    CHANGED (2026-10-28, stale comments): the first line said "Why prep
    should not proceed on the two states". Since 2026-10-27 (check audit),
    a state that is not clean is a flag, and prep goes on. Only no .dta and
    two copies of one dataset stop prep (decide_readiness).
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


def _decide_data(result: Readiness, entry: dict[str, Any] | None,
                 master: Path | None = None,
                 copies_stop: bool = True) -> None:
    # CHANGED (2026-10-27, check audit): a data record that is not OK gave
    # needs_human, and no record gave not_ready. Now only two items stop
    # prep: no .dta (the guard of a Stata fault) and the counts of
    # STOP_KEYS, two copies of one dataset, which wait for the owner. Each
    # other item is a flag. With no record, the rule looks for a .dta
    # itself. The owner: "checks flag, never block".
    # CHANGED (2026-11-20, identical files): with copies_stop=False, the
    # counts of STOP_KEYS are a flag too. The sentence stays the same. A
    # missing .dta stops with both values.
    if entry is None:
        reason = _state_sentence("data", None)
        result.unclean.append("data")
        result.state_reasons.append(reason)
        result._step(STEP_RUN_READINESS)
        if not _no_dta_stop(result, reason, master):
            result._flag(reason)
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
        reason = _state_sentence("data", state, detail)
        result.state_reasons.append(reason)
        if no_dta:
            result._stop(reason, NOT_READY)
        elif copies_stop and any(key in keys for key in STOP_KEYS):
            result._stop(reason, NEEDS_HUMAN)
        else:
            result._flag(reason)
    elif no_dta:
        # An OK state with no .dta: the state words are clean, so this
        # stop is said on its own.
        reason = "data-check's last recorded run found no .dta in Data/Stata"
        result.other_reasons.append(reason)
        result._stop(reason, NOT_READY)
    else:
        _data_flags(result, entry)
        return
    _data_flags(result, entry)
    if no_dta:
        result._step(STEP_NO_DTA)
    for key in _STEP_ORDER:
        if key in keys:
            result._step(STEP_BY_STOP[key])
    if state != CLEAN_STATE["data"]:
        result._step(STEP_DATA_WAIVERS)
    result._step(STEP_RERUN_DATA)


def _copies_key(metadata_dir: Path | str) -> str:
    return str(Path(metadata_dir).resolve())


def hold_found_copies(metadata_dir: Path | str,
                      counts: dict[str, Any]) -> None:
    """Keep the counts of two copies of one dataset that the courtesy check
    found, for decide_readiness in this process (added 2026-10-28).

    Only the counts of STOP_KEYS above zero are kept. No such count drops
    the held counts of the folder."""
    held: dict[str, int] = {}
    for key in STOP_KEYS:
        try:
            number = int((counts or {}).get(key) or 0)
        except (TypeError, ValueError):
            number = 0
        if number > 0:
            held[key] = number
    if held:
        _FOUND_COPIES[_copies_key(metadata_dir)] = held
    else:
        _FOUND_COPIES.pop(_copies_key(metadata_dir), None)


def drop_found_copies(metadata_dir: Path | str) -> None:
    """Forget the held counts of the folder (added 2026-10-28). The courtesy
    check calls it first, so each courtesy check starts with none."""
    _FOUND_COPIES.pop(_copies_key(metadata_dir), None)


def found_copies(metadata_dir: Path | str) -> dict[str, int]:
    """The held counts of the folder, {} when none (added 2026-10-28)."""
    return dict(_FOUND_COPIES.get(_copies_key(metadata_dir), {}))


def record_answers(entry: dict[str, Any] | None, unreadable: bool) -> bool:
    """True when the data record can tell two copies of one dataset.

    The rule finds them only in the "stops" field of the record. A record
    that the run cannot read, no record, and a record that is not OK and
    has no "stops" field cannot tell them. Added 2026-10-28, from
    fresh_checks._data_gap, so the two places read the record the same
    way."""
    if unreadable or entry is None:
        return False
    return (entry.get("state") == CLEAN_STATE["data"]
            or isinstance(entry.get("stops"), dict))


def _decide_found_copies(result: Readiness, metadata_dir: Path,
                         entry: dict[str, Any] | None,
                         unreadable: bool,
                         copies_stop: bool = True) -> None:
    """The stop of the held counts, when the data record cannot tell two
    copies of one dataset (added 2026-10-28, the stop for two copies).

    A record that can tell them wins over the held counts, because it is
    the newest result of data-check. The stop waits for the owner's
    decision, as the stop of a record does. A data disagreement is not
    held here: it clears only on a person's decision in data-check.

    CHANGED (2026-11-20, identical files): with copies_stop=False, the
    held counts are a flag with the same sentence, and the steps stay."""
    if record_answers(entry, unreadable):
        return
    counts = found_copies(metadata_dir)
    if not counts:
        return
    detail = "; ".join(f"{counts[key]} {DATA_STOP_WORDS[key]}"
                       for key in STOP_KEYS if key in counts)
    reason = FOUND_COPIES_REASON.format(detail=detail)
    result.other_reasons.append(reason)
    if copies_stop:
        result._stop(reason, NEEDS_HUMAN)
    else:
        result._flag(reason)
    for key in _STEP_ORDER:
        if key in counts:
            result._step(STEP_BY_STOP[key])
    result._step(STEP_RERUN_DATA)


def _plain(value: Any) -> str:
    """One line of printable text from a record field."""
    text = " ".join(str(value or "").split())
    return "".join(ch for ch in text if ch.isprintable())


def _check_flags(result: Readiness, entry: dict[str, Any],
                 name: str) -> None:
    """The flags that a check wrote on its run entry, as verdict flags.

    data-check and the doc check write "flags" on the run entry: names,
    counts and short reasons, never a data value. Added 2026-10-27 (check
    audit), so the readiness record holds every flag of both checks."""
    flags = entry.get("flags")
    if not isinstance(flags, list):
        return
    for item in flags:
        text = _plain(item)
        if text:
            result._flag(f"{name}: {text}")


def _data_flags(result: Readiness, entry: dict[str, Any]) -> None:
    _check_flags(result, entry, "data-check")


# The words of a doc record that classified no document (added 2026-10-27,
# check audit). The owner said no to the billable doc review, gave
# --no-docs, or the run had no model connection.
FLAG_NOT_CLASSIFIED = "the documents are not classified ({reason})"


def _decide_doc(result: Readiness, entry: dict[str, Any] | None) -> bool:
    """The doc rows. True when a doc step asks for the doc check again.

    CHANGED (2026-10-27, check audit): no doc record and a NOT RUN record
    gave not_ready, and a REVIEW or BLOCKED record or an unfiled document
    gave needs_human. Each of these is a flag now, and prep goes on. A no
    to the billable doc review is a decision, and the agents read the
    documents that are there. The owner: "checks flag, never block".
    """
    if entry is None:
        reason = _state_sentence("doc", None)
        result.unclean.append("doc")
        result.state_reasons.append(reason)
        result._flag(FLAG_NOT_CLASSIFIED.format(reason=reason))
        return True
    state = entry.get("state")
    result.doc_state = state
    rerun = False
    if state != CLEAN_STATE["doc"]:
        detail = _doc_detail(entry)
        result.unclean.append("doc")
        if detail:
            result.details["doc"] = detail
        reason = _state_sentence("doc", state, detail)
        result.state_reasons.append(reason)
        result._flag(FLAG_NOT_CLASSIFIED.format(reason=reason)
                     if state == "NOT RUN" else reason)
        if state == "BLOCKED":
            result._step(STEP_BLOCKED)
        elif state != "NOT RUN":
            result._step(STEP_REVIEW)
        rerun = True
    # An entry written before the field existed has no "unfiled". It is
    # read as nothing recorded, so an older record gets no flag for it.
    # CHANGED (2026-10-28, stale comments): the comment said "is not
    # stopped by it". An unfiled document is a flag now, never a stop.
    unfiled = entry.get("unfiled")
    if unfiled == "unknown":
        reason = "the last doc check did not record its unfiled documents"
        result.other_reasons.append(reason)
        result._flag(reason)
        rerun = True
    elif isinstance(unfiled, int) and unfiled > 0:
        reason = f"{unfiled} document(s) are classified but not filed"
        result.other_reasons.append(reason)
        result._flag(reason)
        result._step(STEP_FILE)
        rerun = True
    _check_flags(result, entry, "doc check")
    return rerun


def _decide_waivers(result: Readiness, metadata_dir: Path,
                    doc_dir: Path | None,
                    doc_entry: dict[str, Any] | None,
                    master: Path | None = None) -> bool:
    """Sort each waiver. True when a step asks for the doc check again.

    ``master`` is the folder that holds Data (find_master). The rule tests
    only that a moved data file is in the archive. It reads no data file.
    """
    # CHANGED (2026-10-27, check audit): a corrupt store, doc tools that
    # did not load and a change of the waivers gave needs_human. Each is a
    # flag now. The chat still refuses to write to a corrupt store. A
    # waiver whose file changed after the waiver still counts, with a
    # flag, because a record follows its file (the owner's rule of
    # 2026-10-17). A change of the waivers sets rerun_doc, and the verdict
    # names the step that runs the doc check again. The owner: "checks
    # flag, never block". CHANGED (2026-10-28, stale comments): this
    # comment said that prep's courtesy check then runs the free doc check
    # again. The courtesy check does not read rerun_doc. It runs the doc
    # check only when both records exist and one is not clean.
    store = metadata_dir / "waivers.json"
    entries, store_error = _read_store(store)
    rerun = False
    if store_error:
        reason = f"waivers.json is corrupt: {store_error}"
        result.other_reasons.append(reason)
        result._flag(reason)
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
        result._flag("the check tools could not be loaded")
    elif tools is not None:
        try:
            active = tools.load_waivers(store, doc_dir)
            voided = tools.voided_waivers(store, doc_dir)
        except Exception:  # noqa: BLE001 - said, never raised
            tools = None
            result.other_reasons.append("the check tools could not be loaded")
            result._flag("the check tools could not be loaded")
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
        elif tools is None or name not in active:
            why = WHY_NO_TOOLS
        elif recorded is None or name in recorded:
            if target not in result.waivers_used:
                result.waivers_used.append(target)
            if name in voided:
                result._flag(FLAG_CHANGED_FILE.format(target=target))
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
            reason = ("the waivers changed after the last doc check: "
                      + ", ".join(places.get(name, f"Doc/{name}")
                                  for name in changed))
            result.other_reasons.append(reason)
            result._flag(reason)
            result.rerun_doc = True
            rerun = True
    if store_error:
        result._step(STEP_REPAIR_STORE)
    return rerun


def moved_data_waiver(entry: dict[str, Any]) -> bool:
    """True for a waiver that moved its data file into the Archive of its
    own folder, Data/Original/Archive or Data/Stata/Archive.

    survey_tools.waive writes moved_from and moved_to on such an entry, and
    the target is the new path (added 2026-10-15, data waiver). CHANGED
    (2026-10-28, stale texts): this docstring named Data/Original/Archive
    only. A waiver moves a file in Data/Stata into Data/Stata/Archive since
    2026-10-27."""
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
                     doc_dir: Path | str | None = None, *,
                     record: bool = False,
                     copies_stop: bool = True) -> Readiness:
    """The one decision: ready, needs_human or not_ready, with the reasons.

    ``metadata_dir`` is Work/harmonization-readiness/metadata, where the
    two run logs and waivers.json live. ``survey`` is the survey folder,
    used to find Doc when ``doc_dir`` is not given, and to find Data.

    CHANGED (2026-10-27, check audit): the decision writes the readiness
    record (write_record), with each flag, when ``record`` is True and
    the metadata folder exists. The chat and harmonization-readiness give
    record=True. harmonization-prep and the courtesy check use the
    default, so they write nothing into the metadata folder.

    Added 2026-11-20 (identical files): ``copies_stop`` says what a group
    of copies does. With True, the default, a group of identical files or
    of possible alternate representations stops prep (needs_human), as
    before. With False, the same group is a flag with the same sentence,
    and the verdict can be ready. A missing .dta stops prep with both
    values.
    """
    metadata_dir = Path(metadata_dir)
    result = Readiness()
    found = Path(doc_dir) if doc_dir else find_doc_dir(survey)
    if found is not None and not found.is_dir():
        found = None
    # The folder that holds Data: the one beside Doc, else find_master.
    master = (found.parent if found is not None
              and (found.parent / "Data").is_dir() else find_master(survey))
    # CHANGED (2026-10-17, owner's report): a run log that the run cannot
    # read gives a verdict that names the file. Before, the LogReadError
    # stopped the run before its verdict.
    data_entry, data_error = _read_last_run(metadata_dir, "data")
    doc_entry, doc_error = _read_last_run(metadata_dir, "doc")
    if data_error is None:
        _decide_data(result, data_entry, master, copies_stop)
    else:
        _decide_unreadable(result, "data", data_error, master)
    # Added 2026-10-28 (the stop for two copies): the counts that the
    # courtesy check found in this process when data-check left no record
    # that the rule can read.
    _decide_found_copies(result, metadata_dir, data_entry,
                         data_error is not None, copies_stop)
    if doc_error is None:
        rerun_doc = _decide_doc(result, doc_entry)
    else:
        _decide_unreadable(result, "doc", doc_error)
        rerun_doc = False
    rerun_doc = _decide_waivers(result, metadata_dir, found,
                                doc_entry, master) or rerun_doc
    if rerun_doc:
        result._step(STEP_RERUN_DOC)
    # The store step comes last, the order of the step table.
    if STEP_REPAIR_STORE in result.next_steps:
        result.next_steps.remove(STEP_REPAIR_STORE)
        result.next_steps.append(STEP_REPAIR_STORE)
    if record:
        write_record(metadata_dir, result, survey)
    return result


def record_of(result: Readiness, survey: Path | str) -> dict[str, Any]:
    """The readiness record of one decision, as a dict.

    The chat's assess_readiness gives the same dict. "unresolved" holds
    the items that stop harmonization-prep, and "flags" holds every other
    open item. The key name "unresolved" stays, because earlier answers
    used it. Added 2026-10-27 (check audit)."""
    return {
        "survey": Path(str(survey)).name,
        "assessed_on": datetime.now(timezone.utc).strftime(
            "%Y-%m-%d %H:%M UTC"),
        "verdict": result.verdict,
        "unresolved": list(result.stops),
        "flags": list(result.flags),
        "next_steps": list(result.next_steps),
        "data_state": result.data_state,
        "doc_state": result.doc_state,
        "waivers_used": list(result.waivers_used),
        "waivers_not_counted": [dict(item)
                                for item in result.waivers_not_counted],
        # The moved data files, with the reason (added 2026-10-15).
        "caveats": list(result.caveats),
        "rule": RULE_TEXT,
    }


def write_record(metadata_dir: Path | str, result: Readiness,
                 survey: Path | str) -> str:
    """Write the readiness record. "" when it is written, else the problem.

    The record is readiness_assessment.json in the metadata folder. The
    rule never creates that folder, and a write that fails never stops a
    run. The write goes through a temporary file, so a reader never sees
    half a record. Added 2026-10-27 (check audit): the owner wants each
    flag on the plan page of the harmonization run, and the record keeps
    them for it.
    """
    folder = Path(metadata_dir)
    if not folder.is_dir():
        return "the metadata folder does not exist"
    target = folder / RECORD_FILENAME
    temporary = folder / f".{RECORD_FILENAME}.{os.getpid()}.tmp"
    try:
        temporary.write_text(json.dumps(record_of(result, survey), indent=2),
                             encoding="utf-8")
        os.replace(temporary, target)
    except OSError as error:
        try:
            temporary.unlink()
        except OSError:
            pass
        return error.strerror or str(error)
    return ""
