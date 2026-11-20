# Step 3 Template Assembly Contract

The official runtime template is:

<https://raw.githubusercontent.com/worldbank/gld/refs/heads/main/Support/C%20-%20Templates/GLD_Harmonization_Template.do>

The Step 3 author produces a `gld-harmonization-blocks-draft-1` JSON
payload containing survey identity, the six Section 1 setup locals, optional
preamble fields, database-assembly code, the highest-safe education target,
and ordered `target`/`code` block entries. `code` may be a
string or an array of lines. An optional `note` is rendered
deterministically as starred Stata comments inside the same authorized block
interior.

The setup values `vermast` and `veralt` include their uppercase `V` prefix (for
example, `V01`). The template uses these same locals for folder construction and
for the harmonized variables; their variable blocks are therefore immutable.

The assembly manifest records the template-derived editable allowlist,
immutable targets, and editable header fields. The deterministic assembler owns
all tags, headings, variable order, labels,
special percent tags, and Section 9. It inserts code only inside ordinary
template blocks, plus the documented Section 1 fields. Template-derived
variables are closed to source coding. Education permits only the selected
highest-safe target; the other education targets remain template-derived. The assembler enforces the dependency chain and redirects the closed educat4 block to educat5 when educat5 is the highest safe target.

Outputs in `Work/3 - Harmonization`:

- `[CCC]_[YYYY]_[Survey]_Block_Payload.json`
- `[CCC]_[YYYY]_[Survey]_Candidate.do`
- `[CCC]_[YYYY]_[Survey]_Assembly_Manifest.json`
- `Format Review/[CCC]_[YYYY]_[Survey]_Format_Review.json`
- `Format Review/[CCC]_[YYYY]_[Survey]_Format_Review.md`
- optional `Format Review/[CCC]_[YYYY]_[Survey]_Pre_Format.do` when replacing an
  existing production program

Only a passed review may atomically replace the standard program in
`Programs`. Any other `.do` file already in that production folder
is a hard-stop ambiguity; the reviewer does not delete it.


