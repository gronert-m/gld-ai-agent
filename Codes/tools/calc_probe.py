"""A free probe of the calculation tool on one dataset.

    python Codes/tools/calc_probe.py "<path to assembled.dta>"

The probe runs one small calculation (the number of rows and the sum of
one number column) through the real Calculator, with the settings of the
card talk: no time limit, a check every 40 seconds and the stall check. It
prints every step of the calculation process with its seconds. If the
process stalls, it prints the last stack dump: code places only. Before
that, it times a plain Python start with the same imports and the same
read, two times: with the full environment and with the small environment
of the calculation process.

The probe sends no request to a model and uses no network. It prints
counts and seconds only, never a value of the data. It ends itself after
10 minutes. Its scratch folder and log are temporary and go at the end.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import calc  # noqa: E402

PROBE_SECONDS = 600
PLAIN_SECONDS = 180
CHECK_SECONDS = 40
# The calculation. It prints two counts: the rows, and the number columns.
CODE = ('numbers = df.select_dtypes("number")\n'
        'total = numbers.iloc[:, 0].sum() if numbers.shape[1] else 0\n'
        'print(len(df), numbers.shape[1])')
# A plain Python start: the same imports and the same read. It prints
# seconds and counts only.
PLAIN = r'''
import json, sys, time
began = time.monotonic()
import numpy
import pandas
import pyreadstat
imports = time.monotonic() - began
path = sys.argv[1]
suffix = path.lower().rsplit(".", 1)[-1]
started = time.monotonic()
if suffix == "dta":
    df, meta = pyreadstat.read_dta(path, apply_value_formats=False)
elif suffix == "sav":
    df, meta = pyreadstat.read_sav(path, apply_value_formats=False)
else:
    df = pandas.read_csv(path)
print(json.dumps({"imports": imports, "read": time.monotonic() - started,
                  "rows": int(df.shape[0]), "columns": int(df.shape[1])}))
'''


def plain(name: str, dataset: Path, env: dict | None, seconds: float) -> None:
    """Time a plain Python start and print one line."""
    began = time.monotonic()
    try:
        done = subprocess.run([sys.executable, "-B", "-c", PLAIN,
                               str(dataset)], env=env, capture_output=True,
                              text=True, timeout=max(1.0, seconds),
                              stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        print(f"{name}: no answer after {time.monotonic() - began:.0f} s")
        return
    try:
        info = json.loads(done.stdout.strip().splitlines()[-1])
        print(f"{name}: imports {info['imports']:.1f} s, read "
              f"{info['read']:.1f} s ({info['rows']:,} rows, "
              f"{info['columns']:,} columns)")
    except (ValueError, IndexError, KeyError, TypeError):
        last = (done.stderr.strip().splitlines() or ["no message"])[-1]
        print(f"{name}: failed (exit {done.returncode}): {last[:200]}")


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__.strip().splitlines()[2].strip())
        return 2
    dataset = Path(argv[1]).expanduser().resolve()
    if not dataset.is_file():
        print(f"probe: no file at {dataset}")
        return 2
    deadline = time.monotonic() + PROBE_SECONDS
    print(f"probe: Python {sys.version.split()[0]} on {sys.platform}. No "
          f"request is sent. Only counts and seconds show.")
    plain("plain python", dataset, None, PLAIN_SECONDS)
    plain("plain python, small environment", dataset, calc._child_env(),
          PLAIN_SECONDS)
    work = Path(tempfile.mkdtemp(prefix="calc_probe_"))
    try:
        tool = calc.Calculator(dataset.parent, scratch=work / "scratch",
                               log_dir=work / "log", dataset=dataset,
                               show=print, person=False,
                               check_seconds=CHECK_SECONDS)
        seen = {"pending": None, "live": None, "shown": 0}
        start = tool._start

        def capture(*args, **kwargs):
            pending = start(*args, **kwargs)
            seen["pending"] = pending
            seen["live"] = pending["live"]
            return pending

        def show_steps(*_args) -> None:
            phases = (seen["live"] or {}).get("phases") or []
            for info in phases[seen["shown"]:]:
                extra = "".join(f", {name} {info[name]:,}" for name in
                                ("rows", "columns") if name in info)
                if "read" in info:
                    extra += f", read {info['read']:.1f} s"
                print(f"  step: {info['phase']} at {info['seconds']:.1f} s"
                      f"{extra}")
            seen["shown"] = len(phases)

        tool._start = capture
        print(f"calculation: started on {dataset.name}, ends itself after "
              f"{PROBE_SECONDS // 60} minutes.")
        began = time.monotonic()
        answer = tool.call({"code": CODE}, progress=show_steps,
                           cancelled=lambda: time.monotonic() > deadline)
        show_steps()
        took = time.monotonic() - began
        if answer.status == "stalled":
            print(answer.text)
            tool.stop("agent")
        elif answer.status == "cancelled":
            print(f"calculation: no result after {took:.0f} s. The probe "
                  f"stopped it.")
            result = (seen["pending"] or {}).get("box", {}).get("result") or {}
            if result.get("stack"):
                print(calc.TEXTS["stack"])
                print(result["stack"])
        print(f"calculation: {answer.status} after {took:.1f} s")
        return 0 if answer.status == "ok" else 1
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
