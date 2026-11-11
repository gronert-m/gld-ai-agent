from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Iterable


STATA_TYPE = r"(?:byte|int|long|float|double|str\d+|strl)"


def analyze_stata_variable(text: str, variable: str) -> dict[str, Any]:
    """Trace how one variable is constructed in a Stata do-file."""

    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", variable):
        raise ValueError(f"Invalid Stata variable name: {variable}")

    original_lines = text.splitlines()
    code_lines = list(iter_stata_code_lines(text))
    escaped = re.escape(variable)
    word = rf"(?<![A-Za-z0-9_]){escaped}(?![A-Za-z0-9_])"
    open_pattern = re.compile(rf"^\s*\*<_\s*{escaped}\s*_>\s*$", re.IGNORECASE)
    close_pattern = re.compile(rf"^\s*\*</_\s*{escaped}\s*_>\s*$", re.IGNORECASE)
    open_lines = [
        index
        for index, line in enumerate(original_lines, start=1)
        if open_pattern.match(line)
    ]
    close_lines = [
        index
        for index, line in enumerate(original_lines, start=1)
        if close_pattern.match(line)
    ]

    operations: list[dict[str, Any]] = []
    mentioned_lines: list[int] = []
    for line_number, code in code_lines:
        if not re.search(word, code, re.IGNORECASE):
            continue
        mentioned_lines.append(line_number)
        operation = _classify_operation(code, variable)
        if operation is not None:
            operation.update(
                {
                    "line": line_number,
                    "code": original_lines[line_number - 1].strip(),
                    "inside_marker_block": _inside_marker(
                        line_number,
                        open_lines,
                        close_lines,
                    ),
                }
            )
            operations.append(operation)

    definitions = [operation for operation in operations if operation["creates"]]
    assignments = [operation for operation in operations if operation["assigns"]]
    substantive = [operation for operation in assignments if not operation["missing_only"]]
    replaces = [operation for operation in operations if operation["kind"] == "replace"]

    if definitions and substantive:
        status = "coded"
    elif definitions:
        status = "placeholder_only"
    elif any(not operation["missing_only"] for operation in replaces):
        status = "raw_passthrough"
    elif mentioned_lines:
        status = "referenced_only"
    else:
        status = "missing"

    marker_present = bool(open_lines or close_lines)
    construction = [operation for operation in operations if operation["assigns"]]
    outside_lines = [
        operation["line"]
        for operation in construction
        if operation["inside_marker_block"] is False
    ]
    return {
        "variable": variable,
        "status": status,
        "marker": {
            "present": marker_present,
            "open_lines": open_lines,
            "close_lines": close_lines,
            "balanced": len(open_lines) == 1 and len(close_lines) == 1,
        },
        "operations": operations[:100],
        "operation_count": len(operations),
        "mentioned_lines": mentioned_lines[:100],
        "coding_outside_marker_lines": outside_lines,
        "retained_in_output": _retained_in_output(code_lines, variable),
    }


def iter_stata_code_lines(text: str) -> Iterable[tuple[int, str]]:
    """Yield Stata code with comments removed while preserving line numbers."""

    in_block_comment = False
    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line
        cleaned: list[str] = []
        position = 0
        while position < len(line):
            if in_block_comment:
                end = line.find("*/", position)
                if end == -1:
                    position = len(line)
                    continue
                in_block_comment = False
                position = end + 2
                continue

            start = line.find("/*", position)
            if start == -1:
                cleaned.append(line[position:])
                break
            cleaned.append(line[position:start])
            in_block_comment = True
            position = start + 2

        code = "".join(cleaned)
        stripped = code.lstrip()
        if not stripped or stripped.startswith("*"):
            yield line_number, ""
            continue
        inline_comment = code.find("//")
        if inline_comment != -1:
            code = code[:inline_comment]
        yield line_number, code.strip()


def find_marker_problems(text: str) -> list[dict[str, Any]]:
    open_pattern = re.compile(r"^\s*\*<_([^>]+)_>\s*$", re.IGNORECASE)
    close_pattern = re.compile(r"^\s*\*</_([^>]+)_>\s*$", re.IGNORECASE)
    stack: list[tuple[str, int]] = []
    problems: list[dict[str, Any]] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        opening = open_pattern.match(line)
        closing = close_pattern.match(line)
        if opening:
            stack.append((opening.group(1).strip().lower(), line_number))
        elif closing:
            name = closing.group(1).strip().lower()
            if not stack:
                problems.append(
                    {"type": "closing_without_open", "name": name, "line": line_number}
                )
            elif stack[-1][0] == name:
                stack.pop()
            else:
                problems.append(
                    {
                        "type": "mismatched_close",
                        "name": name,
                        "line": line_number,
                        "expected": stack[-1][0],
                    }
                )
    for name, line_number in stack:
        problems.append({"type": "unclosed_marker", "name": name, "line": line_number})
    return problems


def find_unresolved_placeholders(text: str) -> list[dict[str, Any]]:
    pattern = re.compile(
        r"\b(?:TODO|TBD|REPLACE[_ -]?ME|FILL(?:\s+HERE)?|INSERT(?:\s+HERE)?)\b",
        re.IGNORECASE,
    )
    return [
        {"line": line_number, "text": line.strip()}
        for line_number, line in enumerate(text.splitlines(), start=1)
        if pattern.search(line)
    ]


def find_hardcoded_paths(text: str) -> list[dict[str, Any]]:
    patterns = [
        re.compile(r"/(?:Users|home)/[^\s\"']+", re.IGNORECASE),
        re.compile(r"[A-Za-z]:[\\/](?:Users|Documents|Downloads|Desktop)[^\s\"']*"),
        re.compile(r"(?:^|[\\/])Downloads[\\/]", re.IGNORECASE),
        re.compile(r"file://", re.IGNORECASE),
    ]
    matches: list[dict[str, Any]] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        if (
            "GLD - Current Contributors" in line
            and "`c(username)'" in line
            and ("OneDrive - WBG" in line or "/WBG/" in line)
        ):
            continue
        if any(pattern.search(line) for pattern in patterns):
            matches.append({"line": line_number, "text": line.strip()})
    return matches


def read_do_file(path: Path) -> str:
    with path.open("rb") as handle:
        if b"\x00" in handle.read(8_192):
            raise ValueError(f"Do-file appears to be binary: {path}")
    return path.read_text(encoding="utf-8", errors="replace")


def _classify_operation(code: str, variable: str) -> dict[str, Any] | None:
    escaped = re.escape(variable)
    type_prefix = rf"(?:{STATA_TYPE}\s+)?"
    patterns: list[tuple[str, str, bool, bool]] = [
        (
            "generate",
            rf"^\s*gen(?:erate)?\s+{type_prefix}{escaped}\s*=\s*(?P<rhs>.+)$",
            True,
            True,
        ),
        (
            "egen",
            rf"^\s*egen\s+{type_prefix}{escaped}\s*=\s*(?P<rhs>.+)$",
            True,
            True,
        ),
        (
            "clonevar",
            rf"^\s*clonevar\s+{escaped}\s*=\s*(?P<rhs>.+)$",
            True,
            True,
        ),
        (
            "rename",
            rf"^\s*ren(?:ame)?\s+(?P<rhs>\S+)\s+{escaped}\b",
            True,
            True,
        ),
        (
            "replace",
            rf"^\s*replace\s+{escaped}\s*=\s*(?P<rhs>.+)$",
            False,
            True,
        ),
        (
            "recode_generate",
            rf"^\s*recode\b.+,\s*gen(?:erate)?\s*\(\s*{escaped}\s*\)",
            True,
            True,
        ),
        (
            "encode_generate",
            rf"^\s*encode\b.+,\s*gen(?:erate)?\s*\(\s*{escaped}\s*\)",
            True,
            True,
        ),
        (
            "destring_generate",
            rf"^\s*destring\b.+,\s*gen(?:erate)?\s*\(\s*{escaped}\s*\)",
            True,
            True,
        ),
    ]
    for kind, pattern, creates, assigns in patterns:
        match = re.search(pattern, code, re.IGNORECASE)
        if match:
            rhs = match.groupdict().get("rhs", "")
            return {
                "kind": kind,
                "creates": creates,
                "assigns": assigns,
                "missing_only": _is_missing_expression(rhs),
            }
    return None


def _is_missing_expression(expression: str) -> bool:
    value = re.split(r"\s+if\s+|\s+in\s+", expression.strip(), maxsplit=1, flags=re.I)[0]
    return value.strip() in {".", '""', "''"} or bool(
        re.fullmatch(r"\.[a-z]", value.strip(), re.IGNORECASE)
    )


def _inside_marker(
    line_number: int,
    open_lines: list[int],
    close_lines: list[int],
) -> bool | None:
    if not open_lines and not close_lines:
        return None
    return any(
        opening < line_number < closing
        for opening in open_lines
        for closing in close_lines
        if opening < closing
    )


def _retained_in_output(
    code_lines: list[tuple[int, str]],
    variable: str,
) -> bool | None:
    escaped = re.escape(variable)
    word = rf"(?<![A-Za-z0-9_]){escaped}(?![A-Za-z0-9_])"
    keep_lines = [code for _, code in code_lines if re.match(r"^\s*keep\b", code, re.I)]
    if keep_lines:
        return any(re.search(word, line, re.I) for line in keep_lines)
    drop_lines = [code for _, code in code_lines if re.match(r"^\s*drop\b", code, re.I)]
    if any(re.search(word, line, re.I) for line in drop_lines):
        return False
    return None
