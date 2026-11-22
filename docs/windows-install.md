# Install GLD on Windows

This installer is for the internal team. It installs the local GLD suite and
exposes its Python code to the person who installs it. Clients who must not
receive the orchestration code need the separate cloud runner.

## Current installation package

Version `0.1.0-rc8` is the current installation candidate for the internal team.
Dense questionnaires can be mapped once into question blocks. Each find reads
its relevant blocks and can still open whole pages. Light documents stay whole
and need no paid map. A failed block map falls back to page reading. The screen
shows the reading mode and any yellow flags; these flags do not stop a run.
It retains rc7's prerequisites and tier 1 run, rc6's codebook matching, rc5's
shared arithmetic, rc3's runtime resource checks, and rc2's do-file export and
Stata test run. Updating the software starts no paid model call. Existing page
maps remain usable; creating a question map uses the usual billable yes.
The commands below download the prepared package from `gld-stable`. The
installer code is now maintained together with the pipeline on
`harmonization-2`; `installer` was the first package's development branch.
Neither is the installation source. A development checkout without
`release.json` is deliberately refused.

The package is for a first test on a managed Windows laptop. Automated Windows
checks cannot establish whether the Bank's application-control policy allows
the environment, or whether a person's Stata and gateway access work.

## Install with two commands

Use PowerShell on a prepared laptop with IT-approved **64-bit Python 3.12 or
3.13**, Git on PATH, Stata, and access to the private repository. Authenticate
with your own GitHub account before cloning.

```powershell
git -c core.autocrlf=false clone --depth 1 --branch gld-stable https://github.com/gronert-m/gld-ai-agent.git "$env:LOCALAPPDATA\GLD\source"
python "$env:LOCALAPPDATA\GLD\source\install.py"
```

If the earlier installation stopped at the release-file check, the source
folder already exists. Update that download and rerun setup instead of cloning
again:

```powershell
git -c core.autocrlf=false -C "$env:LOCALAPPDATA\GLD\source" pull --ff-only origin gld-stable
python "$env:LOCALAPPDATA\GLD\source\install.py"
```

If the Git command reports an error, stop before the second command; keep any
local edits. A successful existing installation can use `gld update` instead.

If your approved Python is not on PATH, replace `python` on the second line
with its full executable path, for example
`& 'C:\WBG\Python313\python.exe'`. Do not install a second Python just for GLD.

The installer asks only for missing settings: the gateway team, Stata path,
and Desktop or App sign-in. It finds Stata in the standard installation
folders. App sign-in uses your existing credentials file or environment;
the installer never asks for an Azure secret. Existing settings in
`~/.gld-readiness/config.json` remain in use.

Desktop sign-in needs the bank's private `itsai` library in that same approved
Python. The GLD environment inherits access to it and records its installed
distribution version where available. GLD installs local copies of all pinned
public dependencies. It never fetches `itsai` from public pip. The public lock
includes App sign-in, Office COM conversion support, and Nesstar conversion.
Office itself and a Stata license must already be supplied by IT.

Installation performs no model call. A successful local check does not prove
that your account can access the bank gateway. Your first survey command
checks sign-in and retains the pipeline's normal billable confirmation.

If rc2 installed but document review stopped because `PROMPT_VERSIONS.md` was
missing, run `gld update`, then rerun `harmonization-prep` for the survey.
The [dependency audit](installer-dependencies.md) explains what is bundled and
which applications and credentials the laptop must supply.

To gain shared arithmetic from an earlier installation, run `gld update`.
Then reopen the survey with `harmonization` and accept affected sections'
payload rebuild prompts when they appear. They list saved decisions that
will not be reused; their files remain on disk. Use the variable card's
agent conversation to request the formula. A saved or approved result is not
silently replaced with a newly calculated result.

## Use the commands

```powershell
harmonization-prep "C:\Surveys\GEO_2024_LFS"
harmonization "C:\Surveys\GEO_2024_LFS"
```

`harmonization-prep` runs two stages, one after the other: doc prep, then data
prep. `harmonization-readiness` is now a part of `harmonization-prep`. The
installer keeps its name as a command, but the command only prints a notice.
The notice gives the `harmonization-prep` command with the same arguments.

Choose a section or the priority batch when you do not need the whole run:

```powershell
harmonization "C:\Surveys\GEO_2024_LFS" --section JOB
harmonization "C:\Surveys\GEO_2024_LFS" --tier 1
```

`--section JOB` first harmonizes missing `age`, `minlaborage`, `lstatus` and `icls_v`;
`icls_v` records the labor standard alongside `lstatus`. Other sections
likewise add only their required variables. Existing current
approvals are reused. Every new result still gets a review card, and skipping
a prerequisite leaves dependent cards waiting.

`--tier 1` uses one agent for 16 priorities plus seven supporting fields. It
has one shared find session and then two fill sessions, one after the other
in the same run, with no stop between them. The first fill ends with
`lstatus` and `icls_v`. The second fill is a new session for the variables
that need `lstatus`, and it uses the drafts of the first fill. The find can
make up to 200 requests and each fill up to 20, at most 240 across the three
sessions; a session can make several requests. All cards come at the end and
are reviewed in dependency order, with dependent results calculated only
after their parents are approved.
It reuses current approvals and a saved shared find. Use either selection
flag, and keep that flag when resuming. The [setup guide](setup-guide.md#run-harmonization)
lists the variables and supporting fields.

`harmonize-compare`, `survey-board` and `wba` are also installed. Their arguments
and approval questions are unchanged. Each managed launch prints its release
number. No virtual environment activation, administrator account, PowerShell
profile, scheduled task or watcher is needed. The `.bat` launchers live in the
existing user WindowsApps PATH folder. If that folder is missing from PATH,
setup names the problem rather than changing system policy.

## Maintain the installation

| Command | What it does |
| --- | --- |
| `gld --version` | Prints the release and the development source commit. |
| `gld doctor` | Checks files, package versions, imports, command help, schemas and local settings. No paid call. |
| `gld configure` | Lets you change personal settings. Environment values still take precedence. |
| `gld update` | Downloads the published release, displays its notes, builds a separate environment and activates it only after checks pass. |
| `gld rollback` | Checks and restores the previous release and environment. |
| `gld uninstall` | Removes managed launchers and restores earlier launchers where they have not been edited. Keeps settings, survey work and development drafts. |

GLD does not update automatically. Updates, rollback and uninstall refuse to
start while a managed GLD command is active. Separate survey commands can run
concurrently. A failed staging step leaves the current release selected. A
partially downloaded release is never selected. Windows cannot delete an
interpreter while it runs, so uninstall prints one optional PowerShell cleanup
command for the remaining release folders after the command exits.

Application-control policy can still block the approved Python, its virtual
environment, or a dependency DLL. Only an actual test on the managed Windows
laptop can establish compatibility with that policy. A standard Windows CI
runner is not a substitute for that test.

## Where files live

| Location | Content |
| --- | --- |
| `%LOCALAPPDATA%\GLD\releases\<release>\code` | A curated release checkout with runtime code, prompts, schemas, templates and required reference files. |
| `%LOCALAPPDATA%\GLD\releases\<release>\env` | Its pinned Python dependencies. |
| `%LOCALAPPDATA%\GLD\current.json` | Active and previous release selection. |
| `%LOCALAPPDATA%\GLD\logs\install.jsonl` | Version and lifecycle events; no subprocess output, token or secret. |
| `%LOCALAPPDATA%\GLD\logs\error-YYYYMMDD-HHMMSS.txt` | One error file for each command that stopped with an error: the release version, the command and the traceback (code lines, file names and the error message). The screen shows its path. |
| `%LOCALAPPDATA%\GLD\development` | Created on first use of a code or knowledge change tool, based on `harmonization-2`. |
| `~/.gld-readiness` | Personal settings, credentials file, and the existing per-user ledgers. |
| The survey's `Work` folder | Existing pipeline outputs, exactly as before. |

The development checkout is separate from installed releases. Editing tools
can propose changes to `harmonization-2` using their existing consent rules.
A merged code change does not change the installed release; it must be included
in a later published release. Creating the development checkout downloads the
development repository and its history. Routine installation uses only the
curated release history.

Starting with `0.1.0-rc2`, a completed whole-survey review creates and tests the do-file;
`harmonization "<survey>" --export-do` does the same from saved approvals.
Failed checks may start billable repair, bounded separately at 10 requests,
3 repair drafts and 3 consecutive requests without progress. Complete
verified files go to Programs; drafts and reports stay under
`Work/harmonization/full-test-run`. Section and Tier 1 runs do not finalize
automatically. Version `0.1.0-rc1` contains neither automatic finalization
nor `--export-do`. See the
[export guide](../Codes/harmonization/export-do.md).

## Maintainer release checks

1. Use a clean, committed checkout with the pinned knowledge commits available
   locally. The first candidate comes from `installer`, based on
   `harmonization-2`; publishing it does not merge either development branch.
   Later releases should use the reviewed development commit selected for that
   release.
2. Run `python -m unittest discover -s Codes/install/tests -v` and the relevant
   pipeline regression tests. Run the **Windows installer checks** workflow
   on both Python 3.12 and 3.13. It installs in an isolated test location and
   makes no gateway calls.
3. Export the release with
   `python Codes/install/release.py --version 0.1.0-rc8 --output C:\Temp\gld-release --note "Read dense questionnaires by question, with whole pages available"`.
   The output directory must not exist. The export comes from the committed
   tree, not local working changes. It excludes survey folders, mailbox
   results, test fixtures, logs and secrets. Runtime Markdown and the GLD
   skills, including their companion references and scripts, are included.
4. Publish a release candidate for the first managed-laptop test only after the
   automated Windows checks pass. Test that package on a managed Windows laptop
   before calling it production-ready.
   Confirm the six commands, Stata discovery, Desktop/App settings, copy-safe
   Ctrl+C behavior, a failed update, rollback and existing-launcher restoration.
   A real survey run is a separate, normally approved billable test.
5. Publish the tested tree to a **separate release history** on `gld-stable`
   and give that same commit an immutable tag, such as `gld-v0.1.0-rc8`. For the first
   release, use a new Git repository initialized from the export; do not branch
   from the development history. Later releases descend from the previous
   release commit. Never rewrite a tag or reuse a version number. Push is a
   maintainer action; neither the exporter nor the installer publishes.

Every packaged file, including this guide, has a checksum in `release.json`.
Make edits on the development branch, then export a new version. Do not edit
files directly on `gld-stable` or refresh checksums under an existing version.
The **Published release checks** workflow verifies the actual package and
installs it on Windows with Python 3.12 and 3.13. Wait for both jobs to pass on
the release pull request before merging it, and verify a fresh clone after
publication. This workflow is included in the curated release tree.

The package is a managed checkout, not a refactor of every Python import or a
frozen executable. The catalog's pinned guidance pages are bundled as exact
bytes so a shallow release can read them without fetching old development
commits. Editing and rebuilding the knowledge base uses the separate full
development checkout.

`requirements.in` records the chosen top-level packages. `requirements.lock`
pins the entire resolved public dependency set. Resolve and test the lock on
the supported Windows Python versions for every dependency update. The lock
does not pin the IT-owned `itsai` installation or a person's Stata version.

Exit codes: `0` success; `1` a failed installation, release check or management
operation; `2` software installed but personal setup is incomplete; `130`
setup interrupted. Survey commands retain their original exit codes.
