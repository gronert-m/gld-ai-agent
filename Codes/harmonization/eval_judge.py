"""The compare and the judge of the evaluation: the team's do-file against
the do-file that the agents proposed, one GLD variable at a time.

Added (2026-10-29, evaluation). Owner, 2026-10-28: "I also need an agent who
will read the differences... the team code, the answer key, and then kind of
evaluate who got it right and who got it wrong... what lesson can we learn
and input into the contract", and then "we have to do this now like the judge
but a simplified version ... propose the do file then compare the do file
then evaluate... that should be simple".

The batch starts each command of this module as a child process:

    eval_judge.py --check <survey> --results <results>
    eval_judge.py <copy> --survey <survey> --results <results> --requests-left R
    eval_judge.py --summary <batch folder>

* The check finds the team's do-file of the real survey with the rules of
  harmonize-compare (compare_inventory) and lists the files of the
  harmonized Doc folder. It writes check.json in <results> and nothing in
  the survey. Exit 0 when the do-file is there, 4 when it is not.
* The compare is free. It cuts the team's do-file and <results>/proposed.do
  into one block for each GLD variable (compare_logic.cut_blocks) and gives
  each variable one mark: same, different, proposal only, team only or no
  proposal. An agent variable with no approved block uses its draft in
  <results>/drafts. It writes compare.json.
* The judge is paid. It runs one short session for each agent variable that
  is different or proposal only: one answer and at most one repair of a bad
  answer. The judge sees coding A and coding B with no comment, and never
  which side is the team's. It writes judge.json after each verdict and
  review.md at the end. Exit 0 done, 3 the request limit, 4 no team do-file
  or no run, 1 an error, 130 Ctrl-C.
* The summary reads the results of every survey of a batch and writes
  summary.md and lessons.md. It makes no model call. CHANGED (2026-10-29,
  token log): it also writes the tokens of each survey and of each step from
  batch.json, and the token line of each review.md.

The judge reads no data row. The facts of a raw variable are its label and
its value labels from the metadata of the assembled dataset of the copy, and
the question text of the saved finds of the copy. A line of a coding that
picks single records, by their ID, by the parts of their key or by their row
number, is left out of the request, and a path in a coding reads "<path>".
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any, Callable, Mapping, Sequence

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
for _folder in (HERE, CODES / "readiness", CODES / "questionnaire_index"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import compare_inventory  # noqa: E402
import compare_logic  # noqa: E402
import file_retry  # noqa: E402

PROMPT = HERE / "prompts" / "eval-judge.md"
AGENT = "eval-judge"
TASK = "eval_judge_task"
REPAIR_TASK = "eval_judge_repair"
TOOL = "give_verdict"
# Two requests for each judged variable: one answer and one repair.
REQUESTS_PER_VARIABLE = 2
# The most raw variables whose facts go into one request.
MAX_RAW = 12
# The most value labels and questions of one raw variable in a request.
MAX_CODES = 100
MAX_QUESTIONS = 3
MAX_REASON = 600
MAX_LESSON = 300

EXIT_DONE = 0
EXIT_ERROR = 1
EXIT_LIMIT = 3
EXIT_NO_KEY = 4
EXIT_STOPPED = 130

# The file names in <results>.
CHECK_FILE = "check.json"
COMPARE_FILE = "compare.json"
JUDGE_FILE = "judge.json"
REVIEW_FILE = "review.md"
REQUEST_LOG = "judge-requests.jsonl"
PROPOSED_FILE = "proposed.do"
INDEX_FILE = "run-index.json"
DRAFTS = "drafts"
SUMMARY_FILE = "summary.md"
LESSONS_FILE = "lessons.md"
# The record of the batch (evaluation_batch.BATCH_FILE).
BATCH_FILE = "batch.json"

# The statuses of check.json, compare.json and judge.json.
KEY_FOUND = "key found"
NO_KEY = "no key"
NO_RUN = "no run"
COMPARED = "compared"
FAILED = "failed"
DONE = "done"
LIMIT = "limit"

# The kinds of a variable in run-index.json.
AGENT_KIND = "agent"
CODE_KIND = "code"

# The marks of the compare.
SAME = "same"
DIFFERENT = "different"
PROPOSAL_ONLY = "proposal only"
TEAM_ONLY = "team only"
NO_PROPOSAL = "no proposal"
MARKS = (SAME, DIFFERENT, PROPOSAL_ONLY, TEAM_ONLY, NO_PROPOSAL)
JUDGED_MARKS = (DIFFERENT, PROPOSAL_ONLY)

# The source of the proposal block of a variable.
APPROVED = "approved"
DRAFT = "draft"
NONE = "none"

# The answer of the judge, and the verdict after code maps A and B back.
VERDICTS = ("a_right", "b_right", "both_acceptable", "both_wrong", "cannot_tell")
CAUSES = ("universe", "categories", "source_variable", "missing_values",
          "construction", "other")
PROPOSAL_RIGHT = "proposal right"
TEAM_RIGHT = "team right"
BOTH_ACCEPTABLE = "both acceptable"
BOTH_WRONG = "both wrong"
CANNOT_TELL = "cannot tell"
COLUMNS = (SAME, PROPOSAL_RIGHT, BOTH_ACCEPTABLE, TEAM_RIGHT, BOTH_WRONG,
           CANNOT_TELL, NO_PROPOSAL)
# Where a lesson goes.
FOR_AGENTS = "agents"
FOR_TEAM = "team"

# The words that a person or the model reads. They name no person and no
# value.
NO_CODE = "no code: the variable stays missing"
FIX_LINE = "[a line that fixes single records, left out]"
PATH_WORD = "<path>"
NO_ANSWER = "The judge gave no valid answer."
REPAIR_ASK = "Answer with one call of give_verdict."
NO_CALL = "The answer had no call of give_verdict."
VERDICT_WORDS = {
    SAME: "The proposal and the team have the same code.",
    PROPOSAL_RIGHT: "The proposal is right and the team is not.",
    TEAM_RIGHT: "The team is right and the proposal is not.",
    BOTH_ACCEPTABLE: "The proposal and the team are both acceptable.",
    BOTH_WRONG: "The proposal and the team are both wrong.",
    CANNOT_TELL: "The judge cannot tell if the proposal or the team is right.",
    NO_PROPOSAL: "The agents gave no code, so there is nothing to judge.",
}
SOURCE_WORDS = {APPROVED: "The proposal is approved code.",
                DRAFT: "The proposal is the last draft, and it is not approved.",
                NONE: "The proposal has no code."}
STOP_RUNNING = "The judge stopped before its end."
STOP_LIMIT = "The request limit stops the judge before {variable}."
STOP_ERROR = "The judge stopped on an error ({error})."
STOP_CTRL_C = "Ctrl-C stopped the judge."
NOT_JUDGED = "not judged yet"
# The line of the agent variables on the review page.
AGENT_LINE = "Agent variables: "

# The token logs of the batch (evaluation_batch.TOKEN_KEYS), as batch.json
# keeps them for each stage: the steps in order, with their words, and the
# columns of the summary page. Added (2026-10-29, token log).
TOKEN_STEPS = (("prep", "Prep"),
               ("propose", "The run (the doc map, the agents and the second look)"),
               ("judge", "The judge"))
STEP_SHORT = {"prep": "Prep", "propose": "The run", "judge": "The judge"}
TOKEN_FIELDS = ("requests", "input", "cached_input", "output")
TOKEN_SUMS = (*TOKEN_FIELDS, "no_usage")
TOKEN_HEADS = ("Requests", "Input tokens", "Cached input tokens", "Output tokens")
REVIEW_TOKENS = "Tokens of the steps:"

# Code can set this to a scripted runner builder. A test and the end-to-end
# run in one process use it. None means the WB gateway.
RUNNER_FACTORY: Callable[..., Any] | None = None


class JudgeError(RuntimeError):
    """A bad answer of the judge. The message names the fault, not a value."""


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def say(text: str) -> None:
    """One screen line. A console that cannot show a character gets a "?"."""
    try:
        print(text, flush=True)
    except UnicodeEncodeError:
        print(text.encode("ascii", "replace").decode("ascii"), flush=True)


def read_json(path: Path) -> Any:
    """The JSON of a file, or None when it is missing or not JSON."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_text(path: Path, text: str) -> None:
    """Write a UTF-8 file in one step: a temporary file, then a replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp",
                                         dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        file_retry.replace(temporary, path)
    except BaseException:
        file_retry.remove(temporary)
        raise


def write_json(path: Path, value: Any) -> None:
    _write_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def _count(number: int, word: str) -> str:
    return f"{number} {word}" if number == 1 else f"{number} {word}s"


# ---------------------------------------------------------------------------
# the team's do-file (the answer key)
# ---------------------------------------------------------------------------


def find_key(survey: Path | str) -> tuple[str, Path | None, Path | None]:
    """(the survey name, the team's do-file or None, the GLD folder or None).

    The rules of harmonize-compare: the newest GLD folder of the survey, and
    in its Programs folder the .do file whose name starts with the folder
    name (a name that ends in _ALL comes first). Nothing is written."""
    found = compare_inventory.resolve_survey(survey)
    if found is None:
        return Path(survey).name, None, None
    gld = compare_inventory.newest_gld(found)
    if gld is None:
        return found.name, None, None
    return found.name, compare_inventory.reference_do_file(gld), gld


def doc_files(gld: Path | None) -> list[str]:
    """The files of the harmonized Doc folder, as paths below it."""
    folder = gld / "Doc" if gld is not None else None
    if folder is None or not folder.is_dir():
        return []
    return sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*")
                  if path.is_file() and not path.name.startswith("."))


def run_check(survey: Path, results: Path) -> int:
    """Write check.json. Exit 0 when the team's do-file is there, else 4."""
    name, team, gld = find_key(survey)
    write_json(results / CHECK_FILE, {
        "status": KEY_FOUND if team is not None else NO_KEY,
        "team_do": str(team) if team is not None else None,
        "doc_files": doc_files(gld),
    })
    if team is None:
        say(f"{name}: no team do-file in the Programs folder of the GLD folder.")
        return EXIT_NO_KEY
    say(f"{name}: team do-file {team.name}")
    return EXIT_DONE


# ---------------------------------------------------------------------------
# the compare
# ---------------------------------------------------------------------------


@dataclass
class Block:
    """One block of a do-file: its text as it is, its code with no comment
    and with the white space joined, and its first and last line."""

    text: str
    code: list[str]
    lines: tuple[int, int] | None = None

    @property
    def form(self) -> list[str]:
        """The code in the form that the compare reads (same_form)."""
        return [same_form(line) for line in self.code]


def code_lines(text: str) -> list[str]:
    """The code of a piece of a do-file: no comment line, no inline comment,
    the continuations joined and each run of white space as one space."""
    return [" ".join(line.code.split()) for line in compare_logic.logical_lines(text)]


# The operators and the comma whose spaces do not count in the compare. The
# operators of two signs come first, so "==" stays one operator.
OPERATOR = re.compile(r"\s*(==|!=|~=|<=|>=|[=<>+\-*/&|,])\s*")
STRING = re.compile(r'"[^"\n]*"')


def same_form(line: str) -> str:
    """A code line with no space around an operator or a comma. The text
    inside quotes stays as it is.

    Added (2026-10-29, evaluation landing). "gen x = y" and "gen x=y" are
    the same code, and before this they got the mark different and a paid
    request of the judge."""
    parts, start = [], 0
    for match in STRING.finditer(line):
        parts.append(OPERATOR.sub(r"\1", line[start:match.start()]))
        parts.append(match.group(0))
        start = match.end()
    parts.append(OPERATOR.sub(r"\1", line[start:]))
    return "".join(parts)


# A tag line with a // comment or a run of dashes after the tag, such as
# "*<_wave_> // the wave" or "*</_wave_> -----". compare_logic reads a tag
# only when no text comes after it.
TAG_TAIL = re.compile(r"^(\s*\*</?_" + compare_logic.NAME + r"_>)\s*(?://|-{2,}).*$")


def blocks_of(text: str) -> dict[str, Block]:
    """One block for each ``*<_name_>`` tag of a do-file. A name with two
    parts gets the text of both.

    CHANGED (2026-10-29, evaluation landing): the cut reads a tag line with
    a // comment or a run of dashes after the tag (TAG_TAIL) as a tag. The
    block keeps the tag line as it is. Before, such a team block was lost,
    and the variable got the mark "proposal only" and a paid request in
    which the team side had no code. Other text after a tag, such as
    "* a note", still hides the tag. compare_logic stays as it is, because
    harmonize-compare also reads it."""
    rows = text.splitlines()
    cut = "\n".join(TAG_TAIL.sub(r"\1", row) for row in rows)
    found: dict[str, Block] = {}
    for name, spans in compare_logic.cut_blocks(cut).items():
        body = "\n".join(row for start, end in spans for row in rows[start - 1:end])
        found[name] = Block(text=body, code=code_lines(body),
                            lines=(spans[0][0], spans[-1][1]))
    return found


# The comment of a block that the export writes for a variable with no
# approved code ("* Not harmonized: ..." or "* Set to missing" in
# export_do.placeholder_comment; "* Unresolved: ..." in older exports).
PLACEHOLDER_MARK = re.compile(r"^\s*\*\s*(?:Not harmonized|Set to missing|Unresolved)\b",
                              re.IGNORECASE)


def is_placeholder(block: Block, variable: str) -> bool:
    """True for a placeholder of the export: the placeholder comment, and
    no code other than the drop, the missing value and the labels."""
    if not any(PLACEHOLDER_MARK.match(row) for row in block.text.splitlines()):
        return False
    name = re.escape(variable)
    for line in block.code:
        if re.fullmatch(rf"(?:cap|capt|capture)\s+drop\s+{name}", line):
            continue
        if re.fullmatch(rf"(?:g|ge|gen|generate)\s+(?:\w+\s+)?{name}\s*=\s*(?:\.|\"\")", line):
            continue
        if re.match(r"(?:la|lab|labe|label)\s", line):
            continue
        return False
    return True


def read_index(path: Path) -> dict[str, dict[str, Any]] | None:
    """The entries of run-index.json by variable, or None with no file.

    The file can hold the entries under "variables" or at its top, as an
    object by variable or as a list of entries with "variable"."""
    data = read_json(path)
    if data is None:
        return None
    if isinstance(data, Mapping) and isinstance(data.get("variables"), (Mapping, list)):
        data = data["variables"]
    found: dict[str, dict[str, Any]] = {}
    if isinstance(data, Mapping):
        for name, entry in data.items():
            if isinstance(entry, Mapping) and {"kind", "agent", "decision"} & set(entry):
                found[str(name)] = dict(entry)
    elif isinstance(data, list):
        for entry in data:
            if isinstance(entry, Mapping) and isinstance(entry.get("variable"), str):
                found[entry["variable"]] = dict(entry)
    return found


def _draft(folder: Path, variable: str, entry: Mapping[str, Any]) -> Block | None:
    """The draft block of a variable from <results>/drafts, or None.

    CHANGED (2026-10-29, evaluation landing): only the file that
    run-index.json names counts. The read of <variable>.do with no name in
    the index is gone, because a draft of an earlier start can have that
    name."""
    name = entry.get("draft")
    if not isinstance(name, str) or not name or Path(name).name != name:
        return None
    path = folder / name
    if not path.is_file():
        return None
    text = compare_logic.read_do_text(path)
    tagged = blocks_of(text).get(variable)
    block = tagged if tagged is not None else Block(text=text.strip("\n"),
                                                    code=code_lines(text))
    block.lines = None
    return block if block.code and not is_placeholder(block, variable) else None


@dataclass
class Entry:
    """The compare of one GLD variable."""

    variable: str
    kind: str
    mark: str
    source: str
    team: Block | None
    proposal: Block | None
    # The parts of the household and person keys of both do-files
    # (key_parts). shown() leaves out a line that picks one record by them.
    keys: tuple[frozenset[str], ...] = ()

    def record(self) -> dict[str, Any]:
        return {"variable": self.variable, "kind": self.kind, "mark": self.mark,
                "team_lines": list(self.team.lines) if self.team and self.team.lines
                else None,
                "proposal_source": self.source}

    @property
    def sha256(self) -> str:
        """The fingerprint of what the judge reads of this variable. A change
        of the spaces around an operator does not change it."""
        text = json.dumps([self.mark, self.source,
                           self.team.form if self.team else None,
                           self.proposal.form if self.proposal else None])
        return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compare(team_text: str, proposed_text: str, index: Mapping[str, Mapping[str, Any]],
            drafts: Path) -> list[Entry]:
    """One entry for each GLD variable: the blocks of proposed.do in their
    order, then the other variables of run-index.json. A team block of a
    name that neither lists is no GLD variable of the template."""
    team = blocks_of(team_text)
    proposed = blocks_of(proposed_text)
    keys = tuple(dict.fromkeys([*key_parts(team_text), *key_parts(proposed_text)]))
    names = list(dict.fromkeys([*proposed, *index]))
    entries = []
    for variable in names:
        entry = index.get(variable) or {}
        kind = AGENT_KIND if entry.get("kind") == AGENT_KIND else CODE_KIND
        block = proposed.get(variable)
        if block is not None and (is_placeholder(block, variable) or not block.code):
            block = None
        source = APPROVED if block is not None else NONE
        if block is None and kind == AGENT_KIND:
            block = _draft(drafts, variable, entry)
            source = DRAFT if block is not None else NONE
        theirs = team.get(variable)
        if theirs is not None and not theirs.code:
            theirs = None
        if block is not None and theirs is not None:
            mark = SAME if block.form == theirs.form else DIFFERENT
        elif block is not None:
            mark = PROPOSAL_ONLY
        elif kind == AGENT_KIND:
            mark = NO_PROPOSAL
        elif theirs is not None:
            mark = TEAM_ONLY
        else:
            continue
        entries.append(Entry(variable, kind, mark, source, theirs, block, keys))
    return entries


def _compare_record(status: str, survey: str, entries: Sequence[Entry],
                    reason: str | None = None) -> dict[str, Any]:
    marks = Counter(entry.mark for entry in entries)
    return {"status": status, "reason": reason, "survey": survey,
            "variables": len(entries),
            "marks": {mark: marks.get(mark, 0) for mark in MARKS},
            "entries": [entry.record() for entry in entries]}


# ---------------------------------------------------------------------------
# what the judge sees
# ---------------------------------------------------------------------------


def proposal_is_a(survey: str, variable: str) -> bool:
    """The order of the two codings: the first byte of the sha256 of
    "<survey>/<variable>". Even: the proposal is coding A."""
    digest = hashlib.sha256(f"{survey}/{variable}".encode("utf-8")).digest()
    return digest[0] % 2 == 0


QUOTED = re.compile(r'"([^"\n]*)"')
FILE_END = re.compile(r"\.(?:dta|do|ado|csv|txt|xlsx?|sav|log|smcl|dct|json|zip|pdf"
                      r"|docx?)\s*$", re.IGNORECASE)
PATH_START = re.compile(r"^\s*(?:[A-Za-z]:|[/\\~]|\.\.?[/\\])")
COMPARED_TO = re.compile(r'([A-Za-z_][A-Za-z0-9_]*)\s*==\s*("[^"]*"|-?\d+(?:\.\d+)?)')
# A name compared with a literal (==, != or ~=), in either order.
LITERAL = r'"[^"\n]*"|-?\d+(?:\.\d+)?'
NAME_THEN_LITERAL = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z_][A-Za-z0-9_]*)\s*(?:==|!=|~=)\s*("
                               + LITERAL + r")")
LITERAL_THEN_NAME = re.compile(r"(" + LITERAL + r")\s*(?:==|!=|~=)\s*([A-Za-z_][A-Za-z0-9_]*)")
# A name that equals a literal (==), in either order.
EQUALS = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z_][A-Za-z0-9_]*)\s*==\s*(?:" + LITERAL + r")")
EQUALS_BACK = re.compile(r"(?:" + LITERAL + r")\s*==\s*([A-Za-z_][A-Za-z0-9_]*)")
# A key name that ID_LIKE misses: Hhold_key, IDSAM, hhnum, num_hh, ea_code.
KEY_NAME = re.compile(r"key|^id|id$|^hh|_hh($|_)|(^|_)ea($|_)")
# The in qualifier with a row number or a range of rows: "in 12", "in 5/9",
# "in 7/l", at the end of the command or before its options.
IN_ROWS = re.compile(r"(?<![A-Za-z0-9_`'])in\s+-?\d+(?:\s*/\s*(?:-?\d+|[fFlL]))?\s*(?:,|$)")


def _path_like(text: str) -> bool:
    return bool("\\" in text or PATH_START.match(text) or FILE_END.search(text))


def _key_name(name: str) -> bool:
    name = name.casefold()
    return bool(compare_inventory.ID_LIKE.search(name) or KEY_NAME.search(name))


def _key_value(value: str) -> bool:
    """True for a literal that a key name can hold: 4 or more characters
    with a digit."""
    text = value.strip().strip('"')
    return len(text) >= 4 and any(char.isdigit() for char in text)


def _fixes_records(line: str) -> bool:
    """True for a line that names a record by its ID: an identifier (the
    rule of compare_inventory.ID_LIKE) compared with a value of 4 or more
    characters.

    CHANGED (2026-10-29, evaluation landing): also a key name (_key_name)
    compared (==, != or ~=) with a literal of 4 or more characters that
    holds a digit, also inside inlist(), and a line that names rows with the
    in qualifier. The judge checker found real key names that ID_LIKE
    misses, such as a name that ends in "_key" or starts with "hh", and
    team lines that set the serial of one household by its row number. The
    name must look like a key: on the real team do-files, a rule on a
    literal of 6 or more characters alone also hid 923 lines of region
    codes, missing codes and industry codes."""
    if IN_ROWS.search(QUOTED.sub('""', line)):
        return True
    for name, value in COMPARED_TO.findall(line):
        if compare_inventory.ID_LIKE.search(name.casefold()) and len(value.strip('"')) >= 4:
            return True
    for name, values in compare_logic.INLIST.findall(line):
        items = [item.strip() for item in values.split(",")]
        if compare_inventory.ID_LIKE.search(name.casefold()) and any(
                len(item.strip('"')) >= 4 for item in items):
            return True
        if _key_name(name) and any(_key_value(item) for item in items):
            return True
    pairs = NAME_THEN_LITERAL.findall(line) + [
        (name, value) for value, name in LITERAL_THEN_NAME.findall(line)]
    return any(_key_name(name) and _key_value(value) for name, value in pairs)


def key_parts(text: str) -> tuple[frozenset[str], ...]:
    """The raw names that make hhid and pid in a do-file: one set for each,
    or one set when the two are equal.

    Added (2026-10-29, evaluation landing). A helper such as hh_str in
    "gen hhid = psu_str + hh_str" counts as the names that make it, from the
    first line that creates it. A name that comes back to itself, as in
    "rename hhid hh_raw" and "gen hhid = hh_raw", adds no part. A replace
    line adds parts only to a name
    that its create line made empty, as in "gen hhid = ." and then "replace
    hhid = ...". The judge checker found a team line that picks one
    household by two short codes, "if grappe == <n> & menage == <n>", where
    hhid is made of grappe and menage."""
    makes: dict[str, list[str]] = {}
    for line in compare_logic.logical_lines(text):
        parsed = compare_logic.parse_line(line)
        for name in parsed.creates:
            makes.setdefault(name, list(parsed.values))
        for name in parsed.assigns:
            if name in makes and not makes[name]:
                makes[name] = [value for value in parsed.values if value != name]

    def raw(name: str, seen: set[str]) -> set[str]:
        if name in seen or name not in makes:
            return {name}
        seen.add(name)
        found: set[str] = set()
        for part in makes[name]:
            found |= raw(part, seen)
        return found

    sets = []
    for variable in sorted(compare_logic.ID_BLOCKS):
        if variable in makes:
            parts = frozenset(raw(variable, set()) - {variable})
            if parts and parts not in sets:
                sets.append(parts)
    return tuple(sets)


def _picks_one_record(line: str, keys: Sequence[frozenset[str]]) -> bool:
    """True for a line that sets each part of a key (key_parts) equal to a
    literal, also inside inlist()."""
    if not keys:
        return False
    plain = QUOTED.sub('""', line)
    equal = set(EQUALS.findall(line)) | set(EQUALS_BACK.findall(line))
    equal |= {name for name, _ in compare_logic.INLIST.findall(plain)}
    return any(parts <= equal for parts in keys)


def shown(block: Block | None, keys: Sequence[frozenset[str]] = ()) -> str:
    """A coding as the judge sees it: the code with no comment, a line that
    fixes single records left out, and each path as <path>.

    CHANGED (2026-10-29, evaluation landing): also a line that sets every
    part of the household or person key (``keys``) equal to a literal."""
    if block is None or not block.code:
        return NO_CODE
    lines = []
    for line in block.code:
        if _fixes_records(line) or _picks_one_record(line, keys):
            lines.append(FIX_LINE)
            continue
        lines.append(QUOTED.sub(lambda match: f'"{PATH_WORD}"' if _path_like(match.group(1))
                                else match.group(0), line))
    return "\n".join(lines)


# The folder of the contracts below schema_catalog.ROOT, and the key of the
# GLD knowledge in a contract.
CONTRACT_FOLDER = "contract schema"
KNOWLEDGE_KEY = "x-gld"
# The parts of the contract that speak about the proposal language, the card
# or earlier surveys, and not about GLD. The judge does not get them.
LEFT_OUT = ("schema_version", "source", "module", "prerequisites", "family",
            "related_variables_semantics", "source_binding_policy",
            "literal_constraint_basis", "policy_precedence", "allowed_strategies",
            "historical_observations", "enforcement_note", "operations",
            "guidance_metadata_overrides")


def gld_definition(variable: str) -> dict[str, Any]:
    """The GLD definition of a variable: the knowledge of its contract, the
    file that the fill reads (payload_builder._schema_packet), with the parts
    of LEFT_OUT taken out. {} when the file is missing."""
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", variable):
        return {}
    import schema_catalog  # noqa: PLC0415

    record = read_json(schema_catalog.ROOT / CONTRACT_FOLDER / f"contract_{variable}.json")
    knowledge = record.get(KNOWLEDGE_KEY) if isinstance(record, Mapping) else None
    if not isinstance(knowledge, Mapping):
        return {}
    return {key: value for key, value in knowledge.items() if key not in LEFT_OUT}


class RawFacts:
    """The labels of the raw variables of a copy. It reads the metadata of
    the assembled dataset (no data row) and the questions of the saved
    finds, once."""

    def __init__(self, copy: Path) -> None:
        self.copy = copy
        self._labels: dict[str, str] | None = None
        self._codes: dict[str, dict[str, str]] = {}
        self._questions: dict[str, list[dict[str, Any]]] = {}
        self.problem: str | None = None

    def _harmonization(self) -> Path:
        import question_index  # noqa: PLC0415

        return Path(question_index.harmonization_folder(self.copy))

    def _load(self) -> None:
        if self._labels is not None:
            return
        self._labels = {}
        try:
            work = self._harmonization()
        except Exception as error:  # noqa: BLE001 - the facts are optional
            self.problem = type(error).__name__
            return
        dataset = work.parent / "harmonization-prep" / "assembly" / "assembled.dta"
        if not dataset.is_file():
            self.problem = "the copy has no assembled dataset"
        else:
            try:
                meta = compare_inventory.read_dataset(dataset, "assembly")
                self._labels = dict(meta.labels)
                self._codes = dict(meta.value_labels)
            except Exception as error:  # noqa: BLE001 - the facts are optional
                self.problem = (f"the assembled dataset cannot be read "
                                f"({type(error).__name__})")
        self._questions = _finds(work)

    @property
    def columns(self) -> set[str]:
        self._load()
        return set(self._labels or {})

    def facts(self, blocks: Sequence[Block | None]) -> list[dict[str, Any]]:
        """The facts of the raw variables that the blocks read, at most
        MAX_RAW: the most used first, then by name. The list goes by name,
        never by side."""
        columns = self.columns
        uses: Counter[str] = Counter()
        for block in blocks:
            for line in (block.code if block is not None else []):
                # Every name of the line, also one before a "(" as in
                # "recode q5 (1 = 1)". compare_logic.words leaves those out.
                plain = QUOTED.sub(" ", line)
                uses.update(word for word in compare_logic.WORD.findall(plain)
                            if word in columns)
        names = sorted(uses, key=lambda name: (-uses[name], name.casefold(), name))
        found = []
        for name in names[:MAX_RAW]:
            codes = self._codes.get(name) or {}
            item: dict[str, Any] = {
                "name": name, "label": (self._labels or {}).get(name, ""),
                "value_labels": [{"code": code, "label": label}
                                 for code, label in list(codes.items())[:MAX_CODES]]}
            if len(codes) > MAX_CODES:
                item["more_codes"] = len(codes) - MAX_CODES
            questions = self._questions.get(name)
            if questions:
                item["questions"] = questions[:MAX_QUESTIONS]
            found.append(item)
        return found


def _finds(work: Path) -> dict[str, list[dict[str, Any]]]:
    """The questions of the saved finds of the copy, by column: a column
    gets the questions of each shortlist entry that lists it."""
    found: dict[str, list[dict[str, Any]]] = {}
    seen: dict[str, set[str]] = {}
    for path in sorted((work / "sections").glob("*/find/*.json")):
        record = read_json(path)
        find = record.get("find") if isinstance(record, Mapping) else None
        if not isinstance(find, Mapping):
            continue
        questions = {item["id"]: item for item in find.get("questions") or []
                     if isinstance(item, Mapping) and isinstance(item.get("id"), str)}
        shortlist = find.get("shortlist")
        for entry in (shortlist.values() if isinstance(shortlist, Mapping) else []):
            if not isinstance(entry, Mapping):
                continue
            for column in entry.get("columns") or []:
                for qid in entry.get("question_ids") or []:
                    question = questions.get(qid)
                    if not isinstance(column, str) or question is None:
                        continue
                    if qid in seen.setdefault(column, set()):
                        continue
                    seen[column].add(qid)
                    found.setdefault(column, []).append(_question_view(question))
    return found


def _question_view(question: Mapping[str, Any]) -> dict[str, Any]:
    text = question.get("text_en") or question.get("text_original") or question.get("text")
    view: dict[str, Any] = {"id": question.get("printed_id") or question.get("id"),
                            "page": question.get("page"), "text": text}
    for key in ("universe", "routing"):
        if question.get(key):
            view[key] = question[key]
    options = [{"code": option.get("code"),
                "label": option.get("text_en") or option.get("text_original")
                or option.get("label")}
               for option in question.get("options") or [] if isinstance(option, Mapping)]
    if options:
        view["options"] = options[:MAX_CODES]
    return view


def opening(survey: str, entry: Entry, definition: Mapping[str, Any],
            facts: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The first message of the judge of one variable."""
    first, second = ((entry.proposal, entry.team) if proposal_is_a(survey, entry.variable)
                     else (entry.team, entry.proposal))
    return {"message_type": TASK, "survey": survey, "variable": entry.variable,
            "request_limit": REQUESTS_PER_VARIABLE,
            "gld_definition": dict(definition), "raw_variables": list(facts),
            "coding_a": shown(first, entry.keys), "coding_b": shown(second, entry.keys)}


# ---------------------------------------------------------------------------
# the judge session
# ---------------------------------------------------------------------------


def tool_schema() -> dict[str, Any]:
    return {
        "name": TOOL,
        "description": "Give the verdict on the two codings of the variable. Call it once.",
        "input_schema": {
            "type": "object",
            "properties": {
                "verdict": {"type": "string", "enum": list(VERDICTS)},
                "reason": {"type": "string", "minLength": 1, "maxLength": MAX_REASON,
                           "description": ("At most three short sentences in plain words. "
                                           "No respondent value.")},
                "cause": {"type": "string", "enum": list(CAUSES)},
                "lesson": {"type": "string", "maxLength": MAX_LESSON,
                           "description": ("One general sentence for a_right, b_right and "
                                           "both_wrong. Empty for both_acceptable and "
                                           "cannot_tell.")},
            },
            "required": ["verdict", "reason", "cause", "lesson"],
            "additionalProperties": False,
        },
    }


def check_answer(arguments: Any) -> dict[str, str]:
    """The answer of one give_verdict call. A fault raises JudgeError."""
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except ValueError:
            raise JudgeError("The arguments are not one JSON object.") from None
    if not isinstance(arguments, Mapping):
        raise JudgeError("Send one object with verdict, reason, cause and lesson.")
    verdict = arguments.get("verdict")
    if verdict not in VERDICTS:
        raise JudgeError("Give verdict, one of: " + ", ".join(VERDICTS) + ".")
    cause = arguments.get("cause")
    if cause not in CAUSES:
        raise JudgeError("Give cause, one of: " + ", ".join(CAUSES) + ".")
    reason = arguments.get("reason")
    reason = " ".join(reason.split()) if isinstance(reason, str) else ""
    if not reason:
        raise JudgeError("Give a reason in plain words.")
    if len(reason) > MAX_REASON:
        raise JudgeError(f"The reason has {len(reason)} characters. Give at most {MAX_REASON}.")
    lesson = arguments.get("lesson")
    lesson = " ".join(lesson.split()) if isinstance(lesson, str) else ""
    if verdict in ("both_acceptable", "cannot_tell"):
        lesson = ""
    elif not lesson:
        raise JudgeError(f"Give one lesson sentence for the verdict {verdict}.")
    if len(lesson) > MAX_LESSON:
        raise JudgeError(f"The lesson has {len(lesson)} characters. Give at most {MAX_LESSON}.")
    return {"verdict": verdict, "reason": reason, "cause": cause, "lesson": lesson}


class Session:
    """The judge of one variable: at most REQUESTS_PER_VARIABLE requests
    with the tool give_verdict only. run() gives the checked answer, or None
    when the judge gave no valid answer. A gateway error and a Ctrl-C go up."""

    def __init__(self, text: str, *, survey: str, variable: str, results: Path,
                 runner_factory: Callable[..., Any] | None) -> None:
        import readiness_chat  # noqa: PLC0415
        import section_session  # noqa: PLC0415
        import session_limits  # noqa: PLC0415

        self.runtime = section_session
        self.text = text
        self.answer: dict[str, str] | None = None
        self.refusal: str | None = None
        self.requests = 0
        self.tools = [tool_schema()]
        self.log = section_session.ValueFreeRequestLog(
            results / REQUEST_LOG, agent=AGENT, section="evaluation", variable=variable,
            attempt_id=hashlib.sha256(text.encode("utf-8")).hexdigest()[:16],
            output_root=results)
        build = runner_factory or readiness_chat.build_runner
        self.runner = section_session.build_signed_in(
            build, self._tell, readiness_chat.start_clock(), "company",
            PROMPT.read_text(encoding="utf-8"), self.tools, self.dispatch,
            observer=self._observe)
        section_session.set_prompt_cache_key(
            self.runner, section_session.prompt_cache_key(survey, f"{variable}-judge"))
        section_session.set_server_retries(self.runner, session_limits.SERVER_RETRIES)
        configure = getattr(self.runner, "configure_limits", None)
        if not callable(configure):
            raise JudgeError("The model runner does not take a request limit.")
        configure(max_requests=REQUESTS_PER_VARIABLE, should_stop=self.should_stop)
        self.budget_error = getattr(readiness_chat, "BudgetExceeded", None)

    @staticmethod
    def _tell(**fields: Any) -> None:
        notice = fields.get("notice")
        if notice:
            say(str(notice))

    def should_stop(self) -> bool:
        return self.answer is not None or self.requests >= REQUESTS_PER_VARIABLE

    def dispatch(self, name: str, arguments: Any) -> str:
        if self.answer is not None:
            return self.runtime._canonical_json(
                {"status": "stopped", "reason": "The answer is already accepted."})
        if name != TOOL:
            return self.runtime.unknown_tool_reply(self.tools)
        try:
            self.answer = check_answer(arguments)
        except JudgeError as error:
            self.refusal = str(error)
            return self.runtime._canonical_json({"status": "refused", "reason": str(error)})
        return self.runtime._canonical_json({"status": "accepted"})

    def _observe(self, record: Mapping[str, Any]) -> None:
        self.requests += 1
        entry = dict(record)
        entry.pop("server_retry", None)
        self.log(entry)

    def _turn(self, text: str) -> None:
        try:
            self.runner.run_turn(text, retry_text=lambda: self.text)
        except Exception as error:
            if self.budget_error is not None and isinstance(error, self.budget_error):
                return
            raise

    def run(self) -> dict[str, str] | None:
        self._turn(self.text)
        if self.answer is None and self.requests < REQUESTS_PER_VARIABLE:
            # A plain text answer ends the turn with no call. A refused call
            # gets its repair in the same turn from the gateway runner, and in
            # this turn from a runner that answers one request for each turn.
            self._turn(json.dumps({"message_type": REPAIR_TASK,
                                   "problem": self.refusal or NO_CALL,
                                   "ask": REPAIR_ASK}, ensure_ascii=False))
        return self.answer

    @property
    def used(self) -> int:
        try:
            counted = int(dict(self.runner.usage()).get("requests", 0))
        except Exception:  # noqa: BLE001 - the log count stays
            counted = 0
        return max(self.requests, counted)


def mapped(verdict: str, proposal_first: bool) -> str:
    """The verdict with the sides named: coding A and coding B back to the
    proposal and the team."""
    if verdict == "a_right":
        return PROPOSAL_RIGHT if proposal_first else TEAM_RIGHT
    if verdict == "b_right":
        return TEAM_RIGHT if proposal_first else PROPOSAL_RIGHT
    return {"both_acceptable": BOTH_ACCEPTABLE, "both_wrong": BOTH_WRONG,
            "cannot_tell": CANNOT_TELL}[verdict]


def lesson_for(verdict: str) -> str | None:
    """A lesson goes to the agents when the team is right or both are wrong,
    and to the team notes when the proposal is right."""
    if verdict in (TEAM_RIGHT, BOTH_WRONG):
        return FOR_AGENTS
    if verdict == PROPOSAL_RIGHT:
        return FOR_TEAM
    return None


# ---------------------------------------------------------------------------
# the judge stage
# ---------------------------------------------------------------------------


class Judgement:
    """judge.json of one start: the verdicts kept from an earlier start, the
    verdicts of this start and the request counts."""

    def __init__(self, results: Path, survey: str, requests_left: int) -> None:
        self.path = results / JUDGE_FILE
        self.survey = survey
        self.requests_left = requests_left
        self.started = _now()
        old = read_json(self.path)
        old = old if isinstance(old, Mapping) else {}
        total = old.get("requests_total")
        self.before = total if isinstance(total, int) and not isinstance(total, bool) else 0
        self.old = {item["variable"]: dict(item) for item in old.get("entries") or []
                    if isinstance(item, Mapping) and isinstance(item.get("variable"), str)}
        self.entries: dict[str, dict[str, Any]] = {}
        self.used = 0
        self.status = FAILED
        self.stop: str | None = STOP_RUNNING

    def kept(self, entry: Entry) -> dict[str, Any] | None:
        """The verdict of an earlier start when the blocks did not change."""
        item = self.old.get(entry.variable)
        if item and item.get("blocks_sha256") == entry.sha256 and item.get("verdict"):
            return item
        return None

    def save(self, order: Sequence[str]) -> None:
        """Write judge.json, with the entries in the order of the names."""
        write_json(self.path, {
            "status": self.status, "stop": self.stop, "survey": self.survey,
            "requests_used": self.used, "requests_total": self.before + self.used,
            "requests_left": self.requests_left, "started_utc": self.started,
            "saved_utc": _now(),
            "entries": [self.entries[name] for name in order if name in self.entries]})

    def close(self, stop: str) -> None:
        """judge.json of a stage that judged nothing: the stop, no request
        in this start, and the verdicts of an earlier start as they were."""
        self.stop = stop
        self.entries = dict(self.old)
        self.save(list(self.old))


def _free_verdict(entry: Entry) -> dict[str, Any]:
    verdict = SAME if entry.mark == SAME else NO_PROPOSAL
    return {"variable": entry.variable, "verdict": verdict, "reason": "", "cause": None,
            "lesson": "", "lesson_for": None, "requests": 0, "judge_verdict": None,
            "proposal_side": None, "blocks_sha256": entry.sha256}


def judge_stage(copy: Path, survey: Path, results: Path, requests_left: int, *,
                runner_factory: Callable[..., Any] | None = None) -> int:
    """The compare, then the judge, of one survey. The exit code of the
    stage."""
    results.mkdir(parents=True, exist_ok=True)
    name, team, _gld = find_key(survey)
    judgement = Judgement(results, name, requests_left)
    if team is None:
        write_json(results / COMPARE_FILE, _compare_record(
            NO_KEY, name, [], "The survey has no team do-file in Programs."))
        judgement.close(NO_KEY)
        say(f"{name}: no team do-file, so there is nothing to compare.")
        return EXIT_NO_KEY
    index = read_index(results / INDEX_FILE)
    proposed = results / PROPOSED_FILE
    if index is None or not proposed.is_file():
        missing = INDEX_FILE if index is None else PROPOSED_FILE
        write_json(results / COMPARE_FILE, _compare_record(
            NO_RUN, name, [], f"The results have no {missing}."))
        judgement.close(NO_RUN)
        say(f"{name}: the results have no {missing}, so there is nothing to compare.")
        return EXIT_NO_KEY
    try:
        entries = compare(compare_logic.read_do_text(team),
                          compare_logic.read_do_text(proposed), index, results / DRAFTS)
    except (OSError, ValueError) as error:
        write_json(results / COMPARE_FILE, _compare_record(
            FAILED, name, [], f"A do-file cannot be read ({type(error).__name__})."))
        judgement.close(FAILED)
        say(f"{name}: a do-file cannot be read ({type(error).__name__}).")
        return EXIT_ERROR
    write_json(results / COMPARE_FILE, _compare_record(COMPARED, name, entries))
    marks = Counter(entry.mark for entry in entries)
    say(f"{name}: {_count(len(entries), 'variable')} compared: "
        + ", ".join(f"{marks[mark]} {mark}" for mark in MARKS if marks[mark]) + ".")
    code = _judge(copy, name, results, entries, judgement,
                  runner_factory or RUNNER_FACTORY)
    write_review(results, name, entries, judgement.entries)
    return code


def _judge(copy: Path, name: str, results: Path, entries: Sequence[Entry],
           judgement: Judgement, runner_factory: Callable[..., Any] | None) -> int:
    order = [entry.variable for entry in entries]
    todo = []
    for entry in entries:
        if entry.kind != AGENT_KIND:
            continue
        if entry.mark not in JUDGED_MARKS:
            judgement.entries[entry.variable] = _free_verdict(entry)
        elif (kept := judgement.kept(entry)) is not None:
            judgement.entries[entry.variable] = kept
        else:
            todo.append(entry)
    judgement.save(order)
    if todo:
        say(f"{_count(len(todo), 'variable')} to judge, with at most "
            f"{len(todo) * REQUESTS_PER_VARIABLE} requests.")
    facts = RawFacts(copy)
    told = False
    for number, entry in enumerate(todo):
        # Two requests stay free for each variable: the answer and a repair.
        if judgement.used + REQUESTS_PER_VARIABLE > judgement.requests_left:
            judgement.status, judgement.stop = LIMIT, STOP_LIMIT.format(variable=entry.variable)
            judgement.save(order)
            say(f"The request limit stops the judge before {entry.variable}. The next "
                f"start judges the other {_count(len(todo) - number, 'variable')}.")
            return EXIT_LIMIT
        facts_of = facts.facts([entry.team, entry.proposal])
        if facts.problem and not told:
            told = True
            say(f"The judge gets no raw labels: {facts.problem}.")
        text = json.dumps(opening(name, entry, gld_definition(entry.variable), facts_of),
                          ensure_ascii=False, sort_keys=True)
        session = None
        try:
            session = Session(text, survey=name, variable=entry.variable, results=results,
                              runner_factory=runner_factory)
            answer = session.run()
        except KeyboardInterrupt:
            judgement.used += session.used if session is not None else 0
            judgement.stop = STOP_CTRL_C
            judgement.save(order)
            say(STOP_CTRL_C)
            return EXIT_STOPPED
        except Exception as error:  # noqa: BLE001 - one line, then the stage stops
            judgement.used += session.used if session is not None else 0
            import readiness_chat  # noqa: PLC0415

            fault = readiness_chat.gateway_fault(error) or type(error).__name__
            judgement.stop = STOP_ERROR.format(error=fault)
            judgement.save(order)
            say(f"{entry.variable}: " + judgement.stop)
            return EXIT_ERROR
        used = session.used
        judgement.used += used
        first = proposal_is_a(name, entry.variable)
        if answer is None:
            answer = {"verdict": "cannot_tell", "reason": NO_ANSWER, "cause": "other",
                      "lesson": ""}
        verdict = mapped(answer["verdict"], first)
        judgement.entries[entry.variable] = {
            "variable": entry.variable, "verdict": verdict, "reason": answer["reason"],
            "cause": answer["cause"], "lesson": answer["lesson"],
            "lesson_for": lesson_for(verdict) if answer["lesson"] else None,
            "requests": used, "judge_verdict": answer["verdict"],
            "proposal_side": "A" if first else "B", "blocks_sha256": entry.sha256}
        judgement.save(order)
        say(f"{entry.variable}: {VERDICT_WORDS[verdict]} ({_count(used, 'request')})")
    judgement.status, judgement.stop = DONE, None
    judgement.save(order)
    say(f"The judge is done. It used {_count(judgement.used, 'request')} in this start.")
    return EXIT_DONE


# ---------------------------------------------------------------------------
# review.md
# ---------------------------------------------------------------------------


def _fence(text: str) -> list[str]:
    fence = "~~~~" if "```" in text else "```"
    return [f"{fence}stata", text.rstrip("\n"), fence]


def write_review(results: Path, survey: str, entries: Sequence[Entry],
                 verdicts: Mapping[str, Mapping[str, Any]]) -> None:
    """review.md: each variable with its mark, its verdict, the reason, the
    cause, the lesson and the two blocks. The variables where the team is
    right or both are wrong come first."""
    def first(entry: Entry) -> bool:
        return (verdicts.get(entry.variable) or {}).get("verdict") in (TEAM_RIGHT, BOTH_WRONG)

    ordered = [entry for entry in entries if first(entry)] + [
        entry for entry in entries if not first(entry)]
    counts = Counter((verdicts.get(entry.variable) or {}).get("verdict") for entry in entries
                     if entry.kind == AGENT_KIND)
    lines = [f"# {survey}: the proposal and the team's do-file", "",
             "Each GLD variable with its mark, the verdict of the judge and the two "
             "blocks. The variables where the team is right or both are wrong come first. "
             "Code builds the variables of kind code, and the judge does not look at them.",
             ""]
    lines.append(AGENT_LINE + ", ".join(
        f"{counts[verdict]} {verdict}" for verdict in COLUMNS if counts[verdict]) + (
        f", {counts[None]} {NOT_JUDGED}" if counts[None] else "") + ".")
    for entry in ordered:
        item = verdicts.get(entry.variable) or {}
        verdict = item.get("verdict")
        source = SOURCE_WORDS[entry.source] if entry.kind == AGENT_KIND else ""
        lines += ["", f"## {entry.variable}", "",
                  f"- Mark: {entry.mark}. {source}".rstrip()]
        if entry.kind != AGENT_KIND:
            lines.append("- Verdict: none. Code builds this variable.")
        elif verdict:
            lines.append(f"- Verdict: {VERDICT_WORDS.get(verdict, verdict)}")
        else:
            lines.append(f"- Verdict: {NOT_JUDGED}.")
        if item.get("reason"):
            lines.append(f"- Reason: {item['reason']}")
        if item.get("cause"):
            lines.append(f"- Cause: {str(item['cause']).replace('_', ' ')}")
        if item.get("lesson"):
            where = ("Lesson for the agents" if item.get("lesson_for") == FOR_AGENTS
                     else "Note for the team" if item.get("lesson_for") == FOR_TEAM
                     else "Lesson")
            lines.append(f"- {where}: {item['lesson']}")
        lines += ["", "The proposal:", ""]
        lines += _fence(entry.proposal.text) if entry.proposal else ["No block."]
        if entry.team is not None and entry.team.lines:
            start, end = entry.team.lines
            lines += ["", f"The team (lines {start} to {end} of the team's do-file):", ""]
            lines += _fence(entry.team.text)
        else:
            lines += ["", "The team:", "", "No block."]
    _write_text(results / REVIEW_FILE, "\n".join(lines) + "\n")


# ---------------------------------------------------------------------------
# the summary of a batch
# ---------------------------------------------------------------------------


def batch_stops(batch: Path) -> dict[str, str]:
    """The stop of each survey of batch.json, in words: the stop reason, or
    "not judged yet" for a survey with no stop. {} with no batch.json."""
    record = read_json(batch / BATCH_FILE)
    surveys = record.get("surveys") if isinstance(record, Mapping) else None
    found: dict[str, str] = {}
    for entry in surveys if isinstance(surveys, list) else []:
        if not isinstance(entry, Mapping) or not isinstance(entry.get("survey"), str):
            continue
        stop = entry.get("stop")
        found[entry["survey"]] = (str(stop) if stop else
                                  "judged" if entry.get("state") == "judged" else NOT_JUDGED)
    return found


def _whole(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return 0
    return value


def batch_entries(batch: Path) -> dict[str, Mapping[str, Any]]:
    """The entry of each survey of batch.json, by survey name. {} with no
    batch.json. Added (2026-10-29, token log)."""
    record = read_json(batch / BATCH_FILE)
    surveys = record.get("surveys") if isinstance(record, Mapping) else None
    surveys = surveys if isinstance(surveys, list) else []
    return {entry["survey"]: entry for entry in surveys
            if isinstance(entry, Mapping) and isinstance(entry.get("survey"), str)}


def stage_tokens(entry: Mapping[str, Any] | None, stage: str) -> dict[str, int]:
    """The sums of the token logs of one stage of a survey entry of
    batch.json, over all starts. Added (2026-10-29, token log)."""
    stages = (entry or {}).get("stages")
    held = stages.get(stage) if isinstance(stages, Mapping) else None
    tokens = held.get("tokens") if isinstance(held, Mapping) else None
    tokens = tokens if isinstance(tokens, Mapping) else {}
    return {key: _whole(tokens.get(key)) for key in TOKEN_SUMS}


def survey_tokens(entry: Mapping[str, Any] | None) -> dict[str, int]:
    """The sums of the token logs of all the steps of one survey."""
    total = {key: 0 for key in TOKEN_SUMS}
    for stage, _words in TOKEN_STEPS:
        for key, value in stage_tokens(entry, stage).items():
            total[key] += value
    return total


def token_gaps(entry: Mapping[str, Any] | None) -> int:
    """The starts of a step of one survey whose token log did not agree with
    the count of requests of the step (token_gaps of batch.json)."""
    stages = (entry or {}).get("stages")
    found = 0
    for held in (stages.values() if isinstance(stages, Mapping) else []):
        gaps = held.get("token_gaps") if isinstance(held, Mapping) else None
        found += len(gaps) if isinstance(gaps, list) else 0
    return found


def review_token_line(entry: Mapping[str, Any] | None) -> str:
    """The line of the review page with the tokens of each step of the
    survey. Added (2026-10-29, token log)."""
    parts = []
    for stage, _words in TOKEN_STEPS:
        tokens = stage_tokens(entry, stage)
        parts.append(f"{STEP_SHORT[stage]} used {_count(tokens['requests'], 'request')}, "
                     f"{tokens['input']:,} input tokens ({tokens['cached_input']:,} of "
                     f"them cached) and {tokens['output']:,} output tokens.")
    return f"{REVIEW_TOKENS} " + " ".join(parts)


def add_review_tokens(results: Path, entry: Mapping[str, Any] | None) -> None:
    """Put the token line into the review page of a survey, after the line of
    the agent variables. A token line of an earlier summary gets the new
    numbers. A survey with no review page gets nothing. Added (2026-10-29,
    token log): the judge writes the page before the batch adds up the token
    log of the judge, so the summary writes the line."""
    path = results / REVIEW_FILE
    if not path.is_file():
        return
    lines = path.read_text(encoding="utf-8").splitlines()
    line = review_token_line(entry)
    for number, text in enumerate(lines):
        if text.startswith(REVIEW_TOKENS):
            lines[number] = line
            break
    else:
        after = next((number + 1 for number, text in enumerate(lines)
                      if text.startswith(AGENT_LINE)), len(lines))
        lines[after:after] = ["", line]
    _write_text(path, "\n".join(lines) + "\n")


def _cell(value: Any) -> str:
    """A cell of a table: a count with a comma between the thousands."""
    return f"{value:,}" if isinstance(value, int) and not isinstance(value, bool) else str(value)


def run_summary(batch: Path) -> int:
    """summary.md and lessons.md of a batch folder, from results/<SURVEY>.

    CHANGED (2026-10-29, evaluation landing): a survey of batch.json with no
    compare and no judge gets its row too, with its stop in the Status
    column. Before, a survey that stopped at prep or at the run had no
    row. SIMPLE.md asks for one row for each survey.

    CHANGED (2026-10-29, token log): the Requests column counts the lines of
    the token logs of all the steps of the survey, from batch.json. Before,
    it counted the requests of the judge only. The columns Input tokens,
    Cached input tokens and Output tokens follow it, and the Total row adds
    them up. The table "Tokens by step" gives prep, the run and the judge of
    the whole batch, and each review page gets its token line. Owner,
    2026-10-29: "Can we also calculate the tokens for each request
    religiously so we have the total tokens".

    CHANGED (2026-10-29, prep count): the batch now counts the lines of the
    token logs of prep as the requests of prep, so the sentence about the
    screen lines says so. The sentence of the table "Tokens by step" got
    its verb."""
    folder = batch / "results"
    rows: list[list[Any]] = []
    lessons: dict[str, dict[str, dict[str, list[Any]]]] = {}
    stops = batch_stops(batch)
    entries = batch_entries(batch)
    found = {path.name: path for path in (folder.iterdir() if folder.is_dir() else [])
             if path.is_dir()}
    for name in sorted(set(found) | set(stops)):
        survey = found.get(name) or folder / name
        tokens = survey_tokens(entries.get(name))
        token_cells = [tokens[key] for key in TOKEN_FIELDS]
        judge = read_json(survey / JUDGE_FILE)
        compared = read_json(survey / COMPARE_FILE)
        if not isinstance(judge, Mapping) and not isinstance(compared, Mapping):
            if name in stops:
                rows.append([name, 0, *(0 for _ in COLUMNS), *token_cells, stops[name]])
            continue
        judge = judge if isinstance(judge, Mapping) else {}
        compared = compared if isinstance(compared, Mapping) else {}
        items = [item for item in judge.get("entries") or [] if isinstance(item, Mapping)]
        counts = Counter(item.get("verdict") for item in items)
        agents = sum(1 for item in compared.get("entries") or []
                     if isinstance(item, Mapping) and item.get("kind") == AGENT_KIND)
        status = (judge.get("status") if compared.get("status") == COMPARED
                  else compared.get("status")) or ""
        rows.append([survey.name, agents, *(counts.get(verdict, 0) for verdict in COLUMNS),
                     *token_cells, status])
        if name in entries:
            add_review_tokens(survey, entries[name])
        for item in items:
            where, text = item.get("lesson_for"), item.get("lesson")
            if where not in (FOR_AGENTS, FOR_TEAM) or not isinstance(text, str) or not text:
                continue
            group = lessons.setdefault(str(item.get("variable")), {}).setdefault(where, {})
            key = " ".join(text.casefold().split())
            group.setdefault(key, [text, []])[1].append(survey.name)
    heads = ["Survey", "Compared", "Same", "Proposal right", "Both acceptable", "Team right",
             "Both wrong", "Cannot tell", "No proposal", *TOKEN_HEADS, "Status"]
    lines = ["# Evaluation summary", "",
             "One row for each survey. Compared counts the agent variables of the compare. "
             "The verdict columns count the verdicts so far, so a survey that stopped at the "
             "request limit has fewer verdicts than variables. A survey that stopped before "
             "the judge has its stop in the Status column.", "",
             "Requests and the token columns add up the token logs of prep, the run and the "
             "judge of each survey, over all starts. A token log has one line for each model "
             "request. The input tokens include the cached input tokens.", "",
             "The screen line \"The survey used ... requests\" counts the lines of the token "
             "logs of prep. For the run and the judge, it counts the requests of eval.json and "
             "judge.json. A step with no count counts its whole reservation. That is a token log "
             "of prep that the batch cannot read, or a run or a judge that wrote no record. The "
             "screen line \"Used ... requests\" counts one start only.", "",
             "| " + " | ".join(heads) + " |",
             "|---|" + "---:|" * (len(heads) - 2) + "---|"]
    for row in rows:
        lines.append("| " + " | ".join(_cell(value) for value in row) + " |")
    totals = [sum(row[index] for row in rows) for index in range(1, len(heads) - 1)]
    lines.append("| Total | " + " | ".join(_cell(value) for value in totals) + " | |")
    lines += ["", "## Tokens by step", "",
              "Each row adds up one step over all the surveys of the batch and all starts.", "",
              "| Step | " + " | ".join(TOKEN_HEADS) + " |",
              "|---|" + "---:|" * len(TOKEN_HEADS)]
    for stage, words in TOKEN_STEPS:
        step = {key: sum(stage_tokens(entry, stage)[key] for entry in entries.values())
                for key in TOKEN_FIELDS}
        lines.append(f"| {words} | " + " | ".join(_cell(step[key]) for key in TOKEN_FIELDS)
                     + " |")
    no_usage = sum(stage_tokens(entry, stage)["no_usage"]
                   for entry in entries.values() for stage, _words in TOKEN_STEPS)
    if no_usage:
        lines += ["", f"{_count(no_usage, 'request')} got no usage from the gateway (an "
                  "error, a Ctrl-C or an answer with no usage block). Each one counts in "
                  "Requests with 0 tokens."]
    gaps = sum(token_gaps(entry) for entry in entries.values())
    if gaps:
        lines += ["", f"{_count(gaps, 'start')} of a step had a token log whose count of "
                  "lines differs from the count of requests of the step. The batch printed "
                  "a flag line for each one, and batch.json keeps each one under token_gaps."]
    _write_text(batch / SUMMARY_FILE, "\n".join(lines) + "\n")
    page = ["# Lessons", "",
            "The lessons for the agents come from a verdict \"team right\" or \"both wrong\". "
            "The notes for the team come from a verdict \"proposal right\". Read them before "
            "a change to a contract."]
    for variable in sorted(lessons, key=str.casefold):
        page += ["", f"## {variable}"]
        for where, head in ((FOR_AGENTS, "Lessons for the agents"),
                            (FOR_TEAM, "Notes for the team")):
            found = lessons[variable].get(where)
            if not found:
                continue
            page += ["", f"{head}:", ""]
            for text, surveys in found.values():
                page.append(f"- {text} ({', '.join(surveys)})")
    if not lessons:
        page += ["", "No lesson yet."]
    _write_text(batch / LESSONS_FILE, "\n".join(page) + "\n")
    say(f"Summary: {batch / SUMMARY_FILE}")
    say(f"Lessons: {batch / LESSONS_FILE}")
    return EXIT_DONE


# ---------------------------------------------------------------------------
# the command
# ---------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="eval_judge.py",
        description="Compare the team's do-file with the proposal, and judge each difference.")
    parser.add_argument("copy", nargs="?", type=Path,
                        help="the copy of the survey (copies/<SURVEY>)")
    parser.add_argument("--check", type=Path, metavar="SURVEY",
                        help="find the team's do-file of the survey and write check.json")
    parser.add_argument("--summary", type=Path, metavar="BATCH",
                        help="write summary.md and lessons.md of a batch folder")
    parser.add_argument("--survey", type=Path, help="the real survey folder")
    parser.add_argument("--results", type=Path, help="the results folder of the survey")
    parser.add_argument("--requests-left", type=int, dest="requests_left",
                        help="the most requests that this stage may use")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as stop:
        return EXIT_DONE if stop.code in (0, None) else EXIT_ERROR
    try:
        if args.summary is not None:
            return run_summary(args.summary)
        if args.check is not None:
            if args.results is None:
                say("Give --results with --check.")
                return EXIT_ERROR
            return run_check(args.check, args.results)
        if args.copy is None or args.survey is None or args.results is None \
                or args.requests_left is None:
            say("Give the copy, --survey, --results and --requests-left.")
            return EXIT_ERROR
        return judge_stage(args.copy, args.survey, args.results, args.requests_left)
    except KeyboardInterrupt:
        say(STOP_CTRL_C)
        return EXIT_STOPPED


if __name__ == "__main__":
    sys.exit(main())
