#!/usr/bin/env python3
"""A stand-in for Stata that proves the promoted program reached execution.

It does not interpret Stata. It does three things a real run does, so the stage after it
is judging something real rather than a placeholder:

1. reads the promoted production program and refuses to run unless it carries the
   harmonization code the block payload declared, so assembly -> format review ->
   atomic promotion -> execution is checked end to end rather than assumed;
2. writes the execution log where ``stages._validate_stata_log`` looks for it, in one of
   four declared shapes (``clean``, ``error``, ``incomplete``, ``missing``), because a
   real Stata batch run exits 0 and reports its failures in the log;
3. writes the harmonized dataset the run's spec declares, in canonical GLD variable
   order, so the Step 3 semantic gate and Step 5 have real columns to judge.

usage: fake_stata.py PROGRAM SURVEY_ROOT RUN_SPEC_JSON
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

CLEAN_LOG = """\
  ___  ____  ____  ____  ____ (R)
 /__    /   ____/   /   ____/
___/   /   /___/   /   /___/   17.0   Copyright 1985-2021 StataCorp LLC

. do "{program}"

. * GLD harmonization program executed by the test stand-in
. save "{dataset}", replace
file {dataset} saved

.
end of do-file
"""

ERROR_LOG = """\
. do "{program}"

. gen industrycat10 = .
. replace industrycat10 = 3 if inrange(real(substr(industrycat_isic,1,2)),10,33)
variable industrycat_isic not found
r(111);

end of do-file
"""

INCOMPLETE_LOG = """\
. do "{program}"

. * the session was killed before the do-file finished
"""


def build_frame(columns: dict[str, list[object]]) -> pd.DataFrame:
    frame = pd.DataFrame(columns)
    for name in frame.columns:
        if frame[name].map(lambda value: isinstance(value, str)).any():
            frame[name] = frame[name].astype("string").fillna("")
    return frame


def main() -> int:
    if len(sys.argv) != 4:
        print("usage: fake_stata.py PROGRAM SURVEY_ROOT RUN_SPEC_JSON", file=sys.stderr)
        return 2
    program = Path(sys.argv[1]).resolve()
    survey_root = Path(sys.argv[2]).resolve()
    spec = json.loads(Path(sys.argv[3]).read_text(encoding="utf-8"))

    if not program.is_file():
        print(f"Promoted program is absent: {program}", file=sys.stderr)
        return 2
    text = program.read_text(encoding="utf-8")
    missing = [line for line in spec.get("require_in_program", []) if line not in text]
    if missing:
        print(
            "The promoted production program does not carry the harmonization code the "
            "block payload declared: " + "; ".join(missing),
            file=sys.stderr,
        )
        return 2

    output = survey_root / "Data" / "Harmonized"
    output.mkdir(parents=True, exist_ok=True)
    dataset = output / f"{survey_root.name}.dta"
    build_frame(spec["columns"]).to_stata(dataset, write_index=False, version=118)
    for extra in spec.get("extra_datasets", []):
        build_frame(spec["columns"]).to_stata(output / extra, write_index=False, version=118)

    log_mode = spec.get("log", "clean")
    log_path = survey_root / f"{program.stem}.log"
    body = {"clean": CLEAN_LOG, "error": ERROR_LOG, "incomplete": INCOMPLETE_LOG}.get(log_mode)
    if body is not None:
        log_path.write_text(body.format(program=program, dataset=dataset), encoding="utf-8")
    return int(spec.get("exit_code", 0))


if __name__ == "__main__":
    raise SystemExit(main())
