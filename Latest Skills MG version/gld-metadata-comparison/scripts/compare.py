"""Compare data-derived metadata against documentation-derived metadata.

Deterministic. Produces a structured list of findings, each tagged with a
dimension and a status (agree / flag / disagree). Flags are notes; disagrees
trip the hard-stop gate.
"""

from __future__ import annotations

from typing import Optional

import pandas as pd

from common import normalize_text, variables_by_name
from read_data import find_age_variable


AGREE, FLAG, DISAGREE = "agree", "flag", "disagree"


def _severity(config, key, default):
    return config.get("severity", {}).get(key, default)


def _status_from_severity(config, key, hard_default="disagree"):
    """Map a configured severity label to a status."""
    sev = _severity(config, key, hard_default)
    return DISAGREE if sev == "disagree" else FLAG


def compare(data_meta: dict, doc_meta: dict, config: dict,
            data_df: Optional[pd.DataFrame] = None) -> dict:
    findings = []
    data_vars = variables_by_name(data_meta)
    doc_vars = variables_by_name(doc_meta)
    common = [n for n in data_vars if n in doc_vars]

    findings += _presence_order(data_meta, doc_meta, config)
    findings += _labels(common, data_vars, doc_vars, config)
    findings += _value_labels(common, data_vars, doc_vars, config)
    findings += _ranges(common, data_vars, doc_vars, config)
    findings += _sample_size(data_meta, doc_meta, config)
    findings += _skip_universe(common, data_vars, doc_vars, data_meta, config)

    n_disagree = sum(1 for f in findings if f["status"] == DISAGREE)
    n_flag = sum(1 for f in findings if f["status"] == FLAG)
    return {
        "quarter_key": data_meta["source"].get("quarter_key"),
        "verdict": "PASS" if n_disagree == 0 else "DISAGREEMENTS",
        "n_disagree": n_disagree,
        "n_flag": n_flag,
        "findings": findings,
    }


# --------------------------------------------------------------------------- #
def _presence_order(data_meta, doc_meta, config):
    out = []
    data_vars = variables_by_name(data_meta)
    doc_vars = variables_by_name(doc_meta)
    only_data = [n for n in data_vars if n not in doc_vars]
    only_doc = [n for n in doc_vars if n not in data_vars]
    for n in only_data:
        out.append(_finding("presence", n, "present in data", "absent in documentation",
                            _status_from_severity(config, "missing_variable")))
    for n in only_doc:
        out.append(_finding("presence", n, "absent in data", "present in documentation",
                            _status_from_severity(config, "missing_variable")))

    common = [n for n in data_vars if n in doc_vars]
    data_order = [n for n in (v["name"] for v in
                  sorted(data_meta["variables"], key=lambda v: v["order"])) if n in common]
    doc_order = [n for n in (v["name"] for v in
                 sorted(doc_meta["variables"], key=lambda v: v["order"])) if n in common]
    if data_order != doc_order:
        n_mis = sum(1 for a, b in zip(data_order, doc_order) if a != b)
        out.append(_finding("order", "(all)",
                            f"{n_mis} of {len(common)} common variables differ in position",
                            "documented order", _status_from_severity(config, "variable_order", "flag")))
    return out


def _labels(common, data_vars, doc_vars, config):
    out = []
    for n in common:
        d, o = data_vars[n]["label"], doc_vars[n]["label"]
        if not d or not o:
            continue
        if d == o:
            continue
        nd, no = normalize_text(d), normalize_text(o)
        if nd == no:
            out.append(_finding("label", n, d, o,
                                _status_from_severity(config, "label_normalized_only", "flag")))
        elif nd and no and (nd.startswith(no) or no.startswith(nd)):
            # One label is a prefix of the other: typically storage truncation
            # (e.g. Stata's 80-character variable-label limit) or a split
            # sub-item. Treat as a note, not a gate.
            out.append(_finding("label", n, d, o,
                                _status_from_severity(config, "label_truncation", "flag")))
        else:
            out.append(_finding("label", n, d, o,
                                _status_from_severity(config, "label_mismatch")))
    return out


def _value_labels(common, data_vars, doc_vars, config):
    out = []
    for n in common:
        d = data_vars[n]["value_labels"]
        o = doc_vars[n]["value_labels"]
        if not d and not o:
            continue
        codes_d, codes_o = set(d), set(o)
        if codes_d and codes_o and codes_d != codes_o:
            out.append(_finding("value_labels", n,
                                f"codes {sorted(codes_d)}", f"codes {sorted(codes_o)}",
                                _status_from_severity(config, "value_label_codes")))
        # label text differences on shared codes
        text_diffs = []
        for c in sorted(codes_d & codes_o):
            if d[c] and o[c] and normalize_text(d[c]) != normalize_text(o[c]):
                text_diffs.append({"code": c, "data": d[c], "doc": o[c]})
        if text_diffs:
            out.append(_finding("value_labels", n,
                                "; ".join(f"{t['code']}={t['data']}" for t in text_diffs),
                                "; ".join(f"{t['code']}={t['doc']}" for t in text_diffs),
                                _status_from_severity(config, "value_label_text", "flag")))
    return out


def _ranges(common, data_vars, doc_vars, config):
    out = []
    for n in common:
        drng = data_vars[n]["range"]
        orng = doc_vars[n]["range"]
        dmin, dmax = drng.get("min"), drng.get("max")
        omin, omax = orng.get("min"), orng.get("max")
        if omin is None and omax is None:
            continue
        if dmin is None and dmax is None:
            continue
        out_of_bounds = False
        if omin is not None and dmin is not None and dmin < omin:
            out_of_bounds = True
        if omax is not None and dmax is not None and dmax > omax:
            out_of_bounds = True
        if out_of_bounds:
            out.append(_finding("range", n,
                                f"[{dmin}, {dmax}]", f"[{omin}, {omax}]",
                                _status_from_severity(config, "range_out_of_bounds")))
    return out


def _sample_size(data_meta, doc_meta, config):
    out = []
    d_obs = data_meta["source"].get("n_obs")
    o_obs = doc_meta["source"].get("n_obs")
    tol = float(config.get("thresholds", {}).get("sample_size_pct", 10.0))
    if d_obs is not None and o_obs:
        pct = abs(d_obs - o_obs) / o_obs * 100.0
        status = AGREE if pct <= tol else _status_from_severity(config, "sample_size")
        f = _finding("sample_size", "(observations)", d_obs, o_obs, status)
        f["pct"] = round(pct, 3)
        out.append(f)
    return out


def _skip_universe(common, data_vars, doc_vars, data_meta, config, data_df=None):
    """Count-based skip/universe check.

    numerator   = |data_n_valid - doc_n_valid|
    denominator = adult (15+) population if an age variable is present,
                  else total number of observations.
    """
    out = []
    thr = float(config.get("thresholds", {}).get("skip_violation_pct", 1.0))

    denom = data_meta["source"].get("n_obs")
    denom_basis = "total observations"
    n_adults = data_meta["source"].get("n_adults")
    age_name = data_meta["source"].get("age_var")
    if n_adults:
        denom = n_adults
        denom_basis = f"15+ population (var '{age_name}')"

    if not denom:
        return out

    for n in common:
        dv = data_vars[n]["n_valid"]
        ov = doc_vars[n]["n_valid"]
        if dv is None or ov is None:
            continue
        num = abs(dv - ov)
        if num == 0:
            continue
        pct = num / denom * 100.0
        if pct <= thr:
            continue
        f = _finding("skip_universe", n,
                     f"data valid N={dv}", f"documented valid N={ov}",
                     _status_from_severity(config, "skip_universe", "flag"))
        f["numerator"] = num
        f["denominator"] = denom
        f["denominator_basis"] = denom_basis
        f["pct"] = round(pct, 3)
        f["universe"] = doc_vars[n]["universe"]
        out.append(f)
    return out


def _finding(dimension, variable, data_value, doc_value, status):
    return {
        "dimension": dimension,
        "variable": variable,
        "data": data_value,
        "doc": doc_value,
        "status": status,
    }


# --------------------------------------------------------------------------- #
# Questionnaire tier: compare a data file's variables against a combined
# questionnaire dictionary. Codes (block + number) are unique within a
# questionnaire but can be reused across modules/phases with different meanings,
# so a code may have several definitions; the one whose label best matches the
# data variable is chosen, and a reused code never hard-gates.
# --------------------------------------------------------------------------- #
def compare_against_questionnaire(data_meta: dict, qdict: dict, config: dict) -> dict:
    """Return {findings, alignment, summary} for one data unit vs the
    questionnaire dictionary."""
    primary = variables_by_name(qdict)
    variants = qdict.get("variants", {})
    findings = []
    alignment = []
    matched = 0
    range_issues = 0

    for v in data_meta["variables"]:
        candidates = variants.get(v["name"])
        if not candidates:
            candidates = [primary[v["name"]]] if v["name"] in primary else []
        dmin, dmax = v["range"].get("min"), v["range"].get("max")
        row = {
            "variable": v["name"],
            "data_label": v["label"],
            "data_range": [dmin, dmax],
            "n_valid": v["n_valid"],
            "q_code": None,
            "q_label": "",
            "q_options": {},
            "status": "unmatched",
        }
        if not candidates:
            findings.append(_finding(
                "questionnaire_match", v["name"],
                f"observed [{dmin}, {dmax}]", "no questionnaire entry (derived/unknown)",
                _status_from_severity(config, "questionnaire_unmatched", "flag")))
            alignment.append(row)
            continue

        matched += 1
        q = _best_match(v["label"], candidates)
        ambiguous = _ambiguous(candidates)
        amb_note = f" [reused code: defined in {len(candidates)} questionnaires]" if ambiguous else ""
        qmin, qmax = q["range"].get("min"), q["range"].get("max")
        row.update({"q_code": q["name"], "q_label": q["label"],
                    "q_options": q["value_labels"], "status": "agree"})
        if ambiguous:
            row["ambiguous"] = True
        # Only range-check genuinely categorical questionnaire items (a contiguous
        # code list of >= 2 options). Numeric/open variables that merely picked up
        # a stray option fragment, or whose data far overshoots the codes, are
        # skipped to avoid false positives. A reused (ambiguous) code never
        # hard-gates — its range issues are downgraded to flags.
        if _categorical(q) and dmin is not None and dmax is not None:
            qmin_i, qmax_i = int(qmin), int(qmax)
            numeric_like = (dmax - qmax_i) > max(20, qmax_i)
            if not numeric_like:
                if dmax > qmax_i:
                    sev = _status_from_severity(config, "questionnaire_range_out_of_bounds")
                    if ambiguous:
                        sev = FLAG
                    if sev == DISAGREE:
                        row["status"] = "disagree"
                        range_issues += 1
                    elif row["status"] != "disagree":
                        row["status"] = FLAG
                    findings.append(_finding(
                        "questionnaire_range", v["name"],
                        f"observed max {dmax}",
                        f"above documented options [{qmin_i}, {qmax_i}]: "
                        f"{_fmt_opts(q['value_labels'])}{amb_note}",
                        sev))
                if dmin < qmin_i:
                    # Data uses a code below the documented options — most often a
                    # 0 = non-response / non-applicable convention absent from the
                    # questionnaire. Reported as its own finding for the harmonizer.
                    st = _status_from_severity(config, "questionnaire_undocumented_code", "flag")
                    if row["status"] != "disagree":
                        row["status"] = st
                    findings.append(_finding(
                        "questionnaire_undocumented_code", v["name"],
                        f"observed min {dmin} (code not in questionnaire)",
                        f"documented options start at {qmin_i}: "
                        f"{_fmt_opts(q['value_labels'])}{amb_note}",
                        st))
        alignment.append(row)

    total = len(data_meta["variables"])
    summary = {
        "n_data_vars": total,
        "n_matched": matched,
        "n_unmatched": total - matched,
        "n_range_issues": range_issues,
        "pct_matched": round(100.0 * matched / total, 1) if total else 0.0,
    }
    n_disagree = sum(1 for f in findings if f["status"] == DISAGREE)
    n_flag = sum(1 for f in findings if f["status"] == FLAG)
    return {"findings": findings, "alignment": alignment, "summary": summary,
            "n_disagree": n_disagree, "n_flag": n_flag}


def _fmt_opts(options: dict, limit: int = 6) -> str:
    items = list(options.items())[:limit]
    more = "" if len(options) <= limit else " …"
    return "; ".join(f"{k}={v}" for k, v in items) + more


def _categorical(q: dict) -> bool:
    """True if the questionnaire options are a contiguous code list of >= 2
    values (a genuine category set), not a stray fragment or numeric field."""
    try:
        opts = sorted(int(k) for k in q["value_labels"])
    except (ValueError, TypeError):
        return False
    return len(opts) >= 2 and opts == list(range(opts[0], opts[-1] + 1))


def _best_match(data_label: str, candidates: list) -> dict:
    """Pick the questionnaire definition whose label best matches the data
    variable's label (normalised token overlap). Ties keep the first (earliest
    questionnaire). Used to disambiguate a code reused across modules."""
    if len(candidates) == 1:
        return candidates[0]
    data_tokens = set(normalize_text(data_label).split())
    best, best_score = candidates[0], -1.0
    for c in candidates:
        c_tokens = set(normalize_text(c["label"]).split())
        union = data_tokens | c_tokens
        score = (len(data_tokens & c_tokens) / len(union)) if union else 0.0
        if score > best_score:
            best_score, best = score, c
    return best


def _ambiguous(candidates: list) -> bool:
    """True if a code has several definitions with different option sets."""
    if len(candidates) <= 1:
        return False
    signatures = {tuple(sorted((c["value_labels"] or {}).keys())) for c in candidates}
    return len(signatures) > 1

