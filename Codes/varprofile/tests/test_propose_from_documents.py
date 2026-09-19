"""Tests for the document label-proposal step. No model, no network.

The live backend is doc-review's adapter stack; here it is exercised two
ways. Most tests inject a duck-typed fake adapter into ``propose``/``run``.
One integration test drives the REAL ModelAdapter with a scripted fake
client, which proves the prompt renders, the packet builds, and the
validator wires in, all without touching the SDK.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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


def write_pdf_with_a_broken_text_map(path: Path) -> None:
    """A one-page text-layer PDF whose ToUnicode map sends one glyph to a
    lone UTF-16 surrogate (U+D800), next to Thai letters. pypdf decodes
    such a map with errors="surrogatepass", so the half character reaches
    the extracted text. The PDF is invented for the test."""
    content = b"BT /F1 12 Tf 50 800 Td <0102030405> Tj ET"
    cmap = (b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
            b"/CMapName /Adobe-Identity-UCS def /CMapType 2 def\n"
            b"1 begincodespacerange <00> <FF> endcodespacerange\n"
            b"5 beginbfchar\n"
            b"<01> <0E01>\n<02> <0E32>\n<03> <D800>\n<04> <0051>\n<05> <0032>\n"
            b"endbfchar\nendcmap CMapName currentdict /CMap defineresource pop end end")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content
        + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /ToUnicode 6 0 R >>",
        b"<< /Length " + str(len(cmap)).encode() + b" >>\nstream\n" + cmap
        + b"\nendstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n").encode()
    path.write_bytes(bytes(out))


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

    def test_a_refused_delete_of_a_new_file_does_not_stop_the_step(self):
        """On the laptop, OneDrive can hold a new file in a synced folder, so
        a delete fails. The folder took the file, so the step goes on."""
        out = self.tmp / "reports"
        real_unlink = Path.unlink
        refused = []

        def unlink(path, missing_ok=False):
            if path.name in pfd.OUTPUT_NAMES and path.name not in refused:
                refused.append(path.name)
                raise PermissionError(13, "The process cannot access the file "
                                          "because it is being used by another "
                                          "process", str(path))
            return real_unlink(path, missing_ok=missing_ok)

        adapter = FakeAdapter([FakeOutcome({"proposals": [
            {"variable": "sex", "proposed_variable_label": "Sex of respondent",
             "certainty": "sure",
             "evidence": "codebook.txt: sex: Sex of respondent"}]})])
        with mock.patch.object(Path, "unlink", unlink):
            result = pfd.run(self.survey, self.json_path, out, adapter)
        self.assertTrue(refused)
        self.assertEqual(1, len(adapter.packets))
        self.assertEqual("proposals_written", result["status"])
        self.assertTrue(
            (out / "apply_labels_FROM_DOCS_PROPOSED.do").read_text().strip())

    def test_the_fixture_has_open_gaps(self):
        names = {r["variable"] for r in pfd.unresolved_records(self.summary)}
        self.assertEqual(names, {"sex", "region"})

    def test_a_category_gap_alone_asks_no_model(self):
        """A variable with its own label and unlabelled categories buys
        no model call. Category labels are counted, never proposed."""
        summary = {"variables": [
            {"variable": "sex", "status": completeness.STATUS_NO_VALUE_LABELS},
            {"variable": "age", "status": completeness.STATUS_NO_VAR_LABEL},
        ]}
        self.assertEqual(["age"],
                         [r["variable"] for r in pfd.unresolved_records(summary)])

    def test_sure_reaches_the_dofile_and_unsure_only_the_report(self):
        adapter = FakeAdapter([FakeOutcome({"proposals": [
            {"variable": "sex",
             "proposed_variable_label": "Sex of respondent",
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
        # No category label is ever proposed, so no define is ever written.
        self.assertNotIn("label define", text)
        self.assertNotIn("label values", text)
        self.assertNotIn("region", text)
        self.assertNotIn("ghost", text)
        self.assertNotIn("\nsave ", text)

        report = (out / "document_label_proposals.md").read_text()
        self.assertIn("region", report)
        self.assertIn("Unsure", report)
        self.assertIn("ghost", report)   # dropped, and the report says so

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
        # and Stata would happily attach a blank label to the variable.
        result = {"dataset": "d.dta", "proposed_at_utc": "now",
                  "proposals_sure": [{"variable": "sex",
                                      "proposed_variable_label": "`",
                                      "evidence": "codebook"}]}
        summary = {"variables": [{"variable": "sex",
                                  "status": "no_variable_label",
                                  "needs_variable_label": True}]}
        path = pfd.write_proposals_dofile(result, summary, self.tmp / "d.dta",
                                          self.tmp / "o")
        text = path.read_text()
        self.assertNotIn('""', text)
        self.assertNotIn("label variable sex", text)
        self.assertIn("became empty", text)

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

    def test_no_readable_documents_is_a_status_not_a_crash(self):
        (self.survey / "Doc" / "codebook.txt").unlink()
        summary = completeness.check(
            self.survey, self.survey / "Data" / "Stata" / "hh.dta")
        result = pfd.propose(self.survey, summary, self.tmp / "r",
                             FakeAdapter([]))
        self.assertEqual(result["status"], "no_readable_documents")


    def test_an_unsure_item_with_no_label_does_not_sink_the_good_one(self):
        """One variable the model cannot label came back as "" or null.
        That rejected the whole answer, and the good label went with it."""
        for blank in ("", None):
            with self.subTest(blank=blank):
                out = self.tmp / "reports"
                forget_cached_answers(out)
                adapter = FakeAdapter([FakeOutcome({"proposals": [
                    {"variable": "sex",
                     "proposed_variable_label": "Sex of respondent",
                     "certainty": "sure",
                     "evidence": "codebook.txt: sex: Sex of respondent"},
                    {"variable": "region", "proposed_variable_label": blank,
                     "certainty": "unsure", "evidence": ""},
                ]})])
                result = pfd.run(self.survey, self.json_path, out, adapter)
                self.assertEqual("proposals_written", result["status"])
                self.assertEqual(["sex"], [e["variable"]
                                           for e in result["proposals_sure"]])
                self.assertEqual([], result["proposals_unsure"])
                self.assertIn({"variable": "region",
                               "note": "the model gave no label"},
                              result["dropped"])

    def test_an_output_folder_that_refuses_new_files_stops_before_the_call(self):
        """OneDrive or a scanner can refuse a new file in a folder where the
        check wrote a moment earlier. The answer must not be paid for and
        then lost when the report cannot be written."""
        if os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0):
            self.skipTest("a read-only folder does not refuse this user")
        out = self.tmp / "reports"
        out.mkdir()
        (out / "variable_completeness.json").write_text("{}")
        out.chmod(0o555)
        self.addCleanup(out.chmod, 0o755)
        adapter = FakeAdapter([FakeOutcome({"proposals": []})])
        with self.assertRaises(OSError) as caught:
            pfd.run(self.survey, self.json_path, out, adapter)
        self.assertEqual([], adapter.packets)
        self.assertIn("no model call was made", str(caught.exception))

    def test_a_report_name_past_the_path_limit_stops_before_the_call(self):
        """The laptop condition with the short drive alias off: the check's
        own file names fit under the path limit, and the longer names of
        this step do not. The step must stop before the billable call."""
        try:
            limit = os.pathconf(str(self.tmp), "PC_PATH_MAX")
        except (AttributeError, ValueError, OSError):
            self.skipTest("this platform reports no path limit")
        if not 0 < limit <= 4096:
            self.skipTest(f"path limit {limit} is out of range for the test")
        # 30 characters leave room for "/variable_completeness.json" (27)
        # and not for "/apply_labels_FROM_DOCS_PROPOSED.do" (35). The
        # folder is resolved first, because the limit counts the path after
        # a symbolic link such as /var -> /private/var is followed.
        out = self.tmp.resolve()
        while len(str(out)) < limit - 30:
            room = limit - 30 - len(str(out)) - 1
            out = out / ("d" * max(1, min(200, room)))
        out.mkdir(parents=True)
        (out / "variable_completeness.json").write_text("{}")
        adapter = FakeAdapter([FakeOutcome({"proposals": []})])
        with self.assertRaises(OSError) as caught:
            pfd.run(self.survey, self.json_path, out, adapter)
        self.assertEqual([], adapter.packets)
        self.assertIn("no model call was made", str(caught.exception))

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
        # The label statement is still present and intact.
        self.assertIn('label variable sex "Sex"', text)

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
        # key -> a string) is rejected with a 400, which no retry recovers.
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

    def test_the_schema_asks_for_no_category_label(self):
        """A category label costs a call for a guess. The schema has no
        room for one, so a model cannot return one."""
        fields = (pfd.PROPOSAL_SCHEMA["properties"]["proposals"]["items"]
                  ["properties"])
        self.assertEqual({"variable", "proposed_variable_label",
                          "certainty", "evidence"}, set(fields))

    def test_a_good_object_passes(self):
        pfd.validate_proposals({"proposals": [
            {"variable": "sex", "proposed_variable_label": "Sex",
             "certainty": "sure", "evidence": "codebook"}]})

    def test_bad_objects_raise(self):
        bad = [
            {"proposals": [{"variable": "x", "certainty": "maybe",
                            "proposed_variable_label": "L",
                            "evidence": "e"}]},
            # a category label the model was never asked for
            {"proposals": [{"variable": "x", "certainty": "sure",
                            "proposed_variable_label": "L", "evidence": "e",
                            "proposed_value_labels": [
                                {"code": "1", "label": "Male"}]}]},
            # no variable label at all
            {"proposals": [{"variable": "x", "certainty": "sure",
                            "evidence": "e"}]},
            # an empty variable label
            {"proposals": [{"variable": "x", "certainty": "sure",
                            "proposed_variable_label": "  ",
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


    def test_an_unsure_item_may_carry_no_label_and_a_sure_one_may_not(self):
        for blank in ("", "  ", None):
            with self.subTest(blank=blank):
                pfd.validate_proposals({"proposals": [
                    {"variable": "x", "proposed_variable_label": blank,
                     "certainty": "unsure", "evidence": ""}]})
                with self.assertRaises(ValueError):
                    pfd.validate_proposals({"proposals": [
                        {"variable": "x", "proposed_variable_label": blank,
                         "certainty": "sure", "evidence": "e"}]})
        with self.assertRaises(ValueError):
            pfd.validate_proposals({"proposals": [
                {"variable": "x", "proposed_variable_label": 5,
                 "certainty": "unsure", "evidence": ""}]})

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


    def test_a_lone_surrogate_in_document_text_does_not_stop_the_packet(self):
        (self.tmp / "questionnaire.pdf").write_bytes(b"%PDF")
        with mock.patch.object(pfd, "extract_document_text",
                               return_value=("q27 \u0e01\ud800 hours", "")):
            used, _ = pfd.gather_documents(
                self.tmp, [{"file": "questionnaire.pdf", "score": 5}])
        packets = pfd.build_packets(
            {"survey": "THA", "dataset": "lfs461.dta"},
            [{"variable": "q27", "status": completeness.STATUS_NO_VAR_LABEL}],
            used)
        packets[0]["content"]["text"].encode("utf-8")
        self.assertIn("\u0e01", packets[0]["content"]["text"])

    def test_a_pdf_with_a_broken_text_map_reaches_the_model(self):
        """The real library path: pypdf keeps the lone surrogate, and
        building the packet raised UnicodeEncodeError before any call."""
        try:
            import pypdf  # noqa: F401
        except ImportError:
            self.skipTest("pypdf unavailable")
        pdf = self.tmp / "questionnaire.pdf"
        write_pdf_with_a_broken_text_map(pdf)
        text, _ = pfd.extract_document_text(pdf)
        if "\ud800" not in text:
            self.skipTest("this pypdf does not keep the lone surrogate")
        used, _ = pfd.gather_documents(
            self.tmp, [{"file": "questionnaire.pdf", "score": 5}])
        self.assertEqual(["questionnaire.pdf"], [d["file"] for d in used])
        packets = pfd.build_packets(
            {"survey": "THA", "dataset": "lfs461.dta"},
            [{"variable": "q27", "status": completeness.STATUS_NO_VAR_LABEL}],
            used)
        packets[0]["content"]["text"].encode("utf-8")

    def test_a_document_that_cannot_be_resolved_is_skipped(self):
        """Windows re-raises some errors from a non-strict resolve, for
        example WinError 362 for a OneDrive file whose sync client is not
        running. One such document must not fail the dataset."""
        (self.tmp / "codebook.txt").write_text("sex: 1 Male")
        (self.tmp / "cloud.xls").write_bytes(b"placeholder")
        real = pfd.resolved

        def resolve(path):
            if Path(path).name == "cloud.xls":
                raise OSError(22, "The cloud file provider is not running")
            return real(path)

        with mock.patch.object(pfd, "resolved", side_effect=resolve):
            used, skipped = pfd.gather_documents(self.tmp, [
                {"file": "cloud.xls", "score": 5},
                {"file": "codebook.txt", "score": 4},
            ])
        self.assertEqual(["codebook.txt"], [d["file"] for d in used])
        notes = {d["file"]: d["note"] for d in skipped}
        self.assertIn("cloud file provider is not running", notes["cloud.xls"])

class TestRealAdapterOffline(unittest.TestCase):
    """The real ModelAdapter, a scripted client, zero network."""

    # CHANGED (2026-09-18, gateway only). The loop covered "anthropic" and
    # "wb_gateway". The gateway is the only backend now, and the other
    # name is refused before anything is built.
    def test_every_backend_carries_the_call_ceiling(self):
        adapter = pfd.build_adapter("wb_gateway")
        self.assertIsNotNone(adapter.budget)
        self.assertGreater(adapter.budget.limit, 0)
        with self.assertRaises(ValueError):
            pfd.build_adapter("anthropic")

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

    # REMOVED (2026-09-18, gateway only): test_build_adapter_overrides_the_
    # system_sentence built the Anthropic adapter and read its "system"
    # field. That adapter is gone. The gateway test above checks the same
    # sentence in the "instructions" field. This test takes its place.
    def test_only_the_gateway_adapter_is_built(self):
        adapter = pfd.build_adapter()  # puts docreview on sys.path
        import gateway_adapter

        self.assertIsInstance(adapter, gateway_adapter.GatewayAdapter)
        for name in ("anthropic", "company", ""):
            with self.subTest(provider=name), self.assertRaises(ValueError):
                pfd.build_adapter(name)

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

        # The first reply breaks the contract (no variable label); the
        # adapter must show the validator's words to the model and only
        # then accept the corrected second reply. A validator that was not
        # wired in would accept the first reply as it is.
        bad = json.dumps({"proposals": [
            {"variable": "sex", "proposed_variable_label": "",
             "certainty": "sure", "evidence": "codebook"}]})
        reply = json.dumps({"proposals": [
            {"variable": "sex", "proposed_variable_label": "Sex",
             "certainty": "sure", "evidence": "codebook"}]})
        client = FakeClient([FakeResponse(bad), FakeResponse(reply)])
        adapter = model_adapter.ModelAdapter(
            classifier_config.default_config(), pfd.LabelContracts(),
            client=client, sleep=lambda _s: None,
            prompt_text=pfd.PROMPT_TEXT)

        summary = {"survey": "S", "dataset": "d.dta", "variables": []}
        packets = pfd.build_packets(
            summary,
            [{"variable": "sex", "status": "no_variable_label",
              "observed_values": [1, 2, 9]}],
            [{"file": "codebook.txt", "chars": 20, "note": "",
              "text": "sex: 1 Male 2 Female 9 Refused"}])
        self.assertEqual(len(packets), 1)
        outcome = adapter.classify(packets[0])
        self.assertTrue(outcome.valid)
        self.assertEqual(outcome.obj["proposals"][0]["variable"], "sex")
        self.assertEqual(
            outcome.obj["proposals"][0]["proposed_variable_label"], "Sex")
        # Two calls: the repair turn carried the validator's own message.
        self.assertEqual(len(client.calls), 2)
        repair = json.dumps(client.calls[1], default=str)
        self.assertIn("proposed_variable_label", repair)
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
