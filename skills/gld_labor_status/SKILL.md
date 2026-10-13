---
name: gld_labor_status
description: Use when creating, reviewing, or debugging GLD labor-force-status logic in harmonization do-files, especially `lstatus`, `potential_lf`, `underemployment`, `nlfreason`, and unemployment-duration variables. Helps trace questionnaire logic into GLD coding, with special attention to employed, temporary absence, unemployment, and non-labor-force classification.
---

# GLD Labor Status

## Bundled resources
- `references/sources.md` — GLD Manual Labor module + ILO/ICLS standard links (the authority for the labor-force framework used below).

## When to use
- Review or write `lstatus` in a GLD harmonization `.do` file.
- Check whether unemployment is coded correctly.
- Validate temporary-absence and job-attachment logic.
- Build dependent labour variables after `lstatus`.

## Core rule
Treat `lstatus` as a decision tree, not just a recode.

In most GLD scripts, the order is:
1. Code employed.
2. Code unemployed only for those not already employed.
3. Code non-LF as the fallback.
4. Apply minimum labor-age restrictions.

This pattern appears repeatedly in the GLD repository, even when the source variables differ.

## Working pattern
Use this workflow when constructing or reviewing `lstatus`:

1. Identify the survey's labor-force framework from the questionnaire and technical documentation.
2. Find all questions that capture:
   - work in the last 7 days
   - any economic activity, including family work, farming, or own-production when relevant
   - temporary absence from a job or business
   - expected return to work
   - continued pay or job attachment
   - job search
   - availability to start work
   - future job start or arranged business start
3. Code employment first.
4. Code unemployment only among people still missing `lstatus`.
5. Code everyone else as non-LF.
6. Set `lstatus` to missing for people below `minlaborage`.
7. Review all downstream variables that depend on `lstatus`.

## Employment checklist
Employed usually includes one or more of these groups:

- worked during the 7-day reference period
- had any economic activity, including self-employment or family work
- did not work that week but had a job or business and a valid temporary absence
- absent workers who expect to return soon
- absent workers with continued pay or another clear job attachment

Common temporary-absence signals:

- return expected within 3 months
- explicit confirmation of attachment to job, business, or farm

Do not assume one question captures all employed workers. Many GLD scripts combine several conditions.

## Job attachment
Temporary absence should usually reflect some form of job attachment, but the way that
attachment is identified depends on the survey instrument and the statistical standard being
implemented.

Current ILO standard under the 19th ICLS:

- temporary absence applies to people who already worked in the job and are expected to
  return to that same job
- continued job attachment is established using:
  - whether the person is expected to return to the same job
  - the reason for absence
  - for some absence reasons, the total expected duration of the absence
- reasons usually treated as temporary with attachment generally maintained include:
  - own illness or injury
  - public holidays, vacation, or annual leave
  - statutory maternity or paternity leave
- longer-duration reasons may require further testing, including:
  - parental leave
  - educational leave
  - care for others
  - other personal absences
  - occupational injury
  - strikes or lockouts
  - temporary lay-off or slack work
  - suspension of work due to bad weather, breakdowns, or shortages
- where duration is used, the recommended threshold is generally not greater than three months

Important caution:

- the 19th ICLS does not recommend continued pay, by itself, as the test for temporary absence
- continued pay may still appear in questionnaires or older national practice, but it should not
  automatically override the survey's routing logic

Older ILO guidance:

- earlier standards and extended-absence guidance for paid employment used formal attachment
  criteria such as continued receipt of wages or salary, assurance of return, and duration of
  absence
- for some older cases, especially seasonal workers, the guidance referred to assurance of return
  together with continued payment of all or a significant part of wages or salary

Practical GLD rule:

- most of the time, follow the questionnaire logic first
- inspect the skip patterns around temporary absence carefully
- if some absence reasons jump directly to later unemployment or non-labour-force questions,
  those reasons are often not being treated as employed in that survey
- if the questionnaire includes a direct test for job attachment, use it
- if it does not, infer attachment from the survey's absence reason, expected return, duration,
  and routing pattern
- always document the treatment of temporary absence and job attachment in the do-file note

## Skip-pattern rule for employment
When the questionnaire has explicit skip arrows around temporary absence, use those skip
patterns as part of the employment definition instead of treating every "has a job to return to"
answer as employed automatically.

Typical workflow:

1. Start from the screening question on temporary absence.
2. Trace each absence reason through the questionnaire arrows.
3. Treat the person as employed only when the skip path returns them to the main-job module
   or otherwise clearly keeps them inside the employed branch.
4. If the skip path sends them forward to later labour-force-status questions instead of the
   job module, do not automatically code them employed.

Concrete example:

- a questionnaire may ask whether the person has a job to return to
- then separate short absences, seasonal continuation, or job-preserving absences from longer
  or weaker-attachment absences
- in that case, the employment rule should follow the routed branch, not just the first yes/no response

This is especially important in ICLS-19-style questionnaires, where temporary absence is often
handled through a more explicit decision tree than in older one-step employment screens.

## ICLS-19 agriculture nuance
In some ICLS-19 harmonizations, agricultural or livestock activity is not automatically treated as employment just because the household produces something.

Check whether the questionnaire distinguishes between:

- production mainly or mostly for sale
- production only or mainly for own final use
- hired work in agriculture or animal husbandry

If the questionnaire contains a market-orientation test, GLD may use only the market-oriented agricultural producers in `lstatus = 1`.

Concrete examples (locate the do-files by filename discovery in your local GLD checkout; do not rely on a fixed absolute path):

- Mongolia 2020 LFS — the script codes employed for animal husbandry only when animals or derived products are mainly for sale, and separately codes those hired into animal husbandry. Find it with:
  ```bash
  rg --files -g 'MNG_2020_LFS*_GLD_ALL.do' "$GLD_ROOT"   # $GLD_ROOT = your local gld checkout (e.g. find / -type d -name GLD)
  ```
- Mongolia 2019 LFS — the script explicitly says animal husbandry is employed when products are mainly for sale, and farming, fishing, or logging is employed when mostly for sale. Find it with:
  ```bash
  rg --files -g 'MNG_2019_LFS*_GLD_ALL.do' "$GLD_ROOT"
  ```

There is also a useful caution in Zambia 2012 LFS noting where an ICLS-related market-activity distinction could matter:

```bash
rg --files -g 'ZMB_2012_LFS*_GLD_ALL.do' "$GLD_ROOT"
```

Practical rule:

- If the survey has an explicit “for sale” or “mostly for sale” question, do not ignore it.
- Do not assume all subsistence farmers should be coded employed.
- Do not assume they should be excluded either.
- Instead, check how the questionnaire defines the activity and whether the comparable GLD scripts under the same ICLS treatment use market-orientation as part of the employment test.

## Unemployment checklist
Unemployment is the most error-prone part of `lstatus`.

Default GLD review rule:

- not employed in the reference period
- looking for work
- available to work

Search period:

- use the survey's stated reference period for job search
- if the survey uses a bounded recent period, treat a reasonable recent window such as 2 to 4 weeks as acceptable
- do not force a stricter search window unless the questionnaire clearly requires it

Search type:

- active search is not automatically a prerequisite
- do not require active-search-only logic unless the survey and documentation clearly define unemployment that way
- if the survey has a broader “looking for work” concept, use that broader concept together with availability

Future starters:

- a person who has found a job or arranged a business start date can be treated as unemployed if they are still available to work before the start
- if the survey treats future starters separately, check whether availability is still observed before classifying them as unemployed

Always verify the questionnaire wording, skip patterns, and official reporting logic before copying unemployment code from another script.

## Derived unemployment and missing future-starter questions

Some surveys include a survey-specific derived unemployment indicator in the raw data but do not
include the full future-starter question chain in the received file.

When that happens:

1. inspect the questionnaire to confirm how future starters are routed
2. check whether the raw file includes the future-starter questions
3. compare:
   - unemployment reconstructed from observed search methods and availability
   - the survey-specific derived unemployment indicator retained in the raw file
4. if the mismatch is consistent with future starters being skipped around search-method questions,
   document that explicitly
5. prefer the derived `Unemployed` indicator rather than a narrower reconstruction only when the questionnaire review and cross-tab show that missing future-starter route variables explain the mismatch

If the questionnaire limits future starters to those expected to begin within a bounded period,
such as three months, document that bound explicitly.

## Skip-pattern rule for passive availability
When the questionnaire separates:

- willingness or desire to work
- and a later direct availability question

do not assume those variables are interchangeable.

Typical pattern:

1. a question asks whether the person would have liked to work if an opportunity existed
2. only those answering yes are asked whether they could actually start within a short period

Practical GLD rule:

- use the later direct availability question for unemployment when it is the survey's closest test of "currently available"
- inspect the skip path for people who are never asked that later question
- if the survey routes people who say they do not want to work away from the direct availability question, it is often reasonable to treat them as unavailable by skip design
- document this explicitly in the do-file note, especially for `potential_lf`

Why this matters:

- a willingness question is conceptually broader than current availability
- the later availability question is often asked only to a subset
- relying only on the later question can silently drop some "not available" cases created by the skip pattern

Practical review question:

- for people coded as not searching but available, what exact branch proves availability?
- for people coded as searching but unavailable, are they observed as unavailable directly, or inferred as unavailable because the questionnaire skips them away from the direct availability test?

## Quick output checks

After coding `lstatus`, always inspect the saved harmonized file:

- adults at or above `minlaborage` with missing `lstatus`
- children below `minlaborage` with nonmissing `lstatus`
- year-to-year shifts in employment, unemployment, and non-LF shares when reviewing a series

If all adults have `lstatus` and all children are blank, that is a strong sign that the age
restriction is behaving correctly.

## Annual labour-status rule
Treat `lstatus_year` much more conservatively than current `lstatus`.

Do not code `lstatus_year` just by carrying over `lstatus == 1` or by using weak evidence that
someone worked at some point in the last 12 months unless that is exactly what the survey's
annual reference is meant to capture.

Only code annual labour status when the questionnaire clearly supports one of these:

- employed during the last 12 months
- usual activity status over the last 12 months
- another explicit annual labour-status concept that can be mapped cleanly

Practical rule:

- if the annual section only gives partial retrospective work information, do not force
  `lstatus_year`
- if the annual section does not provide an annual search-and-availability decision tree, do not
  force annual unemployment
- in many surveys, the correct GLD choice is to leave `lstatus_year` and related annual labour
  status variables missing

Always document this decision in the do-file note so it is clear why the annual block was left
uncoded.

## Non-LF rule
Non-LF is usually the fallback category after employment and unemployment are assigned.

Typical pattern:

```stata
replace lstatus = 3 if missing(lstatus)
replace lstatus = . if age < minlaborage
```

But check for exceptions such as military service, contradictory search responses, or explicit out-of-labor-force screening paths.

## Recommended code shape

```stata
*<_lstatus_>
/* <_lstatus_note>
Document the employed, unemployed, and non-LF logic here.
</_lstatus_note> */
gen byte lstatus = .

* employed
replace lstatus = 1 if ...
replace lstatus = 1 if ...

* unemployed
replace lstatus = 2 if ... & missing(lstatus)

* non-LF
replace lstatus = 3 if missing(lstatus)

replace lstatus = . if age < minlaborage & !missing(age)
label var lstatus "Labor status"
label define lbllstatus 1 "Employed" 2 "Unemployed" 3 "Non-LF", replace
label values lstatus lbllstatus
*</_lstatus_>
```

## Commenting rule for `lstatus`
The `lstatus` comments should describe the decision tree in branch order and should keep the
employed branch broken into separate components where possible.

Preferred comment structure:

- Employed
- Unemployed
- Non-labour force
- Minimum-age restriction

Preferred placement:

- use short comments immediately above each `replace lstatus = ...` line or tight cluster of lines
- make the comments readable as a sequence, for example `E1`, `E2`, `U1`, `N1`
- each comment should explain both what group is being coded and why that line belongs in that branch

For employed, try to comment the pieces separately, for example:

- wage work in the last 7 days
- farm or livestock work
- own-account or household business work
- production for own use, if counted as work
- temporary absence with job attachment

When a labour-status issue affects a known subset, include the case count in the note.

If the survey raises an ICLS-related agriculture issue, note whether subsistence production
is treated as employment only when output is for sale or mostly for sale, or whether the
survey uses a broader work concept.

## Downstream dependency checks
After `lstatus`, review:

- `potential_lf`: usually only meaningful when `lstatus == 3`
- `underemployment`: usually only meaningful when `lstatus == 1`
- `nlfreason`: usually only meaningful when `lstatus == 3`
- `unempldur_l` and `unempldur_u`: usually only meaningful when `lstatus == 2`
- year-based counterparts such as `lstatus_year`

## `nlfreason` rule
`nlfreason` records the main reason a person is outside the labour force. Assign it only after the unemployment decision, which has already considered both job search and availability.

Preference order for the source variable:

- prefer the variable for why the person was not available to work — usually the more informative constraint for people outside the labour force
- if the questionnaire only asks why the person was not looking for work, use that instead
- document the limitation in the do-file comment, and do not invent a synthetic reason the questionnaire does not support

Restrictions:

- keep `nlfreason` restricted to `lstatus == 3`
- do not overwrite unemployment with `nlfreason`; unemployment must already have been assigned before this step

Interpretation note:

- `nlfreason` is often incomplete for some people in the potential labour force because questionnaires do not always ask both branches
- a QC flag on partial `nlfreason` coverage is not automatically a coding error if the skip pattern supports it

## Potential labour force
`potential_lf` should capture people outside the labour force who are close to unemployment but do not satisfy both unemployment conditions at the same time.

Default rule:

- available to work but not looking for work
- looking for work but not available to work

In practice:

- define it only among people with `lstatus == 3`
- set it to missing below `minlaborage`
- do not treat it as a residual category for everyone outside the labour force

When reviewing `potential_lf`, check whether the questionnaire separately identifies:

- job search
- availability

If both are available, `potential_lf` is usually the exclusive-or case:

```stata
replace potential_lf = 1 if looking == 1 & available != 1
replace potential_lf = 1 if looking != 1 & available == 1
```

Then restrict it to the non-labour-force universe.

## Review heuristics
- Prefer same-country prior-year scripts first.
- Then compare with same-survey-type GLD examples from other countries.
- Keep copied logic only if the questionnaire wording, skips, and codes still match.
- If copied logic is wrong, comment it out or replace it; do not leave it active.
- Use note blocks to explain why borderline cases are treated as employed or unemployed.
- When temporary-absence coding is important, quote the questionnaire routing logic in the
  do-file note so the employment definition is reproducible from the instrument.

## Useful reference examples
Locate these example do-files by filename discovery in your local GLD checkout (set `$GLD_ROOT` to the gld `GLD` directory; do not rely on a fixed absolute path):

- Rich temporary-absence and unemployment notes — Albania 2013 LFS:
  ```bash
  rg --files -g 'ALB_2013_LFS*_GLD_ALL.do' "$GLD_ROOT"
  ```
- Complex decision-tree style `lstatus` — Rwanda 2017 LFS:
  ```bash
  rg --files -g 'RWA_2017_LFS*_GLD_ALL.do' "$GLD_ROOT"
  ```
- Simple derived-status pattern — Cameroon 2005 EESI:
  ```bash
  rg --files -g 'CMR_2005_EESI*_GLD_ALL.do' "$GLD_ROOT"
  ```
- Explicit employment, search, and fallback sequencing — Tajikistan 2022 HBS:
  ```bash
  rg --files -g 'TJK_2022_HBS*_GLD_ALL.do' "$GLD_ROOT"
  ```

## Search tips
Use these commands to locate `lstatus` examples:

```bash
rg -n "\\*<_lstatus_|<_lstatus_note|replace lstatus" "$GLD_ROOT" -g '*_ALL.do'
```

To inspect dependent labor variables nearby:

```bash
rg -n "\\*<_lstatus_|\\*<_potential_lf_|\\*<_underemployment_|\\*<_nlfreason_|\\*<_unempldur_" "$GLD_ROOT" -g '*_ALL.do'
```

`$GLD_ROOT` is your local clone's `GLD` directory; discover it once with `find / -type d -name GLD 2>/dev/null` and export it.
