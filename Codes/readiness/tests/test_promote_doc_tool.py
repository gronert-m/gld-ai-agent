#!/usr/bin/env python3
"""Tests for the chat's promote_doc verb and the readiness plumbing.

The contracts under test, both directions:

  * promote_doc copies the settled Doc with the same discovery, the
    same copy discipline, and the same log entries as the pipeline's
    closing offer, behind its own typed yes. The master tree is
    byte-identical before and after.
  * The verb refuses when the doc check's last recorded run is not
    PROCEED, and when no run was ever recorded.
  * A second call after the copy says everything is already there and
    asks nothing.
  * A chat rooted at the master (_M) folder refuses with the plain
    confinement sentence; _inside is not weakened for the verb.
  * The verb is registered in the tool schemas and dispatched by the
    chat, and it never appears in proposed_actions.json.
  * doc_pending_items carries "the settled Doc is not yet copied" from
    the screen's promotion block, and only from it.
  * The doc_promotion summary entry never changes what the
    harmonization-prep gate reads as the last check state.
  * runlog renders both new kinds as sentences.
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "docreview"))

import runlog  # noqa: E402
import run_harmonization_prep  # noqa: E402
import run_readiness  # noqa: E402
import survey_tools as survey_tools_mod  # noqa: E402
from survey_tools import SurveyTools  # noqa: E402

MASTER = "GEO_2024_LFS_V01_M"
GLD = "GEO_2024_LFS_V01_M_V01_A_GLD"
Q_FILED = "GEO_2024_LFS_Q-Household.pdf"
README = "Where is this data from - ReadMe.txt"


def hash_tree(root: Path) -> dict[str, str]:
    import hashlib

    return {p.relative_to(root).as_posix():
            hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


class PromoteDocCase(unittest.TestCase):
    """A survey container holding a settled master and its sibling."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.container = Path(self._tmp.name) / "survey"
        self.master = self.container / MASTER
        self.doc = self.master / "Doc"
        (self.doc / "Questionnaires").mkdir(parents=True)
        (self.doc / "Technical").mkdir()
        (self.doc / "Questionnaires" / Q_FILED).write_bytes(b"%PDF q")
        (self.doc / "Technical" / README).write_text("From the NSO.")
        self.gld = self.container / GLD
        self.gld.mkdir()
        self.meta = Path(self._tmp.name) / "metadata"
        self.meta.mkdir()

    def record_doc_state(self, state: str) -> None:
        log = runlog.RunLog(self.meta, "doc", "GEO_2024_LFS")
        log.record("run", check="Doc check", state=state)

    def tools(self, root: Path | None = None) -> SurveyTools:
        return SurveyTools(root or self.container, metadata_dir=self.meta,
                           doc_dir=self.doc)

    def log_entries(self) -> list[dict]:
        return list(runlog.read_entries(self.meta / "doc_log.jsonl"))

    def never_asked(self, prompt=""):
        raise AssertionError(f"the verb asked a question: {prompt!r}")


class TestTheVerbCopies(PromoteDocCase):
    def test_a_yes_copies_verifies_logs_and_keeps_the_master(self):
        self.record_doc_state("PROCEED")
        before = hash_tree(self.master)
        out = self.tools().promote_doc(confirm=lambda _: "yes")
        self.assertIn(f"copied 2 file(s) into {GLD}/Doc", out)
        self.assertIn("sha256-verified", out)
        self.assertIn("Nothing in the master moved or changed.", out)
        self.assertEqual(hash_tree(self.doc), hash_tree(self.gld / "Doc"))
        self.assertEqual(before, hash_tree(self.master))

        promoted = [e for e in self.log_entries()
                    if e.get("kind") == "doc_promoted"]
        self.assertEqual(2, len(promoted))
        for entry in promoted:
            self.assertEqual("person via chat", entry.get("actor"))
            self.assertTrue(entry["verified"])
        summary = [e for e in self.log_entries()
                   if e.get("kind") == "doc_promotion"]
        self.assertEqual(1, len(summary))
        self.assertEqual(2, summary[0]["copied"])

        receipts = json.loads(
            (self.meta / "chat_changes.json").read_text())["changes"]
        self.assertEqual(2, len([r for r in receipts
                                 if r["action"] == "promote doc"]))

    def test_a_second_call_says_everything_is_already_there(self):
        self.record_doc_state("PROCEED")
        self.tools().promote_doc(confirm=lambda _: "yes")
        out = self.tools().promote_doc(confirm=self.never_asked)
        self.assertIn("everything is already there", out)
        self.assertIn("2 file(s) already in", out)

    def test_a_yes_makes_the_subfolders_a_mirror_of_the_master(self):
        # Added 2026-10-20 (exact mirror). The names and bytes are
        # invented.
        from unittest import mock

        self.record_doc_state("PROCEED")
        for sub in ("Questionnaires", "Technical"):
            (self.gld / "Doc" / sub).mkdir(parents=True)
        (self.gld / "Doc" / "Technical" / "extra.pdf").write_bytes(b"%PDF x")
        (self.gld / "Doc" / "Questionnaires" / Q_FILED).write_bytes(b"%PDF y")
        before = hash_tree(self.master)
        panels: list[list[str]] = []
        with mock.patch.object(survey_tools_mod.ui, "confirm_panel",
                               lambda _action, lines: panels.append(lines)):
            out = self.tools().promote_doc(confirm=lambda _: "yes")
        shown = "\n".join(panels[0])
        self.assertIn("  in the adaptation only, moves to the Archive: "
                      "Technical/extra.pdf", shown)
        self.assertIn("  differs from the master, the old file moves to "
                      f"the Archive: Questionnaires/{Q_FILED}", shown)
        self.assertIn("Nothing is deleted.", shown)
        self.assertIn("moved Technical/extra.pdf to "
                      f"{GLD}/Doc/Technical/Archive/", out)
        mirror = {rel: sha for rel, sha in
                  hash_tree(self.gld / "Doc").items()
                  if "/Archive/" not in rel}
        self.assertEqual(hash_tree(self.doc), mirror)
        self.assertEqual(before, hash_tree(self.master))
        kept = sorted(p.read_bytes() for p in
                      (self.gld / "Doc").rglob("Archive/*/*"))
        self.assertEqual([b"%PDF x", b"%PDF y"], kept)
        receipts = json.loads(
            (self.meta / "chat_changes.json").read_text())["changes"]
        self.assertEqual(2, len([r for r in receipts
                                 if r["action"] == "promote doc archive"]))
        aside = [e for e in self.log_entries()
                 if e.get("kind") == "doc_set_aside"]
        self.assertEqual(2, len(aside))
        self.assertEqual({"person via chat"}, {e["actor"] for e in aside})
        # The second call has nothing to do and asks nothing.
        again = self.tools().promote_doc(confirm=self.never_asked)
        self.assertIn("everything is already there", again)

    def test_a_no_moves_nothing_in_the_adaptation(self):
        self.record_doc_state("PROCEED")
        (self.gld / "Doc" / "Technical").mkdir(parents=True)
        extra = self.gld / "Doc" / "Technical" / "extra.pdf"
        extra.write_bytes(b"%PDF x")
        out = self.tools().promote_doc(confirm=lambda _: "no")
        self.assertIn("did not confirm; nothing was copied", out)
        self.assertEqual(b"%PDF x", extra.read_bytes())
        self.assertEqual([], list(self.gld.rglob("Archive")))

    def test_a_no_declines_and_copies_nothing(self):
        self.record_doc_state("PROCEED")
        out = self.tools().promote_doc(confirm=lambda _: "no")
        self.assertIn("did not confirm; nothing was copied", out)
        self.assertEqual([], [p for p in self.gld.rglob("*")])
        import doc_check
        declines = [e for e in self.log_entries()
                    if e.get("kind") == "consent"
                    and e.get("question") == doc_check.PROMOTION_QUESTION]
        self.assertEqual(1, len(declines))
        self.assertEqual("no", declines[0]["answer"])


class TestTheVerbRefuses(PromoteDocCase):
    # CHANGED (2026-10-27, check audit): the two tests were
    # test_a_non_proceed_state_refuses_before_any_question and
    # test_no_recorded_run_refuses_before_any_question. A doc check that is
    # not PROCEED is a flag in the panel now, and the copy happens after the
    # yes. A no still copies nothing. The owner: "checks flag, never block".
    def panel_and_answer(self, answer: str) -> tuple[str, list[str]]:
        from unittest import mock

        panels: list[list[str]] = []
        with mock.patch.object(survey_tools_mod.ui, "confirm_panel",
                               lambda _action, lines: panels.append(lines)):
            out = self.tools().promote_doc(confirm=lambda _: answer)
        return out, panels[0]

    def test_a_non_proceed_state_is_a_flag_and_a_no_copies_nothing(self):
        self.record_doc_state("REVIEW")
        out, lines = self.panel_and_answer("no")
        self.assertIn("The doc check's last recorded run ended REVIEW, not "
                      "PROCEED. The copy takes the Doc as it is now.", lines)
        self.assertEqual("Are you sure you want to proceed?", lines[-1])
        self.assertIn("nothing was copied", out)
        self.assertEqual([], [p for p in self.gld.rglob("*")])

    def test_a_non_proceed_state_copies_after_the_yes(self):
        self.record_doc_state("REVIEW")
        out, _ = self.panel_and_answer("yes")
        self.assertIn(f"copied 2 file(s) into {GLD}/Doc", out)
        self.assertEqual(hash_tree(self.doc), hash_tree(self.gld / "Doc"))

    def test_no_recorded_run_is_a_flag_too(self):
        out, lines = self.panel_and_answer("no")
        self.assertIn("The doc check has no recorded run, so it never said "
                      "PROCEED. The copy takes the Doc as it is now.", lines)
        self.assertEqual([], [p for p in self.gld.rglob("*")])

    def test_a_proceed_state_has_no_flag(self):
        self.record_doc_state("PROCEED")
        _, lines = self.panel_and_answer("no")
        self.assertFalse(any("not PROCEED" in line for line in lines))
        self.assertNotIn("Are you sure you want to proceed?", lines)

    def panel_and_prompt(self) -> tuple[list[str], list[str]]:
        """The panel lines and the prompts of one promote_doc, answered no."""
        from unittest import mock

        panels: list[list[str]] = []
        prompts: list[str] = []

        def confirm(prompt: str) -> str:
            prompts.append(prompt)
            return "no"

        with mock.patch.object(survey_tools_mod.ui, "confirm_panel",
                               lambda _action, lines: panels.append(lines)):
            self.tools().promote_doc(confirm=confirm)
        return panels[0], prompts

    # Added 2026-10-28 (panel words): the panel says "settled" only when
    # the last doc check ended PROCEED. Before, it said "The doc check is
    # settled." above the flag that the doc check ended REVIEW.
    def test_the_panel_says_settled_only_after_proceed(self):
        # No record first: each later record is the newest run.
        for state in (None, "REVIEW", "BLOCKED"):
            with self.subTest(state=state):
                if state is not None:
                    self.record_doc_state(state)
                lines, prompts = self.panel_and_prompt()
                text = "\n".join(lines)
                self.assertNotIn("settled", text)
                self.assertTrue(lines[0].startswith(f"Copy Doc into {GLD}/Doc?"),
                                lines[0])
                self.assertIn("The copy takes the Doc as it is now.", text)
                self.assertEqual(["  Type yes to copy the Doc: "], prompts)

    def test_a_proceed_state_keeps_the_settled_words(self):
        self.record_doc_state("PROCEED")
        lines, prompts = self.panel_and_prompt()
        self.assertTrue(lines[0].startswith(
            f"The doc check is settled. Copy Doc into {GLD}/Doc?"), lines[0])
        self.assertEqual(["  Type yes to copy the settled Doc: "], prompts)

    def test_the_master_rooted_chat_refuses_with_the_plain_sentence(self):
        # The doc-check agent is rooted at the _M folder, and the
        # _A_GLD sibling sits outside it. The verb refuses; _inside is
        # not weakened for it.
        self.record_doc_state("PROCEED")
        out = self.tools(root=self.master).promote_doc(
            confirm=self.never_asked)
        self.assertIn("this chat is confined to the master folder", out)
        self.assertEqual([], [p for p in self.gld.rglob("*")])

    def test_a_missing_gld_folder_is_one_plain_sentence(self):
        self.record_doc_state("PROCEED")
        shutil.rmtree(self.gld)
        out = self.tools().promote_doc(confirm=self.never_asked)
        self.assertIn("no harmonized folder was found", out)
        self.assertIn(f"{MASTER}_V##_A_GLD", out)


class TestTheChatWiring(PromoteDocCase):
    def test_the_verb_is_in_the_schemas_and_dispatched(self):
        names = [t["name"] for t in survey_tools_mod.tool_schemas()]
        self.assertIn("promote_doc", names)
        import readiness_chat as rc
        self.record_doc_state("PROCEED")
        _, dispatch = rc.build_tools(self.meta, None,
                                     survey_root=self.container,
                                     doc_dir=self.doc)
        # Dispatch reaches the verb, and an answer before the question
        # proves the routing without a keyboard. CHANGED (2026-10-27, check
        # audit): the state gate answered here ("ended REVIEW, not
        # PROCEED"). The state is a flag in the panel now, so the missing
        # harmonized folder gives the answer before any question.
        self.record_doc_state("REVIEW")
        shutil.rmtree(self.gld)
        out = dispatch("promote_doc", {})
        self.assertIn("no harmonized folder was found", out)

    def test_the_verb_is_not_a_proposed_action(self):
        # promote_doc is the step AFTER the doc check is settled, so it
        # must never appear in proposed_actions.json. The plan builder
        # lives in doc_check.action_plan; its kinds are fixed, and this
        # guards the choice explicitly.
        import doc_check
        source = Path(doc_check.__file__).read_text(encoding="utf-8")
        plan_kinds = {"convert", "archive_duplicate", "move_readme",
                      "rename"}
        for kind in plan_kinds:
            self.assertIn(f'"{kind}"', source)
        self.assertNotIn('"kind": "promote', source)


class TestReadinessPlumbing(PromoteDocCase):
    BOARD = [("OK", "doc-review", "state PROCEED", "1s")]

    def pending(self, screen):
        return run_readiness.doc_pending_items(
            True, self.BOARD, screen, {"actions": []}, {})

    def test_the_pending_item_comes_from_the_promotion_block(self):
        screen = {"state": "PROCEED", "reasons": [], "rows": [],
                  "promotion": {"target": GLD, "to_copy": 2,
                                "outcome": "declined"}}
        items = self.pending(screen)
        self.assertIn("the settled Doc is not yet copied to the "
                      "_A_GLD folder", items)

    def test_a_move_or_a_replacement_is_a_pending_item_too(self):
        # Added 2026-10-20 (exact mirror).
        for key in ("to_archive", "to_replace"):
            screen = {"state": "PROCEED", "reasons": [], "rows": [],
                      "promotion": {"target": GLD, "to_copy": 0, key: 1,
                                    "outcome": "declined"}}
            self.assertIn("the settled Doc is not yet copied to the "
                          "_A_GLD folder", self.pending(screen), key)

    def test_no_item_when_the_copy_landed_or_no_block_exists(self):
        done = {"state": "PROCEED", "reasons": [], "rows": [],
                "promotion": {"target": GLD, "to_copy": 0,
                              "outcome": "copied"}}
        self.assertEqual([], self.pending(done))
        absent = {"state": "PROCEED", "reasons": [], "rows": []}
        self.assertEqual([], self.pending(absent))

    def test_the_summary_entry_never_shadows_the_gate_state(self):
        self.record_doc_state("PROCEED")
        self.tools().promote_doc(confirm=lambda _: "yes")
        state = run_harmonization_prep.last_check_state(self.meta, "doc")
        self.assertEqual("PROCEED", state)

    def test_runlog_renders_both_kinds_as_sentences(self):
        line = runlog.sentence({"kind": "doc_promoted",
                                "from": f"{MASTER}/Doc/Technical/{README}",
                                "to": f"{GLD}/Doc/Technical/{README}",
                                "verified": True})
        self.assertEqual(f"Copied {README} to {GLD}/Doc/Technical/"
                         f"{README} (sha256 verified).", line)
        summary = runlog.sentence({"kind": "doc_promotion", "target": GLD,
                                   "copied": 2, "already_there": 1,
                                   "held": 1, "target_only": 1})
        self.assertEqual(f"Promoted the settled Doc into {GLD}: "
                         "2 file(s) copied. 1 already there. 1 held. "
                         "1 in the adaptation only.", summary)
        # Added 2026-10-20 (exact mirror): the moves and an incomplete
        # mirror.
        mirror = runlog.sentence({"kind": "doc_promotion", "target": GLD,
                                  "copied": 1, "archived": 2,
                                  "replaced": 1, "incomplete": 1})
        self.assertEqual(f"Promoted the settled Doc into {GLD}: "
                         "1 file(s) copied. 2 moved to the Archive. "
                         "1 replaced. The mirror is not complete: 1 file(s) "
                         "did not move or copy.", mirror)
        aside = runlog.sentence({
            "kind": "doc_set_aside",
            "from": f"{GLD}/Doc/Technical/extra.pdf",
            "to": f"{GLD}/Doc/Technical/Archive/20261020-101500/extra.pdf",
            "why": "in the adaptation only"})
        self.assertEqual(f"Moved extra.pdf to {GLD}/Doc/Technical/Archive/"
                         "20261020-101500/extra.pdf: in the adaptation "
                         "only.", aside)
        skipped = runlog.sentence({"kind": "doc_promotion", "target": GLD,
                                   "why": "no keyboard"})
        self.assertEqual(f"The settled Doc was not copied into {GLD}: "
                         "no keyboard.", skipped)


if __name__ == "__main__":
    unittest.main()
