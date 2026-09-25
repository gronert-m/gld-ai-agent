"""The execution engine of the harmonization block. No model call.

The model reasons, and this engine computes. Every number a variable
card shows comes from here. The deliverable code the agents write is
Stata, so the engine executes the Stata block itself, through a strict
interpreter of a small Stata subset over pandas. The block on the card
is the thing that runs: in Python here, and in real Stata at the step 4
fidelity run.

The subset, and nothing more:

* ``gen [type] NAME = EXPR [if EXPR]`` and
  ``replace NAME = EXPR [if EXPR]``;
* expressions with numbers, strings, variable names, ``+ - * / ^``,
  ``== != > >= < <=``, ``& | !``, parentheses, ``missing`` and ``mi``,
  ``inlist``, ``inrange``, ``cond``, ``int``, ``floor``, ``ceil``,
  ``round``, ``abs``, the dot missing literal and the extended missing
  literals ``.a`` to ``.z``;
* the string tools: ``string(x)`` and ``string(x, "%fmt")`` for the
  plain numeric formats (``%9.0f``, ``%02.0f`` zero padding, ``%9.2f``
  and the ``%9.0g`` family; any other format refuses), ``+`` between
  two string values as concatenation, ``substr(s, start, length)``
  with Stata's 1-based and negative-start rules, ``strlen(s)``,
  ``real(s)`` for finite numeric text (invalid text becomes missing), and
  ``gen str NAME = <string expression>`` (``gen NAME = <string
  expression>`` stores a string too, as Stata infers the type);
* ``tostring NAME, replace`` with Stata's default format. Stata
  leaves the variable numeric when the conversion is not reversible;
  the engine refuses that line instead of running a silent no-op.
  The ``force`` option and the other tostring options refuse;
* ``destring NAME, replace`` for a string containing only finite numeric
  text and empty strings. Empty strings become numeric missing. Any other
  nonempty value refuses the whole line; ``force``, ``ignore()`` and every
  other destring form remain outside the subset;
* ``merge m:1 KEY using "PATH", keep(master match)``, resolved against
  a fixtures folder, a mapping, or the reader's own folder, with the
  crosswalk inventory as an optional allow-list;
* ``label var``, ``label define`` and ``label values``, recorded into
  a labels map with no data effect;
* ``drop NAME`` and ``keep NAME`` for helper columns the block itself
  created.

A line outside the subset is refused with a plain sentence that names
the line. The engine never skips a code line silently. Any command
that drops rows (``drop if``, ``keep if``, ``duplicates``) is refused,
because variable coding must never change the row set. For the same
reason a merge must explicitly request ``keep(master match)``. A
bare merge is refused because Stata would add using-only rows.

Stata semantics exactly, which is the point of the build:

* numeric missing sorts high: ``.`` compares greater than every
  number, and ``.a`` to ``.z`` greater than ``.``; so ``age > 98`` is
  true for a missing age, which is why real do-files write
  ``if age > 98 & age != .``;
* arithmetic on a missing operand yields ``.``; division by zero
  yields ``.``;
* missing is nonzero, so it is TRUE to ``if``, ``&``, ``|``, ``!``
  and ``cond``; ``&`` and ``|`` always return 0 or 1;
* ``inlist`` matches by plain equality, missing included;
  ``inrange`` follows Stata's own ordered missing rules;
* ``==`` between a string and a number is a type error, refused with
  the line named;
* ``gen`` creates and refuses an existing column, as Stata refuses;
  ``replace`` requires the column to exist;
* ``gen`` without a type stores float, as Stata does, so
  ``gen f = 0.1`` and a later ``f == 0.1`` disagree in both engines.

Missing values ride inside the float columns as encoded doubles above
``MAX_NONMISSING``, in Stata's own order. A NaN in an input frame
reads as the dot missing. The frames the engine returns keep that
encoding; ``stats`` and the other measures decode it.

The public surface: ``execute``, ``stats``, ``crosstab``,
``sensitivity``, ``universe_counts``, ``run_coding`` and
``card_numbers``. Everything is pure: no file write, no mutation of
any input frame.
"""
from __future__ import annotations

import math
import re
import sys
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent

# ---------------------------------------------------------------------------
# the missing encoding
# ---------------------------------------------------------------------------

# Stata's largest nonmissing double is about 8.988e307. Every encoded
# missing sits above MAX_NONMISSING, and the extended codes sit above
# the dot, in Stata's own order: number < . < .a < ... < .z.
MAX_NONMISSING = 8.9885e307
DOT = 8.99e307
_EXT_STEP = 1.0e300

_EXT_LETTERS = "abcdefghijklmnopqrstuvwxyz"


def missing_code(token: str) -> float:
    """The encoded value of one missing literal: ".", ".a" ... ".z"."""
    if token == ".":
        return DOT
    return DOT + _EXT_STEP * (_EXT_LETTERS.index(token[1]) + 1)


def missing_token(value: float) -> str:
    """The literal of one encoded missing value: "." or ".a" ... ".z"."""
    if value <= DOT:
        return "."
    k = int(round((value - DOT) / _EXT_STEP))
    return "." + _EXT_LETTERS[min(max(k, 1), 26) - 1]


def _is_missing(arr: np.ndarray) -> np.ndarray:
    return np.isnan(arr) | (arr > MAX_NONMISSING)


class Refusal(Exception):
    """A line the engine refuses, with the line named in the sentence."""

    def __init__(self, sentence: str) -> None:
        super().__init__(sentence)
        self.sentence = sentence


def _refuse(line_no: int, why: str) -> Refusal:
    return Refusal(f"line {line_no}: {why}")


# ---------------------------------------------------------------------------
# the expression tokenizer
# ---------------------------------------------------------------------------

_TWO_CHAR = ("==", "!=", "~=", ">=", "<=")
_ONE_CHAR = "+-*/^><&|!~(),"

_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_NUMBER = re.compile(r"(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")


def _tokenize(text: str, line_no: int) -> list[tuple[str, Any]]:
    """Tokens as (kind, value): num, miss, str, name, op."""
    tokens: list[tuple[str, Any]] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch.isspace():
            i += 1
            continue
        if ch == '"':
            j = text.find('"', i + 1)
            if j < 0:
                raise _refuse(line_no, "a string quote is not closed")
            tokens.append(("str", text[i + 1:j]))
            i = j + 1
            continue
        if ch == ".":
            nxt = text[i + 1] if i + 1 < n else ""
            if nxt.isdigit():
                m = _NUMBER.match(text, i)
                tokens.append(("num", float(m.group())))
                i = m.end()
                continue
            after = text[i + 2] if i + 2 < n else ""
            if nxt in _EXT_LETTERS and not (after.isalnum() or after == "_"):
                tokens.append(("miss", missing_code("." + nxt)))
                i += 2
                continue
            tokens.append(("miss", DOT))
            i += 1
            continue
        if ch.isdigit():
            m = _NUMBER.match(text, i)
            tokens.append(("num", float(m.group())))
            i = m.end()
            continue
        if _NAME.match(ch):
            m = _NAME.match(text, i)
            tokens.append(("name", m.group()))
            i = m.end()
            continue
        two = text[i:i + 2]
        if two in _TWO_CHAR:
            tokens.append(("op", "!=" if two == "~=" else two))
            i += 2
            continue
        if ch in _ONE_CHAR:
            tokens.append(("op", "!" if ch == "~" else ch))
            i += 1
            continue
        raise _refuse(line_no, f"the character {ch!r} is outside the "
                               "engine's Stata subset")
    return tokens


# ---------------------------------------------------------------------------
# the expression parser (Pratt): Stata precedence
# ---------------------------------------------------------------------------

# From loosest to tightest: |, &, comparisons, + -, * /, unary -, ^,
# prefix !. So "a > 98 & a != ." compares first, "-2^2" is -(2^2), and
# "!x == 1" is (!x) == 1.
_INFIX_POWER = {"|": 10, "&": 20,
                "==": 30, "!=": 30, ">": 30, ">=": 30, "<": 30, "<=": 30,
                "+": 40, "-": 40, "*": 50, "/": 50, "^": 70}
_PREFIX_POWER = {"-": 60, "!": 80}

_FUNCTIONS = ("missing", "mi", "inlist", "inrange", "cond", "int",
              "floor", "ceil", "round", "abs", "string", "substr",
              "strlen", "real")


class _Parser:
    def __init__(self, tokens: list, line_no: int) -> None:
        self.tokens = tokens
        self.pos = 0
        self.line_no = line_no

    def peek(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def take(self):
        token = self.peek()
        if token is None:
            raise _refuse(self.line_no, "the expression ends too early")
        self.pos += 1
        return token

    def expect_op(self, op: str) -> None:
        token = self.take()
        if token != ("op", op):
            raise _refuse(self.line_no, f"expected {op!r} in the expression")

    def parse(self, power: int = 0):
        node = self.prefix()
        while True:
            token = self.peek()
            if token is None or token[0] != "op":
                break
            op = token[1]
            if op not in _INFIX_POWER or _INFIX_POWER[op] <= power:
                break
            self.take()
            right = self.parse(_INFIX_POWER[op])
            node = ("binary", op, node, right)
        return node

    def prefix(self):
        kind, value = self.take()
        if kind in ("num", "miss"):
            return ("const", float(value))
        if kind == "str":
            return ("text", value)
        if kind == "name":
            if value in _FUNCTIONS and self.peek() == ("op", "("):
                return self.call(value)
            if self.peek() == ("op", "("):
                raise _refuse(self.line_no,
                              f"the function {value}() is outside the "
                              "engine's Stata subset")
            return ("var", value)
        if kind == "op" and value in _PREFIX_POWER:
            return ("unary", value, self.parse(_PREFIX_POWER[value]))
        if kind == "op" and value == "(":
            node = self.parse(0)
            self.expect_op(")")
            return node
        raise _refuse(self.line_no,
                      f"{value!r} cannot start an expression")

    def call(self, name: str):
        self.expect_op("(")
        args = []
        if self.peek() != ("op", ")"):
            args.append(self.parse(0))
            while self.peek() == ("op", ","):
                self.take()
                args.append(self.parse(0))
        self.expect_op(")")
        return ("call", name, args)


def _parse_expression(text: str, line_no: int):
    parser = _Parser(_tokenize(text, line_no), line_no)
    node = parser.parse(0)
    if parser.peek() is not None:
        left = parser.peek()
        raise _refuse(line_no, f"{left[1]!r} is left over after the "
                               "expression")
    return node


# ---------------------------------------------------------------------------
# the evaluator
# ---------------------------------------------------------------------------


class _Value:
    """One evaluated expression: a full-length numeric or string array."""

    __slots__ = ("kind", "arr")

    def __init__(self, kind: str, arr: np.ndarray) -> None:
        self.kind = kind  # "num" or "str"
        self.arr = arr


def _numeric(value: _Value, line_no: int, what: str) -> np.ndarray:
    if value.kind != "num":
        raise _refuse(line_no, f"{what} needs a number, not a string")
    return value.arr


def _string(value: _Value, line_no: int, what: str) -> np.ndarray:
    if value.kind != "str":
        raise _refuse(line_no, f"{what} needs a string, not a number")
    return value.arr


# The string() and tostring rendering. Real Stata measured every rule
# here (guarded run, 2026-09-24); the agreement test locks them.


def _g_text(v: float, width: int) -> str:
    """One value in Stata's %{width}.0g form.

    Measured in real Stata: string(5) is "5", string(2.5) is "2.5",
    string(0.1) is ".1" (the leading zero drops), string(1/3) is
    ".3333333" (seven digits under width 9), string(1234567) is
    "1234567" but string(12345678) is "1.23e+07" (over width - 2
    digits goes scientific, with width - 7 decimals), string(.) is "."
    and string(.a) is ".a".
    """
    if np.isnan(v):
        return "."
    if _is_missing(np.float64(v)):
        return missing_token(v)
    if v == 0:
        return "0"
    sig_cap = width - 2
    body_cap = width - 1
    sign = "-" if v < 0 else ""
    a = abs(float(v))
    if float(v).is_integer() and a < 10.0 ** sig_cap:
        return sign + str(int(a))
    if a >= 10.0 ** sig_cap:
        # More integer digits than the significant capacity holds:
        # string(12345678) measured "1.23e+07", never "12345680".
        return format(float(v), f".{width - 7}e")
    for sig in range(sig_cap, 0, -1):
        text = np.format_float_positional(a, precision=sig,
                                          unique=False,
                                          fractional=False, trim="-")
        body = text[1:] if text.startswith("0.") else text
        if len(body) > body_cap:
            continue
        # A short fixed form must either carry enough digits or be
        # exact; string(1.234e-7) measured "1.23e-07", not ".0000001".
        if sig >= 3 or float(text) == a:
            return sign + body
        break
    return format(float(v), f".{width - 7}e")


_F_FORMAT = re.compile(r"%(?P<zero>0?)(?P<width>\d+)\.(?P<decimals>\d+)f")
_G_FORMAT = re.compile(r"%(?P<width>\d+)\.0g")
_REAL_TEXT = re.compile(
    r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")


def _format_text(v: float, fmt: str, line_no: int) -> str:
    """One value under one string() format, as real Stata renders it.

    A missing value renders as its own token under every format, as
    measured: string(., "%03.0f") is "." and string(.a, "%03.0f") is
    ".a". The f formats round a half to even, as measured:
    string(2.5, "%9.0f") is "2" and string(3.5, "%9.0f") is "4".
    string() strips the blank padding, so "%9.0f" of 5 is "5"; the
    zero padding stays, so "%03.0f" of 5 is "005" and of -5 is "-05".
    """
    if np.isnan(v):
        return "."
    if _is_missing(np.float64(v)):
        return missing_token(v)
    matched = _F_FORMAT.fullmatch(fmt)
    if matched:
        decimals = int(matched.group("decimals"))
        if matched.group("zero"):
            width = int(matched.group("width"))
            return format(float(v), f"0{width}.{decimals}f")
        return format(float(v), f".{decimals}f")
    matched = _G_FORMAT.fullmatch(fmt)
    if matched:
        return _g_text(float(v), int(matched.group("width")))
    raise _refuse(line_no, f"the format {fmt!r} is outside the "
                           "engine's Stata subset")


def _substr_one(s: str, start: float, length: float) -> str:
    """Stata's substr on one value, every measured corner included.

    1-based; a negative start counts from the end; start 0, a start
    past either end, and a zero or negative length give ""; a length
    past the end clips; a missing start gives "" and a missing length
    reads to the end.
    """
    if _is_missing(np.float64(start)):
        return ""
    n = len(s)
    at = int(np.trunc(start))
    if at == 0:
        return ""
    begin = n + at if at < 0 else at - 1
    if begin < 0 or begin >= n:
        return ""
    if _is_missing(np.float64(length)):
        return s[begin:]
    count = int(np.trunc(length))
    if count <= 0:
        return ""
    return s[begin:begin + count]


def _real_array(values: np.ndarray) -> np.ndarray:
    """Convert string values using the finite numeric part of Stata real().

    Surrounding whitespace is ignored.  Empty strings, malformed text,
    infinities and values beyond Stata's nonmissing numeric range become the
    ordinary dot missing.  Keeping this conversion in one helper lets the
    binding-contract validator compare a string source with the numeric result
    under exactly the same rule the interpreter executed.
    """
    out = np.full(len(values), DOT, dtype=np.float64)
    for at, value in enumerate(values):
        text = str(value).strip()
        if not text or _REAL_TEXT.fullmatch(text) is None:
            continue
        try:
            number = float(text)
        except (OverflowError, ValueError):
            continue
        if math.isfinite(number) and abs(number) <= MAX_NONMISSING:
            out[at] = number
    return out


def _truth(arr: np.ndarray) -> np.ndarray:
    """Stata truth: nonzero is true, and missing is nonzero."""
    return arr != 0.0


def _arith(op: str, a: np.ndarray, b: np.ndarray,
           line_no: int) -> np.ndarray:
    bad = _is_missing(a) | _is_missing(b)
    with np.errstate(all="ignore"):
        if op == "+":
            out = a + b
        elif op == "-":
            out = a - b
        elif op == "*":
            out = a * b
        elif op == "/":
            out = np.divide(a, b, out=np.full_like(a, np.nan),
                            where=b != 0.0)
            bad = bad | (b == 0.0)
        elif op == "^":
            out = np.power(np.abs(a), b) * np.where(
                (a < 0) & (np.mod(b, 2) == 1), -1.0, 1.0)
            bad = bad | ((a < 0) & (np.mod(b, 1) != 0)) \
                | ((a == 0) & (b < 0))
        else:  # pragma: no cover - the parser only sends these five
            raise _refuse(line_no, f"{op} is not an arithmetic operator")
    bad = bad | ~np.isfinite(out) | (np.abs(out) > MAX_NONMISSING)
    out = np.where(bad, DOT, out)
    return out


def _compare(op: str, a: _Value, b: _Value, line_no: int) -> np.ndarray:
    if a.kind != b.kind:
        raise _refuse(line_no, "a string and a number cannot be compared "
                               f"with {op}")
    if a.kind == "str" and op not in ("==", "!="):
        raise _refuse(line_no, f"strings support == and != only, not {op}")
    if op == "==":
        out = a.arr == b.arr
    elif op == "!=":
        out = a.arr != b.arr
    elif op == ">":
        out = a.arr > b.arr
    elif op == ">=":
        out = a.arr >= b.arr
    elif op == "<":
        out = a.arr < b.arr
    else:
        out = a.arr <= b.arr
    return out.astype(np.float64)


def _fn_inrange(z: np.ndarray, a: np.ndarray,
                b: np.ndarray) -> np.ndarray:
    """Stata's inrange with its ordered missing rules."""
    zm, am, bm = _is_missing(z), _is_missing(a), _is_missing(b)
    out = np.select(
        [zm, am & bm, am, bm],
        [0.0, 1.0, (z <= b).astype(np.float64),
         (a <= z).astype(np.float64)],
        default=((a <= z) & (z <= b)).astype(np.float64))
    return out


def _fn_round(x: np.ndarray, unit: np.ndarray) -> np.ndarray:
    """Stata's round: to the nearest unit, a half rounded up.

    The real-Stata agreement test measured the ties: round(2.5) is 3
    and round(-2.5) is -2, so a half rounds up, not away from zero. A
    missing x passes through with its own code; a missing unit gives
    the dot.
    """
    xm = _is_missing(x)
    um = _is_missing(unit)
    with np.errstate(all="ignore"):
        q = np.divide(x, unit, out=np.zeros_like(x), where=unit != 0.0)
        rounded = np.floor(q + 0.5) * unit
    out = np.where(xm, x, rounded)
    out = np.where(um | ((unit == 0.0) & ~xm), DOT, out)
    return out


def _one_argument(name: str, args: list, line_no: int) -> None:
    if len(args) != 1:
        raise _refuse(line_no, f"{name}() takes one argument")


class _Evaluator:
    def __init__(self, columns: dict[str, _Value], nrows: int,
                 line_no: int) -> None:
        self.columns = columns
        self.nrows = nrows
        self.line_no = line_no

    def full(self, value: float) -> np.ndarray:
        return np.full(self.nrows, value, dtype=np.float64)

    def eval(self, node) -> _Value:
        kind = node[0]
        if kind == "const":
            return _Value("num", self.full(node[1]))
        if kind == "text":
            arr = np.empty(self.nrows, dtype=object)
            arr[:] = node[1]
            return _Value("str", arr)
        if kind == "var":
            found = self.columns.get(node[1])
            if found is None:
                raise _refuse(self.line_no,
                              f"the variable {node[1]} does not exist")
            return found
        if kind == "unary":
            return self.unary(node[1], self.eval(node[2]))
        if kind == "binary":
            return self.binary(node[1], node[2], node[3])
        if kind == "call":
            return self.call(node[1], node[2])
        raise _refuse(self.line_no, "the expression cannot be evaluated")

    def unary(self, op: str, value: _Value) -> _Value:
        arr = _numeric(value, self.line_no, f"the operator {op}")
        if op == "-":
            # Negation is arithmetic: the real-Stata agreement test
            # measured that -x on an extended missing gives the dot.
            out = np.where(_is_missing(arr), DOT, -arr)
        else:  # "!": missing is true, so !missing is 0.
            out = (~_truth(arr)).astype(np.float64)
        return _Value("num", out)

    def binary(self, op: str, left_node, right_node) -> _Value:
        left = self.eval(left_node)
        right = self.eval(right_node)
        if op == "+" and left.kind == "str" and right.kind == "str":
            # Concatenation. The missing string is "", so "" + "a" is
            # "a", as real Stata measured.
            out = np.empty(self.nrows, dtype=object)
            for at in range(self.nrows):
                out[at] = left.arr[at] + right.arr[at]
            return _Value("str", out)
        if op in ("+", "-", "*", "/", "^"):
            a = _numeric(left, self.line_no, f"the operator {op}")
            b = _numeric(right, self.line_no, f"the operator {op}")
            return _Value("num", _arith(op, a, b, self.line_no))
        if op in ("&", "|"):
            a = _truth(_numeric(left, self.line_no, f"the operator {op}"))
            b = _truth(_numeric(right, self.line_no, f"the operator {op}"))
            out = (a & b) if op == "&" else (a | b)
            return _Value("num", out.astype(np.float64))
        return _Value("num", _compare(op, left, right, self.line_no))

    def call(self, name: str, arg_nodes: list) -> _Value:
        args = [self.eval(node) for node in arg_nodes]
        line = self.line_no
        if name == "string":
            if len(args) not in (1, 2):
                raise _refuse(line, "string() takes a value and an "
                                    "optional format")
            x = _numeric(args[0], line, "string()")
            if len(args) == 2 and arg_nodes[1][0] != "text":
                raise _refuse(line, "the format of string() must be a "
                                    "quoted literal")
            fmt = arg_nodes[1][1] if len(args) == 2 else None
            out = np.empty(self.nrows, dtype=object)
            for at in range(self.nrows):
                out[at] = (_g_text(x[at], 9) if fmt is None
                           else _format_text(x[at], fmt, line))
            return _Value("str", out)
        if name == "substr":
            if len(args) != 3:
                raise _refuse(line, "substr() takes a string, a start "
                                    "and a length")
            s = _string(args[0], line, "substr()")
            start = _numeric(args[1], line, "substr()")
            length = _numeric(args[2], line, "substr()")
            out = np.empty(self.nrows, dtype=object)
            for at in range(self.nrows):
                out[at] = _substr_one(s[at], start[at], length[at])
            return _Value("str", out)
        if name == "strlen":
            _one_argument("strlen", args, line)
            s = _string(args[0], line, "strlen()")
            return _Value("num", np.array([float(len(text))
                                           for text in s],
                                          dtype=np.float64))
        if name == "real":
            _one_argument("real", args, line)
            s = _string(args[0], line, "real()")
            return _Value("num", _real_array(s))
        if name in ("missing", "mi"):
            if not args:
                raise _refuse(line, f"{name}() takes at least one argument")
            out = np.zeros(self.nrows, dtype=bool)
            for arg in args:
                if arg.kind == "str":
                    out |= (arg.arr == "")
                else:
                    out |= _is_missing(arg.arr)
            return _Value("num", out.astype(np.float64))
        if name == "inlist":
            if len(args) < 2:
                raise _refuse(line, "inlist() takes a value and a list")
            first = args[0]
            out = np.zeros(self.nrows, dtype=bool)
            for arg in args[1:]:
                if arg.kind != first.kind:
                    raise _refuse(line, "a string and a number cannot be "
                                        "compared with inlist()")
                out |= (first.arr == arg.arr)
            return _Value("num", out.astype(np.float64))
        if name == "inrange":
            if len(args) != 3:
                raise _refuse(line, "inrange() takes three arguments")
            z, a, b = (_numeric(v, line, "inrange()") for v in args)
            return _Value("num", _fn_inrange(z, a, b))
        if name == "cond":
            return self.cond(args)
        if name == "round":
            if len(args) not in (1, 2):
                raise _refuse(line, "round() takes one or two arguments")
            x = _numeric(args[0], line, "round()")
            unit = _numeric(args[1], line, "round()") if len(args) == 2 \
                else self.full(1.0)
            return _Value("num", _fn_round(x, unit))
        _one_argument(name, args, line)
        x = _numeric(args[0], line, f"{name}()")
        keep = _is_missing(x)
        if name == "int":
            out = np.trunc(x)
        elif name == "floor":
            out = np.floor(x)
        elif name == "ceil":
            out = np.ceil(x)
        else:  # abs
            out = np.abs(x)
        return _Value("num", np.where(keep, x, out))

    def cond(self, args: list) -> _Value:
        line = self.line_no
        if len(args) not in (3, 4):
            raise _refuse(line, "cond() takes three or four arguments")
        x = _numeric(args[0], line, "cond()")
        a, b = args[1], args[2]
        c = args[3] if len(args) == 4 else a
        kinds = {a.kind, b.kind, c.kind}
        if len(kinds) != 1:
            raise _refuse(line, "the branches of cond() must all be "
                                "numbers or all be strings")
        # Stata: a when x is true, b when x is 0, c when x is missing;
        # with three arguments a missing x returns a, since missing is
        # true.
        miss = _is_missing(x)
        true = _truth(x) & ~miss
        if a.kind == "num":
            out = np.where(miss, c.arr, np.where(true, a.arr, b.arr))
            return _Value("num", out)
        out = np.where(miss, c.arr, np.where(true, a.arr, b.arr))
        return _Value("str", out.astype(object))


# ---------------------------------------------------------------------------
# the frame the interpreter works on
# ---------------------------------------------------------------------------

_INT_RANGES = {"byte": (-127.0, 100.0), "int": (-32767.0, 32740.0),
               "long": (-2147483647.0, 2147483620.0)}
_NUMERIC_TYPES = ("byte", "int", "long", "float", "double")


def _to_value(series: pd.Series) -> _Value:
    """One pandas column as the engine sees it. NaN reads as the dot."""
    if pd.api.types.is_numeric_dtype(series) \
            or pd.api.types.is_bool_dtype(series):
        arr = series.to_numpy(dtype=np.float64, na_value=np.nan, copy=True)
        return _Value("num", np.where(np.isnan(arr), DOT, arr))
    arr = np.empty(len(series), dtype=object)
    arr[:] = ["" if value is None or (isinstance(value, float)
                                      and np.isnan(value))
              else str(value) for value in series.to_numpy(copy=False)]
    return _Value("str", arr)


def _store(arr: np.ndarray, stype: str, line_no: int) -> np.ndarray:
    """One numeric array cast to its Stata storage type.

    The float type rounds through single precision, as Stata's default
    ``gen`` does. The integer types truncate toward zero, and a value
    outside the type's range becomes the dot. Missing values keep
    their own codes.
    """
    miss = _is_missing(arr)
    out = arr.astype(np.float64, copy=True)
    if stype == "float":
        with np.errstate(all="ignore"):
            small = out[~miss].astype(np.float32).astype(np.float64)
        out[~miss] = small
        out[~miss & ~np.isfinite(out)] = DOT
        return out
    if stype in _INT_RANGES:
        low, high = _INT_RANGES[stype]
        trunc = np.trunc(out)
        bad = ~miss & ((trunc < low) | (trunc > high))
        out = np.where(miss, out, trunc)
        out[bad] = DOT
        return out
    return out  # double


class _State:
    """The columns while a block runs, plus what the block did."""

    def __init__(self, frame: pd.DataFrame) -> None:
        self.nrows = len(frame)
        self.order: list[str] = [str(name) for name in frame.columns]
        self.columns: dict[str, _Value] = {
            str(name): _to_value(frame[name]) for name in frame.columns}
        self.types: dict[str, str] = {
            name: ("double" if value.kind == "num" else "str")
            for name, value in self.columns.items()}
        self.created: list[str] = []
        self.changed: list[str] = []
        self.labels: dict[str, Any] = {"variables": {}, "definitions": {},
                                       "values": {}}

    def to_frame(self) -> pd.DataFrame:
        data = {name: self.columns[name].arr for name in self.order}
        return pd.DataFrame(data, copy=True)


# ---------------------------------------------------------------------------
# the command lines
# ---------------------------------------------------------------------------

_GEN_WORDS = {"g", "ge", "gen", "gene", "gener", "genera", "generat",
              "generate"}
_ROW_DROPPERS = {"duplicates": "duplicates can drop rows",
                 "collapse": "collapse rebuilds the rows",
                 "contract": "contract rebuilds the rows"}
_OUTSIDE = {"egen": "egen is outside the engine's Stata subset",
            "bysort": "bysort is outside the engine's Stata subset",
            "by": "by is outside the engine's Stata subset",
            "sort": "sort is outside the engine's Stata subset",
            "recode": "recode is outside the engine's Stata subset"}

_MERGE = re.compile(r"^merge\s+m:1\s+(?P<keys>.+?)\s+using\s+"
                    r"(?P<path>\"[^\"]+\"|\S+)\s*(?:,(?P<options>.*))?$")
_ASSIGN = re.compile(r"^(?P<word>\S+)(?:\s+(?P<type>byte|int|long|float|"
                     r"double|str\d*|strL))?\s+(?P<name>[A-Za-z_]"
                     r"[A-Za-z0-9_]*)\s*=(?P<rest>.*)$")
_TOSTRING = re.compile(r"^tostring\s+(?P<name>[A-Za-z_][A-Za-z0-9_]*)"
                       r"\s*,(?P<options>.*)$")
_DESTRING = re.compile(r"^destring\s+(?P<name>[A-Za-z_][A-Za-z0-9_]*)"
                       r"\s*,(?P<options>.*)$")
_LABEL_VAR = re.compile(r"^label\s+var(?:i|ia|iab|iabl|iable)?\s+"
                        r"(?P<name>\S+)\s+\"(?P<text>[^\"]*)\"\s*$")
_LABEL_DEFINE = re.compile(r"^label\s+def(?:i|in|ine)?\s+(?P<name>\S+)\s+"
                           r"(?P<rest>.+?)\s*(?:,\s*(?P<options>[a-z ]+))?$")
_LABEL_VALUES = re.compile(r"^label\s+val(?:u|ue|ues)?\s+(?P<var>\S+)"
                           r"(?:\s+(?P<label>\S+))?\s*$")
_LABEL_PAIR = re.compile(r"(-?(?:\d+\.?\d*|\.\d+))\s+\"([^\"]*)\"")


def _strip_comment(line: str) -> tuple[str, bool]:
    """The code before any // comment, and whether /// joins the next
    line. Quotes protect both."""
    in_quote = False
    i = 0
    while i < len(line):
        ch = line[i]
        if ch == '"':
            in_quote = not in_quote
        elif not in_quote and line.startswith("//", i) \
                and (i == 0 or line[i - 1].isspace()):
            return line[:i].rstrip(), line.startswith("///", i)
        i += 1
    return line.rstrip(), False


_MARKER = re.compile(r"^\*</?_[^>]*_>\*?\s*$")


def code_lines(block: str | list[str]) -> list[tuple[int, str]]:
    """The code lines of a block, numbered from 1 as given.

    Blank lines, ``*`` comment lines, template marker lines and ``//``
    comments carry no code and are left out. A ``///`` continuation
    joins the next line under the first line's number.
    """
    raw = block.splitlines() if isinstance(block, str) else list(block)
    out: list[tuple[int, str]] = []
    pending: str | None = None
    pending_no = 0
    for no, line in enumerate(raw, start=1):
        stripped = line.strip()
        if "/*" in stripped:
            raise _refuse(no, "block comments are outside the engine's "
                              "Stata subset")
        if pending is None and (not stripped or _MARKER.match(stripped)
                                or stripped.startswith("*")
                                or stripped.startswith("//")):
            continue
        code, joins = _strip_comment(stripped)
        if pending is not None:
            code = pending + " " + code
            no = pending_no
            pending = None
        if joins:
            pending = code
            pending_no = no
            continue
        if code:
            out.append((no, code))
    if pending is not None:
        out.append((pending_no, pending))
    return out


def _split_if(tokens_text: str, line_no: int) -> tuple[str, str | None]:
    """The expression and the if-qualifier of one assignment tail."""
    depth = 0
    in_quote = False
    i = 0
    while i < len(tokens_text):
        ch = tokens_text[i]
        if ch == '"':
            in_quote = not in_quote
        elif not in_quote and ch == "(":
            depth += 1
        elif not in_quote and ch == ")":
            depth -= 1
        elif not in_quote and depth == 0 and tokens_text.startswith("if", i):
            before = tokens_text[i - 1] if i else " "
            after = tokens_text[i + 2] if i + 2 < len(tokens_text) else " "
            if before.isspace() and (after.isspace() or after == "("):
                return tokens_text[:i].strip(), tokens_text[i + 2:].strip()
        i += 1
    if in_quote:
        raise _refuse(line_no, "a string quote is not closed")
    return tokens_text.strip(), None


def _if_mask(state: _State, if_text: str | None,
             line_no: int) -> np.ndarray | None:
    if if_text is None:
        return None
    if not if_text:
        raise _refuse(line_no, "the if qualifier has no expression")
    node = _parse_expression(if_text, line_no)
    value = _Evaluator(state.columns, state.nrows, line_no).eval(node)
    arr = _numeric(value, line_no, "the if qualifier")
    # Stata truth: a row qualifies when the expression is nonzero, and
    # missing is nonzero.
    return _truth(arr)


class Interpreter:
    """Runs one Stata block against one frame. See the module docstring
    for the subset and the semantics.

    ``using`` resolves a merge path: a mapping from a file name to a
    frame, a folder of .dta files, or a callable from a name to a
    frame. ``inventory`` is an optional allow-list of file names, for
    example the names in crosswalks.json; a merge outside it is
    refused.
    """

    def __init__(self, using: Any = None,
                 inventory: list[str] | None = None) -> None:
        self.using = using
        self.inventory = ([str(name) for name in inventory]
                          if inventory is not None else None)

    # -- one whole block ----------------------------------------------------

    def execute(self, frame: pd.DataFrame,
                block: str | list[str]) -> dict[str, Any]:
        """Run the block on a copy. Returns the frame, the created and
        changed column names, and the labels map. Raises Refusal."""
        state = _State(frame)
        for line_no, code in code_lines(block):
            self._one_line(state, line_no, code)
        return {"frame": state.to_frame(),
                "columns_created": list(state.created),
                "columns_changed": list(state.changed),
                "labels": state.labels}

    # -- one line -----------------------------------------------------------

    def _one_line(self, state: _State, line_no: int, code: str) -> None:
        word = code.split(None, 1)[0].lower()
        if word in _GEN_WORDS:
            self._assign(state, line_no, code, replace=False)
        elif word == "replace":
            self._assign(state, line_no, code, replace=True)
        elif word == "merge":
            self._merge(state, line_no, code)
        elif word == "tostring":
            self._tostring(state, line_no, code)
        elif word == "destring":
            self._destring(state, line_no, code)
        elif word == "label":
            self._label(state, line_no, code)
        elif word in ("drop", "keep"):
            self._drop_keep(state, line_no, code, word)
        elif word in _ROW_DROPPERS:
            raise _refuse(line_no, f"{code!r}: {_ROW_DROPPERS[word]}, and "
                          "variable coding must never change the row set")
        elif word in _OUTSIDE:
            raise _refuse(line_no, f"{code!r}: {_OUTSIDE[word]}")
        else:
            raise _refuse(line_no, f"{code!r}: the command {word!r} is "
                          "outside the engine's Stata subset")

    # -- gen and replace ----------------------------------------------------

    def _assign(self, state: _State, line_no: int, code: str,
                replace: bool) -> None:
        matched = _ASSIGN.match(code)
        if not matched:
            what = "replace" if replace else "gen"
            raise _refuse(line_no, f"{code!r} is not a {what} the engine "
                          "can read: the form is "
                          f"{what} [type] NAME = EXPR [if EXPR]")
        stype = matched.group("type")
        name = matched.group("name")
        expr_text, if_text = _split_if(matched.group("rest"), line_no)
        if not expr_text:
            raise _refuse(line_no, "the assignment has no expression")
        if replace and stype:
            raise _refuse(line_no, "replace takes no storage type")
        if replace and name not in state.columns:
            raise _refuse(line_no, f"the variable {name} does not exist, "
                          "so replace cannot change it")
        if not replace and name in state.columns:
            raise _refuse(line_no, f"the variable {name} is already "
                          "defined, as Stata refuses")
        node = _parse_expression(expr_text, line_no)
        value = _Evaluator(state.columns, state.nrows, line_no).eval(node)
        mask = _if_mask(state, if_text, line_no)

        if replace:
            self._replace(state, line_no, name, value, mask)
            return
        if stype is None:
            stype = "float" if value.kind == "num" else "str"
        if stype.startswith("str") and value.kind != "str":
            raise _refuse(line_no, f"the type {stype} cannot hold a number")
        if not stype.startswith("str") and value.kind == "str":
            raise _refuse(line_no, f"the type {stype} cannot hold a string")
        if value.kind == "num":
            arr = _store(value.arr, stype, line_no)
            if mask is not None:
                arr = np.where(mask, arr, DOT)
            state.columns[name] = _Value("num", arr)
            state.types[name] = stype
        else:
            arr = value.arr.copy()
            if mask is not None:
                arr = np.where(mask, arr, "").astype(object)
            state.columns[name] = _Value("str", arr)
            state.types[name] = "str"
        state.order.append(name)
        state.created.append(name)

    def _replace(self, state: _State, line_no: int, name: str,
                 value: _Value, mask: np.ndarray | None) -> None:
        old = state.columns[name]
        if old.kind != value.kind:
            raise _refuse(line_no, f"the variable {name} holds a "
                          f"{'string' if old.kind == 'str' else 'number'}, "
                          "and replace cannot change its type")
        stype = state.types.get(name, "double")
        if value.kind == "num":
            # Stata promotes an integer column when the new value does
            # not fit it.
            if stype in _INT_RANGES:
                candidate = value.arr[~_is_missing(value.arr)]
                low, high = _INT_RANGES[stype]
                if candidate.size and (np.any(np.mod(candidate, 1) != 0)
                                       or np.any(candidate < low)
                                       or np.any(candidate > high)):
                    stype = "float"
                    state.types[name] = stype
            arr = _store(value.arr, stype, line_no)
            out = old.arr.copy() if mask is not None else arr
            if mask is not None:
                out[mask] = arr[mask]
        else:
            out = old.arr.copy()
            where = mask if mask is not None else np.ones(state.nrows,
                                                          dtype=bool)
            out[where] = value.arr[where]
        state.columns[name] = _Value(value.kind, out)
        if name not in state.changed:
            state.changed.append(name)

    # -- tostring -----------------------------------------------------------

    def _tostring(self, state: _State, line_no: int, code: str) -> None:
        """``tostring NAME, replace`` with Stata's default format.

        Real Stata converts a value with its default tostring format
        and refuses the whole variable, with "cannot be converted
        reversibly; no replace", when reading the text back does not
        give the stored value. Stata then continues past the line as a
        no-op. The engine never runs a line as a silent no-op, so it
        refuses that line instead. The measured default rendering is
        the %12.0g family: "5", "-5", "2.5", and a missing value as
        its own token, "." or ".b".
        """
        matched = _TOSTRING.match(code)
        if not matched:
            raise _refuse(line_no, f"{code!r} is not a tostring the "
                          "engine can read: the form is "
                          "tostring NAME, replace")
        name = matched.group("name")
        options = matched.group("options").split()
        if options != ["replace"]:
            for option in options:
                if option == "replace":
                    continue
                if option == "force":
                    raise _refuse(line_no, "the tostring force option "
                                  "discards information, and the "
                                  "engine's Stata subset refuses it")
                raise _refuse(line_no, f"the tostring option "
                              f"{option!r} is outside the engine's "
                              "Stata subset")
            raise _refuse(line_no, "tostring needs the replace option "
                          "in the engine's Stata subset")
        found = state.columns.get(name)
        if found is None:
            raise _refuse(line_no, f"the variable {name} does not "
                          "exist")
        if found.kind == "str":
            raise _refuse(line_no, f"the variable {name} already "
                          "holds strings, so tostring changes nothing")
        out = np.empty(state.nrows, dtype=object)
        for at in range(state.nrows):
            v = float(found.arr[at])
            text = _g_text(v, 12)
            if not _is_missing(np.float64(v)) and float(text) != v:
                raise _refuse(line_no, f"tostring cannot convert "
                              f"{name} reversibly, as Stata refuses "
                              "without force")
            out[at] = text
        state.columns[name] = _Value("str", out)
        state.types[name] = "str"
        if name not in state.changed:
            state.changed.append(name)

    # -- destring -----------------------------------------------------------

    def _destring(self, state: _State, line_no: int, code: str) -> None:
        """``destring NAME, replace`` without information-discarding options.

        This is the storage conversion needed when an exact numeric source is
        physically stored as text.  Unlike Stata's optional ``force`` and
        ``ignore()`` paths, every nonempty source value must already be finite
        numeric text under the same rule as ``real()``.
        """
        matched = _DESTRING.match(code)
        if not matched:
            raise _refuse(line_no, f"{code!r} is not a destring the engine "
                          "can read: the form is destring NAME, replace")
        name = matched.group("name")
        options = matched.group("options").split()
        if options != ["replace"]:
            raise _refuse(line_no, "destring supports only the bare replace "
                          "option; force, ignore() and other options can "
                          "discard information")
        value = state.columns.get(name)
        if value is None:
            raise _refuse(line_no, f"the variable {name} does not exist")
        if value.kind != "str":
            raise _refuse(line_no, f"the variable {name} is already numeric, "
                          "so destring cannot change it")

        converted = _real_array(value.arr)
        nonempty = value.arr != ""
        invalid = nonempty & _is_missing(converted)
        if bool(np.any(invalid)):
            raise _refuse(
                line_no,
                f"the variable {name} contains {int(np.sum(invalid))} "
                "nonempty value(s) that are not finite numeric text")
        state.columns[name] = _Value("num", converted)
        state.types[name] = "double"
        if name not in state.changed:
            state.changed.append(name)

    # -- merge --------------------------------------------------------------

    def _merge(self, state: _State, line_no: int, code: str) -> None:
        matched = _MERGE.match(code)
        if not matched:
            raise _refuse(line_no, f"{code!r} is not a merge the engine "
                          "can read: the form is merge m:1 KEY using "
                          '"PATH"')
        keys = matched.group("keys").split()
        path_text = matched.group("path").strip('"')
        nogen = False
        preserves_rows = False
        for option in re.findall(r"keep\([^)]*\)|\S+",
                                 (matched.group("options") or "").lower()):
            if option in ("nogen", "nogenerate"):
                nogen = True
            elif re.fullmatch(r"keep\(\s*(?:master\s+match|match\s+master)"
                              r"\s*\)", option):
                preserves_rows = True
            else:
                raise _refuse(line_no, f"the merge option {option!r} is "
                              "outside the engine's Stata subset")
        if not preserves_rows:
            raise _refuse(line_no, "merge must explicitly include "
                          "keep(master match) to preserve the row set; "
                          "a bare Stata merge adds using-only rows")
        using_frame = self._resolve_using(path_text, line_no)
        using_state = _State(using_frame)
        for key in keys:
            if key not in state.columns:
                raise _refuse(line_no, f"the merge key {key} does not "
                              "exist in the data")
            if key not in using_state.columns:
                raise _refuse(line_no, f"the merge key {key} does not "
                              f"exist in the using file {path_text}")
            if state.columns[key].kind != using_state.columns[key].kind:
                raise _refuse(line_no, f"the merge key {key} is a "
                              "string on one side and a number on the "
                              "other")

        def key_rows(a_state: _State):
            return list(zip(*[map(_key_part, a_state.columns[key].arr)
                              for key in keys]))

        using_keys = key_rows(using_state)
        seen: dict[tuple, int] = {}
        duplicated = 0
        for row_key in using_keys:
            seen[row_key] = seen.get(row_key, 0) + 1
        for count in seen.values():
            if count > 1:
                duplicated += count
        if duplicated:
            raise _refuse(line_no, "the using side of the merge is not "
                          f"unique on {' '.join(keys)}: {duplicated} of "
                          f"{len(using_keys)} rows share a key value "
                          f"with another row, over "
                          f"{sum(1 for c in seen.values() if c > 1)} "
                          "duplicated key value(s)")
        index = {row_key: at for at, row_key in enumerate(using_keys)}
        master_keys = key_rows(state)
        where = np.array([index.get(row_key, -1)
                          for row_key in master_keys], dtype=np.int64)
        matched_mask = where >= 0
        brought = []
        for name in using_state.order:
            if name in keys:
                continue
            if name in state.columns:
                continue  # Stata keeps the master's column
            value = using_state.columns[name]
            if value.kind == "num":
                arr = np.full(state.nrows, DOT, dtype=np.float64)
                arr[matched_mask] = value.arr[where[matched_mask]]
            else:
                arr = np.empty(state.nrows, dtype=object)
                arr[:] = ""
                arr[matched_mask] = value.arr[where[matched_mask]]
            state.columns[name] = _Value(value.kind, arr)
            state.types[name] = using_state.types.get(name, "double")
            state.order.append(name)
            state.created.append(name)
            brought.append(name)
        if not nogen:
            if "_merge" in state.columns:
                raise _refuse(line_no, "the variable _merge is already "
                              "defined, as Stata refuses")
            arr = np.where(matched_mask, 3.0, 1.0)
            state.columns["_merge"] = _Value("num", arr)
            state.types["_merge"] = "byte"
            state.order.append("_merge")
            state.created.append("_merge")
        # The row set never changes: a using-only row is not added, as
        # keep(master match) spells in Stata.

    def _resolve_using(self, path_text: str, line_no: int) -> pd.DataFrame:
        base = re.split(r"[\\/]", path_text)[-1]
        if not base.lower().endswith(".dta"):
            base += ".dta"
        if self.inventory is not None and base not in self.inventory \
                and path_text not in self.inventory:
            raise _refuse(line_no, f"the using file {base} is not in the "
                          "crosswalk inventory")
        using = self.using
        if using is None:
            raise _refuse(line_no, "no fixtures folder, mapping or reader "
                          "was given to resolve the using file "
                          f"{base}")
        if isinstance(using, dict):
            for name in (path_text, base, base[:-4]):
                if name in using:
                    frame = using[name]
                    return frame.copy() if isinstance(frame, pd.DataFrame) \
                        else pd.DataFrame(frame)
            raise _refuse(line_no, f"the using file {base} is not in the "
                          "given mapping")
        if isinstance(using, (str, Path)):
            path = Path(using) / base
            if not path.is_file():
                raise _refuse(line_no, f"the using file {base} is not in "
                              f"the folder {using}")
            frame, _meta = _read_dta(path)
            return frame
        try:
            frame = using(base)
        except FileNotFoundError as exc:
            raise _refuse(line_no, f"the using file {base} cannot be "
                          f"read: {exc}") from exc
        if frame is None:
            raise _refuse(line_no, f"the using file {base} cannot be "
                          "resolved")
        return frame.copy()

    # -- labels -------------------------------------------------------------

    def _label(self, state: _State, line_no: int, code: str) -> None:
        matched = _LABEL_VAR.match(code)
        if matched:
            state.labels["variables"][matched.group("name")] = \
                matched.group("text")
            return
        matched = _LABEL_DEFINE.match(code)
        if matched:
            name = matched.group("name")
            options = {word for word
                       in (matched.group("options") or "").split()}
            pairs = {code_key: text for code_key, text
                     in _LABEL_PAIR.findall(matched.group("rest"))}
            if not pairs:
                raise _refuse(line_no, "label define needs code and text "
                              "pairs, as in: label define name 1 \"one\"")
            existing = state.labels["definitions"].get(name)
            if existing is not None and not (options & {"replace", "modify",
                                                        "add"}):
                raise _refuse(line_no, f"the label {name} is already "
                              "defined, as Stata refuses without replace, "
                              "modify or add")
            if existing is not None and options & {"modify", "add"}:
                merged = dict(existing)
                merged.update(pairs)
                pairs = merged
            state.labels["definitions"][name] = pairs
            return
        matched = _LABEL_VALUES.match(code)
        if matched:
            label = matched.group("label")
            if label in (None, "."):
                state.labels["values"].pop(matched.group("var"), None)
            else:
                state.labels["values"][matched.group("var")] = label
            return
        raise _refuse(line_no, f"{code!r} is not a label var, label "
                      "define or label values line the engine can read")

    # -- drop and keep ------------------------------------------------------

    def _drop_keep(self, state: _State, line_no: int, code: str,
                   word: str) -> None:
        rest = code.split(None, 1)[1] if len(code.split(None, 1)) > 1 else ""
        names = rest.split()
        if not names:
            raise _refuse(line_no, f"{word} names no column")
        if names[0].lower() == "if" or (len(names) > 1
                                        and names[1].lower() == "if"):
            raise _refuse(line_no, f"{code!r} drops or keeps rows, and "
                          "variable coding must never change the row set")
        for name in names:
            if name not in state.columns:
                raise _refuse(line_no, f"the variable {name} does not "
                              "exist")
        created = set(state.created)
        if word == "drop":
            outside = [name for name in names if name not in created]
            if outside:
                raise _refuse(line_no, "drop may remove only helper "
                              "columns this block created, not "
                              + ", ".join(outside))
            removed = set(names)
        else:
            removed = set(state.order) - set(names)
            outside = sorted(name for name in removed
                             if name not in created)
            if outside:
                raise _refuse(line_no, "keep would remove columns of the "
                              "data, not only helper columns this block "
                              "created: " + ", ".join(outside))
        for name in removed:
            state.columns.pop(name, None)
            state.types.pop(name, None)
            state.order.remove(name)
            if name in state.created:
                state.created.remove(name)
            if name in state.changed:
                state.changed.remove(name)


def _key_part(value: Any):
    """One key cell as a hashable, with every missing code distinct."""
    if isinstance(value, float) and _is_missing(np.float64(value)):
        return ("miss", missing_token(value))
    return value


def _read_dta(path: Path):
    """(frame, metadata) through the profiler's own reader, as
    key_tools reads a dataset."""
    assembly = str(HERE.parent / "assembly")
    if assembly not in sys.path:
        sys.path.insert(0, assembly)
    import key_tools  # noqa: PLC0415

    return key_tools._read_dta(Path(path))


def execute(frame: pd.DataFrame, block: str | list[str], *,
            using: Any = None,
            inventory: list[str] | None = None) -> dict[str, Any]:
    """Run one Stata block on a copy of the frame. Raises Refusal."""
    return Interpreter(using=using, inventory=inventory) \
        .execute(frame, block)


# ---------------------------------------------------------------------------
# the statistics
# ---------------------------------------------------------------------------


def _code_text(value: float) -> str:
    """One code as the card writes it: whole numbers without a point."""
    if isinstance(value, str):
        return value
    v = float(value)
    if _is_missing(np.float64(v)):
        return missing_token(v)
    if v.is_integer():
        return str(int(v))
    return format(v, ".17g")


def _label_map(labels: Any, variable: str) -> dict[str, str]:
    """The {code text: label text} map for one variable.

    ``labels`` is the interpreter's labels map, a plain
    {code: text} mapping, or None.
    """
    if not labels:
        return {}
    if "definitions" in labels and "values" in labels:
        name = labels.get("values", {}).get(variable)
        found = labels.get("definitions", {}).get(name, {}) if name else {}
        out = {}
        for code, text in found.items():
            try:
                key = _code_text(float(code))
            except (TypeError, ValueError):
                key = str(code)
            out[key] = str(text)
        return out
    return {str(code): str(text) for code, text in labels.items()}


def _weights(frame: pd.DataFrame, weight: str | None,
             nrows: int) -> tuple[np.ndarray, np.ndarray]:
    """(weight values, usable-row mask). A missing weight leaves the
    row out, as Stata's weights do."""
    if weight is None:
        return np.ones(nrows, dtype=np.float64), np.ones(nrows, dtype=bool)
    if weight not in frame.columns:
        raise Refusal(f"the weight column {weight} does not exist")
    value = _to_value(frame[weight])
    if value.kind != "num":
        raise Refusal(f"the weight column {weight} is a string")
    present = ~_is_missing(value.arr)
    if np.any(present & (value.arr < 0)):
        raise Refusal(f"the weight column {weight} contains negative weights")
    usable = present & (value.arr > 0)
    w = np.where(usable, value.arr, 0.0)
    return w, usable


def stats(frame: pd.DataFrame, variable: str, weight: str | None = None,
          labels: Any = None,
          categorical: bool | None = None) -> dict[str, Any]:
    """The numbers of one variable, for the card's NUMBERS block.

    ``n`` and ``missing`` count rows, or sum the weights when a weight
    column is given, and the result says which in ``weighted``.
    ``missing_codes`` splits the missing count over the dot and the
    extended codes. A categorical gets ``by_category`` (code text to
    count) and ``labels`` joined from the labels map; a numeric gets
    ``min``, ``max`` and ``mean``. Without ``categorical`` the
    variable is categorical when the labels map attaches value labels
    to it; a string variable always is.
    """
    if variable not in frame.columns:
        raise Refusal(f"the variable {variable} does not exist")
    value = _to_value(frame[variable])
    label_texts = _label_map(labels, variable)
    if categorical is None:
        categorical = value.kind == "str" or bool(label_texts)
    if value.kind == "str":
        categorical = True
    w, usable = _weights(frame, weight, len(frame))

    if value.kind == "num":
        miss = _is_missing(value.arr)
    else:
        miss = np.array([text == "" for text in value.arr], dtype=bool)
    n = float(np.sum(w[usable & ~miss]))
    missing_total = float(np.sum(w[usable & miss]))
    out: dict[str, Any] = {
        "variable": variable,
        "kind": "numeric" if value.kind == "num" else "string",
        "rows": len(frame),
        "weighted": weight is not None,
        "weight": weight,
        "n": n if weight is not None else int(round(n)),
        "missing": (missing_total if weight is not None
                    else int(round(missing_total))),
        "missing_codes": {},
    }
    if value.kind == "num":
        codes: dict[str, float] = {}
        for at in np.flatnonzero(usable & miss):
            token = missing_token(value.arr[at])
            codes[token] = codes.get(token, 0.0) + w[at]
        out["missing_codes"] = {token: (count if weight is not None
                                        else int(round(count)))
                                for token, count in sorted(codes.items())}
    elif missing_total:
        out["missing_codes"] = {"": out["missing"]}

    if categorical:
        counts: dict[str, float] = {}
        for at in np.flatnonzero(usable & ~miss):
            key = _code_text(value.arr[at])
            counts[key] = counts.get(key, 0.0) + w[at]
        out["by_category"] = {
            key: (count if weight is not None else int(round(count)))
            for key, count in sorted(
                counts.items(),
                key=lambda item: (len(item[0]), item[0]))}
        out["labels"] = {key: label_texts[key] for key in out["by_category"]
                         if key in label_texts}
    if value.kind == "num" and not categorical:
        keep = usable & ~miss
        held = value.arr[keep]
        if held.size:
            out["min"] = float(np.min(held))
            out["max"] = float(np.max(held))
            total_w = float(np.sum(w[keep]))
            out["mean"] = (float(np.sum(held * w[keep])) / total_w
                           if total_w else None)
        else:
            out["min"] = out["max"] = out["mean"] = None
    return out


def engine_numbers(found: dict[str, Any]) -> dict[str, Any]:
    """Unweighted output statistics, never source-response counts.

    Weighted ``stats`` counts are sums of weights, not row counts.
    Call ``card_numbers(weight=...)`` to add weighted summaries without
    changing the meaning of n, missing, or categories.
    """
    if found.get("weighted"):
        raise Refusal("engine_numbers requires unweighted statistics; "
                      "use card_numbers(weight=...) for weighted summaries")
    out: dict[str, Any] = {
        "statistics_version": 2,
        "kind": found["kind"],
        "scope": "all_assembled_rows",
        "rows": int(found["rows"]),
        "n": int(round(found["n"])),
        "missing": int(round(found["missing"])),
        "by_category": {key: int(round(count)) for key, count
                        in (found.get("by_category") or {}).items()},
        "missing_codes": dict(found["missing_codes"]),
    }
    if "min" in found:
        out["min"] = found["min"]
        out["max"] = found["max"]
        out["mean"] = found["mean"]
    return out


# ---------------------------------------------------------------------------
# the comparisons the duties need
# ---------------------------------------------------------------------------


def crosstab(frame: pd.DataFrame, a: str, b: str) -> dict[str, Any]:
    """The cross table of two codings, for the B1 provided-versus-
    rebuilt duty and the I twins duty.

    ``table`` counts every observed pair, missing shown as its own
    token. ``agreement_share`` is the equal share of the rows where
    both sides are nonmissing, and ``who_differs`` lists the
    disagreeing cells of those rows, biggest first.
    """
    for name in (a, b):
        if name not in frame.columns:
            raise Refusal(f"the variable {name} does not exist")
    va, vb = _to_value(frame[a]), _to_value(frame[b])
    if va.kind != vb.kind:
        raise Refusal(f"{a} and {b} cannot cross: one is a string and "
                      "the other a number")

    def cell(value_holder: _Value, at: int) -> str:
        raw = value_holder.arr[at]
        if value_holder.kind == "str":
            return str(raw)
        return _code_text(raw)

    def is_miss(value_holder: _Value) -> np.ndarray:
        if value_holder.kind == "num":
            return _is_missing(value_holder.arr)
        return np.array([text == "" for text in value_holder.arr],
                        dtype=bool)

    table: dict[str, dict[str, int]] = {}
    for at in range(len(frame)):
        ka, kb = cell(va, at), cell(vb, at)
        table.setdefault(ka, {})
        table[ka][kb] = table[ka].get(kb, 0) + 1
    both = ~is_miss(va) & ~is_miss(vb)
    equal = both & (va.arr == vb.arr)
    who_differs = []
    for at in np.flatnonzero(both & ~equal):
        ka, kb = cell(va, at), cell(vb, at)
        for entry in who_differs:
            if entry[a] == ka and entry[b] == kb:
                entry["rows"] += 1
                break
        else:
            who_differs.append({a: ka, b: kb, "rows": 1})
    who_differs.sort(key=lambda entry: (-entry["rows"], entry[a], entry[b]))
    both_n = int(np.sum(both))
    return {"a": a, "b": b, "rows": int(len(frame)), "table": table,
            "both_nonmissing": both_n, "equal_rows": int(np.sum(equal)),
            "agreement_share": (float(np.sum(equal)) / both_n
                                if both_n else None),
            "who_differs": who_differs}


DEFAULT_TOP_FACTOR = 1.5
_POINTS = ("lower", "midpoint", "upper")


def sensitivity(frame: pd.DataFrame, bracket_column: str,
                brackets: dict, rules: dict | None = None,
                weight: str | None = None) -> dict[str, Any]:
    """The imputation duty's three-point sensitivity.

    ``brackets`` maps a bracket code to [low, high], with a null high
    on the top bracket. ``rules`` may set ``top_factor``, the "factor
    x lower bound" rule of the top bracket; the three point choices
    are always lower, midpoint and upper. The statistic is the mean,
    weighted when a weight column is given. The result fits the
    imputation transform's sensitivity and top_bracket details.
    """
    if bracket_column not in frame.columns:
        raise Refusal(f"the variable {bracket_column} does not exist")
    rules = rules or {}
    factor = float(rules.get("top_factor", DEFAULT_TOP_FACTOR))
    rounding = str(rules.get("rounding") or "none")
    if rounding not in ("none", "floor_if_fractional"):
        raise Refusal(f"unknown imputation rounding rule {rounding}")
    value = _to_value(frame[bracket_column])
    if value.kind != "num":
        raise Refusal(f"the bracket column {bracket_column} is a string")
    bounds: dict[str, tuple[float, float | None]] = {}
    for code, pair in brackets.items():
        low, high = pair[0], pair[1]
        bounds[_code_text(float(code)) if not isinstance(code, str)
               else str(code)] = (float(low),
                                  None if high is None else float(high))
    w, usable = _weights(frame, weight, len(frame))
    rows = []
    top_weight = 0.0
    in_weight = 0.0
    for at in np.flatnonzero(usable & ~_is_missing(value.arr)):
        key = _code_text(value.arr[at])
        pair = bounds.get(key)
        if pair is None:
            continue
        rows.append((pair, w[at]))
        in_weight += w[at]
        if pair[1] is None:
            top_weight += w[at]

    def mean_under(point: str) -> float | None:
        total = 0.0
        total_w = 0.0
        for (low, high), row_w in rows:
            if high is None:
                chosen = factor * low
            elif point == "lower":
                chosen = low
            elif point == "upper":
                chosen = high
            else:
                chosen = (low + high) / 2.0
                if rounding == "floor_if_fractional":
                    chosen = math.floor(chosen)
            total += chosen * row_w
            total_w += row_w
        return total / total_w if total_w else None

    return {"statistic": "mean",
            "lower": mean_under("lower"),
            "midpoint": mean_under("midpoint"),
            "upper": mean_under("upper"),
            "top_bracket": {"rule": f"{factor:g} x lower bound",
                            "factor": factor,
                            "share": (top_weight / in_weight
                                      if in_weight else None)},
            "weighted": weight is not None,
            "rows": len(rows)}


def universe_counts(frame: pd.DataFrame, universe_expr: str,
                    variable: str) -> dict[str, Any]:
    """How the rows and the variable's missingness split across the
    universe line. The expression runs through the same interpreter,
    with Stata truth: nonzero qualifies, and missing is nonzero."""
    if variable not in frame.columns:
        raise Refusal(f"the variable {variable} does not exist")
    state = _State(frame)
    mask = _if_mask(state, str(universe_expr), 1)
    value = _to_value(frame[variable])
    if value.kind == "num":
        miss = _is_missing(value.arr)
    else:
        miss = np.array([text == "" for text in value.arr], dtype=bool)

    def side(inside: np.ndarray) -> dict[str, int]:
        return {"rows": int(np.sum(inside)),
                "missing": int(np.sum(inside & miss)),
                "nonmissing": int(np.sum(inside & ~miss))}

    return {"universe": str(universe_expr), "variable": variable,
            "inside": side(mask), "outside": side(~mask)}


# ---------------------------------------------------------------------------
# the run wrapper
# ---------------------------------------------------------------------------


def run_coding(reader: Any, dataset: str, stata_block: str | list[str], *,
               weight: str | None = None, using: Any = None,
               inventory: list[str] | None = None) -> dict[str, Any]:
    """Run one candidate coding against one dataset of the reader.

    The block runs on a copy; no file is written and the reader's
    cached frame never changes. ``using`` defaults to the reader
    itself, so a merge resolves against the survey's own folder. The
    result carries columns_created, columns_changed, labels, stats
    (one entry per created column), the columns frame (the created and
    changed columns, missing encoded), and refusal: None on success,
    or the plain sentence that names the refused line.
    """
    frame = reader.frame(dataset)
    if using is None:
        def using(name: str):
            return reader.frame(name)
    try:
        ran = execute(frame.copy(deep=True), stata_block, using=using,
                      inventory=inventory)
    except Refusal as refusal:
        return {"columns_created": [], "columns_changed": [],
                "labels": {"variables": {}, "definitions": {},
                           "values": {}},
                "stats": {}, "columns": None,
                "refusal": refusal.sentence}
    names = ran["columns_created"] + [name for name
                                      in ran["columns_changed"]
                                      if name not in ran["columns_created"]]
    held = ran["frame"]
    return {"columns_created": ran["columns_created"],
            "columns_changed": ran["columns_changed"],
            "labels": ran["labels"],
            "stats": {name: stats(held, name, weight=weight,
                                  labels=ran["labels"])
                      for name in ran["columns_created"]},
            "columns": held[[name for name in names
                             if name in held.columns]].copy(),
            "refusal": None}


def card_numbers(answer: dict, frame: pd.DataFrame, *,
                 labels: Any = None, weight: str | None = None,
                 source_frame: pd.DataFrame | None = None) -> dict[str, Any]:
    """The card's numbers member from a coding answer plus the frame
    the block already ran on.

    The frame is the execute() result frame, holding the created
    variable. ``n``, ``missing``, ``min`` and ``max`` measure the
    created variable, unweighted, because the card's numbers count
    rows. Output categories and raw response counts are kept separate:
    fidelity checks ``engine`` and MAP reads ``source_counts``. Pass
    the unmodified assembled input as ``source_frame`` when source
    columns may have been replaced by the block.
    """
    variable = str(answer.get("variable"))
    response_map = (answer.get("logic") or {}).get("response_map") or []
    imputed = any(t.get("type") == "imputation"
                  for t in answer.get("transforms") or [])
    made = stats(frame, variable, labels=labels,
                 categorical=True if response_map and not imputed else None)
    numbers = engine_numbers(made)
    if weight:
        if made["kind"] != "numeric":
            raise Refusal("weighted means require a numeric output variable")
        weighted = stats(frame, variable, weight=weight, categorical=False)
        _, usable = _weights(frame, weight, len(frame))
        valid = usable & ~_is_missing(_to_value(frame[variable]).arr)
        numbers["weight"] = weight
        numbers["weighted"] = {
            "rows": int(np.sum(valid)), "mean": weighted["mean"],
            "sum_weights": weighted["n"],
        }
    source_counts = None
    if source_frame is None:
        source_frame = frame
    if response_map:
        for source in (answer.get("mapping") or {}).get("sources") or []:
            raw_name = source.get("execution_variable") or source.get("variable")
            if raw_name and raw_name in source_frame.columns:
                raw = stats(source_frame, str(raw_name), labels=labels,
                            categorical=True)
                source_counts = {
                    "variable": str(raw_name), "dataset": source.get("dataset"),
                    "by_category": dict(raw.get("by_category") or {}),
                    "labels": dict(raw.get("labels") or {}),
                    "missing_codes": dict(raw["missing_codes"]),
                }
                break
    # The card is a persisted output. Its category enumerations pass
    # through the one allow-list, so a free-text or continuous column
    # persists the withheld form by construction.
    import enumeration  # noqa: PLC0415 - engine is imported first

    numbers = enumeration.allow_counts(
        numbers, labeled=set(_label_map(labels, variable)))
    if source_counts is not None:
        source_counts = enumeration.allow_counts(source_counts)
        source_counts.pop("labels", None)
    return {"engine": numbers, "stata_agrees": None,
            "source_counts": source_counts,
            "prior_year": None, "benchmark": None}
