# Metadata Review Contract

Step 1 always stops for human review. Disagreements use sequential ids:
`ITEM-001`, `ITEM-002`, and so on. The reviewer must not change those ids or
field names.

Every report ends with:

```markdown
## 6. Review Approval

- Status:      <<< approve | revise | reject >>>
- Reviewer:    <<<  >>>
- Explanation: <<<  >>>
```

The validator writes this handoff beside the report:

```text
Work/1 - Metadata Comparison/
  CCC_YYYY_SURVEY_Metadata_Review_Approval.json
```

Step 2 requires a valid artifact whose `stage` is `metadata-review` and whose
`status` is `approved`. The artifact records SHA-256 hashes for both the
human-edited Markdown and its matching metadata-comparison JSON, so either file
changing invalidates the gate. See `review_approval.schema.json` for its shape.
