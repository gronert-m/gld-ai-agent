# Set up the GLD harmonization tools on Windows

This guide takes a Windows work laptop from nothing to the first run of the
GLD harmonization tools. It is for a GLD team member who already has gateway
access: Desktop, App or both. Gateway access lets the tools make model calls
to the World Bank model gateway. If you do not have it, ask IT for gateway
access before you start. The tools make no model call without it.

The examples use an invented survey, `ABC_2024_LFS`, and invented paths. Put
your own names and paths in their place.

## The two commands

You run two commands, in this order, on one survey folder:

| Command | What it does | Where it writes |
|---|---|---|
| `harmonization-prep` | It runs two stages, one after the other. Doc prep checks the documents, files them and maps them. Data prep checks the data files and converts them to Stata. It also builds the variable profile and adds labels. It finds the unique IDs and the joins, and it assembles one dataset in Stata. | `Work\harmonization-prep` and `Work\harmonization-readiness` |
| `harmonization` | It runs ten agents on the assembled dataset, one agent for each group of variables. The command shows one card per variable with the proposed harmonization code. | `Work\harmonization` |

`harmonization-readiness` is now a part of `harmonization-prep`. The old
command runs nothing. It only prints a notice with the `harmonization-prep`
command and the same arguments.

The `Work` folder is in the harmonized folder of the survey. Part 2 shows the
folder layout. Each command asks before it starts billable work. In
`harmonization`, one `yes` at the plan page starts the billable sessions of
all ten agents. A billable step uses model tokens, and the gateway bills them
to your team. A file in the `Data` or `Doc` folders moves or changes only after
you type `yes`.

There is one exception. Two files of one `Data` folder can hold the same bytes.
Then `harmonization-prep` moves one of them to the `Archive` folder of that
`Data` folder with no question. It deletes no file.

The commands also offer helper agents. In `harmonization-prep`, they are the
data prep agent, the doc prep agent and the prep agent. A helper agent is a
chat with the model, and it is billable. Most helper agents open only after a
question. One opens with no question first: the planning agent opens when you
type an answer other than `yes` at the `harmonization` plan page. In this
guide, "the code" is the code in the repository, and "harmonization code" is
the Stata code of a card.

## Part 1. Set up the laptop

Do the steps in order. Type every command in a PowerShell window.

### Step 1. Check what you need

Make sure that you have each of these before you start:

- **Gateway access.** You need Desktop access, App access or both, and the
  team name of your access. Step 2 explains each value. If you do not have
  gateway access, ask IT.
- **A World Bank laptop on the World Bank network.** App sign-in works only on
  the World Bank network. It does not work outside it, even on the VPN.
- **Access to the code on GitHub.** The code is in the repository
  `gronert-m/gld-ai-agent`. If GitHub shows a "404" page for it, ask the GLD
  team to give your GitHub account access.
- **Stata 16 or later.** The data conversion and the dataset assembly run
  Stata. The conversion do-file starts with `version 16.0`, so an older Stata
  cannot run it.
- **Python 3.9 or later.** The code uses Python features that came with
  version 3.9.
- **Git or GitHub Desktop.** You use one of them to get the code and its
  updates.

### Step 2. Know what your gateway access gives you

The tools send each model call to the World Bank model gateway. Each model
call carries a sign-in token and your team name. The gateway counts the
model tokens of each model call and bills them to that team.

The tools get the sign-in token in one of two ways:

- **Desktop** uses your own World Bank sign-in on this laptop. The tools get
  the sign-in token through the World Bank `itsai` Python package. `pip`
  cannot get `itsai` from the public package index, so IT installs it.
- **App** uses an application credential. The credential has a tenant ID, a
  client ID, a client secret and a token scope. The tools get the sign-in
  token through the `azure-identity` package. App works only on the World
  Bank network. It does not work outside it, even on the VPN.

If you have both, you choose one at each run. Each command asks which sign-in
to use.

This table shows where each value of your access goes:

| Value from your access | Sign-in | Where it goes | How it gets there |
|---|---|---|---|
| Team name | Desktop and App | `WB_TEAM_NAME` in `config.json` | Setup question 1 (step 6) |
| The `itsai` package | Desktop | The Python that runs the tools | IT installs it (step 7) |
| Tenant ID | App | `AZURE_TENANT_ID` in `credentials.env` | You type it into the file (step 7) |
| Client ID | App | `AZURE_CLIENT_ID` in `credentials.env` | You type it into the file (step 7) |
| Client secret | App | `AZURE_CLIENT_SECRET` in `credentials.env` | You type it into the file (step 7) |
| Token scope | App | `WB_AUTH_SCOPE` in `config.json` | Setup question 6 (step 6) |

Both files are in the folder `C:\Users\<you>\.gld-readiness\`. The file
`config.json` holds your settings. The file `credentials.env` holds the client
secret. The tools refuse to save the client secret in `config.json`.

Three settings have a default value. Change one only if IT gave you a
different value for it:

| Setting | Default | What it is |
|---|---|---|
| `MAIFACTORY_BASE_URL` | `https://azapimdev.worldbank.org/maifactory/openai/` | It is the address of the gateway. The default is the DEV gateway. |
| `MAIFACTORY_MODEL` | `gpt-5.6-sol` | It is the name of the model on the gateway. |
| `WB_AUTH_ENV` | `DEV_DESKTOP` | It is the name of the environment that the Desktop sign-in uses. App does not use it. |

Each App token scope belongs to one gateway environment: DEV, QA or PROD. Use
the token scope of the gateway that `MAIFACTORY_BASE_URL` points to. The
default address is the DEV gateway, so it needs the DEV token scope.

If a value is missing from your access details, ask IT for it.

### Step 3. Install Python, Git and Stata

Install Python and Git from the World Bank software center. If Stata is not
on the laptop, ask IT for it. Then open a new PowerShell window and check the
versions:

```powershell
python --version
git --version
```

The first command must show `Python 3.9` or a later version. If PowerShell
says that `python` is not recognized, or it shows `Python was not found`, try
`py -3 --version`. If that works, type `py -3` in place of `python` in every
command of this guide.

Use the same Python for every step. A package that you install into one Python
is not available to a different Python on the same laptop. This command shows
which Python runs:

```powershell
python -c "import sys; print(sys.executable)"
```

If you cannot get Git, install GitHub Desktop. Step 4 shows both ways.

### Step 4. Get the code

Put the code in a folder outside OneDrive. OneDrive can lock files in the
`.git` folder while Git works on them, and then Git fails. On many World
Bank laptops, OneDrive syncs `Documents` and `Desktop`, so do not use those
folders. This guide uses `C:\Users\<you>\GitHub\gld-ai-agent`.

To get the code with Git, type these commands:

```powershell
New-Item -ItemType Directory -Force "$env:USERPROFILE\GitHub"
git clone --branch harmonization-2 https://github.com/gronert-m/gld-ai-agent.git "$env:USERPROFILE\GitHub\gld-ai-agent"
Set-Location "$env:USERPROFILE\GitHub\gld-ai-agent"
git status --short --branch
```

The first clone can open a GitHub sign-in window. Sign in with the GitHub
account that has access to the repository.

The last command must show `## harmonization-2...origin/harmonization-2`. The
current code is on the branch `harmonization-2`. The other branches hold older
versions.

With GitHub Desktop, clone `https://github.com/gronert-m/gld-ai-agent.git`
into `C:\Users\<you>\GitHub\gld-ai-agent`. The default **Local path** of the
clone window is in `Documents`, so change it to that folder. Then change the
current branch to `harmonization-2`.

Type the commands of Part 1 and Part 3 in the repository folder. The short
commands of Part 2 work in any folder, because you give them the full path of
the survey folder. In a new PowerShell window, this command goes to the
repository folder:

```powershell
Set-Location "$env:USERPROFILE\GitHub\gld-ai-agent"
```

### Step 5. Install the Python packages

```powershell
python -m pip install -r Codes\readiness\requirements.txt pywin32
```

This installs the 13 packages of `requirements.txt` and `pywin32`. The tools
use `pywin32` to open old Word, Excel and PowerPoint files (`.doc`, `.xls` and
`.ppt`) through Office.

If you use App, also install `azure-identity`. It is not in
`requirements.txt`, and no tool installs it for you.

```powershell
python -m pip install azure-identity
```

A survey can come as a `.Nesstar` file. Its conversion needs one more package.
You can wait until you get such a survey.

```powershell
python -m pip install "nesstar-converter>=1.0.7,<2"
```

`harmonization-prep` checks its packages at each run and installs the missing
ones. `harmonization` does not do this. Install the packages here, so that
both commands find them.

A pip warning that a program "is installed in '...' which is not on PATH" is
harmless. The tools do not run those programs. If pip cannot reach the package
index, ask IT how to use the World Bank package index.

### Step 6. Answer the setup questions

```powershell
python Codes\readiness\run_harmonization_prep.py --configure
```

This is the setup command. It asks seven questions, one at a time. Press Enter
to keep the value in the brackets.

| # | The question | What to type |
|---|---|---|
| 1 | `Team name for the bank gateway []:` | Type the team name of your gateway access. |
| 2 | `Stata executable [<path>]:` | Press Enter if the path is your Stata. If not, type the full path of your Stata `.exe` file. |
| 3 | `Gateway model [gpt-5.6-sol]:` | Press Enter, unless IT gave you a different model name. |
| 4 | `Gateway sign-in, app or desktop (the default answer of the sign-in question) [desktop]:` | Type `desktop` or `app`. If you have both, type the one that you use most. |
| 5 | `App only: the .env file with AZURE_TENANT_ID, AZURE_CLIENT_ID and AZURE_CLIENT_SECRET (the secret stays in that file) [C:\Users\<you>\.gld-readiness\credentials.env]:` | Press Enter. |
| 6 | `App only: the token scope of the gateway []:` | If you have App access, type the token scope. Do this also if you typed `desktop` at question 4. If you have only Desktop access, press Enter. |
| 7 | `Type yes to add them to your PATH:` | Type `no`. Step 8 adds the short commands in a different way. |

Questions 2, 4 and 7 need more explanation:

- **Question 2.** The setup command looks for Stata under `C:\Program Files`
  and `C:\Program Files (x86)`. If the laptop has two Stata versions, it shows
  the last one in name order. A Stata under `C:\Program Files (x86)` comes
  after every Stata under `C:\Program Files`, so the setup command shows it.
  Check that the path is the Stata that you use. This command shows the full
  path of each Stata under `C:\Program Files`:

  ```powershell
  (Get-ChildItem "C:\Program Files\Stata*\Stata*.exe").FullName
  ```

  If your Stata is in another folder, ask IT for its path. The file name
  depends on the license, for example `StataMP-64.exe` or `StataSE-64.exe`.
  The tools do not remove quotes from the Stata path, so a path in quotes
  does not work. Type the path without quotes.
- **Question 4.** Your answer becomes the default answer of the sign-in
  question at each run. It is also the sign-in of a run with no person at the
  keyboard. If you have both kinds of access, also give the token scope at
  question 6.
- **Question 7.** This question adds only the folders `Codes\readiness` and
  `wba` to your PATH. It does not add `harmonization`. Step 8 adds all the
  short commands with one script, so type `no` here. The setup command then
  shows `Left your PATH alone.`

After question 6, the setup command shows
`Saved to C:\Users\<you>\.gld-readiness\config.json`. It can also show lines
that start with `NOTE:`. Each of these lines names a value that is missing or
a path that does not exist. Run the setup command again and give that value.
An App user sees the `NOTE:` line about `credentials.env` until step 7A makes
that file. Go on to step 7.

For an App user, `config.json` then looks like this. The Stata path is an
invented example.

```json
{
  "WB_TEAM_NAME": "<your team name>",
  "STATA_EXE": "C:\\Program Files\\Stata18\\StataMP-64.exe",
  "MAIFACTORY_MODEL": "gpt-5.6-sol",
  "WB_AUTH_METHOD": "app",
  "WB_AUTH_SCOPE": "<your token scope>"
}
```

A Desktop user has `"WB_AUTH_METHOD": "desktop"`. The file has a
`WB_AUTH_SCOPE` line only if you typed a token scope at question 6.

An environment variable with the same name wins over the file. If you set one
of these names with `setx` in the past, that old value still applies. This
command lists the names that are set in your environment. It does not show
their values.

```powershell
Get-ChildItem Env: | Where-Object Name -match '^(WB_|MAI|STATA_EXE|AZURE_)' | Select-Object Name
```

If the list shows an old name, remove it in **Edit environment variables for
your account**. Then open a new window.

If the file is not valid JSON, the tools ignore the whole file. They then use
no setting from it, and no message names the file. So change a value with the
setup command. Edit the file by hand only for a setting that has no question
(Part 3).

In a hand edit, write each `\` in a path as `\\`. The encoding
`UTF-8 with BOM` breaks the file. In Notepad, save the file with the encoding
`UTF-8`.

### Step 7. Finish the sign-in

Do part A if you use App. Do part B if you use Desktop. Do both if you have
both.

#### A. App: write the credentials file

The credentials file holds your client secret, so keep it out of the
repository folder and out of OneDrive. Its place is
`C:\Users\<you>\.gld-readiness\credentials.env`. Make the file in Notepad:

```powershell
New-Item -ItemType Directory -Force "$env:USERPROFILE\.gld-readiness"
notepad "$env:USERPROFILE\.gld-readiness\credentials.env"
```

If Notepad asks whether to create a new file, select **Yes**. Type these
three lines:

```text
AZURE_TENANT_ID=<your tenant ID>
AZURE_CLIENT_ID=<your client ID>
AZURE_CLIENT_SECRET=<your client secret>
```

Replace each `<...>` with your own value. Remove the brackets too. For
example, an invented line is `AZURE_CLIENT_ID=0000-demo-1111`.

Save the file and close Notepad. The tools read the file with these rules:

- Each line holds one `NAME=value`.
- A line that starts with `#` is a comment.
- The tools remove quotes around a value.
- The tools read only the three `AZURE_` names. A `WB_AUTH_SCOPE` line in this
  file has no effect, because the token scope goes in `config.json` through
  setup question 6.
- A value in the environment wins over the value in the file.

Windows can add a hidden `.txt` to the file name. Then the tools cannot find
the file. To see the full name in File Explorer on Windows 11, select
**View** > **Show** > **File name extensions**. On Windows 10, select **View**
and then **File name extensions**.

If the file is in a OneDrive folder or a git folder, the sign-in question
shows a warning at each run. The warning comes before your answer, so a
Desktop user sees it too. A run with no sign-in question shows it only for
App. The warning starts with `The credentials file is inside`. The run goes
on, but move the file to its place.

Check that nothing is missing:

```powershell
python -c "import sys; sys.path.insert(0, r'Codes\readiness'); import wb_auth; print(wb_auth.app_problems())"
```

The result `[]` means that nothing is missing. Otherwise the list names each
missing item, for example `'WB_AUTH_SCOPE is not set'`. The check shows names
only, and never a value. It does not test whether the values are correct. The
first model step of a run tests them.

#### B. Desktop: check the itsai package

```powershell
python -c "from itsai.platform.authentication import DesktopToken; print('itsai is ready')"
```

If the command shows `itsai is ready`, the Desktop sign-in can start. If it
shows `ModuleNotFoundError: No module named 'itsai'`, ask IT to install
`itsai` into your Python. Give IT the path that
`python -c "import sys; print(sys.executable)"` shows. The tools cannot use an
`itsai` that is in a different Python on the laptop.

Do this check now. A run checks `itsai` at the first step that signs in to the
gateway. In `harmonization-prep`, that step is the first billable step that
you start. The error line then contains `the itsai package is not installed`.

### Step 8. Add the short commands

```powershell
python Codes\remote\setup_shortcuts.py
```

The script writes six launcher files into
`C:\Users\<you>\AppData\Local\Microsoft\WindowsApps`: `harmonization.bat`,
`harmonization-prep.bat`, `harmonization-readiness.bat`,
`harmonize-compare.bat`, `survey-board.bat` and `wba.bat`. Windows puts that
folder on your PATH by default. Each launcher holds the full path of the
Python that ran the script. So all the commands use the same Python and the
same packages. The launcher `harmonization-readiness.bat` only prints a notice.

The script ends with
`Open a NEW window (PowerShell or cmd); the commands are on the PATH.` Close
PowerShell and open a new window, because a window reads the PATH only when it
opens. A new window starts in `C:\Users\<you>`. Go to the repository folder.
Then check the commands:

```powershell
Set-Location "$env:USERPROFILE\GitHub\gld-ai-agent"
where.exe harmonization harmonization-prep
```

Each line of the result must end in `\Microsoft\WindowsApps\` and the name of
a launcher file. Type `where.exe` in full, because `where` is the name of a
different command in PowerShell.

Run the script again after you move or rename the repository folder, and after
you install a new Python. Until then, the launchers keep the old paths.

If `where.exe` finds nothing, the folder is not on your PATH. Add it by hand:

1. Press the Windows key and type `environment variables`.
2. Open **Edit environment variables for your account**.
3. Select **Path**, then **Edit**, then **New**, and paste
   `%USERPROFILE%\AppData\Local\Microsoft\WindowsApps`. This is the folder of
   the launcher files.
4. Select **OK** in each window, then open a new PowerShell window.

Until the short commands work, type the launchers with their folder, in the
repository folder: `Codes\readiness\harmonization-prep.bat` and
`bin\harmonization.bat`.
`bin\harmonization.bat` starts `py -3` first, and that can be a different
Python from the Python of step 5. If it shows `ModuleNotFoundError`, finish
step 8 and type the short command.

The two other commands are not part of the first run. `survey-board` shows
where each survey stands, from the records that the tools wrote. `wba` is a
helper agent for the files of any one folder.

`harmonize-compare "<survey 1>" "<survey 2>"` compares a new year with a year that has a GLD do-file. It asks once, and then an agent assesses what the new year can reuse. This assessment is billable and uses at most 50 model requests. The command writes the reuse plan in `Work\harmonization\reuse`. Add `--local` for the free comparison, which makes no model call.

### Step 9. Check the setup

These checks are free. None of them makes a model call. Type them in the
repository folder, because check 2 and the App check of step 7 use the path
`Codes\readiness`.

1. Check the two short commands. Each command shows its options and stops.

   ```powershell
   harmonization-prep --help
   harmonization --help
   ```

2. Check the settings:

   ```powershell
   python -c "import sys; sys.path.insert(0, r'Codes\readiness'); import wb_auth, gld_settings; print('team name:', wb_auth.team_name()); print('sign-in:', wb_auth.configured_method()); print('Stata:', gld_settings.get('STATA_EXE'))"
   ```

   The result shows your team name, `desktop` or `app`, and your Stata path.
   An empty team name means that `config.json` is missing or is not valid
   JSON. Then do step 6 again. An empty Stata path means that the setup
   command found no Stata and question 2 got no path. The setup command
   shows no `NOTE:` line for it. Do step 6 again and type the full path at
   question 2.

3. Do the sign-in check of step 7 again, for each sign-in that you use.

The first run in Part 2 starts with a free run on a real survey. That run
checks the packages and the survey folder. It tests Stata only if a data file
needs Stata for its conversion.

## Part 2. Run a survey for the first time

### Prepare the survey folder

Each command takes the survey folder. The survey folder holds the master
folder and the harmonized folder of one survey. This is the layout, with the
invented survey `ABC_2024_LFS`:

```text
ABC_2024_LFS\                          the survey folder: give this folder to each command
  ABC_2024_LFS_V01_M\                  the master folder
    Data\Original\                     the data files as received, if they are not .dta files
    Data\Stata\                        the data in Stata .dta format
    Doc\                               new documents go here, at the top
    Doc\Questionnaires\
    Doc\Technical\                     holds "Where is this data from - ReadMe.txt"
    Programs\
  ABC_2024_LFS_V01_M_V01_A_GLD\        the harmonized folder: you make it
    Work\                              the tools write their results here
```

Make sure that the survey folder follows these rules:

- **The names follow the pattern.** The survey folder is
  `CCC_YYYY_SurveyName`. `CCC` is the country code in three capital letters,
  and `YYYY` is the year. The survey name has only letters, digits and
  hyphens. The master folder adds `_V01_M`, and the harmonized folder adds
  `_V01_M_V01_A_GLD`. The version numbers can be higher.
- **The harmonized folder exists.** No tool makes it. Without it, the data
  check stops with `No harmonized *_A_GLD folder found in <path>`. The tools
  make the `Work` folder inside it.
- **The data is in `Data\Original` or `Data\Stata`.** Data prep offers to
  convert the files in `Data\Original` that are not in Stata format.
- **New documents are at the top of `Doc`.** Doc-review, the document step of
  doc prep, classifies the files that sit directly in `Doc`. It also takes
  the files in `Doc\Questionnaires` and `Doc\Technical` whose names break the
  naming rule.
- **The ReadMe is in `Doc\Technical`.** Its name is exactly
  `Where is this data from - ReadMe.txt`. Without it, doc-review files
  nothing.

The survey folders can stay in OneDrive. When OneDrive holds a file for a
short time, the tools try again.

Put the path in quotes, because many paths contain spaces. Copy the path from
the address bar of File Explorer. This guide writes it as
`"C:\path\to\ABC_2024_LFS"`. Do not end the path with a backslash. In Windows
PowerShell, a quoted path with spaces that ends with `\"` reaches the command
with a quote at its end, and the command shows `not a folder:`.

If you give the master folder or the harmonized folder, `harmonization-prep`
uses its parent and says so. `harmonization` does not do this. Give it the
survey folder.

### Answer the questions

- Type `yes` in full to say yes. Most questions of `harmonization-prep` also
  accept `y`. The `harmonization` plan page accepts only `yes`. The doc-review
  question `Classify the <n> new file(s)?` also accepts only `yes`. It reads
  `y` as no, and the files wait for the next run. In `harmonization`, the
  questionnaire question also accepts only `yes`, and the resume question
  accepts `yes` or `fresh`. Any other answer stops the run before the first
  billable step.
- Press Enter to skip a step. At the `harmonization` plan page, Enter shows
  the question again.
- Type `back` to return to the question before, on the `harmonization-prep`
  screen. Back cannot undo a conversion or a billable step.
- Read the screen before each yes. A billable step shows in a yellow box, or
  its question says that it is billable. The question of a helper agent shows
  the agent name and `Type yes to open it (Enter skips):`. When data files
  are still open, the line says `data prep agent about <files>`. Every helper
  agent is billable.

### Run harmonization-prep

Start with a free run. It makes no model call and asks no sign-in question.

```powershell
harmonization-prep "C:\path\to\ABC_2024_LFS" --no-docs --no-chat --no-profile --no-classify --no-assemble
```

This run installs any missing package. It checks the data files and offers to
convert the files that are not in Stata format. A conversion is free and runs
on this laptop. If this run works, Python, the packages of
`harmonization-prep` and the folder layout are ready. The run ends with
`NOT READY for harmonization` and open items for the steps that did not run.
This is the expected result of the free run.

The free run tests the Stata path only if a data file needs Stata for its
conversion. If the survey has only `.dta` files, the first Stata run is
ASSEMBLY in the full run. The setup command of step 6 shows a `NOTE:` line if
the Stata path does not exist.

Then do the full run:

```powershell
harmonization-prep "C:\path\to\ABC_2024_LFS"
```

The command runs two stages, one after the other: doc prep, then data prep. One
verdict closes the run.

Two lines under the title name the new order and the flag `--no-stages`. This
flag runs the order of release 25 for one release. This guide describes the new
order.

The screen goes through these steps:

1. **The sign-in question.** It comes first, and only when a model step is
   possible. Type `a` for App or `d` for Desktop, and press Enter. Enter alone
   keeps your answer to setup question 4. The last word of the prompt is that
   answer, so after `app` at question 4 the prompt ends with
   `Enter keeps App:`.

   ```text
   App works only on the World Bank network. It does not work outside the World Bank network, even on the VPN.
   This run will use model tokens. Choose the sign-in to the gateway: [a] App or [d] Desktop.
   Type a or d. Enter keeps Desktop:
   ```

2. **DOC PREP.** The screen shows `DOC PREP` and `stage 1 of 2`. This stage
   checks the documents, files them and maps them. The flag `--no-docs` skips
   it.
3. **DOCUMENTS.** This is doc-review, the classification of the documents. A
   box titled `billable step: classify the documents` shows how many
   documents go to the model and the maximum number of model calls. The model
   proposes a name for each document. Doc-review is billable.
4. **Filing.** The screen asks about each proposed action, one at a time, for
   example `File 1? (y/n):`. Filing is free. The screen can also offer the
   `doc prep agent`, which is billable. Then the screen asks
   `Copy Doc into the adaptation folder?`. The adaptation folder is the
   harmonized folder.
5. **DOC MAP.** This step works on PDF and Word files, after the doc check. It
   saves a free outline of each document. If a PDF has no map, a box that
   starts with `billable step: map` shows the cost. A table lists the PDF files
   of the paid map. Type `all`, numbers such as `1-3,7`, or press Enter to
   skip. The paid map is billable.
6. **DATA PREP.** The screen shows `DATA PREP` and `stage 2 of 2`. This stage
   prepares the data files and the dataset.
7. **FILES.** The data check runs. The screen shows a table of the datasets
   with their formats, their equivalence and their issues. This step is free.
8. **FORMATS.** This step deals with the formats of the data files. It does
   these things, in this order:
   - **Identical files.** If two files of one `Data` folder hold the same
     bytes, the screen moves one of them to the `Archive` folder of that `Data`
     folder. That folder is `Data\Original\Archive` or `Data\Stata\Archive`. The
     screen asks no question and deletes no file. A `readme.txt` in the
     `Archive` folder gives the reason, and the screen shows a `flag` line. To
     put the file back, move it by hand. The flag `--force` keeps both files.
   - **Formats that disagree.** For each pair of formats that disagree, such
     as `pid.dta` and `pid.csv`, code compares both files on this laptop. The
     screen shows one line for each pair with a recommendation: move one file
     to the `Archive`, or review the pair. If code cannot explain a pair, a box
     titled `billable step: examine the formats that disagree` asks for one
     `yes`. A `yes` sends names, types and counts, and no data value. The model
     step is billable. A move to the `Archive` asks for its own `yes`.
   - **Conversion.** For each file that is not in Stata format, the screen asks
     `Convert <file> to Stata?`. If you say no, it asks whether to move the
     file to `Data\Original\Archive`.
   - **Possible alternates.** Two `.dta` files in `Data\Stata` can hold one
     dataset in two forms. For each file of such a group, the screen asks
     `Move <file> to Data/Stata/Archive?`, one file at a time. A `yes` moves
     the file. An Enter keeps the file and asks about the next file. After the
     last Enter, each file stays and the screen shows a `flag` line.
   - **The data prep agent.** The data prep agent is a model chat about the
     data files. The screen offers it only when the data check still has a
     finding. The data prep agent is billable.
9. **PROFILE.** The screen asks `Build the variable profile workbook?`. This
   step is free. It reads the `.dta` files on this laptop.
10. **LABELS.** If a variable has no label, the screen asks
    `Add the labels from the documents?`. This step is billable. Before it
    writes the chosen labels, it asks again. If every variable has a label,
    LABELS asks nothing.
11. **DATASETS.** A box titled `billable step: data prep` shows the maximum
    number of model calls and sends. One `yes` starts three steps: the
    classification of the datasets, the key search and the joins. An Enter, a
    `no` or no answer starts no model call. These steps are billable.
12. **KEYS.** The key search runs after the `yes` at DATASETS. It has no box of
    its own. The step sends column names, labels and counts, and no data value.
    If datasets have duplicate IDs, a second box asks to resolve them. This box
    is billable too.
13. **ASSEMBLY.** Stata runs on this laptop, and this step is free. Before
    each of the two Stata runs, the screen asks
    `Type yes to run Stata (Enter skips):`. A first Stata run counts the rows
    of each merge. For each merge, the screen shows the counts and a
    suggestion. Then you type what to keep: `3`, `1 3`, `2 3` or `1 2 3`. The
    screen explains each number, and each number is a value of `_merge`.

    A second Stata run saves the assembled dataset. Each Stata run has a limit
    of 20 minutes. If the Stata path is wrong, Stata does not run, and prep
    saves no assembled dataset.
14. **The verdict.** One verdict closes the run: `READY for harmonization`, or
    `NOT READY for harmonization` with numbered open items. Each verdict has a
    `next` line with the command to run. If you say no to a step, the verdict
    lists it as an open item, with the text
    `did not run: you said no. Run harmonization-prep again and answer yes.`
    After Enter, the text says `did not run: you skipped it.` in place of
    `you said no`.
15. **The prep agent.** After each verdict, the screen shows `AGENT` and
    `prep agent`, and it asks `Type yes to open it (Enter skips):`. The flag
    `--no-chat` skips the question. The prep agent is billable. It opens a chat
    with the model about the results of the run. Press Enter in the empty chat
    box to end the chat.

The results are in `Work\harmonization-prep` in the harmonized folder. The
assembled dataset is `Work\harmonization-prep\assembly\assembled.dta`. The
reports of the checks are in `Work\harmonization-readiness`. Its `metadata`
folder holds the data check reports. Its `docreview` folder holds the results
of doc-review.

The `next` line shows only the folder name, for example
`harmonization "ABC_2024_LFS"`. Type the full path, or type the command in the
folder that holds the survey folder.

### Use the chat box

Each agent opens a chat with a box for your message. Without the box, the
prompt is `you>`. You can ask about the survey and its reports. Each answer is
billable. Press Enter in the empty chat box to end the chat.

In every chat and in the [s] talk of a card, you type the message in a box, as
in Claude Code. The box grows as you type, and a long line wraps inside it. A
grey line under the box names the main keys. Enter sends the message. A paste
keeps its lines. The table gives the other keys.

The keys need the `prompt_toolkit` package. The installer of
[windows-install.md](windows-install.md) installs it. In a checkout of step 4,
type `python -m pip install prompt_toolkit==3.0.51`. Without the package, each
message is one line.

| Key | What it does |
|---|---|
| Enter | It sends the message. |
| Shift+Enter, Ctrl+J | It starts a new line. Shift+Enter works in Windows Terminal. Ctrl+J works in every terminal. |
| `\` then Enter | It starts a new line, and the `\` goes away. This works in every terminal. |
| Ctrl+A, Home | It goes to the start of the line. |
| Ctrl+E, End | It goes to the end of the line. |
| Alt+B, Ctrl+Left | It goes one word back. |
| Alt+F, Ctrl+Right | It goes one word forward. |
| Ctrl+K | It deletes the text from the cursor to the end of the line. |
| Ctrl+U | It deletes the text from the cursor to the start of the line. Press it again to delete the earlier lines. |
| Ctrl+W | It deletes the text back to the previous space. |
| Ctrl+Backspace | It deletes the previous word. |
| Alt+D | It deletes the text to the end of the word. |
| Ctrl+Y | It pastes the text that Ctrl+K, Ctrl+U or Ctrl+W deleted last. |
| Ctrl+_ (Ctrl+Shift+-), Ctrl+Z | It undoes the last change. Ctrl+Z undoes on Windows only. |
| Shift+Left, Shift+Right, Shift+Home, Shift+End, Ctrl+Shift+Left, Ctrl+Shift+Right | It selects text. Typing replaces the selection, and Backspace or Delete removes it. On many laptops, Fn+Shift+Left is Shift+Home. |
| Up, Down | It moves between the lines of the message. Then it goes through your earlier messages of this chat. |
| Ctrl+R | It searches your earlier messages. |
| Esc Esc, Ctrl+C | It clears the message, and Up gives it back. In the box, Ctrl+C does not stop the chat. Press Enter in the empty chat box to end the chat. |
| Ctrl+D | It deletes the character after the cursor. In an empty box, it ends the chat or the talk. |
| Ctrl+L | It draws the box again. |

### Run harmonization

```powershell
harmonization "C:\path\to\ABC_2024_LFS"
```

That command runs the whole survey. To work on a section, name its code:

```powershell
harmonization "C:\path\to\ABC_2024_LFS" --section JOB
```

The run first harmonizes any missing prerequisites and shows their normal
review cards. For `JOB`, these are `age`, `minlaborage`, `lstatus` and `icls_v`; for
`LS`, it is `age`. `icls_v` records the labor standard alongside `lstatus`.
Current approvals are reused. Only the missing prerequisite
variables are added, not their entire sections. You still approve each
result. Skipping a prerequisite leaves its dependent cards waiting.

To prepare the priority variables together, use Tier 1:

```powershell
harmonization "C:\path\to\ABC_2024_LFS" --tier 1
```

Tier 1 uses one agent with one shared find session and two fill sessions
across these variables:

- The 16 priorities: `weight`, `age`, `hhid`, `pid`, `ed_mod_age`, `educat7`,
  `minlaborage`, `lstatus`, `empstat`, `ocusec`, `whours`, `industrycat_isic`,
  `industrycat10`, `occup_isco`, `occup` and `wage_no_compen`.
- Seven supporting fields: `weight_q`, `industry_orig`, `occup_orig`, `icls_v`,
  `isic_version`, `isco_version` and `unitwage`. `weight_q` applies only when
  the survey needs it; the preparation records supply the period context.
  `unitwage` gives the period of the `wage_no_compen` amount.

One session can make several model requests. The two fills run one after
the other in the same run, with no stop and no question between them. The
first fill ends with `lstatus` and `icls_v`. The second fill is a new session
for the variables that need `lstatus`, and it uses the drafts of the first
fill. Tier 1 has limits of 200 requests for the find and 20 for each fill, at
most 240 across those three sessions. After the fills, it calculates and
presents all cards in dependency order, with `lstatus` before its dependents.
A draft can refer to another variable in the batch, but its result uses that
parent only after approval. Current approvals and the saved shared find are
reused. The existing automatic derivatives follow their approved parents.
Choose either `--section` or `--tier`, not both.

The whole-survey command goes through these steps:

1. **The sign-in question.** It comes, as in `harmonization-prep`.
2. **The plan page.** A box shows the title: `GLD HARMONIZATION`, the survey
   name and `plan`. Under it, the rule `what this run does` lists five steps,
   and it marks each step free or billable. Only the third step,
   `run 10 agents in order`, is billable. The page also
   shows the maximum number of model requests for the selected run. This is
   a ceiling, not the number of requests that every run will use.

   At the plan page, any typed answer other than `yes` opens the planning
   agent, and the planning agent is billable. Type `yes` in full to start the
   run. The prompt is:

   ```text
   Type yes to run the 10 agents in order, start their billable sessions when needed, and show one card per variable for ABC_2024_LFS; any other response spawns an agent.
   ```

3. **The questions before the first billable step.** These come after `yes`,
   and only when they apply:
   - If `Doc\Questionnaires` holds two or more files, the screen asks you to
     confirm that they all belong to the survey. Any answer other than `yes`
     stops the run.
   - After a change since you stopped (a new file, a new prep run, a label
     change or a code update), the screen asks the resume question. Part 3
     explains it.
   - The screen asks
     `Fetch the benchmark rates and the population for ABC 2024?`. This step
     is free. It sends the country code and the year to `api.worldbank.org`
     and `rplumber.ilo.org`, and no survey data.
   - If a find failed in an earlier run, the screen asks whether to run it
     again.
4. **The agents.** Ten agents run in this order: `SUR`, `DEM`, `GEO`, `EDU`,
   `LS`, `JOB`, `IND`, `OCC`, `WAGE` and `SEC`. `SEC` is the secondary
   activity: the variables of the second job. Each agent has two billable steps.
   The find reads the questionnaire. The fill proposes the result for each
   variable of the agent. The ten agents run one after the other with no
   card between them. A later agent uses the proposals of the earlier
   agents. If the run stops
   (a gateway error or Ctrl-C), run the command again: it continues at the
   agent where it stopped, and the saved finds and fills are not paid
   again. A fill that reaches its request limit does not stop the run: each
   variable that it left open gets a card that says so.
5. **The cards.** After the last agent, the screen shows one card per
   variable, in agent order. Each card computes its numbers and its checks
   with the results that you approved on the cards before it. The prompt is
   the name of the variable and an arrow mark. Type one key and press Enter:

   | Key | What it does | Cost |
   |---|---|---|
   | `a` | It approves the result. It shows only for a result that passed or needs review. | Free |
   | `s` | It opens a conversation with the agent about this variable. An empty line ends the conversation. | Billable |
   | `k` | It skips the card. The screen shows `<variable> skipped for now`. | Free |
   | `c` | It shows the harmonization code of the card. | Free |

   The run computes some cards without a model. Such a card has no `s` key.
   A card of a minimum age that comes from the data keeps the `s` key, so
   that you can give a documented age.

The run saves cards and their code under `Work\harmonization`; each card's
code is in `rendered-block.do`. After a whole-survey review, automatic
finalization creates and tests the do-file in Stata. A complete verified file
goes into `Programs`; unfinished drafts and reports stay in Work. Section
and Tier 1 runs do not automatically finalize the do-file. The normal section
pauses are unchanged. See the [export guide](../Codes/harmonization/export-do.md)
for finalization from saved approvals with `--export-do`.

### Know what is billable

| Command | Free | Billable |
|---|---|---|
| `harmonization-prep` | FILES (the data check), FORMATS (the move of an identical file, the code part of the check of formats that disagree, the conversion, the move to the archive), the filing, the free outline of DOC MAP, PROFILE, the second LABELS question (it writes the chosen labels), ASSEMBLY | DOCUMENTS (doc-review), the paid map of DOC MAP, the model step of the check of formats that disagree, the data prep agent, the `doc prep agent`, the first LABELS question, DATASETS and KEYS (one `yes` at the box `billable step: data prep`, and a second box for the duplicates), the prep agent, a new doc check after the data prep agent changes the survey (it asks first) |
| `harmonization` | The plan page, the input that the run builds for each agent, the checks, the keys `a`, `k` and `c`, the benchmark fetch, initial do-file generation and Stata tests | The find and the fill of each agent, missing prerequisites' sessions, the planning agent, the key `s`, automatic code repair after failed finalization checks |

Each message in an `s` conversation can make up to 10 model calls. An agent
session stops after 3 requests in a row with no progress.
Automatic finalization has a separate repair limit of 10 requests and three
repair drafts. These requests are outside the harmonization-session ceiling.

### Stop and resume a run

To stop `harmonization-prep`, press Ctrl+C. If Windows asks
`Terminate batch job (Y/N)?`, type `y`. To run it again, type the same
command. Doc-review saves each answer in `classifier_answers.json`, and a
rerun uses the saved answers.

To stop `harmonization`, press Ctrl+Break. In this command, Ctrl+C copies text
and does not stop the run. Many laptops have no Break key. On many of them,
Ctrl+Fn+B sends Ctrl+Break. If Windows asks `Terminate batch job (Y/N)?`, type
`y`. The run stops before this question, and it keeps its completed work.

To stop one variable of `harmonization`, press Esc while the fill runs. Before
each fill, the line `Esc stops one variable of this fill.` shows. With two or
more open variables, the run asks
`Stop which variable? <choices> (Enter goes back):`. The choices number the
open variables, for example `1 subnatid1  2 urban`. Type the number of the
variable. With one open variable, the run asks
`Stop <variable>? Type yes to stop it (Enter goes back):`, and only `yes`
stops it.

Press Enter alone to go back, and nothing stops. After a stop, the other
variables go on, and Ctrl+Break still stops the whole run. The gateway can
still bill a request that you stopped. The card of the stopped variable says
`stopped by you during the fill`. On that card, `s` opens the card
conversation, which the gateway bills. `k` skips the variable, and a resumed
run also counts the stop as a skip.

In an `s` conversation, Esc stops only the current message. The gateway can
still bill a message that you stopped.

To resume `harmonization`, type the same command again, keeping its `--section`
or `--tier 1` flag when used. The whole-run plan page asks
`Continue where you left off at <variable>?`. Type `yes`. The run starts at
the first variable that has no decision.

A skip with `k` counts as a decision, so a resumed run does not show that card
again. At the end of the run, one list names each card that an earlier run
decided (approved, skipped, or stopped with Esc), with the run mode and the
date, for example `3 icls_v   skipped, tier 1 run, 2026-10-19`. A skipped
"waits for" card whose parent is approved now says so. Type its number to
reopen that card with its keys `a`, `s`, `k` and `c`; the new decision
replaces the old one. Press Enter to go on. The list is free. To see every
card again from the start, start fresh. Type `start fresh` at the
resume prompt, or add `--fresh` to the command. After you type `yes`, the run
moves the saved work to `Work\harmonization\archive\<stamp>\`. The run
deletes nothing. To start only one agent fresh, add `--section <agent> --fresh`, for
example `--section DEM --fresh`.

If the gateway fails, the run stops with a line such as
`The DEM find stopped: the gateway gave HTTP 429. Run the command again to retry it.`
The line names the agent and the step that stopped. A rare form of the line
starts with `The run stopped:`. Wait a few minutes, then type the same command
again. The run reuses its saved work for free and repeats the step that
failed.

## Part 3. Keep the setup working

### Update the code

```powershell
Set-Location "$env:USERPROFILE\GitHub\gld-ai-agent"
git pull --ff-only origin harmonization-2
python -m pip install -r Codes\readiness\requirements.txt pywin32
```

The pull gets the latest code. The pip command adds any new package, because
`harmonization` does not install packages. With GitHub Desktop, select **Fetch
origin**, then **Pull origin**, and then type the pip command.

Keep your own files out of the repository folder. If you changed a file of the
repository, the pull can stop.

Read the new entries at the top of `CHANGELOG.md`. They say in plain words
what changed. An entry also says when a change makes `harmonization` ask the
resume question.

The resume question comes after a change since you stopped: a new or
removed file in `Doc\Questionnaires`, a new prep run, a label change or a
code update. The screen names the change exactly and counts your decided
cards. Then it asks `Continue from <variable> with your saved work?` and
`Type yes to continue, or fresh to run the finds and fills again
(billable):`. A yes is free: the run keeps the decided cards and checks
them again on the new inputs. A card whose numbers change shows again for
your decision. `fresh` runs the changed agents again, and that is billable.
Any other answer stops the run before the first billable step, and the run
keeps the saved work.

The short commands keep working after a pull. Run
`python Codes\remote\setup_shortcuts.py` again only after you move the
repository folder or install a new Python.

### Change a setting

To change a setting, type the setup command again in the repository folder.
Press Enter to keep each value that is correct. Type `no` at question 7 again.

```powershell
Set-Location "$env:USERPROFILE\GitHub\gld-ai-agent"
python Codes\readiness\run_harmonization_prep.py --configure
```

Two settings have no setup question: `MAIFACTORY_BASE_URL` and `WB_AUTH_ENV`.
Add one to `config.json` by hand only if IT gave you a value for it. Follow
the rules for a hand edit in step 6. This example is a Desktop file with
`WB_AUTH_ENV`. Its Stata path is an invented example.

```json
{
  "WB_TEAM_NAME": "<your team name>",
  "STATA_EXE": "C:\\Program Files\\Stata18\\StataMP-64.exe",
  "MAIFACTORY_MODEL": "gpt-5.6-sol",
  "WB_AUTH_METHOD": "desktop",
  "WB_AUTH_ENV": "<the environment name from IT>"
}
```

After a hand edit, do check 2 of step 9. It shows whether the tools still read
the file. A later run of the setup command keeps the settings that you added
by hand.

The file can also hold `MAI_TEAM_NAME`, `MAIFACTORY_API`, `MAIFACTORY_STATE`
and `GLD_USAGE_LEDGER`. The first run does not need them.

### Troubleshooting

Find the message in the table for its kind of problem. Text in angle brackets,
such as `<path>`, changes from run to run. Many screen lines start with a
status mark. The mark depends on the window, so the tables leave it out.

#### Python, packages and the short commands

| You see | Cause | Fix |
|---|---|---|
| `'python' is not recognized ...`, or `Python was not found; run without arguments to install from the Microsoft Store ...` | Python is not installed, or Windows has only the Store alias of Python. | Install Python from the software center, or use `py -3` (step 3). |
| `The term 'harmonization' is not recognized as the name of a cmdlet, function, script file, or operable program.` In PowerShell 7: `... is not recognized as a name of a cmdlet, function, script file, or executable program.` | The window was open before step 8, or step 8 did not run. | Open a new window. If the message stays, do step 8 again in the repository folder. |
| `can't open file '<path>': [Errno 2] No such file or directory`, after a short command | The repository folder moved after step 8. The launcher still holds the old path. | Do step 8 again in the new repository folder. |
| `can't open file '<path>': [Errno 2] No such file or directory`, after a `python Codes\...` command | The window is not in the repository folder. | Go to the repository folder (step 4). Then type the command again. |
| `pip could not install <names> (exit <n>). Install them by hand and run again.` | pip cannot reach the package index. | Type the commands of step 5. If pip still fails, ask IT how to reach the World Bank package index. |
| `packages installed but still not importable: <names>. Open a fresh terminal and run again.` | The running Python did not see the new packages. | Open a new window and type the command again. |
| `ModuleNotFoundError: No module named '<name>'` | A package is missing from the Python of the launchers. `harmonization` does not install packages. If the name is `wb_auth` or `gld_settings`, you typed a check of step 7 or step 9 outside the repository folder. | Do step 5 with the Python of the launchers. `Get-Content "$env:LOCALAPPDATA\Microsoft\WindowsApps\harmonization.bat"` shows its path. In PowerShell, type that path with `&` in front, for example `& "<path>\python.exe" -m pip install -r Codes\readiness\requirements.txt pywin32`. For `wb_auth` or `gld_settings`, go to the repository folder (step 4). Then type the check again. |
| `... is installed in '...' which is not on PATH` | pip installed a program into a folder that is not on the PATH. | No fix is necessary. The tools do not run those programs. |
| `harmonization-readiness is now a part of harmonization-prep. Nothing ran.` | You typed the old command. It prints this notice and runs nothing. | Type the command in the second line of the notice. It is `harmonization-prep` with the same arguments. |

#### Settings and sign-in

| You see | Cause | Fix |
|---|---|---|
| `The model connection is not set up on this machine. Run harmonization-readiness --configure.` or `WB_TEAM_NAME is not set, so no model call was made; ...` | The tools find no team name. `config.json` has no `WB_TEAM_NAME`, or the file is not valid JSON. | Do step 6 and type the team name. Both messages name the old command, which only prints a notice. Use step 6 in its place. |
| `The App sign-in cannot start: <problems>. No model call was made. ...` | You chose App, and something is missing. The next four rows explain each problem. The run stops before its first billable step. | Correct each problem, or answer `d` for Desktop. |
| `the credentials file <path> cannot be read (FileNotFoundError)` | No file has that name. The name can have a hidden `.txt` at the end. | Show the file name extensions in File Explorer, and rename the file to `credentials.env`. |
| `AZURE_CLIENT_SECRET is missing` (or `AZURE_TENANT_ID`, `AZURE_CLIENT_ID`) | The line is not in the file, or the name has a spelling mistake. | Add the line `NAME=value` to `credentials.env`. |
| `WB_AUTH_SCOPE is not set` | Setup question 6 got no answer. A token scope in `credentials.env` has no effect. | Type the setup command, and type the token scope at question 6. |
| `the azure-identity package is not installed (pip install azure-identity)` | The package is missing. | Type `python -m pip install azure-identity`. |
| `The credentials file is inside a OneDrive folder. It can be committed or synced. Move it to <path>.` | The file is in a OneDrive folder or in a git folder. The warning shows at each sign-in question, also before a Desktop answer. The run goes on. | Move the file to the path in the message. Then type the setup command, and type that path at question 5. |
| `the App sign-in failed (<class>), so no model call was made. ...` | The laptop is outside the World Bank network or on the VPN. Or a value in `credentials.env` or the token scope is wrong. | Connect the laptop to the World Bank network in the office. Compare the values with your access details. Or answer `d` for Desktop. |
| The screen shows a line with `the itsai package is not installed`. In doc-review, the line starts with `ERROR: the classifier failed; nothing was filed:`, and `doc-review exited with code 3.` comes after it. In the data prep agent, in the doc prep agent and in the other chats, the line starts with `company access failed:`. | You chose Desktop, and `itsai` is not in this Python. A run finds this at the first step that signs in to the gateway. | Ask IT to install `itsai` into the Python of the launchers, or use App. |
| `the bank sign-in failed (<class>: <text>). Check that you are on the bank network and that WB_AUTH_ENV ('DEV_DESKTOP') is an environment DesktopToken accepts.` | The Desktop sign-in failed. | Make sure that the laptop is on the World Bank network. If you set `WB_AUTH_ENV`, check its value with IT. |
| `The sign-in question got no a or d, so no model call was made.` | Three answers were not `a` or `d`. The answer `y` does not count. | Type the command again. Then type `a` or `d`, or press Enter. |
| `WB_AUTH_METHOD must be app or desktop, so no model call was made; ...` | The setting holds a different word. | Type the setup command, and type `app` or `desktop` at question 4. |
| `MAIFACTORY_BASE_URL was refused and no model call was made: ...` | The gateway address is not an `https` address on `worldbank.org`. | Remove `MAIFACTORY_BASE_URL` from `config.json` to use the default, or type the address that IT gave you. |
| `Reason: the find stopped with CompanyAuthError.` in `harmonization` | The cause is a sign-in problem or a missing team name. This screen names only the kind of error. | Do the checks of step 7 and step 9. If they pass, run `harmonization-prep` with the same sign-in. Its DOCUMENTS step shows the full reason. |

#### The survey folder and Stata

| You see | Cause | Fix |
|---|---|---|
| `not a folder: <path>` | The path is wrong, or it ends with a backslash. | Copy the path from the address bar of File Explorer, and put it in quotes. Remove a backslash at the end of the path. |
| `<script>.py: error: unrecognized arguments: <part of the path>`. The script is `run_harmonization_prep` or `harmonize`. | The path has spaces and no quotes. | Put the path in quotes. |
| `The survey folder <path> does not exist.` and `Check the path and the quotes. Nothing ran.` | `harmonization` got a wrong path. | Copy the path from the address bar of File Explorer, and put it in quotes. |
| `No raw *_M folder found in <path>` or `No harmonized *_A_GLD folder found in <path>` | The path is not the survey folder, or a folder is missing, or a folder name does not follow the pattern. | Give the survey folder. Make the harmonized folder. Correct the names. The run can leave a `Work` folder with empty subfolders in the folder that you gave. You can delete it. |
| `conversion: Stata was not found. Point STATA_EXE at your Stata executable, for example:` | `STATA_EXE` is not set. A run does not look for Stata. Only the setup command looks for it. | Type the setup command, and give the Stata path at question 2. |
| `conversion: STATA_EXE points at <path>, which does not exist` | The Stata path is wrong, or it has quotes. | Type `(Get-ChildItem "C:\Program Files\Stata*\Stata*.exe").FullName` to find your Stata. Then give that path, without quotes, at setup question 2. |
| `Stata saved no assembled dataset.` in `harmonization-prep` | ASSEMBLY did not save its dataset. A wrong Stata path is the usual cause. | Do check 2 of step 9. If the Stata path is wrong, give the correct path at setup question 2. Then run `harmonization-prep` again. |
| `No ReadMe. Write Where is this data from - ReadMe.txt and put it in Doc/Technical. Nothing is filed until it is there.` | The ReadMe file is missing. | Write the ReadMe file, put it in `Doc\Technical`, and run `harmonization-prep` again. |
| `the Nesstar converter is not installed; run: pip install "nesstar-converter>=1.0.7,<2", then run this step again` | The survey has a `.Nesstar` file. | Type the Nesstar command of step 5. |
| `Run: pip install pywin32, then run this again. Or save them by hand.` | Old Office files (`.doc`, `.xls` or `.ppt`) wait for doc-review, and `pywin32` is missing. | Type `python -m pip install pywin32`, or save the files in a newer format by hand. |
| `NOT READY for harmonization` and numbered open items | The run did not finish a step, or a check found a problem. | Read each open item and close it. Then run `harmonization-prep` again. |
| `There is no assembled dataset to confirm, so nothing was saved.` | `harmonization` found no assembled dataset. | Run `harmonization-prep` until its verdict says `READY for harmonization`. |
| `The assembled dataset <path> is missing. Run harmonization-prep on this survey first.` | Prep made the assembled dataset, but the file `assembled.dta` is not in its folder now. | Run `harmonization-prep` again until its verdict says `READY for harmonization`. |
| `Long paths are off in Windows on this machine. The run works through a short drive letter, and the files stay in <path>.` | A Windows setting causes it. The run goes on. | No fix is necessary. |

#### Gateway faults during a run

| You see | Cause | Fix |
|---|---|---|
| `The <agent> <step> stopped: the gateway gave HTTP 429. Run the command again to retry it.`, for example `The DEM find stopped: the gateway gave HTTP 429. Run the command again to retry it.` A rare form starts with `The run stopped:`. The fault can also be `HTTP 500`, `HTTP 502`, `HTTP 503`, `HTTP 504`, `a timeout` or `a connection error`. | 429 means too many model calls in a short time. `HTTP 500` to `HTTP 504` mean a fault on the gateway. A timeout comes from the network or the gateway; the program itself sets no time limit on a model call (since 2026-10-08). A connection error means a network fault. | Wait a few minutes. Then type the same command again. |
| `ERROR: the classifier failed; nothing was filed: transport failure after 3 attempt(s): ...` | Doc-review got one of these faults on all 3 tries. | Run `harmonization-prep` again later. |
| `[error] <class>: <text>` and `If this is a 401, the bank token has expired - restart the chat to sign in again.` | One chat answer failed. | Type the question again. If it fails again, end the chat and type the command again. Press Enter in the empty chat box to end the chat. |
| `NotFoundError: Error code: 404 ...` | The gateway does not serve the model name in `MAIFACTORY_MODEL`. | Ask IT for the model name, and type it at setup question 3. |
| `REFUSED: cost guard: <n> files would be sent to the model, but cost.max_files_per_run is 50. ...` | More than 50 documents wait for doc-review. The `harmonization-prep` run has no setting that raises this limit. | Report it to the maintainer of the repository. The message also offers to split the folder into smaller runs. |
| Ctrl+C does not stop `harmonization`. | `harmonization` keeps Ctrl+C for copying text. | Press Ctrl+Break. |
