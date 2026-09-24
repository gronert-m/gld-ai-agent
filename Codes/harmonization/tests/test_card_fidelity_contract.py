"""The actual card statistics handoff, including a real Stata run.

The former fidelity fixtures patched stats before saving a card. These
fixtures instead use the same card_numbers/build_card path as the variable
agent: raw MAP counts never become expected output categories.
"""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

import pandas as pd
import pyreadstat

HERE = Path(__file__).resolve().parent
for folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
               HERE.parents[1] / "assembly"):
    sys.path.insert(0, str(folder))

import card as card_mod
import engine
import fidelity
import execution_context
import execution_fixtures
import json
import stata_exec

STATA = stata_exec.find_stata_exe()


def frame():
    return pd.DataFrame({"id": [1, 2, 3, 4, 5, 6],
                         "raw": [1, 2, 3, 1, 9, 3],
                         "digit": ["01", "02", "01", "", "02", "03"],
                         "w": [0.5, 1.5, 2.0, 0.0, 3.0, float("nan")]})


def make_card(variable, block, source="raw", *, imputation=False, weight=None):
    answer = {"variable": variable, "mapping": {"sources": [
        {"variable": source, "dataset": "D1", "question": None, "note": "fixture"}],
        "evidence": "invented source", "alternatives_rejected": []},
        "logic": {"stata_block": block, "universe": "all people",
                  "response_map": [{"raw": str(v), "raw_label": str(v),
                                    "gld": ".", "gld_label": "fixture"}
                                   for v in (1, 2, 3, 9)],
                  "missing_tokens": [], "depends_on": [], "feeds": []},
        "transforms": []}
    if imputation:
        measured = engine.sensitivity(frame(), "raw", {1: [20, 100], 2: [100, 500], 3: [500, None]})
        answer["transforms"] = [{"type": "imputation", "detail": {
            "assumption": "Use band midpoints; top band is 1.5 times lower bound.",
            "sensitivity": {k: measured[k] for k in ("statistic", "lower", "midpoint", "upper")},
            "top_bracket": {"rule": measured["top_bracket"]["rule"],
                            "share": f"{measured['top_bracket']['share']:.0%}"}}}]
    ran = engine.execute(frame(), block)
    numbers = engine.card_numbers(answer, ran["frame"], labels=ran["labels"],
                                  source_frame=frame(), weight=weight)
    return card_mod.build_card(survey="CARD_2026_FIX", section="labor",
                               definition="Invented test output", case="A",
                               case_evidence={}, numbers=numbers, **answer)


def cards():
    return [
        make_card("coded", "gen coded = .\nreplace coded = 1 if raw == 1 | raw == 2\n"
                  "replace coded = 2 if raw == 3\nreplace coded = .a if raw == 9"),
        make_card("textcode", "gen str2 textcode = digit", source="digit"),
        make_card("wage", "gen wage = .\nreplace wage = 60 if raw == 1\n"
                  "replace wage = 300 if raw == 2\nreplace wage = 750 if raw == 3",
                  imputation=True, weight="w"),
    ]


class TestCardStatisticsContract(unittest.TestCase):
    def test_recode_uses_output_counts_and_map_uses_source_counts(self):
        card = cards()[0]
        self.assertEqual({"1": 3, "2": 2}, card["numbers"]["engine"]["by_category"])
        self.assertEqual({".a": 1}, card["numbers"]["engine"]["missing_codes"])
        self.assertEqual({"1": 2, "2": 1, "3": 2, "9": 1},
                         card["numbers"]["source_counts"]["by_category"])
        self.assertEqual([2, 1, 2, 1], [r["rows"] for r in card_mod._map_rows(card)])

    def test_digit_strings_remain_strings_and_missing_is_empty(self):
        found = cards()[1]["numbers"]["engine"]
        self.assertEqual("string", found["kind"])
        self.assertEqual({"01": 2, "02": 2, "03": 1}, found["by_category"])
        self.assertEqual({"": 1}, found["missing_codes"])
        lines = "\n".join(fidelity.measurement_lines("textcode", found))
        self.assertIn('textcode == "01"', lines)
        self.assertNotIn("miss_dot", lines)

    def test_imputed_numeric_mean_and_weight_metadata_survive(self):
        found = cards()[2]["numbers"]["engine"]
        # Wages: 60, 300, 750, 60, ., 750. All-person mean = 1920 / 5.
        self.assertEqual(384, found["mean"])
        self.assertEqual({}, found["by_category"])
        self.assertEqual({".": 1}, found["missing_codes"])
        # Positive, present weights on valid wages: 0.5, 1.5, 2.
        self.assertEqual({"rows": 3, "sum_weights": 4, "mean": 495}, found["weighted"])
        self.assertEqual(5, found["n"])

    def test_source_counts_come_from_input_even_if_block_modifies_source(self):
        card = make_card("coded", "gen coded = raw\nreplace raw = 2")
        self.assertEqual({"1": 2, "2": 1, "3": 2, "9": 1},
                         card["numbers"]["source_counts"]["by_category"])

    def test_legacy_counts_are_refused_explicitly(self):
        old = {"n": 60, "missing": 0, "by_category": {"1": 20, "2": 20, "3": 20}}
        with self.assertRaisesRegex(ValueError, "recompute this card"):
            fidelity.measurements(old)


@unittest.skipUnless(STATA, "Stata is not installed here")
class TestCardToRealStata(unittest.TestCase):
    def test_actual_variable_agent_card_passes_stata_verification(self):
        import brief
        import key_tools
        import variable_agent
        import varagent_fakes
        import varagent_fixtures

        with tempfile.TemporaryDirectory() as temp:
            paths = varagent_fixtures.write_survey(Path(temp))
            survey = paths["data_dir"].parent.parent
            assembled = survey / "Work/harmonization-prep/assembly/assembled.dta"
            assembled.parent.mkdir(parents=True, exist_ok=True)
            pyreadstat.write_dta(varagent_fixtures.persons_frame(), str(assembled),
                column_labels=varagent_fixtures.COLUMN_LABELS,
                variable_value_labels=varagent_fixtures.VALUE_LABELS)
            context = execution_fixtures.bind_assembly(survey, varagent_fixtures.persons_frame(), "persons.dta", ["hhid"])
            reader = context.reader
            paths["execution_context"] = context
            packet = brief.build_brief("wage", paths)
            session = variable_agent.VariableSession(packet, reader,
                execution_context=context, question_index=varagent_fixtures.QUESTION_INDEX)
            fake = varagent_fakes.HappyA(session)
            result = variable_agent.run_variable_agent(packet, reader, fake,
                session=session, cards_dir=paths["cards_dir"])
            self.assertEqual("pending_review", result["status"], result)
            # Use the saved production card. No fixture patching or manual
            # restoration of missing codes/type/counts before verification.
            saved = fidelity.load_cards(paths["cards_dir"])
            checked = fidelity.run_fidelity(saved, survey, section="labor",
                stata_exe=STATA, confirm=lambda _: True, say=lambda _: None)
            self.assertEqual("ok", checked["status"], checked)
            self.assertEqual({"wage": True}, checked["verdicts"], checked)

    def test_same_cards_pass_without_patching_their_statistics(self):
        with tempfile.TemporaryDirectory() as temp:
            survey = Path(temp) / "CARD_2026_FIX"
            assembled = survey / "Work/harmonization-prep/assembly/assembled.dta"
            assembled.parent.mkdir(parents=True)
            pyreadstat.write_dta(frame(), str(assembled))
            context = execution_fixtures.bind_assembly(survey, frame())
            candidates = [execution_fixtures.bind_card(c, context) for c in cards()]
            result = fidelity.run_fidelity(candidates, survey, section="labor",
                stata_exe=STATA, confirm=lambda _: True, say=lambda _: None)
            self.assertEqual("ok", result["status"], result)
            self.assertEqual({"coded": True, "textcode": True, "wage": True},
                             result["verdicts"], result)

    def test_tagged_source_missing_codes_match_real_stata(self):
        with tempfile.TemporaryDirectory() as temp:
            survey = Path(temp) / "TAG_2026_FIX"
            survey.mkdir()
            data = frame()
            data["raw"] = [1, "a", "z", 3, 9, 3]
            paths = execution_context.default_paths(survey)
            paths["assembled"].parent.mkdir(parents=True)
            raw_dir = survey / "Data/Stata"
            raw_dir.mkdir(parents=True)
            for path in (paths["assembled"], raw_dir / "raw.dta"):
                pyreadstat.write_dta(data, str(path), missing_user_values={"raw": ["a", "z"]})
            context = execution_fixtures.bind_assembly(survey, data)
            block = "gen coded = 0\nreplace coded = 1 if raw == .a\nreplace coded = 2 if raw == .z"
            candidate = cards()[0]
            candidate["logic"]["stata_block"] = block
            base = context.reader.frame("assembled.dta")
            coded = engine.execute(base, block)
            candidate["numbers"] = engine.card_numbers(candidate, coded["frame"], source_frame=base)
            execution_fixtures.bind_card(candidate, context)
            result = fidelity.run_fidelity([candidate], survey, section="labor", stata_exe=STATA,
                                           confirm=lambda _: True, say=lambda _: None)
            self.assertEqual("ok", result["status"], result)
            self.assertEqual({"coded": True}, result["verdicts"], result)
            self.assertEqual({"0": 4, "1": 1, "2": 1}, candidate["numbers"]["engine"]["by_category"])

    def test_explicit_merge_preserves_the_same_row_set_in_both_engines(self):
        with tempfile.TemporaryDirectory() as temp:
            survey = Path(temp) / "MERGE_2026_FIX"
            assembled = survey / "Work/harmonization-prep/assembly/assembled.dta"
            assembled.parent.mkdir(parents=True)
            pyreadstat.write_dta(frame(), str(assembled))
            context = execution_fixtures.bind_assembly(survey, frame())
            crosswalk = survey / "Data/Stata/lookup.dta"
            # Code 88 appears only in using; both engines must exclude it.
            lookup = pd.DataFrame({"raw": [1, 2, 3, 9, 88], "mapped": [5, 6, 7, 8, 99]})
            pyreadstat.write_dta(lookup, str(crosswalk))
            inventory = execution_context.default_paths(survey)["crosswalks"]
            inventory.parent.mkdir(parents=True, exist_ok=True)
            inventory.write_text(json.dumps({"crosswalks": [{"dataset": "lookup.dta"}]}))
            context = execution_context.load(survey)
            block = 'merge m:1 raw using "lookup.dta", keep(master match) nogen\ngen coded = mapped'
            candidate = cards()[0]
            candidate["logic"]["stata_block"] = block
            candidate["transforms"] = [{"type": "lookup", "detail": {
                "from": "raw", "to": "mapped", "crosswalk": "lookup.dta",
                "unmatched": {"codes": 0, "rows": 0}}}]
            ran = engine.execute(frame(), block, using={"lookup.dta": lookup})
            candidate["numbers"] = engine.card_numbers(candidate, ran["frame"], source_frame=frame())
            candidate["display_case"] = card_mod.display_case(candidate)
            execution_fixtures.bind_card(candidate, context)
            result = fidelity.run_fidelity([candidate], survey, section="labor",
                stata_exe=STATA, confirm=lambda _: True, say=lambda _: None)
            self.assertEqual("ok", result["status"], result)
            self.assertEqual({"coded": True}, result["verdicts"], result)


if __name__ == "__main__":
    unittest.main()
