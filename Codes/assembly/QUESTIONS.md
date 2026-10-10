# Duplicate identity decisions

This file records the owner decisions behind duplicate-bucket review. The
workflow first makes a unique **storage key** so assembly can run. It reports
separately whether the people behind that key have been understood.

## 1. May a technical sequence enter `pid`?

**Decision:** yes. When retained rows still share the source person key, code
adds a stable `dup_seq` and may use it in `pid`. The resulting ID is explicitly
provisional and release-specific when any bucket remains unclear. `dup_seq`
never enters `hhid`.

The alternatives and their costs are:

1. **Do not use `dup_seq`.** Free, but the person key remains non-unique. The
   current ID builder creates neither `hhid` nor `pid` when the sequence has no
   accepted role. GLD therefore has no usable unique `pid`.
2. **Use a provisional technical sequence.** Recommended. Local code creates
   it for free after the normal duplicate review. If a risky old resolution
   must be reconsidered, the next prep run asks the usual billable yes and
   allows at most eight model requests for that dataset.
3. **Stop until a human resolves every group.** No model cost, but it blocks
   assembly and requires human review of potentially hundreds of groups.

This is an explicit GLD knowledge and contract exception to the older blanket
rule against constructing `pid` from row order. The sequence is stable under
row reordering because code orders retained records by their content digest.

## 2. Which values may the agent see?

**Decision:** the normal bucket inventory is value-free. It contains agreement
patterns, counts, proposed evidence roles, and opaque group tokens. If that is
insufficient, `open_group` may expose selected values from one group:

- age;
- sex;
- relationship to the household head;
- interview date, visit, wave, month, quarter, or another period field;
- other columns the agent names and explains.

Names are a privacy risk. They may be sent only through `open_group`, after the
person accepts the billable-step notice that raw values can enter the model
provider's session. Durable reports and action files never store opened raw
values. The tool permits at most three opened groups from one bucket and at
most twelve from one dataset.

## 3. What happens to resolutions made by the old rule workflow?

**Decision:** recertify safe cases locally and rerun risky cases after the
normal billable yes.

| Choice | Treatment | Cost |
|---|---|---|
| Recertify safe rules | `drop_exact` and a documented period `add_to_key` are remeasured by code. They are kept only if they still produce a unique storage key. | Free; no model request. |
| Reconsider risky rules | `keep_most_complete`, `add_sequence`, mixed rule sets, or a failed recertification go through bucket review on the next prep run. | Billable only after the usual yes; at most eight requests per dataset. |
| Discard every old resolution | Rebuild all bucket rulings even when code can prove the old result. | Highest model cost and unnecessary repeated review. |

The second row is the chosen treatment for risky results. A saved action is
bound to the source dataset hash; a changed source is never silently given an
old action map.

