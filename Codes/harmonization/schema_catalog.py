"""Build standalone proposal schemas from pinned GLD guidance and reviewed policies.

This module generates/validates proposal documents; it is not an execution engine.
The contract constrains each variable and retains its semantic guidance. The
output schema compiles those constraints with a strategy-specific proposal shape.
JSON Schema cannot establish the truth of citations or calculate derived values.
"""
from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import json
from pathlib import Path, PurePath
import re
import subprocess
from typing import NamedTuple

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / 'Environment Prepping' / 'GLD Schema'
DRAFT = 'http://json-schema.org/draft-07/schema#'
STRATEGIES = (
    'verified_gld_variable_retained', 'direct_copy', 'recode_or_standardize',
    'multi_question_construction', 'calculation_or_derivation', 'imputation',
    'classification_crosswalk', 'fixed_value_or_metadata',
)
PROPOSAL_SCHEMA_VERSION = '3.4'


# CHANGED (2026-10-01, B2 new constructions): the closed set of operations
# (decision E1 of the B2 spec). An operation is a named construction shape.
# Code runs it in Python (constructions.py) and in Stata
# (constructions.stata_lines). The model only picks one and fills its
# fields; it never writes code. Domain-specific operations use a strategy
# allowed by their variable policy; shared arithmetic adds its calculation
# strategy to every numeric target. A code-only operation is built by code
# (hhid, pid and the two derivations of S7). The fill does not show it, and
# a model proposal that uses it gets the unresolved card.
# CHANGED (2026-11-12, section 10): the second-job variables of the agent
# Secondary activity, each with its primary counterpart. A second-job
# variable takes every rule of its counterpart: the strategies, the
# operations, the routes and the checks. Owner, 2026-11-12: "I want another
# find and fill a section after wage for secondary activity" and "you're
# reusing the same logic from the primary counterpart". He approved these
# pairs the same day: "Yes, the pairs are correct."
SECOND_JOB = {
    'empstat_2': 'empstat',
    'ocusec_2': 'ocusec',
    'whours_2': 'whours',
    'industry_orig_2': 'industry_orig',
    'industrycat_isic_2': 'industrycat_isic',
    'industrycat10_2': 'industrycat10',
    'occup_orig_2': 'occup_orig',
    'occup_isco_2': 'occup_isco',
    'occup_2': 'occup',
    'wage_no_compen_2': 'wage_no_compen',
    'unitwage_2': 'unitwage',
}


def primary_of(variable):
    """The primary counterpart of a second-job variable, or the variable
    itself. Added (2026-11-12, section 10)."""
    return SECOND_JOB.get(variable, variable)


def second_job_name(variable, name):
    """``name`` for the job of ``variable``: the second-job counterpart of
    a primary name when ``variable`` is a second-job variable, else the
    name. For example the pair of wage_no_compen_2 is unitwage_2. Added
    (2026-11-12, section 10)."""
    if variable not in SECOND_JOB:
        return name
    return next((second for second, primary in SECOND_JOB.items()
                 if primary == name), name)


class Operation(NamedTuple):
    """One operation; shared capabilities use operation_supports for scope."""
    name: str
    strategy: str
    variables: tuple
    code_only: bool
    # Added (2026-11-14, flag and do not block): True when the operation runs
    # only as a change that the person directs in the card talk. The fill
    # list and the policy menus leave it out.
    directed_only: bool = False


OPERATIONS = {
    'date_year': Operation('date_year', 'calculation_or_derivation',
                           ('int_year',), False),
    'date_month': Operation('date_month', 'calculation_or_derivation',
                            ('int_month',), False),
    'pad_two_digit': Operation('pad_two_digit', 'recode_or_standardize',
                               ('industrycat_isic', 'occup_isco',
                                'industrycat_isic_2', 'occup_isco_2'), False),
    # CHANGED (2026-10-01, B3, R1): the full-detail rule. Owner: "Yes, they
    # should keep to 4 digits, if only the 0 is missing in the beginning,
    # and everything matches then lets keep it to four digits."
    'pad_full': Operation('pad_full', 'recode_or_standardize',
                          ('industrycat_isic', 'occup_isco',
                           'industrycat_isic_2', 'occup_isco_2'), False),
    'concatenate_padded': Operation('concatenate_padded', 'calculation_or_derivation',
                                    ('hhid', 'pid'), True),
    # Added (2026-11-14, flag and do not block): the text join of the
    # original-code variables. Owner, 2026-11-13: "The card agent should have
    # a lot of capabilities". The policies do not list it, so it runs only
    # when the person directs it, and the card flags it.
    'join_text': Operation('join_text', 'calculation_or_derivation',
                           ('educat_orig', 'industry_orig', 'occup_orig',
                            'industry_orig_2', 'occup_orig_2'), False,
                           directed_only=True),
    'isic_broad_group': Operation('isic_broad_group', 'calculation_or_derivation',
                                  ('industrycat10', 'industrycat10_2'), True),
    'isco_major_group': Operation('isco_major_group', 'calculation_or_derivation',
                                  ('occup', 'occup_2'), True),
    # CHANGED (2026-10-01, B4b item 16): the weight rule. Owner, 2026-10-01:
    # "a period weight gives weight_q = source and weight = source / k".
    # Code counts k, the periods of the period column in the file.
    'divide_by_periods': Operation('divide_by_periods', 'calculation_or_derivation',
                                   ('weight',), False),
    # CHANGED (2026-10-01, B4b item 17): wage_no_compen from earnings bands.
    # Owner, 2026-10-01: "Ok if no exact amount then lets impute the
    # wage_no_compen using the midpoint, for the top band, just use the
    # minimum". A non-paid worker (approved empstat 2) gets 0.
    'band_midpoint': Operation('band_midpoint', 'imputation',
                               ('wage_no_compen', 'wage_no_compen_2'), False),
    # CHANGED (2026-10-04, build D2b): the crosswalk step. Owner, 2026-10-04:
    # "1 2 6 7 ... I think pretty much they are all important" (item 7 of
    # BUILD-PLAN.md section D: "The crosswalk step (four-digit NACE to
    # ISIC)"). The agent names a bundled table (CROSSWALK_TABLES), and code
    # maps each source code through it. industry_orig and occup_orig keep
    # the original codes by their contract, so they get no crosswalk.
    'crosswalk': Operation('crosswalk', 'classification_crosswalk',
                           ('industrycat_isic', 'occup_isco',
                            'industrycat_isic_2', 'occup_isco_2'), False),
    # CHANGED (2026-10-04, build D2a): hsize, a count per household. Code
    # counts the person records of each approved hhid, with no model call.
    # Owner, 2026-10-04: "1 2 6 7" and "I think pretty much they are all
    # important" (BUILD-PLAN.md section D, item 2: "hsize: a count per
    # household").
    'household_count': Operation('household_count', 'calculation_or_derivation',
                                 ('hsize',), True),
    # CHANGED (2026-10-05, the minimum ages from the data): the module
    # minimum age from the data. Owner, 2026-10-05: "if its not in the
    # quesitonnaire in one go, we just look at the minimum value where the
    # education or labor questona are non missing", and the choice "Use the
    # data minimum". The agent sends an unresolved proposal that names the
    # column of the question. Code then writes this shape, and every row
    # gets the youngest approved age with an answer in that column.
    'data_minimum': Operation('data_minimum', 'fixed_value_or_metadata',
                              ('minlaborage', 'ed_mod_age'), True),
    # Arithmetic is a shared capability of numeric outputs. Its eligibility
    # comes from the target value schema, never a variable-name list. The
    # other operations keep their domain-specific and code-only restrictions.
    'arithmetic': Operation('arithmetic', 'calculation_or_derivation', (), False),
}
# The approved GLD column that the operation data_minimum reads.
DATA_MINIMUM_AGE = 'age'
# CHANGED (2026-10-08, the arithmetic operation): the limits of a formula.
# A number node and the step of round are at most 1e15 in size: every whole
# number up to 1e15 is exact in a double, and the literal 1e308 is a Stata
# missing value.
# CHANGED (2026-10-27, check audit): the caps of 8 terms in one operator, 6
# levels and 24 nodes are gone. They were invented, and they refused a
# formula of the person with 9 terms or 25 nodes. The number bound and the
# zero rules stay. The transport still limits the depth and the size of the
# whole proposal. Owner, 2026-10-26: "Stop being so anal."
ARITHMETIC_NUMBER_BOUND = 1e15
# CHANGED (2026-10-27, check audit): the bounds that Stata itself sets on
# the line of one formula take the place of the invented caps. Stata refuses
# a large expression with r(130) "expression too long", and the Stata form
# of a minimum or a maximum writes each term two times (the blank test and
# min() or max()), so a minimum inside a minimum doubles the line at each
# level. Without a bound, Stata refused the line of a formula with 7 such
# levels. At about 25 levels, the render filled the memory.
# The numbers come from tests on Stata 19.0 MP on 2026-10-27 with invented
# data:
# - One expression costs at most 2400. A column, a number and the missing
#   value . cost 2 each. An operator (+ - * / & | >= != ==), the sign !, a
#   minus sign before a number and floor() cost 1 each. missing() costs 3,
#   and round(), min(), max() and cond() cost 2 each. A parenthesis and the
#   length of a name or of a number cost nothing. An add of 800 columns
#   runs, and an add of 801 columns gets r(130).
# - One expression holds at most 300 distinct numbers. A minus sign is not
#   part of the number, and the missing value . counts as one number.
# - One function takes at most 250 arguments.
# The if condition of the line has its own budget of the same size. A line
# inside these bounds is far shorter than the longest command of Stata
# (645,216 characters in Stata 19.0 MP), so the length needs no test of its
# own. The transport limits the JSON to 100 levels. A level of a form with a
# list of terms takes two JSON levels, so fewer than 50 operators are open
# at one time. That is below the nesting limit of Stata (about 250 open
# operators), and 100 levels are below the recursion limit of Python.
STATA_EXPRESSION_COST = 2400
STATA_EXPRESSION_NUMBERS = 300
STATA_FUNCTION_ARGUMENTS = 250
# The blank rule of one formula column: a blank answer counts as 0 (zero),
# or it gives a blank result (blank). A declared missing code always gives
# a blank result.
BLANK_RULES = ('zero', 'blank')
# The ten node forms of a formula, as the owner chose them ("Ten parts"):
# the operator forms with a list of terms and their term counts (the least
# count and the most count, None for no most count), and the forms with one
# term.
FORMULA_LISTS = {'add': (2, None), 'subtract': (2, 2),
                 'multiply': (2, None), 'divide': (2, 2),
                 'minimum': (2, None), 'maximum': (2, None)}
FORMULA_FORMS = ('column', 'number', *FORMULA_LISTS, 'round', 'floor')


class CrosswalkTable(NamedTuple):
    """One bundled correspondence table of the operation crosswalk: its
    name, the detailed variable that it fills, the source classification in
    words, the GLD version of its target codes, and its publisher."""
    name: str
    variable: str
    source: str
    target: str
    publisher: str


# CHANGED (2026-10-04, build D2b): the bundled tables. The files, their URLs,
# dates and SHA-256 are in Codes/tools/resources/README.md
# (classifications.CROSSWALK_FILES reads them). The tables hold no weights,
# so the one split rule is "unresolved": a source code with two or more
# targets stays missing and counts.
CROSSWALK_TABLES = {
    'nace2_isic4': CrosswalkTable('nace2_isic4', 'industrycat_isic', 'NACE Rev. 2',
                                  'isic_4', 'UNSD'),
    'isic31_isic4': CrosswalkTable('isic31_isic4', 'industrycat_isic', 'ISIC Rev. 3.1',
                                   'isic_4', 'UNSD'),
    'isco88_isco08': CrosswalkTable('isco88_isco08', 'occup_isco', 'ISCO-88',
                                    'isco_2008', 'ILO, as the GLD repository holds it'),
}
CROSSWALK_SPLIT_RULE = 'unresolved'
# The evidence that decides the width of a pad_two_digit code, in the order
# of the B2 spec (S7, "The pad direction"). undecided: no evidence decides.
WIDTH_BASES = ('documented', 'storage_type', 'short_code_pattern', 'code_list',
               'broad_crosstab', 'undecided')
# The width of a pad_full code: the bundled ISIC and ISCO lists hold
# 4-digit codes (B3, R1).
FULL_DETAIL_WIDTH = 4
# The role of one part of hhid and pid. A prep part with the role sampling
# unit, stratum, area type, geography or interview has the role household
# here (B2 plan, decision B2-D26).
KEY_PART_ROLES = ('household', 'period', 'person line')
ISIC_VERSIONS = ('isic_2', 'isic_3', 'isic_3.1', 'isic_4')
# The occup derivation holds for ISCO-88 and ISCO-08 only (decision B2-D11).
ISCO_DERIVED_VERSIONS = ('isco_1988', 'isco_2008')
# CHANGED (2026-10-04, routes for every category variable): the category
# variables. A category variable has a closed list of GLD codes with labels
# in its contract, and its policy allows recode_or_standardize, so a fill
# can recode it. Each one may use the routes of lstatus
# (multi_question_construction). Owner, 2026-10-04: "ok so that should be
# possible with any GLD variable.., to build with several questions" and
# "yes do that". isic_version and isco_version have codes too, but code sets
# them and no fill recodes them. check_category_variables() compares the
# list with the policies and the contracts.
CATEGORY_VARIABLES = (
    'urban', 'male', 'relationharm', 'marital', 'school', 'literacy',
    'educat7', 'lstatus', 'potential_lf', 'underemployment', 'nlfreason',
    'empstat', 'ocusec', 'contract', 'industrycat10', 'occup', 'unitwage',
    # CHANGED (2026-11-12, section 10): the category variables of the second
    # job, in the order of their policies.
    'empstat_2', 'ocusec_2', 'industrycat10_2', 'occup_2', 'unitwage_2',
)
# CHANGED (2026-10-05, the number routes): the variables whose routes give a
# number. A route gives a fixed number in its value (for example a bound of
# a firm-size band) or the value of a named column in its source_id (for
# example the wage amount of the question that applies). Their policies
# allow multi_question_construction, and their GLD value is a number with no
# codes. Owner, 2026-10-05: "we should dadd that fo rall variables taht
# allow multi_question_construction", and the choice "Two steps": the
# category variables in the hotfix (bb2b593), then these three.
# check_number_route_variables() compares the list with the policies and
# the contracts.
# CHANGED (2026-11-12, section 10): wage_no_compen_2, as its counterpart.
NUMBER_ROUTE_VARIABLES = ('firmsize_l', 'firmsize_u', 'wage_no_compen',
                          'wage_no_compen_2')
# CHANGED (2026-10-07, the later list, item g): the number route variable
# whose route may give a blank: firmsize_u, for the open top band of a
# firm-size question (its contract: "Open top intervals have a missing upper
# bound unless a real cap is documented"). firmsize_l gives the lower bound
# of that band, and wage_no_compen gives the lower bound of its open top
# band (B4b item 17), so they keep a number.
BLANK_ROUTE_VARIABLES = ('firmsize_u',)
# The route variables with the route card and the variable executor.
# lstatus keeps its own card and its own executor (the labor-age rule and the
# provided comparison by code).
# CHANGED (2026-10-05, option B): the words "its specialist session" are
# gone, because lstatus is filled in the LS fill now (CHAIN_VARIABLES).
# CHANGED (2026-10-05, the number routes): the number route variables too.
# They share the route walk, the route card and the variable executor.
ROUTE_VARIABLES = tuple(name for name in CATEGORY_VARIABLES
                        if name != 'lstatus') + NUMBER_ROUTE_VARIABLES
# CHANGED (2026-10-05, option B): the variables whose routes take a chain
# source and data steps, and whose find classifies first: every category
# variable, lstatus included. The lstatus review (2026-10-04), option B:
# "move lstatus onto the normal LS fill with the coming routes". The owner,
# 2026-10-05: "yes, we have to make that fix, add that... but please push
# the whole thing". A fill may give each of them routes
# (section_session.route_variables).
# CHANGED (2026-10-05, the number routes): the number route variables too, so
# the fill lists the routes for them, the classify-first rule and the chain
# from the data apply to them, and their routes run.
CHAIN_VARIABLES = CATEGORY_VARIABLES + NUMBER_ROUTE_VARIABLES
STRUCTURED_ROUTE_VARIABLES = frozenset({
    'ed_mod_age', 'school', 'literacy', 'educat7', 'educat_orig',
    'lstatus', 'wage_no_compen', 'unitwage',
    'wage_no_compen_2', 'unitwage_2',
})
# CHANGED (2026-10-04, routes for every category variable): the variables
# whose conditions may read a question (the input question_id): the
# structured route variables and every category variable. The questionnaire
# requirement of a task still follows STRUCTURED_ROUTE_VARIABLES, so a
# recode of urban needs no questionnaire evidence, as before.
# CHANGED (2026-10-05, the number routes): every variable of CHAIN_VARIABLES,
# so the routes of firmsize_l and firmsize_u may read a question too.
QUESTION_INPUT_VARIABLES = STRUCTURED_ROUTE_VARIABLES | frozenset(CHAIN_VARIABLES)
# Compatibility for callers built before questionnaire evidence became part of
# every proposal.  This set now identifies the variables whose construction may
# execute conditions over questionnaire questions, rather than all variables
# that may cite questionnaire evidence.
QUESTIONNAIRE_VARIABLES = STRUCTURED_ROUTE_VARIABLES
TEXT = {'type': 'string', 'minLength': 1}
SCALAR = {'type': ['string', 'number', 'boolean', 'null']}
SHA256 = {'type': 'string', 'pattern': '^[0-9a-f]{64}$'}


class ProposalReferenceError(ValueError):
    """A reference fault with the exact proposal locations to repair.

    ``locations`` holds JSON pointers. A pointer holds array indexes and
    schema property names only, so it never copies a model-written value.
    The message is fixed text plus ids in their short safe form (shown_ids).
    """

    def __init__(self, message, locations=(), messages=None):
        super().__init__(message)
        self.locations = tuple(locations)
        # CHANGED (2026-10-27, check audit): the message of each fault, and
        # their number in ``count``. A repair that fixes one of them leaves
        # a lower count.
        self.messages = tuple(messages) if messages else (message,)
        self.count = len(self.messages)

    @staticmethod
    def joined(messages):
        """One message for the fault messages: the message itself for one
        fault, else "N faults: " and the messages, separated by "; ".
        Added (2026-10-27, check audit)."""
        messages = list(messages)
        if len(messages) == 1:
            return messages[0]
        return f'{len(messages)} faults: ' + '; '.join(messages)

    @classmethod
    def of_faults(cls, faults):
        """One error for the faults of one proposal, each a pair of a
        message and its locations, in the order that the checks found them.
        A fault that comes twice counts once. Added (2026-10-27, check
        audit)."""
        unique = list(dict.fromkeys((message, tuple(locations))
                                    for message, locations in faults))
        locations = list(dict.fromkeys(location for _message, found in unique
                                       for location in found))
        messages = [message for message, _found in unique]
        return cls(cls.joined(messages), locations, messages)


def _json_pointer(path):
    return '/' + '/'.join(str(part).replace('~', '~0').replace('/', '~1')
                          for part in path)


def catalog_scopes():
    """Return the deterministic, disjoint 75-variable catalog scopes.

    CHANGED (2026-11-12, section 10): 75 variables. It was 73.
    wage_no_compen_2 and unitwage_2 enter the catalog as active variables."""
    policies = json.loads((ROOT / 'schema-policies.json').read_text())
    sources = json.loads((ROOT / 'schema-sources.json').read_text())
    scopes = {
        'active': tuple(sorted(policies)),
        'automatic': tuple(sorted(
            sources['excluded_downstream_variables']['closed_automatic_derivatives'])),
        'deferred': tuple(sorted(sources['deferred_variables'])),
    }
    sets = {name: set(values) for name, values in scopes.items()}
    overlaps = {
        f'{left}/{right}': sorted(sets[left] & sets[right])
        for index, left in enumerate(scopes)
        for right in tuple(scopes)[index + 1:]
        if sets[left] & sets[right]
    }
    if overlaps:
        raise ValueError(f'Catalog scopes overlap: {overlaps}')
    if sum(map(len, sets.values())) != 75:
        raise ValueError('Catalog scopes must contain exactly 75 variables')
    return scopes


def section_variables(section):
    """Return the active variables of one GLD section, in catalog order.

    CHANGED (2026-09-30, GEO section run): a variable belongs to the section
    whose code its contract names in ``x-gld.module`` (``MOD-GEO`` for GEO).
    The order is the order of ``catalog_scopes()['active']``.
    """
    module = 'MOD-' + str(section).upper()
    found = []
    for variable in catalog_scopes()['active']:
        path = ROOT / 'contract schema' / f'contract_{variable}.json'
        if not path.is_file():
            continue
        contract = json.loads(path.read_text())
        if (contract.get('x-gld') or {}).get('module') == module:
            found.append(variable)
    return tuple(found)


# CHANGED (2026-09-30, B1 run loop): the agent table replaces the module
# rule of section_variables() for the run. The owner set the agents and their
# order in BUILD-PLAN.md section 3 (2026-09-30), and he approved this table
# in the B1 spec: "we need a separate agent for isic-version and isic,
# industrycat... and the isco-version and isco, occupisco, all the
# occupations" and "wage_no_compen and unitwage should be last... and be
# separate. lets call it wage agent." section_variables() stays for the GEO
# tests.
class Agent(NamedTuple):
    """One agent of the harmonization run.

    ``variables`` holds the variables in card order.

    CHANGED (2026-10-05, option B): ``extract_find`` is True for the agent
    whose find code builds from the questionnaire read (LS), when the survey
    has a document. It was ``route``, the one variable on its own route path
    (lstatus for LS). lstatus is filled in the LS fill now, as every
    variable is filled in the fill of its agent.
    """
    code: str
    name: str
    page_name: str
    variables: tuple
    extract_find: bool = False


# CHANGED (2026-10-01, B2 new constructions): SUR holds the eight variables
# that code builds, before its six model variables (B2 plan, section 3.1,
# decision B2-D30). The constants card comes first, then the keys card. Owner,
# BUILD-PLAN.md section 3: "Code: harmonization, countrycode, year, survname,
# vermast, veralt, hhid, pid. Model: wave, int_year, int_month, weight,
# weight_q, survey".
AGENTS = (
    Agent('SUR', 'Survey', 'SUR',
          ('harmonization', 'countrycode', 'year', 'survname', 'vermast',
           'veralt', 'hhid', 'pid', 'wave', 'int_year', 'int_month', 'weight',
           'weight_q', 'survey')),
    # CHANGED (2026-10-04, build D2a): hsize joins DEM after age, as in the
    # table of BUILD-PLAN.md section 3 ("DEM | age, hsize, male, marital,
    # relationcs, relationharm"). Code counts it from the approved hhid of
    # SUR (CODE_COUNTED).
    Agent('DEM', 'Demography', 'DEM',
          ('age', 'hsize', 'male', 'marital', 'relationcs', 'relationharm')),
    Agent('GEO', 'Geography', 'GEO', ('subnatid1', 'urban')),
    Agent('EDU', 'Education', 'EDU',
          ('ed_mod_age', 'educat7', 'educat_orig', 'literacy', 'school')),
    # CHANGED (2026-10-05, option B): lstatus is a payload variable of LS,
    # filled in the LS fill with minlaborage and icls_v. Before, it ran on
    # its own route path with its own payload (LAB) and its own session.
    Agent('LS', 'Labor status', 'labor status',
          ('minlaborage', 'lstatus', 'icls_v'), extract_find=True),
    # CHANGED (2026-10-04, build D2a): nlfreason, potential_lf and
    # underemployment join JOB, at the end, as in the table of BUILD-PLAN.md
    # section 3 ("LAB main job | ... unempldur_u, nlfreason, potential_lf,
    # underemployment"). Their universe is the approved lstatus. JOB runs
    # after LS, so its payload holds the approval of lstatus and the fill can
    # name it. In LS the fill runs before the lstatus card, so the approved
    # lstatus does not exist yet. Owner, 2026-10-04: "1 2 6 7".
    Agent('JOB', 'Main job', 'main job',
          ('empstat', 'ocusec', 'contract', 'firmsize_l', 'firmsize_u',
           'whours', 'unempldur_l', 'unempldur_u', 'nlfreason', 'potential_lf',
           'underemployment')),
    # CHANGED (2026-10-01, B2 new constructions, stage 3): the version comes
    # right after its partner, before the broad variable. Code sets the
    # version from the codes of the approved detailed variable, and code
    # derives the broad variable with that version (spec S7, B2 plan,
    # section 4.2).
    Agent('IND', 'Industry', 'industry',
          ('industry_orig', 'industrycat_isic', 'isic_version', 'industrycat10')),
    Agent('OCC', 'Occupation', 'occupation',
          ('occup_orig', 'occup_isco', 'isco_version', 'occup')),
    Agent('WAGE', 'Wage', 'wage', ('wage_no_compen', 'unitwage')),
    # CHANGED (2026-11-12, section 10): the tenth agent, after WAGE. One
    # section with the normal find and the normal fill. Each variable is the
    # second-job counterpart of a primary variable (SECOND_JOB), in the
    # order of the primary agents. It has no version constant: the ISIC and
    # ISCO versions are those of the primary job. Owner, 2026-11-12:
    # "section 10 should be one section because it's a simple task".
    Agent('SEC', 'Secondary activity', 'secondary activity',
          ('empstat_2', 'ocusec_2', 'whours_2', 'industry_orig_2',
           'industrycat_isic_2', 'industrycat10_2', 'occup_orig_2',
           'occup_isco_2', 'occup_2', 'wage_no_compen_2', 'unitwage_2')),
)
AGENT_CODES = tuple(agent.code for agent in AGENTS)

# Added (2026-11-14, parallel sections): the sections whose fills must end
# before the fill of a section starts, when sections fill at the same time.
# The graph comes from the static inputs (NEEDS, OPERATION_INPUTS,
# EDUCATION_AGE_INPUTS and SECOND_JOB) and from the weight of SUR, which the
# shares of each draft step read. A parent always comes earlier in
# AGENT_CODES. The closure counts: JOB reads age of DEM through LS.
# tests/test_fill_parents.py checks that each input from another section is
# in the closure. The run of one section after the other does not read it.
FILL_PARENTS = {
    'SUR': (),
    'DEM': ('SUR',),
    'GEO': ('SUR',),
    'EDU': ('DEM',),
    'LS': ('DEM',),
    'JOB': ('LS',),
    'IND': ('LS',),
    'OCC': ('LS',),
    'WAGE': ('LS', 'JOB'),
    'SEC': ('LS', 'JOB', 'IND', 'OCC', 'WAGE'),
}

# Tier 1 shares one find/fill across these variables. It is a virtual agent,
# so the regular full run and each variable's canonical owner stay unchanged.
# CHANGED (2026-10-21, tier 1 in one run): ocusec, whours and wage_no_compen
# join the priority variables, and unitwage joins the supporting fields. Each
# of the four needs lstatus, and unitwage also needs wage_no_compen (NEEDS).
# TIER1_VARIABLES keeps the order of the agents: ocusec and whours follow
# empstat (JOB), and wage_no_compen and unitwage come last (WAGE). Owner,
# 2026-10-20: "for tier 1 can we add whours empstat ocusec and
# wage_no_compen?", then "Yes also unit wage". empstat was already here.
TIER1_PRIORITY = (
    'weight', 'age', 'hhid', 'pid', 'ed_mod_age', 'educat7', 'minlaborage',
    'lstatus', 'empstat', 'ocusec', 'whours', 'industrycat_isic',
    'industrycat10', 'occup_isco', 'occup', 'wage_no_compen',
)
TIER1_SUPPORT = (
    'weight_q', 'industry_orig', 'occup_orig', 'icls_v', 'isic_version',
    'isco_version', 'unitwage',
)
TIER1_VARIABLES = (
    'hhid', 'pid', 'weight', 'weight_q', 'age', 'ed_mod_age', 'educat7',
    'minlaborage', 'lstatus', 'icls_v', 'empstat', 'ocusec', 'whours',
    'industry_orig', 'industrycat_isic', 'isic_version', 'industrycat10',
    'occup_orig', 'occup_isco', 'isco_version', 'occup',
    'wage_no_compen', 'unitwage',
)
TIER1_AGENT = Agent('TIER1', 'Tier 1', 'Tier 1', TIER1_VARIABLES)
# CHANGED (2026-10-21, tier 1 in one run): the tier 1 fill is two sessions,
# one after the other in the same run, with no stop and no approval between
# them. Fill 1 ends with lstatus and icls_v. Fill 2 holds every other tier 1
# variable, and each of them needs lstatus. Fill 2 starts with no
# conversation of fill 1, and it gets the accepted drafts of fill 1 in its
# dependency graph (section_run.saved_batch_proposals). The one find of tier
# 1 stays. Owner, 2026-10-20: "i dont want to approv elstatus, i want it in
# one run.. all of them, create different agents, just separate it idk but
# split the processes but not necessarily it stops then i approve then run
# again".
TIER1_FIRST_FILL = (
    'hhid', 'pid', 'weight', 'weight_q', 'age', 'ed_mod_age', 'educat7',
    'minlaborage', 'lstatus', 'icls_v',
)
TIER1_FILLS = (
    TIER1_FIRST_FILL,
    tuple(name for name in TIER1_VARIABLES if name not in TIER1_FIRST_FILL),
)


def fill_groups(code):
    """The variables of each fill session of one first run of an agent, in
    the order of the sessions: TIER1_FILLS for tier 1, else one group with
    the variables of the agent. Added (2026-10-21, tier 1 in one run)."""
    if code == TIER1_AGENT.code:
        return TIER1_FILLS
    return (agent_variables(code),)

# CHANGED (2026-10-02, card titles): the section title of the do-file
# template (templates/GLD_Harmonization_Template.do) that holds the variables
# of each agent. The title box of a card names it, for example "Survey & ID
# (SUR) 9/14 · wave". Owner, 2026-10-02: "it should jsut be Survey (SUR --
# whatever SUR (say 1/10) whatever space dot space WAVE is in the do file
# template", and on the source of the name: "Ys the so file trmplate names".
# The template sections Migration and Training have no agent.
TEMPLATE_SECTIONS = {
    'SUR': 'Survey & ID',
    'GEO': 'Geography',
    'DEM': 'Demography',
    'EDU': 'Education',
    'LS': 'Labour',
    'JOB': 'Labour',
    'IND': 'Labour',
    'OCC': 'Labour',
    'WAGE': 'Labour',
    'SEC': 'Labour',
}

# The waiting list. Its variables get no model call and no card, and the
# summary line of the run names them. D holds the four variables that the
# owner held back: "Yes lets just do Option B" (2026-09-30).
# CHANGED (2026-10-01, B2 new constructions): the B2 list is gone. The eight
# SUR variables that code builds are in SUR (CODE_BUILT), and the four
# automatic variables follow their parent cards (AUTOMATIC_AFTER). Decision
# B2-D20 of the B2 plan.
# CHANGED (2026-10-04, build D2a): the D list is gone. hsize is in DEM, and
# nlfreason, potential_lf and underemployment are in JOB. Owner, 2026-10-04:
# "1 2 6 7... I think pretty much they are all important". The list stays,
# empty, so that a later build can hold a variable back again. It was
# {'D': ('hsize', 'nlfreason', 'potential_lf', 'underemployment')}.
WAITING: dict[str, tuple] = {}

# CHANGED (2026-10-01, B2 new constructions): the marks of the agent table
# (B2 plan, decision B2-D30). CODE_BUILT holds the SUR variables that code
# builds with no model call: the six survey constants from the folder names
# (spec S1) and hhid and pid from the confirmed key of harmonization-prep
# (spec S2). CODE_DERIVED holds the versions that code sets from the codes of
# their partner (spec S7). The model still proposes a code-built variable
# when code cannot build it, for example a folder name that does not fit.
CODE_BUILT = ('harmonization', 'countrycode', 'year', 'survname', 'vermast',
              'veralt', 'hhid', 'pid')
CODE_DERIVED = ('isic_version', 'isco_version')
# CHANGED (2026-10-04, build D2a): the variables that code counts, with no
# model call, and the approved GLD key of each count. hsize is the number of
# person records with the same approved hhid (the operation household_count).
# Every person record counts: VAR-hsize.md says "Household size must equal
# the number of person records in each household", and VAR-relationharm.md
# calls the people of code 6 "unrelated household members", so relationharm
# leaves no one out.
# CHANGED (2026-11-04, rotation panel): hhid holds no time part now. In a
# rotation panel the executor counts the people with the same approved hhid
# and the same time part (constructions.household_period_key), from the
# trusted time parts of the key plan. So the count stays at the
# household-period grain. Owner, 2026-11-03: "if rotation panel, we need to
# code hhid and pid without the time component."
CODE_COUNTED = {'hsize': 'hhid'}

# CHANGED (2026-10-01, B2 new constructions): the automatic variables, after
# the card of their parent, in the order of the official template (spec S4,
# decisions B2-D23 and B2-D30). They have no contract and no payload task, so
# they stay out of Agent.variables.
AUTOMATIC_AFTER = {
    'educat7': ('educat5', 'educat4'),
    'industrycat10': ('industrycat4',),
    'occup': ('occup_skill',),
    # CHANGED (2026-11-12, section 10): the two automatic variables of the
    # second job follow their parents, as industrycat4 and occup_skill do.
    'industrycat10_2': ('industrycat4_2',),
    'occup_2': ('occup_skill_2',),
}

# A version constant comes after its partner card in the same agent. Owner,
# 2026-09-30: "the version constants should be in industrycat_isic, etc...
# wherever they are".
VERSION_PARTNERS = {
    'icls_v': 'lstatus',
    'isic_version': 'industrycat_isic',
    'isco_version': 'occup_isco',
}

# The words and the build of each construction that the run cannot execute
# yet. The unresolved card names them, for example "needs several questions
# (a later version of the app)".
# CHANGED (2026-10-01, B2 new constructions): B2 runs the closed operations
# (OPERATIONS). A calculation with an expression and no operation still
# cannot run, and build D runs it. The card shows "needs a calculation
# outside the closed operations (build D)" (B2 plan, decision B2-D31).
# CHANGED (2026-10-15, no plan labels): the second part names no build of
# the plan. Owner, 2026-10-15: "Please make sure that nothing says (build D)
# or somethign int he runs". The card joins the parts as "needs {words}
# ({build})" (proposal_review.unresolved_logic) and the run as "The proposal
# needs {words}, which {build} runs." (section_run), so the second part is a
# noun that reads in both. It was 'build D' or 'a later build'.
LATER_VERSION = 'a later version of the app'
STRATEGY_BUILDS = {
    'calculation_or_derivation': ('a calculation outside the closed operations',
                                  LATER_VERSION),
    'multi_question_construction': ('several questions', LATER_VERSION),
    # CHANGED (2026-10-04, build D2b): a crosswalk with a bundled table runs
    # (the operation crosswalk). A crosswalk with no operation names a table
    # that is not bundled, for example a national classification. It was
    # ('a crosswalk', 'build D').
    'classification_crosswalk': ('a crosswalk with no bundled table', LATER_VERSION),
    'imputation': ('an imputation', LATER_VERSION),
}

# CHANGED (2026-09-30, B1 run loop): the parents of each agent variable. A
# parent is an input of a fixed line of the template block, a GLD column that
# a check of the variable reads, or the partner of a version constant. Spec
# R5: "A skipped or unresolved parent gives each variable that needs it an
# unresolved card from code ("waits for lstatus"), with no model call"
# (decision D3). The run gives the approved column of each parent to the
# executor and to the checker. A parent always comes earlier in run order.
NEEDS = {
    'marital': ('age',),
    # CHANGED (2026-10-02, build D head rule): code gives each household one
    # head after the relationharm construction. The rule reads the approved
    # hhid, pid, male and age (checker_layer.HEAD_INPUTS). Owner,
    # 2026-10-02: "So there should be one household head."
    'relationharm': ('hhid', 'pid', 'age', 'male'),
    # CHANGED (2026-10-04, build D2a): code counts hsize from the approved
    # hhid (CODE_COUNTED). A skipped hhid gives "waits for hhid".
    'hsize': ('hhid',),
    'lstatus': ('age', 'minlaborage'),
    'icls_v': ('lstatus',),
    'empstat': ('lstatus',),
    'ocusec': ('lstatus',),
    'contract': ('lstatus',),
    'firmsize_l': ('lstatus',),
    'firmsize_u': ('lstatus', 'firmsize_l'),
    'whours': ('lstatus',),
    'unempldur_l': ('lstatus',),
    'unempldur_u': ('lstatus', 'unempldur_l'),
    # CHANGED (2026-10-04, build D2a): the universe of the three labor
    # variables is the approved lstatus. The template blocks of potential_lf
    # and underemployment also clear `age < minlaborage & !missing(age)`, so
    # they read the approved age and minlaborage too.
    'nlfreason': ('lstatus',),
    'potential_lf': ('age', 'minlaborage', 'lstatus'),
    'underemployment': ('age', 'minlaborage', 'lstatus'),
    'industry_orig': ('lstatus',),
    'industrycat_isic': ('lstatus',),
    'industrycat10': ('lstatus',),
    'isic_version': ('industrycat_isic',),
    'occup_orig': ('lstatus',),
    'occup_isco': ('lstatus',),
    'occup': ('lstatus',),
    'isco_version': ('occup_isco',),
    'wage_no_compen': ('lstatus',),
    'unitwage': ('lstatus', 'wage_no_compen'),
    # CHANGED (2026-11-12, section 10): the parents of the second-job
    # variables. Each one needs lstatus, as its counterpart does, because
    # its template block clears the people who are not employed. unitwage_2
    # needs wage_no_compen_2 (PAIRS).
    'empstat_2': ('lstatus',),
    'ocusec_2': ('lstatus',),
    'whours_2': ('lstatus',),
    'industry_orig_2': ('lstatus',),
    'industrycat_isic_2': ('lstatus',),
    'industrycat10_2': ('lstatus',),
    'occup_orig_2': ('lstatus',),
    'occup_isco_2': ('lstatus',),
    'occup_2': ('lstatus',),
    'wage_no_compen_2': ('lstatus',),
    'unitwage_2': ('lstatus', 'wage_no_compen_2'),
}

# CHANGED (2026-10-08, the education-age rule): the approved GLD columns that
# the education-age rule reads (template_adapter.education_age_rules). The
# run gives them to each variable of the rule when they are approved. They
# are no parents (NEEDS): a skipped ed_mod_age leaves the rule pending, and
# the card shows a flag in place of "waits for ed_mod_age". Owner report,
# 2026-10-08: "i already stipulated in edmodage that the minimum age is...
# but still calcuates for all".
EDUCATION_AGE_INPUTS = ('age', 'ed_mod_age')

# CHANGED (2026-10-01, B2 new constructions): the detailed variable that a
# derived variable reads (spec S7, decision B2-D29). industrycat10 and occup
# read the approved detailed code of the same agent as an approved column,
# not as a declared dependency, because the payload of an agent holds only
# the approvals of the earlier agents. The operation shape names it in
# detail_variable. NEEDS does not list it, so a skipped detailed code does
# not block the broad fallback (decision B2-D27).
CODE_INPUTS = {
    'industrycat10': 'industrycat_isic',
    'occup': 'occup_isco',
    # CHANGED (2026-11-12, section 10): code derives the broad variables of
    # the second job from their detailed codes too, with the same fallback.
    'industrycat10_2': 'industrycat_isic_2',
    'occup_2': 'occup_isco_2',
}


def version_variable(detail):
    """The version constant that code sets for a detailed code, or None.

    Added (2026-11-12, section 10). A detailed code of the second job has
    no version constant of its own. It uses the version of the primary job:
    isic_version for industrycat_isic_2, isco_version for occup_isco_2."""
    partner = primary_of(detail)
    return next((version for version, name in VERSION_PARTNERS.items()
                 if name == partner and version in CODE_DERIVED), None)

# CHANGED (2026-10-01, B4b item 17): the approved GLD columns that a model
# operation reads. band_midpoint gives 0 to a non-paid worker, so it reads the
# approved empstat. The run takes them as approved columns (decision B4b-D7):
# a skipped empstat gives "waits for empstat", and a new empstat approval
# makes the wage approval stale.
# CHANGED (2026-10-05, the minimum ages from the data): the code-only
# operation data_minimum reads the approved age. A skipped age then gives
# "waits for age", and a new age approval makes the approval of the minimum
# age stale (decisions D3 and D4).
OPERATION_INPUTS = {
    'band_midpoint': ('empstat',),
    'data_minimum': (DATA_MINIMUM_AGE,),
}


def operation_inputs(name, variable):
    """The approved GLD columns that the operation ``name`` reads for
    ``variable`` (OPERATION_INPUTS), or ().

    Added (2026-11-12, section 10). A second-job variable reads the
    second-job counterpart of each input that has one: band_midpoint of
    wage_no_compen_2 reads empstat_2, the status of the second job."""
    return tuple(second_job_name(variable, item)
                 for item in OPERATION_INPUTS.get(name, ()))


def operation_reads(proposal):
    """The approved GLD outputs that the operation of a proposal reads
    (OPERATION_INPUTS), or () for any other proposal.

    Added (2026-10-01, B4b simulation fix F1). The operation must be
    registered for the variable of the proposal. The run takes these outputs
    as approved columns (decision B4b-D7), so a proposal may list them in
    dependencies or leave them out."""
    if not isinstance(proposal, dict):
        return ()
    construction = proposal.get('construction')
    name = construction.get('operation') if isinstance(construction, dict) else None
    operation = OPERATIONS.get(name) if isinstance(name, str) else None
    if operation is None or not operation_supports(name, proposal.get('variable')):
        return ()
    return operation_inputs(name, proposal.get('variable'))


def named_gld_outputs(proposal):
    """The GLD outputs that a condition, an expression or a derived_source
    of a proposal names: each gld_variable input and each source of kind
    derived_source.

    Added (2026-10-01, B4b simulation fix F1). It is the set that
    validate_proposal calls the referenced GLD outputs. The walk uses a
    stack, so a deep proposal raises no RecursionError."""
    found = set()
    if not isinstance(proposal, dict):
        return found
    for source in proposal.get('sources') or []:
        if isinstance(source, dict) and source.get('kind') == 'derived_source' \
                and isinstance(source.get('id'), str):
            found.add(source['id'])
    stack = [proposal]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            if isinstance(node.get('gld_variable'), str):
                found.add(node['gld_variable'])
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    return found

# CHANGED (2026-10-01, B2 new constructions): the variables of the weight
# card (spec S5). Their result summary has the weights form.
WEIGHT_VARIABLES = ('weight', 'weight_q')

# The pairs that the checker checks on the second card, as second: first.
# Decision D6: "A pair is checked on its second card." The first card gets
# one review line, and the second card gets the approved first column.
PAIRS = {
    'firmsize_u': 'firmsize_l',
    'unempldur_u': 'unempldur_l',
    'unitwage': 'wage_no_compen',
    'unitwage_2': 'wage_no_compen_2',
}


def agent_for(code):
    """Return a regular or virtual agent without changing the full-run list."""
    if code == TIER1_AGENT.code:
        return TIER1_AGENT
    for agent in AGENTS:
        if agent.code == code:
            return agent
    raise ValueError(f'Unknown agent: {code}')


def agent_variables(code):
    """Return the variables of one agent, in card order."""
    return agent_for(code).variables


def agent_of(variable):
    """Return the code of the agent that holds a variable, or None."""
    for agent in AGENTS:
        if variable in agent.variables:
            return agent.code
    return None


def card_place(variable):
    """Return the place of a variable on its card title: (code, k, n).

    ``k`` is the place of the variable in the variables of its agent,
    counted from 1, and ``n`` is the number of those variables. An automatic
    variable is not in an agent, so it gets the agent of its parent and
    ``k`` None. A variable of no agent gives None.

    Added (2026-10-02, card titles). The title box of a card shows it, for
    example "Labour (LS) 2/3 · lstatus".
    """
    for agent in AGENTS:
        if variable in agent.variables:
            return agent.code, agent.variables.index(variable) + 1, len(agent.variables)
    for parent, children in AUTOMATIC_AFTER.items():
        if variable in children:
            code = agent_of(parent)
            if code is not None:
                return code, None, len(agent_variables(code))
    return None


def check_agent_table():
    """Check that the agents, the marks and the waiting list equal the scope.

    The agent variables and the WAITING lists must equal the active catalog. The
    automatic variables of AUTOMATIC_AFTER must equal the automatic catalog,
    and each parent must be an agent variable. No name can be in two places.
    CODE_BUILT must be in SUR, and CODE_DERIVED must be the versions whose
    partner is a detailed code of CODE_INPUTS. A version constant must come
    after its partner in the same agent. The function raises ValueError for
    a drift and returns the counts of each part.

    CHANGED (2026-10-01, B2 new constructions): the B2 waiting list is gone.
    The check reads the marks CODE_BUILT, CODE_DERIVED and AUTOMATIC_AFTER in
    its place (B2 plan, decisions B2-D20 and B2-D30).

    CHANGED (2026-10-04, build D2a): the D list is gone too, so the check
    reads every list of WAITING (none today), and it returns their count as
    ``waiting``. It was ``waiting_D``. Each variable of CODE_COUNTED must be
    in an agent, and its key must be one of its parents (NEEDS).
    """
    places = {}
    for agent in AGENTS:
        for variable in agent.variables:
            places.setdefault(variable, []).append(agent.code)
    for build, variables in WAITING.items():
        for variable in variables:
            places.setdefault(variable, []).append('waiting ' + build)
    for parent, children in AUTOMATIC_AFTER.items():
        for variable in children:
            places.setdefault(variable, []).append('automatic after ' + parent)
    twice = sorted(name for name, where in places.items() if len(where) > 1)
    if twice:
        raise ValueError('A variable is in two places of the agent table: '
                         + ', '.join(twice))
    codes = [agent.code for agent in AGENTS]
    if len(set(codes)) != len(codes):
        raise ValueError('Two agents have the same code.')
    scopes = catalog_scopes()
    automatic = set(scopes['automatic'])
    after = {variable for children in AUTOMATIC_AFTER.values() for variable in children}
    if after != automatic:
        raise ValueError('The automatic variables differ from the automatic scope: '
                         f'missing={sorted(automatic - after)}, '
                         f'extra={sorted(after - automatic)}')
    in_agents = {variable for agent in AGENTS for variable in agent.variables}
    waiting = {variable for names in WAITING.values() for variable in names}
    stray_automatic = sorted((in_agents | waiting) & automatic)
    if stray_automatic:
        raise ValueError('An automatic variable is in an agent or a waiting list: '
                         + ', '.join(stray_automatic))
    for parent in AUTOMATIC_AFTER:
        if parent not in in_agents:
            raise ValueError(f'The parent {parent} of an automatic variable is not '
                             'in an agent.')
    coded = in_agents | waiting
    active = set(scopes['active'])
    if coded != active:
        raise ValueError(
            'The agent table differs from the active scope: '
            f'missing={sorted(active - coded)}, extra={sorted(coded - active)}')
    outside = sorted(name for name in CODE_BUILT if agent_of(name) != 'SUR')
    if outside or len(set(CODE_BUILT)) != len(CODE_BUILT):
        raise ValueError('A code-built variable is not in SUR: ' + ', '.join(outside))
    derived = {version for version, partner in VERSION_PARTNERS.items()
               if partner in CODE_INPUTS.values()}
    if set(CODE_DERIVED) != derived or len(set(CODE_DERIVED)) != len(CODE_DERIVED):
        raise ValueError('The code-derived versions differ from the versions of the '
                         f'detailed codes: {sorted(derived)}')
    for version, partner in VERSION_PARTNERS.items():
        code = agent_of(version)
        if code is None or code != agent_of(partner):
            raise ValueError(f'{version} is not in the agent of its partner {partner}.')
        order = agent_variables(code)
        if order.index(version) < order.index(partner):
            raise ValueError(f'{version} comes before its partner {partner}.')
    for variable, key in CODE_COUNTED.items():
        if variable not in in_agents or key not in NEEDS.get(variable, ()):
            raise ValueError(f'The counted variable {variable} is not in an agent, '
                             f'or {key} is not one of its parents.')
    return {
        'agents': len(in_agents),
        'code_built': len(CODE_BUILT),
        'code_counted': len(CODE_COUNTED),
        'automatic': len(after),
        'waiting': len(waiting),
    }


def check_category_variables():
    """Check CATEGORY_VARIABLES against the policies and the contracts.

    Added (2026-10-04, routes for every category variable). A category
    variable has value labels and an enum in its contract, and its policy
    allows recode_or_standardize and multi_question_construction. The
    function raises ValueError for a drift and returns the names in policy
    order."""
    policies = json.loads((ROOT / 'schema-policies.json').read_text())
    found = []
    for variable, policy in policies.items():
        path = ROOT / 'contract schema' / f'contract_{variable}.json'
        contract = json.loads(path.read_text()) if path.is_file() else {}
        coded = bool((contract.get('x-gld') or {}).get('value_labels')) \
            and 'enum' in (contract.get('$defs') or {}).get('value', {})
        if coded and 'recode_or_standardize' in policy.get('allowed_strategies', []):
            found.append(variable)
    if tuple(found) != CATEGORY_VARIABLES:
        raise ValueError('The category variables differ from the policies: '
                         f'{found}')
    without = [variable for variable in found if 'multi_question_construction'
               not in policies[variable]['allowed_strategies']]
    if without:
        raise ValueError('A category variable does not allow routes: '
                         + ', '.join(without))
    return tuple(found)


def check_number_route_variables():
    """Check NUMBER_ROUTE_VARIABLES against the policies and the contracts.

    Added (2026-10-05, the number routes). A number route variable is a
    variable whose policy allows multi_question_construction, that is not a
    category variable, and whose contract value is a number with no value
    labels. The function raises ValueError for a drift and returns the
    names in policy order."""
    policies = json.loads((ROOT / 'schema-policies.json').read_text())
    found = []
    for variable, policy in policies.items():
        if variable in CATEGORY_VARIABLES or 'multi_question_construction' \
                not in policy.get('allowed_strategies', []):
            continue
        path = ROOT / 'contract schema' / f'contract_{variable}.json'
        contract = json.loads(path.read_text()) if path.is_file() else {}
        value = (contract.get('$defs') or {}).get('value', {})
        if value.get('type') not in ('number', 'integer') or 'enum' in value \
                or (contract.get('x-gld') or {}).get('value_labels'):
            raise ValueError(f'{variable} allows routes but is neither a category '
                             'nor a number')
        found.append(variable)
    if tuple(found) != NUMBER_ROUTE_VARIABLES:
        raise ValueError('The number route variables differ from the policies: '
                         f'{found}')
    return tuple(found)


def obj(properties, required=None, **extra):
    return {'type': 'object', 'properties': properties,
            'required': list(properties) if required is None else required,
            'additionalProperties': False, **extra}


def arr(item, minimum=0, **extra):
    return {'type': 'array', 'items': item, 'minItems': minimum, **extra}


def ref(name):
    return {'$ref': '#/$defs/' + name}


def refs(minimum=0):
    return arr(TEXT, minimum, uniqueItems=True)


def guidance_source(variable, sources):
    """Return the pinned commit and branch for one guidance page."""
    override = sources.get('source_overrides', {}).get(variable, {})
    return (
        override.get('commit', sources['source_commit']),
        override.get('branch', sources['source_branch']),
    )


def git_path(path):
    """Return the path of a file inside a commit, with "/" between its parts.

    Added (2026-10-10, kb-windows-paths). On Windows, str() of a Path puts
    "\\" between the parts, and git show <rev>:<path> then exits 128 (K4 run
    2). A PurePath gives its as_posix() form. A text gets each "\\" changed
    to "/", because no file of the repository has a "\\" in its name.
    """
    if isinstance(path, PurePath):
        return path.as_posix()
    return str(path).replace('\\', '/')


def git_object(rev, path):
    """Return the git object name <rev>:<path> of a file in a commit.

    Added (2026-10-10, kb-windows-paths). Every git object name of the
    knowledge-base chain comes from this function, so the path has "/" on
    every system. test_kb_change.py checks the chain modules for this rule.
    """
    return f'{rev}:{git_path(path)}'


# CHANGED (2026-10-27, the card agent): the person's word comes first in
# every contract. Owner, 2026-10-26: "Override that! I'm already telling you
# what to do. Don't add a check on what I'm saying. I'm responsible for
# harmonization, not you." The phrase "User decision record current session
# overrides" stays, because other tests read it.
POLICY_PRECEDENCE = (
    "The instruction of the person on the card, and the person's note in "
    "human_review_feedback, come first. Requirements marked User decision "
    "record current session overrides of older guidance. The other "
    "requirements, the guidance and the cautions guide the agent's own "
    "proposals. An escalation trigger names a flag for the card. It never "
    "stops a proposal. The historical construction table is descriptive "
    "evidence, not permission to weaken GLD definitions.")
# CHANGED (2026-10-27, the card agent): the best-source rule. Each contract
# gets it as one more requirement with the heading User decision. Owner,
# 2026-10-26: "Let's just have a flag saying that includes bonuses in the
# proposal rather than having no proposal at all." schema-policies.json
# keeps its bytes. The text is the rule of prompts/section-fill.md.
BEST_SOURCE_RULE = (
    "When the only source of a variable differs from the GLD definition, use "
    "that source. Code the variable from it, and write the difference as a "
    "limitation: name the GLD rule or the knowledge-page line that the source "
    "does not meet, and say how the source differs. The card shows the "
    "limitation as a flag, and the do-file gets it as a note. Leave a variable "
    "missing only when no source in the data or the documents measures the "
    "concept. An escalation trigger in the contract guidance is a flag of this "
    "kind. It never stops a proposal. When a User decision of the contract "
    "covers the case, the User decision comes first.")
BEST_SOURCE_REQUIREMENT = {'id': 'best_source', 'statement': BEST_SOURCE_RULE,
                           'source_heading': 'User decision'}
# CHANGED (2026-10-27, the card agent): the two generic lines that 40 VAR
# pages hold in these sections. They told the agent to stop at a mapping
# with no document. The contract guidance leaves them out; the pages keep
# them. kb_change skips them when it compares a page with a contract.
GENERIC_GUIDANCE_LINES = {
    'Escalation triggers': (
        'Source categories or units cannot be mapped to the GLD definition '
        'without an unsupported assumption.',),
    'Common mistakes': (
        'Applying an undocumented mapping when the source categories are '
        'ambiguous.',),
}


def _guidance_text(line):
    """One guidance line with no bullet mark and one space for each run."""
    return ' '.join(re.sub(r'^\s*[-*+]\s+', '', str(line or '')).split())


def generic_guidance_line(heading, text):
    """True when ``text`` is a line of GENERIC_GUIDANCE_LINES in the section
    ``heading``. A bullet mark and the spaces do not count."""
    return _guidance_text(text) in {
        _guidance_text(line) for line in GENERIC_GUIDANCE_LINES.get(heading, ())}


def contract_guidance(sections):
    """The guidance of a contract: the page sections with no line of
    GENERIC_GUIDANCE_LINES. Added (2026-10-27, the card agent)."""
    kept = {}
    for heading, text in sections.items():
        if heading in GENERIC_GUIDANCE_LINES:
            text = '\n'.join(line for line in str(text).split('\n')
                             if not generic_guidance_line(heading, line)).strip()
        kept[heading] = text
    return kept


def load_guidance(variable, sources):
    import yaml
    path = git_path(sources['files'][variable])
    commit, _branch = guidance_source(variable, sources)
    bundled = REPO / 'Codes/install/guidance' / (
        hashlib.sha256(git_object(commit, path).encode()).hexdigest() + '.md')
    raw = (bundled.read_bytes() if (REPO / 'release.json').is_file() else
           subprocess.check_output(['git', 'show', git_object(commit, path)], cwd=REPO))
    text = raw.decode('utf-8')
    match = re.match(r'\A---\s*\n(.*?)\n---\s*\n', text, re.S)
    if not match:
        raise ValueError('Missing GLD front matter: ' + variable)
    metadata = yaml.safe_load(match[1])
    if metadata['variable_name'] != variable:
        raise ValueError('Guidance identity mismatch: ' + variable)
    sections = {}
    for heading, content in re.findall(r'^## ([^\n]+)\n(.*?)(?=^## |\Z)', text[match.end():], re.M | re.S):
        if heading in ('Definition', 'Construction notes', 'Consistency checks', 'Escalation triggers', 'Common mistakes'):
            # The legacy Stata template is not an instruction to execute Stata.
            sections[heading] = re.sub(r'Template implementation:\s*```stata.*?```', '', content, flags=re.S).strip()
    provenance = {'repository': 'gronert-m/gld-ai-agent', 'commit': commit,
                  'path': path, 'sha256': hashlib.sha256(raw).hexdigest(),
                  'url': 'https://github.com/gronert-m/gld-ai-agent/blob/' + commit + '/' + path.replace(' ', '%20')}
    return metadata, sections, provenance


def target_value(metadata):
    codes = metadata.get('value_codes')
    if codes:
        return {'enum': [entry['value'] for entry in codes]}
    kind = metadata['data_type']
    schema = {'type': 'string' if kind == 'string' else 'number' if kind == 'numeric_continuous' or metadata.get('storage_kind') == 'numeric' else 'integer'}
    name = metadata['variable_name']
    if name.startswith('industry_orig'):
        schema['pattern'] = r'.*\S.*'
    elif name.startswith('industrycat_isic'):
        schema['pattern'] = r'^(?:[A-Z]|[0-9]{4})$'
    elif name.startswith('occup_isco'):
        schema['pattern'] = r'^[0-9]{2,4}$'
    bounds = metadata.get('allowed_range') or {}
    for source, dest in [('min', 'minimum'), ('max', 'maximum')]:
        if source in bounds:
            schema[dest] = bounds[source]
    return schema


def numeric_target(value_schema):
    """Whether the target contract describes numbers, including numeric codes.

    Categorical and binary GLD outputs often have only an enum, with no type
    declaration. Boolean and string enums do not make a numeric target.
    """
    if not isinstance(value_schema, dict):
        return False
    kind = value_schema.get('type')
    if kind in ('integer', 'number'):
        return True
    codes = value_schema.get('enum')
    return (kind is None and isinstance(codes, list) and bool(codes)
            and all(isinstance(code, (int, float)) and not isinstance(code, bool)
                    for code in codes))


# Added (2026-11-14, flag and do not block): the characters of the separator
# of join_text. Stata writes the separator inside a string literal, so the
# set leaves out quotes, the macro characters and the backslash.
JOIN_SEPARATOR = r'^[A-Za-z0-9 ._,;:/|()-]{0,8}$'


def operation_supports(name, variable, *, value_schema=None, directed=False):
    """Check an operation against its domain or the numeric output capability.

    Schema compilation passes its effective value schema so a new numeric
    output does not need an existing generated contract. Runtime callers use
    the active catalog and its canonical contract, which retain the output's
    ranges, integer rules and category codes.

    CHANGED (2026-11-14, flag and do not block): a directed_only operation
    serves its variables only with ``directed``. The check and the run of a
    directed change pass it. The menus of the policies and the fill do not.
    """
    operation = OPERATIONS.get(name)
    if operation is None:
        return False
    if operation.directed_only and not directed:
        return False
    if name != 'arithmetic':
        return variable in operation.variables
    if value_schema is None:
        if variable not in catalog_scopes()['active']:
            return False
        path = ROOT / 'contract schema' / f'contract_{variable}.json'
        if not path.is_file():
            return False
        value_schema = json.loads(path.read_text())['$defs']['value']
    return numeric_target(value_schema)


def effective_policy(policy, value_schema):
    """Add shared numeric capabilities without changing variable policy files."""
    result = copy.deepcopy(policy)
    if numeric_target(value_schema):
        strategy = OPERATIONS['arithmetic'].strategy
        if strategy not in result['allowed_strategies']:
            result['allowed_strategies'].append(strategy)
        note = ('The shared arithmetic operation may calculate this numeric '
                'output from documented numeric raw answers. Its result must '
                'still satisfy the GLD definition, output codes, range, units '
                'and semantic checks.')
        previous = result['strategy_notes'].get(strategy)
        result['strategy_notes'][strategy] = (previous + ' ' + note if previous
                                              else note)
    return result


def condition_forms(input_schema, child):
    """Return the forms of one condition language.

    The data logic and the questionnaire logic use the same forms. Only the
    input and the reference to a child condition differ.
    """
    forms = [obj({key: arr(child, 1)}) for key in ('all', 'any')]
    forms += [obj({'not': child}), obj({'always': {'const': True}}),
              obj({'unresolved': {'const': True}, 'reason': TEXT})]
    for operators, rhs in [(['eq','ne'], SCALAR), (['lt','le','gt','ge'], {'type':'number'}),
                           (['in','not_in','contains_any','contains_all'], arr(SCALAR, 1, uniqueItems=True))]:
        forms.append(obj({'input': input_schema, 'operator': {'enum': operators}, 'value': rhs}))
    forms.append(obj({'left': input_schema, 'operator': {'enum':['eq','ne','lt','le','gt','ge']}, 'right': input_schema}))
    return forms


def number_assignment(variable):
    """The assign of a route that gives a number: a fixed number in value,
    or the value of a named column in source_id.

    Added (2026-10-05, the number routes). Owner, 2026-10-05: "we should dadd
    that fo rall variables taht allow multi_question_construction", and the
    choice "Two steps". The first route that is true gives the value. A
    route with a column whose value is blank or a declared missing code
    gives a blank, and no later route runs for that person, as in the Stata
    block."""
    head = {'variable': {'const': variable}}
    fixed = ('the midpoint of an earnings band'
             if primary_of(variable) == 'wage_no_compen'
             else 'a bound of a firm-size band')
    forms = [
        obj({**head, 'value': {**ref('value'), 'description': (
            f'A fixed number, for example {fixed}.')}}),
        obj({**head, 'source_id': {**TEXT, 'description': (
            'The exact number column whose value the route gives, for example '
            'the exact count or the wage amount of the question that applies. '
            'List it in sources with the kind raw_answer. A blank value or a '
            'declared missing code gives a blank, and no later route runs for '
            'that person.')}}),
    ]
    if variable in BLANK_ROUTE_VARIABLES:
        # CHANGED (2026-10-07, the later list, item g): a route that gives a
        # blank, for the open top band of a firm-size question. The contract
        # of firmsize_u says "Open top intervals have a missing upper bound
        # unless a real cap is documented", but no route form gave a blank,
        # so the people of that band fell to "no route fits".
        forms.append(obj({**head, 'value': {'type': 'null', 'description': (
            'A blank, for the open top band of a firm-size question (for '
            'example "50 or more") when no document states a cap. The people of '
            'the band get no upper bound, and no later route runs for them.')}}))
    return {'oneOf': forms}


def formula_definition():
    """The $defs entry formula of the operation arithmetic: one node of the
    ten node forms (FORMULA_FORMS).

    Added (2026-10-08, the arithmetic operation). Owner, 2026-10-08: "We
    should expouse artihmetic operations for the variables involving
    numbers", and the choice "Ten parts". Each node is an object with exactly
    the keys of its form. No form holds a text formula, a condition or a
    function name. The unit holds no bracket, because the card words of the
    formula use brackets."""
    node = ref('formula')
    bound = ARITHMETIC_NUMBER_BOUND
    # CHANGED (2026-10-27, check audit): add, multiply, minimum and maximum
    # take 2 or more terms. They took 2 to 8.
    terms = {name: arr(node, low, **({} if high is None else {'maxItems': high}))
             for name, (low, high) in FORMULA_LISTS.items()}
    meaning = {
        'add': 'add: the sum of 2 or more terms, from left to right.',
        'subtract': 'subtract: the first term minus the second term.',
        'multiply': 'multiply: the product of 2 or more terms, from left to right.',
        'divide': ('divide: the first term divided by the second term. A division '
                   'by 0 gives a blank.'),
        'minimum': 'minimum: the smallest of 2 or more terms. A blank term gives a blank.',
        'maximum': 'maximum: the largest of 2 or more terms. A blank term gives a blank.',
    }
    forms = [
        obj({'source_id': {**TEXT, 'description': (
                 'A number column of sources with the kind raw_answer.')},
             'unit': {'type': 'string', 'minLength': 1, 'maxLength': 30,
                      'not': {'pattern': '[()\\r\\n]'},
                      'description': ('The unit of the column in a few words, for '
                                      'example "years". No brackets.')},
             'if_blank': {'enum': list(BLANK_RULES), 'description': (
                 'zero: a blank answer counts as 0, because it means none of that '
                 'part. blank: a blank answer gives a blank result.')}},
            description='column: the value of one number column.'),
        obj({'number': {'type': 'number', 'minimum': -bound, 'maximum': bound}},
            description='number: a fixed number, at most 1e15 in size.'),
        *[obj({name: terms[name]}, description=meaning[name]) for name in FORMULA_LISTS],
        obj({'round': node, 'to': {'type': 'number', 'exclusiveMinimum': 0,
                                   'maximum': bound}},
            description=('round: the term rounded to the nearest multiple of to '
                         '(above 0); a half rounds up.')),
        obj({'floor': node}, description='floor: the term rounded down to a whole number.'),
    ]
    return {'oneOf': forms}


def definitions(variable, value):
    has_structured_routes = variable in QUESTION_INPUT_VARIABLES
    input_kinds = ['source_id', 'gld_variable']
    if has_structured_routes:
        input_kinds.insert(1, 'question_id')
    input_ref = {'oneOf': [obj({key: TEXT}) for key in input_kinds]}
    conditions = condition_forms(ref('input'), ref('condition'))
    # CHANGED (2026-10-27, the card agent): person_instruction marks a part
    # that a message of the person directed. Its reference is "message n".
    # The transport refuses it in a session with no person
    # (proposal_transport._person_evidence).
    evidence_kinds = ['questionnaire','profile','codebook','survey_document','gld_rule','metadata',
                      PERSON_INSTRUCTION]
    evidence = obj({'id': TEXT, 'kind': {'enum':evidence_kinds},
                    'reference': TEXT, 'page': {'type':['integer','null'],'minimum':1},
                    'quote': {'type':['string','null']}})
    source = obj({
        'id': {**TEXT, 'description': 'Exact column name in the approved assembled dataset.'},
        # CHANGED (2026-09-30, fix 4): each source kind has a description.
        # A model gave an NSO-derived column the kind derived_source.
        'kind': {'enum':['raw_answer','provided_classification','derived_source'],
                 'description': (
                     'raw_answer: an assembled column as the survey file stores '
                     'it, including values that the NSO derived, such as age. '
                     'provided_classification: an NSO classification of the '
                     'target variable, such as an employed flag. derived_source: '
                     'a GLD variable that an earlier approved harmonization step '
                     'produced. List it in dependencies.')},
        'missing_codes': arr(SCALAR, uniqueItems=True),
    })
    # CHANGED (2026-11-14, text weight): a weight or weight_q source can
    # carry the optional key conversion. The value text_to_number tells the
    # runtime to read a text column as a number. Only these two schemas get
    # the key, so the other output schemas keep their bytes and a saved
    # card of the other variables keeps its schema sha256.
    if variable in ('weight', 'weight_q'):
        source['properties']['conversion'] = {
            'enum': ['text_to_number'],
            'description': (
                'Optional. Use text_to_number when the column stores the '
                'weight as text. A text that is not a number becomes missing.')}
    question = obj({'id': TEXT, 'document_id': TEXT,
                    'printed_id': {'oneOf':[TEXT, {'type':'null'}]},
                    'page': {'type':'integer','minimum':1},
                    'text_en': TEXT, 'wording': {'enum':['original_english','translated_to_english']},
                    'response_type': {'enum':['single_choice','multiple_choice','numeric','date','text','mixed']},
                    'options': arr(obj({'code':SCALAR,'text_en':TEXT})),
                    'universe': {'type':['string','null']},
                    'routing': {'type':['string','null']},
                    'applies_if':ref('condition'), 'reference_period':{'type':['string','null']}, 'evidence_refs':refs(1)})
    binding = obj({'question_id':TEXT, 'status':{'enum':['matched','missing','uncertain']},
                   'source_ids':refs(), 'code_map':arr(obj({'question_code':SCALAR,'source_id':TEXT,'stored_codes':arr(SCALAR,1)})),
                   'explanation':TEXT}, allOf=[
        {'if':{'properties':{'status':{'const':'matched'}}},'then':{'properties':{'source_ids':{'minItems':1}}}},
        {'if':{'properties':{'status':{'const':'missing'}}},'then':{'properties':{'source_ids':{'maxItems':0},'code_map':{'maxItems':0}}}}
    ])
    expression = {'oneOf':[obj({'input':ref('input')}),obj({'literal':SCALAR}),obj({
        'operator':{'enum':['add','subtract','multiply','divide','minimum','maximum','floor','round','concatenate',
                            'extract_year','extract_month','completed_years','age_at_interview',
                            'count_by_group','normalize_weights']},
        'arguments':arr(ref('expression'),1), 'parameters':arr(obj({'name':TEXT,'value':SCALAR}))})]}
    assignment = obj({'variable':{'const':variable},'value':ref('value')})
    if 'enum' not in value:
        assignment = {'oneOf':[assignment, obj({'variable':{'const':variable},'expression':ref('expression')})]}
    route = obj({'when':ref('condition'), 'assign':assignment,
                 'evidence_refs':refs(1), 'explanation':TEXT})
    interval = obj({'source_code':SCALAR,'lower':{'type':['number','null']},'upper':{'type':['number','null']},
                    'evidence_refs':refs(1)})
    result = {'value':value, 'input':input_ref, 'condition':{'oneOf':conditions}, 'expression':expression,
              'evidence':evidence, 'source':source, 'question':question,
              'binding':binding}
    # CHANGED (2026-10-05, the number routes): CHAIN_VARIABLES, the category
    # variables and the number route variables, get the route shape of
    # lstatus. The two branches below read CATEGORY_VARIABLES before.
    if variable in CHAIN_VARIABLES:
        # CHANGED (2026-09-29, data logic): each labor-status route keeps two
        # logics. questionnaire_when is the printed chain of questions and
        # answers. when is the data logic that runs. substitutes names each
        # chain step that the data logic replaces. label is a short name of
        # the route result (card, 2026-09-29).
        # CHANGED (2026-10-04, routes for every category variable): every
        # category variable gets the route shape of lstatus. Owner,
        # 2026-10-04: "ok but isnt this just borrowing from the code of
        # lstatus rather than starting from scratch", then "yes do that".
        # code_alignment stays with lstatus, because only lstatus has the
        # provided comparison by code.
        result['questionnaire_condition'] = {'oneOf': condition_forms(
            obj({'question_id': TEXT}), ref('questionnaire_condition'))}
        result['substitute'] = obj({'questions': arr(TEXT, 1, uniqueItems=True),
                                    'kind': {'enum': ['proxy', 'provided']},
                                    'source_ids': refs(1), 'reason': TEXT})
    if variable == 'lstatus':
        result['code_alignment'] = obj({'source_id': TEXT,
                                        'source_codes': arr(SCALAR, 1, uniqueItems=True),
                                        'target': ref('value')})
    if variable in CHAIN_VARIABLES:
        example = ('"unemployed, searched"' if variable == 'lstatus'
                   else '"primary incomplete"')
        if variable in NUMBER_ROUTE_VARIABLES:
            # CHANGED (2026-10-05, the number routes): a route gives a fixed
            # number or the value of a named column. The assign form with an
            # expression is gone for these three, because the runtime runs no
            # expression in a route. Owner, 2026-10-05: "we should dadd that
            # fo rall variables taht allow multi_question_construction".
            example = ('"monthly amount"'
                       if primary_of(variable) == 'wage_no_compen'
                       else '"10 to 19 workers"')
            assignment = number_assignment(variable)
        route = obj({
            'when': ref('condition'),
            'questionnaire_when': {**ref('questionnaire_condition'), 'description': (
                'The questionnaire logic: the printed chain of questions and '
                'answers that leads to this conclusion. Use question ids only. '
                'It may name a question without a matched binding. It is never '
                'executed.')},
            'substitutes': {**arr(ref('substitute')), 'description': (
                "Each chain step that the data logic replaces, because the "
                "question's own column is missing. proxy: another column stands "
                "for the question. provided: an NSO classification stands for it.")},
            'label': {'type': 'string', 'minLength': 1, 'maxLength': 40,
                      'not': {'pattern': '[\\r\\n]'},
                      'description': ('A short name of the route result on one line, '
                                      f'for example {example}.')},
            'assign': assignment, 'evidence_refs': refs(1), 'explanation': TEXT,
        }, required=['when', 'questionnaire_when', 'assign', 'evidence_refs', 'explanation'])
    if variable in CHAIN_VARIABLES:
        # CHANGED (2026-10-05, option B): lstatus too (CHAIN_VARIABLES). Its
        # find classifies it, and a route of a survey with no questionnaire
        # takes its chain from the data, as for the 16 other category
        # variables.
        # CHANGED (2026-10-05, the number routes): the three number route
        # variables too (CHAIN_VARIABLES).
        # CHANGED (2026-10-04, routes build, addition D): the chain source of
        # each route and the data steps of a chain from the data. Owner,
        # 2026-10-04: "if no questionnaire, then it should imply the route
        # based on the missing, or near missing responses ... in the
        # variables". A data step has no count: code counts it
        # (route_chain.step_counts), so a typed count fails this shape.
        # (2026-10-04: "lstatus keeps its schema; its fix waits for the
        # lstatus review." Option B is that fix.)
        result['data_step'] = obj({
            # CHANGED (2026-10-27, check audit): the two descriptions say why
            # to bind the question. A step with no matched binding gets a flag
            # on the card. It was refused.
            'question': {**TEXT, 'description': (
                'The question id that the step explains. Bind it, so that code '
                'can count the step.')},
            'given': {**TEXT, 'description': (
                'The question id of the filter before it. Bind it, so that code '
                'can count the step.')},
            'asked_if': {**arr(SCALAR, 1, uniqueItems=True), 'description': (
                'The stored codes of the given column after which the question '
                'is asked. Use skip_pattern to see who answered.')},
            'no_skip': {'const': True, 'description': (
                'The question is asked whatever the given answer. Say why in '
                'the reason.')},
            'reason': {'type': 'string', 'minLength': 1, 'maxLength': 200,
                       'not': {'pattern': '[\\r\\n]'},
                       'description': 'One line: why the data show this step.'},
        }, required=['question', 'given', 'reason'])
        route['properties']['chain_source'] = {
            'enum': ['questionnaire', 'data'], 'description': (
                'Where the chain of the route comes from: "questionnaire" (the '
                'printed chain, the default) or "data" (inferred from who '
                'answered, when no document prints the filter).')}
        route['properties']['data_steps'] = {
            **arr(ref('data_step'), 1), 'description': (
                'With chain_source "data": each step of the chain that no '
                'document prints. Code counts each step.')}
    result.update(route=route, interval=interval)
    if numeric_target(value):
        result['formula'] = formula_definition()
    return result


# CHANGED (2026-09-30, household fill): the owner ruled on 2026-09-30,
# "subnatid1 and urban ... should be coded at the household level, so if the
# same member dont have it then we should impute it." A variable whose policy
# has household_level gets the optional household fill step in its copy and
# recode shapes.
HOUSEHOLD_FILL_RULE = 'single_household_value'


def household_fill_shape():
    """The optional household fill step of a household-level variable."""
    return obj({
        'key_source_ids': {**refs(1), 'description': (
            'The exact assembled columns that identify the household, usually '
            'the row key without the person line number. List each column in '
            'sources with the kind raw_answer.')},
        'rule': {'const': HOUSEHOLD_FILL_RULE, 'description': (
            'A member with no value takes the one value that the other members '
            'of the household share. A member\'s own value never changes. A '
            'household whose members hold two or more values fills no member.')},
    }, description=(
        'Fill from the household after the copy or the recode. Use it when the '
        'variable is coded at the household level and some members have no '
        'value.'))


# CHANGED (2026-10-27, the card agent): the evidence kind of a part that the
# person directed, and the unmapped value that keeps a source code with no
# mapping row.
PERSON_INSTRUCTION = 'person_instruction'
KEEP_UNMAPPED = 'preserve_nonmissing_source'


def unmapped_schema(variable):
    """The schema of ``unmapped`` of a recode (Added 2026-10-27, the card
    agent). The schema allows KEEP_UNMAPPED for every variable, so the
    output schemas change once. validate_proposal still refuses it where
    recode_unmapped_rule gives missing_and_flag. A later build lets a
    construction that the person directed keep it."""
    rule = recode_unmapped_rule(variable)
    if rule == KEEP_UNMAPPED:
        return {'const': rule}
    return {'enum': [rule, KEEP_UNMAPPED]}


def recode_unmapped_rule(variable):
    """The rule for a recode row with no mapping, from the output schema.

    CHANGED (2026-09-30, B1 run loop): one function holds the rule, so the
    output schema and the executor use the same rule. An original industry
    code keeps a nonmissing source code that has no mapping row. Every other
    recode leaves it missing and counts it.
    """
    if str(variable).startswith('industry_orig'):
        return 'preserve_nonmissing_source'
    return 'missing_and_flag'


# CHANGED (2026-10-04, the rule check of potential_lf and nlfreason): the
# question roles of a route result. The check of build D2a found: "No code
# check enforces the order of the nlfreason routes or the exclusive-or of
# potential_lf." Code must know which bound question is the search question,
# which is the availability question, and which are the two reason
# questions. The fill names them in question_roles, and code counts the
# people whose code differs from the owner's rule (specialized_checks,
# the check labor_rule). The check is a flag with counts, never a fail and
# never a refusal. Owner, 2026-10-02: "It should just show me the numbers
# rather than deny the coding proposal". The field is optional, so a route
# result without it stays valid, and its card says that code cannot check
# the rule.
#
# CHANGED (2026-10-07, the later list, item i): underemployment too, with
# the one role wish (the question of the wish for more work). The later
# list: "no code flag for the underemployment rule". Owner, 2026-10-04:
# "Underemployment should basically be a question among the employed, who
# still want to work more work". The wish alone decides; availability is not
# a part of the rule.
RULE_ROLES = {
    'potential_lf': ('search', 'availability'),
    'nlfreason': ('availability_reason', 'search_reason', 'availability', 'search'),
    'underemployment': ('wish',),
}
_ROLE_CODE = {'type': ['string', 'number', 'boolean']}


def answer_role_shape(question, yes, no, *, nullable=False):
    """One yes-or-no question of question_roles: its question id, and the
    codes of yes and of no as the conditions test the question."""
    shape = obj({
        'question_id': {**TEXT, 'description': (
            f'The question id of {question}. It needs a matched binding.')},
        'yes': {**arr(_ROLE_CODE, 1, uniqueItems=True), 'description': (
            f'The codes of the answer "{yes}", as the conditions test the question.')},
        'no': {**arr(_ROLE_CODE, 1, uniqueItems=True), 'description': (
            f'The codes of the answer "{no}", as the conditions test the question.')},
    })
    if nullable:
        return {'oneOf': [{'type': 'null'}, shape], 'description': (
            f'{question[0].upper()}{question[1:]}, or null when the survey asks '
            'no such question.')}
    return shape


_SEARCH_QUESTION = ('the job search question, for example "Did you look for '
                    'work in the last four weeks?"')
_AVAILABILITY_QUESTION = ('the availability question, for example "Could you '
                          'start work within two weeks?"')
_WISH_QUESTION = ('the question of the wish for more work, for example "Would you '
                  'like to work more hours?"')


def question_roles_shape(variable):
    """The optional field question_roles of the routes of potential_lf,
    nlfreason or underemployment, or None for another variable.

    CHANGED (2026-10-07, the later list, item i): underemployment names the
    question of the wish for more work (RULE_ROLES)."""
    search = ('looked for work', 'did not look for work')
    available = ('could start work', 'could not start work')
    if variable == 'potential_lf':
        return obj({
            'search': answer_role_shape(_SEARCH_QUESTION, *search),
            'availability': answer_role_shape(_AVAILABILITY_QUESTION, *available),
        }, description=(
            'The two bound questions of the owner\'s rule. Code computes the '
            'rule again from their answers and flags on the card the people '
            'with lstatus 3 whose potential_lf differs. It never changes a value.'))
    if variable == 'nlfreason':
        def reason(words):
            return {'type': ['string', 'null'], 'minLength': 1, 'description': (
                f'The question id of the reason {words}, or null when the survey '
                'asks no such question. It needs a matched binding.')}
        return obj({
            'availability_reason': reason('why the person could not start work'),
            'search_reason': reason('why the person did not look for work'),
            'availability': answer_role_shape(_AVAILABILITY_QUESTION, *available,
                                              nullable=True),
            'search': answer_role_shape(_SEARCH_QUESTION, *search, nullable=True),
        }, description=(
            'The bound questions of the owner\'s rule: the reason for no '
            'availability comes first, and the reason for no job search applies '
            'only to people who could start work and did not look. Bind the '
            'availability and the search questions also when no route reads '
            'them. Code counts the people whose nlfreason comes from the wrong '
            'question and flags them on the card. It never changes a value.'))
    if variable == 'underemployment':
        # CHANGED (2026-10-07, the later list, item i, round 1): wish names
        # one question or a list of questions. The check found that a survey
        # with two wish questions (more hours, another job) got a false flag,
        # because the role named only one of them.
        wish = answer_role_shape(_WISH_QUESTION, 'wants more work',
                                 'does not want more work')
        return obj({
            'wish': {'oneOf': [wish, arr(wish, 1)], 'description': (
                'One question of the wish for more work, or a list when the '
                'survey asks two or more (for example more hours and another '
                'job). The rule gives 1 when one answer is yes, 0 when every '
                'answer is no, and blank in every other case.')},
        }, description=(
            'The bound questions of the owner\'s rule: an employed person who wants '
            'more work (more hours, more work or another job) is underemployed, and '
            'the wish alone decides. Code computes the rule again from their answers '
            'and flags on the card the people with lstatus 1 whose underemployment '
            'differs. It never changes a value.'))
    return None


def strategy_shapes(variable, policy=None):
    common = {'evidence_refs':refs(1), 'explanation':TEXT}
    def shape(strategy, fields):
        return obj({'strategy':{'const':strategy}, **fields, **common})
    direct_copy_conversions = (
        ['identity', 'lossless_numeric'] if variable == 'lstatus'
        else ['identity', 'lossless_numeric', 'lossless_string']
    )
    shapes = {
        'verified_gld_variable_retained':shape('verified_gld_variable_retained',{
            'source_id':TEXT, 'alignment':obj({field:obj({'evidence_refs':refs(1),'finding':TEXT})
                                             for field in ['definition','universe','reference_period','codes_and_units']})}),
        'direct_copy':shape('direct_copy',{'source_id':TEXT,
                                          'conversion':{'enum':direct_copy_conversions}}),
        'recode_or_standardize':shape('recode_or_standardize',{'source_id':TEXT,
            'mapping':arr(obj({'source_codes':arr(SCALAR,1),'target':ref('value'),'evidence_refs':refs(1)}),1),
            # CHANGED (2026-10-27, the card agent): unmapped_schema.
            'unmapped':unmapped_schema(variable)}),
        'multi_question_construction':shape('multi_question_construction',{
            'routes':arr(ref('route'),1), 'assignment_policy':{'const':'first_conclusive_route'},
            'otherwise':{'const':'unresolved_missing'}, 'unknown_conditions':{'const':'preserve_unknown'}}),
        'calculation_or_derivation':shape('calculation_or_derivation',{'expression':ref('expression'),
            'input_units':arr(obj({'input':ref('input'),'unit_or_format':TEXT}),1)}),
        'classification_crosswalk':shape('classification_crosswalk',{'source_id':TEXT,
            'crosswalk_reference':TEXT, 'source_classification':TEXT, 'target_classification':TEXT,
            'mapping_direction':{'const':'source_to_target'},'ambiguous_matches':{'const':'flag_for_review'},
            'unmatched':{'const':'missing_and_flag'}}),
        'fixed_value_or_metadata':shape('fixed_value_or_metadata',{'value':ref('value'),'context_basis':TEXT}),
    }
    imputation = shape('imputation', {'method':{'enum':['age_band_median','interval_midpoint','donor_mean']},
        'band_source_id':TEXT, 'intervals':arr(ref('interval'),1), 'declared_imputation':{'const':True},
        'closed_band_rule':{'enum':['lower_integer_median','midpoint']},
        'open_upper_rule':{'const':'lower_bound'}, 'open_lower_rule':{'enum':['not_supported','zero_if_documented_nonnegative']},
        'donors':obj({'exact_source_id':TEXT,'group_source_ids':refs(),'minimum_donors':{'type':'integer','minimum':1},
                      'use_imputed_donors':{'const':False},'preserve_exact_reporters':{'const':True},
                      'fallback':{'enum':['bracket_rule','missing_and_flag']},
                      'approved_cell_collapses':arr(refs(1)), 'keep_within_interval':{'const':True}})})
    imputation['required'].remove('donors')
    imputation['allOf']=[{'if':{'properties':{'method':{'const':'donor_mean'}}},'then':{'required':['donors']},
                         'else':{'not':{'required':['donors']}}}]
    shapes['imputation']=imputation
    if isinstance(policy, dict) and policy.get('household_level') is True:
        # The step is optional, so it stays out of each shape's required list.
        for strategy in ('direct_copy', 'recode_or_standardize'):
            shapes[strategy]['properties']['household_fill'] = household_fill_shape()
    roles = question_roles_shape(variable)
    if roles is not None:
        # CHANGED (2026-10-04, the rule check of potential_lf and nlfreason):
        # the roles are optional, so they stay out of the required list.
        shapes['multi_question_construction']['properties']['question_roles'] = roles
    return shapes


def operation_shape(name, variable=None):
    """The output-schema shape of one operation of the closed set.

    CHANGED (2026-11-12, section 10): ``variable`` names the variable of the
    schema. The derivation of a second-job variable names its own detailed
    code (CODE_INPUTS). With no variable, the shape is the shape of the
    primary variable, as before.

    Added (2026-10-01, B2 new constructions). Each shape has the strategy
    and the operation as constants, the fields that code needs to run it,
    and the common fields evidence_refs and explanation. A code-only shape
    carries "x-code-only": true, so the fill can leave it out.
    """
    if name not in OPERATIONS:
        raise ValueError('Unknown operation: ' + str(name))
    operation = OPERATIONS[name]
    common = {'evidence_refs': refs(1), 'explanation': TEXT}
    head = {'strategy': {'const': operation.strategy},
            'operation': {'const': name}}
    if name in ('date_year', 'date_month'):
        part = 'year' if name == 'date_year' else 'month'
        shape = obj({**head, 'source_id': {**TEXT, 'description': (
            'The assembled column of the interview date. It must be a Stata '
            'daily date (%td) or datetime (%tc).')}, **common},
            description=(f'Code takes the {part} of a Stata date column. '
                         'Use it only for the interview date.'))
    elif name == 'pad_two_digit':
        shape = obj({**head, 'source_id': TEXT,
                     'width': {'type': 'integer', 'minimum': 2, 'maximum': 6,
                               'description': 'The full width of the code.'},
                     'width_basis': {'enum': list(WIDTH_BASES), 'description': (
                         'The evidence that decides the width, in this order: '
                         'documented (the column label, the codebook or the '
                         'coding box), storage_type (a number loses a leading '
                         'zero and keeps a trailing zero), short_code_pattern, '
                         'code_list, broad_crosstab. undecided: no evidence '
                         'decides.')},
                     'width_note': {'type': 'string', 'minLength': 1, 'maxLength': 40,
                                    'not': {'pattern': '[\\r\\n]'},
                                    'description': ('The evidence in a few words, for '
                                                    'example "column label".')},
                     **common},
                    description=('Code pads the code on the left with zeros to the '
                                 'width, takes the first two digits and adds "00" '
                                 '(the two-digit rule).'))
    elif name == 'pad_full':
        # Added (2026-10-01, B3, R1). The width is the width of the code
        # lists, so the result is a 4-digit code of the list.
        shape = obj({**head, 'source_id': TEXT,
                     'width': {'type': 'integer', 'const': FULL_DETAIL_WIDTH,
                               'description': 'The width of the code lists: 4.'},
                     'width_basis': {'enum': list(WIDTH_BASES), 'description': (
                         'The evidence that decides the width, in this order: '
                         'documented (the column label, the codebook or the '
                         'coding box), storage_type (a number loses a leading '
                         'zero and keeps a trailing zero), short_code_pattern, '
                         'code_list, broad_crosstab. undecided: no evidence '
                         'decides.')},
                     'width_note': {'type': 'string', 'minLength': 1, 'maxLength': 40,
                                    'not': {'pattern': '[\\r\\n]'},
                                    'description': ('The evidence in a few words, for '
                                                    'example "column label".')},
                     **common},
                    description=('Code pads the code on the left with zeros to the '
                                 'width 4 and keeps every digit (the full-detail '
                                 'rule). Use it only when every padded code is in '
                                 'the code list of the version.'))
    elif name == 'concatenate_padded':
        shape = obj({**head,
                     'parts': arr(obj({'source_id': TEXT,
                                       'role': {'enum': list(KEY_PART_ROLES)},
                                       'width': {'type': 'integer', 'minimum': 1,
                                                 'maximum': 32}}), 1),
                     'separator': {'const': '-'}, **common})
    elif name == 'join_text':
        # Added (2026-11-14, flag and do not block): the parts and a
        # separator, with no width and no padding.
        shape = obj({**head,
                     'parts': arr(obj({'source_id': TEXT}), 2, maxItems=8),
                     'separator': {'type': 'string', 'pattern': JOIN_SEPARATOR},
                     **common},
                    description=('Code joins the text of each source column in '
                                 'order, with the separator between them. A blank '
                                 'part gives a blank result.'))
    elif name == 'divide_by_periods':
        # Added (2026-10-01, B4b item 16): the weight rule.
        shape = obj({**head, 'source_id': TEXT,
                     'period_id': {**TEXT, 'description': (
                         'The period column of the key of prep (for example the '
                         'quarter).')},
                     **common},
                    description=('Code divides the source weight by k, the number of '
                                 'periods of period_id in the file. Use it for weight '
                                 'when the source is a weight for each period.'))
    elif name == 'band_midpoint':
        # Added (2026-10-01, B4b item 17): wage_no_compen from earnings bands.
        shape = obj({**head, 'source_id': TEXT,
                     'bands': arr(obj({'source_codes': arr(SCALAR, 1),
                                       'lower': {'type': 'number', 'minimum': 0},
                                       'upper': {'type': ['number', 'null'],
                                                 'minimum': 0}}), 1),
                     **common},
                    description=('Code gives each band code the midpoint of its band, '
                                 'and the lower bound to the open top band (upper '
                                 'null). A non-paid worker (approved '
                                 + operation_inputs(name, variable)[0] + ' 2) gets '
                                 '0. Use it only when the survey has no exact amount.'))
    elif name == 'crosswalk':
        # Added (2026-10-04, build D2b): the crosswalk step. variable_constraints
        # keeps the tables of the variable and binds the domain to the table.
        tables = '; '.join(f'{table.name} maps {table.source} to {table.target} '
                           f'({table.publisher})' for table in CROSSWALK_TABLES.values())
        shape = obj({**head, 'source_id': TEXT,
                     'table': {'enum': sorted(CROSSWALK_TABLES), 'description': (
                         'The bundled correspondence table: ' + tables + '.')},
                     'split_rule': {'const': CROSSWALK_SPLIT_RULE, 'description': (
                         'A source code with two or more target codes stays '
                         'missing and counts. The bundled tables hold no '
                         'weights.')},
                     **common},
                    description=('Code maps each source code through the bundled '
                                 'table: a text loses its first dot (01.11 is 0111), '
                                 'and a code of 1 to 4 digits is padded on the left '
                                 'to 4. A code with one target gets it. A split code '
                                 'and a code that is not in the table stay missing. '
                                 'A classification with no bundled table needs an '
                                 'unresolved proposal.'))
    elif name == 'household_count':
        # Added (2026-10-04, build D2a): hsize. Code writes this shape; the
        # fill never sees it (code-only).
        shape = obj({**head, 'key_variable': {'const': CODE_COUNTED['hsize']},
                     **common},
                    description=('Code counts the person records with the same '
                                 'approved hhid. Every person record counts. A '
                                 'record with a blank hhid gets no hsize.'))
    elif name == 'data_minimum':
        # Added (2026-10-05, the minimum ages from the data): minlaborage and
        # ed_mod_age. Code writes this shape; the fill never sees it
        # (code-only).
        shape = obj({**head, 'source_id': {**TEXT, 'description': (
                         'The column of the question: the first question of the '
                         'labour module for minlaborage, the school attendance '
                         'question for ed_mod_age.')},
                     'age_variable': {'const': DATA_MINIMUM_AGE}, **common},
                    description=('Code gives every row the youngest approved age '
                                 'with an answer in source_id. An answer is a value '
                                 'that is not blank and not a declared missing '
                                 'code. Code writes this shape when no document '
                                 'states the minimum age.'))
    elif name == 'arithmetic':
        # Added (2026-10-08, the arithmetic operation): the formula of the
        # four variables. Owner, 2026-10-08: "we need to be able to combine
        # months and years ... Then we need to be able to convert this".
        shape = obj({**head, 'formula': {**ref('formula'), 'description': (
                         'Ten node forms: a column, a number, add (2 or more terms), '
                         'subtract (2 terms), multiply (2 or more terms), divide (2 '
                         'terms), minimum (2 or more terms), maximum (2 or more terms), '
                         'round (a term and a step to) and floor (a term). Code '
                         'computes left to right.')},
                     **common},
                    description=('Code computes the value of each row from number '
                                 'columns with the formula. A declared missing code '
                                 'of a formula column gives a blank result, and a row '
                                 'with every formula column blank stays blank. Use it '
                                 'when the survey stores the value in parts or in '
                                 'another unit.'))
    elif name == 'isic_broad_group':
        shape = obj({**head,
                     'detail_variable': {'const': CODE_INPUTS[
                         second_job_name(variable, 'industrycat10')]},
                     'version': {'enum': list(ISIC_VERSIONS)}, **common})
    else:
        shape = obj({**head,
                     'detail_variable': {'const': CODE_INPUTS[
                         second_job_name(variable, 'occup')]},
                     'version': {'enum': list(ISCO_DERIVED_VERSIONS)}, **common})
    if operation.code_only:
        shape['x-code-only'] = True
    return shape


# CHANGED (2026-10-01, B4b item 17): the four problems of a band list of
# band_midpoint, in the order that validate_proposal and the executor test
# them. The executor (constructions.row_function) names the source column;
# validate_proposal gives a repairable refusal with the band locations.
BAND_PROBLEMS = {
    'two_bands': 'A band code is in two bands',
    'reversed': 'A band has its upper bound below its lower bound',
    'two_open': 'The bands have more than one open top band',
    'open_not_top': 'The open band is not the top band',
}


def _band_code_key(code):
    """The key of one band code: a number compares as a number (1 and 1.0
    are one code), a text compares exactly."""
    if isinstance(code, bool):
        return ('b', code)
    if isinstance(code, (int, float)):
        return ('n', float(code))
    return ('s', code) if isinstance(code, str) else ('o', repr(code))


def band_problem(bands):
    """The first problem of a band list as (kind, band indexes), or None.

    Added (2026-10-01, B4b item 17). A band code in two bands, an upper bound
    below its lower bound, more than one open top band (upper null), and an
    open band whose lower bound is below the upper bound of another band."""
    seen = {}
    for index, band in enumerate(bands):
        for code in band.get('source_codes') or []:
            key = _band_code_key(code)
            if key in seen and seen[key] != index:
                return 'two_bands', (seen[key], index)
            seen[key] = index
    for index, band in enumerate(bands):
        upper = band.get('upper')
        if upper is not None and upper < band.get('lower'):
            return 'reversed', (index,)
    open_bands = [index for index, band in enumerate(bands) if band.get('upper') is None]
    if len(open_bands) > 1:
        return 'two_open', tuple(open_bands)
    if open_bands:
        top = open_bands[0]
        for index, band in enumerate(bands):
            if index != top and band.get('upper') is not None \
                    and bands[top].get('lower') < band['upper']:
                return 'open_not_top', (top, index)
    return None


# CHANGED (2026-10-08, the arithmetic operation): the problems of a formula
# that the output schema cannot see, in the order that formula_problem
# tests them. Each one is a repairable refusal with its location in the
# formula. The multiplication by the number 0 gives one value to every
# person (for example 40 + 0 x h1), and a division by the number 0 gives a
# blank to every person.
# CHANGED (2026-10-27, check audit): the problems 'deep' and 'nodes' (the
# caps of 6 levels and 24 nodes) are gone. The four problems of Stata
# (STATA_EXPRESSION_COST and the two bounds after it) take their place.
FORMULA_PROBLEMS = {
    'form': 'A formula node is not one of the ten forms',
    'parts': 'The formula needs a column and an operator',
    'raw': 'A formula column must be a raw_answer source',
    'twice': 'A formula column has two units or two blank rules',
    'zero_term': 'A multiplication has the number 0 as a term',
    'zero_divisor': 'A division has the number 0 as its divisor',
    'stata_terms': (f'A minimum or a maximum has more than {STATA_FUNCTION_ARGUMENTS} '
                    'terms, and a Stata function takes no more'),
    'stata_size': 'The formula is too large for one Stata expression',
    'stata_numbers': (f'The formula has more than {STATA_EXPRESSION_NUMBERS} distinct '
                      'numbers, and one Stata expression holds no more'),
    'stata_guard': ('The formula has too many columns and missing codes for '
                    'the if condition of one Stata line'),
}
# The repair text of a problem of Stata size, after the message.
FORMULA_HINTS = {
    FORMULA_PROBLEMS['stata_size']: (
        'Stata writes each term of a minimum or a maximum two times. So each '
        'level of a minimum or a maximum in another one doubles the size. Use '
        'fewer of these levels, or fewer terms'),
}


def formula_kind(node):
    """The form of one formula node (FORMULA_FORMS), or None for a node
    outside the ten forms. The node must have exactly the keys of its form.

    Added (2026-10-08, the arithmetic operation)."""
    if not isinstance(node, dict):
        return None
    keys = set(node)
    if keys == {'source_id', 'unit', 'if_blank'}:
        return 'column'
    if keys == {'number'}:
        return 'number'
    if keys == {'round', 'to'}:
        return 'round'
    if keys == {'floor'}:
        return 'floor'
    if len(keys) == 1:
        name = next(iter(keys))
        if name in FORMULA_LISTS and isinstance(node[name], list):
            return name
    return None


def formula_terms(node):
    """The child nodes of one formula node, in order (Added 2026-10-08, the
    arithmetic operation)."""
    kind = formula_kind(node)
    if kind in ('round', 'floor'):
        return [node[kind]]
    if kind in FORMULA_LISTS:
        return list(node[kind])
    return []


def formula_columns(formula):
    """The column nodes of a formula in tree order, from left to right.
    ValueError for a node outside the ten forms (Added 2026-10-08, the
    arithmetic operation). The walk uses a stack, so a deep formula raises
    no RecursionError."""
    found = []
    stack = [formula]
    while stack:
        node = stack.pop()
        kind = formula_kind(node)
        if kind is None:
            raise ValueError('A formula node is not one of the ten forms')
        if kind == 'column':
            found.append(node)
        stack.extend(reversed(formula_terms(node)))
    return found


def _term_path(node, kind, index):
    return (kind,) if kind in ('round', 'floor') else (kind, index)


def _zero_number(node):
    return formula_kind(node) == 'number' and not isinstance(node['number'], bool) \
        and isinstance(node['number'], (int, float)) and node['number'] == 0


# The key of the missing value . in a set of the distinct numbers of Stata.
_STATA_MISSING = '.'


def _stata_number_cost(value, numbers):
    """The Stata cost of one number of the formula, as _stata_number writes
    it, and its entry in ``numbers``. A minus sign is an operator of its
    own, so -5 and 5 are one number."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 2
    number = float(value)
    numbers.add(abs(number))
    return 3 if repr(number).startswith('-') else 2


def formula_stata_size(formula, sources=None):
    """The size of the Stata line of a formula, as Stata counts it, with no
    text built: a dict of 'cost' and 'numbers' (the distinct numbers) of the
    expression after "=", and 'guard_cost' and 'guard_numbers' of the if
    condition. The if condition starts with the scope test (s == 1), as
    template_adapter writes it.

    Added (2026-10-27, check audit). The counts follow the text of
    constructions._stata_formula and constructions._arithmetic_lines. The
    comment of STATA_EXPRESSION_COST gives the cost of each part. The walk
    uses a stack and keeps the cost of each node once. So the time grows
    with the count of nodes, also for a deep minimum. ValueError for a node
    outside the ten forms."""
    cost = {}
    numbers = set()
    stack = [(formula, False)]
    while stack:
        node, ready = stack.pop()
        if id(node) in cost:
            continue
        kind = formula_kind(node)
        if kind is None:
            raise ValueError('A formula node is not one of the ten forms')
        children = formula_terms(node)
        if not ready:
            stack.append((node, True))
            stack.extend((child, False) for child in children if id(child) not in cost)
            continue
        parts = [cost[id(child)] for child in children]
        if kind == 'column':
            # cond(!missing(c), c, 0) for the rule zero, c for the rule blank
            value = 2
            if node['if_blank'] == 'zero':
                value = 12
                numbers.add(0.0)
        elif kind == 'number':
            value = _stata_number_cost(node['number'], numbers)
        elif kind == 'floor':
            value = parts[0] + 1
        elif kind == 'round':
            value = parts[0] + _stata_number_cost(node['to'], numbers) + 2
        elif kind in ('minimum', 'maximum'):
            # cond(((p1) >= .) | ((p2) >= .), ., min(p1, p2))
            value = 2 * sum(parts) + 4 * len(parts) + 5
            numbers.add(_STATA_MISSING)
        else:
            value = sum(parts) + len(parts) - 1
        cost[id(node)] = value
    names, rules = [], {}
    for node in formula_columns(formula):
        if node['source_id'] not in rules:
            names.append(node['source_id'])
            rules[node['source_id']] = node['if_blank']
    # (s == 1) is the first term
    guard_cost, guard_numbers, terms = 5, {1.0}, 1
    for name in names:
        source = sources.get(name) if isinstance(sources, dict) else None
        codes = source.get('missing_codes') if isinstance(source, dict) else None
        for code in codes if isinstance(codes, list) else ():
            if code is None or isinstance(code, (bool, str)):
                continue
            # (c != k)
            guard_cost += 3 + _stata_number_cost(code, guard_numbers)
            terms += 1
        if rules[name] == 'blank':
            # !missing(c)
            guard_cost += 6
            terms += 1
    # (!missing(c1) | !missing(c2)), then one & between two terms
    guard_cost += 7 * len(names) - 1
    terms += 1
    guard_cost += terms - 1
    return {'cost': cost[id(formula)], 'numbers': len(numbers),
            'guard_cost': guard_cost, 'guard_numbers': len(guard_numbers)}


def formula_problem(formula, sources):
    """The first problem of a formula as (message, location in the formula,
    ids), or None.

    Added (2026-10-08, the arithmetic operation). The location is a path of
    form names and term indexes from the formula. ``sources`` maps each
    source id to its source. The output schema already holds the ten forms,
    the term counts and the bound of a number, and the walk of
    validate_proposal refuses a column outside sources."""
    found = []
    stack = [(formula, ())]
    while stack:
        node, path = stack.pop()
        kind = formula_kind(node)
        if kind is None:
            return FORMULA_PROBLEMS['form'], path, ()
        found.append((node, path, kind))
        children = formula_terms(node)
        stack.extend((child, path + _term_path(node, kind, index))
                     for index, child in reversed(list(enumerate(children))))
    kinds = {kind for _node, _path, kind in found}
    if 'column' not in kinds or not kinds - {'column', 'number'}:
        return FORMULA_PROBLEMS['parts'], (), ()
    seen = {}
    for node, path, kind in found:
        if kind != 'column':
            continue
        name = node['source_id']
        source = sources.get(name) if isinstance(sources, dict) else None
        if isinstance(source, dict) and source.get('kind') != 'raw_answer':
            return FORMULA_PROBLEMS['raw'], path, (name,)
        rule = (node['unit'], node['if_blank'])
        if name in seen and seen[name] != rule:
            return FORMULA_PROBLEMS['twice'], path, (name,)
        seen.setdefault(name, rule)
    for node, path, kind in found:
        if kind == 'multiply':
            for index, term in enumerate(node['multiply']):
                if _zero_number(term):
                    return FORMULA_PROBLEMS['zero_term'], path + ('multiply', index), ()
        if kind == 'divide' and _zero_number(node['divide'][1]):
            return FORMULA_PROBLEMS['zero_divisor'], path + ('divide', 1), ()
    # CHANGED (2026-10-27, check audit): the bounds of Stata on the line
    # (STATA_EXPRESSION_COST). Each one is a repairable refusal, as before.
    # The render (constructions._arithmetic_lines) and the Python half call
    # this function first, so neither builds the text of a formula that
    # Stata cannot run.
    for node, path, kind in found:
        if kind in ('minimum', 'maximum') and len(node[kind]) > STATA_FUNCTION_ARGUMENTS:
            return FORMULA_PROBLEMS['stata_terms'], path, ()
    size = formula_stata_size(formula, sources)
    if size['cost'] > STATA_EXPRESSION_COST:
        return FORMULA_PROBLEMS['stata_size'], (), ()
    if size['numbers'] > STATA_EXPRESSION_NUMBERS:
        return FORMULA_PROBLEMS['stata_numbers'], (), ()
    if size['guard_cost'] > STATA_EXPRESSION_COST \
            or size['guard_numbers'] > STATA_EXPRESSION_NUMBERS:
        return FORMULA_PROBLEMS['stata_guard'], (), ()
    return None


def policy_operations(variable, policy, *, value_schema=None):
    """The operations of one policy, after the registry check.

    Domain-specific operations must be explicitly registered and allowed by
    the policy. Arithmetic is added for every numeric output, with its
    calculation strategy supplied by effective_policy during compilation.
    """
    names = policy.get('operations', []) if isinstance(policy, dict) else []
    if not isinstance(names, list) or len(set(names)) != len(names):
        raise ValueError('Invalid operations policy: ' + variable)
    for name in names:
        operation = OPERATIONS.get(name)
        if operation is None:
            raise ValueError(f'Unknown operation {name} in the policy of {variable}')
        if not operation_supports(name, variable, value_schema=value_schema):
            raise ValueError(f'The operation {name} is not registered for {variable}')
        if name != 'arithmetic' and operation.strategy not in policy.get('allowed_strategies', []):
            raise ValueError(f'The operation {name} needs the strategy '
                             f'{operation.strategy}, which {variable} does not allow')
    names = list(names)
    if operation_supports('arithmetic', variable, value_schema=value_schema) \
            and 'arithmetic' not in names:
        names.append('arithmetic')
    return names


def domain_shape(variable, policy):
    if variable == 'age':
        return obj({'source_form':{'enum':['exact_age_years','age_from_dates','age_band_years']},
                    'unit':{'const':'years'},
                    'preferred_sources_unavailable':arr(obj({'source_form':{'enum':['exact_age_years','age_from_dates']},
                                                          'reason':TEXT,'evidence_refs':refs(1)})),
                    'date_evidence':obj({'birth_inputs':arr(ref('input'),1),'interview_inputs':arr(ref('input'),1),
                                         'formats':TEXT,'interview_reference_date':TEXT,'age_calculation_rule':TEXT})},
                   required=['source_form','unit','preferred_sources_unavailable'])
    # CHANGED (2026-11-12, section 10): the wage pair of the second job
    # has the same domain. It names its own pair and the job "secondary".
    if primary_of(variable) == 'wage_no_compen':
        return obj({'currency':TEXT,'monetary_scale':TEXT,'amount_reference_unit':TEXT,
                    'paired_unit_variable':{'const':second_job_name(variable, 'unitwage')},
                    'job':{'const':'secondary' if variable in SECOND_JOB else 'primary'},
                    'reference_family':{'const':'seven_day'},'keep_valid_exact_amounts':{'const':True},
                    'included_component_source_ids':refs(1),'excluded_components_reason':TEXT})
    if primary_of(variable) == 'unitwage':
        return obj({'paired_amount_variable':{'const':second_job_name(variable, 'wage_no_compen')},
                    'period_evidence_refs':refs(1),
                    'missing_when_amount_missing':{'const':True}})
    if variable == 'lstatus':
        # CHANGED (2026-09-29, check cleanup): the domain keeps only the
        # own-use treatment, because the card shows it. No code read the
        # restated ICLS fields.
        return obj({'own_use_production':obj({'treatment':TEXT})})
    if variable == 'subnatidsurvey':
        # CHANGED (2026-09-30, household fill): the owner deferred
        # subnatidsurvey, so no build uses this branch now. It stays for the
        # day the owner restores the variable.
        intersection = obj({
            'used':{'type':'boolean'},
            'supported_by_design':{'type':'boolean'},
            'dimensions':arr(TEXT, uniqueItems=True),
            'evidence_refs':refs(),
        }, allOf=[{
            'if':{'properties':{'used':{'const':True}}},
            'then':{'properties':{
                'supported_by_design':{'const':True},
                'dimensions':{'minItems':2},
                'evidence_refs':{'minItems':1},
            }},
            'else':{'properties':{
                'supported_by_design':{'const':False},
                'dimensions':{'maxItems':0},
                'evidence_refs':{'maxItems':0},
            }},
        }])
        return obj({'representative_level':TEXT,
                    'representative_dimensions':arr(TEXT,1,uniqueItems=True),
                    'design_evidence_refs':refs(1),
                    'component_source_ids':refs(),
                    'identifiable_level_not_assumed_representative':{'const':True},
                    'intersection':intersection,
                    'explanation':TEXT})
    if variable in ('t_hours_others','t_hours_total'):
        coverage = ('excluding_primary_and_secondary' if variable == 't_hours_others'
                    else 'all_jobs')
        excluded = (arr({'enum':['primary','secondary']},2,uniqueItems=True,maxItems=2)
                    if variable == 't_hours_others' else arr(TEXT,maxItems=0))
        return obj({'job_coverage':{'const':coverage},
                    'component_source_ids':refs(1),
                    'excluded_job_scopes':excluded,
                    'source_reference_period':{
                        'enum':['seven_day','last_12_months','mixed_documented_periods']},
                    'target_reference_period':{'const':'annual'},
                    'target_interpretation':{
                        'enum':['annualized_from_seven_day_recall','reported_last_12_month_hours',
                                'reviewed_survey_specific_resolution']},
                    'annualization':obj({'source_unit':TEXT,
                                         'output_unit':{'const':'annual_hours'},
                                         'factor':{'type':'number','exclusiveMinimum':0},
                                         'basis':TEXT,
                                         'evidence_refs':refs(1)}),
                    'missing_component_treatment':{
                        'enum':['missing_and_flag','documented_zero']},
                    'double_count_treatment':{'const':'deduplicate_or_flag'},
                    'official_ambiguity_acknowledged':{'const':True},
                    'coverage_explanation':TEXT})
    if variable == 'njobs':
        maximum = {'type':['integer','null'],'minimum':1}
        maximum_evidence = refs()
        return obj({'job_definition':TEXT,
                    'reference_periods_included':arr(TEXT,1,uniqueItems=True),
                    'source_or_routing':{
                        'enum':['direct_total','job_records','questionnaire_routing']},
                    'routing_exhaustive':{'const':True},
                    'documented_maximum':maximum,
                    'documented_maximum_evidence_refs':maximum_evidence,
                    'all_jobs_included':{'const':True},
                    'double_count_treatment':{'const':'deduplicate_or_flag'},
                    'outside_employed_universe':{'const':'missing'},
                    'evidence_refs':refs(1)}, allOf=[{
                        'if':{'properties':{'documented_maximum':{'type':'integer'}}},
                        'then':{'properties':{'documented_maximum_evidence_refs':{'minItems':1}}},
                        'else':{'properties':{'documented_maximum_evidence_refs':{'maxItems':0}}},
                    }])
    if variable.startswith('industry_orig'):
        return obj({'selected_source_id':TEXT,
                    'preserve_original_codes':{'const':True},
                    'zero_handling':obj({
                        'treatment':{'enum':['not_observed','preserve_as_observed_code',
                                             'documented_missing_code']},
                        'evidence_refs':refs(1),
                        'explanation':TEXT,
                    })})
    if variable.startswith(('industrycat_isic','occup_isco')):
        is_industry = variable.startswith('industry')
        candidate_representations = (['numeric','section_letter','broad_category']
                                     if is_industry else ['numeric','broad_category'])
        coding_representations = (['numeric','section_letter'] if is_industry else ['numeric'])
        candidate = obj({
            'id':TEXT,
            'source_id':TEXT,
            'role':{'enum':['coding_candidate','triangulation_only']},
            'transformation':{'enum':['as_documented','restore_documented_width',
                                      'right_pad_documented_group','take_supported_prefix',
                                      'two_digit_fallback','section_letter',
                                      'documented_crosswalk']},
            'representation':{'enum':candidate_representations},
            'target_detail_digits':{'type':['integer','null'],'minimum':1,'maximum':4},
            'assessment':{'enum':['supported','invalid_after_supported_formats',
                                   'contradicted_by_documentation']},
            'evidence_refs':refs(1),
            'explanation':TEXT,
        }, allOf=[{
            'if':{'properties':{'role':{'const':'triangulation_only'}}},
            'then':{'properties':{'representation':{'const':'broad_category'},
                                   'target_detail_digits':{'type':'null'}}},
            'else':{'properties':{'representation':{'enum':coding_representations}},
                    'allOf':[{
                        'if':{'properties':{'representation':{'const':'numeric'}}},
                        'then':{'properties':{'target_detail_digits':{
                            'type':'integer','minimum':2,'maximum':4}}},
                        'else':{'properties':{'target_detail_digits':{'type':'null'}}},
                    }]},
        }])
        higher_detail_review = obj({
            'detail_digits':{'type':'integer','minimum':2,'maximum':4},
            'status':{'enum':['not_available','invalid_after_supported_formats',
                              'contradicted_by_documentation']},
            'candidate_ids':refs(),
            'evidence_refs':refs(1),
            'explanation':TEXT,
        }, allOf=[{
            'if':{'properties':{'status':{'const':'not_available'}}},
            'then':{'properties':{'candidate_ids':{'maxItems':0}}},
            'else':{'properties':{'candidate_ids':{'minItems':1}}},
        }])
        return obj({'system':{'const':'ISIC' if is_industry else 'ISCO'},
                    'target_revision':{'enum':['isic_2','isic_3','isic_3.1','isic_4'] if is_industry else ['isco_1968','isco_1988','isco_2008']},'revision_evidence_refs':refs(1),
                    'crosswalk':obj({'availability':{'enum':['available','not_found','not_needed']},
                                     'reference':{'type':['string','null']},'reason':TEXT}),
                    'inspection_request':obj({'all_distinct_codes':{'const':True},
                        'digit_levels':arr({'type':'integer','minimum':1,'maximum':4},0,uniqueItems=True),
                        'reference_revisions':refs(1),'count_distinct_and_record_matches':{'const':True},
                        'test_prefix_consistency':{'const':True},'check_within_person_detail':{'const':True},
                        'preserve_leading_zeros':{'const':True},
                        'test_documented_candidate_formats':{'const':True}}),
                    'representation':{'enum':['numeric','section_letter'] if is_industry else ['numeric']},
                    'accepted_detail_digits':{'type':['integer','null'],'minimum':2,'maximum':4},
                    'source_selection':obj({
                        'policy':{'const':'most_detailed_supported'},
                        'all_sources_reviewed':{'const':True},
                        'candidates':arr(candidate,1),
                        'selected_candidate_id':TEXT,
                        'higher_detail_reviews':arr(higher_detail_review),
                    }),
                    'detail_policy':{'const':'most_detailed_supported_then_uniform_two_digit_fallback'}}, allOf=[{
                        'if':{'properties':{'representation':{'const':'section_letter'}}},
                        'then':{'properties':{'accepted_detail_digits':{'type':'null'},
                                              'inspection_request':{'properties':{'digit_levels':{'maxItems':0}}}}},
                        'else':{'properties':{'accepted_detail_digits':{'type':'integer'},
                                              'inspection_request':{'properties':{'digit_levels':{'minItems':1}}}}}
                    }])
    return obj({})


def variable_constraints(variable):
    constraints=[]
    def on(strategy, then):
        return {'if':{'properties':{'construction':{'type':'object','properties':{'strategy':{'const':strategy}},'required':['strategy']}}},'then':then}
    if variable == 'age':
        for strategy in ['direct_copy','verified_gld_variable_retained','recode_or_standardize']:
            constraints.append(on(strategy,{'properties':{'domain':{'properties':{'source_form':{'const':'exact_age_years'}}}}}))
        constraints.append(on('direct_copy',{'properties':{'construction':{'properties':{'conversion':{'enum':['identity','lossless_numeric']}}}}}))
        date_calculation = on('calculation_or_derivation',{'properties':{
            'construction':{'properties':{'expression':{'properties':{'operator':{'const':'age_at_interview'}},'required':['operator']}}},
            'domain':{'properties':{'source_form':{'const':'age_from_dates'},'preferred_sources_unavailable':{
                'contains':{'properties':{'source_form':{'const':'exact_age_years'}}}}},'required':['date_evidence']}}})
        date_calculation['if']['properties']['construction']['required'].append('expression')
        constraints.append(date_calculation)
        # A numeric age conversion starts from observed age, while the
        # separate legacy date expression retains its date-evidence rules.
        constraints.append({
            'if': {'properties': {'construction': {'type': 'object',
                'properties': {'operation': {'const': 'arithmetic'}},
                'required': ['operation']}}},
            'then': {'properties': {'domain': {'properties': {
                'source_form': {'const': 'exact_age_years'}}}}},
        })
        constraints.append(on('imputation',{'properties':{
            'construction':{'properties':{'method':{'const':'age_band_median'},'closed_band_rule':{'const':'lower_integer_median'},
                                          'open_lower_rule':{'const':'not_supported'},'intervals':{'items':{'properties':{'lower':{'type':'integer','minimum':0},'upper':{'type':['integer','null'],'minimum':0}}}}}},
            'domain':{'properties':{'source_form':{'const':'age_band_years'},'preferred_sources_unavailable':{'allOf':[
                {'contains':{'properties':{'source_form':{'const':'exact_age_years'}}}},
                {'contains':{'properties':{'source_form':{'const':'age_from_dates'}}}}]}}}}}))
    if primary_of(variable) == 'wage_no_compen':
        constraints.append(on('imputation',{'properties':{'construction':{'properties':{
            'method':{'enum':['interval_midpoint','donor_mean']},'closed_band_rule':{'const':'midpoint'}}}}}))
    if variable.startswith(('industrycat_isic','occup_isco')):
        constraints.append({'if':{'properties':{'status':{'enum':['proposed','partial']},'domain':{
            'properties':{'crosswalk':{'properties':{'availability':{'const':'available'}}}}}}},
            'then':{'properties':{'construction':{'properties':{'strategy':{'const':'classification_crosswalk'}}},
                                  'domain':{'properties':{'crosswalk':{'properties':{'reference':TEXT}}}}}}})
    if variable in OPERATIONS['pad_two_digit'].variables:
        # CHANGED (2026-10-01, B2 new constructions): the two-digit rule
        # gives four-digit codes with "00" at the end, so the declared detail
        # is two numeric digits.
        constraints.append({
            'if': {'properties': {'construction': {
                'type': 'object', 'properties': {'operation': {'const': 'pad_two_digit'}},
                'required': ['operation']}}},
            'then': {'properties': {'domain': {'properties': {
                'representation': {'const': 'numeric'},
                'accepted_detail_digits': {'const': 2}}}}},
        })
    if variable in OPERATIONS['pad_full'].variables:
        # CHANGED (2026-10-01, B3, R1): the full-detail rule keeps every
        # digit of a 4-digit code, so the declared detail is four numeric
        # digits.
        constraints.append({
            'if': {'properties': {'construction': {
                'type': 'object', 'properties': {'operation': {'const': 'pad_full'}},
                'required': ['operation']}}},
            'then': {'properties': {'domain': {'properties': {
                'representation': {'const': 'numeric'},
                'accepted_detail_digits': {'const': FULL_DETAIL_WIDTH}}}}},
        })
    if variable in OPERATIONS['crosswalk'].variables:
        # CHANGED (2026-10-04, build D2b): a crosswalk names a bundled table of
        # the variable. The domain declares a 4-digit numeric result, the
        # crosswalk as available with the table as its reference, and the
        # target version of the table.
        tables = [table for table in CROSSWALK_TABLES.values()
                  if table.variable == primary_of(variable)]
        crosswalk = {'type': 'object', 'properties': {'operation': {'const': 'crosswalk'}},
                     'required': ['operation']}
        constraints.append({
            'if': {'properties': {'construction': crosswalk}},
            'then': {'properties': {
                'construction': {'properties': {
                    'table': {'enum': [table.name for table in tables]}}},
                'domain': {'properties': {
                    'representation': {'const': 'numeric'},
                    'accepted_detail_digits': {'const': FULL_DETAIL_WIDTH},
                    'crosswalk': {'properties': {
                        'availability': {'const': 'available'}}}}}}},
        })
        for table in tables:
            constraints.append({
                'if': {'properties': {'construction': {
                    'type': 'object', 'properties': {
                        'operation': {'const': 'crosswalk'},
                        'table': {'const': table.name}},
                    'required': ['operation', 'table']}}},
                'then': {'properties': {'domain': {'properties': {
                    'target_revision': {'const': table.target},
                    'crosswalk': {'properties': {
                        'reference': {'const': table.name}}}}}}},
            })
    if variable.startswith('occup_isco'):
        four_digits={'type':'string','pattern':r'^[0-9]{4}$'}
        literal_guard = {
            'value': four_digits,
            'mapping': {'items': {'properties': {'target': four_digits}}},
            'routes': {'items': {'properties': {'assign': {'properties': {'value': four_digits}}}}},
        }
        modern_revision = {'type':'object', 'properties':{
            'target_revision':{'enum':['isco_1988','isco_2008']}}, 'required':['target_revision']}
        constraints.append({
            'if': {'properties': {'domain': modern_revision}},
            'then': {'properties': {'construction': {'properties': literal_guard}}},
        })
    return constraints


def build_pair(variable, policy, metadata, sections, provenance, table_row):
    if not policy['allowed_strategies'] or set(policy['allowed_strategies']) - set(STRATEGIES):
        raise ValueError('Invalid strategy policy: ' + variable)
    metadata_overrides = policy.get('metadata_overrides', {})
    effective_metadata = {**metadata, **metadata_overrides}
    value = target_value(effective_metadata)
    value.update(policy.get('literal_constraints',{}).get('schema',{}))
    policy = effective_policy(policy, value)
    # CHANGED (2026-10-07, the later list, item g): a route of firmsize_u may
    # give a blank (BLANK_ROUTE_VARIABLES), so the contract lets its route
    # value be null too. Every other value of the variable stays a number.
    route_value = ({'anyOf': [ref('value'), {'type': 'null'}]}
                   if variable in BLANK_ROUTE_VARIABLES else ref('value'))
    construction_guard = {'type':['object','null'],'required':['strategy'],'properties':{
        'strategy':{'enum':policy['allowed_strategies']}, 'value':ref('value'),
        'mapping':{'items':{'properties':{'target':ref('value')}}},
        'routes':{'items':{'properties':{'assign':{'properties':{'variable':{'const':variable},'value':route_value}}}}}}}
    contract = {'$schema':DRAFT,'$id':'urn:gld:contract:' + variable + ':1',
        'title':'GLD ' + variable + ' proposal contract','type':'object',
        'required':['variable','status','construction'],
        'properties':{'variable':{'const':variable},'status':{'enum':['proposed','partial','unresolved']},'construction':construction_guard},
        '$defs':{'value':value}, 'allOf':variable_constraints(variable) + [{
            'if':{'properties':{'status':{'const':'unresolved'}}},
            'then':{'properties':{'construction':{'type':'null'}}},
            'else':{'properties':{'construction':{'type':'object'}}}
        }],
        'x-gld':{'schema_version':'1.0','source':provenance,'canonical_label':effective_metadata['canonical_label'],
            'module':metadata['module_id'],'unit_of_analysis':metadata['unit_of_analysis'],
            'data_type':effective_metadata['data_type'],'value_labels':effective_metadata.get('value_codes'),
            'prerequisites':metadata.get('prerequisites',[]),
            'related_variables':policy['related_variables'],
            'related_variables_semantics':'Semantic and consistency relationships only. They are not executable prerequisites and do not define proposal scheduling.',
            'source_binding_policy':metadata.get('binding'), 'family':policy['family'],
            'literal_constraint_basis':policy.get('literal_constraints'),
            # CHANGED (2026-10-27, the card agent): POLICY_PRECEDENCE puts the
            # person first, each contract gets BEST_SOURCE_REQUIREMENT, and
            # the guidance has no line of GENERIC_GUIDANCE_LINES.
            'policy_precedence':POLICY_PRECEDENCE,
            'allowed_strategies':policy['strategy_notes'],
            'semantic_requirements':[*policy['requirements'], dict(BEST_SOURCE_REQUIREMENT)],
            'guidance':contract_guidance(sections),'cautions':policy['cautions'], 'historical_observations':table_row,
            'enforcement_note':'Schema assertions bind shape, strategies and literal output domains. x-gld contains semantic obligations for model/human review, not assertions that software proved them. Historical frequencies are not permissions or verified availability.'}}
    if metadata_overrides:
        contract['x-gld']['guidance_metadata_overrides'] = metadata_overrides
    if policy.get('household_level') is True:
        contract['x-gld']['household_level'] = True
    # CHANGED (2026-10-01, B2 new constructions): the closed operations of the
    # variable, as build A added household_level.
    operations = policy_operations(variable, policy, value_schema=value)
    if operations:
        contract['x-gld']['operations'] = operations
    defs=definitions(variable,value)
    available_shapes=strategy_shapes(variable, policy)
    domain=domain_shape(variable,policy)
    input_revision = obj({
        'assembly_manifest': obj({'ref': TEXT, 'sha256': SHA256}),
        'assembled_dataset': obj({
            'ref': TEXT,
            'sha256': SHA256,
            'size': {'type': 'integer', 'minimum': 0},
        }),
    })
    compare_properties = {'provided_source_ids':refs(),
        'preserved_names':arr(obj({'source_id':TEXT,'name':TEXT})),
        'comparison':{'enum':['requested','not_possible','not_needed']},'reason':TEXT}
    preserve_and_compare = obj(compare_properties)
    if variable == 'lstatus':
        # CHANGED (2026-09-29, data logic): the checker compares each provided
        # classification with the result by code. The field is optional.
        preserve_and_compare = obj({**compare_properties, 'code_alignment': {
            **arr(ref('code_alignment')), 'description': (
                'For each provided classification, the stored codes that mean '
                'lstatus 1, 2 or 3. A code that is not listed means no status.')}},
            required=list(compare_properties))
    output_properties = {
        'schema_version':{'const':PROPOSAL_SCHEMA_VERSION},'variable':{'const':variable},'survey_id':TEXT,
        'input_revision': input_revision,
        'shared_payload_sha256': {
            **SHA256,
            'description': (
                'The runtime fills this field from the task. It binds the '
                'proposal to the exact shared section payload.'
            ),
        },
        'status':{'enum':['proposed','partial','unresolved']},
        'scope':obj({'row_unit':{'enum':['person','person_period','household','survey']},'applies_if':ref('condition'),
                     'reference_period':{'type':['string','null']}}),
        # CHANGED (2026-10-27, check audit): dependencies is optional. The
        # runtime writes the list from the proposal (proposal_transport.
        # _derive_dependencies), as the fill prompt says, so a submission that
        # leaves it out is no longer refused.
        'dependencies':{**refs(), 'description':("GLD outputs actually referenced by this "
                                                 "proposal's conditions or expressions. The "
                                                 "runtime fills this field from the proposal.")},
        'dependency_revisions':{
            'type':'object',
            'propertyNames':TEXT,
            'additionalProperties':{
                **SHA256,
                'description':'SHA-256 fingerprint of the approved result for the named proposal dependency.',
            },
        },
        'sources':arr(ref('source')), 'evidence':arr(ref('evidence')),
        'questions':arr(ref('question')), 'bindings':arr(ref('binding')),
        # CHANGED (2026-10-08, the arithmetic operation): a variable with
        # the operation arithmetic loses the expression form of
        # calculation_or_derivation, because it never ran. Age retains its
        # distinct legacy date-expression shape and the evidence it needs.
        'construction':{'oneOf':[{'type':'null'}]+[available_shapes[s] for s in policy['allowed_strategies']
                                                   if not (s == 'calculation_or_derivation'
                                                           and 'arithmetic' in operations
                                                           and variable != 'age')]
                        + [operation_shape(name, variable) for name in operations]},
        'domain':{'oneOf':[{'type':'null'},domain]},
        'preserve_and_compare':preserve_and_compare,
        'limitations':arr(obj({'affected_refs':refs(),'issue':TEXT,'needed_evidence':TEXT}))
    }
    output=obj(output_properties,
               required=[name for name in output_properties if name!='dependencies'])
    guards={k:copy.deepcopy(contract[k]) for k in ('type','required','properties','allOf')}
    output.update({'$schema':DRAFT,'$id':'urn:gld:output:' + variable + ':' + PROPOSAL_SCHEMA_VERSION,
        'title':'GLD '+variable+' agent output',
        'description':('Survey-specific proposal bound to one approved assembled dataset. Source ids are exact assembled column names; raw-file provenance stays in the assembly manifest. '
                       + ('Selected questions may supply executable routing evidence for the single construction object. ' if variable in QUESTION_INPUT_VARIABLES else 'Selected questions and bindings are supporting evidence only and cannot be executable inputs for this variable. ')
                       + 'Every executable GLD reference requires an approved-result fingerprint in dependency_revisions. No separate independently authored executable rule set. Unresolved is a valid answer.'),
        '$defs':defs,'allOf':[guards,{
            'if':{'properties':{'status':{'const':'unresolved'}}},
            'then':{'properties':{'construction':{'type':'null'},'domain':{'type':'null'},'limitations':{'minItems':1}}},
            'else':{'properties':{'construction':{'type':'object'},'domain':{'type':'object'},'evidence':{'minItems':1}}}
        },{'if':{'properties':{'status':{'const':'partial'}}},'then':{'properties':{'limitations':{'minItems':1}}}}],
        'x-contract':{'file':'../contract schema/contract_'+variable+'.json','source_sha256':provenance['sha256'],
                      'compiled_constraints':True,
                      'runtime_integration':('console_review' if variable == 'lstatus'
                                             else 'not_connected')}})
    return contract,output


def _check_build_scope(sources, policies, historical_rows):
    """Check the catalog scopes before a build writes any file.

    CHANGED (2026-09-30, household fill): the owner deferred subnatidsurvey
    on 2026-09-30. It is not in the 63-row historical table, because it was
    a restored variable. A deferred variable must now be in the historical
    table or have an entry in deferred_guidance_files.
    """
    scopes=catalog_scopes()
    deferred=set(scopes['deferred'])
    restorations=set(sources.get('catalog_scope_restorations',{}))
    guidance=set(sources.get('deferred_guidance_files',{}))
    if not deferred <= set(historical_rows) | guidance:
        raise ValueError('Deferred variable is absent from construction table '
                         'and has no deferred guidance file')
    if set(policies) != set(scopes['active']) or set(policies) != set(sources['files']):
        raise ValueError('Scope mismatch between sources and policies')
    if deferred & set(policies):
        raise ValueError('Deferred variables cannot have active policies')
    # CHANGED (2026-11-12, section 10): a variable that the owner added to
    # the catalog (catalog_scope_additions) may sit outside the historical
    # table too. wage_no_compen_2 and unitwage_2 are the two additions.
    additions=set(sources.get('catalog_scope_additions',{}))
    if set(policies) - set(historical_rows) != restorations | additions:
        raise ValueError('Only audited scope restorations and owner additions may sit '
                         'outside the historical table')
    # CHANGED (2026-10-01, B2 new constructions): every policy operation must
    # be a registered operation of the variable with an allowed strategy.
    # CHANGED (2026-11-12, section 10): a variable with no contract file yet
    # is new in this build. The arithmetic check reads the value of the
    # contract, so build_pair checks the operations of a new variable with
    # the value schema of its page.
    for variable, policy in policies.items():
        if (ROOT / 'contract schema' / f'contract_{variable}.json').is_file():
            policy_operations(variable, policy)


def build():
    sources=json.loads((ROOT/'schema-sources.json').read_text())
    policies=json.loads((ROOT/'schema-policies.json').read_text())
    with (ROOT/'construction-strategies.csv').open() as stream:
        historical_rows={r['gld_variable']:r for r in csv.DictReader(stream)}
    _check_build_scope(sources, policies, historical_rows)
    rows={}
    additions=sources.get('catalog_scope_additions',{})
    for variable in policies:
        rows[variable]=historical_rows.get(variable,{
            'gld_variable':variable,
            'historical_summary':'not_in_63_variable_table',
            'catalog_scope_basis':('added_by_owner_decision' if variable in additions
                                   else 'restored_after_false_automatic_exclusion'),
        })
    for folder,prefix in [('contract schema','contract_'),('output schema','output_')]:
        for path in (ROOT/folder).glob(prefix+'*.json'):
            if path.stem.removeprefix(prefix) not in rows:
                path.unlink()
    for variable,row in rows.items():
        metadata,sections,provenance=load_guidance(variable,sources)
        contract,output=build_pair(variable,policies[variable],metadata,sections,provenance,row)
        for folder,prefix,document in [('contract schema','contract_',contract),('output schema','output_',output)]:
            destination=ROOT/folder/(prefix+variable+'.json')
            destination.parent.mkdir(exist_ok=True)
            # CHANGED (2026-10-09, kb-lf-writes): LF line ends on every system.
            # A text write on Windows gives CRLF, and under "* text eol=lf"
            # git status then lists every contract as changed (K4 stopped at C0).
            with destination.open('w',encoding='utf-8',newline='\n') as stream:
                stream.write(json.dumps(document,ensure_ascii=False,indent=2)+'\n')
    print(f'Built {len(rows)} contracts and {len(rows)} output schemas.')


def _scalar_identity(value):
    """Keep JSON scalar types distinct while normalizing numeric equality."""
    from decimal import Decimal, InvalidOperation
    if value is None:
        return ('null', None)
    if isinstance(value, bool):
        return ('boolean', value)
    if isinstance(value, (int, float)):
        try:
            number = Decimal(str(value))
        except InvalidOperation:
            raise ValueError('Category values must be finite JSON scalars') from None
        if not number.is_finite():
            raise ValueError('Category values must be finite JSON scalars')
        return ('number', number.normalize())
    if isinstance(value, str):
        return ('string', value)
    raise ValueError('Category values must be JSON scalars')


# CHANGED (2026-09-30, fix 4): the owner ruled on 2026-09-29 that a rule error
# must name the rule, the item and the place to repair. A rule error of
# validate_proposal is a ProposalReferenceError. Its message names the ids of
# the items at fault, and its locations are the exact fields. An id is shown
# only in a short safe form. No data value or free model text is shown.
_SHOWN_ID = re.compile(r'[A-Za-z0-9_][A-Za-z0-9._-]{0,31}\Z')
MAX_SHOWN_IDS = 12


def shown_ids(ids):
    """Name model-written ids only when they have a short safe form.

    An id outside the pattern, or a value that is not a string, is counted
    and not shown. At most MAX_SHOWN_IDS ids are shown.
    """
    items = list(ids)
    shown = [item for item in items if isinstance(item, str)
             and _SHOWN_ID.fullmatch(item)][:MAX_SHOWN_IDS]
    rest = len(items) - len(shown)
    text = ', '.join(shown)
    if rest:
        text += (' and ' if text else '') + f'{rest} more'
    return text


def _fault(rule, locations, ids=(), then=''):
    """One reference fault as a pair of a message that names the ids and
    its exact locations as JSON pointers.

    Each location is a path of schema property names and array indexes.
    ``rule`` and ``then`` are fixed text. The ids pass through shown_ids.

    CHANGED (2026-10-27, check audit): it was _refuse, which raised the
    fault at once. validate_proposal now records each fault and raises one
    error for all of them (ProposalReferenceError.of_faults)."""
    named = shown_ids(ids)
    return (rule + (': ' + named if named else '') + ('. ' + then if then else ''),
            [_json_pointer(location) for location in locations])


_DEPENDENCY_RULE = 'Proposal dependencies must be exactly the referenced GLD outputs'
# CHANGED (2026-10-20, no quote rule): the flag of an industry_orig proposal
# that declares code 0 a documented missing code with no quoted document. It
# was a refusal. validate_proposal returns it in 'flags', and the card shows
# it in NOTES.
ZERO_NOT_QUOTED_FLAG = ('Code 0 of {column} is a documented missing code, but '
                        'no cited document quotes it.')
# CHANGED (2026-10-27, check audit): the needed_evidence of the limitations
# that the fill flags write (proposal_transport._record_fill_flags): the
# route flags and the flag of a proposal that cites no question. They were
# refusals of the fill. The card shows each such limitation as a flag in
# NOTES (proposal_review._note_lines). Owner, 2026-10-17: "checks flag,
# never block".
FILL_FLAG_EVIDENCE = 'A person checks this flag on the card.'


# ---------------------------------------------------------------------------
# the parts that the person directed (2026-10-27, the card agent marks)
# ---------------------------------------------------------------------------
#
# Added (2026-10-27, the card agent marks). Owner, 2026-10-26: "Override
# that! I'm already telling you what to do. Don't add a check on what I'm
# saying. I'm responsible for harmonization, not you." The agent marks each
# part that the person directed with an evidence item of kind
# person_instruction, and the part cites that item in its evidence_refs. A
# part is a mapping row, a route, a question record or the whole
# construction. A binding has no evidence_refs, so a binding is directed
# when the question record that it binds is directed. These functions read
# the proposal only, so the transport, the executor, the checker, the
# renderer, the export and the card all see the same mark. Code reads no
# word of a message.

# The fixed stand-in of a text pattern for a directed target of the right
# JSON type, by the start of the variable name (person_masked).
_PATTERN_STAND_INS = (('industry_orig', 'x'), ('industrycat_isic', 'A'),
                      ('occup_isco', '00'))


def person_marks(proposal):
    """One (evidence item, part pointers) pair for each person_instruction
    item that a part cites, in the order of the evidence. An item that no
    part cites is left out."""
    if not isinstance(proposal, dict):
        return []
    items = [item for item in proposal.get('evidence') or []
             if isinstance(item, dict) and item.get('kind') == PERSON_INSTRUCTION
             and isinstance(item.get('id'), str)]
    if not items:
        return []
    cited = {item['id']: [] for item in items}

    def cite(pointer, node):
        refs = node.get('evidence_refs') if isinstance(node, dict) else None
        found = []
        for ref in refs if isinstance(refs, list) else []:
            if isinstance(ref, str) and ref in cited:
                if pointer not in cited[ref]:
                    cited[ref].append(pointer)
                found.append(ref)
        return found

    construction = proposal.get('construction')
    if isinstance(construction, dict):
        cite('/construction', construction)
        for key in ('mapping', 'routes'):
            rows = construction.get(key)
            for index, row in enumerate(rows if isinstance(rows, list) else []):
                cite(f'/construction/{key}/{index}', row)
    question_refs = {}
    questions = proposal.get('questions')
    for index, question in enumerate(questions if isinstance(questions, list) else []):
        refs = cite(f'/questions/{index}', question)
        if refs and isinstance(question, dict) and isinstance(question.get('id'), str):
            question_refs.setdefault(question['id'], []).extend(refs)
    bindings = proposal.get('bindings')
    for index, binding in enumerate(bindings if isinstance(bindings, list) else []):
        qid = binding.get('question_id') if isinstance(binding, dict) else None
        for ref in question_refs.get(qid, []) if isinstance(qid, str) else []:
            if f'/bindings/{index}' not in cited[ref]:
                cited[ref].append(f'/bindings/{index}')
    return [(item, cited[item['id']]) for item in items if cited[item['id']]]


# Added (2026-11-15, the column types). Owner, 2026-11-15: "lets make sure
# nothing will interrupt that or no execution error would occur", then "yes
# lets do the fix as well". Code gives a text weight source the key
# conversion, and gives a code the type of its column when the change is
# lossless. The type of the column decides. No name and no word decides.
TEXT_TO_NUMBER = 'text_to_number'
_PLAIN_NUMBER = re.compile(r'[+-]?[0-9]+(?:[.][0-9]+)?', re.ASCII)
# A test of order compares texts in another order than numbers, so a
# number code of such a test on a text column stays as it is.
_ORDER_OPERATORS = frozenset({'lt', 'le', 'gt', 'ge'})


def _code_of_kind(value, kind):
    """``value`` in the type of a column of ``kind``, or ``value`` itself.

    A number for a text column gives the text of the number: 1 and 1.0 give
    "1", and 2.5 gives "2.5". A text for a number column gives a number
    only when the text, after a trim, is a plain number such as "1" or
    "2.5". None, a boolean and each other value stay."""
    if value is None or isinstance(value, bool):
        return value
    if kind == 'string' and isinstance(value, (int, float)):
        if isinstance(value, float):
            if value != value or value in (float('inf'), float('-inf')):
                return value
            return str(int(value)) if value.is_integer() else repr(value)
        return str(value)
    if kind == 'numeric' and isinstance(value, str):
        text = value.strip()
        if _PLAIN_NUMBER.fullmatch(text):
            return float(text) if '.' in text else int(text)
    return value


def match_column_types(proposal, column_types):
    """(proposal, changes): the proposal with the types of its columns, and
    one record for each column that code changed.

    1. A text source of weight or weight_q with no key conversion gets the
       key text_to_number, when a source_id of the construction names it.
       The record is {"column": c, "read_as_number": true}.
    2. A code that meets a source column (a missing code, a stored code of
       a binding, the value of a condition, a source code of a recode, a
       band or a code alignment, and the code of an interval) gets the type
       of the column (_code_of_kind). The record is {"column": c, "codes":
       n, "kind": k}, with n the number of different codes that changed.

    A source of a GLD dependency (derived_source) and a column with no
    type keep their codes. A proposal that needs no change comes back as
    the same object, so its bytes and its revision do not change. A changed
    proposal is a copy."""
    if not isinstance(proposal, dict) or not isinstance(column_types, dict) \
            or not column_types:
        return proposal, []
    result = copy.deepcopy(proposal)
    sources = result.get('sources') if isinstance(result.get('sources'), list) else []
    kinds = {}
    reads = []
    quiet = set()
    # The columns that the construction of a weight reads as numbers: each
    # source_id of the construction. The period column of divide_by_periods
    # (period_id) counts periods, so it reads text too and gets no key.
    numbers_read = set()

    def collect(node):
        if isinstance(node, list):
            for item in node:
                collect(item)
        elif isinstance(node, dict):
            if isinstance(node.get('source_id'), str):
                numbers_read.add(node['source_id'])
            for item in node.values():
                collect(item)

    collect(result.get('construction'))
    for source in sources:
        if not isinstance(source, dict) or not isinstance(source.get('id'), str) \
                or source.get('kind') == 'derived_source':
            continue
        kind = column_types.get(source['id'])
        if kind not in ('string', 'numeric'):
            continue
        if result.get('variable') in WEIGHT_VARIABLES and kind == 'string' \
                and 'conversion' not in source and source['id'] in numbers_read:
            source['conversion'] = TEXT_TO_NUMBER
            reads.append(source['id'])
        # The number read of the runtime reads each missing code of a source
        # with the key as a number. Its text form gets no record, because
        # the record of the key says what code did.
        if source.get('conversion') == TEXT_TO_NUMBER and kind == 'string':
            quiet.add(source['id'])
        kinds[source['id']] = kind
    changed = {}

    def fix(column, values, order=False):
        kind = kinds.get(column) if isinstance(column, str) else None
        if kind is None or not isinstance(values, list):
            return values
        out, moved = [], False
        for value in values:
            new = value if order and kind == 'string' else _code_of_kind(value, kind)
            if new is not value:
                changed.setdefault(column, set()).add(repr(value))
                moved = True
            out.append(new)
        if not moved:
            return values
        # Two codes such as 1 and "1" become one code.
        unique = []
        for value in out:
            if all(value != old or type(value) is not type(old) for old in unique):
                unique.append(value)
        return unique

    for source in sources:
        if isinstance(source, dict) and isinstance(source.get('missing_codes'), list):
            source['missing_codes'] = fix(source.get('id'), source['missing_codes'])

    def walk(node):
        if isinstance(node, list):
            for item in node:
                walk(item)
            return
        if not isinstance(node, dict):
            return
        reference = node.get('input')
        if isinstance(reference, dict) and 'operator' in node and 'value' in node:
            column = reference.get('source_id')
            value = node['value']
            order = node.get('operator') in _ORDER_OPERATORS
            if isinstance(value, list):
                node['value'] = fix(column, value, order)
            else:
                node['value'] = fix(column, [value], order)[0]
        column = node.get('source_id')
        for key in ('stored_codes', 'source_codes'):
            if isinstance(node.get(key), list):
                node[key] = fix(column, node[key])
        for key in ('mapping', 'bands'):
            for row in node.get(key) if isinstance(node.get(key), list) else []:
                if isinstance(row, dict) and isinstance(row.get('source_codes'), list):
                    row['source_codes'] = fix(column, row['source_codes'])
        for row in node.get('intervals') if isinstance(node.get('intervals'), list) else []:
            if isinstance(row, dict) and 'source_code' in row:
                row['source_code'] = fix(node.get('band_source_id'), [row['source_code']])[0]
        for key, item in node.items():
            if key != 'sources':
                walk(item)

    walk(result)
    if not reads and not changed:
        return proposal, []
    changes = [{'column': name, 'read_as_number': True} for name in reads]
    changes += [{'column': name, 'codes': len(codes), 'kind': kinds[name]}
                for name, codes in changed.items() if name not in quiet]
    return result, changes


def person_parts(proposal):
    """The JSON pointers of the parts that the person directed, each once,
    in the order of person_marks. An empty tuple for a proposal with no
    mark."""
    parts = []
    for _item, pointers in person_marks(proposal):
        parts += [pointer for pointer in pointers if pointer not in parts]
    return tuple(parts)


def directed(parts, pointer):
    """True when ``pointer`` is one of the directed ``parts`` or lies under
    one."""
    return any(pointer == part or pointer.startswith(part + '/') for part in parts or ())


def directed_targets(proposal, parts=None):
    """(pointer, path) of each target that a directed part sets: a mapping
    row target, a route assign value and a fixed construction value."""
    parts = person_parts(proposal) if parts is None else parts
    construction = proposal.get('construction') if isinstance(proposal, dict) else None
    if not parts or not isinstance(construction, dict):
        return []
    found = []
    if 'value' in construction and directed(parts, '/construction/value'):
        found.append(('/construction/value', ('construction', 'value')))
    rows = construction.get('mapping')
    for index, row in enumerate(rows if isinstance(rows, list) else []):
        if isinstance(row, dict) and 'target' in row \
                and directed(parts, f'/construction/mapping/{index}'):
            found.append((f'/construction/mapping/{index}/target',
                          ('construction', 'mapping', index, 'target')))
    routes = construction.get('routes')
    for index, route in enumerate(routes if isinstance(routes, list) else []):
        assign = route.get('assign') if isinstance(route, dict) else None
        if isinstance(assign, dict) and 'value' in assign \
                and directed(parts, f'/construction/routes/{index}'):
            found.append((f'/construction/routes/{index}/assign/value',
                          ('construction', 'routes', index, 'assign', 'value')))
    return found


def _json_family(value):
    """The JSON type of a value, with integer and number as one family."""
    if value is None:
        return 'null'
    if isinstance(value, bool):
        return 'boolean'
    if isinstance(value, (int, float)):
        return 'number'
    if isinstance(value, str):
        return 'string'
    return 'other'


def value_families(value_schema):
    """The JSON type families that a value schema accepts, or None when it
    names no type and no code list (every type)."""
    kinds = value_schema.get('type') if isinstance(value_schema, dict) else None
    if isinstance(kinds, str):
        kinds = [kinds]
    if isinstance(kinds, list):
        return {'number' if kind == 'integer' else str(kind) for kind in kinds}
    codes = value_schema.get('enum') if isinstance(value_schema, dict) else None
    if isinstance(codes, list) and codes:
        return {_json_family(code) for code in codes}
    return None


def _stand_in(value, value_schema, variable):
    """The value that the masked copy holds for one directed target: the
    value itself when the value schema accepts it, else the first code of
    the code list, the minimum or the maximum of the range, or a fixed
    example of the text pattern, of the same JSON type. A value of another
    JSON type keeps its value, so the schema still refuses it."""
    from jsonschema import Draft7Validator
    validator = Draft7Validator(value_schema)
    if validator.is_valid(value):
        return value
    family = _json_family(value)
    candidates = list(value_schema.get('enum') or [])
    candidates += [value_schema[key] for key in ('minimum', 'maximum')
                   if _json_family(value_schema.get(key)) == 'number']
    candidates += [text for name, text in _PATTERN_STAND_INS
                   if str(variable).startswith(name)]
    candidates += ['x', 'A', '00', 0, 1]
    for candidate in candidates:
        if _json_family(candidate) == family and validator.is_valid(candidate):
            return candidate
    return value


def person_masked(proposal, schema):
    """A copy of the proposal for the schema check, in which each directed
    target of the right JSON type holds a value that the value schema
    ($defs.value) accepts (_stand_in). The proposal itself when it has no
    directed target. A target of another JSON type keeps its value, so the
    schema check still refuses it: that refusal is the type fault."""
    targets = directed_targets(proposal)
    value_schema = ((schema or {}).get('$defs') or {}).get('value') \
        if isinstance(schema, dict) else None
    if not targets or not isinstance(value_schema, dict):
        return proposal
    masked = copy.deepcopy(proposal)
    for _pointer, path in targets:
        node = masked
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = _stand_in(node[path[-1]], value_schema, proposal.get('variable'))
    return masked


def directed_type_faults(proposal, schema):
    """The pointers of the directed targets whose JSON type the value schema
    does not accept. These keep the type refusal."""
    value_schema = ((schema or {}).get('$defs') or {}).get('value') \
        if isinstance(schema, dict) else None
    if not isinstance(value_schema, dict):
        return []
    families = value_families(value_schema)
    faults = []
    for pointer, path in directed_targets(proposal):
        node = proposal
        for key in path:
            node = node[key]
        if families is not None and _json_family(node) not in families:
            faults.append(pointer)
    return faults


def validate_proposal(proposal, available_columns=None, output_schema=None):
    """Check schema and references against an optional assembly inventory.

    ``available_columns`` is the exact column inventory from the approved
    assembled dataset. Raw answers and provided classifications must name one
    of those columns directly. Derived sources are checked when their upstream
    cards are materialized, so they are not required in the base inventory.
    Dependency revision keys and SHA-256 shapes are checked here; the caller
    must compare their values with its approved-result store before execution.
    This function makes no semantic-equivalence or execution claim.

    A fault in the proposal raises ProposalReferenceError with the ids of the
    items at fault and their exact locations. A plain ValueError remains only
    for a fault of the trusted caller input.

    CHANGED (2026-10-27, check audit): the error holds every reference fault
    of the proposal, with their count in ``count`` (ProposalReferenceError.
    of_faults). Before, the first fault raised, so a repair that fixed one
    fault met the next one and showed no progress. A check that needs an
    item that an earlier fault left out does not run, and a check that
    stops on such an item ends the walk with the faults that it found.
    """
    from jsonschema import Draft7Validator
    faults=[]
    def _refuse(rule, locations, ids=(), then=''):
        # The local form of _refuse records the fault, and the walk goes on.
        faults.append(_fault(rule, locations, ids, then))
    try:
        result=_validate_references(proposal, available_columns, output_schema,
                                    _refuse, Draft7Validator)
    except (KeyError, IndexError, TypeError, AttributeError, StopIteration):
        # A later check met an item that an earlier fault left out. The
        # faults of before are the answer. With no fault, the error is a
        # fault of the trusted caller input, as before.
        if not faults:
            raise
        result=None
    if faults:
        raise ProposalReferenceError.of_faults(faults)
    return result


def _validate_references(proposal, available_columns, output_schema, _refuse,
                         Draft7Validator):
    """The checks of validate_proposal. ``_refuse`` records one fault, and
    the checks go on. Added (2026-10-27, check audit): the body of
    validate_proposal moved here. Each check that the audit removed has its
    own CHANGED line below."""
    variable=proposal['variable']
    policies=json.loads((ROOT/'schema-policies.json').read_text())
    if variable not in policies:
        raise ValueError('Unknown GLD variable')
    schema=(copy.deepcopy(output_schema) if output_schema is not None else
            json.loads((ROOT/'output schema'/('output_'+variable+'.json')).read_text()))
    # Added (2026-11-04, the override question): a proposal with an override
    # limitation, which only code writes after a yes of the person, allows
    # the strategy of its construction against each rule that an override
    # covers (override_rules.schema_with_override). So the executor, the
    # template, the checker and the later fills honor the yes. A rule that
    # no override covers keeps its refusal. A proposal with no override keeps
    # the schema. Owner,
    # 2026-11-03: "if you say yes, then it will continue giving the proposal
    # based on what you said to the agent."
    try:
        from . import override_rules
    except ImportError:
        import override_rules
    schema=override_rules.schema_with_override(schema, proposal)
    Draft7Validator.check_schema(schema)
    # CHANGED (2026-10-27, the card agent marks): the schema checks the
    # masked copy (person_masked), so a target that the person directed may
    # lie outside the codes, the range or the pattern. A target of the wrong
    # JSON type keeps the refusal. Every check below reads the real
    # proposal, and it skips only the parts that the person directed
    # (person_parts). Owner, 2026-10-26: "Don't add a check on what I'm
    # saying."
    parts=person_parts(proposal)
    whole=directed(parts,'/construction')
    Draft7Validator(schema).validate(person_masked(proposal,schema) if parts else proposal)
    # CHANGED (2026-10-27, the card agent): the output schema allows
    # KEEP_UNMAPPED for every recode (unmapped_schema). The rule of the
    # variable still decides here, as the schema decided before, and the
    # refusal is repairable.
    # CHANGED (2026-10-27, the card agent marks): a construction that the
    # person directed may keep a code with no mapping row, or leave it
    # missing.
    construction=proposal.get('construction')
    if (isinstance(construction,dict)
            and construction.get('strategy')=='recode_or_standardize'
            and 'unmapped' in construction
            and construction['unmapped']!=recode_unmapped_rule(variable)
            and not (whole and construction['unmapped'] in (KEEP_UNMAPPED,'missing_and_flag'))):
        _refuse('The recode keeps a code with no mapping row',[('construction','unmapped')],(),
                'Set unmapped to '+recode_unmapped_rule(variable)
                +': a code with no mapping row stays missing')
    # CHANGED (2026-10-20, no quote rule): the flags of a check that does not
    # refuse, for the card. Each item holds a kind, a column, the locations
    # and a plain text.
    flags=[]
    def unique(items,field='id',path=()):
        result={}
        repeated=[]
        for index,item in enumerate(items):
            if item[field] in result:
                repeated.append(index)
            result[item[field]]=item
        if repeated:
            _refuse('Duplicate '+field,[path+(index,field) for index in repeated],
                    [items[index][field] for index in repeated
                     if isinstance(items[index][field],str)])
        return result
    source_list=proposal['sources']
    sources=unique(source_list,path=('sources',))
    evidence=unique(proposal['evidence'],path=('evidence',))
    questions=unique(proposal.get('questions',[]),path=('questions',))
    question_index={item['id']:index for index,item in enumerate(proposal.get('questions',[]))}
    # CHANGED (2026-10-27, check audit): dependencies is optional in the
    # output schema. A proposal with no list has no dependency.
    dependency_list=proposal.get('dependencies',[])
    declared_dependencies=set(dependency_list)
    known_dependencies=set().union(*(set(values) for values in catalog_scopes().values()))
    unknown_dependencies=[index for index,name in enumerate(dependency_list)
                          if name not in known_dependencies]
    if unknown_dependencies:
        _refuse('Unknown GLD dependency',[('dependencies',index) for index in unknown_dependencies],
                [dependency_list[index] for index in unknown_dependencies])
    revision_dependencies=set(proposal['dependency_revisions'])
    if revision_dependencies != declared_dependencies:
        missing=sorted(declared_dependencies-revision_dependencies)
        extra=sorted(revision_dependencies-declared_dependencies)
        detail=[]
        if missing:detail.append('missing revisions: '+shown_ids(missing))
        if extra:detail.append('extra revisions: '+shown_ids(extra))
        _refuse('Dependency revisions must match dependencies exactly ('+'; '.join(detail)+')',
                [('dependency_revisions',)])
    columns = set()
    if available_columns is not None:
        if isinstance(available_columns, (str, bytes)):
            raise ValueError('Assembly columns must be a collection of column names')
        try:
            columns = set(available_columns)
        except TypeError:
            raise ValueError('Assembly columns must be a collection of column names') from None
        if not all(isinstance(column, str) and column for column in columns):
            raise ValueError('Assembly columns must be nonempty strings')
        missing = [index for index, source in enumerate(source_list)
                   if source['kind'] != 'derived_source' and source['id'] not in columns]
        if missing:
            _refuse('Source is absent from the approved assembly',
                    [('sources', index, 'id') for index in missing],
                    [source_list[index]['id'] for index in missing])
    binding_list=proposal.get('bindings',[])
    bindings=unique(binding_list,'question_id',('bindings',))
    for index,binding in enumerate(binding_list):
        qid=binding['question_id']
        at=('bindings',index)
        if qid not in questions:
            _refuse('Unknown bound question',[at+('question_id',),('questions',)],[qid])
        unknown=[sid for sid in binding['source_ids'] if sid not in sources]
        if unknown:
            _refuse('Unknown binding source',[at+('source_ids',),('sources',)],unknown)
        # The code map needs the printed options of a known question.
        if qid not in questions:
            continue
        options={_scalar_identity(o['code']) for o in questions[qid]['options']}
        # CHANGED (2026-10-27, the card agent marks): the code map of a
        # binding that the person directed may name a code that the
        # question does not print. A code that the person names needs no
        # printed option.
        named=directed(parts,_json_pointer(at))
        for link_index,link in enumerate(binding['code_map']):
            link_at=at+('code_map',link_index)
            if link['source_id'] not in binding['source_ids']:
                _refuse('Invalid response-code binding of question',[link_at+('source_id',)],
                        [qid],'The code map names a source outside source_ids')
            if not named and _scalar_identity(link['question_code']) not in options:
                _refuse('Invalid response-code binding of question',
                        [link_at+('question_code',),('questions',question_index[qid],'options')],
                        [qid],'The code map names a code that the question does not print')
    missing_bindings=set()
    referenced_gld_variables={
        source_id for source_id, source in sources.items()
        if source['kind']=='derived_source'
    }
    for index,source in enumerate(source_list):
        if source['kind']=='derived_source' and source['id']==variable:
            _refuse('Variable depends on itself',[('sources',index,'kind')],[variable])
    unbound_locations=set()
    # CHANGED (2026-09-29, data logic): only the data logic needs matched
    # bindings. A question's applies_if and a route's questionnaire_when are
    # questionnaire logic. They may name a question that the data does not
    # hold. A data condition that uses a question without a matched binding
    # does not raise here. The walk records the question and the location of
    # its condition, and the caller decides.
    def walk(node, path=(), data=True, anchor=None):
        if isinstance(node,list):
            for index,child in enumerate(node):walk(child, path+(index,), data, anchor)
        elif isinstance(node,dict):
            operand=node.get('input',{})
            if 'operator' in node and 'value' in node and 'question_id' in operand:
                question=questions.get(operand['question_id'])
                if question and question['response_type'] in ('single_choice','multiple_choice'):
                    allowed=[o['code'] for o in question['options']]
                    tested=node['value'] if isinstance(node['value'],list) else [node['value']]
                    # A null tests a blank answer. It is not a claim that null
                    # is a printed questionnaire option.
                    # CHANGED (2026-09-29, check cleanup): null tests a blank
                    # answer in in and not_in too, as in eq and ne.
                    if node['operator'] in ('eq','ne','in','not_in'):
                        tested=[code for code in tested if code is not None]
                    # CHANGED (2026-10-27, the card agent marks): a condition
                    # of a directed route or question record, and the scope
                    # of a directed construction, may test a code that the
                    # question does not print.
                    named=(directed(parts,_json_pointer(path))
                           or (whole and path[:1]==('scope',)))
                    if not named and not all(code in allowed for code in tested):
                        _refuse('Unknown questionnaire response code in a condition on question',
                                [path+('value',),
                                 ('questions',question_index[operand['question_id']],'options')],
                                [operand['question_id']])
            for key,value in node.items():
                at=path+(key,)
                # CHANGED (2026-10-01, B4b item 16): the period column of
                # divide_by_periods must be a declared source too.
                if key=='source_id' or key in ('band_source_id','exact_source_id','period_id'):
                    if value not in sources:_refuse('Unknown source',[at,('sources',)],[value])
                elif key.endswith('source_ids'):
                    # CHANGED (2026-10-27, check audit): the source_ids of a
                    # binding have their own fault ("Unknown binding
                    # source") from the loop of the bindings. Before, that
                    # loop stopped first; now the walk goes on, and the
                    # fault would come twice.
                    unknown=[sid for sid in value if sid not in sources]
                    if unknown and not (path[:1]==('bindings',) and key=='source_ids'):
                        _refuse('Unknown source list',[at,('sources',)],unknown)
                elif key=='question_id' and set(node)=={'question_id'}:
                    location=anchor if anchor is not None else path
                    if value not in questions:
                        _refuse('Question input lacks evidence or binding' if data else
                                'Questionnaire condition names an unknown question',
                                [location,('questions',)],[value])
                    if data and (value not in bindings or bindings[value]['status']!='matched'):
                        missing_bindings.add(value)
                        unbound_locations.add(_json_pointer(location))
                elif key=='gld_variable':
                    referenced_gld_variables.add(value)
                    if value not in dependency_list:
                        _refuse('Undeclared GLD dependency',[at,('dependencies',)],[value])
                    if value==variable:_refuse('Variable depends on itself',[at],[value])
                elif key=='evidence_refs':
                    unknown=[item for item in value if item not in evidence]
                    if unknown:_refuse('Unknown evidence reference',[at,('evidence',)],unknown)
                questionnaire_logic = (
                    (len(path)==2 and path[0]=='questions' and key=='applies_if') or
                    (len(path)==3 and path[:2]==('construction','routes')
                     and key=='questionnaire_when'))
                child_anchor = (at if key in ('when','questionnaire_when','applies_if')
                                else anchor)
                walk(value, at, data and not questionnaire_logic, child_anchor)
    walk(proposal)
    # CHANGED (2026-09-30, fix 4): the dependency error names both sides. A
    # derived_source that dependencies does not list gets the location of its
    # kind and the two repairs. A declared dependency that nothing uses gets
    # its location in dependencies. Every source of kind derived_source counts
    # as a referenced GLD output.
    # CHANGED (2026-10-27, check audit): this rule names only the
    # derived_source ids. A gld_variable input that dependencies does not
    # list has its own fault ("Undeclared GLD dependency") from the walk
    # above. Before, the walk stopped at that fault, so this rule never named
    # it; now the walk goes on, and the fault would come twice.
    derived_ids={source['id'] for source in source_list
                 if source['kind']=='derived_source'}
    undeclared=sorted(derived_ids-declared_dependencies)
    # CHANGED (2026-10-01, B4b simulation fix F1): an approved GLD output
    # that the operation reads (operation_reads) counts as used. Before, a
    # band_midpoint proposal that listed empstat was refused, and on the GEO
    # simulation this used the only repair of wage_no_compen. The operation
    # still reads empstat when the proposal leaves it out.
    # CHANGED (2026-10-27, check audit): the transport now writes the list
    # from the proposal before this check (proposal_transport.
    # _derive_dependencies): it adds each used GLD output and drops each
    # unused name. So a submission of an agent never meets this rule. The
    # rule stays as the check of the other callers (the executor, the
    # checker and the template adapter read saved proposals), because an
    # undeclared GLD output has no pin of its approved result.
    reads=set(operation_reads(proposal))
    unused=[index for index,name in enumerate(dependency_list)
            if name not in referenced_gld_variables and name not in reads]
    if undeclared or unused:
        sentences=[_DEPENDENCY_RULE]
        locations=[]
        if undeclared:
            sentences += [
                'These derived_source ids are not in dependencies: '+shown_ids(undeclared),
                'A derived_source is a GLD variable that an earlier approved '
                'harmonization step produced',
                'For each, change its kind to raw_answer, or list it in dependencies']
            locations += [('sources',index,'kind') for index,source in enumerate(source_list)
                          if source['kind']=='derived_source' and source['id'] in undeclared]
        if unused:
            sentences += [
                'No condition, expression or derived_source uses these dependencies: '
                + shown_ids(dependency_list[index] for index in unused),
                'Remove each from dependencies and dependency_revisions']
            locations += [('dependencies',index) for index in unused]
            locations.append(('dependency_revisions',))
        _refuse('. '.join(sentences),locations)
    construction=proposal['construction']
    # CHANGED (2026-09-30, household fill): each household key is an
    # assembled column of kind raw_answer. A provided_classification key would
    # join the provided comparison of a recode, and a derived_source key is
    # not an assembled column. The walk above already refuses a key outside
    # sources, and the assembly check refuses a column that does not exist.
    fill=construction.get('household_fill') if isinstance(construction,dict) else None
    if isinstance(fill,dict):
        keys=set(fill.get('key_source_ids') or [])
        wrong=[index for index,source in enumerate(source_list)
               if source['id'] in keys and source['kind']!='raw_answer']
        if wrong:
            _refuse('A household key must be a raw_answer source',
                    [('sources',index,'kind') for index in wrong],
                    [source_list[index]['id'] for index in wrong])
    routes=construction.get('routes') if isinstance(construction,dict) else None
    for route_index,route in enumerate(routes or []):
        # CHANGED (2026-10-05, the number routes): the column whose value a
        # route gives is an assembled column of kind raw_answer. The walk
        # above already refuses a column outside sources.
        column=(route.get('assign') or {}).get('source_id')
        if isinstance(column,str) and column in sources \
                and sources[column]['kind']!='raw_answer':
            _refuse('A route column must be a raw_answer source',
                    [('construction','routes',route_index,'assign','source_id'),
                     ('sources',)],[column])
        # CHANGED (2026-10-27, check audit): the two refusals of a substitute
        # are gone: "Substitution names an unknown question" and "A provided
        # substitution needs a provided-classification source". A
        # substitute is a label of the card. It never reaches the executor
        # or the do-file, and the walk above still refuses a source id that
        # is not in sources. Owner, 2026-10-26: "Stop being so anal."
        # CHANGED (2026-10-04, routes build, addition D): the data steps of a
        # chain from the data. Each step names two questions with a matched
        # binding, so code can count it, and gives asked_if or no_skip. A
        # route with the chain source data has steps; another route has none.
        # CHANGED (2026-10-27, check audit): the refusals "A data step names
        # a question with no matched binding" and "A data step needs
        # asked_if or no_skip" are gone. A data step changes no value,
        # because the executor and the template never read it. The card
        # shows the counts of the step with a flag: "no column of a question
        # is in the data", or the people who answered anyway above the limit
        # (proposal_review.chain_step_lines). Owner, 2026-10-17: "checks
        # flag, never block". The binding rule of a data condition (a route
        # when) stays, because the do-file must run it.
        steps=route.get('data_steps') or []
        data_chain=route.get('chain_source')=='data'
        if data_chain and not steps:
            _refuse('A route with the chain source data needs data_steps',
                    [('construction','routes',route_index,'chain_source')])
        if steps and not data_chain:
            _refuse('data_steps need the chain source data',
                    [('construction','routes',route_index,'chain_source')])
        for step_index,step in enumerate(steps):
            at=('construction','routes',route_index,'data_steps',step_index)
            named=[step[key] for key in ('question','given')]
            unknown=[qid for qid in named if qid not in questions]
            if unknown:
                _refuse('A data step names an unknown question',[at,('questions',)],unknown)
            if step['question']==step['given']:
                _refuse('A data step needs two different questions',[at+('given',)],
                        [step['given']])
    # CHANGED (2026-10-01, B4b item 17, CHECKER K1): the interval block runs
    # only for an imputation with no operation. band_midpoint has the
    # strategy imputation and no intervals, so the block raised KeyError
    # 'intervals' and the fill could never accept it.
    if construction and construction['strategy']=='imputation' \
            and construction.get('operation')=='band_midpoint':
        found=band_problem(construction['bands'])
        if found is not None:
            kind,indexes=found
            _refuse(BAND_PROBLEMS[kind],
                    [('construction','bands',index) for index in indexes])
    # CHANGED (2026-10-08, the arithmetic operation): the rules of a formula
    # that the output schema cannot see (FORMULA_PROBLEMS). Each refusal is
    # repairable and points into the formula.
    # CHANGED (2026-10-27, check audit): a problem of Stata size gets its
    # repair text (FORMULA_HINTS).
    if construction and construction.get('operation')=='arithmetic':
        found=formula_problem(construction.get('formula'),sources)
        if found is not None:
            message,location,ids=found
            extra=[('sources',)] if message in (FORMULA_PROBLEMS['raw'],
                                                FORMULA_PROBLEMS['stata_guard']) else []
            _refuse(message,[('construction','formula',*location),*extra],ids,
                    FORMULA_HINTS.get(message,''))
    if construction and construction['strategy']=='imputation' \
            and 'operation' not in construction:
        intervals=construction['intervals']
        at=('construction','intervals')
        codes=[]
        for index,interval in enumerate(intervals):
            if interval['source_code'] in codes:
                _refuse('Duplicate interval code',[at+(index,'source_code')])
            codes.append(interval['source_code'])
            lower,upper=interval['lower'],interval['upper']
            if lower is None and upper is None:_refuse('Interval has no bounds',[at+(index,)])
            if lower is not None and upper is not None and lower>upper:
                _refuse('Reversed interval bounds',[at+(index,)])
            if lower is None and construction['open_lower_rule']=='not_supported':
                _refuse('Unsupported open lower interval',
                        [at+(index,'lower'),('construction','open_lower_rule')])
        if variable=='age':
            open_upper=[index for index,item in enumerate(intervals) if item['upper'] is None]
            if len(open_upper)>1:
                _refuse('Age has more than one final open upper interval',
                        [at+(index,'upper') for index in open_upper])
            if open_upper and any(item['lower'] >= intervals[open_upper[0]]['lower']
                                  for index,item in enumerate(intervals)
                                  if index!=open_upper[0]):
                _refuse('Open upper age band is not the final interval',[at+(open_upper[0],)])
            ordered=sorted(range(len(intervals)),key=lambda index:intervals[index]['lower'])
            for left,right in zip(ordered,ordered[1:]):
                if (intervals[left]['upper'] is None
                        or intervals[left]['upper']>=intervals[right]['lower']):
                    _refuse('Age intervals overlap',[at+(left,),at+(right,)])
        if construction['method']=='donor_mean':
            donors=construction['donors']
            for index,collapse in enumerate(donors['approved_cell_collapses']):
                unknown=[name for name in collapse if name not in donors['group_source_ids']]
                if unknown:
                    _refuse('Unknown donor collapse dimension',
                            [('construction','donors','approved_cell_collapses',index),
                             ('construction','donors','group_source_ids')],unknown)
    if construction and variable=='age':
        if construction['strategy']=='recode_or_standardize':
            from decimal import Decimal, InvalidOperation
            for index,mapping in enumerate(construction['mapping']):
                # CHANGED (2026-10-27, the card agent marks): a mapping row
                # that the person directed may give another age, for example
                # 96 to 99 to 95.
                if directed(parts,f'/construction/mapping/{index}'):
                    continue
                for code in mapping['source_codes']:
                    try:
                        equal = not isinstance(code,bool) and Decimal(str(code)) == Decimal(str(mapping['target']))
                    except InvalidOperation:
                        equal = False
                    if not equal:
                        _refuse('Exact-age normalization must preserve numeric age',
                                [('construction','mapping',index)])
        if construction['strategy']=='calculation_or_derivation' and 'expression' in construction:
            expression=construction['expression']
            if len(expression['arguments'])!=2:
                _refuse('Completed years needs birth and interview inputs',
                        [('construction','expression','arguments')])
            def inputs(node):
                if isinstance(node,list):return set().union(*(inputs(x) for x in node))
                if isinstance(node,dict):
                    if set(node) in ({'source_id'},{'question_id'},{'gld_variable'}):return {json.dumps(node,sort_keys=True)}
                    return set().union(*(inputs(x) for x in node.values()))
                return set()
            date_info=proposal['domain']['date_evidence']
            for index,key in [(0,'birth_inputs'),(1,'interview_inputs')]:
                declared=inputs(date_info[key]); used=inputs(expression['arguments'][index])
                if not declared or declared!=used:
                    _refuse('Date roles and expression inputs disagree',
                            [('domain','date_evidence',key),
                             ('construction','expression','arguments',index)],[key])
    selected=None
    if construction and variable.startswith(('industrycat_isic','occup_isco')):
        domain=proposal['domain']
        # CHANGED (2026-10-27, check audit): the agreement refusals of the
        # descriptive fields are gone: the digit levels 1 to 4 of the
        # inspection request, the crosswalk target and reference against the
        # domain, a candidate for each declared source, a selected candidate
        # that is supported, the construction source and the declared detail
        # against the selected candidate, and the crosswalk candidate of a
        # crosswalk construction. These fields never reach the executor or
        # the do-file, and the checker counts what they describe
        # (classification_inventory gives review). The unknown and the
        # duplicate candidate ids stay, because the rule of the most
        # detailed candidate below reads the selected candidate. Owner,
        # 2026-10-26: "Stop being so anal."
        selection=domain['source_selection']
        selection_at=('domain','source_selection')
        candidates=unique(selection['candidates'],path=selection_at+('candidates',))
        candidate_at={candidate_id:selection_at+('candidates',index)
                      for index,candidate_id in enumerate(item['id'] for item in selection['candidates'])}
        selected=candidates.get(selection['selected_candidate_id'])
        if not selected:
            _refuse('Unknown selected classification candidate',
                    [selection_at+('selected_candidate_id',)],[selection['selected_candidate_id']])
    if construction and variable.startswith(('industrycat_isic','occup_isco')) and selected:
        def detail_rank(candidate):
            if candidate['role']!='coding_candidate' or candidate['assessment']!='supported':
                return -1
            if candidate['representation']=='numeric':
                return candidate['target_detail_digits']
            return 1
        best=max(detail_rank(candidate) for candidate in candidates.values())
        # CHANGED (2026-10-27, the card agent marks): the person may direct a
        # less detailed classification, for example 2 digits.
        if detail_rank(selected) != best and not whole:
            better=[candidate_id for candidate_id,candidate in candidates.items()
                    if detail_rank(candidate)==best]
            _refuse('A more detailed supported classification candidate is available',
                    [selection_at+('selected_candidate_id',)]
                    + [candidate_at[candidate_id] for candidate_id in better],better)
        reviews_at=selection_at+('higher_detail_reviews',)
        reviews=unique(selection['higher_detail_reviews'],'detail_digits',reviews_at)
        review_at={item['detail_digits']:reviews_at+(index,)
                   for index,item in enumerate(selection['higher_detail_reviews'])}
        required_levels=(set(range(selected['target_detail_digits']+1,5))
                         if selected['representation']=='numeric' else {2,3,4})
        # CHANGED (2026-10-27, the card agent marks): the reviews of the more
        # detailed levels hold the same rule as the refusal above (the most
        # detailed supported candidate), so a construction that the person
        # directed skips them too.
        if whole:
            reviews={}
            required_levels=set()
        if set(reviews)!=required_levels:
            _refuse('Classification fallback lacks the required higher-detail reviews',
                    [reviews_at])
        for level,review in reviews.items():
            at_level={candidate_id:candidate for candidate_id,candidate in candidates.items()
                      if candidate['role']=='coding_candidate' and
                      candidate['representation']=='numeric' and
                      candidate['target_detail_digits']==level}
            if review['status']=='not_available':
                if at_level:
                    _refuse('A declared higher-detail candidate contradicts not-available review',
                            [review_at[level]+('status',)]
                            + [candidate_at[candidate_id] for candidate_id in at_level],
                            list(at_level))
                continue
            reviewed=set(review['candidate_ids'])
            if not reviewed or not reviewed<=set(at_level):
                _refuse('Higher-detail review names an unknown candidate',
                        [review_at[level]+('candidate_ids',)],sorted(reviewed-set(at_level)))
                continue
            expected=('invalid_after_supported_formats' if
                      review['status']=='invalid_after_supported_formats' else
                      'contradicted_by_documentation')
            wrong=sorted(candidate_id for candidate_id in reviewed
                         if at_level[candidate_id]['assessment']!=expected)
            if wrong:
                _refuse('Higher-detail review and candidate assessment disagree',
                        [review_at[level]+('status',)]
                        + [candidate_at[candidate_id]+('assessment',) for candidate_id in wrong],
                        wrong)
    if construction and variable.startswith('industry_orig'):
        domain=proposal['domain']
        # CHANGED (2026-10-27, check audit): the agreement refusals of the
        # zero treatment are gone: the construction source against the
        # selected source, an unknown selected source, the treatment against
        # the missing codes of the source, and the treatment against the
        # zero rows of the mapping. These fields never reach the executor or
        # the do-file. The checker counts the zero codes that the result
        # loses (original_industry_zero gives review with the count). Owner,
        # 2026-10-26: "Stop being so anal."
        column=construction.get('source_id') or domain['selected_source_id']
        treatment=domain['zero_handling']['treatment']
        # CHANGED (2026-10-20, no quote rule): a documented missing zero
        # with no quoted document is accepted with a flag, in place of the
        # refusal 'Documented missing zero needs a quoted authoritative
        # source'. The card shows the flag (proposal_transport). Owner,
        # 2026-10-17: "Please stop having so strict checks. Remove the
        # checks." Owner decision of 2026-10-20: "Yes, don't refuse."
        # CHANGED (2026-10-27, check audit): the flag names the column of the
        # construction, because the selected source need not agree with it
        # now.
        if treatment=='documented_missing_code':
            cited=[evidence[ref] for ref in domain['zero_handling']['evidence_refs']
                   if ref in evidence]
            if not any(item['kind'] in {'questionnaire','codebook','survey_document','metadata'}
                       and isinstance(item['quote'],str) and item['quote'].strip()
                       for item in cited):
                flags.append({'kind':'zero_not_quoted','column':column,
                              'locations':[_json_pointer(('domain','zero_handling',
                                                          'evidence_refs'))],
                              'text':ZERO_NOT_QUOTED_FLAG.format(column=column)})
    comparison=proposal['preserve_and_compare']
    # CHANGED (2026-09-29, check cleanup): every source of kind
    # provided_classification counts as provided, also when the proposal does
    # not repeat it in provided_source_ids.
    provided_ids=set(comparison['provided_source_ids'])|{
        sid for sid,s in sources.items() if s['kind']=='provided_classification'}
    # CHANGED (2026-10-27, check audit): the two refusals of the code
    # alignment are gone: a source outside the provided sources, and one
    # stored code twice for one source. The alignment feeds only the count
    # of the comparison with a provided variable (checker_layer.
    # comparison_maps), which reads the provided sources only. It never
    # reaches the executor or the do-file. Owner, 2026-10-26: "Stop being so
    # anal."
    preserved_at=('preserve_and_compare','preserved_names')
    preserved_list=comparison['preserved_names']
    preserved=unique(preserved_list,'source_id',preserved_at)
    # CHANGED (2026-10-27, the card agent marks): a directed construction
    # keeps the assembled column with the GLD name under its alias
    # (proposal_transport adds <name>_src), and that column need not be a
    # provided source.
    outside=[index for index,item in enumerate(preserved_list)
             if item['source_id'] not in provided_ids
             and not (whole and item['source_id']==variable)]
    if outside:
        _refuse('Alias is outside provided-source list',
                [preserved_at+(index,'source_id') for index in outside],
                [preserved_list[index]['source_id'] for index in outside])
    names=[item['name'] for item in preserved_list]
    repeated=[index for index,name in enumerate(names) if name in names[:index]]
    if repeated:
        _refuse('Duplicate preserved name',[preserved_at+(index,'name') for index in repeated],
                [names[index] for index in repeated])
    existing=set(sources) | columns
    for index,alias in enumerate(names):
        if alias==variable or alias in existing:
            _refuse('Provided source alias collides with output or input',
                    [preserved_at+(index,'name')],[alias])
    if construction and construction['strategy'] not in ('verified_gld_variable_retained','direct_copy'):
        # CHANGED (2026-09-29, check cleanup): the checker compares every
        # provided classification, so the proposal need not list it or
        # request the comparison.
        for index,source in enumerate(source_list):
            if (source['kind']=='provided_classification' and source['id']==variable
                    and variable not in preserved):
                _refuse('Reconstructed target needs a provided-source alias',
                        [preserved_at,('sources',index)],[variable])
    return {'schema_valid':True,'references_valid':True,
            'assembly_columns_checked':available_columns is not None,
            'semantic_review_required':True,'executed':False,
            'local_data_checked':False,'question_inputs_without_confirmed_bindings':sorted(missing_bindings),
            'unbound_question_locations':sorted(unbound_locations),'flags':flags}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build',action='store_true')
    parser.add_argument('--validate',type=Path)
    args=parser.parse_args()
    if args.build:build()
    elif args.validate:print(json.dumps(validate_proposal(json.loads(args.validate.read_text()))))
    else:parser.error('Choose --build or --validate FILE')


if __name__=='__main__':main()
