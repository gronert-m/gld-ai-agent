# GLD AI Agent Workplan

To install the tools on a Windows laptop, open the
[Windows installation instructions](https://github.com/gronert-m/gld-ai-agent/blob/gld-stable/docs/windows-install.md).
Use GitHub's copy button on the PowerShell code box and paste the commands into
PowerShell. You do not need to retype them. The installer asks for any missing
personal settings.

The [source setup guide](docs/setup-guide.md) is for working directly from a
development checkout.

For a browser chat over local files, use `wba-chat "<folder>"` or
`wba "<folder>" --web`. It uses the same World Bank gateway and App/Desktop
settings as WBA. See [chat installation and platform support](docs/chatbot.md)
for Windows and macOS.

## The change log and the glossary

Every change that alters what the tools do gets a plain-language entry
in [CHANGELOG.md](CHANGELOG.md), written for a person, in the same
push. The words the tools use (dataset, link, merge set, waiver, run
log, ...) are defined once in [GLOSSARY.md](GLOSSARY.md) and mean the
same thing everywhere. When you change behavior, update the log; when
you need a new term, define it in the glossary first.

This repository documents the architecture for an AI-assisted harmonization workflow built around the World Bank's Global Labor Database (GLD). The GLD harmonizes labor force survey microdata from national statistics offices across dozens of developing countries into a common format, following a detailed manual and quality check system. The goal of this project is to encode that process into an AI system that can assist consultants — handling standard variables, flagging edge cases, running iterative quality checks, and drawing on the full history of prior harmonizations.

The system is organized around two layers: a standing context that encodes the GLD manual, harmonization template, and quality check logic (knowledge that applies to every survey), and a job context loaded fresh for each assignment (the country survey details, raw NSO documentation, and prior harmonization history). This document is a working draft, intended as a basis for collaboration between the development team and technical partners. Contributions, questions, and edits are welcome.

## Codes

- `Codes/readiness/run_harmonization_prep.py`: `harmonization-prep
  "<survey>"` does all the work on one survey before the harmonization. It
  has two stages. DOC PREP checks, files and maps the documents. DATA PREP
  checks the data files and converts them to Stata, builds the variable
  profile and adds labels, finds the keys and the joins, and assembles one
  dataset. One verdict closes the run: READY for harmonization, or NOT
  READY with the open items. Each billable step asks a typed yes first.
  The old command `harmonization-readiness` is now a part of
  `harmonization-prep`. It only prints a notice with the new command, and
  it runs nothing. See the [readiness README](Codes/readiness/README.md).
- In the agents of `harmonization-prep`, a calculation runs at once, with
  no typed yes and no time limit. One line shows every 40 seconds, and the
  agent can end a stalled calculation with `stop_calculation`. The tool
  copies the data one time to a temporary local folder outside OneDrive.
  A rename, a move, a copy, a waiver, a conversion and a Stata run keep
  their typed yes. To end a chat, press Enter in the empty chat box.
- `Codes/harmonization/harmonize.py`: `harmonization "<survey>"` runs the
  survey review, then automatically creates and checks the complete Stata
  do-file after the last variable. `harmonization "<survey>" --export-do`
  runs that finalization from saved approvals. Initial generation and
  Stata checks are free; failed checks may trigger billable code repair
  capped at 10 extra requests and 3 repair drafts, stopping after 3
  consecutive requests without progress. Only a complete verified file
  goes to Programs; drafts and reports stay in Work. Section-only runs
  do not finalize automatically. See the
  [export guide](Codes/harmonization/export-do.md).
- `harmonization "<survey>" --section JOB` first reviews missing age and
  labor-status prerequisites, reusing current approvals. `--tier 1` runs
  the shortened priority list with one shared find session and two fill
  sessions in the same run, followed by the same variable review cards.
  Section and tier runs keep their results for later runs and do not
  finalize a complete do-file automatically.
- `Codes/harmonization/harmonize_compare.py`: the command
  `harmonize-compare "<survey 1>" "<survey 2>"`. It compares the raw
  inputs with a completed year's do-file, then asks once before an agent
  assesses what can be reused. The session is billable. It uses at most 50
  model requests. It stops after 3 requests in a row with no progress, or
  after 3 refused requests in a row. The model gets the aggregate column
  profiles, the value labels of columns with at most 40 codes, the lines of
  the previous do-file and the document pages that the agent reads. The
  next harmonization run reuses supported constructions, sends known
  sources straight to Fill, and uses Find/Fill
  where sources are uncertain. Every result uses the ordinary review card;
  one approval accepts its mapping and calculated result. The command saves
  accepted findings in `Work/harmonization/reuse`, and a saved assessment
  resumes without another model call. When an input that the model saw
  changed, the saved assessment still loads with a flag, and a new
  assessment is a question. Add `--local` for the earlier free comparison.
  See the [reuse workflow](Codes/harmonization/reuse-workflow.md).
- `Codes/Summarized Data`: Stata and Python workflow for creating a
  harmonizer-facing raw metadata and category workbook from Stata-ready survey
  files. The workbook is descriptive and supports intake/mapping review; it
  does not make final harmonization decisions. harmonization-prep builds it
  in `Work/harmonization-prep/varprofile` after the yes to its profile
  question, and the agent's `variable_profile` tool gives the same numbers
  for one dataset on demand.
