#!/usr/bin/env python3
"""Install a published GLD release with the laptop's approved Python."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "Codes" / "install"))
from gld import install_main

if __name__ == "__main__":
    raise SystemExit(install_main(Path(__file__).resolve().parent))
