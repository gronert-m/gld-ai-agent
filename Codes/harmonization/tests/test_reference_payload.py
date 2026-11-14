"""The reference payload of a harmonization run and the match record.

Every survey, folder, file, column, label, code and number in these tests is
invented. The Find and the Fill are scripted runners, so no model call and no
network call happen. The files are in a temporary folder.

The tests prove both directions. A run with a reference gives the Fill the
payload, keeps a variable in the Fill when the Find fails, and writes the
match record. A run with no reference keeps its prompt, its tools and its
first message.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import pandas  # noqa: E402
import pyreadstat  # noqa: E402

import proposal_review  # noqa: E402
import proposal_transport  # noqa: E402
import reference_payload as rp  # noqa: E402
import section_session  # noqa: E402
import test_section_run as run_tests  # noqa: E402
import geo_fixtures as geo  # noqa: E402

BASE_COMMIT = "e32dcf01"


# ---------------------------------------------------------------------------
# invented survey folders
# ---------------------------------------------------------------------------


def plant_survey(root: Path, country: str, year: int, survey: str, *,
                 harmonized: bool = True, do_text: str = "", raw=None,
                 versions=None, raw_master: bool = True) -> Path:
    """One invented survey folder: a raw master, and with ``harmonized`` a
    GLD folder with a do-file in Programs and its harmonized .dta."""
    name = f"{country}_{year}_{survey}"
    container = root / name
    master = container / f"{name}_V01_M"
    if raw_master:
        (master / "Data" / "Stata").mkdir(parents=True)
    if raw is not None:
        frame, labels, value_labels = raw
        pyreadstat.write_dta(frame, str(master / "Data" / "Stata" / f"lfs_{year}.dta"),
                             column_labels=labels, variable_value_labels=value_labels)
    if harmonized:
        gld = container / f"{name}_V01_M_V01_A_GLD"
        (gld / "Programs").mkdir(parents=True)
        (gld / "Data" / "Harmonized").mkdir(parents=True)
        (gld / "Programs" / f"{gld.name}_ALL.do").write_text(do_text, encoding="utf-8")
        held = pandas.DataFrame({"urban": [1, 0], **{
            key: [value, value] for key, value in (versions or {}).items()}})
        pyreadstat.write_dta(held, str(gld / "Data" / "Harmonized" / f"{gld.name}_ALL.dta"))
    return container


def reference_do(year: int, urban_column: str = "Urban_Rural") -> str:
    return "\n".join([
        f'use "$path_in_stata/lfs_{year}.dta", clear',
        "replace Region = . if Region == 9",
        f"gen byte settled = {urban_column} == 1",
        "*<_subnatid1_>",
        "* Note: the regions follow the frame of the census.",
        "gen byte subnatid1 = Region",
        "*</_subnatid1_>",
        "*<_urban_>",
        "gen byte urban = 1 if settled == 1",
        f"replace urban = 0 if {urban_column} == 2",
        "*</_urban_>",
        ""])


def reference_raw(urban_column: str = "Urban_Rural"):
    frame = pandas.DataFrame({"Region": [1, 2, 3, 2], urban_column: [1, 2, 1, 1]})
    return (frame, {"Region": "Region of residence", urban_column: "Type of settlement"},
            {"Region": {1: "Alpha", 2: "Beta", 3: "Gamma"},
             urban_column: {1: "Urban", 2: "Rural"}})


def profile(name, codes=None, *, kind="numeric", label="Invented label", categorical=True,
            distinct=None):
    """An invented profile in the form of reference_payload.small_profile."""
    found = {"name": name, "label": label, "type": kind,
             "profile_type": "categorical" if categorical else "continuous",
             "categorical": categorical,
             "distinct": distinct if distinct is not None else len(codes or {})}
    if codes is not None:
        found["codes"] = [{"value": str(code), "label": text}
                          for code, text in codes.items()]
    return found


FIVE = {1: "Never", 2: "Rarely", 3: "Sometimes", 4: "Often", 5: "Always"}


def entry_of(*profiles, version_check=None):
    entry = {"code_block": "gen x = 1",
             "inputs": [{"name": item["name"], "role": "value", "profile": item}
                        for item in profiles]}
    if version_check is not None:
        entry["version_check"] = version_check
    return entry


def record_of(reference, target, *, match="same", label="same", result="kept",
              note="Kept from 2023.", variable="empstat", **extra):
    """The match record of one pair of invented profiles."""
    given = {"inputs": [{"reference": reference["name"],
                         "target": target["name"] if target else None,
                         "match": match, "label": label}],
             "result": result, "note": note, **extra}
    targets = {target["name"]: target} if target else {}
    return rp.match_record(entry_of(reference), given, targets.get, variable=variable,
                           reference_survey="ABC_2023_LFS", reference_year=2023)


# ---------------------------------------------------------------------------
# the reference of a target
# ---------------------------------------------------------------------------


class FindReferenceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve() / "ABC"
        self.root.mkdir()
        self.target = plant_survey(self.root, "ABC", 2025, "LFS", harmonized=False)

    def test_the_year_immediately_before_is_the_reference(self):
        # The owner's case: the years 2022, 2023 and 2025.
        plant_survey(self.root, "ABC", 2022, "LFS")
        plant_survey(self.root, "ABC", 2023, "LFS")
        found = rp.find_reference(self.target)
        self.assertEqual(("ABC_2023_LFS", 2023, 2),
                         (found["name"], found["year"], found["years_before"]))
        self.assertTrue(found["do_file"].endswith("ABC_2023_LFS_V01_M_V01_A_GLD_ALL.do"))
        self.assertTrue(found["harmonized_dta"].endswith(
            "ABC_2023_LFS_V01_M_V01_A_GLD_ALL.dta"))
        self.assertEqual("The reference is ABC_2023_LFS, 2 years before the target.",
                         rp.run_line({"reference_survey": found["name"],
                                      "years_before": found["years_before"]}))

    def test_a_year_more_than_3_years_before_is_no_reference(self):
        plant_survey(self.root, "ABC", 2019, "LFS")
        plant_survey(self.root, "ABC", 2020, "LFS")
        self.assertIsNone(rp.find_reference(self.target))

    def test_a_year_3_years_before_is_a_reference(self):
        plant_survey(self.root, "ABC", 2022, "LFS")
        self.assertEqual(2022, rp.find_reference(self.target)["year"])

    def test_a_year_with_only_raw_data_is_skipped(self):
        plant_survey(self.root, "ABC", 2023, "LFS")
        plant_survey(self.root, "ABC", 2024, "LFS", harmonized=False)
        self.assertEqual(2023, rp.find_reference(self.target)["year"])

    def test_a_do_file_with_no_harmonized_dta_is_skipped(self):
        container = plant_survey(self.root, "ABC", 2024, "LFS")
        gld = container / "ABC_2024_LFS_V01_M_V01_A_GLD"
        (gld / "Data" / "Harmonized" / f"{gld.name}_ALL.dta").unlink()
        self.assertIsNone(rp.find_reference(self.target))

    def test_another_survey_name_is_skipped(self):
        plant_survey(self.root, "ABC", 2024, "HIES")
        self.assertIsNone(rp.find_reference(self.target))
        plant_survey(self.root, "ABC", 2023, "LFS")
        self.assertEqual("ABC_2023_LFS", rp.find_reference(self.target)["name"])

    def test_a_later_year_and_the_target_are_no_reference(self):
        plant_survey(self.root, "ABC", 2026, "LFS")
        self.assertIsNone(rp.find_reference(self.target))

    def test_a_one_year_gap_reads_as_one_year(self):
        self.assertEqual("The reference is ABC_2024_LFS, 1 year before the target.",
                         rp.run_line({"reference_survey": "ABC_2024_LFS",
                                      "years_before": 1}))


# ---------------------------------------------------------------------------
# the payload
# ---------------------------------------------------------------------------


class BuildPayloadTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve() / "ABC"
        self.root.mkdir()
        self.target = plant_survey(self.root, "ABC", 2025, "LFS", harmonized=False)

    def plant(self, **options):
        options.setdefault("do_text", reference_do(2023))
        options.setdefault("raw", reference_raw())
        options.setdefault("versions", {"icls_v": "ICLS-13", "isic_version": "isic_4"})
        return plant_survey(self.root, "ABC", 2023, "LFS", **options)

    def test_one_entry_for_each_block_with_its_lines_inputs_and_profiles(self):
        self.plant()
        payload = rp.build(rp.find_reference(self.target))
        self.assertEqual(("ABC_2023_LFS", 2023, 2), (
            payload["reference_survey"], payload["reference_year"],
            payload["years_before"]))
        self.assertEqual(["subnatid1", "urban"], list(payload["variables"]))
        region = payload["variables"]["subnatid1"]
        self.assertIn("* Note: the regions follow the frame of the census.",
                      region["code_block"])
        self.assertIn("gen byte subnatid1 = Region", region["code_block"])
        self.assertEqual("replace Region = . if Region == 9",
                         region["input_change_lines"])
        self.assertEqual(
            [{"name": "Region", "role": "value", "profile": {
                "name": "Region", "label": "Region of residence", "type": "numeric",
                "profile_type": region["inputs"][0]["profile"]["profile_type"],
                "categorical": True, "distinct": 3,
                "codes": [{"value": "1", "label": "Alpha"},
                          {"value": "2", "label": "Beta"},
                          {"value": "3", "label": "Gamma"}]}}],
            region["inputs"])
        urban = payload["variables"]["urban"]
        # The helper line is outside the block, so the payload carries it.
        self.assertEqual("gen byte settled = Urban_Rural == 1", urban["helper_lines"])
        self.assertEqual(["Urban_Rural"], [item["name"] for item in urban["inputs"]])
        self.assertEqual("numeric", urban["inputs"][0]["profile"]["type"])

    def test_the_version_constants_come_from_the_harmonized_dta(self):
        self.plant()
        payload = rp.build(rp.find_reference(self.target))
        self.assertEqual({"icls_v": "ICLS-13", "isic_version": "isic_4"},
                         payload["versions"])

    def test_an_old_do_file_with_no_run_records_still_gives_its_blocks(self):
        self.plant()
        payload = rp.build(rp.find_reference(self.target))
        self.assertEqual(rp.NO_RUN_RECORDS, payload["run_records"])
        self.assertNotIn("run_record", payload["variables"]["urban"])
        self.assertIn("gen byte urban = 1 if settled == 1",
                      payload["variables"]["urban"]["code_block"])

    def test_with_no_raw_file_each_name_is_an_input_with_no_profile(self):
        self.plant(raw=None)
        payload = rp.build(rp.find_reference(self.target))
        inputs = payload["variables"]["subnatid1"]["inputs"]
        self.assertEqual([{"name": "Region", "role": "not_placed", "profile": None}],
                         inputs)

    def test_the_run_record_of_the_reference_year_goes_into_its_entry(self):
        container = self.plant()
        folder = (container / "ABC_2023_LFS_V01_M_V01_A_GLD" / "Work" / "harmonization"
                  / "variables" / "urban")
        attempt = folder / "attempts" / "a1"
        attempt.mkdir(parents=True)
        (folder / "current.json").write_text(json.dumps({"attempt_id": "a1"}))
        (attempt / "approval.json").write_text("{}")
        (attempt / "proposal.json").write_text(json.dumps({
            "construction": {"explanation": "Urban is 1 and rural is 0."},
            "limitations": [{"issue": "The frame has no peri-urban code."}]}))
        (attempt / "task.json").write_text(json.dumps({
            "human_review_feedback": "Keep code 2 as rural."}))
        (folder / "do-file-notes.json").write_text(json.dumps({
            "notes": ["Peri-urban is rural."]}))
        payload = rp.build(rp.find_reference(self.target))
        self.assertNotIn("run_records", payload)
        self.assertEqual({"decision": "approved",
                          "explanation": "Urban is 1 and rural is 0.",
                          "limitations": ["The frame has no peri-urban code."],
                          "person_message": "Keep code 2 as rural.",
                          "do_file_notes": ["Peri-urban is rural."]},
                         payload["variables"]["urban"]["run_record"])
        self.assertNotIn("run_record", payload["variables"]["subnatid1"])

    def test_the_payload_is_saved_once_and_loads_again(self):
        self.plant()
        payload = rp.build(rp.find_reference(self.target))
        work = self.root / "work"
        path = rp.save(work, payload)
        self.assertEqual(work / "reference-payload.json", path)
        self.assertEqual(payload, rp.load(work))
        self.assertIsNone(rp.load(self.root / "nothing"))

    def test_the_fill_gets_the_entries_of_its_variables_only(self):
        self.plant()
        payload = rp.build(rp.find_reference(self.target))
        find = {"questions": [], "shortlist": {}}
        held = rp.with_payload(find, payload, ["urban", "age"])
        self.assertEqual(["urban"], list(held[rp.FIND_KEY]["variables"]))
        self.assertEqual("ABC_2023_LFS", held[rp.FIND_KEY]["reference_survey"])
        self.assertNotIn(rp.FIND_KEY, find)
        # A fill with no variable of the reference, and a run with no
        # reference, keep the same find object.
        self.assertIs(find, rp.with_payload(find, payload, ["age"]))
        self.assertIs(find, rp.with_payload(find, None, ["urban"]))


class FallbackTests(unittest.TestCase):
    PAYLOAD = {"reference_survey": "ABC_2023_LFS", "variables": {
        "urban": entry_of(profile("Urban_Rural", {1: "Urban", 2: "Rural"},
                                  label="Type of settlement"),
                          profile("psu", None, label="Sampling unit", categorical=False)),
        "age": entry_of(profile("q5", None, label="Age in years", categorical=False))}}
    COLUMNS = {"Urban_Rural": "Type of settlement", "psu": "Enumeration area",
               "q5": "Age in years"}

    def test_a_variable_with_no_source_gets_the_columns_of_the_same_name_and_label(self):
        find = {"questions": [], "shortlist": {
            "urban": {"no_source": True, "reason": "none"},
            "age": {"columns": ["q5"], "question_ids": []}}}
        # psu has another label in this year, so it is not the same column.
        self.assertEqual({"urban": {"columns": ["Urban_Rural"], "question_ids": []}},
                         rp.fallback_entries(self.PAYLOAD, ["urban", "age"], find,
                                             self.COLUMNS))

    def test_a_failed_find_has_no_entry_so_each_variable_can_get_its_columns(self):
        found = rp.fallback_entries(self.PAYLOAD, ["urban", "age", "educy"],
                                    {"questions": [], "shortlist": {}}, self.COLUMNS)
        self.assertEqual({"urban", "age"}, set(found))

    def test_no_reference_input_in_the_target_gives_no_entry_and_the_card_text(self):
        self.assertEqual({}, rp.fallback_entries(
            self.PAYLOAD, ["urban"], None, {"Settlement": "Type of settlement"}))
        self.assertEqual(
            " The reference ABC_2023_LFS used the columns Urban_Rural and psu for this "
            "variable. This dataset does not have them with the same name and label.",
            rp.used_text(self.PAYLOAD, "urban"))
        self.assertEqual(
            " The reference ABC_2023_LFS used the column q5 for this variable. This "
            "dataset does not have it with the same name and label.",
            rp.used_text(self.PAYLOAD, "age"))
        self.assertEqual("", rp.used_text(None, "urban"))
        self.assertEqual("", rp.used_text(self.PAYLOAD, "educy"))


# ---------------------------------------------------------------------------
# the match record
# ---------------------------------------------------------------------------


class MatchRecordTests(unittest.TestCase):
    def test_the_same_codes_give_a_full_match(self):
        record = record_of(profile("q1", FIVE), profile("q1", FIVE))
        self.assertEqual([], rp.schema_errors(record))
        item = record["inputs"][0]
        self.assertEqual(("same", "same", "same"),
                         (item["match"], item["name"], item["label"]))
        self.assertEqual({"reference": "numeric", "target": "numeric", "same": True},
                         item["type"])
        self.assertEqual({"reference": True, "target": True, "same": True},
                         item["categorical"])
        self.assertEqual({"reference": 5, "target": 5}, item["distinct_values"])
        self.assertEqual({"lost": [], "added": [], "renumbered": [], "relabeled": []},
                         item["codes"])
        self.assertEqual(("full", "kept", None),
                         (record["extent"], record["result"], record["version_check"]))
        self.assertEqual([("note", "Kept from 2023."),
                          ("note", "Extent of the match with ABC_2023_LFS: full.")],
                         rp.card_lines(record))

    def test_a_new_code_99_is_added_and_the_match_is_not_same(self):
        record = record_of(profile("q1", FIVE), profile("q1", {**FIVE, 99: "Not stated"}),
                           result="kept_with_changes",
                           note="Kept from 2023. Code 99 is set to missing.")
        item = record["inputs"][0]
        self.assertEqual({"lost": [], "added": ["99"], "renumbered": [], "relabeled": []},
                         item["codes"])
        self.assertEqual({"reference": 5, "target": 6}, item["distinct_values"])
        # The agent said "same". Code changes it, because the codes differ.
        self.assertEqual("same_with_differences", item["match"])
        self.assertEqual("partial", record["extent"])
        self.assertEqual([("note", "Kept from 2023. Code 99 is set to missing."),
                          ("note", "Extent of the match with ABC_2023_LFS: partial."),
                          ("note", "Code 99 of q1 is new in this year.")],
                         rp.card_lines(record))

    def test_a_lost_code_and_a_new_code(self):
        four = {code: text for code, text in FIVE.items() if code != 5}
        record = record_of(profile("q1", FIVE), profile("q1", {**four, 99: "Not stated"}),
                           match="same_with_differences", result="kept_with_changes")
        self.assertEqual({"lost": ["5"], "added": ["99"], "renumbered": [],
                          "relabeled": []}, record["inputs"][0]["codes"])
        lines = [text for _kind, text in rp.card_lines(record)]
        self.assertIn("Code 5 of the reference is not in this year.", lines)
        self.assertIn("Code 99 of q1 is new in this year.", lines)

    def test_a_string_against_a_number_always_shows(self):
        text = profile("q1", FIVE, kind="string")
        record = record_of(profile("q1", FIVE), text)
        item = record["inputs"][0]
        self.assertEqual({"reference": "numeric", "target": "string", "same": False},
                         item["type"])
        self.assertEqual("same_with_differences", item["match"])
        self.assertEqual("partial", record["extent"])
        self.assertIn(("note", "q1 is numeric in the reference, and q1 is string in "
                               "this year."), rp.card_lines(record))

    def test_a_column_that_is_categorical_in_one_year_only(self):
        plain = profile("q1", None, categorical=False, distinct=57)
        record = record_of(profile("q1", FIVE), plain)
        item = record["inputs"][0]
        self.assertEqual({"reference": True, "target": False, "same": False},
                         item["categorical"])
        self.assertEqual({"reference": 5, "target": 57}, item["distinct_values"])
        self.assertEqual("same_with_differences", item["match"])
        # Code compares no codes when one side lists none.
        self.assertEqual({"lost": [], "added": [], "renumbered": [], "relabeled": []},
                         item["codes"])
        self.assertIn(("note", "q1 is categorical in the reference only."),
                      rp.card_lines(record))

    def test_a_renumbering_is_not_a_lost_and_a_new_code(self):
        moved = {1: "Never", 2: "Rarely", 3: "Sometimes", 5: "Often", 4: "Always"}
        record = record_of(profile("q1", FIVE), profile("q1", moved))
        codes = record["inputs"][0]["codes"]
        self.assertEqual(([], []), (codes["lost"], codes["added"]))
        self.assertEqual([{"reference": "4", "target": "5", "label": "Often"},
                          {"reference": "5", "target": "4", "label": "Always"}],
                         sorted(codes["renumbered"], key=lambda row: row["reference"]))
        self.assertEqual([], codes["relabeled"])
        self.assertEqual("same_with_differences", record["inputs"][0]["match"])
        self.assertIn(("note", "Code 4 of the reference is code 5 in this year."),
                      rp.card_lines(record))

    def test_a_relabeled_code(self):
        other = {**FIVE, 3: "From time to time"}
        record = record_of(profile("q1", FIVE), profile("q1", other))
        self.assertEqual([{"code": "3", "reference_label": "Sometimes",
                           "target_label": "From time to time"}],
                         record["inputs"][0]["codes"]["relabeled"])

    def test_a_semantic_match_under_another_name(self):
        record = record_of(profile("q1", FIVE, label="How often do you work"),
                           profile("b7", FIVE, label="Frequency of work"),
                           match="semantic", label="semantic")
        item = record["inputs"][0]
        self.assertEqual(("semantic", "changed", "semantic"),
                         (item["match"], item["name"], item["label"]))
        self.assertEqual("partial", record["extent"])
        lines = [text for _kind, text in rp.card_lines(record)]
        self.assertIn("The reference input q1 is b7 in this year.", lines)

    def test_the_extent_none_and_an_input_that_the_agent_did_not_list(self):
        entry = entry_of(profile("q1", FIVE), profile("q2", FIVE))
        given = {"inputs": [{"reference": "q1", "target": None, "match": "none",
                             "label": "different"}],
                 "result": "not_used", "note": ""}
        record = rp.match_record(entry, given, {}.get, variable="empstat",
                                 reference_survey="ABC_2023_LFS", reference_year=2023)
        self.assertEqual([], rp.schema_errors(record))
        self.assertEqual(["q1", "q2"], [item["reference"] for item in record["inputs"]])
        self.assertEqual(["none", "none"], [item["match"] for item in record["inputs"]])
        self.assertEqual("none", record["extent"])
        # An empty note gets the words of the result.
        self.assertEqual("The code of 2023 is not used.", record["note"])
        self.assertIn(("note", "No column of this year matches the reference input q2."),
                      rp.card_lines(record))

    def test_a_target_that_is_no_column_counts_as_no_match(self):
        given = {"inputs": [{"reference": "q1", "target": "ghost", "match": "same",
                             "label": "same"}], "result": "kept", "note": "Kept."}
        record = rp.match_record(entry_of(profile("q1", FIVE)), given, {}.get,
                                 variable="empstat", reference_survey="ABC_2023_LFS")
        self.assertEqual((None, "none"), (record["inputs"][0]["target"],
                                          record["inputs"][0]["match"]))
        self.assertEqual("none", record["extent"])

    def test_two_inputs_where_one_is_same_give_partial(self):
        entry = entry_of(profile("q1", FIVE), profile("q2", FIVE))
        given = {"inputs": [
            {"reference": "q1", "target": "q1", "match": "same", "label": "same"},
            {"reference": "q2", "target": None, "match": "none", "label": "different"}],
            "result": "kept_with_changes", "note": "Kept from 2023 with changes."}
        record = rp.match_record(entry, given, {"q1": profile("q1", FIVE)}.get,
                                 variable="empstat", reference_survey="ABC_2023_LFS")
        self.assertEqual("partial", record["extent"])


class VersionCheckTests(unittest.TestCase):
    PAYLOAD = {"reference_survey": "ABC_2023_LFS", "reference_year": 2023,
               "versions": {"icls_v": "ICLS-13", "isic_version": "isic_4",
                            "isco_version": "isco_2008"},
               "variables": {
                   "industrycat_isic": entry_of(profile("q30", None, categorical=False)),
                   "lstatus": entry_of(profile("q21", FIVE)),
                   "age": entry_of(profile("q5", None, categorical=False))}}
    GIVEN = {"inputs": [], "result": "kept", "note": "Kept from 2023."}

    def entry(self, variable, versions=None):
        find = rp.with_payload({"questions": [], "shortlist": {}}, self.PAYLOAD,
                               [variable], versions=versions)
        return find[rp.FIND_KEY]["variables"][variable]

    def record(self, variable, given, versions=None):
        return rp.match_record(self.entry(variable, versions), given, {}.get,
                               variable=variable, reference_survey="ABC_2023_LFS",
                               reference_year=2023)

    def test_a_changed_isic_version_is_set_by_code_and_the_kept_code_is_flagged(self):
        entry = self.entry("industrycat_isic", {"isic_version": "isic_3.1"})
        self.assertEqual(("ISIC", "isic_4", "isic_3.1", "changed"), tuple(
            entry["version_check"][key] for key in (
                "standard", "reference_version", "target_version", "result")))
        # The agent says "same", but the result of code wins.
        given = {**self.GIVEN, "version_check": {"result": "same", "evidence": "x"}}
        record = self.record("industrycat_isic", given, {"isic_version": "isic_3.1"})
        self.assertEqual([], rp.schema_errors(record))
        self.assertEqual("changed", record["version_check"]["result"])
        self.assertEqual(["The agent kept the reference code, but the ISIC version check "
                          "gives changed."], record["flags"])
        lines = rp.card_lines(record)
        self.assertIn(("note", "ISIC version check: changed. Code set isic_version to "
                               "isic_3.1 for this year. The reference has isic_4."), lines)
        self.assertEqual("flag", lines[-1][0])

    def test_the_same_isic_version_lets_the_agent_keep_the_code(self):
        record = self.record("industrycat_isic", self.GIVEN, {"isic_version": "ISIC_4"})
        self.assertEqual("same", record["version_check"]["result"])
        self.assertNotIn("flags", record)

    def test_a_version_that_code_has_not_set_yet_is_the_assessment_of_the_agent(self):
        entry = self.entry("industrycat_isic")
        self.assertEqual({"standard": "ISIC", "reference_version": "isic_4"},
                         entry["version_check"])
        given = {**self.GIVEN, "version_check": {
            "result": "same", "evidence": "The codes have 4 digits as in 2023."}}
        record = self.record("industrycat_isic", given)
        self.assertEqual({"standard": "ISIC", "reference_version": "isic_4",
                          "result": "same",
                          "evidence": "The codes have 4 digits as in 2023."},
                         record["version_check"])

    def test_lstatus_records_the_icls_assessment_of_the_agent(self):
        given = {**self.GIVEN, "result": "not_used", "version_check": {
            "result": "changed",
            "evidence": "The questionnaire asks about work for pay or profit only."}}
        record = self.record("lstatus", given)
        self.assertEqual(("ICLS", "ICLS-13", "changed"), tuple(
            record["version_check"][key] for key in (
                "standard", "reference_version", "result")))
        self.assertNotIn("flags", record)

    def test_no_assessment_is_not_sure_and_a_kept_code_is_flagged(self):
        record = self.record("lstatus", self.GIVEN)
        self.assertEqual(("not_sure", rp.NO_VERSION_CHECK),
                         (record["version_check"]["result"],
                          record["version_check"]["evidence"]))
        self.assertEqual(["The agent kept the reference code, but the ICLS version check "
                          "gives not sure."], record["flags"])

    def test_a_variable_with_no_standard_has_no_version_check(self):
        self.assertNotIn("version_check", self.entry("age"))
        self.assertIsNone(self.record("age", self.GIVEN)["version_check"])
        self.assertEqual(("ISCO", "isco_version"), rp.standard_of("occup_isco"))
        self.assertEqual(("ICLS", "icls_v"), rp.standard_of("icls_v"))
        self.assertIsNone(rp.standard_of("industry_orig"))


class NotGivenTests(unittest.TestCase):
    def test_a_missing_or_invalid_part_gives_the_not_given_record(self):
        entry = entry_of(profile("q1", FIVE))
        for given in (None, "kept", {"result": "copied", "inputs": []},
                      {"result": "kept", "inputs": "q1"},
                      {"result": "kept", "inputs": [{"reference": "q1", "match": "equal"}]},
                      {"result": "kept", "inputs": [{"match": "same"}]}):
            with self.subTest(given=given):
                record = rp.match_record(entry, given, {}.get, variable="empstat",
                                         reference_survey="ABC_2023_LFS")
                self.assertEqual([], rp.schema_errors(record))
                self.assertIs(False, record["given"])
                self.assertEqual(
                    [("flag", "The agent gave no match record for the reference "
                              "ABC_2023_LFS.")], rp.card_lines(record))

    def test_the_schema_refuses_a_record_with_a_wrong_value(self):
        record = record_of(profile("q1", FIVE), profile("q1", FIVE))
        self.assertEqual([], rp.schema_errors(record))
        self.assertTrue(rp.schema_errors({**record, "extent": "most"}))
        self.assertTrue(rp.schema_errors({**record, "result": "copied"}))
        broken = json.loads(json.dumps(record))
        broken["inputs"][0]["type"]["target"] = "date"
        self.assertTrue(rp.schema_errors(broken))

    def test_take_match_never_refuses(self):
        rest, given = rp.take_match({"variable": "age", "proposal": {},
                                     "reference_match": {"result": "kept"}})
        self.assertEqual(({"variable": "age", "proposal": {}}, {"result": "kept"}),
                         (rest, given))
        same = {"variable": "age", "proposal": {}}
        self.assertEqual((same, None), rp.take_match(same))


# ---------------------------------------------------------------------------
# the run
# ---------------------------------------------------------------------------


MATCH = {
    "subnatid1": {"inputs": [{"reference": "Region", "target": "Region", "match": "same",
                              "label": "same"}],
                  "result": "kept", "note": "Kept from 2023."},
    "urban": {"inputs": [{"reference": "Urban_Rural", "target": "Urban_Rural",
                          "match": "same", "label": "same"}],
              "result": "kept_with_changes",
              "note": "Kept from 2023. The helper settled is not needed."},
}


class ReferenceScript(run_tests.Script):
    """The scripted agent of a run with a reference: each submit call of the
    Fill carries the reference_match of its variable (``matches``)."""

    def __init__(self):
        super().__init__()
        self.matches = dict(MATCH)
        self.systems: list[tuple[str, list]] = []

    def fill(self, opening):
        calls = super().fill(opening)
        return [(name, {**arguments, **(
            {"reference_match": self.matches[arguments["variable"]]}
            if arguments["variable"] in self.matches else {})})
                for name, arguments in calls]

    def factory(self, _provider, system, tools, dispatch, *, observer=None):
        self.systems.append((system, tools))
        return run_tests.ScriptedRunner(self, dispatch, observer)


class ReferenceRunTests(unittest.TestCase):
    """The GEO agent of the invented survey TST_2024_LFS, with and without
    the invented reference TST_2023_LFS beside it."""

    setUp = run_tests.SectionRunTests.setUp
    answers = run_tests.SectionRunTests.answers
    run_section = run_tests.SectionRunTests.run_section
    payload = run_tests.SectionRunTests.payload
    current = run_tests.SectionRunTests.current
    fills = run_tests.SectionRunTests.fills

    def plant_reference(self, urban_column="Urban_Rural"):
        return plant_survey(self.survey.parent, "TST", 2023, "LFS",
                            do_text=reference_do(2023, urban_column),
                            raw=reference_raw(urban_column),
                            versions={"icls_v": "ICLS-13"})

    def fill_system(self, script):
        """The system prompt and the tools of the fill session."""
        return next((system, tools) for system, tools in script.systems
                    if any(tool["name"] == proposal_transport.TOOL_NAME for tool in tools))

    def submit_tool(self, script):
        return next(tool for tool in self.fill_system(script)[1]
                    if tool["name"] == proposal_transport.TOOL_NAME)

    # -- a run with no reference ------------------------------------------

    def test_a_run_with_no_reference_keeps_its_prompt_tools_and_first_message(self):
        script = ReferenceScript()
        script.matches = {}
        code, lines = self.run_section(script, "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertNotIn("The reference is", text)
        self.assertFalse((self.work / rp.PAYLOAD_NAME).exists())
        system, tools = self.fill_system(script)
        self.assertNotIn("reference_harmonization", system)
        # The system prompt is the prompt of section-fill.md alone.
        # CHANGED (2026-11-14, Fill procedure): the Fill prompt gets the
        # ordered steps of a batch after its first paragraph
        # (prompt_with_procedure). It was section-fill.md alone.
        self.assertEqual(section_session.prompt_for_tools(
            section_session.prompt_for_section(
                section_session.prompt_with_procedure(
                    section_session.FILL_PROMPT.read_text(encoding="utf-8")),
                "GEO", ["subnatid1", "urban"]), tools), system)
        tool = self.submit_tool(script)
        self.assertEqual(proposal_transport.section_tool_schema(["subnatid1", "urban"]),
                         tool)
        self.assertNotIn("reference_match", tool["input_schema"]["properties"])
        opening = self.fills(script)[0]["opening"]
        self.assertNotIn(rp.EVIDENCE_KEY, opening["evidence"])
        self.assertNotIn(rp.FIND_KEY, json.dumps(opening))
        for variable in ("subnatid1", "urban"):
            self.assertFalse((self.current(variable) / rp.MATCH_NAME).exists())
            self.assertEqual([], proposal_review.reference_note_lines(
                self.current(variable)))

    def test_the_fill_prompt_file_holds_no_reference_passage(self):
        # CHANGED (2026-11-12, join of release 24): the test compared the
        # fill prompt with the bytes of the base commit e32dcf01. In release
        # 24 the document search and the weights fix change section-fill.md
        # on purpose, so the bytes of the base commit no longer hold. The
        # test now reads the current file. It checks that the file holds no
        # word and no passage of the reference, and that a fill with a
        # reference adds only the passage.
        now = section_session.FILL_PROMPT.read_text(encoding="utf-8")
        self.assertNotIn("reference_harmonization", now)
        # The passage of a fill with a reference goes before the first
        # passage of one section, and no other byte changes.
        passage = section_session.REFERENCE_PROMPT.read_text(encoding="utf-8")
        self.assertNotIn(passage.strip(), now)
        kept = section_session.prompt_with_reference(now)
        self.assertIn("The evidence holds `reference_harmonization`.", passage)
        self.assertEqual(len(now) + len(passage), len(kept))
        self.assertEqual(now, kept.replace(passage, "", 1))
        self.assertLess(kept.index(passage), kept.index("<!-- section: "))

    def test_the_find_prompt_and_the_find_do_not_change_with_a_reference(self):
        plain = ReferenceScript()
        plain.matches = {}
        self.run_section(plain, "a", "a")
        find_plain = next(item for item in plain.sessions
                          if item["kind"] == "section_find_task")
        system_plain = plain.systems[0][0]
        # A second invented survey in a new folder gets the reference.
        other = type(self)(methodName="test_the_fill_gets_the_payload_of_its_variables")
        other.setUp()
        self.addCleanup(other.doCleanups)
        other.plant_reference()
        script = ReferenceScript()
        other.run_section(script, "a", "a")
        found = next(item for item in script.sessions
                     if item["kind"] == "section_find_task")
        self.assertEqual(system_plain, script.systems[0][0])
        self.assertEqual(sorted(find_plain["opening"]), sorted(found["opening"]))
        self.assertNotIn("reference", " ".join(found["opening"]))

    # -- a run with a reference -------------------------------------------

    def test_the_fill_gets_the_payload_of_its_variables(self):
        self.plant_reference()
        script = ReferenceScript()
        code, lines = self.run_section(script, "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(1, text.count(
            "The reference is TST_2023_LFS, 1 year before the target."))
        saved = rp.load(self.work)
        self.assertEqual("TST_2023_LFS", saved["reference_survey"])
        self.assertEqual(1, len(self.fills(script)))
        held = self.fills(script)[0]["opening"]["evidence"][rp.EVIDENCE_KEY]
        self.assertEqual(("TST_2023_LFS", 2023),
                         (held["reference_survey"], held["reference_year"]))
        self.assertEqual(rp.NO_RUN_RECORDS, held["run_records"])
        self.assertEqual({"subnatid1", "urban"}, set(held["variables"]))
        self.assertEqual(saved["variables"]["urban"], held["variables"]["urban"])
        self.assertEqual("gen byte settled = Urban_Rural == 1",
                         held["variables"]["urban"]["helper_lines"])
        self.assertEqual("Type of settlement",
                         held["variables"]["urban"]["inputs"][0]["profile"]["label"])
        system, _tools = self.fill_system(script)
        self.assertIn("The evidence holds `reference_harmonization`.", system)
        self.assertIn("Give `reference_match` in the submit call", system)
        self.assertIn("reference_match",
                      self.submit_tool(script)["input_schema"]["properties"])
        # The proposal schema does not change: the tool still needs only the
        # variable and the proposal.
        self.assertEqual(proposal_transport.section_tool_schema(
            ["subnatid1", "urban"])["input_schema"]["required"],
            self.submit_tool(script)["input_schema"]["required"])

    def test_the_match_record_is_beside_the_proposal_and_in_the_card_notes(self):
        self.plant_reference()
        script = ReferenceScript()
        code, lines = self.run_section(script, "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        attempt = self.current("subnatid1")
        self.assertTrue((attempt / "proposal.json").is_file())
        record = json.loads((attempt / rp.MATCH_NAME).read_text(encoding="utf-8"))
        self.assertEqual([], rp.schema_errors(record))
        self.assertEqual(("subnatid1", "TST_2023_LFS", "full", "kept"), (
            record["gld_variable"], record["reference_survey"], record["extent"],
            record["result"]))
        item = record["inputs"][0]
        self.assertEqual({"reference": "numeric", "target": "numeric", "same": True},
                         item["type"])
        self.assertEqual({"reference": 3, "target": 3}, item["distinct_values"])
        self.assertEqual({"lost": [], "added": [], "renumbered": [], "relabeled": []},
                         item["codes"])
        # The proposal keeps its schema: it holds no part of the record.
        proposal = json.loads((attempt / "proposal.json").read_text(encoding="utf-8"))
        self.assertNotIn("reference_match", json.dumps(proposal))
        self.assertEqual(["Kept from 2023.",
                          "Extent of the match with TST_2023_LFS: full."],
                         proposal_review.reference_note_lines(attempt))
        self.assertIn("Kept from 2023.", text)
        self.assertIn("Extent of the match with TST_2023_LFS: full.", text)
        self.assertIn("The helper settled is not needed.", " ".join(text.split()))

    def test_an_invalid_match_record_does_not_block_the_proposal(self):
        self.plant_reference()
        script = ReferenceScript()
        script.matches = {"subnatid1": {"result": "copied"}}
        code, lines = self.run_section(script, "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("GEO proposals received: 2 of 2", text)
        for variable in ("subnatid1", "urban"):
            attempt = self.current(variable)
            self.assertTrue((attempt / proposal_review.APPROVAL_RECORD).is_file())
            record = json.loads((attempt / rp.MATCH_NAME).read_text(encoding="utf-8"))
            self.assertIs(False, record["given"])
            notes = proposal_review.reference_note_lines(attempt)
            self.assertEqual(["The agent gave no match record for the reference "
                              "TST_2023_LFS."], notes)
            self.assertIsInstance(notes[0], proposal_review.FlagNote)
        self.assertIn("The agent gave no match record for the reference", text)

    # -- the fallback of the Find -----------------------------------------

    def test_a_no_source_variable_stays_in_the_fill_with_the_reference_columns(self):
        self.plant_reference()
        script = ReferenceScript()
        script.no_source = {"urban"}
        code, lines = self.run_section(script, "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("urban: the find gave no source. The fill gets the column "
                      "Urban_Rural from the reference TST_2023_LFS.", text)
        opening = self.fills(script)[0]["opening"]
        self.assertEqual(["subnatid1", "urban"],
                         [task["variable"] for task in opening["tasks"]["variables"]])
        self.assertEqual({"columns": ["Urban_Rural"], "question_ids": []},
                         opening["evidence"]["shortlist"]["urban"])
        self.assertIn("Urban_Rural",
                      [row.get("variable") or row.get("name")
                       for row in opening["evidence"]["columns"]])
        held = opening["evidence"][rp.EVIDENCE_KEY]["variables"]
        self.assertIs(True, held["urban"]["columns_from_reference"])
        self.assertNotIn("columns_from_reference", held["subnatid1"])
        task = json.loads((self.current("urban") / "task.json").read_text())
        self.assertNotIn("origin", task)
        self.assertIn("GEO proposals received: 2 of 2", text)

    def test_a_failed_find_keeps_its_variables_in_the_fill(self):
        self.plant_reference()
        script = ReferenceScript()
        script.find_calls = lambda opening: [("submit_section_find", {
            "questions": [], "shortlist": {}})]
        # The empty line answers the retry question of the failed find.
        code, lines = self.run_section(script, "", "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("The GEO find gave no valid result. Its variables go to the fill "
                      "with the columns of the reference TST_2023_LFS.", text)
        self.assertNotIn("Its variables get unresolved cards.", text)
        self.assertEqual(1, len(self.fills(script)))
        opening = self.fills(script)[0]["opening"]
        self.assertEqual(["subnatid1", "urban"],
                         [task["variable"] for task in opening["tasks"]["variables"]])
        self.assertEqual({"columns": ["Region"], "question_ids": []},
                         opening["evidence"]["shortlist"]["subnatid1"])
        for variable in ("subnatid1", "urban"):
            task = json.loads((self.current(variable) / "task.json").read_text())
            self.assertNotIn("origin", task)
            self.assertTrue((self.current(variable) / rp.MATCH_NAME).is_file())

    def test_with_no_reference_a_failed_find_gives_the_cards_of_before(self):
        script = ReferenceScript()
        script.matches = {}
        script.find_calls = lambda opening: [("submit_section_find", {
            "questions": [], "shortlist": {}})]
        code, lines = self.run_section(script, "", "k", "k")
        text = "\n".join(lines)
        self.assertIn("The GEO find gave no valid result. Its variables get "
                      "unresolved cards.", text)
        self.assertEqual([], self.fills(script))
        for variable in ("subnatid1", "urban"):
            task = json.loads((self.current(variable) / "task.json").read_text())
            self.assertEqual("find_failed", task["origin"])
            proposal = json.loads((self.current(variable) / "proposal.json").read_text())
            self.assertNotIn("The reference", proposal["limitations"][0]["issue"])

    def test_a_reference_column_that_this_year_does_not_have_leaves_the_card(self):
        # The reference block of urban reads Settlement, which this year
        # does not have.
        self.plant_reference(urban_column="Settlement")
        script = ReferenceScript()
        script.no_source = {"urban"}
        script.matches = {"subnatid1": MATCH["subnatid1"]}
        code, lines = self.run_section(script, "a", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        opening = self.fills(script)[0]["opening"]
        self.assertEqual(["subnatid1"],
                         [task["variable"] for task in opening["tasks"]["variables"]])
        attempt = self.current("urban")
        self.assertEqual("no_source",
                         json.loads((attempt / "task.json").read_text())["origin"])
        proposal = json.loads((attempt / "proposal.json").read_text())
        self.assertEqual(
            geo.NO_SOURCE_REASON + " The reference TST_2023_LFS used the column "
            "Settlement for this variable. This dataset does not have it with the same "
            "name and label.", proposal["limitations"][0]["issue"])


if __name__ == "__main__":
    unittest.main()
