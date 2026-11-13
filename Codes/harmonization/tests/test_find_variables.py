"""The find covers only the find variables (2026-10-04, find variables).

Owner, 2026-10-04: "Ok make sure that the find also does not happen for the
8 of the 14 SUR variables... that indeed doesnt make sense!" The find of an
agent covers only the variables that go to the model. The six survey
constants leave it when their folder names fit, hhid and pid leave it when
prep's key is clear, and hsize and the versions always leave it. No code
reads the find entry of these variables.

The surveys are the invented surveys of the run tests: ARM_2024_LFS, whose
country code fits (test_constants_card), and TST_2024_LFS, whose country
code does not fit. An invented unique-id-findings.json gives the clear key
hhid, pid. Every column, key, code and value is invented. One scripted
runner answers every session, so no model call and no network call happen.
Each rule is tested in both directions.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import approved_columns  # noqa: E402
import code_built  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import proposal_executor  # noqa: E402
import questionnaire_extract as qx  # noqa: E402
import run_fixtures as rf  # noqa: E402
import schema_catalog  # noqa: E402
import section_run  # noqa: E402
from test_constants_card import ConstantsCase  # noqa: E402
from test_keys import master  # noqa: E402

SUR_MODEL = ["wave", "int_year", "int_month", "weight", "weight_q", "survey"]
DEM_MODEL = ["age", "male", "marital", "relationcs", "relationharm"]
NOTE = "Build hhid from the invented household column."


class FindCase(ConstantsCase):
    """The run of one agent with a runner that keeps the tools of each
    session."""

    def clear_keys(self):
        """An invented prep key file with the clear key hhid, pid."""
        (self.case.prep / "unique-id-findings.json").write_text(json.dumps({
            "survey": "TST", "datasets": [master(
                ["hhid", "pid"], {"hhid": "household", "pid": "person line"})]}),
            encoding="utf-8")

    def run_agent(self, section, *, script=None, answers=None):
        """Run one agent. ``answers`` maps a prompt start to its answers in
        order; every other prompt gets [k]. End of input after 300 asks."""
        script = script or rf.RunScript()
        tools: list = []
        held = {key: list(value) for key, value in (answers or {}).items()}
        lines: list[str] = []

        def factory(provider, system, offered, dispatch, *, observer=None):
            tools.append(offered)
            return script.factory(provider, system, offered, dispatch,
                                  observer=observer)

        def ask(prompt):
            if len(lines) > 300:
                return None
            reply = next((queue.pop(0) for start, queue in held.items()
                          if prompt.startswith(start) and queue), "k")
            lines.append(prompt + (reply or ""))
            return reply

        code = section_run.run(self.survey, section=section, say=lines.append,
                               ask=ask, runner_factory=factory)
        return code, lines, script, tools

    @staticmethod
    def finds(script):
        return [item for item in script.sessions
                if item.get("kind") == "section_find_task"]

    @staticmethod
    def fills(script):
        return [item for item in script.sessions
                if item.get("kind") == "section_fill_task"]

    @staticmethod
    def find_tool(tools):
        found = [tool for offered in tools for tool in offered
                 if tool["name"] == qx.FIND_TOOL]
        if len(found) != 1:
            raise AssertionError(f"{len(found)} find tools were offered")
        return found[0]

    def revision(self, section):
        return json.loads((self.work / "payloads" / f"current-{section}.json")
                          .read_text())["revision"]

    def find_record_path(self, section):
        return qx.find_path(self.work, section, self.revision(section))

    def saved_record(self, section):
        return json.loads(self.find_record_path(section).read_text())

    def payload(self, section):
        import payload_builder  # noqa: PLC0415

        return payload_builder.load_current_payload(self.survey, section=section)

    def assert_covers(self, script, tools, section, names):
        """The brief, the output schema and the saved record of the one
        find of the run name exactly ``names``."""
        finds = self.finds(script)
        self.assertEqual(1, len(finds))
        self.assertEqual(names, [entry["variable"] for entry in
                                 finds[0]["opening"]["section_brief"]])
        shortlist = self.find_tool(tools)["input_schema"]["properties"]["shortlist"]
        self.assertEqual(names, shortlist["required"])
        self.assertEqual(names, list(shortlist["properties"]))
        record = self.saved_record(section)
        self.assertEqual(names, record["variables"])
        # The saved file sorts its keys, so the entries compare as a set.
        self.assertEqual(sorted(names), sorted(record["find"]["shortlist"]))


class TheSurFindTests(FindCase):
    """ARM_2024_LFS: the six constants fit."""

    def test_the_sur_find_covers_only_the_six_model_variables(self):
        self.clear_keys()
        code, lines, script, tools = self.run_agent("SUR")
        self.assertEqual(0, code, "\n".join(lines))
        self.assert_covers(script, tools, "SUR", SUR_MODEL)
        # Code built the eight: the constants card and the keys card.
        for name in schema_catalog.CODE_BUILT:
            with self.subTest(variable=name):
                pointer = json.loads((self.work / "variables" / name
                                      / "current.json").read_text())
                task = json.loads((self.work / pointer["attempt_ref"]
                                   / "task.json").read_text())
                self.assertEqual("code_built", task["origin"])
        # The find tool and the prompt name the variables of the brief.
        self.assertIn("for each variable of the brief",
                      self.find_tool(tools)["description"])
        self.assertNotIn("assigned variable", qx.FIND_PROMPT.read_text())

    def test_unclear_keys_keep_hhid_and_pid_in_the_find(self):
        # The other direction for the keys: no prep key file, so the key is
        # not clear, and the model fills hhid and pid after [s].
        code, lines, script, tools = self.run_agent("SUR")
        self.assertEqual(0, code, "\n".join(lines))
        self.assert_covers(script, tools, "SUR", ["hhid", "pid", *SUR_MODEL])
        for name in code_built.KEYS:
            pointer = json.loads((self.work / "variables" / name
                                  / "current.json").read_text())
            task = json.loads((self.work / pointer["attempt_ref"]
                               / "task.json").read_text())
            self.assertEqual("keys_unclear", task["origin"])

    def test_a_saved_find_that_lacks_hhid_starts_no_find_for_s(self):
        # The record of the first run is cut to the six model variables, so
        # it stands for a saved find that does not cover hhid and pid (for
        # example a find of a time when the key was clear). [s] with a note
        # on the keys_unclear card of hhid then fills hhid from an entry
        # with no question, and no find runs again.
        code, lines, _script, _tools = self.run_agent(
            "SUR", answers={"survey constants": [None]})
        self.assertEqual(2, code, "\n".join(lines))
        record = self.saved_record("SUR")
        self.assertEqual(["hhid", "pid", *SUR_MODEL], record["variables"])
        record["variables"] = list(SUR_MODEL)
        for name in code_built.KEYS:
            del record["find"]["shortlist"][name]
        self.find_record_path("SUR").write_text(json.dumps(record))
        code, lines, script, _tools = self.run_agent(
            "SUR", answers={"hhid >": ["s"], "What should the agent change?": [NOTE]})
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], self.finds(script))
        self.assertIn(section_run.NOT_IN_FIND.format(agent="SUR", variable="hhid"),
                      lines)
        fills = self.fills(script)
        self.assertEqual(1, len(fills))
        fill = fills[0]["opening"]
        self.assertEqual(NOTE, fill["human_review_feedback"])
        # The keys_unclear card has no source, so the entry has no column
        # (find check, round 1: covering reads the proposal of the card).
        self.assertEqual({"hhid": {"columns": [], "question_ids": []}},
                         fill["evidence"]["shortlist"])
        # The saved find does not change.
        self.assertEqual(record, self.saved_record("SUR"))

    def code_columns(self, name, count=1):
        """The source columns of the code attempts of ``name``: ``count``
        attempts with the same sources.

        CHANGED (2026-10-27, check audit): ``count`` is 2 for a changed
        result, whose free copy keeps the origin code_built. Each attempt
        must give the same columns."""
        attempts = [path for path in sorted(
            (self.work / "variables" / name / "attempts").iterdir())
            if json.loads((path / "task.json").read_text()).get("origin")
            == code_built.CODE_BUILT]
        self.assertEqual(count, len(attempts))
        found = [[item["id"] for item in json.loads(
            (attempt / "proposal.json").read_text())["sources"]] for attempt in attempts]
        self.assertTrue(all(columns == found[0] for columns in found))
        return found[0]

    def test_s_on_a_failed_code_attempt_fills_from_its_source_columns(self):
        # Find check, round 1. The key is clear, so hhid is not in the find.
        # The execution of the hhid code attempt fails once (an invented
        # failure), and [s] with a note on its failure card sends hhid to a
        # fill. The fill entry holds the source columns of the code
        # proposal. Before, model_attempt_of gave None for the code attempt,
        # so the entry had no column.
        self.clear_keys()
        real = section_run._runtime_inputs
        failed: list[str] = []

        def execute(survey, payload, proposal, shared, task, **options):
            if options.get("variable") == "hhid" and not failed:
                failed.append("hhid")
                raise proposal_executor.ProposalExecutionError(
                    "invented execution failure of the test")
            return real(survey, payload, proposal, shared, task, **options)

        with mock.patch.object(section_run, "_runtime_inputs", execute):
            code, lines, script, tools = self.run_agent(
                "SUR", answers={"hhid >": ["s"],
                                "What should the agent change?": [NOTE]})
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(["hhid"], failed)
        # The other direction: the find still does not cover hhid, and no
        # second find runs.
        self.assert_covers(script, tools, "SUR", SUR_MODEL)
        self.assertIn(section_run.NOT_IN_FIND.format(agent="SUR", variable="hhid"),
                      lines)
        fills = self.fills(script)
        self.assertEqual([["hhid"]], [[task["variable"] for task in
                                       item["opening"]["tasks"]["variables"]]
                                      for item in fills])
        opening = fills[0]["opening"]
        self.assertIn(NOTE, opening["human_review_feedback"])
        columns = self.code_columns("hhid")
        self.assertEqual(["hhid"], columns)
        self.assertEqual({"hhid": {"columns": columns, "question_ids": []}},
                         opening["evidence"]["shortlist"])

    def test_s_on_a_code_attempt_that_cannot_run_talks_with_its_columns(self):
        # Find check, round 1. The gate refuses the hhid code attempt (an
        # invented refusal), so hhid gets a cannot_run card, and [s] opens
        # a conversation. The conversation entry holds the source columns
        # of the code proposal, which the card keeps. Before, the entry had
        # no column.
        self.clear_keys()
        real = section_run._cannot_run
        refused: set[str] = set()

        def cannot_run(attempt, **options):
            task = json.loads((attempt / "task.json").read_text())
            if attempt.parent.parent.name == "hhid" \
                    and task.get("origin") == code_built.CODE_BUILT:
                refused.add(attempt.name)
                proposal = json.loads((attempt / "proposal.json").read_text())
                return ("invented_strategy", list(proposal["sources"]),
                        "an invented reason")
            return real(attempt, **options)

        script = rf.RunScript()
        # CHANGED (2026-10-08, no word triggers): the talk starts in question
        # mode, whose opening holds no evidence. The scripted agent of
        # question mode now calls request_change (rf.change_then), and the
        # test reads the change session (rf.change_talks); the kinds hold one
        # more conversation. Before, the words of NOTE opened change mode.
        script.talk_with = rf.change_then(lambda opening, first: [])
        with mock.patch.object(section_run, "_cannot_run", cannot_run):
            code, lines, script, tools = self.run_agent(
                "SUR", script=script,
                # CHANGED (2026-11-12, chat box first): [s] opens the chat
                # box first, so the talk has one more answer, a "" before
                # NOTE: the Enter in the empty first box, which starts the
                # resolve turn. NOTE is the second message, as before.
                # Owner, 2026-11-12: "it doesnt let me ask a question... it
                # just auto-prompts for me".
                answers={"hhid >": ["s"], "Ask the agent": ["", NOTE, ""]})
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(1, len(refused))
        # The other direction: the find still does not cover hhid, and no
        # fill and no second find runs.
        self.assert_covers(script, tools, "SUR", SUR_MODEL)
        # CHANGED (2026-10-27, the card agent): one session, so one
        # conversation. The cannot_run card is an unresolved card, so its
        # opening holds ``resolve`` (the resolve turn starts at once), and
        # NOTE is its second message. The test asserted two conversations
        # and NOTE as the person_message of the opening. Owner,
        # 2026-10-26: "Yes please".
        self.assertEqual(["section_find_task", "card_conversation_task"],
                         script.kinds())
        self.assertIn(section_run.NOT_IN_FIND.format(agent="SUR", variable="hhid"),
                      lines)
        record = rf.change_talks(script)[0]
        talk = record["opening"]
        self.assertIn("resolve", talk)
        self.assertEqual(NOTE, record["openings"][1]["text"])
        columns = self.code_columns("hhid")
        self.assertEqual(["hhid"], columns)
        self.assertEqual({"hhid": {"columns": columns, "question_ids": []}},
                         talk["evidence"]["shortlist"])

    def origins(self, name):
        """The origins of the attempts of ``name``, oldest first (None for a
        model attempt)."""
        return [json.loads((path / "task.json").read_text()).get("origin")
                for path in sorted((self.work / "variables" / name
                                    / "attempts").iterdir())]

    @staticmethod
    def fail_hhid_once(failed):
        """A _runtime_inputs that gives one invented execution failure for
        the first hhid execution."""
        real = section_run._runtime_inputs

        def execute(survey, payload, proposal, shared, task, **options):
            if options.get("variable") == "hhid" and not failed:
                failed.append("hhid")
                raise proposal_executor.ProposalExecutionError(
                    "invented execution failure of the test")
            return real(survey, payload, proposal, shared, task, **options)

        return execute

    def test_s_on_a_result_changed_card_talks_with_the_code_columns(self):
        # Find check, round 2. The key is clear, so hhid is not in the find.
        # Run 1 approves the constants card and the keys card. In run 2, the
        # replay of the approved hhid gives another result (an invented
        # change: approved_columns.adopt gives CHANGED once), so hhid gets
        # the result_changed card, and [s] opens a conversation. Its entry
        # holds the source columns of the code proposal. Before, the chain
        # of the card stopped at the code attempt, so the entry had no
        # column.
        self.clear_keys()
        script = rf.RunScript()
        # CHANGED (2026-10-08, no word triggers): the talk starts in question
        # mode, whose opening holds no evidence. The scripted agent of
        # question mode now calls request_change (rf.change_then), and the
        # test reads the change session (rf.change_talks); the kinds hold one
        # more conversation. Before, the words of NOTE opened change mode.
        script.talk_with = rf.change_then(lambda opening, first: [])
        code, lines, script, tools = self.run_agent(
            "SUR", script=script,
            answers={"survey constants >": ["a"], "hhid and pid >": ["a"]})
        self.assertEqual(0, code, "\n".join(lines))
        # The other direction: the find covers only the six model variables.
        self.assert_covers(script, tools, "SUR", SUR_MODEL)
        real = approved_columns.adopt
        changed: list[str] = []

        def adopt(survey, payload, attempt, **options):
            if attempt.parent.parent.name == "hhid" and not changed:
                changed.append(attempt.name)
                return approved_columns.CHANGED, []
            return real(survey, payload, attempt, **options)

        with mock.patch.object(approved_columns, "adopt", adopt):
            code, lines, script, _tools = self.run_agent(
                "SUR", script=script,
                answers={"hhid >": ["s"], "Ask the agent": [NOTE, ""]})
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(1, len(changed))
        # CHANGED (2026-10-27, check audit): the changed hhid result gets a
        # free copy of its code proposal, which keeps the origin code_built
        # and holds the flag of the changed result. The card was the
        # unresolved card result_changed. [s] still opens the talk with the
        # code columns. Owner, 2026-10-26: "Stop being so anal".
        self.assertEqual("code_built", self.origins("hhid")[-1])
        self.assertIn(section_run.RESULT_CHANGED_FLAG.format(variable="hhid"),
                      " ".join("\n".join(lines).split()))
        # No second find runs, and no fill runs.
        # CHANGED (2026-10-27, the card agent): one session, so one
        # conversation. It was two. Owner, 2026-10-26: "Yes please".
        self.assertEqual(["section_find_task", "card_conversation_task"],
                         script.kinds())
        self.assertIn(section_run.NOT_IN_FIND.format(agent="SUR", variable="hhid"),
                      lines)
        talk = rf.change_talks(script)[0]["opening"]
        self.assertEqual(NOTE, talk["person_message"])
        columns = self.code_columns("hhid", count=2)
        self.assertEqual(["hhid"], columns)
        self.assertEqual({"hhid": {"columns": columns, "question_ids": []}},
                         talk["evidence"]["shortlist"])

    def test_s_on_a_fill_failed_card_after_an_s_fill_talks_with_the_code_columns(self):
        # Find check, round 2. The execution of the hhid code attempt fails
        # once (an invented failure), and [s] with a note sends hhid to a
        # fill. The scripted fill gives no hhid proposal, so hhid gets the
        # fill_failed card. A second [s] opens a conversation. The fill and
        # the conversation both get the source columns of the code
        # proposal. Before, the conversation entry had no column, because
        # the fill_failed card has no proposal.
        self.clear_keys()
        failed: list[str] = []
        script = rf.RunScript()
        # CHANGED (2026-10-08, no word triggers): the talk starts in question
        # mode, whose opening holds no evidence. The scripted agent of
        # question mode now calls request_change (rf.change_then), and the
        # test reads the change session (rf.change_talks); the kinds hold one
        # more conversation. Before, the words of NOTE opened change mode.
        script.talk_with = rf.change_then(lambda opening, first: [])
        with mock.patch.object(section_run, "_runtime_inputs",
                               self.fail_hhid_once(failed)):
            code, lines, script, tools = self.run_agent(
                "SUR", script=script,
                # CHANGED (2026-11-12, chat box first): [s] opens the chat
                # box first, so the talk has one more answer, a "" before
                # NOTE: the Enter in the empty first box, which starts the
                # resolve turn. NOTE is the second message, as before.
                # Owner, 2026-11-12: "it doesnt let me ask a question... it
                # just auto-prompts for me".
                answers={"hhid >": ["s", "s"],
                         "What should the agent change?": [NOTE],
                         "Ask the agent": ["", NOTE, ""]})
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(["hhid"], failed)
        self.assertIn("fill_failed", self.origins("hhid"))
        # The other direction: the find still does not cover hhid, and no
        # second find runs.
        self.assert_covers(script, tools, "SUR", SUR_MODEL)
        # CHANGED (2026-10-27, the card agent): one session, so one
        # conversation. The fill_failed card is an unresolved card, so its
        # opening holds ``resolve`` (the resolve turn starts at once), and
        # NOTE is its second message. The test asserted two conversations
        # and NOTE as the person_message of the opening. Owner,
        # 2026-10-26: "Yes please".
        self.assertEqual(["section_find_task", "section_fill_task",
                          "card_conversation_task"],
                         script.kinds())
        self.assertIn(section_run.NOT_IN_FIND.format(agent="SUR", variable="hhid"),
                      lines)
        columns = self.code_columns("hhid")
        self.assertEqual(["hhid"], columns)
        entry = {"hhid": {"columns": columns, "question_ids": []}}
        record = rf.change_talks(script)[0]
        fill, talk = (script.sessions[1]["opening"], record["opening"])
        self.assertEqual(entry, fill["evidence"]["shortlist"])
        self.assertIn("resolve", talk)
        self.assertEqual(NOTE, record["openings"][1]["text"])
        self.assertEqual(entry, talk["evidence"]["shortlist"])

    def test_the_rerun_of_an_interrupted_s_fill_keeps_the_code_columns(self):
        # Find check, round 2. The execution of the hhid code attempt fails
        # once (an invented failure), and [s] with a note sends hhid to a
        # fill. A Ctrl-C (an invented KeyboardInterrupt) stops that fill, so
        # the model attempt of hhid has no proposal yet. The rerun repeats
        # the fill with the note, and its entry holds the source columns of
        # the code proposal, as the first try did. Before, the repeated fill
        # had no column.
        self.clear_keys()
        failed: list[str] = []
        stops: list = []
        script = rf.RunScript()
        real_fill = script.fill

        def fill(opening):
            names = [task["variable"] for task in opening["tasks"]["variables"]]
            if names == ["hhid"] and not stops:
                stops.append(opening["evidence"]["shortlist"])
                raise KeyboardInterrupt
            return real_fill(opening)

        script.fill = fill
        with mock.patch.object(section_run, "_runtime_inputs",
                               self.fail_hhid_once(failed)):
            code, lines, script, tools = self.run_agent(
                "SUR", script=script,
                answers={"hhid >": ["s"], "What should the agent change?": [NOTE]})
        self.assertEqual(130, code, "\n".join(lines))
        self.assertEqual(["hhid"], failed)
        # The other direction: the find still does not cover hhid.
        self.assert_covers(script, tools, "SUR", SUR_MODEL)
        pointer = json.loads((self.work / "variables" / "hhid"
                              / "current.json").read_text())
        current = self.work / pointer["attempt_ref"]
        self.assertIsNone(json.loads((current / "task.json").read_text())
                          .get("origin"))
        self.assertFalse((current / "proposal.json").exists())
        code, lines, script, _tools = self.run_agent("SUR", script=script)
        self.assertEqual(0, code, "\n".join(lines))
        # No second find runs. The rerun repeats the hhid fill once.
        self.assertEqual(["section_find_task", "section_fill_task",
                          "section_fill_task"], script.kinds())
        self.assertIn(section_run.NOT_IN_FIND.format(agent="SUR", variable="hhid"),
                      lines)
        columns = self.code_columns("hhid")
        self.assertEqual(["hhid"], columns)
        entry = {"hhid": {"columns": columns, "question_ids": []}}
        self.assertEqual([entry], stops)
        again = script.sessions[2]["opening"]
        self.assertEqual(["hhid"], [task["variable"] for task in
                                    again["tasks"]["variables"]])
        self.assertIn(NOTE, again["human_review_feedback"])
        self.assertEqual(entry, again["evidence"]["shortlist"])


class AConstantThatDoesNotFitTests(FindCase):
    """XYZ_2024_LFS: XYZ is not in the countrycode enum, so the model fills
    countrycode, and the find covers it."""

    survey_name = "XYZ_2024_LFS"

    def test_countrycode_stays_in_the_find(self):
        self.clear_keys()
        code, lines, script, tools = self.run_agent("SUR")
        self.assertEqual(0, code, "\n".join(lines))
        self.assert_covers(script, tools, "SUR", ["countrycode", *SUR_MODEL])


class TheDemFindTests(FindCase):
    def test_the_dem_find_does_not_cover_hsize(self):
        code, lines, script, tools = self.run_agent("DEM")
        self.assertEqual(0, code, "\n".join(lines))
        self.assert_covers(script, tools, "DEM", DEM_MODEL)
        self.assertIn("hsize", self.payload("DEM").task_paths)

    def test_the_dem_find_check_refuses_an_hsize_entry(self):
        # The other direction: a find that adds an hsize entry does not pass
        # the check of the five find variables, and a find of the five does.
        # CHANGED (2026-10-05, find check): comment only. The find session
        # drops such an entry before this check (TheDroppedEntryTests), but
        # validate_find and a saved find still refuse it.
        self.run_agent("DEM")
        payload = self.payload("DEM")
        shared, tasks, _categorical, _assigned = qx._verified_find_inputs(
            payload, "DEM")
        schema = qx._find_schema_of(tasks, DEM_MODEL)
        good = self.saved_record("DEM")["find"]
        self.assertEqual([], qx.validate_find(good, schema, {},
                                              qx._column_names(shared), DEM_MODEL))
        extra = json.loads(json.dumps(good))
        extra["shortlist"]["hsize"] = {"columns": ["hhid"], "question_ids": []}
        self.assertEqual(["/shortlist (additionalProperties)"],
                         qx.validate_find(extra, schema, {},
                                          qx._column_names(shared), DEM_MODEL))


class TheSavedFindTests(FindCase):
    """A saved find of before covers every assigned variable, hsize too."""

    def old_record(self, revision):
        """A DEM find record of before this change: no ``variables``, and an
        entry for each of the six assigned variables, hsize included."""
        return {
            "schema_version": "1.0", "section": "DEM", "agent": qx.FIND_AGENT,
            "payload_revision": revision,
            "created_at_utc": "2026-10-03T00:00:00+00:00",
            "find": {"questions": [], "shortlist": {
                "age": {"columns": ["age"], "question_ids": []},
                "hsize": {"columns": ["hhid"], "question_ids": []},
                **{name: {"no_source": True, "reason": rf.NO_SOURCE}
                   for name in DEM_MODEL[1:]}}}}

    def test_an_old_saved_find_loads_with_no_request(self):
        # The first run has a find that fails, so no find is saved and the
        # five cards are find_failed; the end of input leaves them open.
        script = rf.RunScript()
        script.find_fail = {"DEM"}
        code, lines, _script, _tools = self.run_agent(
            "DEM", script=script, answers={"age >": [None]})
        self.assertEqual(2, code, "\n".join(lines))
        self.assertFalse(self.find_record_path("DEM").exists())
        record = self.old_record(self.revision("DEM"))
        self.find_record_path("DEM").parent.mkdir(parents=True, exist_ok=True)
        self.find_record_path("DEM").write_text(json.dumps(record))
        payload = self.payload("DEM")
        # The loaders take the old record as it is, with the hsize entry.
        self.assertEqual(record["find"], qx.load_saved_find(
            self.survey, payload, section="DEM"))
        self.assertEqual(record["find"], qx.find_or_load(
            self.survey, payload, section="DEM", variables=DEM_MODEL,
            runner_factory=rf.refuse))
        # The rerun fills the find_failed cards from the old find, with no
        # find request. The fill evidence holds no hsize entry.
        code, lines, script, _tools = self.run_agent("DEM")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(["section_fill_task"], script.kinds())
        evidence = self.fills(script)[0]["opening"]["evidence"]
        self.assertEqual({"age": {"columns": ["age"], "question_ids": []}},
                         evidence["shortlist"])
        self.assertNotIn(section_run.NOT_IN_FIND.format(agent="DEM", variable="age"),
                         lines)
        self.assertEqual(record, self.saved_record("DEM"))

    def test_a_record_that_lists_its_variables_is_checked_with_them(self):
        # The other direction: a new record with ``variables`` is checked
        # with the schema of these variables, so an extra entry, an entry
        # that is missing and a variable that the payload does not assign
        # each stop the run before a request.
        self.run_agent("DEM")
        payload = self.payload("DEM")
        good = self.saved_record("DEM")
        self.assertEqual(good["find"], qx.load_saved_find(
            self.survey, payload, section="DEM"))
        changes = {
            "an extra entry": lambda record: record["find"]["shortlist"].update(
                hsize={"columns": ["hhid"], "question_ids": []}),
            "a missing entry": lambda record: record["find"]["shortlist"].pop(
                "age"),
            "an unassigned variable": lambda record: record.update(
                variables=[*DEM_MODEL, "wave"]),
            "an empty list": lambda record: record.update(variables=[]),
            "a repeated name": lambda record: record.update(
                variables=[*DEM_MODEL, "age"]),
        }
        for name, change in changes.items():
            with self.subTest(change=name):
                record = json.loads(json.dumps(good))
                change(record)
                self.find_record_path("DEM").write_text(json.dumps(record))
                with self.assertRaises(qx.SavedFindError):
                    qx.find_or_load(self.survey, payload, section="DEM",
                                    variables=DEM_MODEL,
                                    runner_factory=rf.refuse)


class NoFindVariableTests(FindCase):
    """An agent with only code-built variables makes no find request."""

    def test_find_or_load_with_no_variable_makes_no_request(self):
        self.run_agent("DEM", answers={"age >": [None]})
        payload = self.payload("DEM")
        self.find_record_path("DEM").unlink()
        self.assertEqual({"questions": [], "shortlist": {}}, qx.find_or_load(
            self.survey, payload, section="DEM", variables=[],
            runner_factory=rf.refuse))
        self.assertFalse(self.find_record_path("DEM").exists())
        # The other direction: with one variable, the find runs.
        with self.assertRaises(AssertionError):
            qx.find_or_load(self.survey, payload, section="DEM",
                            variables=["age"], runner_factory=rf.refuse)

    def test_an_agent_of_code_built_variables_makes_no_request(self):
        self.clear_keys()
        agents = tuple(
            schema_catalog.Agent("SUR", "Survey", "SUR",
                                 tuple(schema_catalog.CODE_BUILT))
            if agent.code == "SUR" else agent for agent in schema_catalog.AGENTS)
        with mock.patch.object(schema_catalog, "AGENTS", agents):
            code, lines, script, _tools = self.run_agent("SUR")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual([], script.sessions)
        self.assertFalse(self.find_record_path("SUR").exists())
        self.assertEqual(list(schema_catalog.CODE_BUILT),
                         list(self.payload("SUR").task_paths))


class TheDroppedEntryTests(FindCase):
    """The find check drops the entry of a variable that left the brief
    (2026-10-05, find check).

    The item of the third find check: "If a real model adds an entry for a
    variable that left the brief (for example hhid, because a hhid column
    exists), the find check refuses the entry. The repair then costs one
    more request." The check now drops that entry with one dim line, and
    the entries of the brief variables keep every check. The key hhid, pid,
    the wrong column and the invented name are invented."""

    WRONG = {"columns": ["invented_missing_column"], "question_ids": []}
    HHID = {"columns": ["hhid"], "question_ids": []}

    def sur_script(self, change):
        """A RunScript whose SUR find submission gets ``change`` (the
        submission, changed in place) and keeps each sent submission."""
        script = rf.RunScript()
        real = script.find
        sent: list = []

        def find(opening):
            calls = real(opening)
            if opening["section"] == "SUR":
                for _name, arguments in calls:
                    change(arguments)
                    sent.append(json.loads(json.dumps(arguments)))
            return calls

        script.find = find
        return script, sent

    def test_an_extra_hhid_entry_makes_no_repair(self):
        self.clear_keys()
        script, sent = self.sur_script(
            lambda found: found["shortlist"].update(hhid=dict(self.HHID)))
        code, lines, script, tools = self.run_agent("SUR", script=script)
        self.assertEqual(0, code, "\n".join(lines))
        # The model sent the hhid entry, and the check accepted the find in
        # its first request, with no repair.
        self.assertEqual(1, len(sent))
        self.assertIn("hhid", sent[0]["shortlist"])
        finds = self.finds(script)
        self.assertEqual(1, finds[0]["requests"])
        self.assertEqual([{"status": "accepted"}], finds[0]["replies"])
        self.assertIn("The SUR find gave an entry for hhid, which the find "
                      "does not cover, so the check drops it.", lines)
        # The saved find holds only the six brief entries, and code built
        # hhid as before.
        self.assert_covers(script, tools, "SUR", SUR_MODEL)
        self.assertEqual("code_built", self.origins_of("hhid")[-1])

    def test_a_wrong_entry_for_a_brief_variable_still_gets_its_repair(self):
        # The other direction: the find also gives wave an unknown column.
        # The check asks for a repair that names the wave entry only, and
        # not the hhid entry. The scripted model sends no repair, so the
        # find gives no valid result and saves nothing.
        self.clear_keys()

        def change(found):
            found["shortlist"].update(hhid=dict(self.HHID),
                                      wave=dict(self.WRONG))

        script, _sent = self.sur_script(change)
        _code, lines, script, _tools = self.run_agent("SUR", script=script)
        finds = self.finds(script)
        self.assertEqual(1, len(finds))
        reply = finds[0]["replies"][0]
        self.assertEqual("repair_required", reply["status"])
        self.assertEqual(["/shortlist/wave/columns/0 (unknown column)"],
                         reply["locations"])
        self.assertFalse(self.find_record_path("SUR").exists())
        self.assertFalse(any("so the check drops" in line for line in lines))
        self.assertEqual("find_failed", self.origins_of("wave")[-1])

    def origins_of(self, name):
        """The origins of the attempts of ``name``, oldest first."""
        return [json.loads((path / "task.json").read_text()).get("origin")
                for path in sorted((self.work / "variables" / name
                                    / "attempts").iterdir())]

    def sur_payload_with_no_find(self):
        """The SUR payload after a run whose find failed, so no find is
        saved."""
        self.clear_keys()
        script = rf.RunScript()
        script.find_fail = {"SUR"}
        self.run_agent("SUR", script=script)
        self.assertFalse(self.find_record_path("SUR").exists())
        return self.payload("SUR")

    @staticmethod
    def good_find():
        return {"questions": [], "shortlist": {
            name: {"no_source": True, "reason": rf.NO_SOURCE}
            for name in SUR_MODEL}}

    def test_the_repair_of_a_brief_entry_passes_with_the_extra_entry(self):
        # Both directions in one find of two requests. Request 1 gives the
        # hhid entry and a wrong wave entry: the repair names wave only.
        # Request 2 gives the hhid entry and a good wave entry: the check
        # accepts it, and one dim line names hhid.
        payload = self.sur_payload_with_no_find()
        bad = self.good_find()
        bad["shortlist"].update(hhid=dict(self.HHID), wave=dict(self.WRONG))
        good = self.good_find()
        good["shortlist"]["hhid"] = dict(self.HHID)
        runners: list = []
        dims: list[str] = []
        found = qx.find_or_load(
            self.survey, payload, section="SUR", variables=SUR_MODEL,
            runner_factory=geo.factory(runners, [[(qx.FIND_TOOL, bad)],
                                                 [(qx.FIND_TOOL, good)]]),
            dim=dims.append, say=lambda text: None)
        self.assertEqual(2, runners[0].requests)
        first, second = runners[0].replies
        self.assertEqual("repair_required", first[0]["status"])
        self.assertEqual(["/shortlist/wave/columns/0 (unknown column)"],
                         first[0]["locations"])
        self.assertEqual([{"status": "accepted"}], second)
        self.assertEqual(sorted(SUR_MODEL), sorted(found["shortlist"]))
        self.assertEqual(["The SUR find gave an entry for hhid, which the "
                          "find does not cover, so the check drops it."], dims)
        self.assertEqual(sorted(SUR_MODEL),
                         sorted(self.saved_record("SUR")["find"]["shortlist"]))

    def test_an_entry_for_a_name_outside_the_payload_keeps_the_refusal(self):
        # The check drops only the entries of payload variables that left
        # the brief. An invented name that is not a payload variable keeps
        # the refusal, and no line prints it. The repair then drops the
        # entries of year, hhid and pid with one dim line.
        payload = self.sur_payload_with_no_find()
        self.assertLess(list(payload.task_paths).index("year"),
                        list(payload.task_paths).index("hhid"))
        bad = self.good_find()
        bad["shortlist"]["invented_name"] = dict(self.HHID)
        good = self.good_find()
        for name in ("pid", "hhid", "year"):
            good["shortlist"][name] = dict(self.HHID)
        runners: list = []
        dims: list[str] = []
        found = qx.find_or_load(
            self.survey, payload, section="SUR", variables=SUR_MODEL,
            runner_factory=geo.factory(runners, [[(qx.FIND_TOOL, bad)],
                                                 [(qx.FIND_TOOL, good)]]),
            dim=dims.append, say=lambda text: None)
        first, second = runners[0].replies
        self.assertEqual("repair_required", first[0]["status"])
        self.assertEqual(["/shortlist (additionalProperties)"],
                         first[0]["locations"])
        self.assertEqual([{"status": "accepted"}], second)
        self.assertEqual(sorted(SUR_MODEL), sorted(found["shortlist"]))
        self.assertEqual(["The SUR find gave entries for year, hhid and pid, "
                          "which the find does not cover, so the check drops "
                          "them."], dims)
        self.assertFalse(any("invented_name" in line for line in dims))


if __name__ == "__main__":
    unittest.main()
