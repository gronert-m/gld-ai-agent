"""Tests of the category thesaurus module (thesaurus.py).

Added (2026-10-08, category thesaurus, step 1a). Owner, 2026-10-08: "Yes so
we have some kind of thesaurus". The tests point thesaurus.ROOT at a
temporary folder, except the check of the real folder. Every survey,
column, label, code and approval in here is invented. No model call and no
network call happen. Each rule is tested in both directions.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

from jsonschema import Draft7Validator  # noqa: E402

import plan_page  # noqa: E402
import schema_catalog  # noqa: E402
import thesaurus  # noqa: E402

APPROVAL = {"by": "owner", "date": "2026-10-09",
            "words": "Yes (invented words of an approval)"}
EARLIER = ("AAA_2020_LFS", "AAA_2021_LFS")


def entry(name, code, *texts, kind="past_do_files", surveys=EARLIER):
    """One invented entry. A do-file entry lists the surveys with a line."""
    source = {"kind": kind, "reference": "an invented reference"}
    if kind == "past_do_files":
        source["surveys"] = [
            {"survey": survey, "column": "Status", "code": str(code),
             "do_file": f"{survey}_V01_M_V01_A_GLD_ALL.do", "line": 10}
            for survey in surveys]
    if kind == "card_approval":
        source["surveys"] = [{"survey": survey, "column": "Status",
                              "code": str(code), "attempt": "attempt-0001"}
                             for survey in surveys]
    return {"id": name, "gld_code": code,
            "labels": [{"text": text, "language": "en"} for text in texts],
            "source": source, "approval": dict(APPROVAL)}


def empstat_file():
    return {"schema_version": "1", "variable": "empstat", "entries": [
        entry("paid_worker", 1, "Paid worker", "Worker for a wage"),
        entry("family_helper", 2, "Helper in the family business/farm"),
        # Seen only in the survey of the fill below: its answer key.
        entry("own_account", 4, "Works on own account",
              surveys=("AAA_2023_LFS",)),
        entry("other_rule", 5, "Something else", kind="owner_rule"),
    ]}


def value(code, label, source="assembled_data"):
    return {"raw_value": code, "effective_value_label": label,
            "value_label_source": source, "n_obs": 5}


def evidence(categories, columns=("Status",), variable="empstat"):
    return {"shortlist": {variable: {"columns": list(columns),
                                     "question_ids": []}},
            "categories": categories}


def status_row(*values, status="enumerated", kind="numeric"):
    return {"status": status, "kind": kind, "values": list(values)}


class FolderCase(unittest.TestCase):
    """A case with thesaurus.ROOT in a temporary folder."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "thesaurus"
        self.root.mkdir()
        patch = mock.patch.object(thesaurus, "ROOT", self.root)
        patch.start()
        self.addCleanup(patch.stop)

    def write(self, document, name="empstat.json"):
        (self.root / name).write_text(json.dumps(document), encoding="utf-8")


class TheRealFolderTests(unittest.TestCase):
    def test_the_schema_is_a_draft_7_schema(self):
        schema = json.loads(thesaurus.SCHEMA_PATH.read_text(encoding="utf-8"))
        Draft7Validator.check_schema(schema)
        self.assertEqual("urn:gld:thesaurus:1", schema["$id"])
        self.assertEqual(schema_catalog.ROOT / "thesaurus", thesaurus.ROOT)

    def test_each_file_of_the_folder_passes_the_check(self):
        for name, faults in thesaurus.check_all().items():
            with self.subTest(file=name):
                self.assertEqual([], faults)

    def test_the_folder_is_not_a_section_of_the_plan_page(self):
        self.assertNotIn("thesaurus",
                         plan_page.section_codes(schema_catalog.ROOT))


class TheCheckTests(unittest.TestCase):
    def broken(self, change):
        document = empstat_file()
        change(document)
        return thesaurus.check(document, "empstat.json")

    def test_a_good_file_and_a_complete_card_pair_pass(self):
        self.assertEqual([], thesaurus.check(empstat_file(), "empstat.json"))
        document = empstat_file()
        document["entries"].append(entry("card_pair", 3, "Has staff (invented)",
                                         kind="card_approval",
                                         surveys=("AAA_2025_LFS",)))
        self.assertEqual([], thesaurus.check(document, "empstat.json"))

    def test_each_broken_file_fails_with_its_line(self):
        def first(document):
            return document["entries"][0]

        cases = {
            "an entry with no approval":
                (lambda d: first(d).pop("approval"), "'approval' is a required"),
            "a do-file survey with no line":
                (lambda d: first(d)["source"]["surveys"][0].pop("line"),
                 "'line' is a required"),
            "a card pair with no attempt":
                (lambda d: first(d)["source"].update(kind="card_approval"),
                 "'attempt' is a required"),
            "a label with no language":
                (lambda d: first(d)["labels"][0].pop("language"),
                 "'language' is a required"),
            "a variable that is not a category variable":
                (lambda d: d.update(variable="age"),
                 "age is not a category variable"),
            "a code outside the contract":
                (lambda d: first(d).update(gld_code=9),
                 "paid_worker: 9 is not a code of the contract of empstat"),
            "a repeated id":
                (lambda d: d["entries"][1].update(id="paid_worker"),
                 "paid_worker: the id repeats"),
            "one folded label in two entries":
                (lambda d: d["entries"][1]["labels"].append(
                    {"text": "PAID WORKER", "language": "en"}),
                 'the label "PAID WORKER" is also in paid_worker'),
            "a label that folds to nothing":
                (lambda d: first(d)["labels"].append(
                    {"text": "...", "language": "und"}),
                 "folds to nothing"),
        }
        for name, (change, words) in cases.items():
            with self.subTest(case=name):
                faults = self.broken(change)
                self.assertTrue(faults, name)
                self.assertIn(words, faults[0])
        faults = thesaurus.check(empstat_file(), "marital.json")
        self.assertEqual(["the file name is not empstat.json"], faults)


class TheFoldTests(unittest.TestCase):
    def test_equal_labels_fold_equal(self):
        equal = [
            ("As a trainee, intern", "AS A TRAINEE / INTERN", None),
            ("As a trainee, intern", "4. As a trainee, intern", "4"),
            ("As a trainee, intern", "4) As a trainee, intern", "4"),
            ("As a trainee, intern", "04 As a trainee, intern", "4"),
            ("Empleado doméstico", "empleado domestico", None),
            ("Members of producers’ groups", "Members of producersâ€™ groups", None),
            ("Helper in the family business/farm",
             "Helper in the family business_farm", None),
        ]
        for left, right, code in equal:
            with self.subTest(right=right):
                self.assertEqual(thesaurus.fold(left), thesaurus.fold(right, code))
                self.assertTrue(thesaurus.fold(left))

    def test_different_labels_stay_different(self):
        # Invented Hindi words: the vowel mark changes the word, so it stays.
        self.assertNotEqual(thesaurus.fold("पुत्र"), thesaurus.fold("पुत्री"))
        self.assertNotEqual(thesaurus.fold("Employee"), thesaurus.fold("Employer"))
        # A range keeps its first number: "2-4" with the code 2 is "2 4".
        self.assertEqual("2 4", thesaurus.fold("2-4", "2"))
        self.assertNotEqual(thesaurus.fold("4"), thesaurus.fold("2-4", "2"))
        # Only a leading copy of the code goes.
        self.assertEqual("3 as a trainee", thesaurus.fold("3. As a trainee", "4"))


class TheLookupTests(FolderCase):
    def test_an_enumerated_column_matches_by_its_folded_labels(self):
        self.write(empstat_file())
        found, record = thesaurus.matches("empstat", evidence({"Status": status_row(
            value(1.0, "PAID WORKER"), value(3, "1. Helper in the family business/farm"),
            value(7, "Unknown words"))}), "AAA_2024_LFS")
        self.assertEqual([{"column": "Status", "stored_code": "1",
                           "label": "PAID WORKER", "gld_code": 1}], found)
        self.assertEqual(1, len(record["matches"]))
        self.assertEqual("paid_worker", record["matches"][0]["entry"])
        self.assertEqual("2 GLD do-files (AAA_2020_LFS to AAA_2021_LFS)",
                         record["matches"][0]["source"])
        self.assertEqual("2026-10-09", record["matches"][0]["approved"])
        self.assertIsNone(record["skipped"])
        self.assertEqual("AAA_2024_LFS", record["survey"])
        # The leading copy of the code goes only for its own code: 3 is not 1.
        found, _ = thesaurus.matches("empstat", evidence({"Status": status_row(
            value(1, "1. Helper in the family business/farm"))}), "AAA_2024_LFS")
        self.assertEqual([2], [item["gld_code"] for item in found])

    def test_a_withheld_column_a_blank_label_and_a_label_that_is_not_a_label_never_match(self):
        self.write(empstat_file())
        self.assertEqual([], thesaurus.matches("empstat", evidence({"Status": status_row(
            value(1, "Paid worker"), status="withheld")}), "AAA_2024_LFS")[0])
        self.assertEqual([], thesaurus.matches("empstat", evidence({"Status": status_row(
            value(1, ""), value(2, "   "))}), "AAA_2024_LFS")[0])
        # The four sources of categorical_profiles.schema.json whose label is
        # not a label of the survey.
        skipped = ("model_proposal_unsure", "missing", "conflict", "rejected")
        self.assertEqual(set(skipped), thesaurus.NOT_A_LABEL)
        for source in skipped:
            with self.subTest(source=source):
                self.assertEqual([], thesaurus.matches(
                    "empstat", evidence({"Status": status_row(
                        value(1, "Paid worker", source))}), "AAA_2024_LFS")[0])
        for source in ("assembled_data", "human_reviewed", "model_proposal_sure"):
            with self.subTest(source=source):
                self.assertEqual(1, len(thesaurus.matches(
                    "empstat", evidence({"Status": status_row(
                        value(1, "Paid worker", source))}), "AAA_2024_LFS")[0]))

    def test_only_shortlisted_columns_match(self):
        self.write(empstat_file())
        rows = {"Status": status_row(value(1, "Paid worker")),
                "Other": status_row(value(1, "Paid worker"))}
        found, _ = thesaurus.matches("empstat", evidence(rows, columns=("Other",)),
                                     "AAA_2024_LFS")
        self.assertEqual(["Other"], [item["column"] for item in found])
        no_source = {"shortlist": {"empstat": {"no_source": True, "reason": "x"}},
                     "categories": rows}
        self.assertEqual([], thesaurus.matches("empstat", no_source,
                                               "AAA_2024_LFS")[0])

    def test_the_answer_key_of_the_current_survey_gives_no_match(self):
        self.write(empstat_file())
        rows = {"Status": status_row(value(4, "Works on own account"))}
        for current in ("AAA_2023_LFS_V01_M", "AAA_2023_LFS"):
            with self.subTest(current=current):
                self.assertEqual([], thesaurus.matches(
                    "empstat", evidence(rows), current)[0])
        found, record = thesaurus.matches("empstat", evidence(rows), "AAA_2024_LFS")
        self.assertEqual([4], [item["gld_code"] for item in found])
        self.assertEqual("1 GLD do-file (AAA_2023_LFS)",
                         record["matches"][0]["source"])

    def test_the_source_words_leave_out_the_current_survey(self):
        self.write(empstat_file())
        rows = {"Status": status_row(value(1, "Paid worker"))}
        _, record = thesaurus.matches("empstat", evidence(rows), "AAA_2021_LFS_V02_M")
        self.assertEqual("1 GLD do-file (AAA_2020_LFS)",
                         record["matches"][0]["source"])
        self.assertEqual("AAA_2021_LFS", record["survey"])

    def test_an_owner_rule_with_no_survey_matches_for_every_survey(self):
        self.write(empstat_file())
        rows = {"Status": status_row(value(9, "SOMETHING ELSE"))}
        for current in ("AAA_2020_LFS", "BBB_1999_HIES_V01_M", None):
            with self.subTest(current=current):
                found, record = thesaurus.matches("empstat", evidence(rows), current)
                self.assertEqual([5], [item["gld_code"] for item in found])
                self.assertEqual("an owner rule", record["matches"][0]["source"])

    def test_no_file_gives_no_match_and_no_record(self):
        rows = {"Status": status_row(value(1, "Paid worker"))}
        self.assertEqual(([], None), thesaurus.matches("empstat", evidence(rows),
                                                       "AAA_2024_LFS"))

    def test_a_broken_file_gives_no_match_and_a_skipped_record(self):
        rows = {"Status": status_row(value(1, "Paid worker"))}
        document = empstat_file()
        document["entries"][0]["gld_code"] = 9
        self.write(document)
        found, record = thesaurus.matches("empstat", evidence(rows), "AAA_2024_LFS")
        self.assertEqual([], found)
        self.assertIn("9 is not a code of the contract", record["skipped"])
        self.assertEqual([], record["matches"])
        (self.root / "empstat.json").write_text("{not json", encoding="utf-8")
        found, record = thesaurus.matches("empstat", evidence(rows), "AAA_2024_LFS")
        self.assertEqual([], found)
        self.assertEqual("the file is not JSON: JSONDecodeError", record["skipped"])
        self.assertEqual({"empstat.json": ["the file is not JSON: JSONDecodeError"]},
                         thesaurus.check_all())

    def test_a_check_that_cannot_run_gives_no_match_and_a_skipped_record(self):
        # The schema file is missing: the fill must run, with no match.
        self.write(empstat_file())
        rows = {"Status": status_row(value(1, "Paid worker"))}
        with mock.patch.object(thesaurus, "SCHEMA_PATH", self.root / "absent.json"):
            found, record = thesaurus.matches("empstat", evidence(rows),
                                              "AAA_2024_LFS")
        self.assertEqual([], found)
        self.assertEqual("the check failed: FileNotFoundError", record["skipped"])

    def test_the_slice_holds_only_variables_with_a_match(self):
        self.write(empstat_file())
        self.write({"schema_version": "1", "variable": "contract", "entries": [
            entry("written", 1, "On paper (invented)")]}, "contract.json")
        rows = {"Status": status_row(value(1, "Paid worker")),
                "Deal": status_row(value(1, "Spoken only (invented)"))}
        found, records = thesaurus.fill_slice({
            "shortlist": {"empstat": {"columns": ["Status"]},
                          "contract": {"columns": ["Deal"]},
                          "ocusec": {"columns": ["Status"]}},
            "categories": rows}, ["empstat", "contract", "ocusec"], "AAA_2024_LFS")
        self.assertEqual(["rules", "matches"], list(found))
        self.assertEqual(list(thesaurus.RULES), found["rules"])
        self.assertEqual(["empstat"], list(found["matches"]))
        self.assertEqual(["empstat", "contract"], list(records))
        self.assertEqual([], records["contract"]["matches"])
        # A folder outside the repository gives the file name as the ref.
        self.assertEqual("empstat.json", records["empstat"]["file"]["ref"])
        self.assertEqual(64, len(records["empstat"]["file"]["sha256"]))
        empty, none = thesaurus.fill_slice({"shortlist": {}, "categories": {}},
                                           ["ocusec"], "AAA_2024_LFS")
        self.assertEqual(({}, {}), (empty, none))


class TheChangesTests(unittest.TestCase):
    def test_the_argument_goes_out_and_the_valid_items_stay(self):
        arguments = {"variable": "empstat", "proposal": {"a": 1},
                     "thesaurus_changes": [
                         {"column": "Status", "stored_code": "1",
                          "reason": " The form shows a wage. "},
                         {"column": "Status", "stored_code": 3.0,
                          "reason": "Invented reason."},
                         {"column": "Status", "stored_code": "2"},
                         {"column": "Status", "stored_code": "2", "reason": "",
                          },
                         {"column": "Status", "stored_code": True,
                          "reason": "A flag is not a code."},
                         {"column": "Status", "stored_code": "2",
                          "reason": "x" * 301},
                         {"column": "Status", "stored_code": "2",
                          "reason": "ok", "extra": 1},
                         "not an item"]}
        rest, changes = thesaurus.take_changes(arguments)
        self.assertEqual({"variable": "empstat", "proposal": {"a": 1}}, rest)
        self.assertEqual([{"column": "Status", "stored_code": "1",
                           "reason": "The form shows a wage."},
                          {"column": "Status", "stored_code": "3",
                           "reason": "Invented reason."}], changes)
        self.assertIn("thesaurus_changes", arguments)

    def test_a_malformed_list_is_dropped(self):
        for items in ("text", {"column": "Status"}, None,
                      [{"column": "S", "stored_code": "1", "reason": "r"}] * 51):
            with self.subTest(items=str(items)[:30]):
                rest, changes = thesaurus.take_changes(
                    {"variable": "empstat", "proposal": {}, "thesaurus_changes": items})
                self.assertEqual({"variable": "empstat", "proposal": {}}, rest)
                self.assertEqual([], changes)

    def test_arguments_with_no_changes_stay_the_same_object(self):
        arguments = {"variable": "empstat", "proposal": {}}
        rest, changes = thesaurus.take_changes(arguments)
        self.assertIs(arguments, rest)
        self.assertEqual([], changes)


class TheRecordTests(FolderCase):
    def test_used_and_read_used(self):
        record = {"schema_version": "1", "variable": "empstat",
                  "survey": "AAA_2024_LFS", "file": {"ref": "empstat.json",
                                                     "sha256": "0" * 64},
                  "skipped": None, "matches": [], "changes": []}
        changes = [{"column": "Status", "stored_code": "1", "reason": "r"}]
        written = thesaurus.used(record, changes)
        self.assertEqual(changes, written["changes"])
        self.assertEqual([], record["changes"])
        folder = self.root / "attempt"
        folder.mkdir()
        self.assertIsNone(thesaurus.read_used(folder))
        (folder / thesaurus.USED_FILE).write_text(json.dumps(written), encoding="utf-8")
        self.assertEqual(written, thesaurus.read_used(folder))
        for broken in ("{", json.dumps([]), json.dumps({**written, "schema_version": "2"}),
                       json.dumps({**written, "matches": None})):
            with self.subTest(broken=broken[:20]):
                (folder / thesaurus.USED_FILE).write_text(broken, encoding="utf-8")
                self.assertIsNone(thesaurus.read_used(folder))

    def test_the_source_words_of_each_kind(self):
        current = "AAA_2024_LFS"
        self.assertEqual("an owner rule", thesaurus.source_words(
            entry("a", 1, "x", kind="owner_rule"), current))
        self.assertEqual("a VAR page", thesaurus.source_words(
            entry("a", 1, "x", kind="var_page"), current))
        self.assertEqual("the GLD manual", thesaurus.source_words(
            entry("a", 1, "x", kind="gld_manual"), current))
        self.assertEqual("the card of AAA_2022_LFS", thesaurus.source_words(
            entry("a", 1, "x", kind="card_approval",
                  surveys=("AAA_2022_LFS", current)), current))
        self.assertEqual("3 GLD do-files (AAA_2018_LFS to AAA_2022_LFS)",
                         thesaurus.source_words(entry(
                             "a", 1, "x", surveys=("AAA_2022_LFS", "AAA_2018_LFS",
                                                   "AAA_2020_LFS", current)),
                             current))
        self.assertEqual(copy.deepcopy(APPROVAL), entry("a", 1, "x")["approval"])


if __name__ == "__main__":
    unittest.main()
