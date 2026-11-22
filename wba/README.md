# wba - a general-purpose agent for any folder

The general sibling of the GLD readiness chat. Point it at any folder and
talk to it: it can read and search files, open folders in Explorer, write
and edit files, move and copy them, and run commands - pipelines, Stata,
Python, anything you confirm.

```
wba.bat "C:\path\to\any\folder"
```

To type `wba "C:\path\to\any\folder"` in any window, run the shortcut
setup once (`Codes\remote\setup_shortcuts.py`). It writes `wba.bat` into
`%LOCALAPPDATA%\Microsoft\WindowsApps`, with the full Python path.

It reuses the readiness engine in `Codes\readiness` (the bank sign-in, the
gateway transports, the styling, the daily token ledger), so the setup is
the same: run the readiness `--configure` interview once and wba works too.
At each launch it asks which sign-in to use, App or Desktop, as
harmonization-prep does. `--sign-in app` or `--sign-in desktop` answers
with no prompt. The bank gateway is its only model route. Without `WB_TEAM_NAME` it stops
before it builds a client, says one sentence that points to
`Codes\readiness\SETUP.md`, and sends nothing. `--provider company` is
still accepted, because it names that one route; any other provider is
refused.

## The rules it lives by

- **Confined**: its file tools only see the folder you launched it in. The
  two exceptions are `run_command` (below) and `gld_folder_rules`, which
  reads one fixed reference file that ships with the agent.
- **Gated**: every write, move, copy, and command runs only after you type
  `yes` into a red confirmation box showing exactly what will happen. A
  calculation (`run_calculation`, below) asks nothing, because it writes
  only into `.wba\calc_scratch`.
- **Nothing destroyed**: overwrites are backed up to `.wba\backups` first,
  moves and copies refuse existing targets, and there is no delete tool.
- **Recorded**: every action lands in `.wba\actions.json` in the workspace.
- **Injection-aware**: file contents and command output are data, not
  instructions; it flags text that tries to order it around.
- **GLD-aware on request**: it carries no GLD knowledge of its own. Three
  read-only reference tools hand it the knowledge when it asks:
  `gld_folder_rules` renders the GLD Folder and File System rules (the GFFS)
  straight from the frozen contract in `Environment Prepping`, the survey
  folder tree, what each folder holds, and how files are named;
  `gld_skill` returns any of the GLD skills under `skills/`, the written
  procedure for one kind of task, or the list of them; `gld_contract`
  returns any frozen contract file as written (the document taxonomy, the
  classification versions, the languages, and the rest). When the workspace
  looks like GLD survey material (a folder named like `GEO_2024_LFS`,
  `..._V01_M`, or `..._V01_M_V01_A_GLD` at, in, or just above it), the
  system text tells it to call the folder rules before it places, judges,
  or names a file. The classifier and the unfile step read the same
  contract, so the agent and the pipeline never disagree on the rules.
- **Reads documents and data properly**: the readiness chat's readers are
  reused as they are. `read_document` extracts the text of a PDF with every
  page numbered and a page range on request, a Word file, or a text file;
  `search_document` finds a phrase and says which page; `describe_dataset`,
  `value_shapes`, `profile_dataset`, `variable_profile`, `tabulate_column`,
  `preview_rows` and `compare_datasets` open a dataset without changing it. All of them are
  confined to the workspace and capped. `describe_dataset` (the header:
  names, storage types, labels, value labels) and `value_shapes` (every
  letter as A and every digit as 9, with counts) send no data value.
  Other tools do send values. `preview_rows` sends the first rows of a
  dataset with actual values, at most 15 rows and 25 columns: the sneak
  peek at real rows. `tabulate_column` sends a column's values with their
  counts. `profile_dataset` and `compare_datasets` send the
  smallest, largest, mean and median of a column. `variable_profile` sends
  what the profile workbook of harmonization-prep holds for one .dta: each variable's mean,
  smallest and largest value, and the codes of each categorical variable
  with their counts. `read_document` sends a
  plain-text file as it is and `search_document` sends the text around
  each match, so on a .csv, .tsv or .txt dataset they send its rows.
  `read_document` also sends the rows of an .asc dataset.
  `read_file` sends any file's raw text, a dataset included,
  `run_command` sends what a confirmed command prints, and
  `run_calculation` sends what a short Python calculation prints.
- **Borrows the pipeline's free tools**: `survey_board` gives one row per
  survey when the workspace holds many surveys; `file_hash` gives the same
  checksum as Get-FileHash; `read_run_log`, `read_proposals` and
  `diff_reports` read a survey's own record when the workspace holds one
  `Work\harmonization-readiness\metadata` folder. From the prep chat it
  borrows `read_classification`, `read_assembly_plan`, `describe_datasets`,
  `measure_key`, `explain_duplicates` and `compare_columns`: they read the
  classification and the assembly plan and measure keys with counts and
  types only, and a key column must still be a sampling or household
  identifier. The three tools that change the assembly plan stay in the
  prep chat. `read_pipeline_file` and `search_pipeline` read the
  pipeline's own code and documents, wba's included, and never change
  them.
- **Merges PDFs, behind the gate**: `merge_pdfs` joins PDFs in the order
  given into one new file, with each source as a bookmark and its page range
  in the reply. It never overwrites, never touches the sources, and waits
  for the typed yes like every other write.
- **Changes the pipeline's code by pull request, when you ask**: the same
  eight tools as the prep agent. `start_code_change` makes a working copy
  outside this checkout and outside the workspace, on a new branch
  `agent/<name>`. The editing tools work only in that copy. They and
  `run_code_tests` ask nothing. `run_code_tests` runs the agent's code with
  your rights, so that code can change any file you can change, the running
  checkout too, and it can read the saved GitHub sign-in (SECURITY.md,
  section 3d). `propose_code_change` opens a pull request after a
  typed yes. `merge_code_change` merges it on GitHub into the branch you
  name, after it tests the merged code, and only when you type that branch
  name. `main` is refused. Then click Pull origin in GitHub Desktop. The
  details are in Codes/readiness/README.md, "Changing the pipeline's code".

## Tool packs

Extra capabilities live in `Codes/tools` and mount by themselves:

```
wba.bat "C:\path\to\any\folder"
```

That is the whole command. The three tool packs from `Codes\tools` mount
by themselves, so there is no flag to remember:

- the three read-only GLD audits: the folder and do-file checks, the
  variable-coding trace, and the ISIC/ISCO code-shape sweep. The sweep
  (`analyze_gld_classification`) sends the codes of a column that match no
  code list, with their counts;
- `convert_nesstar_to_dta`, which turns a `.Nesstar` container into one Stata
  file per dataset. It writes, so it goes through the same red confirmation
  box as every other write here, and it needs
  `pip install "nesstar-converter>=1.0.7,<2"`. Every conversion also writes a
  re-runnable script into the raw folder's `Programs\` and, when the folder
  follows the GLD layout, a report and two receipts under
  `Work\harmonization-readiness\metadata`. Point wba at the survey container
  or higher, not at the `_V01_M` folder, or the receipts have nowhere to go
  and the report says they were skipped;
- `run_calculation`, a short read-only Python calculation on one data file
  of the workspace. It sends what the code prints, at most 6,000 bytes per
  call, so it can send any value or row of that file. A calculation runs at
  once, with no question, and the agent does not ask you first. One dim
  line names each run. Code that writes or reads another file of the
  workspace also runs with no question: it writes into `.wba\calc_scratch`
  only, and `read_data(path)` loads another data file of the workspace. The
  guard still blocks a write outside `.wba\calc_scratch`, a read outside
  the workspace, another program, the network and native code. A run has
  no time limit. A line shows every 40 seconds while it runs. If a run
  stalls, the agent ends it with `stop_calculation`. At most 5 run in one
  message, and each call goes into `.wba\calc_log.jsonl` and
  `.wba\calc_log.md`. The log keeps the answer "not asked" for code that
  writes or reads another file.

Nothing a pack adds costs anything until it is called, and the audits change
nothing. Two switches narrow it: `--pack gld` mounts only that one (the
names are `gld`, `nesstar` and `calc`), and `--no-packs` mounts none.

## What run_command can reach (read this before using it)

The read/write/move/copy tools are confined to the workspace folder. **`run_command` is not.** A shell command is a shell command: once you type `yes`, it runs with your account's full reach, exactly as if you had typed it into PowerShell yourself. It can read files outside the workspace, and it inherits your environment, so a confirmed command like `printenv` would print your environment variables into the chat.

This is by design, not a hole: a general command runner that could only touch one folder would be useless for running pipelines that read shared drives or call system tools. The control is you. **Read the command in the red box before typing yes**, the way you would read any command before pasting it into a terminal. The box now shows the exact command including line breaks, so a second command cannot hide on a line you cannot see.

Everything `run_command` does is recorded in `.wba\actions.json`, and the child gets no keyboard input, a bounded output buffer, and a timeout that kills the whole process tree.

## Example session

```
wba> what is in this folder?
wba> run the readiness pipeline on GEO_2024_LFS
wba> write a stata do-file that tabulates marital status, save as tab_marital.do
wba> move the old report into archive/
wba> open the data folder
```

Type `usage` to see the tokens of the day. Press Enter on an empty message
to end the chat. The end sends no request and shows the token line.
