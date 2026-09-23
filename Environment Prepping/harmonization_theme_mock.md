# The styled terminal theme (approved 2026-09-23)

Angelo approved this mock as the styled theme for the harmonization
review screens. It is a PRINT-TIME theme over the plain renderer: the
golden tests and the log files keep the plain form, and a --plain flag
gives exactly the unthemed look. Same eight blocks, same content, same
keys; only the chrome changes.

Color tags: «c»=cyan, «dim»=gray, «y»=yellow, «g»=green, «b»=bold.
Design rules: cyan is structure only (labels, rules, the case chip);
yellow, green and red keep their judgment meanings and are never used
as chrome; the flag carries the glyph so a flagged card differs in
shape; the progress bar answers "how much is left"; rare keys sit on a
dim second line. Box and bar characters need Windows Terminal or a
modern console; the legacy console falls back to --plain.

```
«c»╔══════════════════════════════════════════════════════════════════╗
║  GLD HARMONIZATION «dim»·«c» IND_1999_EUS «dim»·«c» resuming                      ║
╚══════════════════════════════════════════════════════════════════╝«dim»
  demography ✓ 9/9        labor ▶ 19/31 (1 skipped)        13 sections left

«c»── section: labor ────────────────────────────────────────────────«dim»
  [█████████████░░░░░░░░░]  19 of 31 «dim»·«c» survey 52 of 176
  «y»⚑ 2 flags: empstat, wage«dim»  ·  review order: flags → transforms → clean


«b»empstat«b»  «dim»Employment status · card 40«dim»                    «c»[ C ]«c»

  «c»SOURCE«c»     variable   in    question                        page
             «dim»────────   ──    ────────────────────────────   ────«dim»
             B51_q3     D3    B5.1 q3 "Worked for wage?"          27
             B51_q9     D3    B5.1 q9 "Employer/own account?"     28

  «c»UNIVERSE«c»   lstatus == 1  «dim»(uses lstatus, card 33)«dim»

  «c»LOGIC«c»      gen empstat = .
             replace empstat = 1 if B51_q3 == 1
             replace empstat = 3 if B51_q9 == 2

  «c»MAP«c»        raw  label              →  gld  label             rows
             «dim»───  ─────────────────     ───  ──────────────  ───────«dim»
             1    employee              1    Paid employee    148,220
             2    employer              3    Employer           9,114
             «y»7    (no label)            ??   unmapped              12«y»
             «dim»(270 more rows in the card file, all mapped)«dim»

  «c»NUMBERS«c»    n 84,310 «dim»·«c» missing 2,101 (2.5%) «dim»·«c» «g»Stata agrees«g»

  «y»⚑ CHECKER   FLAG (map): observed code 7 is unmapped, 12 rows
             ↳ suggestion: check page 28 for a code 7 category«y»

«c»──────────────────────────────────────────────────────────────────«c»
  «b»[a]«b»pprove «y»(overrides the open flag)«y»   «b»[s]«b»pawn+note   «b»[k]«b»skip
  «dim»[u]ndo last · [p] open page 27 · [card N] recall«dim»
«b»empstat ▶«b»
```

```
  «g»✓«g» approved → template   «dim»labor 20 of 31 · survey 53 of 176«dim»

«c»── section labor complete ────────────────────────────────────────«c»
  «g»✓ 29 approved«g»  ·  «y»1 skipped (wage)«y»  ·  1 flag resolved
  template: ...V01_A_GLD_ALL.do  «dim»(74 of 176 variables)«dim»
```

Build as a follow-up after the step 7 review loop lands on PR 39: a
theme layer beside the colorizer, goldens untouched, plus themed
smoke tests that strip the ANSI and compare with the plain render.
