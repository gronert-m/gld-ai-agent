"""The reference logic of harmonize-compare: the GLD do-file of survey 1.

Added (2026-10-07, harmonize-compare, part A). The module reads the do-file
as text. It never runs it.

For each GLD variable it finds:

* the block from ``*<_var_>`` to ``*</_var_>``. A repeated open tag closes
  the block too (the GEO 2023 V03 relationharm block closes with
  ``*<_relationharm_>``). The next open tag of another variable also ends it.
* the later lines: a ``replace`` or ``recode`` of the variable outside every
  block after its block, and the lines of a loop over a local list that holds
  the variable (``foreach v of local lab_var``). The skeptic's point 4.
* the names of each line, and the role of each raw input:
  ``value`` (its codes become the output), ``condition`` (an ``if`` test),
  ``context`` (a sort, group or merge key) or ``helper`` (it reaches the
  block through a helper made earlier).
* a helper by its last definition before the use. The block that made the
  helper is recorded, because a helper from a redo block makes the variable
  review.
* the literal codes that the logic compares with each raw input
  (``==``, ``!=``, ``inlist``, ``inrange`` and the rules of ``recode``).
* a variable range such as ``G3_1-G3_97`` in a varlist, expanded by the
  order of the file that holds it.
* whether the reference leaves the variable missing.

A raw input is a column of a survey file that the do-file loads with
``use``, ``merge`` or ``append``. A merge whose key is not a column of the
files loaded before it loads a lookup table, such as the NACE to ISIC
crosswalk. Its columns are lookups and not raw inputs. The first loaded file
that holds a name gives its values, as ``merge`` keeps the master values.

The earlier-years tool is not on harmonization-2 yet, so this module holds
its own block reader. When both have landed, one module should hold it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

NAME = r"[A-Za-z_][A-Za-z0-9_]*"
OPEN_TAG = re.compile(r"^\s*\*<_(" + NAME + r")_>\s*$")
CLOSE_TAG = re.compile(r"^\s*\*</_(" + NAME + r")_>\s*$")
WORD = re.compile(r"(?<![A-Za-z0-9_.%`$])(" + NAME + r")(?![A-Za-z0-9_])")
MACRO = re.compile(r"`(" + NAME + r")'|\$\{?(" + NAME + r")\}?")
FORMAT = re.compile(r"%-?~?\d*(?:\.\d+)?,?[a-zA-Z]+")
MERGE_SPEC = re.compile(r"\b[1mM]\s*:\s*[1mM]\b")
NUMBER = r"-?\d+(?:\.\d+)?"
COMPARISON = re.compile(r"(?<![A-Za-z0-9_])(" + NAME + r")\s*(==|!=|~=)\s*(" + NUMBER + r")(?![\d.])")
INLIST = re.compile(r"\binlist\(\s*(" + NAME + r")\s*,([^()]*)\)")
INRANGE = re.compile(r"\binrange\(\s*(" + NAME + r")\s*,\s*(" + NUMBER + r")\s*,\s*(" + NUMBER + r")\s*\)")
RECODE_RULE = re.compile(r"\(([^()=]*)=([^()]*)\)")
RANGE = re.compile(r"(?<![A-Za-z0-9_])(" + NAME + r")\s*-\s*(" + NAME + r")(?![A-Za-z0-9_])")
CONVERTER_NAME = re.compile(r"^_v\d+$")
YEAR_IN_NAME = re.compile(r"(?<!\d)(19|20)\d{2}(?!\d)")
MISSING_VALUE = re.compile(r'^(\.|\.[a-z]|""|`""\')$')

TYPES = {"byte", "int", "long", "float", "double", "strl"}
TYPE_WORD = re.compile(r"^str\d*$|^strL$", re.IGNORECASE)
PREFIXES = {"cap", "capt", "capture", "qui", "quietly", "noi", "noisily"}
# Commands whose lines hold no logic: labels, display, checks and saves.
QUIET = {"la", "lab", "labe", "label", "note", "notes", "format", "order",
         "compress", "di", "dis", "disp", "display", "su", "sum", "summ",
         "summarize", "ta", "tab", "tabulate", "tab1", "tab2", "li", "list",
         "d", "de", "des", "describe", "ds", "assert", "count", "preserve",
         "restore", "save", "saveold", "tempfile", "tempvar", "tempname",
         "set", "clear", "log", "exit", "version", "macro", "return",
         "confirm", "else", "{", "}", "end", "program", "pause", "timer",
         "local", "loc", "global", "gl", "foreach", "forvalues", "while",
         "if", "levelsof", "isid", "duplicates", "describe", "codebook",
         "mvdecode", "mvencode", "export", "outsheet", "estpost", "estout",
         "putexcel", "graph", "histogram", "scatter", "twoway", "sort",
         "gsort"}
# Words that are not names of the data: types, options and collapse stats.
KEYWORDS = {"if", "in", "using", "of", "varlist", "newlist", "numlist",
            "iw", "pw", "fw", "aw", "mean", "median", "sum", "count", "max",
            "min", "sd", "first", "last", "firstnm", "lastnm", "iqr",
            "percent", "rawsum", "semean", "else", "nonmissing", "missing",
            "nonmiss", "miss", "_n", "_N", "_rc", "_merge", "_all", "_pi",
            "_cons", "_b", "_se", "c", "r", "e", "s", "clear", "nogen",
            "replace", "force", "gen", "generate", "m", "to"}
GENERATE = {"g", "ge", "gen", "gene", "gener", "genera", "generat",
            "generate"}
# The GLD blocks whose raw inputs get the expected-change rule E, and the
# pattern of each (the skeptic's point 10).
E_BLOCKS = (("wave", "quarter"), ("year", "year"), ("int_year", "year"),
            ("int_month", "month"), ("weight", "weight"),
            ("weight_q", "weight"), ("hhid", "id"), ("pid", "id"))
ID_BLOCKS = {"hhid", "pid"}


# ---------------------------------------------------------------------------
# the text
# ---------------------------------------------------------------------------


def read_do_text(path: Path) -> str:
    """The text of a do-file. A file with a NUL byte is refused."""
    data = path.read_bytes()
    if b"\x00" in data[:8192]:
        raise ValueError(f"{path.name} is not a text file.")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1")


@dataclass
class Line:
    """One logical line: the first and last physical line and the code with
    the comments removed and the continuations joined."""

    number: int
    end: int
    code: str


def logical_lines(text: str) -> list[Line]:
    """The code of a do-file as logical lines.

    Block comments nest, as in Stata. A ``//`` comment counts at the line
    start or after a space, and never inside a string. ``///`` joins the
    next physical line. A logical line that starts with ``*`` is a comment.
    """
    depth = 0
    out: list[Line] = []
    pending: str | None = None
    pending_line = 0
    for number, raw in enumerate(text.splitlines(), start=1):
        kept: list[str] = []
        index = 0
        joined = False
        quoted = False
        while index < len(raw):
            if depth:
                if raw.startswith("*/", index):
                    depth -= 1
                    index += 2
                elif raw.startswith("/*", index):
                    depth += 1
                    index += 2
                else:
                    index += 1
                continue
            char = raw[index]
            if char == '"':
                quoted = not quoted
                kept.append(char)
                index += 1
                continue
            if not quoted and raw.startswith("/*", index):
                depth += 1
                index += 2
                continue
            if not quoted and raw.startswith("//", index) and (
                    index == 0 or raw[index - 1].isspace()):
                joined = raw.startswith("///", index)
                break
            kept.append(char)
            index += 1
        code = "".join(kept)
        if pending is None:
            if code.lstrip().startswith("*"):
                continue
            pending, pending_line = code, number
        else:
            pending = pending + " " + code
        if joined:
            continue
        stripped = pending.strip()
        if stripped:
            out.append(Line(pending_line, number, stripped))
        pending = None
    if pending is not None and pending.strip():
        out.append(Line(pending_line, pending_line, pending.strip()))
    return out


def cut_blocks(text: str) -> dict[str, list[tuple[int, int]]]:
    """The physical line ranges of each ``*<_var_>`` block.

    A name that ends in ``_note`` is a note tag, not a block. The block ends
    at its close tag, at a repeated open tag of the same name (a typo close),
    or before the next open tag of another name."""
    blocks: dict[str, list[tuple[int, int]]] = {}
    current: str | None = None
    start = 0
    lines = text.splitlines()
    for number, raw in enumerate(lines, start=1):
        opening = OPEN_TAG.match(raw)
        closing = CLOSE_TAG.match(raw)
        if opening and opening.group(1).endswith("_note"):
            opening = None
        if closing and closing.group(1).endswith("_note"):
            closing = None
        if current is not None:
            if closing and closing.group(1) == current:
                blocks.setdefault(current, []).append((start, number))
                current = None
                continue
            if opening and opening.group(1) == current:
                blocks.setdefault(current, []).append((start, number))
                current = None
                continue
            if opening:
                blocks.setdefault(current, []).append((start, number - 1))
                current = None
        if opening and current is None:
            current, start = opening.group(1), number
    if current is not None:
        blocks.setdefault(current, []).append((start, len(lines)))
    return blocks


# ---------------------------------------------------------------------------
# one line
# ---------------------------------------------------------------------------


@dataclass
class Parsed:
    """The parts of one logical line that the reader uses."""

    line: Line
    command: str = ""
    target: str | None = None
    creates: list[str] = field(default_factory=list)
    assigns: list[str] = field(default_factory=list)
    missing_value: bool = False
    values: list[str] = field(default_factory=list)
    conditions: list[str] = field(default_factory=list)
    contexts: list[str] = field(default_factory=list)
    macros: list[str] = field(default_factory=list)
    comparisons: list[tuple[str, float]] = field(default_factory=list)
    inranges: list[tuple[str, float, float]] = field(default_factory=list)
    recode: list[tuple[str, Any]] = field(default_factory=list)
    recode_all: bool = False
    using: str | None = None
    keys: list[str] = field(default_factory=list)
    keepusing: list[str] = field(default_factory=list)
    padded: list[str] = field(default_factory=list)
    ranges: list[tuple[str, str]] = field(default_factory=list)
    quiet: bool = False


def _strip_strings(code: str) -> tuple[str, list[str]]:
    """The code with each string replaced by a space, and the macros that
    sit outside the strings."""
    out: list[str] = []
    index = 0
    while index < len(code):
        if code.startswith('`"', index):
            end = code.find("\"'", index + 2)
            end = len(code) if end == -1 else end + 2
            out.append(" __STRING__ ")
            index = end
            continue
        if code[index] == '"':
            end = code.find('"', index + 1)
            end = len(code) if end == -1 else end + 1
            out.append(" __STRING__ ")
            index = end
            continue
        out.append(code[index])
        index += 1
    text = "".join(out)
    macros = [one or two for one, two in MACRO.findall(text)]
    text = MACRO.sub(" __MACRO__ ", text)
    return text, macros


def _split_top(code: str, separator: str) -> tuple[str, str | None]:
    """Split at the first separator outside parentheses and brackets."""
    depth = 0
    if separator == ",":
        for index, char in enumerate(code):
            if char in "([":
                depth += 1
            elif char in ")]":
                depth -= 1
            elif char == "," and depth == 0:
                return code[:index], code[index + 1:]
        return code, None
    pattern = re.compile(r"(?<![A-Za-z0-9_])" + separator + r"(?![A-Za-z0-9_])")
    for match in pattern.finditer(code):
        prefix = code[:match.start()]
        if prefix.count("(") - prefix.count(")") == 0 \
                and prefix.count("[") - prefix.count("]") == 0:
            return prefix, code[match.end():]
    return code, None


def _option(options: str | None, names: Iterable[str]) -> str | None:
    if not options:
        return None
    for name in names:
        match = re.search(r"\b" + name + r"\s*\(([^()]*)\)", options)
        if match:
            return match.group(1)
    return None


def words(text: str | None) -> list[str]:
    """The names in a piece of code: no function name (a word before
    ``(``), no keyword, no number, no type."""
    if not text:
        return []
    found = []
    for match in WORD.finditer(text):
        word = match.group(1)
        rest = text[match.end():]
        if rest.lstrip().startswith("("):
            continue
        if word in KEYWORDS or word.lower() in TYPES or TYPE_WORD.match(word):
            continue
        if word in ("__STRING__", "__MACRO__"):
            continue
        found.append(word)
    return found


def _codes(text: str) -> tuple[list[Any], bool]:
    """The source codes of recode rules: numbers, (low, high) ranges and the
    words that map every code."""
    held: list[Any] = []
    every = False
    for source, _ in RECODE_RULE.findall(text):
        for token in source.split():
            token = token.strip()
            if token in ("else", "*", "nonmissing", "nonmiss"):
                every = True
            elif "/" in token:
                low, _, high = token.partition("/")
                held.append((_bound(low, -1e300), _bound(high, 1e300)))
            else:
                try:
                    held.append(float(token))
                except ValueError:
                    continue
    return held, every


def _bound(text: str, default: float) -> float:
    if text.strip() in ("min", "max", ""):
        return default
    try:
        return float(text)
    except ValueError:
        return default


def parse_line(line: Line) -> Parsed:
    """The parts of one logical line."""
    parsed = Parsed(line=line)
    code, macros = _strip_strings(line.code)
    raw_code = line.code
    code = FORMAT.sub(" ", code)
    head = code.strip()
    first = head.split(None, 1)[0] if head.split() else ""
    while first.rstrip(":") in PREFIXES:
        head = head.split(None, 1)[1] if len(head.split(None, 1)) > 1 else ""
        first = head.split(None, 1)[0] if head.split() else ""
    # by, bys and bysort prefixes give context names.
    by = re.match(r"^(by|bys|byso|bysor|bysort)\s+([^:]*):\s*(.*)$", head)
    if by:
        parsed.contexts.extend(
            word.lstrip("-+") for word in words(re.sub(r"[()]", " ", by.group(2))))
        head = by.group(3)
        first = head.split(None, 1)[0] if head.split() else ""
    first = first.rstrip(":")
    parsed.command = first
    if first in ("sort", "gsort"):
        parsed.contexts.extend(words(head[len(first):].replace("-", " ").replace("+", " ")))
        parsed.quiet = True
        return parsed
    if first in QUIET:
        parsed.quiet = True
        return parsed
    parsed.macros = macros
    main, options = _split_top(head, ",")
    for name in words(_option(options, ("by",))):
        parsed.contexts.append(name)
    created = _option(options, ("generate", "gen", "g"))
    for name in words(created):
        parsed.creates.append(name)
    rest = main[len(first):].strip()
    # the comparisons and the code lists anywhere in the line
    for name, _, number in COMPARISON.findall(code):
        parsed.comparisons.append((name, float(number)))
    for name, args in INLIST.findall(code):
        for token in args.split(","):
            try:
                parsed.comparisons.append((name, float(token.strip())))
            except ValueError:
                continue
    for name, low, high in INRANGE.findall(code):
        parsed.inranges.append((name, float(low), float(high)))
    if first in GENERATE or first in ("egen", "replace", "clonevar", "xtile"):
        expression, condition = _split_top(rest, "if")
        expression, _ = _split_top(expression, "in")
        target, equals, value = expression.partition("=")
        names = [word for word in words(target)]
        name = names[-1] if names else None
        parsed.target = name
        if name:
            (parsed.assigns if first == "replace" else parsed.creates).append(name)
        parsed.missing_value = bool(MISSING_VALUE.match(
            _value_text(raw_code).strip())) if equals else False
        if first == "egen":
            for low, high in RANGE.findall(value):
                parsed.ranges.append((low, high))
        parsed.values.extend(words(value))
        parsed.conditions.extend(words(condition))
        if re.search(r"\bstring\(\s*" + NAME + r"\s*,\s*__STRING__", code) and \
                re.search(r'string\(\s*' + NAME + r'\s*,\s*"%0\d', raw_code):
            parsed.padded.extend(re.findall(r"\bstring\(\s*(" + NAME + r")", code))
        return parsed
    if first == "recode":
        varlist = re.split(r"\(", rest, 1)[0]
        condition = _split_top(rest, "if")[1]
        sources = words(varlist)
        parsed.recode, parsed.recode_all = _codes(rest)
        if parsed.creates:
            parsed.values.extend(sources)
        else:
            parsed.assigns.extend(sources)
        parsed.target = sources[0] if sources else None
        parsed.conditions.extend(words(condition))
        return parsed
    if first in ("tostring", "destring", "decode", "encode"):
        sources = words(rest)
        if parsed.creates:
            parsed.values.extend(sources)
            if first == "tostring" and re.search(r'format\(\s*%0\d', raw_code):
                parsed.padded.extend(sources)
        else:
            parsed.assigns.extend(sources)
        parsed.target = parsed.creates[0] if parsed.creates else (
            sources[0] if sources else None)
        return parsed
    if first in ("ren", "rena", "renam", "rename"):
        names = words(rest)
        if len(names) == 2:
            parsed.values.append(names[0])
            parsed.creates.append(names[1])
            parsed.target = names[1]
        return parsed
    if first in ("drop", "keep"):
        _, condition = _split_top(rest, "if")
        parsed.conditions.extend(words(condition))
        parsed.quiet = condition is None
        return parsed
    if first in ("merge", "append", "use"):
        before, path = _split_top(_split_top(main, ",")[0], "using")
        if first == "use" and path is None:
            path = main[len(first):]
        parsed.using = _path_text(raw_code, first)
        if first == "merge":
            keys = MERGE_SPEC.sub(" ", before[len(first):])
            parsed.keys = words(keys)
            parsed.contexts.extend(parsed.keys)
            parsed.keepusing = words(_option(options, ("keepusing", "keepus")))
        parsed.macros = []
        return parsed
    if first == "collapse":
        parsed.values.extend(words(re.sub(r"\(\w+\)", " ", main[len(first):])))
        return parsed
    if first == "winsor2":
        names = words(main[len(first):])
        parsed.values.extend(names)
        suffix = _option(options, ("suffix",))
        if suffix:
            parsed.creates.extend(name + suffix.strip() for name in names)
        return parsed
    # Any other command: its names are values.
    parsed.values.extend(words(main[len(first):]))
    return parsed


def _value_text(code: str) -> str:
    """The text after the first ``=`` and before a top-level ``if``."""
    _, _, value = code.partition("=")
    value, _ = _split_top(value, "if")
    value, _ = _split_top(value, ",")
    return value


def _path_text(code: str, command: str) -> str:
    """The path of a use, merge or append line, with its quotes."""
    if command == "use" and not re.search(r"\busing\b", code):
        text = code.split(None, 1)[1] if len(code.split(None, 1)) > 1 else ""
    else:
        text = re.split(r"\busing\b", code, 1)[1] if re.search(r"\busing\b", code) else ""
    text, _ = _split_top(text, ",")
    return text.strip().strip('"').strip()


# ---------------------------------------------------------------------------
# the whole file
# ---------------------------------------------------------------------------


@dataclass
class Load:
    """One use, merge or append line."""

    line: int
    command: str
    path_text: str
    path: Path | None
    keys: list[str]
    lookup: bool = False
    tempfile: bool = False


@dataclass
class Input:
    """One raw input of a variable."""

    name: str
    role: str
    file: Path | None
    codes: set = field(default_factory=set)
    ranges: list = field(default_factory=list)
    every_code: bool = False
    via: str | None = None


@dataclass
class VariableLogic:
    """What the reference logic of one GLD variable reads."""

    variable: str
    blocks: list[tuple[int, int]]
    lines: list[Line]
    later: list[Line]
    inputs: dict[str, Input]
    gld: list[str]
    helpers: list[dict]
    helper_blocks: list[str]
    lookups: list[str]
    unknown: list[str]
    macros: list[str]
    missing_only: bool
    text: str

    @property
    def has_block(self) -> bool:
        return bool(self.blocks)


ROLE_ORDER = {"value": 0, "condition": 1, "helper": 2, "context": 3}


class Logic:
    """The reader of one GLD do-file.

    ``open_dataset`` reads the metadata of a loaded file (compare_inventory.
    read_dataset). ``gld_names`` holds every GLD variable name; the block
    names of the file join it."""

    def __init__(self, text: str, path: Path, master: Path | None,
                 open_dataset: Callable[[Path], Any],
                 gld_names: Iterable[str],
                 fallback: Iterable[Path] = ()) -> None:
        self.text = text
        self.path = path
        self.physical = text.splitlines()
        self.lines = logical_lines(text)
        self.blocks = cut_blocks(text)
        self.gld_names = set(gld_names) | set(self.blocks)
        self.parsed = [parse_line(line) for line in self.lines]
        self.master = master
        self.loads: list[Load] = []
        self.datasets: list[Any] = []
        self.raw: dict[str, Any] = {}
        self.order: dict[Path, list[str]] = {}
        self.lookup_names: set[str] = set()
        self._read_loads(open_dataset)
        # A do-file that loads no file that the raw master holds: the
        # top-level .dta files of Data/Stata, at most 15, give the raw names.
        self.fallback = not self.datasets
        if self.fallback:
            for item in list(fallback)[:15]:
                try:
                    dataset = open_dataset(item)
                except Exception:  # noqa: BLE001 - an unreadable file is skipped
                    continue
                self.datasets.append(dataset)
                self.order[dataset.path] = list(dataset.names)
                for name in dataset.names:
                    self.raw.setdefault(name, dataset)
        self.definitions: dict[str, list[Parsed]] = {}
        for parsed in self.parsed:
            for name in parsed.creates:
                self.definitions.setdefault(name, []).append(parsed)
        # A helper is a name that a line of the do-file makes and that is not
        # a raw column or a GLD variable. A made name wins over a lookup
        # column of the same name (nace2_code of the crosswalk).
        self.helper_names = {
            name for name in self.definitions
            if name not in self.raw and name not in self.gld_names}
        self.loops = self._loops()
        self.first_block = min((span[0] for spans in self.blocks.values()
                                for span in spans), default=len(self.physical) + 1)

    # -- the files ------------------------------------------------------

    def _resolve(self, text: str) -> tuple[Path | None, bool]:
        name = re.split(r"[\\/]", text.replace("\\", "/"))[-1].strip()
        if not name or "`" in name or "$" in name:
            return None, True
        if not Path(name).suffix:
            name += ".dta"
        if self.master is None:
            return None, False
        for folder in ("Stata", "Original"):
            base = self.master / "Data" / folder
            if not base.is_dir():
                continue
            for path in sorted(base.iterdir()):
                if path.is_file() and path.name.casefold() == name.casefold():
                    return path, False
        return None, False

    def _read_loads(self, open_dataset: Callable[[Path], Any]) -> None:
        for parsed in self.parsed:
            if parsed.command not in ("use", "merge", "append") \
                    or parsed.using is None:
                continue
            path, tempfile = self._resolve(parsed.using)
            load = Load(parsed.line.number, parsed.command, parsed.using, path,
                        parsed.keys, tempfile=tempfile)
            self.loads.append(load)
            if path is None:
                continue
            try:
                dataset = open_dataset(path)
            except Exception:  # noqa: BLE001 - an unreadable file is listed
                load.path = None
                continue
            # A merge whose key is not a column of the files loaded before
            # it, of a file with no year in its name, loads a lookup table.
            if parsed.command == "merge" and any(
                    key not in self.raw for key in parsed.keys) \
                    and not YEAR_IN_NAME.search(path.stem):
                load.lookup = True
                self.lookup_names.update(dataset.names)
                continue
            if any(dataset.path == held.path for held in self.datasets):
                continue
            self.datasets.append(dataset)
            self.order[dataset.path] = list(dataset.names)
            for name in dataset.names:
                self.raw.setdefault(name, dataset)
        self.lookup_names -= set(self.raw)

    # -- loops over local lists -------------------------------------------

    def _loops(self) -> list[tuple[str, list[str], list[Line]]]:
        """Each ``foreach x of local L`` or ``foreach x in a b`` loop with
        its members and its body lines."""
        locals_: dict[str, list[str]] = {}
        loops = []
        index = 0
        while index < len(self.lines):
            code = self.lines[index].code
            defined = re.match(r"^(?:local|loc)\s+(" + NAME + r")\s+(.*)$", code)
            if defined and not defined.group(2).lstrip().startswith(":") \
                    and not defined.group(2).lstrip().startswith("="):
                locals_[defined.group(1)] = defined.group(2).replace('"', " ").split()
            loop = re.match(r"^foreach\s+(" + NAME + r")\s+(of\s+local\s+(" + NAME
                            + r")|in\s+([^{]*))\s*\{\s*$", code)
            if loop:
                members = (locals_.get(loop.group(3), []) if loop.group(3)
                           else loop.group(4).replace('"', " ").split())
                depth = 1
                body: list[Line] = []
                cursor = index + 1
                while cursor < len(self.lines) and depth:
                    inner = self.lines[cursor].code
                    depth += inner.count("{") - inner.count("}")
                    if depth > 0:
                        body.append(self.lines[cursor])
                    cursor += 1
                loops.append((loop.group(1), members, body))
            index += 1
        return loops

    # -- blocks -----------------------------------------------------------

    def _in_any_block(self, number: int) -> str | None:
        for name, spans in self.blocks.items():
            for start, end in spans:
                if start <= number <= end:
                    return name
        return None

    def block_lines(self, variable: str) -> list[Line]:
        spans = self.blocks.get(variable, [])
        return [line for line in self.lines
                if any(start <= line.number <= end for start, end in spans)]

    def later_lines(self, variable: str) -> list[Line]:
        """The lines outside every block, after the block, that change the
        variable, with the loops over local lists expanded."""
        spans = self.blocks.get(variable, [])
        after = max((end for _, end in spans), default=0)
        held: list[Line] = []
        loop_lines = {line.number for _, _, body in self.loops for line in body}
        for parsed in self.parsed:
            number = parsed.line.number
            if number <= after or number in loop_lines \
                    or self._in_any_block(number):
                continue
            if variable in parsed.assigns:
                held.append(parsed.line)
        for token, members, body in self.loops:
            if variable not in members or not body:
                continue
            if body[0].number <= after or self._in_any_block(body[0].number):
                continue
            for line in body:
                code = line.code.replace("`" + token + "'", variable)
                if code == line.code:
                    continue
                expanded = Line(line.number, line.end, code)
                if variable in parse_line(expanded).assigns:
                    held.append(expanded)
        return held

    # -- one variable ------------------------------------------------------

    def _expand(self, low: str, high: str) -> list[str]:
        dataset = self.raw.get(low)
        if dataset is None or self.raw.get(high) is not dataset:
            return []
        names = self.order.get(dataset.path, [])
        if low not in names or high not in names:
            return []
        first, last = names.index(low), names.index(high)
        return names[first:last + 1] if first <= last else []

    def variable(self, variable: str) -> VariableLogic:
        lines = self.block_lines(variable)
        later = self.later_lines(variable)
        parsed = [parse_line(line) for line in lines + later]
        inputs: dict[str, Input] = {}
        gld: list[str] = []
        lookups: list[str] = []
        unknown: list[str] = []
        macros: list[str] = []
        helpers: list[dict] = []
        helper_blocks: list[str] = []
        made_here = {name for item in parsed for name in item.creates}
        sources: dict[str, str] = {}
        # A helper resolves once, at its first use in the variable's lines.
        resolved: set[str] = set()

        def add(name: str, role: str, via: str | None = None) -> None:
            held = inputs.get(name)
            if held is None:
                inputs[name] = Input(name, role, getattr(self.raw.get(name),
                                                         "path", None), via=via)
            elif ROLE_ORDER[role] < ROLE_ORDER[held.role]:
                held.role = role
                held.via = via

        def place(name: str, role: str, item: Parsed, seen: set) -> None:
            if name == variable or name in seen:
                return
            if name in self.raw:
                add(name, role)
            elif name in self.gld_names:
                if name not in gld:
                    gld.append(name)
            elif name in self.helper_names:
                if name not in made_here and name not in resolved:
                    resolved.add(name)
                    self._helper(name, item.line.number, variable, add, gld,
                                 lookups, unknown, helpers, helper_blocks,
                                 seen | {name})
            elif name in self.lookup_names:
                if name not in lookups:
                    lookups.append(name)
            elif name not in unknown:
                unknown.append(name)

        for item in parsed:
            if item.quiet and not item.contexts and not item.conditions:
                continue
            for low, high in item.ranges:
                for name in self._expand(low, high):
                    place(name, "value", item, set())
            for name in item.values:
                place(name, "value", item, set())
            for name in item.conditions:
                place(name, "condition", item, set())
            for name in item.contexts:
                place(name, "context", item, set())
            for macro in item.macros:
                if macro not in macros:
                    macros.append(macro)
            if item.target == variable and item.command in GENERATE | {"clonevar"} \
                    and len(item.values) == 1 and item.values[0] in self.raw:
                sources[variable] = item.values[0]
        # the literal codes of each raw input
        for item in parsed:
            for name, number in item.comparisons:
                if name in inputs:
                    inputs[name].codes.add(number)
            for name, low, high in item.inranges:
                if name in inputs:
                    inputs[name].ranges.append((low, high))
            if item.command == "recode" and item.target in (variable,) \
                    and variable in sources:
                source = inputs.get(sources[variable])
                if source is not None:
                    for code in item.recode:
                        if isinstance(code, tuple):
                            source.ranges.append(code)
                        else:
                            source.codes.add(code)
                    source.every_code = source.every_code or item.recode_all
            if item.command == "recode" and item.target in inputs:
                held = inputs[item.target]
                for code in item.recode:
                    (held.ranges.append(code) if isinstance(code, tuple)
                     else held.codes.add(code))
                held.every_code = held.every_code or item.recode_all
        assigning = [item for item in parsed if variable in item.creates
                     or variable in item.assigns]
        missing_only = bool(assigning) and all(
            item.command in GENERATE | {"replace"} and item.missing_value
            for item in assigning)
        # A chain (gen x = . then replace x = k if R == j) has no value
        # input: the raw names of its assignment conditions give the value.
        if not any(item.role == "value" for item in inputs.values()):
            for item in assigning:
                if item.missing_value:
                    continue
                for name in item.conditions:
                    if name in inputs and inputs[name].role == "condition":
                        inputs[name].role = "value"
        text = "\n".join(
            "\n".join(self.physical[start - 1:end])
            for start, end in self.blocks.get(variable, []))
        return VariableLogic(
            variable=variable, blocks=list(self.blocks.get(variable, [])),
            lines=lines, later=later, inputs=inputs, gld=gld, helpers=helpers,
            helper_blocks=helper_blocks, lookups=lookups, unknown=unknown,
            macros=macros, missing_only=missing_only, text=text)

    def _helper(self, name: str, use: int, variable: str, add, gld, lookups,
                unknown, helpers, helper_blocks, seen: set) -> None:
        """Resolve one helper by its last definition before the use: that
        line and the later changes of the helper before the use."""
        made = [item for item in self.definitions.get(name, [])
                if item.line.number < use]
        if not made:
            if name not in unknown:
                unknown.append(name)
            return
        start = made[-1]
        lines = [start] + [item for item in self.parsed
                           if start.line.number < item.line.number < use
                           and name in item.assigns]
        block = self._in_any_block(start.line.number)
        helpers.append({"name": name, "lines": [item.line.number for item in lines],
                        "block": block})
        if block and block != variable and block not in helper_blocks:
            helper_blocks.append(block)
        for item in lines:
            names = list(item.values) + list(item.conditions)
            for low, high in item.ranges:
                names.extend(self._expand(low, high))
            for other in names:
                if other == name or other in seen:
                    continue
                if other in self.raw:
                    add(other, "helper", via=name)
                elif other in self.gld_names:
                    if other not in gld and other != variable:
                        gld.append(other)
                elif other in self.helper_names:
                    self._helper(other, item.line.number, variable, add, gld,
                                 lookups, unknown, helpers, helper_blocks,
                                 seen | {other})
                elif other in self.lookup_names:
                    if other not in lookups:
                        lookups.append(other)
                elif other not in unknown:
                    unknown.append(other)

    # -- the whole-file facts ---------------------------------------------

    def classification_names(self) -> set[str]:
        """The raw columns that a GLD block pads to a fixed width
        (``tostring R, gen(x) format(%04.0f)`` or ``string(R, "%04.0f")``).
        The ID blocks hhid and pid do not count: they pad keys."""
        held = set()
        for parsed in self.parsed:
            block = self._in_any_block(parsed.line.number)
            if block is None or block in ID_BLOCKS:
                continue
            held.update(name for name in parsed.padded if name in self.raw)
        return held

    def expected_roles(self) -> dict[str, str]:
        """The raw names of the ID, time and weight blocks and the merge keys
        of the survey files, with the pattern of each. The first pattern in
        E_BLOCKS wins."""
        held: dict[str, str] = {}
        for block, pattern in E_BLOCKS:
            if block not in self.blocks:
                continue
            logic = self.variable(block)
            for name, item in logic.inputs.items():
                if item.role == "context":
                    continue
                held.setdefault(name, pattern)
        for load in self.loads:
            if load.command == "merge" and load.path is not None \
                    and not load.lookup:
                for key in load.keys:
                    if key in self.raw:
                        held.setdefault(key, "id")
        return held

    def assembly_lines(self) -> list[tuple[int, str, list[str]]]:
        """The lines before the first block that read raw names: the sample
        rules of the assembly."""
        held = []
        for parsed in self.parsed:
            if parsed.line.number >= self.first_block:
                break
            if parsed.command in ("use", "merge", "append"):
                continue
            names = [name for name in parsed.values + parsed.conditions
                     if name in self.raw]
            if names:
                held.append((parsed.line.number, parsed.line.code,
                             sorted(set(names))))
        return held
