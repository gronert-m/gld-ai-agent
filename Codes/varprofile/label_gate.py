"""The label gate: whether each dataset carries its variable labels.

harmonization-prep runs this check before the dataset classification when
the variable and categories profile did not run. The classification reads
the variable labels to say what a dataset is. A dataset whose variables
mostly have no label gives the model names only, and the owner does not
want a classification built on names only.

A dataset is UNLABELLED when more than UNLABELLED_SHARE of its variables
have no real variable label. The same share holds for every file, small
files included. A label is not real when it is empty, when it holds only
spaces, or when it only repeats the variable name
(category_labels.is_real_variable_label).

The check reads the file header only: the variable names and the
variable labels. It reads no data value, and it returns counts.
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

# More than this share of the variables without a real label makes a
# dataset unlabelled. The owner's rule: "same just 50", for every file.
UNLABELLED_SHARE = 0.5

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
    """{"file", "variables", "without_label"} for one .dta. Counts only."""
    labels = read_labels(path)
    without = sum(not category_labels.is_real_variable_label(name, label)
                  for name, label in labels.items())
    return {"file": Path(path).name, "variables": len(labels),
            "without_label": without}


def is_unlabelled(counts: dict) -> bool:
    """More than UNLABELLED_SHARE of the variables have no real label."""
    variables = int(counts.get("variables") or 0)
    without = int(counts.get("without_label") or 0)
    return variables > 0 and without > UNLABELLED_SHARE * variables


def line(counts: dict) -> str:
    """One dataset as the gate says it: "hh.dta: 180 of 200 variables have
    no label"."""
    variables = int(counts.get("variables") or 0)
    noun = "variable has" if variables == 1 else "variables have"
    return (f"{counts['file']}: {int(counts.get('without_label') or 0)} of "
            f"{variables} {noun} no label")


def check(paths: Iterable[Path | str]) -> dict:
    """The gate over every dataset.

    Returns {"datasets": [counts, ...], "unlabelled": [counts, ...],
    "unreadable": [{"file", "error"}, ...]}. A file whose header cannot be
    read is named and does not count as unlabelled: only a count blocks.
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
        if is_unlabelled(counts):
            out["unlabelled"].append(counts)
    return out
