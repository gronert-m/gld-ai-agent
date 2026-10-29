"""The answer screen of the evaluation run: code answers each question.

Added (2026-10-29, evaluation). Owner, 2026-10-28: "harmonization... I just
want it a proposal... I don't want it to have so much blockers. I want to
test how capable it is currently" and "Please don't ask me a lot of
permissions."

The evaluation run (eval_run.py) has no person at the keyboard. This screen
takes the place of plan_page.Screen. It writes the plain lines of the run,
each with the clock time, to its stream (the run log of the batch), and it
answers each question by its text:

* a card ("<variable> > " on the plain screen): "a". When the card refuses
  the approval (a fail line after "a", before the card shows a decision),
  the next ask of the same card gets "k". So a fail, blocked or unresolved
  result stays unapproved, and "a" then "k" never loops;
* the questionnaire question, the resume question (at the start and during
  the run), the fetch question of the benchmarks and the question to run a
  failed find again: "yes";
* the question about Doc/Technical files that look like data exports: "no";
* the Escape stop question, the earlier-cards question and the review
  question at the end: Enter ("").

Each question and its answer go to the log as one line, as a terminal shows
them. Any other question gets None and one flag line with its text, and
``unknown`` keeps the text. The screen never calls input().
"""
from __future__ import annotations

import re
import string
import sys
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import benchmark_tools  # noqa: E402
import document_access  # noqa: E402
import plan_page  # noqa: E402
import resume_change  # noqa: E402
import run_start  # noqa: E402
import section_run  # noqa: E402

# The answers. The question texts come from the modules that ask them, so a
# changed text gives an unknown question and a flag line, never a wrong
# answer.
APPROVE, SKIP, YES, NO, ENTER = "a", "k", "yes", "no", ""
QUESTIONS: tuple[tuple[str, str], ...] = (
    (run_start.QUESTIONNAIRE_PROMPT, YES),
    (resume_change.PROMPT, YES),
    (benchmark_tools.FETCH_PROMPT, YES),
    (section_run.FIND_AGAIN_PROMPT, YES),
    (document_access.EXPORTS_QUESTION, NO),
    (section_run.STOP_ONE, ENTER),
    (section_run.STOP_CHOICE, ENTER),
    (section_run.EARLIER_QUESTION, ENTER),
    (section_run.REVIEW_QUESTION, ENTER),
    (section_run.REVIEW_SECTION, ENTER),
)
UNKNOWN_LINE = "The evaluation has no answer for this question: {prompt}"
LOOP_LINE = ("The {name} card asked {count} times in a row, so the evaluation "
             "gives no answer.")
# The most asks of one card in a row before the screen gives None. A card
# asks again only after a refusal, and a second card of the same variable
# can follow the first, so four asks can be correct. A fifth ask is a loop.
MOST_ASKS = 4
# A card prompt: the variable (or the title of a card of several variables,
# such as "hhid and pid"), then the live mark (">" on the plain screen) and a
# space (proposal_review._key_prompt).
CARD = re.compile(r"(?P<name>[A-Za-z][A-Za-z0-9_]*(?: [a-z]+)*) [>▶►] ")
# The stop line of a gateway error (section_run.GATEWAY_STOP and
# GATEWAY_STOP_NO_STEP).
GATEWAY = re.compile(r".*the gateway gave .+\. Run the command again to "
                     r"retry it\.")
# The count line at the end of the run (survey_run.summary_line, with the
# counts of section_run.counts_text). It is a flag line when a variable is
# open, but it names no cause, so it is never the stop line.
SUMMARY = re.compile(r".+: \d+ approved(?: \(\d+ stale\))?(?:, \d+ set to missing)?, "
                     r"\d+ skipped, \d+ unresolved, \d+ open\b.*")


def pattern(template: str) -> re.Pattern[str]:
    """The pattern of a question template: its fixed words, and any text in
    place of each {field}. The end spaces do not count."""
    parts = []
    for fixed, field, _spec, _conversion in string.Formatter().parse(template.strip()):
        parts.append(re.escape(fixed))
        if field is not None:
            parts.append(".+?")
    return re.compile("".join(parts), re.S)


_KNOWN = tuple((pattern(template), answer) for template, answer in QUESTIONS)


def known_answer(prompt: str) -> str | None:
    """The answer of a known question, or None for another text."""
    text = str(prompt).strip()
    for found, answer in _KNOWN:
        if found.fullmatch(text):
            return answer
    return None


class AnswerScreen(plan_page.Screen):
    """plan_page.Screen in the plain form, with code at the keyboard.

    ``unknown`` holds the text of each question that got None, ``answers``
    holds (question, answer) in order, ``last_stop`` is the text of the last
    flag or fail line and ``gateway`` the stop line of a gateway error."""

    def __init__(self, *, stream: Any = None, say: Callable | None = None,
                 clock: Callable[[], str] | None = None) -> None:
        super().__init__(say=say, ask=self.answer, stream=stream, plain=True,
                         clock=clock)
        self.unknown: list[str] = []
        self.answers: list[tuple[str, str | None]] = []
        self.last_stop: str | None = None
        self.gateway: str | None = None
        # The card that got "a" and shows no decision yet, the card whose
        # approval it refused, and the asks of the same card in a row.
        self._waiting: str | None = None
        self._refused: str | None = None
        self._card: str | None = None
        self._asks = 0
        # The whole text of a flag line that mark_wrapped folds.
        self._whole_line: str | None = None

    def mark_wrapped(self, kind: str, text: str, **options: Any) -> None:
        """plan_page.Screen.mark_wrapped. The stop line keeps the whole
        text, and not only the first piece of the fold."""
        self._whole_line = " ".join(str(text).split())
        try:
            super().mark_wrapped(kind, text, **options)
        finally:
            self._whole_line = None

    def mark(self, kind: str, text: str, detail: str | None = None, *,
             whole: bool = False, indent: int = 2) -> None:
        """The mark line of plan_page.Screen. A fail line after "a" at a
        card is a refusal of the approval, and a done line is the
        approval.

        CHANGED (2026-10-29, evaluation landing): the count line of the run
        is never the stop line, so the stop line of eval.json names the
        cause of a pause or an error. The check of the propose step found
        that it named the count line."""
        if kind in ("flag", "fail") and not SUMMARY.fullmatch(str(text)):
            self.last_stop = self._whole_line or str(text)
            if GATEWAY.fullmatch(self.last_stop):
                self.gateway = self.last_stop
        if self._waiting is not None and kind == "fail":
            self._refused, self._waiting = self._waiting, None
        elif self._waiting is not None and kind == "done":
            self._waiting = None
        super().mark(kind, text, detail, whole=whole, indent=indent)

    def answer(self, prompt: str) -> str | None:
        """The answer of one question. It writes the question and the answer
        to the log as one line."""
        text = str(prompt)
        card = CARD.fullmatch(text)
        if card is not None:
            reply = self._card_answer(card["name"], text)
        else:
            self._card, self._asks, self._waiting, self._refused = None, 0, None, None
            reply = known_answer(text)
            if reply is None:
                self._unknown(text)
        self.answers.append((text, reply))
        if reply is not None:
            self.emit(text + reply)
        return reply

    def _card_answer(self, name: str, text: str) -> str | None:
        """"a" at a card. "k" when the card refused "a": it showed a fail
        line, or it asks again with no decision line."""
        self._asks = self._asks + 1 if self._card == name else 1
        self._card = name
        refused = name in (self._refused, self._waiting)
        self._waiting, self._refused = None, None
        if self._asks > MOST_ASKS:
            self.mark_wrapped("flag", LOOP_LINE.format(name=name, count=self._asks))
            self.unknown.append(text)
            return None
        if refused:
            return SKIP
        self._waiting = name
        return APPROVE

    def _unknown(self, text: str) -> None:
        self.unknown.append(text)
        self.emit(text)
        self.mark_wrapped("flag", UNKNOWN_LINE.format(prompt=" ".join(text.split())))


__all__ = ["APPROVE", "AnswerScreen", "QUESTIONS", "SKIP", "UNKNOWN_LINE",
           "known_answer", "pattern"]
