"""The record of the assembled dataset follows the file.

Added (2026-10-18, dataset record). On the work laptop a tier 1 run stopped
with "A trusted payload input is outside the survey folder: assembled.dta",
while assembled.dta was in its place. The owner, 2026-10-17: "I think we're
too strict, because obviously the assembled that data is there... The record
should just be automatically created from there." He approved the plan with
"Yes":

* The run uses the assembled.dta that code finds in the survey folder. The
  path in plan.json is a record. When the record is missing or differs, the
  yes writes it again and shows one flag line.
* Only two things stop the run: a missing assembled.dta, and a symlink or
  junction in its path.
* The checks compare paths by file identity, so another form of the same
  folder passes. A file outside the survey still fails.
* The guards of one run stay: a file that changes while the run reads it
  stops the run.

The tests simulate the path forms of Windows on macOS. A temporary folder
under /var resolves to /private/var. A mocked resolve() gives the survey
folder in another case, or with the \\\\?\\ prefix. Every name, value and count
is invented. No model call and no network call happen.
"""
from __future__ import annotations

import functools
import json
import os
from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import harmonize  # noqa: E402
import payload_builder as builder  # noqa: E402
import plan_choices  # noqa: E402
import plan_page  # noqa: E402
import proposal_review  # noqa: E402
import run_fixtures as rf  # noqa: E402
import runlog  # noqa: E402
import section_session  # noqa: E402
import test_payload_builder as payload_fixtures  # noqa: E402
import test_resume_change as resume_fixtures  # noqa: E402

REAL_RESOLVE = Path.resolve
# A saved path of another person's laptop (invented).
ELSEWHERE = ("/Users/another-person/OneDrive/TST_2024_LFS/"
             "TST_2024_LFS_V01_M_V01_A_GLD/Work/harmonization-prep/assembly/"
             "assembled.dta")


def strict_form(survey: Path, form):
    """A Path.resolve that gives ``form(survey)`` for the survey folder when
    strict=True, as Windows can give another form of the final path. A path
    below the survey keeps its real form unless ``below`` is set."""
    real_survey = REAL_RESOLVE(survey)
    other = form(real_survey)

    def fake(self, strict=False):
        found = REAL_RESOLVE(self, strict=strict)
        if strict and found == real_survey:
            return other
        return found

    return fake, other


def other_case(path: Path) -> Path:
    return path.with_name(path.name.swapcase())


def extended(path: Path) -> Path:
    return Path("\\\\?\\" + str(path))


class _Planted(unittest.TestCase):
    """The invented survey of test_payload_builder, planted once."""

    def setUp(self):
        self.case = payload_fixtures.PayloadBuilderTests(
            methodName="test_builds_stable_complete_relative_payload")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.case.plant()
        self.survey = self.case.survey.resolve()
        self.plan_json = plan_choices.plan_file(self.survey)

    def write_saved_path(self, text: str) -> None:
        """Write ``text`` as the saved path of assembly-plan.json, as a prep
        run on another laptop or in another form writes it."""
        plan_path = self.case.prep / "assembly-plan.json"
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        plan["saved"] = text
        plan["stata"]["final_run"]["saved"] = text
        plan_path.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")


class PathFormTests(_Planted):
    """Another form of the same folder passes; an outside file fails."""

    def test_the_saved_path_of_another_laptop_does_not_stop_the_run(self):
        # On the base this stopped with "A trusted payload input is outside
        # the survey folder: assembled.dta" (the words of the owner's run).
        self.write_saved_path(ELSEWHERE)
        facts = builder.assembly_facts(self.survey)
        self.assertEqual(4, facts.rows)
        built = self.case.build()
        self.assertTrue(built.shared_path.is_file())

    def test_a_saved_record_in_the_var_form_passes(self):
        # plan.json keeps the /var form of the temporary folder, which
        # resolves to /private/var. On the base this stopped with "The
        # in-process dataset confirmation does not match plan.json."
        entry = json.loads(self.plan_json.read_text(encoding="utf-8"))
        entry["dataset"]["path"] = str(self.case.dataset)
        self.plan_json.write_text(json.dumps(entry), encoding="utf-8")
        self.assertNotEqual(str(self.case.dataset),
                            str(REAL_RESOLVE(self.case.dataset)))
        token = plan_choices.confirmed_dataset_confirmation(self.survey)
        facts = builder.assembly_facts(self.survey, token)
        self.assertEqual(4, facts.rows)
        self.assertEqual(entry["dataset"]["sha256"], token.sha256)

    def test_a_survey_folder_in_another_case_passes(self):
        # The strict resolve gives the survey folder in another case. On the
        # base this stopped with "outside the survey folder".
        fake, other = strict_form(self.survey, other_case)
        if not os.path.exists(other):
            self.skipTest("this file system is case sensitive")
        sha256 = json.loads(self.plan_json.read_text(
            encoding="utf-8"))["dataset"]["sha256"]
        with mock.patch.object(Path, "resolve", fake):
            facts = builder.assembly_facts(self.case.survey)
            confirmation = plan_choices.confirmed_dataset_confirmation(
                self.case.survey)
        self.assertEqual(4, facts.rows)
        self.assertEqual(sha256, confirmation.sha256)

    def test_the_extended_prefix_passes(self):
        # The \\?\ form of the survey folder. On the base this stopped
        # with "outside the survey folder".
        fake, _other = strict_form(self.survey, extended)
        assembly = self.case.dataset.parent
        with mock.patch.object(Path, "resolve", fake):
            found = builder._assert_trusted_input_file(
                self.survey / assembly.relative_to(self.case.survey)
                / "assembled.dta", self.survey,
                direct_parent=self.survey / assembly.relative_to(self.case.survey))
        self.assertEqual(REAL_RESOLVE(self.case.dataset), found)

    def test_the_helpers_compare_by_text_and_by_identity(self):
        real = REAL_RESOLVE(self.survey)
        self.assertTrue(plan_choices.same_place(extended(real), real))
        self.assertTrue(plan_choices.same_place(self.case.survey, real))
        self.assertEqual(Path("Work"), plan_choices.part_below(
            extended(real) / "Work", real))
        self.assertEqual(Path("a") / "b.dta", plan_choices.part_below(
            self.case.survey / "a" / "b.dta", real))
        # The other direction: another folder is not the survey.
        self.assertFalse(plan_choices.same_place(real.parent, real))
        self.assertIsNone(plan_choices.part_below(real.parent / "x.dta", real))

    def test_a_real_outside_file_still_fails(self):
        outside = self.case.root / "outside" / "assembled.dta"
        outside.parent.mkdir()
        outside.write_bytes(self.case.dataset.read_bytes())
        with self.assertRaisesRegex(builder.PayloadBuildError,
                                    "outside the survey folder"):
            builder._assert_trusted_input_file(
                outside, self.survey, direct_parent=outside.parent)
        with self.assertRaisesRegex(plan_choices.DatasetError,
                                    "outside the survey folder"):
            plan_choices.save_dataset(self.survey, outside)


class HardStopTests(_Planted):
    """The two stops that stay, and the guards of one run."""

    def test_a_missing_dataset_stops_with_the_file_and_the_step(self):
        canonical = plan_choices.canonical_dataset(self.survey)
        self.case.dataset.unlink()
        message = plan_choices.MISSING_DATASET.format(path=canonical)
        self.assertIn("harmonization-prep", message)
        with self.assertRaises(plan_choices.DatasetError) as held:
            plan_choices.confirmed_dataset_confirmation(self.survey)
        self.assertEqual(message, str(held.exception))
        with self.assertRaises(builder.PayloadBuildError) as built:
            self.case.build()
        self.assertEqual(message, str(built.exception))

    def test_a_link_that_leads_outside_the_survey_stops(self):
        assembly = self.case.dataset.parent
        outside = self.case.root / "outside-assembly"
        assembly.rename(outside)
        assembly.symlink_to(outside, target_is_directory=True)
        with self.assertRaisesRegex(plan_choices.DatasetError,
                                    "symlink or junction"):
            plan_choices.confirmed_dataset_confirmation(self.survey)
        with self.assertRaisesRegex(builder.PayloadBuildError,
                                    "symlink or junction"):
            self.case.build()
        with self.assertRaisesRegex(plan_choices.DatasetError,
                                    "symlink or junction"):
            plan_choices.save_current_dataset(self.survey)

    def test_a_file_that_changes_while_the_run_reads_it_stops(self):
        token, _change = plan_choices.save_current_dataset(self.survey)
        data = bytearray(self.case.dataset.read_bytes())
        data[-1] ^= 1
        self.case.dataset.write_bytes(bytes(data))
        with self.assertRaisesRegex(builder.PayloadBuildError,
                                    "changed after it was verified"):
            builder.build_and_persist_lstatus_payload(
                self.survey, confirmation=token)
        # A file that keeps changing during the two reads stops the reader.
        with mock.patch.object(
                plan_choices, "_fingerprint_with_signature",
                side_effect=plan_choices.DatasetChangedDuringRead("moving")):
            with self.assertRaisesRegex(plan_choices.DatasetError,
                                        "still changing"):
                plan_choices.confirmed_dataset_confirmation(self.survey)


class RecordTests(_Planted):
    """plan.json follows the file."""

    def entry(self) -> dict:
        return json.loads(self.plan_json.read_text(encoding="utf-8"))["dataset"]

    def test_the_reader_uses_the_file_and_writes_nothing(self):
        old = self.plan_json.read_bytes()
        data = bytearray(self.case.dataset.read_bytes())
        data[-1] ^= 1
        self.case.dataset.write_bytes(bytes(data))
        token = plan_choices.confirmed_dataset_confirmation(self.survey)
        self.assertEqual(len(data), token.bytes)
        self.assertNotEqual(self.entry()["sha256"], token.sha256)
        self.assertEqual(old, self.plan_json.read_bytes())

    def test_a_new_file_rewrites_the_record_with_its_change(self):
        old = self.entry()
        data = bytearray(self.case.dataset.read_bytes())
        data[-1] ^= 1
        self.case.dataset.write_bytes(bytes(data))
        token, change = plan_choices.save_current_dataset(self.survey)
        self.assertEqual("changed", change["why"])
        self.assertEqual({"sha256": old["sha256"], "bytes": old["bytes"]},
                         change["old"])
        self.assertEqual({"sha256": token.sha256, "bytes": token.bytes},
                         change["new"])
        self.assertEqual(token.sha256, self.entry()["sha256"])

    def test_a_missing_entry_is_made(self):
        self.plan_json.write_text(json.dumps({"version": 1, "choices": {}}),
                                  encoding="utf-8")
        token, change = plan_choices.save_current_dataset(self.survey)
        self.assertEqual("missing", change["why"])
        self.assertNotIn("old", change)
        self.assertEqual(token.sha256, self.entry()["sha256"])

    def test_the_same_file_in_another_form_is_no_change(self):
        held = json.loads(self.plan_json.read_text(encoding="utf-8"))
        held["dataset"]["path"] = str(self.case.dataset)
        self.plan_json.write_text(json.dumps(held), encoding="utf-8")
        _token, change = plan_choices.save_current_dataset(self.survey)
        self.assertIsNone(change)
        self.assertEqual(str(REAL_RESOLVE(self.case.dataset)),
                         self.entry()["path"])

    def test_a_record_of_another_place_is_a_change(self):
        held = json.loads(self.plan_json.read_text(encoding="utf-8"))
        held["dataset"]["path"] = ELSEWHERE
        self.plan_json.write_text(json.dumps(held), encoding="utf-8")
        _token, change = plan_choices.save_current_dataset(self.survey)
        self.assertEqual("moved", change["why"])

    def test_the_first_record_is_no_change(self):
        self.plan_json.unlink()
        _token, change = plan_choices.save_current_dataset(self.survey)
        self.assertIsNone(change)
        self.assertTrue(self.plan_json.is_file())


class TemporaryNameTests(_Planted):
    """Added (2026-10-27, check audit): the yes writes plan.json through a
    unique temporary name. A file that a crash left does not stop the yes,
    and a link at the temporary name still stops it."""

    def test_a_leftover_temporary_file_does_not_stop_the_yes(self):
        leftover = self.plan_json.with_name("." + plan_choices.FILE_NAME + ".tmp")
        leftover.write_text("left by a crash\n", encoding="utf-8")
        token, _change = plan_choices.save_current_dataset(self.survey)
        held = json.loads(self.plan_json.read_text(encoding="utf-8"))
        self.assertEqual(token.sha256, held["dataset"]["sha256"])
        # The leftover file stays as it was, and the yes leaves no file of
        # its own.
        self.assertEqual("left by a crash\n", leftover.read_text(encoding="utf-8"))
        temporary = [path.name for path in self.plan_json.parent.iterdir()
                     if path.name.endswith(".tmp")]
        self.assertEqual([leftover.name], temporary)

    def test_two_yeses_use_two_names(self):
        names = []
        real = plan_choices.file_retry.replace

        def keep(source, target):
            names.append(Path(source).name)
            return real(source, target)

        with mock.patch.object(plan_choices.file_retry, "replace", side_effect=keep):
            plan_choices.save_current_dataset(self.survey)
            plan_choices.save_current_dataset(self.survey)
        self.assertEqual(2, len(set(names)), names)
        self.assertTrue(all(name.startswith("." + plan_choices.FILE_NAME + ".")
                            for name in names))

    def test_a_link_at_the_temporary_name_stops_the_yes(self):
        old = self.plan_json.read_bytes()
        target = self.survey / "elsewhere.txt"
        target.write_text("other file\n", encoding="utf-8")
        name = f".{plan_choices.FILE_NAME}.{os.getpid()}.{'0' * 16}.tmp"
        (self.plan_json.parent / name).symlink_to(target)
        with mock.patch.object(plan_choices.secrets, "token_hex",
                               return_value="0" * 16):
            with self.assertRaisesRegex(plan_choices.DatasetError, "is a link"):
                plan_choices.save_current_dataset(self.survey)
        self.assertEqual(old, self.plan_json.read_bytes())
        self.assertEqual("other file\n", target.read_text(encoding="utf-8"))


class ResumeTests(resume_fixtures.ResumeCase):
    """The front door: the flag line, the resume yes on the new data and the
    record in the start log."""

    def old_record(self) -> bytes:
        return plan_choices.plan_file(self.survey).read_bytes()

    def test_a_new_dataset_updates_the_record_and_the_yes_replays_the_cards(self):
        self.through_geo()
        plan_json = plan_choices.plan_file(self.survey)
        old = json.loads(plan_json.read_text(encoding="utf-8"))["dataset"]
        before = plan_json.read_bytes()
        self.prep_again(urban=(2, 2, 1, 1))
        # The record of the earlier run stays, in the /var form of the
        # temporary folder, as the owner's plan.json held an older record.
        held = json.loads(before)
        held["dataset"]["path"] = str(self.case.dataset)
        plan_json.write_text(json.dumps(held), encoding="utf-8")
        script = rf.RunScript()
        code, lines, _held = self.front_door("yes", "yes", "yes", script=script)
        text = "\n".join(lines)
        self.assertEqual(2, code, text)
        self.assertEqual([], script.sessions)
        flag = "flag  " + harmonize.DATASET_CHANGED.format(
            size="4 rows and 9 columns")
        self.assertEqual(1, lines.count(flag), text)
        self.assertNotIn("outside the survey folder", text)
        self.assertNotIn(resume_fixtures.resume_change.ASSEMBLY_UNREADABLE, text)
        self.assertIn("harmonization-prep ran again on 2026-10-14.", text)
        # The resume yes replays the decided cards on the new data.
        self.assertEqual(["urban"], rf.shown_cards(lines))
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the NOTES mockup).
        # The note wraps under its first letter, so the words are read with
        # the line breaks joined.
        self.assertIn(f"NOTES * flag {proposal_review.CARRIED_CHANGED}",
                      " ".join(" ".join(lines).split()))
        self.assertEqual("approve", resume_fixtures.decision_of(self.work, "subnatid1"))
        self.assertEqual("approve", resume_fixtures.decision_of(self.work, "age"))
        # The record follows the new file.
        new = json.loads(plan_json.read_text(encoding="utf-8"))["dataset"]
        size, sha256 = plan_choices.fingerprint(self.case.dataset)
        self.assertEqual((size, sha256), (new["bytes"], new["sha256"]))
        self.assertNotEqual(old["sha256"], new["sha256"])
        # One value-free entry in the start log.
        records = [entry for entry in self.start_log()
                   if entry["kind"] == "dataset_record"]
        self.assertEqual(1, len(records))
        self.assertEqual("changed", records[0]["why"])
        self.assertEqual({"sha256": old["sha256"], "bytes": old["bytes"]},
                         records[0]["old"])
        self.assertEqual({"sha256": sha256, "bytes": size}, records[0]["new"])
        self.assertEqual({"at", "run", "kind", "why", "old", "new"},
                         set(records[0]))
        raw = (self.work / "start_log.jsonl").read_text(encoding="utf-8")
        for value in ("Alice", "Bob", "Cara", "Urban", "Rural", "Alpha"):
            self.assertNotIn(value, raw)

    def test_the_owner_case_goes_on_to_the_cards(self):
        # The run of 2026-10-17: a new prep run whose assembly plan saved the
        # path in another form, a resume yes, then the cards. On the base the
        # resume question said "The assembled dataset of harmonization-prep
        # changed, or it cannot be read now." and the run stopped with "A
        # trusted payload input is outside the survey folder: assembled.dta".
        self.through_geo()
        self.prep_again(urban=(2, 2, 1, 1))
        plan_path = self.case.prep / "assembly-plan.json"
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        plan["saved"] = ELSEWHERE
        plan["stata"]["final_run"]["saved"] = ELSEWHERE
        plan_path.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
        script = rf.RunScript()
        code, lines, _held = self.front_door("yes", "yes", "yes", script=script)
        text = "\n".join(lines)
        self.assertEqual(2, code, text)
        self.assertEqual([], script.sessions)
        self.assertNotIn("outside the survey folder", text)
        self.assertNotIn(resume_fixtures.resume_change.ASSEMBLY_UNREADABLE, text)
        self.assertIn("harmonization-prep ran again on 2026-10-14.", text)
        self.assertEqual(["urban"], rf.shown_cards(lines))

    def test_a_survey_folder_in_another_case_reaches_the_cards(self):
        # The whole front door with a strict resolve that gives the survey
        # folder in another case. On the base the resume question said "The
        # assembled dataset of harmonization-prep changed, or it cannot be
        # read now." and the run stopped with "outside the survey folder".
        self.through_geo()
        self.prep_again(urban=(2, 2, 1, 1))
        fake, other = strict_form(self.survey, other_case)
        if not os.path.exists(other):
            self.skipTest("this file system is case sensitive")
        script = rf.RunScript()
        with mock.patch.object(Path, "resolve", fake):
            code, lines, _held = self.front_door("yes", "yes", "yes",
                                                 script=script)
        text = "\n".join(lines)
        self.assertEqual(2, code, text)
        self.assertEqual([], script.sessions)
        self.assertNotIn("outside the survey", text)
        self.assertNotIn(resume_fixtures.resume_change.ASSEMBLY_UNREADABLE, text)
        self.assertEqual(["urban"], rf.shown_cards(lines))

    def test_a_plan_json_with_no_dataset_entry_gets_one(self):
        self.first_run()
        plan_json = plan_choices.plan_file(self.survey)
        plan_json.write_text(json.dumps({"version": 1, "choices": {}}),
                             encoding="utf-8")
        code, lines, _held = self.front_door("yes", "no")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        flag = "flag  " + harmonize.DATASET_RECORD_MADE.format(
            size="4 rows and 9 columns")
        self.assertEqual(1, lines.count(flag), text)
        entry = json.loads(plan_json.read_text(encoding="utf-8"))["dataset"]
        self.assertEqual(plan_choices.fingerprint(self.case.dataset),
                         (entry["bytes"], entry["sha256"]))

    def test_the_same_record_shows_no_flag(self):
        self.first_run()
        code, lines, _held = self.front_door("yes", "no")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        for words in (harmonize.DATASET_CHANGED, harmonize.DATASET_RECORD_MADE,
                      harmonize.DATASET_MOVED):
            self.assertNotIn(words.split("{")[0], text)
        self.assertEqual([], [entry for entry in self.start_log()
                              if entry["kind"] == "dataset_record"])

    def tier_door(self, *answers):
        """The --tier 1 door, as main() calls run() for it."""
        ask, lines, _held = self.answers(*answers)
        with mock.patch.object(section_session.readiness_chat, "build_runner",
                               side_effect=rf.refuse):
            code = harmonize.run(
                self.survey, gld_schema=plan_page.DEFAULT_SCHEMA, ask=ask,
                say=lines.append, proposal_only=True, section="TIER1",
                whole_run=False, after_confirmation=functools.partial(
                    harmonize.continue_with_section, section="TIER1"))
        return code, lines

    def test_a_missing_file_at_the_front_door_names_the_file_and_the_step(self):
        # On the base, the yes after a saved run with no assembled.dta said
        # "There is no assembled dataset to confirm, so nothing was saved.",
        # and the page said "so part 1 prepares the data first".
        self.first_run()
        self.case.dataset.unlink()
        plan_json = plan_choices.plan_file(self.survey)
        before = plan_json.read_bytes()
        message = plan_choices.MISSING_DATASET.format(path=plan_page.durable(
            str(plan_choices.canonical_dataset(self.survey.resolve()))))
        doors = {"whole run": lambda: self.front_door("yes")[:2],
                 "tier 1": lambda: self.tier_door("yes")}
        for door, run in doors.items():
            with self.subTest(door=door):
                code, lines = run()
                text = "\n".join(lines)
                self.assertEqual(1, code, text)
                self.assertEqual(message, lines[-1], text)
                self.assertIn("assembled.dta", lines[-1])
                self.assertIn("harmonization-prep", lines[-1])
                self.assertIn(plan_page.DATASET_MISSING, lines)
                self.assertNotIn(harmonize.NO_DATASET, text)
                self.assertNotIn("prepares the data first", text)
                self.assertEqual(before, plan_json.read_bytes())
                self.assertEqual([], [entry for entry in self.start_log()
                                      if entry["kind"] == "dataset_record"])

    def test_a_survey_that_prep_never_assembled_keeps_no_dataset(self):
        # The other direction: with no assembly plan, the yes still prints
        # NO_DATASET.
        # CHANGED (2026-10-30, assembled.dta only): the test also removes
        # assembled.dta. The file decides now, so a missing plan beside the
        # file runs (test_yes_saves_the_file_of_a_plan_that_is_not_assembled
        # in test_harmonize_entry.py). Owner, 2026-10-30: "The harmonization should only check assembled.dta".
        (self.case.prep / "assembly-plan.json").unlink()
        self.case.dataset.unlink()
        code, lines, _held = self.front_door("yes")
        text = "\n".join(lines)
        self.assertEqual(1, code, text)
        self.assertEqual(harmonize.NO_DATASET, lines[-1], text)
        self.assertNotIn(plan_choices.MISSING_DATASET.split("{")[0], text)

    def test_the_size_in_bytes_when_the_page_has_no_count(self):
        self.assertEqual("1,234 bytes", harmonize.dataset_size_text(
            {"rows": None, "columns": 9}, 1234))
        self.assertEqual("474,514 rows and 103 columns",
                         harmonize.dataset_size_text(
                             {"rows": 474514, "columns": 103}, 1))


if __name__ == "__main__":
    unittest.main()
