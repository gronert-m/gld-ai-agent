"""Tests for the dataset classification step. No model, no network.

Every test injects a duck-typed fake adapter. The fake answers from a
script, counts its calls, and keeps the packet it was handed, so the
tests can prove three things a live call cannot be asked to prove: what
the payload holds, that a second run makes no call, and that a bad answer
is refused rather than shown.

The master rules are pure functions and are tested without an adapter at
all, because the master must be the same on every run and that promise
belongs to the code, not to a model.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import classification_fixtures as fixtures  # noqa: E402
import dataset_classification as dc  # noqa: E402


# ---------------------------------------------------------------------------
# the fakes
# ---------------------------------------------------------------------------


class FakeOutcome:
    def __init__(self, obj, valid=True, errors=()):
        self.obj = obj
        self.valid = valid
        self.errors = tuple(errors)


class FakeAdapter:
    """Answers from a script. Counts the calls, keeps the packets."""

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.packets: list[dict] = []

    @property
    def calls(self) -> int:
        return len(self.packets)

    def classify(self, packet):
        self.packets.append(packet)
        return self.outcomes.pop(0)

    def attribution(self):
        return {"provider": "fake", "model_id": "fake-1"}


class RecordingUI:
    """Stands in for Codes/readiness/ui.py and keeps what it was told."""

    def __init__(self):
        self.tables: list[tuple] = []
        self.notes: list[tuple] = []

    def flat_table(self, columns, rows, justify=None, title=None):
        self.tables.append((list(columns), rows, justify, title))

    def footnotes(self, title, notes):
        self.notes.append((title, list(notes)))


# ---------------------------------------------------------------------------
# helpers that build records and entries without a dataset
# ---------------------------------------------------------------------------


def profile_rows(total_obs: int, columns: list[tuple]) -> list[dict]:
    """Profile rows in the shape python_profiles writes them.

    Each column is (name, label, rule_based_type, distinct_nonmissing).
    """
    return [{
        "source_dataset": "x.dta",
        "variable": name,
        "variable_label": label,
        "total_obs": float(total_obs),
        "nonmissing": float(total_obs),
        "missing": 0.0,
        "distinct_nonmissing": float(distinct),
        "mean": None, "min": None, "max": None,
        "rule_based_type": rule,
        "classification_reason": "",
        "review_flag": "none",
        "storage_type": "double",
        "display_format": "%9.0g",
        "value_label_name": "",
    } for name, label, rule, distinct in columns]


def entry(file: str, *, rows: int = 100, classification: str = "labor",
          module_words: tuple = ("labor",), subset_words: tuple = (),
          period_word: str = "", period_value=None,
          variable_names: list[str] | None = None,
          **facts) -> dict:
    """One row of the master ladder, with every fact off by default."""
    every = {"has_psu": False, "has_strata": False, "has_weight": False,
             "has_household_id": False, "has_person_id": False,
             "has_period": False, "period_is_constant": False,
             "has_demographic_block": False}
    every.update(facts)
    return {"file": file, "rows": rows, "facts": every,
            "variable_names": variable_names or ["a", "b"],
            "period_value": period_value,
            "classification": classification,
            "module_words": module_words, "subset_words": subset_words,
            "period_word": period_word}


def answer(*items) -> dict:
    """One model answer. Each item is (file, classification, note)."""
    return {"datasets": [
        {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
         "file": file, "classification": text,
         "concepts": ["labor status", "age", "sex", "wage payment",
                      "hours of work"],
         "note": note}
        for file, text, note in items]}


# ---------------------------------------------------------------------------
# the vocabulary
# ---------------------------------------------------------------------------


class TestTheVocabulary(unittest.TestCase):
    def setUp(self):
        self.vocabulary = dc.load_vocabulary()

    def test_the_words_angelo_named_are_all_there(self):
        for word in ("labor", "educ", "demog", "income", "migration",
                     "health", "housing", "agri", "males-only",
                     "females-only", "over-15", "under-15", "urban-only",
                     "rural-only", "person-only", "household-only",
                     "q1-only", "q4-only", "january-only", "december-only",
                     "all-in-one"):
            self.assertIn(word, self.vocabulary["words"], word)

    def test_two_modules_join_and_both_words_are_known(self):
        check = dc.check_classification("educ & labor", self.vocabulary)
        self.assertEqual(["educ", "labor"], check["words"])
        self.assertEqual([], check["unknown"])

    def test_a_module_and_a_subset_join_with_a_space(self):
        check = dc.check_classification("labor over-15", self.vocabulary)
        self.assertEqual(["labor", "over-15"], check["words"])
        self.assertEqual([], check["unknown"])

    def test_a_numbered_round_is_a_period_word(self):
        check = dc.check_classification("round-3", self.vocabulary)
        self.assertEqual([], check["unknown"])
        self.assertEqual("periods", dc.word_kind("round-3", self.vocabulary))

    def test_an_unknown_word_is_kept_and_counted_not_thrown_away(self):
        check = dc.check_classification("fishing", self.vocabulary)
        self.assertEqual("fishing", check["text"])
        self.assertEqual(["fishing"], check["unknown"])

    def test_a_string_longer_than_twenty_characters_is_marked(self):
        long = dc.check_classification("educ & labor & demog", self.vocabulary)
        self.assertFalse(long["too_long"])
        longer = dc.check_classification("educ & labor & demography",
                                         self.vocabulary)
        self.assertTrue(longer["too_long"])

    def test_the_period_scales_do_not_mix(self):
        """A quarter and a month cannot be ordered against each other, so
        they must not report the same scale."""
        self.assertEqual(("month", 1), dc.period_key("january-only"))
        self.assertEqual(("quarter", 1), dc.period_key("q1-only"))
        self.assertEqual(("round", 7), dc.period_key("round-7"))
        self.assertIsNone(dc.period_key("labor"))


# ---------------------------------------------------------------------------
# the master, rule by rule
# ---------------------------------------------------------------------------


class TestTheMasterRules(unittest.TestCase):
    def test_a_survey_with_one_file_makes_that_file_the_master(self):
        master, reason = dc.choose_master(
            [entry("everything.dta", classification="all-in-one",
                   module_words=("all-in-one",))])
        self.assertEqual("everything.dta", master)
        self.assertIn("only dataset", reason)

    def test_a_append_by_period_word_takes_the_earliest_month(self):
        entries = [entry("feb.dta", period_word="february-only"),
                   entry("jan.dta", period_word="january-only"),
                   entry("mar.dta", period_word="march-only")]
        master, reason = dc.choose_master(entries)
        self.assertEqual("jan.dta", master)
        self.assertIn("appends come before any merge", reason)

    def test_a_append_by_a_constant_period_column_takes_the_earliest(self):
        """No period WORD at all: the append is seen because one column is
        constant in each file and holds a different value in each."""
        entries = [
            entry("b.dta", period_value=2.0, has_period=True,
                  period_is_constant=True, variable_names=["hhid", "month"]),
            entry("a.dta", period_value=1.0, has_period=True,
                  period_is_constant=True, variable_names=["hhid", "month"]),
        ]
        master, reason = dc.choose_master(entries)
        self.assertEqual("a.dta", master)
        self.assertIn("earliest period", reason)

    def test_a_month_stored_as_text_takes_january_and_not_april(self):
        """The period column holds a month NAME, not a number. The letters
        put April first, and April is not the earliest month. The value has
        to be read as a month before it is compared."""
        def slice_of(name, value):
            return entry(name, period_value=value, has_period=True,
                         period_is_constant=True,
                         variable_names=["hhid", "month"])

        entries = [slice_of("persons_apr.dta", "April"),
                   slice_of("persons_feb.dta", "February"),
                   slice_of("persons_jan.dta", "January")]
        master, reason = dc.choose_master(entries)
        self.assertEqual("persons_jan.dta", master)
        self.assertIn("earliest period", reason)

    def test_a_quarter_and_a_round_stored_as_text_are_read_the_same_way(self):
        """The same reader covers the other two scales Angelo named."""
        def slice_of(name, value):
            return entry(name, period_value=value, has_period=True,
                         period_is_constant=True,
                         variable_names=["hhid", "quarter"])

        master, _ = dc.choose_master([slice_of("d.dta", "Q4"),
                                      slice_of("c.dta", "Q2")])
        self.assertEqual("c.dta", master)
        master, _ = dc.choose_master([slice_of("f.dta", "round-10"),
                                      slice_of("e.dta", "round-2")])
        self.assertEqual("e.dta", master)

    def test_period_values_of_two_kinds_claim_no_earliest_period(self):
        """One file holds the month as text and the other as a number. The
        two cannot be put in order, so the append rule narrows nothing and
        does not print a reason it cannot support. It must not raise."""
        entries = [
            entry("a.dta", period_value="January", has_period=True,
                  period_is_constant=True, variable_names=["hhid", "month"]),
            entry("b.dta", period_value=2.0, has_period=True,
                  period_is_constant=True, variable_names=["hhid", "month"]),
        ]
        keep, sentence = dc.rule_append(entries)
        self.assertEqual(entries, keep)
        self.assertEqual("", sentence)
        master, reason = dc.choose_master(entries)
        self.assertEqual("a.dta", master)
        self.assertNotIn("earliest period", reason)

    def test_a_missing_period_value_claims_no_earliest_period(self):
        """A column whose one value is missing orders nothing. Taking the
        smallest of a group that holds one would pick by file order."""
        self.assertIsNone(dc.period_value_key(float("nan")))
        self.assertIsNone(dc.period_value_key(float("inf")))
        self.assertIsNone(dc.period_value_key(""))
        self.assertIsNone(dc.period_value_key(None))

    def test_a_period_value_no_scale_explains_claims_no_earliest_period(self):
        """``wave_a`` and ``wave_b`` are not on any scale this code reads.
        Guessing their order would pick a master by the alphabet."""
        entries = [
            entry("a.dta", period_value="wave_b", has_period=True,
                  period_is_constant=True, variable_names=["hhid", "wave"]),
            entry("b.dta", period_value="wave_a", has_period=True,
                  period_is_constant=True, variable_names=["hhid", "wave"]),
        ]
        keep, sentence = dc.rule_append(entries)
        self.assertEqual(entries, keep)
        self.assertEqual("", sentence)

    def test_two_files_in_the_same_period_are_not_an_append(self):
        """Two files that both say q1-only are not slices of one another,
        so the append rule must not fire and pick one of them."""
        self.assertEqual([], dc.append_groups(
            [entry("a.dta", period_word="q1-only"),
             entry("b.dta", period_word="q1-only")]))

    def test_the_append_beats_the_sampling_file(self):
        """Rule a runs before rule b. The household file carries psu,
        strata and the weight, and it still loses to the earliest slice."""
        entries = [entry("hh.dta", has_psu=True, has_strata=True,
                         has_weight=True, module_words=("demog",)),
                   entry("jan.dta", period_word="january-only"),
                   entry("feb.dta", period_word="february-only")]
        master, _ = dc.choose_master(entries)
        self.assertEqual("jan.dta", master)

    def test_the_sampling_file_wins_when_there_is_no_append(self):
        entries = [entry("persons.dta", rows=500, has_person_id=True),
                   entry("hh.dta", rows=100, has_psu=True, has_weight=True)]
        master, reason = dc.choose_master(entries)
        self.assertEqual("hh.dta", master)
        self.assertIn("sampling variables", reason)

    def test_the_sampling_rule_needs_a_cluster_and_a_second_signal(self):
        """psu or strata ALONE is not the sampling file: a weight or the
        demographic block has to be there too."""
        self.assertFalse(dc.carries_sampling(entry("a.dta", has_psu=True)))
        self.assertTrue(dc.carries_sampling(
            entry("a.dta", has_psu=True, has_weight=True)))
        self.assertTrue(dc.carries_sampling(
            entry("a.dta", has_strata=True, has_demographic_block=True)))

    def test_household_level_beats_person_level(self):
        entries = [entry("persons.dta", rows=500, has_household_id=True,
                         has_person_id=True),
                   entry("hh.dta", rows=100, has_household_id=True)]
        master, reason = dc.choose_master(entries)
        self.assertEqual("hh.dta", master)
        self.assertIn("household level", reason)

    def test_the_bigger_sample_wins_at_the_same_level(self):
        entries = [entry("small.dta", rows=100, has_person_id=True),
                   entry("big.dta", rows=900, has_person_id=True)]
        master, reason = dc.choose_master(entries)
        self.assertEqual("big.dta", master)
        self.assertIn("biggest sample", reason)

    def test_over_fifteen_beats_under_fifteen(self):
        entries = [entry("young.dta", rows=100, has_person_id=True,
                         subset_words=("under-15",)),
                   entry("old.dta", rows=100, has_person_id=True,
                         subset_words=("over-15",))]
        master, reason = dc.choose_master(entries)
        self.assertEqual("old.dta", master)
        self.assertIn("over-15", reason)

    def test_a_tie_is_broken_by_the_first_file_name(self):
        """Every rule above is silent here: the two files are the same
        shape and the same size. The answer must still be the same on
        every run, whatever order the files arrive in."""
        first = dc.choose_master([entry("b.dta"), entry("a.dta")])
        second = dc.choose_master([entry("a.dta"), entry("b.dta")])
        self.assertEqual("a.dta", first[0])
        self.assertEqual(first, second)
        self.assertIn("first file name", first[1])

    def test_there_is_exactly_one_master_and_the_rest_are_using(self):
        entries = [entry("a.dta"), entry("b.dta"), entry("c.dta")]
        master, _ = dc.choose_master(entries)
        positions = ["M" if e["file"] == master else "U" for e in entries]
        self.assertEqual(1, positions.count("M"))
        self.assertEqual(2, positions.count("U"))

    def test_the_reason_names_every_rule_that_narrowed_the_field(self):
        """Two rules fire here: the append picks the January pair, and the
        bigger sample picks between them. The note must say both."""
        entries = [entry("jan_a.dta", rows=100, period_word="january-only"),
                   entry("jan_b.dta", rows=900, period_word="january-only"),
                   entry("feb.dta", rows=500, period_word="february-only")]
        master, reason = dc.choose_master(entries)
        self.assertEqual("jan_b.dta", master)
        self.assertIn("appends come before any merge", reason)
        self.assertIn("biggest sample", reason)


# ---------------------------------------------------------------------------
# the facts, read from the real datasets
# ---------------------------------------------------------------------------


class TestTheFacts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.survey = fixtures.build(Path(cls._tmp.name))
        cls.records = dc.collect_facts(fixtures.stata_dir(cls.survey))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def record(self, name: str) -> dict:
        return next(r for r in self.records if r["file"] == name)

    def test_every_dataset_is_seen_once_in_file_name_order(self):
        self.assertEqual(["educ.dta", "hh.dta", "persons_feb.dta",
                          "persons_jan.dta"],
                         [r["file"] for r in self.records])

    def test_the_household_file_carries_the_sampling_variables(self):
        facts = self.record("hh.dta")["facts"]
        self.assertTrue(facts["has_psu"])
        self.assertTrue(facts["has_strata"])
        self.assertTrue(facts["has_weight"])
        self.assertTrue(facts["has_household_id"])
        self.assertFalse(facts["has_person_id"])

    def test_the_person_files_key_people_and_carry_a_constant_month(self):
        for name, value in (("persons_jan.dta", 1.0), ("persons_feb.dta", 2.0)):
            record = self.record(name)
            self.assertTrue(record["facts"]["has_person_id"], name)
            self.assertTrue(record["facts"]["has_period"], name)
            self.assertTrue(record["facts"]["period_is_constant"], name)
            self.assertEqual("month", record["period_variable"])
            self.assertEqual(value, float(record["period_value"]))

    def test_a_categorical_variable_reports_how_many_categories_it_has(self):
        columns = {c["name"]: c for c in self.record("educ.dta")["columns"]}
        self.assertEqual(4, columns["educat4"]["categories"])
        self.assertEqual(5, columns["voc7"]["categories"])
        self.assertNotIn("categories", columns["educy"])

    def test_the_row_and_variable_counts_are_the_real_ones(self):
        self.assertEqual(60, self.record("hh.dta")["rows"])
        self.assertEqual(8, self.record("hh.dta")["variables"])


# ---------------------------------------------------------------------------
# the boundary
# ---------------------------------------------------------------------------


class TestTheDetectors(unittest.TestCase):
    """The facts, from profile rows alone. No dataset is read here, so a
    detector can be checked against a name the fixtures do not carry."""

    def facts(self, columns, total_obs=100, constants=None):
        return dc.facts_from_profile_rows(
            "x.dta", profile_rows(total_obs, columns), constants)["facts"]

    def test_a_cluster_column_under_another_name_is_still_the_psu(self):
        for name in ("psu", "cluster", "ea_code", "enum_area", "segment"):
            with self.subTest(name=name):
                self.assertTrue(
                    self.facts([(name, "", "categorical", 12)])["has_psu"],
                    name)

    def test_a_weight_under_another_name_is_still_a_weight(self):
        for name in ("weight", "wgt", "hhweight", "pweight", "expfactor"):
            with self.subTest(name=name):
                self.assertTrue(
                    self.facts([(name, "", "continuous", 90)])["has_weight"],
                    name)

    def test_a_column_that_only_looks_like_a_key_is_not_one(self):
        facts = self.facts([("wage", "Monthly wage", "continuous", 90)])
        self.assertFalse(facts["has_household_id"])
        self.assertFalse(facts["has_person_id"])

    def test_the_demographic_block_needs_two_of_its_own(self):
        self.assertFalse(
            self.facts([("age", "", "continuous", 60)])
            ["has_demographic_block"])
        self.assertTrue(
            self.facts([("age", "", "continuous", 60),
                        ("sex", "", "binary", 2)])["has_demographic_block"])

    def test_a_period_column_with_one_value_is_a_slice_marker(self):
        record = dc.facts_from_profile_rows(
            "x.dta", profile_rows(100, [("month", "Month", "constant", 1)]),
            {"month": 3.0})
        self.assertTrue(record["facts"]["period_is_constant"])
        self.assertEqual(3.0, record["period_value"])

    def test_a_date_column_with_many_values_is_not_a_period_marker(self):
        """A column called period that holds hundreds of values is a date,
        not a slice marker, and it must not order an append."""
        record = dc.facts_from_profile_rows(
            "x.dta", profile_rows(5000, [("period", "Date", "continuous",
                                          900)]))
        self.assertFalse(record["facts"]["has_period"])
        self.assertIsNone(record["period_variable"])

    def test_a_date_column_does_not_hide_the_slice_marker_behind_it(self):
        """``week`` holds 80 values, so it is a date. ``month`` is constant
        and is the real slice marker. A reader that stops at the first
        period-named column loses the append."""
        record = dc.facts_from_profile_rows(
            "x.dta",
            profile_rows(5000, [("week", "Week of the year", "continuous", 80),
                                ("month", "Month", "constant", 1)]),
            {"month": 3.0})
        self.assertTrue(record["facts"]["has_period"])
        self.assertTrue(record["facts"]["period_is_constant"])
        self.assertEqual("month", record["period_variable"])
        self.assertEqual(3.0, record["period_value"])

    def test_the_constant_column_is_preferred_over_the_one_that_moves(self):
        """``wave`` moves inside the file and ``month`` does not. The
        constant one marks the slice, whatever order the columns sit in."""
        record = dc.facts_from_profile_rows(
            "x.dta",
            profile_rows(400, [("month", "Month", "constant", 1),
                               ("wave", "Wave", "categorical", 4)]),
            {"month": 5.0})
        self.assertEqual("month", record["period_variable"])
        self.assertTrue(record["facts"]["period_is_constant"])

    def test_a_hidden_slice_marker_still_makes_the_append_rule_fire(self):
        """The whole point of looking past the date column: two files that
        differ only in a constant month are an append pair."""
        def record(name, month):
            found = dc.facts_from_profile_rows(
                name,
                profile_rows(100, [("week", "Week", "continuous", 80),
                                   ("month", "Month", "constant", 1)]),
                {"month": month})
            found.update({"classification": "labor",
                          "module_words": ("labor",), "subset_words": (),
                          "period_word": ""})
            return found

        master, reason = dc.choose_master([record("b.dta", 2.0),
                                           record("a.dta", 1.0)])
        self.assertEqual("a.dta", master)
        self.assertIn("earliest period", reason)


class TestTheBoundary(unittest.TestCase):
    """No data value and no category value may reach a model."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.survey = fixtures.build(Path(cls._tmp.name))
        cls.records = dc.collect_facts(fixtures.stata_dir(cls.survey))
        cls.payload = dc.build_payload(cls.records)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_neither_sentinel_is_anywhere_in_the_payload(self):
        self.assertNotIn(fixtures.SENTINEL_TEXT, self.payload)
        self.assertNotIn(str(fixtures.SENTINEL_NUMBER), self.payload)

    def test_no_category_value_and_no_category_label_reaches_the_model(self):
        """The count of categories goes; the codes and their words stay."""
        for word in ("Employed", "Unemployed", "Urban", "Rural", "Male",
                     "Female", "Farming"):
            self.assertNotIn(word, self.payload, word)

    def test_the_period_value_that_orders_the_append_stays_in_the_code(self):
        """The rule needs the value of the constant month column. The
        model is never shown it, because it is a data value."""
        record = next(r for r in self.records
                      if r["file"] == "persons_jan.dta")
        self.assertIsNotNone(record["period_value"])
        self.assertNotIn("period_value", dc.payload_entry(record))

    def test_a_period_value_held_as_text_stays_in_the_code_too(self):
        """The append rule now reads a month held as the word ``January``.
        A word out of a data cell is a data value like any other, and it
        must not cross into the payload."""
        record = dict(self.records[0], period_value="JANUARY_SENTINEL_LEAK",
                      period_variable="month")
        entry = dc.payload_entry(record)
        self.assertNotIn("JANUARY_SENTINEL_LEAK", json.dumps(entry,
                                                             default=str))
        self.assertNotIn("period_value", entry)
        self.assertNotIn("period_variable", entry)

    def test_the_payload_carries_exactly_what_angelo_listed(self):
        entry = json.loads(self.payload)[0]
        self.assertEqual({"file", "rows", "variables", "columns", "facts"},
                         set(entry))
        self.assertTrue(set(entry["columns"][0]) <= {"name", "label",
                                                     "categories"})
        self.assertEqual({"has_psu", "has_strata", "has_weight",
                          "has_household_id", "has_person_id", "has_period",
                          "period_is_constant"},
                         set(entry["facts"]))

    def test_a_new_key_on_the_record_does_not_reach_the_model_on_its_own(self):
        """The allow list is the boundary. A field added to the record for
        some later use must not appear in the payload by accident."""
        record = dict(self.records[0])
        record["secret_column_maximum"] = fixtures.SENTINEL_NUMBER
        self.assertNotIn("secret_column_maximum", dc.payload_entry(record))
        self.assertNotIn(str(fixtures.SENTINEL_NUMBER),
                         json.dumps(dc.payload_entry(record)))


# ---------------------------------------------------------------------------
# the notes
# ---------------------------------------------------------------------------


class TestTheNotes(unittest.TestCase):
    def setUp(self):
        self.vocabulary = dc.load_vocabulary()

    def test_a_raw_variable_name_is_dropped_from_the_note(self):
        text, dropped = dc.clean_note(
            "It carries the secondary activities in b12a and the wage.",
            ["b12a", "wage"], self.vocabulary)
        self.assertNotIn("b12a", text)
        self.assertEqual(["b12a"], dropped)

    def test_a_raw_name_that_is_also_a_gld_concept_stays(self):
        """``age`` is a GLD concept and a column name at the same time.
        Dropping it would lose the concept to spite the column."""
        text, dropped = dc.clean_note(
            "It carries age and sex.", ["age", "sex"], self.vocabulary)
        self.assertIn("age", text)
        self.assertIn("sex", text)
        self.assertEqual([], dropped)

    def test_a_concept_that_is_only_a_raw_name_is_dropped_whole(self):
        kept, dropped = dc.clean_concepts(
            ["b12a", "labor status"], ["b12a"], self.vocabulary)
        self.assertEqual(["labor status"], kept)
        self.assertEqual(["b12a"], dropped)

    def test_a_raw_name_inside_a_concept_goes_and_the_rest_stays(self):
        """A concept is cleaned word by word, the same way a note is. A
        concept that holds a raw name AND real words kept the raw name
        when the whole phrase was the unit of the decision."""
        kept, dropped = dc.clean_concepts(
            ["vocational training field in voc7", "labor status"],
            ["voc7"], self.vocabulary)
        self.assertNotIn("voc7", " ".join(kept))
        self.assertIn("vocational training field", kept[0])
        self.assertEqual(["voc7"], dropped)
        self.assertEqual(2, len(kept))

    def test_a_concept_that_is_a_gld_concept_and_a_column_name_stays(self):
        """``age`` names a column here and it is also a GLD concept. The
        concept stays, exactly as it does inside a note."""
        kept, dropped = dc.clean_concepts(
            ["age", "wage payment"], ["age", "wage"], self.vocabulary)
        self.assertEqual(["age", "wage payment"], kept)
        self.assertEqual([], dropped)

    def test_a_note_is_kept_to_one_paragraph(self):
        text, _ = dc.clean_note("first line\n\nsecond line", [],
                                self.vocabulary)
        self.assertEqual("first line second line", text)

    def test_an_essay_is_cut_and_the_cut_is_visible(self):
        text, _ = dc.clean_note("word " * 400, [], self.vocabulary)
        self.assertLess(len(text), 700)
        self.assertTrue(text.endswith("[note cut here]"))


# ---------------------------------------------------------------------------
# the step, end to end, with a fake adapter
# ---------------------------------------------------------------------------


GOOD_ANSWER = answer(
    ("educ.dta", "educ",
     "The education module. It carries years of education, the education "
     "level and current school attendance, and the vocational training "
     "field in voc7."),
    ("hh.dta", "demog household-only",
     "One row per household. It carries the sampling design, the household "
     "weight, the urban or rural location and the household size."),
    ("persons_feb.dta", "labor february-only",
     "The labor module for February. It carries the labor status, the "
     "secondary activities, age, sex and the wage payment."),
    ("persons_jan.dta", "labor january-only",
     "The labor module for January. It carries the labor status, the "
     "secondary activities, age, sex and the wage payment."),
)


class TestTheStep(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._shared = tempfile.TemporaryDirectory()
        cls.survey = fixtures.build(Path(cls._shared.name))
        cls.records = dc.collect_facts(fixtures.stata_dir(cls.survey))

    @classmethod
    def tearDownClass(cls):
        cls._shared.cleanup()

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.out = Path(self._tmp.name)

    def classify(self, obj=None, adapter=None) -> tuple[dict, FakeAdapter]:
        adapter = adapter or FakeAdapter([FakeOutcome(
            json.loads(json.dumps(obj if obj is not None else GOOD_ANSWER)))])
        result = dc.classify("TST_2026_LFS", self.records, self.out, adapter)
        return result, adapter

    def test_one_model_call_covers_the_whole_survey(self):
        result, adapter = self.classify()
        self.assertEqual("classified", result["status"])
        self.assertEqual(1, adapter.calls)
        self.assertEqual(4, len(result["rows"]))

    def test_the_master_is_the_earliest_slice_of_the_append_pair(self):
        result, _ = self.classify()
        self.assertEqual("persons_jan.dta", result["master"])
        positions = {row["dataset"]: row["position"] for row in result["rows"]}
        self.assertEqual("M", positions["persons_jan.dta"])
        self.assertEqual(["persons_jan.dta"],
                         [name for name, mark in positions.items()
                          if mark == "M"])

    def test_the_masters_note_ends_with_the_rule_that_chose_it(self):
        result, _ = self.classify()
        number = next(row["note"] for row in result["rows"]
                      if row["position"] == "M")
        note = result["notes"][number - 1]
        self.assertTrue(note.rstrip().endswith(
            "and it holds the earliest period."), note)

    def test_the_note_number_points_at_that_datasets_own_note(self):
        result, _ = self.classify()
        for position, row in enumerate(result["rows"], 1):
            self.assertEqual(position, row["note"])
        self.assertGreaterEqual(len(result["notes"]), len(result["rows"]))

    def test_a_raw_variable_name_in_a_note_is_dropped_and_said_so(self):
        result, _ = self.classify()
        note = result["notes"][0]
        self.assertNotIn("voc7", note)
        self.assertIn("educ.dta", result["dropped_variable_names"])
        self.assertTrue(any("voc7" in text for text in result["notes"][4:]))

    def test_a_raw_name_inside_a_concept_never_reaches_the_screen(self):
        """The concepts are printed inside the dataset's own note. A raw
        name that survives there makes the drop note a lie: the screen
        says the name went, and the name is two lines above."""
        leaky = json.loads(json.dumps(GOOD_ANSWER))
        leaky["datasets"][0]["concepts"] = [
            "years of education", "vocational training field in voc7",
            "household and person keys"]
        result, _ = self.classify(leaky)
        for note in result["notes"][:4]:
            self.assertNotIn("voc7", note)
        self.assertIn("voc7", result["dropped_variable_names"]["educ.dta"])
        self.assertTrue(any("voc7" in text for text in result["notes"][4:]))
        self.assertIn("vocational training field",
                      " ".join(result["notes"][:4]))

    def test_a_word_outside_the_vocabulary_is_kept_and_named_in_the_note(self):
        result, _ = self.classify(answer(
            ("educ.dta", "fishing", "The fishing module."),
            ("hh.dta", "demog", "One row per household."),
            ("persons_feb.dta", "labor", "February."),
            ("persons_jan.dta", "labor", "January.")))
        self.assertEqual("fishing", result["rows"][0]["classification"])
        self.assertEqual([{"dataset": "educ.dta", "word": "fishing"}],
                         result["own_words"])
        self.assertIn("model's own", result["notes"][0])
        self.assertIn("fishing", result["review_reason"])

    def test_an_answer_that_names_a_file_the_survey_does_not_hold_is_refused(self):
        result, _ = self.classify(answer(
            ("educ.dta", "educ", "x"), ("hh.dta", "demog", "x"),
            ("persons_feb.dta", "labor", "x"),
            ("persons_jan.dta", "labor", "x"),
            ("ghost.dta", "labor", "x")))
        self.assertEqual("answer_refused", result["status"])
        self.assertIn("ghost.dta", result["errors"][0])
        self.assertIn("does not hold", result["errors"][0])
        self.assertEqual([], result["rows"])

    def test_an_answer_that_misses_a_file_is_refused(self):
        result, _ = self.classify(answer(
            ("educ.dta", "educ", "x"), ("hh.dta", "demog", "x"),
            ("persons_jan.dta", "labor", "x")))
        self.assertEqual("answer_refused", result["status"])
        self.assertIn("persons_feb.dta", result["errors"][0])
        self.assertIn("says nothing about", result["errors"][0])

    def test_a_refused_answer_is_not_kept_and_is_asked_again(self):
        """A wrong answer must not be served from the cache tomorrow."""
        bad = answer(("educ.dta", "educ", "x"))
        self.classify(bad)
        result, adapter = self.classify()
        self.assertEqual(1, adapter.calls)
        self.assertEqual("classified", result["status"])

    def test_an_answer_that_does_not_fit_the_schema_is_a_stop(self):
        result, _ = self.classify({"datasets": [{"file": "educ.dta"}]})
        self.assertEqual("model_output_invalid", result["status"])

    def test_a_failed_call_is_reported_and_nothing_is_invented(self):
        class Boom:
            def classify(self, packet):
                raise RuntimeError("the gateway said no")

        result = dc.classify("TST", self.records, self.out, Boom())
        self.assertEqual("model_call_failed", result["status"])
        self.assertIn("the gateway said no", result["errors"][0])
        self.assertEqual([], result["rows"])

    def test_the_second_run_costs_nothing(self):
        first, first_adapter = self.classify()
        second, second_adapter = self.classify(
            adapter=FakeAdapter([]))  # no scripted answer: a call would fail
        self.assertEqual(1, first_adapter.calls)
        self.assertEqual(0, second_adapter.calls)
        self.assertEqual(1, second["cache_hits"])
        self.assertEqual(first["rows"], second["rows"])
        self.assertEqual(first["notes"], second["notes"])

    def test_a_changed_survey_is_asked_again(self):
        """The key is a hash of the exact payload, so one new dataset
        cannot be answered from yesterday's table."""
        self.classify()
        shorter = self.records[:3]
        adapter = FakeAdapter([FakeOutcome(answer(
            ("educ.dta", "educ", "x"), ("hh.dta", "demog", "x"),
            ("persons_feb.dta", "labor", "x")))])
        dc.classify("TST_2026_LFS", shorter, self.out, adapter)
        self.assertEqual(1, adapter.calls)

    def test_a_survey_with_one_file_is_all_in_one_and_the_master(self):
        with tempfile.TemporaryDirectory() as tmp:
            survey = fixtures.build_one_file(Path(tmp))
            records = dc.collect_facts(
                survey / "ONE_2026_LFS_V01_M" / "Data" / "Stata")
            adapter = FakeAdapter([FakeOutcome(answer(
                ("everything.dta", "all-in-one",
                 "The whole survey in one file. It carries the sampling "
                 "design, age, sex, the labor status and the wage "
                 "payment."),))])
            result = dc.classify("ONE_2026_LFS", records, Path(tmp), adapter)
        self.assertEqual(1, len(result["rows"]))
        self.assertEqual("all-in-one", result["rows"][0]["classification"])
        self.assertEqual("M", result["rows"][0]["position"])
        self.assertIn("only dataset", result["master_rule"])

    def test_no_dataset_at_all_asks_no_model(self):
        adapter = FakeAdapter([])
        result = dc.classify("TST", [], self.out, adapter)
        self.assertEqual("no_datasets", result["status"])
        self.assertEqual(0, adapter.calls)


# ---------------------------------------------------------------------------
# the screen and the files
# ---------------------------------------------------------------------------


class TestTheScreenAndTheFiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._shared = tempfile.TemporaryDirectory()
        cls.survey = fixtures.build(Path(cls._shared.name))
        cls.records = dc.collect_facts(fixtures.stata_dir(cls.survey))

    @classmethod
    def tearDownClass(cls):
        cls._shared.cleanup()

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.out = Path(self._tmp.name)
        adapter = FakeAdapter([FakeOutcome(
            json.loads(json.dumps(GOOD_ANSWER)))])
        self.result = dc.classify("TST_2026_LFS", self.records, self.out,
                                  adapter)

    def test_the_table_has_angelos_four_columns_in_his_order(self):
        screen = RecordingUI()
        dc.render(self.result, screen)
        columns, rows, justify, _ = screen.tables[0]
        self.assertEqual(["dataset", "classification", "position", "note"],
                         columns)
        self.assertEqual(4, len(rows))
        self.assertEqual("right", justify["note"])

    def test_the_note_cell_holds_a_number_and_the_words_are_below(self):
        screen = RecordingUI()
        dc.render(self.result, screen)
        _, rows, _, _ = screen.tables[0]
        cells = [row[3] for row in rows]
        self.assertEqual(["[1]", "[2]", "[3]", "[4]"], cells)
        title, notes = screen.notes[0]
        self.assertIn(str(len(notes)), title)
        self.assertGreaterEqual(len(notes), 4)

    def test_the_number_in_the_cell_picks_out_that_datasets_note(self):
        screen = RecordingUI()
        dc.render(self.result, screen)
        _, rows, _, _ = screen.tables[0]
        _, notes = screen.notes[0]
        master_row = next(row for row in rows if row[2][0] == "M")
        number = int(master_row[3].strip("[]"))
        self.assertIn("It is the master because", notes[number - 1])

    def test_the_position_column_says_m_once_and_u_for_the_rest(self):
        screen = RecordingUI()
        dc.render(self.result, screen)
        _, rows, _, _ = screen.tables[0]
        marks = [row[2][0] for row in rows]
        self.assertEqual(1, marks.count("M"))
        self.assertEqual(3, marks.count("U"))

    def test_the_real_ui_prints_the_table_and_the_notes(self):
        """Against Codes/readiness/ui.py itself, in plain mode, so the
        renderers this step names are the renderers it really uses."""
        import io
        import contextlib

        sys.path.insert(0, str(HERE.parents[1] / "readiness"))
        import ui  # noqa: PLC0415

        ui.force_plain()
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            dc.render(self.result, ui)
        text = buffer.getvalue()
        self.assertIn("dataset", text)
        self.assertIn("classification", text)
        self.assertIn("persons_jan.dta", text)
        self.assertIn("[4]", text)
        self.assertIn("It is the master because", text)

    def test_both_files_are_written_beside_the_other_prep_outputs(self):
        written = dc.write_reports(self.result, self.out)
        self.assertEqual("dataset-classification.json", written["json"].name)
        self.assertEqual("dataset-classification.md", written["md"].name)
        self.assertTrue(written["json"].is_file())
        self.assertTrue(written["md"].is_file())

    def test_the_json_and_the_markdown_carry_the_same_table(self):
        written = dc.write_reports(self.result, self.out)
        data = json.loads(written["json"].read_text(encoding="utf-8"))
        markdown = written["md"].read_text(encoding="utf-8")
        for row in data["rows"]:
            line = (f"| `{row['dataset']}` | {row['classification']} "
                    f"| {row['position']} | [{row['note']}] |")
            self.assertIn(line, markdown)
        self.assertEqual(len(data["rows"]),
                         sum(1 for line in markdown.splitlines()
                             if line.startswith("| `")))

    def test_the_markdown_carries_the_same_numbered_notes(self):
        written = dc.write_reports(self.result, self.out)
        data = json.loads(written["json"].read_text(encoding="utf-8"))
        markdown = written["md"].read_text(encoding="utf-8")
        self.assertIn(f"## Notes ({len(data['notes'])})", markdown)
        for number, note in enumerate(data["notes"], 1):
            self.assertIn(f"{number}. {note}", markdown)

    def test_a_file_from_an_earlier_run_does_not_outlive_it(self):
        dc.write_reports(self.result, self.out)
        removed = dc.remove_stale_outputs(self.out)
        self.assertEqual(sorted(dc.OUTPUT_NAMES), sorted(removed))
        self.assertFalse((self.out / dc.JSON_NAME).exists())

    def test_the_answer_already_paid_for_survives_a_stale_sweep(self):
        dc.remove_stale_outputs(self.out)
        self.assertTrue((self.out / dc.CACHE_NAME).is_file())


# ---------------------------------------------------------------------------
# the prompt and the schema
# ---------------------------------------------------------------------------


class TestThePromptAndTheSchema(unittest.TestCase):
    def test_the_vocabulary_is_rendered_into_the_prompt(self):
        text = dc.load_prompt()
        self.assertNotIn("{{VOCABULARY}}", text)
        self.assertIn("all-in-one", text)
        self.assertIn("january-only", text)

    def test_the_two_placeholders_the_adapter_fills_are_left_alone(self):
        text = dc.load_prompt()
        self.assertIn("{{OUTPUT_SCHEMA}}", text)
        self.assertIn("{{FILE_CONTEXT}}", text)

    def test_the_prompt_tells_the_model_not_to_pick_the_master(self):
        self.assertIn("Do not say which dataset is the master",
                      dc.load_prompt())

    def test_an_edit_to_the_prompt_re_asks_every_survey_once(self):
        before = dc.question_fingerprint()
        vocabulary = dc.load_vocabulary()
        vocabulary["modules"] = vocabulary["modules"] + ["fishing"]
        self.assertNotEqual(before, dc.question_fingerprint(vocabulary))

    def test_the_contracts_hand_the_adapter_the_schema_and_the_validator(self):
        contracts = dc.ClassificationContracts()
        self.assertEqual(dc.CLASSIFICATION_SCHEMA,
                         contracts.raw["ai_classifier_schema"])
        with self.assertRaises(ValueError):
            contracts.validate_classifier_output({"datasets": "no"})


if __name__ == "__main__":
    unittest.main()
