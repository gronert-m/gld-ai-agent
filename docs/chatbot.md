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
| File writes, whole-tree moves/copies, reversible deletion | Mac approval settings plus recovery journal | WBA tools plus recovery journal; typed approval |
| General shell, network Python, packages and app launch | Separate opt-in host mode, ask/auto/read-only | Separate opt-in host mode, typed approval |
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

## Execution and analysis packages

The installer now includes statsmodels, SciPy, scikit-learn, Matplotlib and
DuckDB, with pinned dependencies. The installation checks fit regressions,
make predictions, render and decode a PNG, and execute SQL on synthetic data.
Mac sandbox Python can use these packages without network access. Native
libraries can inspect their own clean worker process, not the parent server;
network, subprocess and protected-file probes remain enforced. scikit-learn
runs serially in the sandbox; use host mode for subprocess-based parallelism.

To install another package, run general shell commands, use Python networking,
or launch an application, enable **Host execution (unsandboxed)**. On Mac this
is under Workspace settings; the portable interface has a checkbox above chat.
It starts off and requires explicit selection for the page. It never activates
as a fallback when sandbox execution fails. On Mac, the selected
ask/automatic/read-only mode applies to host tools too. Portable host tools
always request an exact approval. The legacy WBA terminal command remains
available in the CLI; browser chat routes shell work through host mode instead.

Host mode exposes `run_host_python`, `run_shell`, `install_python_packages`,
`launch_application` and `runtime_info`. Python uses a persistent, app-owned
analysis environment. Extra packages are installed there, not into the GLD
installer environment or system Python. Package installs accept package
names/version specifiers, not arbitrary pip options, URLs or requirements
files. They use the public PyPI index; corporate firewall/proxy policy still
applies. These installs execute package code. Use only packages you trust.

**Host mode has the reach of your OS account, not the selected folder list.**
Commands can modify other files, read credential files, access the network and
launch apps. Inherited gateway secret variables are filtered, but this is not
a security boundary against host code. OS permissions and corporate controls
still apply. There is no application time limit unless the tool caller supplies
a timeout. Full output stays in local logs; only excerpts go into model context.
Stop terminates the command process group/tree where possible, but detached
processes and GUI apps may outlive it. A launch acknowledgement is not proof
that an application finished its work. Failed/interrupted actions are not
automatically replayed. There is no automatic rollback of shell/network/app
effects or package installations.

## File recovery

Both interfaces provide these structured tools:

| Tool | Behavior |
|---|---|
| `write_text_path` / `make_directory` | Text writes and directory creation with rollback IDs |
| `move_path` / `copy_path` | Files or entire directory trees; exact new destination, no merging or overwriting |
| `trash_path` | Reversible removal into app-managed recovery storage, not permanent deletion or the OS Trash |
| `checkpoint_paths` | Verified snapshots before other file tools, Office edits or commands change selected paths |
| `list_file_operations` | Operation IDs, paths, status and time, with pagination |
| `rollback_file_operation` | Restore one operation/checkpoint; the rollback itself also has a recovery ID |

Use the new path tools for reversible moves and copies. Existing document
writers retain their own backup behavior; take a checkpoint before using them
when you need the new journal's rollback. Checkpoints can include currently
absent paths, so later-created files can be removed again. To undo several
operations, undo newest first and stop on any conflict.

The journal streams file hashes and recovery copies with no file-size cap.
Backup space is required, potentially as large as the original tree. Empty
directories are preserved. New destinations require an existing parent.
Symlinks, hard-linked files, junctions, special files and protected paths are
rejected, not silently skipped. Mac folder permissions still apply; ordinary
`.DS_Store` metadata is retained during tree transfers. The tools do not merge
into existing directories. Copies preserve ordinary file modes and timestamps.
Mac recovery verifies ACLs, extended attributes and resource forks. Windows
uses native copying and verifies owner/group/DACL and alternate file streams;
directories with alternate streams are rejected. Unsupported metadata or a
failed verification stops the operation rather than discarding that data.
This is not a full system backup, nor a guarantee of power-loss recovery on
every filesystem; native Windows checks must pass before a stable release.

Before a change, the app saves a durable record and verifies its recovery
copies. It refuses normal rollback if a recorded path changed afterward.
Restoring a checkpoint intentionally replaces later edits, so its approval
identifies that fact; current contents are backed up too. An interrupted
operation appears as `needs_review` or `prepared`. Nothing replays on restart.
Review its paths before explicitly restoring it. `preparing` records have
not changed user paths and are not eligible for restore.

Journal recovery copies are retained until you manage their storage; there is
no automatic expiry or purge. Most retained data is inside `file-journal` in
app state. Cross-drive removal may additionally retain files in a hidden
`.gld-recovery-*` directory at the approved workspace root on that volume,
outside moved subfolders; its location is recorded locally.
Do not delete recovery storage while relying on rollback. This journal covers
only recorded local paths. It cannot undo uploads, emails, network calls,
application state, package installation or uncheckpointed shell changes.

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
python Codes/chatbot/check_files.py
python Codes/chatbot/check_analysis.py
# macOS only:
python Codes/chatbot/check_mac.py
python Codes/chatbot/check_sandbox.py
python Codes/chatbot/check_analysis.py --sandbox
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
