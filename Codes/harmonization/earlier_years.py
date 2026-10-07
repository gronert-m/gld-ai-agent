"""The earlier GLD years of a survey: a read-only tool of the [s] card agent.

Added (2026-10-06, earlier years). Owner, 2026-10-06: "we need to have an
agent that can look at previous GLD years for that country, and so if we
ask, how did it harmonize in that year, then we can determine... so we can
look at the do file, and it can run a variable profile to determine waht
the variable is...". The design is earlier-years-DESIGN.md of 2026-10-06.
The owner took its recommended answers: code looks in the country folder,
and GLD_EARLIER_ROOT names another folder; the tool lives in [s] on every
card and not in the fill; the same survey name is the default, and another
survey name of the country is used only when the person names it; a
look-up needs no typed yes.

Code runs the chain, and the model only reads the result. Code finds the
other years of the same country and survey, takes the newest GLD version
of a year, and cuts the ``*<_var_>`` block of its do-file with the line
numbers. It finds the raw columns and the helpers of the block, profiles
the raw columns in the data of that year under the privacy gate of the
fill (payload_builder._profiles), and checks each column against today's
stored profile. The reply is one JSON object of at most MAX_REPLY_CHARS
characters.

The module only reads. It never runs a do-file and never writes a file. It
never sends a data row: a profile holds counts, labels, codes and the
summary numbers that the fill allows. It never reads the folder of the
current survey or another copy of the current year, because a test survey
can hold the real GLD do-file of its own year, and that file is the answer
key.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import functools
import json
import math
import os
from pathlib import Path
import re
import sys
from typing import Any, Iterable, Mapping, Sequence

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
for _folder in (HERE, CODES / "varprofile"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))
# Codes/tools holds gld_folders and stata_analysis. It goes at the end of the
# path, so a module of the harmonization folder keeps its name (as in
# constructions.py).
_TOOLS = CODES / "tools"
if str(_TOOLS) not in sys.path:
    sys.path.append(str(_TOOLS))

import gld_folders  # noqa: E402
import stata_analysis  # noqa: E402

TOOL = "earlier_harmonization"
# The environment value that replaces the country folder (as ATTACH_ENV in
# session_limits.py). No flag of harmonize.py sets it in this build.
ROOT_ENV = "GLD_EARLIER_ROOT"
# The field of the person's message that holds the first look-up.
PART = "earlier_year"

MAX_REPLY_CHARS = 8_000
MAX_BLOCK_LINES = 120
MAX_BLOCK_CHARS = 5_000
MAX_LINE_CHARS = 300
MAX_PROFILED = 12
MAX_CODES = 40
MAX_HELPERS = 8
MAX_HELPER_LINES = 3
# A list of names in "cut" holds at most this many names, and a count of
# the rest (check round 1, 2026-10-07: 600 helpers broke the reply cap).
MAX_CUT_NAMES = 12
MAX_RAW_FILES = 15
MAX_YEAR_LINES = 20
MAX_FALLBACK_FILES = 15
MAX_OPERATIONS = 40
MAX_DESCRIPTION_CHARS = 1_200
# A refusal shows at most this many characters of a bad survey argument.
MAX_ECHO_CHARS = 32
# A refusal lists at most this many survey names and a count of the rest
# (check round 3, 2026-10-07: 41 survey names of up to 220 characters gave
# a refusal of 8,979 characters).
MAX_SURVEY_NAMES = 20
# The walk: at most this depth under the root, this many folders listed and
# this many survey folders. A root such as the GLD GitHub clone holds the
# survey folders two levels down (<root>/GEO/GEO_2022_LFS).
WALK_DEPTH = 3
MAX_FOLDERS = 5_000
MAX_SURVEYS = 500
MAX_DO_BYTES = 5_000_000

_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,31}$")

# The words of a message that asks about another year, in any case. A
# four-digit year that is in reach also counts (EarlierYears.asks).
EARLIER_WORDS = ("do-file", "do file", "dofile", "earlier year", "previous year",
                 "earlier GLD", "previous GLD")
_WORDS = re.compile(r"\bdo[\s-]?files?\b|\b(?:earlier|previous)\s+(?:years?|gld)\b",
                    re.IGNORECASE)
_YEAR = re.compile(r"(?<!\d)((?:19|20)\d\d)(?!\d)")
# GLD names that are also plain words of a question about another year. A
# message that holds one of them still asks about the card variable.
_PLAIN = frozenset({"year", "survey", "harmonization"})

DESCRIPTION = (
    "Read only. It shows how GLD coded one variable in another year of this "
    "survey, from the GLD do-file and the raw data of that year. The reply "
    "has source (year, version, do-file, lines), other_years, block (the "
    "lines of the variable with their numbers), raw_inputs (raw columns by "
    "file), helpers (names built before the block, with their lines), "
    "other_names, profiles (counts and codes of the raw columns in that "
    "year), today (the same names in today's data) and cut. Code already "
    "ran one look-up for the person's message and put it in earlier_year, "
    "so do not ask for it again. Call the tool only for another year, "
    "another variable, or raw columns of that year (columns). Cite the "
    "year, the do-file and the lines. Then say what it means for today's "
    "card: which raw columns of that year exist today with the same codes, "
    "and which differ. A same name is not proof of a same question, so "
    "compare the labels and the codes. Change the proposal only when the "
    "person asks for the change. If the reply says that no other year is "
    "in reach, say so in one line and stop."
)

NO_OTHER_YEAR = ("No other year of {country} {survey} is in {root}. Set "
                 "GLD_EARLIER_ROOT to look in another folder.")
OTHER_SURVEYS = "Other surveys of {country} in reach: {names}."
NOT_IN_REACH = ("{country} {survey} {year} is not in reach. The years in reach "
                "are {years}.")
NO_SURVEY = ("{survey} is not a survey of {country} in reach. The surveys in "
             "reach are {names}.")
NO_DO_FILE = "{country} {survey} {year} has no GLD do-file in {folder}. {nearest}"
NEAREST = "The nearest year with a do-file is {year}."
NO_NEAREST = "No year in reach has a do-file."
NO_COLUMN = "{names} {verb} not in the {year} data of {country} {survey}."
NO_BLOCK = ("The {year} do-file has no *<_{variable}_> block. The block holds "
            "the lines that build {variable} (at most {most}).")
NOT_IN_DO = "The {year} do-file has no block and no line that builds {variable}."
NO_RAW = ("No raw data of {year} is in reach ({folder} holds no .dta file), so "
          "nothing is profiled.")
FALLBACK = ("The do-file loads no .dta file of Data/Stata by name, so the "
            "names come from {count} top-level .dta files of Data/Stata.")
DO_REFUSED = "The {year} do-file was not read ({reason})."
REPEAT = "This look-up is already in the conversation ({what}). Use that reply."
BAD_VARIABLE = "Give the variable as a Stata name of 1 to 32 characters."
BAD_YEAR = "Give the year as a whole number from the years in reach."
BAD_COLUMNS = "Give 1 to 12 distinct raw column names, each a Stata name."
FAILED = "The look-up failed ({error}). Answer without it."
TOO_LONG = (f"The reply was over {MAX_REPLY_CHARS:,} characters, so code sent "
            "none. Answer without it.")
LINE = "Earlier year: {where}, {do_file}, {lines}"
LINES = "lines {first} to {last}"

_WITHHELD = {
    "row_identifier_values_not_enumerated": "it identifies rows",
    "more_than_40_distinct_values": "it has more than 40 distinct values",
    "non_integer_numeric_values_not_enumerated":
        "it holds numbers that are not category codes",
    "free_text_values_not_enumerated": "it holds free text",
}

# The command, option and keyword words of Stata. A name of the block in
# this set is not a variable. Function names are left out by the rule that
# a name before "(" is no variable.
STATA_WORDS = frozenset("""
g ge gen gene gener genera generat generate egen replace clonevar ren rename
recode encode decode destring tostring drop keep order sort gsort by bys
bysort if in using merge append use save tempfile tempvar local global
foreach forvalues forv while else qui quietly cap capture noi noisily la lab
label var variable de def define val values format tab ta tabulate su sum
summarize count assert list di display byte int long float double str strL
nogen nogenerate force missing all of varlist numlist newlist new add modify
nolabel nol update clear preserve restore set more off on exit continue
mvdecode mvencode mv _n _N _all _merge _cons m n assert match master matched
keepusing generate fmt real string
""".split())


# ---------------------------------------------------------------------------
# the JSON form of a reply
# ---------------------------------------------------------------------------


def to_json(value: Any) -> str:
    """The compact JSON of a reply, in the order of its parts, so that
    ``source`` comes first. A count of characters of this text is the
    count of the reply cap."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"),
                      allow_nan=False)


# ---------------------------------------------------------------------------
# the years in reach
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Year:
    """One year in reach: the survey folder, the newest GLD folder, its raw
    master, the do-file and the top-level .dta files of Data/Stata."""

    survey: str
    year: int
    container: Path
    harmonized: Path | None
    master: Path | None
    do_file: Path | None
    stata: tuple[Path, ...]

    @property
    def version(self) -> str:
        """The version of the newest GLD folder, for example V01_M_V03_A."""
        if self.harmonized is None:
            return "no GLD folder"
        name = self.harmonized.name
        start = len(self.container.name) + 1
        return name[start:-len("_GLD")] if name.endswith("_GLD") else name[start:]


@dataclass(frozen=True)
class Answer:
    """One look-up: the reply object, the text that the tool sends (its
    JSON), the progress key (None is no progress: a refusal or a repeat)
    and the source line under the agent's reply (None for no line)."""

    reply: dict[str, Any]
    text: str
    key: tuple[Any, ...] | None
    line: str | None


def _answer(reply: dict[str, Any], key: tuple[Any, ...] | None = None,
            line: str | None = None) -> Answer:
    """Every reply and every refusal goes through _fit here, so the cap
    of MAX_REPLY_CHARS holds for every call (check round 3, 2026-10-07).
    A reply under the cap does not change."""
    _fit(reply, [])
    return Answer(reply, to_json(reply), key, line)


def _some(names: Sequence[str], most: int = MAX_SURVEY_NAMES) -> str:
    """The names joined by ", ": at most ``most`` names, then "and N more"
    for the rest."""
    shown = ", ".join(names[:most])
    left = len(names) - most
    return f"{shown} and {left} more" if left > 0 else shown


def _refused(reason: str) -> Answer:
    """One refusal line. It has no key, so it is no progress."""
    return _answer({"status": "refused", "reason": reason})


def _inside(path: Path, folder: Path) -> bool:
    """True when ``path`` is ``folder`` or a path inside it."""
    try:
        path.relative_to(folder)
    except ValueError:
        return False
    return True


def _version_key(folder: Path) -> tuple[int, int]:
    match = gld_folders.HARM_NAME.match(folder.name)
    if match is None:
        return (-1, -1)
    return (int(match.group("master")), int(match.group("harm")))


def _do_file(harmonized: Path | None) -> Path | None:
    """The .do of <harmonized>/Programs whose name starts with the folder
    name. Of several, the one that ends in _ALL comes first. A link is
    never read."""
    if harmonized is None:
        return None
    programs = harmonized / "Programs"
    try:
        if programs.is_symlink() or not programs.is_dir():
            return None
        files = sorted(
            path for path in programs.iterdir()
            if path.suffix.lower() == ".do" and path.name.startswith(harmonized.name)
            and not path.is_symlink() and path.is_file())
    except OSError:
        return None
    if not files:
        return None
    every = [path for path in files if path.stem.upper().endswith("_ALL")]
    return (every or files)[0]


def _stata_files(master: Path | None) -> tuple[Path, ...]:
    """The top-level .dta files of <master>/Data/Stata. Code does not go
    into a subfolder, so an Archive folder is never read."""
    if master is None:
        return ()
    folder = master / "Data" / "Stata"
    try:
        if folder.is_symlink() or not folder.is_dir():
            return ()
        return tuple(sorted(
            path for path in folder.iterdir()
            if path.suffix.lower() == ".dta" and not path.is_symlink()
            and path.is_file()))
    except OSError:
        return ()


def _year_of(container: gld_folders.SurveyFolder) -> Year:
    harmonized = (max(container.harmonized, key=_version_key)
                  if container.harmonized else None)
    if harmonized is not None:
        master = gld_folders.matching_master(harmonized, container.masters)
    else:
        master = container.masters[-1] if container.masters else None
    return Year(survey=container.survey, year=int(container.year),
                container=container.path, harmonized=harmonized, master=master,
                do_file=_do_file(harmonized), stata=_stata_files(master))


def _container(folder: Path) -> gld_folders.SurveyFolder | None:
    """The survey folder at ``folder`` by the rule of gld_folders, or None.
    It lists the children of ``folder`` only."""
    if not gld_folders.is_survey_container(folder):
        return None
    match = gld_folders.SURVEY_NAME.match(folder.name)
    try:
        names = [child.name for child in folder.iterdir()
                 if not child.name.startswith(".") and not child.is_symlink()
                 and child.is_dir()]
    except OSError:
        return None
    masters, harmonized = gld_folders._gld_children(folder, names)
    return gld_folders.SurveyFolder(
        path=folder, base=folder.name, country=match.group("country"),
        year=match.group("year"), survey=match.group("survey"),
        masters=masters, harmonized=harmonized)


# ---------------------------------------------------------------------------
# the do-file
# ---------------------------------------------------------------------------

_PREFIX = re.compile(
    r"^(?:(?:qui(?:e(?:t(?:ly?)?)?)?|cap(?:t(?:u(?:re?)?)?)?|noi(?:s(?:i(?:ly?)?)?)?)"
    r"\s*:?\s+)*")
_BY = re.compile(r"^by(?:s(?:o(?:rt?)?)?)?\s[^:]*:\s*")
_LOAD = re.compile(r"^(use|merge|append)\b(.*)$")
_PATH = re.compile(r"`\"[^\"]*\"'|\"[^\"]*\"|[^\s,]+")
_KEEPUSING = re.compile(r"\bkeepus(?:i(?:ng?)?)?\s*\(([^)]*)\)")
_TYPE = r"(?:byte|int|long|float|double|strL|str\d*)"
_CREATE = (
    re.compile(r"^g(?:e(?:n(?:e(?:r(?:a(?:te?)?)?)?)?)?)?\s+(?:" + _TYPE
               + r"\s+)?(?P<name>[A-Za-z_]\w*)\s*="),
    re.compile(r"^egen\s+(?:" + _TYPE + r"\s+)?(?P<name>[A-Za-z_]\w*)\s*="),
    re.compile(r"^clonevar\s+(?P<name>[A-Za-z_]\w*)\s*="),
    re.compile(r"^ren(?:a(?:me?)?)?\s+[A-Za-z_]\w*\s+(?P<name>[A-Za-z_]\w*)\s*$"),
)
_RENAME_GROUP = re.compile(r"^ren(?:a(?:me?)?)?\s+\(([^)]*)\)\s*\(([^)]*)\)")
# CHANGED (2026-10-06, earlier years): stata_analysis._classify_operation
# does not know "tostring x, gen(y)" and "decode x, gen(y)" (design section
# 7). This search knows them, so y is a helper and x its raw input.
_GEN_OPTION = re.compile(
    r"^(?:recode|encode|decode|destring|tostring)\b.*,.*?\bgen(?:e(?:r(?:a(?:te?)?)?)?)?"
    r"\s*\(([^)]*)\)")
_REPLACE = re.compile(r"^replace\s+(?P<name>[A-Za-z_]\w*)\s*=")
_TYPE_WORD = re.compile(r"^" + _TYPE + r"$")
_LABEL = re.compile(r"^la(?:b(?:el?)?)?\b")
_COMPOUND = re.compile(r"`\"(?:[^\"]|\"(?!'))*\"'")
_QUOTED = re.compile(r"\"[^\"]*\"")
_MACRO = re.compile(r"`[^`']*'|\$\{?\w+\}?")
_FORMAT = re.compile(r"%-?\d*(?:[.,]\d+)?[a-zA-Z]+")
_TOKEN = re.compile(r"(?<![\w.$`'])([A-Za-z_]\w*)(?!\w)(?!\s*\()")
_RANGE = re.compile(r"(?<![\w.])([A-Za-z_]\w*)\s*-\s*([A-Za-z_]\w*)(?![\w(])")
_ROW_CALL = re.compile(r"\b(?:row\w+|any\w+|concat)\s*\(([^()]*)\)")
_VARLIST_COMMAND = re.compile(
    r"^(?:keep|drop|order|recode|mvdecode|mvencode|destring|tostring|"
    r"foreach\s+\w+\s+of\s+var(?:list)?|ta(?:b(?:ulate)?)?|su(?:m(?:marize)?)?)\b")


def _command(code: str) -> str:
    """The code of one line without the prefixes qui, cap, noi and by."""
    text = _PREFIX.sub("", code.strip())
    return _BY.sub("", text)


def _clean(code: str) -> str:
    """The code without quoted text, macro references and formats."""
    text = _COMPOUND.sub(" ", code)
    text = _QUOTED.sub(" ", text)
    text = _MACRO.sub(" ", text)
    return _FORMAT.sub(" ", text)


def _tokens(text: str) -> list[str]:
    return [found.group(1) for found in _TOKEN.finditer(text)]


@dataclass(frozen=True)
class _Load:
    """One use, merge or append of a .dta file. ``keep`` is the columns of
    a keepusing() or of a use varlist (None: all), and ``keys`` the match
    columns of a merge, which the file does not bring."""

    line: int
    name: str
    keep: frozenset[str] | None
    keys: frozenset[str]
    verb: str = "use"
    rows: tuple[str, float] | None = None


_MATCH_SPEC = re.compile(r"^\s*[1mn]:[1mn]\b")
_SAVE = re.compile(r"^save\s+(.*)$")
_MACRO_PATH = re.compile(r"^`(\w+)'$")
# A "keep if Year == 2022" right after a use: the profile counts only those
# rows, as the do-file does (a raw file of several years).
_KEEP_ROWS = re.compile(r"^keep\s+if\s+([A-Za-z_]\w*)\s*==\s*(-?\d+(?:\.\d+)?)\s*$")
_DATA_STEP = re.compile(r"^(?:use|save|merge|append)\b")


def _file_name(token: str) -> str | None:
    """The file name of a path token, or None when the name is a macro
    (for example a tempfile) or not a .dta file. A name with no extension
    gets .dta, as Stata does."""
    if token.startswith('`"') and token.endswith("\"'"):
        token = token[2:-2]
    elif len(token) > 1 and token.startswith('"') and token.endswith('"'):
        token = token[1:-1]
    name = re.split(r"[\\/]", token)[-1]
    if not name or any(mark in name for mark in "`'$\""):
        return None
    if "." not in name:
        name += ".dta"
    return name if name.lower().endswith(".dta") else None


def _macro(token: str) -> str | None:
    """The macro name of a path that is only a macro (a tempfile such as
    `old'), or None."""
    if token.startswith('`"') and token.endswith("\"'"):
        token = token[2:-2]
    elif len(token) > 1 and token.startswith('"') and token.endswith('"'):
        token = token[1:-1]
    match = _MACRO_PATH.match(token.strip())
    return match.group(1) if match else None


def _both(first: frozenset[str] | None, second: frozenset[str] | None
          ) -> frozenset[str] | None:
    """The columns that two column limits both keep (None: all)."""
    if first is None or second is None:
        return second if first is None else first
    return first & second


def _loads(code: Mapping[int, str], before: int) -> list[_Load]:
    """The .dta files that the do-file loads before line ``before``, in
    order. A merge with keepusing() and a use with a varlist give only
    those columns.

    CHANGED (2026-10-07, check round 1): a save to a path that is only a
    macro (a tempfile) keeps the files of the data at that line. A use,
    merge or append of that macro brings those files again at its own
    line. In GEO 2017 to 2019 the do-file saves the Old Standards file as
    a tempfile and merges it before LFS_ID.dta, so Stata takes Year from
    Old Standards. A file that the data already holds is not brought
    again."""
    found: list[_Load] = []
    data: list[_Load] = []
    saved: dict[str, list[_Load]] = {}
    for number in sorted(code):
        if number >= before:
            break
        text = _command(code[number])
        save = _SAVE.match(text)
        if save is not None:
            target = _PATH.findall(save.group(1).split(",", 1)[0])
            name = _macro(target[0]) if target else None
            if name is not None:
                saved[name] = list(data)
            continue
        match = _LOAD.match(text)
        if match is None:
            continue
        verb, rest = match.group(1), match.group(2)
        keep: frozenset[str] | None = None
        keys: frozenset[str] = frozenset()
        using = re.search(r"\busing\b", rest)
        if verb == "use":
            if using is not None:
                names = _tokens(_clean(rest[:using.start()].split(" if ")[0]))
                keep = frozenset(names) if names else None
                rest = rest[using.end():]
        elif using is None:
            continue
        else:
            if verb == "merge":
                keys = frozenset(_tokens(_MATCH_SPEC.sub(" ", rest[:using.start()])))
            rest = rest[using.end():]
        head = rest.split(",", 1)
        paths = _PATH.findall(head[0])
        if verb != "append":
            paths = paths[:1]
        option = _KEEPUSING.search(head[1]) if len(head) > 1 else None
        if option is not None:
            keep = frozenset(_tokens(option.group(1)))
        rows = _kept_rows(code, number, before) if verb == "use" else None
        if verb == "use":
            data = []
        for token in paths:
            name = _file_name(token)
            if name is not None:
                load = _Load(line=number, name=name, keep=keep, keys=keys,
                             verb=verb, rows=rows)
                found.append(load)
                data.append(load)
                continue
            for item in saved.get(_macro(token) or "", ()):
                if verb != "use" and item in data:
                    continue
                load = _Load(line=number, name=item.name, keep=_both(item.keep, keep),
                             keys=item.keys | keys,
                             verb=item.verb if verb == "use" else verb,
                             rows=(rows or item.rows) if verb == "use" else item.rows)
                found.append(load)
                data.append(load)
    return found


def _kept_rows(code: Mapping[int, str], start: int, before: int
               ) -> tuple[str, float] | None:
    """The row rule "keep if <column> == <number>" between a use at line
    ``start`` and the next use, save, merge or append, or None."""
    for number in sorted(code):
        if number <= start:
            continue
        if number >= before:
            return None
        text = _command(code[number])
        if not text:
            continue
        match = _KEEP_ROWS.match(text)
        if match is not None:
            return match.group(1), float(match.group(2))
        if _DATA_STEP.match(text):
            return None
    return None


def _definitions(code: Mapping[int, str], before: int
                 ) -> tuple[dict[str, list[int]], dict[str, list[int]]]:
    """The lines before ``before`` that build a name (gen, egen, clonevar,
    rename, and the gen() of recode, encode, decode, destring and
    tostring), and the replace lines of each name."""
    creates: dict[str, list[int]] = {}
    replaces: dict[str, list[int]] = {}
    for number in sorted(code):
        if number >= before:
            break
        text = _command(code[number])
        if not text:
            continue
        names: list[str] = []
        for pattern in _CREATE:
            match = pattern.match(text)
            if match is not None:
                names.append(match.group("name"))
                break
        group = _RENAME_GROUP.match(text)
        if group is not None:
            names += _tokens(group.group(2))
        option = _GEN_OPTION.match(text)
        if option is not None:
            names += _tokens(option.group(1))
        for name in names:
            creates.setdefault(name, []).append(number)
        replaced = _REPLACE.match(text)
        if replaced is not None:
            replaces.setdefault(replaced.group("name"), []).append(number)
    return creates, replaces


@dataclass(frozen=True)
class _Cut:
    """The lines of the variable: the block, or the lines that build it."""

    first: int
    last: int
    numbers: tuple[int, ...]
    marker: bool


def _cut(text: str, variable: str, code: Mapping[int, str]) -> _Cut | None:
    """The block from *<_var_> to *</_var_>, or else at most MAX_OPERATIONS
    lines that build the variable (analyze_stata_variable and the in-place
    lines of _in_place). None when the do-file has neither.

    CHANGED (2026-10-07, check round 1): with no close marker after the
    first *<_var_> line, the next *<_var_> line closes the block. In GEO
    2017 to 2023 the close marker of relationharm has no slash (2022 line
    456 is "*<_relationharm_>"). A close marker still comes first. In the
    GLD clone, 105 blocks have a second open line before the close, and in
    100 of them it is one or two lines after the first."""
    trace = stata_analysis.analyze_stata_variable(text, variable)
    marker = trace["marker"]
    opens = list(marker["open_lines"])
    if opens:
        close = next((line for line in marker["close_lines"] if line > opens[0]), None)
        if close is None and len(opens) > 1:
            close = opens[1]
        if close is not None:
            return _Cut(opens[0], close, tuple(range(opens[0], close + 1)), True)
    numbers = tuple(sorted(
        {operation["line"] for operation in trace["operations"] if operation["assigns"]}
        | set(_in_place(code, variable))))[:MAX_OPERATIONS]
    if not numbers:
        return None
    return _Cut(numbers[0], numbers[-1], numbers, False)


# A change of the codes in place. The varlist ends at "(" or ",".
_IN_PLACE = re.compile(r"^(?:recode|mvdecode|mvencode)\s+([^(,]*)")
_PREFIX_OPTION = re.compile(r",.*\bpre(?:f(?:ix?)?)?\s*\(")
_QUALIFIER = re.compile(r"\b(?:if|in)\b")
# The varlist of a varlist command. It ends at "(" or ",".
_VARLIST_HEAD = re.compile(
    r"^(?:recode|mvdecode|mvencode|destring|tostring|encode|decode)\s+([^(,]*)")


def _varlist(text: str) -> list[str]:
    """The names of the varlist of a recode, mvdecode, mvencode, destring,
    tostring, encode or decode line, before an if or in. _TOKEN skips a
    name right before "(", so it does not find r6a in "recode r6a (1=2),
    gen(educat7)" (check round 2, 2026-10-07: 64 of 351,056 blocks of the
    GLD clone lost a column so, for example IDN_2021_SAKERNAS educat7)."""
    match = _VARLIST_HEAD.match(_BY.sub("", text.strip()))
    if match is None:
        return []
    return _tokens(_QUALIFIER.split(match.group(1))[0])


def _in_place(code: Mapping[int, str], variable: str) -> list[int]:
    """The lines that change the codes of ``variable`` in place: a recode
    with no gen() or prefix() option, an mvdecode and an mvencode.
    analyze_stata_variable does not list them, but such a line sets the
    codes (check round 1, 2026-10-07: GEO 2022 line 447 is "recode
    relationharm (4 8=3) (5 6=4) (7 9 10=5) (11=6)")."""
    numbers = []
    for number in sorted(code):
        text = _command(code[number])
        match = _IN_PLACE.match(text)
        if match is None or _GEN_OPTION.match(text) or _PREFIX_OPTION.search(text):
            continue
        varlist = _QUALIFIER.split(_clean(match.group(1)))[0]
        if variable in _tokens(varlist):
            numbers.append(number)
    return numbers


def _shown(number: int, raw: str) -> str:
    """One line of the do-file as the reply shows it: its number, the text
    with tabs as two spaces, and at most MAX_LINE_CHARS characters."""
    text = raw.expandtabs(2).rstrip()
    if len(text) > MAX_LINE_CHARS:
        text = text[:MAX_LINE_CHARS - 3] + "..."
    return f"{number}: {text}"


# ---------------------------------------------------------------------------
# the gated profile
# ---------------------------------------------------------------------------


def _read_meta(path: Path) -> Any:
    import pyreadstat  # noqa: PLC0415
    import python_profiles  # noqa: PLC0415

    try:
        return pyreadstat.read_dta(str(path), metadataonly=True)[1]
    except UnicodeDecodeError:
        return pyreadstat.read_dta(str(path), metadataonly=True,
                                   encoding=python_profiles.FALLBACK_ENCODING)[1]


def _read_columns(path: Path, names: Sequence[str]) -> tuple[Any, Any]:
    """Only the named columns of one .dta (usecols), with the fallback
    encoding of python_profiles."""
    import pyreadstat  # noqa: PLC0415
    import python_profiles  # noqa: PLC0415

    try:
        return pyreadstat.read_dta(str(path), usecols=list(names),
                                   disable_datetime_conversion=True)
    except UnicodeDecodeError:
        return pyreadstat.read_dta(str(path), usecols=list(names),
                                   encoding=python_profiles.FALLBACK_ENCODING,
                                   disable_datetime_conversion=True)


def _code(value: Any) -> Any:
    """A code as the reply shows it: the number 1 for the numeric code
    "1.0", else the text, so a string code "01" keeps its zero."""
    text = str(value)
    if re.fullmatch(r"[+-]?\d+\.0+", text):
        return int(float(text))
    return text


def _number(value: Any) -> Any:
    if value is None:
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    if number.is_integer():
        return int(number)
    return float(f"{number:.6g}")


def _codes(values: Iterable[Mapping[str, Any]]) -> list[list[Any]]:
    return [[_code(item.get("raw_value")), str(item.get("value_label") or ""),
             int(item.get("n_obs") or 0)] for item in values][:MAX_CODES]


def profile_columns(wanted: Sequence[tuple[str, Path]], *,
                    rows: Mapping[Path, tuple[str, float]] | None = None
                    ) -> list[dict[str, Any]]:
    """The gated profile of each (column, file), in the order given. With a
    row rule of ``rows`` for a file (column, number), only the rows where
    the column holds the number count, and each entry says so in "rows".

    The gate is payload_builder._profiles, the gate of the fill. An earlier
    year has no approved row key, so python_profiles.ID_LIKE names the
    identifier columns: they get counts only. A column with more than 40
    values, free text and non-integer codes get no code list. A number
    column with no code list gets its mean, minimum and maximum, unless it
    is an identifier."""
    import payload_builder  # noqa: PLC0415
    import python_profiles  # noqa: PLC0415

    by_file: dict[Path, list[str]] = {}
    for name, path in wanted:
        by_file.setdefault(path, []).append(name)
    found: dict[tuple[str, Path], dict[str, Any]] = {}
    rows = rows or {}
    for path, names in by_file.items():
        rule = rows.get(path)
        try:
            if rule is None:
                frame, meta = _read_columns(path, names)
            else:
                frame, meta = _read_columns(path, list(dict.fromkeys([*names, rule[0]])))
                frame = frame[frame[rule[0]] == rule[1]][names].reset_index(drop=True)
            records = python_profiles._profile_frame(frame, meta, path, path.name)
            identifiers = [str(name) for name in frame.columns
                           if python_profiles.ID_LIKE.search(str(name).lower())]
            inventory, categories = payload_builder._profiles(
                frame, meta, records, row_key=identifiers)
        except Exception as error:  # noqa: BLE001 - said in the reply
            for name in names:
                found[(name, path)] = {"column": name, "file": path.name,
                                       "error": f"not read ({type(error).__name__})"}
            continue
        by_name = {str(item["variable"]): item for item in categories}
        for row in inventory:
            name = str(row["variable"])
            entry: dict[str, Any] = {
                "column": name, "file": path.name,
                "label": str(row.get("variable_label") or ""),
                "type": str(row.get("rule_based_type") or ""),
                "nonmissing": int(row["nonmissing"]), "missing": int(row["missing"]),
                "distinct": int(row["distinct_nonmissing"]),
            }
            if rule is not None:
                entry["rows"] = f"{rule[0]} == {_number(rule[1])}"
            category = by_name.get(name)
            if name in identifiers:
                entry["codes_withheld"] = _WITHHELD["row_identifier_values_not_enumerated"]
            elif category is not None and category.get("status") == "enumerated":
                entry["codes"] = _codes(category.get("values") or [])
            elif category is not None:
                entry["codes_withheld"] = _WITHHELD.get(
                    str(category.get("withheld_reason")), "not listed")
            if "codes" not in entry:
                for part in ("mean", "min", "max"):
                    value = _number(row.get(part))
                    if value is not None:
                        entry[part] = value
            found[(name, path)] = entry
    return [found[(name, path)] for name, path in wanted if (name, path) in found]


def today_columns(store: Any, names: Sequence[str]) -> list[dict[str, Any]]:
    """Today's label and codes of each name from the stored profile of the
    session (section_session.ColumnProfileStore), which passed the same
    gate. A name that today's data does not hold is "present": false."""
    known = set(getattr(store, "names", ()) or ())
    result = []
    for name in names:
        if name not in known:
            result.append({"column": name, "present": False})
            continue
        read = store.read([name])
        row = read["columns"][0] if read.get("columns") else {}
        entry: dict[str, Any] = {"column": name, "present": True,
                                 "label": str(row.get("variable_label") or "")}
        category = (read.get("categories") or {}).get(name)
        if isinstance(category, Mapping):
            if category.get("status") == "enumerated":
                entry["codes"] = _codes(category.get("values") or [])
            elif category.get("status") == "withheld":
                entry["codes_withheld"] = _WITHHELD.get(
                    str(category.get("withheld_reason")), "not listed")
        elif isinstance(category, list):
            entry["codes"] = _codes(item for item in category if isinstance(item, Mapping))
        result.append(entry)
    return result


# ---------------------------------------------------------------------------
# the provider
# ---------------------------------------------------------------------------


@functools.lru_cache(maxsize=1)
def _gld_names() -> frozenset[str]:
    """The names of the GLD catalog (73 variables), or none. Read once."""
    try:
        import schema_catalog  # noqa: PLC0415

        scopes = schema_catalog.catalog_scopes()
    except Exception:  # noqa: BLE001 - the card variable is the default
        return frozenset()
    return frozenset(name for names in scopes.values() for name in names)


def named_variable(message: Any, card_variable: str) -> str:
    """The GLD variable that a message names, or else the card variable. A
    message that names the card variable asks about it."""
    words = re.findall(r"[A-Za-z_][A-Za-z0-9_]*", str(message or ""))
    if card_variable in words:
        return card_variable
    names = _gld_names()
    return next((word for word in words if word in names and word not in _PLAIN),
                card_variable)


class EarlierYears:
    """The earlier years of one survey (the pattern of
    benchmark_tools.SessionBenchmarks): the years in reach, the schema of
    the tool with the year enum, and dispatch(arguments) -> Answer.

    The root is the parent folder of the survey folder (the country
    folder), or the folder of GLD_EARLIER_ROOT. The walk is lazy and runs
    once. The model never gives a path: it gives a year of the enum, and
    code builds every path from the folders that it found."""

    def __init__(self, survey: Path | str, *, root: Path | str | None = None) -> None:
        self.survey = Path(survey).resolve()
        match = gld_folders.SURVEY_NAME.match(self.survey.name)
        if match is None:
            raise ValueError("The survey folder name is not CCC_YYYY_SURVEY")
        self.country = match.group("country").upper()
        self.year = int(match.group("year"))
        self.name = match.group("survey")
        chosen = root if root is not None else (os.environ.get(ROOT_ENV) or "").strip()
        self.root = (Path(chosen).expanduser().resolve() if chosen
                     else self.survey.parent)
        self._found: tuple[list[Year], list[Year]] | None = None
        self._meta: dict[Path, Any] = {}

    @classmethod
    def for_survey(cls, survey: Any) -> "EarlierYears | None":
        """The provider of a survey folder, or None when its name does not
        give a country, a year and a survey."""
        try:
            return cls(survey)
        except (TypeError, ValueError, OSError):
            return None

    # -- the walk ----------------------------------------------------------

    def _walk(self) -> list[gld_folders.SurveyFolder]:
        """The survey folders under the root, at most WALK_DEPTH levels
        down. The walk skips hidden folders and links, does not go into a
        survey folder, and never enters the current survey folder."""
        if _inside(self.root, self.survey):
            return []
        found: list[gld_folders.SurveyFolder] = []
        queue: list[tuple[Path, int]] = [(self.root, 0)]
        listed = 0
        while queue and listed < MAX_FOLDERS and len(found) < MAX_SURVEYS:
            folder, depth = queue.pop(0)
            if _inside(folder, self.survey):
                continue
            container = _container(folder)
            if container is not None:
                found.append(container)
                continue
            if depth >= WALK_DEPTH:
                continue
            try:
                entries = sorted(os.scandir(folder), key=lambda entry: entry.name)
            except OSError:
                continue
            listed += 1
            for entry in entries:
                try:
                    if entry.name.startswith(".") or entry.is_symlink() \
                            or not entry.is_dir(follow_symlinks=False):
                        continue
                except OSError:
                    continue
                queue.append((Path(entry.path), depth + 1))
        return found

    def _years(self) -> tuple[list[Year], list[Year]]:
        """(the years of the same survey, the years of the other surveys of
        the country), each sorted with the nearest year first and an
        earlier year before a later year at the same distance. The current
        year of the current survey is never in reach."""
        if self._found is None:
            same: dict[int, Year] = {}
            other: dict[tuple[str, int], Year] = {}
            try:
                containers = self._walk()
            except Exception:  # noqa: BLE001 - a walk that fails finds no year
                containers = []
            for container in containers:
                if container.country.upper() != self.country:
                    continue
                year = int(container.year)
                if container.survey.upper() == self.name.upper():
                    if year != self.year:
                        same.setdefault(year, _year_of(container))
                else:
                    other.setdefault((container.survey.upper(), year),
                                     _year_of(container))
            self._found = (sorted(same.values(), key=self._near),
                           sorted(other.values(), key=self._near))
        return self._found

    def _near(self, entry: Year) -> tuple[int, bool, bool, str]:
        """The sort key: the distance in years, then an earlier year before a
        later one, then the same survey before another survey."""
        return (abs(entry.year - self.year), entry.year > self.year,
                entry.survey.upper() != self.name.upper(), entry.survey)

    def reach(self) -> frozenset[int]:
        """Every year in reach, of the same survey and of the others."""
        same, other = self._years()
        return frozenset(entry.year for entry in [*same, *other])

    def surveys(self) -> list[str]:
        """The other survey names of the country in reach."""
        return list(dict.fromkeys(entry.survey for entry in self._years()[1]))

    def _entries(self, survey: str) -> list[Year]:
        same, other = self._years()
        if survey.upper() == self.name.upper():
            return same
        return [entry for entry in other if entry.survey.upper() == survey.upper()]

    # -- the gate ----------------------------------------------------------

    def asks(self, message: Any) -> bool:
        """True when the message asks about another year: a word of
        EARLIER_WORDS, or a four-digit year that is in reach."""
        text = str(message or "")
        if _WORDS.search(text):
            return True
        found = _YEAR.findall(text)
        return bool(found) and any(int(year) in self.reach() for year in found)

    def _named_survey(self, message: str) -> str:
        for name in self.surveys():
            if re.search(rf"(?<![A-Za-z0-9_]){re.escape(name)}(?![A-Za-z0-9_])",
                         message, re.IGNORECASE):
                return name
        return self.name

    # -- the schema --------------------------------------------------------

    def offered(self) -> bool:
        """True when a year is in reach, so the tool has a year to read."""
        return bool(self.reach())

    def schema(self) -> dict[str, Any]:
        """The schema of earlier_harmonization, with the years in reach as
        the year enum. The survey input exists only when the country has
        another survey name in reach."""
        name = {"type": "string", "pattern": _NAME.pattern}
        properties: dict[str, Any] = {
            "variable": {**name, "description": "The GLD variable, for example "
                         "lstatus. Any GLD variable."},
            "year": {"type": "integer", "enum": sorted(self.reach()),
                     "description": "A year in reach. Leave it out for the "
                     "nearest earlier year that has a do-file."},
            "columns": {"type": "array", "items": name, "minItems": 1,
                        "maxItems": MAX_PROFILED, "uniqueItems": True,
                        "description": "Raw columns of that year to profile in "
                        "place of the raw inputs of the block."},
        }
        if self.surveys():
            properties["survey"] = {
                "type": "string", "enum": [self.name, *self.surveys()],
                "description": "Another survey of the country. Use it only "
                "when the person names it."}
        return {"name": TOOL, "description": DESCRIPTION,
                "input_schema": {"type": "object", "properties": properties,
                                 "required": ["variable"],
                                 "additionalProperties": False}}

    # -- the calls ---------------------------------------------------------

    def first_call(self, message: Any, card_variable: str, *, today: Any = None,
                   seen: Iterable[tuple[Any, ...]] = ()) -> Answer:
        """The look-up that code runs before the first request of a message
        that asks about another year: the survey and the year that the
        message names, else the same survey and the nearest earlier year;
        the variable that the message names, else the card variable."""
        text = str(message or "")
        survey = self._named_survey(text)
        years = {entry.year for entry in self._entries(survey)}
        year = next((int(found) for found in _YEAR.findall(text)
                     if int(found) in years), None)
        return self.lookup(variable=named_variable(text, card_variable), year=year,
                           survey=survey, today=today, seen=seen)

    def dispatch(self, arguments: Any, *, today: Any = None,
                 seen: Iterable[tuple[Any, ...]] = ()) -> Answer:
        """One call of the agent. A bad argument is one refusal line with
        no key, so it is no progress."""
        arguments = arguments if isinstance(arguments, Mapping) else {}
        variable = arguments.get("variable")
        if not isinstance(variable, str) or not _NAME.match(variable):
            return _refused(BAD_VARIABLE)
        year = arguments.get("year")
        if year is not None and (isinstance(year, bool) or not isinstance(year, int)):
            return _refused(BAD_YEAR)
        columns = arguments.get("columns")
        if columns is not None:
            if (not isinstance(columns, list) or not columns
                    or len(columns) > MAX_PROFILED
                    or not all(isinstance(item, str) and _NAME.match(item)
                               for item in columns)
                    or len(set(columns)) != len(columns)):
                return _refused(BAD_COLUMNS)
        survey = arguments.get("survey")
        if survey is not None:
            names = [self.name, *self.surveys()]
            chosen = next((item for item in names
                           if isinstance(survey, str) and item.upper() == survey.upper()),
                          None)
            if chosen is None:
                # The refusal shows at most MAX_ECHO_CHARS characters of the
                # argument (check round 2, 2026-10-07: a survey argument of
                # 20,000 characters gave a refusal of 20,095 characters). It
                # lists at most MAX_SURVEY_NAMES names (check round 3).
                if not isinstance(survey, str):
                    shown = "The survey argument"
                elif len(survey) > MAX_ECHO_CHARS:
                    shown = survey[:MAX_ECHO_CHARS - 3] + "..."
                else:
                    shown = survey
                return _refused(NO_SURVEY.format(survey=shown, country=self.country,
                                                 names=_some(names)))
            survey = chosen
        return self.lookup(variable=variable, year=year, columns=columns,
                           survey=survey, today=today, seen=seen)

    def lookup(self, *, variable: str, year: int | None = None,
               columns: Sequence[str] | None = None, survey: str | None = None,
               today: Any = None, seen: Iterable[tuple[Any, ...]] = ()) -> Answer:
        """One look-up. A known key gives the REPEAT line and no key."""
        survey = survey or self.name
        same, other = self._years()
        seen = set(seen)
        if not same and survey.upper() == self.name.upper():
            key = (TOOL, "no other year")
            if key in seen:
                return self._repeat("no other year")
            notes = [NO_OTHER_YEAR.format(country=self.country, survey=self.name,
                                          root=self.root)]
            if other:
                notes.append(OTHER_SURVEYS.format(country=self.country, names=", ".join(
                    f"{entry.survey} {entry.year}" for entry in other[:MAX_YEAR_LINES])))
            reply = {"status": "no_other_year", "looked_in": str(self.root),
                     "notes": notes}
            return _answer(reply, key, f"Earlier year: no other year of {self.country} "
                                       f"{self.name} in {self.root}")
        entries = self._entries(survey)
        if year is None:
            earlier = [entry for entry in entries if entry.year < self.year]
            later = [entry for entry in entries if entry.year > self.year]
            entry = (next((item for item in earlier if item.do_file is not None), None)
                     or next((item for item in later if item.do_file is not None), None)
                     or (entries[0] if entries else None))
        else:
            entry = next((item for item in entries if item.year == year), None)
        if entry is None:
            years = ", ".join(str(item.year) for item in entries) or "none"
            return _refused(NOT_IN_REACH.format(country=self.country, survey=survey,
                                                year=year, years=years))
        wanted = tuple(sorted(columns)) if columns else ()
        key = (TOOL, entry.survey.upper(), entry.year, variable, wanted)
        if key in seen:
            return self._repeat(f"{self._where(entry)}, {variable}")
        if entry.do_file is None:
            return self._no_do_file(entry, entries, key)
        return self._read(entry, variable, list(columns or ()), today, key)

    @staticmethod
    def _repeat(what: str) -> Answer:
        """A repeat call: one short line and no key, so no progress."""
        return _answer({"status": "repeat", "reason": REPEAT.format(what=what)})

    def _where(self, entry: Year) -> str:
        if entry.survey.upper() == self.name.upper():
            return f"{self.country} {entry.year}"
        return f"{self.country} {entry.survey} {entry.year}"

    def _year_lines(self) -> list[str]:
        same, other = self._years()
        lines = []
        for entry in sorted([*same, *other], key=self._near)[:MAX_YEAR_LINES]:
            head = (str(entry.year) if entry.survey.upper() == self.name.upper()
                    else f"{entry.survey} {entry.year}")
            lines.append(f"{head}: {entry.version}, do-file "
                         f"{'yes' if entry.do_file else 'no'}, raw data "
                         f"{'yes' if entry.stata else 'no'}")
        return lines

    def _relative(self, path: Path) -> str:
        try:
            return path.relative_to(self.root).as_posix()
        except ValueError:
            return path.name

    def _source(self, entry: Year) -> dict[str, Any]:
        return {"country": self.country, "survey": entry.survey, "year": entry.year,
                "version": entry.version,
                "do_file": self._relative(entry.do_file) if entry.do_file else None}

    def _no_do_file(self, entry: Year, entries: Sequence[Year],
                    key: tuple[Any, ...]) -> Answer:
        nearest = next((item for item in entries if item.do_file is not None), None)
        folder = (entry.harmonized / "Programs") if entry.harmonized else entry.container
        note = NO_DO_FILE.format(
            country=self.country, survey=entry.survey, year=entry.year, folder=folder,
            nearest=(NEAREST.format(year=nearest.year) if nearest else NO_NEAREST))
        reply = {"source": self._source(entry), "looked_in": str(folder),
                 "notes": [note], "other_years": self._year_lines()}
        line = LINE.format(where=self._where(entry), do_file="no GLD do-file",
                           lines=f"looked in {self._relative(folder)}")
        return _answer(reply, key, line)

    def _metadata(self, path: Path) -> Any:
        if path not in self._meta:
            try:
                self._meta[path] = _read_meta(path)
            except Exception:  # noqa: BLE001 - a file that does not open gives no name
                self._meta[path] = None
        return self._meta[path]

    def _columns(self, entry: Year, loads: Sequence[_Load]) -> "_Columns":
        """The columns of the files that the do-file loads: name -> (file,
        place in the file), the first file first, and the lines of the
        loads that bring each name. A merge does not bring its match
        columns. With no loaded file of Data/Stata, the first
        MAX_FALLBACK_FILES top-level files count, at line 0."""
        listing = {path.name.lower(): path for path in entry.stata}
        exact = {path.name: path for path in entry.stata}
        chosen: list[tuple[Path, _Load | None]] = []
        for load in loads:
            path = exact.get(load.name) or listing.get(load.name.lower())
            if path is not None:
                chosen.append((path, load))
        fallback = not chosen and bool(entry.stata)
        if fallback:
            chosen = [(path, None) for path in entry.stata[:MAX_FALLBACK_FILES]]
        # The files of the last use come first, in the order of the merges
        # (a merge of a tempfile brings its files at its line, see _loads),
        # then the earlier files: in Stata the master keeps its own column
        # at a merge.
        last_use = max((index for index, (_, load) in enumerate(chosen)
                        if load is not None and load.verb == "use"), default=0)
        chosen = [*chosen[last_use:], *chosen[:last_use]]
        found = _Columns({}, {}, [], fallback)
        for path, load in chosen:
            meta = self._metadata(path)
            if meta is None:
                continue
            if path not in found.files:
                found.files.append(path)
            if load is not None and load.rows is not None \
                    and load.rows[0] in meta.column_names:
                found.rows.setdefault(path, load.rows)
            for place, name in enumerate(meta.column_names):
                name = str(name)
                if load is not None and (name in load.keys or (
                        load.keep is not None and name not in load.keep)):
                    continue
                found.where.setdefault(name, (path, place))
                found.loaded.setdefault(name, []).append(load.line if load else 0)
        return found

    def _read(self, entry: Year, variable: str, asked: list[str], today: Any,
              key: tuple[Any, ...]) -> Answer:
        source = self._source(entry)
        do_file = entry.do_file
        try:
            if do_file.stat().st_size > MAX_DO_BYTES:
                raise ValueError(f"it holds more than {MAX_DO_BYTES:,} bytes")
            text = stata_analysis.read_do_file(do_file)
        except (OSError, ValueError) as error:
            reason = str(error) if isinstance(error, ValueError) else type(error).__name__
            reason = reason.replace(str(do_file), do_file.name)
            reply = {"source": source, "notes": [DO_REFUSED.format(
                year=entry.year, reason=reason)]}
            return _answer(reply, key)
        raw_lines = text.splitlines()
        code = dict(stata_analysis.iter_stata_code_lines(text))
        cut = _cut(text, variable, code)
        notes: list[str] = []
        if cut is None:
            notes.append(NOT_IN_DO.format(year=entry.year, variable=variable))
            reply = {"source": source, "notes": notes,
                     "other_years": self._year_lines()}
            line = LINE.format(where=self._where(entry), do_file=do_file.name,
                               lines=f"no line builds {variable}")
            return _answer(reply, key, line)
        if cut.marker:
            source["lines"] = [cut.first, cut.last]
        else:
            source["block"] = "missing"
            source["lines"] = [cut.first, cut.last]
            notes.append(NO_BLOCK.format(year=entry.year, variable=variable,
                                         most=MAX_OPERATIONS))
        loads = _loads(code, cut.first)
        known = self._columns(entry, loads)
        columns, files = known.where, known.files
        if known.fallback:
            notes.append(FALLBACK.format(count=len(files)))
        if not entry.stata:
            folder = (entry.master / "Data" / "Stata") if entry.master else entry.container
            notes.append(NO_RAW.format(year=entry.year, folder=self._relative(folder)))
        cut_part: dict[str, Any] = {}
        source["raw_files"] = [path.name for path in files[:MAX_RAW_FILES]]
        if len(files) > MAX_RAW_FILES:
            cut_part["raw_files_more"] = len(files) - MAX_RAW_FILES
        found = _names([(number, code.get(number, "")) for number in cut.numbers],
                       columns, variable)
        creates, replaces = _definitions(code, cut.first)
        raw: list[str] = []
        helpers: list[str] = []
        others: list[str] = []
        for name in found.tokens:
            if known.built(name, creates, cut.first):
                helpers.append(name)
            elif name in columns:
                raw.append(name)
            elif name not in STATA_WORDS and not _TYPE_WORD.match(name):
                others.append(name)
        helper_part, via = _helpers(helpers, creates, replaces, raw_lines, code,
                                    known, cut_part, cut.first)
        raw_part: dict[str, list[str]] = {}
        for name in raw:
            raw_part.setdefault(columns[name][0].name, []).append(name)
        for name, helper in via:
            raw_part.setdefault(columns[name][0].name, []).append(
                f"{name} (in helper {helper})")
        for first, last, members in found.ranges:
            raw_part.setdefault(columns[first][0].name, []).append(
                f"{first}-{last} ({len(members)} columns)")
        if asked:
            missing = [name for name in asked if name not in columns]
            if missing:
                more = self._other_columns(entry, files)
                for name in list(missing):
                    if name in more:
                        columns[name] = more[name]
                        missing.remove(name)
            if missing:
                return _refused(NO_COLUMN.format(
                    names=", ".join(missing), verb="is" if len(missing) == 1 else "are",
                    year=entry.year, country=self.country, survey=entry.survey))
            order = list(asked)
        else:
            order = list(dict.fromkeys(
                [*raw, *(name for name, _ in via),
                 *(member for _, _, members in found.ranges for member in members)]))
        if len(order) > MAX_PROFILED:
            left = order[MAX_PROFILED:]
            cut_part["not_profiled"] = left[:MAX_PROFILED]
            if len(left) > MAX_PROFILED:
                cut_part["not_profiled_more"] = len(left) - MAX_PROFILED
            order = order[:MAX_PROFILED]
        profiles = profile_columns([(name, columns[name][0]) for name in order],
                                   rows=known.rows)
        block_rows = _block_rows(cut, raw_lines, code, cut_part)
        reply: dict[str, Any] = {"source": source}
        if notes:
            reply["notes"] = notes
        reply["other_years"] = self._year_lines()
        reply["block"] = [text for text, _ in block_rows]
        reply["raw_inputs"] = raw_part
        reply["helpers"] = helper_part
        reply["other_names"] = others
        reply["profiles"] = profiles
        if today is not None:
            reply["today"] = today_columns(today, [item["column"] for item in profiles])
        reply["cut"] = cut_part
        _fit(reply, block_rows)
        line = LINE.format(where=self._where(entry), do_file=do_file.name,
                           lines=(LINES.format(first=cut.first, last=cut.last)
                                  if cut.marker else
                                  "no block; " + LINES.format(first=cut.first,
                                                              last=cut.last)))
        return _answer(reply, key, line)

    def _other_columns(self, entry: Year, read: Sequence[Path]
                       ) -> dict[str, tuple[Path, int]]:
        """Every column of the top-level .dta files of Data/Stata, for a
        column that the person names: the files that the do-file loads
        first (a keepusing() leaves a column out of the block, not out of
        the data), then the other files. At most MAX_FALLBACK_FILES files
        are read in all."""
        result: dict[str, tuple[Path, int]] = {}
        order = [*read, *(item for item in entry.stata if item not in read)]
        for path in order[:max(MAX_FALLBACK_FILES, len(read))]:
            meta = self._metadata(path)
            if meta is None:
                continue
            for place, name in enumerate(meta.column_names):
                result.setdefault(str(name), (path, place))
        return result


# ---------------------------------------------------------------------------
# the names of the block
# ---------------------------------------------------------------------------


@dataclass
class _Columns:
    """The raw columns of a year: ``where`` maps a name to (file, place in
    the file), ``loaded`` maps a name to the lines of the loads that bring
    it, and ``fallback`` says that no load named a file."""

    where: dict[str, tuple[Path, int]]
    loaded: dict[str, list[int]]
    files: list[Path]
    fallback: bool
    rows: dict[Path, tuple[str, float]] = field(default_factory=dict)

    def built(self, name: str, creates: Mapping[str, list[int]], line: int) -> bool:
        """True when code built ``name`` before ``line`` after the last load
        that brings it: the last definition before the line counts. A load
        (use, merge, append) is a definition too."""
        made = [number for number in creates.get(name, ()) if number < line]
        if not made:
            return False
        loaded = [number for number in self.loaded.get(name, ()) if number < line]
        return made[-1] > max(loaded, default=-1)


@dataclass
class _Found:
    tokens: list[str]
    ranges: list[tuple[str, str, list[str]]]


def _names(lines: Sequence[tuple[int, str]], columns: Mapping[str, tuple[Path, int]],
           variable: str) -> _Found:
    """The names of the block in their order, with no quoted text, no
    comment, no label line and no function name. A varlist range of two
    raw columns of one file (in a row function such as rowtotal(), or in a
    varlist command) becomes one range with its columns in file order. The
    varlist of a recode line counts, also a name right before "("."""
    tokens: list[str] = []
    ranges: list[tuple[str, str, list[str]]] = []
    seen_ranges: set[tuple[str, str]] = set()
    for _number, raw in lines:
        # The by prefix stays, because its varlist names columns too.
        command = _PREFIX.sub("", raw.strip())
        if not command or _LABEL.match(command):
            continue
        text = _clean(command)
        spans: list[str] = [found.group(1) for found in _ROW_CALL.finditer(text)]
        if _VARLIST_COMMAND.match(text):
            spans.append(text.split(",", 1)[0])
        for span in spans:
            for found in _RANGE.finditer(span):
                first, last = found.group(1), found.group(2)
                members = _members(first, last, columns)
                if members is None:
                    continue
                text = text.replace(found.group(0), " ")
                if (first, last) not in seen_ranges:
                    seen_ranges.add((first, last))
                    ranges.append((first, last, members))
        for token in [*_varlist(text), *_tokens(text)]:
            if token != variable and token not in tokens:
                tokens.append(token)
    return _Found(tokens, ranges)


def _members(first: str, last: str, columns: Mapping[str, tuple[Path, int]]
             ) -> list[str] | None:
    """The columns from ``first`` to ``last`` in the order of their file,
    or None when the two are not raw columns of one file in that order."""
    if first not in columns or last not in columns:
        return None
    (path, start), (other, end) = columns[first], columns[last]
    if path != other or start > end:
        return None
    return [name for name, (where, place) in columns.items()
            if where == path and start <= place <= end]


def _helpers(helpers: Sequence[str], creates: Mapping[str, list[int]],
             replaces: Mapping[str, list[int]], raw_lines: Sequence[str],
             code: Mapping[int, str], known: _Columns, cut_part: dict[str, Any],
             before: int) -> tuple[list[dict[str, Any]], list[tuple[str, str]]]:
    """Each helper with its lines: the last definition before the block,
    then the replace lines and the in-place lines (_in_place) between it
    and the block in line order, MAX_HELPER_LINES in all. The raw columns
    of the definition line come back as (column, helper), so the raw input
    of a helper such as ``tostring Brunch, gen(nace2_code)`` is profiled
    too.

    CHANGED (2026-10-07, check round 2): the in-place lines count. In GEO
    2022 the helper industrycat10 has "recode industrycat10 (1/3=1) (5/9=2)
    ..." between its gen and its replace. Before, the reply left it out,
    so the helper looked like NACE divisions."""
    part: list[dict[str, Any]] = []
    via: list[tuple[str, str]] = []
    for name in helpers[:MAX_HELPERS]:
        last = creates[name][-1]
        later = sorted({*(number for number in replaces.get(name, []) if number > last),
                        *(number for number in _in_place(code, name)
                          if last < number < before)})
        numbers = [last, *later][:MAX_HELPER_LINES]
        entry: dict[str, Any] = {"name": name, "lines": [
            _shown(number, raw_lines[number - 1]) for number in numbers]}
        more = len(later) + 1 - len(numbers)
        if more > 0:
            entry["more_lines"] = more
        part.append(entry)
        text = _clean(_command(code.get(last, "")))
        for token in [*_varlist(text), *_tokens(text)]:
            if (token != name and token in known.where
                    and not known.built(token, creates, last)
                    and all(token != item for item, _ in via)):
                via.append((token, name))
    if len(helpers) > MAX_HELPERS:
        left = list(helpers[MAX_HELPERS:])
        cut_part["helpers"] = left[:MAX_CUT_NAMES]
        if len(left) > MAX_CUT_NAMES:
            cut_part["helpers_more"] = len(left) - MAX_CUT_NAMES
    return part, via


def _block_rows(cut: _Cut, raw_lines: Sequence[str], code: Mapping[int, str],
                cut_part: dict[str, Any]) -> list[tuple[str, bool]]:
    """The lines of the cut as (shown text, is code). Over MAX_BLOCK_LINES
    lines or MAX_BLOCK_CHARS characters, the blank lines go first, then
    the comment lines from the top. Every code line stays."""
    rows = []
    for number in cut.numbers:
        raw = raw_lines[number - 1] if number - 1 < len(raw_lines) else ""
        kind = "code" if code.get(number) else ("blank" if not raw.strip() else "comment")
        rows.append((_shown(number, raw), kind))
        if len(raw.expandtabs(2).rstrip()) > MAX_LINE_CHARS:
            cut_part["long_lines"] = cut_part.get("long_lines", 0) + 1

    def over() -> bool:
        return (len(rows) > MAX_BLOCK_LINES
                or sum(len(text) + 1 for text, _ in rows) > MAX_BLOCK_CHARS)

    for kind, label in (("blank", "block_blank_lines"), ("comment", "block_comment_lines")):
        index = 0
        while over() and index < len(rows):
            if rows[index][1] == kind:
                rows.pop(index)
                cut_part[label] = cut_part.get(label, 0) + 1
            else:
                index += 1
    return [(text, kind == "code") for text, kind in rows]


def _fit(reply: dict[str, Any], block_rows: list[tuple[str, bool]]) -> None:
    """Keep the reply at or under MAX_REPLY_CHARS characters. Code removes
    today's codes first (the last column first), then the profiles of the
    last columns, then the far year lines, the helpers, the other names
    and the raw inputs from the end, then the comment lines of the block
    from the top and its code lines from the end. Then come the raw file
    names of the source and the names of ``cut`` (check round 1,
    2026-10-07: 600 helpers broke the cap). ``cut`` names what went, at
    most MAX_CUT_NAMES names in a list and a count of the rest. Last, the
    longest text loses its end, with "..." (check round 3, 2026-10-07:
    a refusal, a note or a folder name). A reply under the cap does not
    change, and a reply with no ``cut`` gets one only when a part goes."""

    def size() -> int:
        return len(to_json(reply))

    if size() <= MAX_REPLY_CHARS:
        return

    def count(part: str) -> None:
        cut = reply.setdefault("cut", {})
        cut[part] = cut.get(part, 0) + 1

    def note(part: str, value: Any) -> None:
        names = reply.setdefault("cut", {}).setdefault(part, [])
        names.insert(0, value)
        if len(names) > MAX_CUT_NAMES:
            names.pop()
            count(f"{part}_more")

    for entry in reversed(reply.get("today") or []):
        if size() <= MAX_REPLY_CHARS:
            return
        if "codes" in entry:
            entry.pop("codes")
            note("today_codes", entry["column"])
    while size() > MAX_REPLY_CHARS and reply.get("profiles"):
        gone = reply["profiles"].pop()
        note("profiles", gone["column"])
        reply["today"] = [item for item in reply.get("today") or []
                          if item["column"] != gone["column"]]
    while size() > MAX_REPLY_CHARS and len(reply.get("other_years") or []) > 1:
        reply["other_years"].pop()
        count("other_years")
    while size() > MAX_REPLY_CHARS and reply.get("helpers"):
        note("helpers", reply["helpers"].pop()["name"])
    while size() > MAX_REPLY_CHARS and reply.get("other_names"):
        reply["other_names"].pop()
        count("other_names")
    raw = reply.get("raw_inputs") or {}
    while size() > MAX_REPLY_CHARS and raw:
        last = list(raw)[-1]
        raw[last].pop()
        if not raw[last]:
            raw.pop(last)
        count("raw_inputs")
    index = 0
    while size() > MAX_REPLY_CHARS and index < len(block_rows):
        if block_rows[index][1]:
            index += 1
            continue
        block_rows.pop(index)
        reply["block"].pop(index)
        count("block_comment_lines")
    while size() > MAX_REPLY_CHARS and block_rows:
        block_rows.pop()
        reply["block"].pop()
        count("block_code_lines")
    files = (reply.get("source") or {}).get("raw_files") or []
    while size() > MAX_REPLY_CHARS and files:
        files.pop()
        count("raw_files_more")
    cut = reply.get("cut") or {}
    for part in [name for name, value in cut.items() if isinstance(value, list)]:
        while size() > MAX_REPLY_CHARS and cut[part]:
            cut[part].pop()
            count(f"{part}_more")
    while size() > MAX_REPLY_CHARS:
        place = _longest_text(reply)
        if place is None:
            break
        holder, at, text = place
        keep = max(len(text) - (size() - MAX_REPLY_CHARS) - 3, 0)
        holder[at] = text[:keep] + "..."
    if size() > MAX_REPLY_CHARS:
        # No text is longer than "..." and the reply is still too long.
        # No reply of this module has that shape; the line keeps the cap.
        reply.clear()
        reply.update({"status": "refused", "reason": TOO_LONG})


def _longest_text(value: Any) -> tuple[Any, Any, str] | None:
    """(the dict or list that holds it, its key or index, the text) of the
    longest text of more than 3 characters in the reply, or None."""
    best: tuple[Any, Any, str] | None = None
    stack = [value]
    while stack:
        holder = stack.pop()
        items = (holder.items() if isinstance(holder, dict)
                 else enumerate(holder) if isinstance(holder, list) else ())
        for at, item in items:
            if isinstance(item, str):
                if len(item) > 3 and (best is None or len(item) > len(best[2])):
                    best = (holder, at, item)
            elif isinstance(item, (dict, list)):
                stack.append(item)
    return best


__all__ = ["Answer", "EARLIER_WORDS", "EarlierYears", "MAX_REPLY_CHARS", "PART",
           "ROOT_ENV", "TOOL", "Year", "named_variable", "profile_columns",
           "to_json", "today_columns"]
