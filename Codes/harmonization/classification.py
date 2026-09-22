"""Derive the source case from the classification facts, in code.

Section 8.1 of the design note: the agent asserts FACTS, and code
derives the LETTER through one decision tree, written once. A wrong
letter is then impossible, only a wrong fact. The facts are stored and
the letter re-derives, so a later change to the tree re-classifies
history for free.

Three things live here:

* ``derive_case(facts)`` walks DECISION_TREE, the one tree, written as
  a data table the tests can read. A contradictory or incomplete facts
  object raises ValueError with a plain sentence naming the fault.
* ``verify_facts(facts, index, inventory)`` runs the free checks: a
  named variable must exist in the inventory, a named question must be
  in the question index, a quote must match the real label or question
  text, and a false data or questionnaire answer must carry the
  searched lists.
* ``VALID_PAIRS`` rejects the impossible cards: case D, F or H with a
  non-empty transform list. A variable that was never captured, is
  absent, or is a constant has no value to transform.

No model call and no file write happens in this module.
"""
from __future__ import annotations

from typing import Any

# The six facts of the classification object, in the schema's order.
FACT_NAMES = ("provided_in_data", "components_in_data",
              "asked_in_questionnaire", "captured_exactly", "twins",
              "constant_from_identity")

# The source cases. G and J are retired: a lookup and an imputation are
# transforms, not sources.
CASES = ("A", "B1", "B2", "C", "D", "E", "F", "H", "I")

TRANSFORM_TYPES = ("arithmetic", "lookup", "imputation")

# The decision tree of note 8.1, as a data table. One row per outcome,
# read top to bottom; the first row whose named predicates all match
# wins. A predicate the row leaves out matches anything.
#
# The predicates come from the facts:
#   constant    constant_from_identity.answer
#   twins       twins.answer
#   provided    provided_in_data.answer
#   components  "none", "one" or "several", from components_in_data
#   asked       asked_in_questionnaire.answer
#
# The tree in one line: constant -> H; twins -> I; provided and
# components -> B1; provided only: asked -> B2, not asked -> E;
# components only -> C (one component -> A); nothing in data:
# asked -> D, not asked -> F.
DECISION_TREE = (
    {"constant": True, "case": "H"},
    {"twins": True, "case": "I"},
    {"provided": True, "components": "one", "case": "B1"},
    {"provided": True, "components": "several", "case": "B1"},
    {"provided": True, "components": "none", "asked": True, "case": "B2"},
    {"provided": True, "components": "none", "asked": False, "case": "E"},
    {"provided": False, "components": "one", "case": "A"},
    {"provided": False, "components": "several", "case": "C"},
    {"provided": False, "components": "none", "asked": True, "case": "D"},
    {"provided": False, "components": "none", "asked": False, "case": "F"},
)

# Whether a case may carry a non-empty transform list. Case D was never
# captured, case F is absent, and case H is a constant from the survey's
# identity: none of the three has a value to transform.
VALID_PAIRS = {case: case not in ("D", "F", "H") for case in CASES}


# ---------------------------------------------------------------------------
# the facts and their shape
# ---------------------------------------------------------------------------


def _fact(facts: dict, name: str) -> dict:
    """One fact as a dict with a boolean answer, or raise."""
    if not isinstance(facts, dict):
        raise ValueError("the facts object must be an object, one member "
                         "per fact")
    value = facts.get(name)
    if not isinstance(value, dict):
        raise ValueError(f"the facts object is missing the fact {name}")
    answer = value.get("answer")
    if not isinstance(answer, bool):
        raise ValueError(f"the fact {name} has no true-or-false answer")
    return value


def _names(fact: dict) -> list[str]:
    """The variable names a fact grounds itself on."""
    names = [str(v) for v in fact.get("variables") or [] if str(v).strip()]
    one = str(fact.get("variable") or "").strip()
    if one and one not in names:
        names.insert(0, one)
    return names


def unpack(facts: dict) -> dict[str, Any]:
    """The five predicates of the tree, from one facts object.

    Raises ValueError with a plain sentence when the facts are
    incomplete or contradictory. Every fault names its fact.
    """
    for name in FACT_NAMES:
        _fact(facts, name)
    unknown = set(facts) - set(FACT_NAMES)
    if unknown:
        raise ValueError("the facts object carries unknown facts: "
                         + ", ".join(sorted(unknown)))

    provided = _fact(facts, "provided_in_data")
    components = _fact(facts, "components_in_data")
    asked = _fact(facts, "asked_in_questionnaire")
    twins = _fact(facts, "twins")
    constant = _fact(facts, "constant_from_identity")

    if provided["answer"] and not _names(provided):
        raise ValueError("the fact provided_in_data is true but names no "
                         "variable")
    component_names = _names(components)
    if components["answer"] and not component_names:
        raise ValueError("the fact components_in_data is true but names no "
                         "component variables")
    if asked["answer"] and not str(asked.get("question") or "").strip():
        raise ValueError("the fact asked_in_questionnaire is true but names "
                         "no question")
    if twins["answer"] and len(_names(twins)) < 2:
        raise ValueError("the fact twins is true but names fewer than two "
                         "variables")
    if constant["answer"] and (provided["answer"] or components["answer"]
                               or asked["answer"]):
        raise ValueError("the facts are contradictory: constant_from_identity "
                         "is true, but the facts also claim a source in the "
                         "data or the questionnaire")
    if twins["answer"] and not (provided["answer"] or components["answer"]):
        raise ValueError("the facts are contradictory: twins is true, but "
                         "neither provided_in_data nor components_in_data "
                         "names a variable in the data")

    kind = "none"
    if components["answer"]:
        kind = "one" if len(component_names) == 1 else "several"
    return {
        "constant": constant["answer"],
        "twins": twins["answer"],
        "provided": provided["answer"],
        "components": kind,
        "asked": asked["answer"],
    }


def derive_case(facts: dict) -> str:
    """The case letter for one facts object, through DECISION_TREE.

    ``facts`` is the "facts" member of the classification object. The
    first tree row whose predicates all match wins.
    """
    values = unpack(facts)
    for row in DECISION_TREE:
        if all(values[key] == wanted for key, wanted in row.items()
               if key != "case"):
            return row["case"]
    # The table covers every combination, so this line is unreachable
    # unless the table itself is edited into a hole.
    raise ValueError("no row of DECISION_TREE matches the facts")


# ---------------------------------------------------------------------------
# the free checks
# ---------------------------------------------------------------------------

# The facts whose false answer must carry the lists that were searched.
SEARCH_FACTS = ("provided_in_data", "components_in_data",
                "asked_in_questionnaire")


def _fold(text: Any) -> str:
    """Text case-folded with the whitespace collapsed."""
    return " ".join(str(text or "").split()).casefold()


def _quote_core(quote: str) -> str:
    """The quote without a trailing ellipsis, folded for the match."""
    text = str(quote or "").strip()
    for tail in ("...", "…"):
        if text.endswith(tail):
            text = text[: -len(tail)]
    return _fold(text)


def _inventory_labels(inventory: Any) -> dict[str, str]:
    """The inventory as {variable name: label}.

    Accepts {name: label}, {name: {"label": ...}}, or a list of rows
    with "variable" (or "name") and "label" members.
    """
    labels: dict[str, str] = {}
    if isinstance(inventory, dict):
        for name, value in inventory.items():
            if isinstance(value, dict):
                labels[str(name)] = str(value.get("label") or "")
            else:
                labels[str(name)] = str(value or "")
        return labels
    for row in inventory or ():
        if not isinstance(row, dict):
            continue
        name = row.get("variable") or row.get("name")
        if name:
            labels[str(name)] = str(row.get("label") or "")
    return labels


def _index_texts(index: Any) -> dict[str, str]:
    """The question index as {question id: question text}.

    Accepts the saved question_index.json object, a plain {id: text}
    mapping, or a list of entries.
    """
    entries = index
    if isinstance(index, dict) and "entries" in index:
        entries = index.get("entries") or []
    if isinstance(entries, dict):
        return {str(k): str(v or "") for k, v in entries.items()}
    texts: dict[str, str] = {}
    for entry in entries or ():
        if isinstance(entry, dict) and entry.get("id"):
            texts[str(entry["id"])] = str(entry.get("text") or "")
    return texts


def verify_facts(facts: dict, index: Any, inventory: Any) -> None:
    """Run the free checks over one facts object. Raise on any fault.

    The checks, per fact: every named variable must exist in the
    inventory; a named question must be in the question index; a quote
    must match the real label or question text, case-folded and with
    the whitespace collapsed; a false answer of provided_in_data,
    components_in_data or asked_in_questionnaire must carry a searched
    list; a false captured_exactly must say why. The ValueError names
    every fault found.
    """
    labels = _inventory_labels(inventory)
    texts = _index_texts(index)
    faults: list[str] = []

    for name in FACT_NAMES:
        fact = _fact(facts, name)

        for variable in _names(fact):
            if variable not in labels:
                faults.append(f"the fact {name} names the variable "
                              f"{variable}, which is not in the inventory.")
        question = str(fact.get("question") or "").strip()
        if question and question not in texts:
            faults.append(f"the fact {name} names the question {question}, "
                          "which is not in the question index.")

        if "quote" in fact:
            quote = _quote_core(fact.get("quote"))
            real: list[str] = []
            for variable in _names(fact):
                if variable in labels:
                    real.append(_fold(labels[variable]))
            if question and question in texts:
                real.append(_fold(texts[question]))
            if not quote:
                faults.append(f"the fact {name} carries an empty quote.")
            elif not real:
                faults.append(f"the fact {name} carries a quote but names "
                              "no variable and no question to match it "
                              "against.")
            elif not any(quote in text for text in real):
                faults.append(f"the fact {name} quotes "
                              f"\"{fact.get('quote')}\", which does not "
                              "match the real label or question text.")

        if not fact["answer"] and name in SEARCH_FACTS:
            searched = [s for s in fact.get("searched") or [] if str(s)]
            if not searched:
                faults.append(f"the fact {name} is false but carries no "
                              "searched list.")
        if not fact["answer"] and name == "captured_exactly" \
                and not str(fact.get("why") or "").strip():
            faults.append("the fact captured_exactly is false but does not "
                          "say why.")

    if faults:
        raise ValueError(" ".join(faults))


# ---------------------------------------------------------------------------
# the case-and-transform guard
# ---------------------------------------------------------------------------


def check_transforms_allowed(case: str, transforms: Any) -> None:
    """Raise when the case may not carry the given transform list.

    VALID_PAIRS holds the rule: case D, F or H with a non-empty
    transform list is invalid. The card checker and the classifier's
    expected_transforms check both call this one function.
    """
    if case not in VALID_PAIRS:
        raise ValueError(f"{case!r} is not a source case. The cases are "
                         + ", ".join(CASES) + ".")
    if transforms and not VALID_PAIRS[case]:
        raise ValueError(f"the case {case} never carries a transform: a "
                         "variable that is not captured, is absent, or is "
                         "a constant has no value to transform")
