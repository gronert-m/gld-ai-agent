"""Trace assembled columns to the exact raw columns that can supply them.

The assembly plan is executable evidence.  This module follows only that
evidence: the master, the ordered append and merge steps, and the explicit
key renames in those steps.  It never guesses that two columns or datasets
are related because their names look alike.

``build_column_lineage`` is the strict public entry point.  It returns one
stable mapping::

    final column -> [{"dataset": source dataset,
                      "variable": source variable,
                      "value_identity": "transformed" (only when applicable)}, ...]

and refuses an inconsistent plan, inventory, or final-column list.  Call
``inspect_column_lineage`` when a caller wants to display the same structured
issues instead of refusing immediately.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence

import assembly


Contributor = dict[str, str]
LineageMapping = dict[str, list[Contributor]]


@dataclass(frozen=True, order=True)
class LineageIssue:
    """One fact that prevents an exact lineage mapping."""

    code: str
    message: str
    dataset: str = ""
    column: str = ""

    def as_dict(self) -> dict[str, str]:
        return {name: value for name, value in (
            ("code", self.code), ("message", self.message),
            ("dataset", self.dataset), ("column", self.column)) if value}


@dataclass(frozen=True)
class ColumnLineageResult:
    """A best exact mapping and every issue found while deriving it."""

    mapping: LineageMapping
    issues: tuple[LineageIssue, ...]


class ColumnLineageError(ValueError):
    """The supplied artifacts do not support one exact lineage mapping."""

    def __init__(self, issues: Sequence[LineageIssue]) -> None:
        self.issues = tuple(issues)
        said = "; ".join(issue.message for issue in self.issues)
        super().__init__(said or "Exact assembly column lineage is unavailable.")


def _text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def _add_issue(issues: list[LineageIssue], code: str, message: str,
               *, dataset: str = "", column: str = "") -> None:
    issues.append(LineageIssue(code=code, message=message,
                               dataset=dataset, column=column))


def _inventory_entry(entry: Any, dataset: str,
                     issues: list[LineageIssue]) -> tuple[str, str] | None:
    """Return ``(execution name, reported source name)`` for one entry."""
    if isinstance(entry, str):
        name = _text(entry)
        if name:
            return name, name
    elif isinstance(entry, Mapping):
        execution = _text(entry.get("execution_variable")
                          or entry.get("column") or entry.get("name")
                          or entry.get("variable"))
        source = _text(entry.get("source_variable")
                       or entry.get("variable") or execution)
        if execution and source:
            return execution, source
    _add_issue(
        issues, "invalid_inventory_entry",
        f"{dataset} has a source-column entry without an exact column name.",
        dataset=dataset)
    return None


def _add_inventory_column(inventory: dict[str, dict[str, str]],
                          dataset: str, execution: str, source: str,
                          issues: list[LineageIssue]) -> None:
    previous = inventory.setdefault(dataset, {}).get(execution)
    if previous is not None and previous != source:
        _add_issue(
            issues, "conflicting_source_mapping",
            f"{dataset}.{execution} maps to both {previous} and {source}.",
            dataset=dataset, column=execution)
        return
    inventory[dataset][execution] = source


def _normalise_inventory(source_columns: Any,
                         issues: list[LineageIssue]
                         ) -> dict[str, dict[str, str]]:
    """Normalise supported inventories without matching names heuristically.

    Accepted forms are ``{dataset: [column, ...]}``,
    ``{dataset: {execution_column: source_variable}}``, and profile-style
    rows carrying ``source_dataset`` and ``variable``.  A row may state a
    distinct ``execution_variable`` explicitly.
    """
    inventory: dict[str, dict[str, str]] = {}
    if isinstance(source_columns, Mapping):
        for raw_dataset, entries in source_columns.items():
            dataset = _text(raw_dataset)
            if not dataset:
                _add_issue(issues, "invalid_dataset_name",
                           "A source-column inventory has no dataset name.")
                continue
            if isinstance(entries, Mapping):
                for raw_execution, raw_source in entries.items():
                    execution, source = _text(raw_execution), _text(raw_source)
                    if not execution or not source:
                        _add_issue(
                            issues, "invalid_inventory_entry",
                            f"{dataset} has an empty source-column mapping.",
                            dataset=dataset, column=execution)
                        continue
                    _add_inventory_column(inventory, dataset, execution,
                                          source, issues)
                continue
            if isinstance(entries, str) or not isinstance(entries, Iterable):
                _add_issue(
                    issues, "invalid_dataset_inventory",
                    f"The source-column inventory for {dataset} is not a "
                    "list or mapping.",
                    dataset=dataset)
                continue
            for entry in entries:
                found = _inventory_entry(entry, dataset, issues)
                if found:
                    _add_inventory_column(inventory, dataset, *found, issues)
        return inventory

    if isinstance(source_columns, str) or not isinstance(source_columns, Iterable):
        _add_issue(
            issues, "invalid_source_inventory",
            "Source columns must be grouped by dataset or supplied as "
            "profile rows.")
        return inventory
    for row in source_columns:
        if not isinstance(row, Mapping):
            _add_issue(issues, "invalid_inventory_entry",
                       "A profile-style source-column entry is not an object.")
            continue
        dataset = _text(row.get("source_dataset") or row.get("dataset"))
        if not dataset:
            _add_issue(issues, "invalid_dataset_name",
                       "A profile-style source-column entry has no dataset name.")
            continue
        found = _inventory_entry(row, dataset, issues)
        if found:
            _add_inventory_column(inventory, dataset, *found, issues)
    return inventory


def _normalise_final_columns(final_columns: Iterable[Any],
                             issues: list[LineageIssue]) -> list[str]:
    if isinstance(final_columns, str) or not isinstance(final_columns, Iterable):
        _add_issue(issues, "invalid_final_columns",
                   "Final assembled columns must be an iterable of names.")
        return []
    found: set[str] = set()
    for value in final_columns:
        column = _text(value)
        if not column:
            _add_issue(issues, "invalid_final_column",
                       "The final assembled column list contains an empty name.")
        elif column in found:
            _add_issue(issues, "duplicate_final_column",
                       f"The final assembled column {column} is listed more than once.",
                       column=column)
        else:
            found.add(column)
    return sorted(found)


def _step_columns_not_filled(step: Mapping[str, Any]) -> set[str]:
    out: set[str] = set()
    for value in step.get("columns_not_filled") or []:
        if isinstance(value, Mapping):
            column = _text(value.get("column"))
        else:
            column = _text(value)
        if column:
            out.add(column)
    return out


def _merge_keeps_using_only(step: Mapping[str, Any]) -> bool:
    """Whether a shared using column can supply an output cell.

    No keep rule means Stata keeps all three merge groups.  A chosen rule
    can only remove group 2; matched rows retain the master's shared value.
    """
    rule = assembly.step_keep(dict(step))
    return rule is None or 2 in rule


def _contributors_add(mapping: LineageMapping, final_column: str,
                      dataset: str, source_variable: str, *,
                      transformed: bool = False) -> None:
    contributor = {"dataset": dataset, "variable": source_variable}
    if transformed:
        contributor["value_identity"] = "transformed"
    held = mapping.setdefault(final_column, [])
    if contributor not in held:
        held.append(contributor)


def _mark_values_transformed(mapping: LineageMapping, column: str) -> None:
    """Record that category-code identities changed before the final save."""
    for contributor in mapping.get(column, []):
        contributor["value_identity"] = "transformed"


def inspect_column_lineage(plan: Mapping[str, Any], source_columns: Any,
                           final_columns: Iterable[Any]
                           ) -> ColumnLineageResult:
    """Derive exact lineage and return issues instead of raising.

    Inventories of datasets absent from the master and ordered steps are
    deliberately ignored.  This prevents a same-named column in a left-out,
    no-join, or irrelevant file from being credited to the assembled data.
    """
    issues: list[LineageIssue] = []
    inventory = _normalise_inventory(source_columns, issues)
    final = _normalise_final_columns(final_columns, issues)
    final_set = set(final)
    mapping: LineageMapping = {}

    if not isinstance(plan, Mapping):
        _add_issue(issues, "invalid_plan", "The assembly plan is not an object.")
        return ColumnLineageResult({}, tuple(sorted(set(issues))))

    master = _text(plan.get("master"))
    if not master:
        _add_issue(issues, "missing_master",
                   "The assembly plan does not name a master dataset.")
        return ColumnLineageResult({}, tuple(sorted(set(issues))))
    if master not in inventory:
        _add_issue(issues, "missing_included_inventory",
                   f"The included master {master} has no source-column inventory.",
                   dataset=master)
    for execution, source in inventory.get(master, {}).items():
        _contributors_add(mapping, execution, master, source)

    included = {master}
    raw_steps = plan.get("steps") or []
    if isinstance(raw_steps, (str, bytes)) or not isinstance(raw_steps, Sequence):
        _add_issue(issues, "invalid_steps",
                   "The assembly plan steps are not an ordered list.")
        raw_steps = []

    for place, step in enumerate(raw_steps, 1):
        if not isinstance(step, Mapping):
            _add_issue(issues, "invalid_step",
                       f"Assembly step {place} is not an object.")
            continue
        operation = _text(step.get("operation"))
        dataset = _text(step.get("input"))
        if operation not in {"append", "merge"}:
            shown = operation or "(blank)"
            _add_issue(
                issues, "unsupported_operation",
                f"Assembly step {place} has unsupported operation {shown}.")
            continue
        if not dataset:
            _add_issue(issues, "missing_step_dataset",
                       f"Assembly step {place} does not name its input dataset.")
            continue
        if dataset in included:
            _add_issue(issues, "dataset_included_twice",
                       f"{dataset} is included more than once in the assembly plan.",
                       dataset=dataset)
            continue
        included.add(dataset)
        columns = inventory.get(dataset)
        if columns is None:
            _add_issue(
                issues, "missing_included_inventory",
                f"The included dataset {dataset} has no source-column "
                "inventory.", dataset=dataset)
            continue

        fixed = {_text(item.get("column")) for item in step.get("fixes") or []
                 if isinstance(item, Mapping) and _text(item.get("column"))}
        for column in fixed:
            _mark_values_transformed(mapping, column)

        if operation == "append":
            for execution, source in columns.items():
                _contributors_add(
                    mapping, execution, dataset, source,
                    transformed=execution in fixed,
                )
            continue

        left, right = assembly.step_keys(dict(step))
        if not left or len(left) != len(right) or len(set(left)) != len(left) \
                or len(set(right)) != len(right):
            _add_issue(
                issues, "ambiguous_merge_key",
                f"The merge of {dataset} does not have one exact "
                "one-to-one key mapping.",
                dataset=dataset)
            continue
        missing_keys = [column for column in right if column not in columns]
        if missing_keys:
            _add_issue(
                issues, "missing_using_key",
                f"The merge key of {dataset} names absent column(s): "
                f"{', '.join(missing_keys)}.",
                dataset=dataset)
            continue
        rename = dict(assembly.renamed_keys(dict(step)))
        dropped = {_text(value) for value in
                   (step.get("using_columns_dropped") or []) if _text(value)}
        unfilled = _step_columns_not_filled(step)
        shared = {_text(value) for value in
                  (step.get("columns_in_both") or []) if _text(value)}
        if step.get("keep") and assembly.step_keep(dict(step)) is None:
            _add_issue(
                issues, "invalid_merge_keep",
                f"The merge of {dataset} has an invalid keep rule, so "
                "shared-column provenance is uncertain.", dataset=dataset)
        absent_drops = sorted(dropped - set(columns))
        if absent_drops:
            _add_issue(
                issues, "stale_dropped_columns",
                f"The merge plan drops absent column(s) from {dataset}: "
                f"{', '.join(absent_drops)}.", dataset=dataset)
        dropped_keys = sorted(dropped & set(right))
        if dropped_keys:
            _add_issue(
                issues, "dropped_merge_key",
                f"The merge plan drops key column(s) from {dataset}: "
                f"{', '.join(dropped_keys)}.", dataset=dataset)
        for right_name, left_name in rename.items():
            if left_name in columns and left_name != right_name \
                    and left_name not in dropped:
                _add_issue(
                    issues, "rename_target_conflict",
                    f"{dataset}.{right_name} is renamed to {left_name}, but "
                    f"{dataset}.{left_name} is not dropped first.",
                    dataset=dataset, column=left_name)

        for execution, source in columns.items():
            if execution in dropped:
                continue
            final_name = rename.get(execution, execution)
            if final_name in unfilled:
                continue
            already_present = final_name in mapping
            is_key = execution in right
            if already_present and not is_key:
                if final_name not in shared:
                    _add_issue(
                        issues, "undeclared_shared_column",
                        f"{dataset}.{execution} conflicts with existing "
                        f"assembled column {final_name}, but the plan does "
                        "not classify it as shared, dropped, or unfilled.",
                        dataset=dataset, column=execution)
                    continue
                if not _merge_keeps_using_only(step):
                    continue
            _contributors_add(
                mapping, final_name, dataset, source,
                transformed=final_name in fixed,
            )

    for column in final:
        if column not in mapping:
            _add_issue(
                issues, "unexplained_final_column",
                f"The final assembled column {column} has no exact source "
                "in the plan.", column=column)
    for column in sorted(set(mapping) - final_set):
        _add_issue(
            issues, "source_column_missing_from_final",
            f"The plan supplies column {column}, but it is absent from the "
            "final assembled dataset.", column=column)

    # Contributors were added in executable plan order: master first, then
    # each append or merge.  Keep that stable and meaningful order while
    # sorting the mapping's column keys independently of dataset read order.
    ordered = {column: mapping[column] for column in final if column in mapping}
    unique_issues = tuple(sorted(set(issues)))
    return ColumnLineageResult(ordered, unique_issues)


def build_column_lineage(plan: Mapping[str, Any], source_columns: Any,
                         final_columns: Iterable[Any]) -> LineageMapping:
    """Return exact lineage, or refuse when any part is ambiguous."""
    result = inspect_column_lineage(plan, source_columns, final_columns)
    if result.issues:
        raise ColumnLineageError(result.issues)
    return result.mapping
