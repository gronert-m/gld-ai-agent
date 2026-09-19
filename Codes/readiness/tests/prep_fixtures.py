"""Fixture builders for the agentic prep tests.

Every builder writes a small survey into a folder the caller owns and
returns the paths a test needs. The datasets are tiny but they carry
real shapes: household.dta holds one row per hhid, persons_visit1.dta
holds several rows per hhid, and persons_visit2.dta holds different
people under the same columns.

The per-dataset variable_completeness.json files come from the real
checker in Codes/varprofile/completeness.py, so their field set is the
field set of a real run. The module also carries the real field names
as constants, copied from the artifact at git commit 1756e58
(runs/results/20260916-161817-full-prep-fresh/artifacts/Stata/
Block3-sch10--Household-Characteristics-records/variable_completeness.json),
so a test can assert the parity without a git call.

Two sentinel values sit in the data cells: the string "SENTINEL_LEAK"
and the number 424242. The number is the maximum of one wage cell per
person file and of one income cell in the household file, so a leaked
column maximum exposes it. The sentinels sit only in data cells. They
never sit in a variable label or a value label, because value-label
text is the one allowed exception in the boundary rule. A boundary
test greps any model payload for the two sentinels.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pandas as pd
import pyreadstat

CODES = Path(__file__).resolve().parents[2]

SENTINEL_TEXT = "SENTINEL_LEAK"
SENTINEL_NUMBER = 424242

SURVEY_NAME = "TST_2026_LFS"
MASTER_NAME = "TST_2026_LFS_V01_M"

# The field names of a real variable_completeness.json, copied from the
# git artifact named in the module docstring. The builders emit these
# exact fields because they run the real checker; the constants let a
# test assert that without reading git.
REAL_TOP_KEYS = (
    "source_file_checked", "ddi_files_read", "ddi_files_skipped",
    "sps_files_read", "sps_statements_skipped", "label_conflicts",
    "survey", "dataset", "checked_at_utc", "complete", "counts",
    "command_files_read", "candidate_documents", "variables")
REAL_COUNT_KEYS = (
    "variables", "complete", "labelled_in_dataset", "no_variable_label",
    "no_value_labels", "partial_value_labels", "closed_by_exact_source",
    "partially_recovered", "recovered_from_source_file", "constant",
    "string_coded", "unresolved")
REAL_VARIABLE_KEYS = (
    "variable", "variable_label", "is_categorical", "distinct_values",
    "observed_values", "unlabelled_values", "value_labels",
    "non_integer_label_keys", "status", "needs_variable_label",
    "needs_value_labels", "is_constant", "needs_encoding",
    "string_value_labels", "string_labels_source", "has_value_labels",
    "resolved_from", "variable_label_source", "value_labels_source",
    "resolution_kind", "closed_by_source", "proposed_variable_label",
    "proposed_value_labels", "recovered_from_sibling", "observed_count",
    "unlabelled_count")


# ---------------------------------------------------------------------------
# the data frames
# ---------------------------------------------------------------------------

def _household_frame() -> pd.DataFrame:
    """One row per household, hhid 1001..1060, hhid exact-unique.

    The hhid values are contiguous so the id detector's density floor
    holds. The income of hhid 1030 is the numeric sentinel and the
    column maximum. The note of hhid 1005 is the text sentinel.
    """
    rows = []
    for i, hhid in enumerate(range(1001, 1061)):
        rows.append({
            "hhid": hhid,
            "region": 1 + (hhid % 2),
            "hh_size": 2 + (hhid % 3),
            "income": float(SENTINEL_NUMBER) if hhid == 1030
            else 500.5 + (hhid - 1000) * 1.25,
            "hh_note": SENTINEL_TEXT if hhid == 1005 else f"hh addr {i + 1}",
        })
    return pd.DataFrame(rows)


def _persons_frame(first_hhid: int, households: int, persid_base: int,
                   prefix: str, members_of_three: bool) -> pd.DataFrame:
    """One row per person, keyed by the composite (hhid, pid).

    The hhid repeats per member, which is the grouping-key shape the
    m:1 detector needs: 60 distinct values, more than 100 rows, small
    groups. The persid is a dense per-file person id whose value ranges
    never overlap between the two person files, so the analyzer can
    prove the files hold different people and propose the append. The
    two files carry different row counts on purpose: equal counts would
    read as the same people delivered twice. The wage of the second
    member of the tenth household is the numeric sentinel and the
    column maximum. One contact cell is the text sentinel.
    """
    rows = []
    seq = 0
    for offset in range(households):
        hhid = first_hhid + offset
        members = 3 if members_of_three else (2 + offset % 2)
        for pid in range(1, members + 1):
            seq += 1
            rows.append({
                "hhid": hhid,
                "pid": pid,
                "persid": persid_base + seq,
                "age": 15 + ((hhid * 3 + pid * 7) % 60),
                "sex": 1 + ((hhid + pid) % 2),
                "empstat": 1 + ((hhid + pid) % 3),
                "wage": float(SENTINEL_NUMBER)
                if (hhid == first_hhid + 9 and pid == 2)
                else 100.5 + (hhid % 50) * 3 + pid,
                "wage_unit": 1 + (pid % 3),
                "contact": SENTINEL_TEXT if seq == 4
                else f"{prefix} addr {seq}",
            })
    return pd.DataFrame(rows)


_HOUSEHOLD_LABELS = {
    "hhid": "Household id", "region": "Region", "hh_size": "Household size",
    "income": "Household income", "hh_note": "Address note"}
_HOUSEHOLD_VALUE_LABELS = {"region": {1: "Urban", 2: "Rural"}}
_PERSON_LABELS = {
    "hhid": "Household id", "pid": "Person number", "persid": "Person id",
    "age": "Age in years", "sex": "Sex of person",
    "empstat": "Employment status", "wage": "Monthly wage",
    "wage_unit": "Wage unit", "contact": "Contact note"}
_PERSON_VALUE_LABELS = {
    "sex": {1: "Male", 2: "Female"},
    "empstat": {1: "Employed", 2: "Unemployed", 3: "Out of labor force"},
    "wage_unit": {1: "Hour", 2: "Week", 3: "Month"}}


def _write_dta(frame: pd.DataFrame, path: Path, labels: dict | None,
               value_labels: dict | None) -> None:
    kwargs: dict[str, Any] = {}
    if labels:
        kwargs["column_labels"] = labels
    if value_labels:
        kwargs["variable_value_labels"] = value_labels
    pyreadstat.write_dta(frame, str(path), **kwargs)


# ---------------------------------------------------------------------------
# the completeness reports, from the real checker
# ---------------------------------------------------------------------------

def _completeness_module():
    varprofile = str(CODES / "varprofile")
    if varprofile not in sys.path:
        sys.path.insert(0, varprofile)
    import completeness  # noqa: PLC0415
    return completeness


def _write_completeness(survey: Path, metadata_dir: Path,
                        datasets: list[Path]) -> list[Path]:
    """Run the real checker per dataset, in the real layout.

    One dataset writes the flat metadata/variable_completeness.json.
    Several datasets write one report per dataset under
    metadata/variable_completeness/, mirroring the dataset path, the
    same layout run_harmonization_prep and load_completeness use.
    """
    comp = _completeness_module()
    several = len(datasets) > 1
    root = (metadata_dir / "variable_completeness") if several else metadata_dir
    written: list[Path] = []
    for dataset in datasets:
        summary = comp.check(survey, dataset)
        target = comp.output_dir_for(dataset, survey, root, several=several)
        comp.write_reports(summary, target)
        written.append(target / "variable_completeness.json")
    return written


# ---------------------------------------------------------------------------
# the mini GLD schema tree
# ---------------------------------------------------------------------------

def _schema_doc(*, variable_id: str, canonical_label: str,
                variable_name: str, module_id: str, mapping_role: str,
                data_type: str, value_codes: list[tuple[int, str]] | None,
                derived_from: list[str], keywords: list[str],
                sections: list[str], definition: str,
                extra_body: str = "") -> str:
    """One VAR-*.md document in the real front-matter layout."""
    if value_codes is None:
        codes_block = "value_codes: null"
    else:
        lines = ["value_codes:"]
        for value, label in value_codes:
            lines.append(f"  - value: {value}")
            lines.append(f'    label: "{label}"')
        codes_block = "\n".join(lines)
    if derived_from:
        derived_block = "derived_from:\n" + "\n".join(
            f"  - {item}" for item in derived_from)
    else:
        derived_block = "derived_from: []"
    keyword_block = "\n".join(f'    - "{word}"' for word in keywords)
    section_block = "\n".join(f'    - "{word}"' for word in sections)
    return f"""---
# ================================================================
# VARIABLE SPECIFICATION - GLD Canonical Variable Schema v0.1
# ================================================================

# --- Identity ---
variable_id: {variable_id}
canonical_label: "{canonical_label}"
variable_name: {variable_name}
module_id: {module_id}
gld_version: "1.0"
schema_version: "0.1"
status: draft
tier: "TO BE DEFINED"

# --- Nature of the variable ---
unit_of_analysis: individual
mapping_role: {mapping_role}
data_type: {data_type}

# --- Allowed output values ---
{codes_block}
allowed_range: null

# --- Derivation graph ---
{derived_block}
derives_to: []

# --- Country parameter declarations ---
country_parameters: []

# --- Prerequisites ---
prerequisites: []

# --- Cross-references ---
rules: []
exceptions: []
external_standards: []

# --- Discovery hints ---
source_hints:
  question_keywords:
{keyword_block}
  typical_section_names:
{section_block}
---

## Definition

{definition}
{extra_body}"""


def make_mini_schema(schema_root: Path) -> list[Path]:
    """Six concepts under an injectable root: five atomic, one
    derived_preferred. The derived one exists so a test can prove the
    mapping_role skip. Returns the written file paths."""
    schema_root = Path(schema_root)
    docs = [
        ("DEM", _schema_doc(
            variable_id="VAR-age", canonical_label="Age in years",
            variable_name="age", module_id="MOD-DEM",
            mapping_role="atomic", data_type="numeric_integer",
            value_codes=None, derived_from=[],
            keywords=["age", "years"], sections=["Demographics"],
            definition="`age` is the GLD variable for age in years.")),
        ("DEM", _schema_doc(
            variable_id="VAR-hsize", canonical_label="Household size",
            variable_name="hsize", module_id="MOD-DEM",
            mapping_role="atomic", data_type="numeric_integer",
            value_codes=None, derived_from=[],
            keywords=["household", "size", "members"],
            sections=["Demographics"],
            definition="`hsize` is the GLD variable for the number of "
                       "household members.")),
        ("GEO", _schema_doc(
            variable_id="VAR-urban", canonical_label="Urban location",
            variable_name="urban", module_id="MOD-GEO",
            mapping_role="atomic", data_type="binary",
            value_codes=[(0, "Rural"), (1, "Urban")], derived_from=[],
            keywords=["urban", "rural", "area"], sections=["Geography"],
            definition="`urban` is the GLD variable for an urban "
                       "location of the household.")),
        ("LAB", _schema_doc(
            variable_id="VAR-lstatus", canonical_label="Labor status",
            variable_name="lstatus", module_id="MOD-LAB",
            mapping_role="atomic", data_type="categorical_unordered",
            value_codes=[(1, "Employed"), (2, "Unemployed"),
                         (3, "Not in labor force")], derived_from=[],
            keywords=["employment", "work", "status"],
            sections=["Labor"],
            definition="`lstatus` is the GLD variable for the labor "
                       "force status of the person.")),
        ("LAB", _schema_doc(
            variable_id="VAR-wage_no_compen",
            canonical_label="Wage payment",
            variable_name="wage_no_compen", module_id="MOD-LAB",
            mapping_role="atomic", data_type="numeric_continuous",
            value_codes=None, derived_from=[],
            keywords=["wage", "salary", "earnings"], sections=["Labor"],
            definition="`wage_no_compen` is the GLD variable for the "
                       "wage payment in the main job.",
            extra_body="\n## Construction note\n\nRecord the wage "
                       "amount together with the unit variable that "
                       "states the payment period. The amount alone "
                       "does not identify the concept.\n")),
        ("EDU", _schema_doc(
            variable_id="VAR-educat4",
            canonical_label="Education level, 4 categories",
            variable_name="educat4", module_id="MOD-EDU",
            mapping_role="derived_preferred",
            data_type="categorical_ordered",
            value_codes=[(1, "No education"), (2, "Primary"),
                         (3, "Secondary"), (4, "Post-secondary")],
            derived_from=["VAR-educat_orig"],
            keywords=["education", "level"], sections=["Education"],
            definition="`educat4` is the GLD variable for the highest "
                       "education level in four categories. It is "
                       "derived from the original education variable.")),
    ]
    written: list[Path] = []
    for module, doc in docs:
        folder = schema_root / module
        folder.mkdir(parents=True, exist_ok=True)
        name = doc.split("variable_id: ", 1)[1].split("\n", 1)[0]
        path = folder / f"{name}.md"
        path.write_text(doc, encoding="utf-8")
        written.append(path)
    return written


# ---------------------------------------------------------------------------
# the survey builders
# ---------------------------------------------------------------------------

def _survey_skeleton(root: Path) -> tuple[Path, Path, Path]:
    """The practice layout: the survey root holds the raw master folder
    with Data/Stata, and later the sibling _A_GLD work folder. The
    metadata folder sits beside the survey, as the pipeline uses it."""
    root = Path(root)
    survey = root / SURVEY_NAME
    stata_dir = survey / MASTER_NAME / "Data" / "Stata"
    stata_dir.mkdir(parents=True, exist_ok=True)
    metadata_dir = root / "metadata"
    metadata_dir.mkdir(parents=True, exist_ok=True)
    return survey, stata_dir, metadata_dir


def _finish(root: Path, survey: Path, stata_dir: Path, metadata_dir: Path,
            datasets: list[Path], schema_root: Path | None) -> dict[str, Any]:
    if schema_root is None:
        schema_root = Path(root) / "GLD Schema"
    schema_files = make_mini_schema(schema_root)
    completeness = _write_completeness(survey, metadata_dir, datasets)
    return {
        "survey": survey,
        "stata_dir": stata_dir,
        "metadata_dir": metadata_dir,
        "schema_root": Path(schema_root),
        "schema_files": schema_files,
        "datasets": datasets,
        "completeness": completeness,
    }


def make_mini_survey(root: Path, *, schema_root: Path | None = None,
                     with_running_id: bool = False) -> dict[str, Any]:
    """The main fixture: three labelled datasets, one provable m:1
    merge, one provable append, per-dataset completeness reports, and
    the six-concept schema.

    household.dta is the "1" side: hhid unique, 60 rows. The persons of
    those households sit in persons_visit1.dta, so the pair merges m:1
    on hhid. persons_visit2.dta holds the persons of 60 OTHER
    households with the same columns, so the two person files are
    append twins that provably hold different people.

    with_running_id=True adds a rowno column to both person files that
    runs 1..n and is exact-unique on both sides. That is the hazard
    material for the running-id tripwire tests. The default keeps it
    out, so the base fixture's static report stays clean.
    """
    survey, stata_dir, metadata_dir = _survey_skeleton(root)
    household = _household_frame()
    visit1 = _persons_frame(1001, 60, 100000, "v1", members_of_three=True)
    visit2 = _persons_frame(1061, 60, 200000, "v2", members_of_three=False)
    if with_running_id:
        visit1 = visit1.assign(rowno=range(1, len(visit1) + 1))
        visit2 = visit2.assign(rowno=range(1, len(visit2) + 1))
    person_labels = dict(_PERSON_LABELS)
    if with_running_id:
        person_labels["rowno"] = "Running row number"
    paths = [stata_dir / "household.dta",
             stata_dir / "persons_visit1.dta",
             stata_dir / "persons_visit2.dta"]
    _write_dta(household, paths[0], _HOUSEHOLD_LABELS,
               _HOUSEHOLD_VALUE_LABELS)
    _write_dta(visit1, paths[1], person_labels, _PERSON_VALUE_LABELS)
    _write_dta(visit2, paths[2], person_labels, _PERSON_VALUE_LABELS)
    return _finish(root, survey, stata_dir, metadata_dir, paths, schema_root)


def make_lone_survey(root: Path, *,
                     schema_root: Path | None = None) -> dict[str, Any]:
    """One labelled dataset. The completeness report sits at the flat
    metadata/variable_completeness.json, the single-dataset layout."""
    survey, stata_dir, metadata_dir = _survey_skeleton(root)
    path = stata_dir / "household.dta"
    _write_dta(_household_frame(), path, _HOUSEHOLD_LABELS,
               _HOUSEHOLD_VALUE_LABELS)
    return _finish(root, survey, stata_dir, metadata_dir, [path], schema_root)


def make_unlabelled_survey(root: Path, *,
                           schema_root: Path | None = None) -> dict[str, Any]:
    """Two datasets with no labels anywhere: no variable labels and no
    value labels. The pair still merges m:1 on hhid."""
    survey, stata_dir, metadata_dir = _survey_skeleton(root)
    paths = [stata_dir / "household.dta", stata_dir / "persons_visit1.dta"]
    _write_dta(_household_frame(), paths[0], None, None)
    _write_dta(_persons_frame(1001, 60, 100000, "v1", members_of_three=True),
               paths[1], None, None)
    return _finish(root, survey, stata_dir, metadata_dir, paths, schema_root)
