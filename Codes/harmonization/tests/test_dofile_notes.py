"""The caveats of the person as do-file notes, and no attribution in the do-file.

Added (2026-10-27, do-file notes). Owner, 2026-10-27: "Hey, don't do that
coded by the reviewer instructions on a card, please. What I'm telling you is
that in the spawn agent, I should be able to say, hey, add this comment on the
do file. Not say or log that it was done by me. I don't like that because I
just want to put all the caveats in that coding. Let's say we have a missing
variable. I want to add it a caveat in the do file as a note."

The tests, each in both directions:

- the do-file has no line "Coded by the reviewer", and a marked proposal with
  no limitation keeps the bytes of the goldens notes-none-*.do;
- the placeholder of a variable set to missing reads "set to missing", and
  the saved reason keeps its old words, so an old decision file exports;
- the talk sets the do-file notes of the variable (set_do_file_notes) on
  each kind of card: a model proposal, a card that code computed, a card set
  to missing or skipped with no proposal of an agent, and an approved card
  that the person reopens. The card shows each note in NOTES, the talk
  confirms it in one line, and the export writes it as "* Note:" lines;
- an unsafe note comes out safe, a note that changes after the export fails
  the replay, and a saved block never changes.

CHANGED (2026-10-27, do-file notes, check round 1):

- the label flag of a talk revision keeps "Applied at your request." on the
  card, and its do-file note drops the words, so the do-file names no
  person;
- a decision (approval, skip, set to missing) keeps the do-file notes that
  the card showed, and the export writes those notes. A note that changes
  after a decision does not reach the block until a new decision, and
  report.md flags the change. The end of input on a reopened card gives
  back the notes of the decision of before.

Every caveat, message, column and value is invented. Scripted runners answer
every session, so no model call and no network call happen.
"""
from __future__ import annotations

import copy
import hashlib
import io
import json
import os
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

import card_conversation  # noqa: E402
import card_log  # noqa: E402
import export_do  # noqa: E402 - it puts Codes/assembly on the path
import assembly  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402
import proposal_transport  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import survey_run  # noqa: E402
import template_adapter as adapter  # noqa: E402
import test_card_agent as agent  # noqa: E402
import test_card_agent_marks as mixed  # noqa: E402
import test_find_variables as find_tests  # noqa: E402
import test_person_marks as marks  # noqa: E402
import test_schema_catalog as catalog_tests  # noqa: E402
import test_template_adapter as adapter_tests  # noqa: E402

NOTES = card_conversation.NOTES_TOOL
CAVEAT = "The survey asks this question of household heads only."
OTHER = "The codes of the region follow the frame of 2019."
# The texts that a note never holds in the do-file.
UNSAFE = ("`", "$", "/*", "*/", "//")
UNSAFE_CAVEAT = "Read `macro' and $global /* not this */ here // and there."
SAFE_CAVEAT = "Read macro' and global not this here and there."
ADDED = "ok    " + card_conversation.NOTE_ADDED.format(note=CAVEAT)


# The line of the saved block that the do-file form leaves out (2026-11-14).
GUARD = "\tconfirm new variable urban\n"

class _Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


def styled_screen() -> plan_page.Screen:
    """A styled screen on a fake terminal, as in test_resume_change.py."""
    with mock.patch.dict(os.environ, {"GLD_PLAIN": "", "GLD_THEME": "",
                                      "GLD_GLYPHS": "unicode"}):
        screen = plan_page.Screen(stream=_Terminal(), ask=lambda _prompt: None)
    assert screen.styled
    return screen


def joined(lines) -> str:
    """The text of screen lines with the folds joined by one space."""
    return " ".join(" ".join(line.split()) for line in lines)


def note_call(*notes):
    return (NOTES, {"notes": list(notes)})


def block_of(text: str, variable: str) -> str:
    found = re.search(rf"\*<_{variable}_>.*?\*</_{variable}_>", text, flags=re.S)
    if found is None:
        raise AssertionError(f"no {variable} block")
    return found.group(0)


def card_after(lines, prompt: str) -> str:
    """The text of the lines from the last talk question to ``prompt``."""
    end = max(index for index, line in enumerate(lines) if line.startswith(prompt))
    start = max(index for index, line in enumerate(lines[:end])
                if line.startswith(card_conversation.TALK_QUESTION))
    return "\n".join(lines[start:end])


# ---------------------------------------------------------------------------
# 1. no reviewer line
# ---------------------------------------------------------------------------


class TheNoReviewerLineTests(unittest.TestCase):
    def cases(self):
        routes = catalog_tests.lstatus_routing()
        routes["limitations"] = []
        routes["status"] = "proposed"
        return {"fixed": (adapter_tests.constant(), {}),
                "copy": (catalog_tests.age_exact(), {"raw_value": "numeric"}),
                "recode": (adapter_tests.recode(), {"raw_value": "numeric"}),
                "routes": (routes, {"q1": "numeric", "q2": "numeric"}),
                "geo-recode": (geo.urban_recode(), {"Urban_Rural": "numeric"})}

    def test_a_mark_with_no_limitation_keeps_the_bytes_of_the_goldens(self):
        # The goldens are the blocks of 83e3270f (test_person_marks.py).
        # CHANGED (2026-10-28, readable code): the goldens of the fixed value,
        # the copy and the recode are blocks of the compiled form, so these
        # three kinds render the compiled form (render_compiled). The plain
        # form of the marked proposal must equal the plain form of the same
        # proposal with no mark. The test asserted the render of before for
        # all five kinds.
        compiled = {"fixed", "copy", "recode"}
        for kind, (proposal, types) in self.cases().items():
            with self.subTest(kind=kind):
                marked = marks.mark(copy.deepcopy(proposal), marks.WHOLE)
                self.assertTrue(adapter.schema_catalog.person_parts(marked))
                golden = (marks.GOLDEN / f"notes-none-{kind}.do").read_bytes()
                write = adapter_tests.render_compiled if kind in compiled \
                    else adapter_tests.render
                rendered = write(marked, column_types=types or None)
                self.assertEqual(golden, rendered.encode("utf-8"))
                self.assertEqual([], adapter._note_lines(marked))
                self.assertEqual(
                    adapter_tests.render(copy.deepcopy(proposal), column_types=types or None),
                    adapter_tests.render(marked, column_types=types or None))

    def test_a_mark_with_a_limitation_keeps_the_note_lines_only(self):
        proposal = marks.mark(marks.educat7(), marks.ROW0)
        proposal["limitations"] = [{"affected_refs": [marks.COLUMN],
                                    "issue": "Code 7 joins two levels.",
                                    "needed_evidence": "A code list."}]
        block = adapter_tests.render(proposal, column_types={marks.COLUMN: "numeric"})
        self.assertEqual("\t* Note: Code 7 joins two levels.", block.splitlines()[1])
        for words in ("reviewer", "Coded by", "card talk", "by you"):
            self.assertNotIn(words, block)
        # The other direction: with no limitation, no note line.
        proposal["limitations"] = []
        block = adapter_tests.render(proposal, column_types={marks.COLUMN: "numeric"})
        self.assertNotIn("* Note:", block)

    def test_the_writer_of_the_reviewer_line_is_gone(self):
        for name in ("REVIEWER_NOTE", "_part_words", "_codes_words", "_note_value"):
            self.assertFalse(hasattr(adapter, name), name)
        self.assertTrue(callable(adapter.note_lines))

    def test_the_note_writer_folds_at_80_columns_and_cuts_no_text(self):
        text = ("The caveat of the person is long, so the writer folds it at the "
                "words and starts each next line with the folded mark of a note.")
        lines = adapter.note_lines([text, "", None, "  "])
        self.assertGreater(len(lines), 1)
        self.assertTrue(lines[0].startswith("* Note: "))
        self.assertTrue(all(line.startswith("*   ") for line in lines[1:]))
        self.assertTrue(all(len(line) <= adapter.NOTE_WIDTH for line in lines))
        joined = " ".join([lines[0][2:], *(line[4:] for line in lines[1:])])
        self.assertEqual("Note: " + text, joined)
        self.assertEqual([], adapter.note_lines(["", None]))

    def test_an_unsafe_note_comes_out_safe(self):
        lines = adapter.note_lines([UNSAFE_CAVEAT + "\x07"])
        joined = " ".join(lines)
        for token in (*UNSAFE, "\x07"):
            self.assertNotIn(token, joined.replace("* Note:", ""))
        self.assertEqual(["* Note: " + SAFE_CAVEAT], lines)
        self.assertEqual(SAFE_CAVEAT, review.clean_note(UNSAFE_CAVEAT))


def note_text(block: str) -> list[str]:
    """The text of each "Note:" comment of a block, with its folds joined."""
    notes: list[str] = []
    for row in block.splitlines():
        line = row.strip()
        if line.startswith(adapter.NOTE_FIRST + adapter.NOTE_WORD):
            notes.append(line[len(adapter.NOTE_FIRST):])
        elif line.startswith(adapter.NOTE_NEXT) and notes:
            notes[-1] += " " + line[len(adapter.NOTE_NEXT):]
    return notes


class TheLabelFlagWordsTests(unittest.TestCase):
    """The words "Applied at your request." of a label flag stay on the card
    and do not go into the do-file (check round 1)."""

    FLAG = ("Codes 1 and 2 of Urban_Rural have no value label and no cited source. "
            "The agent mapped code 1 to 1 Urban and code 2 to 0 Rural.")

    def flagged(self, issue: str) -> dict:
        proposal = geo.urban_recode()
        proposal["limitations"] = [{
            "affected_refs": ["Urban_Rural"], "issue": issue,
            "needed_evidence": proposal_transport.SOURCE_LABEL_OVERRIDE_EVIDENCE}]
        return proposal

    def test_the_flag_of_a_talk_revision_names_no_person_in_the_block(self):
        self.assertTrue(proposal_transport.SOURCE_LABEL_PERSON_NOTE.startswith(
            adapter.PERSON_REQUEST))
        issue = proposal_transport.SOURCE_LABEL_PERSON_NOTE + self.FLAG
        block = adapter_tests.render(self.flagged(issue),
                                     column_types={"Urban_Rural": "numeric"})
        self.assertNotIn("your request", block)
        self.assertNotIn("Applied at", block)
        self.assertEqual(["Note: Source labels could not be verified automatically. "
                          + self.FLAG], note_text(block))
        self.assertTrue(all(len(line) <= adapter.NOTE_WIDTH + 1 for line in block.splitlines()
                            if "Note:" in line or line.strip().startswith("*   ")))

    def test_the_old_words_go_and_other_words_stay(self):
        old = "Applied at your request. Source labels could not be verified automatically: 1, 2"
        self.assertEqual(" Source labels could not be verified automatically: 1, 2",
                         adapter.do_file_issue(old))
        # The other direction: a flag with no such start keeps its words,
        # also with the words in its middle, and a value that is no text
        # passes as it is.
        self.assertEqual(self.FLAG, adapter.do_file_issue(self.FLAG))
        middle = "The agent mapped code 2. Applied at your request. No label."
        self.assertEqual(middle, adapter.do_file_issue(middle))
        self.assertIsNone(adapter.do_file_issue(None))
        block = adapter_tests.render(self.flagged(self.FLAG),
                                     column_types={"Urban_Rural": "numeric"})
        self.assertEqual(["Note: " + self.FLAG], note_text(block))


class TheLabelFlagPathTests(agent.AgentCase):
    """The whole path of a talk revision with no directed part, as in
    test_card_agent_marks.TheMixedTalkTests: the card keeps the words of
    the person, and the block does not (check round 1)."""

    def setUp(self):
        super().setUp()
        # Urban_Rural has observed codes and no dataset value labels.
        self.case.case.plant(
            extra_columns={"Region": [1, 2, 3, 2], "Urban_Rural": [1, 2, 1, 1]},
            extra_labels={"Region": "Region of residence",
                          "Urban_Rural": "Type of settlement"},
            extra_value_labels={"Region": {1: "Alpha", 2: "Beta", 3: "Gamma"}})

    def test_the_card_says_your_request_and_the_block_does_not(self):
        script = agent.AgentScript({mixed.MESSAGE: [(None, [(mixed.SUBMIT, {
            "variable": "urban", "proposal": geo.urban_recode()})])]})
        code, lines, text = self.run_geo(script, "yes", "a", "s", mixed.MESSAGE, "a")
        self.assertEqual(0, code, text)
        revised = self.case.current("urban")
        flag, = mixed.label_flags(json.loads((revised / "proposal.json").read_text()))
        self.assertTrue(flag.startswith(proposal_transport.SOURCE_LABEL_PERSON_NOTE))
        # The card speaks to the person, so it keeps the words.
        after = lines[next(index for index, line in enumerate(lines)
                           if card_conversation.REVISED in line):]
        self.assertIn("limit " + flag, " ".join(" ".join(after).split()))
        # The block of the approved revision names no person.
        block = (revised / review.RENDERED_BLOCK).read_text(encoding="utf-8")
        for words in ("your request", "Applied at", "reviewer", "by you"):
            self.assertNotIn(words, block)
        self.assertEqual(["Note: " + " ".join(flag[len(adapter.PERSON_REQUEST):].split())],
                         note_text(block))
        self.assertEqual("approved", review.outcome(revised))


# ---------------------------------------------------------------------------
# 2. the placeholder names no person
# ---------------------------------------------------------------------------


class ThePlaceholderTests(unittest.TestCase):
    def setUp(self):
        self.template = adapter.Template.from_path()

    def test_a_variable_set_to_missing_reads_set_to_missing(self):
        text = export_do._placeholder(self.template, "male", review.MISSING_REASON)
        # CHANGED (2026-10-28, readable export): the placeholder comment reads
        # "* Set to missing" or "* Not harmonized: <reason>", with no final
        # period. It read "* Export placeholder: <words>." Owner, 2026-10-28:
        # "Avoid ai sounding comments or prose."
        self.assertEqual("\t* Set to missing", text.splitlines()[1])
        self.assertNotIn("reviewer", text)
        self.assertIn("\tgen double male = .", text)

    def test_another_reason_keeps_its_words_and_the_notes_follow_the_line(self):
        plain = export_do._placeholder(self.template, "male", "skipped")
        # CHANGED (2026-10-28, readable export): the placeholder comment reads
        # "* Set to missing" or "* Not harmonized: <reason>", with no final
        # period. It read "* Export placeholder: <words>." Owner, 2026-10-28:
        # "Avoid ai sounding comments or prose."
        self.assertEqual("\t* Not harmonized: skipped", plain.splitlines()[1])
        self.assertEqual(plain, export_do._placeholder(self.template, "male", "skipped", []))
        noted = export_do._placeholder(self.template, "male", "skipped", [CAVEAT, OTHER])
        rows = noted.splitlines()
        self.assertEqual(["*<_male_>", "\t* Not harmonized: skipped",
                          "\t* Note: " + CAVEAT, "\t* Note: " + OTHER], rows[:4])
        self.assertEqual(plain.splitlines()[2:], rows[4:])

    def test_the_saved_reason_keeps_its_old_words(self):
        # Old decision files, the card log and the export summary read it.
        self.assertEqual("set to missing by the reviewer", review.MISSING_REASON)
        self.assertEqual(review.MISSING_REASON, card_log.MISSING_REASON)
        self.assertEqual("set to missing", export_do.MISSING_WORDS)


# ---------------------------------------------------------------------------
# the note store and the card lines
# ---------------------------------------------------------------------------


class TheStoreTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = (Path(self.temporary.name) / "variables" / "male" / "attempts"
                     / "a-1")
        self.root.mkdir(parents=True)

    def test_the_notes_live_in_the_variable_folder(self):
        self.assertEqual(self.root.parents[1] / review.DO_FILE_NOTES,
                         review.notes_path(self.root))
        self.assertIsNone(review.notes_path(Path(self.temporary.name) / "invented-attempt"))
        self.assertEqual([], review.do_file_notes(self.root))
        self.assertIsNone(review.notes_stamp(self.root))
        path = review.save_do_file_notes(self.root, [CAVEAT, UNSAFE_CAVEAT, CAVEAT, " "])
        self.assertEqual({"schema_version": "1.0", "variable": "male",
                          "notes": [CAVEAT, SAFE_CAVEAT]}, json.loads(path.read_text()))
        self.assertEqual([CAVEAT, SAFE_CAVEAT], review.do_file_notes(self.root))
        self.assertIsNotNone(review.notes_stamp(self.root))
        # A new attempt of the same variable reads the same notes.
        other = self.root.parent / "a-2"
        other.mkdir()
        self.assertEqual([CAVEAT, SAFE_CAVEAT], review.do_file_notes(other))
        review.save_do_file_notes(other, [])
        self.assertEqual([], review.do_file_notes(self.root))

    def test_the_card_lines_and_a_file_that_cannot_be_read(self):
        review.save_do_file_notes(self.root, [CAVEAT])
        self.assertEqual([review.DO_FILE_NOTE + CAVEAT], review.do_file_note_lines(self.root))
        screen = plan_page.Screen(say=lambda _line: None, ask=lambda _prompt: None)
        lines = review.notes_lines(screen, review.do_file_note_lines(self.root))
        self.assertEqual(["* do-file note  " + CAVEAT], lines)
        review.notes_path(self.root).write_text("not json", encoding="utf-8")
        with self.assertRaises(review.ProposalReviewError):
            review.do_file_notes(self.root)
        flag, = review.do_file_note_lines(self.root)
        self.assertIsInstance(flag, review.FlagNote)
        self.assertEqual(review.NOTES_UNREADABLE, flag)


class TheCardTests(marks.AttemptCase):
    """The NOTES line on the card of a checked attempt and on the
    local-failure card, in both directions."""

    def failed(self) -> Path:
        proposal = marks.educat7()
        root = self.harmonization / "variables" / "educat7" / "attempts" / "f-1"
        marks.write_json(root / "task.json", {
            "schema_version": "1.0", "variable": "educat7", "attempt_id": "f-1",
            "shared_payload": marks.pointer(self.shared, self.shared.relative_to(
                self.harmonization).as_posix())})
        marks.write_json(root / "proposal.json", proposal)
        marks.write_json(root / "acceptance.json", {
            "schema_version": "1.0", "status": "accepted", "variable": "educat7",
            "proposal": marks.pointer(root / "proposal.json"),
            "validation": {"schema_valid": True},
            "accepted_at_utc": "2026-10-27T12:00:00+00:00"})
        review.persist_failed_attempt(root, stage="execution",
                                      error=RuntimeError("an invented failure"))
        return root

    def test_the_card_shows_the_note_last_and_a_card_with_none_shows_no_line(self):
        root = self.attempt(marks.educat7(), marks.TheOwnersCaseTests.BEFORE)
        self.assertNotIn("do-file note", "\n".join(self.card(root)))
        review.save_do_file_notes(root, [CAVEAT])
        text = "\n".join(self.card(root))
        notes = text[text.index("NOTES"):]
        notes = notes[:notes.index("-----")]
        self.assertTrue(notes.rstrip().endswith("* do-file note  " + CAVEAT), notes)

    def test_the_local_failure_card_shows_the_note_before_the_failure(self):
        root = self.failed()
        lines: list[str] = []
        screen = plan_page.Screen(say=lines.append, ask=lambda _prompt: None)
        review.render_failed_review(screen, root)
        self.assertNotIn("NOTES", "\n".join(lines))
        review.save_do_file_notes(root, [CAVEAT])
        lines.clear()
        review.render_failed_review(screen, root)
        text = "\n".join(lines)
        self.assertIn("NOTES      * do-file note  " + CAVEAT, text)
        self.assertLess(text.index("do-file note"), text.index("local failure"))


# ---------------------------------------------------------------------------
# 3. the talk of the whole run, on each kind of card, and the export
# ---------------------------------------------------------------------------


class NotesRunCase(rf.RunCase):
    """The whole run of run_fixtures. A plain assembly plan makes the export
    run, as in test_card_screen.TheRecordsTests."""

    def setUp(self):
        super().setUp()
        plan_path = self.case.prep / "assembly-plan.json"
        plan = json.loads(plan_path.read_text())
        plan["steps"] = []
        plan["stata"]["final_run"]["plan_fingerprint"] = assembly.plan_fingerprint(plan)
        plan_path.write_text(json.dumps(plan, indent=2) + "\n")

    def run_all(self, *, keys=None, talks=(), review_names=(), talk_with=None):
        """One whole run. ``keys`` maps a card to its key answers in order;
        another card gets its answer of card_answers. ``talks`` are the typed
        messages of the talks; an empty one ends a talk. ``review_names``
        answer the review question at the end. By default the agent sets
        the note CAVEAT at each typed message and calls no tool in a
        resolve turn."""
        defaults = dict(zip(rf.card_names(), rf.card_answers()))
        names = sorted(defaults, key=len, reverse=True)
        queues = {name: list(value) for name, value in (keys or {}).items()}
        typed, reviews = list(talks), list(review_names)
        lines: list[str] = []
        asked = [0]

        def ask(prompt):
            asked[0] += 1
            if asked[0] > 400:
                return None
            if prompt.startswith(card_conversation.TALK_QUESTION):
                answer = typed.pop(0) if typed else ""
            # CHANGED (2026-11-12, chat box first): [s] on an unresolved
            # card opens the chat box first. This helper presses Enter in
            # that empty first box, which starts the resolve turn, so
            # ``talks`` holds the messages after it, as before. Owner,
            # 2026-11-12: "it doesnt let me ask a question... it just
            # auto-prompts for me".
            elif prompt.startswith(card_conversation.RESOLVE_QUESTION):
                answer = ""
            elif prompt.startswith(section_run.REVIEW_QUESTION):
                answer = reviews.pop(0) if reviews else ""
            else:
                name = next((name for name in names if prompt.startswith(name + " > ")),
                            None)
                answer = "" if name is None else (
                    queues[name].pop(0) if queues.get(name) else defaults[name])
            lines.append(prompt + (answer or ""))
            return answer

        script = rf.RunScript()
        script.talk_reply = "I set the note."
        script.talk_with = talk_with or (
            lambda opening, first: [] if "resolve" in opening else [note_call(CAVEAT)])
        code = survey_run.run(self.survey, say=lines.append, ask=ask,
                              runner_factory=script.factory)
        self.assertEqual(0, code, "\n".join(lines))
        return lines, script

    def current(self, variable: str) -> Path:
        pointer = json.loads((self.work / "variables" / variable / "current.json")
                             .read_text())
        return self.work / pointer["attempt_ref"]

    def notes_file(self, variable: str) -> Path:
        return self.work / "variables" / variable / review.DO_FILE_NOTES


class TheMissingCardTests(NotesRunCase):
    def test_c_a_card_set_to_missing_keeps_its_caveat_in_the_placeholder(self):
        # male has no source, so its card is unresolved: [s] starts the
        # resolve turn, then the person types the caveat, ends the talk and
        # presses [m]. The resolve turn also calls the tool, and the tool
        # refuses it: only a message of the person asks for a note.
        lines, script = self.run_all(keys={"male": ["s", "m"]}, talks=[CAVEAT, ""],
                                     talk_with=lambda opening, first: [note_call(CAVEAT)])
        text = "\n".join(lines)
        self.assertIn(ADDED, lines)
        self.assertEqual(1, text.count(ADDED))
        talk, = [item for item in script.sessions
                 if item.get("kind") == "card_conversation_task"]
        refused, accepted = talk["replies"]
        self.assertEqual({"status": "refused",
                          "reason": card_conversation.NOTES_NO_PERSON}, refused)
        self.assertEqual(("set", [CAVEAT]), (accepted["status"], accepted["notes"]))
        # The card shows the note in NOTES before [m].
        card = card_after(lines, "male > m")
        self.assertIn("* do-file note  " + CAVEAT, card)
        self.assertIn(review.UNRESOLVED_FLAG, card)
        self.assertEqual("missing", review.outcome(self.current("male")))
        # The saved decision keeps the old reason, and it still exports.
        decision = json.loads((self.current("male") / review.MISSING_RECORD).read_text())
        self.assertEqual("set to missing by the reviewer", decision["reason"])
        result = export_do.export_survey(self.survey)
        self.assertEqual(review.MISSING_REASON, result.pending["male"])
        block = block_of(result.path.read_text(), "male")
        # CHANGED (2026-10-28, readable export): the placeholder comment reads
        # "* Set to missing" or "* Not harmonized: <reason>", with no final
        # period. It read "* Export placeholder: <words>." Owner, 2026-10-28:
        # "Avoid ai sounding comments or prose."
        # CHANGED (2026-11-14, plain do-file): the placeholder block has no
        # "capture drop" line, because no column has a GLD name after the
        # rename step. The fourth line was "\tcapture drop male".
        self.assertEqual(["*<_male_>", "\t* Set to missing",
                          "\t* Note: " + CAVEAT, "\tgen double male = ."],
                         block.splitlines()[:4])
        for words in ("reviewer", "by you", "person"):
            self.assertNotIn(words, block)
        # No line of the whole do-file names the person or the reviewer.
        # CHANGED (2026-10-27, do-file notes, check round 1): the list also
        # has "your request", the words of the label flag of a talk
        # revision, which named the person.
        candidate = result.path.read_text()
        for words in ("reviewer", "Reviewer", "by you", "card talk", "your request"):
            self.assertNotIn(words, candidate)
        self.assertEqual({"schema_version": "1.0", "variable": "male", "notes": [CAVEAT]},
                         json.loads(self.notes_file("male").read_text()))

    def test_c_a_skipped_card_keeps_its_caveat_and_a_card_with_none_has_no_line(self):
        lines, _script = self.run_all(keys={"marital": ["s", "k"], "male": ["m"]},
                                      talks=[CAVEAT, ""])
        self.assertIn(ADDED, lines)
        result = export_do.export_survey(self.survey)
        text = result.path.read_text()
        # CHANGED (2026-10-28, readable export): the placeholder comment reads
        # "* Set to missing" or "* Not harmonized: <reason>", with no final
        # period. It read "* Export placeholder: <words>." Owner, 2026-10-28:
        # "Avoid ai sounding comments or prose."
        self.assertEqual(["*<_marital_>", "\t* Not harmonized: skipped",
                          "\t* Note: " + CAVEAT], block_of(text, "marital").splitlines()[:3])
        # The other direction: male is set to missing with no talk, so its
        # placeholder has no note, and it has no notes file.
        male = block_of(text, "male")
        self.assertNotIn("* Note:", male)
        self.assertIn("\t* Set to missing", male)
        self.assertFalse(self.notes_file("male").exists())


class TheModelCardTests(NotesRunCase):
    def test_a_a_model_proposal_gets_the_note_and_a_later_change_shows(self):
        lines, _script = self.run_all(keys={"urban": ["s", "a"]}, talks=[CAVEAT, ""])
        self.assertIn(ADDED, lines)
        card = card_after(lines, "urban > a")
        self.assertIn("NOTES      * do-file note  " + CAVEAT, card)
        self.assertIn("Ready for your decision", card)
        attempt = self.current("urban")
        self.assertEqual("approved", review.outcome(attempt))
        result = export_do.export_survey(self.survey)
        block = block_of(result.path.read_text(), "urban")
        self.assertEqual(["*<_urban_>", "\t* Note: " + CAVEAT], block.splitlines()[:2])
        # The saved block of the approval keeps its bytes: no note, and the
        # hash that export.json pins.
        saved = (attempt / review.RENDERED_BLOCK).read_bytes()
        self.assertNotIn(CAVEAT.encode(), saved)
        manifest = json.loads(result.manifest_path.read_text())
        record, = [item for item in manifest["records"] if item["variable"] == "urban"]
        self.assertEqual(hashlib.sha256(saved).hexdigest(), record["block_sha256"])
        # CHANGED (2026-11-14, plain do-file): the do-file form of the block
        # has no "confirm new variable" line. The rest is the saved block.
        self.assertEqual(saved.decode("utf-8").rstrip().replace(GUARD, ""),
                         block.replace("\t* Note: " + CAVEAT + "\n", ""))
        # The replay passes with the same notes. A note that changes after
        # the export is a change of a pinned input.
        self.assertIn("urban", export_do.replay_export(result))
        self.assertIn(str(self.notes_file("urban")), manifest["control_sha256"])
        # The approval keeps the note that the card showed.
        approval = json.loads((attempt / review.APPROVAL_RECORD).read_text())
        self.assertEqual([CAVEAT], approval[review.DECISION_NOTES])
        self.assertEqual((), result.notes_changed)
        self.assertNotIn("notes_changed", manifest)
        self.assertNotIn(export_do.NOTES_CHANGED_HEAD, result.report_path.read_text())
        review.save_do_file_notes(attempt, [CAVEAT, OTHER])
        with self.assertRaisesRegex(export_do.ExportError, "changed after export"):
            export_do.replay_export(result)
        # CHANGED (2026-10-27, do-file notes, check round 1): a new export
        # keeps the note that the approval keeps, and report.md flags the
        # change. The test asserted that the new export writes both notes
        # into the approved block. The checker found that a note change
        # after an approval reached the approved block in silence, and the
        # spec says: "never as a silent edit of an approved block".
        again = export_do.export_survey(self.survey)
        block = block_of(again.path.read_text(), "urban")
        self.assertEqual(["*<_urban_>", "\t* Note: " + CAVEAT], block.splitlines()[:2])
        self.assertNotIn(OTHER, block)
        self.assertEqual(("urban",), again.notes_changed)
        self.assertEqual(["urban"], json.loads(again.manifest_path.read_text())["notes_changed"])
        self.assertIn("- urban: " + export_do.NOTES_CHANGED, again.report_path.read_text())
        self.assertEqual(saved, (attempt / review.RENDERED_BLOCK).read_bytes())

    def test_a_talk_with_no_note_writes_no_file_no_line_and_no_note(self):
        # The other direction: the agent calls no tool.
        lines, _script = self.run_all(keys={"urban": ["s", "a"]}, talks=["Why 1?", ""],
                                      talk_with=lambda opening, first: [])
        text = "\n".join(lines)
        self.assertNotIn("The do-file gets this note", text)
        self.assertNotIn("do-file note", text)
        self.assertFalse(self.notes_file("urban").exists())
        result = export_do.export_survey(self.survey)
        block = block_of(result.path.read_text(), "urban")
        saved = (self.current("urban") / review.RENDERED_BLOCK).read_text(encoding="utf-8")
        # CHANGED (2026-11-14, plain do-file): the do-file form of the block
        # has no "confirm new variable" line. The rest is the saved block.
        self.assertEqual(saved.rstrip().replace(GUARD, ""), block)

    def test_an_unsafe_note_is_safe_on_the_card_in_the_file_and_in_the_do_file(self):
        lines, _script = self.run_all(
            keys={"urban": ["s", "a"]}, talks=["Add the caveat.", ""],
            talk_with=lambda opening, first: [note_call(UNSAFE_CAVEAT)])
        self.assertIn("ok    " + card_conversation.NOTE_ADDED.format(note=SAFE_CAVEAT),
                      lines)
        self.assertIn("* do-file note  " + SAFE_CAVEAT, card_after(lines, "urban > a"))
        self.assertEqual([SAFE_CAVEAT], json.loads(self.notes_file("urban").read_text())["notes"])
        block = block_of(export_do.export_survey(self.survey).path.read_text(), "urban")
        note = block.splitlines()[1]
        self.assertEqual("\t* Note: " + SAFE_CAVEAT, note)
        for token in UNSAFE:
            self.assertNotIn(token, note.replace("* Note:", ""))

    def test_a_second_message_changes_the_note_and_confirms_the_change(self):
        def talk_with(opening, first):
            if opening.get("message_type") == "person_message":
                return [note_call(OTHER)]
            return [note_call(CAVEAT)]

        lines, _script = self.run_all(keys={"urban": ["s", "a"]},
                                      talks=["Add it.", "Use the other caveat.", ""],
                                      talk_with=talk_with)
        self.assertIn(ADDED, lines)
        # A long confirm line wraps under its first letter.
        text = joined(lines)
        self.assertIn("ok " + card_conversation.NOTE_ADDED.format(note=OTHER), text)
        self.assertIn("ok " + card_conversation.NOTE_REMOVED.format(note=CAVEAT), text)
        self.assertEqual([OTHER], json.loads(self.notes_file("urban").read_text())["notes"])


class TheReopenedCardTests(NotesRunCase):
    def test_d_an_approved_card_that_the_person_reopens_gets_the_note(self):
        lines, _script = self.run_all(keys={"urban": ["a", "s", "a"]},
                                      talks=[CAVEAT, ""], review_names=["urban", ""])
        text = "\n".join(lines)
        self.assertIn(ADDED, lines)
        copy_root = self.current("urban")
        self.assertIn("-urban-reopened-", copy_root.name)
        self.assertEqual("approved", review.outcome(copy_root))
        # The first approval keeps its record and its block, with no note.
        first = [path for path in copy_root.parent.iterdir()
                 if path != copy_root and (path / review.APPROVAL_RECORD).is_file()]
        self.assertTrue(first)
        for path in first:
            self.assertNotIn(CAVEAT.encode(), (path / review.RENDERED_BLOCK).read_bytes())
        # The reopened card showed the note before the new decision.
        self.assertIn("* do-file note  " + CAVEAT, card_after(lines, "urban > a"))
        result = export_do.export_survey(self.survey)
        record, = [item for item in result.records if item.variable == "urban"]
        self.assertEqual(copy_root, record.attempt)
        self.assertEqual(["*<_urban_>", "\t* Note: " + CAVEAT],
                         block_of(result.path.read_text(), "urban").splitlines()[:2])
        self.assertIn(section_run.REVIEW_QUESTION + "urban", text)


class TheDecisionPinTests(NotesRunCase):
    """A note of a reopened card reaches the approved block only with a new
    decision (check round 1). The end of input on the card keeps the
    decision of before and its notes."""

    KEPT = section_run.NOTES_KEPT.format(variable="urban")

    def test_the_end_of_input_on_a_reopened_card_keeps_the_notes_of_the_decision(self):
        # urban: [a], then the review at the end opens the card again. The
        # talk sets the note, and the input ends at the card.
        lines, _script = self.run_all(keys={"urban": ["a", "s", None]},
                                      talks=[CAVEAT, ""], review_names=["urban"])
        text = "\n".join(lines)
        self.assertIn(ADDED, lines)
        current = self.current("urban")
        self.assertNotIn("-urban-reopened-", current.name)
        self.assertEqual("approved", review.outcome(current))
        self.assertEqual([], review.decision_notes(current))
        # One dim line says that the notes of the decision stay, after the
        # line of the card.
        self.assertEqual(1, lines.count(self.KEPT))
        self.assertLess(text.index("No review decision was saved."), text.index(self.KEPT))
        # The notes file holds the notes of the decision again.
        self.assertEqual([], json.loads(self.notes_file("urban").read_text())["notes"])
        result = export_do.export_survey(self.survey)
        block = block_of(result.path.read_text(), "urban")
        self.assertNotIn("* Note:", block)
        saved = (current / review.RENDERED_BLOCK).read_text(encoding="utf-8")
        # CHANGED (2026-11-14, plain do-file): the do-file form of the block
        # has no "confirm new variable" line. The rest is the saved block.
        self.assertEqual(saved.rstrip().replace(GUARD, ""), block)
        self.assertEqual((), result.notes_changed)

    def test_a_new_decision_on_the_reopened_card_keeps_the_new_note(self):
        # The other direction: the person approves the reopened card, so the
        # new approval keeps the note, and the block gets it.
        lines, _script = self.run_all(keys={"urban": ["a", "s", "a"]},
                                      talks=[CAVEAT, ""], review_names=["urban", ""])
        self.assertNotIn(self.KEPT, lines)
        current = self.current("urban")
        self.assertIn("-urban-reopened-", current.name)
        self.assertEqual([CAVEAT], review.decision_notes(current))
        first = [path for path in current.parent.iterdir()
                 if path != current and (path / review.APPROVAL_RECORD).is_file()]
        self.assertTrue(first)
        for path in first:
            self.assertEqual([], review.decision_notes(path))
        result = export_do.export_survey(self.survey)
        self.assertEqual(["*<_urban_>", "\t* Note: " + CAVEAT],
                         block_of(result.path.read_text(), "urban").splitlines()[:2])
        self.assertEqual((), result.notes_changed)

    def test_the_end_of_input_with_no_note_change_writes_nothing(self):
        # The other direction of the restore: the reopened card gets no
        # talk, so no notes file and no line.
        lines, _script = self.run_all(keys={"urban": ["a", None]}, review_names=["urban"])
        self.assertNotIn(self.KEPT, lines)
        self.assertIn("No review decision was saved.", lines)
        self.assertFalse(self.notes_file("urban").exists())
        self.assertEqual("approved", review.outcome(self.current("urban")))


class TheDecisionRecordTests(marks.AttemptCase):
    """The do-file notes in the decision records (check round 1)."""

    def checked(self, name: str) -> Path:
        return self.attempt(marks.educat7(), marks.TheOwnersCaseTests.BEFORE, name=name)

    def test_an_approval_keeps_the_notes_and_one_with_none_keeps_its_keys(self):
        first = self.checked("a-1")
        # The checker of the invented case gives review findings, so [a]
        # acknowledges them.
        review.save_approval(first, review_acknowledged=True)
        record = json.loads((first / review.APPROVAL_RECORD).read_text())
        self.assertNotIn(review.DECISION_NOTES, record)
        self.assertEqual([], review.decision_notes(first))
        review.save_do_file_notes(first, [CAVEAT])
        second = self.checked("a-2")
        review.save_approval(second, review_acknowledged=True)
        record = json.loads((second / review.APPROVAL_RECORD).read_text())
        self.assertEqual([CAVEAT], record[review.DECISION_NOTES])
        self.assertEqual("approved", review.outcome(second))
        # A later change of the notes file changes no decision.
        review.save_do_file_notes(second, [CAVEAT, OTHER])
        self.assertEqual([CAVEAT], review.decision_notes(second))
        self.assertEqual([], review.decision_notes(first))
        # An attempt with no decision has no notes of a decision.
        self.assertIsNone(review.decision_notes(self.checked("a-3")))

    def test_a_skip_and_a_missing_decision_keep_the_notes(self):
        root = self.checked("a-1")
        review.save_do_file_notes(root, [CAVEAT])
        review.save_skip(root)
        skip = json.loads((root / review.SKIP_RECORD).read_text())
        self.assertEqual([CAVEAT], skip[review.DECISION_NOTES])
        self.assertEqual([CAVEAT], review.decision_notes(root))
        review.save_do_file_notes(root, [OTHER])
        review.save_missing(root)
        missing = json.loads((root / review.MISSING_RECORD).read_text())
        self.assertEqual([OTHER], missing[review.DECISION_NOTES])
        self.assertEqual("set to missing by the reviewer", missing["reason"])
        # The decision to set to missing is final, so its notes count.
        self.assertEqual([OTHER], review.decision_notes(root))

    def test_a_failed_attempt_keeps_the_notes_with_its_exact_keys(self):
        root = TheCardTests.failed(self)
        review.save_do_file_notes(root, [CAVEAT])
        review.save_skip(root)
        record = json.loads((root / review.SKIP_RECORD).read_text())
        self.assertEqual({"schema_version", "decision", "decided_at_utc", "variable",
                          "proposal", "failure", "failure_stage", review.DECISION_NOTES},
                         set(record))
        self.assertEqual([CAVEAT], review.decision_notes(root))

    def test_a_notes_file_with_a_note_twice_gives_a_decision_that_reads(self):
        root = self.checked("a-1")
        review.notes_path(root).write_text(json.dumps({
            "schema_version": "1.0", "variable": "educat7",
            "notes": [CAVEAT, CAVEAT, OTHER]}), encoding="utf-8")
        review.save_skip(root)
        self.assertEqual([CAVEAT, OTHER], review.decision_notes(root))
        self.assertEqual("skipped", review.outcome(root))

    def test_a_notes_file_that_cannot_be_read_does_not_stop_the_decision(self):
        root = self.checked("a-1")
        review.notes_path(root).write_text("not json", encoding="utf-8")
        review.save_skip(root)
        self.assertNotIn(review.DECISION_NOTES,
                         json.loads((root / review.SKIP_RECORD).read_text()))
        self.assertEqual([], review.decision_notes(root))

    def test_a_record_with_invalid_notes_is_refused_and_an_old_record_reads(self):
        root = self.checked("a-1")
        review.save_do_file_notes(root, [CAVEAT])
        review.save_skip(root)
        path = root / review.SKIP_RECORD
        record = json.loads(path.read_text())
        for bad in ("one text", [], [UNSAFE_CAVEAT], [CAVEAT, CAVEAT], [3]):
            with self.subTest(bad=bad):
                path.write_text(json.dumps({**record, review.DECISION_NOTES: bad}))
                with self.assertRaisesRegex(review.ProposalReviewError,
                                            "invalid do-file notes"):
                    review.decision_notes(root)
        # The other direction: a record of before 2026-10-27 has no notes key
        # and reads with no note.
        path.write_text(json.dumps({key: value for key, value in record.items()
                                    if key != review.DECISION_NOTES}))
        self.assertEqual([], review.decision_notes(root))
        self.assertEqual("skipped", review.outcome(root))


class TheCodeCardTests(find_tests.FindCase):
    def setUp(self):
        super().setUp()
        plan_path = self.case.prep / "assembly-plan.json"
        plan = json.loads(plan_path.read_text())
        plan["steps"] = []
        plan["stata"]["final_run"]["plan_fingerprint"] = assembly.plan_fingerprint(plan)
        plan_path.write_text(json.dumps(plan, indent=2) + "\n")

    def test_b_a_card_that_code_computed_gets_the_note(self):
        # The key is clear, so code builds hhid, and [a] approves the keys
        # card. Code counts hsize from the approved hhid. The talk on the
        # hsize card sets the note, and the block of code gets it.
        caveat = "hsize counts the members that the roster lists."
        self.clear_keys()
        code, lines, _script, _tools = self.run_agent("SUR", answers={"hhid": ["a"]})
        self.assertEqual(0, code, "\n".join(lines))
        script = rf.RunScript()
        script.talk_with = lambda opening, first: [note_call(caveat)]
        script.talk_reply = "I set the note."
        code, lines, script, tools = self.run_agent(
            "DEM", script=script,
            answers={"hsize >": ["s", "a"],
                     card_conversation.TALK_QUESTION: ["Add a caveat.", ""]})
        self.assertEqual(0, code, "\n".join(lines))
        self.assertIn("ok    " + card_conversation.NOTE_ADDED.format(note=caveat), lines)
        self.assertIn("* do-file note  " + caveat, card_after(lines, "hsize > a"))
        attempt = self.work / json.loads((self.work / "variables" / "hsize" /
                                          "current.json").read_text())["attempt_ref"]
        self.assertEqual("code_built", json.loads((attempt / "task.json").read_text())["origin"])
        # Only the talk offers the tool; the fill and the find do not.
        offered = [[tool["name"] for tool in group] for group in tools]
        self.assertEqual([True], [NOTES in names for names in offered
                                  if section_session.proposal_transport.TOOL_NAME in names
                                  and "run_calculation" in names])
        self.assertTrue(all(NOTES not in names for names in offered
                            if "run_calculation" not in names))
        result = export_do.export_survey(self.survey)
        block = block_of(result.path.read_text(), "hsize")
        self.assertEqual(["*<_hsize_>", "\t* Note: " + caveat], block.splitlines()[:2])
        self.assertIn("hsize", result.included)
        self.assertNotIn(caveat.encode(), (attempt / review.RENDERED_BLOCK).read_bytes())


# ---------------------------------------------------------------------------
# the talk: no respondent value, the cut, the tool and the prompt
# ---------------------------------------------------------------------------


class TheValueTests(agent.AgentCase):
    def test_a_planted_value_reaches_no_note_file_and_no_line(self):
        # The column respondent_name holds the invented texts "Alice" and
        # "Bob" of single persons. The agent reads the column and sets a
        # note. Code copies no value into the note, the card or a file.
        script = agent.AgentScript({CAVEAT: [(None, [
            ("read_column_profiles", {"columns": ["respondent_name"]}),
            note_call(CAVEAT)])]}, interim=False)
        code, lines, text = self.run_geo(script, "yes", "s", CAVEAT, "", "a", "a")
        self.assertEqual(0, code, text)
        self.assertIn(ADDED, lines)
        notes = self.work / "variables" / "subnatid1" / review.DO_FILE_NOTES
        self.assertEqual([CAVEAT], json.loads(notes.read_text())["notes"])
        for value in ("Alice", "Bob"):
            self.assertNotIn(value, text)
            for path in self.work.rglob("*"):
                if path.is_file():
                    self.assertNotIn(value.encode(), path.read_bytes(), str(path))


class TheSessionTests(unittest.TestCase):
    def bare(self, notes):
        talk = object.__new__(card_conversation.CardConversation)
        talk._readme = None
        talk._earlier_provider = None
        talk.do_file_notes = notes
        return talk

    def test_the_tool_comes_only_with_a_variable_folder(self):
        self.assertEqual([], self.bare(None)._person_tools())
        tool, = self.bare([])._person_tools()
        self.assertEqual(card_conversation.NOTES_SCHEMA, tool)
        description = tool["description"]
        for words in ("Name no person", '"by the reviewer"', "no respondent value",
                      "close to the words of the person"):
            self.assertIn(words, description)
        self.assertEqual(["notes"], tool["input_schema"]["required"])
        self.assertEqual("Setting the do-file notes",
                         self.bare([]).status_words(NOTES, {"notes": [CAVEAT]}))

    def test_a_cut_gives_back_the_notes_of_before(self):
        talk = self.bare([CAVEAT])
        talk.slots = {}
        talk._evidence_reads = set()
        talk.crosstab = None
        talk.person_messages = [{"number": 1, "at": "2026-10-27"}]
        talk.message, talk.message_number, talk._typed = "one", 1, True
        saved = talk._saved_state()
        talk.do_file_notes = [CAVEAT, OTHER]
        talk._restore(saved)
        self.assertEqual([CAVEAT], talk.do_file_notes)

    def test_the_save_confirms_each_change_and_a_failed_save_keeps_the_notes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "variables" / "urban" / "attempts" / "a-1"
            root.mkdir(parents=True)
            lines: list[str] = []
            screen = plan_page.Screen(say=lines.append, ask=lambda _prompt: None)
            talk = self.bare([CAVEAT])
            self.assertEqual([CAVEAT], card_conversation._save_notes(screen, root, talk, []))
            self.assertEqual([ADDED], lines)
            # The same notes: no save and no line.
            self.assertEqual([CAVEAT], card_conversation._save_notes(
                screen, root, talk, [CAVEAT]))
            self.assertEqual([ADDED], lines)
            # A card with no variable folder saves nothing.
            self.assertIsNone(card_conversation._save_notes(screen, root, self.bare(None), None))
            # A failed save prints one line and keeps the saved notes.
            review.notes_path(root).unlink()
            review.notes_path(root).mkdir()
            self.assertEqual([], card_conversation._save_notes(screen, root, talk, []))
            self.assertEqual("FAIL  " + card_conversation.NOTES_FAILED.format(
                reason="ProposalReviewError"), lines[-1])

    def test_the_confirm_line_wraps_under_its_first_letter(self):
        long = ("The do-file gets this note: " + "The caveat of this variable is "
                "long enough to wrap at the words of the card width, and no word is cut.")
        lines: list[str] = []
        plain = plan_page.Screen(say=lines.append, ask=lambda _prompt: None)
        card_conversation._mark_lines(plain, "done", long)
        self.assertGreater(len(lines), 1)
        self.assertTrue(lines[0].startswith("ok    The do-file"))
        self.assertTrue(all(line.startswith("      ") and line[6] != " "
                            for line in lines[1:]))
        self.assertEqual(long, " ".join([lines[0][6:], *(line[6:] for line in lines[1:])]))
        self.assertTrue(all(len(line) <= review.LINE_LIMIT for line in lines))
        styled = styled_screen()
        card_conversation._mark_lines(styled, "done", long)
        out = styled.stream.getvalue().splitlines()
        green = styled.c("g", "x").split("x")[0]
        bare = [re.sub(r"\x1b\[[0-9;]*m", "", line) for line in out]
        self.assertTrue(bare[0].startswith("  " + styled.marks["done"] + " The do-file"))
        lead = 2 + len(styled.marks["done"]) + 1
        self.assertTrue(all(line[:lead] == " " * lead and line[lead] != " "
                            for line in bare[1:]))
        self.assertTrue(all(green in line for line in out))
        self.assertNotIn("...", styled.stream.getvalue())

    def test_the_talk_reads_the_notes_of_the_variable_folder(self):
        case = TheStoreTests(methodName="test_the_notes_live_in_the_variable_folder")
        case.setUp()
        self.addCleanup(case.doCleanups)
        review.save_do_file_notes(case.root, [CAVEAT])
        self.assertEqual([CAVEAT], card_conversation._card_notes(case.root))
        self.assertIsNone(card_conversation._card_notes(case.root.parent / "missing" / "x"))


class ThePromptTests(unittest.TestCase):
    def test_the_rule_comes_with_the_tool_only(self):
        text = card_conversation.TALK_PROMPT.read_text(encoding="utf-8")
        self.assertIn(agent.RULES, text)
        with_tool = section_session.prompt_for_tools(text, [card_conversation.NOTES_SCHEMA])
        rule = ("When the person asks to add a comment, a caveat or a note to the "
                "do-file,")
        self.assertIn(rule, with_tool)
        joined = " ".join(with_tool.split())
        self.assertIn("Name no person, and never write \"by the reviewer\".", joined)
        self.assertIn("with the person's meaning, close to the person's words", joined)
        self.assertIn(agent.RULES, with_tool)
        without = section_session.prompt_for_tools(text, [])
        self.assertNotIn(rule, without)
        self.assertNotIn(NOTES, without)
        self.assertIn(agent.RULES, without)

    def test_the_fill_rule_of_one_limitation_for_each_judgment_call_stays(self):
        text = card_conversation.TALK_PROMPT.read_text(encoding="utf-8")
        self.assertIn("Write each judgment call of your own as one limitation", text)
        fill = (card_conversation.HERE / "prompts" / "section-fill.md").read_text(
            encoding="utf-8")
        self.assertIn("Write each judgment call as one limitation.", fill)

    def test_the_new_texts_hold_no_internal_label_and_no_cut(self):
        for text in (card_conversation.NOTE_ADDED, card_conversation.NOTE_REMOVED,
                     card_conversation.NOTES_FAILED, card_conversation.NOTES_NO_PERSON,
                     card_conversation.NOTES_NOT_A_LIST, review.NOTES_UNREADABLE,
                     review.DO_FILE_NOTE, export_do.MISSING_WORDS,
                     card_conversation.NOTES_SCHEMA["description"],
                     # CHANGED (2026-10-27, do-file notes, check round 1):
                     # and the texts of the decision pin.
                     section_run.NOTES_KEPT, export_do.NOTES_CHANGED,
                     export_do.NOTES_CHANGED_HEAD):
            with self.subTest(text=text):
                self.assertNotIn("\u2014", text)
                self.assertNotRegex(text, r"\b(RG|PC|SC|RX|TL)-\d")
                self.assertNotIn("...", text)
                self.assertNotIn("reviewer\"", text.replace('"by the reviewer"', ""))


if __name__ == "__main__":
    unittest.main()
