"""The agents and the fixed topic keys of the document map.

Added (2026-10-06, document map). The mapping prompt lists these keys, and
the claim check refuses a key that the agent does not have. The skeptic's
minimum (document-map-CHALLENGE.md point 4) keeps one ``not_printed`` list
of topic keys for each agent, and four facts with a page and a quote:
skip_rules, min_age, reference_period and universe. The topic
``module_min_age`` of the design is the fact ``min_age``, so it is not a
topic.

The agent codes equal schema_catalog.AGENTS, but for the agent of the second
job (SEC, 2026-11-12). A test keeps the two equal. SEC has no section of its
own: a tenth section changes the map prompt, and a new prompt makes each
stored map stale. Its find reads the sections of the primary counterparts of
its variables (JOB, IND, OCC and WAGE).
This module imports nothing outside the standard library.
"""
from __future__ import annotations

AGENTS: tuple[str, ...] = ("SUR", "DEM", "GEO", "EDU", "LS", "JOB", "IND",
                           "OCC", "WAGE")

# The four facts of a section. Each one has a page and a quote, or it is
# null, or its key is in not_printed.
FACTS: tuple[str, ...] = ("skip_rules", "min_age", "reference_period",
                          "universe")

# What each fact is, in the words of the prompt.
FACT_WORDS: dict[str, str] = {
    "skip_rules": "a printed skip or routing instruction of the section",
    "min_age": "the printed minimum age of the people that the section asks",
    "reference_period": "the printed recall period of the section, such as "
                        "\"last 7 days\"",
    "universe": "the printed \"asked of\" statement of the section",
}

TOPICS: dict[str, tuple[str, ...]] = {
    "SUR": ("survey_name", "survey_round", "interview_date", "weight_note",
            "sample_design"),
    "DEM": ("roster", "relationship_codes", "sex", "age_or_birth_date",
            "marital_status"),
    "GEO": ("region_codes", "urban_rural"),
    "EDU": ("school_attendance", "attainment", "literacy"),
    "LS": ("work_last_week", "job_absence", "family_help",
           "own_use_production", "job_search", "availability",
           "provided_status"),
    "JOB": ("employment_status", "sector", "contract", "firm_size", "hours",
            "unemployment_duration", "reason_not_in_labor_force",
            "wants_more_hours"),
    "IND": ("industry_question", "industry_code_box",
            "industry_classification"),
    "OCC": ("occupation_question", "occupation_code_box",
            "occupation_classification"),
    "WAGE": ("earnings_question", "pay_period", "earnings_bands",
             "in_kind_pay"),
}


def keys_of(agent: str) -> tuple[str, ...]:
    """The keys that ``not_printed`` of ``agent`` may hold: its topics and
    the four facts."""
    return (*TOPICS.get(str(agent), ()), *FACTS)


def prompt_lines() -> str:
    """The topic list of the mapping prompt, one line for each agent."""
    lines = [f"- {agent}: {', '.join(TOPICS[agent])}" for agent in AGENTS]
    lines.append("- the four facts of every section: " + ", ".join(
        f"{name} ({FACT_WORDS[name]})" for name in FACTS))
    return "\n".join(lines)


__all__ = ["AGENTS", "FACTS", "FACT_WORDS", "TOPICS", "keys_of",
           "prompt_lines"]
