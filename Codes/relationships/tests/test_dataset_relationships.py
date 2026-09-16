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
import stata_exec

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

    def test_nothing_to_assemble_removes_previous_proposal_and_verification(self):
        self.write("person.dta", person_frame())
        self.out.mkdir()
        names = (rel.DO_NAME, rel.VERIFY_DO_NAME,
                 "assembly_verification.json", "assembly_verification.md")
        for name in names:
            (self.out / name).write_text("previous result")
        self.assertIsNone(rel.write_assembly_do(self.analyze(), self.out, self.stata))
        for name in names:
            self.assertFalse((self.out / name).exists(), name)

    def test_empty_cli_run_writes_current_empty_report_and_removes_old_assembly(self):
        import json

        self.out.mkdir()
        for name in (rel.DO_NAME, rel.VERIFY_DO_NAME, "assembly_verification.json"):
            (self.out / name).write_text("previous result")
        self.assertEqual(0, rel.main([str(self.root), "--out", str(self.out)]))
        report = json.loads((self.out / "dataset_relationships.json").read_text())
        self.assertEqual([], report["datasets"])
        self.assertFalse((self.out / rel.VERIFY_DO_NAME).exists())
        self.assertFalse((self.out / "assembly_verification.json").exists())

    def test_cli_emitter_failure_does_not_publish_a_partial_assembly(self):
        from unittest import mock

        self.write("person.dta", person_frame())

        def failing_emitter(*args, **kwargs):
            (self.out / rel.DO_NAME).write_text("partial proposal")
            raise OSError("write failed")

        with mock.patch.object(rel, "write_assembly_do", side_effect=failing_emitter):
            with self.assertRaises(OSError):
                rel.main([str(self.root), "--out", str(self.out)])
        for name in (rel.DO_NAME, rel.VERIFY_DO_NAME, "dataset_relationships.json",
                     "dataset_relationships.md"):
            self.assertFalse((self.out / name).exists(), name)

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


class TestTwinLabScenarios(unittest.TestCase):
    """The scenarios Angelo asked to see run: one changed column, and a
    person duplicated inside one file."""

    def _survey(self, frames: dict) -> Path:
        import pyreadstat
        import tempfile

        tmp = tempfile.mkdtemp()
        stata = Path(tmp) / "Data" / "Stata"
        stata.mkdir(parents=True)
        for name, frame in frames.items():
            pyreadstat.write_dta(frame, str(stata / name))
        return stata

    def _people(self, n=120):
        import numpy as np
        import pandas as pd

        rng = np.random.default_rng(3)
        pids = list(range(5000, 5000 + n))
        return pd.DataFrame({
            "pid": pids,
            "hhid": [900 + p // 3 for p in pids],
            "age": rng.integers(15, 80, n),
            "sex": rng.integers(1, 3, n),
            "income": rng.integers(500, 9000, n).astype(float),
            "hours": rng.integers(0, 60, n),
        })

    def test_one_changed_column_keeps_both_and_names_the_column(self):
        base = self._people()
        fixed = base.copy()
        fixed.loc[fixed.index[:40], "income"] += 1111.0
        stata = self._survey({"v1.dta": base, "v2.dta": fixed})
        records = rel.profile_datasets(stata)
        rel.decide_verdicts(records)
        self.assertEqual({"CONSIDER"}, {r["verdict"] for r in records},
                         "one changed column supersedes nothing")
        notes = [n for r in records for n in r.get("twin_notes") or []]
        self.assertTrue(notes)
        why = notes[0]["why"]
        self.assertIn("(income)", why, "the differing column is named")
        self.assertTrue(why.startswith("the answers differ"),
                        "the sentence composes cleanly under its prefixes")
        graph = rel.build_relationships(records)
        issues = rel.find_issues(records, graph)
        line = next(i for i in issues if "hold the same people" in i)
        self.assertNotIn("but the shared key matches but", line)

    def test_a_duplicated_person_inside_one_file_is_reported(self):
        base = self._people()
        extra = base.iloc[[5]].copy()
        extra["income"] += 500.0
        import pandas as pd

        doubled = pd.concat([base, extra], ignore_index=True)
        stata = self._survey({"lfs.dta": doubled})
        records = rel.profile_datasets(stata)
        rel.decide_verdicts(records)
        graph = rel.build_relationships(records)
        issues = rel.find_issues(records, graph)
        line = next((i for i in issues if "nearly unique" in i), None)
        self.assertIsNotNone(line, "the doubled person must be reported")
        self.assertIn("1 id value(s) appear on more than one row", line)

    def test_a_fully_unique_id_raises_no_near_unique_issue(self):
        stata = self._survey({"lfs.dta": self._people()})
        records = rel.profile_datasets(stata)
        rel.decide_verdicts(records)
        graph = rel.build_relationships(records)
        issues = rel.find_issues(records, graph)
        self.assertEqual([], [i for i in issues if "nearly unique" in i],
                         "a clean key must not be flagged")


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


def digit_person_frame(start_id: int = 0, n: int = N,
                       members: int = 4) -> pd.DataFrame:
    """A person file whose hhid is a repeated DIGIT key (group shape)."""
    return pd.DataFrame({
        "hhid": [1000 + (start_id + i) // members for i in range(n)],
        "pid": [start_id + i for i in range(n)],
        "age": RNG.integers(0, 95, n),
        "sex": RNG.choice([1, 2], n),
        "weight": RNG.uniform(50, 900, n).round(6),
    })


def household_frame(n_households: int = N // 4) -> pd.DataFrame:
    return pd.DataFrame({
        "hhid": [1000 + i for i in range(n_households)],
        "hhweight": RNG.uniform(100, 2000, n_households).round(6),
    })


class TestGroupKeysAndCardinality(SurveyCase):
    """Finding 1 and 6: the household-to-person merge exists, and every
    merge carries its measured type instead of a hardcoded 1:1."""

    def do_text(self, result) -> str:
        self.out.mkdir(exist_ok=True)
        path = rel.write_assembly_do(result, self.out, self.stata)
        return path.read_text() if path else ""

    def test_a_household_file_links_m_to_1(self) -> None:
        self.write("person.dta", digit_person_frame())
        self.write("household.dta", household_frame())
        result = self.analyze()
        self.assertEqual(1, len(result["links"]),
                         "the repeated hhid must link to the unique one")
        link = result["links"][0]
        self.assertEqual("hhid", link["on"])
        self.assertIn(link["cardinality"], ("m:1", "1:m"))
        text = self.do_text(result)
        self.assertIn("merge m:1 hhid using", text,
                      "the person file is the base, so the household "
                      "attributes merge m:1 onto it")
        self.assertNotIn("merge 1:1 hhid", text)

    def test_a_household_roster_is_rescued_by_its_group_link(self) -> None:
        """The other half of finding 1: a bare roster (hhid plus one
        count) has no GLD shape of its own and used to stay DISMISSED."""
        roster = household_frame()
        roster["hsize"] = RNG.integers(1, 12, len(roster))
        roster = roster[["hhid", "hsize"]]
        self.write("person.dta", digit_person_frame())
        self.write("roster.dta", roster)
        result = self.analyze()
        self.assertEqual("CONSIDER", self.verdict(result, "roster.dta"))
        row = next(d for d in result["datasets"] if d["name"] == "roster.dta")
        self.assertIn("auxiliary", row["why"])

    def test_a_long_format_file_merges_m_to_1_not_1_to_1(self) -> None:
        person = digit_person_frame()
        activity = pd.DataFrame({
            "pid": np.repeat(np.arange(N), 3),
            "activity": RNG.integers(1, 9, N * 3),
            "hours": RNG.uniform(0, 60, N * 3).round(2),
        })
        self.write("person.dta", person)
        self.write("activity.dta", activity)
        result = self.analyze()
        self.assertEqual(1, len(result["links"]))
        text = self.do_text(result)
        self.assertIn("merge m:1 pid using", text,
                      "the activity file is the base (more rows), and "
                      "the person attributes merge m:1 onto it")
        self.assertNotIn("merge 1:1 pid", text)

    def test_a_pair_unique_on_neither_side_is_an_issue_not_a_merge(self) -> None:
        one = digit_person_frame()
        two = pd.DataFrame({
            "hhid": [1000 + i // 3 for i in range(300)],
            "spend": RNG.uniform(10, 500, 300).round(2),
        })
        self.write("person.dta", one)
        self.write("spending.dta", two)
        result = self.analyze()
        self.assertEqual([], result["links"])
        issues = " ".join(result["issues"])
        self.assertIn("m:m shape", issues)
        self.assertIn("no merge is proposed", issues)

    def test_missing_keys_are_named_on_the_link(self) -> None:
        person = digit_person_frame().astype({"pid": "float64"})
        person.loc[person.index[:3], "pid"] = np.nan
        self.write("person.dta", person)
        self.write("employ.dta", employ_frame())
        result = self.analyze()
        self.assertIn("carry a missing pid", " ".join(result["issues"]))


class TestAppendGroups(SurveyCase):
    """Findings 3, 8, 9: quarters become ONE marked chain, near-miss
    schemas still append, and a subset extract stays out."""

    def do_text(self, result) -> str:
        self.out.mkdir(exist_ok=True)
        path = rel.write_assembly_do(result, self.out, self.stata)
        return path.read_text() if path else ""

    def quarters(self, count: int = 4) -> None:
        for q in range(count):
            self.write(f"q{q + 1}.dta", person_frame(start_id=q * N))

    def test_four_quarters_are_one_chain_with_a_source_variable(self) -> None:
        self.quarters()
        result = self.analyze()
        self.assertEqual(1, len(result["appends"]),
                         "one group, not six pairs")
        entry = result["appends"][0]
        self.assertEqual(4, len(entry["sets"]))
        self.assertEqual(4 * N, entry["rows"], "no pairwise double count")
        text = self.do_text(result)
        self.assertEqual(3, text.count("append using"),
                         "one chain: use the first, append the other three")
        self.assertEqual(1, text.count("use "), "one chain, one use")
        self.assertIn('gen gld_append_source = "q1"', text)
        for q in (2, 3, 4):
            self.assertIn(f'replace gld_append_source = "q{q}" '
                          "if missing(gld_append_source)", text)

    def test_a_quarter_with_one_extra_variable_still_appends(self) -> None:
        self.write("q1.dta", person_frame())
        extra = person_frame(start_id=N)
        extra["province"] = RNG.integers(1, 9, N)
        self.write("q2.dta", extra)
        result = self.analyze()
        self.assertEqual(1, len(result["appends"]))
        caveats = " ".join(result["appends"][0].get("caveats") or [])
        self.assertIn("province", caveats)
        self.assertIn("fills them with missing", caveats)

    def test_a_subset_extract_never_joins_the_group(self) -> None:
        self.write("q1.dta", person_frame())
        extract = person_frame(start_id=N)[["pid", "age"]]
        self.write("extract.dta", extract)
        result = self.analyze()
        self.assertEqual([], result["appends"],
                         "containment says twin, jaccard says extract")

    def test_conflicting_value_labels_across_parts_are_an_issue(self) -> None:
        import pyreadstat  # noqa: PLC0415

        one, two = person_frame(), person_frame(start_id=N)
        pyreadstat.write_dta(
            one, str(self.stata / "q1.dta"),
            variable_value_labels={"sex": {1: "Male", 2: "Female"}})
        pyreadstat.write_dta(
            two, str(self.stata / "q2.dta"),
            variable_value_labels={"sex": {1: "Man", 2: "Woman"}})
        result = self.analyze()
        self.assertIn("different meanings", " ".join(result["issues"]))

    def test_a_panel_pair_reenters_the_append_list_with_its_caveat(self) -> None:
        """The heuristics judge's catch: when the twin guard says
        'repeated measurement', the pair must still be PROPOSED as an
        append with the caveat, not silently dropped."""
        one = person_frame()
        two = one.copy()
        two["age"] = one["age"] + 1
        two["weight"] = RNG.uniform(50, 900, N).round(6)
        self.write("wave1.dta", one)
        self.write("wave2.dta", two)
        result = self.analyze()
        self.assertEqual(1, len(result["appends"]))
        caveats = " ".join(result["appends"][0].get("caveats") or [])
        self.assertIn("A person decides the shape", caveats)


class TestChainEmission(SurveyCase):
    """Finding 10: the emitted key always belongs to a link whose other
    end is already in memory, and diagnostics survive the chain."""

    def do_text(self, result) -> str:
        self.out.mkdir(exist_ok=True)
        path = rel.write_assembly_do(result, self.out, self.stata)
        return path.read_text() if path else ""

    def test_a_three_file_chain_walks_the_links(self) -> None:
        person = digit_person_frame()
        employ = pd.DataFrame({
            "pid": np.arange(N),
            "employed": RNG.choice([0, 1], N),
            "hours": RNG.uniform(0, 60, N).round(2),
        })
        self.write("person.dta", person)
        self.write("employ.dta", employ)
        self.write("household.dta", household_frame())
        result = self.analyze()
        text = self.do_text(result)
        self.assertIn("merge 1:1 pid using", text)
        self.assertIn("merge m:1 hhid using", text)

    def test_partial_overlap_keeps_the_merge_diagnostics(self) -> None:
        self.write("person.dta", person_frame())
        self.write("employ.dta", employ_frame(start_id=N // 2))
        result = self.analyze()
        text = self.do_text(result)
        self.assertIn("generate(_mrg", text,
                      "orphan evidence must survive the merge")
        self.assertNotIn("nogenerate", text.split("generate(_mrg")[0]
                         .split("merge")[-1])


class TestCompositeKeys(SurveyCase):
    """Finding 5: hhid plus a line number is the most common person key
    in LFS deliveries, and no single column can find it."""

    def do_text(self, result) -> str:
        self.out.mkdir(exist_ok=True)
        path = rel.write_assembly_do(result, self.out, self.stata)
        return path.read_text() if path else ""

    def composite_person(self, hhid_as_text: bool = False) -> pd.DataFrame:
        frame = pd.DataFrame({
            "hhid": [1000 + i // 4 for i in range(N)],
            "lineno": [1 + i % 4 for i in range(N)],
            "age": RNG.integers(0, 95, N),
            "sex": RNG.choice([1, 2], N),
            "weight": RNG.uniform(50, 900, N).round(6),
        })
        if hhid_as_text:
            frame["hhid"] = frame["hhid"].astype(str)
        return frame

    def composite_detail(self) -> pd.DataFrame:
        return pd.DataFrame({
            "hhid": [1000 + i // 4 for i in range(N)],
            "lineno": [1 + i % 4 for i in range(N)],
            "hours": RNG.uniform(0, 60, N).round(2),
            "wage": RNG.uniform(100, 9000, N).round(2),
        })

    def test_hhid_plus_lineno_links_and_merges_on_both(self) -> None:
        self.write("person.dta", self.composite_person())
        self.write("detail.dta", self.composite_detail())
        result = self.analyze()
        self.assertEqual(1, len(result["links"]))
        link = result["links"][0]
        self.assertEqual(["hhid", "lineno"], sorted(link["on"]))
        self.assertTrue(link.get("composite"))
        self.assertEqual("1:1", link["cardinality"])
        text = self.do_text(result)
        self.assertIn("merge 1:1 hhid lineno using", text)

    def test_a_text_component_is_destrung_first(self) -> None:
        self.write("person.dta", self.composite_person(hhid_as_text=True))
        self.write("detail.dta", self.composite_detail())
        result = self.analyze()
        self.assertEqual(1, len(result["links"]))
        text = self.do_text(result)
        self.assertIn("destring hhid, replace", text)
        self.assertIn("two-column key", " ".join(result["issues"]))

    def test_an_empty_search_names_the_candidates(self) -> None:
        """The other direction: pairs and singles searched, nothing
        found, and the person is told where a wider key might hide."""
        one = self.composite_person()
        two = self.composite_detail()
        # Different households entirely: no tuple overlap anywhere.
        two["hhid"] = two["hhid"] + 5000
        self.write("person.dta", one)
        self.write("detail.dta", two)
        result = self.analyze()
        self.assertEqual([], result["links"])
        issues = " ".join(result["issues"])
        self.assertIn("three or more columns may exist", issues)
        self.assertIn("hhid", issues)

    def test_a_repeated_composite_side_merges_m_to_1(self) -> None:
        person = self.composite_person()
        visits = pd.DataFrame({
            "hhid": np.repeat([1000 + i // 4 for i in range(N)], 2),
            "lineno": np.repeat([1 + i % 4 for i in range(N)], 2),
            "visit": np.tile([1, 2], N),
            "spend": RNG.uniform(5, 400, N * 2).round(2),
        })
        self.write("person.dta", person)
        self.write("visits.dta", visits)
        result = self.analyze()
        self.assertEqual(1, len(result["links"]))
        self.assertIn(result["links"][0]["cardinality"], ("m:1", "1:m"))
        text = self.do_text(result)
        self.assertIn("merge m:1 hhid lineno using", text,
                      "the visits file has more rows, so it is the base "
                      "and the person attributes come in m:1")


def _heap5(rng, ages: list[int], share: float = 0.25) -> list[int]:
    """Reported ages: each adult rounds to the nearest 5 with the given
    probability, independently per wave. The heaping model is invented
    but plausible; it is not a measurement of a real survey."""
    out = []
    for age in ages:
        if age >= 20 and rng.random() < share:
            out.append(int(5 * round(age / 5)))
        else:
            out.append(int(age))
    return out


def _quasi_households(rng, count: int, min_members: int = 1) -> list[dict]:
    """Invented households: up to two adults first, children after."""
    homes = []
    sizes = rng.choice([1, 2, 3, 4, 5], count,
                       p=[0.08, 0.12, 0.30, 0.30, 0.20])
    for size in sizes:
        size = max(int(size), min_members)
        adults = min(size, 2)
        ages = ([int(a) for a in rng.integers(20, 76, adults)]
                + [int(a) for a in rng.integers(0, 19, size - adults)])
        homes.append({"region": int(rng.integers(1, 5)),
                      "ages": ages,
                      "sex": [int(s) for s in rng.integers(1, 3, size)],
                      "urban": int(rng.integers(0, 2))})
    return homes


def _quasi_frame(rng, homes: list[dict], reports: list[list[int]],
                 hh_name: str, pid_name: str, hh_base: int,
                 pid_base: int, with_age: bool = True) -> pd.DataFrame:
    """One survey file over the given households. 20 shared columns
    when with_age is True, so the append gate passes even when the two
    id columns are renamed (containment 20/22 = 0.91)."""
    rows = []
    pid = pid_base
    for index, home in enumerate(homes):
        for member, age in enumerate(reports[index]):
            row = {hh_name: hh_base + index, pid_name: pid,
                   "sexlike": home["sex"][member],
                   "urban": home["urban"],
                   "region": home["region"],
                   "weight": round(float(rng.uniform(50, 900)), 6),
                   "hours": round(float(rng.uniform(0.5, 60)), 2),
                   "income": round(float(rng.uniform(500, 9000)), 2)}
            if with_age:
                row["age"] = age
                row["educ"] = int(rng.integers(1, 9))
                row["marital"] = int(rng.integers(1, 5))
                row["industry"] = int(rng.integers(1, 10))
                row["occup"] = int(rng.integers(1, 10))
                fillers = 9
            else:
                fillers = 3
            for f in range(fillers):
                row[f"f{f + 1}"] = round(float(rng.uniform(0.01, 1)), 6)
            rows.append(row)
            pid += 1
    return pd.DataFrame(rows)


class TestQuasiMatch(SurveyCase):
    """The quasi-match: same people under new ids, found by household
    composition. REPORT-ONLY, so every scenario also checks that the
    verdicts and the append proposal stay what they were."""

    def caveats(self, result) -> str:
        return " ".join(c for a in result["appends"]
                        for c in a.get("caveats") or [])

    def test_a_renumbered_rotation_panel_is_caught(self) -> None:
        """The positive scenario: 60-plus-percent household carryover,
        new hhid and pid names AND values, per-member 0/+1 aging over
        the quarter, and heaped ages (a quarter of adults round to the
        nearest 5, independently per wave). There is no relation-to-
        head column anywhere, and the check must still speak: the
        entropy lives in the ages."""
        rng = np.random.default_rng(11)
        wave1 = _quasi_households(rng, 100)
        carried = [{**home,
                    "ages": [age + (1 if rng.random() < 0.25 else 0)
                             for age in home["ages"]]}
                   for home in wave1[:55]]
        wave2 = carried + _quasi_households(rng, 25)
        reports1 = [_heap5(rng, home["ages"]) for home in wave1]
        reports2 = [_heap5(rng, home["ages"]) for home in wave2]
        self.write("w1.dta", _quasi_frame(rng, wave1, reports1,
                                          "hhid1", "pid1", 1000, 100000))
        self.write("w2.dta", _quasi_frame(rng, wave2, reports2,
                                          "hhid2", "pid2", 500000, 900000))
        result = self.analyze()
        self.assertEqual("CONSIDER", self.verdict(result, "w1.dta"))
        self.assertEqual("CONSIDER", self.verdict(result, "w2.dta"))
        self.assertEqual(1, len(result["appends"]), "report-only: the "
                         "append proposal itself is unchanged")
        text = self.caveats(result)
        self.assertRegex(text, r"\d+ of the \d+ households in w2\.dta "
                               r"with 3\+ members")
        self.assertIn("match exactly one household in w1.dta "
                      "on (age, sexlike)", text)
        self.assertIn("one year older per member in w2.dta", text)
        self.assertIn("hhid1 in w1.dta", text)
        self.assertIn("hhid2 in w2.dta", text)
        self.assertIn("blocked by region", text)
        self.assertIn("may hold the same people under new ids", text)
        self.assertNotIn("urban", text, "a household-constant yes-no "
                         "column stays out of the fingerprint")

    def test_two_different_surveys_from_one_country_stay_quiet(self) -> None:
        """The negative scenario: same schema, same geography codes,
        DIFFERENT people. The check runs (the direct call proves it was
        not blocked by a missing column) and says nothing."""
        rng = np.random.default_rng(23)
        homes_a = _quasi_households(rng, 100)
        homes_b = _quasi_households(rng, 95)
        self.write("lfs.dta", _quasi_frame(
            rng, homes_a, [h["ages"] for h in homes_a],
            "hhid", "pid", 1000, 100000))
        self.write("hies.dta", _quasi_frame(
            rng, homes_b, [h["ages"] for h in homes_b],
            "hhid", "pid", 500000, 900000))
        result = self.analyze()
        self.assertEqual(1, len(result["appends"]))
        self.assertNotIn("caveats", result["appends"][0])
        records = rel.profile_datasets(self.stata)
        self.assertEqual([], rel.quasi_match_notes(
            records[0], records[1], {}, say_not_attempted=True),
            "the check ran to the end and stayed under the bar")

    def test_two_member_households_never_reach_the_bar(self) -> None:
        """The probe: eighty identical 2-member households would match
        at 100%, but chance collisions live exactly there, so they are
        out of the numerator and the denominator both. The sixty
        3-plus-member households differ, so the check stays quiet."""
        rng = np.random.default_rng(31)
        couples = _quasi_households(rng, 80, min_members=2)
        for home in couples:
            del home["ages"][2:]
            del home["sex"][2:]
        big_a = _quasi_households(rng, 60, min_members=3)
        big_b = _quasi_households(rng, 60, min_members=3)
        homes_a, homes_b = couples + big_a, couples + big_b
        self.write("a.dta", _quasi_frame(
            rng, homes_a, [h["ages"] for h in homes_a],
            "hhid", "pid", 1000, 100000))
        self.write("b.dta", _quasi_frame(
            rng, homes_b, [h["ages"] for h in homes_b],
            "hhid", "pid", 500000, 900000))
        result = self.analyze()
        self.assertEqual(1, len(result["appends"]))
        self.assertNotIn("match exactly one household",
                         self.caveats(result))
        records = rel.profile_datasets(self.stata)
        self.assertEqual([], rel.quasi_match_notes(
            records[0], records[1], {}, say_not_attempted=True))

    def test_no_age_column_says_not_attempted_out_loud(self) -> None:
        """When the check cannot run at all it says so, so a missing
        warning is never read as evidence of different people. Age is
        the column that carries the entropy; a missing relation or sex
        column does NOT silence the check (the positive scenario above
        has neither)."""
        rng = np.random.default_rng(41)
        homes_a = _quasi_households(rng, 100)
        homes_b = _quasi_households(rng, 90)
        self.write("a.dta", _quasi_frame(
            rng, homes_a, [h["ages"] for h in homes_a],
            "hhid", "pid1", 1000, 100000, with_age=False))
        self.write("b.dta", _quasi_frame(
            rng, homes_b, [h["ages"] for h in homes_b],
            "hhid", "pid2", 500000, 900000, with_age=False))
        result = self.analyze()
        text = self.caveats(result)
        self.assertIn("no shared id proves these hold different people",
                      text)
        self.assertIn("quasi-match between a.dta and b.dta not attempted: "
                      "no shared age-shaped column", text)
        self.assertIn("not evidence of different people", text)

    def test_a_shared_placeholder_composition_forces_a_refusal(self) -> None:
        """The degenerate guard: ten households per file carry one
        identical composition (a placeholder convention both deliveries
        of one NSO could share). The chance argument cannot see that
        correlation, so the check refuses to warn and says why."""
        rng = np.random.default_rng(53)
        placeholder = {"region": 1, "ages": [30, 30, 10],
                       "sex": [1, 2, 1], "urban": 1}
        homes_a = [dict(placeholder) for _ in range(10)] \
            + _quasi_households(rng, 90, min_members=3)
        homes_b = [dict(placeholder) for _ in range(10)] \
            + _quasi_households(rng, 90, min_members=3)
        self.write("a.dta", _quasi_frame(
            rng, homes_a, [h["ages"] for h in homes_a],
            "hhid", "pid", 1000, 100000))
        self.write("b.dta", _quasi_frame(
            rng, homes_b, [h["ages"] for h in homes_b],
            "hhid", "pid", 500000, 900000))
        result = self.analyze()
        text = self.caveats(result)
        self.assertIn("refused", text)
        self.assertIn("placeholder", text)
        self.assertNotIn("match exactly one household", text)


class TestTheVerifyTwin(SurveyCase):
    """Amendment 3: the emitter writes DatasetAssembly_VERIFY.do beside
    the proposal, from the same code path, with a profile flag. The
    twin measures and never asserts."""

    def quarterly(self) -> None:
        self.write("person_h1.dta", person_frame(0))
        self.write("employ_h1.dta", employ_frame(0))
        self.write("person_h2.dta", person_frame(N))
        self.write("employ_h2.dta", employ_frame(N))

    def both_texts(self, result) -> tuple[str, str]:
        self.out.mkdir(exist_ok=True)
        proposed = rel.write_assembly_do(result, self.out, self.stata)
        verify = rel.write_assembly_do(result, self.out, self.stata,
                                       profile="verify")
        return proposed.read_text(), verify.read_text()

    def test_the_twin_measures_every_merge_and_never_asserts(self) -> None:
        self.quarterly()
        result = self.analyze()
        _, verify = self.both_texts(result)
        self.assertTrue((self.out / rel.VERIFY_DO_NAME).exists())
        self.assertIn("generate(_vrfy1)", verify)
        # The header comment may say the word "asserts"; the code must
        # not carry the command or the merge option in any form.
        self.assertNotIn("assert(", verify)
        self.assertNotRegex(verify, r"(?m)^assert\b")
        self.assertNotIn("nogenerate", verify)
        self.assertNotIn("_mrg", verify)

    def test_the_twin_has_no_cd_and_uses_absolute_paths(self) -> None:
        self.quarterly()
        result = self.analyze()
        _, verify = self.both_texts(result)
        self.assertNotRegex(verify, r"(?m)^cd ")
        base = self.stata.resolve()
        self.assertIn(f'use "{base / "person_h1.dta"}", clear', verify)
        self.assertIn(f'using "{base / "employ_h1.dta"}"', verify)

    def test_a_sentinel_line_follows_every_merge_and_append(self) -> None:
        self.quarterly()
        result = self.analyze()
        _, verify = self.both_texts(result)
        # Two merge sets of two files each make two merges; the append
        # chains set A and set B, which is one append step. Three
        # sentinel lines in total.
        self.assertEqual(3, verify.count('display "VERIFY set='))
        self.assertIn(
            'display "VERIFY set=A step=1 matched=`vrfy_matched\' '
            "master=`vrfy_master' using=`vrfy_using'\"", verify)
        self.assertIn('display "VERIFY set=A+B step=1 ', verify)
        self.assertIn("quietly count if _vrfy1 == 3", verify)
        self.assertIn("local vrfy_using = `vrfy_matched' - `vrfy_master'",
                      verify)

    def test_the_twin_keeps_the_tempfile_save_rule(self) -> None:
        self.quarterly()
        result = self.analyze()
        _, verify = self.both_texts(result)
        # An uncommented save may target only a tempfile macro; the
        # final real save stays a comment.
        self.assertNotRegex(verify, r'(?m)^save "[^`]')
        self.assertIn('* save "assembled_survey.dta", replace', verify)

    def test_the_proposal_is_unchanged_beside_the_twin(self) -> None:
        self.quarterly()
        result = self.analyze()
        proposed, _ = self.both_texts(result)
        self.assertIn("cd ", proposed)
        self.assertIn("assert(match) nogenerate", proposed)
        self.assertNotIn("VERIFY", proposed)
        self.assertNotIn("_vrfy", proposed)

    def test_nothing_to_assemble_writes_no_twin(self) -> None:
        self.write("person.dta", person_frame())
        result = self.analyze()
        self.out.mkdir()
        self.assertIsNone(rel.write_assembly_do(result, self.out,
                                                self.stata,
                                                profile="verify"))
        self.assertFalse((self.out / rel.VERIFY_DO_NAME).exists())

    def test_a_fixed_key_copy_reads_the_raw_file_absolutely(self) -> None:
        """A member whose key needs a rename is read into a tempfile
        first; the twin reads that raw file by absolute path too."""
        self.write("person_h1.dta", person_frame(0))
        self.write("employ_h1.dta", employ_frame(0, pid_name="pid2"))
        result = self.analyze()
        _, verify = self.both_texts(result)
        base = self.stata.resolve()
        self.assertIn(f'use "{base / "employ_h1.dta"}", clear', verify)
        self.assertIn("rename pid2 pid", verify)


class TestSuffixHiddenKeys(SurveyCase):
    """The IND-shaped case where each file suffixes its own key names,
    so no shared name exists and the composite search never starts.
    F8 amendment 1 changed this fixture's meaning: the stems are now
    MEASURED in the same free run, and this pair clears every native
    bar, so the old honest note became a real edge. The failing
    direction lives in TestSuffixStemFreePass."""

    def suffixed_pair(self) -> None:
        # fsu is a grouping key (50 distinct values on 400 rows, eight
        # rows each); hhno is a small integer column. The names carry
        # a per-file suffix, so no lowercase name is shared.
        self.write("person.dta", pd.DataFrame({
            "fsu_p": [1000 + i // 8 for i in range(N)],
            "hhno_p": [1 + i % 8 for i in range(N)],
            "age": RNG.integers(0, 95, N),
            "sex": RNG.choice([1, 2], N),
            "weight": RNG.uniform(50, 900, N).round(6),
        }))
        self.write("household.dta", pd.DataFrame({
            "fsu_h": [1000 + i // 8 for i in range(N)],
            "hhno_h": [1 + i % 8 for i in range(N)],
            "wt": RNG.uniform(100, 2000, N).round(6),
        }))

    def test_per_file_suffixes_now_measure_and_link(self) -> None:
        """Changed by F8 amendment 1. This test used to assert one
        honest note and no link. The free pass now measures the stems
        the note named, and this fixture's values match exactly, so
        the honest outcome is an edge with found_by suffix_stems."""
        self.suffixed_pair()
        result = self.analyze()
        self.assertEqual(1, len(result["links"]), result["issues"])
        link = result["links"][0]
        self.assertEqual("suffix_stems", link["found_by"])
        self.assertEqual("1:1", link["cardinality"])
        self.assertEqual(["fsu_p", "hhno_p"], link["on"])
        self.assertNotIn("per-file suffixes",
                         " ".join(result["issues"]))

    def test_a_measured_pair_leaves_no_searched_note(self) -> None:
        """Changed by F8 amendment 1, with the test above: a pair the
        free pass links carries an edge, not a searched-candidates
        entry."""
        self.suffixed_pair()
        result = self.analyze()
        self.assertEqual([], [e for e in result["searched_candidates"]
                              if e["reason"] == "per_file_suffixes"])
        self.assertEqual(
            [{"from": "fsu_h", "to": "fsu_p"},
             {"from": "hhno_h", "to": "hhno_p"}],
            result["links"][0]["renames"]["household.dta"])

    def test_a_linked_survey_raises_no_suffix_note(self) -> None:
        """The other direction: files whose keys share names and link
        must never carry the suffix note."""
        self.write("person_h1.dta", person_frame(0))
        self.write("employ_h1.dta", employ_frame(0))
        result = self.analyze()
        self.assertNotIn("per-file suffixes",
                         " ".join(result["issues"]))
        self.assertEqual([], [e for e in result["searched_candidates"]
                              if e["reason"] == "per_file_suffixes"])

    def test_one_coincidental_stem_is_not_enough(self) -> None:
        """One matched stem stays silent: a single column is single-key
        territory, and one coincidence is not a naming convention."""
        self.write("person.dta", pd.DataFrame({
            "fsu_p": [1000 + i // 8 for i in range(N)],
            "age": RNG.integers(0, 95, N),
            "sex": RNG.choice([1, 2], N),
            "weight": RNG.uniform(50, 900, N).round(6),
        }))
        self.write("lookup.dta", pd.DataFrame({
            "fsu_h": [1000 + i // 8 for i in range(N)],
            "wt": RNG.uniform(100, 2000, N).round(6),
        }))
        result = self.analyze()
        self.assertNotIn("per-file suffixes",
                         " ".join(result["issues"]))


class TestSearchedCandidatesJson(SurveyCase):
    """Amendment 7, static side: the searched candidates join the JSON
    as structure, not only as an issue sentence."""

    def empty_search_pair(self) -> None:
        # The TestCompositeKeys empty-search shape: shared names, no
        # tuple overlap anywhere.
        self.write("person.dta", pd.DataFrame({
            "hhid": [1000 + i // 4 for i in range(N)],
            "lineno": [1 + i % 4 for i in range(N)],
            "age": RNG.integers(0, 95, N),
            "sex": RNG.choice([1, 2], N),
            "weight": RNG.uniform(50, 900, N).round(6),
        }))
        self.write("detail.dta", pd.DataFrame({
            "hhid": [6000 + i // 4 for i in range(N)],
            "lineno": [1 + i % 4 for i in range(N)],
            "hours": RNG.uniform(0, 60, N).round(2),
            "wage": RNG.uniform(100, 9000, N).round(2),
        }))

    def test_an_empty_search_lands_in_the_json_with_its_names(self) -> None:
        self.empty_search_pair()
        result = self.analyze()
        entries = result["searched_candidates"]
        self.assertEqual(1, len(entries), entries)
        entry = entries[0]
        self.assertEqual("pairs_searched_empty", entry["reason"])
        self.assertEqual({"detail.dta", "person.dta"},
                         {entry["a"], entry["b"]})
        self.assertIn("hhid", entry["candidates"])
        self.assertIn("lineno", entry["candidates"])

    def test_the_written_json_carries_the_structure(self) -> None:
        self.empty_search_pair()
        result = self.analyze()
        rel.write_reports(result, self.out)
        import json  # noqa: PLC0415
        report = json.loads(
            (self.out / "dataset_relationships.json").read_text())
        self.assertIn("searched_candidates", report)
        self.assertEqual("pairs_searched_empty",
                         report["searched_candidates"][0]["reason"])

    def test_an_append_group_pair_is_suppressed_here_too(self) -> None:
        """Two quarters of one survey relate by the append; their
        empty key search is noise, in the issues and in the JSON."""
        self.write("person_h1.dta", person_frame(0))
        self.write("person_h2.dta", person_frame(N))
        result = self.analyze()
        self.assertEqual(1, len(result["appends"]))
        self.assertEqual([], result["searched_candidates"])


class TestSuffixStemFreePass(SurveyCase):
    """F8 amendment 1, the free pass: the suffix-hidden candidates the
    scan names are measured in the ordinary static run, at zero cost.
    A pair that clears every native bar becomes a real edge with
    found_by suffix_stems. A failing pair keeps the honest note. No
    model is involved anywhere on this path."""

    def ind_pair(self, overlap: bool = True) -> None:
        # The IND PLFS shape: a three-column composite key whose names
        # carry a per-file suffix. 200 households, two persons each.
        # (fsu, seg, hhno) identifies a household exactly; no two of
        # the three columns do.
        homes = list(range(200))
        self.write("person.dta", pd.DataFrame({
            "fsu_p": [1000 + h // 4 for h in homes for _ in (0, 1)],
            "seg_p": [1 + (h // 2) % 2 for h in homes for _ in (0, 1)],
            "hhno_p": [1 + h % 2 for h in homes for _ in (0, 1)],
            "age": RNG.integers(0, 95, 400),
            "sex": RNG.choice([1, 2], 400),
            "weight": RNG.uniform(50, 900, 400).round(6),
        }))
        base = 1000 if overlap else 9000
        self.write("household.dta", pd.DataFrame({
            "fsu_h": [base + h // 4 for h in homes],
            "seg_h": [1 + (h // 2) % 2 for h in homes],
            "hhno_h": [1 + h % 2 for h in homes],
            "hhweight": RNG.uniform(100, 2000, 200).round(6),
        }))

    def test_the_ind_shaped_pair_links_end_to_end(self) -> None:
        self.ind_pair()
        result = self.analyze()
        self.assertEqual(1, len(result["links"]), result["issues"])
        link = result["links"][0]
        self.assertEqual("suffix_stems", link["found_by"])
        self.assertEqual(["fsu_p", "hhno_p", "seg_p"], link["on"])
        self.assertEqual(1.0, link["overlap"])
        # person.dta has the finer grain, so the household file is the
        # exactly unique side of the measured cardinality.
        self.assertIn(link["cardinality"], ("m:1", "1:m"))
        self.assertEqual(
            [{"from": "fsu_h", "to": "fsu_p"},
             {"from": "hhno_h", "to": "hhno_p"},
             {"from": "seg_h", "to": "seg_p"}],
            link["renames"]["household.dta"])
        self.assertEqual([], result["searched_candidates"])
        self.assertNotIn("per-file suffixes", " ".join(result["issues"]))
        multi = [g for g in result["merge_sets"] if len(g["members"]) > 1]
        self.assertEqual(1, len(multi))
        self.assertEqual({"household.dta", "person.dta"},
                         set(multi[0]["members"]))

    def test_both_do_files_carry_the_renames_and_the_provenance(self) -> None:
        self.ind_pair()
        result = self.analyze()
        self.out.mkdir()
        proposed = rel.write_assembly_do(
            result, self.out, self.stata).read_text()
        verify = rel.write_assembly_do(
            result, self.out, self.stata, profile="verify").read_text()
        for text in (proposed, verify):
            self.assertIn("rename fsu_h fsu_p", text)
            self.assertIn("rename hhno_h hhno_p", text)
            self.assertIn("rename seg_h seg_p", text)
            self.assertIn("merge m:1 fsu_p hhno_p seg_p using", text)
            self.assertIn("* key hidden by per-file suffixes, "
                          "confirmed by measurement", text)

    def test_the_verify_twin_passes_the_stata_lint(self) -> None:
        self.ind_pair()
        result = self.analyze()
        self.out.mkdir()
        path = rel.write_assembly_do(result, self.out, self.stata,
                                     profile="verify")
        self.assertEqual([], stata_exec.lint(path.read_text()))

    def test_a_failing_pair_keeps_the_honest_note(self) -> None:
        """The liar direction of the free pass: the names align but the
        values do not overlap, so no edge forms and the note says the
        stems were measured."""
        self.ind_pair(overlap=False)
        result = self.analyze()
        self.assertEqual([], result["links"])
        matching = [i for i in result["issues"]
                    if "per-file suffixes may hide the key" in i]
        self.assertEqual(1, len(matching), result["issues"])
        self.assertIn("do not link", matching[0])
        self.assertIn("overlap 0.00", matching[0])
        entries = [e for e in result["searched_candidates"]
                   if e["reason"] == "per_file_suffixes"]
        self.assertEqual(1, len(entries))
        self.assertIn("overlap 0.00", entries[0]["measured"])

    def test_a_native_link_carries_found_by_shapes(self) -> None:
        self.write("person.dta", person_frame())
        self.write("employ.dta", employ_frame())
        result = self.analyze()
        self.assertEqual(1, len(result["links"]))
        self.assertEqual("shapes", result["links"][0]["found_by"])

    def test_a_composite_link_carries_found_by_shapes(self) -> None:
        self.write("person.dta", pd.DataFrame({
            "hhid": [1000 + i // 4 for i in range(N)],
            "lineno": [1 + i % 4 for i in range(N)],
            "age": RNG.integers(0, 95, N),
            "sex": RNG.choice([1, 2], N),
            "weight": RNG.uniform(50, 900, N).round(6),
        }))
        self.write("detail.dta", pd.DataFrame({
            "hhid": [1000 + i // 4 for i in range(N)],
            "lineno": [1 + i % 4 for i in range(N)],
            "hours": RNG.uniform(0, 60, N).round(2),
            "wage": RNG.uniform(100, 9000, N).round(2),
        }))
        result = self.analyze()
        self.assertEqual(1, len(result["links"]))
        self.assertEqual("shapes", result["links"][0]["found_by"])


class TestHypotheses(SurveyCase):
    """F8 amendments 4, 5 and 6: analyze(stata_dir, hypotheses=...)
    validates membership before any read, reads only the named key
    columns, applies every native bar, and never lets a hypothesis
    touch a verdict. No model runs anywhere here: the hypotheses are
    literal dicts, the way the pipeline hands them over."""

    def hyp(self, **over) -> dict:
        base = {"kind": "merge", "left": "person.dta",
                "right": "household.dta", "left_key": ["hhid_p"],
                "right_key": ["hhid_h"], "expected": "1:1",
                "certainty": "unsure", "evidence": "the NSO manual",
                "source": "interpretation"}
        base.update(over)
        return base

    def alias_pair(self) -> None:
        # A single-column key named per file: the group-shaped side
        # bars the native near-name match, only one stem matches so
        # the suffix scan stays silent, and only a hypothesis can
        # propose the pair.
        self.write("person.dta", pd.DataFrame({
            "hhid_p": [1000 + i // 4 for i in range(N)],
            "age": RNG.integers(0, 95, N),
            "sex": RNG.choice([1, 2], N),
            "weight": RNG.uniform(50, 900, N).round(6),
        }))
        self.write("household.dta", pd.DataFrame({
            "hhid_h": [1000 + i for i in range(N // 4)],
            "hhweight": RNG.uniform(100, 2000, N // 4).round(6),
        }))

    def test_a_confirmed_hypothesis_becomes_an_edge_with_renames(self) -> None:
        self.alias_pair()
        result = rel.analyze(self.stata,
                             hypotheses=[self.hyp(expected=None)])
        block = result["hypotheses"]
        self.assertEqual((1, 1, 1, 0),
                         (block["proposed"], block["measured"],
                          block["confirmed"], block["rejected"]))
        self.assertEqual(1, len(result["links"]), block["lines"])
        link = result["links"][0]
        self.assertEqual("interpretation", link["found_by"])
        self.assertEqual(["hhid_p"], link["on"])
        self.assertEqual("m:1", link["cardinality"])
        self.assertEqual([{"from": "hhid_h", "to": "hhid_p"}],
                         link["renames"]["household.dta"])
        multi = [g for g in result["merge_sets"] if len(g["members"]) > 1]
        self.assertEqual(1, len(multi))
        self.assertEqual("A", multi[0]["set"])

    def test_the_measured_cardinality_wins_over_the_expected_word(self) -> None:
        self.alias_pair()
        result = rel.analyze(self.stata, hypotheses=[self.hyp()])
        self.assertEqual("m:1", result["links"][0]["cardinality"])
        lines = " ".join(result["hypotheses"]["lines"])
        self.assertIn("expected 1:1", lines)
        self.assertIn("the measured cardinality is m:1", lines)
        self.assertEqual(1, result["hypotheses"]["confirmed"])

    def test_both_do_files_state_the_interpretation_provenance(self) -> None:
        self.alias_pair()
        result = rel.analyze(self.stata, hypotheses=[self.hyp()])
        self.out.mkdir()
        proposed = rel.write_assembly_do(
            result, self.out, self.stata).read_text()
        verify = rel.write_assembly_do(
            result, self.out, self.stata, profile="verify").read_text()
        for text in (proposed, verify):
            self.assertIn("rename hhid_h hhid_p", text)
            self.assertIn("merge m:1 hhid_p using", text)
            self.assertIn("* key proposed by the interpretation step, "
                          "confirmed by measurement", text)
        self.assertEqual([], stata_exec.lint(verify))

    def test_a_liar_hypothesis_is_rejected_with_no_edge(self) -> None:
        """The values do not overlap. Measurement rejects, no edge
        forms, one honest line names the measured overlap, and the
        verdicts are what shapes alone said."""
        self.write("person.dta", person_frame(0))
        self.write("other.dta", employ_frame(2 * N))
        hyp = self.hyp(right="other.dta", left_key=["pid"],
                       right_key=["pid"], expected=None)
        result = rel.analyze(self.stata, hypotheses=[hyp])
        self.assertEqual([], result["links"])
        block = result["hypotheses"]
        self.assertEqual((1, 1, 0, 1),
                         (block["proposed"], block["measured"],
                          block["confirmed"], block["rejected"]))
        self.assertIn("measured overlap 0.00", block["lines"][0])
        self.assertIn("not used", block["lines"][0])
        self.assertEqual("CONSIDER", self.verdict(result, "person.dta"))
        self.assertEqual("CONSIDER", self.verdict(result, "other.dta"))

    def test_a_missing_column_is_dropped_before_any_read(self) -> None:
        self.alias_pair()
        calls: list = []
        real = rel.read_frame

        def spy(path, columns=None):
            calls.append((Path(path).name,
                          tuple(columns) if columns else None))
            return real(path, columns)

        rel.read_frame = spy
        try:
            rel.analyze(self.stata)
            baseline = len(calls)
            calls.clear()
            result = rel.analyze(
                self.stata, hypotheses=[self.hyp(left_key=["ghost"])])
        finally:
            rel.read_frame = real
        self.assertEqual(baseline, len(calls),
                         "a dropped hypothesis must read nothing")
        block = result["hypotheses"]
        self.assertEqual(0, block["measured"])
        self.assertIn("dropped before any read", block["lines"][0])
        self.assertIn("ghost", block["lines"][0])
        self.assertEqual([], result["links"])

    def test_measurement_reads_only_the_key_columns(self) -> None:
        self.alias_pair()
        calls: list = []
        real = rel.read_frame

        def spy(path, columns=None):
            calls.append((Path(path).name,
                          tuple(columns) if columns else None))
            return real(path, columns)

        rel.read_frame = spy
        try:
            rel.analyze(self.stata, hypotheses=[self.hyp()])
        finally:
            rel.read_frame = real
        restricted = [c for c in calls if c[1] is not None]
        self.assertEqual([("person.dta", ("hhid_p",)),
                          ("household.dta", ("hhid_h",))], restricted)

    def test_membership_violations_each_drop_with_a_reason(self) -> None:
        self.alias_pair()
        self.write("xwalk.dta", pd.DataFrame({
            "nace2": [f"{i:04d}" for i in range(300)],
            "isic4": [f"{i + 7:04d}" for i in range(300)],
        }))
        hyps = [
            self.hyp(right="person.dta"),
            self.hyp(right="ghost.dta"),
            self.hyp(right="xwalk.dta"),
            self.hyp(right_key=["hhid_h", "hhid_h"]),
            self.hyp(left_key=list("abcdef"), right_key=list("uvwxyz")),
        ]
        result = rel.analyze(self.stata, hypotheses=hyps)
        block = result["hypotheses"]
        self.assertEqual(5, block["proposed"])
        self.assertEqual(0, block["measured"])
        self.assertEqual(5, len(block["lines"]))
        for line in block["lines"]:
            self.assertIn("dropped before any read", line)
        self.assertEqual([], result["links"])

    def test_a_duplicate_of_a_shapes_edge_is_dropped(self) -> None:
        self.write("person.dta", person_frame())
        self.write("employ.dta", employ_frame())
        hyp = self.hyp(left="person.dta", right="employ.dta",
                       left_key=["pid"], right_key=["pid"],
                       expected=None)
        result = rel.analyze(self.stata, hypotheses=[hyp])
        block = result["hypotheses"]
        self.assertEqual(0, block["measured"])
        self.assertIn("duplicates an edge", block["lines"][0])
        self.assertEqual(1, len(result["links"]))
        self.assertEqual("shapes", result["links"][0]["found_by"])

    def test_a_shapes_edge_wins_a_conflict(self) -> None:
        """A confirmed hypothesis on a DIFFERENT key of an already
        linked pair, with EQUAL measured overlap, joins nothing: the
        shapes edge stands. Changed by the contested-pair rule (task
        3): the losing key is now recorded contested with result
        confirmed_superseded instead of being dropped with one line,
        because a judge proved a measured-qualifying key must never
        end as a dead end."""
        person = person_frame()
        person["altid"] = np.arange(700000, 700000 + N)
        employ = employ_frame()
        employ["altid"] = np.arange(700000, 700000 + N)
        self.write("person.dta", person)
        self.write("employ.dta", employ)
        hyp = self.hyp(left="person.dta", right="employ.dta",
                       left_key=["altid"], right_key=["altid"],
                       expected=None)
        result = rel.analyze(self.stata, hypotheses=[hyp])
        self.assertEqual(1, len(result["links"]))
        self.assertEqual("shapes", result["links"][0]["found_by"])
        self.assertEqual("pid", result["links"][0]["on"])
        lines = " ".join(result["hypotheses"]["lines"])
        self.assertIn("a person must choose", lines)
        self.assertEqual(1, result["hypotheses"]["confirmed"])
        self.assertEqual(0, result["hypotheses"]["rejected"])
        contested = result["hypotheses"]["contested"]
        self.assertEqual(1, len(contested))
        self.assertEqual("confirmed_superseded", contested[0]["result"])

    def test_the_verdicts_are_byte_identical_with_and_without(self) -> None:
        import json  # noqa: PLC0415

        self.alias_pair()
        without = rel.analyze(self.stata)
        with_h = rel.analyze(self.stata, hypotheses=[self.hyp()])
        self.assertEqual(
            json.dumps(without["datasets"], sort_keys=True, default=str),
            json.dumps(with_h["datasets"], sort_keys=True, default=str))

    def test_an_oversize_file_skips_with_an_honest_line(self) -> None:
        self.alias_pair()
        old = rel.HYPOTHESIS_READ_MAX_BYTES
        rel.HYPOTHESIS_READ_MAX_BYTES = 1
        try:
            result = rel.analyze(self.stata, hypotheses=[self.hyp()])
        finally:
            rel.HYPOTHESIS_READ_MAX_BYTES = old
        block = result["hypotheses"]
        self.assertEqual(0, block["measured"])
        self.assertIn("hypothesis read cap", block["lines"][0])
        self.assertEqual([], result["links"])

    def test_an_append_hypothesis_failing_the_gate_is_rejected(self) -> None:
        self.write("q1.dta", person_frame(0))
        self.write("extract.dta", person_frame(N)[["pid", "age"]])
        hyp = self.hyp(kind="append", left="q1.dta",
                       right="extract.dta", left_key=[], right_key=[],
                       expected=None)
        result = rel.analyze(self.stata, hypotheses=[hyp])
        block = result["hypotheses"]
        self.assertEqual((1, 0, 1),
                         (block["measured"], block["confirmed"],
                          block["rejected"]))
        self.assertIn("jaccard", block["lines"][0])
        self.assertIn("not used", block["lines"][0])
        self.assertEqual([], result["appends"])

    def test_an_append_hypothesis_passing_the_gate_is_confirmed(self) -> None:
        self.write("q1.dta", person_frame(0))
        self.write("q2.dta", person_frame(N))
        hyp = self.hyp(kind="append", left="q1.dta", right="q2.dta",
                       left_key=[], right_key=[], expected=None)
        result = rel.analyze(self.stata, hypotheses=[hyp])
        block = result["hypotheses"]
        self.assertEqual(1, block["confirmed"])
        self.assertIn("the append gate passes", block["lines"][0])
        self.assertEqual(1, len(result["appends"]),
                         "the native append proposal is unchanged")

    def test_the_cli_flag_feeds_the_hypotheses(self) -> None:
        import json  # noqa: PLC0415

        self.alias_pair()
        hyp_file = Path(self._tmp.name) / "hyps.json"
        hyp_file.write_text(json.dumps([self.hyp()]), encoding="utf-8")
        code = rel.main([str(self.root), "--out", str(self.out),
                         "--hypotheses", str(hyp_file)])
        self.assertEqual(0, code)
        report = json.loads(
            (self.out / "dataset_relationships.json").read_text())
        self.assertEqual(1, report["hypotheses"]["confirmed"])
        self.assertEqual("interpretation",
                         report["links"][0]["found_by"])

    def test_an_unreadable_hypotheses_file_fails_honestly(self) -> None:
        self.alias_pair()
        code = rel.main([str(self.root), "--out", str(self.out),
                         "--hypotheses",
                         str(self.stata / "missing.json")])
        self.assertEqual(2, code)


class TestAgentProvenance(SurveyCase):
    """Task 3a: a hypothesis carries its source through to found_by,
    the report line says who proposed it, and the do-file comment
    names the assembly agent. The allowed sources are interpretation
    and agent; anything else falls back to interpretation."""

    def hyp(self, **over) -> dict:
        base = {"kind": "merge", "left": "person.dta",
                "right": "household.dta", "left_key": ["hhid_p"],
                "right_key": ["hhid_h"], "expected": None,
                "certainty": "unsure", "evidence": "a proven merge",
                "source": "agent"}
        base.update(over)
        return base

    def alias_pair(self) -> None:
        self.write("person.dta", pd.DataFrame({
            "hhid_p": [1000 + i // 4 for i in range(N)],
            "age": RNG.integers(0, 95, N),
            "sex": RNG.choice([1, 2], N),
            "weight": RNG.uniform(50, 900, N).round(6),
        }))
        self.write("household.dta", pd.DataFrame({
            "hhid_h": [1000 + i for i in range(N // 4)],
            "hhweight": RNG.uniform(100, 2000, N // 4).round(6),
        }))

    def test_an_agent_m_to_1_key_confirms_and_stamps_agent(self) -> None:
        """A valid m:1 key still confirms, and the edge carries the
        agent provenance end to end: found_by, the report line, and
        both do-file comments."""
        self.alias_pair()
        result = rel.analyze(self.stata, hypotheses=[self.hyp()])
        block = result["hypotheses"]
        self.assertEqual(1, block["confirmed"], block["lines"])
        self.assertEqual(1, len(result["links"]))
        link = result["links"][0]
        self.assertEqual("agent", link["found_by"])
        self.assertEqual("m:1", link["cardinality"])
        self.assertTrue(block["lines"][0].startswith("the agent proposed"),
                        block["lines"])
        self.assertFalse(block["review"],
                         "a clean confirmation needs no review")
        self.out.mkdir()
        proposed = rel.write_assembly_do(
            result, self.out, self.stata).read_text()
        verify = rel.write_assembly_do(
            result, self.out, self.stata, profile="verify").read_text()
        for text in (proposed, verify):
            self.assertIn("* key proposed by the assembly agent, "
                          "confirmed by measurement", text)
        self.assertEqual([], stata_exec.lint(verify))

    def test_an_unknown_source_falls_back_to_interpretation(self) -> None:
        self.alias_pair()
        result = rel.analyze(self.stata,
                             hypotheses=[self.hyp(source="somebody")])
        self.assertEqual("interpretation", result["links"][0]["found_by"])
        self.assertTrue(result["hypotheses"]["lines"][0]
                        .startswith("the interpretation proposed"))


class TestContestedPairs(SurveyCase):
    """Task 3b, the contested-pair rule: a different measured key on
    an already linked pair replaces the edge only when its overlap is
    higher; a lower key is recorded contested with result
    confirmed_superseded; a measured-qualifying key is never counted
    rejected, so it can never be filed as a dead end."""

    def hyp(self, **over) -> dict:
        base = {"kind": "merge", "left": "person.dta",
                "right": "employ.dta", "left_key": ["cid_p"],
                "right_key": ["cid_h"], "expected": None,
                "certainty": "unsure", "evidence": "a proven merge",
                "source": "agent"}
        base.update(over)
        return base

    def contested_pair(self, pid_overlap_full: bool,
                       cid_overlap_full: bool) -> None:
        """person and employ link on pid through shapes. cid_p / cid_h
        is a second qualifying key the shape search cannot see (the
        per-file suffix bars the near-name match). The two flags set
        which key overlaps fully and which only by half."""
        person = person_frame(0)
        employ = employ_frame(0 if pid_overlap_full else N // 2)
        person["cid_p"] = np.arange(700000, 700000 + N)
        start = 700000 if cid_overlap_full else 700000 + N // 2
        employ["cid_h"] = np.arange(start, start + N)
        self.write("person.dta", person)
        self.write("employ.dta", employ)

    def test_a_higher_overlap_key_replaces_the_edge_and_names_the_loser(
            self) -> None:
        self.contested_pair(pid_overlap_full=False, cid_overlap_full=True)
        result = rel.analyze(self.stata, hypotheses=[self.hyp()])
        block = result["hypotheses"]
        self.assertEqual(1, block["confirmed"], block["lines"])
        self.assertEqual(1, len(result["links"]))
        link = result["links"][0]
        self.assertEqual(["cid_p"], link["on"])
        self.assertEqual("agent", link["found_by"])
        self.assertEqual(1.0, link["overlap"])
        lines = " ".join(block["lines"])
        self.assertIn("the losing key is pid", lines)
        self.assertEqual(1, len(block["replaced"]))
        self.assertEqual("pid", block["replaced"][0]["replaced_on"])
        self.assertTrue(block["review"])
        self.assertTrue(any("replaced the standing edge on pid" in i
                            for i in result["issues"]), result["issues"])
        multi = [g for g in result["merge_sets"] if len(g["members"]) > 1]
        self.assertEqual(1, len(multi))
        self.assertEqual(1, len(multi[0]["links"]),
                         "the losing edge leaves the merge set too")
        self.assertEqual(["cid_p"], multi[0]["links"][0]["on"])
        self.out.mkdir()
        text = rel.write_assembly_do(
            result, self.out, self.stata).read_text()
        self.assertIn("merge 1:1 cid_p using", text)
        self.assertNotIn("merge 1:1 pid using", text)

    def test_a_lower_overlap_key_records_contested_never_dead_end(
            self) -> None:
        self.contested_pair(pid_overlap_full=True, cid_overlap_full=False)
        result = rel.analyze(self.stata, hypotheses=[self.hyp()])
        block = result["hypotheses"]
        self.assertEqual(1, block["confirmed"])
        self.assertEqual(0, block["rejected"],
                         "a measured-qualifying key is never rejected")
        self.assertEqual(1, len(result["links"]),
                         "the standing edge stays")
        self.assertEqual("pid", result["links"][0]["on"])
        self.assertEqual("shapes", result["links"][0]["found_by"])
        self.assertEqual(1, len(block["contested"]))
        entry = block["contested"][0]
        self.assertEqual("confirmed_superseded", entry["result"])
        self.assertEqual("pid", entry["existing_on"])
        self.assertEqual(["cid_p"], entry["on"])
        self.assertEqual("agent", entry["source"])
        self.assertTrue(block["review"])
        lines = " ".join(block["lines"])
        self.assertIn("a person must choose", lines)
        self.assertNotIn("not used", lines)
        self.assertTrue(any("a person chooses the key" in i
                            for i in result["issues"]), result["issues"])


class TestRunningIdTripwire(SurveyCase):
    """Task 3c: on append twins, a single all-digits key exact-unique
    on both sides proves nothing (a row counter overlaps across any
    two files of similar size), so the hypothesis is refused and the
    pair goes to a person. The refusal is neither confirmed nor
    rejected, so it can never delete the append and can never be
    filed as a dead end."""

    def hyp(self, **over) -> dict:
        base = {"kind": "merge", "left": "q1.dta", "right": "q2.dta",
                "left_key": ["pid"], "right_key": ["pid"],
                "expected": "1:1", "certainty": "sure",
                "evidence": "the ids match", "source": "agent"}
        base.update(over)
        return base

    def twin_pair(self) -> None:
        one = person_frame(start_id=1)
        two = one.copy()
        two["age"] = one["age"] + 2
        two["weight"] = RNG.uniform(50, 900, N).round(6)
        self.write("q1.dta", one)
        self.write("q2.dta", two)

    def test_a_running_id_on_twin_files_is_refused(self) -> None:
        self.twin_pair()
        result = rel.analyze(self.stata, hypotheses=[self.hyp()])
        block = result["hypotheses"]
        self.assertEqual([], result["links"], block["lines"])
        self.assertEqual(1, block["measured"])
        self.assertEqual(0, block["confirmed"])
        self.assertEqual(0, block["rejected"],
                         "refused is not rejected: no dead end")
        self.assertEqual(1, len(block["refused"]))
        self.assertEqual("running_id_tripwire",
                         block["refused"][0]["reason"])
        self.assertTrue(block["review"])
        lines = " ".join(block["lines"])
        self.assertIn("append twins", lines)
        self.assertIn("running row number", lines)
        self.assertIn("a person must decide", lines)
        self.assertEqual(1, len(result["appends"]),
                         "the append proposal stands untouched")
        self.assertTrue(any("running row number" in i
                            for i in result["issues"]), result["issues"])

    def test_a_unique_digit_key_on_a_non_twin_pair_still_confirms(
            self) -> None:
        """The other direction: the same key shape on files that are
        NOT append twins must confirm as before. The tripwire blocks
        nothing correct."""
        person = person_frame()
        person["cid_p"] = np.arange(700000, 700000 + N)
        detail = pd.DataFrame({
            "cid_h": np.arange(700000, 700000 + N),
            "wt": RNG.uniform(50, 900, N).round(6),
        })
        self.write("person.dta", person)
        self.write("detail.dta", detail)
        hyp = self.hyp(left="person.dta", right="detail.dta",
                       left_key=["cid_p"], right_key=["cid_h"],
                       expected=None)
        result = rel.analyze(self.stata, hypotheses=[hyp])
        block = result["hypotheses"]
        self.assertEqual(1, block["confirmed"], block["lines"])
        self.assertEqual([], block["refused"])
        self.assertFalse(block["review"])
        self.assertEqual(1, len(result["links"]))
        self.assertEqual(["cid_p"], result["links"][0]["on"])
        self.assertEqual("1:1", result["links"][0]["cardinality"])


class TestAppendRemovalReview(SurveyCase):
    """Task 3c, the last clause: a confirmed key that merges the parts
    of one append proposal removes the append entry, and the removal
    carries the review flag and an issues line. It is never silent."""

    def removable_append(self) -> None:
        """Two quarters that form one append proposal, plus a text key
        the shape search cannot see. The text key escapes the running-
        id tripwire (it is not all digits), so the confirmed merge
        collapses the append and the removal machinery runs."""
        one = person_frame(0)
        two = person_frame(N)
        for f in range(1, 5):
            one[f"f{f}"] = RNG.uniform(0, 1, N).round(6)
            two[f"f{f}"] = RNG.uniform(0, 1, N).round(6)
        one["cid_p"] = [f"C{700000 + i}" for i in range(N)]
        two["cid_h"] = [f"C{700000 + i}" for i in range(N)]
        self.write("q1.dta", one)
        self.write("q2.dta", two)

    def test_the_removal_carries_review_and_an_issues_line(self) -> None:
        self.removable_append()
        hyp = {"kind": "merge", "left": "q1.dta", "right": "q2.dta",
               "left_key": ["cid_p"], "right_key": ["cid_h"],
               "expected": None, "certainty": "unsure",
               "evidence": "a proven merge", "source": "agent"}
        result = rel.analyze(self.stata, hypotheses=[hyp])
        block = result["hypotheses"]
        self.assertEqual(1, block["confirmed"], block["lines"])
        self.assertEqual(1, len(result["links"]))
        self.assertEqual(["cid_p"], result["links"][0]["on"])
        self.assertEqual([], result["appends"],
                         "the confirmed key collapses the append")
        lines = " ".join(block["lines"])
        self.assertIn("append entry is removed", lines)
        self.assertTrue(block["review"],
                        "an append removal is a review item")
        self.assertTrue(any("append entry is removed" in i
                            for i in result["issues"]), result["issues"])


class TestSetAside(SurveyCase):
    """analyze(..., excluded=...): the session's set-aside decision.
    A set-aside dataset is still profiled and reported, but it joins
    no pair test, no merge set and no append group, and neither
    do-file names it. This closes the e2e defect where the emission
    scanned every .dta and appended a file the session set aside."""

    REASON = "the session set this delivery aside (an invented reason)"

    def do_texts(self, result) -> tuple[str, str]:
        self.out.mkdir(exist_ok=True)
        proposed = rel.write_assembly_do(result, self.out, self.stata)
        verify = rel.write_assembly_do(result, self.out, self.stata,
                                       profile="verify")
        return (proposed.read_text() if proposed else "",
                verify.read_text() if verify else "")

    def alias_pair(self) -> None:
        # The TestHypotheses shape: only a hypothesis can link the pair.
        self.write("person.dta", pd.DataFrame({
            "hhid_p": [1000 + i // 4 for i in range(N)],
            "age": RNG.integers(0, 95, N),
            "sex": RNG.choice([1, 2], N),
            "weight": RNG.uniform(50, 900, N).round(6),
        }))
        self.write("household.dta", pd.DataFrame({
            "hhid_h": [1000 + i for i in range(N // 4)],
            "hhweight": RNG.uniform(100, 2000, N // 4).round(6),
        }))

    def hyp(self, **over) -> dict:
        base = {"kind": "merge", "left": "person.dta",
                "right": "household.dta", "left_key": ["hhid_p"],
                "right_key": ["hhid_h"], "expected": None,
                "certainty": "unsure", "evidence": "a proven merge",
                "source": "agent"}
        base.update(over)
        return base

    def test_an_excluded_append_twin_stays_out_of_the_do_file(self) -> None:
        """The defect scenario: three quarters, one set aside. The
        kept two still append; the set-aside one is reported with its
        verdict and reason and appears in neither do-file."""
        self.write("q1.dta", person_frame(0))
        self.write("q2.dta", person_frame(N))
        self.write("q3.dta", person_frame(2 * N))
        result = rel.analyze(self.stata, excluded={"q3.dta": self.REASON})
        row = next(d for d in result["datasets"] if d["name"] == "q3.dta")
        self.assertEqual("set_aside", row["verdict"])
        self.assertIn("set it aside", row["why"])
        self.assertIn(self.REASON, row["why"])
        self.assertEqual([{"name": "q3.dta", "reason": self.REASON}],
                         result["set_aside"])
        for group in result["merge_sets"]:
            self.assertNotIn("q3.dta", group["members"])
        self.assertEqual(1, len(result["appends"]))
        self.assertEqual(2 * N, result["appends"][0]["rows"],
                         "the kept twins still append")
        self.assertEqual([], [i for i in result["issues"]
                              if "no dataset of that name" in i])
        proposed, verify = self.do_texts(result)
        self.assertIn("q2.dta", proposed, "the kept twin stays in")
        for text in (proposed, verify):
            self.assertNotIn("q3.dta", text)

    def test_an_excluded_twin_supersedes_nothing(self) -> None:
        """A pair-test proof: without the exclusion this fixture
        supersedes person_v1.dta (TestSupersede). A set-aside twin
        joins no pair test, so the smaller file stays CONSIDER."""
        full = person_frame()
        self.write("person_v2.dta", full)
        self.write("person_v1.dta", full.drop(columns=["weight"]))
        result = rel.analyze(self.stata,
                             excluded={"person_v2.dta": self.REASON})
        self.assertEqual("set_aside", self.verdict(result, "person_v2.dta"))
        self.assertEqual("CONSIDER", self.verdict(result, "person_v1.dta"))

    def test_a_hypothesis_into_an_excluded_file_is_refused(self) -> None:
        calls: list = []
        real = rel.read_frame

        def spy(path, columns=None):
            calls.append((Path(path).name,
                          tuple(columns) if columns else None))
            return real(path, columns)

        self.alias_pair()
        rel.read_frame = spy
        try:
            result = rel.analyze(
                self.stata, hypotheses=[self.hyp()],
                excluded={"household.dta": self.REASON})
        finally:
            rel.read_frame = real
        block = result["hypotheses"]
        self.assertEqual((1, 0, 0, 0),
                         (block["proposed"], block["measured"],
                          block["confirmed"], block["rejected"]))
        self.assertEqual(1, len(block["refused"]))
        self.assertEqual("set_aside", block["refused"][0]["reason"])
        line = block["lines"][0]
        self.assertIn("refused before any read", line)
        self.assertIn("the agent set household.dta aside", line)
        self.assertIn(self.REASON, line)
        self.assertIn("not measured", line)
        self.assertEqual([], result["links"])
        self.assertEqual([], [c for c in calls if c[1] is not None],
                         "a refused hypothesis reads no key columns")

    def test_an_unrelated_exclusion_leaves_a_hypothesis_alone(self) -> None:
        """The other direction: the refusal fires only on the named
        files. An exclusion elsewhere blocks nothing correct."""
        self.alias_pair()
        self.write("notes.dta", pd.DataFrame(
            {"uid": range(N), "w": RNG.uniform(10, 400, N).round(6)}))
        result = rel.analyze(self.stata, hypotheses=[self.hyp()],
                             excluded={"notes.dta": self.REASON})
        block = result["hypotheses"]
        self.assertEqual(1, block["confirmed"], block["lines"])
        self.assertEqual([], block["refused"])
        self.assertEqual(1, len(result["links"]))
        self.assertEqual("set_aside", self.verdict(result, "notes.dta"))

    def test_an_unmatched_name_is_an_issue_not_a_silence(self) -> None:
        """A name that matches no dataset excludes nothing, and the
        report says so, because a silent no-op would recreate the
        defect this parameter fixes."""
        self.write("person.dta", person_frame())
        result = rel.analyze(self.stata, excluded={"ghost.dta": "gone"})
        self.assertNotIn("set_aside", result)
        self.assertEqual("CONSIDER", self.verdict(result, "person.dta"))
        self.assertTrue(any("ghost.dta" in i and "no dataset of that name" in i
                            for i in result["issues"]), result["issues"])

    def test_an_empty_excluded_map_reproduces_the_report(self) -> None:
        """Byte-identity: with excluded absent or empty, the written
        JSON and markdown reports are identical, and no set_aside key
        exists."""
        self.write("person_h1.dta", person_frame(0))
        self.write("employ_h1.dta", employ_frame(0))
        self.write("person_h2.dta", person_frame(N))
        self.write("employ_h2.dta", employ_frame(N))
        without = rel.analyze(self.stata)
        with_empty = rel.analyze(self.stata, excluded={})
        self.assertNotIn("set_aside", without)
        self.assertNotIn("set_aside", with_empty)
        out_a = Path(self._tmp.name) / "out_a"
        out_b = Path(self._tmp.name) / "out_b"
        rel.write_reports(without, out_a)
        rel.write_reports(with_empty, out_b)
        self.assertEqual(
            (out_a / "dataset_relationships.json").read_bytes(),
            (out_b / "dataset_relationships.json").read_bytes())
        self.assertEqual(
            (out_a / "dataset_relationships.md").read_bytes(),
            (out_b / "dataset_relationships.md").read_bytes())
