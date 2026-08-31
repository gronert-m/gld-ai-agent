# Readiness chat: talk to the reports after the checks run

This is a terminal chatbox over one survey's readiness output. Run the checks
first (data-check, doc-review), then point the chat at what they wrote:

```bash
export WB_TEAM_NAME=your-team-name    # once per shell
python3 readiness_chat.py --data <survey>/Work/ai_run/metadata --docs <docreview out>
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
pip install openai        # the gateway speaks this protocol
pip install anthropic     # only for --provider anthropic
# itsai comes from the bank's internal index, on bank machines only
```

## Tests

```bash
python3 -m pytest tests/ -q
```

The tests touch no network and call no model. They exercise the tool layer and
both provider loops with fake clients, which is what proves the message
assembly each protocol requires. The live gateway needs a bank machine and a
sign-in, so the first live run is a manual step.
