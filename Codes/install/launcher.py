"""Stable bootstrap. Release selection lives in current.json, not in the BATs."""
import json
import os
from pathlib import Path
import subprocess
import sys
import signal


def main():
    root = Path(__file__).resolve().parent
    if len(sys.argv) > 1 and sys.argv[1] in ("harmonization", "harmonize-compare"):
        signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        state = json.loads((root / "current.json").read_text(encoding="utf-8"))
        release = (root / "releases" / state["active"]).resolve()
        if release.parent != (root / "releases").resolve():
            raise ValueError("invalid release")
        python = release / "env" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        manager = release / "code" / "Codes" / "install" / "gld.py"
        return subprocess.call([str(python), str(manager), "--root", str(root),
                                *sys.argv[1:]])
    except (OSError, ValueError, KeyError):
        print("GLD cannot open its installation. Run the release's install.py again.",
              file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
