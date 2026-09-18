"""Which columns a unique ID key may use, and which ones it may never use.

Angelo's rule: a key that identifies a row must be built from sampling
and identification variables alone. It may use the sampling unit, the
stratum, the geography, the household serial, the schedule or interview
number, the visit or the round, the period slice, and the roster line
number inside the household. It may never use a characteristic of the
person: sex, age, education, employment, wages, industry, occupation,
marital status or migration.

The rule lives in code and not in the prompt. A prompt is advice. A
model that ignores advice builds a key out of age and sex, the key looks
unique on the fixture, and the merge is wrong in a way nobody sees. The
key tools call ``decide`` on every column before they measure anything,
so a refused column cannot enter a measurement at all.

Every column is decided from its NAME and its LABEL together. A survey
that spells its household serial ``hhno`` is read from the name. A survey
that spells it ``v01`` with the label "Household serial number" is read
from the label. A column that neither the name nor the label explains is
REFUSED, because a key built out of a column nobody can name is a key
nobody can check.

A refusal wins over an allowance. ``b4_q7`` with the label "Education
level" carries a name that says nothing and a label that says education,
so it is refused. The reverse mistake, allowing it because the name is
opaque, is the one that costs a wrong merge.
"""
from __future__ import annotations

import re
from typing import NamedTuple

# ---------------------------------------------------------------------------
# the roles a key column may hold
# ---------------------------------------------------------------------------

SAMPLING_UNIT = "sampling unit"
STRATUM = "stratum"
GEOGRAPHY = "geography"
HOUSEHOLD = "household"
INTERVIEW = "interview"
VISIT = "visit"
PERIOD = "period"
PERSON_LINE = "person line"

ROLES = (SAMPLING_UNIT, STRATUM, GEOGRAPHY, HOUSEHOLD, INTERVIEW, VISIT,
         PERIOD, PERSON_LINE)

# What each role is, in one sentence, for the person and for the agent.
ROLE_SENTENCE = {
    SAMPLING_UNIT: "the sampling unit: psu, fsu, cluster, enumeration area, "
                   "segment",
    STRATUM: "the stratum or the sub-stratum",
    GEOGRAPHY: "the geography: region, province, district, municipality, "
               "ward, village",
    HOUSEHOLD: "the household serial or the household identifier",
    INTERVIEW: "the schedule, the questionnaire, the record or the "
               "interview number",
    VISIT: "the visit or the round",
    PERIOD: "the period slice: month, quarter, wave, week, year",
    PERSON_LINE: "the roster line number inside the household, which is the "
                 "person serial",
}

# The same roles with their examples alone, for the list the agent reads.
# Two texts because one reads inside a sentence and the other reads as a
# line of a list, and a text that has to do both does neither well.
ROLE_EXAMPLES = {
    SAMPLING_UNIT: "psu, fsu, cluster, enumeration area, segment",
    STRATUM: "stratum, sub-stratum",
    GEOGRAPHY: "region, province, district, municipality, ward, village",
    HOUSEHOLD: "the household serial, the household identifier",
    INTERVIEW: "the schedule, the questionnaire, the record, the interview "
               "number",
    VISIT: "the visit, the round",
    PERIOD: "month, quarter, wave, week, year",
    PERSON_LINE: "the roster line number inside the household, the person "
                 "serial",
}

# The role that makes a key a PERSON key. Everything else keys a household
# or an interview.
PERSON_ROLES = frozenset({PERSON_LINE})


class Decision(NamedTuple):
    """What the rule says about one column."""

    column: str
    allowed: bool
    role: str
    reason: str


# ---------------------------------------------------------------------------
# how a name is read
# ---------------------------------------------------------------------------

# The words a survey hangs on the end of an identifier: hhno, hh_id,
# psu_code, fsu_no, sl_no. The tail is optional for a stem that already
# says what it is, and required for a stem that is too short to stand on
# its own.
_TAIL_WORDS = r"(?:no|nos|num|numb|number|nbr|nr|id|ident|code|cd|key|seq|serial|sl|sr)"
_TAIL = rf"(?:[_\-. ]*{_TAIL_WORDS})*[_\-. ]*\d*"
_TAIL_REQUIRED = rf"(?:[_\-. ]*{_TAIL_WORDS})+[_\-. ]*\d*"


def _names(*stems: str, need_tail: bool = False) -> re.Pattern[str]:
    """A pattern that matches a whole column name built from these stems."""
    tail = _TAIL_REQUIRED if need_tail else _TAIL
    return re.compile(rf"^(?:{'|'.join(stems)}){tail}$")


def _labels(*phrases: str) -> re.Pattern[str]:
    """A pattern searched inside a label, on whole words."""
    return re.compile("|".join(phrases))


class _Rule(NamedTuple):
    role: str
    names: tuple[re.Pattern[str], ...]
    labels: re.Pattern[str]


# The allow list, role by role. Each rule reads the name with one or more
# whole-name patterns and the label with one phrase pattern.
ALLOW_RULES = (
    _Rule(SAMPLING_UNIT,
          (_names("psu", "fsu", "ssu", "tsu", "cluster", "clust", "ea",
                  "enumarea", "enum_?area", "enumeration_?area", "segment",
                  "seg", "sample_?unit", "sampling_?unit",
                  "primary_?sampling_?unit"),),
          _labels(r"\bsampling unit\b", r"\bprimary sampling\b",
                  r"\bfirst stage unit\b", r"\bsecond stage unit\b",
                  r"\bcluster\b", r"\benumeration area\b", r"\bsegment\b",
                  r"\bea (?:code|number|no|id)\b")),
    _Rule(STRATUM,
          (_names("strata", "stratum", "strat", "substratum", "sub_?stratum",
                  "substrata", "sub_?strata", "stratification"),),
          _labels(r"\bstratum\b", r"\bstrata\b", r"\bstratification\b")),
    _Rule(GEOGRAPHY,
          (_names("region", "province", "provincia", "prov", "district",
                  "dist", "distrito", "department", "departement",
                  "departamento", "municipality", "municipio", "municip",
                  "mun", "muni", "ward", "village", "vill", "county",
                  "subcounty", "sub_?county", "commune", "comuna", "canton",
                  "parish", "locality", "state", "governorate", "prefecture",
                  "zone", "division", "upazila", "tehsil", "taluka",
                  "barangay", "sector"),),
          _labels(r"\bregion\b", r"\bprovince\b", r"\bdistrict\b",
                  r"\bmunicipality\b", r"\bward\b", r"\bvillage\b",
                  r"\bcounty\b", r"\bcommune\b", r"\blocality\b",
                  r"\bgovernorate\b", r"\bprefecture\b", r"\bbarangay\b",
                  r"\bupazila\b", r"\btehsil\b", r"\btaluka\b")),
    _Rule(HOUSEHOLD,
          (_names("hh", "hhld", "hld", "household", "house", "hogar",
                  "menage", "dwelling", "dwell", "idh", "folio", "hhold"),),
          _labels(r"\bhousehold[^a-z]{0,3}(?:id|identifier|identification|"
                  r"serial|number|no\b|code|key)",
                  r"\bdwelling[^a-z]{0,3}(?:id|number|no\b|code|serial)",
                  r"\bserial (?:number |no |)of the household\b",
                  r"\bhogar\b")),
    _Rule(INTERVIEW,
          (_names("interview", "intv", "intrvw", "schedule", "sched", "sch",
                  "questionnaire", "quest", "form", "record", "serial",
                  "sl", "sr", "srl", "sno", "case", "uid", "id", "key",
                  "batch"),),
          _labels(r"\binterview[^a-z]{0,3}(?:id|key|number|no\b|code)",
                  r"\bschedule[^a-z]{0,3}(?:number|no\b|id|code)",
                  r"\bquestionnaire[^a-z]{0,3}(?:number|no\b|id|code)",
                  r"\bform[^a-z]{0,3}(?:number|no\b|id|code)",
                  r"\bserial number\b", r"\brecord[^a-z]{0,3}(?:id|number|no\b)",
                  r"\bcase[^a-z]{0,3}(?:id|number|no\b)",
                  r"\bunique (?:id|identifier)\b")),
    _Rule(VISIT,
          (_names("visit", "revisit", "round", "rnd", "subround",
                  "sub_?round"),),
          _labels(r"\bvisit\b", r"\bround\b", r"\brevisit\b")),
    _Rule(PERIOD,
          (_names("month", "mes", "mois", "quarter", "qtr", "trimestre",
                  "wave", "week", "semana", "year", "yr", "ano", "anio",
                  "period", "periodo", "int_?month", "intmonth",
                  "survey_?month", "survey_?year", "ref_?month",
                  "ref_?period"),
           re.compile(r"^q[1-4]$"),
           re.compile(r"^q[1-4][_\-. ]?(?:19|20)\d{2}$"),
           re.compile(r"^(?:19|20)\d{2}[_\-. ]?q[1-4]$"),
           re.compile(r"^m(?:0?[1-9]|1[0-2])[_\-. ]?(?:19|20)\d{2}$")),
          _labels(r"\bmonth\b", r"\bquarter\b", r"\bwave\b", r"\bweek\b",
                  r"\byear of the (?:survey|interview)\b",
                  r"\bsurvey year\b", r"\breference period\b",
                  r"\bperiod of\b")),
    _Rule(PERSON_LINE,
          (_names("line", "lineno", "ln", "pid", "persid", "person",
                  "personid", "pers", "persno", "member", "memb", "mem",
                  "individual", "indid", "idp", "roster", "rosterline",
                  "respondent", "pno"),
           # "p" alone is not a person column. "p_id" and "p_no" are, so
           # the short stem is allowed only with a tail behind it.
           _names("p", need_tail=True)),
          _labels(r"\bline number\b", r"\bline no\b",
                  r"\bperson[^a-z]{0,3}(?:number|no\b|id|serial|line)",
                  r"\bmember[^a-z]{0,3}(?:number|no\b|id|serial|line)",
                  r"\broster\b",
                  r"\bindividual[^a-z]{0,3}(?:number|no\b|id|serial)",
                  r"\bserial (?:number |no |)of the (?:person|member)\b")),
)


class _Topic(NamedTuple):
    topic: str
    reason: str
    names: re.Pattern[str]
    labels: re.Pattern[str]


# The refusals. A key may never be built from one of these, whatever the
# counts say. Each one names what the column IS, so the refusal a person
# reads says why and not only no.
REFUSE_TOPICS = (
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
    _Topic("education", "it is the education of the person",
           re.compile(r"^(?:educ\w*|school\w*|literacy|literate|grade|"
                      r"degree|diploma|qualification|attend\w*)\d*$"),
           # The stem and not the word. A label reads "years of
           # schooling", "educational attainment" or "school grade
           # completed", and a pattern that only knows "education" and
           # "school" lets all three through.
           _labels(r"\beducat\w*", r"\bschool\w*", r"\bliterac\w*",
                   r"\bliterate\b", r"\bgrade\b", r"\bdiploma\b",
                   r"\bqualification\b")),
    _Topic("employment", "it is the employment of the person",
           re.compile(r"^(?:empstat|employ\w*|unemploy\w*|work\w*|job\w*|"
                      r"njobs|lstatus|labor\w*|labour\w*|activity|"
                      r"mainactivity|hours|hrs|hours_?worked|contract|"
                      r"firmsize|selfempl\w*)\d*$"),
           _labels(r"\bemployment\b", r"\bemployed\b", r"\blabour\b",
                   r"\blabor\b", r"\bwork\b", r"\bworked\b", r"\bjobs?\b",
                   r"\bhours\b", r"\bactivity\b", r"\bactivities\b",
                   r"\boccupied\b")),
    _Topic("industry or occupation",
           "it is the industry or the occupation of the person",
           re.compile(r"^(?:industry\w*|industrycat\w*|isic\w*|occup\w*|"
                      r"occupation\w*|isco\w*|sector_?job|branch)\d*$"),
           _labels(r"\bindustr\w*", r"\boccupat\w*", r"\bisic\b",
                   r"\bisco\b")),
    _Topic("wages or income",
           "it is a wage, a payment or an income",
           re.compile(r"^(?:wage\w*|salary|salaries|earn\w*|income|pay|"
                      r"payment|revenu\w*|ingreso\w*|remun\w*|profit|"
                      r"turnover|expenditure|consumption)\d*$"),
           _labels(r"\bwages?\b", r"\bsalar(?:y|ies)\b", r"\bearnings?\b",
                   r"\bincome\b", r"\bpayments?\b", r"\bexpenditure\b",
                   r"\bconsumption\b")),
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
    _Topic("a sampling weight", "it is a sampling weight, not an identifier",
           re.compile(r"^(?:weight|wgt|wt|pweight|pwgt|hhweight|hhwgt|"
                      r"popweight|fweight|sweight|expfactor|exp_?factor|"
                      r"expansion_?factor|raising_?factor)\d*$"),
           _labels(r"\bweight\b", r"\bexpansion factor\b",
                   r"\braising factor\b")),
)


def _normalize_name(name: str) -> str:
    return str(name or "").strip().lower()


def _normalize_label(label: str) -> str:
    return " ".join(str(label or "").strip().lower().split())


def decide(name: str, label: str = "") -> Decision:
    """What the rule says about one column, from its name AND its label.

    The order is fixed. A refusal is checked first, so a person's
    characteristic cannot be allowed by an identifier-looking name. Then
    the allow list. A column neither reads is refused, because a key
    nobody can name is a key nobody can check.
    """
    clean_name = _normalize_name(name)
    clean_label = _normalize_label(label)

    for topic in REFUSE_TOPICS:
        if topic.names.fullmatch(clean_name):
            return Decision(str(name), False, "",
                            f"the name says {topic.reason}")
        if clean_label and topic.labels.search(clean_label):
            return Decision(str(name), False, "",
                            f"the label says {topic.reason}")

    for rule in ALLOW_RULES:
        if any(pattern.fullmatch(clean_name) for pattern in rule.names):
            return Decision(str(name), True, rule.role,
                            f"the name says it is {ROLE_SENTENCE[rule.role]}")
    for rule in ALLOW_RULES:
        if clean_label and rule.labels.search(clean_label):
            return Decision(str(name), True, rule.role,
                            f"the label says it is {ROLE_SENTENCE[rule.role]}")

    if clean_label:
        return Decision(str(name), False, "",
                        "neither the name nor the label says it is a "
                        "sampling or identification variable")
    return Decision(str(name), False, "",
                    "the name does not say it is a sampling or "
                    "identification variable, and there is no label to read")


def split_columns(columns) -> tuple[list[Decision], list[Decision]]:
    """(the columns a key may use, the columns it may not).

    ``columns`` is a sequence of ``(name, label)`` pairs, or of names.
    """
    allowed: list[Decision] = []
    refused: list[Decision] = []
    for item in columns:
        if isinstance(item, (tuple, list)):
            name, label = (list(item) + [""])[:2]
        else:
            name, label = item, ""
        found = decide(name, label)
        (allowed if found.allowed else refused).append(found)
    return allowed, refused


def level_of(roles) -> str:
    """The level a key implies, from the roles of its columns.

    Four words only, because the plan joins on them: household, person,
    job or activity. The roles this module reads never reach a job or an
    activity, so the answer here is one of the first two. The agent may
    still submit job or activity for a file it can name, and the caller
    checks the word against ``LEVELS``.
    """
    return "person" if set(roles) & PERSON_ROLES else "household"


LEVELS = ("household", "person", "job", "activity")


def describe_allowed() -> str:
    """The allowed list, as the agent reads it.

    Every refusal carries this text, so the agent can see the rule at any
    moment without a tool of its own.
    """
    lines = ["A key column must be a sampling or an identification "
             "variable. These are the only roles a key column may hold:"]
    for role in ROLES:
        lines.append(f"  - {role}: {ROLE_EXAMPLES[role]}")
    lines.append("")
    lines.append("Every other column is refused, above all a characteristic "
                 "of the person: sex, age, education, employment, wages, "
                 "industry, occupation, marital status and migration. A "
                 "column that neither its name nor its label explains is "
                 "refused too.")
    return "\n".join(lines)
