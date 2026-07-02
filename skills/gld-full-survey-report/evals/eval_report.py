#!/usr/bin/env python3
"""
Layer-1 structural eval for a GLD survey report produced by the GLADA orchestration.

Checks the MECHANICS (did the pipeline produce a well-formed report), not the
domain correctness of the harmonization. Run it after any change to confirm the
orchestration still produces a spec-conformant report.

Usage:
    python3 eval_report.py <path-to-report.md>
    python3 eval_report.py <report.md> --json     # machine-readable

Exit code 0 = all BLOCKING checks pass; 1 = at least one blocking check failed.

Layer 2 (golden diff vs a known-good report) and Layer 4 (run gld-report-review as a
grader) are described in README.md — this script is only Layer 1.
"""
import re, sys, json

# Canonical sections, in order (from gld-full-survey-report/SKILL.md Report Order table).
CANONICAL = [
    "Intake materials",
    "Variable availability status",
    "Other constructible GLD variables",
    "Subnational ID",
    "Weights and observations",
    "Migration",
    "Labor status",
    "Employment status and sector",
    "Wages",
    "Industry and occupation classifications",
    "Education",
]

# Heuristic for an inline source citation (Layer-1 advisory, not proof of correctness).
SOURCE_PAT = re.compile(
    r"(questionnaire|official report|codebook|data dictionary|methodology|technical note"
    r"|p\.\s*\d+|page\s+\d+|Table\s+\w+|Section\s+\w+|Annex|Module\s+\w+)",
    re.IGNORECASE,
)
# Heuristic for using harmonized output as evidence (should NOT appear as evidence).
HARMON_PAT = re.compile(r"_A_GLD/Data/Harmonized|harmonized output|\.dta\b", re.IGNORECASE)


def parse_sections(text):
    """Return list of (heading, body) for every H1 in document order."""
    parts = re.split(r"(?m)^#\s+(.+?)\s*$", text)
    # parts = [pre, h1, body1, h2, body2, ...]
    out = []
    for i in range(1, len(parts), 2):
        out.append((parts[i].strip(), parts[i + 1] if i + 1 < len(parts) else ""))
    return out


def is_subsequence(found, canonical):
    """Are the found canonical headings in canonical relative order?"""
    idx = -1
    for h in found:
        j = canonical.index(h)
        if j <= idx:
            return False
        idx = j
    return True


def run(path):
    text = open(path, encoding="utf-8").read()
    sections = parse_sections(text)
    headings = [h for h, _ in sections]
    found_canon = [h for h in headings if h in CANONICAL]

    checks = []  # (name, blocking, passed, detail)

    # 1. All 11 canonical sections present
    missing = [s for s in CANONICAL if s not in headings]
    checks.append(("all_11_sections_present", True, not missing,
                   "missing: " + (", ".join(missing) if missing else "none")))

    # 2. Canonical sections in correct relative order
    ordered = is_subsequence(found_canon, CANONICAL)
    checks.append(("canonical_order", True, ordered,
                   "order ok" if ordered else f"out of order: {found_canon}"))

    # 3. No unexpected H1 sections (warns, non-blocking)
    extra = [h for h in headings if h not in CANONICAL]
    checks.append(("no_unexpected_sections", False, not extra,
                   "extra H1s: " + (", ".join(extra) if extra else "none")))

    # 4. Every present section is non-empty
    empty = [h for h, b in sections if h in CANONICAL and len(b.strip()) < 40]
    checks.append(("sections_non_empty", True, not empty,
                   "empty/stub: " + (", ".join(empty) if empty else "none")))

    # 5. Every present section has at least one inline source citation (advisory)
    unsourced = [h for h, b in sections if h in CANONICAL and not SOURCE_PAT.search(b)]
    checks.append(("sections_have_inline_sources", False, not unsourced,
                   "no citation found in: " + (", ".join(unsourced) if unsourced else "none")))

    # 6. Evidence boundary: harmonized output not cited as evidence (advisory)
    harmon_hits = HARMON_PAT.findall(text)
    checks.append(("no_harmonized_output_as_evidence", False, not harmon_hits,
                   f"{len(harmon_hits)} suspicious mention(s)" if harmon_hits else "clean"))

    blocking_failed = [c for c in checks if c[1] and not c[2]]
    return checks, (len(blocking_failed) == 0)


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    as_json = "--json" in sys.argv
    if not args:
        print("usage: python3 eval_report.py <report.md> [--json]"); sys.exit(2)
    path = args[0]
    checks, ok = run(path)
    if as_json:
        print(json.dumps({"report": path, "pass": ok,
                          "checks": [{"name": n, "blocking": b, "passed": p, "detail": d}
                                     for n, b, p, d in checks]}, indent=2))
    else:
        print(f"\nLayer-1 structural eval: {path}\n" + "-" * 60)
        for name, blocking, passed, detail in checks:
            mark = "PASS" if passed else ("FAIL" if blocking else "warn")
            tag = "[blocking]" if blocking else "[advisory]"
            print(f"  {mark:4}  {tag}  {name}\n            {detail}")
        print("-" * 60)
        print("RESULT:", "PASS (all blocking checks ok)" if ok else "FAIL (a blocking check failed)")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
