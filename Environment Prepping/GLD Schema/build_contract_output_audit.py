#!/usr/bin/env python3
"""Generate the reproducible structural GLD contract/output audit.

The audit compares catalog scope, labels, literal domains, and template structure
with a pinned official GLD revision. It also validates one constructive proposal,
one forbidden strategy, and one forbidden expression operator against every
active output schema. It does not audit semantic requirement prose against the
manual; targeted regression tests cover selected high-risk semantic rules.
"""
from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import io
import json
import re
from pathlib import Path
import subprocess
import sys

from jsonschema import Draft7Validator, ValidationError

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[1]
sys.path.insert(0, str(REPO / 'Codes' / 'harmonization'))
import schema_catalog as catalog  # noqa: E402

JSON_OUT = ROOT / 'contract-output-audit.json'
CSV_OUT = ROOT / 'contract-output-audit.csv'
MD_OUT = ROOT / 'contract-output-audit.md'
ALIGNMENT_OUT = ROOT / 'official-manual-template-extract.json'

ALL_STRATEGIES = tuple(catalog.STRATEGIES)
INITIAL_AUTOMATIC = (
    'educat4', 'educat5', 'industrycat4', 'industrycat4_2', 'njobs',
    'occup_skill', 'occup_skill_2', 'subnatidsurvey', 't_hours_others',
    't_hours_total',
)
CATALOG_SCOPES = catalog.catalog_scopes()
TRUE_AUTOMATIC = CATALOG_SCOPES['automatic']
# CHANGED (2026-09-30, household fill): the owner deferred subnatidsurvey,
# so three restored variables stay active.
# CHANGED (2026-09-30, B1 run loop): the owner deferred t_hours_total,
# t_hours_others and njobs: "can we remove t_hours_total and t_hours-others
# here and njobs?" No restored variable stays active.
# CHANGED (2026-11-12, section 10): the owner restored the nine second-job
# variables with their two automatic variables, and added wage_no_compen_2
# and unitwage_2. The two additions are active pairs outside the initial
# 73-variable inventory, so this audit has no row for them: the official
# extract of the pinned commit holds the 73 names only.
RESTORED = ()
ADDED_AFTER_INVENTORY = tuple(sorted(
    json.loads((ROOT / 'schema-sources.json').read_text()).get('catalog_scope_additions', {})))
DEFERRED = CATALOG_SCOPES['deferred']

FINDINGS = {
    'age': (
        'official_contract_fix',
        'The old integer 0-99 contract rejected official fractional ages for children younger than five and allowed no ages 100-120.',
        'Accept numeric ages 0-120; require whole numbers from age five onward while allowing fractional under-five values.',
    ),
    'countrycode': (
        'official_contract_fix',
        'The old nonempty-string contract accepted non-country strings and legacy codes.',
        'Restrict output to current uppercase ISO alpha-3 codes plus the GLD-documented XKX exception; document legacy recodes.',
    ),
    'survey': (
        'official_conflict_resolved',
        'The manual overview calls survey a long name, while the variable definition and template call it survey type.',
        'Use a nonempty survey-type value such as LFS or LSMS and keep it distinct from survname.',
    ),
    'int_month': (
        'official_contract_fix',
        'The old contract did not enforce the official calendar-month domain.',
        'Require integer values 1-12.',
    ),
    'minlaborage': (
        'official_contract_fix',
        'The old contract did not enforce the official integer and upper-review bound.',
        'Require an integer from 0 through 20.',
    ),
    'isced_version': (
        'approved_dependency_deferral',
        'isced_version must be blank when educat_isced is blank, but educat_isced is deferred by approved decision.',
        'Move isced_version from active output scope to the deferred/dependent-blank scope. This does not claim that the source ISCED revision is unavailable.',
    ),
    'educat_isced': (
        'approved_deferral',
        'Construction was explicitly deferred by the approved workflow decision.',
        'Keep educat_isced missing and generate no active proposal schema until the decision is revisited.',
    ),
    'subnatidsurvey': (
        'approved_deferral',
        'The owner deferred it on 2026-09-30: it needs the official report to see how the results were disaggregated.',
        'Keep subnatidsurvey missing and generate no active proposal schema until the owner revisits it. The last active policy is in git at acff499.',
    ),
    'panel': (
        'approved_deferral',
        'The owner deferred it on 2026-09-30: "lets ignore panel for now".',
        'Keep panel missing and generate no active proposal schema until the owner revisits it. The last active policy is in git at 0950e05.',
    ),
    'ocusec_2': (
        'approved_restoration',
        'The owner deferred every second-job variable on 2026-09-30 and restored them on 2026-11-12 for the agent Secondary activity: "whatever I said about second job variables, forget about that".',
        'Keep an active contract and output schema with the rules of the primary counterpart ocusec and the second-job guidance page.',
    ),
    'industry_orig_2': (
        'approved_restoration',
        'The owner deferred every second-job variable on 2026-09-30 and restored them on 2026-11-12 for the agent Secondary activity: "whatever I said about second job variables, forget about that".',
        'Keep an active contract and output schema with the rules of the primary counterpart industry_orig and the second-job guidance page.',
    ),
    'industrycat_isic_2': (
        'approved_restoration',
        'The owner deferred every second-job variable on 2026-09-30 and restored them on 2026-11-12 for the agent Secondary activity: "whatever I said about second job variables, forget about that".',
        'Keep an active contract and output schema with the rules of the primary counterpart industrycat_isic and the second-job guidance page.',
    ),
    'industrycat10_2': (
        'approved_restoration',
        'The owner deferred every second-job variable on 2026-09-30 and restored them on 2026-11-12 for the agent Secondary activity: "whatever I said about second job variables, forget about that".',
        'Keep an active contract and output schema with the rules of the primary counterpart industrycat10 and the second-job guidance page.',
    ),
    'occup_orig_2': (
        'approved_restoration',
        'The owner deferred every second-job variable on 2026-09-30 and restored them on 2026-11-12 for the agent Secondary activity: "whatever I said about second job variables, forget about that".',
        'Keep an active contract and output schema with the rules of the primary counterpart occup_orig and the second-job guidance page.',
    ),
    'occup_isco_2': (
        'approved_restoration',
        'The owner deferred every second-job variable on 2026-09-30 and restored them on 2026-11-12 for the agent Secondary activity: "whatever I said about second job variables, forget about that".',
        'Keep an active contract and output schema with the rules of the primary counterpart occup_isco and the second-job guidance page.',
    ),
    'occup_2': (
        'approved_restoration',
        'The owner deferred every second-job variable on 2026-09-30 and restored them on 2026-11-12 for the agent Secondary activity: "whatever I said about second job variables, forget about that".',
        'Keep an active contract and output schema with the rules of the primary counterpart occup and the second-job guidance page.',
    ),
    'whours_2': (
        'approved_restoration',
        'The owner deferred every second-job variable on 2026-09-30 and restored them on 2026-11-12 for the agent Secondary activity: "whatever I said about second job variables, forget about that".',
        'Keep an active contract and output schema with the rules of the primary counterpart whours and the second-job guidance page.',
    ),
    't_hours_others': (
        'approved_deferral',
        'The owner deferred it on 2026-09-30: "can we remove t_hours_total and t_hours-others here and njobs?"',
        'Keep t_hours_others missing and generate no active proposal schema until the owner revisits it. The last active policy is in git at 0950e05.',
    ),
    't_hours_total': (
        'approved_deferral',
        'The owner deferred it on 2026-09-30: "can we remove t_hours_total and t_hours-others here and njobs?"',
        'Keep t_hours_total missing and generate no active proposal schema until the owner revisits it. The last active policy is in git at 0950e05.',
    ),
    'njobs': (
        'approved_deferral',
        'The owner deferred it on 2026-09-30: "can we remove t_hours_total and t_hours-others here and njobs?"',
        'Keep njobs missing and generate no active proposal schema until the owner revisits it. The last active policy is in git at 0950e05.',
    ),
    'educat7': (
        'official_contract_fix',
        'The old contract promised independent educat5/educat4 fallbacks even though the template derives both only from educat7.',
        'When educat7 cannot be constructed, leave educat7 and both automatic derivatives unavailable.',
    ),
    'wage_no_compen': (
        'official_contract_fix',
        'The old contract excluded self-employment income by default, allowed in-kind components, and omitted the non-paid-employee zero rule.',
        'Apply the official employee exclusions, self-employment net-revenue or salary-drawn rule, empstat=2 zero rule, and amount-specific unit pairing.',
    ),
    'empstat': (
        'official_contract_fix',
        'The old contract did not state the official apprentice rule and could group apprentices with evidence-dependent interns or trainees.',
        'Map documented apprentices to non-paid employee code 2 and assess other interns or trainees from their own evidence.',
    ),
    'empstat_2': (
        'approved_restoration',
        'The owner deferred every second-job variable on 2026-09-30 and restored them on 2026-11-12 for the agent Secondary activity: "whatever I said about second job variables, forget about that".',
        'Keep an active contract and output schema with the rules of the primary counterpart empstat and the second-job guidance page.',
    ),
    'hsize': (
        'approved_semantic_override',
        'The official dictionary calls hsize continuous, although its definition is a count of person records.',
        'Retain the approved integer contract; count semantics control over the dictionary storage-class shorthand.',
    ),
    'unitwage': (
        'official_conflict_resolved',
        'The dictionary describes code 4 as every two months, while the Labor manual says twice monthly and uses a factor of two per month.',
        'Use the Labor manual meaning: code 4 is twice monthly. Record the dictionary conflict.',
    ),
    'isco_version': (
        'approved_guidance_extension',
        'The official manual lists 1988 and 2008, while approved enriched guidance also supports documented ISCO-1968 sources.',
        'Retain isco_1968 as an approved extension only when documentation or a code list establishes that revision.',
    ),
}


def _source(column='raw_value', kind='raw_answer'):
    return {'id': column, 'kind': kind, 'missing_codes': []}


def _base(variable):
    proposal = {
        'schema_version': catalog.PROPOSAL_SCHEMA_VERSION,
        'variable': variable,
        'survey_id': 'SYNTHETIC_CONTRACT_AUDIT',
        'input_revision': {
            'assembly_manifest': {'ref': 'assembly-plan.json', 'sha256': 'a' * 64},
            'assembled_dataset': {'ref': 'assembled.dta', 'sha256': 'b' * 64, 'size': 1},
        },
        'shared_payload_sha256': 'c' * 64,
        'status': 'proposed',
        'scope': {'row_unit': 'person', 'applies_if': {'always': True}, 'reference_period': None},
        'dependencies': [],
        'dependency_revisions': {},
        'sources': [_source()],
        'evidence': [{'id': 'e1', 'kind': 'gld_rule', 'reference': 'synthetic:audit', 'page': None, 'quote': None}],
        'questions': [],
        'bindings': [],
        'construction': {
            'strategy': 'verified_gld_variable_retained',
            'source_id': 'raw_value',
            'alignment': {
                name: {'evidence_refs': ['e1'], 'finding': 'Synthetic audited alignment.'}
                for name in ('definition', 'universe', 'reference_period', 'codes_and_units')
            },
            'evidence_refs': ['e1'],
            'explanation': 'Synthetic retained value used only to exercise the output schema.',
        },
        'domain': {},
        'preserve_and_compare': {
            'provided_source_ids': [], 'preserved_names': [],
            'comparison': 'not_needed', 'reason': 'The retained value is the audited target.',
        },
        'limitations': [],
    }
    return proposal


def _classification_domain(variable):
    industry = variable.startswith('industry')
    revision = 'isic_4' if industry else 'isco_2008'
    return {
        'system': 'ISIC' if industry else 'ISCO',
        'target_revision': revision,
        'revision_evidence_refs': ['e1'],
        'crosswalk': {'availability': 'not_needed', 'reference': None, 'reason': 'Synthetic value already uses the target revision.'},
        'inspection_request': {
            'all_distinct_codes': True, 'digit_levels': [1, 2, 3, 4],
            'reference_revisions': [revision], 'count_distinct_and_record_matches': True,
            'test_prefix_consistency': True, 'check_within_person_detail': True,
            'preserve_leading_zeros': True, 'test_documented_candidate_formats': True,
        },
        'representation': 'numeric', 'accepted_detail_digits': 4,
        'source_selection': {
            'policy': 'most_detailed_supported', 'all_sources_reviewed': True,
            'candidates': [{
                'id': 'raw-four-digit', 'source_id': 'raw_value',
                'role': 'coding_candidate', 'transformation': 'as_documented',
                'representation': 'numeric', 'target_detail_digits': 4,
                'assessment': 'supported', 'evidence_refs': ['e1'],
                'explanation': 'Synthetic supported four-digit code.',
            }],
            'selected_candidate_id': 'raw-four-digit', 'higher_detail_reviews': [],
        },
        'detail_policy': 'most_detailed_supported_then_uniform_two_digit_fallback',
    }


def constructive_proposal(variable):
    proposal = _base(variable)
    if variable == 'minlaborage':
        proposal['construction'] = {
            'strategy': 'fixed_value_or_metadata', 'value': 15,
            'context_basis': 'Synthetic documented labor-module threshold.',
            'evidence_refs': ['e1'], 'explanation': 'Synthetic fixed threshold.',
        }
    elif variable == 'age':
        proposal['domain'] = {
            'source_form': 'exact_age_years', 'unit': 'years',
            'preferred_sources_unavailable': [],
        }
    elif variable == 'lstatus':
        # The lstatus domain keeps only the own-use treatment (2026-09-29).
        proposal['domain'] = {
            'own_use_production': {'treatment': 'Reviewed under the applicable ICLS version.'},
        }
    elif variable == 'wage_no_compen':
        proposal['domain'] = {
            'currency': 'LCU', 'monetary_scale': 'units', 'amount_reference_unit': 'monthly',
            'paired_unit_variable': 'unitwage', 'job': 'primary',
            'reference_family': 'seven_day', 'keep_valid_exact_amounts': True,
            'included_component_source_ids': ['raw_value'],
            'excluded_components_reason': 'Synthetic exact wage excludes bonuses.',
        }
    elif variable == 'unitwage':
        proposal['domain'] = {
            'paired_amount_variable': 'wage_no_compen',
            'period_evidence_refs': ['e1'], 'missing_when_amount_missing': True,
        }
    elif variable.startswith('industry_orig'):
        proposal['domain'] = {
            'selected_source_id': 'raw_value', 'preserve_original_codes': True,
            'zero_handling': {'treatment': 'not_observed', 'evidence_refs': ['e1'], 'explanation': 'Synthetic audit has no zero.'},
        }
    elif variable.startswith(('industrycat_isic', 'occup_isco')):
        proposal['domain'] = _classification_domain(variable)
    elif variable == 'subnatidsurvey':
        proposal['domain'] = {
            'representative_level': 'province',
            'representative_dimensions': ['province'], 'design_evidence_refs': ['e1'],
            'component_source_ids': ['raw_value'],
            'identifiable_level_not_assumed_representative': True,
            'intersection': {'used': False, 'supported_by_design': False,
                             'dimensions': [], 'evidence_refs': []},
            'explanation': 'Synthetic design documents one representative administrative level.',
        }
    elif variable in ('t_hours_others', 't_hours_total'):
        proposal['domain'] = {
            'job_coverage': 'excluding_primary_and_secondary' if variable == 't_hours_others' else 'all_jobs',
            'component_source_ids': ['raw_value'],
            'excluded_job_scopes': ['primary', 'secondary'] if variable == 't_hours_others' else [],
            'source_reference_period': 'last_12_months', 'target_reference_period': 'annual',
            'target_interpretation': 'reported_last_12_month_hours',
            'annualization': {
                'source_unit': 'annual hours', 'output_unit': 'annual_hours',
                'factor': 1, 'basis': 'No conversion; source directly reports a 12-month total.',
                'evidence_refs': ['e1'],
            },
            'missing_component_treatment': 'missing_and_flag',
            'double_count_treatment': 'deduplicate_or_flag',
            'official_ambiguity_acknowledged': True,
            'coverage_explanation': 'Synthetic source directly reports the required mutually exclusive job scope.',
        }
    elif variable == 'njobs':
        proposal['domain'] = {
            'job_definition': 'Distinct jobs under the documented survey definition.',
            'reference_periods_included': ['current survey job roster'],
            'source_or_routing': 'direct_total', 'routing_exhaustive': True,
            'documented_maximum': None, 'documented_maximum_evidence_refs': [],
            'all_jobs_included': True, 'double_count_treatment': 'deduplicate_or_flag',
            'outside_employed_universe': 'missing', 'evidence_refs': ['e1'],
        }
    return proposal


def _module_for(variable, contracts):
    if variable in contracts:
        return contracts[variable]['x-gld']['module']
    if variable in ('educat4', 'educat5', 'educat_isced'):
        return 'MOD-EDU'
    if variable == 'isced_version':
        return 'MOD-SUR'
    # CHANGED (2026-09-30, household fill): subnatidsurvey is deferred, so it
    # has no contract. It belongs to the geography module.
    if variable == 'subnatidsurvey':
        return 'MOD-GEO'
    # CHANGED (2026-09-30, B1 run loop): the owner deferred panel, so it has
    # no contract. It belongs to the survey module.
    if variable == 'panel':
        return 'MOD-SUR'
    return 'MOD-LAB'


def _official_source(module):
    return {
        'MOD-SUR': 'survey_manual', 'MOD-GEO': 'geography_manual',
        'MOD-DEM': 'demography_manual', 'MOD-EDU': 'education_manual',
        'MOD-LAB': 'labor_manual',
    }[module]


def _compiled_capabilities(variable, contract, output):
    """Read the capabilities actually offered by the generated schema pair.

    Shared operations are added during compilation, so the raw variable
    policy alone is not a complete capability declaration.
    """
    allowed = contract['properties']['construction']['properties']['strategy']['enum']
    shapes = output['properties']['construction']['oneOf']
    strategies = {shape['properties']['strategy']['const'] for shape in shapes
                  if 'strategy' in shape.get('properties', {})}
    operations = [shape['properties']['operation']['const'] for shape in shapes
                  if 'operation' in shape.get('properties', {})]
    if strategies != set(allowed):
        raise ValueError('Compiled contract/output strategies differ: ' + variable)
    if operations != contract['x-gld'].get('operations', []):
        raise ValueError('Compiled contract/output operations differ: ' + variable)
    return {
        'allowed_strategies': allowed,
        'operations': operations,
        'legacy_calculation_expression': any(
            shape.get('properties', {}).get('strategy') == {'const': 'calculation_or_derivation'}
            and 'expression' in shape['properties'] for shape in shapes),
    }


def _runtime_compatibility(variable, capabilities):
    allowed = set(capabilities['allowed_strategies'])
    fully_supported = allowed & {
        'verified_gld_variable_retained', 'direct_copy',
        'recode_or_standardize', 'fixed_value_or_metadata',
    }
    conditional = []
    review_strategies = []
    review_operations = ['condition:contains_any', 'condition:contains_all']
    if 'classification_crosswalk' in allowed:
        conditional.append('classification_crosswalk[supplied_validated_rows_required]')
    if 'calculation_or_derivation' in allowed:
        conditional.append('calculation_or_derivation[closed_operations]')
    if capabilities['legacy_calculation_expression']:
        conditional.append('calculation_or_derivation[legacy_expression_review_required]')
        review_operations.extend([
            'expression:extract_year', 'expression:extract_month',
            'expression:completed_years', 'expression:age_at_interview',
            'expression:count_by_group', 'expression:normalize_weights',
        ])
    if 'imputation' in allowed:
        conditional.append('imputation[interval_or_age_band]')
        if variable == 'wage_no_compen':
            review_strategies.append('imputation:donor_mean')
    if 'multi_question_construction' in allowed:
        conditional.append('multi_question_construction[single_choice_one_column_routes]')
        review_strategies.append('multi_question_construction:multi_response_storage')
    # The output schema permits multi-response condition operators globally, so
    # every row has a conditional review case even if its ordinary construction
    # does not use one.
    return {
        'runtime_adapter_commit': '9211703240befdfa4da03b7566830b7c08a2f270',
        'runtime_capability_source': 'current_compiled_contract_and_output_schema',
        'runtime_constructive_case': 'SUPPORTED_SUBSET',
        'runtime_fully_supported_strategies': '|'.join(sorted(fully_supported)),
        'runtime_conditionally_supported_strategies': '|'.join(conditional),
        'runtime_review_required_strategy_cases': '|'.join(review_strategies),
        'runtime_review_required_operation_cases': '|'.join(review_operations),
        'runtime_closed_operations': '|'.join(capabilities['operations']),
        'runtime_verdict': 'REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES',
    }


def _probe(variable, capabilities):
    proposal = constructive_proposal(variable)
    constructive = 'PASS'
    detail = ''
    try:
        catalog.validate_proposal(proposal, available_columns={'raw_value'})
    except Exception as exc:  # included in generated audit for diagnosis
        constructive = 'FAIL'
        detail = f'{type(exc).__name__}: {exc}'.replace('\n', ' ')[:500]

    forbidden = next(strategy for strategy in ALL_STRATEGIES
                     if strategy not in capabilities['allowed_strategies'])
    invalid = copy.deepcopy(proposal)
    invalid['construction']['strategy'] = forbidden
    try:
        catalog.validate_proposal(invalid, available_columns={'raw_value'})
    except (ValidationError, ValueError):
        strategy_result = 'PASS_REJECTED'
    else:
        strategy_result = 'FAIL_ACCEPTED'

    invalid_operation = copy.deepcopy(proposal)
    invalid_operation['construction'] = {
        'strategy': 'calculation_or_derivation',
        'expression': {'operator': 'arbitrary_operation',
                       'arguments': [{'literal': 1}], 'parameters': []},
        'input_units': [{'input': {'source_id': 'raw_value'}, 'unit_or_format': 'synthetic'}],
        'evidence_refs': ['e1'], 'explanation': 'Deliberately unsupported operation.',
    }
    try:
        catalog.validate_proposal(invalid_operation, available_columns={'raw_value'})
    except (ValidationError, ValueError):
        operation_result = 'PASS_REJECTED'
    else:
        operation_result = 'FAIL_ACCEPTED'
    operation_case = ('calculation_strategy_forbidden_and_unknown_operator' if
                      'calculation_or_derivation' not in capabilities['allowed_strategies'] else
                      'unknown_operator_outside_declared_expression_enum'
                      if capabilities['legacy_calculation_expression'] else
                      'calculation_expression_not_in_compiled_schema')

    revision_results = []
    missing_revisions = copy.deepcopy(proposal)
    missing_revisions.pop('dependency_revisions')
    extra_revision = copy.deepcopy(proposal)
    extra_revision['dependency_revisions'] = {'unused_output': 'c' * 64}
    malformed_revision = copy.deepcopy(proposal)
    malformed_revision['dependency_revisions'] = {'unused_output': 'STALE'}
    for invalid in (missing_revisions, extra_revision, malformed_revision):
        try:
            catalog.validate_proposal(invalid, available_columns={'raw_value'})
        except (ValidationError, ValueError):
            revision_results.append('PASS_REJECTED')
        else:
            revision_results.append('FAIL_ACCEPTED')
    return (constructive, detail, forbidden, strategy_result, operation_case,
            operation_result, *revision_results)


def _inventory():
    with (ROOT / 'construction-strategies.csv').open() as stream:
        historical = [row['gld_variable'] for row in csv.DictReader(stream)]
    variables = historical + [v for v in INITIAL_AUTOMATIC if v not in historical]
    if len(variables) != 73 or len(set(variables)) != 73:
        raise AssertionError('Initial 73-variable inventory is not complete and unique')
    return variables


def _guidance_metadata(variable, sources):
    import yaml
    path = sources['files'].get(variable)
    if path is None:
        candidates = list(ROOT.rglob(f'VAR-{variable}.md'))
        if len(candidates) != 1:
            raise ValueError(f'Expected one guidance file for {variable}, found {len(candidates)}')
        # CHANGED (2026-10-10, kb-windows-paths): "/" between the parts on
        # every system. On Windows str() gave "\", and git show exited 128
        # (K4 run 2). The path is also the guidance_path of the audit.
        path = catalog.git_path(candidates[0].relative_to(REPO))
    commit, _branch = catalog.guidance_source(variable, sources)
    raw = subprocess.check_output(
        ['git', 'show', catalog.git_object(commit, path)], cwd=REPO)
    text = raw.decode('utf-8')
    match = re.match(r'\A---\s*\n(.*?)\n---\s*\n', text, re.S)
    if not match:
        raise ValueError('Missing guidance front matter: ' + variable)
    metadata = yaml.safe_load(match.group(1))
    if metadata['variable_name'] != variable:
        raise ValueError('Guidance identity mismatch: ' + variable)
    return metadata, path


def _stata_value_definitions(template_text):
    definitions = {}
    pattern = re.compile(r'(?im)^\s*(?:la|label)\s+(?:de|define)\s+(\w+)\s+(.+)$')
    pair = re.compile(r'(-?\d+(?:\.\d+)?)\s+"([^"]*)"')
    for match in pattern.finditer(template_text):
        values = []
        for raw_value, label in pair.findall(match.group(2)):
            number = float(raw_value) if '.' in raw_value else int(raw_value)
            values.append({'value': number, 'label': label})
        if values:
            definitions[match.group(1)] = values
    return definitions


def extract_official_alignment(official_repo, baseline, variables, sources):
    official_repo = Path(official_repo)
    commit = baseline['commit']
    template_item = baseline['files']['template']
    template_raw = subprocess.check_output(
        ['git', 'show', catalog.git_object(commit, template_item['path'])],
        cwd=official_repo)
    template_text = template_raw.decode('utf-8')
    definitions = _stata_value_definitions(template_text)
    manual_by_module = {
        'MOD-SUR': 'survey_manual', 'MOD-GEO': 'geography_manual',
        'MOD-DEM': 'demography_manual', 'MOD-EDU': 'education_manual',
        'MOD-LAB': 'labor_manual',
    }
    manuals = {}
    rows = {}
    variable_set = set(variables)
    for variable in variables:
        metadata, _ = _guidance_metadata(variable, sources)
        module = metadata['module_id']
        manual_key = manual_by_module[module]
        if manual_key not in manuals:
            item = baseline['files'][manual_key]
            raw = subprocess.check_output(
                ['git', 'show', catalog.git_object(commit, item['path'])],
                cwd=official_repo)
            manuals[manual_key] = raw.decode('utf-8')
        manual = manuals[manual_key]
        heading_count = len(re.findall(
            rf'(?m)^\*\*{re.escape(variable)}\*\*\s*$', manual))
        if heading_count != 1:
            raise ValueError(
                f'Official manual needs one exact **{variable}** heading; found {heading_count}')
        block_matches = list(re.finditer(
            rf'(?ms)^\s*\*<_{re.escape(variable)}_>\s*$\n(.*?)'
            rf'^\s*\*</_{re.escape(variable)}_>\s*$', template_text))
        if len(block_matches) != 1:
            raise ValueError(
                f'Official template needs one exact <_{variable}_> block; found {len(block_matches)}')
        block = block_matches[0].group(1)
        labels = re.findall(
            rf'(?im)^\s*label\s+var(?:iable)?\s+{re.escape(variable)}\s+"([^"]*)"',
            block)
        if len(labels) != 1:
            raise ValueError(
                f'Official template needs one label var for {variable}; found {len(labels)}')
        attachments = re.findall(
            rf'(?im)^\s*(?:la|label)\s+(?:val|value|values)\s+'
            rf'{re.escape(variable)}\s+(\w+)', block)
        if len(attachments) > 1:
            raise ValueError(f'Multiple value-label attachments for {variable}')
        value_labels = []
        attached_name = attachments[0] if attachments else None
        if attached_name:
            if attached_name not in definitions:
                raise ValueError(
                    f'Template value-label definition {attached_name} is missing for {variable}')
            value_labels = definitions[attached_name]
        uncommented = re.sub(r'/\*.*?\*/', '', block, flags=re.S)
        commands = []
        for line in uncommented.splitlines():
            if re.match(r'\s*(?:gen(?:erate)?|egen|replace|recode)\s', line):
                commands.append(line.strip())
        tokens = set(re.findall(r'\b[A-Za-z_][A-Za-z0-9_]*\b', '\n'.join(commands)))
        parents = sorted(tokens.intersection(variable_set) - {variable})
        placeholder = bool(
            len(commands) == 1
            and re.fullmatch(
                rf'(?i)gen(?:erate)?(?:\s+(?:byte|int|long|float|double|str(?:L|\d+)?))?'
                rf'\s+{re.escape(variable)}\s*=\s*(?:\.|"")',
                commands[0],
            )
        )
        rows[variable] = {
            'module': module,
            'manual_source_key': manual_key,
            'manual_heading_count': heading_count,
            'manual_heading_status': 'exact_unique',
            'template_tag_count': len(block_matches),
            'template_tag_status': 'exact_unique',
            'template_block_sha256': hashlib.sha256(block.encode('utf-8')).hexdigest(),
            'template_label': labels[0],
            'template_value_label_name': attached_name,
            'template_value_labels': value_labels,
            'template_formula_lines': commands,
            'template_parent_variables': parents,
            'template_has_formula': bool(parents),
            'template_is_blank_placeholder': placeholder,
        }
    return {
        'extract_version': '1.0',
        'official_commit': commit,
        'template_path': template_item['path'],
        'template_sha256': hashlib.sha256(template_raw).hexdigest(),
        'rows': rows,
    }


def _value_label_status(semantic, template):
    semantic = semantic or []
    template = template or []
    if not semantic and not template:
        return 'not_applicable_no_value_labels'
    if semantic and not template:
        if all(isinstance(item['value'], str) for item in semantic):
            return 'contract_string_domain_no_template_value_label'
        return 'template_value_label_missing'
    if template and not semantic:
        return 'template_display_labels_without_contract_code_list'
    semantic_by_code = {json.dumps(item['value'], sort_keys=True): item['label']
                        for item in semantic}
    template_by_code = {json.dumps(item['value'], sort_keys=True): item['label']
                        for item in template}
    if set(semantic_by_code) != set(template_by_code):
        return 'semantic_code_domain_conflict'
    semantic_order = [json.dumps(item['value'], sort_keys=True) for item in semantic]
    template_order = [json.dumps(item['value'], sort_keys=True) for item in template]
    if semantic_by_code == template_by_code:
        return 'exact_match' if semantic_order == template_order else 'display_order_difference'
    return 'display_text_difference'


def build_document(alignment=None):
    sources = json.loads((ROOT / 'schema-sources.json').read_text())
    policies = json.loads((ROOT / 'schema-policies.json').read_text())
    initial = _inventory()
    if alignment is None:
        if not ALIGNMENT_OUT.exists():
            raise ValueError('Missing generated official manual/template extract')
        alignment = json.loads(ALIGNMENT_OUT.read_text())
    if alignment['official_commit'] != sources['official_gld_audit_baseline']['commit']:
        raise ValueError('Official alignment extract is pinned to the wrong commit')
    if set(alignment['rows']) != set(initial):
        raise ValueError('Official alignment extract does not cover the 73-variable inventory')
    contracts = {
        p.stem.removeprefix('contract_'): json.loads(p.read_text())
        for p in (ROOT / 'contract schema').glob('contract_*.json')
    }
    capabilities = {
        variable: _compiled_capabilities(
            variable, contracts[variable],
            json.loads((ROOT / 'output schema' / f'output_{variable}.json').read_text()))
        for variable in policies
    }
    rows = []
    for variable in initial:
        initial_scope = ('deferred' if variable == 'educat_isced' else
                         'excluded_as_automatic' if variable in INITIAL_AUTOMATIC else 'active')
        if variable in policies:
            status = 'active_contract_output_pair'
        elif variable in TRUE_AUTOMATIC:
            status = 'closed_automatic_derivative'
        elif variable in DEFERRED:
            status = 'deferred_or_dependency_blank'
        else:
            raise AssertionError(f'Unclassified variable: {variable}')
        extracted = alignment['rows'][variable]
        module = _module_for(variable, contracts)
        if extracted['module'] != module:
            raise ValueError('Module mismatch in official extract: ' + variable)
        metadata, guidance_path = _guidance_metadata(variable, sources)
        guidance_canonical_label = metadata['canonical_label']
        canonical_label = (contracts[variable]['x-gld']['canonical_label']
                           if variable in contracts else guidance_canonical_label)
        semantic_value_labels = (
            contracts[variable]['x-gld'].get('value_labels')
            if variable in contracts else metadata.get('value_codes')
        ) or []
        guidance_template_label_status = (
            'exact_match' if guidance_canonical_label == extracted['template_label']
            else 'display_text_difference')
        template_label_status = ('exact_match' if canonical_label == extracted['template_label']
                                 else 'display_text_difference')
        value_label_status = _value_label_status(semantic_value_labels, extracted['template_value_labels'])
        kind, issue, resolution = FINDINGS.get(variable, (
            'structural_alignment_no_confirmed_incompatibility',
            'No structural label, literal-domain, scope, or template incompatibility was confirmed. Semantic requirement prose was not audited.',
            'Retain the structurally reviewed contract and output schema; use targeted semantic tests and domain review for substantive rules.',
        ))
        if variable in TRUE_AUTOMATIC:
            kind = 'verified_closed_formula_derivative'
            issue = 'This variable has a deterministic formula in the official template.'
            resolution = 'Keep it outside variable-agent scope and test the formula classification explicitly.'
        row = {
            'variable': variable,
            'module': module,
            'initial_scope': initial_scope,
            'post_audit_status': status,
            'pair_present': 'yes' if variable in policies else 'no',
            'official_manual_source': _official_source(module),
            'manual_heading_status': extracted['manual_heading_status'],
            'manual_heading_count': extracted['manual_heading_count'],
            'template_tag_status': extracted['template_tag_status'],
            'template_tag_count': extracted['template_tag_count'],
            'official_template_evidence': (
                'formula_with_catalog_parents'
                if extracted['template_has_formula'] else
                'blank_placeholder'
                if extracted['template_is_blank_placeholder'] else
                'no_catalog_parent_formula'
            ),
            'guidance_path': guidance_path,
            'guidance_canonical_label': guidance_canonical_label,
            'guidance_template_label_status': guidance_template_label_status,
            'canonical_label': canonical_label,
            'template_label': extracted['template_label'],
            'template_label_status': template_label_status,
            'semantic_value_labels': json.dumps(semantic_value_labels, ensure_ascii=False, separators=(',', ':')),
            'template_value_label_name': extracted['template_value_label_name'] or '',
            'template_value_labels': json.dumps(extracted['template_value_labels'], ensure_ascii=False, separators=(',', ':')),
            'value_label_status': value_label_status,
            'authority': kind,
            'issue': issue,
            'resolution': resolution,
            'allowed_strategies': '|'.join(capabilities[variable]['allowed_strategies']) if variable in policies else '',
            'constructive_probe': 'NOT_APPLICABLE',
            'constructive_probe_detail': '',
            'unsupported_strategy_case': 'NOT_APPLICABLE',
            'unsupported_strategy_probe': 'NOT_APPLICABLE',
            'unsupported_operation_case': 'NOT_APPLICABLE',
            'unsupported_operation_probe': 'NOT_APPLICABLE',
            'missing_dependency_revisions_probe': 'NOT_APPLICABLE',
            'extra_dependency_revision_probe': 'NOT_APPLICABLE',
            'malformed_dependency_revision_probe': 'NOT_APPLICABLE',
            'runtime_adapter_commit': '',
            'runtime_capability_source': '',
            'runtime_constructive_case': 'NOT_APPLICABLE',
            'runtime_fully_supported_strategies': '',
            'runtime_conditionally_supported_strategies': '',
            'runtime_review_required_strategy_cases': '',
            'runtime_review_required_operation_cases': '',
            'runtime_closed_operations': '',
            'runtime_verdict': 'NOT_APPLICABLE',
        }
        if variable in policies:
            (row['constructive_probe'], row['constructive_probe_detail'],
             row['unsupported_strategy_case'], row['unsupported_strategy_probe'],
             row['unsupported_operation_case'], row['unsupported_operation_probe'],
             row['missing_dependency_revisions_probe'],
             row['extra_dependency_revision_probe'],
             row['malformed_dependency_revision_probe']) = _probe(variable, capabilities[variable])
            row.update(_runtime_compatibility(variable, capabilities[variable]))
        rows.append(row)
    baseline = sources['official_gld_audit_baseline']
    summary = {
        'initial_total': len(rows),
        'active_pairs': sum(r['post_audit_status'] == 'active_contract_output_pair' for r in rows),
        'closed_automatic_derivatives': sum(r['post_audit_status'] == 'closed_automatic_derivative' for r in rows),
        'deferred_or_dependency_blank': sum(r['post_audit_status'] == 'deferred_or_dependency_blank' for r in rows),
        'active_constructive_pass': sum(r['constructive_probe'] == 'PASS' for r in rows),
        'active_unsupported_strategy_rejected': sum(r['unsupported_strategy_probe'] == 'PASS_REJECTED' for r in rows),
        'active_unsupported_operation_rejected': sum(r['unsupported_operation_probe'] == 'PASS_REJECTED' for r in rows),
        'active_missing_dependency_revisions_rejected': sum(
            r['missing_dependency_revisions_probe'] == 'PASS_REJECTED' for r in rows),
        'active_extra_dependency_revision_rejected': sum(
            r['extra_dependency_revision_probe'] == 'PASS_REJECTED' for r in rows),
        'active_malformed_dependency_revision_rejected': sum(
            r['malformed_dependency_revision_probe'] == 'PASS_REJECTED' for r in rows),
        'initial_guidance_template_label_exact': sum(
            r['initial_scope'] == 'active' and r['guidance_template_label_status'] == 'exact_match'
            for r in rows),
        'initial_guidance_template_label_mismatch': sum(
            r['initial_scope'] == 'active' and r['guidance_template_label_status'] != 'exact_match'
            for r in rows),
        'initial_effective_template_label_exact': sum(
            r['initial_scope'] == 'active' and r['template_label_status'] == 'exact_match'
            for r in rows),
        'initial_effective_template_label_mismatch': sum(
            r['initial_scope'] == 'active' and r['template_label_status'] != 'exact_match'
            for r in rows),
        'post_audit_active_template_label_exact': sum(
            r['post_audit_status'] == 'active_contract_output_pair'
            and r['template_label_status'] == 'exact_match' for r in rows),
        'post_audit_active_template_label_mismatch': sum(
            r['post_audit_status'] == 'active_contract_output_pair'
            and r['template_label_status'] != 'exact_match' for r in rows),
        'post_audit_active_value_label_status_counts': {
            status: sum(r['post_audit_status'] == 'active_contract_output_pair'
                        and r['value_label_status'] == status for r in rows)
            for status in sorted({r['value_label_status'] for r in rows})
        },
    }
    return {
        'audit_version': '1.3',
        'audit_scope': {
            'checked': [
                'catalog scope', 'manual heading presence', 'template block presence',
                'canonical and template labels', 'value-label code/text domains',
                'schema construction and rejection probes', 'current compiled runtime capability declarations',
            ],
            'not_checked': 'General semantic requirement prose is not compared with the official manuals. Targeted regression tests cover selected high-risk rules.',
        },
        'proposal_schema_version': catalog.PROPOSAL_SCHEMA_VERSION,
        'catalog_scopes': CATALOG_SCOPES,
        'official_baseline': baseline,
        'official_manual_template_extract': {
            'file': ALIGNMENT_OUT.name,
            'extract_version': alignment['extract_version'],
            'official_commit': alignment['official_commit'],
            'template_sha256': alignment['template_sha256'],
        },
        'runtime_adapter_baseline': sources['runtime_adapter_audit_baseline'],
        'runtime_capability_basis': (
            'Capability declarations come from the current compiled contracts and '
            'output schemas. The pinned adapter baseline remains historical '
            'template evidence, not a claim that its commit implements later operations.'),
        'catalog_guidance_baseline': {
            'repository': 'gronert-m/gld-ai-agent',
            'default': {
                'commit': sources['source_commit'], 'branch': sources['source_branch'],
            },
            'variable_overrides': sources.get('source_overrides', {}),
        },
        'authority_order': [
            'approved user decisions and explicit catalog overrides',
            'official GLD manual and executable template at the pinned revision',
            'official GLD dictionary at the pinned revision',
            'enriched variable guidance at the pinned catalog-guidance revision',
            'historical 50-survey construction frequencies (descriptive only)',
        ],
        'scope_rule': '73 initial priorities = 62 initially active + 10 initially excluded as automatic + deferred educat_isced. Audit result = 60 active + 6 true closed-form derivatives + 7 deferred/dependent blanks. Two more active pairs, wage_no_compen_2 and unitwage_2, were added on 2026-11-12 and are outside the initial inventory.',
        'summary': summary,
        'rows': rows,
    }


def render_csv(document):
    fields = list(document['rows'][0])
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, fieldnames=fields, lineterminator='\n')
    writer.writeheader()
    writer.writerows(document['rows'])
    return stream.getvalue()


def render_markdown(document):
    b = document['official_baseline']
    s = document['summary']
    lines = [
        '# GLD variable structural contract/output audit', '',
        f"Official baseline: `worldbank/gld` `origin/main` at `{b['commit']}`.",
        'The official source files and SHA-256 hashes are pinned in `schema-sources.json` and repeated in the JSON audit.', '',
        'This audit checks scope, headings, template blocks, labels, literal domains, schema probes, and declared runtime support. It does **not** compare general semantic requirement prose with the manuals; targeted regression tests cover selected high-risk rules.', '',
        'Authority order: approved decisions and explicit overrides; pinned official manual/template; pinned dictionary; pinned enriched variable guidance; descriptive historical frequencies.', '',
        '## Scope result', '',
        f"- Initial inventory: **{s['initial_total']}** variables.",
        f"- Active contract/output pairs: **{s['active_pairs']}**.",
        f"- Closed automatic formula derivatives: **{s['closed_automatic_derivatives']}**.",
        f"- Deferred/dependent blanks: **{s['deferred_or_dependency_blank']}**.",
        f"- Constructive active-schema probes passed: **{s['active_constructive_pass']}/{s['active_pairs']}**.",
        f"- Forbidden-strategy probes rejected: **{s['active_unsupported_strategy_rejected']}/{s['active_pairs']}**.",
        f"- Unsupported-operation probes rejected: **{s['active_unsupported_operation_rejected']}/{s['active_pairs']}**.", '',
        f"- Missing dependency-revision maps rejected: **{s['active_missing_dependency_revisions_rejected']}/{s['active_pairs']}**.",
        f"- Extra dependency-revision entries rejected: **{s['active_extra_dependency_revision_rejected']}/{s['active_pairs']}**.",
        f"- Malformed dependency-revision entries rejected: **{s['active_malformed_dependency_revision_rejected']}/{s['active_pairs']}**.", '',
        'The six true automatic derivatives are `educat4`, `educat5`, `industrycat4`, `industrycat4_2`, `occup_skill`, and `occup_skill_2`. Their formulas exist in the official template. `educat_isced` remains deferred by approved decision; `isced_version` is also deferred because it must be blank while `educat_isced` is blank.', '',
        'The four former exclusions `subnatidsurvey`, `t_hours_others`, `t_hours_total`, and `njobs` are deferred. The official template only creates blank placeholders for them. The owner deferred `subnatidsurvey` on 2026-09-30: it needs the official report to see how the results were disaggregated. The owner deferred the other three on the same day: "can we remove t_hours_total and t_hours-others here and njobs?"', '',
        'The owner also deferred `panel` on 2026-09-30 ("lets ignore panel for now"). On the same day he deferred every second-job variable, and on 2026-11-12 he restored them for the agent Secondary activity ("whatever I said about second job variables, forget about that"): `empstat_2`, `ocusec_2`, `industry_orig_2`, `industrycat_isic_2`, `industrycat10_2`, `occup_orig_2`, `occup_isco_2`, `occup_2` and `whours_2` are active pairs again, and `industrycat4_2` and `occup_skill_2` are automatic derivatives again.', '',
        'The owner added `' + '` and `'.join(ADDED_AFTER_INVENTORY) + '` on 2026-11-12. They have a contract and an output schema, built from the rules of `wage_no_compen` and `unitwage`. They are outside the initial 73-variable inventory, so this audit has no row for them.', '',
        'Runtime capability declarations come from the current compiled contract and output schemas, including shared arithmetic for every numeric output. `runtime_closed_operations` records the actual operation shapes, and `allowed_strategies` includes strategies added during compilation. The historical adapter baseline remains pinned at `9211703240befdfa4da03b7566830b7c08a2f270` for template evidence; it does not date or certify later operations. Legacy expression shapes, donor-mean imputation, and multi-response storage retain explicit review cases. Execution and Python/Stata parity are established by runtime tests, not this structural audit.', '',
        f"Proposal schema `{catalog.PROPOSAL_SCHEMA_VERSION}` separates documentary `related_variables` from executable `dependencies`. A dependency is present only when a proposal condition or expression actually references that GLD output, and `dependency_revisions` binds every such dependency to one approved-result SHA-256 fingerprint. Missing, extra, and malformed revision entries are rejected.", '',
        '## Template labels and value labels', '',
        'Every one of the 73 variables has exactly one `**variable**` heading in its mapped official manual and exactly one `<_variable_>` block in the official template. These checks are generated from the pinned bytes; missing or duplicate headings/tags stop audit generation.', '',
        f"The pre-correction guidance comparison reproduces the prior result: among the original 62 active pairs, **{s['initial_guidance_template_label_mismatch']}** canonical labels differ exactly from the template and **{s['initial_guidance_template_label_exact']}** match. After applying approved semantic overrides, **{s['post_audit_active_template_label_mismatch']}** of {s['active_pairs']} active canonical labels differ and **{s['post_audit_active_template_label_exact']}** match. `canonical_label` describes schema semantics; the exact template `label var` remains execution scaffolding. Adapter commit `9211703` pins that scaffolding, so display differences never authorize rewriting standard GLD labels.", '',
        'Exact canonical/template label differences:', '',
        '| Variable | Canonical semantic label | Exact template label |',
        '| --- | --- | --- |',
    ]
    clean = lambda text: text.replace('|', '\\|').replace('\n', ' ')
    for row in document['rows']:
        if (row['post_audit_status'] == 'active_contract_output_pair'
                and row['template_label_status'] != 'exact_match'):
            lines.append(f"| `{row['variable']}` | {clean(row['canonical_label'])} | {clean(row['template_label'])} |")
    lines += ['', 'Value-label comparisons use code-to-text sets, not only display order. `display_text_difference` and `display_order_difference` preserve the same code domain; `semantic_code_domain_conflict` means the code sets differ. String-token contract domains may have no Stata value label by design.', '',
              '| Variable | Value-label status | Semantic code/text | Template code/text |',
              '| --- | --- | --- | --- |']
    for row in document['rows']:
        if row['post_audit_status'] == 'active_contract_output_pair' and row['value_label_status'] not in ('exact_match', 'not_applicable_no_value_labels'):
            lines.append(f"| `{row['variable']}` | {row['value_label_status']} | `{clean(row['semantic_value_labels'])}` | `{clean(row['template_value_labels'])}` |")
    lines += ['', '## Findings requiring a change or recorded override', '',
              '| Variable | Authority | Issue | Resolution |',
              '| --- | --- | --- | --- |']
    for row in document['rows']:
        if row['authority'] != 'aligned_no_confirmed_incompatibility' and row['variable'] not in TRUE_AUTOMATIC:
            lines.append(f"| `{row['variable']}` | {clean(row['authority'])} | {clean(row['issue'])} | {clean(row['resolution'])} |")
    lines += ['', '## Per-variable machine audit', '',
              'The CSV and JSON artifacts contain all 73 rows, strategy lists, constructive results, and explicit unsupported strategy/operation rejection results. This compact view shows scope and probe status.', '',
              '| Variable | Post-audit status | Template label | Value labels | Constructive | Forbidden strategy | Unsupported operation | Dependency revisions | Runtime verdict |',
              '| --- | --- | --- | --- | --- | --- | --- | --- | --- |']
    for row in document['rows']:
        dependency_probe = '/'.join((row['missing_dependency_revisions_probe'],
                                     row['extra_dependency_revision_probe'],
                                     row['malformed_dependency_revision_probe']))
        lines.append(f"| `{row['variable']}` | {row['post_audit_status']} | {row['template_label_status']} | {row['value_label_status']} | {row['constructive_probe']} | {row['unsupported_strategy_probe']} | {row['unsupported_operation_probe']} | {dependency_probe} | {row['runtime_verdict']} |")
    lines += ['', '## Reproduce', '', '```sh',
              'python Codes/harmonization/schema_catalog.py --build',
              "python 'Environment Prepping/GLD Schema/build_contract_output_audit.py' --official-repo /path/to/worldbank-gld --adapter-repo /path/to/gld-ai-agent",
              "python 'Environment Prepping/GLD Schema/build_contract_output_audit.py' --check --official-repo /path/to/worldbank-gld --adapter-repo /path/to/gld-ai-agent",
              'python -m unittest discover -s Codes/harmonization/tests -p \'test_schema_*.py\' -v',
              '```', '']
    return '\n'.join(lines)


def verify_official(repo, baseline):
    repo = Path(repo)
    ref = baseline['ref']
    head = subprocess.check_output(['git', 'rev-parse', ref], cwd=repo, text=True).strip()
    if head != baseline['commit']:
        raise ValueError(f'{ref} is {head}, expected {baseline["commit"]}')
    for name, item in baseline['files'].items():
        raw = subprocess.check_output(
            ['git', 'show', catalog.git_object(baseline['commit'], item['path'])], cwd=repo)
        digest = hashlib.sha256(raw).hexdigest()
        if digest != item['sha256']:
            raise ValueError(f'Official source hash mismatch for {name}: {digest}')


def write_or_check(check=False, official_repo=None, adapter_repo=None):
    sources = json.loads((ROOT / 'schema-sources.json').read_text())
    baseline = sources['official_gld_audit_baseline']
    if official_repo:
        verify_official(official_repo, baseline)
        alignment = extract_official_alignment(
            official_repo, baseline, _inventory(), sources)
    else:
        if not ALIGNMENT_OUT.exists():
            raise ValueError('Supply --official-repo to create the official alignment extract')
        alignment = json.loads(ALIGNMENT_OUT.read_text())
    document = build_document(alignment)
    if adapter_repo:
        adapter = document['runtime_adapter_baseline']
        head = subprocess.check_output(['git', 'rev-parse', adapter['commit']], cwd=adapter_repo, text=True).strip()
        if head != adapter['commit']:
            raise ValueError('Runtime adapter commit is unavailable')
        for name, item in adapter['files'].items():
            raw = subprocess.check_output(
                ['git', 'show', catalog.git_object(adapter['commit'], item['path'])],
                cwd=adapter_repo)
            if hashlib.sha256(raw).hexdigest() != item['sha256']:
                raise ValueError(f'Runtime adapter source hash mismatch for {name}')
    rendered = {
        ALIGNMENT_OUT: json.dumps(alignment, ensure_ascii=False, indent=2) + '\n',
        JSON_OUT: json.dumps(document, ensure_ascii=False, indent=2) + '\n',
        CSV_OUT: render_csv(document),
        MD_OUT: render_markdown(document),
    }
    if check:
        changed = [str(path.relative_to(REPO)) for path, text in rendered.items()
                   if not path.exists() or path.read_text() != text]
        if changed:
            raise SystemExit('Stale audit artifacts: ' + ', '.join(changed))
    else:
        # CHANGED (2026-10-09, kb-lf-writes): LF line ends on every system,
        # because a text write on Windows gives CRLF and .gitattributes says
        # eol=lf.
        for path, text in rendered.items():
            with path.open('w', encoding='utf-8', newline='\n') as stream:
                stream.write(text)
    return document


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--official-repo', type=Path)
    parser.add_argument('--adapter-repo', type=Path)
    args = parser.parse_args()
    doc = write_or_check(args.check, args.official_repo, args.adapter_repo)
    print(json.dumps(doc['summary'], sort_keys=True))


if __name__ == '__main__':
    main()
