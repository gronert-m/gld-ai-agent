"""The request ceilings of the model sessions, in one small module.

Added (2026-09-30, B1 run loop). The plan page of the whole run gives the
maximum request count of the run. Spec R8: "Compute the maximum from the
session ceilings. Do not write the number in the code." The page must not
import the session modules, because they import readiness_chat and wb_auth,
and a plan-only page loads no model module. So the ceilings live here, and
section_session and questionnaire_extract take their values from here.

This module imports no model module and makes no request.
"""
from __future__ import annotations

from typing import Iterable, Mapping

# CHANGED (2026-10-01, B4b item 26): one limit of 10 requests for every
# model session. Owner, 2026-10-01: "I think request calls limits are
# problematic, we should limit it all to 10." On THA the industry fill used
# its 4 requests to look things up and submitted one proposal in the last
# one, so industrycat_isic got none. The names below stay, so each session
# and each test keeps its name, and every name is this constant (decision
# B4b-D21). The stop after 3 requests with no progress stays
# (section_session.MAX_CONSECUTIVE_NO_PROGRESS).
MAX_SESSION_REQUESTS = 10
# Automatic do-file finalization has one shared repair session per full test run.
MAX_EXPORT_REQUESTS = MAX_SESSION_REQUESTS
MAX_EXPORT_REPAIRS = 3
# Added (2026-11-12, preamble): the one session that fills the preamble of
# the do-file from the documents of the survey (preamble.DocumentSession).
# It comes before the draft do-file. It has the limit of every session, and
# max_requests does not count it, as it does not count the repair session.
MAX_PREAMBLE_REQUESTS = MAX_SESSION_REQUESTS
MAX_EXPORT_NO_PROGRESS = 3
# One questionnaire read (the lstatus reader) or one section find.
# CHANGED (2026-10-20, find limit): a find of a section and the LS
# questionnaire read get 20 requests, and the tier 1 find gets 200
# (TIER1_FIND_REQUESTS). The value was MAX_SESSION_REQUESTS (10). Owner,
# 2026-10-20: "Set find limit to 200, then tier 1 find should be way more
# like 200", then "20* and tier 1 200". find_requests() gives the find
# limit of an agent. The stop after 3 requests with no progress and the
# soft read budget stay.
MAX_READ_REQUESTS = 20
TIER1_FIND_REQUESTS = 200
# One fill batch of a section.
MAX_FILL_REQUESTS = MAX_SESSION_REQUESTS
# One variable session (the lstatus session), per attempt.
MAX_MODEL_REQUESTS_PER_ATTEMPT = MAX_SESSION_REQUESTS
# CHANGED (2026-10-01, B4b item 13): one message of a card conversation ([s]
# on a model card). Owner, 2026-10-01: "lets just do A... then that
# convesatoin agent can also revise the proposal". Each message of the person
# allows this many requests (decision B4b-D22), and it is the same constant as
# every other session (item 26).
MAX_TALK_REQUESTS = MAX_SESSION_REQUESTS
# Added (2026-11-02, the general agent): one message of the general agent in
# the chat at the end of the whole run. Owner, 2026-11-02: "lets add the
# general harmonizaton agent, with lots of capabilities". With 20, one
# message can finish one template section. The session has no cap, because
# each message is typed. A card change starts the card agent of that card,
# which keeps MAX_TALK_REQUESTS for each message.
GENERAL_REQUESTS = 20
# CHANGED (2026-10-08, JOB fill of 20): the fill of the JOB agent gets 20
# requests, because JOB has 11 model variables in one fill batch. Owner,
# 2026-10-08: "how many variables do we have for JOB? I think we should also
# incrase the request there", and the answer "20 for JOB only". Every other
# session keeps MAX_SESSION_REQUESTS: the fills of the other agents, every
# find and questionnaire read, and [s] also on a JOB card. fill_requests()
# gives the fill limit of an agent. CHANGED (2026-10-20, find limit): the
# finds and the questionnaire read have their own limits now
# (find_requests).
JOB_FILL_REQUESTS = 20
# Tier 1 shares one fill across the priority variables and their supports.
# CHANGED (2026-10-21, tier 1 in one run): tier 1 has two fills, one after
# the other (schema_catalog.TIER1_FILLS), and each fill has this limit.
TIER1_FILL_REQUESTS = 20
# CHANGED (2026-10-28, second look): after each fill, the user lens reads
# the draft results in at most LENS_REQUESTS requests: one answer and one
# repair of a bad answer. Then one second look works again on the flagged
# variables of that fill, with the fill limit of its agent
# (look_requests). Owner, 2026-10-28: "Yes, good Lets try to do everything"
# and "Ok so all defaults".
LENS_REQUESTS = 2
# CHANGED (2026-10-01, B4a item 2): the server retries of one model session.
# The approved default: "retry a server error once at once, inside the
# request ceiling". A server error is HTTP 500, 502, 503 or 504. The retried
# request counts against the ceiling of the session above.
# CHANGED (2026-10-03, hotfix): the retries of each request, in place of one
# retry for the whole session. Owner's correction, 2026-10-03: "Also give
# each request its own server retry (one retry per request, inside the
# request ceiling) in place of one retry per session."
SERVER_RETRIES = 1
# CHANGED (2026-10-01, B4a item 11): the soft read budget of one model
# session, in characters of whole-file text. Owner's item (SPEC.md): "A soft
# read budget per session for whole-file reads only, never for searches.
# Start at about 60,000 characters per session (an estimate to tune from the
# request logs)." A whole read starts only while the count is below the
# budget, so the read that crosses it returns in full.
FILE_READ_BUDGET_CHARS = 60_000
# CHANGED (2026-10-02, document access): the attach rule. A survey whose
# Doc/Questionnaires PDFs total ATTACH_MAX_PAGES pages or fewer gets them
# attached in full to each find; a larger set is listed, and the agents read
# the pages that they need. The environment variable ATTACH_ENV replaces the
# value. Owner, 2026-10-01: "it shouldnt be part of the payload, it should
# just have access to it, and make a decision efficiently how it will send
# or pick up the information it needs".
ATTACH_MAX_PAGES = 25
ATTACH_ENV = "GLD_ATTACH_MAX_PAGES"
ATTACH_ERROR = "GLD_ATTACH_MAX_PAGES must be a whole number of 0 or more."
# CHANGED (2026-10-27, check audit): a bad value gives this flag line, and
# the run uses ATTACH_MAX_PAGES. Before, it stopped the run with
# ATTACH_ERROR and "The run stopped before any paid step." Owner,
# 2026-10-26: "Stop being so anal", and his rule "checks flag, never block".
ATTACH_FLAG = (ATTACH_ERROR + " The run uses the default of {pages} pages.")
# The page map of a listed questionnaire PDF covers PDFs of this many pages
# or fewer.
PAGE_MAP_MAX_PAGES = 300
# In the page form "once", a page sent as an image counts this many
# characters toward FILE_READ_BUDGET_CHARS (the mean text of a GEO page:
# 46,920 characters on 23 pages).
PAGE_IMAGE_CHARS = 2_000


def _attach_setting() -> int | None:
    """The attach threshold of ATTACH_ENV, ATTACH_MAX_PAGES when it is not
    set, or None for a value that is not a whole number of 0 or more."""
    import os  # noqa: PLC0415

    raw = os.environ.get(ATTACH_ENV)
    if raw is None or raw.strip() == "":
        return ATTACH_MAX_PAGES
    text = raw.strip()
    if not text.isdigit() or not text.isascii():
        return None
    return int(text)


def attach_max_pages() -> int:
    """The attach threshold: ATTACH_ENV when it is set, else
    ATTACH_MAX_PAGES.

    CHANGED (2026-10-27, check audit): a value that is not a whole number of
    0 or more gives ATTACH_MAX_PAGES, and attach_flag gives the flag line.
    It raised ValueError with ATTACH_ERROR, and the run stopped. Owner,
    2026-10-26: "Stop being so anal"."""
    found = _attach_setting()
    return ATTACH_MAX_PAGES if found is None else found


def attach_flag() -> str | None:
    """The flag line of a bad ATTACH_ENV (ATTACH_FLAG), or None when the
    value is good or not set (Added 2026-10-27, check audit)."""
    if _attach_setting() is not None:
        return None
    return ATTACH_FLAG.format(pages=ATTACH_MAX_PAGES)


def fill_requests(code: object) -> int:
    """The fill ceiling; a card conversation keeps MAX_TALK_REQUESTS."""
    return {"JOB": JOB_FILL_REQUESTS, "TIER1": TIER1_FILL_REQUESTS}.get(
        str(code), MAX_FILL_REQUESTS)


def look_requests(code: object) -> int:
    """The limit of one second look: the fill limit of its agent, 20 for
    JOB and tier 1 and 10 for the others (Added 2026-10-28, second look)."""
    return fill_requests(code)


def after_fill_requests(code: object) -> int:
    """The most requests that come after one fill of an agent: the user
    lens (LENS_REQUESTS) and one second look (look_requests). Added
    (2026-10-28, second look). The second look takes all the flagged
    variables of the fill, so the count of flags does not change it."""
    return LENS_REQUESTS + look_requests(code)


def find_requests(code: object) -> int:
    """The find ceiling of an agent: TIER1_FIND_REQUESTS (200) for the tier
    1 find, else MAX_READ_REQUESTS (20). The questionnaire read of LS is the
    find of LS, so it gets MAX_READ_REQUESTS. Added (2026-10-20, find
    limit). Owner, 2026-10-20: "20* and tier 1 200"."""
    return TIER1_FIND_REQUESTS if str(code) == "TIER1" else MAX_READ_REQUESTS


def _fill_groups(agent: object) -> tuple:
    """The fill groups of an agent: schema_catalog.TIER1_FILLS for tier 1,
    else one group with the variables of the agent (Added 2026-10-21, tier
    1 in one run). Each group is one fill session of a first run."""
    if str(getattr(agent, "code", None)) == "TIER1":
        import schema_catalog  # noqa: PLC0415

        return schema_catalog.TIER1_FILLS
    return (tuple(getattr(agent, "variables", ()) or ()),)


def max_requests(agents: Iterable | None = None) -> int:
    """The most requests that one first run of the agents can make.

    Each agent makes one find and one fill. The find of the labor-status
    agent is its questionnaire read, or a model find with no document, with
    the same ceiling. CHANGED (2026-10-05, option B): the agent with a route
    (labor status) also made the lstatus session with its one automatic
    revision (2 x MAX_MODEL_REQUESTS_PER_ATTEMPT). That session is gone,
    because the LS fill fills lstatus. The maximum does not
    count [s]. Each message of a card conversation adds up to
    MAX_TALK_REQUESTS requests.

    CHANGED (2026-10-03, retry question): the text said that [s] on a card
    whose find failed also adds one find. Since the hotfix, [s] runs no
    find. A failed find runs again only after a yes at the start of a
    rerun, and requests_left counts the find of an agent with no saved
    find.

    CHANGED (2026-10-01, B4b item 13): [s] on a model card opens a card
    conversation in place of one small fill.

    CHANGED (2026-10-07, cost): the agent of the extract find (LS) counts
    one more find. A read whose extract holds no question is followed by a
    model find from the column index (section_run.the_find), so LS can make
    a read, a find and a fill. The maximum of the run was 10 too low.

    CHANGED (2026-10-08, JOB fill of 20): the fill of each agent counts
    fill_requests(code), so the JOB fill counts 20 and the maximum of the
    first run grows by 10.

    CHANGED (2026-10-20, find limit): each find counts find_requests(code),
    20 for the find of a section and the LS read, and 200 for the tier 1
    find. Each find counted MAX_SESSION_REQUESTS (10).

    CHANGED (2026-10-21, tier 1 in one run): an agent counts one fill for
    each of its fill groups (_fill_groups). Tier 1 has two fills, so it
    counts 200 + 20 + 20 = 240. It counted one fill (220). Every other
    agent has one fill group, so its count does not change.

    CHANGED (2026-10-28, second look): each fill group also counts the
    requests after its fill (after_fill_requests): the user lens of 2
    requests and one second look with the fill limit of the agent. The
    whole run counts 300 + 9 x 2 + (8 x 10 + 20) = 418, tier 1 counts
    240 + 2 x (2 + 20) = 284, and --section EDU counts 30 + 2 + 10 = 42.
    Owner, 2026-10-28: "Yes, good Lets try to do everything".

    CHANGED (2026-11-12, section 10): the whole run counts 460. The agent
    Secondary activity adds 20 + 10 + 2 + 10 = 42 to the 418 of before. Its
    fill keeps the limit of 10: the owner gave 20 to JOB only."""
    if agents is None:
        import schema_catalog  # noqa: PLC0415

        agents = schema_catalog.AGENTS
    total = 0
    for agent in agents:
        code = getattr(agent, "code", None)
        total += find_requests(code) \
            + (fill_requests(code) + after_fill_requests(code)) \
            * len(_fill_groups(agent))
        if getattr(agent, "extract_find", False):
            total += find_requests(code)
    return total


def requests_left(agents: Iterable, decided: Mapping[str, Iterable[str]],
                  saved_finds: Iterable[str]) -> int:
    """The most requests that a resumed run can still make.

    Added (2026-10-01, B4b simulation fix F3). Before, a resumed run showed
    no maximum on its plan page. ``decided`` maps the code of an agent to the
    variables that the run reuses, and ``saved_finds`` holds the codes of
    the agents with a saved find. An agent whose variables are all decided
    makes no request. Any other agent makes its find (none when its find is
    saved) and one fill. Like max_requests, the count does not include [s].

    CHANGED (2026-10-05, option B): the agent with a route (LS) also counted
    the questionnaire read and the lstatus session with its one automatic
    revision while lstatus was open. lstatus is a variable of the LS fill
    now, so LS counts as every agent counts; its find is the read.

    CHANGED (2026-10-07, cost): LS with no saved find counts its read and
    one model find, as in max_requests.

    CHANGED (2026-10-08, JOB fill of 20): the fill counts
    fill_requests(code), 20 for JOB, as in max_requests.

    CHANGED (2026-10-20, find limit): each find counts
    find_requests(code), as in max_requests.

    CHANGED (2026-10-21, tier 1 in one run): an agent counts one fill for
    each fill group with a variable that is not decided (_fill_groups). A
    tier 1 rerun with only variables of fill 2 open counts one fill. Every
    other agent has one fill group, so its count does not change.

    CHANGED (2026-10-28, second look): each such fill also counts the user
    lens and one second look (after_fill_requests), as in max_requests. A
    resumed run starts a second look only after a fill of that run, so an
    agent with no fill counts none."""
    finds = set(saved_finds)
    total = 0
    for agent in agents:
        done = set(decided.get(agent.code, ()))
        if all(name in done for name in agent.variables):
            continue
        if agent.code not in finds:
            total += find_requests(agent.code)
            if getattr(agent, "extract_find", False):
                total += find_requests(agent.code)
        total += (fill_requests(agent.code) + after_fill_requests(agent.code)) * sum(
            1 for group in _fill_groups(agent)
            if any(name not in done and name in agent.variables
                   for name in group))
    return total


# Added (2026-11-14, parallel sections): the most sections that fill at the
# same time. The setting GLD_PARALLEL_SECTIONS gives the number, from 0 to
# PARALLEL_MAX. The default 0, and also 1, give the run of one section after
# the other. Each session keeps its own request limit. More sessions at the
# same time make an HTTP 429 of the gateway more likely, so the default is 0.
PARALLEL_SECTIONS = 0
PARALLEL_MAX = 4
PARALLEL_ENV = "GLD_PARALLEL_SECTIONS"


def parallel_sections() -> int:
    """The most sections that fill at the same time (Added 2026-11-14,
    parallel sections).

    gld_settings.get reads PARALLEL_ENV: the environment wins, then the
    config file of the person. A value that is not a whole number, or a
    value below 0, gives PARALLEL_SECTIONS. A value above PARALLEL_MAX gives
    PARALLEL_MAX. gld_settings imports no model module, so this module still
    loads no model module. Codes/readiness goes at the end of sys.path, so
    the import order of the other modules does not change."""
    import sys  # noqa: PLC0415
    from pathlib import Path  # noqa: PLC0415

    folder = str(Path(__file__).resolve().parent.parent / "readiness")
    if folder not in sys.path:
        sys.path.append(folder)
    import gld_settings  # noqa: PLC0415

    text = gld_settings.get(PARALLEL_ENV, "").strip()
    if not text.isascii() or not text.isdigit():
        return PARALLEL_SECTIONS
    return min(int(text), PARALLEL_MAX)
