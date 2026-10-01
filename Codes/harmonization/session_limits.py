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

from typing import Iterable

# One questionnaire read (the lstatus reader) or one section find.
MAX_READ_REQUESTS = 3
# One fill batch of a section.
MAX_FILL_REQUESTS = 4
# One variable session (the lstatus session), per attempt.
MAX_MODEL_REQUESTS_PER_ATTEMPT = 8
# CHANGED (2026-10-01, B4a item 2): the server retries of one model session.
# The approved default: "retry a server error once at once, inside the
# request ceiling". A server error is HTTP 500, 502, 503 or 504. The retried
# request counts against the ceiling of the session above.
SERVER_RETRIES = 1
# CHANGED (2026-10-01, B4a item 11): the soft read budget of one model
# session, in characters of whole-file text. Owner's item (SPEC.md): "A soft
# read budget per session for whole-file reads only, never for searches.
# Start at about 60,000 characters per session (an estimate to tune from the
# request logs)." A whole read starts only while the count is below the
# budget, so the read that crosses it returns in full.
FILE_READ_BUDGET_CHARS = 60_000


def max_requests(agents: Iterable | None = None) -> int:
    """The most requests that one first run of the agents can make.

    An agent with no route makes one find and one fill. The agent with a
    route (labor status) makes one questionnaire read, one fill, and the
    lstatus session with its one automatic revision. Each [s] on a card adds
    one fill, and [s] on a card whose labor-status find failed also adds one
    questionnaire read."""
    if agents is None:
        import schema_catalog  # noqa: PLC0415

        agents = schema_catalog.AGENTS
    total = 0
    for agent in agents:
        total += MAX_READ_REQUESTS + MAX_FILL_REQUESTS
        if agent.route is not None:
            total += 2 * MAX_MODEL_REQUESTS_PER_ATTEMPT
    return total
