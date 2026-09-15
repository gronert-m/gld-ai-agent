"""Offline dependency traces and exact, conservative raw-identifier spans."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import stata_dependencies as dependencies


def analyze(code, names=("q", "age", "hh", "other")):
    result = dependencies.analyze_do_file(code, names)
    for output in result["outputs"]:
        for occurrence in output["input_occurrences"]:
            assert occurrence["name"] == code[occurrence["start"]:occurrence["end"]]
            assert occurrence["name"] in names
    return result, {item["variable"]: item for item in result["outputs"]}


def test_constant_initialization_and_conditional_replacements_combine_sources():
    code = "gen byte status = .\nreplace status = 1 if q == 1\nreplace status = 2 if age > 15 & missing(status)\n"
    result, outputs = analyze(code)
    assert result["analysis_complete"]
    assert outputs["status"]["raw_inputs"] == ["age", "q"]
    assert outputs["status"]["unresolved_inputs"] == []
    assert (outputs["status"]["line_start"], outputs["status"]["line_end"]) == (1, 3)
    assert len(outputs["status"]["commands"]) == 3


def test_transitive_intermediates_do_not_become_missing_raw_inputs():
    code = "gen mid = q + other\nclonevar final = mid\nreplace final = final + age\n"
    result, outputs = analyze(code)
    assert result["analysis_complete"]
    assert outputs["final"]["raw_inputs"] == ["age", "other", "q"]
    assert outputs["final"]["unresolved_inputs"] == []
    assert {item["name"] for item in outputs["final"]["input_occurrences"]} == {"q", "other", "age"}


def test_source_order_is_not_retroactively_repaired():
    before, outputs = analyze("gen final = mid\ngen mid = q\n")
    assert not before["analysis_complete"]
    assert outputs["final"]["unresolved_inputs"] == ["mid"]
    assert outputs["mid"]["unresolved_inputs"] == []
    after, outputs = analyze("gen mid = q\ngen final = mid\n")
    assert after["analysis_complete"]
    assert outputs["final"]["raw_inputs"] == ["q"]


def test_functions_strings_missing_codes_and_system_variables_are_not_raw_inputs():
    code = 'gen x = cond(inlist(q, 1, 2), real("other"), .a) + _n / _N\n'
    result, outputs = analyze(code)
    assert result["analysis_complete"]
    assert outputs["x"]["raw_inputs"] == ["q"]
    assert outputs["x"]["unresolved_inputs"] == []
    assert len(outputs["x"]["input_occurrences"]) == 1


def test_comments_strings_and_continuations_keep_exact_lines_and_offsets():
    code = ('* gen fake = other\n'
            'gen str30 text = "q // /* other */" // age\n'
            'gen result = q /* ignored outer\n'
            ' /* nested: other */ more */ + /// ignored age\n'
            '    age\n'
            '// replace result = other\n')
    result, outputs = analyze(code)
    assert result["analysis_complete"]
    assert result["statement_count"] == 2
    assert outputs["text"]["raw_inputs"] == []
    assert outputs["result"]["raw_inputs"] == ["age", "q"]
    assert (outputs["result"]["line_start"], outputs["result"]["line_end"]) == (3, 5)
    assert [code[item["start"]:item["end"]] for item in outputs["result"]["input_occurrences"]] == ["q", "age"]


def test_compound_quotes_and_quoted_label_comment_markers_are_not_dependencies():
    code = 'gen str40 text = `"a "q" /* other */"\'\nlabel variable text "Question // q"\n'
    result, outputs = analyze(code)
    assert result["analysis_complete"]
    assert outputs["text"]["raw_inputs"] == []
    assert outputs["text"]["label"] == "Question // q"


def test_semicolon_delimiter_respects_quoted_semicolons_and_restores_cr():
    code = '#delimit ;\ngen x = q\n + age; gen str5 y = ";q";\n#delimit cr\ngen z = x\n'
    result, outputs = analyze(code)
    assert result["analysis_complete"]
    assert result["statement_count"] == 5
    assert outputs["x"]["raw_inputs"] == ["age", "q"]
    assert outputs["y"]["raw_inputs"] == []
    assert outputs["z"]["raw_inputs"] == ["age", "q"]
    assert outputs["x"]["commands"][0]["line_end"] == 3


def test_by_sort_egen_keys_and_conditions_are_dependencies():
    code = 'sort hh age\nquietly bysort hh (age): egen total = total(q) if other != .\negen tagged = group(hh age), label\negen again = mean(q), by(hh)\n'
    result, outputs = analyze(code)
    assert result["analysis_complete"]
    assert outputs["total"]["raw_inputs"] == ["age", "hh", "other", "q"]
    assert outputs["tagged"]["raw_inputs"] == ["age", "hh"]
    assert outputs["again"]["raw_inputs"] == ["age", "hh", "q"]


def test_recode_gen_transitive_inplace_and_carrythrough_note():
    code = 'recode q (1 2=1) (3=2), gen(educat7)\nclonevar educat5 = educat7\nrecode educat5 (4 5=4) if age > 15\nlabel variable educat5 "Education"\n'
    result, outputs = analyze(code)
    assert result["analysis_complete"]
    assert outputs["educat5"]["raw_inputs"] == ["age", "q"]
    assert outputs["educat5"]["unresolved_inputs"] == []
    assert outputs["educat5"]["label"] == "Education"
    assert "carry through unchanged" in " ".join(result["notes"])
    assert not any("unmapped" in warning for warning in outputs["educat7"]["warnings"])


def test_multiple_recode_outputs_follow_corresponding_sources():
    result, outputs = analyze("recode q other (1=2), gen(a b)\n")
    assert result["analysis_complete"]
    assert outputs["a"]["raw_inputs"] == ["q"]
    assert outputs["b"]["raw_inputs"] == ["other"]


def test_rename_and_drop_follow_binding_lifetimes():
    code = 'gen tmp = q\nrename tmp output\ngen dropped = other\ndrop dropped\n'
    result, outputs = analyze(code)
    assert result["analysis_complete"]
    assert set(outputs) == {"output"}
    assert outputs["output"]["raw_inputs"] == ["q"]
    assert not result["unsafe_rename_inputs"]
    assert "dropped" in " ".join(result["notes"])


def test_drop_and_recreate_does_not_reuse_previous_binding():
    result, outputs = analyze("gen x = q\ndrop x\ngen x = other\n")
    assert result["analysis_complete"]
    assert outputs["x"]["raw_inputs"] == ["other"]
    assert len(outputs["x"]["commands"]) == 1


@pytest.mark.parametrize("code,unsafe", [
    ("replace q = q * 2\ngen x = q\n", "q"),
    ("rename q renamed\ngen x = renamed\n", "q"),
    ("drop q\ngen x = other\n", "q"),
    ("recode q (1=2)\ngen x = q\n", "q")])
def test_raw_mutations_renames_drops_and_recode_block_input_only_mapping(code, unsafe):
    result, outputs = analyze(code)
    assert unsafe in result["unsafe_rename_inputs"]
    occurrences = outputs["x"]["input_occurrences"]
    final_read = code.rfind("q")
    if "gen x = q" in code:
        assert not any(item["start"] == final_read for item in occurrences)
    assert not any(item["name"] == "renamed" for item in occurrences)


def test_raw_output_collision_is_not_complete():
    result, outputs = analyze("gen q = age\n")
    assert not result["analysis_complete"]
    assert not outputs["q"]["analysis_complete"]
    assert result["unsafe_rename_inputs"] == ["q"]
    assert "collides" in result["issues"][0]["reason"]


def test_unknown_replacement_target_remains_unresolved():
    result, outputs = analyze("replace missing_target = q\n")
    assert not result["analysis_complete"]
    assert outputs["missing_target"]["unresolved_inputs"] == ["missing_target"]


def test_macro_loop_and_control_condition_are_explicitly_incomplete():
    code = "gen x = .\nif age > 15 {\n replace x = q\n}\nforeach v in x {\n replace `v' = . if other == 0\n}\n"
    result, outputs = analyze(code)
    assert not result["analysis_complete"]
    assert not outputs["x"]["analysis_complete"]
    assert outputs["x"]["raw_inputs"] == ["age", "q"]
    assert any(item["line_start"] == 6 and "macro" in item["reason"].lower() for item in result["issues"])
    assert set(result["unsafe_rename_inputs"]) == {"q", "age", "hh", "other"}


@pytest.mark.parametrize("command", ["destring q, gen(number)", "reshape long q, i(hh) j(wave)",
    "collapse (mean) q", "do helper.do", "include helper.do", "set obs 100"])
def test_unsupported_transformations_taint_existing_and_downstream_outputs(command):
    result, outputs = analyze(f"gen before = q\n{command}\ngen after = other\n")
    assert not result["analysis_complete"]
    assert not outputs["before"]["analysis_complete"]
    assert not outputs["after"]["analysis_complete"]
    assert any(issue["line_start"] == 2 for issue in result["issues"])


def test_initial_dataset_read_is_structured_for_selected_profile_verification():
    code = 'clear all\nset more off\nuse "../raw/people.dta", clear\ngen x = q\n'
    result, outputs = analyze(code)
    assert result["analysis_complete"]
    assert outputs["x"]["raw_inputs"] == ["q"]
    assert result["dataset_reads"] == [{"line_start": 3, "line_end": 3,
        "text": 'use "../raw/people.dta", clear', "command": "use", "path": "../raw/people.dta"}]
    assert "verify the dataset path" in " ".join(result["notes"])


@pytest.mark.parametrize("command", ['use "second.dta", clear', 'merge 1:1 hh using "second.dta"', 'append using "second.dta"'])
def test_later_dataset_reads_invalidate_single_profile_assumptions(command):
    result, outputs = analyze(f'use "first.dta", clear\ngen before = q\n{command}\ngen after = q\n')
    assert not result["analysis_complete"]
    assert not outputs["after"]["analysis_complete"]
    assert result["dataset_reads"][-1]["path"] == "second.dta"
    assert set(result["unsafe_rename_inputs"]) == {"q", "age", "hh", "other"}


def test_macro_directory_path_keeps_literal_filename_but_cannot_claim_context():
    result, outputs = analyze('use "${rawpath}/people.dta", clear\ngen x = q\n')
    assert result["dataset_reads"][0]["path"] == "${rawpath}/people.dta"
    assert not result["analysis_complete"]
    assert not outputs["x"]["analysis_complete"]
    assert outputs["x"]["input_occurrences"] == []


def test_clear_without_use_does_not_claim_raw_inputs_exist():
    result, outputs = analyze("clear all\ngen x = q\n")
    assert not result["analysis_complete"]
    assert outputs["x"]["unresolved_inputs"] == ["q"]


def test_observation_filters_contribute_dependencies_to_constructed_outputs():
    result, outputs = analyze("gen x = q\nkeep if age >= 15\ngen y = other\n")
    assert result["analysis_complete"]
    assert outputs["x"]["raw_inputs"] == ["age", "q"]
    assert outputs["y"]["raw_inputs"] == ["age", "other"]


@pytest.mark.parametrize("code", ["gen x = q /* unfinished", 'gen x = "unterminated',
    "gen x = (q + age", "gen x == q", "replace byte x = q", "#delimit tab\ngen x=q\n"])
def test_malformed_or_unmodeled_syntax_is_never_complete(code):
    result, _ = analyze(code)
    assert not result["analysis_complete"]
    assert result["issues"]


@pytest.mark.parametrize("code", ["egen x=rowtotal(q-other)", "gen x=custom_function(q)", "drop q*", "rename (q other) (a b)"])
def test_ranges_custom_functions_and_group_renames_are_explicitly_unsupported(code):
    result, _ = analyze(code)
    assert not result["analysis_complete"]


def test_capture_prefix_does_not_claim_failed_commands_succeeded():
    result, outputs = analyze("capture gen x = q\ngen y = x\n")
    assert not result["analysis_complete"]
    assert not outputs["y"]["analysis_complete"]


@pytest.mark.parametrize("label_command", ['label variable q "Age"', 'label values q age_label', 'lab val q age_label'])
def test_raw_label_command_targets_block_input_only_renaming(label_command):
    result, _ = analyze(label_command + "\ngen out=q\n")
    assert "q" in result["unsafe_rename_inputs"]


@pytest.mark.parametrize("command", ["bysort hh: gen n=1", "bysort hh: count", "by hh, sort: gen n=1"])
def test_bysort_order_dependencies_persist_to_later_observation_indexing(command):
    result, outputs = analyze(command + "\ngen out=q[_n-1]\n")
    assert result["analysis_complete"]
    assert outputs["out"]["raw_inputs"] == ["hh", "q"]
    assert {item["name"] for item in outputs["out"]["input_occurrences"]} == {"hh", "q"}


def test_creation_role_is_preserved_across_replacement_but_not_invented_for_raw_mutations():
    code = 'g created=q\nrep created=age\nreplace other=1\nrecode q(1=2),gen(recoded)\nrename hh household\n'
    _, outputs = analyze(code)
    assert outputs["created"]["creates_output"]
    assert outputs["recoded"]["creates_output"]
    assert outputs["household"]["creates_output"]
    assert not outputs["other"]["creates_output"]


def test_macros_that_fill_an_entire_quoted_string_are_not_lost_with_delimiters():
    result, outputs = analyze('gen str10 out = "`local_name\'"\n')
    assert not result["analysis_complete"]
    assert not outputs["out"]["analysis_complete"]
    assert any("Macro" in issue["reason"] for issue in result["issues"])


@pytest.mark.parametrize("code", ["gen out=custom_function(q)", "egen out=rowtotal(q-other)", "sort q-other\ngen out=1"])
def test_uncertain_argument_and_varlist_roles_have_no_safe_rename_occurrences(code):
    result, outputs = analyze(code)
    assert not result["analysis_complete"]
    assert "q" in result["unsafe_rename_inputs"]
    assert not any(item["name"] == "q" for item in outputs["out"]["input_occurrences"])


def test_semicolon_statement_without_terminator_is_explicitly_incomplete():
    result, outputs = analyze("#delimit ;\ngen out=q")
    assert not result["analysis_complete"]
    assert not outputs["out"]["analysis_complete"]
    assert any("terminating semicolon" in issue["reason"] for issue in result["issues"])


def test_invalid_recode_rule_identifier_is_not_silently_accepted():
    result, outputs = analyze("recode q (nonsense=1), gen(out)\n")
    assert not result["analysis_complete"]
    assert not outputs["out"]["analysis_complete"]


def test_dependency_expansion_limit_rejects_entire_analysis(monkeypatch):
    monkeypatch.setattr(dependencies, "MAX_TRACE_ITEMS", 4)
    result, outputs = analyze("gen first=q\ngen second=first\n")
    assert not outputs
    assert not result["analysis_complete"]
    assert "analysis budget" in result["issues"][0]["reason"]


def test_written_history_retains_absent_drop_and_metadata_targets():
    code = 'capture drop newq\nlabel variable absent "Label"\nlabel values missing_var labels\ngen out=q\n'
    result, outputs = analyze(code)
    assert {"newq", "absent", "missing_var", "out"}.issubset(result["written_names"])
    assert set(outputs) == {"out"}
    assert result["creations"] == [{"variable": "out", "line_start": 4, "line_end": 4, "text": "gen out=q"}]


def test_creation_history_retains_dropped_and_renamed_helpers_with_source_lines():
    code = 'gen newq=1\ndrop newq\ngen helper=q\nrename helper final_helper\ndrop final_helper\nreplace q=other\ngen out=q\n'
    result, outputs = analyze(code)
    assert set(outputs) == {"q", "out"}
    assert {"newq", "helper", "final_helper", "q", "out"}.issubset(result["written_names"])
    assert [(item["variable"], item["line_start"]) for item in result["creations"]] == [
        ("newq", 1), ("helper", 3), ("final_helper", 4), ("out", 7)]
    assert all(item["line_start"] == item["line_end"] and item["text"] for item in result["creations"])


@pytest.mark.parametrize("limit,value,code", [("MAX_CODE_BYTES", 5, "gen x=q"),
    ("MAX_LINES", 1, "gen x=q\ngen y=age"), ("MAX_STATEMENTS", 1, "gen x=q\ngen y=age")])
def test_source_bounds_reject_entire_input_without_partial_outputs(monkeypatch, limit, value, code):
    monkeypatch.setattr(dependencies, limit, value)
    result, outputs = analyze(code)
    assert not result["analysis_complete"]
    assert not outputs
    assert result["statement_count"] == 0
    assert "no partial source" in result["issues"][0]["reason"]
