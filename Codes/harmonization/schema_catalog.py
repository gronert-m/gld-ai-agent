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
from pathlib import Path
import re
import subprocess

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / 'Environment Prepping' / 'GLD Schema'
DRAFT = 'http://json-schema.org/draft-07/schema#'
STRATEGIES = (
    'verified_gld_variable_retained', 'direct_copy', 'recode_or_standardize',
    'multi_question_construction', 'calculation_or_derivation', 'imputation',
    'classification_crosswalk', 'fixed_value_or_metadata',
)
PROPOSAL_SCHEMA_VERSION = '3.4'
STRUCTURED_ROUTE_VARIABLES = frozenset({
    'ed_mod_age', 'school', 'literacy', 'educat7', 'educat_orig',
    'lstatus', 'wage_no_compen', 'unitwage',
})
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
    """

    def __init__(self, message, locations=()):
        super().__init__(message)
        self.locations = tuple(locations)


def _json_pointer(path):
    return '/' + '/'.join(str(part).replace('~', '~0').replace('/', '~1')
                          for part in path)


def catalog_scopes():
    """Return the deterministic, disjoint 73-variable catalog scopes."""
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
    if sum(map(len, sets.values())) != 73:
        raise ValueError('Catalog scopes must contain exactly 73 variables')
    return scopes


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


def load_guidance(variable, sources):
    import yaml
    path = sources['files'][variable]
    commit, _branch = guidance_source(variable, sources)
    raw = subprocess.check_output(['git', 'show', commit + ':' + path], cwd=REPO)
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


def definitions(variable, value):
    has_structured_routes = variable in STRUCTURED_ROUTE_VARIABLES
    input_kinds = ['source_id', 'gld_variable']
    if has_structured_routes:
        input_kinds.insert(1, 'question_id')
    input_ref = {'oneOf': [obj({key: TEXT}) for key in input_kinds]}
    conditions = condition_forms(ref('input'), ref('condition'))
    evidence_kinds = ['questionnaire','profile','codebook','survey_document','gld_rule','metadata']
    evidence = obj({'id': TEXT, 'kind': {'enum':evidence_kinds},
                    'reference': TEXT, 'page': {'type':['integer','null'],'minimum':1},
                    'quote': {'type':['string','null']}})
    source = obj({
        'id': {**TEXT, 'description': 'Exact column name in the approved assembled dataset.'},
        'kind': {'enum':['raw_answer','provided_classification','derived_source']},
        'missing_codes': arr(SCALAR, uniqueItems=True),
    })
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
    label_review_request = obj({
        'source_id': {
            **TEXT,
            'description': 'Exact assembled-data column whose label evidence needs review.',
        },
        'label_kind': {'enum':['variable','category']},
        'raw_values': {
            **arr(SCALAR, uniqueItems=True),
            'description': (
                'Stored values observed through the profile tool and affected by '
                'a category-label request; use an empty array when the request '
                'concerns the variable label.'
            ),
        },
        'question_ids': {
            **refs(),
            'description': 'Verified proposal question ids relevant to the request.',
        },
        'reason': {'enum':[
            'missing_variable_label', 'missing_category_label',
            'conflicting_label', 'questionnaire_mapping_gap',
        ]},
        'needed_evidence': TEXT,
    }, allOf=[
        {
            'if': {'properties': {'label_kind': {'const': 'variable'}}},
            'then': {'properties': {
                'raw_values': {'maxItems': 0},
                'reason': {'enum': [
                    'missing_variable_label', 'conflicting_label',
                    'questionnaire_mapping_gap',
                ]},
            }},
            'else': {'properties': {
                'raw_values': {'minItems': 1},
                'reason': {'enum': [
                    'missing_category_label', 'conflicting_label',
                    'questionnaire_mapping_gap',
                ]},
            }},
        },
    ], description=(
        'Advisory finding for later human review. It does not create a prep '
        'queue, edit labels, or change the current proposal or assembled data.'
    ))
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
              'binding':binding, 'label_review_request':label_review_request}
    if variable == 'lstatus':
        # CHANGED (2026-09-29, data logic): each labor-status route keeps two
        # logics. questionnaire_when is the printed chain of questions and
        # answers. when is the data logic that runs. substitutes names each
        # chain step that the data logic replaces.
        result['questionnaire_condition'] = {'oneOf': condition_forms(
            obj({'question_id': TEXT}), ref('questionnaire_condition'))}
        result['substitute'] = obj({'questions': arr(TEXT, 1, uniqueItems=True),
                                    'kind': {'enum': ['proxy', 'provided']},
                                    'source_ids': refs(1), 'reason': TEXT})
        result['code_alignment'] = obj({'source_id': TEXT,
                                        'source_codes': arr(SCALAR, 1, uniqueItems=True),
                                        'target': ref('value')})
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
            'assign': assignment, 'evidence_refs': refs(1), 'explanation': TEXT,
        }, required=['when', 'questionnaire_when', 'assign', 'evidence_refs', 'explanation'])
    result.update(route=route, interval=interval)
    return result


def strategy_shapes(variable):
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
            'unmapped':{'const':'missing_and_flag'}}),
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
    if variable.startswith('industry_orig'):
        shapes['recode_or_standardize']['properties']['unmapped']={
            'const':'preserve_nonmissing_source'}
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
    return shapes


def domain_shape(variable, policy):
    if variable == 'age':
        return obj({'source_form':{'enum':['exact_age_years','age_from_dates','age_band_years']},
                    'unit':{'const':'years'},
                    'preferred_sources_unavailable':arr(obj({'source_form':{'enum':['exact_age_years','age_from_dates']},
                                                          'reason':TEXT,'evidence_refs':refs(1)})),
                    'date_evidence':obj({'birth_inputs':arr(ref('input'),1),'interview_inputs':arr(ref('input'),1),
                                         'formats':TEXT,'interview_reference_date':TEXT,'age_calculation_rule':TEXT})},
                   required=['source_form','unit','preferred_sources_unavailable'])
    if variable == 'wage_no_compen':
        return obj({'currency':TEXT,'monetary_scale':TEXT,'amount_reference_unit':TEXT,
                    'paired_unit_variable':{'const':'unitwage'},'job':{'const':'primary'},
                    'reference_family':{'const':'seven_day'},'keep_valid_exact_amounts':{'const':True},
                    'included_component_source_ids':refs(1),'excluded_components_reason':TEXT})
    if variable == 'unitwage':
        return obj({'paired_amount_variable':{'const':'wage_no_compen'},'period_evidence_refs':refs(1),
                    'missing_when_amount_missing':{'const':True}})
    if variable == 'lstatus':
        return obj({'icls_dependency':{'const':'icls_v'},'employment_before_unemployment':{'const':True},
                    'own_use_production':obj({'treatment':TEXT,'evidence_refs':refs(1)}),
                    'outside_lf_policy':{'const':'provided_or_all_applicable_tests_conclusively_negative'},
                    'missing_response_policy':{'const':'unknown_unless_documented_skip'},
                    'reference_period_evidence_refs':refs(1)})
    if variable == 'subnatidsurvey':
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
        constraints.append(on('calculation_or_derivation',{'properties':{
            'construction':{'properties':{'expression':{'properties':{'operator':{'const':'age_at_interview'}},'required':['operator']}}},
            'domain':{'properties':{'source_form':{'const':'age_from_dates'},'preferred_sources_unavailable':{
                'contains':{'properties':{'source_form':{'const':'exact_age_years'}}}}},'required':['date_evidence']}}}))
        constraints.append(on('imputation',{'properties':{
            'construction':{'properties':{'method':{'const':'age_band_median'},'closed_band_rule':{'const':'lower_integer_median'},
                                          'open_lower_rule':{'const':'not_supported'},'intervals':{'items':{'properties':{'lower':{'type':'integer','minimum':0},'upper':{'type':['integer','null'],'minimum':0}}}}}},
            'domain':{'properties':{'source_form':{'const':'age_band_years'},'preferred_sources_unavailable':{'allOf':[
                {'contains':{'properties':{'source_form':{'const':'exact_age_years'}}}},
                {'contains':{'properties':{'source_form':{'const':'age_from_dates'}}}}]}}}}}))
    if variable == 'wage_no_compen':
        constraints.append(on('imputation',{'properties':{'construction':{'properties':{
            'method':{'enum':['interval_midpoint','donor_mean']},'closed_band_rule':{'const':'midpoint'}}}}}))
    if variable.startswith(('industrycat_isic','occup_isco')):
        constraints.append({'if':{'properties':{'status':{'enum':['proposed','partial']},'domain':{
            'properties':{'crosswalk':{'properties':{'availability':{'const':'available'}}}}}}},
            'then':{'properties':{'construction':{'properties':{'strategy':{'const':'classification_crosswalk'}}},
                                  'domain':{'properties':{'crosswalk':{'properties':{'reference':TEXT}}}}}}})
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
    construction_guard = {'type':['object','null'],'required':['strategy'],'properties':{
        'strategy':{'enum':policy['allowed_strategies']}, 'value':ref('value'),
        'mapping':{'items':{'properties':{'target':ref('value')}}},
        'routes':{'items':{'properties':{'assign':{'properties':{'variable':{'const':variable},'value':ref('value')}}}}}}}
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
            'policy_precedence':'Requirements marked User decision record current session overrides of older guidance. The historical construction table is descriptive evidence, not permission to weaken GLD definitions.',
            'allowed_strategies':policy['strategy_notes'], 'semantic_requirements':policy['requirements'],
            'guidance':sections,'cautions':policy['cautions'], 'historical_observations':table_row,
            'enforcement_note':'Schema assertions bind shape, strategies and literal output domains. x-gld contains semantic obligations for model/human review, not assertions that software proved them. Historical frequencies are not permissions or verified availability.'}}
    if metadata_overrides:
        contract['x-gld']['guidance_metadata_overrides'] = metadata_overrides
    defs=definitions(variable,value)
    available_shapes=strategy_shapes(variable)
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
                'Copy task.shared_payload.sha256 exactly. This binds the '
                'proposal to the exact shared section payload.'
            ),
        },
        'status':{'enum':['proposed','partial','unresolved']},
        'scope':obj({'row_unit':{'enum':['person','person_period','household','survey']},'applies_if':ref('condition'),
                     'reference_period':{'type':['string','null']}}),
        'dependencies':{**refs(), 'description':"GLD outputs actually referenced by this proposal's conditions or expressions."},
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
        'label_review_requests': {
            **arr(ref('label_review_request')),
            'description': (
                'Label gaps discovered while preparing this proposal. These are '
                'reported for later human review and never alter labels during '
                'the current harmonization run.'
            ),
        },
        'construction':{'oneOf':[{'type':'null'}]+[available_shapes[s] for s in policy['allowed_strategies']]},
        'domain':{'oneOf':[{'type':'null'},domain]},
        'preserve_and_compare':preserve_and_compare,
        'limitations':arr(obj({'affected_refs':refs(),'issue':TEXT,'needed_evidence':TEXT}))
    }
    output=obj(output_properties)
    guards={k:copy.deepcopy(contract[k]) for k in ('type','required','properties','allOf')}
    output.update({'$schema':DRAFT,'$id':'urn:gld:output:' + variable + ':' + PROPOSAL_SCHEMA_VERSION,
        'title':'GLD '+variable+' agent output',
        'description':('Survey-specific proposal bound to one approved assembled dataset. Source ids are exact assembled column names; raw-file provenance stays in the assembly manifest. '
                       + ('Selected questions may supply executable routing evidence for the single construction object. ' if variable in STRUCTURED_ROUTE_VARIABLES else 'Selected questions and bindings are supporting evidence only and cannot be executable inputs for this variable. ')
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


def build():
    sources=json.loads((ROOT/'schema-sources.json').read_text())
    policies=json.loads((ROOT/'schema-policies.json').read_text())
    scopes=catalog_scopes()
    with (ROOT/'construction-strategies.csv').open() as stream:
        historical_rows={r['gld_variable']:r for r in csv.DictReader(stream)}
    deferred=set(scopes['deferred'])
    restorations=set(sources.get('catalog_scope_restorations',{}))
    if not deferred <= set(historical_rows):
        raise ValueError('Deferred variable is absent from construction table')
    if set(policies) != set(scopes['active']) or set(policies) != set(sources['files']):
        raise ValueError('Scope mismatch between sources and policies')
    if deferred & set(policies):
        raise ValueError('Deferred variables cannot have active policies')
    if set(policies) - set(historical_rows) != restorations:
        raise ValueError('Only audited scope restorations may sit outside the historical table')
    rows={}
    for variable in policies:
        rows[variable]=historical_rows.get(variable,{
            'gld_variable':variable,
            'historical_summary':'not_in_63_variable_table',
            'catalog_scope_basis':'restored_after_false_automatic_exclusion',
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
            destination.write_text(json.dumps(document,ensure_ascii=False,indent=2)+'\n')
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


def validate_proposal(proposal, available_columns=None,
                      available_category_values=None, output_schema=None):
    """Check schema and references against an optional assembly inventory.

    ``available_columns`` is the exact column inventory from the approved
    assembled dataset. Raw answers and provided classifications must name one
    of those columns directly. Derived sources are checked when their upstream
    cards are materialized, so they are not required in the base inventory.
    Dependency revision keys and SHA-256 shapes are checked here; the caller
    must compare their values with its approved-result store before execution.
    This function makes no semantic-equivalence or execution claim.
    """
    from jsonschema import Draft7Validator
    variable=proposal['variable']
    policies=json.loads((ROOT/'schema-policies.json').read_text())
    if variable not in policies:
        raise ValueError('Unknown GLD variable')
    schema=(copy.deepcopy(output_schema) if output_schema is not None else
            json.loads((ROOT/'output schema'/('output_'+variable+'.json')).read_text()))
    Draft7Validator.check_schema(schema)
    Draft7Validator(schema).validate(proposal)
    def unique(items,field='id'):
        result={item[field]:item for item in items}
        if len(result)!=len(items):raise ValueError('Duplicate '+field)
        return result
    sources=unique(proposal['sources']); evidence=unique(proposal['evidence'])
    questions=unique(proposal.get('questions',[]))
    declared_dependencies=set(proposal['dependencies'])
    known_dependencies=set().union(*(set(values) for values in catalog_scopes().values()))
    unknown_dependencies=sorted(declared_dependencies-known_dependencies)
    if unknown_dependencies:
        raise ValueError('Unknown GLD dependency: '+', '.join(unknown_dependencies))
    revision_dependencies=set(proposal['dependency_revisions'])
    if revision_dependencies != declared_dependencies:
        missing=sorted(declared_dependencies-revision_dependencies)
        extra=sorted(revision_dependencies-declared_dependencies)
        detail=[]
        if missing:detail.append('missing revisions: '+', '.join(missing))
        if extra:detail.append('extra revisions: '+', '.join(extra))
        raise ValueError('Dependency revisions must match dependencies exactly ('+'; '.join(detail)+')')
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
        missing = sorted(sid for sid, source in sources.items()
                         if source['kind'] != 'derived_source' and sid not in columns)
        if missing:
            raise ValueError('Source is absent from the approved assembly: ' + ', '.join(missing))
    category_values = None
    if available_category_values is not None:
        if not isinstance(available_category_values, dict):
            raise ValueError('Category profiles must map column names to values')
        category_values = {}
        for source_id, values in available_category_values.items():
            if not isinstance(source_id, str) or not source_id \
                    or isinstance(values, (str, bytes)):
                raise ValueError('Category profiles are malformed')
            try:
                category_values[source_id] = {
                    _scalar_identity(value) for value in values
                }
            except TypeError:
                raise ValueError('Category profiles are malformed') from None
    bindings=unique(proposal.get('bindings',[]),'question_id')
    for qid,binding in bindings.items():
        if qid not in questions:raise ValueError('Unknown bound question')
        if not set(binding['source_ids']) <= sources.keys():raise ValueError('Unknown binding source')
        options={_scalar_identity(o['code']) for o in questions[qid]['options']}
        for link in binding['code_map']:
            if (link['source_id'] not in binding['source_ids']
                    or _scalar_identity(link['question_code']) not in options):
                raise ValueError('Invalid response-code binding')
            if category_values is not None:
                observed = category_values.get(link['source_id'])
                if observed is None:
                    raise ValueError(
                        'Response-code binding lacks an enumerated categorical profile'
                    )
                if any(_scalar_identity(code) not in observed
                       for code in link['stored_codes']):
                    raise ValueError(
                        'Response-code binding names an unobserved stored value'
                    )
    for request in proposal['label_review_requests']:
        if available_columns is not None and request['source_id'] not in columns:
            raise ValueError('Label review source is absent from the approved assembly: '
                             + request['source_id'])
        if not set(request['question_ids']) <= questions.keys():
            raise ValueError('Label review request names an unknown question')
        if category_values is not None and request['label_kind']=='category':
            observed = category_values.get(request['source_id'])
            if observed is None:
                raise ValueError(
                    'Category label review lacks an enumerated categorical profile'
                )
            if any(_scalar_identity(value) not in observed
                   for value in request['raw_values']):
                raise ValueError(
                    'Category label review names an unobserved stored value'
                )
    missing_bindings=set()
    referenced_gld_variables={
        source_id for source_id, source in sources.items()
        if source['kind']=='derived_source'
    }
    if variable in referenced_gld_variables:
        raise ValueError('Variable depends on itself')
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
                    # ``question == null`` and ``question != null`` are
                    # missing-response tests, not claims that null is a
                    # printed questionnaire option.
                    missing_test = (
                        node['operator'] in ('eq', 'ne') and
                        node['value'] is None
                    )
                    if not missing_test and not all(code in allowed for code in tested):
                        raise ValueError('Unknown questionnaire response code')
            for key,value in node.items():
                if key=='source_id' or key in ('band_source_id','exact_source_id'):
                    if value not in sources:raise ValueError('Unknown source: '+value)
                elif key.endswith('source_ids'):
                    if not set(value)<=sources.keys():raise ValueError('Unknown source list')
                elif key=='question_id' and set(node)=={'question_id'}:
                    location=_json_pointer(anchor if anchor is not None else path)
                    if value not in questions:
                        raise ProposalReferenceError(
                            'Question input lacks evidence or binding' if data else
                            'Questionnaire condition names an unknown question',
                            (location, '/questions'))
                    if data and (value not in bindings or bindings[value]['status']!='matched'):
                        missing_bindings.add(value)
                        unbound_locations.add(location)
                elif key=='gld_variable':
                    referenced_gld_variables.add(value)
                    if value not in proposal['dependencies']:raise ValueError('Undeclared GLD dependency')
                    if value==variable:raise ValueError('Variable depends on itself')
                elif key=='evidence_refs':
                    if not set(value)<=evidence.keys():raise ValueError('Unknown evidence reference')
                questionnaire_logic = (
                    (len(path)==2 and path[0]=='questions' and key=='applies_if') or
                    (len(path)==3 and path[:2]==('construction','routes')
                     and key=='questionnaire_when'))
                child_anchor = (path+(key,) if key in ('when','questionnaire_when','applies_if')
                                else anchor)
                walk(value, path+(key,), data and not questionnaire_logic, child_anchor)
    walk(proposal)
    if declared_dependencies != referenced_gld_variables:
        unused=sorted(declared_dependencies-referenced_gld_variables)
        raise ValueError('Proposal dependencies must be exactly the referenced GLD outputs'
                         + (': '+', '.join(unused) if unused else ''))
    construction=proposal['construction']
    routes=construction.get('routes') if isinstance(construction,dict) else None
    for route_index,route in enumerate(routes or []):
        for substitute_index,substitute in enumerate(route.get('substitutes',[])):
            location=f'/construction/routes/{route_index}/substitutes/{substitute_index}'
            if not set(substitute['questions'])<=questions.keys():
                raise ProposalReferenceError('Substitution names an unknown question',
                                             (location, '/questions'))
            if substitute['kind']=='provided' and not any(
                    sources[source_id]['kind']=='provided_classification'
                    for source_id in substitute['source_ids']):
                raise ProposalReferenceError(
                    'A provided substitution needs a provided-classification source',
                    (location, '/sources'))
    if construction and construction['strategy']=='imputation':
        intervals=construction['intervals']
        codes=[]
        for interval in intervals:
            if interval['source_code'] in codes:raise ValueError('Duplicate interval code')
            codes.append(interval['source_code'])
            lower,upper=interval['lower'],interval['upper']
            if lower is None and upper is None:raise ValueError('Interval has no bounds')
            if lower is not None and upper is not None and lower>upper:raise ValueError('Reversed interval bounds')
            if lower is None and construction['open_lower_rule']=='not_supported':raise ValueError('Unsupported open lower interval')
        if variable=='age':
            open_upper=[item for item in intervals if item['upper'] is None]
            if len(open_upper)>1:raise ValueError('Age has more than one final open upper interval')
            if open_upper and any(item['lower'] >= open_upper[0]['lower'] for item in intervals if item is not open_upper[0]):
                raise ValueError('Open upper age band is not the final interval')
            ordered=sorted(intervals,key=lambda item:item['lower'])
            for left,right in zip(ordered,ordered[1:]):
                if left['upper'] is None or left['upper']>=right['lower']:raise ValueError('Age intervals overlap')
        if construction['method']=='donor_mean':
            donors=construction['donors']
            for collapse in donors['approved_cell_collapses']:
                if not set(collapse)<=set(donors['group_source_ids']):raise ValueError('Unknown donor collapse dimension')
    if construction and variable=='age':
        if construction['strategy']=='recode_or_standardize':
            from decimal import Decimal, InvalidOperation
            for mapping in construction['mapping']:
                for code in mapping['source_codes']:
                    try:
                        equal = not isinstance(code,bool) and Decimal(str(code)) == Decimal(str(mapping['target']))
                    except InvalidOperation:
                        equal = False
                    if not equal:raise ValueError('Exact-age normalization must preserve numeric age')
        if construction['strategy']=='calculation_or_derivation':
            expression=construction['expression']
            if len(expression['arguments'])!=2:raise ValueError('Completed years needs birth and interview inputs')
            def inputs(node):
                if isinstance(node,list):return set().union(*(inputs(x) for x in node))
                if isinstance(node,dict):
                    if set(node) in ({'source_id'},{'question_id'},{'gld_variable'}):return {json.dumps(node,sort_keys=True)}
                    return set().union(*(inputs(x) for x in node.values()))
                return set()
            date_info=proposal['domain']['date_evidence']
            for index,key in [(0,'birth_inputs'),(1,'interview_inputs')]:
                declared=inputs(date_info[key]); used=inputs(expression['arguments'][index])
                if not declared or declared!=used:raise ValueError('Date roles and expression inputs disagree')
    if construction and variable.startswith(('industrycat_isic','occup_isco')):
        domain=proposal['domain']
        if domain['representation']=='numeric' and not {1,2,3,4}<=set(domain['inspection_request']['digit_levels']):
            raise ValueError('Request numeric classification matches at each digit level')
        if construction['strategy']=='classification_crosswalk':
            if construction['target_classification']!=domain['target_revision']:
                raise ValueError('Crosswalk target and declared revision disagree')
            if domain['crosswalk']['availability']!='available' or construction['crosswalk_reference']!=domain['crosswalk']['reference']:
                raise ValueError('Crosswalk construction and evidence reference disagree')
        selection=domain['source_selection']
        candidates=unique(selection['candidates'])
        if set(sources) != {candidate['source_id'] for candidate in candidates.values()}:
            raise ValueError('Classification source selection must assess every declared source')
        selected=candidates.get(selection['selected_candidate_id'])
        if not selected:
            raise ValueError('Unknown selected classification candidate')
        if selected['role']!='coding_candidate' or selected['assessment']!='supported':
            raise ValueError('Selected classification candidate is not supported for coding')
        if construction['source_id']!=selected['source_id']:
            raise ValueError('Construction source and selected classification candidate disagree')
        if (domain['representation']!=selected['representation'] or
                domain['accepted_detail_digits']!=selected['target_detail_digits']):
            raise ValueError('Selected classification detail and declared output detail disagree')
        if (construction['strategy']=='classification_crosswalk' and
                selected['transformation']!='documented_crosswalk'):
            raise ValueError('Crosswalk construction must select its crosswalk candidate')
        def detail_rank(candidate):
            if candidate['role']!='coding_candidate' or candidate['assessment']!='supported':
                return -1
            if candidate['representation']=='numeric':
                return candidate['target_detail_digits']
            return 1
        if detail_rank(selected) != max(detail_rank(candidate) for candidate in candidates.values()):
            raise ValueError('A more detailed supported classification candidate is available')
        reviews=unique(selection['higher_detail_reviews'],'detail_digits')
        required_levels=(set(range(selected['target_detail_digits']+1,5))
                         if selected['representation']=='numeric' else {2,3,4})
        if set(reviews)!=required_levels:
            raise ValueError('Classification fallback lacks the required higher-detail reviews')
        for level,review in reviews.items():
            at_level={candidate_id:candidate for candidate_id,candidate in candidates.items()
                      if candidate['role']=='coding_candidate' and
                      candidate['representation']=='numeric' and
                      candidate['target_detail_digits']==level}
            if review['status']=='not_available':
                if at_level:
                    raise ValueError('A declared higher-detail candidate contradicts not-available review')
                continue
            reviewed=set(review['candidate_ids'])
            if not reviewed or not reviewed<=set(at_level):
                raise ValueError('Higher-detail review names an unknown candidate')
            expected=('invalid_after_supported_formats' if
                      review['status']=='invalid_after_supported_formats' else
                      'contradicted_by_documentation')
            if any(at_level[candidate_id]['assessment']!=expected for candidate_id in reviewed):
                raise ValueError('Higher-detail review and candidate assessment disagree')
    if construction and variable.startswith('industry_orig'):
        domain=proposal['domain']
        if construction['source_id']!=domain['selected_source_id']:
            raise ValueError('Construction source and selected original-industry source disagree')
        if domain['selected_source_id'] not in sources:
            raise ValueError('Unknown selected original-industry source')
        selected_source=sources[domain['selected_source_id']]
        def represents_zero(value):
            if value is None or isinstance(value,bool):
                return False
            from decimal import Decimal, InvalidOperation
            try:
                return Decimal(str(value).strip()) == 0
            except InvalidOperation:
                return False
        missing_zero=any(represents_zero(code) for code in selected_source['missing_codes'])
        treatment=domain['zero_handling']['treatment']
        if missing_zero != (treatment=='documented_missing_code'):
            raise ValueError('Zero missing-code treatment and selected source disagree')
        if treatment=='documented_missing_code':
            cited=[evidence[ref] for ref in domain['zero_handling']['evidence_refs']]
            if not any(item['kind'] in {'questionnaire','codebook','survey_document','metadata'}
                       and isinstance(item['quote'],str) and item['quote'].strip()
                       for item in cited):
                raise ValueError('Documented missing zero needs a quoted authoritative source')
        if construction['strategy']=='recode_or_standardize':
            zero_mappings=[mapping for mapping in construction['mapping']
                           if any(represents_zero(code) for code in mapping['source_codes'])]
            if treatment=='preserve_as_observed_code':
                if zero_mappings and not all(represents_zero(mapping['target'])
                                             for mapping in zero_mappings):
                    raise ValueError('Observed zero must be mapped to a preserved zero code')
            elif treatment=='not_observed' and zero_mappings:
                raise ValueError('Zero mapping contradicts not-observed declaration')
    comparison=proposal['preserve_and_compare']
    aligned_codes={}
    for alignment in comparison.get('code_alignment',[]):
        source_id=alignment['source_id']
        if source_id not in comparison['provided_source_ids']:
            raise ProposalReferenceError(
                'Code alignment names a source outside the provided-source list',
                ('/preserve_and_compare',))
        seen=aligned_codes.setdefault(source_id,set())
        for code in alignment['source_codes']:
            identity=_scalar_identity(code)
            if identity in seen:
                raise ProposalReferenceError(
                    'Code alignment gives one stored code twice for one source',
                    ('/preserve_and_compare',))
            seen.add(identity)
    preserved=unique(comparison['preserved_names'],'source_id')
    if not set(preserved)<=set(comparison['provided_source_ids']):raise ValueError('Alias is outside provided-source list')
    names=[p['name'] for p in preserved.values()]
    if len(set(names))!=len(names):raise ValueError('Duplicate preserved name')
    existing=set(sources) | columns
    for alias in names:
        if alias==variable or alias in existing:raise ValueError('Provided source alias collides with output or input')
    if construction and construction['strategy'] not in ('verified_gld_variable_retained','direct_copy'):
        provided={sid for sid,s in sources.items() if s['kind']=='provided_classification'}
        if not provided<=set(comparison['provided_source_ids']):raise ValueError('Provided classification is omitted from preservation plan')
        for sid in provided:
            if sid==variable and sid not in preserved:raise ValueError('Reconstructed target needs a provided-source alias')
        if provided and comparison['comparison']=='not_needed':raise ValueError('Explain unavailable comparison or request it')
    return {'schema_valid':True,'references_valid':True,
            'assembly_columns_checked':available_columns is not None,
            'semantic_review_required':True,'executed':False,
            'local_data_checked':False,'question_inputs_without_confirmed_bindings':sorted(missing_bindings),
            'unbound_question_locations':sorted(unbound_locations)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build',action='store_true')
    parser.add_argument('--validate',type=Path)
    args=parser.parse_args()
    if args.build:build()
    elif args.validate:print(json.dumps(validate_proposal(json.loads(args.validate.read_text()))))
    else:parser.error('Choose --build or --validate FILE')


if __name__=='__main__':main()
