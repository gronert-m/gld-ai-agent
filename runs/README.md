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

A requested run can LOOK but cannot SAY YES: it runs with no keyboard,
so every consent question answers itself "no", by design. Actions
still need a person at the running machine.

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
laptop. Actions and billable steps still need a person there; a
remote run only looks and reports.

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

## Reading the laptop's logs from the Mac

In a normal tick the laptop pushes three logs. Under `--status-only`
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
