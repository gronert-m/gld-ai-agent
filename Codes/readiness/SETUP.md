# Setting up the harmonization readiness pipeline

This guide takes a fresh Windows work machine from nothing to a working run.
Follow the steps in order. Each step says how to check it worked. The
troubleshooting table at the end covers every error seen in real setups.

## Step 1 - Get the code

With Git installed:

```
git clone https://github.com/gronert-m/gld-ai-agent
cd gld-ai-agent
git checkout harmonization-readiness
```

Without Git (bank machines often lack it):

1. Open `https://github.com/gronert-m/gld-ai-agent` in a browser.
2. Click the branch dropdown (it says `main`) and pick **harmonization-readiness**.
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

Any version starting with 3 works. If `python` is not recognized, try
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
python Codes\readiness\run_readiness.py --configure
```

It asks three questions - your team name, where Stata lives (it searches
`C:\Program Files` for you), and the gateway model - and writes them to
`C:\Users\<you>\.gld-readiness\config.json`. That file is read on every
run, so there is no `setx` and no new-window rule to remember. Each user has
their own file. Environment variables still override it when set.

Then it asks a fourth question, about the short command. Say yes to it.

### The fourth question: typing the short command from anywhere

Windows only finds a command in the folders on its PATH, and this repo is
not one of them, so out of the box you have to type the folder in front:

```
Codes\readiness\harmonization-readiness.bat "C:\path\to\GEO_2024_LFS"
```

Answer yes and the setup adds two folders to your own PATH, the one holding
`harmonization-readiness` and the one holding `wba`. Close the terminal,
open a new one, and from then on you type just:

```
harmonization-readiness "C:\path\to\GEO_2024_LFS"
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
chat do not open, and each command says this one sentence:

```
WB_TEAM_NAME is not set, so no model call was made; set it as Codes/readiness/SETUP.md explains, or run harmonization-readiness --configure.
```

No personal API key is read, and no key can stand in for the team name.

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
`Codes\readiness\harmonization-readiness.bat`, from the `gld-ai-agent` folder.

If your machine blocks the script, it prints how to add the folder by hand
through the Windows settings screen, which always works.

## Step 8 - Run it

From any folder:

```
harmonization-readiness "C:\path\to\GEO_2024_LFS" --convert --docs-live
```

That is the whole command. Every step runs by default, so there are no flags
to remember. If you skipped the fourth setup question, type the folder in
front of it:
`Codes\readiness\harmonization-readiness.bat "C:\path\to\GEO_2024_LFS"`.

Three things about the path:

- It is the survey CONTAINER folder, the one holding the `*_M` and `*_A_GLD`
  pair side by side. Not the `_M` folder itself.
- Get it exactly right by opening the folder in File Explorer, clicking the
  address bar, and copying.
- Always wrap it in quotes. Bank paths contain spaces.

You do not need any flag. Every step is on by default, and the two that have
a side effect ask you first, so the plain command above does the whole run.

| Flag | What it changes |
|---|---|
| (none) | every step, asking before it converts and before it spends |
| `--convert` | your consent up front for the conversion. It still asks |
| `--docs-live` | your consent up front for the model calls. It does NOT ask |
| `--no-convert` | never offer the conversion |
| `--no-docs` | never call a model, and never move a document |
| `--no-chat` | run the checks and stop |

Two steps cost something, so both are gated:

- The conversion runs Stata and writes `.dta` files. It shows the plan and
  waits for you to type yes. It does not ask at all when the plan says
  nothing is left to convert.
- Doc-review and the label proposals send data to the model, and those calls
  are billable. They share one question, asked once, which lists what will be
  sent. Answer anything but `yes` and no call is made.

Pass `--docs-live` when you already know you want the model calls and do not
want the question, for example in a script. A run whose input is closed, as a
scheduled run's usually is, skips the billable steps. A scheduled run should
pass `--no-docs` (or `--docs-live`) so it never has to ask.

## Step 9 - What a full run does, in order

1. **data-check** compares every dataset's copies and reports what needs
   converting. Report-only; touches nothing.
2. **conversion plan** prints what would convert (free, no Stata needed),
   then stops: `Type yes to run this conversion for real:`. Anything but
   `yes` converts nothing.
3. **conversion** runs Stata, saves the do-file record in `Programs`, and
   then **data-check re-runs** to verify each fresh .dta against its source.
4. **variable completeness** finds every variable with no label and closes
   what it can from exact sources (the survey's own do-files, dictionaries,
   and the .sav twin). Free, local, report-only; it writes a proposed
   do-file that nothing runs.
5. **the one billable question** lists what the model steps would send and
   waits for `yes`. `--docs-live` answers it; anything else skips both.
6. **label proposals** hands the still-unresolved variables and the survey's
   ranked documents to the model, one or more calls per dataset, and writes
   the proposals plus a second do-file of the `sure` ones, again never run.
7. **unfile** pulls mis-named files out of `Doc\Questionnaires` and
   `Doc\Technical` back to the top of `Doc`. Correctly named files and the
   provenance ReadMe never move. Every move is recorded.
8. **doc-review** classifies the documents through the bank gateway
   (billable calls, one or more per document) and writes the review table.
9. **the status board** prints one line per step, then the verdict box.
10. **the chat** opens. Ask it things:

```
you> what are the problems?
you> assess readiness
you> tabulate the marital column in Data/Stata/LFS_Demographic_ENG_2024.dta
you> waive the refusal sheet, it is not relevant to GLD
you> exit
```

The chat can read everything in the survey and can waive, rename, and move
files. Every one of those actions prints exactly what will happen and waits
for you to type `yes`. It can never overwrite, delete, convert data, or
touch the provenance ReadMe.

## Where everything lands

```
<survey>\<*_A_GLD>\Work\harmonization-readiness\
  metadata\     data-check reports, waivers, chat proposals, the readiness
                verdict, and the variable completeness files:
                variable_completeness.json/.md/.csv, apply_labels_PROPOSED.do,
                document_label_proposals.json/.md,
                apply_labels_FROM_DOCS_PROPOSED.do (one folder per dataset
                under metadata\variable_completeness\ when a survey has
                several)
  docreview\    review tables, the unfiling record, doc-review audit log
```

Nothing is ever written into `Data` or `Doc` except what you confirmed:
conversions after a typed yes, and file moves after a typed yes.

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
| `401` during the chat | The bank token expired | Exit and rerun; it signs in again |
| `Intake files: 0` in doc-review | No files sit at the top of `Doc` | Correctly filed files stay in the subfolders; mis-named ones are unfiled by the doc-review step once you answer `yes` to the billable-calls question, or pass `--docs-live` |

## Environment variables, complete list

Every variable below can also live in `~\.gld-readiness\config.json`
(written by `--configure`); a set environment variable always wins. None of
them is a secret. The pipeline reads no API key: the bank token is minted at
runtime by `itsai`, and `OPENAI_BASE_URL` and `OPENAI_API_KEY` in the
environment change nothing.

| Variable | Required | What it does |
|---|---|---|
| `WB_TEAM_NAME` | yes, for every model step | The team the gateway bills; without it no model call is made |
| `STATA_EXE` | for the conversion step | Full path to your Stata executable |
| `MAIFACTORY_MODEL` | no | Gateway model name; default `gpt-5.6-sol` |
| `MAIFACTORY_BASE_URL` | no | Gateway address; default is the DEV gateway. It must be `https` on `worldbank.org` or on a host that ends in `.worldbank.org`; any other address stops the run before a client is built |
| `WB_AUTH_ENV` | no | DesktopToken environment; default `DEV_DESKTOP` |
| `MAIFACTORY_API` | no | `responses` (default) or `chat` |
| `MAIFACTORY_STATE` | no | `server` (default) or `client` conversation state |
