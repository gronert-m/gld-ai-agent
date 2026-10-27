"""The recode label rule: a label for every observed stored code of a recode.

Added (2026-10-01, B4b item 14). Owner, 2026-10-01, on the THA 2003 educat7
card: "It says no label for the source variable but it was able to fill this
up. How did it know that 1 is no education? Maybe we need a map output there
showing how those missing labels map to the labels in the questionnaire or
codebook". The spec: "When the dataset has no value label, each row carries
the label that the agent used and its source (document and page or sheet);
the runtime checks the quote; a code with no cited label stays missing. The
card shows it."

A code label source is the question, the codebook entry or the sheet row
that gives the label of a stored code with no value label. The proposal puts
it in ``questions`` and maps the stored code to one of its options through a
matched binding ``code_map`` (decision B4b-D3). The rule (decision B4b-D4):
for a meaning recode (strategy recode_or_standardize, no operation, unmapped
missing_and_flag), each observed stored code in a mapping row needs a label
from the dataset or from a code label source whose quote the runtime finds
on the cited page.

CHANGED (2026-10-17, the label checks flag): the rule never refuses a
proposal. Owner, 2026-10-17: "Please stop having so strict checks. Remove
the checks. Checking the page and the code, and letting that block the
proposal." Each fault becomes one flag line of the column (flag_texts),
which the proposal keeps as a limitation, and the card shows it in NOTES.
The code keeps the agent's mapping. The person decides on the card.

CHANGED (2026-10-20, no quote rule): a code label source with no quote is a
label source. It gives no flag. Owner, 2026-10-17: "I don't want that rule.
I only want the page." The output schema keeps the page: every question
cites a page. A quote that code does not find on the cited page still gives
its flag (quote_not_found). Owner decision of 2026-10-20 on the issue list:
"Yes, don't refuse."

Pure functions. No model call and no data row. A repair message holds no
label text. A flag names the agent's target of each code, with its GLD
label from the contract. This module never imports proposal_review,
because proposal_review imports it.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import json
from typing import Any, Callable, Mapping, Sequence

try:
    from . import checker_layer, schema_catalog
except ImportError:  # Direct script/test execution from Codes/harmonization.
    import checker_layer
    import schema_catalog


GATED_STRATEGY = "recode_or_standardize"
# CHANGED (2026-10-17, the label checks flag): the needed_evidence of the
# limitation that holds the flag of the rule (proposal_transport). It marks
# the generated flag, so a later revision replaces it and the card names the
# file of each cited document in it.
FLAG_EVIDENCE = "A verified codebook or questionnaire label mapping."
GATED_UNMAPPED = "missing_and_flag"
SHOWN_CODES = 5
CODE_CUT = 12
POINTER_LIMIT = 40


# ---------------------------------------------------------------------------
# the stored keys (moved from proposal_review, CHECKER K6)
# ---------------------------------------------------------------------------


def _terminal_text(value: Any) -> str:
    """A private copy of proposal_review._terminal_text: control characters
    become spaces."""
    text = str(value or "").replace("\r", " ").replace("\n", " ")
    return "".join(character if character >= " " and character != "\x7f" else " "
                   for character in text)


def _scalar_text(value: Any) -> str:
    """A private copy of proposal_review._scalar_text: one literal."""
    try:
        rendered = json.dumps(value, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError):
        rendered = str(value)
    return _terminal_text(rendered)


def code_key(value: Any) -> str:
    """One text per stored code: 1 and 1.0 are the same numeric code."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return _scalar_text(value)


def stored_key(value: Any, kind: Any = None) -> str:
    """One text per stored code on both sides of a comparison.

    Moved from proposal_review._stored_key (B4b item 14). The profile of a
    numeric column can hold the stored code 1 as the text "1.0". A numeric
    column, or a number in a column without a profile, gets its code as a
    plain decimal without an exponent, so 1, 1.0 and "1.0" all give "1".
    Other codes keep ``code_key``."""
    numeric = kind == "numeric" or (
        kind is None and isinstance(value, (int, float))
        and not isinstance(value, bool))
    if numeric and not isinstance(value, bool) and value is not None:
        try:
            number = Decimal(str(value).strip())
        except (InvalidOperation, ValueError):
            number = None
        if number is not None and number.is_finite():
            if number == number.to_integral_value():
                return str(int(number))
            return format(number.normalize(), "f")
    return code_key(value)


class ObservedLabels(dict):
    """The effective label ("" for none) of each observed stored code of one
    column, by stored key. ``kind`` is the profile kind of the column, so a
    mapping code gets the same key as the profile."""

    def __init__(self, labels: Mapping[str, str], kind: Any = None) -> None:
        super().__init__(labels)
        self.kind = kind


def observed_labels(profile_row: Any) -> ObservedLabels | None:
    """The stored key and the effective label of each value row of one
    categorical profile column, or None when its status is not
    ``enumerated`` (for example a withheld column). Only a column whose
    values are listed is gated."""
    if not isinstance(profile_row, Mapping) \
            or profile_row.get("status") != "enumerated":
        return None
    kind = profile_row.get("kind")
    labels: dict[str, str] = {}
    for value in profile_row.get("values") or []:
        if isinstance(value, Mapping):
            labels[stored_key(value.get("raw_value"), kind)] = _terminal_text(
                value.get("effective_value_label")).strip()
    return ObservedLabels(labels, kind)


# ---------------------------------------------------------------------------
# the code label source
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LabelSource:
    """The question that gives the label of one stored code."""

    label: str
    question_id: str
    printed_id: str | None
    document_id: str
    page: int | None
    sheet: str | None
    evidence_ids: tuple[str, ...]


def _questions(proposal: Mapping[str, Any]) -> dict[Any, Mapping[str, Any]]:
    return {item.get("id"): item for item in proposal.get("questions") or []
            if isinstance(item, Mapping)}


def _evidence(proposal: Mapping[str, Any]) -> dict[Any, tuple[int, Mapping[str, Any]]]:
    return {item.get("id"): (index, item)
            for index, item in enumerate(proposal.get("evidence") or [])
            if isinstance(item, Mapping)}


def _document_of(reference: Any, question_document: str) -> tuple[str, str | None]:
    """The document id and the sheet of one evidence reference
    ("<document id>" or "<document id>:<sheet name>")."""
    reference = str(reference or "")
    if reference == question_document:
        return question_document, None
    if reference.startswith(question_document + ":"):
        return question_document, reference[len(question_document) + 1:] or None
    document, _, sheet = reference.partition(":")
    return document, sheet or None


def label_source(proposal: Mapping[str, Any], column: str, key: str,
                 kind: Any = None) -> LabelSource | None:
    """The first matched binding of the column whose code map maps the
    stored key to a question code with an option label, as a LabelSource;
    else None.

    The same rule as the B1 card label (proposal_review._code_map_label,
    which calls this function)."""
    questions = _questions(proposal)
    evidence = _evidence(proposal)
    for binding in proposal.get("bindings") or []:
        if not isinstance(binding, Mapping) or binding.get("status") != "matched":
            continue
        if column not in (binding.get("source_ids") or []):
            continue
        question = questions.get(binding.get("question_id"))
        if not isinstance(question, Mapping):
            continue
        for link in binding.get("code_map") or []:
            if not isinstance(link, Mapping) or link.get("source_id") != column:
                continue
            if not any(stored_key(code, kind) == key
                       for code in link.get("stored_codes") or []):
                continue
            wanted = code_key(link.get("question_code"))
            for option in question.get("options") or []:
                if not isinstance(option, Mapping) \
                        or code_key(option.get("code")) != wanted:
                    continue
                label = _terminal_text(option.get("text_en")).strip()
                if not label:
                    continue
                document = str(question.get("document_id") or "")
                refs = tuple(str(item) for item in question.get("evidence_refs") or []
                             if isinstance(item, str))
                # The sheet comes from a questionnaire evidence item of the
                # question that cites its document.
                sheet = None
                for ref in refs:
                    held = evidence.get(ref)
                    if held is None or held[1].get("kind") != "questionnaire":
                        continue
                    cited, sheet = _document_of(held[1].get("reference"), document)
                    if cited == document and sheet:
                        break
                    sheet = None
                page = question.get("page")
                printed = question.get("printed_id")
                return LabelSource(
                    label=label,
                    question_id=_terminal_text(binding.get("question_id")).strip(),
                    printed_id=(_terminal_text(printed).strip() or None)
                    if isinstance(printed, str) else None,
                    document_id=document,
                    page=page if isinstance(page, int) and not isinstance(page, bool)
                    else None,
                    sheet=sheet,
                    evidence_ids=refs)
    return None


# ---------------------------------------------------------------------------
# the rule
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Problem:
    """One fault of the recode label rule. ``kind`` is "no_label" or
    "quote_not_found". The fields hold names, codes, ids and page numbers,
    never a label text.

    CHANGED (2026-10-17, the label checks flag): ``targets`` holds the
    target of the mapping row of each code, in the order of ``keys``, for
    the flag line (flag_texts). A quote_not_found fault names its question
    in ``question``. CHANGED (2026-10-20, no quote rule): a label source
    with no quote gives no fault."""

    kind: str
    column: str
    keys: tuple[str, ...]
    pointers: tuple[str, ...]
    evidence_id: str = ""
    page: int | None = None
    document_id: str = ""
    question: str = ""
    targets: tuple[Any, ...] = ()


def gated(construction: Any) -> bool:
    """True for a meaning recode: strategy recode_or_standardize, no
    operation, unmapped missing_and_flag."""
    return (isinstance(construction, Mapping)
            and construction.get("strategy") == GATED_STRATEGY
            and construction.get("operation") is None
            and construction.get("unmapped") == GATED_UNMAPPED)


def _normal(text: Any) -> str:
    return checker_layer._normal(text)


def _quote_check(proposal: Mapping[str, Any], source: LabelSource,
                 texts: Callable[[str, int], Sequence[str]]
                 ) -> tuple[bool, tuple[int, Mapping[str, Any]] | None]:
    """(checked, the first quoted evidence item). The label source is
    checked when one questionnaire evidence item of the question has a
    nonempty quote that the runtime finds in the text of its page or in a
    find or extract text of that page. For a question with the wording
    original_english, the option label must also be on that page or in
    that quote."""
    question = _questions(proposal).get(source.question_id) or {}
    original = question.get("wording") == "original_english"
    evidence = _evidence(proposal)
    first: tuple[int, Mapping[str, Any]] | None = None
    for ref in source.evidence_ids:
        held = evidence.get(ref)
        if held is None:
            continue
        index, item = held
        if item.get("kind") != "questionnaire":
            continue
        quote = item.get("quote")
        if not isinstance(quote, str) or not quote.strip():
            continue
        if first is None:
            first = held
        page = item.get("page")
        if not isinstance(page, int) or isinstance(page, bool):
            page = source.page
        if not isinstance(page, int):
            continue
        document, _sheet = _document_of(item.get("reference"), source.document_id)
        try:
            found = [text for text in texts(document, page) or []
                     if isinstance(text, str) and text]
        except Exception:  # noqa: BLE001 - a page that cannot be read
            found = []
        normal_quote = _normal(quote)
        if not normal_quote or not any(normal_quote in _normal(text)
                                       for text in found):
            continue
        if original:
            label = _normal(source.label)
            if not (label in normal_quote
                    or any(label in _normal(text) for text in found)):
                continue
        return True, held
    return False, first


def problems(proposal: Mapping[str, Any],
             profiles: Mapping[str, ObservedLabels | Mapping[str, str] | None],
             texts: Callable[[str, int], Sequence[str]]) -> list[Problem]:
    """The faults of the recode label rule in one proposal, or [].

    ``profiles`` maps a column to its ``observed_labels`` (None for a
    column that is not gated). ``texts(document_id, page)`` returns the
    page text and the find or extract texts of that page."""
    construction = proposal.get("construction")
    if not gated(construction):
        return []
    column = construction.get("source_id")
    if not isinstance(column, str):
        return []
    observed = profiles.get(column)
    if observed is None:
        return []
    kind = getattr(observed, "kind", None)
    missing: dict[str, None] = {}
    rows: dict[int, None] = {}
    sources: dict[str, tuple[LabelSource, list[str]]] = {}
    # The target of the first mapping row of each code (2026-10-17).
    targets: dict[str, Any] = {}
    # CHANGED (2026-10-27, the card agent marks): the codes of a mapping row
    # that the person directed get no fault, so the card shows no flag for
    # them. Every other code keeps its fault. Owner, 2026-10-26: "Don't add a
    # check on what I'm saying."
    parts = schema_catalog.person_parts(dict(proposal))
    for index, item in enumerate(construction.get("mapping") or []):
        if not isinstance(item, Mapping) \
                or schema_catalog.directed(parts, f"/construction/mapping/{index}"):
            continue
        for code in item.get("source_codes") or []:
            key = stored_key(code, kind)
            if key not in observed or observed[key]:
                # An unobserved code changes no row, and a dataset label is
                # enough.
                continue
            targets.setdefault(key, item.get("target"))
            source = label_source(proposal, column, key, kind)
            if source is None:
                missing[key] = None
                rows[index] = None
                continue
            held = sources.setdefault(source.question_id, (source, []))
            if key not in held[1]:
                held[1].append(key)
    found: list[Problem] = []
    if missing:
        found.append(Problem(
            kind="no_label", column=column, keys=tuple(missing),
            pointers=tuple([f"/construction/mapping/{index}/source_codes"
                            for index in rows] + ["/bindings"]),
            targets=tuple(targets.get(key) for key in missing)))
    for source, keys in sources.values():
        checked, first = _quote_check(proposal, source, texts)
        # CHANGED (2026-10-20, no quote rule): a label source with no quote
        # gives no fault. The schema keeps its page.
        if checked or first is None:
            continue
        index, item = first
        page = item.get("page")
        found.append(Problem(
            kind="quote_not_found", column=column, keys=tuple(keys),
            pointers=(f"/evidence/{index}/quote",),
            evidence_id=_terminal_text(item.get("id")).strip(),
            page=page if isinstance(page, int) and not isinstance(page, bool)
            else source.page,
            document_id=_document_of(item.get("reference"),
                                     source.document_id)[0],
            question=source.printed_id or source.question_id,
            targets=tuple(targets.get(key) for key in keys)))
    return found


def _cut(text: str, width: int) -> str:
    text = _terminal_text(text).strip()
    return text if len(text) <= width else text[:max(width - 3, 1)] + "..."


def _codes_text(keys: Sequence[str]) -> str:
    shown = [_cut(key, CODE_CUT) for key in keys[:SHOWN_CODES]]
    more = len(keys) - len(shown)
    return ", ".join(shown) + (f" and {more} more" if more > 0 else "")


def _merged(found: Sequence[Problem]) -> list[Problem]:
    """One no_label problem per column: the codes of each no_label problem
    of the column together, in order."""
    merged: list[Problem] = []
    for problem in found:
        if problem.kind == "no_label":
            for index, earlier in enumerate(merged):
                if earlier.kind == "no_label" and earlier.column == problem.column:
                    keys = tuple(dict.fromkeys([*earlier.keys, *problem.keys]))
                    pointers = tuple(dict.fromkeys(
                        [*earlier.pointers, *problem.pointers]))
                    merged[index] = Problem("no_label", problem.column, keys, pointers)
                    break
            else:
                merged.append(problem)
        else:
            merged.append(problem)
    return merged


def problem_message(found: Sequence[Problem]) -> str:
    """The repair message of the rule. Codes are cut to 12 characters each,
    and at most 5 are shown. A label text never goes into the message."""
    parts: list[str] = []
    pointers: list[str] = []
    for problem in _merged(found):
        if problem.kind == "no_label":
            many = len(problem.keys) > 1
            parts.append(
                f"Stored code{'s' if many else ''} {_codes_text(problem.keys)} of "
                f"{_cut(problem.column, 40)} {'have' if many else 'has'} no value "
                "label and no checked label source. Bind the column to the "
                "question, codebook entry or sheet row that prints them, with a "
                "quote that the runtime finds on its page, or leave the codes "
                "out of the recode and declare them missing codes.")
        else:
            parts.append(
                f"The quote of evidence {_cut(problem.evidence_id, 40)} is not on "
                f"page {problem.page} of {_cut(problem.document_id, 60)}, so the "
                f"labels of question {_cut(problem.question, 40)} are not checked.")
        pointers += [pointer for pointer in problem.pointers
                     if pointer not in pointers]
    return (" ".join(parts) + " (SourceLabelError at proposal:"
            + ",".join(pointers[:POINTER_LIMIT]) + ")")


def problem_pointers(found: Sequence[Problem]) -> list[str]:
    """The JSON pointers to repair, in order, each once."""
    pointers: list[str] = []
    for problem in found:
        pointers += [pointer for pointer in problem.pointers
                     if pointer not in pointers]
    return pointers[:POINTER_LIMIT]


class SourceLabelError(ValueError):
    """A recode maps an observed stored code with no checked label."""


# ---------------------------------------------------------------------------
# the flag line (2026-10-17, the label checks flag)
# ---------------------------------------------------------------------------


def _code_list(keys: Sequence[str]) -> str:
    """Every code, never cut: "code 9", "codes 4 and 5", "codes 1, 2 and 3"."""
    shown = [_terminal_text(key).strip() for key in keys]
    if len(shown) == 1:
        return "code " + shown[0]
    return "codes " + ", ".join(shown[:-1]) + " and " + shown[-1]


def _gld_value(labels: Sequence[Any], value: Any) -> str:
    """One target with its GLD label from the contract: "1 Paid employee",
    or the target alone. A null target is "missing"."""
    if value is None:
        return "missing"
    text = _scalar_text(value) if not isinstance(value, str) \
        else _terminal_text(value).strip()
    for item in labels:
        if isinstance(item, Mapping) and not isinstance(value, bool) \
                and item.get("value") == value:
            label = _terminal_text(item.get("label")).strip()
            return f"{text} {label}" if label else text
    return text


def _contract_labels(variable: Any) -> list[Any]:
    """The GLD value labels of the contract of the variable, or []."""
    try:
        record = checker_layer.contract(str(variable)) or {}
    except (OSError, ValueError, TypeError):
        return []
    knowledge = record.get("x-gld") if isinstance(record, Mapping) else None
    labels = knowledge.get("value_labels") if isinstance(knowledge, Mapping) else None
    return list(labels) if isinstance(labels, list) else []


def _mapped(problem: Problem, labels: Sequence[Any]) -> str:
    """The sentence of the agent's targets of a no_label fault."""
    if not problem.keys or len(problem.targets) != len(problem.keys):
        return ""
    pairs = list(zip(problem.keys, problem.targets))
    if len(pairs) == 1:
        return f"The agent mapped it to {_gld_value(labels, pairs[0][1])}."
    parts = [f"{_code_list([key])} to {_gld_value(labels, target)}"
             for key, target in pairs]
    return ("The agent mapped " + ", ".join(parts[:-1]) + " and " + parts[-1]
            + ".")


def _where(problem: Problem) -> str:
    """ "page 12 of codebook" or "codebook" (a citation with no page)."""
    document = _terminal_text(problem.document_id).strip() or "the cited document"
    return f"page {problem.page} of {document}" if problem.page is not None \
        else document


def _flag_sentences(problem: Problem, labels: Sequence[Any]) -> list[str]:
    """The plain sentences of one fault. Every code is listed."""
    codes = _code_list(problem.keys)
    column = _terminal_text(problem.column).strip()
    many = len(problem.keys) > 1
    if problem.kind == "quote_not_found":
        sentences = [f"The labels of {codes} of {column} come from "
                     f"{_where(problem)}."]
        sentences.append("Code did not find the quote on that page."
                         if problem.page is not None else
                         "The citation gives no page, so code did not check the quote.")
        return sentences
    # CHANGED (2026-10-20, no quote rule): no sentence says that a label
    # source cites no quote. A no_label fault has no label source.
    first = (f"{codes[0].upper()}{codes[1:]} of {column} "
             f"{'have' if many else 'has'} no value label and no cited source.")
    mapped = _mapped(problem, labels)
    return [first] + ([mapped] if mapped else [])


def flag_texts(found: Sequence[Problem], variable: Any = None) -> dict[str, str]:
    """One flag text for each column of the faults, in order, for the NOTES
    of the card. Added (2026-10-17, the label checks flag).

    Owner, 2026-10-17: "Please stop having so strict checks. Remove the
    checks." A fault no longer refuses the proposal. It becomes this flag,
    which lists every code and is never cut, for example (invented) "Code
    9 of q31 has no value label and no cited source. The agent mapped it to
    1 Paid employee." ``variable`` gives the contract, so a target shows
    its GLD label. The flag holds codes, pages, document ids and the
    agent's targets. It never holds a quote."""
    labels = _contract_labels(variable) if variable is not None else []
    texts: dict[str, list[str]] = {}
    for problem in _merged_flags(found):
        texts.setdefault(problem.column, []).extend(
            _flag_sentences(problem, labels))
    return {column: " ".join(sentences) for column, sentences in texts.items()}


def _merged_flags(found: Sequence[Problem]) -> list[Problem]:
    """The faults with one no_label fault with no question per column: the
    codes and the targets of each such fault together, in order."""
    merged: list[Problem] = []
    for problem in found:
        if problem.kind == "no_label" and not problem.question:
            for index, earlier in enumerate(merged):
                if earlier.kind == "no_label" and not earlier.question \
                        and earlier.column == problem.column:
                    keys = tuple(dict.fromkeys([*earlier.keys, *problem.keys]))
                    whole = all(len(item.targets) == len(item.keys)
                                for item in (earlier, problem))
                    pairs = {**dict(zip(problem.keys, problem.targets)),
                             **dict(zip(earlier.keys, earlier.targets))}
                    merged[index] = Problem(
                        "no_label", problem.column, keys,
                        tuple(dict.fromkeys([*earlier.pointers, *problem.pointers])),
                        targets=tuple(pairs.get(key) for key in keys)
                        if whole else ())
                    break
            else:
                merged.append(problem)
        else:
            merged.append(problem)
    return merged
