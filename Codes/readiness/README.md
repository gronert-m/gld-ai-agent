# Harmonization readiness: one command, then a chat

First time on a machine? Follow [SETUP.md](SETUP.md): it walks every step
from download to first run, with the fixes for every error seen in real
setups (Windows commands, the team name, finding Stata, the new-window rule).

The whole pipeline is one command. Give it the survey container folder, the
one holding the `*_M` and `*_A_GLD` pair:

```bash
export WB_TEAM_NAME=your-team-name        # once per shell; setx on Windows
./harmonization-readiness /path/to/GEO_2024_LFS
```

(Windows: `harmonization-readiness.bat C:\path\to\GEO_2024_LFS`.)

Every step runs by default, so that one line is the whole command. It runs
data-check, offers the conversion behind a typed yes, runs doc-review when a
model backend is available, writes everything to
`<*_A_GLD>/Work/harmonization-readiness/`, and then opens the chat over the
results. Three switches turn a step off: `--no-convert`, `--no-docs-live`
(the step that costs money), and `--no-chat`. For doc-review, on a bank
machine (WB_TEAM_NAME set) the classifier runs through the maifactory gateway
with the bank token, and off the bank network it falls back to the Anthropic
API when ANTHROPIC_API_KEY is set. The company
provider speaks the OpenAI Responses API, the same API the bank's own sample
code calls; `MAIFACTORY_API=chat` switches to chat-completions if ever needed.

## The chat

The chat can also be run on its own against existing reports:

```bash
python3 readiness_chat.py --data <survey>/Work/ai_run/metadata --docs <docreview out>
```

When started through the one command it also carries survey tools, all
confined to the survey folder and size-capped:

- **look**: `list_files`, `profile_dataset`, `compare_datasets` (data-check's
  own six-criteria engine), `tabulate_column`, `preview_rows` (raw values,
  capped), `read_document`, `search_document`
- **review loop**: `rerun_check` re-runs data-check; `diff_reports` shows what
  a rerun cleared or added; `read_proposals` recalls earlier sessions
- **record**: `log_proposal` appends to `chat_proposals.md`; `waive` records a
  human dismissal (asks the person at the keyboard to type yes, and voids
  itself if the file changes); `assess_readiness` writes the one verdict,
  `readiness_assessment.json`: ready, needs_human, or not_ready
- **act**: `rename_file` and `move_file` change real files inside the survey.
  Each one prints exactly what will happen and waits for a typed yes; nothing
  is ever overwritten or deleted, the provenance ReadMe can never be touched,
  and every change lands in `chat_changes.json`

Ask things like:

```
you> open Data/Stata/income.dta and check the wage column
you> compare income.dta against Data/Original/income.sav
you> read the first pages of Doc/questionnaire.pdf
you> log a proposal to reconvert income from the .sav
```

Then ask it things:

```
you> what are the problems?
you> why did income disagree?
you> which documents are waiting on a person?
you> is this survey ready to harmonize?
```

## What it can and cannot do

It reads and explains. It has two tools: one that summarises every finding
across both checks, and one that reads a single report file in full. It cannot
read anything outside the report folders, and it cannot convert, waive, file,
or change anything. When you ask for an action, it describes the action and
tells you a person must run it. Write access comes later, one verb at a time,
each behind a confirmation.

## How it signs in

The default provider is the bank gateway (maifactory). The token is minted at
runtime by the bank's own `itsai` package, which runs your normal sign-in. No
key is typed, stored, or logged. The gateway speaks the OpenAI protocol, so
the client is the `openai` SDK.

| Variable | Required | Default | Meaning |
|---|---|---|---|
| `WB_TEAM_NAME` | yes | - | the team the gateway bills to |
| `WB_AUTH_ENV` | no | `DEV_DESKTOP` | the DesktopToken environment |
| `MAIFACTORY_BASE_URL` | no | the DEV gateway | switch to PROD without an edit |
| `MAIFACTORY_MODEL` | no | `gpt-5.6-sol` | confirm with the platform team that the gateway serves this name |

Off the bank network, `--provider anthropic` uses a personal Anthropic key
(`ANTHROPIC_API_KEY`, or an `ant auth login` profile) with `claude-opus-4-8`.
That path sends report content to Anthropic outside the bank network; confirm
that is allowed under bank data policy before using it.

Answering a question sends the text of the readiness reports, up to 40,000
characters per file, to whichever provider is selected. The chat says so in
its banner.

Tokens are short-lived. If a long session starts returning 401, restart the
chat; it signs in again.

## Dependencies

```bash
pip install -r requirements.txt
# itsai comes from the bank's internal index, on bank machines only
# anthropic only for --provider anthropic, off the bank network
```

## Tests

```bash
python3 -m pytest tests/ -q
```

The tests touch no network and call no model. They exercise the tool layer and
both provider loops with fake clients, which is what proves the message
assembly each protocol requires. The live gateway needs a bank machine and a
sign-in, so the first live run is a manual step.
