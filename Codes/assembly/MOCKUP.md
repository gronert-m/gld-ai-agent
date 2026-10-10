# Duplicate bucket review mockup

The screen separates two questions that used to be mixed together:

1. **Can Stata store every retained row under a unique key?**
2. **Do we understand whether repeated rows represent the same or different
   people?**

The first can be green while the second stays yellow.

## Before

```text
DUPLICATES
people.dta: 410 duplicate rows on hhid person_no

Type yes to ask the model about duplicates:
```

This gives no indication of patterns, consequences, privacy, cost, or what the
model will decide.

## After the free local scan

```text
─ duplicate identity review ─────────────────────────────────────────
people.dta · best key hhid person_no

Code found 200 duplicate groups and grouped matching patterns together.
Exact copies are certified locally before any model request.

bucket  likely pattern       groups  rows  confidence  consequence
------  -------------------  ------  ----  ----------  -----------------------
code    exact copies              3     6  sure        drop 3 later copies
B1      different people        180   360  sure        keep all; add dup_seq
B2      same person              15    30  sure        keep most complete row
B3      possible twins            1     2  unsure      keep both; add dup_seq
B4      mixed / unclear            1     3  unsure      keep all; flag yellow

STORAGE KEY          hhid person_no dup_seq · UNIQUE
IDENTITY REVIEW      1 bucket unclear · YELLOW
PID                  unique, provisional and release-specific

PRIVACY
The table contains no raw values. If aggregate evidence cannot decide a
bucket, open_group may send selected raw values, including names, to the
model provider. Opened values are not written to the durable report.

COST LIMIT
At most 8 billable requests for people.dta. Three refused answers with no
progress stop the session. Any bucket still open becomes unclear and keeps
all rows.

Type yes to review the four reasoning buckets (Enter skips):
```

## After the agent ruling

```text
─ duplicate identity result ─────────────────────────────────────────

bucket  type                    groups  action                 reason
------  ----------------------  ------  ---------------------  -----------------
B1      different people          180  keep all + dup_seq     core traits differ
B2      same person                 15  keep one               answers repeat and
                                                               one row is fuller
B3      different people: twins      1  keep all + dup_seq     same age/sex but
                                                               names differ
B4      unclear                       1  keep all + dup_seq     mixed pair patterns

✓ Storage key is unique. assembly.do can continue without Python.
! Identity review is incomplete. B4 is yellow; pid is provisional.
! Person modules without their own discriminator give values only to
  dup_seq 1. The report names the later people that remain missing.

Saved:
  duplicate-resolution.json
  duplicate-resolution.md
  duplicate-actions/people.dta.csv

In prep chat, the person can inspect a bucket and change its ruling after a
typed yes. Different-people, twins, and unclear rulings can never delete rows.
```

The CSV is a value-free sidecar containing source row number, keep action,
technical sequence, opaque bucket and group tokens, and the ruling type.
`assembly.do` imports it, checks one action per source row, applies the fixed
actions, and asserts the resulting storage key is unique. It therefore runs
by itself in Stata after Python has produced the reviewed sidecar.

