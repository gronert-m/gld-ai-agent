"""Tests of the category thesaurus in the fill and in [s] (step 1b).

Added (2026-10-08, category thesaurus). Owner, 2026-10-08: "Yes so we have
some kind of thesaurus", and for the card: "No card change". The tests point
thesaurus.ROOT at a temporary folder. The fill tests use the GEO fixtures of
test_section_fill.py, and the [s] tests the GEO section run of
test_card_modes.py. Every label, rule and approval in here is invented. A
scripted runner answers each request, so no model call and no network call
happen. Each rule is tested in both directions.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import geo_fixtures as geo  # noqa: E402
import proposal_transport  # noqa: E402
import section_session  # noqa: E402
import test_card_modes as modes  # noqa: E402
import test_section_fill as fill_tests  # noqa: E402
import thesaurus  # noqa: E402

APPROVAL = {"by": "owner", "date": "2026-10-09", "words": "Yes (invented)"}
SUBMIT = proposal_transport.TOOL_NAME
# The match of the urban file below on the GEO fixtures: the column
# Urban_Rural has the labels Urban (1) and Rural (2).
URBAN_MATCH = {"column": "Urban_Rural", "stored_code": "1", "label": "Urban",
               "gld_code": 1}


def urban_file(*, town="URBAN", answer_key_survey=geo.SURVEY_ID):
    """An invented urban file. "Rural" is seen only in the survey of the
    fill, so it is the answer key of that fill and never matches."""
    return {"schema_version": "1", "variable": "urban", "entries": [
        {"id": "town", "gld_code": 1,
         "labels": [{"text": town, "language": "en"}],
         "source": {"kind": "owner_rule", "reference": "an invented rule"},
         "approval": dict(APPROVAL)},
        {"id": "village", "gld_code": 0,
         "labels": [{"text": "Rural", "language": "en"}],
         "source": {"kind": "past_do_files", "reference": "an invented do-file",
                    "surveys": [{"survey": answer_key_survey,
                                 "column": "Urban_Rural", "code": "2",
                                 "do_file": "invented.do", "line": 3}]},
         "approval": dict(APPROVAL)},
    ]}


def submit_properties(tools):
    tool = next(item for item in tools if item["name"] == SUBMIT)
    return tool["input_schema"]


class ThesaurusFolder:
    """thesaurus.ROOT in a temporary folder of the case."""

    def use_folder(self, case, *, make=True):
        temporary = tempfile.TemporaryDirectory()
        case.addCleanup(temporary.cleanup)
        root = Path(temporary.name) / "thesaurus"
        if make:
            root.mkdir()
        patch = mock.patch.object(thesaurus, "ROOT", root)
        patch.start()
        case.addCleanup(patch.stop)
        return root


class FillCase(fill_tests.SectionFillCase, ThesaurusFolder):
    def setUp(self):
        super().setUp()
        self.folder = self.use_folder(self)

    def write(self, document, name="urban.json"):
        (self.folder / name).write_text(json.dumps(document), encoding="utf-8")

    def request(self, runner):
        """The bytes of the first request: the system text, the tools and
        the opening."""
        return (runner.system,
                json.dumps(runner.tools, sort_keys=True, ensure_ascii=False),
                runner.texts[0])


class TheFillSliceTests(FillCase):
    def test_a_match_goes_into_the_evidence_and_the_tool_offers_the_changes(self):
        self.write(urban_file())
        result, runners = self.fill([self.three_good()])
        self.assertEqual({}, result.failed)
        opening = json.loads(runners[0].texts[0])
        part = opening["evidence"]["thesaurus"]
        self.assertEqual(list(thesaurus.RULES), part["rules"])
        # "Rural" is the answer key of this survey, so only "Urban" matches.
        self.assertEqual({"urban": [URBAN_MATCH]}, part["matches"])
        self.assertNotIn("entry", json.dumps(part["matches"]))
        schema = submit_properties(runners[0].tools)
        self.assertIn("thesaurus_changes", schema["properties"])
        self.assertEqual(["variable", "proposal"], schema["required"])
        # The prompt file does not change: the rules are in the evidence.
        # CHANGED (2026-11-14, Fill procedure): the Fill prompt gets the
        # ordered steps of a batch (prompt_with_procedure), as in
        # test_section_fill.
        self.assertEqual(section_session.prompt_for_tools(
            section_session.prompt_for_section(
                section_session.prompt_with_procedure(
                    section_session.FILL_PROMPT.read_text(encoding="utf-8")),
                "GEO"),
            runners[0].tools), runners[0].system)

    def test_the_answer_key_survey_of_another_year_matches(self):
        self.write(urban_file(answer_key_survey="GEO_2019_LFS"))
        _result, runners = self.fill([self.three_good()])
        part = json.loads(runners[0].texts[0])["evidence"]["thesaurus"]
        self.assertEqual([URBAN_MATCH, {"column": "Urban_Rural", "stored_code": "2",
                                        "label": "Rural", "gld_code": 0}],
                         part["matches"]["urban"])

    def test_a_fill_with_no_match_sends_the_request_of_a_fill_with_no_file(self):
        # A folder that does not exist: the thesaurus of before this build.
        missing = self.folder.parent / "absent"
        with mock.patch.object(thesaurus, "ROOT", missing):
            _result, runners = self.fill([self.three_good()], batch="b0")
        before = self.request(runners[0])
        cases = {
            "an empty folder": None,
            "a file with no match": urban_file(town="Town (invented)"),
            # The file urban.json names the variable urban, but a code is not
            # a code of the contract.
            "a file that fails the check": {**urban_file(), "entries": [
                {**urban_file()["entries"][0], "gld_code": 7}]},
            "a file of another variable": {"schema_version": "1",
                                           "variable": "empstat", "entries": [
                {"id": "a", "gld_code": 1, "labels": [{"text": "Urban",
                                                       "language": "en"}],
                 "source": {"kind": "owner_rule", "reference": "invented"},
                 "approval": dict(APPROVAL)}]},
        }
        for number, (name, document) in enumerate(cases.items(), start=1):
            with self.subTest(case=name):
                folder = self.folder.parent / f"case{number}"
                folder.mkdir()
                if document is not None:
                    (folder / f"{document['variable']}.json").write_text(
                        json.dumps(document), encoding="utf-8")
                with mock.patch.object(thesaurus, "ROOT", folder):
                    _result, runners = self.fill([self.three_good()],
                                                 batch=f"b{number}")
                self.assertEqual(before, self.request(runners[0]))
        # The request holds no part of the thesaurus.
        system, tools, opening = before
        for text in (system, tools, opening):
            self.assertNotIn("thesaurus", text)
        self.assertEqual({"variable", "proposal"},
                         set(submit_properties(json.loads(tools))["properties"]))
        self.assertEqual(proposal_transport.section_tool_schema(list(geo.BATCH)),
                         next(item for item in json.loads(tools)
                              if item["name"] == SUBMIT))

    def test_the_submit_tool_of_before_is_the_default(self):
        names = list(geo.BATCH)
        plain = proposal_transport.section_tool_schema(names)
        self.assertEqual(plain, proposal_transport.section_tool_schema(
            names, thesaurus=False))
        self.assertEqual({"variable", "proposal"},
                         set(plain["input_schema"]["properties"]))
        offered = proposal_transport.section_tool_schema(names, thesaurus=True)
        self.assertEqual(["variable", "proposal"],
                         offered["input_schema"]["required"])
        changes = offered["input_schema"]["properties"]["thesaurus_changes"]
        self.assertEqual(50, changes["maxItems"])
        self.assertEqual(["column", "stored_code", "reason"],
                         changes["items"]["required"])
        # The single-variable tool and the saved payload tool keep their form.
        self.assertEqual(proposal_transport.tool_schema("urban"),
                         proposal_transport.section_tool_schema(["urban"]))


class TheSubmitTests(FillCase):
    def calls(self, changes=None, *, key=True):
        urban = {"variable": "urban", "proposal": geo.urban_recode()}
        if key:
            urban["thesaurus_changes"] = changes
        return [geo.call("subnatid1", geo.subnatid1_recode()),
                geo.call("survey", geo.survey_unresolved()),
                (SUBMIT, urban)]

    def used(self, variable="urban"):
        path = self.attempt(variable) / thesaurus.USED_FILE
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def test_a_submit_with_no_changes_is_accepted_and_writes_the_record(self):
        self.write(urban_file())
        result, _runners = self.fill([self.calls(key=False)])
        self.assertEqual({}, result.failed)
        record = self.used()
        self.assertEqual("1", record["schema_version"])
        self.assertEqual("urban", record["variable"])
        self.assertEqual(geo.SURVEY_ID, record["survey"])
        self.assertIsNone(record["skipped"])
        self.assertEqual([{**URBAN_MATCH, "entry": "town",
                           "source": "an owner rule", "approved": "2026-10-09"}],
                         record["matches"])
        self.assertEqual([], record["changes"])
        self.assertEqual("urban.json", record["file"]["ref"])
        # A slot with no thesaurus file writes no record.
        self.assertIsNone(self.used("subnatid1"))
        self.assertIsNone(self.used("survey"))

    def test_a_submit_with_changes_is_accepted_and_the_proposal_has_no_such_key(self):
        self.write(urban_file())
        changes = [{"column": "Urban_Rural", "stored_code": "1",
                    "reason": "Invented: the form says so."}]
        result, _runners = self.fill([self.calls(changes)])
        self.assertEqual({}, result.failed)
        proposal = json.loads((self.attempt("urban") / "proposal.json").read_text())
        self.assertNotIn("thesaurus_changes", json.dumps(proposal))
        self.assertEqual(changes, self.used()["changes"])

    def test_a_malformed_list_is_dropped_and_the_proposal_is_accepted(self):
        self.write(urban_file())
        for number, changes in enumerate(("not a list", [{"column": 1}], None),
                                         start=1):
            with self.subTest(changes=changes):
                result, _runners = self.fill([self.calls(changes)],
                                             batch=f"m{number}")
                self.assertEqual({}, result.failed)
                path = self.attempt("urban", f"m{number}") / thesaurus.USED_FILE
                self.assertEqual([], json.loads(path.read_text())["changes"])

    def test_a_fill_with_no_match_keeps_the_envelope_rule_of_before(self):
        # The submit tool of this fill has no thesaurus_changes, so the
        # argument is an unexpected field, as before this build.
        self.write(urban_file(town="Town (invented)"))
        changes = [{"column": "Urban_Rural", "stored_code": "1", "reason": "x"}]
        _result, runners = self.fill([self.calls(changes)])
        # The envelope check raises, and the scripted transport reports the
        # call as failed, as before this build.
        self.assertEqual({"status": "failed", "error": "ProposalTransportError"},
                         runners[0].replies[0][2])
        self.assertFalse((self.attempt("urban") / "proposal.json").exists())
        _result, runners = self.fill([self.calls(key=False)], batch="b2")
        self.assertEqual("accepted", runners[0].replies[0][2]["status"])

    def test_a_failed_record_write_keeps_the_accepted_proposal(self):
        self.write(urban_file())
        real = section_session._atomic_json

        def refuse(path, value, *, root):
            if path.name == thesaurus.USED_FILE:
                raise OSError("invented: the disk is full")
            return real(path, value, root=root)

        with mock.patch.object(section_session, "_atomic_json", side_effect=refuse):
            result, _runners = self.fill([self.calls(key=False)])
        self.assertEqual({}, result.failed)
        self.assertTrue((self.attempt("urban") / "proposal.json").exists())
        self.assertIsNone(self.used())


class TheCardConversationTests(modes.ModeCase, ThesaurusFolder):
    """[s] on the urban card of the GEO section run."""

    def setUp(self):
        super().setUp()
        folder = self.use_folder(self)
        # The town entry only: the survey of this run is not geo.SURVEY_ID.
        document = urban_file()
        document["entries"] = document["entries"][:1]
        (folder / "urban.json").write_text(json.dumps(document),
                                           encoding="utf-8")

    def match(self, opening):
        return opening["evidence"]["thesaurus"]["matches"]["urban"]

    def test_change_mode_gets_the_slice_and_writes_its_record(self):
        # Every talk starts in question mode (cd23a02, no word triggers). The
        # scripted agent of question mode calls request_change, and the
        # change session follows with the full context.
        script = modes.Script()
        code, _lines, text = self.run_geo(script, "yes", "a", "s", modes.NOTE, "a")
        self.assertEqual(0, code, text)
        fills = [item for item in script.sessions
                 if item.get("kind") == "section_fill_task"]
        self.assertEqual([URBAN_MATCH], self.match(fills[0]["opening"]))
        # CHANGED (2026-10-27, the card agent): one session, so one talk.
        # The test asserted a question session with no slice first. Owner,
        # 2026-10-26: "Yes please" (one session).
        talk, = self.talks(script)
        self.assertEqual("urban", talk["opening"]["card"]["variable"])
        self.assertNotIn("mode", talk["opening"])
        self.assertEqual([URBAN_MATCH], self.match(talk["opening"]))
        self.assertIn("thesaurus_changes",
                      submit_properties(talk["tools"])["properties"])
        # The fill attempt and the attempt of the change each hold a record.
        records = [path for path in self.attempts("urban")
                   if (path / thesaurus.USED_FILE).exists()]
        self.assertEqual(2, len(records))

    def test_a_question_gets_the_slice_of_the_one_session(self):
        # CHANGED (2026-10-27, the card agent): this test was
        # test_question_mode_gets_no_slice. It asserted that the short
        # opening of question mode held no thesaurus slice and offered no
        # submit tool. The talk has one session with the full context now,
        # so a question gets the slice and the submit tool too, and the
        # agent that only answers changes nothing. Owner, 2026-10-26: "Yes
        # please" (one session).
        script = modes.Script()
        script.talk_with = lambda opening, first: []
        script.talk_reply = modes.REPLY
        code, _lines, text = self.run_geo(script, "yes", "a", "s",
                                          modes.QUESTION, "", "a")
        self.assertEqual(0, code, text)
        talk, = self.talks(script)
        self.assertNotIn("mode", talk["opening"])
        self.assertEqual([URBAN_MATCH], self.match(talk["opening"]))
        self.assertIn(SUBMIT, [tool["name"] for tool in talk["tools"]])
        records = [path for path in self.attempts("urban")
                   if (path / thesaurus.USED_FILE).exists()]
        self.assertEqual(1, len(records))


if __name__ == "__main__":
    unittest.main()
