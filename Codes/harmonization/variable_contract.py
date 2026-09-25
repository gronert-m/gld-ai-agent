"""Compile and enforce the machine part of one GLD knowledge page.

The YAML front matter is the source of the contract.  The Markdown body is
guidance for a person and a model; this module never tries to turn prose into
rules.  Compilation is deterministic, and validation fails closed on unknown
fields, duplicate YAML keys, and internally inconsistent policies.

The validators return small receipts containing decisions and counts only.
They raise ``ValueError`` on a contract violation.  A model's claim that a
higher-priority source is unavailable cannot be proved from metadata alone, so
that claim returns ``review_required`` rather than ``pass``.
"""
from __future__ import annotations

import copy
from decimal import Decimal
import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any

import variable_tool_registry as tool_registry


HERE = Path(__file__).resolve().parent
CONTRACT_SCHEMA_PATH = HERE / "schemas" / "variable-contract.schema.json"
COMPILER_VERSION = "1"

TRANSFORM_TYPES = frozenset(("arithmetic", "lookup", "imputation"))
CHECK_STATUSES = frozenset(("pass", "not_applicable", "review_required"))

_PAGE_FIELDS = frozenset((
    "variable_id", "canonical_label", "variable_name", "module_id",
    "gld_version", "schema_version", "status", "tier",
    "unit_of_analysis", "mapping_role", "data_type", "storage_kind",
    "value_codes", "allowed_range", "derived_from", "derives_to", "country_parameters",
    "prerequisites", "rules", "exceptions", "external_standards",
    "source_hints", "benchmarks", "binding",
))
_REQUIRED_PAGE_FIELDS = _PAGE_FIELDS - frozenset((
    "benchmarks", "binding", "storage_kind"))
_BINDING_FIELDS = frozenset(("source_policy", "imputation_policy", "checks"))
_FRONT_MATTER = re.compile(
    r"\A---[ \t]*\r?\n(?P<yaml>.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)


class ContractError(ValueError):
    """A page or a compiled variable contract is invalid."""


def _schema() -> dict[str, Any]:
    return json.loads(CONTRACT_SCHEMA_PATH.read_text(encoding="utf-8"))


def _plain_error(prefix: str, exc: Exception) -> ContractError:
    problem = getattr(exc, "problem", None) or str(exc)
    mark = getattr(exc, "problem_mark", None)
    if mark is not None:
        problem = f"{problem} at line {mark.line + 1}, column {mark.column + 1}"
    return ContractError(f"{prefix}: {problem}")


def _load_yaml_unique(text: str) -> dict[str, Any]:
    """Safe-load one mapping and reject YAML's silent duplicate-key rule."""
    try:
        import yaml  # noqa: PLC0415
    except ImportError as exc:  # pragma: no cover - installation fault
        raise ContractError("compiling a GLD variable contract requires PyYAML") from exc

    class UniqueKeyLoader(yaml.SafeLoader):
        pass

    def construct_mapping(loader, node, deep=False):
        mapping = {}
        for key_node, value_node in node.value:
            key = loader.construct_object(key_node, deep=deep)
            try:
                already = key in mapping
            except TypeError as exc:
                raise yaml.constructor.ConstructorError(
                    "while constructing a mapping", node.start_mark,
                    "found an unhashable key", key_node.start_mark) from exc
            if already:
                raise yaml.constructor.ConstructorError(
                    "while constructing a mapping", node.start_mark,
                    f"found duplicate key {key!r}", key_node.start_mark)
            mapping[key] = loader.construct_object(value_node, deep=deep)
        return mapping

    UniqueKeyLoader.add_constructor(
        yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, construct_mapping)
    try:
        value = yaml.load(text, Loader=UniqueKeyLoader)
    except yaml.YAMLError as exc:
        raise _plain_error("the GLD page has invalid YAML front matter", exc) from exc
    if not isinstance(value, dict):
        raise ContractError("the GLD page front matter must be one YAML object")
    if any(not isinstance(key, str) for key in value):
        raise ContractError("every GLD page front-matter key must be text")
    return value


def split_page(text: str) -> tuple[dict[str, Any], str]:
    """Return (front-matter mapping, Markdown guidance) for one page."""
    if not isinstance(text, str):
        raise TypeError("a GLD knowledge page must be text")
    match = _FRONT_MATTER.match(text)
    if match is None:
        raise ContractError("the GLD page must begin with a closed YAML front-matter block")
    metadata = _load_yaml_unique(match.group("yaml"))
    guidance = text[match.end():].lstrip("\r\n")
    return metadata, guidance


def _read_page(path_or_text: Path | str,
               source_name: str | None) -> tuple[str, str]:
    if isinstance(path_or_text, Path):
        path = path_or_text
        text = path.read_text(encoding="utf-8")
        return text, str(source_name or path)
    if not isinstance(path_or_text, str):
        raise TypeError("compile_page expects a path or the page text")
    if "\n" in path_or_text or "\r" in path_or_text \
            or path_or_text.lstrip().startswith("---"):
        return path_or_text, str(source_name or "<memory>")
    path = Path(path_or_text)
    if path.is_file():
        return path.read_text(encoding="utf-8"), str(source_name or path)
    # A one-line value is still treated as text, so split_page returns the
    # useful front-matter error instead of an unrelated file-not-found error.
    return path_or_text, str(source_name or "<memory>")


def _unknown_fields(value: dict, allowed: frozenset[str], place: str) -> None:
    unknown = set(value) - set(allowed)
    if unknown:
        raise ContractError(f"{place} carries unknown fields: "
                            + ", ".join(sorted(map(str, unknown))))


def _compiled_storage_kind(metadata: dict[str, Any]) -> Any:
    """Return the declared or unambiguous physical output kind."""
    declared = metadata.get("storage_kind")
    if declared is not None:
        return declared
    data_type = metadata.get("data_type")
    if data_type in ("numeric_integer", "numeric_continuous"):
        return "numeric"
    if data_type == "string":
        return "string"
    codes = metadata.get("value_codes")
    if isinstance(codes, list) and codes:
        value = codes[0].get("value") if isinstance(codes[0], dict) else None
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return "numeric"
        if isinstance(value, str):
            return "string"
    return "unspecified"


def compile_page(path_or_text: Path | str, *,
                 source_name: str | None = None) -> dict[str, Any]:
    """Compile one GLD Markdown page into a validated variable contract.

    ``path_or_text`` may be a Path, a path string, or the page text.  The
    returned object contains no Markdown prose and is deterministic for the
    same bytes and source name.
    """
    text, name = _read_page(path_or_text, source_name)
    metadata, _ = split_page(text)
    _unknown_fields(metadata, _PAGE_FIELDS, "the GLD page front matter")
    missing = _REQUIRED_PAGE_FIELDS - set(metadata)
    if missing:
        raise ContractError("the GLD page front matter is missing: "
                            + ", ".join(sorted(missing)))

    binding = metadata.get("binding")
    if binding is None:
        binding = {}
    if not isinstance(binding, dict):
        raise ContractError("front matter binding must be an object")
    _unknown_fields(binding, _BINDING_FIELDS, "front matter binding")

    contract = {
        "contract_version": 1,
        "identity": {
            "variable_id": metadata["variable_id"],
            "variable_name": metadata["variable_name"],
            "canonical_label": metadata["canonical_label"],
            "module_id": metadata["module_id"],
            "gld_version": metadata["gld_version"],
            "page_schema_version": metadata["schema_version"],
            "status": metadata["status"],
            "tier": metadata["tier"],
        },
        "output": {
            "unit_of_analysis": metadata["unit_of_analysis"],
            "data_type": metadata["data_type"],
            "storage_kind": _compiled_storage_kind(metadata),
            "value_codes": copy.deepcopy(metadata["value_codes"]),
            "allowed_range": copy.deepcopy(metadata["allowed_range"]),
        },
        "construction": {
            "mapping_role": metadata["mapping_role"],
        },
        "dependencies": {
            "derived_from": copy.deepcopy(metadata["derived_from"]),
            "derives_to": copy.deepcopy(metadata["derives_to"]),
            "prerequisites": copy.deepcopy(metadata["prerequisites"]),
        },
        "source_policy": copy.deepcopy(binding.get("source_policy")),
        "imputation_policy": copy.deepcopy(binding.get("imputation_policy")),
        "tool_plan": tool_registry.compile_plan(
            metadata["variable_name"], binding.get("checks")),
        "benchmarks": copy.deepcopy(
            [] if metadata.get("benchmarks") is None
            else metadata.get("benchmarks")),
        "provenance": {
            "source_name": name,
            "source_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "compiler_version": COMPILER_VERSION,
        },
    }
    validate_contract(contract)
    _validate_source_identity(contract, name)
    return contract


def _validate_source_identity(contract: dict, source_name: str) -> None:
    """Check a conventional VAR page path without rejecting memory fixtures."""
    if source_name == "<memory>":
        return
    path = Path(source_name)
    expected = f"VAR-{contract['identity']['variable_name']}.md"
    if path.name.startswith("VAR-") and path.name != expected:
        raise ContractError(f"the page is named {path.name}, but its variable_name "
                            f"requires {expected}")
    module = str(contract["identity"]["module_id"]).removeprefix("MOD-")
    known_modules = {"DEM", "EDU", "GEO", "LAB", "MIG", "SUR", "TRN"}
    if path.parent.name in known_modules and path.parent.name != module:
        raise ContractError(f"the page is in module folder {path.parent.name}, "
                            f"but module_id names {module}")


def _schema_fault(exc: Exception) -> ContractError:
    path = ".".join(str(part) for part in getattr(exc, "absolute_path", ()))
    where = path or "contract"
    return ContractError(f"the variable contract is invalid at {where}: "
                         f"{getattr(exc, 'message', str(exc))}")


def _code_identity(value: Any) -> tuple[str, Any]:
    if isinstance(value, bool):
        raise ContractError("a canonical value code cannot be true or false")
    if isinstance(value, (int, float)):
        number = float(value)
        if not math.isfinite(number):
            raise ContractError("a canonical value code must be finite")
        return "number", number
    return "string", str(value)


def validate_contract(contract: dict[str, Any]) -> None:
    """Validate the frozen JSON shape and cross-field invariants."""
    if not isinstance(contract, dict):
        raise ContractError("the variable contract must be one JSON object")
    try:
        import jsonschema  # noqa: PLC0415
        jsonschema.validate(contract, _schema())
    except ImportError as exc:  # pragma: no cover - installation fault
        raise ContractError("validating a variable contract requires jsonschema") from exc
    except jsonschema.ValidationError as exc:
        raise _schema_fault(exc) from exc

    identity = contract["identity"]
    if identity["variable_id"] != f"VAR-{identity['variable_name']}":
        raise ContractError("identity.variable_id must equal VAR- plus "
                            "identity.variable_name")

    value_codes = contract["output"]["value_codes"] or []
    identities = [_code_identity(row["value"]) for row in value_codes]
    if len(set(identities)) != len(identities):
        raise ContractError("output.value_codes carries a duplicate value")
    kinds = {kind for kind, _ in identities}
    if len(kinds) > 1:
        raise ContractError("output.value_codes cannot mix numeric and string codes")

    output = contract["output"]
    storage = output["storage_kind"]
    data_type = output["data_type"]
    if data_type in ("numeric_integer", "numeric_continuous") \
            and storage != "numeric":
        raise ContractError(f"output data_type {data_type} requires numeric storage")
    if data_type == "string" and storage != "string":
        raise ContractError("output data_type string requires string storage")
    if kinds == {"number"} and storage != "numeric":
        raise ContractError("numeric value codes require numeric storage")
    if kinds == {"string"} and storage != "string":
        raise ContractError("string value codes require string storage")

    allowed_range = output["allowed_range"]
    if allowed_range is not None:
        if storage != "numeric":
            raise ContractError("output.allowed_range requires numeric storage")
        low = (float(allowed_range["min"])
               if "min" in allowed_range else None)
        high = (float(allowed_range["max"])
                if "max" in allowed_range else None)
        if ((low is not None and not math.isfinite(low))
                or (high is not None and not math.isfinite(high))
                or (low is not None and high is not None and high < low)):
            raise ContractError("output.allowed_range needs finite bounds, "
                                "ordered when both are present")

    own_id = identity["variable_id"]
    for field in ("derived_from", "derives_to"):
        if own_id in contract["dependencies"][field]:
            raise ContractError(f"dependencies.{field} cannot name the variable itself")

    policy = contract.get("source_policy")
    options: dict[str, dict] = {}
    ordered: list[str] = []
    if policy is not None:
        for option in policy["options"]:
            option_id = option["id"]
            if option_id in options:
                raise ContractError(f"source_policy repeats option {option_id}")
            required = set(option["required_transforms"])
            allowed = set(option["allowed_transforms"])
            if not required <= allowed:
                raise ContractError(f"source option {option_id} requires a transform "
                                    "that it does not allow")
            fallback = option["fallback_after"]
            if fallback != ordered:
                raise ContractError(f"source option {option_id} must fall back "
                                    "after every earlier option, in order")
            if option["source_kind"] == "none" and (required or allowed):
                raise ContractError(f"source option {option_id} has no usable "
                                    "source and cannot allow transforms")
            options[option_id] = option
            ordered.append(option_id)

    imputation = contract.get("imputation_policy")
    if imputation is not None:
        if policy is None:
            raise ContractError("imputation_policy requires source_policy")
        for option_id in imputation["source_options"]:
            option = options.get(option_id)
            if option is None:
                raise ContractError(f"imputation_policy names unknown source option "
                                    f"{option_id}")
            if option["source_kind"] != "interval":
                raise ContractError(f"imputation source option {option_id} must "
                                    "have source_kind interval")
            if "imputation" not in option["required_transforms"]:
                raise ContractError(f"imputation source option {option_id} must "
                                    "require the imputation transform")
    try:
        tool_registry.validate_plan(contract["tool_plan"])
    except (KeyError, ValueError) as exc:
        raise ContractError(f"the variable tool plan is invalid: {exc}") from exc
    if contract["tool_plan"]["variable"] != contract["identity"]["variable_name"]:
        raise ContractError("the variable tool plan belongs to a different variable")


def contract_hash(contract: dict[str, Any]) -> str:
    """The SHA-256 of the canonical binding content.

    Source location and source bytes have their own hashes, so they stay out
    of this digest.  The compiler version remains binding: a card checked
    under older compiler semantics must be recomputed even when the page and
    compiled fields have not changed.
    """
    validate_contract(contract)
    binding = {key: value for key, value in contract.items()
               if key != "provenance"}
    binding["compiler_version"] = contract["provenance"]["compiler_version"]
    canonical = json.dumps(binding, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _receipt(check: str, status: str, message: str, **facts: Any) -> dict[str, Any]:
    if status not in CHECK_STATUSES:
        raise ContractError(f"unknown contract-check status {status}")
    return {"check": check, "status": status, "message": message, **facts}


def _source_options(contract: dict) -> dict[str, dict]:
    policy = contract.get("source_policy") or {}
    return {row["id"]: row for row in policy.get("options") or []}


def _transform_names(rows: Any, place: str) -> list[str]:
    if not isinstance(rows, list):
        raise ContractError(f"{place} must be a list")
    names: list[str] = []
    for row in rows:
        if not isinstance(row, dict) or row.get("type") not in TRANSFORM_TYPES:
            raise ContractError(f"{place} carries an unknown transform")
        names.append(str(row["type"]))
    return names


def _mapping_execution_names(answer: dict[str, Any]) -> tuple[dict[str, str], int]:
    """Resolve classified and raw source spellings to execution columns.

    Classification facts are checked against the materialized execution
    inventory.  A mapping row keeps the original raw spelling for provenance
    and may therefore name a different ``execution_variable`` after assembly.
    Both spellings identify that one execution column.  A spelling that would
    identify two different execution columns is ambiguous and fails closed.
    """
    mapping = (answer.get("mapping") or {}).get("sources")
    if not isinstance(mapping, list):
        raise ContractError("answer.mapping.sources must be a list")
    resolved: dict[str, str] = {}
    data_sources = 0
    for row in mapping:
        if not isinstance(row, dict):
            raise ContractError("each mapping source must be an object")
        raw = str(row.get("variable") or "").strip()
        if not raw:
            continue
        execution = str(row.get("execution_variable") or raw).strip()
        if not execution:
            raise ContractError(f"mapping source {raw} has no execution variable")
        data_sources += 1
        for name in dict.fromkeys((raw, execution)):
            prior = resolved.get(name)
            if prior is not None and prior != execution:
                raise ContractError(
                    f"mapping source name {name} is ambiguous between "
                    f"execution variables {prior} and {execution}")
            resolved[name] = execution
    return resolved, data_sources


def _selected_option(contract: dict, classification: dict) -> tuple[dict, dict]:
    policy = contract.get("source_policy")
    source = classification.get("contract_source")
    if policy is None:
        if source is not None:
            raise ContractError("classification.contract_source is present, but "
                                "this variable has no source policy")
        return {}, {}
    if not isinstance(source, dict):
        raise ContractError("classification.contract_source is required by the "
                            "variable's source policy")
    option_id = str(source.get("option") or "")
    option = _source_options(contract).get(option_id)
    if option is None:
        raise ContractError(f"classification.contract_source selects unknown "
                            f"option {option_id!r}")
    return source, option


def _fact_names(fact: Any) -> list[str]:
    if not isinstance(fact, dict):
        return []
    held = []
    one = str(fact.get("variable") or "").strip()
    if one:
        held.append(one)
    for value in fact.get("variables") or []:
        name = str(value or "").strip()
        if name and name not in held:
            held.append(name)
    return held


def _source_facts(option: dict, source: dict,
                  classification: dict) -> list[str]:
    """Tie the selected contract option to verified classification facts."""
    facts = classification.get("facts")
    if not isinstance(facts, dict):
        raise ContractError("classification facts are required by the source policy")
    provided = facts.get("provided_in_data")
    components = facts.get("components_in_data")
    captured = facts.get("captured_exactly")
    constant = facts.get("constant_from_identity")
    for name, fact in (("provided_in_data", provided),
                       ("components_in_data", components),
                       ("captured_exactly", captured),
                       ("constant_from_identity", constant)):
        if not isinstance(fact, dict) or not isinstance(fact.get("answer"), bool):
            raise ContractError(f"classification fact {name} is required by "
                                "the source policy")

    selected = source.get("variables")
    if not isinstance(selected, list) or any(
            not isinstance(name, str) or not name.strip() for name in selected):
        raise ContractError("classification.contract_source.variables must be "
                            "a list of nonempty variable names")
    if len(set(selected)) != len(selected):
        raise ContractError("classification.contract_source.variables repeats "
                            "a variable")

    provided_names = _fact_names(provided) if provided["answer"] else []
    component_names = _fact_names(components) if components["answer"] else []
    grounded = set(provided_names) | set(component_names)
    kind = option["source_kind"]
    if kind == "none":
        if selected or provided["answer"] or components["answer"] \
                or captured["answer"]:
            raise ContractError("a no-source option requires no selected or "
                                "classified data source")
        return []
    if not selected:
        raise ContractError(f"source option {option['id']} must name its "
                            "selected variable(s)")
    if not set(selected) <= grounded:
        unknown = sorted(set(selected) - grounded)
        raise ContractError("the selected contract source is not grounded in "
                            "the classification facts: " + ", ".join(unknown))
    if kind == "exact":
        if not captured["answer"]:
            raise ContractError("an exact source option requires "
                                "captured_exactly to be true")
        captured_names = set(_fact_names(captured))
        unnamed = sorted(set(selected) - captured_names)
        if unnamed:
            raise ContractError(
                "captured_exactly must explicitly name every selected exact "
                "source variable: " + ", ".join(unnamed))
    if kind == "interval" and captured["answer"]:
        raise ContractError("an interval source option requires "
                            "captured_exactly to be false")
    if kind == "components":
        if captured["answer"]:
            raise ContractError("a components source option requires "
                                "captured_exactly to be false")
        if not components["answer"] or set(selected) != set(component_names):
            raise ContractError("a components source option must select every "
                                "classified component variable")
        requirements = set(option["evidence_requirements"])
        date_roles = {"birth_component_role", "interview_component_role"}
        if date_roles <= requirements and len(selected) < 2:
            raise ContractError(
                "a date-components source option requires distinct birth and "
                "interview component variables")
    if kind == "constant" and not constant["answer"]:
        raise ContractError("a constant source option requires "
                            "constant_from_identity to be true")
    return selected


def validate_classification_source(contract: dict[str, Any],
                                   classification: dict[str, Any]
                                   ) -> list[dict[str, Any]]:
    """Validate source precedence and transform claims for classification.

    A documented fallback is structurally valid but remains a human-review
    claim.  The receipt therefore never converts absence into a measured pass.
    """
    validate_contract(contract)
    if not isinstance(classification, dict):
        raise ContractError("classification must be one object")
    if contract.get("source_policy") is None:
        _selected_option(contract, classification)
        return [_receipt("source_policy", "not_applicable",
                         "the variable contract declares no source policy")]

    source, option = _selected_option(contract, classification)
    if str(classification.get("variable") or "") != \
            contract["identity"]["variable_name"]:
        raise ContractError("classification.variable does not match the "
                            "variable contract")
    selected_variables = _source_facts(option, source, classification)
    expected = _transform_names(classification.get("expected_transforms"),
                                "classification.expected_transforms")
    if len(set(expected)) != len(expected):
        raise ContractError("classification.expected_transforms repeats a type")
    required = set(option["required_transforms"])
    allowed = set(option["allowed_transforms"])
    if not required <= set(expected):
        missing = sorted(required - set(expected))
        raise ContractError(f"source option {option['id']} requires transform(s): "
                            + ", ".join(missing))
    if not set(expected) <= allowed:
        extra = sorted(set(expected) - allowed)
        raise ContractError(f"source option {option['id']} does not allow "
                            "transform(s): " + ", ".join(extra))

    receipts = [_receipt(
        "source_option", "pass",
        f"the classification selects the declared source option {option['id']} "
        "and grounds its variables in the facts",
        option=option["id"], selected_variables=len(selected_variables))]

    higher = source.get("higher_priority") or []
    if not isinstance(higher, list):
        raise ContractError("classification.contract_source.higher_priority "
                            "must be a list")
    by_id: dict[str, dict] = {}
    for row in higher:
        if not isinstance(row, dict):
            raise ContractError("each higher-priority source record must be an object")
        row_id = str(row.get("option") or "")
        if row_id in by_id:
            raise ContractError(f"higher-priority source option {row_id} is repeated")
        by_id[row_id] = row
    owed = set(option["fallback_after"])
    if set(by_id) != owed:
        missing = owed - set(by_id)
        extra = set(by_id) - owed
        parts = []
        if missing:
            parts.append("missing " + ", ".join(sorted(missing)))
        if extra:
            parts.append("unexpected " + ", ".join(sorted(extra)))
        raise ContractError("higher-priority source evidence does not match the "
                            "selected fallback: " + "; ".join(parts))
    for option_id in option["fallback_after"]:
        row = by_id[option_id]
        status = row.get("status")
        searched = row.get("searched")
        why = str(row.get("why") or "").strip()
        if status not in ("unavailable", "unusable"):
            raise ContractError(f"higher-priority option {option_id} needs status "
                                "unavailable or unusable")
        if not isinstance(searched, list) or not searched \
                or any(not str(item).strip() for item in searched):
            raise ContractError(f"higher-priority option {option_id} needs a "
                                "nonempty searched list")
        if not why:
            raise ContractError(f"higher-priority option {option_id} must say why "
                                f"it is {status}")
        receipts.append(_receipt(
            "source_precedence", "review_required",
            f"the agent says {option_id} is {status}; a person must review "
            "that semantic absence claim",
            option=option_id, claimed_status=status,
            searched_count=len(searched)))

    requirements = list(option["evidence_requirements"])
    if requirements:
        named_requirements = ", ".join(requirements)
        receipts.append(_receipt(
            "source_evidence", "review_required",
            "a person must confirm the selected source satisfies the declared "
            "evidence requirements: " + named_requirements,
            option=option["id"], requirements=requirements))
    else:
        receipts.append(_receipt(
            "source_evidence", "not_applicable",
            "the selected source option declares no additional evidence duties",
            option=option["id"]))
    return receipts


def validate_coding(contract: dict[str, Any], classification: dict[str, Any],
                    answer: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate one coding answer against the selected contract source."""
    validate_contract(contract)
    if not isinstance(classification, dict) or not isinstance(answer, dict):
        raise ContractError("classification and coding answer must be objects")
    variable = contract["identity"]["variable_name"]
    if str(answer.get("variable") or "") != variable:
        raise ContractError(f"the coding answer must name variable {variable}")

    expected = _transform_names(classification.get("expected_transforms"),
                                "classification.expected_transforms")
    given = _transform_names(answer.get("transforms") or [],
                             "answer.transforms")
    if sorted(expected) != sorted(given):
        raise ContractError("answer.transforms must match the classification's "
                            "expected transforms")

    receipts = [_receipt(
        "coding_transforms", "pass",
        "the coding answer carries the transform types declared at classification",
        transform_types=sorted(given))]
    policy = contract.get("source_policy")
    if policy is None:
        _selected_option(contract, classification)
        receipts.append(_receipt(
            "source_coding_policy", "not_applicable",
            "the variable contract declares no source-specific coding policy"))
        return receipts

    source, option = _selected_option(contract, classification)
    selected = _source_facts(option, source, classification)
    required = set(option["required_transforms"])
    allowed = set(option["allowed_transforms"])
    if not required <= set(given) or not set(given) <= allowed:
        raise ContractError(f"the coding transforms violate source option "
                            f"{option['id']}")
    receipts.append(_receipt(
        "source_coding_policy", "pass",
        f"the coding transforms fit source option {option['id']}",
        option=option["id"]))

    mapped, mapped_sources = _mapping_execution_names(answer)
    if option["source_kind"] == "none":
        if mapped_sources:
            raise ContractError("a no-source option cannot map a data variable")
        selected_execution: set[str] = set()
    else:
        absent = set(selected) - set(mapped)
        if absent:
            raise ContractError("the coding mapping omits selected contract "
                                "source(s): " + ", ".join(sorted(absent)))
        selected_execution = {mapped[name] for name in selected}
        if option["source_kind"] == "components" \
                and len(selected_execution) != len(selected):
            raise ContractError(
                "distinct classified component sources must resolve to "
                "distinct execution variables")

    logic = answer.get("logic") or {}
    block = str(logic.get("stata_block") or "")
    try:
        import evidence  # noqa: PLC0415
    except ImportError:  # pragma: no cover - package import path
        from . import evidence  # type: ignore  # noqa: PLC0415
    try:
        used = set(evidence._dependencies(block).get(variable, set()))
    except Exception as exc:  # the engine will provide its line fault later
        raise ContractError(f"the contract cannot read the coding block: {exc}") from exc
    if variable in selected_execution:
        # A direct source can already have the target name and need only a
        # label statement; no assignment should be invented to prove use.
        used.add(variable)
    if not selected_execution <= used:
        missing_sources = sorted(selected_execution - used)
        raise ContractError("the final variable does not depend on selected "
                            "contract source(s): " + ", ".join(missing_sources))
    if option["source_kind"] == "none" and used:
        raise ContractError("a no-source coding block cannot derive the output "
                            "from data variables")
    receipts.append(_receipt(
        "source_dependencies", "pass",
        "the coding mapping and final block use the classified source variables",
        selected_sources=len(selected_execution)))

    imputation_policy = contract.get("imputation_policy")
    if imputation_policy is None or option["id"] not in \
            imputation_policy["source_options"]:
        return receipts
    imputations = [row for row in answer.get("transforms") or []
                   if row.get("type") == "imputation"]
    if imputation_policy["declaration_required"] and len(imputations) != 1:
        raise ContractError("the selected source option requires exactly one "
                            "declared imputation")
    if not imputations:
        return receipts
    detail = imputations[0].get("detail")
    if not isinstance(detail, dict):
        raise ContractError("the imputation transform needs detail")
    assumption = str(detail.get("assumption") or "").strip()
    if not assumption:
        raise ContractError("the imputation transform must declare its assumption")
    if str(detail.get("source") or "") not in selected_execution:
        raise ContractError("the imputation source must be the selected contract "
                            "source variable")

    closed = imputation_policy["closed_interval"]
    point = detail.get("point")
    rounding = detail.get("rounding", "none")
    expected_point = {
        "lower": "lower", "midpoint": "midpoint",
        "lower_integer_median": "midpoint", "upper": "upper",
    }[closed]
    expected_rounding = ("floor_if_fractional"
                         if closed == "lower_integer_median" else "none")
    if point != expected_point or rounding != expected_rounding:
        raise ContractError(f"the imputation must implement closed_interval "
                            f"{closed}: point {expected_point}, rounding "
                            f"{expected_rounding}")

    open_upper = imputation_policy["open_upper_interval"]
    factor = detail.get("top_factor")
    if isinstance(factor, bool) or not isinstance(factor, (int, float)) \
            or not math.isfinite(float(factor)) or factor <= 0:
        raise ContractError("the imputation needs a finite positive top_factor")
    if open_upper == "lower_bound" and not math.isclose(float(factor), 1.0,
                                                         rel_tol=0, abs_tol=0):
        raise ContractError("an open upper interval must use its lower bound "
                            "(top_factor 1)")
    receipts.append(_receipt(
        "imputation_policy", "pass",
        "the declared imputation matches the variable contract's interval rules",
        closed_interval=closed, open_upper_interval=open_upper,
        open_lower_interval=imputation_policy["open_lower_interval"]))
    return receipts


def _engine_values(series: Any):
    try:
        import engine  # noqa: PLC0415
    except ImportError:  # pragma: no cover - package import path
        from . import engine  # type: ignore  # noqa: PLC0415
    value = engine._to_value(series)
    missing = engine._is_missing(value.arr) if value.kind == "num" \
        else value.arr == ""
    return value, missing


def _attached_value_labels(labels: Any, variable: str) -> dict[float, str]:
    """Return the numeric value labels attached to one output variable.

    The interpreter returns Stata's three-part labels object.  A plain
    ``{code: label}`` mapping is also accepted for direct callers and tests.
    Numeric spellings such as ``1``, ``1.0`` and ``"1"`` have one identity.
    """
    if labels is None:
        return {}
    if not isinstance(labels, dict):
        raise ContractError("output labels must be one object")
    if "definitions" in labels or "values" in labels:
        definitions = labels.get("definitions") or {}
        values = labels.get("values") or {}
        if not isinstance(definitions, dict) or not isinstance(values, dict):
            raise ContractError("output labels have invalid definitions or values")
        label_name = values.get(variable)
        found = definitions.get(label_name) or {} if label_name else {}
    else:
        found = labels
    if not isinstance(found, dict):
        raise ContractError(f"output {variable} has an invalid attached value-label set")
    attached: dict[float, str] = {}
    for code, text in found.items():
        if isinstance(code, bool):
            continue
        try:
            number = float(code)
        except (TypeError, ValueError):
            continue
        if math.isfinite(number):
            attached[number] = str(text)
    return attached


def validate_output(contract: dict[str, Any], frame: Any,
                    labels: Any = None, classification: dict | None = None
                    ) -> list[dict[str, Any]]:
    """Validate the built column's type, labels, integrality, domain and range.

    The receipts contain counts only.  Invalid cell values are never copied
    into an error or receipt.
    """
    validate_contract(contract)
    variable = contract["identity"]["variable_name"]
    if not hasattr(frame, "columns") or variable not in frame.columns:
        raise ContractError(f"the coded frame does not contain {variable}")
    try:
        import pandas as pd  # noqa: PLC0415
        if pd.api.types.is_bool_dtype(frame[variable].dtype):
            raise ContractError(f"output {variable} cannot use boolean storage")
        if pd.api.types.is_numeric_dtype(frame[variable].dtype):
            import numpy as np  # noqa: PLC0415
            raw = frame[variable].to_numpy(dtype=float, copy=False)
            if bool(np.isinf(raw).any()):
                raise ContractError(f"output {variable} has non-finite "
                                    "populated row(s)")
    except ImportError:  # pragma: no cover - the engine itself needs pandas
        pass
    value, missing = _engine_values(frame[variable])
    observed = value.arr[~missing]
    receipts = [_receipt(
        "output_present", "pass", f"the coded frame contains {variable}",
        rows=int(len(value.arr)), nonmissing=int(len(observed)))]

    output = contract["output"]
    data_type = output["data_type"]
    codes = output["value_codes"] or []
    code_kind = _code_identity(codes[0]["value"])[0] if codes else None
    storage_kind = output["storage_kind"]
    expected_kind = {"numeric": "num", "string": "str"}.get(storage_kind)
    if expected_kind is not None and value.kind != expected_kind:
        readable = "numeric" if expected_kind == "num" else "string"
        raise ContractError(f"output {variable} must be {readable}")
    receipts.append(_receipt(
        "output_type", "pass" if expected_kind is not None else "not_applicable",
        (f"the output has the required {expected_kind} storage kind"
         if expected_kind is not None else
         "the contract declares no storage kind that can be checked"),
        data_type=data_type, storage_kind=storage_kind))

    if value.kind == "num":
        import numpy as np  # noqa: PLC0415
        finite = np.isfinite(observed.astype(float))
        if not bool(np.all(finite)):
            raise ContractError(f"output {variable} has "
                                f"{int(np.sum(~finite))} non-finite "
                                "populated row(s)")

    if data_type == "numeric_integer":
        import numpy as np  # noqa: PLC0415
        bad = ~np.isclose(observed.astype(float),
                          np.rint(observed.astype(float)),
                          rtol=0, atol=1e-9)
        if bool(np.any(bad)):
            raise ContractError(f"output {variable} has {int(np.sum(bad))} "
                                "non-integer populated row(s)")
        receipts.append(_receipt(
            "output_integral", "pass",
            "every populated output value is an integer",
            checked_rows=int(len(observed))))
    else:
        receipts.append(_receipt(
            "output_integral", "not_applicable",
            "the variable contract does not require integer output"))

    if codes:
        if code_kind == "number":
            allowed = {float(row["value"]) for row in codes}
            # Category codes are identities, not measurements. A nearby
            # float is a different code and must not enter the domain.
            good = [float(item) in allowed for item in observed]
        else:
            allowed_text = {str(row["value"]) for row in codes}
            good = [str(item) in allowed_text for item in observed]
        invalid = int(len(good) - sum(bool(item) for item in good))
        if invalid:
            raise ContractError(f"output {variable} has {invalid} populated "
                                "row(s) outside the canonical value codes")
        receipts.append(_receipt(
            "output_domain", "pass",
            "every populated output value is in the canonical code set",
            checked_rows=int(len(observed)), allowed_codes=len(codes)))
    else:
        receipts.append(_receipt(
            "output_domain", "not_applicable",
            "the variable contract declares no closed value-code domain"))

    if codes and code_kind == "number":
        attached = _attached_value_labels(labels, variable)
        missing_labels = []
        wrong_labels = []
        for row in codes:
            code = float(row["value"])
            if code not in attached:
                missing_labels.append(row["value"])
            elif attached[code] != row["label"]:
                wrong_labels.append(row["value"])
        faults = []
        if missing_labels:
            faults.append("missing code(s) "
                          + ", ".join(map(str, missing_labels)))
        if wrong_labels:
            faults.append("wrong label for code(s) "
                          + ", ".join(map(str, wrong_labels)))
        if faults:
            raise ContractError(f"output {variable} does not carry the canonical "
                                "value labels: " + "; ".join(faults))
        receipts.append(_receipt(
            "output_value_labels", "pass",
            "every canonical numeric value code has its canonical label",
            checked_labels=len(codes)))
    else:
        receipts.append(_receipt(
            "output_value_labels", "not_applicable",
            ("the variable contract declares no closed value-code domain"
             if not codes else
             "string-coded outputs do not carry Stata numeric value labels")))

    allowed_range = output["allowed_range"]
    if allowed_range is not None:
        if value.kind != "num":
            raise ContractError(f"output {variable} has a numeric range but is "
                                "not numeric")
        outside = None
        if "min" in allowed_range:
            outside = observed.astype(float) < float(allowed_range["min"])
        if "max" in allowed_range:
            above = observed.astype(float) > float(allowed_range["max"])
            outside = above if outside is None else outside | above
        assert outside is not None
        if bool(outside.any()):
            raise ContractError(f"output {variable} has {int(outside.sum())} "
                                "populated row(s) outside its allowed range")
        receipts.append(_receipt(
            "output_range", "pass",
            "every populated output value is inside the allowed range",
            checked_rows=int(len(observed))))
    else:
        receipts.append(_receipt(
            "output_range", "not_applicable",
            "the variable contract declares no numeric range"))
    if classification is not None and contract.get("source_policy") is not None:
        source, option = _selected_option(contract, classification)
        _source_facts(option, source, classification)
        if option["source_kind"] == "none" and len(observed):
            raise ContractError(f"output {variable} must be entirely missing "
                                "when no usable source exists")
        if option["source_kind"] != "none" and len(value.arr) \
                and not len(observed):
            raise ContractError(f"output {variable} is entirely missing even "
                                f"though source option {option['id']} was "
                                "selected as usable")
        receipts.append(_receipt(
            "source_output", "pass",
            ("the no-source output is entirely missing"
             if option["source_kind"] == "none" else
             "the output was checked for the selected source option"),
            option=option["id"], nonmissing=int(len(observed))))
    return receipts


def _execution_sources(answer: dict[str, Any],
                       selected: list[str]) -> list[str]:
    """The execution-column spellings of selected contract sources."""
    found, _ = _mapping_execution_names(answer)
    absent = [name for name in selected if name not in found]
    if absent:
        raise ContractError("the coding mapping omits selected contract "
                            "source(s): " + ", ".join(sorted(absent)))
    return [found[name] for name in selected]


def _assert_same_rows(frame: Any, left: str, right: str, *, rule: str) -> int:
    """Require two columns to carry the same value and missingness by row.

    The error and receipt expose counts only.  Numeric missing codes compare as
    missingness rather than being copied into a diagnostic.
    """
    for name in (left, right):
        if not hasattr(frame, "columns") or name not in frame.columns:
            raise ContractError(f"{rule} cannot check missing column {name}")
    left_value, left_missing = _engine_values(frame[left])
    right_value, right_missing = _engine_values(frame[right])
    if left_value.kind != right_value.kind or len(left_value.arr) != len(
            right_value.arr):
        raise ContractError(f"{rule} requires the same storage kind and rows")

    import numpy as np  # noqa: PLC0415
    missing_diff = left_missing != right_missing
    observed = ~(left_missing | right_missing)
    if left_value.kind == "num":
        value_diff = np.zeros(len(left_value.arr), dtype=bool)
        value_diff[observed] = (left_value.arr[observed]
                                != right_value.arr[observed])
    else:
        value_diff = observed & (left_value.arr != right_value.arr)
    different = missing_diff | value_diff
    if bool(np.any(different)):
        raise ContractError(f"{rule} differs on {int(np.sum(different))} row(s)")
    return int(len(left_value.arr))


def _missing_token_mask(value: Any, tokens: Any):
    """The non-native source rows explicitly declared as missing codes."""
    if not isinstance(tokens, list):
        raise ContractError("logic.missing_tokens must be a list")

    import numpy as np  # noqa: PLC0415
    selected = np.zeros(len(value.arr), dtype=bool)
    for token in tokens:
        if isinstance(token, bool) or not isinstance(token, (str, int, float)):
            raise ContractError("logic.missing_tokens may contain only text or numbers")
        if value.kind == "num":
            try:
                number = float(token)
            except (TypeError, ValueError):
                continue
            if math.isfinite(number):
                selected |= value.arr == number
        else:
            selected |= value.arr == str(token)
    return selected


def _assert_exact_source_rows(frame: Any, output: str, source: str, *,
                              missing_tokens: Any,
                              source_frame: Any = None
                              ) -> tuple[int, int, int]:
    """Preserve an exact source except for declared raw missing codes.

    Native source missingness must remain missing.  A populated source value
    named in ``logic.missing_tokens`` must become missing.  Every other row
    must retain its source value exactly.  A string source may become a
    numeric output only through the engine's lossless ``real()`` rule; this is
    physical representation normalization, not a semantic transform.
    """
    if not hasattr(frame, "columns") or output not in frame.columns:
        raise ContractError(
            f"an exact-source output cannot check missing column {output}")
    # A direct exact source may have the same physical name as the GLD target.
    # Its final frame then holds the cleaned output, so compare against the
    # reader's untouched input instead of comparing the column with itself.
    source_data = (source_frame if source == output and source_frame is not None
                   else frame)
    if not hasattr(source_data, "columns") or source not in source_data.columns:
        raise ContractError(
            f"an exact-source output cannot check missing column {source}")
    output_value, output_missing = _engine_values(frame[output])
    source_value, source_missing = _engine_values(source_data[source])
    if len(output_value.arr) != len(source_value.arr):
        raise ContractError(
            "an exact-source output requires the same rows as its source")

    import numpy as np  # noqa: PLC0415
    declared_missing = (_missing_token_mask(source_value, missing_tokens)
                        & ~source_missing)
    expected_missing = source_missing | declared_missing
    normalized_rows = 0
    if output_value.kind == source_value.kind:
        expected_values = source_value.arr
    elif source_value.kind == "str" and output_value.kind == "num":
        try:
            import engine  # noqa: PLC0415
        except ImportError:  # pragma: no cover - package import path
            from . import engine  # type: ignore  # noqa: PLC0415
        expected_values = engine._real_array(source_value.arr)
        parse_missing = engine._is_missing(expected_values)
        invalid = ~source_missing & ~declared_missing & parse_missing
        if bool(np.any(invalid)):
            raise ContractError(
                "an exact-source string contains "
                f"{int(np.sum(invalid))} undeclared nonnumeric row(s); "
                "declare only true placeholder tokens in "
                "logic.missing_tokens")
        lossy = np.zeros(len(source_value.arr), dtype=bool)
        for at in np.flatnonzero(~expected_missing):
            source_number = Decimal(str(source_value.arr[at]).strip())
            stored_number = Decimal.from_float(float(expected_values[at]))
            lossy[at] = source_number != stored_number
        if bool(np.any(lossy)):
            raise ContractError(
                "an exact-source string contains "
                f"{int(np.sum(lossy))} numeric row(s) that cannot be "
                "represented losslessly as a double")
        normalized_rows = int(np.sum(~expected_missing))
    else:
        raise ContractError(
            "an exact-source output requires the same storage kind as its "
            "source, except for lossless string-to-numeric normalization")

    missing_diff = output_missing != expected_missing
    compared = ~(expected_missing | output_missing)
    if output_value.kind == "num":
        value_diff = np.zeros(len(output_value.arr), dtype=bool)
        value_diff[compared] = (output_value.arr[compared]
                                != expected_values[compared])
    else:
        value_diff = compared & (output_value.arr != expected_values)
    different = missing_diff | value_diff
    if bool(np.any(different)):
        raise ContractError(
            "an exact-source output differs on "
            f"{int(np.sum(different))} row(s) from its selected source, "
            "after applying declared missing tokens")
    return (int(len(output_value.arr)), int(np.sum(declared_missing)),
            normalized_rows)


def validate_source_output(contract: dict[str, Any],
                           classification: dict[str, Any],
                           answer: dict[str, Any], frame: Any,
                           source_frame: Any = None
                           ) -> list[dict[str, Any]]:
    """Validate final values that a source policy can settle deterministically.

    Dependency parsing proves that code mentions a selected source.  This
    boundary proves the stronger claims that an exact source was preserved and
    that an interval-only result was not changed after its verified imputation.
    """
    validate_contract(contract)
    if not isinstance(classification, dict) or not isinstance(answer, dict):
        raise ContractError("classification and coding answer must be objects")
    policy = contract.get("source_policy")
    if policy is None:
        return [_receipt(
            "source_output_identity", "not_applicable",
            "the variable contract declares no source-specific output identity")]

    source, option = _selected_option(contract, classification)
    selected = _source_facts(option, source, classification)
    variable = contract["identity"]["variable_name"]
    kind = option["source_kind"]

    if kind == "exact":
        execution = _execution_sources(answer, selected)
        checked = 0
        recoded_missing = 0
        normalized_rows = 0
        missing_tokens = (answer.get("logic") or {}).get("missing_tokens")
        for name in execution:
            checked, one_recoded, one_normalized = _assert_exact_source_rows(
                frame, variable, name, missing_tokens=missing_tokens,
                source_frame=source_frame)
            recoded_missing += one_recoded
            normalized_rows += one_normalized
        receipts = [_receipt(
            "exact_source_output", "pass",
            "the exact-source output preserves ordinary and native-missing "
            "rows, permits only lossless numeric representation changes, "
            "and maps declared missing-token rows to missing",
            selected_sources=len(execution), checked_rows=checked,
            recoded_missing_rows=recoded_missing,
            representation_normalized_rows=normalized_rows)]
        if missing_tokens:
            receipts.append(_receipt(
                "exact_source_missing_tokens", "review_required",
                "a person must confirm the declared exact-source missing "
                "tokens truly mean unknown, nonresponse or placeholders",
                declared_tokens=len(missing_tokens),
                recoded_missing_rows=recoded_missing))
        return receipts

    # An interval option that permits only imputation has no declared later
    # transform that may legitimately alter an intermediate imputation column.
    # Validate the final target as well as evidence._imputation's helper.
    allowed = set(option["allowed_transforms"])
    if kind == "interval" and allowed == {"imputation"}:
        imputations = [row for row in answer.get("transforms") or []
                       if row.get("type") == "imputation"]
        if len(imputations) != 1:
            raise ContractError("an interval-only source requires exactly one "
                                "imputation output")
        detail = imputations[0].get("detail") or {}
        output = str(detail.get("output") or variable)
        checked = _assert_same_rows(
            frame, variable, output,
            rule="an interval-only output must equal its verified imputation")
        return [_receipt(
            "interval_output_identity", "pass",
            "the final interval-only output equals the verified imputation rowwise",
            checked_rows=checked)]

    if kind == "components":
        requirements = list(option["evidence_requirements"])
        if "completed_years_calendar_logic" in requirements:
            message = (
                "code verified the selected component dependencies and output "
                "constraints, but it did not verify birth/interview roles, "
                "date units or formats, the interview reference date, or "
                "completed-years calendar logic; a person must confirm: "
                + ", ".join(requirements))
        else:
            message = (
                "code verified the selected component dependencies and output "
                "constraints, but it did not verify their semantic roles or "
                "calculation; a person must confirm: "
                + (", ".join(requirements) or "the component semantics"))
        return [_receipt(
            "component_output_semantics", "review_required", message,
            option=option["id"], selected_sources=len(selected),
            requirements=requirements)]

    return [_receipt(
        "source_output_identity", "not_applicable",
        f"source option {option['id']} permits no deterministic rowwise "
        "identity check")]


def make_receipt(contract: dict[str, Any],
                 checks: list[dict[str, Any]]) -> dict[str, Any]:
    """Wrap contract-check receipts with their immutable contract identity."""
    validate_contract(contract)
    if not isinstance(checks, list):
        raise ContractError("contract checks must be a list")
    held = copy.deepcopy(checks)
    for number, check in enumerate(held, 1):
        if not isinstance(check, dict):
            raise ContractError(f"contract check {number} must be an object")
        if not str(check.get("check") or "").strip():
            raise ContractError(f"contract check {number} has no check id")
        if check.get("status") not in CHECK_STATUSES:
            raise ContractError(f"contract check {number} has an unknown status")
        if not str(check.get("message") or "").strip():
            raise ContractError(f"contract check {number} has no message")
    overall = ("review_required" if any(
        row["status"] == "review_required" for row in held) else "pass")
    return {
        "contract_version": contract["contract_version"],
        "variable": contract["identity"]["variable_name"],
        "contract_sha256": contract_hash(contract),
        "source_name": contract["provenance"]["source_name"],
        "source_sha256": contract["provenance"]["source_sha256"],
        "status": overall,
        "checks": held,
    }
