"""Harvest variable and value labels from the files a survey ships with.

A label found in a Stata do-file or a .dct dictionary is a FACT: somebody
wrote ``label variable income "Monthly income"`` and that is what the
variable means. A label inferred by reading a questionnaire is a PROPOSAL.
This module does only the first kind, so the completeness check can exhaust
every exact source before it asks a model to guess.

Two formats are parsed:

  * Stata command files (.do, .ado) - ``label variable``, ``label define``,
    and ``label values``, in their full and abbreviated spellings.
  * Stata dictionaries (.dct) - the trailing quoted string on a column line
    is that variable's label.

Nothing here executes anything. The files are read as text and matched, so a
hostile do-file is inert: the worst it can do is offer a wrong label, which
is then shown to a person like every other proposal.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

# label variable x "..."  /  label var x "..."  /  lab var x "..."
_VAR_LABEL = re.compile(
    r"""^\s*(?:la|lab|labe|label)\s+(?:v|va|var|vari|variab|variabl|variable)\s+
        (?P<name>[A-Za-z_][A-Za-z0-9_]*)\s+
        "(?P<label>[^"]*)" """,
    re.IGNORECASE | re.VERBOSE | re.MULTILINE,
)

# label define lblname 1 "Male" 2 "Female" [, modify add replace]
_LABEL_DEFINE = re.compile(
    r"""^\s*(?:la|lab|labe|label)\s+(?:de|def|defi|defin|define)\s+
        (?P<name>[A-Za-z_][A-Za-z0-9_]*)\s+
        (?P<body>.+?)$""",
    re.IGNORECASE | re.VERBOSE | re.MULTILINE,
)
_PAIR = re.compile(r'(-?\d+)\s+"((?:[^"\\]|\\.)*)"')

# label values sex sexlbl  /  lab val sex sexlbl
_LABEL_VALUES = re.compile(
    r"""^\s*(?:la|lab|labe|label)\s+(?:val|valu|value|values)\s+
        (?P<names>[A-Za-z_][A-Za-z0-9_ ]*?)\s+
        (?P<lblname>[A-Za-z_][A-Za-z0-9_]*)\s*$""",
    re.IGNORECASE | re.VERBOSE | re.MULTILINE,
)

# A .dct column line ends with the variable's label in quotes:
#   _column(5)  byte  sex  %1f  "Sex of respondent"
_DCT_LINE = re.compile(
    r"""^\s*(?:_column\(\d+\)\s+)?
        (?:byte|int|long|float|double|str\d*|str)\s+
        (?P<name>[A-Za-z_][A-Za-z0-9_]*)\s+
        (?:%[^\s]+\s+)?
        "(?P<label>[^"]*)" """,
    re.IGNORECASE | re.VERBOSE | re.MULTILINE,
)

SOURCE_EXTENSIONS = {".do", ".ado", ".dct"}
MAX_SOURCE_BYTES = 4_000_000


@dataclass
class Harvest:
    """Everything exactly stated by the survey's own command files."""

    variable_labels: dict[str, str] = field(default_factory=dict)
    value_label_sets: dict[str, dict[int, str]] = field(default_factory=dict)
    variable_to_set: dict[str, str] = field(default_factory=dict)
    # variable/set name -> the file it was stated in, for the evidence trail
    provenance: dict[str, str] = field(default_factory=dict)

    def value_labels_for(self, variable: str) -> dict[int, str]:
        """The value map a variable would get, following its label set."""
        name = self.variable_to_set.get(variable)
        if name is None:
            return {}
        return dict(self.value_label_sets.get(name, {}))


def _strip_comments(text: str) -> str:
    """Remove Stata comments so a commented-out label is never harvested."""
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.DOTALL)
    out = []
    for line in text.splitlines():
        stripped = line.lstrip()
        if stripped.startswith("*") or stripped.startswith("//"):
            continue
        out.append(re.sub(r"\s//.*$", "", line))
    return "\n".join(out)


def parse_text(text: str, origin: str, into: Harvest) -> None:
    """Add every label stated in one file's text to the harvest."""
    text = _strip_comments(text)

    for match in _VAR_LABEL.finditer(text):
        name = match.group("name")
        into.variable_labels[name] = match.group("label")
        into.provenance[f"var:{name}"] = origin

    for match in _LABEL_DEFINE.finditer(text):
        set_name = match.group("name")
        pairs = {}
        for value, label in _PAIR.findall(match.group("body")):
            pairs[int(value)] = label.replace('\\"', '"')
        if not pairs:
            continue
        # A later "modify"/"add" of the same set extends it rather than
        # replacing it, which is how Stata itself behaves.
        into.value_label_sets.setdefault(set_name, {}).update(pairs)
        into.provenance[f"set:{set_name}"] = origin

    for match in _LABEL_VALUES.finditer(text):
        set_name = match.group("lblname")
        for name in match.group("names").split():
            into.variable_to_set[name] = set_name


def parse_dct(text: str, origin: str, into: Harvest) -> None:
    for match in _DCT_LINE.finditer(text):
        name = match.group("name")
        label = match.group("label").strip()
        if label and name not in into.variable_labels:
            into.variable_labels[name] = label
            into.provenance[f"var:{name}"] = origin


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
        if any(part.startswith(".") for part in path.relative_to(root).parts):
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
