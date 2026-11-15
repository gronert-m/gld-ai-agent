"""Read the questionnaire once for the labor-status agent.

CHANGED (2026-09-29, questionnaire read): the first step of the labor-status
run is a short model session that reads the full questionnaire files and
submits one extract: the questionnaire items that the labor-status agent
needs, and the printed universe filter of the labor module. Code validates
the extract and saves it once per payload revision. The labor-status session
and its revision then get the extract as text and not the full PDFs.

The extract uses the question shape of the lstatus output schema, so there is
no second format. The saved file holds the extract and the payload revision
only. The payload revision covers the files of Doc/Questionnaires. The files
of Doc/Technical are listed when a session opens. A changed Technical file
gets a new id, and a saved find that cites the old id stops with its file
named.

CHANGED (2026-09-30, GEO section run): the same session class also runs the
find session of a section. One short model session reads the full
questionnaires once, with a brief of the section variables and a column
index of the assembled dataset. It submits the section questions and a
shortlist of up to five columns (25 since 2026-10-20, MAX_FIND_COLUMNS) for
each variable, or no_source with a reason. It does not classify or code anything. Code checks each column
name, question id, document id and page, and saves the result once per
section and payload revision. The lstatus reader keeps every text and every
file name.

CHANGED (2026-10-01, B4a items 8 and 12): the find and the lstatus read also
record the variables of a data layout or a codebook in ``layout_variables``,
next to ``questions``: the name, the label, the codes and their labels, the
document and the page or sheet. Owner, 2026-10-01: "shouldnt find agent, once
seeing that, just do an extract of that as well, i mean the excel file?" and
"Yes!". The key is optional, so every saved find and extract stays valid.
The runtime checks the documents, the pages and the sheets of the items, and
a file read counts as progress once for each search and each part.

CHANGED (2026-10-02, document access): the find and the reader get the
document list of document_access. Owner, 2026-10-01: "we have to let the
agent decide where to look not impose that it should look for the
questionnaire". A set of 25 questionnaire pages or fewer stays attached.
When the session has a new document (a questionnaire PDF that is not
attached, a file of Doc/Technical or a DDI codebook), the opening holds
``documents`` (the facts of each document) in place of ``questionnaires``
and ``log_index`` (questionnaire_log.index), and the session gets the
search and page tools over the PDFs that it does not attach, the file tool
over every listed file, and read_questionnaire_log when the index has a
row. The session then checks that the chain read each page that it cites in
a document that it did not attach. A session with no new document keeps the
opening, the tools and the checks of before. Each new find and extract
record holds a value-free ``reads`` summary, and code appends each accepted
item to the questionnaire log.

CHANGED (2026-10-03, hotfix): the find and the read save their result at
acceptance. Owner, 2026-10-03: "so its weird because find worked? and it
still didnt save". The session calls ``on_accept`` inside the tool call that
the check accepts, and the stop hook of the runner then sends no other
request. A later failure (the request audit, a gateway error of a runner
that sends one more request) keeps the saved result and prints one line.
A find or a read that fails gives a reason line (failure_reason): the
requests, the submissions and the error codes of the last check, with no
data value.

CHANGED (2026-10-03, hotfix, verifier round 1): a find or a read that is
about to stop for no progress, with no accepted result, first sends one last
request with the last-request notice (_queue_stall_notice). The check of the
cited rows and the questionnaire log fold each text once, and a long loop
shows "checking the find result: item N of M" (or "writing the
questionnaire log: item N of M") on the live line.

CHANGED (2026-10-04, find variables): the find of a section covers only its
find variables, the variables that go to the model. The run leaves out
the variables that code builds with no model call and whose find entry no
code reads (section_run.run_agent, find_variables). The brief, the output
schema and the check of the find name only these variables, and the saved
record lists them in ``variables``. A saved find with no ``variables`` (a
find of before) covers every assigned variable and still loads. Owner,
2026-10-04: "Ok make sure that the find also does not happen for the 8 of
the 14 SUR variables... that indeed doesnt make sense!"

CHANGED (2026-10-05, option B): the read runs for the LS payload, which holds
the tasks of minlaborage, lstatus and icls_v. lstatus has no payload of its
own (the LAB payload) and no session of its own now, so the extract is the
LS find (find_from_extract), and the LS fill builds lstatus. The lstatus
entry of that find has no column, every question id of the extract and the
classification "several questions"; the check of an extract find allows an
entry with no column for every variable (find_schema, ``extract``). With no
saved extract for the LS payload, the saved extract of the LAB payload of
before is used for free when it was made from the same assembly and the same
questionnaire files and still passes its check (saved_extract,
_legacy_extract). The lstatus review (2026-10-04), option B: "B must keep the
extract as the LS find, the labor_universe key in the evidence, the prompt
rule, and the skip at checker_layer._scope_printed".

CHANGED (2026-10-06, document map): each find and the LS read get the map
slice of their agent (map_slice, Codes/docmap/docmap_use.py) when the
survey has a stored map with model facts. The opening then holds
``document_map``, and the prompt keeps the passage between its map marker
lines: read the map first, then open its pages, and search the whole
document when the map says nothing or the page does not answer. A survey
with no stored map adds no slice, so its opening and its prompt keep their
bytes. After an accepted find or read, a free recall check compares the
cited pages and facts with the map (docmap/recall.jsonl). Owner,
2026-10-06: "each find agent can prioritize the information provided in
that page map before scrolling elsewhere".
"""
from __future__ import annotations

import copy
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import document_access  # noqa: E402
import document_text  # noqa: E402
import questionnaire_log  # noqa: E402
import readiness_chat  # noqa: E402
import route_chain  # noqa: E402
import section_session  # noqa: E402
import session_limits  # noqa: E402
import talk_transcript  # noqa: E402 - Added (2026-11-12, session record)
from section_session import SectionSessionError  # noqa: E402

VARIABLE = "lstatus"
AGENT_NAME = "lstatus-questionnaire-reader"
PROMPT = HERE / "prompts" / "lstatus-questionnaire-reader.md"
TOOL_NAME = "submit_questionnaire_extract"
# CHANGED (2026-09-30, B1 run loop): the value lives in session_limits, so
# the plan page can read it with no model module.
MAX_READ_REQUESTS = session_limits.MAX_READ_REQUESTS
FOLDER = "questionnaire-extracts"
# CHANGED (2026-10-27, check audit): MAX_LOCATIONS (40) is gone. The checks
# cut the error list to 40, so a find with more than 40 errors never showed
# progress. Each error is a short location with no value. Owner,
# 2026-10-26: "Stop being so anal."
# The find session of a section (2026-09-30, GEO section run).
FIND_AGENT = "section-find"
FIND_PROMPT = HERE / "prompts" / "section-find.md"
FIND_TOOL = "submit_section_find"
FIND_FOLDER = "find"
SECTIONS_FOLDER = "sections"
# The find of the labor-status agent, built by code from the saved lstatus
# extract (2026-09-30, B1 run loop). Only the agent LS has it.
EXTRACT_FIND_AGENT = "lstatus-extract"
EXTRACT_FIND_SECTION = "LS"
# CHANGED (2026-10-04, routes build, addition C): the reason of the
# classification of the LS find, which code builds from the extract.
EXTRACT_FIND_REASON = ("Code built this find from the lstatus extract; the "
                       "variable takes one fixed value.")
# CHANGED (2026-10-05, option B): the reason of the classification of a route
# variable of the LS find (lstatus): its value needs the questions of the
# labor module.
EXTRACT_ROUTE_REASON = ("Code built this find from the lstatus extract; the "
                        "value needs the questions of the labor module.")
# CHANGED (2026-10-20, find cap): a find entry lists up to 25 columns. It was
# 5. The cap is a maximum: the find lists only the columns that can give the
# variable, the best first, and an entry still needs one column. The list of
# question ids has no cap. A saved find with 5 columns or fewer stays valid.
# Owner, 2026-10-20: "we should raise it to 25 columns for candidates for
# all, not just Tier 1 or lstatus but make sure this is the maximum not
# populate 25 columns by default".
MAX_FIND_COLUMNS = 25
MAX_REASON_CHARS = 300
# CHANGED (2026-10-05, find check): the one dim line of the find entries
# that the check drops, because their variables left the brief
# (SectionFindSession._submit).
DROPPED_ENTRY = ("The {section} find gave an entry for {names}, which the "
                 "find does not cover, so the check drops it.")
DROPPED_ENTRIES = ("The {section} find gave entries for {names}, which the "
                   "find does not cover, so the check drops them.")
# CHANGED (2026-10-27, check audit): the one dim line of the bad items that
# the check drops from an accepted find (drop_bad_items), for example "The
# EDU find gave 3 items that the check cannot use, so the check drops them:
# 2 questions and 1 column of educat7." One bad item refused the whole find
# before. Owner, 2026-10-17: "checks flag, never block".
LEFT_OUT_LINE = ("The {section} {what} gave {count} that the check cannot use, so "
                 "the check drops {them}: {items}.")
# The words of each kind of item (one, many). The name of a variable comes
# from the brief, so a line never prints a name that only the model gave.
LEFT_OUT_WORDS = {
    "question": ("question", "questions"),
    "labor_universe": ("printed labor filter", "printed labor filters"),
    "layout": ("layout entry", "layout entries"),
    "layout_code": ("code of a layout entry", "codes of layout entries"),
    "column_match": ("column match of a layout entry",
                     "column matches of layout entries"),
    "column": ("column of {variable}", "columns of {variable}"),
    "question_id": ("question id of {variable}", "question ids of {variable}"),
}
# The rounds of drop_bad_items: a dropped question can make a question id of
# the shortlist unknown, which the next round drops.
DROP_ROUNDS = 4
# CHANGED (2026-10-03, hotfix): the live line of a long loop over the cited
# items of a find or an extract (the check of the cited rows, and the
# questionnaire log). It shows first after ITEM_LINE_SECONDS, and then at
# most once every ITEM_LINE_SECONDS, so a short loop prints nothing new.
# Owner, 2026-10-03: "its been checking the find result for 10 minutes
# now.. whsts goin gon".
ITEM_LINE = "{words}: item {number:,} of {total:,}"
ITEM_LINE_SECONDS = 1.0
LOG_WORDS = "writing the questionnaire log"
# CHANGED (2026-10-06, document map): the passage of the find and read
# prompts between the map marker lines stays only in a session whose
# opening holds ``document_map`` (prompt_for_map). A session with no map
# keeps the prompt bytes of before. The marker lines never reach the model.
_MAP_PASSAGE = re.compile(r"^<!-- map -->\n(?P<body>.*?)^<!-- end map -->\n",
                          re.M | re.S)


def prompt_for_map(text: str, has_map: bool) -> str:
    """The prompt text with the map passage only when the opening holds a
    map slice (Added 2026-10-06, document map)."""
    return _MAP_PASSAGE.sub(lambda found: found["body"] if has_map else "",
                            str(text))


def _docmap_use() -> Any:
    """The docmap_use module of Codes/docmap (Added 2026-10-06)."""
    folder = str(HERE.parent / "docmap")
    if folder not in sys.path:
        sys.path.insert(0, folder)
    import docmap_use  # noqa: PLC0415

    return docmap_use


def _map_sections(agent: str, variables: Sequence[str] | None) -> list | None:
    """The sections of the document map that a bundled agent reads, or None
    for an agent with a section of its own.

    Tier 1 reads the sections of the agents of its variables. The agent
    Secondary activity (Added 2026-11-12, section 10) has no section of its
    own in the document map: the map prompt keeps its nine agents, so a
    stored map stays valid. It reads the sections of the primary
    counterparts of its variables: main job, industry, occupation and wage.
    """
    catalog = section_session.schema_catalog
    second = agent in catalog.AGENT_CODES and any(
        name in catalog.SECOND_JOB for name in catalog.agent_variables(agent))
    if agent != "TIER1" and not second:
        return None
    names = list(variables or ()) or (list(catalog.agent_variables(agent)) if second else [])
    return list(dict.fromkeys(
        catalog.agent_of(catalog.primary_of(name)) for name in names))


def map_slice(survey: Path | str, documents: Any,
              agent: str, variables: Sequence[str] | None = None
              ) -> dict[str, Any] | None:
    """The ``document_map`` part of the opening of ``agent``, or None when
    no listed document has a stored map with model facts (Added 2026-10-06,
    document map). A survey with no stored map gets None, so its opening
    and its prompt keep their bytes. An error gives None."""
    try:
        use = _docmap_use()
        sections = _map_sections(agent, variables)
        if sections is None:
            return use.slice_for(survey, documents, agent)
        slices = [found for code in sections if code is not None
                  for found in [use.slice_for(survey, documents, code, extra_agent=agent)]
                  if found is not None]
        if not slices:
            return None
        return {
            "section": agent,
            "documents": [{**item, "section": found["section"]}
                          for found in slices for item in found["documents"]],
            "not_mapped": list(dict.fromkeys(
                name for found in slices for name in found.get("not_mapped", []))),
        }
    except Exception:  # noqa: BLE001 - a map never stops a session
        return None


def _show_map_read(slice_: dict | None, say: Callable | None) -> None:
    try:
        _docmap_use()
        import docmap_view
        for line in docmap_view.live_lines(slice_):
            _say_line(say, line)
    except Exception:
        pass


def _recall_check(survey: Path | str, documents: Any, agent: str,
                  result: Any, source: str, say: Callable | None = None) -> None:
    """The free recall check of an accepted find or read (Added
    2026-10-06, document map): code compares its cited pages and facts with
    the stored maps and writes docmap/recall.jsonl. It never stops a run."""
    try:
        sections = _map_sections(agent, list(result.get("shortlist", {}))) \
            if isinstance(result, Mapping) else None
        records = _docmap_use().recall_check(survey, documents, agent, result,
                                            source=source, sections=sections)
        for record in records:
            for flag in record.get("flags", []):
                _say_line(say, "⚑ " + flag["said"])
    except Exception:  # noqa: BLE001 - the check is free and optional
        pass


class SavedExtractError(SectionSessionError):
    """A saved extract exists for this payload revision, but it is not valid.

    CHANGED (2026-10-27, check audit): ``path`` is the saved file, so the run
    can move it into the archive (section_run). None when no file is known."""

    def __init__(self, message: str = "", *, path: Path | None = None) -> None:
        super().__init__(message)
        self.path = path


class NoSavedExtract(SectionSessionError):
    """No extract is saved for this payload revision, and the caller may not
    read the questionnaire now (Added 2026-10-04, lstatus fix A2). The
    lstatus session of the run raises it in place of a paid read."""


# CHANGED (2026-10-04, lstatus fix A2, F12): the reason of an LS find when
# the survey has no document at all. It was "The questionnaire extract has
# no question, so the labor-status find cannot be built", also when no read
# ran.
NO_DOCUMENT = ("The survey has no questionnaire, Doc/Technical file or DDI "
               "codebook, so the labor-status find cannot be built")


def _original_text() -> dict[str, Any]:
    return {"type": ["string", "null"], "description": (
        "The text as printed when it is not in English. Null when the "
        "questionnaire prints it in English.")}


def question_schema(output_schema: Mapping[str, Any]) -> dict[str, Any]:
    """The question shape of the extract and the find, from the output schema.

    A question keeps the output-schema shape without ``applies_if`` and
    ``evidence_refs``, which describe the data, and adds ``text_original``.
    """
    try:
        question = copy.deepcopy(dict(output_schema["$defs"]["question"]))
        properties = question["properties"]
        option = properties["options"]["items"]
    except (KeyError, TypeError) as error:
        raise SectionSessionError(
            "The output schema has no question shape for the extract"
        ) from error
    for name in ("applies_if", "evidence_refs"):
        properties.pop(name, None)
    original = _original_text()
    properties["text_original"] = dict(original)
    properties["universe"] = {"type": ["string", "null"], "description": (
        "Who is asked this question, in questionnaire terms (the printed "
        "'asked if' rule)."), }
    properties["routing"] = {"type": ["string", "null"], "description": (
        "The printed skip instruction of the question or its options.")}
    properties["reference_period"] = {"type": ["string", "null"], "description": (
        "The recall period printed in the question.")}
    question["required"] = [name for name in question.get("required", [])
                            if name in properties] + ["text_original"]
    option["properties"]["text_original"] = dict(original)
    option["required"] = [*option.get("required", []), "text_original"]
    if "$ref" in json.dumps(question):
        raise SectionSessionError("The extract question shape has a reference")
    return question


def layout_schema() -> dict[str, Any]:
    """The shape of one layout variable (Added 2026-10-01, B4a item 8).

    SPEC.md item 8: "the name, the label, the codes and their labels, the
    file and the sheet or page". The file is the document id, as for a
    question. A PDF item has its page and ``sheet`` null. A workbook item has
    page 1 and its sheet. Any other file has page 1 and ``sheet`` null.
    Optional column matches are the agent's interpretation, separate from
    the printed name and labels. A document-only reader may leave them out."""
    return {
        "type": "object",
        "description": "One variable that a data layout or a codebook lists.",
        "properties": {
            "name": {"type": "string", "minLength": 1, "maxLength": 128,
                     "description": (
                         "The variable name or item identifier as printed in "
                         "the document; it may differ from the assembled "
                         "column name.")},
            "label": {"type": ["string", "null"], "minLength": 1},
            "codes": {"type": "array", "items": {
                "type": "object",
                "properties": {"code": {"type": ["string", "number"]},
                               "label": {"type": "string", "minLength": 1}},
                "required": ["code", "label"],
                "additionalProperties": False}},
            "document_id": {"type": "string", "minLength": 1},
            "page": {"type": "integer", "minimum": 1},
            "sheet": {"type": ["string", "null"], "minLength": 1},
            "column_matches": {
                "type": "array",
                "description": (
                    "Suggested matches to assembled columns, based on meaning, "
                    "wording, response codes and survey context. Names need not "
                    "match. Omit or leave empty when the link is unresolved or "
                    "the column inventory is unavailable; fill can investigate."),
                "items": {
                    "type": "object",
                    "properties": {
                        "column": {"type": "string", "minLength": 1,
                                   "description": (
                                       "An exact name from the assembled "
                                       "column inventory.")},
                        "reason": {"type": "string", "minLength": 1,
                                   "description": (
                                       "The evidence supporting this link and "
                                       "any remaining ambiguity; this is "
                                       "reasoning, not a source quotation.")},
                    },
                    "required": ["column", "reason"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["name", "label", "codes", "document_id", "page", "sheet"],
        "additionalProperties": False,
    }


def extract_schema(output_schema: Mapping[str, Any]) -> dict[str, Any]:
    """The object-root schema of one extract, from the output schema.

    CHANGED (2026-10-01, B4a item 8): the optional ``layout_variables``."""
    question = question_schema(output_schema)
    original = _original_text()
    universe = {
        "type": "object",
        "description": (
            "The universe filter printed for the labor module, for example "
            "an age filter, with its page."),
        "properties": {
            "document_id": {"type": "string", "minLength": 1},
            "page": {"type": "integer", "minimum": 1},
            "text_original": dict(original),
            "text_en": {"type": "string", "minLength": 1},
        },
        "required": ["document_id", "page", "text_original", "text_en"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {
            "questions": {"type": "array", "items": question, "minItems": 0},
            "labor_universe": {"oneOf": [universe, {"type": "null"}]},
            "layout_variables": {"type": "array", "items": layout_schema()},
        },
        "required": ["questions", "labor_universe"],
        "additionalProperties": False,
    }


def _schema_names(schema: Any) -> set[str]:
    """Every property name of the schema, for value-free error locations."""
    names: set[str] = set()
    if isinstance(schema, Mapping):
        for key, value in schema.items():
            if key == "properties" and isinstance(value, Mapping):
                names.update(str(name) for name in value)
            names |= _schema_names(value)
    elif isinstance(schema, list):
        for item in schema:
            names |= _schema_names(item)
    return names


def _location(parts: Sequence[Any], names: set[str]) -> str:
    safe: list[str] = []
    for part in parts:
        if isinstance(part, int) and not isinstance(part, bool) and part >= 0:
            safe.append(str(part))
        elif isinstance(part, str) and part in names:
            safe.append(part)
        else:
            break
    return "/" + "/".join(safe)


def validate_extract(
    extract: Any,
    schema: Mapping[str, Any],
    page_counts: Mapping[str, int],
    *,
    sheets: Mapping[str, Sequence[str]] | None = None,
) -> list[str]:
    """The value-free error locations of one extract. Empty means valid.

    A location names schema properties and array indexes only, with the
    schema keyword that failed. It never holds a submitted value.

    CHANGED (2026-10-01, B4a item 8): the layout variables are checked too.
    ``sheets`` (the sheets of each workbook) adds the sheet check of a
    submission. A saved file is checked with no sheets.
    """
    from jsonschema import Draft7Validator  # noqa: PLC0415

    names = _schema_names(schema)
    found: list[str] = []
    for error in Draft7Validator(schema).iter_errors(extract):
        text = f"{_location(list(error.absolute_path), names)} ({error.validator})"
        if text not in found:
            found.append(text)
    if found:
        return found
    found = _question_errors(extract["questions"], page_counts)
    if extract["labor_universe"] is not None:
        found += _place_errors("/labor_universe", extract["labor_universe"],
                               page_counts)
    if "layout_variables" in extract:
        found += _layout_errors(extract["layout_variables"], page_counts,
                                sheets)
    return found


def _place_errors(prefix: str, item: Mapping[str, Any],
                  page_counts: Mapping[str, int]) -> list[str]:
    """The document and page errors of one cited item."""
    document_id = item.get("document_id")
    if document_id not in page_counts:
        return [f"{prefix}/document_id (unknown document id)"]
    if item.get("page", 0) > page_counts[document_id]:
        return [f"{prefix}/page (page outside 1-{page_counts[document_id]})"]
    return []


def _question_errors(questions: Sequence[Mapping[str, Any]],
                     page_counts: Mapping[str, int]) -> list[str]:
    """The repeated ids, unknown documents and outside pages of questions."""
    found: list[str] = []
    seen: set[str] = set()
    for index, question in enumerate(questions):
        if question["id"] in seen:
            found.append(f"/questions/{index}/id (repeated id)")
        seen.add(question["id"])
        found += _place_errors(f"/questions/{index}", question, page_counts)
    return found


def _layout_errors(items: Sequence[Mapping[str, Any]],
                   page_counts: Mapping[str, int],
                   sheets: Mapping[str, Sequence[str]] | None = None,
                   column_names: Sequence[str] | None = None,
                   ) -> list[str]:
    """The value-free errors of the layout variables (Added 2026-10-01, B4a
    item 8): an unknown document or a page outside it; with ``sheets``, a
    workbook item with no sheet or an unknown sheet, and a sheet on another
    document; a variable named twice in one document and sheet; a code
    given twice in one item. Suggested column matches must name existing
    columns when an inventory is available and give a reason. Printed and
    assembled names are never required to match. No location holds a
    submitted value."""
    found: list[str] = []
    seen: set[tuple[Any, ...]] = set()
    known = set(column_names) if column_names is not None else None
    for index, item in enumerate(items):
        prefix = f"/layout_variables/{index}"
        found += _place_errors(prefix, item, page_counts)
        document_id = item.get("document_id")
        sheet = item.get("sheet")
        if sheets is not None and document_id in page_counts:
            if document_id in sheets:
                if sheet is None:
                    found.append(f"{prefix}/sheet (missing sheet)")
                elif sheet not in sheets[document_id]:
                    found.append(f"{prefix}/sheet (unknown sheet)")
            elif sheet is not None:
                found.append(f"{prefix}/sheet (not a workbook)")
        key = (document_id, sheet, str(item.get("name", "")).casefold())
        if key in seen:
            found.append(f"{prefix}/name (repeated variable)")
        seen.add(key)
        codes: set[str] = set()
        for number, entry in enumerate(item.get("codes") or []):
            code = json.dumps(entry.get("code"))
            if code in codes:
                found.append(f"{prefix}/codes/{number}/code (repeated code)")
            codes.add(code)
        matches: set[str] = set()
        for number, match in enumerate(item.get("column_matches") or []):
            location = f"{prefix}/column_matches/{number}"
            column = match["column"]
            if known is not None and column not in known:
                found.append(f"{location}/column (unknown column)")
            if column in matches:
                found.append(f"{location}/column (repeated column)")
            matches.add(column)
            if not match["reason"].strip():
                found.append(f"{location}/reason (empty reason)")
    return found


def page_texts(extract: Mapping[str, Any] | None, document_id: str,
               page: int) -> list[str]:
    """The extract texts of one page: question and option texts, original
    and English, and the printed labor universe filter.

    CHANGED (2026-10-01, B4a item 8): also the name, the label and each code
    label of the layout variables of the page. The checker then counts a
    quote of a layout label as an extract-matched quote, so the fill can
    work from the extract (item 12)."""
    if not isinstance(extract, Mapping):
        return []
    texts: list[str] = []
    items = [item for item in extract.get("questions") or []
             if isinstance(item, Mapping)]
    universe = extract.get("labor_universe")
    if isinstance(universe, Mapping):
        items.append(universe)
    for item in items:
        if item.get("document_id") != document_id or item.get("page") != page:
            continue
        texts += [item.get("text_original"), item.get("text_en")]
        for option in item.get("options") or []:
            if isinstance(option, Mapping):
                texts += [option.get("text_original"), option.get("text_en")]
    for item in extract.get("layout_variables") or []:
        if not isinstance(item, Mapping) or item.get("document_id") != document_id \
                or item.get("page") != page:
            continue
        texts += [item.get("name"), item.get("label")]
        texts += [code.get("label") for code in item.get("codes") or []
                  if isinstance(code, Mapping)]
    return [text for text in texts if isinstance(text, str) and text.strip()]


def tool_schema(schema: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "name": TOOL_NAME,
        "description": (
            "Submit the questionnaire extract for the labor-status agent and, "
            "when a document lists variables, the layout_variables. The "
            "runtime checks the document ids, the pages, the sheets and the "
            "required fields."
        ),
        "input_schema": dict(schema),
    }


class QuestionnaireReadSession:
    """One short model session that returns one validated extract.

    The full questionnaire PDFs are attached once. A listed file that is not
    a PDF is read with read_questionnaire_file. There is no search tool and
    no page tool, because the PDFs are attached whole. A bad extract gets a
    repair reply, and the model sends the full extract again. CHANGED
    (2026-10-27, check audit): under the progress rule of the variable
    sessions (_failure_progress). It was the MAX_REPAIRS rule.

    CHANGED (2026-10-02, document access): with ``documents`` (a
    document_access.DocumentSet) that holds a new document, the session
    attaches only the PDFs of the attach rule, reads the others with the
    search and page tools, reads the log with read_questionnaire_log, and
    checks that it saw each cited page (_seen_errors). The last allowed
    request carries a notice while no result is accepted.

    CHANGED (2026-09-30, GEO section run): the names, texts and checks are
    class attributes and hooks, so SectionFindSession uses the same
    machinery. The values below are the lstatus values of 757909d.
    """

    AGENT = AGENT_NAME
    PROMPT_PATH = PROMPT
    TOOL = TOOL_NAME
    # CHANGED (2026-10-20, find limit): __init__ sets the limit of each
    # session from _request_limit(): 20 for the read and the find of a
    # section, 200 for the tier 1 find. The class value is the limit of 20.
    MAX_REQUESTS = MAX_READ_REQUESTS
    # The name in the prompt cache key and in the request log. The find
    # session sets them per section before this __init__ runs.
    cache_name = VARIABLE
    log_variable = VARIABLE
    # CHANGED (2026-10-27, check audit): the drop of the items at fault
    # (_without_bad_items) keeps at least one question in a read. The find
    # can give no question, so it sets False.
    KEEPS_A_QUESTION = True
    TEXTS = {
        "ended": "The read has ended; no further tool call was executed.",
        "no_submission": "No extract submission is left.",
        "checking": "checking the questionnaire extract",
        "repair": "Send the complete corrected extract again with {tool}.",
        "accepted": ("A valid questionnaire extract is already accepted. Do not "
                     "call any tool again; end this turn now."),
        # CHANGED (2026-10-01, B4b item 26): the text reads the limit.
        # CHANGED (2026-10-20, find limit): the stop fills in the limit of
        # the session (run).
        "limit": "The questionnaire read exceeded its {limit}-request limit.",
        "audit": ("The value-free request audit of the questionnaire read is "
                  "incomplete."),
        "no_result": "The questionnaire read gave no valid extract.",
        "unknown_tool": "Unknown questionnaire read tool",
        # CHANGED (2026-10-02, document access): the last-request notice and
        # the repair line of an item whose page the chain did not read.
        "last_request": ("This is the last request of this read. Submit the "
                         "extract now."),
        "seen": ("Read each page marked 'page not read' and search the rows "
                 "marked 'row not read', then send the complete extract "
                 "again."),
    }

    def __init__(
        self,
        *,
        shared_payload: Mapping[str, Any],
        task_payload: Mapping[str, Any],
        questionnaire_paths: Mapping[str, Path | str],
        request_log_path: Path | str,
        output_root: Path | str,
        attempt_id: str,
        runner_factory: Callable[..., Any] | None = None,
        status: Callable[..., None] | None = None,
        documents: Any = None,
        log_entries: Sequence[Any] | None = None,
        on_accept: Callable[[dict[str, Any]], None] | None = None,
        document_map: Mapping[str, Any] | None = None,
        calc: Any = None,
    ) -> None:
        # CHANGED (2026-10-20, find limit): the limit of this session, set
        # before the runner reads it (_request_limit).
        self.MAX_REQUESTS = self._request_limit()
        self.status = status
        # CHANGED (2026-10-08, s-start-speed): the start of the session and
        # its first start step (section_session.PREPARING_SESSION).
        self._prep_started = readiness_chat.start_clock()
        self._tell(phase=section_session.PREPARING_SESSION)
        # CHANGED (2026-10-07, calculation tool): run_calculation on the
        # confirmed assembled dataset (section_session.calculator_for), or
        # None. A read has no person, so flagged code does not run.
        self.calc = calc
        # CHANGED (2026-10-06, document map): the map slice of the agent
        # (map_slice). With a slice, the opening holds ``document_map`` and
        # the prompt keeps its map passage. With None, both keep their
        # bytes of before.
        self.document_map = dict(document_map) if document_map else None
        # CHANGED (2026-10-03, hotfix): ``on_accept`` saves the accepted
        # result inside the tool call of the acceptance (_save_accepted).
        # ``saved`` is True after it returned.
        self.on_accept = on_accept
        self.saved = False
        # CHANGED (2026-10-27, check audit): the kinds of the items at fault
        # that the check dropped from the accepted result (drop_bad_items),
        # for the read of LS too. The find sets it again after this
        # __init__.
        self.left_out: list[tuple[str, str | None]] = []
        # CHANGED (2026-10-02, document access): the document list, whether
        # it holds a new document, the log entries and the log index.
        self.documents = documents
        self.new_document = bool(documents is not None
                                 and documents.new_document)
        holder = documents.holder() if documents is not None else shared_payload
        self.provider = section_session.QuestionnaireToolProvider(
            holder, questionnaire_paths, page_form="once",
            offered=documents.pdf_ids if documents is not None else (),
            attached=documents.attached if documents is not None else None,
            block_maps=getattr(documents, "block_maps", None),
            map_folder=getattr(documents, "map_folder", None),
            # CHANGED (2026-11-12, document search): the saved page texts.
            text_folder=section_session.page_text_index.folder_beside(
                getattr(documents, "map_folder", None)))
        self.provider.progress = lambda text: self._tell(action=text)
        self.page_counts = section_session.questionnaire_page_counts(holder)
        self.attached = (documents.attached if documents is not None
                         else frozenset(self.provider.document_ids))
        self.log_entries = list(log_entries or []) if self.new_document else []
        self.log_index = questionnaire_log.index(
            self.log_entries, self.attached,
            documents.workbooks() if documents is not None else ())
        self.schema = self._result_schema(task_payload)
        self.tools = [
            *self.provider.tool_schemas(),
            *([questionnaire_log.tool_schema()] if self.log_index else []),
            *([calc.schema()] if calc is not None else []),
            self._tool(),
        ]
        readiness_chat.assert_no_gated_tools(self.tools)
        survey = shared_payload.get("survey")
        survey_id = survey.get("id") if isinstance(survey, Mapping) else None
        self.request_logger = section_session.ValueFreeRequestLog(
            request_log_path, agent=self.AGENT,
            section=str(shared_payload.get("section")),
            variable=self.log_variable,
            attempt_id=attempt_id, output_root=output_root,
        )
        self.extract: dict[str, Any] | None = None
        self.submissions = 0
        self._error_counts: list[int] = []
        # CHANGED (2026-10-27, check audit): the lowest error count and the
        # error lists of the failed submissions, for the progress rule
        # (_failure_progress).
        self._lowest_errors: int | None = None
        self._error_sets: set[tuple[str, ...]] = set()
        self._last_codes: list[str] = []
        self.last_check_message: str | None = None
        self.observed_requests = 0
        self.consecutive_no_progress = 0
        self._progress = False
        self._stalled = False
        # CHANGED (2026-10-01, B4a items 9 and 10): the read keys of the file
        # tool (a search, or a part of a file or sheet), not the document ids.
        self._file_reads: set[tuple[Any, ...]] = set()
        # CHANGED (2026-10-02, document access): the keys of the searches,
        # the page reads and the log reads, and the request of the notice.
        self._read_keys: set[tuple[Any, ...]] = set()
        self._notice_request: int | None = None
        # CHANGED (2026-10-03, hotfix): the last chance before a stall stop
        # (_queue_stall_notice): the request that carries the notice, and
        # the count of submissions before it.
        self._last_chance: int | None = None
        self._chance_submissions = 0
        self.request_audit_failed = False
        build = runner_factory or readiness_chat.build_runner
        # CHANGED (2026-10-01, B2 new constructions, stage 3): L4, the prompt
        # names read_questionnaire_file only when the request offers it.
        # CHANGED (2026-10-05, option B): a find of another section leaves
        # out the passages of the LS section (prompt_for_section). The read
        # has no section and its prompt has no such passage.
        # CHANGED (2026-10-06, document map): the map passage stays only
        # with a map slice (prompt_for_map).
        # CHANGED (2026-10-08, s-start-speed): the build is the sign-in start
        # step (section_session.build_signed_in).
        system = section_session.prompt_for_tools(
            section_session.prompt_for_section(
                prompt_for_map(self.PROMPT_PATH.read_text(encoding="utf-8"),
                               self.document_map is not None),
                getattr(self, "section", None),
                getattr(self, "variables", None)), self.tools)
        self.runner = section_session.build_signed_in(
            build, self._tell, self._prep_started,
            "company", system,
            self.tools, self.dispatch, observer=self._observe_request,
        )
        # Added (2026-11-12, session record): every step of the read or
        # the find goes to its transcript file. It changes no request.
        self.transcript = talk_transcript.record_session(
            self.runner, output_root, agent=self.AGENT, session_id=attempt_id,
            survey_id=survey_id, section=shared_payload.get("section"),
            system=system, tools=self.tools, prompt_name=self.PROMPT_PATH.name,
            request_limit=self.MAX_REQUESTS)
        section_session.set_prompt_cache_key(
            self.runner,
            section_session.prompt_cache_key(survey_id, self.cache_name))
        # CHANGED (2026-10-01, B4a item 2): one retry of a server error, as in
        # the fill and the lstatus session.
        section_session.set_server_retries(self.runner,
                                           session_limits.SERVER_RETRIES)
        # CHANGED (2026-10-03, hotfix): the wait line of a request in flight.
        section_session.set_wait_hook(self.runner, self._tell)
        configure_limits = getattr(self.runner, "configure_limits", None)
        if not callable(configure_limits):
            raise SectionSessionError(
                "The model runner does not expose the required request limit.")
        configure_limits(max_requests=self.MAX_REQUESTS,
                         should_stop=self.should_stop)
        self._queue_questionnaires()
        contract = task_payload.get("contract")
        documents = [
            {"document_id": str(item.get("id")),
             "file": Path(str(item.get("ref"))).name,
             **({"pages": item["pages"]} if "pages" in item else {})}
            for item in [*self.provider.manifest, *self.provider.file_manifest]
        ]
        self._initial_text = self._opening(contract, documents, survey_id)

    # -- the hooks of a subclass ---------------------------------------

    def _request_limit(self) -> int:
        """The request limit of the read: the find limit of LS
        (session_limits.find_requests), because the read is the find of LS.
        Added (2026-10-20, find limit). Owner, 2026-10-20: "20* and tier 1
        200"."""
        return session_limits.find_requests(EXTRACT_FIND_SECTION)

    def _result_schema(self, task_payload: Mapping[str, Any]) -> dict[str, Any]:
        """The object-root schema of the one submission."""
        output = task_payload.get("output")
        output_schema = output.get("schema") if isinstance(output, Mapping) else None
        if not isinstance(output_schema, Mapping):
            raise SectionSessionError("The variable task has no exact output schema")
        return extract_schema(output_schema)

    def _tool(self) -> dict[str, Any]:
        return tool_schema(self.schema)

    def _check(self, arguments: Mapping[str, Any]) -> list[str]:
        """The value-free error locations of one submission.

        CHANGED (2026-10-02, document access): with a new document, also the
        cited items that the chain did not see (_seen_errors)."""
        found = validate_extract(arguments, self.schema, self.page_counts,
                                 sheets=self._sheets(arguments))
        if not found:
            found = self._seen_errors(arguments)
        return found

    def _sheets(self, arguments: Any) -> dict[str, tuple[str, ...]] | None:
        """The sheets of each listed workbook, for a submission that holds
        layout variables (Added 2026-10-01, B4a item 8). The workbooks are
        read only then."""
        if isinstance(arguments, Mapping) and "layout_variables" in arguments:
            return self.provider.sheet_names()
        return None

    def _document_parts(self, documents: list[dict[str, Any]]
                        ) -> dict[str, Any]:
        """The document keys of an opening. With no new document, the key
        ``questionnaires`` of before. With a new document, ``documents``
        (the facts of each document) and ``log_index`` when it has a row.

        CHANGED (2026-10-06, document map): ``document_map`` in both forms
        when the session has a map slice. With no slice, the keys of
        before."""
        if not self.new_document:
            parts: dict[str, Any] = {"questionnaires": documents}
        else:
            parts = {"documents": list(self.documents.facts)}
            if self.log_index:
                parts["log_index"] = self.log_index
        if self.document_map is not None:
            parts["document_map"] = self.document_map
        return parts

    def _opening(self, contract: Any, documents: list[dict[str, Any]],
                 survey_id: Any) -> str:
        return section_session._canonical_json({
            "message_type": "questionnaire_read_task",
            "agent": AGENT_NAME,
            "variable": VARIABLE,
            "survey_id": survey_id,
            "contract": (contract.get("knowledge")
                         if isinstance(contract, Mapping) else None),
            **self._document_parts(documents),
        })

    def _seen_errors(self, result: Any) -> list[str]:
        """The value-free locations of the cited items that the chain did
        not see (Added 2026-10-02, document access). An item of an attached
        PDF needs no read. A PDF item counts as seen when the chain read its
        page in any form. An item of a file that is not a PDF counts as
        seen when its printed id or name (else its text) is in the text that
        the chain was shown from that file. A logged entry never counts."""
        if not self.new_document or not isinstance(result, Mapping):
            return []
        found: list[str] = []
        # CHANGED (2026-10-03, hotfix): the live line names the item of a
        # long check ("checking the find result: item N of M").
        items: list[tuple[str, Any, tuple[str, ...], str]] = [
            *((f"/questions/{index}", item, ("printed_id",), "page")
              for index, item in enumerate(result.get("questions") or [])),
            *((f"/layout_variables/{index}", item, ("name",), "name")
              for index, item in enumerate(
                  result.get("layout_variables") or [])),
            *((("/labor_universe", result.get("labor_universe"), (), "page"),)
              if "labor_universe" in result else ()),
        ]
        line = self._item_line(self.TEXTS["checking"])

        def check(prefix: str, item: Any, names: Sequence[str],
                  row_field: str) -> None:
            if not isinstance(item, Mapping):
                return
            document_id = item.get("document_id")
            if not isinstance(document_id, str) or document_id in self.attached \
                    or document_id not in self.page_counts:
                return
            if self.provider.is_pdf(document_id):
                if (document_id, item.get("page")) not in self.provider.pages_seen:
                    found.append(f"{prefix}/page (page not read)")
                return
            values = [item.get(name) for name in names
                      if isinstance(item.get(name), str) and item.get(name).strip()]
            if not values:
                values = [item.get(name) for name in ("text_original", "text_en")
                          if isinstance(item.get(name), str)
                          and item.get(name).strip()][:1]
            if not values or not any(self.provider.seen_in_file(document_id, value)
                                     for value in values):
                found.append(f"{prefix}/{row_field} (row not read)")

        for number, (prefix, item, names, row_field) in enumerate(items, 1):
            line(number, len(items))
            check(prefix, item, names, row_field)
        return found

    def _item_line(self, words: str) -> Callable[[int, int], None]:
        """The progress of a loop over the cited items: the live line says
        "<words>: item N of M", first after ITEM_LINE_SECONDS and then at
        most once every ITEM_LINE_SECONDS (Added 2026-10-03, hotfix)."""
        last = [time.monotonic()]

        def tell(number: int, total: int) -> None:
            now = time.monotonic()
            if now - last[0] < ITEM_LINE_SECONDS:
                return
            last[0] = now
            self._tell(action=ITEM_LINE.format(words=words, number=number,
                                               total=total))

        return tell

    def reads(self) -> dict[str, int]:
        """The value-free reads summary of the session (section 3.8)."""
        pages = sum(int(item.get("pages") or 0) for item in self.provider.manifest
                    if item.get("id") in self.attached)
        return self.provider.reads_summary(pages)

    # -- the machinery -------------------------------------------------

    def _queue_questionnaires(self) -> None:
        attachments = self.provider.full_attachments()
        if attachments:
            self.runner.queue_documents(attachments)

    def _tell(self, **fields: Any) -> None:
        if self.status is None:
            return
        try:
            self.status(**fields)
        except Exception:  # noqa: BLE001 - the live line is only a display
            pass

    def _submit_allowed(self) -> bool:
        """A submission is allowed while no result is accepted.

        CHANGED (2026-10-27, check audit): the budget of one submission and
        two repairs is gone. It allowed the submission, the first repair,
        and a second repair only after a repair with fewer errors, so a
        find whose repair fixed real faults could end as failed. The
        progress rule (_failure_progress), the stop after three requests
        with no progress and the request limit end a stuck loop. Owner,
        2026-10-26: "Stop being so anal." """
        return self.extract is None

    def _failure_progress(self, errors: Sequence[str]) -> bool:
        """The progress rule of the variable sessions
        (section_session.VariableAgentSession._failure_progress) for one
        failed submission: the first failure, a lower error count, or the
        same count with a new error list is progress. Added (2026-10-27,
        check audit)."""
        count = len(errors)
        found = tuple(sorted(errors))
        lowest = self._lowest_errors
        progress = (lowest is None or count < lowest
                    or (count == lowest and found not in self._error_sets))
        if lowest is None or count < lowest:
            self._lowest_errors = count
        self._error_sets.add(found)
        return progress

    def should_stop(self) -> bool:
        return (self.extract is not None
                or self.request_audit_failed
                or self._stall_stop()
                or self.observed_requests >= self.MAX_REQUESTS)

    def _stall_stop(self) -> bool:
        """The stop for no progress: MAX_CONSECUTIVE_NO_PROGRESS requests in
        a row with no progress.

        CHANGED (2026-10-03, hotfix): the last chance. While the request of
        the last chance is still to come, the session does not stop. After
        it, a session with no new submission stops; a new submission takes
        the normal check and repair rules."""
        if self._last_chance is not None:
            if self.observed_requests < self._last_chance:
                return False
            if self.submissions == self._chance_submissions:
                return True
        return (self.consecutive_no_progress
                >= section_session.MAX_CONSECUTIVE_NO_PROGRESS)

    def _observe_request(self, record: Mapping[str, Any]) -> None:
        """Log one value-free record and update the no-progress count."""
        self.observed_requests += 1
        cached = record.get("cached_tokens")
        extra = ({"cached": cached} if isinstance(cached, int)
                 and not isinstance(cached, bool) and cached > 0 else {})
        self._tell(tokens=sum(value for value in (
            record.get("input_tokens"), record.get("output_tokens"))
            if isinstance(value, int) and not isinstance(value, bool)), **extra)
        outcomes = record.get("outcomes")
        # CHANGED (2026-10-03, hotfix, verifier round 2): a failed request
        # that goes once more (server_retry, from the transport) is not a
        # request with no progress, and its retry keeps the last chance.
        # Before, the third such row made the stall stop true, and the stop
        # refused the retry. The owner's correction of 2026-10-03: "give
        # each request its own server retry (one retry per request, inside
        # the request ceiling)".
        retried = (record.get("status") == "error"
                   and record.get("server_retry") is True)
        if ((record.get("status") == "error" and not retried)
                or (isinstance(outcomes, Sequence)
                    and not isinstance(outcomes, (str, bytes))
                    and any(item in {"failed", "malformed", "cut_off"}
                            for item in outcomes))
                or (record.get("status") == "incomplete" and not outcomes)):
            self._stalled = True
        if self._progress:
            self.consecutive_no_progress = 0
        elif self._stalled:
            self.consecutive_no_progress += 1
        self._progress = self._stalled = False
        entry = dict(record)
        entry.pop("server_retry", None)
        if self._notice_request is not None \
                and self.observed_requests == self._notice_request:
            entry["last_request_notice"] = True
        if retried:
            # The retry sends the same body, so it carries the same notice.
            if self._notice_request == self.observed_requests:
                self._notice_request += 1
            if self._last_chance == self.observed_requests:
                self._last_chance += 1
        try:
            self.request_logger(entry)
        except Exception:
            self.request_audit_failed = True
            raise
        self._queue_stall_notice(record)
        self._queue_last_request_notice(record)

    def _queue_notice(self) -> bool:
        """Queue the last-request notice for the next request. A runner with
        no queue_note, or one that refuses, gets none (False)."""
        queue = getattr(self.runner, "queue_note", None)
        if not callable(queue):
            return False
        try:
            queued = queue(self.TEXTS["last_request"])
        except Exception:  # noqa: BLE001 - a runner that refuses gets none
            queued = False
        return queued is True

    def _queue_stall_notice(self, record: Mapping[str, Any]) -> None:
        """The last chance before a stop for no progress (Added
        2026-10-03, hotfix). Owner, 2026-10-03, on the GHA find that read
        files for 3 requests and then stopped: "I think it didnt even make
        an effort". The brief, item 6: "When a find (or the LS read) is
        about to end for no progress and has no accepted submission, send
        one last request with the last-request notice".

        When this request makes the stall stop true, no result is accepted,
        a submission is still allowed and the request limit leaves room,
        the session queues the notice. Then it sends one more request
        (_stall_stop). The session gets one last chance at most. A reply
        with no call ends the turn, so it gets no notice."""
        if (self._last_chance is not None
                or self.consecutive_no_progress
                < section_session.MAX_CONSECUTIVE_NO_PROGRESS
                or self.extract is not None
                or not self._submit_allowed()
                or self.request_audit_failed
                or self.observed_requests >= self.MAX_REQUESTS
                or record.get("status") == "error"
                or not record.get("tool_calls")):
            return
        if self._queue_notice():
            self._last_chance = self.observed_requests + 1
            self._chance_submissions = self.submissions
            self._notice_request = self._last_chance

    def _queue_last_request_notice(self, record: Mapping[str, Any]) -> None:
        """Queue the notice of the fill for the last allowed request while no
        result is accepted (Added 2026-10-02, document access). A find stops
        at its request limit with nothing saved, so the notice asks for the
        submission. A runner with no queue_note gets none.

        CHANGED (2026-10-03, hotfix): no second notice when the last chance
        of a stall queued it for the same request."""
        if (self.observed_requests != self.MAX_REQUESTS - 1
                or record.get("status") == "error"
                or not record.get("tool_calls")
                or self.extract is not None
                or self._notice_request == self.MAX_REQUESTS
                or self.should_stop()):
            return
        if self._queue_notice():
            self._notice_request = self.MAX_REQUESTS

    def dispatch(self, name: str, arguments: Mapping[str, Any]) -> Any:
        if self.should_stop():
            return section_session._canonical_json({
                "status": "stopped",
                "reason": self.TEXTS["ended"],
            })
        if name == section_session.FILE_TOOL and self.provider.handles(name):
            self._tell(action="reading a questionnaire file")
            # CHANGED (2026-10-01, B4a items 9 and 10): a new search or a new
            # part is progress. A repeat, a refusal and an "already read"
            # reply are no progress. The request number is the current one,
            # because the transport reports a request after its tool calls.
            read = self.provider.file_read(
                arguments, request=self.observed_requests + 1)
            if read.fresh and read.key not in self._file_reads:
                self._file_reads.add(read.key)
                self._progress = True
            else:
                self._stalled = True
            return read.reply
        # CHANGED (2026-10-02, document access): the search, the page read
        # and the log read. A new search key, a new page read (page and
        # form) or a new log key is progress; a repeat or a refusal is not.
        if name == "search_questionnaire" and self.provider.handles(name):
            self._tell(action="searching the questionnaire")
            found = self.provider.search(arguments)
            asked = arguments.get("document_ids") \
                if isinstance(arguments, Mapping) else None
            # CHANGED (2026-11-12, document search): a search with a
            # pattern has its own key, and a search that code refused (a
            # bad pattern) is no progress.
            pattern = arguments.get("pattern")
            if found.get("status") == "refused":
                self._stalled = True
            else:
                self._read_key(("search", document_text.fold(
                    arguments.get("query")),
                    tuple(sorted(asked)) if isinstance(asked, list) else None,
                    arguments.get("max_results", 12),
                    *(() if pattern is None else (str(pattern),))))
            return section_session._canonical_json(found)
        if name == "read_blocks" and self.provider.handles(name):
            self._tell(action="reading " + ", ".join(str(x) for x in arguments.get("block_ids", [])))
            read = self.provider.read_blocks(arguments, request=self.observed_requests + 1)
            if read.fresh:
                self._progress = True
            # A pointer miss is not a model refusal. The agent can read a page.
            return read.reply
        if name == "read_questionnaire_pages" and self.provider.handles(name):
            self._tell(action=self._pages_words(arguments))
            pages = self.provider.read_pages(
                arguments, request=self.observed_requests + 1)
            if pages.fresh:
                self._progress = True
            else:
                self._stalled = True
            return pages.reply
        if name == questionnaire_log.TOOL and self.log_index:
            self._tell(action="reading the questionnaire log")
            text, key = questionnaire_log.reply(self.log_entries, arguments,
                                                self.attached)
            self._read_key(key)
            return text
        # CHANGED (2026-10-07, calculation tool): a new calculation that ran
        # with status ok is progress; anything else is no progress.
        if name == section_session.CALC_TOOL and self.calc is not None:
            self._tell(action="running a calculation")
            answer = self.calc.call(arguments, ask=None)
            self._read_key(answer.key)
            return section_session._canonical_json({
                "tool": section_session.CALC_TOOL, "status": answer.status,
                "result": answer.text})
        if name == self.TOOL:
            return self._submit(arguments)
        # CHANGED (2026-10-02, document access): one refusal that names the
        # tools of the session, and no progress.
        self._stalled = True
        return section_session.unknown_tool_reply(self.tools)

    def _pages_words(self, arguments: Any) -> str:
        """The live line of a page read: page numbers and a file name."""
        asked = arguments.get("pages") if isinstance(arguments, Mapping) else None
        pages = [page for page in asked if isinstance(page, int)
                 and not isinstance(page, bool)] if isinstance(asked, list) else []
        document_id = str(arguments.get("document_id")) \
            if isinstance(arguments, Mapping) else ""
        name = self.provider.library.name(document_id) \
            if document_id in self.provider.document_ids else "a questionnaire"
        if not pages:
            return f"reading {name}"
        import progress  # noqa: PLC0415

        return f"reading pages {progress.page_ranges(pages)} of {name}"

    def _read_key(self, key: tuple[Any, ...] | None) -> None:
        """A new read key is progress; a known key or a refusal is not."""
        if key is not None and key not in self._read_keys:
            self._read_keys.add(key)
            self._progress = True
        else:
            self._stalled = True

    def _submit(self, arguments: Mapping[str, Any]) -> str:
        """The check of one submission of the read, after the items at fault
        leave it (_without_bad_items).

        CHANGED (2026-10-27, check audit): one bad item of the LS
        questionnaire read no longer refuses the whole read. The check drops
        it, as the find does, and read_or_load gives one dim line
        (left_out_line). A submission that keeps an error after the drop
        gets the repair reply as before. Owner, 2026-10-17: "checks flag,
        never block"."""
        accepted = self.extract is not None
        left_out: list[tuple[str, str | None]] = []
        if not accepted:
            arguments, left_out = self._without_bad_items(arguments)
        reply = self._submit_checked(arguments)
        if not accepted and self.extract is not None:
            self.left_out = left_out
        return reply

    def _without_bad_items(self, arguments: Mapping[str, Any]
                           ) -> tuple[Mapping[str, Any], list[tuple[str, str | None]]]:
        """The submission without its items at fault, and their kinds, when
        the rest passes the check; else the submission itself and no kind.
        Added (2026-10-27, check audit) for the find. CHANGED (2026-10-27,
        check audit): it moved here, so the read of LS uses it too."""
        if not isinstance(arguments, Mapping):
            return arguments, []
        current: Mapping[str, Any] = arguments
        left_out: list[tuple[str, str | None]] = []
        for number in range(DROP_ROUNDS + 1):
            errors = self._check(current)
            if not errors:
                # A read keeps at least one question of a submission that
                # holds one, so a read whose every question is at fault gets
                # the repair, as before.
                if self.KEEPS_A_QUESTION and left_out \
                        and arguments.get("questions") and not current.get("questions"):
                    break
                return current, left_out
            if number == DROP_ROUNDS:
                break
            found = drop_bad_items(current, errors, getattr(self, "variables", ()))
            if found is None:
                break
            current, kinds = found
            left_out += kinds
        return arguments, []

    def _submit_checked(self, arguments: Mapping[str, Any]) -> str:
        """The check of one submission, with the repair reply. CHANGED
        (2026-10-27, check audit): the body of _submit of before."""
        if not self._submit_allowed():
            self._stalled = True
            return section_session._canonical_json({
                "status": "refused",
                "reason": self.TEXTS["no_submission"],
            })
        self.submissions += 1
        self._tell(action=self.TEXTS["checking"])
        errors = self._check(arguments)
        if not errors:
            self.extract = copy.deepcopy(dict(arguments))
            self._progress = True
            # CHANGED (2026-10-03, hotfix): save at acceptance. should_stop
            # is True from here, so the runner sends no other request.
            self._save_accepted()
            return section_session._canonical_json({"status": "accepted"})
        self._error_counts.append(len(errors))
        # CHANGED (2026-10-03, hotfix): the error codes of the last check,
        # in order, for failure_reason.
        self._last_codes = _error_codes(errors)
        self.last_check_message = (
            f"{len(errors)} error{'' if len(errors) == 1 else 's'} at "
            + ", ".join(errors[:5]))
        self._tell(action=f"repairing {len(errors):,} "
                          f"error{'' if len(errors) == 1 else 's'}")
        # CHANGED (2026-10-27, check audit): every failed submission gets the
        # repair reply with all its errors, and the progress rule counts it.
        # Before, the failure after the last allowed repair got
        # "repair_failed", and an allowed failure always counted as
        # progress.
        if self._failure_progress(errors):
            self._progress = True
        else:
            self._stalled = True
        detail = self.TEXTS["repair"].format(tool=self.TOOL)
        if any(error.endswith("not read)") for error in errors):
            detail += " " + self.TEXTS["seen"]
        return section_session._canonical_json({
            "status": "repair_required",
            "detail": detail,
            "error_count": len(errors),
            "locations": errors,
        })

    def _save_accepted(self) -> None:
        """Call ``on_accept`` with a copy of the accepted result, once
        (Added 2026-10-03, hotfix). A save that fails leaves ``saved``
        False, and the caller saves again after run()."""
        if self.on_accept is None or self.saved or self.extract is None:
            return
        try:
            self.on_accept(copy.deepcopy(self.extract))
        except Exception:  # noqa: BLE001 - the caller saves again
            return
        self.saved = True

    def failure_reason(self) -> str:
        """The reason of a find or a read with no accepted result, with no
        data value (Added 2026-10-03, hotfix). Owner, 2026-10-03: "So i got
        this issue sayinh EDM find gave no valid result. Its variables get
        unresoled cards... Why does that happen" and "I think it didnt even
        make an effort". It names the requests, the submissions, the error
        count and the error codes of the last check, and the stop rule that
        ended the session."""
        requests = _count(self.observed_requests, "request")
        # CHANGED (2026-10-03, hotfix): the stop for no progress counts the
        # requests with no progress, the last chance included. A stalled
        # session with no submission says "stopped: N requests with no
        # progress, no submission" (the brief, item 6).
        stalled = self._stall_stop()
        idle = max(self.consecutive_no_progress,
                   section_session.MAX_CONSECUTIVE_NO_PROGRESS)
        if self.submissions < 1 and stalled:
            return (f"stopped: {_count(idle, 'request')} with no progress, "
                    "no submission")
        if self.submissions < 1:
            text = f"the agent sent no submission in {requests}"
        else:
            text = f"{_count(self.submissions, 'submission')} in {requests}"
            if self._error_counts:
                count = self._error_counts[-1]
                codes = ", ".join(self._last_codes) or "no code"
                text += (f", the last with {_count(count, 'error')} "
                         f"({codes})")
        if stalled:
            text += (f"; it stopped after {_count(idle, 'request')} "
                     "with no progress")
        elif self.observed_requests >= self.MAX_REQUESTS:
            text += f"; it used its {self.MAX_REQUESTS}-request limit"
        return text

    def _rehydrate(self) -> str:
        if self.extract is not None:
            return self.TEXTS["accepted"]
        # CHANGED (2026-10-02, document access): the lost chain took its
        # reads with it, so the reads and the progress keys start again.
        # The chain gets the attached PDFs again, and only those.
        self.provider.forget_reads()
        self._file_reads.clear()
        self._read_keys.clear()
        self._queue_questionnaires()
        return self._initial_text

    def run(self) -> dict[str, Any]:
        self.runner.run_turn(self._initial_text, retry_text=self._rehydrate)
        try:
            requests = int(dict(self.runner.usage()).get("requests", 0))
        except (TypeError, ValueError):
            requests = -1
        if requests > self.MAX_REQUESTS:
            raise SectionSessionError(
                self.TEXTS["limit"].format(limit=self.MAX_REQUESTS))
        if (self.request_audit_failed or requests < 1
                or self.request_logger.records != requests):
            raise SectionSessionError(self.TEXTS["audit"])
        if self.extract is None:
            reason = (f" The last check found {self.last_check_message}."
                      if self.last_check_message else "")
            raise SectionSessionError(self.TEXTS["no_result"] + reason)
        return copy.deepcopy(self.extract)


# ---------------------------------------------------------------------------
# the find session of a section (2026-09-30, GEO section run)
# ---------------------------------------------------------------------------


class SavedFindError(SectionSessionError):
    """A saved find exists for this payload revision, but it is not valid.

    CHANGED (2026-10-27, check audit): ``path`` is the saved file, so the run
    can move it into the archive (section_run). None when no file is known."""

    def __init__(self, message: str = "", *, path: Path | None = None) -> None:
        super().__init__(message)
        self.path = path


def find_schema(output_schemas: Mapping[str, Mapping[str, Any]],
                variables: Sequence[str], *, extract: bool = False) -> dict[str, Any]:
    """The object-root schema of one find submission.

    ``questions`` uses the question shape of the lstatus extract.
    ``shortlist`` has one entry for each name of ``variables``: up to
    MAX_FIND_COLUMNS column names (25; it was five before 2026-10-20) with
    the related question ids, or no_source with a reason.
    CHANGED (2026-10-04, find variables): ``variables`` holds the find
    variables of the agent, and no longer every assigned variable.
    The section is refused when its output schemas differ in their question
    shape, because the find has one question list.

    CHANGED (2026-09-30, B1 run loop): a variable whose output schema allows
    ``fixed_value_or_metadata`` also accepts an entry with an empty
    ``columns`` list and at least one question id. The questions document
    the fixed value, for example an age limit or a classification version.
    Then minlaborage, ed_mod_age, icls_v and the version constants do not get
    a false "no source" card. The other variables keep the schema of before,
    so a saved GEO find stays valid.

    CHANGED (2026-10-05, option B): with ``extract`` (the LS find that code
    builds from the questionnaire extract), every variable also accepts the
    entry with no column and at least one question id. lstatus then gets
    every question of the extract and no column; the LS fill reads the
    columns from the column index. A model find keeps the schema of before.
    """
    names = list(dict.fromkeys(str(item) for item in variables))
    if not names:
        raise SectionSessionError("The section find has no assigned variable")
    shapes = set()
    for name in names:
        schema = output_schemas.get(name)
        defs = schema.get("$defs") if isinstance(schema, Mapping) else None
        if not isinstance(defs, Mapping) or "question" not in defs:
            raise SectionSessionError(
                f"The {name} output schema has no question shape")
        shapes.add(json.dumps(defs["question"], sort_keys=True))
    if len(shapes) != 1:
        raise SectionSessionError(
            "The section output schemas differ in their question shape")
    question = question_schema(output_schemas[names[0]])
    # CHANGED (2026-10-04, routes build, addition C): the classification of
    # the variable, a field of the find submission (no extra request).
    # Owner, 2026-10-04: "it should first classify if this is a
    # multi-varianle of multi-qeuestion resopnse rather than making all
    # responses assumed to be multi-variable". It is optional: with none,
    # the variable is "one question", and a saved find of before stays
    # valid. ``chain`` (addition D) says where the chain of a "several
    # questions" variable comes from.
    classification = {
        "type": "object",
        "description": (
            "one question: one question gives the value. several questions: "
            "the value needs two or more questions. The reason names the "
            "questions in one line."),
        "properties": {
            "kind": {"enum": list(route_chain.KINDS)},
            "reason": {"type": "string", "minLength": 1,
                       "maxLength": MAX_REASON_CHARS,
                       "not": {"pattern": "[\\r\\n]"}},
            "chain": {"enum": list(route_chain.CHAIN_SOURCES)},
        },
        "required": ["kind", "reason"],
        "additionalProperties": False,
    }
    columns = {
        "type": "object",
        "description": (
            "The best index columns for the variable, best first, and the "
            "ids of the related questions."),
        "properties": {
            "columns": {"type": "array", "minItems": 1,
                        "maxItems": MAX_FIND_COLUMNS, "uniqueItems": True,
                        "items": {"type": "string", "minLength": 1}},
            "question_ids": {"type": "array", "uniqueItems": True,
                             "items": {"type": "string", "minLength": 1}},
            "classification": classification,
        },
        "required": ["columns", "question_ids"],
        "additionalProperties": False,
    }
    no_source = {
        "type": "object",
        "description": "No column of the index can give the variable.",
        "properties": {
            "no_source": {"type": "boolean", "enum": [True]},
            "reason": {"type": "string", "minLength": 1,
                       "maxLength": MAX_REASON_CHARS},
        },
        "required": ["no_source", "reason"],
        "additionalProperties": False,
    }
    fixed = {
        "type": "object",
        "description": (
            "No column holds the value. The variable takes a fixed value, "
            "and the listed questions document it."),
        "properties": {
            "columns": {"type": "array", "maxItems": 0},
            "question_ids": {"type": "array", "minItems": 1,
                             "uniqueItems": True,
                             "items": {"type": "string", "minLength": 1}},
            "classification": copy.deepcopy(classification),
        },
        "required": ["columns", "question_ids"],
        "additionalProperties": False,
    }

    def branches(name: str) -> list[dict[str, Any]]:
        found = [copy.deepcopy(columns), copy.deepcopy(no_source)]
        # One branch for the entry with no column: two equal branches would
        # fail oneOf.
        if allows_fixed_value(output_schemas[name]) or extract:
            found.append(copy.deepcopy(fixed))
        return found

    return {
        "type": "object",
        "properties": {
            "questions": {"type": "array", "items": question, "minItems": 0},
            # CHANGED (2026-10-01, B4a item 8): optional, so a saved find of
            # before stays valid.
            "layout_variables": {"type": "array", "items": layout_schema()},
            **({"labor_universe": extract_schema(output_schemas[names[0]])[
                "properties"]["labor_universe"]}
               if {"minlaborage", "lstatus"}.intersection(names) else {}),
            "shortlist": {
                "type": "object",
                "properties": {name: {"oneOf": branches(name)}
                               for name in names},
                "required": names,
                "additionalProperties": False,
            },
        },
        "required": ["questions", "shortlist"],
        "additionalProperties": False,
    }


def allows_fixed_value(output_schema: Any) -> bool:
    """True when the output schema allows the strategy fixed_value_or_metadata.

    Added (2026-09-30, B1 run loop) for the fixed-value find entry.
    """
    properties = output_schema.get("properties") \
        if isinstance(output_schema, Mapping) else None
    construction = properties.get("construction") \
        if isinstance(properties, Mapping) else None
    choices = construction.get("oneOf") \
        if isinstance(construction, Mapping) else None
    for choice in choices if isinstance(choices, list) else []:
        shape = choice.get("properties") if isinstance(choice, Mapping) else None
        strategy = shape.get("strategy") if isinstance(shape, Mapping) else None
        if isinstance(strategy, Mapping) \
                and strategy.get("const") == "fixed_value_or_metadata":
            return True
    return False


def _branch_errors(error: Any) -> list[Any]:
    """The errors of the shortlist branch that the entry means.

    A oneOf error names only the entry. An entry with no_source means the
    second branch, any other object the first. The branch errors then name
    the exact field.

    CHANGED (2026-09-30, B1 run loop): for a variable with the fixed-value
    branch (the third branch), an entry with an empty ``columns`` list means
    that branch. Then a repair names ``question_ids (minItems)`` and not
    ``columns (minItems)``.
    """
    if error.validator != "oneOf" or not error.context:
        return [error]
    instance = error.instance
    has_fixed = isinstance(error.validator_value, list) \
        and len(error.validator_value) > 2
    if isinstance(instance, Mapping) and "no_source" in instance:
        branch = 1
    elif has_fixed and isinstance(instance, Mapping) \
            and instance.get("columns") == []:
        branch = 2
    else:
        branch = 0
    chosen = [item for item in error.context
              if list(item.relative_schema_path)[:1] == [branch]]
    return chosen or [error]


def validate_find(
    find: Any,
    schema: Mapping[str, Any],
    page_counts: Mapping[str, int],
    column_names: Sequence[str],
    variables: Sequence[str],
    *,
    sheets: Mapping[str, Sequence[str]] | None = None,
) -> list[str]:
    """The value-free error locations of one find. Empty means valid.

    A location names schema properties (the variable names are properties)
    and array indexes only, with the check that failed. It never holds a
    submitted value.

    CHANGED (2026-10-01, B4a item 8): the layout variables are checked as in
    validate_extract.
    """
    from jsonschema import Draft7Validator  # noqa: PLC0415

    names = _schema_names(schema)
    found: list[str] = []
    for error in Draft7Validator(schema).iter_errors(find):
        for item in _branch_errors(error):
            text = f"{_location(list(item.absolute_path), names)} ({item.validator})"
            if text not in found:
                found.append(text)
    if found:
        return found
    found = _question_errors(find["questions"], page_counts)
    if find.get("labor_universe") is not None:
        found += _place_errors("/labor_universe", find["labor_universe"],
                               page_counts)
    if "layout_variables" in find:
        found += _layout_errors(find["layout_variables"], page_counts, sheets,
                                column_names)
    known = set(column_names)
    ids = {question["id"] for question in find["questions"]}
    for variable in variables:
        entry = find["shortlist"][variable]
        if entry.get("no_source"):
            continue
        for index, name in enumerate(entry["columns"]):
            if name not in known:
                found.append(
                    f"/shortlist/{variable}/columns/{index} (unknown column)")
        for index, question_id in enumerate(entry["question_ids"]):
            if question_id not in ids:
                found.append(f"/shortlist/{variable}/question_ids/{index} "
                             "(unknown question id)")
    return found


def _column_names(shared_payload: Mapping[str, Any]) -> list[str]:
    columns = shared_payload.get("columns")
    if not isinstance(columns, list):
        raise SectionSessionError(
            "The shared payload has no assembled column inventory")
    names = [str(row.get("variable") or row.get("name") or "")
             for row in columns if isinstance(row, Mapping)]
    if len(names) != len(columns) or not all(names) \
            or len(set(names)) != len(names):
        raise SectionSessionError("The assembled column inventory is malformed")
    return names


def column_index(shared_payload: Mapping[str, Any],
                 categorical_profiles: Any) -> dict[str, Any]:
    """One line per assembled column: name, label, storage type, distinct
    count, and whether the column has value labels.

    The index holds no data value: no category value, no mean, no minimum
    and no maximum. The label is the effective label, which is the reviewed
    label when one exists.
    """
    categories = section_session.ColumnProfileStore._group_categories(
        categorical_profiles)
    rows: list[list[Any]] = []
    names = _column_names(shared_payload)
    for name, column in zip(names, shared_payload["columns"]):
        profile = categories.get(name)
        values = profile.get("values") if isinstance(profile, Mapping) else None
        labeled = bool(column.get("value_label_name")) or any(
            isinstance(value, Mapping) and value.get("effective_value_label")
            for value in values or [])
        label = column.get("effective_variable_label")
        if label is None:
            label = column.get("variable_label")
        distinct = column.get("distinct_nonmissing")
        rows.append([
            name,
            label if isinstance(label, str) else "",
            str(column.get("storage_type") or ""),
            distinct if isinstance(distinct, int)
            and not isinstance(distinct, bool) else None,
            labeled,
        ])
    return {"columns_total": len(rows),
            "fields": ["name", "label", "storage", "distinct", "value_labels"],
            "rows": rows}


def section_brief(task_payloads: Mapping[str, Mapping[str, Any]],
                  variables: Sequence[str]) -> list[dict[str, Any]]:
    """For each variable: its label, data type, value labels and allowed
    strategies, from the contract knowledge of its task.

    CHANGED (2026-09-30, household fill): a variable whose contract marks it
    household_level gets ``household_level: true``. No other entry has the
    key."""
    brief = []
    for variable in variables:
        contract = task_payloads[variable].get("contract")
        knowledge = contract.get("knowledge") if isinstance(contract, Mapping) \
            else None
        knowledge = knowledge if isinstance(knowledge, Mapping) else {}
        entry = {
            "variable": variable,
            "canonical_label": knowledge.get("canonical_label"),
            "data_type": knowledge.get("data_type"),
            "value_labels": knowledge.get("value_labels"),
            "allowed_strategies": knowledge.get("allowed_strategies"),
        }
        if knowledge.get("household_level") is True:
            entry["household_level"] = True
        brief.append(entry)
    return brief


_ITEM_ERROR = re.compile(
    r"^/(?P<list>questions|layout_variables)/(?P<index>\d+)"
    r"(?:/(?P<part>codes|column_matches)/(?P<inner>\d+))?(?:/[^ ]*)? \((?P<code>[^()]*)\)$")
_UNIVERSE_ERROR = re.compile(r"^/labor_universe(?:/[^ ]*)? \([^()]*\)$")
_SHORTLIST_ERROR = re.compile(
    r"^/shortlist/(?P<variable>[^/ ]+)/(?P<list>columns|question_ids)/(?P<index>\d+) "
    r"\((?P<code>unknown column|unknown question id)\)$")


def drop_bad_items(find: Mapping[str, Any], errors: Sequence[str],
                   variables: Sequence[str]
                   ) -> tuple[dict[str, Any], list[tuple[str, str | None]]] | None:
    """The find without the items at fault, and the kind of each dropped
    item, or None when an error is no fault of one item.

    Added (2026-10-27, check audit). One bad item refused the whole find,
    and a failed find gave every variable of the agent an unresolved card.
    Owner, 2026-10-17: "checks flag, never block". The items at fault are a
    question with a repeated id, an unknown document, a page outside its
    document or a page or row that the find did not read; the printed labor
    filter with such a fault (it becomes null); a layout entry with such a
    fault, a sheet fault or a repeated name; a repeated code and a bad
    column match of a layout entry; and an unknown column or question id of
    the shortlist. A question or a layout entry that fails its schema is an
    item at fault too. A shortlist entry keeps at least one column, or one
    question id for an entry with no column, so the last such item is no
    item to drop: the find gets the repair as before. Any other schema error
    is no item either. ``errors`` are the value-free locations of the check.
    The kind of a dropped item is a key of LEFT_OUT_WORDS, with the variable
    of a shortlist item."""
    questions: set[int] = set()
    layouts: set[int] = set()
    inner: dict[tuple[int, str], set[int]] = {}
    universe = False
    shortlist: dict[tuple[str, str], set[int]] = {}
    names = set(variables)
    for error in errors:
        text = str(error)
        found = _ITEM_ERROR.match(text)
        if found is not None:
            index = int(found.group("index"))
            if found.group("list") == "questions":
                questions.add(index)
            elif found.group("part") is not None:
                inner.setdefault((index, found.group("part")), set()).add(
                    int(found.group("inner")))
            else:
                layouts.add(index)
            continue
        if _UNIVERSE_ERROR.match(text):
            universe = True
            continue
        found = _SHORTLIST_ERROR.match(text)
        if found is not None and found.group("variable") in names:
            shortlist.setdefault((found.group("variable"), found.group("list")),
                                 set()).add(int(found.group("index")))
            continue
        return None
    cleaned = copy.deepcopy(dict(find))
    dropped: list[tuple[str, str | None]] = []
    for (variable, field), indexes in shortlist.items():
        entry = (cleaned.get("shortlist") or {}).get(variable)
        items = entry.get(field) if isinstance(entry, Mapping) else None
        if not isinstance(items, list):
            return None
        kept = [item for index, item in enumerate(items) if index not in indexes]
        # The last column of an entry, and the last question id of an entry
        # with no column, stay: such an entry needs a repair.
        if not kept and (field == "columns" or not entry.get("columns")):
            return None
        entry[field] = kept
        dropped += [("column" if field == "columns" else "question_id", variable)
                    ] * (len(items) - len(kept))
    if questions:
        held = cleaned.get("questions") or []
        cleaned["questions"] = [item for index, item in enumerate(held)
                                if index not in questions]
        dropped += [("question", None)] * (len(held) - len(cleaned["questions"]))
    if universe and cleaned.get("labor_universe") is not None:
        cleaned["labor_universe"] = None
        dropped.append(("labor_universe", None))
    held = cleaned.get("layout_variables")
    if isinstance(held, list) and (layouts or inner):
        rows = []
        for index, item in enumerate(held):
            if index in layouts:
                dropped.append(("layout", None))
                continue
            if isinstance(item, Mapping):
                item = dict(item)
                for part, kind in (("codes", "layout_code"),
                                   ("column_matches", "column_match")):
                    bad = inner.get((index, part))
                    if bad and isinstance(item.get(part), list):
                        before = item[part]
                        item[part] = [value for number, value in enumerate(before)
                                      if number not in bad]
                        dropped += [(kind, None)] * (len(before) - len(item[part]))
            rows.append(item)
        cleaned["layout_variables"] = rows
    if not dropped:
        return None
    return cleaned, dropped


def left_out_line(section: str, dropped: Sequence[tuple[str, str | None]], *,
                  what: str = "find") -> str:
    """The one dim line of the bad items that the check dropped from an
    accepted find (LEFT_OUT_LINE), with the count of each kind in the order
    of LEFT_OUT_WORDS. Added (2026-10-27, check audit). CHANGED (2026-10-27,
    check audit): ``what`` names the session, "questionnaire read" for the
    read of LS."""
    counts: dict[tuple[str, str | None], int] = {}
    for item in dropped:
        counts[item] = counts.get(item, 0) + 1
    order = list(LEFT_OUT_WORDS)
    parts = []
    for (kind, variable), count in sorted(
            counts.items(), key=lambda pair: (order.index(pair[0][0]), pair[0][1] or "")):
        one, many = LEFT_OUT_WORDS[kind]
        words = (one if count == 1 else many).format(variable=variable)
        parts.append(f"{count:,} {words}")
    items = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]
    total = len(dropped)
    return LEFT_OUT_LINE.format(section=section, what=what,
                                count=f"{total:,} item{'' if total == 1 else 's'}",
                                them="it" if total == 1 else "them", items=items)


class SectionFindSession(QuestionnaireReadSession):
    """The find session of one section and payload revision.

    It attaches the full questionnaires once and opens with the section
    brief and the column index. Its one submission holds the section
    questions and the shortlist. The limits are those of the reader: the
    request limit, and the stop after three requests with no progress.
    CHANGED (2026-10-20, find limit): the request limit is the find limit of
    the section (_request_limit), 200 for TIER1 and 20 for the others.
    """

    AGENT = FIND_AGENT
    PROMPT_PATH = FIND_PROMPT
    TOOL = FIND_TOOL
    MAX_REQUESTS = MAX_READ_REQUESTS
    TEXTS = {
        "ended": "The find has ended; no further tool call was executed.",
        "no_submission": "No find submission is left.",
        "checking": "checking the find result",
        "repair": "Send the complete corrected find result again with {tool}.",
        "accepted": ("A valid find result is already accepted. Do not call any "
                     "tool again; end this turn now."),
        # CHANGED (2026-10-01, B4b item 26): the text reads the limit.
        # CHANGED (2026-10-20, find limit): the stop fills in the limit of
        # the session (run).
        "limit": "The find exceeded its {limit}-request limit.",
        "audit": "The value-free request audit of the find is incomplete.",
        "no_result": "The find gave no valid result.",
        "unknown_tool": "Unknown find tool",
        "last_request": ("This is the last request of this find. Submit the "
                         "find now."),
        "seen": ("Read each page marked 'page not read' and search the rows "
                 "marked 'row not read', then send the complete find again."),
    }
    # A find can hold no question (the drop of the read keeps one).
    KEEPS_A_QUESTION = False

    def __init__(
        self,
        *,
        shared_payload: Mapping[str, Any],
        task_payloads: Mapping[str, Mapping[str, Any]],
        categorical_profiles: Any,
        questionnaire_paths: Mapping[str, Path | str],
        request_log_path: Path | str,
        output_root: Path | str,
        attempt_id: str,
        variables: Sequence[str],
        runner_factory: Callable[..., Any] | None = None,
        status: Callable[..., None] | None = None,
        documents: Any = None,
        log_entries: Sequence[Any] | None = None,
        on_accept: Callable[[dict[str, Any]], None] | None = None,
        document_map: Mapping[str, Any] | None = None,
        calc: Any = None,
    ) -> None:
        self.section = str(shared_payload.get("section"))
        self.variables = list(dict.fromkeys(str(item) for item in variables))
        if not self.variables or any(item not in task_payloads
                                     for item in self.variables):
            raise SectionSessionError("The section find has no task for a variable")
        # CHANGED (2026-10-05, find check): the payload variables that left
        # the brief, and the names of their entries that the check dropped
        # from the accepted find (_submit).
        self.left_brief = [str(name) for name in task_payloads
                           if str(name) not in self.variables]
        self.dropped: list[str] = []
        # CHANGED (2026-10-27, check audit): the kinds of the items at fault
        # that the check dropped from the accepted find (drop_bad_items).
        self.left_out: list[tuple[str, str | None]] = []
        self.task_payloads = {name: dict(task_payloads[name])
                              for name in self.variables}
        self.categorical_profiles = categorical_profiles
        self.column_names = _column_names(shared_payload)
        self.index = column_index(shared_payload, categorical_profiles)
        self.cache_name = f"{self.section}-find"
        self.log_variable = self.section
        super().__init__(
            shared_payload=shared_payload,
            task_payload=self.task_payloads[self.variables[0]],
            questionnaire_paths=questionnaire_paths,
            request_log_path=request_log_path,
            output_root=output_root,
            attempt_id=attempt_id,
            runner_factory=runner_factory,
            status=status,
            documents=documents,
            log_entries=log_entries,
            on_accept=on_accept,
            document_map=document_map,
            calc=calc,
        )

    def _request_limit(self) -> int:
        """The request limit of the find: the find limit of its section
        (session_limits.find_requests), 200 for TIER1 and 20 for every
        other section. Added (2026-10-20, find limit). Owner, 2026-10-20:
        "Set find limit to 200, then tier 1 find should be way more like
        200", then "20* and tier 1 200"."""
        return session_limits.find_requests(self.section)

    def _result_schema(self, task_payload: Mapping[str, Any]) -> dict[str, Any]:
        schemas = {}
        for name, task in self.task_payloads.items():
            output = task.get("output")
            schema = output.get("schema") if isinstance(output, Mapping) else None
            if not isinstance(schema, Mapping):
                raise SectionSessionError(
                    "The variable task has no exact output schema")
            schemas[name] = schema
        return find_schema(schemas, self.variables)

    def _tool(self) -> dict[str, Any]:
        return {
            "name": FIND_TOOL,
            # CHANGED (2026-10-04, find variables): "each variable of the
            # brief", because the brief lists only the find variables.
            # CHANGED (2026-10-20, find cap): the text reads the cap from
            # MAX_FIND_COLUMNS (25). It said "up to five columns".
            "description": (
                "Submit the section find: the section questions and, for each "
                f"variable of the brief, up to {MAX_FIND_COLUMNS} columns with "
                "the related question ids, or no_source with a reason, and, "
                "when a document lists variables, the layout_variables. The runtime "
                "checks the column names, question ids, document ids, pages "
                "and sheets."
            ),
            "input_schema": dict(self.schema),
        }

    def _submit(self, arguments: Mapping[str, Any]) -> str:
        """The check of one find submission, after the entries of the
        variables that left the brief are dropped.

        Added (2026-10-05, find check). A real model can add an entry for a
        variable of the payload that is not in the brief, for example hhid
        because an hhid column exists. Before, the schema refused the entry
        (additionalProperties), and the repair cost one more request. Now
        the entry leaves the submission before the check, and the rest of
        the find takes every check of before. The accepted find holds no
        such entry, and ``dropped`` names them for one dim line
        (find_or_load). An entry for a name that is not a payload variable
        keeps the refusal, because a line must not print a name that only
        the model gave."""
        dropped: list[str] = []
        shortlist = arguments.get("shortlist") \
            if isinstance(arguments, Mapping) else None
        if isinstance(shortlist, Mapping):
            dropped = [name for name in self.left_brief if name in shortlist]
        if dropped:
            arguments = dict(arguments)
            arguments["shortlist"] = {name: entry
                                      for name, entry in shortlist.items()
                                      if name not in dropped}
        accepted = self.extract is not None
        # CHANGED (2026-10-27, check audit): the items at fault leave the
        # submission (drop_bad_items), and the rest of the find takes the
        # check. One bad item refused the whole find before. A submission
        # that keeps an error after the drop gets the repair reply with the
        # errors of the submission itself. The progress rule ends a stuck
        # find, as before.
        left_out: list[tuple[str, str | None]] = []
        if not accepted:
            arguments, left_out = self._without_bad_items(arguments)
        # CHANGED (2026-10-27, check audit): the check of the base class with
        # no second drop (_submit_checked).
        reply = self._submit_checked(arguments)
        if not accepted and self.extract is not None:
            self.dropped = dropped
            self.left_out = left_out
        return reply

    def _check(self, arguments: Mapping[str, Any]) -> list[str]:
        found = validate_find(arguments, self.schema, self.page_counts,
                              self.column_names, self.variables,
                              sheets=self._sheets(arguments))
        # CHANGED (2026-10-02, document access): the seen check.
        if not found:
            found = self._seen_errors(arguments)
        return found

    def _opening(self, contract: Any, documents: list[dict[str, Any]],
                 survey_id: Any) -> str:
        return section_session._canonical_json({
            "message_type": "section_find_task",
            "agent": FIND_AGENT,
            "section": self.section,
            "survey_id": survey_id,
            "section_brief": section_brief(self.task_payloads, self.variables),
            "column_index": self.index,
            **self._document_parts(documents),
        })


def _harmonization_root(survey: Path) -> Path:
    import plan_choices  # noqa: PLC0415

    return Path(plan_choices.plan_file(survey)).parent.absolute()


def extract_path(harmonization_root: Path, revision: str) -> Path:
    """The saved extract of one payload revision."""
    if not re.fullmatch(r"[0-9a-f]{64}", str(revision)):
        raise SectionSessionError("The trusted payload revision is invalid")
    return (harmonization_root / "variables" / VARIABLE / FOLDER
            / f"{revision}.json")


def _cited_ids(result: Any, page_counts: Mapping[str, int]) -> list[str]:
    """The cited document ids of a saved find or extract that the document
    list does not hold (Added 2026-10-02, document access)."""
    if not isinstance(result, Mapping):
        return []
    items = [*(result.get("questions") or []),
             *(result.get("layout_variables") or [])]
    universe = result.get("labor_universe")
    if isinstance(universe, Mapping):
        items.append(universe)
    return [str(item.get("document_id")) for item in items
            if isinstance(item, Mapping)
            and item.get("document_id") not in page_counts]


def _count(number: int, word: str) -> str:
    """"1 request", "2 requests"."""
    return f"{number:,} {word}{'' if number == 1 else 's'}"


def _error_codes(errors: Sequence[str]) -> list[str]:
    """The distinct codes of the error locations, in order: the words in
    the last parentheses of a location, for example "page not read". A
    location with none counts as "schema"."""
    codes: list[str] = []
    for error in errors:
        found = re.search(r"\(([^()]*)\)\s*$", str(error))
        code = found.group(1).strip() if found else "schema"
        if code and code not in codes:
            codes.append(code)
    return codes


# CHANGED (2026-10-03, hotfix): the line of a result that is saved when a
# later step fails. Owner, 2026-10-03: "so its weird because find worked?
# and it still didnt save".
SAVED_THEN_FAILED = "The {what} is saved. A later step failed: {problem}"


def _problem_words(error: BaseException) -> str:
    """The value-free words of a later failure: the gateway fault, the text
    of a session error (it holds no data value), else the error type."""
    fault = section_session.gateway_fault(error)
    if fault is not None:
        return f"the gateway gave {fault}."
    if isinstance(error, SectionSessionError):
        return str(error)
    return f"{section_session._safe_error_type(error)}."


def _kept_run(session: "QuestionnaireReadSession", *, what: str,
              say: Callable[[str], None] | None) -> dict[str, Any]:
    """Run the session. An accepted result survives a later failure: the
    run returns it and prints one line (Added 2026-10-03, hotfix). With no
    accepted result, the error goes up with ``failure_reason`` on it."""
    try:
        return session.run()
    except Exception as error:
        if session.extract is None:
            try:
                error.failure_reason = session.failure_reason()
            except Exception:  # noqa: BLE001 - the reason is only a note
                pass
            raise
        _say_line(say, SAVED_THEN_FAILED.format(
            what=what, problem=_problem_words(error)))
        return copy.deepcopy(session.extract)


def failure_reason(error: BaseException) -> str:
    """The reason line of a failed find or read (Added 2026-10-03, hotfix):
    the reason of the session when the error has one, the text of a session
    error, else the error type. It holds no data value."""
    reason = getattr(error, "failure_reason", None)
    if isinstance(reason, str) and reason:
        return reason
    if isinstance(error, SectionSessionError):
        return str(error).rstrip(".")
    return f"the find stopped with {section_session._safe_error_type(error)}"


def dropped_line(section: str, names: Sequence[str]) -> str:
    """The one dim line of the find entries that the check dropped (Added
    2026-10-05, find check), for example "The SUR find gave an entry for
    hhid, which the find does not cover, so the check drops it." """
    names = list(names)
    if len(names) == 1:
        return DROPPED_ENTRY.format(section=section, names=names[0])
    listed = ", ".join(names[:-1]) + " and " + names[-1]
    return DROPPED_ENTRIES.format(section=section, names=listed)


def _say_line(say: Callable[[str], None] | None, text: str) -> None:
    """One line on the screen of the caller, or on stdout."""
    try:
        (say or print)(text)
    except Exception:  # noqa: BLE001 - the line is only a note
        pass


def _session_documents(survey: Path, shared: Mapping[str, Any], root: Path,
                       say: Callable[[str], None] | None) -> tuple[Any, list]:
    """The document list of a find or a read, and its log entries. The DDI
    codebooks go into the log first (section 17)."""
    documents = document_access.document_set(survey, shared)
    if not documents.new_document:
        return documents, []
    if documents.ddi:
        try:
            questionnaire_log.ensure_ddi(root, documents.ddi)
        except Exception as error:  # noqa: BLE001 - one line, the run goes on
            _say_line(say, DDI_LOG_FAILED.format(reason=type(error).__name__))
    return documents, questionnaire_log.read_entries(
        survey, documents.manifest, root=root)


def _log_result(root: Path, result: Mapping[str, Any], documents: Any,
                session: "QuestionnaireReadSession", *, source: str,
                revision: str, failed: str,
                say: Callable[[str], None] | None) -> None:
    """Append the accepted items to the questionnaire log. A write that
    fails keeps the saved work and prints one line."""
    try:
        # CHANGED (2026-10-03, hotfix): the live line of a long log step
        # ("writing the questionnaire log: item N of M").
        questionnaire_log.append(root, questionnaire_log.lines_for(
            result, documents.manifest, session.provider.page_text,
            source=source, payload_revision=revision,
            pdf_ids=documents.pdf_ids,
            progress=session._item_line(LOG_WORDS)))
    except Exception as error:  # noqa: BLE001 - the work is saved
        _say_line(say, failed.format(reason=type(error).__name__))


DDI_LOG_FAILED = ("The DDI codebook could not be written to the questionnaire "
                  "log ({reason}). The agents can still read it.")


def _payload_records(payload: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """The shared payload and the lstatus task of the LAB payload.

    CHANGED (2026-10-04, lstatus fix A2, F33): a payload build opens its
    files through the manifest check (payload_builder.
    load_verified_payload_records), as every find does. A changed file then
    stops the read before a request. Before, the read opened the files
    directly, so a changed file still went into a paid read. An object that
    is not a payload build (the unit fixtures of the read) is read as
    before."""
    import payload_builder  # noqa: PLC0415

    if isinstance(payload, payload_builder.PayloadBuild):
        try:
            shared, tasks = payload_builder.load_verified_payload_records(
                payload, (VARIABLE,))
        except payload_builder.PayloadBuildError as error:
            raise SectionSessionError(str(error)) from None
        return dict(shared), dict(tasks[VARIABLE])
    shared = section_session._load_json(Path(payload.shared_path))
    task = section_session._load_json(Path(payload.task_paths[VARIABLE]))
    if not isinstance(shared, dict) or not isinstance(task, dict):
        raise SectionSessionError("A persisted payload artifact is malformed")
    return shared, task


def has_documents(survey: Path | str, shared: Mapping[str, Any]) -> bool:
    """True when the document list of the survey holds a document: a file
    of Doc/Questionnaires, a file of Doc/Technical or a DDI codebook (Added
    2026-10-04, lstatus fix A2, F12)."""
    manifest = document_access.document_set(survey, shared).manifest
    return bool(manifest.get("documents") or manifest.get("files"))


def saved_extract(
    survey: Path | str,
    payload: Any,
    shared: Mapping[str, Any],
    task: Mapping[str, Any],
) -> dict[str, Any] | None:
    """The saved extract of this payload revision, or None when none exists.

    A saved file that does not validate raises SavedExtractError, so a run
    never spends a second read without the person knowing.

    CHANGED (2026-10-05, option B): with no file for this revision, the
    saved extract of the LAB payload of before replays for free when it is
    valid for this payload (_legacy_extract). Code then saves it for this
    revision, so the next run loads it directly.
    """
    root = _harmonization_root(Path(survey).resolve())
    path = extract_path(root, payload.revision)
    section_session._assert_confined_output(path, root)
    if not path.exists():
        return _legacy_extract(Path(survey).resolve(), payload, shared, task, root)
    relative = path.relative_to(root).as_posix()
    # CHANGED (2026-10-27, check audit): the error names the file, and the
    # run moves it into the archive. The text said "Delete it to read the
    # questionnaire again."
    problem = SavedExtractError(
        f"The saved questionnaire extract is not valid: Work/harmonization/"
        f"{relative}.", path=path)
    # CHANGED (2026-10-02, document access): the page counts of the
    # document list, so a saved extract can cite a file of Doc/Technical.
    page_counts = section_session.questionnaire_page_counts(
        document_access.holder(survey, shared))
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise problem from None
    output = task.get("output")
    output_schema = output.get("schema") if isinstance(output, Mapping) else None
    if (not isinstance(record, Mapping)
            or record.get("variable") != VARIABLE
            or record.get("payload_revision") != payload.revision
            or not isinstance(output_schema, Mapping)):
        raise problem
    extract = record.get("extract")
    if validate_extract(extract, extract_schema(output_schema), page_counts):
        raise SavedExtractError(str(problem) + document_access.gone_sentence(
            _cited_ids(extract, page_counts)), path=path)
    return dict(extract)


# CHANGED (2026-10-05, option B): the key of a saved extract that code
# copied from the extract of the LAB payload of before (_legacy_extract).
COPIED_FROM = "copied_from"


def _legacy_extract(survey: Path, payload: Any, shared: Mapping[str, Any],
                    task: Mapping[str, Any], root: Path) -> dict[str, Any] | None:
    """The saved extract of the LAB payload of before, for this payload, or
    None (Added 2026-10-05, option B).

    Before option B, the read ran for the LAB payload, which held lstatus
    only, and its extract was saved under the LAB revision. The LS payload
    now holds lstatus, so the LS revision names the extract. The extract of
    the LAB payload that payloads/current.json names is used when all these
    hold:

    1. The LAB payload passes its manifest check (payload_builder.
       saved_shared_payload). It may be stale for its tasks; only its
       shared part counts.
    2. It names the same survey, the same assembly (input_revision) and the
       same files of Doc/Questionnaires as this payload. The extract cites
       these files only, so their pages are the same.
    3. Its saved record names lstatus and the LAB revision, and its extract
       passes the check of this payload: the shape of the lstatus output
       schema and the pages of the current document list.

    Code then writes the extract for this revision, with ``copied_from``
    (the LAB revision), and returns it. Nothing else is read or sent: no
    model request. Any other case, and any error, gives None, so the run
    reads the questionnaire as before (a paid read). A saved extract of
    the LAB payload never stops the run."""
    import payload_builder  # noqa: PLC0415

    try:
        if not isinstance(payload, payload_builder.PayloadBuild):
            return None
        held = payload_builder.saved_shared_payload(
            survey, payload_builder.POINTER_SECTION)
        if held is None:
            return None
        revision, old = held
        if revision == payload.revision:
            return None
        old_path = extract_path(root, revision)
        section_session._assert_confined_output(old_path, root)
        if not old_path.is_file():
            return None
        if old.get("survey") != shared.get("survey") \
                or old.get("input_revision") != shared.get("input_revision") \
                or old.get("questionnaires") != shared.get("questionnaires"):
            return None
        record = json.loads(old_path.read_text(encoding="utf-8"))
        output = task.get("output")
        output_schema = output.get("schema") if isinstance(output, Mapping) else None
        if (not isinstance(record, Mapping)
                or record.get("variable") != VARIABLE
                or record.get("payload_revision") != revision
                or not isinstance(output_schema, Mapping)):
            return None
        extract = record.get("extract")
        page_counts = section_session.questionnaire_page_counts(
            document_access.holder(survey, shared))
        if not isinstance(extract, Mapping) or validate_extract(
                extract, extract_schema(output_schema), page_counts):
            return None
        path = extract_path(root, payload.revision)
        section_session._assert_confined_output(path, root)
        reads = record.get("reads")
        section_session._atomic_json(path, {
            "schema_version": "1.0",
            "variable": VARIABLE,
            "agent": AGENT_NAME,
            "payload_revision": payload.revision,
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            COPIED_FROM: revision,
            "extract": dict(extract),
            **({"reads": dict(reads)} if isinstance(reads, Mapping) else {}),
        }, root=root)
    except Exception:  # noqa: BLE001 - the run reads the questionnaire as before
        return None
    return dict(extract)


def read_or_load(
    survey: Path | str,
    payload: Any,
    *,
    runner_factory: Callable[..., Any] | None = None,
    status: Callable[..., None] | None = None,
    before_read: Callable[[], None] | None = None,
    say: Callable[[str], None] | None = None,
    dim: Callable[[str], None] | None = None,
) -> dict[str, Any] | None:
    """Return the extract of this payload revision, reading it once.

    CHANGED (2026-10-27, check audit): ``dim`` prints the one dim line of
    the items at fault that the check dropped from the accepted extract
    (left_out_line; stdout by default), as for the find.

    None means the payload lists no questionnaire. A saved extract is reused
    without a model request. ``before_read`` runs just before a model read.

    CHANGED (2026-10-02, document access): the read gets the document list
    and the log entries. The saved record holds ``reads``, and the accepted
    items go into the questionnaire log. ``say`` prints the one line of a
    log write that fails (stdout by default).

    CHANGED (2026-10-04, lstatus fix A2, F12): None means that the document
    list (document_access.document_set) holds no document. The files of
    Doc/Technical and the DDI codebooks count, as for every find. Before,
    only the Doc/Questionnaires manifest of the payload counted, so a survey
    with a codebook in Doc/Technical and no file in Doc/Questionnaires got
    no read and a false reason. The payload files open through the manifest
    check (_payload_records).

    CHANGED (2026-10-07, cost): None also when every document is a codebook
    by its name and no extract is saved (route_chain.needs_read). Such a
    survey paid one read of the codebook before the free codebook check.
    Owner, 2026-10-04: "then if no quesitonnaire, it should just quickly
    inspect the codebook to see if skip patterns are shown and if not, it
    should start looking into the data". The LS find is then the model find
    from the column index, and the fill gets the codebook check
    (route_chain.chain_check). A saved extract is still used, because it
    costs nothing.
    """
    survey = Path(survey).resolve()
    shared, task = _payload_records(payload)
    if not has_documents(survey, shared):
        return None
    saved = saved_extract(survey, payload, shared, task)
    if saved is not None:
        return saved
    manifest = document_access.document_set(survey, shared).manifest
    if not route_chain.needs_read(manifest):
        return None
    root = _harmonization_root(survey)
    path = extract_path(root, payload.revision)
    log_path = root / "request-log" / (
        datetime.now(timezone.utc).date().isoformat() + ".jsonl")
    section_session._assert_confined_output(path, root)
    section_session._assert_confined_output(log_path, root)
    documents, entries = _session_documents(survey, shared, root, say)
    if before_read is not None:
        before_read()

    # CHANGED (2026-10-03, hotfix): the session saves the extract at
    # acceptance, and a later failure keeps it (_kept_run).
    def save(extract: Mapping[str, Any]) -> None:
        section_session._atomic_json(path, {
            "schema_version": "1.0",
            "variable": VARIABLE,
            "agent": AGENT_NAME,
            "payload_revision": payload.revision,
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            "extract": extract,
            "reads": session.reads(),
        }, root=root)

    session = QuestionnaireReadSession(
        shared_payload=shared,
        task_payload=task,
        questionnaire_paths=section_session.resolve_questionnaire_paths(
            survey, documents.holder()),
        request_log_path=log_path,
        output_root=root,
        attempt_id=f"questionnaire-read-{payload.revision[:12]}",
        runner_factory=runner_factory,
        status=status,
        documents=documents,
        log_entries=entries,
        on_accept=save,
        # CHANGED (2026-10-06, document map): the LS slice of the map.
        document_map=map_slice(survey, documents, EXTRACT_FIND_SECTION),
    )
    _show_map_read(session.document_map, say)
    extract = _kept_run(session, what="questionnaire extract", say=say)
    # CHANGED (2026-10-27, check audit): one dim line for the items at fault
    # that the check dropped (left_out_line).
    if session.left_out:
        _say_line(dim, left_out_line(EXTRACT_FIND_SECTION, session.left_out,
                                     what="questionnaire read"))
    if not session.saved:
        save(extract)
    _recall_check(survey, documents, EXTRACT_FIND_SECTION, extract,
                  source=questionnaire_log.EXTRACT_SOURCE, say=say)
    _log_result(root, extract, documents, session,
                source=questionnaire_log.EXTRACT_SOURCE,
                revision=payload.revision,
                failed=questionnaire_log.READ_FAILED, say=say)
    return extract


# ---------------------------------------------------------------------------
# the saved find (2026-09-30, GEO section run)
# ---------------------------------------------------------------------------


def find_path(harmonization_root: Path, section: str, revision: str) -> Path:
    """The saved find of one section and payload revision."""
    if not re.fullmatch(r"[0-9a-f]{64}", str(revision)):
        raise SectionSessionError("The trusted payload revision is invalid")
    if not re.fullmatch(r"[A-Z][A-Z0-9_]*", str(section)):
        raise SectionSessionError("The section code is invalid")
    return (harmonization_root / SECTIONS_FOLDER / section / FIND_FOLDER
            / f"{revision}.json")


def _verified_find_inputs(
    payload: Any, section: str,
) -> tuple[dict[str, Any], dict[str, dict[str, Any]], dict[str, Any], list[str]]:
    """The shared payload, every task and the categorical profiles, after
    the manifest check and the categorical profile hash check.

    The find never opens a payload file without these checks, so a changed
    file stops the find before a request.
    """
    import payload_builder  # noqa: PLC0415

    if not isinstance(payload, payload_builder.PayloadBuild):
        raise SectionSessionError("The find needs a trusted payload build")
    try:
        shared, tasks = payload_builder.load_verified_payload_records(
            payload, list(payload.task_paths))
    except payload_builder.PayloadBuildError as error:
        raise SectionSessionError(str(error)) from None
    assigned = shared.get("assigned_variables")
    if (not isinstance(assigned, list) or not assigned
            or list(payload.task_paths) != assigned):
        raise SectionSessionError(
            "The payload tasks do not match the assigned variables")
    if shared.get("section") != section:
        raise SectionSessionError(
            f"The trusted payload belongs to another section than {section}")
    expected = (Path(payload.root) / payload_builder.CATEGORIES_NAME).absolute()
    if Path(payload.categorical_profiles_path).absolute() != expected:
        raise SectionSessionError(
            "The categorical profile path is not the payload's own")
    categorical = section_session._load_json(expected)
    pointer = shared.get("categorical_profiles")
    survey = shared.get("survey")
    survey_id = survey.get("id") if isinstance(survey, Mapping) else None
    if (not isinstance(categorical, Mapping)
            or not isinstance(pointer, Mapping)
            or pointer.get("ref") != payload_builder.CATEGORIES_NAME
            or section_session._payload_artifact_sha256(
                categorical, "categorical profile cache") != pointer.get("sha256")):
        raise SectionSessionError(
            "The categorical profile cache does not match the shared payload")
    if categorical.get("survey_id") != survey_id \
            or categorical.get("input_revision") != shared.get("input_revision"):
        raise SectionSessionError(
            "The categorical profile cache belongs to another survey or "
            "input revision")
    return shared, tasks, dict(categorical), [str(item) for item in assigned]


def _find_schema_of(tasks: Mapping[str, Mapping[str, Any]],
                    variables: Sequence[str], *,
                    extract: bool = False) -> dict[str, Any]:
    schemas = {}
    for name in variables:
        output = tasks[name].get("output")
        schema = output.get("schema") if isinstance(output, Mapping) else None
        if not isinstance(schema, Mapping):
            raise SectionSessionError("The variable task has no exact output schema")
        schemas[name] = schema
    # CHANGED (2026-10-05, option B): ``extract`` for a find that code built
    # from the questionnaire extract (find_schema).
    return find_schema(schemas, variables, extract=extract)


def _covered_variables(record: Mapping[str, Any],
                       assigned: Sequence[str]) -> list[str] | None:
    """The variables that a saved find record covers, or None when its list
    is not valid.

    Added (2026-10-04, find variables). A record with no ``variables`` key
    covers every assigned variable (a find of before). A list must hold one
    or more distinct names, and each name must be assigned."""
    if "variables" not in record:
        return list(assigned)
    listed = record.get("variables")
    if (not isinstance(listed, list) or not listed
            or not all(isinstance(name, str) for name in listed)
            or len(set(listed)) != len(listed)
            or any(name not in assigned for name in listed)):
        return None
    return list(listed)


def saved_find(
    survey: Path | str,
    payload: Any,
    section: str,
    variables: Sequence[str],
    shared: Mapping[str, Any],
    tasks: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any] | None:
    """The saved find of this section and payload revision, or None.

    A saved file that does not validate raises SavedFindError, so a run
    never spends a second find without the person knowing.

    CHANGED (2026-10-04, find variables): ``variables`` holds the assigned
    variables of the payload. The find covers the variables that its record
    lists in ``variables``, and the check uses the schema of these variables
    only. Each one must be assigned. A record with no ``variables`` is a find
    of before (or the extract find of LS): it covers every assigned
    variable, and the check is the check of before. Its entries for
    variables that code builds stay in the result, and no code reads them.
    """
    root = _harmonization_root(Path(survey).resolve())
    path = find_path(root, section, payload.revision)
    section_session._assert_confined_output(path, root)
    if not path.exists():
        return None
    relative = path.relative_to(root).as_posix()
    # CHANGED (2026-10-27, check audit): the error names the file, and the
    # run moves it into the archive. The text said "Delete it to run the
    # find again."
    problem = SavedFindError(
        f"The saved section find is not valid: Work/harmonization/"
        f"{relative}.", path=path)
    # CHANGED (2026-10-02, document access): the page counts of the
    # document list, so a saved find can cite a file of Doc/Technical.
    page_counts = section_session.questionnaire_page_counts(
        document_access.holder(survey, shared))
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise problem from None
    # CHANGED (2026-09-30, B1 run loop): the agent LS saves a find that code
    # builds from the lstatus extract (find_from_extract). Its agent name is
    # EXTRACT_FIND_AGENT, and only the section LS accepts it.
    agents = {FIND_AGENT} | ({EXTRACT_FIND_AGENT}
                             if section == EXTRACT_FIND_SECTION else set())
    if (not isinstance(record, Mapping)
            or record.get("schema_version") != "1.0"
            or record.get("section") != section
            or record.get("agent") not in agents
            or record.get("payload_revision") != payload.revision):
        raise problem
    covered = _covered_variables(record, variables)
    if covered is None:
        raise problem
    find = record.get("find")
    try:
        # CHANGED (2026-10-05, option B): an extract find gets the schema of
        # an extract find, so its lstatus entry with no column is valid.
        schema = _find_schema_of(
            tasks, covered, extract=record.get("agent") == EXTRACT_FIND_AGENT)
    except SectionSessionError:
        raise problem from None
    if validate_find(find, schema, page_counts, _column_names(shared),
                     covered):
        raise SavedFindError(str(problem) + document_access.gone_sentence(
            _cited_ids(find, page_counts)), path=path)
    return copy.deepcopy(dict(find))


def find_from_extract(
    survey: Path | str,
    payload: Any,
    extract: Mapping[str, Any] | None,
    *,
    section: str,
    extract_revision: str,
) -> dict[str, Any]:
    """The find of the labor-status agent, built by code from the extract.

    Added (2026-09-30, B1 run loop). Spec R4: "minlaborage and icls_v get one
    small fill. Its find is built by code from the saved lstatus extract,
    with no second read of the PDFs."

    ``payload`` is the payload of the agent LS. ``extract`` is its
    questionnaire extract, and ``extract_revision`` is the payload revision
    of that extract. The find holds every question of the extract, and each
    assigned variable gets an entry with no column and every question id
    (the fixed-value entry).

    CHANGED (2026-10-05, option B): the LS payload holds minlaborage,
    lstatus and icls_v, and the extract is the extract of the LS payload
    (``extract_revision`` is its revision). Before, the extract belonged to
    the LAB payload of lstatus. The entry of lstatus is "several questions".

    The find is saved at the place of a section find, with the revision of
    the LS payload, so the next run loads it with no request. The record also
    holds ``extract_payload_revision``. A saved find of another extract
    revision is built again from the current extract. The function never
    makes a model request. An extract that is None or has no question raises
    SectionSessionError, and the run then gives each variable of the agent an
    unresolved card ("the find failed").
    """
    survey = Path(survey).resolve()
    section = str(section).upper()
    if section != EXTRACT_FIND_SECTION:
        raise SectionSessionError(
            "Only the labor-status agent builds its find from the extract")
    if not re.fullmatch(r"[0-9a-f]{64}", str(extract_revision)):
        raise SectionSessionError("The trusted lstatus payload revision is invalid")
    shared, tasks, _categorical, assigned = _verified_find_inputs(
        payload, section)
    root = _harmonization_root(survey)
    path = find_path(root, section, payload.revision)
    section_session._assert_confined_output(path, root)
    if path.exists():
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            record = None
        # A record that does not parse goes to saved_find, which stops the
        # run with SavedFindError. A record of another extract is built again.
        if not (isinstance(record, Mapping)
                and record.get("agent") == EXTRACT_FIND_AGENT
                and record.get("extract_payload_revision") != extract_revision):
            saved = saved_find(survey, payload, section, assigned, shared, tasks)
            if saved is not None:
                return saved
    questions = [copy.deepcopy(dict(item))
                 for item in (extract or {}).get("questions") or []
                 if isinstance(item, Mapping)] \
        if isinstance(extract, Mapping) else []
    ids = list(dict.fromkeys(str(item.get("id")) for item in questions
                             if item.get("id")))
    if not ids and extract is None \
            and not has_documents(survey, shared):
        # CHANGED (2026-10-04, lstatus fix A2, F12): no read ran because the
        # survey has no document, and the reason says so.
        raise SectionSessionError(NO_DOCUMENT)
    if not ids:
        raise SectionSessionError(
            "The questionnaire extract has no question, so the labor-status "
            "find cannot be built")
    # CHANGED (2026-10-04, routes build, addition C): the LS find carries
    # the classification too. Each of its variables takes one fixed value.
    # CHANGED (2026-10-05, option B): lstatus is a variable of the LS
    # payload, and its value needs several questions, so its entry is
    # "several questions" (EXTRACT_ROUTE_REASON). minlaborage and icls_v keep
    # "one question".
    routed = set(section_session.route_variables(assigned))
    find = {
        "questions": questions,
        "shortlist": {name: {"columns": [], "question_ids": list(ids),
                             "classification": {
                                 "kind": (route_chain.SEVERAL if name in routed
                                          else route_chain.ONE),
                                 "reason": (EXTRACT_ROUTE_REASON if name in routed
                                            else EXTRACT_FIND_REASON)}}
                      for name in assigned},
    }
    # CHANGED (2026-10-01, B4a item 8): the LS find copies a nonempty layout
    # part of the extract. With none, the LS find keeps its bytes.
    layout = extract.get("layout_variables") if isinstance(extract, Mapping) \
        else None
    if isinstance(layout, list) and layout:
        find["layout_variables"] = copy.deepcopy(layout)
    errors = validate_find(
        find, _find_schema_of(tasks, assigned, extract=True),
        section_session.questionnaire_page_counts(
            document_access.holder(survey, shared)),
        _column_names(shared), assigned)
    # CHANGED (2026-11-14, card text has no limit): every error. The text
    # kept the first 5.
    if errors:
        raise SectionSessionError(
            "The questionnaire extract does not give a valid labor-status "
            "find: " + "; ".join(errors))
    section_session._atomic_json(path, {
        "schema_version": "1.0",
        "section": section,
        "agent": EXTRACT_FIND_AGENT,
        "payload_revision": payload.revision,
        "extract_payload_revision": str(extract_revision),
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "find": find,
    }, root=root)
    return copy.deepcopy(find)


def load_saved_find(survey: Path | str, payload: Any, *,
                    section: str) -> dict[str, Any] | None:
    """The saved find after the payload checks, or None when none exists.

    It never starts a model request.
    """
    shared, tasks, _categorical, assigned = _verified_find_inputs(
        payload, section)
    return saved_find(survey, payload, section, assigned, shared, tasks)


def find_or_load(
    survey: Path | str,
    payload: Any,
    *,
    section: str,
    variables: Sequence[str] | None = None,
    runner_factory: Callable[..., Any] | None = None,
    status: Callable[..., None] | None = None,
    before_find: Callable[[], None] | None = None,
    say: Callable[[str], None] | None = None,
    dim: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Return the find of this section and payload revision, running it once.

    CHANGED (2026-10-05, find check): ``dim`` prints the one dim line of
    the entries that the check dropped from the accepted find, because
    their variables are not in the brief (dropped_line; stdout by
    default).

    CHANGED (2026-10-27, check audit): ``dim`` also prints the one dim line
    of the items at fault that the check dropped (left_out_line).

    CHANGED (2026-10-02, document access): the find gets the document list
    and the log entries. The saved record holds ``reads``, and the accepted
    items go into the questionnaire log with the source "find:<S>". ``say``
    prints the one line of a log write that fails (stdout by default).

    CHANGED (2026-10-04, find variables): the find covers ``variables``,
    the find variables of the agent, in the order of the payload. Each
    name must be assigned. With None it covers every assigned variable, as
    before. Before, the find always covered every assigned variable, also
    when ``variables`` named fewer. So the SUR find shortlisted columns and
    questions for the eight variables that code builds, and the DEM find for
    hsize. The brief, the output schema and the check name only the find
    variables, and the saved record lists them in ``variables``. An empty
    list makes no request and saves no file; it returns a find with no
    question and no entry. Owner, 2026-10-04: "Ok make sure that the find
    also does not happen for the 8 of the 14 SUR variables... that indeed
    doesnt make sense!"

    A saved find is reused without a model request, also when it covers
    other variables than ``variables``. A saved find of before covers every
    assigned variable; no code reads its extra entries. A saved find that
    does not cover a variable that now goes to the model gets no new find:
    the run gives that variable an entry with no question
    (section_run.run_agent, covering). The find also runs when the payload
    lists no questionnaire: then no file is attached and the question list
    may be empty. ``before_find`` runs just before a model request.
    CHANGED (2026-10-08, s-start-speed): it runs before the build of the
    find session, because the build signs in.
    """
    survey = Path(survey).resolve()
    section = str(section).upper()
    shared, tasks, categorical, assigned = _verified_find_inputs(
        payload, section)
    if variables is not None and any(str(item) not in assigned
                                     for item in variables):
        raise SectionSessionError(
            "The find was asked for a variable that the payload does not assign")
    asked = None if variables is None else {str(item) for item in variables}
    names = [name for name in assigned if asked is None or name in asked]
    saved = saved_find(survey, payload, section, assigned, shared, tasks)
    if saved is not None:
        return saved
    if not names:
        return {"questions": [], "shortlist": {}}
    root = _harmonization_root(survey)
    path = find_path(root, section, payload.revision)
    log_path = root / "request-log" / (
        datetime.now(timezone.utc).date().isoformat() + ".jsonl")
    section_session._assert_confined_output(path, root)
    section_session._assert_confined_output(log_path, root)
    documents, entries = _session_documents(survey, shared, root, say)

    # CHANGED (2026-10-03, hotfix): the session saves the find at
    # acceptance, and a later failure keeps it (_kept_run). Owner,
    # 2026-10-03: "so its weird because find worked? and it still didnt
    # save".
    # CHANGED (2026-10-04, find variables): the record lists the find
    # variables, so saved_find checks the find with their schema.
    def save(found: Mapping[str, Any]) -> None:
        section_session._atomic_json(path, {
            "schema_version": "1.0",
            "section": section,
            "agent": FIND_AGENT,
            "payload_revision": payload.revision,
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            "variables": list(names),
            "find": found,
            "reads": session.reads(),
        }, root=root)

    # CHANGED (2026-10-08, s-start-speed): ``before_find`` (the live line of
    # the find) runs before the session is built. The build and its sign-in
    # are start steps of the find, so the live line names them. Before, it
    # ran after the build, and the sign-in had no line.
    if before_find is not None:
        before_find()
    session = SectionFindSession(
        shared_payload=shared,
        task_payloads=tasks,
        categorical_profiles=categorical,
        questionnaire_paths=section_session.resolve_questionnaire_paths(
            survey, documents.holder()),
        request_log_path=log_path,
        output_root=root,
        attempt_id=f"section-find-{section}-{payload.revision[:12]}",
        variables=names,
        runner_factory=runner_factory,
        status=status,
        documents=documents,
        log_entries=entries,
        on_accept=save,
        # CHANGED (2026-10-06, document map): the slice of this section.
        document_map=map_slice(survey, documents, section, names),
        # CHANGED (2026-10-08): the find has no run_calculation. Owner,
        # 2026-10-08: "ok yes please remove that tool out of find and
        # fill". It was added on 2026-10-07 (calculation tool).
    )
    _show_map_read(session.document_map, say)
    find = _kept_run(session, what=f"{section} find", say=say)
    if session.dropped:
        _say_line(dim, dropped_line(section, session.dropped))
    # CHANGED (2026-10-27, check audit): one dim line for the items at fault
    # that the check dropped (left_out_line).
    if session.left_out:
        _say_line(dim, left_out_line(section, session.left_out))
    if not session.saved:
        save(find)
    _recall_check(survey, documents, section, find,
                  source=questionnaire_log.FIND_SOURCE.format(section=section), say=say)
    _log_result(root, find, documents, session,
                source=questionnaire_log.FIND_SOURCE.format(section=section),
                revision=payload.revision,
                failed=questionnaire_log.WRITE_FAILED, say=say)
    return find
