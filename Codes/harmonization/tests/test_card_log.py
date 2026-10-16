"""The card log: the event writer and the free rebuild of the card events.

Added (2026-10-15, card log step 1). Owner, 2026-10-15: "i want an
automatic log for proposal and approved in the variable cards". The owner
then chose: "add only the missing events to the runs". The tests build
invented attempt folders in a temporary survey and rebuild their events
with card_log.export. Every survey, attempt, column, message and number
here is invented. No model call and no network call happen.
"""
from __future__ import annotations

import contextlib
import copy
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

from jsonschema import Draft7Validator  # noqa: E402

import card_log  # noqa: E402

SURVEY = "TST_2030_LFS"
HARMONIZED = "TST_2030_LFS_V01_M_V01_A_GLD"
# An invented respondent value. It must never reach a card event.
PLANTED = "RESPONDENT-VALUE-48213"
MESSAGE = "Invented note: code 4 means paid apprentice, so map it to 1."


def write(path: Path, value) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    return path


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def proposal(variable="empstat", *, rows=((1, 1), (2, 2), (3, 3)),
             sources=("q21",), limitations=0, bindings=()) -> dict:
    """An invented recode proposal with a mapping row for each pair."""
    return {
        "schema_version": "1.0", "variable": variable,
        "survey_id": SURVEY, "status": "proposed",
        "sources": [{"id": name, "kind": "raw_answer", "missing_codes": []}
                    for name in sources],
        "evidence": [{"id": "e1", "kind": "profile", "reference": sources[0],
                      "page": None, "quote": None}],
        "questions": [], "bindings": list(bindings),
        "construction": {
            "strategy": "recode_or_standardize", "source_id": sources[0],
            "mapping": [{"source_codes": [code], "target": target,
                         "evidence_refs": ["e1"]} for code, target in rows],
            "unmapped": "missing_and_flag", "evidence_refs": ["e1"],
            "explanation": "Invented explanation of the recode.",
        },
        "limitations": [{"affected_refs": [], "issue": f"Invented issue {n}.",
                         "needed_evidence": "Invented."}
                        for n in range(limitations)],
    }


def checker(status="review") -> dict:
    return {"schema_version": "1.0", "variable": "empstat", "status": status,
            "report": {"status": status, "summary": {"pass": 2, status: 1},
                       "findings": [
                           {"check": "domain", "status": "pass",
                            "message": "Invented.", "metrics": {}},
                           {"check": "benchmark", "status": status,
                            "message": "Invented.", "metrics": {}},
                           {"check": "row_stability", "status": "pass",
                            "message": "Invented.", "metrics": {}}]}}


class Survey:
    """An invented survey folder with its Work/harmonization folder."""

    def __init__(self, base: Path, name: str = SURVEY) -> None:
        self.path = base / name
        self.root = self.path / HARMONIZED / "Work" / "harmonization"
        self.root.mkdir(parents=True)

    def attempt(self, variable: str, attempt_id: str, *, task=None,
                started="2026-10-15T09:00:00+00:00", **files) -> Path:
        """One attempt folder. ``files`` maps a record name (for example
        acceptance_json) to its JSON value, or to bytes for a raw file."""
        folder = self.root / "variables" / variable / "attempts" / attempt_id
        record = {"schema_version": "1.0", "attempt_id": attempt_id,
                  "agent": "section-fill", "variable": variable,
                  "started_at_utc": started, "section": "JOB",
                  "section_batch": attempt_id.rsplit("-", 1)[0]}
        record.update(task or {})
        write(folder / "task.json", record)
        for key, value in files.items():
            name = key.replace("_json", ".json").replace("_", "-")
            if isinstance(value, bytes):
                (folder / name).write_bytes(value)
            else:
                write(folder / name, value)
        return folder

    def accepted(self, variable: str, attempt_id: str, body: dict, *,
                 at="2026-10-15T09:05:00+00:00", task=None, **files) -> Path:
        folder = self.attempt(variable, attempt_id, task=task,
                              proposal_json=body, **files)
        write(folder / "acceptance.json", {
            "schema_version": "1.0", "status": "accepted", "variable": variable,
            "proposal": {"ref": "proposal.json",
                         "sha256": sha(folder / "proposal.json")},
            "validation": {"schema_valid": True}, "accepted_at_utc": at})
        return folder

    def log(self, day: str, rows) -> None:
        path = self.root / "request-log" / f"{day}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row) + "\n")

    def export(self, **options) -> card_log.ExportResult:
        return card_log.export(self.path, **options)


def by(events, kind, attempt=None):
    return [event for event in events if event["event"] == kind
            and (attempt is None or event["attempt_id"] == attempt)]


class CardLogCase(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.base = Path(self._temp.name)
        self.survey = Survey(self.base)

    def tearDown(self) -> None:
        self._temp.cleanup()


class RevisionChainTest(CardLogCase):
    """A conversation revision gives the message, the parent and the
    changed list. An attempt with no conversation gives none of them."""

    def build(self, revised: dict) -> list[dict]:
        self.survey.accepted("empstat", "b1-empstat", proposal(),
                             checker_json=checker())
        self.survey.accepted(
            "empstat", "b2-empstat", revised,
            started="2026-10-15T09:10:00+00:00", at="2026-10-15T09:12:00+00:00",
            task={"agent": "card-conversation", "conversation_of": "b1-empstat",
                  "human_review_feedback": MESSAGE})
        return list(self.survey.export().events)

    def test_revision_gives_message_parent_and_changed(self) -> None:
        events = self.build(proposal(rows=((1, 1), (4, 1), (3, 3)),
                                     limitations=1))
        first = by(events, "proposal_accepted")
        self.assertEqual([event["attempt_id"] for event in first], ["b1-empstat"])
        self.assertIsNone(first[0]["parent_attempt_id"])
        self.assertNotIn("changed", first[0]["payload"])
        message, = by(events, "person_message")
        self.assertEqual(message["actor"], "person")
        self.assertEqual(message["attempt_id"], "b1-empstat")
        self.assertEqual(message["payload"], {"mode": "change", "text": MESSAGE,
                                              "revision_attempt": "b2-empstat"})
        revision, = by(events, "revision_accepted")
        self.assertEqual(revision["attempt_id"], "b2-empstat")
        self.assertEqual(revision["parent_attempt_id"], "b1-empstat")
        self.assertEqual(revision["payload"]["changed"],
                         ["mapping row 2", "limitations"])
        self.assertEqual(revision["payload"]["session"], "card-conversation")
        order = [event["event"] for event in events]
        self.assertLess(order.index("person_message"),
                        order.index("revision_accepted"))

    def test_same_proposal_gives_an_empty_changed_list(self) -> None:
        events = self.build(proposal())
        revision, = by(events, "revision_accepted")
        self.assertEqual(revision["payload"]["changed"], [])

    def test_changed_names_parts_and_never_values(self) -> None:
        old = proposal()
        new = proposal(sources=("q22",), bindings=[{"id": "b1"}])
        new["construction"]["strategy"] = "direct_copy"
        parts = card_log.changed_parts(old, new)
        self.assertEqual(parts[:2], ["strategy", "source_ids"])
        self.assertIn("bindings", parts)
        self.assertIn("evidence", parts)
        for part in parts:
            self.assertNotIn("q22", part)
        same = copy.deepcopy(old)
        same["sources"][0]["missing_codes"] = [99]
        self.assertEqual(card_log.changed_parts(old, same), ["sources"])

    def test_accepted_payload_holds_the_facts(self) -> None:
        events = self.build(proposal())
        first, = by(events, "proposal_accepted")
        payload = first["payload"]
        folder = self.survey.root / "variables/empstat/attempts/b1-empstat"
        self.assertEqual(payload["strategy"], "recode_or_standardize")
        self.assertEqual(payload["source_ids"], ["q21"])
        self.assertEqual(payload["mapping_rows"], 3)
        self.assertEqual(payload["limitations"], 0)
        self.assertEqual(payload["proposal"], {
            "path": "variables/empstat/attempts/b1-empstat/proposal.json",
            "sha256": sha(folder / "proposal.json")})
        self.assertEqual(payload["checks"], {
            "status": "review", "counts": {"pass": 2, "review": 1},
            "flagged": [{"check": "benchmark", "status": "review"}]})
        self.assertEqual(first["agent"], "JOB")
        self.assertEqual(first["at"], "2026-10-15T09:05:00.000000Z")
        self.assertEqual(first["run_id"], card_log.REBUILT_RUN)


class DecisionTest(CardLogCase):
    """approval.json, skip.json, retry.json and failure.json each give
    their event. An attempt with no decision gives no decision event."""

    def test_each_record_gives_its_event(self) -> None:
        self.survey.accepted("empstat", "b1-empstat", proposal(),
                             checker_json=checker(),
                             approval_json={
                                 "schema_version": "1.0", "decision": "approve",
                                 "decided_at_utc": "2026-10-15T10:00:00+00:00",
                                 "variable": "empstat",
                                 "checker_status": "review",
                                 "review_acknowledged": True,
                                 "approval_scope": "complete_result"})
        self.survey.accepted("age", "b1-age", proposal("age", sources=("q3",)),
                             skip_json={"schema_version": "1.0",
                                        "decision": "skip",
                                        "decided_at_utc": "2026-10-15T10:01:00Z",
                                        "variable": "age"})
        self.survey.accepted("urban", "b1-urban", proposal("urban"),
                             retry_json={"schema_version": "1.0",
                                         "decision": "retry",
                                         "decided_at_utc": "2026-10-15T10:02:00Z",
                                         "variable": "urban",
                                         "instructions": MESSAGE})
        self.survey.attempt("wage_no_compen", "b1-wage_no_compen", failure_json={
            "schema_version": "1.0", "attempt_id": "b1-wage_no_compen",
            "status": "failed", "error_type": "SectionSessionError",
            "proposal_saved": False,
            "reason": "The invented check refused the unit.",
            "failed_at_utc": "2026-10-15T09:30:00+00:00"})
        events = list(self.survey.export().events)

        approved, = by(events, "approved")
        self.assertEqual(approved["attempt_id"], "b1-empstat")
        self.assertEqual(approved["actor"], "person")
        self.assertEqual(approved["payload"]["acknowledged"], ["benchmark"])
        self.assertEqual(approved["payload"]["approval_scope"], "complete_result")
        self.assertTrue(approved["payload"]["review_acknowledged"])
        skipped, = by(events, "skipped")
        self.assertEqual(skipped["attempt_id"], "b1-age")
        self.assertEqual(skipped["agent"], "DEM")
        retry, = by(events, "retry_requested")
        self.assertEqual(retry["attempt_id"], "b1-urban")
        self.assertFalse(retry["payload"]["automatic_feedback"])
        self.assertNotIn("text", retry["payload"])
        message, = by(events, "person_message")
        self.assertEqual(message["payload"], {"mode": "retry", "text": MESSAGE})
        refused, = by(events, "proposal_refused")
        self.assertEqual(refused["attempt_id"], "b1-wage_no_compen")
        self.assertEqual(refused["actor"], "code")
        self.assertEqual(refused["payload"]["reason"],
                         "The invented check refused the unit.")
        self.assertFalse(refused["payload"]["proposal_saved"])
        for attempt in ("b1-age", "b1-urban", "b1-wage_no_compen"):
            self.assertEqual(by(events, "approved", attempt), [])
        for attempt in ("b1-empstat", "b1-urban", "b1-wage_no_compen"):
            self.assertEqual(by(events, "skipped", attempt), [])
        self.assertEqual(by(events, "proposal_accepted", "b1-wage_no_compen"), [])

    def test_no_decision_gives_no_decision_event(self) -> None:
        self.survey.accepted("empstat", "b1-empstat", proposal(),
                             checker_json=checker("pass"))
        events = list(self.survey.export().events)
        self.assertEqual([event["event"] for event in events],
                         ["proposal_accepted"])

    def test_a_person_stop_is_a_person_refusal(self) -> None:
        self.survey.attempt("empstat", "b1-empstat", failure_json={
            "schema_version": "1.0", "status": "failed",
            "error_type": "SectionSessionError", "proposal_saved": False,
            "stopped_by": "person", "failed_at_utc": "2026-10-15T09:30:00Z"})
        refused, = self.survey.export().events
        self.assertEqual(refused["actor"], "person")

    def test_the_attempt_after_a_retry_names_it_as_parent(self) -> None:
        self.survey.accepted("urban", "b1-urban", proposal("urban"),
                             retry_json={"schema_version": "1.0",
                                         "decision": "retry",
                                         "decided_at_utc": "2026-10-15T10:02:00Z",
                                         "variable": "urban",
                                         "instructions": MESSAGE})
        self.survey.accepted("urban", "b2-urban", proposal("urban", limitations=1),
                             started="2026-10-15T10:03:00Z",
                             at="2026-10-15T10:04:00Z",
                             task={"human_review_feedback": MESSAGE})
        self.survey.accepted("urban", "b3-urban", proposal("urban"),
                             started="2026-10-15T10:05:00Z",
                             at="2026-10-15T10:06:00Z",
                             task={"human_review_feedback": "Another invented note."})
        events = list(self.survey.export().events)
        revision, = by(events, "revision_accepted")
        self.assertEqual(revision["attempt_id"], "b2-urban")
        self.assertEqual(revision["parent_attempt_id"], "b1-urban")
        self.assertEqual(revision["payload"]["changed"], ["limitations"])
        messages = by(events, "person_message")
        self.assertEqual([(m["attempt_id"], m["payload"]["mode"]) for m in messages],
                         [("b1-urban", "retry"), ("b3-urban", "note")])
        later, = by(events, "proposal_accepted", "b3-urban")
        self.assertIsNone(later["parent_attempt_id"])

    def test_a_code_card_is_accepted_by_code(self) -> None:
        self.survey.attempt("empstat", "b1-empstat", failure_json={
            "schema_version": "1.0", "status": "failed",
            "error_type": "SectionSessionError", "proposal_saved": False,
            "failed_at_utc": "2026-10-15T09:30:00Z"})
        unresolved = proposal()
        unresolved.update(status="unresolved", construction=None, limitations=[
            {"affected_refs": [], "issue": "Invented.", "needed_evidence": "Invented."}])
        self.survey.attempt("empstat", "code-empstat", proposal_json=unresolved,
                            started="2026-10-15T09:31:00Z",
                            task={"agent": "section-run", "origin": "failed_fill",
                                  "model_attempt": "b1-empstat"})
        events = list(self.survey.export().events)
        card, = by(events, "proposal_accepted")
        self.assertEqual(card["attempt_id"], "code-empstat")
        self.assertEqual(card["parent_attempt_id"], "b1-empstat")
        self.assertEqual(card["actor"], "code")
        self.assertEqual(card["payload"]["origin"], "failed_fill")
        self.assertEqual(card["payload"]["status"], "unresolved")
        self.assertIsNone(card["payload"]["strategy"])
        self.assertEqual(by(events, "revision_accepted"), [])


class CostTest(CardLogCase):
    """The request-log lines sum by attempt id. A batch line counts for
    each variable of the batch with logged_as the batch."""

    def test_costs_sum_by_attempt(self) -> None:
        self.survey.accepted("empstat", "b1-empstat", proposal())
        self.survey.accepted("age", "b1-age", proposal("age"))
        self.survey.accepted("urban", "talk7-urban", proposal("urban"),
                             task={"section_batch": "talk7"})
        self.survey.accepted("hsize", "b9-hsize", proposal("hsize"),
                             task={"section_batch": "b9"})
        row = {"agent": "section-fill", "variable": "JOB", "status": "completed"}
        self.survey.log("2026-10-14", [
            {**row, "attempt_id": "b1", "input_tokens": 100, "output_tokens": 10},
            {**row, "attempt_id": "b1", "input_tokens": 200, "output_tokens": 20}])
        self.survey.log("2026-10-15", [
            {**row, "attempt_id": "b1", "input_tokens": 300, "output_tokens": 30},
            {**row, "attempt_id": "talk7-urban", "input_tokens": 50,
             "output_tokens": 5},
            {**row, "attempt_id": "talk7", "input_tokens": 9999,
             "output_tokens": 999},
            {**row, "attempt_id": "other", "input_tokens": 7, "output_tokens": 1}])
        events = list(self.survey.export().events)
        cost = {event["attempt_id"]: event["payload"].get("cost")
                for event in by(events, "proposal_accepted")}
        self.assertEqual(cost["b1-empstat"], {"requests": 3, "input_tokens": 600,
                                              "output_tokens": 60,
                                              "logged_as": "b1"})
        self.assertEqual(cost["b1-age"], cost["b1-empstat"])
        self.assertEqual(cost["talk7-urban"], {"requests": 1, "input_tokens": 50,
                                               "output_tokens": 5,
                                               "logged_as": "talk7-urban"})
        self.assertIsNone(cost["b9-hsize"])

    def test_the_cost_of_a_failed_attempt_goes_on_its_refusal(self) -> None:
        self.survey.attempt("empstat", "b1-empstat", failure_json={
            "schema_version": "1.0", "status": "interrupted",
            "error_type": "GatewayError", "proposal_saved": False,
            "interruption": "gateway", "gateway_status": "HTTP 500",
            "failed_at_utc": "2026-10-15T09:30:00Z"})
        self.survey.log("2026-10-15", [{"attempt_id": "b1", "input_tokens": 40,
                                        "output_tokens": 4}])
        refused, = self.survey.export().events
        self.assertEqual(refused["payload"]["cost"]["requests"], 1)
        self.assertEqual(refused["payload"]["status"], "interrupted")
        self.assertEqual(refused["payload"]["gateway_status"], "HTTP 500")


class StableIdTest(CardLogCase):
    def fill(self, survey: Survey) -> None:
        survey.accepted("empstat", "b1-empstat", proposal(),
                        checker_json=checker(),
                        approval_json={"schema_version": "1.0",
                                       "decision": "approve",
                                       "decided_at_utc": "2026-10-15T10:00:00Z",
                                       "variable": "empstat",
                                       "review_acknowledged": True})
        survey.accepted("empstat", "b2-empstat", proposal(limitations=1),
                        at="2026-10-15T09:20:00Z",
                        task={"conversation_of": "b1-empstat",
                              "human_review_feedback": MESSAGE})

    def test_a_second_export_gives_the_same_ids_and_bytes(self) -> None:
        self.fill(self.survey)
        first = self.survey.export()
        before = first.path.read_bytes()
        second = self.survey.export()
        self.assertEqual([e["event_id"] for e in first.events],
                         [e["event_id"] for e in second.events])
        self.assertEqual(before, second.path.read_bytes())
        ids = [e["event_id"] for e in first.events]
        self.assertEqual(len(ids), len(set(ids)))

    def test_another_survey_or_record_gives_other_ids(self) -> None:
        self.fill(self.survey)
        other = Survey(self.base, "TST_2031_LFS")
        self.fill(other)
        one = {e["event_id"] for e in self.survey.export().events}
        two = {e["event_id"] for e in other.export().events}
        self.assertEqual(one & two, set())
        self.assertNotEqual(
            card_log.stable_id(SURVEY, "empstat", "a", "approved", "1" * 64),
            card_log.stable_id(SURVEY, "empstat", "a", "approved", "2" * 64))


class BrokenFileTest(CardLogCase):
    def test_a_broken_file_gives_one_flag_and_is_skipped(self) -> None:
        self.survey.accepted("empstat", "b1-empstat", proposal())
        self.survey.attempt("age", "b1-age", proposal_json=b"{ not json",
                            acceptance_json={"schema_version": "1.0",
                                             "status": "accepted",
                                             "accepted_at_utc": "2026-10-15T09:00:00Z"})
        self.survey.attempt("urban", "b1-urban", skip_json=b"\xff\xfe broken")
        self.survey.log("2026-10-15", [{"attempt_id": "b1", "input_tokens": 1,
                                        "output_tokens": 1}])
        with (self.survey.root / "request-log" / "2026-10-15.jsonl").open(
                "a", encoding="utf-8") as handle:
            handle.write("{ broken line\n")
        result = self.survey.export()
        self.assertEqual([e["attempt_id"] for e in result.events], ["b1-empstat"])
        self.assertEqual(len(result.flags), 3)
        self.assertIn("flag: variables/age/attempts/b1-age/proposal.json could "
                      "not be read (JSONDecodeError); skipped.", result.flags)
        self.assertIn("flag: variables/urban/attempts/b1-urban/skip.json could "
                      "not be read (UnicodeDecodeError); skipped.", result.flags)
        self.assertIn("flag: request-log/2026-10-15.jsonl has 1 line(s) that "
                      "could not be read; those lines are skipped.", result.flags)
        self.assertEqual(result.events[0]["payload"]["cost"]["requests"], 1)

    def test_good_files_give_no_flag(self) -> None:
        self.survey.accepted("empstat", "b1-empstat", proposal())
        self.assertEqual(self.survey.export().flags, ())


class ValueFreeTest(CardLogCase):
    def test_a_planted_value_never_reaches_the_output(self) -> None:
        body = proposal()
        body["construction"]["explanation"] = f"Invented {PLANTED} text."
        body["evidence"][0]["quote"] = PLANTED
        self.survey.accepted(
            "empstat", "b1-empstat", body, checker_json={
                **checker(), "report": {**checker()["report"], "findings": [
                    {"check": "benchmark", "status": "review",
                     "message": f"Invented {PLANTED}.",
                     "metrics": {"value": PLANTED}}]}},
            result_json={"schema_version": "1.0", "variable": "empstat",
                         "summary": {"rows": [{"pid": PLANTED, "value": PLANTED}],
                                     "distribution": [{"label": PLANTED}]}})
        revised = copy.deepcopy(body)
        revised["construction"]["explanation"] = f"Other {PLANTED} text."
        revised["construction"]["mapping"][0]["target"] = PLANTED
        self.survey.accepted("empstat", "b2-empstat", revised,
                             at="2026-10-15T09:20:00Z",
                             task={"conversation_of": "b1-empstat",
                                   "human_review_feedback": MESSAGE})
        result = self.survey.export()
        text = result.path.read_text(encoding="utf-8")
        self.assertNotIn(PLANTED, text)
        revision, = by(result.events, "revision_accepted")
        self.assertEqual(revision["payload"]["changed"],
                         ["explanation", "mapping row 1"])
        self.assertIn(MESSAGE.replace('"', '\\"'), text)
        accepted, = by(result.events, "proposal_accepted")
        self.assertEqual(accepted["payload"]["result"]["path"],
                         "variables/empstat/attempts/b1-empstat/result.json")

    def test_the_typed_text_is_only_in_the_message_text(self) -> None:
        self.survey.accepted("empstat", "b1-empstat", proposal())
        self.survey.accepted("empstat", "b2-empstat", proposal(),
                             at="2026-10-15T09:20:00Z",
                             task={"conversation_of": "b1-empstat",
                                   "human_review_feedback": MESSAGE})
        events = self.survey.export().events
        holders = [event for event in events if MESSAGE in json.dumps(event)]
        self.assertEqual([event["event"] for event in holders], ["person_message"])
        self.assertEqual(holders[0]["payload"]["text"], MESSAGE)
        rest = dict(holders[0]["payload"])
        rest.pop("text")
        self.assertNotIn(MESSAGE, json.dumps(rest))


class SchemaTest(CardLogCase):
    def everything(self) -> list[dict]:
        self.survey.accepted("empstat", "b1-empstat", proposal(),
                             checker_json=checker(),
                             approval_json={"schema_version": "1.0",
                                            "decision": "approve",
                                            "decided_at_utc": "2026-10-15T10:00:00Z",
                                            "variable": "empstat",
                                            "review_acknowledged": True})
        self.survey.accepted("empstat", "b2-empstat", proposal(limitations=1),
                             at="2026-10-15T09:20:00Z",
                             task={"conversation_of": "b1-empstat",
                                   "human_review_feedback": MESSAGE},
                             local_failure_json={
                                 "schema_version": "1.0", "status": "failed",
                                 "stage": "execution",
                                 "error_type": "ProposalExecutionError",
                                 "error_code": "restricted_proposal_not_executable",
                                 "safe_explanation": "Invented.",
                                 "failed_at_utc": "2026-10-15T09:21:00Z"})
        self.survey.accepted("urban", "b1-urban", proposal("urban"),
                             retry_json={"schema_version": "1.0",
                                         "decision": "retry",
                                         "decided_at_utc": "2026-10-15T10:02:00Z",
                                         "variable": "urban",
                                         "instructions": MESSAGE,
                                         "automatic_feedback": "Invented."},
                             skip_json={"schema_version": "1.0",
                                        "decision": "skip",
                                        "decided_at_utc": "2026-10-15T10:01:00Z",
                                        "variable": "urban"})
        self.survey.attempt("age", "b1-age", failure_json={
            "schema_version": "1.0", "status": "failed", "error_type": "X",
            "proposal_saved": False, "stop": "limit", "looked_at": True,
            "failed_at_utc": "2026-10-15T09:30:00Z"})
        automatic = self.survey.root / "variables/educat4/automatic" / ("a" * 64)
        write(automatic / "derivation.json", {"schema_version": "1.0",
                                              "variable": "educat4",
                                              "parent": "educat7"})
        write(automatic / "approval.json", {"schema_version": "1.0",
                                            "decision": "approve",
                                            "decided_at_utc": "2026-10-15T11:00:00Z",
                                            "variable": "educat4",
                                            "checker_status": "pass",
                                            "review_acknowledged": False,
                                            "parent": "educat7"})
        waits = self.survey.root / "variables/occup_skill/automatic/waits-x1"
        write(waits / "skip.json", {"schema_version": "1.0", "decision": "skip",
                                    "decided_at_utc": "2026-10-15T11:01:00Z",
                                    "variable": "occup_skill",
                                    "waits_for": "occup"})
        manifest = self.survey.root / "full-test-run" / \
            "20261015T120000-abcdef123456" / "iteration-001" / "export.json"
        write(manifest, {
            "schema_version": "1.0", "survey": SURVEY, "status": "draft",
            "candidate": "TST_2030_LFS_V01_M_V01_A_GLD_ALL.do",
            "candidate_sha256": "c" * 64,
            "included": ["empstat", "educat4"],
            "pending": {"urban": "skipped", "age": "stale or unavailable inputs",
                        "wage_total": "outside active scope"},
            "records": [{"variable": "empstat",
                         "attempt": "variables\\empstat\\attempts\\b1-empstat"},
                        {"variable": "educat4",
                         "attempt": "variables/educat4/automatic/" + "a" * 64}]})
        return list(self.survey.export().events)

    def test_the_schema_is_a_valid_draft7_schema(self) -> None:
        schema = json.loads(card_log.SCHEMA_PATH.read_text(encoding="utf-8"))
        Draft7Validator.check_schema(schema)

    def test_every_event_passes_the_schema(self) -> None:
        events = self.everything()
        kinds = {event["event"] for event in events}
        self.assertEqual(kinds, {
            "proposal_accepted", "revision_accepted", "revision_refused",
            "proposal_refused", "person_message", "approved", "skipped",
            "retry_requested", "exported"})
        validator = Draft7Validator(json.loads(
            card_log.SCHEMA_PATH.read_text(encoding="utf-8")))
        for event in events:
            self.assertEqual(list(validator.iter_errors(event)), [], event["event"])
            self.assertEqual(card_log.validate(event), [])
        times = [card_log.parse_time(event["at"]) for event in events]
        self.assertEqual(times, sorted(times))

    def test_the_rebuilt_events_of_each_record(self) -> None:
        events = self.everything()
        local, = by(events, "revision_refused")
        self.assertEqual(local["payload"]["stage"], "execution")
        self.assertEqual(local["payload"]["error_code"],
                         "restricted_proposal_not_executable")
        retry, = by(events, "retry_requested")
        self.assertTrue(retry["payload"]["automatic_feedback"])
        stop, = by(events, "proposal_refused")
        self.assertEqual((stop["payload"]["stop"], stop["payload"]["looked_at"]),
                         ("limit", True))
        automatic = by(events, "approved", "a" * 64)[0]
        self.assertEqual(automatic["variable"], "educat4")
        self.assertEqual(automatic["payload"]["card"], "automatic")
        self.assertEqual(automatic["payload"]["parent_variable"], "educat7")
        waits, = by(events, "skipped", "waits-x1")
        self.assertEqual(waits["payload"]["waits_for"], "occup")
        exported = {event["variable"]: event for event in by(events, "exported")}
        self.assertEqual(set(exported), {"empstat", "educat4", "urban", "age"})
        self.assertEqual(exported["empstat"]["attempt_id"], "b1-empstat")
        self.assertEqual(exported["educat4"]["attempt_id"], "a" * 64)
        self.assertTrue(exported["empstat"]["payload"]["included"])
        self.assertEqual(exported["urban"]["payload"]["pending"], "skipped")
        self.assertEqual(exported["age"]["payload"]["pending"], "unresolved")
        self.assertIsNone(exported["age"]["attempt_id"])
        self.assertEqual(exported["age"]["run_id"], "20261015T120000-abcdef123456")
        self.assertEqual(exported["age"]["at"], "2026-10-15T12:00:00.000000Z")
        self.assertEqual(exported["age"]["payload"]["do_file"], {
            "name": "TST_2030_LFS_V01_M_V01_A_GLD_ALL.do", "sha256": "c" * 64})

    def test_the_schema_refuses_a_bad_event(self) -> None:
        good = card_log.make_event(survey_id=SURVEY, run_id="r1", agent="JOB",
                                   variable="empstat", event="approved",
                                   actor="person", attempt_id="b1-empstat")
        self.assertEqual(card_log.validate(good), [])
        bad = [
            {**good, "actor": "robot"},
            {**good, "event": "invented_event"},
            {key: value for key, value in good.items() if key != "run_id"},
            {**good, "at": "15 October 2026"},
            {**good, "attempt_id": "../escape"},
            {**good, "actor": "code", "payload": {"text": MESSAGE}},
            {**good, "event": "person_message", "payload": {"mode": "change"}},
            {**good, "event": "proposal_accepted", "actor": "code", "payload": {}},
            {**good, "extra": 1},
            {**good, "payload": {"value": float("nan")}},
            "not an event",
        ]
        for event in bad:
            problems = card_log.validate(event)
            self.assertNotEqual(problems, [], event)
            self.assertNotIn(MESSAGE, " ".join(problems))
            self.assertNotIn("robot", " ".join(problems))


class AppendEventTest(CardLogCase):
    def event(self, **change) -> dict:
        event = card_log.make_event(
            survey_id=SURVEY, run_id="r-20261015-0905", agent="JOB",
            variable="empstat", event="person_message", actor="person",
            attempt_id="b1-empstat",
            payload={"mode": "change", "text": MESSAGE})
        event.update(change)
        return event

    def test_a_good_event_is_appended(self) -> None:
        one, two = self.event(), self.event()
        self.assertTrue(card_log.append_event(self.survey.path, one))
        self.assertTrue(card_log.append_event(self.survey.path, two))
        path = self.survey.root / card_log.LOG_NAME
        lines = path.read_text(encoding="utf-8").splitlines()
        self.assertEqual([json.loads(line) for line in lines], [one, two])

    def test_the_append_uses_the_file_retry(self) -> None:
        with mock.patch.object(card_log.file_retry, "append") as append:
            self.assertTrue(card_log.append_event(self.survey.path, self.event()))
        path, text = append.call_args.args
        self.assertEqual(Path(path).resolve(),
                         (self.survey.root / card_log.LOG_NAME).resolve())
        self.assertTrue(text.endswith("\n"))
        self.assertEqual(text.count("\n"), 1)

    def test_a_bad_event_returns_false_and_writes_nothing(self) -> None:
        path = self.survey.root / card_log.LOG_NAME
        for event in (self.event(actor="model"), self.event(event_id="x"),
                      {"event": "approved"}, None):
            self.assertFalse(card_log.append_event(self.survey.path, event))
        self.assertFalse(path.exists())

    def test_a_failed_write_returns_false_and_never_raises(self) -> None:
        held = card_log.file_retry.FileHeldError("The system would not let ...")
        with mock.patch.object(card_log.file_retry, "append", side_effect=held):
            self.assertFalse(card_log.append_event(self.survey.path, self.event()))
        with mock.patch.object(card_log, "validate", side_effect=RuntimeError("x")):
            self.assertFalse(card_log.append_event(self.survey.path, self.event()))
        empty = self.base / "NO_2030_LFS"
        empty.mkdir()
        self.assertFalse(card_log.append_event(empty, self.event()))
        self.assertFalse((empty / "Work").exists())


class MergeAndCommandTest(CardLogCase):
    def test_merge_joins_by_event_id_and_sorts_by_time(self) -> None:
        self.survey.accepted("empstat", "b1-empstat", proposal())
        rebuilt = list(self.survey.export().events)
        late = card_log.make_event(survey_id=SURVEY, run_id="r1", agent="JOB",
                                   variable="empstat", event="approved",
                                   actor="person", attempt_id="b1-empstat",
                                   at="2026-10-15T11:00:00Z",
                                   payload={"reason": "Invented reason."})
        early = card_log.make_event(survey_id=SURVEY, run_id="r1", agent="JOB",
                                    variable="empstat", event="person_message",
                                    actor="person", attempt_id="b1-empstat",
                                    at="2026-10-15T08:00:00Z",
                                    payload={"mode": "question", "text": "Why?"})
        same = {**rebuilt[0], "payload": {**rebuilt[0]["payload"], "live": True}}
        merged = card_log.merge(rebuilt, [late, same, early])
        self.assertEqual([event["event_id"] for event in merged],
                         [early["event_id"], rebuilt[0]["event_id"],
                          late["event_id"]])
        self.assertTrue(merged[1]["payload"]["live"])

    def test_export_merges_the_live_log_on_request(self) -> None:
        self.survey.accepted("empstat", "b1-empstat", proposal())
        live = card_log.make_event(survey_id=SURVEY, run_id="r1", agent="JOB",
                                   variable="empstat", event="approved",
                                   actor="person", attempt_id="b1-empstat")
        self.assertTrue(card_log.append_event(self.survey.path, live))
        with (self.survey.root / card_log.LOG_NAME).open("a", encoding="utf-8") \
                as handle:
            handle.write("{ broken\n")
        plain = self.survey.export()
        self.assertEqual(len(plain.events), 1)
        merged = self.survey.export(merge_live=True)
        self.assertEqual([event["event"] for event in merged.events],
                         ["proposal_accepted", "approved"])
        self.assertIn("flag: card-log.jsonl has 1 line(s) that are not card "
                      "events; those lines are skipped.", merged.flags)

    def test_the_command_writes_the_history(self) -> None:
        self.survey.accepted("empstat", "b1-empstat", proposal())
        out = self.base / "history" / "events.jsonl"
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = card_log.main([str(self.survey.path), "--out", str(out)])
        self.assertEqual(code, 0)
        self.assertEqual(stdout.getvalue(),
                         f"Wrote 1 card event to {out}.\n")
        self.assertEqual(len(out.read_text(encoding="utf-8").splitlines()), 1)
        default = self.survey.root / card_log.HISTORY_NAME
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(card_log.main([str(self.survey.path)]), 0)
        self.assertTrue(default.is_file())

    def test_the_command_refuses_the_live_log_and_a_missing_survey(self) -> None:
        live = self.survey.root / card_log.LOG_NAME
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            self.assertEqual(card_log.main([str(self.survey.path), "--out",
                                            str(live)]), 1)
            self.assertEqual(card_log.main([str(self.base / "missing")]), 2)
        self.assertFalse(live.exists())
        self.assertIn("cannot be the live card log", stderr.getvalue())
        bare = self.base / "BARE_2030_LFS"
        bare.mkdir()
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(card_log.main([str(bare)]), 1)

    def test_the_rebuild_sends_no_request(self) -> None:
        self.survey.accepted("empstat", "b1-empstat", proposal())
        import socket  # noqa: PLC0415
        with mock.patch.object(socket, "socket", side_effect=AssertionError(
                "no network")), \
                mock.patch("subprocess.Popen", side_effect=AssertionError(
                    "no process")):
            self.assertEqual(len(self.survey.export().events), 1)


if __name__ == "__main__":
    unittest.main()
