"""The compare of minlaborage after the labor clean-up of the GLD template.

Added (2026-11-14, the minlaborage compare). Owner, 2026-11-13: "ok then maybe
lets just fix for minlaborage then". Section 8.13 of the pinned GLD template
has a block "Correction min age". The block blanks minlaborage and 100 other
variables in each row with a known age below minlaborage. The replay of the
export check keeps the approved value of minlaborage in each row. So the final
compare flags each survey with one person whose known age is below
minlaborage.

compare_values applies the clean-up to the minlaborage list of the replay
before the final compare. It reads the labor block of the template first. If
the block has a form that the code cannot apply, the function keeps the values
and returns FLAG. A check flags and never blocks, so no error of the template
or of the data leaves this module.

template_adapter reads only the education block "Correction min age". This
module reads the labor block with the same method, and it changes neither
template_adapter nor checker_layer.
"""
from __future__ import annotations

from pathlib import Path
import re
import sys
from typing import Any, Mapping, Sequence

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import checker_layer  # noqa: E402
import template_adapter  # noqa: E402

FLAG = ("The final compare does not apply the labor clean-up of the GLD "
        "template to minlaborage. Code could not read or apply that block. A "
        "difference of minlaborage can come from that block.")

_HEADER = "8.13: Labour cleanup"
_START = "*<_% Correction min age_>"
_END = "*</_% Correction min age_>"
_LIST = re.compile(r'local\s+lab_vars\s+"(?P<names>[A-Za-z0-9_ ]+)"\Z')
_TEST = (r"\(\s*age\s*<\s*minlaborage\s*&\s*!\s*missing\(\s*age\s*\)"
         r"\s*\)")
# The nine lines after the list are the loop, the numeric test, the numeric
# replace, the text replace and their closing braces.
_LINES = tuple(re.compile(pattern) for pattern in (
    r"foreach\s+lab_var\s+of\s+local\s+lab_vars\s*\{\Z",
    r"cap(?:ture)?\s+confirm\s+numeric\s+variable\s+`lab_var'\Z",
    r"if\s+_rc\s*==\s*0\s*\{\Z",
    r"replace\s+`lab_var'\s*=\s*\.\s+if\s+" + _TEST + r"\Z",
    r"\}\Z",
    r"else\s*\{\Z",
    r"replace\s+`lab_var'\s*=\s*\"\"\s+if\s+" + _TEST + r"\Z",
    r"\}\Z",
    r"\}\Z",
))


def labor_cleanup_names(text: str) -> tuple[str, ...] | None:
    """The names of the list lab_vars in the labor block, or None.

    The block is the first section "Correction min age" after the header
    "8.13: Labour cleanup". The block must hold the list line and the nine
    lines of _LINES only. The function skips comments and blank lines. Any
    other line or a missing block gives None, so the caller never applies a
    block that it did not read in full."""
    header = text.find(_HEADER)
    start = text.find(_START, header) if header >= 0 else -1
    end = text.find(_END, start) if start >= 0 else -1
    if end < 0:
        return None
    body = re.sub(r"/\*.*?\*/", " ", text[start + len(_START):end], flags=re.S)
    lines = []
    for raw in body.splitlines():
        line = raw.split("//", 1)[0].strip()
        if line and not line.startswith("*"):
            lines.append(line)
    listed = _LIST.fullmatch(lines[0]) if lines else None
    if listed is None or len(lines) != len(_LINES) + 1 or not all(
            pattern.fullmatch(line) for pattern, line in zip(_LINES, lines[1:])):
        return None
    return tuple(listed["names"].split())


def compare_values(replay: Mapping[str, Sequence[Any]],
                   template_text: str | None = None) -> tuple[dict, str | None]:
    """The values for the final compare, and a flag line or None.

    Returns (values, flag). The values are a new dict. The function never
    changes ``replay``. The template line is:

        replace minlaborage = . if ( age < minlaborage & !missing(age) )

    A blank age keeps the value, and a blank minlaborage stays blank.

    - If the replay has no age or no minlaborage, the function returns the
      same lists and None.
    - If the block names minlaborage and the code can apply it, the function
      returns the new minlaborage list, the other lists as they are, and None.
    - If the block has another form, the template cannot be read, or the age
      is text, the function returns the same lists and FLAG.

    ``template_text`` is the text of the template. The default is the pinned
    template."""
    values = dict(replay)
    if "age" not in replay or "minlaborage" not in replay:
        return values, None
    try:
        text = template_text if template_text is not None \
            else template_adapter.Template.from_path().text
        names = labor_cleanup_names(text)
        if names is None or "minlaborage" not in names:
            return values, FLAG
        cleaned = checker_layer.apply_fixed_rules(
            "minlaborage", replay["minlaborage"], (("labor_age_known",),),
            {"age": replay["age"], "minlaborage": replay["minlaborage"]})[0]
    except (OSError, ValueError):
        return values, FLAG
    values["minlaborage"] = cleaned
    return values, None
