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

CHANGED (2026-10-29, token log): when the environment value GLD_TOKEN_LOG
names a file, each add() also appends one JSON line to that file, the token
log. The evaluation batch gives each start of a paid step its own token log
and adds up the lines. Owner, 2026-10-29: "Can we also calculate the tokens
for each request religiously so we have the total tokens". A line holds
recorded_at_utc, input_tokens, output_tokens, cached_input_tokens and usage
("reported", or "missing" for a request whose reply gave no usage block or
that got no reply). With no GLD_TOKEN_LOG, nothing changes, and the daily
meter works as before.
"""
from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

# The environment value that names the token log of a process.
TOKEN_LOG_VARIABLE = "GLD_TOKEN_LOG"
# The usage word of a line.
REPORTED = "reported"
MISSING = "missing"
# Windows can refuse a write for a short time while another process (a
# virus scanner, OneDrive) holds the file. The append tries again a few
# times, with a short wait between the tries.
WRITE_TRIES = 5
WRITE_WAIT_SECONDS = 0.05
# The threads of one process append one at a time, so no line is lost and
# no two lines mix.
_TOKEN_LOG_LOCK = threading.Lock()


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


def _whole(value) -> int:
    """A token count as a whole number. A value that is no number counts 0."""
    if isinstance(value, bool):
        return 0
    try:
        return max(int(value), 0)
    except (TypeError, ValueError):
        return 0


def token_log_path() -> Path | None:
    """The token log that GLD_TOKEN_LOG names, or None."""
    named = os.environ.get(TOKEN_LOG_VARIABLE, "").strip()
    return Path(named) if named else None


def _append_token_line(input_tokens, output_tokens, cached_input_tokens,
                       usage_reported: bool) -> None:
    """Append one line to the token log, when GLD_TOKEN_LOG names one.

    Added (2026-10-29, token log). The line goes in one write call, while
    the module lock is held. A PermissionError gets a few short tries. Any
    other problem leaves the line out, and nothing raises."""
    path = token_log_path()
    if path is None:
        return
    reported = bool(usage_reported)
    line = json.dumps({
        "recorded_at_utc": datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%S.%fZ"),
        "input_tokens": _whole(input_tokens) if reported else 0,
        "output_tokens": _whole(output_tokens) if reported else 0,
        "cached_input_tokens": _whole(cached_input_tokens) if reported else 0,
        "usage": REPORTED if reported else MISSING,
    }, sort_keys=True) + "\n"
    data = line.encode("utf-8")
    with _TOKEN_LOG_LOCK:
        for attempt in range(WRITE_TRIES):
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                with open(path, "ab") as handle:
                    handle.write(data)
                return
            except PermissionError:
                if attempt + 1 < WRITE_TRIES:
                    time.sleep(WRITE_WAIT_SECONDS)
            except Exception:  # noqa: BLE001 - the log never breaks a call
                return


def add(input_tokens: int, output_tokens: int, requests: int = 1, *,
        cached_input_tokens: int = 0, usage_reported: bool = True) -> None:
    """Record one call's consumption under today's date.

    Never raises: a ledger problem must not break a paid call that already
    succeeded.

    CHANGED (2026-10-29, token log): the call also appends one line to the
    token log when GLD_TOKEN_LOG names one. ``cached_input_tokens`` is the
    part of ``input_tokens`` that the gateway read from its prompt cache.
    ``usage_reported`` False is a request with no usage block or with no
    reply: its line has the usage "missing" and 0 tokens, and the daily
    meter does not change.
    """
    try:
        _append_token_line(input_tokens, output_tokens, cached_input_tokens,
                           usage_reported)
    except Exception:  # noqa: BLE001 - the log never breaks a call
        pass
    if not usage_reported:
        return
    # CHANGED (2026-11-14, sections in parallel): the read, the sum and the
    # write of the meter hold the lock, so two threads lose no count.
    # _append_token_line above takes the same lock, so it stays outside.
    with _TOKEN_LOG_LOCK:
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
