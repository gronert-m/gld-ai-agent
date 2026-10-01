"""The codes of a period key (build B3, R4).

Added (2026-10-01, B3, R4). Owner, 2026-10-01: "Yes" (show the codes of a
period key to the agent). The payload shows the codes and labels of a
row-key column whose prep role is period (for example QuarterNo), and the
cross-tab tool accepts it. The other key columns (household, person line)
stay hidden. A payload that assigns wave becomes stale when the period keys
of prep change, so the run builds a new one. wave stays first in SUR.

Every column, code and value in here is invented. No model call and no
network call happen. Each rule is tested in both directions.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import pandas as pd  # noqa: E402

import geo_fixtures as geo  # noqa: E402
import payload_builder as builder  # noqa: E402
import schema_catalog as catalog  # noqa: E402
import section_session  # noqa: E402
import test_payload_builder as payload_tests  # noqa: E402
import test_section_session as session_tests  # noqa: E402

KEY = ["hhid", "quarter", "pid"]
ROLES = {"hhid": "household", "quarter": "period", "pid": "person line"}
# Two invented quarters; with hhid and pid the key stays unique.
QUARTERS = [111, 111, 112, 112]
CROSSTAB = section_session.CROSSTAB_TOOL


def master(key=None, roles=None, *, status="unique_primary_key_found"):
    """One invented master record of unique-id-findings.json."""
    key = list(KEY if key is None else key)
    roles = dict(ROLES if roles is None else roles)
    return {"dataset": "persons.dta", "candidate_key": key, "position": "M",
            "status": status,
            "variables": [{"variable": name, "role": role}
                          for name, role in roles.items()]}


class ThePeriodColumnsTests(unittest.TestCase):
    def test_the_period_part_of_the_row_key(self):
        self.assertEqual(["quarter"], builder.period_key_columns([master()], KEY))
        # The row-key order decides the order.
        roles = {**ROLES, "pid": "period"}
        self.assertEqual(["quarter", "pid"],
                         builder.period_key_columns([master(roles=roles)], KEY))

    def test_no_clear_master_or_no_period_role_gives_none(self):
        cases = {
            "no file": None,
            "no master": [],
            "two masters": [master(), master()],
            "no unique key": [master(status="no_unique_key")],
            "no period role": [master(roles={**ROLES, "quarter": "household"})],
        }
        for name, masters in cases.items():
            with self.subTest(case=name):
                self.assertEqual([], builder.period_key_columns(masters, KEY))
        # A period role outside the row key is not a row key: the payload
        # shows that column already.
        self.assertEqual([], builder.period_key_columns([master()], ["hhid", "pid"]))


def record(name, distinct, kind="categorical", mean=None):
    return {"variable": name, "storage_type": "int", "variable_label": name,
            "display_format": "%8.0g", "value_label_name": "", "total_obs": 4,
            "nonmissing": 4, "missing": 0, "distinct_nonmissing": distinct,
            "mean": mean, "min": None if mean is None else 1.0,
            "max": None if mean is None else 9.0, "rule_based_type": kind,
            "classification_reason": "invented", "review_flag": ""}


class TheProfileTests(unittest.TestCase):
    def profiles(self, **options):
        frame = pd.DataFrame({"hh": [1, 1, 2, 2], "quarter": QUARTERS,
                              "line": [1, 2, 1, 2]})
        records = [record("hh", 2, mean=1.5), record("quarter", 2, mean=111.5),
                   record("line", 2, mean=1.5)]
        metadata = SimpleNamespace(
            variable_value_labels={}, column_names_to_labels={},
            readstat_variable_types={name: "int32" for name in frame.columns},
            variable_to_label={}, original_variable_types={},
            variable_storage_width={})
        inventory, categories = builder._profiles(
            frame, metadata, records, row_key=["hh", "quarter", "line"], **options)
        return ({row["variable"]: row for row in inventory},
                {row["variable"]: row for row in categories})

    def test_a_period_key_is_enumerated_and_the_other_keys_stay_withheld(self):
        inventory, categories = self.profiles(period_keys=["quarter"])
        self.assertEqual("enumerated", categories["quarter"]["status"])
        self.assertEqual([(111.0, 2), (112.0, 2)],
                         [(float(row["raw_value"]), row["n_obs"])
                          for row in categories["quarter"]["values"]])
        self.assertEqual(111.5, inventory["quarter"]["mean"])
        for name in ("hh", "line"):
            with self.subTest(column=name):
                self.assertEqual("withheld", categories[name]["status"])
                self.assertEqual("row_identifier_values_not_enumerated",
                                 categories[name]["withheld_reason"])
                self.assertIsNone(inventory[name]["mean"])

    def test_without_the_period_key_the_period_column_is_withheld_too(self):
        inventory, categories = self.profiles()
        self.assertEqual("withheld", categories["quarter"]["status"])
        self.assertEqual("row_identifier_values_not_enumerated",
                         categories["quarter"]["withheld_reason"])
        self.assertIsNone(inventory["quarter"]["mean"])


class ThePayloadTests(unittest.TestCase):
    """The planted fixture of test_payload_builder.py with the row key hhid,
    quarter, pid (the plant keyword row_key of B3)."""

    def setUp(self):
        self.case = payload_tests.PayloadBuilderTests(
            methodName="test_builds_stable_complete_relative_payload")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.case.plant(row_key=KEY, extra_columns={"quarter": QUARTERS})
        self.survey = self.case.survey

    def findings(self):
        (self.case.prep / builder.PREP_FINDINGS).write_text(
            json.dumps({"survey": "TST", "datasets": [master()]}), encoding="utf-8")

    def payload(self, section="SUR", variables=("wave",)):
        return builder.build_and_persist_payload(
            self.survey, section=section, assigned_variables=variables)

    @staticmethod
    def read(path):
        return json.loads(Path(path).read_text(encoding="utf-8"))

    def profile(self, built, name):
        categories = self.read(built.categorical_profiles_path)
        return next(row for row in categories["columns"] if row["variable"] == name)

    def test_the_scope_holds_the_period_key_and_the_profile_shows_its_codes(self):
        self.findings()
        built = self.payload()
        shared = self.read(built.shared_path)
        self.assertEqual(KEY, shared["scope"]["row_key"])
        self.assertEqual(["quarter"], shared["scope"]["period_keys"])
        quarter = self.profile(built, "quarter")
        self.assertEqual("enumerated", quarter["status"])
        self.assertEqual([(111.0, 2), (112.0, 2)],
                         [(float(row["raw_value"]), row["n_obs"])
                          for row in quarter["values"]])
        for name in ("hhid", "pid"):
            with self.subTest(column=name):
                self.assertEqual("row_identifier_values_not_enumerated",
                                 self.profile(built, name)["withheld_reason"])

    def test_no_findings_file_gives_no_period_key(self):
        built = self.payload()
        shared = self.read(built.shared_path)
        self.assertNotIn("period_keys", shared["scope"])
        self.assertEqual("row_identifier_values_not_enumerated",
                         self.profile(built, "quarter")["withheld_reason"])

    def test_a_wave_payload_is_stale_when_the_period_keys_change(self):
        sur = self.payload()
        dem = self.payload("DEM", ("age",))
        self.assertEqual(sur.revision, builder.load_current_payload(
            self.survey, section="SUR").revision)
        self.findings()
        with self.assertRaisesRegex(builder.PayloadBuildError,
                                    "The period keys of prep changed after this payload."):
            builder.load_current_payload(self.survey, section="SUR")
        # The other direction: a payload with no wave stays current, and a
        # new SUR payload whose period keys equal prep's stays current.
        self.assertEqual(dem.revision, builder.load_current_payload(
            self.survey, section="DEM").revision)
        rebuilt = self.payload()
        self.assertNotEqual(sur.revision, rebuilt.revision)
        self.assertEqual(rebuilt.revision, builder.load_current_payload(
            self.survey, section="SUR").revision)


class TheCrossTabTests(unittest.TestCase):
    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)
        self.columns = {"hhid": [1, 1, 2, 2], "pid": [1, 2, 1, 2],
                        "Region": [1, 2, 3, 2], "Urban_Rural": [1, 2, 1, 1]}

    def fill(self, scope, requests):
        shared = geo.geo_shared(self, variables=("subnatid1", "urban"))
        shared["scope"] = scope
        build = geo.write_geo_payload(self, variables=("subnatid1", "urban"),
                                      shared=shared)
        runners: list = []
        section_session.run_section_fill(
            self.root, build, section="GEO", variables=["subnatid1", "urban"],
            find=geo.good_find(), batch_id="b1",
            runner_factory=geo.factory(runners, requests),
            column_loader=lambda: self.columns)
        return runners[0]

    def test_a_period_key_gives_a_table_and_a_household_key_is_refused(self):
        # Region stands in for an invented period key of the row key.
        scope = {"row_unit": "person", "row_key": ["hhid", "Region", "pid"],
                 "row_count": 4, "period_keys": ["Region"]}
        runner = self.fill(scope, [[(CROSSTAB, {"columns": ["Region", "Urban_Rural"]})],
                                   [(CROSSTAB, {"columns": ["hhid", "Urban_Rural"]})]])
        table = runner.replies[0][0]
        self.assertEqual(4, table["total_rows"])
        self.assertNotIn("status", table)
        refused = runner.replies[1][0]
        self.assertEqual(("refused", "hhid is refused: it is a row key."),
                         (refused["status"], refused["reason"]))
        session = runner.dispatch.__self__
        self.assertEqual({"hhid", "pid"}, session.crosstab.row_keys)

    def test_without_period_keys_every_row_key_is_refused(self):
        scope = {"row_unit": "person", "row_key": ["hhid", "Region", "pid"],
                 "row_count": 4}
        runner = self.fill(scope, [[(CROSSTAB, {"columns": ["Region", "Urban_Rural"]})]])
        refused = runner.replies[0][0]
        self.assertEqual(("refused", "Region is refused: it is a row key."),
                         (refused["status"], refused["reason"]))
        session = runner.dispatch.__self__
        self.assertEqual({"hhid", "Region", "pid"}, session.crosstab.row_keys)

    def variable_session(self, scope):
        """A single-variable session (VariableAgentSession) on the GEO
        payload, with a column loader. Its runner is a stand-in, and the
        test calls its dispatch directly."""
        shared = geo.geo_shared(self, variables=("subnatid1",))
        shared["scope"] = scope
        build = geo.write_geo_payload(self, variables=("subnatid1",), shared=shared)
        holder = {}

        def factory(_provider, _system, _tools, dispatch, *, observer=None):
            holder["dispatch"] = dispatch
            return session_tests.ScriptedRunner(dispatch, observer, lambda _call: None)

        work = self.root / "Work" / "harmonization"
        built = section_session.VariableAgentSession(
            shared_payload=json.loads(build.shared_path.read_text()),
            task_payload=json.loads(build.task_paths["subnatid1"].read_text()),
            questionnaire_paths={"labor-form": self.pdf},
            categorical_profiles=json.loads(build.categorical_profiles_path.read_text()),
            proposal_path=work / "subnatid1-proposal.json",
            request_log_path=work / "subnatid1-requests.jsonl",
            attempt_id="subnatid1-attempt", runner_factory=factory,
            proposal_session_factory=lambda **_kwargs: session_tests.FakeDraft(),
            output_root=work, column_loader=lambda: self.columns)
        return built, holder["dispatch"]

    def test_the_single_variable_session_uses_the_same_rule(self):
        scope = {"row_unit": "person", "row_key": ["hhid", "Region", "pid"],
                 "row_count": 4, "period_keys": ["Region"]}
        built, dispatch = self.variable_session(scope)
        self.assertEqual({"hhid", "pid"}, built.crosstab.row_keys)
        table = json.loads(dispatch(CROSSTAB, {"columns": ["Region", "Urban_Rural"]}))
        self.assertEqual(4, table["total_rows"])
        refused = json.loads(dispatch(CROSSTAB, {"columns": ["pid", "Urban_Rural"]}))
        self.assertEqual("pid is refused: it is a row key.", refused["reason"])
        # The other direction: with no period keys, Region is a hidden key.
        del scope["period_keys"]
        built, dispatch = self.variable_session(scope)
        self.assertEqual({"hhid", "Region", "pid"}, built.crosstab.row_keys)
        refused = json.loads(dispatch(CROSSTAB, {"columns": ["Region", "Urban_Rural"]}))
        self.assertEqual("Region is refused: it is a row key.", refused["reason"])

    def test_the_hidden_keys_of_a_scope(self):
        self.assertEqual(["hhid", "pid"], section_session.hidden_row_keys(
            {"row_key": ["hhid", "quarter", "pid"], "period_keys": ["quarter"]}))
        self.assertEqual(["hhid", "quarter", "pid"], section_session.hidden_row_keys(
            {"row_key": ["hhid", "quarter", "pid"]}))
        self.assertEqual([], section_session.hidden_row_keys(None))


class TheWaveOrderTests(unittest.TestCase):
    def test_wave_is_the_first_model_variable_of_sur(self):
        sur = next(agent for agent in catalog.AGENTS if agent.code == "SUR")
        model = [name for name in sur.variables if name not in catalog.CODE_BUILT]
        self.assertEqual("wave", model[0])


if __name__ == "__main__":
    unittest.main()
