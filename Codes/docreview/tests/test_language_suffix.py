"""Tests for the language suffix.

The Doc folder naming convention sets the rule. A document that exists in two
or more languages gets the uppercase ISO 639-2 code before the extension, on
each version: -ENG and -MON. A document with one language version gets no
suffix. The provenance ReadMe never gets one.

1. TWO VERSIONS: when two files would get the SAME final name but differ by
   language, resolve_batch appends each file's language suffix so the names
   become distinct, instead of raising a duplicate_proposed_filename
   collision. Two files that still collide after that (same language) stay a
   genuine duplicate.
2. ONE VERSION: a single file gets no suffix, also when the model sets the
   hint is_language_suffix_required. The hint alone adds nothing.
3. THE LIST: the model names the code, and code checks it against
   languages.yaml. A code that is not on the list is no language.

Every survey, file name and answer in this file is INVENTED.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import _support
_support.ensure_fixtures()

import assemble
import run_read_path
from contracts import load_contracts

import make_fixtures  # fixture-authoring only: builds genuine machine_readable PDFs

SURVEY = "GEO_2024_LFS"


def _response(**over):
    base = {
        "current_file_name": "x.pdf",
        "readability_status": "machine_readable",
        "survey_identifier_determined": True,
        "survey_identifier": SURVEY,
        "type_code": "questionnaire",
        "destination": "Questionnaires",
        "descriptor": "Household",
        "language": None,
        "certainty": "sure",
        "evidence": [{"finding": "Household questionnaire cover page."}],
    }
    base.update(over)
    return base


def _build_survey(base: Path, files: dict[str, dict]) -> tuple[Path, Path]:
    """Create a minimal master survey tree and its responses.json.

    ``files`` maps a file name to its classifier response dict. Each file is
    written as a genuine machine_readable PDF. Returns (doc_dir, responses_path).
    """
    contracts = load_contracts()
    survey_root = base / "GEO_2024_LFS_V01_M"
    doc = survey_root / "Doc"
    technical = doc / "Technical"
    (doc / "Questionnaires").mkdir(parents=True)
    technical.mkdir(parents=True)

    responses: dict[str, dict] = {}
    for name, resp in files.items():
        data = make_fixtures._text_pdf([[f"{name}", "Household questionnaire.", "Cover page."]])
        (doc / name).write_bytes(data)
        r = dict(resp)
        r["current_file_name"] = name
        responses[name] = r

    # Mandatory ReadMe so the batch is not halted by readme_missing.
    (technical / contracts.readme_filename()).write_text("provenance\n", encoding="utf-8")

    responses_path = base / "responses.json"
    responses_path.write_text(json.dumps(responses), encoding="utf-8")
    return doc, responses_path


def _run(doc: Path, responses_path: Path):
    return run_read_path.run_read_path(
        doc, responses_path, load_contracts(), "TEST", "1970-01-01T00:00:00Z"
    )


class TestOneVersionGetsNoSuffix(unittest.TestCase):
    def test_single_file_with_hint_gets_no_suffix(self):
        # CHANGED (2026-11-20, naming convention of the Doc folder): this was
        # test_single_file_with_hint_gets_suffix, and it asserted that the
        # name ends in "-FR.pdf". The convention now says that a document with
        # one language version needs no suffix, so the hint of the model alone
        # adds none. The new assert is an equal assert on the full name.
        with tempfile.TemporaryDirectory() as tmp:
            doc, responses = _build_survey(Path(tmp), {
                "questionnaire_fr.pdf": _response(
                    language="fre", is_language_suffix_required=True
                ),
            })
            result = _run(doc, responses)
            row = next(r for r in result.rows if r["original_filename"] == "questionnaire_fr.pdf")
            self.assertEqual(row["proposed_filename"], f"{SURVEY}_Q-Household.pdf")
            self.assertFalse(result.summary["halted"])

    def test_single_file_without_hint_gets_no_suffix(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc, responses = _build_survey(Path(tmp), {
                "questionnaire_mn.pdf": _response(language="mon"),
            })
            result = _run(doc, responses)
            row = next(r for r in result.rows if r["original_filename"] == "questionnaire_mn.pdf")
            self.assertEqual(row["proposed_filename"], f"{SURVEY}_Q-Household.pdf")


class TestTheReadmeNeverGetsASuffix(unittest.TestCase):
    def test_the_readme_keeps_its_name_beside_two_language_versions(self):
        contracts = load_contracts()
        readme = contracts.readme_filename()
        with tempfile.TemporaryDirectory() as tmp:
            doc, responses = _build_survey(Path(tmp), {
                "q_en.pdf": _response(language="eng"),
                "q_mn.pdf": _response(language="mon"),
            })
            # A ReadMe at the top of Doc, with a language and the hint. It
            # still keeps its fixed name.
            (doc / readme).write_text("provenance\n", encoding="utf-8")
            data = json.loads(responses.read_text(encoding="utf-8"))
            data[readme] = _response(
                current_file_name=readme, type_code="other",
                destination="Technical", descriptor=None,
                language="eng", is_language_suffix_required=True)
            responses.write_text(json.dumps(data), encoding="utf-8")
            result = _run(doc, responses)
            names = {r["original_filename"]: r["proposed_filename"] for r in result.rows}
            self.assertEqual(names[readme], readme)
            self.assertEqual(names["q_en.pdf"], f"{SURVEY}_Q-Household-ENG.pdf")
            self.assertEqual(names["q_mn.pdf"], f"{SURVEY}_Q-Household-MON.pdf")

    def test_resolve_batch_gives_the_readme_no_suffix(self):
        # The read path never sends the ReadMe to resolve_batch. This guard
        # holds the rule also for a caller that does.
        contracts = load_contracts()
        readme = contracts.readme_filename()
        base = f"{SURVEY}_Q-Household.txt"
        parts = {"type_code": "questionnaire", "descriptor": "Household"}
        entries = [
            {"file_name": readme, "type_code": "questionnaire", "name": base,
             "survey_id": SURVEY, "ext": ".txt", "language": "eng",
             "parts": dict(parts, language="eng")},
            {"file_name": "q_mn.txt", "type_code": "questionnaire", "name": base,
             "survey_id": SURVEY, "ext": ".txt", "language": "mon",
             "parts": dict(parts, language="mon")},
        ]
        out = assemble.resolve_batch(entries, contracts)
        self.assertEqual(out["final_names"][readme], base)
        self.assertEqual(out["final_names"]["q_mn.txt"], f"{SURVEY}_Q-Household-MON.txt")


class TestTheCodeMustBeOnTheList(unittest.TestCase):
    def test_a_code_outside_the_list_gives_no_suffix_and_a_finding(self):
        # "en" is the ISO 639-1 code. It is not an ISO 639-2 code, so it is
        # not on the list, and the English version counts as no language.
        with tempfile.TemporaryDirectory() as tmp:
            doc, responses = _build_survey(Path(tmp), {
                "q_en.pdf": _response(language="en"),
                "q_mn.pdf": _response(language="mon"),
            })
            result = _run(doc, responses)
            rows = {r["original_filename"]: r for r in result.rows}
            for row in rows.values():
                self.assertNotRegex(row["proposed_filename"], r"-[A-Z]{2,3}\.pdf$")
            self.assertIn("'en'", rows["q_en.pdf"]["evidence_summary"])
            self.assertIn("not on the language list",
                          rows["q_en.pdf"]["evidence_summary"])
            self.assertNotIn("not on the language list",
                             rows["q_mn.pdf"]["evidence_summary"])

    def test_the_check_keeps_a_code_in_any_case(self):
        contracts = load_contracts()
        self.assertEqual(contracts.language_code(" ENG "), "eng")
        self.assertEqual(contracts.language_code("Mon"), "mon")
        self.assertIsNone(contracts.language_code("en"))
        self.assertIsNone(contracts.language_code("fas"))  # second code of per/fas
        self.assertIsNone(contracts.language_code(None))
        self.assertIsNone(contracts.language_code(7))

    def test_build_name_gives_no_suffix_for_a_code_outside_the_list(self):
        parts = {"type_code": "questionnaire", "descriptor": "Main", "language": "xx"}
        self.assertEqual(
            assemble.build_name(SURVEY, parts, load_contracts(), ext=".pdf",
                                apply_language=True),
            f"{SURVEY}_Q-Main.pdf")

    def test_a_shared_code_is_one_valid_suffix(self):
        contracts = load_contracts()
        self.assertEqual(contracts.language_suffix("bin"), "-BIN")
        self.assertEqual(contracts.language_names("bin"), ("Bini", "Edo"))


class TestDeterministicDisambiguation(unittest.TestCase):
    def test_two_languages_disambiguate_instead_of_halting(self):
        # Two same-type/same-descriptor files, one English, one Mongolian,
        # no model hint.
        # CHANGED (2026-11-20, naming convention of the Doc folder): the codes
        # were "en" and "fr" and the asserts were endswith "-EN.pdf" and
        # "-FR.pdf". The suffix is the uppercase ISO 639-2 code now. The new
        # asserts are equal asserts on the full names, so they are stricter.
        with tempfile.TemporaryDirectory() as tmp:
            doc, responses = _build_survey(Path(tmp), {
                "q_en.pdf": _response(language="eng"),
                "q_mn.pdf": _response(language="mon"),
            })
            result = _run(doc, responses)

            names = {
                r["original_filename"]: r["proposed_filename"] for r in result.rows
            }
            self.assertEqual(names["q_en.pdf"], f"{SURVEY}_Q-Household-ENG.pdf")
            self.assertEqual(names["q_mn.pdf"], f"{SURVEY}_Q-Household-MON.pdf")

            # No duplicate collision reported, and the batch does NOT halt.
            self.assertNotIn(
                "duplicate_proposed_filename", result.summary["batch_conditions"]
            )
            self.assertFalse(result.summary["halted"])
            # Both are auto-filed (nothing routed them to a human).
            self.assertEqual(result.summary["auto_file"], 2)

    def test_two_identical_files_remain_genuine_duplicate(self):
        # Same type, same descriptor, same/na language, and THE SAME BYTES:
        # a real duplicate, one document delivered twice. _build_survey
        # writes each file's own name into its pdf, so the copy is made
        # explicit here; without it the two differ and are two documents.
        with tempfile.TemporaryDirectory() as tmp:
            doc, responses = _build_survey(Path(tmp), {
                "q_a.pdf": _response(language=None),
                "q_b.pdf": _response(language=None),
            })
            (doc / "q_b.pdf").write_bytes((doc / "q_a.pdf").read_bytes())
            result = _run(doc, responses)
            # CHANGED (2026-10-27, check audit): the duplicate name was a
            # batch condition, and the batch halted. It holds only the two
            # files now (route_to_human_review). They are still a genuine
            # duplicate: both carry the code.
            for row in result.rows:
                self.assertIn("duplicate_proposed_filename",
                              row["blocking_conditions"])
            self.assertEqual([], result.summary["batch_conditions"])
            self.assertFalse(result.summary["halted"])

    def test_a_confirmed_plan_archives_the_copy_and_files_the_keeper(self):
        """The whole journey, one question per step now: a batch halted
        ONLY by a byte-identical duplicate shows a numbered plan, the
        agent is declined, a yes moves the copy to
        Doc/Questionnaires/Archive, the
        survey is read again, the halt is gone, a second yes renames and
        files the keeper, and every disk action is in the log."""
        import json  # noqa: PLC0415

        import run_full  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as tmp:
            doc, responses = _build_survey(Path(tmp), {
                "q_a.pdf": _response(language=None),
                "q_b.pdf": _response(language=None),
            })
            (doc / "q_b.pdf").write_bytes((doc / "q_a.pdf").read_bytes())
            out = Path(tmp) / "out"
            asked: list[str] = []
            script = iter(("no", "y", "y"))

            def decide(result):
                return run_full.screen_and_ask(
                    result, load_contracts(), doc, ask=True, out_dir=out)

            import io  # noqa: PLC0415
            from contextlib import redirect_stdout  # noqa: PLC0415

            buf = io.StringIO()
            with redirect_stdout(buf):
                bundle = run_full.run_full(
                    doc, responses, load_contracts(), "PLAN",
                    "1970-01-01T00:00:00Z", live=False, out_dir=out,
                    decide_live=decide,
                    confirm_fn=lambda prompt: (asked.append(prompt),
                                               next(script))[1])
            text = buf.getvalue()

            # The agent question comes first, then one question per step.
            self.assertEqual(3, len(asked))
            self.assertIn("Spawn the doc-check agent? (y/n)", asked[0])
            self.assertIn("Do this? (y/n)", asked[1])
            self.assertIn("Do this? (y/n)", asked[2])
            self.assertIn("holds the same bytes as q_a.pdf", text)
            self.assertIn("Rename q_a.pdf", text)
            # The copy is in the archive; the keeper is filed under its
            # proposed name; the top of Doc holds neither.
            # CHANGED (2026-10-06, archive rule): the copy went to
            # Doc/Archive. The owner, 2026-10-04: "It should not create the
            # Archive in Data or Doc top folders". The spare of two unfiled
            # copies goes to the Archive of the destination of the kept
            # copy, Doc/Questionnaires.
            self.assertTrue((doc / "Questionnaires" / "Archive"
                             / "q_b.pdf").is_file())
            self.assertFalse((doc / "Archive").exists())
            filed = doc / "Questionnaires" / "GEO_2024_LFS_Q-Household.pdf"
            self.assertTrue(filed.is_file(), text)
            self.assertFalse((doc / "q_a.pdf").exists())
            self.assertFalse((doc / "q_b.pdf").exists())
            # The re-read judged the survey after the archive: no halt.
            self.assertFalse(bundle["result"].summary["halted"])
            # The recorded state is the one AFTER the actions. The
            # harmonization-prep gate reads it from the log, and a survey
            # a person just settled must not stay recorded as unsettled.
            self.assertEqual("PROCEED", bundle["state"])
            # And the log holds the disk actions. The only consent entry
            # is the declined agent question: an approved action needs no
            # twin entry because the action's own record is its proof,
            # but the agent answer has no action record to prove it.
            run_full.record_run(out, bundle["result"], bundle["state"],
                                bundle["filing"], doc, "PLAN")
            entries = [json.loads(line)
                       for line in (out / "doc_log.jsonl").read_text().splitlines()
                       if "kind" in json.loads(line or "{}")]
            kinds = [e["kind"] for e in entries]
            self.assertIn("archived", kinds)
            self.assertIn("filed", kinds)
            consents = [e for e in entries if e["kind"] == "consent"]
            self.assertEqual(
                ["spawn the doc-check agent"],
                [e["question"] for e in consents])

    def test_the_prep_gate_reads_what_the_pipeline_wrote(self):
        """The wiring the harmonization-prep gate depends on, end to end:
        run_full with --metadata-dir records the doc run beside the data
        log, and prep's own gate functions read PROCEED from those exact
        files and open. The other direction (REVIEW refuses) is pinned in
        test_doc_check's metadata-routing test."""
        import io  # noqa: PLC0415
        import sys  # noqa: PLC0415
        from contextlib import redirect_stdout  # noqa: PLC0415
        from unittest import mock  # noqa: PLC0415

        import run_full  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as tmp:
            doc, responses = _build_survey(Path(tmp), {
                "q_a.pdf": _response(language=None),
            })
            out = Path(tmp) / "out"
            metadata = Path(tmp) / "metadata"
            metadata.mkdir()
            script = iter(("no", "yes"))
            buf = io.StringIO()
            with mock.patch("builtins.input",
                            lambda prompt="": next(script)), \
                    redirect_stdout(buf):
                code = run_full.main(
                    ["--doc-dir", str(doc), "--responses", str(responses),
                     "--out", str(out), "--metadata-dir", str(metadata),
                     "--run-id", "GATE",
                     "--timestamp", "1970-01-01T00:00:00Z"])
            self.assertEqual(0, code)
            sys.path.insert(0, str(Path(run_full.__file__).resolve()
                                   .parents[1] / "readiness"))
            import run_harmonization_prep as prep  # noqa: PLC0415
            import runlog  # noqa: PLC0415
            runlog.RunLog(metadata, "data", "GEO_2024_LFS").record(
                "run", check="Data check", state="OK")
            data_state = prep.last_check_state(metadata, "data")
            doc_state = prep.last_check_state(metadata, "doc")
            self.assertEqual("OK", data_state)
            self.assertEqual("PROCEED", doc_state)
            self.assertEqual("", prep.readiness_gate(data_state, doc_state))

    def test_two_different_files_wanting_one_name_are_renamed_apart(self):
        """The other direction, and the reason the test above pins the
        bytes. Two DIFFERENT documents that would land on one name are a
        naming shortage, not a duplication: the batch gives the second a
        -2 name and files both, instead of halting for a person to settle
        a duplicate that does not exist."""
        with tempfile.TemporaryDirectory() as tmp:
            doc, responses = _build_survey(Path(tmp), {
                "q_a.pdf": _response(language=None),
                "q_b.pdf": _response(language=None),
            })
            result = _run(doc, responses)
            self.assertFalse(result.summary["halted"])
            self.assertNotIn("duplicate_proposed_filename",
                             result.summary["batch_conditions"])
            proposed = sorted(row["proposed_filename"] for row in result.rows
                              if row.get("proposed_filename"))
            self.assertEqual(len(proposed), len(set(proposed)),
                             f"names still collide: {proposed}")
            self.assertTrue(any(name.endswith("-2.pdf") for name in proposed),
                            proposed)
            self.assertEqual(result.summary["auto_file"], 2)


class TestResolveBatchLanguage(unittest.TestCase):
    """Direct resolve_batch coverage for the collision/disambiguation logic."""

    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()

    def _entry(self, fn, language, name):
        parts = {
            "type_code": "questionnaire",
            "descriptor": "Household",
            "language": language,
            "classification_version": None,
            "ext": ".pdf",
        }
        return {
            "file_name": fn,
            "type_code": "questionnaire",
            "name": name,
            "survey_id": SURVEY,
            "ext": ".pdf",
            "language": language,
            "parts": parts,
        }

    # CHANGED (2026-11-20, naming convention of the Doc folder): the three
    # tests below used the codes "en" and "fr" and the suffixes "-EN" and
    # "-FR". The list holds ISO 639-2 codes now, so they use eng and fre and
    # expect -ENG and -FRE. What each test asserts is the same.
    def test_different_languages_disambiguated(self):
        proposed = [
            self._entry("a.pdf", "eng", f"{SURVEY}_Q-Household.pdf"),
            self._entry("b.pdf", "fre", f"{SURVEY}_Q-Household.pdf"),
        ]
        out = assemble.resolve_batch(proposed, self.c)
        self.assertEqual(out["collisions"], [])
        self.assertEqual(out["final_names"]["a.pdf"], f"{SURVEY}_Q-Household-ENG.pdf")
        self.assertEqual(out["final_names"]["b.pdf"], f"{SURVEY}_Q-Household-FRE.pdf")

    def test_three_versions_each_get_a_suffix(self):
        proposed = [
            self._entry("a.pdf", "eng", f"{SURVEY}_Q-Household.pdf"),
            self._entry("b.pdf", "mon", f"{SURVEY}_Q-Household.pdf"),
            self._entry("c.pdf", "rus", f"{SURVEY}_Q-Household.pdf"),
        ]
        out = assemble.resolve_batch(proposed, self.c)
        self.assertEqual(out["collisions"], [])
        self.assertEqual(
            sorted(out["final_names"].values()),
            [f"{SURVEY}_Q-Household-ENG.pdf", f"{SURVEY}_Q-Household-MON.pdf",
             f"{SURVEY}_Q-Household-RUS.pdf"])

    def test_one_language_with_a_code_outside_the_list_gets_no_suffix(self):
        proposed = [
            self._entry("a.pdf", "eng", f"{SURVEY}_Q-Household.pdf"),
            self._entry("b.pdf", "zz", f"{SURVEY}_Q-Household.pdf"),
        ]
        out = assemble.resolve_batch(proposed, self.c)
        self.assertEqual(out["final_names"]["a.pdf"], f"{SURVEY}_Q-Household.pdf")
        self.assertEqual(len(out["collisions"]), 1)

    def test_a_kept_name_with_its_suffix_counts_as_a_version(self):
        kept = f"{SURVEY}_Q-Household-ENG.pdf"
        aligned = self._entry(kept, "eng", kept)
        aligned["name_already_aligned"] = True
        proposed = [aligned, self._entry("b.pdf", "mon", f"{SURVEY}_Q-Household.pdf")]
        out = assemble.resolve_batch(proposed, self.c)
        self.assertEqual(out["final_names"][kept], kept)
        self.assertEqual(out["final_names"]["b.pdf"], f"{SURVEY}_Q-Household-MON.pdf")

    def test_a_filed_version_counts_as_a_version(self):
        filed = {"Questionnaires": [f"{SURVEY}_Q-Household-ENG.pdf"], "Technical": []}
        proposed = [self._entry("b.pdf", "mon", f"{SURVEY}_Q-Household.pdf")]
        out = assemble.resolve_batch(proposed, self.c, existing_names=filed)
        self.assertEqual(out["final_names"]["b.pdf"], f"{SURVEY}_Q-Household-MON.pdf")

    def test_a_filed_name_of_another_document_adds_no_suffix(self):
        filed = {"Questionnaires": [f"{SURVEY}_Q-Individual-ENG.pdf"], "Technical": []}
        proposed = [self._entry("b.pdf", "mon", f"{SURVEY}_Q-Household.pdf")]
        out = assemble.resolve_batch(proposed, self.c, existing_names=filed)
        self.assertEqual(out["final_names"]["b.pdf"], f"{SURVEY}_Q-Household.pdf")

    def test_same_language_stays_collision(self):
        proposed = [
            self._entry("a.pdf", "eng", f"{SURVEY}_Q-Household.pdf"),
            self._entry("b.pdf", "eng", f"{SURVEY}_Q-Household.pdf"),
        ]
        out = assemble.resolve_batch(proposed, self.c)
        self.assertEqual(len(out["collisions"]), 1)
        self.assertEqual(out["collisions"][0]["name"], f"{SURVEY}_Q-Household.pdf")

    def test_without_contracts_old_behaviour_preserved(self):
        # No contracts => no disambiguation, so a differing-language pair still
        # reports as a collision (backward compatible).
        proposed = [
            self._entry("a.pdf", "eng", f"{SURVEY}_Q-Household.pdf"),
            self._entry("b.pdf", "fre", f"{SURVEY}_Q-Household.pdf"),
        ]
        out = assemble.resolve_batch(proposed)
        self.assertEqual(len(out["collisions"]), 1)


if __name__ == "__main__":
    unittest.main()
