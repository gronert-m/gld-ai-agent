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
        document = audit.write_or_check(check=True)
        expected_core = {
            'initial_total': 73,
            'active_pairs': 65,
            'closed_automatic_derivatives': 6,
            'deferred_or_dependency_blank': 2,
            'active_constructive_pass': 65,
            'active_unsupported_strategy_rejected': 65,
            'active_unsupported_operation_rejected': 65,
            'active_missing_dependency_revisions_rejected': 65,
            'active_extra_dependency_revision_rejected': 65,
            'active_malformed_dependency_revision_rejected': 65,
        }
        self.assertEqual(
            {key: document['summary'][key] for key in expected_core}, expected_core)
        self.assertEqual(document['summary']['initial_guidance_template_label_exact'], 7)
        self.assertEqual(document['summary']['initial_guidance_template_label_mismatch'], 55)
        self.assertEqual(document['summary']['post_audit_active_template_label_exact'], 9)
        self.assertEqual(document['summary']['post_audit_active_template_label_mismatch'], 56)
        active = [row for row in document['rows']
                  if row['post_audit_status'] == 'active_contract_output_pair']
        self.assertEqual(len(active), 65)
        self.assertTrue(all(row['constructive_probe'] == 'PASS' for row in active))
        self.assertTrue(all(row['unsupported_strategy_probe'] == 'PASS_REJECTED' for row in active))
        self.assertTrue(all(row['unsupported_operation_probe'] == 'PASS_REJECTED' for row in active))
        self.assertTrue(all(row['missing_dependency_revisions_probe'] == 'PASS_REJECTED'
                            for row in active))
        self.assertTrue(all(row['extra_dependency_revision_probe'] == 'PASS_REJECTED'
                            for row in active))
        self.assertTrue(all(row['malformed_dependency_revision_probe'] == 'PASS_REJECTED'
                            for row in active))
        self.assertEqual(document['proposal_schema_version'], '3.0')
        self.assertEqual({name: len(values) for name, values in document['catalog_scopes'].items()},
                         {'active': 65, 'automatic': 6, 'deferred': 2})

    def test_official_and_runtime_sources_are_pinned(self):
        document = audit.build_document()
        official = document['official_baseline']
        self.assertEqual(official['commit'], '29cca2513c7e66f0fa5443aeb06c4e9efa71b0ca')
        self.assertEqual(len(official['files']), 8)
        self.assertTrue(all(len(item['sha256']) == 64 for item in official['files'].values()))
        adapter = document['runtime_adapter_baseline']
        self.assertEqual(adapter['commit'], '9211703240befdfa4da03b7566830b7c08a2f270')
        self.assertEqual(set(adapter['files']), {'implementation', 'documentation', 'tests'})

    def test_corrected_literal_contracts(self):
        self.assert_valid_values('age', [0, 4.5, 5, 120], [-0.1, 5.5, 120.1])
        self.assert_valid_values('countrycode', ['AFG', 'USA', 'XKX'], ['afg', 'AAA', 'KSV', ''])
        self.assert_valid_values('survey', ['LFS', 'LSMS'], ['', None])
        self.assert_valid_values('int_month', [1, 12], [0, 13, 2.5])
        self.assert_valid_values('minlaborage', [0, 15, 20], [-1, 20.5, 21])
        self.assert_valid_values('subnatidsurvey', ['Province A', '1 - North urban'], ['', 1])
        self.assert_valid_values('njobs', [0, 1, 7], [-1, 1.5])

    def test_deferred_dependency_and_false_automatic_exclusion_fix(self):
        sources = json.loads((catalog.ROOT / 'schema-sources.json').read_text())
        self.assertEqual(set(sources['deferred_variables']), {'educat_isced', 'isced_version'})
        for variable in sources['deferred_variables']:
            self.assertFalse((catalog.ROOT / 'contract schema' / f'contract_{variable}.json').exists())
            self.assertFalse((catalog.ROOT / 'output schema' / f'output_{variable}.json').exists())
        restored = set(sources['catalog_scope_restorations'])
        self.assertEqual(restored, {'subnatidsurvey', 't_hours_others', 't_hours_total', 'njobs'})
        for variable in restored:
            self.assertTrue((catalog.ROOT / 'contract schema' / f'contract_{variable}.json').exists())
            self.assertTrue((catalog.ROOT / 'output schema' / f'output_{variable}.json').exists())
        self.assertEqual(set(sources['excluded_downstream_variables']['closed_automatic_derivatives']), {
            'educat4', 'educat5', 'industrycat4', 'industrycat4_2', 'occup_skill', 'occup_skill_2'})

    def test_restored_domains_bind_review_decisions(self):
        p = audit.constructive_proposal('subnatidsurvey')
        catalog.validate_proposal(p, available_columns={'raw_value'})
        p['domain']['intersection'].update(used=True, supported_by_design=False,
                                           dimensions=['province', 'urban'], evidence_refs=['e1'])
        self.reject(p)
        p = audit.constructive_proposal('subnatidsurvey')
        p['construction'] = {
            'strategy': 'fixed_value_or_metadata', 'value': '',
            'context_basis': 'Synthetic design.', 'evidence_refs': ['e1'],
            'explanation': 'Deliberately empty.',
        }
        self.reject(p)

        for variable in ('t_hours_others', 't_hours_total'):
            p = audit.constructive_proposal(variable)
            catalog.validate_proposal(p, available_columns={'raw_value'})
            q = json.loads(json.dumps(p)); q['domain'].pop('annualization'); self.reject(q)
            q = json.loads(json.dumps(p)); q['domain']['annualization']['factor'] = 0; self.reject(q)
            q = json.loads(json.dumps(p)); q['domain']['double_count_treatment'] = 'ignore'; self.reject(q)
        p = audit.constructive_proposal('t_hours_others')
        p['domain']['excluded_job_scopes'] = ['primary']
        self.reject(p)
        p = audit.constructive_proposal('t_hours_total')
        p['domain']['excluded_job_scopes'] = ['secondary']
        self.reject(p)

        p = audit.constructive_proposal('njobs')
        catalog.validate_proposal(p, available_columns={'raw_value'})
        p['domain']['routing_exhaustive'] = False
        self.reject(p)
        p = audit.constructive_proposal('njobs')
        p['domain'].update(documented_maximum=2, documented_maximum_evidence_refs=[])
        self.reject(p)
        p['domain']['documented_maximum_evidence_refs'] = ['e1']
        catalog.validate_proposal(p, available_columns={'raw_value'})

    def test_questionnaire_payload_scope_remains_eight_variables(self):
        self.assertEqual(catalog.QUESTIONNAIRE_VARIABLES, {
            'ed_mod_age', 'school', 'literacy', 'educat7', 'educat_orig',
            'lstatus', 'wage_no_compen', 'unitwage',
        })
        for variable in ('subnatidsurvey', 't_hours_others', 't_hours_total', 'njobs'):
            schema = json.loads((catalog.ROOT / 'output schema' / f'output_{variable}.json').read_text())
            self.assertNotIn('questions', schema['properties'])
            self.assertNotIn('bindings', schema['properties'])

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
        self.assertIn('expression:age_at_interview', rows['age']['runtime_review_required_operation_cases'])
        self.assertIn('expression:normalize_weights', rows['weight']['runtime_review_required_operation_cases'])
        self.assertIn('expression:count_by_group', rows['njobs']['runtime_review_required_operation_cases'])
        self.assertIn('imputation:donor_mean', rows['wage_no_compen']['runtime_review_required_strategy_cases'])
        self.assertIn('multi_response_storage', rows['lstatus']['runtime_review_required_strategy_cases'])

    def test_metadata_override_annotations_are_sparse(self):
        annotated = set()
        for path in (catalog.ROOT / 'contract schema').glob('contract_*.json'):
            contract = json.loads(path.read_text())
            if 'guidance_metadata_overrides' in contract['x-gld']:
                annotated.add(contract['properties']['variable']['const'])
        self.assertEqual(annotated, {'age', 'njobs', 'survey'})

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
