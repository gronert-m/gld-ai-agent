"""Build trusted, revisioned inputs for a harmonization section session.

The builder sits before every model call.  It accepts only the canonical
dataset verified by :func:`plan_choices.confirmed_dataset_confirmation`, proves
that the successful assembly run belongs to the current assembly plan,
profiles that dataset once, and writes model-facing JSON with relative
references only.

CHANGED (2026-10-18, dataset record): the file decides. The builder no longer
reads the saved path of plan.json, and the saved path of the assembly run is
no longer a stop. The checks of a path inside the survey compare file identity
(plan_choices.same_place and part_below). Owner, 2026-10-17: "The record
should just be automatically created from there."

CHANGED (2026-10-20, saved profile): the profile of the assembled dataset is
kept by its SHA-256 in ``<Work>/harmonization/profile-cache/<sha256>.json``.
A later build of the same file, after ``--fresh`` too, uses it and does not
read the dataset again. A new hash makes a new profile. Owner, 2026-10-20:
"Yes! no need to redo it...".

No model or network call happens here.  Rejected inputs leave the current
pointer untouched.  A successful build is immutable and content addressed
under::

    <Work>/harmonization/payloads/<revision>/
        shared-section.json
        categorical-profiles.json
        reviewed-labels.json
        tasks/<variable>.json
        manifest.json

The current pointer is replaced only after the complete revision validates
and lands on disk.

CHANGED (2026-09-30, GEO section run): each section has its own current
pointer. The LAB section keeps ``payloads/current.json``. Another section
uses ``payloads/current-<SECTION>.json``. A GEO build therefore does not
replace the LAB pointer of the lstatus run.
"""
from __future__ import annotations

import contextlib
import copy
import hashlib
import json
import math
import os
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from typing import Any, Mapping, Sequence, TypedDict

from jsonschema import Draft7Validator

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
REPO = HERE.parents[1]
for _folder in (
    HERE,
    CODES / "readiness",
    CODES / "varprofile",
    CODES / "assembly",
    CODES / "questionnaire_index",
):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import file_retry  # noqa: E402
import plan_choices  # noqa: E402
import proposal_transport  # noqa: E402
import schema_catalog  # noqa: E402
import column_lineage  # noqa: E402
import label_overlay  # noqa: E402
import reviewed_labels  # noqa: E402
import workbook_metadata  # noqa: E402

SCHEMA_VERSION = "1.0"
PROFILE_SCHEMA_VERSION = "1.2"
SHARED_SCHEMA_VERSION = "1.4"
TASK_SCHEMA_VERSION = "1.4"
PAYLOAD_FOLDER = "payloads"
SHARED_NAME = "shared-section.json"
CATEGORIES_NAME = "categorical-profiles.json"
REVIEWED_LABELS_NAME = "reviewed-labels.json"
MANIFEST_NAME = "manifest.json"
CURRENT_NAME = "current.json"
# The section whose pointer keeps the name CURRENT_NAME.
POINTER_SECTION = "LAB"

SCHEMAS = HERE / "payload_schemas"
_SCHEMA_FILES = {
    "shared": SCHEMAS / "shared_section_payload.schema.json",
    "categories": SCHEMAS / "categorical_profiles.schema.json",
    "reviewed": CODES / "varprofile" / "schemas" / "reviewed-labels.schema.json",
    "task": SCHEMAS / "variable_task_payload.schema.json",
    "manifest": SCHEMAS / "payload_manifest.schema.json",
}

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_SECTION = re.compile(r"^[A-Z][A-Z0-9_]*$")
_WINDOWS_ABSOLUTE = re.compile(r"^[A-Za-z]:[\\/]")
_PERIOD_WORDS = re.compile(
    r"(?:^|[^a-z])(period|month|quarter|round|wave|visit|panel|time)(?:$|[^a-z])"
)
CATEGORY_ENUMERATION_MAX = 40
_DIGIT_CODE = re.compile(r"^[+-]?\d+(?:\.0+)?$")
QUESTIONNAIRE_CAPTURES = (
    "question_wording",
    "response_options",
    "source_column_bindings",
    "universe",
    "routing",
    "reference_period",
    "document_page_evidence",
)


class PayloadBuildError(ValueError):
    """A trusted payload cannot be built from the current survey state.

    CHANGED (2026-10-01, B4a item 3): ``cause`` names why a saved payload
    no longer loads, and ``detail`` adds the names (for example the new
    questionnaire files). resume_scan.CAUSES gives the text of each cause.
    A refusal with no cause is "other". Owner (the investigation fix 3,
    approved with "yes approve"): "the run names the agent and the cause
    before any paid find". Every existing raise stays valid.
    """

    def __init__(self, message: str = "", *, cause: str | None = None,
                 detail: str | None = None) -> None:
        super().__init__(message)
        self.cause = cause
        self.detail = detail


def current_name(section: str) -> str:
    """The file name of the current pointer of one section.

    LAB keeps ``current.json``. Another section gets
    ``current-<SECTION>.json``. A code that the section rule refuses raises,
    so the name is always one safe file name.
    """
    code = str(section).upper()
    if not _SECTION.fullmatch(code):
        raise PayloadBuildError("The section code is invalid.")
    return CURRENT_NAME if code == POINTER_SECTION else f"current-{code}.json"


class InputRevision(TypedDict):
    assembly_manifest: dict[str, Any]
    assembled_dataset: dict[str, Any]


@dataclass(frozen=True)
class PayloadBuild:
    """Paths and trusted identities of one complete payload revision."""

    revision: str
    root: Path
    shared_path: Path
    categorical_profiles_path: Path
    reviewed_labels_path: Path
    task_paths: dict[str, Path]
    input_revision: InputRevision
    available_columns: tuple[str, ...]
    # The same confirmed dataset that was verified while this payload was
    # built or loaded.  Keeping the path here lets the immediately following
    # local execution reuse that verification instead of hashing a large
    # assembled file again.
    dataset_path: Path | None = None
    dataset_stat: plan_choices.FileStatSignature | None = None
    # CHANGED (2026-10-20, saved profile): how a build got the profile of
    # the dataset: "read" (a full read) or "saved" (the saved profile).
    # None for a payload that was loaded and not built. It is not a part
    # of the identity of the payload, so it does not count in a compare.
    profile: str | None = field(default=None, compare=False)


@dataclass(frozen=True)
class _AssemblyInputs:
    survey: Path
    prep: Path
    dataset: Path
    plan_path: Path
    plan: dict[str, Any]
    input_revision: InputRevision
    dataset_stat: plan_choices.FileStatSignature


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json_bytes(value: Any) -> bytes:
    """Stable, readable bytes; these exact bytes receive the artifact hash."""
    return (json.dumps(value, ensure_ascii=False, allow_nan=False,
                       sort_keys=True, indent=2) + "\n").encode("utf-8")


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, allow_nan=False,
                      sort_keys=True, separators=(",", ":")).encode("utf-8")


def _load_json_bytes(path: Path) -> tuple[dict[str, Any], bytes]:
    try:
        raw = path.read_bytes()
        value = json.loads(raw.decode("utf-8"))
    except FileNotFoundError:
        raise PayloadBuildError(f"Required file is missing: {path.name}") from None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise PayloadBuildError(
            f"Required JSON cannot be read: {path.name} ({type(error).__name__})"
        ) from None
    if not isinstance(value, dict):
        raise PayloadBuildError(f"Required JSON is not an object: {path.name}")
    return value, raw


def _schema(name: str) -> dict[str, Any]:
    value, _ = _load_json_bytes(_SCHEMA_FILES[name])
    Draft7Validator.check_schema(value)
    return value


def _validate(name: str, value: Mapping[str, Any]) -> None:
    errors = sorted(Draft7Validator(_schema(name)).iter_errors(value),
                    key=lambda error: tuple(str(part) for part in error.path))
    if errors:
        first = errors[0]
        location = "/".join(str(part) for part in first.absolute_path) or "<root>"
        raise PayloadBuildError(
            f"The {name} payload failed local validation at {location}: "
            f"{first.validator}."
        )


def _validate_saved(name: str, value: Mapping[str, Any]) -> None:
    """The schema check of a saved payload artifact, with the cause
    "format" (Added 2026-10-01, B4a item 3): a saved file that no longer
    passes its schema was written by an earlier payload format."""
    try:
        _validate(name, value)
    except PayloadBuildError as error:
        raise PayloadBuildError(str(error), cause="format") from None


def _relative_ref(path: Path, root: Path) -> str:
    """A POSIX reference confined to ``root``; never an absolute path.

    CHANGED (2026-10-18, dataset record): the resolved file is inside the
    resolved root by file identity or the plain text of the paths
    (plan_choices.part_below), so another form of the same folder passes."""
    try:
        relative = plan_choices.part_below(path.resolve(strict=True),
                                           root.resolve(strict=True))
    except OSError:
        relative = None
    if relative is None:
        raise PayloadBuildError(
            f"A payload source is outside the survey folder: {path.name}"
        )
    ref = relative.as_posix()
    if not ref or ref.startswith("/") or _WINDOWS_ABSOLUTE.match(ref):
        raise PayloadBuildError(f"A relative payload reference could not be made: {path.name}")
    return ref


def _safe_name(value: Any) -> str:
    """A dataset name from a plan, with any host-specific parent removed."""
    text = str(value or "").replace("\\", "/")
    return PurePosixPath(text).name


def _fingerprint(path: Path) -> tuple[int, str]:
    try:
        return plan_choices.fingerprint(path)
    except OSError:
        raise PayloadBuildError(f"A payload source changed or disappeared: {path.name}") from None


def _stat_signature(path: Path) -> plan_choices.FileStatSignature:
    """Cheaply detect an in-progress file replacement after its one full hash."""
    try:
        return plan_choices.dataset_stat_signature(path)
    except OSError:
        raise PayloadBuildError(
            f"A payload source changed or disappeared: {path.name}"
        ) from None


def _verified_dataset_stat(
    dataset: Path,
    *,
    expected_stat: plan_choices.FileStatSignature,
    expected_bytes: int,
    expected_sha256: str,
    changed_message: str,
) -> plan_choices.FileStatSignature:
    """Refresh harmless metadata drift and reject changed dataset bytes."""
    try:
        return plan_choices.verified_dataset_signature(
            dataset,
            expected_bytes=expected_bytes,
            expected_sha256=expected_sha256,
            expected_signature=expected_stat,
        )
    except (plan_choices.DatasetChangedDuringRead,
            plan_choices.DatasetContentChanged):
        raise PayloadBuildError(changed_message) from None
    except OSError:
        raise PayloadBuildError(
            f"A payload source changed or disappeared: {dataset.name}"
        ) from None


def _assembly_inputs(
    survey_dir: Path | str,
    confirmation: plan_choices.DatasetConfirmation | None = None,
) -> _AssemblyInputs:
    """Read and bind the confirmed dataset to the successful assembly plan."""
    import assembly  # noqa: PLC0415
    import prep_paths  # noqa: PLC0415

    survey = Path(survey_dir).resolve()
    if not survey.is_dir():
        raise PayloadBuildError(f"The survey folder does not exist: {survey}")

    # Discover the durable Work folder once, then validate every path before
    # reading the confirmed dataset. In particular, do not let
    # confirmed_dataset() fingerprint a file reached through a symlinked prep
    # tree before this trust boundary has been checked.
    harmonization_root = _harmonization_output_root(survey)
    # CHANGED (2026-10-18, dataset record): the file decides. The builder
    # read plan.json here, checked its saved path as a trusted input and
    # stopped when the in-process token differed from that record. On the
    # work laptop that check stopped a run with "A trusted payload input is
    # outside the survey folder: assembled.dta" while the file was in its
    # place. Now the canonical file below is the one input. The record of
    # plan.json follows the file (plan_choices.save_current_dataset).
    prep_lexical = harmonization_root.parent / prep_paths.PREP_DIRNAME
    assembly_lexical = prep_lexical / prep_paths.ASSEMBLY_FOLDER
    expected_lexical = assembly_lexical / "assembled.dta"
    expected_dataset = _assert_trusted_input_file(
        expected_lexical, survey, direct_parent=assembly_lexical,
        missing=plan_choices.MISSING_DATASET.format(path=expected_lexical),
    )
    try:
        if confirmation is None:
            confirmation = plan_choices.confirmed_dataset_confirmation(survey)
        elif not isinstance(confirmation, plan_choices.DatasetConfirmation):
            raise PayloadBuildError(
                "The in-process dataset confirmation token is invalid."
            )
        dataset = confirmation.path.resolve(strict=True)
        confirmed_entry = confirmation.record()
    except plan_choices.DatasetError as error:
        raise PayloadBuildError(str(error)) from None
    except OSError:
        raise PayloadBuildError(
            "The confirmed dataset changed or disappeared after confirmation."
        ) from None
    dataset_stat = _verified_dataset_stat(
        dataset,
        expected_stat=confirmation.stat_signature,
        expected_bytes=confirmation.bytes,
        expected_sha256=confirmation.sha256,
        changed_message="The confirmed dataset changed after it was verified.",
    )
    if not plan_choices.same_place(dataset, expected_dataset):
        raise PayloadBuildError(
            "The confirmed dataset is not the assembled.dta produced by harmonization-prep."
        )

    prep = prep_lexical.resolve(strict=True)
    plan_path = _assert_trusted_input_file(
        prep_lexical / "assembly-plan.json", survey, direct_parent=prep_lexical
    )
    plan, plan_raw = _load_json_bytes(plan_path)
    if plan.get("status") != "assembled":
        raise PayloadBuildError("assembly-plan.json is not in assembled status.")
    # CHANGED (2026-10-30, datasets left out with no join): a plan that
    # leaves datasets out with no join builds a payload. Since 2026-10-29
    # Stata saves assembled.dta without them, and the start of the run
    # names them (run_start.check). The builder refused every plan with
    # no_join or incomplete before. A no_join entry that is not such a
    # dataset, and an incomplete with no such dataset, still refuse.
    try:
        assembly.no_join_names(plan)
    except ValueError:
        raise PayloadBuildError(
            "assembly-plan.json still records an incomplete assembly."
        ) from None

    stata = plan.get("stata") if isinstance(plan.get("stata"), dict) else {}
    final_run = stata.get("final_run") if isinstance(stata.get("final_run"), dict) else {}
    if stata.get("status") != "saved" or final_run.get("ok") is not True \
            or final_run.get("saves") is not True:
        raise PayloadBuildError("assembly-plan.json has no successful final saved run.")
    expected_plan_fingerprint = assembly.plan_fingerprint(plan)
    if final_run.get("plan_fingerprint") != expected_plan_fingerprint:
        raise PayloadBuildError(
            "The saved assembly was produced from a different assembly plan."
        )

    # CHANGED (2026-10-18, dataset record): the saved path of the final
    # assembly run ("saved") is a record of prep, and the builder never reads
    # it. A prep run on another laptop, or in another form of the survey
    # folder, writes other text, so a check of that text stopped good runs.
    # The plan fingerprint above still binds the final run to this plan, and
    # the canonical file is the one input.

    dataset_size = int(confirmed_entry["bytes"])
    dataset_sha = str(confirmed_entry["sha256"])
    input_revision: InputRevision = {
        "assembly_manifest": {
            "ref": "harmonization-prep/assembly-plan.json",
            "sha256": _sha256(plan_raw),
        },
        "assembled_dataset": {
            "ref": "harmonization-prep/assembly/assembled.dta",
            "sha256": dataset_sha,
            "size": dataset_size,
        },
    }
    return _AssemblyInputs(
        survey, prep, dataset, plan_path, plan, input_revision,
        dataset_stat,
    )


def _verify_inputs_unchanged(
    inputs: _AssemblyInputs,
    reviewed_document: Mapping[str, Any] | None = None,
) -> plan_choices.FileStatSignature:
    plan_sha = _fingerprint(inputs.plan_path)[1]
    expected_plan = inputs.input_revision["assembly_manifest"]["sha256"]
    if plan_sha != expected_plan:
        raise PayloadBuildError("assembly-plan.json changed while the payload was built.")
    dataset_record = inputs.input_revision["assembled_dataset"]
    current_dataset_stat = _verified_dataset_stat(
        inputs.dataset,
        expected_stat=inputs.dataset_stat,
        expected_bytes=int(dataset_record["size"]),
        expected_sha256=str(dataset_record["sha256"]),
        changed_message="assembled.dta changed while the payload was built.",
    )
    if reviewed_document is not None \
            and reviewed_document.get("status") != "missing":
        try:
            workbook = reviewed_labels.source_workbook(
                inputs.survey, reviewed_document
            )
            current = reviewed_labels.build_artifact(
                inputs.survey, workbook_path=workbook
            )
        except Exception as error:
            raise PayloadBuildError(
                "The reviewed-label source changed or became unreadable while "
                f"the payload was built ({type(error).__name__})."
            ) from None
        if current != dict(reviewed_document):
            raise PayloadBuildError(
                "The reviewed-label source changed while the payload was built."
            )
    return current_dataset_stat


def _level_for_master(plan: Mapping[str, Any]) -> str:
    level = str(plan.get("master_level") or "").strip()
    if level:
        return level
    master = str(plan.get("master") or "")
    for record in plan.get("keys") or []:
        if isinstance(record, dict) and str(record.get("dataset") or "") == master:
            return str(record.get("grain") or record.get("level") or "").strip()
    return ""


def _row_unit(plan: Mapping[str, Any], row_key: Sequence[str]) -> str:
    level = _level_for_master(plan).casefold().replace("_", " ").replace("-", " ")
    shared_period = str(plan.get("shared_period_column") or "")
    has_period = bool(shared_period and shared_period in row_key)
    has_period = has_period or bool(_PERIOD_WORDS.search(level))
    if "person" in level or "individual" in level or "member" in level:
        return "person_period" if has_period else "person"
    if "household" in level or "dwelling" in level:
        return "household"
    if level == "survey":
        return "survey"
    raise PayloadBuildError(
        "The assembly plan does not establish a supported final row unit."
    )


# CHANGED (2026-10-01, B3, R4): the codes of a period key. Owner: "Yes" (show
# the codes of a period key to the agent). The prep file of the confirmed
# key, its status for a unique key and the prep role of a period part.
PREP_FINDINGS = "unique-id-findings.json"
PREP_UNIQUE_KEY = "unique_primary_key_found"
PREP_PERIOD_ROLE = "period"


def prep_master_records(survey: Path | str) -> list[Mapping[str, Any]] | None:
    """The master records (position "M") of the trusted prep file
    unique-id-findings.json, or None when the file is missing or unreadable.

    Added (2026-10-01, B3, R4). The read moved here from
    code_built.findings_masters, which now returns it, so the run keeps one
    trusted read: the file must be a regular file directly in the prep
    folder of the survey.

    CHANGED (2026-10-07, the later list, item d): a master record whose key
    the duplicate step fixed reads with the resolved key of the assembly
    plan (resolved_master). unique-id-findings.json keeps the best key with
    its duplicates, but the plan and the assembled dataset use the resolved
    key. So the key plan of hhid and pid (code_built.key_plan), the period
    keys of the payload and the keys of the checks all read the key of the
    assembled data."""
    try:
        import prep_paths  # noqa: PLC0415

        survey = Path(survey)
        prep = _harmonization_output_root(survey).parent / prep_paths.PREP_DIRNAME
        path = _assert_trusted_input_file(prep / PREP_FINDINGS, survey,
                                          direct_parent=prep)
        findings = json.loads(path.read_text(encoding="utf-8"))
    except (ImportError, OSError, ValueError, PayloadBuildError):
        return None
    datasets = findings.get("datasets") if isinstance(findings, Mapping) else None
    masters = [record for record in (datasets if isinstance(datasets, list) else [])
               if isinstance(record, Mapping) and record.get("position") == "M"]
    if all(record.get("status") == PREP_UNIQUE_KEY for record in masters):
        return masters
    try:
        plan_path = _assert_trusted_input_file(prep / PREP_PLAN, survey,
                                               direct_parent=prep)
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, PayloadBuildError):
        return masters
    return [resolved_master(record, plan) for record in masters]


# CHANGED (2026-10-07, the later list, item d): the assembly plan of prep,
# which holds the rules of the duplicate step and the resolved key.
PREP_PLAN = "assembly-plan.json"
# The mark of a master record that resolved_master changed.
RESOLVED_BY_DUPLICATE_STEP = "resolved_by_duplicate_step"


def resolved_master(record: Mapping[str, Any], plan: Any) -> Mapping[str, Any]:
    """The master record with the key that the duplicate step resolved, or
    the record as it is.

    Added (2026-10-07, the later list, item d). The duplicate step of prep
    accepts its rules only when no duplicate of the resolved key remains,
    and the assembly plan then uses the resolved key
    (Codes/assembly/key_agent.effective_record). unique-id-findings.json
    keeps the best key with its duplicates, so it says "not unique", and
    code built no hhid and pid. The record reads as a confirmed key when
    the plan names this dataset as its master, the master key of the plan
    is the resolved key of the plan entry of this dataset, and the entry
    left no duplicate. A column that the rules added to the key takes the
    role of its rule (the visit, period or interview column of add_to_key).
    A column with no role (dup_seq of add_sequence) gets none, so the key
    plan says why the key is not clear. Names only."""
    if record.get("status") == PREP_UNIQUE_KEY or not isinstance(plan, Mapping):
        return record
    dataset = record.get("dataset")
    entry = next((item for item in plan.get("duplicate_rules") or []
                  if isinstance(item, Mapping) and item.get("dataset") == dataset),
                 None)
    if entry is None:
        return record
    key = entry.get("resolved_key")
    if not isinstance(key, list) or not key \
            or not all(isinstance(name, str) and name for name in key) \
            or len(set(key)) != len(key):
        return record
    left = entry.get("duplicates_after")
    if plan.get("master") != dataset or list(plan.get("master_key") or []) != key \
            or (left is not None and left != 0):
        return record
    roles: dict[str, str] = {}
    for rule in entry.get("rules") or []:
        if not isinstance(rule, Mapping) or not isinstance(rule.get("role"), str):
            continue
        for column in rule.get("columns") or []:
            if isinstance(column, str):
                roles.setdefault(column, rule["role"])
    variables = [dict(item) for item in record.get("variables") or []
                 if isinstance(item, Mapping)]
    named = {item.get("variable") for item in variables}
    variables += [{"variable": column, "role": roles[column]}
                  for column in key if column not in named and column in roles]
    combinations = [{**dict(item), "selected": False}
                    for item in record.get("candidate_combinations") or []
                    if isinstance(item, Mapping)
                    and list(item.get("key") or []) != key]
    return {**record, "status": PREP_UNIQUE_KEY, "candidate_key": list(key),
            "candidate_combinations": combinations + [{"key": list(key),
                                                       "selected": True}],
            "variables": variables, RESOLVED_BY_DUPLICATE_STEP: True}


def period_key_columns(masters: Sequence[Mapping[str, Any]] | None,
                       row_key: Sequence[str]) -> list[str]:
    """The columns of the row key whose prep role is period, in row-key
    order, or [].

    Added (2026-10-01, B3, R4). A period role counts only with exactly one
    master record whose status is a confirmed unique key, as the key plan
    reads it. Names only."""
    if not masters or len(masters) != 1:
        return []
    record = masters[0]
    if record.get("status") != PREP_UNIQUE_KEY:
        return []
    roles: dict[str, str] = {}
    for item in record.get("variables") or []:
        if isinstance(item, Mapping) and isinstance(item.get("variable"), str):
            roles.setdefault(item["variable"], str(item.get("role") or "").strip())
    return [str(name) for name in row_key if roles.get(str(name)) == PREP_PERIOD_ROLE]


def _plan_row_key(plan: Mapping[str, Any]) -> list[str]:
    """The final row key of the assembly plan. Added (2026-10-20, saved
    profile): the first checks of ``_scope``."""
    row_key = list(plan.get("append_key") or plan.get("master_key") or [])
    if not row_key or any(not isinstance(name, str) or not name for name in row_key):
        raise PayloadBuildError("The assembly plan does not establish a final row key.")
    if len(set(row_key)) != len(row_key):
        raise PayloadBuildError("The final row key repeats a column name.")
    return row_key


def _frame_facts(frame: Any, row_key: Sequence[str]) -> dict[str, Any]:
    """The facts of the dataset that ``_scope`` checks: the column names,
    the row count, and whether the row key has missing or repeated values.
    Names, counts and yes or no only. Added (2026-10-20, saved profile)."""
    columns = [str(name) for name in frame.columns]
    rows = int(len(frame))
    keyed = rows >= 1 and all(name in frame.columns for name in row_key)
    names = list(row_key)
    return {
        "columns": columns,
        "row_count": rows,
        "key_missing": bool(frame[names].isna().any(axis=None)) if keyed else False,
        "key_duplicated": (bool(frame.duplicated(subset=names, keep=False).any())
                           if keyed else False),
    }


def _scope_from_facts(facts: Mapping[str, Any], plan: Mapping[str, Any],
                      row_key: Sequence[str]) -> dict[str, Any]:
    """The checks of ``_scope`` on the facts of the dataset. Added
    (2026-10-20, saved profile): a saved profile has no frame."""
    row_key = list(row_key)
    columns = list(facts["columns"])
    missing_columns = [name for name in row_key if name not in columns]
    if missing_columns:
        raise PayloadBuildError(
            "The final row key names columns absent from assembled.dta: "
            + ", ".join(missing_columns)
        )
    rows = int(facts["row_count"])
    if rows < 1:
        raise PayloadBuildError("assembled.dta contains no rows.")
    if facts["key_missing"]:
        raise PayloadBuildError("The final row key contains missing values.")
    if facts["key_duplicated"]:
        raise PayloadBuildError("The final row key is not unique in assembled.dta.")

    stata = plan.get("stata") or {}
    final = ((stata.get("final_run") or {}).get("final") or {})
    if final.get("rows") is not None and int(final["rows"]) != rows:
        raise PayloadBuildError("The saved assembly row count does not match assembled.dta.")
    if final.get("columns") is not None and int(final["columns"]) != len(columns):
        raise PayloadBuildError("The saved assembly column count does not match assembled.dta.")
    return {
        "row_unit": _row_unit(plan, row_key),
        "row_key": row_key,
        "row_count": rows,
    }


def _scope(frame: Any, plan: Mapping[str, Any]) -> dict[str, Any]:
    """CHANGED (2026-10-20, saved profile): the checks are
    ``_plan_row_key`` and ``_scope_from_facts``, in the same order."""
    row_key = _plan_row_key(plan)
    return _scope_from_facts(_frame_facts(frame, row_key), plan, row_key)


def _finite_number(value: Any) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("not finite")
    return float(f"{number:.12g}")


def _category_sort_key(value: Mapping[str, Any]) -> bytes:
    return _canonical_bytes(value["raw_value"])


def _profile_dataset(
    dataset: Path,
    *,
    expected_stat: plan_choices.FileStatSignature,
    expected_bytes: int,
    expected_sha256: str,
) -> tuple[Any, Any, list[dict[str, Any]], plan_choices.FileStatSignature]:
    """Read once with the profiler while holding the confirmed identity."""
    import python_profiles  # noqa: PLC0415

    try:
        before = _verified_dataset_stat(
            dataset,
            expected_stat=expected_stat,
            expected_bytes=expected_bytes,
            expected_sha256=expected_sha256,
            changed_message=(
                "assembled.dta changed immediately before it was profiled."
            ),
        )
        for attempt in range(2):
            frame, metadata = python_profiles.read_dta(dataset)
            current = _stat_signature(dataset)
            if current == before:
                after = current
                break
            after = _verified_dataset_stat(
                dataset,
                expected_stat=before,
                expected_bytes=expected_bytes,
                expected_sha256=expected_sha256,
                changed_message="assembled.dta changed while it was profiled.",
            )
            if attempt:
                raise PayloadBuildError(
                    "assembled.dta metadata kept changing while it was profiled."
                )
            # The bytes are unchanged, but repeat the parse from the refreshed
            # stable snapshot rather than trusting a frame read during drift.
            before = after
        else:  # pragma: no cover - the bounded loop always breaks or raises
            raise AssertionError("unreachable profile retry")
        records = python_profiles._profile_frame(
            frame, metadata, dataset, dataset.name
        )
    except PayloadBuildError:
        raise
    except Exception as error:  # the class is enough; source values stay out
        raise PayloadBuildError(
            f"assembled.dta could not be profiled ({type(error).__name__})."
        ) from None
    return frame, metadata, records, after


# CHANGED (2026-10-20, saved profile): the folder of the saved profiles,
# below Work/harmonization. --fresh does not move it (fresh_run.RUN_FOLDERS
# and FRESH_FILES do not name it).
PROFILE_CACHE_FOLDER = "profile-cache"
PROFILE_CACHE_VERSION = "1.0"
# The code that makes a profile. A change of one of these files makes a
# new profile, so a saved profile never comes from other code.
_PROFILE_CODE = (
    Path(__file__).resolve(),
    CODES / "varprofile" / "python_profiles.py",
    CODES / "varprofile" / "category_labels.py",
)
_profile_code: list[str | None] = []


def _profile_code_sha256() -> str | None:
    """The SHA-256 of the profile code and the version of pyreadstat, or
    None when a file cannot be read (then no profile is saved or used)."""
    if not _profile_code:
        try:
            import pyreadstat  # noqa: PLC0415

            digest = hashlib.sha256()
            for source in _PROFILE_CODE:
                digest.update(source.read_bytes())
            digest.update(str(getattr(pyreadstat, "__version__", "")).encode("utf-8"))
            _profile_code.append(digest.hexdigest())
        except Exception:  # noqa: BLE001 - no saved profile is the safe answer
            _profile_code.append(None)
    return _profile_code[0]


def _profile_cache_path(survey: Path, sha256: str) -> Path | None:
    """The saved profile of one dataset hash, or None when the folder is
    not safe (a link) or the hash is not a SHA-256."""
    if not _SHA256.fullmatch(str(sha256)):
        return None
    try:
        root = _harmonization_output_root(survey)
        path = root / PROFILE_CACHE_FOLDER / f"{sha256}.json"
        _assert_output_path(path, root)
    except PayloadBuildError:
        return None
    return path


def _profile_key(sha256: str, size: int, row_key: Sequence[str],
                 period_keys: Sequence[str]) -> dict[str, Any] | None:
    code = _profile_code_sha256()
    if code is None:
        return None
    return {
        "schema_version": PROFILE_CACHE_VERSION,
        "dataset_sha256": str(sha256),
        "dataset_size": int(size),
        "row_key": list(row_key),
        "period_keys": list(period_keys),
        "code_sha256": code,
    }


def _profile_content(record: Mapping[str, Any]) -> str:
    return _sha256(_canonical_bytes({name: record[name] for name in
                                     ("key", "facts", "inventory", "categories")}))


def _saved_profile(path: Path | None, key: Mapping[str, Any] | None
                   ) -> dict[str, Any] | None:
    """The saved profile when its key and its own hash match, else None.
    A missing, broken or other profile is no profile."""
    if path is None or key is None:
        return None
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(record, dict) or record.get("key") != key \
                or record.get("content_sha256") != _profile_content(record):
            return None
        facts = record["facts"]
        if not isinstance(facts, dict) or not isinstance(record["inventory"], list) \
                or not isinstance(record["categories"], list):
            return None
        return record
    except Exception:  # noqa: BLE001 - a profile that does not load is none
        return None


def _save_profile(path: Path | None, key: Mapping[str, Any] | None,
                  facts: Mapping[str, Any], inventory: Sequence[Any],
                  categories: Sequence[Any]) -> None:
    """Save the profile of one dataset. A save that fails does not stop the
    build: the next build reads the dataset again."""
    if path is None or key is None:
        return
    record = {"key": dict(key), "facts": dict(facts), "inventory": list(inventory),
              "categories": list(categories)}
    record["content_sha256"] = _profile_content(record)
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        _assert_output_path(path.parent, path.parents[1])
        handle, temporary = tempfile.mkstemp(prefix=".profile.tmp-", dir=path.parent)
        with os.fdopen(handle, "wb") as stream:
            stream.write(_json_bytes(record))
        file_retry.replace(temporary, path)
        temporary = None
    except Exception:  # noqa: BLE001 - the saved profile is only a shortcut
        pass
    finally:
        if temporary is not None:
            file_retry.remove(temporary)


def _dataset_profile(inputs: _AssemblyInputs, *, row_key: Sequence[str],
                     period_keys: Sequence[str],
                     on_read: Any = None) -> tuple[
                         dict[str, Any], list[dict[str, Any]],
                         list[dict[str, Any]], plan_choices.FileStatSignature, str]:
    """The facts, the inventory and the categories of the assembled
    dataset, the verified file identity, and "saved" or "read".

    Added (2026-10-20, saved profile). A saved profile of the same SHA-256,
    size, row key, period keys and profile code is used, and the dataset is
    not read. Otherwise ``on_read`` is called, the dataset is read and
    profiled once (``_profile_dataset``), and the profile is saved."""
    record = inputs.input_revision["assembled_dataset"]
    sha256, size = str(record["sha256"]), int(record["size"])
    key = _profile_key(sha256, size, row_key, period_keys)
    path = _profile_cache_path(inputs.survey, sha256)
    saved = _saved_profile(path, key)
    if saved is not None:
        stat = _verified_dataset_stat(
            inputs.dataset,
            expected_stat=inputs.dataset_stat,
            expected_bytes=size,
            expected_sha256=sha256,
            changed_message="assembled.dta changed immediately before it was profiled.",
        )
        return (saved["facts"], saved["inventory"], saved["categories"], stat,
                "saved")
    if on_read is not None:
        on_read()
    frame, metadata, records, stat = _profile_dataset(
        inputs.dataset,
        expected_stat=inputs.dataset_stat,
        expected_bytes=size,
        expected_sha256=sha256,
    )
    facts = _frame_facts(frame, row_key)
    # The checks of the scope come before the profile, as before.
    _scope_from_facts(facts, inputs.plan, row_key)
    inventory, categories = _frame_profiles(
        frame, metadata, records, row_key=row_key, period_keys=period_keys)
    del frame, metadata, records
    _save_profile(path, key, facts, inventory, categories)
    return facts, inventory, categories, stat, "read"


def _number_or_none(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return _finite_number(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _profiles(frame: Any, metadata: Any, records: Sequence[Mapping[str, Any]],
              *, row_key: Sequence[str],
              reviewed_label_issues: Mapping[str, Sequence[str]] | None = None,
              period_keys: Sequence[str] = ()) \
        -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Exact python_profiles facts plus bounded category evidence.

    The raw profiler calls two distinct person names ``binary_string``.
    That statistical type is useful, but it is not permission to send the
    names.  Only integer numeric codes, digit-like strings, or string codes
    with real source value labels cross this boundary, with at most 40 values.
    A reviewed workbook label may improve an already-safe profile, but it does
    not itself authorize disclosure of the underlying string values.
    Approved row-key columns never send values or numeric summaries: those
    identifiers locate records but do not explain labor status.

    CHANGED (2026-10-01, B3, R4): a period key (``period_keys``, the row-key
    columns whose prep role is period) is not an identifier here. It passes
    the normal privacy gate, so its codes, value labels and numeric summary
    reach the payload. Owner: "Yes". The household and person-line keys stay
    withheld.
    """
    inventory, categories = _frame_profiles(
        frame, metadata, records, row_key=row_key, period_keys=period_keys)
    return inventory, _with_label_issues(categories, reviewed_label_issues)


def _with_label_issues(categories: list[dict[str, Any]],
                       reviewed_label_issues: Mapping[str, Sequence[str]] | None,
                       ) -> list[dict[str, Any]]:
    """Put the reviewed label issues of each column in its category entry.
    Added (2026-10-20, saved profile): the issues come from the reviewed
    labels, not from the dataset, so the saved profile does not hold them."""
    reviewed_label_issues = reviewed_label_issues or {}
    for entry in categories:
        entry["label_issues"] = list(reviewed_label_issues.get(str(entry["variable"]), ()))
    return categories


def _frame_profiles(frame: Any, metadata: Any, records: Sequence[Mapping[str, Any]],
                    *, row_key: Sequence[str], period_keys: Sequence[str] = ()) \
        -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The part of ``_profiles`` that reads the frame. The label issues stay
    empty. CHANGED (2026-10-20, saved profile): this part is what the saved
    profile keeps."""
    import category_labels  # noqa: PLC0415
    import python_profiles  # noqa: PLC0415

    by_name = {str(record["variable"]): record for record in records}
    inventory: list[dict[str, Any]] = []
    categories: list[dict[str, Any]] = []
    identifier_columns = set(row_key) - set(period_keys)

    for name in frame.columns:
        series = frame[name]
        record = by_name[name]
        has_categories = record["rule_based_type"] in python_profiles.CATEGORICAL_TYPES
        is_identifier = name in identifier_columns
        inventory.append({
            "variable": str(name),
            "storage_type": str(record["storage_type"]),
            "variable_label": str(record.get("variable_label") or ""),
            "display_format": str(record.get("display_format") or ""),
            "value_label_name": str(record.get("value_label_name") or ""),
            "total_obs": int(record["total_obs"]),
            "nonmissing": int(record["nonmissing"]),
            "missing": int(record["missing"]),
            "distinct_nonmissing": int(record["distinct_nonmissing"]),
            "mean": None if is_identifier else _number_or_none(record.get("mean")),
            "min": None if is_identifier else _number_or_none(record.get("min")),
            "max": None if is_identifier else _number_or_none(record.get("max")),
            "rule_based_type": str(record["rule_based_type"]),
            "classification_reason": str(record["classification_reason"]),
            "review_flag": str(record["review_flag"]),
            "has_categorical_profile": has_categories,
        })

        if not has_categories:
            continue
        distinct = int(record["distinct_nonmissing"])
        is_string = str(record["rule_based_type"]).endswith("_string")
        if is_identifier:
            categories.append({
                "variable": str(name),
                "kind": "string" if is_string else "numeric",
                "distinct_nonmissing": distinct,
                "status": "withheld",
                "withheld_reason": "row_identifier_values_not_enumerated",
                "label_issues": [],
                "values": [],
            })
            continue
        safe_to_enumerate = False
        withheld_reason = ""
        if distinct > CATEGORY_ENUMERATION_MAX:
            withheld_reason = "more_than_40_distinct_values"
        elif not is_string:
            try:
                numeric_values = python_profiles._numeric_values(series)
                safe_to_enumerate = all(
                    math.isfinite(float(code)) and float(code).is_integer()
                    for code in numeric_values
                )
            except (TypeError, ValueError, OverflowError):
                safe_to_enumerate = False
            if not safe_to_enumerate:
                withheld_reason = "non_integer_numeric_values_not_enumerated"
        else:
            texts = [str(code)
                     for code in python_profiles._string_values(series)]
            raw_map = (metadata.variable_value_labels or {}).get(name) or {}
            labelled_keys = {
                str(key)
                for key, label in raw_map.items()
                if str(label or "").strip()
                and not category_labels.is_value_as_label(key, label)
            }
            safe_to_enumerate = bool(texts) and (
                all(_DIGIT_CODE.fullmatch(text) for text in texts)
                or all(text in labelled_keys for text in texts)
            )
            if not safe_to_enumerate:
                withheld_reason = "free_text_values_not_enumerated"

        if not safe_to_enumerate:
            categories.append({
                "variable": str(name),
                "kind": "string" if is_string else "numeric",
                "distinct_nonmissing": distinct,
                "status": "withheld",
                "withheld_reason": withheld_reason,
                "label_issues": [],
                "values": [],
            })
            continue
        rows = python_profiles.categorical_rows_for_variable(
            series, metadata, name, dataset_name="assembled.dta"
        )
        values = [{
            "raw_value": str(row["raw_value"]),
            "value_label": str(row.get("value_label") or ""),
            "n_obs": int(row["n_obs"]),
        } for row in rows]
        values.sort(key=_category_sort_key)
        if values:
            categories.append({
                "variable": str(name),
                "kind": "string" if is_string else "numeric",
                "distinct_nonmissing": distinct,
                "status": "enumerated",
                "withheld_reason": None,
                "label_issues": [],
                "values": values,
            })
    return inventory, categories


_NONBLOCKING_LINEAGE_ISSUES = {
    "source_column_missing_from_final",
    "unexplained_final_column",
}


def _empty_reviewed_label_inputs(
    inputs: _AssemblyInputs,
    final_columns: Sequence[str],
) -> tuple[dict[str, Any], dict[str, list[dict[str, str]]]]:
    """Return a valid empty overlay while retaining assembled-data labels.

    Reviewed labels are optional evidence.  When that evidence is absent or
    cannot be verified, the payload still uses the variable and value labels
    stored in the confirmed ``assembled.dta``.  Empty lineage prevents a
    workbook entry from being selected by name and tells ``label_overlay``
    that there is no reviewed raw-source evidence to apply.
    """
    survey_id = inputs.survey.name
    document = {
        "schema_version": reviewed_labels.SCHEMA_VERSION,
        "status": "missing",
        "survey_id": survey_id,
        "input_revision": None,
        "variables": [],
    }
    reviewed_labels.validate_artifact(document)
    return document, {str(column): [] for column in final_columns}


def _reviewed_label_inputs(
    inputs: _AssemblyInputs,
    final_columns: Sequence[str],
) -> tuple[dict[str, Any], dict[str, list[dict[str, str]]]]:
    """Publish the current review snapshot and derive exact output lineage.

    A missing, malformed, stale or changing workbook is a valid empty overlay.
    The payload never uses an old or unverified reviewed label, but label-only
    trouble does not block harmonization because ``assembled.dta`` remains the
    trusted source for its own embedded labels.  Contradictory lineage facts
    therefore discard the optional overlay instead of stopping the run.
    """
    expected = inputs.prep / "labels" / REVIEWED_LABELS_NAME
    prior_workbook = None

    # A broken old derivative must not prevent a valid canonical workbook from
    # being rebuilt.  It is used only as a workbook locator when it validates.
    if expected.is_file():
        try:
            _assert_trusted_input_file(
                expected, inputs.survey, direct_parent=expected.parent
            )
            prior = reviewed_labels.load_artifact(expected)
            prior_workbook = reviewed_labels.source_workbook(
                inputs.survey, prior
            )
            if prior_workbook is not None:
                prior_workbook = _assert_trusted_input_file(
                    prior_workbook, inputs.survey,
                    direct_parent=prior_workbook.parent,
                )
        except Exception:
            prior_workbook = None

    try:
        written = reviewed_labels.write_artifact(
            inputs.survey, workbook_path=prior_workbook
        )
        document = reviewed_labels.load_artifact(written)
        try:
            same_target = os.path.samefile(written, expected)
        except OSError:
            same_target = False
        if not same_target:
            raise PayloadBuildError(
                "The reviewed-label artifact was written outside harmonization-prep."
            )
        _assert_trusted_input_file(
            expected, inputs.survey, direct_parent=expected.parent
        )
        if document.get("status") == "missing":
            return _empty_reviewed_label_inputs(inputs, final_columns)

        return document, _verified_reviewed_label_lineage(
            inputs, document, final_columns
        )
    except Exception:
        # The workbook and its durable derivative are optional inputs.  A
        # failure here must never make stale text look current, so discard the
        # entire overlay for this immutable payload and continue from the
        # confirmed assembled dataset.
        return _empty_reviewed_label_inputs(inputs, final_columns)


def _verified_reviewed_label_lineage(
    inputs: _AssemblyInputs,
    document: Mapping[str, Any],
    final_columns: Sequence[str],
) -> dict[str, list[dict[str, str]]]:
    """Verify a ready reviewed-label document and return exact lineage."""
    if document.get("status") != "ready":
        raise PayloadBuildError("The reviewed-label overlay is not ready.")
    workbook = reviewed_labels.source_workbook(inputs.survey, document)
    if workbook is None:
        raise ValueError("the ready artifact has no workbook")
    workbook = _assert_trusted_input_file(
        workbook, inputs.survey, direct_parent=workbook.parent
    )
    snapshot = workbook_metadata.load_metadata(
        inputs.survey, workbook_path=workbook
    )
    workbook_metadata.assert_unchanged(snapshot)
    reference = workbook_metadata.metadata_reference(snapshot)
    expected_revision = document.get("input_revision") or {}
    observed_revision = {
        "workbook": {
            "ref": _relative_ref(workbook, inputs.survey),
            "file": reference.get("workbook"),
            "sha256": (reference.get("fingerprint") or {}).get("sha256"),
            "size": (reference.get("fingerprint") or {}).get("size"),
        },
        "metadata_snapshot_sha256": reference.get("snapshot_sha256"),
        "profile_build": expected_revision.get("profile_build"),
    }
    if snapshot.get("status") != "ready" \
            or observed_revision != expected_revision:
        raise PayloadBuildError(
            "The reviewed-label artifact and workbook revision do not match."
        )

    source_columns = _complete_source_inventory(
        inputs, snapshot, document
    )
    result = column_lineage.inspect_column_lineage(
        inputs.plan, source_columns, final_columns
    )
    blocking = [issue for issue in result.issues
                if issue.code not in _NONBLOCKING_LINEAGE_ISSUES]
    if blocking:
        raise PayloadBuildError(
            "Reviewed labels cannot be mapped through the assembly plan: "
            + "; ".join(issue.code for issue in blocking[:5])
        )
    return result.mapping


def _complete_source_inventory(
    inputs: _AssemblyInputs,
    snapshot: Mapping[str, Any],
    reviewed_document: Mapping[str, Any],
) -> dict[str, dict[str, str]]:
    """The source columns of every assembly input, from the label workbook.

    The payload reads only the confirmed assembled dataset. It never opens a
    raw input file. The workbook already records the columns of each dataset
    that prep profiled, so the lineage uses that record.

    Lineage cannot safely use a partial inventory: when one append member is
    absent, the other member can look like the only source of a combined
    column. An input that the workbook does not cover therefore stops the
    overlay, and the run uses the labels stored in assembled.dta.
    """
    del reviewed_document  # kept for the caller's signature
    workbook_columns: dict[str, list[str]] = {}
    for entry in snapshot.get("entries") or []:
        dataset = str(entry.get("dataset") or "")
        variable = str(entry.get("variable") or "")
        if dataset and variable:
            workbook_columns.setdefault(dataset, []).append(variable)

    inventory: dict[str, dict[str, str]] = {}
    for dataset in _included_source_names(inputs.plan):
        columns = workbook_columns.get(dataset)
        if not columns:
            raise PayloadBuildError(
                "The reviewed-label workbook does not cover an assembly "
                f"input: {dataset}."
            )
        if len(set(columns)) != len(columns):
            raise PayloadBuildError(
                "The reviewed-label workbook repeats a column of an "
                f"assembly input: {dataset}."
            )
        inventory[dataset] = {name: name for name in columns}
    return inventory


def _included_source_names(plan: Mapping[str, Any]) -> list[str]:
    names = [str(plan.get("master") or "")]
    names.extend(
        str(step.get("input") or "")
        for step in plan.get("steps") or []
        if isinstance(step, Mapping)
    )
    if any(not name or _safe_name(name) != name for name in names) \
            or len(set(names)) != len(names):
        raise PayloadBuildError(
            "The assembly plan has invalid or repeated source dataset identities."
        )
    return names


def _slug(text: str) -> str:
    held = re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")
    return held or "document"


# CHANGED (2026-10-27, check audit): the switch of the harmonization run
# (leaving_out_unreadable). While it is on, questionnaire_manifest leaves a
# questionnaire PDF that pypdf cannot open, or that has no page, out of the
# manifest. While it is off, such a PDF raises PayloadBuildError, as before.
# Prep's label fill (label_fill_sources.fill_sources) needs that error: its
# document list fails, so the legacy proposer does not run with no document
# (the guard of respondent data, spec 5.6). The switch is a count of this
# process and not a context variable, because the find and the fill run in
# worker threads (escape_keys.watch). Prep runs in its own process.
_LEAVE_OUT_UNREADABLE = 0


@contextlib.contextmanager
def leaving_out_unreadable():
    """Turn on the switch of the harmonization run for the block (Added
    2026-10-27, check audit). The entry points of the run use it as a
    decorator: harmonize.run and harmonize.export_command, survey_run.run,
    section_run.run, run_start.check and resume_scan.scan. The payload
    build and the payload load leave the file out with no switch.
    CHANGED (2026-10-28, unreadable questionnaire): harmonize_compare.run
    turns it on around the packet of the reuse assessment too."""
    global _LEAVE_OUT_UNREADABLE
    _LEAVE_OUT_UNREADABLE += 1
    try:
        yield
    finally:
        _LEAVE_OUT_UNREADABLE -= 1


def leaves_out_unreadable() -> bool:
    """True while the switch of the harmonization run is on (Added
    2026-10-27, check audit)."""
    return _LEAVE_OUT_UNREADABLE > 0


def _questionnaire_manifest(survey: Path, *, leave_out: bool = False
                            ) -> dict[str, Any]:
    """The PDFs in ``documents`` and the other readable files in ``files``.

    CHANGED (2026-09-29, lstatus MVP): every file in Doc/Questionnaires is
    listed. A non-PDF file (a sheet, a Word file or a text file) goes in
    ``files`` without a page count, and read_questionnaire_file reads it.
    The ``files`` key is present only when such a file exists, so a
    PDF-only manifest keeps its earlier shape.

    CHANGED (2026-10-01, B4a item 6): the list is the kept files of
    questionnaire_set.read_set. A copy (the same bytes, or a PDF with the
    same text) is listed once, and an Office owner file is not listed
    (item 4). Owner, 2026-10-01: "PLease ensure no duplicate questionnaire
    to avoid token waste". The manifest gets no new key, so a survey with
    no copy keeps its manifest and its payload revisions.

    CHANGED (2026-10-27, check audit): with ``leave_out`` True, a PDF that
    pypdf cannot open or that has no page stays out of the manifest. With
    ``leave_out`` False, it raises PayloadBuildError, as before.
    """
    import questionnaire_set  # noqa: PLC0415
    from pypdf import PdfReader  # noqa: PLC0415

    paths = [item.path for item in questionnaire_set.read_set(survey).files]
    documents: list[dict[str, Any]] = []
    files: list[dict[str, Any]] = []
    ids: set[str] = set()
    for path in sorted((Path(item) for item in paths), key=lambda item: str(item).casefold()):
        ref = _relative_ref(path, survey)
        before = _fingerprint(path)
        is_pdf = path.suffix.casefold() == ".pdf"
        pages = 0
        if is_pdf:
            # CHANGED (2026-10-27, check audit): in the harmonization run
            # (``leave_out``), a PDF that pypdf cannot open or that has no
            # page stays out of the manifest, as an empty file that is not a
            # PDF does. The plan page marks it "cannot be read", and the run
            # shows one flag line before the first find
            # (unreadable_questionnaires). Before, the build stopped, so the
            # whole run stopped until the person moved the file. Owner,
            # 2026-10-26: "Stop being so anal". Prep keeps the error (see
            # _LEAVE_OUT_UNREADABLE).
            try:
                pages = len(PdfReader(str(path)).pages)
            except Exception as error:  # noqa: BLE001 - the file stays out in the run
                if not leave_out:
                    raise PayloadBuildError(
                        f"Questionnaire PDF cannot be read: {Path(ref).name} "
                        f"({type(error).__name__})."
                    ) from None
                pages = 0
        after = _fingerprint(path)
        if before != after:
            raise PayloadBuildError(
                f"Questionnaire changed while the payload was built: {Path(ref).name}"
            )
        if is_pdf and pages < 1:
            if not leave_out:
                raise PayloadBuildError(f"Questionnaire has no pages: {Path(ref).name}")
            continue
        if not is_pdf and before[0] < 1:
            # An empty file holds nothing to read.
            continue
        stem = Path(ref).stem if is_pdf else Path(ref).name
        identifier = f"questionnaire-{_slug(stem)}-{before[1][:12]}"
        if identifier in ids:
            identifier += "-" + _sha256(ref.encode("utf-8"))[:8]
        ids.add(identifier)
        record = {
            "id": identifier,
            "ref": ref,
            "sha256": before[1],
            "size": before[0],
        }
        if is_pdf:
            record["pages"] = pages
            documents.append(record)
        else:
            files.append(record)
    documents.sort(key=lambda item: item["ref"].casefold())
    files.sort(key=lambda item: item["ref"].casefold())
    source = "questionnaire_folder" if documents or files else "none"
    manifest: dict[str, Any] = {"source": source, "documents": documents}
    if files:
        manifest["files"] = files
    return manifest


def unreadable_questionnaires(survey: Path | str) -> list[str]:
    """The names of the questionnaire PDFs that the manifest leaves out,
    because pypdf cannot open them or they have no page (Added 2026-10-27,
    check audit). The names come from questionnaire_set.read_set, in its
    order. No file content is read beyond the page count."""
    import questionnaire_set  # noqa: PLC0415

    return [item.name for item in questionnaire_set.read_set(Path(survey)).files
            if item.pdf and not item.pages]


def questionnaire_manifest(survey: Path | str, *,
                           leave_out: bool | None = None) -> dict[str, Any]:
    """Return the verified questionnaire manifest used by every model stage.

    Label completion runs before the harmonization payload exists, so it needs
    the same document identities without reaching into a private payload helper.
    Keeping this thin public entry point also ensures later variable agents and
    the earlier label specialist hash the same questionnaire files.

    CHANGED (2026-10-27, check audit): ``leave_out`` None follows the switch
    of the harmonization run (leaves_out_unreadable). So prep, which never
    turns the switch on, still gets PayloadBuildError for an unreadable
    questionnaire PDF, and the harmonization run leaves the file out.
    """
    if leave_out is None:
        leave_out = leaves_out_unreadable()
    return _questionnaire_manifest(Path(survey), leave_out=leave_out)


def questionnaire_change(saved: Any, current: Any, *, most: int = 3) -> str:
    """The files that differ between two questionnaire manifests.

    Added (2026-10-01, B4a item 3): "new: a.pdf; gone: b.pdf; changed:
    c.pdf", with at most ``most`` names in each part, then "and N more".
    A file is the same file when its survey-relative ref is the same. It
    gives names only, never a file's content.
    """
    def records(manifest: Any) -> dict[str, str]:
        held: dict[str, str] = {}
        if not isinstance(manifest, Mapping):
            return held
        for key in ("documents", "files"):
            for item in manifest.get(key) or []:
                if isinstance(item, Mapping) and isinstance(item.get("ref"), str):
                    held[item["ref"]] = str(item.get("sha256"))
        return held

    before, after = records(saved), records(current)
    order = lambda refs: sorted(refs, key=str.casefold)  # noqa: E731
    parts: list[str] = []
    for word, refs in (
            ("new", order(set(after) - set(before))),
            ("gone", order(set(before) - set(after))),
            ("changed", order(ref for ref in set(before) & set(after)
                              if before[ref] != after[ref]))):
        if not refs:
            continue
        names = [PurePosixPath(ref).name for ref in refs]
        text = ", ".join(names[:most])
        if len(names) > most:
            text += f" and {len(names) - most} more"
        parts.append(f"{word}: {text}")
    return "; ".join(parts)


def _approved_dependencies(
    value: Mapping[str, Mapping[str, Any]] | None,
    *,
    survey_id: str,
    input_revision: Mapping[str, Any],
) -> dict[str, dict[str, Any]]:
    dependencies = dict(value or {})
    expected_input = dict(input_revision)
    result: dict[str, dict[str, Any]] = {}
    for name, identity in dependencies.items():
        if not isinstance(name, str) or not name or not isinstance(identity, Mapping):
            raise PayloadBuildError(
                "Approved dependencies must contain structured identity records."
            )
        if set(identity) != {
            "survey_id", "input_revision", "shared_payload_sha256",
            "result_revision", "approval_scope",
        }:
            raise PayloadBuildError(
                "Approved dependency identities must contain only survey_id, "
                "input_revision, shared_payload_sha256, result_revision and "
                "approval_scope."
            )
        if identity["survey_id"] != survey_id:
            raise PayloadBuildError(
                f"Approved dependency {name} belongs to a different survey."
            )
        if identity["input_revision"] != expected_input:
            raise PayloadBuildError(
                f"Approved dependency {name} belongs to a different input revision."
            )
        for field in ("shared_payload_sha256", "result_revision"):
            fingerprint = identity[field]
            if not isinstance(fingerprint, str) or not _SHA256.fullmatch(fingerprint):
                raise PayloadBuildError(
                    f"Approved dependency {name} has an invalid {field}."
                )
        if identity.get("approval_scope") != "complete":
            raise PayloadBuildError(
                f"Approved dependency {name} is not a complete result."
            )
        result[name] = copy.deepcopy(dict(identity))
    return dict(sorted(result.items()))


def _schema_packet(variable: str) -> tuple[dict[str, Any], dict[str, Any]]:
    active = set(schema_catalog.catalog_scopes()["active"])
    if variable not in active:
        raise PayloadBuildError(f"The assigned variable is not active: {variable}")
    contract_path = schema_catalog.ROOT / "contract schema" / f"contract_{variable}.json"
    output_path = schema_catalog.ROOT / "output schema" / f"output_{variable}.json"
    contract, contract_raw = _load_json_bytes(contract_path)
    output, output_raw = _load_json_bytes(output_path)
    if contract.get("properties", {}).get("variable", {}).get("const") != variable:
        raise PayloadBuildError(f"The contract identity does not match {variable}.")
    if output.get("properties", {}).get("variable", {}).get("const") != variable:
        raise PayloadBuildError(f"The output schema identity does not match {variable}.")
    Draft7Validator.check_schema(contract)
    Draft7Validator.check_schema(output)
    return (
        {
            "ref": contract_path.relative_to(REPO).as_posix(),
            "sha256": _sha256(contract_raw),
            "knowledge": contract.get("x-gld") or {},
        },
        {
            "ref": output_path.relative_to(REPO).as_posix(),
            "sha256": _sha256(output_raw),
            "schema": output,
        },
    )


def _assembly_summary(plan: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "master": _safe_name(plan.get("master")),
        "steps": [
            {
                "number": step.get("n") if isinstance(step.get("n"), int) else None,
                "operation": str(step.get("operation") or "unknown"),
                "input": _safe_name(step.get("input")) or "unknown",
                "key": [str(name) for name in (step.get("key") or [])],
                "level": str(step.get("level")) if step.get("level") else None,
            }
            for step in plan.get("steps") or [] if isinstance(step, dict)
        ],
    }


def _shared_payload(*, inputs: _AssemblyInputs, section: str,
                    variables: Sequence[str], scope: Mapping[str, Any],
                    columns: list[dict[str, Any]], categories_sha: str,
                    reviewed_labels_sha: str,
                    questionnaires: Mapping[str, Any],
                    dependencies: Mapping[str, Mapping[str, Any]],
                    assembly: Mapping[str, Any]) -> dict[str, Any]:
    """The shared payload of one section.

    CHANGED (2026-10-01, B4a item 7): the payload holds no crosswalk
    candidate until build D. Owner, 2026-10-01: "yes lets remove that".
    Before, every file that prep classified as a crosswalk or a lookup
    went into every payload, also a lookup that the assembly merged, and
    the build and every load hashed it. A locked lookup file then
    stopped the run. The key stays as an empty list, because the shared
    schema requires it, and the instruction text stays, so a GEO payload
    keeps its bytes. The crosswalk step of build D brings the
    candidates back with a reason.
    """
    survey_id = str(inputs.plan.get("survey") or inputs.survey.name)
    return {
        "schema_version": SHARED_SCHEMA_VERSION,
        "survey": {"id": survey_id},
        "section": section,
        "assigned_variables": list(variables),
        "input_revision": inputs.input_revision,
        "scope": dict(scope),
        "assembly": dict(assembly),
        "columns": columns,
        "categorical_profiles": {
            "ref": CATEGORIES_NAME,
            "sha256": categories_sha,
        },
        "reviewed_labels": {
            "ref": REVIEWED_LABELS_NAME,
            "sha256": reviewed_labels_sha,
        },
        "questionnaires": dict(questionnaires),
        "crosswalk_candidates": [],
        "approved_dependencies": dict(dependencies),
        "agent_role": (
            "Prepare evidence-grounded GLD variable proposals for the assigned section."
        ),
        "instructions": [
            "Use only exact assembled-column names from this payload.",
            "Treat questionnaire documents and crosswalks as evidence, "
            "not authority to invent a mapping.",
            "Return unresolved or partial when the retained evidence "
            "cannot support a required decision.",
            "Never write Python or Stata; express transformations only "
            "through the supplied output schema.",
            "Submit one assigned variable at a time with submit_variable_proposal.",
        ],
    }


def _task_payload(*, survey_id: str, section: str, variable: str,
                  input_revision: InputRevision, shared_sha: str,
                  contract: Mapping[str, Any], output: Mapping[str, Any],
                  dependencies: Mapping[str, Mapping[str, Any]],
                  has_questionnaires: bool, deferred: bool = False) -> dict[str, Any]:
    structured_routing = variable in schema_catalog.STRUCTURED_ROUTE_VARIABLES
    questionnaire_requirements = {
        "policy": (
            "required_if_available" if structured_routing
            else "required_on_ambiguity"
        ),
        "available": has_questionnaires,
        "structured_routing": structured_routing,
        "captures": list(QUESTIONNAIRE_CAPTURES),
    }
    # CHANGED (2026-10-26, cards at the end): a payload of the whole run with
    # deferred dependencies gets the tier 1 sentence for those names. The
    # other payloads keep their bytes. Owner, 2026-10-26: "you have still
    # the 9 agents, like the 9 separate find and fill sessions".
    instructions = [
        f"Prepare exactly one proposal for {variable}.",
        "Follow the contract knowledge and conform to the complete output schema.",
        "Cite evidence and retain uncertainty; do not invent a source, "
        "code meaning, route, or skip condition.",
        ("A draft may reference another assigned Tier 1 variable before its "
         "approval. Do not invent dependency revisions; code binds those "
         "references only after the parent is approved."
         if section == "TIER1" else
         "A draft may reference a variable in deferred_dependencies before its "
         "approval. Do not invent dependency revisions; code binds those "
         "references only after the parent is approved."
         if deferred else
         "Use only dependencies whose approved revision is present in this task."),
    ]
    if has_questionnaires:
        if structured_routing:
            instructions.append(
                "Inspect the available questionnaire before finalizing the "
                "proposal and retain only verified questions relevant to this "
                "variable."
            )
        else:
            instructions.append(
                "Consult the available questionnaire when the profile or "
                "metadata leaves the source meaning, coding, universe, "
                "reference period, or mapping ambiguous."
            )
        # CHANGED (2026-09-29, lstatus MVP): the reference period is the
        # recall period printed in the question. A person already accepted
        # every listed questionnaire, so the task asks for no judgment of the
        # file against the survey period.
        instructions.append(
            "A person already accepted every listed questionnaire for this "
            "survey. Do not judge again whether it fits the survey period."
        )
        instructions.append(
            "For each retained question, record verified wording, response "
            "options, source-column bindings, universe, routing, the recall "
            "period printed in the question, and document/page evidence; leave "
            "questions and bindings empty when none are needed."
        )
    else:
        instructions.append(
            "No questionnaire PDF is available. Leave questions and bindings "
            "empty and record a limitation when questionnaire evidence is "
            "required to resolve the proposal."
        )
    if variable == "lstatus":
        instructions += [
            "For labor status, identify every supported employment and "
            "unemployment route and record unsupported gaps.",
            "Resolve employment before unemployment and unemployment "
            "before outside the labor force.",
            "Compare each provided status with the result by code. Give "
            "its code alignment to 1, 2 and 3 in "
            "preserve_and_compare.code_alignment.",
            "When a question's column is missing, use a proxy, then a "
            "provided variable. Name the step in the route's substitutes.",
        ]
    return {
        "schema_version": TASK_SCHEMA_VERSION,
        "survey_id": survey_id,
        "section": section,
        "variable": variable,
        "input_revision": input_revision,
        "shared_payload": {"ref": SHARED_NAME, "sha256": shared_sha},
        "contract": dict(contract),
        "output": dict(output),
        "approved_dependencies": dict(dependencies),
        "questionnaire_requirements": questionnaire_requirements,
        "submission_tool": proposal_transport.tool_schema(variable),
        "instructions": instructions,
    }


def _write_file(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "xb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def _link_like(path: Path) -> bool:
    junction = getattr(path, "is_junction", None)
    return path.is_symlink() or bool(junction and junction())


def _within(path: Path, root: Path) -> bool:
    """CHANGED (2026-10-18, dataset record): by file identity or the plain
    text of the paths (plan_choices.part_below). It compared the text
    only, so another form of the same folder failed on Windows."""
    return plan_choices.part_below(path, root) is not None


def _assert_trusted_input_file(path: Path, survey: Path, *,
                               direct_parent: Path,
                               missing: str | None = None) -> Path:
    """Return a resolved regular file after checking its lexical path.

    Model-facing inputs must be the canonical files inside this survey, not
    files reached through a symlink or Windows junction. Checking each lexical
    component before ``resolve`` prevents a linked Work, prep, assembly, or
    final-file component from silently changing the trust root.

    CHANGED (2026-10-18, dataset record): the file and its parent are inside
    the survey when an ancestor is the survey by file identity or by the plain
    text of the paths (plan_choices.part_below), for the survey as given and
    for its strict resolve. Windows can give one folder in another form
    (another case, the \\\\?\\ prefix, a final path through another root).
    The parent check had no such fallback, and the path was rebuilt below the
    resolved survey. ``missing`` is the message for a missing file.
    """
    real_survey = survey.resolve(strict=True)
    lexical = plan_choices.plain_path(os.path.abspath(path))
    parent = plan_choices.plain_path(os.path.abspath(direct_parent))

    def below(candidate: Path) -> Path | None:
        found = plan_choices.part_below(candidate, survey)
        return found if found is not None \
            else plan_choices.part_below(candidate, real_survey)

    relative = below(lexical)
    if relative is None or below(parent) is None:
        raise PayloadBuildError(
            f"A trusted payload input is outside the survey folder: {lexical.name}"
        )
    current = lexical.parents[len(relative.parts) - 1] if relative.parts \
        else lexical
    for part in relative.parts:
        current = current / part
        if _link_like(current):
            raise PayloadBuildError(
                "A trusted payload input path contains a symlink or junction."
            )
    try:
        resolved_parent = parent.resolve(strict=True)
        resolved = lexical.resolve(strict=True)
    except OSError:
        raise PayloadBuildError(
            missing or f"Required trusted input is missing: {lexical.name}"
        ) from None
    if not resolved.is_file() \
            or not plan_choices.same_place(resolved.parent, resolved_parent) \
            or below(resolved) is None:
        raise PayloadBuildError(
            f"A trusted payload input is outside its canonical folder: {lexical.name}"
        )
    return resolved


def _harmonization_output_root(survey: Path) -> Path:
    """Resolve the canonical output root without following writable links.

    CHANGED (2026-10-18, dataset record): the root is inside the survey by
    file identity or the plain text of the paths (plan_choices.part_below)."""
    root = Path(plan_choices.plan_file(survey)).parent.absolute()
    relative = plan_choices.part_below(root, survey)
    if relative is None:
        raise PayloadBuildError(
            "The survey's Work/harmonization folder is outside the survey."
        )
    current = root.parents[len(relative.parts) - 1] if relative.parts else root
    for part in relative.parts:
        current = current / part
        if current.exists() and _link_like(current):
            raise PayloadBuildError(
                "Work/harmonization cannot use a symlink or junction."
            )
    if not _within(root.resolve(strict=False), survey.resolve()):
        raise PayloadBuildError(
            "The survey's Work/harmonization folder leaves the survey."
        )
    return root


def _assert_output_path(path: Path, root: Path) -> None:
    root = root.absolute()
    path = path.absolute()
    try:
        relative = path.relative_to(root)
    except ValueError:
        raise PayloadBuildError(
            "A payload output is outside Work/harmonization."
        ) from None
    if _link_like(root):
        raise PayloadBuildError(
            "Work/harmonization cannot use a symlink or junction."
        )
    current = root
    for part in relative.parts:
        current = current / part
        if current.exists() and _link_like(current):
            raise PayloadBuildError(
                "A payload output path contains a symlink or junction."
            )
    if not _within(path.resolve(strict=False), root.resolve(strict=False)):
        raise PayloadBuildError(
            "A payload output resolves outside Work/harmonization."
        )


def _artifact_record(data: bytes) -> dict[str, Any]:
    return {"sha256": _sha256(data), "size": len(data)}


def _same_revision(folder: Path, artifacts: Mapping[str, bytes]) -> bool:
    if not folder.is_dir():
        return False
    for ref, data in artifacts.items():
        try:
            if (folder / ref).read_bytes() != data:
                return False
        except OSError:
            return False
    return True


def _publish(payload_root: Path, artifacts: Mapping[str, bytes],
             manifest: Mapping[str, Any], manifest_bytes: bytes,
             *, output_root: Path, pointer: str = CURRENT_NAME) -> Path:
    revision = str(manifest["revision"])
    _assert_output_path(payload_root, output_root)
    payload_root.mkdir(parents=True, exist_ok=True)
    _assert_output_path(payload_root, output_root)
    stage = Path(tempfile.mkdtemp(prefix=f".{revision}.tmp-", dir=payload_root))
    final = payload_root / revision
    try:
        _assert_output_path(stage, output_root)
        _assert_output_path(final, output_root)
        for ref, data in artifacts.items():
            _write_file(stage / ref, data)
        _write_file(stage / MANIFEST_NAME, manifest_bytes)
        if final.exists():
            existing = {**artifacts, MANIFEST_NAME: manifest_bytes}
            if not _same_revision(final, existing):
                raise PayloadBuildError(
                    "An existing payload revision does not match its content address."
                )
        else:
            _assert_output_path(final, output_root)
            # CHANGED (2026-10-20, held folder): file_retry.rename says
            # "move" now; the publish of a revision keeps "create".
            file_retry.rename(stage, final, action="create")
        current = {
            "schema_version": SCHEMA_VERSION,
            "revision": revision,
            "manifest_ref": f"{revision}/{MANIFEST_NAME}",
            "manifest_sha256": _sha256(manifest_bytes),
        }
        current_bytes = _json_bytes(current)
        _assert_output_path(payload_root / pointer, output_root)
        fd, temporary_name = tempfile.mkstemp(prefix=".current.tmp-", dir=payload_root)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(current_bytes)
                handle.flush()
                os.fsync(handle.fileno())
            _assert_output_path(payload_root / pointer, output_root)
            file_retry.replace(temporary_name, payload_root / pointer)
        finally:
            file_retry.remove(temporary_name)
        return final
    finally:
        if stage.exists():
            shutil.rmtree(stage, ignore_errors=True)


def _build_result(root: Path, revision: str, shared: Mapping[str, Any],
                  *, dataset_path: Path | None = None,
                  dataset_stat: plan_choices.FileStatSignature | None = None,
                  profile: str | None = None,
                  ) -> PayloadBuild:
    task_paths = {
        variable: root / "tasks" / f"{variable}.json"
        for variable in shared["assigned_variables"]
    }
    return PayloadBuild(
        revision=revision,
        root=root,
        shared_path=root / SHARED_NAME,
        categorical_profiles_path=root / CATEGORIES_NAME,
        reviewed_labels_path=root / REVIEWED_LABELS_NAME,
        task_paths=task_paths,
        input_revision=dict(shared["input_revision"]),
        available_columns=tuple(column["variable"] for column in shared["columns"]),
        dataset_path=dataset_path,
        dataset_stat=dataset_stat,
        profile=profile,
    )


def build_and_persist_payload(
    survey_dir: Path | str,
    *,
    section: str,
    assigned_variables: Sequence[str],
    approved_dependencies: Mapping[str, Mapping[str, Any]] | None = None,
    confirmation: plan_choices.DatasetConfirmation | None = None,
    on_read: Any = None,
    deferred_dependencies: Sequence[str] = (),
) -> PayloadBuild:
    """Build, validate and atomically publish one section payload revision.

    CHANGED (2026-10-20, saved profile): the profile of the dataset comes
    from ``_dataset_profile``, so an unchanged dataset is not read again.
    ``on_read`` is called just before a full read of the dataset.

    CHANGED (2026-10-26, cards at the end): ``deferred_dependencies`` names
    the variables of earlier agents with no decision yet (the whole run).
    The shared payload lists them, and each task gets
    the tier 1 sentence about a draft parent. With no names, the bytes do
    not change. A name that is approved or assigned is refused."""
    section = str(section).upper()
    if not _SECTION.fullmatch(section):
        raise PayloadBuildError("The section code is invalid.")
    variables = tuple(dict.fromkeys(str(item) for item in assigned_variables))
    if not variables or any(not item for item in variables):
        raise PayloadBuildError("At least one non-empty assigned variable is required.")
    deferred = tuple(dict.fromkeys(str(item) for item in deferred_dependencies))
    if any(not item or item in variables or item in (approved_dependencies or {})
           for item in deferred):
        raise PayloadBuildError(
            "A deferred dependency must be a variable with no approval and no task "
            "in this payload.")
    inputs = _assembly_inputs(survey_dir, confirmation)

    # CHANGED (2026-10-20, saved profile): the row key and the period keys
    # come before the profile, because the saved profile is kept for them.
    row_key = _plan_row_key(inputs.plan)
    period_keys = period_key_columns(prep_master_records(inputs.survey), row_key)
    facts, profile_columns, profile_categories, dataset_stat, profile = \
        _dataset_profile(inputs, row_key=row_key, period_keys=period_keys,
                         on_read=on_read)
    inputs = replace(inputs, dataset_stat=dataset_stat)
    scope = _scope_from_facts(facts, inputs.plan, row_key)
    # CHANGED (2026-10-01, B3, R4): the period keys of prep go into the scope
    # only when there is one, so an old payload stays valid.
    if period_keys:
        scope["period_keys"] = period_keys
    if "lstatus" in variables and scope["row_unit"] not in {"person", "person_period"}:
        raise PayloadBuildError("lstatus requires a person or person-period assembly.")
    final_columns = [str(name) for name in facts["columns"]]
    reviewed_document, lineage = _reviewed_label_inputs(inputs, final_columns)
    survey_id = str(inputs.plan.get("survey") or inputs.survey.name)
    if reviewed_document.get("survey_id") != survey_id:
        raise PayloadBuildError(
            "The reviewed labels and assembly plan name different surveys."
        )
    try:
        string_assessments = {
            str(name): label_overlay.reviewed_code_assessment(
                reviewed_document, lineage, str(name), "string"
            )
            for name in final_columns
        }
        numeric_assessments = {
            str(name): label_overlay.reviewed_code_assessment(
                reviewed_document, lineage, str(name), "numeric"
            )
            for name in final_columns
        }
        reviewed_label_issues = {
            name: sorted(set(assessment["issues"])
                         | set(numeric_assessments[name]["issues"]))
            for name, assessment in string_assessments.items()
        }
    except label_overlay.LabelOverlayError as error:
        raise PayloadBuildError(
            f"The reviewed-label overlay is invalid ({type(error).__name__})."
        ) from None
    columns = profile_columns
    category_columns = _with_label_issues(profile_categories, reviewed_label_issues)
    try:
        columns, category_columns = label_overlay.apply_reviewed_labels(
            columns, category_columns, reviewed_document, lineage
        )
    except label_overlay.LabelOverlayError as error:
        raise PayloadBuildError(
            f"The reviewed-label overlay is invalid ({type(error).__name__})."
        ) from None
    _validate("reviewed", reviewed_document)
    reviewed_bytes = _json_bytes(reviewed_document)

    categories_payload = {
        "schema_version": PROFILE_SCHEMA_VERSION,
        "survey_id": survey_id,
        "input_revision": inputs.input_revision,
        "columns": category_columns,
    }
    _validate("categories", categories_payload)
    categories_bytes = _json_bytes(categories_payload)

    # CHANGED (2026-10-27, check audit): the payload leaves an unreadable
    # questionnaire PDF out with no switch, so the build and the load agree.
    questionnaires = questionnaire_manifest(inputs.survey, leave_out=True)
    categories_sha = _sha256(categories_bytes)
    reviewed_labels_sha = _sha256(reviewed_bytes)
    assembly = _assembly_summary(inputs.plan)
    dependencies = _approved_dependencies(
        approved_dependencies,
        survey_id=survey_id,
        input_revision=inputs.input_revision,
    )
    shared = _shared_payload(
        inputs=inputs,
        section=section,
        variables=variables,
        scope=scope,
        columns=columns,
        categories_sha=categories_sha,
        reviewed_labels_sha=reviewed_labels_sha,
        questionnaires=questionnaires,
        dependencies=dependencies,
        assembly=assembly,
    )
    if deferred:
        shared["deferred_dependencies"] = list(deferred)
    _validate("shared", shared)
    shared_bytes = _json_bytes(shared)
    shared_sha = _sha256(shared_bytes)

    artifacts: dict[str, bytes] = {
        SHARED_NAME: shared_bytes,
        CATEGORIES_NAME: categories_bytes,
        REVIEWED_LABELS_NAME: reviewed_bytes,
    }
    for variable in variables:
        contract, output = _schema_packet(variable)
        task = _task_payload(
            survey_id=survey_id,
            section=section,
            variable=variable,
            input_revision=inputs.input_revision,
            shared_sha=shared_sha,
            contract=contract,
            output=output,
            dependencies=dependencies,
            has_questionnaires=bool(questionnaires.get("documents")
                                    or questionnaires.get("files")),
            deferred=bool(deferred),
        )
        _validate("task", task)
        artifacts[f"tasks/{variable}.json"] = _json_bytes(task)

    inputs = replace(
        inputs,
        dataset_stat=_verify_inputs_unchanged(inputs, reviewed_document),
    )
    artifact_records = {
        ref: _artifact_record(data) for ref, data in sorted(artifacts.items())
    }
    revision = _sha256(_canonical_bytes(artifact_records))
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "revision": revision,
        "artifacts": artifact_records,
    }
    _validate("manifest", manifest)
    manifest_bytes = _json_bytes(manifest)
    output_root = _harmonization_output_root(inputs.survey)
    payload_root = output_root / PAYLOAD_FOLDER
    root = _publish(
        payload_root, artifacts, manifest, manifest_bytes,
        output_root=output_root, pointer=current_name(section),
    )
    return _build_result(
        root, revision, shared,
        dataset_path=inputs.dataset,
        dataset_stat=inputs.dataset_stat,
        profile=profile,
    )


def build_and_persist_lstatus_payload(
    survey_dir: Path | str,
    *,
    approved_dependencies: Mapping[str, Mapping[str, Any]] | None = None,
    confirmation: plan_choices.DatasetConfirmation | None = None,
) -> PayloadBuild:
    """The first specialist pilot: one LAB task, ``lstatus``.

    CHANGED (2026-10-05, option B): the run no longer builds this payload.
    lstatus is a task of the LS payload. The function stays for the tests
    that make the saved work of before, and for the payload checks that
    need one small payload."""
    return build_and_persist_payload(
        survey_dir,
        section="LAB",
        assigned_variables=("lstatus",),
        approved_dependencies=approved_dependencies,
        confirmation=confirmation,
    )


def _read_artifact(path: Path, expected: Mapping[str, Any]) -> bytes:
    try:
        data = path.read_bytes()
    except OSError:
        raise PayloadBuildError(f"A payload artifact is missing: {path.name}") from None
    if len(data) != expected.get("size") or _sha256(data) != expected.get("sha256"):
        raise PayloadBuildError(f"A payload artifact changed: {path.name}")
    return data


def _decode_artifact(data: bytes, label: str) -> dict[str, Any]:
    """Decode one manifest-verified JSON object with a bounded error."""
    try:
        value = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise PayloadBuildError(f"The {label} artifact is not valid JSON.") from None
    if not isinstance(value, dict):
        raise PayloadBuildError(f"The {label} artifact is not a JSON object.")
    return value


def _confined_artifact(root: Path, ref: Any) -> Path:
    """Resolve one manifest reference below its immutable revision root."""
    if not isinstance(ref, str) or not ref or "\\" in ref:
        raise PayloadBuildError("A payload manifest has an invalid artifact reference.")
    pure = PurePosixPath(ref)
    if pure.is_absolute() or ".." in pure.parts or "." in pure.parts:
        raise PayloadBuildError("A payload manifest has an unsafe artifact reference.")
    candidate = (root / Path(*pure.parts)).resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError:
        raise PayloadBuildError(
            "A payload artifact reference leaves its revision folder."
        ) from None
    return candidate


def _confined_repo_ref(ref: Any) -> Path:
    """Resolve a generated contract/schema reference inside this repository."""
    if not isinstance(ref, str) or not ref or "\\" in ref:
        raise PayloadBuildError("A task has an invalid repository reference.")
    pure = PurePosixPath(ref)
    if pure.is_absolute() or ".." in pure.parts or "." in pure.parts:
        raise PayloadBuildError("A task has an unsafe repository reference.")
    try:
        candidate = (REPO / Path(*pure.parts)).resolve(strict=True)
        candidate.relative_to(REPO.resolve(strict=True))
    except (OSError, ValueError):
        raise PayloadBuildError("A task repository reference leaves this repository.") from None
    return candidate


def load_verified_payload_records(
    payload: PayloadBuild,
    variables: Sequence[str],
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """Reload selected model inputs through their saved payload manifest.

    A model session can last long enough for files on disk to change.  The
    session therefore must not reopen ``shared-section.json`` or a task file
    directly after the model answers.  This narrow loader rechecks the
    content-addressed manifest and the exact bytes of the selected artifacts,
    then returns the decoded in-memory objects.  It deliberately does not
    inspect or hash ``assembled.dta``; that file has a separate in-process
    confirmation and stat check at execution time.
    """
    if (not isinstance(payload, PayloadBuild)
            or not isinstance(payload.revision, str)
            or not _SHA256.fullmatch(payload.revision)):
        raise PayloadBuildError("The payload has no valid revision identity.")
    selected = tuple(dict.fromkeys(str(item) for item in variables))
    if not selected or any(not item for item in selected):
        raise PayloadBuildError("At least one variable task must be selected.")

    root = Path(payload.root).absolute()
    manifest_path = root / MANIFEST_NAME
    if _link_like(root) or _link_like(manifest_path):
        raise PayloadBuildError("The payload revision cannot use a link.")
    manifest, _ = _load_json_bytes(manifest_path)
    _validate("manifest", manifest)
    artifacts = manifest.get("artifacts")
    if (manifest.get("revision") != payload.revision
            or not isinstance(artifacts, Mapping)
            or _sha256(_canonical_bytes(artifacts)) != payload.revision):
        raise PayloadBuildError("The payload manifest identity does not match.")

    expected_shared = (root / SHARED_NAME).absolute()
    if Path(payload.shared_path).absolute() != expected_shared:
        raise PayloadBuildError("The payload shared artifact path is inconsistent.")
    shared_identity = artifacts.get(SHARED_NAME)
    if not isinstance(shared_identity, Mapping):
        raise PayloadBuildError("The payload manifest is missing the shared artifact.")
    shared = _decode_artifact(
        _read_artifact(_confined_artifact(root, SHARED_NAME), shared_identity),
        "shared payload",
    )
    if shared.get("input_revision") != payload.input_revision:
        raise PayloadBuildError("The shared artifact belongs to another input revision.")

    tasks: dict[str, dict[str, Any]] = {}
    shared_sha = shared_identity.get("sha256")
    for variable in selected:
        ref = f"tasks/{variable}.json"
        expected_path = (root / "tasks" / f"{variable}.json").absolute()
        task_path = payload.task_paths.get(variable)
        if task_path is None or Path(task_path).absolute() != expected_path:
            raise PayloadBuildError(
                f"The payload has no consistent task path for {variable}."
            )
        identity = artifacts.get(ref)
        if not isinstance(identity, Mapping):
            raise PayloadBuildError(f"The payload manifest is missing {ref}.")
        task = _decode_artifact(
            _read_artifact(_confined_artifact(root, ref), identity),
            f"{variable} task",
        )
        if (task.get("variable") != variable
                or task.get("input_revision") != payload.input_revision
                or task.get("shared_payload") != {
                    "ref": SHARED_NAME,
                    "sha256": shared_sha,
                }):
            raise PayloadBuildError(
                f"The {variable} task does not match its shared payload."
            )
        tasks[variable] = task
    return shared, tasks


def saved_shared_payload(survey_dir: Path | str,
                         section: str) -> tuple[str, dict[str, Any]] | None:
    """The revision and the shared payload that the saved pointer of one
    section names, after the manifest check, or None.

    Added (2026-10-05, option B). questionnaire_extract reads the LAB payload
    of before with it, to use its saved extract for the LS payload. The
    function checks the pointer, the manifest identity and the bytes of the
    shared artifact, as load_current_payload does. It does not check the
    assembly, the labels, the questionnaires or the tasks, so a payload that
    is stale for its tasks still gives its shared part. No pointer, and any
    error, gives None. It writes nothing."""
    try:
        survey = Path(survey_dir).resolve()
        output_root = _harmonization_output_root(survey)
        payload_root = output_root / PAYLOAD_FOLDER
        pointer_path = payload_root / current_name(section)
        _assert_output_path(payload_root, output_root)
        _assert_output_path(pointer_path, output_root)
        if not pointer_path.is_file():
            return None
        current, _ = _load_json_bytes(pointer_path)
        revision = current.get("revision")
        if not isinstance(revision, str) or not _SHA256.fullmatch(revision) \
                or current.get("manifest_ref") != f"{revision}/{MANIFEST_NAME}":
            return None
        root = (payload_root / revision).resolve()
        root.relative_to(payload_root.resolve())
        manifest, manifest_bytes = _load_json_bytes(root / MANIFEST_NAME)
        artifacts = manifest.get("artifacts")
        if current.get("manifest_sha256") != _sha256(manifest_bytes) \
                or manifest.get("revision") != revision \
                or not isinstance(artifacts, Mapping) \
                or _sha256(_canonical_bytes(artifacts)) != revision \
                or not isinstance(artifacts.get(SHARED_NAME), Mapping):
            return None
        shared = _decode_artifact(
            _read_artifact(_confined_artifact(root, SHARED_NAME),
                           artifacts[SHARED_NAME]), "shared payload")
        if shared.get("section") != str(section).upper():
            return None
    except (PayloadBuildError, OSError, ValueError, TypeError, KeyError):
        return None
    return revision, shared


def saved_payload_parts(survey_dir: Path | str, section: str
                        ) -> tuple[str, dict[str, Any], dict[str, Any],
                                   dict[str, dict[str, Any]]] | None:
    """The revision, the shared payload, the reviewed labels and the tasks
    that the saved pointer of one section names, or None.

    Added (2026-10-16, resume change). resume_change names the exact change
    of a stale payload with it. The checks are those of
    saved_shared_payload: the pointer, the manifest identity and the bytes
    of each artifact. It does not check the assembly, the labels, the
    questionnaires or the contracts, because those are the changes that it
    names. No pointer, and any error, gives None. It writes nothing."""
    held = saved_shared_payload(survey_dir, section)
    if held is None:
        return None
    revision, shared = held
    try:
        survey = Path(survey_dir).resolve()
        payload_root = _harmonization_output_root(survey) / PAYLOAD_FOLDER
        root = (payload_root / revision).resolve()
        root.relative_to(payload_root.resolve())
        manifest, _bytes = _load_json_bytes(root / MANIFEST_NAME)
        artifacts = manifest["artifacts"]
        reviewed = _decode_artifact(
            _read_artifact(_confined_artifact(root, REVIEWED_LABELS_NAME),
                           artifacts[REVIEWED_LABELS_NAME]), "reviewed labels")
        tasks: dict[str, dict[str, Any]] = {}
        for variable in shared.get("assigned_variables") or []:
            ref = f"tasks/{variable}.json"
            tasks[str(variable)] = _decode_artifact(
                _read_artifact(_confined_artifact(root, ref), artifacts[ref]),
                "variable task")
    except (PayloadBuildError, OSError, ValueError, TypeError, KeyError):
        return None
    return revision, shared, reviewed, tasks


def rules_changed(tasks: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """The variables of saved tasks whose GLD contract or output schema
    changed after the payload was built, in the order of ``tasks``.

    Added (2026-10-16, resume change). It is the check of the cause "code"
    of load_current_payload, for every task: that check stops at the first
    task. A task that cannot be read counts as changed."""
    changed: list[str] = []
    for variable, task in tasks.items():
        try:
            contract_ref = _confined_repo_ref(task["contract"]["ref"])
            output_ref = _confined_repo_ref(task["output"]["ref"])
            same = (_fingerprint(contract_ref)[1] == task["contract"]["sha256"]
                    and _fingerprint(output_ref)[1] == task["output"]["sha256"])
        except (PayloadBuildError, OSError, KeyError, TypeError):
            same = False
        if not same:
            changed.append(str(variable))
    return changed


@dataclass(frozen=True)
class AssemblyFacts:
    """The assembled dataset of harmonization-prep now (Added 2026-10-16,
    resume change): its input revision, the row count and the time of the
    last saved Stata run of the assembly plan. A fact that the plan does not
    hold is None."""

    input_revision: InputRevision
    rows: int | None
    at_utc: str | None


def assembly_facts(
    survey_dir: Path | str,
    confirmation: plan_choices.DatasetConfirmation | None = None,
) -> AssemblyFacts:
    """The facts of the confirmed assembled dataset, with the checks of
    _assembly_inputs. A dataset that cannot be confirmed raises
    PayloadBuildError. Added (2026-10-16, resume change). It writes
    nothing."""
    inputs = _assembly_inputs(survey_dir, confirmation)
    plan = inputs.plan
    stata = plan.get("stata") if isinstance(plan.get("stata"), Mapping) else {}
    final_run = stata.get("final_run") if isinstance(stata.get("final_run"), Mapping) \
        else {}
    final = final_run.get("final") if isinstance(final_run.get("final"), Mapping) \
        else {}
    rows = final.get("rows")
    at_utc = final_run.get("at_utc") or plan.get("assembled_at_utc")
    return AssemblyFacts(
        inputs.input_revision,
        int(rows) if isinstance(rows, int) and not isinstance(rows, bool) else None,
        at_utc if isinstance(at_utc, str) and at_utc else None)


def no_join_flag(survey_dir: Path | str) -> str:
    """The one flag line for the start of a harmonization run whose
    assembled.dta leaves datasets out with no join, or "".

    Added (2026-10-30, datasets left out with no join). It reads
    assembly-plan.json of prep and writes nothing. A plan that is not
    assembled, or that cannot be read, gives "": the payload build then
    stops with its own reason."""
    try:
        import assembly  # noqa: PLC0415
        import prep_paths  # noqa: PLC0415

        survey = Path(survey_dir).resolve()
        prep = _harmonization_output_root(survey).parent \
            / prep_paths.PREP_DIRNAME
        plan, _ = _load_json_bytes(prep / "assembly-plan.json")
    except (ImportError, PayloadBuildError, OSError, ValueError):
        return ""
    if plan.get("status") != "assembled":
        return ""
    return assembly.no_join_flag(plan)


def load_current_payload(
    survey_dir: Path | str,
    *,
    confirmation: plan_choices.DatasetConfirmation | None = None,
    section: str = POINTER_SECTION,
) -> PayloadBuild:
    """Load a complete current revision and reject a stale assembly binding.

    ``section`` names the pointer to read. A pointer whose shared
    payload names another section is refused.
    """
    section = str(section).upper()
    pointer = current_name(section)
    survey = Path(survey_dir).resolve()
    output_root = _harmonization_output_root(survey)
    payload_root = output_root / PAYLOAD_FOLDER
    _assert_output_path(payload_root, output_root)
    _assert_output_path(payload_root / pointer, output_root)
    current, _ = _load_json_bytes(payload_root / pointer)
    revision = current.get("revision")
    if not isinstance(revision, str) or not _SHA256.fullmatch(revision):
        raise PayloadBuildError("current.json has no valid payload revision.")
    if current.get("manifest_ref") != f"{revision}/{MANIFEST_NAME}":
        raise PayloadBuildError("current.json has an unsafe payload manifest reference.")
    root = (payload_root / revision).resolve()
    try:
        root.relative_to(payload_root.resolve())
    except ValueError:
        raise PayloadBuildError("current.json points outside the payload folder.") from None
    manifest, manifest_bytes = _load_json_bytes(root / MANIFEST_NAME)
    if current.get("manifest_sha256") != _sha256(manifest_bytes) \
            or manifest.get("revision") != revision:
        raise PayloadBuildError("The current payload manifest identity does not match.")
    _validate_saved("manifest", manifest)
    artifacts = manifest["artifacts"]
    if _sha256(_canonical_bytes(artifacts)) != revision:
        raise PayloadBuildError("The payload revision does not match its artifacts.")
    loaded: dict[str, bytes] = {}
    for ref, identity in artifacts.items():
        loaded[ref] = _read_artifact(_confined_artifact(root, ref), identity)
    for ref in (SHARED_NAME, CATEGORIES_NAME, REVIEWED_LABELS_NAME):
        if ref not in loaded:
            raise PayloadBuildError(f"The current payload is missing {ref}.")
    shared = _decode_artifact(loaded[SHARED_NAME], "shared payload")
    categories = _decode_artifact(
        loaded[CATEGORIES_NAME], "categorical profiles"
    )
    reviewed = _decode_artifact(
        loaded[REVIEWED_LABELS_NAME], "reviewed labels"
    )
    _validate_saved("shared", shared)
    _validate_saved("categories", categories)
    _validate_saved("reviewed", reviewed)
    if shared.get("section") != section:
        raise PayloadBuildError(
            f"The current {section} payload belongs to another section.")

    category_pointer = shared["categorical_profiles"]
    if category_pointer != {
        "ref": CATEGORIES_NAME,
        "sha256": artifacts[CATEGORIES_NAME]["sha256"],
    }:
        raise PayloadBuildError(
            "The shared payload does not identify its categorical profiles."
        )
    reviewed_pointer = shared["reviewed_labels"]
    if reviewed_pointer != {
        "ref": REVIEWED_LABELS_NAME,
        "sha256": artifacts[REVIEWED_LABELS_NAME]["sha256"],
    }:
        raise PayloadBuildError(
            "The shared payload does not identify its reviewed labels."
        )
    if categories.get("survey_id") != shared["survey"]["id"] \
            or categories.get("input_revision") != shared["input_revision"]:
        raise PayloadBuildError(
            "The categorical profiles belong to a different survey or input revision."
        )
    if reviewed.get("survey_id") != shared["survey"]["id"]:
        raise PayloadBuildError(
            "The reviewed labels belong to a different survey."
        )
    validated_dependencies = _approved_dependencies(
        shared["approved_dependencies"],
        survey_id=shared["survey"]["id"],
        input_revision=shared["input_revision"],
    )
    if validated_dependencies != shared["approved_dependencies"]:
        raise PayloadBuildError(
            "The shared payload dependency identities are not canonical."
        )

    # CHANGED (2026-10-01, B4a item 3): the causes of a stale payload.
    try:
        current_inputs = _assembly_inputs(survey, confirmation)
    except PayloadBuildError as error:
        raise PayloadBuildError(str(error), cause="assembly") from None
    if shared.get("input_revision") != current_inputs.input_revision:
        raise PayloadBuildError(
            "The current payload belongs to a different assembly revision.",
            cause="assembly")
    if reviewed.get("status") == "missing":
        # An immutable payload with an empty overlay stays usable even when an
        # external workbook is locked, stale or malformed.  If a valid ready
        # workbook has since appeared, reject this old payload so the caller
        # rebuilds it and gains the newly verified labels.
        try:
            current_reviewed = reviewed_labels.build_artifact(survey)
            if current_reviewed.get("status") == "ready":
                _verified_reviewed_label_lineage(
                    current_inputs,
                    current_reviewed,
                    [str(column["variable"])
                     for column in shared.get("columns") or []],
                )
        except Exception:
            current_reviewed = None
        if isinstance(current_reviewed, Mapping) \
                and current_reviewed.get("status") == "ready":
            raise PayloadBuildError(
                "Verified reviewed labels became available after this payload was built.",
                cause="labels")
    else:
        try:
            published_path = reviewed_labels.artifact_path(survey)
            published_path = _assert_trusted_input_file(
                published_path, survey, direct_parent=published_path.parent
            )
            published_reviewed = reviewed_labels.load_artifact(published_path)
            workbook = reviewed_labels.source_workbook(survey, reviewed)
            if workbook is not None:
                workbook = _assert_trusted_input_file(
                    workbook, survey, direct_parent=workbook.parent
                )
            current_reviewed = reviewed_labels.build_artifact(
                survey, workbook_path=workbook
            )
        except Exception as error:
            raise PayloadBuildError(
                "The reviewed-label source or artifact is no longer readable "
                f"({type(error).__name__}).", cause="labels"
            ) from None
        if published_reviewed != reviewed or current_reviewed != reviewed:
            raise PayloadBuildError(
                "The reviewed labels changed after this payload was built.",
                cause="labels")
    expected_tasks = {f"tasks/{variable}.json" for variable in shared["assigned_variables"]}
    expected_artifacts = {
        SHARED_NAME, CATEGORIES_NAME, REVIEWED_LABELS_NAME, *expected_tasks,
    }
    if set(loaded) != expected_artifacts:
        raise PayloadBuildError(
            "The current payload artifact set does not match its assigned variables."
        )
    shared_sha = artifacts[SHARED_NAME]["sha256"]
    for ref in expected_tasks:
        task = _decode_artifact(loaded[ref], "variable task")
        _validate_saved("task", task)
        variable = PurePosixPath(ref).stem
        if task.get("variable") != variable \
                or task.get("survey_id") != shared["survey"]["id"] \
                or task.get("section") != shared["section"] \
                or task.get("input_revision") != shared["input_revision"] \
                or task.get("approved_dependencies") != shared["approved_dependencies"] \
                or task.get("shared_payload") != {
                    "ref": SHARED_NAME, "sha256": shared_sha,
                }:
            raise PayloadBuildError(
                "A variable task does not match its shared payload."
            )
        contract_ref = _confined_repo_ref(task["contract"]["ref"])
        output_ref = _confined_repo_ref(task["output"]["ref"])
        if _fingerprint(contract_ref)[1] != task["contract"]["sha256"] \
                or _fingerprint(output_ref)[1] != task["output"]["sha256"]:
            raise PayloadBuildError(
                "A GLD contract or output schema changed after this payload.",
                cause="code")

    held_questionnaires = questionnaire_manifest(survey, leave_out=True)
    if held_questionnaires != shared["questionnaires"]:
        detail = questionnaire_change(shared["questionnaires"], held_questionnaires)
        raise PayloadBuildError(
            "The questionnaire set changed after this payload."
            + (f" ({detail})" if detail else ""),
            cause="questionnaires", detail=detail)
    # CHANGED (2026-10-01, B4a item 7): a load reads no crosswalk file.
    # A saved payload that holds a candidate was built before item 7, so
    # it no longer loads, and the run builds it again once. Owner,
    # 2026-10-01: "yes lets remove that".
    # CHANGED (2026-10-15, no plan labels): the text named no build of the
    # plan. It ended in "which wait for build D". Owner, 2026-10-15: "Please
    # make sure that nothing says (build D) or somethign int he runs".
    if shared["crosswalk_candidates"]:
        raise PayloadBuildError(
            "The current payload holds crosswalk candidates, which the run does "
            "not use now.",
            cause="format")
    # CHANGED (2026-10-01, B3, R4): a payload that assigns wave is stale when
    # the period keys of prep differ from its scope, so the run builds a new
    # payload that shows the period codes. The payloads of the other agents
    # stay current and keep their saved work.
    if "wave" in shared["assigned_variables"]:
        scope = shared["scope"]
        held = list(scope.get("period_keys") or [])
        if held != period_key_columns(prep_master_records(survey), scope["row_key"]):
            raise PayloadBuildError(
                "The period keys of prep changed after this payload.", cause="prep")
    return _build_result(
        root, revision, shared,
        dataset_path=current_inputs.dataset,
        dataset_stat=current_inputs.dataset_stat,
    )


__all__ = [
    "AssemblyFacts",
    "InputRevision",
    "PayloadBuild",
    "PayloadBuildError",
    "assembly_facts",
    "build_and_persist_lstatus_payload",
    "build_and_persist_payload",
    "current_name",
    "load_verified_payload_records",
    "load_current_payload",
    "no_join_flag",
    "rules_changed",
    "saved_payload_parts",
    "saved_shared_payload",
    "questionnaire_change",
]
