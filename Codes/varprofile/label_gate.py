"""The label list: the variables of each dataset that have no label.

harmonization-prep runs this check before the dataset classification when
the variable and categories profile did not run. It lists the variables
with no real variable label and asks whether to add labels. The labels are
optional. The owner, 2026-10-02: "don't make labels mandatory in the data
label proposal stage, it should list down, these are the variables without
a label, truncated only until 15... do you want to add labels? It should
ask that". So nothing here stops a run. Until 2026-10-02 this module was
the label gate: a dataset with more than half of its variables unlabelled
stopped the classification.

A label is not real when it is empty, when it holds only spaces, or when
it only repeats the variable name (category_labels.is_real_variable_label).

The check reads the file header only: the variable names and the
variable labels. It reads no data value, and it returns counts and
variable names.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Iterable

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

# At import time: the prep runner removes this folder from sys.path after
# its imports.
import category_labels  # noqa: E402

# The most variable names that the list shows. The rest is "and N more".
# The owner: "truncated only until 15".
LIST_LIMIT = 15

# The encoding tried when a file's own declaration is wrong, as in
# python_profiles.
FALLBACK_ENCODING = "WINDOWS-1252"


def read_labels(path: Path | str) -> dict[str, str]:
    """{variable name: variable label} from the header of one .dta."""
    import pyreadstat  # noqa: PLC0415

    try:
        _, meta = pyreadstat.read_dta(str(path), metadataonly=True)
    except UnicodeDecodeError:
        _, meta = pyreadstat.read_dta(str(path), metadataonly=True,
                                      encoding=FALLBACK_ENCODING)
    labels = list(meta.column_labels or [])
    names = list(meta.column_names or [])
    labels += [None] * (len(names) - len(labels))
    return {str(name): ("" if label is None else str(label))
            for name, label in zip(names, labels)}


def count(path: Path | str) -> dict:
    """{"file", "variables", "without_label", "names"} for one .dta.

    ``names`` holds the variables with no real label, in file order. It
    holds names only, never a data value.
    """
    labels = read_labels(path)
    names = [name for name, label in labels.items()
             if not category_labels.is_real_variable_label(name, label)]
    return {"file": Path(path).name, "variables": len(labels),
            "without_label": len(names), "names": names}


def has_unlabelled(counts: dict) -> bool:
    """At least one variable of the dataset has no real label."""
    return int(counts.get("without_label") or 0) > 0


def listing(unlabelled: Iterable[dict], limit: int = LIST_LIMIT) -> list[str]:
    """The lines that list the variables with no label.

    One line per dataset, "hh.dta: v2, v3", with at most ``limit`` names
    over all the lines. When more variables have no label, a last line says
    "and N more." A dataset whose names are all past the limit gets no
    line of its own; it counts in N.
    """
    lines: list[str] = []
    shown = 0
    hidden = 0
    for counts in unlabelled:
        names = [str(name) for name in counts.get("names") or []]
        room = max(limit - shown, 0)
        if room and names:
            lines.append(f"{counts['file']}: " + ", ".join(names[:room]))
        shown += min(room, len(names))
        hidden += max(len(names) - room, 0)
    if hidden:
        lines.append(f"and {hidden:,} more.")
    return lines


def line(counts: dict) -> str:
    """One dataset as a count: "hh.dta: 180 of 200 variables have no
    label"."""
    variables = int(counts.get("variables") or 0)
    noun = "variable has" if variables == 1 else "variables have"
    return (f"{counts['file']}: {int(counts.get('without_label') or 0)} of "
            f"{variables} {noun} no label")


def check(paths: Iterable[Path | str]) -> dict:
    """The label list over every dataset.

    Returns {"datasets": [counts, ...], "unlabelled": [counts, ...],
    "unreadable": [{"file", "error"}, ...]}. "unlabelled" holds each
    dataset with at least one variable with no real label. A file whose
    header cannot be read is named, and its variables are not listed.
    """
    out: dict = {"datasets": [], "unlabelled": [], "unreadable": []}
    for path in paths:
        try:
            counts = count(path)
        except Exception as exc:  # noqa: BLE001 - one unreadable file
            out["unreadable"].append({"file": Path(path).name,
                                      "error": type(exc).__name__})
            continue
        out["datasets"].append(counts)
        if has_unlabelled(counts):
            out["unlabelled"].append(counts)
    return out
