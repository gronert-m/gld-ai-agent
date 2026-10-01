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
