"""Deterministic GLD template assembly and structural-review primitives.

Denied Stata commands: DEFENCE IN DEPTH, NOT A SECURITY BOUNDARY
----------------------------------------------------------------
`validate_payload` refuses a payload whose agent-written Stata text puts a denied
command at command position: commands that delete files, launch another program,
leave Stata for another language, or write outside the run folder. The list is
DATA -- `references/denied_commands.json` -- so the kill switch is emptying that
array, not reverting code. With an empty array this module behaves exactly as it
did before the check existed.

What it catches: a literal denied command at command position, after comments are
stripped and after Stata command prefixes (`capture`, `quietly`, `bysort ...:`)
are skipped. That is the accident case -- a debugging `erase`, a stray `shell`, a
`save` pointed at an absolute path.

What it does NOT catch, and what no token scan over Stata can catch:
  * macro expansion. `local x "sh" + "ell"` and then `` `x' rm -rf / `` rebuilds a
    denied token at runtime, long after this scan has run. There is no fix for
    this inside a token scanner.
  * `#delimit ;`, which redefines what a line even is. `#delimit` is itself denied,
    which closes that particular mode switch, not the idea behind it.
  * any other string building: a command name assembled from pieces, a denied
    command reached through a legitimately named do-file, Mata's `stata()`.
  * a path assembled from a macro. `save "`outdir'/x.dta"` is accepted here and can
    still resolve to an absolute path at runtime.
It raises the cost of an accident. It does not stop an adversary. Any reviewer who
reads this as a sandbox has been misled.

TRUE FILESYSTEM CONFINEMENT IS OUT OF SCOPE AND STAYS OUT. The executor under test
is `gld-harmonization-pipeline/tests/fixtures/fake_stata.py`, a Python stub, so a
before/after filesystem diff would prove the stub behaves, not that Stata is
contained. Confinement is a build -- a container or a per-run temp root, a rewrite
of the {survey_root}/{programs_dir} token contract, and a change to the closed
`stata_command.schema.json` -- and it needs a real Stata in the loop. It gets its
own plan or it does not happen.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

DEFAULT_TEMPLATE_URL = (
    "https://raw.githubusercontent.com/worldbank/gld/refs/heads/main/"
    "Support/C%20-%20Templates/GLD_Harmonization_Template.do"
)
PAYLOAD_VERSION = "gld-harmonization-blocks-draft-1"

OPEN_TAG = re.compile(r"^\s*\*<_(?P<name>.+?)_>(?:\s+.*)?$")
CLOSE_TAG = re.compile(r"^\s*\*</_(?P<name>.+?)_>(?:\s+.*)?$")
SECTION_LINE = re.compile(r"^\s*(?P<number>[0-9]+):\s+(?P<title>[^\r\n]+?)\s*$")
ASSIGNMENT_LINE = re.compile(
    r"^(?P<indent>\s*)"
    r"(?P<cmd>gen(?:\s+(?:byte|int|long|float|double|str\d*|strL))?|replace|local)"
    r"\s+(?P<lhs>[A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?P<rhs>.*)$"
)
SETUP_FIELDS = ("server", "country", "year", "survey", "vermast", "veralt")
EDUCATION_TARGETS = {"educat7", "educat5", "educat4", "none"}
ALWAYS_IMMUTABLE_TARGETS = {
    "industrycat4", "industrycat4_2", "industrycat4_year",
    "industrycat4_2_year", "occup_skill", "occup_skill_2",
    "occup_skill_year", "occup_skill_2_year", "laborincome", "vermast", "veralt",
}


class ContractError(ValueError):
    """Raised when template or payload invariants do not hold."""


def normalize_line_endings(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ContractError(f"Expected JSON object: {path}")
    return value


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_json(value: dict[str, Any]) -> str:
    canonical = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return sha256_text(canonical)


def fetch_template(
    template_url: str = DEFAULT_TEMPLATE_URL,
    template_file: Path | None = None,
    retries: int = 3,
) -> tuple[str, dict[str, Any]]:
    if template_file is not None:
        text = normalize_line_endings(read_text(template_file))
        return text, {
            "url": None,
            "local_test_file": str(template_file),
            "sha256": sha256_text(text),
        }
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            request = urllib.request.Request(
                template_url,
                headers={"User-Agent": "gld-harmonization-step3"},
            )
            with urllib.request.urlopen(request, timeout=30) as response:
                text = normalize_line_endings(response.read().decode("utf-8-sig"))
            return text, {
                "url": template_url,
                "local_test_file": None,
                "sha256": sha256_text(text),
            }
        except (OSError, UnicodeDecodeError, urllib.error.URLError) as exc:
            last_error = exc
            if attempt < retries:
                time.sleep(0.25 * attempt)
    raise ContractError(f"Live GLD template could not be fetched: {last_error}")


def tag_events(text: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for line_number, line in enumerate(normalize_line_endings(text).splitlines(), start=1):
        opening = OPEN_TAG.fullmatch(line)
        closing = CLOSE_TAG.fullmatch(line)
        if opening:
            name = opening.group("name")
            events.append({
                "kind": "open", "name": name, "special": name.startswith("%"),
                "line": line_number,
            })
        elif closing:
            name = closing.group("name")
            events.append({
                "kind": "close", "name": name, "special": name.startswith("%"),
                "line": line_number,
            })
    return events


def validate_tag_structure(text: str) -> dict[str, Any]:
    events = tag_events(text)
    stack: list[dict[str, Any]] = []
    violations: list[str] = []
    ordinary_counts: dict[str, int] = {}
    for event in events:
        if event["kind"] == "open":
            stack.append(event)
            if not event["special"]:
                ordinary_counts[event["name"]] = ordinary_counts.get(event["name"], 0) + 1
            continue
        if not stack:
            violations.append(
                f"Closing tag {event['name']} at line {event['line']} has no opening tag"
            )
            continue
        opening = stack.pop()
        if opening["name"] != event["name"]:
            violations.append(
                f"Tag opened as {opening['name']} at line {opening['line']} "
                f"but closed as {event['name']} at line {event['line']}"
            )
    for opening in stack:
        violations.append(
            f"Opening tag {opening['name']} at line {opening['line']} is unclosed"
        )
    for name, count in sorted(ordinary_counts.items()):
        if count != 1:
            violations.append(f"Ordinary variable tag {name} occurs {count} times")
    return {
        "passed": not violations,
        "violations": violations,
        "ordinary_order": [
            event["name"] for event in events
            if event["kind"] == "open" and not event["special"]
        ],
        "event_count": len(events),
    }


def section_headings(text: str) -> list[str]:
    headings: list[str] = []
    for line in normalize_line_endings(text).splitlines():
        match = SECTION_LINE.fullmatch(line)
        if match:
            heading = f"{match.group('number')}: {match.group('title').strip()}"
            if heading not in headings:
                headings.append(heading)
    return headings


def section_start(text: str, number: int) -> int:
    text = normalize_line_endings(text)
    lines = text.splitlines(keepends=True)
    offset = 0
    for line in lines:
        match = SECTION_LINE.fullmatch(line.rstrip("\n"))
        if match and int(match.group("number")) == number:
            divider_start = text.rfind("/*%%", 0, offset)
            return divider_start if divider_start >= 0 else offset
        offset += len(line)
    raise ContractError(f"Template section {number} was not found")


def ordinary_block_positions(text: str) -> dict[str, tuple[int, int]]:
    lines = normalize_line_endings(text).splitlines()
    stack: list[tuple[str, int, bool]] = []
    result: dict[str, tuple[int, int]] = {}
    for index, line in enumerate(lines):
        opening = OPEN_TAG.fullmatch(line)
        closing = CLOSE_TAG.fullmatch(line)
        if opening:
            name = opening.group("name")
            stack.append((name, index, name.startswith("%")))
        elif closing:
            if not stack:
                raise ContractError(
                    f"Closing tag {closing.group('name')} has no opening tag"
                )
            name, start, special = stack.pop()
            if name != closing.group("name"):
                raise ContractError(
                    f"Tag opened as {name} but closed as {closing.group('name')}"
                )
            if not special:
                if name in result:
                    raise ContractError(f"Duplicate ordinary tag: {name}")
                result[name] = (start, index)
    if stack:
        raise ContractError(f"Unclosed tag: {stack[-1][0]}")
    return result


def immutable_targets(education_target: str) -> set[str]:
    closed = set(ALWAYS_IMMUTABLE_TARGETS)
    closed.update({"educat7", "educat5", "educat4"} - {education_target})
    return closed


def editable_targets(template: str, education_target: str) -> set[str]:
    """Return the exact template-derived allowlist for variable block interiors."""
    return set(ordinary_block_positions(template)) - immutable_targets(education_target)


def preamble_field_names(template: str) -> set[str]:
    preamble = template[:section_start(template, 1)]
    return set(re.findall(r"<_([^>\r\n]+)_>", preamble))


def validate_payload(payload: dict[str, Any], template: str) -> None:
    # The denied-command scan lives here, and only here. validate_payload is
    # reachable only through assemble_template, which BOTH the assembler and the
    # reviewer call, so one implementation is enforced at both seams. A second copy
    # in review_harmonization_program.py would add drift, not enforcement.
    denied = load_denied_commands()
    if payload.get("schema_version") != PAYLOAD_VERSION:
        raise ContractError(f"schema_version must be {PAYLOAD_VERSION}")
    survey = payload.get("survey")
    if not isinstance(survey, dict) or not all(
        key in survey for key in ("countrycode", "year", "survey")
    ):
        raise ContractError("payload survey requires countrycode, year, and survey")
    setup = payload.get("setup")
    if not isinstance(setup, dict) or set(setup) != set(SETUP_FIELDS):
        raise ContractError("setup must contain exactly: " + ", ".join(SETUP_FIELDS))
    for key, value in setup.items():
        if not isinstance(value, str) or any(char in value for char in ('"', "\n", "\r")):
            raise ContractError(f"setup.{key} must be a one-line string without quotes")
    for key in ("vermast", "veralt"):
        if not re.fullmatch(r"V[0-9]+", setup[key]):
            raise ContractError(f"setup.{key} must include the V prefix and digits, for example V01")
    education_target = payload.get("education_target")
    if education_target not in EDUCATION_TARGETS:
        raise ContractError(
            "education_target must be educat7, educat5, educat4, or none"
        )
    header_fields = payload.get("header_fields", {})
    if not isinstance(header_fields, dict):
        raise ContractError("header_fields must be an object")
    available_headers = preamble_field_names(template)
    for key, value in header_fields.items():
        if key == "Version Control" or key not in available_headers:
            raise ContractError(f"Header field is not editable: {key}")
        if not isinstance(value, str) or "\n" in value or "\r" in value:
            raise ContractError(f"header_fields.{key} must be a one-line string")
    database_assembly = payload.get("database_assembly", "")
    if not isinstance(database_assembly, str):
        raise ContractError("database_assembly must be a string")
    if "*<_" in database_assembly or "/*%%" in database_assembly:
        raise ContractError("database_assembly cannot contain tags or section dividers")
    reject_denied_commands(database_assembly, denied, "database_assembly")
    blocks = payload.get("blocks")
    if not isinstance(blocks, list):
        raise ContractError("blocks must be an array")
    template_blocks = ordinary_block_positions(template)
    seen: set[str] = set()
    closed = immutable_targets(education_target)
    for row in blocks:
        if (
            not isinstance(row, dict)
            or not {"target", "code"} <= set(row)
            or not set(row) <= {"target", "code", "note", "source_name_collision"}
        ):
            raise ContractError("Each block requires target and code; note and source_name_collision are optional")
        target, code = row["target"], row["code"]
        if not isinstance(target, str) or target not in template_blocks:
            raise ContractError(f"Unknown template target: {target}")
        if target in seen:
            raise ContractError(f"Duplicate payload target: {target}")
        if target in closed:
            raise ContractError(f"Template-derived target is immutable: {target}")
        if not isinstance(code, (str, list)) or (
            isinstance(code, list) and not all(isinstance(line, str) for line in code)
        ):
            raise ContractError(f"Block code must be a string or string array: {target}")
        code_text = code if isinstance(code, str) else "\n".join(code)
        note = row.get("note", "")
        if not isinstance(note, str):
            raise ContractError(f"Block note must be a string: {target}")
        collision = row.get("source_name_collision")
        if collision is not None and (
            not isinstance(collision, dict)
            or set(collision) != {"action", "new_source_name"}
            or collision.get("action") != "rename"
            or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", str(collision.get("new_source_name", "")))
            or collision.get("new_source_name") == target
        ):
            raise ContractError(f"Invalid source-name collision declaration: {target}")
        supplied_text = code_text + "\n" + note
        if "*<_" in supplied_text or "*</_" in supplied_text or "/*%%" in supplied_text:
            raise ContractError(
                f"Block code cannot contain tags or section dividers: {target}"
            )
        # Code and note together, as the tag check already treats them: the note is
        # rendered as `* Note:` comments today, but the scan does not depend on that
        # staying true. Cost: a note whose first word is a lowercase Stata command is
        # rejected. Reword the note.
        reject_denied_commands(supplied_text, denied, f"block {target}")
        seen.add(target)


def replace_header_fields(text: str, fields: dict[str, str]) -> str:
    preamble_end = section_start(text, 1)
    preamble, remainder = text[:preamble_end], text[preamble_end:]
    for key, value in fields.items():
        pattern = re.compile(
            rf"(<_{re.escape(key)}_>)(?P<body>.*?)(</_{re.escape(key)}_>)"
        )
        matches = list(pattern.finditer(preamble))
        if len(matches) != 1:
            raise ContractError(f"Expected one preamble field {key}; found {len(matches)}")
        body = matches[0].group("body")
        leading = re.match(r"\s*", body).group(0)
        trailing = re.search(r"\s*$", body).group(0)
        preamble = pattern.sub(
            lambda match: (
                match.group(1) + leading + value + trailing + match.group(3)
            ),
            preamble,
            count=1,
        )
    return preamble + remainder


def replace_setup_locals(text: str, setup: dict[str, str]) -> str:
    section2 = section_start(text, 2)
    head, tail = text[:section2], text[section2:]
    for key in SETUP_FIELDS:
        pattern = re.compile(
            rf"^(?P<prefix>\s*local\s+{re.escape(key)}\s+)\"[^\"\r\n]*\"\s*$",
            re.MULTILINE,
        )
        matches = list(pattern.finditer(head))
        if len(matches) != 1:
            raise ContractError(f"Expected one Section 1 local {key}; found {len(matches)}")
        head = pattern.sub(
            lambda match: f'{match.group("prefix")}"{setup[key]}"',
            head,
            count=1,
        )
    return head + tail


def insert_database_assembly(text: str, code: str) -> str:
    if not code.strip():
        return text
    position = section_start(text, 2)
    return (
        text[:position].rstrip()
        + "\n\n"
        + normalize_line_endings(code).strip()
        + "\n\n"
        + text[position:]
    )


def render_block_body(row: dict[str, Any]) -> list[str]:
    code = row["code"]
    code_text = code if isinstance(code, str) else "\n".join(code)
    collision = row.get("source_name_collision")
    if collision:
        code_text = f"rename {row['target']} {collision['new_source_name']}\n" + code_text
    note = normalize_line_endings(row.get("note", "")).strip("\n")
    rendered: list[str] = []
    if note:
        rendered.extend(f"* Note: {line}" if line else "*" for line in note.splitlines())
    rendered.extend(normalize_line_endings(code_text).strip("\n").splitlines())
    return rendered


def replace_block_bodies(text: str, blocks: list[dict[str, Any]]) -> str:
    lines = normalize_line_endings(text).splitlines()
    positions = ordinary_block_positions(text)
    replacements = {row["target"]: render_block_body(row) for row in blocks}
    for target, (start, end) in sorted(
        positions.items(), key=lambda item: item[1][0], reverse=True
    ):
        if target in replacements:
            lines[start + 1:end] = replacements[target]
    return "\n".join(lines).rstrip() + "\n"


def apply_education_dependency_chain(text: str, education_target: str) -> str:
    """Redirect closed lower-detail education blocks to the selected safe parent."""
    if education_target != "educat5":
        return text
    lines = normalize_line_endings(text).splitlines()
    positions = ordinary_block_positions(text)
    start, end = positions["educat4"]
    body = "\n".join(lines[start + 1:end])
    assignment = re.compile(
        r"^(?P<prefix>\s*gen(?:\s+(?:byte|int|long|float|double))?\s+educat4\s*=\s*)educat7\s*$",
        re.MULTILINE,
    )
    recode = re.compile(r"^(?P<indent>\s*)recode\s+educat4\b.*$", re.MULTILINE)
    if len(assignment.findall(body)) != 1 or len(recode.findall(body)) != 1:
        raise ContractError("Template educat4 block does not expose the canonical educat7 derivation")
    body = assignment.sub(r"\g<prefix>educat5", body, count=1)
    body = recode.sub(r"\g<indent>recode educat4 (2 3 = 2) (4 = 3) (5 = 4)", body, count=1)
    lines[start + 1:end] = body.splitlines()
    return "\n".join(lines).rstrip() + "\n"


def validate_education_dependency_chain(text: str, education_target: str) -> None:
    """Require every safely derivable lower-detail target to use its canonical parent."""
    parents = {
        "educat7": {"educat5": "educat7", "educat4": "educat7"},
        "educat5": {"educat4": "educat5"},
        "educat4": {},
        "none": {},
    }[education_target]
    lines = normalize_line_endings(text).splitlines()
    positions = ordinary_block_positions(text)
    for child, parent in parents.items():
        start, end = positions[child]
        body = "\n".join(lines[start + 1:end])
        pattern = re.compile(
            rf"^\s*gen(?:\s+(?:byte|int|long|float|double))?\s+{child}\s*=\s*{parent}\s*$",
            re.MULTILINE,
        )
        if not pattern.search(body):
            raise ContractError(f"{child} must be derived deterministically from {parent}")

def assemble_template(template: str, payload: dict[str, Any]) -> str:
    template = normalize_line_endings(template)
    template_tags = validate_tag_structure(template)
    if not template_tags["passed"]:
        raise ContractError(
            "Live template tag structure is invalid: "
            + "; ".join(template_tags["violations"])
        )
    validate_payload(payload, template)
    result = replace_header_fields(template, payload.get("header_fields", {}))
    result = replace_setup_locals(result, payload["setup"])
    result = insert_database_assembly(result, payload.get("database_assembly", ""))
    result = replace_block_bodies(result, payload["blocks"])
    result = apply_education_dependency_chain(result, payload["education_target"])
    validate_education_dependency_chain(result, payload["education_target"])
    return result


def normalize_assignment_spacing(line: str) -> tuple[str, bool]:
    stripped = line.lstrip()
    if stripped.startswith("*") or stripped.startswith("//"):
        return line, False
    match = ASSIGNMENT_LINE.match(line)
    if not match:
        return line, False
    normalized = (
        f"{match.group('indent')}{match.group('cmd')} "
        f"{match.group('lhs')} = {match.group('rhs').rstrip()}"
    )
    return normalized, normalized != line


def immutable_projection(text: str, editable: set[str]) -> str:
    """Replace authorized interiors with markers so every other byte can be compared."""
    lines = normalize_line_endings(text).splitlines()
    positions = ordinary_block_positions(text)
    unknown = editable - set(positions)
    if unknown:
        raise ContractError("Editable targets absent from program: " + ", ".join(sorted(unknown)))
    for target in sorted(editable, key=lambda name: positions[name][0], reverse=True):
        start, end = positions[target]
        lines[start + 1:end] = [f"__EDITABLE_BLOCK_INTERIOR__:{target}"]
    return "\n".join(lines).rstrip() + "\n"


def format_presentation(
    text: str,
    template: str,
    editable: set[str],
) -> tuple[str, dict[str, Any]]:
    """Format assignment spacing only inside explicitly authorized block interiors."""
    had_cr = "\r" in text
    text = normalize_line_endings(text)
    template_positions = ordinary_block_positions(template)
    unknown = editable - set(template_positions)
    if unknown:
        raise ContractError("Targets are not authorized by the template: " + ", ".join(sorted(unknown)))
    lines = text.splitlines()
    positions = ordinary_block_positions(text)
    editable_lines: set[int] = set()
    for target in editable:
        start, end = positions[target]
        editable_lines.update(range(start + 1, end))
    formatted: list[str] = []
    assignment_changes = 0
    for index, line in enumerate(lines):
        if index not in editable_lines:
            formatted.append(line)
            continue
        normalized, changed = normalize_assignment_spacing(line)
        assignment_changes += int(changed)
        formatted.append(normalized)
    return "\n".join(formatted).rstrip() + "\n", {
        "line_endings_normalized": had_cr,
        "assignment_spacing_lines": assignment_changes,
        "tag_spacing_blocks": 0,
        "editable_targets": sorted(editable),
    }


def strip_stata_comments(text: str) -> str:
    output: list[str] = []
    index = 0
    in_block = False
    quote: str | None = None
    line_has_nonspace = False
    while index < len(text):
        char = text[index]
        next_char = text[index + 1] if index + 1 < len(text) else ""
        if in_block:
            if char == "*" and next_char == "/":
                in_block = False
                index += 2
            else:
                if char == "\n":
                    output.append("\n")
                    line_has_nonspace = False
                index += 1
            continue
        if quote == "compound":
            output.append(char)
            if char == '"' and next_char == "'":
                output.append(next_char)
                quote = None
                index += 2
            else:
                if char == "\n":
                    line_has_nonspace = False
                index += 1
            continue
        if quote == "simple":
            if char == "\n":
                raise ContractError("Unclosed simple quoted string before end of line")
            output.append(char)
            if char == '"':
                quote = None
            index += 1
            continue
        if char == "`" and next_char == '"':
            output.extend((char, next_char))
            quote = "compound"
            line_has_nonspace = True
            index += 2
            continue
        if char == '"':
            output.append(char)
            quote = "simple"
            line_has_nonspace = True
            index += 1
            continue
        if char == "/" and next_char == "*":
            in_block = True
            index += 2
            continue
        if char == "/" and next_char == "/":
            while index < len(text) and text[index] != "\n":
                index += 1
            continue
        if char == "*" and not line_has_nonspace:
            while index < len(text) and text[index] != "\n":
                index += 1
            continue
        output.append(char)
        if char == "\n":
            line_has_nonspace = False
        elif not char.isspace():
            line_has_nonspace = True
        index += 1
    if in_block:
        raise ContractError("Unclosed /* */ Stata block comment")
    if quote:
        raise ContractError(f"Unclosed {quote} Stata quoted string")
    return "".join(output)


TOKEN = re.compile(
    r'"(?:[^"]|"")*"|[A-Za-z_][A-Za-z0-9_]*|'
    r'(?:\d+(?:\.\d*)?|\.\d+)|==|!=|<=|>=|~=|'
    r'[`\'{}()\[\],.:;+\-*/=<>$#@&|!?%\\]'
)


# --------------------------------------------------------------------------
# Denied Stata commands. Read the module docstring before trusting this.
# The policy (what is denied) is data. The grammar (what "command position"
# means in Stata) is code, because it is a fact about the language, not a
# choice about this pipeline.
# --------------------------------------------------------------------------

DENIED_COMMANDS_FILE = Path(__file__).resolve().parents[1] / "references" / "denied_commands.json"
DENIED_MATCH_MODES = ("head", "path_argument")

# Prefixes that may sit in front of the real command. Without skipping these,
# `capture erase "x.dta"` -- ordinary Stata, and a real accident path -- reads as
# the harmless command `capture`. Skipping only ever moves the head forward, so it
# can widen what is seen, never narrow it.
SIMPLE_COMMAND_PREFIXES = frozenset({
    "capture", "cap", "quietly", "qui", "noisily", "noi", "nobreak",
})
COLON_COMMAND_PREFIXES = frozenset({
    "by", "bysort", "statsby", "svy", "mi", "xi", "version",
    "bootstrap", "jackknife", "permute", "simulate", "rolling",
    "nestreg", "stepwise", "fp",
})

ABSOLUTE_PATH = re.compile(r"^(?:/|\\\\|~[/\\]|[A-Za-z]:[\\/])")
PARENT_SEGMENT = re.compile(r"(?:^|[/\\])\.\.(?:[/\\]|$)")
LINE_WORD = re.compile(r'"[^"\n]*"|\S+')


def load_denied_commands(path: Path | None = None) -> list[dict[str, Any]]:
    """Load the denied-command policy. Missing or malformed fails CLOSED.

    An empty array is the documented kill switch. A missing file is not: silently
    dropping a guard because someone forgot to ship a data file is the failure this
    refuses to have.
    """
    source = DENIED_COMMANDS_FILE if path is None else path
    try:
        entries = json.loads(source.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ContractError(f"Denied-command list is unreadable: {source}: {exc}") from exc
    if not isinstance(entries, list):
        raise ContractError(f"Denied-command list must be a JSON array: {source}")
    parsed: list[dict[str, Any]] = []
    for entry in entries:
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("command"), str)
            or entry.get("match") not in DENIED_MATCH_MODES
        ):
            raise ContractError(
                f"Each denied-command entry needs command and match "
                f"({' or '.join(DENIED_MATCH_MODES)}): {entry!r}"
            )
        tokens = tuple(TOKEN.findall(entry["command"]))
        if not tokens:
            raise ContractError(f"Denied command is not a Stata token: {entry['command']!r}")
        parsed.append({"command": entry["command"], "match": entry["match"], "tokens": tokens})
    return parsed


def command_head_tokens(tokens: list[str]) -> list[str]:
    """Drop Stata command prefixes so the real command head is first."""
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token in SIMPLE_COMMAND_PREFIXES:
            index += 1
            if index < len(tokens) and tokens[index] == ":":
                index += 1
            continue
        if token in COLON_COMMAND_PREFIXES and ":" in tokens[index:]:
            index += tokens[index:].index(":") + 1
            continue
        break
    return tokens[index:]


def escaping_path(line: str) -> str | None:
    """Return the first word on the line that leaves the run folder, if any."""
    for word in LINE_WORD.findall(line):
        candidate = word[1:-1] if len(word) >= 2 and word.startswith('"') and word.endswith('"') else word
        candidate = candidate.strip()
        if not candidate:
            continue
        if ABSOLUTE_PATH.match(candidate) or PARENT_SEGMENT.search(candidate):
            return candidate
    return None


def denied_command_findings(text: str, denied: list[dict[str, Any]]) -> list[str]:
    """Report denied commands at command position in agent-written Stata text.

    Comments are stripped first with the same scanner the fingerprint uses, so a
    denied word inside `/* */` or after `*` or `//` is not a finding, and matching
    is on whole tokens at command position, so a variable *label* containing the
    word "shell" is not a finding either. Matching is case sensitive because Stata
    is: `Copy` is not the `copy` command.

    Known over-rejection: a `///` continuation line is scanned as its own command
    line, because comment stripping has already consumed the `///`. A continuation
    line whose first token is exactly a denied command is rejected even though it is
    not at command position. Reformat the line; do not weaken the scan.
    """
    if not denied:
        return []
    findings: list[str] = []
    cleaned = normalize_line_endings(strip_stata_comments(normalize_line_endings(text)))
    for number, line in enumerate(cleaned.splitlines(), start=1):
        tokens = TOKEN.findall(line)
        if not tokens:
            continue
        head = command_head_tokens(tokens)
        for entry in denied:
            width = len(entry["tokens"])
            if tuple(head[:width]) != entry["tokens"]:
                continue
            if entry["match"] == "head":
                findings.append(f"line {number}: {entry['command']}")
                break
            offending = escaping_path(line)
            if offending is not None:
                findings.append(
                    f"line {number}: {entry['command']} writes outside the run folder: {offending}"
                )
                break
    return findings


def reject_denied_commands(text: str, denied: list[dict[str, Any]], where: str) -> None:
    """Raise on a denied command. Empty policy means no scan at all, by design."""
    if not denied:
        return
    try:
        findings = denied_command_findings(text, denied)
    except ContractError as exc:
        raise ContractError(
            f"{where} cannot be scanned for denied Stata commands and is refused: {exc}"
        ) from exc
    if findings:
        raise ContractError(
            f"Denied Stata command in {where}: "
            + "; ".join(findings)
            + " (see references/denied_commands.json)"
        )


def executable_fingerprint(text: str) -> str:
    cleaned = normalize_line_endings(strip_stata_comments(text))
    token_lines: list[str] = []
    for line in cleaned.splitlines():
        tokens = TOKEN.findall(line)
        if tokens:
            token_lines.append("\x1f".join(tokens))
    return sha256_text("\n".join(token_lines))


def section_text(text: str, number: int) -> str:
    text = normalize_line_endings(text)
    start = section_start(text, number)
    try:
        end = section_start(text, number + 1)
    except ContractError:
        end = len(text)
    return text[start:end].rstrip() + "\n"


