"""Evidence-bounded model sessions for harmonization variables.

Every variable session receives one shared payload and one variable task.  When
the trusted payload names questionnaires, the session attaches those exact PDFs
and exposes the same allowlisted search and exact-page tools.  A valid proposal
is saved; execution, deterministic checks, and human approval are later stages.

No questionnaire index is read or built here.  Questionnaire access is by a
document id from the payload manifest, and page retrieval returns both the
text layer (when one exists) and a native PDF containing exactly the requested
pages.  Rejected proposal bodies stay inside ``ProposalDraftSession`` memory.

CHANGED (2026-09-30, GEO section run): ``SectionFillSession`` fills the
variables of one section in one conversation. It opens with the trimmed
evidence of the find (``trim_evidence``) and the packed output schemas
(``pack_output_schemas``). Each variable keeps its own
``VariableAgentSession`` slot with its own hash checks, draft, repair budget
and acceptance files. ``VariableAgentSession`` does not change.

CHANGED (2026-10-05, option B): ``LstatusSession`` and ``run_lstatus_pilot``
are gone, with the prompt lstatus-specialist.md. lstatus is a variable of
the LS fill, so its slot is a ``VariableAgentSession`` like every other
slot, with the row-unit gate of lstatus (person or person_period). The LS
fill evidence holds the column index of the assembled dataset
(``column_index``), as the opening of the lstatus session held it. The
lstatus review (2026-10-04), option B: "move lstatus onto the normal LS fill
with the coming routes".

CHANGED (2026-10-01, B4a items 8 to 11): the reads are cheaper. Owner,
2026-10-01: "shouldnt find agent, once seeing that, just do an extract of
that as well, i mean the excel file?" and "Yes!". On THA the lstatus
specialist made 35 read_questionnaire_file calls, and one request grew from
about 25,000 to 195,000 input tokens. The file tool now searches the rows of
a file, reads one part of at most 20,000 characters at a time, reads each
part once per session, and refuses whole-file reads after about 60,000
characters (session_limits.FILE_READ_BUDGET_CHARS). The trim passes the
layout variables of the find whose names are shortlisted columns.

CHANGED (2026-10-02, document access): the documents of a session can be
the document list of document_access (the keyword ``documents``): the
files of Doc/Questionnaires, the files of Doc/Technical and the DDI
codebooks. Owner, 2026-10-01: "it shouldnt be part of the payload, it should
just have access to it". Every harmonization session reads pages in the
form "once": a page with good text comes back as text only, and a page
whose text is missing or incomplete also comes as its image. The page reads
share the read budget of the file tool, a repeated page is refused, and a
lost conversation clears the reads. The search folds its text with NFKC
and tries again without spaces, and it extracts each page once per
session. A call of a tool that the session does not offer gets one refusal
that names the tools of the session.

CHANGED (2026-10-03, compare): a session of one card binds its card for
the comparison tools (``_benchmark_card``). The search tools and the wider
lookup come with the lookups; their progress rule is the rule of a lookup.
The run asks no look-up question, so a run allows the lookups.

CHANGED (2026-10-02, benchmarks): the fill, the lstatus session and the [s]
conversation can get the benchmark tools of benchmark_tools.py:
lookup_benchmark (with no question since 2026-10-03, see above),
compute_shares and compare_with_report (for a variable of
benchmark_tools.COMPARISONS). A new lookup, a new share and a new report
figure each count as progress once. The reads of an official report count
against its budget in _questionnaire_call. When a slot accepts the proposal
of a variable of COMPARISONS, comparison.json goes into its attempt folder
for the COMPARE block of the card.

CHANGED (2026-10-04, summarize_by): a session with the cross-tab also gets
summarize_by (ColumnSummary): the fill, the lstatus session and the [s]
conversation. It gives the summary numbers of one numeric column for each
group of one categorical column. Owner, 2026-10-04: "just summarize? its
so simple". The first build gave a group with fewer than 10 rows with a
number its counts only. The owner removed that rule on 2026-10-04: "yes
remove that binding". Each group with a number now gets its statistics.

CHANGED (2026-10-04, temporary variables): a session with the cross-tab
also gets make_variable. It makes a temporary variable (tmp_<name>) from
the bands of a number column or the groups of the codes of a column. The
variable lives in the memory of its session only, and no file holds it.
cross_tabulate_columns takes it as a column, and summarize_by takes it as
"by". cross_tabulate_columns also takes "groupings", the bands or groups
of a column in the same call. Owner, 2026-10-04: "also, it should be able
to create a temporary variable, say i asked the agent to crate an age
variable by 0 - 14, 15 - 19 and 20 and above, but it cannot do that".
"""
from __future__ import annotations

import base64
import contextlib
import copy
import hashlib
import io
import json
import math
import os
import re
import sys
import tempfile
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Mapping, Sequence

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
READINESS = CODES / "readiness"
for _folder in (HERE, READINESS):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import benchmark_tools  # noqa: E402
import code_name  # noqa: E402
import data_checks  # noqa: E402
import document_text  # noqa: E402
import escape_keys  # noqa: E402
import file_retry  # noqa: E402
import override_rules  # noqa: E402 - Added (2026-11-04, the override question)
import page_text_index  # noqa: E402 - Added (2026-11-12, document search)
import proposal_transport  # noqa: E402
import schema_catalog  # noqa: E402
import readiness_chat  # noqa: E402
import reference_payload  # noqa: E402 - Added (2026-11-12, reference payload)
import route_chain  # noqa: E402
import session_limits  # noqa: E402
import talk_transcript  # noqa: E402 - Added (2026-11-12, session record)
import source_labels  # noqa: E402
import thesaurus  # noqa: E402
from transport_control import ToolResult  # noqa: E402


GENERIC_PROMPT = HERE / "prompts" / "variable-specialist.md"
GENERIC_AGENT_NAME = "variable-specialist"
# CHANGED (2026-10-05, option B): PROMPT (lstatus-specialist.md) and
# AGENT_NAME ("lstatus-specialist") are gone with the lstatus session. VARIABLE
# names the variable with the row-unit gate of person or person_period
# (LSTATUS_ROW_UNITS).
VARIABLE = "lstatus"
LSTATUS_ROW_UNITS = frozenset({"person", "person_period"})
MAX_SEARCH_RESULTS = 30
MAX_PAGES_PER_READ = 12
MAX_QUERY_CHARS = 500
MAX_CONSECUTIVE_NO_PROGRESS = 3
# Added (2026-11-12, document search): the limits of a page search. Owner,
# 2026-11-12: "Maybe it should habe the better search tool you said and a
# search result with line context".
# The longest pattern of search_questionnaire.
MAX_PATTERN_CHARS = 200
# A pattern search stops after this time. The clock starts when the session
# holds the text of every page, so a slow extraction of the pages takes no
# time from the pattern. Code reads the clock between two lines, and the
# guard of a pattern (search_pattern) limits the cost of one line.
SEARCH_PATTERN_SECONDS = 5.0
# The matched lines that one hit shows, and the cut of one shown line.
SEARCH_PAGE_MATCHES = 5
SEARCH_LINE_CHARS = 200
# The mark of a matched line in the lines of a hit.
SEARCH_LINE_MARK = ">"
PARTIAL_MATCH = "partial"
PATTERN_EMPTY = "The pattern is empty. Give a regular expression."
PATTERN_LONG = ("The pattern is too long. Give a regular expression of at "
                "most {limit} characters.")
PATTERN_BAD = ("The pattern is not a valid regular expression ({reason}). "
               "Correct it, or search with query.")
PATTERN_RISKY = ("The pattern has a repeat, an optional part or an "
                 "alternative inside a repeat, which can run for minutes. "
                 "Write it with no repeat and no ? inside a repeat.")
PATTERN_OPEN = ("The pattern has more than {limit} open repeats such as .* "
                "or \\w+, which can run for minutes. Use at most {limit}.")
PATTERN_MANY = ("The pattern has too many optional parts, repeats and "
                "alternatives together, which can run for minutes. Use "
                "fewer parts with ?, *, + or {m,n}, or fewer alternatives.")
PATTERN_SLOW = ("The pattern ran for more than {seconds:g} seconds. Use a "
                "simpler pattern, or search with query.")
SEARCH_NEEDS_TEXT = "A questionnaire search needs text"
# CHANGED (2026-10-27, the card agent): the reference that code writes for
# a mark of the note of a fill (person_instruction "message 1").
NOTE_REFERENCE = "note of {date}"
# CHANGED (2026-10-27, the card agent marks): the task.json field of the UTC
# date of a note (human_review_feedback), and its form.
NOTE_DATE_FIELD = "human_review_feedback_at"
_NOTE_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


class ReviewNote(str):
    """The text of a saved note, with the UTC date of the note in
    ``noted_at`` (None when the saved record has no date).

    Added (2026-10-27, the card agent marks). The reference of a mark of the
    note reads the date of the note, not the date of the fill. A plain text
    note has no date, and the fill then uses its own date."""

    noted_at: str | None = None

    def __new__(cls, text: str, noted_at: str | None = None) -> "ReviewNote":
        note = super().__new__(cls, text)
        note.noted_at = noted_at if isinstance(noted_at, str) \
            and _NOTE_DATE.fullmatch(noted_at) else None
        return note


def note_date(note: Any) -> str | None:
    """The UTC date of a note (ReviewNote.noted_at), or None."""
    found = getattr(note, "noted_at", None)
    return found if isinstance(found, str) and _NOTE_DATE.fullmatch(found) else None
# CHANGED (2026-09-30, B1 run loop): the two request ceilings live in
# session_limits, so the plan page can read them with no model module.
MAX_MODEL_REQUESTS_PER_ATTEMPT = session_limits.MAX_MODEL_REQUESTS_PER_ATTEMPT
# CHANGED (2026-10-27, check audit): MAX_REPAIRS is gone with the budget of
# one submission and two repairs. A slot of the fill and of the talk can
# submit and repair while it has no accepted proposal. A failed submission or
# repair is progress only when it leaves fewer errors, or the same number of
# errors at other places (VariableAgentSession._failure_progress). The stop
# after MAX_CONSECUTIVE_NO_PROGRESS requests with no progress and the
# request limits end a stuck loop. Before, a variable whose first repair did
# not lower the error count had no path left. Owner, 2026-10-26: "Stop being
# so anal."
# The runtime rule of the fill about submissions and repairs. The talk puts
# its own rule in its place (card_conversation.TALK_RULE).
FILL_BUDGET_RULE = (
    "Submit or repair a variable as often as you need inside request_limit. "
    "A failed submission or repair is progress only when it leaves fewer "
    "errors, or errors at other places. Three requests in a row with no "
    "progress stop the fill.")
ACCEPTANCE_RECEIPT = "acceptance.json"
# The fill session of a section (2026-09-30, GEO section run).
FILL_PROMPT = HERE / "prompts" / "section-fill.md"
# Added (2026-11-14, Fill procedure): the ordered steps of a batch. Only
# the Fill prompt holds them (SectionFillSession.FILL_PROCEDURE).
FILL_PROCEDURE_PROMPT = HERE / "prompts" / "section-fill-procedure.md"
FILL_AGENT_NAME = "section-fill"
MAX_FILL_REQUESTS = session_limits.MAX_FILL_REQUESTS
# CHANGED (2026-10-01, B4a item 5): the two stops of a fill, by their key.
# Owner, 2026-10-01: "we need to know if the variable is missing because its
# not looked at." A variable whose slot is still open when the fill stops
# gets "not looked at" (no submission) or "not finished" (a submission).
# CHANGED (2026-10-08, JOB fill of 20): the text of the request limit is a
# template, so the stop of a JOB fill names its limit of 20
# (fill_stop_text). FILL_STOPS keeps its keys and the text of
# MAX_FILL_REQUESTS.
FILL_LIMIT_TEXT = "the fill reached its {limit}-request limit"
FILL_STOPS = {
    "request_limit": FILL_LIMIT_TEXT.format(limit=MAX_FILL_REQUESTS),
    "no_progress": (f"the fill stopped after {MAX_CONSECUTIVE_NO_PROGRESS} "
                    "requests with no progress"),
}


# CHANGED (2026-10-01, B4b item 28): the one line that the runtime adds for
# the model to the last allowed request of a session with an open variable.
# The person does not see it. Owner, 2026-10-01: "yes, i agree. i also want a
# note in the card saying submitted on the last allowe request of the fill".
LAST_REQUEST_NOTICE = (
    "This is the last request of this fill. Submit a proposal now for every "
    "variable that has none, unresolved with its reason if you must.")
# Added (2026-11-20, codebook search). Owner, 2026-11-16: "Yes i want that".
# The fill can give up on the codes of a column before it looks in the
# codebook. So code refuses the first such proposal of each variable when no
# search or read of a codebook in the fill names the column. The words equal
# proposal_review.CODES_UNREADABLE, which the card reads, and the doc-check
# type equals docmap_mapper.CODEBOOK_TYPES.
CODES_UNREADABLE = "The codes cannot be read"
CODEBOOK_DOC_TYPES = frozenset({"codebook"})
CODEBOOK_SEARCH_REFUSAL = (
    "Search the {books} {documents} for {column} first. No search or read of "
    "a codebook in this fill names {column}. If the {books} {verb} not "
    "explain the codes, send the same proposal again.")
# CHANGED (2026-10-02, document access): the one refusal of a call of a
# tool that the session does not offer (owner addition, 2026-10-02). It
# counts as no progress, as the failed call of before did.
UNKNOWN_TOOL = "This session does not offer that tool. Its tools are: {names}."
# CHANGED (2026-10-06, Escape stops one variable): the texts of a variable
# that the person stopped during the fill. Owner, 2026-10-06: "Yes, create a
# key to stop one variable". The model gets PERSON_STOP_NOTICE in the next
# tool reply (the key "notice" of the JSON reply) and PERSON_STOP_REFUSAL for
# a later submission or repair of that variable. PERSON_STOP_REASON is the
# reason of its failure receipt.
PERSON_STOP_NOTICE = ("The person stopped {variable}. Send no submission or "
                      "repair for {variable}. Go on with the other variables.")
PERSON_STOP_REFUSAL = ("The person stopped this variable. Send no submission "
                       "or repair for it.")
PERSON_STOP_REASON = "The person stopped this variable during the fill."
# The receipt value of "stopped_by" for that variable.
STOPPED_BY_PERSON = "person"
# CHANGED (2026-10-07, small [s] context): a column argument of a tool is a
# string with this short description. Before, the argument listed every
# column name of the assembled dataset as its allowed values, so up to 9
# tool definitions of one request each held the whole list. Owner,
# 2026-10-06: "no thats fine... we need descriptions". The local check of
# each tool still refuses a name that is not a column, with its own reason.
COLUMN_DESCRIPTION = ("A column name of the assembled dataset, as the first "
                      "message lists it.")
TEMPORARY_DESCRIPTION = ("A column name of the assembled dataset, as the "
                         "first message lists it, or a temporary variable "
                         "of make_variable (tmp_<name>).")


def unknown_tool_reply(tools: Sequence[Mapping[str, Any]]) -> str:
    """The refusal of a tool that the session does not offer."""
    names = ", ".join(str(tool.get("name")) for tool in tools
                      if isinstance(tool, Mapping) and tool.get("name"))
    return _canonical_json({"status": "refused",
                            "reason": UNKNOWN_TOOL.format(names=names)})


def codes_unreadable_column(proposal: Mapping[str, Any]) -> str | None:
    """The column of a proposal whose limitation starts with
    CODES_UNREADABLE, or None. The column is the first source, and an
    empty text means that the proposal names no source. The rule is the
    rule of the card (proposal_review._codes_column). Added (2026-11-20,
    codebook search)."""
    for item in proposal.get("limitations") or []:
        issue = item.get("issue") if isinstance(item, Mapping) else None
        if isinstance(issue, str) and issue.strip().casefold().startswith(
                CODES_UNREADABLE.casefold()):
            for source in proposal.get("sources") or []:
                if isinstance(source, Mapping) and isinstance(source.get("id"), str):
                    return source["id"]
            return ""
    return None


def _strings_of(value: Any) -> list[str]:
    """Each string of a JSON value, in order. Added (2026-11-20, codebook
    search)."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, Mapping):
        return [text for item in value.values() for text in _strings_of(item)]
    if isinstance(value, list):
        return [text for item in value for text in _strings_of(item)]
    return []


def fill_stop_text(stop: str, limit: int | None = None) -> str:
    """The text of the stop ``stop`` of a fill. ``limit`` is the request
    limit of the fill (session_limits.fill_requests), so the stop of a JOB
    fill names 20. With None, the text is FILL_STOPS[stop]. Added
    (2026-10-08, JOB fill of 20)."""
    if stop == "request_limit" and limit is not None:
        return FILL_LIMIT_TEXT.format(limit=limit)
    return FILL_STOPS[stop]


def fill_stop_logic(stop: str, looked_at: bool, limit: int | None = None) -> str:
    """The LOGIC text of a variable that a stopped fill left open, for
    example "not looked at: the fill reached its request limit".

    Added (2026-10-01, B4a item 5). CHANGED (2026-10-08, JOB fill of 20):
    ``limit`` is the request limit of the fill (fill_stop_text)."""
    return (("not finished: " if looked_at else "not looked at: ")
            + fill_stop_text(stop, limit))


# The strategies that the local runtime runs for a section variable.
EXECUTABLE_STRATEGIES = (
    "verified_gld_variable_retained",
    "direct_copy",
    "recode_or_standardize",
    "fixed_value_or_metadata",
)
# CHANGED (2026-10-01, B2 new constructions): the operations of the closed
# set that a model may pick (decision E1). The code-only operations stay out.
# CHANGED (2026-11-14, flag and do not block): the directed_only operations
# stay out too. The fill schema has no shape for them.
EXECUTABLE_OPERATIONS = tuple(
    name for name, operation in schema_catalog.OPERATIONS.items()
    if not operation.code_only and not operation.directed_only)


def model_schema(schema: Mapping[str, Any]) -> dict[str, Any]:
    """The output schema that the fill shows the model: the same schema
    without the code-only operation shapes ("x-code-only").

    Added (2026-10-01, B2 new constructions). The acceptance still validates
    the full schema, so a model proposal with a code-only shape is accepted
    and then gets the unresolved card."""
    result = copy.deepcopy(dict(schema))
    construction = (result.get("properties") or {}).get("construction")
    if isinstance(construction, dict) and isinstance(construction.get("oneOf"), list):
        construction["oneOf"] = [shape for shape in construction["oneOf"]
                                 if not (isinstance(shape, Mapping)
                                         and shape.get("x-code-only") is True)]
    return result


# CHANGED (2026-10-27, the card agent marks): the line of a code-only
# operation shape in the schema of the card talk (talk_schema).
CODE_ONLY_LINE = ("Code builds this operation. Use it only when the person "
                  "asks for it, and cite the message of the person on the "
                  "construction.")


def talk_schema(schema: Mapping[str, Any]) -> dict[str, Any]:
    """The output schema that the card talk shows the model: the whole
    schema, with the code-only operation shapes, and CODE_ONLY_LINE as the
    description of each such shape.

    Added (2026-10-27, the card agent marks). A model proposal with a
    code-only operation runs when the person directed the whole
    construction (section_run._cannot_run). The fill keeps model_schema."""
    result = copy.deepcopy(dict(schema))
    construction = (result.get("properties") or {}).get("construction")
    if isinstance(construction, dict) and isinstance(construction.get("oneOf"), list):
        for shape in construction["oneOf"]:
            if isinstance(shape, dict) and shape.get("x-code-only") is True:
                shape["description"] = CODE_ONLY_LINE
    return result


ROUTE_STRATEGY = "multi_question_construction"


def chain_check_of(survey: Path | str, find: Any,
                   variables: Sequence[str]) -> dict[str, Any] | None:
    """The decision order of the chain (route_chain.chain_check) for a
    batch with route variables, over the columns that the find shortlisted
    for them, or None. It reads file names first and makes no model
    request. A failure gives None, so it never stops a fill.

    Added (2026-10-04, routes build, addition D). Owner, 2026-10-04: "it
    should just be reading off the file names in Doc/Questionnaires, not
    digging deep into the files right?"."""
    names = route_variables(variables)
    if not names:
        return None
    shortlist = find.get("shortlist") if isinstance(find, Mapping) else None
    columns: list[str] = []
    for name in names:
        entry = shortlist.get(name) if isinstance(shortlist, Mapping) else None
        if isinstance(entry, Mapping) and not entry.get("no_source"):
            columns += [str(item) for item in entry.get("columns") or []]
    try:
        return route_chain.chain_check(survey, columns=columns)
    except Exception:  # noqa: BLE001 - the chain check never stops a fill
        return None


def route_variables(variables: Sequence[str]) -> list[str]:
    """The variables of a batch that may use the routes (ROUTE_STRATEGY):
    the category variables (schema_catalog.CHAIN_VARIABLES), in batch order.

    Added (2026-10-04, routes for every category variable). Owner,
    2026-10-04: "ok so that should be possible with any GLD variable.., to
    build with several questions", then "yes do that".

    CHANGED (2026-10-05, option B): lstatus too. It is filled in the LS fill,
    so its routes follow the rules of the fill: the classification of the
    find, the chain check and the counts of the data steps. Before, lstatus
    had its own specialist session and was never in a fill batch.

    CHANGED (2026-10-05, the number routes): firmsize_l, firmsize_u and
    wage_no_compen too (schema_catalog.NUMBER_ROUTE_VARIABLES), whose routes
    give a number. Owner, 2026-10-05: "we should dadd that fo rall variables
    taht allow multi_question_construction", and the choice "Two steps"."""
    return [name for name in variables if name in schema_catalog.CHAIN_VARIABLES]


def executable_strategies(variables: Sequence[str]) -> list[str]:
    """The strategy list of the runtime part of a batch: EXECUTABLE_STRATEGIES,
    then ROUTE_STRATEGY when the batch holds a route variable
    (route_variables). runtime.route_variables then names the variables
    that may use the routes.

    Added (2026-10-05, hotfix of the strategy list). Owner, 2026-10-05: "The
    executable strategies for educat7 does not include
    multi_question_construction...", then "we should dadd that fo rall
    variables taht allow multi_question_construction". Before, the list never
    held the routes, and the prompt said to use only the strategies of the
    list before it named the routes. EXECUTABLE_STRATEGIES stays the four
    strategies that run for every variable (section_run._cannot_run)."""
    names = list(EXECUTABLE_STRATEGIES)
    if route_variables(variables):
        names.append(ROUTE_STRATEGY)
    return names


def executable_operations(variables: Sequence[str], *,
                          directed: bool = False) -> dict[str, list[str]]:
    """The operations that the model may pick, for each variable of a batch
    that has one. Added (2026-10-01, B2 new constructions).

    CHANGED (2026-11-14, flag and do not block): ``directed`` adds the
    directed_only operations. The card talk passes it, and the fill does
    not."""
    listed = [name for name, operation in schema_catalog.OPERATIONS.items()
              if name in EXECUTABLE_OPERATIONS
              or (directed and operation.directed_only and not operation.code_only)]
    result: dict[str, list[str]] = {}
    for variable in variables:
        names = [name for name in listed
                 if schema_catalog.operation_supports(name, variable,
                                                      directed=directed)]
        if names:
            result[variable] = names
    return result
SAVED_MESSAGE = (
    "Proposal saved; it has not been executed, checked, or approved."
)


class SectionSessionError(RuntimeError):
    """The specialist session could not produce a safe saved proposal."""


class StateRecoveryBlocked(SectionSessionError):
    """Provider state was lost while an invalid draft existed only in memory."""


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def _payload_artifact_sha256(value: Any, label: str) -> str:
    """Hash the exact stable JSON form used by the payload publisher."""
    try:
        encoded = (json.dumps(
            value, ensure_ascii=False, allow_nan=False,
            sort_keys=True, indent=2,
        ) + "\n").encode("utf-8")
    except (TypeError, ValueError, RecursionError):
        raise SectionSessionError(f"The {label} artifact is malformed") from None
    return hashlib.sha256(encoded).hexdigest()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _link_like(path: Path) -> bool:
    junction = getattr(path, "is_junction", None)
    return path.is_symlink() or bool(junction and junction())


def _assert_confined_output(path: Path, root: Path) -> None:
    """Refuse output paths that escape or traverse a symlink/junction."""
    root = root.absolute()
    path = path.absolute()
    try:
        relative = path.relative_to(root)
    except ValueError:
        raise SectionSessionError("A session output is outside Work/harmonization") from None
    if _link_like(root):
        raise SectionSessionError("Work/harmonization cannot be a symlink or junction")
    current = root
    for part in relative.parts:
        current = current / part
        if current.exists() and _link_like(current):
            raise SectionSessionError(
                "A session output path contains a symlink or junction"
            )
    if not _within(path.resolve(strict=False), root.resolve(strict=False)):
        raise SectionSessionError("A session output resolves outside Work/harmonization")


def _atomic_json(path: Path, value: Mapping[str, Any], *, root: Path) -> None:
    _assert_confined_output(path, root)
    path.parent.mkdir(parents=True, exist_ok=True)
    _assert_confined_output(path, root)
    descriptor, temporary = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(value, handle, ensure_ascii=False, sort_keys=True,
                      indent=2, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        _assert_confined_output(path, root)
        file_retry.replace(temporary, path)
    except Exception:
        file_retry.remove(temporary)
        raise


def _artifact_pointer(path: Path, root: Path) -> dict[str, str]:
    resolved = path.resolve()
    if not _within(resolved, root.resolve()):
        raise SectionSessionError("A payload artifact is outside Work/harmonization")
    return {"ref": resolved.relative_to(root.resolve()).as_posix(),
            "sha256": _sha256(resolved)}


def _safe_error_type(error: BaseException) -> str:
    name = type(error).__name__
    return name if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", name) \
        else "SessionFailure"


def _manifest_documents(shared_payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    holder = shared_payload.get("questionnaires")
    documents = holder.get("documents") if isinstance(holder, Mapping) else None
    if documents is None:
        return []
    if not isinstance(documents, list) or not all(isinstance(item, Mapping)
                                                  for item in documents):
        raise SectionSessionError("The questionnaire manifest is malformed")
    return [dict(item) for item in documents]


def _manifest_files(shared_payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The non-PDF questionnaire files of the manifest (its optional list)."""
    holder = shared_payload.get("questionnaires")
    files = holder.get("files") if isinstance(holder, Mapping) else None
    if files is None:
        return []
    if not isinstance(files, list) or not all(isinstance(item, Mapping)
                                              for item in files):
        raise SectionSessionError("The questionnaire manifest is malformed")
    return [dict(item) for item in files]


def questionnaire_page_counts(
    shared_payload: Mapping[str, Any],
) -> dict[str, int]:
    """The page count of every listed questionnaire, keyed by its id.

    A non-PDF file has no pages. It counts as one page, so a proposal cites
    it as page 1. The session and the later checks use this one map.
    """
    result = {str(item["id"]): int(item["pages"])
              for item in _manifest_documents(shared_payload)}
    for item in _manifest_files(shared_payload):
        result[str(item["id"])] = 1
    return result


def resolve_questionnaire_paths(
    survey_root: Path | str,
    shared_payload: Mapping[str, Any],
) -> dict[str, Path]:
    """Resolve only manifest refs that remain inside ``survey_root``.

    Tool calls receive a document id, never a path.  This resolver is the only
    place a model-facing manifest ref becomes a local file path. It resolves
    the PDFs and the other listed files.
    """
    root = Path(survey_root).resolve()
    result: dict[str, Path] = {}
    for item in [*_manifest_documents(shared_payload),
                 *_manifest_files(shared_payload)]:
        document_id = item.get("id") or item.get("document_id")
        ref = item.get("ref")
        if not isinstance(document_id, str) or not document_id:
            raise SectionSessionError("A questionnaire manifest entry has no id")
        if document_id in result:
            raise SectionSessionError("The questionnaire manifest repeats a document id")
        if not isinstance(ref, str) or not ref or Path(ref).is_absolute():
            raise SectionSessionError("A questionnaire manifest ref is not survey-relative")
        target = (root / ref).resolve()
        if not _within(target, root):
            raise SectionSessionError("A questionnaire manifest ref leaves the survey folder")
        result[document_id] = target
    return result


class SearchRefused(SectionSessionError):
    """A page search that code refuses with a plain text. The provider
    turns it into a refusal reply (Added 2026-11-12, document search)."""


# The guard of a pattern. The regular expressions of Python have no time
# limit, so code refuses the forms that can run for minutes on one line.
# A choice is a place where a match can go more than one way: a repeat
# that can take different counts (?, *, +, {m,n}) or a list of
# alternatives. Code refuses three forms.
# * A choice or a repeat inside a repeat, for example (a+)+ or (.?){30}.
# * More than _OPEN_REPEATS open repeats, for example .*.*.*x. An open
#   repeat can take more than _SHORT_REPEAT times.
# * Too many ways together. Code multiplies the ways of each choice (2 for
#   a ?, 21 for {0,20}, the count of the alternatives, and _OPEN_WAYS for
#   an open repeat) and refuses a product above _PATTERN_WAYS. So 16 times
#   .? and 5 times .{0,20} are refused.
# A repeat of white space is no choice, because a shown line holds single
# spaces only. A pattern reads at most _PATTERN_LINE_CHARS characters of a
# line. The two limits come from a measurement of 2026-11-12 on lines of
# 500 characters of one kind. A line is matched two times (as it is and
# folded). The slowest allowed forms that were tried took 3.3 s for one
# line ([a-z]*[a-z]*[a-z]?[a-z]?Z) and 2.4 s (.*.*.?.?Z). So one line can
# pass the clock of SEARCH_PATTERN_SECONDS by some seconds, not by minutes.
_PATTERN_LINE_CHARS = 500
_OPEN_REPEATS = 2
_SHORT_REPEAT = 20
_OPEN_WAYS = 100
_PATTERN_WAYS = 40_000


def _spaces_only(items: Any) -> bool:
    """True when a parsed item matches only white space."""
    def space(op: Any, value: Any) -> bool:
        name = getattr(op, "name", "")
        if name == "CATEGORY":
            return getattr(value, "name", "") == "CATEGORY_SPACE"
        if name == "LITERAL":
            return chr(value).isspace()
        return name == "IN" and all(space(*item) for item in value)

    return len(items) == 1 and space(*items[0])


def _pattern_shape(items: Any, group: type,
                   inside: bool = False) -> tuple[bool, int, int]:
    """Three facts of a parsed pattern: whether a choice or a repeat is
    inside a repeat, the count of its open repeats, and the product of the
    ways of its choices."""
    nested, open_repeats, ways = False, 0, 1

    def part(items: Any, inside: bool) -> int:
        nonlocal nested, open_repeats
        found = _pattern_shape(items, group, inside)
        nested = nested or found[0]
        open_repeats += found[1]
        return found[2]

    for op, value in items:
        name = getattr(op, "name", "")
        if name == "BRANCH":
            nested = nested or inside
            ways *= sum(part(item, inside) for item in value[1])
        elif name.endswith("_REPEAT"):
            low, high, body = value
            spaces = _spaces_only(body)
            repeat = high > 1
            choice = high > low and not spaces
            if inside and (repeat or choice):
                nested = True
            if repeat and high > _SHORT_REPEAT and not spaces:
                open_repeats += 1
            inner = part(body, inside or repeat)
            if repeat:
                ways *= inner * (min(high - low + 1, _OPEN_WAYS)
                                 if choice else 1)
            else:
                ways *= inner + 1 if choice else inner
        else:
            # A group, a look ahead or behind, or a conditional part.
            parts = [value]
            while parts:
                item = parts.pop()
                if isinstance(item, group):
                    ways *= part(item, inside)
                elif isinstance(item, (tuple, list)):
                    parts.extend(item)
    return nested, open_repeats, ways


def search_pattern(pattern: Any) -> "re.Pattern[str]":
    """The compiled pattern of a page search, with no case. A pattern that
    is empty, too long, not valid or able to run for minutes raises
    SearchRefused with the text for the model."""
    if not isinstance(pattern, str) or not pattern.strip():
        raise SearchRefused(PATTERN_EMPTY)
    if len(pattern) > MAX_PATTERN_CHARS:
        raise SearchRefused(PATTERN_LONG.format(limit=MAX_PATTERN_CHARS))
    import warnings  # noqa: PLC0415

    try:
        from re import _parser as parser  # noqa: PLC0415 - Python 3.11 on
    except ImportError:
        import sre_parse as parser  # noqa: PLC0415
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            parsed = parser.parse(pattern, re.IGNORECASE)
            compiled = re.compile(pattern, re.IGNORECASE)
    except (re.error, RecursionError, OverflowError, ValueError) as error:
        reason = " ".join(str(error).split())[:120] or type(error).__name__
        raise SearchRefused(PATTERN_BAD.format(reason=reason)) from None
    nested, open_repeats, ways = _pattern_shape(parsed, parser.SubPattern)
    if nested:
        raise SearchRefused(PATTERN_RISKY)
    if open_repeats > _OPEN_REPEATS:
        raise SearchRefused(PATTERN_OPEN.format(limit=_OPEN_REPEATS))
    if ways > _PATTERN_WAYS:
        raise SearchRefused(PATTERN_MANY)
    return compiled


def _page_lines(text: str) -> list[tuple[int, str]]:
    """The lines of a page text that hold text: the number and the line
    with one space for each run of white space. The number counts every
    line of the page text, as the excerpt of read_blocks counts them."""
    return [(number, " ".join(line.split()))
            for number, line in enumerate(text.splitlines(), 1)
            if line.strip()]


def _word_lines(lines: Sequence[tuple[int, str]], terms: Sequence[str]
                ) -> tuple[list[tuple[int, int | None]], int]:
    """The lines to show for the search words, as (index, place of the
    word), at most SEARCH_PAGE_MATCHES, and the count of the lines that
    hold a word. Each next line is the one that holds the most words that
    no earlier line holds, so a rare word gets its line before a common
    word gets a second line. When the shown lines hold every word, only a
    line with as many words as the first one joins them."""
    held: dict[int, frozenset[str]] = {}
    for index, (_, text) in enumerate(lines):
        folded = document_text.fold(text)
        found = frozenset(term for term in terms if term in folded)
        if found:
            held[index] = found
    order: list[int] = []
    covered: set[str] = set()
    rest = dict(held)
    while rest and len(order) < SEARCH_PAGE_MATCHES:
        best = max(rest, key=lambda index: (len(rest[index] - covered),
                                            len(rest[index]), -index))
        if order and not rest[best] - covered \
                and len(rest[best]) < len(held[order[0]]):
            break
        covered |= rest.pop(best)
        order.append(best)
    result: list[tuple[int, int | None]] = []
    for index in order:
        low = lines[index][1].casefold()
        places = [low.find(term) for term in held[index] if term in low]
        result.append((index, min(places) if places else None))
    return result, len(held)


def _tight_lines(lines: Sequence[tuple[int, str]], tight: str
                 ) -> list[tuple[int, int | None]]:
    """The lines that hold the search text when both have no spaces."""
    return [(index, None) for index, (_, text) in enumerate(lines)
            if tight in document_text.fold_tight(text)]


def _pattern_lines(lines: Sequence[tuple[int, str]], regex: "re.Pattern[str]",
                   deadline: float) -> list[tuple[int, int | None]]:
    """The lines where the pattern matches the line or its folded form."""
    import time  # noqa: PLC0415

    result: list[tuple[int, int | None]] = []
    for index, (_, text) in enumerate(lines):
        if time.monotonic() > deadline:
            raise SearchRefused(PATTERN_SLOW.format(
                seconds=SEARCH_PATTERN_SECONDS))
        text = text[:_PATTERN_LINE_CHARS]
        found = regex.search(text)
        if found is not None:
            result.append((index, found.start()))
        elif regex.search(document_text.fold(text)[:_PATTERN_LINE_CHARS]) \
                is not None:
            result.append((index, None))
    return result


def _cut_line(text: str, place: int | None) -> str:
    """One shown line of at most SEARCH_LINE_CHARS characters of the page.
    A longer line shows the part around the match."""
    if len(text) <= SEARCH_LINE_CHARS:
        return text
    start = max(min((place or 0) - SEARCH_LINE_CHARS // 4,
                    len(text) - SEARCH_LINE_CHARS), 0)
    end = start + SEARCH_LINE_CHARS
    return (("... " if start else "") + text[start:end]
            + (" ..." if end < len(text) else ""))


def _context_lines(lines: Sequence[tuple[int, str]],
                   matched: Mapping[int, int | None]) -> str:
    """The matched lines of one page with FILE_SEARCH_AROUND lines before
    and after each, as the file search gives rows. Each line starts with its
    line number. SEARCH_LINE_MARK follows the number of a matched line. A
    line "..." separates two groups of lines."""
    shown: list[str] = []
    last: int | None = None
    for index in sorted(matched):
        low = max(index - FILE_SEARCH_AROUND, 0)
        high = min(index + FILE_SEARCH_AROUND, len(lines) - 1)
        for near in range(low, high + 1):
            if last is not None and near <= last:
                continue
            if last is not None and near > last + 1:
                shown.append("...")
            number, text = lines[near]
            mark = SEARCH_LINE_MARK if near in matched else " "
            shown.append(f"{number}{mark} {_cut_line(text, matched.get(near))}")
            last = near
    return "\n".join(shown)


class QuestionnaireLibrary:
    """Allowlisted questionnaire search and exact-page retrieval.

    CHANGED (2026-11-12, document search): with ``text_folder``, the page
    texts of each PDF are saved there by file hash (page_text_index), and a
    later session loads them and extracts no page. ``notice`` hears one
    line when a saved record does not load or a write fails; the library
    then extracts the pages as before."""

    def __init__(self, manifest: Sequence[Mapping[str, Any]],
                 allowed_paths: Mapping[str, Path | str], *,
                 text_folder: Path | str | None = None) -> None:
        self._entries: dict[str, dict[str, Any]] = {}
        self._text_folder = Path(text_folder) if text_folder is not None \
            else None
        self._sha256: dict[str, str] = {}
        self._page_counts: dict[str, int] = {}
        # The state of the saved page texts of each PDF in this session:
        # "saved" (loaded or written), "none" or "failed".
        self._index_state: dict[str, str] = {}
        self._index_told: set[str] = set()
        self.notice: Callable[[str], None] | None = None
        self._paths: dict[str, Path] = {}
        self._bytes: dict[str, bytes] = {}
        self._page_text_cache: dict[tuple[str, int], str | None] = {}
        # CHANGED (2026-10-02, document access): one reader for each PDF, the
        # image rule of each page, and the count of page extractions (the
        # tests count them).
        self._readers: dict[str, Any] = {}
        self._image_cache: dict[tuple[str, int], bool] = {}
        self.extractions = 0
        for raw in manifest:
            entry = dict(raw)
            document_id = entry.get("id") or entry.get("document_id")
            if (not isinstance(document_id, str)
                    or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}",
                                        document_id)
                    or ".." in document_id):
                raise SectionSessionError("A questionnaire manifest entry has no id")
            if document_id in self._entries:
                raise SectionSessionError("The questionnaire manifest repeats a document id")
            if document_id not in allowed_paths:
                raise SectionSessionError(
                    f"No allowlisted file was supplied for questionnaire {document_id!r}"
                )
            path = Path(allowed_paths[document_id]).resolve()
            if path.suffix.casefold() != ".pdf" or not path.is_file():
                raise SectionSessionError(
                    f"Questionnaire {document_id!r} is not an available PDF"
                )
            try:
                data = path.read_bytes()
            except OSError as error:
                raise SectionSessionError(
                    f"Questionnaire {document_id!r} could not be read "
                    f"({type(error).__name__})"
                ) from None
            expected = entry.get("sha256")
            digest = hashlib.sha256(data).hexdigest()
            if expected is not None and (
                not isinstance(expected, str)
                or not re.fullmatch(r"[0-9a-f]{64}", expected)
                or digest != expected
            ):
                raise SectionSessionError(
                    f"Questionnaire {document_id!r} does not match its manifest digest"
                )
            expected_size = entry.get("size")
            if expected_size is not None and (
                isinstance(expected_size, bool)
                or not isinstance(expected_size, int)
                or expected_size != len(data)
            ):
                raise SectionSessionError(
                    f"Questionnaire {document_id!r} does not match its manifest size"
                )
            try:
                pages = len(self._reader_from_bytes(data).pages)
            except Exception as error:
                raise SectionSessionError(
                    f"Questionnaire PDF could not be read ({type(error).__name__})"
                ) from None
            expected_pages = entry.get("pages")
            if expected_pages is not None and (
                isinstance(expected_pages, bool)
                or not isinstance(expected_pages, int)
                or expected_pages != pages
            ):
                raise SectionSessionError(
                    f"Questionnaire {document_id!r} does not match its manifest page count"
                )
            self._entries[document_id] = entry
            self._paths[document_id] = path
            self._bytes[document_id] = data
            self._sha256[document_id] = digest
            self._page_counts[document_id] = pages
        if set(allowed_paths) != set(self._entries):
            raise SectionSessionError(
                "Questionnaire files must match the payload manifest exactly"
            )

    @property
    def document_ids(self) -> tuple[str, ...]:
        return tuple(sorted(self._entries))

    def _reader(self, document_id: str):
        if document_id not in self._bytes:
            raise SectionSessionError("Unknown questionnaire document id")
        if document_id in self._readers:
            return self._readers[document_id]
        try:
            self._readers[document_id] = self._reader_from_bytes(
                self._bytes[document_id])
            return self._readers[document_id]
        except SectionSessionError:
            raise
        except Exception as error:
            raise SectionSessionError(
                f"Questionnaire PDF could not be read ({type(error).__name__})"
            ) from None

    @staticmethod
    def _reader_from_bytes(data: bytes):
        from pypdf import PdfReader  # noqa: PLC0415

        return PdfReader(io.BytesIO(data))

    @staticmethod
    def _attachment(filename: str, data: bytes) -> dict[str, str]:
        encoded = base64.b64encode(data).decode("ascii")
        return {
            "type": "input_file",
            "filename": filename,
            "file_data": f"data:application/pdf;base64,{encoded}",
        }

    def full_attachments(self, only: Iterable[str] | None = None
                         ) -> list[dict[str, str]]:
        """Return each allowlisted questionnaire as its exact PDF bytes.

        CHANGED (2026-10-02, document access): ``only`` names the PDFs of
        the attach rule; None attaches every PDF, as before."""
        chosen = None if only is None else set(only)
        return [
            self._attachment(f"{document_id}.pdf", self._bytes[document_id])
            for document_id in self.document_ids
            if chosen is None or document_id in chosen
        ]

    def name(self, document_id: str) -> str:
        """The file name of one PDF of the manifest."""
        ref = self._entries.get(document_id, {}).get("ref")
        return Path(str(ref)).name if isinstance(ref, str) else document_id

    def total_pages(self, document_id: str) -> int:
        return len(self._reader(document_id).pages)

    def page_object(self, document_id: str, page: int) -> Any:
        return self._reader(document_id).pages[page - 1]

    def needs_image(self, document_id: str, page: int) -> bool:
        """The image rule of document_text for one page, cached."""
        key = (document_id, page)
        if key not in self._image_cache:
            text = self.page_text(document_id, page)
            try:
                self._image_cache[key] = document_text.needs_image(
                    self.page_object(document_id, page), text)
            except Exception:  # noqa: BLE001 - a page that fails needs its image
                self._image_cache[key] = True
        return self._image_cache[key]

    def page_text(self, document_id: str, page: int) -> str | None:
        """Machine-readable text for one manifest-bound page, cached locally."""
        if document_id not in self._entries:
            raise SectionSessionError("Unknown questionnaire document id")
        if not isinstance(page, int) or isinstance(page, bool) or page < 1:
            raise SectionSessionError("A questionnaire page must be a positive integer")
        key = (document_id, page)
        if key in self._page_text_cache:
            return self._page_text_cache[key]
        # CHANGED (2026-11-12, document search): the saved page texts first.
        self._load_index(document_id)
        if key in self._page_text_cache:
            return self._page_text_cache[key]
        reader = self._reader(document_id)
        if page > len(reader.pages):
            raise SectionSessionError(
                f"Requested questionnaire page is outside 1-{len(reader.pages)}"
            )
        self.extractions += 1
        try:
            extracted = reader.pages[page - 1].extract_text() or None
        except Exception:  # noqa: BLE001 - a page that fails has no text
            extracted = None
        self._page_text_cache[key] = extracted
        return extracted

    def _index_trouble(self, document_id: str) -> None:
        # One line for one document in a session: a damaged record in a
        # folder that code cannot write fails at the load and at the save.
        if self.notice is None or document_id in self._index_told:
            return
        self._index_told.add(document_id)
        try:
            self.notice(SEARCH_INDEX_FALLBACK.format(
                file=self.name(document_id)))
        except Exception:  # noqa: BLE001 - the line is only a display
            pass

    def _load_index(self, document_id: str) -> None:
        """Load the saved page texts of one PDF, one time in a session
        (Added 2026-11-12, document search). A record that is damaged gives
        one line, and the pages are then extracted as before."""
        if self._text_folder is None or document_id in self._index_state:
            return
        self._index_state[document_id] = "none"
        texts, problem = page_text_index.load(
            self._text_folder, self._sha256[document_id],
            self._page_counts[document_id])
        if texts is None:
            if problem == page_text_index.DAMAGED:
                self._index_trouble(document_id)
            return
        for number, text in enumerate(texts, 1):
            self._page_text_cache.setdefault((document_id, number),
                                             text or None)
        self._index_state[document_id] = "saved"

    def _save_index(self, document_id: str) -> None:
        """Save the page texts of one PDF when the session holds the text
        of every page and no record is saved yet (Added 2026-11-12,
        document search). A write that fails gives one line."""
        if self._text_folder is None \
                or self._index_state.get(document_id) in ("saved", "failed"):
            return
        keys = [(document_id, number) for number in range(
            1, self._page_counts[document_id] + 1)]
        if any(key not in self._page_text_cache for key in keys):
            return
        if page_text_index.save(self._text_folder, self._sha256[document_id],
                                [self._page_text_cache[key] for key in keys]):
            self._index_state[document_id] = "saved"
        else:
            self._index_state[document_id] = "failed"
            self._index_trouble(document_id)

    def search(self, query: str | None,
               document_ids: Sequence[str] | None = None,
               max_results: int = 12, *,
               progress: Callable[[str, int, int], None] | None = None,
               pattern: str | None = None) -> dict[str, Any]:
        """Search PDF text layers on demand; no search runs automatically.

        CHANGED (2026-10-02, document access): the search reads each page
        through page_text, so a session extracts each page once.
        ``progress(document_id, page, pages)`` hears each page that a search
        extracts. The query and the text are folded (document_text.fold:
        NFKC, casefold, one space). When no page holds every word, a second
        pass compares the forms without spaces (fold_tight), and each of its
        hits has "match": "without spaces". The snippet is the page text
        around the match, or the first 480 characters when the match has no
        place in that text. ``image_pages`` counts the searched pages that
        need their image (document_text.needs_image).

        CHANGED (2026-11-12, document search). Owner, 2026-11-12: "Maybe it
        should habe the better search tool you said and a search result with
        line context".
        * The page texts come from the saved index when one exists, and the
          first search of a document saves them (page_text_index).
        * A search reads every page of the selected documents. The hits
          are the pages that hold every word, in page order. With none, the
          pass without spaces runs. With none again, the hits are the pages
          that hold some of the words, the most words first and then in
          page order. Each such hit has "match": "partial" and its
          ``words``.
        * ``pattern`` is a regular expression (search_pattern). It is
          matched with no case on each line of a page and on the folded
          line. With a pattern, only a page with a matching line is a hit,
          and the words of the query order those pages. A call needs a
          query, a pattern, or both.
        * Each hit has ``matched_lines`` (the line numbers of at most
          SEARCH_PAGE_MATCHES matched lines) and ``lines``: those lines with
          FILE_SEARCH_AROUND lines before and after each (_context_lines).
          ``more_matches`` counts the matched lines that are not shown.
        * ``truncated`` is true when hits are left out: more hits than
          ``max_results``, or the snippets and lines of the hits passed
          FILE_PART_CHARS characters."""
        if query is not None and not isinstance(query, str):
            raise SectionSessionError(SEARCH_NEEDS_TEXT)
        has_query = bool(query and query.strip())
        if not has_query and pattern is None:
            raise SectionSessionError(SEARCH_NEEDS_TEXT)
        if has_query and len(query) > MAX_QUERY_CHARS:
            raise SectionSessionError("The questionnaire search text is too long")
        if not isinstance(max_results, int) or isinstance(max_results, bool) \
                or not 1 <= max_results <= MAX_SEARCH_RESULTS:
            raise SectionSessionError(
                f"max_results must be between 1 and {MAX_SEARCH_RESULTS}"
            )
        selected = list(document_ids) if document_ids is not None \
            else list(self.document_ids)
        if not selected or any(item not in self._entries for item in selected):
            raise SectionSessionError("A questionnaire search named an unknown document id")
        regex = search_pattern(pattern) if pattern is not None else None
        terms = [term for term in document_text.fold(query).split(" ")
                 if term] if has_query else []
        tight = document_text.fold_tight(query) if has_query else ""

        def snippet(text: str) -> str:
            normalized = " ".join(text.split())
            low = normalized.casefold()
            places = [low.find(term) for term in terms if low.find(term) >= 0]
            if not places:
                return normalized[:480]
            first = min(places)
            start = max(first - 160, 0)
            end = min(first + len(query) + 320, len(normalized))
            return normalized[start:end]

        import time  # noqa: PLC0415

        # The text of every page first, and the record of each document.
        # The clock of a pattern starts after that, so a first search with
        # a pattern on a heavy document is not refused for the time that
        # the extraction of its pages takes.
        searched: list[tuple[str, int]] = []
        for document_id in selected:
            total = self.total_pages(document_id)
            self._load_index(document_id)
            for number in range(1, total + 1):
                fresh = (document_id, number) not in self._page_text_cache
                if fresh and progress is not None:
                    progress(document_id, number, total)
                self.page_text(document_id, number)
                searched.append((document_id, number))
            self._save_index(document_id)
        deadline = time.monotonic() + SEARCH_PATTERN_SECONDS
        # One row for each page that can be a hit: the document, the page,
        # its text, the words it holds and the lines that the pattern found.
        rows: list[tuple[str, int, str, list[str], Any]] = []
        for document_id, number in searched:
            text = self.page_text(document_id, number) or ""
            found = None
            if regex is not None:
                found = _pattern_lines(_page_lines(text), regex, deadline)
                if not found:
                    continue
            folded = document_text.fold(text)
            rows.append((document_id, number, text,
                         [term for term in terms if term in folded], found))

        mark: dict[str, Any] = {}
        chosen = [row for row in rows if len(row[3]) == len(terms)] \
            if terms or regex is not None else []
        if not chosen and tight:
            chosen = [row for row in rows
                      if tight in document_text.fold_tight(row[2])]
            mark = {"match": WITHOUT_SPACES} if chosen else {}
        if not chosen:
            # sorted() keeps the page order of the rows with the same count.
            chosen = sorted((row for row in rows if row[3] or regex is not None),
                            key=lambda row: -len(row[3]))
            mark = {"match": PARTIAL_MATCH}
        results: list[dict[str, Any]] = []
        truncated = len(chosen) > max_results
        size = 0
        for document_id, number, text, held, found in chosen[:max_results]:
            hit: dict[str, Any] = {"document_id": document_id, "page": number,
                                   **mark}
            if has_query:
                hit["snippet"] = snippet(text)
            if mark.get("match") == PARTIAL_MATCH:
                hit["words"] = held
            lines = _page_lines(text)
            if found is None and mark.get("match") != WITHOUT_SPACES:
                shown, count = _word_lines(lines, held)
            else:
                if found is None:
                    found = _tight_lines(lines, tight)
                shown, count = found[:SEARCH_PAGE_MATCHES], len(found)
            matched = dict(shown)
            hit["matched_lines"] = sorted(lines[index][0] for index in matched)
            if count > len(matched):
                hit["more_matches"] = count - len(matched)
            if matched:
                hit["lines"] = _context_lines(lines, matched)
            cost = len(hit.get("snippet", "")) + len(hit.get("lines", ""))
            if results and size + cost > FILE_PART_CHARS:
                truncated = True
                break
            results.append(hit)
            size += cost
        image_pages = sum(1 for document_id, number in searched
                          if self.needs_image(document_id, number))
        reply = {"query": query, "pages_scanned": len(searched),
                 "truncated": truncated, "results": results,
                 "image_pages": image_pages}
        if pattern is not None:
            reply["pattern"] = pattern
        return reply

    def read_pages(self, document_id: str, pages: Sequence[int]) -> ToolResult:
        """Return page text and attach a PDF of exactly ``pages`` in order."""
        if document_id not in self._entries:
            raise SectionSessionError("Unknown questionnaire document id")
        if (not isinstance(pages, Sequence) or isinstance(pages, (str, bytes))
                or not pages or len(pages) > MAX_PAGES_PER_READ
                or any(not isinstance(page, int) or isinstance(page, bool)
                       or page < 1 for page in pages)
                or len(set(pages)) != len(pages)):
            raise SectionSessionError(
                f"pages must be 1-{MAX_PAGES_PER_READ} distinct positive page numbers"
            )
        reader = self._reader(document_id)
        total = len(reader.pages)
        if any(page > total for page in pages):
            raise SectionSessionError(
                f"Requested questionnaire page is outside 1-{total}"
            )
        from pypdf import PdfWriter  # noqa: PLC0415

        writer = PdfWriter()
        text_pages: list[dict[str, Any]] = []
        for number in pages:
            source_page = reader.pages[number - 1]
            writer.add_page(source_page)
            text_pages.append({"page": number,
                               "text": source_page.extract_text() or None})
        buffer = io.BytesIO()
        writer.write(buffer)
        filename = f"{document_id}-pages-{'-'.join(map(str, pages))}.pdf"
        payload = {
            "document_id": document_id,
            "pages": list(pages),
            "total_pages": total,
            "text_pages": text_pages,
            "attachment": filename,
        }
        return ToolResult(_canonical_json(payload),
                          [self._attachment(filename, buffer.getvalue())])


FILE_TOOL = "read_questionnaire_file"
# CHANGED (2026-10-01, B4a items 9 to 11): the search, the parts and the read
# budget of the file tool. Owner's items (SPEC.md): "read_questionnaire_file
# takes an optional search text and returns only the matching rows, with a
# few rows around them." "A second read of the same file and the same part
# returns 'already read in request N'. A different sheet, or the next part of
# a file that the 20,000-character limit cut, stays allowed." "A soft read
# budget per session for whole-file reads only, never for searches." On THA
# the lstatus specialist made 35 read_questionnaire_file calls, and one
# request grew from about 25,000 to 195,000 input tokens.
# The size of one part: the cap of survey_tools.MAX_TEXT_CHARS (a test keeps
# the two equal).
FILE_PART_CHARS = 20_000
# The rows before and after a match of a search.
FILE_SEARCH_AROUND = 3
# The matches that one search shows (the default of search_questionnaire).
FILE_SEARCH_MATCHES = 12
FILE_READ_BUDGET_CHARS = session_limits.FILE_READ_BUDGET_CHARS
WORKBOOK_EXTENSIONS = frozenset({".xlsx", ".xlsm", ".xls"})
# CHANGED (2026-10-02, document access): the "already read" texts say what
# to do next. PLAN.md: "already read in request N. Search the file to see
# those rows again."
FILE_ALREADY_READ = ("already read in request {request}. Search the file to "
                     "see those rows again.")
FILE_ALREADY_READ_CALL = ("already read in an earlier call. Search the file "
                          "to see those rows again.")
FILE_BUDGET_REFUSAL = (
    "The whole-file reads of this session reached {budget:,} characters. "
    "Search the file for the variable name or the question id.")
FILE_UNKNOWN_SHEET = "This file has no sheet with that name. Its sheets are: {names}."
FILE_NOT_A_WORKBOOK = "This file has no sheets. Leave out sheet."
FILE_NO_PART = "Part {part} does not exist: the text has {parts}."
FILE_NEXT = ("Part {part} of {parts}. Ask for part {following} to read "
             "further, or search the file.")
FILE_SEARCH_MORE = "More rows match. Search with more words, or name a sheet."
# CHANGED (2026-10-02, document access): the page form "once" (section 3.3
# of the spec). "both" is the reply of before: the text and a PDF of the
# pages. The label fill keeps it.
PAGE_FORMS = ("both", "once")
PAGE_ALREADY_READ = ("already read in request {request}. Search the document "
                     "to see that text again.")
PAGE_ALREADY_READ_CALL = ("already read in an earlier call. Search the "
                          "document to see that text again.")
PAGE_BUDGET_REFUSAL = ("The reads of this session reached {budget:,} "
                       "characters. Search the document for a question id or "
                       "a short term.")
# The live line while a search extracts pages (owner addition, 2026-10-02).
SEARCH_LIVE = "searching {file} · page {page} of {pages}"
SEARCH_LIVE_SECONDS = 1.0
WITHOUT_SPACES = "without spaces"
# Added (2026-11-12, document search): the line when the saved page texts of
# a PDF do not load or do not save. The search then extracts the pages.
SEARCH_INDEX_FALLBACK = ("the saved page text of {file} is not usable · "
                         "the search reads the pages")


@dataclass(frozen=True)
class FileRead:
    """One call of the file tool (Added 2026-10-01, B4a items 9 to 11).

    ``reply`` is the JSON text for the model. ``key`` names what the call
    read: a search, or one part of a file or of a sheet. ``fresh`` is False
    for a refusal and for a part that the session already read."""

    reply: str
    key: tuple[Any, ...]
    fresh: bool


@dataclass(frozen=True)
class PageRead:
    """One call of read_questionnaire_pages (Added 2026-10-02, document
    access). ``fresh`` is True when the call read a page that the chain had
    not read in that form."""

    reply: Any
    fresh: bool


def _file_citation(document_id: str) -> str:
    return (f"Cite this file as document_id {document_id!r}, page 1. "
            "When the text shows a sheet name, write the evidence "
            f"reference as {document_id}:<sheet name>.")


def _file_refusal(reason: str) -> str:
    return _canonical_json({"status": "refused", "reason": reason})


def split_parts(rows: Sequence[Any], sheet: str | None
                ) -> tuple[list[str], dict[int, int]]:
    """The text of one sheet, or of the whole file, in parts of whole rows of
    at most FILE_PART_CHARS characters, and the part number of each row (by
    its index in ``rows``). A single row longer than a part is cut to fit.

    Added (2026-10-02, document access): the provider and the facts of
    document_access use this one rule, so they agree on a part."""
    found: list[str] = []
    where: dict[int, int] = {}
    current: list[str] = []
    size = 0
    for index, row in enumerate(rows):
        if sheet is not None and row.sheet != sheet:
            continue
        line = row.line()[:FILE_PART_CHARS]
        cost = len(line) + (1 if current else 0)
        if current and size + cost > FILE_PART_CHARS:
            found.append("\n".join(current))
            current, size, cost = [], 0, len(line)
        current.append(line)
        size += cost
        where[index] = len(found) + 1
    if current:
        found.append("\n".join(current))
    return found, where


class QuestionnaireToolProvider:
    """Expose one manifest-bound questionnaire capability to any agent.

    The provider owns the common tool definitions and dispatch boundary so a
    specialist cannot accidentally receive a broader path-based interface.
    Empty manifests deliberately produce no tools or attachments.

    The PDFs are attached and searchable. A listed file that is not a PDF
    (a sheet, a Word file or a text file) is read through
    ``read_questionnaire_file``, which gets the rows of the file from
    survey_tools.document_rows.

    CHANGED (2026-10-01, B4a items 9 to 11): the file tool searches the rows
    of a file, or reads one part of at most FILE_PART_CHARS characters of
    whole rows. Each session makes its provider once, so the ledger of the
    parts read and the count of the whole-file reads belong to one session.

    CHANGED (2026-10-02, document access): ``page_form`` "once" (every
    harmonization session) sends a page with good text as text only, and a
    page that needs its image (document_text.needs_image) as text and image;
    ``image`` true sends the page as an image. A page read adds its text, and
    PAGE_IMAGE_CHARS for each page sent as an image, to the read budget of
    the file tool, and a repeated page in the same form is refused.
    ``offered`` names the PDFs that the PDF tools reach (None: every PDF),
    and ``attached`` the PDFs that full_attachments gives (None: every PDF).
    The provider also keeps what the chain saw (the pages read, the text
    shown from each file) for the check of a cited item, and the counts of
    the ``reads`` summary. A DDI .xml is read with questionnaire_log.ddi_rows.

    CHANGED (2026-11-12, document search): ``text_folder`` is the folder of
    the saved page texts (page_text_index); None saves and loads nothing. A
    page whose lines a search showed counts as a page that the chain saw.
    """

    TOOL_NAMES = frozenset({"search_questionnaire", "read_questionnaire_pages",
                            FILE_TOOL})

    def __init__(
        self,
        shared_payload: Mapping[str, Any],
        questionnaire_paths: Mapping[str, Path | str],
        *,
        page_form: str = "both",
        offered: Iterable[str] | None = None,
        attached: Iterable[str] | None = None,
        block_maps: Mapping[str, Any] | None = None,
        map_folder: Path | None = None,
        text_folder: Path | str | None = None,
    ) -> None:
        if page_form not in PAGE_FORMS:
            raise SectionSessionError("The page form must be both or once")
        self.page_form = page_form
        self.block_maps = dict(block_maps or {})
        self.map_folder = map_folder
        self._block_reads: set[tuple[str, str, int]] = set()
        self.manifest = _manifest_documents(shared_payload)
        self.file_manifest = _manifest_files(shared_payload)
        file_ids = {str(item.get("id")) for item in self.file_manifest}
        self.library = QuestionnaireLibrary(
            self.manifest,
            {key: value for key, value in questionnaire_paths.items()
             if key not in file_ids},
            text_folder=text_folder,
        )
        self.library.notice = self._tell_progress
        self.offered = None if offered is None else tuple(sorted(
            str(item) for item in offered))
        if self.block_maps:
            # Whole-page tools remain available, including attached files.
            self.offered = None
        if self.offered is not None and any(
                item not in self.library.document_ids for item in self.offered):
            raise SectionSessionError("An offered questionnaire is not listed")
        self.attached = None if attached is None else frozenset(
            str(item) for item in attached)
        self._files: dict[str, Path] = {}
        self._rows: dict[str, Any] = {}
        self._parts: dict[tuple[str, str | None], list[str]] = {}
        self._row_parts: dict[tuple[str, str | None], dict[int, int]] = {}
        # The read key of each part read, with the request of its first read.
        self._reads: dict[tuple[Any, ...], int | None] = {}
        # The characters of the whole-file parts that this session read.
        self.whole_read_chars = 0
        # CHANGED (2026-10-02, document access): the pages read in each form,
        # with the request of the read; the pages that the chain saw; the
        # text that the chain was shown from each file; the counts of the
        # reads summary; and the live line of a search.
        self._page_reads: dict[tuple[str, int, str], int | None] = {}
        self.pages_seen: set[tuple[str, int]] = set()
        self._shown: dict[str, list[str]] = {}
        # CHANGED (2026-10-03, hotfix): the folded text that the chain was
        # shown from each file, with the count of the texts it holds, and
        # the whole text of each file. Before, the check of a cited row
        # folded all the shown text again for each cited item, and the log
        # built the whole text of a file again for each item. Owner,
        # 2026-10-03: "its been checking the find result for 10 minutes
        # now.. whsts goin gon".
        self._shown_folded: dict[str, tuple[int, str]] = {}
        self._file_texts: dict[str, str] = {}
        self.pages_read = 0
        self.pages_read_as_image = 0
        self.empty_searches = 0
        self.progress: Callable[[str], None] | None = None
        self._progress_at = 0.0
        for entry in self.file_manifest:
            document_id = entry.get("id")
            if (not isinstance(document_id, str)
                    or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}",
                                        document_id)
                    or ".." in document_id
                    or document_id in self._files
                    or document_id in self.library.document_ids):
                raise SectionSessionError(
                    "A questionnaire file entry has no unique id"
                )
            if document_id not in questionnaire_paths:
                raise SectionSessionError(
                    f"No allowlisted file was supplied for questionnaire {document_id!r}"
                )
            path = Path(questionnaire_paths[document_id]).resolve()
            try:
                data = path.read_bytes()
            except OSError as error:
                raise SectionSessionError(
                    f"Questionnaire {document_id!r} could not be read "
                    f"({type(error).__name__})"
                ) from None
            if (entry.get("sha256") != hashlib.sha256(data).hexdigest()
                    or entry.get("size") != len(data)):
                raise SectionSessionError(
                    f"Questionnaire {document_id!r} does not match its manifest"
                )
            self._files[document_id] = path

    @property
    def document_ids(self) -> tuple[str, ...]:
        return self.library.document_ids

    @property
    def tool_document_ids(self) -> tuple[str, ...]:
        """The PDFs that search_questionnaire and read_questionnaire_pages
        reach."""
        return self.offered if self.offered is not None else self.document_ids

    @property
    def file_ids(self) -> tuple[str, ...]:
        return tuple(sorted(self._files))

    def tool_schemas(self) -> list[dict[str, Any]]:
        schemas = _questionnaire_tool_schemas(
            self.tool_document_ids, image=self.page_form == "once")
        if self._files:
            schemas.append(_file_tool_schema(self.file_ids))
        if self.block_maps:
            # CHANGED (2026-10-17, codebook map): the maps of codebooks give
            # the codebook words and their document ids. A question map
            # keeps the schema of before.
            module = self._blocks_module()
            if all(module.is_codebook(held) for held in self.block_maps.values()):
                schemas.append(module.tool_schema(
                    codebook=True, document_ids=list(self.block_maps)))
            else:
                schemas.append(module.tool_schema())
        return schemas

    def full_attachments(self) -> list[dict[str, str]]:
        return self.library.full_attachments(self.attached)

    def handles(self, name: str) -> bool:
        if name == "read_blocks":
            return bool(self.block_maps)
        if name == FILE_TOOL:
            return bool(self._files)
        return name in self.TOOL_NAMES and bool(self.tool_document_ids)

    def is_pdf(self, document_id: str) -> bool:
        return document_id in self.library.document_ids

    def rows(self, document_id: str) -> Any:
        """The rows of one listed non-PDF file (survey_tools.DocumentRows),
        read once and cached. A DDI codebook gives one row per variable."""
        if not isinstance(document_id, str) or document_id not in self._files:
            raise SectionSessionError("Unknown questionnaire file id")
        if document_id not in self._rows:
            path = self._files[document_id]
            if path.suffix.lower() == ".xml":
                import questionnaire_log  # noqa: PLC0415

                self._rows[document_id] = questionnaire_log.ddi_rows(path)
            else:
                import survey_tools  # noqa: PLC0415

                self._rows[document_id] = survey_tools.document_rows(path)
        return self._rows[document_id]

    def file_text(self, document_id: str) -> str:
        """The whole text of one listed non-PDF file: one line per row, with
        no cap. A file that does not read gives the reason.

        CHANGED (2026-10-03, hotfix): the text is built once per session."""
        if document_id not in self._file_texts:
            found = self.rows(document_id)
            self._file_texts[document_id] = (
                found.problem if found.problem is not None
                else "\n".join(row.line() for row in found.rows))
        return self._file_texts[document_id]

    def page_text(self, document_id: str, page: int) -> str | None:
        """Page text of a PDF, or the whole text of a file (its page 1)."""
        if document_id in self._files:
            if page != 1:
                raise SectionSessionError(
                    "A questionnaire file is cited as page 1"
                )
            return self.file_text(document_id)
        return self.library.page_text(document_id, page)

    def sheet_names(self) -> dict[str, tuple[str, ...]]:
        """The sheets of each listed workbook, in order. A workbook that
        does not read has none."""
        return {
            document_id: tuple(dict.fromkeys(
                row.sheet for row in self.rows(document_id).rows
                if row.sheet is not None))
            for document_id, path in sorted(self._files.items())
            if path.suffix.lower() in WORKBOOK_EXTENSIONS
        }

    def parts(self, document_id: str, sheet: str | None) -> list[str]:
        """The text of one sheet, or of the whole file, in parts of whole
        rows of at most FILE_PART_CHARS characters (split_parts)."""
        key = (document_id, sheet)
        if key not in self._parts:
            found, where = split_parts(self.rows(document_id).rows, sheet)
            self._parts[key] = found
            self._row_parts[key] = where
        return self._parts[key]

    def _part_of(self, document_id: str, sheet: str | None, index: int) -> int:
        """The part number of one row (its index in the rows of the file)."""
        self.parts(document_id, sheet)
        return self._row_parts[(document_id, sheet)].get(index, 1)

    def _show(self, document_id: str, text: str) -> None:
        """Keep the text that the chain was shown from a file."""
        if text:
            self._shown.setdefault(document_id, []).append(text)

    def seen_in_file(self, document_id: str, value: Any) -> bool:
        """True when ``value`` (folded, with no spaces) is in the text that
        this chain was shown from the file by a part read or a search.

        CHANGED (2026-10-03, hotfix): the shown text is folded once, and
        again only after a new text was shown (_shown_folded)."""
        needle = document_text.fold_tight(value)
        if not needle:
            return False
        shown = self._shown.get(document_id, [])
        held = self._shown_folded.get(document_id)
        if held is None or held[0] != len(shown):
            held = (len(shown), document_text.fold_tight("\n".join(shown)))
            self._shown_folded[document_id] = held
        return needle in held[1]

    def forget_reads(self) -> None:
        """Clear the ledgers of the parts and the pages read, the text shown
        and the seen pages, and set the read count to 0. A lost conversation
        took those reads with it (Added 2026-10-02, document access)."""
        self._reads.clear()
        self._page_reads.clear()
        self._block_reads.clear()
        self._shown.clear()
        self._shown_folded.clear()
        self.pages_seen.clear()
        self.whole_read_chars = 0

    def reads_summary(self, attached_pages: int) -> dict[str, int]:
        """The value-free ``reads`` summary of a find or an extract."""
        return {"attached_pages": int(attached_pages),
                "pages_read": self.pages_read,
                "pages_read_as_image": self.pages_read_as_image,
                "empty_searches": self.empty_searches}

    def file_read(self, arguments: Mapping[str, Any], *,
                  request: int | None = None) -> FileRead:
        """One call of the file tool: a search, or one part of the text.

        A search is always allowed and never counts toward the read budget.
        A part is read once per session: a second read of the same file,
        sheet and part returns "already read in request N" with no text.
        A whole-file read starts only while the session has read fewer than
        FILE_READ_BUDGET_CHARS characters of whole-file text."""
        if not isinstance(arguments, Mapping):
            raise SectionSessionError("Unknown questionnaire file id")
        document_id = arguments.get("document_id")
        found = self.rows(document_id)
        sheet = arguments.get("sheet")
        search = arguments.get("search")
        if found.problem is not None:
            return FileRead(_canonical_json({
                "document_id": document_id, "status": "unreadable",
                "reason": found.problem}), (document_id, None, 1), True)
        if sheet is not None:
            if not isinstance(sheet, str) or not sheet:
                raise SectionSessionError("A sheet must be a sheet name")
            refused = (document_id, sheet, None)
            if self._files[document_id].suffix.lower() not in WORKBOOK_EXTENSIONS:
                return FileRead(_file_refusal(FILE_NOT_A_WORKBOOK), refused,
                                False)
            names = self.sheet_names()[document_id]
            if sheet not in names:
                return FileRead(_file_refusal(FILE_UNKNOWN_SHEET.format(
                    names=", ".join(names))), refused, False)
        if search is not None:
            return self._search(document_id, sheet, search)
        part = arguments.get("part", 1)
        if part is None:
            part = 1
        if isinstance(part, bool) or not isinstance(part, int) or part < 1:
            raise SectionSessionError("A part must be a whole number of 1 or more")
        parts = self.parts(document_id, sheet)
        if part > len(parts):
            count = f"{len(parts)} part" + ("" if len(parts) == 1 else "s")
            return FileRead(_file_refusal(FILE_NO_PART.format(
                part=part, parts=count)), (document_id, sheet, part), False)
        key = (document_id, sheet, part)
        if key in self._reads:
            first = self._reads[key]
            reason = (FILE_ALREADY_READ_CALL if first is None
                      else FILE_ALREADY_READ.format(request=first))
            return FileRead(_canonical_json({
                "status": "already_read", "document_id": document_id,
                "sheet": sheet, "part": part, "reason": reason}), key, False)
        if self.whole_read_chars >= FILE_READ_BUDGET_CHARS:
            return FileRead(_file_refusal(FILE_BUDGET_REFUSAL.format(
                budget=FILE_READ_BUDGET_CHARS)), key, False)
        text = parts[part - 1]
        self._reads[key] = request
        self.whole_read_chars += len(text)
        self._show(document_id, text)
        reply: dict[str, Any] = {
            "document_id": document_id, "sheet": sheet, "part": part,
            "parts": len(parts), "citation": _file_citation(document_id),
            "text": text,
        }
        if self._files[document_id].suffix.lower() in WORKBOOK_EXTENSIONS:
            reply["sheets"] = list(self.sheet_names()[document_id])
        if part < len(parts):
            reply["next"] = FILE_NEXT.format(part=part, parts=len(parts),
                                             following=part + 1)
        return FileRead(_canonical_json(reply), key, True)

    def _search(self, document_id: str, sheet: str | None,
                search: Any) -> FileRead:
        """The rows of one file or sheet that hold every word of the search,
        each with FILE_SEARCH_AROUND rows before and after it inside its
        sheet, for at most FILE_SEARCH_MATCHES matches and FILE_PART_CHARS
        characters.

        CHANGED (2026-10-02, document access): the words and the rows are
        folded (document_text.fold). When no row holds every word, a second
        pass compares the forms without spaces, and the reply says "match":
        "without spaces". ``matches_in`` names the sheet and the part of
        each shown match, so a read of that part shows the rows around it."""
        if not isinstance(search, str) or not search.strip():
            raise SectionSessionError("A questionnaire search needs text")
        if len(search) > MAX_QUERY_CHARS:
            raise SectionSessionError("The questionnaire search text is too long")
        terms = [term for term in document_text.fold(search).split(" ")
                 if term]
        every = self.rows(document_id).rows
        places = [index for index, row in enumerate(every)
                  if sheet is None or row.sheet == sheet]
        scope = [every[index] for index in places]
        matches = [index for index, row in enumerate(scope)
                   if all(term in document_text.fold(row.text)
                          for term in terms)]
        tight = document_text.fold_tight(search)
        second = False
        if not matches and tight:
            matches = [index for index, row in enumerate(scope)
                       if tight in document_text.fold_tight(row.text)]
            second = bool(matches)
        windows: list[list[int]] = []
        for index in matches[:FILE_SEARCH_MATCHES]:
            low = high = index
            while (low > 0 and index - low < FILE_SEARCH_AROUND
                   and scope[low - 1].sheet == scope[index].sheet):
                low -= 1
            while (high < len(scope) - 1 and high - index < FILE_SEARCH_AROUND
                   and scope[high + 1].sheet == scope[index].sheet):
                high += 1
            if windows and low <= windows[-1][1] + 1:
                windows[-1][1] = max(windows[-1][1], high)
            else:
                windows.append([low, high])
        lines: list[str] = []
        size = 0
        shown_rows: set[int] = set()
        full = False
        for low, high in windows:
            for index in range(low, high + 1):
                line = scope[index].line()
                # A line "..." separates two windows. Each line after the
                # first costs its line break too.
                extra = ["..."] if lines and index == low else []
                cost = sum(len(item) for item in [*extra, line]) \
                    + len(extra) + (1 if lines else 0)
                if size + cost > FILE_PART_CHARS:
                    if lines:
                        full = True
                        break
                    line = line[:FILE_PART_CHARS]
                    cost = len(line)
                lines += [*extra, line]
                size += cost
                shown_rows.add(index)
            if full:
                break
        # A match counts as shown when it is one of the first
        # FILE_SEARCH_MATCHES and its row is in the text. A row around it can
        # match too; it shows as a row around a match.
        shown_matches = [index for index in matches[:FILE_SEARCH_MATCHES]
                         if index in shown_rows]
        workbook = self._files[document_id].suffix.lower() in WORKBOOK_EXTENSIONS
        matches_in = []
        for index in shown_matches:
            row = scope[index]
            part_sheet = row.sheet if workbook else None
            matches_in.append({"sheet": row.sheet, "part": self._part_of(
                document_id, part_sheet, places[index])})
        text = "\n".join(lines)
        self._show(document_id, text)
        if not matches:
            self.empty_searches += 1
        reply: dict[str, Any] = {
            "document_id": document_id, "sheet": sheet, "search": search,
            "matches": len(matches), "shown": len(shown_matches),
            "matches_in": matches_in,
            "citation": _file_citation(document_id),
            "text": text,
        }
        if second:
            reply["match"] = WITHOUT_SPACES
        if len(shown_matches) < len(matches):
            reply["note"] = FILE_SEARCH_MORE
        key = ("search", document_id, sheet, " ".join(terms))
        return FileRead(_canonical_json(reply), key, True)

    def _search_progress(self, document_id: str, page: int, pages: int) -> None:
        """The live line while a search extracts pages: the first page of a
        document, then at most once every SEARCH_LIVE_SECONDS."""
        if self.progress is None:
            return
        import time  # noqa: PLC0415

        now = time.monotonic()
        if page != 1 and now - self._progress_at < SEARCH_LIVE_SECONDS:
            return
        self._progress_at = now
        try:
            self.progress(SEARCH_LIVE.format(
                file=self.library.name(document_id), page=page, pages=pages))
        except Exception:  # noqa: BLE001 - the live line is only a display
            pass

    def _tell_progress(self, text: str) -> None:
        """One line for the live line of the session, when it has one."""
        if self.progress is None:
            return
        try:
            self.progress(text)
        except Exception:  # noqa: BLE001 - the live line is only a display
            pass

    def search(self, arguments: Mapping[str, Any]) -> dict[str, Any]:
        """One call of search_questionnaire over the offered PDFs.

        CHANGED (2026-11-12, document search): the optional ``pattern``. A
        pattern that code refuses gives {"status": "refused", "reason"}
        with no hit, and it does not count as an empty search. A page whose
        lines the reply shows counts as seen (pages_seen), so an agent can
        cite it with no page read. The check of a quote still reads the
        text of the page."""
        if not isinstance(arguments, Mapping):
            raise SectionSessionError(SEARCH_NEEDS_TEXT)
        asked = arguments.get("document_ids")
        offered = self.tool_document_ids
        if asked is not None and (not isinstance(asked, list)
                                  or any(item not in offered for item in asked)):
            raise SectionSessionError(
                "A questionnaire search named an unknown document id")
        try:
            result = self.library.search(
                arguments.get("query"),
                list(asked) if asked is not None else list(offered),
                arguments.get("max_results", 12),
                progress=self._search_progress,
                pattern=arguments.get("pattern"))
        except SearchRefused as refusal:
            return {"status": "refused", "reason": str(refusal),
                    "query": arguments.get("query"),
                    "pattern": arguments.get("pattern"), "pages_scanned": 0,
                    "truncated": False, "results": [], "image_pages": 0}
        if not result["results"]:
            self.empty_searches += 1
        for hit in result["results"]:
            if hit.get("lines"):
                self.pages_seen.add((hit["document_id"], hit["page"]))
        return result

    def read_pages(self, arguments: Mapping[str, Any], *,
                   request: int | None = None) -> PageRead:
        """One call of read_questionnaire_pages.

        The form "both" gives the reply of before (QuestionnaireLibrary
        .read_pages). The form "once" gives each asked page as
        {"page", "form", "text"}: "text" for a page with good text,
        "text+image" for a page that needs its image, and "image" (text
        null) when ``image`` is true. One attachment holds the pages sent as
        images, in order; a call with no such page has no attachment. A page
        that this chain already read in the same form is not read again,
        and a page read starts only while the reads of the session are below
        FILE_READ_BUDGET_CHARS."""
        if not isinstance(arguments, Mapping):
            raise SectionSessionError("Unknown questionnaire document id")
        document_id = arguments.get("document_id")
        pages = arguments.get("pages")
        if document_id not in self.tool_document_ids:
            raise SectionSessionError("Unknown questionnaire document id")
        if self.page_form == "both":
            result = self.library.read_pages(document_id, pages)
            for page in pages:
                self.pages_seen.add((document_id, page))
            return PageRead(result, True)
        image = arguments.get("image", False)
        if image is None:
            image = False
        if not isinstance(image, bool):
            raise SectionSessionError("image must be true or false")
        if (not isinstance(pages, Sequence) or isinstance(pages, (str, bytes))
                or not pages or len(pages) > MAX_PAGES_PER_READ
                or any(not isinstance(page, int) or isinstance(page, bool)
                       or page < 1 for page in pages)
                or len(set(pages)) != len(pages)):
            raise SectionSessionError(
                f"pages must be 1-{MAX_PAGES_PER_READ} distinct positive page numbers"
            )
        total = self.library.total_pages(document_id)
        if any(page > total for page in pages):
            raise SectionSessionError(
                f"Requested questionnaire page is outside 1-{total}"
            )
        form = "image" if image else "text"
        entries: list[dict[str, Any]] = []
        as_image: list[int] = []
        refusals: set[str] = set()
        for number in pages:
            key = (document_id, number, form)
            if key in self._page_reads:
                first = self._page_reads[key]
                entries.append({"page": number, "status": "already_read",
                                "reason": (PAGE_ALREADY_READ_CALL if first is None
                                           else PAGE_ALREADY_READ.format(
                                               request=first))})
                refusals.add("already_read")
                continue
            if self.whole_read_chars >= FILE_READ_BUDGET_CHARS:
                entries.append({"page": number, "status": "refused",
                                "reason": PAGE_BUDGET_REFUSAL.format(
                                    budget=FILE_READ_BUDGET_CHARS)})
                refusals.add("refused")
                continue
            text = self.library.page_text(document_id, number)
            if image:
                entry = {"page": number, "form": "image", "text": None}
                cost = session_limits.PAGE_IMAGE_CHARS
            elif self.library.needs_image(document_id, number):
                entry = {"page": number, "form": "text+image", "text": text}
                cost = len(text or "") + session_limits.PAGE_IMAGE_CHARS
            else:
                entry = {"page": number, "form": "text", "text": text}
                cost = len(text or "")
            if entry["form"] != "text":
                as_image.append(number)
                self.pages_read_as_image += 1
            self._page_reads[key] = request
            self.pages_seen.add((document_id, number))
            self.whole_read_chars += cost
            self.pages_read += 1
            entries.append(entry)
        payload: dict[str, Any] = {"document_id": document_id,
                                   "pages": list(pages), "total_pages": total,
                                   "text_pages": entries}
        fresh = any("form" in entry for entry in entries)
        if not fresh:
            payload["status"] = "refused" if "refused" in refusals \
                else "already_read"
        if not as_image:
            return PageRead(_canonical_json(payload), fresh)
        from pypdf import PdfWriter  # noqa: PLC0415

        writer = PdfWriter()
        for number in as_image:
            writer.add_page(self.library.page_object(document_id, number))
        buffer = io.BytesIO()
        writer.write(buffer)
        filename = f"{document_id}-pages-{'-'.join(map(str, as_image))}.pdf"
        payload["attachment"] = filename
        return PageRead(ToolResult(_canonical_json(payload), [
            QuestionnaireLibrary._attachment(filename, buffer.getvalue())]),
            fresh)

    @staticmethod
    def _blocks_module():
        path = str(HERE.parent / "docmap")
        if path not in sys.path:
            sys.path.insert(0, path)
        import docmap_blocks
        return docmap_blocks

    def _read_file_blocks(self, blocks: Any, document_id: str, held: Mapping[str, Any],
                          asked: list[Any]) -> PageRead:
        """The variable blocks of a codebook file that is not a PDF (Added
        2026-10-17, codebook map). A block holds rows of the file, which is
        its page 1; the rows read count toward the read budget of the file
        tool, and the text counts as shown for the check of a cited row. A
        file that does not read gives the file tool."""
        found = self.rows(document_id)
        if found.problem is not None:
            return PageRead("Map unavailable: read the file with "
                            f"{FILE_TOOL}.", False)
        text = blocks.block_lines(found.rows)
        entries: list[dict[str, Any]] = []
        fresh = False
        for name in asked:
            chosen = blocks.select_variables(held.get("blocks", []), [name])
            if not chosen:
                entries.append({"block_id": name, "note": "not in the map"})
            for block in chosen:
                key = (document_id, block["block_id"], 1)
                if key in self._block_reads:
                    entries.append({"block_id": block["block_id"],
                                    "note": "already read; use the file tool if needed"})
                    continue
                if self.whole_read_chars >= FILE_READ_BUDGET_CHARS:
                    entries.append({"block_id": block["block_id"],
                                    "note": PAGE_BUDGET_REFUSAL.format(budget=FILE_READ_BUDGET_CHARS)})
                    continue
                entry = blocks.excerpt(block, 1, text)
                entry["note"] = (f"rows {entry['lines']} of {entry['lines_on_page']}: read "
                                 f"the file with {FILE_TOOL} if the entry looks cut")
                entry["citation"] = _file_citation(document_id)
                entry.pop("page", None)
                self._block_reads.add(key)
                self._show(document_id, entry["text"])
                self.whole_read_chars += len(entry["text"])
                entries.append(entry)
                fresh = True
        return PageRead(_canonical_json(entries), fresh)

    def read_blocks(self, arguments: Mapping[str, Any], *, request: int | None = None) -> PageRead:
        """Read line pointers through the existing page budget and citation path."""
        blocks = self._blocks_module()
        document_id = arguments.get("document_id") if isinstance(arguments, Mapping) else None
        if not isinstance(document_id, str):
            return PageRead("not in the map", False)
        held = self.block_maps.get(document_id)
        asked = arguments.get("block_ids", []) if isinstance(arguments, Mapping) else []
        if not held or not isinstance(asked, list):
            return PageRead("not in the map", False)
        if not blocks.has_blocks(held):
            return PageRead("Map unavailable: read whole pages with read_questionnaire_pages.", False)
        if document_id in self._files:
            return self._read_file_blocks(blocks, document_id, held, asked)
        codebook = blocks.is_codebook(held)
        entries, images = [], []
        fresh = False
        try:
            for name in asked:
                # CHANGED (2026-10-17, codebook map): a codebook finds a
                # variable name in any case, with its repeats.
                chosen = (blocks.select_variables(held.get("blocks", []), [name]) if codebook
                          else blocks.select(held.get("blocks", []), [name]))
                if not chosen:
                    entries.append({"block_id": name, "note": "not in the map"})
                for block in chosen:
                    for number in range(block["page"], block["end_page"] + 1):
                        key = (document_id, block["block_id"], number)
                        if key in self._block_reads:
                            entries.append({"block_id": block["block_id"], "page": number,
                                            "note": "already read; use the whole page if needed"})
                            continue
                        if self.whole_read_chars >= FILE_READ_BUDGET_CHARS:
                            entries.append({"block_id": block["block_id"], "page": number,
                                            "note": PAGE_BUDGET_REFUSAL.format(budget=FILE_READ_BUDGET_CHARS)})
                            continue
                        text = self.library.page_text(document_id, number)
                        entry = blocks.excerpt(block, number, text if blocks.usable_text(text) else None)
                        if not blocks.usable_text(text) or self.library.needs_image(document_id, number):
                            if number not in images:
                                images.append(number)
                                self.pages_read_as_image += 1
                                self.whole_read_chars += session_limits.PAGE_IMAGE_CHARS
                            if not blocks.usable_text(text):
                                note = blocks.save_flag(self.map_folder, held, "scan_page", page=number)
                                if note and self.progress:
                                    self.progress("⚑ " + note["said"])
                        self._block_reads.add(key)
                        self.pages_seen.add((document_id, number))
                        self.pages_read += 1
                        self.whole_read_chars += len(entry["text"])
                        entries.append(entry)
                        fresh = True
            if images:
                from pypdf import PdfWriter
                writer = PdfWriter()
                for number in images:
                    writer.add_page(self.library.page_object(document_id, number))
                buffer = io.BytesIO()
                writer.write(buffer)
                attachment = QuestionnaireLibrary._attachment(f"{document_id}-questions.pdf", buffer.getvalue())
                return PageRead(ToolResult(_canonical_json(entries), [attachment]), fresh)
            return PageRead(_canonical_json(entries), fresh)
        except Exception:
            note = blocks.save_flag(self.map_folder, held, "fallback_pages")
            if note and self.progress:
                self.progress("⚑ " + note["said"])
            # The find retains its normal page tools and no exception reaches it.
            return PageRead("Map unavailable: read whole pages with read_questionnaire_pages.", False)

    def dispatch(
        self, name: str, arguments: Mapping[str, Any], *,
        request: int | None = None,
    ) -> str | ToolResult:
        if name == "read_blocks":
            return self.read_blocks(arguments, request=request).reply
        if name == FILE_TOOL and self._files:
            return self.file_read(arguments, request=request).reply
        if name == "search_questionnaire" and self.tool_document_ids:
            return _canonical_json(self.search(arguments))
        if name == "read_questionnaire_pages" and self.tool_document_ids:
            return self.read_pages(arguments, request=request).reply
        raise SectionSessionError("Unknown questionnaire tool")


class ColumnProfileStore:
    """Read exact assembled-column profiles from the cached payload evidence."""

    def __init__(self, columns: Sequence[Mapping[str, Any]],
                 categorical_profiles: Any = None) -> None:
        self._columns: dict[str, dict[str, Any]] = {}
        for raw in columns:
            row = dict(raw)
            name = row.get("name") or row.get("variable")
            if not isinstance(name, str) or not name or name in self._columns:
                raise SectionSessionError("The assembled column inventory is malformed")
            self._columns[name] = row
        self._categories = self._group_categories(categorical_profiles)

    @staticmethod
    def _group_categories(value: Any) -> dict[str, Any]:
        if value is None:
            return {}
        if isinstance(value, Mapping):
            # The payload builder's versioned artifact has one record per
            # assembled column. Preserve the kind, distinct count and values
            # together; all three help the specialist interpret codes.
            if isinstance(value.get("columns"), list):
                result: dict[str, Any] = {}
                for row in value["columns"]:
                    if not isinstance(row, Mapping):
                        raise SectionSessionError(
                            "The categorical profile cache is malformed"
                        )
                    name = row.get("name") or row.get("variable")
                    if not isinstance(name, str) or not name or name in result:
                        raise SectionSessionError(
                            "The categorical profile cache is malformed"
                        )
                    result[name] = dict(row)
                return result
            for key in ("profiles", "categories", "rows"):
                if isinstance(value.get(key), list):
                    value = value[key]
                    break
            else:
                return {str(key): list(rows) for key, rows in value.items()
                        if isinstance(rows, list)}
        if not isinstance(value, list):
            raise SectionSessionError("The categorical profile cache is malformed")
        result: dict[str, list[Any]] = {}
        for row in value:
            if not isinstance(row, Mapping):
                raise SectionSessionError("The categorical profile cache is malformed")
            name = row.get("name") or row.get("variable")
            if isinstance(name, str) and name:
                result.setdefault(name, []).append(dict(row))
        return result

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(self._columns)

    def observed_labels(self, name: str) -> "source_labels.ObservedLabels | None":
        """The effective label of each observed stored code of one column,
        or None when its categorical row is missing or not enumerated.

        Added (2026-10-01, B4b item 14) for the recode label rule. Labels
        and codes only, never a data row."""
        row = self._categories.get(name)
        return source_labels.observed_labels(row) if isinstance(row, Mapping) \
            else None

    def read(self, names: Sequence[str]) -> dict[str, Any]:
        if (not isinstance(names, Sequence) or isinstance(names, (str, bytes))
                or not names or len(names) > 50
                or len(set(names)) != len(names)):
            raise SectionSessionError("Request 1-50 distinct assembled column names")
        unknown = [name for name in names if name not in self._columns]
        if unknown:
            # CHANGED (2026-10-07, small [s] context): the refusal names the
            # unknown columns (at most 5), because no tool definition lists
            # the column names now. It was "A profile request named an
            # unknown assembled column".
            shown = ", ".join(str(name)[:60] for name in unknown[:5])
            raise SectionSessionError(
                "A profile request named an unknown assembled column: "
                f"{shown}. Use a name of the column list of the first message.")
        return {
            "columns": [self._columns[name] for name in names],
            "categories": {name: self._categories[name] for name in names
                           if name in self._categories},
        }


CROSSTAB_TOOL = "cross_tabulate_columns"
MAX_CROSSTAB_CELLS = 200
_WITHHELD_REASONS = {
    "row_identifier_values_not_enumerated": "it identifies rows",
    "more_than_40_distinct_values": "it has more than 40 distinct values",
    "non_integer_numeric_values_not_enumerated":
        "it holds numbers that are not category codes",
    "free_text_values_not_enumerated": "it holds free text",
}


class CrossTabRefused(SectionSessionError):
    """A cross-tab request names a column that the privacy gate withholds."""


def hidden_row_keys(scope: Any) -> list[str]:
    """The row-key columns that the cross-tab refuses: the row key of the
    payload scope without its period keys.

    Added (2026-10-01, B3, R4). Owner: "Yes" (show the codes of a period key
    to the agent). The household and person-line keys stay hidden."""
    if not isinstance(scope, Mapping):
        return []
    period = {str(name) for name in scope.get("period_keys") or []}
    return [str(name) for name in scope.get("row_key") or [] if str(name) not in period]


# CHANGED (2026-10-07, calculation tool): the name of run_calculation in the
# find, the fill and the card conversation.
CALC_TOOL = "run_calculation"


def calculator_for(source: Any, shared: Mapping[str, Any], *,
                   person: bool = False) -> Any:
    """run_calculation on the confirmed assembled dataset, or None.

    Added (2026-10-07, calculation tool). The owner chose the four mounts,
    the find and the fill among them. ``source`` is a payload
    (payload_builder.PayloadBuild) or a column loader that carries one
    (run_common._column_loader). With no confirmed dataset identity the
    answer is None, and the session has no such tool.

    The code reads assembled.dta only. Before each run the dataset must
    still match the size and the sha256 of the confirmed payload
    (plan_choices.verified_dataset_signature, as run_common._load_columns
    checks it). The row keys of the scope (hidden_row_keys) and the
    identifier columns hold the numbers 1 to N in place of their values,
    the owner's answer to Q5 of the design. The scratch folder is
    <Work>/calc_scratch and the log is calc_log.jsonl in
    <Work>/harmonization-prep, beside assembled.dta's own folder.
    ``person`` is False in a find and a fill: flagged code does not run.

    CHANGED (2026-11-21, flagged code runs): with ``person`` True (the card
    talk and the general agent) the Calculator gets flagged "run". Flagged
    code then runs with no typed yes, and the survey folder is a read root.
    The mask stays, so the guard still refuses a second read of
    assembled.dta and of its local copy. A find and a fill keep "ask" with
    no person, so their flagged code still does not run.
    """
    payload = getattr(source, "payload", source)
    dataset = getattr(payload, "dataset_path", None)
    stat = getattr(payload, "dataset_stat", None)
    revision = getattr(payload, "input_revision", None)
    record = (revision.get("assembled_dataset")
              if isinstance(revision, Mapping) else None)
    if dataset is None or stat is None or not isinstance(record, Mapping):
        return None
    expected_bytes = record.get("size")
    expected_sha256 = record.get("sha256")
    if (isinstance(expected_bytes, bool) or not isinstance(expected_bytes, int)
            or not isinstance(expected_sha256, str)):
        return None
    calc = _calc_module()
    import plan_choices  # noqa: PLC0415
    from survey_paths import survey_folder_of  # noqa: PLC0415

    dataset = Path(dataset)
    # <Work>/harmonization-prep/assembly/assembled.dta
    prep = dataset.parent.parent
    work = prep.parent
    held = {"signature": stat}

    def verify() -> None:
        try:
            held["signature"] = plan_choices.verified_dataset_signature(
                dataset, expected_bytes=expected_bytes,
                expected_sha256=expected_sha256,
                expected_signature=held["signature"])
        except (plan_choices.DatasetChangedDuringRead,
                plan_choices.DatasetContentChanged):
            raise ValueError("it differs from the confirmed assembled "
                             "dataset") from None

    columns = shared.get("columns") if isinstance(shared, Mapping) else None
    identifiers = [str(column.get("variable") or column.get("name"))
                   for column in columns or [] if isinstance(column, Mapping)
                   and column.get("rule_based_type") in _IDENTIFIER_TYPES]
    mask = list(dict.fromkeys(
        [*hidden_row_keys(shared.get("scope")), *identifiers]))
    survey = survey_folder_of(work.parent)
    # CHANGED (2026-10-07, final guard check, B4): the Calculator shares the
    # binding of the run (bind_calculations), so a change in the find turns
    # the tool off for the fill and the card conversations of the run too,
    # and the WARNING shows on the screen of the run.
    return calc.Calculator(survey, scratch=work / calc.SCRATCH_NAME,
                           log_dir=prep, survey_id=survey.name,
                           dataset=dataset, verify=verify, mask=mask,
                           person=person,
                           flagged="run" if person else "ask",
                           binding=calc.run_of(survey))


def _calc_module() -> Any:
    """The module calc of Codes/tools."""
    tools = CODES / "tools"
    if str(tools) not in sys.path:
        # Appended, so no module of Codes/tools takes the place of a
        # module of this folder.
        sys.path.append(str(tools))
    import calc  # noqa: PLC0415 - Codes/tools

    return calc


def bind_calculations(survey: Path | str, binding: Any,
                      warn: Callable[[str], None]) -> Any:
    """Bind the calculation state of one harmonization run to the survey,
    and return it.

    Added (2026-10-07, final guard check, B4). ``binding`` is the binding of
    the run (None at its first agent), so the off state holds for the whole
    run. ``warn(line)`` shows the WARNING line of a change on the screen of
    the agent that runs. calculator_for reads the binding."""
    return _calc_module().bind_run(survey, binding, warn=warn)


class CrossTabulator:
    """Count the rows of each combination of 2 to 4 categorical columns.

    A column is admitted only when the payload's privacy gate enumerated
    its categories (status "enumerated"). Row keys, identifiers, free text
    and columns with many values are refused with one plain reason. The
    answer holds counts, percents and labels, never a row.
    """

    def __init__(self, profiles: ColumnProfileStore,
                 loader: Callable[[], Mapping[str, Sequence[Any]]],
                 row_keys: Sequence[str] = ()) -> None:
        self.profiles = profiles
        self.loader = loader
        self.row_keys = {str(name) for name in row_keys}
        # CHANGED (2026-10-04, temporary variables): the temporary variables
        # of the session, by name (make_variable). They live in this memory
        # only. A new session starts with none.
        self.temporary: dict[str, TemporaryVariable] = {}

    def identity(self, name: Any) -> str:
        """The name of a column, and for a temporary variable also its
        definition, for the progress key of a call (Added 2026-10-04,
        temporary variables). A replaced variable gets a new key."""
        variable = self.temporary.get(str(name))
        return str(name) if variable is None \
            else f"{variable.name}={variable.definition}"

    def _many_values(self, name: str) -> str | None:
        """The one-line hint for a column of numbers with more than 40
        values, or None for another column. A row key, an identifier and a
        text column get no hint.

        Added (2026-10-04, the named groups). Owner, 2026-10-04: "if i
        specify the age groups to tabullate, it can do that"."""
        if name in self.row_keys:
            return None
        profile = self.profiles._categories.get(name)
        record = self.profiles._columns.get(name) or {}
        if record.get("rule_based_type") in _IDENTIFIER_TYPES \
                or str(record.get("rule_based_type", "")).endswith("string") \
                or str(record.get("storage_type", "")).startswith("str"):
            return None
        if isinstance(profile, Mapping):
            if profile.get("withheld_reason") != "more_than_40_distinct_values" \
                    or profile.get("kind") == "string":
                return None
            count = profile.get("distinct_nonmissing")
        else:
            count = None
        if not isinstance(count, int) or isinstance(count, bool):
            count = record.get("distinct_nonmissing")
        if not isinstance(count, int) or isinstance(count, bool):
            return MANY_VALUES.format(name=name, count="more than 40") \
                if isinstance(profile, Mapping) else None
        if count <= 40:
            return None
        return MANY_VALUES.format(name=name, count=f"{count:,}")

    def _category_rows(self, name: str) -> list[Mapping[str, Any]]:
        if name in self.row_keys:
            raise CrossTabRefused(f"{name} is refused: it is a row key.")
        profile = self.profiles._categories.get(name)
        if not isinstance(profile, Mapping):
            raise CrossTabRefused(
                f"{name} is refused: it is not a categorical column.")
        if profile.get("status") != "enumerated":
            reason = _WITHHELD_REASONS.get(
                str(profile.get("withheld_reason")), "its values are withheld")
            raise CrossTabRefused(f"{name} is refused: {reason}.")
        rows = profile.get("values")
        return [row for row in rows if isinstance(row, Mapping)] \
            if isinstance(rows, list) else []

    @staticmethod
    def _code(value: Any) -> Any:
        import checker_layer  # noqa: PLC0415

        if checker_layer.missing(value) or (isinstance(value, str)
                                            and not value.strip()):
            return None
        if isinstance(value, str):
            return value
        try:
            number = float(value)
        except (TypeError, ValueError):
            return str(value)
        return int(number) if number.is_integer() else number

    @staticmethod
    def _number(value: Any) -> Any:
        try:
            return float(str(value).strip())
        except (TypeError, ValueError):
            return value

    def labels(self, name: str) -> dict[Any, str]:
        """The label of each code of one admitted column. The refusal of
        _category_rows comes first.

        CHANGED (2026-10-04, summarize_by): the lines came out of table(),
        so the summary tool reads the codes of its "by" column in the same
        way. No behavior of the cross-tab changes.

        CHANGED (2026-10-04, temporary variables): a temporary variable of
        the session gives its own codes and labels."""
        variable = self.temporary.get(name)
        if variable is not None:
            return dict(variable.labels)
        rows = self._category_rows(name)
        kind = self.profiles._categories[name].get("kind")
        held: dict[Any, str] = {}
        for row in rows:
            # The cache keeps every code as text. A numeric column's
            # data hold numbers, so its codes become numbers here.
            raw = row.get("raw_value")
            code = raw if kind == "string" else self._code(self._number(raw))
            held[code] = str(row.get("effective_value_label")
                             or row.get("value_label") or "")
        return held

    def table(self, names: Any, groupings: Any = None) -> dict[str, Any]:
        """The counts of each combination of 2 to 4 columns.

        CHANGED (2026-10-04, temporary variables and the named groups): a
        column can be a temporary variable of the session. ``groupings``
        maps a column of ``names`` to its bands or groups (plan_grouping),
        so the table shows the groups that the person named. A grouped
        column can have more than 40 values. A column of numbers with more
        than 40 values and no grouping gets the one-line hint MANY_VALUES.
        Owner, 2026-10-04: "if i specify the age groups to tabullate, it
        can do that"."""
        if (not isinstance(names, Sequence) or isinstance(names, (str, bytes))
                or not 2 <= len(names) <= 4 or len(set(names)) != len(names)
                or not all(isinstance(name, str) for name in names)):
            raise CrossTabRefused("Name 2 to 4 different assembled columns.")
        if groupings is None:
            groupings = {}
        if not isinstance(groupings, Mapping) \
                or any(key not in names for key in groupings):
            raise GroupingRefused("Name each grouped column in columns.")
        labels: list[dict[Any, str]] = []
        plans: dict[str, GroupingPlan] = {}
        cells = 1
        for name in names:
            if name in groupings:
                if name in self.temporary:
                    raise GroupingRefused(
                        f"{name} is a temporary variable. Group its source "
                        "column instead.")
                plans[name] = plan_grouping(self, name, groupings[name])
                labels.append({})
                cells *= plans[name].most + 1
                continue
            try:
                held = self.labels(name)
            except CrossTabRefused:
                hint = None if name in self.temporary else self._many_values(name)
                if hint is not None:
                    raise CrossTabRefused(hint) from None
                if _TEMPORARY_NAME.fullmatch(name) \
                        and name not in self.profiles.names:
                    raise CrossTabRefused(
                        f"{name} does not exist in this session. Make it "
                        "with make_variable first.") from None
                raise
            labels.append(held)
            cells *= len(held) + 1
        if cells > MAX_CROSSTAB_CELLS:
            raise CrossTabRefused(
                f"The table could have {cells} cells. The limit is "
                f"{MAX_CROSSTAB_CELLS}. Name fewer columns.")
        columns = self.loader()
        data: list[Sequence[Any]] = []
        # CHANGED (2026-11-20, faster data tools): the code of a value comes
        # from one call for each distinct value, and numpy counts the cells
        # (_cell_counts). The table is the same.
        groups: list[tuple[Any, Callable[[int], Any]]] = []
        shown_groupings: dict[str, Any] = {}
        for index, name in enumerate(names):
            if name in plans:
                variable = build_grouping(self, plans[name], columns[name])
                labels[index] = dict(variable.labels)
                shown_groupings[name] = variable.described()
                data.append(variable.codes)
                groups.append((data_checks.code_groups(
                    variable.codes, data_checks.same_code)[0],
                    variable.codes.__getitem__))
            elif name in self.temporary:
                codes = self.temporary[name].codes
                data.append(codes)
                groups.append((data_checks.code_groups(
                    codes, data_checks.same_code)[0], codes.__getitem__))
            else:
                values = data_checks.row_values(columns[name])
                data.append(values)
                groups.append((data_checks.code_groups(values, self._code)[0],
                               lambda row, values=values: self._code(values[row])))
        total = len(data[0]) if data else 0
        if any(len(column) != total for column in data):
            raise CrossTabRefused("The columns of the table differ in length.")
        result = []
        for key, count in sorted(_cell_counts(groups, total), key=lambda item: [
                (value is None, str(value)) for value in item[0]]):
            result.append({
                "codes": list(key),
                "labels": [
                    "missing" if code is None else held.get(code, "")
                    for code, held in zip(key, labels)
                ],
                "rows": count,
                "percent": round(100.0 * count / total, 1) if total else 0.0,
            })
        answer = {"columns": list(names), "total_rows": total, "cells": result}
        if shown_groupings:
            answer["groupings"] = shown_groupings
        return answer


def _cell_counts(groups: Sequence[tuple[Any, Callable[[int], Any]]],
                 total: int) -> list[tuple[tuple, int]]:
    """The cells of a cross-tab and the rows of each, in the order of the
    first row of each cell.

    ``groups`` holds, for each column, the group number of each row
    (data_checks.code_groups) and the code of one row. A cell keeps the
    codes of its first row, as a dict of the code tuples of the rows
    does."""
    import numpy  # noqa: PLC0415

    if total == 0:
        return []
    joint = numpy.zeros(total, dtype=numpy.int64)
    span = 1
    for group_of_row, _code_at in groups:
        size = int(group_of_row.max()) + 1
        if span * size >= 2 ** 62:
            # Number the cells again, so the product of the sizes stays
            # in an int64.
            _found, joint = numpy.unique(joint, return_inverse=True)
            joint = joint.reshape(-1)
            span = int(joint.max()) + 1
        joint = joint * size + group_of_row
        span *= size
    _found, first, counts = numpy.unique(joint, return_index=True, return_counts=True)
    cells = []
    for index in numpy.argsort(first, kind="stable").tolist():
        row = int(first[index])
        cells.append((tuple(code_at(row) for _group, code_at in groups),
                      int(counts[index])))
    return cells


def _crosstab_schema(names: Sequence[str]) -> dict[str, Any]:
    """CHANGED (2026-10-04, temporary variables and the named groups): a
    column can be a temporary variable (tmp_<name>), and "groupings" gives
    the bands or groups of a column in the same call.

    CHANGED (2026-10-07, small [s] context): a column is a string with its
    description (TEMPORARY_DESCRIPTION). It was one of ``names`` (an enum)
    or a name of TEMPORARY_PATTERN. CrossTabulator.table refuses a name
    that is no column and no temporary variable."""
    del names  # a column names any column; the cross-tab checks each name
    return {
        "name": CROSSTAB_TOOL,
        "description": (
            "Count the rows of every combination of 2 to 4 categorical columns "
            "of the approved assembled dataset. Missing values count as their "
            "own category. The answer holds counts, percents and value labels. "
            "Row keys, identifiers, free text and columns with more than 40 "
            "values are refused. A column can be a temporary variable of "
            "make_variable (tmp_<name>). 'groupings' groups a column in the "
            "same call, so the table shows the groups that the person named: "
            "'bands' (sorted cut points of a number column, for example 15 "
            "and 20 for 0-14, 15-19 and 20 and over) or 'groups' (codes of "
            "the column with the label of each new group). A grouped column "
            "may have more than 40 values."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "columns": {
                    "type": "array", "minItems": 2, "maxItems": 4,
                    "uniqueItems": True,
                    "items": {"type": "string", "minLength": 1,
                              "description": TEMPORARY_DESCRIPTION},
                },
                "groupings": {"type": "object",
                              "additionalProperties": _grouping_schema()},
            },
            "required": ["columns"],
            "additionalProperties": False,
        },
    }


# CHANGED (2026-10-04, summarize_by): the summary tool. Owner, 2026-10-04:
# "so when i asked what is the age of the people with blank response to the
# marital source variable, it says it would not tabulate this continuous
# field because it has 114 distinct ages, but it couldnt collect that
# information at all? just summarize? its so simple". The cross-tab refuses
# a column with many values. summarize_by gives the summary numbers of one
# such column for each group of one categorical column.
SUMMARY_TOOL = "summarize_by"
# CHANGED (2026-10-04, no 10-person rule): MIN_SUMMARY_ROWS (10) and
# SMALL_GROUP_NOTE are gone. A group with at least one number gets its
# statistics. Owner, 2026-10-04, asked "Should I drop it too, so every
# group shows its full numbers, even a group of 1 person?": "yes remove
# that binding".
MAX_SUMMARY_GROUPS = 50
MAX_SUMMARY_BANDS = 12
# The profiler types of an identifier column (python_profiles).
_IDENTIFIER_TYPES = frozenset({"numeric_id", "string_id"})
# A number stored as text: a sign, digits with a decimal part, an exponent.
_NUMBER_TEXT = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")
_PERCENTILES = (("p10", 10), ("p25", 25), ("median", 50), ("p75", 75),
                ("p90", 90))


class SummaryRefused(CrossTabRefused):
    """A summary request that the tool refuses, with one plain reason."""


def summary_percentile(ordered: Sequence[float], percent: int) -> float:
    """One percentile of sorted numbers, by the rule of Stata's
    ``summarize, detail`` with no weight: P = n * percent / 100. When P is
    a whole number i, the percentile is the mean of the numbers at the
    ranks i and i + 1. Otherwise it is the number at the rank after P."""
    rank, rest = divmod(len(ordered) * percent, 100)
    if rest:
        return ordered[rank]
    if rank < 1:
        return ordered[0]
    return (ordered[rank - 1] + ordered[min(rank, len(ordered) - 1)]) / 2


def _summary_number(value: float) -> int | float:
    """A statistic rounded to 2 decimals; a whole number has no decimals."""
    number = round(float(value), 2)
    return int(number) if number.is_integer() else number


def summary_statistics(numbers: Sequence[float],
                       squares: Callable[[float], Iterable[float]] | None = None
                       ) -> dict[str, int | float]:
    """The mean, the sample SD (n - 1), the minimum, the percentiles and
    the maximum of at least one number, rounded to 2 decimals.

    CHANGED (2026-10-04, no 10-person rule): one number gives no SD,
    because the SD needs 2 numbers. One number is its own mean, minimum,
    maximum and percentiles.

    CHANGED (2026-11-20, faster data tools): ``squares`` gives the values
    (number - mean) ** 2 of all numbers for the mean, in any order. fsum
    gives the exact sum of its values, so the order does not change the
    SD."""
    ordered = sorted(numbers)
    count = len(ordered)
    mean = math.fsum(ordered) / count
    result: dict[str, int | float] = {"mean": _summary_number(mean)}
    if count > 1:
        spread = math.fsum(squares(mean) if squares is not None else
                           ((number - mean) ** 2 for number in ordered))
        result["sd"] = _summary_number(math.sqrt(spread / (count - 1)))
    result.update(min=_summary_number(ordered[0]),
                  max=_summary_number(ordered[-1]))
    for name, percent in _PERCENTILES:
        result[name] = _summary_number(summary_percentile(ordered, percent))
    return result


def _band_name(number: float) -> str:
    return str(int(number)) if float(number).is_integer() else repr(float(number))


def summary_band_names(cuts: Sequence[float]) -> list[str]:
    """The band names of sorted cut points c1 to cn: "below c1", "c1 to
    below c2", ..., "cn and over", and "missing"."""
    names = [_band_name(cut) for cut in cuts]
    return [f"below {names[0]}",
            *(f"{low} to below {high}" for low, high in zip(names, names[1:])),
            f"{names[-1]} and over", "missing"]


class ColumnSummary:
    """The summary numbers of one assembled column, for each group of one
    categorical column (summarize_by).

    Added (2026-10-04, summarize_by). The "by" column passes the gate of
    the cross-tab (CrossTabulator), and its missing values form the group
    "missing". The summarized column must hold numbers; a number stored as
    text counts. A row key, an identifier and free text are refused. A
    group with at least one number gets its statistics, and a group with no
    number gets its row count and its missing count only (CHANGED
    2026-10-04: the 10-person rule is gone). The answer holds summary
    numbers, labels and counts, never a row.
    """

    def __init__(self, crosstab: CrossTabulator) -> None:
        self.crosstab = crosstab
        self.profiles = crosstab.profiles

    def _admit(self, name: Any) -> None:
        """Refuse a row key or an identifier before the data is read.

        CHANGED (2026-10-04, temporary variables): the rule is
        admit_source, which make_variable and a grouping use too."""
        admit_source(self.crosstab, name, SummaryRefused)

    @staticmethod
    def _cuts(bands: Any) -> list[float]:
        if bands is None:
            return []
        refusal = SummaryRefused(
            f"Give 1 to {MAX_SUMMARY_BANDS} cut points in increasing order.")
        if (not isinstance(bands, list)
                or not 1 <= len(bands) <= MAX_SUMMARY_BANDS
                or any(isinstance(cut, bool) or not isinstance(cut, (int, float))
                       or not math.isfinite(cut) for cut in bands)
                or any(low >= high for low, high in zip(bands, bands[1:]))):
            raise refusal
        return [float(cut) for cut in bands]

    @staticmethod
    def _numbers(name: str, values: Sequence[Any]) -> list[float | None]:
        """Each value as a number, or None when it is missing. A text value
        that is not a number refuses the column; the reason holds no value."""
        import checker_layer  # noqa: PLC0415

        numbers: list[float | None] = []
        for value in values:
            if checker_layer.missing(value):
                numbers.append(None)
                continue
            if isinstance(value, str):
                text = value.strip()
                if not _NUMBER_TEXT.fullmatch(text):
                    raise SummaryRefused(
                        f"{name} is refused: it holds free text, not numbers.")
                value = text
            try:
                number = float(value)
            except (TypeError, ValueError, OverflowError):
                raise SummaryRefused(
                    f"{name} is refused: it holds free text, not numbers.") from None
            numbers.append(number if math.isfinite(number) else None)
        return numbers

    @staticmethod
    def _number_array(name: str, values: Sequence[Any]) -> Any:
        """_numbers as a numpy column, with NaN for None. _numbers reads
        each distinct value one time. A number of _numbers is finite, so a
        NaN here is always a missing value."""
        import numpy  # noqa: PLC0415

        found = data_checks.distinct_rows(values)
        if found is None:
            numbers = ColumnSummary._numbers(name, values)
            return numpy.array([numpy.nan if number is None else number
                                for number in numbers], dtype=numpy.float64)
        inverse, first, rows = found
        table = numpy.array(
            [numpy.nan if number is None else number for number in
             ColumnSummary._numbers(name, [rows[row] for row in first])],
            dtype=numpy.float64)
        return table[inverse]

    @staticmethod
    def _line_array(numbers: Any, cuts: Sequence[float]) -> dict[str, Any]:
        """_line for a numpy column of _number_array."""
        import numpy  # noqa: PLC0415

        present = numbers[~numpy.isnan(numbers)]
        line: dict[str, Any] = {"rows": int(len(numbers)),
                                "missing": int(len(numbers) - len(present))}
        if not len(present):
            return line
        ordered = numpy.sort(present, kind="stable")
        # The rows of one number get one square of (number - mean). Two
        # equal numbers give the same square, 0.0 and -0.0 too.
        starts = numpy.empty(len(ordered), dtype=bool)
        starts[0] = True
        starts[1:] = ordered[1:] != ordered[:-1]
        distinct = ordered[starts].tolist()
        number_of_row = numpy.cumsum(starts) - 1

        def squares(mean: float) -> list[float]:
            table = numpy.array([(number - mean) ** 2 for number in distinct],
                                dtype=numpy.float64)
            return table[number_of_row].tolist()

        line.update(summary_statistics(ordered.tolist(), squares))
        if cuts:
            counts = numpy.bincount(
                numpy.searchsorted(numpy.array(cuts, dtype=numpy.float64), present,
                                   side="right"),
                minlength=len(cuts) + 1).tolist()
            line["bands"] = [
                {"band": band, "rows": count} for band, count in zip(
                    summary_band_names(cuts), [*counts, line["missing"]])]
        return line

    @staticmethod
    def _line(numbers: Sequence[float | None],
              cuts: Sequence[float]) -> dict[str, Any]:
        """The line of one group: its counts, and its statistics and band
        counts when it has at least one number.

        CHANGED (2026-10-04, no 10-person rule): a group needed 10 rows
        with a number for its statistics. Owner: "yes remove that
        binding"."""
        present = [number for number in numbers if number is not None]
        line: dict[str, Any] = {"rows": len(numbers),
                                "missing": len(numbers) - len(present)}
        if not present:
            return line
        line.update(summary_statistics(present))
        if cuts:
            counts = [0] * (len(cuts) + 1)
            for number in present:
                counts[sum(1 for cut in cuts if number >= cut)] += 1
            line["bands"] = [
                {"band": band, "rows": count} for band, count in zip(
                    summary_band_names(cuts), [*counts, line["missing"]])]
        return line

    def summarize(self, arguments: Any) -> dict[str, Any]:
        if not isinstance(arguments, Mapping):
            raise SummaryRefused("Name one column of the assembled dataset.")
        column = arguments.get("column")
        by = arguments.get("by")
        self._admit(column)
        cuts = self._cuts(arguments.get("bands"))
        labels: dict[Any, str] = {}
        # CHANGED (2026-10-04, temporary variables): "by" can be a
        # temporary variable of the session. Its codes come from memory.
        temporary = self.crosstab.temporary.get(by) \
            if isinstance(by, str) else None
        if temporary is not None:
            labels = dict(temporary.labels)
        elif by is not None:
            if not isinstance(by, str) or by not in self.profiles.names:
                if isinstance(by, str) and _TEMPORARY_NAME.fullmatch(by):
                    raise SummaryRefused(
                        f"{by} does not exist in this session. Make it with "
                        "make_variable first.")
                raise SummaryRefused("Name one column of the assembled dataset.")
            if by == column:
                raise SummaryRefused("Name a by column other than the column.")
            # The gate of the cross-tab: a row key, an identifier, free
            # text and a column with more than 40 values are refused.
            labels = self.crosstab.labels(by)
        data = self.crosstab.loader()
        # CHANGED (2026-11-20, faster data tools): the numbers and the codes
        # come from one call for each distinct value, and numpy splits the
        # rows into the groups. The answer is the same.
        numbers = self._number_array(column, data[column])
        result: dict[str, Any] = {
            "column": column, "by": by,
            "rule": ("A group with no number gets its row and missing counts "
                     "only. The SD needs 2 numbers. The statistics count "
                     "rows, with no weight."),
            "all_rows": {"group": "all rows", **self._line_array(numbers, cuts)},
        }
        if by is None:
            return result
        import numpy  # noqa: PLC0415

        by_values = data_checks.row_values(
            temporary.codes if temporary is not None else data[by])
        # A zip of the codes and the numbers stops at the shorter column.
        shared = min(len(by_values), len(numbers))
        group_of_row, codes = data_checks.code_groups(
            by_values[:shared],
            data_checks.same_code if temporary is not None else self.crosstab._code)
        if len(codes) > MAX_SUMMARY_GROUPS:
            raise SummaryRefused(
                f"{by} gives {len(codes)} groups. The limit is "
                f"{MAX_SUMMARY_GROUPS}.")
        order_of_rows = numpy.argsort(group_of_row, kind="stable")
        sizes = numpy.bincount(group_of_row, minlength=len(codes))
        parts = numpy.split(numbers[:shared][order_of_rows],
                            numpy.cumsum(sizes)[:-1].tolist()) if len(codes) else []

        def order(code: Any) -> tuple:
            if code is None:
                return (1, 0, 0.0, "")
            if isinstance(code, (int, float)):
                return (0, 0, float(code), "")
            return (0, 1, 0.0, str(code))

        result["groups"] = [
            {"code": codes[number],
             "label": "missing" if codes[number] is None
             else labels.get(codes[number], ""),
             **self._line_array(parts[number], cuts)}
            for number in sorted(range(len(codes)), key=lambda item: order(codes[item]))]
        return result


def _summary_schema(names: Sequence[str]) -> dict[str, Any]:
    """CHANGED (2026-10-04, temporary variables): "by" can be a temporary
    variable of make_variable (tmp_<name>). CHANGED (2026-10-04, no
    10-person rule): the statistics need one number, and the SD 2.

    CHANGED (2026-10-07, small [s] context): "column" and "by" are strings
    with their descriptions. They were enums of ``names`` (and None or a
    name of TEMPORARY_PATTERN for "by"). ColumnSummary.summarize refuses a
    name that is no column."""
    del names  # a column names any column; the summary checks each name
    return {
        "name": SUMMARY_TOOL,
        "description": (
            "Summarize the numbers of one column of the approved assembled "
            "dataset, for example an age, for each group of one categorical "
            "column ('by'). Missing values of 'by' form the group 'missing'. "
            "Each group gets its rows and its missing count, and with at "
            "least one number the mean, the median, the minimum, the "
            "maximum, the SD (with 2 numbers or more), the 10th, 25th, 75th "
            "and 90th percentiles, and the counts of the bands of 'bands' "
            "(sorted cut points). The answer also holds the line of all "
            "rows. It holds summary numbers, labels and counts, never a row. "
            "Row keys, identifiers and free text are refused. 'by' can be a "
            "temporary variable of make_variable (tmp_<name>)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "column": {"type": "string", "minLength": 1,
                           "description": COLUMN_DESCRIPTION},
                "by": {"type": ["string", "null"],
                       "description": TEMPORARY_DESCRIPTION
                       + " null gives the line of all rows only."},
                "bands": {"type": ["array", "null"], "minItems": 1,
                          "maxItems": MAX_SUMMARY_BANDS,
                          "items": {"type": "number"}},
            },
            "required": ["column"],
            "additionalProperties": False,
        },
    }


# CHANGED (2026-10-04, temporary variables): the tool make_variable and the
# groupings of the cross-tab. Owner, 2026-10-04: "also, it should be able to
# create a temporary variable, say i asked the agent to crate an age
# variable by 0 - 14, 15 - 19 and 20 and above, but it cannot do that". On
# the cross-tab: "well im not saying create bands automatically, wha ti
# want is if i specify the age groups to tabullate, it can do that". The
# tools never pick groups by themselves: the agent names the cut points or
# the codes. A temporary variable lives in the memory of one session only.
MAKE_TOOL = "make_variable"
TEMPORARY_PREFIX = "tmp_"
TEMPORARY_PATTERN = r"^tmp_[a-z][a-z0-9_]{0,27}$"
_TEMPORARY_NAME = re.compile(r"tmp_[a-z][a-z0-9_]{0,27}")
_NAME_REST = re.compile(r"[a-z][a-z0-9_]{0,27}")
MAX_TEMPORARY_CATEGORIES = 20
MAX_GROUP_LABEL_CHARS = 60
MAX_GROUP_CODES = 200
OTHER_GROUP = "other"
MANY_VALUES = ("{name} has {count} values. Name the groups, for example "
               "0-14, 15-19 and 20 and over.")
TEMPORARY_RULE = ("The variable lives only in this session, and nothing about "
                  "it is saved. Use it in cross_tabulate_columns, or as by in "
                  "summarize_by.")


class GroupingRefused(CrossTabRefused):
    """A grouping or a temporary variable that the tools refuse, with one
    plain reason (Added 2026-10-04, temporary variables)."""


def admit_source(crosstab: CrossTabulator, name: Any,
                 refused: type[CrossTabRefused] = GroupingRefused) -> None:
    """Refuse an unknown column, a row key or an identifier before the data
    is read.

    CHANGED (2026-10-04, temporary variables): the rule was
    ColumnSummary._admit. make_variable and a grouping use it too."""
    if not isinstance(name, str) or name not in crosstab.profiles.names:
        raise refused("Name one column of the assembled dataset.")
    if name in crosstab.row_keys:
        raise refused(f"{name} is refused: it is a row key.")
    profile = crosstab.profiles._categories.get(name)
    record = crosstab.profiles._columns.get(name) or {}
    if (isinstance(profile, Mapping) and profile.get("withheld_reason")
            == "row_identifier_values_not_enumerated") \
            or record.get("rule_based_type") in _IDENTIFIER_TYPES:
        raise refused(f"{name} is refused: it identifies rows.")


def _percent(rows: int, total: int) -> float:
    return round(100.0 * rows / total, 1) if total else 0.0


@dataclass(frozen=True)
class TemporaryVariable:
    """One temporary variable, or the grouping of one cross-tab column.

    Added (2026-10-04, temporary variables). ``codes`` holds the new code of
    each row (1, 2, ...), or None for a missing value. ``labels`` maps each
    new code to its label, in code order. ``members`` maps the code of a
    group to the source codes that it holds. The object lives in the memory
    of its session; no code writes it to a file."""

    name: str | None
    source: str
    kind: str
    codes: tuple[int | None, ...]
    labels: dict[int, str]
    members: dict[int, tuple[Any, ...]]
    cuts: tuple[float, ...]
    definition: str

    def described(self) -> dict[str, Any]:
        """The definition and the rows and percent of each category, and of
        "missing". It holds codes, labels and counts, never a row."""
        total = len(self.codes)
        counts: dict[int | None, int] = {}
        for code in self.codes:
            counts[code] = counts.get(code, 0) + 1
        categories = []
        for code, label in self.labels.items():
            line: dict[str, Any] = {"code": code, "label": label,
                                    "rows": counts.get(code, 0),
                                    "percent": _percent(counts.get(code, 0), total)}
            if code in self.members:
                line["codes"] = list(self.members[code])
            categories.append(line)
        categories.append({"code": None, "label": "missing",
                           "rows": counts.get(None, 0),
                           "percent": _percent(counts.get(None, 0), total)})
        result: dict[str, Any] = {"from": self.source, "kind": self.kind}
        if self.name is not None:
            result = {"name": self.name, **result}
        if self.kind == "bands":
            result["cuts"] = [_summary_number(cut) for cut in self.cuts]
        result.update(total_rows=total, categories=categories)
        return result


@dataclass(frozen=True)
class GroupingPlan:
    """A grouping that passed its checks before the data read (Added
    2026-10-04, temporary variables)."""

    source: str
    kind: str
    cuts: tuple[float, ...] = ()
    labels: tuple[str, ...] | None = None
    groups: tuple[tuple[str, tuple[Any, ...]], ...] = ()
    enumerated: dict[Any, str] | None = None

    @property
    def most(self) -> int:
        """The most categories that the grouping can give: each band, or
        each group and "other"."""
        return len(self.cuts) + 1 if self.kind == "bands" else len(self.groups) + 1

    def definition(self) -> str:
        return _canonical_json({
            "from": self.source, "kind": self.kind, "cuts": list(self.cuts),
            "labels": list(self.labels) if self.labels is not None else None,
            "groups": [[label, list(codes)] for label, codes in self.groups]})


def _too_many(count: int) -> GroupingRefused:
    return GroupingRefused(
        f"The new variable would have {count} categories. The limit is "
        f"{MAX_TEMPORARY_CATEGORIES}.")


def _grouping_cuts(bands: Any) -> tuple[float, ...]:
    """Sorted cut points: 1 to 19 finite numbers in increasing order."""
    limit = MAX_TEMPORARY_CATEGORIES - 1
    if (not isinstance(bands, list) or not bands
            or any(isinstance(cut, bool) or not isinstance(cut, (int, float))
                   or not math.isfinite(cut) for cut in bands)
            or any(low >= high for low, high in zip(bands, bands[1:]))):
        raise GroupingRefused(
            f"Give 1 to {limit} cut points in increasing order.")
    if len(bands) > limit:
        raise _too_many(len(bands) + 1)
    return tuple(float(cut) for cut in bands)


def _label_text(value: Any) -> str | None:
    """A label of 1 to 60 characters on one line, or None."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or len(text) > MAX_GROUP_LABEL_CHARS or "\n" in text \
            or "\r" in text:
        return None
    return text


def _group_code(crosstab: CrossTabulator, value: Any, string: bool) -> Any:
    """One code of a group as the column holds it, or None when it is not
    a code: text for a text column, a number for another column."""
    if value is None or isinstance(value, bool):
        return None
    if string:
        if isinstance(value, str):
            return value if value.strip() else None
        if isinstance(value, (int, float)) and math.isfinite(value):
            return _band_name(value)
        return None
    if isinstance(value, str):
        text = value.strip()
        if not _NUMBER_TEXT.fullmatch(text):
            return None
        value = float(text)
    if not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        return None
    return crosstab._code(float(value))


def plan_grouping(crosstab: CrossTabulator, source: Any, spec: Any) -> GroupingPlan:
    """Check one grouping before the data read: the source column, the
    cut points ("bands") or the groups of codes ("groups"), and the labels.

    A row key, an identifier and a free-text column are refused. Codes of
    an enumerated column must be its codes. A grouping never needs the
    40-value gate of the cross-tab, because the answer shows the named
    groups only."""
    admit_source(crosstab, source)
    if not isinstance(spec, Mapping) or set(spec) - {"bands", "groups", "labels"} \
            or (spec.get("bands") is None) == (spec.get("groups") is None):
        raise GroupingRefused(f"Give either bands or groups for {source}.")
    profile = crosstab.profiles._categories.get(source)
    if isinstance(profile, Mapping) and profile.get("withheld_reason") \
            == "free_text_values_not_enumerated":
        raise GroupingRefused(f"{source} is refused: it holds free text.")
    labels = spec.get("labels")
    if spec.get("bands") is not None:
        cuts = _grouping_cuts(spec["bands"])
        named = None
        if labels is not None:
            named = tuple(_label_text(item) or "" for item in labels) \
                if isinstance(labels, list) else ()
            if len(named) != len(cuts) + 1 or not all(named):
                raise GroupingRefused(
                    f"Give {len(cuts) + 1} labels of 1 to "
                    f"{MAX_GROUP_LABEL_CHARS} characters, one for each band.")
        return GroupingPlan(source, "bands", cuts=cuts, labels=named)
    if labels is not None:
        raise GroupingRefused("Give the label of each group in the group.")
    groups = spec["groups"]
    if not isinstance(groups, list) or not groups:
        raise GroupingRefused("Give each group as its codes and its label.")
    if len(groups) > MAX_TEMPORARY_CATEGORIES:
        raise _too_many(len(groups))
    enumerated = crosstab.labels(source) if isinstance(profile, Mapping) \
        and profile.get("status") == "enumerated" else None
    string = isinstance(profile, Mapping) and profile.get("kind") == "string"
    seen: set[Any] = set()
    held: list[tuple[str, tuple[Any, ...]]] = []
    for group in groups:
        if not isinstance(group, Mapping) or set(group) - {"codes", "label"}:
            raise GroupingRefused("Give each group as its codes and its label.")
        label = _label_text(group.get("label"))
        if label is None:
            raise GroupingRefused(
                f"Give each group a label of 1 to {MAX_GROUP_LABEL_CHARS} "
                "characters.")
        codes = group.get("codes")
        if not isinstance(codes, list) or not 1 <= len(codes) <= MAX_GROUP_CODES:
            raise GroupingRefused(
                f"Give each group 1 to {MAX_GROUP_CODES} codes.")
        members = []
        for value in codes:
            code = _group_code(crosstab, value, string)
            if code is None:
                raise GroupingRefused(
                    f"Each code of {source} is "
                    + ("a text code." if string else "a number."))
            if enumerated is not None and code not in enumerated:
                raise GroupingRefused(f"{source} has no code {str(code)[:40]}.")
            if code in seen:
                raise GroupingRefused(f"The code {str(code)[:40]} is in two groups.")
            seen.add(code)
            members.append(code)
        held.append((label, tuple(members)))
    return GroupingPlan(source, "groups", groups=tuple(held), enumerated=enumerated)


def band_labels(cuts: Sequence[float],
                numbers: Sequence[float | None]) -> dict[int, str]:
    """The labels of the bands of sorted cut points c1 to cn.

    With whole cut points and whole numbers, a band is "15 to 19";
    otherwise it is "15 to below 20". The last band is "cn and over". The
    first band is "<minimum> to c1 - 1" when the observed minimum is 0 or
    more and below c1, else "below c1". The owner's example, cut points 15
    and 20 on ages from 0: "0 to 14", "15 to 19" and "20 and over"."""
    present = [number for number in numbers if number is not None]
    whole = all(float(cut).is_integer() for cut in cuts) \
        and all(float(number).is_integer() for number in present)

    def span(low: str, high: float) -> str:
        if whole:
            top = _band_name(high - 1)
            return low if low == top else f"{low} to {top}"
        return f"{low} to below {_band_name(high)}"

    names = [_band_name(cut) for cut in cuts]
    lowest = min(present) if present else None
    labels = {1: (span(_band_name(lowest), cuts[0])
                  if lowest is not None and 0 <= lowest < cuts[0]
                  else f"below {names[0]}")}
    for code, (low, high) in enumerate(zip(cuts, cuts[1:]), start=2):
        labels[code] = span(_band_name(low), high)
    labels[len(cuts) + 1] = f"{names[-1]} and over"
    return labels


def build_grouping(crosstab: CrossTabulator, plan: GroupingPlan,
                   values: Sequence[Any], name: str | None = None
                   ) -> TemporaryVariable:
    """The new code of each row of one grouping. A column of free text is
    refused here, after the data read, as summarize_by refuses it. A code
    that no group names goes to the group "other"."""
    members: dict[int, tuple[Any, ...]] = {}
    if plan.kind == "bands":
        numbers = ColumnSummary._numbers(plan.source, values)
        codes = tuple(None if number is None
                      else 1 + sum(1 for cut in plan.cuts if number >= cut)
                      for number in numbers)
        labels = dict(enumerate(plan.labels, start=1)) if plan.labels \
            else band_labels(plan.cuts, numbers)
    else:
        if plan.enumerated is None:
            raw = [None if number is None else crosstab._code(number)
                   for number in ColumnSummary._numbers(plan.source, values)]
        else:
            raw = [crosstab._code(value) for value in values]
        mapping = {code: index for index, (_label, held) in
                   enumerate(plan.groups, start=1) for code in held}
        other = len(plan.groups) + 1
        codes = tuple(None if code is None else mapping.get(code, other)
                      for code in raw)
        labels = {index: label for index, (label, _held) in
                  enumerate(plan.groups, start=1)}
        members = {index: held for index, (_label, held) in
                   enumerate(plan.groups, start=1)}
        if other in codes:
            labels[other] = OTHER_GROUP
            # The codes of an enumerated column are in its profile, so the
            # answer names them. Other values are never listed.
            if plan.enumerated is not None:
                members[other] = tuple(code for code in plan.enumerated
                                       if code not in mapping)
    if len(labels) > MAX_TEMPORARY_CATEGORIES:
        raise _too_many(len(labels))
    return TemporaryVariable(name=name, source=plan.source, kind=plan.kind,
                             codes=codes, labels=labels, members=members,
                             cuts=plan.cuts, definition=plan.definition())


def temporary_name(value: Any) -> str:
    """The name of a temporary variable: the prefix tmp_ and a lowercase
    letter, then lowercase letters, digits or _ (28 at most)."""
    text = value.strip() if isinstance(value, str) else ""
    rest = text[len(TEMPORARY_PREFIX):] if text.startswith(TEMPORARY_PREFIX) \
        else text
    if not _NAME_REST.fullmatch(rest):
        raise GroupingRefused(
            "Name the variable with a lowercase letter, then lowercase "
            "letters, digits or _, for example agegroup.")
    return TEMPORARY_PREFIX + rest


def _safe_temporary_name(value: Any) -> str | None:
    """temporary_name, or None for a name that it refuses."""
    try:
        return temporary_name(value)
    except GroupingRefused:
        return None


def make_temporary(crosstab: CrossTabulator, arguments: Any) -> TemporaryVariable:
    """Make one temporary variable and keep it in the session
    (make_variable). A name that exists is replaced only with "replace"
    true. Every refusal before the data read is one plain line."""
    if not isinstance(arguments, Mapping):
        raise GroupingRefused("Name the variable and the column that it comes from.")
    name = temporary_name(arguments.get("name"))
    if name in crosstab.profiles.names:
        raise GroupingRefused(
            f"{name} is a column of the assembled dataset. Choose another name.")
    if name in crosstab.temporary and arguments.get("replace") is not True:
        raise GroupingRefused(
            f"{name} exists in this session. Send replace true to replace it.")
    source = arguments.get("from")
    if isinstance(source, str) and source in crosstab.temporary:
        raise GroupingRefused(
            f"{source} is a temporary variable. Make the new variable from "
            "its source column.")
    spec = {key: arguments[key] for key in ("bands", "groups", "labels")
            if arguments.get(key) is not None}
    plan = plan_grouping(crosstab, source, spec)
    variable = build_grouping(crosstab, plan, crosstab.loader()[source], name=name)
    crosstab.temporary[name] = variable
    return variable


def _grouping_schema() -> dict[str, Any]:
    """The bands or the groups of one column (make_variable and the
    "groupings" of cross_tabulate_columns)."""
    return {
        "type": "object",
        "properties": {
            "bands": {"type": "array", "minItems": 1,
                      "maxItems": MAX_TEMPORARY_CATEGORIES - 1,
                      "items": {"type": "number"}},
            "groups": {"type": "array", "minItems": 1,
                       "maxItems": MAX_TEMPORARY_CATEGORIES,
                       "items": {"type": "object", "properties": {
                           "codes": {"type": "array", "minItems": 1,
                                     "maxItems": MAX_GROUP_CODES,
                                     "items": {"type": ["number", "string"]}},
                           "label": {"type": "string", "minLength": 1,
                                     "maxLength": MAX_GROUP_LABEL_CHARS}},
                           "required": ["codes", "label"],
                           "additionalProperties": False}},
            "labels": {"type": "array", "minItems": 2,
                       "maxItems": MAX_TEMPORARY_CATEGORIES,
                       "items": {"type": "string", "minLength": 1,
                                 "maxLength": MAX_GROUP_LABEL_CHARS}},
        },
        "additionalProperties": False,
    }


def _make_schema(names: Sequence[str]) -> dict[str, Any]:
    """CHANGED (2026-10-07, small [s] context): "from" is a string with its
    description. It was an enum of ``names``. make_temporary refuses a name
    that is no column (admit_source)."""
    del names  # "from" names any column; make_temporary checks the name
    grouping = _grouping_schema()["properties"]
    return {
        "name": MAKE_TOOL,
        "description": (
            "Make a temporary variable of this session from one column of the "
            "approved assembled dataset, for example age in the groups 0-14, "
            "15-19 and 20 and over. 'bands' are sorted cut points of a column "
            "of numbers: 15 and 20 give '0 to 14', '15 to 19', '20 and over' "
            "and 'missing'. 'labels' can name the bands. 'groups' put codes "
            "of the column into new groups, each with its label, for example "
            "marital 1 and 2 as 'in union'; a code that no group names goes "
            "to 'other'. The name gets the prefix tmp_. The answer gives the "
            "count and percent of each new category, never a row. Use the "
            "variable in cross_tabulate_columns, or as 'by' of summarize_by. "
            "It lives only in this session and is never saved. A name that "
            "exists is replaced only with 'replace' true. Row keys, "
            f"identifiers and free text are refused; at most "
            f"{MAX_TEMPORARY_CATEGORIES} categories."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string",
                         "pattern": r"^(tmp_)?[a-z][a-z0-9_]{0,27}$"},
                "from": {"type": "string", "minLength": 1,
                         "description": COLUMN_DESCRIPTION},
                "bands": grouping["bands"],
                "groups": grouping["groups"],
                "labels": grouping["labels"],
                "replace": {"type": "boolean"},
            },
            "required": ["name", "from"],
            "additionalProperties": False,
        },
    }


# CHANGED (2026-10-01, B2 new constructions, stage 3): the classification
# tool of the industry and occupation fills (spec S7: "The fill sessions of
# the industry and occupation agents get the tool analyze_gld_classification
# (Codes/tools/classifications.py) and the lists in Codes/tools/resources").
# The tool tests the codes of one assembled column against the bundled lists.
# The run counts the codes; the answer holds codes, list labels and counts.
CLASSIFICATION_TOOL = "analyze_gld_classification"
# CHANGED (2026-11-12, section 10): the second-job codes get the tool too.
CLASSIFICATION_VARIABLES = {"industrycat_isic": "isic", "occup_isco": "isco",
                            "industrycat_isic_2": "isic", "occup_isco_2": "isco"}
# CHANGED (2026-10-01, B3, R7): the tool tests only a column that the find
# shortlisted for one of these industry and occupation variables. Owner:
# "Yes it should accept only industry and occupation..."
CLASSIFICATION_FIND_VARIABLES = ("industry_orig", "industrycat_isic", "industrycat10",
                                 "occup_orig", "occup_isco", "occup",
                                 "industry_orig_2", "industrycat_isic_2",
                                 "industrycat10_2", "occup_orig_2", "occup_isco_2",
                                 "occup_2")
# A value of a column that the tool may test: a code of 1 to 6 digits, one
# section letter, or an ISCO-68 code with X or Y. Another value (for example
# a name or free text) refuses the call, so no answer of a respondent reaches
# the model through the tool.
_CLASSIFICATION_CODE = re.compile(r"(?:[0-9]{1,6}|[A-Za-z]|[XY][0-9]{0,3})")
# CHANGED (2026-10-04, build D2b): a text value may also be a NACE class or
# group with its dot (01.11, 1.11, 01.1), so the tool can test a NACE column
# against the crosswalk tables. A number with a fraction (12.25) is still
# refused, so no amount reaches the model. Owner, 2026-10-04: "1 2 6 7 ... I
# think pretty much they are all important".
_DOTTED_CODE = re.compile(r"[0-9]{1,2}\.[0-9]{1,2}")


def _classification_schema(names: Sequence[str]) -> dict[str, Any]:
    """CHANGED (2026-10-07, small [s] context): "column" is a string with
    its description. It was an enum of ``names``.
    SectionFillSession._classification refuses a name that is no column."""
    del names  # "column" names any column; the tool checks the name
    return {
        "name": CLASSIFICATION_TOOL,
        "description": (
            "Test how the codes of one column of the approved assembled "
            "dataset match the bundled ISIC or ISCO code list of each version, "
            "in each code format. Every format except raw pads the code on "
            "the left to the width first. Give the documented width, or null "
            "to take the length of the longest code. The answer holds codes, "
            "labels of the code lists and counts only. A column whose values "
            "are not codes is refused."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "classification": {"type": "string", "enum": ["isic", "isco"]},
                "column": {"type": "string", "minLength": 1,
                           "description": COLUMN_DESCRIPTION},
                "width": {"type": ["integer", "null"], "minimum": 2, "maximum": 6},
                "documented_version": {"type": ["string", "null"], "maxLength": 40},
            },
            "required": ["classification", "column", "width", "documented_version"],
            "additionalProperties": False,
        },
    }


def classification_columns(find: Any) -> frozenset[str]:
    """The columns that the find shortlisted for an industry or occupation
    variable (CLASSIFICATION_FIND_VARIABLES).

    Added (2026-10-01, B3, R7). Owner: "Yes it should accept only industry
    and occupation...". A no_source entry, a missing entry and an entry
    with no column list add no column."""
    shortlist = find.get("shortlist") if isinstance(find, Mapping) else None
    if not isinstance(shortlist, Mapping):
        return frozenset()
    columns: set[str] = set()
    for variable in CLASSIFICATION_FIND_VARIABLES:
        entry = shortlist.get(variable)
        if not isinstance(entry, Mapping) or entry.get("no_source"):
            continue
        listed = entry.get("columns")
        if isinstance(listed, list):
            columns.update(name for name in listed if isinstance(name, str))
    return frozenset(columns)


# CHANGED (2026-10-01, B3, R1): the tool answer of the fill names the
# padding operation that fits each version. Owner: "Yes, they should keep to
# 4 digits, if only the 0 is missing in the beginning, and everything
# matches then lets keep it to four digits."
OPERATION_RULE = (
    "pad_full: every padded code is in the list of the version, so only "
    "leading zeros were lost. pad_two_digit: a code needs a crosswalk. "
    "null: neither operation fits every code.")


# CHANGED (2026-10-04, build D2b): the words of the crosswalk part of the
# tool answer.
CROSSWALK_RULE = (
    "crosswalk: code maps each code through the bundled table; a code with one "
    "target gets it, and a split code (two or more targets) or a code that is not "
    "in the table stays missing. A classification with no bundled table needs an "
    "unresolved proposal whose limitation starts \"No bundled table maps\".")


def crosswalk_fit(counts: Mapping[str, int], classification: str) -> list[dict[str, Any]]:
    """How the codes of one column fit each bundled crosswalk table of the
    classification (isic: the tables of industrycat_isic; isco: the tables
    of occup_isco).

    Added (2026-10-04, build D2b). Owner, 2026-10-04: "1 2 6 7 ... I think
    pretty much they are all important". Each row names the table, what it
    maps, the distinct codes of the column, how many are in the table, and
    how many of those have one target or are split codes. Names and counts
    only; a code never reaches the answer."""
    import constructions  # noqa: PLC0415

    variable = {"isic": "industrycat_isic", "isco": "occup_isco"}.get(
        str(classification).lower())
    rows = []
    codes = {constructions.crosswalk_code(code) for code in counts}
    for name in sorted(schema_catalog.CROSSWALK_TABLES):
        table = schema_catalog.CROSSWALK_TABLES[name]
        if table.variable != variable:
            continue
        links = constructions.classifications.crosswalk_links(name)
        found = [links[code] for code in codes if code is not None and code in links]
        rows.append({"table": name, "maps": f"{table.source} to {table.target}",
                     "distinct_codes": len(counts), "in_table": len(found),
                     "one_target": sum(len(targets) == 1 for targets in found),
                     "split": sum(len(targets) > 1 for targets in found)})
    return rows


def operation_fit(answer: Mapping[str, Any]) -> dict[str, str | None]:
    """The padding operation that fits each version of one tool answer.

    Added (2026-10-01, B3, R1). For each version of ``candidate_sweep``:
    "pad_full" when the width is 4 and the format "padded" matches every
    distinct code; else "pad_two_digit" when the format "two_digit" matches
    every distinct code; else None. Versions and operation names only."""
    sweep = answer.get("candidate_sweep") if isinstance(answer, Mapping) else None
    width = answer.get("width") if isinstance(answer, Mapping) else None
    full: dict[str, set[str]] = {}
    versions: list[str] = []
    for row in sweep if isinstance(sweep, list) else []:
        if not isinstance(row, Mapping) or not isinstance(row.get("version"), str):
            continue
        version = row["version"]
        if version not in versions:
            versions.append(version)
        distinct = row.get("distinct_codes")
        if isinstance(distinct, int) and distinct > 0 \
                and row.get("matched_codes") == distinct:
            full.setdefault(version, set()).add(str(row.get("configuration")))
    result: dict[str, str | None] = {}
    for version in versions:
        formats = full.get(version, set())
        if width == schema_catalog.FULL_DETAIL_WIDTH and "padded" in formats:
            result[version] = "pad_full"
        elif "two_digit" in formats:
            result[version] = "pad_two_digit"
        else:
            result[version] = None
    return result


def classification_counts(values: Iterable[Any]) -> dict[str, int]:
    """The count of each code of one column, with plain int counts (the
    tool refuses another count type) and the code texts of the tool.

    Added (2026-10-01, B2 new constructions, stage 3). A blank value is not
    counted. A value that is not a code raises SectionSessionError, and the
    message holds no value."""
    import constructions  # noqa: PLC0415

    counts: dict[str, int] = {}
    for value in values:
        code = constructions.classifications._raw_code(value)
        if not code:
            continue
        if not _CLASSIFICATION_CODE.fullmatch(code) \
                and not (isinstance(value, str) and _DOTTED_CODE.fullmatch(code)):
            raise SectionSessionError(
                "The column holds values that are not classification codes")
        counts[code] = counts.get(code, 0) + 1
    return counts


# CHANGED (2026-10-01, B2 new constructions, stage 3): late addition L4 of
# the B1 free simulation. A prompt names a tool such as
# read_questionnaire_file only when the request offers it. The prompts mark
# the passage of such a tool with two marker lines. prompt_for_tools() keeps
# the passage when the tool is offered and removes it when it is not. The
# marker lines never reach the model.
_TOOL_PASSAGE = re.compile(
    r"^<!-- tool: (?P<tool>[a-z_]+) -->\n(?P<body>.*?)^<!-- end tool -->\n",
    re.M | re.S)


def prompt_for_tools(text: str, tools: Sequence[Mapping[str, Any]]) -> str:
    """The system prompt for a request with these tools: the passage of a
    marked tool stays only when the tools offer it."""
    offered = {tool.get("name") for tool in tools if isinstance(tool, Mapping)}
    return _TOOL_PASSAGE.sub(
        lambda found: found["body"] if found["tool"] in offered else "", str(text))


# Added (2026-10-05, option B): the fill and the find prompts hold the rules
# of the LS variables (minlaborage with no document, lstatus) between two
# section marker lines. prompt_for_section() keeps such a passage only in a
# session of that section, so the other agents do not pay its tokens. The
# marker lines never reach the model.
_SECTION_PASSAGE = re.compile(
    r"^<!-- section: (?P<section>[A-Z]+) -->\n(?P<body>.*?)^<!-- end section -->\n",
    re.M | re.S)


def prompt_for_section(text: str, section: str | None,
                       variables: Sequence[str] | None = None) -> str:
    """Keep the instructions of the variables assigned to this conversation.

    The section fallback preserves callers that have no variable batch, such
    as the questionnaire reader. A combined tier keeps all relevant passages.
    """
    sections = ({section} if variables is None else
                {schema_catalog.agent_of(name) for name in variables})
    # CHANGED (2026-11-12, section 10): a second-job variable has the rules
    # of its primary counterpart, so its session also keeps the passage of
    # the agent of that counterpart (JOB for whours_2, WAGE for
    # wage_no_compen_2). The prompt of each other agent keeps its bytes.
    names = variables if variables is not None else (
        schema_catalog.agent_variables(section)
        if section in schema_catalog.AGENT_CODES else ())
    sections |= {schema_catalog.agent_of(schema_catalog.SECOND_JOB[name])
                 for name in names if name in schema_catalog.SECOND_JOB}
    return _SECTION_PASSAGE.sub(
        lambda found: found["body"] if found["section"] in sections else "",
        str(text))


# Added (2026-11-12, reference payload): the rules of the reference payload
# are in their own prompt file. prompt_with_reference() puts them into the
# fill prompt of a fill whose evidence holds the payload. section-fill.md
# does not change, so a fill with no reference keeps the prompt bytes of
# before.
REFERENCE_PROMPT = HERE / "prompts" / "section-fill-reference.md"
_FIRST_SECTION_MARK = re.compile(r"^<!-- section: ", re.M)


# Added (2026-11-12, section 10): the rules of the primary card of a
# second-job variable are in their own prompt file too. Only a fill whose
# evidence holds the primary card gets them, so the prompt of each of the
# nine other agents keeps its bytes.
PRIMARY_PROMPT = HERE / "prompts" / "section-fill-second-job.md"


def prompt_with_primary(text: str) -> str:
    """The fill prompt text with the passage of the primary card (Added
    2026-11-12, section 10), at the place of the reference passage."""
    passage = PRIMARY_PROMPT.read_text(encoding="utf-8")
    found = _FIRST_SECTION_MARK.search(str(text))
    if found is None:
        return str(text) + passage
    return str(text)[:found.start()] + passage + str(text)[found.start():]


def prompt_with_procedure(text: str) -> str:
    """The fill prompt text with the procedure block after its first
    paragraph (Added 2026-11-14, Fill procedure). A text with one
    paragraph gets the block at its end."""
    block = FILL_PROCEDURE_PROMPT.read_text(encoding="utf-8").strip("\n")
    first, gap, rest = str(text).partition("\n\n")
    if not gap:
        return str(text).rstrip("\n") + "\n\n" + block + "\n"
    return first + "\n\n" + block + "\n\n" + rest


def prompt_with_reference(text: str) -> str:
    """The fill prompt text with the reference passage (Added 2026-11-12,
    reference payload). The passage goes after the paragraphs about the
    evidence, before the first passage of one section. A text with no
    section passage gets it at its end."""
    passage = REFERENCE_PROMPT.read_text(encoding="utf-8")
    found = _FIRST_SECTION_MARK.search(str(text))
    if found is None:
        return str(text) + passage
    return str(text)[:found.start()] + passage + str(text)[found.start():]


class ValueFreeRequestLog:
    """Append only request metadata already sanitized by readiness_chat."""

    # CHANGED (2026-10-01, B4b items 27 and 28): "variables" (the variables
    # that the request submitted or repaired, by name) and
    # "last_request_notice" (true on the request that carried the notice).
    # Only the observer of a variable session writes them. Owner,
    # 2026-10-01: "why dont we specify which variable was proposed? rather
    # than variable: IND".
    # CHANGED (2026-10-08, s-start-speed): "prep_seconds" and
    # "sign_in_seconds", on the row of request 1 of a session only
    # (readiness_chat.start_fields): the seconds from the start of the
    # session (or the Enter of an [s] message) to the send of request 1, and
    # the seconds of the sign-in. Ages of steps, never a value.
    _FIELDS = (
        "request_no", "status", "incomplete_reason", "input_tokens",
        "output_tokens", "reasoning_tokens", "cached_tokens", "tool_calls",
        "outcomes", "empty_reply", "elapsed_seconds", "error_type",
        "variables", "last_request_notice", "prep_seconds",
        "sign_in_seconds",
    )

    def __init__(self, path: Path | str, *, agent: str, variable: str,
                 section: str, attempt_id: str,
                 output_root: Path | str) -> None:
        self.path = Path(path)
        self.output_root = Path(output_root)
        self.agent = agent
        self.variable = variable
        self.section = section
        self.attempt_id = attempt_id
        self.records = 0

    def __call__(self, record: Mapping[str, Any]) -> None:
        entry = {
            "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
            "agent": self.agent,
            "section": self.section,
            "variable": self.variable,
            "attempt_id": self.attempt_id,
        }
        entry.update({key: record.get(key) for key in self._FIELDS
                      if key in record})
        _assert_confined_output(self.path, self.output_root)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        _assert_confined_output(self.path, self.output_root)
        # CHANGED (2026-10-03, hotfix): the open tries again while the
        # system holds the file (file_retry.append), as _atomic_json does.
        # The owner's correction of 2026-10-03: "Retry the request-log
        # append with the same file retry as _atomic_json (OneDrive
        # locks)."
        file_retry.append(self.path, _canonical_json(entry) + "\n")
        self.records += 1


def prompt_cache_key(survey_id: Any, variable: str) -> str:
    """The stable prompt cache key of one survey and variable.

    CHANGED (2026-09-29, prompt cache): the key holds the survey id and the
    variable name only, never a data value. It has at most 64 characters.
    """
    text = re.sub(r"[^A-Za-z0-9._-]+", "_", f"gld-{survey_id}-{variable}")
    return text[:64]


def set_prompt_cache_key(runner: Any, key: str) -> None:
    """Give the key to a runner that can send it. Other runners ignore it."""
    setter = getattr(runner, "set_prompt_cache_key", None)
    if callable(setter):
        setter(key)


# CHANGED (2026-10-01, B4a item 2): the gateway errors. Owner (the
# investigation fixes 1 and 2, approved with "yes approve"): "A 429, 500,
# 502, 503 or 504, a connection error or a timeout is saved as an
# interruption, not as a model failure, so the rerun repeats the
# interrupted fill by itself."
gateway_fault = readiness_chat.gateway_fault


def set_server_retries(runner: Any, count: int) -> None:
    """Give the server retries to a runner that can use them (Added
    2026-10-01, B4a item 2). Other runners ignore them."""
    setter = getattr(runner, "set_server_retries", None)
    if callable(setter):
        setter(count)


def set_wait_hook(runner: Any, tell: Callable[..., None]) -> None:
    """Give the runner a wait hook that tells the live line which request
    is in flight: ``tell(waiting=n)`` at the start of request n and
    ``tell(waiting=0)`` at its end. Other runners ignore it.

    Added (2026-10-03, hotfix). Owner, 2026-10-03: "its been checking the
    find result for 10 minutes now.. whsts goin gon". The live line then
    says "waiting for the gateway, request N, m:ss"."""
    setter = getattr(runner, "set_wait_hook", None)
    if callable(setter):
        setter(lambda number: tell(waiting=number))


# CHANGED (2026-10-08, s-start-speed): the start steps of a session, which
# the live line names with their running seconds until request 1
# (run_common._LiveLine, ``phase``). Owner report, 2026-10-08: "5 minutes
# later, it just showed EDU educat 7 talk wwaiting for the gateway, request
# 1". card_conversation.talk adds the step of the card before them.
PREPARING_SESSION = "preparing the session"
SIGNING_IN = "signing in"
PREPARING_REQUEST = "preparing the request"
# The one plain line of a sign-in that passes SIGN_IN_HINT_SECONDS.
SIGN_IN_HINT = ("The WB sign-in is slow or waiting. Look for a Microsoft "
                "sign-in window (Alt+Tab).")
SIGN_IN_HINT_SECONDS = 20


def build_signed_in(build: Callable[..., Any], tell: Callable[..., None],
                    started: float, *args: Any, **kwargs: Any) -> Any:
    """Build the runner of a session, which signs in, under the start step
    SIGNING_IN, and then tell PREPARING_REQUEST.

    Added (2026-10-08, s-start-speed). When the build takes more than
    SIGN_IN_HINT_SECONDS, ``tell`` gets the notice SIGN_IN_HINT once, from a
    watcher thread, while the build still waits. A fast build tells no
    notice. ``started`` is the start of the session on
    readiness_chat.start_clock; the runner counts the prep_seconds of
    request 1 from it (set_prep_start). A custom runner ignores it."""
    tell(phase=SIGNING_IN)
    done = threading.Event()

    def hint() -> None:
        if not done.wait(SIGN_IN_HINT_SECONDS):
            tell(notice=SIGN_IN_HINT)

    threading.Thread(target=hint, name="sign-in-hint", daemon=True).start()
    try:
        runner = build(*args, **kwargs)
    finally:
        done.set()
    setter = getattr(runner, "set_prep_start", None)
    if callable(setter):
        setter(started)
    tell(phase=PREPARING_REQUEST)
    return runner


def _interruption(error: BaseException) -> dict[str, str]:
    """The receipt fields of a gateway error, or {} for another error
    (Added 2026-10-01, B4a item 2)."""
    fault = gateway_fault(error)
    if fault is None:
        return {}
    return {"interruption": "gateway", "gateway_status": fault}


def _receipt_status(error: BaseException) -> str:
    """"interrupted" for a Ctrl-C or a gateway error, else "failed"."""
    if isinstance(error, KeyboardInterrupt) or gateway_fault(error) is not None:
        return "interrupted"
    return "failed"


def _read_profile_schema(names: Sequence[str]) -> dict[str, Any]:
    """CHANGED (2026-10-07, small [s] context): a column is a string with
    its description. It was an enum of ``names``. ColumnProfileStore.read
    refuses a name that is no column and names it."""
    del names  # a column names any column; the store checks each name
    return {
        "name": "read_column_profiles",
        "description": (
            "Read cached profiles for exact columns in the approved assembled dataset."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"columns": {"type": "array", "minItems": 1,
                                           "maxItems": 50, "uniqueItems": True,
                                           "items": {"type": "string",
                                                     "minLength": 1,
                                                     "description":
                                                         COLUMN_DESCRIPTION}}},
            "required": ["columns"],
            "additionalProperties": False,
        },
    }


def _questionnaire_tool_schemas(document_ids: Sequence[str], *,
                                image: bool = False) -> list[dict[str, Any]]:
    """The two PDF tools. CHANGED (2026-10-02, document access): ``image``
    (the page form "once") adds the optional boolean ``image`` to
    read_questionnaire_pages and says what a page read sends."""
    ids = list(document_ids)
    if not ids:
        return []
    schemas = [
        {
            "name": "search_questionnaire",
            # CHANGED (2026-11-12, document search): the ranked hits, the
            # pattern and the lines of a hit. The numbers come from the
            # constants.
            "description": (
                "Search the text layers of allowlisted questionnaire PDFs. "
                "Give query, pattern, or both. query holds words: the pages "
                "that hold every word come back in page order. When no page "
                "holds every word, the pages that hold the most words come "
                "back first, each marked as a partial match with the words "
                "it holds. pattern is a regular expression, matched on each "
                "line with no case; use it for a question number or a code, "
                "for example ^Q12\\b. Each hit gives the page, the line "
                f"numbers of at most {SEARCH_PAGE_MATCHES} matched lines, and "
                f"those lines (marked {SEARCH_LINE_MARK}) with "
                f"{FILE_SEARCH_AROUND} lines before and after each. "
                "Use read_questionnaire_pages to inspect exact source pages."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "minLength": 1,
                              "maxLength": MAX_QUERY_CHARS},
                    "pattern": {"type": "string", "minLength": 1,
                                "maxLength": MAX_PATTERN_CHARS},
                    "document_ids": {"type": "array", "minItems": 1,
                                     "uniqueItems": True,
                                     "items": {"type": "string", "enum": ids}},
                    "max_results": {"type": "integer", "minimum": 1,
                                    "maximum": MAX_SEARCH_RESULTS},
                },
                "required": [],
                "additionalProperties": False,
            },
        },
        {
            "name": "read_questionnaire_pages",
            "description": (
                "Read and attach exact pages from one allowlisted questionnaire PDF."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "document_id": {"type": "string", "enum": ids},
                    "pages": {"type": "array", "minItems": 1,
                              "maxItems": MAX_PAGES_PER_READ,
                              "uniqueItems": True,
                              "items": {"type": "integer", "minimum": 1}},
                },
                "required": ["document_id", "pages"],
                "additionalProperties": False,
            },
        },
    ]
    if image:
        pages = schemas[1]
        pages["description"] = (
            "Read exact pages of one listed PDF. A page with good text comes "
            "back as text. A page whose text is missing or incomplete comes "
            "back as text and as an attached image. With image true, each "
            "page comes back as an attached image only. Each page is read "
            "once per session in each form, and the reads of a session stop "
            f"at about {FILE_READ_BUDGET_CHARS:,} characters.")
        pages["input_schema"]["properties"]["image"] = {"type": "boolean"}
    return schemas


def _file_tool_schema(file_ids: Sequence[str]) -> dict[str, Any]:
    """The file tool. CHANGED (2026-10-01, B4a items 9 to 11): the optional
    search, sheet and part. The description takes its numbers from the
    constants, so a prompt cannot drift from the code."""
    return {
        "name": FILE_TOOL,
        "description": (
            "Read one listed questionnaire file that is not a PDF, such as a "
            "sheet, a Word file or a text file. With search, it returns only "
            "the rows that hold every word of the search text, with "
            f"{FILE_SEARCH_AROUND} rows before and after each, at most "
            f"{FILE_SEARCH_MATCHES} matches. A search is always allowed, and "
            "part is then ignored. Without search, it returns one part of the "
            f"text of at most {FILE_PART_CHARS:,} characters; part 2 and on "
            "hold the rest, and sheet reads one sheet of a workbook. Each part "
            "is read once per session, and the whole-file reads of a session "
            f"stop at about {FILE_READ_BUDGET_CHARS:,} characters. Cite the "
            "file as page 1."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "document_id": {"type": "string", "enum": list(file_ids)},
                "search": {"type": "string", "minLength": 1,
                           "maxLength": MAX_QUERY_CHARS},
                "sheet": {"type": "string", "minLength": 1},
                "part": {"type": "integer", "minimum": 1},
            },
            "required": ["document_id"],
            "additionalProperties": False,
        },
    }


@dataclass(frozen=True)
class SessionResult:
    proposal_path: Path
    proposal: dict[str, Any]
    validation: dict[str, Any]
    usage: dict[str, Any]
    message: str = SAVED_MESSAGE


class VariableAgentSession:
    """Run and persist one schema-valid proposal for a payload task."""

    # CHANGED (2026-10-01, B4b item 28): the request limit of the session.
    # The lines that name the limit read it, so a subclass sets its own.
    REQUEST_LIMIT = MAX_MODEL_REQUESTS_PER_ATTEMPT
    # True when the session adds the last-request notice (the module text
    # LAST_REQUEST_NOTICE) to its last allowed request. Decision B4b-D19.
    LAST_REQUEST_NOTICE = True
    # CHANGED (2026-10-02, benchmarks): True when the session can get the
    # benchmark tools. The lstatus session can; a fill slot and the generic
    # variable session cannot (the fill gives its slots its own tools).
    BENCHMARKS = False

    def __init__(
        self,
        *,
        shared_payload: Mapping[str, Any],
        task_payload: Mapping[str, Any],
        questionnaire_paths: Mapping[str, Path | str],
        categorical_profiles: Any,
        proposal_path: Path | str,
        request_log_path: Path | str,
        attempt_id: str,
        runner_factory: Callable[..., Any] | None = None,
        proposal_session_factory: Callable[..., Any] | None = None,
        output_root: Path | str,
        agent_name: str = GENERIC_AGENT_NAME,
        system_prompt: str | None = None,
        allowed_row_units: Iterable[str] | None = None,
        review_feedback: str | None = None,
        column_loader: Callable[[], Mapping[str, Sequence[Any]]] | None = None,
        prior_attempt: Mapping[str, Any] | None = None,
        status: Callable[..., None] | None = None,
        questionnaire_extract: Mapping[str, Any] | None = None,
        documents: Any = None,
        start_steps: bool = True,
        batch_proposals: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        # The live line of the caller: ``status(action=...)`` names the
        # current tool call, ``status(tokens=...)`` counts one model reply.
        self.status = status
        # CHANGED (2026-10-08, s-start-speed): the start of the session and
        # its first start step. A fill slot (start_steps False) signs in to
        # nothing and tells no start step.
        self._start_steps = start_steps
        self._prep_started = readiness_chat.start_clock()
        if start_steps:
            self._tell(phase=PREPARING_SESSION)
        # CHANGED (2026-10-02, document access): the document list of
        # document_access (a DocumentSet). None keeps shared["questionnaires"].
        self.documents = documents
        # CHANGED (2026-09-29, questionnaire read): the questionnaire items
        # of the first read. With an extract, the opening message holds it
        # as text and the full PDFs are not attached. The page tools stay.
        self.questionnaire_extract = (dict(questionnaire_extract)
                                      if questionnaire_extract is not None
                                      else None)
        self.shared_payload = dict(shared_payload)
        # The earlier proposal with its counts and checker findings, for the
        # one automatic revision. It holds no respondent value.
        self.prior_attempt = (dict(prior_attempt)
                              if prior_attempt is not None else None)
        self.task_payload = dict(task_payload)
        variable = self.task_payload.get("variable")
        if not isinstance(variable, str) or not variable:
            raise SectionSessionError("The variable task has no variable identity")
        # ``tool_schema`` applies the active-schema allowlist before any model
        # call.  Keep the runtime-owned identity for all later dispatch checks.
        proposal_transport.tool_schema(variable)
        if (not isinstance(agent_name, str)
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}",
                                    agent_name)):
            raise SectionSessionError("The variable agent name is invalid")
        self.variable = variable
        self.agent_name = agent_name
        if review_feedback is not None:
            review_feedback = str(review_feedback).strip()
            # CHANGED (2026-10-27, the card agent): no length cap. Owner,
            # 2026-10-26: "Don't add a check on what I'm saying."
            if not review_feedback:
                raise SectionSessionError(
                    "Review feedback must not be blank"
                )
        self.review_feedback = review_feedback
        expected_revision = self.task_payload.get("input_revision")
        if expected_revision != self.shared_payload.get("input_revision"):
            raise SectionSessionError("The variable task and shared payload revisions differ")
        shared_pointer = self.task_payload.get("shared_payload")
        shared_sha = (shared_pointer.get("sha256")
                      if isinstance(shared_pointer, Mapping) else None)
        actual_shared_sha = _payload_artifact_sha256(
            self.shared_payload, "shared payload"
        )
        if (not isinstance(shared_pointer, Mapping)
                or shared_pointer.get("ref") != "shared-section.json"
                or not isinstance(shared_sha, str)
                or not re.fullmatch(r"[0-9a-f]{64}", shared_sha)
                or shared_sha != actual_shared_sha):
            raise SectionSessionError(
                "The variable task does not identify this shared payload"
            )
        survey = self.shared_payload.get("survey")
        survey_id = survey.get("id") if isinstance(survey, Mapping) else None
        scope = self.shared_payload.get("scope")
        row_unit = scope.get("row_unit") if isinstance(scope, Mapping) else None
        assigned = self.shared_payload.get("assigned_variables")
        shared_dependencies = self.shared_payload.get("approved_dependencies")
        task_dependencies = self.task_payload.get("approved_dependencies")
        if not isinstance(survey_id, str) or not survey_id:
            raise SectionSessionError("The shared payload has no survey identity")
        if row_unit not in {"person", "person_period", "household", "survey"}:
            raise SectionSessionError("The variable task has an invalid row unit")
        if allowed_row_units is not None and row_unit not in set(allowed_row_units):
            raise SectionSessionError(
                f"The {variable} task requires one of its supported row units"
            )
        if self.task_payload.get("survey_id") != survey_id \
                or self.task_payload.get("section") != self.shared_payload.get("section") \
                or not isinstance(assigned, list) or variable not in assigned:
            raise SectionSessionError("The variable task does not match its shared payload")
        if not isinstance(shared_dependencies, Mapping) \
                or task_dependencies != shared_dependencies:
            raise SectionSessionError(
                "The variable task and shared payload dependencies differ"
            )
        dependency_revisions: dict[str, str] = {}
        for name, identity in shared_dependencies.items():
            if (not isinstance(name, str) or not name
                    or not isinstance(identity, Mapping)
                    or set(identity) != {
                        "survey_id", "input_revision", "shared_payload_sha256",
                        "result_revision", "approval_scope",
                    }
                    or identity.get("survey_id") != survey_id
                    or identity.get("input_revision") != expected_revision
                    or not isinstance(identity.get("shared_payload_sha256"), str)
                    or not re.fullmatch(
                        r"[0-9a-f]{64}", identity["shared_payload_sha256"]
                    )
                    or not isinstance(identity.get("result_revision"), str)
                    or not re.fullmatch(
                        r"[0-9a-f]{64}", identity["result_revision"]
                    )
                    or identity.get("approval_scope") != "complete"):
                raise SectionSessionError(
                    "The shared payload has an invalid dependency approval"
                )
            dependency_revisions[name] = identity["result_revision"]
        columns = self.shared_payload.get("columns")
        if not isinstance(columns, list):
            raise SectionSessionError("The shared payload has no assembled column inventory")
        categorical_pointer = self.shared_payload.get("categorical_profiles")
        categorical_sha = (
            categorical_pointer.get("sha256")
            if isinstance(categorical_pointer, Mapping) else None
        )
        if (not isinstance(categorical_profiles, Mapping)
                or not isinstance(categorical_pointer, Mapping)
                or categorical_pointer.get("ref") != "categorical-profiles.json"
                or not isinstance(categorical_sha, str)
                or not re.fullmatch(r"[0-9a-f]{64}", categorical_sha)
                or _payload_artifact_sha256(
                    categorical_profiles, "categorical profile cache"
                ) != categorical_sha):
            raise SectionSessionError(
                "The categorical profile cache does not match the shared payload"
            )
        if categorical_profiles.get("survey_id") != survey_id:
            raise SectionSessionError(
                "The categorical profile cache belongs to a different survey"
            )
        if categorical_profiles.get("input_revision") != expected_revision:
            raise SectionSessionError(
                "The categorical profile cache belongs to a different input revision"
            )
        # CHANGED (2026-10-02, document access): the page form "once", and
        # with a document list its holder and the attached PDFs.
        self._holder = (documents.holder() if documents is not None
                        else self.shared_payload)
        # CHANGED (2026-10-17, codebook map): with no questionnaire file,
        # the fill reads the variable blocks of the codebooks, as the find
        # does (DocumentSet.codebook_maps). A survey with a questionnaire
        # has none, so its fill keeps its tools.
        codebook_maps = getattr(documents, "codebook_maps", None)
        if not isinstance(codebook_maps, Mapping):
            codebook_maps = None
        questionnaire_tools = QuestionnaireToolProvider(
            self._holder, questionnaire_paths, page_form="once",
            attached=documents.attached if documents is not None else None,
            block_maps=codebook_maps or None,
            map_folder=getattr(documents, "map_folder", None) if codebook_maps else None,
            # CHANGED (2026-11-12, document search): the saved page texts.
            text_folder=page_text_index.folder_beside(
                getattr(documents, "map_folder", None)),
        )
        questionnaire_tools.progress = lambda text: self._tell(action=text)
        manifest = questionnaire_tools.manifest
        self._document_names = {
            str(item.get("id")): Path(item["ref"]).name
            for item in [*manifest, *questionnaire_tools.file_manifest]
            if isinstance(item.get("ref"), str)
        }
        self.questionnaire_tools = questionnaire_tools
        # Compatibility for callers that already inspect or patch the library.
        self.questionnaires = questionnaire_tools.library
        self.profiles = ColumnProfileStore(columns, categorical_profiles)
        # CHANGED (2026-10-01, column index): the opening holds the column
        # index of the find in place of the full column list. Owner,
        # 2026-10-01: "ahh so i mean by columns, i was referring to the
        # fields.. yes, i think we should do that". The agent reads a full
        # profile with read_column_profiles. The payload files do not change.
        import questionnaire_extract  # noqa: PLC0415 - it imports this module

        self.column_index = questionnaire_extract.column_index(
            self.shared_payload, categorical_profiles)
        # CHANGED (2026-10-01, B4b item 14): the find or extract whose page
        # texts count for a quote of the recode label rule. A fill sets it
        # to its find after its slots exist; the rule reads it at call time.
        self._label_find = self.questionnaire_extract
        self.proposal_path = Path(proposal_path)
        self.acceptance_path = self.proposal_path.with_name(ACCEPTANCE_RECEIPT)
        self.output_root = Path(output_root)
        _assert_confined_output(self.proposal_path, self.output_root)
        _assert_confined_output(self.acceptance_path, self.output_root)
        _assert_confined_output(Path(request_log_path), self.output_root)
        self.repair_attempts = 0
        # The error count of the submission and of each failed repair.
        self._error_counts: list[int] = []
        # The last safe check message, for a plain failure reason.
        self.last_check_message: str | None = None
        self.submission_attempted = False
        # CHANGED (2026-10-27, check audit): the flag talk_budget is gone. It
        # was True in a slot of the card talk, which had no budget of one
        # submission and two repairs. Now no slot has that budget: a new
        # submission is allowed while the slot has no accepted proposal, and
        # a repair while a draft waits. The progress rule (_failure_progress)
        # and the stop after three requests with no progress hold for the
        # fill and for the talk. Owner, 2026-10-26: "Stop being so anal."
        # The lowest error count and the fault locations of the failed
        # submissions and repairs: of the fill, or of the current message of
        # the talk (new_message starts them again).
        self._talk_lowest: int | None = None
        self._talk_faults: set[tuple[str, ...]] = set()
        self.consecutive_no_progress = 0
        self.observed_requests = 0
        self._request_made_progress = False
        self._request_stalled = False
        self._evidence_reads: set[tuple[Any, ...]] = set()
        self.no_valid_path_remaining = False
        self.request_audit_failed = False
        self.proposal_persisted = False
        self.accepted_persisted = False
        self._accepted_proposal: dict[str, Any] | None = None
        self._accepted_validation: dict[str, Any] | None = None
        # CHANGED (2026-10-06, Escape stops one variable): True when the
        # person stopped this variable during the fill (a fill slot only,
        # SectionFillSession.stop_variable). The slot is then closed.
        self.stopped_by_person = False
        # CHANGED (2026-10-01, B4b items 27 and 28): the variables that the
        # current request submitted or repaired, the number of the request
        # that carries the last-request notice, and (on a fill slot) whether
        # the current call runs during that request.
        self._request_variables: list[str] = []
        self._notice_request: int | None = None
        self._last_request = False

        output = self.task_payload.get("output")
        proposal_schema = output.get("schema") if isinstance(output, Mapping) else None
        if not isinstance(proposal_schema, Mapping):
            raise SectionSessionError(
                "The variable task has no exact output schema"
            )

        factory = proposal_session_factory or getattr(
            proposal_transport, "ProposalDraftSession", None
        )
        if factory is None:
            raise SectionSessionError("The proposal repair transport is unavailable")
        # CHANGED (2026-10-26, cards at the end): the names whose proposal
        # pin may be DRAFT come from the trusted context of the payload
        # (run_common._batch_dependency_context): the assigned variables of
        # tier 1, as before, and the deferred dependencies of an agent
        # payload of the whole run. run_common imports this module, so the
        # import is here.
        import run_common  # noqa: PLC0415

        try:
            batch_context = run_common._batch_dependency_context(self.shared_payload)
        except run_common.RunError as error:
            raise SectionSessionError(str(error)) from None
        self.draft = factory(
            expected_variable=variable,
            available_columns=list(self.profiles.names),
            proposal_schema=proposal_schema,
            expected_input_revision=expected_revision,
            expected_shared_payload_sha256=shared_sha,
            expected_survey_id=survey_id,
            expected_row_unit=row_unit,
            questionnaire_documents=questionnaire_page_counts(self._holder),
            require_questionnaire_evidence=bool(
                isinstance(self.task_payload.get("questionnaire_requirements"), Mapping)
                and self.task_payload["questionnaire_requirements"].get("policy")
                    == "required_if_available"
                and self.task_payload["questionnaire_requirements"].get("available")
                and (manifest or questionnaire_tools.file_ids)
            ),
            expected_dependency_revisions=dependency_revisions,
            **({
                "allowed_batch_variables": list(
                    batch_context["allowed_batch_variables"]),
                "deferred_dependencies": [
                    name for name in batch_context["deferred_dependencies"]
                    if name != variable and name not in dependency_revisions],
                "batch_proposals": batch_proposals,
            } if batch_context else {}),
            # CHANGED (2026-10-01, B4b item 14): the recode label rule.
            semantic_check=self._label_problems,
        )
        # CHANGED (2026-11-14, the check at submit): the draft gets the
        # render of the card check, with the column types of the shared
        # payload (_construction_check). A construction fault then comes
        # back as repair_required in the same turn.
        self._check_inputs = {
            "expected_variable": variable,
            "available_columns": list(self.profiles.names),
            "expected_survey_id": survey_id, "expected_row_unit": row_unit,
            "expected_input_revision": expected_revision,
            "expected_shared_payload_sha256": shared_sha,
            "proposal_schema": proposal_schema}
        try:
            self.draft.construction_check = self._construction_check
        except AttributeError:
            pass
        # Added (2026-11-15, the column types): the draft gives a text
        # weight source the key conversion, and a code the type of its
        # column, with the column types of the shared payload
        # (proposal_transport._match_column_types).
        try:
            self.draft.column_types = override_rules.column_kinds(self.shared_payload)
        except AttributeError:
            pass
        # CHANGED (2026-10-05, the subnatid1 rule "code - name"): code writes
        # the "<code> - <name>" targets of a subnatid1 recode, and refuses a
        # copy of a code column with names. Owner, 2026-10-05: "ok add it in
        # the next things to do".
        if variable in code_name.VARIABLES:
            self.draft.code_rule = self._code_name_rule

        repair_schema = getattr(proposal_transport, "repair_tool_schema", None)
        if repair_schema is None:
            raise SectionSessionError("The proposal repair tool schema is unavailable")
        # CHANGED (2026-10-01, B3, R4): a period key is not hidden.
        self.crosstab = (
            CrossTabulator(self.profiles, column_loader, hidden_row_keys(scope))
            if column_loader is not None else None
        )
        # CHANGED (2026-10-04, summarize_by): the summary tool comes with the
        # cross-tab, so the lstatus session gets it too.
        self.summary = (ColumnSummary(self.crosstab)
                        if self.crosstab is not None else None)
        # CHANGED (2026-10-04, checks): count_where and household_check come
        # with the cross-tab. Owner, 2026-10-04: "ok do 1 and 2".
        self.checks = (data_checks.DataChecks(self.crosstab, self.shared_payload,
                                              self.output_root)
                       if self.crosstab is not None else None)
        # CHANGED (2026-10-02, benchmarks): the benchmark tools of a run that
        # asked the benchmark questions (None in a direct call and a slot).
        # CHANGED (2026-10-03, compare): a session of one card binds its card
        # (_benchmark_card), so the comparison tools read its result.
        self.benchmark_tools = benchmark_tools.for_session(
            self.output_root, variables=[variable], documents=documents,
            column_loader=column_loader, profiles=self.profiles,
            questionnaire_tools=questionnaire_tools,
            card=self._benchmark_card()) if self.BENCHMARKS else None
        self.tools = [
            _read_profile_schema(self.profiles.names),
            *self.questionnaire_tools.tool_schemas(),
            *([_crosstab_schema(self.profiles.names)]
              if self.crosstab is not None else []),
            *([_summary_schema(self.profiles.names)]
              if self.summary is not None else []),
            # CHANGED (2026-10-04, temporary variables): make_variable comes
            # with the cross-tab.
            *([_make_schema(self.profiles.names)]
              if self.crosstab is not None else []),
            # CHANGED (2026-10-04, checks).
            *(self.checks.schemas() if self.checks is not None else []),
            *(self.benchmark_tools.schemas()
              if self.benchmark_tools is not None else []),
            proposal_transport.tool_schema(variable),
            repair_schema([variable]),
        ]
        # CHANGED (2026-10-03, compare): a subclass keeps a part of the tools
        # here, before the prompt is rendered, so the prompt names only the
        # tools of the session (_session_tools).
        self.tools = self._session_tools(self.tools)
        readiness_chat.assert_no_gated_tools(self.tools)
        self.request_logger = ValueFreeRequestLog(
            request_log_path, agent=agent_name,
            section=str(self.shared_payload.get("section")), variable=variable,
            attempt_id=attempt_id, output_root=self.output_root,
        )
        build = runner_factory or readiness_chat.build_runner
        if system_prompt is None:
            system_prompt = GENERIC_PROMPT.read_text(encoding="utf-8")
        # CHANGED (2026-10-01, B2 new constructions, stage 3): L4, the prompt
        # names read_questionnaire_file only when the request offers it.
        # CHANGED (2026-10-08, s-start-speed): the build is the sign-in start
        # step (build_signed_in), except in a fill slot.
        arguments = ("company", prompt_for_tools(system_prompt, self.tools),
                     self.tools, self.dispatch)
        if self._start_steps:
            self.runner = build_signed_in(
                build, self._tell, self._prep_started, *arguments,
                observer=self._observe_request)
        else:
            self.runner = build(*arguments, observer=self._observe_request)
        set_prompt_cache_key(self.runner, prompt_cache_key(survey_id, variable))
        # CHANGED (2026-10-01, B4a item 2): one retry of a server error.
        set_server_retries(self.runner, session_limits.SERVER_RETRIES)
        # CHANGED (2026-10-03, hotfix): the wait line of a request in flight.
        set_wait_hook(self.runner, self._tell)
        configure_limits = getattr(self.runner, "configure_limits", None)
        if not callable(configure_limits):
            raise SectionSessionError(
                "The model runner does not expose the required request limit."
            )
        try:
            configure_limits(
                max_requests=self.REQUEST_LIMIT,
                should_stop=self.should_stop,
            )
        except (TypeError, ValueError) as error:
            raise SectionSessionError(
                "The model runner refused the required request limit."
            ) from error
        # Added (2026-11-12, session record): every step of this session
        # goes to its transcript file. It changes no request. A fill slot
        # has no runner of its own and gets no file.
        self.transcript = talk_transcript.record_session(
            self.runner, self.output_root, agent=agent_name,
            session_id=attempt_id, survey_id=survey_id,
            section=self.shared_payload.get("section"), system=arguments[1],
            tools=self.tools, request_limit=self.REQUEST_LIMIT)
        self._queue_questionnaires()
        self._initial_text = self._opening_text()

    def _benchmark_card(self) -> "benchmark_tools.CardBinding | None":
        """The card that the comparison tools of this session read, or None.

        Added (2026-10-03, compare). A fill and a variable session have no
        card. A session of one card (the [s] conversation and the comparison
        of the lstatus card) returns its binding."""
        return None

    def _session_tools(self, tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The tools that this session offers, from all the tools of a
        variable session. The runner and the prompt get this list.

        Added (2026-10-03, compare). A variable session keeps every tool.
        A subclass can keep fewer tools. CHANGED (2026-10-27, check audit):
        benchmark_compare.CompareSession, which kept the comparison tools
        only, is gone."""
        return tools

    def _label_problems(self, proposal: Mapping[str, Any]) -> list:
        """The faults of the recode label rule in one proposal (B4b item
        14). The rule reads the observed codes of the recoded column and
        the texts of each cited page."""
        construction = proposal.get("construction")
        column = construction.get("source_id") \
            if isinstance(construction, Mapping) else None
        if not isinstance(column, str) or column not in self.profiles.names:
            return []
        return source_labels.problems(
            proposal, {column: self.profiles.observed_labels(column)},
            self._label_texts)

    def _code_name_rule(self, proposal: Mapping[str, Any]) -> tuple[Any, Any]:
        """The rule "code - name" of subnatid1 (code_name.apply), with the
        observed labels of the source column. Added (2026-10-05)."""
        construction = proposal.get("construction")
        column = construction.get("source_id") \
            if isinstance(construction, Mapping) else None
        observed = (self.profiles.observed_labels(column)
                    if isinstance(column, str) and column in self.profiles.names
                    else None)
        return code_name.apply(proposal, observed)

    def _label_texts(self, document_id: str, page: int) -> list[str]:
        """The page text of one cited page and the find or extract texts of
        that page. A page that cannot be read gives []."""
        import questionnaire_extract  # noqa: PLC0415 - it imports this module

        try:
            texts = [self.questionnaire_tools.page_text(document_id, page) or ""]
        except Exception:  # noqa: BLE001 - an unreadable page has no text
            return []
        return texts + questionnaire_extract.page_texts(
            self._label_find, document_id, page)

    def _queue_questionnaires(self) -> None:
        """Attach the full PDFs, unless the opening holds an extract."""
        if self.questionnaire_extract is not None:
            return
        attachments = self.questionnaire_tools.full_attachments()
        if attachments:
            self.runner.queue_documents(attachments)

    def _opening_text(self) -> str:
        """The opening message. The parts that do not change come first.

        CHANGED (2026-09-29, prompt cache): the shared payload, the task and
        the extract come first, and the prior attempt and the feedback come
        last. A revision then starts with the same text as the first
        attempt, so the gateway can reuse its prompt cache.

        CHANGED (2026-10-01, column index): the shared payload part holds
        ``column_index`` (questionnaire_extract.column_index: name, label,
        storage, distinct, value_labels, and ``columns_total``) in place of
        the full ``columns`` list. Owner, 2026-10-01: "ahh so i mean by
        columns, i was referring to the fields.. yes, i think we should do
        that". Every other key of the shared payload stays. The part order
        does not change, and the index does not change between a first
        attempt and its revision, so the prompt cache rule still holds.
        """
        shared = {key: value for key, value in self.shared_payload.items()
                  if key != "columns"}
        shared["column_index"] = self.column_index
        parts: list[tuple[str, Any]] = [
            ("message_type", "harmonization_specialist_task"),
            ("agent", self.agent_name),
            ("shared_payload", shared),
            ("variable_task", self.task_payload),
        ]
        if self.questionnaire_extract is not None:
            parts.append(("questionnaire_extract", self.questionnaire_extract))
        if self.prior_attempt is not None:
            parts.append(("prior_attempt", self.prior_attempt))
        if self.review_feedback is not None:
            parts.append(("human_review_feedback", self.review_feedback))
        return "{" + ",".join(
            json.dumps(key) + ":" + _canonical_json(value)
            for key, value in parts) + "}"

    def _construction_check(self, proposal: Mapping[str, Any]) -> str | None:
        """The reason of a construction fault that the card check finds, or
        None.

        Added (2026-11-14, the check at submit). The render is the render
        of the card check (proposal_runtime.prepare_submission), with the
        column types of the shared payload and the same render_required
        rule. Only a fault with a reason in fixed words
        (proposal_runtime.construction_reason) refuses. Another error
        passes, because this session has no crosswalk and no household
        period, and the card check then decides as before."""
        if proposal.get("status") == "unresolved":
            return None
        import proposal_runtime  # noqa: PLC0415
        import run_common  # noqa: PLC0415

        try:
            proposal_runtime.prepare_submission(
                {"variable": self._check_inputs["expected_variable"],
                 "proposal": dict(proposal)},
                approved_dependencies={},
                column_types=run_common._column_types(self.shared_payload),
                render_required=True, **self._check_inputs)
        except proposal_runtime.ProposalConstructionError as error:
            return getattr(error, "reason", None)
        except Exception:  # noqa: BLE001 - the card check decides as before
            return None
        return None

    def _repair_required(self, error: BaseException) -> bool:
        kind = getattr(proposal_transport, "ProposalRepairRequired", ())
        return isinstance(error, kind) if kind else False

    @staticmethod
    def _override_declined(error: BaseException) -> bool:
        """True when the person kept the rules of the override question
        (Added 2026-11-04, the override question)."""
        kind = getattr(proposal_transport, "OverrideDeclined", ())
        return isinstance(error, kind) if kind else False

    def _declined_reply(self, error: BaseException) -> str:
        """The answer of a submission after a no to the override question:
        override_declined with the plain texts of the kept rules. A no is
        progress, so the agent can send the closest form that keeps the
        rules. Added (2026-11-04, the override question)."""
        self._made_progress()
        self._refresh_valid_path()
        return _canonical_json(error.reply())

    def _accepted_reply(self, validation: Mapping[str, Any]) -> str:
        """The answer of an accepted submission or repair. CHANGED
        (2026-11-04, the override question): after a yes it names the
        overridden rules in ``overridden``, by their notes."""
        reply = {
            "status": "accepted", "variable": self.variable,
            "revision": getattr(self.draft, "revision", None),
            "schema_valid": bool(validation.get("schema_valid")),
        }
        granted = getattr(self.draft, "override_granted", None) or []
        if granted:
            reply["overridden"] = [str(entry.get("note")) for entry in granted]
        return _canonical_json(reply)

    @staticmethod
    def _repair_reply(error: BaseException) -> str:
        response = {
            "status": "repair_required",
            "base_revision": getattr(error, "base_revision", None),
            # ProposalRepairRequired is deliberately constructed from local
            # validator metadata only; it never carries the rejected value.
            "detail": str(error),
        }
        locations = getattr(error, "locations", None)
        if locations is not None:
            response["locations"] = locations
        return _canonical_json(response)

    def _repair_allowed(self) -> bool:
        """A repair is allowed while a draft waits that did not pass.

        CHANGED (2026-10-27, the card agent): in the talk a repair is
        allowed while a draft waits. CHANGED (2026-10-27, check audit): in
        the fill too. It allowed the first repair, and a second one only
        after a repair that left fewer errors (MAX_REPAIRS)."""
        return bool(getattr(self.draft, "has_draft", False)) and not bool(
            getattr(self.draft, "is_valid", False))

    def _note_check_failure(self, error: BaseException) -> None:
        count = getattr(error, "error_count", 1)
        self._error_counts.append(count if isinstance(count, int) else 1)
        message = " ".join(str(error).split())
        # CHANGED (2026-11-14, card text has no limit): the whole message.
        # The card shows it, and it was cut at 300 characters.
        self.last_check_message = message or None
        errors = self._error_counts[-1]
        self._tell(action=f"repairing {errors:,} error{'' if errors == 1 else 's'}")

    def _failure_progress(self, error: BaseException) -> bool:
        """The progress rule for one failed submission or repair.

        Added (2026-10-27, the card agent) as _talk_progress. The failure is
        progress in two cases: its error count is below the lowest count of
        the message, or its count is the same and its set of fault locations
        is new in the message. Every other failure is no progress. Code
        reads no word for this rule. So the same fault three times in a row
        stops the message (MAX_CONSECUTIVE_NO_PROGRESS).

        CHANGED (2026-10-27, check audit): the fill uses the same rule, and
        its counts cover the whole fill. Before, a failed submission and an
        allowed failed repair of the fill counted as progress. The error
        count of a reference fault is the number of faults
        (schema_catalog.ProposalReferenceError.count), with no cap."""
        count = self._error_counts[-1] if self._error_counts else 1
        faults = tuple(sorted(str(item) for item in
                              (getattr(error, "locations", None) or ())))
        lowest = self._talk_lowest
        progress = (lowest is None or count < lowest
                    or (count == lowest and faults not in self._talk_faults))
        if lowest is None or count < lowest:
            self._talk_lowest = count
        self._talk_faults.add(faults)
        return progress

    def new_message(self) -> None:
        """A new message of the person in the talk: the slot starts its
        submission state and its draft again, unless it saved a proposal.
        Added (2026-10-27, the card agent)."""
        if self.proposal_persisted or self.accepted_persisted:
            return
        self.submission_attempted = False
        self.repair_attempts = 0
        self._error_counts = []
        self.no_valid_path_remaining = False
        self._talk_lowest = None
        self._talk_faults = set()
        draft = self.draft
        if hasattr(draft, "_draft") and hasattr(draft, "_validation"):
            draft._draft = None
            draft._validation = None

    def _tell_tokens(self, record: Mapping[str, Any]) -> None:
        """Report the tokens of one reply, and its cached tokens above zero."""
        cached = record.get("cached_tokens")
        extra = ({"cached": cached} if isinstance(cached, int)
                 and not isinstance(cached, bool) and cached > 0 else {})
        self._tell(tokens=sum(value for value in (
            record.get("input_tokens"), record.get("output_tokens"))
            if isinstance(value, int) and not isinstance(value, bool)), **extra)

    def _tell(self, **fields: Any) -> None:
        """Report to the live line. A failed report never stops the session."""
        if self.status is None:
            return
        try:
            self.status(**fields)
        except Exception:  # noqa: BLE001 - the live line is only a display
            pass

    def _action_words(self, name: str, arguments: Mapping[str, Any]) -> str:
        """The tool call in plain words: names and page numbers only."""
        if name == "search_questionnaire":
            return "searching the questionnaire"
        if name == "read_column_profiles":
            return "reading column profiles"
        if name == CROSSTAB_TOOL:
            asked = arguments.get("columns")
            names = [str(item) for item in asked if self._shown_name(item)] \
                if isinstance(asked, list) else []
            return "cross-tabulating " + (" × ".join(names) or "columns")
        if name == SUMMARY_TOOL:
            # CHANGED (2026-10-04, summarize_by): column names only.
            shown = [str(arguments.get(key)) for key in ("column", "by")
                     if self._shown_name(arguments.get(key))]
            return "summarizing " + (" by ".join(shown) or "a column")
        if name == MAKE_TOOL:
            # CHANGED (2026-10-04, temporary variables): the new name and
            # the source column only.
            try:
                made = temporary_name(arguments.get("name"))
            except GroupingRefused:
                made = "a temporary variable"
            source = arguments.get("from")
            return f"making {made}" + (
                f" from {source}" if str(source) in self.profiles.names else "")
        if name == CLASSIFICATION_TOOL:
            column = arguments.get("column")
            shown = str(column) if str(column) in self.profiles.names else "a column"
            return f"testing the codes of {shown}"
        checks = getattr(self, "checks", None)
        if checks is not None and checks.handles(name):
            # CHANGED (2026-10-04, checks): the names that the session
            # knows, and no value.
            return checks.action_words(name, arguments)
        if name == route_chain.SKIP_TOOL:
            names = [str(arguments.get(key)) for key in ("question", "given")
                     if str(arguments.get(key)) in self.profiles.names]
            return "counting who answered " + (" by ".join(names) or "a column")
        if name in {"read_questionnaire_pages", FILE_TOOL}:
            document = self._document_names.get(
                str(arguments.get("document_id")), "a questionnaire")
            if name == FILE_TOOL:
                # CHANGED (2026-10-01, B4a items 9 and 10): a search and a
                # later part have their own words. The live line never shows
                # the search text.
                part = arguments.get("part")
                if arguments.get("search") is not None:
                    return f"searching {document}"
                if isinstance(part, int) and not isinstance(part, bool) \
                        and part > 1:
                    return f"reading part {part} of {document}"
                return f"reading {document}"
            pages = arguments.get("pages")
            pages = [page for page in pages if isinstance(page, int)
                     and not isinstance(page, bool)] if isinstance(pages, list) else []
            if not pages:
                return f"reading {document}"
            import progress  # noqa: PLC0415

            return f"reading pages {progress.page_ranges(pages)} of {document}"
        bench = getattr(self, "benchmark_tools", None)
        if bench is not None and bench.handles(name):
            return bench.action_words(name, arguments)
        return "checking the proposal"

    def _shown_name(self, name: Any) -> bool:
        """True for a column name or a temporary variable of the session:
        the live line shows such a name and no other text (Added
        2026-10-04, temporary variables)."""
        crosstab = getattr(self, "crosstab", None)
        return str(name) in self.profiles.names or (
            crosstab is not None and str(name) in crosstab.temporary)

    # CHANGED (2026-10-27, check audit): _repair_failed_reply is gone. Its
    # reply "The allowed proposal repairs did not pass local validation"
    # ended a slot after the last allowed repair. A failed repair now gets
    # the repair reply, and the progress rule counts it.

    def _made_progress(self) -> None:
        self._request_made_progress = True

    def _made_no_progress(self) -> None:
        self._request_stalled = True

    def _evidence_read_key(
        self, name: str, arguments: Mapping[str, Any]
    ) -> tuple[Any, ...]:
        """Return the semantic identity of one successful evidence read.

        Models sometimes repeat the same inexpensive-looking tool call after a
        refusal.  Those calls still create another billed request, so only a
        previously unseen profile selection, questionnaire search, or page
        selection counts as progress.  Sorting set-like arguments prevents a
        caller from evading the breaker by merely reordering columns or pages.
        """
        if name == "read_column_profiles":
            columns = arguments.get("columns")
            return (name, *sorted(str(item) for item in columns))
        if name == CROSSTAB_TOOL:
            # CHANGED (2026-10-04, temporary variables): a temporary
            # variable counts with its definition, and the groupings count.
            columns = arguments.get("columns")
            return (name, *sorted(self.crosstab.identity(item) for item in columns),
                    _canonical_json(arguments.get("groupings") or {}))
        if name == "search_questionnaire":
            query = " ".join(str(arguments.get("query", "")).split()).casefold()
            document_ids = arguments.get("document_ids")
            if document_ids is None:
                document_ids = self.questionnaire_tools.document_ids
            max_results = arguments.get("max_results", 12)
            # CHANGED (2026-11-12, document search): a search with a
            # pattern is a different read. A call with no pattern keeps the
            # key of before.
            pattern = arguments.get("pattern")
            return (
                name,
                query,
                tuple(sorted(str(item) for item in document_ids)),
                int(max_results),
                *(() if pattern is None else (str(pattern),)),
            )
        if name == SUMMARY_TOOL:
            # CHANGED (2026-10-04, summarize_by): one key per (column, by,
            # bands). The call passed its checks, so the cut points are
            # numbers.
            bands = arguments.get("bands")
            return (name, str(arguments.get("column")),
                    self.crosstab.identity(arguments.get("by")),
                    tuple(float(cut) for cut in bands or ()))
        if name == route_chain.SKIP_TOOL:
            return (name, str(arguments.get("question", "")),
                    str(arguments.get("given", "")))
        if name == CLASSIFICATION_TOOL:
            return (name, str(arguments.get("classification", "")),
                    str(arguments.get("column", "")), str(arguments.get("width")),
                    str(arguments.get("documented_version")))
        if name == "read_questionnaire_pages":
            pages = arguments.get("pages")
            # CHANGED (2026-10-02, document access): a text read and an
            # image read of one page are two reads.
            return (
                name,
                str(arguments.get("document_id", "")),
                tuple(sorted(int(page) for page in pages)),
                bool(arguments.get("image")),
            )
        if name == "read_blocks":
            return (
                name,
                str(arguments.get("document_id", "")),
                tuple(sorted(set(arguments.get("block_ids", [])))),
            )
        raise SectionSessionError("Unknown evidence read")

    def _record_evidence_read(
        self, name: str, arguments: Mapping[str, Any]
    ) -> None:
        """Count a new successful evidence read as progress exactly once."""
        self._record_evidence_key(self._evidence_read_key(name, arguments))

    def _record_evidence_key(self, key: tuple[Any, ...]) -> None:
        """A new key is progress; a known key is no progress."""
        if key in self._evidence_reads:
            self._made_no_progress()
            return
        self._evidence_reads.add(key)
        self._made_progress()

    def _crosstab_call(self, arguments: Mapping[str, Any]) -> str:
        """One cross_tabulate_columns call. A refusal is one plain line and
        no progress.

        CHANGED (2026-10-04, temporary variables): the fill and the
        variable session share it, and it passes "groupings"."""
        try:
            result = _canonical_json(self.crosstab.table(
                arguments.get("columns"), arguments.get("groupings")))
        except CrossTabRefused as refusal:
            self._made_no_progress()
            return _canonical_json({"status": "refused", "reason": str(refusal)})
        self._record_evidence_read(CROSSTAB_TOOL, arguments)
        return result

    def _make_call(self, arguments: Any) -> str:
        """One make_variable call. The variable stays in the memory of the
        cross-tab of this session. A refusal is one plain line and no
        progress; a new definition of a name is progress.

        Added (2026-10-04, temporary variables). The request log keeps the
        tool name only, as for every tool."""
        replaced = isinstance(arguments, Mapping) and _safe_temporary_name(
            arguments.get("name")) in self.crosstab.temporary
        try:
            variable = make_temporary(self.crosstab, arguments)
        except CrossTabRefused as refusal:
            self._made_no_progress()
            return _canonical_json({"status": "refused", "reason": str(refusal)})
        self._record_evidence_key((MAKE_TOOL, variable.name, variable.definition))
        return _canonical_json({"status": "replaced" if replaced else "made",
                                **variable.described(), "rule": TEMPORARY_RULE})

    def _summary_call(self, arguments: Any) -> str:
        """One summarize_by call. A refusal is one plain line and no
        progress; an answer is progress once per (column, by, bands).

        Added (2026-10-04, summarize_by). The fill and the variable session
        share it."""
        try:
            result = _canonical_json(self.summary.summarize(arguments))
        except CrossTabRefused as refusal:
            self._made_no_progress()
            return _canonical_json({"status": "refused", "reason": str(refusal)})
        self._record_evidence_read(SUMMARY_TOOL, arguments)
        return result

    def _check_call(self, name: str, arguments: Any) -> str:
        """One count_where or household_check call. A refusal is one plain
        line and no progress; an answer is progress once per new request
        (its inputs, the definition of a temporary variable and the
        revision of an approved result count).

        Added (2026-10-04, checks). Owner, 2026-10-04: "ok do 1 and 2". The
        fill and the variable session share it."""
        try:
            answer, key = self.checks.call(name, arguments)
        except (CrossTabRefused, data_checks.CheckRefused) as refusal:
            self._made_no_progress()
            return _canonical_json({"status": "refused", "reason": str(refusal)})
        self._record_evidence_key(key)
        return _canonical_json(answer)

    def _questionnaire_call(
        self, name: str, arguments: Mapping[str, Any]
    ) -> str | ToolResult:
        """One questionnaire tool call, with its progress.

        CHANGED (2026-10-01, B4a items 9 and 10): the file tool gets the
        number of the current request, because the transport reports a
        request after its tool calls. A fresh read records the key of the
        provider: a new search or a new part is progress, and a repeat is
        not. A refusal and an "already read" reply are no progress.

        CHANGED (2026-10-02, benchmarks): a call on an official report counts
        against the report budget of the benchmark tools. Past the budget it
        gets one refusal and no progress, and a search with no document ids
        searches the other PDFs only."""
        bench = getattr(self, "benchmark_tools", None)
        if bench is not None:
            refusal, arguments = bench.report_gate(name, arguments)
            if refusal is not None:
                self._made_no_progress()
                return refusal
        if name == "read_questionnaire_pages":
            # CHANGED (2026-10-02, document access): a page read is progress
            # when it read a page that the chain had not read in that form.
            pages = self.questionnaire_tools.read_pages(
                arguments, request=self.observed_requests + 1)
            if pages.fresh:
                self._record_evidence_read(name, arguments)
            else:
                self._made_no_progress()
            return pages.reply
        if name == "read_blocks":
            blocks = self.questionnaire_tools.read_blocks(
                arguments, request=self.observed_requests + 1)
            if blocks.fresh:
                self._record_evidence_read(name, arguments)
            else:
                self._made_no_progress()
            return blocks.reply
        if name == "search_questionnaire":
            # CHANGED (2026-11-12, document search): a search that code
            # refused (a bad pattern) is no progress.
            found = self.questionnaire_tools.search(arguments)
            if found.get("status") == "refused":
                self._made_no_progress()
            else:
                self._record_evidence_read(name, arguments)
            return _canonical_json(found)
        if name != FILE_TOOL:
            result = self.questionnaire_tools.dispatch(name, arguments)
            self._record_evidence_read(name, arguments)
            return result
        read = self.questionnaire_tools.file_read(
            arguments, request=self.observed_requests + 1)
        if read.fresh:
            self._record_evidence_key((FILE_TOOL, *read.key))
        else:
            self._made_no_progress()
        return read.reply

    def _benchmark_call(self, name: str, arguments: Mapping[str, Any]) -> str:
        """One call of a benchmark tool. A new answer is progress once; a
        refusal and a repeat are no progress (Added 2026-10-02,
        benchmarks)."""
        reply, key = self.benchmark_tools.dispatch(name, arguments)
        if key is None:
            self._made_no_progress()
        else:
            self._record_evidence_key(key)
        return reply

    def _refresh_valid_path(self) -> None:
        if self.accepted_persisted:
            self.no_valid_path_remaining = True
            return
        # CHANGED (2026-10-27, the card agent): the talk allows a new
        # submission while the slot has no accepted proposal.
        # CHANGED (2026-10-27, check audit): the fill allows it too, so a
        # slot with no accepted proposal always has a path. The stop after
        # three requests with no progress and the request limit end it. A
        # failed request audit keeps the slot closed.
        self.no_valid_path_remaining = bool(getattr(self, "request_audit_failed", False))

    def should_stop(self) -> bool:
        """Stop at acceptance, exhaustion, three stalls, or the hard cap."""
        return (
            self.proposal_persisted
            or self.no_valid_path_remaining
            or self.consecutive_no_progress >= MAX_CONSECUTIVE_NO_PROGRESS
            or self.observed_requests >= self.REQUEST_LIMIT
        )

    def stop_words(self) -> str:
        """The requests of a session with no accepted proposal and the rule
        that stopped it, with no data value, for example "3 requests (it
        stopped after 3 requests with no progress)" (Added 2026-10-04,
        lstatus fix A2, F13)."""
        count = self.observed_requests
        requests = f"{count:,} request{'' if count == 1 else 's'}"
        if self.consecutive_no_progress >= MAX_CONSECUTIVE_NO_PROGRESS:
            rule = (f"it stopped after {MAX_CONSECUTIVE_NO_PROGRESS} requests "
                    "with no progress")
        elif count >= self.REQUEST_LIMIT:
            rule = f"it used its {self.REQUEST_LIMIT}-request limit"
        elif not self.submission_attempted:
            rule = "it sent no submission"
        elif self.no_valid_path_remaining:
            rule = "its submission and repairs did not pass the check"
        else:
            rule = "it ended its turn with no valid proposal"
        return f"{requests} ({rule})"

    def _observe_request(self, record: Mapping[str, Any]) -> None:
        """Persist one audit row and update the consecutive-stall breaker."""
        self.observed_requests += 1
        self._tell_tokens(record)
        outcomes = record.get("outcomes")
        stalled_outcome = (
            isinstance(outcomes, Sequence)
            and not isinstance(outcomes, (str, bytes))
            and any(item in {"failed", "malformed", "cut_off"}
                    for item in outcomes)
        )
        # CHANGED (2026-10-03, hotfix, verifier round 2): a failed request
        # that goes once more (server_retry, from the transport) is not a
        # request with no progress. Before, the third such row stopped the
        # session, and the stop refused the retry. The owner's correction
        # of 2026-10-03: "give each request its own server retry (one retry
        # per request, inside the request ceiling)".
        retried = (record.get("status") == "error"
                   and record.get("server_retry") is True)
        if ((record.get("status") == "error" and not retried)
                or stalled_outcome
                or (record.get("status") == "incomplete" and not outcomes)):
            self._request_stalled = True
        if self._request_made_progress:
            self.consecutive_no_progress = 0
        elif self._request_stalled:
            self.consecutive_no_progress += 1
        self._request_made_progress = False
        self._request_stalled = False
        # CHANGED (2026-10-01, B4b item 27): the line names the variables
        # that the request submitted or repaired. Owner, 2026-10-01: "why
        # dont we specify which variable was proposed? rather than variable:
        # IND". CHANGED (2026-10-01, B4b item 28): the line of the request
        # that carried the last-request notice says so.
        entry = {**record, "variables": list(self._request_variables)}
        entry.pop("server_retry", None)
        if self._notice_request is not None \
                and self.observed_requests == self._notice_request:
            entry["last_request_notice"] = True
        self._request_variables = []
        try:
            self.request_logger(entry)
        except Exception:
            # The transport deliberately isolates observer failures. Record the
            # local state here so its next request is still stopped and run()
            # cannot report success without a complete request audit.
            self.request_audit_failed = True
            self.no_valid_path_remaining = True
            raise
        self._queue_last_request_notice(record)
        if self.accepted_persisted:
            return

    def _open_variables(self) -> list[str]:
        """The variable of the session when it has no saved proposal and is
        not closed, else []. Added (2026-10-01, B4b item 28)."""
        if self.proposal_persisted or self.no_valid_path_remaining:
            return []
        return [self.variable]

    def _queue_last_request_notice(self, record: Mapping[str, Any]) -> None:
        """Queue the last-request notice for the next request when that
        request is the last one that the session is allowed.

        Added (2026-10-01, B4b item 28). Owner, 2026-10-01: "yes, i agree. i
        also want a note in the card saying submitted on the last allowe
        request of the fill". The check runs after every call of the reply
        of request REQUEST_LIMIT - 1, so it reads the state that the last
        request starts from. A request that failed (B4a's server retry
        sends it again) gets no notice. The notice goes only when the runner
        says that it queued it (``queue_note``); a runner with no hook gets
        none (decision B4b-D19)."""
        if (not self.LAST_REQUEST_NOTICE
                or self.observed_requests != self.REQUEST_LIMIT - 1
                or record.get("status") == "error"
                or not record.get("tool_calls")
                or not self._open_variables()
                or self.should_stop()):
            return
        queue = getattr(self.runner, "queue_note", None)
        if not callable(queue):
            return
        try:
            queued = queue(LAST_REQUEST_NOTICE)
        except Exception:  # noqa: BLE001 - a runner that refuses gets none
            queued = False
        if queued is True:
            self._notice_request = self.REQUEST_LIMIT

    def _note_request_variable(self, variable: str) -> None:
        """Count one variable of a submit or repair call for the request log
        (B4b item 27), once per request."""
        if variable not in self._request_variables:
            self._request_variables.append(variable)

    def _during_notice_request(self) -> bool:
        """True when the current call runs during the request that carries
        the last-request notice (B4b item 28)."""
        return self._last_request or (
            self._notice_request is not None
            and self.observed_requests == self._notice_request - 1)

    def _persist_accepted(
        self,
        proposal: Mapping[str, Any],
        validation: Mapping[str, Any],
    ) -> None:
        """Cross the durable acceptance boundary inside the tool dispatch."""
        if self.accepted_persisted:
            return
        accepted = dict(proposal)
        checked = dict(validation)
        _atomic_json(self.proposal_path, accepted, root=self.output_root)
        # Stop model traffic as soon as the proposal rename succeeds. If the
        # receipt write then fails, run() reports failure while preserving the
        # proposal instead of falsely reporting a complete acceptance.
        self.proposal_persisted = True
        self._accepted_proposal = accepted
        self._accepted_validation = checked
        self.no_valid_path_remaining = True
        receipt = {
            "schema_version": "1.0",
            "status": "accepted",
            "variable": self.variable,
            "proposal": {
                "ref": self.proposal_path.name,
                "sha256": _sha256(self.proposal_path),
            },
            "validation": checked,
            "accepted_at_utc": datetime.now(timezone.utc).isoformat(),
        }
        # CHANGED (2026-10-01, B4b item 28): a proposal that the session
        # accepts during the request with the last-request notice says so,
        # and its card shows it in NOTES. Owner, 2026-10-01: "i also want a
        # note in the card saying submitted on the last allowe request of
        # the fill".
        if self._during_notice_request():
            receipt["last_request_notice"] = True
        # Added (2026-11-04, the override question): the receipt lists each
        # override of the proposal. A yes in this submission writes the
        # answer of the person as override.json in this attempt first, and
        # each entry points to it. An entry that code added back from the
        # receipt of the card keeps its pointer. A failed write of the
        # answer leaves the receipt with the entries that code added back
        # only; the proposal keeps its limitation.
        overrides = self._override_entries()
        if overrides:
            receipt["overrides"] = overrides
        # Added (2026-11-15, the column types): what code changed in the
        # types of the proposal. The card shows it in NOTES.
        changes = getattr(self.draft, "column_type_changes", None)
        if changes:
            receipt["column_types"] = [dict(item) for item in changes]
        _atomic_json(self.acceptance_path, receipt, root=self.output_root)
        self.accepted_persisted = True
        # CHANGED (2026-10-02, benchmarks): comparison.json of a variable of
        # benchmark_tools.COMPARISONS, for the COMPARE block of the card. A
        # failed write leaves the card with no COMPARE block; the accepted
        # proposal stays.
        bench = getattr(self, "benchmark_tools", None)
        if bench is not None:
            try:
                bench.save(self.variable, self.proposal_path.parent,
                           self.output_root, accepted)
            except Exception:  # noqa: BLE001 - the card shows no comparison
                pass
        # CHANGED (2026-10-08, category thesaurus): the record of the
        # thesaurus lookup of this variable, with the changes of the submit
        # call (thesaurus.USED_FILE). A failed write leaves no record; the
        # accepted proposal stays.
        record = getattr(self, "thesaurus_record", None)
        if record is not None:
            try:
                _atomic_json(self.proposal_path.parent / thesaurus.USED_FILE,
                             thesaurus.used(record, getattr(
                                 self, "thesaurus_changes", ())),
                             root=self.output_root)
            except Exception:  # noqa: BLE001 - the proposal stays
                pass
        # CHANGED (2026-11-12, reference payload): the match record of a
        # variable with a reference entry, beside the proposal
        # (reference_payload.MATCH_NAME). A failed write leaves no record;
        # the accepted proposal stays.
        entry = getattr(self, "reference_entry", None)
        # CHANGED (2026-11-12, section 10): a second-job variable has the
        # primary card as its reference, and the record of that card
        # (reference_payload.PRIMARY_NAME) goes beside the proposal, so its
        # card can flag a primary card that changed after.
        primary = getattr(self, "primary_entry", None)
        if isinstance(entry, Mapping):
            try:
                survey_name, year = self.reference_survey
                _atomic_json(
                    self.proposal_path.parent / reference_payload.MATCH_NAME,
                    reference_payload.match_record(
                        entry, getattr(self, "reference_match", None),
                        self._reference_target, variable=self.variable,
                        reference_survey=survey_name, reference_year=year,
                        lead=(reference_payload.PRIMARY_LEAD
                              if entry is primary else None)),
                    root=self.output_root)
            except Exception:  # noqa: BLE001 - the proposal stays
                pass
        if isinstance(primary, Mapping):
            try:
                _atomic_json(
                    self.proposal_path.parent / reference_payload.PRIMARY_NAME,
                    reference_payload.primary_record(self.variable, primary),
                    root=self.output_root)
            except Exception:  # noqa: BLE001 - the proposal stays
                pass

    def _reference_target(self, name: str) -> dict[str, Any] | None:
        """The profile of one column of assembled.dta in the form of the
        match record, or None for a name that is no column (Added
        2026-11-12, reference payload)."""
        try:
            found = self.profiles.read([name])
        except SectionSessionError:
            return None
        return reference_payload.small_profile(
            found["columns"][0], found["categories"].get(name))

    def _override_entries(self) -> list[dict[str, Any]]:
        """The override entries of the receipt of this acceptance: the
        entries of a yes, with the pointer to override.json that this call
        writes, then the entries that code added back. Added (2026-11-04,
        the override question)."""
        draft = self.draft
        granted = list(getattr(draft, "override_granted", None) or [])
        kept = [dict(entry) for entry in getattr(draft, "override_kept", None) or []]
        record = getattr(draft, "override_record", None)
        entries: list[dict[str, Any]] = []
        if granted and isinstance(record, Mapping):
            path = self.proposal_path.parent / override_rules.RECORD_NAME
            try:
                _atomic_json(path, record, root=self.output_root)
                entries = override_rules.with_answer(
                    granted, attempt_id=self.proposal_path.parent.name,
                    sha256=_sha256(path))
            except Exception:  # noqa: BLE001 - the proposal keeps its limitation
                entries = []
        return entries + kept

    @staticmethod
    def _stopped_reply() -> str:
        return _canonical_json({
            "status": "stopped",
            "reason": (
                "The session has reached its acceptance or no-progress "
                "boundary; no further tool call was executed."
            ),
        })

    def dispatch(self, name: str, arguments: Mapping[str, Any]) -> str | ToolResult:
        if self.should_stop():
            return self._stopped_reply()
        self._tell(action=self._action_words(name, arguments))
        if name == "read_column_profiles":
            result = _canonical_json(self.profiles.read(arguments.get("columns")))
            self._record_evidence_read(name, arguments)
            return result
        if name == CROSSTAB_TOOL and self.crosstab is not None:
            return self._crosstab_call(arguments)
        if name == SUMMARY_TOOL and self.summary is not None:
            return self._summary_call(arguments)
        # CHANGED (2026-10-04, temporary variables).
        if name == MAKE_TOOL and self.crosstab is not None:
            return self._make_call(arguments)
        # CHANGED (2026-10-04, checks).
        if self.checks is not None and self.checks.handles(name):
            return self._check_call(name, arguments)
        if self.questionnaire_tools.handles(name):
            return self._questionnaire_call(name, arguments)
        # CHANGED (2026-10-02, benchmarks): the benchmark tools.
        if self.benchmark_tools is not None and self.benchmark_tools.handles(name):
            return self._benchmark_call(name, arguments)
        if name == proposal_transport.TOOL_NAME:
            # CHANGED (2026-10-01, B4b item 27): the request log names the
            # variable of this call.
            self._note_request_variable(self.variable)
            # CHANGED (2026-10-27, the card agent): the talk allows a new
            # submission. CHANGED (2026-10-27, check audit): the fill too.
            # It refused a second submission with "This attempt already used
            # its one complete proposal submission."
            self.submission_attempted = True
            # CHANGED (2026-10-08, category thesaurus): a slot of a fill that
            # offered thesaurus_changes takes the argument out before the
            # envelope check, which allows only variable and proposal. A
            # malformed list or item is dropped, and the submission goes on.
            # Another session keeps the envelope rule of before.
            if getattr(self, "thesaurus_offered", False):
                arguments, self.thesaurus_changes = thesaurus.take_changes(
                    arguments)
            # CHANGED (2026-11-12, reference payload): a slot of a fill with
            # a reference payload takes reference_match out in the same way.
            # It never refuses: the match record is made after the proposal
            # is accepted, and a bad value gives the record "not given".
            if getattr(self, "reference_offered", False):
                arguments, self.reference_match = reference_payload.take_match(
                    arguments)
            try:
                proposal, validation = self.draft.submit(arguments)
            except Exception as error:
                # Added (2026-11-04, the override question): the person kept
                # the rules of the question. The agent gets
                # override_declined, and the answer counts as progress.
                if self._override_declined(error):
                    return self._declined_reply(error)
                if self._repair_required(error):
                    self._note_check_failure(error)
                    # CHANGED (2026-10-27, the card agent): the talk counts
                    # a failed submission by its progress rule.
                    # CHANGED (2026-10-27, check audit): the fill too. A
                    # failed submission of the fill always counted as
                    # progress.
                    if self._failure_progress(error):
                        self._made_progress()
                    else:
                        self._made_no_progress()
                    self._refresh_valid_path()
                    return self._repair_reply(error)
                self._refresh_valid_path()
                raise
            try:
                self._persist_accepted(proposal, validation)
            except Exception:
                self._refresh_valid_path()
                raise
            return self._accepted_reply(validation)
        if name == getattr(proposal_transport, "REPAIR_TOOL_NAME",
                           "repair_variable_proposal"):
            # CHANGED (2026-10-01, B4b item 27): the request log names the
            # variable of this call.
            self._note_request_variable(self.variable)
            # CHANGED (2026-10-27, the card agent): the talk has no repair
            # budget. The two checks below still refuse a repair with no
            # draft that waits. CHANGED (2026-10-27, check audit): the fill
            # has none too. It refused with "No proposal repair is left. A
            # second repair is allowed only when the first one left fewer
            # errors."
            # CHANGED (2026-11-12, patch of the card proposal): a draft with
            # the proposal of the card (a card talk) takes a patch of that
            # proposal with no draft that waits. The transport then reads
            # base_revision and refuses a stale one (StalePatch below).
            has_base = bool(getattr(self.draft, "has_base", False))
            if not has_base and (not self.submission_attempted or not bool(
                    getattr(self.draft, "has_draft", False))):
                self._made_no_progress()
                self._refresh_valid_path()
                return _canonical_json({
                    "status": "refused",
                    "reason": "There is no invalid submitted draft to repair.",
                })
            if bool(getattr(self.draft, "is_valid", False)):
                self._made_no_progress()
                self._refresh_valid_path()
                return _canonical_json({
                    "status": "refused",
                    "reason": "The submitted proposal is already valid and cannot be changed.",
                })
            self.repair_attempts += 1
            try:
                proposal, validation = self.draft.repair(arguments)
            except Exception as error:
                # Added (2026-11-04, the override question), as for a
                # submission.
                if self._override_declined(error):
                    return self._declined_reply(error)
                # Added (2026-11-12, patch of the card proposal): a stale
                # base_revision changes nothing and is no progress.
                if isinstance(error, getattr(proposal_transport, "StalePatch", ())):
                    self._made_no_progress()
                    self._refresh_valid_path()
                    return _canonical_json({"status": "refused",
                                            "reason": str(error)})
                if self._repair_required(error):
                    self._note_check_failure(error)
                    # CHANGED (2026-10-27, the card agent): in the talk the
                    # draft waits for the next repair, and the progress rule
                    # of the talk counts the failure.
                    # CHANGED (2026-10-27, check audit): the fill too. The
                    # fill ended the slot after the last allowed repair
                    # ("repair_failed").
                    if self._failure_progress(error):
                        self._made_progress()
                    else:
                        self._made_no_progress()
                    self._refresh_valid_path()
                    return self._repair_reply(error)
                self._refresh_valid_path()
                raise
            try:
                self._persist_accepted(proposal, validation)
            except Exception:
                self._refresh_valid_path()
                raise
            return self._accepted_reply(validation)
        # CHANGED (2026-10-02, document access): one refusal that names the
        # tools of the session, and no progress.
        self._made_no_progress()
        return unknown_tool_reply(self.tools)

    def _rehydrate(self) -> str:
        if bool(getattr(self.draft, "has_draft", False)) and not bool(
                getattr(self.draft, "is_valid", False)):
            raise StateRecoveryBlocked(
                "The gateway lost this session while an invalid proposal draft "
                "was held in memory; nothing was saved. Start the specialist again."
            )
        if bool(getattr(self.draft, "is_valid", False)):
            # The accepted proposal lives locally.  A provider-side state loss
            # must not invite another submission or spend tokens re-reading the
            # payload and questionnaire after the local boundary was reached.
            return (
                f"A valid {self.variable} proposal is already accepted locally. Do not "
                "call any tool again; end this turn now."
            )
        # The provider lost both the text and the native files. Queue the same
        # manifest-bound documents for the fresh chain before returning the
        # self-contained opening message.
        # CHANGED (2026-10-02, document access): the lost chain took its
        # reads with it, so the reads and the progress keys start again.
        self.questionnaire_tools.forget_reads()
        self._evidence_reads.clear()
        self._queue_questionnaires()
        return self._initial_text

    def run(self) -> SessionResult:
        """Run the model turn and return its already persisted acceptance."""
        self.runner.run_turn(self._initial_text, retry_text=self._rehydrate)
        usage = dict(self.runner.usage())
        try:
            requests = int(usage.get("requests", 0))
        except (TypeError, ValueError):
            requests = -1
        if requests > self.REQUEST_LIMIT:
            # CHANGED (2026-10-01, B4b item 26): the text reads the limit.
            raise SectionSessionError(
                f"The model runner exceeded the {self.REQUEST_LIMIT}-request "
                "attempt limit."
            )
        if (self.request_audit_failed or requests < 1
                or self.request_logger.records != requests):
            raise SectionSessionError(
                "The value-free request audit is incomplete."
            )
        if (not self.accepted_persisted
                or self._accepted_proposal is None
                or self._accepted_validation is None):
            if self.proposal_persisted:
                raise SectionSessionError(
                    f"The {self.variable} proposal was saved, but its acceptance "
                    "receipt could not be completed."
                )
            reason = (f" The last local check said: {self.last_check_message}"
                      if self.last_check_message else "")
            # CHANGED (2026-10-04, lstatus fix A2, F13): the text names the
            # requests and the stop rule (stop_words). Before, a failed
            # lstatus session named neither, and its card gave no reason.
            raise SectionSessionError(
                f"The {self.variable} agent ended without a valid proposal "
                f"after {self.stop_words()}; nothing was saved." + reason
            )
        return SessionResult(
            proposal_path=self.proposal_path,
            proposal=dict(self._accepted_proposal),
            validation=dict(self._accepted_validation),
            usage=usage,
        )


# CHANGED (2026-10-05, option B): the class LstatusSession is gone. It was
# the session of the labor-status pilot loop (its prompt
# lstatus-specialist.md, the benchmark tools and the row-unit gate). lstatus
# is a slot of the LS fill now, with the same gate (LSTATUS_ROW_UNITS).


# ---------------------------------------------------------------------------
# the trim and the fill session of a section (2026-09-30, GEO section run)
# ---------------------------------------------------------------------------


def trim_evidence(
    shared_payload: Mapping[str, Any],
    categorical_profiles: Any,
    find: Mapping[str, Any],
    variables: Sequence[str],
    labor_universe: Mapping[str, Any] | None = None,
    weight_rule: Mapping[str, Any] | None = None,
    column_index: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """The evidence of the fill: the shortlisted columns and questions only.

    A shortlisted column keeps its full profile entry and its categorical
    profile. A no_source variable adds no column. The questions are the
    listed ids of ``variables``, in the order of the find. The count line
    says how many of the assembled columns the evidence shows.

    CHANGED (2026-09-30, B1 run loop): the fill of the labor-status agent
    gets the printed labor universe of the lstatus extract as
    ``labor_universe``. Spec R4: "The extract's printed labor universe goes
    into the evidence." With None the evidence has no such key, so the
    evidence of another agent does not change.

    CHANGED (2026-10-01, B4a item 8): the layout variables of the find pass
    too. Owner, 2026-10-01: "shouldnt find agent, once seeing that, just do
    an extract of that as well, i mean the excel file?" and "Yes!". SPEC.md
    item 8: "The trim passes these variables to the fill, as it passes the
    questions." Keep the relevant entries selected by the section find or
    reader, including those whose links still need reasoning by fill. Neither
    a printed name nor a suggested match is an evidence filter. Older extracts
    without column matches stay usable, including document-only LS extracts.

    CHANGED (2026-10-01, B4b item 16): ``weight_rule`` holds the facts of
    the weight rule for each candidate weight column (code_built.weight_facts).
    Owner, 2026-10-01: "compare the sums with the population of the weight's
    universe; within 10% is close". With None the evidence has no such key,
    so the evidence of every other agent does not change.

    CHANGED (2026-10-05, option B): ``column_index`` is the column index of
    the assembled dataset (questionnaire_extract.column_index: name, label,
    storage, distinct, value_labels; no data value). The LS fill gets it,
    because its find from the questionnaire read shortlists no column for
    lstatus, and lstatus needs the columns of the whole labor module. The
    lstatus session of before had the same index (db938bc). With None the
    evidence has no such key, so the evidence of every other agent does not
    change.
    """
    columns = shared_payload.get("columns")
    if not isinstance(columns, list):
        raise SectionSessionError("The shared payload has no assembled column inventory")
    store = ColumnProfileStore(columns, categorical_profiles)
    shortlist = find.get("shortlist") if isinstance(find, Mapping) else None
    if not isinstance(shortlist, Mapping):
        raise SectionSessionError("The find has no shortlist")
    names: list[str] = []
    listed: list[str] = []
    entries: dict[str, Any] = {}
    for variable in variables:
        entry = shortlist.get(variable)
        if not isinstance(entry, Mapping):
            raise SectionSessionError(f"The find has no entry for {variable}")
        entries[variable] = copy.deepcopy(dict(entry))
        if entry.get("no_source"):
            continue
        for name in entry.get("columns") or []:
            if name not in names:
                names.append(name)
        for question_id in entry.get("question_ids") or []:
            if question_id not in listed:
                listed.append(question_id)
    shown: list[Any] = []
    categories: dict[str, Any] = {}
    # ColumnProfileStore.read takes 1 to 50 distinct names.
    for start in range(0, len(names), 50):
        part = store.read(names[start:start + 50])
        shown += part["columns"]
        categories.update(part["categories"])
    questions = [copy.deepcopy(dict(question))
                 for question in find.get("questions") or []
                 if isinstance(question, Mapping)
                 and question.get("id") in listed]
    evidence = {
        "columns_shown": f"columns shown: {len(names)} of {len(store.names)}",
        "columns": shown,
        "categories": categories,
        "questions": questions,
        "shortlist": entries,
    }
    # Find already selected relevant entries for the section. Keep them even
    # when its suggested column was not shortlisted; fill can revise the link.
    layout = [copy.deepcopy(dict(item))
              for item in find.get("layout_variables") or []
              if isinstance(item, Mapping)]
    if layout:
        evidence["layout_variables"] = layout
    if labor_universe is not None:
        evidence["labor_universe"] = copy.deepcopy(dict(labor_universe))
    if weight_rule is not None:
        evidence["weight_rule"] = copy.deepcopy(dict(weight_rule))
    if column_index is not None:
        evidence["column_index"] = copy.deepcopy(dict(column_index))
    return evidence


PACKING_RULE = (
    "output_schemas has two parts. shared holds each part that is the same "
    "in the output schema of every variable. own holds the other parts of "
    "each variable. To rebuild the full output schema of a variable, copy "
    "shared. Then add each entry of own[variable].properties to properties, "
    "and add each entry of own[variable].$defs to $defs. Each other key of "
    "own[variable] replaces the key of the same name. Each $ref resolves "
    "inside the rebuilt schema. The runtime checks each proposal against "
    "the full output schema of its variable."
)
_MERGED_KEYS = ("properties", "$defs")
_ABSENT = object()


def pack_output_schemas(schemas: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """Pack the output schemas of a batch: the equal parts go once.

    Top-level keys, ``properties`` entries and ``$defs`` entries that are
    equal in every schema go in ``shared``. The rest goes in
    ``own[<variable>]``. ``unpack_output_schema`` rebuilds each schema.
    """
    variables = list(schemas)
    if not variables:
        raise SectionSessionError("There is no output schema to pack")
    shared: dict[str, Any] = {}
    own: dict[str, dict[str, Any]] = {variable: {} for variable in variables}
    keys = list(dict.fromkeys(key for variable in variables
                              for key in schemas[variable]))
    for key in keys:
        values = [schemas[variable].get(key, _ABSENT) for variable in variables]
        if key in _MERGED_KEYS and all(isinstance(value, Mapping)
                                       for value in values):
            common: dict[str, Any] = {}
            names = list(dict.fromkeys(name for value in values for name in value))
            for name in names:
                entries = [value.get(name, _ABSENT) for value in values]
                if all(entry is not _ABSENT for entry in entries) and all(
                        entry == entries[0] for entry in entries):
                    common[name] = copy.deepcopy(entries[0])
                    continue
                for variable, entry in zip(variables, entries):
                    if entry is not _ABSENT:
                        own[variable].setdefault(key, {})[name] = \
                            copy.deepcopy(entry)
            shared[key] = common
            continue
        if all(value is not _ABSENT for value in values) and all(
                value == values[0] for value in values):
            shared[key] = copy.deepcopy(values[0])
            continue
        for variable, value in zip(variables, values):
            if value is not _ABSENT:
                own[variable][key] = copy.deepcopy(value)
    return {"shared": shared, "own": own}


def unpack_output_schema(packed: Mapping[str, Any], variable: str) -> dict[str, Any]:
    """Rebuild the full output schema of one variable from the packed form."""
    own = packed["own"][variable]
    result = copy.deepcopy(dict(packed["shared"]))
    for key, value in own.items():
        if key in _MERGED_KEYS and isinstance(value, Mapping):
            merged = dict(result.get(key) or {})
            merged.update(copy.deepcopy(dict(value)))
            result[key] = merged
        else:
            result[key] = copy.deepcopy(value)
    return result


class _SlotRunner:
    """The runner of one fill slot. It never sends a request.

    The section session owns the only real runner of the batch. A slot uses
    the VariableAgentSession checks and files only.
    """

    def configure_limits(self, *, max_requests: int, should_stop: Any) -> None:
        return None

    def queue_documents(self, documents: Sequence[Any]) -> int:
        return 0

    def run_turn(self, text: str, *, retry_text: Any = None) -> str:
        raise SectionSessionError("A fill slot never sends a model request")

    def usage(self) -> dict[str, int]:
        return {"requests": 0}


@dataclass(frozen=True)
class SectionFillResult:
    """The accepted proposals and the failed variables of one fill batch.

    CHANGED (2026-10-01, B4a item 5): ``stop`` is the key of FILL_STOPS when
    the fill stopped with a variable still open, else None. ``stopped`` maps
    each variable that the stop left open to its LOGIC text
    (fill_stop_logic). Each of them is in ``failed`` too, with its reason as
    before.

    CHANGED (2026-10-06, Escape stops one variable): ``by_person`` names
    the variables that the person stopped with Escape, in batch order. Each
    of them is in ``failed`` too, with PERSON_STOP_REASON, and none is in
    ``stopped``."""

    accepted: dict[str, SessionResult]
    failed: dict[str, str]
    usage: dict[str, Any]
    attempts: dict[str, Path] = field(default_factory=dict)
    stop: str | None = None
    stopped: dict[str, str] = field(default_factory=dict)
    by_person: tuple[str, ...] = ()


class SectionFillSession(VariableAgentSession):
    # Added (2026-11-12, session record): True when the session writes a
    # session transcript (talk_transcript.record_session).
    SESSION_RECORD = True
    # Added (2026-11-14, Fill procedure): True when the prompt holds the
    # ordered steps of a batch. The card talk and the second look set it
    # to False, because they have their own steps.
    FILL_PROCEDURE = True
    """One model conversation that fills the variables of one section batch.

    Each variable has its own VariableAgentSession slot, with a runner that
    never sends a request. The slot runs every task and hash check, and it
    keeps its own draft, repair budget and acceptance files. One submit call
    is one variable, and a reply may hold several calls. The batch stops when
    every slot is closed, at the request limit, or after three requests with
    no progress.

    The class does not call the VariableAgentSession ``__init__``. It sets
    the attributes that the inherited evidence, stall and request-log
    methods read.

    CHANGED (2026-10-06, Escape stops one variable). Owner, 2026-10-06:
    "Yes, create a key to stop one variable". With ``keys`` (a key source of
    escape_keys) and ``stop_question``, the turn runs in a worker thread,
    and the main thread watches the keys. Escape calls
    ``stop_question(open_variables, stop_variable)`` in the main thread.
    stop_variable closes the slot of one open variable: the slot refuses a
    later submission or repair, the next tool reply tells the model, and the
    other slots go on. A request in flight ends, and its log row stays. A
    stop never starts a request. A Ctrl-C during the worker turn fences the
    worker (_halt), as the [s] conversation does.
    """

    # CHANGED (2026-10-08): the fill has no run_calculation. Owner,
    # 2026-10-08: "ok yes please remove that tool out of find and fill". The
    # card conversation of [s] keeps it (CardConversation.CALC_MOUNTED).
    CALC_MOUNTED = False
    # CHANGED (2026-10-27, the card agent marks): True when the output schema
    # of the opening keeps the code-only operation shapes (talk_schema). The
    # card talk sets it; the fill keeps model_schema.
    # CHANGED (2026-11-14, flag and do not block): the card talk also lists
    # the directed_only operations (runtime_operations).
    CODE_ONLY_SHAPES = False

    # CHANGED (2026-10-01, B4b item 28): the limit of a fill. The lines that
    # name the limit read it. CHANGED (2026-10-08, JOB fill of 20): __init__
    # sets the limit of each session from _request_limit(), 20 for JOB.
    REQUEST_LIMIT = MAX_FILL_REQUESTS
    # CHANGED (2026-10-01, B4b item 13): the agent name of the session, its
    # slots and its request log. A card conversation (card_conversation.py)
    # sets its own name and limit. No behavior of the fill changes.
    AGENT_NAME = FILL_AGENT_NAME

    def _request_limit(self) -> int:
        """The request limit of the fill: the fill limit of its agent
        (session_limits.fill_requests), 20 for JOB and MAX_FILL_REQUESTS
        for every other agent. Added (2026-10-08, JOB fill of 20). Owner,
        2026-10-08: "how many variables do we have for JOB? I think we
        should also incrase the request there", and the answer "20 for JOB
        only". A card conversation keeps its own limit
        (CardConversation._request_limit)."""
        return session_limits.fill_requests(self.section)

    def _prompt_text(self) -> str:
        """The system prompt text, read when the session is built.

        Added (2026-10-01, B4b item 13). A card conversation adds its own
        rules after the fill rules.

        CHANGED (2026-10-05, option B): the passages of another section are
        left out (prompt_for_section).

        CHANGED (2026-11-12, reference payload): a fill whose evidence holds
        the reference payload gets the reference passage
        (prompt_with_reference). Another fill does not get that passage.

        CHANGED (2026-11-14, Fill procedure): a fill gets the ordered
        steps of a batch (prompt_with_procedure). A card conversation
        and a second look do not get them."""
        text = FILL_PROMPT.read_text(encoding="utf-8")
        # CHANGED (2026-11-14, Fill procedure): the Fill prompt gets the
        # ordered steps of a batch after its first paragraph.
        if self.FILL_PROCEDURE:
            text = prompt_with_procedure(text)
        # CHANGED (2026-11-12, section 10): and a fill whose evidence holds
        # the primary card gets that passage first.
        if reference_payload.PRIMARY_EVIDENCE_KEY in getattr(self, "evidence", {}):
            text = prompt_with_primary(text)
        if reference_payload.EVIDENCE_KEY in getattr(self, "evidence", {}):
            text = prompt_with_reference(text)
        return prompt_for_section(text, self.section, self.variables)

    def _person_tools(self) -> list[dict[str, Any]]:
        """The gated tools of a session with a person at the keyboard.

        Added (2026-10-02, write_readme). A fill has no person at the
        keyboard, so it has none. A card conversation offers write_readme.
        """
        return []

    def _calc_person(self) -> bool:
        """Whether a person can type yes to a calculation flag. A fill has
        no person (Added 2026-10-07, calculation tool)."""
        return False

    def _calc_call(self, arguments: Any, *, ask: Any = None,
                   cancelled: Callable[[], bool] | None = None) -> str:
        """One run_calculation call. A new calculation that ran with status
        ok is progress once; a repeat, an error, a refusal, a block and a
        timeout are no progress. The answer is JSON, as every tool of the
        session answers. Added (2026-10-07, calculation tool)."""
        answer = self.calc.call(arguments, ask=ask, cancelled=cancelled)
        self._calc_progress(answer)
        return _canonical_json({"tool": CALC_TOOL, "status": answer.status,
                                "result": answer.text})

    def _calc_progress(self, answer: Any) -> None:
        if answer.key is None:
            self._made_no_progress()
        else:
            self._record_evidence_key(answer.key)

    def __init__(
        self,
        *,
        shared_payload: Mapping[str, Any],
        task_payloads: Mapping[str, Mapping[str, Any]],
        questionnaire_paths: Mapping[str, Path | str],
        categorical_profiles: Any,
        find: Mapping[str, Any],
        variables: Sequence[str],
        attempt_roots: Mapping[str, Path | str],
        request_log_path: Path | str,
        batch_id: str,
        output_root: Path | str,
        runner_factory: Callable[..., Any] | None = None,
        proposal_session_factory: Callable[..., Any] | None = None,
        review_feedback: str | None = None,
        column_loader: Callable[[], Mapping[str, Sequence[Any]]] | None = None,
        status: Callable[..., None] | None = None,
        labor_universe: Mapping[str, Any] | None = None,
        weight_rule: Mapping[str, Any] | None = None,
        documents: Any = None,
        chain_check: Mapping[str, Any] | None = None,
        column_index: bool = False,
        batch_proposals: Mapping[str, Mapping[str, Any]] | None = None,
        keys: Any = None,
        stop_question: Callable[[list[str], Callable[[str], bool]], None]
        | None = None,
        prep_started: float | None = None,
        review_feedback_at: str | None = None,
    ) -> None:
        # CHANGED (2026-10-08, s-start-speed): ``prep_started`` is the start
        # of the session on readiness_chat.start_clock (the Enter of an [s]
        # message), or None for the start of this build.
        # CHANGED (2026-10-27, the card agent marks): ``review_feedback_at``
        # is the UTC date of the note, or None for the date of this fill.
        self._review_feedback_at = (review_feedback_at
                                    if isinstance(review_feedback_at, str)
                                    and _NOTE_DATE.fullmatch(review_feedback_at)
                                    else None)
        self._prep_started = (readiness_chat.start_clock()
                              if prep_started is None else float(prep_started))
        # CHANGED (2026-10-06, Escape stops one variable): the key source and
        # the stop question of the run (None: no key is watched), the lock of
        # the slots, the stop notices that wait for the next tool reply, and
        # the fence of a Ctrl-C. They exist first, because the slots get
        # _tell below.
        self.keys = keys
        self.stop_question = stop_question
        self._stop_lock = threading.RLock()
        self._stop_notices: list[str] = []
        # CHANGED (2026-10-06, check round 1): each stopped variable and the
        # request count when a tool reply first told the model of its stop
        # (_stop_refusal).
        self._stop_told: dict[str, int] = {}
        # CHANGED (2026-10-06, check round 2): the variables whose stop
        # waits for the lock of the slots (stop_variable).
        self._stop_pending: set[str] = set()
        self._halted = False
        self._turn_running = False
        self.status = status
        # CHANGED (2026-10-08, s-start-speed): the first start step.
        self._tell(phase=PREPARING_SESSION)
        self.documents = documents
        # CHANGED (2026-10-04, routes build, addition D): the result of
        # route_chain.chain_check, the decision order of the chain, or None.
        self.chain_check = dict(chain_check) if isinstance(chain_check, Mapping) \
            else None
        names = list(dict.fromkeys(str(item) for item in variables))
        if not names:
            raise SectionSessionError("The fill batch has no variable")
        if review_feedback is not None:
            review_feedback = str(review_feedback).strip()
            # CHANGED (2026-10-27, the card agent): no length cap. Owner,
            # 2026-10-26: "Don't add a check on what I'm saying."
            if not review_feedback:
                raise SectionSessionError(
                    "Review feedback must not be blank"
                )
        self.review_feedback = review_feedback
        self.variables = names
        self.batch_id = batch_id
        self.output_root = Path(output_root)
        self.agent_name = self.AGENT_NAME
        # One slot per variable. Each slot runs the task and hash checks.
        self.slots: dict[str, VariableAgentSession] = {}
        self._batch_proposals: dict[str, Mapping[str, Any]] = copy.deepcopy(
            dict(batch_proposals or {}))
        for variable in names:
            if variable not in task_payloads or variable not in attempt_roots:
                raise SectionSessionError(
                    f"The fill batch has no task for {variable}")
            self.slots[variable] = VariableAgentSession(
                shared_payload=shared_payload,
                task_payload=task_payloads[variable],
                questionnaire_paths=questionnaire_paths,
                categorical_profiles=categorical_profiles,
                proposal_path=Path(attempt_roots[variable]) / "proposal.json",
                request_log_path=request_log_path,
                attempt_id=f"{batch_id}-{variable}",
                runner_factory=lambda *_args, **_kwargs: _SlotRunner(),
                proposal_session_factory=proposal_session_factory,
                output_root=self.output_root,
                agent_name=self.AGENT_NAME,
                status=self._tell,
                documents=documents,
                # CHANGED (2026-10-08, s-start-speed): a slot signs in to
                # nothing, so it tells no start step.
                start_steps=False,
                batch_proposals=self._batch_proposals,
                # CHANGED (2026-10-05, option B): the row-unit gate of
                # lstatus, which the lstatus session had.
                allowed_row_units=(LSTATUS_ROW_UNITS if variable == VARIABLE
                                   else None),
            )
        # CHANGED (2026-10-01, B4b item 14): a quote of the recode label rule
        # also counts when the find text of its page holds it.
        for slot in self.slots.values():
            slot._label_find = find
        # CHANGED (2026-10-27, the card agent): the note of the person in
        # human_review_feedback is the basis of the fill, as a message of
        # the card talk is. The fill can mark a part that the note directs
        # with person_instruction "message 1", and code writes the reference
        # "note of <UTC date>" (proposal_transport._person_evidence). A fill
        # with no note has no person, so it can mark nothing.
        # CHANGED (2026-10-27, the card agent marks): the date is the UTC date
        # of the note when the saved note has one (review_feedback_at), else
        # the date of this fill. It was always the date of the fill.
        if self.review_feedback is not None:
            noted = NOTE_REFERENCE.format(
                date=self._review_feedback_at
                or datetime.now(timezone.utc).date().isoformat())
            for slot in self.slots.values():
                slot.draft.person_basis = True
                slot.draft.person_messages = (noted,)
        # CHANGED (2026-10-04, routes build, additions C and D): the route
        # rules of each variable that may use routes: the classification of
        # the find, the chain check and the counts of the data steps.
        # CHANGED (2026-10-27, check audit): the rules give flags of the card
        # (_route_rule), and the counts of the data steps are on the card.
        self._column_loader = column_loader
        for name in route_variables(names):
            found = route_chain.classification_of(find, name)
            self.slots[name].draft.route_rule = self._route_rule(
                found["kind"] if found is not None else None)
        first = self.slots[names[0]]
        self.shared_payload = first.shared_payload
        # CHANGED (2026-10-07, calculation tool): run_calculation when the
        # column loader carries its payload (run_common._column_loader). A
        # fill has no person, so flagged code does not run.
        # CHANGED (2026-11-21, flagged code runs): a card conversation with
        # a person (_calc_person) runs flagged code at once, with no typed
        # yes. Before, it asked the person.
        self.calc = (calculator_for(column_loader, self.shared_payload,
                                    person=self._calc_person())
                     if self.CALC_MOUNTED else None)
        self.section = str(self.shared_payload.get("section"))
        # CHANGED (2026-10-08, JOB fill of 20): the limit of this session,
        # before the runner and the opening read it (_request_limit).
        self.REQUEST_LIMIT = self._request_limit()
        self.task_payloads = {name: self.slots[name].task_payload
                              for name in names}
        self.profiles = first.profiles
        self.questionnaire_tools = first.questionnaire_tools
        self.questionnaires = first.questionnaires
        self._document_names = first._document_names
        scope = self.shared_payload.get("scope")
        # CHANGED (2026-10-01, B3, R4): a period key is not hidden.
        self.crosstab = (
            CrossTabulator(self.profiles, column_loader, hidden_row_keys(scope))
            if column_loader is not None else None
        )
        # CHANGED (2026-10-04, summarize_by): the summary tool comes with the
        # cross-tab, so the fill and the [s] conversation get it.
        self.summary = (ColumnSummary(self.crosstab)
                        if self.crosstab is not None else None)
        # CHANGED (2026-10-04, checks): count_where and household_check come
        # with the cross-tab, so the fill and the [s] conversation get them.
        self.checks = (data_checks.DataChecks(self.crosstab, self.shared_payload,
                                              self.output_root)
                       if self.crosstab is not None else None)
        # The trim reads the objects that passed the slot hash checks.
        # CHANGED (2026-10-01, B4b item 16): and the weight rule facts.
        # CHANGED (2026-10-05, option B): the column index for the LS fill
        # (``column_index``). Each slot holds the index of its payload.
        self.evidence = trim_evidence(self.shared_payload, categorical_profiles,
                                      find, names,
                                      labor_universe if labor_universe is not None
                                      else find.get("labor_universe"), weight_rule,
                                      first.column_index if column_index
                                      or "lstatus" in names else None)
        # CHANGED (2026-10-08, category thesaurus): the matches of the
        # thesaurus and their rules go into the evidence as ``thesaurus``.
        # With no match the evidence has no such key and the submit tool has
        # no thesaurus_changes, so the request keeps its bytes. The prompt
        # file does not change. A slot of a variable with a thesaurus file
        # keeps the record of the lookup for thesaurus-used.json. Owner,
        # 2026-10-08: "Yes so we have some kind of thesaurus".
        survey = self.shared_payload.get("survey")
        survey_id = survey.get("id") if isinstance(survey, Mapping) else None
        found, records = thesaurus.fill_slice(self.evidence, names, survey_id)
        if found:
            self.evidence["thesaurus"] = found
        for name, slot in self.slots.items():
            slot.thesaurus_offered = bool(found)
            slot.thesaurus_record = records.get(name)
        # CHANGED (2026-11-12, reference payload): the payload entries of the
        # batch, which the run puts into the find (reference_payload.
        # with_payload). With none, the evidence has no such key and the
        # submit tool has no reference_match, so the request of a run with no
        # reference keeps its bytes. Each slot keeps the entry of its
        # variable for the match record of its accepted proposal.
        reference = find.get(reference_payload.FIND_KEY) \
            if isinstance(find, Mapping) else None
        if isinstance(reference, Mapping) and reference.get("variables"):
            self.evidence[reference_payload.EVIDENCE_KEY] = copy.deepcopy(dict(reference))
            for name, slot in self.slots.items():
                slot.reference_offered = True
                slot.reference_entry = reference["variables"].get(name)
                slot.reference_survey = (str(reference.get("reference_survey")),
                                         reference.get("reference_year"))
        # CHANGED (2026-11-12, section 10): the card of the primary
        # counterpart of each second-job variable of the batch, which the
        # run puts into the find (reference_payload.with_primary). Code adds
        # the profile of each source column from assembled.dta. The primary
        # card is the reference of the match record, so it comes before a
        # block of an earlier year. A primary card with no proposal leaves
        # the slot as it was.
        primary = find.get(reference_payload.PRIMARY_FIND_KEY) \
            if isinstance(find, Mapping) else None
        if isinstance(primary, Mapping) and primary.get("variables"):
            cards = copy.deepcopy(dict(primary))
            for card in cards["variables"].values():
                for item in card.get("inputs") or []:
                    try:
                        read = self.profiles.read([item["name"]])
                        item["profile"] = reference_payload.small_profile(
                            read["columns"][0], read["categories"].get(item["name"]))
                    except (SectionSessionError, KeyError, IndexError):
                        item["profile"] = None
            self.evidence[reference_payload.PRIMARY_EVIDENCE_KEY] = cards
            for name, slot in self.slots.items():
                slot.reference_offered = True
                card = cards["variables"].get(name)
                if isinstance(card, Mapping) and card.get("proposal") is not None:
                    slot.reference_entry = card
                    slot.reference_survey = (card["primary_variable"],
                                             card["primary_variable"])
                    slot.primary_entry = card
        self.observed_requests = 0
        self.consecutive_no_progress = 0
        self._request_made_progress = False
        self._request_stalled = False
        self._evidence_reads: set[tuple[Any, ...]] = set()
        self.no_valid_path_remaining = False
        self.request_audit_failed = False
        self.accepted_persisted = False
        self.proposal_persisted = False
        # CHANGED (2026-10-01, B4b items 27 and 28): the request log names and
        # the last-request notice, as in VariableAgentSession.
        self._request_variables: list[str] = []
        self._notice_request: int | None = None
        self._last_request = False
        # Added (2026-11-20, codebook search): the record of the document
        # calls of this fill, and the variables that got the codebook
        # refusal (_codebook_refusal).
        self._document_calls: list[tuple[frozenset[str], str]] = []
        self._codebook_refused: set[str] = set()
        # CHANGED (2026-10-01, B2 new constructions, stage 3): a batch with
        # industrycat_isic or occup_isco gets the classification tool.
        self.classification_offered = column_loader is not None and any(
            name in CLASSIFICATION_VARIABLES for name in names)
        # CHANGED (2026-10-04, routes build, addition D): a batch with a
        # variable that may use routes gets skip_pattern.
        self.skip_offered = self.crosstab is not None \
            and bool(route_variables(names))
        # CHANGED (2026-10-01, B3, R7): the columns that the tool accepts. They
        # come from the whole find of the agent, not only from the batch, so
        # an [s] fill of one variable can test the column of a sibling. A
        # no_source entry adds no column.
        self._classification_columns = classification_columns(find)
        # CHANGED (2026-10-02, benchmarks): the benchmark tools of a run that
        # asked the benchmark questions (None in a direct call). Each slot
        # gets the same tools, so its acceptance writes comparison.json.
        # CHANGED (2026-10-03, compare): a card conversation binds its card.
        self.benchmark_tools = benchmark_tools.for_session(
            self.output_root, variables=names, documents=documents,
            column_loader=column_loader, profiles=self.profiles,
            questionnaire_tools=self.questionnaire_tools,
            card=self._benchmark_card())
        for slot in self.slots.values():
            slot.benchmark_tools = self.benchmark_tools
        self.tools = [
            _read_profile_schema(self.profiles.names),
            *self.questionnaire_tools.tool_schemas(),
            *([_crosstab_schema(self.profiles.names)]
              if self.crosstab is not None else []),
            *([_summary_schema(self.profiles.names)]
              if self.summary is not None else []),
            # CHANGED (2026-10-04, temporary variables): make_variable comes
            # with the cross-tab.
            *([_make_schema(self.profiles.names)]
              if self.crosstab is not None else []),
            # CHANGED (2026-10-04, checks).
            *(self.checks.schemas() if self.checks is not None else []),
            *([_classification_schema(self.profiles.names)]
              if self.classification_offered else []),
            *([route_chain.tool_schema(self.profiles.names)]
              if self.skip_offered else []),
            *(self.benchmark_tools.schemas()
              if self.benchmark_tools is not None else []),
            # CHANGED (2026-10-07, calculation tool).
            *([self.calc.schema()] if self.calc is not None else []),
            # CHANGED (2026-10-08, category thesaurus): the optional
            # thesaurus_changes only with thesaurus matches.
            # CHANGED (2026-11-12, reference payload): the optional
            # reference_match only with a reference payload.
            # CHANGED (2026-11-12, section 10): or with a primary card.
            proposal_transport.section_tool_schema(
                names, thesaurus="thesaurus" in self.evidence,
                **({"reference": True}
                   if reference_payload.EVIDENCE_KEY in self.evidence
                   or reference_payload.PRIMARY_EVIDENCE_KEY in self.evidence
                   else {})),
            proposal_transport.repair_tool_schema(names),
        ]
        # CHANGED (2026-10-07, small [s] context): a subclass keeps a part of
        # the tools here (_session_tools), before the gated check and the
        # prompt. The fill keeps every tool. The question mode of a card
        # conversation drops the submit and repair tools and adds its own.
        self.tools = self._session_tools(self.tools)
        readiness_chat.assert_no_gated_tools(self.tools)
        # CHANGED (2026-10-02, write_readme): the tools that wait for the
        # person at the keyboard come after the check, so only a session
        # with a person (the card conversation) can add one. A fill adds
        # none, and its tools are as before.
        self.tools += self._person_tools()
        self.request_logger = ValueFreeRequestLog(
            request_log_path, agent=self.AGENT_NAME, section=self.section,
            variable=self.section, attempt_id=batch_id,
            output_root=self.output_root,
        )
        # CHANGED (2026-10-08, category thesaurus): survey_id is read before
        # the thesaurus slice above.
        build = runner_factory or readiness_chat.build_runner
        # CHANGED (2026-10-08, s-start-speed): the build is the sign-in start
        # step (build_signed_in).
        system = prompt_for_tools(self._prompt_text(), self.tools)
        self.runner = build_signed_in(
            build, self._tell, self._prep_started,
            "company", system,
            self.tools, self.dispatch, observer=self._observe_request,
        )
        # Added (2026-11-12, session record): every step of the fill goes
        # to its transcript file. It changes no request. The card talk has
        # its own transcript (SESSION_RECORD).
        self.transcript = talk_transcript.record_session(
            self.runner, self.output_root, agent=self.AGENT_NAME,
            session_id=batch_id, survey_id=survey_id, section=self.section,
            system=system, tools=self.tools,
            request_limit=self.REQUEST_LIMIT) if self.SESSION_RECORD else None
        set_prompt_cache_key(self.runner, prompt_cache_key(survey_id, self.section))
        # CHANGED (2026-10-01, B4a item 2): one retry of a server error.
        set_server_retries(self.runner, session_limits.SERVER_RETRIES)
        # CHANGED (2026-10-03, hotfix): the wait line of a request in flight.
        set_wait_hook(self.runner, self._tell)
        configure_limits = getattr(self.runner, "configure_limits", None)
        if not callable(configure_limits):
            raise SectionSessionError(
                "The model runner does not expose the required request limit."
            )
        try:
            configure_limits(max_requests=self.REQUEST_LIMIT,
                             should_stop=self.should_stop)
        except (TypeError, ValueError) as error:
            raise SectionSessionError(
                "The model runner refused the required request limit."
            ) from error
        # No PDF is attached. The find questions are in the evidence, and the
        # page tools read a page when the agent needs it.
        self._initial_text = self._opening_text()

    def _queue_questionnaires(self) -> None:
        return None

    def _opening_text(self) -> str:
        """The opening message. The parts that do not change come first."""
        return "{" + ",".join(
            json.dumps(key) + ":" + _canonical_json(value)
            for key, value in self._opening_parts()) + "}"

    def _opening_parts(self) -> list[tuple[str, Any]]:
        """The parts of the opening message, in their order.

        CHANGED (2026-10-01, B4b item 13): the parts are a list, so a card
        conversation sends the same parts with its own message type, agent
        name, card facts and message. The fill opening keeps its bytes."""
        shared = {key: value for key, value in self.shared_payload.items()
                  if key != "columns"}
        schemas = {}
        tasks = []
        for name in self.variables:
            task = self.task_payloads[name]
            output = task.get("output")
            schema = output.get("schema") if isinstance(output, Mapping) else None
            # CHANGED (2026-10-01, B2 new constructions): the model does not
            # see the code-only operation shapes.
            # CHANGED (2026-10-27, the card agent marks): the card talk
            # (CODE_ONLY_SHAPES) sees them, with CODE_ONLY_LINE.
            shown = talk_schema if self.CODE_ONLY_SHAPES else model_schema
            schemas[name] = shown(schema) if isinstance(schema, Mapping) \
                else schema
            contract = task.get("contract")
            tasks.append({
                "variable": name,
                "contract": (contract.get("knowledge")
                             if isinstance(contract, Mapping) else None),
                "questionnaire_requirements": task.get(
                    "questionnaire_requirements"),
                "instructions": task.get("instructions"),
            })
        parts: list[tuple[str, Any]] = [
            ("message_type", "section_fill_task"),
            ("agent", self.AGENT_NAME),
            ("section", self.section),
            ("shared_payload", shared),
            ("tasks", {
                "packing_rule": PACKING_RULE,
                "output_schemas": pack_output_schemas(schemas),
                "variables": tasks,
            }),
            ("runtime", {
                # CHANGED (2026-10-05, hotfix of the strategy list): the list
                # holds the routes when the batch holds a route variable.
                "executable_strategies": executable_strategies(self.variables),
                "executable_operations": self.runtime_operations(),
                # CHANGED (2026-10-04, routes for every category variable):
                # the variables of the batch that may use the routes.
                **({"route_variables": route_variables(self.variables)}
                   if route_variables(self.variables) else {}),
                # CHANGED (2026-10-04, routes build, addition D): where the
                # chain comes from when the survey has no questionnaire. With
                # a questionnaire the runtime has no route_chain part.
                **({"route_chain": self._chain_facts()}
                   if self._chain_facts() is not None else {}),
                **({"deferred_dependencies": [
                    name for name in self.shared_payload["assigned_variables"]
                    if name not in self.shared_payload["approved_dependencies"]
                ]} if self.section == "TIER1" else {}),
                "request_limit": self.REQUEST_LIMIT,
                "rules": [
                    "One submit call is one variable. A reply may hold "
                    "several calls.",
                    # CHANGED (2026-10-27, check audit): it was "Each
                    # variable gets one submission and up to two repairs."
                    FILL_BUDGET_RULE,
                    "The profile and cross-tab tools accept every column name "
                    "of the assembled dataset.",
                ],
            }),
            # CHANGED (2026-10-07, small [s] context): every column name of
            # the assembled dataset, once. Before, the tool definitions held
            # the list as allowed values, up to 9 times. The LS evidence holds
            # the column index, so the LS fill gets no second list.
            *([("column_names", list(self.profiles.names))]
              if "column_index" not in self.evidence else []),
            ("evidence", self.evidence),
        ]
        if self.review_feedback is not None:
            parts.append(("human_review_feedback", self.review_feedback))
        return parts

    def _slot_open(self, slot: VariableAgentSession) -> bool:
        # CHANGED (2026-10-06, Escape stops one variable): a slot that the
        # person stopped is closed.
        return not (slot.accepted_persisted or slot.proposal_persisted
                    or slot.no_valid_path_remaining
                    or getattr(slot, "stopped_by_person", False))

    def should_stop(self) -> bool:
        """Stop when every slot is closed, at the audit failure, after three
        stalled requests, or at the request limit.

        CHANGED (2026-10-06, Escape stops one variable): and after a Ctrl-C
        during the worker turn (the fence of _halt)."""
        return (
            not any(self._slot_open(slot) for slot in self.slots.values())
            or self.request_audit_failed
            or self.consecutive_no_progress >= MAX_CONSECUTIVE_NO_PROGRESS
            or self.observed_requests >= self.REQUEST_LIMIT
            or getattr(self, "_halted", False)
        )

    def _open_variables(self) -> list[str]:
        """The names of the open slots (B4b item 28)."""
        return [name for name, slot in self.slots.items() if self._slot_open(slot)]

    def _refused(self, reason: str) -> str:
        self._made_no_progress()
        return _canonical_json({"status": "refused", "reason": reason})

    def _stop_refusal(self, variable: str) -> str:
        """The refusal of a submission or repair of a stopped variable.

        Added (2026-10-06, check round 1). It counts as no progress only
        when a tool reply of an earlier request told the model of the stop
        (the notice or this refusal). The model sent the other calls before
        it knew, so they do not count. Before, such a call could be the
        third request with no progress, and the fill stopped the other
        variables."""
        told = self._stop_told.get(variable)
        if told is not None and self.observed_requests > told:
            return self._refused(PERSON_STOP_REFUSAL)
        self._stop_told.setdefault(variable, self.observed_requests)
        return _canonical_json({"status": "refused",
                                "reason": PERSON_STOP_REFUSAL})

    @contextlib.contextmanager
    def _slots_held(self) -> Iterator[None]:
        """The lock of the slots. The wait in the main thread stops at a
        Ctrl-C (Added 2026-10-06, Escape stops one variable)."""
        while not self._stop_lock.acquire(timeout=escape_keys.POLL_SECONDS):
            pass
        try:
            yield
        finally:
            self._stop_lock.release()

    def stop_variable(self, variable: str) -> bool:
        """Close the slot of one open variable that the person stopped, and
        queue its notice for the next tool reply. False when the variable is
        not an open variable of the batch (for example, its proposal was
        accepted while the person answered). A submit or repair call that
        runs ends first (the lock). Nothing here starts a request.

        Added (2026-10-06, Escape stops one variable). Owner, 2026-10-06:
        "Yes, create a key to stop one variable".

        CHANGED (2026-10-06, check round 2): the variable is marked before
        the wait for the lock, and _slot_call refuses a call of a marked
        variable. The lock is not fair, so the worker thread often took it
        again before the stop got it. A call that came after the answer
        then saved the proposal, and nothing was stopped."""
        self._stop_pending.add(variable)
        try:
            with self._slots_held():
                slot = self.slots.get(variable)
                if slot is None or not self._slot_open(slot) or self._halted:
                    return False
                slot.stopped_by_person = True
                self._stop_notices.append(variable)
                return True
        finally:
            self._stop_pending.discard(variable)

    def _with_stop_notices(self, reply: Any) -> Any:
        """The reply with the notices of the variables that the person
        stopped since the last tool reply (PERSON_STOP_NOTICE). A JSON object
        reply gets the key "notice"; another reply gets the notice as its
        first line. A ToolResult keeps its documents. Added (2026-10-06,
        Escape stops one variable)."""
        with self._stop_lock:
            names, self._stop_notices = self._stop_notices, []
        if not names:
            return reply
        for name in names:
            self._stop_told.setdefault(name, self.observed_requests)
        notice = " ".join(PERSON_STOP_NOTICE.format(variable=name)
                          for name in names)
        text = str(reply)
        try:
            value = json.loads(text)
        except ValueError:
            value = None
        if isinstance(value, dict):
            text = _canonical_json({**value, "notice": notice})
        else:
            text = notice + "\n" + text
        if isinstance(reply, ToolResult):
            return ToolResult(text, reply.documents)
        return text

    def dispatch(self, name: str, arguments: Mapping[str, Any]) -> str | ToolResult:
        """One tool call of the fill, with the stop notices of the person
        (CHANGED 2026-10-06, Escape stops one variable: _with_stop_notices).
        The rules of each tool are in _fill_dispatch."""
        return self._with_stop_notices(self._fill_dispatch(name, arguments))

    def _fill_dispatch(self, name: str,
                       arguments: Mapping[str, Any]) -> str | ToolResult:
        if self.should_stop():
            return self._stopped_reply()
        if name == "read_column_profiles":
            self._tell(action=self._action_words(name, arguments))
            result = _canonical_json(self.profiles.read(arguments.get("columns")))
            self._record_evidence_read(name, arguments)
            return result
        if name == CROSSTAB_TOOL and self.crosstab is not None:
            self._tell(action=self._action_words(name, arguments))
            return self._crosstab_call(arguments)
        if name == SUMMARY_TOOL and self.summary is not None:
            self._tell(action=self._action_words(name, arguments))
            return self._summary_call(arguments)
        # CHANGED (2026-10-04, temporary variables).
        if name == MAKE_TOOL and self.crosstab is not None:
            self._tell(action=self._action_words(name, arguments))
            return self._make_call(arguments)
        # CHANGED (2026-10-04, checks).
        if self.checks is not None and self.checks.handles(name):
            self._tell(action=self._action_words(name, arguments))
            return self._check_call(name, arguments)
        if self.questionnaire_tools.handles(name):
            self._tell(action=self._action_words(name, arguments))
            reply = self._questionnaire_call(name, arguments)
            self._note_document_call(name, arguments, reply)
            return reply
        if name == route_chain.SKIP_TOOL and self.skip_offered:
            self._tell(action=self._action_words(name, arguments))
            try:
                result = self._skip_pattern(arguments)
            except CrossTabRefused as refusal:
                return self._refused(str(refusal))
            self._record_evidence_read(name, arguments)
            return result
        if name == CLASSIFICATION_TOOL and self.classification_offered:
            self._tell(action=self._action_words(name, arguments))
            try:
                result = self._classification(arguments)
            except (SectionSessionError, ValueError, TypeError, KeyError) as error:
                return self._refused(
                    f"The classification test was refused ({type(error).__name__}): "
                    + (str(error) if isinstance(error, SectionSessionError)
                       else "check the arguments."))
            self._record_evidence_read(name, arguments)
            return result
        # CHANGED (2026-10-02, benchmarks): the benchmark tools.
        if self.benchmark_tools is not None and self.benchmark_tools.handles(name):
            self._tell(action=self.benchmark_tools.action_words(name, arguments))
            return self._benchmark_call(name, arguments)
        # CHANGED (2026-10-07, calculation tool): no person, so flagged
        # code does not run.
        if name == CALC_TOOL and self.calc is not None:
            self._tell(action="running a calculation")
            return self._calc_call(arguments, ask=None)
        if name in {proposal_transport.TOOL_NAME,
                    getattr(proposal_transport, "REPAIR_TOOL_NAME",
                            "repair_variable_proposal")}:
            # CHANGED (2026-10-06, Escape stops one variable): the call runs
            # under the lock of the slots, so a stop of the person comes
            # before it (and the call is refused) or after it (and the stop
            # finds the slot closed when the call saved the proposal).
            with self._stop_lock:
                return self._slot_call(name, arguments)
        # CHANGED (2026-10-02, document access): one refusal that names the
        # tools of the session, and no progress.
        return self._refused(UNKNOWN_TOOL.format(names=", ".join(
            str(tool.get("name")) for tool in self.tools)))

    def _slot_call(self, name: str, arguments: Mapping[str, Any]) -> str | ToolResult:
        """One submit or repair call, sent to the slot of its variable.
        CHANGED (2026-10-06, Escape stops one variable): moved here from
        dispatch with no change, except the refusal of a stopped slot and
        of an open slot whose stop waits for the lock (check round 2)."""
        if self._halted:
            return self._stopped_reply()
        variable = arguments.get("variable") \
            if isinstance(arguments, Mapping) else None
        slot = self.slots.get(variable) if isinstance(variable, str) else None
        if slot is None:
            return self._refused("This variable is not in this batch.")
        if getattr(slot, "stopped_by_person", False):
            return self._stop_refusal(variable)
        if slot.accepted_persisted or slot.proposal_persisted:
            return self._refused("This variable is already accepted.")
        # CHANGED (2026-10-27, check audit): a slot with no accepted proposal
        # is closed only after a failed request audit now. The text said
        # "This variable has no submission or repair left."
        if slot.no_valid_path_remaining:
            return self._refused("This variable is closed.")
        # CHANGED (2026-10-06, check round 2): the person answered a stop
        # of this open variable, and the stop waits for the lock.
        if variable in self._stop_pending:
            return self._stop_refusal(variable)
        # Added (2026-11-20, codebook search): the one refusal of a variable
        # whose codes the fill gave up on with no codebook search. It is
        # neither progress nor no progress, so it never adds to a stop.
        refusal = self._codebook_refusal(name, variable, arguments)
        if refusal is not None:
            return _canonical_json({"status": "refused", "reason": refusal})
        # CHANGED (2026-10-01, B4b item 27): the call reached the slot, so
        # the request log names its variable. A call that the batch
        # refused above adds no name (decision B4b-D18).
        self._note_request_variable(variable)
        # CHANGED (2026-10-01, B4b item 28): the slot records the notice
        # in its receipt when this call runs during the notice request.
        slot._last_request = self._during_notice_request()
        slot._request_made_progress = False
        slot._request_stalled = False
        try:
            return slot.dispatch(name, arguments)
        finally:
            # A slot that raises has already refreshed its own state.
            if slot.accepted_persisted:
                self._batch_proposals[variable] = slot._accepted_proposal
            if slot._request_made_progress:
                self._request_made_progress = True
            if slot._request_stalled:
                self._request_stalled = True

    def _note_document_call(self, name: str, arguments: Any, reply: Any) -> None:
        """Keep one document tool call in the record of this fill: the
        documents that it reached, and its words with the text of its
        answer. A refused call reached no document, so it is not kept.

        Added (2026-11-20, codebook search). _codebook_searched reads the
        record. A search with no document ids reached each PDF of the
        search tool. The record stays after a lost chain, because the
        fill still made those calls."""
        if not isinstance(arguments, Mapping):
            return
        text = str(reply)
        try:
            value = json.loads(text)
        except ValueError:
            value = None
        if isinstance(value, Mapping) and value.get("status") == "refused":
            return
        tools = self.questionnaire_tools
        if name == "search_questionnaire":
            asked = arguments.get("document_ids")
            documents = ([item for item in asked if isinstance(item, str)]
                         if isinstance(asked, list)
                         else list(tools.tool_document_ids))
        else:
            document = arguments.get("document_id")
            documents = [document] if isinstance(document, str) else []
        words = [arguments.get(key) for key in ("query", "pattern", "search")]
        blocks = arguments.get("block_ids")
        if isinstance(blocks, list):
            words.extend(blocks)
        # The texts of a JSON answer are read back from the JSON, because
        # an escaped line end ("\n" in the JSON text) would join its "n"
        # to the next word.
        words.extend(_strings_of(value) if value is not None else [text])
        calls = getattr(self, "_document_calls", None)
        if calls is None:
            calls = self._document_calls = []
        calls.append((frozenset(documents),
                      " ".join(item for item in words if isinstance(item, str))))

    def _codebook_documents(self) -> dict[str, str]:
        """{id: name} of each codebook that the tools of this fill reach.
        The name holds the file name when the document list knows it.

        Added (2026-11-20, codebook search). A document is a codebook when
        its doc-check type is a codebook type, when it is a DDI codebook,
        or when its block map is a codebook map. A file with no doc-check
        type is no codebook here, so an unknown file never refuses."""
        tools = self.questionnaire_tools
        maps = getattr(tools, "block_maps", None) or {}
        reached = {*tools.tool_document_ids, *tools.file_ids, *maps}
        found: dict[str, str] = {}
        for fact in getattr(self.documents, "facts", None) or ():
            if not isinstance(fact, Mapping):
                continue
            document = fact.get("document_id")
            if (document in reached and (fact.get("kind") == "ddi"
                                         or fact.get("type") in CODEBOOK_DOC_TYPES)):
                found[str(document)] = str(fact.get("file") or "")
        if maps:
            module = tools._blocks_module()
            for document, held in maps.items():
                if module.is_codebook(held):
                    found.setdefault(str(document), "")
        return {document: (f"{document} ({file})" if file else document)
                for document, file in sorted(found.items())}

    def _codebook_searched(self, column: str, documents: Iterable[str]) -> bool:
        """True when a call of the record reached one of ``documents`` and
        its words or its answer name ``column`` as a whole word, in any
        case. Added (2026-11-20, codebook search)."""
        books = set(documents)
        pattern = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(column)
                             + r"(?![A-Za-z0-9_])", re.IGNORECASE)
        return any(reached & books and pattern.search(text)
                   for reached, text in getattr(self, "_document_calls", ()))

    def _codebook_refusal(self, name: str, variable: str,
                          arguments: Mapping[str, Any]) -> str | None:
        """The refusal text of a submission that gives up on the codes of
        its column with no codebook search, or None.

        Added (2026-11-20, codebook search). Owner, 2026-11-16: "Yes i want
        that". The rule refuses an unresolved proposal whose limitation
        starts with CODES_UNREADABLE, one time for each variable, when the
        fill has a codebook and no call of the record searched or read it
        for the column. The column is the first source, as on the card.
        The next submission of the variable goes on as before. The rule
        refuses nothing in the last allowed request, because the fill then
        has no request left to search. A card talk and a second look keep
        their own rules (FILL_PROCEDURE False), so they get no refusal."""
        if not self.FILL_PROCEDURE or name != proposal_transport.TOOL_NAME:
            return None
        refused = getattr(self, "_codebook_refused", None)
        if refused is None:
            refused = self._codebook_refused = set()
        proposal = arguments.get("proposal")
        if variable in refused or not isinstance(proposal, Mapping) \
                or proposal.get("status") != "unresolved":
            return None
        column = codes_unreadable_column(proposal)
        if not column:
            return None
        if self.observed_requests + 1 >= self.REQUEST_LIMIT \
                or self._during_notice_request():
            return None
        books = self._codebook_documents()
        if not books or self._codebook_searched(column, books):
            return None
        refused.add(variable)
        names = list(books.values())
        listed = names[0] if len(names) == 1 \
            else ", ".join(names[:-1]) + " and " + names[-1]
        return CODEBOOK_SEARCH_REFUSAL.format(
            books="codebook" if len(names) == 1 else "codebooks",
            documents=listed, column=column,
            verb="does" if len(names) == 1 else "do")

    def runtime_operations(self) -> dict[str, list[str]]:
        """The runtime part executable_operations. Added (2026-11-14, flag
        and do not block): the card talk (CODE_ONLY_SHAPES) also lists the
        directed_only operations. The fill does not, because its schema has
        no shape for them."""
        return executable_operations(self.variables, directed=self.CODE_ONLY_SHAPES)

    def _chain_facts(self) -> dict[str, Any] | None:
        """The runtime part route_chain of a batch with route variables
        (route_chain.runtime_facts), or None."""
        if not route_variables(self.variables):
            return None
        return route_chain.runtime_facts(self.chain_check)

    def _route_rule(self, kind: str | None) -> Callable[[Mapping[str, Any], bool], list]:
        """The route flags of one slot (route_chain.route_problems).

        CHANGED (2026-10-27, check audit): the rule gives flags, and the
        transport writes them as limitations. The counts of the data steps
        are no rule of the fill now, so the rule loads no column. Owner,
        2026-10-17: "checks flag, never block"."""
        def rule(proposal: Mapping[str, Any], person_basis: bool) -> list:
            return route_chain.route_problems(
                proposal, kind=kind, chain=self.chain_check,
                person_basis=person_basis)
        return rule

    def _skip_pattern(self, arguments: Mapping[str, Any]) -> str:
        """One call of skip_pattern (addition D): the given column passes the
        gate of the cross-tab, and the question column is no row key. The
        answer holds counts and the codes of the given column only."""
        if not isinstance(arguments, Mapping):
            raise CrossTabRefused("Name the question column and the given column.")
        question, given = arguments.get("question"), arguments.get("given")
        names = set(self.profiles.names)
        if not isinstance(question, str) or not isinstance(given, str) \
                or question not in names or given not in names or question == given:
            raise CrossTabRefused(
                "Name two different columns of the assembled dataset.")
        if question in self.crosstab.row_keys:
            raise CrossTabRefused(f"{question} is refused: it is a row key.")
        self.crosstab._category_rows(given)
        columns = self.crosstab.loader()
        result = route_chain.skip_pattern(columns[question], columns[given])
        answers = result["answers"]
        if len(answers) > route_chain.MAX_SKIP_ANSWERS:
            raise CrossTabRefused(
                f"{given} is refused: it has more than "
                f"{route_chain.MAX_SKIP_ANSWERS} answers.")
        return _canonical_json({"question": question, "given": given, **result})

    def _classification_allowed(self, column: str) -> bool:
        """True when analyze_gld_classification may count ``column``: in a
        fill, a column that the find shortlisted for an industry or
        occupation variable. Added (2026-10-27, the card agent): the card
        talk overrides it and accepts every column of the assembled
        dataset, as read_column_profiles does."""
        return column in self._classification_columns

    def _classification(self, arguments: Mapping[str, Any]) -> str:
        """One call of analyze_gld_classification on the counts of one
        assembled column (B2 plan, section 4.2). The run counts the codes,
        and the tool reads the bundled lists only."""
        import constructions  # noqa: PLC0415

        if not isinstance(arguments, Mapping):
            raise SectionSessionError("The classification test needs its arguments")
        column = arguments.get("column")
        if not isinstance(column, str) or column not in self.profiles.names:
            raise SectionSessionError("The column is not in the assembled dataset")
        # CHANGED (2026-10-01, B3, R7): the refusal comes before any data read.
        # CHANGED (2026-10-27, the card agent): _classification_allowed
        # decides, so the card talk can accept every column.
        if not self._classification_allowed(column):
            raise SectionSessionError(
                f"{column} is refused: the find did not shortlist it for an "
                "industry or occupation variable")
        if self._column_loader is None:
            raise SectionSessionError("The assembled dataset is unavailable")
        values = self._column_loader().get(column)
        if values is None:
            raise SectionSessionError("The column is not in the assembled dataset")
        documented = arguments.get("documented_version")
        tools = constructions.classifications
        counts = classification_counts(values)
        result = tools.analyze_gld_classification(
            workspace=tools.RESOURCES,
            classification=str(arguments.get("classification")),
            counts=counts,
            width=arguments.get("width"),
            documented_version=documented if isinstance(documented, str) else None,
        )
        # CHANGED (2026-10-01, B3, R1): the answer names the operation that
        # fits each version.
        result["operation_fit"] = operation_fit(result)
        result["operation_rule"] = OPERATION_RULE
        # CHANGED (2026-10-04, build D2b): how the codes fit each bundled
        # crosswalk table.
        result["crosswalk_fit"] = crosswalk_fit(counts,
                                                str(arguments.get("classification")))
        result["crosswalk_rule"] = CROSSWALK_RULE
        return _canonical_json(result)

    def _rehydrate(self) -> str:
        for slot in self.slots.values():
            if bool(getattr(slot.draft, "has_draft", False)) and not bool(
                    getattr(slot.draft, "is_valid", False)):
                raise StateRecoveryBlocked(
                    "The gateway lost this session while an invalid proposal "
                    "draft was held in memory; the accepted proposals were "
                    "kept. Start the fill again."
                )
        if not any(self._slot_open(slot) for slot in self.slots.values()):
            # CHANGED (2026-10-27, check audit): "or is closed". It said "or
            # no submission left", which the budget of before gave.
            return ("Every variable of this batch has an accepted proposal or "
                    "is closed. Do not call any tool again; end this turn now.")
        # CHANGED (2026-10-02, document access): the lost chain took its
        # reads with it, so the reads and the progress keys start again.
        # CHANGED (2026-10-06, check round 1): the lost chain also took the
        # notices of the stops, so the next refusal tells the model again
        # and does not count.
        self.questionnaire_tools.forget_reads()
        self._evidence_reads.clear()
        self._stop_told.clear()
        return self._initial_text

    @staticmethod
    def _failure_reason(slot: VariableAgentSession) -> str:
        # CHANGED (2026-10-06, Escape stops one variable): the reason of a
        # variable that the person stopped.
        if getattr(slot, "stopped_by_person", False):
            return PERSON_STOP_REASON
        if slot.proposal_persisted and not slot.accepted_persisted:
            return (f"The {slot.variable} proposal was saved, but its "
                    "acceptance receipt could not be completed.")
        if slot.last_check_message:
            return slot.last_check_message
        if slot.submission_attempted:
            return "The agent sent no valid proposal for this variable."
        return "The agent sent no proposal for this variable."

    def _observe_request(self, record: Mapping[str, Any]) -> None:
        """The audit row of one request, under the lock of the slots.
        After a Ctrl-C during the worker turn, the row of the request in
        flight exists (_halt), so a late record is dropped. Added
        (2026-10-06, Escape stops one variable)."""
        with self._stop_lock:
            if self._halted:
                return
            super()._observe_request(record)

    def _tell(self, **fields: Any) -> None:
        """The live line. After a Ctrl-C during the worker turn, the worker
        does not change it. Added (2026-10-06, Escape stops one
        variable)."""
        if getattr(self, "_halted", False) \
                and threading.current_thread() is not threading.main_thread():
            return
        super()._tell(**fields)

    def _escape(self) -> None:
        """Escape during the worker turn, in the main thread: the stop
        question of the run with the open variables. With no open variable,
        nothing is asked. Added (2026-10-06, Escape stops one variable)."""
        names = self._open_variables()
        if not names or self._halted or self.stop_question is None:
            return
        self.stop_question(names, self.stop_variable)

    def _run_turn(self) -> None:
        """The turn of the fill. With a key source and a stop question, the
        turn runs in a worker thread and Escape asks the stop question
        (escape_keys.watch with on_escape). Without them, the turn runs in
        this thread as before.

        A Ctrl-C (or another error of the watch or of the question) while
        the worker still runs fences the worker (_halt) and goes up. An
        error of the turn itself goes up as before. Added (2026-10-06,
        Escape stops one variable)."""
        def work() -> Any:
            self._turn_running = True
            try:
                return self.runner.run_turn(self._initial_text,
                                            retry_text=self._rehydrate)
            finally:
                self._turn_running = False

        if self.keys is None or self.stop_question is None:
            work()
            return
        try:
            escape_keys.watch(work, self.keys, on_escape=self._escape,
                              name="section-fill-turn")
        except BaseException:
            if self._turn_running:
                self._halt()
            raise

    def _halt(self) -> None:
        """A Ctrl-C stopped the run while the worker turn ran. The fence
        acts at once: the worker starts no tool and no request. A submit or
        repair call that runs ends first (the lock), because it can save a
        proposal. Then each request that the runner counted and the log did
        not get gets one row with the status "interrupted", as in the [s]
        conversation (card_conversation._stop_run). A second Ctrl-C during
        the wait goes up at once. Added (2026-10-06, Escape stops one
        variable)."""
        self._halted = True
        with self._slots_held():
            try:
                requests = int(dict(self.runner.usage()).get("requests", 0))
            except (TypeError, ValueError):
                return
            names = frozenset(str(tool.get("name")) for tool in self.tools)
            while requests > self.request_logger.records \
                    and not self.request_audit_failed:
                VariableAgentSession._observe_request(
                    self, readiness_chat.request_record(
                        request_no=self.request_logger.records + 1,
                        status="interrupted", tool_names=names))

    def run(self) -> SectionFillResult:
        """Run the batch turn. Each accepted proposal is already saved.

        CHANGED (2026-10-06, Escape stops one variable): the turn is
        _run_turn, and the result names the variables that the person
        stopped (``by_person``). A fill whose every variable the person
        stopped before its first request has no request, and that is no
        audit fault."""
        self._run_turn()
        usage = dict(self.runner.usage())
        try:
            requests = int(usage.get("requests", 0))
        except (TypeError, ValueError):
            requests = -1
        if requests > self.REQUEST_LIMIT:
            # CHANGED (2026-10-01, B4b item 26): the text reads the limit.
            raise SectionSessionError(
                f"The model runner exceeded the {self.REQUEST_LIMIT}-request "
                "batch limit."
            )
        by_person = tuple(name for name, slot in self.slots.items()
                          if getattr(slot, "stopped_by_person", False))
        nothing_left = bool(by_person) and not self._open_variables()
        if (self.request_audit_failed or (requests < 1 and not nothing_left)
                or self.request_logger.records != requests):
            raise SectionSessionError(
                "The value-free request audit is incomplete."
            )
        accepted: dict[str, SessionResult] = {}
        failed: dict[str, str] = {}
        # CHANGED (2026-10-01, B4a item 5): the stop of the fill. The stall
        # wins over the request limit when both hold. A fill that closed
        # every slot did not stop at a limit, so it has no stop. Owner,
        # 2026-10-01: "we need to know if the variable is missing because
        # its not looked at."
        if self.consecutive_no_progress >= MAX_CONSECUTIVE_NO_PROGRESS:
            stop: str | None = "no_progress"
        elif self.observed_requests >= self.REQUEST_LIMIT:
            stop = "request_limit"
        else:
            stop = None
        stopped: dict[str, str] = {}
        for name, slot in self.slots.items():
            if (slot.accepted_persisted and slot._accepted_proposal is not None
                    and slot._accepted_validation is not None):
                accepted[name] = SessionResult(
                    proposal_path=slot.proposal_path,
                    proposal=dict(slot._accepted_proposal),
                    validation=dict(slot._accepted_validation),
                    usage=usage,
                )
            else:
                failed[name] = self._failure_reason(slot)
                if stop is not None and self._slot_open(slot):
                    # CHANGED (2026-10-08, JOB fill of 20): the text names
                    # the limit of this fill.
                    stopped[name] = fill_stop_logic(
                        stop, bool(slot.submission_attempted),
                        self.REQUEST_LIMIT)
        return SectionFillResult(accepted=accepted, failed=failed, usage=usage,
                                 stop=stop if stopped else None,
                                 stopped=stopped, by_person=by_person)


def _load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise SectionSessionError(
            f"A persisted payload artifact could not be read ({type(error).__name__})"
        ) from None


def load_review_feedback(
    attempt_root: Path | str,
    *,
    variable: str,
    payload_revision: str,
) -> str | None:
    """Read retry instructions from a validated immutable attempt task.

    A replacement model attempt can fail before it produces ``proposal.json``.
    Its ``task.json`` still records the human's retry instructions, so the
    controller can carry those instructions into the next replacement instead
    of silently dropping them.
    """
    root = Path(attempt_root).absolute()
    if (_link_like(root)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", root.name)
            or ".." in root.name
            or root.parent.name != "attempts"
            or root.parent.parent.name != variable
            or root.parent.parent.parent.name != "variables"):
        raise SectionSessionError("The variable attempt path is unsafe")
    harmonization_root = root.parents[3]
    task_path = root / "task.json"
    current_path = root.parent.parent / "current.json"
    _assert_confined_output(current_path, harmonization_root)
    _assert_confined_output(task_path, harmonization_root)
    if (not current_path.is_file() or _link_like(current_path)
            or not task_path.is_file() or _link_like(task_path)):
        raise SectionSessionError("The variable attempt task is missing or unsafe")
    pointer = _load_json(current_path)
    task_pointer = pointer.get("task") if isinstance(pointer, Mapping) else None
    if (not isinstance(pointer, Mapping)
            or pointer.get("variable") != variable
            or pointer.get("attempt_id") != root.name
            or pointer.get("attempt_ref") != root.relative_to(
                harmonization_root
            ).as_posix()
            or pointer.get("payload_revision") != payload_revision
            or not isinstance(task_pointer, Mapping)
            or task_pointer.get("ref") != task_path.relative_to(
                harmonization_root
            ).as_posix()
            or not isinstance(task_pointer.get("sha256"), str)
            or not re.fullmatch(r"[0-9a-f]{64}", task_pointer["sha256"])
            or _sha256(task_path) != task_pointer["sha256"]):
        raise SectionSessionError(
            "The variable attempt task does not match its current pointer"
        )
    task = _load_json(task_path)
    if (not isinstance(task, Mapping)
            or task.get("schema_version") != "1.0"
            or task.get("attempt_id") != root.name
            or task.get("variable") != variable
            or task.get("payload_revision") != payload_revision):
        raise SectionSessionError(
            "The variable attempt task does not match the active run"
        )
    feedback = task.get("human_review_feedback")
    if feedback is None:
        return None
    # CHANGED (2026-10-27, the card agent): no length cap, so the note of a
    # long card talk reaches the next fill. Owner, 2026-10-26: "Don't add a
    # check on what I'm saying."
    if (not isinstance(feedback, str) or feedback != feedback.strip()
            or not feedback):
        raise SectionSessionError(
            "The variable attempt has invalid human review feedback"
        )
    # CHANGED (2026-10-27, the card agent marks): the note keeps the UTC date
    # that its record names (NOTE_DATE_FIELD), so a mark of the note reads
    # "note of <that date>".
    return ReviewNote(feedback, task.get(NOTE_DATE_FIELD))


def run_variable_agent(
    survey_root: Path | str,
    payload_build: Any,
    *,
    variable: str,
    attempt_id: str | None = None,
    runner_factory: Callable[..., Any] | None = None,
    review_feedback: str | None = None,
    column_loader: Callable[[], Mapping[str, Sequence[Any]]] | None = None,
    revision_of: str | None = None,
    prior_attempt: Mapping[str, Any] | None = None,
    status: Callable[..., None] | None = None,
    questionnaire_extract: Mapping[str, Any] | None = None,
) -> SessionResult:
    """Run one variable agent from a ``payload_builder.PayloadBuild``.

    ``revision_of`` names the earlier attempt of the one automatic revision.
    Its task.json keeps that attempt id, and ``prior_attempt`` holds the
    earlier proposal with its counts and checker findings.

    The helper deliberately accepts the build object by protocol rather than
    importing the builder.  This keeps payload construction and billable model
    execution separate and easy to test.
    """
    # Validate against the active local schema catalog before using the name in
    # paths, tools, or receipts.
    proposal_transport.tool_schema(variable)
    survey = Path(survey_root).resolve()
    attempt = attempt_id or (
        datetime.now(timezone.utc).strftime(
            f"%Y%m%d-%H%M%S-%f-{variable}-"
        )
        + uuid.uuid4().hex[:8]
    )
    if (not isinstance(attempt, str)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", attempt)
            or ".." in attempt):
        raise SectionSessionError("attempt_id must be one safe path segment")
    if review_feedback is not None:
        review_feedback = str(review_feedback).strip()
        # CHANGED (2026-10-27, the card agent): no length cap. Owner,
        # 2026-10-26: "Don't add a check on what I'm saying."
        if not review_feedback:
            raise SectionSessionError(
                "Review feedback must not be blank"
            )

    expected_revision = str(getattr(payload_build, "revision", ""))
    if not re.fullmatch(r"[0-9a-f]{64}", expected_revision):
        raise SectionSessionError("The trusted payload revision is invalid")
    shared_path = Path(payload_build.shared_path)
    task_paths = payload_build.task_paths
    if variable not in task_paths:
        raise SectionSessionError(f"The payload build has no {variable} task")
    shared = _load_json(shared_path)
    task = _load_json(Path(task_paths[variable]))
    categorical = _load_json(Path(payload_build.categorical_profiles_path))
    # CHANGED (2026-10-02, document access): the document list of the
    # survey. The paths come from its holder, so the session reaches the
    # files of Doc/Technical.
    import document_access  # noqa: PLC0415

    documents = document_access.document_set(survey, shared)
    questionnaire_paths = resolve_questionnaire_paths(survey, documents.holder())
    try:
        import plan_choices  # noqa: PLC0415

        harmonization_root = Path(plan_choices.plan_file(survey)).parent.absolute()
        relative_output_root = harmonization_root.relative_to(survey)
    except (ImportError, ValueError):
        raise SectionSessionError(
            "The survey's Work/harmonization folder could not be resolved safely"
        ) from None
    component = survey
    for part in relative_output_root.parts:
        component = component / part
        if component.exists() and _link_like(component):
            raise SectionSessionError(
                "Work/harmonization cannot use a symlink or junction"
            )
    if not _within(harmonization_root.resolve(strict=False), survey):
        raise SectionSessionError(
            "The survey's Work/harmonization folder leaves the survey"
        )
    if Path(payload_build.root).resolve().parent.parent \
            != harmonization_root.resolve():
        raise SectionSessionError(
            "The trusted payload is outside this survey's Work/harmonization folder"
        )
    if Path(payload_build.root).name != expected_revision:
        raise SectionSessionError(
            "The trusted payload folder does not match its revision"
        )
    attempt_root = harmonization_root / "variables" / variable / "attempts" / attempt
    if revision_of is not None and (
            not isinstance(revision_of, str)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", revision_of)
            or ".." in revision_of
            or not (attempt_root.parent / revision_of).is_dir()
            or prior_attempt is None):
        raise SectionSessionError("The revised attempt is missing or unsafe")
    log_path = harmonization_root / "request-log" / (
        datetime.now(timezone.utc).date().isoformat() + ".jsonl"
    )
    _assert_confined_output(attempt_root, harmonization_root)
    _assert_confined_output(log_path, harmonization_root)
    attempt_root.parent.mkdir(parents=True, exist_ok=True)
    _assert_confined_output(attempt_root, harmonization_root)
    try:
        attempt_root.mkdir(exist_ok=False)
    except FileExistsError:
        raise SectionSessionError(
            f"This {variable} attempt id already exists; "
            "no existing result was changed."
        ) from None

    # CHANGED (2026-10-05, option B): every variable gets the generic
    # session. lstatus had the lstatus specialist (LstatusSession).
    agent_name = GENERIC_AGENT_NAME
    started_at = datetime.now(timezone.utc).isoformat()
    task_record = {
        "schema_version": "1.0",
        "attempt_id": attempt,
        "agent": agent_name,
        "variable": variable,
        "payload_revision": str(payload_build.revision),
        "shared_payload": _artifact_pointer(shared_path, harmonization_root),
        "variable_task": _artifact_pointer(
            Path(task_paths[variable]), harmonization_root
        ),
        "started_at_utc": started_at,
    }
    if review_feedback is not None:
        task_record["human_review_feedback"] = review_feedback
    if revision_of is not None:
        task_record["revision_of"] = revision_of
    _atomic_json(attempt_root / "task.json", task_record,
                 root=harmonization_root)
    # Move the variable's current pointer before a billable request begins.
    # If the new attempt later fails, consumers see that failed attempt rather
    # than silently falling back to an older approved result.
    _atomic_json(
        attempt_root.parent.parent / "current.json",
        {
            "schema_version": "1.0",
            "variable": variable,
            "attempt_id": attempt,
            "attempt_ref": attempt_root.relative_to(
                harmonization_root
            ).as_posix(),
            "payload_revision": str(payload_build.revision),
            "task": {
                "ref": (attempt_root / "task.json").relative_to(
                    harmonization_root
                ).as_posix(),
                "sha256": _sha256(attempt_root / "task.json"),
            },
            "started_at_utc": started_at,
        },
        root=harmonization_root,
    )
    try:
        model_session = VariableAgentSession(
            shared_payload=shared,
            task_payload=task,
            questionnaire_paths=questionnaire_paths,
            categorical_profiles=categorical,
            proposal_path=attempt_root / "proposal.json",
            request_log_path=log_path,
            attempt_id=attempt,
            runner_factory=runner_factory,
            output_root=harmonization_root,
            review_feedback=review_feedback,
            column_loader=column_loader,
            prior_attempt=prior_attempt,
            status=status,
            questionnaire_extract=questionnaire_extract,
            documents=documents,
            allowed_row_units=(LSTATUS_ROW_UNITS if variable == VARIABLE
                               else None),
        )
        return model_session.run()
    except BaseException as error:
        # This receipt is deliberately value-free. In particular it excludes
        # the exception message, model text, tool arguments and invalid draft.
        proposal_path = attempt_root / "proposal.json"
        acceptance_path = attempt_root / ACCEPTANCE_RECEIPT
        proposal_saved = proposal_path.is_file()
        # CHANGED (2026-10-01, B4a item 2): a gateway error is saved as an
        # interruption with its status, so the rerun repeats the session.
        failure = {
            "schema_version": "1.0",
            "attempt_id": attempt,
            "agent": agent_name,
            "variable": variable,
            "status": _receipt_status(error),
            **_interruption(error),
            "error_type": _safe_error_type(error),
            "proposal_saved": proposal_saved,
            # A plain reason. A SectionSessionError holds runtime text only.
            # CHANGED (2026-11-14, card text has no limit): the whole reason,
            # because the card shows it. It was cut at 500 characters.
            **({"reason": " ".join(str(error).split())}
               if isinstance(error, SectionSessionError) else {}),
            "failed_at_utc": datetime.now(timezone.utc).isoformat(),
            "task": {"ref": "task.json", "sha256": _sha256(attempt_root / "task.json")},
        }
        if proposal_saved:
            failure["proposal"] = {
                "ref": "proposal.json", "sha256": _sha256(proposal_path)
            }
        if acceptance_path.is_file():
            failure["acceptance"] = {
                "ref": ACCEPTANCE_RECEIPT, "sha256": _sha256(acceptance_path)
            }
        _atomic_json(attempt_root / "failure.json", failure,
                     root=harmonization_root)
        if proposal_saved:
            try:
                setattr(error, "proposal_path", proposal_path)
                setattr(error, "proposal_saved", True)
            except Exception:
                pass
        raise


# CHANGED (2026-10-05, option B): run_lstatus_pilot is gone. It ran the
# lstatus specialist of the pilot loop (lstatus_pilot.run).


_SAFE_SEGMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")


def _section_output_root(survey: Path, payload_build: Any,
                         expected_revision: str) -> Path:
    """The survey's Work/harmonization folder, with the checks of
    run_variable_agent: no link, inside the survey, and the payload inside
    it under its own revision."""
    try:
        import plan_choices  # noqa: PLC0415

        harmonization_root = Path(plan_choices.plan_file(survey)).parent.absolute()
        relative_output_root = harmonization_root.relative_to(survey)
    except (ImportError, ValueError):
        raise SectionSessionError(
            "The survey's Work/harmonization folder could not be resolved safely"
        ) from None
    component = survey
    for part in relative_output_root.parts:
        component = component / part
        if component.exists() and _link_like(component):
            raise SectionSessionError(
                "Work/harmonization cannot use a symlink or junction"
            )
    if not _within(harmonization_root.resolve(strict=False), survey):
        raise SectionSessionError(
            "The survey's Work/harmonization folder leaves the survey"
        )
    if Path(payload_build.root).resolve().parent.parent \
            != harmonization_root.resolve():
        raise SectionSessionError(
            "The trusted payload is outside this survey's Work/harmonization folder"
        )
    if Path(payload_build.root).name != expected_revision:
        raise SectionSessionError(
            "The trusted payload folder does not match its revision"
        )
    return harmonization_root


def _section_failure(attempt_root: Path, harmonization_root: Path, *,
                     attempt_id: str, variable: str, status: str,
                     error_type: str, reason: str | None,
                     stop: str | None = None,
                     looked_at: bool | None = None,
                     interruption: str | None = None,
                     gateway_status: str | None = None,
                     stopped_by: str | None = None) -> None:
    """The value-free failure receipt of one variable of a batch.

    It has the fields of the run_variable_agent receipt. ``reason`` is
    runtime text only: a check message or a SectionSessionError text.

    CHANGED (2026-10-01, B4a item 5): a variable that a stopped fill left
    open also gets ``stop`` (a key of FILL_STOPS) and ``looked_at`` (True
    after a submission). The status stays "failed", so a rerun does not
    repeat the fill by itself, and the card says "not looked at" or "not
    finished".

    CHANGED (2026-10-01, B4a item 2): a gateway error also gives
    ``interruption`` ("gateway") and ``gateway_status`` (for example "HTTP
    500"), with the status "interrupted".

    CHANGED (2026-10-06, Escape stops one variable): a variable that the
    person stopped gets ``stopped_by`` ("person", STOPPED_BY_PERSON) with
    the status "failed", so a rerun never fills it again by itself.
    """
    proposal_path = attempt_root / "proposal.json"
    acceptance_path = attempt_root / ACCEPTANCE_RECEIPT
    proposal_saved = proposal_path.is_file()
    failure: dict[str, Any] = {
        "schema_version": "1.0",
        "attempt_id": attempt_id,
        "agent": FILL_AGENT_NAME,
        "variable": variable,
        "status": status,
        "error_type": error_type,
        "proposal_saved": proposal_saved,
        # CHANGED (2026-11-14, card text has no limit): the whole reason,
        # because the card shows it. It was cut at 500 characters.
        **({"reason": " ".join(reason.split())} if reason else {}),
        **({"stop": stop, "looked_at": bool(looked_at)} if stop else {}),
        **({"interruption": interruption, "gateway_status": gateway_status}
           if interruption else {}),
        **({"stopped_by": stopped_by} if stopped_by else {}),
        "failed_at_utc": datetime.now(timezone.utc).isoformat(),
        "task": {"ref": "task.json", "sha256": _sha256(attempt_root / "task.json")},
    }
    if proposal_saved:
        failure["proposal"] = {"ref": "proposal.json",
                               "sha256": _sha256(proposal_path)}
    if acceptance_path.is_file():
        failure["acceptance"] = {"ref": ACCEPTANCE_RECEIPT,
                                 "sha256": _sha256(acceptance_path)}
    _atomic_json(attempt_root / "failure.json", failure, root=harmonization_root)


def weight_rule_facts(
    survey: Path,
    shared: Mapping[str, Any],
    find: Mapping[str, Any],
    variables: Sequence[str],
    column_loader: Callable[[], Mapping[str, Sequence[Any]]] | None,
) -> dict[str, Any] | None:
    """{column: the weight rule facts} for each numeric column of the find
    shortlist of weight and weight_q, or None when the batch holds neither
    or has no column loader.

    Added (2026-10-01, B4b item 16). Owner, 2026-10-01: "compare the sums
    with the population of the weight's universe; within 10% is close". The
    facts hold sums and ratios only. code_built imports this module, so the
    import is inside the function."""
    wanted = [name for name in variables if name in ("weight", "weight_q")]
    if not wanted or column_loader is None:
        return None
    import code_built  # noqa: PLC0415

    shortlist = find.get("shortlist") if isinstance(find, Mapping) else None
    columns: list[str] = []
    for name in wanted:
        entry = shortlist.get(name) if isinstance(shortlist, Mapping) else None
        if not isinstance(entry, Mapping) or entry.get("no_source"):
            continue
        for column in entry.get("columns") or []:
            if isinstance(column, str) and column not in columns:
                columns.append(column)
    if not columns:
        return None
    before = column_loader()
    facts = {}
    for column in columns:
        found = code_built.weight_facts(survey, shared, before, column)
        if found is not None:
            facts[column] = found
    return facts or None


@dataclass(frozen=True)
class FillInputs:
    """The checked payload records and the output paths of one fill or of
    one card conversation.

    Added (2026-10-01, B4b item 13, CHECKER K7). run_section_fill and
    card_conversation.talk read them through fill_inputs, so the two paths
    cannot differ."""

    survey: Path
    revision: str
    shared: dict[str, Any]
    tasks: dict[str, Any]
    categorical: Any
    questionnaire_paths: dict[str, Path]
    harmonization_root: Path
    log_path: Path
    # CHANGED (2026-10-02, document access): the document list of the
    # survey (document_access.DocumentSet).
    documents: Any = None


def fill_inputs(survey_root: Path | str, payload_build: Any, *, section: str,
                names: Sequence[str]) -> FillInputs:
    """The payload checks of a fill: the verified records of ``names``, the
    categorical profile, the questionnaire paths, the output root and the
    request log path. A changed payload file stops here, before any folder
    or request.

    Added (2026-10-01, B4b item 13, CHECKER K7): the checks of
    run_section_fill moved here unchanged, so a card conversation runs the
    same checks."""
    survey = Path(survey_root).resolve()
    expected_revision = str(getattr(payload_build, "revision", ""))
    if not re.fullmatch(r"[0-9a-f]{64}", expected_revision):
        raise SectionSessionError("The trusted payload revision is invalid")
    import payload_builder  # noqa: PLC0415

    # The manifest check: a changed payload file stops the batch before any
    # folder or request.
    try:
        shared, tasks = payload_builder.load_verified_payload_records(
            payload_build, list(names))
    except payload_builder.PayloadBuildError as error:
        raise SectionSessionError(str(error)) from None
    if shared.get("section") != section:
        raise SectionSessionError(
            f"The trusted payload belongs to another section than {section}")
    categorical_path = Path(payload_build.categorical_profiles_path)
    if categorical_path.absolute() != (
            Path(payload_build.root) / payload_builder.CATEGORIES_NAME).absolute():
        raise SectionSessionError(
            "The categorical profile path is not the payload's own")
    categorical = _load_json(categorical_path)
    pointer = shared.get("categorical_profiles")
    if (not isinstance(categorical, Mapping) or not isinstance(pointer, Mapping)
            or _payload_artifact_sha256(categorical, "categorical profile cache")
            != pointer.get("sha256")):
        # The slots check it again. This check stops the batch before any
        # attempt folder exists.
        raise SectionSessionError(
            "The categorical profile cache does not match the shared payload"
        )
    # CHANGED (2026-10-02, document access): the paths come from the
    # document list, so a fill reaches the files of Doc/Technical.
    import document_access  # noqa: PLC0415

    documents = document_access.document_set(survey, shared)
    questionnaire_paths = resolve_questionnaire_paths(survey, documents.holder())
    harmonization_root = _section_output_root(survey, payload_build,
                                              expected_revision)
    log_path = harmonization_root / "request-log" / (
        datetime.now(timezone.utc).date().isoformat() + ".jsonl"
    )
    _assert_confined_output(log_path, harmonization_root)
    return FillInputs(survey=survey, revision=expected_revision, shared=shared,
                      tasks=tasks, categorical=categorical,
                      questionnaire_paths=questionnaire_paths,
                      harmonization_root=harmonization_root, log_path=log_path,
                      documents=documents)


def write_fill_task(
    attempt_root: Path,
    harmonization_root: Path,
    payload_build: Any,
    *,
    variable: str,
    section: str,
    batch: str,
    started_at: str,
    agent: str = FILL_AGENT_NAME,
    fields: Mapping[str, Any] | None = None,
) -> None:
    """Write task.json of one fill attempt, then move the variable's
    current.json to it. A stop between the two writes leaves current.json on
    the attempt of before.

    Added (2026-10-01, B4b item 13): the writes of run_section_fill moved
    here unchanged, so a card conversation writes the same task record with
    its own ``agent`` and ``fields``."""
    attempt = attempt_root.name
    revision = str(payload_build.revision)
    task_record = {
        "schema_version": "1.0",
        "attempt_id": attempt,
        "agent": agent,
        "variable": variable,
        "payload_revision": revision,
        "shared_payload": _artifact_pointer(Path(payload_build.shared_path),
                                            harmonization_root),
        "variable_task": _artifact_pointer(
            Path(payload_build.task_paths[variable]), harmonization_root),
        "started_at_utc": started_at,
        "section": section,
        "section_batch": batch,
        **dict(fields or {}),
    }
    _atomic_json(attempt_root / "task.json", task_record,
                 root=harmonization_root)
    _atomic_json(
        attempt_root.parent.parent / "current.json",
        {
            "schema_version": "1.0",
            "variable": variable,
            "attempt_id": attempt,
            "attempt_ref": attempt_root.relative_to(
                harmonization_root).as_posix(),
            "payload_revision": revision,
            "task": {
                "ref": (attempt_root / "task.json").relative_to(
                    harmonization_root).as_posix(),
                "sha256": _sha256(attempt_root / "task.json"),
            },
            "started_at_utc": started_at,
        },
        root=harmonization_root,
    )


def run_section_fill(
    survey_root: Path | str,
    payload_build: Any,
    *,
    section: str,
    variables: Sequence[str],
    find: Mapping[str, Any],
    batch_id: str | None = None,
    runner_factory: Callable[..., Any] | None = None,
    proposal_session_factory: Callable[..., Any] | None = None,
    column_loader: Callable[[], Mapping[str, Sequence[Any]]] | None = None,
    review_feedback: str | None = None,
    status: Callable[..., None] | None = None,
    labor_universe: Mapping[str, Any] | None = None,
    column_index: bool = False,
    batch_proposals: Mapping[str, Mapping[str, Any]] | None = None,
    keys: Any = None,
    stop_question: Callable[[list[str], Callable[[str], bool]], None]
    | None = None,
) -> SectionFillResult:
    """Run one fill batch of a section from a ``payload_builder.PayloadBuild``.

    CHANGED (2026-10-06, Escape stops one variable): ``keys`` (a key source
    of escape_keys) and ``stop_question`` let the person stop one variable
    with Escape (SectionFillSession). The receipt of a stopped variable has
    the status "failed" and "stopped_by": "person", also after a Ctrl-C.

    CHANGED (2026-10-05, option B): ``column_index`` puts the column index of
    the assembled dataset into the evidence (the LS fill, which fills
    lstatus).

    CHANGED (2026-10-01, B4b item 16): a batch with weight or weight_q and a
    column loader gets the weight rule facts of each numeric column of the
    find shortlist of weight and weight_q (weight_rule_facts).

    CHANGED (2026-09-30, B1 run loop): ``labor_universe`` (the printed
    labor universe of the lstatus extract) goes into the evidence of the
    fill of the labor-status agent.

    Each variable gets its attempt folder ``variables/<variable>/attempts/
    <batch>-<variable>`` with ``task.json``, and its ``current.json`` moves
    there before the paid request. A variable with no accepted proposal gets
    ``failure.json`` with its last check message. ``review_feedback`` (the
    [s] note) needs exactly one variable. There is no automatic revision.
    """
    section = str(section).upper()
    if not re.fullmatch(r"[A-Z][A-Z0-9_]*", section):
        raise SectionSessionError("The section code is invalid")
    names = list(dict.fromkeys(str(item) for item in variables))
    if not names:
        raise SectionSessionError("The fill batch has no variable")
    for name in names:
        proposal_transport.tool_schema(name)
    # CHANGED (2026-10-27, the card agent marks): the UTC date of a saved
    # note (ReviewNote), else the date of this fill. task.json keeps it, so a
    # later fill with the same note keeps the date of the note.
    noted_at = note_date(review_feedback)
    if review_feedback is not None:
        review_feedback = str(review_feedback).strip()
        # CHANGED (2026-10-27, the card agent): no length cap. Owner,
        # 2026-10-26: "Don't add a check on what I'm saying."
        if not review_feedback:
            raise SectionSessionError(
                "Review feedback must not be blank"
            )
        if len(names) != 1:
            raise SectionSessionError(
                "Review feedback belongs to exactly one variable")
        if noted_at is None:
            noted_at = datetime.now(timezone.utc).date().isoformat()
    shortlist = find.get("shortlist") if isinstance(find, Mapping) else None
    if (not isinstance(shortlist, Mapping)
            or not isinstance(find.get("questions"), list)
            or any(not isinstance(shortlist.get(name), Mapping)
                   for name in names)):
        raise SectionSessionError(
            "The find has no shortlist entry for a variable of the batch")
    batch = batch_id or (
        datetime.now(timezone.utc).strftime(f"%Y%m%d-%H%M%S-%f-{section}-")
        + uuid.uuid4().hex[:8]
    )
    if (not isinstance(batch, str) or not _SAFE_SEGMENT.fullmatch(batch)
            or ".." in batch
            or any(not _SAFE_SEGMENT.fullmatch(f"{batch}-{name}")
                   for name in names)):
        raise SectionSessionError("batch_id must be one safe path segment")
    # CHANGED (2026-10-01, B4b item 13, CHECKER K7): the payload checks are
    # fill_inputs, which card_conversation.talk calls too.
    inputs = fill_inputs(survey_root, payload_build, section=section, names=names)
    survey = inputs.survey
    expected_revision = inputs.revision
    shared, tasks = inputs.shared, inputs.tasks
    categorical = inputs.categorical
    questionnaire_paths = inputs.questionnaire_paths
    harmonization_root = inputs.harmonization_root
    log_path = inputs.log_path
    roots: dict[str, Path] = {}
    for name in names:
        attempt_root = (harmonization_root / "variables" / name / "attempts"
                        / f"{batch}-{name}")
        _assert_confined_output(attempt_root, harmonization_root)
        roots[name] = attempt_root
    for name, attempt_root in roots.items():
        attempt_root.parent.mkdir(parents=True, exist_ok=True)
        _assert_confined_output(attempt_root, harmonization_root)
        try:
            attempt_root.mkdir(exist_ok=False)
        except FileExistsError:
            raise SectionSessionError(
                f"This {name} attempt id already exists; "
                "no existing result was changed."
            ) from None
    started_at = datetime.now(timezone.utc).isoformat()
    for name, attempt_root in roots.items():
        # Move the variable's current pointer before a billable request.
        write_fill_task(
            attempt_root, harmonization_root, payload_build, variable=name,
            section=section, batch=batch, started_at=started_at,
            fields=({"human_review_feedback": review_feedback,
                     NOTE_DATE_FIELD: noted_at}
                    if review_feedback is not None else None))
    session: SectionFillSession | None = None
    try:
        session = SectionFillSession(
            review_feedback_at=noted_at,
            shared_payload=shared,
            task_payloads=tasks,
            questionnaire_paths=questionnaire_paths,
            categorical_profiles=categorical,
            find=find,
            variables=names,
            attempt_roots=roots,
            request_log_path=log_path,
            batch_id=batch,
            output_root=harmonization_root,
            runner_factory=runner_factory,
            proposal_session_factory=proposal_session_factory,
            review_feedback=review_feedback,
            column_loader=column_loader,
            status=status,
            labor_universe=labor_universe,
            weight_rule=weight_rule_facts(survey, shared, find, names,
                                          column_loader),
            documents=inputs.documents,
            chain_check=chain_check_of(survey, find, names),
            column_index=column_index,
            batch_proposals=batch_proposals,
            keys=keys,
            stop_question=stop_question,
        )
        result = session.run()
    except BaseException as error:
        # Every variable gets a value-free receipt, as run_variable_agent
        # writes for its one variable. It excludes model text and drafts.
        for name, attempt_root in roots.items():
            slot = session.slots.get(name) if session is not None else None
            # CHANGED (2026-10-06, Escape stops one variable): a variable
            # that the person stopped keeps its stop, also after a Ctrl-C.
            if slot is not None and getattr(slot, "stopped_by_person", False):
                _section_failure(
                    attempt_root, harmonization_root,
                    attempt_id=attempt_root.name, variable=name,
                    status="failed", error_type="SectionSessionError",
                    reason=PERSON_STOP_REASON, stopped_by=STOPPED_BY_PERSON)
                continue
            reason = (slot.last_check_message if slot is not None
                      and slot.last_check_message else None)
            if reason is None and isinstance(error, SectionSessionError):
                reason = str(error)
            # CHANGED (2026-10-01, B4a item 2): a gateway error is an
            # interruption, so the rerun repeats the fill of the open
            # variables by itself.
            _section_failure(
                attempt_root, harmonization_root, attempt_id=attempt_root.name,
                variable=name, status=_receipt_status(error),
                error_type=_safe_error_type(error), reason=reason,
                **_interruption(error))
        raise
    for name, reason in result.failed.items():
        # CHANGED (2026-10-01, B4a item 5): a stopped variable's receipt
        # names the stop and whether the fill looked at it.
        stopped = name in result.stopped
        _section_failure(
            roots[name], harmonization_root, attempt_id=roots[name].name,
            variable=name, status="failed",
            error_type="SectionSessionError", reason=reason,
            stop=result.stop if stopped else None,
            looked_at=(bool(session.slots[name].submission_attempted)
                       if stopped else None),
            # CHANGED (2026-10-06, Escape stops one variable).
            stopped_by=(STOPPED_BY_PERSON if name in result.by_person
                        else None))
    return SectionFillResult(accepted=result.accepted, failed=result.failed,
                             usage=result.usage, attempts=dict(roots),
                             stop=result.stop, stopped=dict(result.stopped),
                             by_person=tuple(result.by_person))


def restore_current_attempt(
    survey_root: Path | str,
    variable: str,
    attempt_root: Path | str,
    payload_revision: str,
) -> None:
    """Point the variable's current.json back at an earlier attempt.

    The one automatic revision moves the pointer before its model request.
    When the revision gives no valid proposal, the earlier checked attempt
    is the one to review, so the pointer returns to it.
    """
    import plan_choices  # noqa: PLC0415

    harmonization_root = Path(plan_choices.plan_file(
        Path(survey_root).resolve())).parent.absolute()
    root = Path(attempt_root).absolute()
    task_path = root / "task.json"
    current_path = root.parent.parent / "current.json"
    _assert_confined_output(task_path, harmonization_root)
    _assert_confined_output(current_path, harmonization_root)
    if root.parent.parent.name != variable or not task_path.is_file():
        raise SectionSessionError("The earlier attempt is missing or unsafe")
    task = _load_json(task_path)
    _atomic_json(current_path, {
        "schema_version": "1.0",
        "variable": variable,
        "attempt_id": root.name,
        "attempt_ref": root.relative_to(harmonization_root).as_posix(),
        "payload_revision": str(payload_revision),
        "task": {
            "ref": task_path.relative_to(harmonization_root).as_posix(),
            "sha256": _sha256(task_path),
        },
        "started_at_utc": task.get("started_at_utc")
        if isinstance(task, Mapping) else None,
    }, root=harmonization_root)
