#!/usr/bin/env python3
"""Tests for the dataset-relationships stage.

Every scenario is a small constructed survey written as real .dta files,
so the whole path runs: read, fingerprint, verdicts, sets, keys, do-file.
The shapes are the point, so the helpers build variables with the shapes
of age, sex, weight and ids rather than fixed toy columns.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import dataset_relationships as rel
import gld_signals

RNG = np.random.default_rng(7)
N = 400


def person_frame(start_id: int = 0, n: int = N, pid_name: str = "pid") -> pd.DataFrame:
    return pd.DataFrame({
        "hhid": [f"H{(start_id + i) // 4:05d}" for i in range(n)],
        pid_name: [start_id + i for i in range(n)],
        "age": RNG.integers(0, 95, n),
        "sex": RNG.choice([1, 2], n),
        "weight": RNG.uniform(50, 900, n).round(6),
    })


def employ_frame(start_id: int = 0, n: int = N, pid_name: str = "pid") -> pd.DataFrame:
    return pd.DataFrame({
        "hhid": [f"H{(start_id + i) // 4:05d}" for i in range(n)],
        pid_name: [start_id + i for i in range(n)],
        "employed": RNG.choice([0, 1], n),
        "hours": RNG.uniform(0, 60, n).round(2),
    })


class SurveyCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "THA_2003_LFS_V01_M"
        self.stata = self.root / "Data" / "Stata"
        self.stata.mkdir(parents=True)
        self.out = Path(self._tmp.name) / "out"

    def write(self, name: str, frame: pd.DataFrame) -> None:
        frame.to_stata(self.stata / name, write_index=False)

    def analyze(self):
        return rel.analyze(self.stata)

    def verdict(self, result, name: str) -> str:
        return next(d for d in result["datasets"] if d["name"] == name)["verdict"]


class TestConsiderOrDismiss(SurveyCase):
    def test_a_survey_file_is_considered_whatever_its_variable_names(self) -> None:
        """The Thai case: variables called A1, B07, labels not in English.
        Shape alone must keep it."""
        frame = person_frame()
        frame.columns = ["X01", "X02", "A1", "B07", "W1"]
        self.write("thai_q1.dta", frame)
        result = self.analyze()
        self.assertEqual("CONSIDER", self.verdict(result, "thai_q1.dta"))

    def test_a_lookup_table_is_proposed_for_dismissal_with_evidence(self) -> None:
        self.write("survey.dta", person_frame())
        self.write("xwalk.dta", pd.DataFrame({
            "nace2": [f"{i:04d}" for i in range(300)],
            "isic4": [f"{i + 7:04d}" for i in range(300)],
        }))
        result = self.analyze()
        row = next(d for d in result["datasets"] if d["name"] == "xwalk.dta")
        self.assertEqual("DISMISS", row["verdict"])
        self.assertIn("no variable has a GLD shape", row["why"])

    def test_one_gld_shaped_variable_is_enough_to_keep_a_dataset(self) -> None:
        """The bar is deliberately one. A false dismiss silently drops a
        source; a false consider costs a person one look."""
        self.write("weights_only.dta", pd.DataFrame(
            {"uid": range(N), "w": RNG.uniform(10, 400, N).round(6)}))
        result = self.analyze()
        self.assertEqual("CONSIDER", self.verdict(result, "weights_only.dta"))

    def test_an_auxiliary_file_is_rescued_by_its_link(self) -> None:
        """An interview-date file: one id, one text column, no GLD shape
        anywhere. Its id matches the person file, so it belongs to the
        survey. (A family-size file needs no rescue: its small codes
        already carry a stratum-like shape, and one shape keeps a file.)"""
        person = person_frame()
        self.write("person.dta", person)
        self.write("intdates.dta", pd.DataFrame(
            {"pid": person["pid"],
             "intdate": [f"2003-{1 + i % 9:02d}-{1 + i % 27:02d}"
                         for i in range(N)]}))
        result = self.analyze()
        row = next(d for d in result["datasets"] if d["name"] == "intdates.dta")
        self.assertEqual("CONSIDER", row["verdict"])
        self.assertIn("auxiliary", row["why"])


class TestSupersede(SurveyCase):
    def test_the_twin_with_more_variables_wins(self) -> None:
        """Two files, same people, one carries an extra variable: keep the
        fuller one and say why."""
        full = person_frame()
        self.write("person_v2.dta", full)
        self.write("person_v1.dta", full.drop(columns=["weight"]))
        result = self.analyze()
        self.assertEqual("CONSIDER", self.verdict(result, "person_v2.dta"))
        row = next(d for d in result["datasets"] if d["name"] == "person_v1.dta")
        self.assertEqual("SUPERSEDED", row["verdict"])
        self.assertEqual("person_v2.dta", row["superseded_by"])
        self.assertIn("5 variables to 4", row["why"])

    def test_two_halves_of_a_year_are_not_twins(self) -> None:
        """Same variables, DIFFERENT people: an append, never a supersede."""
        self.write("person_h1.dta", person_frame(start_id=0))
        self.write("person_h2.dta", person_frame(start_id=N))
        result = self.analyze()
        self.assertEqual("CONSIDER", self.verdict(result, "person_h1.dta"))
        self.assertEqual("CONSIDER", self.verdict(result, "person_h2.dta"))
        self.assertEqual(1, len(result["appends"]))


class TestMergeSetsAndAppends(SurveyCase):
    def quarterly(self, pid_name_h2: str = "pid") -> None:
        self.write("person_h1.dta", person_frame(0))
        self.write("employ_h1.dta", employ_frame(0))
        self.write("person_h2.dta", person_frame(N))
        self.write("employ_h2.dta", employ_frame(N, pid_name=pid_name_h2))

    def test_the_quarterly_survey_forms_two_sets_and_one_append(self) -> None:
        self.quarterly()
        result = self.analyze()
        multi = [g for g in result["merge_sets"] if len(g["members"]) > 1]
        self.assertEqual(2, len(multi))
        self.assertEqual(["A", "B"], [g["set"] for g in multi])
        self.assertEqual({"employ_h1.dta", "person_h1.dta"},
                         set(multi[0]["members"]))
        self.assertEqual(1, len(result["appends"]))
        self.assertEqual(["A", "B"], result["appends"][0]["sets"])
        self.assertNotIn("caveat", result["appends"][0])

    def test_links_are_measured_not_assumed(self) -> None:
        self.quarterly()
        result = self.analyze()
        in_a = [l for l in result["links"]
                if {l["a"], l["b"]} == {"person_h1.dta", "employ_h1.dta"}]
        self.assertEqual(1, len(in_a))
        self.assertEqual(1.0, in_a[0]["overlap"])

    def test_a_key_named_differently_in_one_file_is_called_out(self) -> None:
        """pid everywhere, pid2 in one file: the rename the person needs."""
        self.quarterly(pid_name_h2="pid2")
        result = self.analyze()
        renames = [i for i in result["issues"] if "Rename pid2 to pid" in i]
        self.assertEqual(1, len(renames), result["issues"])

    def test_a_text_and_numeric_key_mismatch_is_called_out(self) -> None:
        person = person_frame()
        employ = employ_frame()
        employ["pid"] = employ["pid"].astype(str)
        self.write("person.dta", person)
        self.write("employ.dta", employ)
        result = self.analyze()
        self.assertTrue(any("text" in i and "numeric" in i
                            for i in result["issues"]), result["issues"])

    def test_partial_overlap_reports_the_orphans(self) -> None:
        self.write("person.dta", person_frame(0))
        self.write("migrate.dta", employ_frame(N // 2))  # half orphans
        result = self.analyze()
        self.assertTrue(any("match nothing" in i for i in result["issues"]),
                        result["issues"])

    def test_a_single_dataset_stands_alone(self) -> None:
        self.write("person.dta", person_frame())
        result = self.analyze()
        self.assertEqual([], result["appends"])
        self.assertEqual(1, len(result["merge_sets"]))
        self.assertEqual(1, len(result["merge_sets"][0]["members"]))


class TestTheDoFileProposal(SurveyCase):
    def test_it_proposes_the_merges_and_appends_with_the_save_commented(self) -> None:
        self.write("person_h1.dta", person_frame(0))
        self.write("employ_h1.dta", employ_frame(0))
        self.write("person_h2.dta", person_frame(N))
        self.write("employ_h2.dta", employ_frame(N))
        result = self.analyze()
        self.out.mkdir()
        path = rel.write_assembly_do(result, self.out, self.stata)
        text = path.read_text(encoding="utf-8")
        self.assertIn("merge 1:1", text)
        self.assertIn("append", text)
        self.assertIn('* save "assembled_survey.dta", replace', text)
        # Stata tempfile saves (save "`handle'") are how the proposal
        # holds intermediate steps; only a save to a real FILE would touch
        # the survey, and none may exist outside a comment.
        self.assertNotRegex(text, r'(?m)^save "[^`]')

    def test_nothing_to_assemble_writes_no_file(self) -> None:
        """An empty proposal is noise with a filename."""
        self.write("person.dta", person_frame())
        result = self.analyze()
        self.out.mkdir()
        self.assertIsNone(rel.write_assembly_do(result, self.out, self.stata))
        self.assertFalse((self.out / rel.DO_NAME).exists())

    def test_the_dismissals_are_stated_at_the_top(self) -> None:
        self.write("person_h1.dta", person_frame(0))
        self.write("employ_h1.dta", employ_frame(0))
        self.write("xwalk.dta", pd.DataFrame(
            {"a": [f"{i:03d}" for i in range(200)],
             "b": [f"{i:03d}" for i in range(200)]}))
        result = self.analyze()
        self.out.mkdir()
        text = rel.write_assembly_do(result, self.out, self.stata).read_text()
        self.assertIn("xwalk.dta: DISMISS", text)


class TestSignals(unittest.TestCase):
    """Each fingerprint, both directions."""

    def test_a_weight_is_recognised(self) -> None:
        series = pd.Series(RNG.uniform(50, 900, 300).round(6))
        self.assertIsNotNone(gld_signals.weight_signal("w", series))

    def test_an_integer_code_is_not_a_weight(self) -> None:
        series = pd.Series(RNG.integers(1, 9, 300))
        self.assertIsNone(gld_signals.weight_signal("w", series))

    def test_age_is_recognised(self) -> None:
        self.assertIsNotNone(gld_signals.age_signal(
            "A7", pd.Series(RNG.integers(0, 95, 300))))

    def test_a_percentage_is_not_an_age(self) -> None:
        self.assertIsNone(gld_signals.age_signal(
            "p", pd.Series(RNG.uniform(0, 100, 300))))

    def test_a_binary_code_is_recognised_but_not_named_sex(self) -> None:
        signal = gld_signals.binary_signal("B1", pd.Series(RNG.choice([1, 2], 300)))
        self.assertIsNotNone(signal)
        self.assertNotEqual("male", signal.gld_target)

    def test_a_lopsided_flag_is_not_taken_for_one(self) -> None:
        values = pd.Series([1] * 290 + [2] * 10)
        self.assertIsNone(gld_signals.binary_signal("rare", values))

    def test_an_id_is_linking_evidence_never_relevance(self) -> None:
        self.assertEqual(gld_signals.LINKING_TARGET,
                         gld_signals.id_signal("uid", pd.Series(range(300))).gld_target)
        self.assertNotIn(gld_signals.id_signal, gld_signals.SUBSTANTIVE)

    def test_one_variable_yields_at_most_one_signal(self) -> None:
        frame = pd.DataFrame({"age": RNG.integers(0, 95, 300)})
        self.assertEqual(1, len(gld_signals.dataset_signals(frame)))


if __name__ == "__main__":
    unittest.main()


class TestKeyAlignment(SurveyCase):
    """Finding 4 and 7: ids that mean the same thing but drift in type
    or padding must link, and the do-file must align them provably."""

    def do_text(self, result) -> str:
        self.out.mkdir(exist_ok=True)
        path = rel.write_assembly_do(result, self.out, self.stata)
        return path.read_text() if path else ""

    def test_float_typed_ids_link_to_integer_ids(self) -> None:
        a = person_frame()
        b = employ_frame()
        b["pid"] = b["pid"].astype("float64")
        self.write("person.dta", a)
        self.write("employ.dta", b)
        result = self.analyze()
        self.assertEqual(1, len(result["links"]),
                         "1 and 1.0 are the same id")

    def test_a_padded_text_id_links_to_a_numeric_id_and_is_destrung(self) -> None:
        a = person_frame()
        b = employ_frame()
        b["pid"] = [f"{v:07d}" for v in b["pid"]]
        self.write("person.dta", a)
        self.write("employ.dta", b)
        result = self.analyze()
        self.assertEqual(1, len(result["links"]))
        text = self.do_text(result)
        self.assertIn("destring pid, replace", text)
        self.assertIn("destrings the text side", " ".join(result["issues"]))

    def test_two_text_ids_with_different_padding_destring_both(self) -> None:
        a = person_frame()
        a["pid"] = [f"{v:07d}" for v in a["pid"]]
        b = employ_frame()
        b["pid"] = [str(v) for v in b["pid"]]
        self.write("person.dta", a)
        self.write("employ.dta", b)
        result = self.analyze()
        self.assertEqual(1, len(result["links"]))
        text = self.do_text(result)
        self.assertEqual(2, text.count("destring pid, replace"),
                         "both sides align to the same numeric key")
        self.assertIn("different zero-padding", " ".join(result["issues"]))

    def test_colliding_padded_ids_refuse_alignment_and_say_so(self) -> None:
        """The other direction: '042' and '42' INSIDE one column may be
        different people (hierarchical padding). Raw values are kept, no
        destring is proposed, and a person is told."""
        a = person_frame()
        b = employ_frame()
        pids = [f"{v:07d}" for v in b["pid"]]
        pids[0] = "042"
        pids[1] = "42"
        b["pid"] = pids
        self.write("person.dta", a)
        self.write("employ.dta", b)
        result = self.analyze()
        issues = " ".join(result["issues"])
        self.assertIn("collide once padding is ignored", issues)
        self.assertIn("42", issues)
        self.assertNotIn("destring", self.do_text(result))

    def test_a_float_rotted_key_is_named_damaged_not_aligned(self) -> None:
        """Ids beyond 2^24 in a Stata float are rounded at source. Both
        sides round the same way, so the values 'match'; no conversion
        can rebuild the real key, and the issue says fix it upstream."""
        big = np.arange(30_000_000, 30_000_000 + 4 * N, 4)
        a = person_frame()
        a["pid"] = big.astype("float32")
        b = employ_frame()
        b["pid"] = big.astype("float32")
        self.write("person.dta", a)
        self.write("employ.dta", b)
        result = self.analyze()
        issues = " ".join(result["issues"])
        self.assertIn("float precision", issues)
        self.assertIn("fix the type", issues.lower())
        self.assertNotIn("destring", self.do_text(result))


class TestThePanelGuard(SurveyCase):
    """Finding 2: same people plus same schema is not yet 'delivered
    twice'. Only agreeing VALUES supersede a twin."""

    def wave_frames(self):
        one = person_frame()
        two = one.copy()
        # A second interview: three of five columns re-answered.
        two["age"] = one["age"] + 1
        two["weight"] = RNG.uniform(50, 900, N).round(6)
        two["sex"] = one["sex"]
        return one, two

    def test_a_second_wave_is_not_superseded(self) -> None:
        one, two = self.wave_frames()
        self.write("wave1.dta", one)
        self.write("wave2.dta", two)
        result = self.analyze()
        self.assertEqual("CONSIDER", self.verdict(result, "wave1.dta"))
        self.assertEqual("CONSIDER", self.verdict(result, "wave2.dta"))
        issues = " ".join(result["issues"])
        self.assertIn("repeated measurement", issues)
        self.assertIn("A person decides", issues)

    def test_identical_bytes_still_supersede(self) -> None:
        one = person_frame()
        self.write("copy1.dta", one)
        (self.stata / "copy2.dta").write_bytes(
            (self.stata / "copy1.dta").read_bytes())
        result = self.analyze()
        verdicts = {self.verdict(result, "copy1.dta"),
                    self.verdict(result, "copy2.dta")}
        self.assertEqual({"CONSIDER", "SUPERSEDED"}, verdicts)
        superseded = next(d for d in result["datasets"]
                          if d["verdict"] == "SUPERSEDED")
        self.assertIn("identical bytes", superseded["why"])

    def test_a_missing_recode_twin_still_supersedes(self) -> None:
        """The other direction: a re-export that only blanks some values
        agrees everywhere both sides hold a value, and IS a duplicate."""
        one = person_frame()
        two = one.copy()
        two.loc[two.index[:40], "age"] = np.nan
        self.write("full.dta", one)
        self.write("blanked.dta", two)
        result = self.analyze()
        self.assertEqual("SUPERSEDED", self.verdict(result, "blanked.dta"))
        self.assertEqual("CONSIDER", self.verdict(result, "full.dta"))

    def test_a_row_counter_key_is_named_as_one(self) -> None:
        one = person_frame(start_id=1)
        two = one.copy()
        two["age"] = one["age"] + 2
        two["weight"] = RNG.uniform(50, 900, N).round(6)
        self.write("q1.dta", one)
        self.write("q2.dta", two)
        result = self.analyze()
        self.assertIn("row counter", " ".join(result["issues"]))

    def test_oversize_twins_are_left_for_a_person(self) -> None:
        one, two = self.wave_frames()
        self.write("wave1.dta", one)
        self.write("wave2.dta", two)
        old = rel.DUPLICATE_COMPARE_MAX_BYTES
        rel.DUPLICATE_COMPARE_MAX_BYTES = 1
        try:
            result = self.analyze()
        finally:
            rel.DUPLICATE_COMPARE_MAX_BYTES = old
        self.assertEqual("CONSIDER", self.verdict(result, "wave1.dta"))
        self.assertEqual("CONSIDER", self.verdict(result, "wave2.dta"))
        self.assertIn("too large to value-compare",
                      " ".join(result["issues"]))
