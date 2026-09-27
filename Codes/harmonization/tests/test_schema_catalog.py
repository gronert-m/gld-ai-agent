"""Proposal-schema checks, including meaningful counterexamples. No survey runs."""
import copy
import csv
import json
from pathlib import Path
import sys
import unittest

from jsonschema import Draft7Validator, ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import schema_catalog as catalog


def source(column='raw_value', kind='raw_answer'):
    return {'id':column,'kind':kind,'missing_codes':[]}


def input_revision():
    return {
        'assembly_manifest': {'ref':'assembly-plan.json','sha256':'a' * 64},
        'assembled_dataset': {'ref':'assembled.dta','sha256':'b' * 64,'size':4096},
    }


def base(variable='age', status='proposed'):
    result={'schema_version':catalog.PROPOSAL_SCHEMA_VERSION,'variable':variable,
        'survey_id':'SYNTHETIC_SCHEMA_EXAMPLE','input_revision':input_revision(),
        'status':status,'scope':{'row_unit':'person','applies_if':{'always':True},'reference_period':None},
        'dependencies':[],'sources':[source()],
        'evidence':[{'id':'e1','kind':'profile','reference':'synthetic:profile','page':None,'quote':None}],
        'construction':{'strategy':'direct_copy','source_id':'raw_value','conversion':'identity',
                        'evidence_refs':['e1'],'explanation':'Synthetic exact source.'},
        'domain':{},'preserve_and_compare':{'provided_source_ids':[],'preserved_names':[],
                                           'comparison':'not_needed','reason':'No provided comparator in this fixture.'},
        'limitations':[]}
    if variable in catalog.QUESTIONNAIRE_VARIABLES:
        result.update(questions=[],bindings=[])
    return result


def age_exact():
    result=base()
    result['domain']={'source_form':'exact_age_years','unit':'completed_years','preferred_sources_unavailable':[]}
    return result


def age_bands():
    result=age_exact()
    result['construction']={'strategy':'imputation','method':'age_band_median','band_source_id':'raw_value',
        'intervals':[{'source_code':'0-4','lower':0,'upper':4,'evidence_refs':['e1']},
                     {'source_code':'85+','lower':85,'upper':None,'evidence_refs':['e1']}],
        'declared_imputation':True,'closed_band_rule':'lower_integer_median','open_upper_rule':'lower_bound',
        'open_lower_rule':'not_supported','evidence_refs':['e1'],'explanation':'Synthetic printed bands only.'}
    result['domain']['source_form']='age_band_years'
    result['domain']['preferred_sources_unavailable']=[{'source_form':form,'reason':'Absent in this synthetic fixture.',
                                                       'evidence_refs':['e1']} for form in ['exact_age_years','age_from_dates']]
    return result


def age_dates():
    result=age_exact()
    result['sources']=[source('birth_date'),source('interview_date')]
    result['construction']={'strategy':'calculation_or_derivation',
        'expression':{'operator':'completed_years','arguments':[{'input':{'source_id':'birth_date'}},{'input':{'source_id':'interview_date'}}],
                      'parameters':[]},
        'input_units':[{'input':{'source_id':sid},'unit_or_format':'YYYY-MM-DD'} for sid in ['birth_date','interview_date']],
        'evidence_refs':['e1'],'explanation':'Completed years at interview; synthetic sources.'}
    result['domain']={'source_form':'age_from_dates','unit':'completed_years',
        'preferred_sources_unavailable':[{'source_form':'exact_age_years','reason':'Absent in fixture.','evidence_refs':['e1']}],
        'date_evidence':{'birth_inputs':[{'source_id':'birth_date'}],'interview_inputs':[{'source_id':'interview_date'}],
                         'formats':'YYYY-MM-DD','interview_reference_date':'Recorded interview date',
                         'completed_years_rule':'Subtract one when the birthday has not occurred by interview.'}}
    return result


def unresolved(variable):
    result=base(variable,'unresolved')
    result.update(construction=None,domain=None,sources=[],evidence=[],limitations=[{
        'affected_refs':[],'issue':'No defensible source identified in this synthetic example.',
        'needed_evidence':'Retained answers or a supported provided classification.'}])
    return result


def lstatus_routing():
    result=base('lstatus')
    result['sources']=[source('q1'),source('q2')]
    result['questions']=[{'id':qid,'document_id':'synthetic-form','printed_id':qid,'page':1,
        'text_en':text,'wording':'original_english','response_type':'single_choice',
        'options':[{'code':1,'text_en':'Yes'},{'code':2,'text_en':'No'}],
        'applies_if':{'always':True},'reference_period':'Last seven days','evidence_refs':['e1']}
        for qid,text in [('Q1','Did you work on your farm for at least one hour?'),('Q2','Was production mainly for sale?')]]
    result['bindings']=[{'question_id':qid,'status':'matched','source_ids':[sid],
        'code_map':[{'question_code':code,'source_id':sid,'stored_codes':[code]} for code in [1,2]],
        'explanation':'Synthetic direct response binding.'} for qid,sid in [('Q1','q1'),('Q2','q2')]]
    result['status']='partial'
    result['construction']={'strategy':'multi_question_construction','routes':[{
        'when':{'all':[{'input':{'question_id':qid},'operator':'eq','value':1} for qid in ['Q1','Q2']]},
        'assign':{'variable':'lstatus','value':1},'evidence_refs':['e1'],
        'explanation':'One synthetic employment path requiring work and market orientation.'}],
        'assignment_policy':'first_conclusive_route','otherwise':'unresolved_missing','unknown_conditions':'preserve_unknown',
        'evidence_refs':['e1'],'explanation':'Only the farm employment path is illustrated.'}
    result['domain']={'icls_dependency':'icls_v','employment_before_unemployment':True,
        'own_use_production':{'treatment':'Own-use work alone does not establish this employment path.','evidence_refs':['e1']},
        'outside_lf_policy':'provided_or_all_applicable_tests_conclusively_negative',
        'missing_response_policy':'unknown_unless_documented_skip','reference_period_evidence_refs':['e1']}
    result['limitations']=[{'affected_refs':[],'issue':'Other employment and unemployment paths omitted from this example.',
                            'needed_evidence':'Remaining questionnaire and inputs.'}]
    return result


def classification(variable='occup_isco'):
    result=base(variable)
    result['construction']={'strategy':'recode_or_standardize','source_id':'raw_value',
        'mapping':[{'source_codes':['51'],'target':'5100','evidence_refs':['e1']}],
        'unmapped':'missing_and_flag','evidence_refs':['e1'],'explanation':'Synthetic documented two-digit group.'}
    result['domain']={'system':'ISCO','target_revision':'isco_2008','revision_evidence_refs':['e1'],
        'crosswalk':{'availability':'not_needed','reference':None,'reason':'Synthetic source already uses the target classification.'},
        'inspection_request':{'all_distinct_codes':True,'digit_levels':[1,2,3,4],
            'reference_revisions':['isco_2008'],'count_distinct_and_record_matches':True,'test_prefix_consistency':True,
            'check_within_person_detail':True,'preserve_leading_zeros':True,'test_documented_candidate_formats':True},
        'representation':'numeric','accepted_detail_digits':2,
        'detail_policy':'uniform_documented_detail_or_uniform_two_digit_fallback'}
    if variable.startswith('industry'):
        result['domain'].update(system='ISIC',target_revision='isic_4',representation='section_letter',accepted_detail_digits=None)
        result['domain']['inspection_request'].update(digit_levels=[],reference_revisions=['isic_4'])
        result['construction']['mapping'][0].update(source_codes=['A'],target='A')
    return result


def wage_brackets():
    result=base('wage_no_compen')
    result['construction']={'strategy':'imputation','method':'interval_midpoint','band_source_id':'raw_value',
        'intervals':[{'source_code':1,'lower':100,'upper':200,'evidence_refs':['e1']}],
        'declared_imputation':True,'closed_band_rule':'midpoint','open_upper_rule':'lower_bound',
        'open_lower_rule':'zero_if_documented_nonnegative','evidence_refs':['e1'],'explanation':'Synthetic wage brackets.'}
    result['domain']={'currency':'GEL','monetary_scale':'Units','amount_reference_unit':'Monthly',
        'paired_unit_variable':'unitwage','job':'primary','reference_family':'seven_day','keep_valid_exact_amounts':True,
        'included_component_source_ids':['raw_value'],'excluded_components_reason':'No other wage components in this fixture.'}
    return result


class SchemaCatalogTests(unittest.TestCase):
    def reject(self, proposal):
        with self.assertRaises((ValueError,ValidationError)):
            catalog.validate_proposal(proposal)

    def test_exact_scope_and_schema_validity(self):
        with (catalog.ROOT/'construction-strategies.csv').open() as f:
            variables={r['gld_variable'] for r in csv.DictReader(f)}
        self.assertEqual(len(variables),63)
        for folder,prefix in [('contract schema','contract_'),('output schema','output_')]:
            paths=list((catalog.ROOT/folder).glob('*.json'))
            self.assertEqual({p.stem.removeprefix(prefix) for p in paths},variables)
            for path in paths:
                with self.subTest(file=path.name):Draft7Validator.check_schema(json.loads(path.read_text()))

    def test_every_variable_has_honest_unresolved_path(self):
        policies=json.loads((catalog.ROOT/'schema-policies.json').read_text())
        for variable in policies:
            with self.subTest(variable=variable):catalog.validate_proposal(unresolved(variable))

    def test_saved_examples_validate(self):
        paths=list((Path(__file__).parent/'schema_fixtures').glob('*.json'))
        self.assertEqual(len(paths),8)
        for path in paths:
            with self.subTest(file=path.name):catalog.validate_proposal(json.loads(path.read_text()))

    def test_output_compiles_the_matching_contract(self):
        for path in (catalog.ROOT/'contract schema').glob('contract_*.json'):
            contract=json.loads(path.read_text())
            output=json.loads((catalog.ROOT/'output schema'/path.name.replace('contract_','output_',1)).read_text())
            with self.subTest(variable=contract['properties']['variable']['const']):
                self.assertEqual(output['allOf'][0],{k:contract[k] for k in ('type','required','properties','allOf')})
                self.assertEqual(output['$defs']['value'],contract['$defs']['value'])

    def test_questionnaire_is_limited_to_the_requested_variables(self):
        policies=json.loads((catalog.ROOT/'schema-policies.json').read_text())
        education=set()
        for path in (catalog.ROOT/'contract schema').glob('contract_*.json'):
            contract=json.loads(path.read_text())
            if contract['x-gld']['module']=='MOD-EDU':
                education.add(contract['properties']['variable']['const'])
        self.assertEqual(education,{
            'ed_mod_age','school','literacy','educat7','educat_orig','educat_isced'})
        self.assertEqual(catalog.QUESTIONNAIRE_VARIABLES,
                         education|{'lstatus','wage_no_compen','unitwage'})
        for variable in policies:
            schema=json.loads((catalog.ROOT/'output schema'/('output_'+variable+'.json')).read_text())
            expected=variable in catalog.QUESTIONNAIRE_VARIABLES
            with self.subTest(variable=variable):
                self.assertEqual('questions' in schema['properties'],expected)
                self.assertEqual('bindings' in schema['properties'],expected)
                self.assertEqual('questions' in schema['required'],expected)
                self.assertEqual('bindings' in schema['required'],expected)
                self.assertEqual('question' in schema['$defs'],expected)
                self.assertEqual('binding' in schema['$defs'],expected)
                input_kinds={next(iter(choice['properties'])) for choice in schema['$defs']['input']['oneOf']}
                self.assertEqual('question_id' in input_kinds,expected)
                evidence_kinds=schema['$defs']['evidence']['properties']['kind']['enum']
                self.assertIn('questionnaire',evidence_kinds)
        p=age_exact();p.update(questions=[],bindings=[]);self.reject(p)
        p=age_exact();p['evidence'][0].update(kind='questionnaire',page=1,quote='How old are you?')
        catalog.validate_proposal(p)
        p=age_exact();p['scope']['applies_if']={
            'input':{'question_id':'Q1'},'operator':'eq','value':1};self.reject(p)
        p=lstatus_routing();p['evidence'][0].update(
            kind='questionnaire',reference='synthetic-form',page=1,
            quote='Did you work on your farm for at least one hour?')
        catalog.validate_proposal(p)

    def test_questionnaire_fact_outside_contract_stops_as_a_limitation(self):
        p=age_exact()
        p['status']='partial'
        p['evidence'][0].update(
            kind='questionnaire',reference='synthetic-form:Q1',page=1,
            quote='Record age in months for children under one year.')
        p['limitations']=[{
            'affected_refs':['e1'],
            'issue':'The questionnaire has an infant-month rule that the age contract does not represent.',
            'needed_evidence':'A reviewed contract decision for converting or retaining infant ages.',
        }]
        catalog.validate_proposal(p)

    def test_age_modes_and_numeric_text(self):
        for proposal in [age_exact(),age_dates(),age_bands()]:catalog.validate_proposal(proposal)
        proposal=age_exact(); proposal['construction']['conversion']='lossless_numeric'
        catalog.validate_proposal(proposal)

    def test_age_safeguards(self):
        cases=[]
        p=age_exact();p['construction']['conversion']='lossless_string';cases.append(p)
        p=age_exact();p['domain']['source_form']='age_band_years';cases.append(p)
        p=age_exact();p['construction']={'strategy':'fixed_value_or_metadata','value':30,'context_basis':'Guess','evidence_refs':['e1'],'explanation':'Guess'};cases.append(p)
        p=age_bands();p['construction']['closed_band_rule']='midpoint';cases.append(p)
        p=age_bands();p['domain']['preferred_sources_unavailable'].pop();cases.append(p)
        p=age_bands();p['construction']['intervals'][0]['lower']=None;cases.append(p)
        p=age_bands();p['construction']['intervals'][0]['upper']=None;cases.append(p)
        p=age_bands();p['construction']['intervals'][0]['upper']=90;cases.append(p)
        p=age_dates();p['construction']['expression']['arguments']=[{'literal':40}];cases.append(p)
        p=age_dates();p['construction']['expression']['arguments'].reverse();cases.append(p)
        for i,p in enumerate(cases):
            with self.subTest(case=i):self.reject(p)

    def test_age_recode_cannot_disguise_band_imputation(self):
        p=age_exact();p['construction']={'strategy':'recode_or_standardize','source_id':'raw_value',
            'mapping':[{'source_codes':['025'],'target':25,'evidence_refs':['e1']}],
            'unmapped':'missing_and_flag','evidence_refs':['e1'],'explanation':'Lossless exact-age normalization.'}
        catalog.validate_proposal(p)
        p['construction']['mapping'][0].update(source_codes=['85+'],target=99);self.reject(p)

    def test_routing_and_missing_binding_visibility(self):
        p=lstatus_routing();catalog.validate_proposal(p)
        p['bindings'][0].update(status='missing',source_ids=[],code_map=[])
        result=catalog.validate_proposal(p)
        self.assertEqual(result['question_inputs_without_confirmed_bindings'],['Q1'])
        self.assertFalse(result['executed'])
        p['construction']['routes'][0]['when']['all'][0]['value']=777;self.reject(p)

    def test_output_domains_and_references(self):
        p=lstatus_routing();p['construction']['routes'][0]['assign']['value']=4;self.reject(p)
        p=lstatus_routing();p['construction']['routes'][0]['assign']['variable']='age';self.reject(p)
        p=age_exact();p['construction']['source_id']='imaginary';self.reject(p)
        p=age_exact();p['construction']['evidence_refs']=['invented'];self.reject(p)
        p=age_exact();p['measured_count']=100;self.reject(p)
        p=age_exact();p['status']='partial';self.reject(p)

    def test_classification_formats_and_crosswalk(self):
        catalog.validate_proposal(classification())
        catalog.validate_proposal(classification('industrycat_isic'))
        p=classification();p['construction']['mapping'][0]['target']='banana';self.reject(p)
        p=classification();p['construction']['mapping'][0]['target']='51';self.reject(p)
        p=classification();p['domain']['crosswalk'].update(availability='available',reference='official-crosswalk');self.reject(p)
        p['construction']={'strategy':'classification_crosswalk','source_id':'raw_value','crosswalk_reference':'official-crosswalk',
            'source_classification':'national','target_classification':'isco_2008','mapping_direction':'source_to_target',
            'ambiguous_matches':'flag_for_review','unmatched':'missing_and_flag','evidence_refs':['e1'],'explanation':'Use documented crosswalk.'}
        catalog.validate_proposal(p)

    def test_wage_brackets_and_donors(self):
        p=wage_brackets();catalog.validate_proposal(p)
        p['construction']['intervals'][0].update(lower=None,upper=None);self.reject(p)
        p=wage_brackets();p['construction']['method']='donor_mean';self.reject(p)
        p['sources'] += [source('exact_wage'),source('industry')]
        p['construction']['donors']={'exact_source_id':'exact_wage','group_source_ids':['industry'],'minimum_donors':5,
            'use_imputed_donors':False,'preserve_exact_reporters':True,'fallback':'bracket_rule',
            'approved_cell_collapses':[['industry']],'keep_within_interval':True}
        catalog.validate_proposal(p)
        p['construction']['donors']['use_imputed_donors']=True;self.reject(p)
        p['construction']['donors']['use_imputed_donors']=False
        p['construction']['donors']['approved_cell_collapses']=[['unknown']];self.reject(p)

    def test_provided_variable_preservation(self):
        p=lstatus_routing();p['sources'].append(source('lstatus','provided_classification'))
        self.reject(p)
        p['preserve_and_compare'].update(provided_source_ids=['lstatus'],comparison='requested')
        self.reject(p)
        p['preserve_and_compare']['preserved_names']=[{'source_id':'lstatus','name':'lstatus_provided'}]
        catalog.validate_proposal(p)
        p['preserve_and_compare']['preserved_names'][0]['name']='q1';self.reject(p)
        p['preserve_and_compare']['preserved_names'][0]['name']='lstatus_provided'
        with self.assertRaisesRegex(ValueError, 'collides'):
            catalog.validate_proposal(
                p, available_columns={'q1','q2','lstatus','lstatus_provided'})

    def test_sources_are_direct_assembly_columns(self):
        p=age_exact()
        result=catalog.validate_proposal(p, available_columns={'raw_value','other'})
        self.assertTrue(result['assembly_columns_checked'])
        with self.assertRaisesRegex(ValueError, 'absent from the approved assembly'):
            catalog.validate_proposal(p, available_columns={'src_raw_value'})
        with self.assertRaisesRegex(ValueError, 'collection of column names'):
            catalog.validate_proposal(p, available_columns='raw_value')
        p['sources'][0]['execution_variable']='raw_value'
        self.reject(p)

    def test_assembly_inventory_handles_source_roles(self):
        p=age_exact();p['sources'][0]['kind']='derived_source'
        catalog.validate_proposal(p, available_columns=set())
        catalog.validate_proposal(unresolved('age'), available_columns=set())
        p=lstatus_routing();p['sources'].append(source('lstatus','provided_classification'))
        p['preserve_and_compare'].update(provided_source_ids=['lstatus'],comparison='requested',
            preserved_names=[{'source_id':'lstatus','name':'lstatus_provided'}])
        with self.assertRaisesRegex(ValueError, 'lstatus'):
            catalog.validate_proposal(p, available_columns={'q1','q2'})

    def test_proposal_is_bound_to_assembly_revision(self):
        p=age_exact();p.pop('input_revision');self.reject(p)
        p=age_exact();p['input_revision']['assembled_dataset']['sha256']='not-a-sha';self.reject(p)
        p=age_exact();p['input_revision']['assembly_manifest'].pop('sha256');self.reject(p)
        p=age_exact();p['input_revision']['assembled_dataset']['size']=-1;self.reject(p)
        p=age_exact();p['schema_version']='1.0';self.reject(p)

    def test_contract_and_output_agree_on_literal_domains(self):
        for variable,bad in [('ed_mod_age',-3),('hsize',2.5),('educat_isced',200.5),('harmonization','OTHER'),('countrycode','Unknown')]:
            schema=json.loads((catalog.ROOT/'contract schema'/('contract_'+variable+'.json')).read_text())
            with self.subTest(variable=variable),self.assertRaises(ValidationError):
                Draft7Validator(schema['$defs']['value']).validate(bad)
        schema=json.loads((catalog.ROOT/'contract schema'/'contract_age.json').read_text())
        with self.assertRaises(ValidationError):Draft7Validator(schema).validate({'variable':'age','status':'proposed','construction':None})


if __name__=='__main__':unittest.main()
