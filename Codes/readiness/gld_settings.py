"""Per-user settings for the readiness tooling.

One JSON file per user, next to the usage ledger:

    ~/.gld-readiness/config.json        (Windows: C:\\Users\\<you>\\.gld-readiness\\)

holding the values that used to require environment variables:

    {
      "WB_TEAM_NAME": "gld",
      "STATA_EXE": "C:\\\\Program Files\\\\Stata19\\\\StataMP-64.exe",
      "MAIFACTORY_MODEL": "gpt-5.6-sol"
    }

Precedence, highest first: environment variable, then this file, then the
built-in default. So setx still works and always wins, but nobody needs it:
``harmonization-readiness --configure`` interviews the user once and writes
the file.

Every user has their own file because the values are personal (the team a
gateway call bills to) or machine-specific (where Stata lives). Secrets never
go in the file: the bank token is minted at runtime by DesktopToken. The
World Bank gateway is the only model route, so no personal API key is read
from the file or from the environment.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

KNOWN_KEYS = (
    "WB_TEAM_NAME",
    "STATA_EXE",
    "MAIFACTORY_MODEL",
    "MAIFACTORY_BASE_URL",
    "WB_AUTH_ENV",
    "MAIFACTORY_API",
    "MAIFACTORY_STATE",
    "GLD_USAGE_LEDGER",
)


def config_path() -> Path:
    override = os.environ.get("GLD_READINESS_CONFIG", "").strip()
    if override:
        return Path(override)
    return Path.home() / ".gld-readiness" / "config.json"


def load() -> dict:
    path = config_path()
    if not path.exists():
        return {}
    try:
        blob = json.loads(path.read_text())
    except (ValueError, OSError):
        return {}
    return blob if isinstance(blob, dict) else {}


def get(name: str, default: str = "") -> str:
    """One setting: the environment wins, then the file, then the default."""
    value = os.environ.get(name, "").strip()
    if value:
        return value
    value = str(load().get(name, "") or "").strip()
    return value or default


def save(values: dict) -> Path:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    blob = load()
    for key, value in values.items():
        if value:
            blob[key] = value
        else:
            blob.pop(key, None)
    path.write_text(json.dumps(blob, indent=2))
    return path


def find_stata() -> str:
    """The most likely Stata executable on this machine, or ""."""
    candidates: list[Path] = []
    for root in (r"C:\Program Files", r"C:\Program Files (x86)"):
        base = Path(root)
        if base.is_dir():
            candidates += sorted(base.glob("Stata*/Stata*.exe"))
    mac = Path("/Applications/Stata/StataMP.app/Contents/MacOS/stata-mp")
    if mac.exists():
        candidates.append(mac)
    return str(candidates[-1]) if candidates else ""


def configure() -> None:
    """A one-time interview that writes the config file."""
    print("Readiness tooling setup. Enter a value, or press Enter to keep "
          "what is shown in [brackets].\n")
    current = load()

    team = input(f"Team name for the bank gateway "
                 f"[{current.get('WB_TEAM_NAME', '')}]: ").strip()
    team = team or current.get("WB_TEAM_NAME", "")

    detected = find_stata()
    shown = current.get("STATA_EXE") or detected
    stata = input(f"Stata executable [{shown}]: ").strip() or shown

    model = input(f"Gateway model "
                  f"[{current.get('MAIFACTORY_MODEL', 'gpt-5.6-sol')}]: ").strip()
    model = model or current.get("MAIFACTORY_MODEL", "gpt-5.6-sol")

    path = save({"WB_TEAM_NAME": team, "STATA_EXE": stata,
                 "MAIFACTORY_MODEL": model})
    print(f"\nSaved to {path}")
    if not team:
        print("NOTE: no team name was given; gateway calls will fail until "
              "it is set (run this again, or setx WB_TEAM_NAME).")
    if stata and not Path(stata).exists():
        print(f"NOTE: {stata} does not exist on this machine; the conversion "
              "step will say so until it is corrected.")
    print("Environment variables still override this file when set.")

    # The fourth question. It changes a machine setting rather than this
    # file, so it asks separately and only acts on a typed yes.
    import shortcut  # noqa: PLC0415

    for line in shortcut.offer():
        print(line)


if __name__ == "__main__":
    if "--find-stata" in sys.argv:
        print(find_stata() or "no Stata found")
    else:
        configure()
