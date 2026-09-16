"""Tests for the variable applicability pass. No model, no network.

Every test injects a duck-typed fake adapter. The survey fixtures come
from Codes/readiness/tests/prep_fixtures.py, which plants two sentinels
in the data cells: the string SENTINEL_LEAK and the number 424242 (a
column maximum). A boundary test greps every packet for both, so a
leaked cell value or extreme fails loudly.

The suite proves both directions: the pass accepts what it should
(first match, companions, supersession, cache hits) and refuses what it
must (shape contradictions, unknown names, duplicate answers), without
blocking a correct acceptance.
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]
                       / "readiness" / "tests"))

import prep_fixtures  # noqa: E402
import variable_applicability as va  # noqa: E402

V1 = "persons_visit1.dta"
V2 = "persons_visit2.dta"
HH = "household.dta"


class FakeOutcome:
    def __init__(self, obj, valid=True, errors=()):
        self.obj = obj
        self.valid = valid
        self.errors = tuple(errors)


class FakeAdapter:
    """One scripted outcome per classify call. An Exception in the list
    is raised instead of returned."""

    def __init__(self, outcomes, model_id="fake-model-1"):
        self.outcomes = list(outcomes)
        self.packets = []
        self.config = SimpleNamespace(model=SimpleNamespace(id=model_id))

    def classify(self, packet):
        self.packets.append(packet)
        item = self.outcomes.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def attribution(self):
        return {"provider": "fake"}


def accept(concept, variable, certainty="sure", evidence="the label",
           companions=(), also=()):
    return {"concept": concept, "variable": variable,
            "certainty": certainty, "evidence": evidence,
            "companions": list(companions), "also_plausible": list(also)}


def answer(*acceptances):
    return FakeOutcome({"acceptances": list(acceptances)})


class ApplicabilityBase(unittest.TestCase):
    """One mini survey per class; each test starts with a cold cache."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._tmp.cleanup)
        cls.fixture = prep_fixtures.make_mini_survey(Path(cls._tmp.name))
        cls.stata_dir = cls.fixture["stata_dir"]
        cls.metadata_dir = cls.fixture["metadata_dir"]
        cls.schema_root = cls.fixture["schema_root"]

    def setUp(self):
        # With identical packets, model and prompt, a repeat run answers
        # from disk and never reaches the adapter. Each test that wants
        # the adapter reached must start cold.
        (self.metadata_dir / va.CACHE_NAME).unlink(missing_ok=True)

    def run_pass(self, adapter):
        return va.run_applicability(self.stata_dir, self.metadata_dir,
                                    adapter, schema_root=self.schema_root)

    def concept(self, result, name):
        return next(c for c in result["concepts"] if c["concept"] == name)


class TestFullRun(ApplicabilityBase):
    """The happy path plus the boundary, in one three-call run."""

    def run_happy(self):
        adapter = FakeAdapter([
            answer(accept("lstatus", "empstat",
                          evidence="label Employment status",
                          also=["sex"]),
                   accept("age", "age", evidence="label Age in years"),
                   accept("wage_no_compen", "wage",
                          evidence="label Monthly wage",
                          companions=["wage_unit"])),
            answer(),
            answer(accept("hsize", "hh_size",
                          evidence="label Household size"),
                   accept("urban", "region",
                          evidence="label Region, Urban and Rural")),
        ])
        return adapter, self.run_pass(adapter)

    def test_scan_order_and_acceptances(self):
        adapter, result = self.run_happy()
        self.assertEqual(result["status"], "applicability_ready")
        self.assertEqual(result["calls_made"], 3)
        self.assertEqual(
            [e["dataset"] for e in result["scan_order"]], [V1, V2, HH])
        self.assertEqual(
            [e["variables"] for e in result["scan_order"]], [9, 9, 5])
        by_bytes = [e["bytes"] for e in result["scan_order"][:2]]
        self.assertGreater(by_bytes[0], by_bytes[1])
        for name in ("lstatus", "age", "wage_no_compen", "hsize"):
            self.assertEqual(self.concept(result, name)["status"],
                             "closed", name)
        wage = self.concept(result, "wage_no_compen")["acceptance"]
        self.assertEqual(wage["companions"], ["wage_unit"])
        self.assertEqual(wage["certainty"], "sure")
        self.assertEqual(result["conflicts"], [])
        self.assertEqual(result["counts"]["closed"], 4)

    def test_soft_mismatch_downgrades_sure_to_unsure(self):
        _, result = self.run_happy()
        urban = self.concept(result, "urban")
        self.assertEqual(urban["status"], "provisional")
        entry = urban["acceptance"]
        self.assertEqual(entry["certainty"], "unsure")
        self.assertTrue(any("observed codes outside value_codes" in r
                            for r in entry["shape_downgraded"]))

    def test_unclaimed_variables_are_not_used(self):
        _, result = self.run_happy()
        self.assertEqual(
            set(result["not_used"][V1]),
            {"hhid", "pid", "persid", "sex", "contact"})
        self.assertEqual(len(result["not_used"][V2]), 9)
        self.assertEqual(set(result["not_used"][HH]),
                         {"hhid", "income", "hh_note"})

    def test_derived_concept_is_skipped_and_listed(self):
        adapter, result = self.run_happy()
        self.assertEqual(
            [d["concept"] for d in result["derived_skipped"]], ["educat4"])
        for packet in adapter.packets:
            self.assertNotIn("educat4", packet["content"]["text"])
        md = (self.metadata_dir / va.SIDECAR_MD).read_text(encoding="utf-8")
        self.assertIn("Derived concepts, not scanned", md)
        self.assertIn("`educat4`", md)

    def test_closed_concepts_leave_later_packets(self):
        adapter, _ = self.run_happy()
        second = adapter.packets[1]["content"]["text"]
        # lstatus and hsize are concept names only, never variable
        # names, so their presence tracks the open set alone. The
        # concept "age" shares its name with a variable and cannot
        # prove the point either way.
        self.assertNotIn('"lstatus"', second)
        self.assertIn('"urban"', second)
        self.assertIn('"hsize"', second)

    def test_packets_carry_no_sentinel_or_extreme(self):
        adapter, _ = self.run_happy()
        self.assertEqual(len(adapter.packets), 3)
        for packet in adapter.packets:
            text = packet["content"]["text"]
            self.assertNotIn(prep_fixtures.SENTINEL_TEXT, text)
            self.assertNotIn(str(prep_fixtures.SENTINEL_NUMBER), text)
            self.assertNotIn('"observed_values"', text)
            for key in ('"min"', '"max"', '"mean"', '"median"'):
                self.assertNotIn(key, text)
            # hhid runs 1001..1060; a raw key value must never travel.
            self.assertNotIn("1001", text)
            self.assertNotIn("1060", text)
        household = adapter.packets[2]["content"]["text"]
        self.assertIn("digits(4)", household)

    def test_sidecars_render_the_guard_and_the_tables(self):
        self.run_happy()
        json_path = self.metadata_dir / va.SIDECAR_JSON
        md_path = self.metadata_dir / va.SIDECAR_MD
        self.assertTrue(json_path.is_file())
        loaded = json.loads(json_path.read_text(encoding="utf-8"))
        self.assertEqual(loaded["status"], "applicability_ready")
        md = md_path.read_text(encoding="utf-8")
        self.assertIn("accepted empstat as first match; also plausible, "
                      "not examined: sex", md)
        self.assertIn("## Scan order", md)
        self.assertIn("## Not used", md)
        self.assertIn("never an observed minimum, maximum, mean or "
                      "median", md)


class TestFirstAccept(ApplicabilityBase):
    def test_duplicate_concept_keeps_the_first_answer(self):
        adapter = FakeAdapter([
            answer(accept("lstatus", "empstat"),
                   accept("lstatus", "sex")),
            answer(),
            answer(),
        ])
        result = self.run_pass(adapter)
        entry = self.concept(result, "lstatus")["acceptance"]
        self.assertEqual(entry["variable"], "empstat")
        self.assertTrue(any("answered more than once" in d["note"]
                            for d in result["dropped"]))

    def test_a_closed_concept_is_refused_in_a_later_answer(self):
        adapter = FakeAdapter([
            answer(accept("lstatus", "empstat")),
            answer(accept("lstatus", "empstat")),
            answer(),
        ])
        result = self.run_pass(adapter)
        entry = self.concept(result, "lstatus")["acceptance"]
        self.assertEqual(entry["dataset"], V1)
        self.assertTrue(any("not an open concept" in d["note"]
                            for d in result["dropped"]))


class TestShapeCheck(ApplicabilityBase):
    def test_contradiction_refused_and_correct_acceptance_passes(self):
        adapter = FakeAdapter([
            answer(accept("wage_no_compen", "sex"),
                   accept("lstatus", "wage")),
            answer(accept("wage_no_compen", "wage",
                          evidence="label Monthly wage")),
            answer(),
        ])
        result = self.run_pass(adapter)
        wage = self.concept(result, "wage_no_compen")
        # The refusal kept the concept open; the correct acceptance in
        # the NEXT dataset closed it. Both directions in one run.
        self.assertEqual(wage["status"], "closed")
        self.assertEqual(wage["acceptance"]["dataset"], V2)
        self.assertEqual(len(wage["shape_refusals"]), 1)
        refusal = wage["shape_refusals"][0]
        self.assertEqual((refusal["dataset"], refusal["variable"]),
                         (V1, "sex"))
        self.assertIn("numeric_continuous", refusal["reason"])
        lstatus = self.concept(result, "lstatus")
        self.assertEqual(lstatus["status"], "open")
        self.assertIn("is_categorical false",
                      lstatus["shape_refusals"][0]["reason"])
        # A refused variable is unclaimed, so it lands in not used.
        self.assertIn("sex", result["not_used"][V1])
        md = (self.metadata_dir / va.SIDECAR_MD).read_text(encoding="utf-8")
        self.assertIn("## Shape refusals", md)

    def test_shape_check_unit_directions(self):
        continuous = {"data_type": "numeric_continuous", "value_codes": None}
        categorical = {"data_type": "categorical_unordered",
                       "value_codes": [{"value": 1, "label": "A"}]}
        cat_profile = {"is_categorical": True, "observed": [1],
                       "label": "x"}
        num_profile = {"is_categorical": False, "observed": [],
                       "label": "x"}
        self.assertEqual(va.shape_check(continuous, cat_profile)[0],
                         "refuse")
        self.assertEqual(va.shape_check(categorical, num_profile)[0],
                         "refuse")
        self.assertEqual(va.shape_check(continuous, num_profile),
                         ("ok", []))
        self.assertEqual(va.shape_check(categorical, cat_profile),
                         ("ok", []))
        outside = {"is_categorical": True, "observed": [1, 9], "label": "x"}
        verdict, reasons = va.shape_check(categorical, outside)
        self.assertEqual(verdict, "downgrade")
        self.assertIn("observed codes outside value_codes", reasons[0])
        unlabelled = {"is_categorical": True, "observed": [1], "label": None}
        verdict, reasons = va.shape_check(categorical, unlabelled)
        self.assertEqual(verdict, "downgrade")
        self.assertIn("no working label", reasons[0])


class TestBookkeeping(ApplicabilityBase):
    def test_later_sure_supersedes_and_later_unsure_does_not(self):
        adapter = FakeAdapter([
            answer(accept("lstatus", "empstat", certainty="unsure"),
                   accept("age", "age", certainty="unsure")),
            answer(accept("lstatus", "empstat", certainty="sure",
                          evidence="label Employment status"),
                   accept("age", "age", certainty="unsure")),
            answer(),
        ])
        result = self.run_pass(adapter)
        lstatus = self.concept(result, "lstatus")
        self.assertEqual(lstatus["status"], "closed")
        self.assertEqual(lstatus["acceptance"]["dataset"], V2)
        before = lstatus["provisional_before"]
        self.assertEqual((before["dataset"], before["certainty"]),
                         (V1, "unsure"))
        age = self.concept(result, "age")
        self.assertEqual(age["status"], "provisional")
        self.assertEqual(age["acceptance"]["dataset"], V1)
        self.assertEqual([e["dataset"] for e in age["later_unsure"]], [V2])
        md = (self.metadata_dir / va.SIDECAR_MD).read_text(encoding="utf-8")
        self.assertIn("superseded the provisional", md)
        self.assertIn("did not replace the first", md)

    def test_unknown_companion_drops_and_known_companion_counts(self):
        adapter = FakeAdapter([
            answer(accept("wage_no_compen", "wage",
                          companions=["wage_unit", "nope"])),
            answer(accept("wage_no_compen", "wage",
                          evidence="label Monthly wage",
                          companions=["wage_unit"])),
            answer(),
        ])
        result = self.run_pass(adapter)
        self.assertTrue(any("unknown companion: nope" in d["note"]
                            for d in result["dropped"]))
        wage = self.concept(result, "wage_no_compen")
        self.assertEqual(wage["status"], "closed")
        self.assertEqual(wage["acceptance"]["dataset"], V2)
        self.assertNotIn("wage_unit", result["not_used"][V2])
        # The dropped visit1 acceptance claimed nothing there.
        self.assertIn("wage", result["not_used"][V1])

    def test_unknown_variable_and_unknown_concept_drop(self):
        adapter = FakeAdapter([
            answer(accept("lstatus", "ghost"),
                   accept("notaconcept", "empstat")),
            answer(),
            answer(),
        ])
        result = self.run_pass(adapter)
        notes = [d["note"] for d in result["dropped"]]
        self.assertTrue(any("unknown variable" in n for n in notes))
        self.assertTrue(any("not an open concept" in n for n in notes))
        self.assertEqual(result["status"], "nothing_accepted")

    def test_conflict_is_recorded_and_both_claims_stand(self):
        adapter = FakeAdapter([
            answer(accept("lstatus", "empstat"),
                   accept("age", "empstat", certainty="unsure")),
            answer(),
            answer(),
        ])
        result = self.run_pass(adapter)
        self.assertEqual(self.concept(result, "lstatus")["status"],
                         "closed")
        self.assertEqual(self.concept(result, "age")["status"],
                         "provisional")
        self.assertEqual(len(result["conflicts"]), 1)
        conflict = result["conflicts"][0]
        self.assertEqual(conflict["variable"], "empstat")
        self.assertEqual(sorted(conflict["concepts"]), ["age", "lstatus"])


class TestFailures(ApplicabilityBase):
    def test_one_failed_call_continues_and_marks_later_acceptances(self):
        adapter = FakeAdapter([
            RuntimeError("boom"),
            answer(accept("lstatus", "empstat")),
            answer(),
        ])
        result = self.run_pass(adapter)
        self.assertEqual(result["status"], "applicability_ready")
        self.assertEqual(len(result["failures"]), 1)
        self.assertEqual(result["failures"][0]["dataset"], V1)
        self.assertEqual(result["failures"][0]["kind"],
                         "model_call_failed")
        entry = self.concept(result, "lstatus")["acceptance"]
        self.assertTrue(entry.get("scanned_after_failure"))
        # A failed dataset carries no not-used verdict.
        self.assertNotIn(V1, result["not_used"])
        self.assertIn(V2, result["not_used"])

    def test_invalid_answer_fails_the_dataset_only(self):
        adapter = FakeAdapter([
            FakeOutcome({"garbage": 1}, valid=False, errors=("bad",)),
            answer(accept("lstatus", "empstat")),
            answer(),
        ])
        result = self.run_pass(adapter)
        self.assertEqual(result["failures"][0]["kind"],
                         "model_output_invalid")
        self.assertEqual(self.concept(result, "lstatus")["status"],
                         "closed")

    def test_a_fake_that_skips_validation_is_still_checked(self):
        adapter = FakeAdapter([
            FakeOutcome({"acceptances": [{"concept": "lstatus"}]}),
            answer(),
            answer(),
        ])
        result = self.run_pass(adapter)
        self.assertEqual(result["failures"][0]["kind"],
                         "model_output_invalid")

    def test_every_call_failed(self):
        adapter = FakeAdapter([RuntimeError("a"), RuntimeError("b"),
                               RuntimeError("c")])
        result = self.run_pass(adapter)
        self.assertEqual(result["status"], "all_calls_failed")
        self.assertEqual(len(result["failures"]), 3)
        loaded = json.loads((self.metadata_dir / va.SIDECAR_JSON)
                            .read_text(encoding="utf-8"))
        self.assertEqual(loaded["status"], "all_calls_failed")
        self.assertEqual(loaded["concepts"][0]["acceptance"], None)


class TestCache(ApplicabilityBase):
    SCRIPT = staticmethod(lambda: [
        answer(accept("lstatus", "empstat"),
               accept("age", "age"),
               accept("wage_no_compen", "wage",
                      companions=["wage_unit"])),
        answer(),
        answer(accept("hsize", "hh_size"),
               accept("urban", "region", certainty="unsure")),
    ])

    def closed_set(self, result):
        return {c["concept"] for c in result["concepts"]
                if c["status"] == "closed"}

    def test_a_repeat_run_answers_from_cache(self):
        first = self.run_pass(FakeAdapter(self.SCRIPT()))
        self.assertEqual(first["calls_made"], 3)
        # An empty script fails loudly if the adapter is reached.
        again = self.run_pass(FakeAdapter([]))
        self.assertEqual(again["calls_made"], 0)
        self.assertEqual(again["failures"], [])
        self.assertEqual(again["cache_hits"], 3)
        self.assertEqual(self.closed_set(again), self.closed_set(first))

    def test_the_key_moves_with_the_model_id(self):
        self.run_pass(FakeAdapter(self.SCRIPT()))
        other = self.run_pass(FakeAdapter(self.SCRIPT(),
                                          model_id="other-model"))
        self.assertEqual(other["calls_made"], 3)
        self.assertEqual(other["cache_hits"], 0)

    def test_the_key_moves_with_the_schema_hash(self):
        first = self.run_pass(FakeAdapter(self.SCRIPT()))
        # Editing the DERIVED concept file proves the hash covers every
        # VAR-*.md, the skipped ones included.
        target = next(p for p in self.fixture["schema_files"]
                      if "educat4" in p.name)
        original = target.read_text(encoding="utf-8")
        try:
            target.write_text(original + "\n", encoding="utf-8")
            second = self.run_pass(FakeAdapter(self.SCRIPT()))
        finally:
            target.write_text(original, encoding="utf-8")
        self.assertNotEqual(first["schema_hash"], second["schema_hash"])
        self.assertEqual(second["calls_made"], 3)
        self.assertEqual(second["cache_hits"], 0)

    def test_the_key_moves_with_the_open_set(self):
        atomic, _, schema_hash = va.load_schema(self.schema_root)
        datasets, _ = va.discover_datasets(self.stata_dir,
                                           self.metadata_dir)
        profiles = va.working_profiles(datasets[0]["summary"],
                                       datasets[0]["report_dir"])
        adapter = FakeAdapter([])
        whole = va.build_packet("S", "d.dta", atomic, profiles,
                                schema_hash)
        narrower = va.build_packet("S", "d.dta", atomic[:-1], profiles,
                                   schema_hash)
        self.assertNotEqual(va.cache_key(whole, adapter),
                            va.cache_key(narrower, adapter))
        self.assertEqual(va.cache_key(whole, adapter),
                         va.cache_key(whole, FakeAdapter([])))
        self.assertNotEqual(
            va.cache_key(whole, adapter),
            va.cache_key(whole, FakeAdapter([], model_id="other")))

    def test_a_cached_answer_is_revalidated_before_use(self):
        first = self.run_pass(FakeAdapter(self.SCRIPT()))
        self.assertEqual(first["calls_made"], 3)
        cache_path = self.metadata_dir / va.CACHE_NAME
        entries = json.loads(cache_path.read_text(encoding="utf-8"))
        for entry in entries.values():
            entry["obj"] = {"acceptances": "not-a-list"}
        cache_path.write_text(json.dumps(entries), encoding="utf-8")
        again = self.run_pass(FakeAdapter(self.SCRIPT()))
        self.assertEqual(again["calls_made"], 3)
        self.assertEqual(again["cache_hits"], 0)


class TestValidator(unittest.TestCase):
    def test_a_good_object_passes(self):
        va.validate_applicability({"acceptances": [
            accept("lstatus", "empstat", also=["sex"],
                   companions=["wage_unit"])]})
        va.validate_applicability({"acceptances": []})

    def test_bad_objects_raise(self):
        bad = [
            {"acceptances": [], "extra": 1},
            {"acceptances": "x"},
            {"acceptances": [{"concept": "a", "variable": "b",
                              "certainty": "maybe", "evidence": ""}]},
            {"acceptances": [{"concept": "a", "variable": "b",
                              "certainty": "sure", "evidence": "  "}]},
            {"acceptances": [{"concept": "", "variable": "b",
                              "certainty": "unsure", "evidence": ""}]},
            {"acceptances": [{"concept": "a", "variable": "b",
                              "certainty": "unsure", "evidence": "",
                              "companions": ["1", "2", "3", "4"]}]},
            {"acceptances": [{"concept": "a", "variable": "b",
                              "certainty": "unsure", "evidence": "",
                              "unknown_key": 1}]},
            {"acceptances": [{"variable": "b", "certainty": "unsure",
                              "evidence": ""}]},
        ]
        for obj in bad:
            with self.assertRaises(ValueError, msg=repr(obj)):
                va.validate_applicability(obj)


class TestUnits(unittest.TestCase):
    def test_digit_descriptor(self):
        self.assertEqual(va._digit_descriptor([5, 42, -100]),
                         "digits(1-3)")
        self.assertEqual(va._digit_descriptor([7]), "digits(1)")
        self.assertIsNone(va._digit_descriptor([]))

    def test_working_label_chain(self):
        with tempfile.TemporaryDirectory() as tmp:
            report_dir = Path(tmp)
            (report_dir / "document_label_proposals.json").write_text(
                json.dumps({
                    "proposals_sure": [
                        {"variable": "v3",
                         "proposed_variable_label": "From the codebook"}],
                    "proposals_unsure": [
                        {"variable": "v3",
                         "proposed_variable_label": "The unsure one"}],
                }), encoding="utf-8")
            summary = {"variables": [
                {"variable": "v1", "variable_label": "Own label",
                 "proposed_variable_label": "Recovered"},
                {"variable": "v2", "variable_label": None,
                 "proposed_variable_label": "Recovered"},
                {"variable": "v3", "variable_label": None},
                {"variable": "v4",
                 "value_labels": {"1": "A"},
                 "proposed_value_labels": {"1": "B", "2": "C"}},
                {"variable": "v5"},
            ]}
            profiles = {p["name"]: p
                        for p in va.working_profiles(summary, report_dir)}
        self.assertEqual(profiles["v1"]["label"], "Own label")
        self.assertEqual(profiles["v2"]["label"], "Recovered")
        # The document proposal is the third fallback; sure wins.
        self.assertEqual(profiles["v3"]["label"], "From the codebook")
        self.assertIsNone(profiles["v5"]["label"])
        self.assertEqual(profiles["v4"]["value_labels"],
                         {"1": "B", "2": "C"})
        self.assertEqual(
            va._variable_block(profiles["v5"])["label"], "NO LABEL")

    def test_first_definition_sentence(self):
        body = ("## Definition\n\n`age` is the GLD variable for age "
                "in years. It is measured at the interview.\n\n## More\n")
        self.assertEqual(
            va._first_definition_sentence(body),
            "`age` is the GLD variable for age in years.")


class TestLoneSurvey(unittest.TestCase):
    """The flat completeness layout, plus the no_profile skip."""

    def test_orphan_dta_is_skipped_with_no_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture = prep_fixtures.make_lone_survey(Path(tmp))
            stata_dir = fixture["stata_dir"]
            shutil.copy(stata_dir / HH, stata_dir / "orphan.dta")
            adapter = FakeAdapter([answer()])
            result = va.run_applicability(
                stata_dir, fixture["metadata_dir"], adapter,
                schema_root=fixture["schema_root"])
        self.assertEqual([e["dataset"] for e in result["scan_order"]],
                         [HH])
        self.assertIn({"dataset": "orphan.dta", "kind": "no_profile"},
                      result["skipped_datasets"])
        self.assertEqual(result["status"], "nothing_accepted")
        self.assertEqual(result["calls_made"], 1)


if __name__ == "__main__":
    unittest.main()
