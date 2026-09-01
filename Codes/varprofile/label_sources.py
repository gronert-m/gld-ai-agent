"""Harvest variable and value labels from the files a survey ships with.

A label found in a Stata do-file or a .dct dictionary is a FACT: somebody
wrote ``label variable income "Monthly income"`` and that is what the
variable means. A label inferred by reading a questionnaire is a PROPOSAL.
This module does only the first kind, so the completeness check can exhaust
every exact source before it asks a model to guess.

Two formats are parsed:

  * Stata command files (.do, .ado) - ``label variable``, ``label define``,
    ``label values``, and ``label drop``, in their full and abbreviated
    spellings, with or without ``quietly``/``capture`` prefixes. The file is
    first reduced to logical lines: the four Stata comment forms are removed
    (``*``, ``//``, ``///``, nested ``/* */``), ``///`` continuations are
    joined, ``#delimit ;`` blocks are honoured, and both plain ``"..."`` and
    compound ``` `"..."' ``` strings are respected while doing so.
  * Stata dictionaries (.dct) - the trailing quoted string on a column line
    is that variable's label, and a ``name:lblname`` clause attaches a set.

Known limits, all conservative: labels on extended missing values (``.a``)
are not carried (the sets map integers only), and a compound quote nested
inside another compound quote in a ``label define`` body is matched
non-greedily, so a pathological nesting can shorten one label.

Nothing here executes anything. The files are read as text and matched, so a
hostile do-file is inert: the worst it can do is offer a wrong label, which
is then shown to a person like every other proposal.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path

SOURCE_EXTENSIONS = {".do", ".ado", ".dct"}
MAX_SOURCE_BYTES = 4_000_000

_DELIMIT = re.compile(r"#d(?:e|el|eli|elim|elimi|elimit)?\b[ \t]*(;|cr)?",
                      re.IGNORECASE)


def _skip_star_comment(text: str, i: int, semicolon_mode: bool) -> int:
    """The index just past a star comment that begins at ``text[i]``.

    Stata's own lexing quirks apply: a ``/*`` inside the comment opens a
    real block comment that can run past the line, a trailing ``///``
    continues the comment onto the next line, a quoted ``;`` does not end
    it, and in ; mode the terminator is a ``;`` outside quotes.
    """
    n = len(text)
    in_plain = False
    block = 0
    j = i
    while j < n:
        ch = text[j]
        pair = text[j:j + 2]
        if block:
            if pair == "/*":
                block += 1
                j += 2
            elif pair == "*/":
                block -= 1
                j += 2
            else:
                j += 1
            continue
        if in_plain:
            if ch == '"':
                in_plain = False
                j += 1
                continue
            if ch == "\n":
                in_plain = False
                if not semicolon_mode:
                    return j
                j += 1
                continue
            j += 1
            continue
        if pair == "/*":
            block = 1
            j += 2
            continue
        if ch == '"':
            in_plain = True
            j += 1
            continue
        if semicolon_mode:
            if ch == ";":
                return j + 1
            j += 1
            continue
        if text[j:j + 3] == "///":
            k = text.find("\n", j)
            if k == -1:
                return n
            j = k + 1
            continue
        if ch == "\n":
            return j
        j += 1
    return n


def _logical_lines(text: str) -> list[str]:
    """Reduce do-file text to one command per line.

    Comments are removed, ``///`` continuations are joined, ``#delimit ;``
    blocks are split on ``;``, and quoted strings (plain and compound) are
    left intact. In cr mode an unterminated string ends at the line end,
    the way Stata itself recovers; in ; mode a string legally spans lines.
    Text only; nothing is executed.
    """
    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    out: list[str] = []
    buf: list[str] = []
    prefix = ""             # first non-blank chars of the logical line
    i, n = 0, len(text)
    semicolon_mode = False
    in_plain = False        # inside "..."
    compound_depth = 0      # inside `"..."', which nests
    block_depth = 0         # inside /* */, which nests
    command_start = True    # only whitespace since the command began

    def push(chunk: str) -> None:
        # The prefix is kept short and current so the per-newline #delimit
        # test below stays O(1); joining the whole buffer per newline made
        # a large ;-mode file quadratic.
        nonlocal prefix
        buf.append(chunk)
        if len(prefix) < 12:
            for ch in chunk:
                if prefix or not ch.isspace():
                    prefix += ch
                    if len(prefix) >= 12:
                        break

    def flush() -> None:
        nonlocal semicolon_mode, command_start, prefix
        line = "".join(buf).strip()
        buf.clear()
        prefix = ""
        command_start = True
        if not line:
            return
        directive = _DELIMIT.match(line)
        if directive:
            # #delimit is itself a command; obey it, do not emit it. With
            # no argument Stata keeps the current delimiter unchanged.
            if directive.group(1) == ";":
                semicolon_mode = True
            elif directive.group(1) == "cr":
                semicolon_mode = False
            return
        out.append(line)

    while i < n:
        ch = text[i]
        pair = text[i:i + 2]

        if block_depth:
            if pair == "/*":
                block_depth += 1
                i += 2
            elif pair == "*/":
                block_depth -= 1
                i += 2
            else:
                i += 1
            continue

        if in_plain:
            if ch == '"':
                push('"')
                in_plain = False
                i += 1
                continue
            if ch == "\n":
                if semicolon_mode:
                    # A newline inside a string is a blank in ; mode; the
                    # string legally continues on the next line.
                    push(" ")
                    i += 1
                    continue
                # Stata ends the string and the command at the line end,
                # closing quote or not; recover the same way.
                in_plain = False
                push('"')
                flush()
                i += 1
                continue
            push(ch)
            i += 1
            continue

        if compound_depth:
            if pair == '`"':
                compound_depth += 1
                push(pair)
                i += 2
                continue
            if pair == "\"'":
                compound_depth -= 1
                push(pair)
                i += 2
                continue
            if ch == "\n":
                if semicolon_mode:
                    push(" ")
                    i += 1
                    continue
                compound_depth = 0
                push("\"'")
                flush()
                i += 1
                continue
            push(ch)
            i += 1
            continue

        if pair == "/*":
            block_depth = 1
            i += 2
            continue

        if text[i:i + 3] == "///":
            # Comment to the end of the line; the next line continues the
            # command, so join instead of flushing.
            j = text.find("\n", i)
            if j == -1:
                break
            push(" ")
            i = j + 1
            continue

        if pair == "//" and (not prefix or (buf and buf[-1] in " \t")):
            j = text.find("\n", i)
            i = n if j == -1 else j         # the newline is handled below
            continue

        if ch == "*" and command_start:
            i = _skip_star_comment(text, i + 1, semicolon_mode)
            continue

        if ch == "\n":
            if semicolon_mode:
                # In ; mode a newline is whitespace, except that a #delimit
                # line always ends at the newline.
                if _DELIMIT.match(prefix):
                    flush()
                else:
                    push(" ")
            else:
                flush()
            i += 1
            continue

        if ch == ";" and semicolon_mode:
            flush()
            i += 1
            continue

        if pair == '`"':
            compound_depth = 1
            push(pair)
            command_start = False
            i += 2
            continue

        if ch == '"':
            in_plain = True
            push('"')
            command_start = False
            i += 1
            continue

        push(ch)
        if ch not in " \t":
            command_start = False
        i += 1

    # A file that ends inside a string with no final newline: Stata closes
    # the string at the end of the file exactly as at the end of a line.
    if not semicolon_mode:
        if in_plain:
            push('"')
        elif compound_depth:
            push("\"'")
    flush()
    return out


# quietly label define ... / cap noi lab val ... / quietly:label ...
_PREFIX = re.compile(
    r"^(?:quietly|qui|capture|cap|noisily|noi)\b(?::[ \t]*|[ \t]+)",
    re.IGNORECASE,
)

# label variable x "..."  /  lab var x `"..."'  /  label var x SingleWord
_VAR_LABEL = re.compile(
    r"""^(?:la|lab|labe|label)[ \t]+(?:v|va|var|vari|variab|variabl|variable)[ \t]+
        (?P<name>[A-Za-z_][A-Za-z0-9_]*)[ \t]+
        (?:`"(?P<compound>.*?)"'|"(?P<plain>[^"]*)"|(?P<bare>[^\s"`][^\s]*))[ \t]*$""",
    re.IGNORECASE | re.VERBOSE,
)

# label define lblname 1 "Male" 2 "Female" [, modify add replace]
_LABEL_DEFINE = re.compile(
    r"""^(?:la|lab|labe|label)[ \t]+(?:de|def|defi|defin|define)[ \t]+
        (?P<name>[A-Za-z_][A-Za-z0-9_]*)[ \t]+(?P<body>.+)$""",
    re.IGNORECASE | re.VERBOSE,
)
# One value/label pair, anchored at a token position by the tokenizer
# below. Stata treats a quote as a boundary, so 1"a" and "a"2 are legal.
_PAIR_AT = re.compile(
    r"""(-?\d+)(?![\w.])
        (?:[ \t]*(?:`"(.*?)"'|"([^"]*)")|[ \t]+([^-\s"`][^\s]*))""",
    re.VERBOSE)
# An extended-missing pair (.a "Not applicable"): legal Stata, consumed but
# not carried, because the harvested sets map integers only.
_MISS_AT = re.compile(
    r"""\.[a-z]?(?![\w.])
        (?:[ \t]*(?:`"(?:.*?)"'|"(?:[^"]*)")|[ \t]+(?:[^-\s"`][^\s]*))""",
    re.VERBOSE | re.IGNORECASE)


def _parse_define_body(body: str) -> dict[int, str]:
    """The pairs of one define body, or {} when Stata would refuse it.

    Stata validates the body as one unit: a single bad token voids the
    whole command with r(198) and nothing is defined, so keeping the pairs
    around a bad token would fabricate a set that never existed.
    """
    pairs: dict[int, str] = {}
    pos, n = 0, len(body)
    while pos < n:
        if body[pos] in " \t":
            pos += 1
            continue
        match = _PAIR_AT.match(body, pos)
        if match:
            label = next(g for g in (match.group(2), match.group(3),
                                     match.group(4)) if g is not None)
            pairs[int(match.group(1))] = label
            pos = match.end()
            continue
        match = _MISS_AT.match(body, pos)
        if match:
            pos = match.end()
            continue
        return {}
    return pairs

# label values sex sexlbl  /  lab val q01-q10 yesno, nofix  /  label values x .
_LABEL_VALUES = re.compile(
    r"""^(?:la|lab|labe|label)[ \t]+(?:val|valu|value|values)[ \t]+
        (?P<rest>[^,"]+?)[ \t]*(?:,.*)?$""",
    re.IGNORECASE | re.VERBOSE,
)
_VALID_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_VALID_SPEC = re.compile(r"^[A-Za-z0-9_*?]+(?:-[A-Za-z0-9_*?]+)?$")

# label drop sexlbl reglbl  /  label drop _all
_LABEL_DROP = re.compile(
    r"""^(?:la|lab|labe|label)[ \t]+(?:dr|dro|drop)[ \t]+(?P<names>.+)$""",
    re.IGNORECASE | re.VERBOSE,
)


@dataclass
class Harvest:
    """Everything exactly stated by the survey's own command files."""

    variable_labels: dict[str, str] = field(default_factory=dict)
    value_label_sets: dict[str, dict[int, str]] = field(default_factory=dict)
    variable_to_set: dict[str, str] = field(default_factory=dict)
    # Attachments in file order, including ranges (q01-q10) and wildcards
    # (q*), which only a dataset's column list can expand.
    attachments: list[tuple[str, str | None, str]] = field(default_factory=list)
    # variable/set name -> the file(s) it was stated in, for the evidence
    # trail. Several contributing files are joined with "; ".
    provenance: dict[str, str] = field(default_factory=dict)

    def value_labels_for(self, variable: str) -> dict[int, str]:
        """The value map a variable would get, following its label set."""
        name = self.variable_to_set.get(variable)
        if name is None:
            return {}
        return dict(self.value_label_sets.get(name, {}))

    def resolve_attachments(self, columns: list[str]) -> dict[str, str]:
        """variable -> set name for one dataset's columns, in file order.

        Expands ranges by column position and wildcards by name, the way
        Stata itself would. A later attachment to the same variable wins,
        and an explicit detach (``label values x .``) removes it.
        """
        resolved: dict[str, str] = {}
        for spec, set_name, _origin in self.attachments:
            if "-" in spec and not spec.startswith("-"):
                left, right = spec.split("-", 1)
                if left in columns and right in columns:
                    lo, hi = columns.index(left), columns.index(right)
                    if lo <= hi:
                        matched = columns[lo:hi + 1]
                    else:
                        matched = []
                else:
                    matched = []
            elif "*" in spec or "?" in spec:
                matched = [c for c in columns if fnmatchcase(c, spec)]
            else:
                matched = [spec] if spec in columns else []
            for name in matched:
                if set_name is None:
                    resolved.pop(name, None)
                else:
                    resolved[name] = set_name
        return resolved


def _split_options(body: str) -> tuple[str, set[str]]:
    """Split a command body from its ``, options`` tail, respecting quotes."""
    in_plain = False
    compound_depth = 0
    i = 0
    while i < len(body):
        pair = body[i:i + 2]
        ch = body[i]
        if in_plain:
            if ch == '"':
                in_plain = False
            i += 1
            continue
        if compound_depth:
            if pair == '`"':
                compound_depth += 1
                i += 2
                continue
            if pair == "\"'":
                compound_depth -= 1
                i += 2
                continue
            i += 1
            continue
        if pair == '`"':
            compound_depth = 1
            i += 2
            continue
        if ch == '"':
            in_plain = True
            i += 1
            continue
        if ch == ",":
            return body[:i], {word.lower() for word in body[i + 1:].split()}
        i += 1
    return body, set()


def _note_provenance(into: Harvest, key: str, origin: str,
                     reset: bool = False) -> None:
    if reset or key not in into.provenance:
        into.provenance[key] = origin
        return
    parts = into.provenance[key].split("; ")
    if origin not in parts:
        into.provenance[key] = "; ".join(parts + [origin])


def parse_text(text: str, origin: str, into: Harvest) -> None:
    """Add every label stated in one file's text to the harvest."""
    for line in _logical_lines(text):
        while True:
            stripped = _PREFIX.sub("", line, count=1)
            if stripped == line:
                break
            line = stripped

        match = _VAR_LABEL.match(line)
        if match:
            name = match.group("name")
            label = next(g for g in (match.group("compound"),
                                     match.group("plain"),
                                     match.group("bare"))
                         if g is not None)
            into.variable_labels[name] = label
            _note_provenance(into, f"var:{name}", origin, reset=True)
            continue

        match = _LABEL_DEFINE.match(line)
        if match:
            set_name = match.group("name")
            body, options = _split_options(match.group("body"))
            pairs = _parse_define_body(body)
            if not pairs:
                continue
            # "add"/"modify" extend the set; "replace" and a bare redefine
            # start it over, which is what survives when Stata runs the file.
            extend = bool(options & {"add", "modify"}) \
                and set_name in into.value_label_sets
            if extend:
                into.value_label_sets[set_name].update(pairs)
                _note_provenance(into, f"set:{set_name}", origin)
            else:
                into.value_label_sets[set_name] = pairs
                _note_provenance(into, f"set:{set_name}", origin, reset=True)
            continue

        match = _LABEL_VALUES.match(line)
        if match:
            tokens = match.group("rest").split()
            if len(tokens) < 2:
                continue
            set_name = tokens[-1]
            specs = tokens[:-1]
            detach = set_name == "."
            if not detach and not _VALID_NAME.match(set_name):
                continue
            for spec in specs:
                if not _VALID_SPEC.match(spec):
                    continue
                into.attachments.append(
                    (spec, None if detach else set_name, origin))
                if _VALID_NAME.match(spec):
                    if detach:
                        into.variable_to_set.pop(spec, None)
                    else:
                        into.variable_to_set[spec] = set_name
            continue

        match = _LABEL_DROP.match(line)
        if match:
            names = match.group("names").split()
            if "_all" in names:
                into.value_label_sets.clear()
            else:
                for name in names:
                    into.value_label_sets.pop(name, None)
            continue


# A .dct column line ends with the variable's label in quotes. The type is
# optional and the name may carry a ``:lblname`` value-label clause:
#   _column(5)  byte  sex:sexlbl  %1f  "Sex of respondent"
_DCT_LINE = re.compile(
    r"""^[ \t]*(?:_column\(\d+\)[ \t]+)?
        (?:(?:byte|int|long|float|double|str\d*|str)[ \t]+)?
        (?P<name>[A-Za-z_][A-Za-z0-9_]*)
        (?::(?P<lblname>[A-Za-z_][A-Za-z0-9_]*))?[ \t]+
        (?:%[^ \t]+[ \t]+)?
        "(?P<label>[^"]*)" """,
    re.IGNORECASE | re.VERBOSE,
)


def parse_dct(text: str, origin: str, into: Harvest) -> None:
    for line in text.lstrip("\ufeff").splitlines():
        match = _DCT_LINE.match(line)
        if not match:
            continue
        name = match.group("name")
        label = match.group("label").strip()
        if label and name not in into.variable_labels:
            into.variable_labels[name] = label
            _note_provenance(into, f"var:{name}", origin)
        lblname = match.group("lblname")
        if lblname:
            into.attachments.append((name, lblname, origin))
            into.variable_to_set.setdefault(name, lblname)


def harvest_folder(root: Path, limit: int = 400) -> tuple[Harvest, list[str]]:
    """Read every command file under ``root``. Returns (harvest, files read).

    Files are read as text only. Nothing is executed.
    """
    root = Path(root)
    harvest = Harvest()
    read: list[str] = []
    for path in sorted(root.rglob("*")):
        if len(read) >= limit:
            break
        if not path.is_file() or path.suffix.lower() not in SOURCE_EXTENSIONS:
            continue
        rel_parts = path.relative_to(root).parts
        if any(part.startswith(".") for part in rel_parts):
            continue
        # Never read the completeness check's own output back in as a
        # source: a second run must not treat run one's proposal as a fact.
        if path.name == "apply_labels_PROPOSED.do" \
                or "variable_completeness" in rel_parts:
            continue
        try:
            if path.stat().st_size > MAX_SOURCE_BYTES:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        origin = str(path.relative_to(root))
        if path.suffix.lower() == ".dct":
            parse_dct(text, origin, harvest)
        else:
            parse_text(text, origin, harvest)
        read.append(origin)
    return harvest, read
