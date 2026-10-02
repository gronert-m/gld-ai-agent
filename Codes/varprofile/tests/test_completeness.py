"""Tests for the variable profile completeness check. No model, no network."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import completeness
import label_sources


class FakeMeta:
    """The two metadata attributes the profiler reads, nothing else."""

    def __init__(self, column_names_to_labels=None, variable_value_labels=None):
        self.column_names_to_labels = column_names_to_labels or {}
        self.variable_value_labels = variable_value_labels or {}


class TestLabelHarvest(unittest.TestCase):
    def parse(self, text: str) -> label_sources.Harvest:
        h = label_sources.Harvest()
        label_sources.parse_text(text, "t.do", h)
        return h

    def test_do_file_forms_and_comments(self):
        h = self.parse('''
* label variable commented "never harvested"
// lab var also_commented "never"
label variable income "Monthly income"
lab var sex "Sex of respondent"
label define sexlbl 1 "Male" 2 "Female"
lab def sexlbl 9 "Refused", add
label values sex sexlbl
/* block comment
label var blocked "no" */
''')
        self.assertEqual(h.variable_labels,
                         {"income": "Monthly income", "sex": "Sex of respondent"})
        self.assertEqual(h.value_labels_for("sex"),
                         {1: "Male", 2: "Female", 9: "Refused"})
        self.assertNotIn("commented", h.variable_labels)
        self.assertNotIn("also_commented", h.variable_labels)
        self.assertNotIn("blocked", h.variable_labels)

    def test_dct_dictionary(self):
        h = label_sources.Harvest()
        label_sources.parse_dct('''
dictionary using raw.txt {
  _column(1)  int   id   %4f  "Household ID"
  _column(5)  byte  sex  %1f  "Sex of respondent"
}
''', "layout.dct", h)
        self.assertEqual(h.variable_labels["id"], "Household ID")
        self.assertEqual(h.variable_labels["sex"], "Sex of respondent")
        self.assertEqual(h.provenance["var:id"], "layout.dct")

    def test_dct_optional_type_and_value_label_clause(self):
        h = label_sources.Harvest()
        label_sources.parse_dct(
            '  _column(9)  region:reglbl  %2f  "Region of residence"\n'
            '  wave %1f "Survey wave"\n', "layout.dct", h)
        self.assertEqual(h.variable_labels["region"], "Region of residence")
        self.assertEqual(h.variable_labels["wave"], "Survey wave")
        self.assertEqual(h.variable_to_set["region"], "reglbl")

    def test_harvest_folder_reads_only_command_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.do").write_text('label var x "From a do file"')
            (root / "b.dct").write_text('  int y %2f "From a dct"')
            (root / "notes.txt").write_text('label var z "must be ignored"')
            harvest, read = label_sources.harvest_folder(root)
            self.assertEqual(harvest.variable_labels["x"], "From a do file")
            self.assertEqual(harvest.variable_labels["y"], "From a dct")
            self.assertNotIn("z", harvest.variable_labels)
            self.assertEqual(sorted(read), ["a.do", "b.dct"])

    def test_continuation_lines_are_joined(self):
        # /// is the normal GLD style for long code lists; every pair after
        # the first physical line used to be dropped.
        h = self.parse('label define reg 1 "North" ///\n'
                       '2 "South" ///  a trailing comment\n'
                       '3 "East"\n'
                       'label values region reg')
        self.assertEqual(h.value_labels_for("region"),
                         {1: "North", 2: "South", 3: "East"})

    def test_dangling_define_does_not_swallow_the_next_line(self):
        h = self.parse('label define industry\nrecode x 1 "one"')
        self.assertEqual(h.value_label_sets, {})

    def test_delimit_semicolon_blocks(self):
        h = self.parse('#delimit ;\n'
                       'label define s\n 1 "Male"\n 2 "Female" ;\n'
                       'label values sex s ;\n'
                       '#delimit cr\n'
                       'label values region s')
        self.assertEqual(h.value_label_sets["s"], {1: "Male", 2: "Female"})
        self.assertEqual(h.variable_to_set,
                         {"sex": "s", "region": "s"})

    def test_label_values_with_a_trailing_option(self):
        h = self.parse('label define s 1 "M"\nlabel values sex s, nofix')
        self.assertEqual(h.variable_to_set["sex"], "s")

    def test_compound_quotes(self):
        # `"..."' legally contains plain quotes; the old parser fabricated a
        # pair from the digits inside the text and lost the variable label.
        h = self.parse(
            'label define wt 1 `"He weighs 80 "kilos" or more"\' 2 "Female"\n'
            'label variable v1 `"Income "net" of taxes"\'')
        self.assertEqual(h.value_label_sets["wt"],
                         {1: 'He weighs 80 "kilos" or more', 2: "Female"})
        self.assertEqual(h.variable_labels["v1"], 'Income "net" of taxes')

    def test_replace_resets_and_drop_removes(self):
        h = self.parse('label define ed 1 "Primary" 2 "Secondary"\n'
                       'label define ed 1 "None", replace\n'
                       'label define emp 1 "Working"\n'
                       'label drop emp')
        self.assertEqual(h.value_label_sets["ed"], {1: "None"})
        self.assertNotIn("emp", h.value_label_sets)

    def test_ranges_and_wildcards_resolve_against_columns(self):
        h = self.parse('label define yesno 1 "Yes" 0 "No"\n'
                       'label values q01-q03 yesno\n'
                       'label values r* yesno')
        resolved = h.resolve_attachments(
            ["q01", "q02", "q03", "r1", "r2", "sex"])
        self.assertEqual(resolved, {"q01": "yesno", "q02": "yesno",
                                    "q03": "yesno", "r1": "yesno",
                                    "r2": "yesno"})

    def test_bare_delimit_keeps_the_current_mode(self):
        # Stata keeps the delimiter when #delimit has no argument.
        h = self.parse('#delimit ;\n#delimit\n'
                       'label define s 1 "One" ;\nlabel values sex s ;')
        self.assertEqual(h.variable_to_set["sex"], "s")

    def test_a_string_spans_lines_in_semicolon_mode(self):
        # In ; mode a newline is a blank, even inside a string; the rest of
        # the file must survive, including the return to cr mode.
        h = self.parse('#delimit ;\n'
                       'label variable sex "a label\nsplit over two lines" ;\n'
                       'label define ok 1 "One" 2 "Two" ;\n'
                       '#delimit cr\n'
                       'label variable age "Age in years"')
        self.assertEqual(h.variable_labels["sex"],
                         "a label split over two lines")
        self.assertEqual(h.value_label_sets["ok"], {1: "One", 2: "Two"})
        self.assertEqual(h.variable_labels["age"], "Age in years")

    def test_an_unterminated_quote_recovers_like_stata(self):
        # Stata ends the string and the command at the line end; the next
        # line must run normally and nothing may be fabricated.
        h = self.parse('label variable x "broken\n'
                       'label variable y "Good label"')
        self.assertEqual(h.variable_labels,
                         {"x": "broken", "y": "Good label"})
        h = self.parse('label variable x "part one\npart two"')
        self.assertEqual(h.variable_labels, {"x": "part one"})

    def test_star_comment_quirks_match_stata(self):
        # A quoted ; does not end a ;-mode star comment.
        h = self.parse('#delimit ;\n'
                       '* a comment "with ; inside quotes" and more ;\n'
                       'label define s 1 "Male" 2 "Female" ;\n'
                       'label values sex s ;')
        self.assertEqual(h.value_label_sets["s"], {1: "Male", 2: "Female"})
        self.assertEqual(h.variable_to_set["sex"], "s")
        # A /* inside a star comment opens a real block comment.
        h = self.parse('* a comment /*\nlabel define fab 1 "Fabricated"\n*/\n'
                       'label variable real "Live"')
        self.assertEqual(h.value_label_sets, {})
        self.assertEqual(h.variable_labels, {"real": "Live"})
        # A trailing /// continues the comment onto the next line.
        h = self.parse('* a comment ///\nlabel define cont 1 "Commented out"\n'
                       'label variable real "Live"')
        self.assertEqual(h.value_label_sets, {})
        self.assertEqual(h.variable_labels, {"real": "Live"})

    def test_unquoted_single_word_labels(self):
        h = self.parse('label variable age Age\nlabel define yn 1 Yes 0 No')
        self.assertEqual(h.variable_labels["age"], "Age")
        self.assertEqual(h.value_label_sets["yn"], {1: "Yes", 0: "No"})

    def test_quietly_and_capture_prefixes_are_stripped(self):
        h = self.parse('quietly label define s 1 "One"\n'
                       'cap noi label values sex s\n'
                       'quietly:label variable y "nospace"')
        self.assertEqual(h.variable_to_set["sex"], "s")
        self.assertEqual(h.variable_labels["y"], "nospace")

    def test_no_pair_is_fabricated_from_a_decimal_value(self):
        # Stata rejects 'label define frac 2.5 "Half"' with r(198); the
        # parser must not harvest {5: "Half"} out of the 2.5.
        h = self.parse('label define frac 2.5 "Half"')
        self.assertEqual(h.value_label_sets, {})

    def test_pairs_abutting_quotes_are_kept(self):
        # Stata treats a quote as a token boundary, so no space is needed
        # around a quoted label.
        h = self.parse('label define adj 1 "a"2 "b"\n'
                       'label define ns 1"a" 2 "b"')
        self.assertEqual(h.value_label_sets["adj"], {1: "a", 2: "b"})
        self.assertEqual(h.value_label_sets["ns"], {1: "a", 2: "b"})

    def test_an_invalid_token_voids_the_whole_define(self):
        # Stata validates the body as one unit and defines nothing on any
        # bad token (r(198)); a partial harvest would fabricate a set.
        for body in ('1 "a" junk"', '1 "a" 2', '1 2 "Two"', '1 -abc'):
            h = self.parse(f"label define bad {body}")
            self.assertEqual(h.value_label_sets, {}, body)
        # An extended-missing pair is legal Stata: consumed, not carried,
        # and it must not void the integer pairs around it.
        h = self.parse('label define ok .a "Not applicable" 1 "Yes"')
        self.assertEqual(h.value_label_sets["ok"], {1: "Yes"})

    def test_an_unterminated_string_at_end_of_file_recovers(self):
        # No trailing newline: Stata closes the string at the end of the
        # file exactly as at the end of a line.
        h = self.parse('label define s 1 "unclosed')
        self.assertEqual(h.value_label_sets["s"], {1: "unclosed"})
        h = self.parse('label variable x "unclosed')
        self.assertEqual(h.variable_labels["x"], "unclosed")

    def test_the_checks_own_proposal_is_never_harvested(self):
        # A second run must not read run one's apply_labels_PROPOSED.do
        # back in as an exact source.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "variable_completeness").mkdir()
            (root / "variable_completeness" / "old.do").write_text(
                'label var a "from a report folder"')
            (root / "apply_labels_PROPOSED.do").write_text(
                'label var b "from a proposal"')
            (root / "prep.do").write_text('label var c "real"')
            harvest, read = label_sources.harvest_folder(root)
            self.assertEqual(read, ["prep.do"])
            self.assertEqual(harvest.variable_labels, {"c": "real"})

    def test_prep_outputs_and_model_proposals_are_never_harvested(self):
        # harmonization-prep writes the labels a person accepted, model
        # proposals among them, into Work/harmonization-prep. A second run
        # must not read them back in as exact sources.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prep = root / "GEO_V01_M_V01_A_GLD" / "Work" / "harmonization-prep"
            (prep / "labels").mkdir(parents=True)
            (prep / "labels" / "variable_labels.do").write_text(
                'label var a "accepted in prep"')
            (prep / "assembly.do").write_text('label var b "prep output"')
            (root / "Programs").mkdir()
            (root / "Programs" / "apply_labels_FROM_DOCS_PROPOSED.do").write_text(
                'label var d "a model proposal"')
            (root / "Programs" / "prep.do").write_text('label var c "real"')
            # A person's own folder with the same name, not under Work, is
            # still read.
            (root / "Programs" / "harmonization-prep").mkdir()
            (root / "Programs" / "harmonization-prep" / "own.do").write_text(
                'label var e "a person wrote it"')
            harvest, read = label_sources.harvest_folder(root)
            self.assertEqual(["Programs/harmonization-prep/own.do",
                              "Programs/prep.do"], read)
            self.assertEqual({"c": "real", "e": "a person wrote it"},
                             harvest.variable_labels)

    def test_comment_edge_cases(self):
        h = self.parse('﻿label variable first "On the BOM line"\n'
                       'label variable src "See https://x.org//docs"\n'
                       '/* outer /* nested */ still out */ '
                       'label variable after "Past the block"')
        self.assertEqual(h.variable_labels["first"], "On the BOM line")
        self.assertEqual(h.variable_labels["src"], "See https://x.org//docs")
        self.assertEqual(h.variable_labels["after"], "Past the block")


class TestClassification(unittest.TestCase):
    def profile(self, frame, meta=None):
        records = completeness.profile_variables(frame, meta or FakeMeta())
        return {r.variable: r for r in records}

    def test_identifier_and_weight_names_refuse_the_guess(self):
        # The commit that added the check names this bug; this pins the fix.
        import pandas as pd
        by_name = self.profile(pd.DataFrame({
            "hhid": [1, 1, 2, 2], "wgt": [10, 10, 20, 20],
            "grp": [1, 1, 2, 2]}))
        self.assertFalse(by_name["hhid"].is_categorical)
        self.assertFalse(by_name["hhid"].needs_value_labels)
        self.assertFalse(by_name["wgt"].is_categorical)
        self.assertTrue(by_name["grp"].is_categorical)

    def test_token_matching_is_anchored_like_the_stata_profiler(self):
        self.assertTrue(completeness._looks_code_like("isco_08"))
        self.assertTrue(completeness._looks_code_like("region"))
        self.assertFalse(completeness._looks_code_like("francisco"))
        self.assertTrue(completeness._refuses_value_labels("hh_id"))
        self.assertFalse(completeness._refuses_value_labels("paid"))

    def test_inf_does_not_crash_the_profile(self):
        import pandas as pd
        by_name = self.profile(pd.DataFrame(
            {"x": [1.0, 1.0, 2.0, float("inf")]}))
        record = by_name["x"]
        self.assertEqual(record.observed_values, [1, 2])
        self.assertTrue(record.is_categorical)


def build_survey(tmp: Path, *, label_the_dta: bool = False,
                 with_sibling: bool = True, with_dofile: bool = True) -> Path:
    import pandas as pd
    import pyreadstat

    survey = tmp / "GEO_2024_LFS_V01_M"
    (survey / "Data" / "Original").mkdir(parents=True)
    (survey / "Data" / "Stata").mkdir(parents=True)
    (survey / "Programs").mkdir()
    frame = pd.DataFrame({"id": [1, 2, 3, 4], "sex": [1, 2, 1, 9],
                          "income": [100.5, 200.0, 300.25, 150.0],
                          "region": [1, 1, 2, 2]})
    if with_sibling:
        pyreadstat.write_sav(
            frame, str(survey / "Data" / "Original" / "hh.sav"),
            column_labels=["Household ID", "Sex of respondent",
                           "Monthly income", "Region"],
            variable_value_labels={"sex": {1: "Male", 2: "Female", 9: "Refused"}})
    kwargs = {}
    if label_the_dta:
        # Real labels: a label that only repeats the name ("Sex" for sex)
        # is no label since the rule of 2026-09-19.
        kwargs = {"column_labels": ["Household ID", "Sex of the member",
                                    "Income last month", "Region code"],
                  "variable_value_labels": {"sex": {1: "Male", 2: "Female",
                                                    9: "Refused"},
                                            "region": {1: "Urban", 2: "Rural"}}}
    pyreadstat.write_dta(frame, str(survey / "Data" / "Stata" / "hh.dta"), **kwargs)
    if with_dofile:
        (survey / "Programs" / "prep.do").write_text(
            'label variable region "Region of residence"\n'
            'label define reglbl 1 "Urban" 2 "Rural"\n'
            'label values region reglbl\n')
    return survey


class TestCompleteness(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_gaps_are_found_when_nothing_can_close_them(self):
        survey = build_survey(self.tmp, with_sibling=False, with_dofile=False)
        summary = completeness.check(survey, survey / "Data" / "Stata" / "hh.dta")
        self.assertFalse(summary["complete"])
        self.assertEqual(summary["counts"]["variables"], 4)
        self.assertEqual(summary["counts"]["complete"], 0)
        self.assertEqual(summary["counts"]["unresolved"], 4)
        self.assertEqual(summary["counts"]["closed_by_exact_source"], 0)

    def test_labels_are_recovered_from_the_source_file_and_the_dofile(self):
        survey = build_survey(self.tmp)
        summary = completeness.check(survey, survey / "Data" / "Stata" / "hh.dta")
        self.assertTrue(summary["complete"])
        self.assertEqual(summary["source_file_checked"], "Data/Original/hh.sav")
        self.assertGreaterEqual(summary["counts"]["recovered_from_source_file"], 3)
        by_name = {r["variable"]: r for r in summary["variables"]}
        self.assertEqual(by_name["sex"]["proposed_variable_label"],
                         "Sex of respondent")
        self.assertEqual(by_name["sex"]["proposed_value_labels"]["9"], "Refused")
        # the do-file is the authority for region, not the .sav
        self.assertEqual(by_name["region"]["resolved_from"], "Programs/prep.do")

    def test_an_already_labelled_dataset_is_complete_and_untouched(self):
        survey = build_survey(self.tmp, label_the_dta=True)
        summary = completeness.check(survey, survey / "Data" / "Stata" / "hh.dta")
        self.assertTrue(summary["complete"])
        self.assertEqual(summary["counts"]["closed_by_exact_source"], 0)
        self.assertEqual(summary["counts"]["labelled_in_dataset"], 4)
        by_name = {r["variable"]: r for r in summary["variables"]}
        # an exact source never overwrites what the dataset already says
        self.assertEqual(by_name["sex"]["variable_label"], "Sex of the member")
        self.assertIsNone(by_name["sex"]["proposed_variable_label"])

    def test_partial_value_labels_are_caught(self):
        import pandas as pd
        import pyreadstat

        survey = build_survey(self.tmp, with_sibling=False, with_dofile=False)
        frame = pd.DataFrame({"sex": [1, 2, 9]})
        pyreadstat.write_dta(
            frame, str(survey / "Data" / "Stata" / "partial.dta"),
            column_labels=["Sex of the person"],
            variable_value_labels={"sex": {1: "Male", 2: "Female"}})
        summary = completeness.check(
            survey, survey / "Data" / "Stata" / "partial.dta")
        record = [r for r in summary["variables"] if r["variable"] == "sex"][0]
        self.assertEqual(record["status"], "partial_value_labels")
        self.assertEqual(record["unlabelled_values"], [9])

    def test_candidate_documents_are_offered_only_when_gaps_remain(self):
        survey = build_survey(self.tmp, with_sibling=False, with_dofile=False)
        (survey / "Doc").mkdir()
        (survey / "Doc" / "GEO_2024_LFS_codebook.pdf").write_bytes(b"%PDF")
        (survey / "Doc" / "random_photo.png").write_bytes(b"x")
        summary = completeness.check(survey, survey / "Data" / "Stata" / "hh.dta")
        files = [entry["file"] for entry in summary["candidate_documents"]]
        self.assertTrue(any("codebook" in name for name in files))
        self.assertFalse(any("photo" in name for name in files))

    def test_high_cardinality_mapping_is_recovered_from_the_dofile(self):
        # 250 distinct codes: past the old 200-value collection gate, an
        # exact mapping was never proposed and the gap stayed open.
        import pandas as pd
        import pyreadstat

        survey = build_survey(self.tmp, with_sibling=False, with_dofile=False)
        codes = list(range(1, 251)) * 2
        frame = pd.DataFrame({"industry_code": codes})
        pyreadstat.write_dta(
            frame, str(survey / "Data" / "Stata" / "big.dta"),
            column_labels=["Industry code of the main job"])
        pairs = " ".join(f'{v} "Industry {v}"' for v in range(1, 251))
        (survey / "Programs" / "codes.do").write_text(
            f"label define indlbl {pairs}\n"
            "label values industry_code indlbl\n")
        summary = completeness.check(
            survey, survey / "Data" / "Stata" / "big.dta")
        record = [r for r in summary["variables"]
                  if r["variable"] == "industry_code"][0]
        self.assertEqual(record["status"], "complete")
        self.assertEqual(len(record["proposed_value_labels"]), 250)
        self.assertEqual(record["unlabelled_count"], 250)
        self.assertEqual(len(record["unlabelled_values"]), 50)  # display cap

    def test_partial_coverage_beyond_the_display_cap_stays_open(self):
        # 60 observed codes, labels for the 50 smallest: the old check
        # compared against the capped list and declared the variable
        # complete. It is partial.
        import pandas as pd
        import pyreadstat

        survey = build_survey(self.tmp, with_sibling=False, with_dofile=False)
        frame = pd.DataFrame({"industry_code": list(range(1, 61)) * 2})
        pyreadstat.write_dta(
            frame, str(survey / "Data" / "Stata" / "wide.dta"),
            column_labels=["Industry code of the main job"])
        pairs = " ".join(f'{v} "Industry {v}"' for v in range(1, 51))
        (survey / "Programs" / "codes.do").write_text(
            f"label define indlbl {pairs}\n"
            "label values industry_code indlbl\n")
        summary = completeness.check(
            survey, survey / "Data" / "Stata" / "wide.dta")
        record = [r for r in summary["variables"]
                  if r["variable"] == "industry_code"][0]
        self.assertEqual(record["status"], "partial_value_labels")
        self.assertEqual(record["unlabelled_count"], 60)
        counts = summary["counts"]
        self.assertEqual(counts["closed_by_exact_source"], 0)
        self.assertEqual(counts["partially_recovered"], 1)
        self.assertEqual(counts["unresolved"], 1)

    def test_a_labelled_sibling_beats_an_unlabelled_twin(self):
        # Data/Original/hh.dta sorts before hh.sav; the old first-match pick
        # consulted the unlabelled twin and recovered nothing.
        import pandas as pd
        import pyreadstat

        survey = build_survey(self.tmp)
        frame = pd.DataFrame({"sex": [1, 2, 9]})
        pyreadstat.write_dta(
            frame, str(survey / "Data" / "Original" / "hh.dta"))
        summary = completeness.check(survey, survey / "Data" / "Stata" / "hh.dta")
        self.assertEqual(summary["source_file_checked"], "Data/Original/hh.sav")
        self.assertTrue(summary["complete"])

    def test_the_datasets_own_labels_survive_in_the_proposal(self):
        # The dataset labels 1 and 2; the do-file states different text for
        # them plus the missing 9. The proposal must keep the dataset's own
        # text and only add what is missing.
        import pandas as pd
        import pyreadstat

        survey = build_survey(self.tmp, with_sibling=False, with_dofile=False)
        frame = pd.DataFrame({"sex": [1, 2, 9]})
        pyreadstat.write_dta(
            frame, str(survey / "Data" / "Stata" / "partial.dta"),
            column_labels=["Sex of the person"],
            variable_value_labels={"sex": {1: "Male", 2: "Female"}})
        (survey / "Programs" / "prep.do").write_text(
            'label define sexlbl 1 "HOMBRE" 2 "MUJER" 9 "Refused"\n'
            "label values sex sexlbl\n")
        summary = completeness.check(
            survey, survey / "Data" / "Stata" / "partial.dta")
        record = [r for r in summary["variables"] if r["variable"] == "sex"][0]
        self.assertEqual(record["status"], "complete")
        self.assertEqual(record["proposed_value_labels"],
                         {"1": "Male", "2": "Female", "9": "Refused"})

    def test_counts_separate_closed_from_partially_recovered(self):
        import pandas as pd
        import pyreadstat

        survey = build_survey(self.tmp, with_sibling=False, with_dofile=False)
        frame = pd.DataFrame({"grp": [1, 1, 2, 9]})
        pyreadstat.write_dta(
            frame, str(survey / "Data" / "Stata" / "grp.dta"),
            column_labels=["Group"])
        (survey / "Programs" / "prep.do").write_text(
            'label define grplbl 1 "One"\nlabel values grp grplbl\n')
        summary = completeness.check(
            survey, survey / "Data" / "Stata" / "grp.dta")
        counts = summary["counts"]
        self.assertEqual(counts["closed_by_exact_source"], 0)
        self.assertEqual(counts["partially_recovered"], 1)
        self.assertEqual(counts["unresolved"], 1)
        record = [r for r in summary["variables"] if r["variable"] == "grp"][0]
        self.assertEqual(record["status"], "partial_value_labels")


    def test_a_wildcard_detach_is_honoured_by_check(self):
        import pandas as pd
        import pyreadstat

        survey = build_survey(self.tmp, with_sibling=False, with_dofile=False)
        frame = pd.DataFrame({"sex": [1, 1, 2, 9]})
        pyreadstat.write_dta(
            frame, str(survey / "Data" / "Stata" / "grp.dta"),
            column_labels=["Sex of the person"])
        (survey / "Programs" / "prep.do").write_text(
            'label define s 1 "One" 2 "Two" 9 "Nine"\n'
            "label values se* s\n"
            "label values s* .\n")
        summary = completeness.check(
            survey, survey / "Data" / "Stata" / "grp.dta")
        record = [r for r in summary["variables"] if r["variable"] == "sex"][0]
        self.assertEqual(record["status"], "no_value_labels")
        self.assertEqual(record["proposed_value_labels"], {})

    def test_a_later_sibling_contributes_what_the_first_cannot(self):
        # The best-ranked sibling (the .sav) carries only variable labels;
        # a labelled twin .dta carries the value labels. Both must be
        # consulted, so no candidate with some labels shadows the rest.
        import pandas as pd
        import pyreadstat

        survey = build_survey(self.tmp, with_sibling=False, with_dofile=False)
        frame = pd.DataFrame({"sex": [1, 2, 1, 9]})
        pyreadstat.write_sav(
            frame, str(survey / "Data" / "Original" / "hh.sav"),
            column_labels=["Sex of respondent"])
        pyreadstat.write_dta(
            frame, str(survey / "Data" / "Original" / "hh.dta"),
            variable_value_labels={"sex": {1: "Male", 2: "Female",
                                           9: "Refused"}})
        summary = completeness.check(survey, survey / "Data" / "Stata" / "hh.dta")
        by_name = {r["variable"]: r for r in summary["variables"]}
        record = by_name["sex"]
        self.assertEqual(record["status"], "complete")
        self.assertEqual(record["variable_label_source"], "Data/Original/hh.sav")
        self.assertEqual(record["value_labels_source"], "Data/Original/hh.dta")
        self.assertEqual(summary["source_file_checked"],
                         "Data/Original/hh.sav; Data/Original/hh.dta")


class TestProposedDoFile(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_it_is_a_proposal_written_outside_the_survey(self):
        survey = build_survey(self.tmp)
        dataset = survey / "Data" / "Stata" / "hh.dta"
        summary = completeness.check(survey, dataset)
        out = self.tmp / "reports"
        path = completeness.write_apply_labels_do(summary, dataset, out)
        text = path.read_text()
        self.assertEqual(path.parent, out)
        self.assertFalse((survey / "Programs" / "apply_labels_PROPOSED.do").exists())
        self.assertIn("NOTHING HAS BEEN RUN", text)
        self.assertIn('label variable sex "Sex of respondent"', text)
        self.assertIn("label define sex_lbl", text)
        # it must not save the dataset itself
        self.assertNotIn("\nsave ", text)

    def test_quotes_and_control_characters_cannot_break_the_do_file(self):
        # Declared test change: this used to assert doubled quotes
        # (""hello""), but Stata has no such escape and rejects the line
        # with r(198). A label containing a quote is now written as a
        # compound double-quoted string, which Stata accepts.
        summary = {
            "dataset": "d.dta", "checked_at_utc": "now",
            "variables": [{
                "variable": "x", "resolution_kind": "exact",
                "resolved_from": "a.do",
                "variable_label_source": "a.do",
                "value_labels_source": "a.do",
                "proposed_variable_label": 'He said "hello"\x1b[31m',
                "proposed_value_labels": {"1": 'a "quoted" value'},
            }],
        }
        path = completeness.write_apply_labels_do(
            summary, Path("d.dta"), self.tmp / "out")
        text = path.read_text()
        # The ESC byte is gone so it cannot move the cursor; what remains is
        # inert literal text inside a compound string.
        self.assertIn('label variable x `"He said "hello"[31m"\'', text)
        self.assertNotIn("\x1b", text)
        self.assertNotIn('""hello""', text)
        self.assertIn('1 `"a "quoted" value"\'', text)

    def test_long_variable_labels_are_truncated_to_stata_limit(self):
        long_label = "An extremely long description " * 5   # 150 characters
        summary = {
            "dataset": "d.dta", "checked_at_utc": "now",
            "variables": [{
                "variable": "x", "resolution_kind": "exact",
                "variable_label_source": "a.do",
                "proposed_variable_label": long_label,
            }],
        }
        path = completeness.write_apply_labels_do(
            summary, Path("d.dta"), self.tmp / "out")
        text = path.read_text()
        self.assertIn("truncated to 80", text)
        for line in text.splitlines():
            if line.startswith("label variable x "):
                quoted = line[len('label variable x "'):-1]
                self.assertLessEqual(len(quoted), 80)

    def test_colliding_set_names_stay_unique(self):
        stem = "very_long_variable_name_that_goes"   # 33 chars, same first 28
        summary = {
            "dataset": "d.dta", "checked_at_utc": "now",
            "variables": [
                {"variable": stem + "_a", "resolution_kind": "exact",
                 "value_labels_source": "a.do",
                 "proposed_value_labels": {"1": "One"}},
                {"variable": stem + "_b", "resolution_kind": "exact",
                 "value_labels_source": "a.do",
                 "proposed_value_labels": {"1": "One"}},
            ],
        }
        path = completeness.write_apply_labels_do(
            summary, Path("d.dta"), self.tmp / "out")
        defined = [line.split()[2] for line in path.read_text().splitlines()
                   if line.startswith("label define ")]
        self.assertEqual(len(defined), 2)
        self.assertEqual(len(set(defined)), 2)
        for name in defined:
            self.assertLessEqual(len(name), 32)

    def test_a_sav_dataset_gets_an_import_line_not_use(self):
        summary = {
            "dataset": "d.sav", "checked_at_utc": "now",
            "variables": [{
                "variable": "x", "resolution_kind": "exact",
                "variable_label_source": "a.do",
                "proposed_variable_label": "Some label",
            }],
        }
        path = completeness.write_apply_labels_do(
            summary, Path("/s/d.sav"), self.tmp / "out")
        text = path.read_text()
        self.assertIn('import spss using "/s/d.sav", clear', text)
        self.assertNotIn('use "/s/d.sav"', text)
        self.assertIn('* save "/s/d.dta", replace', text)

    def test_a_label_that_cleans_to_empty_is_not_applied(self):
        # 'label variable x ""' would CLEAR the label; skip it and say so.
        summary = {
            "dataset": "d.dta", "checked_at_utc": "now",
            "variables": [{
                "variable": "x", "resolution_kind": "exact",
                "variable_label_source": "a.do",
                "proposed_variable_label": "$",
            }],
        }
        path = completeness.write_apply_labels_do(
            summary, Path("d.dta"), self.tmp / "out")
        text = path.read_text()
        self.assertNotIn("label variable x", text)
        self.assertIn("nothing is applied", text)

    def test_macro_characters_are_removed_with_a_note(self):
        # Stata expands ` and $ inside both string forms, so they cannot be
        # written literally; the proposal must remove them and say so.
        summary = {
            "dataset": "d.dta", "checked_at_utc": "now",
            "variables": [{
                "variable": "x", "resolution_kind": "exact",
                "variable_label_source": "a.do",
                "proposed_variable_label": "Cost in $US per `unit'",
            }],
        }
        path = completeness.write_apply_labels_do(
            summary, Path("d.dta"), self.tmp / "out")
        text = path.read_text()
        self.assertIn('label variable x "Cost in US per unit\'"', text)
        self.assertIn("dollar sign was removed", text)
        self.assertIn("backtick was removed", text)

    def test_non_integer_dataset_label_keys_are_noted(self):
        import pandas as pd

        frame = pd.DataFrame({"x": [1.0, 2.0]})
        meta = FakeMeta(variable_value_labels={"x": {1.0: "One", "a": "NA"}})
        record = completeness.profile_variables(frame, meta)[0]
        self.assertEqual(record.non_integer_label_keys, ["a"])
        summary = {
            "dataset": "d.dta", "checked_at_utc": "now",
            "variables": [{
                "variable": "x", "resolution_kind": "exact",
                "value_labels_source": "a.do",
                "proposed_value_labels": {"1": "One", "2": "Two"},
                "non_integer_label_keys": ["a"],
            }],
        }
        path = completeness.write_apply_labels_do(
            summary, Path("d.dta"), self.tmp / "out")
        self.assertIn("labels non-integer values [a]", path.read_text())

    def test_no_recoverable_labels_writes_nothing(self):
        summary = {"dataset": "d.dta", "checked_at_utc": "now", "variables": []}
        self.assertIsNone(completeness.write_apply_labels_do(
            summary, Path("d.dta"), self.tmp / "out"))


class TestALabelThatRepeatsTheNameIsNoLabel(unittest.TestCase):
    """The owner's rule of 2026-09-19. A variable label that only repeats
    the variable name is no label. The comparison folds the case and keeps
    only letters and digits (category_labels.is_name_as_label). The label
    check asks for a label for such a variable, as the label gate counts
    it, so the label proposals can fix what stopped the gate."""

    def profile(self, labels):
        import pandas as pd

        frame = pd.DataFrame({"q1_03": list(range(20)),
                              "hhid": list(range(20)),
                              "age": list(range(20, 40))})
        return {record.variable: record for record in
                completeness.profile_variables(frame, FakeMeta(labels))}

    def test_a_label_that_repeats_the_name_needs_a_label(self):
        records = self.profile({"q1_03": "Q1.03", "hhid": " HHID ",
                                "age": "Age of the person"})
        for name, text in (("q1_03", "Q1.03"), ("hhid", "HHID")):
            with self.subTest(variable=name):
                record = records[name]
                self.assertTrue(record.needs_variable_label)
                self.assertEqual(completeness.STATUS_NO_VAR_LABEL,
                                 record.status)
                self.assertIsNone(record.variable_label)
                # The file's own text is kept for the report.
                self.assertEqual(text, record.label_repeats_name)

    def test_a_real_label_is_kept_and_needs_nothing(self):
        records = self.profile({"q1_03": "Q1.03 Age of the member",
                                "hhid": "Household identifier",
                                "age": "Age of the person"})
        for name, text in (("q1_03", "Q1.03 Age of the member"),
                           ("hhid", "Household identifier"),
                           ("age", "Age of the person")):
            with self.subTest(variable=name):
                record = records[name]
                self.assertFalse(record.needs_variable_label)
                self.assertEqual(text, record.variable_label)
                self.assertIsNone(record.label_repeats_name)

    def test_the_check_counts_it_and_the_report_names_the_text(self):
        import pandas as pd
        import pyreadstat

        with tempfile.TemporaryDirectory() as tmp:
            survey = Path(tmp) / "GEO_2024_LFS_V01_M"
            stata = survey / "Data" / "Stata"
            stata.mkdir(parents=True)
            pyreadstat.write_dta(
                pd.DataFrame({"hhid": [1, 2, 3], "sex": [1, 2, 1]}),
                str(stata / "hh.dta"),
                column_labels={"hhid": "HHID", "sex": "Sex of the person"})
            summary = completeness.check(survey, stata / "hh.dta")
            written = completeness.write_reports(summary, Path(tmp) / "out")
            markdown = written["md"].read_text(encoding="utf-8")
        self.assertEqual(1, summary["counts"]["no_variable_label"])
        by_name = {entry["variable"]: entry for entry in summary["variables"]}
        self.assertTrue(by_name["hhid"]["needs_variable_label"])
        self.assertEqual("HHID", by_name["hhid"]["label_repeats_name"])
        self.assertFalse(by_name["sex"]["needs_variable_label"])
        self.assertIn("only repeats the variable name (HHID)", markdown)

    def test_a_source_label_that_repeats_the_name_closes_nothing(self):
        """An exact source that gives the name back describes nothing, as
        a category text that gives its code back describes nothing."""
        records = list(self.profile({"age": "Age of the person"}).values())
        completeness.apply_sibling_source(
            records, FakeMeta({"q1_03": "Q1_03",
                               "hhid": "Household identifier"}),
            "Data/Original/hh.sav")
        by_name = {record.variable: record for record in records}
        self.assertTrue(by_name["q1_03"].needs_variable_label)
        self.assertIsNone(by_name["q1_03"].proposed_variable_label)
        self.assertFalse(by_name["hhid"].needs_variable_label)
        self.assertEqual("Household identifier",
                         by_name["hhid"].proposed_variable_label)


class TestOutputDirs(unittest.TestCase):
    def test_same_stem_datasets_get_separate_report_folders(self):
        survey = Path("/s")
        out = Path("/out")
        a = completeness.output_dir_for(
            survey / "Data" / "Stata" / "hh.dta", survey, out, several=True)
        b = completeness.output_dir_for(
            survey / "Data" / "Stata2" / "hh.dta", survey, out, several=True)
        self.assertNotEqual(a, b)


if __name__ == "__main__":
    unittest.main()


class TestPreUnicodeStataEncoding(unittest.TestCase):
    """A .dta whose header declares UTF-8 while a label holds a byte that is
    not valid UTF-8.

    pyreadstat raises UnicodeDecodeError on it, so the whole completeness
    check used to die on the file rather than report on it. Stata 13 and
    earlier stored strings in the writing machine's code page, and such a
    file keeps those bytes after an upgrade.
    """

    def setUp(self):
        try:
            import pandas  # noqa: F401
            import pyreadstat  # noqa: F401
        except Exception:  # pragma: no cover - depends on the machine
            self.skipTest("pandas and pyreadstat are needed")
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def write_mislabelled(self, name="old.dta"):
        """A real file that declares UTF-8 and holds a Windows-1252 byte.

        The label is written in ASCII and the bytes are patched afterwards,
        because pyreadstat's writer always emits UTF-8. The replacement is
        the same length, so every offset in the file stays valid.
        """
        import pandas as pd
        import pyreadstat

        path = self.tmp / name
        pyreadstat.write_dta(pd.DataFrame({"ecstat": [1, 2, 3]}), str(path),
                             column_labels=["Situacion laboral"])
        raw = path.read_bytes()
        patched = raw.replace(b"Situacion laboral", b"Situaci\xf3n laboral")
        self.assertEqual(len(patched), len(raw))
        self.assertNotEqual(patched, raw)
        path.write_bytes(patched)
        return path

    def test_the_plain_read_really_does_fail(self):
        # The premise. Without it the two tests below prove nothing.
        import pyreadstat

        path = self.write_mislabelled()
        with self.assertRaises(UnicodeDecodeError):
            pyreadstat.read_dta(str(path), metadataonly=True)

    def test_metadata_falls_back_and_keeps_the_character(self):
        meta = completeness.read_metadata_only(self.write_mislabelled())
        self.assertEqual(meta.column_labels[0], "Situación laboral")

    def test_the_dataset_read_falls_back_too(self):
        frame, meta = completeness.read_dataset(self.write_mislabelled())
        self.assertEqual(meta.column_labels[0], "Situación laboral")
        self.assertEqual(len(frame), 3)

    def test_a_correct_file_is_read_by_its_own_declaration(self):
        # The fallback must not fire on a healthy file, and no encoding is
        # forced, so a label outside Windows-1252 survives.
        import pandas as pd
        import pyreadstat

        path = self.tmp / "good.dta"
        pyreadstat.write_dta(pd.DataFrame({"x": [1]}), str(path),
                             column_labels=["世帯"])
        self.assertEqual(completeness.read_metadata_only(path).column_labels[0],
                         "世帯")

    def test_nothing_silently_replaces_a_character(self):
        # errors="ignore" or "replace" would hand back a label with the
        # character dropped or turned into a question mark, and the
        # harmonizer would carry the damaged text forward believing it.
        meta = completeness.read_metadata_only(self.write_mislabelled())
        self.assertNotIn("?", meta.column_labels[0])
        self.assertNotIn("\ufffd", meta.column_labels[0])


class TestConstantAndWeightNoise(unittest.TestCase):
    """V4 of the reviewed proposal: constants and Stata-style weight
    names stop buying false label gaps, in both directions."""

    def profile(self, frame):
        import types

        meta = types.SimpleNamespace(column_names_to_labels={},
                                     variable_value_labels={})
        return {r.variable: r for r in
                completeness.profile_variables(frame, meta)}

    def test_a_constant_is_not_a_value_label_gap(self):
        import pandas as pd

        records = self.profile(pd.DataFrame({"year": [2019] * 60}))
        record = records["year"]
        self.assertTrue(record.is_constant)
        self.assertFalse(record.needs_value_labels)
        # The variable label gap stays live: a constant with no label
        # is still a real finding.
        self.assertTrue(record.needs_variable_label)

    def test_a_real_categorical_is_still_flagged(self):
        import pandas as pd

        records = self.profile(pd.DataFrame({"sex": [1, 2] * 30}))
        self.assertFalse(records["sex"].is_constant)
        self.assertTrue(records["sex"].needs_value_labels)

    def test_stata_weight_names_refuse_the_guess(self):
        import pandas as pd

        frame = pd.DataFrame({
            "pweight": [1, 2, 3] * 20,
            "hhweight": [4, 5, 6] * 20,
            "popweight": [7, 8, 9] * 20,
        })
        for name, record in self.profile(frame).items():
            self.assertFalse(record.needs_value_labels, name)

    def test_a_weighty_substring_is_not_enough(self):
        # Anchored matching survives: a variable merely containing the
        # letters is still judged on its shape.
        import pandas as pd

        records = self.profile(pd.DataFrame({"pwtq": [1, 2, 3] * 20}))
        self.assertTrue(records["pwtq"].needs_value_labels)


class TestStringCodedCategoricals(unittest.TestCase):
    """V3: a category stored as text is a real gap whose remedy is
    ENCODING, and free text must never be mistaken for codes."""

    def profile(self, frame, value_labels=None):
        import types

        # Every column gets a variable label, so the worst-first status
        # order surfaces string_coded rather than no_variable_label.
        meta = types.SimpleNamespace(
            column_names_to_labels={c: f"label for {c}"
                                    for c in frame.columns},
            variable_value_labels=value_labels or {})
        return {r.variable: r for r in
                completeness.profile_variables(frame, meta)}

    def test_m_f_is_flagged_for_encoding(self):
        import pandas as pd

        records = self.profile(pd.DataFrame({"sex": ["M", "F"] * 30}))
        record = records["sex"]
        self.assertTrue(record.needs_encoding)
        self.assertEqual(completeness.STATUS_STRING_CODED, record.status)
        self.assertFalse(record.needs_value_labels,
                         "the remedy is encode, not label")

    def test_each_text_variable_carries_its_kind(self):
        """The owner, 2026-10-02, asked why the label check called some
        numeric variables "text": "Maybe it just means there is no
        label?". Text that looks like numbers is destring, text codes
        such as M/F are encode, and a variable not stored as text has no
        kind."""
        import pandas as pd

        records = self.profile(pd.DataFrame({
            "age_txt": ["15", "16", "017"] * 20,
            "sex": ["M", "F", "M"] * 20,
            "mixed": ["1", "2", "X"] * 20,
            "age": [15, 16, 17] * 20}))
        self.assertEqual(completeness.TEXT_KIND_NUMBERS,
                         records["age_txt"].text_kind)
        self.assertEqual(completeness.TEXT_KIND_CODES, records["sex"].text_kind)
        self.assertEqual(completeness.TEXT_KIND_CODES, records["mixed"].text_kind)
        self.assertIsNone(records["age"].text_kind)
        self.assertFalse(records["age"].needs_encoding)

    def test_the_report_says_destring_or_encode_and_not_a_missing_label(self):
        import tempfile
        from pathlib import Path

        summary = {"survey": "S", "dataset": "d.dta", "complete": False,
                   "counts": {key: 0 for key in (
                       "variables", "complete", "labelled_in_dataset",
                       "no_variable_label", "no_value_labels",
                       "partial_value_labels", "closed_by_exact_source",
                       "partially_recovered", "recovered_from_source_file",
                       "unresolved")} | {"string_coded": 3},
                   "variables": []}
        for name, kind, values in (
                ("age_txt", completeness.TEXT_KIND_NUMBERS, ["15", "16"]),
                ("sex", completeness.TEXT_KIND_CODES, ["F", "M"]),
                ("old", None, ["01", "02"])):
            summary["variables"].append({
                "variable": name, "status": completeness.STATUS_STRING_CODED,
                "text_kind": kind, "observed_values": values,
                "unlabelled_values": [], "unlabelled_count": 0})
        with tempfile.TemporaryDirectory() as tmp:
            written = completeness.write_reports(summary, Path(tmp))
            text = written["md"].read_text(encoding="utf-8")
        self.assertIn("| `age_txt` | stored as text, the values look like "
                      "numbers: destring. This is a note, not a missing "
                      "label. Check for leading zeroes first", text)
        self.assertIn("| `sex` | stored as text codes such as M/F: encode. "
                      "This is a note, not a missing label. Preserve the "
                      "original codes.", text)
        self.assertIn("| `old` | stored as text, the values look like "
                      "numbers: destring.", text)
        self.assertIn("| Stored as text, the values look like numbers "
                      "(destring; a note, not a missing label) | 2 |", text)
        self.assertIn("| Stored as text codes such as M/F (encode; a note, "
                      "not a missing label) | 1 |", text)
        self.assertNotIn("Text codes (review storage and mapping)", text)

    def test_free_text_is_left_alone(self):
        import pandas as pd

        answers = [f"specify other reason number {i} in words" for i in
                   range(6)] * 10
        records = self.profile(pd.DataFrame({"other_specify": answers}))
        self.assertFalse(records["other_specify"].needs_encoding,
                         "long values are prose, not codes")

    def test_many_distinct_strings_are_left_alone(self):
        import pandas as pd

        names = [f"name{i}" for i in range(40)]
        records = self.profile(pd.DataFrame({"iname": names}))
        self.assertFalse(records["iname"].needs_encoding)

    def test_the_datasets_own_string_labels_become_the_mapping(self):
        import pandas as pd

        records = self.profile(
            pd.DataFrame({"sex": ["M", "F"] * 30}),
            value_labels={"sex": {"M": "Male", "F": "Female"}})
        record = records["sex"]
        self.assertEqual({"M": "Male", "F": "Female"},
                         record.string_value_labels)
        self.assertIn("dataset", record.string_labels_source)
        # Still a gap: the mapping helps the encode, it does not do it.
        self.assertEqual(completeness.STATUS_STRING_CODED, record.status)

    def test_a_string_constant_is_constant_not_string_coded(self):
        import pandas as pd

        records = self.profile(pd.DataFrame({"country": ["GEO"] * 60}))
        self.assertTrue(records["country"].is_constant)
        self.assertFalse(records["country"].needs_encoding)

    def test_string_coded_never_reaches_the_model_packets(self):
        import propose_from_documents as pfd

        summary = {"variables": [
            {"variable": "sex", "status": completeness.STATUS_STRING_CODED},
            {"variable": "age", "status": completeness.STATUS_NO_VAR_LABEL},
            {"variable": "ok", "status": completeness.STATUS_COMPLETE},
        ]}
        names = [r["variable"] for r in pfd.unresolved_records(summary)]
        self.assertEqual(["age"], names,
                         "a model cannot answer an encode question, and "
                         "the packet would be a paid call for nothing")


class TestConflictsAndCollisions(unittest.TestCase):
    """The last three review findings: disagreeing command files are
    recorded, colliding workbook names are refused, and the declared
    extended-missing behavior is pinned."""

    def test_two_do_files_that_disagree_are_recorded(self):
        import label_sources

        harvest = label_sources.Harvest()
        label_sources.parse_text(
            'label variable sex "Sex of person"', "a_english.do", harvest)
        label_sources.parse_text(
            'label variable sex "เพศ"', "b_thai.do", harvest)
        # Stata's own rule stands: the later file wins.
        self.assertEqual("เพศ", harvest.variable_labels["sex"])
        # And the loss is on record for a person.
        self.assertEqual(1, len(harvest.conflicts))
        conflict = harvest.conflicts[0]
        self.assertIn("sex", conflict["what"])
        self.assertEqual("b_thai.do", conflict["kept"]["from"])
        self.assertEqual("a_english.do", conflict["lost"]["from"])

    def test_the_same_file_restating_a_label_is_not_a_conflict(self):
        import label_sources

        harvest = label_sources.Harvest()
        text = ('label define yesno 1 "Yes" 0 "No"\n'
                'label define yesno 1 "Yes" 0 "No" 9 "DK", replace\n')
        label_sources.parse_text(text, "prep.do", harvest)
        self.assertEqual([], harvest.conflicts,
                         "a file refining its own set is normal Stata")

    def test_colliding_workbook_names_hold_both_back(self):
        import workbook_labels
        import json
        import tempfile
        from pathlib import Path as P

        with tempfile.TemporaryDirectory() as tmp:
            reports = []
            for quarter in ("Q1", "Q2"):
                folder = P(tmp) / quarter
                folder.mkdir()
                report = folder / "document_label_proposals.json"
                report.write_text(json.dumps({
                    "dataset": f"Data/{quarter}/hh.dta",
                    "proposals_sure": [{
                        "variable": "sex",
                        "proposed_variable_label": f"from {quarter}"}],
                    "proposals_unsure": []}))
                reports.append(report)
            loaded = workbook_labels.load_proposals(reports)
        self.assertEqual(["hh.dta"], loaded["collided_datasets"])
        self.assertEqual({}, loaded["variables"],
                         "neither quarter's labels may write")

    def test_a_single_dataset_by_that_name_still_writes(self):
        import workbook_labels
        import json
        import tempfile
        from pathlib import Path as P

        with tempfile.TemporaryDirectory() as tmp:
            report = P(tmp) / "document_label_proposals.json"
            report.write_text(json.dumps({
                "dataset": "Data/hh.dta",
                "proposals_sure": [{
                    "variable": "sex",
                    "proposed_variable_label": "Sex"}],
                "proposals_unsure": []}))
            loaded = workbook_labels.load_proposals([report])
        self.assertEqual([], loaded["collided_datasets"])
        self.assertIn(("hh.dta", "sex"), loaded["variables"])

    def test_extended_missing_labels_are_not_carried_and_do_not_corrupt(self):
        """The declared conservative limit, pinned at last: labels on .a
        style codes are dropped, and the integer pairs beside them
        survive intact."""
        import label_sources

        harvest = label_sources.Harvest()
        label_sources.parse_text(
            'label define empstat 1 "Employed" .a "Not applicable" '
            '2 "Unemployed"', "prep.do", harvest)
        self.assertEqual({1: "Employed", 2: "Unemployed"},
                         harvest.value_label_sets["empstat"])


class TestGLDOutputsAreNotExactSources(unittest.TestCase):
    """Spec test 36 (added 2026-10-02, label fill build). The GLD do-file
    labels the harmonized variables, and some share a name with a raw
    variable. Its label must not become an "exact" label of the raw
    variable. A DDI that the GLD layout copies into <harmonized>/Doc is
    still the NSO's file. All files are invented."""

    DDI = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<codeBook xmlns="ddi:codebook:2_5"><fileDscr ID="F1"><fileTxt>'
           '<fileName>person.dta</fileName></fileTxt></fileDscr>'
           '<var name="hhid"><labl>Household identifier</labl></var>'
           '</codeBook>')

    def setUp(self) -> None:
        import pandas as pd

        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.survey = Path(holder.name) / "ZZZ_2025_LFS"
        self.master = self.survey / "ZZZ_2025_LFS_V01_M"
        self.harmonized = self.survey / "ZZZ_2025_LFS_V01_M_V01_A_GLD"
        stata = self.master / "Data" / "Stata"
        stata.mkdir(parents=True)
        self.dataset = stata / "person.dta"
        pd.DataFrame({"age": [20, 30, 40], "hhid": [1, 2, 3]}).to_stata(
            self.dataset, write_index=False)

    def record(self, name: str) -> dict:
        summary = completeness.check(self.survey, self.dataset)
        return next(v for v in summary["variables"] if v["variable"] == name)

    def write_dofile(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "ZZZ.do").write_text('label var age "Harmonized age"\n',
                                       encoding="utf-8")

    def test_a_gld_do_file_gives_no_exact_label(self) -> None:
        self.write_dofile(self.harmonized / "Programs")
        record = self.record("age")
        self.assertIsNone(record["proposed_variable_label"])
        self.assertTrue(record["needs_variable_label"])

    def test_the_same_do_file_in_the_master_gives_one(self) -> None:
        self.write_dofile(self.master / "Programs")
        record = self.record("age")
        self.assertEqual("Harmonized age", record["proposed_variable_label"])
        self.assertEqual("exact", record["resolution_kind"])

    def test_a_ddi_in_the_harmonized_doc_folder_still_counts(self) -> None:
        folder = self.harmonized / "Doc" / "Technical"
        folder.mkdir(parents=True)
        (folder / "codebook.xml").write_text(self.DDI, encoding="utf-8")
        record = self.record("hhid")
        self.assertEqual("Household identifier", record["proposed_variable_label"])
        # The same DDI under the harmonized Data folder is a GLD output.
        (folder / "codebook.xml").unlink()
        data = self.harmonized / "Data" / "Harmonized"
        data.mkdir(parents=True)
        (data / "codebook.xml").write_text(self.DDI, encoding="utf-8")
        self.assertIsNone(self.record("hhid")["proposed_variable_label"])

    def test_the_path_rule(self) -> None:
        rule = label_sources.is_harmonized_output
        self.assertTrue(rule(self.survey, self.harmonized / "Programs" / "x.do"))
        self.assertTrue(rule(self.survey, self.harmonized / "Data" / "x.dta"))
        self.assertTrue(rule(self.survey, self.survey / "abc_v02_a_gld" / "x.do"))
        self.assertFalse(rule(self.survey, self.harmonized / "Doc" / "x.xml"))
        self.assertFalse(rule(self.survey, self.master / "Programs" / "x.do"))
        self.assertFalse(rule(self.survey, Path("/elsewhere/X_V01_A_GLD/x.do")))
