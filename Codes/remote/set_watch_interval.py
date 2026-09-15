#!/usr/bin/env python3
"""Change how often the "GLD watcher" scheduled task runs on this machine.

The mailbox runs this script as the maintenance command
set-watch-interval. The watcher passes the repository folder first and
then the flags from the request, for example --minutes=1.

The script works in three steps:

1. It reads the task definition with schtasks /Query /XML. It prints
   the repetition interval and the settings that can delay a tick.
2. It changes the interval with schtasks /Change /RI. That call updates
   the task in place. It does not stop a tick that is running, and the
   tick that runs this script is one of them.
3. It reads the definition again and prints the new interval. Only
   this second read proves the change.

If schtasks refuses the change, the script stops. It prints the error
and the one command a person can run at this machine. It does not
replace the task, because a replacement can stop the running tick.

With --check the script only reads and prints. Send it after a change
to confirm the interval from the Mac.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

TASK_NAME = "GLD watcher"
MIN_MINUTES = 1
MAX_MINUTES = 60
NS = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}


def decode_output(raw) -> str:
    """Text from schtasks output, which can be UTF-16 or a code page."""
    if isinstance(raw, str):
        return raw
    if not raw:
        return ""
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16")
    if b"\x00" in raw[:16]:
        return raw.decode("utf-16-le", errors="replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def minutes_of(duration: str | None) -> int | None:
    """Whole minutes in an ISO 8601 duration such as PT5M or PT1H."""
    if not duration:
        return None
    found = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?",
                         duration.strip())
    if not found or not any(found.groups()):
        return None
    days, hours, minutes, seconds = (int(g) if g else 0
                                     for g in found.groups())
    return days * 1440 + hours * 60 + minutes + seconds // 60


def read_settings(xml_text: str) -> dict:
    """The fields of the task definition that decide when a tick runs."""
    body = re.sub(r"^\s*<\?xml[^>]*\?>", "", xml_text.lstrip("﻿"))
    root = ET.fromstring(body)

    def text(path: str) -> str | None:
        node = root.find(path, NS)
        return node.text.strip() if node is not None and node.text else None

    return {
        "interval": text("t:Triggers/*/t:Repetition/t:Interval"),
        "duration": text("t:Triggers/*/t:Repetition/t:Duration"),
        "multiple_instances": text("t:Settings/t:MultipleInstancesPolicy"),
        "no_start_on_battery": text("t:Settings/t:DisallowStartIfOnBatteries"),
        "stop_on_battery": text("t:Settings/t:StopIfGoingOnBatteries"),
        "wake_to_run": text("t:Settings/t:WakeToRun"),
        "time_limit": text("t:Settings/t:ExecutionTimeLimit"),
        "logon_type": text("t:Principals/t:Principal/t:LogonType"),
        "enabled": text("t:Settings/t:Enabled"),
    }


def describe(settings: dict) -> list[str]:
    """Plain sentences about the settings, one fact per line."""
    lines = []
    every = minutes_of(settings.get("interval"))
    if every is None:
        lines.append("The task has no repetition interval that this "
                     "script can read.")
    else:
        lines.append(f"The task repeats every {every} minute(s).")
    if settings.get("enabled") == "false":
        lines.append("The task is DISABLED. It does not run at all.")
    if settings.get("no_start_on_battery") != "false":
        lines.append("The task does not start while the laptop runs on "
                     "battery.")
    if settings.get("stop_on_battery") != "false":
        lines.append("A running tick stops if the laptop switches to "
                     "battery.")
    if settings.get("wake_to_run") != "true":
        lines.append("The task does not wake a sleeping laptop.")
    policy = settings.get("multiple_instances") or "IgnoreNew"
    lines.append(f"Overlap rule: {policy} (IgnoreNew means a tick that "
                 "is due while another runs does not start).")
    limit = settings.get("time_limit")
    if limit:
        lines.append(f"Task Scheduler stops a tick after {limit}.")
    return lines


def query(runner) -> tuple[int, str]:
    done = runner(["schtasks", "/Query", "/TN", TASK_NAME, "/XML"],
                  capture_output=True)
    out = decode_output(done.stdout) or decode_output(done.stderr)
    return done.returncode, out


def main(argv: list[str] | None = None, runner=subprocess.run,
         os_name: str = os.name) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", nargs="?", default="",
                        help="The repository folder. The watcher passes it; "
                             "the script does not need it.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--minutes", type=int,
                       help=f"The new interval, {MIN_MINUTES} to "
                            f"{MAX_MINUTES} minutes.")
    group.add_argument("--check", action="store_true",
                       help="Read and print the settings. Change nothing.")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 2)

    if os_name != "nt":
        print("This script changes a Windows scheduled task. This machine "
              "is not Windows, so nothing changed.")
        return 2
    if args.minutes is not None and not (
            MIN_MINUTES <= args.minutes <= MAX_MINUTES):
        print(f"--minutes must be {MIN_MINUTES} to {MAX_MINUTES}. "
              f"Nothing changed.")
        return 2

    code, before = query(runner)
    if code != 0:
        print(f'schtasks could not read the task "{TASK_NAME}" '
              f"(exit {code}). Nothing changed.")
        print(before.strip())
        return 1
    try:
        settings = read_settings(before)
    except ET.ParseError as exc:
        print(f"The task definition did not parse: {exc}. Nothing changed.")
        return 1
    print(f'Before: task "{TASK_NAME}".')
    for line in describe(settings):
        print(f"  {line}")

    if args.check:
        return 0

    change = ["schtasks", "/Change", "/TN", TASK_NAME,
              "/RI", str(args.minutes)]
    done = runner(change, capture_output=True)
    said = (decode_output(done.stdout) + decode_output(done.stderr)).strip()
    if done.returncode != 0:
        print(f"schtasks refused the change (exit {done.returncode}). "
              "The task is unchanged.")
        if said:
            print(said)
        print("A person can run this command in a terminal at this "
              "machine:")
        print(f'  schtasks /Change /TN "{TASK_NAME}" /RI {args.minutes}')
        return 1
    if said:
        print(said)

    code, after = query(runner)
    if code != 0:
        print(f"schtasks accepted the change but could not read the task "
              f"back (exit {code}). The change is not proven.")
        return 1
    new = read_settings(after)
    got = minutes_of(new.get("interval"))
    print(f'After: task "{TASK_NAME}".')
    for line in describe(new):
        print(f"  {line}")
    if got != args.minutes:
        print(f"The interval reads {got} minute(s), not {args.minutes}. "
              "The change did not take effect.")
        return 1
    print(f"The watcher now runs every {args.minutes} minute(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
