# Brief: 20260915-170117-setup-diagnostics

setup-diagnostics on gld-ai-agent: FAILED with exit code 1 on PCACL-9BKHST3.
Started 2026-09-15 17:02 UTC, took 7s.

## Error
First error line from the console:
    Registration was accepted, but verification failed: StopAtDurationEnd is not false; Enabled is not true; Enabled is not true; RunLevel is not LeastPrivilege

## Watcher log for this run
All 19 line(s) of watcher.log, the watcher's own record of this run:
```
2026-09-15T13:02:02-04:00 === tick start ===
2026-09-15T13:02:08-04:00 git pull: Updating 2fc4f26..9eca01c
2026-09-15T13:02:08-04:00 git pull: Fast-forward
2026-09-15T13:02:08-04:00 git pull:  runs/requests/20260915-170117-setup-diagnostics.json | 10 ++++++++++
2026-09-15T13:02:08-04:00 git pull:  1 file changed, 10 insertions(+)
2026-09-15T13:02:08-04:00 git pull:  create mode 100644 runs/requests/20260915-170117-setup-diagnostics.json
2026-09-15T13:02:08-04:00 git pull: From https://github.com/gronert-m/gld-ai-agent
2026-09-15T13:02:08-04:00 git pull:    2fc4f26..9eca01c  harmonization-prep -> origin/harmonization-prep
2026-09-15T13:02:09-04:00 running 20260915-170117-setup-diagnostics ...
2026-09-15T13:02:10-04:00 git rev-list: 0
2026-09-15T13:02:11-04:00 git commit: [harmonization-prep 0c9d574] Run progress: 20260915-170117-setup-diagnostics
2026-09-15T13:02:11-04:00 git commit:  3 files changed, 29 insertions(+)
2026-09-15T13:02:11-04:00 git commit:  create mode 100644 runs/results/20260915-170117-setup-diagnostics/console.log
2026-09-15T13:02:11-04:00 git commit:  create mode 100644 runs/results/20260915-170117-setup-diagnostics/status.json
2026-09-15T13:02:11-04:00 git commit:  create mode 100644 runs/results/20260915-170117-setup-diagnostics/watcher.log
2026-09-15T13:02:17-04:00 git push: git exceeded 5s; delivery is pending
2026-09-15T13:02:17-04:00 git push exited 124
2026-09-15T13:02:17-04:00 progress is saved locally; upload will be retried.
2026-09-15T13:02:17-04:00   exit 1
```
