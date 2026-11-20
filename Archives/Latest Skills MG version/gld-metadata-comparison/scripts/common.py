"""Shared helpers and the normalized-metadata schema for the GLD
metadata-comparison review.

Both the data reader (read_data.py) and the documentation parsers
(parse_ddi.py, parse_questionnaire.py) emit the SAME structure so that the
comparison code (compare.py) is agnostic to the source format.

Normalized metadata schema (plain JSON-serialisable dicts)
----------------------------------------------------------
{
  "source": {
      "kind":        "data" | "ddi" | "questionnaire",
      "path":        "<file path>",
      "format":      "dta" | "sav" | "csv" | "xml" | "json" | "pdf" | ...,
      "n_obs":       <int|None>,      # documented / observed number of records
      "n_vars":      <int|None>,
      "n_households":<int|None>,
      "quarter_key": "<e.g. 3T2024|None>",
  },
  "variables": [
      {
        "name":         "<str>",
        "order":        <int>,               # 0-based position
        "label":        "<str|''>",
        "type":         "numeric" | "string" | "unknown",
        "value_labels": {"<code>": "<label>", ...},   # codes canonicalised to str
        "range":        {"min": <num|None>, "max": <num|None>},
        "n_valid":      <int|None>,           # non-missing count (observed or documented)
        "n_missing":    <int|None>,
        "universe":     "<str|''>",           # who is asked (skip logic), docs only
      },
      ...
  ],
}
"""

from __future__ import annotations

import re
import unicodedata
from typing import Optional

try:  # Python 3.11+
    import tomllib
except ModuleNotFoundError:  # pragma: no cover
    tomllib = None


# --------------------------------------------------------------------------- #
# Text / code normalisation
# --------------------------------------------------------------------------- #
_ENUM_PREFIX = re.compile(r"^\s*\d+[\.\)\-:]\s*")
_WS = re.compile(r"\s+")
_NON_ALNUM = re.compile(r"[^0-9a-z ]+")


def strip_accents(text: str) -> str:
    """Return *text* without diacritics."""
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def normalize_text(text: Optional[str], drop_enum_prefix: bool = True) -> str:
    """Deterministic label normalisation for comparison.

    Lower-cases, strips accents and punctuation, collapses whitespace and,
    optionally, drops a leading enumerator such as ``1.`` or ``2)``.
    """
    if text is None:
        return ""
    out = str(text).strip()
    if drop_enum_prefix:
        out = _ENUM_PREFIX.sub("", out)
    out = strip_accents(out).lower()
    out = _NON_ALNUM.sub(" ", out)
    out = _WS.sub(" ", out).strip()
    return out


def code_key(value) -> str:
    """Canonicalise a value-label code to a stable string key.

    ``1.0`` -> ``"1"``, ``669`` -> ``"669"``, ``"2"`` -> ``"2"``.
    """
    if value is None:
        return ""
    try:
        f = float(value)
        if f.is_integer():
            return str(int(f))
        return repr(f)
    except (TypeError, ValueError):
        return str(value).strip()


def keyword_match(name: str, label: str, keywords) -> bool:
    """True if any *keyword* appears in the normalised name or label."""
    hay = normalize_text(name, drop_enum_prefix=False) + " " + normalize_text(label)
    return any(normalize_text(k, drop_enum_prefix=False) in hay for k in keywords)


# --------------------------------------------------------------------------- #
# Schema builders
# --------------------------------------------------------------------------- #
def make_variable(
    name: str,
    order: int,
    label: str = "",
    type: str = "unknown",
    value_labels: Optional[dict] = None,
    range_min=None,
    range_max=None,
    n_valid=None,
    n_missing=None,
    universe: str = "",
) -> dict:
    return {
        "name": name,
        "order": order,
        "label": (label or "").strip(),
        "type": type,
        "value_labels": {code_key(k): (str(v).strip() if v is not None else "")
                         for k, v in (value_labels or {}).items()},
        "range": {"min": range_min, "max": range_max},
        "n_valid": n_valid,
        "n_missing": n_missing,
        "universe": (universe or "").strip(),
    }


def make_metadata(source: dict, variables: list) -> dict:
    return {"source": source, "variables": variables}


def variables_by_name(meta: dict) -> dict:
    return {v["name"]: v for v in meta.get("variables", [])}


# --------------------------------------------------------------------------- #
# Config
# --------------------------------------------------------------------------- #
def load_config(path: str) -> dict:
    """Load a TOML config file (stdlib tomllib)."""
    if tomllib is None:  # pragma: no cover
        raise RuntimeError("tomllib is required (Python 3.11+).")
    with open(path, "rb") as fh:
        return tomllib.load(fh)


# --------------------------------------------------------------------------- #
# Quarter-key parsing (agnostic pairing of data files to documentation)
# --------------------------------------------------------------------------- #
_QUARTER = re.compile(r"(?P<t>[1-4])\s*[tTqQ]\s*[_\-]?\s*(?P<y>\d{4})", re.IGNORECASE)
_QUARTER_ALT = re.compile(r"(?P<y>\d{4})\s*[_\-]?\s*[tTqQ]?\s*(?P<t>[1-4])\b")


def quarter_key(text: str) -> Optional[str]:
    """Extract a canonical ``<t>T<yyyy>`` key from a filename, or None.

    Examples: ``ECE_3T2024`` -> ``3T2024``; ``BOL-INE-ECE-2T2024`` -> ``2T2024``.
    """
    if not text:
        return None
    m = _QUARTER.search(text)
    if m:
        return f"{m.group('t')}T{m.group('y')}"
    m = _QUARTER_ALT.search(text)
    if m:
        return f"{m.group('t')}T{m.group('y')}"
    return None
