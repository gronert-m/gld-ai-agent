"""Run the entry command as a package:

    python3 -m Codes.harmonization <survey folder> [--plain]

It calls harmonize.main, the same code path as the direct call.
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import harmonize  # noqa: E402

if __name__ == "__main__":
    harmonize.main()
