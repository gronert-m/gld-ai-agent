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
