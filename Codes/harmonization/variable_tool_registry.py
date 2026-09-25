"""Registry and dispatcher for the fourteen variable-domain capabilities.

One stable model-facing tool dispatches to a small trusted registry.  The
compiled GLD variable contract names only the capabilities relevant to its
variable.  Handlers read the local assembled frame, return aggregate receipts,
and never mutate or expose respondent rows.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from typing import Any, Callable

from variable_checks import classifications, demography, education
from variable_checks import geography, household, labor, migration, survey


HERE = Path(__file__).resolve().parent
PLAN_SCHEMA_PATH = HERE / "schemas" / "variable-tool-plan.schema.json"
RECEIPT_SCHEMA_PATH = HERE / "schemas" / "variable-tool-receipt.schema.json"
PLAN_VERSION = 1
RECEIPT_VERSION = 1


def _string() -> dict[str, Any]:
    return {"type": "string", "minLength": 1}


def _strings() -> dict[str, Any]:
    return {"type": "array", "items": _string(), "uniqueItems": True}


def _codes() -> dict[str, Any]:
    return {"type": "array", "items": {"type": ["string", "number"]}}


def _universe() -> dict[str, Any]:
    return {"type": "object", "additionalProperties": False,
            "required": ["column", "values"],
            "properties": {"column": _string(), "values": _codes()}}


def _mapping() -> dict[str, Any]:
    return {"type": "array", "items": {"type": "object",
            "additionalProperties": False, "required": ["raw", "target"],
            "properties": {"raw": {"type": ["string", "number"]},
                           "target": {"type": ["string", "number", "null"]}}}}


def _schema(required: list[str], properties: dict[str, Any]) -> dict[str, Any]:
    return {"type": "object", "additionalProperties": False,
            "required": required, "properties": properties}


@dataclass(frozen=True)
class Capability:
    id: str
    version: int
    description: str
    variables: frozenset[str]
    input_schema: dict[str, Any]
    handler: Callable[[Any, dict[str, Any]], dict[str, Any]]


_DIFFICULTY = frozenset(("comm_dsablty", "conc_dsord", "eye_dsablty",
                         "hear_dsablty", "slfcre_dsablty", "walk_dsablty"))
_EDUCATION = frozenset(("educat_orig", "educat_isced", "educat7", "educat5",
                        "educat4", "educy"))
_FORCE = frozenset(("icls_v", "minlaborage", "lstatus", "lstatus_year",
                    "potential_lf", "potential_lf_year", "underemployment",
                    "underemployment_year", "nlfreason", "nlfreason_year"))
_ARRANGEMENT = frozenset(("empstat", "empstat_2", "empstat_year",
                          "empstat_2_year", "ocusec", "ocusec_2",
                          "ocusec_year", "ocusec_2_year"))
_WAGES = frozenset((
    "wage_no_compen", "wage_no_compen_2", "wage_no_compen_year",
    "wage_no_compen_2_year", "unitwage", "unitwage_2", "unitwage_year",
    "unitwage_2_year", "wage_total", "wage_total_2", "wage_total_year",
    "wage_total_2_year", "t_wage_nocompen_others",
    "t_wage_nocompen_others_year", "t_wage_nocompen_total",
    "t_wage_nocompen_total_year", "t_wage_others", "t_wage_others_year",
    "t_wage_total", "t_wage_total_year", "laborincome", "linc_nc"))
_WORK_TIME = frozenset(("whours", "whours_2", "whours_year", "whours_2_year",
                        "wmonths", "wmonths_2", "wmonths_year", "wmonths_2_year",
                        "t_hours_annual", "t_hours_others", "t_hours_others_year",
                        "t_hours_total", "t_hours_total_year"))
_ISIC = frozenset(("isic_version", "industry_orig", "industry_orig_2",
                   "industry_orig_year", "industry_orig_2_year",
                   "industrycat_isic", "industrycat_isic_2",
                   "industrycat_isic_year", "industrycat_isic_2_year",
                   "industrycat10", "industrycat10_2", "industrycat10_year",
                   "industrycat10_2_year", "industrycat4", "industrycat4_2",
                   "industrycat4_year", "industrycat4_2_year"))
_ISCO = frozenset(("isco_version", "occup_orig", "occup_orig_2",
                   "occup_orig_year", "occup_orig_2_year", "occup_isco",
                   "occup_isco_2", "occup_isco_year", "occup_isco_2_year",
                   "occup", "occup_2", "occup_year", "occup_2_year",
                   "occup_skill", "occup_skill_2", "occup_skill_year",
                   "occup_skill_2_year"))
_IDENTIFIERS = frozenset(("hhid", "pid", "psu", "ssu", "panel", "wave",
                          "visit_no", "int_month", "int_year"))
_GEOGRAPHY = frozenset(("subnatid1", "subnatid2", "subnatid3",
                        "subnatid1_prev", "subnatid2_prev", "subnatid3_prev",
                        "subnatidsurvey", "gaul_adm1_code", "gaul_adm2_code",
                        "gaul_adm3_code"))
_MIGRATION = frozenset(("migrated_binary", "migrated_from_cat",
                        "migrated_from_code", "migrated_from_country",
                        "migrated_from_urban", "migrated_mod_age",
                        "migrated_reason", "migrated_ref_time", "migrated_years"))


CAPABILITIES = (
    Capability("demography.age", 1,
               "Check exact, date-derived, or band-derived age.",
               frozenset(("age",)),
               _schema(["mode", "output"], {
                   "mode": {"enum": ["exact", "dates", "bands"]},
                   "output": _string(), "source": _string(),
                   "placeholders": _codes(), "birth_year": _string(),
                   "birth_month": _string(), "birth_day": _string(),
                   "interview_year": _string(), "interview_month": _string(),
                   "interview_day": _string(),
                   "bands": {"type": "array", "items": {"type": "object",
                       "additionalProperties": False,
                       "required": ["code", "lower", "upper"],
                       "properties": {"code": {"type": ["string", "number"]},
                                      "lower": {"type": ["number", "null"]},
                                      "upper": {"type": ["number", "null"]}}}}}),
               demography.age),
    Capability("demography.functional_difficulty", 1,
               "Check one functional-difficulty domain and four-level scale.",
               _DIFFICULTY,
               _schema(["domain", "source", "output", "mapping"], {
                   "domain": {"enum": ["communicating", "concentrating", "seeing",
                                       "hearing", "self_care", "walking"]},
                   "source": _string(), "output": _string(), "mapping": _mapping()}),
               demography.functional_difficulty),
    Capability("household.relationship", 1,
               "Check relationship mapping, head replacement, and roster size.",
               frozenset(("relationharm", "relationcs", "hsize")),
               _schema(["hhid", "relationharm"], {
                   "hhid": _string(), "relationharm": _string(),
                   "relationcs": _string(), "age": _string(), "male": _string(),
                   "hsize": _string(), "head_code": {"type": ["number", "string"]},
                   "male_code": {"type": ["number", "string"]},
                   "raw_head_codes": _codes(), "raw_spouse_codes": _codes()}),
               household.relationship),
    Capability("education.attainment", 1,
               "Check the education ladder, canonical collapses, and completed years.",
               _EDUCATION,
               _schema([], {"educat7": _string(), "educat5": _string(),
                            "educat4": _string(), "educy": _string(),
                            "age": _string(), "module_age": {"type": "number"}}),
               education.attainment),
    Capability("labor.force_state", 1,
               "Check ordered ICLS labor-force classification and dependents.",
               _FORCE,
               _schema(["output", "employment_blocks"], {
                   "output": _string(), "universe": _universe(),
                   "age": _string(), "minimum_age": {"type": "number"},
                   "employment_blocks": {"type": "array", "minItems": 1,
                       "items": {"type": "object", "additionalProperties": False,
                                 "required": ["column", "values"],
                                 "properties": {"column": _string(), "values": _codes()}}},
                   "search": _universe(), "available": _universe(),
                   "future_starter": _universe(), "official": _string(),
                   "official_mapping": _mapping(),
                   "disagreement_limit": {"type": "integer", "minimum": 0}}),
               labor.force_state),
    Capability("labor.employment_arrangement", 1,
               "Check status-in-employment or enterprise-sector source policy.",
               _ARRANGEMENT,
               _schema(["family", "source", "output", "mapping"], {
                   "family": {"enum": ["empstat", "ocusec"]},
                   "source": _string(), "output": _string(), "mapping": _mapping(),
                   "universe": _universe(),
                   "corrections": {"type": "array", "items": {"type": "object",
                       "additionalProperties": False,
                       "required": ["column", "values", "target"],
                       "properties": {"column": _string(), "values": _codes(),
                                      "target": {"type": ["number", "string"]}}}}}),
               labor.employment_arrangement),
    Capability("labor.wage_ledger", 1,
               "Check wage precedence, brackets, donor tiers, units, and totals.",
               _WAGES,
               _schema(["output"], {
                   "output": _string(), "universe": _universe(),
                   "exact_source": _string(), "bracket_source": _string(),
                   "unit": _string(), "weight": _string(),
                   "allow_zero_lower": {"type": "boolean"},
                   "minimum_donors": {"type": "integer", "minimum": 1},
                   "donor_statistic": {"enum": ["mean", "median"]},
                   "donor_tiers": {"type": "array", "items": _strings()},
                   "tolerance": {"type": "number", "minimum": 0},
                   "brackets": {"type": "array", "items": {"type": "object",
                       "additionalProperties": False,
                       "required": ["code", "lower", "upper"],
                       "properties": {"code": {"type": ["string", "number"]},
                                      "lower": {"type": ["number", "null"]},
                                      "upper": {"type": ["number", "null"]}}}},
                   "components": {"type": "array", "items": {"type": "object",
                       "additionalProperties": False, "required": ["column", "factor"],
                       "properties": {"column": _string(), "factor": {"type": "number"}}}}}),
               labor.wage_ledger),
    Capability("labor.work_time", 1,
               "Check work-time precedence, components, units, and exposure.",
               _WORK_TIME,
               _schema(["output"], {"output": _string(), "universe": _universe(),
                   "direct_source": _string(), "period": {"enum": ["week", "month", "year"]},
                   "tolerance": {"type": "number", "minimum": 0},
                   "components": {"type": "array", "items": {"type": "object",
                       "additionalProperties": False, "required": ["column", "factor"],
                       "properties": {"column": _string(), "factor": {"type": "number"}}}}}),
               labor.work_time),
    Capability("classification.isic", 2,
               "Profile ISIC formats against every official revision, then check the documented format or crosswalk.",
               _ISIC,
               _schema(["revision", "output"], {
                   "revision": {"enum": ["isic_2", "isic_3", "isic_3.1", "isic_4"]},
                   "source": _string(), "output": _string(),
                   "linked_outputs": _strings(),
                   "crosswalk": {**_mapping(), "description":
                       "Small documented raw-to-ISIC mapping. It overrides selected_format."},
                   "crosswalk_column": {**_string(), "description":
                       "ISIC target column already materialized from an approved crosswalk. It overrides selected_format."},
                   "selected_format": {"enum": ["raw", "left_pad_4",
                       "right_pad_4", "truncate_4",
                       "left_pad_4_first2_00",
                       "right_pad_4_first2_00"], "description":
                       "Documented automatic interpretation, used only when no crosswalk exists."},
                   "source_width": {"type": "integer", "minimum": 1,
                                    "maximum": 12, "description":
                       "True documented source-code depth, not its observed storage width."},
                   "universe": _universe(), "broad_source": _string(),
                   "broad_mapping": _mapping()}),
               classifications.isic),
    Capability("classification.isco", 2,
               "Profile ISCO formats against every official revision, then check true source depth or a documented crosswalk.",
               _ISCO,
               _schema(["revision", "output"], {
                   "revision": {"enum": ["isco_1968", "isco_1988", "isco_2008"]},
                   "source": _string(), "output": _string(),
                   "linked_outputs": _strings(),
                   "crosswalk": {**_mapping(), "description":
                       "Small documented raw-to-ISCO mapping. It overrides selected_format."},
                   "crosswalk_column": {**_string(), "description":
                       "ISCO target column already materialized from an approved crosswalk. It overrides selected_format."},
                   "selected_format": {"enum": ["raw", "left_pad_4",
                       "right_pad_4", "truncate_4",
                       "left_pad_4_first2_00",
                       "right_pad_4_first2_00"], "description":
                       "Documented automatic interpretation, used only when no crosswalk exists."},
                   "source_width": {"type": "integer", "minimum": 1,
                                    "maximum": 12, "description":
                       "True documented source-code depth, not its observed storage width."},
                   "universe": _universe(), "broad_source": _string(),
                   "broad_mapping": _mapping()}),
               classifications.isco),
    Capability("survey.weight_basis", 1,
               "Compare survey-weight candidates, coverage, and time basis.",
               frozenset(("weight", "weight_m", "weight_q")),
               _schema(["candidates", "selected"], {"candidates": _strings(),
                   "selected": _string(), "universe": _universe(), "period": _string(),
                   "period_ratio_limit": {"type": "number", "exclusiveMinimum": 1},
                   "normalization_source": _string(),
                   "proposed_divisor": {"type": "number", "exclusiveMinimum": 0},
                   "benchmark_population": {"type": "number", "exclusiveMinimum": 0},
                   "benchmark_tolerance": {"type": "number", "minimum": 0}}),
               survey.weight_basis),
    Capability("survey.identifier_panel", 1,
               "Check identifier construction and cross-section/person-period keys.",
               _IDENTIFIERS,
               _schema(["id"], {"id": _string(), "wave": _string(),
                   "components": {"type": "array", "items": {"type": "object",
                       "additionalProperties": False, "required": ["column", "width"],
                       "properties": {"column": _string(),
                                      "width": {"type": "integer", "minimum": 1}}}}}),
               survey.identifier_panel),
    Capability("geography.hierarchy", 1,
               "Check source hierarchy, code widths, representativeness, and GAUL support.",
               _GEOGRAPHY,
               _schema(["levels"], {"levels": _strings(), "hhid": _string(),
                   "wave": _string(), "subnatidsurvey": _string(), "gaul": _strings(),
                   "globally_unique_levels": _strings(),
                   "widths": {"type": "object", "additionalProperties": {
                       "type": "integer", "minimum": 1}}}),
               geography.hierarchy),
    Capability("migration.usual_residence", 1,
               "Check migration event, timing, age universe, and follow-up coherence.",
               _MIGRATION,
               _schema(["migrated"], {"migrated": _string(), "years": _string(),
                   "age": _string(), "module_age": {"type": "number", "minimum": 0},
                   "reference_years": {"type": "number", "minimum": 0},
                   "yes_code": {"type": ["number", "string"]},
                   "no_code": {"type": ["number", "string"]},
                   "followups": _strings()}),
               migration.usual_residence),
)

REGISTRY = {capability.id: capability for capability in CAPABILITIES}
if len(REGISTRY) != 14:  # import-time invariant, covered by tests
    raise RuntimeError("the variable-tool registry must contain fourteen capabilities")


def registry_manifest() -> str:
    payload = [{"id": row.id, "version": row.version,
                "description": row.description,
                "variables": sorted(row.variables),
                "input_schema": row.input_schema}
               for row in CAPABILITIES]
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compile_plan(variable: str, declared: Any = None) -> dict[str, Any]:
    """Compile the capabilities available to one GLD variable."""
    rows: dict[str, dict[str, Any]] = {}
    for capability in CAPABILITIES:
        if variable in capability.variables:
            rows[capability.id] = {
                "id": capability.id, "version": capability.version,
                "requirement": "available", "config": {},
                "selected_by": "variable_family"}
    if declared is not None:
        if not isinstance(declared, list):
            raise ValueError("binding.checks must be a list")
        for item in declared:
            if not isinstance(item, dict):
                raise ValueError("each binding check must be an object")
            unknown = set(item) - {"id", "requirement", "config"}
            if unknown:
                raise ValueError("binding check carries unknown fields: "
                                 + ", ".join(sorted(unknown)))
            check_id = str(item.get("id") or "")
            capability = REGISTRY.get(check_id)
            if capability is None:
                raise ValueError(f"binding check names unknown capability {check_id}")
            requirement = item.get("requirement", "available")
            if requirement not in ("available", "required"):
                raise ValueError("binding check requirement must be available or required")
            config = item.get("config") or {}
            if not isinstance(config, dict):
                raise ValueError("binding check config must be an object")
            rows[check_id] = {"id": check_id, "version": capability.version,
                              "requirement": requirement,
                              "config": config,
                              "selected_by": "knowledge_page"}
    plan = {"plan_version": PLAN_VERSION, "variable": variable,
            "registry_manifest": registry_manifest(),
            "capabilities": sorted(rows.values(), key=lambda row: row["id"])}
    validate_plan(plan)
    return plan


def _load_schema(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def validate_plan(plan: dict[str, Any]) -> None:
    import jsonschema  # noqa: PLC0415
    jsonschema.validate(plan, _load_schema(PLAN_SCHEMA_PATH))
    if plan["registry_manifest"] != registry_manifest():
        raise ValueError("the variable-tool plan uses a stale registry manifest")
    seen = set()
    for row in plan["capabilities"]:
        capability = REGISTRY.get(row["id"])
        if capability is None:
            raise ValueError(f"the variable-tool plan names unknown capability {row['id']}")
        if row["id"] in seen:
            raise ValueError(f"the variable-tool plan repeats capability {row['id']}")
        seen.add(row["id"])
        if row["version"] != capability.version:
            raise ValueError(f"the variable-tool plan has stale version for {row['id']}")
        partial_schema = dict(capability.input_schema)
        partial_schema["required"] = []
        try:
            jsonschema.validate(row["config"], partial_schema)
        except jsonschema.ValidationError as exc:
            where = ".".join(str(part) for part in exc.absolute_path) or "config"
            raise ValueError(f"the variable-tool plan has invalid config for "
                             f"{row['id']} at {where}: {exc.message}") from exc


def tool_schema(plan: dict[str, Any]) -> dict[str, Any]:
    validate_plan(plan)
    choices = []
    for row in plan["capabilities"]:
        capability = REGISTRY[row["id"]]
        arguments_schema = copy_schema(capability.input_schema)
        arguments_schema["required"] = [
            name for name in arguments_schema.get("required", [])
            if name not in row["config"]]
        choices.append({
            "type": "object", "additionalProperties": False,
            "required": ["check", "arguments"],
            "properties": {
                "check": {"const": row["id"]},
                "arguments": arguments_schema,
            },
        })
    if not choices:
        raise ValueError("the variable-tool plan enables no capabilities")
    return {"name": "run_variable_check",
            "description": ("Run one deterministic domain check enabled by the "
                            "current GLD variable contract. It reads the local "
                            "assembled frame and returns aggregates only."),
            "input_schema": {"oneOf": choices}}


def copy_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Return a JSON-safe deep copy without sharing registry structures."""
    return json.loads(json.dumps(schema))


def run(check_id: str, arguments: dict[str, Any], context: dict[str, Any],
        plan: dict[str, Any]) -> dict[str, Any]:
    """Validate and execute one enabled capability, returning its receipt."""
    validate_plan(plan)
    if not isinstance(arguments, dict):
        raise ValueError("variable-tool arguments must be one object")
    if str(context.get("variable") or "") != plan["variable"]:
        raise ValueError("the variable-tool plan belongs to a different variable")
    enabled = {row["id"] for row in plan["capabilities"]}
    if check_id not in enabled:
        raise ValueError(f"capability {check_id!r} is not enabled for this variable")
    capability = REGISTRY[check_id]
    row = next(item for item in plan["capabilities"] if item["id"] == check_id)
    effective_arguments = {**arguments, **row["config"]}
    import jsonschema  # noqa: PLC0415
    try:
        jsonschema.validate(effective_arguments, capability.input_schema)
    except jsonschema.ValidationError as exc:
        where = ".".join(str(part) for part in exc.absolute_path) or "arguments"
        raise ValueError(f"{check_id} arguments are invalid at {where}: {exc.message}") from exc
    handler_arguments = copy_schema(effective_arguments)
    handler_arguments["_target_variable"] = str(context["variable"])
    measured = capability.handler(context["frame"], handler_arguments)
    receipt = {
        "schema_version": RECEIPT_VERSION,
        "capability": capability.id,
        "capability_version": capability.version,
        "variable": str(context["variable"]),
        "status": measured["status"],
        "summary": measured["summary"],
        "counts": measured["counts"],
        "flags": measured["flags"],
        "arguments_sha256": hashlib.sha256(json.dumps(
            effective_arguments, sort_keys=True, separators=(",", ":"), default=str,
            ensure_ascii=False).encode("utf-8")).hexdigest(),
        "input_fingerprint": str(context["input_fingerprint"]),
        "block_sha256": context.get("block_sha256"),
        "registry_manifest": registry_manifest(),
        "reference_hashes": measured.get("reference_hashes") or {},
    }
    jsonschema.validate(receipt, _load_schema(RECEIPT_SCHEMA_PATH))
    return receipt
