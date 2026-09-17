"""Map the open GLD concepts onto each dataset's labelled variables.

This is stage 1 of the agentic prep. The completeness check labels the
variables, and the label step fills the gaps it can. This module hands
the still-open GLD concepts and one dataset's labelled variable profile
to a model, one dataset at a time, and asks for a greedy first-accept
mapping: which variable supplies which concept. Every unclaimed
variable ends as "not used". "Not used" is a review verdict, never a
delete instruction.

Everything here is a PROPOSAL for a person to review, and the outputs
say so:

  * ``variable_applicability.json`` / ``.md``: the scan order, every
    acceptance with its first-accept guard line, the refusals, the
    conflicts, the not-used lists, and the failures.
  * A deterministic shape check guards every acceptance. A hard
    contradiction between the variable's profile and the concept's
    front matter refuses the acceptance and keeps the concept open. A
    soft mismatch downgrades "sure" to "unsure".

The packet carries metadata only: names, labels, enum code=label pairs,
distinct counts, and digit-width descriptors. The module has no frame
reader, so no data cell can enter a payload by construction. An
observed minimum, maximum, mean or median never travels; a descriptor
such as "digits(1-2)" stands in for it. A test plants sentinels in the
data and greps every packet.

The model backend is the doc-review adapter stack, the same stack
propose_from_documents and interpret_datasets ride. Model calls are
billable. The caller gates them behind a typed yes or a recorded remote
consent; this module never asks. One single-shot call covers one
dataset; the answer cache makes a repeat run free.

The module offers two modes:

  * The one-shot mode: ``run_applicability`` sweeps every dataset and
    writes the two sidecars itself, as before.
  * The split mode for the integrated session: ``run_sweep`` does the
    same sweep but writes only ``applicability_triage.json``. The
    caller then runs the assembly, and ``finalize`` merges the triage
    with the assembly membership and the agent's pins, and writes the
    two sidecars ONCE. A sure acceptance whose dataset did not survive
    the assembly is never written as accepted; it is listed as
    reopened_out_of_assembly with its evidence kept. The final JSON
    keeps every key the one-shot file carries and adds a "membership"
    section, so the workbook writer reads both files the same way.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
sys.path.insert(0, str(HERE))

# The shared answer cache and the model-id reader come from the label
# step, not copied, so one fix serves every step that rides the stack.
import propose_from_documents as label_step  # noqa: E402

DEFAULT_SCHEMA_ROOT = CODES.parent / "Environment Prepping" / "GLD Schema"

SYSTEM_SENTENCE = (
    "You read one dataset's labelled variable profile and the open GLD "
    "concepts and return exactly one JSON object that matches the given "
    "schema, accepting for each concept the first satisfying variable "
    "in dataset order, or nothing."
)

PROMPT_TEXT = """You map GLD concepts onto the variables of one labor force survey dataset.

An NSO produced this survey. The GLD schema defines concepts that a
harmonization must fill. The open concepts and the dataset's variables
follow, the variables in dataset order. Your job is to decide which
variable supplies which concept, from that material only.

The rules:

1. Work concept by concept. For each open concept, accept the FIRST
   variable in dataset order that satisfies it, then stop looking for
   that concept. Do not weigh later variables against the accepted one.
2. List up to 3 later variable names that also look plausible in
   also_plausible, without examining them. Leave the list empty when
   nothing else looks plausible.
3. Name companion variables (at most 3) only when the concept's
   definition needs a set, for example a wage amount plus the unit
   variable that states its payment period. A companion counts as used.
4. Mark an acceptance "sure" only when the label or the codes state the
   concept plainly. When you had to infer, mark it "unsure". There is
   no middle value.
5. Use only the variable and concept names you were given, spelled
   exactly. Never invent a name.
6. Accept nothing for a concept when no variable satisfies it. An
   empty list is a correct answer.
7. In evidence, name the label or the codes that support the
   acceptance. Keep it under 30 words. A "sure" acceptance without
   evidence is invalid.
8. Return exactly one JSON object matching the schema below. No prose
   before or after it.

The output schema:

{{OUTPUT_SCHEMA}}

{{FILE_CONTEXT}}

The open concepts and then the dataset's variables follow.
"""

MAX_VALUE_LABEL_PAIRS = 12
MAX_COMPANIONS = 3
MAX_ALSO_PLAUSIBLE = 3
MAX_LATER_UNSURE = 3

APPLICABILITY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["acceptances"],
    "properties": {
        "acceptances": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["concept", "variable", "certainty",
                             "evidence"],
                "properties": {
                    "concept": {"type": "string"},
                    "variable": {"type": "string"},
                    "companions": {
                        "type": "array",
                        "items": {"type": "string"},
                        "maxItems": MAX_COMPANIONS,
                    },
                    "also_plausible": {
                        "type": "array",
                        "items": {"type": "string"},
                        "maxItems": MAX_ALSO_PLAUSIBLE,
                    },
                    "certainty": {"enum": ["sure", "unsure"]},
                    "evidence": {"type": "string"},
                },
            },
        },
    },
}

_ACCEPTANCE_REQUIRED = {"concept", "variable", "certainty", "evidence"}
_ACCEPTANCE_KEYS = _ACCEPTANCE_REQUIRED | {"companions", "also_plausible"}


def validate_applicability(obj: Any) -> None:
    """Raise ValueError when the model's object breaks the structure.

    This is the STRUCTURAL layer only. A violation here refuses the
    whole answer through the adapter's repair path. Membership checks
    (the named concept is open, the named variable and companions exist
    in the dataset) run in the driver, which drops one acceptance at a
    time with an honest note.
    """
    if not isinstance(obj, dict) or set(obj) != {"acceptances"}:
        raise ValueError("expected exactly one key: acceptances")
    if not isinstance(obj["acceptances"], list):
        raise ValueError("acceptances must be a list")
    for item in obj["acceptances"]:
        if not isinstance(item, dict):
            raise ValueError("each acceptance must be an object")
        unknown = set(item) - _ACCEPTANCE_KEYS
        if unknown:
            raise ValueError(f"unknown keys: {sorted(unknown)}")
        missing = _ACCEPTANCE_REQUIRED - set(item)
        if missing:
            raise ValueError(f"missing keys: {sorted(missing)}")
        for field in ("concept", "variable"):
            if not isinstance(item[field], str) or not item[field]:
                raise ValueError(f"{field} must be a non-empty string")
        for field, cap in (("companions", MAX_COMPANIONS),
                           ("also_plausible", MAX_ALSO_PLAUSIBLE)):
            names = item.get(field, [])
            if not isinstance(names, list) or any(
                    not isinstance(n, str) or not n for n in names):
                raise ValueError(
                    f"{field} must be a list of non-empty strings")
            if len(names) > cap:
                raise ValueError(f"{field} holds more than {cap} names")
        if item["certainty"] not in ("sure", "unsure"):
            raise ValueError("certainty must be 'sure' or 'unsure'")
        if not isinstance(item["evidence"], str):
            raise ValueError("evidence must be a string")
        if item["certainty"] == "sure" and not item["evidence"].strip():
            raise ValueError("a sure acceptance must cite its evidence")


class ApplicabilityContracts:
    """The two contract hooks the adapter stack reads, nothing more."""

    raw = {"ai_classifier_schema": APPLICABILITY_SCHEMA}

    @staticmethod
    def validate_classifier_output(obj: Any) -> None:
        validate_applicability(obj)


CACHE_NAME = "applicability_answers.json"
SIDECAR_JSON = "variable_applicability.json"
SIDECAR_MD = "variable_applicability.md"
TRIAGE_JSON = "applicability_triage.json"
# The step's whole invalidation list. A stale triage must not outlive
# a newer run any more than a stale sidecar may.
OUTPUT_NAMES = (SIDECAR_JSON, SIDECAR_MD, TRIAGE_JSON)

# The status a finalize gives a concept whose sure acceptance points at
# a dataset the assembly did not keep. The evidence stays on the
# concept; the acceptance is not written as accepted.
REOPENED_STATUS = "reopened_out_of_assembly"


# ---------------------------------------------------------------------------
# the schema concepts
# ---------------------------------------------------------------------------


def _first_definition_sentence(body: str) -> str:
    """The first sentence under the ``## Definition`` heading, or ''."""
    match = re.search(r"##\s*Definition\s*\n+(.+?)(?:\n\s*\n|\Z)",
                      body, flags=re.DOTALL)
    if not match:
        return ""
    paragraph = " ".join(match.group(1).split())
    parts = re.split(r"(?<=\.)\s", paragraph, maxsplit=1)
    return parts[0].strip()


def _parse_concept(path: Path, schema_root: Path) -> dict[str, Any] | None:
    """One concept dict from one VAR-*.md, or None when it does not
    parse. The front matter is YAML between the first two --- lines."""
    import yaml  # noqa: PLC0415 - already a doc-review dependency

    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    match = re.match(r"\A---\s*\n(.*?)\n---\s*\n(.*)\Z", text,
                     flags=re.DOTALL)
    if not match:
        return None
    try:
        front = yaml.safe_load(match.group(1))
    except yaml.YAMLError:
        return None
    if not isinstance(front, dict):
        return None
    name = str(front.get("variable_name") or "").strip()
    if not name:
        return None
    raw_codes = front.get("value_codes")
    value_codes: list[dict[str, Any]] | None = None
    if isinstance(raw_codes, list):
        value_codes = [
            {"value": pair.get("value"), "label": str(pair.get("label", ""))}
            for pair in raw_codes if isinstance(pair, dict)]
    hints = front.get("source_hints") or {}
    keywords = hints.get("question_keywords") if isinstance(hints, dict) \
        else []
    return {
        "name": name,
        "variable_id": str(front.get("variable_id") or ""),
        "module": str(front.get("module_id") or ""),
        "label": str(front.get("canonical_label") or ""),
        "mapping_role": str(front.get("mapping_role") or ""),
        "data_type": str(front.get("data_type") or ""),
        "value_codes": value_codes,
        "allowed_range": front.get("allowed_range"),
        "question_keywords": [str(w) for w in keywords or []],
        "definition": _first_definition_sentence(match.group(2)),
        "file": str(path.relative_to(schema_root)),
    }


def load_schema(schema_root: Path | None = None
                ) -> tuple[list[dict], list[dict], str]:
    """(atomic concepts, derived concepts, schema hash).

    The split keys on the mapping_role field, never on a count: a
    concept with mapping_role derived_preferred is skipped and listed,
    everything else is scanned. The hash covers EVERY VAR-*.md as
    sorted (relative path, file sha256) pairs, so any schema edit moves
    the hash, the derived files included.
    """
    schema_root = Path(schema_root) if schema_root else DEFAULT_SCHEMA_ROOT
    atomic: list[dict] = []
    derived: list[dict] = []
    pairs: list[str] = []
    for path in sorted(schema_root.rglob("VAR-*.md")):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        pairs.append(f"{path.relative_to(schema_root).as_posix()}|{digest}")
        concept = _parse_concept(path, schema_root)
        if concept is None:
            continue
        if concept["mapping_role"] == "derived_preferred":
            derived.append(concept)
        else:
            atomic.append(concept)
    schema_hash = hashlib.sha256(
        "\n".join(sorted(pairs)).encode("utf-8")).hexdigest()
    return atomic, derived, schema_hash


# ---------------------------------------------------------------------------
# dataset discovery and working labels
# ---------------------------------------------------------------------------


def _completeness_reports(metadata_dir: Path
                          ) -> list[tuple[dict[str, Any], Path]]:
    """(summary, path) pairs from BOTH layouts, best path first.

    One dataset puts the report at metadata/variable_completeness.json.
    Several datasets put one report per dataset under
    metadata/variable_completeness/. The layout mirrors
    interpret_datasets.load_completeness; the path is kept because the
    sibling document_label_proposals.json sits beside each report.
    """
    metadata_dir = Path(metadata_dir)
    paths: list[Path] = []
    flat = metadata_dir / "variable_completeness.json"
    if flat.is_file():
        paths.append(flat)
    nested = metadata_dir / "variable_completeness"
    if nested.is_dir():
        paths.extend(sorted(nested.rglob("variable_completeness.json")))
    out: list[tuple[dict[str, Any], Path]] = []
    for path in paths:
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(value, dict):
            out.append((value, path))
    return out


def discover_datasets(stata_dir: Path, metadata_dir: Path
                      ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(datasets in scan order, skipped datasets).

    The scan order is variable count descending, then .dta bytes
    descending, then name. A .dta with no completeness report is
    skipped with kind no_profile. A report whose .dta is gone is
    skipped with kind no_dataset_file.
    """
    stata_dir = Path(stata_dir)
    by_name: dict[str, tuple[dict[str, Any], Path]] = {}
    for summary, path in _completeness_reports(metadata_dir):
        name = Path(str(summary.get("dataset") or "")).name
        if name:
            by_name.setdefault(name.lower(), (summary, path))
    datasets: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for path in sorted(stata_dir.glob("*.dta")):
        entry = by_name.pop(path.name.lower(), None)
        if entry is None:
            skipped.append({"dataset": path.name, "kind": "no_profile"})
            continue
        summary, report_path = entry
        counts = summary.get("counts") or {}
        datasets.append({
            "name": path.name,
            "bytes": int(path.stat().st_size),
            "variables": int(counts.get("variables") or 0),
            "summary": summary,
            "report_dir": report_path.parent,
        })
    for _, (summary, _path) in sorted(by_name.items()):
        skipped.append({
            "dataset": Path(str(summary.get("dataset") or "")).name,
            "kind": "no_dataset_file"})
    datasets.sort(key=lambda d: (-d["variables"], -d["bytes"],
                                 d["name"].lower()))
    return datasets, skipped


def working_profiles(summary: dict[str, Any],
                     report_dir: Path) -> list[dict[str, Any]]:
    """One working profile per variable, in dataset order.

    The working label is variable_label, else proposed_variable_label,
    else the document proposal from document_label_proposals.json. The
    working value labels are proposed_value_labels, else value_labels.
    The observed integer list stays LOCAL: the shape check and the
    digit descriptor read it, and the packet never carries it.
    """
    doc_labels: dict[str, str] = {}
    doc_path = Path(report_dir) / "document_label_proposals.json"
    if doc_path.is_file():
        try:
            doc = json.loads(doc_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            doc = {}
        if isinstance(doc, dict):
            # Unsure first, then sure, so a sure proposal wins.
            for field in ("proposals_unsure", "proposals_sure"):
                for entry in doc.get(field) or []:
                    if not isinstance(entry, dict):
                        continue
                    name = str(entry.get("variable") or "")
                    label = entry.get("proposed_variable_label")
                    if name and isinstance(label, str) and label.strip():
                        doc_labels[name] = label.strip()
    profiles: list[dict[str, Any]] = []
    for record in summary.get("variables") or []:
        if not isinstance(record, dict):
            continue
        name = str(record.get("variable") or "")
        if not name:
            continue
        label = (record.get("variable_label")
                 or record.get("proposed_variable_label")
                 or doc_labels.get(name) or None)
        value_labels = (record.get("proposed_value_labels")
                        or record.get("value_labels") or {})
        observed = [int(v) for v in record.get("observed_values") or []
                    if isinstance(v, (int, float))
                    and float(v) == int(v)]
        profiles.append({
            "name": name,
            "label": str(label).strip() if label else None,
            "value_labels": {str(k): str(v)
                             for k, v in dict(value_labels).items()},
            "is_categorical": bool(record.get("is_categorical")),
            "distinct": int(record.get("distinct_values") or 0),
            "observed": observed,
            "string_coded": bool(
                record.get("status") == "string_coded"
                or record.get("needs_encoding")),
        })
    return profiles


# ---------------------------------------------------------------------------
# the packet
# ---------------------------------------------------------------------------


def _digit_descriptor(observed: list[int]) -> str | None:
    """A digit-width descriptor such as "digits(1-2)". It states the
    widths only. An observed minimum or maximum is a data value and
    never travels."""
    widths = sorted({len(str(abs(v))) for v in observed})
    if not widths:
        return None
    if widths[0] == widths[-1]:
        return f"digits({widths[0]})"
    return f"digits({widths[0]}-{widths[-1]})"


def _concept_block(concept: dict[str, Any]) -> dict[str, Any]:
    block: dict[str, Any] = {
        "name": concept["name"],
        "module": concept["module"],
        "label": concept["label"],
        "data_type": concept["data_type"],
    }
    codes = concept.get("value_codes")
    if codes:
        block["value_codes"] = [f"{p['value']}={p['label']}" for p in codes]
    else:
        allowed = concept.get("allowed_range")
        block["range_summary"] = (str(allowed) if allowed
                                  else f"any {concept['data_type']} value")
    if concept.get("question_keywords"):
        block["question_keywords"] = concept["question_keywords"]
    if concept.get("definition"):
        block["definition"] = concept["definition"]
    return block


def _variable_block(profile: dict[str, Any]) -> dict[str, Any]:
    """One variable for the packet: name, working label or NO LABEL,
    the categorical flag, and either up to 12 code=label pairs or a
    distinct count with a digit-width descriptor. Observed values and
    extremes never enter."""
    block: dict[str, Any] = {
        "name": profile["name"],
        "label": profile["label"] or "NO LABEL",
        "is_categorical": profile["is_categorical"],
    }
    pairs = profile.get("value_labels") or {}
    if pairs:
        def sort_key(code: str) -> tuple[int, Any]:
            try:
                return (0, int(code))
            except ValueError:
                return (1, code)
        shown = sorted(pairs.items(), key=lambda kv: sort_key(kv[0]))
        block["value_labels"] = [f"{code}={text}" for code, text
                                 in shown[:MAX_VALUE_LABEL_PAIRS]]
        if len(pairs) > MAX_VALUE_LABEL_PAIRS:
            block["value_labels_total"] = len(pairs)
    else:
        block["distinct_values"] = profile["distinct"]
        descriptor = _digit_descriptor(profile.get("observed") or [])
        if descriptor:
            block["digits"] = descriptor
    if profile.get("string_coded"):
        block["string_coded"] = True
    return block


def build_packet(survey_id: str, dataset_name: str,
                 open_concepts: list[dict[str, Any]],
                 profiles: list[dict[str, Any]],
                 schema_hash: str) -> dict[str, Any]:
    """One packet for one dataset. The header embeds the schema hash,
    and the open-concept list is part of the payload, so a schema edit
    or a changed open set moves the payload hash on its own."""
    header = {"survey": survey_id, "dataset": dataset_name,
              "schema_hash": schema_hash}
    payload = (
        "## Scan context\n\n" + json.dumps(header, indent=2)
        + "\n\n## Open GLD concepts\n\n"
        + json.dumps([_concept_block(c) for c in open_concepts], indent=2,
                     default=str)
        + "\n\n## Variables in dataset order\n\n"
        + json.dumps([_variable_block(p) for p in profiles], indent=2,
                     default=str))
    return {
        "current_file_name": f"{survey_id}:{dataset_name}:applicability",
        "payload_kind": "text",
        "content": {"label": "open concepts and the variable profile",
                    "text": payload},
        "buildable": True,
        "file_hash": hashlib.sha256(payload.encode()).hexdigest(),
        "notes": [f"{len(open_concepts)} open concepts, "
                  f"{len(profiles)} variables"],
    }


# ---------------------------------------------------------------------------
# the cache and the adapter
# ---------------------------------------------------------------------------


def question_fingerprint() -> str:
    """A fingerprint of the prompt, the system sentence AND the schema,
    per the label doctrine: an edit to any of the three re-asks every
    packet once, because the question changed."""
    text = json.dumps([PROMPT_TEXT, SYSTEM_SENTENCE, APPLICABILITY_SCHEMA],
                      sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def cache_key(packet: dict, adapter: Any) -> str | None:
    """sha256(payload hash | model id | question fingerprint). The
    payload embeds the schema hash and the open set, so those move the
    key through the payload hash."""
    payload_hash = packet.get("file_hash")
    if not payload_hash:
        return None
    raw = (f"{payload_hash}|{label_step.model_id_of(adapter)}|"
           f"{question_fingerprint()}")
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def build_adapter(provider: str):
    """A live adapter for one backend, mirroring the label step's.
    Imports are deferred so the tests, which inject a fake, never touch
    the SDK or the gateway. The CallBudget is the same ceiling
    doc-review runs under: one packet plus the repair rounds, capped."""
    import dataclasses

    docreview = str(CODES / "docreview")
    if docreview not in sys.path:
        sys.path.insert(0, docreview)
    import classifier_config  # noqa: PLC0415
    import model_adapter  # noqa: PLC0415

    config = dataclasses.replace(classifier_config.default_config(),
                                 mode="live")
    budget = model_adapter.CallBudget(config.cost.max_total_model_calls)
    if provider == "wb_gateway":
        import gateway_adapter  # noqa: PLC0415

        readiness = str(CODES / "readiness")
        if readiness not in sys.path:
            sys.path.insert(0, readiness)
        import gld_settings  # noqa: PLC0415

        config = dataclasses.replace(
            config,
            model=dataclasses.replace(
                config.model, provider="wb_gateway",
                id=gld_settings.get("MAIFACTORY_MODEL", "gpt-5.6-sol")))

        class _GatewayApplicabilityAdapter(gateway_adapter.GatewayAdapter):
            def build_request(self, packet, history=()):
                request = super().build_request(packet, history)
                request["instructions"] = SYSTEM_SENTENCE
                return request

        return _GatewayApplicabilityAdapter(
            config, ApplicabilityContracts(), prompt_text=PROMPT_TEXT,
            budget=budget)

    class _ApplicabilityAdapter(model_adapter.ModelAdapter):
        def build_request(self, packet, history=()):
            request = super().build_request(packet, history)
            request["system"] = SYSTEM_SENTENCE
            return request

    return _ApplicabilityAdapter(config, ApplicabilityContracts(),
                                 prompt_text=PROMPT_TEXT, budget=budget)


def _usage_of(outcome: Any) -> dict[str, Any]:
    """Tokens in and out for one call, from whatever the adapter
    reports. An adapter that reports nothing gets an honest marker,
    never invented zeros. Copied from interpret_datasets, which owns
    the doctrine."""
    usage = getattr(outcome, "usage", None)
    if usage is None:
        return {"usage_reported": False}
    if hasattr(usage, "as_dict"):
        try:
            return dict(usage.as_dict())
        except Exception:  # noqa: BLE001 - usage is advisory
            return {"usage_reported": False}
    if isinstance(usage, dict):
        return dict(usage)
    out: dict[str, Any] = {}
    for name in ("input_tokens", "output_tokens",
                 "cache_read_input_tokens", "cache_creation_input_tokens"):
        value = getattr(usage, name, None)
        if isinstance(value, int):
            out[name] = value
    return out or {"usage_reported": False}


# ---------------------------------------------------------------------------
# the deterministic shape check
# ---------------------------------------------------------------------------


def shape_check(concept: dict[str, Any],
                profile: dict[str, Any]) -> tuple[str, list[str]]:
    """("ok" | "downgrade" | "refuse", reasons).

    A hard contradiction refuses the acceptance: is_categorical true
    against data_type numeric_continuous, or is_categorical false
    against a categorical data_type. A soft mismatch downgrades sure to
    unsure: observed codes outside value_codes, or no working label
    from any source.
    """
    data_type = concept.get("data_type") or ""
    categorical = bool(profile.get("is_categorical"))
    if categorical and data_type == "numeric_continuous":
        return "refuse", [
            f"is_categorical true against data_type {data_type}"]
    if not categorical and data_type in ("categorical_unordered",
                                         "categorical_ordered"):
        return "refuse", [
            f"is_categorical false against data_type {data_type}"]
    reasons: list[str] = []
    codes = concept.get("value_codes") or []
    allowed: set[int] = set()
    for pair in codes:
        try:
            allowed.add(int(pair.get("value")))
        except (TypeError, ValueError):
            pass
    observed = profile.get("observed") or []
    if allowed and observed:
        outside = sorted(v for v in set(observed) if v not in allowed)
        if outside:
            reasons.append("observed codes outside value_codes: "
                           f"{outside[:6]}")
    if not profile.get("label"):
        reasons.append("no working label from any source")
    if reasons:
        return "downgrade", reasons
    return "ok", []


# ---------------------------------------------------------------------------
# the step
# ---------------------------------------------------------------------------


def _fresh_state() -> dict[str, Any]:
    return {"status": "open", "acceptance": None,
            "provisional_before": None, "later_unsure": [],
            "shape_refusals": []}


def run_applicability(stata_dir: Path, metadata_dir: Path, adapter: Any,
                      schema_root: Path | None = None, *,
                      dataset_names: list[str] | None = None) -> dict[str, Any]:
    """The whole applicability pass for one survey, in one shot.

    The adapter is any object with ``classify(packet) -> outcome``
    where the outcome has ``obj`` and ``valid``; the tests inject a
    fake, the pipeline passes a live one. Returns a dict whose keys
    include ``status`` (applicability_ready, nothing_accepted,
    all_calls_failed, no_datasets or no_schema), ``concepts``,
    ``scan_order``, ``not_used`` and ``calls_made``. Writes the two
    sidecars itself, on every status, so an earlier run's acceptances
    never outlive a run that produced none.
    """
    metadata_dir = Path(metadata_dir)
    remove_stale_outputs(metadata_dir)
    result = _sweep(stata_dir, metadata_dir, adapter, schema_root,
                    dataset_names=dataset_names)
    _finish(result, metadata_dir)
    return result


def _sweep(stata_dir: Path, metadata_dir: Path, adapter: Any,
           schema_root: Path | None = None, *,
           dataset_names: list[str] | None = None) -> dict[str, Any]:
    """The sweep engine both modes share: the scan, the cache, the
    greedy first-accept rule, and the shape check. It writes nothing;
    the callers own the writes."""
    stata_dir = Path(stata_dir)
    metadata_dir = Path(metadata_dir)
    atomic, derived, schema_hash = load_schema(schema_root)
    result: dict[str, Any] = {
        "survey": "",
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "nothing_accepted",
        "schema_hash": schema_hash,
        "scan_order": [],
        "skipped_datasets": [],
        "concepts": [],
        "derived_skipped": [
            {"concept": c["name"], "module": c["module"],
             "label": c["label"]} for c in derived],
        "conflicts": [],
        "not_used": {},
        "dropped": [],
        "failures": [],
        "calls_made": 0,
        "cache_hits": 0,
        "calls": [],
        "counts": {},
        # Variable names per scanned dataset. Names are metadata and
        # already travel in the packets; finalize reads this to
        # recompute the not-used pool after a reopen or a pin.
        "dataset_variables": {},
    }
    if not atomic:
        result["status"] = "no_schema"
        return result

    datasets, skipped = discover_datasets(stata_dir, metadata_dir)
    if dataset_names is not None:
        # An assembled output is its own matching scope. Other files in
        # the same publication directory must not close its concepts.
        wanted = set(dataset_names)
        if any(not isinstance(name, str) or not name
               or Path(name).name != name or "\\" in name for name in wanted):
            raise ValueError("dataset_names must contain exact dataset basenames")
        datasets = [entry for entry in datasets if entry["name"] in wanted]
        skipped = [entry for entry in skipped if entry["dataset"] in wanted]
        present = {entry["name"] for entry in datasets}
        reported = {entry["dataset"] for entry in skipped}
        skipped.extend({"dataset": name, "kind": "no_dataset_file"}
                       for name in sorted(wanted - present - reported))
    result["skipped_datasets"] = skipped
    if not datasets:
        result["status"] = "no_datasets"
        return result
    result["survey"] = str(datasets[0]["summary"].get("survey")
                           or stata_dir.name)

    concept_by_name = {c["name"]: c for c in atomic}
    states = {c["name"]: _fresh_state() for c in atomic}
    used: dict[str, set[str]] = {}
    claims: dict[str, dict[str, list[str]]] = {}
    cache = label_step.AnswerCache(metadata_dir / CACHE_NAME)
    had_failure = False
    successes = 0

    for position, scan in enumerate(datasets, start=1):
        name = scan["name"]
        order_entry = {"position": position, "dataset": name,
                       "variables": scan["variables"],
                       "bytes": scan["bytes"], "outcome": ""}
        result["scan_order"].append(order_entry)
        profiles = working_profiles(scan["summary"], scan["report_dir"])
        profile_by_name = {p["name"]: p for p in profiles}
        used.setdefault(name, set())
        claims.setdefault(name, {})
        scan["variable_names"] = [p["name"] for p in profiles]
        result["dataset_variables"][name] = scan["variable_names"]

        open_concepts = [c for c in atomic
                         if states[c["name"]]["status"] != "closed"]
        if not open_concepts:
            order_entry["outcome"] = "not_scanned"
            order_entry["note"] = "every concept was already closed"
            continue

        packet = build_packet(result["survey"], name, open_concepts,
                              profiles, schema_hash)
        answer_key = cache_key(packet, adapter)
        obj = cache.get(answer_key)
        if obj is not None:
            try:
                # A cached answer is checked against TODAY'S structure.
                # An answer stored under an older one is a miss, asked
                # again.
                validate_applicability(obj)
            except ValueError:
                obj = None
                cache.hits -= 1
        if obj is None:
            result["calls_made"] += 1
            try:
                outcome = adapter.classify(packet)
            except Exception as exc:  # a transport failure or the cap
                # The adapter already retried and repaired what it
                # could. The concepts stay open and the scan continues.
                result["failures"].append({
                    "dataset": name, "kind": "model_call_failed",
                    "errors": [f"{type(exc).__name__}: {exc}"]})
                order_entry["outcome"] = "model_call_failed"
                had_failure = True
                continue
            result["calls"].append(_usage_of(outcome))
            if not getattr(outcome, "valid", False):
                # The adapter already spent its one repair call; a bad
                # object here fails this dataset, never the whole run.
                result["failures"].append({
                    "dataset": name, "kind": "model_output_invalid",
                    "errors": list(getattr(outcome, "errors", ()))})
                order_entry["outcome"] = "model_output_invalid"
                had_failure = True
                continue
            obj = outcome.obj
            try:
                # The adapter validated already; this re-check guards
                # against an adapter that did not (a fake, or a bug).
                validate_applicability(obj)
            except ValueError as exc:
                result["failures"].append({
                    "dataset": name, "kind": "model_output_invalid",
                    "errors": [str(exc)]})
                order_entry["outcome"] = "model_output_invalid"
                had_failure = True
                continue
            # Stored the moment it is paid for, never at the run's end.
            cache.put(answer_key, obj,
                      str(packet.get("current_file_name") or ""))
            order_entry["outcome"] = "answered"
        else:
            order_entry["outcome"] = "answered_from_cache"
        successes += 1

        open_names = {c["name"] for c in open_concepts}
        seen_concepts: set[str] = set()
        for item in obj.get("acceptances", []):
            concept_name = item.get("concept")
            variable = item.get("variable")
            words = f"{concept_name} <- {variable} in {name}"
            if concept_name in seen_concepts:
                result["dropped"].append({
                    "acceptance": words,
                    "note": "the concept was answered more than once; "
                            "the first answer kept"})
                continue
            if concept_name not in open_names:
                result["dropped"].append({
                    "acceptance": words,
                    "note": "not an open concept in this packet"})
                continue
            if variable not in profile_by_name:
                result["dropped"].append({
                    "acceptance": words,
                    "note": "names an unknown variable"})
                continue
            companions = [c for c in (item.get("companions") or [])
                          if c != variable]
            unknown = [c for c in companions if c not in profile_by_name]
            if unknown:
                result["dropped"].append({
                    "acceptance": words,
                    "note": f"names an unknown companion: {unknown[0]}"})
                continue
            seen_concepts.add(concept_name)
            also = [a for a in (item.get("also_plausible") or [])
                    if a in profile_by_name
                    and a != variable][:MAX_ALSO_PLAUSIBLE]
            state = states[concept_name]
            verdict, reasons = shape_check(concept_by_name[concept_name],
                                           profile_by_name[variable])
            if verdict == "refuse":
                state["shape_refusals"].append({
                    "dataset": name, "variable": variable,
                    "reason": "; ".join(reasons)})
                continue
            entry: dict[str, Any] = {
                "dataset": name, "variable": variable,
                "companions": companions, "also_plausible": also,
                "certainty": item.get("certainty"),
                "evidence": item.get("evidence", ""),
            }
            if verdict == "downgrade":
                if entry["certainty"] == "sure":
                    entry["certainty"] = "unsure"
                    entry["shape_downgraded"] = reasons
                else:
                    entry["shape_notes"] = reasons
            if had_failure:
                entry["scanned_after_failure"] = True
            recorded = True
            if entry["certainty"] == "sure":
                if state["status"] == "provisional":
                    state["provisional_before"] = state["acceptance"]
                state["acceptance"] = entry
                state["status"] = "closed"
            elif state["status"] == "open":
                state["acceptance"] = entry
                state["status"] = "provisional"
            elif len(state["later_unsure"]) < MAX_LATER_UNSURE:
                # A later unsure acceptance never replaces the first.
                state["later_unsure"].append(entry)
            else:
                recorded = False
                result["dropped"].append({
                    "acceptance": words,
                    "note": f"more than {MAX_LATER_UNSURE} later unsure "
                            "acceptances; not recorded"})
            if recorded:
                for used_name in [variable] + companions:
                    used[name].add(used_name)
                    claims[name].setdefault(used_name, [])
                    if concept_name not in claims[name][used_name]:
                        claims[name][used_name].append(concept_name)

    # Every unclaimed variable of a scanned dataset is "not used". A
    # failed dataset carries no verdict: nothing judged its variables.
    for scan in datasets:
        name = scan["name"]
        outcome = next(entry["outcome"] for entry in result["scan_order"]
                       if entry["dataset"] == name)
        if outcome in ("answered", "answered_from_cache", "not_scanned"):
            result["not_used"][name] = [
                v for v in scan.get("variable_names", [])
                if v not in used.get(name, set())]

    for name in sorted(claims):
        for variable in sorted(claims[name]):
            concepts = claims[name][variable]
            if len(concepts) > 1:
                result["conflicts"].append({
                    "dataset": name, "variable": variable,
                    "concepts": concepts})

    result["concepts"] = [
        {
            "concept": c["name"], "module": c["module"],
            "label": c["label"], "data_type": c["data_type"],
            "status": states[c["name"]]["status"],
            "acceptance": states[c["name"]]["acceptance"],
            "provisional_before": states[c["name"]]["provisional_before"],
            "later_unsure": states[c["name"]]["later_unsure"],
            "shape_refusals": states[c["name"]]["shape_refusals"],
        }
        for c in atomic]

    closed = sum(1 for c in result["concepts"] if c["status"] == "closed")
    provisional = sum(1 for c in result["concepts"]
                      if c["status"] == "provisional")
    result["counts"] = {
        "concepts": len(atomic),
        "derived_skipped": len(derived),
        "closed": closed,
        "provisional": provisional,
        "open": len(atomic) - closed - provisional,
        "datasets": len(datasets),
        "failed_datasets": len(result["failures"]),
        "not_used": sum(len(v) for v in result["not_used"].values()),
        "conflicts": len(result["conflicts"]),
    }
    result["cache_hits"] = cache.hits
    result["attribution"] = adapter.attribution() \
        if hasattr(adapter, "attribution") else {}
    if result["failures"] and successes == 0:
        result["status"] = "all_calls_failed"
    elif closed or provisional:
        result["status"] = "applicability_ready"
    else:
        result["status"] = "nothing_accepted"
    return result


# ---------------------------------------------------------------------------
# the split mode: run_sweep, then the assembly, then finalize
# ---------------------------------------------------------------------------


def _dataset_key(name: Any) -> str:
    """The join key for a dataset name: the basename, casefolded. It
    accepts names written on either platform."""
    return str(name or "").replace("\\", "/").rsplit("/", 1)[-1].casefold()


def build_triage(result: dict[str, Any]) -> dict[str, Any]:
    """The triage view of one sweep result.

    The triage carries the whole sweep result, so finalize can rebuild
    the final file from the triage alone. On top of it sit a "kind"
    marker, the unmatched concepts, and a per-dataset view: the sure
    acceptances with their evidence, the unsure ones, the conflicts,
    the shape refusals, and the not-used pool. A dataset without a
    not_used key carries no verdict, because its call failed.
    """
    triage = dict(result)
    triage["kind"] = "applicability_triage"
    view: dict[str, dict[str, Any]] = {}

    def bucket(name: str) -> dict[str, Any]:
        return view.setdefault(name, {
            "variables": [], "sure": [], "unsure": [],
            "conflicts": [], "shape_refusals": []})

    for name, names in (result.get("dataset_variables") or {}).items():
        bucket(name)["variables"] = list(names)
    for concept in result.get("concepts") or []:
        entry = concept.get("acceptance")
        if isinstance(entry, dict):
            side = "sure" if entry.get("certainty") == "sure" else "unsure"
            bucket(str(entry.get("dataset")))[side].append(
                {"concept": concept["concept"], **entry})
        for later in concept.get("later_unsure") or []:
            bucket(str(later.get("dataset")))["unsure"].append(
                {"concept": concept["concept"], **later,
                 "role": "later_unsure"})
        for refusal in concept.get("shape_refusals") or []:
            bucket(str(refusal.get("dataset")))["shape_refusals"].append(
                {"concept": concept["concept"], **refusal})
    for conflict in result.get("conflicts") or []:
        bucket(str(conflict.get("dataset")))["conflicts"].append(
            dict(conflict))
    for name, unused in (result.get("not_used") or {}).items():
        bucket(name)["not_used"] = list(unused)
    triage["datasets"] = view
    triage["unmatched_concepts"] = [
        {"concept": c["concept"], "module": c["module"], "label": c["label"]}
        for c in result.get("concepts") or [] if c.get("status") == "open"]
    return triage


def run_sweep(stata_dir: Path, metadata_dir: Path, adapter: Any,
              schema_root: Path | None = None) -> dict[str, Any]:
    """Phase 1 of the split mode: the sweep without the final write.

    It does everything run_applicability does except the final
    JSON/.md write. It removes the step's stale outputs first, so
    yesterday's final file cannot stand beside today's triage, then
    writes the triage to ``applicability_triage.json`` and returns it.
    The caller runs the assembly and hands the triage to ``finalize``.
    """
    metadata_dir = Path(metadata_dir)
    remove_stale_outputs(metadata_dir)
    result = _sweep(stata_dir, metadata_dir, adapter, schema_root)
    triage = build_triage(result)
    _write_atomic(metadata_dir / TRIAGE_JSON,
                  json.dumps(triage, indent=2, default=str) + "\n")
    _record_runlog(result, metadata_dir, kind="applicability_sweep")
    return triage


def _normalize_membership(membership: Any) -> dict[str, Any] | None:
    """One shape for the membership, or None when every dataset stays.

    The caller may pass a plain list of surviving dataset names, or a
    dict with "datasets", an optional "renames" list in the emission
    report's shape ({"in": dataset, "from": column, "to": column}),
    and an optional "columns" list naming the assembled file's
    columns. When "columns" is given, a pin outside it is dropped.
    """
    if membership is None:
        return None
    if isinstance(membership, dict):
        names = [str(n) for n in membership.get("datasets") or []]
        raw_renames = [r for r in (membership.get("renames")
                                   or membership.get("renames_needed")
                                   or []) if isinstance(r, dict)]
        columns = membership.get("columns")
    else:
        names = [str(n) for n in membership]
        raw_renames = []
        columns = None
    rename_map: dict[tuple[str, str], str] = {}
    for rename in raw_renames:
        from_name = str(rename.get("from") or "")
        to_name = str(rename.get("to") or "")
        if from_name and to_name:
            rename_map[(_dataset_key(rename.get("in")), from_name)] = to_name
    return {
        "names": names,
        "name_set": {_dataset_key(n) for n in names},
        "renames": raw_renames,
        "rename_map": rename_map,
        "columns": ({str(c) for c in columns}
                    if isinstance(columns, (list, tuple, set)) else None),
    }


def _pin_acceptance(pin: dict[str, Any]) -> dict[str, Any]:
    """The acceptance entry one pin lands as. The sweep's doctrine
    holds here too: a sure acceptance without evidence does not
    exist."""
    evidence = str(pin.get("evidence") or "")
    certainty = pin.get("certainty")
    if certainty not in ("sure", "unsure"):
        certainty = "sure" if evidence.strip() else "unsure"
    entry: dict[str, Any] = {
        "dataset": str(pin.get("dataset") or ""),
        "variable": pin["column"],
        "companions": [], "also_plausible": [],
        "certainty": certainty,
        "evidence": evidence,
        "pinned": True,
        "assembled_column": pin["column"],
    }
    if certainty == "sure" and not evidence.strip():
        entry["certainty"] = "unsure"
        entry["pin_downgraded"] = ["a sure pin must cite its evidence"]
    return entry


def finalize(triage: dict[str, Any] | Path | str, membership: Any,
             pins: list[dict[str, Any]] | None,
             out_paths: Path | str) -> dict[str, Any]:
    """Phase 3 of the split mode: merge, then write ONCE.

    ``triage`` is the dict run_sweep returned, or the path of
    ``applicability_triage.json``. ``membership`` names the datasets
    the assembly kept, with the emission report's rename map (see
    ``_normalize_membership``); None keeps every scanned dataset.
    ``pins`` are the agent's decisions, one per concept: {"concept",
    "column" (the post-assembly name), optional "dataset",
    "certainty", "evidence"}. ``pins=None`` is the fallback with no
    agent. ``out_paths`` is the metadata directory; the two sidecars
    land there.

    The merge rules:
      * A sure sweep acceptance whose dataset survived passes through
        untouched; the rename map only adds its post-assembly name as
        "assembled_column".
      * A sure acceptance whose dataset did not survive is NOT written
        as accepted. The concept's status becomes
        reopened_out_of_assembly, and the entry with its evidence
        stays on the concept.
      * An unsure acceptance stays unsure. Outside the membership it
        carries "out_of_assembly": true.
      * A pin lands as the concept's acceptance under its
        post-assembly column name. A pin that names an unknown
        concept, repeats a concept, lacks a column, or names a column
        outside membership["columns"] is dropped with a note, never
        silently.

    The conflicts, the not-used pool, the counts and the status are
    recomputed from the acceptances that stand. The final JSON keeps
    every key the one-shot file carries and adds the "membership"
    section, so the workbook writer reads both files the same way.
    """
    metadata_dir = Path(out_paths)
    if isinstance(triage, (str, Path)):
        triage = json.loads(Path(triage).read_text(encoding="utf-8"))
    result = copy.deepcopy(dict(triage))
    result.pop("kind", None)
    result.pop("datasets", None)
    result.pop("unmatched_concepts", None)
    member = _normalize_membership(membership)

    scanned = [str(e.get("dataset")) for e in result.get("scan_order") or []]
    if member is None:
        surviving = list(scanned)
        surviving_set = {_dataset_key(n) for n in scanned}
        rename_map: dict[tuple[str, str], str] = {}
        columns = None
        renames: list[dict[str, str]] = []
    else:
        surviving = member["names"]
        surviving_set = member["name_set"]
        rename_map = member["rename_map"]
        columns = member["columns"]
        renames = member["renames"]

    concepts = [c for c in result.get("concepts") or []
                if isinstance(c, dict)]
    known = {str(c.get("concept")) for c in concepts}

    # The pins: first per concept, the greedy rule again.
    pin_by_concept: dict[str, dict[str, Any]] = {}
    pins_dropped: list[dict[str, Any]] = []
    for pin in (pins or []):
        if not isinstance(pin, dict):
            pins_dropped.append({"pin": str(pin), "note": "not an object"})
            continue
        concept_name = str(pin.get("concept") or "")
        column = str(pin.get("column") or pin.get("variable") or "")
        words = f"{concept_name or '?'} -> {column or '?'}"
        if not concept_name or concept_name not in known:
            pins_dropped.append({"pin": words,
                                 "note": "names an unknown concept"})
            continue
        if not column:
            pins_dropped.append({"pin": words, "note": "names no column"})
            continue
        if columns is not None and column not in columns:
            pins_dropped.append({
                "pin": words,
                "note": "names a column outside the assembled file"})
            continue
        if concept_name in pin_by_concept:
            pins_dropped.append({
                "pin": words,
                "note": "the concept was pinned more than once; the "
                        "first pin kept"})
            continue
        pin_by_concept[concept_name] = {**pin, "column": column}

    reopened: list[dict[str, Any]] = []
    pins_applied: list[str] = []
    for concept in concepts:
        name = str(concept.get("concept"))
        pin = pin_by_concept.get(name)
        if pin is not None:
            old = concept.get("acceptance")
            if isinstance(old, dict):
                # The pin decides, and the sweep's entry stays
                # visible; evidence is never silently dropped.
                concept["sweep_acceptance"] = old
            entry = _pin_acceptance(pin)
            concept["acceptance"] = entry
            concept["status"] = ("closed" if entry["certainty"] == "sure"
                                 else "provisional")
            pins_applied.append(name)
            continue
        entry = concept.get("acceptance")
        if not isinstance(entry, dict):
            continue
        inside = _dataset_key(entry.get("dataset")) in surviving_set
        if entry.get("certainty") == "sure" and not inside:
            concept["status"] = REOPENED_STATUS
            concept["acceptance"] = None
            concept[REOPENED_STATUS] = {
                **entry,
                "reason": "the dataset is not in the assembly membership"}
            reopened.append({
                "concept": name, "dataset": entry.get("dataset"),
                "variable": entry.get("variable"),
                "certainty": entry.get("certainty"),
                "evidence": entry.get("evidence", "")})
        elif inside:
            entry["assembled_column"] = rename_map.get(
                (_dataset_key(entry.get("dataset")),
                 str(entry.get("variable"))),
                str(entry.get("variable")))
        else:
            entry["out_of_assembly"] = True

    # Recompute the claims from the entries that stand, then the
    # conflicts and the not-used pool. The recorded history claims
    # too, as in the sweep: a superseded provisional and the later
    # unsure entries keep their variables out of not-used. A reopened
    # acceptance and a pin-superseded one claim nothing. A dataset
    # that carried no verdict in the sweep still carries none.
    claims: dict[str, dict[str, list[str]]] = {}
    for concept in concepts:
        recorded: list[dict[str, Any]] = []
        entry = concept.get("acceptance")
        if (isinstance(entry, dict)
                and concept.get("status") in ("closed", "provisional")):
            recorded.append(entry)
        before = concept.get("provisional_before")
        if isinstance(before, dict):
            recorded.append(before)
        recorded.extend(e for e in concept.get("later_unsure") or []
                        if isinstance(e, dict))
        for item in recorded:
            dataset = str(item.get("dataset") or "")
            for used_name in ([str(item.get("variable"))]
                              + [str(c)
                                 for c in item.get("companions") or []]):
                claims.setdefault(dataset, {}).setdefault(used_name, [])
                if concept["concept"] not in claims[dataset][used_name]:
                    claims[dataset][used_name].append(concept["concept"])
    result["conflicts"] = [
        {"dataset": dataset, "variable": variable,
         "concepts": claims[dataset][variable]}
        for dataset in sorted(claims)
        for variable in sorted(claims[dataset])
        if len(claims[dataset][variable]) > 1]
    variables_of = result.get("dataset_variables") or {}
    for name in list(result.get("not_used") or {}):
        names = variables_of.get(name)
        if names is None:
            continue
        claimed = set(claims.get(name, {}))
        result["not_used"][name] = [v for v in names if v not in claimed]

    if concepts:
        closed = sum(1 for c in concepts if c.get("status") == "closed")
        provisional = sum(1 for c in concepts
                          if c.get("status") == "provisional")
        counts = dict(result.get("counts") or {})
        counts.update({
            "closed": closed,
            "provisional": provisional,
            "reopened": len(reopened),
            "open": len(concepts) - closed - provisional - len(reopened),
            "not_used": sum(len(v) for v
                            in (result.get("not_used") or {}).values()),
            "conflicts": len(result["conflicts"]),
            "pinned": len(pins_applied),
        })
        result["counts"] = counts
        if result.get("status") not in ("no_schema", "no_datasets",
                                        "all_calls_failed"):
            result["status"] = ("applicability_ready"
                                if closed or provisional
                                else "nothing_accepted")

    result["membership"] = {
        "mode": "fallback" if pins is None else "pins",
        "datasets": surviving,
        "dropped_datasets": [n for n in scanned
                             if _dataset_key(n) not in surviving_set],
        "renames": renames,
        "reopened_out_of_assembly": reopened,
        "pins_applied": pins_applied,
        "pins_dropped": pins_dropped,
    }
    if member is None:
        result["membership"]["note"] = ("no membership was given; every "
                                        "scanned dataset stays")
    result["finalized_at_utc"] = datetime.now(timezone.utc).isoformat()
    _finish(result, metadata_dir)
    return result


def _finish(result: dict[str, Any], metadata_dir: Path) -> None:
    try:
        write_sidecars(result, metadata_dir)
    except OSError:
        remove_stale_outputs(metadata_dir)
        raise
    _record_runlog(result, metadata_dir)


def _record_runlog(result: dict[str, Any], metadata_dir: Path,
                   kind: str = "applicability") -> None:
    """One runlog entry, of kind ``applicability`` for a finished pass
    and ``applicability_sweep`` for the split mode's first half. The
    log must never stop the run; runlog.record already swallows its
    own failures, and this wrapper swallows the import too."""
    try:
        readiness = str(CODES / "readiness")
        if readiness not in sys.path:
            sys.path.insert(0, readiness)
        import runlog  # noqa: PLC0415

        counts = result.get("counts") or {}
        status = result.get("status")
        runlog.RunLog(metadata_dir, "data",
                      str(result.get("survey") or "")).record(
            kind,
            outcome=("done" if status in ("applicability_ready",
                                          "nothing_accepted")
                     else str(status)),
            datasets=counts.get("datasets"),
            closed=counts.get("closed"),
            provisional=counts.get("provisional"),
            open=counts.get("open"),
            cache_hits=result.get("cache_hits"),
            calls=result.get("calls_made"))
    except Exception:  # noqa: BLE001 - a log must never stop the step
        pass


# ---------------------------------------------------------------------------
# the sidecars
# ---------------------------------------------------------------------------


def _write_atomic(path: Path, text: str) -> None:
    """Write whole or not at all. A reader that races the writer sees
    the old file or the new one, never a torn one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".part")
    temp.write_text(text, encoding="utf-8")
    temp.replace(path)


def remove_stale_outputs(metadata_dir: Path) -> list[str]:
    """Remove this step's outputs from an earlier run: the two
    sidecars and the triage. Returns what went. The pipeline calls
    this when a run declines or skips the step, so yesterday's
    acceptances never read as today's. The folder itself is left
    alone."""
    metadata_dir = Path(metadata_dir)
    removed = []
    for name in OUTPUT_NAMES:
        path = metadata_dir / name
        if path.exists():
            path.unlink()
            removed.append(name)
    return removed


def _guard_line(entry: dict[str, Any]) -> str:
    """The first-accept guard sentence for one acceptance."""
    line = f"accepted {entry.get('variable')} as first match"
    also = entry.get("also_plausible") or []
    if also:
        line += ("; also plausible, not examined: " + ", ".join(also))
    return line


def write_sidecars(result: dict[str, Any],
                   metadata_dir: Path) -> dict[str, Path]:
    """variable_applicability.json and .md, written on every status.

    The .md is rendered whole from the JSON on every write. A failed or
    empty run overwrites what an earlier run wrote, so the sidecar on
    disk always describes the LAST run.
    """
    metadata_dir = Path(metadata_dir)
    json_path = metadata_dir / SIDECAR_JSON
    _write_atomic(json_path, json.dumps(result, indent=2, default=str) + "\n")

    cell = lambda text: str(text).replace("|", "\\|")  # noqa: E731
    counts = result.get("counts") or {}
    lines = [
        "# Variable applicability",
        "",
        "A model mapped the open GLD concepts onto each dataset's "
        "labelled variables, first match accepted. Every line here is a "
        "proposal for a person to review. \"Not used\" is a review "
        "verdict, never a delete instruction.",
        "",
        f"- Survey: `{result.get('survey')}`",
        f"- Status: `{result.get('status')}`",
        f"- Concepts: {counts.get('concepts', 0)} scanned "
        f"({counts.get('closed', 0)} closed, "
        f"{counts.get('provisional', 0)} provisional, "
        f"{counts.get('open', 0)} open), "
        f"{counts.get('derived_skipped', 0)} derived, not scanned",
        f"- Model calls: {result.get('calls_made', 0)}, "
        f"answered from cache: {result.get('cache_hits', 0)}",
        "",
    ]
    membership = result.get("membership")
    if membership:
        lines += ["## Membership", "",
                  "The assembly kept these datasets. A sure acceptance "
                  "outside them was reopened, not written as accepted.",
                  ""]
        kept = ", ".join(f"`{cell(n)}`"
                         for n in membership.get("datasets") or [])
        lines.append(f"- Kept: {kept or 'none'}")
        dropped_sets = membership.get("dropped_datasets") or []
        if dropped_sets:
            lines.append("- Set aside: "
                         + ", ".join(f"`{cell(n)}`" for n in dropped_sets))
        if membership.get("renames"):
            lines.append("- Renames applied by the assembly: "
                         f"{len(membership['renames'])}")
        if membership.get("pins_applied"):
            lines.append("- Pinned by the agent: "
                         + ", ".join(f"`{cell(n)}`"
                                     for n in membership["pins_applied"]))
        for item in membership.get("pins_dropped") or []:
            lines.append(f"- Pin dropped: {cell(item.get('pin'))}: "
                         f"{cell(item.get('note'))}")
        lines.append("")
        reopened = membership.get("reopened_out_of_assembly") or []
        if reopened:
            lines += ["### Reopened out of the assembly", "",
                      "The sweep accepted these, but their dataset is "
                      "not in the assembled output. The evidence is "
                      "kept; a person must place each concept again.", ""]
            for item in reopened:
                lines.append(f"- `{cell(item.get('concept'))}` <- "
                             f"`{cell(item.get('variable'))}` in "
                             f"`{cell(item.get('dataset'))}`: "
                             f"{cell(item.get('evidence'))}")
            lines.append("")
    if result.get("failures"):
        lines += ["## Failed dataset calls", "",
                  "A failed dataset leaves every concept open and "
                  "carries no not-used verdict.", ""]
        for failure in result["failures"]:
            errors = "; ".join(str(e) for e in failure.get("errors") or [])
            lines.append(f"- `{cell(failure.get('dataset'))}`: "
                         f"{cell(failure.get('kind'))}"
                         + (f" ({cell(errors)})" if errors else ""))
        lines.append("")
    order = result.get("scan_order") or []
    if order:
        lines += ["## Scan order", "",
                  "The order is variable count, then bytes, then name.",
                  "",
                  "| # | Dataset | Variables | Bytes | Outcome |",
                  "|---|---|---|---|---|"]
        for entry in order:
            outcome = str(entry.get("outcome") or "")
            if entry.get("note"):
                outcome += f" ({entry['note']})"
            lines.append(f"| {entry.get('position')} | "
                         f"`{cell(entry.get('dataset'))}` | "
                         f"{entry.get('variables')} | "
                         f"{entry.get('bytes')} | {cell(outcome)} |")
        lines.append("")
    concepts = result.get("concepts") or []
    accepted = [c for c in concepts if c.get("acceptance")]
    if accepted:
        lines += ["## Acceptances", "",
                  "| Concept | Dataset | Variable | Certainty | "
                  "Companions | First-accept guard |",
                  "|---|---|---|---|---|---|"]
        for concept in accepted:
            entry = concept["acceptance"]
            lines.append(
                f"| `{cell(concept['concept'])}` | "
                f"`{cell(entry.get('dataset'))}` | "
                f"`{cell(entry.get('variable'))}` | "
                f"{cell(entry.get('certainty'))} | "
                f"{cell(', '.join(entry.get('companions') or []))} | "
                f"{cell(_guard_line(entry))} |")
        lines.append("")
        for concept in accepted:
            entry = concept["acceptance"]
            name = concept["concept"]
            if entry.get("shape_downgraded"):
                lines.append(f"- `{name}`: the shape check downgraded "
                             "sure to unsure: "
                             + "; ".join(entry["shape_downgraded"]))
            if entry.get("scanned_after_failure"):
                lines.append(f"- `{name}`: accepted after an earlier "
                             "dataset call failed")
            if concept.get("provisional_before"):
                before = concept["provisional_before"]
                lines.append(
                    f"- `{name}`: a later sure acceptance superseded the "
                    f"provisional `{cell(before.get('variable'))}` in "
                    f"`{cell(before.get('dataset'))}`")
            for later in concept.get("later_unsure") or []:
                lines.append(
                    f"- `{name}`: a later unsure acceptance of "
                    f"`{cell(later.get('variable'))}` in "
                    f"`{cell(later.get('dataset'))}` was recorded and "
                    "did not replace the first")
        lines.append("")
    refusals = [(c["concept"], r) for c in concepts
                for r in c.get("shape_refusals") or []]
    if refusals:
        lines += ["## Shape refusals", "",
                  "The deterministic check refused these acceptances "
                  "and kept the concepts open.", ""]
        for concept_name, refusal in refusals:
            lines.append(f"- `{concept_name}` <- "
                         f"`{cell(refusal.get('variable'))}` in "
                         f"`{cell(refusal.get('dataset'))}`: "
                         f"{cell(refusal.get('reason'))}")
        lines.append("")
    unmatched = [c for c in concepts if c["status"] == "open"]
    if unmatched:
        lines += ["## Unmatched concepts", ""]
        for concept in unmatched:
            lines.append(f"- `{concept['concept']}` ({concept['module']}): "
                         f"{cell(concept['label'])}")
        lines.append("")
    if result.get("derived_skipped"):
        lines += ["## Derived concepts, not scanned", "",
                  "These concepts carry mapping_role derived_preferred. "
                  "The pass skips them. Check this list for a precoded "
                  "column the survey may already carry.", ""]
        for item in result["derived_skipped"]:
            lines.append(f"- `{item['concept']}` ({item['module']}): "
                         f"{cell(item['label'])}")
        lines.append("")
    if result.get("conflicts"):
        lines += ["## Conflicts", "",
                  "A variable claimed by several concepts stands, and a "
                  "person must decide.", ""]
        for conflict in result["conflicts"]:
            lines.append(f"- `{cell(conflict['variable'])}` in "
                         f"`{cell(conflict['dataset'])}`: claimed by "
                         + ", ".join(f"`{c}`"
                                     for c in conflict["concepts"]))
        lines.append("")
    not_used = result.get("not_used") or {}
    if not_used:
        lines += ["## Not used", "",
                  "| Dataset | Not used | Variables |", "|---|---|---|"]
        for name in sorted(not_used):
            names = not_used[name]
            shown = ", ".join(f"`{v}`" for v in names[:20])
            if len(names) > 20:
                shown += f" and {len(names) - 20} more"
            lines.append(f"| `{cell(name)}` | {len(names)} | {shown} |")
        lines.append("")
    if result.get("dropped"):
        lines += ["## Dropped from the model's answers", ""]
        for item in result["dropped"]:
            lines.append(f"- {cell(item.get('acceptance'))}: "
                         f"{cell(item.get('note'))}")
        lines.append("")
    if result.get("skipped_datasets"):
        lines += ["## Skipped datasets", ""]
        for item in result["skipped_datasets"]:
            lines.append(f"- `{cell(item.get('dataset'))}`: "
                         f"{cell(item.get('kind'))}")
        lines.append("")
    lines += [
        "## Boundary",
        "",
        "This pass reads completeness reports and schema text only. It "
        "has no dataset reader, so no data cell can enter a packet by "
        "construction. The packets carried names, labels, code=label "
        "pairs, distinct counts and digit-width descriptors only, and "
        "never an observed minimum, maximum, mean or median.",
        "",
    ]
    md_path = metadata_dir / SIDECAR_MD
    _write_atomic(md_path, "\n".join(lines))
    return {"json": json_path, "md": md_path}
