"""The invented fixtures of the plain writer tests (2026-10-28, readable code).

Owner, 2026-10-26: "let's also figure out a way to handle the to have like a
readable code, because that's really annoying to have all the temp var in
there". The plain form writes `gen` and `replace ... if` lines on the GLD
names, with no tempvar. This file holds two lists of cases:

- READABLE: the blocks that a readable writer of today writes (the lstatus
  routes, the category routes, the number routes and the GEO blocks). The
  golden plain-writer-readable.json holds their bytes at bd45face, before
  template_adapter.py changed. The plain writer must keep each byte.
- PLAIN: one or more cases of each kind of the plain form: the fixed value,
  the copy, the retained column, the recode (also the recode that keeps the
  other codes), the code maps (the crosswalk and the band imputation) and
  the expression.
- FALLBACK: the blocks that keep the compiled form with the flag line.

Every survey, column, code, label and value here is invented. No model call
and no network call happen.
"""
from __future__ import annotations

import contextlib
import copy
from pathlib import Path
import sys
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import geo_fixtures as geo  # noqa: E402
import number_route_fixtures as nf  # noqa: E402
import route_fixtures as rf  # noqa: E402
import template_adapter  # noqa: E402
from test_household_fill import with_fill  # noqa: E402
from test_schema_catalog import (  # noqa: E402
    base, industry_original, lstatus_routing, source,
)
from test_template_adapter import alternate_forms_proposal  # noqa: E402
from test_variable_executor import (  # noqa: E402
    TYPES as GEO_TYPES, copy_proposal, fixed_proposal, name_recode,
)

GOLDEN = HERE / "golden" / "plain-writer-readable.json"
LSTATUS_TYPES = {"q1": "numeric", "q2": "numeric", "form": "numeric"}


def lstatus_with_rest():
    """The lstatus routes of the Stata smoke test: route 1, then all rows."""
    proposal = lstatus_routing()
    rest = copy.deepcopy(proposal["construction"]["routes"][0])
    rest["when"] = {"always": True}
    rest["questionnaire_when"] = {"always": True}
    rest["assign"]["value"] = 3
    proposal["construction"]["routes"].append(rest)
    return proposal


def lstatus_with_scope():
    """The lstatus routes with the universe q2 in (1, 2)."""
    proposal = lstatus_with_rest()
    proposal["scope"]["applies_if"] = {
        "input": {"source_id": "q2"}, "operator": "in", "value": [1, 2]}
    return proposal


def geo_declared_copy():
    proposal = copy_proposal()
    proposal["sources"][0]["missing_codes"] = [99]
    return proposal


def geo_declared_recode():
    proposal = geo.subnatid1_recode(("1 - Alpha", "2 - Beta", "3 - Gamma"))
    proposal["sources"][0]["missing_codes"] = [99]
    return proposal


def survey_readable():
    """The GEO tests add survey to the readable variables, so a fixed value
    runs the readable line."""
    return mock.patch.object(template_adapter, "_SECTION_READABLE",
                             template_adapter._SECTION_READABLE | {"survey"})


FILL_TYPES = {**GEO_TYPES, "hhid": "numeric", "hhtext": "string"}

# (name, proposal builder, column types, a context manager builder or None)
READABLE = [
    ("lstatus routes with a last route of all rows", lstatus_with_rest,
     LSTATUS_TYPES, None),
    ("lstatus routes with a universe", lstatus_with_scope, LSTATUS_TYPES, None),
    ("lstatus routes of two questionnaire forms", alternate_forms_proposal,
     LSTATUS_TYPES, None),
    ("educat7 routes", lambda: rf.educat7_routes(), rf.TYPES, None),
    ("educat7 routes with a universe",
     lambda: rf.educat7_routes(
         scope={"input": {"source_id": "age"}, "operator": "ge", "value": 6},
         sources=("e1", "e2", "e3", "age")), rf.TYPES, None),
    ("marital routes over text columns", rf.marital_text_routes, rf.TYPES, None),
    ("school routes with a universe", rf.school_universe_routes, rf.TYPES, None),
    ("firmsize_l number routes", lambda: nf.firm_routes("firmsize_l"),
     nf.TYPES, None),
    ("firmsize_u number routes with a universe",
     lambda: nf.firm_routes("firmsize_u", scope=nf.EMPLOYED), nf.TYPES, None),
    ("wage number routes", lambda: nf.wage_routes(), nf.TYPES, None),
    ("subnatid1 recode to text",
     lambda: geo.subnatid1_recode(("1 - Alpha", "2 - Beta", "3 - Gamma")),
     GEO_TYPES, None),
    ("urban recode", geo.urban_recode, GEO_TYPES, None),
    ("subnatid1 lossless_string copy", copy_proposal, GEO_TYPES, None),
    ("subnatid1 identity copy of a text column",
     lambda: copy_proposal(column="Region_name", conversion="identity"),
     GEO_TYPES, None),
    ("subnatid1 recode of a text column", name_recode, GEO_TYPES, None),
    ("subnatid1 copy with a declared missing code", geo_declared_copy,
     GEO_TYPES, None),
    ("subnatid1 recode with a declared missing code", geo_declared_recode,
     GEO_TYPES, None),
    ("survey fixed value", fixed_proposal, GEO_TYPES, survey_readable),
    ("urban recode with a household fill",
     lambda: with_fill(geo.urban_recode()), FILL_TYPES, None),
    ("subnatid1 copy with a household fill of two keys",
     lambda: with_fill(copy_proposal(column="Region_name", conversion="identity"),
                       ("hhid", "hhtext")), FILL_TYPES, None),
]


def readable_context(builder):
    return builder() if builder is not None else contextlib.nullcontext()


# ---------------------------------------------------------------------------
# the plain cases
# ---------------------------------------------------------------------------


def gld_base(variable):
    """base() with the domain that the output schema of age needs."""
    proposal = base(variable)
    if variable == "age":
        proposal["domain"] = {"source_form": "exact_age_years", "unit": "years",
                              "preferred_sources_unavailable": []}
    return proposal


def copy_of(variable, column, *, conversion="identity", codes=(),
            scope=None, extra=()):
    """A direct copy of one invented column, with declared missing codes and
    a universe."""
    proposal = gld_base(variable)
    proposal["sources"] = [{"id": column, "kind": "raw_answer",
                            "missing_codes": list(codes)},
                           *(source(name) for name in extra)]
    if scope is not None:
        proposal["scope"]["applies_if"] = scope
    proposal["construction"] = {
        "strategy": "direct_copy", "source_id": column,
        "conversion": conversion, "evidence_refs": ["e1"],
        "explanation": "Copy the invented column."}
    return proposal


def retained(variable, *, codes=(), scope=None, extra=(), preserve=None):
    """The assembled GLD column kept as it is."""
    proposal = gld_base(variable)
    proposal["sources"] = [{"id": variable, "kind": "provided_classification",
                            "missing_codes": list(codes)},
                           *(source(name) for name in extra)]
    if scope is not None:
        proposal["scope"]["applies_if"] = scope
    proposal["construction"] = {
        "strategy": "verified_gld_variable_retained", "source_id": variable,
        "alignment": {name: {"evidence_refs": ["e1"], "finding": "Aligned."}
                      for name in ("definition", "universe",
                                   "reference_period", "codes_and_units")},
        "evidence_refs": ["e1"], "explanation": "The invented column is aligned."}
    if preserve is not None:
        proposal["preserve_and_compare"] = {
            "provided_source_ids": [variable],
            "preserved_names": [{"source_id": variable, "name": preserve}],
            "comparison": "not_needed", "reason": "Keep the invented column."}
    return proposal


def copy_over(variable, preserve, *, codes=()):
    """A copy of the assembled column with the GLD name. The assembled
    column stays under the preserved name."""
    proposal = copy_of(variable, variable, codes=codes)
    proposal["sources"][0]["kind"] = "provided_classification"
    proposal["preserve_and_compare"] = {
        "provided_source_ids": [variable],
        "preserved_names": [{"source_id": variable, "name": preserve}],
        "comparison": "not_needed", "reason": "Keep the invented column."}
    return proposal


def recode_of(variable, column, rows, *, codes=(), scope=None, extra=(),
              unmapped="missing_and_flag"):
    proposal = base(variable)
    proposal["sources"] = [{"id": column, "kind": "raw_answer",
                            "missing_codes": list(codes)},
                           *(source(name) for name in extra)]
    if scope is not None:
        proposal["scope"]["applies_if"] = scope
    proposal["construction"] = {
        "strategy": "recode_or_standardize", "source_id": column,
        "mapping": [{"source_codes": list(found), "target": target,
                     "evidence_refs": ["e1"]} for found, target in rows],
        "unmapped": unmapped, "evidence_refs": ["e1"],
        "explanation": "Map the invented codes."}
    return proposal


def text_recode_keep():
    """industry_orig from a number column: code 1 gives "0111", and every
    other code keeps its value as text. 99 is a declared missing code."""
    proposal = industry_original()
    proposal["sources"] = [{"id": "raw_value", "kind": "raw_answer",
                            "missing_codes": [99]}]
    proposal["construction"] = {
        "strategy": "recode_or_standardize", "source_id": "raw_value",
        "mapping": [{"source_codes": [1], "target": "0111", "evidence_refs": ["e1"]}],
        "unmapped": "preserve_nonmissing_source", "evidence_refs": ["e1"],
        "explanation": "Invented recode that keeps the other codes."}
    return proposal


def joined_key(*, codes=(), scope=None, extra=()):
    """hhid joins the invented text columns left and right with "-" (the
    expression form of the calculation). "NA" can be a declared missing
    code of left."""
    proposal = base("hhid")
    proposal["sources"] = [{"id": "left", "kind": "raw_answer",
                            "missing_codes": list(codes)}, source("right"),
                           *(source(name) for name in extra)]
    if scope is not None:
        proposal["scope"]["applies_if"] = scope
    proposal["construction"] = {
        "strategy": "calculation_or_derivation",
        "expression": {"operator": "concatenate", "arguments": [
            {"input": {"source_id": "left"}}, {"input": {"source_id": "right"}}],
            "parameters": [{"name": "separator", "value": "-"}]},
        "input_units": [{"input": {"source_id": name}, "unit_or_format": "text"}
                        for name in ("left", "right")],
        "evidence_refs": ["e1"], "explanation": "Join invented text keys."}
    return proposal


def crosswalk_case(*, scope=None, extra=()):
    """industrycat_isic by a crosswalk of invented rows (the fixture of
    test_crosswalk_requires_rows_and_validates_target_values)."""
    from test_schema_catalog import classification  # noqa: PLC0415
    proposal = classification("industrycat_isic")
    proposal["construction"] = {
        "strategy": "classification_crosswalk", "source_id": "raw_value",
        "crosswalk_reference": "approved:crosswalk",
        "source_classification": "national", "target_classification": "isic_4",
        "mapping_direction": "source_to_target",
        "ambiguous_matches": "flag_for_review", "unmatched": "missing_and_flag",
        "evidence_refs": ["e1"], "explanation": "Approved one-to-one crosswalk."}
    proposal["domain"]["crosswalk"] = {"availability": "available",
                                       "reference": "approved:crosswalk",
                                       "reason": "Official."}
    proposal["domain"]["source_selection"]["candidates"][0]["transformation"] = \
        "documented_crosswalk"
    proposal["sources"] += [source(name) for name in extra]
    if scope is not None:
        proposal["scope"]["applies_if"] = scope
    return proposal


CROSSWALKS = {"approved:crosswalk": [
    {"source_codes": ["health"], "target": "8610"},
    {"source_codes": ["farm", "crops"], "target": "0111"}]}

WORKED = {"input": {"source_id": "worked"}, "operator": "eq", "value": 1}
FORM_BLANK = {"input": {"source_id": "form"}, "operator": "eq", "value": ""}
FORM_ONE_TWO = {"input": {"source_id": "form"}, "operator": "in", "value": [1, 2]}
WORKED_OR_SEEK = {"any": [WORKED, {"input": {"source_id": "seek"}, "operator": "eq",
                                   "value": 1}]}


def fixed_value(variable, value, *, scope=None, extra=()):
    from run_fixtures import fixed_value as fixed  # noqa: PLC0415
    proposal = fixed(variable, value)
    proposal["sources"] = [source(name) for name in extra]
    if scope is not None:
        proposal["scope"]["applies_if"] = scope
    return proposal


def age_exact_numeric():
    """The age copy of a text column with the conversion lossless_numeric."""
    from test_schema_catalog import age_exact  # noqa: PLC0415
    proposal = age_exact()
    proposal["construction"]["conversion"] = "lossless_numeric"
    return proposal


def mockup_hours():
    import test_whole_run_b2 as b2  # noqa: PLC0415
    return b2.hours({})


def mockup_education():
    import test_whole_run_b2 as b2  # noqa: PLC0415
    return b2.education({"shared_payload": {"questionnaires": {
        "documents": [{"id": "doc1"}]}}})


def many_codes():
    """educat7 from lev: 14 codes give 1, so the row test is an inlist()."""
    return recode_of("educat7", "lev", [(tuple(range(1, 15)), 1), ((20,), 2)])


def too_many_numbers():
    """A copy whose universe lists 260 numbers. The plain test passes the
    limit of 250 numbers of _check_limits, so the block keeps the compiled
    form with the flag. The compiled form stays inside the 300 numbers of
    Stata."""
    return copy_of("whours", "hours", extra=("form",), scope={
        "input": {"source_id": "form"}, "operator": "in",
        "value": list(range(1, 261))})


def undecided_lstatus():
    """The lstatus routes with an undecided last route: the route writer of
    today refuses them, so the block keeps the compiled form with the flag."""
    from test_template_adapter import todays_form  # noqa: PLC0415
    return todays_form(lstatus_routing())


NUMBER = {"hours": "numeric", "worked": "numeric", "seek": "numeric",
          "form": "numeric", "raw_value": "numeric", "age": "numeric",
          "lev": "numeric", "EduLevel": "numeric", "Hours": "numeric"}
TEXT = {"raw_value": "string", "form": "string", "left": "string",
        "right": "string"}

# (name, proposal builder, column types, other render arguments)
PLAIN = [
    ("fixed text value", lambda: fixed_value("survname", "LFS"), {}, {}),
    ("fixed number value", lambda: fixed_value("year", 2024), {}, {}),
    ("fixed number value with a universe",
     lambda: fixed_value("year", 2024, scope=WORKED, extra=("worked",)),
     NUMBER, {}),
    ("copy of a number column", lambda: copy_of("whours", "hours"), NUMBER, {}),
    ("copy with a declared missing code and a universe",
     lambda: copy_of("whours", "hours", codes=[99], scope=WORKED, extra=("worked",)),
     NUMBER, {}),
    ("copy with a universe of two tests",
     lambda: copy_of("whours", "hours", scope=WORKED_OR_SEEK,
                     extra=("worked", "seek")), NUMBER, {}),
    ("copy with a universe on a blank text",
     lambda: copy_of("whours", "hours", scope=FORM_BLANK, extra=("form",)),
     {"hours": "numeric", "form": "string"}, {}),
    ("copy with no trusted column type", lambda: copy_of("whours", "hours"), {}, {}),
    ("copy of a text column to a number",
     age_exact_numeric, {"raw_value": "string"}, {}),
    ("copy of a number column to a text",
     lambda: copy_of("hhid", "raw_value", conversion="lossless_string",
                     scope=WORKED, extra=("worked",)), NUMBER, {}),
    ("copy to a text with no trusted column type",
     lambda: copy_of("hhid", "raw_value", conversion="lossless_string"), {}, {}),
    ("retained column with a declared missing code",
     lambda: retained("age", codes=[99]), NUMBER, {}),
    ("retained column with a universe and a preserved name",
     lambda: retained("age", codes=[99], scope=WORKED, extra=("worked",),
                      preserve="age_orig"), NUMBER, {}),
    ("copy of the assembled column with the GLD name",
     lambda: copy_over("age", "age_orig", codes=[99]), NUMBER, {}),
    ("recode of the mockup (educat7 from EduLevel)", mockup_education, NUMBER, {}),
    ("recode with a declared missing code and a universe",
     lambda: recode_of("male", "raw_value", [((1,), 1), ((2, 9), 0)], codes=[9],
                       scope=FORM_ONE_TWO, extra=("form",)), NUMBER, {}),
    ("recode with an inlist row", many_codes, NUMBER, {}),
    ("recode to a text that keeps the other codes", text_recode_keep, NUMBER, {}),
    ("crosswalk of text codes", crosswalk_case, TEXT, {"crosswalks": CROSSWALKS}),
    ("crosswalk with a universe",
     lambda: crosswalk_case(scope=WORKED, extra=("worked",)),
     {**TEXT, "worked": "numeric"}, {"crosswalks": CROSSWALKS}),
    ("band imputation of text bands", lambda: _age_bands(), TEXT, {}),
    ("band imputation of number bands", lambda: _wage_brackets(), NUMBER, {}),
    ("expression that joins two text columns", joined_key, TEXT, {}),
    ("expression with a declared missing code and a universe",
     lambda: joined_key(codes=["NA"], scope=WORKED, extra=("worked",)),
     {**TEXT, "worked": "numeric"}, {}),
    ("copy of the mockup (whours from Hours)", mockup_hours, {}, {}),
    # The fixtures of the goldens notes-none-*.do (test_person_marks.py).
    ("the fixed value of the note goldens", lambda: _adapter_fixture("constant"),
     {}, {}),
    ("the copy of the note goldens", lambda: _catalog_fixture("age_exact"),
     {"raw_value": "numeric"}, {}),
    ("the recode of the note goldens", lambda: _adapter_fixture("recode"),
     {"raw_value": "numeric"}, {}),
]


def _adapter_fixture(name):
    import test_template_adapter  # noqa: PLC0415
    return getattr(test_template_adapter, name)()


def _catalog_fixture(name):
    import test_schema_catalog  # noqa: PLC0415
    return getattr(test_schema_catalog, name)()

# (name, proposal builder, column types, other render arguments, flag words)
# CHANGED (2026-10-28, readable export): the flag words read like a comment of
# a GLD harmonizer, with no final period. They were "too many numbers in one
# test." and "a test has an undecided part."
FALLBACK = [
    ("a universe with too many numbers", too_many_numbers, NUMBER, {},
     "more than 250 numbers in one condition"),
    ("lstatus routes with an undecided route", undecided_lstatus,
     {"q1": "numeric", "q2": "numeric"}, {}, "a condition has an undecided part"),
]


def _age_bands():
    from test_schema_catalog import age_bands  # noqa: PLC0415
    return age_bands()


def _wage_brackets():
    from test_schema_catalog import wage_brackets  # noqa: PLC0415
    return wage_brackets()


# ---------------------------------------------------------------------------
# the plain cases of the second step (2026-10-28, readable code)
# ---------------------------------------------------------------------------
#
# Added (2026-10-28, readable code). The second step gives the plain form to
# the 13 operations of schema_catalog.OPERATIONS, to a household fill
# outside the GEO blocks and to the head rule of relationharm. PLAIN_2 holds
# one or more cases of each kind. The golden plain-writer-today-2.json holds
# the block of today of each case, written at 24da5783 before
# template_adapter.py changed. The golden plain-writer-plain-2.json holds the
# plain block. Every column, code and value here is invented.


def with_scope(proposal, scope, *extra):
    """The proposal with the universe ``scope`` on the invented columns
    ``extra``."""
    proposal = copy.deepcopy(proposal)
    known = {item["id"] for item in proposal["sources"]}
    proposal["sources"] += [source(name) for name in extra if name not in known]
    proposal["scope"]["applies_if"] = scope
    return proposal


def with_codes(proposal, *codes):
    """The proposal with the declared missing codes ``codes`` on its first
    source."""
    proposal = copy.deepcopy(proposal)
    proposal["sources"][0]["missing_codes"] = list(codes)
    return proposal


def date_year():
    from test_constructions import date_proposal  # noqa: PLC0415
    return with_scope(with_codes(date_proposal(), 99), WORKED, "worked")


def date_month():
    from test_constructions import date_proposal  # noqa: PLC0415
    return date_proposal("int_month", "date_month", "IntTime")


def two_digits():
    from test_constructions import pad_proposal  # noqa: PLC0415
    return with_codes(pad_proposal(), 99)


def full_detail():
    from test_pad_full import full_proposal  # noqa: PLC0415
    return with_scope(with_codes(full_proposal("occup_isco"), "99"), WORKED, "worked")


def joined_parts():
    from test_constructions import join_proposal  # noqa: PLC0415
    return join_proposal()


def joined_with_scope():
    from test_constructions import join_proposal  # noqa: PLC0415
    return with_scope(join_proposal("pid", (("DiaryID", "household", 4),
                                            ("MemberNo", "person line", 2))),
                      WORKED, "worked")


def isic_group(version="isic_4", scope=None):
    from test_constructions import derived_proposal  # noqa: PLC0415
    proposal = derived_proposal("industrycat10", version)
    return with_scope(proposal, scope, "worked") if scope else proposal


def isco_group():
    from test_constructions import derived_proposal  # noqa: PLC0415
    return derived_proposal("occup", "isco_2008")


def periods():
    from test_weight_rule import period_proposal  # noqa: PLC0415
    return with_codes(period_proposal(), -99)


def bands():
    from test_band_midpoint import band_proposal  # noqa: PLC0415
    return with_codes(band_proposal(), 9)


def table_crosswalk():
    from test_crosswalk import crosswalk_proposal  # noqa: PLC0415
    return crosswalk_proposal("occup_isco", "isco88_isco08", missing=["9999"])


def household_count():
    from test_hsize_count import count_proposal  # noqa: PLC0415
    return count_proposal()


def household_count_with_scope():
    return with_scope(household_count(), WORKED, "worked")


def youngest_number():
    from test_minimum_ages import from_data  # noqa: PLC0415
    return from_data("minlaborage", "q1", missing=[9])


def youngest_text():
    from test_minimum_ages import from_data  # noqa: PLC0415
    return from_data("ed_mod_age", "t1", missing=["X"])


# The invented formula of the arithmetic cases: h1 x h2 + h3, where h1 and h2
# have the rule blank and h3 the rule zero. 99 is a declared missing code of
# h2.
FORMULA = {"add": [{"multiply": [
    {"source_id": "h1", "unit": "hours per day", "if_blank": "blank"},
    {"source_id": "h2", "unit": "days per week", "if_blank": "blank"}]},
    {"source_id": "h3", "unit": "hours", "if_blank": "zero"}]}
# The invented formula of a minimum: the smaller of h1 and 60.
SMALLER = {"minimum": [{"source_id": "h1", "unit": "hours", "if_blank": "blank"},
                       {"number": 60}]}


def arithmetic(formula=None, scope=None):
    from test_arithmetic import arithmetic_proposal  # noqa: PLC0415
    proposal = arithmetic_proposal("whours", FORMULA if formula is None else formula,
                                   {"h2": [99]})
    return with_scope(proposal, scope, "worked") if scope else proposal


def scoped_fill():
    """urban with a household fill and the universe Age >= 15 (the case of
    test_geo_stata_parity)."""
    return with_scope(with_fill(geo.urban_recode()),
                      {"input": {"source_id": "Age"}, "operator": "ge", "value": 15},
                      "Age")


def text_fill():
    """subnatid1, a copy of a text column with a household fill of two keys
    and the universe Age >= 15."""
    return with_scope(with_fill(copy_proposal(column="Region_name",
                                              conversion="identity"),
                                ("hhid", "hhtext")),
                      {"input": {"source_id": "Age"}, "operator": "ge", "value": 15},
                      "Age")


def plain_fill():
    """urban with a household fill and no universe."""
    return with_fill(geo.urban_recode())


def relationharm_recode():
    from test_household_head import relationharm_recode as recode  # noqa: PLC0415
    return recode()


def relationharm_scoped():
    return with_scope(relationharm_recode(),
                      {"input": {"source_id": "inhh"}, "operator": "eq", "value": 1},
                      "inhh")


RELATIONSHIP = ((1, "Head"), (2, "Spouse"), (3, "Child"), (4, "Parent"),
                (5, "Other relative"), (6, "Not a relative"))


def relationharm_routes(scope=None):
    """relationharm routes over the invented question R1 (column rel), one
    route for each code, and an optional universe."""
    questions = [rf.question("R1", "What is the relationship to the head?",
                             RELATIONSHIP, page=3)]
    bindings = [rf.binding("R1", "rel", tuple(code for code, _ in RELATIONSHIP))]
    routes = [rf.route(code, label.lower(), rf.test("R1", code))
              for code, label in RELATIONSHIP]
    sources = ("rel", "inhh") if scope else ("rel",)
    return rf.routes_proposal("relationharm", questions, bindings, routes,
                              sources=sources, scope=scope)


INHH = {"input": {"source_id": "inhh"}, "operator": "eq", "value": 1}
HEAD_TYPES = {"rel": "numeric", "inhh": "numeric"}
FILL_SCOPE_TYPES = {**FILL_TYPES, "Age": "numeric"}
DATE_TYPES = {"IntDate": "numeric", "IntTime": "numeric", "worked": "numeric"}
CODE_TYPES = {"raw_value": "numeric", "worked": "numeric"}
TEXT_CODE_TYPES = {"raw_value": "string", "worked": "numeric"}
JOIN_TYPES = {"DiaryID": "numeric", "QuarterNo": "string", "MemberNo": "numeric",
              "worked": "numeric"}
WEIGHT_TYPES = {"wgt": "numeric", "quarter": "string"}
HOURS_TYPES = {"h1": "numeric", "h2": "numeric", "h3": "numeric", "worked": "numeric"}
# The detailed GLD column of a derived case is no column of the assembly.
DERIVED = {"available_columns": {"worked"}}
NO_COLUMNS = {"available_columns": set()}

# (name, proposal builder, column types, other render arguments)
PLAIN_2 = [
    ("the year of a date with a declared missing code and a universe", date_year,
     DATE_TYPES, {}),
    ("the month of a date", date_month, DATE_TYPES, {}),
    ("two digits of a number code with a declared missing code", two_digits,
     CODE_TYPES, {}),
    ("the full code of a text with a declared missing code and a universe",
     full_detail, TEXT_CODE_TYPES, {}),
    ("hhid joins a number part and a text part", joined_parts, JOIN_TYPES, {}),
    ("pid joins two number parts with a universe", joined_with_scope, JOIN_TYPES, {}),
    ("industrycat10 of ISIC Rev. 4", isic_group, {}, DERIVED),
    ("industrycat10 of ISIC Rev. 3.1 with a universe",
     lambda: isic_group("isic_3.1", WORKED), {"worked": "numeric"}, DERIVED),
    ("industrycat10 of ISIC Rev. 2", lambda: isic_group("isic_2"), {}, DERIVED),
    ("occup of the ISCO major groups", isco_group, {}, DERIVED),
    ("weight divided by the periods", periods, WEIGHT_TYPES, {}),
    ("wage from earnings bands", bands, {"wband": "numeric"}, {}),
    ("occup_isco through a bundled table", table_crosswalk,
     {"raw_value": "string"}, {}),
    ("hsize, the people of each approved hhid", household_count, {}, NO_COLUMNS),
    ("hsize with a universe", household_count_with_scope, {"worked": "numeric"}, {}),
    ("minlaborage from the data of a number", youngest_number, {"q1": "numeric"}, {}),
    ("ed_mod_age from the data of a text", youngest_text, {"t1": "string"}, {}),
    ("whours from a formula with a declared missing code", arithmetic,
     HOURS_TYPES, {}),
    ("whours from a minimum with a universe", lambda: arithmetic(SMALLER, WORKED),
     HOURS_TYPES, {}),
    ("urban with a household fill and a universe", scoped_fill,
     FILL_SCOPE_TYPES, {}),
    ("subnatid1 copy of a text with a fill of two keys and a universe", text_fill,
     FILL_SCOPE_TYPES, {}),
    ("urban with a household fill and a helper name in the assembly", plain_fill,
     FILL_TYPES, {"available_columns": {"Urban_Rural", "hhid", "_hh_row"}}),
    ("relationharm recode with the head rule", relationharm_recode, HEAD_TYPES, {}),
    ("relationharm recode with a universe and the head rule", relationharm_scoped,
     HEAD_TYPES, {}),
    ("relationharm routes with the head rule", relationharm_routes, HEAD_TYPES, {}),
    ("relationharm routes with a universe and the head rule",
     lambda: relationharm_routes(INHH), HEAD_TYPES, {}),
]
