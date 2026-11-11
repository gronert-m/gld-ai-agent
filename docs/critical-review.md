# Critical review: an easier, reliable harmonization workflow

Date: 2026-10-30. Release: `0.1.0-rc21`, branch `gld-stable`.
Release commit:
`33582177248e80c46d1b08b2ad5515d5f7aa5029`. Its source commit is
`f34ce9a858b003012f0f28f715ff20bebe024e63`.

## Summary

The system should do the routine work and ask people to resolve meaningful
uncertainty. A person should not need to understand internal JSON files,
choose which command repairs a failed stage, or repeat decisions after a
small correction.

The main design problem is divided responsibility. Stage commands, saved
records, model sessions, review screens, and export each interpret part of
the workflow. The user must resolve disagreements between them. The goal
is one coherent process, with specialist modules behind it and a simple
correction path in front of it.

## Target user experience

1. Select the survey and desired outputs. The system discovers the material
	and asks only when the survey version or scope is ambiguous.
2. Review one execution plan: work to reuse, new work, spending limit, and
	decisions that require human approval.
3. Let the system prepare data, gather evidence, propose mappings, and run
	checks. Independent work continues when one item needs attention.
4. Review a short queue of decisions, grouped by shared cause. See the
	evidence, recommended action, and effect before choosing.
5. Correct a rule, mapping, label, join, or code block in place. The system
	validates it, updates affected results, and preserves unrelated work.
6. Publish a checked, reproducible delivery. Resume and undo remain available.

Routine work runs under the approved policy. Ambiguous scientific choices,
new spending, and consequential exclusions do not become automatic merely
because a model reports high confidence.

## Priorities

First protect accepted work and correct weak validation. Then put a shared
workflow behind the commands. Introduce easier review and correction on
that foundation. Splitting files or reducing prompts alone will not solve
the problem.

## Design issues

### D01. The user acts as the workflow coordinator

**Locations:** [setup-guide.md](setup-guide.md#L13), the three-command workflow;
[run_harmonization_prep.py](../Codes/readiness/run_harmonization_prep.py#L3365),
`_run_blocks`; [survey_run.py](../Codes/harmonization/survey_run.py#L275), the agent passes;
[survey_paths.py](../Codes/readiness/survey_paths.py#L40), survey resolution.

**Problem:** Users must understand stage order, output folders, and which
command repairs which state. Raw data, documents, and Work are selected
through separate searches, which can choose different survey versions.
This makes operational knowledge a prerequisite for harmonization.

**Solution logic:** Offer one goal-oriented entry point. Resolve one survey
context and compute the work needed for the requested outputs. Reuse valid
results and run missing prerequisites automatically within the approved
budget. Keep the stage commands as expert tools, backed by the same
coordinator. Show the active release, progress, outstanding decisions,
and the next action. Do not make users diagnose internal stage names.

**Acceptance check:** A user selects a survey once. The normal workflow
reaches a reviewable proposal without command switching. An interruption
resumes the required work, not the entire process.

### D02. Major functions own too many responsibilities

**Locations:** [section_run.py](../Codes/harmonization/section_run.py#L3015),
`run_agent`; [proposal_review.py](../Codes/harmonization/proposal_review.py#L9513),
decision records; [run_harmonization_prep.py](../Codes/readiness/run_harmonization_prep.py#L3365),
stage execution and screen navigation.

**Problem:** `run_agent` spans 3,639 lines and contains 115 nested functions.
It combines model sessions, execution, persistence, cards, dependencies,
reopening, and recovery. Size is a warning, not proof of failure. The
important defect is that changing one responsibility requires understanding
the others and their shared mutable state.

**Solution logic:** Factor by responsibility, not by screen or run mode.
Extract proposal generation, execution and validation, artifact storage,
and decision handling behind small public interfaces. Let the coordinator
choose work and let the screen display results. Reuse those interfaces for
interactive, remote, and evaluation runs. Move one tested operation at a
time; do not replace the application with a new framework.

**Acceptance check:** Test a correction, replay, or approval without a
terminal or model client. Changing screen wording cannot change stored
decisions. A new execution mode does not duplicate workflow policy.

### D03. Saved work has no consistent lifecycle across stages

**Locations:** [run_harmonization_prep.py](../Codes/readiness/run_harmonization_prep.py#L2029),
`assemble_the_datasets`; [payload_builder.py](../Codes/harmonization/payload_builder.py#L334),
assembly inputs; [code_built.py](../Codes/harmonization/code_built.py#L447), ID metadata;
[proposal_review.py](../Codes/harmonization/proposal_review.py#L9600), immutable approvals.

**Problem:** Prep can remove its accepted outputs before a replacement
exists. Later stages depend on several metadata files that can disagree.
By contrast, variable approvals already use immutable records. Users must
know which files are durable decisions and which are disposable outputs.

**Solution logic:** Give one storage component ownership of artifact
versions, input identities, and active pointers. Each stage writes a
candidate, validates it, then atomically adopts it. Preserve the prior
accepted version on failure or cancellation. Derive displays and reports
from that record. Store lineage and decisions centrally in meaning, not
necessarily in one large file or a new database. Share large input datasets;
do not copy respondent data into every decision record.

**Acceptance check:** Skip, cancel, or crash any stage without losing the
last accepted result. No correction requires manual synchronization of
internal JSON files. Undo selects a known version and triggers the right checks.

### D04. Corrections need one dependency-aware path

**Locations:** [section_run.py](../Codes/harmonization/section_run.py#L5898),
`reopen` and `recheck`; [approved_columns.py](../Codes/harmonization/approved_columns.py#L139),
dependency tracking; [fresh_checks.py](../Codes/readiness/fresh_checks.py#L554),
refresh decisions; [proposal_executor.py](../Codes/harmonization/proposal_executor.py#L112), result identity.

**Problem:** Card reopening and dependent replay exist, but the same model
does not cover all inputs and stages. Readiness can trust an old clean
record after external edits. Result hashes identify an ordered value list,
not values attached to stable record IDs. A small change can therefore be
missed or cause unnecessary review.

**Solution logic:** Extend dependency tracking to data, documents, labels,
rules, recipes, and decisions. A correction creates a candidate and shows
its affected outputs. Run deterministic checks first. Recompute only
dependent work; use a model only when interpretation must change. Compare
results by record identity. Preserve approvals whose relevant evidence and
results remain valid. If dependencies are unknown, recheck the affected
section and explain why.

**Acceptance check:** Changing an earnings unit updates affected wages and
checks, but does not rerun geography. Reordering unchanged records does not
ask for approval again. External edits are detected without paid calls.

### D05. Assembly models a fixed sequence instead of survey structure

**Locations:** [assembly.py](../Codes/assembly/assembly.py#L855), `build_plan`;
[key_agent.py](../Codes/assembly/key_agent.py#L2609), `place_joins`;
[assembly.py](../Codes/assembly/assembly.py#L1214), `measure_plan`.

**Problem:** The builder appends the master's period slices, then merges
other inputs. It cannot describe arbitrary groups of joins and appends.
After some joins it infers the result's key from a source key rather than
measuring the intermediate result. The user must repair a generated program
when the survey does not fit this assumed shape.

**Solution logic:** Model assembly as a graph of explicit inputs, operations,
and intermediate results. Each result records its row unit, keys, lineage,
and measured cardinality. Discover candidate structures from metadata and
documentation, then test them locally. Ask the user only when several
valid structures have different meanings. Generate code from the chosen
graph. Also support an external recipe through the same input/output contract;
do not require arbitrary Stata code to fit a small parser.

**Acceptance check:** Household-person modules, period stacks, job-level
tables, and lookup joins use the same operation model. Every executed step
checks its actual output key. One corrected join does not rebuild unrelated branches.

### D06. Review order reflects agents more than the user's decisions

**Locations:** [survey_run.py](../Codes/harmonization/survey_run.py#L275),
draft and card passes; [section_run.py](../Codes/harmonization/section_run.py#L6308),
`card_pass`; [section_run.py](../Codes/harmonization/section_run.py#L771),
`skipped_review`; [section_run.py](../Codes/harmonization/section_run.py#L886), reopening.

**Problem:** The default review follows agent and variable order. Some
constants, keys, and reused results are grouped or accepted by code, but
the general interaction remains card-led. Skipped cards return at the end.
Related symptoms can ask for separate attention when one decision would
resolve them all.

**Solution logic:** Build a decision queue from uncertainty, impact, and
shared cause. Group consequences of one choice and present evidence,
recommendation, and before/after effects together. Offer batch approval
for qualified low-risk groups. Permit automatic acceptance only under an
explicit policy with sufficient evidence; model confidence alone is not
enough. Distinguish defer from deliberate exclusion. Keep search, reopen,
direct editing, assisted editing, and undo available at any time.

**Acceptance check:** One routing correction resolves its dependent cards
as a group. Routine metadata do not require repeated individual answers.
A deliberate exclusion stays decided until relevant evidence changes.

### D07. Validation does not consistently prove what the workflow assumes

**Locations:** [dataset_profile.py](../Codes/datacheck/dataset_profile.py#L888),
`compare_profiles`; [data_check.py](../Codes/datacheck/data_check.py#L1103),
`rescue_links`; [compare_gate.py](../Codes/harmonization/compare_gate.py#L319), reuse scoring;
[key_agent.py](../Codes/assembly/key_agent.py#L2609), merge assumptions.

**Problem:** Summary agreement is used to establish conversion identity.
An overall reuse score can hide the loss of a rare category. A source key's
uniqueness can be assumed to hold after a merge. Adding more checks around
these weak claims does not make the result trustworthy.

**Solution logic:** State the claim each check proves: readable structure,
record identity, value equality, valid construction, or methodological
support. Match the method to that claim. Use summaries to screen candidates,
record-level checks for equivalence, and category-specific checks for recodes.
Check missingness separately. Treat insufficient evidence as unknown. Keep
execution, quality, human decision, and freshness as distinct result fields.
Do not replace an independent verifier with the generator it is checking.

**Acceptance check:** Swapped values under fixed IDs fail equivalence. A
lost rare category cannot pass through a high overall score. Reports explain
what was proved, what remains uncertain, and what decision is needed.

### D08. Automation permission is spread across commands and prompts

**Locations:** [watch_and_run.py](../Codes/remote/watch_and_run.py#L1151), remote launch;
[run_harmonization_prep.py](../Codes/readiness/run_harmonization_prep.py#L1444), automatic steps;
[duplicate_agent.py](../Codes/assembly/duplicate_agent.py#L1942), code-selected exclusions.

**Problem:** Remote requests without spending consent can launch prep steps
that spend by default. Separately, code can exclude all conflicting rows
under a repeated key after duplicate resolution is declined or unsuccessful.
These are different symptoms of the same ownership problem: a local step
decides what permission a wider workflow implies.

**Solution logic:** Approve one run policy covering budget, data access,
writes, and acceptance rules. Enforce it at the action boundary, including
each paid request, rather than relying on whether a prompt was displayed.
Automate routine work within that policy. Ask again only for a material
extension. Preserve conflicting observations separately and recommend a
resolution; do not interpret a declined decision as permission to discard them.

**Acceptance check:** Remote and interactive runs enforce the same policy.
An empty spending permission causes zero paid calls. A user can authorize a
bounded task once without approving each harmless internal step.

### D09. Shared facts and rules have several owners

**Locations:** [schema_catalog.py](../Codes/harmonization/schema_catalog.py#L319), catalog scope;
[schema-sources.json](../Environment%20Prepping/GLD%20Schema/schema-sources.json#L282), deferrals;
[survey_paths.py](../Codes/readiness/survey_paths.py#L53) and
[label_sources.py](../Codes/varprofile/label_sources.py#L129), copied archive rules;
[build_profiles.py](../Codes/varprofile/build_profiles.py#L81), staged profiler code.

**Problem:** Policy is split between Python tables, schemas, skill prose,
and copied utilities. There are also identical profiling scripts in two
trees. The fixed variable inventory mixes tool support with decisions
about what to harmonize. A change can require parallel edits, while users
cannot easily distinguish unavailable evidence from an unsupported feature.

For example, [profile_variables_program.do](../Codes/Summarized%20Data/do/programs/profile_variables_program.do#L1)
and its [packaged copy](../Codes/Summarized%20Data/gld_var_profile/do/programs/profile_variables_program.do#L1)
are byte-identical. They need one maintained source, not two manual edit targets.

**Solution logic:** Give each fact one authoritative owner. Separate GLD
definitions, implementation capability, and survey scope. Generate views,
documentation, and distribution copies from those sources. Share small,
dependency-light utilities rather than copying them. Reuse the existing
content-keyed profile and document caches; avoid another per-agent evidence
store. Record the evidence used so changed material invalidates the right work.

**Acceptance check:** One rule change reaches all consumers. Every requested
variable has an explicit disposition. Unchanged evidence is reused without
another paid interpretation, and unsupported work is not labelled unavailable.

### D10. Delivery is not a single reproducibility contract

**Locations:** [export_do.py](../Codes/harmonization/export_do.py#L1055), assembly selection;
[export_verify.py](../Codes/harmonization/export_verify.py#L100), Stata verification;
[compare_gate.py](../Codes/harmonization/compare_gate.py#L139), reference reconstruction.

**Problem:** Export can replace the assembly recipe with an absolute path
to a Work dataset. Reuse has a separate Python reconstruction that rejects
append-based assemblies. A result can work locally but be difficult to
reproduce or reuse elsewhere. The user must know these hidden differences.

**Solution logic:** Define one delivery contract: declared inputs, accepted
recipes, decisions, checks, and outputs. Make export reproduce the accepted
workflow. Treat snapshot-based delivery as an explicit mode, with its input
included and portable paths. Use the same execution interface for generated
and human recipes. Retain independent result checks and parity tests where
Python and Stata both implement a construction; do not add another partial
interpreter for each workflow.

**Acceptance check:** A delivery runs in a clean location using only its
declared inputs. Corrections survive export. Reuse can consume that same
delivery contract without reverse-engineering the analyst's Work folder.

### D11. Release checks do not measure the whole user task

**Locations:** [release-integrity.yml](../.github/workflows/release-integrity.yml#L1);
[windows_check.py](../Codes/install/windows_check.py#L14), published-release checks;
[SECURITY.md](../SECURITY.md#L19) and [wba/README.md](../wba/README.md#L97), behavior descriptions.

**Problem:** The published-release path checks installation and command
dispatch but skips the domain suites behind `if not published`. Some
documentation contradicts actual scope, confirmation rules, and limits.
Neither a successful install nor a large unit-test count shows that an
analyst can finish, correct, resume, and reproduce a survey with little effort.

**Solution logic:** Test user journeys against the exact release with
synthetic surveys and fake model transports. Add licensed Stata integration
tests for recipe and export behavior. Inject failures at stage boundaries.
Generate simple documentation facts from the same capability definitions.
Report failures with their cause, preserved work, and recommended next action.
Measure user decisions, correction time, rerun cost, and delivery completeness.

**Acceptance check:** A release must pass new-survey, reuse, correction,
cancel/resume, denied-spending, and clean-folder delivery scenarios. Report
unrun gates explicitly; do not describe an installation smoke test as workflow validation.

## Concrete regression checks

These observations support the design recommendations. Preserve them as
tests while refactoring; architecture changes must not hide functional faults.

| Check | Observed behavior in isolated checks | Required behavior |
| --- | --- | --- |
| Merge identity | `place_joins` accepts a later `1:1` although retained unmatched rows can repeat the missing person key. | Measure the intermediate key after the keep rule. |
| Conversion identity | Swapping wages between fixed person IDs gives `agrees` in the profile comparator. | Summaries suggest candidates; record-level evidence establishes equivalence. |
| Rare categories | An all-missing draft passes at 99.95% when one of 2,000 reference rows is populated. | Check populated rows, missingness, and each category separately. |
| Readiness freshness | Two clean saved states cause no refresh. | Compare current input identities before reusing a result. |
| Resume identity | The result hash contains ordered values, not record IDs. | Compare values by stable record identity. |
| Safe reruns | A disabled assembly step requests removal of prior reports and data before reporting skip. | A skipped or failed stage preserves the accepted version. |
| Spending permission | Automatic prep steps select `run` without explicit opt-in; the remote launcher does not disable them. | Enforce run permission immediately before each paid request. |
| Conflicting rows | `leave_out_repeated` retains only key 2 from keys `[1, 1, 2]` with different values. | Preserve conflicts until an approved policy or human decision resolves them. |

The tests for merge planning, profile comparison, and conflicting rows called
the real functions. The others used extracted functions or statements with
synthetic dependencies. None was a complete survey run.

## Factoring plan

Use responsibility boundaries inside the existing application. These are
not proposed microservices, separate repositories, or a generic workflow framework.

| Component | Owns | Must not own |
| --- | --- | --- |
| Workflow coordinator | Goals, prerequisites, scheduling, recovery, next actions | Terminal prompts or file-format parsing |
| Artifact store | Versions, lineage, active pointers, atomic adoption, retention | Scientific decisions |
| Evidence access | Profiles, document citations, source identities, caches | Approval or model confidence policy |
| GLD rules | Variable definitions, supported operations, validation policy | Survey-specific decisions |
| Proposal provider | Candidate constructions from rules and evidence | Approval, unrestricted writes, or its own spending permission |
| Execution and checks | Run a recipe, measure outputs, return findings | User interaction or publication decisions |
| Decisions and policy | Accept, defer, exclude, revise, undo, spending authority | Reimplementing transformations |
| Interface adapters | CLI, remote, evaluation, and review presentation | Independent workflow rules |

Start with three explicit records: an input snapshot, a stage result, and
a decision. Each has an identity and schema version. Stage results name
their inputs, recipe, outputs, checks, and unresolved questions. Decisions
record the actor, scope, evidence, and any exception. A policy decision
and a human approval must remain distinguishable.

Existing schemas and JSON files can remain behind these interfaces during
migration. Expose public operations instead of making callers reconstruct
private filenames and state. Reuse existing stores and caches where they
fit; do not introduce a database merely to make the architecture look cleaner.

### One correction transaction

```text
Receive an edit, instruction, replacement file, or external recipe.
Recover known metadata and identify affected work.
Create a candidate; keep the accepted version unchanged.
Run free checks and compute the effect.
Ask only for unresolved meaning or additional authority.
Adopt under the review policy and record the reason.
Recompute affected dependents; review only meaningful changes.
Keep the previous version available for undo.
```

The system should infer paths, source files, storage types, and candidate
keys where possible. Uniqueness alone does not establish a meaningful ID.
Ask the analyst about survey meaning when evidence does not settle it.
Direct editing and agent-assisted editing must use the same transaction.
Unrestricted user code needs explicit execution permission, not an implicit
bypass through the correction feature.

### Review by exception

Separate three outcomes: the operation cannot run, a scientific decision
is needed, or an advisory note is enough. An unreadable input stops only
dependent work. An unresolved exclusion remains visible. A naming preference
does not interrupt the run. A waived finding stays recorded as an exception;
it must not become a passed check.

The owner must define which results qualify for automatic acceptance, which
need a person, and which exceptions permit final publication. Those are
explicit product policies, not consequences of model wording or UI defaults.

### Build on existing strengths

- [run_selection.py](../Codes/harmonization/run_selection.py#L31) already
	resolves missing variable prerequisites. Extend that idea across stages.
- [section_run.py](../Codes/harmonization/section_run.py#L5898) already
	preserves old attempts during reopening. Generalize that lifecycle to prep.
- [reviewed_labels.py](../Codes/varprofile/reviewed_labels.py#L445) supports
	human workbook edits with lineage checks. Reuse that correction pattern.
- [payload_builder.py](../Codes/harmonization/payload_builder.py#L867) and
	[response_provider.py](../Codes/docreview/response_provider.py#L564) cache
	data profiles and document answers. Share their identity rules.
- [export_verify.py](../Codes/harmonization/export_verify.py#L100) provides
	row-aware verification. Preserve independent execution checks.

## Delivery order

1. **Protect and test.** Add the regression and lifecycle tests. Correct
	 destructive reruns, weak equivalence checks, and permission gaps.
2. **Establish ownership.** Introduce the survey context and artifact
	 interfaces behind existing commands. Preserve old records through explicit
	 readers or migrations. Do not require users to repair them by hand.
3. **Simplify the experience.** Add goal-based coordination, the decision
	 queue, correction preview, and undo. Reuse the existing draft and replay logic.
4. **Complete delivery.** Make export and reuse consume the same accepted
	 recipes and input contract. Validate from a clean location.

Each step should reduce a measured user cost. Avoid a large rewrite whose
benefit depends on every module being replaced first.

## Success measures

- No accepted work is lost after cancellation, failure, or a skipped stage.
- Routine corrections require no internal JSON edits or command switching.
- Unchanged inputs and rules cause no repeated paid work or repeated decisions.
- A local correction reruns only dependent work; report any broader fallback.
- Measure review decisions, repeated prompts, correction time, and paid requests
	on representative surveys. Compare them before and after each change.
- Every requested output has a visible disposition. Missing and unsupported
	are not interchangeable.
- A delivered program runs from its declared inputs in a clean location.
- Remote, interactive, and evaluation modes obey the same limits and permissions.

## Evidence and limits

The observations come from the rc21 control paths named above, static
function measurements, and the isolated regression checks. Architecture
recommendations are design judgments; user-time savings have not been
measured. Existing grouping, caching, reopening, and dependency replay were
considered, not assumed absent.

This is not a line-by-line audit or a full workflow certification. No full
survey run, Stata execution, paid model call, remote watcher, or installation
test was performed. Evaluation, document maps, and benchmarks received a
lighter review. The proposed interfaces and workflows are not implemented.