# Step 4 Output Contract

Write the report and JSON sidecar to `Work/4 - Prior Harmonization Comparison/`
using the current survey id as the filename prefix.

The JSON has `schema_version: gld-prior-comparison-draft-1` and one of two
statuses:

- `no_prior`: `prior_survey` is null, comparisons are empty, and the automatic
  chain may continue.
- `compared`: records canonical prior identity, classification, questionnaire
  evidence, and one comparison record per hard-coded target.

For a changed questionnaire, comparison records contain source signatures and
no detailed `code_comparison`. For an unchanged questionnaire, every record also
contains normalized-code equality, hashes, and a bounded diff.

The final assessed JSON adds:

```json
{
  "assessment": {
    "summary": "Brief overall interpretation.",
    "notes": {
      "target_name": "Brief evidence-grounded explanation."
    }
  }
}
```

Notes are required for every target when the questionnaire changed, and only
for unequal targets when it did not. The Markdown report mirrors these notes.
It must not contain unresolved `<<< >>>` fields because Step 4 feeds the later
combined human review rather than creating its own gate.
