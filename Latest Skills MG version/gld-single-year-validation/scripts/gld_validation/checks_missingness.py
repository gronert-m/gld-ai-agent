"""W2-E: the per-variable missingness profile, and the one thing it is allowed to conclude.

TWO DEFECTS, ONE CHECK.

(i) Stata carries 27 distinct missing values: plain ``.`` plus the extended codes ``.a``
    through ``.z``, which a national statistical office uses to separate "refused",
    "does not know" and "not asked" from an ordinary blank. ``io.read_harmonized_data``
    reads the harmonized file with ``convert_missing=False`` (the pandas default), which
    collapses all 27 into one ``NaN``. Every check in this suite therefore sees a single
    undifferentiated missing, and so does every analyst downstream: "35 percent of earnings
    are missing" may be blending refusals with people the question never applied to. This
    module reads the source file a SECOND time to recover the distinction and report it.

(ii) A variable's declared universe lives in the Step 3 mapping as free text
    (``variables[].universe``), and its only consumer today is a text diff. Nothing ties it
    to the Stata ``if`` condition that decides who actually gets a value, nor to the
    realized missingness. This module puts the prose NEXT TO the realized numbers so a
    reviewer can compare them by eye. It does not parse the prose, and it must not start:
    tying free text to an ``if`` condition is explicitly out of scope and stays out.

THIS CHECK CANNOT CONCLUDE. IT CAN ONLY DESCRIBE.
Everything this module produces beyond its single finding is a REPORT, not a verdict.
Without a machine-readable universe there is no threshold that makes "this variable is 40
percent missing" right or wrong: on one survey that is a scandal and on the next it is the
correct answer for a question only employed people were asked. Inventing a bound would
manufacture false confidence, and a controlled vocabulary for universes was considered and
rejected as overengineering -- that judgement is correct, and its consequence is exactly
this: the check describes and does not conclude. FLAG ONLY, by construction and
permanently. It must never opt in to the content-block channel without a measured noise
floor on real surveys. There are exactly two blocking mechanisms in this pipeline (the
single-year content_block channel and Step 3 semantic rejection) and this module uses
neither.

The one thing it does conclude is narrow, machine-checkable and carries no threshold:
``extended_missing_collapsed`` fires when the source file demonstrably records ``.a``-``.z``
for a variable and the frame the rest of the suite reads demonstrably cannot see them. That
is two artifacts of the same run disagreeing about the data, not a judgement about it.

DO NOT TOUCH ``io.py``. Measured (plan V4, pandas 2.2.3): the shipped read
``pd.read_stata(path, convert_categoricals=False)`` returns a byte column carrying
``.a``/``.b`` as **float64 with plain NaN**; the same file read with ``convert_missing=True``
returns **object dtype holding StataMissingValue** objects whose ``.string`` is ``".a"``.
That dtype flip would reach every other check in the suite -- numeric comparisons,
``dropna``, weighted sums -- so the extended-missing half is a SCOPED SECOND READ inside
this module. The second frame never leaves ``_scan_extended_missing``, is never handed to
another check and is never returned. Blast radius: one extra file read for ``.dta`` inputs,
zero for everything else.

WHAT THE SECOND READ COSTS, stated rather than hidden: on a ``.dta`` input the file is read
twice and the second frame is held for the length of the scan, so peak memory is roughly
double the dataset for that moment. The scan itself touches only the columns pandas
returned as ``object``, which under ``convert_missing=True`` is exactly the set of columns
holding at least one missing value.

WHAT THE LEDGER ROW MEANS HERE, because two honest answers are easy to confuse:
  * ``not_applicable``  -- the profile could not be completed: the run's ``data_file`` is
    not recorded, no longer exists, or could not be re-read. Never ``failed`` (this module
    catches its own read errors) and never ``passed`` (nothing was verified).
  * ``passed``          -- the ledger's own default: the profile was built and no finding
    was produced. On a ``.csv`` / ``.parquet`` / ``.feather`` input that is still the
    honest answer, because those formats CANNOT carry extended missing codes: there is
    nothing there to miss. The profile file records WHY the extended half was skipped, per
    variable, in its ``extended_missing_scan`` column -- the degradation is written down,
    not hidden.

WHAT NOTHING VALIDATES, stated because it is a real cost of this design: the profile CSV is
written into ``Work/5 - Single Year Validation`` and is NOT added to ``summary["outputs"]``.
That dict is built in ``run_single_year_validation._write_outputs``, which is not this
module's file, and putting two writers on it for a reporting nicety is not worth it. So
nothing in this run asserts that the profile file exists, and a failed write is swallowed
rather than turned into an execution failure that would block a run over a report.
Promotion into the output manifest is OQ-4.

Contract bound by ``run_single_year_validation.OUTPUT_SIDE_FAMILIES``::

    run_missingness_checks(df, survey_root, metadata, rules) -> list[Issue]
    reset_check_events() -> None
    get_check_events() -> list[{"check_id": ..., "status": ...}]

WHERE THE PROFILE FILE IS NAMED, and where it is not. The plan asked for the profile's
filename in the LEDGER row's ``context_notes``. That column is not writable from a check
module: ``results.build_check_ledger:150`` fills it from the rule's ``notes`` in
``validation_rules.json``, so the only channel a module has is an ``Issue``. The filename
therefore travels in the FINDING's ``context_notes``, next to that variable's declared
universe. When the profile is built and nothing flags, the file's existence is recorded
nowhere but the file system. Reported, not worked around.

Known exposure, priced in the plan (V2): joining ``OUTPUT_SIDE_FAMILIES`` gives this check
a crash channel. ``_run_family`` files any exception under the family name and
``build_check_ledger`` turns that into ``failed``, which sets ``execution_failed``. "Flag
only" describes this module's FINDINGS, not its failure modes -- which is why every read
and every write below is inside a ``try``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from .artifacts import CheckEvents, declared_targets, find_mapping, rule_options
from .io import ensure_work_folder, survey_prefix
from .results import Issue

#: The registered check_id. Mirrors references/validation_rules.json.
CHECK_ID = "missingness_profile"

#: Finding ids this module may emit. Mirrors the rule's ``finding_ids``. None of them
#: blocks: this rule carries no ``content_block`` and must not gain one.
FINDING_IDS = ("extended_missing_collapsed",)

#: Report block label for the findings table. Deliberately a block no rule claims through
#: ``finding_blocks``, so this advisory finding can never be attributed to a blocking rule.
BLOCK = "1. Overall"

#: The profile is written as ``<prefix>_Missingness_Profile.csv`` next to the other Step 5
#: outputs. See the docstring: nothing validates that it exists.
PROFILE_SUFFIX = "_Missingness_Profile.csv"

PROFILE_COLUMNS = [
    "variable",
    "n_rows",
    "n_non_missing",
    "n_missing",
    "pct_missing",
    "n_extended_missing",
    "extended_missing_codes",
    "extended_missing_scan",
    "universe",
    "universe_source",
]

#: Stata's own textual rendering of a missing value: ``.`` for the plain one and ``.a`` to
#: ``.z`` for the extended ones. Matched against ``str(value)``, then confirmed against the
#: object's ``StataMissingValue.string`` attribute -- see ``_column_markers``.
_MARKER_PATTERN = r"\.[a-z]?"

#: Suffixes that can carry extended missing codes at all. Everything else in
#: ``io.SUPPORTED_DATA_SUFFIXES`` is a format with exactly one kind of missing.
_EXTENDED_MISSING_FORMATS = {".dta"}

#: How much declared-universe prose a finding's ``context_notes`` carries. The full text is
#: always in the profile CSV; the finding row carries enough to recognise it.
_UNIVERSE_EXCERPT = 160

EVENTS = CheckEvents()


def reset_check_events() -> None:
    EVENTS.reset()


def get_check_events() -> list[dict[str, str]]:
    return EVENTS.events()


@dataclass(frozen=True)
class ExtendedMissingScan:
    """The result of the scoped second read, including the case where it could not happen.

    ``codes`` is ``{variable: {".a": 2, ".": 1}}`` and holds ONLY what the file really
    carries. ``status`` is the sentence written into every profile row so the output states
    its own degradation. ``inconclusive`` separates the two ways the scan can produce
    nothing: ``False`` means there was nothing to find (a CSV has no extended codes), and
    ``True`` means the scan could not be performed, which is what makes the ledger row
    ``not_applicable`` rather than ``passed``.
    """

    codes: dict[str, dict[str, int]] = field(default_factory=dict)
    status: str = "scanned"
    inconclusive: bool = False


def non_missing_count(series: pd.Series) -> int:
    """How many records actually carry a value.

    ``notna`` alone is not enough: Stata writes a missing string as the empty string, so a
    string column the harmonization never populated comes back present-to-pandas and empty
    to every human, and a profile that counted those as values would report 0 percent
    missing for a column nobody can use.

    Deliberately a local copy of ``checks_declared.non_missing_count`` rather than an
    import. A module-level import binds at runner-import time, so if that module's helper
    were renamed this module would fail to import and take the WHOLE run down, not just its
    own check. Eight duplicated lines is the cheaper failure mode.
    """
    present = series.notna()
    if series.dtype == "object" or pd.api.types.is_string_dtype(series):
        try:
            text = series.astype("string").fillna("")
        except (TypeError, ValueError):
            return int(present.sum())
        present = present & (text.str.strip() != "")
    return int(present.sum())


def _column_markers(column: pd.Series) -> dict[str, int]:
    """Count the Stata missing markers in one column of the second read.

    Two passes, and both are needed. ``astype(str)`` plus a regex is the fast filter: it is
    vectorised, and it narrows millions of cells to the handful that LOOK like a marker.
    Then every candidate is confirmed by asking the actual object for
    ``StataMissingValue.string`` -- because a genuine string column holding the literal
    ``"."`` would pass the regex and is not a missing code at all. The confirmation runs
    over the candidates only, so it costs nothing on a real dataset.
    """
    try:
        text = column.astype(str)
    except (TypeError, ValueError):
        return {}
    candidates = column[text.str.fullmatch(_MARKER_PATTERN)]
    if candidates.empty:
        return {}
    confirmed = candidates[[isinstance(getattr(value, "string", None), str) for value in candidates]]
    if confirmed.empty:
        return {}
    return {str(marker): int(count) for marker, count in confirmed.astype(str).value_counts().items()}


def _scan_extended_missing(metadata: dict[str, Any]) -> ExtendedMissingScan:
    """The scoped second read. Never raises, never returns the frame it read.

    The frame produced here is local to this function by design (V4): handing an
    ``object``-dtype frame to any other check would change what every numeric comparison in
    the suite sees. Only its per-variable marker counts escape.
    """
    recorded = (metadata or {}).get("data_file")
    if not recorded:
        return ExtendedMissingScan(
            status="not_applicable: this run did not record which file it read",
            inconclusive=True,
        )
    path = Path(str(recorded))
    suffix = path.suffix.lower()
    if suffix not in _EXTENDED_MISSING_FORMATS:
        # Not a degradation and not a failure: a CSV has exactly one kind of missing, so
        # there is nothing here for a second read to recover.
        return ExtendedMissingScan(
            status=(
                f"not_applicable: a '{suffix or 'no-suffix'}' input cannot carry Stata "
                f"extended missing codes"
            ),
        )
    if not path.is_file():
        return ExtendedMissingScan(
            status=f"not_applicable: the input file is no longer readable at {path}",
            inconclusive=True,
        )
    try:
        second = pd.read_stata(path, convert_categoricals=False, convert_missing=True)
    except Exception as exc:  # noqa: BLE001 - a re-read failure must never fail the run
        # A crash here would be filed under the family name and become an execution
        # failure, which blocks Step 6 over a descriptive report. It is recorded instead.
        return ExtendedMissingScan(
            status=f"not_applicable: the input file could not be re-read ({type(exc).__name__}: {exc})",
            inconclusive=True,
        )
    codes: dict[str, dict[str, int]] = {}
    for name in second.columns:
        column = second[name]
        # Under ``convert_missing=True`` pandas returns ``object`` for exactly the columns
        # holding at least one missing value, so this is the whole candidate set and no
        # further pruning is available without re-deriving what pandas already knows.
        if column.dtype != object:
            continue
        markers = _column_markers(column)
        if markers:
            codes[str(name)] = markers
    del second
    return ExtendedMissingScan(codes=codes)


def _declared_universes(survey_root: Path) -> tuple[dict[str, str], str]:
    """Each declared target's free-text universe, and where it came from (or why it did not).

    NOT PARSED, and this must stay that way. The prose is carried next to the realized
    missingness so a human can compare them; turning it into a predicate would require a
    controlled vocabulary the brief rejected, and a wrong parse of "employed persons aged
    15+" is worse than no parse at all.
    """
    mapping = find_mapping(survey_root)
    if not mapping:
        return {}, mapping.reason
    universes: dict[str, str] = {}
    for row in declared_targets(mapping):
        universe = row.get("universe")
        universes[str(row["target"])] = str(universe) if isinstance(universe, str) else ""
    where = mapping.path.name if mapping.path is not None else "the Step 3 mapping"
    return universes, where


def _profile_rows(
    df: pd.DataFrame,
    scan: ExtendedMissingScan,
    universes: dict[str, str],
    universe_source: str,
) -> list[dict[str, Any]]:
    """One row per variable in the harmonized dataset. Description only; no verdict."""
    n_rows = int(len(df))
    rows: list[dict[str, Any]] = []
    for name in df.columns:
        variable = str(name)
        populated = non_missing_count(df[name])
        markers = scan.codes.get(variable, {})
        extended = {code: count for code, count in markers.items() if code != "."}
        rows.append({
            "variable": variable,
            "n_rows": n_rows,
            "n_non_missing": populated,
            "n_missing": n_rows - populated,
            "pct_missing": round(100.0 * (n_rows - populated) / n_rows, 2) if n_rows else "",
            "n_extended_missing": sum(extended.values()),
            "extended_missing_codes": _codes_text(extended),
            "extended_missing_scan": scan.status,
            "universe": universes.get(variable, ""),
            "universe_source": universe_source,
        })
    return rows


def _codes_text(extended: dict[str, int]) -> str:
    return "; ".join(f"{code}={count}" for code, count in sorted(extended.items()))


def profile_path(survey_root: Path, metadata: dict[str, Any]) -> Path:
    """Where the profile is written. Same folder and prefix as every other Step 5 output."""
    return ensure_work_folder(survey_root) / f"{survey_prefix(metadata or {}, survey_root)}{PROFILE_SUFFIX}"


def _write_profile(rows: list[dict[str, Any]], survey_root: Path, metadata: dict[str, Any]) -> str:
    """Write the profile and return its name, or ``""`` when the write did not happen.

    Swallows its own failure on purpose. This file is a report; raising here would file an
    execution failure under the ``missingness`` family and stop a run that is otherwise
    fine. The honest consequence is stated in the module docstring: nothing validates that
    this file exists.
    """
    try:
        target = profile_path(Path(survey_root), metadata)
        frame = pd.DataFrame(rows, columns=PROFILE_COLUMNS)
        temporary = target.with_suffix(target.suffix + ".tmp")
        frame.to_csv(temporary, index=False)
        temporary.replace(target)
        return target.name
    except Exception:  # noqa: BLE001 - see the docstring
        return ""


def run_missingness_checks(
    df: pd.DataFrame,
    survey_root: Path,
    metadata: dict[str, Any],
    rules: list[dict[str, Any]],
) -> list[Issue]:
    """Profile every variable's missingness, and flag the codes the shared read cannot see."""
    if not rule_options(rules, CHECK_ID):
        # The registry this run was handed does not carry the rule, so the check is not
        # registered for this run. Same answer as every other output-side family.
        EVENTS.record(CHECK_ID, "not_applicable")
        return []
    if df is None or len(df.columns) == 0 or len(df) == 0:
        # Nothing to describe. A profile of zero records would report 0 percent missing for
        # every variable, which is a number and not a fact.
        EVENTS.record(CHECK_ID, "not_applicable")
        return []

    scan = _scan_extended_missing(metadata)
    universes, universe_source = _declared_universes(Path(survey_root))
    written = _write_profile(_profile_rows(df, scan, universes, universe_source), survey_root, metadata)

    if scan.inconclusive:
        # The profile that COULD be built has still been written, but the check as
        # registered -- "including Stata extended missing codes .a-.z where the input
        # carries them" -- did not complete, and the ledger must not claim it did.
        EVENTS.record(CHECK_ID, "not_applicable")
        return []

    n_rows = int(len(df))
    where = f"profile: {written}" if written else "profile: not written for this run"
    issues: list[Issue] = []
    for variable in sorted(scan.codes):
        extended = {code: count for code, count in scan.codes[variable].items() if code != "."}
        if not extended:
            continue
        codes_text = _codes_text(extended)
        total = sum(extended.values())
        universe = universes.get(variable, "")
        issues.append(Issue(
            block=BLOCK,
            check_id="extended_missing_collapsed",
            variable=variable,
            severity="review",
            message=(
                f"The source file records {total} of {n_rows} '{variable}' values under Stata "
                f"extended missing codes ({codes_text}), which distinguish item nonresponse "
                f"such as a refusal or a 'do not know' from an ordinary blank. The harmonized "
                f"frame every other check and every downstream user reads collapses all of "
                f"them into one plain missing, so nonresponse for '{variable}' can no longer "
                f"be told apart from a record the question never applied to. Reported, not "
                f"judged: this check cannot say which of the two any single record is."
            ),
            observed=codes_text,
            expected="the extended missing codes preserved, or the loss documented for this variable",
            denominator=n_rows,
            context_notes=(
                f"{where}; declared universe: "
                f"{(universe[:_UNIVERSE_EXCERPT] or 'not declared in the Step 3 mapping')}"
            ),
        ))
    return issues
