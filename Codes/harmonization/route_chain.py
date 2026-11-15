"""Classify first, and a chain from the data (2026-10-04).

Added (2026-10-04, routes build, additions C and D of the brief). Every
function here is code: no model call, no network call and no file write.

Addition C, classify first. Owner, 2026-10-04: "The routes -- it should
first classify if this is a multi-varianle of multi-qeuestion resopnse
rather than making all responses assumed to be multi-variable because the
currentset up might work". The find gives each shortlisted variable the
field ``classification``: "one question" or "several questions", with a
one-line reason that names the questions. With no field, the variable is
"one question". Routes for a "one question" variable get a flag on the card
(``route_problems``). A copy or a recode of a "several questions" variable
is allowed, and its card shows a flag (``uses_flag``). In the [s]
conversation the person's message is the basis, so the person can change
the classification there.

CHANGED (2026-10-27, check audit): the route rules of the fill flag and no
longer refuse. ``route_problems`` gives the flag texts, and the transport
writes each one as a limitation that the card shows in NOTES. The counts of
the data steps are no rule of the fill now: the card shows them with a flag
(proposal_review.chain_step_lines). Data steps and the chain source change
no value, because the executor and the template never read them. Owner,
2026-10-17: "checks flag, never block".

Addition D, a chain from the data. Owner, 2026-10-04: "if no questionnaire,
then it should imply the route based on the missing, or near missing
responses (bec some people might be responding by mistake that can be
judged by reason) in the variables...". A route has the chain source
"questionnaire" (the printed chain, the default) or "data". A route with
the source "data" lists its ``data_steps``: the question, the filter
question before it (``given``), the stored codes of the filter after which
the question is asked (``asked_if``) or ``no_skip``, and a one-line reason.
Code counts each step (``skip_pattern``, ``step_counts``); the agent cannot
type a count. People outside the condition who answered are "answered
anyway" when they are at most ANSWERED_ANYWAY_LIMIT percent of the people
outside the condition. Above it, the card flags the step unless the agent
marks it "no skip" with a reason.

The decision order (``chain_check``). Owner, 2026-10-04: "it should just be
reading off the file names in Doc/Questionnaires, not digging deep into the
files right? ... then if no quesitonnaire, it should just quickly inspect
the codebook to see if skip patterns are shown and if not, it should start
looking into the data". Code reads the file names of Doc/Questionnaires.
With a questionnaire, nothing more happens. With none, one quick codebook
check: the universe lines of a DDI .xml codebook, the rule column of an
Excel or CSV codebook, or one search of the PDF codebooks for the skip
words. When the check finds no skip rule, every step is "data".

CHANGED (2026-10-08, chain check once): chain_check writes one file, the
saved chain check Work/harmonization/chain-check.json (SAVED_NAME). Owner,
2026-10-08: "yes, i mean, we should not signin all the time... and it
should do this once per survey". Before, the check read the codebooks again
at each fill batch and each [s] start, and the one PDF search extracted
every page. The file holds the document key, the answers and the PDF
pages, and no data value. No other function here writes a file.
"""
from __future__ import annotations

import contextlib
import csv
import json
import math
import os
from pathlib import Path
import re
import sys
from typing import Any, Callable, Iterable, Mapping, Sequence

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent / "readiness", HERE.parent / "varprofile"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import checker_layer  # noqa: E402
import document_text  # noqa: E402
import schema_catalog  # noqa: E402

ONE = "one question"
SEVERAL = "several questions"
KINDS = (ONE, SEVERAL)
QUESTIONNAIRE = "questionnaire"
DATA = "data"
CODEBOOK = "codebook"
CHAIN_SOURCES = (QUESTIONNAIRE, DATA)
ROUTE_STRATEGY = "multi_question_construction"
# The share of the people outside the condition of a data step who may
# still answer the question ("answered anyway"), in percent. The owner's
# default; he may change it.
ANSWERED_ANYWAY_LIMIT = 2.0
# The answers of the filter column that a step and the tool list, by rows.
MAX_SKIP_ANSWERS = 20
# The words of the one search of a PDF codebook, as the owner named them.
SKIP_WORDS = ("skip", "go to", "if", "universe")
# The words of the rule column of an Excel or CSV codebook.
SHEET_WORDS = ("universe", "filter", "skip", "condition", "asked if")
# A file name with one of these words is a codebook, not a questionnaire.
CODEBOOK_WORDS = ("codebook", "code book", "dictionary", "dictionnaire",
                  "diccionario", "ddi", "variable list", "metadata")
SHEET_EXTENSIONS = (".xlsx", ".xlsm", ".csv")
# The printed rules and the pages that the fill gets, and the characters of
# one rule.
MAX_RULES = 40
MAX_PAGES = 20
RULE_CHARS = 160
REASON_CHARS = 200
SKIP_TOOL = "skip_pattern"
TALK_MARK = "-talk-"
# The saved chain check in Work/harmonization, its shape version, and the
# answers it keeps (one for each column list, the newest last).
SAVED_NAME = "chain-check.json"
SAVED_VERSION = 1
MAX_SAVED = 32


# ---------------------------------------------------------------------------
# Addition C: the classification of the find
# ---------------------------------------------------------------------------


def _printed(find: Mapping[str, Any], question_id: Any) -> str:
    # CHANGED (2026-11-14, card text has no limit): the whole id. It was
    # cut at 40 characters.
    for item in find.get("questions") or []:
        if isinstance(item, Mapping) and item.get("id") == question_id:
            shown = item.get("printed_id") or question_id
            return " ".join(str(shown).split())
    return " ".join(str(question_id).split())


def classification_of(find: Any, variable: str) -> dict[str, Any] | None:
    """The classification of one shortlisted variable of a find, or None
    when the find has no entry for it. With no ``classification`` field the
    kind is ONE (the default) and the reason is None. ``questions`` holds
    the printed ids of the question ids that the find lists."""
    shortlist = find.get("shortlist") if isinstance(find, Mapping) else None
    entry = shortlist.get(variable) if isinstance(shortlist, Mapping) else None
    if not isinstance(entry, Mapping):
        return None
    held = entry.get("classification")
    held = held if isinstance(held, Mapping) else {}
    kind = held.get("kind") if held.get("kind") in KINDS else ONE
    reason = held.get("reason")
    record: dict[str, Any] = {
        "kind": kind,
        "questions": [_printed(find, item) for item in entry.get("question_ids") or []
                      if isinstance(item, str)],
        "reason": " ".join(reason.split())[:REASON_CHARS]
        if isinstance(reason, str) and reason.strip() else None,
    }
    if held.get("chain") in CHAIN_SOURCES:
        record["chain"] = held["chain"]
    return record


def routed(proposal: Mapping[str, Any]) -> bool:
    construction = proposal.get("construction")
    return (isinstance(construction, Mapping)
            and construction.get("strategy") == ROUTE_STRATEGY
            and construction.get("operation") is None)


def classification_record(find: Any, variable: str, proposal: Mapping[str, Any],
                          attempt_name: str) -> dict[str, Any] | None:
    """The classification that the card shows, or None with no find entry.

    ``by`` is "find". A card conversation attempt (its folder name holds
    TALK_MARK) whose strategy differs from the find gives the kind of its
    strategy and ``by`` "person": the person asked for the change."""
    found = classification_of(find, variable)
    if found is None:
        return None
    record = {"kind": found["kind"], "questions": found["questions"],
              "reason": found["reason"], "by": "find"}
    talk = TALK_MARK in str(attempt_name)
    if talk and proposal.get("status") in {"proposed", "partial"}:
        wanted = SEVERAL if routed(proposal) else ONE
        if wanted != record["kind"]:
            record.update(kind=wanted, by="person",
                          reason="the person asked for it in the card conversation")
    return record


def built_from(record: Mapping[str, Any]) -> str | None:
    """The WHAT line of a "several questions" variable: "built from 3
    questions (E1, E2, E3)". None for ONE."""
    if record.get("kind") != SEVERAL:
        return None
    questions = [str(item) for item in record.get("questions") or []]
    count = len(questions)
    if not count:
        return "built from several questions"
    text = f"built from {count} question{'' if count == 1 else 's'}"
    return text + f" ({', '.join(questions)})"


def value_columns(proposal: Mapping[str, Any]) -> int:
    """The number of source columns that the construction reads."""
    import proposal_executor  # noqa: PLC0415 - proposal_executor imports this module

    return len(proposal_executor._value_columns(proposal))


def uses_flag(record: Any, proposal: Mapping[str, Any]) -> str | None:
    """The flag of a copy or a recode of a "several questions" variable:
    "the find named 3 questions (E1, E2, E3); the proposal uses 1"."""
    if not isinstance(record, Mapping) or record.get("kind") != SEVERAL \
            or routed(proposal) or proposal.get("status") not in {"proposed", "partial"}:
        return None
    questions = [str(item) for item in record.get("questions") or []]
    used = value_columns(proposal)
    # CHANGED (2026-10-08, the arithmetic operation): a formula combines
    # several questions by design, so it gets the flag only when it uses
    # fewer columns than the find named (two, when the find named no
    # question). The flag is then the one line that shows a named question
    # that the formula leaves out. A direct copy keeps the flag.
    construction = proposal.get("construction")
    if isinstance(construction, Mapping) \
            and construction.get("operation") == "arithmetic" \
            and used >= (len(questions) or 2):
        return None
    named = (f"{len(questions)} question{'' if len(questions) == 1 else 's'} "
             f"({', '.join(questions)})") if questions else "several questions"
    return f"the find named {named}; the proposal uses {used}"


def classification_problem(proposal: Mapping[str, Any], kind: str | None,
                           *, person_basis: bool = False
                           ) -> tuple[str, str] | None:
    """The flag of routes for a "one question" variable: one line and its
    pointer, or None. The person's message (person_basis) lifts it.

    CHANGED (2026-10-27, check audit): the line is a flag of the card. It
    was a refusal: "The find marked <variable> as one question, so routes
    are refused." Owner, 2026-10-17: "checks flag, never block"."""
    if not routed(proposal) or person_basis or (kind or ONE) != ONE:
        return None
    variable = str(proposal.get("variable"))
    return (ONE_QUESTION_FLAG.format(variable=variable), "/construction/strategy")


# CHANGED (2026-10-27, check audit): the flag texts of the route rules. Each
# one becomes a limitation that the card shows in NOTES.
ONE_QUESTION_FLAG = ("The find marked {variable} as one question, but the "
                     "proposal uses routes.")
NO_SKIP_RULE_FLAG = ("Route {route}: the documents print no skip rule (no "
                     "questionnaire, and the codebook check found none), but "
                     "the chain of the route comes from the questionnaire.")
NO_DATA_STEP_FLAG = ("Route {route}: no document prints the filter of "
                     "{questions}, and the route has no data step for it.")


# ---------------------------------------------------------------------------
# Addition D: the counts of a step
# ---------------------------------------------------------------------------


def _blank(value: Any, codes: Sequence[Any] = ()) -> bool:
    if checker_layer.missing(value):
        return True
    return any(checker_layer.equal(value, code) for code in codes)


def _code(value: Any) -> Any:
    """A stored code in its JSON form: a whole number as int."""
    if isinstance(value, bool) or isinstance(value, str):
        return value
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if not math.isfinite(number):
        return None
    return int(number) if number.is_integer() else number


def _percent(part: int, whole: int) -> float:
    return round(100.0 * part / whole, 1) if whole else 0.0


def skip_pattern(question: Sequence[Any], given: Sequence[Any], *,
                 question_missing: Sequence[Any] = (),
                 given_missing: Sequence[Any] = ()) -> dict[str, Any]:
    """For each answer of the given column, and for blank (``answer``
    None): the rows, the rows where the question column has a value
    (``answered``) and their percent. A declared missing code counts as
    blank. Counts and the codes of the given column only."""
    counts: dict[Any, list[int]] = {}
    total = 0
    for asked, filter_value in zip(question, given):
        total += 1
        key = None if _blank(filter_value, given_missing) else _code(filter_value)
        held = counts.setdefault(key, [0, 0])
        held[0] += 1
        if not _blank(asked, question_missing):
            held[1] += 1
    order = sorted((key for key in counts if key is not None),
                   key=lambda key: (isinstance(key, str), str(key)
                                    if isinstance(key, str) else key))
    answers = [{"answer": key, "rows": counts[key][0], "answered": counts[key][1],
                "percent": _percent(counts[key][1], counts[key][0])}
               for key in order]
    if None in counts:
        answers.append({"answer": None, "rows": counts[None][0],
                        "answered": counts[None][1],
                        "percent": _percent(counts[None][1], counts[None][0])})
    return {"rows": total, "answers": answers}


def _bound_column(proposal: Mapping[str, Any], question_id: Any) -> str | None:
    for binding in proposal.get("bindings") or []:
        if isinstance(binding, Mapping) and binding.get("question_id") == question_id \
                and binding.get("status") == "matched":
            names = binding.get("source_ids") or []
            if names and isinstance(names[0], str):
                return names[0]
    return None


def _missing_codes(proposal: Mapping[str, Any], column: str) -> list[Any]:
    for source in proposal.get("sources") or []:
        if isinstance(source, Mapping) and source.get("id") == column:
            return list(source.get("missing_codes") or [])
    return []


def route_value_columns(construction: Any) -> dict[int, str]:
    """The column of each route that gives the value of a column (its
    assign holds source_id), by route index from 0.

    Added (2026-10-05, the number routes). Owner, 2026-10-05: "we should dadd
    that fo rall variables taht allow multi_question_construction". A route
    of firmsize_l, firmsize_u or wage_no_compen gives a fixed number or the
    value of a named column. A route with a fixed value has no entry."""
    routes = construction.get("routes") if isinstance(construction, Mapping) else None
    found: dict[int, str] = {}
    for index, route in enumerate(routes or []):
        assign = route.get("assign") if isinstance(route, Mapping) else None
        if isinstance(assign, Mapping) and isinstance(assign.get("source_id"), str):
            found[index] = assign["source_id"]
    return found


def data_routes(proposal: Mapping[str, Any]) -> list[tuple[int, Mapping[str, Any]]]:
    """The routes with the chain source "data", as (number, route)."""
    construction = proposal.get("construction")
    routes = construction.get("routes") if isinstance(construction, Mapping) else None
    return [(number, route) for number, route in enumerate(routes or [], start=1)
            if isinstance(route, Mapping) and route.get("chain_source") == DATA]


def step_counts(proposal: Mapping[str, Any],
                columns: Mapping[str, Sequence[Any]]) -> list[dict[str, Any]]:
    """The counts of each data step of each route with the chain source
    "data", computed by code from the bound columns.

    ``status``: "no_skip" (the agent marked the step), "skip" (the people
    outside the condition who answered are at most ANSWERED_ANYWAY_LIMIT
    percent of the people outside it), "above" (more), or "no_column" (a
    question of the step has no matched column in the data). Counts and the
    codes of the filter column only."""
    found: list[dict[str, Any]] = []
    for number, route in data_routes(proposal):
        for index, step in enumerate(route.get("data_steps") or [], start=1):
            if not isinstance(step, Mapping):
                continue
            record: dict[str, Any] = {
                "route": number, "step": index,
                "question": step.get("question"), "given": step.get("given"),
                "no_skip": step.get("no_skip") is True,
                "asked_if": [_code(item) for item in step.get("asked_if") or []],
            }
            asked = _bound_column(proposal, step.get("question"))
            given = _bound_column(proposal, step.get("given"))
            if asked is None or given is None or asked not in columns \
                    or given not in columns:
                record.update(status="no_column", rows=0, answers=[],
                              other_answers=None, outside_rows=0,
                              answered_anyway=0)
                found.append(record)
                continue
            pattern = skip_pattern(columns[asked], columns[given],
                                   question_missing=_missing_codes(proposal, asked),
                                   given_missing=_missing_codes(proposal, given))
            inside = record["asked_if"]
            outside_rows = answered_anyway = 0
            for item in pattern["answers"]:
                within = item["answer"] is not None and any(
                    checker_layer.equal(item["answer"], code) for code in inside)
                if not within:
                    outside_rows += item["rows"]
                    answered_anyway += item["answered"]
            answers = pattern["answers"]
            shown = answers if len(answers) <= MAX_SKIP_ANSWERS else sorted(
                answers, key=lambda item: -item["rows"])[:MAX_SKIP_ANSWERS]
            rest = [item for item in answers if item not in shown]
            if record["no_skip"]:
                status = "no_skip"
            elif answered_anyway * 100 <= ANSWERED_ANYWAY_LIMIT * outside_rows:
                # An exact comparison: 2.04% is above the limit of 2%.
                status = "skip"
            else:
                status = "above"
            record.update(
                status=status, rows=pattern["rows"],
                answers=[item for item in answers if item in shown],
                other_answers=({"rows": sum(item["rows"] for item in rest),
                                "answered": sum(item["answered"] for item in rest)}
                               if rest else None),
                outside_rows=outside_rows, answered_anyway=answered_anyway)
            found.append(record)
    return found


def _route_pointer(route: int, *parts: Any) -> str:
    return "/construction/routes/" + "/".join(str(item) for item in (route - 1, *parts))


# CHANGED (2026-10-27, check audit): step_problems and problem_message are
# gone. A data step above the answered-anyway limit and a step with no
# column in the data were refusals of the fill. Data steps change no value,
# so the card shows their counts with a flag (proposal_review.
# chain_step_lines), and a route that the person directed shows no flag.
# Owner, 2026-10-17: "checks flag, never block".


def chain_steps(route: Mapping[str, Any]) -> list[str]:
    """The steps of one route chain: each question of its questionnaire
    chain after the first. A chain of one question has no step."""
    return list(checker_layer.route_question_ids(
        route.get("questionnaire_when", route.get("when"))))[1:]


def chain_problems(proposal: Mapping[str, Any],
                   chain: Mapping[str, Any] | None) -> list[tuple[str, str]]:
    """When the codebook check found no skip rule, every step comes from
    the data. The flag of a route with a step and another chain source, and
    of a step with no data step, as (one line, pointer).

    CHANGED (2026-10-27, check audit): the lines are flags of the card.
    They were refusals. A route that the person directed gets no flag.
    Owner, 2026-10-26: "Don't add a check on what I'm saying." The question
    ids pass through schema_catalog.shown_ids."""
    if not isinstance(chain, Mapping) or chain.get("source") != DATA:
        return []
    construction = proposal.get("construction")
    routes = construction.get("routes") if isinstance(construction, Mapping) else None
    parts = schema_catalog.person_parts(dict(proposal))
    found: list[tuple[str, str]] = []
    for number, route in enumerate(routes or [], start=1):
        if not isinstance(route, Mapping) or schema_catalog.directed(
                parts, f"/construction/routes/{number - 1}"):
            continue
        steps = chain_steps(route)
        if not steps:
            continue
        if route.get("chain_source") != DATA:
            found.append((NO_SKIP_RULE_FLAG.format(route=number),
                          _route_pointer(number, "chain_source")))
            continue
        named = {step.get("question") for step in route.get("data_steps") or []
                 if isinstance(step, Mapping)}
        missing = [key for key in steps if key not in named]
        if missing:
            found.append((NO_DATA_STEP_FLAG.format(
                route=number, questions=schema_catalog.shown_ids(missing)),
                _route_pointer(number, "data_steps")))
    return found


def route_problems(proposal: Mapping[str, Any], *, kind: str | None,
                   chain: Mapping[str, Any] | None,
                   person_basis: bool = False) -> list[tuple[str, str]]:
    """The route flags of the fill, as (one line, pointer): the
    classification and the chain source.

    CHANGED (2026-10-27, check audit): the lines are flags, and the
    transport writes each one as a limitation of the proposal
    (proposal_transport._record_fill_flags). They were refusals. Both kinds
    can come together now. The counts of the data steps are no rule here:
    the card shows them. A construction that the person directed gets no
    classification flag."""
    if proposal.get("status") not in {"proposed", "partial"}:
        return []
    parts = schema_catalog.person_parts(dict(proposal))
    problem = classification_problem(
        proposal, kind,
        person_basis=person_basis or schema_catalog.directed(parts, "/construction"))
    found = [problem] if problem is not None else []
    if routed(proposal):
        found += chain_problems(proposal, chain)
    return found


# ---------------------------------------------------------------------------
# Addition D.7: the decision order
# ---------------------------------------------------------------------------


def codebook_name(name: str) -> bool:
    """True when a file name names a codebook: it holds a word of
    CODEBOOK_WORDS, or it is a .xml file."""
    folded = " ".join(re.sub(r"[_\-.]+", " ", str(name).casefold()).split())
    return Path(str(name)).suffix.casefold() == ".xml" or any(
        re.search(r"(?<![a-z])" + re.escape(word) + r"(?![a-z])", folded)
        for word in CODEBOOK_WORDS)


def needs_read(manifest: Any) -> bool:
    """True when a document list (the manifest of document_access.
    document_set) holds a file whose name is not a codebook name
    (codebook_name). A file with no name counts as no codebook.

    Added (2026-10-07, cost). The questionnaire read of LS runs only for
    such a file. Owner, 2026-10-04: "it should just be reading off the file
    names in Doc/Questionnaires, not digging deep into the files right? ...
    then if no quesitonnaire, it should just quickly inspect the codebook to
    see if skip patterns are shown and if not, it should start looking into
    the data". So a list of codebooks only gets no paid read: code checks
    the codebooks (chain_check), and the LS find works from the column
    index. A file of Doc/Technical that is not a codebook still gets the
    read (lstatus fix A2, F12)."""
    if not isinstance(manifest, Mapping):
        return False
    items = [*(manifest.get("documents") or []), *(manifest.get("files") or [])]
    return any(not codebook_name(Path(str(item.get("ref") or "")).name)
               for item in items if isinstance(item, Mapping))


def _files(survey: Path, folder: str, extensions: Iterable[str]) -> list[Path]:
    import progress  # noqa: PLC0415

    try:
        return list(progress.doc_folder_files(survey, folder, extensions))
    except OSError:
        return []


_ALL = (".pdf", ".xml", ".xlsx", ".xlsm", ".xls", ".csv", ".doc", ".docx",
        ".txt", ".rtf", ".odt", ".htm", ".html", ".json")


def _cut(text: Any, size: int = RULE_CHARS) -> str:
    words = " ".join(str(text).split())
    return words if len(words) <= size else words[:size - 3] + "..."


def _wanted(name: str, columns: set[str]) -> bool:
    return not columns or document_text.fold(name) in columns


def _ddi_rules(path: Path, columns: set[str]) -> list[dict[str, str]]:
    import questionnaire_log  # noqa: PLC0415

    if questionnaire_log.is_ddi(path) is not True:
        return []
    codebook, _reason = questionnaire_log.read_codebook(path)
    if codebook is None:
        return []
    return [{"column": item.name, "rule": _cut(item.universe)}
            for item in codebook.variables
            if item.universe and _wanted(item.name, columns)]


def _sheet_rows(path: Path) -> list[list[Any]]:
    if path.suffix.casefold() == ".csv":
        with path.open(encoding="utf-8-sig", errors="replace", newline="") as handle:
            return [row for row in csv.reader(handle)]
    from openpyxl import load_workbook  # noqa: PLC0415

    book = load_workbook(str(path), read_only=True, data_only=True)
    try:
        rows: list[list[Any]] = []
        for sheet in book.worksheets:
            held = [list(row) for row in sheet.iter_rows(values_only=True)]
            # The first sheet with a rule column gives the rows.
            if held and _rule_index(held[0]) is not None:
                return held
            rows = rows or held
        return rows
    finally:
        book.close()


def _rule_index(header: Sequence[Any]) -> int | None:
    for index, cell in enumerate(header):
        folded = " ".join(str(cell or "").casefold().replace("_", " ").split())
        if any(word in folded for word in SHEET_WORDS):
            return index
    return None


def _sheet_rules(path: Path, columns: set[str]) -> list[dict[str, str]]:
    try:
        rows = _sheet_rows(path)
    except Exception:  # noqa: BLE001 - a sheet that does not open has no rule
        return []
    if not rows:
        return []
    header = rows[0]
    rule = _rule_index(header)
    if rule is None:
        return []
    name = next((index for index, cell in enumerate(header)
                 if index != rule and any(word in str(cell or "").casefold()
                                          for word in ("name", "variable"))), 0)
    found = []
    for row in rows[1:]:
        if len(row) <= max(rule, name):
            continue
        column, text = row[name], row[rule]
        if column is None or not str(column).strip() or text is None \
                or not str(text).strip():
            continue
        if _wanted(str(column).strip(), columns):
            found.append({"column": _cut(column, 64), "rule": _cut(text)})
    return found


def search_pdfs(paths: Sequence[Path], words: Sequence[str] = SKIP_WORDS,
                limit: int | None = MAX_PAGES) -> list[dict[str, Any]]:
    """The one search of the PDF codebooks: the pages whose text holds one
    of ``words``, as {"file", "page"}, in the order of the files and pages.
    It reads the text by code.

    CHANGED (2026-10-08, chain check once): the search stops when it holds
    ``limit`` hit pages, and it extracts no more page. chain_check keeps
    only the first MAX_PAGES pages, so its answer is the same. Before, the
    search extracted every page of every PDF codebook: a 369-page PDF took
    6.9 s and 12.45 s in two measurements on a Mac, and the check ran at
    each fill batch and each [s] start. ``limit`` None searches every
    page."""
    from pypdf import PdfReader  # noqa: PLC0415

    patterns = [re.compile(r"(?<!\w)" + re.escape(document_text.fold(word))
                           + r"(?!\w)") for word in words]
    found: list[dict[str, Any]] = []
    for path in paths:
        try:
            pages = PdfReader(str(path)).pages
        except Exception:  # noqa: BLE001 - a PDF that does not open has no hit
            continue
        for number, page in enumerate(pages, start=1):
            try:
                text = document_text.fold(page.extract_text() or "")
            except Exception:  # noqa: BLE001 - a page with no text has no hit
                continue
            if any(pattern.search(text) for pattern in patterns):
                found.append({"file": path.name, "page": number})
                if limit is not None and len(found) >= limit:
                    return found
    return found


def chain_check(survey: Path | str, *, columns: Iterable[str] = (),
                search: Callable[[Sequence[Path]], list[dict[str, Any]]] = search_pdfs
                ) -> dict[str, Any]:
    """The decision order of the chain, by code, before the fill.

    1. The file names of Doc/Questionnaires. A name with no codebook word
       is a questionnaire: the result is {"source": "questionnaire"} and
       nothing else is read.
    2. With no questionnaire, the codebooks: the .xml files and the files
       whose names hold a codebook word, in Doc/Questionnaires and
       Doc/Technical. A DDI codebook gives its universe lines; an Excel or
       CSV codebook gives its rule column. Only the rows of ``columns`` (the
       shortlisted columns) count, when ``columns`` is not empty.
    3. With no rule yet, one search of the PDF codebooks for SKIP_WORDS.
    4. With no rule, {"source": "data"}: every step comes from the data.

    ``searches`` counts the searches (0 or 1) that the answer needs.

    CHANGED (2026-10-08, chain check once): steps 2 to 4 run once for each
    set of documents and columns, and the PDF search runs once for each set
    of documents. Owner, 2026-10-08: "it should do this once per survey". The answer is saved in Work/harmonization/chain-check.json
    (SAVED_NAME), keyed by the files of Doc/Questionnaires and
    Doc/Technical (the path, the size and the modification time of each)
    and by the sorted column list. A later call with the same key gets the
    saved answer and reads no document. The PDF search does not depend on
    the columns, so its pages are saved by the files only: an [s] card of
    another variable reads the codebooks again but searches no PDF again. A
    changed, added or removed file drops every saved answer. Step 1 reads
    file names only, so it is not saved. With no Work/harmonization folder,
    or a file that does not read or write, the check runs as before."""
    root = Path(survey)
    names = {document_text.fold(name) for name in columns}
    listed = sorted(_files(root, "Questionnaires", _ALL), key=lambda path: path.name)
    questionnaires = [path.name for path in listed if not codebook_name(path.name)]
    if questionnaires:
        return {"source": QUESTIONNAIRE, "questionnaires": questionnaires,
                "searches": 0}
    technical = sorted(_files(root, "Technical", _ALL), key=lambda path: path.name)
    wanted = sorted(names)
    place, held = None, {}
    try:
        place = _saved_place(root, [*listed, *technical])
        if place is not None:
            held = _read_saved(*place)
    except Exception:  # noqa: BLE001 - the saved check never stops a fill
        held = {}
    for entry in held.get("answers", []):
        if entry["columns"] == wanted:
            return entry["answer"]
    kept: dict[str, Any] = {}
    answer = _codebook_answer(listed, technical, names,
                              _saved_search(search, held, kept))
    if place is not None and _answer_ok(answer):
        try:
            _write_saved(place[0], place[1], held, wanted, answer, kept)
        except Exception:  # noqa: BLE001 - the saved check never stops a fill
            pass
    return answer


def _codebook_answer(listed: Sequence[Path], technical: Sequence[Path],
                     names: set[str],
                     search: Callable[[Sequence[Path]], list[dict[str, Any]]]
                     ) -> dict[str, Any]:
    """Steps 2 to 4 of chain_check, for a survey with no questionnaire."""
    books = [path for path in listed if codebook_name(path.name)]
    books += [path for path in technical if codebook_name(path.name)]
    for path in books:
        if path.suffix.casefold() == ".xml":
            rules = _ddi_rules(path, names)
            if rules:
                return {"source": CODEBOOK, "kind": "ddi", "codebook": path.name,
                        "rules": rules[:MAX_RULES], "searches": 0}
    for path in books:
        if path.suffix.casefold() in SHEET_EXTENSIONS:
            rules = _sheet_rules(path, names)
            if rules:
                return {"source": CODEBOOK, "kind": "sheet", "codebook": path.name,
                        "rules": rules[:MAX_RULES], "searches": 0}
    pdfs = [path for path in books if path.suffix.casefold() == ".pdf"]
    if pdfs:
        pages = search(pdfs)
        if pages:
            return {"source": CODEBOOK, "kind": "pdf",
                    "codebook": pages[0]["file"], "pages": pages[:MAX_PAGES],
                    "searches": 1}
        return {"source": DATA, "codebook": pdfs[0].name, "searches": 1,
                "reason": "the PDF codebook prints no skip word"}
    return {"source": DATA, "codebook": books[0].name if books else None,
            "searches": 0,
            "reason": ("the codebook prints no skip rule" if books
                       else "the survey has no questionnaire and no codebook")}


# ---------------------------------------------------------------------------
# The saved chain check (2026-10-08, chain check once)
# ---------------------------------------------------------------------------

# The keys of a saved answer. A questionnaire answer is never saved.
_SAVED_KEYS = frozenset({"source", "kind", "codebook", "rules", "pages",
                         "searches", "reason"})


def _saved_place(survey: Path, documents: Sequence[Path]
                 ) -> tuple[Path, list[list[Any]]] | None:
    """The saved file and the document key: [path, size, modification time
    in ns] of each document, or None when the survey has no
    Work/harmonization folder. No folder is made."""
    import questionnaire_log  # noqa: PLC0415

    home = questionnaire_log.harmonization_root(survey)
    if home is None or home.is_symlink() or not home.is_dir():
        return None
    rows: list[list[Any]] = []
    for path in documents:
        stat = path.stat()
        try:
            name = path.relative_to(survey).as_posix()
        except ValueError:
            name = path.name
        rows.append([name, int(stat.st_size), int(stat.st_mtime_ns)])
    return home / SAVED_NAME, rows


def _read_saved(path: Path, documents: list[list[Any]]) -> dict[str, Any]:
    """The saved answers and the saved PDF search of the file, when the file
    holds this document key, else {}. A link, a file that does not parse,
    another version and a part of a wrong shape are left out."""
    try:
        if path.is_symlink() or not path.is_file():
            return {}
        held = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    if not isinstance(held, dict) or held.get("version") != SAVED_VERSION \
            or held.get("documents") != documents:
        return {}
    answers = held.get("answers")
    clean: dict[str, Any] = {"answers": [
        entry for entry in (answers if isinstance(answers, list) else [])
        if isinstance(entry, dict) and isinstance(entry.get("columns"), list)
        and _answer_ok(entry.get("answer"))]}
    search = held.get("search")
    if isinstance(search, dict) and isinstance(search.get("files"), list) \
            and _pages_ok(search.get("pages")):
        clean["search"] = {"files": search["files"], "pages": search["pages"]}
    return clean


def _pages_ok(pages: Any) -> bool:
    return isinstance(pages, list) and len(pages) <= MAX_PAGES and all(
        isinstance(item, dict) and set(item) == {"file", "page"}
        and isinstance(item["file"], str) and type(item["page"]) is int
        for item in pages)


def _answer_ok(answer: Any) -> bool:
    """True when ``answer`` has the shape of a codebook or data answer of
    chain_check, so a saved answer of another shape is not used."""
    if not isinstance(answer, dict) or answer.get("source") not in (CODEBOOK, DATA) \
            or not set(answer) <= _SAVED_KEYS \
            or type(answer.get("searches")) is not int \
            or answer["searches"] not in (0, 1) \
            or not isinstance(answer.get("codebook"), (str, type(None))) \
            or not isinstance(answer.get("reason", ""), str) \
            or answer.get("kind", "pdf") not in ("ddi", "sheet", "pdf"):
        return False
    rules = answer.get("rules", [])
    if not (isinstance(rules, list) and len(rules) <= MAX_RULES and all(
            isinstance(item, dict) and set(item) == {"column", "rule"}
            and all(isinstance(value, str) for value in item.values())
            for item in rules)):
        return False
    return _pages_ok(answer.get("pages", []))


def _saved_search(search: Callable[[Sequence[Path]], list[dict[str, Any]]],
                  held: Mapping[str, Any], kept: dict[str, Any]
                  ) -> Callable[[Sequence[Path]], list[dict[str, Any]]]:
    """``search``, or the saved pages of the same PDF files. A new search
    puts its first MAX_PAGES pages in ``kept``."""
    def run(pdfs: Sequence[Path]) -> list[dict[str, Any]]:
        files = [path.name for path in pdfs]
        saved = held.get("search")
        if saved is not None and saved["files"] == files:
            return [dict(item) for item in saved["pages"]]
        pages = search(pdfs)
        kept["search"] = {"files": files,
                          "pages": [dict(item) for item in pages[:MAX_PAGES]]}
        return pages
    return run


def _write_saved(path: Path, documents: list[list[Any]], held: Mapping[str, Any],
                 columns: list[str], answer: Mapping[str, Any],
                 kept: Mapping[str, Any]) -> None:
    """Write the saved file: the document key, the answers (this one last,
    at most MAX_SAVED) and the pages of the PDF search. ``held`` is the
    clean part of the file (_read_saved). The write goes to a part file
    first, so a reader never sees half a file."""
    answers = [entry for entry in held.get("answers", [])
               if entry["columns"] != columns]
    answers.append({"columns": list(columns), "answer": dict(answer)})
    data: dict[str, Any] = {"version": SAVED_VERSION, "documents": documents,
                            "answers": answers[-MAX_SAVED:]}
    search = kept.get("search", held.get("search"))
    if search is not None and _pages_ok(search["pages"]):
        data["search"] = search
    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    try:
        part.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n",
                        encoding="utf-8")
        os.replace(part, path)
    finally:
        with contextlib.suppress(OSError):
            if part.exists():
                part.unlink()


def runtime_facts(chain: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """The part of the fill runtime: None with a questionnaire (the fill
    works as before), else the codebook rules or pages, or the data rule.

    CHANGED (2026-10-28, stale texts): the data rule said "Each route needs
    chain_source data and data_steps." Since the check audit, a route
    without them gets a flag on the card and no refusal (chain_problems),
    so the rule says that."""
    if not isinstance(chain, Mapping) or chain.get("source") not in (CODEBOOK, DATA):
        return None
    facts = {key: chain[key] for key in ("source", "kind", "codebook", "rules",
                                         "pages", "reason") if key in chain}
    facts["rule"] = (
        DATA_CHAIN_RULE if chain["source"] == DATA
        else "A step that these lines or pages print is a questionnaire step. "
             "A step that they do not print is a data step.")
    return facts


# The data rule of runtime_facts (added 2026-10-28, stale texts).
DATA_CHAIN_RULE = ("Give each route with a step chain_source data and its "
                   "data_steps. A route without them gets a flag on the card.")


# CHANGED (2026-10-07, small [s] context): the short description of a column
# argument, as section_session.COLUMN_DESCRIPTION (this module cannot import
# section_session). Owner, 2026-10-06: "no thats fine... we need
# descriptions".
COLUMN_DESCRIPTION = ("A column name of the assembled dataset, as the first "
                      "message lists it.")


def tool_schema(names: Sequence[str]) -> dict[str, Any]:
    """The schema of skip_pattern.

    CHANGED (2026-10-07, small [s] context): "question" and "given" are
    strings with their descriptions. They were enums of ``names``.
    SectionFillSession._skip_pattern refuses a name that is no column."""
    del names  # both name any column; the session checks each name
    return {
        "name": SKIP_TOOL,
        "description": (
            "Count who answered a question by the answer of its filter "
            "question. For each code of the given column, and for blank: the "
            "rows, the rows where the question column has a value, and the "
            "percent. Counts and the codes of the given column only. The "
            "given column must be a categorical column whose codes the "
            "payload lists."),
        "input_schema": {
            "type": "object",
            "properties": {
                "question": {"type": "string", "minLength": 1,
                             "description": "The question column. "
                             + COLUMN_DESCRIPTION},
                "given": {"type": "string", "minLength": 1,
                          "description": "The column of the filter question. "
                          + COLUMN_DESCRIPTION},
            },
            "required": ["question", "given"],
            "additionalProperties": False,
        },
    }


__all__ = [
    "ANSWERED_ANYWAY_LIMIT", "CHAIN_SOURCES", "DATA", "KINDS", "ONE",
    "QUESTIONNAIRE", "SAVED_NAME", "SEVERAL", "SKIP_TOOL", "built_from",
    "chain_check",
    "chain_problems", "classification_of", "classification_problem",
    "classification_record", "codebook_name", "needs_read", "route_problems",
    "route_value_columns",
    "runtime_facts", "search_pdfs", "skip_pattern", "step_counts",
    "tool_schema", "uses_flag",
]
