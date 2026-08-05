# GLD Identification

Stage 2 concept-identification layer for the GLD pipeline. It runs after
metadata comparison and before harmonization code is written.

```text
gld-identification/
  SKILL.md
  references/
    report_contract.md
    review_item_contract.md
    corpus_learning.md
  scripts/
    assemble_identification_report.py
    check_metadata_review_approval.py
    query_corpus_by_tag.py
    sync_corpus.py
  subskills/
    ids/              # hhid and pid
    weights/          # weight, weight_q, weight_m
    geo-significance/ # geographic significance level for subnatidsurvey
    education/        # highest safe educat# mapping table
    migration/        # migration section and time-frame inventory
    ind-occ-class/    # ISIC/ISCO family and version
    lstatus/          # ICLS concept and lstatus conditions
```

Step 2 requires an approved `*_Metadata_Review_Approval.json`. Its outputs go
to `<...>_GLD/Work/2 - Identification/`, then
`gld-identification-review` validates one `REV-nnn` response per issue plus
the overall approval before the automatic Step 3+ chain starts.
