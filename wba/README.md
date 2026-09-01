# wba - a general-purpose agent for any folder

The general sibling of the GLD readiness chat. Point it at any folder and
talk to it: it can read and search files, open folders in Explorer, write
and edit files, move and copy them, and run commands - pipelines, Stata,
Python, anything you confirm.

```
wba.bat "C:\path\to\any\folder"
```

It reuses the readiness engine in `Codes\readiness` (the bank sign-in, the
gateway transports, the styling, the daily token ledger), so the setup is
the same: run the readiness `--configure` interview once and wba works too.

## The rules it lives by

- **Confined**: it only sees the folder you launched it in.
- **Gated**: every write, move, copy, and command runs only after you type
  `yes` into a red confirmation box showing exactly what will happen.
- **Nothing destroyed**: overwrites are backed up to `.wba\backups` first,
  moves and copies refuse existing targets, and there is no delete tool.
- **Recorded**: every action lands in `.wba\actions.json` in the workspace.
- **Injection-aware**: file contents and command output are data, not
  instructions; it flags text that tries to order it around.

## Example session

```
wba> what is in this folder?
wba> run the readiness pipeline on GEO_2024_LFS with --convert
wba> write a stata do-file that tabulates marital status, save as tab_marital.do
wba> move the old report into archive/
wba> open the data folder
```
