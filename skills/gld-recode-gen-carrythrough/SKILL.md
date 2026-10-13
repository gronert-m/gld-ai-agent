---
name: "stata-recode-gen-carrythrough"
description: "Use whenever you read, review, compare, or write Stata code that uses recode ..., gen(...). Reminds the agent that values not listed in the recode may stay unchanged, so omitted values are not automatically missing or uncoded."
---

# Stata Recode-Gen Carrythrough

## When to use
- A Stata do-file uses `recode ..., gen(newvar)`.
- You think a value was "not coded" because it was not listed in the recode line.
- You are comparing two coding approaches and want to know whether there is a real mismatch.
- You are reviewing your own Stata logic and want to know what the generated variable really contains.

## The rule you must remember
If Stata code says:

```stata
recode oldvar (...), gen(newvar)
```

then a value that is **not** listed in the recode rule may be copied into `newvar` unchanged.

That means:
- not listed does **not** automatically mean missing
- not listed does **not** automatically mean uncoded
- not listed can simply mean "kept as is"

If you forget this rule, you will invent fake mismatches.

## Use this idiot-proof checklist
Do not skip steps.

1. Find the exact `recode ..., gen(...)` line.
2. Write down the raw values that are explicitly changed.
3. Write down the raw values you care about that are **not** mentioned.
4. Ask: if they are not mentioned, do they stay the same number?
5. Find the label definition for the new variable.
6. Ask: if the value stays the same number, what does that number mean in the new variable?
7. Only after that decide whether there is a real mismatch.

## Three questions to force yourself to answer
Before writing any note, answer these:

1. Was the value explicitly recoded?
2. If not, did it carry through unchanged?
3. If it carried through, does the carried-through value already have the correct meaning?

If the answer to question 3 is yes, then there is no real coding problem.

## What to conclude
- If a value carries through unchanged and the new variable labels give it the intended meaning, treat it as aligned.
- If a value carries through unchanged but lands outside the labeled range, flag it.
- If a value carries through unchanged but the meaning now differs from GLD or from the intended harmonized meaning, explain that difference in words.

## Example

Stata code:

```stata
recode q12_13 (1 2 3=1) (5=3) (6=2), gen(empstat)
label define lblempstat 1 "Paid employee" 2 "Non-paid employee" 3 "Employer" 4 "Self-employed"
label values empstat lblempstat
```

What a careless reader might say:
- `Code 4 is not listed, so self-employed workers were not coded.`

What the careful reader should say:
- `Code 4 is not listed, so it carries through as 4.`
- `In the new variable, 4 is labeled self-employed.`
- `So self-employed workers were coded after all.`

Correct conclusion:
- aligned, not a mismatch

## How to write it
Bad:
- `SARMD did not code self-employed workers because 4 was not listed in the recode.`

Good:
- `Although code 4 is not explicitly listed in the recode line, it carries through unchanged. In the generated variable, code 4 is labeled self-employed, so this part is aligned.`

## Red flags
- carried-through values above the labeled range
- carried-through values with no label definition at all
- carried-through values that keep a raw survey number but no longer have the intended harmonized meaning
- notes that say "not coded" without first checking carrythrough

## Best use in GLD work
Use this rule when:
- comparing GLD to SARMD, GMD, or any other Stata-based source
- reviewing old harmonization code
- checking whether a mismatch is real or just a reading mistake
- writing issue notes, comparison memos, or review tables

## Final reminder
When you see `recode ..., gen(...)`, slow down.

Do **not** assume:
- omitted means missing
- omitted means uncoded

First check whether omitted values were simply kept as they were.
