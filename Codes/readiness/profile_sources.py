"""Complete, read-only profile inputs for comparing two survey datasets.

Saved tables are snapshots, not fresh measurements. Dataset readers request
metadata only; neither path samples observations or opens companion files.
"""
from __future__ import annotations

import csv
import json
import math
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path


MAX_RECORDS = 250_000
MAX_FIELD_CHARS = 32_768
MAX_INPUT_CHARS = 64 * 1024 * 1024
MAX_TABLE_BYTES = 128 * 1024 * 1024
MAX_COLUMNS = 256
MAX_DATASET_CHOICES = 30
MAX_CHOICE_CHARS = 4_000
PROFILE_SHEET = "raw_variable_profile"
CATEGORY_SHEET = "categorical_values"
PROFILE_REQUIRED = {"source_dataset", "variable", "variable_label", "storage_type"}
CATEGORY_REQUIRED = {"source_dataset", "variable", "raw_value", "value_label"}
STATISTICS = ("total_obs", "nonmissing", "missing", "distinct_nonmissing", "mean", "min", "max")
COUNTS = {"total_obs", "nonmissing", "missing", "distinct_nonmissing", "n_obs"}
PROFILE_FIELDS = PROFILE_REQUIRED | {"display_format", "value_label_name", "label_source", *STATISTICS}
CATEGORY_FIELDS = CATEGORY_REQUIRED | {"label_source", "n_obs"}


class ProfileSourceError(ValueError):
    """The entire source was rejected; no partial inventory is returned."""


class ProfileSelectionError(ProfileSourceError):
    def __init__(self, datasets: list[str], requested: str = ""):
        self.available_dataset_count = len(datasets)
        self.available_datasets = []
        used = 0
        for name in sorted(datasets):
            encoded_length = len(json.dumps(name, ensure_ascii=False)) + 2
            if len(self.available_datasets) >= MAX_DATASET_CHOICES:
                break
            if used + encoded_length > MAX_CHOICE_CHARS:
                continue
            self.available_datasets.append(name)
            used += encoded_length
        self.available_datasets_truncated = len(self.available_datasets) < len(datasets)
        reason = "The selected source_dataset was not found" if requested else "This profile contains multiple source_dataset values"
        super().__init__(f"{reason}; supply an exact dataset selector "
                         f"({self.available_dataset_count} datasets available).")


def _text(value) -> str:
    text = "" if value is None else str(value)
    if len(text) > MAX_FIELD_CHARS or "\x00" in text:
        raise ProfileSourceError(f"Source field exceeds {MAX_FIELD_CHARS} characters or contains a NUL character")
    return text


def canonical_code(value, *, numeric: bool) -> str:
    """Normalize numeric codes exactly; retain string codes including zeros."""
    text = _text(value)
    if not numeric:
        if not text:
            raise ProfileSourceError("Empty category code")
        return text
    text = text.strip()
    if text == "." or re.fullmatch(r"\.?[a-z]", text):
        return "." if text == "." else "." + text.lstrip(".")
    if isinstance(value, bool):
        raise ProfileSourceError("Boolean value is not a numeric category code")
    try:
        number = Decimal(text)
    except InvalidOperation as exc:
        raise ProfileSourceError(f"Invalid numeric category code: {text[:100]!r}") from exc
    if not number.is_finite() or abs(number.adjusted()) > MAX_FIELD_CHARS:
        raise ProfileSourceError("Nonfinite or oversized numeric category code")
    if not number:
        return "0"
    normalized = format(number, "f")
    if "." in normalized:
        normalized = normalized.rstrip("0").rstrip(".")
    return _text(normalized)


class _Budget:
    def __init__(self):
        self.records = 0
        self.characters = 0

    def add(self, values):
        self.records += 1
        self.characters += sum(len(_text(value)) for value in values)
        if self.records > MAX_RECORDS or self.characters > MAX_INPUT_CHARS:
            raise ProfileSourceError(f"Profile exceeds the complete-input limit "
                                     f"({MAX_RECORDS} records or {MAX_INPUT_CHARS} field characters); no partial inventory was loaded")


def _number(value, field: str):
    text = _text(value).strip()
    if not text or re.fullmatch(r"\.[a-z]?", text):
        return None
    try:
        number = Decimal(text)
    except InvalidOperation as exc:
        raise ProfileSourceError(f"Invalid {field} statistic: {text[:100]!r}") from exc
    if not number.is_finite():
        raise ProfileSourceError(f"Nonfinite {field} statistic")
    if field in COUNTS and (number < 0 or number != number.to_integral_value()):
        raise ProfileSourceError(f"{field} must be a nonnegative integer")
    if abs(number.adjusted()) > 308:
        raise ProfileSourceError(f"Oversized {field} statistic")
    result = int(number) if number == number.to_integral_value() else float(number)
    if isinstance(result, float) and not math.isfinite(result):
        raise ProfileSourceError(f"Oversized {field} statistic")
    return result


def _optional(row: dict, key: str):
    return _text(row[key]) if key in row else None


def _statistics(row: dict) -> dict:
    return {field: value for field in STATISTICS
            if field in row and (value := _number(row[field], field)) is not None}


def _variable(row: dict, citation: str) -> dict:
    return {"label": _text(row.get("variable_label")),
            "label_source": _text(row.get("label_source")).strip() or "unspecified",
            "storage_type": _optional(row, "storage_type"),
            "display_format": _optional(row, "display_format"),
            "value_label_name": _optional(row, "value_label_name"),
            "statistics": _statistics(row), "categories": {},
            "categories_available": False, "citation": citation}


def _numeric(storage: str | None) -> bool:
    if not storage:
        raise ProfileSourceError("Category codes need a nonempty storage_type to distinguish numeric from string codes")
    kind = storage.lower()
    if kind.startswith("str") or kind in {"character", "object"}:
        return False
    if kind in {"byte", "int", "long", "float", "double", "numeric", "number",
                "int8", "int16", "int32", "int64", "float32", "float64"}:
        return True
    raise ProfileSourceError(f"Unknown category storage_type: {storage!r}")


def _headers(values, required: set[str], where: str) -> list[str]:
    if not values or len(values) > MAX_COLUMNS:
        raise ProfileSourceError(f"{where}: missing header or more than {MAX_COLUMNS} columns")
    names = [_text(value).strip() for value in values]
    if any(not name for name in names) or len(set(names)) != len(names):
        raise ProfileSourceError(f"{where}: blank or duplicate column names")
    if missing := required - set(names):
        raise ProfileSourceError(f"{where}: missing required columns: {', '.join(sorted(missing))}")
    return names


def _sheet_rows(sheet, required: set[str], fields: set[str], budget: _Budget):
    if sheet.max_column > MAX_COLUMNS or sheet.max_row > MAX_RECORDS + 1:
        raise ProfileSourceError(f"{sheet.title}: table dimensions exceed the complete-input limit")
    rows = sheet.iter_rows()
    header = next(rows, ())
    if any(cell.data_type == "f" for cell in header):
        raise ProfileSourceError(f"{sheet.title}: formula column headers are not profile metadata")
    names = _headers([cell.value for cell in header], required, sheet.title)
    for number, cells in enumerate(rows, 2):
        values = [cell.value for cell in cells]
        if all(value is None for value in values):
            continue
        budget.add(values)
        record = dict(zip(names, values))
        for name, cell in zip(names, cells):
            if name in fields and cell.data_type in {"f", "e"}:
                raise ProfileSourceError(f"{sheet.title}!{cell.coordinate}: formula or error in a source profile field")
        yield record, f"{sheet.title}!{number}:{number}"


def _csv_rows(path: Path, budget: _Budget):
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.reader(handle, strict=True)
            names = _headers(next(reader, []), PROFILE_REQUIRED, path.name)
            for values in reader:
                if not values:
                    continue
                budget.add(values)
                if len(values) != len(names):
                    raise ProfileSourceError(f"CSV line {reader.line_num}: field count differs from header")
                yield dict(zip(names, values)), f"CSV record ending at line {reader.line_num}"
    except (csv.Error, UnicodeError) as exc:
        raise ProfileSourceError(f"Unreadable profile CSV: {exc}") from exc


def _profile_inventory(rows) -> dict:
    inventory = {}
    for row, citation in rows:
        dataset, name = _text(row.get("source_dataset")), _text(row.get("variable"))
        if not dataset.strip() or not name.strip():
            raise ProfileSourceError(f"{citation}: source_dataset and variable must be nonempty")
        variables = inventory.setdefault(dataset, {})
        if name in variables:
            raise ProfileSourceError(f"{citation}: duplicate variable {name!r} in dataset {dataset!r}")
        variables[name] = _variable(row, citation)
    if not inventory:
        raise ProfileSourceError("Profile table contains no variable records")
    return inventory


def _category_inventory(rows, inventory: dict):
    for row, citation in rows:
        dataset, name = _text(row.get("source_dataset")), _text(row.get("variable"))
        if dataset not in inventory or name not in inventory[dataset]:
            raise ProfileSourceError(f"{citation}: category row has no matching source_dataset and variable")
        variable = inventory[dataset][name]
        numeric = _numeric(variable["storage_type"])
        code = canonical_code(row.get("raw_value"), numeric=numeric)
        if code in variable["categories"]:
            raise ProfileSourceError(f"{citation}: duplicate category code {code!r} for {name!r}")
        label = _text(row.get("value_label"))
        origin = _text(row.get("label_source")).strip() or "unspecified"
        # Old exports repeated an unlabelled numeric code in value_label.
        # A labelled set or an explicit review/proposal remains evidence.
        if numeric and variable["value_label_name"] == "" and origin in {"raw", "missing", "unspecified"}:
            try:
                placeholder = canonical_code(label, numeric=True) == code
            except ProfileSourceError:
                placeholder = False
            if placeholder or not label.strip():
                label, origin = "", "missing"
        variable["categories"][code] = {
            "code": code, "label": label, "label_source": origin,
            "n_obs": _number(row.get("n_obs"), "n_obs"), "citation": citation}
        variable["categories_available"] = True


def _select(inventory: dict, requested: str) -> tuple[str, dict]:
    if requested:
        if requested not in inventory:
            raise ProfileSelectionError(list(inventory), requested)
        return requested, inventory[requested]
    if len(inventory) != 1:
        raise ProfileSelectionError(list(inventory))
    return next(iter(inventory.items()))


def _table_profile(path: Path, dataset: str) -> dict:
    if path.stat().st_size > MAX_TABLE_BYTES:
        raise ProfileSourceError(f"Saved profile exceeds the {MAX_TABLE_BYTES}-byte input limit")
    budget = _Budget()
    notes = ["Saved profile snapshot; statistics and labels were not refreshed from the original dataset."]
    basis = "unavailable"
    if path.suffix.lower() == ".csv":
        inventory = _profile_inventory(_csv_rows(path, budget))
        kind = "csv_profile"
        notes.append("This combined CSV contains variable profiles only. No companion file was read; category evidence is unavailable.")
    else:
        import openpyxl

        book = openpyxl.load_workbook(path, read_only=True, data_only=False)
        try:
            if PROFILE_SHEET not in book.sheetnames:
                raise ProfileSourceError(f"Workbook has no {PROFILE_SHEET} sheet")
            inventory = _profile_inventory(_sheet_rows(book[PROFILE_SHEET], PROFILE_REQUIRED, PROFILE_FIELDS, budget))
            if CATEGORY_SHEET in book.sheetnames:
                _category_inventory(_sheet_rows(book[CATEGORY_SHEET], CATEGORY_REQUIRED, CATEGORY_FIELDS, budget), inventory)
                basis = "observed_codes"
                notes.append("Category rows describe exported nonmissing observed codes, only for variables included in the categorical profile. No rows for a variable means category evidence is unavailable, not zero values.")
            else:
                notes.append("No categorical_values sheet is present; category evidence is unavailable.")
        finally:
            book.close()
        kind = "workbook_profile"
    selected, variables = _select(inventory, dataset)
    return {"source": {"path": str(path), "kind": kind, "dataset": selected},
            "variables": variables, "category_basis": basis, "notes": notes}


def _metadata_profile(path: Path, dataset: str) -> dict:
    import pyreadstat

    if dataset and dataset != path.name:
        raise ProfileSelectionError([path.name], dataset)
    reader = pyreadstat.read_dta if path.suffix.lower() == ".dta" else pyreadstat.read_sav
    _, metadata = reader(str(path), metadataonly=True)
    names = metadata.column_names or []
    if not names or len(names) != metadata.number_columns:
        raise ProfileSourceError("Dataset metadata has an empty or incomplete variable inventory")
    labels = metadata.column_names_to_labels or {}
    types = getattr(metadata, "readstat_variable_types", {}) or {}
    widths = getattr(metadata, "variable_storage_width", {}) or {}
    formats = metadata.original_variable_types or {}
    label_names = metadata.variable_to_label or {}
    value_maps = metadata.variable_value_labels or {}
    budget = _Budget()
    variables = {}
    for index, name in enumerate(names, 1):
        name = _text(name)
        if not name.strip() or name in variables:
            raise ProfileSourceError("Dataset metadata has blank or duplicate variable names")
        storage = types.get(name)
        if path.suffix.lower() == ".dta":
            storage = {"int8": "byte", "int16": "int", "int32": "long"}.get(storage, storage)
            if storage == "string":
                storage = f"str{widths[name] - 1}" if (widths.get(name) or 0) >= 2 else "strL"
        label = _text(labels.get(name))
        row = {"variable_label": label if label.strip() else "",
               "label_source": "raw" if label.strip() else "missing",
               "storage_type": storage, "display_format": formats.get(name),
               "value_label_name": label_names.get(name, ""), "total_obs": metadata.number_rows}
        row = {key: value for key, value in row.items() if value is not None}
        budget.add((name, *row.values()))
        variable = _variable(row, f"variable {index} ({name})")
        variable["categories_available"] = True
        for raw_code, label in value_maps.get(name, {}).items():
            budget.add((raw_code, label))
            code = canonical_code(raw_code, numeric=_numeric(storage))
            if code in variable["categories"]:
                raise ProfileSourceError(f"Duplicate category code {code!r} for variable {name!r}")
            label = _text(label)
            variable["categories"][code] = {"code": code, "label": label if label.strip() else "",
                "label_source": "raw" if label.strip() else "missing", "n_obs": None,
                "citation": f"variable {index} ({name}), defined value label {code}"}
        variables[name] = variable
    return {"source": {"path": str(path), "kind": "dataset_metadata", "dataset": path.name},
            "variables": variables, "category_basis": "defined_labels",
            "notes": ["Metadata only; no observations were sampled. Only total_obs is available as a statistic.",
                      "Defined value labels may include unobserved or user-missing codes; they are not an observed category distribution."]}


def load_profile(path: Path, dataset: str = "") -> dict:
    """Load one complete profile, refusing ambiguity and malformed inventories."""
    path = Path(path)
    if not isinstance(dataset, str) or len(dataset) > MAX_FIELD_CHARS:
        raise ProfileSourceError("dataset must be an exact source_dataset string within the field limit")
    if not path.is_file():
        raise ProfileSourceError("Profile source is not an existing regular file")
    suffix = path.suffix.lower()
    if suffix in {".dta", ".sav"}:
        return _metadata_profile(path, dataset)
    if suffix in {".xlsx", ".xlsm"} or (suffix == ".csv" and path.name.lower().endswith("_variable_profile_combined.csv")):
        return _table_profile(path, dataset)
    raise ProfileSourceError("Use a .dta/.sav dataset, harmonizer .xlsx/.xlsm workbook, or *_variable_profile_combined.csv")
