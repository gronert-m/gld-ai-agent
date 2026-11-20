"""Render the consolidated metadata-comparison report (Markdown) and a
machine-readable JSON sidecar.

The Markdown has two halves:
  * Machine verdict (deterministic tables).
  * "User Input Required"  one parseable ITEM block per disagreement, with
    placeholders a later step reads once the user fills them in.
"""

from __future__ import annotations

import json
import os
from datetime import date

DIM_TITLES = {
    "presence": "Variable presence",
    "order": "Variable order",
    "label": "Variable labels",
    "value_labels": "Value labels / categories",
    "range": "Ranges",
    "sample_size": "Sample size",
    "skip_universe": "Skip / universe (count-based)",
    "ddi_vs_questionnaire": "DDI vs. questionnaire",
    "questionnaire_match": "Variable found in questionnaire",
    "questionnaire_range": "Observed values vs. questionnaire options",
    "questionnaire_undocumented_code": "Undocumented code in data (e.g. 0)",
    "equivalence": "Cross-format equivalence",
    "data_profile": "Data profile",
}

STATUS_ICON = {"agree": "OK", "flag": "FLAG", "disagree": "DISAGREE"}


def _table(rows, headers):
    out = ["| " + " | ".join(headers) + " |",
           "| " + " | ".join("---" for _ in headers) + " |"]
    for r in rows:
        out.append("| " + " | ".join(_md(c) for c in r) + " |")
    return "\n".join(out)


def _md(text):
    if text is None:
        return ""
    return str(text).replace("|", "\\|").replace("\n", " ")


def build_markdown(review: dict) -> str:
    m = review["meta"]
    lines = []
    lines.append(f"# {m['country']} {m['year']} {m['survey']} -- Metadata Comparison Report")
    lines.append("")
    lines.append(f"- **Generated:** {m['generated']}")
    lines.append(f"- **Tool version:** {m['tool_version']}")
    lines.append(f"- **Config:** {m['config_path']}")
    lines.append(f"- **Documentation tier:** {m.get('doc_tier', 'ddi')} -- {m.get('doc_source', '')}")
    verdict = review["overall_verdict"]
    banners = {
        "PASS": "AGREEMENT -- human approval still required",
        "DISAGREEMENTS": "hard stop; user input required (see final section)",
        "MANUAL REVIEW REQUIRED": "automated comparison not possible; "
                                  "use the data profile and questionnaire below",
    }
    lines.append(f"- **Overall verdict:** **{verdict}** -- {banners.get(verdict, '')}")
    lines.append("")
    lines.append("> Legend: `DISAGREE` = gate (must be resolved before harmonizing); "
                 "`FLAG` = note (review, usually acceptable); `OK` = agreement.")
    lines.append("")
    q = review.get("questionnaire")
    if q:
        struct = f" -- {q['n_questionnaires']} file(s), {q['structure']}" if q.get("structure") else ""
        lines.append(f"> Questionnaire parsed into a machine-readable dictionary "
                     f"(**{q['n_vars']} variables** from {q['files']}){struct}: "
                     f"`{q['dict_file']}` -- usable by the harmonization step.")
        lines.append("")

    # 1. Inputs & pairing
    lines.append("## 1. Inputs discovered & pairing")
    lines.append("")
    rows = []
    for p in review["inputs"]["pairing"]:
        rows.append([p["key"], ", ".join(p["data"]) or "", p["doc"] or "",
                     p.get("pairing_method", ""),
                     "paired" if (p["data"] and p["doc"]) else "UNPAIRED"])
    lines.append(_table(rows, ["Unit", "Data files", "Documentation",
                               "Pairing method", "Status"]))
    lines.append("")
    unpaired = [p for p in review["inputs"]["pairing"] if not (p["data"] and p["doc"])]
    if unpaired:
        lines.append(">  Unpaired units above are reported as disagreements "
                     "(data without documentation or vice versa).")
        lines.append("")

    # 2. Cross-format equivalence
    lines.append("## 2. Cross-format equivalence (CSV / SAV / DTA)")
    lines.append("")
    eq = review["equivalence"]
    rows = []
    for key, res in eq.items():
        modes = sorted({pr.get("representation", "") for pr in res["pairs"]
                        if pr.get("representation")})
        detail = "representation: " + ", ".join(modes) if modes else ""
        if res["status"] == "FAIL":
            bad = [f"{pr['format_a']}<->{pr['format_b']}" for pr in res["pairs"]
                   if pr["status"] == "FAIL"]
            detail = "mismatch: " + ", ".join(bad)
        rows.append([key, ", ".join(res["files"]), res["status"], detail])
    lines.append(_table(rows, ["Unit", "Files", "Status", "Detail"]))
    lines.append("")

    # Per-column detail for failed groups.
    for key, res in eq.items():
        if res["status"] != "FAIL":
            continue
        for pr in res["pairs"]:
            vm = next((i for i in pr["issues"] if i["type"] == "value_mismatch"), None)
            other = [i for i in pr["issues"] if i["type"] != "value_mismatch"]
            if other:
                lines.append(f"- **{key} {pr['format_a']}<->{pr['format_b']}** structural: "
                             + "; ".join(f"{i['type']} {i['detail']}" for i in other))
            if vm:
                cols = vm["detail"]
                names = ", ".join(f"`{c['variable']}` ({c['n_mismatch']})" for c in cols[:20])
                more = "" if len(cols) <= 20 else f"  +{len(cols)-20} more"
                lines.append(f"- **{key} {pr['format_a']}<->{pr['format_b']}** "
                             f"{len(cols)} column(s) differ: {names}{more}")
                # one illustrative example
                for c in cols[:1]:
                    if c["examples"]:
                        ex = c["examples"][0]
                        lines.append(f"    - e.g. `{c['variable']}` row {ex.get('row')}: "
                                     f"{pr['format_a']}={ex.get(pr['format_a'])!r} "
                                     f"vs {pr['format_b']}={ex.get(pr['format_b'])!r}")
        lines.append("")

    # 3. Data profile
    lines.append("## 3. Data profile")
    lines.append("")
    prows = []
    for u in review["units"]:
        pr = u.get("profile")
        if not pr:
            continue
        matched = ""
        if "pct_matched" in pr:
            matched = f"{pr['n_matched']} ({pr['pct_matched']}%)"
        prows.append([u["quarter_key"], pr.get("format"), pr.get("n_obs"),
                      pr.get("n_vars"),
                      f"{pr.get('n_labelled')}/{pr.get('n_vars')}",
                      f"{pr.get('n_value_labelled')}/{pr.get('n_vars')}",
                      pr.get("n_households") if pr.get("n_households") is not None else "",
                      matched or ""])
    if prows:
        lines.append(_table(prows, ["Unit", "Format", "N obs", "N vars",
                                    "Labelled", "Value-labelled", "Households",
                                    "Matched to questionnaire"]))
    else:
        lines.append("_No profile available._")
    lines.append("")

    # 4. Metadata comparison per unit
    lines.append("## 4. Metadata comparison (data vs. documentation)")
    lines.append("")
    for q in review["units"]:
        lines.append(f"### Unit `{q['quarter_key']}` -- {q['verdict']} "
                     f"({q['n_disagree']} disagree, {q['n_flag']} flags)")
        lines.append("")
        asum = q.get("alignment_summary")
        if asum:
            lines.append(f"- Variables matched to questionnaire: "
                         f"**{asum['n_matched']}/{asum['n_data_vars']}** "
                         f"({asum['pct_matched']}%); range issues: {asum['n_range_issues']}; "
                         f"unmatched (derived/unknown): {asum['n_unmatched']}.")
            if q.get("alignment_file"):
                lines.append(f"- Full per-variable alignment: `{q['alignment_file']}`.")
            lines.append("")
        by_dim = {}
        for f in q["findings"]:
            by_dim.setdefault(f["dimension"], []).append(f)
        if not q["findings"]:
            lines.append("_All checked dimensions agree._")
            lines.append("")
            continue
        for dim, items in by_dim.items():
            lines.append(f"**{DIM_TITLES.get(dim, dim)}** ({len(items)})")
            lines.append("")
            rows = []
            for f in items[:60]:
                extra = ""
                if "pct" in f:
                    extra = f"{f['pct']}%"
                    if "denominator_basis" in f:
                        extra += f" of {f['denominator_basis']}"
                rows.append([STATUS_ICON.get(f["status"], f["status"]),
                             f["variable"], f["data"], f["doc"], extra])
            lines.append(_table(rows, ["Status", "Variable", "Data", "Documentation", "Note"]))
            if len(items) > 60:
                lines.append(f"_ +{len(items)-60} more (see JSON sidecar)._")
            lines.append("")

    # 5. User input required
    lines.append("## 5. User Input Required")
    lines.append("")
    items = _collect_items(review)
    if not items:
        lines.append("_No disagreement-specific decisions are required. Human approval is still required below._")
        lines.append("")
    else:
        lines.append("Fill each `<<< ... >>>` placeholder; `gld-metadata-review` "
                     "validates this file. Do not change ITEM ids or field names.")
        lines.append("")
        for it in items:
            lines.append(f"### [{it['id']}] {it['quarter']} -- {DIM_TITLES.get(it['dimension'], it['dimension'])} -- `{it['variable']}`")
            lines.append("")
            lines.append(f"- Data:          {_md(it['data'])}")
            lines.append(f"- Documentation: {_md(it['doc'])}")
            lines.append("- Decision:    <<< accept-data | accept-doc | custom >>>")
            lines.append("- Explanation: <<<  >>>")
            lines.append("")

    # 6. Explicit human approval. This gate is required for every documentation
    # tier and verdict, including agreement and scarce-documentation reviews.
    lines.append("## 6. Review Approval")
    lines.append("")
    lines.append("Complete this block after reviewing the full report. "
                 "`gld-metadata-review` validates it before Step 2 may start.")
    lines.append("")
    lines.append("- Status:      <<< approve | revise | reject >>>")
    lines.append("- Reviewer:    <<<  >>>")
    lines.append("- Explanation: <<<  >>>")
    lines.append("")

    return "\n".join(lines) + "\n"


def _collect_items(review):
    items = []
    idx = 1
    for q in review["units"]:
        for f in q["findings"]:
            if f["status"] != "disagree":
                continue
            items.append({
                "id": f"ITEM-{idx:03d}",
                "quarter": q["quarter_key"],
                "dimension": f["dimension"],
                "variable": f["variable"],
                "data": f["data"],
                "doc": f["doc"],
            })
            idx += 1
    return items


def write_report(review: dict, out_dir: str, filename_stem: str):
    os.makedirs(out_dir, exist_ok=True)
    md_path = os.path.join(out_dir, filename_stem + ".md")
    json_path = os.path.join(out_dir, filename_stem + ".json")
    with open(md_path, "w", encoding="utf-8") as fh:
        fh.write(build_markdown(review))
    with open(json_path, "w", encoding="utf-8") as fh:
        json.dump(review, fh, ensure_ascii=False, indent=2)
    return md_path, json_path
