"""Agents do their find and fill at the same time with GLD_PARALLEL_SECTIONS.

Added (2026-11-14, sections in parallel). The tests use the invented survey
of run_fixtures.py and one scripted runner for every session, so no model
call and no network call happen. Every column, value, fault and model name
is invented. A setting of 3 lets up to 3 agents run at the same time. A
setting of 0 runs the agents one after the other, as before.

The scripted runner sends no request after a stop of the run, as the turn
functions of readiness_chat do (RUN_STOP). The last test shows that rule on
the real turn function.
"""
from __future__ import annotations

import _thread
import json
from pathlib import Path
import re
import shutil
import sys
import threading
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests",
                HERE.parents[1] / "benchmarks"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import draft_results  # noqa: E402
import readiness_chat  # noqa: E402
import run_fixtures as rf  # noqa: E402
import schema_catalog  # noqa: E402
import section_run  # noqa: E402
import session_limits  # noqa: E402
import survey_run  # noqa: E402
import transport_control  # noqa: E402

FIND = "section_find_task"
FILL = "section_fill_task"
# The time stamp and the random part of an attempt name.
ATTEMPT = re.compile(r"\d{8}-\d{6}-\d{6}-([A-Za-z0-9_-]*?)-?[0-9a-f]{8}")
FAULT = draft_results.FAULT_LINE.split("{agent}")[1]


class GatedScript(rf.RunScript):
    """The scripted model, with a hook before chosen sessions and a record
    of each request and of the agents that had ended at that time."""

    def __init__(self) -> None:
        super().__init__()
        self.lock = threading.Lock()
        self.before: dict[tuple[str, str | None], object] = {}
        self.sent: list[tuple[str, str | None, frozenset[str]]] = []
        self.finds_now = 0
        self.most_finds = 0
        self.mark: int | None = None
        self.states: list[section_run.RunState] = []

    def factory(self, _provider, system, tools, dispatch, *, observer=None):
        return GatedRunner(self, dispatch, observer)

    def ended(self) -> frozenset[str]:
        gates = self.states[0].gates if self.states else None
        return frozenset(gates.ended) if gates is not None else frozenset()

    def stop_mark(self) -> None:
        """Mark the place of the stop in the record of the requests."""
        with self.lock:
            self.mark = len(self.sent)


class GatedRunner(rf.ScriptedRunner):
    def run_turn(self, text, *, retry_text=None):
        opening = json.loads(text)
        key = (opening["message_type"], opening.get("section"))
        script = self.script
        finding = key[0] == FIND
        if finding:
            with script.lock:
                script.finds_now += 1
                script.most_finds = max(script.most_finds, script.finds_now)
        try:
            hook = script.before.get(key)
            if hook is not None:
                hook()
            if readiness_chat.RUN_STOP.is_set():
                return "(the session has finished)"
            with script.lock:
                script.sent.append((*key, script.ended()))
            return super().run_turn(text, retry_text=retry_text)
        finally:
            if finding:
                with script.lock:
                    script.finds_now -= 1


class TheParallelRunTests(rf.RunCase):
    def tearDown(self):
        for thread in threading.enumerate():
            if thread.name.startswith("agent-"):
                thread.join(10)
        readiness_chat.RUN_STOP.clear()

    def run_with(self, most: int, script: GatedScript, *answers):
        ask, lines, _held = self.answers(*answers)
        real = section_run.RunState

        def make():
            state = real()
            script.states.append(state)
            return state

        with mock.patch.object(session_limits, "parallel_sections", return_value=most), \
                mock.patch.object(section_run, "RunState", make):
            code = survey_run.run(self.survey, say=lines.append, ask=ask,
                                  runner_factory=script.factory)
        return code, lines

    def logged_requests(self) -> int:
        return sum(len(path.read_text(encoding="utf-8").splitlines())
                   for path in (self.work / "request-log").rglob("*") if path.is_file())

    def test_finds_overlap_and_each_fill_waits_for_its_parents(self):
        script = GatedScript()
        dem_fill = threading.Event()
        # The find of SUR waits for the fill of DEM. The fill must not come
        # before SUR ends, so the find waits its full second.
        script.before[(FIND, "SUR")] = lambda: dem_fill.wait(1.0)
        script.before[(FILL, "DEM")] = dem_fill.set
        code, lines = self.run_with(3, script, *rf.card_answers())
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(1, lines.count(survey_run.PARALLEL_LINE.format(
            most=3, count=len(schema_catalog.AGENTS))))
        self.assertGreaterEqual(script.most_finds, 2)
        fills = [(section, ended) for kind, section, ended in script.sent if kind == FILL]
        self.assertEqual({"DEM", "GEO", "LS"}, {section for section, _ended in fills})
        for section, ended in fills:
            self.assertLessEqual(set(schema_catalog.FILL_PARENTS[section]), ended, section)
        self.assertEqual(rf.card_names(), rf.shown_cards(lines))

    def test_the_settings_0_and_3_give_the_same_run(self):
        start = Path(str(self.survey) + "-start")
        shutil.copytree(self.survey, start)
        self.addCleanup(shutil.rmtree, start, True)
        runs = []
        for most in (0, 3):
            shutil.rmtree(self.survey)
            shutil.copytree(start, self.survey)
            script = GatedScript()
            # The fill of DEM waits for the draft step of GEO. The draft step
            # of GEO must wait for the end of DEM, so the wait runs out.
            geo_draft = threading.Event()
            script.before[(FILL, "DEM")] = lambda event=geo_draft: event.wait(1.0)
            order: list[str] = []
            real_step = section_run.draft_step

            def draft_step(survey, payload, section, *args, order=order,
                           real_step=real_step, event=geo_draft, **kwargs):
                order.append(section)
                if section == "GEO":
                    event.set()
                return real_step(survey, payload, section, *args, **kwargs)

            with mock.patch.object(section_run, "draft_step", draft_step):
                code, lines = self.run_with(most, script, *rf.card_answers())
            self.assertEqual(0, code, "\n".join(lines))
            state = script.states[0]
            self.assertEqual(state.usage["requests"], self.logged_requests())
            self.assertFalse([line for line in lines if FAULT in line])
            files = {str(path.relative_to(self.work)): path.read_bytes()
                     for path in self.work.rglob("*") if path.is_file()}
            runs.append({
                "cards": rf.shown_cards(lines),
                "payloads": {name: data for name, data in files.items()
                             if name.startswith("payloads/")},
                "proposals": sorted((name.split("/")[1], data) for name, data in files.items()
                                    if name.endswith("/proposal.json")),
                "drafts": ATTEMPT.sub(r"\1", json.dumps(
                    dict(state.drafts.results), sort_keys=True, default=str)),
                "order": order})
        sequential, parallel = runs
        self.assertEqual(["DEM", "GEO", "LS"], sequential["order"])
        self.assertTrue(sequential["payloads"])
        for key in ("cards", "payloads", "proposals", "drafts", "order"):
            self.assertEqual(sequential[key], parallel[key], key)

    def test_a_gateway_fault_stops_every_other_session(self):
        script = GatedScript()

        def fault():
            script.stop_mark()
            raise ConnectionError("invented gateway fault")

        script.before[(FILL, "DEM")] = fault
        # The find of GEO is in flight at the fault and asks for its next
        # request after the stop.
        script.before[(FIND, "GEO")] = lambda: readiness_chat.RUN_STOP.wait(5)
        code, lines = self.run_with(3, script)
        self.assertEqual(1, code, "\n".join(lines))
        self.assertIsNotNone(script.mark)
        self.assertEqual([], script.sent[script.mark:])
        self.assertTrue(any(section_run.GATEWAY_STOP.format(
            agent="DEM", step="fill", fault="a connection error") in line
            for line in lines), "\n".join(lines))

    def test_a_ctrl_c_stops_every_other_session(self):
        script = GatedScript()

        def interrupt():
            script.stop_mark()
            _thread.interrupt_main()
            readiness_chat.RUN_STOP.wait(5)

        script.before[(FILL, "DEM")] = interrupt
        script.before[(FIND, "GEO")] = lambda: readiness_chat.RUN_STOP.wait(5)
        code, lines = self.run_with(3, script)
        for thread in threading.enumerate():
            if thread.name.startswith("agent-"):
                thread.join(10)
        self.assertEqual(survey_run.INTERRUPTED, code, "\n".join(lines))
        self.assertIsNotNone(script.mark)
        self.assertEqual([], script.sent[script.mark:])

    def test_a_stop_of_an_earlier_run_does_not_stop_the_next_run(self):
        # An earlier run in the same process left the stop set. The next run
        # of one agent after the other must send its first request.
        script = GatedScript()
        seen = []
        script.before[(FIND, "SUR")] = lambda: seen.append(readiness_chat.RUN_STOP.is_set())
        readiness_chat.RUN_STOP.set()
        code, lines = self.run_with(1, script, *rf.card_answers())
        self.assertEqual([False], seen[:1], "\n".join(lines))
        self.assertEqual(0, code, "\n".join(lines))


class TheRunStopTests(unittest.TestCase):
    def tearDown(self):
        readiness_chat.RUN_STOP.clear()

    def test_a_set_stop_sends_no_request(self):
        class Sent(Exception):
            pass

        def create(**_kwargs):
            raise Sent()

        client = mock.Mock()
        client.with_options.return_value = client
        client.chat.completions.create.side_effect = create

        def turn():
            return readiness_chat.turn_openai(
                client, "invented-model", [{"role": "user", "content": "invented"}],
                [], lambda *_args: "", control=transport_control.RequestControl())

        readiness_chat.RUN_STOP.set()
        self.assertEqual("(the session has finished)", turn())
        client.chat.completions.create.assert_not_called()
        # The other direction: with no stop, the turn sends its request.
        readiness_chat.RUN_STOP.clear()
        with self.assertRaises(Sent):
            turn()


if __name__ == "__main__":
    unittest.main()
