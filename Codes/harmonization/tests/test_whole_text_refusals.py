"""The refusals of the proposal transport name every fault pointer.

Added (2026-11-14, card text has no limit). Owner, 2026-11-14: "No text cut
please". A refusal message goes to the card history (revision_refused), to
the reason of a fill_failed card and to the model. The message names every
pointer. The locations field of the reply keeps its bound. Each pointer
still comes from trusted schema names and array indexes, so no value of the
data shows. Every pointer, rule text, id and name here is INVENTED.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

from jsonschema import ValidationError  # noqa: E402

import card_log  # noqa: E402
import proposal_transport as transport  # noqa: E402
import section_session  # noqa: E402

RULE = transport.PERSON_NO_PERSON


def person_refusal(count: int):
    """The person-evidence refusal of ``count`` INVENTED items in a fill."""
    proposal = {"evidence": [{"kind": "person_instruction", "reference": "message 1",
                              "page": None, "quote": None} for _ in range(count)]}
    session = types.SimpleNamespace(person_basis=False, person_messages=())
    return transport._person_evidence(proposal, session)


def history_lines(error) -> list[str]:
    """The card history lines of one refusal, through the real reply."""
    reply = section_session.VariableAgentSession._repair_reply(error)
    payload = card_log.refused_payload(transport.REPAIR_TOOL_NAME, reply)
    return card_log._entry({"event": "revision_refused", "payload": payload})


def fill_reason(error) -> str:
    """The reason of the fill_failed card of one refusal."""
    slot = mock.Mock(_error_counts=[], last_check_message=None,
                     stopped_by_person=False, proposal_persisted=False)
    section_session.VariableAgentSession._note_check_failure(slot, error)
    return section_session.SectionFillSession._failure_reason(slot)


def refusal(proposal: dict, **checks):
    """The refusal of _validate_candidate, with the catalog check mocked."""
    with mock.patch.object(transport.schema_catalog, "validate_proposal", **checks):
        try:
            transport._validate_candidate(proposal, available_columns=(),
                                          proposal_schema={},
                                          require_questionnaire_evidence=True)
        except transport._CandidateValidationError as error:
            return error
    raise AssertionError("the check accepted the INVENTED proposal")


def unbound_refusal(locations: list[str]):
    """The unbound-question refusal of INVENTED locations."""
    result = {"question_inputs_without_confirmed_bindings": ["q101", "q102"],
              "unbound_question_locations": locations}
    return refusal({"variable": "educat7", "status": "proposed", "questions": ["q101"]},
                   return_value=result)


def schema_refusal(count: int):
    """The schema refusal of one INVENTED error with ``count`` sub-errors."""
    sub = [ValidationError("invented", validator="type",
                           path=["mapping", index])
           for index in range(count)]
    error = ValidationError("invented", validator="anyOf",
                            path=["construction"], context=sub)
    return refusal({"variable": "educat7", "status": "proposed"}, side_effect=error)


class PersonEvidenceTests(unittest.TestCase):
    def test_45_faults_show_45_pointers_on_the_card(self):
        error = person_refusal(45)
        message = str(error)
        self.assertEqual(45, message.count("/evidence/"))
        self.assertIn("/evidence/44/kind)", message)
        lines = history_lines(error)
        self.assertEqual(45, lines[1].count("/evidence/"))
        self.assertEqual(45, fill_reason(error).count("/evidence/"))
        # The locations field keeps its bound.
        self.assertEqual(transport.MAX_REPORTED_LOCATIONS, len(error.locations))

    def test_three_faults_give_the_message_of_before(self):
        error = person_refusal(3)
        self.assertEqual(
            RULE + " (PersonInstructionError at proposal:/evidence/0/kind,"
            "/evidence/1/kind,/evidence/2/kind)", str(error))
        self.assertEqual(("/evidence/0/kind", "/evidence/1/kind", "/evidence/2/kind"),
                         error.locations)
        self.assertEqual(3, error.error_count)


class DryRunTests(unittest.TestCase):
    def test_45_pointers_show_in_the_message(self):
        pointers = [f"/construction/mapping/{index}" for index in range(45)]
        error = transport._dry_run_refusal(["invented rule text."], pointers,
                                           "InventedCheck")
        self.assertEqual(45, str(error).count("/construction/mapping/"))
        self.assertTrue(str(error).endswith("/construction/mapping/44)"))
        self.assertEqual(transport.MAX_REPORTED_LOCATIONS, len(error.locations))

    def test_three_pointers_give_the_message_of_before(self):
        error = transport._dry_run_refusal(
            ["invented rule text."], ["/construction/mapping/0", "/construction/mapping/1",
                                      "/construction/mapping/1", "/construction/mapping/2"],
            "InventedCheck")
        self.assertEqual("invented rule text. (InventedCheck at proposal:"
                         "/construction/mapping/0,/construction/mapping/1,"
                         "/construction/mapping/2)", str(error))
        self.assertEqual(("/construction/mapping/0", "/construction/mapping/1",
                          "/construction/mapping/2"), error.locations)
        self.assertEqual("invented rule text. (InventedCheck at proposal:/construction)",
                         str(transport._dry_run_refusal(["invented rule text."], [],
                                                        "InventedCheck")))


class UnboundQuestionTests(unittest.TestCase):
    def test_20_unbound_locations_all_show(self):
        given = [f"/construction/mapping/{index}/when" for index in range(20)]
        error = unbound_refusal(given)
        message = str(error)
        self.assertEqual(20, message.count("/when"))
        self.assertTrue(message.endswith(",/construction/mapping/19/when)"))
        self.assertIn("q101, q102", message)

    def test_a_name_outside_the_schema_is_rebuilt_or_left_out(self):
        given = ["/construction/mapping/3/invented_secret_value",
                 "/invented_secret_top", "no pointer", 7]
        error = unbound_refusal(given)
        message = str(error)
        self.assertNotIn("invented_secret", message)
        self.assertNotIn("no pointer", message)
        self.assertIn("at proposal:/bindings,/construction/mapping/3)", message)
        self.assertEqual(["/construction/mapping/3"],
                         transport._safe_pointer_list(given, "educat7"))

    def test_two_locations_give_the_message_of_before(self):
        error = unbound_refusal(["/construction/mapping/0/when",
                                 "/construction/mapping/1/when"])
        self.assertEqual(
            "A data condition uses questions without a matched binding: q101, q102. "
            "Bind the question, or use a proxy or a provided variable for that step "
            "and name it in substitutes (QuestionnaireBindingError at proposal:"
            "/bindings,/construction/mapping/0/when,/construction/mapping/1/when)",
            str(error))
        self.assertEqual(["/bindings", "/construction/mapping/0/when",
                          "/construction/mapping/1/when"], list(error.locations))


class SchemaErrorTests(unittest.TestCase):
    def test_20_sub_errors_give_20_pointers(self):
        error = schema_refusal(20)
        message = str(error)
        self.assertEqual(20, message.count("/construction/mapping/"))
        self.assertTrue(message.endswith("/construction/mapping/19)"))
        self.assertEqual(20, fill_reason(error).count("/construction/mapping/"))

    def test_an_untrusted_name_is_not_shown(self):
        sub = [ValidationError("invented", validator="type",
                               path=["invented_secret_name", 0])]
        error = ValidationError("invented", validator="anyOf",
                                path=["construction"], context=sub)
        self.assertEqual(("/construction",),
                         transport._safe_proposal_locations(error, "educat7"))

    def test_two_sub_errors_give_the_message_of_before(self):
        error = schema_refusal(2)
        self.assertEqual(
            "The submitted proposal failed its authoritative local schema or "
            "reference checks (ValidationError at proposal:/construction/mapping/0,"
            "/construction/mapping/1)", str(error))
        self.assertEqual(("/construction/mapping/0", "/construction/mapping/1"),
                         error.locations)


def local_check_refusal(count: int, kind: str):
    """The refusal of the local schema check of an INVENTED arithmetic
    proposal. ``operation``: ``count`` evidence references of the wrong type.
    ``schema``: ``count`` evidence items with a page of the wrong type."""
    from test_arithmetic import arithmetic_proposal, col, num, output_schema
    proposal = arithmetic_proposal("whours", {"add": [col("h1"), num(1)]})
    if kind == "operation":
        proposal["construction"]["evidence_refs"] = list(range(count))
    else:
        item = dict(proposal["evidence"][0])
        proposal["evidence"] = [{**item, "id": f"e{index}", "page": "p"}
                                for index in range(count)]
    try:
        transport._validate_candidate(proposal, available_columns={"h1", "h2"},
                                      proposal_schema=output_schema("whours"))
    except transport._CandidateValidationError as error:
        return error
    raise AssertionError("the check accepted the INVENTED proposal")


LOCAL_POINTERS = {"operation": "/construction/evidence_refs/{}",
                  "schema": "/evidence/{}/page"}


class LocalSchemaCheckTests(unittest.TestCase):
    def test_45_errors_show_45_pointers_on_the_card(self):
        for kind, form in LOCAL_POINTERS.items():
            with self.subTest(kind=kind):
                error = local_check_refusal(45, kind)
                pointers = [form.format(index) for index in range(45)]
                listed = str(error).split("ValidationError at proposal:", 1)[1]
                self.assertEqual(sorted(pointers), sorted(listed[:-1].split(",")))
                self.assertTrue(all(p in history_lines(error)[1] for p in pointers))
                reason = fill_reason(error)
                self.assertTrue(all(p + "," in reason or p + ")" in reason
                                    for p in pointers))
                # The locations field keeps its bound.
                self.assertEqual(transport.MAX_REPORTED_LOCATIONS,
                                 len(error.locations))
                self.assertEqual(45, error.error_count)

    def test_one_operation_error_gives_the_message_of_before(self):
        error = local_check_refusal(1, "operation")
        self.assertEqual(
            "The submitted proposal failed its local schema check in 1 places "
            "(ValidationError at proposal:/construction/evidence_refs/0)", str(error))
        self.assertEqual(["/construction/evidence_refs/0"], list(error.locations))

    def test_three_schema_errors_give_the_message_of_before(self):
        error = local_check_refusal(3, "schema")
        self.assertEqual(
            "The submitted proposal failed its local schema check in 3 places "
            "(ValidationError at proposal:/evidence/0/page,/evidence/1/page,"
            "/evidence/2/page)", str(error))
        self.assertEqual(["/evidence/0/page", "/evidence/1/page", "/evidence/2/page"],
                         list(error.locations))

    def test_the_card_log_writes_the_45_pointers(self):
        for kind, form in LOCAL_POINTERS.items():
            with self.subTest(kind=kind):
                error = local_check_refusal(45, kind)
                reply = section_session.VariableAgentSession._repair_reply(error)
                payload = card_log.refused_payload(transport.REPAIR_TOOL_NAME, reply)
                with tempfile.TemporaryDirectory() as folder:
                    survey = Path(folder) / "INV_2030_LFS"
                    root = (survey / "INV_2030_LFS_V01_M_V01_A_GLD" / "Work"
                            / "harmonization")
                    root.mkdir(parents=True)
                    log = card_log.TalkLog(survey, variable="whours",
                                           section="labor", card_attempt=root / "a1")
                    self.assertTrue(log.write("revision_refused", "code", payload,
                                              attempt_id="a2", parent="a1"))
                    self.assertFalse(log.failed)
                    stored = json.loads(card_log.log_path(survey)
                                        .read_text(encoding="utf-8").splitlines()[0])
                self.assertEqual(str(error), stored["payload"]["message"])
                self.assertEqual(45, stored["payload"]["message"]
                                 .count(form.split("{}")[0]))


class CardLogWriteTests(unittest.TestCase):
    def test_the_card_log_writes_a_long_refusal(self):
        error = person_refusal(300)
        self.assertGreater(len(str(error)), 4000)
        reply = section_session.VariableAgentSession._repair_reply(error)
        payload = card_log.refused_payload(transport.REPAIR_TOOL_NAME, reply)
        with tempfile.TemporaryDirectory() as folder:
            survey = Path(folder) / "INV_2030_LFS"
            root = survey / "INV_2030_LFS_V01_M_V01_A_GLD" / "Work" / "harmonization"
            root.mkdir(parents=True)
            log = card_log.TalkLog(survey, variable="educat7", section="education",
                                   card_attempt=root / "a1")
            # The envelope of card_conversation._log_revision.
            self.assertTrue(log.write("revision_refused", "code", payload,
                                      attempt_id="a2", parent="a1"))
            self.assertFalse(log.failed)
            stored = [json.loads(line) for line in card_log.log_path(survey)
                      .read_text(encoding="utf-8").splitlines()]
        self.assertEqual(str(error), stored[0]["payload"]["message"])
        self.assertEqual(300, stored[0]["payload"]["message"].count("/evidence/"))
        self.assertEqual(20, len(stored[0]["payload"]["locations"]))


if __name__ == "__main__":
    unittest.main()
