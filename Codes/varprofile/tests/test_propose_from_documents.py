"""Tests for the document label-proposal step. No model, no network.

The live backend is doc-review's adapter stack; here it is exercised two
ways. Most tests inject a duck-typed fake adapter into ``propose``/``run``.
One integration test drives the REAL ModelAdapter with a scripted fake
client, which proves the prompt renders, the packet builds, and the
validator wires in, all without touching the SDK.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import completeness
import propose_from_documents as pfd


class FakeOutcome:
    def __init__(self, obj, valid=True, errors=()):
        self.obj = obj
        self.valid = valid
        self.errors = tuple(errors)


class FakeAdapter:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.packets = []

    def classify(self, packet):
        self.packets.append(packet)
        return self.outcomes.pop(0)

    def attribution(self):
        return {"provider": "fake"}


def forget_cached_answers(out: Path) -> None:
    """Drop the answers an earlier run in this folder paid for.

    A test that wants the adapter to be REACHED has to clear the cache
    first. With identical variables, documents, model and prompt, a repeat
    run answers from disk and never calls the adapter at all, which is the
    whole point of the cache. Without this, a test that hands the adapter a
    rubbish answer would silently be testing the cached good one instead.
    """
    (Path(out) / pfd.CACHE_NAME).unlink(missing_ok=True)


def build_survey(tmp: Path) -> Path:
    """One unlabelled hh.dta, one partially labelled var, one codebook."""
    import pandas as pd
    import pyreadstat

    survey = tmp / "GEO_2024_LFS_V01_M"
    (survey / "Data" / "Stata").mkdir(parents=True)
    (survey / "Doc").mkdir()
    frame = pd.DataFrame({"sex": [1, 2, 1, 9], "region": [1, 1, 2, 2]})
    pyreadstat.write_dta(
        frame, str(survey / "Data" / "Stata" / "hh.dta"),
        variable_value_labels={"sex": {1: "Male"}})
    (survey / "Doc" / "codebook.txt").write_text(
        "sex: Sex of respondent. 1 Male, 2 Female, 9 Refused.\n"
        "region: Region of residence. 1 Urban, 2 Rural.\n")
    return survey


class TestProposalFlow(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.survey = build_survey(self.tmp)
        self.summary = completeness.check(
            self.survey, self.survey / "Data" / "Stata" / "hh.dta")
        self.json_path = self.tmp / "variable_completeness.json"
        self.json_path.write_text(json.dumps(self.summary, default=str))

    def test_the_fixture_has_open_gaps(self):
        names = {r["variable"] for r in pfd.unresolved_records(self.summary)}
        self.assertEqual(names, {"sex", "region"})

    def test_sure_reaches_the_dofile_and_unsure_only_the_report(self):
        adapter = FakeAdapter([FakeOutcome({"proposals": [
            {"variable": "sex",
             "proposed_variable_label": "Sex of respondent",
             "proposed_value_labels": [{"code": "2", "label": "Female"},
                                       {"code": "9", "label": "Refused"}],
             "certainty": "sure",
             "evidence": "codebook.txt: sex: 1 Male, 2 Female, 9 Refused"},
            {"variable": "region",
             "proposed_variable_label": "Region of residence",
             "certainty": "unsure",
             "evidence": "codebook.txt names region but not its codes"},
            {"variable": "ghost",
             "proposed_variable_label": "Not asked about",
             "certainty": "sure", "evidence": "codebook.txt"},
        ]})])
        out = self.tmp / "reports"
        result = pfd.run(self.survey, self.json_path, out, adapter)
        self.assertEqual(result["status"], "proposals_written")

        text = (out / "apply_labels_FROM_DOCS_PROPOSED.do").read_text()
        self.assertIn("INFERRED FROM SURVEY DOCUMENTS", text)
        self.assertIn("NOTHING HAS BEEN RUN", text)
        self.assertIn('label variable sex "Sex of respondent"', text)
        # the dataset's own label for 1 survives; the model only adds
        self.assertIn('1 "Male"', text)
        self.assertIn('9 "Refused"', text)
        self.assertNotIn("region", text)
        self.assertNotIn("ghost", text)
        self.assertNotIn("\nsave ", text)

        report = (out / "document_label_proposals.md").read_text()
        self.assertIn("region", report)
        self.assertIn("Unsure", report)
        self.assertIn("ghost", report)   # dropped, and the report says so

    def test_a_model_relabel_of_a_known_value_never_wins(self):
        adapter = FakeAdapter([FakeOutcome({"proposals": [
            {"variable": "sex",
             "proposed_value_labels": [{"code": "1", "label": "HOMBRE"},
                                       {"code": "9", "label": "Refused"}],
             "certainty": "sure", "evidence": "codebook.txt"},
        ]})])
        out = self.tmp / "reports"
        pfd.run(self.survey, self.json_path, out, adapter)
        text = (out / "apply_labels_FROM_DOCS_PROPOSED.do").read_text()
        self.assertIn('1 "Male"', text)
        self.assertNotIn("HOMBRE", text)

    def test_a_repeated_variable_is_answered_once(self):
        # A model can answer the same variable in two chunked calls; the
        # do-file must not carry two blocks for it.
        adapter = FakeAdapter([FakeOutcome({"proposals": [
            {"variable": "sex", "proposed_variable_label": "First answer",
             "certainty": "sure", "evidence": "codebook"},
            {"variable": "sex", "proposed_variable_label": "Second answer",
             "certainty": "sure", "evidence": "codebook"},
        ]})])
        result = pfd.propose(self.survey, self.summary, self.tmp / "r",
                             adapter)
        sure = [e for e in result["proposals_sure"] if e["variable"] == "sex"]
        self.assertEqual(len(sure), 1)
        self.assertEqual(sure[0]["proposed_variable_label"], "First answer")
        self.assertTrue(any("more than once" in d["note"]
                            for d in result["dropped"]))

    def test_two_codes_that_normalise_alike_keep_the_first(self):
        # "1" and "01" are one Stata code. Silently overwriting one label
        # with the other would lose a proposal with no trace.
        adapter = FakeAdapter([FakeOutcome({"proposals": [
            {"variable": "sex", "certainty": "sure", "evidence": "codebook",
             "proposed_value_labels": [{"code": "1", "label": "Male"},
                                       {"code": "01", "label": "Man"}]},
        ]})])
        result = pfd.propose(self.survey, self.summary, self.tmp / "r",
                             adapter)
        entry = [e for e in result["proposals_sure"]
                 if e["variable"] == "sex"][0]
        self.assertEqual(entry["proposed_value_labels"]["1"], "Male")
        self.assertTrue(any("normalise" in note
                            for note in entry.get("notes", [])))

    def test_an_adapter_that_skips_validation_is_still_guarded(self):
        # A fake or a future adapter that does not validate must not slip a
        # schema-violating object past propose().
        adapter = FakeAdapter([FakeOutcome({"proposals": [
            {"variable": "sex", "certainty": "sure", "evidence": "e",
             "proposed_value_labels": [{"code": "not-int", "label": "x"}]},
        ]})])
        result = pfd.propose(self.survey, self.summary, self.tmp / "r",
                             adapter)
        self.assertEqual(result["status"], "model_output_invalid")

    def test_invalid_model_output_stops_without_a_dofile(self):
        adapter = FakeAdapter([FakeOutcome({}, valid=False,
                                           errors=("bad shape",))])
        out = self.tmp / "reports"
        result = pfd.run(self.survey, self.json_path, out, adapter)
        self.assertEqual(result["status"], "model_output_invalid")
        self.assertEqual(result["errors"], ["bad shape"])
        self.assertFalse((out / "apply_labels_FROM_DOCS_PROPOSED.do").exists())

    def test_a_stale_dofile_does_not_survive_a_run_that_wrote_none(self):
        # The pipeline reuses one folder per dataset. Run 1 writes a do-file;
        # run 2 is invalid and run 3 finds only unsure proposals. Neither may
        # leave run 1's do-file behind for a person to mistake for today's.
        out = self.tmp / "reports"
        sure = FakeOutcome({"proposals": [
            {"variable": "sex", "proposed_variable_label": "Sex",
             "certainty": "sure", "evidence": "codebook"}]})
        pfd.run(self.survey, self.json_path, out, FakeAdapter([sure]))
        do_file = out / "apply_labels_FROM_DOCS_PROPOSED.do"
        self.assertTrue(do_file.exists())
        forget_cached_answers(out)
        pfd.run(self.survey, self.json_path, out,
                FakeAdapter([FakeOutcome({}, valid=False, errors=("bad",))]))
        self.assertFalse(do_file.exists())
        forget_cached_answers(out)
        pfd.run(self.survey, self.json_path, out, FakeAdapter([sure]))
        self.assertTrue(do_file.exists())
        forget_cached_answers(out)
        unsure = FakeOutcome({"proposals": [
            {"variable": "sex", "proposed_variable_label": "Sex?",
             "certainty": "unsure", "evidence": "maybe"}]})
        pfd.run(self.survey, self.json_path, out, FakeAdapter([unsure]))
        self.assertFalse(do_file.exists())
        report = (out / "document_label_proposals.md").read_text()
        self.assertIn("no do-file written", report)

    def test_a_sav_source_is_never_the_save_target(self):
        result = {"dataset": "d.sav", "proposed_at_utc": "now",
                  "proposals_sure": [{"variable": "sex",
                                      "proposed_variable_label": "Sex",
                                      "proposed_value_labels": {},
                                      "evidence": "codebook"}]}
        summary = {"variables": [{"variable": "sex", "status": "no_variable_label",
                                  "needs_variable_label": True,
                                  "needs_value_labels": False,
                                  "value_labels": {}, "proposed_value_labels": {}}]}
        path = pfd.write_proposals_dofile(result, summary, self.tmp / "d.sav",
                                          self.tmp / "o")
        text = path.read_text()
        self.assertIn("import spss using", text)
        self.assertIn('save "' + str(self.tmp / "d.dta") + '", replace', text)
        self.assertNotIn('save "' + str(self.tmp / "d.sav"), text)

    def test_a_label_that_empties_out_is_left_out_and_said_so(self):
        # A label made only of characters the writer strips would become "",
        # and Stata would happily define a blank label for that code.
        result = {"dataset": "d.dta", "proposed_at_utc": "now",
                  "proposals_sure": [{"variable": "sex",
                                      "proposed_variable_label": "`",
                                      "proposed_value_labels": {"9": "$", "2": "Female"},
                                      "evidence": "codebook"}]}
        summary = {"variables": [{"variable": "sex", "status": "no_value_labels",
                                  "needs_variable_label": True,
                                  "needs_value_labels": True,
                                  "value_labels": {}, "proposed_value_labels": {}}]}
        path = pfd.write_proposals_dofile(result, summary, self.tmp / "d.dta",
                                          self.tmp / "o")
        text = path.read_text()
        self.assertNotIn('""', text)
        self.assertNotIn("label variable sex", text)
        self.assertIn("became empty", text)
        self.assertIn('2 "Female"', text)
        self.assertNotIn("9 ", text.split("label define", 1)[1].split("\n", 1)[0])

    def test_nothing_to_propose_writes_nothing(self):
        for record in self.summary["variables"]:
            record["status"] = "complete"
        self.json_path.write_text(json.dumps(self.summary, default=str))
        out = self.tmp / "reports"
        result = pfd.run(self.survey, self.json_path, out,
                         FakeAdapter([]))
        self.assertEqual(result["status"], "nothing_to_propose")
        self.assertFalse(out.exists())

    def test_nothing_to_propose_removes_an_earlier_runs_outputs(self):
        # Once a person applies the labels, the dataset resolves and the
        # earlier proposals would read as today's. They go; the folder stays.
        out = self.tmp / "reports"
        out.mkdir()
        for name in pfd.OUTPUT_NAMES:
            (out / name).write_text("* YESTERDAY")
        (out / "variable_completeness.md").write_text("keep me")
        for record in self.summary["variables"]:
            record["status"] = "complete"
        self.json_path.write_text(json.dumps(self.summary, default=str))
        result = pfd.run(self.survey, self.json_path, out, FakeAdapter([]))
        self.assertEqual(result["status"], "nothing_to_propose")
        for name in pfd.OUTPUT_NAMES:
            self.assertFalse((out / name).exists(), name)
        self.assertTrue((out / "variable_completeness.md").exists())

    def test_a_failing_adapter_is_a_recorded_status_and_cleans_up(self):
        # A transport failure or an exhausted call budget surfaces inside
        # classify(). The report must record it and no stale do-file may stay.
        class Exploding:
            def classify(self, packet):
                raise RuntimeError("budget exhausted after 3 calls")

            def attribution(self):
                return {}

        out = self.tmp / "reports"
        out.mkdir()
        (out / "apply_labels_FROM_DOCS_PROPOSED.do").write_text("* YESTERDAY")
        result = pfd.run(self.survey, self.json_path, out, Exploding())
        self.assertEqual(result["status"], "model_call_failed")
        self.assertIn("budget exhausted", result["errors"][0])
        self.assertIsNone(result["do_file"])
        self.assertFalse((out / "apply_labels_FROM_DOCS_PROPOSED.do").exists())
        self.assertIn("model_call_failed",
                      (out / "document_label_proposals.md").read_text())

    def test_no_define_when_only_the_datasets_own_labels_survive(self):
        result = {"dataset": "d.dta", "proposed_at_utc": "now",
                  "proposals_sure": [{"variable": "v2",
                                      "proposed_variable_label": None,
                                      "proposed_value_labels": {"2": "$$"},
                                      "evidence": "codebook"}]}
        summary = {"variables": [{"variable": "v2", "status": "partial_value_labels",
                                  "needs_variable_label": False,
                                  "needs_value_labels": True,
                                  "value_labels": {"1": "one"},
                                  "proposed_value_labels": {}}]}
        path = pfd.write_proposals_dofile(result, summary, self.tmp / "d.dta",
                                          self.tmp / "o")
        text = path.read_text()
        self.assertNotIn("label define", text)
        self.assertNotIn("label values", text)
        self.assertIn("nothing to define", text)

    def test_no_readable_documents_is_a_status_not_a_crash(self):
        (self.survey / "Doc" / "codebook.txt").unlink()
        summary = completeness.check(
            self.survey, self.survey / "Data" / "Stata" / "hh.dta")
        result = pfd.propose(self.survey, summary, self.tmp / "r",
                             FakeAdapter([]))
        self.assertEqual(result["status"], "no_readable_documents")


class TestHostileModelOutput(unittest.TestCase):
    """The proposals come from a model reading untrusted documents."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.survey = build_survey(self.tmp)
        summary = completeness.check(
            self.survey, self.survey / "Data" / "Stata" / "hh.dta")
        self.json_path = self.tmp / "vc.json"
        self.json_path.write_text(json.dumps(summary, default=str))

    def test_comment_tokens_in_evidence_cannot_break_the_dofile(self):
        adapter = FakeAdapter([FakeOutcome({"proposals": [
            {"variable": "sex", "proposed_variable_label": "Sex",
             "proposed_value_labels": [{"code": "9", "label": "Refused"}],
             "certainty": "sure",
             "evidence": "codebook says /* and ends with ///"},
        ]})])
        out = self.tmp / "reports"
        pfd.run(self.survey, self.json_path, out, adapter)
        text = (out / "apply_labels_FROM_DOCS_PROPOSED.do").read_text()
        # The dangerous tokens are broken so Stata cannot act on them.
        self.assertNotIn("/*", text)
        self.assertNotIn("*/", text)
        self.assertNotIn("///", text)
        # The label statements are still present and intact.
        self.assertIn('label variable sex "Sex"', text)
        self.assertIn('9 "Refused"', text)

    def test_comment_safe_run_survives_real_stata(self):
        stata = Path("/Applications/Stata/StataMP.app/Contents/MacOS/stata-mp")
        if not stata.exists():
            self.skipTest("no local Stata")
        import subprocess

        import pandas as pd
        import pyreadstat
        frame = pd.DataFrame({"sex": [1, 2, 9], "keep": [1, 1, 1]})
        ds = self.tmp / "d.dta"
        pyreadstat.write_dta(frame, str(ds))
        result = {
            "dataset": "d.dta", "proposed_at_utc": "now",
            "proposals_sure": [{
                "variable": "sex", "proposed_variable_label": "Sex",
                "proposed_value_labels": {"9": "Refused"},
                "evidence": "hostile /* text that ends in ///"}]}
        summary = {"variables": [{
            "variable": "sex", "status": "no_value_labels",
            "needs_variable_label": True, "needs_value_labels": True,
            "value_labels": {}, "proposed_value_labels": {}}]}
        pfd.write_proposals_dofile(result, summary, ds, self.tmp / "o")
        run_do = self.tmp / "run.do"
        run_do.write_text(
            (self.tmp / "o" / "apply_labels_FROM_DOCS_PROPOSED.do").read_text()
            + '\nfile open h using "'
            + str(self.tmp / "proof.txt") + '", write replace\n'
            'local vl : variable label sex\n'
            'file write h "`vl\'"\nfile close h\n')
        try:
            subprocess.run([str(stata), "-b", "do", str(run_do)],
                           cwd=self.tmp, capture_output=True, timeout=120)
        except subprocess.TimeoutExpired:
            self.skipTest("Stata did not finish in batch mode within 120s")
        proof = self.tmp / "proof.txt"
        if not proof.exists():
            log = self.tmp / "run.log"
            text = log.read_text(errors="replace") if log.exists() else ""
            if not text or "license" in text.lower() or "initializ" in text.lower():
                self.skipTest("Stata could not start in batch mode: "
                              + (text[-300:] or "no log written"))
            self.fail("the do-file did not run cleanly:\n" + text[-1500:])
        # The label statement ran despite the hostile evidence text.
        self.assertIn("Sex", proof.read_text())


class TestValidator(unittest.TestCase):
    def test_the_schema_stays_closed_for_structured_outputs(self):
        # The Anthropic backend enforces the schema itself, and its decoder
        # takes additionalProperties only as false. A map-typed field (any
        # key -> a string) is rejected with a 400, which no retry recovers,
        # so value labels travel as a list of {code, label} pairs instead.
        def offenders(node, path="/"):
            found = []
            if isinstance(node, dict):
                if isinstance(node.get("additionalProperties"), dict):
                    found.append(path)
                for key, value in node.items():
                    found += offenders(value, path + key + "/")
            elif isinstance(node, list):
                for index, value in enumerate(node):
                    found += offenders(value, f"{path}{index}/")
            return found

        self.assertEqual(offenders(pfd.PROPOSAL_SCHEMA), [])
        pairs = (pfd.PROPOSAL_SCHEMA["properties"]["proposals"]["items"]
                 ["properties"]["proposed_value_labels"])
        self.assertEqual(pairs["type"], "array")

    def test_a_good_object_passes(self):
        pfd.validate_proposals({"proposals": [
            {"variable": "sex", "proposed_variable_label": "Sex",
             "proposed_value_labels": [{"code": "1", "label": "Male"}],
             "certainty": "sure", "evidence": "codebook"}]})

    def test_bad_objects_raise(self):
        bad = [
            {"proposals": [{"variable": "x", "certainty": "maybe",
                            "proposed_variable_label": "L",
                            "evidence": "e"}]},
            # a non-integer value code
            {"proposals": [{"variable": "x", "certainty": "sure",
                            "evidence": "e", "proposed_value_labels": [
                                {"code": "a", "label": "NA"}]}]},
            # spellings int() would take but Stata would not mean the same by
            *[{"proposals": [{"variable": "x", "certainty": "sure",
                              "evidence": "e", "proposed_value_labels": [
                                  {"code": code, "label": "NA"}]}]}
              for code in (3.7, True, "1_0", "1e3", "\uff11\uff12", "2.0")],
            # a code past Stata's long range
            {"proposals": [{"variable": "x", "certainty": "sure",
                            "evidence": "e", "proposed_value_labels": [
                                {"code": "9999999999999", "label": "big"}]}]},
            # neither a label nor value labels
            {"proposals": [{"variable": "x", "certainty": "sure",
                            "evidence": "e"}]},
            # a sure proposal with no evidence
            {"proposals": [{"variable": "x", "certainty": "sure",
                            "proposed_variable_label": "L", "evidence": ""}]},
            # an unknown key
            {"proposals": [{"variable": "x", "certainty": "sure",
                            "proposed_variable_label": "L", "evidence": "e",
                            "extra": True}]},
            {"wrong": []},
        ]
        for obj in bad:
            with self.assertRaises(ValueError):
                pfd.validate_proposals(obj)


class TestDocumentGathering(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_unreadable_and_missing_documents_are_noted(self):
        (self.tmp / "codebook.txt").write_text("sex: 1 Male")
        (self.tmp / "legacy.doc").write_bytes(b"\xd0\xcf")
        used, skipped = pfd.gather_documents(self.tmp, [
            {"file": "codebook.txt", "score": 5},
            {"file": "legacy.doc", "score": 4},
            {"file": "gone.pdf", "score": 3},
        ])
        self.assertEqual([d["file"] for d in used], ["codebook.txt"])
        notes = {d["file"]: d["note"] for d in skipped}
        # ASSERTION CHANGED with the .xls extractor land: a .doc's skip
        # note now names its remedy (the conversion to .docx) instead of
        # the generic no-extractor sentence.
        self.assertIn("conversion", notes["legacy.doc"])
        self.assertEqual(notes["gone.pdf"], "missing")

    def test_paths_outside_the_survey_are_refused(self):
        (self.tmp / "survey").mkdir()
        (self.tmp / "outside.txt").write_text("SECRET one level up")
        secret = self.tmp / "abs_secret.txt"
        secret.write_text("SECRET absolute path")
        (self.tmp / "survey" / "codebook.txt").write_text("sex: 1 Male")
        used, skipped = pfd.gather_documents(self.tmp / "survey", [
            {"file": "codebook.txt", "score": 5},
            {"file": "../outside.txt", "score": 5},
            {"file": str(secret), "score": 5},
        ])
        self.assertEqual([d["file"] for d in used], ["codebook.txt"])
        refused = {d["file"] for d in skipped
                   if "outside the survey" in d["note"]}
        self.assertEqual(refused, {"../outside.txt", str(secret)})

    def test_the_character_budget_is_enforced(self):
        big = "x" * (pfd.MAX_CHARS_PER_DOC + 5000)
        for index in range(5):
            (self.tmp / f"codebook_{index}.txt").write_text(big)
        used, skipped = pfd.gather_documents(self.tmp, [
            {"file": f"codebook_{index}.txt", "score": 5}
            for index in range(5)])
        total = sum(doc["chars"] for doc in used)
        self.assertLessEqual(total, pfd.MAX_TOTAL_DOC_CHARS)
        self.assertLessEqual(max(doc["chars"] for doc in used),
                             pfd.MAX_CHARS_PER_DOC)
        self.assertTrue(skipped)


class TestRealAdapterOffline(unittest.TestCase):
    """The real ModelAdapter, a scripted client, zero network."""

    def test_every_backend_carries_the_call_ceiling(self):
        import os
        for provider in ("anthropic", "wb_gateway"):
            with self.subTest(provider=provider):
                adapter = pfd.build_adapter(provider)
                self.assertIsNotNone(adapter.budget)
                self.assertGreater(adapter.budget.limit, 0)

    def test_the_gateway_adapter_builds_offline_with_the_label_sentence(self):
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {"MAIFACTORY_MODEL": "gpt-test-model"}):
            adapter = pfd.build_adapter("wb_gateway")
        packet = pfd.build_packets(
            {"survey": "S", "dataset": "d.dta", "variables": []},
            [{"variable": "sex", "status": "no_value_labels",
              "observed_values": [1], "unlabelled_values": [1],
              "unlabelled_count": 1, "value_labels": {},
              "proposed_value_labels": {}}],
            [{"file": "c.txt", "chars": 5, "note": "", "text": "hello"}])[0]
        request = adapter.build_request(packet)
        self.assertEqual(request["instructions"], pfd.SYSTEM_SENTENCE)
        self.assertEqual(request["model"], "gpt-test-model")
        self.assertNotIn("temperature", request)

    def test_build_adapter_overrides_the_system_sentence(self):
        adapter = pfd.build_adapter("anthropic")
        packet = pfd.build_packets(
            {"survey": "S", "dataset": "d.dta", "variables": []},
            [{"variable": "sex", "status": "no_value_labels",
              "observed_values": [1], "unlabelled_values": [1],
              "unlabelled_count": 1, "value_labels": {},
              "proposed_value_labels": {}}],
            [{"file": "c.txt", "chars": 5, "note": "", "text": "hello"}])[0]
        request = adapter.build_request(packet)
        self.assertEqual(request["system"], pfd.SYSTEM_SENTENCE)
        self.assertNotIn("temperature", request)

    def test_prompt_renders_and_the_contract_validates(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]
                              / "docreview"))
        import classifier_config
        import model_adapter

        class FakeBlock:
            def __init__(self, text):
                self.type = "text"
                self.text = text

        class FakeUsage:
            input_tokens = 100
            output_tokens = 20
            cache_read_input_tokens = 0
            cache_creation_input_tokens = 0

        class FakeResponse:
            def __init__(self, text):
                self.content = [FakeBlock(text)]
                self.stop_reason = "end_turn"
                self.usage = FakeUsage()
                self.stop_details = None

        class _Messages:
            def __init__(self, outer):
                self._outer = outer

            def create(self, **kwargs):
                self._outer.calls.append(kwargs)
                return self._outer.replies.pop(0)

        class FakeClient:
            def __init__(self, replies):
                self.replies = list(replies)
                self.calls = []
                self.messages = _Messages(self)

        # The first reply breaks the contract (a code that is not an
        # integer); the adapter must show the validator's words to the model
        # and only then accept the corrected second reply. A validator that
        # was not wired in would accept the first reply as it is.
        bad = json.dumps({"proposals": [
            {"variable": "sex", "proposed_variable_label": "Sex",
             "proposed_value_labels": [{"code": "nine", "label": "Refused"}],
             "certainty": "sure", "evidence": "codebook"}]})
        reply = json.dumps({"proposals": [
            {"variable": "sex", "proposed_variable_label": "Sex",
             "proposed_value_labels": [{"code": "9", "label": "Refused"}],
             "certainty": "sure", "evidence": "codebook"}]})
        client = FakeClient([FakeResponse(bad), FakeResponse(reply)])
        adapter = model_adapter.ModelAdapter(
            classifier_config.default_config(), pfd.LabelContracts(),
            client=client, sleep=lambda _s: None,
            prompt_text=pfd.PROMPT_TEXT)

        summary = {"survey": "S", "dataset": "d.dta", "variables": []}
        packets = pfd.build_packets(
            summary,
            [{"variable": "sex", "status": "no_value_labels",
              "observed_values": [1, 2, 9], "unlabelled_values": [1, 2, 9],
              "unlabelled_count": 3, "value_labels": {},
              "proposed_value_labels": {}}],
            [{"file": "codebook.txt", "chars": 20, "note": "",
              "text": "sex: 1 Male 2 Female 9 Refused"}])
        self.assertEqual(len(packets), 1)
        outcome = adapter.classify(packets[0])
        self.assertTrue(outcome.valid)
        self.assertEqual(outcome.obj["proposals"][0]["variable"], "sex")
        self.assertEqual(outcome.obj["proposals"][0]["proposed_value_labels"],
                         [{"code": "9", "label": "Refused"}])
        # Two calls: the repair turn carried the validator's own message.
        self.assertEqual(len(client.calls), 2)
        repair = json.dumps(client.calls[1], default=str)
        self.assertIn("not an integer", repair)
        # the first request carried the payload
        sent = json.dumps(client.calls[0], default=str)
        self.assertIn("codebook.txt", sent)
        self.assertIn("sex", sent)


class TestXlsExtraction(unittest.TestCase):
    """The .xls reader: the most common document format in older
    deliveries becomes readable text; the .doc note names the fix."""

    FIXTURE = Path(__file__).resolve().parent / "fixtures" / "layout_sample.xls"

    def test_a_real_xls_extracts_to_text(self):
        text, note = pfd.extract_document_text(
            self.FIXTURE)
        self.assertIn("What is your age?", text)
        self.assertIn("### sheet", text)
        self.assertEqual("", note)

    def test_a_doc_file_names_the_conversion_remedy(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "old_format.doc"
            path.write_bytes(b"\xd0\xcf\x11\xe0 fake")
            text, note = pfd.extract_document_text(path)
        self.assertEqual("", text)
        self.assertIn("conversion", note)
        self.assertIn(".docx", note)

    def test_gather_uses_an_xls_candidate(self):
        import shutil
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            doc = root / "Doc" / "Questionnaires"
            doc.mkdir(parents=True)
            shutil.copy2(self.FIXTURE, doc / "TST_2020_LFS_Q-Main.xls")
            used, skipped = pfd.gather_documents(
                root, [{"file": "Doc/Questionnaires/TST_2020_LFS_Q-Main.xls"}])
        self.assertEqual(1, len(used), skipped)
        self.assertIn("What is your age?", used[0]["text"])


if __name__ == "__main__":
    unittest.main()
