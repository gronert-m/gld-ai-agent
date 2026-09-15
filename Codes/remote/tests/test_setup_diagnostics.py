"""Windows setup is mocked; no scheduled task or diagnostic listener runs."""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import xml.etree.ElementTree as ET

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import request_run
import setup_diagnostics as setup
import watch_and_run as watcher

SID = "S-1-5-21-111-222-333-1001"


@pytest.fixture(autouse=True)
def windows_python(monkeypatch):
    monkeypatch.setattr(setup.sys, "executable", r"C:\Python313\python.exe")


def changed(xml, path, text):
    root = ET.fromstring(xml)
    root.find(path, setup.NS).text = text
    return ET.tostring(root, encoding="utf-16", xml_declaration=True)


def omitted(xml, *paths):
    root = ET.fromstring(xml)
    for path in paths:
        parent, child = path.rsplit("/", 1)
        node = root.find(parent, setup.NS)
        node.remove(node.find(child, setup.NS))
    return ET.tostring(root, encoding="utf-16", xml_declaration=True)


# Real Windows read-back omitted all four while retaining their default behavior.
DEFAULTED_FIELDS = (
    ("t:Triggers/t:TimeTrigger/t:Repetition/t:StopAtDurationEnd", "true"),
    ("t:Triggers/t:TimeTrigger/t:Enabled", "false"),
    ("t:Settings/t:Enabled", "false"),
    ("t:Principals/t:Principal/t:RunLevel", "HighestAvailable"),
)


class Scheduler:
    def __init__(self, task=None, watcher_task=None):
        self.task, self.watcher_task = task, watcher_task
        self.calls = []
        self.created = []
        self.create_code = 0
        self.after_create = lambda xml: xml
        self.listing_code = 0
        self.listing = None
        self.query_code = None

    def __call__(self, command, **kwargs):
        self.calls.append((command, kwargs))
        assert kwargs["stdin"] == subprocess.DEVNULL
        assert 0 < kwargs["timeout"] <= 15
        assert kwargs["capture_output"]
        if command[0] == "whoami":
            return SimpleNamespace(returncode=0, stdout=f'"DOMAIN\\user","{SID}"\r\n'.encode("utf-16"), stderr=b"")
        assert command[0] == "schtasks"
        if "/Query" in command and "/TN" not in command:
            listing = self.listing if self.listing is not None else ('"\\GLD diagnostics","N/A","Ready"\n' if self.task else "")
            return SimpleNamespace(returncode=self.listing_code, stdout=listing.encode(), stderr=b"listing unavailable")
        if "/Query" in command:
            task = self.task if command[command.index("/TN") + 1] == setup.TASK_NAME else self.watcher_task
            return SimpleNamespace(returncode=self.query_code if self.query_code is not None else (0 if task else 1),
                                   stdout=task or b"", stderr=b"task not found or inaccessible")
        assert "/Create" in command, "setup must never run, stop, delete, or modify the GLD watcher"
        assert command[command.index("/TN") + 1] == setup.TASK_NAME
        xml = Path(command[command.index("/XML") + 1]).read_bytes()
        self.created.append(xml)
        if self.create_code == 0:
            self.task = self.after_create(xml)
        return SimpleNamespace(returncode=self.create_code, stdout=b"accepted", stderr=b"registration refused")


@pytest.fixture
def repo(tmp_path):
    repo = tmp_path / "R&D survey repo"
    folder = repo / "Codes" / "remote"
    folder.mkdir(parents=True)
    (folder / "watch_diagnostics.py").write_text("# listener fixture; never executed\n")
    return repo


def definition(repo, power=None):
    return setup.task_xml(setup.expected_action(repo, sys.executable), SID,
                          setup.DEFAULT_POWER if power is None else power)


def test_new_task_is_direct_python_current_user_and_verified_after_creation(repo, capsys):
    power = {"DisallowStartIfOnBatteries": "false", "StopIfGoingOnBatteries": "false", "WakeToRun": "true"}
    scheduler = Scheduler(watcher_task=definition(repo, power))
    assert setup.main([str(repo)], runner=scheduler, os_name="nt") == 0
    assert len(scheduler.created) == 1
    create = next(command for command, _ in scheduler.calls if "/Create" in command)
    assert "/F" not in create and "/RU" not in create and "/RP" not in create
    assert not Path(create[create.index("/XML") + 1]).exists(), "temporary XML should be removed"
    actual = ET.fromstring(scheduler.task)
    assert setup.verification_errors(actual, setup.expected_action(repo, sys.executable), SID) == []
    assert setup.power_settings(actual) == power
    assert scheduler.calls[-1][0] == ["schtasks", "/Query", "/TN", setup.TASK_NAME, "/XML"]
    assert 'Verified "GLD diagnostics"' in capsys.readouterr().out


def test_xml_preserves_quoted_windows_paths_and_escapes_ampersands():
    action = {"command": r"C:\Program Files\Python & Tools\python.exe",
              "arguments": subprocess.list2cmdline([r"C:\Survey & Lab\Codes\remote\watch_diagnostics.py",
                                                       "--repo", "C:\\Survey & Lab\\"]),
              "working_directory": "C:\\Survey & Lab\\"}
    xml = setup.task_xml(action, SID, setup.DEFAULT_POWER)
    assert "&amp;" in xml.decode("utf-16")
    root = ET.fromstring(xml)
    assert setup._text(root, "t:Actions/t:Exec/t:Command") == action["command"]
    assert setup._text(root, "t:Actions/t:Exec/t:Arguments") == action["arguments"]
    assert root.find("t:Actions", setup.NS).attrib["Context"] == "CurrentUser"


def test_already_verified_task_is_idempotent_and_needs_no_create(repo, capsys):
    scheduler = Scheduler(task=definition(repo))
    assert setup.main([str(repo)], runner=scheduler, os_name="nt") == 0
    assert not scheduler.created
    assert 'Verified "GLD diagnostics"' in capsys.readouterr().out


@pytest.mark.parametrize("flags", [[], ["--check"]])
def test_diagnostic_setup_preserves_verified_background_action(repo, flags):
    action = setup.quiet_action(repo, sys.executable, "diagnostics")
    scheduler = Scheduler(task=setup.task_xml(action, SID, setup.DEFAULT_POWER))
    assert setup.main([str(repo), *flags], runner=scheduler, os_name="nt") == 0
    assert not scheduler.created
    assert setup.verification_errors(ET.fromstring(scheduler.task), action, SID) == []


def test_diagnostic_setup_rejects_background_action_for_wrong_worker(repo):
    action = setup.quiet_action(repo, sys.executable, "watcher")
    scheduler = Scheduler(task=setup.task_xml(action, SID, setup.DEFAULT_POWER))
    assert setup.main([str(repo)], runner=scheduler, os_name="nt") == 1
    assert not scheduler.created


@pytest.mark.parametrize("missing", [False, True])
def test_background_action_uses_launcher_directory_when_scheduler_clears_it(repo, missing):
    action = setup.quiet_action(repo, sys.executable, "diagnostics")
    xml = setup.task_xml(action, SID, setup.DEFAULT_POWER)
    path = "t:Actions/t:Exec/t:WorkingDirectory"
    xml = omitted(xml, path) if missing else changed(xml, path, "")
    scheduler = Scheduler(task=xml)
    assert setup.main([str(repo), "--check"], runner=scheduler, os_name="nt") == 0
    assert not scheduler.created


def test_background_action_still_rejects_conflicting_nonempty_directory(repo):
    action = setup.quiet_action(repo, sys.executable, "diagnostics")
    xml = changed(setup.task_xml(action, SID, setup.DEFAULT_POWER),
                  "t:Actions/t:Exec/t:WorkingDirectory", r"C:\Other")
    scheduler = Scheduler(task=xml)
    assert setup.main([str(repo), "--check"], runner=scheduler, os_name="nt") == 1
    assert not scheduler.created


def test_direct_python_action_still_requires_the_repository_directory(repo):
    scheduler = Scheduler(task=omitted(definition(repo), "t:Actions/t:Exec/t:WorkingDirectory"))
    assert setup.main([str(repo), "--check"], runner=scheduler, os_name="nt") == 1
    assert not scheduler.created


def test_windows_readback_can_omit_documented_defaults_after_registration(repo, capsys):
    scheduler = Scheduler()
    scheduler.after_create = lambda xml: omitted(xml, *(path for path, _ in DEFAULTED_FIELDS))
    assert setup.main([str(repo)], runner=scheduler, os_name="nt") == 0
    assert len(scheduler.created) == 1
    root = ET.fromstring(scheduler.task)
    assert all(root.find(path, setup.NS) is None for path, _ in DEFAULTED_FIELDS)
    assert 'Verified "GLD diagnostics"' in capsys.readouterr().out

    # The next maintenance check must accept the same stored task without a rewrite.
    scheduler.created.clear()
    assert setup.main([str(repo), "--check"], runner=scheduler, os_name="nt") == 0
    assert not scheduler.created
    assert 'Verified "GLD diagnostics"' in capsys.readouterr().out


@pytest.mark.parametrize("path,conflicting_value", DEFAULTED_FIELDS)
@pytest.mark.parametrize("empty", [False, True])
def test_explicit_conflicting_or_empty_values_do_not_receive_defaults(repo, capsys, path, conflicting_value, empty):
    value = "" if empty else conflicting_value
    scheduler = Scheduler()
    scheduler.after_create = lambda xml: changed(xml, path, value)
    assert setup.main([str(repo)], runner=scheduler, os_name="nt") == 1
    output = capsys.readouterr().out
    assert 'Verified "GLD diagnostics"' not in output
    assert f"{path.replace('t:', '')} is {value!r}; expected" in output


@pytest.mark.parametrize("path", [
    "t:Triggers/t:TimeTrigger/t:Repetition/t:Interval",
    "t:Settings/t:ExecutionTimeLimit",
])
def test_missing_nondefault_schedule_and_limit_still_fail_verification(repo, capsys, path):
    scheduler = Scheduler(task=omitted(definition(repo), path))
    assert setup.main([str(repo), "--check"], runner=scheduler, os_name="nt") == 1
    assert not scheduler.created
    output = capsys.readouterr().out
    assert f"{path.replace('t:', '')} is missing; expected" in output
    assert 'Verified "GLD diagnostics"' not in output


def test_owned_task_updates_interval_and_preserves_its_own_power_settings(repo):
    power = {"DisallowStartIfOnBatteries": "false", "StopIfGoingOnBatteries": "true", "WakeToRun": "false"}
    old = changed(definition(repo, power), "t:Triggers/t:TimeTrigger/t:Repetition/t:Interval", "PT10M")
    scheduler = Scheduler(task=old, watcher_task=definition(repo, {name: "true" for name in setup.POWER_SETTINGS}))
    assert setup.main([str(repo)], runner=scheduler, os_name="nt") == 0
    create = next(command for command, _ in scheduler.calls if "/Create" in command)
    assert "/F" in create
    assert setup.power_settings(ET.fromstring(scheduler.task)) == power
    assert not any(setup.WATCHER_TASK_NAME in command for command, _ in scheduler.calls)


@pytest.mark.parametrize("path,text", [
    ("t:Actions/t:Exec/t:Command", r"C:\Other\python.exe"),
    ("t:Actions/t:Exec/t:Arguments", r"C:\Other\watch_diagnostics.py --repo C:\Other"),
    ("t:Principals/t:Principal/t:UserId", "S-1-5-21-999-1001"),
    ("t:Principals/t:Principal/t:LogonType", "Password"),
])
def test_existing_unrelated_task_is_never_overwritten(repo, capsys, path, text):
    scheduler = Scheduler(task=changed(definition(repo), path, text))
    assert setup.main([str(repo)], runner=scheduler, os_name="nt") == 1
    assert not scheduler.created
    assert "not this installation" in capsys.readouterr().out


def test_extra_action_prevents_taking_over_an_existing_task(repo):
    root = ET.fromstring(definition(repo))
    ET.SubElement(root.find("t:Actions", setup.NS), f"{{{setup.XML_NAMESPACE}}}Exec")
    scheduler = Scheduler(task=ET.tostring(root, encoding="utf-16"))
    assert setup.main([str(repo)], runner=scheduler, os_name="nt") == 1
    assert not scheduler.created


@pytest.mark.parametrize("change", ["wrong_interval", "wrong_repo", "wrong_user", "disabled", "finite_duration", "future_start", "no_readback"])
def test_create_success_without_exact_readback_is_not_reported_as_verified(repo, capsys, change):
    scheduler = Scheduler()

    def corrupt(xml):
        if change == "no_readback":
            return None
        root = ET.fromstring(xml)
        fields = {
            "wrong_interval": ("t:Triggers/t:TimeTrigger/t:Repetition/t:Interval", "PT2M"),
            "wrong_repo": ("t:Actions/t:Exec/t:Arguments", "other.py --repo C:\\other"),
            "wrong_user": ("t:Principals/t:Principal/t:UserId", "S-1-5-21-42-1001"),
            "disabled": ("t:Settings/t:Enabled", "false"),
            "future_start": ("t:Triggers/t:TimeTrigger/t:StartBoundary", "2099-01-01T00:00:00"),
        }
        if change == "finite_duration":
            ET.SubElement(root.find("t:Triggers/t:TimeTrigger/t:Repetition", setup.NS),
                          f"{{{setup.XML_NAMESPACE}}}Duration").text = "PT2M"
        else:
            path, text = fields[change]
            root.find(path, setup.NS).text = text
        return ET.tostring(root, encoding="utf-16")

    scheduler.after_create = corrupt
    assert setup.main([str(repo)], runner=scheduler, os_name="nt") == 1
    assert len(scheduler.created) == 1
    assert 'Verified "GLD diagnostics"' not in capsys.readouterr().out


def test_missing_watcher_uses_normal_battery_and_wake_defaults(repo):
    scheduler = Scheduler()
    assert setup.main([str(repo)], runner=scheduler, os_name="nt") == 0
    assert setup.power_settings(ET.fromstring(scheduler.task)) == setup.DEFAULT_POWER


@pytest.mark.parametrize("partial", [{}, {"WakeToRun": "true"}])
def test_omitted_watcher_power_fields_are_normalized_before_readback(repo, partial):
    scheduler = Scheduler(watcher_task=definition(repo, partial))
    assert setup.main([str(repo)], runner=scheduler, os_name="nt") == 0
    expected = setup.DEFAULT_POWER | partial
    assert setup.power_settings(ET.fromstring(scheduler.created[0])) == expected
    assert setup.power_settings(ET.fromstring(scheduler.task)) == expected


def test_check_is_read_only_and_requires_the_intended_configuration(repo):
    good = Scheduler(task=definition(repo))
    assert setup.main([str(repo), "--check"], runner=good, os_name="nt") == 0
    bad = Scheduler(task=changed(definition(repo), "t:Triggers/t:TimeTrigger/t:Repetition/t:Interval", "PT5M"))
    assert setup.main([str(repo), "--check"], runner=bad, os_name="nt") == 1
    missing = Scheduler()
    assert setup.main([str(repo), "--check"], runner=missing, os_name="nt") == 1
    assert not good.created and not bad.created and not missing.created


def test_failed_query_of_existing_or_unknown_task_does_not_force_create(repo):
    for scheduler in (Scheduler(task=definition(repo)), Scheduler()):
        scheduler.query_code = 1
        if scheduler.task is None:
            scheduler.listing_code = 1
        assert setup.main([str(repo)], runner=scheduler, os_name="nt") == 1
        assert not scheduler.created


def test_refused_create_and_malformed_definition_are_honest_failures(repo, capsys):
    scheduler = Scheduler()
    scheduler.create_code = 1
    assert setup.main([str(repo)], runner=scheduler, os_name="nt") == 1
    malformed = Scheduler(task=b"not xml")
    assert setup.main([str(repo)], runner=malformed, os_name="nt") == 1
    assert not malformed.created
    assert 'Verified "GLD diagnostics"' not in capsys.readouterr().out


def test_timeout_nonwindows_and_missing_listener_never_register_task(repo):
    def timeout(command, **kwargs):
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])
    assert setup.main([str(repo)], runner=timeout, os_name="nt") == 1
    scheduler = Scheduler()
    assert setup.main([str(repo)], runner=scheduler, os_name="posix") == 2
    assert setup.main([str(repo / "absent")], runner=scheduler, os_name="nt") == 2
    assert not scheduler.calls


@pytest.mark.parametrize("command,script", [("setup-diagnostics", "setup_diagnostics.py"),
                                           ("setup-quiet-tasks", "setup_quiet_tasks.py")])
def test_remote_command_and_flag_allowlists_agree_and_do_not_add_chat(repo, tmp_path, monkeypatch, command, script):
    assert command in request_run.COMMANDS
    assert command in watcher.MAINTENANCE_COMMANDS
    assert watcher.ALLOWED_REQUEST_FLAGS[command] == {"--check"}
    assert set(request_run.COMMANDS) == set(watcher._launchers())
    monkeypatch.setattr(watcher, "RESULTS", tmp_path / "results")
    seen = []

    def child(command, **kwargs):
        seen.append(command)
        return SimpleNamespace(returncode=0, stdout="verified", stderr="")

    for index, flags in enumerate(([], ["--check"])):
        result = watcher.run_request({"id": f"good{index}", "command": command,
                                      "survey": str(repo), "args": flags}, runner=child)
        assert result["exit_code"] == 0
    assert all("--no-chat" not in command for command in seen)
    assert all(argv[1].endswith(script) for argv in seen)
    refused = watcher.run_request({"id": "bad", "command": command, "survey": str(repo),
                                   "args": ["--minutes=2"]}, runner=child)
    assert "refused" in refused and len(seen) == 2
    assert not any((tmp_path / "results").glob("*/artifacts"))
