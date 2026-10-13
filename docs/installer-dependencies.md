# Installer dependency audit: 0.1.0-rc3

The rc2 package omitted two runtime dependencies: the document classifier's
`Codes/docreview/PROMPT_VERSIONS.md` and the `skills/` tree read by `wba`.
The first stopped document classification before a model call. The second
made the skill tool report that no procedures were available.

Both omissions came from the export rules in `Codes/install/release.py`.
They were not caused by `.gitignore`. That existing file excludes caches,
logs and credentials; neither missing resource matches its rules. The
installer work has not changed it. Export reads committed Git files and
applies its own selection rules.

## What was checked

The audit compared tracked files with the release selection, inspected
runtime file readers and Python imports, and exercised resource loaders
without a gateway or survey. It covered the six installed commands and
their readiness, document review, data, assembly, harmonization and tool
modules. The Python import inventory covered 196 application files at the
audited source revision; companion skill scripts are reference helpers.

| Area | Resources and result |
| --- | --- |
| Document review | Prompt text and all 11 contracts were present. The prompt-version ledger was missing. Live configuration and prompt rendering are now checked locally. |
| WBA knowledge | All 53 skill pages and their 57 companion files were excluded. The complete tracked skill tree is now included. The classifier schema README is also retained for the contract reader. |
| Readiness and assembly | Folder rules, data/schema readers, assembly vocabulary and prompt, and related schemas were inspected. No further required file omission was found. |
| Harmonization | Contract/output schemas, pinned guidance pages, prompts, currency reference, thesaurus and canonical Stata template were present. The template is now loaded and checked against the catalog, rather than checked only for existence. |
| Industry and occupation | Both code lists and all three crosswalk tables were present. Their production loaders and crosswalk checksum checks succeeded. |
| Python libraries | Required direct imports and dynamic data readers were accounted for in `requirements.lock`. No additional required public library was found missing. Setup checks pinned versions and transitive requirements inside the installed environment. |
| Commands | Legacy shell/batch launchers are omitted because installation generates the six managed Windows launchers pointing directly to the packaged Python entry points. |
| Knowledge/code edits | Development tests and fixtures are not installation dependencies. Managed editing tools create a separate full development checkout before using them. |

Runtime Markdown under `Codes/` and `wba/` is now included, so a resource is
not dropped merely because it uses the same extension as documentation.
Skills retain their tracked assets, references and scripts. Tests, survey
data, mailbox results, credentials and local output remain outside the
package. Planning documents at the top of `Environment Prepping/` are not
required by execution and remain excluded.

## Checks that now guard installation

The installed probe uses production readers against the installed tree.
Document review is configured in live mode so it checks the prompt ledger;
only configuration loading and prompt rendering run, with no transport or
model request. Skill pages, classification tables and the canonical template
are read from that same tree. Missing and mismatched resources have regression
tests, including refusal before an installation is activated.

The Windows workflows install the curated package on Python 3.12 and 3.13,
check it, invoke all six commands, and uninstall. The published-package
workflow verifies the actual checkout, rather than rebuilding a new manifest
that could hide an omitted or changed file. The manifest checks the bytes of
every packaged file; resource checks additionally test what the code needs.

## What the laptop still supplies

The package does not install licensed Stata, Microsoft Office, Git, or an
approved base Python. Desktop authentication needs the Bank's private
`itsai` library in that Python; App authentication uses the person's existing
Bank credentials and network access. Office is needed for conversion routes
that use Office automation. Optional alternative converters require their
own applications. Survey datasets, questionnaires and approved assembly
outputs come from the user's survey folder.

Bundling a skill also does not supply every optional external asset mentioned
in its instructions. For example, the issue-log skill refers to a personal
`Harmonization_Notes_Template.xlsx` outside this repository. That optional
procedure still needs an available template; it is not part of the six
commands' installation or runtime startup checks.

The audit found no other required bundled dependency omitted in these
reviewed paths. This does not certify the Bank's application-control policy,
gateway access, optional external tools or every survey-specific run. No
paid model calls or user survey changes were used for the audit.
