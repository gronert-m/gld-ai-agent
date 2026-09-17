# Remote runs

This folder is the mailbox between machines.

- **requests/** — one file per asked-for run, written by
  `Codes/remote/request_run.py` on the asking machine (usually the
  MacBook), then pushed.
- **results/** — one folder per finished run, written by
  `Codes/remote/watch_and_run.py` on the running machine (usually the
  work laptop), then pushed back. It holds the full console output
  (`console.log`), a small `status.json` (exit code, machine, times),
  and copies of the run's own reports under `artifacts/`.

A requested run has no keyboard. Interactive questions receive no
answer. Billable label or relationship-classification steps run only when the
request explicitly records that consent with `--allow-billable`.
Workbook changes require a separate `--allow-file-change` entry matching each
requested change; paid-step consent alone does not authorize them.

The results carry survey METADATA (file names, variable names, counts,
verdicts) into this private repository. They never carry the data
itself. Run the watcher with `--status-only` to keep the console
output, the reports, and `watcher.log` on the laptop. The laptop still
pushes `status.json` and the machine log. The machine log holds the
request ids and the refusal texts, and a refusal text can name a
survey path.

## From a chat

The intended way to use this mailbox: tell the chat agent on the Mac
"run harmonization-readiness on <survey>". The agent writes the
request, pushes it, watches GitHub in the background, and reads the
result back when the laptop answers. The person types nothing on the
laptop. The request records any explicit consent for billable steps.

## Requesting a fresh prep run with label application

This example is entered on the asking machine; the survey path is on the laptop:

```sh
python3 Codes/remote/request_run.py 'C:\path\to\GEO_2024_LFS' \
  --command harmonization-prep \
  --arg=--fresh-workbook --allow-file-change fresh-workbook \
  --arg=--labels-live --allow-billable labels \
  --arg=--apply-proposed-labels --allow-file-change apply-proposed-labels \
  --arg=--classify-live --allow-billable classification \
  --arg=--no-chat
```

The request stores `file_changes_ok: ["fresh-workbook", "apply-proposed-labels"]`
separately from `billable_ok: ["labels", "classification"]`. Each flag needs its
own matching entry, and workbook-change consent is accepted only for
`harmonization-prep`. The watcher copies this consent into the returned status.
`--force` only overrides the readiness gate; it supplies none of these consents.

Default prep classifies the relationships and stops for a human decision about
assembly. The returned artifacts include `relationship-classification.json`,
`.md` and `relationship-classification-journal.json`; earlier assembly and matching
reports are excluded. `classified` and `needs_review` describe classification
outcomes, not saved datasets or approved GLD mappings. The brief counts datasets
and relationships only for valid classification outcomes.

The classification report starts with the dataset inventory, then its overall
judgment, revised/combined-release flags, recommended master and shared-variable
issues. Any value comparisons use documented identifiers and run locally; only
aggregate counts and metadata enter the returned report. Unverified comparisons
are not reported as agreement. A master recommendation does not execute a merge
or discard another sample.

`--arg=--no-classify` skips classification without paid permission. The older
`--arg=--interpret-live --allow-billable interpretation` request remains accepted
and reaches the classification CLI alias; `--no-interpret` also skips it.
Assembly is separate: explicitly request `--arg=--assemble-live` with
`--allow-billable assembly`. This does not authorize classification. Flags for
GLD matching, Stata verification or saving assembly require `--assemble-live`,
plus their own existing paid or file-change consent where applicable. The
watcher never adds `--assemble-live` from another permission.

Fresh mode rereads the existing raw datasets and rebuilds the profiles and
workbook without carrying forward old labels, notes, approvals or custom sheets.
The old workbook remains until the replacement validates. Raw data are never
overwritten. Label application fills only empty cells, before relationship
classification (or the separately requested assembly). Exact recoveries retain `recovered (exact)` provenance; model
proposals retain `proposed (sure)` or `proposed (unsure)`, without being promoted
to human approval. `--apply-proposed-labels` requires `--labels-live`.

Explicitly requested work that cannot run because its model backend or Stata
runner is unavailable is a failed step. Requested verification that cannot fit
the remaining watcher budget also fails. Read the final board as well as the
exit code: an assembly can verify its executed joins while holding other joins
for review. Windows verification uses Stata `/e` to exit unattended.

## Watching a run before it finishes

The watcher writes the command's output to `results/<id>/console.log`
as it is printed. Standard output and errors share that file in their
observed order. Python commands print unbuffered UTF-8 text, so their
output is no longer held in memory until the whole command exits.

`status.json` exists while the command runs. It records the process ID,
last reported stage, elapsed time, console size, and when output was
last observed. The watcher attempts a GitHub progress snapshot at most
once a minute. The Mac must pull to see each snapshot. Run
`python3 Codes/remote/mailbox_status.py` to see running requests apart
from finished results. An old snapshot or a quiet console is not proof
that a command is stuck: it may be waiting for Stata, a model response,
or a file. The status shows the age of the observation.

On Windows, this reads the growing console without stopping the run:

```powershell
Get-Content 'runs\results\<id>\console.log' -Tail 40 -Wait
```

After the child exits, the watcher reports `collecting reports` while
it gathers artifacts, then writes the final status. Each completed
request is sent before the next request starts. A failed commit or
push produces a nonzero watcher exit and a delivery-pending message.
Later ticks retry saved results even when there are no new requests;
they do not rerun the analysis to resend its output.

Progress uploads never pull or rebase while a child is using the code.
If the independent diagnostic task pushes meanwhile, the watcher can
fetch the remote commit and publish a merge made entirely as Git objects.
It accepts only regular files under `runs/diagnostics/` (or an empty net
diff after temporary diagnostics are deleted), checks the resulting tree,
and leaves the live checkout, index, and open console files unchanged.
The local branch joins that published history after the command finishes.

Incoming code, configuration, pipeline requests or result changes wait
until the child exits. Local diagnostic conflicts, unsupported Git
`merge-tree --write-tree`, timeouts, and another concurrent push also defer
publication safely; later observations retry without rerunning the pipeline.
No merge-abort or index-lock cleanup is needed for these object-only merges.
Git calls have time limits so an unavailable connection cannot wait forever.

An interrupted watcher leaves partial console output and its last
valid status. A later tick checks the recorded processes before
starting anything else. If they are gone, it records an interrupted
result and retains the output; it does not automatically restart a
possibly billable run. If a process is alive or cannot be checked,
new work waits for inspection. Under `--status-only`, console and
stage/output details stay local; only status progress is published.

These changes apply to newly started watchers. An already-running
watcher continues using the code it loaded at startup.

## Checking Windows output aliases

The fixed `verify-folder-alias` command checks the temporary drive feature
without rerunning prep or calling a model. Give it a survey with an existing
Work folder. It writes synthetic Python and Stata sentinel files in its own
temporary directory, using an original path longer than 260 characters.
It then checks mailbox report copying with a fresh alias and removes its
scratch files and owned mappings. It does not read survey observations.

Deploy the command first and let a watcher tick finish before requesting it;
the command allowlist is loaded before the tick pulls new code. The result's
console records the path lengths and each check. Temporary requests and
results can be removed after retrieval, but their Git history remains.

## Checking a running pipeline without copying PowerShell commands

The separate **GLD diagnostics** task can answer while the normal watcher
waits for prep. It reads requests through GitHub's API, runs one bounded
snapshot per tick, and returns the answer through the same API. It never
pulls, rebases, or changes the checkout used by the pipeline. It has its
own lock, so the normal watcher's lock does not block it.

After this code reaches the branch the laptop pulls, let a watcher tick
pull it and finish before asking for setup. The allowlist is loaded when
the watcher starts, so a setup request arriving with the first code pull
could be refused by the older process. An existing `set-watch-interval`
request with `--arg=--check` can provide that first round trip; wait for
its returned result, then send setup for a later tick.

Install the task once through the existing mailbox. From a Mac checkout
on the branch the laptop pulls:

```sh
python3 Codes/remote/request_run.py 'C:\Users\wb510859\GitHub\gld-ai-agent' --command setup-diagnostics
```

The old watcher processes that setup request after any active pipeline
finishes. An already-running watcher cannot install a listener it has
not loaded yet. Setup verifies the new task's executable, repository,
current user, one-minute schedule, and three-minute execution limit by
reading the registered definition back. It preserves battery and wake
settings. Windows must permit that user's task registration; setup
returns an error if registration or verification fails. To verify an
existing installation without changing it, add `--arg=--check`.

Once installed, the agent on the Mac can request and retrieve a check:

```sh
python3 Codes/remote/request_diagnostic.py --branch harmonization-prep --machine PCACL-9BKHST3 --run-id 20260915-140500-harmonization-prep
```

The machine name must match the Windows laptop. The explicit branch
matters when the Mac is working on a feature branch. Both tools use
existing local GitHub credentials, without requesting a password or
putting credentials in mailbox files. The channel requires write access
to a private repository and checks that its branch exists.

A snapshot returns two process samples, 20 seconds apart, with process
creation times, cumulative CPU, and memory; the GLD watcher task state;
Git status; and short log tails. With a run ID, it also reads that run's
status and console tail and checks timestamps of a few known metadata
reports. It does not read survey observations, run Stata or model calls,
stop processes, or accept arbitrary shell commands. Process attribution
can be incomplete for launches that contain only relative paths. Quiet
CPU or logs alone do not establish a hang. A nonzero diagnostic exit
means that one of these checks failed, not that the pipeline failed.

A console tail contains only output already written to disk. Older
watchers hold pipeline output in memory until the pipeline exits; the
separate continuous-capture change in
[PR #16](https://github.com/gronert-m/gld-ai-agent/pull/16) is needed to
inspect that output before completion. Process samples and the other
diagnostics work independently of that change.

The reader waits up to two minutes by default. The laptop must be awake,
connected, and running the task under its logged-in user. A reply usually
takes up to one minute plus sampling time; it is not instantaneous.
If the wait ends first, the tool prints the diagnostic ID. Continue with
`--read <id> --machine <machine> --branch harmonization-prep`. It never
reports a missing reply as successful completion.

Diagnostic requests and replies use `diagnostics/requests/<id>.json` and
`diagnostics/results/<id>.json`. After printing an answer, the reader
deletes the request first and then the reply. If cleanup fails it says
so and returns nonzero; retry with `--cleanup <id> --machine <machine>
--branch harmonization-prep`. Requests expire after 15 minutes. Later
healthy listener ticks delete expired requests, replies, and disposable
local cache files; offline machines can delay this cleanup. A withdrawn
or expired request cannot start a new snapshot. A failed upload can
reuse the locally cached snapshot instead of sampling again.

**Deletion removes current files, not Git history.** People with access
to this repository can read diagnostic requests and answers, including
deleted versions. This is a shared mailbox, not a private or secret
channel. Normal pipeline requests and results retain their existing
retention behavior. Diagnostics can include short tails of the local
watcher and pipeline logs even when the main watcher uses `--status-only`;
requesting a diagnostic explicitly sends those bounded tails.

## Running the scheduled tasks quietly

The original task actions open a command window on each tick. After both
tasks are installed, send this maintenance request to make them run in
the background:

```sh
python3 Codes/remote/request_run.py 'C:\Users\wb510859\GitHub\gld-ai-agent' --command setup-quiet-tasks
```

As with diagnostic setup, let the watcher pull the new code and finish a
tick before sending this newly added command. The updater checks both
tasks belong to this repository and the current user. It changes only
their launch actions with `schtasks /Change /TR`, then reads them back
to verify the action and preserved settings. Windows can clear the
task's "Start in" field during this action update. A cleared repository
field is accepted for the verified quiet action because the launcher
sets the worker's working folder to that repository. It does not stop the
running tick. Subsequent ticks use the background launcher. Add
`--arg=--check` to verify without making a change.

Task Scheduler starts `pythonw.exe`, the Python executable that has no
console window. A fixed launcher starts the existing worker with a
hidden console, waits for it, and returns its exit code. Ordinary console
children such as Git and PowerShell inherit that hidden console. This
uses Windows' [console inheritance](https://learn.microsoft.com/en-us/windows/console/creation-of-a-console)
and [startup window settings](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/ns-processthreadsapi-startupinfow).
The launcher requires the existing Python installation to contain both
`python.exe` and `pythonw.exe`.

Normal watcher and per-run console logs remain available. The launcher's
own latest output is kept locally in `runs/.quiet-watcher.log` or
`runs/.quiet-diagnostics.log`, replaced at each tick and ignored by Git.
Running a command manually in a terminal still prints there normally.

## Reading the laptop's logs from the Mac

In a completed tick the laptop pushes three logs. Under `--status-only`
it pushes only the machine log. Each log answers a different question.

- `results/<id>/console.log` is the pipeline output. It shows what
  the command printed while it ran.
- `results/<id>/watcher.log` is the watcher around that run. It shows
  the tick start, the pull, and the watcher lines for that request,
  for example the exit code or a refusal. The watcher writes it before
  git add, so it never holds the output of git add, commit, or push.
  Read it when a result looks wrong.
- `watcher/<machine>.log` is the robot's running record, including
  the ticks that failed. A failed pull or a refused push leaves no
  result folder, so this file is the only record of it on the Mac. A
  failed git add, commit, or push appears only here, after a later
  push works. Read it when a request never arrives. A quiet tick (a
  clean pull and nothing to run) is not copied into it.

Pull the branch that the laptop pushes to. Today that branch is
`harmonization-prep`. Then read the logs:

```
cd ~/Downloads/gld-labelfill
git pull --ff-only origin harmonization-prep
cat runs/results/<id>/console.log
cat runs/results/<id>/watcher.log
python3 Codes/remote/mailbox_status.py --watcher 50
tail -n 50 runs/watcher/<machine>.log
```

`mailbox_status.py` shows the last 15 lines of every machine log by
default, and `--watcher N` shows the last N lines. It runs no git
command. The machine log can arrive only with a push. If the laptop
cannot push, the lines wait there in its local `runs/watcher.log`,
which git ignores.

If a push from the laptop fails and the Mac then pushes a request, a
fast-forward pull on the laptop fails. The watcher then rebases its
own unpushed commits onto the Mac's commits once, and the tick goes
on. The laptop commits only results and its machine log, and the Mac
commits requests, so the two sides change different files. If the
rebase still stops, the watcher aborts it and the tick fails. The
machine log then shows "the rebase stopped; aborting it.", and a
person must fix the laptop's branch.

A tick that ran nothing but has lines to ship makes a log-only commit
at most once in 15 minutes. The waiting lines ship with the next
commit. Results commits have no limit.

## Changing how often the laptop ticks

The watcher runs from the Windows scheduled task "GLD watcher". To
change its interval from the Mac, send the maintenance command
`set-watch-interval`. Its survey argument is the laptop's repository
folder. Then push to the branch that the laptop pulls, as for any
request:

```
python3 Codes/remote/request_run.py "C:\Users\wb510859\GitHub\gld-ai-agent" \
  --command set-watch-interval --arg=--minutes=1 --note "tick every minute"
```

The command changes the task in place with `schtasks /Change /RI`.
That call does not stop a running tick. The command then reads the
task back. Its console.log says "The watcher now runs every 1
minute(s)." only when the read-back proves the change. The console
also names the settings that can delay a tick, for example that the
task does not start while the laptop runs on battery. Send
`--arg=--check` to read the settings with no change.
