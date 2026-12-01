"""The answer-key mailbox command: the consent, the launch, the PDF order,
the wheel cache, the batch and the mAI Factory callable.

Every PDF, survey folder, harness run, pip run and gateway reply here is
INVENTED. A fake runner takes the place of pip and of the harness process,
and a fake wb_auth takes the place of the bank sign-in. No test installs a
package, makes a model call or opens a network connection.
"""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "answer_key"))
import gateway_completion as gc
import request_run
import run_answer_key as ak
import watch_and_run as watcher

NOW = datetime(2026, 11, 30, 21, 0)


def pdf_at(root: Path, *parts: str) -> Path:
    path = root.joinpath(*parts)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"%PDF-1.4 INVENTED")
    return path


# The watcher.

def test_the_watcher_refuses_the_answer_key_without_consent(tmp_path, monkeypatch):
    monkeypatch.setattr(watcher, "RESULTS", tmp_path / "results")
    for consent in ([], ["labels"], ["harmonization"]):
        status = watcher.run_request(
            {"id": f"ak-{len(consent)}", "command": "answer-key",
             "survey": str(tmp_path), "args": [], "billable_ok": consent},
            runner=lambda *a, **k: pytest.fail("must not launch"))
        assert status["exit_code"] is None
        assert "answer-key" in status["refused"]
        assert "No model call" in status["refused"]


def test_the_watcher_launches_the_answer_key_with_consent(tmp_path, monkeypatch):
    monkeypatch.setattr(watcher, "RESULTS", tmp_path / "results")
    monkeypatch.setattr(watcher, "_copy_artifacts",
                        lambda *a, **k: pytest.fail("no artifact sweep"))
    seen = {}

    def run(command, **kwargs):
        seen.update(command=command, kwargs=kwargs)
        return subprocess.CompletedProcess(command, 0, "RESULT: 1 done", "")
    args = ["--workers=3", "--deadline=23:40", "--limit=4", "--redo"]
    status = watcher.run_request(
        {"id": "ak", "command": "answer-key", "survey": str(tmp_path),
         "args": args, "billable_ok": ["answer-key"], "requested_by": "x"},
        runner=run)
    assert status["exit_code"] == 0
    assert status["billable_ok"] == ["answer-key"]
    command = seen["command"]
    assert Path(command[1]).name == "run_answer_key.py"
    assert command[2] == str(tmp_path)
    assert command[3:7] == args
    assert "--consent-recorded" in command
    assert "--no-chat" not in command
    out = command[command.index("--out") + 1]
    assert Path(out) == tmp_path / "results" / "ak" / "artifacts"
    assert "answer-key" in request_run.COMMANDS


@pytest.mark.parametrize("args", [["--consent-recorded"], ["--cache=C:/x"],
                                  ["--out=C:/x"], ["install"]])
def test_the_watcher_refuses_other_flags_with_consent(tmp_path, monkeypatch, args):
    monkeypatch.setattr(watcher, "RESULTS", tmp_path / "results")
    status = watcher.run_request(
        {"id": "bad", "command": "answer-key", "survey": str(tmp_path),
         "args": args, "billable_ok": ["answer-key"]},
        runner=lambda *a, **k: pytest.fail("must not launch"))
    assert status["refused"] and status["exit_code"] is None


def test_the_answer_key_consent_admits_no_other_billable_flag(tmp_path, monkeypatch):
    monkeypatch.setattr(watcher, "RESULTS", tmp_path / "results")
    status = watcher.run_request(
        {"id": "prep", "command": "harmonization-prep", "survey": str(tmp_path),
         "args": ["--labels-live"], "billable_ok": ["answer-key"]},
        runner=lambda *a, **k: pytest.fail("must not launch"))
    assert status["refused"]


def test_request_run_records_the_answer_key_consent(tmp_path, monkeypatch):
    monkeypatch.setattr(request_run, "REQUESTS", tmp_path / "requests")
    monkeypatch.setattr(request_run, "REPO", tmp_path)
    code = request_run.main([str(tmp_path), "--command", "answer-key",
                             "--allow-billable", "answer-key",
                             "--arg=--limit=2", "--no-push"])
    assert code == 0
    (written,) = (tmp_path / "requests").glob("*.json")
    data = json.loads(written.read_text(encoding="utf-8"))
    assert data["command"] == "answer-key"
    assert data["billable_ok"] == ["answer-key"]
    assert data["args"] == ["--limit=2"]


# The order and the skips.

def test_the_order_is_round_robin_with_the_newest_year_first(tmp_path):
    pdf_at(tmp_path, "AFG", "2013", "a.pdf")
    pdf_at(tmp_path, "AFG", "2020", "b.pdf")
    pdf_at(tmp_path, "AFG", "2017", "c.PDF")
    pdf_at(tmp_path, "BRA", "2010", "d.pdf")
    pdf_at(tmp_path, "BRA", "2010", "survey-scribe", "out.pdf")
    pdf_at(tmp_path, "AFG", "2020", "answer-key", "page.pdf")
    pdf_at(tmp_path, "Docs", "2010", "e.pdf")
    pdf_at(tmp_path, "AFG", "x.pdf")
    pdf_at(tmp_path, "CHL", "2015", "sub", "f.pdf")
    names = [(i.country, i.year, i.pdf.name) for i in ak.find_pdfs(tmp_path)]
    assert names == [("AFG", 2020, "b.pdf"), ("BRA", 2010, "d.pdf"),
                     ("CHL", 2015, "f.pdf"), ("AFG", 2017, "c.PDF"),
                     ("AFG", 2013, "a.pdf")]


def test_the_survey_id_is_a_safe_id(tmp_path):
    pdf = pdf_at(tmp_path, "AFG", "2013", "ALCS 2013-14 (final) questionnaire.pdf")
    survey_id = ak.survey_id_for("AFG", 2013, pdf)
    assert survey_id == "AFG_2013_ALCS_2013-14_final_questionnaire"


# The batch, with a fake pip and a fake harness.

class FakeRunner:
    """pip writes the package folder; the harness writes state.json and maybe an SVIS."""

    def __init__(self, outcomes=None):
        self.outcomes = outcomes or {}
        self.calls: list[list[str]] = []
        self.envs: list[dict] = []

    def __call__(self, command, **kwargs):
        self.calls.append(command)
        if command[1:4] == ["-m", "pip", "install"]:
            target = Path(command[command.index("--target") + 1])
            (target / "survey_scribe" / "harness").mkdir(parents=True, exist_ok=True)
            (target / "survey_scribe" / "harness" / "__init__.py").write_text("")
            return subprocess.CompletedProcess(command, 0, "ok", "")
        self.envs.append(kwargs["env"])
        survey_id = command[command.index("--survey-id") + 1]
        outcome = self.outcomes.get(survey_id, "done")
        if outcome == "raise":
            raise OSError("INVENTED launch failure")
        run_dir = (Path(command[command.index("--out") + 1]) / "harness-runs"
                   / survey_id / command[command.index("--run-id") + 1])
        (run_dir / "queue").mkdir(parents=True, exist_ok=True)
        (run_dir / "prepare" / "pages").mkdir(parents=True, exist_ok=True)
        (run_dir / "prepare" / "pages" / "p001.png").write_bytes(b"INVENTED")
        (run_dir / "state.json").write_text(json.dumps(
            {"state": outcome, "phase": "final",
             "message": "INVENTED fault" if outcome == "failed" else None}))
        (run_dir / "run-record.json").write_text("{}")
        (run_dir / "queue" / "person-queue.json").write_text("[]")
        (run_dir / "queue" / "person-queue.md").write_text("# queue")
        if outcome == "done":
            (run_dir / "svis").mkdir(exist_ok=True)
            (run_dir / "svis" / f"{survey_id}_svis.json").write_text("{}")
        kwargs["stdout"].write("INVENTED harness output\n")
        return subprocess.CompletedProcess(
            command, 1 if outcome in {"failed", "running"} else 0)


@pytest.fixture
def survey(tmp_path, monkeypatch):
    monkeypatch.delenv("GLD_RUN_TIMEOUT_SECONDS", raising=False)
    root = tmp_path / "Questionnaire_compilation"
    pdf_at(root, "AFG", "2013", "afg.pdf")
    pdf_at(root, "BRA", "2019", "bra.pdf")
    pdf_at(root, "CHL", "2015", "chl.pdf")
    return root


def run_batch(survey: Path, tmp_path: Path, runner, *extra: str) -> int:
    return ak.main([str(survey), "--consent-recorded", "--out", str(tmp_path / "out"),
                    "--cache", str(tmp_path / "cache"), "--deadline", "23:40", *extra],
                   runner=runner, now=lambda: NOW)


def test_the_tool_refuses_without_the_consent_flag(survey, capsys):
    code = ak.main([str(survey)], runner=lambda *a, **k: pytest.fail("no run"))
    assert code == 2
    assert "No model call" in capsys.readouterr().out


def test_one_failed_pdf_does_not_stop_the_batch(survey, tmp_path):
    runner = FakeRunner({"BRA_2019_bra": "failed", "CHL_2015_chl": "raise"})
    code = run_batch(survey, tmp_path, runner)
    assert code == 1
    summary = json.loads((tmp_path / "out" / "summary.json").read_text())
    states = {r["survey_id"]: r["state"] for r in summary["results"]}
    assert states == {"AFG_2013_afg": "done", "BRA_2019_bra": "failed",
                      "CHL_2015_chl": "error"}
    key = survey / "AFG" / "2013" / "answer-key"
    assert (key / "AFG_2013_afg_svis.json").is_file()
    assert (key / "harness-runs" / "AFG_2013_afg" / "key" / "state.json").is_file()
    copied = tmp_path / "out" / "AFG" / "2013" / "afg" / "answer-key"
    assert sorted(p.name for p in copied.iterdir()) == [
        "AFG_2013_afg_svis.json", "answer-key.log", "person-queue.json",
        "person-queue.md", "run-record.json", "state.json"]
    assert not list((tmp_path / "out").rglob("*.png"))
    failed = tmp_path / "out" / "BRA" / "2019" / "bra" / "answer-key"
    assert (failed / "state.json").is_file()
    assert not (failed / "BRA_2019_bra_svis.json").exists()


def test_a_harness_that_stops_before_a_final_state_is_an_error(survey, tmp_path):
    # INVENTED: the harness exits 1 while state.json still says running, as
    # it does when the factory refuses a missing team name.
    runner = FakeRunner({"AFG_2013_afg": "running"})
    assert run_batch(survey, tmp_path, runner) == 1
    summary = json.loads((tmp_path / "out" / "summary.json").read_text())
    states = {r["survey_id"]: r["state"] for r in summary["results"]}
    assert states["AFG_2013_afg"] == "error"
    assert states["BRA_2019_bra"] == "done"


def test_the_harness_runs_from_the_wheel_folder_first(survey, tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", "OLD")
    runner = FakeRunner()
    assert run_batch(survey, tmp_path, runner, "--limit=1") == 0
    (pip, harness) = runner.calls
    assert pip[pip.index("--target") + 1].startswith(str(tmp_path / "cache"))
    assert "--no-deps" in pip and "--no-index" in pip
    assert harness[1:4] == ["-m", "survey_scribe.harness", "run-gateway"]
    spec = harness[harness.index("--completion") + 1]
    assert spec.endswith("gateway_completion.py:make_completion")
    (env,) = runner.envs
    first, _, rest = env["PYTHONPATH"].partition(ak.os.pathsep)
    assert Path(first) == Path(pip[pip.index("--target") + 1])
    assert rest == "OLD"


def test_the_wheel_installs_once_and_the_svis_skips_a_pdf(survey, tmp_path):
    first = FakeRunner()
    assert run_batch(survey, tmp_path, first) == 0
    assert sum(c[1:3] == ["-m", "pip"] for c in first.calls) == 1
    second = FakeRunner()
    assert run_batch(survey, tmp_path, second) == 0
    assert second.calls == []
    summary = json.loads((tmp_path / "out" / "summary.json").read_text())
    assert summary["counts"] == {"skipped": 3}
    third = FakeRunner()
    assert run_batch(survey, tmp_path, third, "--redo", "--limit=1") == 0
    assert sum(c[1:3] == ["-m", "pip"] for c in third.calls) == 0
    (harness,) = third.calls
    assert harness[harness.index("--run-id") + 1] == "key-20261130T210000"


def test_a_passed_deadline_starts_nothing(survey, tmp_path, capsys):
    code = ak.main([str(survey), "--consent-recorded", "--deadline", "20:00",
                    "--cache", str(tmp_path / "cache")],
                   runner=lambda *a, **k: pytest.fail("no run"), now=lambda: NOW)
    assert code == 0
    assert "No run started" in capsys.readouterr().out


def test_the_watcher_budget_shortens_the_time_limit(survey, tmp_path, monkeypatch):
    monkeypatch.setenv("GLD_RUN_TIMEOUT_SECONDS", str(60 * 60))
    runner = FakeRunner()
    assert ak.main([str(survey), "--consent-recorded", "--limit=1",
                    "--cache", str(tmp_path / "cache")],
                   runner=runner, now=lambda: NOW) == 0
    harness = runner.calls[-1]
    limit = int(harness[harness.index("--time-limit") + 1])
    assert limit == 60 * 60 - ak.MARGIN_SECONDS - ak.WRAP_SECONDS


@pytest.mark.parametrize("args", [["--deadline", "25:00"], ["--workers=0"]])
def test_bad_arguments_are_refused(survey, args):
    assert ak.main([str(survey), "--consent-recorded", *args],
                   runner=lambda *a, **k: pytest.fail("no run"),
                   now=lambda: NOW) == 2


# The mAI Factory callable, with a fake wb_auth.

class RateLimitError(Exception):
    pass


class AuthenticationError(Exception):
    pass


class BadRequestError(Exception):
    pass


class FakeAuth:
    def __init__(self, replies):
        self.replies = list(replies)
        self.clients = 0
        self.requests: list[dict] = []

    def require_team(self):
        return "INVENTED-team"

    def gateway_base_url(self):
        return "https://invented.worldbank.org/"

    def company_model(self):
        return "invented-model"

    def company_client(self):
        self.clients += 1
        auth = self

        class Completions:
            def create(self, **kwargs):
                auth.requests.append(kwargs)
                reply = auth.replies.pop(0)
                if isinstance(reply, Exception):
                    raise reply
                message = type("M", (), {"content": reply})()
                return type("R", (), {"choices": [type("C", (), {"message": message})()]})()

        return type("Client", (), {"chat": type("Chat", (), {"completions": Completions()})()})()


def test_the_callable_uses_the_gateway_model_and_returns_the_text():
    auth = FakeAuth(['{"a": 1}'])
    completion = gc.make_completion(auth, sleep=lambda s: None)
    reply = completion(model="claude-invented", messages=[{"role": "user", "content": "x"}],
                       response_format={"type": "json_object"})
    assert reply == '{"a": 1}'
    assert auth.requests[0]["model"] == "invented-model"
    assert auth.requests[0]["response_format"] == {"type": "json_object"}


def test_a_rate_limit_waits_and_an_auth_error_gets_a_new_client():
    pauses = []
    auth = FakeAuth([RateLimitError("INVENTED"), AuthenticationError("INVENTED"), "ok"])
    completion = gc.make_completion(auth, sleep=pauses.append)
    assert completion(messages=[]) == "ok"
    assert pauses == [gc.PAUSES[0]]
    assert auth.clients == 2


def test_a_refusal_goes_back_to_the_harness_at_once():
    auth = FakeAuth([BadRequestError("images are not supported")])
    completion = gc.make_completion(auth, sleep=lambda s: pytest.fail("no pause"))
    with pytest.raises(BadRequestError):
        completion(messages=[])
    assert len(auth.requests) == 1


def test_an_old_token_gets_a_new_client():
    clock = [0.0]
    auth = FakeAuth(["a", "b"])
    completion = gc.make_completion(auth, sleep=lambda s: None, clock=lambda: clock[0])
    completion(messages=[])
    clock[0] = gc.TOKEN_AGE_SECONDS + 1
    completion(messages=[])
    assert auth.clients == 2
