# Identification Review Contract

The Step 2 assembler assigns one stable id per unresolved issue in fixed concept
order: `REV-001`, `REV-002`, and so on. Each aggregated decisions JSON item
contains its allowed decisions.

Every report ends with:

```markdown
## Review Approval

- Status:      <<< approve | revise | reject >>>
- Reviewer:    <<<  >>>
- Explanation: <<<  >>>
```

The validator writes:

```text
Work/2 - Identification/
  CCC_YYYY_SURVEY_Identification_Review_Approval.json
```

The Step 3+ automatic chain requires a valid artifact whose `stage` is
`identification-review` and whose `status` is `approved`. It records SHA-256
hashes for both the human-edited Markdown and the matching decisions JSON, so
either file changing invalidates the gate.
