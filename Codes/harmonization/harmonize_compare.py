"""The command harmonize-compare: how much of an earlier harmonization a new
year can reuse.

    harmonize-compare "<survey 1 folder>" "<survey 2 folder>"

Added (2026-10-07, harmonize-compare, part A). Owner, 2026-10-06: "i also
want to create a command called harmonize-compare [survey 1] [survey 2]...
lets say we already have harmonization for 2023, and we need to compare the
variable profile, how much we can re-use the harmonization for 2023... the
goal here is to make ahrmonization more efficinet ... it only needs the one
that are not recyclable".

Survey 1 is the reference year: it has a GLD do-file. Survey 2 is the new
year. Each folder can be the survey container, the raw master or a GLD
folder. The command compares the raw variables of the two years
(compare_typology.py), reads the do-file of survey 1 (compare_logic.py) and
gives each GLD variable one class: reuse, reuse_renamed, review, redo or
built_by_code (compare_plan.py). It writes plan.json, comparison.json and
report.md into <Work>/harmonization/reuse of survey 2, and nothing anywhere
else.

The command makes no model call and no network call. It asks nothing. It
reads data rows only to count, and it writes aggregates only. It never
reads the do-file or the harmonized file of survey 2, any Data/Harmonized
file of survey 2, or any Archive subfolder.

A refusal is one line, exit 1, and nothing is written.

CHANGED (2026-10-07, harmonize-compare, part B): the plan names the code
cards (compare_plan._reuse_cards), and the harmonization run builds them
(reuse_cards.py). The fidelity gate reads one more file: the harmonized
file of survey 1, which is the reference result of its own do-file
(compare_gate.py). The page says how many cards code builds, and it names
each variable that the gate refused.

CHANGED (2026-10-09, compare groups): the page puts each agent variable in
one of five groups, by what happened to its source variables (group_of).
Owner, 2026-10-09: "1. Variables that are the same name ... 2. Variables
that changed names ... 3. New and relevant source variables ... 4. Lost
variables and not changed name ... Are we missing anything?", and "i like
that minimalist and colored". The owner approved the layout ("Yes, as
shown"). The groups, the counts and the words come from the plan and the
comparison, never from the words of a name. Code lists each new source
variable with its label, and it never pairs one with a GLD variable. The
plain page and the styled page hold the same words; the styled page adds
the colors, the box and the rules of the plan page and the cards.

CHANGED (2026-10-22, reuse assessment): the default command makes a paid
reuse assessment. The rule "The command makes no model call and no network
call. It asks nothing." is now the rule of --local only. Owner, 2026-10-22,
after the review of the branch: "Yes it should be paid by default... we
have tokens, we dont want to waste time.. also please avoid too much
strictness in the guardrails, if you decide to add them". The default
command builds the local evidence, then asks once ("Type yes to assess
reuse") before one billable assessment agent runs. The screen says what
goes to the model, the request limit and the stops. The command saves
accepted findings and a reuse plan in the target survey's
Work/harmonization/reuse folder. A saved assessment resumes for free. When
an input that the model saw changed, the saved assessment still loads with
a flag, and a new paid assessment is a question (Enter keeps the saved
one).

The normal harmonization command consumes that plan, calculates current-year
results and uses the existing variable cards. One approval accepts the
displayed mapping and result together. No comparison decision approves a
variable.

The --local option keeps the earlier comparison for diagnostics, with no
model request. Neither mode reads the target-year harmonized data or the
target do-file. The reference-year fidelity check can read its completed
output.

CHANGED (2026-10-26, compare readable page): the owner approved two
mockups ("Yes, that looks good. Yes, I approve this mock-up"), from the
TUR 2020 to TUR 2021 page.

* A change of a raw variable shows once. A variable that reads the
  changed column only as a helper (a universe, such as an age limit, or
  a key) stays in its group and gets no review for it. The block
  "shared input changed" at the top names the change once, with the
  variables that use it only as a helper. Owner, 2026-10-26: "age is just
  not the important variable here ... We should just show that for age,
  not for every GLD variable".
* Each new source column shows its label. A free label (the data, the
  label review of prep, a codebook) needs no model call
  (compare_labels.py). For it, the command reads one more file of the new
  year, Work/harmonization-prep/labels/reviewed-labels.json, and the
  codebooks of its raw master. It changes neither. After the paid
  assessment, the row also gives the outcome of the agent in plain words
  and the GLD variables that the column may code, with the flag mark for a
  new opportunity. The page of --local says that the pairing needs the
  agent. Owner, 2026-10-26: "we want to probably run a label and try to
  see whether this new source variable could code a new variable ... And
  then kind of flag that".

CHANGED (2026-10-26, compare layout): the page keeps its words, its order
and its numbers, and it gets white space, bullets and colors. Owner,
2026-10-26: "I want the outputs in the screen to have some white space.
And, you know, if possible, try to add some colors so that we can
distinguish. Easier for us to distinguish and use bullet points or
whatever. ... and add white space and, you know, dashes or whatever."

* A blank line goes between two blocks, and between two items of a list
  when one of the two takes more than one line. The rows of a table of
  one-line rows stay together. The page never prints two blank lines in a
  row.
* Each separate point is a bullet (screen.marks["bullet"]). A point under a
  point, such as the reason under a table row, gets the dash
  (screen.marks["sub"]). The second and later sentences of a check flag are
  points under the flag.
* A wrapped line starts under the first letter of its text.
* The lead word of a line gets the color of its kind: "changed" and "check"
  yellow, "kept" green, "Next" blue. A source column at the start of an
  item is bold, and its secondary detail is dim.
* The plain form has the same lines, with the plain bullet "*".

CHANGED (2026-10-27, from the comparison to the run): the command goes on
to the harmonization run (run with to_run, which main() sets). Owner,
2026-10-26: "running harmonized compare should give me like options to
progress to create a harmonization code for the target survey". His answers
of that day decide the steps:

* After the paid page, the run page of the target shows
  (harmonize.begin_from_compare) in place of the line "Next:". No page
  shows after --local, after Enter at the question of the assessment, or
  after an error.
* A target with no assembled dataset gets harmonization-prep in one go
  before the comparison, through its own entry point with PREP_FLAGS. The
  one question of the paid mode covers the prep and the assessment. Before
  it, PREP_POINTS say what the label step sends, as the consent text of
  prep does, because --profile is the consent of prep to its label
  proposals. The comparison goes on only when the assembled dataset exists
  after the prep.
  The --local mode runs no prep; one line names the prep command.
* The sign-in question comes once, after that question. The prep (a child
  process), the assessment and the run reuse the answer.
"""
from __future__ import annotations

import json
import os
import re
import sys
import textwrap
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import compare_inventory as inventory  # noqa: E402
import compare_plan  # noqa: E402
import compare_typology as typology  # noqa: E402
import plan_page  # noqa: E402

theme = plan_page.theme

USAGE = 'harmonize-compare "<survey 1 folder>" "<survey 2 folder>"'

ASSESSMENT_ROUTES = {
    "reuse": "Reuse unchanged",
    "reuse_renamed": "Reuse with renamed sources",
    "reuse_recoded": "Reuse with response-code changes",
    "fill": "Sources found; revise the construction",
    "find_fill": "Find sources, then construct",
    "unresolved": "Needs investigation",
    "unavailable": "No usable source identified",
}


def check(first: str, second: str) -> tuple[inventory.Survey, inventory.Survey]:
    """The two surveys, or a CompareError with the one-line refusal."""
    surveys = []
    for folder in (first, second):
        survey = inventory.resolve_survey(folder)
        if survey is None:
            raise inventory.CompareError(f"{folder} is not a GLD survey folder.")
        surveys.append(survey)
    reference, new = surveys
    if (reference.country, reference.survey.casefold()) != \
            (new.country, new.survey.casefold()):
        raise inventory.CompareError(
            f"{reference.kind} and {new.kind} are not the same survey. "
            "Compare two years of one survey.")
    if reference.year == new.year:
        raise inventory.CompareError(
            f"Both folders are {new.label}. Give two different years.")
    return reference, new


def _safe_folder(new: inventory.Survey) -> Path:
    folder = compare_plan.reuse_folder(new)
    try:
        folder.resolve(strict=False).relative_to(new.container.resolve())
    except ValueError:
        raise inventory.CompareError(
            f"The reuse folder of {new.label} is outside the survey folder."
        ) from None
    return folder


# ---------------------------------------------------------------------------
# the groups of the page
# ---------------------------------------------------------------------------

# CHANGED (2026-10-09, compare groups): the five groups of the page. The
# owner approved the layout on 2026-10-09 ("Yes, as shown").
SAME, CHANGED, RENAMED, NO_SOURCE, LOST = 1, 2, 3, 4, 5
GROUP_ORDER = (SAME, CHANGED, RENAMED, NO_SOURCE, LOST)
# The reasons of a change in the content of a source variable that a block
# reads: the change codes, and the literal-code tests of the logic.
CHANGED_CODES = frozenset({"C1", "C2", "C3", "C4", "C5", "L1", "L2"})
# The reasons that the cell "coded in" of group 4 already says.
NO_SOURCE_CODES = frozenset({"X1", "X3"})
NEW_QUESTION = "the name now holds a new question"


def group_of(entry: dict[str, Any]) -> int:
    """The group of one agent variable of the plan: the group of its most
    serious source input. Lost (an input with match DR, or NS) comes before
    renamed (SR), renamed before changed content (an input with change
    codes, or a reason with a change code or a literal-code test), and
    changed content before the same source (SS). A variable with no source
    input in the reference is group 4.

    The plan gives no reason for a change code of a context input (a sort
    or group key), so the rule also reads the change codes of each input.
    Such a variable keeps its class, but its source content changed.

    CHANGED (2026-10-26, compare readable page): the change codes of a
    helper input (main false: a universe, such as an age limit, or a
    key) do not count. The block "shared input changed" shows that change
    once (compare_plan.shared_changes). An input with no "main" is a main
    source, as before."""
    inputs = entry.get("inputs") or []
    matches = {item.get("match") for item in inputs}
    if matches & {"DR", "NS"}:
        return LOST
    if "SR" in matches or entry.get("renames"):
        return RENAMED
    if any(item.get("changes") and item.get("main", True) for item in inputs) \
            or any(item["code"] in CHANGED_CODES
                   for item in entry.get("reasons") or []):
        return CHANGED
    return SAME if inputs else NO_SOURCE


def coded(entry: dict[str, Any]) -> tuple[bool, str]:
    """The cell "coded in" of a group-4 variable: (True, "no source
    variable") when the reference block codes it, or (False, the reason)
    when the reference leaves it missing (X3) or has no block (X1)."""
    codes = {item["code"] for item in entry.get("reasons") or []}
    if "X1" in codes:
        return False, "no block"
    if "X3" in codes:
        return False, "left missing"
    return True, "no source variable"


def groups(result: compare_plan.Result) -> dict[int, list[dict[str, Any]]]:
    """Each agent variable once, in plan order. Group 4 lists the coded
    variables first. The variables that code builds in every run are in no
    group."""
    held: dict[int, list[dict[str, Any]]] = {number: [] for number in GROUP_ORDER}
    for entry in result.variables:
        if entry["class"] != "built_by_code":
            held[group_of(entry)].append(entry)
    held[NO_SOURCE].sort(key=lambda entry: not coded(entry)[0])
    return held


def next_step(entry: dict[str, Any]) -> str:
    """The column "next": the plan outcome of the variable."""
    if entry["class"] in ("review", "redo"):
        return entry["class"]
    return "code card" if entry["card"]["source"] == "code" else "agent"


NEXT_COLORS = {"code card": "g", "review": "y", "redo": "r"}


def _natural(name: str) -> list:
    return [int(part) if part.isdigit() else part.casefold()
            for part in re.split(r"(\d+)", name)]


_STEM = re.compile(r"^(?P<stem>.+_)(?P<number>\d+)$")


def name_list(names: Iterable[str], *, sort: bool = False,
              last_and: bool = False) -> str:
    """The names of one cell, each once. Three or more names whose short
    codes share one stem (G3_1_Methods_used, G3_2_Methods_used, ...) show as
    their codes at the place of the first one, and a run of three or more
    numbers shows as "G3_1 to G3_11". Other names show in full."""
    seen: list[str] = []
    for name in names:
        if name and name not in seen:
            seen.append(name)
    if sort:
        seen.sort(key=_natural)
    families: dict[str, list[tuple[int, str, str]]] = {}
    for name in seen:
        code = compare_plan.short(name)
        match = _STEM.match(code)
        if match:
            families.setdefault(match.group("stem"), []).append(
                (int(match.group("number")), code, name))
    pieces_of: dict[str, list[str]] = {}
    for members in families.values():
        codes = [code for _, code, _ in members]
        if len(members) < 3 or len(set(codes)) != len(codes):
            continue
        runs: list[list[tuple[int, str, str]]] = []
        for member in sorted(members):
            if runs and member[0] == runs[-1][-1][0] + 1:
                runs[-1].append(member)
            else:
                runs.append([member])
        pieces: list[str] = []
        for run in runs:
            if len(run) >= 3:
                pieces.append(f"{run[0][1]} to {run[-1][1]}")
            else:
                pieces.extend(code for _, code, _ in run)
        pieces_of[members[0][2]] = pieces
        for _, _, name in members[1:]:
            pieces_of[name] = []
    parts: list[str] = []
    for name in seen:
        parts.extend(pieces_of.get(name, [name]))
    if last_and and len(parts) > 1:
        return ", ".join(parts[:-1]) + " and " + parts[-1]
    return ", ".join(parts)


def source_text(entry: dict[str, Any]) -> str:
    """The source cell of groups 1 and 2: the inputs in plan order, then
    the inputs that reach the block through a helper.

    CHANGED (2026-10-26, compare readable page): an input that is only a
    helper (main false) shows after "helpers" too. A row whose inputs are
    all only helpers says "helpers" before them, so the cell does not look
    like a main source."""
    inputs = entry.get("inputs") or []
    kept = [item for item in inputs if item.get("main", True)]
    only = [item["name"] for item in inputs if not item.get("main", True)]
    main = [item["name"] for item in kept if item.get("role") != "helper"]
    helpers = [item["name"] for item in kept if item.get("role") == "helper"] + only
    if main and helpers:
        return (name_list(main) + "; helpers "
                + name_list(helpers, last_and=True))
    if only and not main:
        return "helpers " + name_list(helpers, last_and=True)
    return name_list(main or helpers)


def _plain_reason(item: dict[str, Any]) -> str:
    """A reason of the plan as the end of a line that starts with "check:"
    or "changed:". The first word of a fixed sentence of the plan (The,
    Its, It) becomes small. A change code of an input reads
    "<code>: <finding>", and the finding is a fixed sentence too, so its
    first letter becomes small. A name keeps its case."""
    text = item["text"]
    prefix = compare_plan.short(item.get("input") or "") + ": "
    if item.get("input") and text.startswith(prefix):
        rest = text[len(prefix):]
        return prefix + rest[:1].lower() + rest[1:]
    first, _, rest = text.partition(" ")
    if first in ("The", "Its", "It"):
        return first.lower() + (" " + rest if rest else "")
    return text


def reason_line(entry: dict[str, Any], group: int) -> str | None:
    """The one reason line of a review or redo row: "changed: ..." in group
    2 and "check: ..." elsewhere, from the first reason of the plan that the
    row does not already say. Group 5 says its reason in its columns.

    CHANGED (2026-10-26, compare readable page): when the source cell of
    the row names one input only, and the reason is about that input, the
    line leaves out the name ("changed: the mean moved from 43.69 to 35.48
    (SMD 0.405)"), as the approved mockup shows. With two or more inputs
    the name stays, so the reader knows which input changed."""
    if entry["class"] not in ("review", "redo") or group == LOST:
        return None
    shown = {item["name"] for item in entry.get("inputs") or []}
    for item in entry.get("reasons") or []:
        code = item["code"]
        if group == CHANGED and code not in CHANGED_CODES:
            continue
        if group == RENAMED and code == "SR":
            continue
        if group == NO_SOURCE and code in NO_SOURCE_CODES:
            continue
        word = "changed" if group == CHANGED else "check"
        text = _plain_reason(item)
        prefix = compare_plan.short(item.get("input") or "") + ": "
        if group == CHANGED and item.get("input") and shown == {item["input"]} \
                and text.startswith(prefix):
            text = text[len(prefix):]
        return f"{word}: {text}"
    return None


def answer_lines(result: compare_plan.Result) -> list[str]:
    """The answer of the page in two lines. The report keeps its own
    headline (compare_plan.headline)."""
    counts = result.counts()
    reusable = counts["reuse"] + counts["reuse_renamed"]
    agents = reusable + counts["review"] + counts["redo"]
    first = (f"{result.new.label} can reuse {reusable} of the {agents} agent "
             f"variables of {result.reference.label}.")
    by_code, by_agent = counts["card_by_code"], counts["card_by_agent"]
    parts = []
    if counts["review"]:
        parts.append(f"{counts['review']} to review")
    if counts["redo"]:
        parts.append(f"{counts['redo']} from zero")
    second = f"Code builds {by_code} card{'s' if by_code != 1 else ''}. "
    if not by_agent:
        second += "The agents write no card."
    else:
        second += (f"The agents write {by_agent}"
                   + (": " + ", ".join(parts) if parts else "") + ".")
    return [first, second]


def _unused(result: compare_plan.Result) -> str | None:
    """The source variables that no reference block reads: the dropped ones
    and the flagged ones (report section 4.2)."""
    records = result.comparison.records
    gone = sum(1 for record in records
               if record.match == "DR" and not record.used_by)
    changed = sum(1 for record in records
                  if record.match in ("SS", "SR", "NS") and record.changes
                  and not record.used_by)
    year = result.reference.year
    if gone and changed:
        return (f"{gone} other source variable{'s are' if gone != 1 else ' is'} "
                f"gone and {changed} changed, but no {year} block reads them.")
    if gone:
        return (f"{gone} other source variable{'s are' if gone != 1 else ' is'} "
                f"gone, but no {year} block reads {'them' if gone != 1 else 'it'}.")
    if changed:
        return (f"{changed} other source variable{'s' if changed != 1 else ''} "
                f"changed, but no {year} block reads "
                f"{'them' if changed != 1 else 'it'}.")
    return None


def check_flags(result: compare_plan.Result) -> list[list[str]]:
    """The flags of the section "check before you run", each as its
    paragraphs, from the facts of this run. The first paragraph is the
    flag. Each other paragraph is a point under it.

    CHANGED (2026-10-26, compare layout): the second sentence of a flag is
    its own paragraph, so the page shows it as a point under the flag. The
    words and the order do not change. Owner, 2026-10-26: "use bullet
    points or whatever ... just to make distinctions across different
    points"."""
    ref, new = result.reference, result.new
    flags: list[list[str]] = []
    for note in result.assembly:
        reads = typology._code_list(note["reads"])
        flags.append([f"Line {note['line']} of the {ref.year} do-file reads "
                      f"{reads}, and {new.label} has no {reads}.",
                      f"Check the assembly of {new.label}."])
    held = result.questionnaires
    if held.get("same_as"):
        years = typology._code_list(held["same_as"])
        if held.get("files", 0) == 1:
            flags.append([f"{new.label} holds the same questionnaire file as "
                          f"{years}.", "It may be an old copy, so the command "
                          "does not use it as evidence."])
        else:
            flags.append([f"{new.label} holds the same questionnaire files as "
                          f"{years}.", "They may be old copies, so the command "
                          "does not use them as evidence."])
    gate = result.gate or {}
    if gate.get("problem"):
        flags.append([f"The fidelity gate cannot run: {gate['problem']}",
                      "Each reusable variable goes to its agent."])
    elif gate.get("older"):
        checked = [entry["card"]["gate"] for entry in result.variables
                   if entry["card"]["source"] == "code"
                   and entry["card"].get("gate")]
        text = (f"The {ref.label} harmonized file is older than its do-file.")
        if checked:
            low = min(checked, key=lambda item: (item.get("share", 0.0),
                                                 item.get("agree", 0)))
            whole = all(item.get("agree") == item.get("rows") for item in checked)
            point = (f"The code cards still matched "
                     f"{'' if whole else 'at least '}{low.get('agree', 0):,} of "
                     f"{low.get('rows', 0):,} rows.")
        else:
            point = "The gate still decides."
        flags.append([text, point])
    refused = list(gate.get("refused") or [])
    if refused:
        many = len(refused) != 1
        flags.append([f"The fidelity gate refused the code card"
                      f"{'s' if many else ''} of {typology._code_list(refused)}, "
                      f"so {'their agents write them' if many else 'its agent writes it'}.",
                      f"The report gives the reason{'s' if many else ''}."])
    labels = [record.name for record in result.comparison.records
              if record.label_changed()]
    unused = _unused(result)
    if labels:
        count = len(labels)
        paragraphs = [f"{count} label{'s' if count != 1 else ''} changed "
                      f"{'their' if count != 1 else 'its'} words: "
                      + ", ".join(labels) + "."]
        if unused:
            paragraphs.append(unused)
        flags.append(paragraphs)
    elif unused:
        flags.append([unused])
    flags.append([f"Reuse copies the {ref.year} choices, faults included."])
    return flags


# ---------------------------------------------------------------------------
# the lines of the page
# ---------------------------------------------------------------------------

LINE_LIMIT = plan_page.LINE_LIMIT
INDENT = 9
PROSE = 80
MARK = 6
NAME_WIDTH = max(18, max(len(variable) for variable, _
                         in compare_plan.agent_variables()) + 2)
SOURCE_WIDTH = 41
PLAIN_MARKS = {"done": "ok", "flag": "flag"}
MARK_COLORS = {"done": "g", "flag": "y"}
# Added (2026-10-26, compare layout): the colors of the lead word of a line
# (theme.py roles). "changed" and "check" are yellow (a changed item, a
# flag), "kept" is green (a reused input), and "Next" is blue (structure).
# The bullet is blue and the dash is dim. The outcome of a new source column
# is a blue tag word, but a new opportunity and an unresolved column are
# yellow, because they ask the person to look.
TAG_COLORS = {"changed": "y", "check": "y", "kept": "g", "Next": "c"}
OUTCOME_COLORS = {"new opportunity": "y", "unresolved": "y"}
BULLET_COLOR = "c"
SUB_COLOR = "dim"

Segment = tuple[str, "str | None"]


def _wrap(text: str, width: int, hard: int) -> list[str]:
    """Wrap at words. A word longer than ``hard`` breaks, so no line passes
    the line limit; a word up to ``hard`` stays whole."""
    words: list[str] = []
    for word in str(text).split():
        while len(word) > hard > 0:
            words.append(word[:hard])
            word = word[hard:]
        words.append(word)
    return textwrap.wrap(" ".join(words), max(width, 1), break_long_words=False,
                         break_on_hyphens=False) or [""]


def _wrap_segments(segments: Sequence[Segment], width: int,
                   hard: int) -> list[list[Segment]]:
    """Wrap colored text at words, as _wrap does, and keep the color of
    each character (Added 2026-10-26, compare layout). Each line is a list
    of segments. An empty text gives one empty line ([])."""
    text = "".join(str(piece) for piece, _ in segments)
    tints: list[str | None] = []
    for piece, color in segments:
        tints.extend([color] * len(str(piece)))
    spans: list[tuple[int, int]] = []
    for match in re.finditer(r"\S+", text):
        start, end = match.span()
        while end - start > hard > 0:
            spans.append((start, start + hard))
            start += hard
        spans.append((start, end))
    flat = " ".join(text[start:end] for start, end in spans)
    # The space between two words keeps the color of the space that it
    # stands for, so "code card" in green stays one colored run.
    flat_tints: list[str | None] = []
    for index, (start, end) in enumerate(spans):
        if index:
            before = spans[index - 1][1]
            flat_tints.append(tints[before] if before < start else tints[before - 1])
        flat_tints.extend(tints[start:end])
    lines: list[list[Segment]] = []
    at = 0
    for piece in _wrap(flat, width, hard):
        if not piece:
            lines.append([])
            continue
        start = flat.index(piece, at)
        lines.append(_runs(piece, flat_tints[start:start + len(piece)]))
        at = start + len(piece)
    return lines or [[]]


def _runs(text: str, tints: Sequence[str | None]) -> list[Segment]:
    """The characters of one line as segments of one color each."""
    runs: list[Segment] = []
    for char, tint in zip(text, tints):
        if runs and runs[-1][1] == tint:
            runs[-1] = (runs[-1][0] + char, tint)
        else:
            runs.append((char, tint))
    return runs


def _width(segments: Sequence[Segment]) -> int:
    return sum(len(piece) for piece, _ in segments)


def _cell_segments(text: Any, color: str | None) -> list[Segment]:
    """The segments of one cell: a list of segments as it is, or a text in
    one color."""
    if isinstance(text, list):
        return list(text)
    return _painted(str(text), color)


def _row(cells: Sequence[tuple[Any, str | None]], starts: Sequence[int],
         widths: Sequence[int]) -> list[list[Segment]]:
    """The lines of one table row. Each cell wraps at words under its
    column. When a line of a cell is too long for its column, the next
    cells start on the line after that cell.

    CHANGED (2026-10-26, compare layout): a cell can be a list of segments
    in place of a text, so one cell can hold two colors (a bold name and a
    dim note). The wrap is the same."""
    pieces = [_wrap_segments(_cell_segments(text, color), widths[i],
                             LINE_LIMIT - starts[i])
              for i, (text, color) in enumerate(cells)]
    lengths = [[_width(line) for line in held] for held in pieces]
    offsets = [0]
    for i in range(1, len(cells)):
        room = starts[i] - starts[i - 1] - 1
        over = any(length > room for length in lengths[i - 1])
        offsets.append(offsets[-1] + (len(pieces[i - 1]) if over else 0))
    total = max(offset + len(held) for offset, held in zip(offsets, pieces))
    lines: list[list[Segment]] = []
    for k in range(total):
        segments: list[Segment] = []
        column = 0
        for i in range(len(cells)):
            j = k - offsets[i]
            if not 0 <= j < len(pieces[i]) or not pieces[i][j]:
                continue
            segments.append((" " * max(starts[i] - column, 1 if column else 0),
                             None))
            segments.extend(pieces[i][j])
            column = max(starts[i], column) + lengths[i][j]
        lines.append(segments)
    return lines


def _painted(text: str, color: str | None) -> list[Segment]:
    """One cell piece. The colors "mark g" and "mark r" paint only the
    first character, the check mark or the cross."""
    if color and color.startswith("mark "):
        return [(text[:1], color[5:]), (text[1:], None)]
    return [(text, color)]


def _tagged(text: str) -> list[Segment]:
    """A line with a lead word, such as "changed: ..." or "Next: ...": the
    lead word gets its color (TAG_COLORS), and the rest stays plain (Added
    2026-10-26, compare layout)."""
    word, colon, rest = text.partition(":")
    if colon and word in TAG_COLORS:
        return [(word, TAG_COLORS[word]), (colon + rest, None)]
    return [(text, None)]


def _label_segments(text: str) -> list[Segment]:
    """A label cell: the quoted label, and its source in parentheses in
    dim (Added 2026-10-26, compare layout)."""
    if text.startswith('"') and text.endswith(")") and '" (' in text:
        cut = text.rindex('" (') + 1
        return [(text[:cut], None), (text[cut:], "dim")]
    return [(text, None)]


def _outcome_segments(text: str) -> list[Segment]:
    """The outcome line of a new source column: the outcome word gets its
    color, a blue tag word by default (Added 2026-10-26, compare layout)."""
    for word in OUTCOMES.values():
        if text.startswith(word):
            return [(word, OUTCOME_COLORS.get(word, "c")), (text[len(word):], None)]
    return [(text, None)]


_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")


def _sentences(text: str) -> list[str]:
    """The sentences of a text of the model, each once: a split after ".",
    "!" or "?" before a capital letter (Added 2026-10-26, compare layout).
    The words do not change. An empty text has no sentence, so the page
    prints no empty bullet."""
    return [part for part in _SENTENCE_END.split(" ".join(str(text).split()))
            if part]


class _Page:
    """The output of the page through the screen of the plan page.

    Each line is built from segments of text and color. The plain line and
    the styled line hold the same words; the styled line adds colors.
    The plain form on a stream (a pipe, a file, the mailbox console.log)
    stamps the clock time on the title and on the first answer line, as the
    approved screen shows. The lines of ``say`` and the styled lines have no
    clock time."""

    def __init__(self, screen: plan_page.Screen) -> None:
        self.screen = screen
        self.styled = screen.styled
        self.stamp = screen.stamp
        screen.stamp = False
        # The check mark and the cross of group 4. The styled page takes
        # them from the glyph set of the console, as the cards do, so the
        # older Windows console gets its own two characters.
        self.yes = screen.marks["done"] if self.styled else "✓"
        self.no = screen.marks["fail"] if self.styled else "✗"
        # Added (2026-10-26, compare readable page): the flag of a new
        # opportunity among the new source columns.
        self.flag = screen.marks["flag"] if self.styled else "⚑"
        # Added (2026-10-26, compare layout): the bullet of a point and the
        # dash of a point under a point, from the glyph set of the screen
        # ("*" and "-" in the plain form).
        self.bullet = screen.marks["bullet"]
        self.sub = screen.marks["sub"]
        # True after a blank line, so the page never prints two in a row.
        self._blank = False

    def put(self, segments: Sequence[Segment] = (), *, stamp: bool = False) -> None:
        if self.styled:
            text = "".join(self.screen.c(color, piece) if color else piece
                           for piece, color in segments)
        else:
            text = "".join(piece for piece, _ in segments)
        if stamp and self.stamp:
            clock = getattr(self.screen, "_clock", None)
            moment = clock() if clock else ""
            body = text[INDENT:] if text.startswith(" " * INDENT) else text
            text = f"{moment} {body}" if moment else text
        self._blank = not text.strip()
        self.screen.emit(self._encodable(text))

    def _encodable(self, text: str) -> str:
        """A stream that cannot write a character (a Windows pipe in a code
        page) gets "?" for it. Screen.emit drops a line that fails."""
        if getattr(self.screen, "_say", None) is not None:
            return text
        encoding = getattr(self.screen.stream, "encoding", None)
        if not encoding:
            return text
        try:
            text.encode(encoding)
        except UnicodeEncodeError:
            return text.encode(encoding, "replace").decode(encoding)
        except LookupError:
            pass
        return text

    def blank(self) -> None:
        """One blank line. CHANGED (2026-10-26, compare layout): a blank
        line after a blank line is not printed."""
        if self._blank:
            return
        self._blank = True
        self.screen.emit("")

    def title(self, title: str) -> None:
        self.blank()
        if self.styled:
            self._blank = False
            self.screen.emit(theme.box(title))
        else:
            self.put([(theme.plain_box(title), None)], stamp=True)

    def rule(self, title: str) -> None:
        self.blank()
        self._blank = False
        self.screen.emit(theme.rule(title) if self.styled
                         else theme.plain_rule(title))

    def group_rule(self, number: int, title: str, count: int) -> None:
        head = f"{number}. {title}"
        tail = f"{count} variable{'s' if count != 1 else ''}"
        dashes = max(4, theme.WIDTH - len(head) - len(tail) - 5)
        self.blank()
        if self.styled:
            line = "─"
            self.put([("── ", "c"), (head, "b"), (" " + line * dashes, "c"),
                      (" " + tail, None)])
        else:
            self.put([(f"-- {head} " + "-" * dashes + f" {tail}", None)])

    def lines(self, held: Sequence[Sequence[Segment]], *,
              stamp: bool = False) -> None:
        for index, segments in enumerate(held):
            self.put(segments, stamp=stamp and index == 0)

    def items(self, items: Sequence[Sequence[Sequence[Segment]]], *,
              stamp: bool = False) -> None:
        """The items of one list, each as its lines (Added 2026-10-26,
        compare layout). One blank line goes between two items when one of
        the two takes more than one line. The rows of a table of one-line
        rows stay together. ``stamp`` stamps the first line."""
        previous = None
        for item in items:
            if previous is not None and (len(previous) > 1 or len(item) > 1):
                self.blank()
            self.lines(item, stamp=stamp and previous is None)
            previous = item

    def text_lines(self, segments: Sequence[Segment], column: int, *,
                   right: int = PROSE) -> list[list[Segment]]:
        """A text that starts at ``column``. A wrapped line starts there
        too, and no line passes ``right``."""
        return [[(" " * column, None)] + line
                for line in _wrap_segments(segments, right - column,
                                           LINE_LIMIT - column)]

    def point_lines(self, segments: Sequence[Segment], column: int, *,
                    glyph: str | None = None, color: str | None = None,
                    right: int = PROSE) -> list[list[Segment]]:
        """One point: the glyph at ``column`` (the bullet by default), then
        the text. A wrapped line starts under the first letter of the text,
        never at the left edge (Added 2026-10-26, compare layout)."""
        glyph = self.bullet if glyph is None else glyph
        color = BULLET_COLOR if color is None else color
        start = column + len(glyph) + 1
        lines = []
        for index, line in enumerate(_wrap_segments(segments, right - start,
                                                    LINE_LIMIT - start)):
            head = ([(" " * column, None), (glyph, color), (" ", None)]
                    if index == 0 else [(" " * start, None)])
            lines.append(head + line)
        return lines

    def sub_lines(self, segments: Sequence[Segment], column: int, *,
                  right: int = LINE_LIMIT) -> list[list[Segment]]:
        """A point under a point: the dash at ``column``, then the text."""
        return self.point_lines(segments, column, glyph=self.sub,
                                color=SUB_COLOR, right=right)

    def flag_lines(self, segments: Sequence[Segment], column: int
                   ) -> list[list[Segment]]:
        """A point under a row with the flag mark in place of the dash, in
        yellow (Added 2026-10-26, compare readable page)."""
        return self.point_lines(segments, column, glyph=self.flag, color="y",
                                right=LINE_LIMIT)

    def prose(self, text: Any, *, indent: int = INDENT, stamp: bool = False,
              color: str | None = None) -> None:
        """A paragraph at ``indent``. CHANGED (2026-10-26, compare layout):
        ``text`` can be a list of segments, so one word can take a color."""
        segments = list(text) if isinstance(text, list) else [(text, color)]
        self.lines(self.text_lines(segments, indent), stamp=stamp)

    def mark_lines(self, kind: str, head: Sequence[Sequence[Segment]],
                   points: Sequence[Sequence[Segment]] = ()
                   ) -> list[list[Segment]]:
        """One status item: the mark word (ok, flag) in the first column,
        then its text. Each part of ``head`` starts a new line under the
        text. Each part of ``points`` is a point under it, with the dash
        (CHANGED 2026-10-26, compare layout: this was ``mark``, which gave
        each paragraph its own line and no dash)."""
        word = PLAIN_MARKS[kind]
        lines: list[list[Segment]] = []
        for part in head:
            lines.extend(self.text_lines(part, MARK))
        for part in points:
            lines.extend(self.sub_lines(part, MARK, right=PROSE))
        lines[0] = ([(word, MARK_COLORS[kind]), (" " * (MARK - len(word)), None)]
                    + lines[0][1:])
        return lines

    def row_lines(self, cells: Sequence[tuple[Any, str | None]],
                  starts: Sequence[int]) -> list[list[Segment]]:
        widths = [(starts[i + 1] - starts[i] - 2) if i + 1 < len(starts)
                  else LINE_LIMIT - starts[i] for i in range(len(starts))]
        return _row(cells, starts, widths)

    def table(self, cells: Sequence[tuple[Any, str | None]],
              starts: Sequence[int]) -> None:
        self.lines(self.row_lines(cells, starts))


def _starts(*widths: int) -> list[int]:
    held = [INDENT]
    for width in widths:
        held.append(held[-1] + width)
    return held


def _header(page: _Page, names: Sequence[str], starts: Sequence[int]) -> None:
    page.table([(name, "dim") for name in names], starts)


def _name_cell(entry: dict[str, Any]) -> tuple[str, str]:
    return entry["variable"], "c"


def _next_cell(entry: dict[str, Any]) -> tuple[str, str | None]:
    step = next_step(entry)
    return step, NEXT_COLORS.get(step)


def _under(page: _Page, item: list[list[Segment]], text: str | None,
           column: int) -> list[list[Segment]]:
    """The lines of one row with its reason or its kept inputs under the
    second column, as a point with the dash (Added 2026-10-26, compare
    layout)."""
    if text:
        item = item + page.sub_lines(_tagged(text), column)
    return item


def _same_or_changed(page: _Page, rows: list[dict[str, Any]], group: int) -> None:
    """CHANGED (2026-10-26, compare layout): the reason of a row is a point
    under it, with the dash, and a row of more than one line has a blank
    line before and after it."""
    starts = _starts(NAME_WIDTH, SOURCE_WIDTH)
    _header(page, ("GLD variable", "source variable", "next"), starts)
    if not rows:
        page.prose("none")
    page.items([_under(page, page.row_lines([_name_cell(entry),
                                             (source_text(entry), None),
                                             _next_cell(entry)], starts),
                       reason_line(entry, group), starts[1])
                for entry in rows])


def _renamed(page: _Page, rows: list[dict[str, Any]],
             result: compare_plan.Result) -> None:
    ref, new = result.reference.label, result.new.label
    one, two = f"name in {ref}", f"name in {new}"
    starts = _starts(NAME_WIDTH, max(23, len(one) + 3), max(23, len(two) + 3))
    _header(page, ("GLD variable", one, two, "next"), starts)
    if not rows:
        page.prose("none")
    items = []
    for entry in rows:
        pairs: list[tuple[str, str]] = []
        for item in entry.get("renames") or []:
            pair = (item["from"], item["to"])
            if pair not in pairs:
                pairs.append(pair)
        held: list[list[Segment]] = []
        for index, (before, after) in enumerate(pairs or [("", "")]):
            if index == 0:
                held += page.row_lines([_name_cell(entry), (before, None),
                                        (after, None), _next_cell(entry)], starts)
            else:
                held += page.row_lines([("", None), (before, None), (after, None),
                                        ("", None)], starts)
        items.append(_under(page, held, reason_line(entry, RENAMED), starts[1]))
    page.items(items)


def _quoted(text: str, note: str = "") -> str:
    """A label in quotes, with its source in parentheses when it has one."""
    return f"\"{text}\"" + (f" ({note})" if note else "")


def _label_text(label: Any) -> str:
    """The label cell of a new source column: a compare_labels.Label, or
    "no label"."""
    return "no label" if label is None else _quoted(label.text, label.note())


def _no_source(page: _Page, rows: list[dict[str, Any]],
               result: compare_plan.Result) -> None:
    ref, new = result.reference.label, result.new.label
    one, two = f"coded in {ref}", f"source in {new}"
    starts = _starts(NAME_WIDTH, max(27, len(one) + 3), max(21, len(two) + 3))
    _header(page, ("GLD variable", one, two, "next"), starts)
    if not rows:
        page.prose("none")
    items = []
    for entry in rows:
        done, text = coded(entry)
        items.append(_under(page, page.row_lines(
            [_name_cell(entry), (f"{page.yes if done else page.no} {text}",
                                 "mark g" if done else "mark r"),
             ("-", None), _next_cell(entry)], starts),
            reason_line(entry, NO_SOURCE), starts[1]))
    page.items(items)
    added = [record for record in result.comparison.records
             if record.match == "NN" and record.new is not None]
    # CHANGED (2026-10-26, compare layout): the list of new source variables
    # is its own block, after a blank line, with its label line in blue. The
    # name of a new column is bold, and the source of its label is dim. The
    # note after the list follows a blank line.
    page.blank()
    label_line = (f"New source variables in {new}:", "c")
    if not added:
        page.prose([label_line, (" none. A new one shows here with its label, "
                                 "and the agents read it in the find.", None)])
        return
    page.prose([label_line])
    longest = max(len(record.new.name) for record in added)
    width = max(NAME_WIDTH, min(longest + 2, 34))
    # CHANGED (2026-10-26, compare readable page): the free label of the
    # data, of the label review of prep or of a codebook, with its source
    # (compare_plan.new_labels). "no label" stays only when no source has
    # one. This page is the page of --local, which runs no agent, so the
    # last line says that the pairing needs the agent.
    labels = compare_plan.new_labels(result)
    page.items([page.row_lines(
        [([(record.new.name, "b")], None),
         (_label_segments(_label_text(labels.get((record.new.file(), record.new.name)))),
          None)], _starts(width)) for record in added])
    page.blank()
    page.prose("Pairing a new column with a GLD variable needs the reuse agent, "
               "and --local does not run it. The find still reads every new column.")


def helper_sentence(item: dict[str, Any]) -> str:
    """The line under a shared input change: who uses the input only as a
    helper. Up to three names show in full; more show as a count and three
    examples."""
    names = list(item["helper"])
    role = "only as a helper (a universe, such as an age limit, or a key)"
    if len(names) == 1:
        return f"{names[0]} uses it {role}."
    if len(names) <= 3:
        return f"{name_list(names, last_and=True)} use it {role}."
    return (f"{len(names)} variables use it {role}, for example "
            f"{name_list(names[:3], last_and=True)}.")


def _shared(page: _Page, result: compare_plan.Result) -> None:
    """The block "shared input changed": each changed input that some
    variables use only as a helper, once (Added 2026-10-26, compare
    readable page). Owner, 2026-10-26: "age is just not the important
    variable here ... We should just show that for age, not for every GLD
    variable". The owner approved the mockup ("Yes, I approve this
    mock-up"). A page with no such change has no block."""
    items = compare_plan.shared_changes(result)
    if not items:
        return
    page.rule("shared input changed")
    # CHANGED (2026-10-26, compare layout): the name of the column is bold,
    # and the variables whose main source it is are dim, in parentheses. The
    # change is a bullet beside the name, and the helper sentence is a dim
    # point under it. A blank line goes between two columns. The owner asked
    # for this layout of the block on 2026-10-26.
    starts = _starts(NAME_WIDTH)
    held = []
    for item in items:
        name: list[Segment] = [(compare_plan.short(item["name"]), "b")]
        if item["main"]:
            name.append((f" ({name_list(item['main'])})", "dim"))
        text = item["text"]
        point = page.point_lines([(text[:1].lower() + text[1:], None)], starts[1],
                                 right=LINE_LIMIT)
        helper = page.sub_lines([(helper_sentence(item), "dim")],
                                starts[1] + len(page.bullet) + 1)
        held.append(_beside(page, name, starts[1], point) + helper)
    page.items(held)


def _beside(page: _Page, name: list[Segment], column: int,
            lines: list[list[Segment]]) -> list[list[Segment]]:
    """The name at the indent of the page and ``lines`` from ``column``.
    The name shares the first line when it fits before ``column``. A longer
    name takes its own lines first (Added 2026-10-26, compare layout)."""
    head = page.text_lines(name, INDENT, right=LINE_LIMIT)
    width = _width(head[0]) - INDENT
    if len(head) > 1 or width > column - INDENT - 1:
        return head + lines
    first = lines[0][1:]
    return [head[0] + [(" " * (column - INDENT - width), None)] + first] + lines[1:]


def _lost(page: _Page, rows: list[dict[str, Any]],
          result: compare_plan.Result) -> None:
    ref, new = result.reference.label, result.new.label
    one = f"source in {ref} that {new} does not have"
    starts = _starts(NAME_WIDTH, max(49, len(one) + 3))
    _header(page, ("GLD variable", one, "next"), starts)
    if not rows:
        page.prose("none")
    items = []
    for entry in rows:
        inputs = entry.get("inputs") or []
        dropped = [item["name"] for item in inputs if item.get("match") == "DR"]
        reused = []
        for item in inputs:
            if item.get("match") == "NS" and item["name"] not in reused:
                reused.append(item["name"])
        text = ", ".join(part for part in (
            name_list(dropped, sort=True),
            ", ".join(f"{name} ({NEW_QUESTION})" for name in reused)) if part)
        kept = [item["name"] for item in inputs
                if item.get("match") not in ("DR", "NS")]
        items.append(_under(page, page.row_lines(
            [_name_cell(entry), (text, None), _next_cell(entry)], starts),
            "kept: " + name_list(kept) if kept else None, starts[1]))
    page.items(items)


GROUP_TITLES = {
    SAME: "same source name",
    CHANGED: "same source name, changed content",
    RENAMED: "changed source name",
    LOST: "lost source",
}


def show(screen: plan_page.Screen, result: compare_plan.Result,
         folder: Path, kept: str | None = None) -> None:
    """The page of --local.

    CHANGED (2026-10-26, compare layout): each answer line is a bullet, the
    first sentence of group 1 has a blank line after it, the second and
    later sentences of a check flag are points under the flag, the folder
    of the files is dim, and the next step follows a blank line with its
    lead word "Next" in blue. The words, the order and the numbers do not
    change."""
    ref, new = result.reference, result.new
    version = inventory.gld_version(result.gld)
    page = _Page(screen)
    page.title(f"HARMONIZE-COMPARE · {ref.label} ({version} do-file) and "
               f"{new.label}")
    page.rule("the answer")
    lines = answer_lines(result)
    if ref.year > new.year:
        lines.insert(0, f"The reference year {ref.year} is later than the new "
                        f"year {new.year}.")
    page.items([page.point_lines([(line, None)], INDENT) for line in lines],
               stamp=True)
    _shared(page, result)
    held = groups(result)
    for number in GROUP_ORDER:
        rows = held[number]
        title = GROUP_TITLES.get(number) or (
            f"no source in {ref.label}, and new source variables")
        page.group_rule(number, title, len(rows))
        if number == SAME:
            if rows:
                count = len(rows)
                page.prose(f"{count} GLD variable{'s read' if count != 1 else ' reads'} "
                           "source variables with the same name and the same "
                           f"content in {ref.label} and {new.label}.")
                page.blank()
            _same_or_changed(page, rows, SAME)
        elif number == CHANGED:
            _same_or_changed(page, rows, CHANGED)
        elif number == RENAMED:
            _renamed(page, rows, result)
        elif number == NO_SOURCE:
            _no_source(page, rows, result)
        else:
            _lost(page, rows, result)
    built = [entry["variable"] for entry in result.variables
             if entry["class"] == "built_by_code"]
    if built:
        page.blank()
        page.prose(f"Code also builds {len(built)} "
                   f"variable{'s' if len(built) != 1 else ''} in every run: "
                   + ", ".join(built) + ".")
    page.rule("check before you run")
    page.items([page.mark_lines("flag", [[(flag[0], None)]],
                                [[(point, None)] for point in flag[1:]])
                for flag in check_flags(result)])
    page.rule("the files")
    try:
        shown = folder.relative_to(new.container).as_posix()
    except ValueError:
        shown = str(folder)
    if kept is not None:
        page.items([page.mark_lines("done", [[("Wrote comparison.json and report.md in",
                                               None)], [(shown, "dim")]]),
                    page.text_lines([(kept, None)], MARK)])
        return
    by_code = result.counts()["card_by_code"]
    after = (f'Next: harmonization "<{new.label} folder>" builds the {by_code} '
             f"code card{'s' if by_code != 1 else ''} first."
             if by_code else
             f'Next: harmonization "<{new.label} folder>" sends each agent '
             "variable to its agent.")
    page.items([page.mark_lines("done", [[("Wrote plan.json, comparison.json and "
                                           "report.md in", None)], [(shown, "dim")]]),
                page.text_lines(_tagged(after), MARK)])


# CHANGED (2026-10-22, reuse review fix): --local keeps the plan that the
# harmonization run reads when that plan holds a paid assessment, or when an
# older target would write into the Work folder of the current version. It
# then writes comparison.json and report.md in reuse/local, with no plan.json.
LOCAL_FOLDER = "local"
KEPT_ASSESSED = ("plan.json keeps the assessed reuse plan, which harmonization "
                 "uses. Run without --local to load it.")
KEPT_OLDER = ("This older version writes no plan.json, so harmonization keeps the "
              "plan of the current version.")


# Added (2026-10-27, from the comparison to the run): a target with no
# assembled dataset. In the paid mode, harmonization-prep runs first, in
# one go, under the one question of the assessment. Owner, 2026-10-26:
# harmonization-prep runs first "in one go", with no multiple approvals,
# and "no need to label the categories". The flags are the flags of prep
# that exist; the prep agent owns its files (PREP-HANDOFF.md).
PREP_SCRIPT = HERE.parent / "readiness" / "run_harmonization_prep.py"
# CHANGED (2026-11-20, the one harmonization-prep): the child run gets three
# more flags. It shares the terminal with this command, and the person gives
# one yes for the whole comparison. The flag --no-docs skips doc prep. The
# flag --no-convert turns off the conversion questions. The flag --force
# keeps each identical file and each possible alternate where it is, so the
# child run moves no file. The model steps stay under the one yes of this
# command.
PREP_FLAGS = ("--profile", "--apply-proposed-labels", "--classify-live",
              "--assemble-live", "--duplicates-live", "--no-chat",
              "--no-docs", "--no-convert", "--force")
NO_DATASET = "{label} has no assembled dataset, so harmonization-prep runs first."
# The third point says what the label step sends, before the one yes. The
# flag --profile is the consent of prep to its label proposals, and the
# label step can send observed data values. The point copies the facts of
# the consent text of prep (PROPOSALS_SEND), and the owner keeps that
# disclosure ("These items stay"). CHANGED (2026-10-27, prep consent): the
# point named one condition for the values, but prep also sends them when
# its label fill is not ready, so the point now names no condition.
PREP_VALUES_SENT = 40
PREP_POINTS = (
    "Prep runs in one go: the profile with the variable labels, the "
    "classification, the duplicates, the ID key and the assembly.",
    "Each step is billable. The model proposes no category label.",
    "For each variable that needs a label, the model gets the name, the "
    f"current label and up to {PREP_VALUES_SENT} distinct observed values of "
    "the variable from the data.",
    "Prep can still ask its own questions about the data, for example which "
    "rows a merge keeps.",
)
PREP_QUESTION = "Type yes to run prep and assess reuse (Enter stops): "
PREP_NOT_STARTED = ("Prep and the reuse assessment did not start. Existing saved "
                    "work was kept.")
PREP_NO_DATASET = ("Prep made no assembled dataset, so the comparison did not "
                   "start.")
PREP_INTERRUPTED = ("harmonization-prep was interrupted. Its completed work was "
                    "kept.")
LOCAL_NO_DATASET = ('{label} has no assembled dataset. To make it, run '
                    'harmonization-prep "{survey}".')


def _assessed_plan(folder: Path) -> bool:
    try:
        plan = json.loads((folder / "plan.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(plan, dict) and isinstance(plan.get("assessment"), dict)


# Added (2026-10-26, compare readable page): the outcome of a new source
# column in plain words, and the order of the rows (a new opportunity
# first).
OUTCOMES = {
    "new_opportunity": "new opportunity", "better_source": "better source",
    "renamed_source": "renamed source", "affects_existing": "affects an existing variable",
    "unresolved": "unresolved", "no_action": "no GLD use",
}


def left_missing(result: Any, variable: str) -> bool:
    """True when the reference do-file has no block for the variable or
    leaves it missing (the reasons X1 and X3 of the local plan)."""
    logic = getattr(result, "logic", None)
    if logic is None:
        return False
    try:
        held = logic.variable(variable)
    except Exception:  # noqa: BLE001 - the page says nothing then
        return False
    return not held.has_block or held.missing_only


def outcome_text(result: Any, row: dict[str, Any], clean: Callable[[Any], str]) -> str:
    """The outcome line of one new source column, for example "new
    opportunity: may code potential_lf, which TUR 2020 left missing"."""
    disposition = row.get("disposition")
    word = OUTCOMES.get(disposition, "unresolved")
    names = [clean(name) for name in row.get("affected_variables") or []]
    reason = clean(row.get("reason") or "")
    if disposition in ("no_action", "unresolved") or not names:
        return f"{word}: {reason}" if reason else word
    shown = name_list(names, last_and=True)
    if disposition == "new_opportunity":
        missing = [name for name in names if left_missing(result, name)]
        text = f"{word}: may code {shown}"
        reference = result.reference.label
        if missing and len(missing) == len(names):
            return f"{text}, which {reference} left missing"
        if missing:
            return f"{text}. {reference} left {name_list(missing, last_and=True)} missing"
        return text
    if disposition == "affects_existing":
        return f"{word}: {shown}"
    return f"{word} for {shown}"


def new_source_rows(result: Any, review: list[dict[str, Any]],
                    clean: Callable[[Any], str]) -> list[tuple[str, str, str, bool]]:
    """(column, label cell, outcome line, flag) of each reviewed new source
    column, a new opportunity first. The label is free when the data, the
    label review of prep or a codebook gives it, else the question text
    that the agent read (compare_plan.reviewed_label)."""
    order = list(OUTCOMES)
    rows = []
    for row in sorted(review, key=lambda item: order.index(item.get("disposition"))
                      if item.get("disposition") in order else len(order)):
        source = row.get("source") or {}
        label = compare_plan.reviewed_label(result, row)
        rows.append((clean(source.get("variable") or ""),
                     _quoted(clean(label[0]), clean(label[1])) if label else "no label",
                     outcome_text(result, row, clean),
                     row.get("disposition") == "new_opportunity"))
    return rows


def _path_lines(page: _Page, head: str | Sequence[Segment], path: Any, *,
                color: str | None = "dim", end: str = ".") -> list[list[Segment]]:
    """``head``, the path in ``color`` and ``end``, at INDENT.

    Added (2026-10-28, whole path). The text folds only between the words of
    ``head``. When the whole text does not fit on one line, the path goes on
    its own line in one piece, also when it is longer than the line, so the
    person can copy it. Before, text_lines broke a path that was longer than
    the line inside a word.

    CHANGED (2026-10-28, the next line): ``head`` can be a list of segments,
    so a lead word keeps its color, and ``color`` and ``end`` can change, so
    the line 'Next: harmonization "<container>"' folds in the same way."""
    segments = [(str(head), None)] if isinstance(head, str) else list(head)
    words = "".join(str(piece) for piece, _tint in segments)
    path = str(path)
    tail: list[Segment] = [(end, None)] if end else []
    if len(words) + 1 + len(path) + len(end) <= PROSE - INDENT:
        return page.text_lines([*segments, (" ", None), (path, color), *tail],
                               INDENT)
    return (page.text_lines(segments, INDENT)
            + [[(" " * INDENT, None), (path, color), *tail]])


def show_assessment(screen: plan_page.Screen, result: compare_plan.Result,
                    assessment: dict[str, Any], folder: Path, *,
                    next_line: bool = True) -> None:
    """Account for every variable, with one later approval on its result card.

    CHANGED (2026-10-22, reuse review fix): each text of the model passes
    the cleaner of the cards (proposal_review._terminal_text), so a control
    character from a document never reaches the terminal.

    CHANGED (2026-10-26, compare layout): each sentence of the
    recommendation is a bullet, and the fixed note after it follows a blank
    line. Each shared setup finding is a bullet with its kind in blue. The
    outcome of a new source column is a point under its row, with the dash
    or the flag mark. A note, the key line and the next step each follow a
    blank line. The words, the order and the numbers do not change. Owner,
    2026-10-26: "I want the outputs in the screen to have some white
    space"."""
    from proposal_review import _terminal_text as clean

    page = _Page(screen)
    page.title(f"HARMONIZE-COMPARE · {result.reference.label} to {result.new.label}")
    page.rule("the recommendation")
    page.items([page.point_lines([(sentence, None)], INDENT)
                for sentence in _sentences(clean(assessment["recommendation"]))])
    page.blank()
    page.prose("This is a reuse recommendation. Current-year results are calculated "
               "and checked during harmonization, before you approve each card.")
    entries = {entry["variable"]: entry for entry in result.variables}
    for route, title in ASSESSMENT_ROUTES.items():
        rows = [row for row in assessment["variables"] if row["route"] == route]
        if not rows:
            continue
        page.rule(f"{title} · {len(rows)}")
        starts = _starts(NAME_WIDTH, 44)
        _header(page, ("GLD variable", "source mapping", "next"), starts)
        items = []
        for row in rows:
            mappings = []
            for alignment in row["source_alignments"]:
                old = alignment.get("reference")
                old_name = clean(old["variable"]) if old else "new"
                new_names = ", ".join(clean(item["variable"]) for item in alignment["target"])
                mappings.append(f"{old_name} -> {new_names or 'not found'}")
            shown = "; ".join(mappings[:2])
            if len(mappings) > 2:
                shown += f"; +{len(mappings) - 2} inputs"
            card = entries.get(row["variable"], {}).get("card", {})
            # CHANGED (2026-10-26, compare readable page): a variable that a
            # new opportunity names runs Find and Fill (execution_route).
            # CHANGED (2026-10-27, from the comparison to the run): such a
            # variable goes to Fill with the new column (new_source), so its
            # next step is "Fill + new source".
            run = entries.get(row["variable"], {}).get("execution_route")
            added = entries.get(row["variable"], {}).get("new_source") is True
            next_action = ("calculate card" if card.get("source") == "code" else
                           "Fill + new source" if added else
                           "Find + Fill" if route == "find_fill" or run == "find_fill" else
                           "investigate / skip" if route in ("unresolved", "unavailable") else
                           "Fill only")
            color = "g" if route.startswith("reuse") else "y"
            items.append(page.row_lines([(clean(row["variable"]), "c"),
                                         (shown or "see assessment", None),
                                         (next_action, color)], starts))
        page.items(items)
    page.blank()
    page.prose("Full source names, reasons and proposed edits are in report.md "
               "and appear on each variable card.")
    if assessment["shared_setup"]:
        page.rule("shared setup and assembly")
        page.items([page.point_lines([(clean(finding["kind"]), "c"),
                                      (": " + clean(finding["description"]), None)],
                                     INDENT)
                    for finding in assessment["shared_setup"]])
    if assessment["new_source_review"]:
        # CHANGED (2026-10-26, compare readable page): one row for each new
        # column, with its label, the outcome in plain words and the GLD
        # variables that it may code. A new opportunity has the flag mark.
        # Before, the section gave one count line for each outcome. The
        # owner approved the mockup ("Yes, I approve this mock-up").
        page.rule("new source columns")
        page.prose([(f"New source variables in {result.new.label}", "c"),
                    (" (reviewed by the agent)", "dim")])
        rows = new_source_rows(result, assessment["new_source_review"], clean)
        longest = max(len(name) for name, _label, _outcome, _flag in rows)
        starts = _starts(max(NAME_WIDTH, min(longest + 2, 34)))
        items = []
        for name, label, outcome, flagged in rows:
            held = page.row_lines([([(name, "b")], None),
                                   (_label_segments(label), None)], starts)
            segments = _outcome_segments(outcome)
            held += (page.flag_lines(segments, starts[1]) if flagged
                     else page.sub_lines(segments, starts[1]))
            items.append(held)
        page.items(items)
        page.blank()
        page.prose("The report lists every new column and the reason for its assessment.")
    built = [entry["variable"] for entry in result.variables
             if entry["class"] == "built_by_code"]
    if built:
        page.rule("built by the workflow")
        page.prose(", ".join(built))
    page.rule("review one variable at a time")
    page.prose("Each card shows the approach, source mapping, changes and "
               "current-year results. Approve accepts the mapping and result together.")
    page.blank()
    # The key line keeps its three spaces between two keys. The keys are blue,
    # as a question to the person is.
    # CHANGED (2026-10-28, compare keys): [m] set to missing follows [k], in
    # the order and the words of the card screen (proposal_review._key_row).
    # Owner, 2026-10-26: "a s k c and m for missing".
    keys: list[Segment] = [(" " * INDENT, None)]
    for index, (key, word) in enumerate((("[a]", "approve"), ("[s]", "ask agent"),
                                         ("[k]", "skip"), ("[m]", "set to missing"),
                                         ("[c]", "show code"))):
        keys += [("   " if index else "", None), (key, "c"), (" " + word, None)]
    page.put(keys)
    page.blank()
    # CHANGED (2026-10-27, from the comparison to the run): with the run
    # page after this page (``next_line`` False), the line "Next:" is gone,
    # because the run page asks the next step.
    saved = _path_lines(page, "Assessment and reuse plan saved in", folder)
    if not next_line:
        page.items([saved])
        return
    # CHANGED (2026-10-28, the next line): the line folds as the saved line
    # does. A container path that does not fit goes whole on its own line.
    # Before, text_lines broke a long path inside a word.
    page.items([_path_lines(page, _tagged("Next: harmonization"),
                            f'"{result.new.container}"', color=None, end=""),
                saved])


def has_dataset(survey: Path) -> bool:
    """True when prep assembled the dataset of the survey and its file is
    there (plan_page.assembly_facts gives the state "assembled"). Added
    (2026-10-27, from the comparison to the run)."""
    try:
        return plan_page.assembly_facts(survey).get("state") == "assembled"
    except Exception:  # noqa: BLE001 - a record that does not read is no dataset
        return False


def prep_command(survey: Path) -> list[str]:
    """The command line of harmonization-prep in one go (Added 2026-10-27,
    from the comparison to the run): its own entry point with PREP_FLAGS."""
    return [sys.executable, str(PREP_SCRIPT), str(survey), *PREP_FLAGS]


def run_prep(survey: Path) -> int:
    """Run harmonization-prep on the survey through its own entry point, as
    a child process with this terminal, and give its exit code (Added
    2026-10-27, from the comparison to the run). Prep shows its own screen
    and asks its own data questions. The sign-in answer of this process
    reaches it through GLD_GATEWAY_SIGN_IN, so it does not ask again."""
    import subprocess  # noqa: PLC0415

    return subprocess.run(prep_command(survey)).returncode


def _consent(screen: plan_page.Screen, reference: inventory.Survey,
             new: inventory.Survey, do_file: Any, drafted: int = 0) -> None:
    """The lines before the billable assessment: what goes to the model,
    the request limit and the stops. CHANGED (2026-10-27, from the
    comparison to the run): one function for the question of the
    assessment and for the one question of prep and the assessment."""
    import compare_session  # noqa: PLC0415

    limit = compare_session.MAX_NO_PROGRESS
    screen.box(f"REUSE ASSESSMENT · {reference.label} to {new.label}")
    screen.line(f"The reference do-file is {do_file}.")
    screen.line("One agent compares the previous construction, both years' "
                "column profiles and the survey documents it needs.")
    screen.line("The model gets the aggregate column profiles, the value labels "
                f"of columns with at most {inventory.MAX_SHOWN_CODES} codes, the "
                "lines of the previous do-file and the document pages that the "
                "agent reads.")
    screen.line("It recommends what to reuse, what to change, and what needs "
                "Find or Fill. You approve the resulting variable cards later.")
    screen.line("The session is billable. It uses at most "
                f"{compare_session.REQUEST_LIMIT} model requests.")
    screen.line(f"It stops after {limit} requests in a row with no progress, or "
                f"after {limit} refused requests in a row.")
    if drafted:
        many = drafted != 1
        screen.line(f"{drafted} decision{'s' if many else ''} of an earlier "
                    f"session {'are' if many else 'is'} saved. The agent "
                    f"goes on from {'them' if many else 'it'}.")


# Added (2026-10-28, unreadable questionnaire): the flag line of a
# questionnaire PDF that the reuse assessment leaves out, in the words of
# the flag line of the harmonization run (section_run.UNREADABLE_PDF).
UNREADABLE_PDF = ("{name} of {label} cannot be read as a PDF, so the reuse "
                  "assessment does not get it. Replace the file to use it.")


def unreadable_lines(result: compare_plan.Result) -> list[str]:
    """One flag line for each questionnaire PDF of the two years that the
    packet leaves out (payload_builder.unreadable_questionnaires): the
    reference year first, then the target year. Added (2026-10-28,
    unreadable questionnaire). A list that fails gives no line, because the
    assessment goes on without the file in any case."""
    import payload_builder  # noqa: PLC0415 - the model path only

    lines: list[str] = []
    for survey, master in ((result.reference, result.ref_master),
                           (result.new, result.new_master)):
        try:
            names = payload_builder.unreadable_questionnaires(master)
        except Exception:  # noqa: BLE001 - no flag line
            names = []
        lines += [UNREADABLE_PDF.format(name=name, label=survey.label)
                  for name in names]
    return lines


def _flag_wrapped(screen: plan_page.Screen, text: str) -> None:
    """One yellow flag line, wrapped at words. A wrapped line starts under
    the first letter of the text, and a path stays whole (Added 2026-10-27,
    from the comparison to the run)."""
    lead = len(screen.marks["flag"]) + 1 if screen.styled else 6
    pad = 2 if screen.styled else 0
    pieces = textwrap.wrap(text, max(20, plan_page.LINE_LIMIT - pad - lead),
                           break_long_words=False, break_on_hyphens=False) or [""]
    screen.mark("flag", pieces[0], whole=True)
    for piece in pieces[1:]:
        screen.line(screen.c("y", " " * lead + piece))


def _prep_points(screen: plan_page.Screen, new: inventory.Survey) -> None:
    """The lines of a target with no assembled dataset in the paid mode:
    the flag line and the prep steps as points (Added 2026-10-27, from the
    comparison to the run). A wrapped line starts under the first letter of
    its text. One blank line goes between two points when one of the two
    takes more than one line."""
    screen.blank()
    _flag_wrapped(screen, NO_DATASET.format(label=new.label))
    bullet = screen.marks["bullet"]
    room = max(20, plan_page.LINE_LIMIT - 4 - len(bullet) - 1)
    previous: list[str] | None = None
    for text in PREP_POINTS:
        pieces = textwrap.wrap(text, room, break_long_words=False,
                               break_on_hyphens=False) or [""]
        if previous is not None and (len(previous) > 1 or len(pieces) > 1):
            screen.blank()
        screen.line(screen.c("c", bullet) + " " + pieces[0], 4)
        for piece in pieces[1:]:
            screen.line(" " * (len(bullet) + 1) + piece, 4)
        previous = pieces


def _run_page(screen: plan_page.Screen, new: inventory.Survey,
              folder: Path) -> bool:
    """True when the run page can follow: the plan.json that the comparison
    just wrote is the plan that the harmonization run of the target reads
    (Added 2026-10-27, from the comparison to the run)."""
    try:
        import reuse_cards  # noqa: PLC0415

        wanted = reuse_cards.page_plan_path(new.container).resolve()
        return (folder / "plan.json").resolve() == wanted and wanted.is_file()
    except Exception:  # noqa: BLE001 - the line "Next:" shows instead
        return False


def run(argv: list[str], *, say: Callable[[str], Any] | None = None,
        stream: Any = None, plain: bool = False,
        ask: Callable[[str], str | None] | None = None,
        runner_factory: Callable | None = None,
        to_run: bool = False) -> int:
    """The command. The return value is the exit code.

    CHANGED (2026-10-27, from the comparison to the run): ``to_run`` turns
    on the steps that lead from the comparison to the harmonization run.
    main() sets it. A target with no assembled dataset gets the prep in one
    go before the comparison, under the one question of the paid mode
    (--local names the prep command only). The sign-in question comes once,
    after that question, and every later step reuses the answer. After the
    paid page, the run page of the target asks whether to begin the
    harmonization (harmonize.begin_from_compare). A call with no
    ``to_run`` (the tests of the comparison) keeps the comparison alone."""
    plain = plain or os.environ.get("GLD_PLAIN") == "1"
    screen = plan_page.Screen(say=say, ask=ask, stream=stream, plain=plain)
    local = "--local" in argv
    argv = [item for item in argv if item != "--local"]
    if argv in (["--help"], ["-h"]):
        screen.line(USAGE)
        screen.line("Compare the harmonization inputs of two survey folders. "
                    "The first folder is the completed reference survey.")
        screen.line("One agent assesses reuse after your billable confirmation. "
                    "Matching saved assessments load without another model call.")
        screen.line("Add --local for the original local comparison without a model call.")
        # CHANGED (2026-10-27, from the comparison to the run): two more lines.
        screen.line("When the second survey has no assembled dataset, harmonization-prep "
                    "runs first, after the same billable confirmation.")
        screen.line("After the paid page, one question asks whether to begin the "
                    "harmonization of the second survey.")
        return 0
    if len(argv) != 2 or any(item.startswith("-") for item in argv):
        screen.mark("fail", "Give two survey folders: " + USAGE, whole=True)
        return 1
    try:
        reference, new = check(argv[0], argv[1])
        folder = _safe_folder(new)
        older_here = False
        if new.selected_master is not None or new.selected_gld is not None:
            current = inventory.resolve_survey(new.container)
            current_folder = compare_plan.reuse_folder(current)
            older = (folder != current_folder
                     or inventory.newest_master(new) != inventory.newest_master(current))
            older_here = older and folder == current_folder
            if older and not local:
                raise inventory.CompareError(
                    "This target is an older version than the normal harmonization command uses. "
                    f'Use the current target container "{new.container}" for the reusable plan, '
                    "or add --local to inspect this older version without starting an agent.")
        # CHANGED (2026-10-27, from the comparison to the run): a target with
        # no assembled dataset. In the paid mode, one question covers prep
        # and the assessment, and prep runs in one go before the comparison.
        # The checks of the reference do-file and the raw data come first,
        # so prep is not paid for a comparison that cannot run.
        no_dataset = to_run and not has_dataset(new.container)
        consented = False
        if no_dataset and not local:
            gld = inventory.newest_gld(reference)
            do_file = inventory.reference_do_file(gld) if gld else None
            if gld is None or do_file is None:
                raise inventory.CompareError(
                    f"{reference.label} has no GLD do-file. It cannot be a reference.")
            raw = inventory.raw_files(inventory.newest_master(new))
            if not (raw["Original"] or raw["Stata"]):
                raise inventory.CompareError(
                    f"{new.label} has no raw data in Data/Original or Data/Stata.")
            _prep_points(screen, new)
            _consent(screen, reference, new, do_file)
            answer = screen.ask(PREP_QUESTION, color=theme.QUESTION_COLOR)
            if (answer or "").strip().casefold() != "yes":
                screen.line(PREP_NOT_STARTED)
                return 0
            consented = True
            if not _sign_in(screen):
                return 1
            try:
                code = run_prep(new.container)
            except KeyboardInterrupt:
                screen.mark("flag", PREP_INTERRUPTED, whole=True)
                return 130
            if not has_dataset(new.container):
                screen.mark("fail", PREP_NO_DATASET, whole=True)
                return code or 1
        if not local:
            screen.line("Comparing the raw columns and the previous construction...")
        result = compare_plan.run(reference, new)
    except inventory.CompareError as error:
        screen.mark("fail", str(error), whole=True)
        return 1
    if local:
        kept = KEPT_OLDER if older_here else KEPT_ASSESSED if _assessed_plan(folder) else None
        if kept is not None:
            compare_plan.write(result, folder / LOCAL_FOLDER, plan=False)
            show(screen, result, folder / LOCAL_FOLDER, kept)
        else:
            compare_plan.write(result, folder)
            show(screen, result, folder)
        # CHANGED (2026-10-27, from the comparison to the run): --local runs
        # no prep and shows no run page. One line names the prep command of
        # a target with no assembled dataset.
        if no_dataset:
            screen.blank()
            _flag_wrapped(screen, LOCAL_NO_DATASET.format(label=new.label,
                                                          survey=new.container))
        return 0
    begin = False
    # Import the model path only after local input checks have succeeded.
    import compare_assessment
    import compare_session
    import payload_builder  # noqa: PLC0415 - the model path, as above

    try:
        # CHANGED (2026-10-28, unreadable questionnaire): the packet is
        # built with the switch of the harmonization run on
        # (payload_builder.leaving_out_unreadable). A questionnaire PDF that
        # pypdf cannot open, or that has no page, stays out of the packet,
        # and one flag line names it (unreadable_lines). Before, the packet
        # build raised PayloadBuildError, and the command stopped with
        # "Reuse assessment stopped". Owner, 2026-10-26: "Stop being so
        # anal". Prep runs in its own process, so its label fill still gets
        # the error for such a PDF.
        with payload_builder.leaving_out_unreadable():
            packet = compare_assessment.build_packet(result)
        for line in unreadable_lines(result):
            _flag_wrapped(screen, line)
        # CHANGED (2026-10-22, reuse review fix): a saved assessment follows
        # its files. When an input that the model saw changed, the saved
        # assessment still loads. One flag line names the changed files, and
        # a new paid assessment is a question (Enter keeps the saved one).
        saved = compare_assessment.read_saved(folder, packet)
        assessment, changed = saved.assessment, saved.changed
        if saved.problem:
            screen.mark("flag", saved.problem)
        if assessment is not None and changed:
            screen.mark("flag", compare_assessment.changes_line(changed))
        if (assessment is None or changed) and consented:
            # CHANGED (2026-10-27, from the comparison to the run): the one
            # question before prep covered the assessment, so no second
            # question comes.
            again = True
        elif assessment is None or changed:
            # CHANGED (2026-10-22, reuse review fix): the screen says what
            # goes to the model, names both stops and counts the decisions
            # of an earlier session, in full sentences. Before, it named one
            # stop only, and "Billable: at most 50 model requests." had no
            # verb.
            drafted = len(compare_session.read_draft(packet, folder)[0]) \
                if assessment is None else 0
            _consent(screen, reference, new, result.do_file, drafted)
            question = ("Type yes to assess reuse again (Enter keeps the saved assessment): "
                        if assessment is not None else
                        "Type yes to assess reuse (Enter stops): ")
            again = (screen.ask(question, color=theme.QUESTION_COLOR)
                     or "").strip().casefold() == "yes"
            if not again and assessment is None:
                screen.line("Reuse assessment not started. Existing saved work was kept.")
                return 0
        else:
            again = False
        if assessment is None or again:
            changed = []
            # CHANGED (2026-10-27, from the comparison to the run): the
            # sign-in question comes once, before the first billable step.
            # A later step of this process reuses the answer.
            if to_run and not _sign_in(screen):
                return 1
            screen.line("Assessing reuse. Accepted findings are saved as the agent works.")

            def observe(record: dict[str, Any]) -> None:
                number = record.get("request_no")
                if number is not None:
                    screen.line(f"Reuse assessment: request {number} completed.")
                elif record.get("waiting") is not None:
                    screen.line(f"Reuse assessment: waiting for request {record['waiting']}.")
                elif record.get("message"):
                    screen.line(str(record["message"]))

            assessment = compare_session.run_assessment(
                result, folder, packet=packet, runner_factory=runner_factory,
                observer=observe)
        elif changed:
            screen.mark("done", "Kept the saved reuse assessment with no model call. "
                        "A variable whose inputs changed shows a flag and goes to Fill.")
        else:
            screen.mark("done", "Loaded the saved reuse assessment. No model call needed.")
        compare_plan.apply_assessment(result, assessment, packet=packet, changed=changed)
        compare_plan.write(result, folder)
        # CHANGED (2026-10-27, from the comparison to the run): the run page
        # follows when the plan that was just written is the plan of the
        # harmonization run. It replaces the line "Next:".
        begin = to_run and _run_page(screen, new, folder)
        show_assessment(screen, result, assessment, folder, next_line=not begin)
        if not begin:
            return 0
    except KeyboardInterrupt:
        screen.mark("flag", "Reuse assessment interrupted. Accepted findings remain "
                    "saved; run the same command to continue.")
        return 130
    except Exception as error:
        # Gateway exceptions can include credentials or request contents.
        safe = isinstance(error, (inventory.CompareError, ValueError))
        message = str(error) if safe else type(error).__name__
        screen.mark("fail", f"Reuse assessment stopped: {message}", whole=True)
        screen.line("Accepted findings remain saved. Run the same command to continue.")
        return 1
    # CHANGED (2026-10-27, from the comparison to the run): the run page is
    # outside the try of the assessment, so an error or a Ctrl-C of the run
    # gives the lines and the exit code of the run.
    import harmonize  # noqa: PLC0415

    return harmonize.begin_from_compare(new.container, screen)


def _sign_in(screen: plan_page.Screen) -> bool:
    """The sign-in question of the gateway, once in this process
    (harmonize.agent_sign_in): nothing is asked when this process has an
    answer or when no model call can be made. False when the command must
    stop. Added (2026-10-27, from the comparison to the run)."""
    import harmonize  # noqa: PLC0415

    return harmonize.agent_sign_in(screen)


def main(argv: list[str] | None = None) -> None:
    try:
        # CHANGED (2026-10-27, from the comparison to the run): the command
        # goes on to the harmonization run (to_run).
        code = run(list(sys.argv[1:] if argv is None else argv), to_run=True)
    except KeyboardInterrupt:
        print("harmonize-compare was interrupted. Accepted saved work was kept.")
        code = 130
    raise SystemExit(code)


if __name__ == "__main__":
    main()
