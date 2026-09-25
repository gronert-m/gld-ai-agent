export const meta = {
  name: 'variable-domain-tools',
  description: 'Add fourteen registry-backed local checks to binding GLD variable contracts',
  phases: [{ title: 'Build' }, { title: 'Check' }],
}

const SPECIFICATION = `
Build fourteen versioned variable-domain capabilities behind one stable
run_variable_check interface. Cover age, functional difficulty, household
relationship, education attainment, labor-force state, employment arrangement,
wages, work time, ISIC, ISCO, weights, identifiers and panels, geography, and
migration.

The variable contract compiles a deterministic tool plan from the GLD variable
name and optional binding.checks declarations. The plan must carry a registry
manifest hash. Unknown capability ids, stale manifests, unknown fields and
invalid configuration fail closed. Page configuration overrides model-supplied
settings. The model can call only capabilities enabled for its current variable
and cannot name a Python handler.

Handlers run locally against the assembled scratch frame. They return only
aggregate counts, flags and hashes. Tool arguments and respondent values do not
enter the receipt. A page may mark a check required. Every called check must run
again against the final coding block before its receipt enters the variable
card.

The ISIC and ISCO handlers bundle the official GLD Code, Label and Version
reference files and put their content hashes in each applicable receipt. For
the full observed source they build a match matrix across every supported
revision and these explicit candidates: unchanged, left-pad to four digits,
right-pad to four digits, truncate to four digits, left-pad then keep the first
two digits plus 00, and right-pad then keep the first two digits plus 00. Every
cell counts matched and unmatched distinct source codes and observations. It
also counts individual unmatched codes over one percent and whether all
unmatched observations together exceed one percent.

A documented crosswalk is authoritative. Accept either a small raw-to-target
mapping or a target column already materialized from an approved crosswalk.
Validate complete observed-source coverage, target membership in the declared
revision and exact agreement with the output. Do not let an automatic format
override it. A source broad classification only triangulates the selected
detailed result. A true one-digit ISCO source cannot create occup_isco or
establish isco_version. An automatic format with complete coverage still
requires semantic human review.

Prove all fourteen capabilities through the registry on synthetic frames. Prove
that all 176 GLD pages compile, that 134 receive at least one capability, that
invalid plans fail, that receipts are value-safe, and that required checks and
final-block refresh are enforced. No test may make a model or network call.
Run the harmonization, remote and readiness suites with bytecode and pytest
cache writes disabled. Record any baseline-only failure.
`

phase('Build')
const build = await agent(`Build this specification in the current worktree.\n${SPECIFICATION}`, {
  label: 'build:variable-domain-tools',
  phase: 'Build',
})

phase('Check')
const check = await agent(`Check this specification against the current worktree.\n${SPECIFICATION}\nBuilder report:\n${JSON.stringify(build)}`, {
  label: 'check:variable-domain-tools',
  phase: 'Check',
})

return { build, check }
