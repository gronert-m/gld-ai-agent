#!/usr/bin/env python3
"""Install or verify this repository's independent Windows diagnostic task.

The task runs once a minute as the current logged-in user. Setup never stops
the GLD watcher, asks for credentials, or changes the watcher's definition.
An existing diagnostic task is updated only when its action and user identify
this same installation. Successful registration is always read back.
"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timedelta
import io
import ntpath
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

from set_watch_interval import decode_output
from quiet_task import expected_action as quiet_action

TASK_NAME = "GLD diagnostics"
WATCHER_TASK_NAME = "GLD watcher"
COMMAND_TIMEOUT = 15
XML_NAMESPACE = "http://schemas.microsoft.com/windows/2004/02/mit/task"
NS = {"t": XML_NAMESPACE}
POWER_SETTINGS = ("DisallowStartIfOnBatteries", "StopIfGoingOnBatteries", "WakeToRun")
DEFAULT_POWER = {"DisallowStartIfOnBatteries": "true", "StopIfGoingOnBatteries": "true", "WakeToRun": "false"}
# Task Scheduler can omit these default-valued elements from its XML export.
# Defaults follow Microsoft's repetitionType, triggerBaseType, settingsType,
# and task security-context documentation; explicit values must still match.
OMITTED_DEFAULTS = {
    "t:Triggers/t:TimeTrigger/t:Repetition/t:StopAtDurationEnd": "false",
    "t:Triggers/t:TimeTrigger/t:Enabled": "true",
    "t:Settings/t:Enabled": "true",
    "t:Principals/t:Principal/t:RunLevel": "LeastPrivilege",
}


def _run(runner, command: list[str]):
    return runner(command, capture_output=True, stdin=subprocess.DEVNULL,
                  timeout=COMMAND_TIMEOUT)


def _xml(text: str) -> ET.Element:
    text = re.sub(r"^\s*<\?xml[^>]*\?>", "", text.lstrip("\ufeff"))
    root = ET.fromstring(text)
    if root.tag != f"{{{XML_NAMESPACE}}}Task":
        raise ValueError("not a Task Scheduler definition")
    return root


def _text(root, path: str) -> str:
    return (root.findtext(path, default="", namespaces=NS) or "").strip()


def _path(value: str) -> str:
    return ntpath.normcase(ntpath.normpath(value.strip().strip('"')))


def expected_action(repo: Path, python: str) -> dict:
    script = repo / "Codes" / "remote" / "watch_diagnostics.py"
    return {"command": python, "arguments": subprocess.list2cmdline([str(script), "--repo", str(repo)]),
            "working_directory": str(repo)}


def ownership_errors(root: ET.Element, action: dict, user_sid: str) -> list[str]:
    """Recognize only this exact direct-Python action and current user."""
    errors = []
    actions = root.find("t:Actions", NS)
    principals = root.findall("t:Principals/t:Principal", NS)
    if actions is None or len(actions) != 1 or actions[0].tag != f"{{{XML_NAMESPACE}}}Exec":
        errors.append("the task does not contain exactly one direct executable action")
    if _path(_text(root, "t:Actions/t:Exec/t:Command")) != _path(action["command"]):
        errors.append("the executable belongs to a different installation")
    if _text(root, "t:Actions/t:Exec/t:Arguments") != action["arguments"]:
        errors.append("the arguments do not name this diagnostic script and repository exactly")
    if len(principals) != 1 or _text(root, "t:Principals/t:Principal/t:UserId").upper() != user_sid.upper():
        errors.append("the task is not assigned to the current user")
    if _text(root, "t:Principals/t:Principal/t:LogonType") != "InteractiveToken":
        errors.append("the task does not use the current user's interactive token")
    return errors


def verification_errors(root: ET.Element, action: dict, user_sid: str, *,
                        allow_missing_working_directory: bool = False) -> list[str]:
    errors = ownership_errors(root, action, user_sid)
    directory = _text(root, "t:Actions/t:Exec/t:WorkingDirectory")
    if not (allow_missing_working_directory and not directory) and _path(directory) != _path(action["working_directory"]):
        errors.append("the working directory differs from this repository")
    triggers = root.find("t:Triggers", NS)
    if triggers is None or len(triggers) != 1 or triggers[0].tag != f"{{{XML_NAMESPACE}}}TimeTrigger":
        errors.append("the task does not have exactly one time trigger")
    required = {
        "t:Triggers/t:TimeTrigger/t:Repetition/t:Interval": "PT1M",
        "t:Triggers/t:TimeTrigger/t:Repetition/t:StopAtDurationEnd": "false",
        "t:Triggers/t:TimeTrigger/t:Enabled": "true",
        "t:Settings/t:MultipleInstancesPolicy": "IgnoreNew",
        "t:Settings/t:ExecutionTimeLimit": "PT3M",
        "t:Settings/t:Enabled": "true",
        "t:Principals/t:Principal/t:RunLevel": "LeastPrivilege",
    }
    for path, expected in required.items():
        missing = root.find(path, NS) is None
        value = OMITTED_DEFAULTS.get(path, "") if missing else _text(root, path)
        if value != expected:
            observed = "missing" if missing else repr(value)
            location = path.replace("t:", "")
            errors.append(f"{location} is {observed}; expected {expected!r}")
    if _text(root, "t:Triggers/t:TimeTrigger/t:Repetition/t:Duration") or _text(root, "t:Triggers/t:TimeTrigger/t:EndBoundary"):
        errors.append("the repeating trigger has a finite end")
    start = _text(root, "t:Triggers/t:TimeTrigger/t:StartBoundary")
    try:
        if datetime.fromisoformat(start).astimezone() > datetime.now().astimezone() + timedelta(minutes=2):
            errors.append("the trigger starts more than two minutes from now")
    except ValueError:
        errors.append("the trigger start time is unreadable")
    return errors


def power_settings(root: ET.Element | None) -> dict[str, str]:
    return DEFAULT_POWER | {name: value for name in POWER_SETTINGS
                            if root is not None and (value := _text(root, f"t:Settings/t:{name}")) in {"true", "false"}}


def task_xml(action: dict, user_sid: str, power: dict[str, str]) -> bytes:
    ET.register_namespace("", XML_NAMESPACE)

    def add(parent, name, text=None, **attributes):
        node = ET.SubElement(parent, f"{{{XML_NAMESPACE}}}{name}", attributes)
        node.text = text
        return node

    root = ET.Element(f"{{{XML_NAMESPACE}}}Task", {"version": "1.2"})
    registration = add(root, "RegistrationInfo")
    add(registration, "Description", "GLD diagnostic listener; managed by setup_diagnostics.py")
    triggers = add(root, "Triggers")
    trigger = add(triggers, "TimeTrigger")
    repetition = add(trigger, "Repetition")
    add(repetition, "Interval", "PT1M")
    add(repetition, "StopAtDurationEnd", "false")
    add(trigger, "StartBoundary", (datetime.now().astimezone() + timedelta(minutes=1)).isoformat(timespec="seconds"))
    add(trigger, "Enabled", "true")
    principal = add(add(root, "Principals"), "Principal", id="CurrentUser")
    add(principal, "UserId", user_sid)
    add(principal, "LogonType", "InteractiveToken")
    add(principal, "RunLevel", "LeastPrivilege")
    settings = add(root, "Settings")
    add(settings, "MultipleInstancesPolicy", "IgnoreNew")
    for name in POWER_SETTINGS[:2]:
        if name in power:
            add(settings, name, power[name])
    add(settings, "Enabled", "true")
    if "WakeToRun" in power:
        add(settings, "WakeToRun", power["WakeToRun"])
    add(settings, "ExecutionTimeLimit", "PT3M")
    execution = add(add(root, "Actions", Context="CurrentUser"), "Exec")
    add(execution, "Command", action["command"])
    add(execution, "Arguments", action["arguments"])
    add(execution, "WorkingDirectory", action["working_directory"])
    return ET.tostring(root, encoding="utf-16", xml_declaration=True)


def _query(runner, name: str):
    done = _run(runner, ["schtasks", "/Query", "/TN", name, "/XML"])
    if done.returncode != 0:
        return None, (decode_output(done.stderr) or decode_output(done.stdout)).strip()
    return _xml(decode_output(done.stdout)), ""


def _current_sid(runner) -> str:
    done = _run(runner, ["whoami", "/user", "/fo", "csv", "/nh"])
    if done.returncode == 0:
        rows = list(csv.reader(io.StringIO(decode_output(done.stdout))))
        if len(rows) == 1 and len(rows[0]) == 2 and re.fullmatch(r"S-1-\d+(?:-\d+)+", rows[0][1], re.I):
            return rows[0][1]
    raise ValueError("could not identify the current Windows user SID")


def _confirm_absent(runner) -> bool:
    done = _run(runner, ["schtasks", "/Query", "/FO", "CSV", "/NH"])
    if done.returncode != 0:
        return False
    names = [row[0].lstrip("\\").casefold() for row in csv.reader(io.StringIO(decode_output(done.stdout))) if row]
    return TASK_NAME.casefold() not in names


def main(argv: list[str] | None = None, runner=subprocess.run, os_name: str = os.name) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", help="Repository containing Codes/remote/watch_diagnostics.py")
    parser.add_argument("--check", action="store_true", help="Verify the current task without changing it")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0)
    if os_name != "nt":
        print("This setup is for Windows; this machine is not Windows. Nothing changed.")
        return 2
    repo = Path(args.repo).resolve()
    if not (repo / "Codes" / "remote" / "watch_diagnostics.py").is_file():
        print(f"No diagnostic listener at {repo / 'Codes/remote/watch_diagnostics.py'}. Nothing changed.")
        return 2
    try:
        sid = _current_sid(runner)
        action = expected_action(repo, sys.executable)
        background_action = False
        before, query_error = _query(runner, TASK_NAME)
        if before is not None:
            # A later setup check must keep a verified background action.
            background = quiet_action(repo, sys.executable, "diagnostics")
            if not ownership_errors(before, background, sid):
                action = background
                background_action = True
            ownership = ownership_errors(before, action, sid)
            if ownership:
                print(f'Existing task "{TASK_NAME}" is not this installation; nothing changed: ' + "; ".join(ownership))
                return 1
            problems = verification_errors(before, action, sid,
                                           allow_missing_working_directory=background_action)
            if not problems:
                print(f'Verified "{TASK_NAME}": this repository, current user, every 1 minute, IgnoreNew, PT3M limit.')
                return 0
            if args.check:
                print("The task is not configured as required: " + "; ".join(problems))
                return 1
            power = power_settings(before)
        else:
            if args.check or not _confirm_absent(runner):
                print(f'Could not verify task "{TASK_NAME}"; nothing changed. {query_error}')
                return 1
            watcher, _ = _query(runner, WATCHER_TASK_NAME)
            power = power_settings(watcher)
        definition = task_xml(action, sid, power)
        with tempfile.TemporaryDirectory(prefix="gld-diagnostics-task-") as temporary:
            path = Path(temporary) / "task.xml"
            path.write_bytes(definition)
            command = ["schtasks", "/Create", "/TN", TASK_NAME, "/XML", str(path)]
            if before is not None:
                command.append("/F")
            done = _run(runner, command)
            if done.returncode != 0:
                print("Task registration failed; no successful setup is claimed: " +
                      (decode_output(done.stderr) or decode_output(done.stdout)).strip())
                return 1
        after, problem = _query(runner, TASK_NAME)
        problems = verification_errors(after, action, sid, allow_missing_working_directory=background_action) if after is not None else [problem or "task could not be read back"]
        if after is not None and power_settings(after) != power:
            problems.append("battery or wake settings did not retain the chosen values")
        if problems:
            print("Registration was accepted, but verification failed: " + "; ".join(problems))
            return 1
        print(f'Verified "{TASK_NAME}": this repository, current user, every 1 minute, IgnoreNew, PT3M limit.')
        print("It will run while this user is logged in, subject to the preserved battery and wake settings.")
        return 0
    except (OSError, ValueError, ET.ParseError, subprocess.TimeoutExpired) as exc:
        print(f"Diagnostic task setup could not be verified: {type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
