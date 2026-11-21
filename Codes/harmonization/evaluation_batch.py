"""The evaluation batch: propose, compare and judge for a list of surveys.

    harmonization evaluate --list surveys.txt --requests N
    python3 Codes/harmonization/harmonize.py evaluate --list surveys.txt --requests N

Added (2026-10-29, evaluation). The owner wants to test the agents on 10 to
20 surveys that his team already harmonized. Owner, 2026-10-28: "we have to
do this now like the judge but a simplified version ... propose the do file
then compare the do file then evaluate… that should be simple". He also
said: "for harmonization prep, I only want to do the assembly" and "I don't
want it to have so much blockers. I want to test how capable it is
currently".

The list file holds one survey folder on each line. A blank line and a line
that starts with # are skipped. A repeated line counts once. A relative path
is read from the folder of the list file. The batch folder is
"<list name>-eval" next to the list file. It holds batch.json, summary.md,
lessons.md, copies/ and results/.

For each survey the batch does these steps:

1. The free check: eval_judge.py --check finds the team's do-file and writes
   check.json. A survey with no team do-file is left out. The batch also
   counts the .dta files of the raw master for the prep reservation.
2. One typed yes for the whole batch. Enter is a free dry run.
3. The copy: the raw master goes into copies/<SURVEY>, beside a GLD folder
   that holds only Work. The copy holds no team file, so no agent and no
   prep step can read the team's code.
4. Prep (the assembly only), the run of the agents (eval_run.py) and the
   judge (eval_judge.py), each as a child process through start_stage. The
   summary runs once at the end.

batch.json keeps the state of each survey after each stage. The same
command again goes on from the first open stage of the first open survey.
--requests limits one start of the command. Before a stage starts, the
stage and the later stages of the same survey must fit in the requests
that are left, so a survey does not start when it cannot finish.

CHANGED (2026-10-29, evaluation landing): a survey whose prep, run or
judge stopped in an earlier start is skipped with one line, so a stop that
repeats is not paid again by itself. --retry starts the stopped stage
again. A limit stop and Ctrl-C are not such stops, and a new start goes on
after them. The batch checker found that each start paid again for the
same stop.

CHANGED (2026-10-29, token log): each start of prep, the run and the judge
gets its own token log, <results>/tokens/prep-, run- or judge-<UTC
time>.jsonl, through the environment value GLD_TOKEN_LOG. Each model
request of the stage adds one line (usage_ledger.add). After the stage
ends, the batch adds up the lines into batch.json: the tokens of each
stage, of each survey and of the batch. A start whose token log has another
count of lines than the requests that the stage counted gets one flag line,
and the batch goes on. The survey line and the last lines give the tokens.
Owner, 2026-10-29: "Can we also calculate the tokens for each request
religiously so we have the total tokens".

CHANGED (2026-10-29, prep count): the requests that one start of prep used
are the lines of its token log. Before, the batch counted the whole
reservation of prep after prep ended, because prep writes no count of its
own. Then the survey line and "Used X of N requests." showed far more
requests than summary.md. The reservation stays the check before the start.
When the batch cannot read the token log of prep, prep counts its whole
reservation, as before, and one line says so.

CHANGED (2026-10-29, prep count): a start of the run or the judge that ends
with Ctrl-C gets no compare of its token log. A request that Ctrl-C cut has
a line, but the stage did not count it.

The batch reads no data row. It reads the names of files, the JSON records
of the stages, the token logs and their exit codes.
"""
from __future__ import annotations

import argparse
import codecs
import json
import locale
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
for _folder in (HERE, CODES / "readiness", CODES / "questionnaire_index"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import compare_inventory  # noqa: E402
import file_retry  # noqa: E402

# The scripts of the stages. Each one has main(argv) -> int.
PREP_SCRIPT = CODES / "readiness" / "run_harmonization_prep.py"
RUN_SCRIPT = HERE / "eval_run.py"
JUDGE_SCRIPT = HERE / "eval_judge.py"

# Prep does the assembly only, with no question to a person. The batch has
# no keyboard, so --classify-live and --assemble-live give the yes of the
# billable step data prep. The yes of the batch covers these requests,
# because the prep reservation counts them. --no-docs, --no-convert and
# --force keep doc prep, the conversions and the moves of identical files
# out of the copy.
PREP_FLAGS = ("--no-profile", "--no-labels", "--duplicates-live", "--no-chat",
              "--classify-live", "--assemble-live", "--no-docs",
              "--no-convert", "--force")
KEEP_FLAG = "--keep-suggested"
# Without --keep-suggested, each keep rule of a merge gets "1 3" on stdin.
# Thirty lines cover every merge of a survey, and a refused answer too.
KEEP_LINES = "1 3\n" * 30

# The exit codes of the stages.
OK = 0
LIMIT = 3
REFUSED = 4
INTERRUPTED = 130

# The states of a survey, in order. A stage is done when the state of its
# survey is at or after the state that the stage gives.
STATES = ("new", "checked", "copied", "prep done", "proposed", "judged")
STAGE_STATE = {"check": "checked", "copy": "copied", "prep": "prep done",
               "propose": "proposed", "judge": "judged"}
WORK_STAGES = ("copy", "prep", "propose", "judge")
STAGE_WORDS = {"copy": "the copy", "prep": "prep", "propose": "the run",
               "judge": "the judge"}

# The request reservations of one survey. Prep makes at most 6 sends for
# the classification, 34 for the keys of each dataset, 24 for each join and
# 32 for the duplicates of each dataset: 90n - 18 for n datasets. The doc
# map reserves 120 before its plan is known. The run reserves 460 for the
# sessions and 20 for one find again of each of the 10 agents. The judge
# reserves one answer and one repair for each agent variable, and 160
# before the run lists the variables.
# CHANGED (2026-11-12, section 10): the run reserve is 660. It was 598 (418
# and 20 for each of 9 agents). The agent Secondary activity adds its find
# (20), its fill (10), the requests after its fill (12) and one find again
# (20).
DOC_MAP_RESERVE = 120
RUN_RESERVE = 660
JUDGE_RESERVE = 160
JUDGE_PER_VARIABLE = 2

BATCH_FILE = "batch.json"

# The token log (usage_ledger.TOKEN_LOG_VARIABLE): the environment value
# that names it, its folder in the results of a survey, and the sums that
# the batch keeps. "requests" counts the lines, and "no_usage" the lines
# with the usage "missing".
TOKEN_LOG_VARIABLE = "GLD_TOKEN_LOG"
TOKEN_FOLDER = "tokens"
TOKEN_KEYS = ("input", "output", "cached_input", "requests", "no_usage")
# The first word of the name of a token log, by stage. The pages call the
# steps prep, the run and the judge, so the file of the run starts with
# "run". Added (2026-10-29, prep count).
TOKEN_FILE_WORDS = {"prep": "prep", "propose": "run", "judge": "judge"}

# The stops of a stage that ran and did not end well, with the words of the
# skip line. A new start skips a survey with one of these stops, so the
# same stop is not paid again by itself. --retry starts the stage again.
# A limit stop and Ctrl-C are not in this list.
STAGE_STOPS = {"prep stopped": "Prep stopped",
               "run stopped": "The run stopped",
               "run failed": "The run failed",
               "run refused": "The run did not start",
               "judge stopped": "The judge stopped"}

# The lines on the screen.
CHECK_START = ("The free check reads the team folder of each survey. It makes "
               "no model call.")
LIST_MISSING = "The list file {path} does not exist."
LIST_UNREADABLE = "The list file {path} cannot be read ({error})."
LIST_CODE_PAGE = ("The list file is not UTF-8 text, so the batch reads it with "
                  "the code page {encoding}.")
NO_SURVEYS = "The list names no survey folder."
LINE_NO_FOLDER = "{line}: left out. The folder does not exist."
LINE_NOT_SURVEY = "{line}: left out. This is not a GLD survey folder."
LINE_SKIPPED = ("{survey}: skipped. {reason} in an earlier start. To start it "
                "again, add --retry.")
LINE_TWICE = "{survey}: left out. The list names this survey twice."
LINE_NO_MASTER = "{survey}: left out. The survey has no raw master folder."
LINE_FOUND = ("{survey}: team do-file found ({do_file}). {datasets} in "
              "Data/Stata.")
LINE_DOC_FILES = " Team files in Doc stay out of the copy: {count}."
LINE_NO_KEY = "{survey}: left out. The GLD folder has no team do-file."
LINE_CHECK_FAILED = ("{survey}: left out. The check stopped with exit {code}. "
                     "See {log}.")
LINE_DONE_BEFORE = "{survey}: judged in an earlier start."
NOTHING_OPEN = "No survey of the list can start. Nothing paid ran."
ALL_JUDGED = "Every survey of the list is judged. Nothing paid ran."
YES_PROMPT = ("Type yes to start: up to {requests} requests on {count} "
              "{surveys} (Enter stops). ")
DRY_RUN = "Nothing was copied and no paid step ran. The check was free."
COPY_START = "{survey}: the copy of the raw master starts ({copy})."
STAGE_START = "{survey}: {stage} started. The screen goes to {log}."
LINE_COPY_FAILED = "{survey}: the copy failed. {error}"
LINE_NOT_STARTED = "{survey}: {stage} did not start. {error}"
LINE_PREP_STOPPED = ("{survey}: prep stopped. Prep saved no assembled dataset "
                     "(exit {code}). See {log}.")
LINE_RUN_STOPPED = "{survey}: the run stopped. {why}"
LINE_RUN_FAILED = ("{survey}: the run failed. It approved no card and saved no "
                   "draft. See {log}.")
LINE_REFUSED = "{survey}: the run did not start. {why}"
LINE_JUDGE_STOPPED = "{survey}: the judge stopped. {why}"
LINE_JUDGED = ("{survey}: judged. The survey used {used} requests, {input} "
               "input tokens and {output} output tokens.")
# The flag lines of a start whose token log does not agree with the count of
# requests of the stage.
GAP_NO_COUNT = "{survey}: {requests} of {stage} {verb} no token count."
GAP_EXTRA = ("{survey}: the token log of {stage} has {lines} more than the "
             "requests that {stage} counted.")
# The line of a start of prep whose token log the batch cannot read. Added
# (2026-10-29, prep count).
LINE_PREP_UNREAD = ("{survey}: the batch cannot read the token log of prep "
                    "({path}), so prep counts its whole reservation of "
                    "{reserved} requests.")
SEE_LOG = "Exit {code}. See {log}."
LIMIT_LINE = ("Stopped at the request limit. {survey} needs {need} requests "
              "for {steps}, and {left} of {requests} are left. To go on, run "
              "the same command again with --requests {need} or more.")
CHILD_LIMIT = ("Stopped at the request limit. {stage} of {survey} needs more "
               "than the {left} requests that were left. To go on, run the "
               "same command again.")
INTERRUPTED_LINE = ("The batch stopped (Ctrl-C). Run the same command again "
                    "to go on.")
USED_LINE = "Used {used} of {requests} requests."
# The input tokens of the gateway include the cached input tokens, so the
# cached count is a part of the input count.
TOKENS_LINE = "Tokens: {input} input ({cached} of them cached) and {output} output."
ALL_STARTS_LINE = ("Tokens of all starts: {input} input ({cached} of them "
                   "cached) and {output} output.")
SUMMARY_LINE = "Summary: {path}"
LESSONS_LINE = "Lessons: {path}"
SUMMARY_FAILED = "The summary stopped with exit {code}. See {log}."


class Interrupted(Exception):
    """A Ctrl-C reached the batch or a stage, so the batch stops."""


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def join_words(words: list[str]) -> str:
    """"a", "a and b" or "a, b and c"."""
    if len(words) < 2:
        return "".join(words)
    return ", ".join(words[:-1]) + " and " + words[-1]


# ---------------------------------------------------------------------------
# the stage start
# ---------------------------------------------------------------------------


def start_stage(argv: list[str], stdin_text: str | None, log: Path,
                token_log: Path | None = None) -> int:
    """Start one stage as a child process and wait for it.

    ``argv`` is the script of the stage and its arguments. The child is
    ``sys.executable`` with that list. Its screen goes to the end of
    ``log``. ``stdin_text`` goes to its input, and None gives it an input
    that is closed at once. A Ctrl-C reaches the child too, so the batch
    waits for the child to end and gives 130.

    CHANGED (2026-10-29, token log): ``token_log`` goes to the child as
    GLD_TOKEN_LOG, so each model request of the child adds one line to it.
    A stage with no token log gets no GLD_TOKEN_LOG, so it never writes into
    the token log of another stage.
    """
    log = Path(log)
    log.parent.mkdir(parents=True, exist_ok=True)
    environment = dict(os.environ, PYTHONIOENCODING="utf-8")
    environment.pop(TOKEN_LOG_VARIABLE, None)
    if token_log is not None:
        environment[TOKEN_LOG_VARIABLE] = str(token_log)
    with log.open("a", encoding="utf-8") as handle:
        handle.write(f"\n{now()} start: {' '.join(str(part) for part in argv)}"
                     "\n")
        handle.flush()
        process = subprocess.Popen(
            [sys.executable, *[str(part) for part in argv]],
            stdin=subprocess.DEVNULL if stdin_text is None else subprocess.PIPE,
            stdout=handle, stderr=subprocess.STDOUT, env=environment,
            text=True, encoding="utf-8")
        try:
            process.communicate(input=stdin_text)
        except KeyboardInterrupt:
            try:
                process.wait(timeout=60)
            except (KeyboardInterrupt, subprocess.TimeoutExpired):
                process.kill()
                process.wait()
            return INTERRUPTED
    return process.returncode


# ---------------------------------------------------------------------------
# the token log
# ---------------------------------------------------------------------------


def no_tokens() -> dict[str, int]:
    return {key: 0 for key in TOKEN_KEYS}


def add_tokens(total: dict[str, Any], more: dict[str, Any]) -> dict[str, Any]:
    """Add the sums of ``more`` to ``total`` and give ``total``."""
    for key in TOKEN_KEYS:
        total[key] = int(total.get(key) or 0) + int(more.get(key) or 0)
    return total


def token_log_path(results: Path, stage: str) -> Path:
    """A new token log for one start of ``stage``:
    <results>/tokens/<word>-<UTC time>.jsonl. The name of each start is
    new, so a second start never adds the lines of the first one again.

    CHANGED (2026-10-29, prep count): the word is prep, run or judge
    (TOKEN_FILE_WORDS). Before, the file of the run started with "propose",
    a word that no page uses. No code reads a token log by its name: the
    batch keeps the path of each start and reads that path."""
    folder = Path(results) / TOKEN_FOLDER
    word = TOKEN_FILE_WORDS.get(stage, stage)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    path = folder / f"{word}-{stamp}.jsonl"
    number = 2
    while path.exists():
        path = folder / f"{word}-{stamp}-{number}.jsonl"
        number += 1
    return path


def _token_count(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return 0
    return value


def read_token_log(path: Path) -> dict[str, int]:
    """The sums of one token log. Each line is one request. A line with the
    usage "missing", and a line that is not a JSON object (a write that a
    stop cut), counts as a request with no usage and no token. A file that
    cannot be read gives 0 for each sum."""
    sums = token_log_sums(path)
    return no_tokens() if sums is None else sums


def token_log_sums(path: Path) -> dict[str, int] | None:
    """The sums of one token log, as read_token_log gives them, or None when
    the file cannot be read. Added (2026-10-29, prep count): prep counts the
    lines only when the batch can read them."""
    sums = no_tokens()
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for raw in text.splitlines():
        if not raw.strip():
            continue
        sums["requests"] += 1
        try:
            item = json.loads(raw)
        except ValueError:
            item = None
        if not isinstance(item, dict) or item.get("usage") != "reported":
            sums["no_usage"] += 1
            continue
        sums["input"] += _token_count(item.get("input_tokens"))
        sums["output"] += _token_count(item.get("output_tokens"))
        sums["cached_input"] += _token_count(item.get("cached_input_tokens"))
    return sums


def entry_tokens(entry: dict[str, Any]) -> dict[str, int]:
    """The tokens of one survey: the sum of the tokens of its stages."""
    total = no_tokens()
    for stage in entry.get("stages", {}).values():
        if isinstance(stage, dict) and isinstance(stage.get("tokens"), dict):
            add_tokens(total, stage["tokens"])
    return total


def record_tokens(record: dict[str, Any]) -> dict[str, int]:
    """The tokens of the batch: the sum over its surveys and all starts."""
    total = no_tokens()
    for entry in record.get("surveys", []):
        add_tokens(total, entry_tokens(entry))
    return total


def token_words(tokens: dict[str, Any]) -> dict[str, str]:
    """The counts of a token line, with a comma between the thousands."""
    return {"input": f"{int(tokens.get('input') or 0):,}",
            "cached": f"{int(tokens.get('cached_input') or 0):,}",
            "output": f"{int(tokens.get('output') or 0):,}"}


# ---------------------------------------------------------------------------
# the files
# ---------------------------------------------------------------------------


def read_json(path: Path) -> dict[str, Any] | None:
    """One JSON object from the disk, or None."""
    try:
        held = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return held if isinstance(held, dict) else None


def write_json(path: Path, data: dict[str, Any]) -> None:
    """Write the file in one step, so a stop never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(handle, "w", encoding="utf-8") as stream:
        stream.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    file_retry.replace(temporary, path)


def file_time(path: Path) -> int | None:
    try:
        return Path(path).stat().st_mtime_ns
    except OSError:
        return None


def fresh_json(path: Path, before: int | None) -> dict[str, Any] | None:
    """The file when the stage wrote it, or None when the stage left it as it
    was. An old file from an earlier start gives no count."""
    after = file_time(path)
    if after is None or after == before:
        return None
    return read_json(path)


def code_page() -> str:
    """The Windows code page of the machine for a list file that is not
    UTF-8: the preferred encoding of Python, else the encoding of the locale
    (Python in UTF-8 mode), else cp1252. A UTF-8 name never counts, because
    the file is not UTF-8."""
    for found in (locale.getpreferredencoding(False),
                  getattr(locale, "getencoding", lambda: "")()):
        try:
            if found and codecs.lookup(found).name != "utf-8":
                return found
        except LookupError:
            continue
    return "cp1252"


def list_text(path: Path, say: Callable[[str], None] | None = None) -> str:
    """The text of the list file. UTF-8 first, with or without a BOM. A file
    that Notepad saved in the Windows code page gets one line, and the code
    page reads it. An OSError goes up."""
    data = Path(path).read_bytes()
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    encoding = code_page()
    if say is not None:
        say(LIST_CODE_PAGE.format(encoding=encoding))
    return data.decode(encoding, errors="replace")


def read_list(path: Path, say: Callable[[str], None] | None = None) -> list[Path]:
    """The survey folders of the list file, each one once."""
    folders: list[Path] = []
    seen: set[str] = set()
    for raw in list_text(path, say).splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if len(line) > 1 and line[0] == line[-1] and line[0] in "\"'":
            line = line[1:-1].strip()
        folder = Path(line).expanduser()
        if not folder.is_absolute():
            folder = path.parent / folder
        key = os.path.normcase(os.path.abspath(folder))
        if key in seen:
            continue
        seen.add(key)
        folders.append(Path(os.path.abspath(folder)))
    return folders


# ---------------------------------------------------------------------------
# the batch record
# ---------------------------------------------------------------------------


@dataclass
class Batch:
    """One start of the batch command."""

    folder: Path
    requests: int
    # start(argv, stdin_text, log), and token_log=<path> for a paid stage.
    start: Callable[..., int]
    say: Callable[[str], None]
    record: dict[str, Any]
    # The requests that this start used.
    used: int = 0
    # The sums of the token logs of this start (TOKEN_KEYS).
    tokens: dict[str, int] = field(default_factory=no_tokens)
    # --retry: start again the stage that stopped in an earlier start.
    retry: bool = False
    # Whether prep lists --keep-suggested, once it is known.
    keep_flag: bool | None = None
    # The survey, its raw master and its GLD folder, by survey name.
    found: dict[str, tuple[Any, Path, Path | None]] = field(
        default_factory=dict)

    def copy(self, name: str) -> Path:
        return self.folder / "copies" / name

    def results(self, name: str) -> Path:
        return self.folder / "results" / name

    def entry(self, name: str, folder: Path) -> dict[str, Any]:
        for entry in self.record["surveys"]:
            if entry["survey"] == name:
                entry["folder"] = str(folder)
                return entry
        entry = {"survey": name, "folder": str(folder), "state": "new",
                 "stop": None, "datasets": None, "team_do": None,
                 "stages": {}}
        self.record["surveys"].append(entry)
        return entry

    def save(self) -> None:
        """Write batch.json. CHANGED (2026-10-29, token log): each survey
        keeps the sum of the tokens of its stages, and the batch keeps the
        sum over its surveys, both over all starts."""
        self.record["updated_utc"] = now()
        self.record["used_all_starts"] = sum(
            int(stage.get("used") or 0)
            for entry in self.record["surveys"]
            for stage in entry["stages"].values())
        for entry in self.record["surveys"]:
            entry["tokens"] = entry_tokens(entry)
        self.record["tokens"] = record_tokens(self.record)
        write_json(self.folder / BATCH_FILE, self.record)


def load_record(folder: Path, list_file: Path) -> dict[str, Any]:
    record = read_json(folder / BATCH_FILE) or {}
    surveys = record.get("surveys")
    record["surveys"] = [entry for entry in surveys
                         if isinstance(entry, dict) and entry.get("survey")] \
        if isinstance(surveys, list) else []
    for entry in record["surveys"]:
        if entry.get("state") not in STATES:
            entry["state"] = "new"
        if not isinstance(entry.get("stages"), dict):
            entry["stages"] = {}
    record["list"] = str(list_file)
    return record


def done(entry: dict[str, Any], stage: str) -> bool:
    return STATES.index(entry["state"]) >= STATES.index(STAGE_STATE[stage])


def set_state(entry: dict[str, Any], stage: str) -> None:
    if not done(entry, stage):
        entry["state"] = STAGE_STATE[stage]


# ---------------------------------------------------------------------------
# the request count
# ---------------------------------------------------------------------------


def run_index_entries(results: Path) -> list[dict[str, Any]] | None:
    """The entries of run-index.json, or None when the file is missing.

    The file can hold a list of entries, an object of entries by variable,
    or an object with such a list or object under "variables"."""
    data: Any = None
    try:
        data = json.loads((results / "run-index.json").read_text(
            encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if isinstance(data, dict) and "variables" in data:
        data = data["variables"]
    if isinstance(data, dict):
        data = list(data.values())
    if not isinstance(data, list):
        return None
    return [item for item in data if isinstance(item, dict)]


def reservation(batch: Batch, entry: dict[str, Any], stage: str) -> int:
    """The requests that ``stage`` of the survey reserves."""
    if stage == "prep":
        return 90 * max(1, int(entry.get("datasets") or 0)) - 18
    if stage == "propose":
        return DOC_MAP_RESERVE + RUN_RESERVE
    if stage == "judge":
        entries = run_index_entries(batch.results(entry["survey"]))
        if entries is None:
            return JUDGE_RESERVE
        agents = [item for item in entries if item.get("kind") != "code"]
        return JUDGE_PER_VARIABLE * len(agents)
    return 0


def count(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def run_used(eval_record: dict[str, Any] | None) -> int:
    """The requests of the run stage from eval.json. A part with no count
    counts its whole reservation."""
    requests = (eval_record or {}).get("requests")
    requests = requests if isinstance(requests, dict) else {}
    used = 0
    for part, reserve in (("doc_map", DOC_MAP_RESERVE), ("run", RUN_RESERVE)):
        held = requests.get(part)
        number = count(held.get("used")) if isinstance(held, dict) else None
        used += reserve if number is None else number
    return used


def run_counted(eval_record: dict[str, Any] | None) -> int | None:
    """The requests that the run counted in eval.json (the doc map and the
    run), or None when a part has no count. Added (2026-10-29, token log):
    the count that the token log of the run must agree with."""
    requests = (eval_record or {}).get("requests")
    if not isinstance(requests, dict):
        return None
    total = 0
    for part in ("doc_map", "run"):
        held = requests.get(part)
        number = count(held.get("used")) if isinstance(held, dict) else None
        if number is None:
            return None
        total += number
    return total


# ---------------------------------------------------------------------------
# the check
# ---------------------------------------------------------------------------


def dataset_count(master: Path) -> int:
    """The .dta files at the top of Data/Stata of the raw master."""
    return sum(1 for path in compare_inventory.raw_files(master)["Stata"]
               if path.suffix.lower() == ".dta")


def stage_record(entry: dict[str, Any], stage: str,
                 reserved: int) -> dict[str, Any]:
    record = entry["stages"].setdefault(stage, {"used": 0, "starts": 0})
    record.update(started_utc=now(), ended_utc=None, exit=None,
                  reserved=reserved)
    record["starts"] = int(record.get("starts") or 0) + 1
    return record


def end_stage(record: dict[str, Any], code: int | None) -> None:
    record["exit"] = code
    record["ended_utc"] = now()


def check_survey(batch: Batch, folder: Path,
                 names: set[str]) -> dict[str, Any] | None:
    """The free check of one list line. Returns the survey entry when the
    survey has open work, else None."""
    if not folder.is_dir():
        batch.say(LINE_NO_FOLDER.format(line=folder))
        return None
    survey = compare_inventory.resolve_survey(folder)
    if survey is None:
        batch.say(LINE_NOT_SURVEY.format(line=folder))
        return None
    name = survey.name
    if name in names:
        batch.say(LINE_TWICE.format(survey=name))
        return None
    names.add(name)
    entry = batch.entry(name, folder)
    if entry["state"] == "judged":
        batch.say(LINE_DONE_BEFORE.format(survey=name))
        return None
    if entry.get("stop") in STAGE_STOPS and not batch.retry:
        batch.say(LINE_SKIPPED.format(survey=name,
                                      reason=STAGE_STOPS[entry["stop"]]))
        return None
    gld = compare_inventory.newest_gld(survey)
    master = (compare_inventory.reference_master(survey, gld) if gld
              else compare_inventory.newest_master(survey))
    if master is None:
        entry["stop"] = "no raw master"
        batch.say(LINE_NO_MASTER.format(survey=name))
        return None
    batch.found[name] = (survey, master, gld)
    entry["datasets"] = dataset_count(master)
    results = batch.results(name)
    results.mkdir(parents=True, exist_ok=True)
    log = results / "check-log.txt"
    check_file = results / "check.json"
    before = file_time(check_file)
    record = stage_record(entry, "check", 0)
    code = batch.start(
        [str(JUDGE_SCRIPT), "--check", str(folder), "--results", str(results)],
        None, log)
    end_stage(record, code)
    if code == INTERRUPTED:
        raise Interrupted
    check = fresh_json(check_file, before) or {}
    status = check.get("status")
    record["status"] = status
    if code == OK and status in (None, "key found"):
        set_state(entry, "check")
        # The stop of a stage stays until the stage starts again, so a dry
        # run with --retry keeps it.
        if entry.get("stop") not in STAGE_STOPS:
            entry["stop"] = None
        team_do = check.get("team_do")
        entry["team_do"] = team_do
        datasets = entry["datasets"]
        line = LINE_FOUND.format(
            survey=name,
            do_file=Path(team_do).name if team_do else "name not given",
            datasets=f"{datasets} dataset" + ("" if datasets == 1 else "s"))
        doc_files = check.get("doc_files")
        if isinstance(doc_files, list) and doc_files:
            line += LINE_DOC_FILES.format(count=len(doc_files))
        batch.say(line)
        return entry
    if code == REFUSED or status == "no key":
        entry["stop"] = "no key"
        batch.say(LINE_NO_KEY.format(survey=name))
    else:
        entry["stop"] = f"the check stopped with exit {code}"
        batch.say(LINE_CHECK_FAILED.format(survey=name, code=code, log=log))
    return None


# ---------------------------------------------------------------------------
# the copy
# ---------------------------------------------------------------------------


def make_copy(survey: Any, master: Path, gld: Path | None,
              copy: Path) -> None:
    """Copy the raw master into ``copy``, beside a GLD folder with only Work.

    The copy holds no team file: no Programs folder, no Data/Harmonized
    folder and no file of the harmonized Doc folder. A do-file whose name
    starts with the name of a GLD folder of the survey is the team's
    do-file, so it stays out even when it sits in the raw master. The
    copy gets the doc maps of the real survey when it has them. A copy
    that an earlier start left half done is filled again.
    """
    team_names = tuple(folder.name.casefold()
                       for folder in getattr(survey, "harmonized", ()))

    def team_files(_where: str, names: list[str]) -> list[str]:
        return [name for name in names
                if name.casefold().endswith(".do")
                and name.casefold().startswith(team_names)]

    copy.mkdir(parents=True, exist_ok=True)
    shutil.copytree(master, copy / master.name, ignore=team_files,
                    dirs_exist_ok=True)
    version = compare_inventory.gld_version(gld) if gld else ""
    work = copy / f"{master.name}_{version or 'V01'}_A_GLD" / "Work"
    work.mkdir(parents=True, exist_ok=True)
    import prep_paths  # noqa: PLC0415 - Codes/readiness

    docmap = (prep_paths.work_folder(survey.container)
              / "harmonization-readiness" / "docmap")
    if docmap.is_dir():
        shutil.copytree(docmap, work / "harmonization-readiness" / "docmap",
                        dirs_exist_ok=True)


def copy_ready(batch: Batch, entry: dict[str, Any]) -> bool:
    """Whether the copy of an earlier start is still there."""
    copy = batch.copy(entry["survey"])
    return copy.is_dir() and any(
        child.is_dir() and child.name.endswith("_A_GLD")
        for child in copy.iterdir())


# ---------------------------------------------------------------------------
# the stages of one survey
# ---------------------------------------------------------------------------


def prep_has_keep_flag(batch: Batch) -> bool:
    """Whether the prep --help text lists --keep-suggested."""
    if batch.keep_flag is None:
        log = batch.folder / "prep-help.txt"
        log.write_text("", encoding="utf-8")
        batch.start([str(PREP_SCRIPT), "--help"], None, log)
        try:
            text = log.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        batch.keep_flag = KEEP_FLAG in text
    return batch.keep_flag


def prep_finished(copy: Path) -> bool:
    import progress  # noqa: PLC0415 - Codes/readiness
    import question_index  # noqa: PLC0415 - Codes/questionnaire_index

    return progress.prep_done(question_index.harmonization_folder(copy))


def need_for(batch: Batch, entry: dict[str, Any], stage: str) -> int:
    """The reservation of ``stage`` and of the later open stages of the
    survey."""
    later = WORK_STAGES[WORK_STAGES.index(stage):]
    return sum(reservation(batch, entry, name) for name in later
               if not done(entry, name))


def stop_survey(batch: Batch, entry: dict[str, Any], reason: str,
                line: str) -> str:
    entry["stop"] = reason
    batch.save()
    batch.say(line)
    return "stopped"


def start_paid(batch: Batch, entry: dict[str, Any], record: dict[str, Any],
               stage: str, argv: list[str], stdin_text: str | None,
               log: Path) -> tuple[int, dict[str, int], Path | None]:
    """Start a stage that can call the model, with a new token log.

    Added (2026-10-29, token log). After the stage ends, with any exit
    code, also after a Ctrl-C or a start that fails, the batch reads the
    token log of this start and adds its sums to the tokens of the stage
    and of this start.

    CHANGED (2026-10-29, prep count): the batch makes the empty token log
    before the start. So a start with no model request has a file with no
    line, and a file that is not there after the start is a file that the
    batch cannot read. It gives the exit code, the sums, and the path of
    the token log when the batch cannot read it (else None)."""
    path = token_log_path(batch.results(entry["survey"]), stage)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.touch(exist_ok=True)
    except OSError:
        pass
    unread: Path | None = None
    try:
        code = batch.start(argv, stdin_text, log, token_log=path)
    finally:
        sums = token_log_sums(path)
        if sums is None:
            sums, unread = no_tokens(), path
        add_tokens(record.setdefault("tokens", no_tokens()), sums)
        add_tokens(batch.tokens, sums)
        if path.is_file():
            record.setdefault("token_logs", []).append(path.name)
    return code, sums, unread


def check_tokens(batch: Batch, entry: dict[str, Any], record: dict[str, Any],
                 stage: str, counted: int | None,
                 sums: dict[str, int], code: int | None = None) -> None:
    """Compare the lines of the token log of one start with the requests
    that the stage counted in that start.

    Added (2026-10-29, token log). When the two differ, the batch prints
    one flag line and keeps the gap in ``token_gaps`` of the stage. It never
    stops the batch (the owner's rule: checks flag and go on). A stage with
    no count of its own (prep, or a stage that wrote no record) gives no
    compare.

    CHANGED (2026-10-29, prep count): a start that ended with Ctrl-C (exit
    130) gives no compare. The stage sets its counts at the end of a part,
    and a request that Ctrl-C cut has a line but no record. The sums of its
    token log still count."""
    if counted is None or code == INTERRUPTED:
        return
    lines = int(sums.get("requests") or 0)
    if lines == counted:
        return
    record.setdefault("token_gaps", []).append(
        {"started_utc": record.get("started_utc"), "counted": counted,
         "lines": lines})
    words = STAGE_WORDS[stage]
    if counted > lines:
        missing = counted - lines
        batch.say(GAP_NO_COUNT.format(
            survey=entry["survey"], stage=words,
            requests=f"{missing} request" + ("" if missing == 1 else "s"),
            verb="has" if missing == 1 else "have"))
    else:
        extra = lines - counted
        batch.say(GAP_EXTRA.format(
            survey=entry["survey"], stage=words,
            lines=f"{extra} line" + ("" if extra == 1 else "s")))


def why(record: dict[str, Any] | None, code: int, log: Path) -> str:
    stop = (record or {}).get("stop")
    if isinstance(stop, dict) and stop.get("line"):
        return str(stop["line"])
    return SEE_LOG.format(code=code, log=log)


def run_prep(batch: Batch, entry: dict[str, Any], record: dict[str, Any],
             copy: Path, results: Path) -> str:
    name = entry["survey"]
    log = results / "prep-log.txt"
    keep = prep_has_keep_flag(batch)
    argv = [str(PREP_SCRIPT), str(copy), *PREP_FLAGS]
    if keep:
        argv.append(KEEP_FLAG)
    batch.say(STAGE_START.format(survey=name, stage="prep", log=log))
    # CHANGED (2026-10-29, token log): prep gets a token log. Prep counts no
    # requests of its own, so there is no compare.
    code, sums, unread = start_paid(batch, entry, record, "prep", argv,
                                    None if keep else KEEP_LINES, log)
    end_stage(record, code)
    # CHANGED (2026-10-29, prep count): prep writes no count of its calls,
    # so the lines of its token log are the requests that this start used.
    # A token log that the batch cannot read leaves the whole reservation,
    # as before, and one line says so.
    if unread is None:
        used = sums["requests"]
    else:
        used = record["reserved"]
        batch.say(LINE_PREP_UNREAD.format(survey=name, path=unread,
                                          reserved=used))
    record["used"] += used
    batch.used += used
    if code == INTERRUPTED:
        raise Interrupted
    if not prep_finished(copy):
        return stop_survey(batch, entry, "prep stopped",
                           LINE_PREP_STOPPED.format(survey=name, code=code,
                                                    log=log))
    set_state(entry, "prep")
    return "next"


def run_propose(batch: Batch, entry: dict[str, Any], record: dict[str, Any],
                copy: Path, results: Path) -> str:
    name = entry["survey"]
    log = results / "run-log.txt"
    eval_file = results / "eval.json"
    before = file_time(eval_file)
    left = batch.requests - batch.used
    batch.say(STAGE_START.format(survey=name, stage="the run", log=log))
    # CHANGED (2026-10-29, token log): the run gets a token log, and its
    # lines must agree with the requests of eval.json.
    code, sums, _unread = start_paid(
        batch, entry, record, "propose",
        [str(RUN_SCRIPT), str(copy), "--results", str(results),
         "--requests-left", str(left)], None, log)
    end_stage(record, code)
    held = fresh_json(eval_file, before)
    used = run_used(held)
    record["used"] += used
    batch.used += used
    check_tokens(batch, entry, record, "propose", run_counted(held), sums,
                 code)
    if code == INTERRUPTED:
        raise Interrupted
    if code == LIMIT:
        entry["stop"] = "request limit"
        batch.save()
        batch.say(CHILD_LIMIT.format(stage="The run", survey=name, left=left))
        return "limit"
    if code == REFUSED:
        return stop_survey(batch, entry, "run refused",
                           LINE_REFUSED.format(survey=name,
                                               why=why(held, code, log)))
    if code != OK:
        return stop_survey(batch, entry, "run stopped",
                           LINE_RUN_STOPPED.format(survey=name,
                                                   why=why(held, code, log)))
    decisions = (held or {}).get("decisions")
    approved = decisions.get("approved") if isinstance(decisions, dict) \
        else None
    drafts = any(item.get("draft")
                 for item in run_index_entries(results) or [])
    if approved == 0 and not drafts:
        return stop_survey(batch, entry, "run failed",
                           LINE_RUN_FAILED.format(survey=name, log=log))
    set_state(entry, "propose")
    return "next"


def run_judge(batch: Batch, entry: dict[str, Any], record: dict[str, Any],
              copy: Path, results: Path) -> str:
    name = entry["survey"]
    log = results / "judge-log.txt"
    judge_file = results / "judge.json"
    before = file_time(judge_file)
    left = batch.requests - batch.used
    batch.say(STAGE_START.format(survey=name, stage="the judge", log=log))
    # CHANGED (2026-10-29, token log): the judge gets a token log, and its
    # lines must agree with requests_used of judge.json.
    code, sums, _unread = start_paid(
        batch, entry, record, "judge",
        [str(JUDGE_SCRIPT), str(copy), "--survey", entry["folder"],
         "--results", str(results), "--requests-left", str(left)], None, log)
    end_stage(record, code)
    held = fresh_json(judge_file, before)
    # requests_used counts the requests of this start only. The judge keeps
    # the sum over all starts in requests_total, and the batch adds each
    # start to its own count.
    counted = count((held or {}).get("requests_used"))
    used = record["reserved"] if counted is None else counted
    record["used"] += used
    batch.used += used
    check_tokens(batch, entry, record, "judge", counted, sums, code)
    if code == INTERRUPTED:
        raise Interrupted
    if code == LIMIT:
        entry["stop"] = "request limit"
        batch.save()
        batch.say(CHILD_LIMIT.format(stage="The judge", survey=name,
                                     left=left))
        return "limit"
    if code != OK:
        reason = "no key or no run" if code == REFUSED else "judge stopped"
        return stop_survey(batch, entry, reason,
                           LINE_JUDGE_STOPPED.format(
                               survey=name,
                               why=SEE_LOG.format(code=code, log=log)))
    set_state(entry, "judge")
    return "next"


RUNNERS = {"prep": run_prep, "propose": run_propose, "judge": run_judge}


def run_survey(batch: Batch, entry: dict[str, Any]) -> str:
    """The open stages of one survey. Returns "done", "stopped" (the batch
    goes on) or "limit" (the batch stops)."""
    name = entry["survey"]
    copy, results = batch.copy(name), batch.results(name)
    if done(entry, "copy") and not copy_ready(batch, entry):
        entry["state"] = "checked"
    for stage in WORK_STAGES:
        if done(entry, stage):
            continue
        need = need_for(batch, entry, stage)
        left = batch.requests - batch.used
        if need > left:
            steps = [STAGE_WORDS[later]
                     for later in WORK_STAGES[WORK_STAGES.index(stage):]
                     if not done(entry, later) and later != "copy"]
            batch.say(LIMIT_LINE.format(survey=name, need=need,
                                        steps=join_words(steps), left=left,
                                        requests=batch.requests))
            entry["stop"] = "request limit"
            batch.save()
            return "limit"
        entry["stop"] = None
        record = stage_record(entry, stage, reservation(batch, entry, stage))
        batch.save()
        if stage == "copy":
            survey, master, gld = batch.found[name]
            batch.say(COPY_START.format(survey=name, copy=copy))
            try:
                make_copy(survey, master, gld, copy)
            except OSError as error:
                end_stage(record, 1)
                return stop_survey(batch, entry, "copy failed",
                                   LINE_COPY_FAILED.format(survey=name,
                                                           error=error))
            end_stage(record, OK)
            set_state(entry, "copy")
            batch.save()
            continue
        try:
            outcome = RUNNERS[stage](batch, entry, record, copy, results)
        except OSError as error:
            end_stage(record, 1)
            return stop_survey(batch, entry, f"{stage} did not start",
                               LINE_NOT_STARTED.format(
                                   survey=name, stage=STAGE_WORDS[stage],
                                   error=error))
        finally:
            batch.save()
        if outcome != "next":
            return outcome
    used = sum(int(stage.get("used") or 0)
               for stage in entry["stages"].values())
    # CHANGED (2026-10-29, token log): the line also gives the tokens of the
    # survey, over all its starts.
    tokens = token_words(entry_tokens(entry))
    batch.say(LINE_JUDGED.format(survey=name, used=used,
                                 input=tokens["input"],
                                 output=tokens["output"]))
    return "done"


# ---------------------------------------------------------------------------
# the command
# ---------------------------------------------------------------------------


def settle_sign_in(flag: str | None, say: Callable[[str], None],
                   ask: Callable[[str], str]) -> int | None:
    """The sign-in to the gateway, once for the whole batch, as the other
    commands settle it. The answer goes into GLD_GATEWAY_SIGN_IN, so no
    child process asks again. With no team name no model call can happen,
    so nothing is asked. Returns 1 when the batch must stop, else None."""
    try:
        import gateway_sign_in  # noqa: PLC0415 - Codes/readiness
    except ImportError:
        return None
    if not gateway_sign_in.model_route():
        return None
    _, stop = gateway_sign_in.settle(flag, ask=ask, say=say)
    if stop:
        say(stop)
        return 1
    return None


def ask_yes(question: str, ask: Callable[[str], str]) -> bool:
    try:
        answer = ask(question)
    except (EOFError, OSError):
        return False
    import ui  # noqa: PLC0415 - Codes/readiness

    return ui.is_yes(answer)


def run_summary(batch: Batch) -> None:
    log = batch.folder / "summary-log.txt"
    code = batch.start([str(JUDGE_SCRIPT), "--summary", str(batch.folder)],
                       None, log)
    if code != OK:
        batch.say(SUMMARY_FAILED.format(code=code, log=log))


def end_lines(batch: Batch, *, summary: bool) -> None:
    """The last lines of a start. CHANGED (2026-10-29, token log): the
    tokens of this start follow the used line, and the tokens of all starts
    of the batch follow them when earlier starts also used tokens."""
    batch.say(USED_LINE.format(used=batch.used, requests=batch.requests))
    batch.say(TOKENS_LINE.format(**token_words(batch.tokens)))
    every = record_tokens(batch.record)
    if any(every[key] != batch.tokens[key] for key in TOKEN_KEYS):
        batch.say(ALL_STARTS_LINE.format(**token_words(every)))
    if summary:
        batch.say(SUMMARY_LINE.format(path=batch.folder / "summary.md"))
        batch.say(LESSONS_LINE.format(path=batch.folder / "lessons.md"))


def nothing_open(batch: Batch, names: set[str]) -> None:
    """The end of a start with no open survey. When every survey of the list
    is judged, the lines give the pages of the earlier starts. The summary
    is free, so it runs again when its page is missing."""
    entries = [entry for entry in batch.record["surveys"]
               if entry["survey"] in names]
    summary = batch.folder / "summary.md"
    if entries and all(entry["state"] == "judged" for entry in entries):
        batch.say(ALL_JUDGED)
        if not summary.is_file():
            run_summary(batch)
    else:
        batch.say(NOTHING_OPEN)
    end_lines(batch, summary=summary.is_file())


def parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="harmonization evaluate",
        description="Propose a do-file for each listed survey, compare it "
                    "with the team's do-file and judge each difference.")
    parser.add_argument("--list", dest="list_file", type=Path, required=True,
                        help="a text file with one survey folder on each line")
    parser.add_argument("--requests", type=int, required=True,
                        help="the most model requests that this start may use")
    parser.add_argument(
        "--sign-in", dest="sign_in", choices=("app", "desktop"), default=None,
        help="answer the sign-in question with no prompt: app (client "
             "credentials; World Bank network only, not on the VPN) or "
             "desktop (the bank's desktop sign-in)")
    parser.add_argument(
        "--retry", action="store_true",
        help="start again a prep, a run or a judge that stopped in an "
             "earlier start (with no --retry, such a survey is skipped)")
    args = parser.parse_args(argv)
    if args.requests < 1:
        parser.error("--requests must be 1 or more")
    return args


def main(argv: list[str] | None = None, *,
         start: Callable[[list[str], str | None, Path], int] | None = None,
         ask: Callable[[str], str] | None = None,
         say: Callable[[str], None] | None = None) -> int:
    """The batch command. ``start``, ``ask`` and ``say`` default to
    start_stage, input and print. A test passes fakes."""
    args = parse(argv)
    say = say or print
    ask = ask or input
    list_file = args.list_file.expanduser().resolve()
    if not list_file.is_file():
        say(LIST_MISSING.format(path=list_file))
        return 1
    try:
        folders = read_list(list_file, say)
    except OSError as error:
        say(LIST_UNREADABLE.format(path=list_file,
                                   error=error.strerror or type(error).__name__))
        return 1
    if not folders:
        say(NO_SURVEYS)
        return 1
    folder = list_file.parent / f"{list_file.stem}-eval"
    folder.mkdir(parents=True, exist_ok=True)
    record = load_record(folder, list_file)
    record["requests"] = args.requests
    batch = Batch(folder=folder, requests=args.requests,
                  start=start or start_stage, say=say, record=record,
                  retry=args.retry)
    try:
        say(CHECK_START)
        names: set[str] = set()
        open_entries = []
        for survey_folder in folders:
            entry = check_survey(batch, survey_folder, names)
            batch.save()
            if entry is not None:
                open_entries.append(entry)
        if not open_entries:
            nothing_open(batch, names)
            return 0
        question = YES_PROMPT.format(
            requests=args.requests, count=len(open_entries),
            surveys="survey" if len(open_entries) == 1 else "surveys")
        if not ask_yes(question, ask):
            say(DRY_RUN)
            return 0
        stopped = settle_sign_in(args.sign_in, say, ask)
        if stopped is not None:
            return stopped
        outcome = "done"
        for entry in open_entries:
            outcome = run_survey(batch, entry)
            if outcome == "limit":
                break
    except (Interrupted, KeyboardInterrupt):
        batch.save()
        say(INTERRUPTED_LINE)
        end_lines(batch, summary=False)
        return INTERRUPTED
    batch.save()
    run_summary(batch)
    end_lines(batch, summary=True)
    return LIMIT if outcome == "limit" else OK


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(INTERRUPTED)
