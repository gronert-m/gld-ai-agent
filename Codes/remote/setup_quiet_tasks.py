#!/usr/bin/env python3
"""Change only the actions of this repository's two Windows mailbox tasks.

Both existing tasks are checked before any changes. Updates use /Change /TR;
the task accounts, schedules, settings, and running instances are retained.
Partial application is reported without attempting an automatic rollback.
"""
from __future__ import annotations

import argparse
import copy
import csv
import io
import json
import ntpath
import os
from pathlib import Path
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

from quiet_task import expected_action
from setup_diagnostics import NS, XML_NAMESPACE, _path, _query, _run, _text
from set_watch_interval import decode_output

TASKS = (("GLD watcher", "watcher", "watch_and_run.py"),
         ("GLD diagnostics", "diagnostics", "watch_diagnostics.py"))


def _argv(command: str) -> list[str]:
    """Split the quoted Windows arguments we accept, without invoking a shell."""
    result, position = [], 0
    while position < len(command):
        while position < len(command) and command[position] in " \t":
            position += 1
        if position == len(command):
            break
        token, quoted = [], False
        while position < len(command) and (quoted or command[position] not in " \t"):
            slashes = 0
            while position < len(command) and command[position] == "\\":
                slashes += 1
                position += 1
            if position < len(command) and command[position] == '"':
                token.extend("\\" * (slashes // 2))
                if slashes % 2:
                    token.append('"')
                else:
                    quoted = not quoted
                position += 1
            else:
                token.extend("\\" * slashes)
                if position < len(command) and (quoted or command[position] not in " \t"):
                    token.append(command[position])
                    position += 1
        if quoted:
            raise ValueError("unclosed quote in task arguments")
        result.append("".join(token))
    return result


def _current_user(runner) -> set[str]:
    done = _run(runner, ["whoami", "/user", "/fo", "csv", "/nh"])
    rows = list(csv.reader(io.StringIO(decode_output(done.stdout)))) if done.returncode == 0 else []
    if len(rows) != 1 or len(rows[0]) != 2 or not re.fullmatch(r"S-1-\d+(?:-\d+)+", rows[0][1], re.I):
        raise ValueError("could not identify the current Windows user SID")
    account, sid = (value.strip().casefold() for value in rows[0])
    identities = {sid}
    if "\\" in account and all(account.split("\\", 1)):
        identities.add(account)
    return identities


def _same_arguments(actual: str, expected: str) -> bool:
    return _argv(actual) == _argv(expected)


def _quiet(root: ET.Element, action: dict) -> bool:
    return (_path(_text(root, "t:Actions/t:Exec/t:Command")) == _path(action["command"])
            and _same_arguments(_text(root, "t:Actions/t:Exec/t:Arguments"), action["arguments"]))


def _legacy_cmd(command: str, arguments: str, repo: Path, python: str) -> bool:
    system_root = os.environ.get("SystemRoot", r"C:\Windows")
    allowed = {"cmd", "cmd.exe", _path(ntpath.join(system_root, "System32", "cmd.exe"))}
    if _path(command) not in allowed:
        return False
    match = re.fullmatch(r"\s*(?:/d\s+)?/c\s+(.+?)\s*", arguments, re.I)
    if not match:
        return False
    body = match.group(1)
    if body.startswith('"') and body.endswith('"'):
        body = body[1:-1]
    # Reject expansion/escaping and every shell operation except the known &&.
    if any(char in body for char in "%!^\r\n"):
        return False
    quoted, split, position = False, None, 0
    while position < len(body):
        char = body[position]
        if char == '"':
            quoted = not quoted
        elif not quoted and char in "&|<>()":
            if body[position:position + 2] != "&&" or split is not None:
                return False
            split = position
            position += 1
        position += 1
    if quoted or split is None:
        return False
    left, right = _argv(body[:split]), _argv(body[split + 2:])
    return (len(left) == 3 and [word.casefold() for word in left[:2]] == ["cd", "/d"]
            and _path(left[2]) == _path(str(repo)) and len(right) == 2
            and _path(right[0]) in {"python", "python.exe", _path(python)}
            and _path(right[1]) == _path(r"Codes\remote\watch_and_run.py"))


def ownership_errors(root: ET.Element, repo: Path, python: str, worker: str,
                     script: str, action: dict, identities: set[str]) -> list[str]:
    errors = []
    actions = root.find("t:Actions", NS)
    if actions is None or len(actions) != 1 or actions[0].tag != f"{{{XML_NAMESPACE}}}Exec":
        return ["expected exactly one executable action"]
    principals = root.findall("t:Principals/t:Principal", NS)
    if len(principals) != 1 or _text(root, "t:Principals/t:Principal/t:UserId").casefold() not in identities:
        errors.append("the task account is not the current user's SID or full account name")
    if _text(root, "t:Principals/t:Principal/t:LogonType") != "InteractiveToken":
        errors.append("the task does not use an interactive token")
    command, arguments = (_text(root, f"t:Actions/t:Exec/t:{name}") for name in ("Command", "Arguments"))
    if _quiet(root, action):
        return errors
    argv = _argv(arguments)
    absolute_script = str(repo / "Codes" / "remote" / script)
    same_python = _path(command) == _path(python)
    direct = (same_python and bool(argv) and _path(argv[0]) == _path(absolute_script)
              and ((worker == "watcher" and len(argv) == 1)
                   or (worker == "diagnostics" and len(argv) == 3 and argv[1] == "--repo"
                       and _path(argv[2]) == _path(str(repo)))))
    if not direct and not (worker == "watcher" and _legacy_cmd(command, arguments, repo, python)):
        errors.append("the action is not a recognized worker for this Python installation and repository")
    return errors


# Defaults documented by Microsoft's Task Scheduler schema. Read-back may omit
# or materialize them; normalize only absent elements and valid boolean values.
SETTINGS_DEFAULTS = {
    "AllowStartOnDemand": "true", "MultipleInstancesPolicy": "IgnoreNew",
    "DisallowStartIfOnBatteries": "true", "StopIfGoingOnBatteries": "true",
    "AllowHardTerminate": "true", "StartWhenAvailable": "false",
    "RunOnlyIfNetworkAvailable": "false", "WakeToRun": "false", "Enabled": "true",
    "Hidden": "false", "DeleteExpiredTaskAfter": "PT0S", "Priority": "7",
    "RunOnlyIfIdle": "false", "UseUnifiedSchedulingEngine": "false",
    "DisallowStartOnRemoteAppSession": "false",
}


def preserved_xml(root: ET.Element) -> tuple:
    """Compare effective settings and all other XML except the two action fields."""
    root = copy.deepcopy(root)

    def default(parent, name, value):
        if parent.find(f"t:{name}", NS) is None:
            ET.SubElement(parent, f"{{{XML_NAMESPACE}}}{name}").text = value

    settings = root.find("t:Settings", NS)
    if settings is not None:
        for name, value in SETTINGS_DEFAULTS.items():
            default(settings, name, value)
    for principal in root.findall("t:Principals/t:Principal", NS):
        default(principal, "RunLevel", "LeastPrivilege")
    triggers = root.find("t:Triggers", NS)
    for trigger in triggers if triggers is not None else []:
        default(trigger, "Enabled", "true")
        repetition = trigger.find("t:Repetition", NS)
        if repetition is not None:
            default(repetition, "StopAtDurationEnd", "false")
    execution = root.find("t:Actions/t:Exec", NS)
    if execution is not None:
        for name in ("Command", "Arguments"):
            for child in execution.findall(f"t:{name}", NS):
                execution.remove(child)

    boolean_names = {name for name, value in SETTINGS_DEFAULTS.items() if value in {"true", "false"}} | {"StopAtDurationEnd"}

    def canonical(node):
        value = (node.text or "").strip()
        if node.tag.removeprefix(f"{{{XML_NAMESPACE}}}") in boolean_names:
            value = {"0": "false", "1": "true"}.get(value, value)
        return (node.tag, tuple(sorted(node.attrib.items())), value,
                tuple(sorted(canonical(child) for child in node)))

    return canonical(root)


def preservation_changes(before: ET.Element, after: ET.Element, *, action: dict | None = None) -> list[str]:
    """Name bounded effective XML differences without exposing a full task dump."""
    if action is not None and _quiet(after, action):
        path = "t:Actions/t:Exec/t:WorkingDirectory"
        old_directory, new_directory = _text(before, path), _text(after, path)
        if not new_directory and (not old_directory or _path(old_directory) == _path(action["working_directory"])):
            # /Change /TR can clear this field. The fixed quiet wrapper passes
            # cwd=installation to its worker, retaining this repository as cwd.
            before, after = copy.deepcopy(before), copy.deepcopy(after)
            for root in (before, after):
                execution = root.find("t:Actions/t:Exec", NS)
                if execution is not None:
                    for child in execution.findall("t:WorkingDirectory", NS):
                        execution.remove(child)

    def fields(tree):
        values = {}

        def visit(node, path):
            _, attributes, value, children = node
            values[path] = value
            for name, value in attributes:
                values[f"{path}/@{name}"] = value
            totals, seen = {}, {}
            for child in children:
                totals[child[0]] = totals.get(child[0], 0) + 1
            for child in children:
                tag = child[0]
                seen[tag] = seen.get(tag, 0) + 1
                name = tag.removeprefix(f"{{{XML_NAMESPACE}}}")
                suffix = f"[{seen[tag]}]" if totals[tag] > 1 else ""
                visit(child, f"{path}/{name}{suffix}")

        visit(tree, "Task")
        return values

    old, new = fields(preserved_xml(before)), fields(preserved_xml(after))
    changed = [path for path in sorted(old.keys() | new.keys()) if old.get(path) != new.get(path)]

    def shown(value):
        if value is None:
            return "<absent>"
        # Data or custom XML values may contain arbitrary content. For those
        # fields only name the change; show values for identifiers/settings.
        return repr(value[:120] + ("... [clipped]" if len(value) > 120 else ""))

    readable = ("Task/Principals/", "Task/Actions/@Context", "Task/Actions/Exec/WorkingDirectory",
                "Task/Settings/", "Task/Triggers/")
    messages = []
    for path in changed[:12]:
        label = path[:240] + ("... [clipped]" if len(path) > 240 else "")
        if path.startswith(readable):
            messages.append(f"{label}: {shown(old.get(path))} -> {shown(new.get(path))}")
        else:
            messages.append(f"{label}: changed")
    if len(changed) > 12:
        messages.append(f"{len(changed) - 12} additional changed fields omitted")
    return messages


def task_summary(root: ET.Element) -> str:
    """Describe current read-back, without claiming historical preservation."""
    def shown(value):
        return value[:200] + ("... [clipped]" if len(value) > 200 else "")

    def effective(path, default=""):
        node = root.find(path, NS)
        return shown(_text(root, path)) if node is not None else f"<omitted; default {default}>" if default else "<omitted>"

    principal = root.find("t:Principals/t:Principal", NS)
    actions = root.find("t:Actions", NS)
    summary = {
        "principal_id": shown(principal.get("id", "<omitted>")) if principal is not None else "<absent>",
        "action_context": shown(actions.get("Context", "<omitted>")) if actions is not None else "<absent>",
        "account": effective("t:Principals/t:Principal/t:UserId"),
        "logon_type": effective("t:Principals/t:Principal/t:LogonType"),
        "run_level": effective("t:Principals/t:Principal/t:RunLevel", "LeastPrivilege"),
        "command": effective("t:Actions/t:Exec/t:Command"),
        "arguments": effective("t:Actions/t:Exec/t:Arguments"),
        "working_directory": effective("t:Actions/t:Exec/t:WorkingDirectory"),
        "settings": {name: effective(f"t:Settings/t:{name}", SETTINGS_DEFAULTS.get(name, ""))
                     for name in ("Enabled", "MultipleInstancesPolicy", "ExecutionTimeLimit",
                                  "DisallowStartIfOnBatteries", "StopIfGoingOnBatteries", "WakeToRun")},
    }
    triggers = root.find("t:Triggers", NS)
    trigger_list = list(triggers) if triggers is not None else []
    summary["trigger_count"] = len(trigger_list)
    summary["triggers"] = [{
        "type": shown(trigger.tag.removeprefix(f"{{{XML_NAMESPACE}}}")),
        **{name: shown(_text(trigger, path)) or "<omitted>" for name, path in (
            ("interval", "t:Repetition/t:Interval"), ("start", "t:StartBoundary"),
            ("end", "t:EndBoundary"), ("duration", "t:Repetition/t:Duration"))},
        "enabled": shown(_text(trigger, "t:Enabled")) if trigger.find("t:Enabled", NS) is not None else "<omitted; default true>",
    } for trigger in trigger_list[:3]]
    if len(trigger_list) > 3:
        summary["triggers_omitted"] = len(trigger_list) - 3
    return json.dumps(summary, ensure_ascii=True, separators=(",", ":"))


def main(argv: list[str] | None = None, runner=subprocess.run, os_name: str = os.name) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo")
    parser.add_argument("--check", action="store_true", help="Check both quiet actions without changing either task")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0)
    if os_name != "nt":
        print("Quiet task setup requires Windows. Nothing changed.")
        return 2
    repo = Path(args.repo).resolve()
    attempted, verified = [], []
    try:
        actions = {worker: expected_action(repo, sys.executable, worker) for _, worker, _ in TASKS}
        remote = repo / "Codes" / "remote"
        scripts = [remote / name for name in ("quiet_task.py", "watch_and_run.py", "watch_diagnostics.py")]
        required = scripts + [Path(sys.executable).with_name(name) for name in ("python.exe", "pythonw.exe")]
        if any(not path.is_file() for path in required):
            raise ValueError("a sibling Python executable or one of the three mailbox scripts is missing")
        if not remote.resolve().is_relative_to(repo) or any(path.resolve().parent != remote.resolve() for path in scripts):
            raise ValueError("a mailbox script resolves outside this repository's Codes/remote directory")
        identities = _current_user(runner)
        before, errors = {}, []
        for name, worker, script in TASKS:
            root, problem = _query(runner, name)
            if root is None:
                errors.append(f'{name}: existing task could not be read ({problem})')
                continue
            before[name] = root
            problems = ownership_errors(root, repo, sys.executable, worker, script, actions[worker], identities)
            if args.check and not _quiet(root, actions[worker]):
                problems.append("the action is not configured for quiet operation")
            errors.extend(f"{name}: {problem}" for problem in problems)
        if errors:
            raise ValueError("; ".join(errors))
        if args.check:
            for name, _, _ in TASKS:
                print(f"{name} current task: " + task_summary(before[name]))
            print("Verified quiet actions for GLD watcher and GLD diagnostics. Nothing changed.")
            return 0
        for name, worker, script in TASKS:
            action = actions[worker]
            if _quiet(before[name], action):
                verified.append(name)
                continue
            # A second read prevents overwriting a task edited since preflight.
            latest, problem = _query(runner, name)
            if latest is None or ET.tostring(latest) != ET.tostring(before[name]):
                raise ValueError(f"{name}: task changed since preflight or could not be re-read; {problem}")
            task_run = subprocess.list2cmdline([action["command"]]) + " " + action["arguments"]
            attempted.append(name)
            done = _run(runner, ["schtasks", "/Change", "/TN", name, "/TR", task_run])
            if done.returncode != 0:
                raise ValueError(f'{name}: action change was not confirmed: ' +
                                 (decode_output(done.stderr) or decode_output(done.stdout)).strip())
            after, problem = _query(runner, name)
            if after is None:
                raise ValueError(f"{name}: action change accepted but read-back failed: {problem}")
            problems = ownership_errors(after, repo, sys.executable, worker, script, action, identities)
            if not _quiet(after, action):
                problems.append("the requested quiet action was not read back")
            changes = preservation_changes(before[name], after, action=action)
            if changes:
                problems.append("XML outside the action command and arguments changed: " + "; ".join(changes))
            if problems:
                raise ValueError(f"{name}: action change accepted but verification failed: " + "; ".join(problems))
            verified.append(name)
        print("Verified quiet actions for GLD watcher and GLD diagnostics; accounts, schedules, and settings retained.")
        print("The quiet wrapper sets each worker's working directory to this repository; Task Scheduler may omit its WorkingDirectory field.")
        print("Existing task instances were not stopped. Subsequent launches use the quiet worker.")
        return 0
    except (OSError, ValueError, ET.ParseError, subprocess.TimeoutExpired) as exc:
        print(f"Quiet task setup could not be verified: {type(exc).__name__}: {exc}")
        if attempted:
            print("Partial application is possible. Changes attempted: " + ", ".join(attempted) +
                  "; verified quiet: " + (", ".join(verified) or "none") + ". No rollback or task stop was attempted.")
        else:
            print("Nothing changed.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
