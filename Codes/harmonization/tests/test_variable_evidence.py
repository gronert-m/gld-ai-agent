"""Integration regressions for measured evidence and retained warning/history."""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
for part in (HERE, HERE.parent, HERE.parents[1] / 'assembly', HERE.parents[1] / 'readiness'):
    sys.path.insert(0, str(part))
import brief
import fidelity
import evidence
import engine
import key_tools
import revisions
import variable_agent as va
import variable_contract as vc
import varagent_fakes as fakes
import varagent_fixtures as fx


class AgeBandEvidence(unittest.TestCase):
    def transform(self):
        return {"type": "imputation", "detail": {
            "source": "age_band",
            "brackets": {"1": [0, 4], "2": [25, 34],
                         "3": [85, None]},
            "point": "midpoint", "rounding": "floor_if_fractional",
            "top_factor": 1,
            "assumption": "lower integer median and open lower bound",
        }}

    def test_final_age_values_match_the_declared_band_rule(self):
        frame = pd.DataFrame({"age_band": [1, 2, 3],
                              "age": [2.0, 29.0, 85.0]})
        measured = evidence._imputation(
            self.transform(),
            {"variable": "age", "logic": {"stata_block": ""},
             "mapping": {"sources": [{"variable": "age_band"}]}},
            frame,
            {"age_band": {1: "0-4", 2: "25-34",
                          3: "85 years and older"}}, {})
        self.assertAlmostEqual(measured["midpoint"], (2 + 29 + 85) / 3)
        self.assertEqual(measured["top_bracket"]["factor"], 1)

    def test_an_observed_declared_band_cannot_be_left_missing(self):
        frame = pd.DataFrame({"age_band": [1, 2, 3],
                              "age": [2.0, 29.0, float("nan")]})
        with self.assertRaisesRegex(ValueError, "leaves an observed"):
            evidence._imputation(
                self.transform(),
                {"variable": "age", "logic": {"stata_block": ""},
                 "mapping": {"sources": [{"variable": "age_band"}]}},
                frame,
                {"age_band": {1: "0-4", 2: "25-34", 3: "85+"}}, {})

    def test_an_observed_open_band_cannot_be_omitted_from_the_declaration(self):
        transform = self.transform()
        del transform["detail"]["brackets"]["3"]
        frame = pd.DataFrame({"age_band": [1, 2, 3],
                              "age": [2.0, 29.0, float("nan")]})
        with self.assertRaisesRegex(ValueError,
                                    "observed source interval.*3"):
            evidence._imputation(
                transform,
                {"variable": "age", "logic": {"stata_block": "",
                                                "missing_tokens": []},
                 "mapping": {"sources": [{"variable": "age_band"}]}},
                frame,
                {"age_band": {1: "0-4", 2: "25-34",
                              3: "85 years and older"}}, {})

    def test_a_true_missing_token_need_not_be_declared_as_a_band(self):
        frame = pd.DataFrame({"age_band": [1, 2, 3, 99],
                              "age": [2.0, 29.0, 85.0, float("nan")]})
        measured = evidence._imputation(
            self.transform(),
            {"variable": "age", "logic": {"stata_block": "",
                                            "missing_tokens": [99]},
             "mapping": {"sources": [{"variable": "age_band"}]}},
            frame,
            {"age_band": {1: "0-4", 2: "25-34",
                          3: "85 years and older", 99: "No response"}}, {})
        self.assertEqual(measured["rows"], 3)

    def test_imputation_source_must_be_a_grounded_mapping_source(self):
        frame = pd.DataFrame({"age_band": [1], "age": [2.0]})
        with self.assertRaisesRegex(ValueError, "grounded mapping"):
            evidence._imputation(
                self.transform(),
                {"variable": "age", "logic": {"stata_block": ""},
                 "mapping": {"sources": [{"variable": "other"}]}},
                frame, {"age_band": {1: "0-4"}}, {})

    @staticmethod
    def string_transform():
        return {"type": "imputation", "detail": {
            "source": "age_band",
            "brackets": {"0-4": [0, 4], "25-34": [25, 34],
                         "85+": [85, None]},
            "point": "midpoint", "rounding": "floor_if_fractional",
            "top_factor": 1,
            "assumption": "lower integer median and open upper lower bound",
        }}

    @staticmethod
    def string_options():
        return {"age_band": [
            {"code": "0-4", "label": "0 to 4 years"},
            {"code": "25-34", "label": "25 to 34 years"},
            {"code": "85+", "label": "85 years and older"},
            {"code": "DK", "label": "Don't know"},
        ]}

    def test_string_coded_age_bands_use_the_binding_values(self):
        source = pd.DataFrame({
            "age_band": ["0-4", "25-34", "85+", "DK"],
            "weight": [1.0, 1.0, 2.0, 5.0],
        })
        block = ("gen age = .\n"
                 'replace age = 2 if age_band == "0-4"\n'
                 'replace age = 29 if age_band == "25-34"\n'
                 'replace age = 85 if age_band == "85+"')
        frame = engine.execute(source, block)["frame"]
        transform = self.string_transform()
        transform["detail"]["weight"] = "weight"
        measured = evidence._imputation(
            transform,
            {"variable": "age", "logic": {"stata_block": block},
             "mapping": {"sources": [{"variable": "age_band"}]}},
            frame, {}, self.string_options())
        self.assertEqual(measured["rows"], 3)
        self.assertAlmostEqual(measured["midpoint"], (2 + 29 + 2 * 85) / 4)
        self.assertAlmostEqual(measured["top_bracket"]["share"], 0.5)
        self.assertEqual(measured["top_bracket"]["factor"], 1)

    def test_string_band_requires_external_printed_grounding(self):
        frame = pd.DataFrame({"age_band": ["25-34"], "age": [29.0]})
        transform = self.string_transform()
        transform["detail"]["brackets"] = {"25-34": [25, 34]}
        with self.assertRaisesRegex(ValueError, "cannot verify bracket"):
            evidence._imputation(
                transform,
                {"variable": "age", "logic": {"stata_block": ""},
                 "mapping": {"sources": [{"variable": "age_band"}]}},
                frame, {}, {})

    def test_undeclared_observed_string_band_is_refused(self):
        frame = pd.DataFrame({
            "age_band": ["0-4", "25-34", "85+"],
            "age": [2.0, 29.0, float("nan")],
        })
        transform = self.string_transform()
        del transform["detail"]["brackets"]["85+"]
        with self.assertRaisesRegex(ValueError, "observed source interval.*85"):
            evidence._imputation(
                transform,
                {"variable": "age", "logic": {"stata_block": ""},
                 "mapping": {"sources": [{"variable": "age_band"}]}},
                frame, {}, self.string_options())


class BindingSourceOutput(unittest.TestCase):
    """The final values must honor the selected source, not just cite it."""

    @classmethod
    def setUpClass(cls):
        page = HERE.parents[2] / "Environment Prepping" / "GLD Schema" \
            / "DEM" / "VAR-age.md"
        cls.contract = vc.compile_page(page, source_name="DEM/VAR-age.md")

    @staticmethod
    def classification(option, variable, *, captured):
        earlier = {
            "exact_age_years": [],
            "age_band_years": [
                {"option": "exact_age_years", "status": "unavailable",
                 "searched": ["inventory"], "why": "No exact age."},
                {"option": "age_from_dates", "status": "unavailable",
                 "searched": ["inventory"], "why": "No usable dates."},
            ],
        }[option]
        return {
            "variable": "age",
            "facts": {
                "provided_in_data": {"answer": False,
                                     "searched": ["inventory"]},
                "components_in_data": {"answer": True,
                                       "variables": [variable]},
                "asked_in_questionnaire": {"answer": True,
                                             "question": "AGE_Q"},
                "captured_exactly": {"answer": captured,
                                     **({"variable": variable} if captured else
                                        {"why": "Only bands exist."})},
                "twins": {"answer": False},
                "constant_from_identity": {"answer": False},
            },
            "expected_transforms": ([] if captured else
                                      [{"type": "imputation",
                                        "why": "Only bands exist."}]),
            "contract_source": {"option": option,
                                "variables": [variable],
                                "higher_priority": earlier},
        }

    def test_exact_source_cannot_be_changed_after_it_is_cited(self):
        classification = self.classification(
            "exact_age_years", "raw_age", captured=True)
        answer = {
            "variable": "age", "transforms": [],
            "mapping": {"sources": [{"variable": "raw_age"}]},
            "logic": {"stata_block": "gen age = raw_age + 10",
                      "missing_tokens": []},
        }
        frame = pd.DataFrame({"raw_age": [20.0, float("nan")],
                              "age": [30.0, float("nan")]})
        with self.assertRaisesRegex(
                vc.ContractError, "exact-source output.*differs on 1 row"):
            vc.validate_source_output(
                self.contract, classification, answer, frame)

    def test_exact_source_missingness_is_preserved(self):
        classification = self.classification(
            "exact_age_years", "raw_age", captured=True)
        answer = {
            "variable": "age", "transforms": [],
            "mapping": {"sources": [{"variable": "raw_age"}]},
            "logic": {"stata_block": "gen age = raw_age",
                      "missing_tokens": []},
        }
        frame = pd.DataFrame({"raw_age": [20.0, float("nan")],
                              "age": [float("nan"), 99.0]})
        with self.assertRaisesRegex(
                vc.ContractError, "exact-source output.*differs on 2 row"):
            vc.validate_source_output(
                self.contract, classification, answer, frame)

    def test_declared_numeric_missing_code_must_become_missing(self):
        classification = self.classification(
            "exact_age_years", "raw_age", captured=True)
        answer = {
            "variable": "age", "transforms": [],
            "mapping": {"sources": [{"variable": "raw_age"}]},
            "logic": {"stata_block": (
                "gen age = raw_age\nreplace age = . if raw_age == 99"),
                "missing_tokens": [99]},
        }
        frame = pd.DataFrame({"raw_age": [20.0, 99.0, float("nan")],
                              "age": [20.0, float("nan"), float("nan")]})
        checks = vc.validate_source_output(
            self.contract, classification, answer, frame)
        self.assertEqual(checks[0]["recoded_missing_rows"], 1)
        missing_review = next(
            row for row in checks
            if row["check"] == "exact_source_missing_tokens")
        self.assertEqual(missing_review["status"], "review_required")
        self.assertEqual(missing_review["declared_tokens"], 1)
        self.assertEqual(missing_review["recoded_missing_rows"], 1)
        self.assertEqual(
            vc.make_receipt(self.contract, checks)["status"],
            "review_required")

        frame["age"] = [20.0, 99.0, float("nan")]
        with self.assertRaisesRegex(
                vc.ContractError, "after applying declared missing tokens"):
            vc.validate_source_output(
                self.contract, classification, answer, frame)

    def test_declared_string_missing_code_is_allowed_but_other_changes_fail(self):
        contract = copy.deepcopy(self.contract)
        contract["output"].update({
            "data_type": "string", "storage_kind": "string",
            "allowed_range": None,
        })
        classification = self.classification(
            "exact_age_years", "raw_age", captured=True)
        answer = {
            "variable": "age", "transforms": [],
            "mapping": {"sources": [{"variable": "raw_age"}]},
            "logic": {"stata_block": (
                'gen age = raw_age\nreplace age = "" if raw_age == "DK"'),
                "missing_tokens": ["DK"]},
        }
        frame = pd.DataFrame({"raw_age": ["20", "DK", None],
                              "age": ["20", "", None]})
        checks = vc.validate_source_output(
            contract, classification, answer, frame)
        self.assertEqual(checks[0]["recoded_missing_rows"], 1)

        frame.loc[0, "age"] = "21"
        with self.assertRaisesRegex(
                vc.ContractError, "after applying declared missing tokens"):
            vc.validate_source_output(
                contract, classification, answer, frame)

    def test_digit_string_exact_age_may_be_normalized_to_numeric(self):
        classification = self.classification(
            "exact_age_years", "raw_age", captured=True)
        answer = {
            "variable": "age", "transforms": [],
            "mapping": {"sources": [{"variable": "raw_age"}]},
            "logic": {"stata_block": "gen double age = real(raw_age)",
                      "missing_tokens": ["DK"]},
        }
        frame = pd.DataFrame({
            "raw_age": ["42", " 042 ", "42.0", "4.2e1", "DK", None],
            "age": [42.0, 42.0, 42.0, 42.0, float("nan"),
                    float("nan")],
        })
        checks = vc.validate_source_output(
            self.contract, classification, answer, frame)
        exact = checks[0]
        self.assertEqual(exact["status"], "pass")
        self.assertEqual(exact["representation_normalized_rows"], 4)
        self.assertEqual(exact["recoded_missing_rows"], 1)
        self.assertEqual(checks[1]["status"], "review_required")

    def test_digit_string_normalization_refuses_double_rounding(self):
        classification = self.classification(
            "exact_age_years", "raw_age", captured=True)
        answer = {
            "variable": "age", "transforms": [],
            "mapping": {"sources": [{"variable": "raw_age"}]},
            "logic": {"stata_block": "gen double age = real(raw_age)",
                      "missing_tokens": []},
        }
        text = "9007199254740993"
        frame = pd.DataFrame({"raw_age": [text],
                              "age": [float(text)]})
        with self.assertRaisesRegex(
                vc.ContractError, "cannot be represented losslessly"):
            vc.validate_source_output(
                self.contract, classification, answer, frame)

    def test_undeclared_or_changed_digit_string_exact_age_is_refused(self):
        classification = self.classification(
            "exact_age_years", "raw_age", captured=True)
        answer = {
            "variable": "age", "transforms": [],
            "mapping": {"sources": [{"variable": "raw_age"}]},
            "logic": {"stata_block": "gen double age = real(raw_age)",
                      "missing_tokens": []},
        }
        invalid = pd.DataFrame({"raw_age": ["42", "DK"],
                                "age": [42.0, float("nan")]})
        with self.assertRaisesRegex(
                vc.ContractError, "1 undeclared nonnumeric row"):
            vc.validate_source_output(
                self.contract, classification, answer, invalid)

        changed = pd.DataFrame({"raw_age": ["42", "17"],
                                "age": [43.0, 17.0]})
        with self.assertRaisesRegex(
                vc.ContractError, "exact-source output.*differs on 1 row"):
            vc.validate_source_output(
                self.contract, classification, answer, changed)

    def test_interval_helper_cannot_hide_a_changed_final_age(self):
        classification = self.classification(
            "age_band_years", "age_band", captured=False)
        answer = {
            "variable": "age",
            "transforms": [{"type": "imputation", "detail": {
                "source": "age_band", "output": "age_imp",
                "brackets": {"1": [0, 4]}, "point": "midpoint",
                "rounding": "floor_if_fractional", "top_factor": 1,
                "assumption": "Use the declared age-band rule."}}],
            "mapping": {"sources": [{"variable": "age_band"}]},
            "logic": {"stata_block": (
                "gen age_imp = .\n"
                "replace age_imp = 2 if age_band == 1\n"
                "gen age = age_imp\n"
                "replace age = 99 if age_band == 98")},
        }
        frame = pd.DataFrame({"age_band": [1.0, 98.0],
                              "age_imp": [2.0, float("nan")],
                              "age": [2.0, 99.0]})
        with self.assertRaisesRegex(
                vc.ContractError, "interval-only output.*differs on 1 row"):
            vc.validate_source_output(
                self.contract, classification, answer, frame)
        frame["age"] = frame["age_imp"]
        checks = vc.validate_source_output(
            self.contract, classification, answer, frame)
        self.assertEqual(checks[0]["check"], "interval_output_identity")
        self.assertEqual(checks[0]["status"], "pass")


class MeasuredEvidence(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.paths = fx.write_survey(Path(self.tmp.name))
        self.reader = key_tools.DatasetReader(self.paths['data_dir'])

    def session(self, variable='wage'):
        pack = brief.build_brief(variable, self.paths)
        return va.VariableSession(pack, self.reader, question_index=fx.QUESTION_INDEX)

    def accepted(self, session, answer):
        result = json.loads(session.submit_coding(answer))
        self.assertTrue(result['accepted'])
        return session.card

    def test_warning_survives_without_claiming_checker_has_run(self):
        session = self.session()
        session.submit_classification(fakes.wage_facts())
        answer = fakes.wage_answer()
        note = {'about':'reference period','reason':'Questionnaire and raw label disagree.'}
        answer['flag_reasons'] = [note]
        card = self.accepted(session, answer)
        self.assertEqual(card['agent_flags'], [note])
        self.assertEqual(card['checker']['verdict'], 'not_run')
        self.assertEqual(card['provenance']['submitted_answer']['flag_reasons'], [note])

    def test_irrelevant_perfect_comparison_cannot_certify_b1(self):
        session = self.session('empstat')
        session.submit_classification(fakes.empstat_facts())
        session.try_block(fakes.EMPSTAT_BLOCK)
        session.crosstab('work1','work1')
        card = self.accepted(session, fakes.empstat_answer(1.0))
        self.assertEqual(card['case_evidence']['comparison']['agreement_share'], .95)
        self.assertEqual(card['provenance']['evidence']['comparison']['different_rows'], 3)
        self.assertEqual(card['provenance']['evidence']['comparison']['left'], 'emp_nso')

    def test_final_block_invalidates_trial_agreement(self):
        session = self.session('empstat')
        session.submit_classification(fakes.empstat_facts())
        session.try_block(fakes.EMPSTAT_BLOCK)
        session.crosstab('emp_nso','empstat')
        answer = fakes.empstat_answer(.95)
        answer['logic']['stata_block'] = 'gen empstat = 3 - work1'
        card = self.accepted(session, answer)
        self.assertEqual(card['case_evidence']['comparison']['agreement_share'], .05)

    def test_rebuild_must_use_components_not_copy_provided(self):
        session = self.session('empstat')
        session.submit_classification(fakes.empstat_facts())
        answer = fakes.empstat_answer(1.0)
        answer['logic']['stata_block'] = 'gen empstat = emp_nso'
        self.assertIn('independently', session.submit_coding(answer))
        self.assertIsNone(session.card)

    def test_sensitivity_and_top_share_are_computed_from_coded_rows(self):
        session = self.session()
        session.submit_classification(fakes.wage_facts())
        answer = fakes.wage_answer()
        detail = answer['transforms'][0]['detail']
        detail['sensitivity'] = {'statistic':'mean','lower':999999,'midpoint':999999,'upper':999999}
        detail['top_bracket'] = {'rule':'invented','share':'0%'}
        card = self.accepted(session, answer)
        measured = card['transforms'][0]['detail']
        self.assertAlmostEqual(measured['sensitivity']['lower'], (20+100+750)/3)
        self.assertAlmostEqual(measured['sensitivity']['midpoint'], (60+300+750)/3)
        self.assertAlmostEqual(measured['sensitivity']['upper'], (100+500+750)/3)
        self.assertEqual(measured['top_bracket']['share'], '33.3333%')
        self.assertEqual(answer['transforms'][0]['detail']['sensitivity']['lower'],999999)

    def test_declared_imputation_must_match_actual_final_block(self):
        session = self.session()
        session.submit_classification(fakes.wage_facts())
        answer = fakes.wage_answer(fakes.WAGE_BLOCK.replace('= 750', '= 999'))
        self.assertIn('does not implement',session.submit_coding(answer))

    def test_unused_imputed_helper_cannot_certify_unrelated_final_output(self):
        session = self.session()
        session.submit_classification(fakes.wage_facts())
        answer = fakes.wage_answer(fakes.WAGE_BLOCK.replace('wage', 'helper') + '\ngen wage = 999')
        answer['transforms'][0]['detail']['output'] = 'helper'
        self.assertIn('must feed', session.submit_coding(answer))
        self.assertIsNone(session.card)

    def test_invented_bounds_with_same_midpoint_are_rejected(self):
        session = self.session()
        session.submit_classification(fakes.wage_facts())
        answer = fakes.wage_answer()
        answer['transforms'][0]['detail']['brackets']['1'] = [50, 70]
        self.assertIn('printed source bounds', session.submit_coding(answer))
        self.assertIsNone(session.card)

    def test_open_bracket_cannot_impute_below_its_printed_minimum(self):
        session = self.session()
        session.submit_classification(fakes.wage_facts())
        answer = fakes.wage_answer(fakes.WAGE_BLOCK.replace('= 750', '= 250'))
        answer['transforms'][0]['detail']['top_factor'] = .5
        self.assertIn('at least its printed lower bound', session.submit_coding(answer))
        self.assertIsNone(session.card)

    def test_intermediate_sensitivity_is_identified_before_later_transforms(self):
        session = self.session()
        facts = fakes.wage_facts()
        facts['expected_transforms'].append({'type': 'arithmetic', 'why': 'Convert weekly to annual.'})
        session.submit_classification(facts)
        answer = fakes.wage_answer(fakes.WAGE_BLOCK.replace('wage', 'weekly') + '\ngen wage = weekly * 52')
        answer['transforms'][0]['detail']['output'] = 'weekly'
        answer['transforms'].append({'type': 'arithmetic', 'detail': {'formula': 'weekly * 52'}})
        for row in answer['logic']['response_map']:
            row['gld'] *= 52
        card = self.accepted(session, answer)
        sensitivity = card['transforms'][0]['detail']['sensitivity']
        self.assertEqual(sensitivity['statistic'], 'mean of weekly, before later transforms')
        self.assertEqual(sensitivity['midpoint'], 370)
        self.assertEqual(card['numbers']['engine']['mean'], 19240)

    def test_midpoint_cannot_hide_its_assumption(self):
        session = self.session()
        facts = fakes.wage_facts(); facts['expected_transforms'] = []
        session.submit_classification(facts)
        answer = fakes.wage_answer(); answer['transforms'] = []
        self.assertIn('declare an imputation', session.submit_coding(answer))

    def test_failed_retry_retires_card_but_preserves_approved_history(self):
        session = self.session()
        good = va.run_variable_agent(session.brief,self.reader,fakes.HappyA(session),
                                     session=session,cards_dir=self.paths['cards_dir'])
        old = good['card']
        old['review'].update(state='approved',approved_by='reviewer',approved_at='2026-09-22')
        fidelity.save_card(old,self.paths['cards_dir'])
        session = self.session()
        failed = va.run_variable_agent(session.brief,self.reader,fakes.Boom(session),
                                       session=session,cards_dir=self.paths['cards_dir'])
        self.assertEqual(failed['status'],'agent_failed')
        self.assertEqual(fidelity.load_cards(self.paths['cards_dir']), [])
        history = list((Path(self.paths['cards_dir']).parent/'revisions'/'wage').rglob('card.json'))
        self.assertTrue(any(json.loads(p.read_text()).get('review',{}).get('state')=='approved' for p in history))
        self.assertEqual(revisions.current_status(self.paths['cards_dir'],'wage')['status'],'failed')


class OtherDuties(unittest.TestCase):
    def test_twins_winner_must_be_used_by_final_code(self):
        import pandas as pd
        raw = pd.DataFrame({'preferred': [1, 2], 'other': [2, 2]})
        answer = {'variable': 'target', 'case_evidence': {'twins': {
            'candidates': [{'variable': 'preferred'}, {'variable': 'other'}],
            'winner': 'preferred'}}, 'logic': {'stata_block': 'gen target = other'}}
        frame = engine.execute(raw, answer['logic']['stata_block'])['frame']
        with self.assertRaisesRegex(ValueError, 'declared twins winner'):
            evidence.measure(answer, 'I', frame, raw, {'twins': {'variables': ['preferred', 'other']}})
        answer['logic']['stata_block'] = 'gen target = preferred'
        frame = engine.execute(raw, answer['logic']['stata_block'])['frame']
        measured, _ = evidence.measure(answer, 'I', frame, raw, {'twins': {'variables': ['preferred', 'other']}})
        self.assertEqual(measured['case_evidence']['twins']['disagreement_share'], .5)

    def test_lookup_reports_actual_final_disposition_of_unmatched_rows(self):
        import pandas as pd
        raw = pd.DataFrame({'code': [1, 2, 2]})
        crosswalk = pd.DataFrame({'code': [1], 'mapped': [10]})
        block = ('merge m:1 code using "cw.dta", keep(master match)\n'
                 'gen target = mapped\nreplace target = 99 if mapped == .')
        answer = {'variable': 'target', 'case_evidence': {}, 'logic': {'stata_block': block},
                  'transforms': [{'type': 'lookup', 'detail': {'crosswalk': 'cw.dta'}}]}
        inventory = ['cw.dta']
        using = lambda name: crosswalk
        frame = engine.execute(raw, block, using=using, inventory=inventory)['frame']
        measured, _ = evidence.measure(answer, 'A', frame, raw, {}, using=using, inventory=inventory)
        counts = measured['transforms'][0]['detail']['unmatched']
        # Changed assertion: the unmatched keys are now counted AND
        # listed (owner ruling), and the disposition is the one word
        # the approved screen shows.
        self.assertEqual(counts, {'codes': 1, 'rows': 2, 'to': 'nonmissing',
                                  'listed': ['2'], 'unlisted': 0})

    def test_lookup_lists_the_unmatched_keys_capped_at_the_enumeration_cap(self):
        import pandas as pd
        import enumeration
        cap = enumeration.MAX_ENUMERATED_VALUES
        raw = pd.DataFrame({'code': list(range(1, cap + 3))})
        crosswalk = pd.DataFrame({'code': [1], 'mapped': [10]})
        block = ('merge m:1 code using "cw.dta", keep(master match)\n'
                 'gen target = mapped')
        answer = {'variable': 'target', 'case_evidence': {}, 'logic': {'stata_block': block},
                  'transforms': [{'type': 'lookup', 'detail': {'crosswalk': 'cw.dta'}}]}
        using = lambda name: crosswalk
        frame = engine.execute(raw, block, using=using, inventory=['cw.dta'])['frame']
        measured, _ = evidence.measure(answer, 'A', frame, raw, {}, using=using, inventory=['cw.dta'])
        counts = measured['transforms'][0]['detail']['unmatched']
        self.assertEqual(counts['codes'], cap + 1)
        self.assertEqual(counts['to'], 'missing')
        self.assertEqual(len(counts['listed']), cap)
        self.assertEqual(counts['unlisted'], 1)
        self.assertIn('2', counts['listed'])


if __name__ == '__main__':
    unittest.main()
