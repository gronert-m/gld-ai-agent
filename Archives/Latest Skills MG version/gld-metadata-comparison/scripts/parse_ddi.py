"""Parse a DDI 1.2.2 codebook (Nesstar XML) into normalized metadata.

Fully deterministic (stdlib xml.etree). Optionally reads the companion
study-level JSON for the documented number of records.
"""

from __future__ import annotations

import json
import os
import xml.etree.ElementTree as ET
from typing import Optional

from common import make_metadata, make_variable, quarter_key

DDI_NS = "{http://www.icpsr.umich.edu/DDI}"


def _text(elem) -> str:
    if elem is None or elem.text is None:
        return ""
    return " ".join(elem.text.split())


def _first_child_text(var, tag) -> str:
    child = var.find(DDI_NS + tag)
    return _text(child)


def _range(var):
    rng = var.find(DDI_NS + "valrng")
    if rng is None:
        return None, None
    r = rng.find(DDI_NS + "range")
    if r is None:
        return None, None

    def _num(x):
        if x is None or x == "":
            return None
        try:
            f = float(x)
            return int(f) if f.is_integer() else f
        except ValueError:
            return None

    return _num(r.get("min")), _num(r.get("max"))


def _sumstats(var):
    """Return (n_valid, n_missing) using UNWEIGHTED sumStat elements only."""
    n_valid = n_missing = None
    for st in var.findall(DDI_NS + "sumStat"):
        if st.get("wgtd"):  # skip weighted stats
            continue
        kind = st.get("type")
        val = _text(st)
        try:
            ival = int(float(val))
        except (TypeError, ValueError):
            continue
        if kind == "vald":
            n_valid = ival
        elif kind == "invd":
            n_missing = ival
    return n_valid, n_missing


def _value_labels(var):
    labels = {}
    for cat in var.findall(DDI_NS + "catgry"):
        code = _text(cat.find(DDI_NS + "catValu"))
        label = _text(cat.find(DDI_NS + "labl"))
        documented_missing = (cat.get("missing") or "").strip().lower() in (
            "y", "yes", "true", "1")
        textual_missing = code.casefold() in ("sysmiss", "system missing")
        if code == "" or documented_missing or textual_missing:
            continue
        lab = label
        labels[code] = lab
    return labels


def _universe(var) -> str:
    uni = var.find(DDI_NS + "universe")
    return _text(uni)


def _var_type(var) -> str:
    vf = var.find(DDI_NS + "varFormat")
    if vf is not None:
        t = (vf.get("type") or "").lower()
        if t == "character":
            return "string"
        if t == "numeric":
            return "numeric"
    intrvl = (var.get("intrvl") or "").lower()
    if intrvl in ("discrete", "contin"):
        return "numeric"
    return "unknown"


def _n_obs(root) -> Optional[int]:
    for cq in root.iter(DDI_NS + "caseQnty"):
        try:
            return int(_text(cq))
        except (TypeError, ValueError):
            continue
    return None


def parse_ddi_xml(path: str) -> dict:
    """Parse a DDI XML codebook into normalized metadata."""
    tree = ET.parse(path)
    root = tree.getroot()

    variables = []
    for order, var in enumerate(root.iter(DDI_NS + "var")):
        name = var.get("name")
        if not name:
            continue
        rmin, rmax = _range(var)
        n_valid, n_missing = _sumstats(var)
        variables.append(
            make_variable(
                name=name,
                order=order,
                label=_first_child_text(var, "labl"),
                type=_var_type(var),
                value_labels=_value_labels(var),
                range_min=rmin,
                range_max=rmax,
                n_valid=n_valid,
                n_missing=n_missing,
                universe=_universe(var),
            )
        )

    source = {
        "kind": "ddi",
        "path": path,
        "format": "xml",
        "n_obs": _n_obs(root),
        "n_vars": len(variables),
        "n_households": None,
        "quarter_key": quarter_key(os.path.basename(path)),
    }
    return make_metadata(source, variables)


def read_ddi_json(path: str) -> dict:
    """Read the study-level DDI JSON (title, sampling, etc.). Best-effort."""
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    study = data.get("study_desc", {})
    title = study.get("title_statement", {}).get("title")
    return {"title": title, "raw": data, "quarter_key": quarter_key(os.path.basename(path))}


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Parse a DDI XML codebook.")
    ap.add_argument("path")
    ap.add_argument("--out")
    args = ap.parse_args()

    result = parse_ddi_xml(args.path)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
    else:
        print(text[:4000])

