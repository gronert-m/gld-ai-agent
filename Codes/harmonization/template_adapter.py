"""Render validated proposal constructions inside the official GLD template.

Only the target's generator statement is replaced. Its tags, comments, notes,
labels, cleanup and all other template bytes stay intact. This module emits
Stata; it does not execute it, approve proposals or claim semantic validation.
Unsupported constructions raise rather than silently becoming missing values.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import re
from typing import Any, Iterable, Mapping

try:
    from . import checker_layer, schema_catalog
except ImportError:
    import checker_layer
    import schema_catalog


TEMPLATES = Path(__file__).with_name("templates")
DEFAULT_TEMPLATE = TEMPLATES / "GLD_Harmonization_Template.do"
DERIVATIVE_DIAGNOSTIC_VARIABLES = (
    "educat4", "educat5", "industrycat4", "industrycat4_2", "njobs",
    "occup_skill", "occup_skill_2", "subnatidsurvey", "t_hours_others", "t_hours_total",
)
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,31}\Z")
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")
# Require a Stata comment at the beginning; ignore inline note and preamble tags.
_TAG = re.compile(r"^[ \t]*\*[ \t]*<(/?)_([A-Za-z][A-Za-z0-9_]*)_>[^\r\n]*(?:\r?\n|$)", re.M)
_GEN = re.compile(r"^(?P<indent>[ \t]*)(?:gen(?:erate)?|egen)[ \t]+(?:(?:byte|int|long|float|double|strL|str\d*)[ \t]+)?(?P<name>[A-Za-z_][A-Za-z0-9_]*)[ \t]*=.*?(?:\r?\n|$)", re.M)


class TemplateError(ValueError):
    """The template has missing, repeated or unsafe construction slots."""


class UnsupportedConstruction(ValueError):
    """The proposal needs an operation without a defined rendering rule."""


@dataclass(frozen=True)
class Block:
    variable: str
    start: int
    end: int
    slot_start: int
    slot_end: int
    indent: str


@dataclass(frozen=True)
class Template:
    text: str
    blocks: Mapping[str, Block]
    provenance: Mapping[str, str] | None = None

    @classmethod
    def parse(cls, text: str) -> "Template":
        blocks: dict[str, Block] = {}
        opened = None
        for tag in _TAG.finditer(text):
            closing, name = tag.group(1, 2)
            if not closing:
                if opened is not None:
                    raise TemplateError(f"Nested variable tags: {opened.group(2)}, {name}")
                if name in blocks:
                    raise TemplateError(f"Duplicate variable tag: {name}")
                opened = tag
                continue
            if opened is None or opened.group(2) != name:
                raise TemplateError(f"Unmatched closing tag: {name}")
            body = text[opened.end():tag.start()]
            # Ignore generators inside /* note blocks */ and line comments.
            masked = re.sub(r"/\*.*?\*/", lambda m: re.sub(r"[^\r\n]", " ", m[0]), body, flags=re.S)
            slots = [m for m in _GEN.finditer(masked) if m.group("name") == name]
            if len(slots) != 1:
                raise TemplateError(f"Expected one construction slot for {name}; found {len(slots)}")
            slot = slots[0]
            blocks[name] = Block(name, opened.start(), tag.end(),
                                 opened.end() + slot.start(), opened.end() + slot.end(),
                                 slot.group("indent"))
            opened = None
        if opened is not None:
            raise TemplateError(f"Unclosed variable tag: {opened.group(2)}")
        return cls(text, blocks)

    @classmethod
    def from_path(cls, path: Path | str = DEFAULT_TEMPLATE) -> "Template":
        path = Path(path)
        data = path.read_bytes()
        provenance = None
        if path.resolve() == DEFAULT_TEMPLATE.resolve():
            manifest = json.loads((TEMPLATES / "template-source.json").read_text())
            if hashlib.sha256(data).hexdigest() != manifest["sha256"]:
                raise TemplateError("Pinned GLD template differs from its source manifest")
            provenance = {key: manifest[key]
                          for key in ("repository", "commit", "path", "sha256")}
        parsed = cls.parse(data.decode("utf-8"))
        return cls(parsed.text, parsed.blocks, provenance)

    def block(self, variable: str) -> str:
        block = self.blocks[variable]
        return self.text[block.start:block.end]

    def check_catalog(self) -> None:
        policies = json.loads((schema_catalog.ROOT / "schema-policies.json").read_text())
        missing = set(policies) - self.blocks.keys()
        if missing:
            raise TemplateError("GLD variables have no template block: " + ", ".join(sorted(missing)))

    def derivative_diagnostics(self) -> dict[str, dict]:
        """Describe historical derivative blocks, including placeholders.

        This diagnostic helper is deliberately broader than the production
        automatic registry. A placeholder has ``has_formula=False`` and must
        never be treated as an executable automatic derivative.
        """
        result = {}
        for variable in DERIVATIVE_DIAGNOSTIC_VARIABLES:
            body = self.block(variable)
            commands = []
            uncommented = re.sub(r"/\*.*?\*/", "", body, flags=re.S)
            for line in uncommented.splitlines(keepends=True):
                if re.match(r"\s*(?:gen(?:erate)?|egen|replace|recode)\s", line):
                    commands.append(line)
            formula = "".join(commands)
            tokens = set(re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*\b", formula))
            parents = sorted(tokens.intersection(self.blocks) - {variable})
            provenance = dict(self.provenance) if self.provenance is not None else None
            result[variable] = {"block": body, "formula": formula,
                                "formula_sha256": hashlib.sha256(formula.encode("utf-8")).hexdigest(),
                                "parents": parents, "has_formula": bool(parents),
                                "provenance": provenance}
        return result

    def automatic_derivatives(self) -> dict[str, dict]:
        """Return only the schema registry's closed automatic derivatives."""
        if self.provenance is None:
            raise TemplateError("Automatic derivatives require pinned template provenance")
        records = self.derivative_diagnostics()
        configured = _configured_automatic_derivatives(records)
        missing = sorted(set(configured) - records.keys())
        if missing:
            raise TemplateError("Automatic derivative is outside the reviewed template registry: " + ", ".join(missing))
        placeholders = sorted(name for name in configured if not records[name]["has_formula"])
        if placeholders:
            raise TemplateError("Automatic derivative is only a template placeholder: " + ", ".join(placeholders))
        fields = ("formula", "parents", "has_formula", "formula_sha256", "provenance")
        return {name: {field: records[name][field] for field in fields}
                for name in configured}


def automatic_derivatives(template: Template | None = None) -> dict[str, dict]:
    """Return the formula-backed variables in the schema's automatic registry."""
    return (template or Template.from_path()).automatic_derivatives()


# The fixed lines after the slot of a GLD block (2026-09-30, B1 run loop).
# Spec R5: "Apply the fixed lines of the GLD template blocks, for example
# `replace empstat = . if lstatus != 1`, in Python too, so that Python and
# Stata give the same rows." Four forms exist in the pinned template.
_FIXED_REPLACE = re.compile(
    r'replace\s+(?P<target>[A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?:\.|"")\s+if\s+'
    r'(?P<condition>.+?)\s*\Z')
_FIXED_NE = re.compile(
    r'(?P<input>[A-Za-z_][A-Za-z0-9_]*)\s*!=\s*(?P<value>-?\d+)\Z')
_FIXED_MISSING = re.compile(
    r'mi(?:ssing)?\(\s*(?P<input>[A-Za-z_][A-Za-z0-9_]*)\s*\)\Z')
_FIXED_LABOR_AGE = re.compile(r'age\s*<\s*minlaborage\Z')
_FIXED_LABOR_AGE_KNOWN = re.compile(
    r'age\s*<\s*minlaborage\s*&\s*!\s*missing\(\s*age\s*\)\Z')
# The commands after the slot that change no value.
_FIXED_SKIPPED = re.compile(r'(?:label|la|preserve|count|restore)(?:\s|\Z)')
_FIXED_CACHE: dict[str, tuple] = {}


def fixed_rules(variable: str, template: Template | None = None) -> tuple:
    """The fixed lines after the slot of one block, as data.

    Added (2026-09-30, B1 run loop). Each rule is a tuple:

    - ``("ne", input, code)``: ``replace <v> = . if <input> != <code>``, or
      the same line with ``""`` for a text variable;
    - ``("missing", input)``: ``replace <v> = . if mi(<input>)``;
    - ``("labor_age",)``: ``replace lstatus = . if age < minlaborage``;
    - ``("labor_age_known",)``: ``replace <v> = . if age < minlaborage &
      !missing(age)``.

    Comments, ``label``, ``la``, ``preserve``, ``count`` and ``restore``
    change no value and are skipped. Any other line raises TemplateError, so
    Python can never differ from Stata in silence. The rules of the pinned
    template are kept after the first read.
    """
    if template is None and variable in _FIXED_CACHE:
        return _FIXED_CACHE[variable]
    source = template or Template.from_path()
    block = source.blocks.get(variable)
    if block is None:
        raise TemplateError(f"The template has no block for {variable}")
    tail = re.sub(r"/\*.*?\*/", " ", source.text[block.slot_end:block.end],
                  flags=re.S)
    rules = []
    for raw in tail.splitlines():
        line = raw.strip()
        if not line or line.startswith("*") or _FIXED_SKIPPED.match(line):
            continue
        line = line.split("//", 1)[0].strip()
        found = _FIXED_REPLACE.fullmatch(line)
        if found is None or found["target"] != variable:
            raise TemplateError(
                f"The {variable} block has a line after its slot that the run "
                "cannot apply in Python")
        condition = found["condition"]
        if (match := _FIXED_NE.fullmatch(condition)) is not None:
            rules.append(("ne", match["input"], int(match["value"])))
        elif (match := _FIXED_MISSING.fullmatch(condition)) is not None:
            rules.append(("missing", match["input"]))
        elif _FIXED_LABOR_AGE_KNOWN.fullmatch(condition):
            rules.append(("labor_age_known",))
        elif _FIXED_LABOR_AGE.fullmatch(condition):
            if variable != "lstatus":
                raise TemplateError(
                    f"The labor-age line of the {variable} block is not known")
            rules.append(("labor_age",))
        else:
            raise TemplateError(
                f"The {variable} block has a fixed line that the run cannot "
                "apply in Python")
    result = tuple(rules)
    if template is None:
        _FIXED_CACHE[variable] = result
    return result


# Added (2026-10-08, the education-age rule). The section "Correction min
# age" of the education module clears each variable of its list when `age <
# ed_mod_age & !missing(age)`, with `.` for a number and `""` for a text.
# It is no line of a block, so fixed_rules does not read it. Owner report,
# 2026-10-08 (GHA 2025 QLFS): "the universe of the educat7 is saying all...
# but i already stipulated in edmodage that the minimum age is... but still
# calcuates for all".
EDUCATION_AGE_RULE = ("education_age",)
_EDUCATION_AGE_START = "*<_% Correction min age_>"
_EDUCATION_AGE_END = "*</_% Correction min age_>"
_EDUCATION_AGE_LIST = re.compile(r'local\s+ed_vars\s+"(?P<names>[A-Za-z0-9_ ]+)"\Z')
_EDUCATION_AGE_TEST = (r"\(\s*age\s*<\s*ed_mod_age\s*&\s*!\s*missing\(\s*age\s*\)"
                       r"\s*\)")
_EDUCATION_AGE_LINES = tuple(re.compile(pattern) for pattern in (
    r"foreach\s+ed_var\s+of\s+local\s+ed_vars\s*\{\Z",
    r"cap(?:ture)?\s+confirm\s+numeric\s+variable\s+`ed_var'\Z",
    r"if\s+_rc\s*==\s*0\s*\{\Z",
    r"replace\s+`ed_var'\s*=\s*\.\s+if\s+" + _EDUCATION_AGE_TEST + r"\Z",
    r"\}\Z",
    r"else\s*\{\Z",
    r"replace\s+`ed_var'\s*=\s*\"\"\s+if\s+" + _EDUCATION_AGE_TEST + r"\Z",
    r"\}\Z",
    r"\}\Z",
))
_EDUCATION_AGE_CACHE: list[tuple[str, ...]] = []


def education_age_variables(template: Template | None = None) -> tuple[str, ...]:
    """The variables that the section "Correction min age" clears, in its
    order.

    Added (2026-10-08, the education-age rule). The section must hold the
    known lines only: the list, the loop, the numeric test and the two
    replace lines. Comments and blank lines are skipped. Any other line, a
    missing section, or a name with no template block raises TemplateError,
    so Python can never differ from Stata in silence. The list of the
    pinned template is kept after the first read."""
    if template is None and _EDUCATION_AGE_CACHE:
        return _EDUCATION_AGE_CACHE[0]
    source = template or Template.from_path()
    start = source.text.find(_EDUCATION_AGE_START)
    end = source.text.find(_EDUCATION_AGE_END)
    if start < 0 or end < start:
        raise TemplateError("The template has no education-age section")
    body = re.sub(r"/\*.*?\*/", " ",
                  source.text[start + len(_EDUCATION_AGE_START):end], flags=re.S)
    lines = []
    for raw in body.splitlines():
        line = raw.split("//", 1)[0].strip()
        if line and not line.startswith("*"):
            lines.append(line)
    listed = _EDUCATION_AGE_LIST.fullmatch(lines[0]) if lines else None
    if listed is None or len(lines) != len(_EDUCATION_AGE_LINES) + 1 or not all(
            pattern.fullmatch(line)
            for pattern, line in zip(_EDUCATION_AGE_LINES, lines[1:])):
        raise TemplateError(
            "The education-age section has a line that the run cannot apply in "
            "Python")
    names = tuple(listed["names"].split())
    if not names or len(set(names)) != len(names) \
            or any(name not in source.blocks for name in names):
        raise TemplateError("The education-age section names an unknown variable")
    if template is None:
        _EDUCATION_AGE_CACHE.append(names)
    return names


def education_age_rules(variable: str, template: Template | None = None) -> tuple:
    """``(("education_age",),)`` for a variable that the section "Correction
    min age" clears, else ``()`` (Added 2026-10-08, the education-age rule).
    The rule is `replace <v> = . if age < ed_mod_age & !missing(age)`, or the
    same line with ``""`` for a text variable."""
    return (EDUCATION_AGE_RULE,) if variable in education_age_variables(template) \
        else ()


def group_rules(variable: str, template: Template | None = None) -> tuple:
    """``(("ne", "lstatus", k),)`` for a variable of an lstatus group whose
    block has no line "lstatus != k", else ``()``.

    Added (2026-10-09, the lstatus group). The group is the group of the
    universe check of the variable (checker_layer.lstatus_group): employed
    (1), unemployed (2) or outside the labor force (3). The template block of
    industry_orig, occup_orig and unitwage has no such line, so their values
    outside the group stayed. The rendered slot of such a variable ends with
    the line (_compile_construction), once, so Python and Stata agree. A
    block with the line keeps it and gets no second one. Owner, 2026-10-09:
    "It should just be everyone in lstatus = 1", and "Do-file blanks them"."""
    group = checker_layer.lstatus_group(variable)
    if group is None:
        return ()
    rule = ("ne", "lstatus", group[1])
    return () if rule in fixed_rules(variable, template) else (rule,)


def group_line(variable: str, kind: str) -> str | None:
    """The do-file line of the group rule of one variable
    (``replace <v> = . if lstatus != k``, with ``""`` for a text), or None
    for a variable with no group rule (Added 2026-10-09, the lstatus
    group)."""
    rules = group_rules(variable)
    if not rules:
        return None
    blank = '""' if kind == "string" else "."
    return f"replace {variable} = {blank} if lstatus != {rules[0][2]}"


def final_rules(variable: str, template: Template | None = None) -> tuple:
    """The rules that the do-file applies to one variable after its slot:
    the fixed lines of its block (fixed_rules), then the education-age rule
    (education_age_rules).

    Added (2026-10-08, the education-age rule). The executor and the checker
    replay apply these rules, so the Python result equals the do-file.

    CHANGED (2026-10-09, the lstatus group): the group rule (group_rules)
    comes first, because its line ends the slot, before the fixed lines of
    the block.

    CHANGED (2026-11-14, lstatus residual): the residual of lstatus
    (residual_rules) comes first, because its line is in the slot, before
    the line for a blank age.

    CHANGED (2026-11-14, text weight): the rule of 0 or less (not_positive_rules)
    comes last."""
    fixed = fixed_rules(variable, template)
    return residual_rules(variable, fixed) + group_rules(variable, template) \
        + fixed + education_age_rules(variable, template) \
        + not_positive_rules(variable)


def not_positive_rules(variable: str) -> tuple:
    """(("not_positive", variable),) for weight and weight_q, else (). The
    rule sets a weight of 0 or less to missing (NOT_POSITIVE_LINE).

    Added (2026-11-14, text weight). The rule holds for every weight card,
    with a text source or a number source."""
    if variable in schema_catalog.WEIGHT_VARIABLES:
        return (("not_positive", variable),)
    return ()


# Added (2026-11-14, text weight): the line of the slot of a weight. Stata
# sorts a missing value above every number, so a blank stays blank.
NOT_POSITIVE_LINE = "replace {variable} = . if {variable} <= 0"


# Added (2026-11-14, lstatus residual): the line of the slot that gives 3
# to each person with no 1 or 2 and a known age of minlaborage or more.
RESIDUAL_LINE = ("replace lstatus = 3 if missing(lstatus) & age >= minlaborage "
                 "& !missing(age)")


def residual_rules(variable: str, fixed: tuple) -> tuple:
    """(("labor_residual",),) for lstatus when its block has the labor-age
    line, else (). The rule fills a blank lstatus with 3 where age and
    minlaborage are known and age >= minlaborage (RESIDUAL_LINE).

    Added (2026-11-14, lstatus residual). The agent writes routes for 1 and
    2 only. The executor and the checker replay apply this rule as the
    do-file does."""
    if variable == "lstatus" and ("labor_age",) in fixed:
        return (("labor_residual",),)
    return ()


def lstatus_rule(variable: str) -> tuple | None:
    """The rule ("ne", "lstatus", k) of the final rules of one variable: the
    template line, for example ``replace empstat = . if lstatus != 1``, or
    the group rule (group_rules). None for another variable.

    Added (2026-10-09, the lstatus group). The universe of the card and the
    executor read this rule, so industry_orig gets the universe "employed
    (lstatus = 1)" as empstat does."""
    return next((tuple(rule) for rule in final_rules(variable)
                 if rule[0] == "ne" and rule[1] == "lstatus"), None)


def derivative_diagnostics(template: Template | None = None) -> dict[str, dict]:
    """Return formula and placeholder diagnostics for historical candidates."""
    return (template or Template.from_path()).derivative_diagnostics()


def _configured_automatic_derivatives(records: Mapping[str, dict]) -> tuple[str, ...]:
    """Read the exact automatic set from the shared 75-variable catalog."""
    names = tuple(schema_catalog.catalog_scopes()["automatic"])
    unknown = sorted(set(names) - records.keys())
    if unknown:
        raise TemplateError(
            "Automatic catalog variable is outside derivative diagnostics: "
            + ", ".join(unknown))
    return names


def _name(value: str) -> str:
    if not isinstance(value, str) or not _NAME.fullmatch(value):
        raise UnsupportedConstruction(f"Unsupported Stata column name: {value!r}")
    return value


def _literal(value: Any) -> str:
    if value is None:
        return "."
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)):
        try:
            finite = math.isfinite(value)
        except OverflowError:
            finite = False
        if not finite:
            raise UnsupportedConstruction("Nonfinite numeric literal")
        return str(value)
    if isinstance(value, str):
        # Strings are data, never macro expansions, commands or delimiters.
        if any(token in value for token in ('"', '`', '$', '\r', '\n', '\x00')):
            raise UnsupportedConstruction("String literal needs unsupported Stata escaping")
        return '"' + value + '"'
    raise UnsupportedConstruction(f"Unsupported literal: {value!r}")


def _literal_kind(value: Any) -> str:
    if isinstance(value, bool):
        raise UnsupportedConstruction("Boolean values are not Stata numeric or string data literals")
    if isinstance(value, str):
        return "string"
    if isinstance(value, (int, float)):
        try:
            finite = math.isfinite(value)
        except OverflowError:
            finite = False
        if not finite:
            raise UnsupportedConstruction("Nonfinite numeric literal")
        return "numeric"
    if value is None:
        return "missing"
    raise UnsupportedConstruction(f"Unsupported literal: {value!r}")


def _stata_code_key(value: Any) -> tuple[str, str]:
    """Return the equality key Stata applies to a source-code literal."""
    kind = _literal_kind(value)
    if kind == "missing":
        raise UnsupportedConstruction("Missing cannot be a crosswalk/recode source code")
    if kind == "string":
        return kind, value
    try:
        number = float(value)
    except (OverflowError, ValueError):
        raise UnsupportedConstruction(f"Numeric source code is outside Stata double range: {value!r}") from None
    if not math.isfinite(number):
        raise UnsupportedConstruction(f"Numeric source code is outside Stata double range: {value!r}")
    # IEEE negative zero compares equal to zero in Stata.
    if number == 0:
        number = 0.0
    return kind, number.hex()


def _value_kind(variable: str) -> str:
    contract = json.loads((schema_catalog.ROOT / "contract schema" / f"contract_{variable}.json").read_text())
    value = contract["$defs"]["value"]
    return "string" if value.get("type") == "string" or (
        value.get("enum") and all(isinstance(v, str) for v in value["enum"])) else "numeric"


def _columns(value: Iterable[str]) -> frozenset[str]:
    if isinstance(value, (str, bytes)):
        raise ValueError("Assembly columns must be a collection of column names")
    try:
        columns = frozenset(value)
    except TypeError:
        raise ValueError("Assembly columns must be a collection of column names") from None
    if not all(isinstance(column, str) and column for column in columns):
        raise ValueError("Assembly columns must be nonempty strings")
    return columns


def _column_types(value: Mapping[str, str] | None) -> dict[str, str]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise ValueError("column_types must map column names to string or numeric")
    result = dict(value)
    if not all(isinstance(name, str) and name and kind in {"string", "numeric"}
               for name, kind in result.items()):
        raise ValueError("column_types must map column names to string or numeric")
    return result


def _check_expected_context(proposals: Iterable[dict], expected_survey_id: str,
                            expected_input_revision: Mapping[str, Any],
                            expected_shared_payload_sha256: str) -> None:
    if not isinstance(expected_survey_id, str) or not expected_survey_id:
        raise ValueError("expected_survey_id must be a trusted nonempty string")
    if not isinstance(expected_input_revision, Mapping):
        raise ValueError("expected_input_revision must be a trusted mapping")
    if (not isinstance(expected_shared_payload_sha256, str)
            or not _SHA256.fullmatch(expected_shared_payload_sha256)):
        raise ValueError(
            "expected_shared_payload_sha256 must be a trusted SHA-256"
        )
    proposals = tuple(proposals)
    if proposals:
        first_survey = proposals[0].get("survey_id")
        first_revision = proposals[0].get("input_revision")
        if any(proposal.get("survey_id") != first_survey for proposal in proposals[1:]):
            raise ValueError("Batch proposals must share one survey_id")
        if any(proposal.get("input_revision") != first_revision for proposal in proposals[1:]):
            raise ValueError("Batch proposals must share one input_revision")
        first_shared = proposals[0].get("shared_payload_sha256")
        if any(proposal.get("shared_payload_sha256") != first_shared
               for proposal in proposals[1:]):
            raise ValueError(
                "Batch proposals must share one shared_payload_sha256"
            )
    revision = dict(expected_input_revision)
    for proposal in proposals:
        if proposal.get("survey_id") != expected_survey_id:
            raise ValueError("Proposal survey_id does not match the trusted expected survey")
        if proposal.get("input_revision") != revision:
            raise ValueError("Proposal input_revision does not match the trusted expected revision")
        if proposal.get("shared_payload_sha256") \
                != expected_shared_payload_sha256:
            raise ValueError(
                "Proposal shared_payload_sha256 does not match the trusted payload"
            )


def _approved_dependency_revisions(
        approved_dependencies: Mapping[str, Mapping[str, Any]], *,
        expected_survey_id: str, expected_input_revision: Mapping[str, Any],
        official_template: Template) -> dict[str, str]:
    """Validate approved results and bind each one to this exact input."""
    if not isinstance(approved_dependencies, Mapping):
        raise ValueError("approved_dependencies must be a trusted mapping")
    expected_revision = dict(expected_input_revision)
    result = {}
    for variable, identity in approved_dependencies.items():
        variable = _name(variable)
        if variable not in official_template.blocks:
            raise ValueError("Approved dependency is not a GLD template variable: " + variable)
        if not isinstance(identity, Mapping) or set(identity) != {
                "survey_id", "input_revision", "shared_payload_sha256",
                "result_revision", "approval_scope"}:
            raise ValueError(
                "Each approved dependency must contain only survey_id, input_revision "
                "shared_payload_sha256, result_revision and approval_scope")
        if identity["survey_id"] != expected_survey_id:
            raise ValueError("Approved dependency survey_id does not match the trusted survey: " + variable)
        if identity["input_revision"] != expected_revision:
            raise ValueError("Approved dependency input_revision does not match the trusted revision: " + variable)
        if (not isinstance(identity["shared_payload_sha256"], str)
                or not _SHA256.fullmatch(identity["shared_payload_sha256"])):
            raise ValueError(
                "Approved dependency shared_payload_sha256 must be a lowercase "
                "SHA-256: " + variable)
        revision = identity["result_revision"]
        if not isinstance(revision, str) or not _SHA256.fullmatch(revision):
            raise ValueError(
                "Approved dependency result_revision must be a lowercase SHA-256: "
                + variable)
        if identity.get("approval_scope") != "complete":
            raise ValueError(
                "Approved dependency is not a complete result: " + variable)
        result[variable] = revision
    return result


def _check_global_preservation_names(proposals: Iterable[dict], template: Template,
                                     available_columns: frozenset[str]) -> None:
    proposals = tuple(proposals)
    proposal_sources = {source["id"] for proposal in proposals
                        for source in proposal.get("sources", [])}
    aliases: dict[str, str] = {}
    for proposal in proposals:
        variable = proposal.get("variable", "<unknown>")
        preservation = proposal.get("preserve_and_compare") or {}
        for entry in preservation.get("preserved_names", []):
            alias = _name(entry["name"])
            if alias in aliases:
                raise UnsupportedConstruction(
                    f"Preservation name {alias} is reused by {aliases[alias]} and {variable}")
            if alias in template.blocks:
                raise UnsupportedConstruction("Preservation name collides with a GLD template variable: " + alias)
            if alias in proposal_sources:
                raise UnsupportedConstruction("Preservation name collides with a proposal source: " + alias)
            if alias in available_columns:
                raise UnsupportedConstruction("Preservation name already exists in the approved assembly: " + alias)
            aliases[alias] = variable


# ---------------------------------------------------------------------------
# the comments of a block (2026-10-28, readable export)
# ---------------------------------------------------------------------------
#
# Added (2026-10-28, readable export). Owner, 2026-10-28, about the comment
# "a code with no row stays missing": "Ok pls dont sound AI like this one is
# so bas ... Avoid ai sounding comments or prose." A comment that code writes
# into a block reads like a comment that a GLD harmonizer types. It is short,
# it starts with a capital letter, and it has no final period. A fixed value,
# a copy, a recode, a code map, a formula and the universe line get no
# comment, because the code says it. A comment stays where the code does not
# give the reason: the household fill, the head rule, an operation with a
# helper, a declared missing code with no replace line and the routes. The
# "* Note:" lines keep their words.

UNRESOLVED_COMMENT = "* Unresolved: no approved code yet"


def head_comments(other: Any) -> list[str]:
    """The comment lines of the head rule. ``other`` is the code that a
    second head gets."""
    return ["* One head per household",
            "* No head: the spouse becomes the head, else the first in the ranking",
            f"* More than one head: the first in the ranking stays, the others get "
            f"{other}",
            "* Ranking: known sex and age first, then male, then older, then "
            "lowest pid"]


def fill_comment(variable: str, keys: Iterable[str]) -> str:
    """The comment line of a household fill, for example "* Fill missing
    urban from the household (hhid)". A line past 80 columns leaves out the
    key names."""
    line = f"* Fill missing {variable} from the household ({', '.join(keys)})"
    return line if len(line) <= _READABLE_WIDTH \
        else f"* Fill missing {variable} from the household"


def _capital(text: str, names: Iterable[str] = ()) -> str:
    """``text`` with a capital first letter and no final period. A text whose
    first word is a column or variable name of ``names`` keeps its first
    letter, because Stata names are case sensitive."""
    text = text.strip().rstrip(".").rstrip()
    first = text.split(" ", 1)[0].rstrip(",;:")
    if text and text[0].islower() and first.isalpha() and first not in set(names):
        text = text[0].upper() + text[1:]
    return text


def keeps_compiled_form(block: str) -> bool:
    """True when the code lines of ``block`` keep the compiled form: the
    flag line of the compiled form (_FLAG_HEAD), or a tempvar line.
    Added (2026-10-28, readable export) for the export, which keeps the
    saved block of such a render."""
    for line in block.splitlines():
        code = line.strip()
        if code.startswith(_FLAG_HEAD.strip()) or re.match(r"tempvar\b", code):
            return True
    return False


class _Compiler:
    def __init__(self, proposal: dict, *, available_columns: frozenset[str],
                 template_order: Mapping[str, int],
                 approved_dependency_revisions: Mapping[str, str],
                 column_types: Mapping[str, str] | None = None,
                 crosswalks: Mapping[str, list[dict]] | None = None,
                 household_period: Iterable[Any] | None = None):
        self.proposal = proposal
        # CHANGED (2026-11-04, rotation panel): the trusted time parts
        # (column, width) of a rotation panel. hsize and the head rule group
        # by hhid and these parts, and the pid block checks pid with them.
        self.household_period = _period_parts(household_period)
        self.variable = _name(proposal["variable"])
        self.kind = _value_kind(self.variable)
        self.sources = {s["id"]: s for s in proposal["sources"]}
        self.bindings = {b["question_id"]: b for b in proposal.get("bindings", [])}
        self.questions = {q["id"]: q for q in proposal.get("questions", [])}
        self.available_columns = available_columns
        self.target_exists = self.variable in available_columns
        self.template_order = dict(template_order)
        self.approved_dependency_revisions = dict(approved_dependency_revisions)
        self.types = _column_types(column_types)
        self.crosswalks = crosswalks or {}
        self.lines: list[str] = []
        self.serial = 0
        self.question_stack: set[str] = set()
        # One temporary variable holds each question's applies_if state. A
        # separate counter keeps the names of the other temporaries stable.
        self.asked_vars: dict[str, str] = {}
        self.asked_serial = 0
        # Added (2026-10-28, readable code): the flag line of a block that
        # keeps the compiled form (_plain_lines sets it), or None.
        self.plain_flag: str | None = None
        # CHANGED (2026-11-14, plain do-file): the export sets do_file, and
        # then the writers give the do-file form. The card keeps its bytes.
        # do_file_pre holds the lines of the helpers that a condition reads
        # (the plain helper _universe). They come first in the block.
        self.do_file = False
        self.do_file_pre: list[str] = []
        self.do_file_helpers: list[str] = []
        self.do_file_lists: dict[tuple, str] = {}

    def source_kind(self, source: str) -> str:
        source = _name(source)
        if source not in self.types:
            raise UnsupportedConstruction(
                "Source literal or expression needs trusted column_types: " + source)
        return self.types[source]

    def input_kind(self, value: dict) -> str:
        if "source_id" in value:
            return self.source_kind(value["source_id"])
        if "gld_variable" in value:
            return _value_kind(self.input(value))
        raise UnsupportedConstruction("Question inputs in expressions need explicit source-column expressions")

    def validate_literal(self, source: str, value: Any) -> None:
        if value is None:
            return
        actual = _literal_kind(value)
        expected = self.source_kind(source)
        if actual != expected:
            raise UnsupportedConstruction(
                f"Literal {value!r} is {actual}, but source {source} is {expected}")

    def validate_input_literal(self, input_value: dict, value: Any) -> None:
        if value is None:
            return
        actual = _literal_kind(value)
        expected = self.input_kind(input_value)
        if actual != expected:
            raise UnsupportedConstruction(
                f"Literal {value!r} is {actual}, but input {self.input(input_value)} is {expected}")

    def validate_dependencies(self) -> None:
        target_rank = self.template_order.get(self.variable)
        if target_rank is None:
            raise TemplateError("Proposal target has no official template block: " + self.variable)
        for dependency in self.proposal.get("dependencies", []):
            dependency = _name(dependency)
            dependency_rank = self.template_order.get(dependency)
            if dependency_rank is None:
                raise UnsupportedConstruction("Unknown GLD dependency: " + dependency)
            if dependency_rank >= target_rank:
                raise UnsupportedConstruction(
                    f"Forward GLD dependency {dependency} cannot construct {self.variable} in official template order")
            if dependency not in self.approved_dependency_revisions:
                raise UnsupportedConstruction(
                    f"GLD dependency {dependency} has no trusted approved result")
            expected_revision = self.proposal["dependency_revisions"][dependency]
            if self.approved_dependency_revisions[dependency] != expected_revision:
                raise UnsupportedConstruction(
                    f"GLD dependency {dependency} approved result_revision does not match "
                    "the proposal dependency_revision")

    def validate_sources(self) -> None:
        for source, record in self.sources.items():
            _name(source)
            if record["kind"] == "derived_source":
                if source not in self.proposal["dependencies"]:
                    raise UnsupportedConstruction(
                        "Derived source must be a declared GLD dependency: " + source)
                if source not in self.approved_dependency_revisions:
                    raise UnsupportedConstruction(
                        "Derived source has no trusted approved result: " + source)
            for code in record.get("missing_codes", []):
                if code is not None:
                    self.validate_literal(source, code)

    def validate_question_bindings(self) -> None:
        for qid, binding in self.bindings.items():
            question = self.questions[qid]
            if binding["status"] != "matched" or question["response_type"] != "single_choice":
                continue
            seen: dict[tuple[str, str], Any] = {}
            for link in binding["code_map"]:
                source = link["source_id"]
                for code in link["stored_codes"]:
                    self.validate_literal(source, code)
                    key = _stata_code_key(code)
                    if key in seen:
                        raise UnsupportedConstruction(
                            f"Overlapping single-choice stored-code mapping for {qid}: "
                            f"{seen[key]!r} and {code!r}")
                    seen[key] = code

    def temp(self, purpose: str, kind: str, value: str) -> str:
        self.serial += 1
        local = f"gld_{purpose}{self.serial}"
        self.lines.append(f"tempvar {local}")
        name = f"`{local}'"
        self.lines.append(f"generate {kind} {name} = {value}")
        return name

    def asked(self, qid: str) -> str:
        """Return the Stata state of one question's applies_if condition.

        The compiler computes the state once per question. Inline copies of a
        chain of printed skips grow too long for one Stata expression.
        """
        if qid in self.asked_vars:
            return self.asked_vars[qid]
        self.question_stack.add(qid)
        try:
            # CHANGED (2026-09-29, data logic): the executor uses a printed
            # skip rule only when every question that it names has a matched
            # binding. The Stata block uses the same rule.
            state = self.condition(
                checker_layer.usable_applies_if(
                    self.questions[qid], list(self.bindings.values())),
                applicability=True)
        finally:
            self.question_stack.remove(qid)
        if state not in {"1", "."}:
            self.asked_serial += 1
            local = f"gld_asked{self.asked_serial}"
            self.lines.append(f"tempvar {local}")
            self.lines.append(f"generate byte `{local}' = {state}")
            state = f"`{local}'"
        self.asked_vars[qid] = state
        return state

    def known(self, source: str) -> str:
        source = _name(source)
        terms = [f"!missing({source})"]
        for code in self.sources.get(source, {}).get("missing_codes", []):
            if code is not None:
                self.validate_literal(source, code)
                terms.append(f"({source} != {_literal(code)})")
        return "(" + " & ".join(terms) + ")"

    def input(self, value: dict) -> str:
        if "source_id" in value:
            return _name(value["source_id"])
        if "gld_variable" in value:
            dependency = _name(value["gld_variable"])
            target_rank = self.template_order.get(self.variable)
            dependency_rank = self.template_order.get(dependency)
            if dependency_rank is None:
                raise UnsupportedConstruction("Unknown GLD dependency: " + dependency)
            if target_rank is None or dependency_rank >= target_rank:
                raise UnsupportedConstruction(
                    f"Forward GLD dependency {dependency} cannot construct {self.variable} in official template order")
            return dependency
        raise UnsupportedConstruction("Question inputs in arithmetic need explicit source-column expressions")

    def input_known(self, value: dict) -> str:
        name = self.input(value)
        return self.known(name) if "source_id" in value else f"!missing({name})"

    def combine(self, expressions: list[str], mode: str) -> str:
        # Four states: 1 true, 0 false, . unknown, -1 not applicable.
        # Not-applicable is false for routing but survives negation, which is
        # necessary when different questionnaire forms feed alternate routes.
        if mode == "all":
            false = " | ".join(f"({e} == 0)" for e in expressions)
            not_applicable = " | ".join(f"({e} == -1)" for e in expressions)
            true = " & ".join(f"({e} == 1)" for e in expressions)
            return (
                f"cond({false}, 0, cond({not_applicable}, -1, "
                f"cond({true}, 1, .)))"
            )
        true = " | ".join(f"({e} == 1)" for e in expressions)
        # Stata refuses missing() inside missing(). A state code is numeric,
        # so ">= ." is the same test.
        unknown = " | ".join(f"(({e}) >= .)" for e in expressions)
        not_applicable = " | ".join(f"({e} == -1)" for e in expressions)
        return (
            f"cond({true}, 1, cond({unknown}, ., "
            f"cond({not_applicable}, -1, 0)))"
        )

    def test(self, value: dict, operator: str, wanted: Any,
             applicability: bool = False) -> str:
        if "question_id" in value:
            qid = value["question_id"]
            if qid in self.question_stack:
                raise UnsupportedConstruction("Cyclic questionnaire routing: " + qid)
            binding = self.bindings.get(qid)
            if binding is None or binding["status"] != "matched":
                return "."
            question = self.questions[qid]
            if question["response_type"] != "single_choice" or len(binding["source_ids"]) != 1:
                raise UnsupportedConstruction("Question tests currently require one single-choice column: " + qid)
            if operator not in {"eq", "ne", "in", "not_in"}:
                raise UnsupportedConstruction("Question test needs an explicit source expression: " + operator)
            source = binding["source_ids"][0]
            asked = self.asked(qid)
            # In a route, a skipped question is not applicable (-1). In an
            # applies_if condition, a skipped question has no answer, so the
            # test takes the checker's absent-answer value.
            skipped = (
                "1" if checker_layer.absent_answer({"operator": operator, "value": wanted})
                else "0"
            ) if applicability else "-1"
            if wanted is None and operator in {"eq", "ne"}:
                # A stored code outside the reviewed code map reads as blank
                # in the executor, so the blank test uses the code map too.
                known = self.known(source)
                mapped = [code for link in binding["code_map"]
                          for code in link["stored_codes"] if code is not None]
                if binding["code_map"]:
                    known = (f"(({self.test({'source_id': source}, 'in', mapped)})"
                             " == 1)")
                positive = f"!({known})" if operator == "eq" else known
                return (
                    f"cond(({asked}) == 1, {positive}, "
                    f"cond(inlist(({asked}), 0, -1), {skipped}, .))"
                )
            codes = wanted if isinstance(wanted, list) else [wanted]
            # CHANGED (2026-09-29, check cleanup): a null in an in or not_in
            # list tests a blank answer, as in the executor and the checker.
            null_listed = operator in {"in", "not_in"} and None in codes
            listed = [code for code in codes if code is not None]
            matching = [link for link in binding["code_map"]
                        if link["question_code"] in listed]
            if not matching and not null_listed:
                raise UnsupportedConstruction("Question response has no stored-code mapping: " + qid)
            # The executor skips a blank stored value before it reads the
            # code map, so a null stored code never matches.
            stored = [code for link in matching for code in link["stored_codes"]
                      if code is not None]
            all_stored = [code for link in binding["code_map"]
                          for code in link["stored_codes"] if code is not None]
            positive = self.test({"source_id": source}, "in", stored)
            if operator in {"ne", "not_in"}:
                positive = f"!({positive})"
            # CHANGED (2026-09-29, data logic): a blank answer, and a stored
            # code outside the complete reviewed code map, read as blank. A
            # test for a listed answer is then false, and ne and not_in are
            # true, as in the executor.
            blank = "1" if operator in {"ne", "not_in"} else "0"
            if null_listed:
                blank = "1" if operator == "in" else "0"
            represented = self.test({"source_id": source}, "in", all_stored)
            positive = f"cond(({represented}) == 1, {positive}, {blank})"
            return (
                f"cond(({asked}) == 1, {positive}, "
                f"cond(inlist(({asked}), 0, -1), {skipped}, .))"
            )
        name = self.input(value)
        known = self.input_known(value)
        if wanted is None and operator in {"eq", "ne"}:
            return f"!({known})" if operator == "eq" else known
        if operator in {"contains_any", "contains_all"}:
            raise UnsupportedConstruction("Multi-response storage must be explicitly resolved before rendering")
        # CHANGED (2026-09-29, data logic): the blank reading. On a blank
        # value the test takes the value ``blank``: false for a listed value
        # or a range, true for ne and not_in, as in the executor.
        blank = "1" if operator in {"ne", "not_in"} else "0"
        if operator in {"in", "not_in"}:
            for item in wanted:
                self.validate_input_literal(value, item)
            # A null item matches only a blank. It goes into ``blank``, so no
            # ``== .`` term reaches a string column.
            listed = [x for x in wanted if x is not None]
            if len(listed) != len(wanted):
                blank = "1" if operator == "in" else "0"
            comparisons = [f"({name} == {_literal(x)})" for x in listed]
            inner = "(" + " | ".join(comparisons) + ")" if comparisons else "0"
            if operator == "not_in":
                inner = f"!({inner})"
        else:
            self.validate_input_literal(value, wanted)
            sign = {"eq": "==", "ne": "!=", "lt": "<", "le": "<=", "gt": ">", "ge": ">="}[operator]
            inner = f"({name} {sign} {_literal(wanted)})"
        return f"cond({known}, {inner}, {blank})"

    def condition(self, node: dict, applicability: bool = False) -> str:
        if "always" in node:
            return "1"
        if "unresolved" in node:
            return "."
        for key in ("all", "any"):
            if key in node:
                return self.combine(
                    [self.condition(c, applicability) for c in node[key]], key)
        if "not" in node:
            child = self.condition(node["not"], applicability)
            return f"cond(({child}) == -1, -1, cond(({child}) >= ., ., !({child})))"
        if "input" in node:
            return self.test(node["input"], node["operator"], node["value"],
                             applicability)
        left, right = self.input(node["left"]), self.input(node["right"])
        if self.input_kind(node["left"]) != self.input_kind(node["right"]):
            raise UnsupportedConstruction("Compared inputs must have the same trusted type")
        left_known = self.input_known(node["left"])
        right_known = self.input_known(node["right"])
        known = left_known + " & " + right_known
        sign = {"eq": "==", "ne": "!=", "lt": "<", "le": "<=", "gt": ">", "ge": ">="}[node["operator"]]
        # CHANGED (2026-09-29, data logic): a blank equals only a blank. A
        # range with a blank side is false.
        both_blank = f"(!({left_known}) & !({right_known}))"
        blank = {"eq": both_blank, "ne": f"!{both_blank}"}.get(node["operator"], "0")
        return f"cond({known}, {left} {sign} {right}, {blank})"

    def expression(self, node: dict) -> tuple[str, str, str]:
        """Return (Stata expression, known-values guard, result kind)."""
        if "literal" in node:
            value = node["literal"]
            return _literal(value), "1" if value is not None else "0", _literal_kind(value)
        if "input" in node:
            return (self.input(node["input"]), self.input_known(node["input"]),
                    self.input_kind(node["input"]))
        op = node["operator"]
        params = {p["name"]: p["value"] for p in node["parameters"]}
        if len(params) != len(node["parameters"]):
            raise UnsupportedConstruction("Duplicate expression parameters")
        if op not in {"add", "subtract", "multiply", "divide", "minimum", "maximum", "floor", "round", "concatenate"}:
            raise UnsupportedConstruction(f"Expression {op} needs an explicit execution specification")
        allowed = {"separator"} if op == "concatenate" else {"increment"} if op == "round" else set()
        if set(params) - allowed:
            raise UnsupportedConstruction(f"Unsupported {op} parameters: {sorted(set(params) - allowed)}")
        parts = [self.expression(a) for a in node["arguments"]]
        expressions = [p[0] for p in parts]
        known = "(" + " & ".join(p[1] for p in parts) + ")"
        kinds = [p[2] for p in parts]
        if op in {"floor", "round"}:
            if len(parts) != 1:
                raise UnsupportedConstruction(f"{op} needs one argument")
            if kinds != ["numeric"]:
                raise UnsupportedConstruction(f"{op} requires one numeric argument")
            if op == "floor":
                return f"floor({expressions[0]})", known, "numeric"
            increment = params.get("increment", 1)
            if not isinstance(increment, (int, float)) or isinstance(increment, bool) or increment <= 0:
                raise UnsupportedConstruction("Round increment must be positive")
            return f"round({expressions[0]}, {_literal(increment)})", known, "numeric"
        if op in {"minimum", "maximum"}:
            if len(parts) < 2:
                raise UnsupportedConstruction(f"{op} needs at least two arguments")
            if any(kind != "numeric" for kind in kinds):
                raise UnsupportedConstruction(f"{op} requires numeric arguments")
            return (f"{'min' if op == 'minimum' else 'max'}({', '.join(expressions)})",
                    known, "numeric")
        if op == "concatenate":
            if len(parts) < 2:
                raise UnsupportedConstruction("concatenate needs at least two arguments")
            if any(kind != "string" for kind in kinds):
                raise UnsupportedConstruction(
                    "Concatenation requires string inputs; supply trusted column_types or an explicit prior conversion")
            separator_value = params.get("separator", "")
            if not isinstance(separator_value, str):
                raise UnsupportedConstruction("Concatenation separator must be a string")
            separator = _literal(separator_value)
            return "(" + (" + " + separator + " + ").join(expressions) + ")", known, "string"
        if len(parts) < 2:
            raise UnsupportedConstruction(f"{op} needs at least two arguments")
        if any(kind != "numeric" for kind in kinds):
            raise UnsupportedConstruction(f"{op} requires numeric arguments")
        symbol = {"add": "+", "subtract": "-", "multiply": "*", "divide": "/"}[op]
        if op == "divide":
            known += " & " + " & ".join(f"({e} != 0)" for e in expressions[1:])
        return "(" + f" {symbol} ".join(expressions) + ")", known, "numeric"

    def copy(self, target: str, source: str, conversion: str, guard: str) -> None:
        source = _name(source)
        guard = f"({guard}) & {self.known(source)}"
        expected = "string" if self.kind == "string" else "numeric"
        if conversion == "identity":
            self.lines.extend([f"confirm {expected} variable {source}",
                               f"replace {target} = {source} if {guard}"])
        elif conversion == "lossless_numeric":
            if self.kind == "string":
                raise UnsupportedConstruction("Numeric conversion cannot construct a string target")
            self.lines.extend([f"capture confirm numeric variable {source}", "if _rc == 0 {",
                               f"    replace {target} = {source} if {guard}", "}", "else {",
                               f"    assert !missing(real({source})) if {guard}",
                               f"    replace {target} = real({source}) if {guard}", "}"])
        elif conversion == "lossless_string":
            if self.kind != "string":
                raise UnsupportedConstruction("String conversion cannot construct a numeric target")
            self.lines.extend([f"capture confirm string variable {source}", "if _rc == 0 {",
                               f"    replace {target} = {source} if {guard}", "}", "else {",
                               f'    replace {target} = strtrim(strofreal({source}, "%24.17g")) if {guard}',
                               f"    assert real({target}) == {source} if {guard}", "}"])
        else:
            raise UnsupportedConstruction("Unsupported conversion: " + conversion)

    def household_fill(self, target: str, keys: list[str], guard: str) -> None:
        """Fill each member with no value from the one value of its household.

        CHANGED (2026-09-30, household fill): the same rule as
        checker_layer.household_fill. A row counts only in the scope and
        with every key part present. A household with one distinct value
        fills its members that have no value. The row order comes back at
        the end. A text target takes [_N], because "" sorts first; a number
        takes [1], because . sorts last.
        """
        names = [_name(key) for key in keys]
        if not names:
            raise UnsupportedConstruction("A household fill needs a key column")
        absent = [name for name in names if name not in self.available_columns]
        if absent:
            raise UnsupportedConstruction(
                "Household key is absent from the approved assembly: " + ", ".join(absent))
        by = " ".join(names)
        complete = " & ".join(f"!missing({name})" for name in names)
        order = self.temp("hh_row", "long", "_n")
        self.serial += 1
        first = f"gld_hh_first{self.serial}"
        self.serial += 1
        count = f"gld_hh_values{self.serial}"
        pick = "[_N]" if self.kind == "string" else "[1]"
        self.lines.extend([
            f"tempvar {first} {count}",
            f"bysort {by} {target}: generate byte `{first}' = _n == 1 & "
            f"!missing({target}) & ({guard}) & {complete}",
            f"bysort {by}: egen `{count}' = total(`{first}')",
            f"bysort {by} ({target}): replace {target} = {target}{pick} if "
            f"missing({target}) & `{count}' == 1 & ({guard}) & {complete}",
            f"sort {order}",
        ])

    def household_head(self, target: str, guard: str) -> None:
        """Give each household exactly one head (relationharm == 1).

        Added (2026-10-02, build D head rule). The same rule as
        checker_layer.household_head. Owner, 2026-10-02: "So there should be
        one household head... Its the spouse thats next as household head."
        The lines read the GLD columns hhid, pid, male and age of the earlier
        blocks. `sort` runs on a completeness flag, on a sex rank (male 0,
        female 1, missing 2) and on the negative age. A missing value is the
        largest number in Stata, so a missing sex or age comes last with no
        sort option. The skill's `gsort hhid -head_priority -male -age` also
        puts a missing value last, but its option mfirst puts it first
        (measured on Stata 19.0 MP, 2026-10-02), so the block does not depend
        on gsort. The row order comes back at the end.

        CHANGED (2026-10-03, rank fix): the flag is 0 for a member with a
        known sex (male or female) and a known age, and 1 for the others. It
        is the first sort key, so a woman with an age ranks before a man with
        no age. Owner, 2026-10-03: "Yes, women with age is prioritized". The
        skill's gsort sorts on the sex first, so it ranks the man first.
        """
        inputs = checker_layer.HEAD_INPUTS
        own = self.template_order.get(self.variable)
        if own is None or any(self.template_order.get(name) is None
                              or self.template_order[name] >= own
                              for name in inputs):
            raise UnsupportedConstruction(
                "The head rule needs hhid, pid, male and age before " + self.variable)
        head, spouse, other = (checker_layer.HEAD_CODE, checker_layer.SPOUSE_CODE,
                               checker_layer.OTHER_RELATIVES_CODE)
        # CHANGED (2026-10-28, readable export): the comments read like the
        # comments of a GLD harmonizer (head_comments). Owner, 2026-10-28:
        # "Avoid ai sounding comments or prose."
        self.lines.extend(head_comments(other))
        order = self.temp("hh_row", "long", "_n")
        # CHANGED (2026-11-04, rotation panel): in a rotation panel the rule
        # ranks the people of the household of one period (hhid and the time
        # parts), as checker_layer.household_head does with the same key.
        house = "hhid"
        if self.household_period:
            self.serial += 1
            name = f"gld_head_household{self.serial}"
            self.lines.extend(_operations().period_key_lines(
                self, self.household_period, name, "hhid"))
            house = f"`{name}'"
        names = {}
        for purpose in ("member", "known", "heads", "spouses", "candidate",
                        "sex", "older", "nopid", "first", "incomplete"):
            self.serial += 1
            names[purpose] = f"gld_head_{purpose}{self.serial}"
        t = {purpose: f"`{name}'" for purpose, name in names.items()}
        self.lines.extend([
            "tempvar " + " ".join(names.values()),
            f"generate byte {t['member']} = ({guard}) & !missing({house})",
            f"bysort {house}: egen {t['known']} = total({t['member']} & "
            f"!missing({target}))",
            f"by {house}: egen {t['heads']} = total({t['member']} & {target} == {head})",
            f"by {house}: egen {t['spouses']} = total({t['member']} & "
            f"{target} == {spouse})",
            f"generate byte {t['candidate']} = {t['member']} & {t['known']} > 0 "
            f"& {t['heads']} != 1",
            f"replace {t['candidate']} = {t['candidate']} & {target} == {head} "
            f"if {t['heads']} > 1",
            f"replace {t['candidate']} = {t['candidate']} & {target} == {spouse} "
            f"if {t['heads']} == 0 & {t['spouses']} > 0",
            f"generate byte {t['sex']} = cond(male == 1, 0, cond(male == 0, 1, 2))",
            f"generate double {t['older']} = -age",
            f"generate byte {t['incomplete']} = {t['sex']} == 2 | missing(age)",
            f"generate byte {t['nopid']} = missing(pid)",
            f"sort {house} {t['candidate']} {t['incomplete']} {t['sex']} {t['older']} "
            f"{t['nopid']} pid {order}",
            f"by {house} {t['candidate']}: generate byte {t['first']} = _n == 1 & "
            f"{t['candidate']}",
            f"replace {target} = {other} if {t['candidate']} & !{t['first']} & "
            f"{t['heads']} > 1",
            f"replace {target} = {head} if {t['first']}",
            f"sort {order}",
        ])

    def mapping(self, target: str, source: str, rows: list[dict], guard: str,
                directed: Iterable[int] = ()) -> None:
        """The replace lines of a recode, a crosswalk or an interval table.

        CHANGED (2026-10-27, the card agent marks): ``directed`` holds the
        indexes of the rows that the person directed. Their target skips the
        check against the contract value. _literal still writes it in its
        Stata form, so a value that Stata cannot store still stops."""
        from jsonschema import Draft7Validator
        value = json.loads((schema_catalog.ROOT / "contract schema" / f"contract_{self.variable}.json").read_text())["$defs"]["value"]
        skipped = frozenset(directed)
        seen: dict[tuple[str, str], Any] = {}
        for index, row in enumerate(rows):
            if index not in skipped:
                Draft7Validator(value).validate(row["target"])
            codes = row["source_codes"]
            if not codes:
                raise UnsupportedConstruction("Empty crosswalk/recode source codes")
            for code in codes:
                self.validate_literal(source, code)
                key = _stata_code_key(code)
                if key in seen:
                    raise UnsupportedConstruction(
                        "Overlapping crosswalk/recode source codes under Stata equality: "
                        f"{seen[key]!r} and {code!r}")
                seen[key] = code
            condition = self.test({"source_id": source}, "in", codes)
            self.lines.append(f"replace {target} = {_literal(row['target'])} if ({guard}) & ({condition}) == 1")

    @staticmethod
    def interval_rows(construction: Mapping[str, Any]) -> list[dict]:
        """The code map rows of a band imputation: one row for each band
        code, with the number of the band.

        CHANGED (2026-10-28, readable code): the loop moved here from
        compile, so the plain form (_Plain.imputation) reads the same rows.
        The rows do not change."""
        rows = []
        for interval in construction["intervals"]:
            lower, upper = interval["lower"], interval["upper"]
            if lower is None:
                if construction["open_lower_rule"] != "zero_if_documented_nonnegative":
                    raise UnsupportedConstruction("Unsupported open lower interval")
                lower = 0
            value = lower if upper is None else (lower + upper) / 2
            if construction["closed_band_rule"] == "lower_integer_median":
                value = math.floor(value)
            rows.append({"source_codes": [interval["source_code"]], "target": value})
        return rows

    def compile(self) -> list[str]:
        p = self.proposal
        self.validate_dependencies()
        self.validate_sources()
        self.validate_question_bindings()
        if p["status"] == "unresolved":
            if self.target_exists:
                raise UnsupportedConstruction(
                    "Unresolved proposal cannot replace an existing target safely: " + self.variable)
            missing = '""' if self.kind == "string" else "."
            # CHANGED (2026-10-28, readable export): the comment reads like
            # the comment of a GLD harmonizer. It read "Unresolved: no
            # construction approved; retain a missing placeholder." Owner,
            # 2026-10-28: "Avoid ai sounding comments or prose."
            return [UNRESOLVED_COMMENT,
                    f"generate {'strL' if self.kind == 'string' else 'double'} {self.variable} = {missing}"]
        scope = self.temp("scope", "byte", self.condition(p["scope"]["applies_if"]))
        target = self.temp("result", "strL" if self.kind == "string" else "double", '""' if self.kind == "string" else ".")
        guard = f"{scope} == 1"
        c = p["construction"]
        strategy = c["strategy"]
        if c.get("operation") is not None:
            # CHANGED (2026-10-01, B2 new constructions): an operation of the
            # closed set has its own Stata form, and the strategy chain does
            # not run (a pad_two_digit construction has no mapping). The
            # household fill, the preservation and the rename still run.
            try:
                from . import constructions  # noqa: PLC0415
            except ImportError:
                import constructions  # noqa: PLC0415
            try:
                self.lines.extend(constructions.stata_lines(self, c, target, guard))
            except constructions.OperationError as error:
                raise UnsupportedConstruction(str(error)) from None
        elif strategy in {"direct_copy", "verified_gld_variable_retained"}:
            if strategy == "verified_gld_variable_retained" and not self.target_exists:
                raise UnsupportedConstruction(
                    "Verified retained target is absent from the approved assembly: " + self.variable)
            self.copy(target, c["source_id"], c.get("conversion", "identity"), guard)
        elif strategy == "fixed_value_or_metadata":
            self.lines.append(f"replace {target} = {_literal(c['value'])} if {guard}")
        elif strategy == "recode_or_standardize":
            if c["unmapped"] == "preserve_nonmissing_source":
                self.copy(target, c["source_id"], "lossless_string" if self.kind == "string" else "identity", guard)
            # CHANGED (2026-10-27, the card agent marks): the rows that the
            # person directed skip the value check of the contract.
            parts = schema_catalog.person_parts(p)
            self.mapping(target, c["source_id"], c["mapping"], guard,
                         directed=[index for index in range(len(c["mapping"]))
                                   if schema_catalog.directed(
                                       parts, f"/construction/mapping/{index}")])
        elif strategy == "classification_crosswalk":
            rows = self.crosswalks.get(c["crosswalk_reference"])
            if not rows:
                raise UnsupportedConstruction("Crosswalk reference needs validated mapping rows: " + c["crosswalk_reference"])
            self.mapping(target, c["source_id"], rows, guard)
        elif strategy == "calculation_or_derivation":
            expression, known, result_kind = self.expression(c["expression"])
            if result_kind != self.kind:
                raise UnsupportedConstruction(
                    f"Expression result is {result_kind}, but target {self.variable} is {self.kind}")
            self.lines.append(f"replace {target} = {expression} if ({guard}) & ({known})")
        elif strategy == "imputation":
            if c["method"] == "donor_mean":
                raise UnsupportedConstruction("Donor-mean imputation needs the approved donor execution plan")
            self.mapping(target, c["band_source_id"], self.interval_rows(c), guard)
        elif strategy == "multi_question_construction":
            previous: list[str] = []
            for route in c["routes"]:
                condition = self.temp("route", "byte", self.condition(route["when"]))
                if "value" in route["assign"]:
                    value, known = _literal(route["assign"]["value"]), "1"
                elif "source_id" in route["assign"]:
                    # CHANGED (2026-10-05, the number routes): the value of a
                    # named number column. A blank value or a declared
                    # missing code leaves the result blank, and the reached
                    # test below still stops the later routes.
                    value = _name(route["assign"]["source_id"])
                    if self.source_kind(value) != "numeric" or self.kind != "numeric":
                        raise UnsupportedConstruction(
                            f"Route column {value} must be a number column for "
                            f"the number {self.variable}")
                    known = self.known(value)
                else:
                    value, known, result_kind = self.expression(route["assign"]["expression"])
                    if result_kind != self.kind:
                        raise UnsupportedConstruction(
                            f"Expression result is {result_kind}, but target {self.variable} is {self.kind}")
                # An unknown earlier route must not fall through to outside-LF.
                reached = " & ".join(
                    f"({r} == 0 | {r} == -1)" for r in previous
                ) or "1"
                self.lines.append(f"replace {target} = {value} if ({guard}) & ({reached}) & {condition} == 1 & ({known})")
                previous.append(condition)
        else:
            raise UnsupportedConstruction("Unsupported construction strategy: " + strategy)
        fill = c.get("household_fill")
        if fill is not None:
            if strategy not in {"direct_copy", "recode_or_standardize"}:
                raise UnsupportedConstruction(
                    "A household fill needs a copy or a recode: " + self.variable)
            self.household_fill(target, fill["key_source_ids"], guard)
        # CHANGED (2026-10-02, build D head rule): the head rule runs after
        # the construction and the fill, as in the executor.
        if self.variable == "relationharm":
            self.household_head(target, guard)

        preservation = {entry["source_id"]: _name(entry["name"]) for entry in p["preserve_and_compare"]["preserved_names"]}
        if len(set(preservation.values())) != len(preservation):
            raise UnsupportedConstruction("Preserved source names must be unique")
        for source, alias in preservation.items():
            if alias == self.variable or alias in self.sources:
                raise UnsupportedConstruction("Preservation name collides with a target or source")
            self.lines.append(f"clonevar {alias} = {_name(source)}")
        self_same = strategy == "verified_gld_variable_retained" and c["source_id"] == self.variable
        if self.target_exists:
            if self_same:
                self.lines.append(f"replace {self.variable} = {target}")
            elif self.variable in preservation:
                self.lines.extend([f"drop {self.variable}", f"rename {target} {self.variable}"])
            else:
                raise UnsupportedConstruction("Existing target needs verified retention or explicit preservation: " + self.variable)
        else:
            self.lines.append(f"confirm new variable {self.variable}")
            self.lines.append(f"rename {target} {self.variable}")
        return self.lines


# ---------------------------------------------------------------------------
# the readable Stata form of the labor-status routes
# ---------------------------------------------------------------------------
#
# CHANGED (2026-09-29, card): the owner asked for "the exact do file code"
# in a readable form. When every labor-status route can be decided, the
# block has one comment for the universe, one gen for lstatus, and for each
# route a comment with its label and one replace command. The block gives
# the executor's result under the blank reading of the data logic. A
# proposal with an undecided part keeps the four-state form of _Compiler.
# The limits below were measured on Stata 19.0 MP (2026-09-29 and
# 2026-09-30).

# A construction line has at most 80 columns. The template indent is one tab
# of 8 columns, so a line fits 88 columns.
_READABLE_WIDTH = 80
# One inlist() takes 249 numbers in Stata, and 250 fail. The chunk stays
# inside the documented limit of 254.
_INLIST_NUMBERS = 200
# One inlist() takes 9 strings in Stata, and 10 fail.
_INLIST_STRINGS = 9
# One expression takes 300 distinct numbers, and 301 fail with "too many
# numeric literals".
_CONDITION_NUMBERS = 250
# One expression takes 512 distinct strings, and 513 fail with "too many
# string literals".
_CONDITION_STRINGS = 500
# An expression of about 1,200 tokens fails with "expression too long".
_CONDITION_TOKENS = 1000
# A skip chain can double the text at each step. A text of 1,000 tokens of
# at most 77 columns each stays below this limit.
_TEXT_LIMIT = 100_000
# The GLD words of a route value, for a route without a usable label.
_ROUTE_WORDS = {1: "employed", 2: "unemployed", 3: "outside the labor force"}
# A label goes into a Stata comment line. These characters cannot open a
# comment, a string, a macro or a line continuation.
_SAFE_LABEL = re.compile(r"[A-Za-z0-9 ,.;:()<>=+%'-]{1,40}\Z")
# The tokens of an if condition, for the Stata limits above: string
# literals, locals, names, numbers, operators and the missing value.
_STATA_TOKEN = re.compile(r'"[^"]*"|`[^\']*\'|[A-Za-z_][A-Za-z0-9_]*'
                          r'|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|==|!=|<=|>=|[<>&|!=]|\.')
# An expression is (text, kind, members). The kind is "atom", "and", "or",
# "true" or "false".
_TRUE = ("1", "true", ())
_FALSE = ("0", "false", ())


class _NotReadable(Exception):
    """The proposal keeps the four-state form of _Compiler."""


def _join(parts: Iterable[tuple], op: str) -> tuple:
    """Join tests with & or |.

    A part of the same kind is flattened. A repeated test is kept once
    (a & a is a), so the result stays exact. A true part in & and a false
    part in | are dropped. An or inside & (and an and inside |) gets
    parentheses.
    """
    neutral = "true" if op == "&" else "false"
    kind = "and" if op == "&" else "or"
    members: list[tuple] = []
    seen: set[str] = set()
    for part in parts:
        for member in (part[2] if part[1] == kind else (part,)):
            if member[1] == neutral or member[0] in seen:
                continue
            seen.add(member[0])
            members.append(member)
    if not members:
        return _TRUE if op == "&" else _FALSE
    if len(members) == 1:
        return members[0]
    text = f" {op} ".join(f"({text})" if held in ("and", "or") else text
                          for text, held, _ in members)
    if len(text) > _TEXT_LIMIT:
        raise _NotReadable("text too long")
    return text, kind, tuple(members)


def _negate(expression: tuple) -> tuple:
    if len(expression[0]) > _TEXT_LIMIT:
        raise _NotReadable("text too long")
    return f"!({expression[0]})", "atom", ()


# Added (2026-11-14, plain do-file): the positive form of "not a test" for
# the do-file, as a harmonizer writes it: "q_work != 1" in place of
# "!(q_work == 1)". Each step is an exact Stata negation, also on a missing
# value. A test of another shape keeps the form of _negate.
_COMPARE = re.compile(r'([A-Za-z_][A-Za-z0-9_]*) (==|!=|>=|<=|>|<) '
                      r'(-?[0-9][0-9.e+-]*|"[^"`$]*"|\.[a-z]?|int\([A-Za-z_][A-Za-z0-9_]*\))')
_OPPOSITE = {"==": "!=", "!=": "==", ">=": "<", "<": ">=", "<=": ">", ">": "<="}


def _one_call(text: str) -> bool:
    """True when ``text`` is one function call, such as inlist(x, 1, 2)."""
    match = re.match(r"[a-z][a-z0-9]*\(", text)
    if not match:
        return False
    depth, quoted = 0, False
    for index in range(match.end() - 1, len(text)):
        char = text[index]
        if char == '"':
            quoted = not quoted
        elif not quoted and char == "(":
            depth += 1
        elif not quoted and char == ")":
            depth -= 1
            if depth == 0:
                return index == len(text) - 1
    return False


def _whole(value: Any) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) and float(value).is_integer())


def _long_list(compiler: "_Compiler", name: str, values: list,
               negate: bool) -> tuple:
    """The do-file test of a number list past the Stata limit (added
    2026-11-14, plain do-file). Whole numbers in runs give inrange() terms
    and the test "name == int(name)", which keeps a code such as 2.5
    outside. Else the helper _universe takes the list, in commands of 200
    numbers, before the lines of the block."""
    if all(_whole(value) for value in values):
        numbers = sorted({int(value) for value in values})
        runs, start = [], 0
        while start < len(numbers):
            end = start
            while end + 1 < len(numbers) and numbers[end + 1] == numbers[end] + 1:
                end += 1
            runs.append((numbers[start], numbers[end]))
            start = end + 1
        if sum(1 if low == high else 2 for low, high in runs) <= _CONDITION_NUMBERS:
            try:
                if negate:
                    terms = [(f"{name} != {low}" if low == high else
                              f"!inrange({name}, {low}, {high})", "atom", ())
                             for low, high in runs]
                    return _join([_join(terms, "&"),
                                  (f"{name} != int({name})", "atom", ())], "|")
                terms = [(f"{name} == {low}" if low == high else
                          f"inrange({name}, {low}, {high})", "atom", ())
                         for low, high in runs]
                return _join([_join(terms, "|"),
                              (f"{name} == int({name})", "atom", ())], "&")
            except _NotReadable:
                pass
    key = (name, tuple(values))
    helper = compiler.do_file_lists.get(key)
    if helper is None:
        helper = _free_helper("_universe", _taken_names(compiler))
        compiler.do_file_lists[key] = helper
        compiler.do_file_helpers.append(helper)
        compiler.do_file_pre.append(f"gen byte {helper} = 0")
        for start in range(0, len(values), _INLIST_NUMBERS):
            chunk = ", ".join(_literal(value)
                              for value in values[start:start + _INLIST_NUMBERS])
            compiler.do_file_pre += _wrap(f"replace {helper} = 1 if inlist({name}, {chunk})")
    return f"{helper} {'!=' if negate else '=='} 1", "atom", ()


def _number_runs(numbers: list[int]) -> str:
    """The numbers of a recode rule: a run of three or more as "a/b"."""
    parts, start = [], 0
    while start < len(numbers):
        end = start
        while end + 1 < len(numbers) and numbers[end + 1] == numbers[end] + 1:
            end += 1
        if end - start >= 2:
            parts.append(f"{numbers[start]}/{numbers[end]}")
        else:
            parts += [str(number) for number in numbers[start:end + 1]]
        start = end + 1
    return " ".join(parts)


def _continued(head: str, words: list[str]) -> list[str]:
    """One command of ``head`` and ``words``, continued with "///" at 80
    columns. A continued line has an indent of 4 spaces."""
    lines, line = [], head
    for word in words:
        if len(line) + 1 + len(word) + len(" ///") > _READABLE_WIDTH:
            lines.append(line + " ///")
            line = "    " + word
        else:
            line += " " + word
    return [*lines, line]


def _positive_not(expression: tuple) -> tuple:
    """The test that ``expression`` is false, in the positive form."""
    text, kind, members = expression
    if kind == "true":
        return _FALSE
    if kind == "false":
        return _TRUE
    if kind in ("and", "or"):
        return _join([_positive_not(member) for member in members],
                     "|" if kind == "and" else "&")
    compare = _COMPARE.fullmatch(text)
    if compare:
        name, sign, value = compare.groups()
        return f"{name} {_OPPOSITE[sign]} {value}", "atom", ()
    if text.startswith("!") and _one_call(text[1:]):
        return text[1:], "atom", ()
    if _one_call(text):
        return "!" + text, "atom", ()
    return _negate(expression)


def _blank_value(value: Any) -> bool:
    """True for a value that the executor reads as blank ("" and null too)."""
    return checker_layer.missing(value)


class _Readable:
    """The Stata test that one condition is true or false.

    The executor reading (build 1): a blank equals only a blank. A test for
    a listed value or a range is false on a blank. ne and not_in are true on
    a blank. A test on a skipped question is not applicable: it is neither
    true nor false. The walk takes the first true route. A decidable proposal
    has no unknown state, and every route assigns 1, 2 or 3. So
    "lstatus == ." is the same as "no earlier route is true".
    """

    def __init__(self, compiler: "_Compiler"):
        self.compiler = compiler
        self.stack: set[str] = set()
        self.memo: dict[tuple[str, bool], tuple] = {}

    # -- columns -------------------------------------------------------

    def kind(self, reference: dict) -> str:
        return self.compiler.input_kind(reference)

    def missing_codes(self, reference: dict) -> list:
        """The declared missing codes of a source. A blank code adds no test,
        because the executor reads a blank as blank already."""
        if "source_id" not in reference:
            return []
        source = self.compiler.sources.get(reference["source_id"], {})
        return self.distinct(source.get("missing_codes", []))

    @staticmethod
    def distinct(values: Iterable[Any], removed: Iterable[Any] = ()) -> list:
        """The values without blanks, without the removed values and with
        each Stata code key once."""
        drop = {_stata_code_key(value) for value in removed
                if not _blank_value(value)}
        kept, seen = [], set()
        for value in values:
            if _blank_value(value):
                continue
            key = _stata_code_key(value)
            if key in drop or key in seen:
                continue
            seen.add(key)
            kept.append(value)
        return kept

    def inlist(self, name: str, values: list, kind: str, negate: bool) -> tuple:
        """name is one of the values (negate: none of them). A long list is
        split into several inlist() within the Stata limits."""
        if not values:
            return _TRUE if negate else _FALSE
        if len(values) == 1:
            return (f"{name} {'!=' if negate else '=='} {_literal(values[0])}",
                    "atom", ())
        # CHANGED (2026-11-14, plain do-file): in the do-file form, a number
        # list past the Stata limit becomes inrange() terms or the helper
        # _universe. Before, the block kept the compiled form.
        if (self.compiler.do_file and kind != "string"
                and len(values) > _CONDITION_NUMBERS):
            return _long_list(self.compiler, name, values, negate)
        size = _INLIST_STRINGS if kind == "string" else _INLIST_NUMBERS
        parts = [(("!" if negate else "") + f"inlist({name}, "
                  + ", ".join(_literal(value) for value in values[start:start + size])
                  + ")", "atom", ())
                 for start in range(0, len(values), size)]
        return _join(parts, "&" if negate else "|")

    def blank(self, reference: dict, want: bool) -> tuple:
        """want: the input reads as blank. Not want: it holds a value.
        missing() is true for . and .a to .z, and for "" in a string."""
        name = self.compiler.input(reference)
        test = (f"missing({name})" if want else f"!missing({name})", "atom", ())
        codes = self.missing_codes(reference)
        if not codes:
            return test
        listed = self.inlist(name, codes, self.kind(reference), negate=not want)
        return _join([test, listed], "|" if want else "&")

    # -- conditions ----------------------------------------------------

    def truth(self, node: Any, want: bool, skip_rule: bool = False) -> tuple:
        """The Stata test that the node is true (want) or false (not want).

        ``skip_rule`` is true inside the applies_if rule of a question."""
        if not isinstance(node, dict):
            raise _NotReadable("not a condition")
        if node.get("always") is True:
            return _TRUE if want else _FALSE
        if "unresolved" in node:
            raise _NotReadable("unresolved")
        for key in ("all", "any"):
            if key in node:
                parts = [self.truth(child, want, skip_rule) for child in node[key]]
                return _join(parts, "&" if (key == "all") == want else "|")
        if "not" in node:
            return self.truth(node["not"], not want, skip_rule)
        if "input" in node:
            if "question_id" in node["input"]:
                return self.question(node, want, skip_rule)
            return self.value(node, want)
        return self.pair(node, want)

    def value(self, node: dict, want: bool) -> tuple:
        reference, operator, wanted = node["input"], node["operator"], node["value"]
        if operator in ("contains_any", "contains_all"):
            raise _NotReadable("contains")
        name = self.compiler.input(reference)
        if operator in ("eq", "ne", "in", "not_in"):
            listed = wanted if isinstance(wanted, list) else [wanted]
            # The executor reads "" and a text of spaces only as a blank, so
            # such a test value tests a blank, as null does.
            null = any(_blank_value(item) for item in listed)
            values = self.distinct(listed, self.missing_codes(reference))
            kind = self.kind(reference) if values else "numeric"
            if want == (operator in ("eq", "in")):
                parts = [self.inlist(name, values, kind, False)]
                if null:
                    parts.append(self.blank(reference, True))
                return _join(parts, "|")
            parts = [self.inlist(name, values, kind, True)]
            if null:
                parts.append(self.blank(reference, False))
            return _join(parts, "&")
        sign = {"lt": "<", "le": "<=", "gt": ">", "ge": ">="}[operator]
        flip = {"lt": ">=", "le": ">", "gt": "<=", "ge": "<"}[operator]
        literal = _literal(wanted)
        # Stata reads a missing value as larger than every number. The guard
        # makes a range false on a blank, as in the executor.
        if want:
            return _join([self.blank(reference, False),
                          (f"{name} {sign} {literal}", "atom", ())], "&")
        return _join([self.blank(reference, True),
                      (f"{name} {flip} {literal}", "atom", ())], "|")

    def pair(self, node: dict, want: bool) -> tuple:
        left, right, operator = node["left"], node["right"], node["operator"]
        if "question_id" in left or "question_id" in right:
            raise _NotReadable("question pair")
        names = self.compiler.input(left), self.compiler.input(right)
        known = _join([self.blank(left, False), self.blank(right, False)], "&")
        if operator in ("eq", "ne"):
            # A blank equals only a blank.
            same = _join([known, (f"{names[0]} == {names[1]}", "atom", ())], "&")
            both = _join([self.blank(left, True), self.blank(right, True)], "&")
            equal = _join([same, both], "|")
            return equal if want == (operator == "eq") else _negate(equal)
        # The executor reads a range between two text columns as unknown.
        if self.kind(left) != "numeric" or self.kind(right) != "numeric":
            raise _NotReadable("ordered text pair")
        sign = {"lt": "<", "le": "<=", "gt": ">", "ge": ">="}[operator]
        test = _join([known, (f"{names[0]} {sign} {names[1]}", "atom", ())], "&")
        return test if want else _negate(test)

    def asked(self, qid: str, want: bool) -> tuple:
        """The Stata test that the question was asked (want) or skipped."""
        key = (qid, want)
        if key in self.memo:
            return self.memo[key]
        if qid in self.stack:
            raise _NotReadable("cycle")
        self.stack.add(qid)
        try:
            rule = checker_layer.usable_applies_if(
                self.compiler.questions[qid], list(self.compiler.bindings.values()))
            result = self.truth(rule, want, skip_rule=True)
        finally:
            self.stack.remove(qid)
        self.memo[key] = result
        return result

    def question(self, node: dict, want: bool, skip_rule: bool) -> tuple:
        qid = node["input"]["question_id"]
        operator, wanted = node["operator"], node["value"]
        binding = self.compiler.bindings.get(qid)
        question = self.compiler.questions.get(qid)
        if binding is None or binding["status"] != "matched" or question is None:
            raise _NotReadable("unknown input")
        if (question["response_type"] != "single_choice"
                or len(binding["source_ids"]) != 1
                or operator not in ("eq", "ne", "in", "not_in")):
            raise _NotReadable("question form")
        source = binding["source_ids"][0]
        reference = {"source_id": source}
        listed = wanted if isinstance(wanted, list) else [wanted]
        null = any(_blank_value(code) for code in listed)
        codes = [code for code in listed if not _blank_value(code)]
        negative = operator in ("ne", "not_in")
        code_map = binding["code_map"]
        if not code_map:
            # The executor then reads the raw column. Only a blank test has
            # the same meaning in Stata.
            if codes:
                raise _NotReadable("no stored-code map")
            test_true = self.blank(reference, not negative)
            test_false = self.blank(reference, negative)
        else:
            if any(_blank_value(link["question_code"]) for link in code_map):
                raise _NotReadable("blank question code")
            # A declared missing code, a blank stored code and a stored code
            # outside the map read as a blank answer in the executor.
            missing = self.missing_codes(reference)
            stored = [code for link in code_map for code in link["stored_codes"]]
            # The executor compares the answer with checker_layer.equal, so a
            # boolean test value equals only a boolean question code.
            chosen = [code for link in code_map
                      if any(checker_layer.equal(link["question_code"], code)
                             for code in codes)
                      for code in link["stored_codes"]]
            every = self.distinct(stored, missing)
            picked = self.distinct(chosen, missing)
            if null and codes:
                # A listed answer or a blank answer: not one of the other codes.
                values, holds = self.distinct(every, picked), False
            elif null:
                values, holds = every, False
            else:
                values, holds = picked, True
            if negative:
                holds = not holds
            kind = self.kind(reference) if values else "numeric"
            test_true = self.inlist(source, values, kind, negate=not holds)
            test_false = self.inlist(source, values, kind, negate=holds)
        asked_true = self.asked(qid, True)
        if not skip_rule:
            # A test on a skipped question is neither true nor false.
            return _join([asked_true, test_true if want else test_false], "&")
        # Inside a skip rule, a skipped question takes the absent answer.
        absent = checker_layer.absent_answer(node)
        asked_false = self.asked(qid, False)
        if want:
            return (_join([asked_false, test_true], "|") if absent
                    else _join([asked_true, test_true], "&"))
        return (_join([asked_true, test_false], "&") if absent
                else _join([asked_false, test_false], "|"))


def _words_of(text: str) -> list[tuple[str, int]]:
    """The words of one logical line, split at the spaces outside string
    literals, each with the parenthesis depth at its start."""
    words: list[tuple[str, int]] = []
    current, quoted, depth, start_depth = "", False, 0, 0
    for character in text:
        if character == '"':
            quoted = not quoted
        if character == " " and not quoted:
            if current:
                words.append((current, start_depth))
            current, start_depth = "", depth
            continue
        if not quoted:
            depth += {"(": 1, ")": -1}.get(character, 0)
        current += character
    if current:
        words.append((current, start_depth))
    return words


def _wrap(text: str, width: int = _READABLE_WIDTH) -> list[str]:
    """Break one logical line with /// so that each line fits the width.

    A line takes the most words that fit in the width less " ///". The
    break goes at the lowest parenthesis depth, then before & or |, then
    at the latest place. A line never ends with & or |. A continuation line
    starts with 4 spaces. A word too long for one line raises _NotReadable.

    CHANGED (2026-10-28, readable export): the rest of the line stays one
    line when it fits the width. Before, the loop used the limit of a
    broken line (the width less " ///") also for the last part, so a line
    of 77 to 80 columns broke in two. Owner, 2026-10-28: "we would convert
    those codes into like a readable format".
    """
    limit = width - len(" ///")
    words = _words_of(text)
    lines: list[str] = []
    first = 0
    while first < len(words):
        prefix = "    " if lines else ""
        rest = prefix + " ".join(word for word, _ in words[first:])
        if len(rest) <= width:
            lines.append(rest)
            break
        end, length = first, len(prefix)
        while end < len(words):
            extra = len(words[end][0]) + (1 if end > first else 0)
            if length + extra > limit and end > first:
                break
            length += extra
            end += 1
        if end == len(words) and length <= width:
            lines.append(prefix + " ".join(word for word, _ in words[first:end]))
            break
        if end == first + 1 and length > limit:
            raise _NotReadable("long word")
        places = [index for index in range(first + 1, end + 1)
                  if words[index - 1][0] not in ("&", "|")]
        cut = min(places, key=lambda index: (words[index][1],
                                             words[index][0] not in ("&", "|"),
                                             -index),
                  default=end)
        lines.append(prefix + " ".join(word for word, _ in words[first:cut]))
        first = cut
    return [line + " ///" for line in lines[:-1]] + lines[-1:]


def _route_label(route: Mapping[str, Any]) -> str:
    """The route label for the Stata comment, or the GLD words of its value."""
    label = route.get("label")
    if isinstance(label, str) and _SAFE_LABEL.fullmatch(label.strip()):
        return label.strip()
    return _ROUTE_WORDS[route["assign"]["value"]]


def _route_comment(number: int, label: str, compiler: "_Compiler") -> str:
    """The comment line of one route, for example "* Route 1: Employed".

    Added (2026-10-28, readable export). The label gets a capital first
    letter and no final period (_capital), unless its first word is a
    column or GLD name. Owner, 2026-10-28: "Avoid ai sounding comments or
    prose." """
    names = {*compiler.sources, *compiler.available_columns, *compiler.template_order}
    return f"* Route {number}: {_capital(label, names)}"


def _check_limits(condition: str) -> None:
    """Refuse an if condition beyond the Stata limits."""
    tokens = _STATA_TOKEN.findall(condition)
    if len(tokens) > _CONDITION_TOKENS:
        raise _NotReadable("too many tokens")
    if len({token for token in tokens if token[0].isdigit()}) > _CONDITION_NUMBERS:
        raise _NotReadable("too many numbers")
    if len({token for token in tokens if token.startswith('"')}) > _CONDITION_STRINGS:
        raise _NotReadable("too many strings")


def _readable_lines(compiler: "_Compiler") -> list[str] | None:
    """The construction lines in the readable form, or None.

    None keeps the four-state form. That applies to a variable other than
    lstatus, an unresolved proposal, a strategy other than the routes, an
    lstatus column in the assembly, an unresolved part, a question without
    a matched binding, a range between two text columns, a question with an
    empty code map that is tested for a listed answer, a blank question
    code, a condition beyond the Stata limits and a word too long for one
    line.
    """
    proposal = compiler.proposal
    construction = proposal.get("construction") or {}
    # CHANGED (2026-10-04, routes for every category variable): the routes
    # of another category variable get their own readable form
    # (_category_route_lines). The lstatus form does not change.
    if (compiler.variable in _CATEGORY_READABLE
            and proposal.get("status") != "unresolved"
            and construction.get("strategy") == "multi_question_construction"
            and construction.get("operation") is None
            and not compiler.target_exists):
        return _category_route_lines(compiler)
    # CHANGED (2026-10-05, the number routes): the routes of a number route
    # variable get their own readable form (_number_route_lines).
    if (compiler.variable in _NUMBER_READABLE
            and proposal.get("status") != "unresolved"
            and construction.get("strategy") == "multi_question_construction"
            and construction.get("operation") is None
            and not compiler.target_exists):
        return _number_route_lines(compiler)
    if (compiler.variable != "lstatus" or proposal.get("status") == "unresolved"
            or construction.get("strategy") != "multi_question_construction"
            or compiler.target_exists):
        return None
    try:
        readable = _Readable(compiler)
        scope = readable.truth(proposal["scope"]["applies_if"], True)
        if compiler.do_file:
            return _do_file_routes(compiler, readable, scope)
        # CHANGED (2026-10-28, readable export): the line "* Universe:
        # <test>" is gone, because each replace line holds the universe
        # test. Owner, 2026-10-28: "Avoid ai sounding comments or prose."
        lines = [f"confirm new variable {compiler.variable}",
                 f"gen byte {compiler.variable} = ."]
        for number, route in enumerate(construction["routes"], start=1):
            value = route["assign"].get("value")
            if isinstance(value, bool) or value not in _ROUTE_WORDS:
                raise _NotReadable("route value")
            condition = readable.truth(route["when"], True)
            test = _join([(f"{compiler.variable} == .", "atom", ()), scope,
                          condition], "&")
            _check_limits(test[0])
            text = f"replace {compiler.variable} = {_literal(value)} if {test[0]}"
            lines += [_route_comment(number, _route_label(route), compiler),
                      *_wrap(text)]
        for entry in proposal["preserve_and_compare"]["preserved_names"]:
            lines.append(f"clonevar {_name(entry['name'])} = "
                         f"{_name(entry['source_id'])}")
        return lines
    except (_NotReadable, UnsupportedConstruction):
        return None


def _do_file_routes(compiler: "_Compiler", readable: "_Readable",
                    scope: tuple) -> list[str]:
    """The lstatus routes in the do-file form (added 2026-11-14, plain
    do-file). It is the form of the GLD files of BGD 2013 and LBR 2010: one
    line for each route, "missing(lstatus)" on a later route so that the
    first true route wins, and the universe in one line at the end. A route
    that is not decided gives no value, and no later route can give one. So
    one comment takes the place of the rest of the routes."""
    variable = compiler.variable
    construction = compiler.proposal["construction"]
    lines = [f"gen byte {variable} = ."]
    for number, route in enumerate(construction["routes"], start=1):
        value = route["assign"].get("value")
        if isinstance(value, bool) or value not in _ROUTE_WORDS:
            raise _NotReadable("route value")
        comment = "* " + _route_comment(number, _route_label(route), compiler) \
            .split(": ", 1)[1]
        when = route["when"]
        if isinstance(when, Mapping) and "unresolved" in when:
            words = f"{comment}: the route is not decided, so it gives no code"
            lines.append(words if len(words) <= _READABLE_WIDTH else
                         "* The next route is not decided, so it gives no code")
            break
        condition = readable.truth(when, True)
        if number > 1:
            condition = _join([(f"missing({variable})", "atom", ()), condition], "&")
        _check_limits(condition[0])
        head = f"replace {variable} = {_literal(value)}"
        lines += [comment, *_wrap(head if condition[1] == "true"
                                  else f"{head} if {condition[0]}")]
    if scope[1] == "false":
        lines.append(f"replace {variable} = .")
    elif scope[1] != "true":
        outside = _positive_not(scope)
        _check_limits(outside[0])
        lines += _wrap(f"replace {variable} = . if {outside[0]}")
    for entry in compiler.proposal["preserve_and_compare"]["preserved_names"]:
        lines.append(f"clonevar {_name(entry['name'])} = {_name(entry['source_id'])}")
    return lines


# CHANGED (2026-10-04, routes for every category variable): the category
# variables whose routes get the readable form. relationharm keeps the
# compiled form, because its block ends with the head rule
# (_Compiler.household_head), which the readable form does not hold.
# CHANGED (2026-10-28, readable code): relationharm stays out of this set,
# but _Plain.head_routes now gives its routes the category route form and
# puts the head rule at the end of the block. Owner, 2026-10-26: "why we
# cannot automatically create readable version of the code".
# CHANGED (2026-10-05, the number routes): ROUTE_VARIABLES holds the number
# route variables too. They have no codes, so they get _number_route_lines.
_NUMBER_READABLE = frozenset(schema_catalog.NUMBER_ROUTE_VARIABLES)
_CATEGORY_READABLE = (frozenset(schema_catalog.ROUTE_VARIABLES) - {"relationharm"}
                      - _NUMBER_READABLE)
# A byte holds -127 to 100 in Stata. Every category code of the contracts
# is between 0 and 99.
_BYTE_LOW, _BYTE_HIGH = -127, 100


def _category_label(route: Mapping[str, Any], variable: str) -> str:
    """The comment words of one route: its label, else the contract label
    of its code, else "code N". Only a text of _SAFE_LABEL goes into a
    Stata comment."""
    for text in (route.get("label"), _contract_label(variable, route["assign"].get("value"))):
        if isinstance(text, str) and _SAFE_LABEL.fullmatch(text.strip()):
            return text.strip()
    return f"code {_literal(route['assign'].get('value'))}"


def _contract_label(variable: str, value: Any) -> str | None:
    contract = json.loads((schema_catalog.ROOT / "contract schema"
                           / f"contract_{variable}.json").read_text())
    for item in (contract.get("x-gld") or {}).get("value_labels") or []:
        if isinstance(item, Mapping) and not isinstance(value, bool) \
                and item.get("value") == value:
            return item.get("label")
    return None


def _category_route_lines(compiler: "_Compiler") -> list[str] | None:
    """The readable route lines of a category variable, or None.

    Added (2026-10-04, routes for every category variable). The mockup that
    the owner approved ("ok that looks good") shows one gen line, one
    replace line for each route and one replace line that clears the people
    outside the universe. Each route line keeps "<variable> == ." (or "")
    so the first true route wins, as in the executor. The comment of each
    route names its label. None keeps the compiled form: an undecidable
    part, a value outside the contract codes, a numeric code outside a byte,
    a condition beyond the Stata limits and a word too long for one line,
    as for lstatus."""
    proposal = compiler.proposal
    construction = proposal["construction"]
    variable = compiler.variable
    string = compiler.kind == "string"
    empty = '""' if string else "."
    codes = json.loads((schema_catalog.ROOT / "contract schema"
                        / f"contract_{variable}.json").read_text())["$defs"]["value"].get("enum")
    try:
        readable = _Readable(compiler)
        scope = readable.truth(proposal["scope"]["applies_if"], True)
        lines = [f"confirm new variable {variable}",
                 f"gen {'strL' if string else 'byte'} {variable} = {empty}"]
        for number, route in enumerate(construction["routes"], start=1):
            value = route["assign"].get("value")
            if isinstance(value, bool) or not isinstance(codes, list) \
                    or not any(value == code and not isinstance(code, bool)
                               for code in codes):
                raise _NotReadable("route value")
            if string != isinstance(value, str):
                raise _NotReadable("route value kind")
            if not string and not (isinstance(value, int)
                                   and _BYTE_LOW <= value <= _BYTE_HIGH):
                raise _NotReadable("byte")
            condition = readable.truth(route["when"], True)
            test = _join([(f"{variable} == {empty}", "atom", ()), condition], "&")
            _check_limits(test[0])
            text = f"replace {variable} = {_literal(value)} if {test[0]}"
            lines += [_route_comment(number, _category_label(route, variable),
                                     compiler), *_wrap(text)]
        if scope[1] != "true":
            outside = _negate(scope)
            _check_limits(outside[0])
            lines += _wrap(f"replace {variable} = {empty} if {outside[0]}")
        for entry in proposal["preserve_and_compare"]["preserved_names"]:
            lines.append(f"clonevar {_name(entry['name'])} = "
                         f"{_name(entry['source_id'])}")
        return lines
    except (_NotReadable, UnsupportedConstruction):
        return None


def _number_route_lines(compiler: "_Compiler") -> list[str] | None:
    """The readable route lines of a number route variable, or None.

    Added (2026-10-05, the number routes). Owner, 2026-10-05: "we should
    dadd that fo rall variables taht allow multi_question_construction". The
    form of _category_route_lines: one gen line, one replace line for each
    route and one replace line that clears the people outside the universe.
    A route gives a fixed number or the value of a named number column. A
    route with a column leaves the result blank when the column is blank or
    holds a declared missing code, so "<variable> == ." alone cannot stop the
    later routes. Each later route therefore also tests that no earlier
    route with a column is true, so the first true route wins, as in the
    executor. None keeps the compiled form: an undecidable part, a text
    column, a condition beyond the Stata limits and a word too long for one
    line."""
    proposal = compiler.proposal
    construction = proposal["construction"]
    variable = compiler.variable
    try:
        readable = _Readable(compiler)
        scope = readable.truth(proposal["scope"]["applies_if"], True)
        lines = [f"confirm new variable {variable}", f"gen double {variable} = ."]
        stops: list[tuple] = []
        for number, route in enumerate(construction["routes"], start=1):
            assign = route["assign"]
            condition = readable.truth(route["when"], True)
            parts = [(f"{variable} == .", "atom", ()),
                     *(_negate(item) for item in stops), condition]
            column = assign.get("source_id")
            if column is not None:
                column = _name(column)
                if compiler.source_kind(column) != "numeric":
                    raise _NotReadable("route column kind")
                parts.append(readable.blank({"source_id": column}, False))
                # CHANGED (2026-10-28, readable export): the words of a
                # route with no label start with a capital letter: "Value
                # of <column>", "No value" and "Value <number>". They were
                # "the value of <column>", "a blank" and "value <number>".
                # Owner, 2026-10-28: "Avoid ai sounding comments or prose."
                value, words = column, f"Value of {column}"
                stops.append(condition)
            elif assign.get("value") is None:
                # CHANGED (2026-10-07, the later list, item g): a route that
                # gives a blank (the open top band of firmsize_u). The result
                # stays ".", so the later routes also test that this route
                # is false, as after a route column.
                value, words = ".", "No value"
                stops.append(condition)
            else:
                fixed = assign["value"]
                if isinstance(fixed, bool) or not isinstance(fixed, (int, float)):
                    raise _NotReadable("route value")
                value = _literal(fixed)
                words = f"Value {value}"
            test = _join(parts, "&")
            _check_limits(test[0])
            label = route.get("label")
            if not (isinstance(label, str) and _SAFE_LABEL.fullmatch(label.strip())):
                label = words
            lines += [_route_comment(number, label, compiler),
                      *_wrap(f"replace {variable} = {value} if {test[0]}")]
        if scope[1] != "true":
            outside = _negate(scope)
            _check_limits(outside[0])
            lines += _wrap(f"replace {variable} = . if {outside[0]}")
        for entry in proposal["preserve_and_compare"]["preserved_names"]:
            lines.append(f"clonevar {_name(entry['name'])} = "
                         f"{_name(entry['source_id'])}")
        return lines
    except (_NotReadable, UnsupportedConstruction):
        return None


# CHANGED (2026-09-30, GEO section run): the GEO variables get a readable
# form too. B7 asks that the key [c] shows the Stata code in a readable form.
# CHANGED (2026-09-30, household fill): the owner deferred subnatidsurvey,
# so GEO has subnatid1 and urban. The fixed-value branch of
# _section_readable_lines stays for a later section.
_SECTION_READABLE = frozenset({"subnatid1", "urban"})


# CHANGED (2026-09-30, household fill): the helper columns of the readable
# household fill. A block with an assembled column of one of these names
# keeps the compiled form, which uses tempvars.
# CHANGED (2026-10-28, readable code): the GEO writer still refuses such a
# block, but _Plain then writes it with a numbered helper, for example
# _hh_row2, so the block gets the plain form.
_HOUSEHOLD_HELPERS = ("_hh_row", "_hh_first", "_hh_values")


def _household_fill_lines(compiler: "_Compiler",
                          construction: Mapping[str, Any]) -> list[str]:
    """The readable household fill lines, or [] for a proposal without one.

    The readable form runs only when the scope is "always", so the lines
    need no scope test. _NotReadable keeps the compiled form."""
    fill = construction.get("household_fill")
    if fill is None:
        return []
    if any(name in compiler.available_columns for name in _HOUSEHOLD_HELPERS):
        raise _NotReadable("helper name")
    names = [_name(key) for key in fill["key_source_ids"]]
    variable = compiler.variable
    by = " ".join(names)
    complete = " & ".join(f"!missing({name})" for name in names)
    pick = "[_N]" if compiler.kind == "string" else "[1]"
    # CHANGED (2026-10-28, readable export): one comment in the voice of a
    # GLD harmonizer (fill_comment). It had two lines, "* fill from the
    # household (<keys>)" and "* a member with no value takes the
    # household's one value". Owner, 2026-10-28: "Avoid ai sounding
    # comments or prose."
    return [
        fill_comment(variable, names),
        "gen long _hh_row = _n",
        *_wrap(f"bysort {by} {variable}: gen byte _hh_first = _n == 1 & "
               f"!missing({variable}) & {complete}"),
        *_wrap(f"bysort {by}: egen _hh_values = total(_hh_first)"),
        *_wrap(f"bysort {by} ({variable}): replace {variable} = "
               f"{variable}{pick} if missing({variable}) & _hh_values == 1 & "
               f"{complete}"),
        "sort _hh_row",
        "drop _hh_row _hh_first _hh_values",
    ]


def _section_readable_lines(compiler: "_Compiler") -> list[str] | None:
    """The readable construction lines of a GEO variable, or None.

    None keeps the compiled form. The readable form is used only when it is
    safe: the scope is "always", the target is a new column, no name is
    preserved, no mapped code is a declared missing code and no code is a
    blank text. A recode gives one replace line per mapping row. A copy
    gives one gen line with the conversion and the missing-value guard of
    the compiled form. A fixed value gives one gen line. The compiler runs
    first, so every validation and every refusal stays.

    CHANGED (2026-09-30, household fill): a copy or a recode with a
    household fill adds the fill lines of _household_fill_lines.
    """
    proposal = compiler.proposal
    construction = proposal.get("construction") or {}
    strategy = construction.get("strategy")
    variable = compiler.variable
    if (variable not in _SECTION_READABLE
            or proposal.get("status") == "unresolved"
            or compiler.target_exists
            or proposal["scope"]["applies_if"] != {"always": True}
            or proposal["preserve_and_compare"]["preserved_names"]):
        return None
    string = compiler.kind == "string"
    kind = "strL" if string else "double"
    new = f"confirm new variable {variable}"
    try:
        if strategy == "fixed_value_or_metadata":
            return [new, *_wrap(f"gen {kind} {variable} = "
                                f"{_literal(construction['value'])}")]
        if strategy not in {"recode_or_standardize", "direct_copy"}:
            return None
        source = _name(construction["source_id"])
        codes = [code for code in compiler.sources.get(source, {}).get(
            "missing_codes", []) if code is not None]
        if strategy == "recode_or_standardize":
            if construction.get("unmapped") != "missing_and_flag":
                return None
            declared = {_stata_code_key(code) for code in codes}
            empty = '""' if string else "."
            # CHANGED (2026-10-28, readable export): the comment "* <variable>
            # from <column>: a code with no row stays missing" is gone, because
            # the replace lines say it. Owner, 2026-10-28: "Ok pls dont sound
            # AI like this one is so bas: a code with no row stays missing."
            lines = [new, f"gen {kind} {variable} = {empty}"]
            for row in construction["mapping"]:
                listed = row["source_codes"]
                if any(code is None
                       or (isinstance(code, str) and not code.strip())
                       or _stata_code_key(code) in declared for code in listed):
                    return None
                test = " | ".join(f"{source} == {_literal(code)}" for code in listed)
                _check_limits(test)
                lines += _wrap(f"replace {variable} = {_literal(row['target'])} "
                               f"if {test}")
            return lines + _household_fill_lines(compiler, construction)
        conversion = construction.get("conversion", "identity")
        source_kind = compiler.types.get(source)
        if source_kind not in {"string", "numeric"}:
            return None
        guard = " & ".join([f"!missing({source})",
                            *(f"{source} != {_literal(code)}" for code in codes)])
        _check_limits(guard)
        fill = _household_fill_lines(compiler, construction)
        if conversion == "identity":
            if source_kind != compiler.kind:
                return None
            return [new, *_wrap(f"gen {kind} {variable} = {source} if {guard}"),
                    *fill]
        if conversion == "lossless_numeric" and not string:
            if source_kind == "numeric":
                return [new, *_wrap(f"gen double {variable} = {source} if {guard}"),
                        *fill]
            return [new,
                    *_wrap(f"assert !missing(real({source})) if {guard}"),
                    *_wrap(f"gen double {variable} = real({source}) if {guard}"),
                    *fill]
        if conversion == "lossless_string" and string:
            if source_kind == "string":
                return [new, *_wrap(f"gen strL {variable} = {source} if {guard}"),
                        *fill]
            return [new,
                    *_wrap(f"gen strL {variable} = "
                           f'strtrim(strofreal({source}, "%24.17g")) if {guard}'),
                    *_wrap(f"assert real({variable}) == {source} if {guard}"),
                    *fill]
        return None
    except (_NotReadable, UnsupportedConstruction, KeyError, TypeError):
        return None


# ---------------------------------------------------------------------------
# the plain form (2026-10-28, readable code)
# ---------------------------------------------------------------------------
#
# Added (2026-10-28, readable code). Owner, 2026-10-26: "let's also figure
# out a way to handle the to have like a readable code, because that's
# really annoying to have all the temp var in there", and "why we cannot
# automatically create readable version of the code". The plain form writes
# gen and replace ... if lines on the GLD name, with no tempvar and no
# macro. _Compiler.compile still runs first, so every validation and every
# refusal stays. _plain_lines keeps each readable form of before
# (_readable_lines, then _section_readable_lines) with its bytes. The other
# blocks of seven kinds get the plain form: the fixed value, the copy, the
# retained column, the recode, the crosswalk, the band imputation and the
# expression.
#
# The rules of the plain form:
# - The universe test is the test of _Readable, as in the route forms. The
#   block starts with "* Universe: <test>" and ends with
#   "replace <variable> = . if !(<test>)". A test on "" reads as a blank,
#   as the approved route forms read it. The compiled form never matched
#   such a test.
# - A copy keeps the guard of the compiled form: !missing() and one test
#   for each declared missing code. A lossless conversion keeps the two
#   forms of the compiled form (capture confirm, if and else), so a column
#   of either type runs as before. A code map row tests its codes only,
#   because a blank never matches a code. A declared missing code gets no
#   test, and one comment line names it.
# - The storage types are those of the compiled form: strL for a text and
#   double for a number.
# - An assert line keeps the universe test, because the compiled assert
#   reads only the rows in the universe.
# - A helper column has a name that starts with "_", as _hh_row does. A
#   name that the assembly holds already gets a number.
# - Each condition stays inside the Stata limits of _check_limits and of
#   schema_catalog (STATA_EXPRESSION_COST and STATA_EXPRESSION_NUMBERS).
# - A block that does not fit keeps the compiled form. Its first code line
#   is one flag comment of at most 80 columns (_FLAG_HEAD and a reason of
#   _FLAG_WORDS). The flag does not stop the run.
# CHANGED (2026-10-28, readable export): the export renders each approved
# block again, so the do-file of an earlier approval gets the plain form
# too. The saved block in the attempt folder keeps its bytes.
#
# CHANGED (2026-10-28, readable code): the second step. The 13 operations of
# schema_catalog.OPERATIONS, a household fill outside the GEO blocks and the
# head rule of relationharm get the plain form too. Before, they kept the
# compiled form with no flag. Owner, 2026-10-26: "that's really annoying to
# have all the temp var in there". The rules of the second step:
# - An operation keeps the Stata text of constructions.stata_lines. Only the
#   target, the scope term and the names change: a temporary name becomes a
#   helper that starts with "_". A formula keeps the text of
#   constructions._stata_formula with each cond().
# - The block makes the value on every row. Then the line
#   "replace <variable> = . if !(<test>)" clears the rows outside the
#   universe. A household fill and the head rule come after that line, so
#   they read the rows of the universe only, as in the compiled form. Their
#   scope term stays in the lines that write a value.
# - The routes of relationharm get the readable form of the category routes
#   (_category_route_lines), and the head rule comes at the end of the block.
# - divide_by_periods counts the periods with egen total(), so no stored
#   result r(N) goes into a variable. The compare reader reads N as an
#   unknown name.
# - A writer fault gives the compiled form with the flag. It never stops the
#   run.
#
# CHANGED (2026-10-28, readable export): the comments of the plain form read
# like the comments of a GLD harmonizer (see "the comments of a block"). The
# lines "* Universe: <test>" and "* clear the rows outside the universe" are
# gone, because the last replace line shows the universe. The simple kinds
# get no comment. Owner, 2026-10-28: "Avoid ai sounding comments or prose."

# CHANGED (2026-10-28, readable export): the owner calls the compiled form
# the code with "temp var", so the flag line names the tempvars, for example
# "* Kept with tempvars: more than 250 numbers in one condition". A reason
# has no final period, as a comment of a GLD harmonizer. The flag read "*
# This block keeps the compiled form: too many numbers in one test." Owner,
# 2026-10-28: "Avoid ai sounding comments or prose."
_FLAG_HEAD = "* Kept with tempvars: "
# The reason of each _NotReadable that the plain writer can meet, in plain
# words. A flag line has at most 80 columns.
_FLAG_WORDS = {
    "unresolved": "a condition has an undecided part",
    "unknown input": "a question has no matched column",
    "question form": "a question test of this type",
    "no stored-code map": "a question has no map of its stored codes",
    "blank question code": "a question has a blank code",
    "cycle": "the skip rules of the questions loop",
    "contains": "a test on a question with many answers",
    "question pair": "a test compares two questions",
    "ordered text pair": "a range test on two text columns",
    "not a condition": "a condition of an unknown type",
    "too many tokens": "a condition is too long for Stata",
    "too many numbers": f"more than {_CONDITION_NUMBERS} numbers in one condition",
    "too many strings": f"more than {_CONDITION_STRINGS} texts in one condition",
    "text too long": "a condition is too long for Stata",
    "long word": "a word is too long for one line",
    "formula size": "the formula is too long for Stata",
    "formula numbers": "too many numbers in the formula",
    "routes": "routes of this type",
    # CHANGED (2026-10-28, readable code): the reason of an operation that
    # has no plain writer. Every operation of the closed set has one now.
    "operation": "an operation with no readable form",
}
_FLAG_OTHER = "the readable form failed"
# Added (2026-10-28, readable export): the words of an ISIC version in the
# comment of isic_broad_group.
_ISIC_WORDS = {"isic_4": "ISIC Rev. 4", "isic_3.1": "ISIC Rev. 3.1",
               "isic_3": "ISIC Rev. 3", "isic_2": "ISIC Rev. 2"}
# The Stata cost of each token of a condition or a formula, from the comment
# of schema_catalog.STATA_EXPRESSION_COST (measured on Stata 19.0 MP,
# 2026-10-27). A function that the measure did not name costs 3, the cost of
# missing(), the largest cost that it names. A string literal costs 2, as a
# column does.
_COST_TOKEN = re.compile(r'"[^"]*"|[A-Za-z_][A-Za-z0-9_]*\(?'
                         r'|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|\.\d+'
                         r'|==|!=|<=|>=|[-+*/^<>&|!]|\.')
_COST_FUNCTION = {"missing(": 3, "round(": 2, "min(": 2, "max(": 2,
                  "cond(": 2, "floor(": 1}
_COST_OTHER_FUNCTION = 3
# A helper name holds at most 32 characters in Stata.
_STATA_NAME_SIZE = 32


def _stata_cost(text: str) -> tuple[int, int]:
    """The Stata cost of one condition or formula and its count of distinct
    numbers. The missing value . counts as one number, and a minus sign is
    an operator of its own."""
    cost, numbers = 0, set()
    for token in _COST_TOKEN.findall(text):
        if token.endswith("("):
            cost += _COST_FUNCTION.get(token, _COST_OTHER_FUNCTION)
        elif token[0].isdigit() or (token[0] == "." and len(token) > 1):
            cost += 2
            numbers.add(float(token))
        elif token == ".":
            cost += 2
            numbers.add(".")
        elif token[0] in '"_' or token[0].isalpha():
            cost += 2
        else:
            cost += 1
    return cost, len(numbers)


def _plain_limits(text: str, *, formula: bool = False) -> None:
    """Refuse a condition or a formula of the plain form past the Stata
    limits. A condition also keeps the limits of _check_limits."""
    if not formula:
        _check_limits(text)
    cost, numbers = _stata_cost(text)
    if cost > schema_catalog.STATA_EXPRESSION_COST:
        raise _NotReadable("formula size" if formula else "text too long")
    if numbers > schema_catalog.STATA_EXPRESSION_NUMBERS:
        raise _NotReadable("formula numbers" if formula else "too many numbers")


def _comment_lines(text: str) -> list[str]:
    """One comment, folded at 80 columns, with "*   " on a folded line."""
    import textwrap  # noqa: PLC0415

    return textwrap.wrap("* " + text, width=_READABLE_WIDTH,
                         subsequent_indent="*   ", break_on_hyphens=False)


def _comment_safe(text: str) -> bool:
    """True for a text that cannot end a comment or join the next line."""
    return not any(mark in text for mark in ("/*", "*/", "//"))


def _route_reason(compiler: "_Compiler") -> str:
    """The reason that the route writers of today refuse the routes: the
    first _NotReadable of the universe test or of a route test, else
    "routes"."""
    readable = _Readable(compiler)
    try:
        scope = readable.truth(compiler.proposal["scope"]["applies_if"], True)
        for route in compiler.proposal["construction"].get("routes") or []:
            _check_limits(_join([scope, readable.truth(route["when"], True)], "&")[0])
    except _NotReadable as error:
        return error.args[0] if error.args else "routes"
    except (UnsupportedConstruction, KeyError, TypeError):
        return "routes"
    return "routes"


class _Plain:
    """The plain lines of one block (2026-10-28, readable code).

    The lines read the GLD name as the target. A column of the assembly with
    the GLD name, when it is not the retained column, gets the helper
    _new_<variable> first, and the last lines drop the assembled column and
    rename the helper. _NotReadable keeps the compiled form with a flag."""

    def __init__(self, compiler: "_Compiler"):
        self.compiler = compiler
        self.readable = _Readable(compiler)
        proposal = compiler.proposal
        self.construction = proposal.get("construction") or {}
        self.strategy = self.construction.get("strategy")
        self.variable = compiler.variable
        self.string = compiler.kind == "string"
        self.blank = '""' if self.string else "."
        self.storage = "strL" if self.string else "double"
        self.expected = "string" if self.string else "numeric"
        # The same preserved names as _Compiler.compile, in the same order.
        preservation = proposal.get("preserve_and_compare") or {}
        self.preserved = list({entry["source_id"]: _name(entry["name"])
                               for entry in preservation.get("preserved_names")
                               or []}.items())
        self.self_same = (self.strategy == "verified_gld_variable_retained"
                          and self.construction.get("source_id") == self.variable)
        self.helpers: list[str] = []
        self.scope: tuple = _TRUE
        self.target = self.variable
        # CHANGED (2026-10-28, readable code): the helper that holds the row
        # order (_hh_row). The household fill and the head rule share it,
        # because each part sorts the rows back to it.
        self.row: str | None = None

    # -- names and tests -------------------------------------------------

    def helper(self, name: str) -> str:
        """A free helper name: ``name``, or ``name`` with a number."""
        taken = (set(self.compiler.available_columns) | set(self.compiler.sources)
                 | set(self.helpers) | {alias for _, alias in self.preserved})
        stem = name[:_STATA_NAME_SIZE]
        found, number = stem, 1
        while found in taken:
            number += 1
            found = stem[:_STATA_NAME_SIZE - len(str(number))] + str(number)
        self.helpers.append(found)
        return found

    def known(self, source: str) -> tuple:
        """The test that a column holds a value: !missing() and one test for
        each declared missing code, as in _Compiler.known."""
        source = _name(source)
        parts = [(f"!missing({source})", "atom", ())]
        for code in self.compiler.sources.get(source, {}).get("missing_codes", []):
            if code is not None:
                parts.append((f"{source} != {_literal(code)}", "atom", ()))
        return _join(parts, "&")

    def command(self, head: str, test: tuple | None = None,
                width: int = _READABLE_WIDTH) -> list[str]:
        """One command, with the if condition ``test`` (a test of _join),
        wrapped at ``width``. A condition past the Stata limits raises
        _NotReadable."""
        if test is None or test[1] == "true":
            return _wrap(head, width)
        if test[1] == "false":
            return _wrap(f"{head} if 0", width)
        _plain_limits(test[0])
        return _wrap(f"{head} if {test[0]}", width)

    @staticmethod
    def comments(*texts: str) -> list[str]:
        return [line for text in texts for line in _comment_lines(text)]

    def code_comment(self, source: str, code: Any) -> list[str]:
        """The comment line of a mapped code that is a declared missing
        code, or a blank text, so the row gives it no test.

        CHANGED (2026-10-28, readable export): the words of a GLD
        harmonizer, for example "* 99 is a missing code". They read "*
        raw_value == 99 is a declared missing code, so it maps to no
        value". Owner, 2026-10-28: "Avoid ai sounding comments or prose."
        ``source`` stays a parameter for the callers."""
        if isinstance(code, str) and code == "":
            return ['* A blank answer stays missing']
        text = f"* {_literal(code)} is a missing code"
        if not _comment_safe(text) or len(text) > _READABLE_WIDTH:
            text = "* Missing codes stay missing"
        return [text]

    # -- the parts of every block ------------------------------------------

    def start(self) -> list[str]:
        # CHANGED (2026-11-14, plain do-file): the do-file form has no
        # "confirm new variable" line, because no column has a GLD name
        # after the rename of the export.
        if self.compiler.do_file:
            return []
        if self.target == self.variable and not self.self_same:
            return [f"confirm new variable {self.variable}"]
        return []

    def universe_comment(self) -> list[str]:
        """CHANGED (2026-10-28, readable export): no line. The line "*
        Universe: <test>" is gone, because the last replace line of the
        block shows the universe test. Owner, 2026-10-28: "Avoid ai
        sounding comments or prose." """
        return []

    def universe_clear(self, target: str | None = None) -> list[str]:
        """The replace line that clears the variable outside the universe.

        CHANGED (2026-10-28, readable export): the comment "* clear the
        rows outside the universe" is gone, because the line says it.
        Owner, 2026-10-28: "Avoid ai sounding comments or prose."
        """
        target = target or self.target
        if self.scope[1] == "true":
            return []
        if self.scope[1] == "false":
            return [f"replace {target} = {self.blank}"]
        # CHANGED (2026-11-14, plain do-file): the do-file form writes the
        # test in the positive form, for example "q_work != 1".
        outside = (_positive_not(self.scope) if self.compiler.do_file
                   else _negate(self.scope))
        return self.command(f"replace {target} = {self.blank}", outside)

    def finish(self) -> list[str]:
        lines = []
        if not self.self_same:
            lines += [f"clonevar {alias} = {raw}" for raw, alias in self.preserved]
        if self.target != self.variable:
            lines += [f"drop {self.variable}", f"rename {self.target} {self.variable}"]
        return lines + self.drop_helpers()

    def drop_helpers(self) -> list[str]:
        """Write the last line, which drops the helpers of the block.

        CHANGED (2026-10-28, readable code): the line wraps at 80 columns,
        because the head rule has 11 helpers. A line of 80 columns or less
        keeps its bytes."""
        others = [name for name in self.helpers if name != self.target]
        return _wrap("drop " + " ".join(others)) if others else []

    def row_lines(self) -> list[str]:
        """Write the line that keeps the row order in the helper _hh_row,
        once for each block. The household fill and the head rule sort the
        rows back to it, so the next part reads the rows in the same order."""
        if self.row is not None:
            return []
        self.row = self.helper("_hh_row")
        return [f"gen long {self.row} = _n"]

    @staticmethod
    def atom(text: str) -> tuple:
        """Make one test of _join."""
        return text, "atom", ()

    def line(self, head: str, test: tuple | None = None,
             width: int = _READABLE_WIDTH) -> list[str]:
        """Write one command of the second step, as command does, with a
        better break. A line past ``width`` breaks before "if" when the
        command part and the if part each fit one line. Else _wrap breaks
        it, as in command. The writers of the first step keep command, so
        their blocks keep their bytes."""
        lines = self.command(head, test, width)
        if len(lines) == 1 or test is None or test[1] in ("true", "false"):
            return lines
        rest = f"if {test[0]}"
        if len(head) + len(" ///") > width or len(rest) + 4 > width:
            return lines
        return [f"{head} ///", f"    {rest}"]

    def inner(self, head: str, test: tuple | None = None) -> list[str]:
        """Write one command inside the braces of an if block. It has at
        most 76 columns, so the indent of 4 spaces keeps the line inside 80
        columns."""
        return self.line(head, test, _READABLE_WIDTH - 4)

    @staticmethod
    def listed(names: Iterable[str], word: str = "and") -> str:
        """Write the names as words: "a", "a and b", "a, b and c"."""
        names = list(names)
        return names[0] if len(names) == 1 else (
            ", ".join(names[:-1]) + f" {word} " + names[-1])

    @staticmethod
    def indent(lines: Iterable[str]) -> list[str]:
        return [f"    {line}" for line in lines]

    # -- the kinds ---------------------------------------------------------

    def fixed(self) -> list[str]:
        value = _literal(self.construction["value"])
        return [*self.start(),
                *self.command(f"gen {self.storage} {self.target} = {value}"),
                *self.universe_clear()]

    def either(self, test: str, first: list[str], second: list[str]) -> list[str]:
        """The two forms of a lossless conversion, as in _Compiler.copy:
        ``first`` when ``test`` passes, else ``second``."""
        return [f"capture {test}", "if _rc == 0 {",
                *(f"    {line}" for line in first), "}", "else {",
                *(f"    {line}" for line in second), "}"]

    def copy_lines(self, source: str, conversion: str) -> list[str]:
        """The lines that make the target from one column, with the guard and
        the conversion of _Compiler.copy.

        An identity copy drops the confirm line when the trusted column type
        is the type of the target, because gen stops on a column of the
        other type too. A lossless conversion keeps the two forms of the
        compiled form, one for a number column and one for a text column,
        because the compiled form takes a column of either type with no
        stop."""
        target = self.target
        known = self.known(source)
        checked = _join([known, self.scope], "&")
        inner = _READABLE_WIDTH - 4
        if conversion == "identity":
            lines = [] if self.compiler.types.get(source) == self.expected else [
                f"confirm {self.expected} variable {source}"]
            return lines + self.command(f"gen {self.storage} {target} = {source}", known)
        if conversion == "lossless_numeric":
            number = self.command(f"gen double {target} = {source}", known, inner)
            text = [*self.command(f"assert !missing(real({source}))", checked, inner),
                    *self.command(f"gen double {target} = real({source})", known, inner)]
            return self.either(f"confirm numeric variable {source}", number, text)
        if conversion == "lossless_string":
            text = self.command(f"gen strL {target} = {source}", known, inner)
            number = [*self.command(f"gen strL {target} = strtrim(strofreal("
                                    f'{source}, "%24.17g"))', known, inner),
                      *self.command(f"assert real({target}) == {source}", checked, inner)]
            return self.either(f"confirm string variable {source}", text, number)
        raise UnsupportedConstruction("Unsupported conversion: " + conversion)

    def keep(self, source: str) -> list[str]:
        """The retained column: a blank and a declared missing code become
        blank, as `replace <variable> = <result>` of the compiled form.

        CHANGED (2026-10-28, readable export): no comment, because the code
        says it. The comment read "* keep the assembled <name>: a blank or a
        declared missing code becomes blank". Owner, 2026-10-28: "Avoid ai
        sounding comments or prose." The same holds for the copy, the
        recodes, the code maps and the formula below."""
        lines = [f"clonevar {alias} = {raw}" for raw, alias in self.preserved]
        if self.compiler.types.get(source) != self.expected:
            lines.append(f"confirm {self.expected} variable {source}")
        parts = [(f"missing({source})", "atom", ())]
        for code in self.compiler.sources.get(source, {}).get("missing_codes", []):
            if code is not None:
                parts.append((f"{source} == {_literal(code)}", "atom", ()))
        lines += self.command(f"replace {source} = {self.blank}", _join(parts, "|"))
        return lines + self.universe_clear(source)

    def copy(self) -> list[str]:
        source = _name(self.construction["source_id"])
        if self.self_same:
            return self.keep(source)
        conversion = self.construction.get("conversion", "identity")
        # CHANGED (2026-10-28, readable export): no comment. The comment read
        # "* <variable> is a copy of <column>", with one more line for the
        # helper _new_<variable>.
        # Owner, 2026-10-28: "Avoid ai sounding comments or prose."
        return [*self.start(), *self.copy_lines(source, conversion),
                *self.universe_clear()]

    def map_rows(self, source: str, rows: Iterable[Mapping[str, Any]]) -> list[str]:
        """One replace line for each row of a code map. A blank text code
        and a declared missing code get no test, as in the compiled form,
        where the guard of _Compiler.known refuses them."""
        source = _name(source)
        declared = {_stata_code_key(code) for code in
                    self.compiler.sources.get(source, {}).get("missing_codes", [])
                    if code is not None}
        kind = self.compiler.source_kind(source)
        lines: list[str] = []
        for row in rows:
            codes = []
            for code in row["source_codes"]:
                if (isinstance(code, str) and code == "") \
                        or _stata_code_key(code) in declared:
                    lines += self.code_comment(source, code)
                else:
                    codes.append(code)
            if not codes:
                continue
            if len(codes) > _INLIST_STRINGS:
                test = self.readable.inlist(source, codes, kind, False)
            else:
                test = _join([(f"{source} == {_literal(code)}", "atom", ())
                              for code in codes], "|")
            lines += self.command(f"replace {self.target} = {_literal(row['target'])}",
                                  test)
        return lines

    def code_map(self, source: str, rows: list) -> list[str]:
        """CHANGED (2026-10-28, readable export): no comment words. A recode,
        a crosswalk and a band imputation gave one or two lines, for example
        "* educat7 from EduLevel: a code with no row stays missing". Owner,
        2026-10-28: "Ok pls dont sound AI like this one is so bas: a code
        with no row stays missing."
        """
        return [*self.start(), f"gen {self.storage} {self.target} = {self.blank}",
                *self.map_rows(source, rows), *self.universe_clear()]

    def recode(self) -> list[str]:
        source = _name(self.construction["source_id"])
        rows = self.construction["mapping"]
        if self.construction.get("unmapped") != "preserve_nonmissing_source":
            return self.code_map(source, rows)
        conversion = "lossless_string" if self.string else "identity"
        return [*self.start(), *self.copy_lines(source, conversion),
                *self.map_rows(source, rows), *self.universe_clear()]

    def crosswalk(self) -> list[str]:
        source = _name(self.construction["source_id"])
        rows = self.compiler.crosswalks[self.construction["crosswalk_reference"]]
        return self.code_map(source, rows)

    def imputation(self) -> list[str]:
        source = _name(self.construction["band_source_id"])
        rows = self.compiler.interval_rows(self.construction)
        return self.code_map(source, rows)

    def guard(self, node: Mapping[str, Any]) -> tuple:
        """The test that every input of an expression holds a value, and
        that no divisor is 0, as the guard of _Compiler.expression."""
        if "literal" in node:
            return _TRUE if node["literal"] is not None else _FALSE
        if "input" in node:
            value = node["input"]
            name = self.compiler.input(value)
            if "source_id" in value:
                return self.known(name)
            return (f"!missing({name})", "atom", ())
        parts = [self.guard(argument) for argument in node["arguments"]]
        if node["operator"] == "divide":
            parts += [(f"{self.compiler.expression(argument)[0]} != 0", "atom", ())
                      for argument in node["arguments"][1:]]
        return _join(parts, "&")

    def expression(self) -> list[str]:
        node = self.construction["expression"]
        text = self.compiler.expression(node)[0]
        _plain_limits(text, formula=True)
        return [*self.start(),
                *self.command(f"gen {self.storage} {self.target} = {text}",
                              self.guard(node)),
                *self.universe_clear()]

    # -- the operations (2026-10-28, readable code) ------------------------
    #
    # Added (2026-10-28, readable code). One writer for each operation of
    # schema_catalog.OPERATIONS. Each writer keeps the Stata text of
    # constructions.stata_lines, with the GLD name as the target, with no
    # scope term and with a helper in place of each temporary name. The last
    # line of each writer clears the rows outside the universe.
    # _Compiler.compile ran first, so every check of the operation passed.

    def operation(self, name: Any) -> list[str]:
        writers = {"date_year": self.date_part, "date_month": self.date_part,
                   "pad_two_digit": self.pad, "pad_full": self.pad,
                   "concatenate_padded": self.join,
                   # CHANGED (2026-11-14, flag and do not block): the text join.
                   "join_text": self.join,
                   "isic_broad_group": self.isic_group,
                   "isco_major_group": self.isco_group,
                   "divide_by_periods": self.periods,
                   "band_midpoint": self.bands, "crosswalk": self.table,
                   "household_count": self.household_count,
                   "data_minimum": self.youngest, "arithmetic": self.arithmetic}
        writer = writers.get(name) if isinstance(name, str) else None
        if writer is None:
            raise _NotReadable("operation")
        return writer(name)

    def code_text(self, source: str, code: str, *, dot: bool = False) -> list[str]:
        """Make the helper ``code`` hold the text of a code column, in the
        two forms of constructions._pad_lines: the trimmed text of a text
        column (with no first dot when ``dot``, as the crosswalk reads a
        code), and the digits of a number column."""
        known = self.known(source)
        text = self.inner(f"gen strL {code} = strtrim({source})", known)
        if dot:
            text += self.inner(f'replace {code} = subinstr({code}, ".", "", 1)')
        number = self.inner(f'gen strL {code} = strtrim(strofreal({source}, '
                            '"%24.17g"))', known)
        return self.either(f"confirm string variable {source}", text, number)

    def digits(self, code: str, width: int) -> list[str]:
        """A code text of digits only and of at most ``width`` digits gets
        zeros on the left to ``width``. Another text becomes blank."""
        return [*self.line(f'replace {code} = ""', self.atom(
                    f'!regexm({code}, "^[0-9]+$") | strlen({code}) > {width}')),
                *self.line(f'replace {code} = substr("{"0" * width}", 1, '
                              f'{width} - strlen({code})) + {code}',
                              self.atom(f'{code} != ""'))]

    def date_part(self, name: str) -> list[str]:
        """Write date_year and date_month (constructions._date_lines). The local
        _format holds the display format of the column. Its macro stands
        inside a string only."""
        operations = _operations()
        source = _name(self.construction["source_id"])
        part = "year" if name == "date_year" else "month"
        low, high = operations.STATA_DAY_MIN, operations.STATA_DAY_MAX
        known = self.known(source)
        day = _join([known, self.atom(f"{source} == floor({source})"),
                     self.atom(f"inrange({source}, {low}, {high})")], "&")
        clock = _join([known, self.atom(f"inrange(dofc({source}), {low}, {high})")],
                      "&")
        # CHANGED (2026-10-28, readable export): three changes. The comment
        # is "* Year of the date in <column>" (it read "<variable> is the
        # year of <column>, a daily date (%td) or a datetime (%tc)"). The
        # line "confirm numeric variable <column>" of the compiled form
        # (constructions._date_lines) is back, so a text column stops the
        # block with the type error of the compiled form. The last line
        # clears the local _format, so the local does not stay after the
        # block. Owner, 2026-10-28: "we would convert those codes into like
        # a readable format".
        return [f"* {part.capitalize()} of the date in {source}",
                f"confirm numeric variable {source}",
                *self.start(),
                f"local _format : format {source}",
                'if regexm("`_format\'", "^%-?td") {',
                *self.indent(self.inner(f"gen double {self.target} = {part}({source})",
                                        day)),
                "}",
                'else if regexm("`_format\'", "^%-?tc") {',
                *self.indent(self.inner(
                    f"gen double {self.target} = {part}(dofc({source}))", clock)),
                "}",
                "else {",
                *self.indent(self.inner(
                    f'display as error "{source} is not a Stata date column"')),
                "    exit 459",
                "}",
                *self.universe_clear(),
                'local _format ""']

    def code_name(self, source: str) -> str:
        """The words of the code of a pad operation: "the ISIC code", "the
        ISCO code", or "the code in <column>" for another variable (Added
        2026-10-28, readable export)."""
        for word in ("isic", "isco"):
            if word in self.variable:
                return f"the {word.upper()} code"
        return f"the code in {source}"

    def pad(self, name: str) -> list[str]:
        """Write pad_two_digit and pad_full (constructions._pad_lines).

        CHANGED (2026-10-28, readable export): one comment in the voice of a
        GLD harmonizer, for example "* First two digits of the ISIC code".
        It had two lines, the second "a value that is not a code of at most
        4 digits stays missing".
        Owner, 2026-10-28: "Avoid ai sounding comments or prose."
        """
        source = _name(self.construction["source_id"])
        width = int(self.construction["width"])
        code = self.helper("_code")
        if name == "pad_two_digit":
            words = f"* First two digits of {self.code_name(source)}"
            value = f'substr({code}, 1, 2) + "00"'
        else:
            words = f"* Pad {self.code_name(source)} with zeros to {width} digits"
            value = code
        return [words, *self.start(), *self.code_text(source, code),
                *self.digits(code, width),
                *self.line(f"gen strL {self.target} = {value}",
                              self.atom(f'{code} != ""')),
                *self.universe_clear()]

    def join(self, name: str) -> list[str]:
        """Write concatenate_padded (constructions._join_lines). The zeros of a
        part are as many as its width, because the assert line stops a
        longer part first.

        CHANGED (2026-11-14, flag and do not block): join_text
        (constructions._join_text_lines) uses the same lines with no width
        and no zeros."""
        padded = name == "concatenate_padded"
        parts = self.construction["parts"]
        separator = _literal(self.construction.get("separator", "-" if padded else ""))
        pieces, lines = [], []
        for number, part in enumerate(parts, start=1):
            source = _name(part["source_id"])
            width = int(part["width"]) if padded else 0
            piece = self.helper(f"_part{number}")
            pieces.append(piece)
            known = self.atom(f"!missing({source})")
            text = [f"gen strL {piece} = {source}"]
            number = [*self.inner(f"assert {source} == floor({source}) & abs({source}) "
                                  "< 2^53", known),
                      *self.inner(f'gen strL {piece} = strtrim(strofreal({source}, '
                                  '"%24.17g"))', known)]
            # CHANGED (2026-11-14, plain do-file): the do-file form keeps
            # one branch when the column type is trusted.
            kind = self.compiler.types.get(source) if self.compiler.do_file else None
            if kind == "string":
                lines += text
            elif kind == "numeric":
                lines += [line.strip() for line in number]
            else:
                lines += self.either(f"confirm string variable {source}", text, number)
            if not padded:
                continue
            lines += [f"assert ustrlen({piece}) <= {width}",
                      *self.line(f'replace {piece} = substr("{"0" * width}", 1, '
                                    f'{width} - ustrlen({piece})) + {piece}',
                                    self.atom(f'{piece} != ""'))]
        # CHANGED (2026-10-28, readable export): one comment in the voice of
        # a GLD harmonizer, for example '* Join DiaryID and QuarterNo with
        # "-", each padded with zeros'. It had two lines, the second about a
        # blank part. Owner, 2026-10-28: "Avoid ai sounding comments or
        # prose."
        described = self.listed(_name(part["source_id"]) for part in parts)
        tail = ", each padded with zeros" if padded else ""
        words = f"Join {described} with {separator}{tail}"
        if not _comment_safe(words):
            words = f"Join the parts{tail}"
        present = _join([self.atom(f'{piece} != ""') for piece in pieces], "&")
        return [*self.comments(words), *self.start(), *lines,
                *self.line(f"gen strL {self.target} = "
                              + f" + {separator} + ".join(pieces), present),
                *self.universe_clear()]

    def isic_group(self, name: str) -> list[str]:
        """Write isic_broad_group (constructions._isic_lines). The helper
        _division holds the first two digits of a code of four digits."""
        operations = _operations()
        detail = _name(self.construction["detail_variable"])
        version = self.construction["version"]
        target = self.target
        # CHANGED (2026-10-28, readable export): one comment in the voice of
        # a GLD harmonizer, for example "* Industry group from the ISIC Rev.
        # 4 code". It had two lines, and each group had the line "* group
        # <n>: the sections <letters>". The inlist() of each group holds its
        # section letters. Owner, 2026-10-28: "Avoid ai sounding comments or
        # prose."
        label = _ISIC_WORDS.get(version, "ISIC")
        lines = [f"* Industry group from the {label} code",
                 f"confirm string variable {detail}", *self.start()]
        if version == "isic_2":
            lines.append(f"gen double {target} = .")
            for value, pattern in ((f"real(substr({detail}, 1, 1))", "^[1-8][0-9][0-9][0-9]$"),
                                   ("9", "^91[0-9][0-9]$"), ("10", "^9[2-6][0-9][0-9]$"),
                                   ("10", "^00[0-9][0-9]$")):
                lines += self.line(f"replace {target} = {value}",
                                      self.atom(f'regexm({detail}, "{pattern}")'))
            return lines + self.universe_clear()
        if self.compiler.do_file:
            return self.isic_recode(detail, version, lines)
        division = self.helper("_division")
        lines += self.line(f"gen strL {division} = substr({detail}, 1, 2)",
                              self.atom(f'regexm({detail}, "^[0-9][0-9][0-9][0-9]$")'))
        lines.append(f"gen double {target} = .")
        groups = operations.INDUSTRYCAT10[version]
        sections = operations.ISIC_SECTIONS[version]
        for group in sorted(set(groups.values())):
            letters = [letter for letter, value in groups.items() if value == group]
            divisions = [f"{division_code:02d}" for letter in letters
                         for division_code in range(sections[letter][0],
                                                    sections[letter][1] + 1)]
            test = _join([self.readable.inlist(division, divisions, "string", False),
                          self.readable.inlist(detail, letters, "string", False)], "|")
            lines += self.line(f"replace {target} = {group}", test)
        return lines + self.universe_clear()

    def isic_recode(self, detail: str, version: str, lines: list[str]) -> list[str]:
        """The do-file form of isic_broad_group (added 2026-11-14, plain
        do-file): the division in one gen line and one recode line, as in the
        GLD files of LBR 2010, BGD 2013 and MNG 2022. The section letters
        keep their lines, because a code can be a letter only."""
        operations = _operations()
        target = self.target
        if self.compiler.types.get(detail) == "string":
            lines = [line for line in lines
                     if line != f"confirm string variable {detail}"]
        lines += self.line(f"gen double {target} = real(substr({detail}, 1, 2))",
                           self.atom(f'regexm({detail}, "^[0-9][0-9][0-9][0-9]$")'))
        groups = operations.INDUSTRYCAT10[version]
        sections = operations.ISIC_SECTIONS[version]
        rules = []
        for group in sorted(set(groups.values())):
            divisions = sorted({code for letter, value in groups.items() if value == group
                                for code in range(sections[letter][0],
                                                  sections[letter][1] + 1)})
            rules.append(f"({_number_runs(divisions)} = {group})")
        lines += _continued(f"recode {target}", [*rules, "(else = .)"])
        for group in sorted(set(groups.values())):
            letters = [letter for letter, value in groups.items() if value == group]
            lines += self.line(f"replace {target} = {group}",
                               self.readable.inlist(detail, letters, "string", False))
        return lines + self.universe_clear()

    def isco_group(self, name: str) -> list[str]:
        """Write isco_major_group (constructions._isco_lines).

        CHANGED (2026-10-28, readable export): one comment, "* Major group
        from the first digit of the ISCO code". It had two lines.
        Owner, 2026-10-28: "Avoid ai sounding comments or prose."
        """
        detail = _name(self.construction["detail_variable"])
        # CHANGED (2026-11-14, plain do-file): no type guard in the do-file
        # form when the column type is a trusted text.
        guard = [] if (self.compiler.do_file and self.compiler.types.get(detail)
                       == "string") else [f"confirm string variable {detail}"]
        return ["* Major group from the first digit of the ISCO code",
                *guard, *self.start(),
                *self.line(f"gen double {self.target} = real(substr({detail}, 1, 1))",
                              self.atom(f'regexm({detail}, "^[1-9][0-9][0-9][0-9]$")')),
                *self.line(f"replace {self.target} = 10",
                              self.atom(f'regexm({detail}, "^0[0-9][0-9][0-9]$")')),
                *self.universe_clear()]

    def periods(self, name: str) -> list[str]:
        """Write divide_by_periods (constructions._period_lines). egen total()
        counts the periods in the helper _periods. The stored result r(N)
        goes into no variable, because the compare reader reads N as a name
        that it does not know."""
        source = _name(self.construction["source_id"])
        period = _name(self.construction["period_id"])
        kind = self.compiler.types.get(period)
        if self.compiler.do_file and kind in ("string", "numeric"):
            return self.period_lines(source, period, kind)
        value = self.helper("_period_value")
        tag = self.helper("_period_tag")
        count = self.helper("_periods")
        # CHANGED (2026-10-28, readable export): one comment, for example "*
        # Divide wgt by the number of periods in quarter". It had two lines,
        # the second about a blank period.
        # Owner, 2026-10-28: "Avoid ai sounding comments or prose."
        return [*self.comments(f"Divide {source} by the number of periods in {period}"),
                *self.start(),
                *self.either(f"confirm string variable {period}",
                             self.inner(f'gen byte {value} = strtrim({period}) != ""'),
                             self.inner(f"gen byte {value} = !missing({period})")),
                *self.line(f"egen byte {tag} = tag({period})", self.atom(value)),
                *self.line(f"egen double {count} = total({tag})"),
                *self.line("quietly count", self.atom(f"{tag} == 1")),
                "if r(N) == 0 {",
                *self.indent(self.inner(
                    f'display as error "The period column {period} has no value"')),
                "    exit 459",
                "}",
                *self.line(f"gen double {self.target} = {source} / {count}",
                              self.known(source)),
                *self.universe_clear()]

    def period_lines(self, source: str, period: str, kind: str) -> list[str]:
        """The do-file form of divide_by_periods (added 2026-11-14, plain
        do-file). A blank period value gets no tag. The assert stops the
        do-file when the period column has no value, because Python stops
        there too."""
        tag = self.helper("_period_tag")
        count = self.helper("_periods")
        whom = "the weight" if self.variable == "weight" else self.variable
        blank = self.atom(f'strtrim({period}) != ""') if kind == "string" else None
        return [*self.comments(f"Divide {whom} by the number of values of {period}"),
                *self.line(f"egen byte {tag} = tag({period})", blank),
                f"egen double {count} = total({tag})",
                f"assert {count} > 0",
                *self.line(f"gen double {self.target} = {source} / {count}",
                           self.known(source)),
                *self.universe_clear()]

    def bands(self, name: str) -> list[str]:
        """Write band_midpoint (constructions._band_lines): the rows of a code map,
        then 0 for a non-paid worker."""
        operations = _operations()
        source = _name(self.construction["source_id"])
        rows = [{"source_codes": list(band["source_codes"]),
                 "target": operations.band_number(band)}
                for band in self.construction["bands"]]
        paid = operations.NON_PAID
        # CHANGED (2026-10-28, readable export): no comment, as for the band
        # imputation. It had two lines of rules about the bands.
        # Owner, 2026-10-28: "Avoid ai sounding comments or prose."
        return [*self.start(), f"gen double {self.target} = .",
                *self.map_rows(source, rows),
                *self.line(f"replace {self.target} = 0",
                              self.atom(f"empstat == {paid}")),
                *self.universe_clear()]

    def table(self, name: str) -> list[str]:
        """Write crosswalk (constructions._crosswalk_lines): one line for each
        chunk of 9 source codes of one target. A split code and a code that
        is not in the table get no line."""
        operations = _operations()
        source = _name(self.construction["source_id"])
        links = operations.crosswalk_links(self.construction, self.variable)
        reference = self.construction["table"]
        width = operations.CROSSWALK_WIDTH
        code = self.helper("_code")
        reference = (f"the bundled table {reference}" if _NAME.fullmatch(reference)
                     else "a bundled table")
        # CHANGED (2026-10-28, readable export): one comment, for example "*
        # Map raw_value through the bundled table isco88_isco08". It had two
        # lines, the second a rule about the split codes.
        # Owner, 2026-10-28: "Avoid ai sounding comments or prose."
        lines = [*self.comments(f"Map {source} through {reference}"),
                 *self.start(), *self.code_text(source, code, dot=True),
                 *self.digits(code, width), f'gen strL {self.target} = ""']
        by_target: dict[str, list[str]] = {}
        for source_code, targets in links.items():
            if len(targets) == 1:
                by_target.setdefault(targets[0], []).append(source_code)
        for value in sorted(by_target):
            codes = sorted(by_target[value])
            for start in range(0, len(codes), _INLIST_STRINGS):
                lines += self.line(
                    f"replace {self.target} = {_literal(value)}",
                    self.readable.inlist(code, codes[start:start + _INLIST_STRINGS],
                                         "string", False))
        return lines + self.universe_clear()

    def household_count(self, name: str) -> list[str]:
        """Write household_count (constructions._count_lines). The sort on _hh_row
        gives back the order of the rows."""
        key = _name(self.construction["key_variable"])
        # CHANGED (2026-10-28, readable export): one comment, "* Household
        # size: people with the same <key>". It had two lines, the second a
        # rule about a blank key.
        # Owner, 2026-10-28: "Avoid ai sounding comments or prose."
        # CHANGED (2026-11-04, rotation panel): in a rotation panel the count
        # groups by hhid and the time parts, in the helper _hh_period.
        comment = f"* Household size: people with the same {key}"
        period: list[str] = []
        if self.compiler.household_period:
            columns = [column for column, _width in self.compiler.household_period]
            comment += " and " + " and ".join(columns)
            period, key = self.period_key(key)
        if self.compiler.do_file and not period:
            # CHANGED (2026-11-14, plain do-file): one egen line counts the
            # people and keeps the order of the rows.
            return [comment, *_wrap(f"egen double {self.target} = count(1) if "
                                    f"!missing({key}), by({key})"),
                    *self.universe_clear()]
        return [comment, *self.start(), *period, *self.row_lines(),
                *self.line(f"bysort {key}: gen double {self.target} = _N",
                              self.atom(f"!missing({key})")),
                f"sort {self.row}", *self.universe_clear()]

    def period_key(self, hhid: str = "hhid") -> tuple[list[str], str]:
        """The lines of the household of one period in the helper
        _hh_period, and its name (Added 2026-11-04, rotation panel). The
        same rule as constructions.period_key_lines, with helper names."""
        zeros = "0" * _operations().MAX_KEY_WIDTH
        lines: list[str] = []
        names: list[str] = []
        for column, width in self.compiler.household_period:
            source = column
            name = self.helper("_hh_part")
            names.append(name)
            lines += [
                f"capture confirm string variable {source}",
                "if _rc == 0 {",
                f"    gen strL {name} = {source}",
                "}",
                "else {",
                f'    gen strL {name} = strtrim(strofreal({source}, "%24.17g")) '
                f"if !missing({source})",
                "}",
                *self.line(f'replace {name} = substr("{zeros[:width]}", 1, '
                           f'{width} - ustrlen({name})) + {name}',
                           self.atom(f'{name} != "" & ustrlen({name}) < {width}')),
            ]
        key = self.helper("_hh_period")
        present = " & ".join([f'{hhid} != ""', *(f'{name} != ""' for name in names)])
        lines += self.line(f"gen strL {key} = " + ' + "-" + '.join([hhid, *names]),
                           self.atom(present))
        return lines, key

    def youngest(self, name: str) -> list[str]:
        """Write data_minimum (constructions._minimum_lines)."""
        source = _name(self.construction["source_id"])
        age = _name(self.construction["age_variable"])
        answer = self.helper("_answer")
        known = self.known(source)
        text = _join([known, self.atom(f'strtrim({source}) != ""')], "&")
        _plain_limits(text[0])
        # CHANGED (2026-10-28, readable export): one comment, for example "*
        # Youngest age of the people who answer q1". It had two lines, the
        # second a rule about a blank answer.
        # Owner, 2026-10-28: "Avoid ai sounding comments or prose."
        return [*self.comments(f"Youngest {age} of the people who answer {source}"),
                *self.start(),
                *self.either(f"confirm string variable {source}",
                             self.inner(f"gen byte {answer} = {text[0]}"),
                             self.inner(f"gen byte {answer} = {known[0]}")),
                *self.line(f"quietly summarize {age}",
                              _join([self.atom(f"{answer} == 1"),
                                     self.atom(f"!missing({age})")], "&")),
                "if r(N) == 0 {",
                *self.indent(self.inner(
                    f'display as error "Nobody has an answer to {source}"')),
                "    exit 459",
                "}",
                f"gen double {self.target} = r(min)", *self.universe_clear()]

    def arithmetic(self, name: str) -> list[str]:
        """Write arithmetic (constructions._arithmetic_lines). The formula keeps
        the text of constructions._stata_formula with each cond(). The test
        keeps the terms of the compiled form: one for each declared missing
        code, !missing() for each column of the rule blank, and at least one
        column with a value."""
        operations = _operations()
        formula = self.construction.get("formula")
        nodes = operations.formula_columns(formula)
        names = list(dict.fromkeys(node["source_id"] for node in nodes))
        rules: dict[str, str] = {}
        for node in nodes:
            rules.setdefault(node["source_id"], node["if_blank"])
        text = operations._stata_formula(formula)
        _plain_limits(text, formula=True)
        terms = []
        for column in names:
            for code in (self.compiler.sources.get(column) or {}).get("missing_codes") or []:
                if code is not None:
                    terms.append(self.atom(
                        f"{column} != {operations.number_codes(column, [code])[0]!r}"))
        terms += [self.atom(f"!missing({column})") for column in names
                  if rules[column] == "blank"]
        terms.append(_join([self.atom(f"!missing({column})") for column in names], "|"))
        # CHANGED (2026-10-28, readable export): no comment, as for the
        # expression form. It had up to five lines of rules about a blank
        # column, a declared missing code and a divisor of 0. Owner,
        # 2026-10-28: "Avoid ai sounding comments or prose."
        return [*self.start(),
                *self.line(f"gen double {self.target} = {text}", _join(terms, "&")),
                *self.universe_clear()]

    # -- the household parts (2026-10-28, readable code) -------------------

    def fill(self, fill: Mapping[str, Any]) -> list[str]:
        """Write the household fill (_Compiler.household_fill) after the line
        that clears the rows outside the universe. A row outside the
        universe has no value then, so it adds no value to its household.
        The replace line keeps the scope term, so it fills the rows of the
        universe only. With no universe, the lines are the lines of the GEO
        form (_household_fill_lines)."""
        names = [_name(key) for key in fill["key_source_ids"]]
        if not names:
            raise UnsupportedConstruction("A household fill needs a key column")
        target = self.target
        row = self.row_lines()
        first = self.helper("_hh_first")
        values = self.helper("_hh_values")
        by = " ".join(names)
        complete = _join([self.atom(f"!missing({name})") for name in names], "&")
        pick = "[_N]" if self.string else "[1]"
        counted = _join([self.atom(f"!missing({target})"), complete], "&")
        filled = _join([self.atom(f"missing({target})"), self.atom(f"{values} == 1"),
                        self.scope, complete], "&")
        # CHANGED (2026-10-28, readable export): one comment (fill_comment),
        # as in the GEO form. Owner, 2026-10-28: "Avoid ai sounding comments
        # or prose."
        return [fill_comment(self.variable, names), *row,
                *self.line(f"bysort {by} {target}: gen byte {first} = _n == 1 & "
                              + counted[0]),
                *self.line(f"bysort {by}: egen {values} = total({first})"),
                *self.line(f"bysort {by} ({target}): replace {target} = "
                              f"{target}{pick}", filled),
                f"sort {self.row}"]

    def head_rule(self) -> list[str]:
        """Write the head rule of relationharm (_Compiler.household_head), with a
        helper in place of each temporary name. The sex rank keeps its
        cond(). The member test holds the scope term."""
        head, spouse, other = (checker_layer.HEAD_CODE, checker_layer.SPOUSE_CODE,
                               checker_layer.OTHER_RELATIVES_CODE)
        target = self.target
        # CHANGED (2026-10-28, readable export): the comments of head_comments,
        # as in the compiled form, and no line "* The candidates: ...".
        # Owner, 2026-10-28: "Avoid ai sounding comments or prose."
        lines = [*head_comments(other), *self.row_lines()]
        # CHANGED (2026-11-04, rotation panel): in a rotation panel the rule
        # ranks the people of the household of one period (_hh_period).
        house = "hhid"
        if self.compiler.household_period:
            period, house = self.period_key("hhid")
            lines += period
        names = {purpose: self.helper(name) for purpose, name in (
            ("member", "_member"), ("known", "_known"), ("heads", "_heads"),
            ("spouses", "_spouses"), ("candidate", "_candidate"),
            ("sex", "_sex_rank"), ("older", "_minus_age"),
            ("incomplete", "_incomplete"), ("nopid", "_no_pid"), ("first", "_first"))}
        h = names
        member = _join([self.scope, self.atom(f"!missing({house})")], "&")
        _plain_limits(member[0])
        return lines + [
            *self.line(f"gen byte {h['member']} = {member[0]}"),
            *self.line(f"bysort {house}: egen {h['known']} = total({h['member']} & "
                          f"!missing({target}))"),
            *self.line(f"by {house}: egen {h['heads']} = total({h['member']} & "
                          f"{target} == {head})"),
            *self.line(f"by {house}: egen {h['spouses']} = total({h['member']} & "
                          f"{target} == {spouse})"),
            *self.line(f"gen byte {h['candidate']} = {h['member']} & "
                          f"{h['known']} > 0 & {h['heads']} != 1"),
            *self.line(f"replace {h['candidate']} = {h['candidate']} & "
                          f"{target} == {head}", self.atom(f"{h['heads']} > 1")),
            *self.line(f"replace {h['candidate']} = {h['candidate']} & "
                          f"{target} == {spouse}",
                          self.atom(f"{h['heads']} == 0 & {h['spouses']} > 0")),
            *self.line(f"gen byte {h['sex']} = cond(male == 1, 0, cond(male == 0, "
                          "1, 2))"),
            f"gen double {h['older']} = -age",
            *self.line(f"gen byte {h['incomplete']} = {h['sex']} == 2 | missing(age)"),
            f"gen byte {h['nopid']} = missing(pid)",
            *self.line(f"sort {house} {h['candidate']} {h['incomplete']} {h['sex']} "
                          f"{h['older']} {h['nopid']} pid {self.row}"),
            *self.line(f"by {house} {h['candidate']}: gen byte {h['first']} = "
                          f"_n == 1 & {h['candidate']}"),
            *self.line(f"replace {target} = {other}",
                          self.atom(f"{h['candidate']} & !{h['first']} & "
                                    f"{h['heads']} > 1")),
            *self.line(f"replace {target} = {head}", self.atom(h["first"])),
            f"sort {self.row}"]

    def head_routes(self) -> list[str]:
        """Write the routes of relationharm: the readable form of the category
        routes (_category_route_lines), then the head rule at the end of the
        block. A route that the category form refuses keeps the compiled
        form with the flag of _route_reason."""
        if self.compiler.target_exists:
            raise _NotReadable("routes")
        routes = _category_route_lines(self.compiler)
        if routes is None:
            raise _NotReadable(_route_reason(self.compiler))
        self.scope = self.readable.truth(self.compiler.proposal["scope"]["applies_if"],
                                         True)
        return [*routes, *self.head_rule(), *self.drop_helpers()]

    def lines(self) -> list[str] | None:
        """The plain lines of the block, or None for an unresolved proposal,
        which keeps its placeholder line.

        CHANGED (2026-10-28, readable code): an operation, a household fill
        and the head rule get the plain form too. Before, they kept the
        compiled form with no flag."""
        proposal = self.compiler.proposal
        construction = self.construction
        if (proposal.get("status") == "unresolved" or not construction
                or not isinstance(construction, Mapping)):
            return None
        operation = construction.get("operation")
        kinds = {"fixed_value_or_metadata": self.fixed,
                 "direct_copy": self.copy,
                 "verified_gld_variable_retained": self.copy,
                 "recode_or_standardize": self.recode,
                 "classification_crosswalk": self.crosswalk,
                 "imputation": self.imputation,
                 "calculation_or_derivation": self.expression}
        if self.strategy == "multi_question_construction" and operation is None:
            if self.variable == "relationharm":
                return self.head_routes()
            raise _NotReadable(_route_reason(self.compiler))
        if operation is None and self.strategy not in kinds:
            raise _NotReadable("strategy")
        self.scope = self.readable.truth(proposal["scope"]["applies_if"], True)
        if self.compiler.target_exists and not self.self_same:
            self.target = self.helper(f"_new_{self.variable}")
        body = (self.operation(operation) if operation is not None
                else kinds[self.strategy]())
        fill = construction.get("household_fill")
        if fill is not None:
            body += self.fill(fill)
        if self.variable == "relationharm":
            body += self.head_rule()
        return [*self.universe_comment(), *body, *self.finish()]


def _operations():
    """Return the module constructions, which holds the rules of the operations."""
    try:
        from . import constructions  # noqa: PLC0415
    except ImportError:
        import constructions  # noqa: PLC0415
    return constructions


def _period_parts(value: Iterable[Any] | None) -> tuple[tuple[str, int], ...]:
    """The trusted time parts (column, width) of a rotation panel, or ()
    (Added 2026-11-04, rotation panel). A malformed part raises
    UnsupportedConstruction."""
    if not value:
        return ()
    try:
        return _operations().period_parts(value)
    except ValueError as error:
        raise UnsupportedConstruction(str(error)) from None


def record_key_lines(compiler: "_Compiler") -> list[str]:
    """The check of the record key at the end of the pid block of a rotation
    panel, or [] (Added 2026-11-04, rotation panel).

    The lead's decision 7: "capture noisily isid pid <time column(s)>". It
    prints the result and never stops the do-file (owner rule, 2026-10-17:
    checks flag and never block). missok accepts a blank time value, which
    the rule counts as one value. Each time part is read by the name that
    holds its raw values. CHANGED (2026-11-04, check round 1 of the build):
    that is the raw name. The export restores the raw column around the
    block when an earlier block replaced it. CHANGED (2026-11-14, plain
    do-file): export_do._raw_sources is gone. The export renames each raw
    column with a GLD name after the assembly (export_do.raw_renames), and
    the block reads the new name."""
    parts = compiler.household_period
    proposal = compiler.proposal
    if compiler.variable != "pid" or not parts or proposal.get("status") == "unresolved" \
            or not isinstance(proposal.get("construction"), Mapping):
        return []
    names = [column for column, _width in parts]
    shown = " and ".join(names) if len(names) < 3 else \
        ", ".join(names[:-1]) + " and " + names[-1]
    return [f"* Rotation panel: pid and {shown} identify a row",
            f"capture noisily isid pid {' '.join(names)}, missok"]


def _plain_lines(compiler: "_Compiler") -> list[str] | None:
    """The construction lines of a block in a readable or plain form, or
    None to keep the compiled form.

    Added (2026-10-28, readable code). The readable writers of before run
    first, in the order of before, so their blocks keep their bytes. Every
    other block goes to _Plain. A block that does not fit keeps the compiled
    form, and compiler.plain_flag holds its flag line."""
    readable = _readable_lines(compiler)
    if readable is None:
        readable = _section_readable_lines(compiler)
    if readable is not None:
        return readable
    compiler.plain_flag = None
    # An unresolved proposal keeps its placeholder line with no flag.
    if compiler.proposal.get("status") == "unresolved":
        return None
    try:
        return _Plain(compiler).lines()
    # CHANGED (2026-10-28, readable code): each fault of the writer gives the
    # compiled form with the flag, so a fault never stops a run. Before, five
    # kinds of error did, and another error stopped the render.
    except Exception as error:  # noqa: BLE001
        # CHANGED (2026-11-14, plain do-file): a refused block keeps no
        # helper of a condition.
        compiler.do_file_pre, compiler.do_file_helpers = [], []
        compiler.do_file_lists = {}
        reason = error.args[0] if isinstance(error, _NotReadable) and error.args \
            else None
        compiler.plain_flag = _FLAG_HEAD + _FLAG_WORDS.get(reason, _FLAG_OTHER)
        return None


# ---------------------------------------------------------------------------
# the code notes of a block (2026-10-27, the card agent marks)
# ---------------------------------------------------------------------------
#
# Added (2026-10-27, the card agent marks). Owner, 2026-10-26: "A departure
# from a GLD rule is a flag on the card plus a note in the do-file." The
# decision for him of the night of 2026-10-27: a part that the person
# directed gets one note, "Coded by the reviewer", and no flag. Each
# limitation of the proposal (a judgment call of an agent) gets one note
# "Note: <issue>". The notes come before the code of the block. A proposal
# with no mark and no limitation gets no note line, so its block keeps its
# bytes. A block that an earlier run saved keeps its bytes too, because the
# export reads the saved block.
#
# CHANGED (2026-10-27, do-file notes): the line "Coded by the reviewer
# (<reference>): <parts>." is gone, with REVIEWER_NOTE and the helpers that
# wrote the words of the parts. A part that the person directed gets no
# line in the do-file. The checks still skip it, and the card still shows
# "set by you" in LOGIC. Owner, 2026-10-27: "don't do that coded by the
# reviewer instructions on a card, please... Not say or log that it was
# done by me." The caveats that the person asks for in the talk are the
# do-file notes of the variable (proposal_review.do_file_notes). The export
# writes them with note_lines, the writer of the "Note:" lines here.

NOTE_WIDTH = 80
NOTE_FIRST = "* "
NOTE_NEXT = "*   "
NOTE_WORD = "Note: "
# The texts that a note never holds: each one could end the comment, join
# the next line, expand a macro or look like a block tag.
_UNSAFE_NOTE = ("/*", "*/", "//", "*<_", "_>", "`", "$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def safe_note(text: Any) -> str:
    """One note text that is safe in a Stata comment line: no control
    character, and a space in place of each text of _UNSAFE_NOTE."""
    text = _CONTROL.sub(" ", str(text if text is not None else ""))
    changed = True
    while changed:
        changed = False
        for token in _UNSAFE_NOTE:
            if token in text:
                text = text.replace(token, " ")
                changed = True
    return " ".join(text.split())


def _fold_note(text: str) -> list[str]:
    """One note on comment lines of at most NOTE_WIDTH columns. The first
    line starts with NOTE_FIRST and a folded line with NOTE_NEXT. No text is
    cut: a word longer than a line breaks over two lines."""
    import textwrap  # noqa: PLC0415

    return textwrap.wrap(text, width=NOTE_WIDTH, initial_indent=NOTE_FIRST,
                         subsequent_indent=NOTE_NEXT, break_on_hyphens=False) \
        or [NOTE_FIRST.rstrip()]


# CHANGED (2026-10-27, do-file notes): _codes_words, _note_value and
# _part_words are gone with the line "Coded by the reviewer". They wrote the
# words of the parts that the person directed.


def note_lines(texts: Iterable[Any]) -> list[str]:
    """The "Note:" comment lines of ``texts``, in order: the safe text of
    each one (safe_note), folded at NOTE_WIDTH columns with NOTE_NEXT on a
    folded line, and no text cut. A text that is empty after safe_note gets
    no line. Added (2026-10-27, do-file notes): the one writer of the
    limitations of a proposal and of the do-file notes of the person."""
    lines: list[str] = []
    for text in texts:
        safe = safe_note(text)
        if safe:
            lines += _fold_note(NOTE_WORD + safe)
    return lines


# CHANGED (2026-10-27, do-file notes): the first sentence of the label flag
# of a card revision that the person asked for
# (proposal_transport.SOURCE_LABEL_PERSON_NOTE, and the older
# SOURCE_LABEL_OVERRIDE_NOTE). The card keeps it, because it speaks to the
# person. A do-file note drops it, so the do-file names no person. Owner,
# 2026-10-27: "Not say or log that it was done by me."
PERSON_REQUEST = "Applied at your request."


def do_file_issue(issue: Any) -> Any:
    """The issue of one limitation in the words of a do-file note: the
    issue with no PERSON_REQUEST at its start. Another issue keeps its
    words (Added 2026-10-27, do-file notes)."""
    if isinstance(issue, str) and issue.lstrip().startswith(PERSON_REQUEST):
        return issue.lstrip()[len(PERSON_REQUEST):]
    return issue


def _note_lines(proposal: Mapping[str, Any]) -> list[str]:
    """The note lines of one block, before its code: one note for each
    limitation, in the order of the proposal. [] for a proposal with no
    limitation.

    CHANGED (2026-10-27, do-file notes): no line for a part that the person
    directed. It wrote "Coded by the reviewer (<reference>): <parts>." first.
    Owner, 2026-10-27: "Not say or log that it was done by me." So a
    proposal with a mark and no limitation keeps the bytes of a proposal
    with no mark. The words "Applied at your request." of a label flag do
    not go into the note (do_file_issue)."""
    return note_lines(do_file_issue(limitation.get("issue"))
                      if isinstance(limitation, Mapping) else None
                      for limitation in proposal.get("limitations") or [])


# Added (2026-11-14, text weight): the number step of a text weight source.
# Owner, 2026-11-13: a separate number step that the block drops at its end.
STATA_NAME_LIMIT = 32
# The read rule of a text weight. proposal_executor and checker_layer hold
# the same rule in Python. real() alone also reads texts such as "1d3".
NUMBER_TEXT_STATA = "^[+-]?([0-9]+[.]?[0-9]*|[.][0-9]+)([eE][+-]?[0-9]+)?$"
_NUMBER_TEXT = re.compile(r"[+-]?(?:[0-9]+[.]?[0-9]*|[.][0-9]+)(?:[eE][+-]?[0-9]+)?",
                          re.ASCII)


def number_step_name(raw: str, taken: Iterable[str]) -> str:
    """The name of the number step of the raw text column ``raw``:
    <raw>_str_<k>, with k from 0. The raw part is cut so that the name has
    at most 32 characters. A name in ``taken`` (case-sensitive, as in
    Stata) moves k up by one. ``taken`` is finite, so the loop ends.
    A raw name that Stata cannot use raises ValueError."""
    if not isinstance(raw, str) or not _NAME.fullmatch(raw):
        raise ValueError("The raw column name is not a Stata name")
    taken = frozenset(taken)
    k = 0
    while True:
        suffix = f"_str_{k}"
        name = raw[:STATA_NAME_LIMIT - len(suffix)] + suffix
        if name not in taken:
            return name
        k += 1


def _number_code(code: Any) -> Any:
    """A missing code of a text weight source as a number, or None when the
    code is not a number. The code then compares with the number step."""
    if isinstance(code, bool):
        return None
    if isinstance(code, (int, float)):
        return code
    text = str(code).strip(" ")
    if not _NUMBER_TEXT.fullmatch(text):
        return None
    number = float(text)
    if not math.isfinite(number):
        return None
    return int(number) if number.is_integer() else number


def _rename_sources(node: Any, names: Mapping[str, str]) -> Any:
    """A copy of one construction node, with each source_id in ``names``
    replaced by its number step."""
    if isinstance(node, list):
        return [_rename_sources(item, names) for item in node]
    if not isinstance(node, Mapping):
        return node
    return {key: (names.get(value, value) if key == "source_id"
                  and isinstance(value, str) else _rename_sources(value, names))
            for key, value in node.items()}


def _number_steps(proposal: dict, available_columns: frozenset[str],
                  column_types: Mapping[str, str] | None,
                  taken: Iterable[str]) -> tuple:
    """The number steps of a weight proposal: each text source with the key
    conversion "text_to_number" gets a number column <raw>_str_<k>.

    The return value is (proposal, available columns, column types, the
    lines that make the steps, the step names). The proposal is a copy in
    which the construction reads the steps. A missing code of a step is a
    number (_number_code). A source with a number type gets no step, as in
    the executor. Another proposal comes back unchanged."""
    types = dict(column_types or {})
    if proposal.get("variable") not in schema_catalog.WEIGHT_VARIABLES:
        return proposal, available_columns, column_types, [], []
    names: dict[str, str] = {}
    records = []
    used = set(taken)
    for source in proposal.get("sources") or []:
        raw = source.get("id")
        if source.get("conversion") != "text_to_number" or types.get(raw) != "string":
            continue
        step = number_step_name(raw, used)
        used.add(step)
        names[raw] = step
        codes = [_number_code(code) for code in source.get("missing_codes") or []]
        records.append({"id": step, "kind": source["kind"],
                        "missing_codes": list(dict.fromkeys(
                            code for code in codes if code is not None))})
    if not names:
        return proposal, available_columns, column_types, [], []
    result = copy.deepcopy(proposal)
    result["sources"] = [*result["sources"], *records]
    result["construction"] = _rename_sources(result["construction"], names)
    lines = [f"gen double {step} = real(strtrim({raw})) if "
             f'regexm(strtrim({raw}), "{NUMBER_TEXT_STATA}")'
             for raw, step in names.items()]
    types.update({step: "numeric" for step in names.values()})
    return (result, frozenset(available_columns) | set(names.values()), types,
            lines, list(names.values()))


def _compile_construction(proposal: dict, *, available_columns: frozenset[str],
                          proposal_schema: Mapping[str, Any],
                          official_template: Template,
                          approved_dependency_revisions: Mapping[str, str],
                          column_types: Mapping[str, str] | None,
                          crosswalks: Mapping[str, list[dict]] | None,
                          labor_age_rule: bool = False,
                          household_period: Iterable[Any] | None = None,
                          do_file: bool = False) -> str:
    if not isinstance(proposal_schema, Mapping):
        raise ValueError("proposal_schema must be the trusted task output schema")
    # CHANGED (2026-11-15, the column types): a text weight source gets the
    # key conversion, and a code gets the type of its column, as in the
    # stored proposal (schema_catalog.match_column_types). A saved proposal
    # of before gets them here too.
    proposal = schema_catalog.match_column_types(proposal, dict(column_types or {}))[0]
    schema_catalog.validate_proposal(
        proposal,
        available_columns=available_columns,
        output_schema=proposal_schema,
    )
    order = {name: index for index, name in enumerate(official_template.blocks)}
    # CHANGED (2026-11-14, text weight): a text weight source with the key
    # conversion gets a number step. The construction reads the step, and
    # the block drops the step at its end (_number_steps).
    proposal, available_columns, column_types, step_lines, steps = _number_steps(
        proposal, available_columns, column_types,
        {*available_columns, *(s["id"] for s in proposal["sources"]),
         *official_template.blocks})
    compiler = _Compiler(proposal, available_columns=available_columns,
                         template_order=order,
                         approved_dependency_revisions=approved_dependency_revisions,
                         column_types=column_types,
                         crosswalks=crosswalks,
                         household_period=household_period)
    compiler.do_file = do_file
    # CHANGED (2026-09-29, card): the compiler runs first, so every
    # validation and every UnsupportedConstruction stays as before. Then a
    # decidable labor-status proposal gets the readable form.
    # CHANGED (2026-09-30, GEO section run): a GEO proposal gets its
    # readable form when that form is safe.
    lines = compiler.compile()
    # CHANGED (2026-10-28, readable code): _plain_lines runs the readable
    # writers of before in the order of before, and then the plain form of
    # the other kinds. Owner, 2026-10-26: "why we cannot automatically
    # create readable version of the code". A block that keeps the compiled
    # form gets its flag line first, after the notes.
    # CHANGED (2026-11-14, plain do-file): HELPER_ONLY skips the plain
    # writer, for the second try after a failed Stata check.
    plain = None if do_file == HELPER_ONLY else _plain_lines(compiler)
    if plain is not None:
        body = list(plain)
    elif do_file and any(re.match(r"tempvar\b", line) for line in lines):
        # CHANGED (2026-11-14, plain do-file): the do-file gets the plain
        # helper form in place of the tempvars.
        reason = (HELPER_ONLY_WORDS if do_file == HELPER_ONLY
                  else _flag_reason(compiler.plain_flag))
        body = plain_helper_lines(lines, reason, _taken_names(compiler))
    else:
        body = list(lines)
        if compiler.plain_flag:
            body.insert(0, compiler.plain_flag)
    if do_file:
        body = _do_file_body(compiler, body)
    if steps:
        body = [*step_lines, *body, *_wrap("drop " + " ".join(steps))]
    if labor_age_rule:
        # CHANGED (2026-09-30, B1 run loop): decision D1, "lstatus is missing
        # when age is below minlaborage or blank". The fixed line of the
        # block (`replace lstatus = . if age < minlaborage`) keeps a blank
        # age, because Stata sorts a missing age above every number, so the
        # slot ends with the line for a blank age.
        if proposal.get("variable") != "lstatus":
            raise ValueError("The labor-age rule belongs to lstatus only")
        # CHANGED (2026-11-14, lstatus residual): the residual line comes
        # before the line for a blank age. "!missing(age)" is necessary,
        # because Stata sorts a missing age above every number.
        body.append(RESIDUAL_LINE)
        body.append("replace lstatus = . if missing(age)")
    # CHANGED (2026-10-09, the lstatus group): the slot of a variable of an
    # lstatus group whose block has no line "lstatus != k" (industry_orig,
    # occup_orig, unitwage) ends with that line, once (group_line). The
    # executor and the checker replay apply the same rule first
    # (final_rules). Owner, 2026-10-09: "Do-file blanks them".
    group = group_line(compiler.variable, compiler.kind)
    if group is not None:
        body.append(group)
    # CHANGED (2026-11-14, text weight): a weight of 0 or less becomes
    # missing (not_positive_rules). The executor and the replay apply the
    # same rule.
    if not_positive_rules(compiler.variable):
        body.append(NOT_POSITIVE_LINE.format(variable=compiler.variable))
    # CHANGED (2026-11-04, rotation panel): the pid block of a rotation panel
    # ends with the check of the record key. It prints the result and never
    # stops the do-file (the lead's decision 7). missok accepts a blank time
    # value, which the rule counts as one value.
    body += record_key_lines(compiler)
    # CHANGED (2026-10-27, the card agent marks): the code notes come before
    # the code of the block (_note_lines). A proposal with no limitation gets
    # none, so its block keeps its bytes. CHANGED (2026-10-27, do-file
    # notes): a mark of the person gives no note line. CHANGED (2026-10-28,
    # readable code): the flag line of a compiled block comes after the
    # notes, so the order is the notes, the flag and the code.
    body = [*_note_lines(proposal), *body]
    return "\n".join(body) + "\n"


# Added (2026-11-14, plain do-file). The do-file form of a block has no
# tempvar and no confirm new variable line. A block that the plain writer
# refuses gets the plain helper form: the compiled lines, with a plain
# helper name for each tempvar and one drop line at the end. Owner,
# 2026-11-13: the session code and the do-file are "two separate
# processes", so the card and its saved block keep their bytes.
PLAIN_HELPER_HEAD = "* Plain helper form: "
# The value of do_file that gives the plain helper form of every block.
HELPER_ONLY = "helper"
HELPER_ONLY_WORDS = "Stata did not pass the plain form"


def _flag_reason(flag: str | None) -> str:
    """The words of the reason of a flag line, or the words of a failed
    readable form when the block has no flag."""
    if flag and flag.startswith(_FLAG_HEAD):
        return flag[len(_FLAG_HEAD):]
    return _FLAG_OTHER


def _taken_names(compiler: "_Compiler") -> set[str]:
    return {*compiler.available_columns, *compiler.sources,
            *compiler.template_order, *compiler.do_file_helpers}


def _free_helper(stem: str, taken: set[str]) -> str:
    """A free helper name: ``stem``, or ``stem`` with a number. The name
    goes into ``taken``."""
    stem = stem[:_STATA_NAME_SIZE]
    found, number = stem, 1
    while found in taken:
        number += 1
        found = stem[:_STATA_NAME_SIZE - len(str(number))] + str(number)
    taken.add(found)
    return found


def plain_helper_lines(lines: Iterable[str], reason: str,
                       taken: set[str]) -> list[str]:
    """The plain helper form of compiled lines. Each tempvar gets a free
    plain name: gld_scope1 becomes _scope1. The last line drops each helper
    that the lines did not rename or drop. ``reason`` gives the words of
    the comment line."""
    taken = set(taken)
    names: dict[str, str] = {}
    macros: dict[str, str] = {}
    body: list[str] = []
    for line in lines:
        declared = re.match(r"\s*tempvar\s+(.+)$", line)
        if declared:
            for local in declared.group(1).split():
                stem = "_" + (local[4:] if local.startswith("gld_") else local)
                names[local] = _free_helper(stem, taken)
            continue
        # A local with a value, such as "local gld_k5 = r(N)", becomes a
        # helper column. A local of a macro function, such as "local
        # gld_fmt3 : format x", keeps its form with a plain name.
        local = re.match(r"(\s*)local\s+(gld_\w+)\s*(=|:)\s*(.*)$", line)
        if local:
            indent, name, sign, value = local.groups()
            if sign == "=":
                names[name] = _free_helper("_" + name[4:], taken)
                body.append(f"{indent}gen double {names[name]} = {value}")
            else:
                macros[name] = _free_helper("_" + name[4:], taken)
                body.append(f"{indent}local {macros[name]} : {value}")
            continue
        body.append(line)
    if names:
        pattern = re.compile("`(" + "|".join(map(re.escape, names)) + ")'")
        body = [pattern.sub(lambda match: names[match.group(1)], line)
                for line in body]
    if macros:
        pattern = re.compile("`(" + "|".join(map(re.escape, macros)) + ")'")
        body = [pattern.sub(lambda match: f"`{macros[match.group(1)]}'", line)
                for line in body]
    gone: set[str] = set()
    for line in body:
        words = line.split()
        if len(words) >= 2 and words[0] == "rename":
            gone.add(words[1])
        if words and words[0] == "drop":
            gone.update(words[1:])
    left = [name for name in names.values() if name not in gone]
    head = PLAIN_HELPER_HEAD + reason
    if len(head) > _READABLE_WIDTH or not _comment_safe(head):
        head = PLAIN_HELPER_HEAD + _FLAG_OTHER
    return [head, *body, *(_wrap("drop " + " ".join(left)) if left else [])]


def _do_file_body(compiler: "_Compiler", body: list[str]) -> list[str]:
    """The do-file form of the lines of a block. The line "confirm new
    variable" goes, because no column has a GLD name after the rename of
    the export. The lines of the helpers of a condition come first, and
    the last line drops them."""
    guard = f"confirm new variable {compiler.variable}"
    body = [line for line in body if line.strip() != guard]
    if compiler.do_file_helpers:
        body = [*compiler.do_file_pre, *body,
                *_wrap("drop " + " ".join(compiler.do_file_helpers))]
    return body


def render_construction(proposal: dict, *, available_columns: Iterable[str],
                        proposal_schema: Mapping[str, Any],
                        expected_survey_id: str,
                        expected_input_revision: Mapping[str, Any],
                        expected_shared_payload_sha256: str,
                        approved_dependencies: Mapping[str, Mapping[str, Any]],
                        template: Template | None = None,
                        column_types: Mapping[str, str] | None = None,
                        crosswalks: Mapping[str, list[dict]] | None = None,
                        do_file: bool = False) -> str:
    """Validate and emit construction commands, without template labels.

    Trusted survey identity, input revision and approved assembly columns are
    required. ``column_types`` supplies ``string``/``numeric`` types whenever
    source literals or expressions need compile-time type checking. Crosswalk
    rows are explicit source_codes/target dictionaries keyed by the exact
    crosswalk_reference; paths are never read implicitly.
    """
    official_template = Template.from_path()
    template = template or official_template
    template.check_catalog()
    columns = _columns(available_columns)
    _check_expected_context(
        (proposal,), expected_survey_id, expected_input_revision,
        expected_shared_payload_sha256,
    )
    approved = _approved_dependency_revisions(
        approved_dependencies, expected_survey_id=expected_survey_id,
        expected_input_revision=expected_input_revision,
        official_template=official_template)
    _check_global_preservation_names((proposal,), official_template, columns)
    return _compile_construction(
        proposal, available_columns=columns, proposal_schema=proposal_schema,
        official_template=official_template,
        approved_dependency_revisions=approved,
        column_types=column_types, crosswalks=crosswalks, do_file=do_file)


def render_template(proposals: Iterable[dict], *, available_columns: Iterable[str],
                    proposal_schemas: Mapping[str, Mapping[str, Any]],
                    expected_survey_id: str,
                    expected_input_revision: Mapping[str, Any],
                    expected_shared_payload_sha256: str,
                    approved_dependencies: Mapping[str, Mapping[str, Any]],
                    template: Template | None = None,
                    column_types: Mapping[str, str] | None = None,
                    crosswalks: Mapping[str, list[dict]] | None = None,
                    labor_age_rule: bool = False,
                    household_period: Iterable[Any] | None = None,
                    do_file: bool = False) -> str:
    """Render proposals into a fresh template; omitted/deferred blocks stay exact.

    This returns a template draft, not a runnable completed survey do-file:
    assembly, paths and metadata still require the owning workflow. Always use
    the original template as input, not a previously rendered output.

    CHANGED (2026-09-30, B1 run loop): ``labor_age_rule`` adds the line
    ``replace lstatus = . if missing(age)`` at the end of the lstatus slot.
    The run sets it when it applies the labor-age rule (decision D1). The
    default keeps every block of before.
    CHANGED (2026-11-14, plain do-file): ``do_file`` gives the do-file form
    of each block. Only the export sets it, so the card keeps its bytes.
    """
    official_template = Template.from_path()
    template = template or official_template
    template.check_catalog()
    proposals = tuple(proposals)
    columns = _columns(available_columns)
    _check_expected_context(
        proposals, expected_survey_id, expected_input_revision,
        expected_shared_payload_sha256,
    )
    approved = _approved_dependency_revisions(
        approved_dependencies, expected_survey_id=expected_survey_id,
        expected_input_revision=expected_input_revision,
        official_template=official_template)
    _check_global_preservation_names(proposals, official_template, columns)
    variables = [proposal["variable"] for proposal in proposals]
    if type(labor_age_rule) is not bool:
        raise ValueError("labor_age_rule must be boolean")
    if labor_age_rule and "lstatus" not in variables:
        raise ValueError("The labor-age rule needs an lstatus proposal")
    if len(set(variables)) != len(variables):
        duplicate = next(variable for variable in variables if variables.count(variable) > 1)
        raise TemplateError("Duplicate proposal: " + duplicate)
    if not isinstance(proposal_schemas, Mapping):
        raise ValueError("proposal_schemas must map each target to its trusted task output schema")
    if set(proposal_schemas) != set(variables):
        raise ValueError("proposal_schemas must contain exactly the proposal variables")
    if not all(isinstance(schema, Mapping) for schema in proposal_schemas.values()):
        raise ValueError("proposal_schemas must contain trusted task output schemas")
    replacements = []
    for proposal in proposals:
        variable = proposal["variable"]
        if variable not in template.blocks:
            raise TemplateError("Proposal target has no official template block: " + variable)
        construction = _compile_construction(
            proposal, available_columns=columns,
            proposal_schema=proposal_schemas[variable],
            official_template=official_template,
            approved_dependency_revisions=approved,
            column_types=column_types,
            crosswalks=crosswalks,
            labor_age_rule=labor_age_rule and variable == "lstatus",
            household_period=household_period, do_file=do_file)
        block = template.blocks[variable]
        newline = "\r\n" if "\r\n" in template.text else "\n"
        rendered = "".join(block.indent + line + newline for line in construction.splitlines())
        replacements.append((block.slot_start, block.slot_end, rendered))
    result = template.text
    for start, end, replacement in sorted(replacements, reverse=True):
        result = result[:start] + replacement + result[end:]
    return result


def render_proposal(proposal: dict, *, available_columns: Iterable[str],
                    proposal_schema: Mapping[str, Any],
                    expected_survey_id: str,
                    expected_input_revision: Mapping[str, Any],
                    expected_shared_payload_sha256: str,
                    approved_dependencies: Mapping[str, Mapping[str, Any]],
                    template: Template | None = None,
                    column_types: Mapping[str, str] | None = None,
                    crosswalks: Mapping[str, list[dict]] | None = None,
                    labor_age_rule: bool = False,
                    household_period: Iterable[Any] | None = None,
                    do_file: bool = False) -> str:
    """Return only the target's tagged template block for a validated proposal.

    CHANGED (2026-09-30, B1 run loop): ``labor_age_rule`` as in
    render_template.

    CHANGED (2026-11-04, rotation panel): ``household_period`` holds the
    trusted time parts (column, width) of a rotation panel, for hsize, the
    head rule of relationharm and the check line of pid."""
    template = template or Template.from_path()
    variable = proposal["variable"]
    rendered = render_template(
        [proposal], template=template, available_columns=available_columns,
        proposal_schemas={variable: proposal_schema},
        expected_survey_id=expected_survey_id,
        expected_input_revision=expected_input_revision,
        expected_shared_payload_sha256=expected_shared_payload_sha256,
        approved_dependencies=approved_dependencies,
        column_types=column_types, crosswalks=crosswalks,
        labor_age_rule=labor_age_rule, household_period=household_period,
        do_file=do_file)
    block = template.blocks[variable]
    delta = len(rendered) - len(template.text)
    return rendered[block.start:block.end + delta]
