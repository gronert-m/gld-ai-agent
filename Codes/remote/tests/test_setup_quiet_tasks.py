"""Exercise task migration using XML and a fake Windows scheduler; no task runs."""
from pathlib import Path, PureWindowsPath
import json
import subprocess
import sys
from types import SimpleNamespace
import xml.etree.ElementTree as ET

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import setup_diagnostics
import setup_quiet_tasks as setup

SID = "S-1-5-21-111-222-333-1001"
ACCOUNT = r"DOMAIN\alice"


@pytest.fixture
def installation(tmp_path, monkeypatch):
    repo = tmp_path / "Survey & Lab"
    folder = repo / "Codes" / "remote"
    folder.mkdir(parents=True)
    for name in ("quiet_task.py", "watch_and_run.py", "watch_diagnostics.py"):
        (folder / name).touch()
    python = tmp_path / "Python with spaces" / "python.exe"
    python.parent.mkdir()
    python.touch()
    python.with_name("pythonw.exe").touch()
    monkeypatch.setattr(sys, "executable", str(python))
    monkeypatch.setenv("SystemRoot", r"C:\Windows")
    return repo, str(python)


def task_xml(repo, python, worker, *, quiet=False, direct=False, account=SID):
    if quiet:
        action = setup.expected_action(repo, python, worker)
    elif worker == "diagnostics":
        action = setup_diagnostics.expected_action(repo, python)
    elif direct:
        action = {"command": python, "arguments": subprocess.list2cmdline([str(repo / "Codes/remote/watch_and_run.py")]),
                  "working_directory": str(repo)}
    else:
        action = {"command": r"C:\WINDOWS\system32\cmd.EXE",
                  "arguments": f'/c cd /d "{repo}" && python Codes\\remote\\watch_and_run.py',
                  "working_directory": str(repo.parent)}
    root = ET.fromstring(setup_diagnostics.task_xml(action, account, {
        "DisallowStartIfOnBatteries": "true", "StopIfGoingOnBatteries": "false", "WakeToRun": "false"}))
    root.find("t:Triggers/t:TimeTrigger/t:Repetition/t:Interval", setup.NS).text = "PT5M" if worker == "watcher" else "PT1M"
    root.find("t:Settings/t:ExecutionTimeLimit", setup.NS).text = "PT72H" if worker == "watcher" else "PT3M"
    root.find("t:Principals/t:Principal/t:RunLevel", setup.NS).text = "HighestAvailable" if worker == "watcher" else "LeastPrivilege"
    return ET.tostring(root, encoding="utf-16")


def modify(xml, path, value):
    root = ET.fromstring(xml)
    root.find(path, setup.NS).text = value
    return ET.tostring(root, encoding="utf-16")


class Scheduler:
    def __init__(self, repo, python, *, quiet=False, direct=False):
        self.tasks = {name: task_xml(repo, python, worker, quiet=quiet, direct=direct,
                                   account=ACCOUNT if worker == "watcher" else SID)
                      for name, worker, _ in setup.TASKS}
        self.calls, self.changed = [], []
        self.fail_change = None
        self.after_change = lambda name, xml: xml
        self.on_query = lambda name, xml: xml

    def __call__(self, command, **kwargs):
        self.calls.append(command)
        assert kwargs["stdin"] == subprocess.DEVNULL
        assert kwargs["capture_output"] and 0 < kwargs["timeout"] <= 15
        if command == ["whoami", "/user", "/fo", "csv", "/nh"]:
            return SimpleNamespace(returncode=0, stdout=f'"{ACCOUNT}","{SID}"\r\n'.encode("utf-16"), stderr=b"")
        assert command[0] == "schtasks"
        name = command[command.index("/TN") + 1]
        assert name in {name for name, _, _ in setup.TASKS}
        if "/Query" in command:
            assert command == ["schtasks", "/Query", "/TN", name, "/XML"]
            xml = self.on_query(name, self.tasks.get(name))
            return SimpleNamespace(returncode=0 if xml else 1, stdout=xml or b"", stderr=b"unreadable")
        assert command[:5] == ["schtasks", "/Change", "/TN", name, "/TR"]
        assert len(command) == 6, "only /TR may be changed; never create, stop, account, or settings options"
        self.changed.append(name)
        if name == self.fail_change:
            return SimpleNamespace(returncode=1, stdout=b"", stderr=b"change refused")
        # Windows stores the executable separately from its argument string.
        executable, arguments = setup._argv(command[5])[0], subprocess.list2cmdline(setup._argv(command[5])[1:])
        root = ET.fromstring(self.tasks[name])
        root.find("t:Actions/t:Exec/t:Command", setup.NS).text = executable
        root.find("t:Actions/t:Exec/t:Arguments", setup.NS).text = arguments
        self.tasks[name] = self.after_change(name, ET.tostring(root, encoding="utf-16"))
        return SimpleNamespace(returncode=0, stdout=b"changed", stderr=b"")


def test_legacy_and_diagnostic_change_only_actions_after_both_preflight(installation, capsys):
    repo, python = installation
    scheduler = Scheduler(repo, python)
    originals = {name: setup.preserved_xml(ET.fromstring(xml)) for name, xml in scheduler.tasks.items()}
    assert setup.main([str(repo)], runner=scheduler, os_name="nt") == 0
    assert scheduler.changed == ["GLD watcher", "GLD diagnostics"]
    first_change = next(index for index, command in enumerate(scheduler.calls) if "/Change" in command)
    assert all(["schtasks", "/Query", "/TN", name, "/XML"] in scheduler.calls[:first_change]
               for name, _, _ in setup.TASKS)
    for name, worker, _ in setup.TASKS:
        root = ET.fromstring(scheduler.tasks[name])
        assert setup.preserved_xml(root) == originals[name]
        assert setup._quiet(root, setup.expected_action(repo, python, worker))
    assert "Verified quiet actions" in capsys.readouterr().out


@pytest.mark.parametrize("check", [False, True])
def test_quiet_tasks_are_idempotent_even_with_different_retained_settings(installation, check):
    repo, python = installation
    scheduler = Scheduler(repo, python, quiet=True)
    assert setup.main([str(repo)] + (["--check"] if check else []), runner=scheduler, os_name="nt") == 0
    assert not scheduler.changed


def test_check_of_owned_nonquiet_tasks_is_read_only(installation, capsys):
    repo, python = installation
    scheduler = Scheduler(repo, python)
    assert setup.main([str(repo), "--check"], runner=scheduler, os_name="nt") == 1
    assert not scheduler.changed
    assert "not configured for quiet operation" in capsys.readouterr().out


def test_direct_same_installation_watcher_is_recognized(installation):
    repo, python = installation
    scheduler = Scheduler(repo, python, direct=True)
    assert setup.main([str(repo)], runner=scheduler, os_name="nt") == 0


@pytest.mark.parametrize("path,value", [
    ("t:Actions/t:Exec/t:Command", r"C:\Elsewhere\python.exe"),
    ("t:Actions/t:Exec/t:Arguments", r"C:\Elsewhere\watch_diagnostics.py --repo C:\Elsewhere"),
    ("t:Principals/t:Principal/t:UserId", "S-1-5-21-999-1001"),
    ("t:Principals/t:Principal/t:UserId", "alice"),
    ("t:Principals/t:Principal/t:LogonType", "Password"),
])
def test_foreign_second_task_refuses_before_first_change(installation, path, value):
    repo, python = installation
    scheduler = Scheduler(repo, python)
    scheduler.tasks["GLD diagnostics"] = modify(scheduler.tasks["GLD diagnostics"], path, value)
    assert setup.main([str(repo)], runner=scheduler, os_name="nt") == 1
    assert not scheduler.changed


def test_multi_action_second_task_refuses_before_first_change(installation):
    repo, python = installation
    scheduler = Scheduler(repo, python)
    root = ET.fromstring(scheduler.tasks["GLD diagnostics"])
    ET.SubElement(root.find("t:Actions", setup.NS), f"{{{setup.XML_NAMESPACE}}}Exec")
    scheduler.tasks["GLD diagnostics"] = ET.tostring(root)
    assert setup.main([str(repo)], runner=scheduler, os_name="nt") == 1
    assert not scheduler.changed


@pytest.mark.parametrize("missing", ["pythonw.exe", "python.exe", "quiet_task.py", "watch_diagnostics.py", "watch_and_run.py", "GLD diagnostics"])
def test_all_dependencies_and_both_tasks_must_exist_before_changes(installation, missing):
    repo, python = installation
    scheduler = Scheduler(repo, python)
    if missing == "GLD diagnostics":
        scheduler.tasks.pop(missing)
    elif missing.endswith(".exe"):
        Path(python).with_name(missing).unlink()
    else:
        (repo / "Codes/remote" / missing).unlink()
    assert setup.main([str(repo)], runner=scheduler, os_name="nt") == 1
    assert not scheduler.changed


@pytest.mark.parametrize("script", ["quiet_task.py", "watch_and_run.py", "watch_diagnostics.py"])
def test_external_script_symlink_is_refused_before_both_changes(installation, tmp_path, script, capsys):
    repo, python = installation
    scheduler = Scheduler(repo, python)
    external = tmp_path / script
    external.touch()
    path = repo / "Codes/remote" / script
    path.unlink()
    path.symlink_to(external)
    assert setup.main([str(repo)], runner=scheduler, os_name="nt") == 1
    assert not scheduler.calls
    assert "resolves outside" in capsys.readouterr().out


def test_external_remote_directory_symlink_is_also_refused(installation, tmp_path):
    repo, python = installation
    scheduler = Scheduler(repo, python)
    remote = repo / "Codes/remote"
    external = tmp_path / "foreign remote"
    remote.rename(external)
    remote.symlink_to(external, target_is_directory=True)
    assert setup.main([str(repo)], runner=scheduler, os_name="nt") == 1
    assert not scheduler.calls


@pytest.mark.parametrize("failure", ["command", "readback", "wrong_action", "settings", "working_directory", "privileges", "schedule"])
def test_second_failure_reports_partial_application_without_rollback(installation, capsys, failure):
    repo, python = installation
    scheduler = Scheduler(repo, python)
    if failure == "command":
        scheduler.fail_change = "GLD diagnostics"
    else:
        def after(name, xml):
            if name != "GLD diagnostics":
                return xml
            if failure == "readback":
                return None
            field, value = {
                "wrong_action": ("t:Actions/t:Exec/t:Arguments", "wrong.py"),
                "settings": ("t:Settings/t:StopIfGoingOnBatteries", "true"),
                "working_directory": ("t:Actions/t:Exec/t:WorkingDirectory", "C:\\Other"),
                "privileges": ("t:Principals/t:Principal/t:RunLevel", "HighestAvailable"),
                "schedule": ("t:Triggers/t:TimeTrigger/t:Repetition/t:Interval", "PT2M"),
            }[failure]
            return modify(xml, field, value)
        scheduler.after_change = after
    assert setup.main([str(repo)], runner=scheduler, os_name="nt") == 1
    assert scheduler.changed == ["GLD watcher", "GLD diagnostics"]
    output = capsys.readouterr().out
    assert "Partial application is possible" in output and "verified quiet: GLD watcher." in output
    assert "Verified quiet actions" not in output
    if failure == "settings":
        assert "Task/Settings/StopIfGoingOnBatteries: 'false' -> 'true'" in output
    elif failure == "working_directory":
        assert "Task/Actions/Exec/WorkingDirectory:" in output and "Other" in output


@pytest.mark.parametrize("empty_element", [False, True])
def test_change_may_clear_repo_working_directory_for_verified_quiet_action(installation, capsys, empty_element):
    repo, python = installation
    scheduler = Scheduler(repo, python)
    def clear(name, xml):
        if name != "GLD diagnostics":
            return xml
        root = ET.fromstring(xml)
        execution = root.find("t:Actions/t:Exec", setup.NS)
        directory = execution.find("t:WorkingDirectory", setup.NS)
        if empty_element:
            directory.text = ""
        else:
            execution.remove(directory)
        return ET.tostring(root)
    scheduler.after_change = clear
    assert setup.main([str(repo)], runner=scheduler, os_name="nt") == 0
    assert setup._text(ET.fromstring(scheduler.tasks["GLD diagnostics"]), "t:Actions/t:Exec/t:WorkingDirectory") == ""
    output = capsys.readouterr().out
    assert "wrapper sets each worker's working directory" in output
    assert "working directories retained" not in output


def test_clearing_foreign_legacy_working_directory_is_still_rejected(installation, capsys):
    repo, python = installation
    scheduler = Scheduler(repo, python)
    def clear(name, xml):
        if name == "GLD watcher":
            root = ET.fromstring(xml)
            execution = root.find("t:Actions/t:Exec", setup.NS)
            execution.remove(execution.find("t:WorkingDirectory", setup.NS))
            return ET.tostring(root)
        return xml
    scheduler.after_change = clear
    assert setup.main([str(repo)], runner=scheduler, os_name="nt") == 1
    assert scheduler.changed == ["GLD watcher"]
    assert "Task/Actions/Exec/WorkingDirectory:" in capsys.readouterr().out


def test_cleared_working_directory_is_not_ignored_for_unrecognized_action(installation):
    repo, python = installation
    before = ET.fromstring(task_xml(repo, python, "diagnostics"))
    after = ET.fromstring(task_xml(repo, python, "diagnostics"))
    execution = after.find("t:Actions/t:Exec", setup.NS)
    execution.remove(execution.find("t:WorkingDirectory", setup.NS))
    assert any("WorkingDirectory" in change for change in setup.preservation_changes(
        before, after, action=setup.expected_action(repo, python, "diagnostics")))


@pytest.mark.parametrize("initially_omitted", [False, True])
def test_empty_and_omitted_working_directories_are_equivalent_for_quiet_action(installation, initially_omitted):
    repo, python = installation
    scheduler = Scheduler(repo, python)
    root = ET.fromstring(scheduler.tasks["GLD diagnostics"])
    execution = root.find("t:Actions/t:Exec", setup.NS)
    directory = execution.find("t:WorkingDirectory", setup.NS)
    directory.text = ""
    if initially_omitted:
        execution.remove(directory)
    scheduler.tasks["GLD diagnostics"] = ET.tostring(root)
    def swap(name, xml):
        if name == "GLD diagnostics":
            root = ET.fromstring(xml)
            execution = root.find("t:Actions/t:Exec", setup.NS)
            if initially_omitted:
                ET.SubElement(execution, f"{{{setup.XML_NAMESPACE}}}WorkingDirectory")
            else:
                execution.remove(execution.find("t:WorkingDirectory", setup.NS))
            return ET.tostring(root)
        return xml
    scheduler.after_change = swap
    assert setup.main([str(repo)], runner=scheduler, os_name="nt") == 0


def test_check_prints_current_identifiers_settings_action_and_omitted_workdir(installation, capsys):
    repo, python = installation
    scheduler = Scheduler(repo, python, quiet=True)
    root = ET.fromstring(scheduler.tasks["GLD diagnostics"])
    execution = root.find("t:Actions/t:Exec", setup.NS)
    execution.remove(execution.find("t:WorkingDirectory", setup.NS))
    scheduler.tasks["GLD diagnostics"] = ET.tostring(root)
    assert setup.main([str(repo), "--check"], runner=scheduler, os_name="nt") == 0
    assert not scheduler.changed
    output = capsys.readouterr().out
    line = next(line for line in output.splitlines() if line.startswith("GLD diagnostics current task: "))
    summary = json.loads(line.split(" current task: ", 1)[1])
    assert summary["principal_id"] == summary["action_context"] == "CurrentUser"
    assert summary["account"] == SID and summary["logon_type"] == "InteractiveToken"
    assert summary["working_directory"] == "<omitted>"
    assert summary["settings"]["ExecutionTimeLimit"] == "PT3M"
    assert summary["settings"]["StopIfGoingOnBatteries"] == "false"
    assert summary["triggers"][0]["interval"] == "PT1M"
    assert summary["command"].endswith("pythonw.exe")
    assert "--worker diagnostics" in summary["arguments"]


def test_check_never_dumps_unrecognized_task_arguments(installation, capsys):
    repo, python = installation
    scheduler = Scheduler(repo, python, quiet=True)
    scheduler.tasks["GLD diagnostics"] = modify(scheduler.tasks["GLD diagnostics"],
                                               "t:Actions/t:Exec/t:Arguments", "foreign.py --secret do-not-publish")
    assert setup.main([str(repo), "--check"], runner=scheduler, os_name="nt") == 1
    assert not scheduler.changed
    output = capsys.readouterr().out
    assert "do-not-publish" not in output and "--secret" not in output
    assert "current task:" not in output


def test_preservation_errors_are_bounded_and_do_not_dump_custom_xml(installation):
    repo, python = installation
    before = ET.fromstring(task_xml(repo, python, "diagnostics"))
    after = ET.fromstring(task_xml(repo, python, "diagnostics"))
    ET.SubElement(after, f"{{{setup.XML_NAMESPACE}}}Data").text = "private-custom-content" * 1000
    for index in range(20):
        ET.SubElement(after.find("t:Settings", setup.NS), f"{{{setup.XML_NAMESPACE}}}Extra{index}").text = "x" * 1000
    changes = setup.preservation_changes(before, after)
    assert len(changes) == 13 and "additional changed fields omitted" in changes[-1]
    assert "private-custom-content" not in "; ".join(changes)
    assert "[clipped]" in "; ".join(changes)
    assert len("; ".join(changes)) < 3000


def test_readback_normalizes_only_documented_omitted_defaults(installation):
    repo, python = installation
    scheduler = Scheduler(repo, python)
    def normalize(name, xml):
        root = ET.fromstring(xml)
        for path in setup_diagnostics.OMITTED_DEFAULTS:
            parent, child = path.rsplit("/", 1)
            node = root.find(parent, setup.NS)
            element = node.find(child, setup.NS)
            if element.text == setup_diagnostics.OMITTED_DEFAULTS[path]:
                node.remove(element)
        ET.SubElement(root.find("t:Settings", setup.NS), f"{{{setup.XML_NAMESPACE}}}Hidden").text = "0"
        return ET.tostring(root)
    scheduler.after_change = normalize
    assert setup.main([str(repo)], runner=scheduler, os_name="nt") == 0


def test_task_edited_after_preflight_is_not_overwritten(installation, capsys):
    repo, python = installation
    scheduler = Scheduler(repo, python)
    seen = 0
    def edit(name, xml):
        nonlocal seen
        if name == "GLD watcher":
            seen += 1
            if seen == 2:
                return modify(xml, "t:Settings/t:WakeToRun", "true")
        return xml
    scheduler.on_query = edit
    assert setup.main([str(repo)], runner=scheduler, os_name="nt") == 1
    assert not scheduler.changed
    assert "changed since preflight" in capsys.readouterr().out


def test_windows_path_quoting_matches_fixed_tr_action_without_shell():
    repo = PureWindowsPath(r"C:\Users\Alice\Survey & Lab")
    python = r"C:\Program Files\Python 3\python.exe"
    action = setup.expected_action(repo, python, "watcher")
    tr = subprocess.list2cmdline([action["command"]]) + " " + action["arguments"]
    assert tr.startswith('"C:\\Program Files\\Python 3\\pythonw.exe" ')
    assert setup._argv(tr) == [r"C:\Program Files\Python 3\pythonw.exe",
                              str(repo / "Codes/remote/quiet_task.py"), "--worker", "watcher", "--repo", str(repo)]
    assert setup._legacy_cmd(r"C:\WINDOWS\system32\cmd.EXE",
                             f'/c cd /d "{repo}" && python Codes\\remote\\watch_and_run.py', repo, python)


def test_actual_legacy_unquoted_windows_watcher_action_is_recognized():
    repo = PureWindowsPath(r"C:\Users\wb510859\GitHub\gld-ai-agent")
    assert setup._legacy_cmd(r"C:\WINDOWS\system32\cmd.EXE",
                             f"/c cd /d {repo} && python Codes\\remote\\watch_and_run.py",
                             repo, r"C:\Python\python.exe")


@pytest.mark.parametrize("suffix", [" && whoami", " | more", " > out.txt", " --other", " & exit", " %MORE%"])
def test_legacy_action_extra_shell_or_script_operations_are_refused(suffix):
    repo = PureWindowsPath(r"C:\Users\alice\repo")
    assert not setup._legacy_cmd("cmd", f"/c cd /d {repo} && python Codes\\remote\\watch_and_run.py" + suffix,
                                 repo, r"C:\Python\python.exe")


def test_timeout_and_nonwindows_never_mutate(installation):
    repo, python = installation
    def timeout(command, **kwargs):
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])
    assert setup.main([str(repo)], runner=timeout, os_name="nt") == 1
    scheduler = Scheduler(repo, python)
    assert setup.main([str(repo)], runner=scheduler, os_name="posix") == 2
    assert not scheduler.calls
