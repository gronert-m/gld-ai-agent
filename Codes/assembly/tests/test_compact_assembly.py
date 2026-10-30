"""Compact final assembly reuses the prep transformations without reports.

No model or network is used. Real Stata parity cases reuse the existing
synthetic surveys and compare values, row order, storage types and labels.
"""
from __future__ import annotations

import copy
import hashlib
import sys
from pathlib import Path

import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
for folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import assembly  # noqa: E402
import assembly_fixtures as fixtures  # noqa: E402
import duplicate_agent  # noqa: E402
import join_fixtures as jf  # noqa: E402
import key_tools  # noqa: E402
from test_assembly import assemble  # noqa: E402
from test_duplicate_step import run_four, run_two  # noqa: E402
from test_every_u_joins import run_prep  # noqa: E402
from test_joins_from_a_merged_u import owner_agent  # noqa: E402
from test_template_locals import STATA, batch_stata  # noqa: E402


def merge_step() -> dict:
    return {"n": 1, "operation": "merge", "input": "using.dta",
            "reason": "approved join", "key": ["id"], "expected": "1:m",
            "keep": [1, 3]}


def duplicate_entry() -> dict:
    return {"n": 1, "dataset": "master.dta", "key": ["id"],
            "resolved_key": ["id", "round", "dup_seq"], "duplicates": 2,
            "nature": "repeated rows",
            "columns": [{"name": "id", "text": False},
                        {"name": "round", "text": False},
                        {"name": "answer", "text": True}],
            "rules": [{"rule": "drop_exact"},
                      {"rule": "add_to_key", "columns": ["round"]},
                      {"rule": "keep_most_complete",
                       "missing": {"tokens": ["NA"]}},
                      {"rule": "add_sequence"}]}


def plan() -> dict:
    return {"status": "assembled", "master": "master.dta",
            "master_key": ["id"], "steps": [merge_step()]}


def assert_compact(text: str) -> None:
    for diagnostic in ("GLD_MASTER", "GLD_STEP", "GLD_DUP", "GLD_FINAL",
                       "quietly count", "duplicates report", "gld_rows",
                       "capture mkdir", "path_prep", "assembled.dta",
                       "local path_in_stata", "python"):
        assert diagnostic not in text


def test_default_diagnostic_rendering_is_unchanged():
    # Frozen from the two renderers before the diagnostics option existed.
    expected = {
        "step": "7a22fd54cea7b4efcc6c50dac4edd8665ce13b054fae2a42bad70b71f1e83404",
        "duplicate": "235451bd5e34ed919e3a854314e75e35390ccc07fc0ac8d5b83199d2fd36483d",
    }
    for name, render, obj in (("step", assembly._do_step, merge_step()),
                              ("duplicate", duplicate_agent.do_lines,
                               duplicate_entry())):
        actual = "\n".join(render(obj))
        assert hashlib.sha256(actual.encode()).hexdigest() == expected[name]
        assert render(obj) == render(obj, diagnostics=True)


def test_compact_keeps_transformations_and_does_not_mutate_plan():
    approved = plan()
    approved["duplicate_rules"] = [duplicate_entry()]
    before = copy.deepcopy(approved)
    text = assembly.compact_assembly(approved)
    assert_compact(text)
    assert approved == before
    assert 'use "`path_in_stata\'/master.dta", clear' in text
    assert "duplicates drop" in text
    assert "bysort id round (_dup_nm _dup_row): keep if _n == _N" in text
    assert "bysort id round (_dup_row): generate long dup_seq = _n" in text
    assert "sort _dup_row\ndrop _dup_row" in text
    assert "keep if inlist(_merge, 1, 3)\ndrop _merge" in text


def test_compact_accepts_one_dataset_and_bare_plan():
    approved = {"master": "master.dta", "master_key": ["id"], "steps": []}
    text = assembly.compact_assembly(approved)
    assert_compact(text)
    assert text == ('* Load the master dataset, master.dta.\n'
                    'use "`path_in_stata\'/master.dta", clear\n')


def test_compact_accepts_step_without_descriptive_reason():
    approved = plan()
    del approved["steps"][0]["reason"]
    text = assembly.compact_assembly(approved)
    assert "* Step 1. Merge using.dta." in text
    assert "keep if inlist(_merge, 1, 3)" in text


@pytest.mark.parametrize("change", [
    {"status": "planned"}, {"master": ""}, {"master_key": []},
    {"incomplete": True}, {"no_join": [{"dataset": "missing.dta"}]},
    {"left_out": [{"dataset": "missing.dta"}]}, {"reason": "no key"},
    {"steps": "merge"},
])
def test_compact_refuses_unfinished_plan(change):
    approved = plan()
    approved.update(change)
    with pytest.raises(ValueError):
        assembly.compact_assembly(approved)


def test_compact_names_the_datasets_left_out_with_no_join():
    """NEW (2026-10-30). Prep saves assembled.dta without the datasets
    that have no join, so the body builds and one comment line names them.
    The plans of 2026-10-29 also say incomplete; that alone refuses."""
    approved = plan()
    approved["no_join"] = [
        {"dataset": "p_educ.dta", "status": "no_join", "reason": "invented"},
        {"dataset": "p_labor.dta", "status": "join_does_not_fit",
         "reason": "invented"}]
    approved["incomplete"] = True
    text = assembly.compact_assembly(approved)
    assert_compact(text)
    named = [line for line in text.splitlines() if "p_educ.dta" in line]
    assert named == ["* p_educ.dta and p_labor.dta have no join to the "
                     "master, so this file does not merge them. Their "
                     "variables are not in the data."]
    assert 'use "`path_in_stata\'/master.dta", clear' in text
    # A no_join entry that names a step input, or with no status, is no
    # dataset left out with no join, and it still refuses.
    for gone in ({"dataset": "using.dta", "status": "no_join"},
                 {"dataset": "p_educ.dta"}):
        with pytest.raises(ValueError):
            assembly.compact_assembly(dict(approved, no_join=[gone]))


@pytest.mark.parametrize("change", [
    {"n": 2}, {"input": ""}, {"operation": "joinby"}, {"key": []},
    {"right_key": ["id", "other"]}, {"expected": "m:m"},
    {"keep": None}, {"keep": [1]}, {"keep": [1, 3, 3]},
])
def test_compact_refuses_invalid_step_or_unapproved_keep(change):
    approved = plan()
    approved["steps"][0].update(change)
    with pytest.raises(ValueError):
        assembly.compact_assembly(approved)


def test_compact_refuses_append_after_merge_and_unknown_duplicate_rule():
    approved = plan()
    approved["steps"].append(dict(merge_step(), n=2, operation="append"))
    with pytest.raises(ValueError, match="precede"):
        assembly.compact_assembly(approved)
    approved = plan()
    entry = duplicate_entry()
    entry["rules"] = [{"rule": "keep_first"}]
    approved["duplicate_rules"] = [entry]
    with pytest.raises(ValueError, match="unknown duplicate rule"):
        assembly.compact_assembly(approved)


def fixture_plan(root: Path, case: str) -> tuple[dict, Path, list[int]]:
    if case in ("duplicates", "compressed_duplicates", "single_sequence",
                "single_most_complete"):
        built = (run_two(root) if case == "compressed_duplicates"
                 else run_four(root))
        approved = assembly._plan_view(built["result"])
        if case.startswith("single_"):
            name = ("people.dta" if case == "single_sequence"
                    else "twice.dta")
            entry = duplicate_agent.entry_of(approved, name)
            approved = {"master": name, "master_key": entry["resolved_key"],
                        "steps": [], "duplicate_rules": [entry]}
        return approved, built["stata"], [1, 3]
    if case == "renamed_keys":
        built = run_prep(root, jf.build_owner_names, jf.OWNER_ANSWER,
                         owner_agent)
        return assembly._plan_view(built["result"]), built["stata"], [1, 3]
    builder, folder, answer, keep = {
        "append_filter": (fixtures.build, fixtures.MASTER_FOLDER,
                          fixtures.CLASSIFICATION_ANSWER, [3]),
        "padding": (fixtures.build_zero_padded, "ZER_2026_LFS_V01_M",
                    fixtures.ZERO_PADDED_ANSWER, [1, 3]),
        "shared_columns": (fixtures.build_using_only_rows, "ONL_2026_LFS_V01_M",
                           fixtures.USING_ONLY_ROWS_ANSWER, [1, 2, 3]),
        "shared_type_mismatch": (
            lambda path: fixtures.build_shared_type_mismatch(
                path, master_is_text=True),
            "MIX_2026_LFS_V01_M", fixtures.SHARED_TYPE_MISMATCH_ANSWER, [2, 3]),
    }[case]
    result, _, raw = assemble(root, builder, folder, answer)
    return assembly._plan_view(result), raw, keep


@pytest.mark.skipif(not STATA, reason="Stata is not installed here")
@pytest.mark.parametrize("case", [
    "append_filter", "padding", "shared_columns", "shared_type_mismatch",
    "renamed_keys", "duplicates", "compressed_duplicates",
    "single_sequence", "single_most_complete",
])
def test_compact_matches_diagnostic_data_in_stata(tmp_path, case):
    approved, raw, keep = fixture_plan(tmp_path, case)
    for step in approved["steps"]:
        if step["operation"] == "merge":
            step["keep"] = keep
    compact = assembly.compact_assembly(approved)
    assert_compact(compact)
    save_dir = tmp_path / "diagnostic" / "assembly"
    diagnostic = assembly.do_file_text(approved, raw, save_dir, stamp="test")
    compact_path = tmp_path / "compact.dta"
    do_path = tmp_path / "parity.do"
    # Fix Stata's randomized tie ordering identically for the two runs.
    do_path.write_text("set sortseed 1234\n" + diagnostic
                       + "\nset sortseed 1234\n" + compact
                       + f'\nsave "{compact_path.as_posix()}", replace\n')
    log = batch_stata(do_path, tmp_path / "batch")
    assert compact_path.is_file(), log[-8000:]
    diagnostic_frame, diagnostic_meta = key_tools._read_dta(
        save_dir / assembly.DATA_NAME)
    compact_frame, compact_meta = key_tools._read_dta(compact_path)
    if case == "duplicates":
        # duplicates report preserves rows but consumes Stata's sort RNG.
        # The last 1:m merge can therefore reorder ties differently. Match
        # on the full unique key; the two single-file cases above check the
        # rules' original row order directly, before any merge tie exists.
        key = ["hhid", "pid", "round", "dup_seq"]
        assert not diagnostic_frame.duplicated(key).any()
        assert not compact_frame.duplicated(key).any()
        diagnostic_frame = diagnostic_frame.sort_values(key).reset_index(drop=True)
        compact_frame = compact_frame.sort_values(key).reset_index(drop=True)
    pd.testing.assert_frame_equal(diagnostic_frame, compact_frame,
                                  check_exact=True)
    for attribute in ("column_names_to_labels", "variable_value_labels",
                      "readstat_variable_types", "original_variable_types"):
        assert getattr(diagnostic_meta, attribute) == getattr(compact_meta,
                                                            attribute)
