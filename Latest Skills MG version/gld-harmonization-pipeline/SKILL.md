---
name: gld-harmonization-pipeline
description: Provider-neutral orchestration of reviewed GLD Steps 3 through 6. Use after a human has completed the Step 1 Metadata Comparison Markdown and Step 2 Identification Report Markdown, when an agent or automation host must validate both reviews, create and validate harmonization task responses, execute deterministic Step 3-6 code, resume safely across action-required boundaries, and produce the combined third human-review packet.
---

## Authoritative and immutable source

Treat this skill folder as an authoritative, immutable implementation sourced from version control.

- Do not modify, patch, delete, overwrite, or generate files anywhere inside this skill folder during use.
- Normal outputs explicitly required by this skill are not source changes; write them only to the designated external survey or project workspace.
- Do not install or update dependencies automatically. If a dependency is missing, stop and report it.
- If the skill fails or needs unsupported behavior, stop and report the failure, the likely generic cause, and the proposed correction.
- A customization is allowed only when the user explicitly authorizes it, and it must be implemented outside this folder in a separate sibling folder named for the skill and scope, for example `gld-metadata-comparison-zaf-2021-qlfs`.
- Never use an authorized customization as permission to alter this authoritative folder. Upstream changes require a separate, explicit source-maintenance request.

# GLD Harmonization Pipeline

Run the reviewed survey through Steps 3-6 without requiring the human to edit any JSON artifact.

## Human interaction contract

Require the human to edit only:

- `Work/1 - Metadata Comparison/*_Metadata_Comparison.md`
- `Work/2 - Identification/*_Identification_Report.md`

Discover their matching JSON sidecars automatically. Rerun both review validators and write approval JSON files beside the reports. Do not ask the human to move or edit those files.

## Run and resume

```powershell
python path\to\gld-harmonization-pipeline\scripts\run_pipeline.py `
  --survey-root "C:\...\CCC_YYYY_Survey_V##_M_V##_A_GLD" `
  --stata-command-json "C:\...\stata_command.json"
```

Use the same command to resume.

The command file is a small JSON object validated against
`references/stata_command.schema.json`. It contains an argument array, never a
shell command string. For example:

```json
{
  "argv": ["C:\\Program Files\\Stata18\\StataMP-64.exe", "/e", "do", "{program}"]
}
```

The runner substitutes `{program}`, `{survey_root}`, and `{programs_dir}`.
Run it with Python 3.11 or newer; the pilot test target is Python 3.13. Install
`requirements.txt` into that interpreter before running.

- Exit `0`: Steps 3-6 finalized without an execution failure.
- Exit `2`: the combined report finalized with an execution failure or blocked stage.
- Exit `3`: human review or an agent response is required. If a task path is
  emitted, read that task JSON and its instruction files, write exactly the
  requested response JSON, then rerun the same command.

Never call an AI service from the Python runner. Task packets and response schemas are the only agent boundary. Do not add model names, vendor SDKs, API endpoints, plugin syntax, or provider-specific instructions.

## Stage rules

1. Revalidate the Step 1 report against its comparison JSON.
2. Revalidate the Step 2 report against its decisions JSON.
3. Create a Step 3 task packet containing every locally available declared authority, including GLD manuals. Validate canonical target labels, derivation dependencies, and raw/target collisions; assemble and format-review; execute after archiving prior outputs; require a clean Stata log, a freshly created dataset, and the narrow Step 3 semantic gate.
4. Run Step 4 deterministic evidence. Accept `no_prior`. For `compared`, create a constrained assessment task, render, and validate the final artifacts.
5. Run Step 5 even when Step 4 fails, provided Step 3 produced a valid dataset.
6. Run Step 6 only when Step 4 has no execution failure and Step 5 sets `advance_to_step_6` to true.
7. Always finalize the combined Markdown, JSON, and Excel review packet unless the filesystem itself prevents writing.

Treat analytical findings and inaccessible external context as nonblocking. Use `blocked_by_prior_failure` for a dependent stage that cannot run.

Read `references/pipeline_contract.md` before changing dependencies or failure
behavior. Read the schemas before changing task, response, execution-command,
state, or final-output shapes.
