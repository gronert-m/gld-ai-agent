#!/usr/bin/env python3
"""The chat side of the interpretation step, offline.

No test makes a billable call: every test injects a fake adapter that
counts its calls, and a fake interpretation module that returns a
canned answer. The fixtures are two small .dta files written with
pyreadstat; no real survey is touched.

What is proven here:

  * record_interpretation_results writes measured proposals into
    merge_investigations.json tagged source="interpretation", closes a
    rejected one as dead_end, and leaves a confirmed one "not yet run".
  * The per-pair bound counts only person-recorded entries, in both
    directions: interpretation entries never drain the human budget,
    and the human budget still refuses a fourth person hypothesis.
  * interpret_datasets runs only after a typed yes, spends nothing on
    a decline or an EOF, and records one "interpretation" run-log
    entry when it runs.
  * The runlog "interpretation" kind renders as a sentence.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import runlog
import survey_tools as st


def write_dta(path: Path, columns: dict) -> None:
    """One small real .dta, built with pandas and pyreadstat."""
    import pandas as pd
    import pyreadstat

    pyreadstat.write_dta(pd.DataFrame(columns), str(path))


def make_survey(tmp: Path) -> Path:
    """An IND-shaped pair: per-file suffixed key names, no shared stem."""
    survey = tmp / "SCN_2024_LFS_V01_M"
    stata = survey / "Data" / "Stata"
    stata.mkdir(parents=True)
    (survey / "Doc").mkdir()
    write_dta(stata / "person.dta",
              {"fsu_p": [1, 1, 2], "seg_p": [1, 2, 1],
               "hhno_p": [1, 1, 2], "age": [34, 7, 51]})
    write_dta(stata / "household.dta",
              {"fsu_h": [1, 1, 2], "seg_h": [1, 2, 1],
               "hhno_h": [1, 1, 2], "hhsize": [4, 2, 3]})
    return survey


def merge_hypothesis(**over) -> dict:
    """One hypothesis in the interface-contract shape."""
    hypothesis = {
        "kind": "merge", "left": "person.dta", "right": "household.dta",
        "left_key": ["fsu_p", "seg_p", "hhno_p"],
        "right_key": ["fsu_h", "seg_h", "hhno_h"],
        "expected": "m:1", "certainty": "unsure",
        "evidence": "the design note names fsu, segment and household "
                    "number as the household identifier",
        "source": "interpretation",
    }
    hypothesis.update(over)
    return hypothesis


class CountingAdapter:
    """The one spend meter every test reads. classify never answers a
    real question; it only counts."""

    def __init__(self):
        self.calls = 0

    def classify(self, packet):
        self.calls += 1
        return SimpleNamespace(obj={}, valid=True)


class FakeInterpretModule:
    """The interpretation module the contract promises, as a fake."""

    def __init__(self, outcome):
        self.outcome = outcome
        self.seen = []

    def run_interpretation(self, stata_dir, metadata_dir, adapter,
                           doc_root):
        self.seen.append({"stata_dir": Path(stata_dir),
                          "metadata_dir": Path(metadata_dir),
                          "doc_root": Path(doc_root)})
        for _ in range(int(self.outcome.get("calls_made") or 0)):
            adapter.classify(None)
        return self.outcome


def confirming_report(a: str = "household.dta",
                      b: str = "person.dta") -> dict:
    """A contract-shaped report whose one edge came from the
    interpretation."""
    return {
        "links": [{"a": a, "b": b, "found_by": "interpretation"}],
        "hypotheses": {"proposed": 1, "measured": 1, "confirmed": 1,
                       "rejected": 0, "lines": []},
    }


REJECTION_LINE = ("the interpretation proposed person + household on "
                  "fsu/seg/hhno; measured overlap 0.02; not used")


def rejecting_report() -> dict:
    return {
        "links": [],
        "hypotheses": {"proposed": 1, "measured": 1, "confirmed": 0,
                       "rejected": 1, "lines": [REJECTION_LINE]},
    }


class RecordCase(unittest.TestCase):
    """record_interpretation_results, the module-level face."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        survey = tmp / "SCN_2024_LFS_V01_M"
        self.meta = survey / "Work" / "prep" / "metadata"
        self.meta.mkdir(parents=True)

    def record(self):
        path = self.meta / st.MERGE_INVESTIGATIONS_FILENAME
        return json.loads(path.read_text(encoding="utf-8"))

    def test_a_rejected_proposal_closes_dead_end_with_the_measurement(self):
        reply = st.record_interpretation_results(self.meta, [
            merge_hypothesis(outcome="rejected",
                             measurement=REJECTION_LINE)])
        self.assertIn("1 rejected", reply)
        entry = self.record()["investigations"][0]["hypotheses"][0]
        self.assertEqual("dead_end", entry["outcome"])
        self.assertEqual("interpretation", entry["source"])
        self.assertEqual(REJECTION_LINE, entry["measurement"])
        self.assertTrue(entry["outcome_utc"])

    def test_a_confirmed_proposal_stays_not_yet_run(self):
        reply = st.record_interpretation_results(self.meta, [
            merge_hypothesis(outcome="confirmed",
                             measurement="overlap 1.00, measured m:1")])
        self.assertIn("1 confirmed", reply)
        entry = self.record()["investigations"][0]["hypotheses"][0]
        self.assertEqual("not yet run", entry["outcome"])
        self.assertEqual("interpretation", entry["source"])
        self.assertIn("overlap 1.00", entry["measurement"])

    def test_the_md_renders_the_source_and_the_survey_id(self):
        st.record_interpretation_results(self.meta, [
            merge_hypothesis(outcome="confirmed",
                             measurement="overlap 1.00")])
        md = (self.meta / st.MERGE_INVESTIGATIONS_MD).read_text(
            encoding="utf-8")
        self.assertIn("SCN_2024_LFS", md)
        self.assertIn("the interpretation step", md)
        self.assertIn("does not count against the per-pair bound", md)

    def test_empty_results_change_nothing(self):
        reply = st.record_interpretation_results(self.meta, [])
        self.assertIn("unchanged", reply)
        self.assertFalse(
            (self.meta / st.MERGE_INVESTIGATIONS_FILENAME).exists())

    def test_an_unmeasured_item_is_not_recorded(self):
        reply = st.record_interpretation_results(self.meta, [
            merge_hypothesis(),
            merge_hypothesis(outcome="rejected", measurement="no overlap"),
        ])
        self.assertIn("1 item(s) carried no measured outcome", reply)
        hypotheses = self.record()["investigations"][0]["hypotheses"]
        self.assertEqual(1, len(hypotheses))


class BoundCase(unittest.TestCase):
    """The per-pair bound counts person entries only, both directions."""

    PAIR = "person.dta + household.dta"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        self.survey = make_survey(tmp)
        self.meta = tmp / "metadata"
        self.meta.mkdir()
        self.tools = st.SurveyTools(self.survey, metadata_dir=self.meta)

    def record_person(self, n: int):
        return self.tools.record_hypothesis(
            self.PAIR, f"merge m:1 on key{n}",
            f"the label of key{n} says household id")

    def test_interpretation_entries_never_drain_the_human_budget(self):
        for n in range(3):
            st.record_interpretation_results(self.meta, [
                merge_hypothesis(outcome="rejected",
                                 measurement=f"overlap 0.0{n}; not used")])
        reply = self.record_person(1)
        self.assertIn("recorded hypothesis 4", reply)
        self.assertIn("person hypothesis 1 of 3", reply)

    def test_the_person_bound_still_refuses_the_fourth(self):
        st.record_interpretation_results(self.meta, [
            merge_hypothesis(outcome="rejected",
                             measurement="overlap 0.02; not used")])
        for n in (1, 2, 3):
            self.assertIn("recorded", self.record_person(n))
        reply = self.record_person(4)
        self.assertIn("refusing", reply)
        self.assertIn("3 person-recorded", reply)

    def test_record_outcome_closes_a_confirmed_interpretation_entry(self):
        st.record_interpretation_results(self.meta, [
            merge_hypothesis(outcome="confirmed",
                             measurement="overlap 1.00")])
        reply = self.tools.record_outcome(
            self.PAIR, 1, "verified",
            "3 matched, 0 master-only, 0 using-only; the shared fsu "
            "agrees on every matched row")
        self.assertIn("verified", reply)
        blob = json.loads(
            (self.meta / st.MERGE_INVESTIGATIONS_FILENAME).read_text())
        entry = blob["investigations"][0]["hypotheses"][0]
        self.assertEqual("verified", entry["outcome"])
        self.assertEqual("interpretation", entry["source"])


class VerbCase(unittest.TestCase):
    """interpret_datasets: the typed yes, the spend meter, the record."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        self.survey = make_survey(tmp)
        self.meta = tmp / "metadata"
        self.meta.mkdir()
        self.tools = st.SurveyTools(self.survey, metadata_dir=self.meta)
        self.adapter = CountingAdapter()

    def data_entries(self):
        return list(runlog.read_entries(self.meta / "data_log.jsonl"))

    def run_verb(self, outcome, confirm=lambda _prompt: "yes",
                 analyze=None):
        self.module = FakeInterpretModule(outcome)
        return self.tools.interpret_datasets(
            confirm=confirm, module=self.module, adapter=self.adapter,
            analyze=analyze)

    def ready_outcome(self, **over):
        outcome = {"status": "proposals_ready",
                   "hypotheses": [merge_hypothesis()],
                   "calls_made": 1, "roles": []}
        outcome.update(over)
        return outcome

    def test_a_decline_spends_nothing_and_logs_the_decision(self):
        reply = self.run_verb(self.ready_outcome(),
                              confirm=lambda _prompt: "no")
        self.assertIn("did not confirm", reply)
        self.assertEqual(0, self.adapter.calls)
        self.assertEqual([], self.module.seen)
        entry = self.data_entries()[-1]
        self.assertEqual("consent", entry["kind"])
        self.assertEqual("declined", entry["outcome"])
        self.assertEqual(st.INTERPRET_SPEND_QUESTION, entry["question"])

    def test_eof_is_a_no(self):
        def no_keyboard(_prompt):
            raise EOFError
        reply = self.run_verb(self.ready_outcome(), confirm=no_keyboard)
        self.assertIn("did not confirm", reply)
        self.assertEqual(0, self.adapter.calls)

    def test_anything_but_the_word_yes_is_a_no(self):
        reply = self.run_verb(self.ready_outcome(),
                              confirm=lambda _prompt: "ok")
        self.assertIn("did not confirm", reply)
        self.assertEqual(0, self.adapter.calls)

    def test_a_yes_runs_measures_and_records_the_confirmed_key(self):
        reply = self.run_verb(
            self.ready_outcome(),
            analyze=lambda _stata, _hyps: confirming_report())
        self.assertIn("confirmed 1 and rejected 0", reply)
        self.assertEqual(1, self.adapter.calls)
        blob = json.loads(
            (self.meta / st.MERGE_INVESTIGATIONS_FILENAME).read_text())
        entry = blob["investigations"][0]["hypotheses"][0]
        self.assertEqual("not yet run", entry["outcome"])
        self.assertEqual("interpretation", entry["source"])
        # SurveyTools resolves its root, so compare resolved paths.
        seen = self.module.seen[0]
        self.assertEqual(self.survey.resolve() / "Data" / "Stata",
                         seen["stata_dir"])
        self.assertEqual(self.survey.resolve(), seen["doc_root"])

    def test_a_rejected_proposal_records_the_honest_line(self):
        reply = self.run_verb(
            self.ready_outcome(),
            analyze=lambda _stata, _hyps: rejecting_report())
        self.assertIn("confirmed 0 and rejected 1", reply)
        blob = json.loads(
            (self.meta / st.MERGE_INVESTIGATIONS_FILENAME).read_text())
        entry = blob["investigations"][0]["hypotheses"][0]
        self.assertEqual("dead_end", entry["outcome"])
        self.assertEqual(REJECTION_LINE, entry["measurement"])

    def test_container_chat_uses_the_same_nested_data_as_prep(self):
        import run_harmonization_prep as prep

        container = self.survey.parent / "SCN_2024_LFS"
        container.mkdir()
        nested = container / self.survey.name
        self.survey.rename(nested)
        metadata = container / "Work" / "harmonization-readiness" / "metadata"
        metadata.mkdir(parents=True)
        self.meta = metadata
        self.tools = st.SurveyTools(container, metadata)
        measured = []

        def analyze(stata_dir, hypotheses):
            measured.append(stata_dir)
            return confirming_report()

        reply = self.run_verb(self.ready_outcome(), analyze=analyze)
        selected = prep._find_stata_dir(container.resolve())
        self.assertEqual(nested.resolve() / "Data" / "Stata", selected)
        self.assertEqual(selected, self.module.seen[0]["stata_dir"])
        self.assertEqual([selected], measured)
        self.assertEqual(container.resolve(), self.module.seen[0]["doc_root"])
        self.assertIn("confirmed 1 and rejected 0", reply)

    def test_nested_data_decline_still_makes_no_model_call(self):
        container = self.survey.parent
        self.tools = st.SurveyTools(container, self.meta)
        reply = self.run_verb(self.ready_outcome(), confirm=lambda _: "no")
        self.assertIn("did not confirm", reply)
        self.assertEqual(0, self.adapter.calls)
        self.assertEqual([], self.module.seen)

    def test_the_run_log_carries_one_interpretation_entry(self):
        self.run_verb(self.ready_outcome(cache_hits=1),
                      analyze=lambda _stata, _hyps: confirming_report())
        entries = [e for e in self.data_entries()
                   if e["kind"] == "interpretation"]
        self.assertEqual(1, len(entries))
        entry = entries[0]
        self.assertEqual(2, entry["datasets"])
        self.assertEqual(1, entry["proposals"])
        self.assertEqual(0, entry["sure"])
        self.assertEqual(1, entry["unsure"])
        self.assertEqual(1, entry["cache_hits"])
        self.assertEqual(1, entry["calls_made"])
        self.assertEqual("chat", entry["actor"])

    def test_no_readable_documents_is_an_honest_skip(self):
        reply = self.run_verb({"status": "no_readable_documents",
                               "hypotheses": [], "calls_made": 0,
                               "roles": []})
        self.assertIn("zero model calls", reply)
        self.assertEqual(0, self.adapter.calls)
        self.assertFalse(
            (self.meta / st.MERGE_INVESTIGATIONS_FILENAME).exists())

    def test_an_invalid_answer_applies_nothing(self):
        reply = self.run_verb({"status": "model_output_invalid",
                               "hypotheses": [], "calls_made": 1,
                               "roles": []})
        self.assertIn("refused whole", reply)
        self.assertFalse(
            (self.meta / st.MERGE_INVESTIGATIONS_FILENAME).exists())

    def test_one_dataset_is_refused_before_the_question(self):
        (self.survey / "Data" / "Stata" / "household.dta").unlink()

        def must_not_ask(_prompt):
            self.fail("the question must not be asked")
        reply = self.tools.interpret_datasets(confirm=must_not_ask,
                                              module=FakeInterpretModule({}),
                                              adapter=self.adapter)
        self.assertIn("needs two", reply)
        self.assertEqual(0, self.adapter.calls)

    def test_a_missing_module_is_an_honest_sentence(self):
        def must_not_ask(_prompt):
            self.fail("the question must not be asked")
        with mock.patch.object(st, "_load_interpret_datasets",
                               return_value=None):
            reply = self.tools.interpret_datasets(confirm=must_not_ask,
                                                  adapter=self.adapter)
        self.assertIn("could not be loaded", reply)
        self.assertEqual(0, self.adapter.calls)


class RegistrationCase(unittest.TestCase):
    """The verb and its sidecars are registered where the chat looks."""

    def test_the_tool_schema_is_registered(self):
        schemas = {tool["name"]: tool for tool in st.tool_schemas()}
        self.assertIn("interpret_datasets", schemas)
        description = schemas["interpret_datasets"]["description"]
        self.assertIn("type yes", description)
        self.assertIn("one packet call", description)

    def test_the_sidecars_are_readable_reports(self):
        import readiness_chat as rc

        self.assertIn("dataset_interpretation.json", rc.DATA_REPORTS)
        self.assertIn("dataset_interpretation.md", rc.DATA_REPORTS)

    def test_the_chat_dispatch_reaches_the_verb(self):
        import readiness_chat as rc

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        survey = make_survey(Path(tmp.name))
        meta = Path(tmp.name) / "metadata"
        meta.mkdir()
        with mock.patch.object(st.SurveyTools, "interpret_datasets",
                               return_value="the verb answered"):
            _tools, dispatch = rc.build_tools(meta, None,
                                              survey_root=survey)
            self.assertEqual("the verb answered",
                             dispatch("interpret_datasets", {}))


class SentenceCase(unittest.TestCase):
    """The runlog "interpretation" kind renders as a sentence."""

    def test_an_interpretation_entry_reads_as_one_sentence(self):
        text = runlog.sentence({"kind": "interpretation", "datasets": 4,
                                "proposals": 3, "sure": 1, "unsure": 2,
                                "cache_hits": 2, "calls_made": 1})
        self.assertIn("Interpretation over 4 dataset(s)", text)
        self.assertIn("3 proposal(s)", text)
        self.assertIn("1 sure, 2 unsure", text)
        self.assertIn("2 answer(s) came from the cache", text)
        self.assertIn("1 model call(s) made", text)

    def test_no_cache_hits_means_no_cache_mention(self):
        text = runlog.sentence({"kind": "interpretation", "datasets": 2,
                                "proposals": 0, "sure": 0, "unsure": 0,
                                "cache_hits": 0, "calls_made": 1,
                                "status": "nothing_proposed"})
        self.assertNotIn("cache", text)
        self.assertIn("Status nothing_proposed", text)


if __name__ == "__main__":
    unittest.main()
