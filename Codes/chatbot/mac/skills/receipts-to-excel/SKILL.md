---
name: receipts-to-excel
description: Build receipt spreadsheets with source references and verified literal totals.
---

Determine the requested columns, currency treatment, and receipt coverage before
writing. For each receipt retain a relative source path and page/location. Extract
only visible values; flag unreadable dates, merchants, currencies, amounts, or
other required fields. Do not guess missing values or silently count duplicates.
Keep mixed currencies separate unless an explicit conversion rule was requested.

Record the requested output matrix as xlsx_range checks, including headers and
blank cells. Missing receipt fields need separate unresolved assertion checks;
a matching blank cell does not establish a complete receipt. Source transcription
and coverage remain unverified unless independently reviewed. For totals use
xlsx_total checks on plain numeric input cells and a separate literal total cell.
Formula expressions and cached formula results do not establish calculated totals.
Use existing write approval tools, then reopen the saved workbook and verify it.
Do not report completed while any required field or source review is unresolved.
