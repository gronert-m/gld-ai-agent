# GLADA report — evaluation harness

How to test whether the GLADA orchestration produces a correct GLD survey report.
"Correct" splits into two questions, tested differently:

- **Did it run right?** (mechanics) — objective, automatable. → Layer 1.
- **Did it get the answer right?** (content) — needs a gold reference or expert. → Layers 2 & 4.

Run `eval_report.py` after any change to the orchestration prompt/skill or a specialist skill.

---

## Layer 1 — structural checks (this script, runnable now)

```
python3 eval_report.py <path-to-report.md>          # human-readable
python3 eval_report.py <path-to-report.md> --json    # machine-readable
```
Exit 0 = all blocking checks pass; exit 1 = a blocking check failed.

Blocking checks: all 11 canonical sections present; canonical order; sections non-empty.
Advisory checks: no unexpected H1s; every section has an inline source citation; harmonized
output not cited as evidence.

Known results on existing reports (these predate the v2.2 canonical spec, so they FAIL —
which demonstrates the check discriminates):
- GEO 2023 — missing "Other constructible GLD variables"; one section lacks an inline citation.
- MNG 2021 — missing "Other constructible GLD variables"; "Subnational ID" out of order (last).

## Layer 2 — golden diff (strongest correctness signal)

Pick a survey with a known-good report (e.g. GEO 2023). Run GLADA on its raw data, then
compare the produced report to the reference: same raw variables identified per section,
same mappings (empstat, educat7, ISIC version), same labor-status logic, same
representativeness level. Matches = correct; divergences = a bug or an ambiguous instruction.

## Layer 3 — consistency (run N times)

The agent is non-deterministic, so run the same survey 3–5 times and measure: do the
Layer-1 checks pass every time, and do the section mappings agree across runs? Cross-run
variance is the signal for "would a different agent produce the same thing."

## Layer 4 — use gld-report-review as an automated grader

Run `gld-report-review` (pre-PR local mode) on the produced report. It already flags
missing code-ready evidence, unsupported claims, and section gaps — i.e. the content
judgment Layer 1 can't make. Reserve human spot-checks for the subjective calls.

## Test at two granularities

- Whole pipeline: did GLADA spawn 11, respect dependencies, assemble, honor stop conditions.
- One section in isolation: e.g. "does gld-wage-report produce a correct Wages section for
  GEO 2023?" Cheaper, and it localizes failures.

## Suggested test set

| Case | Survey | Why |
|------|--------|-----|
| First report (gold) | GEO 2023 LFS | has a reference report for Layer-2 diff |
| Update year | a follow-up year | exercises the delta path |
| Edge case | a survey where tables/methodology disagree on admin level | tests the "tables trump methodology" rule |

Run each 3×; record pass-rate per check + cross-run variance.
