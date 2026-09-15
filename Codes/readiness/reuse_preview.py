"""Review-only name substitutions at parser-identified raw input positions.

These excerpts are proposals, not an adapted executable program. Unsupported
commands may contain further uses, and questionnaire equivalence is assessed
by the reviewer using the cited source material.
"""
from __future__ import annotations

import json
import re


MAX_CHARS = 18_000
IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,31}\Z")


def _error(message: str) -> dict:
    return {"status": "error", "read_only": True, "message": message,
            "applies_changes": False}


def preview_renames(code: str, analysis: dict, current: dict, reference: dict,
                    mappings: dict, *, offset: int = 0, limit: int = 30) -> dict:
    """Propose simultaneous substitutions without changing output names or text."""
    if (not isinstance(mappings, dict) or not 1 <= len(mappings) <= 100 or
            not all(isinstance(key, str) and isinstance(value, str)
                    and IDENTIFIER.fullmatch(key) and IDENTIFIER.fullmatch(value)
                    for key, value in mappings.items())):
        return _error("Supply 1–100 explicit raw-name mappings using simple Stata identifiers.")
    if (isinstance(offset, bool) or not isinstance(offset, int) or offset < 0 or
            isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100):
        return _error("offset must be a nonnegative integer and limit an integer from 1 to 100.")
    if len(set(mappings.values())) != len(mappings):
        return _error("Several source inputs map to one target variable. Review the construction instead of applying name substitutions.")
    outputs = analysis.get("outputs", [])
    required = {name for output in outputs for name in output.get("raw_inputs", [])}
    constructed = {output["variable"] for output in outputs}
    unsafe = set(analysis.get("unsafe_rename_inputs", []))
    written = set(analysis.get("written_names", []))
    for old, new in mappings.items():
        if old not in reference["variables"] or new not in current["variables"]:
            return _error(f"Mapping {old} → {new} needs the source and target names in their selected profiles.")
        if old == new:
            continue
        if old in unsafe or old in constructed:
            return _error(f"{old} is also modified, renamed, or removed by the script. Its adaptation needs a manual block edit.")
        if new in constructed or new in unsafe or new in written:
            return _error(f"{new} is also an output or a command target in the script, including possible earlier cleanup. Check its full lifetime before adapting the block.")
        if new in required and new not in mappings:
            return _error(f"{old} → {new} would combine two required inputs. Supply the complete mapping or review the construction.")

    spans = {}
    for output in outputs:
        for item in output.get("input_occurrences", []):
            name = item.get("name")
            if name not in mappings or mappings[name] == name:
                continue
            start, end = item.get("start"), item.get("end")
            if (isinstance(start, bool) or not isinstance(start, int) or
                    isinstance(end, bool) or not isinstance(end, int) or
                    not 0 <= start < end <= len(code) or code[start:end] != name):
                return _error("Input positions no longer match the do-file. Analyze the current source again.")
            if ((start and (code[start - 1].isalnum() or code[start - 1] == "_")) or
                    (end < len(code) and (code[end].isalnum() or code[end] == "_"))):
                return _error("An input position is not a complete identifier; no substitutions were proposed.")
            spans[start, end] = (name, mappings[name])
    previous_end = -1
    for start, end in sorted(spans):
        if start < previous_end:
            return _error("Overlapping input positions require another analysis; no substitutions were proposed.")
        previous_end = end

    lines = code.splitlines(keepends=True)
    edits = []
    line_start = 0
    pending = iter(sorted(spans.items()))
    item = next(pending, None)
    for number, line in enumerate(lines, 1):
        line_end = line_start + len(line)
        replacements = []
        while item is not None and item[0][0] < line_end:
            (start, end), (old, new) = item
            if end > line_end:
                return _error("An input position crosses a physical line; no substitutions were proposed.")
            replacements.append((start - line_start, end - line_start, old, new))
            item = next(pending, None)
        if replacements:
            changed = line
            for start, end, old, new in reversed(replacements):
                changed = changed[:start] + new + changed[end:]
            edit = {"line": number, "citation": f"line {number}",
                    "before": line.rstrip("\r\n"), "after": changed.rstrip("\r\n"),
                    "substitutions": len(replacements)}
            if len(edit["before"]) + len(edit["after"]) > 8000:
                edit = {"line": number, "citation": f"line {number}",
                        "text_omitted": True, "substitutions": len(replacements),
                        "reason": "Line exceeds the preview limit; inspect the complete source before editing."}
            edits.append(edit)
        line_start = line_end
    used = {name for name, _ in spans.values()}
    result = {"status": "proposal" if analysis.get("analysis_complete") else "partial_proposal",
              "read_only": True, "applies_changes": False, "requires_review": True,
              "source_analysis_complete": bool(analysis.get("analysis_complete")),
              "unresolved_operations": len(analysis.get("issues", [])),
              "mappings": mappings, "unused_mappings": sorted(set(mappings) - used),
              "total_edits": len(edits), "total_substitutions": len(spans),
              "offset": offset, "next_offset": None, "edits": [], "truncated": False,
              "notes": ["Only recognized direct raw-input references are substituted. Output names, comments, and quoted text are preserved.",
                        "This is a proposed excerpt, not a runnable adapted do-file. Check questionnaire wording, routing, universes, units, and category meanings first.",
                        "An incomplete source analysis may miss other uses, macros, file paths, or code chains. Review those before editing or executing any program."]}
    for edit in edits[offset:offset + limit]:
        candidate = {**result, "edits": [*result["edits"], edit]}
        if len(json.dumps(candidate, ensure_ascii=False)) + 100 > MAX_CHARS:
            if result["edits"]:
                break
            edit = {"line": edit["line"], "citation": edit["citation"],
                    "text_omitted": True, "substitutions": edit["substitutions"],
                    "reason": "The complete line does not fit this response. Inspect the source line before editing."}
        result["edits"].append(edit)
        result["truncated"] |= bool(edit.get("text_omitted"))
    following = offset + len(result["edits"])
    if following < len(edits):
        result.update(next_offset=following, truncated=True)
    if not edits:
        result["status"] = "no_edits"
    return result
