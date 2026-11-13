"""Reproducibility and binding checks for the official GLD schema audit."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
import unittest

from jsonschema import Draft7Validator, ValidationError

TESTS = Path(__file__).resolve().parent
REPO = TESTS.parents[2]
sys.path.insert(0, str(TESTS.parent))
import schema_catalog as catalog

AUDIT_PATH = REPO / 'Environment Prepping' / 'GLD Schema' / 'build_contract_output_audit.py'
spec = importlib.util.spec_from_file_location('contract_output_audit', AUDIT_PATH)
audit = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(audit)


class ContractOutputAuditTests(unittest.TestCase):
    def value_validator(self, variable):
        contract = json.loads((catalog.ROOT / 'contract schema' / f'contract_{variable}.json').read_text())
        return Draft7Validator(contract['$defs']['value'])

    def assert_valid_values(self, variable, valid, invalid):
        validator = self.value_validator(variable)
        for value in valid:
            with self.subTest(variable=variable, valid=value):
                validator.validate(value)
        for value in invalid:
            with self.subTest(variable=variable, invalid=value), self.assertRaises(ValidationError):
                validator.validate(value)

    def reject(self, proposal):
        with self.assertRaises((ValidationError, ValueError)):
            catalog.validate_proposal(proposal, available_columns={'raw_value'})

    def test_generated_audit_is_current_and_complete(self):
        # CHANGED (2026-09-30, household fill): the owner deferred subnatidsurvey:
        # "I think we should leave subnatidsurvey missing for now because that
        # requires looking into the official report to determine how they
        # disaggregated the results." 64 active, 3 deferred.
        # CHANGED (2026-09-30, B1 run loop): the owner deferred 15 more
        # variables: "lets ignore panel for now", "Lets not code secondary employment for
        # now" and "can we remove t_hours_total and t_hours-others here and
        # njobs?" 51 active, 4 automatic,
        # 18 deferred. The post-audit label counts follow the active pairs:
        # 8 exact and 43 different.
        # CHANGED (2026-11-12, section 10): the owner restored the second
        # job. Of the 73 variables of the audit, 60 are active pairs, 6 are
        # automatic and 7 are deferred. They were 51, 4 and 18. Each of the
        # 60 active pairs passes each probe, as each of the 51 did. The
        # catalog has 62 active variables: wage_no_compen_2 and unitwage_2
        # are outside the 73-variable inventory, so the audit has no row for
        # them. The label mismatch count is 52. It was 43, and the 9 restored
        # variables add 9.
        document = audit.write_or_check(check=True)
        expected_core = {
            'initial_total': 73,
            'active_pairs': 60,
            'closed_automatic_derivatives': 6,
            'deferred_or_dependency_blank': 7,
            'active_constructive_pass': 60,
            'active_unsupported_strategy_rejected': 60,
            'active_unsupported_operation_rejected': 60,
            'active_missing_dependency_revisions_rejected': 60,
            'active_extra_dependency_revision_rejected': 60,
            'active_malformed_dependency_revision_rejected': 60,
        }
        self.assertEqual(
            {key: document['summary'][key] for key in expected_core}, expected_core)
        self.assertEqual(document['summary']['initial_guidance_template_label_exact'], 7)
        self.assertEqual(document['summary']['initial_guidance_template_label_mismatch'], 55)
        self.assertEqual(document['summary']['post_audit_active_template_label_exact'], 8)
        self.assertEqual(document['summary']['post_audit_active_template_label_mismatch'], 52)
        active = [row for row in document['rows']
                  if row['post_audit_status'] == 'active_contract_output_pair']
        self.assertEqual(len(active), 60)
        self.assertEqual(('unitwage_2', 'wage_no_compen_2'), audit.ADDED_AFTER_INVENTORY)
        self.assertEqual(set(catalog.catalog_scopes()['active'])
                         - {row['variable'] for row in active},
                         set(audit.ADDED_AFTER_INVENTORY))
        self.assertTrue(all(row['constructive_probe'] == 'PASS' for row in active))
        self.assertTrue(all(row['unsupported_strategy_probe'] == 'PASS_REJECTED' for row in active))
        self.assertTrue(all(row['unsupported_operation_probe'] == 'PASS_REJECTED' for row in active))
        self.assertTrue(all(row['missing_dependency_revisions_probe'] == 'PASS_REJECTED'
                            for row in active))
        self.assertTrue(all(row['extra_dependency_revision_probe'] == 'PASS_REJECTED'
                            for row in active))
        self.assertTrue(all(row['malformed_dependency_revision_probe'] == 'PASS_REJECTED'
                            for row in active))
        self.assertEqual(document['proposal_schema_version'], '3.4')
        self.assertEqual({name: len(values) for name, values in document['catalog_scopes'].items()},
                         {'active': 62, 'automatic': 6, 'deferred': 7})

    def test_official_and_runtime_sources_are_pinned(self):
        document = audit.build_document()
        self.assertEqual(document['audit_version'], '1.3')
        self.assertIn('not compared with the official manuals',
                      document['audit_scope']['not_checked'])
        official = document['official_baseline']
        self.assertEqual(official['commit'], '29cca2513c7e66f0fa5443aeb06c4e9efa71b0ca')
        self.assertEqual(len(official['files']), 8)
        self.assertTrue(all(len(item['sha256']) == 64 for item in official['files'].values()))
        adapter = document['runtime_adapter_baseline']
        self.assertEqual(adapter['commit'], '9211703240befdfa4da03b7566830b7c08a2f270')
        self.assertEqual(set(adapter['files']), {'implementation', 'documentation', 'tests'})

        sources = json.loads((catalog.ROOT / 'schema-sources.json').read_text())
        # CHANGED (2026-10-01, B4b landing step L2): the set holds ten names.
        # B4b pins six VAR pages to its landing commit, so that each page and
        # its contract say the same (the owner's VAR audit rule). The owner
        # approved the rules on 2026-10-01. Item 16: "an annual source weight
        # gives weight = source and no weight_q; a period weight gives
        # weight_q = source and weight = source / k". Item 17:
        # "wage_no_compen from earnings bands: the midpoint, and the lower
        # bound of the open top band; 0 for non-paid workers; unitwage takes
        # the period of the band question". Item 18: "The policy statement
        # and the VAR page change together." Item 25: "lets use ICLS-13 by
        # default". The wage_no_compen pin moves from 3e7c3da to the landing
        # commit. The loop below checks each pinned contract.
        # CHANGED (2026-10-02, landing of the follow-ups build): the set
        # holds eleven names. The age page changed with the age cap and is
        # pinned to its landing commit, so the page and the contract say the
        # same. Owner, 2026-10-02: "Dont restrict the age!! Use 200 as the
        # age cap".
        # CHANGED (2026-10-03, landing of the household head build): the set
        # holds twelve names. VAR-relationharm.md changed with the head rule
        # and the two mappings to 5, and it is pinned to its landing commit,
        # so the page and the contract say the same. Owner, 2026-10-02: "So
        # there should be one household head" and "Treat them as other
        # relatives".
        # CHANGED (2026-10-04, the contract text of build D2a): the set holds
        # fourteen names. VAR-underemployment.md and VAR-nlfreason.md now
        # state the owner's rules, and both are pinned to the commit of the
        # pages on the branch d2a-on-routes, so each page and its contract
        # say the same. Owner, 2026-10-04: "Underemployment should basically be a
        # question among the employed, who still want to work more work";
        # for nlfreason, 2026-09-30: "start with why not available to work,
        # if those people who are available to work are not looking for
        # work, then we go and see what their reason was". The stamp commit
        # at landing pins the two pages again after the rebase.
        # CHANGED (2026-10-05, the stamp of this push): comment only; the
        # set still holds fourteen names. The stamp pins the two pages to
        # 4344be4 and VAR-ed_mod_age.md to acc6d2e, on harmonization-2,
        # because the rebase gave the page commits new hashes.
        # CHANGED (2026-10-07, the later list, item a): the set holds fifteen
        # names. VAR-minlaborage.md now states the data-minimum rule and is
        # pinned with VAR-ed_mod_age.md to the commit of the two pages, so
        # each page and its contract say the same. Owner, 2026-10-05: "Use
        # the data minimum". The loop below checks the new pin too.
        # CHANGED (2026-10-08, the later list, group ocusec-international):
        # the set holds sixteen names. VAR-ocusec.md now maps an
        # international organization to code 2 and is pinned to the commit
        # of the page, so the page and its contract say the same. Owner,
        # 2026-10-08: "Also for ocusec, international organization should be
        # private". The loop below checks the new pin too.
        # CHANGED (2026-10-08, the own-use group): the set holds seventeen
        # names. VAR-lstatus.md now states the own-use rule and is pinned to
        # the commit of the page, so the page and its contract say the same.
        # Owner, 2026-10-08: "if farm production or subsistence farming or
        # whatever is mostly for own use but some for sale, that should not
        # be included in the employed". The loop below checks the new pin.
        # CHANGED (2026-10-09, kb-k0): the set holds every active variable
        # (each contract of the contract schema folder), plus subnatidsurvey
        # and empstat_2. Every active page now has a pin. The 36 pages with
        # no pin before are pinned to the source commit b01a198, so no
        # contract byte changed. A later change to the page of one variable
        # then changes only the pin line of that variable. Owner,
        # 2026-10-09, to "Pin every active page once": "Yes, as
        # recommended". The set stays exact: one extra or one missing
        # override fails. The loop below checks the commit of all 51
        # contracts.
        active = {path.name[len('contract_'):-len('.json')]
                  for path in (catalog.ROOT / 'contract schema').glob('contract_*.json')}
        # CHANGED (2026-11-12, section 10): 62 active pages. It was 51. Each
        # of the 11 second-job pages has a pin. empstat_2 is an active page
        # again, so the loop below checks its commit too.
        self.assertEqual(62, len(active))
        self.assertEqual(set(sources['files']), active)
        corrected = active | {'subnatidsurvey'}
        self.assertEqual(set(sources['source_overrides']), corrected)
        # CHANGED (2026-09-30, household fill): the owner deferred
        # subnatidsurvey. Its override stays, because the audit reads its
        # guidance for the deferred row, but it has no contract now.
        self.assertFalse((catalog.ROOT / 'contract schema' /
                          'contract_subnatidsurvey.json').exists())
        # CHANGED (2026-09-30, B1 run loop): the owner deferred every
        # second-job variable: "Lets not code secondary employment for now".
        # The empstat_2 override stays, as the subnatidsurvey one does, but
        # empstat_2 has no contract now.
        # CHANGED (2026-11-12, section 10): empstat_2 has its contract again.
        # The test said that it has none. Owner, 2026-11-12: "whatever I said
        # about second job variables, forget about that."
        self.assertTrue((catalog.ROOT / 'contract schema' /
                         'contract_empstat_2.json').exists())
        for variable in corrected - {'subnatidsurvey'}:
            contract = json.loads((catalog.ROOT / 'contract schema' /
                                   f'contract_{variable}.json').read_text())
            self.assertEqual(contract['x-gld']['source']['commit'],
                             sources['source_overrides'][variable]['commit'])
        # CHANGED (2026-10-02, landing of the follow-ups build): age is now
        # one of the pinned pages, so the loop above checks its commit.

    def test_corrected_literal_contracts(self):
        # CHANGED (2026-10-02, domain flag): the age cap is 200, so 200 is
        # valid and 201 is not. 120.1 stays invalid as a fraction from age
        # five. Owner, 2026-10-02: "Dont restrict the age!! Use 200 as the
        # age cap".
        self.assert_valid_values('age', [0, 4.5, 5, 120, 200], [-0.1, 5.5, 120.1, 201])
        self.assert_valid_values('countrycode', ['AFG', 'USA', 'XKX'], ['afg', 'AAA', 'KSV', ''])
        self.assert_valid_values('survey', ['LFS', 'LSMS'], ['', None])
        self.assert_valid_values('int_month', [1, 12], [0, 13, 2.5])
        self.assert_valid_values('minlaborage', [0, 15, 20], [-1, 20.5, 21])
        # CHANGED (2026-09-30, household fill): the subnatidsurvey line is
        # gone. The owner deferred it, so it has no contract.
        # CHANGED (2026-09-30, B1 run loop): the njobs line is gone. The
        # owner deferred njobs: "can we remove t_hours_total and
        # t_hours-others here and njobs?" It has no contract now. Its last
        # active policy is in git at 0950e05.

    def test_high_risk_semantic_rules_are_pinned(self):
        policies = json.loads((catalog.ROOT / 'schema-policies.json').read_text())
        requirements = {
            variable: {item['id']: item['statement'] for item in policy['requirements']}
            for variable, policy in policies.items()
        }

        education = requirements['educat7']['seven_distinctions']
        self.assertIn('educat5 and educat4 are automatic template derivatives', education)
        self.assertIn('remain unavailable', education)
        self.assertNotIn('attempt the broader', education)

        wage = requirements['wage_no_compen']
        self.assertIn('exclude tips, bonuses, in-kind compensation', wage['amount_definition'])
        self.assertIn('net revenue after operating costs but before tax payments',
                      wage['components_compatible'])
        self.assertIn('salary drawn from the business', wage['components_compatible'])
        self.assertIn('empstat = 2', wage['nonpaid_zero'])
        self.assertIn('period', wage['unit_link'])

        # CHANGED (2026-09-30, B1 run loop): the empstat_2 subtests are gone.
        # The owner deferred every second-job variable: "Lets not code
        # secondary employment for now". empstat_2 has no policy and no
        # contract now.
        # CHANGED (2026-10-08, the later list, apprentice rule): the id
        # apprentice_nonpaid is now apprentice_by_payment, and the checks
        # follow the new rule in place of "every apprentice to code 2".
        # Owner, 2026-10-08: "paid apprentices and trainees should be paid
        # employees" and "unpaid is code 2 obviously. If just saying
        # apprentice, then we should leave that missing". The checks still
        # pin one rule for each case: paid, unpaid, and no payment evidence.
        for variable in ('empstat',):
            self.assertNotIn('apprentice_nonpaid', requirements[variable])
            apprentice = requirements[variable]['apprentice_by_payment']
            self.assertIn('A paid apprentice, trainee or intern is code 1', apprentice)
            self.assertIn('An unpaid apprentice, trainee or intern is code 2', apprentice)
            self.assertIn('no payment evidence, empstat is missing', apprentice)
            self.assertIn('overrides the rule of the GLD Labor manual', apprentice)

        contracts = {
            variable: json.loads((catalog.ROOT / 'contract schema' /
                                  f'contract_{variable}.json').read_text())
            for variable in ('educat7', 'wage_no_compen', 'empstat')
        }
        self.assertIn('automatic `educat5` and `educat4` derivatives missing',
                      contracts['educat7']['x-gld']['guidance']['Construction notes'])
        self.assertIn('net revenue after operating costs but before tax payments',
                      contracts['wage_no_compen']['x-gld']['guidance']['Construction notes'])
        # CHANGED (2026-10-08, the later list, apprentice rule): the
        # construction notes no longer say "Map every apprentice to code 2".
        # They state the owner's payment rule of 2026-10-08.
        for variable in ('empstat',):
            notes = contracts[variable]['x-gld']['guidance']['Construction notes']
            self.assertNotIn('Map every apprentice to code 2', notes)
            self.assertIn('A paid apprentice, trainee, or intern is code 1', notes)
            self.assertIn('leave `empstat` missing', notes)

    def test_a_subnatidsurvey_proposal_is_refused_while_deferred(self):
        # CHANGED (2026-09-30, household fill): this test replaces
        # test_subnatidsurvey_supports_documented_province_urban_routes. The
        # owner deferred subnatidsurvey: "I think we should leave
        # subnatidsurvey missing for now because that requires looking into
        # the official report to determine how they disaggregated the
        # results." So no proposal of it validates.
        policies = json.loads((catalog.ROOT / 'schema-policies.json').read_text())
        self.assertNotIn('subnatidsurvey', policies)
        with self.assertRaisesRegex(ValueError, 'Unknown GLD variable'):
            catalog.validate_proposal(audit.constructive_proposal('subnatidsurvey'),
                                      available_columns={'raw_value'})
        # An active GEO variable still validates.
        catalog.validate_proposal(audit.constructive_proposal('subnatid1'),
                                  available_columns={'raw_value'})

    def test_the_deferred_subnatidsurvey_row_names_the_owner_decision(self):
        rows = {row['variable']: row for row in audit.build_document()['rows']}
        row = rows['subnatidsurvey']
        self.assertEqual('deferred_or_dependency_blank', row['post_audit_status'])
        self.assertEqual('approved_deferral', row['authority'])
        self.assertEqual('MOD-GEO', row['module'])
        self.assertEqual('no', row['pair_present'])
        self.assertIn('2026-09-30', row['issue'])
        self.assertEqual('active_contract_output_pair',
                         rows['subnatid1']['post_audit_status'])

    def test_deferred_dependency_and_false_automatic_exclusion_fix(self):
        # CHANGED (2026-09-30, household fill): the owner deferred subnatidsurvey:
        # "I think we should leave subnatidsurvey missing for now because that
        # requires looking into the official report to determine how they
        # disaggregated the results." 64 active, 3 deferred.
        # CHANGED (2026-09-30, B1 run loop): the owner deferred 15 more
        # variables: "lets ignore panel for now", "Lets not code secondary employment for
        # now" and "can we remove t_hours_total and t_hours-others here and
        # njobs?" 18 deferred, no
        # restoration stays active, and 4 automatic variables stay.
        sources = json.loads((catalog.ROOT / 'schema-sources.json').read_text())
        # CHANGED (2026-11-12, section 10): 7 deferred and 6 automatic. They
        # were 18 and 4. The owner restored the second job.
        self.assertEqual(set(sources['deferred_variables']), {
            'educat_isced', 'isced_version', 'subnatidsurvey', 'panel',
            't_hours_total', 't_hours_others', 'njobs'})
        for variable in sources['deferred_variables']:
            self.assertFalse((catalog.ROOT / 'contract schema' / f'contract_{variable}.json').exists())
            self.assertFalse((catalog.ROOT / 'output schema' / f'output_{variable}.json').exists())
        restored = set(sources['catalog_scope_restorations'])
        self.assertEqual(restored, set())
        self.assertEqual(set(sources['excluded_downstream_variables']['closed_automatic_derivatives']), {
            'educat4', 'educat5', 'industrycat4', 'occup_skill',
            'industrycat4_2', 'occup_skill_2'})

    def test_restored_domains_bind_review_decisions(self):
        # CHANGED (2026-09-30, household fill): the subnatidsurvey part is
        # gone. The owner deferred it, so no proposal of it validates
        # (test_a_subnatidsurvey_proposal_is_refused_while_deferred).
        # CHANGED (2026-09-30, B1 run loop): the owner deferred the three
        # restored variables: "can we remove t_hours_total and t_hours-others
        # here and njobs?" They have no output schema now, so a whole
        # proposal of each is refused. Their domain rules stay in
        # schema_catalog.domain_shape for the day the owner restores them,
        # so the test checks each domain directly against that shape. Every
        # case of the old test stays.
        def domain_ok(proposal):
            Draft7Validator(catalog.domain_shape(proposal['variable'], {})).validate(
                proposal['domain'])

        def domain_refused(proposal):
            with self.assertRaises(ValidationError):
                domain_ok(proposal)

        for variable in ('t_hours_others', 't_hours_total', 'njobs'):
            with self.assertRaisesRegex(ValueError, 'Unknown GLD variable'):
                catalog.validate_proposal(audit.constructive_proposal(variable),
                                          available_columns={'raw_value'})
        for variable in ('t_hours_others', 't_hours_total'):
            p = audit.constructive_proposal(variable)
            domain_ok(p)
            q = json.loads(json.dumps(p)); q['domain'].pop('annualization'); domain_refused(q)
            q = json.loads(json.dumps(p)); q['domain']['annualization']['factor'] = 0; domain_refused(q)
            q = json.loads(json.dumps(p)); q['domain']['double_count_treatment'] = 'ignore'; domain_refused(q)
        p = audit.constructive_proposal('t_hours_others')
        p['domain']['excluded_job_scopes'] = ['primary']
        domain_refused(p)
        p = audit.constructive_proposal('t_hours_total')
        p['domain']['excluded_job_scopes'] = ['secondary']
        domain_refused(p)

        p = audit.constructive_proposal('njobs')
        domain_ok(p)
        p['domain']['routing_exhaustive'] = False
        domain_refused(p)
        p = audit.constructive_proposal('njobs')
        p['domain'].update(documented_maximum=2, documented_maximum_evidence_refs=[])
        domain_refused(p)
        p['domain']['documented_maximum_evidence_refs'] = ['e1']
        domain_ok(p)

    def test_questionnaire_evidence_is_universal_but_routes_remain_scoped(self):
        # CHANGED (2026-11-12, section 10): the wage pair of the second job
        # joins, as its primary counterpart.
        self.assertEqual(catalog.STRUCTURED_ROUTE_VARIABLES, {
            'ed_mod_age', 'school', 'literacy', 'educat7', 'educat_orig',
            'lstatus', 'wage_no_compen', 'unitwage',
            'wage_no_compen_2', 'unitwage_2',
        })
        # CHANGED (2026-09-30, household fill): the three restored variables
        # that stay active. The owner deferred subnatidsurvey.
        # CHANGED (2026-09-30, B1 run loop): the owner deferred the three
        # restored variables: "can we remove t_hours_total and t_hours-others
        # here and njobs?" The test now reads every active variable outside
        # the route set, which holds more cases than the three of before.
        # CHANGED (2026-10-04, routes for every category variable): the test
        # read every active variable outside STRUCTURED_ROUTE_VARIABLES. A
        # category variable has the question input now, so the test reads
        # every active variable outside QUESTION_INPUT_VARIABLES (the
        # structured route variables and the category variables). Owner,
        # 2026-10-04: "ok so that should be possible with any GLD
        # variable.., to build with several questions", then "yes do that".
        for variable in sorted(set(catalog.catalog_scopes()['active'])
                               - catalog.QUESTION_INPUT_VARIABLES):
            schema = json.loads((catalog.ROOT / 'output schema' / f'output_{variable}.json').read_text())
            self.assertIn('questions', schema['properties'])
            self.assertIn('bindings', schema['properties'])
            input_kinds = {
                next(iter(choice['properties']))
                for choice in schema['$defs']['input']['oneOf']
            }
            self.assertNotIn('question_id', input_kinds)

    def test_contract_relations_are_documentary_not_executable_dependencies(self):
        policies = json.loads((catalog.ROOT / 'schema-policies.json').read_text())
        self.assertTrue(all('related_variables' in policy for policy in policies.values()))
        self.assertTrue(all('dependencies' not in policy for policy in policies.values()))
        for variable, policy in policies.items():
            contract = json.loads(
                (catalog.ROOT / 'contract schema' / f'contract_{variable}.json').read_text())
            metadata = contract['x-gld']
            self.assertNotIn('dependencies', metadata)
            self.assertEqual(metadata['related_variables'], policy['related_variables'])
            self.assertIn('not executable prerequisites',
                          metadata['related_variables_semantics'])

        self.assertIn('lstatus_year', policies['icls_v']['related_variables'])
        self.assertIn('lstatus', policies['icls_v']['related_variables'])
        self.assertIn('icls_v', policies['lstatus']['related_variables'])

    def test_runtime_gaps_are_explicit_review_cases(self):
        rows = {row['variable']: row for row in audit.build_document()['rows']}
        for variable, row in rows.items():
            if row['post_audit_status'] != 'active_contract_output_pair':
                continue
            self.assertEqual(row['runtime_constructive_case'], 'SUPPORTED_SUBSET')
            self.assertEqual(row['runtime_verdict'], 'REVIEW_REQUIRED_FOR_LISTED_SCHEMA_ALLOWED_CASES')
            self.assertIn('condition:contains_any', row['runtime_review_required_operation_cases'])
            self.assertEqual('current_compiled_contract_and_output_schema',
                             row['runtime_capability_source'])
        self.assertIn('expression:age_at_interview', rows['age']['runtime_review_required_operation_cases'])
        for variable in ('weight', 'weight_q'):
            row = rows[variable]
            self.assertIn('arithmetic', row['runtime_closed_operations'].split('|'))
            self.assertIn('calculation_or_derivation[closed_operations]',
                          row['runtime_conditionally_supported_strategies'])
            gaps = row['runtime_review_required_operation_cases']
            self.assertNotIn('expression:', gaps)
            self.assertNotIn('arithmetic', gaps)
            self.assertIn('condition:contains_any', gaps)
            self.assertIn('condition:contains_all', gaps)
        # Deferred outputs have no runtime capabilities. Active numeric
        # outputs use closed operations and no longer expose legacy group
        # expressions, while age retains its date-expression review case.
        self.assertEqual('', rows['njobs']['runtime_review_required_operation_cases'])
        self.assertNotIn('expression:', rows['hsize']['runtime_review_required_operation_cases'])
        self.assertIn('imputation:donor_mean', rows['wage_no_compen']['runtime_review_required_strategy_cases'])
        self.assertIn('multi_response_storage', rows['lstatus']['runtime_review_required_strategy_cases'])

    def test_audit_reports_compiled_shared_capabilities(self):
        document = audit.build_document()
        rows = {row['variable']: row for row in document['rows']}
        policies = json.loads((catalog.ROOT / 'schema-policies.json').read_text())
        # This raw policy has neither arithmetic nor a calculation strategy;
        # the audit must nevertheless report both compiled capabilities.
        self.assertNotIn('arithmetic', policies['male'].get('operations', []))
        self.assertNotIn('calculation_or_derivation', policies['male']['allowed_strategies'])
        # CHANGED (2026-11-12, section 10): the loop leaves out the two
        # variables that the owner added after the 73-variable inventory.
        # The audit has no row for them (audit.ADDED_AFTER_INVENTORY).
        for variable in catalog.catalog_scopes()['active']:
            if variable in audit.ADDED_AFTER_INVENTORY:
                continue
            row = rows[variable]
            numeric = catalog.operation_supports('arithmetic', variable)
            self.assertEqual(numeric, 'arithmetic' in row['runtime_closed_operations'].split('|'))
            if numeric:
                self.assertIn('calculation_or_derivation', row['allowed_strategies'].split('|'))
                self.assertNotEqual('calculation_or_derivation', row['unsupported_strategy_case'])
        self.assertEqual('', rows['njobs']['runtime_closed_operations'])
        self.assertIn('historical', document['runtime_capability_basis'])

    def test_audit_refuses_disagreeing_compiled_capabilities(self):
        contract = json.loads((catalog.ROOT / 'contract schema' / 'contract_male.json').read_text())
        output = json.loads((catalog.ROOT / 'output schema' / 'output_male.json').read_text())
        contract['x-gld']['operations'] = []
        with self.assertRaisesRegex(ValueError, 'operations differ'):
            audit._compiled_capabilities('male', contract, output)

    def test_metadata_override_annotations_are_sparse(self):
        annotated = set()
        for path in (catalog.ROOT / 'contract schema').glob('contract_*.json'):
            contract = json.loads(path.read_text())
            if 'guidance_metadata_overrides' in contract['x-gld']:
                annotated.add(contract['properties']['variable']['const'])
        # CHANGED (2026-09-30, B1 run loop): njobs has no contract now. The
        # owner deferred it: "can we remove t_hours_total and t_hours-others
        # here and njobs?"
        self.assertEqual(annotated, {'age', 'survey'})

    def test_manual_template_slots_and_labels_are_extracted(self):
        document = audit.build_document()
        rows = {row['variable']: row for row in document['rows']}
        self.assertEqual(len(rows), 73)
        self.assertTrue(all(row['manual_heading_status'] == 'exact_unique'
                            for row in rows.values()))
        self.assertTrue(all(row['template_tag_status'] == 'exact_unique'
                            for row in rows.values()))

        for variable in ('educat4', 'educat5', 'industrycat4',
                         'industrycat4_2', 'occup_skill', 'occup_skill_2'):
            self.assertEqual(rows[variable]['official_template_evidence'],
                             'formula_with_catalog_parents')
        for variable in ('subnatidsurvey', 't_hours_others',
                         't_hours_total', 'njobs'):
            self.assertEqual(rows[variable]['official_template_evidence'],
                             'blank_placeholder')

        self.assertEqual(rows['survey']['canonical_label'], 'Survey type')
        self.assertEqual(rows['survey']['template_label'], 'Survey type')
        self.assertEqual(rows['survey']['template_label_status'], 'exact_match')
        self.assertEqual(rows['unitwage']['value_label_status'],
                         'display_text_difference')
        self.assertEqual(rows['urban']['value_label_status'],
                         'display_order_difference')
        self.assertEqual(rows['int_month']['value_label_status'],
                         'template_display_labels_without_contract_code_list')
        self.assertNotIn(
            'semantic_code_domain_conflict',
            {row['value_label_status'] for row in rows.values()},
        )


if __name__ == '__main__':
    unittest.main()
