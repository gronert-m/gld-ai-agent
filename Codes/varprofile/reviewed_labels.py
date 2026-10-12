"""Publish accepted workbook labels as a small, auditable JSON artifact.

The harmonizer workbook remains the human review surface.  This module turns
its accepted label cells into a deterministic machine-readable overlay without
editing either the workbook or a Stata dataset.  It deliberately delegates
workbook parsing, identity checks, and freshness checks to
``workbook_metadata`` so there is only one interpretation of the workbook.

The published file contains labels and their provenance only.  Review notes,
cell examples, formulas, and absolute machine paths are never copied.
"""
from __future__ import annotations

import csv
import json
import hashlib
import io
import os
from pathlib import Path, PurePosixPath
import re
import tempfile
from typing import Any, Mapping

from jsonschema import Draft7Validator

import category_labels
import workbook_labels
import workbook_metadata


SCHEMA_VERSION = "1.2"
ARTIFACT_NAME = "reviewed-labels.json"
SCHEMA_PATH = Path(__file__).resolve().parent / "schemas" / "reviewed-labels.schema.json"

_PROVENANCE = {
    "raw": "source_data",
    "reviewed": "human_reviewed",
    "recovered (exact)": "exact_recovery",
    "proposed (sure)": "model_proposal_sure",
    "proposed (unsure)": "model_proposal_unsure",
}
_MANUAL_EDIT_PROVENANCE = {"missing"}
_UNRESOLVED_PROVENANCE = {"", "unknown"}
_WINDOWS_ABSOLUTE = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\)")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_BUILD_ID = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_WORKBOOK_SUFFIX = "_harmonizer_workbook.xlsx"
BUILD_MARKER_SHEET = "_gld_profile_build"
_MAX_RECEIPT_BYTES = 1024 * 1024
_MAX_PROFILE_ARTIFACT_BYTES = 256 * 1024 * 1024
_NO_SOURCE_LABEL = object()


class ReviewedLabelsError(ValueError):
    """The reviewed-label artifact cannot be built or validated safely."""


def _workbook_build_id(workbook: Path) -> str:
    """Read the reserved profiler-run marker embedded in ``workbook``."""
    import openpyxl

    try:
        book = openpyxl.load_workbook(
            workbook, read_only=True, data_only=False, keep_links=False
        )
        try:
            if BUILD_MARKER_SHEET not in book.sheetnames:
                raise ValueError
            sheet = book[BUILD_MARKER_SHEET]
            if sheet.sheet_state != "veryHidden":
                raise ValueError
            rows = list(sheet.iter_rows(
                min_row=1, max_row=4, min_col=1, max_col=2,
                values_only=True,
            ))
        finally:
            book.close()
        if rows[:1] != [("key", "value")]:
            raise ValueError
        pairs = rows[1:]
        while pairs and pairs[-1] == (None, None):
            pairs.pop()
        if len(pairs) != 2:
            raise ValueError
        values = {}
        for key, value in pairs:
            if not isinstance(key, str) or key in values:
                raise ValueError
            values[key] = value
        build_id = values.get("build_id")
        if (str(values.get("schema_version")) != "1"
                or not isinstance(build_id, str)
                or not _BUILD_ID.fullmatch(build_id)):
            raise ValueError
        return build_id
    except ReviewedLabelsError:
        raise
    except Exception:
        raise ReviewedLabelsError(
            "the reviewed-label workbook has no valid profile build marker"
        ) from None


def code_identity(value: Any, value_kind: str) -> str:
    """Return the profiler's canonical typed identity for a category code.

    Payload overlays must use this helper when matching an assembled value to
    the artifact.  In particular, numeric ``1`` and ``1.0`` intentionally
    share ``numeric:1e0``, while string ``"01"`` and ``"1"`` remain distinct.
    """
    return workbook_labels._identity.value_key(value, value_kind)


def artifact_path(survey: Path | str) -> Path:
    """Return the one reviewed-label artifact path for ``survey``.

    ``prep_workbook_folder`` already applies the survey-folder and newest GLD
    Work-folder rules used by harmonization-prep.  Deriving the sibling labels
    folder from it prevents a second, subtly different path convention.
    """
    workbook_folder = workbook_labels.prep_workbook_folder(survey)
    if workbook_folder is None:
        raise FileNotFoundError("the survey folder does not exist")
    prep_root = workbook_folder.parents[1]
    return prep_root / "labels" / ARTIFACT_NAME


def _link_like(path: Path) -> bool:
    junction = getattr(path, "is_junction", None)
    return path.is_symlink() or bool(junction and junction())


def _assert_confined_no_links(path: Path, survey: Path | str, *,
                              require_file: bool) -> Path:
    """Check a canonical survey path before any read, mkdir, or write."""
    root = Path(os.path.abspath(workbook_labels._survey_folder(survey)))
    lexical = Path(os.path.abspath(path))
    try:
        relative = lexical.relative_to(root)
    except ValueError:
        raise ReviewedLabelsError(
            "a reviewed-label path is outside the survey folder"
        ) from None
    current = root
    for part in relative.parts:
        current = current / part
        if _link_like(current):
            raise ReviewedLabelsError(
                "a reviewed-label path contains a symlink or junction"
            )
    try:
        resolved_root = root.resolve(strict=True)
        resolved = lexical.resolve(strict=require_file)
        resolved.relative_to(resolved_root)
    except (OSError, ValueError):
        raise ReviewedLabelsError(
            "a reviewed-label path leaves the survey folder or is missing"
        ) from None
    if require_file and not resolved.is_file():
        raise ReviewedLabelsError("the reviewed-label workbook is not a file")
    return lexical


def _active_path(path: Path, output_roots) -> Path:
    roots = tuple(Path(root) for root in output_roots)
    if len(roots) != 2:
        return path
    durable, active = (Path(os.path.abspath(root)) for root in roots)
    lexical = Path(os.path.abspath(path))
    try:
        relative = lexical.relative_to(durable)
    except ValueError:
        return lexical
    return active / relative


def _root_pair(output_roots) -> tuple[Path, Path] | None:
    roots = tuple(Path(os.path.abspath(root)) for root in output_roots)
    return (roots[0], roots[1]) if len(roots) == 2 else None


def _verified_root_pair(output_roots, survey: Path | str) \
        -> tuple[Path, Path] | None:
    """Return the durable/short pair only when both name one directory."""
    pair = _root_pair(output_roots)
    if pair is None:
        return None
    durable, active = pair
    _assert_confined_no_links(durable, survey, require_file=False)
    try:
        same = durable.is_dir() and active.is_dir() \
            and os.path.samefile(durable, active)
    except OSError:
        same = False
    if not same:
        raise ReviewedLabelsError(
            "the reviewed-label short root does not identify its durable root"
        )
    return pair


def _assert_active_alias_path(path: Path, active_root: Path, *,
                              require_file: bool) -> Path:
    """Confine a path below an owned short root, allowing the root alias."""
    lexical = Path(os.path.abspath(path))
    active_root = Path(os.path.abspath(active_root))
    try:
        relative = lexical.relative_to(active_root)
    except ValueError:
        raise ReviewedLabelsError(
            "a reviewed-label short path leaves its owned alias"
        ) from None
    current = active_root
    for part in relative.parts:
        current = current / part
        if _link_like(current):
            raise ReviewedLabelsError(
                "a reviewed-label short path contains a symlink or junction"
            )
    try:
        root_resolved = active_root.resolve(strict=True)
        resolved = lexical.resolve(strict=require_file)
        resolved.relative_to(root_resolved)
    except (OSError, ValueError):
        raise ReviewedLabelsError(
            "a reviewed-label short path leaves its owned alias or is missing"
        ) from None
    if require_file and not resolved.is_file():
        raise ReviewedLabelsError("the reviewed-label workbook is not a file")
    return lexical


def _durable_path(path: Path, output_roots) -> Path:
    roots = tuple(Path(root) for root in output_roots)
    if len(roots) != 2:
        return Path(os.path.abspath(path))
    durable, active = (Path(os.path.abspath(root)) for root in roots)
    lexical = Path(os.path.abspath(path))
    try:
        relative = lexical.relative_to(active)
    except ValueError:
        return lexical
    return durable / relative


def _workbook_for_read(survey: Path | str,
                       workbook_path: Path | str | None,
                       output_roots) -> tuple[Path | None, Path | None]:
    """Return active and durable spellings of one survey-confined workbook."""
    if workbook_path is None:
        durable = workbook_labels.prep_workbook_path(survey)
        if durable is None:
            return None, None
        active = _active_path(durable, output_roots)
        pair = _verified_root_pair(output_roots, survey)
        if pair is None:
            _assert_confined_no_links(durable, survey,
                                      require_file=durable.is_file())
        else:
            _assert_active_alias_path(
                active, pair[1], require_file=active.is_file()
            )
        if not active.is_file():
            return None, None
    else:
        active = Path(os.path.abspath(workbook_path))
        durable = _durable_path(active, output_roots)
        if not active.is_file():
            raise ReviewedLabelsError(
                "the reviewed-label workbook is missing"
            )
        pair = _verified_root_pair(output_roots, survey)
        if pair is None:
            _assert_confined_no_links(durable, survey,
                                      require_file=durable.is_file())
        else:
            _assert_active_alias_path(active, pair[1], require_file=True)
    if durable.is_file():
        try:
            if not os.path.samefile(active, durable):
                raise ReviewedLabelsError(
                    "the reviewed-label workbook alias names a different file"
                )
        except OSError:
            raise ReviewedLabelsError(
                "the reviewed-label workbook identity cannot be verified"
            ) from None
    return active, durable


def _verified_receipt_artifact(
        survey: Path | str,
        receipt: Path,
        durable_receipt: Path,
        relative: str,
        expected_sha256: str,
        output_roots,
) -> bytes:
    """Read one receipt-named artifact through the same confined root pair."""
    pure = PurePosixPath(relative)
    if (pure.is_absolute() or ".." in pure.parts or "\\" in relative
            or not pure.parts):
        raise ReviewedLabelsError("the profile receipt is malformed")
    active = receipt.parent.parent.joinpath(*pure.parts)
    durable = durable_receipt.parent.parent.joinpath(*pure.parts)
    pair = _verified_root_pair(output_roots, survey)
    if pair is None:
        _assert_confined_no_links(durable, survey, require_file=True)
        source = durable
    else:
        _assert_active_alias_path(active, pair[1], require_file=True)
        source = active
    if durable.is_file():
        try:
            if not os.path.samefile(source, durable):
                raise ReviewedLabelsError(
                    "a profile artifact alias names a different file"
                )
        except OSError:
            raise ReviewedLabelsError(
                "a profile artifact identity cannot be verified"
            ) from None
    try:
        before = source.stat()
        if before.st_size > _MAX_PROFILE_ARTIFACT_BYTES:
            raise ReviewedLabelsError("a profile source artifact is too large")
        raw = source.read_bytes()
        after = source.stat()
    except ReviewedLabelsError:
        raise
    except OSError:
        raise ReviewedLabelsError(
            "a profile source artifact could not be read safely"
        ) from None
    if ((before.st_size, before.st_mtime_ns)
            != (after.st_size, after.st_mtime_ns)
            or hashlib.sha256(raw).hexdigest() != expected_sha256):
        raise ReviewedLabelsError(
            "a profile source artifact is missing or changed"
        )
    return raw


def _profile_source_labels(
        survey: Path | str,
        receipt: Path,
        durable_receipt: Path,
        content: Mapping[str, Any],
        stub: str,
        build_id: str,
        input_names: set[str],
        output_roots,
) -> dict[tuple[str, str], dict[str, Any]]:
    """Load raw labels from the hash-bound CSVs produced by this build."""
    build_root = f"output/builds/{build_id}"
    workbook_key = f"output/{content['workbook']}"
    profile_key = (
        f"{build_root}/csv/{stub}_variable_profile_combined.csv"
    )
    categories_key = (
        f"{build_root}/categorical_csv/"
        f"{stub}_categorical_breakdown_combined.csv"
    )
    expected_keys = {
        workbook_key,
        profile_key,
        categories_key,
        f"{build_root}/candidate_csv/{stub}_gld_candidate_mapping.csv",
        f"{build_root}/candidate_xlsx/{stub}_gld_candidate_mapping.xlsx",
    }
    artifacts = content.get("artifacts")
    if (not isinstance(artifacts, Mapping) or set(artifacts) != expected_keys
            or any(not isinstance(value, str) or not _SHA256.fullmatch(value)
                   for value in artifacts.values())
            or artifacts.get(workbook_key) != content.get("workbook_sha256")):
        raise ReviewedLabelsError("the profile receipt is malformed")

    profile_raw = _verified_receipt_artifact(
        survey, receipt, durable_receipt, profile_key,
        artifacts[profile_key], output_roots,
    )
    categories_raw = _verified_receipt_artifact(
        survey, receipt, durable_receipt, categories_key,
        artifacts[categories_key], output_roots,
    )

    def reader(raw: bytes, required: set[str]):
        try:
            text = raw.decode("utf-8")
            parsed = csv.DictReader(io.StringIO(text, newline=""), strict=True)
            fields = parsed.fieldnames
            if (not fields or len(fields) != len(set(fields))
                    or not required.issubset(fields)):
                raise ValueError
            return parsed
        except (UnicodeDecodeError, csv.Error, TypeError, ValueError):
            raise ReviewedLabelsError(
                "a profile source artifact is malformed"
            ) from None

    result: dict[tuple[str, str], dict[str, Any]] = {}
    profiles = reader(
        profile_raw, {"source_dataset", "variable", "variable_label"}
    )
    try:
        for row in profiles:
            if None in row:
                raise ValueError
            dataset = _safe_dataset_ref(row["source_dataset"])
            variable = row["variable"]
            if not variable or dataset not in input_names:
                raise ValueError
            key = dataset, variable
            if key in result:
                raise ValueError
            result[key] = {
                "variable_label": row["variable_label"],
                "value_labels": {},
            }
        if {dataset for dataset, _ in result} != input_names:
            raise ValueError

        categories = reader(categories_raw, {
            "source_dataset", "variable", "raw_value", "value_label",
            "value_kind",
        })
        for row in categories:
            if None in row:
                raise ValueError
            key = (_safe_dataset_ref(row["source_dataset"]), row["variable"])
            if key not in result or row["value_kind"] not in {"numeric", "string"}:
                raise ValueError
            identity = code_identity(row["raw_value"], row["value_kind"])
            values = result[key]["value_labels"]
            if identity in values:
                raise ValueError
            values[identity] = row["value_label"]
    except (KeyError, TypeError, ValueError):
        raise ReviewedLabelsError(
            "a profile source artifact is malformed"
        ) from None
    return result


def _profile_build_revision(
        survey: Path | str,
        workbook: Path,
        durable_workbook: Path,
        snapshot: Mapping[str, Any],
        output_roots,
) -> tuple[dict[str, Any], dict[tuple[str, str], dict[str, Any]]]:
    """Bind reviewed labels to the profiler run that created the workbook.

    A human may legitimately edit the workbook after profiling, so the
    receipt's original workbook hash is not compared with the reviewed copy.
    The reviewed workbook has its own hash above.  The receipt supplies the
    raw input hashes that downstream payload construction must recheck.
    """
    if not workbook.name.endswith(_WORKBOOK_SUFFIX):
        raise ReviewedLabelsError(
            "the reviewed-label workbook has no matching profile receipt"
        )
    stub = workbook.name[:-len(_WORKBOOK_SUFFIX)]
    receipt = workbook.with_name(f"{stub}_build.json")
    durable_receipt = durable_workbook.with_name(f"{stub}_build.json")
    pair = _verified_root_pair(output_roots, survey)
    if pair is None:
        _assert_confined_no_links(
            durable_receipt, survey, require_file=True
        )
    else:
        _assert_active_alias_path(receipt, pair[1], require_file=True)
    if durable_receipt.is_file():
        try:
            if not os.path.samefile(receipt, durable_receipt):
                raise ReviewedLabelsError(
                    "the profile receipt alias names a different file"
                )
        except OSError:
            raise ReviewedLabelsError(
                "the profile receipt identity cannot be verified"
            ) from None
    try:
        before = receipt.stat()
        if before.st_size > _MAX_RECEIPT_BYTES:
            raise ReviewedLabelsError("the profile receipt is too large")
        raw = receipt.read_bytes()
        after = receipt.stat()
        if ((before.st_size, before.st_mtime_ns)
                != (after.st_size, after.st_mtime_ns)):
            raise ReviewedLabelsError(
                "the profile receipt changed while it was read"
            )
        content = json.loads(raw.decode("utf-8"))
    except ReviewedLabelsError:
        raise
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        raise ReviewedLabelsError(
            "the profile receipt could not be read safely"
        ) from None
    if not isinstance(content, Mapping):
        raise ReviewedLabelsError("the profile receipt is malformed")
    build_id = content.get("build_id")
    inputs = content.get("inputs")
    name_mapping_hashes = content.get("name_mapping_sha256")
    if (content.get("schema_version") != 2
            or content.get("state") != "complete"
            or not isinstance(build_id, str)
            or not _BUILD_ID.fullmatch(build_id)
            or content.get("workbook") != workbook.name
            or not isinstance(content.get("workbook_sha256"), str)
            or not _SHA256.fullmatch(content["workbook_sha256"])
            or not isinstance(inputs, list) or not inputs
            or not isinstance(name_mapping_hashes, Mapping)):
        raise ReviewedLabelsError("the profile receipt is malformed")
    if _workbook_build_id(workbook) != build_id:
        raise ReviewedLabelsError(
            "the profile receipt and workbook build identities do not match"
        )
    normalized_inputs = []
    seen = set()
    for item in inputs:
        if not isinstance(item, Mapping):
            raise ReviewedLabelsError("the profile receipt is malformed")
        name, digest = item.get("name"), item.get("sha256")
        if (not isinstance(name, str) or Path(name).name != name
                or not name or name in seen
                or not isinstance(digest, str)
                or not _SHA256.fullmatch(digest)):
            raise ReviewedLabelsError("the profile receipt is malformed")
        seen.add(name)
        normalized_inputs.append({"name": name, "sha256": digest})
    if set(name_mapping_hashes) != seen:
        raise ReviewedLabelsError("the profile receipt is malformed")
    normalized_name_mappings = {}
    for name in sorted(seen, key=str.casefold):
        digest = name_mapping_hashes[name]
        if digest is not None and (
                not isinstance(digest, str) or not _SHA256.fullmatch(digest)):
            raise ReviewedLabelsError("the profile receipt is malformed")
        normalized_name_mappings[name] = digest
    workbook_datasets = {
        str(entry.get("dataset") or "")
        for entry in snapshot.get("entries") or []
    }
    if workbook_datasets != seen:
        raise ReviewedLabelsError(
            "the profile receipt and workbook dataset inventory do not match"
        )
    source_labels = _profile_source_labels(
        survey,
        receipt,
        durable_receipt,
        content,
        stub,
        build_id,
        seen,
        output_roots,
    )
    root = Path(os.path.abspath(workbook_labels._survey_folder(survey)))
    try:
        ref = Path(os.path.abspath(durable_receipt)).relative_to(root).as_posix()
    except ValueError:
        raise ReviewedLabelsError(
            "the profile receipt is outside the survey folder"
        ) from None
    normalized_inputs.sort(key=lambda item: item["name"].casefold())
    revision = {
        "ref": ref,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "size": len(raw),
        "build_id": build_id,
        "inputs": normalized_inputs,
        "name_mapping_sha256": normalized_name_mappings,
    }
    return revision, source_labels


def source_workbook(survey: Path | str, document: Mapping[str, Any],
                    output_roots=()) -> Path | None:
    """Resolve the workbook revision named by a validated artifact."""
    validate_artifact(document)
    if document.get("status") == "missing":
        return None
    ref = document["input_revision"]["workbook"]["ref"]
    pure = PurePosixPath(ref)
    root = Path(os.path.abspath(workbook_labels._survey_folder(survey)))
    durable = root.joinpath(*pure.parts)
    _assert_confined_no_links(durable, survey, require_file=durable.is_file())
    active = _active_path(durable, output_roots)
    pair = _verified_root_pair(output_roots, survey)
    if pair is not None:
        _assert_active_alias_path(active, pair[1], require_file=True)
    if not active.is_file():
        raise ReviewedLabelsError("the reviewed-label workbook is missing")
    return active


def _normalized_text(value: object) -> str:
    return " ".join(str(value or "").split()).casefold()


def _normalized_provenance(label: Mapping[str, Any]) -> str | None:
    """Return the public provenance of one usable label.

    A nonblank cell still marked ``missing`` must have been filled after the
    profiler created that row, so it is a human review. A blank/unknown source
    is ambiguous in a legacy workbook and is omitted. The exporter never uses
    a general harmonizer approval as proof that this particular label was
    reviewed, and it never guesses provenance.
    """
    explicit_review = _normalized_text(
        label.get("explicit_label_review_status")
    )
    source = _normalized_text(label.get("label_source"))
    if (not label.get("label")
            or explicit_review in workbook_metadata.REJECTED
            or source in workbook_metadata.REJECTED):
        return None
    if explicit_review in workbook_metadata.APPROVED:
        return "human_reviewed"
    if source in _MANUAL_EDIT_PROVENANCE:
        return "human_reviewed"
    if source in _UNRESOLVED_PROVENANCE:
        return None
    return _PROVENANCE.get(source)


def _explicitly_rejected(label: Mapping[str, Any]) -> bool:
    """Whether the review surface explicitly vetoes this exact label cell."""
    return (
        _normalized_text(label.get("explicit_label_review_status"))
        in workbook_metadata.REJECTED
        or _normalized_text(label.get("label_source"))
        in workbook_metadata.REJECTED
    )


def _safe_dataset_ref(value: object) -> str:
    """Keep an exact relative dataset identity and reject machine paths."""
    text = str(value)
    if (not text or "\\" in text or text.startswith("/")
            or _WINDOWS_ABSOLUTE.match(text)):
        raise ReviewedLabelsError(
            "a workbook dataset identity is not a safe relative reference"
        )
    path = PurePosixPath(text)
    if path.is_absolute() or ".." in path.parts or any(
            not part or any(ord(character) < 32 for character in part)
            for part in path.parts):
        raise ReviewedLabelsError(
            "a workbook dataset identity is not a safe relative reference"
        )
    return text


def _label_value(
        label: Mapping[str, Any],
        source_label: object = _NO_SOURCE_LABEL,
) -> dict[str, str] | None:
    provenance = _normalized_provenance(label)
    if provenance is None:
        return None
    text = str(label["label"])
    if provenance == "source_data" and text != source_label:
        # The workbook cell changed while retaining its old ``raw`` marker.
        # The receipt-hashed profiler CSV is the source-of-record for what the
        # raw dataset actually supplied in this build.
        provenance = "human_reviewed"
    return {"text": text, "provenance": provenance}


def _variable_entry(
        entry: Mapping[str, Any],
        source_labels: Mapping[tuple[str, str], Mapping[str, Any]],
) -> dict[str, Any] | None:
    dataset = _safe_dataset_ref(entry["dataset"])
    variable = str(entry["variable"])
    source = source_labels.get((dataset, variable), {})
    variable_label = None
    variable_cell = {
        "label": entry.get("variable_label"),
        "label_source": entry.get("label_source"),
        "explicit_label_review_status": entry.get(
            "explicit_label_review_status"
        ),
    }
    variable_is_real = category_labels.is_real_variable_label(
        variable, entry.get("variable_label")
    )
    variable_rejected = _explicitly_rejected(variable_cell)
    if variable_is_real and not variable_rejected:
        variable_label = _label_value(variable_cell,
                                      source.get("variable_label",
                                                 _NO_SOURCE_LABEL))
    value_labels = []
    rejected_value_labels = []
    for category in entry.get("categories") or []:
        # A number or string repeated as its own label is still an unlabeled
        # code.  Publishing it here would make the harmonization payload say
        # that a gap had been reviewed when no meaning was supplied.
        if category_labels.is_value_as_label(
                category.get("code"), category.get("label")):
            continue
        identity = {
            "value_kind": category["value_kind"],
            "raw_value_text": str(category["code"]),
            "code_identity": category["code_identity"],
        }
        if _explicitly_rejected(category):
            rejected_value_labels.append(identity)
            continue
        label = _label_value(
            category,
            source.get("value_labels", {}).get(
                category["code_identity"], _NO_SOURCE_LABEL
            ),
        )
        if label is None:
            continue
        value_labels.append({**identity, **label})
    value_labels.sort(key=lambda item: (
        item["value_kind"], item["code_identity"], item["raw_value_text"]
    ))
    rejected_value_labels.sort(key=lambda item: (
        item["value_kind"], item["code_identity"], item["raw_value_text"]
    ))
    if (variable_label is None and not value_labels
            and not variable_rejected and not rejected_value_labels):
        return None
    result: dict[str, Any] = {
        "source_dataset": dataset,
        "source_variable": variable,
        "value_labels": value_labels,
    }
    if variable_label is not None:
        result["variable_label"] = variable_label
    if variable_rejected:
        result["variable_label_rejected"] = True
    if rejected_value_labels:
        result["rejected_value_labels"] = rejected_value_labels
    return result


def _schema() -> dict[str, Any]:
    with SCHEMA_PATH.open(encoding="utf-8") as handle:
        return json.load(handle)


def validate_artifact(document: Mapping[str, Any]) -> None:
    """Validate ``document`` against the strict public artifact schema."""
    errors = sorted(
        Draft7Validator(_schema()).iter_errors(document),
        key=lambda error: tuple(str(part) for part in error.absolute_path),
    )
    if errors:
        # jsonschema messages may include workbook label text.  Keep values out
        # of logs and user-facing error surfaces.
        raise ReviewedLabelsError("reviewed-label artifact failed schema validation")
    variable_keys: set[tuple[str, str]] = set()
    try:
        if document["status"] == "ready":
            workbook = document["input_revision"]["workbook"]
            workbook_ref = PurePosixPath(workbook["ref"])
            if workbook_ref.name != workbook["file"]:
                raise ReviewedLabelsError(
                    "reviewed-label artifact has inconsistent workbook identity"
                )
            profile_build = document["input_revision"]["profile_build"]
            if not workbook_ref.name.endswith(_WORKBOOK_SUFFIX):
                raise ReviewedLabelsError(
                    "reviewed-label artifact has inconsistent profile receipt identity"
                )
            stub = workbook_ref.name[:-len(_WORKBOOK_SUFFIX)]
            expected_receipt = workbook_ref.with_name(f"{stub}_build.json")
            if PurePosixPath(profile_build["ref"]) != expected_receipt:
                raise ReviewedLabelsError(
                    "reviewed-label artifact has inconsistent profile receipt identity"
                )
            input_names = [item["name"] for item in profile_build["inputs"]]
            if (len(input_names) != len(set(input_names))
                    or set(input_names) != set(profile_build["name_mapping_sha256"])):
                raise ReviewedLabelsError(
                    "reviewed-label artifact has inconsistent profile input identities"
                )
        for variable in document["variables"]:
            key = (variable["source_dataset"], variable["source_variable"])
            if key in variable_keys:
                raise ReviewedLabelsError(
                    "reviewed-label artifact has duplicate source identities"
                )
            variable_keys.add(key)
            variable_label = variable.get("variable_label")
            if variable_label is not None and not \
                    category_labels.is_real_variable_label(
                        variable["source_variable"], variable_label["text"]):
                raise ReviewedLabelsError(
                    "reviewed-label artifact contains a variable-name placeholder"
                )
            category_keys: set[str] = set()
            for category in variable["value_labels"]:
                identity = category["code_identity"]
                if identity in category_keys:
                    raise ReviewedLabelsError(
                        "reviewed-label artifact has duplicate category identities"
                    )
                category_keys.add(identity)
                if code_identity(category["raw_value_text"],
                                 category["value_kind"]) != identity:
                    raise ReviewedLabelsError(
                        "reviewed-label artifact has an inconsistent typed category identity"
                    )
                if category_labels.is_value_as_label(
                        category["raw_value_text"], category["text"]):
                    raise ReviewedLabelsError(
                        "reviewed-label artifact contains a category-code placeholder"
                    )
            rejected_keys: set[str] = set()
            for category in variable.get("rejected_value_labels") or []:
                identity = category["code_identity"]
                if identity in rejected_keys or identity in category_keys:
                    raise ReviewedLabelsError(
                        "reviewed-label artifact has duplicate category identities"
                    )
                rejected_keys.add(identity)
                if code_identity(category["raw_value_text"],
                                 category["value_kind"]) != identity:
                    raise ReviewedLabelsError(
                        "reviewed-label artifact has an inconsistent typed category identity"
                    )
    except ReviewedLabelsError:
        raise
    except (KeyError, TypeError, ValueError):
        # The JSON Schema normally catches these.  Keep this guard generic so
        # an invalid raw code cannot leak through an exception message.
        raise ReviewedLabelsError(
            "reviewed-label artifact failed semantic validation"
        ) from None


def build_artifact(
        survey: Path | str,
        workbook_path: Path | str | None = None,
        output_roots=(),
) -> dict[str, Any]:
    """Build, but do not write, the reviewed-label artifact for ``survey``."""
    workbook_path, durable_workbook = _workbook_for_read(
        survey, workbook_path, output_roots
    )
    snapshot = workbook_metadata.load_metadata(
        survey, workbook_path=workbook_path, output_roots=output_roots
    )
    workbook_metadata.assert_unchanged(snapshot)
    survey_id = workbook_labels._survey_folder(survey).name
    if snapshot["status"] == "missing":
        document: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "status": "missing",
            "survey_id": survey_id,
            "input_revision": None,
            "variables": [],
        }
    else:
        reference = workbook_metadata.metadata_reference(snapshot)
        root = Path(os.path.abspath(workbook_labels._survey_folder(survey)))
        if durable_workbook is None:
            raise ReviewedLabelsError(
                "the reviewed-label workbook identity is unavailable"
            )
        # Reject unsafe workbook identities before using them to interpret a
        # receipt or any receipt-bound profile artifact.
        for entry in snapshot.get("entries") or []:
            _safe_dataset_ref(entry.get("dataset"))
        try:
            workbook_ref = Path(os.path.abspath(durable_workbook)) \
                .relative_to(root).as_posix()
        except ValueError:
            raise ReviewedLabelsError(
                "the reviewed-label workbook is outside the survey folder"
            ) from None
        profile_build, source_labels = _profile_build_revision(
            survey,
            workbook_path,
            durable_workbook,
            snapshot,
            output_roots,
        )
        variables = []
        for entry in snapshot["entries"]:
            item = _variable_entry(entry, source_labels)
            if item is not None:
                variables.append(item)
        variables.sort(key=lambda item: (
            item["source_dataset"], item["source_variable"]
        ))
        document = {
            "schema_version": SCHEMA_VERSION,
            "status": "ready",
            "survey_id": survey_id,
            "input_revision": {
                "workbook": {
                    "ref": workbook_ref,
                    "file": reference["workbook"],
                    "sha256": reference["fingerprint"]["sha256"],
                    "size": reference["fingerprint"]["size"],
                },
                "metadata_snapshot_sha256": reference["snapshot_sha256"],
                "profile_build": profile_build,
            },
            "variables": variables,
        }
    workbook_metadata.assert_unchanged(snapshot)
    validate_artifact(document)
    return document


def _atomic_json(path: Path, document: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(document, handle, ensure_ascii=False, sort_keys=True,
                      indent=2, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, path)
    except Exception:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise


def write_artifact(
        survey: Path | str,
        workbook_path: Path | str | None = None,
        output_roots=(),
) -> Path:
    """Build and atomically publish the reviewed-label artifact."""
    document = build_artifact(
        survey, workbook_path=workbook_path, output_roots=output_roots
    )
    durable_target = artifact_path(survey)
    target = _active_path(durable_target, output_roots)
    pair = _verified_root_pair(output_roots, survey)
    if pair is None:
        _assert_confined_no_links(durable_target, survey, require_file=False)
    else:
        _assert_active_alias_path(target, pair[1], require_file=False)
    _atomic_json(target, document)
    return target


def load_artifact(path: Path | str) -> dict[str, Any]:
    """Read and validate a published reviewed-label artifact."""
    with Path(path).open(encoding="utf-8") as handle:
        document = json.load(handle)
    validate_artifact(document)
    return document
