"""Discovery of the upstream artifacts that the Wave-2 output-side checks compare against.

Step 5 is handed one thing today: the harmonized dataset. Every check in this skill
therefore compares the data against itself, which cannot catch a dataset that is
internally consistent and still wrong. The Wave-2 checks compare it against artifacts
produced EARLIER in the same run and already hash-pinned as Step 3 inputs:

- the Step 3 mapping at ``Work/3 - Harmonization/*_mapping.json``
  (written by ``gld-harmonization-pipeline/scripts/gld_pipeline/stages.py:475``)
- the Step 1 source-data schema at ``Work/1 - Metadata Comparison/*_source_data_schema.json``
  (contract: ``gld-metadata-comparison/references/source_data_schema_contract.md``)

Both live inside the survey root, so nothing here needs a new CLI argument and
``run_step5`` keeps passing only ``--survey-root``.

THE ONE RULE OF THIS MODULE: it never raises and it never decides anything about the
data. An absent, ambiguous, unreadable or malformed artifact yields a ``Discovery`` whose
``payload`` is ``None`` and whose ``reason`` says why, and the calling check must then
record ``not_applicable``. A missing mapping is not evidence that the survey is wrong; a
standalone Step 5 run against a hand-built survey root must behave exactly as it did
before Wave 2.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MAPPING_FOLDER = "3 - Harmonization"
MAPPING_GLOB = "*_mapping.json"
SOURCE_SCHEMA_FOLDER = "1 - Metadata Comparison"
SOURCE_SCHEMA_GLOB = "*_source_data_schema.json"

#: The only ledger statuses a check may declare for itself. ``flagged`` and ``failed``
#: are deliberately absent: a flag must come from a real ``Issue`` and a failure must come
#: from a real exception, never from a module asserting its own verdict.
DECLARABLE_STATUSES = frozenset({"passed", "not_applicable", "not_accessible"})


@dataclass(frozen=True)
class Discovery:
    """One upstream artifact, or an honest account of why there is none.

    ``payload`` is the parsed JSON object, or ``None``. ``reason`` is empty when the
    payload is present and otherwise carries a short human string for the check's own
    ``context_notes``. ``bool(discovery)`` is ``payload is not None``.
    """

    payload: dict[str, Any] | None
    reason: str = ""
    path: Path | None = None

    def __bool__(self) -> bool:
        return self.payload is not None


def _discover(survey_root: Any, folder: str, pattern: str, label: str) -> Discovery:
    try:
        root = Path(survey_root)
    except TypeError:
        return Discovery(None, f"{label}: survey root is not a path")
    directory = root / "Work" / folder
    if not directory.is_dir():
        return Discovery(None, f"{label}: no 'Work/{folder}' folder under the survey root")
    try:
        matches = sorted(path for path in directory.glob(pattern) if path.is_file())
    except OSError as exc:
        return Discovery(None, f"{label}: folder could not be listed ({exc})")
    if not matches:
        return Discovery(None, f"{label}: no file matching '{pattern}' in 'Work/{folder}'")
    if len(matches) > 1:
        names = ", ".join(path.name for path in matches)
        # Ambiguity is not a verdict about the data. Two candidate mappings mean this
        # check cannot know which claim to test, so it declines rather than guesses.
        return Discovery(None, f"{label}: {len(matches)} candidates, cannot choose ({names})")
    found = matches[0]
    try:
        payload = json.loads(found.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        return Discovery(None, f"{label}: {found.name} could not be read ({exc})", found)
    if not isinstance(payload, dict):
        return Discovery(None, f"{label}: {found.name} is not a JSON object", found)
    return Discovery(payload, "", found)


def find_mapping(survey_root: Any) -> Discovery:
    """Return the Step 3 mapping for this survey root, or an explained ``None``."""
    return _discover(survey_root, MAPPING_FOLDER, MAPPING_GLOB, "Step 3 mapping")


def find_source_schema(survey_root: Any) -> Discovery:
    """Return the Step 1 source-data schema for this survey root, or an explained ``None``."""
    return _discover(survey_root, SOURCE_SCHEMA_FOLDER, SOURCE_SCHEMA_GLOB, "Step 1 source-data schema")


def declared_targets(mapping: dict[str, Any] | Discovery | None) -> list[dict[str, Any]]:
    """Return the mapping's variable rows: every target the mapping claims to produce.

    Shape per row (``gld-harmonization/references/mapping.schema.json``): ``target``,
    ``block``, ``sources`` (a list of raw variable names; ``[]`` is a claim that nothing
    in the source builds this target), ``universe``, ``confidence``, and optionally
    ``value_map``, ``transformation``, ``unmapped_raw_values``, ``notes``.

    Rows without a usable ``target`` are dropped rather than half-read.
    """
    payload = mapping.payload if isinstance(mapping, Discovery) else mapping
    if not isinstance(payload, dict):
        return []
    variables = payload.get("variables")
    if not isinstance(variables, list):
        return []
    return [
        row for row in variables
        if isinstance(row, dict) and isinstance(row.get("target"), str) and row["target"]
    ]


def source_units(schema: dict[str, Any] | Discovery | None) -> list[dict[str, Any]]:
    """Return the source schema's unit records (person file, household file, quarters, ...).

    Shape per unit: ``unit_id``, ``authoritative_file``, ``data_files``,
    ``source`` (carrying ``n_obs``, the real source row count written from
    ``int(len(df))`` at ``gld-metadata-comparison/scripts/read_data.py:200``), and
    ``variables`` (each with ``name``, ``label``, ``value_labels``, ``range``,
    ``n_valid``, ``n_missing``, ``universe``).

    Multi-unit schemas are the norm. Never pick one and call it authoritative.
    """
    payload = schema.payload if isinstance(schema, Discovery) else schema
    if not isinstance(payload, dict):
        return []
    units = payload.get("units")
    if not isinstance(units, list):
        return []
    return [unit for unit in units if isinstance(unit, dict)]


def unit_n_obs(unit: dict[str, Any]) -> int | None:
    """Return a unit's recorded source row count, or ``None`` when it carries none."""
    source = unit.get("source")
    value = source.get("n_obs") if isinstance(source, dict) else None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value)


def rule_options(rules: Any, check_id: str) -> dict[str, Any]:
    """Return the registry entry for ``check_id`` from the rules the run was given.

    A check reads its own scoping data (exemptions, thresholds that are policy rather
    than tuning) from here, so the scoping lives in ``references/validation_rules.json``
    as DATA next to the rule it scopes, and a reviewer can change it without touching
    Python. Returns ``{}`` when the registry does not carry the rule.
    """
    if not isinstance(rules, list):
        return {}
    for rule in rules:
        if isinstance(rule, dict) and rule.get("check_id") == check_id:
            return rule
    return {}


class CheckEvents:
    """A family's self-declared ledger statuses for checks that produced no finding.

    ``build_check_ledger`` can only infer ``not_applicable`` from missing COLUMNS. The
    Wave-2 checks are inapplicable for reasons a column list cannot express -- no Step 3
    mapping, no source schema, no reachable benchmark -- and without this channel such a
    run would be recorded as ``passed``, which claims a check ran when it did not.

    Recorded statuses are merged into ``status_overrides`` by
    ``run_single_year_validation.run``. They lose to a real finding and to a real crash,
    both of which are decided before the override is consulted
    (``results.build_check_ledger:114-135``).
    """

    def __init__(self) -> None:
        self._events: list[dict[str, str]] = []

    def reset(self) -> None:
        self._events.clear()

    def record(self, check_id: str, status: str) -> None:
        if status not in DECLARABLE_STATUSES:
            raise ValueError(
                f"{check_id}: '{status}' is not a declarable status. A check may declare "
                f"only {sorted(DECLARABLE_STATUSES)}; 'flagged' must come from an Issue "
                "and 'failed' from an exception."
            )
        self._events.append({"check_id": str(check_id), "status": status})

    def events(self) -> list[dict[str, str]]:
        return [dict(event) for event in self._events]
