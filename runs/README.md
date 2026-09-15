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
`harmonization-readiness`. Then read the logs:

```
cd ~/Downloads/gld-labelfill
git pull --ff-only origin harmonization-readiness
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
