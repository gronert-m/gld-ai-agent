# Reuse a previous year's harmonization

The comparison answers a practical question: does the current survey contain
equivalent information, so that the previous harmonization approach still makes
sense? One assessment agent makes that judgment. Python measures differences;
matching names or similar distributions do not automatically establish equivalence.

## Run it

```powershell
harmonize-compare "C:\surveys\GEO_2023_LFS" "C:\surveys\GEO_2024_LFS"
harmonization "C:\surveys\GEO_2024_LFS"
```

The first command builds local evidence and asks once before the billable
assessment. The session uses at most 50 model requests. It stops after 3
requests in a row with no progress, or after 3 refused requests in a row. A
refused request has a refused tool call and no progress. On a resume, the
consent screen says how many decisions of the earlier session are saved. The
command saves accepted findings while the agent works. A batch saves each
decision that passes the check. A check of evidence writes a flag in the decision and
does not refuse it. These checks are a cited page that the agent did not
read and a cited page or program line past the end. The flag shows in `report.md` and in the
REUSE block of the card. Only an id outside the packet, the schema and the
contract of a route refuse. Run the same command to resume. A saved
assessment loads without a sign-in or another model request.

The saved assessment follows the inputs that the model saw. These inputs are
the reference do-file, the raw files of both years and each document that
the assessment read or cites. A new note in a document folder, a new prompt or a new gld
release does not change it. When one of these inputs changed, the command
still loads the saved assessment and prints one flag line that names the
changed files. It then asks "Type yes to assess reuse again (Enter keeps the
saved assessment)". With Enter, each variable whose cited inputs changed
shows a flag in its REUSE block and goes to Fill, not to a code card. A
resumed session uses the draft rows whose cited inputs did not change. It
keeps the other rows in the draft and never overwrites them.

The second command uses the saved recommendations within the existing
harmonization run. The target survey still needs the assembly prepared by
harmonization-prep. It calculates and checks each proposed variable on that
assembly and presents the usual cards. Approval accepts the displayed source
mapping and the calculated result together. There is no separate mapping approval.

The comparison accepts survey containers, raw master folders or GLD folders.
Passing a container selects its newest version. Passing a specific master or GLD
folder retains that selection; it cannot silently substitute a different version.
The reference can be any selected completed version. The agentic workflow's
target must be the current version used by `harmonization`; an older target is
refused before a paid session. Use `--local` to inspect older target versions.

For the original deterministic diagnostic without a model request, use:

```powershell
harmonize-compare "C:\surveys\GEO_2023_LFS" "C:\surveys\GEO_2024_LFS" --local
```

`--local` never replaces a plan that holds a paid assessment. It also never
writes `plan.json` into the Work folder of the current version for an older
target. In these two cases it writes `comparison.json` and `report.md` in
`Work/harmonization/reuse/local` and leaves `plan.json` as it is. With no
assessed plan, `--local` writes the free plan, as before.

## What goes to the model

- The opening holds an index of both years' columns, labels, files and
  aggregate differences.
- The opening holds the variable blocks, helper inputs and dependencies of
  the previous do-file. A tool reads up to 200 lines of that do-file at a time.
- A tool gives the aggregate column profiles. A profile holds the value labels
  of a column with at most 40 codes, as the privacy gate of Fill does. For a
  column with more codes or labels, the profile says why the labels are
  withheld.
- The agent reads the questionnaires and technical documents of both years
  with the document tools of harmonization. The pages that it reads go to the
  model.
- A schema asks for a decision for each requested GLD variable and a review
  of the new source columns.

The value labels of identifier and text columns stay on the computer. The
lines of the previous do-file go to the model as they are. A line can hold a
literal value, for example a household code in a correction. The
harmonization run also gives Fill the previous construction of each assessed
variable. The target year's completed do-file and harmonized output are not
inputs. The reference year's completed output can be read locally to test a
translated reference construction.

## How the recommendation changes the work

| Assessment | Next action |
|---|---|
| Same sources and equivalent information | Reuse a supported construction and calculate the card. |
| Renamed sources and equivalent information | Substitute the verified names and calculate the card where supported. |
| Equivalent information with changed response codes | Give Fill the explicit code map and previous construction. |
| Sources found, but construction needs changing | Run Fill with those sources; do not repeat Find. |
| Sources unknown or uncertain | Run Find, then Fill. |
| Unresolved or unavailable | Show an unresolved card with the reason; the user can investigate with the agent or skip. |

A recommendation to reuse and the ability to translate the old code are separate.
The existing local translator supports a limited set of constructions and checks
them against the reference year's results. Where it cannot safely translate a
construction, Fill expresses the old approach using the identified current sources.
The card explains that handoff; it does not pretend that a target-year test has
already passed.

A GLD variable can need several raw columns, helper variables and approved GLD
parents. The assessment covers that whole input set. Ambiguous assembled-column
matches go back to investigation. The existing dependency checks and approval
workflow continue to apply, including recalculation after an upstream change.

New columns receive explicit consideration: they may be renamed inputs, better
sources, newly available information, or unrelated administrative fields. A
working previous construction does not justify ignoring a better current source.

## Review screen

The comparison first shows a grouped table of GLD variables, source mappings and
next actions. Full reasons and proposed edits are saved in the report. During
harmonization, each variable card adds the reuse explanation to its normal logic,
statistics and checks:

```text
REUSE    Reuse with renamed sources
SOURCE   AGE -> AGE_YRS
WHY      Both record age in completed years.
CHANGE   Replace the previous source name.
RESULT   [Calculated current-year statistics and checks]

[a] approve   [s] ask agent   [k] skip   [c] show code
```

The example is illustrative. The actual card uses the assessment and measured
result. The REUSE block also says what the run did, for example "Fill got the
assessed sources, and Find did not run." It shows the new-source and
shared-setup findings that name the variable. These cases give a flag line:

- A reuse decision adds a source or needs adjusted sources. The variable then
  goes to Fill.
- A finding names a better source for a reused variable.
- The proposal reads other columns than the assessed sources.

The run writes the REUSE block only when it used the assessment. A card whose
assessed source the run refused has no REUSE block, because Find chose its
source. An unresolved or unavailable assessment gives a LOGIC line that names
the assessment, because no Find ran. The user can ask the card agent to
investigate or revise a recommendation; the revised construction is
calculated again before approval.

## Saved files

The target survey's `Work/harmonization/reuse` folder contains:

| File | Purpose |
|---|---|
| `assessment.json` | Complete accepted agent assessment. |
| `assessment-draft.json` | Accepted variable findings from an incomplete session, each with the inputs that it cites. |
| `assessment-status.json` | Request usage, completion and stop reason. |
| `assessment-requests.jsonl` | Value-free request audit. |
| `comparison.json` | Locally measured input differences. |
| `plan.json` | Instructions consumed by the normal harmonization run. It records the reference folder relative to the target's folder. When that folder is not found, the run looks in the target's folder, uses a matching do-file there and records that folder. |
| `report.md` | Readable recommendations, sources, reasons and changes. |

The assessment does not approve variables or certify the old code as correct.
Current-year execution, checks and the human's card decisions remain necessary.
An interrupted session preserves accepted findings; it does not publish a partial
assessment as a complete reuse plan.
