"""Which columns a key may use, and which ones it may never use.

A key does one of two jobs, and the rule is different for each job.

  * A PRIMARY KEY identifies the rows inside one dataset. In a survey
    file it must be built from sampling and identification variables
    alone: the sampling unit, the stratum, the geography, the household
    serial, the schedule or interview number, the visit or the round, the
    period slice, and the roster line number inside the household. It may
    never use a characteristic of the person: sex, age, education,
    employment, wages, industry, occupation, marital status or migration.
  * A JOIN KEY connects two datasets and may repeat on one side. A person
    file joins a geography lookup on its geography code, and an industry
    lookup on its industry code.

Industry, occupation and education codes depend on the context. They never
identify a person. They may identify the rows of a lookup table of their
own kind, and they may join a person or household file to that lookup as a
repeating code. ``decide`` therefore takes the PURPOSE of the key and the
ROLE of the dataset, which comes from the dataset classification.

The rule lives in code and not in the prompt. A prompt is advice. A model
that ignores advice builds a key out of age and sex, the key looks unique
on the fixture, and the merge is wrong in a way nobody sees. The key tools
call ``decide`` on every column before they measure anything, so a
refused column cannot enter a measurement at all.

Every column is decided from its NAME, its LABEL and, when the caller has
read the data, its VALUES:

  1. The label and the name are read for what the column IS. A
     characteristic of the person or of the dwelling, an amount of money,
     a rate or a currency refuses the column, whatever an identifier-like
     name says. A refusal wins over an allowance.
  2. The values are read for what a key column must hold: whole numbers
     or codes. A column with a fractional value, or with values that read
     as a continuous quantity, is refused in any language.
  3. The allow list is read, name first, then label.
  4. A column that none of these explains may still join when a
     harmonization do-file of the survey maps it to a known identifier.
     That is DOCUMENTED evidence, and the caller passes it in.
  5. Anything else is refused, because a key built out of a column nobody
     can name is a key nobody can check.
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

# The domain codes. They never identify a person. They key a lookup of
# their own kind and they join a survey file to it.
INDUSTRY_CODE = "industry code"
OCCUPATION_CODE = "occupation code"
EDUCATION_CODE = "education code"
DOMAIN_ROLES = (INDUSTRY_CODE, OCCUPATION_CODE, EDUCATION_CODE)
DOMAIN_OF_ROLE = {INDUSTRY_CODE: "industry", OCCUPATION_CODE: "occupation",
                  EDUCATION_CODE: "education"}

# What each role is, in one sentence, for the person and for the agent.
ROLE_SENTENCE = {
    SAMPLING_UNIT: "the sampling unit: psu, fsu, cluster, enumeration area, "
                   "segment",
    STRATUM: "the stratum or the sub-stratum",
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
# line of a list, and a text that has to do both does neither well.
ROLE_EXAMPLES = {
    SAMPLING_UNIT: "psu, fsu, cluster, enumeration area, segment",
    STRATUM: "stratum, sub-stratum",
    GEOGRAPHY: "region, province, district, municipality, ward, village, "
               "subnatid1, subnatid2",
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
    """What the rule says about one column.

    ``concept`` names what the column holds, so two differently named
    columns of one concept can be proposed as a link: ``household``,
    ``geography_level_2``, ``industry``. ``evidence`` is the documented
    mapping that allowed the column, or "".
    """

    column: str
    allowed: bool
    role: str
    reason: str
    concept: str = ""
    evidence: str = ""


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


# The GLD geography columns: subnatid1, subnatid2 and so on, the previous
# coding of each level (subnatid2_prev) and the level the survey itself
# samples on (subnatidsurvey). The level number becomes the concept, so a
# code of level 2 is never proposed as a link to a code of level 1.
_GLD_LEVEL = re.compile(r"^subnatid(\d+)$")
_GLD_PREVIOUS = re.compile(r"^subnatid(\d+)_prev$")
_GLD_SURVEY = re.compile(r"^subnatidsurvey$")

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
          (_GLD_LEVEL, _GLD_PREVIOUS, _GLD_SURVEY,
           _names("region", "province", "provincia", "prov", "district",
                  "dist", "distrito", "department", "departement",
                  "departamento", "municipality", "municipio", "municip",
                  "mun", "muni", "ward", "village", "vill", "county",
                  "subcounty", "sub_?county", "commune", "comuna", "canton",
                  "parish", "locality", "state", "governorate", "prefecture",
                  "zone", "division", "upazila", "tehsil", "taluka",
                  "barangay", "sector", "subdistrict", "sub_?district"),),
          _labels(r"\bregion\b", r"\bprovince\b", r"\bdistrict\b",
                  r"\bsub-?district\b", r"\bmunicipality\b", r"\bward\b",
                  r"\bvillage\b", r"\bcounty\b", r"\bcommune\b",
                  r"\blocality\b", r"\bgovernorate\b", r"\bprefecture\b",
                  r"\bbarangay\b", r"\bupazila\b", r"\btehsil\b",
                  r"\btaluka\b",
                  # "state" and "department" alone also read as "state of
                  # health" or "department of work", so they need a code
                  # word, or the whole label.
                  r"^state$", r"\bstate[^a-z]{0,3}(?:code|number|no\b|id\b|"
                  r"of residence)", r"^department$",
                  r"\bdepartment[^a-z]{0,3}(?:code|number|no\b|id\b)",
                  r"\bsubnational\b",
                  r"\badministrative (?:level|unit|division|area)\b")),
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

# The characteristics of the dwelling. A dwelling NUMBER identifies a
# household; the rooms, the roof or the tenure of the dwelling do not.
_DWELLING_NAMES = (r"^(?:rooms?|n_?rooms|num_?rooms|roof\w*|wall\w*|"
                   r"floor\w*|toilet\w*|sanitation|water\w*|electric\w*|"
                   r"fuel\w*|cooking\w*|tenure|ownership|dwelling_?type|"
                   r"house_?type|housing_?type)\d*$")
_DWELLING_LABELS = (r"\brooms?\b|\broof\b|\bwalls?\b|\bfloors?\b|"
                    r"\btoilet\b|\bsanitation\b|\bdrinking water\b|"
                    r"\bsource of water\b|\belectricity\b|\bcooking fuel\b|"
                    r"\btenure\b|\bownership\b|\bowned or rented\b|"
                    r"\btype of (?:the )?(?:dwelling|house|housing|"
                    r"structure|building)\b|\bconstruction material\b|"
                    r"\bfloor area\b|\bsquare met(?:er|re)s?\b")


# The refusals. A key may never be built from one of these, for any
# purpose and in any dataset, whatever the counts say. Each one names
# what the column IS, so the refusal a person reads says why and not
# only no.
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
    _Topic("employment", "it is the employment of the person",
           re.compile(r"^(?:empstat|employ\w*|unemploy\w*|work\w*|job\w*|"
                      r"njobs|lstatus|labor\w*|labour\w*|activity|"
                      r"mainactivity|hours|hrs|hours_?worked|contract|"
                      r"firmsize|selfempl\w*)\d*$"),
           _labels(r"\bemployment\b", r"\bemployed\b", r"\blabour\b",
                   r"\blabor\b", r"\bwork\b", r"\bworked\b", r"\bjobs?\b",
                   r"\bhours\b", r"\bactivity\b", r"\bactivities\b",
                   r"\boccupied\b")),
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
    _Topic("a characteristic of the dwelling",
           "it is a characteristic of the dwelling, not an identifier",
           re.compile(_DWELLING_NAMES), _labels(_DWELLING_LABELS)),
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


class _Domain(NamedTuple):
    topic: str
    role: str
    domain: str
    reason: str
    names: re.Pattern[str]
    labels: re.Pattern[str]


# The domain codes. Each one is refused as a PRIMARY key of a survey file,
# with the reason below, because it never identifies a person. The same
# column may key a lookup of its own domain, and it may join a survey file
# to such a lookup.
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
# the values of the column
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
# the concept of a column
# ---------------------------------------------------------------------------


def concept_of(role: str, name: str = "") -> str:
    """What an allowed column holds, as one word a link can match on.

    A GLD geography column carries its level, so a code of level 2 is
    never matched with a code of level 1, and the previous coding of a
    level is a concept of its own. Any other geography column is
    "geography": its level is unknown until evidence says it.
    """
    clean = _normalize_name(name)
    if role == GEOGRAPHY:
        match = _GLD_LEVEL.fullmatch(clean)
        if match:
            return f"geography_level_{int(match.group(1))}"
        match = _GLD_PREVIOUS.fullmatch(clean)
        if match:
            return f"geography_level_{int(match.group(1))}_prev"
        if _GLD_SURVEY.fullmatch(clean):
            return "geography_survey_level"
        return "geography"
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


# ---------------------------------------------------------------------------
# the decision
# ---------------------------------------------------------------------------


def _normalize_name(name: str) -> str:
    return str(name or "").strip().lower()


def _normalize_label(label: str) -> str:
    return " ".join(str(label or "").strip().lower().split())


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


def _refused_by_topic(clean_name: str, clean_label: str,
                      job_code: bool = False) -> str:
    """The reason a characteristic refuses the column, or "".

    ``job_code`` is True when the name or the label says the column is
    an industry or an occupation code. Then the job words of the label
    are its context, and only they are read past. The employment names
    and every other topic still refuse the column.
    """
    for topic in REFUSE_TOPICS:
        if topic.names.fullmatch(clean_name):
            return f"the name says {topic.reason}"
        if not clean_label:
            continue
        label = clean_label
        if job_code and topic.topic == _EMPLOYMENT:
            label = _JOB_CONTEXT.sub(" ", clean_label)
        if topic.labels.search(label):
            return f"the label says {topic.reason}"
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


def _allowed_by_rules(clean_name: str, clean_label: str):
    """(the role, "name" or "label"), or ("", "")."""
    for rule in ALLOW_RULES:
        if any(pattern.fullmatch(clean_name) for pattern in rule.names):
            return rule.role, "name"
    for rule in ALLOW_RULES:
        if clean_label and rule.labels.search(clean_label):
            return rule.role, "label"
    return "", ""


def _documented_targets(documented) -> list[dict]:
    """The documented partners of a column, as a list of dicts."""
    if not documented:
        return []
    if isinstance(documented, dict):
        return [documented]
    return [entry for entry in documented if isinstance(entry, dict)]


def decide(name: str, label: str = "", purpose: str = PRIMARY_KEY,
           dataset_role: str = OBSERVATIONAL, *,
           profile: dict[str, Any] | None = None,
           documented=None) -> Decision:
    """What the rule says about one column.

    ``purpose`` is PRIMARY_KEY or JOIN_KEY. ``dataset_role`` is the role
    the classification gives the dataset, OBSERVATIONAL for a survey
    file. ``profile`` is the column's counts from
    ``key_tools.column_profile``; without it the values are not read.
    ``documented`` is a list of ``{"partner", "evidence"}`` entries from
    ``link_evidence``: the known identifiers a do-file of the survey maps
    this column to.

    The order is fixed. A characteristic is checked first, so an
    identifier-looking name cannot allow it. The one exception is the
    job words in the label of an industry or an occupation code ("ISIC
    code of primary job"): they say which job the code describes, so
    they do not refuse it. Then the domain codes, which depend on the
    purpose and on the dataset. Then the values. Then the allow list,
    then the documented mapping. A column that nothing explains is
    refused.
    """
    if purpose not in PURPOSES:
        raise ValueError(f"purpose must be one of {PURPOSES}, not {purpose!r}")
    if dataset_role not in DATASET_ROLES:
        dataset_role = OBSERVATIONAL
    column = str(name)
    clean_name = _normalize_name(name)
    clean_label = _normalize_label(label)

    # The domain match is read first, because it decides how the label's
    # job words are read. It allows nothing yet: the characteristics
    # below still refuse the column before the domain rule is applied.
    topic, side = _domain_match(clean_name, clean_label)
    refused = _refused_by_topic(
        clean_name, clean_label,
        job_code=topic is not None and topic.domain in _JOB_DOMAINS)
    if refused:
        return Decision(column, False, "", refused)

    found: Decision | None = None
    if topic is not None:
        if not domain_allowed(topic.domain, purpose, dataset_role):
            return Decision(column, False, "",
                            f"the {side} says {topic.reason}. A code of this "
                            "kind keys a lookup table of its own kind, or "
                            "joins one, but never identifies a person")
        where = ("it joins a lookup of its kind" if purpose == JOIN_KEY
                 else "the dataset is a lookup table")
        found = Decision(column, True, topic.role,
                         f"the {side} says it is {ROLE_SENTENCE[topic.role]}, "
                         f"and {where}", topic.domain)

    if found is None:
        role, side = _allowed_by_rules(clean_name, clean_label)
        if role:
            found = Decision(column, True, role,
                             f"the {side} says it is {ROLE_SENTENCE[role]}",
                             concept_of(role, clean_name))

    # A documented mapping names the concept of a local code. It allows a
    # column nothing else explains, and it gives a column the rules call
    # plain "geography" the level its partner holds.
    for entry in _documented_targets(documented):
        partner = str(entry.get("partner") or "")
        if not partner or _normalize_name(partner) == clean_name:
            continue
        target = decide(partner, "", purpose, dataset_role)
        if not target.allowed:
            continue
        evidence = str(entry.get("evidence") or "")
        if found is None:
            found = Decision(column, True, target.role,
                             f"a harmonization do-file of the survey maps "
                             f"it to {partner}, which is "
                             f"{ROLE_SENTENCE[target.role]}"
                             + (f" ({evidence})" if evidence else ""),
                             target.concept, evidence)
            break
        if found.role == target.role and not is_specific(found.concept):
            found = found._replace(concept=target.concept,
                                   evidence=evidence)
            break

    if found is not None:
        refusal = column_refusal(profile)
        if refusal:
            return Decision(column, False, "", f"the values say {refusal}")
        return found

    if clean_label:
        return Decision(column, False, "",
                        "neither the name nor the label says it is a "
                        "sampling or identification variable")
    return Decision(column, False, "",
                    "the name does not say it is a sampling or "
                    "identification variable, and there is no label to read")


def split_columns(columns, purpose: str = PRIMARY_KEY,
                  dataset_role: str = OBSERVATIONAL
                  ) -> tuple[list[Decision], list[Decision]]:
    """(the columns a key may use, the columns it may not).

    ``columns`` is a sequence of ``(name, label)`` pairs, or of names.
    The values are not read here; ``key_tools.split_dataset`` reads them.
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
    job or activity. The roles this module reads never reach a job or an
    activity, so the answer here is one of the first two. The agent may
    still submit job or activity for a file it can name, and the caller
    checks the word against ``LEVELS``.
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
                 "industry, occupation, marital status and migration. An "
                 "amount of money, a rate and a characteristic of the "
                 "dwelling are refused too, whatever the column name says, "
                 "and so is a number column with fractional values. A "
                 "column that neither its name nor its label explains is "
                 "refused too.")
    lines.append("")
    lines.append("An industry, occupation or education code never identifies "
                 "a person. It may key the rows of a lookup table of its own "
                 "kind, and it may join a survey file to that lookup.")
    return "\n".join(lines)
