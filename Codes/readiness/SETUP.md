# Setting up harmonization-prep

For the full setup, follow [docs/setup-guide.md](../../docs/setup-guide.md).
This file is the older, shorter guide. Where the two differ, follow the
setup guide.

This guide takes a fresh Windows work machine from nothing to a working run.
Follow the steps in order. Each step says how to check it worked. The
troubleshooting table at the end covers every error seen in real setups.

## Step 1 - Get the code

With Git installed:

```
git clone https://github.com/gronert-m/gld-ai-agent
cd gld-ai-agent
git checkout harmonization-2
```

Without Git (bank machines often lack it):

1. Open `https://github.com/gronert-m/gld-ai-agent` in a browser.
2. Click the branch dropdown (it says `main`) and pick **harmonization-2**.
3. Click the green **Code** button, then **Download ZIP**.
4. Unzip to a permanent folder, for example `C:\Users\<you>\gld-ai-agent`.
   Keep it out of Downloads. To update later, download a fresh zip.

## Step 2 - Open a terminal in that folder

1. Open the `gld-ai-agent` folder in File Explorer.
2. Click once in the **address bar** at the top.
3. Type `powershell` over the path and press Enter.

A PowerShell window opens already standing in the folder. Check it:

```
dir
```

You should see `Codes` in the list.

## Step 3 - Check Python

```
python --version
```

Python 3.9 or later works. If `python` is not recognized, try
`py --version` and use `py` wherever this guide says `python`. If neither
works, install Python from the bank's software center.

Note: on Windows the command is `python`, never `python3`.

## Step 4 - Packages install themselves

The pipeline checks its own packages on every run and installs anything
missing (you will see `=== first-run setup === installing: ...` once).
Nothing to do here.

To install by hand instead:

```
pip install -r Codes\readiness\requirements.txt
```

Two notes:

- A warning like `... .exe is installed in '...' which is not on PATH` is
  harmless. The pipeline imports the libraries; it never runs those .exe files.
- `itsai` cannot be pip-installed. It comes from the bank's internal index and
  is usually already present on bank machines. If `import itsai` fails, ask
  your platform team.

### One optional extra: Nesstar surveys

If a survey arrives as a single `.Nesstar` container instead of ordinary data
files, the chat can convert it, but one more package is needed. Pin the
version:

```
pip install "nesstar-converter>=1.0.7,<2"
```

Install it only when you meet such a survey. Without it the conversion tool
says what is missing and the rest of the pipeline is unaffected.

A conversion writes its own record: a script in the raw folder's `Programs\`
that runs it again, `nesstar_conversion.md` beside the other reports, and an
entry in `manual_conversions.json` that data-check reads and re-checks. To
check the files later without converting anything, run that script with
`--verify-only`.

## Step 5 - The one-time setup interview (replaces steps 5 and 6)

```
python Codes\readiness\run_harmonization_prep.py --configure
```

It asks six questions and writes the answers to
`C:\Users\<you>\.gld-readiness\config.json`:

1. your team name;
2. where Stata lives (it searches `C:\Program Files` for you);
3. the gateway model;
4. the gateway sign-in, `app` or `desktop` (`WB_AUTH_METHOD`). This is the
   default answer of the sign-in question that every run asks (step 5c);
5. App only: the `.env` file that holds your application credential
   (`WB_CREDENTIALS_FILE`). Press Enter to keep the default file,
   `C:\Users\<you>\.gld-readiness\credentials.env`;
6. App only: the token scope of the gateway (`WB_AUTH_SCOPE`).

It never asks for the secret itself, and it never saves the secret. That
file is read on every run, so there is no `setx` and no new-window rule to
remember. Each user has their own file. Environment variables still
override it when set.

Then it asks one last question, about the short command. Say yes to it.

### The last question: typing the short command from anywhere

Windows only finds a command in the folders on its PATH, and this repo is
not one of them, so out of the box you have to type the folder in front:

```
Codes\readiness\harmonization-prep.bat "C:\path\to\GEO_2024_LFS"
```

Answer yes and the setup adds two folders to your own PATH:
`Codes\readiness`, which holds `harmonization-prep`, and the one holding
`wba`. Close the terminal, open a new one, and from then on you type just:

```
harmonization-prep "C:\path\to\GEO_2024_LFS"
wba "C:\path\to\any\folder" --pack gld
```

It adds two entries and removes nothing. Your PATH as it was is written to
a file in `C:\Users\<you>\.gld-readiness\` first, so a mistake is one
copy and paste from being undone. Saying no changes nothing, and you can
run `--configure` again later and say yes.

One catch worth knowing: it records where the repo is today. Move or rename
the repo folder and the short command stops working, so run `--configure`
again after a move.

To change a value later, run the same command again; press Enter to keep
what is shown in brackets.

Steps 5b and 6 below do the same job with environment variables instead.
Use them only if you prefer `setx` or your machine blocks the config file.

## Step 5b - Set your team name by environment variable (alternative)

The bank gateway requires a team name on every request. It is the same value
your platform team told you to put in their sample code.

```
setx WB_TEAM_NAME "your-actual-team-name"
```

Then CLOSE the terminal and open a new one (step 2 again). `setx` reaches
only windows opened after it ran. Check:

```
echo $env:WB_TEAM_NAME
```

It must print your team name. The bank gateway is the only model route, so
the team name is also the switch for every model step. Without it, data-check
and the conversion still run, every model step is skipped, the agent and the
chat do not open, and each command says one sentence. The sentence starts
with "WB_TEAM_NAME is not set, so no model call was made", and it points to
this guide. Its last words still name the old command with `--configure`.
That command now only prints a notice, so use `harmonization-prep
--configure` in its place.

No personal API key is read, and no key can stand in for the team name.

## Step 5c - The gateway sign-in: App or Desktop

Each `harmonization-prep` and `harmonization` command that can make a
model call asks this, once, before any model step:

```
App works only on the World Bank network. It does not work outside the World Bank network, even on the VPN.
This run will use model tokens. Choose the sign-in to the gateway: [a] App or [d] Desktop.
Type a or d. Enter keeps Desktop:
```

- **Desktop** (`d`) is the bank's desktop sign-in through `itsai`. It is
  the sign-in the pipeline always used, and nothing about it changed.
- **App** (`a`) signs in with an application credential (client
  credentials) through `azure-identity`. It can unlock a larger token
  allowance. **It works only on the World Bank network. It does not work
  outside the World Bank network, even on the VPN.**

Enter takes `WB_AUTH_METHOD` from your settings (Desktop when it is not
set). The answer holds for the whole run and for every program the run
starts (doc-review, the data prep agent, the doc prep agent, the
harmonization-prep agent and the planning agent), so nothing asks twice.

- `--sign-in app` or `--sign-in desktop` answers the question with no
  prompt, for example in a script.
- A run with no person at the keyboard (a scheduled run, a mailbox run, or
  input from a pipe) does not wait. It takes `WB_AUTH_METHOD` from the
  settings, Desktop when it is not set, and prints one line that says which
  sign-in it used and why.
- A run that cannot make a model call does not ask: `--configure`,
  `--help`, a run with no team name, the old command
  `harmonization-readiness` (it only prints a notice),
  `harmonization-prep --profiles-only`, a prep run that the readiness
  gate of `--no-stages` stops, a prep run with every billable step off,
  `harmonization --plan-only` (it asks only if your answer opens the
  planning agent), and a survey folder that does not exist.

### Setting up App

1. Install the package once. It is needed for App only:

   ```
   pip install azure-identity
   ```

2. Copy the platform team's sample file `simple_credentials.env` to
   `C:\Users\<you>\.gld-readiness\credentials.env` (on a Mac,
   `~/.gld-readiness/credentials.env`). Use that exact name. This is the
   default place, the folder of `config.json`, so App finds the file with
   no setting. The file holds the three values:

   ```
   AZURE_TENANT_ID=<the tenant id>
   AZURE_CLIENT_ID=<the client id>
   AZURE_CLIENT_SECRET=<the client secret>
   ```

   The file takes one `NAME=value` per line. A value may be in quotes.
   Lines that start with `#` are comments. The pipeline reads only these
   three names from the file. A value set in the environment wins over the
   file. Keep this file to yourself: it holds a secret.

   Keep the file outside the repository folder and outside OneDrive. A
   `git add -A` can publish a file in the repository folder, and OneDrive
   copies its folders to the cloud. The repository's `.gitignore` ignores
   `*.env` and `credentials.env`, and a test fails when a tracked file is
   named `*.env`. When the file is inside a git folder or a OneDrive
   folder, an App run prints one warning line and goes on:

   ```
   The credentials file is inside a OneDrive folder. It can be committed or synced. Move it to C:\Users\<you>\.gld-readiness\credentials.env.
   ```

   To keep the file in another place, set `WB_CREDENTIALS_FILE` to its
   path. That setting overrides the default place.

3. Run `--configure` and answer `app`, press Enter for the default file,
   and give the scope. Or edit `config.json` by hand:

   ```json
   {
     "WB_TEAM_NAME": "your-actual-team-name",
     "WB_AUTH_METHOD": "app",
     "WB_AUTH_SCOPE": "<the DEV scope from the platform team's sample>"
   }
   ```

   The sample code names one scope per gateway environment (DEV, QA,
   PROD). Use the scope of the gateway that `MAIFACTORY_BASE_URL` points
   at; the default address is the DEV gateway. The team name is
   `WB_TEAM_NAME`; `MAI_TEAM_NAME`, the name in the sample code, is accepted
   too.

The secret never goes in `config.json`: the settings code refuses it. When
App is chosen and a value is missing, the run stops before any paid step
and names what is missing. A credentials file that is not there is named
by the exact path the run looked for. For example:

```
The App sign-in cannot start: AZURE_CLIENT_SECRET is missing; WB_AUTH_SCOPE is not set. No model call was made. ...
```

It names the variable, never its value.

## Step 6 - Point at Stata by environment variable (alternative)

The conversion step drives Stata, so Windows must know where Stata lives.

Find it:

```
dir "C:\Program Files\Stata*\Stata*.exe"
```

That prints the real path, for example
`C:\Program Files\Stata19\StataMP-64.exe`. The exe name varies by license
(StataMP-64, StataSE-64, StataBE-64). Then:

```
setx STATA_EXE "C:\Program Files\Stata19\StataMP-64.exe"
```

Close the terminal, open a new one, and check:

```
echo $env:STATA_EXE
```

### setx and $env: are different tools

| Command | Takes effect | Lasts |
|---|---|---|
| `$env:NAME = "value"` | immediately, this window only | until the window closes |
| `setx NAME "value"` | only in windows opened afterwards | forever |

The rule that catches everyone: after `setx`, open a new window. To test
something right now without a new window, use the `$env:` form too.

## Step 7 - Make it one word (once)

Double-click `Codes\readiness\add-to-path.bat`, or type its path and press
Enter. It puts that one folder on your own PATH, so the pipeline runs by name
from any folder. It needs no administrator rights.

Then CLOSE the window and open a new one. A window reads PATH when it opens,
so the window you ran it from still has the old one.

You can skip this step. Everything below also works if you type the long form,
`Codes\readiness\harmonization-prep.bat`, from the `gld-ai-agent` folder.

If your machine blocks the script, it prints how to add the folder by hand
through the Windows settings screen, which always works.

## Step 8 - Run it

From any folder:

```
harmonization-prep "C:\path\to\GEO_2024_LFS"
```

That is the whole command. If you said no to the last setup question, type
the folder in front of it:
`Codes\readiness\harmonization-prep.bat "C:\path\to\GEO_2024_LFS"`.

The old command `harmonization-readiness` is now a part of
`harmonization-prep`. It only prints a notice. The notice gives the
`harmonization-prep` command with the same arguments, and nothing runs.

Three things about the path:

- It is the survey CONTAINER folder, the one holding the `*_M` and `*_A_GLD`
  pair side by side. Not the `_M` folder itself.
- Get it exactly right by opening the folder in File Explorer, clicking the
  address bar, and copying.
- Always wrap it in quotes. Bank paths contain spaces.

You do not need any flag. Every step is on by default, and each step with a
side effect or a cost asks you first, so the plain command above does the
whole run.

| Flag | What it changes |
|---|---|
| (none) | every step, asking before it converts, moves a file or spends |
| `--convert` | the conversion questions are on. This is the default. Each file still asks |
| `--no-convert` | never offer the conversion |
| `--docs-live` | your consent up front for the doc check. It does NOT ask |
| `--no-docs` | skip doc prep. It makes no model call for the documents and moves no document |
| `--classify-live`, `--assemble-live` | your consent up front for the classification, and for the key search and the joins. With both, the box "billable step: data prep" does not show |
| `--force` | keep identical files and possible alternates with no question. Nothing moves, and the verdict shows a flag |
| `--no-chat` | run the steps and stop. No agent opens |
| `--no-stages` | for one release, run the old order: the readiness gate, then the prep steps |
| `--sign-in app` or `--sign-in desktop` | answer the sign-in question of step 5c with no prompt |
| `--configure` | run the setup interview of step 5 and stop |

Each billable step asks its own typed yes first: the doc check, the doc map,
the check of the formats that disagree, the profile and the labels, the box
"billable step: data prep", the duplicate step and each agent. If you skip a
question, no call is made. Each conversion runs Stata and writes a `.dta`
file, so it also waits for your typed yes.

Pass a consent flag such as `--docs-live` when you already know you want the
model calls and do not want the question, for example in a script. A run
with no person at the keyboard, as a scheduled run usually is, gives no
answer to a billable question, so it makes no model call.

## Step 9 - What a full run does, in order

The run has two stages, DOC PREP and DATA PREP, and then one verdict.

1. **DOCUMENTS** (doc prep). doc-review classifies the documents through
   the bank gateway (billable calls, one or more per document) and writes
   the review table. It asks first, in a box titled `billable step:
   classify the documents`. `--docs-live` answers that question. If you
   skip the question, no call is made. It takes the new files at the top of
   `Doc`, and the files in `Doc\Questionnaires` and `Doc\Technical` whose
   names break the naming rule, where they are. It proposes a name and a
   folder for each file, and nothing moves before you answer yes. Correctly
   named files and the provenance ReadMe never move.
2. **DOC MAP** (doc prep). Code saves the free outline of each
   questionnaire PDF. A map of a document asks one typed yes first.
3. **FILES** (data prep). data-check compares every dataset's copies and
   reports what needs converting. Report-only; touches nothing.
4. **FORMATS** (data prep), in this order:
   - Two files of one Data folder that hold the same bytes are identical.
     One file stays, and the other goes to the Archive of that folder with
     no question. A `readme.txt` in the Archive gives the reason.
   - For each pair of formats that disagree, code compares the cells. A
     billable box asks one typed yes for the pairs that code cannot
     explain. Each pair gets a recommendation: the Archive, or a review.
   - Each file to convert asks its own question: `Convert income.csv to
     Stata?` A yes runs Stata, saves the do-file record in `Programs`, and
     then **data-check runs again** to verify the fresh .dta against its
     source. A no asks whether to move the file to the Archive.
   - Each group of possible alternates asks about each file until one file
     stays.
   - The data prep agent question comes when data-check still has a
     finding.
5. **PROFILE, LABELS, DATASETS, KEYS, ASSEMBLY** (data prep). The profile
   workbook, the labels, the dataset classification, the keys, the joins
   and the assembled dataset. The box "billable step: data prep" asks one
   typed yes before the classification, the key search and the joins.
6. **the verdict** says READY for harmonization, or NOT READY with the
   numbered open items.
7. **the prep agent** question comes after the verdict. A yes opens the
   harmonization-prep agent. The data prep agent and the doc prep agent
   open from their own questions in FORMATS and DOCUMENTS. Ask an agent
   things:

```
you> what are the problems?
you> assess readiness
you> tabulate the marital column in Data/Stata/LFS_Demographic_ENG_2024.dta
you> waive the refusal sheet, it is not relevant to GLD
```

Press Enter in the empty chat box to end the chat. Each agent of the run
ends the same way.

The data prep agent can read everything in the survey and can waive,
rename, and move files. Every one of those actions prints exactly what will
happen and waits for you to type `yes`. It can never overwrite, delete,
convert data, or touch the provenance ReadMe.

A calculation in an agent runs at once, with no typed yes and no time
limit. The agent does not ask you first. While it runs, one line shows
every 40 seconds. When a calculation stalls, the agent can end it with
`stop_calculation`. At the first calculation, the tool copies the data one
time to a temporary local folder outside OneDrive. A rename, a move, a
copy, a waiver, a conversion and a Stata run keep their typed yes.

## Where everything lands

```
<survey>\<*_A_GLD>\Work\harmonization-readiness\
  metadata\     data-check reports, waivers, chat proposals, the readiness
                verdict
  docreview\    review tables, doc-review audit log
```

The profile, the variable completeness check, the label proposals, the
classification and the assembly write their files in
`Work\harmonization-prep`.

Nothing is ever written into `Data` or `Doc` except what you confirmed:
conversions after a typed yes, and file moves after a typed yes. One move
has no question: an identical file goes to the Archive of its own Data
folder, and the `readme.txt` there gives the reason.

## Troubleshooting

Every entry below is an error someone actually hit.

| You see | It means | Fix |
|---|---|---|
| `'export' is not recognized` | That is the Mac/Linux command | Use `$env:NAME = "value"` (this window) or `setx NAME "value"` (permanent, new window) |
| `'git' is not recognized` | Git is not installed | Install from the software center, or use the ZIP download in step 1 |
| `'python3' is not recognized` | Windows names it `python` | Use `python`, or `py` |
| `No module named 'X'` | A package is missing | Run the pipeline (it self-installs), or `pip install -r Codes\readiness\requirements.txt` |
| `... .exe is installed in ... not on PATH` | Harmless pip warning | Ignore it |
| `WB_TEAM_NAME is not set, so no model call was made` | The window cannot see the variable | Step 5; remember the new-window rule |
| `MAIFACTORY_BASE_URL was refused` | The gateway address is not `https` on `worldbank.org` | Remove the variable to use the DEV gateway, or set the `https://...worldbank.org/...` address the platform team gave you |
| `conversion skipped: Stata was not found` | The window cannot see `STATA_EXE` | Step 6; remember the new-window rule |
| `404 ... deployment not found` | The gateway does not serve that model name | Sign-in worked; set `$env:MAIFACTORY_MODEL` to a name the gateway serves |
| `401` during the chat | The bank token expired | Press Enter in the empty chat box to end the chat, then run the command again; it signs in again |
| `The App sign-in cannot start: ... is missing` | App was chosen and a value is not set | Step 5c: put the value in your `.env` file or run `--configure`; or answer `d` for Desktop |
| `the azure-identity package is not installed (pip install azure-identity)` | App was chosen on a machine without the package | `pip install azure-identity` |
| `the App sign-in failed (ClientAuthenticationError)` or another class name | The bank refused the application credential, or the machine is not on the World Bank network | App works only on the World Bank network, not on the VPN. Check the three `AZURE_` values and `WB_AUTH_SCOPE`, or answer `d` for Desktop |
| `Intake files: 0` in doc-review | No new file sits at the top of `Doc`, and every file in `Doc\Questionnaires` and `Doc\Technical` follows the naming rule | Nothing to do. Correctly filed files stay in the subfolders. Doc-review takes a mis-named file in a subfolder where it is |

## Environment variables, complete list

Every variable in the first table can also live in
`~\.gld-readiness\config.json` (written by `--configure`); a set
environment variable always wins. None of them is a secret. The pipeline
reads no personal API key: the bank token is minted at runtime by `itsai`
(Desktop) or by `azure-identity` (App), and `OPENAI_BASE_URL` and
`OPENAI_API_KEY` in the environment change nothing.

| Variable | Required | What it does |
|---|---|---|
| `WB_TEAM_NAME` | yes, for every model step | The team the gateway bills; without it no model call is made |
| `STATA_EXE` | for the conversion step | Full path to your Stata executable |
| `MAIFACTORY_MODEL` | no | Gateway model name; default `gpt-5.6-sol` |
| `MAIFACTORY_BASE_URL` | no | Gateway address; default is the DEV gateway. It must be `https` on `worldbank.org` or on a host that ends in `.worldbank.org`; any other address stops the run before a client is built |
| `MAI_TEAM_NAME` | no | Another name for `WB_TEAM_NAME`, the name in the bank's sample code. `WB_TEAM_NAME` wins when both are set |
| `WB_AUTH_METHOD` | no | `app` or `desktop` (default): the default answer of the sign-in question, and the answer of a run with no person at the keyboard |
| `WB_AUTH_ENV` | no | DesktopToken environment; default `DEV_DESKTOP` |
| `WB_AUTH_SCOPE` | for App | The token scope of the gateway environment, from the platform team's sample |
| `WB_CREDENTIALS_FILE` | no | Your own `.env` file with the three `AZURE_` values, when it is not in the default place `~\.gld-readiness\credentials.env` |
| `MAIFACTORY_API` | no | `responses` (default) or `chat` |
| `MAIFACTORY_STATE` | no | `server` (default) or `client` conversation state |

These three hold the App credential. They come from the environment or
from the credentials file (`~\.gld-readiness\credentials.env`, or the
file that `WB_CREDENTIALS_FILE` names), and never from `config.json`:

| Variable | What it is |
|---|---|
| `AZURE_TENANT_ID` | The tenant of the application credential |
| `AZURE_CLIENT_ID` | The client of the application credential |
| `AZURE_CLIENT_SECRET` | The secret. It is never shown, logged or saved by the tools |

A run sets `GLD_GATEWAY_SIGN_IN` to its answer, so the programs it starts
use the same sign-in and do not ask again. Do not set it by hand: use
`--sign-in` or `WB_AUTH_METHOD`.
