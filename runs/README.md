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
verdicts) into this private repository — never the data itself. Run
the watcher with `--status-only` to keep even the metadata local.

## From a chat

The intended way to use this mailbox: tell the chat agent on the Mac
"run harmonization-readiness on <survey>". The agent writes the
request, pushes it, watches GitHub in the background, and reads the
result back when the laptop answers. The person types nothing on the
laptop. Actions and billable steps still need a person there; a
remote run only looks and reports.
