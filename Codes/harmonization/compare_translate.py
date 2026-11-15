"""The translator of harmonize-compare: one do-file block in a closed form
becomes a draft in the closed language of the proposals.

Added (2026-10-07, harmonize-compare, part B). The owner's go-ahead,
2026-10-06: "if nothing suspicious with the summary statistics form variable
profile, it looks stable, nothing sharp, then nothing is flagged ... the goal
here is to make ahrmonization more efficinet ... it only needs the one that
are not recyclable, and it creates the variable cards built by the
harmonization from there". The skeptic's verdict limits the reused cards to
three forms with one raw input:

| Form | The Stata lines of the block | The closed language |
|---|---|---|
| constant | ``gen [type] x = <number or "text">`` | fixed_value_or_metadata |
| copy | ``gen [type] x = R`` | direct_copy |
| recode | ``gen [type] x = R [if <test of R>]`` and ``recode x (...)`` lines | recode_or_standardize |
| chain | ``gen x = .`` or ``""``, then ``replace x = v if <test of R>`` lines | recode_or_standardize |

After the value lines, a block may clear the variable:
``replace x = . if <test>``, where the test reads only GLD variables, for
example ``lstatus != 1 | age < minlaborage``. The clearing lines become the
scope (``applies_if``), and the GLD variables become the dependencies. The
later lines of the reference (a cleanup loop after the block) count as
clearing lines. Labels, formats and notes change no value and are skipped.
Any other line makes the whole block "not translatable", and the reason
names that line. The variable then goes to its agent.

Stata's missing values. Stata treats a missing number as larger than any
number. So ``age > 98`` is true for a missing age, and ``lstatus != 1`` is
true for a missing lstatus. The closed language reads a blank in another
way: a range test is false on a blank, and ``ne`` is true on a blank. The
translator writes each Stata test with explicit blank tests (``eq null``),
so the closed language gives the Stata result. The skeptic's point 9.

The codes of a recode and of a chain. The skeptic's point 9: the mapping
rows hold only the codes that the raw input has in the reference data. A
code that ``recode`` does not name keeps its value (one identity row each),
and ``inrange`` expands to the reference codes in the range. A code of the
new year that the reference data does not have stays unmapped, so the card
counts it. A code that the reference logic makes missing goes into the
missing codes of the source.

The module reads no file and no data. It gets the codes of a raw input from
its caller, as aggregates.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Mapping, Sequence

import compare_logic

FORMS = ("constant", "copy", "recode", "chain")
# The commands of a block that change no value of the data: labels, notes,
# formats, displays, checks, the sort order, preserve and restore, and a drop
# or keep of variables (with no if). Any other command that the line reader
# marks quiet (a loop, an if, a local, duplicates, mvdecode) refuses the
# block, because its lines would not be translated as Stata runs them.
SKIPPED = {"la", "lab", "labe", "label", "note", "notes", "format", "order",
           "compress", "di", "dis", "disp", "display", "su", "sum", "summ",
           "summarize", "ta", "tab", "tabulate", "tab1", "tab2", "li", "list",
           "d", "de", "des", "describe", "ds", "assert", "count", "codebook",
           "isid", "confirm", "sort", "gsort", "preserve", "restore", "drop",
           "keep"}
STRATEGY_OF = {"constant": "fixed_value_or_metadata", "copy": "direct_copy",
               "recode": "recode_or_standardize",
               "chain": "recode_or_standardize"}
# The evidence id that every part of a reused proposal cites.
EVIDENCE_ID = "e1"
_GENERATE = compare_logic.GENERATE
_NUMBER = re.compile(r"^-?(?:\d+(?:\.\d*)?|\.\d+)$")
_TOKEN = re.compile(
    r'\s*(?:(?P<string>"[^"]*")|(?P<number>-?(?:\d+(?:\.\d*)?|\.\d+))'
    r"|(?P<name>[A-Za-z_][A-Za-z0-9_]*)"
    r"|(?P<op>==|!=|~=|>=|<=|>|<|&|\||!|~|\(|\)|\[|\]|,|=))")


class NotTranslatable(ValueError):
    """A block that is not in a closed form. The text is one sentence with
    names and line numbers only."""


# ---------------------------------------------------------------------------
# the conditions of Stata
# ---------------------------------------------------------------------------


def _tokens(text: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    index = 0
    text = text.strip()
    while index < len(text):
        match = _TOKEN.match(text, index)
        if match is None or match.end() == index:
            raise NotTranslatable(f"the test `{text}` has a part that the "
                                  "translator does not read")
        kind = match.lastgroup or ""
        out.append((kind, match.group(kind).strip()))
        index = match.end()
        while index < len(text) and text[index].isspace():
            index += 1
    return out


class _Parser:
    """A Stata test: comparisons, mi(), missing(), inlist(), inrange(), !,
    & and |, with parentheses. Comparison binds tighter than &, and & binds
    tighter than |, as in Stata."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.items = _tokens(text)
        self.at = 0

    def fail(self) -> NotTranslatable:
        return NotTranslatable(f"the test `{self.text}` is not in a form "
                               "that the translator reads")

    def peek(self) -> tuple[str, str] | None:
        return self.items[self.at] if self.at < len(self.items) else None

    def take(self, value: str | None = None) -> tuple[str, str]:
        item = self.peek()
        if item is None or (value is not None and item[1] != value):
            raise self.fail()
        self.at += 1
        return item

    def parse(self) -> tuple:
        node = self.either()
        if self.peek() is not None:
            raise self.fail()
        return node

    def either(self) -> tuple:
        parts = [self.both()]
        while self.peek() is not None and self.peek()[1] == "|":
            self.take("|")
            parts.append(self.both())
        return parts[0] if len(parts) == 1 else ("or", parts)

    def both(self) -> tuple:
        parts = [self.negated()]
        while self.peek() is not None and self.peek()[1] == "&":
            self.take("&")
            parts.append(self.negated())
        return parts[0] if len(parts) == 1 else ("and", parts)

    def negated(self) -> tuple:
        item = self.peek()
        if item is not None and item[1] in ("!", "~"):
            self.take()
            following = self.peek()
            # Stata's ! binds tighter than a comparison, so only !( ) and
            # !function( ) are read.
            if following is None or following[1] not in ("(", "[") and not (
                    following[0] == "name" and self.at + 1 < len(self.items)
                    and self.items[self.at + 1][1] == "("):
                raise self.fail()
            return ("not", self.primary())
        return self.primary()

    def primary(self) -> tuple:
        item = self.peek()
        if item is None:
            raise self.fail()
        if item[1] in ("(", "["):
            closing = ")" if item[1] == "(" else "]"
            self.take()
            node = self.either()
            self.take(closing)
            return node
        if item[0] == "name" and self.at + 1 < len(self.items) \
                and self.items[self.at + 1][1] == "(":
            return self.function()
        left = self.operand()
        following = self.peek()
        if following is None or following[1] not in (
                "==", "!=", "~=", ">=", "<=", ">", "<"):
            raise self.fail()
        operator = self.take()[1]
        right = self.operand()
        return ("cmp", left, "!=" if operator == "~=" else operator, right)

    def operand(self) -> tuple:
        kind, value = self.take()
        if kind == "name":
            return ("name", value)
        if kind == "number":
            return ("num", _plain(float(value)))
        raise self.fail()

    def function(self) -> tuple:
        name = self.take()[1]
        self.take("(")
        if name in ("mi", "missing"):
            kind, value = self.take()
            if kind != "name":
                raise self.fail()
            self.take(")")
            return ("mi", value)
        if name in ("inlist", "inrange"):
            kind, value = self.take()
            if kind != "name":
                raise self.fail()
            numbers: list[float] = []
            while self.peek() is not None and self.peek()[1] == ",":
                self.take(",")
                kind_n, number = self.take()
                if kind_n != "number":
                    raise self.fail()
                numbers.append(_plain(float(number)))
            self.take(")")
            if name == "inrange":
                if len(numbers) != 2:
                    raise self.fail()
                return ("inrange", value, numbers[0], numbers[1])
            if not numbers:
                raise self.fail()
            return ("inlist", value, numbers)
        raise self.fail()


def parse_test(text: str) -> tuple:
    """The tree of one Stata test, or NotTranslatable."""
    return _Parser(text).parse()


def names_of(node: tuple) -> set[str]:
    """The data names of a test."""
    kind = node[0]
    if kind in ("or", "and"):
        return set().union(*(names_of(child) for child in node[1]))
    if kind == "not":
        return names_of(node[1])
    if kind == "cmp":
        return {part[1] for part in (node[1], node[3]) if part[0] == "name"}
    return {node[1]}


def _plain(number: float) -> int | float:
    return int(number) if float(number).is_integer() else float(number)


def _stata_less(left: float | None, right: float | None, equal: bool) -> bool:
    """Stata's < and <=: a missing value is larger than any number, and two
    missing values are equal."""
    if left is None and right is None:
        return equal
    if left is None:
        return False
    if right is None:
        return True
    return left <= right if equal else left < right


def stata_value(node: tuple, value_of: Callable[[str], float | None]) -> bool:
    """The Stata truth of a test for one row. ``value_of`` gives the number
    of a name, or None for a missing value."""
    kind = node[0]
    if kind == "or":
        return any(stata_value(child, value_of) for child in node[1])
    if kind == "and":
        return all(stata_value(child, value_of) for child in node[1])
    if kind == "not":
        return not stata_value(node[1], value_of)
    if kind == "mi":
        return value_of(node[1]) is None
    if kind == "nmi":
        return value_of(node[1]) is not None
    if kind == "inlist":
        value = value_of(node[1])
        return value is not None and any(value == code for code in node[2])
    if kind == "notin":
        value = value_of(node[1])
        return value is None or not any(value == code for code in node[2])
    if kind == "inrange":
        value = value_of(node[1])
        return value is not None and node[2] <= value <= node[3]
    left = value_of(node[1][1]) if node[1][0] == "name" else node[1][1]
    right = value_of(node[3][1]) if node[3][0] == "name" else node[3][1]
    operator = node[2]
    if operator == "==":
        return left == right
    if operator == "!=":
        return left != right
    if operator == "<":
        return _stata_less(left, right, False)
    if operator == "<=":
        return _stata_less(left, right, True)
    if operator == ">":
        return _stata_less(right, left, False)
    return _stata_less(right, left, True)


_NEGATED = {"==": "!=", "!=": "==", "<": ">=", ">=": "<", "<=": ">", ">": "<="}
# The most terms that the clearing lines may give after the normal form.
MAX_TERMS = 12


def _nnf(node: tuple, negate: bool = False) -> tuple:
    """The test with each ! pushed down to the atoms. Stata compares in a
    total order (a missing value is the largest), so the negation of a
    comparison is the opposite comparison: !(a < b) is a >= b."""
    kind = node[0]
    if kind == "not":
        return _nnf(node[1], not negate)
    if kind in ("or", "and"):
        flipped = {"or": "and", "and": "or"}[kind] if negate else kind
        return (flipped, [_nnf(child, negate) for child in node[1]])
    if not negate:
        return node
    if kind == "cmp":
        return ("cmp", node[1], _NEGATED[node[2]], node[3])
    if kind == "mi":
        return ("nmi", node[1])
    if kind == "nmi":
        return ("mi", node[1])
    if kind == "inlist":
        return ("notin", node[1], node[2])
    if kind == "notin":
        return ("inlist", node[1], node[2])
    # !inrange(x, a, b) is x < a | x > b, true for a missing x.
    return ("or", [("cmp", ("name", node[1]), "<", ("num", node[2])),
                   ("cmp", ("name", node[1]), ">", ("num", node[3]))])


def _atom_key(atom: tuple) -> tuple:
    if atom[0] in ("inlist", "notin"):
        return (atom[0], atom[1], tuple(atom[2]))
    return atom


def _dnf(node: tuple) -> list[frozenset]:
    """The terms of a test in negation normal form: a list of AND terms."""
    kind = node[0]
    if kind == "or":
        terms: list[frozenset] = []
        for child in node[1]:
            terms.extend(_dnf(child))
        return terms
    if kind == "and":
        terms = [frozenset()]
        for child in node[1]:
            terms = [left | right for left in terms for right in _dnf(child)]
            if len(terms) > MAX_TERMS:
                raise NotTranslatable("the clearing lines are too long")
        return terms
    return [frozenset({_atom_key(node)})]


def _absorb(terms: list[frozenset]) -> list[frozenset]:
    """Drop a term that holds every atom of another term: it adds no row."""
    kept: list[frozenset] = []
    for term in sorted(set(terms), key=lambda item: (len(item), sorted(map(repr, item)))):
        if not any(other <= term for other in kept):
            kept.append(term)
    return kept


def _flat(kind: str, children: list[dict[str, Any]]) -> dict[str, Any]:
    """all or any of the children, with nested nodes of the same kind
    opened and repeated children removed."""
    held: list[dict[str, Any]] = []
    seen: set[str] = set()
    for child in children:
        parts = child[kind] if set(child) == {kind} else [child]
        for part in parts:
            key = json.dumps(part, sort_keys=True)
            if key not in seen:
                seen.add(key)
                held.append(part)
    return held[0] if len(held) == 1 else {kind: held}


def _gld(name: str) -> dict[str, str]:
    return {"gld_variable": name}


def _blank(name: str, operator: str = "eq") -> dict[str, Any]:
    return {"input": _gld(name), "operator": operator, "value": None}


_CLOSED = {"==": "eq", "!=": "ne", "<": "lt", "<=": "le", ">": "gt", ">=": "ge"}
_FLIP = {"<": ">", "<=": ">=", ">": "<", ">=": "<=", "==": "==", "!=": "!="}


def closed_condition(node: tuple) -> dict[str, Any]:
    """The closed-language condition that is true exactly when Stata finds
    the test true. Every name is a GLD variable."""
    kind = node[0]
    if kind == "or":
        return {"any": [closed_condition(child) for child in node[1]]}
    if kind == "and":
        return {"all": [closed_condition(child) for child in node[1]]}
    if kind == "not":
        return {"not": closed_condition(node[1])}
    if kind == "mi":
        return _blank(node[1])
    if kind == "nmi":
        return _blank(node[1], "ne")
    if kind == "inlist":
        return {"input": _gld(node[1]), "operator": "in", "value": list(node[2])}
    if kind == "notin":
        return {"input": _gld(node[1]), "operator": "not_in",
                "value": list(node[2])}
    if kind == "inrange":
        return {"all": [{"input": _gld(node[1]), "operator": "ge", "value": node[2]},
                        {"input": _gld(node[1]), "operator": "le", "value": node[3]}]}
    left, operator, right = node[1], node[2], node[3]
    if left[0] == "num" and right[0] == "name":
        left, right, operator = right, left, _FLIP[operator]
    if left[0] != "name":
        raise NotTranslatable("a test compares two numbers")
    name = left[1]
    if right[0] == "num":
        number = right[1]
        test = {"input": _gld(name), "operator": _CLOSED[operator], "value": number}
        # A missing value is larger than any number in Stata.
        if operator in (">", ">="):
            return {"any": [test, _blank(name)]}
        return test
    other = right[1]
    pair = {"left": _gld(name), "operator": _CLOSED[operator], "right": _gld(other)}
    if operator in ("==", "!="):
        return pair
    if operator in (">", ">="):
        name, other = other, name
        operator = "<" if operator == ">" else "<="
        pair = {"left": _gld(name), "operator": _CLOSED[operator],
                "right": _gld(other)}
    if operator == "<":
        # x < y in Stata: both known and x < y, or x known and y missing.
        return {"any": [pair, {"all": [_blank(name, "ne"), _blank(other)]}]}
    # x <= y in Stata: both known and x <= y, or y missing.
    return {"any": [pair, _blank(other)]}


# ---------------------------------------------------------------------------
# the lines of a block
# ---------------------------------------------------------------------------


@dataclass
class _Step:
    """One line that changes the variable."""

    number: int
    kind: str           # gen, replace or recode
    value: Any          # a number, a text, a raw name or None (missing)
    value_kind: str     # number, text, name or missing
    test: tuple | None  # the if test
    rules: str = ""     # the rules of a recode


def _value(text: str, line: int) -> tuple[Any, str]:
    text = text.strip()
    if text in (".", '""', "`\"\"'") or re.fullmatch(r"\.[a-z]", text):
        return None, "missing"
    if text.startswith('"') and text.endswith('"') and text.count('"') == 2:
        return text[1:-1], "text"
    if _NUMBER.match(text):
        return _plain(float(text)), "number"
    if re.fullmatch(compare_logic.NAME, text):
        return text, "name"
    raise NotTranslatable(f"line {line} gives a value that is not a number, "
                          "a text or one name")


def _split_if(text: str) -> tuple[str, str | None]:
    """The text before and after a top-level ``if``, outside strings."""
    quoted = False
    depth = 0
    for index, char in enumerate(text):
        if char == '"':
            quoted = not quoted
        elif not quoted and char in "([":
            depth += 1
        elif not quoted and char in ")]":
            depth -= 1
        elif not quoted and depth == 0 and text.startswith("if", index) and (
                index == 0 or not (text[index - 1].isalnum() or text[index - 1] == "_")) \
                and (index + 2 == len(text) or not (text[index + 2].isalnum()
                                                    or text[index + 2] == "_")):
            return text[:index], text[index + 2:]
    return text, None


def _steps(variable: str, lines: Sequence[compare_logic.Line]) -> list[_Step]:
    steps: list[_Step] = []
    for line in lines:
        parsed = compare_logic.parse_line(line)
        code = line.code.strip()
        command = parsed.command
        # A macro expands inside a Stata string too, so a ` or a $ anywhere
        # in the line refuses it.
        if parsed.macros or "`" in code or "$" in code:
            raise NotTranslatable(f"line {line.number} uses a macro")
        if parsed.contexts or code.split(None, 1)[0].rstrip(":").startswith("by"):
            raise NotTranslatable(f"line {line.number} groups the rows (by)")
        if parsed.quiet:
            if command in SKIPPED and not parsed.conditions:
                continue
            raise NotTranslatable(f"line {line.number} uses {command or 'a command'}, "
                                  "which the translator does not read")
        if command in _GENERATE or command == "replace":
            if parsed.target != variable:
                raise NotTranslatable(f"line {line.number} makes another name")
            body = code.split(None, 1)[1] if len(code.split(None, 1)) > 1 else ""
            if body.split(None, 1)[0] in ("byte", "int", "long", "float", "double") \
                    or compare_logic.TYPE_WORD.match(body.split(None, 1)[0]):
                body = body.split(None, 1)[1] if len(body.split(None, 1)) > 1 else ""
            if "," in _split_if(body)[0]:
                raise NotTranslatable(f"line {line.number} has options")
            head, test_text = _split_if(body)
            name, equals, value_text = head.partition("=")
            if not equals or name.strip() != variable:
                raise NotTranslatable(f"line {line.number} is not a plain "
                                      "assignment")
            value, value_kind = _value(value_text, line.number)
            test = parse_test(test_text) if test_text is not None else None
            steps.append(_Step(line.number, "gen" if command in _GENERATE
                               else "replace", value, value_kind, test))
            continue
        if command == "recode":
            body = code.split(None, 1)[1] if len(code.split(None, 1)) > 1 else ""
            if parsed.creates or "," in body or _split_if(body)[1] is not None:
                raise NotTranslatable(f"line {line.number} is a recode with "
                                      "options or a test")
            target, _, rules = body.partition("(")
            if target.strip() != variable:
                raise NotTranslatable(f"line {line.number} recodes another name")
            steps.append(_Step(line.number, "recode", None, "missing", None,
                               rules="(" + rules))
            continue
        raise NotTranslatable(f"line {line.number} uses {command or 'a command'}, "
                              "which the translator does not read")
    return steps


def _recode_rules(text: str, line: int,
                  codes: Sequence[float]) -> list[tuple[list[float], Any]]:
    """The rules of one recode line as (source codes, target). A target of
    None is missing. A range a/b expands to the reference codes in it."""
    rules: list[tuple[list[float], Any]] = []
    rest = text.strip()
    for match in re.finditer(r"\(([^()]*)\)", rest):
        inside = match.group(1)
        if "=" not in inside:
            raise NotTranslatable(f"line {line} has a recode rule with no =")
        source, _, target = inside.partition("=")
        target = target.strip()
        if '"' in target:
            target = target.split('"', 1)[0].strip()
        if target in (".",) or re.fullmatch(r"\.[a-z]", target):
            mapped: Any = None
        elif _NUMBER.match(target):
            mapped = _plain(float(target))
        else:
            raise NotTranslatable(f"line {line} has a recode target that is "
                                  "not a number")
        held: list[float] = []
        for token in source.split():
            if "/" in token:
                low, _, high = token.partition("/")
                if not (_NUMBER.match(low) and _NUMBER.match(high)):
                    raise NotTranslatable(f"line {line} has a recode range "
                                          "with a word")
                held.extend(code for code in codes
                            if float(low) <= code <= float(high))
            elif _NUMBER.match(token):
                held.append(_plain(float(token)))
            else:
                raise NotTranslatable(f"line {line} has a recode rule that "
                                      f"names {token}")
        rules.append((held, mapped))
    if not rules or re.sub(r"\([^()]*\)", "", rest).strip():
        raise NotTranslatable(f"line {line} has a recode part that the "
                              "translator does not read")
    return rules


# ---------------------------------------------------------------------------
# one block
# ---------------------------------------------------------------------------


def translate(variable: str, lines: Sequence[compare_logic.Line],
              later: Sequence[compare_logic.Line], *,
              raw_names: Iterable[str], gld_names: Iterable[str],
              codes_of: Callable[[str], Sequence[float] | None]
              ) -> dict[str, Any]:
    """The draft of one block, or NotTranslatable with the reason.

    ``raw_names`` are the raw columns of the reference files, ``gld_names``
    the GLD variables, and ``codes_of`` gives the sorted codes of a raw
    input in the reference data (None when code cannot list them)."""
    raw = set(raw_names)
    gld = set(gld_names)
    steps = _steps(variable, list(lines) + list(later))
    if not steps or steps[0].kind != "gen":
        raise NotTranslatable("the block does not start with a gen line")
    first, rest = steps[0], steps[1:]
    if any(step.kind == "gen" for step in rest):
        raise NotTranslatable(f"line {rest[0].number} makes the variable again")
    # The clearing lines: a missing value with a test of GLD variables only.
    values: list[_Step] = []
    clearing: list[_Step] = []
    for step in rest:
        names = names_of(step.test) if step.test is not None else set()
        is_clear = step.kind == "replace" and step.value_kind == "missing" \
            and step.test is not None and names and names <= gld - {variable}
        if is_clear:
            clearing.append(step)
            continue
        if clearing:
            raise NotTranslatable(f"line {step.number} gives a value after a "
                                  "line that clears values")
        if variable in names:
            raise NotTranslatable(f"line {step.number} reads the variable itself")
        values.append(step)
    scope, dependencies = _scope(clearing)
    if first.value_kind == "missing" and not values:
        raise NotTranslatable("the reference leaves the variable missing")
    if first.value_kind in ("number", "text"):
        if values or first.test is not None:
            raise NotTranslatable(f"line {first.number} gives a constant with "
                                  "other value lines or a test")
        return _draft("constant", None, scope, dependencies,
                      value=first.value)
    if first.value_kind == "name":
        source = str(first.value)
        if source not in raw:
            raise NotTranslatable(f"line {first.number} copies {source}, which "
                                  "is not a raw column")
        if not values and first.test is None:
            return _draft("copy", source, scope, dependencies)
        if any(step.kind != "recode" for step in values):
            step = next(step for step in values if step.kind != "recode")
            if step.value_kind == "missing":
                raise NotTranslatable(f"line {step.number} clears values with a "
                                      "test that reads a raw column")
            raise NotTranslatable(f"line {step.number} replaces a value that "
                                  "is not missing")
        codes = _codes(source, codes_of)
        mapping: dict[float, Any] = {code: code for code in codes}
        if first.test is not None:
            if names_of(first.test) != {source}:
                raise NotTranslatable(f"line {first.number} has a test of "
                                      "another name")
            for code in codes:
                if not stata_value(first.test, lambda _name, c=code: c):
                    mapping[code] = None
        for step in values:
            rules = _recode_rules(step.rules, step.number, codes)
            for code in codes:
                current = mapping[code]
                if current is None:
                    continue
                for held, target in rules:
                    if any(current == item for item in held):
                        mapping[code] = target
                        break
        return _mapped("recode", source, mapping, scope, dependencies)
    # A chain: gen x = . and replace lines with a test of one raw input.
    if not values:
        raise NotTranslatable("the reference leaves the variable missing")
    sources: set[str] = set()
    for step in values:
        if step.kind != "replace" or step.test is None:
            raise NotTranslatable(f"line {step.number} is not a replace with "
                                  "a test")
        sources |= names_of(step.test)
        if step.value_kind == "name":
            raise NotTranslatable(f"line {step.number} gives the value of a "
                                  "column")
    if len(sources) != 1 or not sources <= raw:
        raise NotTranslatable("the value lines test more than one raw input "
                              "or a name that is not a raw column")
    source = sources.pop()
    kinds = {step.value_kind for step in values if step.value_kind != "missing"}
    if len(kinds) > 1:
        raise NotTranslatable("the value lines give numbers and texts")
    codes = _codes(source, codes_of)
    mapping = {code: None for code in codes}
    for step in values:
        if stata_value(step.test, lambda _name: None):
            raise NotTranslatable(f"line {step.number} gives a value to a "
                                  f"missing {source}")
        for code in codes:
            if stata_value(step.test, lambda _name, c=code: c):
                mapping[code] = step.value
    return _mapped("chain", source, mapping, scope, dependencies)


def _codes(source: str, codes_of: Callable[[str], Sequence[float] | None]
           ) -> list[float]:
    codes = codes_of(source)
    if codes is None:
        raise NotTranslatable(f"code cannot list the codes of {source} in the "
                              "reference data")
    return [_plain(float(code)) for code in codes]


def _scope(clearing: Sequence[_Step]) -> tuple[dict[str, Any], list[str]]:
    """The scope of the clearing lines: a row keeps its value when no
    clearing test is true. The dependencies are the GLD names.

    The clearing tests become one OR of AND terms, and a term that holds
    another term is dropped (the cleanup loop of a do-file often repeats a
    test of the block). The scope is the negation: an AND of OR clauses of
    the opposite Stata comparisons. So the scope has no ``not`` node: the
    Stata form of a ``not`` repeats its child three times, and a nested one
    gave an expression that Stata refuses as too long."""
    if not clearing:
        return {"always": True}, []
    union = ("or", [step.test for step in clearing])
    terms = _absorb(_dnf(_nnf(union)))
    clauses: list[dict[str, Any]] = []
    for term in sorted(terms, key=lambda item: sorted(map(repr, item))):
        opposite = [closed_condition(_nnf(atom, True))
                    for atom in sorted(term, key=repr)]
        clauses.append(_flat("any", opposite))
    names: set[str] = set()
    for step in clearing:
        names |= names_of(step.test)
    return _flat("all", clauses), sorted(names)


def _draft(form: str, source: str | None, scope: dict[str, Any],
           dependencies: list[str], **extra: Any) -> dict[str, Any]:
    return {"form": form, "strategy": STRATEGY_OF[form], "source": source,
            "scope": scope, "dependencies": dependencies, **extra}


def _mapped(form: str, source: str, mapping: Mapping[float, Any],
            scope: dict[str, Any], dependencies: list[str]) -> dict[str, Any]:
    """The mapping rows, grouped by target in code order, and the missing
    codes."""
    rows: dict[Any, list[float]] = {}
    order: list[Any] = []
    missing: list[float] = []
    for code in sorted(mapping):
        target = mapping[code]
        if target is None:
            missing.append(code)
            continue
        key = (type(target).__name__, target)
        if key not in rows:
            rows[key] = []
            order.append(key)
        rows[key].append(code)
    if not order:
        raise NotTranslatable(f"the logic makes every code of {source} missing")
    return _draft(form, source, scope, dependencies,
                  mapping=[{"source_codes": rows[key], "target": key[1]}
                           for key in order],
                  missing_codes=missing)


# ---------------------------------------------------------------------------
# the proposal parts
# ---------------------------------------------------------------------------


def conversion(source_kind: str, target_kind: str) -> str:
    """The conversion of a copy: identity for the same kind, else the
    lossless conversion to the kind of the GLD value."""
    if source_kind == target_kind:
        return "identity"
    return "lossless_string" if target_kind == "string" else "lossless_numeric"


def proposal_parts(variable: str, draft: Mapping[str, Any], *,
                   source_column: str | None, source_kind: str | None,
                   target_kind: str, revisions: Mapping[str, str],
                   reference: str, unmapped: str) -> dict[str, Any]:
    """The parts of a proposal that the draft decides: the construction,
    the sources, the scope, the dependencies and the evidence.

    ``reference`` names the reference lines, for example "the GLD do-file of
    GEO 2023 V03, lines 412 to 418". ``unmapped`` is the unmapped rule of
    the variable (schema_catalog.recode_unmapped_rule). The caller adds the
    frame of the payload (code_built.proposal_frame).

    CHANGED (2026-10-09, compare industry_orig): an industry_orig draft with
    a source column also gives the part "domain". The output schema of
    industry_orig needs it, and the frame has an empty domain, so the gate
    refused every industry_orig draft at validation. The domain names the
    source column of the construction and keeps code 0 as a code. The owner,
    2026-10-09: "Build, push after checks", with the rule of 2026-09-27:
    "Zero is preserved unless cited source documentation identifies it as
    missing". A draft that makes 0 missing or gives 0 another code then
    fails validation, and the variable goes to its agent. The part raises no
    new error, because the gate calls this function outside its try."""
    form = draft["form"]
    explanation = f"Reused from {reference}."
    construction: dict[str, Any] = {"strategy": STRATEGY_OF[form]}
    sources: list[dict[str, Any]] = []
    if form == "constant":
        construction.update(value=draft["value"], context_basis=explanation)
    else:
        if not source_column:
            raise NotTranslatable("the draft has no source column")
        construction["source_id"] = source_column
        sources.append({"id": source_column, "kind": "raw_answer",
                        "missing_codes": list(draft.get("missing_codes") or [])})
    if form == "copy":
        construction["conversion"] = conversion(source_kind or "numeric",
                                                target_kind)
    if form in ("recode", "chain"):
        construction["mapping"] = [
            {"source_codes": list(row["source_codes"]), "target": row["target"],
             "evidence_refs": [EVIDENCE_ID]} for row in draft["mapping"]]
        construction["unmapped"] = unmapped
    construction.update(evidence_refs=[EVIDENCE_ID], explanation=explanation)
    dependencies = list(draft.get("dependencies") or [])
    parts: dict[str, Any] = {
        "construction": construction,
        "sources": sources,
        "scope_applies_if": draft.get("scope") or {"always": True},
        "dependencies": dependencies,
        "dependency_revisions": {name: revisions[name] for name in dependencies},
        "evidence": [{"id": EVIDENCE_ID, "kind": "metadata",
                      "reference": reference, "page": None, "quote": None}],
    }
    if variable.startswith("industry_orig") and "source_id" in construction:
        parts["domain"] = {
            "selected_source_id": construction["source_id"],
            "preserve_original_codes": True,
            "zero_handling": {
                "treatment": "preserve_as_observed_code",
                "evidence_refs": [EVIDENCE_ID],
                "explanation": "The reference keeps each source code, so a "
                               "zero code stays a code."}}
    return parts


def apply_parts(frame: Mapping[str, Any], parts: Mapping[str, Any]
                ) -> dict[str, Any]:
    """The frame of a proposal with the parts of the draft.

    CHANGED (2026-10-09, compare industry_orig): a part "domain" replaces
    the domain of the frame. With no such part, the frame value stays."""
    import copy  # noqa: PLC0415

    proposal = copy.deepcopy(dict(frame))
    proposal["construction"] = parts["construction"]
    proposal["sources"] = parts["sources"]
    proposal["scope"]["applies_if"] = parts["scope_applies_if"]
    proposal["dependencies"] = parts["dependencies"]
    proposal["dependency_revisions"] = parts["dependency_revisions"]
    proposal["evidence"] = parts["evidence"]
    if "domain" in parts:
        proposal["domain"] = copy.deepcopy(parts["domain"])
    return proposal


def reference_text(label: str, version: str, lines: Sequence[int] | None,
                   later: Sequence[int] = ()) -> str:
    """For example "the GLD do-file of GEO 2023 V03, lines 412 to 418"."""
    text = f"the GLD do-file of {label} {version}"
    if lines:
        first, last = lines[0], lines[-1]
        text += f", line {first}" if first == last else f", lines {first} to {last}"
    if later:
        # CHANGED (2026-11-14, card text has no limit): every later line.
        # The text kept the first 4.
        shown = ", ".join(str(number) for number in later)
        text += f" and later line{'s' if len(later) > 1 else ''} {shown}"
    return text
