# Survey board

Built 2026-09-15T14:05:13Z. One row per survey. The board reads the existing reports and logs and writes nothing into any survey.

| survey       | data      | doc       | doc actions | labels | relationships [1] | merge inv. [3] | waived [2] | last activity |
|--------------|-----------|-----------|-------------|--------|-------------------|----------------|------------|---------------|
| IND_1999_EUS | never run | never run | -           | -      | -                 | -              | -          | -             |

- The data column shows the words the data check recorded: OK, REVIEW, or NOTHING DELIVERED.
- The doc column shows the words the doc check recorded: PROCEED, REVIEW, BLOCKED, or NOT RUN.
- "never run" means the log holds no run entry for that check.
- "unreadable right now" means a report file exists but does not parse. A run may be writing it. Look again after the run.
- A "-" cell means the file for that column does not exist.
- [1] as of the last local or prep run. A relationships run asked through the mailbox reports into the mailbox result folder, not into the survey.
- [2] as of the last doc run. A waiver whose file changed later is void, and this count cannot see that.
- [3] merge investigation pairs from merge_investigations.json. "open" means a recorded hypothesis has not yet run.
