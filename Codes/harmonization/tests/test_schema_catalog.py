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


SHARED_PAYLOAD_SHA256 = "c" * 64
EVIDENCE_REVISION = "d" * 64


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
        'shared_payload_sha256':SHARED_PAYLOAD_SHA256,
        'status':status,'scope':{'row_unit':'person','applies_if':{'always':True},'reference_period':None},
        'dependencies':[],'dependency_revisions':{},'sources':[source()],
        'evidence':[{'id':'e1','kind':'profile','reference':'synthetic:profile','page':None,'quote':None}],
        'questions':[],'bindings':[],
        'construction':{'strategy':'direct_copy','source_id':'raw_value','conversion':'identity',
                        'evidence_refs':['e1'],'explanation':'Synthetic exact source.'},
        'domain':{},'preserve_and_compare':{'provided_source_ids':[],'preserved_names':[],
                                           'comparison':'not_needed','reason':'No provided comparator in this fixture.'},
        'limitations':[]}
    return result


def age_exact():
    result=base()
    result['domain']={'source_form':'exact_age_years','unit':'years','preferred_sources_unavailable':[]}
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
        'expression':{'operator':'age_at_interview','arguments':[{'input':{'source_id':'birth_date'}},{'input':{'source_id':'interview_date'}}],
                      'parameters':[]},
        'input_units':[{'input':{'source_id':sid},'unit_or_format':'YYYY-MM-DD'} for sid in ['birth_date','interview_date']],
        'evidence_refs':['e1'],'explanation':'Completed years at interview; synthetic sources.'}
    result['domain']={'source_form':'age_from_dates','unit':'years',
        'preferred_sources_unavailable':[{'source_form':'exact_age_years','reason':'Absent in fixture.','evidence_refs':['e1']}],
        'date_evidence':{'birth_inputs':[{'source_id':'birth_date'}],'interview_inputs':[{'source_id':'interview_date'}],
                         'formats':'YYYY-MM-DD','interview_reference_date':'Recorded interview date',
                         'age_calculation_rule':'Subtract one when the birthday has not occurred by interview.'}}
    return result


def unresolved(variable):
    result=base(variable,'unresolved')
    result.update(construction=None,domain=None,sources=[],evidence=[],limitations=[{
        'affected_refs':[],'issue':'No defensible source identified in this synthetic example.',
        'needed_evidence':'Retained answers or a supported provided classification.'}])
    return result


def questionnaire_logic(condition):
    """D1: every lstatus route carries its questionnaire logic.

    The shape-only test helpers use a copy of the data condition when it
    reads questions only, else "always"."""
    def question_only(node):
        if isinstance(node, list):
            return all(question_only(child) for child in node)
        if isinstance(node, dict):
            if 'source_id' in node or 'gld_variable' in node:
                return False
            return all(question_only(child) for child in node.values())
        return True
    return copy.deepcopy(condition) if question_only(condition) else {'always': True}


def lstatus_routing():
    result=base('lstatus')
    result['sources']=[source('q1'),source('q2')]
    result['questions']=[{'id':qid,'document_id':'synthetic-form','printed_id':qid,'page':1,
        'text_en':text,'wording':'original_english','response_type':'single_choice',
        'options':[{'code':1,'text_en':'Yes'},{'code':2,'text_en':'No'}],
        'universe':'All working-age respondents','routing':None,
        'applies_if':{'always':True},'reference_period':'Last seven days','evidence_refs':['e1']}
        for qid,text in [('Q1','Did you work on your farm for at least one hour?'),('Q2','Was production mainly for sale?')]]
    result['bindings']=[{'question_id':qid,'status':'matched','source_ids':[sid],
        'code_map':[{'question_code':code,'source_id':sid,'stored_codes':[code]} for code in [1,2]],
        'explanation':'Synthetic direct response binding.'} for qid,sid in [('Q1','q1'),('Q2','q2')]]
    result['status']='partial'
    # D1: every lstatus route carries its questionnaire logic.
    result['construction']={'strategy':'multi_question_construction','routes':[{
        'when':{'all':[{'input':{'question_id':qid},'operator':'eq','value':1} for qid in ['Q1','Q2']]},
        'questionnaire_when':{'all':[{'input':{'question_id':qid},'operator':'eq','value':1} for qid in ['Q1','Q2']]},
        'assign':{'variable':'lstatus','value':1},'evidence_refs':['e1'],
        'explanation':'One synthetic employment path requiring work and market orientation.'}],
        'assignment_policy':'first_conclusive_route','otherwise':'unresolved_missing','unknown_conditions':'preserve_unknown',
        'evidence_refs':['e1'],'explanation':'Only the farm employment path is illustrated.'}
    # F11: the domain keeps only the own-use treatment.
    result['domain']={'own_use_production':{
        'treatment':'Own-use work alone does not establish this employment path.'}}
    result['limitations']=[{'affected_refs':[],'issue':'Other employment and unemployment paths omitted from this example.',
                            'needed_evidence':'Remaining questionnaire and inputs.'}]
    return result


def classification(variable='occup_isco'):
    result=base(variable)
    result['construction']={'strategy':'recode_or_standardize','source_id':'raw_value',
        'mapping':[{'source_codes':['5112'],'target':'5112','evidence_refs':['e1']}],
        'unmapped':'missing_and_flag','evidence_refs':['e1'],'explanation':'Synthetic documented four-digit group.'}
    result['domain']={'system':'ISCO','target_revision':'isco_2008','revision_evidence_refs':['e1'],
        'crosswalk':{'availability':'not_needed','reference':None,'reason':'Synthetic source already uses the target classification.'},
        'inspection_request':{'all_distinct_codes':True,'digit_levels':[1,2,3,4],
            'reference_revisions':['isco_2008'],'count_distinct_and_record_matches':True,'test_prefix_consistency':True,
            'check_within_person_detail':True,'preserve_leading_zeros':True,'test_documented_candidate_formats':True},
        'representation':'numeric','accepted_detail_digits':4,
        'source_selection':{'policy':'most_detailed_supported','all_sources_reviewed':True,
            'candidates':[{'id':'raw-four-digit','source_id':'raw_value','role':'coding_candidate',
                'transformation':'as_documented','representation':'numeric',
                'target_detail_digits':4,'assessment':'supported','evidence_refs':['e1'],
                'explanation':'The synthetic source contains a documented four-digit group.'}],
            'selected_candidate_id':'raw-four-digit','higher_detail_reviews':[]},
        'detail_policy':'most_detailed_supported_then_uniform_two_digit_fallback'}
    if variable.startswith('industry'):
        result['domain'].update(system='ISIC',target_revision='isic_4')
        result['domain']['inspection_request']['reference_revisions']=['isic_4']
        result['construction']['mapping'][0].update(source_codes=['8610'],target='8610')
    return result


def classification_fallback(variable, representation='numeric', detail=2):
    result=classification(variable)
    is_industry=variable.startswith('industry')
    if representation=='section_letter':
        result['construction']['mapping'][0].update(source_codes=['A'],target='A')
        result['domain'].update(representation='section_letter',accepted_detail_digits=None)
        result['domain']['inspection_request']['digit_levels']=[]
        candidate=result['domain']['source_selection']['candidates'][0]
        candidate.update(id='raw-section',transformation='section_letter',
                         representation='section_letter',target_detail_digits=None,
                         explanation='Only a documented section letter remains supported.')
        result['domain']['source_selection']['selected_candidate_id']='raw-section'
        required=(2,3,4)
    else:
        raw='51' if detail==2 else '511'
        target='5100' if detail==2 else '5110'
        result['construction']['mapping'][0].update(source_codes=[raw],target=target)
        result['domain']['accepted_detail_digits']=detail
        candidate=result['domain']['source_selection']['candidates'][0]
        candidate.update(id=f'raw-{detail}-digit',transformation='right_pad_documented_group',
                         target_detail_digits=detail,
                         explanation=f'Only documented {detail}-digit detail remains supported.')
        result['domain']['source_selection']['selected_candidate_id']=candidate['id']
        required=range(detail+1,5)
    result['domain']['source_selection']['higher_detail_reviews']=[{
        'detail_digits':level,'status':'not_available','candidate_ids':[],
        'evidence_refs':['e1'],'explanation':f'No {level}-digit source is available.'}
        for level in required]
    if representation=='section_letter' and not is_industry:
        raise ValueError('ISCO has no section-letter fallback')
    return result


def industry_original(variable='industry_orig', zero='preserve_as_observed_code'):
    result=base(variable)
    result['construction']={'strategy':'direct_copy','source_id':'raw_value',
        'conversion':'lossless_string','evidence_refs':['e1'],
        'explanation':'Preserve the synthetic original industry code as text.'}
    result['domain']={'selected_source_id':'raw_value','preserve_original_codes':True,
        'zero_handling':{'treatment':zero,'evidence_refs':['e1'],
                         'explanation':'Synthetic zero-code decision.'}}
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


# Added (2026-09-30, B1 run loop): the 15 variables that the owner deferred
# on 2026-09-30 (BUILD-PLAN.md section 2).
# CHANGED (2026-11-12, section 10): the owner restored the second-job
# variables for the agent Secondary activity, so 4 of the 15 deferrals of B1
# stay. The list held the nine second-job variables and their two automatic
# variables too.
B1_DEFERRED = ('panel', 't_hours_total', 't_hours_others', 'njobs')
# The second-job variables of section 10: 11 active and 2 automatic.
SECOND_JOB_ACTIVE = (
    'empstat_2', 'ocusec_2', 'whours_2', 'industry_orig_2', 'industrycat_isic_2',
    'industrycat10_2', 'occup_orig_2', 'occup_isco_2', 'occup_2',
    'wage_no_compen_2', 'unitwage_2',
)
SECOND_JOB_AUTOMATIC = ('industrycat4_2', 'occup_skill_2')


class SchemaCatalogTests(unittest.TestCase):
    def reject(self, proposal):
        with self.assertRaises((ValueError,ValidationError)):
            catalog.validate_proposal(proposal)

    def test_exact_scope_and_schema_validity(self):
        sources=json.loads((catalog.ROOT/'schema-sources.json').read_text())
        with (catalog.ROOT/'construction-strategies.csv').open() as f:
            historical={r['gld_variable'] for r in csv.DictReader(f)}
        deferred=set(sources['deferred_variables'])
        restorations=set(sources['catalog_scope_restorations'])
        # CHANGED (2026-11-12, section 10): the two variables that the owner
        # added (catalog_scope_additions) are active and outside the
        # historical table. Owner, 2026-11-12: "we'll do a find and fill for
        # all the secondary activity questions".
        additions=set(sources['catalog_scope_additions'])
        self.assertEqual(additions,{'wage_no_compen_2','unitwage_2'})
        variables=(historical-deferred)|restorations|additions
        # CHANGED (2026-09-30, household fill): the owner deferred subnatidsurvey:
        # "leave subnatidsurvey missing for now". 64 active, 3 deferred.
        # CHANGED (2026-09-30, B1 run loop): the owner deferred 15 more
        # variables: "lets ignore panel for now", "Lets not code secondary
        # employment for now" and "can we remove t_hours_total and
        # t_hours-others here and njobs?" 51 active, 18 deferred, and no
        # restoration stays active.
        # CHANGED (2026-11-12, section 10): 7 deferred and 62 active. It was
        # 18 and 51. The owner restored the nine second-job variables with
        # their two automatic variables, and added the wage pair of the
        # second job: "Yes, whatever I said about second job variables,
        # forget about that."
        self.assertEqual(deferred,{'educat_isced','isced_version','subnatidsurvey',
            'panel','t_hours_total','t_hours_others','njobs'})
        self.assertEqual(restorations,set())
        self.assertEqual(len(historical),63)
        self.assertEqual(len(variables),62)
        for folder,prefix in [('contract schema','contract_'),('output schema','output_')]:
            paths=list((catalog.ROOT/folder).glob('*.json'))
            self.assertEqual({p.stem.removeprefix(prefix) for p in paths},variables)
            for path in paths:
                with self.subTest(file=path.name):Draft7Validator.check_schema(json.loads(path.read_text()))

    def test_the_build_scope_check_accepts_a_deferral_with_a_guidance_file(self):
        # Added (2026-09-30, household fill): the owner deferred
        # subnatidsurvey, which is not in the historical table. A deferred
        # variable needs a historical row or a deferred guidance file.
        sources=json.loads((catalog.ROOT/'schema-sources.json').read_text())
        policies=json.loads((catalog.ROOT/'schema-policies.json').read_text())
        with (catalog.ROOT/'construction-strategies.csv').open() as f:
            historical={r['gld_variable']:r for r in csv.DictReader(f)}
        self.assertNotIn('subnatidsurvey',historical)
        catalog._check_build_scope(sources,policies,historical)
        without=copy.deepcopy(sources)
        del without['deferred_guidance_files']['subnatidsurvey']
        with self.assertRaisesRegex(ValueError,'no deferred guidance file'):
            catalog._check_build_scope(without,policies,historical)
        # A deferred variable with an active policy is refused.
        active=copy.deepcopy(policies)
        active['subnatidsurvey']=copy.deepcopy(policies['subnatid1'])
        with self.assertRaises(ValueError):
            catalog._check_build_scope(sources,active,historical)

    def test_catalog_scopes_are_the_single_disjoint_73_variable_inventory(self):
        scopes=catalog.catalog_scopes()
        self.assertEqual(tuple(scopes),('active','automatic','deferred'))
        # CHANGED (2026-09-30, household fill): the owner deferred subnatidsurvey:
        # "leave subnatidsurvey missing for now". 64 active, 3 deferred.
        # CHANGED (2026-09-30, B1 run loop): the owner deferred 15 more
        # variables: "lets ignore panel for now", "Lets not code secondary
        # employment for now" and "can we remove t_hours_total and
        # t_hours-others here and njobs?" 51 active, 4 automatic, 18 deferred.
        # industrycat4_2 and occup_skill_2 leave the automatic scope with the
        # second job.
        # CHANGED (2026-11-12, section 10): 62 active, 6 automatic, 7
        # deferred, and 75 in all. It was 51, 4, 18 and 73. The owner
        # restored the second-job variables and added wage_no_compen_2 and
        # unitwage_2 for the agent Secondary activity. industrycat4_2 and
        # occup_skill_2 are automatic again.
        self.assertEqual({name:len(values) for name,values in scopes.items()},
                         {'active':62,'automatic':6,'deferred':7})
        self.assertTrue(all(tuple(sorted(values))==values for values in scopes.values()))
        self.assertEqual(len(set().union(*(set(values) for values in scopes.values()))),75)
        self.assertEqual(set(scopes['deferred']),{'educat_isced','isced_version','subnatidsurvey',
            'panel','t_hours_total','t_hours_others','njobs'})
        self.assertEqual(set(scopes['automatic']),{
            'educat4','educat5','industrycat4','occup_skill',
            'industrycat4_2','occup_skill_2'})
        self.assertTrue(set(SECOND_JOB_ACTIVE)<=set(scopes['active']))

    def test_the_fifteen_b1_deferrals_have_no_schema_and_no_payload(self):
        # Added (2026-09-30, B1 run loop): the owner deferred 15 variables:
        # "lets ignore panel for now", "Lets not code secondary employment for
        # now" and "can we remove t_hours_total and t_hours-others here and
        # njobs?" The catalog is 51 active, 4 automatic and 18 deferred.
        import payload_builder
        scopes=catalog.catalog_scopes()
        counts={name:len(values) for name,values in scopes.items()}
        # CHANGED (2026-11-12, section 10): 62, 6, 7 and 75. It was 51, 4, 18
        # and 73 (the owner added section 10). The four deferrals that stay
        # still have no schema and no payload, and each second-job variable
        # of the new agent has both.
        self.assertEqual(counts,{'active':62,'automatic':6,'deferred':7})
        self.assertEqual(sum(counts.values()),75)
        for variable in SECOND_JOB_ACTIVE:
            with self.subTest(restored=variable):
                contract,output=payload_builder._schema_packet(variable)
                self.assertTrue(contract['ref'].endswith(f'contract_{variable}.json'))
                self.assertTrue(output['ref'].endswith(f'output_{variable}.json'))
        for variable in SECOND_JOB_AUTOMATIC:
            with self.subTest(automatic=variable):
                with self.assertRaisesRegex(payload_builder.PayloadBuildError,'not active'):
                    payload_builder._schema_packet(variable)
        for variable in B1_DEFERRED:
            with self.subTest(variable=variable):
                self.assertIn(variable,scopes['deferred'])
                self.assertFalse((catalog.ROOT/'contract schema'/f'contract_{variable}.json').exists())
                self.assertFalse((catalog.ROOT/'output schema'/f'output_{variable}.json').exists())
                with self.assertRaisesRegex(payload_builder.PayloadBuildError,'not active'):
                    payload_builder._schema_packet(variable)
        # The correct case: an active variable of the same family still gets
        # its schema packet.
        for variable in ('empstat','whours','industry_orig','occup'):
            with self.subTest(active=variable):
                contract,output=payload_builder._schema_packet(variable)
                self.assertTrue(contract['ref'].endswith(f'contract_{variable}.json'))
                self.assertTrue(output['ref'].endswith(f'output_{variable}.json'))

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

    def test_questionnaire_evidence_is_universal_but_routing_is_limited(self):
        # CHANGED (2026-09-29, check cleanup): the owner ruled, "if they are
        # not important or add little value, then lets just remove". F9: no
        # module reads label review requests.
        policies=json.loads((catalog.ROOT/'schema-policies.json').read_text())
        education=set()
        for path in (catalog.ROOT/'contract schema').glob('contract_*.json'):
            contract=json.loads(path.read_text())
            if contract['x-gld']['module']=='MOD-EDU':
                education.add(contract['properties']['variable']['const'])
        self.assertEqual(education,{
            'ed_mod_age','school','literacy','educat7','educat_orig'})
        # CHANGED (2026-11-12, section 10): the wage pair of the second job
        # joins, as its primary counterpart.
        self.assertEqual(catalog.STRUCTURED_ROUTE_VARIABLES,
                         education|{'lstatus','wage_no_compen','unitwage',
                                    'wage_no_compen_2','unitwage_2'})
        self.assertIs(catalog.QUESTIONNAIRE_VARIABLES,
                      catalog.STRUCTURED_ROUTE_VARIABLES)
        # CHANGED (2026-10-04, routes for every category variable): the
        # question input belongs to the structured route variables and to
        # every category variable (QUESTION_INPUT_VARIABLES). Before, the
        # loop below asserted it for STRUCTURED_ROUTE_VARIABLES only. Owner,
        # 2026-10-04: "ok so that should be possible with any GLD
        # variable.., to build with several questions", then "yes do that".
        # The structured set and the questionnaire set above do not change.
        # CHANGED (2026-10-05, the number routes): and to the number route
        # variables (CHAIN_VARIABLES), so the routes of firmsize_l and
        # firmsize_u may read a question. It was STRUCTURED_ROUTE_VARIABLES
        # and CATEGORY_VARIABLES. Owner, 2026-10-05: "we should dadd that fo
        # rall variables taht allow multi_question_construction", and the
        # choice "Two steps".
        self.assertEqual(catalog.QUESTION_INPUT_VARIABLES,
                         catalog.STRUCTURED_ROUTE_VARIABLES
                         | set(catalog.CATEGORY_VARIABLES)
                         | set(catalog.NUMBER_ROUTE_VARIABLES))
        for variable in policies:
            schema=json.loads((catalog.ROOT/'output schema'/('output_'+variable+'.json')).read_text())
            structured=variable in catalog.QUESTION_INPUT_VARIABLES
            with self.subTest(variable=variable):
                self.assertIn('questions',schema['properties'])
                self.assertIn('bindings',schema['properties'])
                self.assertIn('questions',schema['required'])
                self.assertIn('bindings',schema['required'])
                self.assertNotIn('label_review_requests',schema['properties'])
                self.assertNotIn('label_review_requests',schema['required'])
                self.assertIn('question',schema['$defs'])
                self.assertIn('binding',schema['$defs'])
                self.assertNotIn('label_review_request',schema['$defs'])
                input_kinds={next(iter(choice['properties'])) for choice in schema['$defs']['input']['oneOf']}
                self.assertEqual('question_id' in input_kinds,structured)
                evidence_kinds=schema['$defs']['evidence']['properties']['kind']['enum']
                self.assertIn('questionnaire',evidence_kinds)
        p=age_exact();p.pop('questions');self.reject(p)
        p=age_exact();p.pop('bindings');self.reject(p)
        p=age_exact();p['evidence'][0].update(kind='questionnaire',page=1,quote='How old are you?')
        p['questions']=[{
            'id':'Q1','document_id':'synthetic-form','printed_id':None,'page':1,
            'text_en':'How old are you?','wording':'original_english',
            'response_type':'numeric','options':[],
            'universe':'All household members','routing':None,
            'applies_if':{'always':True},'reference_period':None,
            'evidence_refs':['e1'],
        }]
        p['bindings']=[{
            'question_id':'Q1','status':'matched','source_ids':['raw_value'],
            'code_map':[],'explanation':'The raw column stores this answer.',
        }]
        catalog.validate_proposal(p)
        p=age_exact();p['scope']['applies_if']={
            'input':{'question_id':'Q1'},'operator':'eq','value':1};self.reject(p)
        p=lstatus_routing();p['evidence'][0].update(
            kind='questionnaire',reference='synthetic-form',page=1,
            quote='Did you work on your farm for at least one hour?')
        catalog.validate_proposal(p)

    def test_a_code_map_may_list_a_code_that_nobody_chose(self):
        # CHANGED (2026-09-29, check cleanup): the owner ruled, "if they are
        # not important or add little value, then lets just remove". F8: a
        # map row for a code that nobody chose changes no row.
        p=lstatus_routing()
        columns={source['id'] for source in p['sources']
                 if source['kind'] != 'derived_source'}
        catalog.validate_proposal(p, available_columns=columns)
        p['bindings'][0]['code_map'][0]['stored_codes']=[1, 999999]
        result=catalog.validate_proposal(p, available_columns=columns)
        self.assertTrue(result['schema_valid'])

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

    # CHANGED (2026-09-29, check cleanup): the owner ruled, "if they are not
    # important or add little value, then lets just remove". F9: no module
    # reads label review requests, so the test of the advisory request and
    # its references is removed.

    def test_no_output_schema_has_label_review_requests(self):
        # CHANGED (2026-09-29, check cleanup): the owner ruled, "if they are
        # not important or add little value, then lets just remove". F9: no
        # module reads label review requests.
        for path in (catalog.ROOT/'output schema').glob('output_*.json'):
            schema=json.loads(path.read_text())
            with self.subTest(file=path.name):
                self.assertNotIn('label_review_requests',schema['properties'])
                self.assertNotIn('label_review_request',schema['$defs'])
        p=age_exact();p['label_review_requests']=[];self.reject(p)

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

    def test_lstatus_direct_copy_admits_only_runtime_supported_conversions(self):
        for conversion in ('identity', 'lossless_numeric'):
            with self.subTest(conversion=conversion):
                p=lstatus_routing()
                p['status']='proposed';p['limitations']=[]
                p['sources']=[source('provided_status','provided_classification')]
                p['questions']=[];p['bindings']=[]
                p['construction']={
                    'strategy':'direct_copy','source_id':'provided_status',
                    'conversion':conversion,'evidence_refs':['e1'],
                    'explanation':'Use a compatible supplied lstatus variable.',
                }
                p['preserve_and_compare']={
                    'provided_source_ids':[],'preserved_names':[],
                    'comparison':'not_needed',
                    'reason':'The supplied status is the selected source.',
                }
                catalog.validate_proposal(p)

        p['construction']['conversion']='lossless_string'
        self.reject(p)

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
        p['domain']['source_selection']['candidates'][0]['transformation']='documented_crosswalk'
        catalog.validate_proposal(p)

    def test_classification_uses_the_most_detailed_supported_candidate(self):
        # CHANGED (2026-09-30, B1 run loop): the owner deferred every
        # second-job variable: "Lets not code secondary employment for now".
        # industrycat_isic_2 has no output schema now, so its subtest is removed.
        for variable in ('industrycat_isic',):
            with self.subTest(variable=variable):
                p=classification_fallback(variable,'section_letter')
                p['sources'].append(source('detailed_industry'))
                p['domain']['source_selection']['candidates'].insert(0,{
                    'id':'detailed-four','source_id':'detailed_industry','role':'coding_candidate',
                    'transformation':'as_documented','representation':'numeric',
                    'target_detail_digits':4,'assessment':'supported','evidence_refs':['e1'],
                    'explanation':'A supported detailed code is present.'})
                self.reject(p)
                p['domain']['source_selection']['candidates'][0]['assessment']='invalid_after_supported_formats'
                review=next(item for item in p['domain']['source_selection']['higher_detail_reviews']
                            if item['detail_digits']==4)
                review.update(status='invalid_after_supported_formats',candidate_ids=['detailed-four'],
                              explanation='The detailed candidate failed all supported formats.')
                catalog.validate_proposal(p)
        # CHANGED (2026-09-30, B1 run loop): the owner deferred every
        # second-job variable: "Lets not code secondary employment for now".
        # occup_isco_2 has no output schema now, so its subtest is removed.
        for variable in ('occup_isco',):
            with self.subTest(variable=variable):
                p=classification_fallback(variable,detail=2)
                p['sources'].append(source('detailed_occupation'))
                p['domain']['source_selection']['candidates'].insert(0,{
                    'id':'detailed-four','source_id':'detailed_occupation','role':'coding_candidate',
                    'transformation':'as_documented','representation':'numeric',
                    'target_detail_digits':4,'assessment':'supported','evidence_refs':['e1'],
                    'explanation':'A supported detailed code is present.'})
                self.reject(p)
                p['domain']['source_selection']['candidates'][0]['assessment']='contradicted_by_documentation'
                review=next(item for item in p['domain']['source_selection']['higher_detail_reviews']
                            if item['detail_digits']==4)
                review.update(status='contradicted_by_documentation',candidate_ids=['detailed-four'],
                              explanation='Documentation contradicts the detailed candidate.')
                catalog.validate_proposal(p)

    def test_classification_fallback_requires_each_higher_detail_review(self):
        # CHANGED (2026-09-30, B1 run loop): the owner deferred every
        # second-job variable: "Lets not code secondary employment for now".
        # industrycat_isic_2 and occup_isco_2 have no output schema now, so
        # their two cases are removed.
        for proposal in [classification_fallback('industrycat_isic','section_letter'),
                         classification_fallback('occup_isco',detail=2)]:
            with self.subTest(variable=proposal['variable']):
                catalog.validate_proposal(proposal)
                proposal['domain']['source_selection']['higher_detail_reviews'].pop()
                self.reject(proposal)

    # CHANGED (2026-10-27, check audit): the agreement refusals of the
    # selection are gone (PC-13). The test was
    # test_classification_source_selection_is_complete_and_consistent. Two
    # self.reject(p) became accepts: a declared source with no candidate,
    # and a declared detail of 3 digits that differs from the selected
    # candidate. The reference refusals stay: a candidate source outside
    # sources, a duplicate candidate id and an unknown selected candidate.
    # The selection of a triangulation candidate is still refused, now by the
    # rule of the most detailed supported candidate. Owner, 2026-10-26:
    # "Stop being so anal."
    def test_classification_source_selection_keeps_only_its_reference_rules(self):
        p=classification();p['sources'].append(source('broad_check'))
        catalog.validate_proposal(p)
        p['domain']['source_selection']['candidates'].append({
            'id':'broad-check','source_id':'broad_check','role':'triangulation_only',
            'transformation':'as_documented','representation':'broad_category',
            'target_detail_digits':None,'assessment':'supported','evidence_refs':['e1'],
            'explanation':'A broad check does not compete with detailed coding.'})
        catalog.validate_proposal(p)
        p['domain']['source_selection']['selected_candidate_id']='broad-check'
        with self.assertRaisesRegex(catalog.ProposalReferenceError,
                                    'more detailed supported classification candidate'):
            catalog.validate_proposal(p)
        p=classification();p['domain']['source_selection']['candidates'][0]['source_id']='other'
        with self.assertRaisesRegex(catalog.ProposalReferenceError,'Unknown source: other'):
            catalog.validate_proposal(p)
        p=classification();p['domain']['source_selection']['candidates'].append(
            copy.deepcopy(p['domain']['source_selection']['candidates'][0]))
        with self.assertRaisesRegex(catalog.ProposalReferenceError,'Duplicate id'):
            catalog.validate_proposal(p)
        p=classification();p['domain']['source_selection']['selected_candidate_id']='nothing'
        with self.assertRaisesRegex(catalog.ProposalReferenceError,
                                    'Unknown selected classification candidate'):
            catalog.validate_proposal(p)
        p=classification();p['domain']['accepted_detail_digits']=3
        catalog.validate_proposal(p)
        p=classification();p['domain']['inspection_request']['digit_levels']=[4]
        catalog.validate_proposal(p)

    def test_original_industry_zero_is_not_silently_lost(self):
        # CHANGED (2026-09-30, B1 run loop): the owner deferred every
        # second-job variable: "Lets not code secondary employment for now".
        # industry_orig_2 has no output schema now, so its subtest is removed.
        for variable in ('industry_orig',):
            with self.subTest(variable=variable):
                p=industry_original(variable)
                self.assertEqual([],catalog.validate_proposal(p)['flags'])
                # CHANGED (2026-10-27, check audit): the agreement refusals
                # of the zero treatment are gone (PC-13). Two
                # self.reject(p) of this test became accepts: a missing
                # zero with the treatment preserve_as_observed_code, and a
                # documented missing zero on a source with no missing zero.
                # The checker counts a lost zero (original_industry_zero).
                p['sources'][0]['missing_codes']=[0]
                self.assertEqual([],catalog.validate_proposal(p)['flags'])
                p['domain']['zero_handling']['treatment']='documented_missing_code'
                # CHANGED (2026-10-20, no quote rule): the next two cases
                # were self.reject(p). A documented missing zero with no
                # quoted document is accepted with one flag (owner decision
                # of 2026-10-20: "Yes, don't refuse").
                flag=[{'kind':'zero_not_quoted','column':'raw_value',
                       'locations':['/domain/zero_handling/evidence_refs'],
                       'text':'Code 0 of raw_value is a documented missing code, '
                              'but no cited document quotes it.'}]
                self.assertEqual(flag,catalog.validate_proposal(p)['flags'])
                p['evidence'][0].update(kind='codebook',quote='   ')
                self.assertEqual(flag,catalog.validate_proposal(p)['flags'])
                p['evidence'][0].update(kind='codebook',quote='Code 0 means not stated.')
                self.assertEqual([],catalog.validate_proposal(p)['flags'])
                p=industry_original(variable,'documented_missing_code')
                p['evidence'][0].update(kind='codebook',quote='Code 0 means not stated.')
                self.assertEqual([],catalog.validate_proposal(p)['flags'])
                p=industry_original(variable)
                p['construction']={'strategy':'recode_or_standardize','source_id':'raw_value',
                    'mapping':[{'source_codes':[1],'target':'1','evidence_refs':['e1']}],
                    'unmapped':'preserve_nonmissing_source','evidence_refs':['e1'],
                    'explanation':'Synthetic width repair.'}
                catalog.validate_proposal(p)
                p['construction']['mapping'].append(
                    {'source_codes':[0],'target':'0000','evidence_refs':['e1']})
                catalog.validate_proposal(p)
                # The schema still refuses a blank target.
                p['construction']['mapping'][-1]['target']='';self.reject(p)
                p=industry_original(variable)
                p['construction']={'strategy':'recode_or_standardize','source_id':'raw_value',
                    'mapping':[{'source_codes':[1],'target':'1','evidence_refs':['e1']}],
                    'unmapped':'missing_and_flag','evidence_refs':['e1'],
                    'explanation':'Unsafe synthetic fallback.'}
                self.reject(p)
                p=industry_original(variable);p['sources'][0]['missing_codes']=['0']
                p['domain']['zero_handling']['treatment']='documented_missing_code'
                p['evidence'][0].update(kind='codebook',quote='String code 0 is nonresponse.')
                catalog.validate_proposal(p)
                p=industry_original(variable);p['sources'][0]['missing_codes']=[False]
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
        p=base('male')
        p['sources']=[source('age','derived_source')]
        p['construction']['source_id']='age'
        p['dependencies']=['age']
        p['dependency_revisions']={'age':'c' * 64}
        catalog.validate_proposal(p, available_columns=set())
        catalog.validate_proposal(unresolved('age'), available_columns=set())
        q=copy.deepcopy(p);q['dependencies']=[];q['dependency_revisions']={}
        with self.assertRaisesRegex(ValueError,'exactly the referenced'):
            catalog.validate_proposal(q, available_columns=set())
        q=copy.deepcopy(p);q['sources'][0]['id']='unknown_output'
        q['construction']['source_id']='unknown_output'
        q['dependencies']=['unknown_output']
        q['dependency_revisions']={'unknown_output':'c' * 64}
        with self.assertRaisesRegex(ValueError,'Unknown GLD dependency'):
            catalog.validate_proposal(q, available_columns=set())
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

    def test_dependency_revisions_exactly_bind_referenced_gld_outputs(self):
        p=age_exact()
        p['scope']['applies_if']={
            'input':{'gld_variable':'lstatus'},'operator':'eq','value':1}
        p['dependencies']=['lstatus']
        p['dependency_revisions']={'lstatus':'c' * 64}
        catalog.validate_proposal(p)

        q=copy.deepcopy(p);q.pop('dependency_revisions');self.reject(q)
        q=copy.deepcopy(p);q['dependency_revisions']={}
        with self.assertRaisesRegex(ValueError,'missing revisions'):
            catalog.validate_proposal(q)
        q=age_exact();q['dependency_revisions']={'lstatus':'c' * 64}
        with self.assertRaisesRegex(ValueError,'extra revisions'):
            catalog.validate_proposal(q)
        q=copy.deepcopy(p);q['dependency_revisions']['lstatus']='C' * 64;self.reject(q)
        q=copy.deepcopy(p);q['dependency_revisions']['lstatus']={'sha256':'c' * 64};self.reject(q)
        q=age_exact();q['dependencies']=['lstatus'];q['dependency_revisions']={'lstatus':'c' * 64}
        with self.assertRaisesRegex(ValueError,'exactly the referenced'):
            catalog.validate_proposal(q)
        q=copy.deepcopy(p);q['dependencies']=[];q['dependency_revisions']={}
        with self.assertRaisesRegex(ValueError,'Undeclared GLD dependency'):
            catalog.validate_proposal(q)

    def test_contract_and_output_agree_on_literal_domains(self):
        for variable,bad in [('ed_mod_age',-3),('hsize',2.5),('harmonization','OTHER'),('countrycode','Unknown')]:
            schema=json.loads((catalog.ROOT/'contract schema'/('contract_'+variable+'.json')).read_text())
            with self.subTest(variable=variable),self.assertRaises(ValidationError):
                Draft7Validator(schema['$defs']['value']).validate(bad)
        schema=json.loads((catalog.ROOT/'contract schema'/'contract_age.json').read_text())
        with self.assertRaises(ValidationError):Draft7Validator(schema).validate({'variable':'age','status':'proposed','construction':None})


if __name__=='__main__':unittest.main()
