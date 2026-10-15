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
go in the file: the Desktop token is minted at runtime by DesktopToken, and
the App sign-in reads its three AZURE_ values from the environment or from
the person's own credentials file: credentials.env next to this file, or
the file that WB_CREDENTIALS_FILE names. ``save`` refuses
AZURE_CLIENT_SECRET. The World Bank gateway is the only model route, so no
personal API key is read from the file or from the environment.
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
    "WB_AUTH_METHOD",
    "WB_CREDENTIALS_FILE",
    "WB_AUTH_SCOPE",
    "MAI_TEAM_NAME",
    "MAIFACTORY_API",
    "MAIFACTORY_STATE",
    "GLD_USAGE_LEDGER",
    "GLD_HEAVY_PAGE_TOKENS",
)

# Secrets that never go in config.json. The App sign-in reads the secret
# from the environment or from the .env file that WB_CREDENTIALS_FILE
# names, and only there.
SECRET_KEYS = ("AZURE_CLIENT_SECRET",)

# The answers that name a sign-in method. wb_auth and the interview
# both read them here.
METHOD_WORDS = {"a": "app", "app": "app", "d": "desktop",
                "desktop": "desktop"}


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


def heavy_page_tokens() -> int:
    """Dense-page threshold. A bad setting keeps the default, not a stop."""
    try:
        value = int(get("GLD_HEAVY_PAGE_TOKENS", "1500"))
        return value if value > 0 else 1500
    except (TypeError, ValueError):
        return 1500


def save(values: dict) -> Path:
    refused = [key for key in values if key in SECRET_KEYS]
    if refused:
        raise ValueError(f"{', '.join(refused)} is a secret and is never "
                         "saved in config.json; keep it in the environment "
                         "or in the .env file that WB_CREDENTIALS_FILE names")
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

    # The sign-in. Each launch still asks App or Desktop; this is the
    # default answer, and the answer of a run with no person at the
    # keyboard. The App secret is never asked here and never saved here.
    method_now = current.get("WB_AUTH_METHOD", "") or "desktop"
    typed = input(f"Gateway sign-in, app or desktop (the default answer "
                  f"of the sign-in question) [{method_now}]: ").strip()
    method = METHOD_WORDS.get(typed.lower(), "") if typed else method_now
    if typed and not method:
        print(f"NOTE: the sign-in must be app or desktop; {method_now} "
              "is kept.")
        method = method_now
    # Enter with no WB_CREDENTIALS_FILE keeps the default file,
    # credentials.env next to config.json.
    default_file = config_path().parent / "credentials.env"
    credentials = input(
        "App only: the .env file with AZURE_TENANT_ID, AZURE_CLIENT_ID and "
        "AZURE_CLIENT_SECRET (the secret stays in that file) "
        f"[{current.get('WB_CREDENTIALS_FILE', '') or default_file}]: "
    ).strip()
    credentials = credentials or current.get("WB_CREDENTIALS_FILE", "")
    scope = input(f"App only: the token scope of the gateway "
                  f"[{current.get('WB_AUTH_SCOPE', '')}]: ").strip()
    scope = scope or current.get("WB_AUTH_SCOPE", "")

    path = save({"WB_TEAM_NAME": team, "STATA_EXE": stata,
                 "MAIFACTORY_MODEL": model, "WB_AUTH_METHOD": method,
                 "WB_CREDENTIALS_FILE": credentials, "WB_AUTH_SCOPE": scope})
    print(f"\nSaved to {path}")
    if not team:
        print("NOTE: no team name was given; gateway calls will fail until "
              "it is set (run this again, or setx WB_TEAM_NAME).")
    if method == "app" and not scope:
        print("NOTE: App needs WB_AUTH_SCOPE; an App run stops and names "
              "what is missing until it is set.")
    app_file = Path(credentials).expanduser() if credentials else default_file
    if (credentials or method == "app") and not app_file.is_file():
        print(f"NOTE: the credentials file {app_file} does not exist on "
              "this machine; an App run says so until it is corrected, "
              "unless the three AZURE_ values are in the environment.")
    if stata and not Path(stata).exists():
        print(f"NOTE: {stata} does not exist on this machine; the conversion "
              "step will say so until it is corrected.")
    print("Environment variables still override this file when set.")

    # The last question, the seventh. It changes a machine setting rather
    # than this file, so it asks separately and only acts on a typed yes.
    import shortcut  # noqa: PLC0415

    for line in shortcut.offer():
        print(line)


if __name__ == "__main__":
    if "--find-stata" in sys.argv:
        print(find_stata() or "no Stata found")
    else:
        configure()
