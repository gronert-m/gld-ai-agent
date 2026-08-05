"""Documentation fallback: parse a questionnaire into normalized metadata when
no DDI codebook exists.

The parser reads the questionnaire's text and extracts, for each question, its
*code* (a block/section identifier plus a number, in whatever scheme the survey
uses), its *label*, and its numbered *response options*. It is a deterministic
best-effort pass: the recognised patterns — what a code looks like, which option
markers are used — are configurable in ``config.default.toml`` under
``[questionnaire]`` so new surveys can be accommodated without code changes.

Coverage depends on the questionnaire's design, language and formatting. Whatever
the parser cannot resolve is left option-less and reported (never guessed), so the
harmonizer sees exactly what was and was not extracted; those gaps are candidates
for an LLM-assisted or manual pass (flagged as non-deterministic).

Unlike a DDI (one per data unit), a questionnaire usually spans several data
units, so this returns a single combined *variable dictionary* keyed by code; the
orchestrator looks up each data file's variables in it.
"""

from __future__ import annotations

import os
import re

from common import make_metadata, make_variable

# Recognised patterns (overridable via config [questionnaire]).
# CODE: a block/section id + number at the start of a line, e.g. M2, H1, AP7,
#       Q12, P3, S1_03, V101 — followed by '.' or ')'.
DEFAULT_CODE_REGEX = r"^\s*([A-Za-z]{1,4}\d{1,3}(?:_\d{1,3})?[a-z]?)[.)]\s+(.+)$"
# OPTION: a numbered response option; its label runs to the next option or end.
DEFAULT_OPTION_REGEX = r"(?<!\d)(\d{1,2})\s*[.\-)]\s+([^\n]+?)(?=\s{2,}\d{1,2}\s*[.\-)]\s|$)"
# BOX: answer-box artefacts that separate option columns / end an option list.
DEFAULT_BOX_REGEX = r"\|_"


def _patterns(config=None):
    q = (config or {}).get("questionnaire", {})
    return {
        "code": re.compile(q.get("code_regex", DEFAULT_CODE_REGEX)),
        "opt": re.compile(q.get("option_regex", DEFAULT_OPTION_REGEX)),
        "box": re.compile(q.get("box_regex", DEFAULT_BOX_REGEX)),
    }


def extract_pdf_text(path: str) -> str:
    import fitz  # pymupdf
    doc = fitz.open(path)
    return "\n".join(doc[p].get_text() for p in range(doc.page_count))


def _clean_label(text: str) -> str:
    text = re.split(r"_{3,}", text)[0]          # drop fill-in blanks
    text = re.sub(r"\(pr[ée]cisez\)", "", text, flags=re.IGNORECASE)
    return re.sub(r"\s{2,}", " ", text).strip(" .:")


def parse_questionnaire_text(text: str, pats=None) -> list:
    """Parse raw questionnaire text into a list of variable dicts.

    Handles the two most common layouts, but is not tied to any one survey:
      * Row layout — a code then its numbered options on the same/next lines,
        before the answer boxes (the common case).
      * Column/grid (matrix) layout — several codes listed together, followed by
        their option columns separated by answer boxes; the columns are
        distributed, in order, to the run of preceding option-less codes.
    """
    pats = pats or _patterns()
    box_re, opt_re = pats["box"], pats["opt"]
    segments = _segments(text, pats)
    records = []
    for code, joined in segments:
        chunks = box_re.split(joined)
        own = _ordered_opts(chunks[0], pats)
        tail = [o for c in chunks[1:] if (o := _ordered_opts(c, pats))]
        m = opt_re.search(chunks[0])
        label = _clean_label(chunks[0][:m.start()] if m else chunks[0])
        records.append({"code": code, "label": label, "own": own, "tail": tail,
                        "options": {str(n): lab for n, lab in own}})

    # Distribute grid option-columns to the run of preceding bare headers.
    # Only segments with a non-empty *tail* (several option columns separated by
    # answer boxes) are grids; a plain row variable keeps its own options.
    for i, rec in enumerate(records):
        if not rec["tail"]:
            continue
        runs = ([rec["own"]] if rec["own"] else []) + rec["tail"]
        bare = []
        j = i - 1
        while j >= 0 and not records[j]["own"] and not records[j]["tail"]:
            bare.append(j)
            j -= 1
        bare.reverse()
        targets = bare + [i]
        for t in targets:
            records[t]["options"] = {}
        for k, run in enumerate(runs):
            if k < len(targets):
                records[targets[k]]["options"] = {str(n): lab for n, lab in run}

    out = []
    seen = set()
    for rec in records:
        key = rec["code"].lower()
        var = _to_variable(rec["code"], rec["label"], rec["options"], len(out))
        if key in seen:
            prev = next(v for v in out if v["name"] == key)
            if len(var["value_labels"]) <= len(prev["value_labels"]):
                continue
            out.remove(prev)
        seen.add(key)
        out.append(var)
    return out


def _segments(text, pats):
    """Split text into (code, joined_content) per variable header (full text,
    answer boxes retained as column separators)."""
    code_re = pats["code"]
    lines = text.split("\n")
    heads = []
    for idx, ln in enumerate(lines):
        m = code_re.match(ln)
        if m:
            heads.append((idx, m.group(1), m.group(2)))
    segs = []
    for k, (li, code, rest) in enumerate(heads):
        end = heads[k + 1][0] if k + 1 < len(heads) else len(lines)
        joined = " ".join([rest] + lines[li + 1:end])
        segs.append((code, joined))
    return segs


def _ordered_opts(joined, pats):
    """Ordered list of (num, label) options as they appear."""
    out = []
    for m in pats["opt"].finditer(joined):
        lab = _clean_label(m.group(2))
        if lab and not lab.startswith("|"):
            out.append((int(m.group(1)), lab))
    return out


def _to_variable(code, label, options, order):
    codes_int = [int(c) for c in options]
    rng = (min(codes_int), max(codes_int)) if codes_int else (None, None)
    return make_variable(
        name=code.lower(),
        order=order,
        label=label,
        type="numeric" if options else "unknown",
        value_labels=options,
        range_min=rng[0],
        range_max=rng[1],
        universe="",
    )


def build_questionnaire_dictionary(paths, config=None) -> dict:
    """Parse one or more questionnaire files into ONE combined dictionary.

    Question codes (block + number) are assumed unique within a questionnaire,
    but a code can be reused across modules/phases with a different meaning
    (e.g. ``E1`` = a household asset in one phase, a business question in
    another). So every definition is retained under ``variants``; the
    representative in ``variables`` is the first one parsed (earliest
    questionnaire), and the comparison step disambiguates a reused code by the
    data variable's label. Recognised patterns come from ``config`` (see
    ``[questionnaire]``), defaulting to common styles.
    """
    pats = _patterns(config)
    defs = {}          # name -> list of definitions
    order_names = []
    parsed_files = []
    for path in paths:
        ext = os.path.splitext(path)[1].lower()
        if ext != ".pdf":
            continue  # .doc/.docx/.xlsx/.txt not yet supported (LLM/manual tier)
        text = extract_pdf_text(path)
        for v in parse_questionnaire_text(text, pats):
            v["source_file"] = os.path.basename(path)
            if v["name"] not in defs:
                defs[v["name"]] = []
                order_names.append(v["name"])
            defs[v["name"]].append(v)
        parsed_files.append(os.path.basename(path))

    variables = []
    variants = {}
    for order, name in enumerate(order_names):
        rep = dict(defs[name][0])
        rep["order"] = order
        variables.append(rep)
        if len(defs[name]) > 1:
            variants[name] = defs[name]

    structure = analyze_questionnaires(paths)
    source = {
        "kind": "questionnaire",
        "path": "; ".join(parsed_files),
        "format": "pdf",
        "n_obs": None,
        "n_vars": len(variables),
        "n_households": None,
        "quarter_key": None,
        "n_questionnaires": structure["n_questionnaires"],
        "structure": structure["structure"],
        "n_reused_codes": len(variants),
    }
    meta = make_metadata(source, variables)
    meta["variants"] = variants
    return meta


# A round/quarter marker in a title: Q1, T3, 1Q, 4T (not part of a year).
_ROUND_MARK = re.compile(r"(?<![0-9A-Za-z])(?:[QTqt][1-4]|[1-4][QTqt])(?![0-9])")
_MODULE_MARK = re.compile(r"(phase|module|section|partie|part|round|vague)\s*[_\-]?\s*\d+",
                          re.IGNORECASE)


def analyze_questionnaires(paths) -> dict:
    """Best-effort detection of how the questionnaires are packaged."""
    names = [os.path.splitext(os.path.basename(p))[0] for p in paths
             if os.path.splitext(p)[1].lower() == ".pdf"]
    n = len(names)
    round_like = [nm for nm in names if _ROUND_MARK.search(nm)]
    module_like = [nm for nm in names if _MODULE_MARK.search(nm)]
    if n <= 1:
        structure = "single questionnaire (assumed to cover all data)"
    elif len(round_like) >= 2:
        structure = "multiple questionnaires with round/quarter markers (per round)"
    elif len(module_like) >= 2:
        structure = "multiple questionnaires per module/phase"
    else:
        structure = "multiple questionnaires (merged by unique question code)"
    return {"n_questionnaires": n, "structure": structure, "files": names}


if __name__ == "__main__":
    import argparse
    import json

    ap = argparse.ArgumentParser(description="Parse questionnaire PDF(s) to a dictionary.")
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--config")
    ap.add_argument("--out")
    args = ap.parse_args()
    cfg = None
    if args.config:
        from common import load_config
        cfg = load_config(args.config)
    result = build_questionnaire_dictionary(args.paths, cfg)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
    else:
        print(text[:4000])
