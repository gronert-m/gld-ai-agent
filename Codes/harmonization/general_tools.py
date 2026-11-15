"""The tools of the general agent: the reads of the survey and the cards
that the agent opens after its reply.

Added (2026-11-02, the general agent). Owner, 2026-11-02: "lets add the
general harmonizaton agent, with lots of capabilities, to edit do fies and
go back to previous cards, etc... and address GLD variables not covered in
the cards. Get it?". The design is gld-designs/general-agent/DESIGN.md with
its amendments.

The general agent (general_agent.py) reads the run with these tools:

- list_variables gives one row for each of the 176 variables of the GLD
  template, in template order: the template section, the kind (card,
  automatic, held or no card), the outcome, the origin of a card, a stale
  approval, the count of do-file notes and a change in this chat. A row
  that cannot be read says so, and the list still builds.
- read_card gives the facts of one card, its decision, its do-file notes,
  the lines of its second look, its stored comparison and its card history.
- read_gld_definition gives the GLD page of up to 10 variables, with the
  template block, the template codes and the fixed lines. A held variable
  also gets the words of its hold, for the model only.
- read_dofile_block gives the block of one variable between its tags in the
  newest do-file draft, else rendered-block.do of its card, else the
  template block. The reply says which.
- change_card and open_card put a card in the queue of the reply. After the
  reply, the card opens with its keys (general_agent.run_queue). A change
  goes to the card agent of the card with the exact words of the messages
  that the agent names.

No tool decides a card, and no reply holds a data row. A new read and a
new queued card are progress. A repeated read, a queued card that is
already in the queue and a refusal are no progress.

CHANGED (2026-11-14, the general agent): the agent reads, answers and
changes cards. It writes no block and runs no Stata check.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace
from typing import Any, Callable, Iterable, Mapping, Sequence

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import benchmark_tools  # noqa: E402
import card_log  # noqa: E402
import proposal_review  # noqa: E402
import run_common  # noqa: E402
import schema_catalog  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import stored_compare  # noqa: E402
import template_adapter  # noqa: E402

LIST_TOOL = "list_variables"
CARD_TOOL = "read_card"
DEFINITION_TOOL = "read_gld_definition"
BLOCK_TOOL = "read_dofile_block"
CHANGE_TOOL = "change_card"
OPEN_TOOL = "open_card"
TOOL_NAMES = frozenset({LIST_TOOL, CARD_TOOL, DEFINITION_TOOL, BLOCK_TOOL,
                        CHANGE_TOOL, OPEN_TOOL})
# Added (2026-11-14, earlier cards in the card talk): the read tools that the
# talk on one card gets (TalkCards). The talk gets no change_card and no
# open_card. TALK_NOTE ends the description of each of them in the talk.
TALK_TOOLS = frozenset({LIST_TOOL, CARD_TOOL, DEFINITION_TOOL, BLOCK_TOOL})
TALK_NOTE = (" In the talk on a card, use this tool for a question about another "
             "card or another variable of this run, for example how it was coded. "
             "Answer from the reply of this tool. Do not answer from memory.")
# Added (2026-11-14, go back to a card): the tool of the talk on a card in
# the card pass that opens an earlier card of the run (TalkCards).
GO_TOOL = "go_to_card"
GO_QUEUED = ("The talk on {current} ends after this reply. Then the card of "
             "{variable} opens with its keys, and the person decides it again. "
             "{current} has no decision now. Its card shows again after the card "
             "of {variable}.")
GO_SAME = "{variable} is the card of this talk."
GO_LATER = ("{variable} comes after {current} in this run. Only an earlier card "
            "can open.")
# The most GLD pages of one read_gld_definition call. A page has 2 to 11
# thousand characters.
MAX_DEFINITIONS = 10
CARD_PARTS = ("facts", "notes", "second_look", "comparison", "history")
# The kinds of a row of list_variables.
KIND_CARD = "card"
KIND_AUTOMATIC = "automatic"
KIND_HELD = "held"
KIND_NONE = "no card"
NO_RUN_CARD = "no card in this run"
ROW_UNREADABLE = "The state of this variable cannot be read."
# The words of the sources of read_dofile_block.
FROM_DRAFT = "the newest do-file draft"
FROM_CARD = "rendered-block.do of the current card"
FROM_TEMPLATE = "the template, because no do-file draft and no card has this block"
PLACEHOLDER_REASON = "outside active scope"
# The refusals and the results of the tools.
NOT_A_VARIABLE = "{variable} is not a variable of the GLD template."
NO_CARD = ("{variable} has no card in this run. Read its block with "
           "read_dofile_block and its definition with read_gld_definition.")
TOO_MANY = "Ask for 1 to {count} variables in one call."
NOT_A_MESSAGE = ("Message {number} is not a message of this chat. The chat has "
                 "messages {first} to {last}.")
NOT_NUMBERS = "messages must be a list of message numbers."
BAD_PARTS = "parts must be a list of: {parts}."
QUEUED = ("After your reply, the card opens with the words of these messages, "
          "and its card agent starts on them. The person decides with the "
          "keys of the card.")
QUEUED_NO_AGENT = ("After your reply, the card opens with its keys. It has no card "
                   "agent, so nothing starts on the words of the person. Tell the "
                   "person what to press.")
QUEUED_OPEN = "After your reply, the card opens with its keys. The person decides."
NOT_READ = "The {part} of this card cannot be read."
# The lines of a template section header and of a sub-section header.
_SECTION = re.compile(r"^[ \t]*(\d+): (.+?)[ \t]*$")
_SUBSECTION = re.compile(r"^\*-+(\d+\.\d+): (.+?)-+\*[ \t]*$")
_LABEL_LINE = re.compile(r"^(?:label|la)[ \t]")


@dataclass(frozen=True)
class QueuedCard:
    """One card that opens after the reply of the general agent: "change"
    with the numbers of the messages that hold the change, or "open"."""

    kind: str
    variable: str
    messages: tuple[int, ...] = ()


def agent_names() -> list[str]:
    """The variables of the 9 agents in run order."""
    return [name for agent in schema_catalog.AGENTS for name in agent.variables]


def template_sections(template: template_adapter.Template) -> dict[str, tuple[str, str]]:
    """The template section of each block: its number and its title, for
    example ("8.3", "7 day reference secondary job") or ("5", "Migration").
    A block under a numbered section with no sub-section gets the section."""
    text = template.text
    starts = sorted((block.start, name) for name, block in template.blocks.items())
    found: dict[str, tuple[str, str]] = {}
    section = subsection = ("", "")
    offset = 0
    index = 0
    previous = ""
    for line in text.splitlines(keepends=True):
        while index < len(starts) and starts[index][0] < offset + len(line):
            found[starts[index][1]] = subsection if subsection[0] else section
            index += 1
        stripped = line.rstrip("\r\n")
        heading = _SECTION.match(stripped)
        if heading and previous.startswith("/*%%"):
            section, subsection = (heading[1], heading[2].strip()), ("", "")
        else:
            sub = _SUBSECTION.match(stripped)
            if sub:
                subsection = (sub[1], sub[2].strip())
        previous = stripped.strip()
        offset += len(line)
    for _start, name in starts[index:]:
        found[name] = subsection if subsection[0] else section
    return found


_PAGES: dict[str, Path] = {}


def _var_pages() -> dict[str, Path]:
    """The GLD page of each variable: VAR-<name>.md under the GLD schema
    folder (schema_catalog.ROOT), read once."""
    if not _PAGES:
        for path in sorted(schema_catalog.ROOT.rglob("VAR-*.md")):
            _PAGES.setdefault(path.stem[len("VAR-"):], path)
    return _PAGES


def _deferred_words() -> dict[str, str]:
    """The hold words of each deferred variable in schema-sources.json. Only
    the model reads them."""
    try:
        sources = json.loads((schema_catalog.ROOT / "schema-sources.json")
                             .read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    words = sources.get("deferred_variables") if isinstance(sources, Mapping) else None
    return {str(name): str(text) for name, text in words.items()} \
        if isinstance(words, Mapping) else {}


def _template_codes(template: template_adapter.Template) -> dict[str, tuple[str, dict]]:
    """The variable label and the value labels of each template block, as
    export_verify reads them, or {} when the template labels cannot be
    read."""
    import export_verify  # noqa: PLC0415

    try:
        return export_verify._template_labels(template)
    except Exception:  # noqa: BLE001 - the reply then has no codes
        return {}


def fixed_lines(template: template_adapter.Template, variable: str) -> list[str]:
    """The command lines of a template block after its slot, other than the
    label lines, for example "replace migrated_years = . if migrated_binary
    != 1"."""
    block = template.blocks[variable]
    body = template.text[block.slot_end:block.end]
    lines = []
    for line in body.splitlines():
        said = line.strip()
        if not said or said.startswith("*") or said.startswith("/*") \
                or _LABEL_LINE.match(said):
            continue
        lines.append(said)
    return lines


def newest_draft(survey: Path) -> tuple[Path, dict[str, Any]] | None:
    """The folder and the manifest of the newest do-file draft under
    full-test-run, or None. A manifest that cannot be read is left out."""
    try:
        root = run_common._harmonization_root(survey) / "full-test-run"
    except run_common.RunError:
        return None
    best: tuple[float, Path, dict[str, Any]] | None = None
    for path in root.glob("*/*/export.json"):
        try:
            manifest = json.loads(path.read_text(encoding="utf-8"))
            moment = path.stat().st_mtime
        except (OSError, ValueError):
            continue
        if not isinstance(manifest, dict) or not isinstance(manifest.get("candidate"), str):
            continue
        if best is None or moment > best[0]:
            best = (moment, path.parent, manifest)
    return None if best is None else (best[1], best[2])


def export_status(survey: Path) -> dict[str, Any] | None:
    """The status of the newest do-file draft for the opening: its folder,
    its status, and the phase, the block and the r codes of its Stata
    check. None with no draft."""
    found = newest_draft(survey)
    if found is None:
        return None
    folder, manifest = found
    status: dict[str, Any] = {"status": manifest.get("status"),
                              "made_at_utc": _utc(folder / "export.json")}
    try:
        status["draft"] = folder.relative_to(
            run_common._harmonization_root(survey)).as_posix()
    except (ValueError, run_common.RunError):
        status["draft"] = folder.name
    report = folder / Path(manifest["candidate"]).with_suffix(".verification.json").name
    try:
        checked = json.loads(report.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        checked = None
    if isinstance(checked, dict):
        repair = checked.get("repair") if isinstance(checked.get("repair"), Mapping) else {}
        status["stata"] = {"status": checked.get("status"), "phase": checked.get("phase"),
                           "block": repair.get("block"),
                           "r_codes": list(repair.get("r_codes") or [])}
    return status


def _utc(path: Path) -> str | None:
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
    except OSError:
        return None


def tagged_block(text: str, variable: str) -> str | None:
    """The lines of ``text`` from the open tag of ``variable`` to its close
    tag, or None."""
    name = re.escape(variable)
    found = re.search(rf"^[ \t]*\*[ \t]*<_{name}_>[^\r\n]*\r?\n.*?^[ \t]*\*[ \t]*</_{name}_>[^\r\n]*",
                      text, flags=re.M | re.S)
    return found[0] if found else None


class GeneralTools:
    """The schemas and the handlers of the tools of the general agent.

    ``chat`` is the chat of general_agent.py. It gives the survey, the run
    state, the template, the column names, the answered turns and the
    variables that changed in this chat."""

    def __init__(self, chat: Any) -> None:
        self.chat = chat
        self.template: template_adapter.Template = chat.template
        self.sections = template_sections(self.template)
        self.names = list(self.template.blocks)
        self._agents = agent_names()
        self._automatic = set(section_run.automatic_names(self._agents))
        self._deferred = set(schema_catalog.catalog_scopes()["deferred"])
        self._codes: dict[str, tuple[str, dict]] | None = None

    # -- the schemas -----------------------------------------------------

    def schemas(self) -> list[dict[str, Any]]:
        names = {"type": "string", "description": "A GLD variable name of the template."}
        return [
            {"name": LIST_TOOL,
             "description": (
                 "List the GLD variables of the template in template order, one row "
                 "each: name, template section, kind (card, automatic, held, no "
                 "card), outcome, origin, a stale approval, the count of do-file "
                 "notes and a change in this chat. Give names or a section to list "
                 "only those."),
             "input_schema": {"type": "object", "properties": {
                 "names": {"type": "array", "items": names},
                 "section": {"type": "string",
                             "description": "A template section, for example 5 or 8.3."}},
                 "additionalProperties": False}},
            {"name": CARD_TOOL,
             "description": (
                 "Read one card: its facts (the proposal, the result summary, the "
                 "check findings), its decision, its do-file notes, the lines of "
                 "its second look, its stored comparison with published figures "
                 "and its card history. Holds no respondent value."),
             "input_schema": {"type": "object", "properties": {
                 "variable": names,
                 "parts": {"type": "array", "items": {"type": "string",
                                                      "enum": list(CARD_PARTS)},
                           "description": "The parts to read. Default: all."}},
                 "required": ["variable"], "additionalProperties": False}},
            {"name": DEFINITION_TOOL,
             "description": (
                 "Read the GLD definition of up to 10 template variables: the GLD "
                 "page (definition, construction notes, common mistakes), the "
                 "template block, the template codes and the fixed lines."),
             "input_schema": {"type": "object", "properties": {
                 "variables": {"type": "array", "items": names, "minItems": 1,
                               "maxItems": MAX_DEFINITIONS}},
                 "required": ["variables"], "additionalProperties": False}},
            {"name": BLOCK_TOOL,
             "description": (
                 "Read the Stata block of one variable between its tags, from the "
                 "newest do-file draft, else from the card, else from the template. "
                 "The reply says which, and gives the template block."),
             "input_schema": {"type": "object", "properties": {"variable": names},
                              "required": ["variable"], "additionalProperties": False}},
            {"name": CHANGE_TOOL,
             "description": (
                 "Open the card of a variable after your reply, with the exact words "
                 "of the person. Its card agent starts on those words, and the "
                 "person decides with the keys. Give the numbers of every message "
                 "of this chat that holds the instruction (default: the current "
                 "message)."),
             "input_schema": {"type": "object", "properties": {
                 "variable": names,
                 "messages": {"type": "array", "items": {"type": "integer", "minimum": 1}}},
                 "required": ["variable"], "additionalProperties": False}},
            {"name": OPEN_TOOL,
             "description": (
                 "Open the card of a variable after your reply with its keys and no "
                 "card agent: to show it again, to set it to missing with [m] or to "
                 "approve it with [a]."),
             "input_schema": {"type": "object", "properties": {"variable": names},
                              "required": ["variable"], "additionalProperties": False}},
        ]

    # -- the status words --------------------------------------------------

    def status_words(self, name: str, arguments: Any) -> str | None:
        """The status line of one tool call: GLD names and counts only."""
        arguments = arguments if isinstance(arguments, Mapping) else {}
        variable = arguments.get("variable")
        shown = variable if isinstance(variable, str) and variable in self.template.blocks \
            else None
        if name == LIST_TOOL:
            section = arguments.get("section")
            if isinstance(section, str) and section.strip() in self._section_numbers():
                return f"Listing the GLD variables of section {section.strip()}"
            return "Listing the GLD variables"
        if name == CARD_TOOL:
            return f"Reading the card of {shown}" if shown else "Reading a card"
        if name == DEFINITION_TOOL:
            asked = [item for item in arguments.get("variables") or []
                     if isinstance(item, str) and item in self.template.blocks] \
                if isinstance(arguments.get("variables"), list) else []
            if len(asked) == 1:
                return f"Reading the GLD definition of {asked[0]}"
            return f"Reading the GLD definitions of {len(asked)} variables"
        if name == BLOCK_TOOL:
            return f"Reading the do-file block of {shown}" if shown \
                else "Reading a do-file block"
        if name in (CHANGE_TOOL, OPEN_TOOL):
            return f"Opening the card of {shown} after this reply" if shown \
                else "Opening a card after this reply"
        return None

    def _section_numbers(self) -> set[str]:
        return {number for number, _title in self.sections.values() if number}

    # -- the calls -----------------------------------------------------------

    def call(self, session: Any, name: str, arguments: Any) -> str:
        """One call of a general tool. The reply is JSON. ``session`` is the
        general session: its progress and its queue."""
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except ValueError:
                arguments = {}
        arguments = arguments if isinstance(arguments, Mapping) else {}
        handler: Callable[[Any, Mapping[str, Any]], str] = {
            LIST_TOOL: self._list, CARD_TOOL: self._card, DEFINITION_TOOL: self._definition,
            BLOCK_TOOL: self._block, CHANGE_TOOL: self._change, OPEN_TOOL: self._open,
        }[name]
        return handler(session, arguments)

    def _reply(self, session: Any, key: tuple[Any, ...], value: Mapping[str, Any]) -> str:
        session._record_evidence_key(key)
        return section_session._canonical_json(dict(value))

    def _variable(self, session: Any, arguments: Mapping[str, Any]) -> str | None:
        variable = arguments.get("variable")
        if not isinstance(variable, str) or variable not in self.template.blocks:
            return None
        return variable

    # tool 1 -------------------------------------------------------------------

    def rows(self, *, names: Iterable[str] | None = None, section: str | None = None,
             notes: bool = True) -> list[dict[str, Any]]:
        """The rows of list_variables, in template order. ``notes`` False
        leaves out the count of the do-file notes (the opening)."""
        wanted = set(names) if names is not None else None
        rows = []
        for name in self.names:
            number, _title = self.sections.get(name, ("", ""))
            if wanted is not None and name not in wanted:
                continue
            if section is not None and number != section \
                    and not number.startswith(section + "."):
                continue
            try:
                rows.append(self._row(name, number, notes=notes))
            except Exception:  # noqa: BLE001 - one row says so, and the list builds
                rows.append({"name": name, "section": number, "error": ROW_UNREADABLE})
        return rows

    def kind(self, name: str) -> str:
        if name in self._agents:
            return KIND_CARD
        if name in self._automatic:
            return KIND_AUTOMATIC
        if name in self._deferred:
            return KIND_HELD
        return KIND_NONE

    def _row(self, name: str, number: str, *, notes: bool) -> dict[str, Any]:
        state = self.chat.state
        kind = self.kind(name)
        row: dict[str, Any] = {"name": name, "section": number, "kind": kind}
        review = state.reviews.get(name)
        if review is None:
            if kind in (KIND_CARD, KIND_AUTOMATIC):
                row["outcome"] = NO_RUN_CARD
        else:
            row["outcome"] = review.outcome()
            if kind == KIND_CARD and review.attempt is not None:
                attempt = review.attempt()
                if attempt is not None:
                    row["origin"] = section_run._origin(attempt) or "model"
            if name in state.approved.stale:
                row["stale"] = True
            if notes and kind == KIND_CARD:
                count = len(proposal_review.read_notes(proposal_review.variable_notes_path(
                    run_common._harmonization_root(self.chat.survey), name)))
                if count:
                    row["notes"] = count
        if name in self.chat.changed:
            row["changed"] = True
        return row

    def section_titles(self) -> dict[str, str]:
        titles: dict[str, str] = {}
        for number, title in self.sections.values():
            if number:
                titles.setdefault(number, title)
        return titles

    def _list(self, session: Any, arguments: Mapping[str, Any]) -> str:
        names = arguments.get("names")
        if names is not None and (not isinstance(names, list)
                                  or not all(isinstance(item, str) for item in names)):
            return session._refused("names must be a list of GLD variable names.")
        section = arguments.get("section")
        section = section.strip() if isinstance(section, str) and section.strip() else None
        rows = self.rows(names=names, section=section)
        key = (LIST_TOOL, tuple(sorted(names or ())), section or "",
               section_session._canonical_json(rows))
        return self._reply(session, key, {"tool": LIST_TOOL, "rows": rows,
                                          "sections": self.section_titles()})

    # tool 2 -------------------------------------------------------------------

    def _card(self, session: Any, arguments: Mapping[str, Any]) -> str:
        variable = self._variable(session, arguments)
        if variable is None:
            return session._refused(NOT_A_VARIABLE.format(variable=arguments.get("variable")))
        parts = arguments.get("parts")
        if parts is None:
            parts = list(CARD_PARTS)
        if not isinstance(parts, list) or not all(item in CARD_PARTS for item in parts):
            return session._refused(BAD_PARTS.format(parts=", ".join(CARD_PARTS)))
        review = self.chat.state.reviews.get(variable)
        if review is None:
            return session._refused(NO_CARD.format(variable=variable))
        reply: dict[str, Any] = {"tool": CARD_TOOL, "variable": variable}
        try:
            reply["outcome"] = review.outcome()
        except Exception:  # noqa: BLE001 - the reply says so
            reply["outcome"] = None
        attempt = review.attempt() if review.attempt is not None else None
        try:
            identity = section_session._canonical_json(review.identity())
        except Exception:  # noqa: BLE001 - the key then holds no identity
            identity = ""
        if attempt is None:
            # An automatic card, or a card with no attempt.
            reply["kind"] = self.kind(variable)
            try:
                reply["reason"] = review.reason()
            except Exception:  # noqa: BLE001 - the reply says so
                reply["reason"] = None
            return self._reply(session, (CARD_TOOL, variable, tuple(parts), "", identity),
                               reply)
        reply["attempt"] = attempt.name
        for part in parts:
            try:
                reply.update(self._card_part(part, variable, attempt))
            except Exception:  # noqa: BLE001 - one part says so
                reply[part] = NOT_READ.format(part=part.replace("_", " "))
        key = (CARD_TOOL, variable, tuple(parts), attempt.name, identity)
        return self._reply(session, key, reply)

    def _card_part(self, part: str, variable: str, attempt: Path) -> dict[str, Any]:
        if part == "facts":
            state = proposal_review.inspect_attempt(attempt)
            return {"facts": proposal_review.conversation_facts(attempt),
                    "decision": state.decision}
        if part == "notes":
            return {"do_file_notes": proposal_review.do_file_notes(attempt),
                    "decision_notes": proposal_review.decision_notes(attempt)}
        if part == "second_look":
            return {"second_look": [str(line) for line in
                                    proposal_review.second_look_lines(attempt)]}
        if part == "comparison":
            record = benchmark_tools.read_record(attempt)
            stored = record.get(stored_compare.STORED) if isinstance(record, Mapping) else None
            rows = []
            if isinstance(stored, Mapping) and stored.get("variable") == variable:
                for group in stored.get("groups") or []:
                    if not isinstance(group, Mapping):
                        continue
                    for row in group.get("rows") or []:
                        if isinstance(row, Mapping):
                            rows.append({"measure": row.get("label"), "ours": row.get("ours"),
                                         "published": row.get("published"),
                                         "gap": row.get("gap"),
                                         "source": f"{group.get('source')} {group.get('year')}"})
            return {"comparison": rows}
        if part == "history":
            lines, _flags = card_log.history_lines(self.chat.survey, variable)
            return {"history": lines}
        raise ValueError(part)

    # tool 3 -------------------------------------------------------------------

    def _definition(self, session: Any, arguments: Mapping[str, Any]) -> str:
        asked = arguments.get("variables")
        if not isinstance(asked, list) or not 1 <= len(asked) <= MAX_DEFINITIONS \
                or not all(isinstance(item, str) for item in asked):
            return session._refused(TOO_MANY.format(count=MAX_DEFINITIONS))
        unknown = [item for item in asked if item not in self.template.blocks]
        if unknown:
            return session._refused(" ".join(NOT_A_VARIABLE.format(variable=item)
                                             for item in unknown))
        if self._codes is None:
            self._codes = _template_codes(self.template)
        pages = _var_pages()
        held = _deferred_words()
        found = []
        for name in dict.fromkeys(asked):
            entry: dict[str, Any] = {"variable": name, "kind": self.kind(name),
                                     "section": self.sections.get(name, ("", ""))[0]}
            path = pages.get(name)
            try:
                entry["page"] = path.read_text(encoding="utf-8") if path is not None else None
            except OSError:
                entry["page"] = None
            entry["template_block"] = self.template.block(name)
            label, codes = self._codes.get(name, (None, {}))
            entry["label"] = label
            entry["codes"] = {str(code): text for code, text in sorted(codes.items())}
            entry["fixed_lines"] = fixed_lines(self.template, name)
            if name in held:
                entry["hold"] = held[name]
            found.append(entry)
        key = (DEFINITION_TOOL, tuple(sorted(dict.fromkeys(asked))))
        return self._reply(session, key, {"tool": DEFINITION_TOOL, "variables": found})

    # tool 4 -------------------------------------------------------------------

    def _block(self, session: Any, arguments: Mapping[str, Any]) -> str:
        variable = self._variable(session, arguments)
        if variable is None:
            return session._refused(NOT_A_VARIABLE.format(variable=arguments.get("variable")))
        reply: dict[str, Any] = {"tool": BLOCK_TOOL, "variable": variable}
        block = None
        draft = newest_draft(self.chat.survey)
        if draft is not None:
            folder, manifest = draft
            try:
                text = (folder / manifest["candidate"]).read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                text = ""
            block = tagged_block(text, variable)
            if block is not None:
                reply["source"] = FROM_DRAFT
                reply["draft"] = f"{folder.parent.name}/{folder.name}"
                reply["made_at_utc"] = _utc(folder / "export.json")
                pending = manifest.get("pending")
                if isinstance(pending, Mapping) and variable in pending:
                    reply["placeholder_reason"] = pending[variable]
        if block is None:
            review = self.chat.state.reviews.get(variable)
            attempt = None
            if review is not None and review.attempt is not None:
                try:
                    attempt = review.attempt()
                except Exception:  # noqa: BLE001 - the template block then shows
                    attempt = None
            rendered = attempt / proposal_review.RENDERED_BLOCK if attempt is not None \
                else None
            if rendered is not None and rendered.is_file():
                block = rendered.read_text(encoding="utf-8")
                reply["source"] = FROM_CARD
                reply["attempt"] = attempt.name
                try:
                    reply["decision_notes"] = proposal_review.decision_notes(attempt)
                except proposal_review.ProposalReviewError:
                    pass
        if block is None:
            reply["source"] = FROM_TEMPLATE
            if self.kind(variable) in (KIND_HELD, KIND_NONE):
                import export_do  # noqa: PLC0415

                reply["placeholder"] = export_do.placeholder_comment(PLACEHOLDER_REASON)
        reply["block"] = block
        reply["template_block"] = self.template.block(variable)
        key = (BLOCK_TOOL, variable, reply["source"], section_session._canonical_json(block))
        return self._reply(session, key, reply)

    # tools 9 and 10 -----------------------------------------------------------

    def _queue(self, session: Any, item: QueuedCard) -> bool:
        """Put ``item`` in the queue of the message. False when the same
        card with the same messages is already there."""
        queue = session.queue
        for index, held in enumerate(queue):
            if held.variable == item.variable:
                if held == item:
                    return False
                queue[index] = item
                return True
        queue.append(item)
        return True

    def _card_review(self, session: Any, arguments: Mapping[str, Any]
                     ) -> tuple[str | None, Any, str | None]:
        variable = self._variable(session, arguments)
        if variable is None:
            return None, None, NOT_A_VARIABLE.format(variable=arguments.get("variable"))
        review = self.chat.state.reviews.get(variable)
        try:
            shown = review is not None and review.has_card()
        except Exception:  # noqa: BLE001 - a card that cannot be read
            shown = False
        if not shown:
            return variable, None, None
        return variable, review, None

    def _change(self, session: Any, arguments: Mapping[str, Any]) -> str:
        variable, review, refusal = self._card_review(session, arguments)
        if refusal is not None:
            return session._refused(refusal)
        if review is None:
            session._made_no_progress()
            return section_session._canonical_json(
                {"tool": CHANGE_TOOL, "status": "no_card", "variable": variable,
                 "result": NO_CARD.format(variable=variable)})
        current = session.message_number
        numbers = self.chat.message_numbers(current)
        asked = arguments.get("messages")
        if asked is None:
            asked = [current]
        if not isinstance(asked, list) or not asked \
                or not all(isinstance(item, int) and not isinstance(item, bool)
                           for item in asked):
            return session._refused(NOT_NUMBERS)
        for number in asked:
            if number not in numbers:
                return session._refused(NOT_A_MESSAGE.format(
                    number=number, first=min(numbers), last=max(numbers)))
        messages = tuple(sorted(set(asked)))
        try:
            talks = review.talks() if review.talks is not None else False
        except Exception:  # noqa: BLE001 - the card then opens with its keys
            talks = False
        item = QueuedCard("change", variable, messages)
        if self._queue(session, item):
            session._made_progress()
        else:
            session._made_no_progress()
        return section_session._canonical_json({
            "tool": CHANGE_TOOL, "status": "queued" if talks else "no_card_agent",
            "variable": variable, "messages": list(messages),
            "result": QUEUED if talks else QUEUED_NO_AGENT})

    def _open(self, session: Any, arguments: Mapping[str, Any]) -> str:
        variable, review, refusal = self._card_review(session, arguments)
        if refusal is not None:
            return session._refused(refusal)
        if review is None:
            session._made_no_progress()
            return section_session._canonical_json(
                {"tool": OPEN_TOOL, "status": "no_card", "variable": variable,
                 "result": NO_CARD.format(variable=variable)})
        if self._queue(session, QueuedCard("open", variable)):
            session._made_progress()
        else:
            session._made_no_progress()
        return section_session._canonical_json(
            {"tool": OPEN_TOOL, "status": "queued", "variable": variable,
             "result": QUEUED_OPEN})
def message_request(turns: Sequence[Any], numbers: Sequence[int]) -> dict[str, Any]:
    """The card request of a change (RunState.card_requests): the exact text
    of the last listed message as "first", and each other listed message
    with its UTC date and the reply of the general agent as "earlier". The
    texts come from the turns of the chat, never from the model."""
    chosen = [turn for turn in turns if turn.number in set(numbers)]
    chosen.sort(key=lambda turn: turn.number)
    if not chosen:
        return {"first": "", "earlier": []}
    last = chosen[-1]
    return {"first": last.text,
            "earlier": [{"number": turn.number, "at": turn.date, "text": turn.text,
                         "reply": turn.reply or ""} for turn in chosen[:-1]]}


class TalkCards:
    """The read tools of the general agent in the talk on one card (Added
    2026-11-14, earlier cards in the card talk).

    Owner, 2026-11-13: "the variable card agent should be able to check
    those information in the previous cards". The talk reads the other
    cards of the run with list_variables, read_card, read_gld_definition
    and read_dofile_block. They are the tools of the general agent, with
    the same replies, so one card gives one answer. They change nothing.
    ``state`` is the run state (section_run.RunState) and ``survey`` the
    survey folder. No card changes in the talk, so ``changed`` is empty."""

    names = TALK_TOOLS

    def __init__(self, state: Any, survey: Path | str, *,
                 current: str | None = None) -> None:
        chat = SimpleNamespace(state=state, survey=Path(survey), changed=frozenset(),
                               template=template_adapter.Template.from_path())
        self.general = GeneralTools(chat)
        # CHANGED (2026-11-14, go back to a card): ``current`` names the card
        # of the talk in the card pass. Only that talk gets go_to_card.
        self.current = current
        if current is not None:
            self.names = TALK_TOOLS | {GO_TOOL}

    @property
    def queued(self) -> str | None:
        """The earlier card that go_to_card queued (state.go_to), or None."""
        if self.current is None:
            return None
        return getattr(self.general.chat.state, "go_to", None)

    def schemas(self) -> list[dict[str, Any]]:
        """The schemas of the read tools, each with TALK_NOTE, and
        go_to_card in the talk of the card pass."""
        found = [{**schema, "description": schema["description"] + TALK_NOTE}
                 for schema in self.general.schemas() if schema["name"] in TALK_TOOLS]
        if self.current is not None:
            found.append({
                "name": GO_TOOL,
                "description": (
                    "Go back to an earlier card of this run when the person asks "
                    "for it. The talk on this card ends after your reply. Then the "
                    "earlier card opens with its keys, and the person decides it "
                    "again. This card has no decision and shows again after the "
                    "earlier card. A new decision on the earlier card runs the "
                    "later cards that read it again. Use this tool only when the "
                    "person asks to go back to that card."),
                "input_schema": {"type": "object", "properties": {"variable": {
                    "type": "string",
                    "description": "The GLD variable name of the earlier card."}},
                    "required": ["variable"], "additionalProperties": False}})
        return found

    def status_words(self, name: str, arguments: Any) -> str | None:
        if name == GO_TOOL and self.current is not None:
            return self.general.status_words(OPEN_TOOL, arguments)
        return self.general.status_words(name, arguments) if name in TALK_TOOLS else None

    def call(self, session: Any, name: str, arguments: Any) -> str:
        """One call of a read tool, or of go_to_card. ``session`` is the card
        talk: it gives the refusals and records the progress."""
        if name == GO_TOOL and self.current is not None:
            return self._go(session, arguments)
        if name not in TALK_TOOLS:
            raise ValueError(name)
        return self.general.call(session, name, arguments)

    def _go(self, session: Any, arguments: Any) -> str:
        """go_to_card: queue an earlier card of the run in state.go_to. It
        changes no decision. The card loop opens the card after the talk."""
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except ValueError:
                arguments = {}
        arguments = arguments if isinstance(arguments, Mapping) else {}
        variable, review, refusal = self.general._card_review(session, arguments)
        if refusal is not None:
            return session._refused(refusal)
        if review is None:
            return session._refused(NO_CARD.format(variable=variable))
        if variable == self.current:
            return session._refused(GO_SAME.format(variable=variable))
        order = list(self.general.chat.state.reviews)
        if self.current not in order or order.index(variable) > order.index(self.current):
            return session._refused(GO_LATER.format(variable=variable,
                                                    current=self.current))
        self.general.chat.state.go_to = variable
        session._made_progress()
        return section_session._canonical_json(
            {"tool": GO_TOOL, "status": "queued", "variable": variable,
             "result": GO_QUEUED.format(variable=variable, current=self.current)})
