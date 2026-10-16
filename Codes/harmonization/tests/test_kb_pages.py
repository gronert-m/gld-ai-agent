"""Tests for kb_pages: the edits and the checks of a knowledge-base change.

Added (2026-10-09, kb-k1k2). The spec is kb-refine-SPEC.md, sections 4, 5
and 12 (the K1 row). No git write, no model and no network: the pages come
from fixed commits of this repository through "git show", so a later change
of a page does not change these tests. 86eb31c holds the empstat pages and
statements of the owner's apprentice rule. cd23a02 and bd9baeb are the base
and the page commit of that rule.

Every test runs in both directions: correct work passes, and each fault is
refused or flagged. Every rule text, message and survey word of these tests
is INVENTED, except the hand commits of the replay and the owner's quotes of
2026-10-08 that they hold.
"""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))

import kb_pages as kp  # noqa: E402

REPO = HERE.parents[2]
S = kp.SCHEMA
FIXED = "86eb31c"
REPLAY_BASE = "cd23a02"
REPLAY_HAND = "bd9baeb"
DATE = "2026-10-09"
AUTHOR = "Test Person"
EMPSTAT = "LAB/VAR-empstat.md"
EMPSTAT_2 = "LAB/VAR-empstat_2.md"
YEAR = "LAB/VAR-empstat_year.md"
YEAR_2 = "LAB/VAR-empstat_2_year.md"
FAMILY = (EMPSTAT, EMPSTAT_2, YEAR, YEAR_2)
OTHER_PAGES = ("GEO/VAR-urban.md", "SUR/VAR-year.md", "LAB/VAR-ocusec.md",
               "LAB/VAR-ocusec_2.md", "LAB/VAR-ocusec_year.md",
               "LAB/VAR-ocusec_2_year.md", "LAB/VAR-whours.md",
               "LAB/VAR-wmonths.md", "LAB/VAR-union.md")
PAYMENT = ("Payment evidence is the questionnaire's payment or wage question, "
           "a pay category, or an answer option that says paid or unpaid.")
# INVENTED messages of a person in a card talk.
MESSAGES = ["it coded the paid apprentices as missing. review the knowledge "
            "base, find the gap and add it there",
            "yes, add it to the KB: a stipend counts as pay for an apprentice"]
STIPEND = ("A stipend or an allowance that an apprentice, a trainee, or an "
           "intern receives for the same job is payment evidence.")


def show(commit: str, path: str) -> str | None:
    done = subprocess.run(["git", "show", f"{commit}:{path}"], cwd=str(REPO),
                          capture_output=True, stdin=subprocess.DEVNULL)
    return done.stdout.decode("utf-8") if done.returncode == 0 else None


_SHOWN: dict = {}


def knowledge_at(commit: str, pages=FAMILY + OTHER_PAGES) -> kp.MemoryKnowledge:
    """The pages and statements at ``commit``, read once and copied."""
    if commit not in _SHOWN:
        texts = {rel: show(commit, f"{S}/{rel}") for rel in pages}
        _SHOWN[commit] = kp.MemoryKnowledge(
            {rel: text for rel, text in texts.items() if text is not None},
            json.loads(show(commit, f"{S}/schema-policies.json")),
            json.loads(show(commit, f"{S}/schema-sources.json")))
    return copy.deepcopy(_SHOWN[commit])


HAVE_FIXED = all(show(c, f"{S}/{EMPSTAT}") for c in (FIXED, REPLAY_BASE, REPLAY_HAND))


def stipend_change(**changes) -> dict:
    """The INVENTED additive stipend change of spec 4.1."""
    change = {
        "title": "A stipend or an allowance is payment evidence for an apprentice",
        "gap": [{"file": EMPSTAT, "line": 102, "kind": "missing",
                 "quote": PAYMENT,
                 "note": "The list of payment evidence names no stipend."}],
        "person_words": ["a stipend counts as pay for an apprentice"],
        "reason": "The page names no stipend, so the fill read no payment evidence.",
        "conflicts": [{"ref": "statement empstat/apprentice_by_payment",
                       "treatment": "kept; the new statement adds one kind of evidence"}],
        "page_edits": [
            {"op": "insert_block_after", "file": EMPSTAT, "anchor": PAYMENT,
             "text": STIPEND}],
        "statement_edits": [],
    }
    change.update(changes)
    return change


def row(title="A stipend or an allowance is payment evidence for an apprentice"):
    return f"| {DATE} | 0.1     | {title} | User decision |"


def with_row(lines: list, title=None) -> str:
    """The expected page: ``lines`` with the history row after the last row."""
    end = len(lines) - 1 if lines[-1] == "" else len(lines)
    lines = lines[:end] + [row(title) if title else row()] + lines[end:]
    return "\n".join(lines)


@unittest.skipUnless(HAVE_FIXED, "the fixed commits are not in this clone")
class Case(unittest.TestCase):

    def setUp(self):
        self.kb = knowledge_at(FIXED)
        self.lines = self.kb.page_text(EMPSTAT).split("\n")

    def plan(self, change=None, kb=None, **kwargs):
        options = dict(messages=MESSAGES, author=AUTHOR, date=DATE)
        options.update(kwargs)
        return kp.plan_change(change or stipend_change(), kb or self.kb, **options)

    def refused(self, code, change=None, **kwargs):
        with self.assertRaises(kp.Refused) as caught:
            self.plan(change, **kwargs)
        self.assertEqual(code, caught.exception.code, str(caught.exception))
        # Added (2026-10-15, no plan labels): the text that goes back to the
        # agent is the plain message, with no code in front.
        self.assertEqual(caught.exception.message, str(caught.exception))
        self.assertFalse(str(caught.exception).startswith(code), str(caught.exception))
        return str(caught.exception)

    def edit_change(self, *edits, **changes):
        return stipend_change(page_edits=list(edits), **changes)


class TheOperationTests(Case):
    """Each operation on a copy of VAR-empstat.md gives the expected text."""

    def test_the_fixture_lines(self):
        self.assertTrue(self.lines[101].startswith("Use the payment evidence"))
        self.assertEqual("", self.lines[102])
        self.assertEqual("- Using code 5 as a generic missing-value category.",
                         self.lines[137])

    def test_insert_block_after_a_paragraph(self):
        plan = self.plan()
        expected = self.lines[:102] + ["", STIPEND] + self.lines[102:]
        self.assertEqual(with_row(expected), plan.pages[EMPSTAT])
        done = plan.applied[0]
        self.assertEqual(("Construction notes", 102, [STIPEND], None),
                         (done.section, done.line, done.added, done.removed))

    def test_two_paragraphs_in_one_text(self):
        plan = self.plan(self.edit_change(
            {"op": "insert_block_after", "file": EMPSTAT, "anchor": PAYMENT,
             "text": STIPEND + "\n\nA second invented paragraph of one rule."}))
        expected = (self.lines[:102] + ["", STIPEND, "",
                                        "A second invented paragraph of one rule."]
                    + self.lines[102:])
        self.assertEqual(with_row(expected), plan.pages[EMPSTAT])

    def test_insert_block_after_a_bullet_adds_a_bullet(self):
        anchor = "Using code 5 as a generic missing-value category."
        plan = self.plan(self.edit_change(
            {"op": "insert_block_after", "file": EMPSTAT, "anchor": anchor,
             "text": "An invented common mistake of the test."}))
        expected = (self.lines[:138] + ["- An invented common mistake of the test."]
                    + self.lines[138:])
        self.assertEqual(with_row(expected), plan.pages[EMPSTAT])

    def test_replace_block_of_a_bullet(self):
        anchor = "Using code 5 as a generic missing-value category."
        plan = self.plan(self.edit_change(
            {"op": "replace_block", "file": EMPSTAT, "anchor": anchor,
             "text": "Using code 5 as a missing value of any kind."}))
        expected = list(self.lines)
        expected[137] = "- Using code 5 as a missing value of any kind."
        self.assertEqual(with_row(expected), plan.pages[EMPSTAT])
        self.assertEqual("- " + anchor, plan.applied[0].removed)

    def test_replace_block_of_a_paragraph_with_two(self):
        anchor = "Use code 5 only for a genuine populated category"
        anchor += " that cannot be classified as codes 1 through 4."
        plan = self.plan(self.edit_change(
            {"op": "replace_block", "file": EMPSTAT, "anchor": anchor,
             "text": "First invented paragraph.\n\nSecond invented paragraph."}))
        expected = (self.lines[:99] + ["First invented paragraph.", "",
                                       "Second invented paragraph."]
                    + self.lines[100:])
        self.assertEqual(with_row(expected), plan.pages[EMPSTAT])

    def test_add_bullet_after_a_bullet(self):
        after = ("Mapping a paid apprentice, trainee, or intern to code 2, or "
                 "an unpaid one to code 1.")
        plan = self.plan(self.edit_change(
            {"op": "add_bullet", "file": EMPSTAT, "section": "Common mistakes",
             "after": after, "text": "Treating a stipend as no payment evidence."}))
        expected = (self.lines[:140] + ["- Treating a stipend as no payment evidence."]
                    + self.lines[140:])
        self.assertEqual(with_row(expected), plan.pages[EMPSTAT])
        self.assertEqual(140, plan.applied[0].line)

    def test_add_bullet_at_the_end_of_the_list(self):
        plan = self.plan(self.edit_change(
            {"op": "add_bullet", "file": EMPSTAT, "section": "common mistakes",
             "text": "- Treating a stipend as no payment evidence."}))
        expected = (self.lines[:143] + ["- Treating a stipend as no payment evidence."]
                    + self.lines[143:])
        self.assertEqual(with_row(expected), plan.pages[EMPSTAT])

    def test_remove_block_of_a_bullet(self):
        anchor = "Treating unpaid family workers as missing instead of code 2."
        plan = self.plan(self.edit_change(
            {"op": "remove_block", "file": EMPSTAT, "anchor": anchor,
             "why": "an invented removal"}))
        expected = self.lines[:136] + self.lines[137:]
        self.assertEqual(with_row(expected), plan.pages[EMPSTAT])

    def test_remove_block_of_a_paragraph_keeps_one_blank_line(self):
        anchor = "Use code 5 only for a genuine populated category"
        plan = self.plan(self.edit_change(
            {"op": "remove_block", "file": EMPSTAT, "anchor": anchor,
             "why": "an invented removal"}))
        expected = self.lines[:99] + self.lines[101:]
        self.assertEqual(with_row(expected), plan.pages[EMPSTAT])

    def test_an_anchor_resolves_after_the_earlier_edits(self):
        plan = self.plan(self.edit_change(
            {"op": "insert_block_after", "file": EMPSTAT, "anchor": PAYMENT,
             "text": STIPEND},
            {"op": "insert_block_after", "file": EMPSTAT, "anchor": STIPEND,
             "text": "An invented paragraph after the new one."}))
        expected = (self.lines[:102] + ["", STIPEND, "",
                                        "An invented paragraph after the new one."]
                    + self.lines[102:])
        self.assertEqual(with_row(expected), plan.pages[EMPSTAT])

    def test_the_history_row_takes_the_version_and_escapes_a_bar(self):
        plan = self.plan(stipend_change(title="An invented | title"))
        self.assertEqual(with_row(self.lines[:102] + ["", STIPEND] + self.lines[102:],
                                  title="An invented / title"),
                         plan.pages[EMPSTAT])

    def test_the_match_steps(self):
        """A line number, curly quotes, extra spaces and another case match."""
        plain = self.plan().pages[EMPSTAT]
        curly = PAYMENT.replace("'", "’")
        for anchor in ("102| " + PAYMENT, curly, "  " + PAYMENT.replace(" ", "   "),
                       PAYMENT.upper()):
            with self.subTest(anchor=anchor[:30]):
                change = self.edit_change({"op": "insert_block_after",
                                           "file": EMPSTAT, "anchor": anchor,
                                           "text": STIPEND})
                self.assertEqual(plain, self.plan(change).pages[EMPSTAT])

    def test_a_statement_only_change_has_no_page(self):
        plan = self.plan(stipend_change(page_edits=[], statement_edits=[
            {"op": "add_statement", "variable": "empstat", "id": "apprentice_stipend",
             "after_id": "apprentice_by_payment", "source_heading": "User decision",
             "statement": "A stipend is payment evidence under apprentice_by_payment."}]))
        self.assertEqual({}, plan.pages)
        self.assertEqual(["empstat"], plan.variables)
        ids = [item["id"] for item in plan.policies["empstat"]["requirements"]]
        self.assertEqual(ids.index("apprentice_by_payment") + 1,
                         ids.index("apprentice_stipend"))
        added = plan.policies["empstat"]["requirements"][ids.index("apprentice_stipend")]
        self.assertEqual(f'{AUTHOR}, {DATE}: "a stipend counts as pay for an '
                         'apprentice". A stipend is payment evidence under '
                         "apprentice_by_payment.", added["statement"])
        self.assertNotIn("apprentice_stipend", [
            i["id"] for i in self.kb.policies()["empstat"]["requirements"]])

    def test_replace_statement_keeps_the_heading_and_no_prefix(self):
        old = next(i for i in self.kb.policies()["empstat"]["requirements"]
                   if i["id"] == "other_not_missing")
        plan = self.plan(stipend_change(page_edits=[], statement_edits=[
            {"op": "replace_statement", "variable": "empstat", "id": "other_not_missing",
             "old_text": "  " + old["statement"].upper(),
             "statement": "An invented new text of the statement."}]))
        new = next(i for i in plan.policies["empstat"]["requirements"]
                   if i["id"] == "other_not_missing")
        self.assertEqual({"id": "other_not_missing",
                          "statement": "An invented new text of the statement.",
                          "source_heading": old["source_heading"]}, new)
        self.assertEqual(old["statement"], plan.statements[0]["old"])

    def test_the_prefix_of_three_quotes(self):
        self.assertEqual('A B, 2026-10-09: "one two three four", "five six seven '
                         'eight" and "it\'s nine ten".',
                         kp.statement_prefix("A  B", DATE, [
                             "one two three four", "five six seven eight",
                             'it"s nine ten']))

    def test_the_whole_sentence_of_a_quote(self):
        plan = self.plan()
        self.assertEqual([{"quote": "a stipend counts as pay for an apprentice",
                           "sentence": "yes, add it to the KB: a stipend counts "
                                       "as pay for an apprentice"}], plan.quotes)
        self.assertEqual("Then the rule: a stipend counts as pay.",
                         kp.quote_sentence("a stipend counts as pay", [
                             "First a sentence. Then the rule: a stipend counts "
                             "as pay. A last sentence."]))


class TheAlsoOnTests(Case):

    def test_one_bullet_on_the_four_empstat_pages(self):
        plan = self.plan(self.edit_change(
            {"op": "add_bullet", "file": EMPSTAT, "section": "Common mistakes",
             "text": "Leaving `empstat` missing for an apprentice with a stipend.",
             "also_on": [EMPSTAT_2, YEAR, YEAR_2, EMPSTAT]}))
        self.assertEqual(list(FAMILY), list(plan.pages))
        for rel in FAMILY:
            name = kp.page_variable(rel)
            with self.subTest(rel=rel):
                bullet = f"- Leaving `{name}` missing for an apprentice with a stipend."
                self.assertIn(bullet, plan.pages[rel].split("\n"))
                self.assertEqual(1, plan.pages[rel].count("with a stipend"))
        self.assertEqual([None, EMPSTAT, EMPSTAT, EMPSTAT],
                         [done.via for done in plan.applied])

    def test_the_anchor_matches_another_case_on_the_variant_page(self):
        anchor = 'A paid apprentice, trainee, or intern is code 1, "Paid employee."'
        plan = self.plan(self.edit_change(
            {"op": "insert_block_after", "file": EMPSTAT, "anchor": anchor,
             "text": STIPEND, "also_on": [EMPSTAT_2]}))
        self.assertEqual([EMPSTAT, EMPSTAT_2], list(plan.pages))
        self.assertIn("\n\n" + STIPEND + "\n\n", plan.pages[EMPSTAT_2])

    def test_a_page_outside_the_family_is_refused(self):
        text = self.refused("R1", self.edit_change(
            {"op": "insert_block_after", "file": EMPSTAT, "anchor": PAYMENT,
             "text": STIPEND, "also_on": ["GEO/VAR-urban.md"]}))
        self.assertIn("not in the family of LAB/VAR-empstat.md", text)

    def test_the_family_of_each_page(self):
        rels = self.kb.page_rels()
        for rel in FAMILY:
            self.assertEqual(list(FAMILY), kp.family(rel, rels))
        self.assertEqual(["GEO/VAR-urban.md"], kp.family("GEO/VAR-urban.md", rels))
        self.assertEqual(["SUR/VAR-year.md"], kp.family("SUR/VAR-year.md", rels))


def _replay_edits() -> list:
    """The apprentice change of bd9baeb as six operations, the skeptic's mode B.

    The new texts are the texts of the hand commit, so the replay tests the
    code, not a model (CHALLENGE:80-89). Every text is one block, and the
    anchors resolve in order.
    """
    def hand_line(page, start):
        text = show(REPLAY_HAND, f"{S}/LAB/{page}")
        hits = [line for line in text.split("\n") if line.startswith(start)]
        assert len(hits) == 1, (page, start, len(hits))
        return hits[0]

    def bullet(page, start):
        return hand_line(page, "- " + start)[2:]

    edits = []
    for page, label in (("VAR-empstat.md", "Non-paid employee"),
                        ("VAR-empstat_2.md", "Non-Paid Employee")):
        p1 = hand_line(page, "Use the payment evidence for the same job")
        p2 = hand_line(page, "This rule is the owner's approved decision of 2026-10-08.")
        f = f"LAB/{page}"
        edits += [
            {"op": "replace_block", "file": f, "text": p1,
             "anchor": f'Map every apprentice to code 2, "{label}," as required by '
                       "the GLD Labor manual."},
            {"op": "insert_block_after", "file": f, "anchor": p1[:80], "text": p2}]
        if page == "VAR-empstat.md":
            edits.append({"op": "replace_block", "file": f,
                          "anchor": "Use code 2 only for contributing family workers "
                                    "and other non-paid workers within a household "
                                    "enterprise.",
                          "text": hand_line(page, "Use code 2 only for contributing "
                                                  "family workers,")})
        edits += [
            {"op": "replace_block", "file": f,
             "anchor": "Every documented apprentice must map to code 2; interns and trainees",
             "text": bullet(page, "An apprentice, trainee, or intern is code 1 with evidence of pay")},
            {"op": "replace_block", "file": f,
             "anchor": "The source combines apprentices with interns or trainees and "
                       "provides no evidence",
             "text": bullet(page, "An apprentice, trainee, or intern category has no "
                                  "payment evidence")}]
        if page == "VAR-empstat.md":
            edits += [
                {"op": "replace_block", "file": f,
                 "anchor": "Classifying interns as code 5 merely because payment "
                           "information is unavailable.",
                 "text": bullet(page, "Mapping every apprentice to code 2 from the title alone")},
                {"op": "replace_block", "file": f,
                 "anchor": "Mapping an apprentice to paid employee or other instead of code 2.",
                 "text": bullet(page, "Mapping a paid apprentice, trainee, or intern to code 2")},
                {"op": "replace_block", "file": f,
                 "anchor": "Treating every intern or trainee as an apprentice without "
                           "documentary evidence.",
                 "text": bullet(page, "Giving code 2 or code 5 to an apprentice")}]
        else:
            edits += [
                {"op": "replace_block", "file": f,
                 "anchor": "Mapping an apprentice to paid employee or other instead of code 2.",
                 "text": bullet(page, "Mapping every apprentice to code 2 from the title alone")},
                {"op": "replace_block", "file": f,
                 "anchor": "Treating every intern or trainee as an apprentice without "
                           "documentary evidence.",
                 "text": bullet(page, "Mapping a paid apprentice, trainee, or intern to code 2")},
                {"op": "insert_block_after", "file": f,
                 "anchor": "Mapping a paid apprentice, trainee, or intern to code 2, or "
                           "an unpaid one to code 1.",
                 "text": bullet(page, "Giving code 2 or code 5 to an apprentice")}]
    for page, job in (("VAR-empstat_year.md", "annual primary job"),
                      ("VAR-empstat_2_year.md", "annual secondary job")):
        f = f"LAB/{page}"
        p1 = hand_line(page, "Use the payment evidence for the same job")
        p2 = hand_line(page, "This rule is the owner's approved decision of 2026-10-08.")
        p3 = hand_line(page, "Apply a conditional correction only when the supporting "
                             f"variable covers the same {job}.")
        edits += [
            {"op": "replace_block", "file": f,
             "anchor": "1 `Paid employee`: a source category that identifies a paid employee",
             "text": bullet(page, "1 `Paid employee`")},
            {"op": "replace_block", "file": f, "text": p1,
             "anchor": "Apply a conditional correction only when the supporting "
                       f"variable covers the same {job}."},
            {"op": "insert_block_after", "file": f, "anchor": p1[:80], "text": p2},
            {"op": "insert_block_after", "file": f, "anchor": p2[:90], "text": p3}]
        for section, start in (
                ("Consistency checks", "An apprentice, trainee, or intern is code 1 with evidence of pay"),
                ("Escalation triggers", "An apprentice, trainee, or intern category has no payment evidence"),
                ("Common mistakes", "Mapping every apprentice to code 2 from the title alone"),
                ("Common mistakes", "Mapping a paid apprentice, trainee, or intern to code 2"),
                ("Common mistakes", "Giving code 2 or code 5 to an apprentice")):
            edits.append({"op": "add_bullet", "file": f, "section": section,
                          "text": bullet(page, start)})
    return edits


def _without_last_log_row(text: str) -> list:
    lines = text.split("\n")
    rows = [i for i, line in enumerate(lines) if line.startswith("| 20")]
    return lines[:rows[-1]] + lines[rows[-1] + 1:]


class TheReplayTests(Case):
    """The apprentice change from cd23a02 gives the pages of bd9baeb."""

    def test_the_replay_gives_the_hand_pages_except_the_history_row(self):
        kb = knowledge_at(REPLAY_BASE)
        owner = ["Can we add in the VAR notes and in the guide documents that paid "
                 "apprentices and trainees should be paid employees",
                 "unpaid is code 2 obviously. If just saying apprentice, then we "
                 "should leave that missing"]
        base = kb.page_text(EMPSTAT).split("\n")
        line = next(i for i, text in enumerate(base, 1)
                    if text.startswith("Map every apprentice to code 2"))
        change = {
            "title": "A paid apprentice is a paid employee in empstat",
            "gap": [{"file": EMPSTAT, "line": line, "kind": "wrong",
                     "quote": "Map every apprentice to code 2",
                     "note": "The manual rule maps a paid apprentice to code 2."}],
            "person_words": ["paid apprentices and trainees should be paid employees",
                             "unpaid is code 2 obviously"],
            "reason": "The owner replaced the apprentice rule of the GLD Labor manual.",
            "conflicts": [], "page_edits": _replay_edits()}
        self.assertEqual(33, len(change["page_edits"]))
        plan = kp.plan_change(change, kb, messages=owner, author="Owner", date="2026-10-08")
        self.assertEqual(list(FAMILY), sorted(plan.pages, key=FAMILY.index))
        for rel in FAMILY:
            with self.subTest(rel=rel):
                hand = show(REPLAY_HAND, f"{S}/{rel}")
                self.assertEqual(_without_last_log_row(hand),
                                 _without_last_log_row(plan.pages[rel]))
                self.assertTrue(plan.pages[rel].split("\n")[-2].endswith(
                    "| A paid apprentice is a paid employee in empstat | User decision |"))


class TheRefusalTests(Case):

    def test_r1_a_file_that_is_no_page(self):
        for raw in ("LAB/VAR-nothing.md", "../LAB/VAR-empstat.md", "LAB/empstat.md",
                    "Codes/harmonization/kb_pages.py", "lab/VAR-empstat.md"):
            with self.subTest(raw=raw):
                self.refused("R1", self.edit_change(
                    {"op": "insert_block_after", "file": raw, "anchor": PAYMENT,
                     "text": STIPEND}))

    def test_r1_accepts_the_full_path(self):
        plan = self.plan(self.edit_change(
            {"op": "insert_block_after", "file": f"{S}/{EMPSTAT}", "anchor": PAYMENT,
             "text": STIPEND}))
        self.assertEqual([EMPSTAT], list(plan.pages))

    def anchor_refusal(self, anchor):
        return self.refused("R2", self.edit_change(
            {"op": "insert_block_after", "file": EMPSTAT, "anchor": anchor,
             "text": STIPEND}))

    def test_r2_a_short_anchor_names_the_nearest_block(self):
        text = self.anchor_refusal("a pay category")
        self.assertIn("has 14 characters", text)
        self.assertIn("Nearest block: LAB/VAR-empstat.md:102.", text)

    def test_r2_an_anchor_found_twice(self):
        text = self.anchor_refusal("apprentice, trainee, or intern is code")
        self.assertIn("is found 4 times on LAB/VAR-empstat.md (lines 102, 122, 147)",
                      text)

    def test_r2_an_anchor_found_nowhere_names_the_nearest_block(self):
        text = self.anchor_refusal(PAYMENT.replace("wage", "salary"))
        self.assertIn("found 0 times", text)
        self.assertIn("Nearest block: LAB/VAR-empstat.md:102.", text)

    def test_r2_an_anchor_across_two_blocks(self):
        text = self.anchor_refusal("Using code 5 as a generic missing-value category. "
                                   "Mapping every apprentice to code 2")
        self.assertIn("crosses two blocks", text)
        text = self.anchor_refusal("or not-applicable responses. Use the payment "
                                   "evidence for the same job")
        self.assertIn("crosses two blocks", text)

    def test_r2_an_anchor_outside_the_contract_sections(self):
        for anchor, where in (
                ("The variable distinguishes the employment relationship", "Conceptual intent"),
                ("Replaced the apprentice rule of the GLD Labor manual", "the Change log"),
                ("label values empstat lblempstat", "a code block"),
                ("Employment status, primary job, 7-day reference period", "the front matter")):
            with self.subTest(where=where):
                self.assertIn(where, self.anchor_refusal(anchor))

    def test_r2_add_bullet_after_a_paragraph_or_in_another_section(self):
        self.refused("R2", self.edit_change(
            {"op": "add_bullet", "file": EMPSTAT, "section": "Common mistakes",
             "after": PAYMENT, "text": "An invented bullet."}))
        self.refused("R2", self.edit_change(
            {"op": "add_bullet", "file": EMPSTAT, "section": "Conceptual intent",
             "text": "An invented bullet."}))

    def test_r3_texts(self):
        for text in ("```stata\ngen x = 1\n```", "An <b>HTML</b> text.",
                     "A text <!-- with a comment -->.", "# A heading",
                     "Text\n## A heading", "| a | table |", "A text\twith a tab.",
                     "A key ghp_" + "Q7xR2" * 8 + " in the text."):
            with self.subTest(text=text[:20]):
                self.refused("R3", self.edit_change(
                    {"op": "insert_block_after", "file": EMPSTAT, "anchor": PAYMENT,
                     "text": text}))
        self.refused("R3", self.edit_change(
            {"op": "add_bullet", "file": EMPSTAT, "section": "Common mistakes",
             "text": "A bullet\nwith a line break."}))

    def test_r3_keeps_a_less_than_sign_of_a_rule(self):
        plan = self.plan(self.edit_change(
            {"op": "insert_block_after", "file": EMPSTAT, "anchor": PAYMENT,
             "text": "Leave the value missing when age < minlaborage."}))
        self.assertIn("age < minlaborage", plan.pages[EMPSTAT])

    def test_r4_quotes(self):
        self.refused("R4", stipend_change(person_words=["counts as pay"]))
        self.refused("R4", stipend_change(person_words=["a stipend never counts as pay"]))
        self.refused("R4", stipend_change(person_words=[]))
        self.refused("R4", stipend_change(person_words=["review the knowledge base"] * 5))
        text = self.refused("R4", stipend_change(), messages=[
            "it coded the paid apprentices as missing"])
        self.assertIn("not in a message of the person", text)

    def test_r4_a_quote_that_is_only_in_a_document_is_refused(self):
        document = "Apprentices receive a stipend, which counts as pay."
        self.refused("R4", stipend_change(
            person_words=["a stipend, which counts as pay"]), messages=MESSAGES)
        plan = self.plan(stipend_change(person_words=["a stipend, which counts as pay"]),
                         messages=MESSAGES + [document])
        self.assertEqual(document, plan.quotes[0]["sentence"])

    def test_r5_gaps(self):
        gap = stipend_change()["gap"][0]
        self.refused("R5", stipend_change(gap=[dict(gap, line=101)]))
        self.refused("R5", stipend_change(gap=[dict(gap, line=999)]))
        self.refused("R5", stipend_change(gap=[]))
        self.refused("R5", stipend_change(gap=[dict(gap, kind="unclear")]))
        self.refused("R1", stipend_change(gap=[dict(gap, file="LAB/VAR-none.md")]))
        plan = self.plan(stipend_change(gap=[dict(gap, quote="102| " + PAYMENT.upper())]))
        self.assertEqual(102, plan.gaps[0]["line"])

    def test_r5_a_moved_line_is_found_again_in_a_redraft(self):
        gap = stipend_change()["gap"][0]
        self.refused("R5", stipend_change(gap=[dict(gap, line=100)]))
        plan = self.plan(stipend_change(gap=[dict(gap, line=100)]), relocate=True)
        self.assertEqual(102, plan.gaps[0]["line"])

    def statement(self, **edit):
        base = {"op": "add_statement", "variable": "empstat", "id": "apprentice_stipend",
                "source_heading": "User decision", "statement": "An invented rule."}
        base.update(edit)
        return stipend_change(page_edits=[], statement_edits=[base])

    def test_r6_statements(self):
        self.refused("R6", self.statement(variable="empstat_2"))
        self.refused("R6", self.statement(id="apprentice_by_payment"))
        self.refused("R6", self.statement(id="Apprentice-Stipend"))
        self.refused("R6", self.statement(source_heading="My own heading"))
        self.refused("R6", self.statement(after_id="no_such_id"))
        self.refused("R6", self.statement(op="replace_statement", id="other_not_missing",
                                          old_text="An old text that is not there."))
        self.refused("R6", self.statement(op="replace_statement", id="no_such_id",
                                          old_text="x"))

    def test_r7_limits(self):
        many = [{"op": "add_bullet", "file": EMPSTAT, "section": "Common mistakes",
                 "text": f"Invented mistake {n}.", "also_on": [EMPSTAT_2, YEAR, YEAR_2]}
                for n in range(11)]
        self.assertIn("44 page edits", self.refused("R7", self.edit_change(*many)))
        nine = [{"op": "add_bullet", "file": rel, "section": "Common mistakes",
                 "text": "An invented mistake."} for rel in FAMILY + OTHER_PAGES[1:6]]
        self.assertIn("9 pages", self.refused("R7", self.edit_change(*nine)))
        self.refused("R7", self.edit_change(
            {"op": "add_bullet", "file": EMPSTAT, "section": "Common mistakes",
             "text": "x" * 401}))
        self.refused("R7", self.edit_change(
            {"op": "insert_block_after", "file": EMPSTAT, "anchor": PAYMENT,
             "text": "y" * 1501}))
        self.refused("R7", self.statement(statement="z" * 1201))
        self.refused("R7", stipend_change(title="t" * 91))
        self.refused("R7", stipend_change(reason="r" * 1201))
        edits = [{"op": "add_statement", "variable": "empstat", "id": f"invented_{n}",
                  "source_heading": "Construction notes", "statement": "An invented rule."}
                 for n in range(5)]
        self.refused("R7", stipend_change(page_edits=[], statement_edits=edits))

    def test_r7_takes_the_limits_exactly(self):
        plan = self.plan(self.edit_change(
            {"op": "add_bullet", "file": EMPSTAT, "section": "Common mistakes",
             "text": "x" * 400}))
        self.assertIn("- " + "x" * 400, plan.pages[EMPSTAT])

    def test_r8_an_empty_or_broken_change(self):
        self.refused("R8", stipend_change(page_edits=[], statement_edits=[]))
        self.refused("R8", stipend_change(title=""))
        self.refused("R8", "not json")
        self.refused("R8", self.edit_change({"op": "rewrite_page", "file": EMPSTAT}))
        self.refused("R8", self.edit_change(
            {"op": "remove_block", "file": EMPSTAT, "anchor": PAYMENT}))
        self.refused("R8", self.edit_change(
            {"op": "insert_block_after", "file": EMPSTAT, "anchor": PAYMENT}))

    def test_the_base_is_never_changed(self):
        before = copy.deepcopy(self.kb.policies())
        text = self.kb.page_text(EMPSTAT)
        self.plan(stipend_change(statement_edits=[
            {"op": "add_statement", "variable": "empstat", "id": "apprentice_stipend",
             "source_heading": "User decision", "statement": "An invented rule."}]))
        self.assertEqual(before, self.kb.policies())
        self.assertEqual(text, self.kb.page_text(EMPSTAT))


class TheFlagTests(Case):

    def codes(self, plan):
        return [code for code, _ in plan.flags]

    def test_f1_fires_on_unchanged_variant_pages_and_pages_with_no_contract(self):
        flags = dict(self.plan().flags)
        self.assertIn("3 of 4 empstat pages unchanged (VAR-empstat_2.md, "
                      "VAR-empstat_year.md, VAR-empstat_2_year.md)", flags["F1"])
        plan = self.plan(self.edit_change(
            {"op": "add_bullet", "file": EMPSTAT, "section": "Common mistakes",
             "text": "An invented mistake.", "also_on": [EMPSTAT_2, YEAR, YEAR_2]}))
        text = dict(plan.flags)["F1"]
        self.assertNotIn("unchanged", text)
        self.assertIn("VAR-empstat_2.md (deferred: no contract)", text)
        self.assertIn("VAR-empstat_year.md (no contract)", text)

    def test_f1_is_quiet_on_a_whole_family_with_a_contract(self):
        plan = self.plan(stipend_change(
            gap=[{"file": "GEO/VAR-urban.md", "line": 1, "kind": "missing",
                  "quote": "---", "note": "An invented note."}],
            page_edits=[{"op": "add_bullet", "file": "GEO/VAR-urban.md",
                         "section": "Common mistakes", "text": "An invented mistake."}]))
        self.assertNotIn("F1", self.codes(plan))

    def test_f2_fires_on_a_replaced_owner_statement_only(self):
        items = {i["id"]: i for i in self.kb.policies()["empstat"]["requirements"]}
        owner = items["apprentice_by_payment"]
        plan = self.plan(stipend_change(page_edits=[], statement_edits=[
            {"op": "replace_statement", "variable": "empstat", "id": "apprentice_by_payment",
             "old_text": owner["statement"], "statement": "An invented rule."}]))
        self.assertIn("F2", self.codes(plan))
        self.assertTrue(plan.policies["empstat"]["requirements"][[
            i["id"] for i in plan.policies["empstat"]["requirements"]].index(
                "apprentice_by_payment")]["statement"].startswith(f"{AUTHOR}, {DATE}:"))
        plan = self.plan(stipend_change(page_edits=[], statement_edits=[
            {"op": "replace_statement", "variable": "empstat", "id": "other_not_missing",
             "old_text": items["other_not_missing"]["statement"],
             "statement": "An invented rule."}]))
        self.assertNotIn("F2", self.codes(plan))

    def test_f3_fires_on_a_survey_word_and_ignores_a_word_the_pages_use(self):
        text = "When q24 says stipend, the Year of the job counts as paid."
        change = self.edit_change({"op": "insert_block_after", "file": EMPSTAT,
                                   "anchor": PAYMENT, "text": text})
        plan = self.plan(change, survey_words=["q24", "Year", "q25", "XYZ_2020_LFS"])
        flag = dict(plan.flags)["F3"]
        self.assertIn(": q24.", flag)
        self.assertNotIn("Year", flag)
        quiet = self.plan(self.edit_change({"op": "insert_block_after", "file": EMPSTAT,
                                            "anchor": PAYMENT, "text": STIPEND}),
                          survey_words=["q24", "Year", "XYZ_2020_LFS"])
        self.assertNotIn("F3", self.codes(quiet))

    def test_f3_reads_the_statements_too(self):
        plan = self.plan(stipend_change(statement_edits=[
            {"op": "add_statement", "variable": "empstat", "id": "apprentice_stipend",
             "source_heading": "Construction notes",
             "statement": "In XYZ_2020_LFS a stipend is pay."}]),
            survey_words=["XYZ_2020_LFS"])
        self.assertIn("XYZ_2020_LFS", dict(plan.flags)["F3"])

    def test_f5_fires_on_no_conflict_only(self):
        self.assertIn("F5", self.codes(self.plan(stipend_change(conflicts=[]))))
        self.assertNotIn("F5", self.codes(self.plan()))


if __name__ == "__main__":
    unittest.main()
