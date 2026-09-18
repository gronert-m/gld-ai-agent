"""The three hard vetoes on a key column, and the names of the join concepts.

A key does one of two jobs, and the rule is different for each job.

  * A PRIMARY KEY identifies the rows inside one dataset. In a survey
    file it is built from sampling and identification variables: the
    sampling unit, the stratum, the area type when the design uses it,
    the geography, the household serial, the schedule or interview
    number, the visit or the round, the period slice, and the roster line
    number inside the household.
  * A JOIN KEY connects two datasets and may repeat on one side. A person
    file joins a geography lookup on its geography code, and an industry
    lookup on its industry code.

THE MODEL CHOOSES THE CANDIDATES. The key agent's model reads every
variable of a dataset: the name, the label, the storage type, the counts
and the value labels, which are all metadata. It submits the dataset's
IDENTIFICATION UNIVERSE, which is the list of variables that identify or
locate a record in the sample design, and the codes that join the dataset
to a lookup table of its kind. A key uses the columns of that universe and
no other column. No word list in this file chooses or filters a candidate.
A word list cannot read a local province code under a local name, or
``area`` with the categories "Municipal" and "Non-municipal" as a design
variable. A model that reads the names, the labels and the categories can.

THREE HARD VETOES stay in code as a last safety check on what the model
proposed. A veto never adds a candidate and never picks one. It only stops
one, and a person can overrule it (``decide(..., overridden=True)``):

  a. A characteristic of the person is never part of the PRIMARY key of a
     survey file (a person, household, job or activity file): sex, age,
     the date of birth, education, employment, wages, industry,
     occupation, marital status, migration, and the other traits of the
     person such as the relationship to the head. An industry, occupation
     or education code keeps its contextual rule: it may key a lookup
     table of its own kind, and it may join a survey file to such a
     lookup. The area type (municipal or non-municipal, urban or rural)
     is not a characteristic of the person. It is a design variable.
  b. A column whose values are not codes is never a key: a number column
     with a fractional value, or one whose values read as a continuous
     quantity.
  c. A label that speaks of money, an amount or a rate refuses the column
     as a key. A column name that says the same refuses it too.

The vetoes read the NAME, the LABEL and, when the caller has read the
data, the counts of the VALUES. A prompt is advice, and a model that
ignores advice can build a key out of age and sex that looks unique on a
small file. So the vetoes live in code. The key session and the prep chat
call ``decide`` on every column before they measure anything, and
``key_tools.explain_duplicates`` calls it again on every key column, also
when the caller hands in its own list of columns.

The word lists stay in this file for two jobs only: the vetoes read them,
and the join concepts are named with them. A GLD geography column carries
its level (``subnatid2`` is the concept ``geography_level_2``), so a code
of level 2 is never proposed as a link to a code of level 1.
"""
from __future__ import annotations

import functools
import re
from pathlib import Path
from typing import Any, NamedTuple

HERE = Path(__file__).resolve().parent
CURRENCY_PATH = HERE / "currency_names.yaml"

# ---------------------------------------------------------------------------
# the purpose of a key and the role of a dataset
# ---------------------------------------------------------------------------

PRIMARY_KEY = "primary_key"
JOIN_KEY = "join_key"
PURPOSES = (PRIMARY_KEY, JOIN_KEY)

# A survey file: one row per person, household, job or activity.
OBSERVATIONAL = "observational"
# The structural tables. The classification step names them.
LOOKUP = "lookup"
CROSSWALK = "crosswalk"
GEOGRAPHY_LOOKUP = "geography_lookup"
INDUSTRY_LOOKUP = "industry_lookup"
OCCUPATION_LOOKUP = "occupation_lookup"
EDUCATION_LOOKUP = "education_lookup"
AGGREGATE = "aggregate"

DATASET_ROLES = (OBSERVATIONAL, LOOKUP, CROSSWALK, GEOGRAPHY_LOOKUP,
                 INDUSTRY_LOOKUP, OCCUPATION_LOOKUP, EDUCATION_LOOKUP,
                 AGGREGATE)
LOOKUP_ROLES = frozenset(DATASET_ROLES) - {OBSERVATIONAL}

# The domain a lookup role names. A generic lookup, a crosswalk and an
# aggregate table name no domain: the concept of their key columns says it.
ROLE_DOMAIN = {GEOGRAPHY_LOOKUP: "geography", INDUSTRY_LOOKUP: "industry",
               OCCUPATION_LOOKUP: "occupation",
               EDUCATION_LOOKUP: "education"}

# What one row of a dataset of each structural role is. A survey file
# takes its grain from its key: household, person, job or activity.
ROLE_GRAIN = {LOOKUP: "lookup", CROSSWALK: "crosswalk",
              GEOGRAPHY_LOOKUP: "geography", INDUSTRY_LOOKUP: "industry",
              OCCUPATION_LOOKUP: "occupation",
              EDUCATION_LOOKUP: "education", AGGREGATE: "aggregate"}

# ---------------------------------------------------------------------------
# the roles a universe column may hold
# ---------------------------------------------------------------------------

SAMPLING_UNIT = "sampling unit"
STRATUM = "stratum"
AREA_TYPE = "area type"
GEOGRAPHY = "geography"
HOUSEHOLD = "household"
INTERVIEW = "interview"
VISIT = "visit"
PERIOD = "period"
PERSON_LINE = "person line"

ROLES = (SAMPLING_UNIT, STRATUM, AREA_TYPE, GEOGRAPHY, HOUSEHOLD, INTERVIEW,
         VISIT, PERIOD, PERSON_LINE)

# The domain codes. They never identify a person. They key a lookup of
# their own kind and they join a survey file to it.
INDUSTRY_CODE = "industry code"
OCCUPATION_CODE = "occupation code"
EDUCATION_CODE = "education code"
DOMAIN_ROLES = (INDUSTRY_CODE, OCCUPATION_CODE, EDUCATION_CODE)
DOMAIN_OF_ROLE = {INDUSTRY_CODE: "industry", OCCUPATION_CODE: "occupation",
                  EDUCATION_CODE: "education"}

# Every role the model may give a column of the identification universe.
UNIVERSE_ROLES = ROLES + DOMAIN_ROLES

# What each role is, in one sentence, for the person and for the agent.
ROLE_SENTENCE = {
    SAMPLING_UNIT: "the sampling unit: psu, fsu, cluster, enumeration area, "
                   "segment",
    STRATUM: "the stratum or the sub-stratum",
    AREA_TYPE: "the area type: municipal or non-municipal, urban or rural, "
               "when the sample design uses it",
    GEOGRAPHY: "the geography: region, province, district, municipality, "
               "ward, village, or a GLD subnatid column",
    HOUSEHOLD: "the household serial or the household identifier",
    INTERVIEW: "the schedule, the questionnaire, the record or the "
               "interview number",
    VISIT: "the visit or the round",
    PERIOD: "the period slice: month, quarter, wave, week, year",
    PERSON_LINE: "the roster line number inside the household, which is the "
                 "person serial",
    INDUSTRY_CODE: "an industry code",
    OCCUPATION_CODE: "an occupation code",
    EDUCATION_CODE: "an education code",
}

# The same roles with their examples alone, for the list the agent reads.
# Two texts because one reads inside a sentence and the other reads as a
# line of a list, and a text that has to do both does neither well. The
# examples say what a ROLE means. They are never an opinion about a
# column of the survey.
ROLE_EXAMPLES = {
    SAMPLING_UNIT: "psu, fsu, cluster, enumeration area, segment",
    STRATUM: "stratum, sub-stratum",
    AREA_TYPE: "municipal or non-municipal, urban or rural, when the sample "
               "design uses it",
    GEOGRAPHY: "region, province, district, municipality, ward, village, "
               "subnatid1, subnatid2",
    HOUSEHOLD: "the household serial, the household identifier",
    INTERVIEW: "the schedule, the questionnaire, the record, the interview "
               "number",
    VISIT: "the visit, the round",
    PERIOD: "month, quarter, wave, week, year",
    PERSON_LINE: "the roster line number inside the household, the person "
                 "serial",
    INDUSTRY_CODE: "an industry code that keys an industry lookup or joins "
                   "one",
    OCCUPATION_CODE: "an occupation code that keys an occupation lookup or "
                     "joins one",
    EDUCATION_CODE: "an education code that keys an education lookup or "
                    "joins one",
}

# The role that makes a key a PERSON key. Everything else keys a household
# or an interview.
PERSON_ROLES = frozenset({PERSON_LINE})

# The three kinds of hard veto.
PERSON_VETO = "characteristic of the person"
VALUES_VETO = "values are not codes"
MONEY_VETO = "money, an amount or a rate"
VETO_KINDS = (PERSON_VETO, VALUES_VETO, MONEY_VETO)

# What the person's overrule says, wherever it is used.
PERSON_DECISION = "person's decision"


class Decision(NamedTuple):
    """What the vetoes say about one column.

    ``role`` is the role the model gave the column in its universe, or "".
    ``concept`` names what the column holds, so two differently named
    columns of one concept can be proposed as a link: ``household``,
    ``geography_level_2``, ``industry``. ``evidence`` is the documented
    mapping that named the concept, or "". ``veto`` is the kind of hard
    veto that stops the column, or "". ``person_decision`` is True when a
    person overruled that veto.
    """

    column: str
    allowed: bool
    role: str
    reason: str
    concept: str = ""
    evidence: str = ""
    veto: str = ""
    person_decision: bool = False


# ---------------------------------------------------------------------------
# how a label is read
# ---------------------------------------------------------------------------


def _labels(*phrases: str) -> re.Pattern[str]:
    """A pattern searched inside a label, on whole words."""
    return re.compile("|".join(phrases))


# The GLD geography columns: subnatid1, subnatid2 and so on, the previous
# coding of each level (subnatid2_prev) and the level the survey itself
# samples on (subnatidsurvey). The level number becomes the concept, so a
# code of level 2 is never matched with a code of level 1. These names
# name a concept. They never choose a candidate.
_GLD_LEVEL = re.compile(r"^subnatid(\d+)$")
_GLD_PREVIOUS = re.compile(r"^subnatid(\d+)_prev$")
_GLD_SURVEY = re.compile(r"^subnatidsurvey$")


class _Topic(NamedTuple):
    topic: str
    reason: str
    names: re.Pattern[str]
    labels: re.Pattern[str]


# A pattern that never matches, for a topic that is read from one side
# only.
_NEVER = re.compile(r"(?!)")

# The label words that say a column holds an amount of money. Short,
# broad concept words, in English. The currency names come from
# currency_names.yaml, so no country's money is named in this file.
_AMOUNT_WORDS = (r"\b(?:amounts?|incomes?|wages?|salar(?:y|ies)|earn\w*|"
                 r"paid|pay|payments?|received|receipts?|prices?|costs?|"
                 r"rents?|rental|values?|money|cash|currency|currencies|"
                 r"lcu|expenditures?|expenses?|spent|spending|fees?|"
                 r"bonus(?:es)?|allowances?|pensions?|remittances?|"
                 r"profits?|revenues?|tax(?:es)?|turnover)\b")

# The label words that say a column is a rate: an amount per unit of time.
_RATE_WORDS = (r"\bper (?:hour|day|week|fortnight|month|quarter|year|"
               r"annum)\b|\brates?\b")

# Veto (c): money, an amount or a rate. It refuses the column for any
# purpose and in any dataset.
MONEY_TOPICS = (
    _Topic("wages or income",
           "it is a wage, a payment or an income",
           re.compile(r"^(?:wage\w*|salary|salaries|earn\w*|income|pay|"
                      r"payment|revenu\w*|ingreso\w*|remun\w*|profit|"
                      r"turnover|expenditure|consumption)\d*$"),
           _labels(r"\bwages?\b", r"\bsalar(?:y|ies)\b", r"\bearnings?\b",
                   r"\bincome\b", r"\bpayments?\b", r"\bexpenditure\b",
                   r"\bconsumption\b")),
    _Topic("an amount of money",
           "it is an amount of money, not an identifier",
           re.compile(r"^(?:amount|amt|price|cost|rent|rental|fee|value|"
                      r"money|cash)\d*$"),
           _labels(_AMOUNT_WORDS)),
    _Topic("a rate", "it is a rate, an amount per unit of time",
           _NEVER, _labels(_RATE_WORDS)),
)

# Veto (a): a characteristic of the person. It refuses the column from
# the primary key of a survey file. Each one names what the column IS, so
# the refusal a person reads says why and not only no.
PERSON_TOPICS = (
    _Topic("sex", "it is the sex of the person",
           re.compile(r"^(?:sex|gender|sexo|genero|male|female|ismale|"
                      r"isfemale)\d*$"),
           _labels(r"\bsex\b", r"\bgender\b", r"\bmale or female\b")),
    _Topic("age", "it is the age of the person",
           re.compile(r"^(?:age|edad|agey|age_?years|age_?grp|age_?group|"
                      r"agegrp|agegroup|age_?cat)\d*$"),
           _labels(r"\bage\b", r"\bage in years\b", r"\bage group\b")),
    _Topic("date of birth", "it is the date of birth of the person",
           re.compile(r"^(?:dob|bday|birth|birthday|birthdate|birth_?date|"
                      r"birth_?year|birth_?month|yob|mob)\d*$"),
           _labels(r"\bdate of birth\b", r"\byear of birth\b",
                   r"\bmonth of birth\b", r"\bborn\b")),
    _Topic("employment", "it is the employment of the person",
           re.compile(r"^(?:empstat|employ\w*|unemploy\w*|work\w*|job\w*|"
                      r"njobs|lstatus|labor\w*|labour\w*|activity|"
                      r"mainactivity|hours|hrs|hours_?worked|contract|"
                      r"firmsize|selfempl\w*)\d*$"),
           _labels(r"\bemployment\b", r"\bemployed\b", r"\blabour\b",
                   r"\blabor\b", r"\bwork\b", r"\bworked\b", r"\bjobs?\b",
                   r"\bhours\b", r"\bactivity\b", r"\bactivities\b",
                   r"\boccupied\b")),
    _Topic("marital status", "it is the marital status of the person",
           re.compile(r"^(?:marital\w*|married|marstat|civil_?status)\d*$"),
           _labels(r"\bmarital\b", r"\bmarried\b", r"\bcivil status\b")),
    _Topic("migration", "it is a migration variable",
           re.compile(r"^(?:migr\w*|migrant|birthplace|birth_?place|"
                      r"prev_?residence|previous_?residence)\d*$"),
           _labels(r"\bmigration\b", r"\bmigrant\b", r"\bplace of birth\b",
                   r"\bprevious residence\b")),
    _Topic("another characteristic of the person",
           "it is another characteristic of the person, not an identifier",
           re.compile(r"^(?:relat\w*|hhrelation|relationship|disab\w*|"
                      r"health|illness|ethnic\w*|religion|language|"
                      r"nationality|citizen\w*|pregnan\w*|literac\w*)\d*$"),
           _labels(r"\brelationship to\b", r"\bdisability\b",
                   r"\breligion\b", r"\bethnic\b", r"\blanguage\b",
                   r"\bnationality\b")),
)


class _Domain(NamedTuple):
    topic: str
    role: str
    domain: str
    reason: str
    names: re.Pattern[str]
    labels: re.Pattern[str]


# The domain codes, also veto (a). Each one is refused from the primary
# key of a survey file, with the reason below, because it never identifies
# a person. The same column may key a lookup of its own domain, and it may
# join a survey file to such a lookup.
DOMAIN_TOPICS = (
    _Domain("education", EDUCATION_CODE, "education",
            "it is the education of the person",
            re.compile(r"^(?:educ\w*|school\w*|literacy|literate|grade|"
                       r"degree|diploma|qualification|attend\w*)\d*$"),
            # The stem and not the word. A label reads "years of
            # schooling", "educational attainment" or "school grade
            # completed", and a pattern that only knows "education" and
            # "school" lets all three through.
            _labels(r"\beducat\w*", r"\bschool\w*", r"\bliterac\w*",
                    r"\bliterate\b", r"\bgrade\b", r"\bdiploma\b",
                    r"\bqualification\b")),
    _Domain("industry", INDUSTRY_CODE, "industry",
            "it is the industry of the person",
            re.compile(r"^(?:industry\w*|industrycat\w*|isic\w*|sector_?job|"
                       r"branch)\d*$"),
            _labels(r"\bindustr\w*", r"\bisic\b", r"\bbranch of "
                    r"(?:economic )?activity\b")),
    _Domain("occupation", OCCUPATION_CODE, "occupation",
            "it is the occupation of the person",
            re.compile(r"^(?:occup\w*|occupation\w*|isco\w*)\d*$"),
            _labels(r"\boccupat\w*", r"\bisco\b")),
)


# ---------------------------------------------------------------------------
# the currency names, from the data file
# ---------------------------------------------------------------------------


@functools.lru_cache(maxsize=1)
def _currency_pattern() -> re.Pattern[str]:
    """One pattern for every currency name and sign in the data file.

    A name matches as a whole word, with or without a plural "s" or
    "es". A sign matches anywhere.
    """
    import yaml  # noqa: PLC0415

    raw = yaml.safe_load(CURRENCY_PATH.read_text(encoding="utf-8")) or {}
    names = sorted({str(n).strip().lower() for n in raw.get("currencies")
                    or [] if str(n).strip()}, key=len, reverse=True)
    signs = [str(s) for s in raw.get("currency_signs") or [] if str(s)]
    parts = []
    if names:
        words = "|".join(re.escape(name).replace(r"\ ", r"\s+")
                         for name in names)
        parts.append(rf"\b(?:{words})(?:e?s)?\b")
    if signs:
        parts.append("|".join(re.escape(sign) for sign in signs))
    return re.compile("|".join(parts) if parts else r"(?!)")


def currency_names() -> list[str]:
    """The currency names the rule reads, for a test and for a person."""
    import yaml  # noqa: PLC0415

    raw = yaml.safe_load(CURRENCY_PATH.read_text(encoding="utf-8")) or {}
    return [str(n).strip().lower() for n in raw.get("currencies") or []]


# ---------------------------------------------------------------------------
# veto (b): the values of the column
# ---------------------------------------------------------------------------

# A column whose values read as a continuous quantity is refused as a key,
# in any language. The four conditions must ALL hold, because a real
# identifier meets some of them: a household identifier can be sparse, a
# serial number can span three digit widths, and a code can be round.
# Reported amounts meet all four at once: many distinct values, spread
# over three or more orders of magnitude, sparse inside their range, and
# clustered on round numbers.
SPREAD_MIN_DISTINCT = 30
SPREAD_MIN_DIGIT_WIDTHS = 3
SPREAD_MAX_RANGE_FILL = 0.10
SPREAD_MIN_ROUND_SHARE = 0.5


def column_refusal(profile: dict[str, Any] | None) -> str:
    """Why the values of a column refuse it as a key, or "".

    ``profile`` holds counts and ratios only, never a value. It comes from
    ``key_tools.column_profile``. A text column holds codes as far as its
    values can say, so only a number column is read here.
    """
    if not profile or not profile.get("numeric"):
        return ""
    fractional = int(profile.get("fractional_values") or 0)
    if fractional:
        return (f"{fractional} of its values have a fractional part, so it "
                "measures a quantity and does not hold codes")
    distinct = int(profile.get("distinct") or 0)
    widths = int(profile.get("digit_widths") or 0)
    fill = profile.get("range_fill")
    round_share = profile.get("round_share")
    if (distinct >= SPREAD_MIN_DISTINCT
            and widths >= SPREAD_MIN_DIGIT_WIDTHS
            and fill is not None and float(fill) < SPREAD_MAX_RANGE_FILL
            and round_share is not None
            and float(round_share) >= SPREAD_MIN_ROUND_SHARE):
        return ("its values read as a continuous quantity: they span "
                f"{widths} digit widths, fill {float(fill):.0%} of their "
                f"range, and {float(round_share):.0%} of them are round "
                "multiples of ten, which is how reported amounts cluster")
    return ""


# ---------------------------------------------------------------------------
# the concept of a column, for the links
# ---------------------------------------------------------------------------


def _normalize_name(name: str) -> str:
    return str(name or "").strip().lower()


def _normalize_label(label: str) -> str:
    return " ".join(str(label or "").strip().lower().split())


def _gld_geography(clean: str) -> str:
    """The concept a GLD geography name carries, or ""."""
    match = _GLD_LEVEL.fullmatch(clean)
    if match:
        return f"geography_level_{int(match.group(1))}"
    match = _GLD_PREVIOUS.fullmatch(clean)
    if match:
        return f"geography_level_{int(match.group(1))}_prev"
    if _GLD_SURVEY.fullmatch(clean):
        return "geography_survey_level"
    return ""


def concept_of(role: str, name: str = "") -> str:
    """What a column holds, as one word a link can match on.

    ``role`` is the role the model gave the column. A GLD geography name
    carries its level, so a code of level 2 is never matched with a code
    of level 1, and the previous coding of a level is a concept of its
    own. The name is read for that when the role is geography, and when
    no role was given at all. Any other geography column is "geography":
    its level is unknown until evidence says it.
    """
    clean = _normalize_name(name)
    if role in (GEOGRAPHY, ""):
        level = _gld_geography(clean)
        if level:
            return level
        return "geography" if role == GEOGRAPHY else ""
    if role in DOMAIN_OF_ROLE:
        return DOMAIN_OF_ROLE[role]
    return role.replace(" ", "_") if role else ""


def domain_of_concept(concept: str) -> str:
    """The domain a concept belongs to: geography, industry and so on."""
    if concept.startswith("geography"):
        return "geography"
    return concept


def is_specific(concept: str) -> bool:
    """Whether two columns of this concept hold the same code list.

    A GLD geography level and a domain code are specific. A plain
    "geography" or a household serial is not: two surveys number their
    households and their regions in their own way.
    """
    return bool(re.fullmatch(r"geography_level_\d+(?:_prev)?", concept)
                or concept in ("industry", "occupation", "education"))


def _documented_targets(documented) -> list[dict]:
    """The documented partners of a column, as a list of dicts."""
    if not documented:
        return []
    if isinstance(documented, dict):
        return [documented]
    return [entry for entry in documented if isinstance(entry, dict)]


def _concept_and_evidence(role: str, name: str, documented) -> tuple[str, str]:
    """(the concept, the documented evidence that named it, or "").

    A documented mapping never adds a column. It only names the concept
    of a column the model already put in its universe, when the partner
    is a GLD geography name: ``gen subnatid2 = prov`` says that ``prov``
    holds level-2 geography codes.
    """
    concept = concept_of(role, name)
    if concept and is_specific(concept):
        return concept, ""
    if role not in (GEOGRAPHY, ""):
        return concept, ""
    clean = _normalize_name(name)
    for entry in _documented_targets(documented):
        partner = _normalize_name(entry.get("partner") or "")
        if not partner or partner == clean:
            continue
        named = _gld_geography(partner)
        if named:
            return named, str(entry.get("evidence") or "")
    return concept, ""


# ---------------------------------------------------------------------------
# the vetoes
# ---------------------------------------------------------------------------


# The label words that only say which job an industry or an occupation
# code describes. GLD and survey labels name these codes through the job:
# "ISIC code of primary job 7 day recall", "Occupation in main job",
# "Branch of economic activity". When the name or the label says the
# column is an industry or an occupation code, these words are its
# context and do not make it the employment of the person.
#
# The list is short on purpose. "employment", "employed", "labour",
# "hours" and "worked" stay refusals, because they describe the
# employment itself: "Type of employment in main occupation" and
# "Employment status in last occupation" are characteristics, not codes.
# An education code is left out, because education describes the person
# and not a job: "Work below your level of qualification" is a question
# about the job, not an education code.
_JOB_CONTEXT = re.compile(r"\b(?:jobs?|work|activity|activities)\b")
_JOB_DOMAINS = frozenset({"industry", "occupation"})
_EMPLOYMENT = "employment"


def _topic_reason(topics, clean_name: str, clean_label: str,
                  job_code: bool = False) -> str:
    """The reason one of these topics gives, or "".

    ``job_code`` is True when the name or the label says the column is
    an industry or an occupation code. Then the job words of the label
    are its context, and only they are read past. The employment names
    and every other topic still refuse the column.
    """
    for topic in topics:
        if topic.names.fullmatch(clean_name):
            return f"the name says {topic.reason}"
        if not clean_label:
            continue
        label = clean_label
        if job_code and topic.topic == _EMPLOYMENT:
            label = _JOB_CONTEXT.sub(" ", clean_label)
        if topic.labels.search(label):
            return f"the label says {topic.reason}"
    return ""


def _money_reason(clean_name: str, clean_label: str) -> str:
    """Why veto (c) refuses the column, or ""."""
    said = _topic_reason(MONEY_TOPICS, clean_name, clean_label)
    if said:
        return said
    if clean_label and _currency_pattern().search(clean_label):
        return ("the label names a currency, so it is an amount of money, "
                "not an identifier")
    return ""


def _domain_match(clean_name: str, clean_label: str):
    """(the domain topic, "name" or "label"), or (None, "")."""
    for topic in DOMAIN_TOPICS:
        if topic.names.fullmatch(clean_name):
            return topic, "name"
    for topic in DOMAIN_TOPICS:
        if clean_label and topic.labels.search(clean_label):
            return topic, "label"
    return None, ""


def domain_allowed(domain: str, purpose: str, dataset_role: str) -> bool:
    """Whether a domain code may serve this purpose in this dataset.

    A join key may be a domain code anywhere: it is a repeating code in a
    survey file and the key of its lookup. A primary key may be a domain
    code only in a lookup table: in a lookup of the same domain, or in a
    lookup, crosswalk or aggregate table that names no domain. A domain
    code never identifies a person.
    """
    if purpose == JOIN_KEY:
        return True
    if dataset_role not in LOOKUP_ROLES:
        return False
    named = ROLE_DOMAIN.get(dataset_role, "")
    return not named or named == domain


def veto(name: str, label: str = "", purpose: str = PRIMARY_KEY,
         dataset_role: str = OBSERVATIONAL, *,
         profile: dict[str, Any] | None = None,
         role: str = "") -> tuple[str, str]:
    """(the kind of hard veto, the reason) that stops this column, or ("", "").

    The three vetoes, in a fixed order. Money first, because an amount is
    never a key for any purpose. Then a characteristic of the person, in
    the primary key of a survey file. Then the domain codes, by their
    contextual rule. Then the values, when the caller read them. ``role``
    is the model's role for the column: a column the model itself calls
    an industry code follows the domain rule, whatever its name says.
    """
    if purpose not in PURPOSES:
        raise ValueError(f"purpose must be one of {PURPOSES}, not {purpose!r}")
    if dataset_role not in DATASET_ROLES:
        dataset_role = OBSERVATIONAL
    clean_name = _normalize_name(name)
    clean_label = _normalize_label(label)

    money = _money_reason(clean_name, clean_label)
    if money:
        return MONEY_VETO, money

    # The domain match decides how the label's job words are read. It
    # stops nothing on its own yet.
    topic, side = _domain_match(clean_name, clean_label)
    if purpose == PRIMARY_KEY and dataset_role not in LOOKUP_ROLES:
        person = _topic_reason(
            PERSON_TOPICS, clean_name, clean_label,
            job_code=topic is not None and topic.domain in _JOB_DOMAINS)
        if person:
            return PERSON_VETO, person

    domain = topic.domain if topic is not None else DOMAIN_OF_ROLE.get(role,
                                                                       "")
    if domain and not domain_allowed(domain, purpose, dataset_role):
        said = (f"the {side} says {topic.reason}" if topic is not None
                else f"the model names it {with_article(role)}")
        return PERSON_VETO, (f"{said}. A code of this kind keys a lookup "
                             "table of its own kind, or joins one, but never "
                             "identifies a person")

    values = column_refusal(profile)
    if values:
        return VALUES_VETO, f"the values say {values}"
    return "", ""


# ---------------------------------------------------------------------------
# the decision
# ---------------------------------------------------------------------------


def decide(name: str, label: str = "", purpose: str = PRIMARY_KEY,
           dataset_role: str = OBSERVATIONAL, *,
           profile: dict[str, Any] | None = None,
           documented=None, role: str = "", reason: str = "",
           overridden: bool = False) -> Decision:
    """What the vetoes say about one column, and the concept it holds.

    ``purpose`` is PRIMARY_KEY or JOIN_KEY. ``dataset_role`` is the role
    the classification gives the dataset, OBSERVATIONAL for a survey
    file. ``profile`` is the column's counts from
    ``key_tools.column_profile``; without it the values are not read.
    ``documented`` is a list of ``{"partner", "evidence"}`` entries from
    ``link_evidence``: it can name the geography level of a column, and
    it never allows one. ``role`` and ``reason`` are the model's, from the
    identification universe. ``overridden`` is the person's decision to
    overrule a veto on this column.

    A column no veto stops is allowed. This function does not say whether
    a column is a CANDIDATE: the model's universe says that, and the key
    session asks this function only about the columns of that universe.
    """
    column = str(name)
    kind, why = veto(name, label, purpose, dataset_role, profile=profile,
                     role=role)
    if kind and not overridden:
        return Decision(column, False, "", why, veto=kind)
    concept, evidence = _concept_and_evidence(role, name, documented)
    if kind:
        return Decision(column, True, role,
                        f"{PERSON_DECISION}: the person allowed it, "
                        f"although {why}", concept, evidence, kind, True)
    if not reason:
        reason = (f"the model names it {ROLE_SENTENCE[role]}, and no hard "
                  "veto stops it" if role in ROLE_SENTENCE
                  else "no hard veto stops it")
    return Decision(column, True, role, reason, concept, evidence)


def split_columns(columns, purpose: str = PRIMARY_KEY,
                  dataset_role: str = OBSERVATIONAL
                  ) -> tuple[list[Decision], list[Decision]]:
    """(the columns no veto stops, the columns a veto stops).

    ``columns`` is a sequence of ``(name, label)`` pairs, or of names.
    The values are not read here; ``key_tools.split_dataset`` reads them.
    The first list is not a list of candidates: the model's universe
    chooses those.
    """
    allowed: list[Decision] = []
    refused: list[Decision] = []
    for item in columns:
        if isinstance(item, (tuple, list)):
            name, label = (list(item) + [""])[:2]
        else:
            name, label = item, ""
        found = decide(name, label, purpose, dataset_role)
        (allowed if found.allowed else refused).append(found)
    return allowed, refused


def level_of(roles) -> str:
    """The level a key implies, from the roles of its columns.

    Four words only, because the plan joins on them: household, person,
    job or activity. The roles here never reach a job or an activity, so
    the answer here is one of the first two. The agent may still submit
    job or activity for a file it can name, and the caller checks the word
    against ``LEVELS``.
    """
    return "person" if set(roles) & PERSON_ROLES else "household"


LEVELS = ("household", "person", "job", "activity")


def grain_of(level: str, dataset_role: str) -> str:
    """What one row of a dataset is: its level, or its structural role."""
    return ROLE_GRAIN.get(dataset_role, level)


def with_article(words: str) -> str:
    """The words with "a" or "an" before them: "an industry lookup"."""
    words = str(words)
    return ("an " if words[:1].lower() in "aeiou" else "a ") + words


def role_sentence(dataset_role: str) -> str:
    """What a dataset role means for its keys, in one sentence."""
    if dataset_role not in LOOKUP_ROLES:
        return "a survey file"
    domain = ROLE_DOMAIN.get(dataset_role, "")
    kind = with_article(dataset_role.replace("_", " "))
    if domain:
        return (f"{kind}: {with_article(domain)} code may key its rows")
    return (f"{kind}: a geography, industry, occupation or education "
            "code may key its rows")


def describe_rule() -> str:
    """The rule, as the agent reads it.

    Every refusal carries this text, so the agent can see the rule at any
    moment without a tool of its own. It names the roles and the vetoes.
    It names no column of the survey.
    """
    lines = ["A key column must be a sampling or an identification "
             "variable. The model names these variables in the "
             "identification universe of each dataset, and a key uses the "
             "columns of that universe only. The roles a universe column "
             "may hold:"]
    for role in UNIVERSE_ROLES:
        lines.append(f"  - {role}: {ROLE_EXAMPLES[role]}")
    lines.append("")
    lines.append("Three hard vetoes in code stop a column whatever the model "
                 "says. Only a person can overrule them:")
    lines.append("  a. A characteristic of the person (sex, age, education, "
                 "employment, wages, industry, occupation, marital status, "
                 "migration) is never part of the primary key of a survey "
                 "file. An industry, occupation or education code may still "
                 "key a lookup table of its own kind, and it may join a "
                 "survey file to that lookup. The area type is a design "
                 "variable, not a characteristic of the person.")
    lines.append("  b. A column whose values are not codes (a decimal value, "
                 "or values that read as a continuous quantity) is never a "
                 "key.")
    lines.append("  c. A label that speaks of money, an amount or a rate "
                 "refuses the column as a key, whatever the column name "
                 "says.")
    return "\n".join(lines)


# The name the prep chat calls. The text it returns is the rule above.
describe_allowed = describe_rule
