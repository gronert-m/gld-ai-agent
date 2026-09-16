#!/usr/bin/env python3
"""Unit tests for the dataset comparison layer.

Runs under pytest (``pytest app/scripts/tests/test_dataset_profile.py``) and
also standalone (``python3 app/scripts/tests/test_dataset_profile.py``, prints a
PASS/FAIL summary and exits non-zero on failure).

Every profile here is built BY HAND. No data file is read, nothing is written to
disk, and no reader library is exercised, which is the property the module's own
docstring claims for its design: "A profile is a plain object you can build by
hand, so every comparison rule is unit-testable with no data files on disk at
all."

Covers the six criteria in ``compare_profiles`` one at a time (each must fail a
comparison when it alone is violated), the deliberate format asymmetry on
criterion 6, the numeric tolerance boundary from both sides, the not_checked
verdict, the column_wiped rule, the differing-kind character-length fallback
(the ``tostring`` case), and the Stata rename simulation feeding ``_align_columns``.
"""

from __future__ import annotations

import sys
from pathlib import Path
from unittest import mock

# The scripts import each other as top-level modules, so the scripts dir must be
# on sys.path for the module under test to import.
SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from dataset_profile import (
    NUMERIC_ATOL,
    NUMERIC_RTOL,
    ColumnProfile,
    DatasetProfile,
    _align_columns,
    compare_profiles,
    normalize_name,
    numbers_agree,
    stata_name_map,
    stata_safe_name,
)


# --- builders --------------------------------------------------------------
#
# These mirror what _profile_column and _profile_frame produce, so a profile
# built here is the same shape the readers hand to compare_profiles. `key` is
# always derived through the real normalize_name, because that is what
# alignment matches on and hardcoding it here would test the wrong thing.

def numeric_col(
    name: str,
    *,
    mean: float = 3.0,
    median: float = 3.0,
    vmin: float = 1.0,
    vmax: float = 5.0,
    n_missing: int = 0,
    lengths: tuple[float, float, float] = (1.0, 1.0, 1.0),
    n_distinct: int = 5,
) -> ColumnProfile:
    return ColumnProfile(
        name=name, key=normalize_name(name), kind="numeric", n_missing=n_missing,
        mean=mean, median=median, vmin=vmin, vmax=vmax,
        len_p25=lengths[0], len_p50=lengths[1], len_p75=lengths[2],
        n_distinct=n_distinct,
    )


def text_col(
    name: str,
    *,
    lengths: tuple[float, float, float] = (4.0, 4.0, 4.0),
    n_missing: int = 0,
    n_distinct: int = 5,
) -> ColumnProfile:
    return ColumnProfile(
        name=name, key=normalize_name(name), kind="text", n_missing=n_missing,
        len_p25=lengths[0], len_p50=lengths[1], len_p75=lengths[2],
        n_distinct=n_distinct,
    )


def empty_col(name: str, *, n_missing: int = 5) -> ColumnProfile:
    """A column with no values at all, which is what _kind_of calls "empty"."""
    return ColumnProfile(
        name=name, key=normalize_name(name), kind="empty", n_missing=n_missing,
        n_distinct=0,
    )


def dataset(
    ext: str,
    columns: list[ColumnProfile],
    *,
    n_rows: int = 5,
    n_cols: int | None = None,
    stem: str = "d",
    read_ok: bool = True,
    error: str = "",
) -> DatasetProfile:
    return DatasetProfile(
        path=Path(f"/nowhere/{stem}{ext}"),
        ext=ext,
        sheet=None,
        n_rows=n_rows,
        n_cols=len(columns) if n_cols is None else n_cols,
        columns=columns,
        read_ok=read_ok,
        error=error,
    )


def standard_pair() -> tuple[DatasetProfile, DatasetProfile]:
    """A .dta and a .sav that agree on every one of the six criteria."""
    def cols() -> list[ColumnProfile]:
        return [
            numeric_col("pid", mean=3.0, median=3.0, vmin=1.0, vmax=5.0),
            numeric_col("wage", mean=250.0, median=240.0, vmin=100.0, vmax=400.0, lengths=(3.0, 3.0, 3.0)),
            text_col("region", lengths=(4.0, 5.0, 6.0)),
        ]
    return dataset(".dta", cols()), dataset(".sav", cols())


def reasons_text(result) -> str:
    return " | ".join(result.hard_reasons)


# --- the control case ------------------------------------------------------

def test_identical_profiles_agree():
    """The baseline. Nothing here may fire, or the check is over-sensitive."""
    ref, other = standard_pair()
    result = compare_profiles(ref, other)
    assert result.verdict == "agrees", reasons_text(result)
    assert result.reason == ""
    assert result.hard_reasons == []
    assert result.weak_reasons == []


# --- criterion 1: row count ------------------------------------------------

def test_row_count_difference_fails():
    """5 rows against 4 is a hard difference, and it is the headline reason."""
    ref, other = standard_pair()
    other.n_rows = 4
    result = compare_profiles(ref, other)
    assert result.verdict == "disagrees"
    assert result.reason == "row_count"
    assert "row_count: 5 vs 4" in result.hard_reasons


def test_row_count_is_reported_ahead_of_numeric_drift():
    """A dropped row also moves the means; the row count must still be reason[0].

    Reporting "numeric_summary" for a dropped row sends the reviewer to the
    wrong place, which is why compare_profiles runs the shape checks first.
    """
    ref, other = standard_pair()
    other.n_rows = 4
    other.columns[0].mean = 2.5
    result = compare_profiles(ref, other)
    assert result.reason == "row_count"
    assert any(r.startswith("numeric_summary") for r in result.hard_reasons)


# --- criterion 2: column count ---------------------------------------------

def test_column_count_difference_fails():
    """n_cols alone, with an identical column list, is enough to fail."""
    ref, other = standard_pair()
    other.n_cols = 4
    result = compare_profiles(ref, other)
    assert result.verdict == "disagrees"
    assert result.reason == "column_count"
    assert "column_count: 3 vs 4" in result.hard_reasons


def test_extra_column_on_the_candidate_fails():
    """The realistic form: one side genuinely carries a column the other lacks."""
    ref, other = standard_pair()
    other.columns.append(numeric_col("extra"))
    other.n_cols = len(other.columns)
    result = compare_profiles(ref, other)
    assert result.verdict == "disagrees"
    assert result.reason == "column_count"


# --- criterion 3: the set of variable names --------------------------------

def test_different_variable_name_fails():
    """Same width, same values, one renamed column: unaligned, so hard."""
    ref, other = standard_pair()
    other.columns[1] = numeric_col("salary", mean=250.0, median=240.0,
                                   vmin=100.0, vmax=400.0, lengths=(3.0, 3.0, 3.0))
    result = compare_profiles(ref, other)
    assert result.verdict == "disagrees"
    assert result.reason == "unaligned_column"
    assert "unaligned_column: wage" in result.hard_reasons


def test_genuinely_different_names_are_not_matched():
    """Two files sharing no column name must not align end to end.

    This is the third alignment pass that was deliberately removed: pairing by
    position whenever the widths happened to agree. Equal width and equal values
    here, and every column must still come out unaligned.
    """
    ref = dataset(".dta", [numeric_col("alpha"), numeric_col("beta")])
    other = dataset(".sav", [numeric_col("gamma"), numeric_col("delta")])
    pairs, unaligned, notes = _align_columns(ref, other)
    assert pairs == []
    assert unaligned == ["alpha", "beta"]
    assert notes == []
    result = compare_profiles(ref, other)
    assert result.verdict == "disagrees"
    assert result.reason == "unaligned_column"


def test_case_and_whitespace_similarity_is_unverified_evidence():
    """Cosmetic similarity cannot establish an import rename."""
    ref = dataset(".dta", [text_col("region")])
    other = dataset(".sav", [text_col("  Region ")])
    pairs, unaligned, _ = _align_columns(ref, other)
    assert pairs == [] and unaligned == ["region"]
    assert compare_profiles(ref, other).verdict == "not_checked"


def test_exact_names_are_reserved_globally_despite_case_and_reordered_columns():
    ref = dataset(".dta", [numeric_col("A", mean=1), numeric_col("a", mean=99)])
    other = dataset(".sav", [numeric_col("a", mean=99), numeric_col("A", mean=1)])
    pairs, unaligned, _ = _align_columns(ref, other)
    assert [(left.name, right.name) for left, right in pairs] == [("A", "A"), ("a", "a")]
    assert not unaligned
    assert compare_profiles(ref, other).verdict == "agrees"


def test_ambiguous_casefold_candidates_are_never_first_wins():
    ref = dataset(".dta", [numeric_col("A"), numeric_col("a ")])
    other = dataset(".sav", [numeric_col("a"), numeric_col(" A ")])
    pairs, unmatched, notes = _align_columns(ref, other)
    assert not pairs and unmatched == ["A", "a "]
    assert any("ambiguous_column_identity" in note for note in notes)
    assert compare_profiles(ref, other).verdict == "not_checked"


def test_duplicate_exact_names_are_ambiguous_even_with_matching_summaries():
    ref = dataset(".dta", [numeric_col("A"), numeric_col("B")])
    other = dataset(".sav", [numeric_col("A"), numeric_col("A")])
    result = compare_profiles(ref, other)
    assert result.verdict == "not_checked" and result.reason == "ambiguous_column_identity"


def test_existing_dta_names_are_case_sensitive():
    result = compare_profiles(dataset(".dta", [numeric_col("A")]),
                              dataset(".dta", [numeric_col("a")]))
    assert result.verdict == "disagrees" and result.reason == "unaligned_column"


def test_normalize_name_collapses_case_and_internal_whitespace():
    assert normalize_name("  Region  Code ") == "region code"
    assert normalize_name("REGION") == "region"


# --- criterion 4: character-length distribution for text columns ------------

def test_text_length_difference_fails():
    """A text column whose length percentiles moved is a hard difference."""
    for stat, index in (("len_p25", 0), ("len_p50", 1), ("len_p75", 2)):
        ref, other = standard_pair()
        lengths = [4.0, 5.0, 6.0]
        lengths[index] += 3.0
        other.columns[2] = text_col("region", lengths=tuple(lengths))
        result = compare_profiles(ref, other)
        assert result.verdict == "disagrees", stat
        assert result.reason == "text_length", stat
        assert any(stat in r for r in result.hard_reasons), stat


def test_text_distinct_count_is_weak_and_never_fails():
    """Distinct values are not one of the six, so they are recorded, not fatal."""
    ref, other = standard_pair()
    other.columns[2].n_distinct = 2
    result = compare_profiles(ref, other)
    assert result.verdict == "agrees", reasons_text(result)
    assert any(r.startswith("text_distinct") for r in result.weak_reasons)


def test_numeric_columns_are_not_judged_on_text_lengths():
    """Criterion 5 owns a numeric/numeric pair; the length percentiles do not.

    The percentiles are computed for every kind so the differing-kind fallback
    has something to measure. They must not start deciding same-kind numeric
    comparisons, which the readers legitimately disagree about (int8 against
    float64 storage).
    """
    ref, other = standard_pair()
    other.columns[0].len_p25 = 99.0
    other.columns[0].len_p50 = 99.0
    other.columns[0].len_p75 = 99.0
    assert compare_profiles(ref, other).verdict == "agrees"


# --- criterion 5: numeric mean, median, min, max ----------------------------

def test_each_numeric_summary_difference_fails():
    """mean, median, min and max each fail the comparison on their own."""
    for stat in ("mean", "median", "vmin", "vmax"):
        ref, other = standard_pair()
        setattr(other.columns[1], stat, getattr(other.columns[1], stat) + 10.0)
        result = compare_profiles(ref, other)
        assert result.verdict == "disagrees", stat
        assert result.reason == "numeric_summary", stat
        assert any(f"{stat} " in r for r in result.hard_reasons), stat


def test_tolerance_constants_are_what_the_boundary_tests_assume():
    """The two tests below use literal numbers on purpose.

    Deriving the boundary from the constants would make those tests move with
    any change to them, so loosening the tolerance a hundredfold would still
    pass. The band is part of the specification, so it is written out here and
    the constants are checked against it.
    """
    assert NUMERIC_RTOL == 1e-4
    assert NUMERIC_ATOL == 1e-6


def test_numeric_tolerance_just_inside_passes():
    """abs(a - b) <= max(ATOL, RTOL * abs(b)); at b = 1000 the band is 0.1."""
    ref, other = standard_pair()
    other.columns[1].mean = 1000.0
    ref.columns[1].mean = 1000.0999          # 0.0999 off, inside the 0.1 band
    result = compare_profiles(ref, other)
    assert result.verdict == "agrees", reasons_text(result)


def test_numeric_tolerance_just_outside_fails():
    ref, other = standard_pair()
    other.columns[1].mean = 1000.0
    ref.columns[1].mean = 1000.1001          # 0.1001 off, outside the 0.1 band
    result = compare_profiles(ref, other)
    assert result.verdict == "disagrees", "a difference outside the band must fail"
    assert result.reason == "numeric_summary"


def test_absolute_floor_applies_when_the_reference_value_is_zero():
    """A mean of exactly zero must not demand exact float equality.

    With b = 0 the relative term vanishes, so the 1e-6 floor is the whole band.
    """
    assert numbers_agree(5e-7, 0.0)
    assert not numbers_agree(5e-6, 0.0)


def test_numbers_agree_handles_none_on_purpose():
    """Two Nones agree, one None does not: nobody measured vs one side did."""
    assert numbers_agree(None, None)
    assert not numbers_agree(1.0, None)
    assert not numbers_agree(None, 1.0)


# --- criterion 6: missing counts, and the one format asymmetry --------------

def test_missing_count_difference_fails_between_stata_and_spss():
    """Both formats can carry a missing value, so a difference is real."""
    ref, other = standard_pair()   # .dta and .sav
    other.columns[0].n_missing = 2
    result = compare_profiles(ref, other)
    assert result.verdict == "disagrees"
    assert result.reason == "missing_count"
    assert "missing_count: pid 0 vs 2" in result.hard_reasons


def test_missing_count_difference_is_reported_but_weak_against_a_csv():
    """A CSV cannot carry an SPSS user-missing code, so this must not fail.

    It must still be REPORTED. A difference that is silently dropped is
    indistinguishable from a difference that never happened.
    """
    ref, _ = standard_pair()
    other = dataset(".csv", [c for c in standard_pair()[1].columns])
    other.columns[0].n_missing = 2
    result = compare_profiles(ref, other)
    assert result.verdict == "agrees", reasons_text(result)
    assert any(r.startswith("missing_count") for r in result.weak_reasons)


def test_missing_count_asymmetry_holds_in_both_directions():
    """Which side is the CSV must not matter, nor which delimited format it is."""
    for ref_ext, other_ext in ((".csv", ".dta"), (".dta", ".csv"),
                               (".sav", ".xlsx"), (".xlsx", ".sav"),
                               (".dta", ".tsv")):
        a, b = standard_pair()
        ref = dataset(ref_ext, a.columns)
        other = dataset(other_ext, b.columns)
        other.columns[0].n_missing = 2
        result = compare_profiles(ref, other)
        assert result.verdict == "agrees", f"{ref_ext} vs {other_ext}: {reasons_text(result)}"
        assert any(r.startswith("missing_count") for r in result.weak_reasons), \
            f"{ref_ext} vs {other_ext}: the difference was not reported at all"


def test_missing_count_difference_fails_between_two_stata_files():
    """.dta against .dta is the other missing-capable pairing."""
    a, b = standard_pair()
    ref = dataset(".dta", a.columns, stem="x")
    other = dataset(".dta", b.columns, stem="y")
    other.columns[0].n_missing = 1
    result = compare_profiles(ref, other)
    assert result.verdict == "disagrees"
    assert result.reason == "missing_count"


# --- a column wiped out on one side ----------------------------------------

def test_column_wiped_is_hard_even_against_a_csv():
    """Five numbers on one side and nothing at all on the other.

    The criterion 6 exception is about a CSV not distinguishing "refused, coded
    99" from the number 99. It has nothing to say about an empty column, so this
    stays hard in every format pair.
    """
    for other_ext in (".csv", ".xlsx", ".sav", ".dta"):
        ref, _ = standard_pair()
        other = dataset(other_ext, [
            numeric_col("pid", mean=3.0, median=3.0, vmin=1.0, vmax=5.0),
            empty_col("wage"),
            text_col("region", lengths=(4.0, 5.0, 6.0)),
        ])
        result = compare_profiles(ref, other)
        assert result.verdict == "disagrees", other_ext
        assert any(r.startswith("column_wiped") for r in result.hard_reasons), other_ext


def test_two_empty_columns_do_not_fight():
    """Empty on both sides is not a difference."""
    ref = dataset(".dta", [numeric_col("pid"), empty_col("note")])
    other = dataset(".csv", [numeric_col("pid"), empty_col("note")])
    assert compare_profiles(ref, other).verdict == "agrees"


# --- a column whose kind differs: the deliberate tostring case --------------

def test_numeric_against_text_does_not_fail_on_the_type_alone():
    """111..555 in the .dta against "111".."555" in the .csv is `tostring`.

    The converter do-files run tostring on identifiers on purpose, so a kind
    difference must be a note. The same characters on both sides means the
    length percentiles agree and the column passes.
    """
    ref = dataset(".dta", [numeric_col("code", mean=333.0, median=333.0,
                                       vmin=111.0, vmax=555.0,
                                       lengths=(3.0, 3.0, 3.0))])
    other = dataset(".csv", [text_col("code", lengths=(3.0, 3.0, 3.0))])
    result = compare_profiles(ref, other)
    assert result.verdict == "agrees", reasons_text(result)
    assert any("kind differs" in n for n in result.notes)


def test_numeric_against_text_still_checks_the_values():
    """111..555 against "A1".."A5" must fail. Lengths are 3 against 2.

    This is the hole the length fallback closed: criterion 5 needs both sides
    numeric and criterion 4 needs both sides text, so a column that changed kind
    used to fall between them and nothing about its values was measured.
    """
    ref = dataset(".dta", [numeric_col("code", mean=333.0, median=333.0,
                                       vmin=111.0, vmax=555.0,
                                       lengths=(3.0, 3.0, 3.0))])
    other = dataset(".csv", [text_col("code", lengths=(2.0, 2.0, 2.0))])
    result = compare_profiles(ref, other)
    assert result.verdict == "disagrees"
    assert result.reason == "text_length"
    assert any("text_length" in r for r in result.hard_reasons)


def test_kind_difference_is_never_itself_a_hard_reason():
    """Whatever else happens, "kind differs" belongs in notes, not hard_reasons."""
    ref = dataset(".dta", [numeric_col("code", lengths=(3.0, 3.0, 3.0))])
    other = dataset(".csv", [text_col("code", lengths=(2.0, 2.0, 2.0))])
    result = compare_profiles(ref, other)
    assert not any("kind differs" in r for r in result.hard_reasons)
    assert any("kind differs" in n for n in result.notes)


# --- criterion 7 in the spec: a file that could not be read -----------------

def test_unreadable_reference_gives_not_checked():
    _, other = standard_pair()
    ref = dataset(".nesstar", [], n_rows=0, n_cols=0, read_ok=False,
                  error="unsupported_extension:.nesstar")
    result = compare_profiles(ref, other)
    assert result.verdict == "not_checked"
    assert result.reason == "unreadable"
    assert any("unsupported_extension" in n for n in result.notes)


def test_unreadable_candidate_gives_not_checked():
    ref, _ = standard_pair()
    other = dataset(".csv", [], n_rows=0, n_cols=0, read_ok=False,
                    error="content_not_tabular")
    result = compare_profiles(ref, other)
    assert result.verdict == "not_checked"
    assert any("content_not_tabular" in n for n in result.notes)


def test_unreadable_never_becomes_disagrees():
    """An unreadable profile has 0 rows and 0 columns, which would otherwise
    trip criteria 1 and 2. Failing to look is not the same as looking and
    finding a difference, and it must not be reported as one."""
    ref, _ = standard_pair()
    other = dataset(".csv", [], n_rows=0, n_cols=0, read_ok=False, error="read_failed:ParserError")
    result = compare_profiles(ref, other)
    assert result.verdict != "disagrees"
    assert result.hard_reasons == []


def test_both_sides_unreadable_names_both_files():
    ref = dataset(".nesstar", [], n_rows=0, n_cols=0, stem="a", read_ok=False, error="e1")
    other = dataset(".nesstar", [], n_rows=0, n_cols=0, stem="b", read_ok=False, error="e2")
    result = compare_profiles(ref, other)
    assert result.verdict == "not_checked"
    assert len(result.notes) == 2


# --- the Stata rename simulation -------------------------------------------

def test_stata_safe_name_over_the_length_limit():
    long_name = "Previous_work_experience_last_8_years_detail"
    assert len(long_name) > 32
    assert stata_safe_name(long_name, 1) == "_v1"


def test_stata_safe_name_illegal_character():
    assert stata_safe_name("@15", 2) == "_v2"


def test_stata_safe_name_leaves_a_legal_name_alone():
    assert stata_safe_name("Region", 1) == "region"
    assert stata_safe_name("_v1", 1) == "_v1"


def test_stata_name_map_numbers_renames_in_order():
    """The _vN counter advances only on a rename, not on every column.

    Fixture S3's wide.sav: the illegal name sits at index 1 and becomes _v1,
    the first over-long name sits at index 3 and becomes _v2.
    """
    names = ["hhid", "@15", "urban",
             "Previous_work_experience_last_8_years_detail", "wage", "region"]
    mapping = stata_name_map(names)
    assert mapping["@15"] == "_v1"
    assert mapping["Previous_work_experience_last_8_years_detail"] == "_v2"
    assert mapping["hhid"] == "hhid"
    assert mapping["urban"] == "urban"


def test_stata_name_map_does_not_collide_with_an_existing_v1():
    """Stata will not hand out a name the file already uses.

    Without this, two originals mapped to one simulated name and a correct
    conversion reported "none agree" with unaligned_column: _v2.
    """
    mapping = stata_name_map(["_v1", "x@1"])
    assert mapping == {"_v1": "_v1", "x@1": "_v2"}
    assert len(set(mapping.values())) == 2


def test_stata_name_map_steps_past_several_reserved_names():
    mapping = stata_name_map(["_v1", "_v2", "bad@one", "also bad!"])
    assert mapping["bad@one"] == "_v3"
    assert mapping["also bad!"] == "_v4"


def test_legacy_rename_predictions_are_unverified_dta_as_reference():
    ref = dataset(".dta", [numeric_col("hhid"), numeric_col("_v1"), numeric_col("_v2")])
    other = dataset(".sav", [
        numeric_col("hhid"),
        numeric_col("@15"),
        numeric_col("Previous_work_experience_last_8_years_detail"),
    ])
    pairs, unaligned, notes = _align_columns(ref, other)
    assert unaligned == ["_v1", "_v2"]
    assert len(pairs) == 1
    assert any("predicted rename" in n for n in notes)
    result = compare_profiles(ref, other)
    assert result.verdict == "not_checked", reasons_text(result)
    assert any("predicted rename" in n for n in result.notes)


def test_legacy_rename_predictions_are_unverified_sav_as_reference():
    ref = dataset(".sav", [
        numeric_col("hhid"),
        numeric_col("@15"),
        numeric_col("Previous_work_experience_last_8_years_detail"),
    ])
    other = dataset(".dta", [numeric_col("hhid"), numeric_col("_v1"), numeric_col("_v2")])
    pairs, unaligned, notes = _align_columns(ref, other)
    assert unaligned == ["@15", "Previous_work_experience_last_8_years_detail"]
    assert len(pairs) == 1
    assert any("predicted rename" in n for n in notes)
    assert compare_profiles(ref, other).verdict == "not_checked"


def test_alignment_survives_a_file_that_already_holds_a_v1():
    """CSV headers _v1, bad@name, keep against the .dta Stata would really write."""
    ref = dataset(".dta", [numeric_col("_v1"), numeric_col("_v2"), numeric_col("keep")])
    other = dataset(".csv", [numeric_col("_v1"), numeric_col("bad@name"), numeric_col("keep")])
    pairs, unaligned, _ = _align_columns(ref, other)
    assert unaligned == ["_v2"]
    assert len(pairs) == 2
    # The _v1 on each side must be paired with the other _v1, not stolen by the
    # renamed bad@name.
    paired = {a.name: b.name for a, b in pairs}
    assert paired["_v1"] == "_v1"
    assert "_v2" not in paired
    assert compare_profiles(ref, other).verdict == "not_checked"


def test_a_rename_note_is_never_a_hard_reason():
    """A predicted rename is unresolved evidence rather than a hard mismatch."""
    ref = dataset(".dta", [numeric_col("_v1")])
    other = dataset(".sav", [numeric_col("@15")])
    result = compare_profiles(ref, other)
    assert result.hard_reasons == []
    assert result.notes and "predicted rename" in result.notes[0]
    assert result.verdict == "not_checked"


def test_guessed_renames_do_not_compare_unproven_column_pairs():
    ref = dataset(".dta", [numeric_col("_v1", mean=3.0)])
    other = dataset(".sav", [numeric_col("@15", mean=99.0)])
    result = compare_profiles(ref, other)
    assert result.verdict == "not_checked"
    assert result.reason == "unverified_column_identity"


def lineage_record(source_names, target_names, **extra):
    return {"status": "verified", "columns": [
        {"source_ordinal": index, "source_name": source, "target_name": target}
        for index, (source, target) in enumerate(zip(source_names, target_names), 1)],
        "source_selection": {"full_table": True, "order_preserved": True}, **extra}


def test_verified_mapping_is_used_in_both_comparison_directions():
    target = dataset(".dta", [numeric_col("_v1")])
    source = dataset(".sav", [numeric_col("@15")])
    record = lineage_record(["@15"], ["_v1"])
    with mock.patch("name_lineage.read_verified_lineage", return_value=record):
        for ref, other in ((target, source), (source, target)):
            result = compare_profiles(ref, other)
            assert result.verdict == "agrees"
            assert any("verified conversion lineage" in note for note in result.notes)


def test_verified_renamed_columns_are_still_value_checked():
    target = dataset(".dta", [numeric_col("_v1", mean=3)])
    source = dataset(".sav", [numeric_col("@15", mean=99)])
    with mock.patch("name_lineage.read_verified_lineage", return_value=lineage_record(["@15"], ["_v1"])):
        result = compare_profiles(target, source)
    assert result.verdict == "disagrees" and result.reason == "numeric_summary"


def test_verified_mapping_precedes_a_coincidental_exact_name():
    source = dataset(".csv", [numeric_col("A", mean=1), numeric_col("a", mean=99)])
    target = dataset(".dta", [numeric_col("a", mean=1), numeric_col("a1", mean=99)])
    with mock.patch("name_lineage.read_verified_lineage", return_value=lineage_record(["A", "a"], ["a", "a1"])):
        for ref, other in ((target, source), (source, target)):
            result = compare_profiles(ref, other)
            assert result.verdict == "agrees", result


def test_coincidental_exact_name_in_case_collision_is_ambiguous_without_mapping():
    source = dataset(".csv", [numeric_col("A", mean=1), numeric_col("a", mean=99)])
    target = dataset(".dta", [numeric_col("a", mean=1), numeric_col("a1", mean=99)])
    for ref, other in ((target, source), (source, target)):
        result = compare_profiles(ref, other)
        assert result.verdict == "not_checked" and result.reason == "ambiguous_column_identity"
        assert not result.hard_reasons


def test_stale_and_invalid_mapping_never_resolve_a_predicted_rename():
    source = dataset(".sav", [numeric_col("@15")])
    target = dataset(".dta", [numeric_col("_v1")])
    for status in ("stale", "invalid", "unverified"):
        with mock.patch("name_lineage.read_verified_lineage", return_value={"status": status}):
            result = compare_profiles(target, source)
        assert result.verdict == "not_checked"
        assert any(status in note for note in result.notes)


def test_verified_mapping_cannot_describe_different_cached_profile_columns():
    source = dataset(".sav", [numeric_col("@15")])
    target = dataset(".dta", [numeric_col("_v1")])
    record = lineage_record(["some_other_name"], ["_v1"])
    with mock.patch("name_lineage.read_verified_lineage", return_value=record):
        result = compare_profiles(target, source)
    assert result.verdict == "not_checked"
    assert any("profile_mismatch" in note for note in result.notes)


def test_verified_encoding_selection_accepts_aliases_but_not_different_decoders():
    source = dataset(".csv", [numeric_col("@15")])
    source.source_selection = {"encoding": "UTF-8"}
    target = dataset(".dta", [numeric_col("_v1")])
    for encoding, verdict in (("utf8", "agrees"), ("utf-8-sig", "agrees"),
                              ("cp1252", "not_checked"), ("unknown-codec", "not_checked")):
        record = lineage_record(["@15"], ["_v1"])
        record["source_selection"]["encoding"] = encoding
        with mock.patch("name_lineage.read_verified_lineage", return_value=record):
            assert compare_profiles(target, source).verdict == verdict


def test_importer_specific_non_v_rename_stays_unverified_without_a_record():
    source = dataset(".xlsx", [numeric_col("2001")])
    target = dataset(".dta", [numeric_col("C")])
    assert compare_profiles(target, source).verdict == "not_checked"


# --- standalone runner -----------------------------------------------------

def _run_standalone() -> int:
    failures = 0
    passed = 0
    for name, fn in sorted(globals().items()):
        if not name.startswith("test_") or not callable(fn):
            continue
        try:
            fn()
        except AssertionError as exc:
            failures += 1
            print(f"FAIL  {name}: {exc}")
        except Exception as exc:  # noqa: BLE001
            failures += 1
            print(f"ERROR {name}: {type(exc).__name__}: {exc}")
        else:
            passed += 1
            print(f"PASS  {name}")
    print(f"\n{passed} passed, {failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(_run_standalone())
