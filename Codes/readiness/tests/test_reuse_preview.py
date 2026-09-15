"""A rename preview must preserve program meaning outside explicit input tokens."""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from reuse_preview import preview_renames


def profile(*names):
    return {"variables": {name: {} for name in names}}


def analysis(code, names=("old",), *, complete=True, unsafe=()):
    # Each fixture names the input tokens it authorizes. Lexer correctness is
    # exercised separately through the actual dependency analyzer and dispatch.
    occurrences = [{"name": match.group(), "start": match.start(), "end": match.end()}
                   for match in re.finditer(r"\b(?:" + "|".join(names) + r")\b", code)]
    return {"outputs": [{"variable": "out", "raw_inputs": list(names),
                         "input_occurrences": occurrences}],
            "analysis_complete": complete, "issues": [] if complete else [{"reason": "macro"}],
            "unsafe_rename_inputs": list(unsafe)}


def test_simultaneous_swaps_do_not_cascade_into_each_other():
    code = "generate out = a - b\n"
    result = preview_renames(code, analysis(code, ("a", "b")), profile("a", "b"),
                             profile("a", "b"), {"a": "b", "b": "a"})
    assert result["edits"][0]["after"] == "generate out = b - a"
    assert result["total_substitutions"] == 2
    assert result["applies_changes"] is False
    assert result["requires_review"] is True


def test_only_proven_input_spans_change_and_original_text_is_preserved():
    code = '* old description\r\ngen out = old + 1 // old is the previous raw name\r\nlabel var out "old label"\r\n'
    state = analysis(code)
    position = code.index("old +")
    state["outputs"][0]["input_occurrences"] = [{"name": "old", "start": position, "end": position + 3}]
    result = preview_renames(code, state, profile("new"), profile("old"), {"old": "new"})
    assert result["edits"] == [{"line": 2, "citation": "line 2",
        "before": "gen out = old + 1 // old is the previous raw name",
        "after": "gen out = new + 1 // old is the previous raw name", "substitutions": 1}]
    assert code.startswith("* old description")


@pytest.mark.parametrize("mapping", [{}, [], {"old": "bad name"}, {"old": None}, {"a" * 33: "new"},
                                    {"old": "new", "other": "new"}])
def test_invalid_or_many_to_one_maps_do_not_produce_edits(mapping):
    result = preview_renames("gen out=old", analysis("gen out=old"),
                             profile("new"), profile("old", "other"), mapping)
    assert result["status"] == "error"
    assert "edits" not in result


@pytest.mark.parametrize("offset,limit", [(True, 10), (-1, 10), (0, False), (0, 0), (0, 101), (0, 1.5)])
def test_invalid_pages_fail(offset, limit):
    result = preview_renames("gen out=old", analysis("gen out=old"), profile("new"), profile("old"),
                             {"old": "new"}, offset=offset, limit=limit)
    assert result["status"] == "error"


def test_mutated_raw_names_and_created_destinations_require_manual_edits():
    code = "gen out = old"
    result = preview_renames(code, analysis(code, unsafe=("old",)), profile("new"), profile("old"), {"old": "new"})
    assert result["status"] == "error"
    result = preview_renames(code, analysis(code), profile("out"), profile("old"), {"old": "out"})
    assert result["status"] == "error"
    assert "output" in result["message"]


def test_implicit_input_merges_and_missing_names_are_refused():
    code = "gen out = old + other"
    state = analysis(code, ("old", "other"))
    for mapping in ({"old": "other"}, {"old": "missing"}, {"missing": "other"}):
        result = preview_renames(code, state, profile("other"), profile("old", "other"), mapping)
        assert result["status"] == "error"


def test_stale_or_partial_identifier_positions_never_produce_a_patch():
    code = "gen out = older"
    state = analysis(code)
    state["outputs"][0]["input_occurrences"] = [{"name": "old", "start": 10, "end": 13}]
    result = preview_renames(code, state, profile("new"), profile("old"), {"old": "new"})
    assert result["status"] == "error"
    state["outputs"][0]["input_occurrences"][0]["start"] = 0
    assert preview_renames(code, state, profile("new"), profile("old"), {"old": "new"})["status"] == "error"


def test_partial_analysis_and_unused_mappings_are_explicit():
    code = "gen out = old"
    result = preview_renames(code, analysis(code, complete=False), profile("new"), profile("old", "unused"),
                             {"old": "new"})
    assert result["status"] == "partial_proposal"
    assert result["unresolved_operations"] == 1
    result = preview_renames(code, analysis(code), profile("new"), profile("old", "unused"), {"unused": "new"})
    assert result["status"] == "no_edits"
    assert result["unused_mappings"] == ["unused"]


def test_large_excerpts_are_paged_without_silent_skips_or_partial_code():
    code = "\n".join("gen out = old // " + "x" * 3000 for _ in range(24))
    state = analysis(code)
    offset, seen = 0, []
    while True:
        result = preview_renames(code, state, profile("new"), profile("old"), {"old": "new"}, offset=offset, limit=100)
        assert len(json.dumps(result, ensure_ascii=False)) <= 18_000
        assert result["total_edits"] == 24
        seen.extend(row["line"] for row in result["edits"])
        for row in result["edits"]:
            assert row.get("text_omitted") or row["before"].endswith("x" * 3000)
        if result["next_offset"] is None:
            break
        assert result["next_offset"] > offset
        offset = result["next_offset"]
    assert seen == list(range(1, 25))


def test_one_line_too_large_for_the_response_still_advances_the_page():
    code = "gen out = old // " + "x" * 9000
    result = preview_renames(code, analysis(code), profile("new"), profile("old"), {"old": "new"})
    assert result["edits"][0]["text_omitted"] is True
    assert "before" not in result["edits"][0]
    assert result["next_offset"] is None
