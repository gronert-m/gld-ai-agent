"""Cross-module checks for syntax that can make adaptation evidence misleading."""
from __future__ import annotations

from pathlib import Path
import json
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from do_file_reuse import assess_reuse
from reuse_preview import preview_renames
from stata_dependencies import analyze_do_file


def _profile(*names):
    return {
        "source": {"kind": "dataset_metadata", "dataset": "raw.dta"},
        "category_basis": "defined_labels",
        "variables": {
            name: {
                "label": "Household identifier" if name in {"hh", "newhh"} else "Age",
                "label_source": "raw",
                "storage_type": "double",
                "categories_available": True,
                "categories": {"1": {"label": "One", "label_source": "raw"}},
                "citation": f"raw.dta: {name}",
            }
            for name in names
        },
    }


@pytest.mark.parametrize("expression,expected", [('""', "unresolved"), ("q", "reuse_candidate")])
def test_gld_template_bare_str_declarations_preserve_output_and_placeholder_identity(expression, expected):
    # The shipped GLD template uses `gen str subnatid1 = ""`.
    code = f"gen str subnatid1 = {expression}\n"
    reference, current = _profile("q"), _profile("q")
    for profile in (reference, current):
        profile["variables"]["q"]["storage_type"] = "str20"
    parsed = analyze_do_file(code, reference["variables"])
    assert parsed["analysis_complete"]
    assert [row["variable"] for row in parsed["outputs"]] == ["subnatid1"]
    assessed = assess_reuse(parsed, current, reference)
    row = next(item for item in assessed["items"] if item["type"] == "output")
    assert row["status"] == expected


@pytest.mark.parametrize("code,created", [
    ("g out = q\n", {"out"}),
    ("rename q out\n", {"out"}),
    ("recode q other (1=0), gen(out final)\n", {"out", "final"}),
])
def test_supported_creation_forms_report_current_raw_name_collisions(code, created):
    reference = _profile("q", "other")
    current = _profile("q", "other", *sorted(created))
    parsed = analyze_do_file(code, reference["variables"])
    assert parsed["analysis_complete"]

    result = assess_reuse(parsed, current, reference, limit=100)
    outputs = {item["output"]: item for item in result["items"] if item["type"] == "output"}
    assert result["summary"]["output_name_collisions"] == len(created)
    for name in created:
        assert outputs[name]["target_name_collision"]
        assert outputs[name]["status"] != "reuse_candidate"


@pytest.mark.parametrize("metadata_command", [
    'label variable q "Age"',
    "label values q age_labels",
    "format q %9.0g",
    "order q",
])
def test_input_only_preview_refuses_unedited_raw_metadata_targets(metadata_command):
    code = metadata_command + "\ngen out = q\n"
    reference, current = _profile("q"), _profile("newq")
    parsed = analyze_do_file(code, reference["variables"])

    result = preview_renames(code, parsed, current, reference, {"q": "newq"})
    assert result["status"] == "error"
    assert not result.get("edits")
    assert result["applies_changes"] is False


@pytest.mark.parametrize("sort_command", [
    "bysort hh: gen n = 1",
    "bysort hh: count",
    "by hh, sort: gen n = 1",
])
def test_sort_prefix_persists_into_later_subscript_dependencies_and_preview(sort_command):
    code = sort_command + "\ngen out = q[_n-1]\n"
    reference = _profile("q", "hh")
    parsed = analyze_do_file(code, reference["variables"])
    out = next(item for item in parsed["outputs"] if item["variable"] == "out")
    assert out["raw_inputs"] == ["hh", "q"]

    assessment = assess_reuse(parsed, _profile("q"), reference, limit=100)
    assessed = next(item for item in assessment["items"]
                    if item["type"] == "output" and item["output"] == "out")
    assert assessed["status"] == "input_gap"

    preview = preview_renames(code, parsed, _profile("q", "newhh"), reference,
                              {"hh": "newhh"})
    assert preview["total_substitutions"] == 1
    assert preview["edits"][0]["line"] == 1
    assert preview["edits"][0]["after"] == sort_command.replace("hh", "newhh")


@pytest.mark.parametrize("code,reference_names", [
    ("drop newq\ngen out = q\n", ("q", "newq")),
    ("gen newq = 1\ndrop newq\ngen out = q\n", ("q",)),
])
def test_preview_refuses_destinations_removed_before_the_input_is_read(code, reference_names):
    reference, current = _profile(*reference_names), _profile("newq")
    parsed = analyze_do_file(code, reference["variables"])
    assert parsed["analysis_complete"]
    assert {item["variable"] for item in parsed["outputs"]} == {"out"}

    result = preview_renames(code, parsed, current, reference, {"q": "newq"})
    assert result["status"] == "error"
    assert not result.get("edits")
    assert result["applies_changes"] is False


def test_dropped_helper_creation_collision_blocks_later_reuse_and_retains_evidence():
    code = "gen temp = 1\ndrop temp\ngen out = q\n"
    reference, current = _profile("q"), _profile("q", "temp")
    parsed = analyze_do_file(code, reference["variables"])
    assert parsed["analysis_complete"]
    assert {item["variable"] for item in parsed["outputs"]} == {"out"}

    result = assess_reuse(parsed, current, reference, limit=100)
    out = next(item for item in result["items"]
               if item["type"] == "output" and item["output"] == "out")
    assert out["status"] != "reuse_candidate"
    assert result["summary"]["helper_creation_collisions"] == 1
    evidence = [json.dumps(item).lower() for item in result["items"]]
    assert any("temp" in item and "collision" in item for item in evidence)
