"""The billable step that judges the formats that disagree.

The owner, 2026-11-19: "Can we have an agent go in and examine the
inconsistencies and flag if its negligible? ... Then it provides a
recommendation whether to put in the Archive or ask for your review." and
"After the equivalence, it should ask to spawn the agent."

Code goes first (Codes/datacheck/format_differences.py). It reads both
files of each pair of formats that disagrees and explains the small
differences: a type only, leading zeros and spaces at the end. This module
does the rest:

* When code could not explain at least one pair, one billable box asks one
  typed yes. The box gives the count of the pairs and of the model calls,
  one for each pair. It says that the request holds names, types and
  counts, and no data value.
* With a yes, one model request for each pair gets the counts of that pair
  (``PairDifference.payload``). The model returns a verdict, negligible or
  review, and one sentence with the reason.
* An Enter, a no, the end of input, no person at the keyboard and no model
  connection send no request. Each such pair stays for a review.

The request goes through the adapter of the dataset classification of prep
(dataset_classification.build_adapter): the World Bank gateway, the frozen
prompt, the schema check of the answer and a call budget. This module
gives the adapter no repair round and no second try, so the box can say
one model call for each pair, and the budget holds that number.

``pair_line`` and ``pair_notes`` give the words of the line of each pair
in FORMATS. ``to_move`` names the file that the recommendation moves to
the Archive: the file that is not the .dta of Data/Stata. Code moves no
file here. prep_stages.py asks the Archive question with its typed yes.
"""
from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
for _folder in (HERE, CODES / "datacheck"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import blocks  # noqa: E402
import format_differences as fd  # noqa: E402
import prep_screen  # noqa: E402

PROMPT_PATH = HERE / "format-agent.md"
BOX_TITLE = "examine the formats that disagree"
QUESTION = "billable step: " + BOX_TITLE
NO_VALUE = "It sends names, types and counts. It sends no data value."
MOVE_ASKS = "A move to the Archive asks its own yes."
NO_KEYBOARD = ("No person is at the keyboard, so no model call was made. "
               "Each pair that code could not explain stays for a review.")
NO_CONNECTION = ("There is no model connection, so no model call was made. "
                 "Each pair that code could not explain stays for a review.")
FORCED = ("You gave --force, so no model call was made. Each pair that "
          "code could not explain stays for a review.")

NEGLIGIBLE = "negligible"
REVIEW = "review"

# Who gave the verdict of a pair.
BY_CODE = "code"
BY_MODEL = "model"
BY_NONE = "none"

SYSTEM_SENTENCE = (
    "You read the counts of the differences between two formats of one "
    "dataset and return exactly one JSON object that matches the given "
    "schema, with a verdict and one sentence of reason.")

VERDICT_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "format-check verdict",
    "type": "object",
    "additionalProperties": False,
    "required": ["verdict", "reason"],
    "properties": {
        "verdict": {"type": "string", "enum": [NEGLIGIBLE, REVIEW]},
        "reason": {"type": "string", "minLength": 1, "maxLength": 400},
    },
}

# The longest reason that the screen shows. A longer answer keeps its first
# sentence, and a first sentence that is still longer is cut at a word.
REASON_LIMIT = 240


def validate_verdict(obj: Any) -> None:
    """Raise ValueError when the answer does not fit the schema."""
    if not isinstance(obj, dict) or set(obj) != {"verdict", "reason"}:
        raise ValueError("expected exactly two keys: verdict and reason")
    if obj.get("verdict") not in (NEGLIGIBLE, REVIEW):
        raise ValueError('verdict must be "negligible" or "review"')
    reason = obj.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("reason must be a non-empty string")
    if len(reason) > 400:
        raise ValueError("reason must have at most 400 characters")


class FormatContracts:
    """The two contract hooks that the adapter reads."""

    raw = {"ai_classifier_schema": VERDICT_SCHEMA}

    @staticmethod
    def validate_classifier_output(obj: Any) -> None:
        validate_verdict(obj)


def load_prompt() -> str:
    return PROMPT_PATH.read_text(encoding="utf-8")


def build_adapter(provider: str | None, calls: int) -> Any:
    """The adapter of the dataset classification, with this prompt, this
    schema, no repair round, no second try and a budget of ``calls``.

    The gateway is the only model route. Nothing here reaches the network:
    the client starts at the first call."""
    if provider != "wb_gateway":
        raise ValueError(f"unknown provider: {provider!r}. The only model "
                         "route is the World Bank gateway (wb_gateway).")
    import dataclasses  # noqa: PLC0415

    for folder in (CODES / "assembly", CODES / "docreview"):
        if str(folder) not in sys.path:
            sys.path.insert(0, str(folder))
    import dataset_classification  # noqa: PLC0415
    import gateway_adapter  # noqa: PLC0415
    import model_adapter  # noqa: PLC0415

    base = dataset_classification.build_adapter(provider)
    config = dataclasses.replace(
        base.config,
        retry=dataclasses.replace(base.config.retry, repair_attempts=0,
                                  transient_attempts=0))

    class _FormatAdapter(gateway_adapter.GatewayAdapter):
        def build_request(self, packet, history=()):
            request = super().build_request(packet, history)
            request["instructions"] = SYSTEM_SENTENCE
            return request

    return _FormatAdapter(config, FormatContracts(),
                          prompt_text=load_prompt(),
                          budget=model_adapter.CallBudget(max(int(calls), 0)))


def build_packet(pair: fd.PairDifference) -> dict[str, Any]:
    """The packet of one pair: the counts as text. No value, no path."""
    text = json.dumps(pair.payload(), indent=2, sort_keys=True)
    return {
        "current_file_name": f"{pair.dataset}:format-check",
        "payload_kind": "text",
        "content": {"label": "format differences", "text": text},
        "buildable": True,
        "notes": [f"{pair.file_a} and {pair.file_b}"],
    }


# ---------------------------------------------------------------------------
# the verdict of each pair
# ---------------------------------------------------------------------------


@dataclass
class Judged:
    """The verdict of one pair: negligible or review, who gave it, the
    sentence of the model, and a note when no model judged it."""

    pair: fd.PairDifference
    verdict: str
    by: str = BY_NONE
    reason: str = ""
    note: str = ""


@dataclass
class Examined:
    """What the billable step did. ``asked`` is True when the box asked,
    and ``approved`` when the answer was a yes. ``sent`` counts the model
    calls."""

    judged: list[Judged] = field(default_factory=list)
    asked: bool = False
    approved: bool = False
    sent: int = 0


def first_verdicts(pairs: list[fd.PairDifference]) -> list[Judged]:
    """The verdict of code: negligible when code explains each difference,
    else review with no model verdict yet."""
    return [Judged(pair, NEGLIGIBLE, BY_CODE) if pair.negligible
            else Judged(pair, REVIEW) for pair in pairs]


def left_for_model(judged: list[Judged]) -> list[Judged]:
    """The pairs that code read and could not explain."""
    return [item for item in judged
            if item.by != BY_CODE and item.pair.status == fd.REVIEW]


def clean_reason(text: Any) -> str:
    said = " ".join(str(text or "").split())
    end = said.find(". ")
    if end >= 0:
        said = said[:end + 1]
    if len(said) > REASON_LIMIT:
        said = said[:REASON_LIMIT].rsplit(" ", 1)[0].rstrip(",;:") + "..."
    return said


def judge(adapter: Any, item: Judged) -> None:
    """One model request for one pair. A failed call leaves review."""
    try:
        outcome = adapter.classify(build_packet(item.pair))
    except Exception as error:  # noqa: BLE001 - one pair, never the run
        item.note = (f"The model call failed ({type(error).__name__}), so "
                     "the pair stays for a review.")
        return
    obj = getattr(outcome, "obj", None)
    try:
        if not getattr(outcome, "valid", False):
            raise ValueError("invalid")
        validate_verdict(obj)
    except ValueError:
        item.note = ("The model answer did not fit the form, so the pair "
                     "stays for a review.")
        return
    item.verdict = obj["verdict"]
    item.by = BY_MODEL
    item.reason = clean_reason(obj["reason"])


def examine(view: Any, pairs: list[fd.PairDifference], *, keyboard: bool,
            backend: str | None, force: bool = False,
            build: Callable[[str | None, int], Any] | None = None,
            consent: Callable[[bool], None] | None = None) -> Examined:
    """The verdict of each pair, and the billable box for the pairs that
    code could not explain.

    The box asks only when at least one such pair exists, a person is at
    the keyboard, the model connection is set up and ``force`` is False.
    ``build`` makes the adapter (``build_adapter`` by default), and
    ``consent`` records the answer. The answer "back" raises
    ``blocks.Back`` before any request."""
    examined = Examined(judged=first_verdicts(pairs))
    left = left_for_model(examined.judged)
    if not left:
        return examined
    if force:
        view.dim(FORCED)
        return examined
    if not keyboard:
        view.dim(NO_KEYBOARD)
        return examined
    if backend is None:
        view.dim(NO_CONNECTION)
        return examined
    count = len(left)
    pairs_word = "pair" if count == 1 else "pairs"
    calls_word = "call" if count == 1 else "calls"
    view.blank()
    view.box(BOX_TITLE, [
        f"Code could not explain {count} {pairs_word} of formats that "
        f"disagree. It makes {count} model {calls_word}, one for each pair.",
        NO_VALUE,
        MOVE_ASKS])
    view.dim(prep_screen.PAID_KEPT)
    view._last_question = QUESTION
    answer = view.prompt(prep_screen.BILLABLE_PROMPT)
    examined.asked = True
    approved = answer is not None and blocks._is_yes(answer)
    examined.approved = approved
    if consent is not None:
        consent(approved)
    if not approved:
        said = ("You said no." if (answer or "").strip() else
                "You skipped it." if answer is not None else
                "The run got no answer.")
        view.dim(f"{said} No model call was made. Each pair that code "
                 "could not explain stays for a review.")
        return examined
    started = time.perf_counter()
    try:
        adapter = (build or build_adapter)(backend, count)
    except Exception as error:  # noqa: BLE001 - one flag, no call
        view.fail(f"The model step could not start: {type(error).__name__}. "
                  "No model call was made.")
        return examined
    for item in left:
        judge(adapter, item)
    # The call budget counts the calls that left. Only an adapter with no
    # budget falls back to one call for each pair.
    calls = prep_screen._calls_of(adapter)
    examined.sent = count if calls is None else calls
    view.fact("sent", f"{examined.sent:,} (billable)")
    view.fact("time", prep_screen.took(time.perf_counter() - started) or "")
    return examined


# ---------------------------------------------------------------------------
# the words of FORMATS
# ---------------------------------------------------------------------------


def _many(number: int, one: str, many: str) -> str:
    return f"{number:,} {one if number == 1 else many}"


def _and(parts: list[str]) -> str:
    if len(parts) <= 1:
        return "".join(parts)
    return ", ".join(parts[:-1]) + " and " + parts[-1]


def _kind_words(kind: str, counts: dict[str, int]) -> str:
    columns = counts.get("columns", 0)
    rows = counts.get("rows", 0)
    if kind == fd.TYPE:
        return (f"the type of {_many(columns, 'column', 'columns')} "
                "(a number against text)")
    if kind == fd.LEADING_ZEROS:
        return f"leading zeros in {_many(rows, 'row', 'rows')}"
    if kind == fd.TRAILING_SPACES:
        return f"spaces at the end in {_many(rows, 'row', 'rows')}"
    if kind == fd.OTHER_VALUES:
        return (f"other values in {_many(columns, 'column', 'columns')} "
                f"({_many(rows, 'row', 'rows')})")
    return (f"values that only one file holds in "
            f"{_many(columns, 'column', 'columns')} "
            f"({_many(rows, 'row', 'rows')})")


def small_words(pair: fd.PairDifference) -> str:
    """The small kinds of a pair: "the type of 1 column (a number against
    text) and leading zeros in 3 rows"."""
    return _and([_kind_words(kind, counts)
                 for kind, counts in pair.small.items()])


def count_words(pair: fd.PairDifference) -> str:
    """What differs in a pair, the kinds that are left first."""
    if pair.status == fd.NOT_READ:
        return f"a way that code could not read ({pair.problem})"
    parts: list[str] = []
    if pair.rows_a != pair.rows_b:
        parts.append(f"the rows ({pair.rows_a:,} against {pair.rows_b:,})")
    if pair.only_in_a:
        parts.append(_many(len(pair.only_in_a), "column", "columns")
                     + f" that only {pair.file_a} holds")
    if pair.only_in_b:
        parts.append(_many(len(pair.only_in_b), "column", "columns")
                     + f" that only {pair.file_b} holds")
    parts += [_kind_words(kind, counts) for kind, counts in pair.left.items()]
    parts += [_kind_words(kind, counts) for kind, counts in pair.small.items()]
    return _and(parts) or "a way that code could not name"


def to_move(pair: fd.PairDifference) -> Path:
    """The file that the recommendation moves: the file that is not the
    .dta of Data/Stata. File A is that .dta when the dataset has one."""
    a_is_stata = (pair.folder_a == "Stata"
                  and pair.path_a.suffix.lower() == ".dta")
    b_is_stata = (pair.folder_b == "Stata"
                  and pair.path_b.suffix.lower() == ".dta")
    if b_is_stata and not a_is_stata:
        return pair.path_a
    return pair.path_b


def pair_line(item: Judged) -> tuple[str, str]:
    """("done" or "flag", the line of one pair in FORMATS)."""
    pair = item.pair
    names = f"{pair.file_a} and {pair.file_b}"
    if item.verdict == NEGLIGIBLE:
        moving = to_move(pair).name
        if item.by == BY_CODE and pair.status == fd.SAME:
            said = f"{names} hold the same values."
        elif item.by == BY_CODE:
            said = f"{names} differ only in {small_words(pair)}."
        else:
            said = f"{names} differ only in {count_words(pair)}."
        return "done", (f"{said} Recommendation: move {moving} to the "
                        "Archive.")
    return "flag", (f"{names} differ in {count_words(pair)}. "
                    "Recommendation: review them.")


def pair_notes(item: Judged) -> list[str]:
    """The dim lines under the line of one pair."""
    notes: list[str] = []
    if item.by == BY_MODEL and item.verdict == NEGLIGIBLE:
        notes.append("Code could not explain each difference. The model "
                     f"judged them negligible: {item.reason}")
    elif item.by == BY_MODEL:
        notes.append(f"The model asks for a review: {item.reason}")
    if item.note:
        notes.append(item.note)
    return notes


def review_item(item: Judged) -> str:
    """The open item of a pair that stays for a review."""
    pair = item.pair
    return (f"{pair.file_a} and {pair.file_b} differ in "
            f"{count_words(pair)}. Review them. Keep the right copy, and "
            "move the other to the Archive of its own folder.")
