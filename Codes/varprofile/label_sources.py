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

import os
import re
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path

SOURCE_EXTENSIONS = {".do", ".ado", ".dct"}
MAX_SOURCE_BYTES = 4_000_000

# An archive folder keeps files taken out of the current delivery, so no
# source is ever taken from one. An old survey can keep retired files in
# Data/Archive and the originals of converted documents in Doc/Archive. No
# tool creates those two any more, but they stay archives. Names are
# compared in any capitals.
# The owner, 2026-10-02: "In creating an archive, it should be possible to
# create for Data/Original/Archive and Data/Stata/Archive". An archive
# folder directly inside Data/Original or Data/Stata is an archive too.
ARCHIVE_DIRNAME = "archive"
ARCHIVE_PARENTS = ("data", "doc")
ARCHIVE_DATA_SUBFOLDERS = ("original", "stata")
# CHANGED (2026-10-06, archive rule): an archive folder directly inside
# Doc/Questionnaires or Doc/Technical is an archive too. The owner,
# 2026-10-04: "It should be permitted to do that for Doc/Technical,
# Doc/Questionnaire, Data/Original, Data/Stata". Each subfolder name maps to
# the folder that must hold it.
ARCHIVE_DOC_SUBFOLDERS = ("questionnaires", "technical")
ARCHIVE_SUBFOLDERS = {
    **{name: "data" for name in ARCHIVE_DATA_SUBFOLDERS},
    **{name: "doc" for name in ARCHIVE_DOC_SUBFOLDERS},
}

# harmonization-prep writes its outputs into Work/harmonization-prep: the
# labels a person accepted (model proposals among them) in
# labels/variable_labels.do, and the proposals themselves. None of them
# is a source. The name is prep_paths.PREP_DIRNAME in Codes/readiness,
# copied here because the varprofile modules import nothing from
# readiness. Change them together.
PREP_OUTPUT_DIRNAME = "harmonization-prep"
PREP_OUTPUT_PARENT = "work"
# The do-files of this check and of the label proposals. The first holds
# exact recoveries of an earlier run, the second a model's proposals.
OWN_OUTPUT_NAMES = ("apply_labels_PROPOSED.do",
                    "apply_labels_FROM_DOCS_PROPOSED.do")


def is_prep_output(root: Path | str, path: Path | str) -> bool:
    """True when ``path`` lies inside a Work/harmonization-prep folder.

    A folder counts when it is named harmonization-prep in any capitals
    and its parent is named Work in any capitals. A path outside ``root``
    is never a prep output.
    """
    root = Path(root)
    try:
        rel = Path(path).relative_to(root)
    except ValueError:
        return False
    names = [root.name, *rel.parts]
    return any(names[i].casefold() == PREP_OUTPUT_DIRNAME
               and names[i - 1].casefold() == PREP_OUTPUT_PARENT
               for i in range(1, len(names)))


# The GLD harmonized folder of a survey, such as GEO_2024_LFS_V01_M_V01_A_GLD.
# Its Programs and Data folders hold the GLD harmonization outputs.
_HARMONIZED_FOLDER = re.compile(r"_V\d+_A_GLD", re.IGNORECASE)


def is_harmonized_output(root: Path | str, path: Path | str) -> bool:
    """True when ``path`` lies in a GLD harmonized folder, outside its Doc.

    A folder below ``root`` counts when its name matches _V<n>_A_GLD in any
    capitals. The part after it must not be Doc, because the GLD layout
    copies the survey's own documents into <harmonized>/Doc, and a DDI
    there is still the NSO's file. A path outside ``root`` is never a
    harmonized output.

    The reason: the GLD do-file labels the harmonized variables. Some of
    them share a name with a raw variable, such as age or weight, so the
    harmonized label would become an "exact" label of the raw variable.
    The label-fill spec (2026-10-01) found this for MUS 2023, GEO 2020 and
    IND 2025 by a run.
    """
    root = Path(root)
    try:
        rel = Path(path).relative_to(root)
    except ValueError:
        return False
    parts = rel.parts
    for index, part in enumerate(parts):
        if _HARMONIZED_FOLDER.search(part):
            following = parts[index + 1] if index + 1 < len(parts) else ""
            if following.casefold() != "doc":
                return True
    return False


def is_archived(root: Path | str, path: Path | str) -> bool:
    """True when ``path`` lies inside an archive folder.

    The archive folders are Data/Original/Archive, Data/Stata/Archive,
    Doc/Questionnaires/Archive and Doc/Technical/Archive, and an old
    Data/Archive or Doc/Archive that a survey already has. A folder below
    ``root`` counts when it is named archive in any capitals and its parent
    is named Data or Doc in any capitals, or its parent is named Original or
    Stata and the parent of that is named Data, or its parent is named
    Questionnaires or Technical and the parent of that is named Doc. The
    parents can be ``root`` itself. Every part of ``path`` below ``root`` is tested, the last part
    too, so a caller can pass a folder or a file. A path outside ``root``
    is never archived.

    This is a deliberate copy of is_archived in readiness/survey_paths.py,
    kept here because the varprofile modules import nothing from readiness.
    The folder lookups archive_dir in docreview/doc_check.py,
    find_data_archive in datacheck/data_check.py and
    _existing_archive_folder in readiness/survey_tools.py match the same
    name. Change them together.
    """
    root = Path(root)
    try:
        rel = Path(path).relative_to(root)
    except ValueError:
        return False
    names = [root.name, *rel.parts]
    return any(names[i].casefold() == ARCHIVE_DIRNAME
               and (names[i - 1].casefold() in ARCHIVE_PARENTS
                    or (i >= 2
                        and ARCHIVE_SUBFOLDERS.get(names[i - 1].casefold())
                        == names[i - 2].casefold()))
               for i in range(1, len(names)))


def walk_unarchived(root: Path | str) -> list[Path]:
    """Every file and folder below ``root``, sorted, without the archives.

    The result is sorted(root.rglob("*")) without the archived paths. The
    walk removes an archived folder before it lists that folder, so an
    archive with thousands of files is never read and never even listed.
    Like rglob, the walk does not go into a symlinked folder.
    """
    root = Path(root)
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        here = Path(dirpath)
        dirnames[:] = [name for name in dirnames
                       if not is_archived(root, here / name)]
        found.extend(here / name for name in dirnames)
        found.extend(here / name for name in filenames)
    return sorted(found)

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
    # A later file overwrote what an earlier file stated differently
    # (an English and a local-language do-file, or a v01 beside a v02).
    # The replay keeps Stata's own rule, the later run wins, but the
    # conflict is RECORDED: which file won, which lost, for which name.
    conflicts: list[dict] = field(default_factory=list)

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
            previous = into.variable_labels.get(name)
            if previous is not None and previous != label:
                into.conflicts.append({
                    "what": f"variable label of {name}",
                    "kept": {"from": origin, "text": label},
                    "lost": {"from": into.provenance.get(f"var:{name}", "?"),
                             "text": previous}})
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
                previous_set = into.value_label_sets.get(set_name)
                previous_from = into.provenance.get(f"set:{set_name}", "?")
                if previous_set is not None and previous_set != pairs \
                        and previous_from != origin:
                    into.conflicts.append({
                        "what": f"value-label set {set_name}",
                        "kept": {"from": origin,
                                 "text": f"{len(pairs)} label(s)"},
                        "lost": {"from": previous_from,
                                 "text": f"{len(previous_set)} label(s)"}})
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

    Files are read as text only. Nothing is executed. The archive
    folders are left out of the walk (see is_archived), because a label
    in a retired file does not describe the current delivery.
    """
    root = Path(root)
    harvest = Harvest()
    read: list[str] = []
    for path in walk_unarchived(root):
        if len(read) >= limit:
            break
        if not path.is_file() or path.suffix.lower() not in SOURCE_EXTENSIONS:
            continue
        rel_parts = path.relative_to(root).parts
        if any(part.startswith(".") for part in rel_parts):
            continue
        # Never read the completeness check's own output back in as a
        # source: a second run must not treat run one's proposal as a fact.
        # The same holds for a model's proposals and for every output of
        # harmonization-prep, the do-file of accepted labels included.
        # A file of the GLD harmonized folder is a GLD output, not an NSO
        # source (is_harmonized_output).
        if path.name in OWN_OUTPUT_NAMES \
                or "variable_completeness" in rel_parts \
                or is_prep_output(root, path) \
                or is_harmonized_output(root, path):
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


# --- DDI codebooks --------------------------------------------------------
# A Nesstar or IHSN delivery ships a DDI-Codebook XML that carries exact
# variable labels AND the value labels the .dta conversion dropped. The
# DDI is applied OUTSIDE the replay above, through completeness's
# _apply_exact, which only ever adds: a do-file statement therefore wins
# every conflict regardless of directory sort order, then the sibling
# source file, then the DDI. DDI-Lifecycle (root DDIInstance) is out of
# scope by construction: the root must be codeBook.

# The DDI's own cap, wider than command files: real IHSN codebooks run
# tens of megabytes. The guard also refuses entity declarations (a small
# file can claim billions of nodes) in the three encodings XML allows.
DDI_MAX_BYTES = 64 * 1024 * 1024
_DDI_ENTITY_MARKERS = (b"<!ENTITY",
                       "<!ENTITY".encode("utf-16-le"),
                       "<!ENTITY".encode("utf-16-be"))
_DDI_SCAN_CHUNK = 1024 * 1024
# check() runs once per dataset and a survey holds several; the parse of
# a large XML must not be paid again per dataset.
_DDI_CACHE: dict[tuple, tuple["DDIHarvest | None", str]] = {}


@dataclass
class DDIVariable:
    label: str | None = None
    # Canonical integer keys only ("01" is NOT key 1; it goes to the
    # string map, verbatim, for the encode display).
    values: dict[str, str] = field(default_factory=dict)
    string_values: dict[str, str] = field(default_factory=dict)
    files: tuple[str, ...] = ()


@dataclass
class DDIHarvest:
    origin: str = ""
    # fileDscr ID -> the described file's stem, lowercased.
    file_stems: dict[str, str] = field(default_factory=dict)
    variables: dict[str, DDIVariable] = field(default_factory=dict)

    @property
    def multi_file(self) -> bool:
        return len(self.file_stems) > 1

    def variable_for(self, name: str, dataset_stem: str
                     ) -> DDIVariable | None:
        """The variable, honoring the DDI's own file scoping.

        A survey-wide DDI describes several datasets; applying a var
        scoped to the person file onto the household file would spill
        labels across datasets. In a single-file DDI the files attribute
        is often omitted and every var applies.
        """
        var = self.variables.get(name.lower())
        if var is None:
            return None
        if not self.multi_file:
            return var
        stems = {self.file_stems.get(fid, "") for fid in var.files}
        return var if dataset_stem.lower() in stems else None


def _ddi_local(tag: object) -> str:
    text = str(tag)
    return text.rsplit("}", 1)[-1] if "}" in text else text


def _ddi_guard(path: Path) -> str:
    """Why this file may not be parsed, or "" when it may."""
    try:
        if path.stat().st_size > DDI_MAX_BYTES:
            return f"over the {DDI_MAX_BYTES // (1024 * 1024)}MB cap"
        with path.open("rb") as handle:
            while True:
                chunk = handle.read(_DDI_SCAN_CHUNK)
                if not chunk:
                    break
                if any(marker in chunk for marker in _DDI_ENTITY_MARKERS):
                    return "declares XML entities"
    except OSError as exc:
        return f"unreadable: {exc}"
    return ""


def read_ddi(path: Path) -> tuple[DDIHarvest | None, str]:
    """(the harvest, "") or (None, why this XML was not used).

    Cached by (path, size, mtime): the check runs once per dataset and
    must not re-pay a large parse per dataset.
    """
    import xml.etree.ElementTree as ET  # noqa: PLC0415

    path = Path(path)
    try:
        stat = path.stat()
        key = (str(path), stat.st_size, stat.st_mtime_ns)
    except OSError as exc:
        return None, f"unreadable: {exc}"
    if key in _DDI_CACHE:
        return _DDI_CACHE[key]

    def store(harvest: DDIHarvest | None, reason: str):
        _DDI_CACHE[key] = (harvest, reason)
        return harvest, reason

    reason = _ddi_guard(path)
    if reason:
        return store(None, reason)
    harvest = DDIHarvest(origin=path.name)
    try:
        first = True
        for event, element in ET.iterparse(str(path),
                                           events=("start", "end")):
            local = _ddi_local(element.tag)
            if first:
                first = False
                if local != "codeBook":
                    return store(None, f"root is {local}, not codeBook")
                continue
            if event != "end":
                continue
            if local == "fileDscr":
                file_id = element.get("ID") or element.get("id") or ""
                name = ""
                for child in element.iter():
                    if _ddi_local(child.tag) == "fileName":
                        name = (child.text or "").strip()
                        if name:
                            break
                if file_id and name:
                    harvest.file_stems[file_id] = Path(name).stem.lower()
                element.clear()
            elif local == "var":
                name = (element.get("name") or "").strip()
                if not name:
                    element.clear()
                    continue
                var = DDIVariable(
                    files=tuple((element.get("files") or "").split()))
                for child in element:
                    child_local = _ddi_local(child.tag)
                    if child_local == "labl" and var.label is None:
                        text = " ".join((child.text or "").split())
                        if text:
                            var.label = text
                    elif child_local == "catgry":
                        value, label = None, None
                        for grand in child:
                            grand_local = _ddi_local(grand.tag)
                            if grand_local == "catValu" and value is None:
                                value = (grand.text or "").strip()
                            elif grand_local == "labl" and label is None:
                                label = " ".join((grand.text or "").split())
                        # A catgry with no catValu labels nothing in the
                        # data; a missing="Y" one labels a real code and
                        # is kept, unlike Stata extended missings.
                        if not value or not label:
                            continue
                        if re.fullmatch(r"-?\d+", value) \
                                and str(int(value)) == value:
                            var.values.setdefault(value, label)
                        else:
                            var.string_values.setdefault(value, label)
                harvest.variables.setdefault(name.lower(), var)
                element.clear()
    except ET.ParseError as exc:
        return store(None, f"not well-formed XML: {exc}")
    if not harvest.variables:
        return store(None, "a codeBook with no var elements")
    return store(harvest, "")


# --- SPSS syntax (.sps) ---------------------------------------------------
# VARIABLE LABELS and VALUE LABELS state facts the way "label variable"
# does, and a survey delivered as SPSS often ships the .sps WITHOUT the
# .sav; when the .sav sibling exists, the sibling reader already recovers
# the same labels, so this parser pays exactly in the sps-only case.
# Applied OUTSIDE the replay, like the DDI, through _apply_exact: do/dct
# and the sibling win conflicts, the .sps beats only the DDI.
# Conservative like the Stata parser: an unparseable statement is
# skipped WHOLE and counted, never half-read.

_SPS_QUOTED = re.compile(r"'((?:[^']|'')*)'|\"((?:[^\"]|\"\")*)\"")


@dataclass
class SPSHarvest:
    origin: str = ""
    variable_labels: dict[str, str] = field(default_factory=dict)
    values: dict[str, dict[str, str]] = field(default_factory=dict)
    string_values: dict[str, dict[str, str]] = field(default_factory=dict)
    skipped_statements: int = 0
    skipped_groups: int = 0


def _sps_commands(text: str) -> list[str]:
    """The file as commands: a command ends at a line whose LAST
    non-blank character is a period OUTSIDE quotes, so a period inside a
    quoted label never terminates. A '*' comment is a command like any
    other and is consumed to its own terminator, so an unterminated
    comment swallows what follows (the skip-whole rule then applies)."""
    commands: list[str] = []
    current: list[str] = []
    in_quote = ""
    for line in text.splitlines():
        for ch in line:
            if in_quote:
                if ch == in_quote:
                    in_quote = ""
            elif ch in "'\"":
                in_quote = ch
        current.append(line)
        if not in_quote and line.rstrip().endswith("."):
            commands.append("\n".join(current))
            current = []
    if current:
        commands.append("\n".join(current))
    return commands


def _sps_tokens(body: str) -> list[tuple[str, str]]:
    """(kind, value) tokens: quoted strings joined across '+', slashes,
    and bare words/numbers. Doubled quotes unescape."""
    tokens: list[tuple[str, str]] = []
    index = 0
    while index < len(body):
        ch = body[index]
        if ch.isspace():
            index += 1
            continue
        if ch in "'\"":
            match = _SPS_QUOTED.match(body, index)
            if not match:
                raise ValueError("unterminated quote")
            text = (match.group(1) if match.group(1) is not None
                    else match.group(2))
            text = text.replace("''", "'").replace('""', '"')
            if tokens and tokens[-1][0] == "plus":
                tokens.pop()
                if tokens and tokens[-1][0] == "quote":
                    kind, prev = tokens.pop()
                    text = prev + text
            tokens.append(("quote", text))
            index = match.end()
            continue
        if ch == "/":
            tokens.append(("slash", "/"))
            index += 1
            continue
        if ch == "+":
            tokens.append(("plus", "+"))
            index += 1
            continue
        end = index
        while end < len(body) and not body[end].isspace() \
                and body[end] not in "/'\"+":
            end += 1
        tokens.append(("word", body[index:end]))
        index = end
    return tokens


def _sps_matches(word: str, full: str) -> bool:
    """SPSS accepts truncation to three or more letters: VAR LAB."""
    lower = word.lower()
    return len(lower) >= 3 and full.startswith(lower)


def _sps_int_key(token: str) -> str | None:
    """The canonical-integer key, or None for the string side map."""
    if re.fullmatch(r"-?\d+", token) and str(int(token)) == token:
        return token
    return None


def read_sps(path: Path) -> tuple[SPSHarvest | None, str]:
    """Parse one .sps for its label statements. (harvest, "") or
    (None, why)."""
    path = Path(path)
    try:
        if path.stat().st_size > MAX_SOURCE_BYTES:
            return None, "over the source-file byte cap"
        raw = path.read_bytes()
    except OSError as exc:
        return None, f"unreadable: {exc}"
    # The declared-encoding-first rule, never errors="replace": a label
    # that silently loses a character is worse than one that fails.
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252")

    harvest = SPSHarvest(origin=path.name)
    for command in _sps_commands(text):
        stripped = command.strip()
        if not stripped or stripped.startswith("*"):
            continue
        body = stripped.rstrip()
        if body.endswith("."):
            body = body[:-1]
        try:
            tokens = _sps_tokens(body)
        except ValueError:
            harvest.skipped_statements += 1
            continue
        words = [v for k, v in tokens if k == "word"]
        if len(words) >= 2 and _sps_matches(words[0], "variable") \
                and _sps_matches(words[1], "labels"):
            if not _sps_variable_labels(tokens[2:], harvest):
                harvest.skipped_statements += 1
        elif len(words) >= 2 and _sps_matches(words[0], "value") \
                and _sps_matches(words[1], "labels"):
            if not _sps_value_labels(tokens[2:], harvest, add=False):
                harvest.skipped_statements += 1
        elif len(words) >= 3 and _sps_matches(words[0], "add") \
                and _sps_matches(words[1], "value") \
                and _sps_matches(words[2], "labels"):
            if not _sps_value_labels(tokens[3:], harvest, add=True):
                harvest.skipped_statements += 1
    if not harvest.variable_labels and not harvest.values \
            and not harvest.string_values:
        return None, "no label statements"
    return harvest, ""


def _sps_variable_labels(tokens: list[tuple[str, str]],
                         harvest: SPSHarvest) -> bool:
    """var 'label' [/ var 'label'] ... One label per variable."""
    index = 0
    seen = False
    while index < len(tokens):
        kind, value = tokens[index]
        if kind == "slash":
            index += 1
            continue
        if kind != "word":
            return False
        if index + 1 >= len(tokens) or tokens[index + 1][0] != "quote":
            return False
        text = " ".join(tokens[index + 1][1].split())
        if text:
            harvest.variable_labels.setdefault(value.lower(), text)
            seen = True
        index += 2
    return seen


def _sps_value_labels(tokens: list[tuple[str, str]], harvest: SPSHarvest,
                      add: bool) -> bool:
    """Groups split on '/': varlist, then value 'label' pairs.

    Plain VALUE LABELS replaces the harvested set for its variables (the
    SPSS semantics); ADD VALUE LABELS merges. A varlist carrying TO is a
    range this parser does not resolve: that GROUP is skipped and
    counted, and TO is never read as a variable name.
    """
    groups: list[list[tuple[str, str]]] = [[]]
    for token in tokens:
        if token[0] == "slash":
            groups.append([])
        else:
            groups[-1].append(token)
    seen = False
    for group in groups:
        if not group:
            continue
        names: list[str] = []
        index = 0
        while index < len(group) and group[index][0] == "word" \
                and _sps_int_key(group[index][1]) is None:
            names.append(group[index][1].lower())
            index += 1
        if any(name == "to" for name in names):
            harvest.skipped_groups += 1
            continue
        if not names or index >= len(group):
            harvest.skipped_groups += 1
            continue
        ints: dict[str, str] = {}
        strings: dict[str, str] = {}
        ok = True
        while index < len(group):
            kind, value = group[index]
            if index + 1 >= len(group) or group[index + 1][0] != "quote":
                ok = False
                break
            label = " ".join(group[index + 1][1].split())
            if kind == "word" and _sps_int_key(value) is not None:
                ints[_sps_int_key(value)] = label
            else:
                key = value if kind == "quote" else value
                strings[key.strip()] = label
            index += 2
        if not ok or (not ints and not strings):
            harvest.skipped_groups += 1
            continue
        for name in names:
            if add:
                harvest.values.setdefault(name, {}).update(ints)
                harvest.string_values.setdefault(name, {}).update(strings)
            else:
                harvest.values[name] = dict(ints)
                harvest.string_values[name] = dict(strings)
        seen = True
    return seen
