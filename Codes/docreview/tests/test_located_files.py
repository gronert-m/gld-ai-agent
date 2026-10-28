"""Tests for the subfolder sweep: hand-placed files inside Doc/Questionnaires
and Doc/Technical.

The rule under test, in three parts:

  1. A subfolder file whose name follows the filing convention counts as
     filed, is never classified, and the run stays byte-identical to the
     run before the sweep existed.
  2. A subfolder file whose name does not follow the convention joins the
     classifier intake with its location recorded. A questionnaire found in
     Doc/Questionnaires gets a rename in place; a technical document found
     there gets a move to Doc/Technical. Filing runs through the existing
     machinery, and the file counts once it is settled.
  3. The screen says what happened: "N file(s) in Doc/Questionnaires do not
     follow the naming convention; treated as unfiled", exactly when such
     files exist.

DECLARED BEHAVIOUR CHANGE, tested here: unfile.known_prefixes now also
accepts the literal classification tokens, so a correctly named
ISIC-R3.1- file is judged aligned. The template ISIC-R#- covers one digit
and missed the R3.1 token, and the sweep would otherwise have pulled a
correctly filed file into intake and halted the batch on
target_filename_exists.
"""
from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import _support
_support.ensure_fixtures()

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "readiness"))

import doc_check  # noqa: E402
import intake  # noqa: E402
import make_fixtures  # noqa: E402 - fixture authoring: real PDFs
import run_full  # noqa: E402
import run_read_path  # noqa: E402
import ui  # noqa: E402
import unfile  # noqa: E402
from contracts import load_contracts  # noqa: E402

SURVEY = "GEO_2024_LFS"
RUN_ID = "LOC"
TS = "1970-01-01T00:00:00Z"
TREATED = "do not follow the naming convention; treated as unfiled"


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
        "evidence": [{"finding": "A cover page."}],
    }
    base.update(over)
    return base


def _pdf(name: str) -> bytes:
    return make_fixtures._text_pdf([[name, "Body text.", "More text."]])


def _build_survey(base: Path, top: dict[str, dict],
                  questionnaires: dict[str, dict],
                  technical: dict[str, dict]) -> tuple[Path, Path]:
    """A master survey tree plus its responses.json.

    Each dict maps file name -> classifier response, or -> None for a
    file that must never be classified (it gets no canned answer, and
    the fixture provider fails loud if it is asked about).
    """
    contracts = load_contracts()
    doc = base / f"{SURVEY}_V01_M" / "Doc"
    (doc / "Questionnaires").mkdir(parents=True)
    (doc / "Technical").mkdir(parents=True)
    responses: dict[str, dict] = {}
    spots = [(doc, top), (doc / "Questionnaires", questionnaires),
             (doc / "Technical", technical)]
    for folder, files in spots:
        for name, resp in files.items():
            (folder / name).write_bytes(_pdf(name))
            if resp is not None:
                entry = dict(resp)
                entry["current_file_name"] = name
                responses[name] = entry
    (doc / "Technical" / contracts.readme_filename()).write_text(
        "provenance\n", encoding="utf-8")
    responses_path = base / "responses.json"
    responses_path.write_text(json.dumps(responses), encoding="utf-8")
    return doc, responses_path


def _run(doc: Path, responses: Path):
    return run_read_path.run_read_path(
        doc, responses, load_contracts(), RUN_ID, TS)


def _screen_and_text(result, doc: Path, out: Path,
                     with_plan: bool = False) -> tuple[dict, str]:
    contracts = load_contracts()
    plan = None
    if with_plan:
        actions = doc_check.actions_of(result.rows, contracts)
        plan = doc_check.action_plan(result.rows, actions, doc, contracts)
    buf = io.StringIO()
    with redirect_stdout(buf):
        doc_check.terminal_report(result.manifest, result.rows,
                                  result.summary, contracts, doc,
                                  save_to=out, plan=plan)
    screen = json.loads((out / doc_check.SCREEN_FILENAME).read_text(
        encoding="utf-8"))
    return screen, buf.getvalue()


class LocatedCase(unittest.TestCase):
    def setUp(self):
        ui.force_plain()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.out = self.base / "out"
        self.out.mkdir()

    def tearDown(self):
        ui.force_plain()


class TestAlignedFilesStayFiled(LocatedCase):
    """Direction one: an aligned subfolder file is counted, never
    classified, and the run is byte-identical to the pre-sweep run."""

    ALIGNED_Q = f"{SURVEY}_Q-Main.pdf"
    ALIGNED_T = f"{SURVEY}_Codebook-Variables.pdf"
    ALIGNED_TOKEN = f"{SURVEY}_ISIC-R3.1-IndustryCodes.pdf"

    def build(self):
        # The aligned files carry NO canned answer: the fixture provider
        # raises MissingFixtureResponse for any readable file it is asked
        # about, so the run itself proves no classification was taken.
        return _build_survey(
            self.base,
            top={"annual_report.pdf": _response(
                type_code="annual_report", destination="Technical",
                descriptor="Main")},
            questionnaires={self.ALIGNED_Q: None},
            technical={self.ALIGNED_T: None, self.ALIGNED_TOKEN: None},
        )

    def test_aligned_files_never_enter_intake(self):
        doc, responses = self.build()
        result = _run(doc, responses)
        names = [r["original_filename"] for r in result.rows]
        self.assertEqual(["annual_report.pdf"], names)
        self.assertEqual([], result.manifest.location_conflicts)
        for rec in result.manifest.files:
            self.assertEqual("Doc", rec.location)

    def test_run_is_byte_identical_to_the_pre_sweep_run(self):
        doc, responses = self.build()
        result_new = _run(doc, responses)
        screen_new, text_new = _screen_and_text(result_new, doc, self.out)

        real_scan = intake.scan

        def old_scan(doc_dir, readme_filename, contracts=None):
            # Today's behaviour before the sweep: no contracts, no sweep.
            return real_scan(doc_dir, readme_filename)

        with mock.patch.object(run_read_path.intake_mod, "scan", old_scan):
            result_old = _run(doc, responses)
        screen_old, text_old = _screen_and_text(result_old, doc, self.out)

        self.assertEqual(result_old.render.markdown,
                         result_new.render.markdown)
        self.assertEqual(result_old.render.csv, result_new.render.csv)
        self.assertEqual(result_old.render.audit_entries,
                         result_new.render.audit_entries)
        self.assertEqual(result_old.summary, result_new.summary)
        self.assertEqual(screen_old, screen_new)
        self.assertEqual(text_old, text_new)

    def test_the_treated_sentence_is_absent(self):
        doc, responses = self.build()
        result = _run(doc, responses)
        _, text = _screen_and_text(result, doc, self.out)
        self.assertNotIn(TREATED, text)

    def test_the_aligned_questionnaire_still_counts(self):
        doc, responses = self.build()
        result = _run(doc, responses)
        contracts = load_contracts()
        actions = doc_check.actions_of(result.rows, contracts)
        answer = doc_check.questionnaire_answer(result.rows,
                                                result.manifest, actions)
        self.assertTrue(answer.text.startswith("yes"), answer.text)
        self.assertIn(self.ALIGNED_Q, answer.text)


class TestMisnamedQuestionnaireInQuestionnaires(LocatedCase):
    """Direction two: a misnamed questionnaire in Doc/Questionnaires is
    classified, proposed a rename in place, and counts after filing."""

    NAME = "household_questionnaire_final.pdf"
    PROPOSED = f"{SURVEY}_Q-Household.pdf"

    def build(self):
        return _build_survey(
            self.base, top={},
            questionnaires={self.NAME: _response()},
            technical={},
        )

    def test_the_file_is_classified_with_its_location(self):
        doc, responses = self.build()
        result = _run(doc, responses)
        row = next(r for r in result.rows
                   if r["original_filename"] == self.NAME)
        self.assertEqual(intake.QUESTIONNAIRES, row["location"])
        self.assertEqual("auto_file", row["recommended_action"])
        self.assertEqual(self.PROPOSED, row["proposed_filename"])
        self.assertEqual("Doc/Questionnaires", row["destination"])
        self.assertFalse(result.summary["halted"])

    def test_the_answer_counts_it_and_the_plan_renames_in_place(self):
        doc, responses = self.build()
        result = _run(doc, responses)
        contracts = load_contracts()
        actions = doc_check.actions_of(result.rows, contracts)
        answer = doc_check.questionnaire_answer(result.rows,
                                                result.manifest, actions)
        self.assertTrue(answer.text.startswith("yes, 1"), answer.text)
        plan = doc_check.action_plan(result.rows, actions, doc, contracts)
        renames = [s for s in plan if s["kind"] == "rename"]
        self.assertEqual(1, len(renames))
        step = renames[0]
        self.assertEqual(intake.QUESTIONNAIRES, step["location"])
        self.assertEqual(
            f"Rename Doc/Questionnaires/{self.NAME} to {self.PROPOSED} in "
            "place: the name does not follow the naming convention.",
            step["sentence"])
        # The step is fresh while the file sits in its subfolder ...
        self.assertEqual("", doc_check.step_stale(step, doc))
        # ... and goes stale when the file leaves it.
        (doc / "Questionnaires" / self.NAME).rename(doc / self.NAME)
        self.assertEqual(f"{self.NAME} is not in Doc/Questionnaires "
                         "any more", doc_check.step_stale(step, doc))

    def test_the_report_sentence_appears(self):
        doc, responses = self.build()
        result = _run(doc, responses)
        screen, text = _screen_and_text(result, doc, self.out)
        sentence = ("1 file(s) in Doc/Questionnaires do not follow the "
                    "naming convention; treated as unfiled.")
        self.assertIn(sentence, text)
        folders = next(a for a in screen["answers"]
                       if a["label"] == "folders")
        self.assertIsNotNone(folders["note"])
        self.assertIn(sentence, screen["notes"][str(folders["note"])])
        # The table shows where the file sits.
        by_file = {r["file"]: r for r in screen["rows"]}
        self.assertEqual(intake.QUESTIONNAIRES,
                         by_file[self.NAME]["location"])
        self.assertIn(f"Questionnaires/{self.NAME}", text)

    def test_filing_renames_in_place_and_then_it_counts(self):
        doc, responses = self.build()
        contracts = load_contracts()
        with redirect_stdout(io.StringIO()):
            bundle = run_full.run_full(doc, responses, contracts,
                                       RUN_ID, TS, live=True)
        self.assertEqual(set(), set(bundle["filing"].not_attempted))
        self.assertIsNone(bundle["filing"].failed)
        old = doc / "Questionnaires" / self.NAME
        new = doc / "Questionnaires" / self.PROPOSED
        self.assertFalse(old.exists())
        self.assertTrue(new.is_file())
        # After filing the file counts as filed, with no row and no
        # treated-as-unfiled sentence.
        result = _run(doc, responses)
        self.assertEqual([], result.rows)
        actions = doc_check.actions_of(result.rows, contracts)
        answer = doc_check.questionnaire_answer(result.rows,
                                                result.manifest, actions)
        self.assertTrue(answer.text.startswith("yes, 1"), answer.text)
        self.assertIn(self.PROPOSED, answer.text)
        _, text = _screen_and_text(result, doc, self.out)
        self.assertNotIn(TREATED, text)


class TestMisfiledTechnicalDocument(LocatedCase):
    """Direction two, other half: a technical document sitting in
    Doc/Questionnaires is proposed the move to Doc/Technical."""

    NAME = "codebook_notes.pdf"
    PROPOSED = f"{SURVEY}_Codebook-Variables.pdf"

    def build(self):
        return _build_survey(
            self.base, top={},
            questionnaires={self.NAME: _response(
                type_code="codebook", destination="Technical",
                descriptor="Variables")},
            technical={},
        )

    def test_the_plan_proposes_the_move(self):
        doc, responses = self.build()
        result = _run(doc, responses)
        contracts = load_contracts()
        actions = doc_check.actions_of(result.rows, contracts)
        plan = doc_check.action_plan(result.rows, actions, doc, contracts)
        renames = [s for s in plan if s["kind"] == "rename"]
        self.assertEqual(1, len(renames))
        step = renames[0]
        self.assertEqual(intake.QUESTIONNAIRES, step["location"])
        self.assertEqual("Doc/Technical", step["destination"])
        self.assertEqual(
            f"Move Doc/Questionnaires/{self.NAME} to Doc/Technical as "
            f"{self.PROPOSED}: it is filed in the wrong folder.",
            step["sentence"])

    def test_filing_moves_it_to_technical(self):
        doc, responses = self.build()
        with redirect_stdout(io.StringIO()):
            bundle = run_full.run_full(doc, responses, load_contracts(),
                                       RUN_ID, TS, live=True)
        self.assertIsNone(bundle["filing"].failed)
        self.assertFalse((doc / "Questionnaires" / self.NAME).exists())
        self.assertTrue((doc / "Technical" / self.PROPOSED).is_file())


class TestSweepGuards(LocatedCase):
    """The sweep's own limits: name conflicts, unparseable folders, and
    the stale check's refusal of an edited location."""

    def test_a_name_conflict_holds_the_subfolder_file_and_says_so(self):
        doc, responses = _build_survey(
            self.base,
            top={"dup.pdf": _response(type_code="annual_report",
                                      destination="Technical",
                                      descriptor="Main")},
            questionnaires={},
            technical={},
        )
        (doc / "Questionnaires" / "dup.pdf").write_bytes(_pdf("other bytes"))
        result = _run(doc, responses)
        self.assertEqual(["Doc/Questionnaires/dup.pdf"],
                         result.manifest.location_conflicts)
        rows = [r for r in result.rows
                if r["original_filename"] == "dup.pdf"]
        self.assertEqual(1, len(rows))
        self.assertEqual("Doc", rows[0]["location"])
        screen, text = _screen_and_text(result, doc, self.out)
        self.assertIn("Doc/Questionnaires/dup.pdf does not follow the "
                      "naming convention and was not classified", text)
        # CHANGED (2026-10-27, check audit): the clash was a REVIEW reason.
        # It is a flag now, and it does not change the state. The owner:
        # "checks flag, never block".
        self.assertNotIn("1 subfolder file(s) share a name with a "
                         "top-of-Doc file and were not classified",
                         screen["reasons"])
        self.assertIn("1 subfolder file(s) share a name with a top-of-Doc "
                      "file and were not classified. Settle the top-of-Doc "
                      "file first.", screen["flags"])

    def test_no_sweep_without_a_survey_id(self):
        doc, _ = _build_survey(
            self.base, top={},
            questionnaires={"loose_notes.pdf": None},
            technical={},
        )
        renamed = doc.parent.parent / "not a survey folder"
        doc.parent.rename(renamed)
        contracts = load_contracts()
        manifest = intake.scan(renamed / "Doc", contracts.readme_filename(),
                               contracts)
        self.assertEqual([], manifest.files)

    def test_step_stale_refuses_an_edited_location(self):
        step = {"kind": "rename", "file": "a.pdf", "target": "b.pdf",
                "destination": "Doc/Questionnaires",
                "location": "../../elsewhere",
                "sentence": "x"}
        self.assertEqual("the step does not name a Doc subfolder; run "
                         "doc-check again for a fresh list",
                         doc_check.step_stale(step, self.base))


class TestKnownPrefixTokens(unittest.TestCase):
    """The declared unfile change: literal classification tokens count."""

    def test_r31_token_name_is_aligned(self):
        contracts = load_contracts()
        self.assertTrue(unfile.is_gffs_aligned(
            f"{SURVEY}_ISIC-R3.1-IndustryCodes.pdf", SURVEY, contracts))

    def test_a_loose_name_is_still_unaligned(self):
        contracts = load_contracts()
        self.assertFalse(unfile.is_gffs_aligned(
            "household_questionnaire_final.pdf", SURVEY, contracts))
        self.assertFalse(unfile.is_gffs_aligned(
            f"{SURVEY}_isic_codes.pdf", SURVEY, contracts))


if __name__ == "__main__":
    unittest.main()
