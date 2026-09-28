"""Transport model proposals through a small schema, then validate locally.

The variable output schemas intentionally use full Draft 7 JSON Schema.  A
model gateway may accept a smaller schema dialect for tool arguments.  Rather
than weaken the authoritative variable schema, this module transports the
proposal as JSON text and applies the full schema and reference checks after
the tool call returns.
"""
from __future__ import annotations

import json
import math
from typing import Any, Mapping

try:
    from . import schema_catalog
except ImportError:  # Direct script/test execution from Codes/harmonization.
    import schema_catalog

TOOL_NAME = "submit_variable_proposal"
DEFAULT_MAX_PROPOSAL_BYTES = 2_000_000
DEFAULT_MAX_JSON_DEPTH = 100


class ProposalTransportError(ValueError):
    """A proposal could not cross the model-to-runtime trust boundary."""


def tool_schema(variable: str) -> dict[str, Any]:
    """Return a gateway-neutral tool definition for one expected variable."""
    _assert_known_variable(variable)
    return {
        "name": TOOL_NAME,
        "description": (
            "Submit one GLD variable proposal. The runtime will validate it "
            "against the complete local output schema."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "variable": {
                    "type": "string",
                    "enum": [variable],
                    "description": "The GLD output variable assigned to this task.",
                },
                "proposal": {
                    "type": "object",
                    "description": (
                        "A proposal conforming to the supplied local output schema. "
                        "The gateway leaves this object open; the authoritative local "
                        "validator applies every variable-specific constraint."
                    ),
                },
            },
            "required": ["variable", "proposal"],
            "additionalProperties": False,
        },
    }


def decode_submission(
    arguments: str | Mapping[str, Any],
    *,
    expected_variable: str,
    available_columns: Any = None,
    expected_input_revision: Mapping[str, Any] | None = None,
    max_proposal_bytes: int = DEFAULT_MAX_PROPOSAL_BYTES,
    max_json_depth: int = DEFAULT_MAX_JSON_DEPTH,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Decode a tool call and apply the authoritative local validation.

    ``arguments`` may be the raw JSON arguments emitted by a gateway or the
    already-decoded mapping used by tests and local runners.  Duplicate object
    keys and non-finite numbers are rejected before schema validation.
    """
    _assert_known_variable(expected_variable)
    if max_proposal_bytes < 1:
        raise ValueError("max_proposal_bytes must be positive")
    if max_json_depth < 1:
        raise ValueError("max_json_depth must be positive")
    if expected_input_revision is None:
        raise ProposalTransportError(
            "A trusted approved assembly revision is required to accept a proposal"
        )
    if available_columns is None:
        raise ProposalTransportError(
            "The trusted approved assembly column inventory is required to accept a proposal"
        )

    envelope = _load_object(arguments, "tool arguments", max_proposal_bytes)
    _check_json_shape(envelope, max_depth=max_json_depth)
    expected_keys = {"variable", "proposal"}
    if set(envelope) != expected_keys:
        missing = sorted(expected_keys - set(envelope))
        extra = sorted(set(envelope) - expected_keys)
        details = []
        if missing:
            details.append("missing " + ", ".join(missing))
        if extra:
            details.append("unexpected extra field(s)")
        raise ProposalTransportError("Invalid proposal envelope: " + "; ".join(details))
    if envelope["variable"] != expected_variable:
        raise ProposalTransportError(
            f"Proposal was submitted for {envelope['variable']!r}; "
            f"expected {expected_variable!r}."
        )
    proposal_value = envelope["proposal"]
    if not isinstance(proposal_value, Mapping):
        raise ProposalTransportError("proposal must be a JSON object")
    try:
        proposal_size = len(
            json.dumps(proposal_value, allow_nan=False, separators=(",", ":")).encode("utf-8")
        )
    except (TypeError, ValueError) as error:
        raise ProposalTransportError(f"Non-finite or invalid proposal JSON: {error}") from error
    if proposal_size > max_proposal_bytes:
        raise ProposalTransportError("Proposal exceeds the configured transport limit")
    proposal = dict(proposal_value)
    if proposal.get("variable") != expected_variable:
        raise ProposalTransportError(
            "The proposal body does not match the variable assigned to this task"
        )
    if proposal.get("input_revision") != dict(expected_input_revision):
        raise ProposalTransportError(
            "The proposal was built from a different assembly or manifest revision"
        )
    try:
        validation = schema_catalog.validate_proposal(
            proposal, available_columns=available_columns
        )
    except Exception as error:
        # jsonschema error strings embed the rejected instance, which can expose
        # questionnaire or respondent-derived content. Keep only the exception
        # class and schema location at this trust boundary.
        path = getattr(error, "absolute_path", None)
        location = ""
        if path:
            location = " at " + ".".join(str(part) for part in path)
        raise ProposalTransportError(
            "The submitted proposal failed its authoritative local schema or "
            f"reference checks ({type(error).__name__}{location})"
        ) from error
    return proposal, validation


def load_output_schema(variable: str) -> dict[str, Any]:
    """Load the complete local output schema to include in the model packet."""
    _assert_known_variable(variable)
    path = schema_catalog.ROOT / "output schema" / f"output_{variable}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _assert_known_variable(variable: str) -> None:
    policies = json.loads((schema_catalog.ROOT / "schema-policies.json").read_text())
    path = schema_catalog.ROOT / "output schema" / f"output_{variable}.json"
    if (not isinstance(variable, str) or not variable or variable not in policies
            or not path.is_file()):
        raise ProposalTransportError(f"Unknown active GLD variable: {variable!r}")


def _load_object(
    value: str | Mapping[str, Any], label: str, max_bytes: int
) -> dict[str, Any]:
    if isinstance(value, Mapping):
        result = dict(value)
        try:
            encoded = json.dumps(
                result, allow_nan=False, separators=(",", ":")
            ).encode("utf-8")
        except (TypeError, ValueError, RecursionError) as error:
            if isinstance(error, ValueError) and "Out of range float" in str(error):
                raise ProposalTransportError(
                    "Non-finite JSON numbers are not allowed"
                ) from error
            raise ProposalTransportError(
                f"{label} contains values that cannot be represented in JSON"
            ) from error
        if len(encoded) > max_bytes:
            raise ProposalTransportError(f"{label} exceeds the configured transport limit")
    elif isinstance(value, str):
        if len(value.encode("utf-8")) > max_bytes:
            raise ProposalTransportError(f"{label} exceeds the configured transport limit")
        try:
            result = json.loads(
                value,
                object_pairs_hook=_unique_object,
                parse_constant=lambda token: _reject_constant(token),
            )
        except ProposalTransportError:
            raise
        except (TypeError, ValueError, RecursionError) as error:
            raise ProposalTransportError(f"{label} is not valid JSON: {error}") from error
    else:
        raise ProposalTransportError(f"{label} must be an object or JSON text")
    if not isinstance(result, dict):
        raise ProposalTransportError(f"{label} must decode to a JSON object")
    return result


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ProposalTransportError("Duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(token: str) -> None:
    raise ProposalTransportError(f"Non-finite JSON number is not allowed: {token}")


def _check_json_shape(value: Any, *, max_depth: int) -> None:
    """Reject hostile nesting and non-JSON values without recursive descent."""
    stack = [(value, 1)]
    nodes = 0
    while stack:
        node, depth = stack.pop()
        nodes += 1
        if depth > max_depth:
            raise ProposalTransportError("Proposal JSON exceeds the nesting limit")
        if nodes > 1_000_000:
            raise ProposalTransportError("Proposal JSON contains too many values")
        if isinstance(node, Mapping):
            for key, child in node.items():
                if not isinstance(key, str):
                    raise ProposalTransportError("Proposal JSON object keys must be strings")
                stack.append((child, depth + 1))
        elif isinstance(node, list):
            stack.extend((child, depth + 1) for child in node)
        elif node is None or isinstance(node, (str, bool, int)):
            continue
        elif isinstance(node, float):
            if not math.isfinite(node):
                raise ProposalTransportError("Non-finite JSON numbers are not allowed")
        else:
            raise ProposalTransportError(
                "Proposal contains a value that cannot be represented in JSON"
            )
