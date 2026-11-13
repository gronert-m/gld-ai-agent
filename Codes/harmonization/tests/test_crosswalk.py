"""The crosswalk step: the operation crosswalk and its bundled tables (build D2b).

Added (2026-10-04, build D2b, item 7 of BUILD-PLAN.md section D: "The
crosswalk step (four-digit NACE to ISIC)"). Owner, 2026-10-04: "1 2 6 7 ... I
think pretty much they are all important". The agent names a bundled
correspondence table, and code maps each source code through it. A code
with one target gets that code. A code with two or more targets (a split
code) stays blank and counts, because the bundled tables hold no weights.
A code that is not in the table stays blank and counts. The card gives the
codes and the people of each group.

The three tables are the real public tables in Codes/tools/resources. Every
column, code and value of a survey in here is invented. No model call and
no network call happen. Each rule is tested in both directions. The Stata
runs are in test_construction_stata_parity.py.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

from jsonschema import ValidationError  # noqa: E402

import code_built  # noqa: E402
import constructions  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import schema_catalog as catalog  # noqa: E402
import section_session  # noqa: E402
import specialized_checks  # noqa: E402
from test_schema_catalog import base, classification, source  # noqa: E402
from test_template_adapter import output_schema, render  # noqa: E402

NAN = float("nan")
TOOLS = constructions.classifications
RESOURCES = TOOLS.RESOURCES
# The SHA-256 of each bundled table, as Codes/tools/resources/README.md
# records it.
TABLE_SHA256 = {
    "NACE2_ISIC4.txt": "1220d7f920783418b82d0da6d35cf90a31d69efae47e41835417f5a3bdd5ebfe",
    "ISIC31_ISIC4.txt": "5edbf40aa5e75dd778782896dc2054a76bcd252c2fbad9f704d00a883a3f66a5",
    "from_isco_88_to_isco_08_direct.txt":
        "1c0b0e733c451dd938a6f79ee18d77b8b20e9f8c8f9707606505766a4c58debe",
}


def crosswalk_proposal(variable="industrycat_isic", table="nace2_isic4",
                       column="raw_value", missing=()):
    """An invented crosswalk proposal: the codes of ``column`` go through the
    bundled ``table``."""
    proposal = classification(variable)
    candidate = proposal["domain"]["source_selection"]["candidates"][0]
    candidate.update(id="crosswalk-source", source_id=column,
                     transformation="documented_crosswalk", target_detail_digits=4)
    proposal["domain"]["source_selection"]["selected_candidate_id"] = "crosswalk-source"
    proposal["domain"]["crosswalk"] = {
        "availability": "available", "reference": table,
        "reason": "The invented codes are in another classification."}
    proposal["sources"] = [{**source(column), "missing_codes": list(missing)}]
    proposal["construction"] = {
        "strategy": "classification_crosswalk", "operation": "crosswalk",
        "source_id": column, "table": table, "split_rule": "unresolved",
        "evidence_refs": ["e1"],
        "explanation": "The invented codes go through the bundled table."}
    return proposal


def independent_links(table):
    """The links of one table, read in the test with the csv module only
    (an independent form of classifications.crosswalk_links)."""
    found: dict[str, set[str]] = {}
    if table == "nace2_isic4":
        text = (RESOURCES / "NACE2_ISIC4.txt").read_text(encoding="utf-8-sig")
        for row in csv.DictReader(io.StringIO(text)):
            if re.fullmatch(r"\d\d\.\d\d", row["NACE2code"]):
                found.setdefault(row["NACE2code"].replace(".", ""), set()).add(
                    row["ISIC4code"])
    elif table == "isic31_isic4":
        text = (RESOURCES / "ISIC31_ISIC4.txt").read_text(encoding="utf-8-sig")
        for row in csv.DictReader(io.StringIO(text)):
            found.setdefault(row["ISIC31code"], set()).add(row["ISIC4code"])
    else:
        text = (RESOURCES / "from_isco_88_to_isco_08_direct.txt").read_text()
        reader = csv.reader(io.StringIO(text), delimiter=";")
        next(reader)
        for row in reader:
            found.setdefault(row[1].zfill(4), set()).add(row[0].zfill(4))
    return found


class TheBundledTableTests(unittest.TestCase):
    def test_each_table_is_byte_identical_to_its_source(self):
        for name, digest in TABLE_SHA256.items():
            with self.subTest(name=name):
                data = (RESOURCES / name).read_bytes()
                self.assertEqual(digest, hashlib.sha256(data).hexdigest())
        readme = (RESOURCES / "README.md").read_text(encoding="utf-8")
        for name, digest in TABLE_SHA256.items():
            with self.subTest(readme=name):
                self.assertIn(f"`{name}`", readme)
                self.assertIn(digest, readme)
        # The two UNSD files keep their CRLF line ends: .gitattributes
        # leaves them as they are.
        self.assertIn(b"\r\n", (RESOURCES / "NACE2_ISIC4.txt").read_bytes())
        attributes = (HERE.parents[2] / ".gitattributes").read_text()
        self.assertIn("Codes/tools/resources/NACE2_ISIC4.txt -text", attributes)
        self.assertIn("Codes/tools/resources/ISIC31_ISIC4.txt -text", attributes)

    def test_the_catalog_and_the_tool_name_the_same_tables(self):
        self.assertEqual(set(catalog.CROSSWALK_TABLES), set(TOOLS.CROSSWALK_FILES))
        for name, table in catalog.CROSSWALK_TABLES.items():
            with self.subTest(table=name):
                self.assertEqual(table.target, TOOLS.CROSSWALK_FILES[name].target)
                self.assertIn(table.variable, catalog.OPERATIONS["crosswalk"].variables)

    def test_the_links_equal_an_independent_read(self):
        counts = {}
        for name in catalog.CROSSWALK_TABLES:
            with self.subTest(table=name):
                links = TOOLS.crosswalk_links(name)
                expected = independent_links(name)
                self.assertEqual({code: tuple(sorted(targets))
                                  for code, targets in expected.items()}, links)
                counts[name] = (len(links),
                                sum(len(targets) > 1 for targets in links.values()))
        # NACE Rev. 2 classes sit inside ISIC Rev. 4 classes, so no class
        # splits. ISIC Rev. 3.1 and ISCO-88 have many split codes.
        self.assertEqual({"nace2_isic4": (615, 0), "isic31_isic4": (298, 170),
                          "isco88_isco08": (389, 168)}, counts)

    def test_every_code_is_in_the_bundled_list_of_its_version(self):
        isic, isco = TOOLS.code_lists("isic"), TOOLS.code_lists("isco")
        lists = {**isic, **isco}
        sources = {"isic31_isic4": "isic_3.1", "isco88_isco08": "isco_1988"}
        for name, table in catalog.CROSSWALK_TABLES.items():
            with self.subTest(table=name):
                links = TOOLS.crosswalk_links(name)
                targets = {code for codes in links.values() for code in codes}
                self.assertEqual(set(), targets - lists[table.target])
                if name in sources:
                    self.assertEqual(set(), set(links) - lists[sources[name]])
                self.assertTrue(all(re.fullmatch(r"[0-9]{4}", code)
                                    for code in [*links, *targets]))

    def test_a_changed_byte_stops_the_table(self):
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder) / "NACE2_ISIC4.txt"
            data = (RESOURCES / "NACE2_ISIC4.txt").read_bytes()
            copy.write_bytes(data.replace(b'"01.11",0,"0111"', b'"01.11",0,"0112"'))
            with mock.patch.object(TOOLS, "RESOURCES", Path(folder)):
                TOOLS.crosswalk_links.cache_clear()
                try:
                    with self.assertRaisesRegex(ValueError, "changed"):
                        TOOLS.crosswalk_links("nace2_isic4")
                finally:
                    TOOLS.crosswalk_links.cache_clear()
        # The other direction: the bundled file reads.
        self.assertEqual(("0111",), TOOLS.crosswalk_links("nace2_isic4")["0111"])
        with self.assertRaisesRegex(ValueError, "not a bundled"):
            TOOLS.crosswalk_links("nic2008_isic4")


class ThePythonFormTests(unittest.TestCase):
    def links(self, table="nace2_isic4"):
        return constructions.crosswalk_links(
            {"table": table, "split_rule": "unresolved"},
            catalog.CROSSWALK_TABLES[table].variable)

    def test_a_code_with_one_target_gets_that_target(self):
        links = self.links()
        cases = (("01.11", "0111"), ("0111", "0111"), (111.0, "0111"), (" 47.11 ", "4711"),
                 (4711.0, "4711"), ("4711", "4711"), ("1.11", "0111"), ("86.21", "8620"))
        for value, expected in cases:
            with self.subTest(value=value):
                self.assertEqual((expected, False), constructions.crosswalk_value(value, links))

    def test_a_split_code_stays_blank_and_counts(self):
        links = self.links("isic31_isic4")
        self.assertGreater(len(links["0111"]), 1)
        self.assertEqual((None, True), constructions.crosswalk_value("0111", links))
        # The other direction: a code with one target maps.
        self.assertEqual(("0150", False), constructions.crosswalk_value(130.0, links))

    def test_a_code_that_is_not_in_the_table_stays_blank_and_counts(self):
        links = self.links()
        for value in ("99.99", "9999", "0000", 0.0, "A1", 1.5, -5.0, "12345", 12345.0,
                      "01.1", "1.1.1", float(2 ** 53)):
            with self.subTest(value=value):
                self.assertEqual((None, True), constructions.crosswalk_value(value, links))

    def test_a_blank_and_a_declared_missing_code_stay_blank_and_do_not_count(self):
        links = self.links()
        for value in (None, NAN, "", "  "):
            with self.subTest(value=value):
                self.assertEqual((None, False), constructions.crosswalk_value(value, links))
        self.assertEqual((None, False), constructions.crosswalk_value("99.99", links, ["99.99"]))
        self.assertEqual((None, False), constructions.crosswalk_value(9999.0, links, [9999]))

    def test_a_table_of_another_variable_or_another_rule_is_refused(self):
        with self.assertRaisesRegex(constructions.OperationError, "not a table of"):
            constructions.crosswalk_links({"table": "isco88_isco08",
                                           "split_rule": "unresolved"}, "industrycat_isic")
        with self.assertRaisesRegex(constructions.OperationError, "split rule"):
            constructions.crosswalk_links({"table": "nace2_isic4",
                                           "split_rule": "most_weight"}, "industrycat_isic")
        with self.assertRaisesRegex(constructions.OperationError, "not a table of"):
            constructions.crosswalk_links({"table": "nic2008_isic4",
                                           "split_rule": "unresolved"}, "industrycat_isic")


class TheExecutorTests(unittest.TestCase):
    def test_the_rows_and_the_crosswalk_counts(self):
        proposal = crosswalk_proposal(table="isic31_isic4", missing=["9998"])
        values = ["0130", "0111", "9999", "", "0130", "9998", "A1", "0111", "1511"]
        execution = executor.execute_variable(
            proposal, {"raw_value": values}, column_types={"raw_value": "string"})
        result = execution.result.after["industrycat_isic"]
        self.assertEqual(["0150", None, None, None, "0150", None, None, None, "1010"],
                         result)
        display = execution.display
        # 0111 twice (split), 9999 (not in the table), A1 (not a code).
        self.assertEqual(4, display["unmapped_rows"])
        summary = display["crosswalk"]
        self.assertEqual("isic31_isic4", summary["table"])
        self.assertEqual("unresolved", summary["split_rule"])
        self.assertEqual({"codes": 2, "rows": 3}, summary["one_target"])
        self.assertEqual({"codes": 1, "rows": 2,
                          "listed": [{"code": "0111", "rows": 2,
                                      "targets": len(TOOLS.crosswalk_links(
                                          "isic31_isic4")["0111"])}]},
                         summary["split"])
        self.assertEqual({"codes": 1, "rows": 1, "listed": [{"code": "9999", "rows": 1}]},
                         summary["not_in_table"])
        self.assertEqual(1, summary["not_a_code"])
        # A value that is not a code never shows: the summary has no "A1".
        self.assertNotIn("A1", json.dumps(summary))

    def test_another_operation_has_no_crosswalk_counts(self):
        proposal = classification("industrycat_isic")
        execution = executor.execute_variable(proposal, {"raw_value": ["8610"]},
                                              column_types={"raw_value": "string"})
        self.assertNotIn("crosswalk", execution.display)

    def test_the_result_record_keeps_the_counts_and_refuses_a_wrong_record(self):
        proposal = crosswalk_proposal()
        summary = constructions.crosswalk_summary(
            proposal, {"raw_value": ["01.11", "99.99"]}, [True, True])
        diagnostics = {"crosswalk": summary}
        review._check_crosswalk(diagnostics, proposal)
        for broken in ({**summary, "table": "isic31_isic4"},
                       {**summary, "one_target": {"codes": -1, "rows": 0}},
                       {**summary, "not_in_table": {"codes": 1, "rows": 1,
                                                    "listed": [{"code": "Alice",
                                                                "rows": 1}]}},
                       {**summary, "extra": 1}):
            with self.subTest(broken=broken):
                with self.assertRaises(review.ProposalReviewError):
                    review._check_crosswalk({"crosswalk": broken}, proposal)
        with self.assertRaises(review.ProposalReviewError):
            review._check_crosswalk(diagnostics, classification("industrycat_isic"))


class TheSchemaTests(unittest.TestCase):
    def validate(self, proposal):
        return catalog.validate_proposal(proposal, available_columns={"raw_value"})

    def test_each_table_of_the_variable_validates(self):
        for variable, table in (("industrycat_isic", "nace2_isic4"),
                                ("industrycat_isic", "isic31_isic4"),
                                ("occup_isco", "isco88_isco08")):
            with self.subTest(table=table):
                self.assertTrue(self.validate(crosswalk_proposal(variable, table))[
                    "schema_valid"])
        contract = json.loads((catalog.ROOT / "contract schema"
                               / "contract_industrycat_isic.json").read_text())
        self.assertIn("crosswalk", contract["x-gld"]["operations"])
        shapes = output_schema("occup_isco")["properties"]["construction"]["oneOf"]
        crosswalk = next(item for item in shapes
                         if item.get("properties", {}).get("operation", {}).get("const")
                         == "crosswalk")
        self.assertEqual(sorted(catalog.CROSSWALK_TABLES),
                         crosswalk["properties"]["table"]["enum"])
        self.assertNotIn("x-code-only", crosswalk)

    def test_a_wrong_table_version_or_reference_is_refused(self):
        wrong_table = crosswalk_proposal("industrycat_isic", "isco88_isco08")
        wrong_version = crosswalk_proposal()
        wrong_version["domain"]["target_revision"] = "isic_3.1"
        wrong_version["domain"]["inspection_request"]["reference_revisions"] = ["isic_3.1"]
        wrong_reference = crosswalk_proposal()
        wrong_reference["domain"]["crosswalk"]["reference"] = "isic31_isic4"
        not_available = crosswalk_proposal()
        not_available["domain"]["crosswalk"]["availability"] = "not_needed"
        wrong_rule = crosswalk_proposal()
        wrong_rule["construction"]["split_rule"] = "most_weight"
        two_digits = crosswalk_proposal()
        two_digits["domain"]["accepted_detail_digits"] = 2
        for proposal in (wrong_table, wrong_version, wrong_reference, not_available,
                         wrong_rule, two_digits):
            with self.subTest(proposal=proposal["construction"]["table"]):
                with self.assertRaises(ValidationError):
                    self.validate(proposal)

    def test_the_variables_that_keep_the_original_codes_get_no_crosswalk(self):
        # CHANGED (2026-11-12, section 10): the detailed codes of the second
        # job have the operation too, as their primary counterparts.
        self.assertEqual(("industrycat_isic", "occup_isco",
                          "industrycat_isic_2", "occup_isco_2"),
                         catalog.OPERATIONS["crosswalk"].variables)
        for variable in ("industry_orig", "occup_orig"):
            with self.subTest(variable=variable):
                contract = json.loads((catalog.ROOT / "contract schema"
                                       / f"contract_{variable}.json").read_text())
                self.assertNotIn("operations", contract["x-gld"])
        self.assertIn("crosswalk", section_session.executable_operations(
            ["industrycat_isic", "occup_isco", "industry_orig"])["occup_isco"])


class TheVersionRuleTests(unittest.TestCase):
    def test_a_crosswalk_sets_the_target_version_of_its_table(self):
        proposal = crosswalk_proposal()
        # The ISIC Rev. 4 codes 0111 and 1010 (of the NACE classes 01.11 and
        # 10.11) are in the isic_3 and isic_3.1 lists too; the full-match
        # rule would give isic_3. The table decides.
        choice = code_built.version_rule("industrycat_isic", proposal,
                                         {"raw_value": ["01.11", "10.11"]},
                                         ["0111", "1010"])
        self.assertEqual(("isic_4", None), (choice.version, choice.flag))
        self.assertEqual("the crosswalk table nace2_isic4 gives isic_4 codes", choice.basis)
        self.assertEqual("the crosswalk table", code_built.version_source(choice, proposal))
        # The other direction: without the crosswalk the same codes give the
        # earlier version.
        plain = classification("industrycat_isic")
        plain["construction"]["mapping"][0].update(source_codes=["0111"], target="0111")
        choice = code_built.version_rule("industrycat_isic", plain,
                                         {"raw_value": ["0111", "1010"]},
                                         ["0111", "1010"])
        self.assertEqual("isic_3", choice.version)
        self.assertEqual("the codes", code_built.version_source(choice, plain))


class TheCheckTests(unittest.TestCase):
    def test_the_crosswalk_check_passes_for_the_operation(self):
        proposal = crosswalk_proposal()
        run = specialized_checks_run(proposal, ["0111", None], ["01.11", "99.99"])
        found = [item for item in run if item["check"] == "classification_crosswalk"]
        self.assertEqual("pass", found[0]["status"])
        self.assertEqual("nace2_isic4", found[0]["metrics"]["table"])
        # The other direction: a crosswalk with no operation stays blocked.
        generic = crosswalk_proposal()
        generic["domain"]["crosswalk"]["reference"] = "an invented national table"
        generic["construction"] = {
            "strategy": "classification_crosswalk", "source_id": "raw_value",
            "crosswalk_reference": "an invented national table",
            "source_classification": "NIC", "target_classification": "isic_4",
            "mapping_direction": "source_to_target",
            "ambiguous_matches": "flag_for_review", "unmatched": "missing_and_flag",
            "evidence_refs": ["e1"], "explanation": "Invented."}
        run = specialized_checks_run(generic, ["0111", None], ["01.11", "99.99"])
        found = [item for item in run if item["check"] == "classification_crosswalk"]
        self.assertEqual("blocked", found[0]["status"])


def specialized_checks_run(proposal, values, raw):
    """The findings of the checker for one invented industry result."""
    import checker_layer  # noqa: PLC0415
    from test_constructions import context  # noqa: PLC0415

    before = {"raw_value": raw}
    after = {**before, "industrycat_isic": values}
    report = checker_layer.check_result(
        "industrycat_isic", before, after, proposal=proposal,
        context=context(len(values), classification_reference={
            "revision": "isic_4", "codes": sorted(TOOLS.code_lists("isic")["isic_4"])},
            classification_candidate_columns=["raw_value"]))
    return report["findings"]


class TheStataBlockTests(unittest.TestCase):
    def test_the_block_maps_only_the_codes_with_one_target(self):
        block = render(crosswalk_proposal(table="isic31_isic4"),
                       column_types={"raw_value": "string"},
                       available_columns={"raw_value"})
        links = TOOLS.crosswalk_links("isic31_isic4")
        quoted = set(re.findall(r'"([0-9]{4})"', block))
        one = {code for code, targets in links.items() if len(targets) == 1}
        split = {code for code, targets in links.items() if len(targets) > 1}
        self.assertTrue(one <= quoted)
        # A split code is in no inlist: no line of the block maps it.
        for line in block.splitlines():
            if "inlist(" in line:
                listed = set(re.findall(r'"([0-9]{4})"', line.split("inlist(", 1)[1]))
                self.assertEqual(set(), listed & split, line)
        self.assertIn('subinstr(', block)
        self.assertIn('strlen(', block)

    def test_a_numeric_source_keeps_its_dot_test(self):
        block = render(crosswalk_proposal("occup_isco", "isco88_isco08"),
                       column_types={"raw_value": "numeric"},
                       available_columns={"raw_value"})
        # The dot comes out of a text code only: a number with a fraction is
        # not a code, as in Python.
        branch = block.split("else {", 1)[1].split("}", 1)[0]
        self.assertNotIn("subinstr", branch)


class TheToolTests(unittest.TestCase):
    def test_the_tool_answer_names_the_fit_of_each_table(self):
        fit = section_session.crosswalk_fit({"01.11": 3, "47.11": 2, "99.99": 1},
                                            "isic")
        self.assertEqual(["isic31_isic4", "nace2_isic4"], [item["table"] for item in fit])
        nace = fit[1]
        self.assertEqual({"table": "nace2_isic4", "maps": "NACE Rev. 2 to isic_4",
                          "distinct_codes": 3, "in_table": 2, "one_target": 2,
                          "split": 0}, nace)
        self.assertEqual(["isco88_isco08"], [item["table"] for item in
                                             section_session.crosswalk_fit({"5112": 1},
                                                                           "isco")])

    def test_a_dotted_code_is_a_code_and_a_name_is_not(self):
        self.assertEqual({"01.11": 1, "4711": 2, "1.11": 1},
                         section_session.classification_counts(["01.11", 4711.0, "4711",
                                                                "1.11"]))
        with self.assertRaises(section_session.SectionSessionError):
            section_session.classification_counts(["Alice"])
        with self.assertRaises(section_session.SectionSessionError):
            section_session.classification_counts(["1.2.3"])
        # A number with a fraction is no code, also in the dotted form, so no
        # amount reaches the model.
        for value in (12.25, 1.5, "123.4", "01.111"):
            with self.subTest(value=value):
                with self.assertRaises(section_session.SectionSessionError):
                    section_session.classification_counts([value])


class TheNationalClassificationTests(unittest.TestCase):
    def test_no_bundled_table_gives_the_reason_on_the_unresolved_card(self):
        proposal = base("industrycat_isic", status="unresolved")
        proposal["construction"] = None
        proposal["domain"] = None
        proposal["sources"] = [source("NicCode")]
        proposal["limitations"] = [{
            "affected_refs": [], "needed_evidence": "A table from NIC-2008 to ISIC Rev. 4.",
            "issue": "No bundled table maps the invented NIC-2008 codes to ISIC Rev. 4."}]
        logic, codes_case = review.unresolved_logic(proposal, {})
        self.assertEqual("no bundled table maps the codes of NicCode", logic)
        self.assertFalse(codes_case)
        # The other direction: another limitation keeps the old line.
        proposal["limitations"][0]["issue"] = "Invented."
        self.assertEqual(review._NO_CONSTRUCTION,
                         review.unresolved_logic(proposal, {})[0])

    def test_the_generic_crosswalk_shape_names_the_missing_table(self):
        words, build = catalog.STRATEGY_BUILDS["classification_crosswalk"]
        # CHANGED (2026-10-15, no plan labels): the second part was "a later
        # build". Owner, 2026-10-15: "Please make sure that nothing says
        # (build D) or somethign int he runs".
        self.assertEqual(("a crosswalk with no bundled table", "a later version of the app"),
                         (words, build))


if __name__ == "__main__":
    unittest.main()
