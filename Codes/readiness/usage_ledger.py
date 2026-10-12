"""A small daily ledger of gateway token consumption.

Every model call from this machine's readiness tooling - the chat and the
doc-review classifier alike - adds its token counts here, keyed by UTC date.
The ledger answers one question: how many tokens did today cost so far,
across every session and every survey.

It lives in the operator's home folder (override with the GLD_USAGE_LEDGER
environment variable), because consumption belongs to the person and the
day, not to any one survey. It is a convenience meter, not an accounting
system: two sessions writing in the same instant can drop a count, and the
gateway's own billing is the authoritative record.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path


def _path() -> Path:
    override = os.environ.get("GLD_USAGE_LEDGER", "").strip()
    if not override:
        try:
            import gld_settings  # noqa: PLC0415 - avoid import cycles at load

            override = str(gld_settings.load().get("GLD_USAGE_LEDGER", "") or "").strip()
        except Exception:
            override = ""
    if override:
        return Path(override)
    return Path.home() / ".gld-readiness" / "usage_ledger.json"


def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _load() -> dict:
    path = _path()
    if not path.exists():
        return {}
    try:
        blob = json.loads(path.read_text())
    except (ValueError, OSError):
        return {}
    return blob if isinstance(blob, dict) else {}


def add(input_tokens: int, output_tokens: int, requests: int = 1) -> None:
    """Record one call's consumption under today's date.

    Never raises: a ledger problem must not break a paid call that already
    succeeded.
    """
    try:
        blob = _load()
        day = blob.setdefault(_today(), {"requests": 0, "input_tokens": 0,
                                         "output_tokens": 0})
        day["requests"] += int(requests)
        day["input_tokens"] += int(input_tokens)
        day["output_tokens"] += int(output_tokens)
        path = _path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(blob, indent=2))
    except Exception:
        pass


def today() -> dict:
    return _load().get(_today(),
                       {"requests": 0, "input_tokens": 0, "output_tokens": 0})


def today_line() -> str:
    day = today()
    return (f"today so far ({_today()} UTC): {day['requests']} request(s), "
            f"{day['input_tokens']:,} input tokens, "
            f"{day['output_tokens']:,} output tokens")
