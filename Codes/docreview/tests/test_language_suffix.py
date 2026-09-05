"""Tests for the language-suffix behaviours.

Covers both halves of the fix for the "language suffix is dead code" gap:

1. HONOUR the model hint: a classify result with is_language_suffix_required
   true AND a non-null language builds a filename that carries the suffix.
2. DETERMINISTIC disambiguation: when two auto-file files would get the SAME
   final name but differ by language, resolve_batch appends each file's
   language suffix so the names become distinct, instead of raising a
   duplicate_proposed_filename collision (which halts the batch). Two files
   that still collide after that (same language) stay a genuine duplicate.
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


class TestModelHintHonoured(unittest.TestCase):
    def test_single_file_with_hint_gets_suffix(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc, responses = _build_survey(Path(tmp), {
                "questionnaire_fr.pdf": _response(
                    language="fr", is_language_suffix_required=True
                ),
            })
            result = _run(doc, responses)
            row = next(r for r in result.rows if r["original_filename"] == "questionnaire_fr.pdf")
            self.assertTrue(
                row["proposed_filename"].endswith("-FR.pdf"),
                row["proposed_filename"],
            )
            self.assertFalse(result.summary["halted"])


class TestDeterministicDisambiguation(unittest.TestCase):
    def test_two_languages_disambiguate_instead_of_halting(self):
        # Two same-type/same-descriptor files, one EN one FR, no model hint.
        with tempfile.TemporaryDirectory() as tmp:
            doc, responses = _build_survey(Path(tmp), {
                "q_en.pdf": _response(language="en"),
                "q_fr.pdf": _response(language="fr"),
            })
            result = _run(doc, responses)

            names = {
                r["original_filename"]: r["proposed_filename"] for r in result.rows
            }
            self.assertTrue(names["q_en.pdf"].endswith("-EN.pdf"), names)
            self.assertTrue(names["q_fr.pdf"].endswith("-FR.pdf"), names)
            self.assertNotEqual(names["q_en.pdf"], names["q_fr.pdf"])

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
            self.assertIn(
                "duplicate_proposed_filename", result.summary["batch_conditions"]
            )
            self.assertTrue(result.summary["halted"])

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

    def test_different_languages_disambiguated(self):
        proposed = [
            self._entry("a.pdf", "en", f"{SURVEY}_Q-Household.pdf"),
            self._entry("b.pdf", "fr", f"{SURVEY}_Q-Household.pdf"),
        ]
        out = assemble.resolve_batch(proposed, self.c)
        self.assertEqual(out["collisions"], [])
        self.assertEqual(out["final_names"]["a.pdf"], f"{SURVEY}_Q-Household-EN.pdf")
        self.assertEqual(out["final_names"]["b.pdf"], f"{SURVEY}_Q-Household-FR.pdf")

    def test_same_language_stays_collision(self):
        proposed = [
            self._entry("a.pdf", "en", f"{SURVEY}_Q-Household.pdf"),
            self._entry("b.pdf", "en", f"{SURVEY}_Q-Household.pdf"),
        ]
        out = assemble.resolve_batch(proposed, self.c)
        self.assertEqual(len(out["collisions"]), 1)
        self.assertEqual(out["collisions"][0]["name"], f"{SURVEY}_Q-Household.pdf")

    def test_without_contracts_old_behaviour_preserved(self):
        # No contracts => no disambiguation, so a differing-language pair still
        # reports as a collision (backward compatible).
        proposed = [
            self._entry("a.pdf", "en", f"{SURVEY}_Q-Household.pdf"),
            self._entry("b.pdf", "fr", f"{SURVEY}_Q-Household.pdf"),
        ]
        out = assemble.resolve_batch(proposed)
        self.assertEqual(len(out["collisions"]), 1)


if __name__ == "__main__":
    unittest.main()
