"""What changed since the person stopped, in exact words.

Added (2026-10-16, resume change). Owner, 2026-10-15: "when i stop the
harmoization run... small things would stop it from resuming... It should
not make that decision, instead, it should flag and say, something has
changed... mention what file changed exactly... Then, ask the human user...
should we still continue from where we left off?". He approved the screen
of run_start.confirm_rebuild: "Yes that looks good, but its nice to have
some white space though".

``detect`` compares the saved payload of each stale agent
(payload_builder.saved_payload_parts) with the survey now, part by part:

* the files of Doc/Questionnaires (each file added, removed or changed);
* the assembled dataset of harmonization-prep (the date of the new prep
  run, and the rows before and now);
* the reviewed labels (the source variables whose labels changed);
* the GLD rules of each variable (its contract and its output schema);
* the variable list of the agent, the payload format and the period keys.

Each part that differs gives one Change. A stale agent with no part found
gets the words of its cause (resume_scan.CAUSES). ``screen_lines`` gives the
lines of the resume question. The lines hold file paths, variable names,
agent codes, dates and counts only, never a data value.

This module imports no model module. It makes no model call, no network
call and no write. It reads the questionnaire files (their page counts),
the assembly plan and the label workbook, as the payload load does.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, Mapping, Sequence

import payload_builder
import resume_scan

# The kinds of a change, in the order of the screen.
QUESTIONNAIRES = "questionnaires"
ASSEMBLY = "assembly"
LABELS = "labels"
RULES = "code"
VARIABLES = "variables"
EARLIER = "earlier"
FORMAT = "format"
PREP = "prep"
OTHER = "other"
ORDER = (QUESTIONNAIRES, ASSEMBLY, LABELS, RULES, VARIABLES, EARLIER, FORMAT,
         PREP, OTHER)
# The words of a questionnaire file that differs.
ADDED, REMOVED, CHANGED = "added", "removed", "changed"
# The most names in one line, before "and N more".
MOST_NAMES = 10
# The detail of resume_scan for cards under an earlier payload revision.
EARLIER_DETAIL = "current cards use an earlier payload revision"

# The lines of each change. A line names files, variables, agents, a date
# and row counts only.
FILE_LINE = "{path} was {word}."
PREP_LINE = "harmonization-prep ran again on {date}."
PREP_LINE_NO_DATE = "harmonization-prep ran again."
ROWS_LINE = "The assembled dataset had {before} rows; it now has {after}."
ROWS_SAME = "The assembled dataset still has {after} rows."
ASSEMBLY_UNREADABLE = ("The assembled dataset of harmonization-prep changed, "
                       "or it cannot be read now.")
LABELS_LINE = "The reviewed labels of {names} changed."
LABELS_ANY = "The reviewed labels changed."
RULES_LINE = "A code update changed the rules of {names}."
VARIABLES_LINE = "A code update changed the variable list of {agents}."
EARLIER_LINE = "Some cards of {agents} were made before their saved work was built again."
FORMAT_LINE = "A code update changed the format of the saved work of {agents}."
PREP_KEYS_LINE = "The period keys of harmonization-prep changed."
OTHER_LINE = "A saved file of {agents} does not pass its checks."

# The count line of the decided cards, one per kind of change.
DECIDED = {
    "added_one": "made without this file",
    "added_many": "made without these files",
    "removed_one": "made with this file",
    "removed_many": "made with these files",
    "changed_one": "made with the old version of this file",
    "changed_many": "made with the old versions of these files",
    QUESTIONNAIRES: "made before these changes",
    ASSEMBLY: "made on the old data",
    LABELS: "made with the old labels",
    "one": "made before this change",
    "many": "made before these changes",
}
DECIDED_LINE = "Your {cards} {verb} {how}."
OLD_RULES_LINE = "{count} of your decided cards {verb} made under the old rules."
NO_OLD_RULES = "No decided card uses these rules."

# The question block.
QUESTION = "Continue from {variable} with your saved work?"
QUESTION_ALL = "Continue with your saved work?"
FREE = "The run checks the decided cards again for free."
FREE_DATA = ("The run checks them again on the new data for free, and shows "
             "again any card whose numbers change.")
FREE_NONE = "The run builds the inputs again for free and keeps the saved work."
OLD_RULES_NOTE = "made under the old rules"
KEEP_ONE = 'That card keeps its {what}, with the note "{note}".'
KEEP_MANY = 'Those {count} cards keep their {what}, with the note "{note}".'
PROMPT = "Type yes to continue, or fresh to run {what} again (billable): "
FRESH_ONE = "the {code} agent"
FRESH_ALL = "the finds and fills"


@dataclass(frozen=True)
class Change:
    """One change since the stop: its kind, the agents that it makes stale,
    the names (files as (path, word), or variables) and the facts of a prep
    run (date, rows before and now)."""

    kind: str
    agents: tuple[str, ...]
    names: tuple[Any, ...] = ()
    facts: Mapping[str, Any] = field(default_factory=dict)

    def record(self) -> dict[str, Any]:
        """The value-free record of the change, for the start log and the
        card log."""
        held: dict[str, Any] = {"kind": self.kind, "agents": list(self.agents)}
        if self.kind == QUESTIONNAIRES:
            held["files"] = [{"path": path, "change": word}
                             for path, word in self.names]
        elif self.names:
            held["names"] = [str(name) for name in self.names]
        held.update({key: value for key, value in self.facts.items()
                     if value is not None})
        return held


@dataclass(frozen=True)
class ChangeSet:
    """Every change of the stale agents, the decided cards that they hold,
    the variables whose rules changed and the decided cards under them, and
    the variable where the run left off."""

    changes: tuple[Change, ...]
    agents: tuple[str, ...]
    decided: int = 0
    old_rules: tuple[str, ...] = ()
    old_rules_decided: int = 0
    old_rules_approved: int = 0
    left_off: str | None = None

    @property
    def kinds(self) -> tuple[str, ...]:
        return tuple(item.kind for item in self.changes)

    def records(self) -> list[dict[str, Any]]:
        return [item.record() for item in self.changes]


def names_text(names: Sequence[str], most: int = MOST_NAMES) -> str:
    """"a", "a and b", "a, b and c", with at most ``most`` names and then
    "and N more"."""
    names = [str(name) for name in names]
    if len(names) > most:
        shown = names[:most]
        return ", ".join(shown) + f" and {len(names) - most} more"
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def shown_path(ref: str) -> str:
    """The path of a questionnaire file from its Doc folder, for example
    "Doc/Questionnaires/LFS_2024_annex.pdf". A ref with no Doc part stays as
    it is."""
    parts = PurePosixPath(str(ref)).parts
    if "Doc" in parts:
        return PurePosixPath(*parts[parts.index("Doc"):]).as_posix()
    return str(ref)


def file_changes(saved: Any, now: Any) -> tuple[tuple[str, str], ...]:
    """Each questionnaire file that differs between two manifests, as
    (path, word), sorted by path: added, removed or changed. The rule of
    payload_builder.questionnaire_change: the same file has the same
    survey-relative ref."""
    def records(manifest: Any) -> dict[str, str]:
        held: dict[str, str] = {}
        if not isinstance(manifest, Mapping):
            return held
        for key in ("documents", "files"):
            for item in manifest.get(key) or []:
                if isinstance(item, Mapping) and isinstance(item.get("ref"), str):
                    held[item["ref"]] = str(item.get("sha256"))
        return held

    before, after = records(saved), records(now)
    found: list[tuple[str, str]] = []
    for ref in sorted(set(before) | set(after), key=str.casefold):
        if ref not in before:
            found.append((shown_path(ref), ADDED))
        elif ref not in after:
            found.append((shown_path(ref), REMOVED))
        elif before[ref] != after[ref]:
            found.append((shown_path(ref), CHANGED))
    return tuple(found)


def label_names(saved: Any, now: Any) -> tuple[str, ...]:
    """The source variables whose reviewed labels differ between two label
    artifacts, sorted and once each. A status change with no entry names
    every variable of the ready artifact."""
    def entries(document: Any) -> dict[tuple[str, str], Any]:
        held: dict[tuple[str, str], Any] = {}
        if not isinstance(document, Mapping):
            return held
        for item in document.get("variables") or []:
            if isinstance(item, Mapping):
                held[(str(item.get("source_dataset")),
                      str(item.get("source_variable")))] = item
        return held

    before, after = entries(saved), entries(now)
    keys = {key for key in set(before) | set(after)
            if before.get(key) != after.get(key)}
    return tuple(sorted({variable for _dataset, variable in keys},
                        key=str.casefold))


class _Now:
    """The survey now, read once for every stale agent. A part that cannot
    be read is None."""

    def __init__(self, survey: Path, confirmation: Any) -> None:
        self.survey = survey
        self.confirmation = confirmation
        self._held: dict[str, Any] = {}

    def _once(self, key: str, read) -> Any:
        if key not in self._held:
            try:
                self._held[key] = read()
            except Exception:  # noqa: BLE001 - a part that cannot be read is None
                self._held[key] = None
        return self._held[key]

    def questionnaires(self) -> Any:
        return self._once("questionnaires",
                          lambda: payload_builder.questionnaire_manifest(self.survey))

    def assembly(self) -> payload_builder.AssemblyFacts | None:
        return self._once("assembly", lambda: payload_builder.assembly_facts(
            self.survey, self.confirmation))

    def labels(self, saved: Mapping[str, Any]) -> Any:
        def read():
            workbook = payload_builder.reviewed_labels.source_workbook(self.survey, saved) \
                if saved.get("status") == "ready" else None
            return payload_builder.reviewed_labels.build_artifact(
                self.survey, workbook_path=workbook)
        return self._once("labels:" + str(saved.get("status")), read)

    def period_keys(self, row_key: Sequence[str]) -> Any:
        def read():
            return payload_builder.period_key_columns(
                payload_builder.prep_master_records(self.survey), list(row_key))
        return self._once("period:" + ",".join(row_key), read)


def _date(at_utc: str | None) -> str | None:
    """The date part of an ISO time, for example "2026-10-14"."""
    if not at_utc or len(at_utc) < 10:
        return None
    return at_utc[:10]


def _agent_changes(survey: Path, agent: Any, now: _Now
                   ) -> list[tuple[str, tuple[Any, ...], dict[str, Any]]]:
    """(kind, names, facts) for each part of one stale agent that differs.
    An agent with no part found gives the kind of its cause."""
    stale = agent.first_stale()
    cause = getattr(stale, "cause", None) or OTHER
    detail = getattr(stale, "detail", None)
    if cause == "code" and detail == EARLIER_DETAIL:
        cause = EARLIER
    elif cause == "code" and detail == resume_scan.VARIABLES_CHANGED:
        cause = VARIABLES
    held = payload_builder.saved_payload_parts(survey, agent.code)
    if held is None:
        return [(cause, (), {})]
    _revision, shared, reviewed, tasks = held
    found: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []
    manifest = now.questionnaires()
    if manifest is not None:
        files = file_changes(shared.get("questionnaires"), manifest)
        if files:
            found.append((QUESTIONNAIRES, files, {}))
    facts = now.assembly()
    if facts is None:
        if cause == ASSEMBLY:
            found.append((ASSEMBLY, (), {"readable": False}))
    elif facts.input_revision != shared.get("input_revision"):
        scope = shared.get("scope") if isinstance(shared.get("scope"), Mapping) else {}
        before = scope.get("row_count")
        found.append((ASSEMBLY, (), {
            "readable": True, "date": _date(facts.at_utc),
            "rows_before": before if isinstance(before, int) else None,
            "rows_after": facts.rows}))
    if isinstance(reviewed, Mapping):
        labels = now.labels(reviewed)
        if isinstance(labels, Mapping):
            names = label_names(reviewed, labels)
            if names or labels.get("status") != reviewed.get("status"):
                found.append((LABELS, names, {}))
    rules = payload_builder.rules_changed(tasks)
    if rules:
        found.append((RULES, tuple(rules), {}))
    assigned = tuple(shared.get("assigned_variables") or ())
    wanted = resume_scan.payload_variables(agent.code)
    if assigned != wanted:
        found.append((VARIABLES, tuple(name for name in wanted
                                       if name not in assigned), {}))
    if shared.get("crosswalk_candidates"):
        found.append((FORMAT, (), {}))
    scope = shared.get("scope") if isinstance(shared.get("scope"), Mapping) else {}
    if "wave" in assigned and isinstance(scope.get("row_key"), list):
        keys = now.period_keys(scope["row_key"])
        if keys is not None and list(scope.get("period_keys") or []) != keys:
            found.append((PREP, (), {}))
    if not found:
        found.append((cause, (), {}))
    return found


def _decided_under(survey: Path, agent: Any, variable: str) -> str | None:
    """"approve" or "skip" when the current card of the variable is decided
    under its own payload revision (the rule of resume_scan._agent_resume)."""
    try:
        source = resume_scan._source_records(survey, [variable]).get(variable)
        revision = source[1] if source is not None and source[0] == agent.code \
            else agent.payloads[0].revision
        return resume_scan.decided(survey, variable, revision)
    except Exception:  # noqa: BLE001 - a read error means not decided
        return None


def left_off(survey: Path, scan: Any) -> str | None:
    """The first variable, in run order and card order, with no decision:
    a decision under a current payload (AgentResume.decided) or under the
    payload of before of a stale agent counts. None when every variable is
    decided. resume_scan.ResumeScan.left_off counts the current payloads
    only, so it names the first variable of a stale agent."""
    for agent in scan.agents:
        try:
            names = resume_scan._agent(agent.code).variables
        except Exception:  # noqa: BLE001 - an unknown agent has no variable
            continue
        selected = getattr(agent, "selected_variables", None)
        for variable in names:
            if selected is not None and variable not in selected:
                continue
            if variable in agent.decided:
                continue
            if agent.stale and _decided_under(survey, agent, variable):
                continue
            return variable
    return None


def detect(survey: Path | str, scan: Any, *, confirmation: Any = None) -> ChangeSet:
    """Every change of the stale agents of ``scan``, merged by kind, in the
    order of ORDER. Each kind holds its agents and its names once."""
    survey = Path(survey).resolve()
    now = _Now(survey, confirmation)
    stale = tuple(scan.stale_agents())
    merged: dict[str, dict[str, Any]] = {}
    rules: list[str] = []
    rules_decided = rules_approved = 0
    for agent in stale:
        for kind, names, facts in _agent_changes(survey, agent, now):
            held = merged.setdefault(kind, {"agents": [], "names": [], "facts": {}})
            if agent.code not in held["agents"]:
                held["agents"].append(agent.code)
            for name in names:
                if name not in held["names"]:
                    held["names"].append(name)
            held["facts"].update(facts)
            if kind == RULES:
                for name in names:
                    if name in rules:
                        continue
                    rules.append(name)
                    decision = _decided_under(survey, agent, name)
                    rules_decided += decision is not None
                    rules_approved += decision == "approve"
    changes = tuple(
        Change(kind, tuple(merged[kind]["agents"]), tuple(merged[kind]["names"]),
               dict(merged[kind]["facts"]))
        for kind in ORDER if kind in merged)
    return ChangeSet(changes, tuple(agent.code for agent in stale),
                     sum(int(getattr(agent, "stale_decided", 0) or 0) for agent in stale),
                     tuple(rules), rules_decided, rules_approved,
                     left_off(survey, scan))


def from_scan(scan: Any) -> ChangeSet:
    """The changes of a scan with no survey to compare: one change per
    cause of each stale agent (Added 2026-10-16, for a direct call of
    run_start.confirm_rebuild with a scan only)."""
    merged: dict[str, list[str]] = {}
    texts: dict[str, list[str]] = {}
    stale = tuple(scan.stale_agents())
    for agent in stale:
        state = agent.first_stale()
        cause = getattr(state, "cause", None) or OTHER
        kind = cause if cause in ORDER else OTHER
        merged.setdefault(kind, [])
        if agent.code not in merged[kind]:
            merged[kind].append(agent.code)
        text = getattr(state, "text", None) or resume_scan.cause_text(None)
        texts.setdefault(kind, [])
        if text not in texts[kind]:
            texts[kind].append(text)
    changes = tuple(Change(kind, tuple(merged[kind]), (),
                           {"text": "; ".join(texts[kind])})
                    for kind in ORDER if kind in merged)
    return ChangeSet(changes, tuple(agent.code for agent in stale),
                     sum(int(getattr(agent, "stale_decided", 0) or 0) for agent in stale),
                     left_off=getattr(scan, "left_off", None))


def _agents_text(agents: Sequence[str]) -> str:
    """"the DEM agent" or "the SUR, DEM and GEO agents"."""
    return f"the {names_text(agents)} agent" + ("s" if len(agents) > 1 else "")


def change_lines(change: Change) -> list[str]:
    """The flag lines of one change."""
    agents = _agents_text(change.agents)
    if "text" in change.facts:
        # A change of a scan with no survey: the agents and the cause text.
        return [f"{names_text(change.agents)}: {change.facts['text']}."]
    if change.kind == QUESTIONNAIRES:
        return [FILE_LINE.format(path=path, word=word) for path, word in change.names]
    if change.kind == ASSEMBLY:
        if not change.facts.get("readable"):
            return [ASSEMBLY_UNREADABLE]
        date = change.facts.get("date")
        line = PREP_LINE.format(date=date) if date else PREP_LINE_NO_DATE
        before, after = change.facts.get("rows_before"), change.facts.get("rows_after")
        if isinstance(after, int) and isinstance(before, int):
            line += " " + (ROWS_SAME.format(after=f"{after:,}") if before == after
                           else ROWS_LINE.format(before=f"{before:,}", after=f"{after:,}"))
        return [line]
    if change.kind == LABELS:
        return [LABELS_LINE.format(names=names_text(change.names))
                if change.names else LABELS_ANY]
    if change.kind == RULES:
        return [RULES_LINE.format(names=names_text(change.names))]
    if change.kind == VARIABLES:
        return [VARIABLES_LINE.format(agents=agents)]
    if change.kind == EARLIER:
        return [EARLIER_LINE.format(agents=agents)]
    if change.kind == FORMAT:
        return [FORMAT_LINE.format(agents=agents)]
    if change.kind == PREP:
        return [PREP_KEYS_LINE]
    return [OTHER_LINE.format(agents=agents)]


def _cards(count: int) -> tuple[str, str]:
    """("1 decided card", "was") or ("34 decided cards", "were")."""
    return (f"{count:,} decided card" + ("" if count == 1 else "s"),
            "was" if count == 1 else "were")


def decided_lines(changes: ChangeSet) -> list[str]:
    """The count lines of the flag block: how the decided cards were made,
    and the decided cards under old rules."""
    lines: list[str] = []
    kinds = [kind for kind in changes.kinds]
    if changes.decided > 0 and not (kinds == [RULES]):
        cards, verb = _cards(changes.decided)
        if len(kinds) == 1 and kinds[0] == QUESTIONNAIRES:
            words = {word for _path, word in changes.changes[0].names}
            many = len(changes.changes[0].names) > 1
            how = (DECIDED[f"{words.pop()}_{'many' if many else 'one'}"]
                   if len(words) == 1 else DECIDED[QUESTIONNAIRES])
        elif len(kinds) == 1 and kinds[0] in (ASSEMBLY, LABELS):
            how = DECIDED[kinds[0]]
        else:
            how = DECIDED["one" if len(kinds) == 1 else "many"]
        lines.append(DECIDED_LINE.format(cards=cards, verb=verb, how=how))
    if RULES in kinds:
        if changes.old_rules_decided > 0:
            lines.append(OLD_RULES_LINE.format(
                count=f"{changes.old_rules_decided:,}",
                verb="was" if changes.old_rules_decided == 1 else "were"))
        elif changes.decided > 0:
            lines.append(NO_OLD_RULES)
    return lines


def question_lines(changes: ChangeSet) -> list[str]:
    """The question and the lines under it."""
    lines = [QUESTION.format(variable=changes.left_off) if changes.left_off
             else QUESTION_ALL]
    if changes.decided <= 0:
        lines.append(FREE_NONE)
    elif ASSEMBLY in changes.kinds:
        lines.append(FREE_DATA)
    else:
        lines.append(FREE)
    count = changes.old_rules_decided
    if RULES in changes.kinds and count > 0:
        what = "approval" if changes.old_rules_approved == count else "decision"
        lines.append(KEEP_ONE.format(what=what, note=OLD_RULES_NOTE) if count == 1
                     else KEEP_MANY.format(count=f"{count:,}", what=what + "s"
                                           if what == "decision" else what,
                                           note=OLD_RULES_NOTE))
    return lines


def prompt(changes: ChangeSet) -> str:
    """The typed question. "fresh" names the one agent, or the finds and
    fills of several agents."""
    what = (FRESH_ONE.format(code=changes.agents[0]) if len(changes.agents) == 1
            else FRESH_ALL)
    return PROMPT.format(what=what)


def screen_lines(changes: ChangeSet) -> tuple[list[str], list[str], str]:
    """(the flag lines, the question lines, the prompt) of the resume
    question."""
    flags: list[str] = []
    for change in changes.changes:
        flags += change_lines(change)
    return flags + decided_lines(changes), question_lines(changes), prompt(changes)


__all__ = [
    "ASSEMBLY",
    "Change",
    "ChangeSet",
    "LABELS",
    "OLD_RULES_NOTE",
    "ORDER",
    "QUESTIONNAIRES",
    "RULES",
    "change_lines",
    "decided_lines",
    "detect",
    "file_changes",
    "from_scan",
    "label_names",
    "left_off",
    "names_text",
    "prompt",
    "question_lines",
    "screen_lines",
    "shown_path",
]
