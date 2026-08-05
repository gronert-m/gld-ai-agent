#!/usr/bin/env python3
"""Test-only Stata substitute that proves execution and writes a small .dta."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd


def main() -> int:
    if len(sys.argv) != 3:
        raise SystemExit("usage: stub_stata.py PROGRAM SURVEY_ROOT")
    program = Path(sys.argv[1]).resolve()
    survey_root = Path(sys.argv[2]).resolve()
    if not program.is_file():
        raise FileNotFoundError(f"Promoted program is absent: {program}")
    output = survey_root / "Data" / "Harmonized"
    output.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame({"age": [15, 24, 39, 64]})
    frame.to_stata(
        output / f"{survey_root.name}.dta",
        write_index=False,
        version=118,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
