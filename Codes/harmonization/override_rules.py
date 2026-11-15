"""The override question on the variable card: the rule table, the dry run
of a draft and the record of an override.

Added (2026-11-04, the override question). Owner, 2026-11-03: "And it
should be asked somewhere in the variable card, do you want to override
this rule? This is not recommended, but would you like to override this
rule? And then if you say yes, then it will continue giving the proposal
based on what you said to the agent."

Code asks the question. The agent never asks it. In a card talk with a
person (the [s] talk after a typed message), the submit of a draft runs a
dry run before its checks:

1. A form that the program cannot run stops the draft first, with no
   question: a text or a number that Stata cannot write (literal_faults), a
   copy of a column of another kind (copy_kind_fault), and a strategy or an
   operation that the card does not run (run_gate). The agent repairs the
   form or asks the person.
2. A strategy rule of the GLD contract (strategy_rule_faults) is the only
   rule that a yes can set aside. These are the contract list of the
   variable and a conditional rule whose "then" sets the strategy (the
   crosswalk rule of industrycat_isic and occup_isco). The question comes
   only when the person directed the whole construction and the draft
   passes every other check.
   CHANGED (2026-11-14, flag and do not block): no question comes now.
   When the person directed the whole construction, code applies the
   change with the override limitation, as after a yes. The card flags it.

The owner decided on 2026-10-26 that the person's marked parts pass the GLD
meaning rules with no question ("Don't add a check on what I'm saying"), so
the question covers only a rule that still stops such a part.

On yes, code adds one override limitation (needed_evidence
OVERRIDE_EVIDENCE) for each overridden rule to the draft. Its issue is the
note of the rule (fault_note). Every later check reads the limitation
through schema_with_override: _validate_candidate of the transport and
schema_catalog._validate_references, so the executor, the template, the
checker, the later fills and the export allow the strategy of the draft.
The card shows the issue of the limitation with the tag "override:", and
the do-file writes it as a "* Note:" line. Only code writes such a
limitation: own_overrides removes one that a model draft holds. It adds
back an override of the receipt of the card only in a card talk with a
person, for the same strategy and the same person-directed value. So a
later fill or second look never takes it over with no question.

An override covers only the rule whose note it holds (covered_faults), and
schema_with_override widens only the covered rules. So an override that
code adds back from the receipt never sets aside a new rule of the same
value. A rule that fires and that no override covers gets the question.
Owner, 2026-11-03: "it should be asked somewhere in the variable card, do
you want to override this rule?"

The tables at the end of this file give the group of each stop that a
change of the person can meet. A test checks that each refusal of
validate_proposal, each stop of the gate and each checker line that closes
[a] has a row. Every name here is a code name. No text holds a respondent
value or a label of a design plan.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import textwrap
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

try:
    from . import schema_catalog
except ImportError:  # Direct script/test execution from Codes/harmonization.
    import schema_catalog

HERE = Path(__file__).resolve().parent
RECORD_SCHEMA = HERE / "schemas" / "override-record.schema.json"
RECORD_NAME = "override.json"
RECORD_VERSION = 1
# The setting of the owner decision of 2026-10-26: ask only about a rule that
# still stops a part that the person directed.
MODE = "blocks_only"
PLACE = "card_talk"

# The needed_evidence of the limitation that code writes on yes. It is a
# fixed sentence, as schema_catalog.FILL_FLAG_EVIDENCE is.
OVERRIDE_EVIDENCE = "The person overrode a strategy rule of the GLD contract."

# The strategy rules of the contract. Only these take an override.
CONTRACT_LIST = "contract_strategy"
CONTRACT_CONDITION = "contract_strategy_condition"
STRATEGY_RULES = (CONTRACT_LIST, CONTRACT_CONDITION)

# The plain words of each strategy, for the card and the do-file note.
STRATEGY_WORDS = {
    "verified_gld_variable_retained": "the GLD variable kept from the data",
    "direct_copy": "a copy",
    "recode_or_standardize": "a recode",
    "multi_question_construction": "routes",
    "calculation_or_derivation": "a calculation",
    "imputation": "an imputation",
    "classification_crosswalk": "a crosswalk",
    "fixed_value_or_metadata": "a fixed value",
}
# Added (2026-11-04, the override question, text fixes): the words of a
# strategy after "<variable> is" in an override note, when the words of
# STRATEGY_WORDS do not fit there. "routes" is a plural noun, so the note
# says "built from routes".
NOTE_WORDS = {
    "multi_question_construction": "built from routes",
}

# ---------------------------------------------------------------------------
# the texts of the card and of the agent
# ---------------------------------------------------------------------------

QUESTION_ONE = "Your change breaks this rule:"
QUESTION_MANY = "Your change breaks these {count} rules:"
# The owner's question, in the words that the lead chose on 2026-11-04.
ASK_ONE = "Do you want to override this rule? We do not recommend it. [y/N] "
ASK_MANY = "Do you want to override these rules? We do not recommend it. [y/N] "
ASK_AGAIN = "Please type y or n. "
YES_ONE = ("You overrode 1 rule. The card shows it as an override, and the "
           "do-file gets a note.")
YES_MANY = ("You overrode {count} rules. The card shows them as overrides, and "
            "the do-file gets a note for each.")
NO_ONE = "The rule stays. The agent looks for the closest change that keeps it."
NO_MANY = "The rules stay. The agent looks for the closest change that keeps them."
NONE_ONE = "You gave no answer, so the rule stays, and the card does not change."
NONE_MANY = "You gave no answer, so the rules stay, and the card does not change."
TEMPLATE_LINE = ("The GLD template of {variable} can still set it to missing on "
                 "some rows, for example outside its universe. The card shows "
                 "the count after the run.")
# The tag of the NOTES line of an override on the card.
CARD_TAG = "override: "
# The answers of the question, as the lead chose them on 2026-11-04: y or
# yes is yes; n, no or Enter is no; other text gets one more ask, and a
# second unclear answer is no.
YES_ANSWERS = frozenset({"y", "yes"})
NO_ANSWERS = frozenset({"", "n", "no"})

# The answer of the submit to the agent after a no.
DECLINED_STATUS = "override_declined"
# Added (2026-11-04, the override question, text fixes): the field of
# task.json of a talk revision whose message got a no and no later yes.
# The card then does not name the message as a change that the person set
# (proposal_review.conversation_note), because the card does not hold
# that change.
DECLINED_FIELD = "override_declined"
DECLINED_DETAIL = ("The person kept these rules. Send the closest form that "
                   "keeps them, or keep the proposal and say why in one line.")
# The repair lines of a rule that a yes can set aside.
MARK_LINE = ("If this part follows the message of the person, mark the whole "
             "construction with that message. Else change it so that it "
             "keeps the rule.")
KEPT_RULE = "The person kept this rule in this message."
# Added (2026-11-14, flag and do not block): the words after the rule text in
# the answer to the agent, when code applies a change that the person
# directed although a rule of the GLD contract stops it.
DIRECTED_LINE = "Applied because the person asked. The card flags it."
KEPT_RULES = "The person kept these rules in this message."
# The check names at the end of a refusal of the dry run.
FORM_CHECK = "ChangeFormError"
RULE_CHECK = "ContractStrategyError"

# The texts of the stops of the dry run that a yes cannot pass.
LITERAL_RULE = ("Stata cannot write a value of {variable} as it is. A text "
                "holds a double quote, a backtick, a dollar sign or a line "
                "break, or a number is above the largest number that Stata "
                "stores. Ask the person how to write the value, and do not "
                "choose it yourself.")
KIND_RULE = ("{variable} takes {target}, and the column {column} holds "
             "{source}, so a plain copy does not run. Use a recode, or a copy "
             "with the conversion {conversion}.")
GATE_TEXTS = {
    "strategy_cannot_run": ("The app cannot run {strategy} for {variable}. It "
                            "runs {runnable}. Ask the person which form that "
                            "runs keeps the meaning."),
    "unknown_operation": "The app has no operation {operation}.",
    "operation_list": ("The operation {operation} is set up for {variables}. It "
                       "is not set up for {variable}. Ask the person which "
                       "form that runs keeps the meaning."),
    # Added (2026-11-04, the override question, text fixes): arithmetic has
    # no variable list. It serves each GLD variable that takes a number
    # (schema_catalog.operation_supports). The text of operation_list said
    # "set up for no variable".
    "number_operation": ("The operation {operation} is set up for each GLD "
                         "variable that takes a number. It is not set up for "
                         "{variable}. Ask the person which form that runs "
                         "keeps the meaning."),
    "code_only_operation": ("Code builds the operation {operation} only on its "
                            "own cards. " + MARK_LINE),
    "not_a_date": ("The operation {operation} reads a date, but the column "
                   "{column} is not a Stata daily date or datetime."),
}

# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------


def strategy_words(strategy: Any) -> str:
    """The plain words of one strategy."""
    return STRATEGY_WORDS.get(str(strategy), str(strategy))


def or_list(items: Iterable[str]) -> str:
    """"a", "a or b" or "a, b or c"."""
    items = [str(item) for item in items]
    if len(items) < 2:
        return "".join(items)
    return ", ".join(items[:-1]) + " or " + items[-1]


def and_list(items: Iterable[str]) -> str:
    """"a", "a and b" or "a, b and c"."""
    items = [str(item) for item in items]
    if len(items) < 2:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def utc_now() -> str:
    """The time now in UTC with the letter Z, as the card log writes it."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def canonical_sha256(value: Any) -> str:
    """The SHA-256 of the canonical JSON of a value."""
    text = json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _construction(proposal: Any) -> Mapping[str, Any] | None:
    construction = proposal.get("construction") if isinstance(proposal, Mapping) else None
    return construction if isinstance(construction, Mapping) else None


def _strategy(proposal: Any) -> str | None:
    construction = _construction(proposal)
    strategy = construction.get("strategy") if construction is not None else None
    return strategy if isinstance(strategy, str) else None


def whole_mark(proposal: Any) -> bool:
    """True when the person directed the whole construction."""
    return isinstance(proposal, dict) and schema_catalog.directed(
        schema_catalog.person_parts(proposal), "/construction")


# ---------------------------------------------------------------------------
# the override limitation
# ---------------------------------------------------------------------------


def override_limitation(note: str) -> dict[str, Any]:
    """The limitation that code adds on yes, one for each overridden rule."""
    return {"affected_refs": [], "issue": str(note),
            "needed_evidence": OVERRIDE_EVIDENCE}


def is_override(item: Any) -> bool:
    return isinstance(item, Mapping) and item.get("needed_evidence") == OVERRIDE_EVIDENCE


def override_limitations(proposal: Any) -> list[Mapping[str, Any]]:
    """The override limitations of a proposal."""
    items = proposal.get("limitations") if isinstance(proposal, Mapping) else None
    return [item for item in items or [] if is_override(item)] \
        if isinstance(items, list) else []


def strategy_override(proposal: Any) -> str | None:
    """The strategy that an override limitation allows, or None. An
    override allows only the strategy of the construction of its own
    proposal."""
    if not override_limitations(proposal):
        return None
    strategy = _strategy(proposal)
    return strategy if strategy in schema_catalog.STRATEGIES else None


# ---------------------------------------------------------------------------
# the strategy rules of the contract
# ---------------------------------------------------------------------------


def _strategy_node(node: Any) -> Any:
    """The strategy rule under properties.construction.properties of a
    schema node, or None."""
    found = node.get("properties") if isinstance(node, Mapping) else None
    found = found.get("construction") if isinstance(found, Mapping) else None
    found = found.get("properties") if isinstance(found, Mapping) else None
    return found.get("strategy") if isinstance(found, Mapping) else None


def guard_enum(schema: Any) -> list[str]:
    """The contract list of the task schema: the enum of the strategy in the
    first allOf guard. It is the effective list, so it holds the strategy
    that the arithmetic operation adds for a number output."""
    for guard in (schema.get("allOf") or []) if isinstance(schema, Mapping) else []:
        node = _strategy_node(guard)
        if isinstance(node, Mapping) and isinstance(node.get("enum"), list):
            return list(node["enum"])
    return []


def _then_strategy(node: Any) -> Any:
    found = _strategy_node(node.get("then")) if isinstance(node, Mapping) else None
    if isinstance(found, Mapping) and ("const" in found or "enum" in found):
        return found
    return None


def condition_nodes(schema: Any) -> list[tuple[str, Mapping[str, Any]]]:
    """Each conditional rule of the schema whose "then" sets the strategy,
    as (path, node). The walk follows the allOf lists, so it finds the rule
    at allOf/0/allOf/0 of industrycat_isic and occup_isco."""
    found: list[tuple[str, Mapping[str, Any]]] = []
    stack: list[tuple[str, Any]] = [("", schema)]
    while stack:
        path, node = stack.pop()
        if not isinstance(node, Mapping):
            continue
        if _then_strategy(node) is not None:
            found.append((path, node))
        for index, child in reversed(list(enumerate(node.get("allOf") or []))):
            stack.append((f"{path}/allOf/{index}".lstrip("/"), child))
    return found


def _required(node: Mapping[str, Any]) -> list[str]:
    rule = _then_strategy(node) or {}
    return [rule["const"]] if "const" in rule else list(rule.get("enum") or [])


def _matches(condition: Any, proposal: Any, schema: Any) -> bool:
    """True when the "if" part of a conditional rule holds for the draft."""
    from jsonschema import Draft7Validator  # noqa: PLC0415

    if not isinstance(condition, Mapping):
        return False
    whole = dict(condition)
    if isinstance(schema, Mapping):
        for key in ("$defs", "definitions"):
            if key in schema and key not in whole:
                whole[key] = schema[key]
    try:
        return Draft7Validator(whole).is_valid(proposal)
    except Exception:  # noqa: BLE001 - a rule that cannot be read stops nothing
        return False


def strategy_rule_faults(schema: Any, proposal: Any) -> list[dict[str, Any]]:
    """The strategy rules of the contract that stop the strategy of the
    draft: the list (the guard enum), and each conditional rule whose "if"
    holds for the draft and whose "then" does not hold the strategy. Each
    fault names its rule, its pointers and the strategy."""
    strategy = _strategy(proposal)
    # A name that is not a strategy of the catalog takes no override. The
    # schema check gives its own error for it.
    if strategy not in schema_catalog.STRATEGIES or not isinstance(schema, Mapping):
        return []
    faults: list[dict[str, Any]] = []
    allowed = guard_enum(schema)
    if allowed and strategy not in allowed:
        faults.append({"rule_id": CONTRACT_LIST,
                       "pointers": ["/construction/strategy", "/construction"],
                       "strategy": strategy, "allowed": allowed})
    for path, node in condition_nodes(schema):
        required = _required(node)
        if strategy not in required and _matches(node.get("if"), proposal, schema):
            faults.append({"rule_id": CONTRACT_CONDITION,
                           "pointers": ["/construction/strategy"],
                           "strategy": strategy, "required": required, "path": path})
    return faults


def fault_text(fault: Mapping[str, Any], variable: str) -> str:
    """The plain text of one strategy rule for the card question."""
    strategy = strategy_words(fault.get("strategy"))
    if fault.get("rule_id") == CONTRACT_LIST:
        return (f"The GLD contract of {variable} does not list {strategy}. It "
                f"lists {or_list(strategy_words(item) for item in fault.get('allowed') or [])}.")
    row = CONDITION_ROWS.get((variable, fault.get("path")))
    if row is not None:
        return row["text"]
    required = or_list(strategy_words(item) for item in fault.get("required") or [])
    return f"The GLD contract of {variable} asks for {required} in this case."


def directed_answer(fault: Mapping[str, Any], variable: str) -> str:
    """The answer to the agent for one rule that a directed change passes:
    the plain text of the rule and DIRECTED_LINE. Added (2026-11-14, flag
    and do not block)."""
    return f"{fault_text(fault, variable)} {DIRECTED_LINE}"


def fault_note(fault: Mapping[str, Any], variable: str) -> str:
    """The do-file note and the card flag of one overridden rule. It names
    what the code does and the rule that it departs from. It names no
    person (owner rule of 2026-10-27).

    CHANGED (2026-11-04, the override question, text fixes): the words
    after "{variable} is" come from NOTE_WORDS when the strategy has an
    entry, so the routes give "educat7 is built from routes here". They
    gave "educat7 is routes here"."""
    strategy = strategy_words(fault.get("strategy"))
    built = NOTE_WORDS.get(str(fault.get("strategy")), strategy)
    if fault.get("rule_id") == CONTRACT_LIST:
        return (f"{variable} is {built} here, although the GLD contract of "
                f"{variable} does not list {strategy}.")
    row = CONDITION_ROWS.get((variable, fault.get("path")))
    rule = row["rule"] if row is not None else (
        "asks for " + or_list(strategy_words(item)
                              for item in fault.get("required") or []) + " in this case")
    return f"{variable} is {built} here, although the GLD contract of {variable} {rule}."


def _override_notes(proposal: Any) -> set[str]:
    return {str(item.get("issue") or "") for item in override_limitations(proposal)}


def covered_faults(schema: Any, proposal: Any) -> list[dict[str, Any]]:
    """The strategy rules that stop the draft and that an override of the
    draft covers. An override covers one rule: its issue is the note of
    that rule (fault_note). [] for a draft with no override."""
    if strategy_override(proposal) is None:
        return []
    variable = str(proposal.get("variable"))
    notes = _override_notes(proposal)
    return [fault for fault in strategy_rule_faults(schema, proposal)
            if fault_note(fault, variable) in notes]


def uncovered_faults(schema: Any, proposal: Any) -> list[dict[str, Any]]:
    """The strategy rules that stop the draft and that no override of the
    draft covers. Each of them needs a yes of the person."""
    variable = str(proposal.get("variable")) if isinstance(proposal, Mapping) else ""
    notes = _override_notes(proposal)
    return [fault for fault in strategy_rule_faults(schema, proposal)
            if fault_note(fault, variable) not in notes]


# ---------------------------------------------------------------------------
# the widened schema
# ---------------------------------------------------------------------------


def _policy(variable: str) -> Mapping[str, Any] | None:
    try:
        policies = json.loads((schema_catalog.ROOT / "schema-policies.json")
                              .read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    found = policies.get(variable) if isinstance(policies, Mapping) else None
    return found if isinstance(found, Mapping) else None


def _refs(node: Any) -> set[str]:
    found: set[str] = set()
    stack = [node]
    while stack:
        item = stack.pop()
        if isinstance(item, Mapping):
            if isinstance(item.get("$ref"), str):
                found.add(item["$ref"])
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    return found


def _shape(variable: str, strategy: str, schema: Mapping[str, Any]) -> dict[str, Any] | None:
    """The shape of a strategy for the oneOf of the construction, or None
    when the shape names a definition that the schema does not hold."""
    try:
        shape = schema_catalog.strategy_shapes(variable, _policy(variable))[strategy]
    except (KeyError, TypeError, ValueError):
        return None
    defined = {f"#/$defs/{name}" for name in (schema.get("$defs") or {})}
    defined |= {f"#/definitions/{name}" for name in (schema.get("definitions") or {})}
    if not _refs(shape) <= defined:
        return None
    return copy.deepcopy(shape)


def _add_operation_shape(one_of: list[Any], variable: str, strategy: str,
                         operation: str, schema: Mapping[str, Any]) -> None:
    """Add the shape of ``operation`` to construction.oneOf, when the
    operation serves the variable, has ``strategy`` and has no shape there.
    Added (2026-11-14, flag and do not block)."""
    known = schema_catalog.OPERATIONS.get(operation)
    if known is None or known.strategy != strategy \
            or not schema_catalog.operation_supports(operation, variable,
                                                     directed=True):
        return
    if any(isinstance(shape, Mapping)
           and ((shape.get("properties") or {}).get("operation") or {}).get("const")
           == operation for shape in one_of):
        return
    try:
        shape = schema_catalog.operation_shape(operation, variable)
    except (KeyError, ValueError):
        return
    defined = {f"#/$defs/{name}" for name in (schema.get("$defs") or {})}
    defined |= {f"#/definitions/{name}" for name in (schema.get("definitions") or {})}
    if _refs(shape) <= defined:
        one_of.append(shape)


def schema_with_override(schema: Any, proposal: Any) -> Any:
    """The schema with the strategy of an override allowed for each rule
    that an override of the proposal covers (covered_faults): the enum of
    the contract guard for the contract list, the "then" of the conditional
    rule at its path for a conditional rule, and the shape of the strategy
    in construction.oneOf for both. A rule that no override covers keeps
    its refusal. The schema itself when no override covers a rule. A
    widened schema is a copy. The function is idempotent, so
    validate_proposal can call it on a schema that _validate_candidate
    widened before: no rule stops the draft there."""
    strategy = strategy_override(proposal)
    if strategy is None or not isinstance(schema, Mapping):
        return schema
    covered = covered_faults(schema, proposal)
    if not covered:
        return schema
    lists = any(fault["rule_id"] == CONTRACT_LIST for fault in covered)
    paths = {fault.get("path") for fault in covered if fault["rule_id"] == CONTRACT_CONDITION}
    widened = copy.deepcopy(dict(schema))
    guards = (widened.get("allOf") or []) if lists else []
    for guard in guards:
        node = _strategy_node(guard)
        enum = node.get("enum") if isinstance(node, dict) else None
        if isinstance(enum, list) and strategy not in enum:
            enum.append(strategy)
    construction = (widened.get("properties") or {}).get("construction")
    one_of = construction.get("oneOf") if isinstance(construction, dict) else None
    if isinstance(one_of, list) and not any(
            isinstance(shape, Mapping)
            and ((shape.get("properties") or {}).get("strategy") or {}).get("const") == strategy
            and "operation" not in (shape.get("properties") or {})
            for shape in one_of):
        shape = _shape(str(proposal.get("variable")), strategy, widened)
        if shape is not None:
            one_of.append(shape)
    # CHANGED (2026-11-14, flag and do not block): the shape of the operation
    # of the draft, when the operation serves the variable and has the
    # strategy of the override. The policy lists no operation for the
    # variable, so its output schema has no shape for it.
    operation = (_construction(proposal) or {}).get("operation")
    if isinstance(one_of, list) and isinstance(operation, str):
        _add_operation_shape(one_of, str(proposal.get("variable")), strategy,
                             operation, widened)
    for path, node in condition_nodes(widened):
        if path not in paths:
            continue
        rule = _then_strategy(node)
        if "const" in rule and rule["const"] != strategy:
            rule["enum"] = [rule.pop("const"), strategy]
        elif isinstance(rule.get("enum"), list) and strategy not in rule["enum"]:
            rule["enum"].append(strategy)
    return widened


# ---------------------------------------------------------------------------
# only code writes an override
# ---------------------------------------------------------------------------

# The fields of a construction that hold words, not what the code does.
_TEXT_KEYS = frozenset({"evidence_refs", "explanation", "context_basis", "width_note"})


def _bare(node: Any) -> Any:
    if isinstance(node, Mapping):
        return {key: _bare(value) for key, value in node.items() if key not in _TEXT_KEYS}
    if isinstance(node, list):
        return [_bare(item) for item in node]
    return node


def construction_key(proposal: Any) -> str | None:
    """The SHA-256 of what the construction does: the construction with its
    words and its evidence references left out. Two drafts with the same
    strategy, the same value and the same mapping have the same key."""
    construction = _construction(proposal)
    return None if construction is None else canonical_sha256(_bare(construction))


def own_overrides(candidate: dict[str, Any], held: Iterable[Mapping[str, Any]], *,
                  schema: Any, person: bool) -> list[dict[str, Any]]:
    """Only code writes an override. Remove each override limitation of a
    model draft. Then, in a card talk with a person, add back each override
    of the receipt of the card (``held``) that still applies: the draft
    keeps that strategy, the person directed the whole construction, the
    construction does the same thing (construction_key), and the rule still
    stops the draft. The result is the receipt entries that code added back.
    A fill, the second look and the resolve turn have no person, so they
    never take over an override with no question.

    An entry covers only its own rule. The limitation that code adds back
    holds the note of that rule (fault_note), so covered_faults reads it.
    A rule that fires and that no entry covers stays open: the dry run of
    the transport asks the person about it (uncovered_faults)."""
    limitations = candidate.get("limitations")
    if isinstance(limitations, list):
        candidate["limitations"] = [item for item in limitations if not is_override(item)]
    entries = [dict(entry) for entry in held or [] if isinstance(entry, Mapping)]
    if not person or not entries or not whole_mark(candidate):
        return []
    strategy = _strategy(candidate)
    key = construction_key(candidate)
    variable = str(candidate.get("variable"))
    firing = {fault["rule_id"]: fault for fault in strategy_rule_faults(schema, candidate)}
    kept: list[dict[str, Any]] = []
    for entry in entries:
        rule_id = entry.get("rule_id")
        if entry.get("strategy") != strategy or rule_id not in firing \
                or entry.get("construction_sha256") != key \
                or not isinstance(entry.get("note"), str) or not entry["note"].strip() \
                or any(item.get("rule_id") == rule_id for item in kept):
            continue
        kept.append(entry)
    if kept:
        if not isinstance(candidate.get("limitations"), list):
            candidate["limitations"] = []
        candidate["limitations"].extend(
            override_limitation(fault_note(firing[entry["rule_id"]], variable))
            for entry in kept)
    return kept


def receipt_overrides(attempt: Path | str | None) -> list[dict[str, Any]]:
    """The override entries of acceptance.json of one attempt, or []. A
    missing or unreadable receipt gives [], so a card with no receipt asks
    again."""
    if attempt is None:
        return []
    try:
        receipt = json.loads((Path(attempt) / "acceptance.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    entries = receipt.get("overrides") if isinstance(receipt, Mapping) else None
    return [dict(entry) for entry in entries or []
            if isinstance(entry, Mapping) and entry.get("rule_id") in STRATEGY_RULES] \
        if isinstance(entries, list) else []


# ---------------------------------------------------------------------------
# the stops of the dry run that a yes cannot pass
# ---------------------------------------------------------------------------


def run_gate(proposal: Any, *, runtime_strategies: Iterable[str] | None,
             column_formats: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
    """The stop of the runnable gate, or None. It copies the static part of
    section_run._cannot_run and adds the operation list of the variable.

    - A draft with an operation runs apart from the strategy list of the
      card. Its stops: an unknown operation, an operation that is not set up
      for the variable, a code-only operation with no mark of the person on
      the whole construction, and a date operation on a column that is not a
      Stata date (only when the formats are known).
    - A draft with no operation runs when its strategy is in the runtime
      list of the card (``runtime_strategies``, as the opening of the talk
      shows it). None skips this part."""
    try:
        from . import constructions  # noqa: PLC0415
    except ImportError:
        import constructions  # noqa: PLC0415
    construction = _construction(proposal)
    if construction is None:
        return None
    variable = str(proposal.get("variable"))
    strategy = construction.get("strategy")
    operation = constructions.operation_of(construction)
    if operation is not None:
        known = schema_catalog.OPERATIONS.get(operation)
        if known is None:
            return {"rule_id": "unknown_operation", "operation": operation,
                    "pointer": "/construction/operation"}
        # CHANGED (2026-11-04, the override question, text fixes): the
        # arithmetic operation has its own stop, because it has no variable
        # list. It serves each variable that takes a number.
        if operation == "arithmetic" \
                and not schema_catalog.operation_supports(operation, variable):
            return {"rule_id": "number_operation", "operation": operation,
                    "pointer": "/construction/operation"}
        if not schema_catalog.operation_supports(operation, variable, directed=True):
            return {"rule_id": "operation_list", "operation": operation,
                    "variables": list(known.variables),
                    "pointer": "/construction/operation"}
        if known.code_only and not whole_mark(proposal):
            return {"rule_id": "code_only_operation", "operation": operation,
                    "pointer": "/construction/operation"}
        if operation in constructions.DATE_OPERATIONS and column_formats is not None:
            source = construction.get("source_id")
            if isinstance(source, str) and source in column_formats \
                    and constructions.date_kind(column_formats.get(source)) is None:
                return {"rule_id": "not_a_date", "operation": operation,
                        "column": source, "pointer": "/construction/source_id"}
        return None
    if runtime_strategies is None:
        return None
    runnable = list(runtime_strategies)
    # A misspelled or missing strategy is a fault of the schema, so the
    # schema check gives its error. The gate names only a strategy of the
    # catalog that the card does not run.
    if strategy in schema_catalog.STRATEGIES and strategy not in runnable:
        return {"rule_id": "strategy_cannot_run", "strategy": strategy,
                "runnable": runnable, "pointer": "/construction/strategy"}
    return None


def gate_text(fault: Mapping[str, Any], variable: str) -> str:
    """The plain text of one stop of the gate."""
    variables = [str(name) for name in fault.get("variables") or []]
    return GATE_TEXTS[str(fault["rule_id"])].format(
        variable=variable, operation=fault.get("operation"),
        strategy=strategy_words(fault.get("strategy")),
        runnable=or_list(strategy_words(item) for item in fault.get("runnable") or []),
        variables=and_list(variables) or "no variable",
        column=fault.get("column"))


# The keys of a construction or a scope whose values Stata writes as
# literals: the targets, the source codes and the values of a condition.
_LITERAL_KEYS = frozenset({"value", "values", "target", "source_codes"})


def _writable(value: Any) -> bool:
    """True when Stata can write one literal as it is: a text with no
    double quote, backtick, dollar sign, line break or null character
    (template_adapter._literal), and a number that is finite and not above
    c(maxdouble). A large negative number is a value in Stata."""
    try:
        from . import constructions, template_adapter  # noqa: PLC0415
    except ImportError:
        import constructions  # noqa: PLC0415
        import template_adapter  # noqa: PLC0415
    if isinstance(value, bool) or value is None:
        return True
    if isinstance(value, (int, float)):
        try:
            number = float(value)
        except (OverflowError, ValueError):
            return False
        return math.isfinite(number) and number <= constructions.STATA_MAX_DOUBLE
    if isinstance(value, str):
        try:
            template_adapter._literal(value)
        except template_adapter.UnsupportedConstruction:
            return False
    return True


def literal_faults(proposal: Any) -> list[tuple[Any, ...]]:
    """The paths of the literals of the construction and the scope that
    Stata cannot write as they are: the targets, the source codes and the
    values of a condition. A path is a tuple of keys and indexes; the
    transport makes it a safe pointer."""
    found: list[tuple[Any, ...]] = []

    def walk(node: Any, path: tuple[Any, ...], literal: bool) -> None:
        if isinstance(node, Mapping):
            for key, value in node.items():
                walk(value, (*path, key), literal or key in _LITERAL_KEYS)
        elif isinstance(node, list):
            for index, value in enumerate(node):
                walk(value, (*path, index), literal)
        elif literal and not _writable(node):
            found.append(path)

    if isinstance(proposal, Mapping):
        for key in ("construction", "scope"):
            if isinstance(proposal.get(key), Mapping):
                walk(proposal[key], (key,), False)
    return found


def value_kind(schema: Any) -> str:
    """The kind of the GLD value of a task schema: string or numeric (the
    rule of proposal_executor._target_kind)."""
    value = ((schema.get("$defs") or {}).get("value") or {}) \
        if isinstance(schema, Mapping) else {}
    enum = value.get("enum") if isinstance(value, Mapping) else None
    if isinstance(value, Mapping) and (value.get("type") == "string" or (
            enum and all(isinstance(item, str) for item in enum))):
        return "string"
    return "numeric"


def copy_kind_fault(proposal: Any, schema: Any,
                    column_types: Mapping[str, str] | None) -> dict[str, Any] | None:
    """The kind stop of a plain copy, or None: a copy with the conversion
    identity of a column whose kind (``column_types``, string or numeric)
    is not the kind of the GLD value. The executor refuses it after
    acceptance ("The {variable} copy needs a {kind} source column")."""
    construction = _construction(proposal)
    if construction is None or not column_types \
            or construction.get("strategy") not in {"direct_copy", "verified_gld_variable_retained"} \
            or construction.get("operation") is not None:
        return None
    if construction.get("strategy") == "direct_copy" \
            and construction.get("conversion", "identity") != "identity":
        return None
    source = construction.get("source_id")
    kind = column_types.get(source) if isinstance(source, str) else None
    # CHANGED (2026-11-15, the column types): a text weight source with the
    # key conversion text_to_number is a number for the copy, as in the
    # executor. Code adds the key (schema_catalog.match_column_types).
    if any(isinstance(item, Mapping) and item.get("id") == source
           and item.get("conversion") == schema_catalog.TEXT_TO_NUMBER
           for item in (proposal.get("sources") or [])):
        kind = "numeric"
    if kind not in {"string", "numeric"}:
        return None
    target = value_kind(schema)
    if kind == target:
        return None
    return {"rule_id": "copy_kind", "column": source, "source": kind, "target": target,
            "pointer": "/construction/source_id"}


_KIND_WORDS = {"string": "a text", "numeric": "a number"}


def kind_text(fault: Mapping[str, Any], variable: str) -> str:
    return KIND_RULE.format(
        variable=variable, column=fault.get("column"),
        target=_KIND_WORDS.get(str(fault.get("target")), "a value"),
        source=_KIND_WORDS.get(str(fault.get("source")), "a value"),
        conversion=("lossless_numeric" if fault.get("target") == "numeric"
                    else "lossless_string"))


def column_kinds(shared: Any) -> dict[str, str]:
    """The kind of each column of the shared payload, string or numeric
    (run_common._column_types, with no refusal)."""
    result: dict[str, str] = {}
    columns = shared.get("columns") if isinstance(shared, Mapping) else None
    for record in columns if isinstance(columns, list) else []:
        if not isinstance(record, Mapping):
            continue
        name, storage = record.get("variable"), record.get("storage_type")
        if isinstance(name, str) and name and isinstance(storage, str):
            result[name] = "string" if storage.casefold().startswith("str") else "numeric"
    return result


def column_formats(shared: Any) -> dict[str, str]:
    """The display format of each column of the shared payload
    (run_common._column_formats, with no refusal)."""
    result: dict[str, str] = {}
    columns = shared.get("columns") if isinstance(shared, Mapping) else None
    for record in columns if isinstance(columns, list) else []:
        if not isinstance(record, Mapping):
            continue
        name = record.get("variable")
        if isinstance(name, str) and name:
            found = record.get("display_format")
            result[name] = found if isinstance(found, str) else ""
    return result


# ---------------------------------------------------------------------------
# the question
# ---------------------------------------------------------------------------


# Added (2026-11-04, card spacing): the widest line of a rule of the
# question. It is the prose width of the card, proposal_review.PROSE_WIDTH.
# This module cannot import proposal_review, because proposal_review imports
# this module. The width was 76.
QUESTION_WIDTH = 72
# Added (2026-11-04, card spacing): the indent of the number of a rule.
QUESTION_INDENT = "  "


def question_lines(texts: Iterable[str], width: int = QUESTION_WIDTH) -> list[str]:
    """The lines of the question before its prompt: the head line, then
    each rule with its number. A long rule wraps under its first letter, and
    no word is cut.

    CHANGED (2026-11-04, card spacing): a blank line follows the head line
    and each rule, so a blank line separates two rules and the last rule
    from the prompt. The number of a rule starts two columns in, and a rule
    wraps at QUESTION_WIDTH. Owner, 2026-11-04: "Need more white space in
    that card. Its all packed text." The record of the question leaves out
    the blank lines (request_record)."""
    texts = [str(text) for text in texts]
    lines = [QUESTION_ONE if len(texts) == 1
             else QUESTION_MANY.format(count=len(texts)), ""]
    for number, text in enumerate(texts, start=1):
        lead = f"{QUESTION_INDENT}{number}. "
        pieces = textwrap.wrap(text, max(20, width - len(lead)),
                               break_long_words=False, break_on_hyphens=False) or [text]
        lines.append(lead + pieces[0])
        lines += [" " * len(lead) + piece for piece in pieces[1:]]
        lines.append("")
    return lines


def ask_prompt(count: int) -> str:
    return ASK_ONE if count == 1 else ASK_MANY


def read_answer(ask: Callable[[str], Any], prompt: str) -> tuple[str, list[str]]:
    """The answer of the person: "yes", "no" or "none" (the end of input),
    and the typed answers, at most two. y or yes is yes; n, no or Enter is
    no. Other text gets one more ask (ASK_AGAIN), and a second unclear
    answer is no."""
    typed: list[str] = []
    for asked in (prompt, ASK_AGAIN):
        answer = ask(asked)
        if answer is None:
            return "none", typed
        typed.append(str(answer)[:200])
        word = str(answer).strip().casefold()
        if word in YES_ANSWERS:
            return "yes", typed
        if word in NO_ANSWERS:
            return "no", typed
    return "no", typed


def template_line(variable: str) -> str | None:
    """The line that a yes adds when the GLD template of the variable has
    fixed lines after the slot (template_adapter.final_rules), or None."""
    try:
        from . import template_adapter  # noqa: PLC0415
    except ImportError:
        import template_adapter  # noqa: PLC0415
    try:
        rules = template_adapter.final_rules(variable)
    except Exception:  # noqa: BLE001 - the line is only a display
        return None
    return TEMPLATE_LINE.format(variable=variable) if rules else None


def answer_lines(count: int, variable: str) -> dict[str, list[str]]:
    """The lines after each answer, by answer."""
    many = count != 1
    yes = [YES_MANY.format(count=count) if many else YES_ONE]
    line = template_line(variable)
    if line is not None:
        yes.append(line)
    return {"yes": yes, "no": [NO_MANY if many else NO_ONE],
            "none": [NONE_MANY if many else NONE_ONE]}


def declined_reply(texts: Iterable[str]) -> dict[str, Any]:
    """The answer of the submit to the agent after a no."""
    return {"status": DECLINED_STATUS, "rules": [str(text) for text in texts],
            "detail": DECLINED_DETAIL}


# ---------------------------------------------------------------------------
# the record
# ---------------------------------------------------------------------------


def _blocks(faults: Iterable[Mapping[str, Any]], texts: Iterable[str],
            notes: Iterable[str]) -> list[dict[str, Any]]:
    # CHANGED (2026-11-14, card text is never cut): the record keeps the
    # whole rule text, and the card history prints it after "Rule:". It
    # kept only the first 600 characters.
    return [{"rule_id": str(fault["rule_id"]), "group": "contract_limit",
             "text": str(text), "pointers": list(fault.get("pointers") or []),
             "note": str(note)[:600]}
            for fault, text, note in zip(faults, texts, notes)]


def request_record(*, request_id: str, card: Mapping[str, Any], message_number: int,
                   faults: list[Mapping[str, Any]], texts: list[str], notes: list[str],
                   question: list[str], held_sha256: str) -> dict[str, Any]:
    """The override_request record: the rules of the question and the exact
    lines that the card showed.

    CHANGED (2026-11-04, card spacing): the record leaves out the blank
    lines of the question (question_lines). They are white space on the
    card, and the schema asks for a text in each line."""
    return {"schema_version": RECORD_VERSION, "kind": "override_request",
            "request_id": request_id, "at": utc_now(), "card": dict(card),
            "message_number": max(int(message_number or 1), 1),
            "blocks": _blocks(faults, texts, notes),
            "question": [str(line)[:600] for line in question if str(line).strip()],
            "held_draft_sha256": held_sha256, "mode": MODE}


def answer_record(*, request_id: str, card: Mapping[str, Any], message_number: int,
                  answer: str, typed: list[str], faults: list[Mapping[str, Any]],
                  notes: list[str], person_words: str, reason: str | None,
                  new_attempt_id: str | None) -> dict[str, Any]:
    """The override_answer record: the answer and what code did. A yes names
    the overridden rules, the new attempt, the card flags and the do-file
    notes. A no or no answer names none of them. CHANGED (2026-11-14, early
    fixes): the answer "directed" of a change that the person directed in
    whole acts as a yes."""
    yes = answer in ("yes", "directed")
    record = {"schema_version": RECORD_VERSION, "kind": "override_answer",
              "request_id": request_id, "at": utc_now(), "card": dict(card),
              "message_number": max(int(message_number or 1), 1), "answer": answer,
              "typed": [str(item)[:200] for item in typed][:2],
              "overridden": ([{"rule_id": str(fault["rule_id"]),
                               "pointers": list(fault.get("pointers") or [])}
                              for fault in faults] if yes else []),
              "person_words": (str(person_words or "").strip() or "(no text)")[:4000],
              "new_attempt_id": new_attempt_id if yes else None,
              "card_flags": [(CARD_TAG + note)[:600] for note in notes] if yes else [],
              "do_file_notes": [str(note)[:600] for note in notes] if yes else []}
    if yes:
        record["reason"] = (str(reason or "").strip() or record["person_words"])[:4000]
    return record


def receipt_entries(faults: list[Mapping[str, Any]], notes: list[str], *,
                    proposal: Any, request_id: str) -> list[dict[str, Any]]:
    """The receipt entries of a yes, before the record is saved. The slot
    adds the pointer to override.json (with_answer)."""
    key = construction_key(proposal)
    return [{"rule_id": str(fault["rule_id"]), "pointers": list(fault.get("pointers") or []),
             "strategy": str(fault.get("strategy")), "request_id": request_id,
             "note": str(note)[:600], "construction_sha256": key}
            for fault, note in zip(faults, notes)]


def with_answer(entries: Iterable[Mapping[str, Any]], *, attempt_id: str,
                sha256: str) -> list[dict[str, Any]]:
    """The receipt entries with the pointer to override.json of the attempt
    where the person said yes."""
    return [{**dict(entry), "answer": {"attempt_id": attempt_id, "ref": RECORD_NAME,
                                       "sha256": sha256}}
            for entry in entries]


def validate_record(record: Any, definition: str | None = None) -> list[str]:
    """The problems of one override record, or of one receipt entry with
    ``definition`` "receipt_entry". [] for a good record. A problem names
    the place and the rule of the schema, never the value."""
    from jsonschema import Draft202012Validator  # noqa: PLC0415

    schema = json.loads(RECORD_SCHEMA.read_text(encoding="utf-8"))
    if definition is not None:
        schema = {**schema, "$ref": f"#/$defs/{definition}"}
        schema.pop("oneOf", None)
    validator = Draft202012Validator(schema)
    problems = []
    for error in validator.iter_errors(record):
        place = "/".join(str(part) for part in error.absolute_path) or "(record)"
        problems.append(f"{place}: {error.validator}")
    return sorted(set(problems))


# ---------------------------------------------------------------------------
# the checker lines that repeat an overridable rule
# ---------------------------------------------------------------------------

# The check names of the checker lines that an override turns into a review
# with the override flag, by the rule that they repeat. With no such row, a
# yes to the crosswalk rule ends in a card that the person cannot approve,
# because this line repeats the rule as blocked.
REVIEW_LINES = {("classification_crosswalk", "blocked"): CONTRACT_CONDITION}

# Added (2026-11-14, flag and do not block): the checker lines that a change
# which the person directed in whole turns into a review line with the
# override flag, with the text of the flag. They repeat no contract rule.
DIRECTED_LINES = {
    ("deferred", "fail"): ("{variable} has values here, although a normal "
                           "run leaves {variable} missing."),
}


def output_schema(variable: str) -> dict[str, Any] | None:
    """The output schema of a variable from the GLD Schema folder, or None."""
    try:
        return json.loads((schema_catalog.ROOT / "output schema"
                           / f"output_{variable}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def overridden_rules(proposal: Any, schema: Any = None) -> dict[str, str]:
    """The strategy rules that the override of the proposal sets aside, as
    {rule id: note}: each rule that fires for the strategy of the proposal
    and that an override limitation covers (covered_faults). A rule that no
    override covers is not set aside. {} for a proposal with no override."""
    if strategy_override(proposal) is None:
        return {}
    variable = str(proposal.get("variable"))
    schema = schema if schema is not None else output_schema(variable)
    return {fault["rule_id"]: fault_note(fault, variable)
            for fault in covered_faults(schema, proposal)}


def honor_overrides(variable: str, proposal: Any, findings: list[dict[str, Any]]) -> int:
    """Turn each checker line that repeats an overridden rule into a review
    line with the override flag (the metric ``override``), so [a] stays
    open. The count of the lines that changed. A proposal with no override
    changes nothing."""
    if not findings or not isinstance(proposal, Mapping):
        return 0
    rules = overridden_rules(proposal)
    # CHANGED (2026-11-14, flag and do not block): a line of DIRECTED_LINES
    # becomes a review line when the person directed the whole construction.
    directed = whole_mark(proposal)
    changed = 0
    for finding in findings:
        if not isinstance(finding, dict):
            continue
        key = (finding.get("check"), finding.get("status"))
        if directed and key in DIRECTED_LINES:
            rules = {**rules, key: DIRECTED_LINES[key].format(variable=variable)}
            rule = key
        else:
            rule = REVIEW_LINES.get(key)
        if rule is None or rule not in rules:
            continue
        finding["status"] = "review"
        metrics = finding.get("metrics")
        finding["metrics"] = {**(metrics if isinstance(metrics, Mapping) else {}),
                              "override": rules[rule]}
        changed += 1
    return changed


# ---------------------------------------------------------------------------
# the rule table
# ---------------------------------------------------------------------------
#
# The groups answer one question: what can a yes do with this stop?
#
# - contract_limit: a strategy rule of the contract. CHANGED (2026-11-14,
#   flag and do not block): when the person directed the whole
#   construction, code applies the change with no question, and the card
#   flags it with "override:". A part that the person did not direct keeps
#   the stop.
# - rule: a GLD meaning rule. A mark of the person passes it with no
#   question (owner, 2026-10-26: "Don't add a check on what I'm saying").
# - not_applicable: a variable that a normal run leaves missing by an
#   earlier decision. CHANGED (2026-11-14, flag and do not block): a change
#   that the person directed in whole passes it with no question, and the
#   checker line becomes a review line with the override flag
#   (DIRECTED_LINES).
# - form: a name, a reference, a shape, a JSON type, a value that Stata
#   cannot write, or a change that the program cannot run. No question. The
#   agent repairs the form or asks the person.
# - other_card: another card takes the change. No question.
# - protection: respondent values, money, the request audit, the envelope
#   of a tool call, the match of the result with assembled.dta, the state of
#   the session, or a mark in a turn with no person. Never a question.
# - context: a checker line that tests the context of a check, not the
#   change. No question.
# - flag: it reports and never stops a change.
#
# A stop with no row is a form: the card shows its rule text, and no
# question comes. The tests fail when a stop has no row.

GROUPS = ("contract_limit", "rule", "not_applicable", "form", "other_card",
          "protection", "context", "flag")

# The conditional strategy rules of the output schemas, by (variable, path).
CONDITION_ROWS = {
    ("industrycat_isic", "allOf/0/allOf/0"): {
        "text": ("The GLD contract of industrycat_isic asks for a crosswalk when "
                 "the crosswalk is available."),
        "rule": "asks for a crosswalk when the crosswalk is available"},
    ("occup_isco", "allOf/0/allOf/0"): {
        "text": ("The GLD contract of occup_isco asks for a crosswalk when the "
                 "crosswalk is available."),
        "rule": "asks for a crosswalk when the crosswalk is available"},
    # CHANGED (2026-11-12, section 10): the same rule of the second-job codes.
    ("industrycat_isic_2", "allOf/0/allOf/0"): {
        "text": ("The GLD contract of industrycat_isic_2 asks for a crosswalk "
                 "when the crosswalk is available."),
        "rule": "asks for a crosswalk when the crosswalk is available"},
    ("occup_isco_2", "allOf/0/allOf/0"): {
        "text": ("The GLD contract of occup_isco_2 asks for a crosswalk when the "
                 "crosswalk is available."),
        "rule": "asks for a crosswalk when the crosswalk is available"},
}

# Each refusal site of schema_catalog._validate_references, by the code text
# of its rule (the first argument of _refuse, as ast.unparse gives it) and
# its "then" text: (group, does a mark of the person pass it today).
VALIDATE_PROPOSAL_ROWS = {
    ("The recode keeps a code with no mapping row", ""): ("rule", True),
    ("'Duplicate ' + field", ""): ("form", False),
    ("Unknown GLD dependency", ""): ("form", False),
    ("'Dependency revisions must match dependencies exactly (' + '; '.join(detail) + ')'", ""):
        ("form", False),
    ("Source is absent from the approved assembly", ""): ("form", False),
    ("Unknown bound question", ""): ("form", False),
    ("Unknown binding source", ""): ("form", False),
    ("Invalid response-code binding of question",
     "The code map names a source outside source_ids"): ("form", False),
    ("Invalid response-code binding of question",
     "The code map names a code that the question does not print"): ("rule", True),
    ("Variable depends on itself", ""): ("form", False),
    ("Unknown questionnaire response code in a condition on question", ""): ("rule", True),
    ("Unknown source", ""): ("form", False),
    ("Unknown source list", ""): ("form", False),
    ("'Question input lacks evidence or binding' if data else "
     "'Questionnaire condition names an unknown question'", ""): ("form", False),
    ("Undeclared GLD dependency", ""): ("form", False),
    ("Unknown evidence reference", ""): ("form", False),
    ("'. '.join(sentences)", ""): ("form", False),
    ("A household key must be a raw_answer source", ""): ("form", False),
    ("A route column must be a raw_answer source", ""): ("form", False),
    ("A route with the chain source data needs data_steps", ""): ("form", False),
    ("data_steps need the chain source data", ""): ("form", False),
    ("A data step names an unknown question", ""): ("form", False),
    ("A data step needs two different questions", ""): ("form", False),
    # The four band problems and the ten formula problems. The executor and
    # the Stata lines repeat them, so they stay forms.
    ("BAND_PROBLEMS[kind]", ""): ("form", False),
    ("message", ""): ("form", False),
    ("Duplicate interval code", ""): ("form", False),
    ("Interval has no bounds", ""): ("form", False),
    ("Reversed interval bounds", ""): ("form", False),
    ("Unsupported open lower interval", ""): ("form", False),
    ("Age has more than one final open upper interval", ""): ("form", False),
    ("Open upper age band is not the final interval", ""): ("form", False),
    ("Age intervals overlap", ""): ("form", False),
    ("Unknown donor collapse dimension", ""): ("form", False),
    ("Exact-age normalization must preserve numeric age", ""): ("rule", True),
    ("Completed years needs birth and interview inputs", ""): ("form", False),
    ("Date roles and expression inputs disagree", ""): ("form", False),
    ("Unknown selected classification candidate", ""): ("form", False),
    ("A more detailed supported classification candidate is available", ""): ("rule", True),
    ("Classification fallback lacks the required higher-detail reviews", ""): ("form", False),
    ("A declared higher-detail candidate contradicts not-available review", ""):
        ("form", False),
    ("Higher-detail review names an unknown candidate", ""): ("form", False),
    ("Higher-detail review and candidate assessment disagree", ""): ("form", False),
    ("Alias is outside provided-source list", ""): ("form", True),
    ("Duplicate preserved name", ""): ("form", False),
    ("Provided source alias collides with output or input", ""): ("form", False),
    ("Reconstructed target needs a provided-source alias", ""): ("form", False),
}
# The kinds of the two rows above that hold several rules.
BAND_KINDS = {"two_bands": "form", "reversed": "form", "two_open": "form",
              "open_not_top": "form"}
FORMULA_KINDS = {"form": "form", "parts": "form", "raw": "form", "twice": "form",
                 "zero_term": "form", "zero_divisor": "form", "stata_terms": "form",
                 "stata_size": "form", "stata_numbers": "form", "stata_guard": "form"}

# The checks of the output schema inside validate_proposal.
SCHEMA_ROWS = {
    CONTRACT_LIST: "contract_limit",
    CONTRACT_CONDITION: "contract_limit",
    "strategy_shape": "form",
    "strategy_domain": "form",
    "directed_type": "form",
    "other_schema_error": "form",
}

# The refusals of the transport, by the code constant that holds the text.
TRANSPORT_ROWS = {
    "PERSON_NO_PERSON": "protection",
    "PERSON_BAD_REFERENCE": "form",
    "PERSON_NO_TEXT": "form",
    "DIRECTED_TYPE_RULE": "form",
    "_UNAPPROVED_DEPENDENCY": "form",
    "_STALE_DEPENDENCY": "form",
}

# The stops of the gate and the other stops of the dry run.
GATE_ROWS = {
    "strategy_cannot_run": "form",
    "unknown_operation": "form",
    "operation_list": "form",
    "number_operation": "form",
    "code_only_operation": "rule",
    "not_a_date": "form",
}
DRY_RUN_ROWS = {"literal": "form", "copy_kind": "form",
                CONTRACT_LIST: "contract_limit", CONTRACT_CONDITION: "contract_limit"}

# Each checker line that closes [a] (status blocked or fail), by (file,
# check, status): (group, the overridable rules that it repeats, how an
# override covers it). "widening": validate_proposal widens the schema, so
# the line does not come after a yes. "review": honor_overrides makes the
# line a review with the override flag. A "<status>" key names a line whose
# status the code computes. A "<columns>" key names the calls of
# Run.columns in a file, which give blocked when a column of the check is
# missing.
CHECKER_LINES = {
    # CHANGED (2026-11-14, flag and do not block): "directed" means that
    # honor_overrides makes the line a review line for a directed change.
    ("checker_layer.py", "deferred", "fail"): ("not_applicable", (), "directed"),
    ("checker_layer.py", "dependencies", "<dependency_status>"): ("protection", (), None),
    ("checker_layer.py", "dependency_revision", "blocked"): ("protection", (), None),
    ("checker_layer.py", "dependency_revision", "fail"): ("protection", (), None),
    ("checker_layer.py", "derived_source_dependency", "fail"): ("protection", (), None),
    ("checker_layer.py", "empty_result", "blocked"): ("protection", (), None),
    ("checker_layer.py", "input_preservation", "fail"): ("protection", (), None),
    ("checker_layer.py", "mapping", "blocked"): ("form", (), None),
    ("checker_layer.py", "mapping", "fail"): ("protection", (), None),
    ("checker_layer.py", "output_column", "blocked"): ("protection", (), None),
    ("checker_layer.py", "proposal", "blocked"): ("protection", (), None),
    ("checker_layer.py", "proposal", "fail"):
        ("contract_limit", (CONTRACT_LIST, CONTRACT_CONDITION), "widening"),
    ("checker_layer.py", "provided_comparison", "blocked"): ("context", (), None),
    ("checker_layer.py", "revision", "blocked"): ("protection", (), None),
    ("checker_layer.py", "revision", "fail"): ("protection", (), None),
    ("checker_layer.py", "row_stability", "blocked"): ("protection", (), None),
    ("checker_layer.py", "row_stability", "fail"): ("protection", (), None),
    ("checker_layer.py", "sources", "fail"): ("protection", (), None),
    ("checker_layer.py", "trusted_universe", "fail"): ("rule", (), None),
    ("checker_layer.py", "type_domain", "<status>"): ("form", (), None),
    ("checker_layer.py", "type_domain", "blocked"): ("context", (), None),
    ("checker_layer.py", "type_domain", "fail"): ("form", (), None),
    ("checker_layer.py", "universe", "blocked"): ("context", (), None),
    ("checker_layer.py", "universe", "fail"): ("protection", (), None),
    ("specialized_checks.py", "age_imputation", "blocked"): ("form", (), None),
    ("specialized_checks.py", "automatic_formula", "blocked"): ("protection", (), None),
    ("specialized_checks.py", "automatic_formula", "fail"): ("protection", (), None),
    ("specialized_checks.py", "classification_crosswalk", "blocked"):
        ("contract_limit", (CONTRACT_CONDITION,), "review"),
    ("specialized_checks.py", "classification_reference", "blocked"): ("context", (), None),
    ("specialized_checks.py", "classification_reference", "fail"): ("rule", (), None),
    ("specialized_checks.py", "household_heads", "blocked"): ("context", (), None),
    # CHANGED (2026-11-04, merge with the rotation panel): household_period
    # and panel_time_key give review now, and a review line leaves [a] open.
    # So the table has no row for them. They had a "blocked" row each.
    ("specialized_checks.py", "paired_interval", "fail"): ("rule", (), None),
    ("specialized_checks.py", "person_key", "blocked"): ("context", (), None),
    # CHANGED (2026-11-12, section 10): second_job_universe gives review
    # now, and a review line leaves [a] open. So the table has no row for
    # it. It had a "blocked" row and a "fail" row.
    ("specialized_checks.py", "subnatidsurvey_design", "blocked"): ("context", (), None),
    ("specialized_checks.py", "subnatidsurvey_design", "fail"): ("rule", (), None),
    ("specialized_checks.py", "wage_unit_pair", "fail"): ("rule", (), None),
    ("specialized_checks.py", "<columns>", "blocked"): ("context", (), None),
}
