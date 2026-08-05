# Report structure (canonical reference)

This file documents the fixed structure produced by `build_report.py`. It is a
reference, not a runtime template.

```markdown
# [CCC] [YYYY] [Survey] - Metadata Comparison Report

- Generated: <date>
- Tool version: <x.y.z>
- Config: <path>
- Overall verdict: PASS | DISAGREEMENTS

## 1. Inputs discovered and pairing
<table>

## 2. Cross-format equivalence
<table>

## 3. Data profile
<tables>

## 4. Metadata comparison
<finding tables>

## 5. User Input Required

### [ITEM-00X] <unit> - <dimension> - `<variable>`
- Data:          <...>
- Documentation: <...>
- Decision:    <<< accept-data | accept-doc | custom >>>
- Explanation: <<<  >>>

## 6. Review Approval

- Status:      <<< approve | revise | reject >>>
- Reviewer:    <<<  >>>
- Explanation: <<<  >>>
```

## Parsing contract

`gld-metadata-review` requires:

- ITEM headers matching `ITEM-\d{3,}`.
- One item per disagreement in the matching JSON sidecar, in the same order.
- Completed `Decision` and `Explanation` fields for every item.
- The overall approval block for every report, even when there are no ITEM
  blocks.

Do not rename item ids or field labels. Step 2 requires the validated
`*_Metadata_Review_Approval.json` artifact.
