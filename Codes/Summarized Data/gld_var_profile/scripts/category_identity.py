"""Lossless category identities shared by profile refresh and label application."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
import re
from typing import Any, Mapping

_NUMERIC_STORAGE = {"byte", "int", "long", "float", "double"}


def value_kind(row: Mapping[str, Any], metadata: Mapping[str, Any]) -> str:
    """Resolve a declared type; never infer a string code's type from its digits."""
    declared = row.get("value_kind")
    if declared is not None and str(declared):
        if declared not in {"string", "numeric"}:
            raise ValueError(f"unknown category value_kind: {declared!r}")
        kind = str(declared)
    else:
        kind = ""
    storage = str(metadata.get("storage_type") or "")
    stored_kind = ("string" if re.fullmatch(r"str(?:[0-9]+|L)", storage)
                   else "numeric" if storage in _NUMERIC_STORAGE else "")
    if kind and stored_kind and kind != stored_kind:
        raise ValueError(f"category value_kind {kind!r} conflicts with storage_type {storage!r}")
    if kind or stored_kind:
        return kind or stored_kind
    raise ValueError("category value type is unknown; supply value_kind or storage_type")


def value_key(value: Any, kind: str) -> str:
    """Return a typed key without float conversion, trimming, or decimal rounding."""
    if kind == "string":
        # An Excel numeric cell cannot establish whether the original code was
        # '01' or '1'. Keep that ambiguity visible during legacy refreshes.
        if not isinstance(value, str):
            raise ValueError(f"string category is not stored as text: {value!r}")
        return "string:" + value
    if kind != "numeric":
        raise ValueError(f"unknown category value_kind: {kind!r}")
    text = str(value)
    if re.fullmatch(r"\.[a-z]?", text):
        return "numeric:" + text
    try:
        number = Decimal(text)
    except (InvalidOperation, ValueError):
        raise ValueError(f"invalid numeric category: {value!r}") from None
    if not number.is_finite():
        raise ValueError(f"nonfinite numeric category: {value!r}")
    sign, digits, exponent = number.as_tuple()
    # Decimal.normalize() rounds to the current context's precision. Removing
    # trailing zeros from the exact tuple keeps arbitrarily long codes distinct.
    digits = list(digits)
    if not any(digits):
        return "numeric:0"
    while digits[-1] == 0:
        digits.pop()
        exponent += 1
    coefficient = ("-" if sign else "") + "".join(map(str, digits))
    return f"numeric:{coefficient}e{exponent}"
