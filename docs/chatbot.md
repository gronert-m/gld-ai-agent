# GLD browser chat

The browser interface and local file tools are separate from model access.
Both versions use `Codes/readiness/wb_auth.py` and `gld_settings.py`, the same
modules as WBA. No Foundry account, personal API key or second model credential
file is used. Model calls are charged to the configured Bank gateway.

## Windows installation

Use the ordinary [GLD Windows installer](windows-install.md) from `gld-stable`.
It installs `wba-chat` alongside the existing commands. For an existing install:

```powershell
gld update
gld repair
wba-chat "$HOME\Downloads"
```

The older launchers also work after updating, without repair:

```powershell
wba "$HOME\Downloads" --web
```

## macOS installation

Use IT-approved 64-bit Python 3.12 or 3.13 and Git. Clone the stable release,
then run its Mac chat installer. Substitute your approved Python executable
for `python3` if necessary; the Apple system Python may be too old.

```sh
git clone --single-branch --branch gld-stable https://github.com/gronert-m/gld-ai-agent.git gld-chat
cd gld-chat
python3 Codes/chatbot/install_mac.py
"$HOME/.local/bin/wba-chat" "$HOME/Downloads"
```

The installer verifies the release, copies it into a versioned directory
under `~/Library/Application Support/GLDChat`, and builds its own Python
environment. Existing IT packages remain available for Desktop sign-in;
the installer never fetches `itsai` from public PyPI. It creates
`~/.local/bin/wba-chat`; add that directory to PATH for the short command.
To upgrade, update the stable checkout and rerun the Mac installer. It keeps
the previous release and all chat data. The original standalone Agentic Bot
installation and its conversations are not modified or imported.

Chrome automation in the Mac app additionally needs IT-approved Node.js and
the pinned packages in the installed `Codes/chatbot/mac/browser-runtime`:
run `npm ci --ignore-scripts --no-audit --no-fund` there. This is optional;
chat, file search and document tools do not require it. Do not connect a
browser or third-party connector without authorization for the target data.

## Gateway settings

The settings are `~/.gld-readiness/config.json` (or `GLD_READINESS_CONFIG`).
Environment variables still override saved settings, exactly as in WBA:

| Setting | Purpose |
|---|---|
| `WB_TEAM_NAME` / `MAI_TEAM_NAME` | Assigned gateway team |
| `MAIFACTORY_BASE_URL` | Approved World Bank endpoint |
| `MAIFACTORY_MODEL` | Existing model deployment |
| `MAIFACTORY_API` | `responses` or `chat` |
| `WB_AUTH_METHOD` | `app` or `desktop` |
| `WB_CREDENTIALS_FILE` | Existing App credential file |
| `WB_AUTH_SCOPE` | App token scope |
| `WB_AUTH_ENV` | Desktop environment |

App access reads the same `AZURE_TENANT_ID`, `AZURE_CLIENT_ID` and
`AZURE_CLIENT_SECRET` sources as WBA. Desktop access uses IT-managed `itsai`
and may require the Bank network/VPN. Never paste secrets into chat or commit
them. `--sign-in app` or `--sign-in desktop` selects a method for that launch
without changing saved settings. Otherwise, the existing configured choice
is used. Mac also allows reconnecting through its Connection panel.

## Platform capabilities

| Capability | Mac default | Windows / `--portable` |
|---|---|---|
| Local browser chat and saved history | Yes | Yes |
| Existing App/Desktop gateway settings | Yes | Yes |
| Responses and Chat Completions protocols | Yes | Yes, through WBA |
| File and content search | Folder Chat tools, including Spotlight | WBA workspace search and document tools |
| File writes, moves, copies and commands | Existing Mac approval settings and sandbox | Existing WBA tools; typed approval remains required |
| GLD audit and data tools | Bundled audit tools | WBA packs (`gld`, `nesstar`, `calc`) |
| Progress and approvals | Existing task interface | Activity log and typed browser prompts |
| Model text streaming | Responses endpoint | Final text plus interim activity, not token streaming |
| Context compaction, diary, helper agents, artifact previews | Existing Mac tools | Not ported; uses WBA conversation handling |
| Browser automation and Microsoft 365 | Existing optional Mac integrations | Not ported |
| Stop | Existing Mac task cancellation | Cooperative: no new requests/tools; an in-flight request or command may finish |

The portable version is not full feature parity with the Mac app. It reuses
WBA rather than exposing Mac-only filesystem or sandbox code on Windows.
Use `--portable` on Mac to run the same WBA interface. `--pack` (repeatable)
and `--no-packs` select portable tool packs. A terminal command has the reach
of your OS account, not a security sandbox; review the exact command before
approving it. The file tools retain WBA's workspace checks and backups.

## Local data and recovery

The server binds only to `127.0.0.1`, normally port 8766. If occupied, it
chooses a free port without stopping the other program. The portable browser
link includes a random per-launch access token in its fragment; it is removed
from the address bar on opening. Do not share that link. Cross-origin API
requests are refused and Markdown is sanitized. This is not a remote/public
web server.

State is beside the GLD settings under `chatbot/mac` or `chatbot/portable`;
`--state-dir` can override it. Portable transcripts and engine checkpoints
are stored in a SQLite database per workspace. Mac retains its existing
chat/task/artifact stores. The files are local, **not encrypted by this app**;
use your OS account protections and disk encryption. File excerpts and tool
outputs needed for a question still go to the configured gateway.

Refreshing the portable browser restores the active task. Restarting the
server keeps transcripts but marks unfinished tasks interrupted. It never
replays an approval or an uncertain write. Inspect changed files before
continuing. Stop does not undo completed work. A gateway/model change requires
a new portable chat so old provider state is not sent to a different route.

## Development and verification

From `harmonization-2`, install `Codes/install/requirements.lock` into a Python
3.12/3.13 virtual environment, then run:

```sh
python Codes/chatbot/launch.py "/path/to/workspace"
python Codes/chatbot/check.py
# macOS only:
python Codes/chatbot/check_mac.py
python -m pytest Codes/chatbot/tests
```

Checks use synthetic workspaces and simulated gateways, with no paid calls.
They cover origin/authentication checks, actual WBA file-write approvals,
single-use prompts, denial/cancellation, history and interrupted-task
recovery, shared gateway settings, both API transports, and packaged assets.
The listener test starts a real local server, checks an occupied port, and
verifies authentication and origin checks. The Mac tokenizer is bundled and
hash-checked so token counting does not fetch a public vocabulary at runtime.
The release installer runs the offline chat checks too. Live Bank model
availability and IT Desktop sign-in must be verified in the user's network.

The Mac upstream commit and original runtime hashes are recorded in
`Codes/chatbot/mac/provenance.json`. Local credentials, transcripts, indexes,
attachments and uncommitted upstream edits are not distributed.
