"""Selection closure stays separate from model execution and survey state."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run_selection as selection
import schema_catalog as catalog


class SelectionTests(unittest.TestCase):
    def test_full_run_keeps_regular_agents_and_all_requested_cards(self):
        result = selection.plan(approved=('age', 'lstatus'))
        self.assertEqual(tuple(group.section for group in result.groups),
                         catalog.AGENT_CODES)
        self.assertEqual(result.requested,
                         tuple(v for agent in catalog.AGENTS for v in agent.variables))
        self.assertEqual(result.variables, result.requested)
        self.assertTrue(all(not group.prerequisite for group in result.groups))

    def test_job_adds_only_required_demography_and_labor_variables(self):
        result = selection.plan(section='JOB')
        self.assertEqual(result.requested, catalog.agent_variables('JOB'))
        self.assertEqual(result.groups, (
            selection.Group('DEM', ('age',), True),
            selection.Group('LS', ('minlaborage', 'lstatus', 'icls_v'), True),
            selection.Group('JOB', catalog.agent_variables('JOB')),
        ))
        self.assertEqual(selection.prerequisite_names('JOB'),
                         ('age', 'minlaborage', 'lstatus', 'icls_v'))
        self.assertEqual(selection.prerequisite_codes('JOB'), ('DEM', 'LS'))

    def test_labor_status_closure_does_not_duplicate_selected_variables(self):
        self.assertEqual(selection.plan(section='LS').groups, (
            selection.Group('DEM', ('age',), True),
            selection.Group('LS', ('minlaborage', 'lstatus', 'icls_v')),
        ))

    def test_approved_inputs_are_reused_and_requested_cards_stay_complete(self):
        result = selection.plan(section='JOB',
                                approved=('age', 'minlaborage', 'lstatus', 'empstat'))
        self.assertEqual(result.groups,
                         (selection.Group('JOB', catalog.agent_variables('JOB')),))
        self.assertIn('empstat', result.requested)

    def test_approved_parent_ends_transitive_dependency_path(self):
        result = selection.plan(section='WAGE', approved=('lstatus',))
        self.assertEqual(result.groups,
                         (selection.Group('WAGE', ('wage_no_compen', 'unitwage')),))

    def test_already_approved_selected_section_needs_no_new_inputs(self):
        result = selection.plan(section='LS', approved=catalog.agent_variables('LS'))
        self.assertEqual(result.groups,
                         (selection.Group('LS', catalog.agent_variables('LS')),))

    def test_education_brings_soft_age_input_without_changing_needs(self):
        before = dict(catalog.NEEDS)
        result = selection.plan(section='EDU')
        self.assertEqual(result.groups, (
            selection.Group('DEM', ('age',), True),
            selection.Group('EDU', catalog.agent_variables('EDU')),
        ))
        self.assertEqual(catalog.NEEDS, before)
        self.assertEqual(selection.plan(section='EDU', approved=('age',)).groups,
                         (selection.Group('EDU', catalog.agent_variables('EDU')),))

    def test_demography_brings_keys_without_survey_constants(self):
        result = selection.plan(section='DEM')
        self.assertEqual(result.groups[0], selection.Group('SUR', ('hhid', 'pid'), True))
        self.assertNotIn('countrycode', result.variables)
        self.assertEqual(len(result.variables), len(set(result.variables)))

    def test_detailed_code_and_version_are_companions_of_broad_input(self):
        with patch.dict(catalog.NEEDS, {'wage_no_compen': ('industrycat10',)}):
            result = selection.plan(section='WAGE')
        industry = next(group for group in result.groups if group.section == 'IND')
        self.assertEqual(industry, selection.Group(
            'IND', ('industrycat_isic', 'isic_version', 'industrycat10'), True))

    def test_cycles_report_the_dependency_path(self):
        with patch.dict(catalog.NEEDS, {'age': ('lstatus',)}):
            with self.assertRaisesRegex(ValueError, 'lstatus -> age -> lstatus'):
                selection.plan(section='LS')

    def test_unknown_dependency_is_not_silently_discarded(self):
        with patch.dict(catalog.NEEDS, {'lstatus': ('missing_input',)}):
            with self.assertRaisesRegex(ValueError, 'Unknown prerequisite variable: missing_input'):
                selection.plan(section='LS')

    def test_invalid_selection_is_rejected(self):
        for kwargs in ({'section': 'JOB', 'tier': 1}, {'section': 'UNKNOWN'},
                       {'tier': 2}, {'tier': True}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                selection.plan(**kwargs)


class TierOneTests(unittest.TestCase):
    def test_virtual_agent_has_sixteen_priorities_and_seven_support_variables(self):
        # CHANGED (2026-10-21, tier 1 in one run): ocusec, whours and
        # wage_no_compen join the priorities, and unitwage joins the
        # supports. The test was named ..._thirteen_priorities_and_six_...,
        # and the counts were 13, 6 and 19. Owner, 2026-10-20: "for tier 1
        # can we add whours empstat ocusec and wage_no_compen?", then "Yes
        # also unit wage".
        self.assertEqual(len(catalog.TIER1_PRIORITY), 16)
        self.assertEqual(len(catalog.TIER1_SUPPORT), 7)
        self.assertEqual(len(catalog.TIER1_VARIABLES), 23)
        self.assertTrue({'ocusec', 'whours', 'wage_no_compen'}
                        <= set(catalog.TIER1_PRIORITY))
        self.assertIn('unitwage', catalog.TIER1_SUPPORT)
        self.assertEqual(set(catalog.TIER1_VARIABLES),
                         set(catalog.TIER1_PRIORITY) | set(catalog.TIER1_SUPPORT))
        self.assertFalse(set(catalog.TIER1_PRIORITY) & set(catalog.TIER1_SUPPORT))
        self.assertEqual(selection.agent_for('TIER1'), catalog.TIER1_AGENT)
        self.assertEqual(catalog.agent_variables('TIER1'), catalog.TIER1_VARIABLES)
        self.assertNotIn('TIER1', catalog.AGENT_CODES)
        self.assertNotIn(catalog.TIER1_AGENT, catalog.AGENTS)
        self.assertEqual(catalog.agent_of('age'), 'DEM')

    def test_tier_uses_one_group_with_fixed_card_order_and_keeps_approved_cards(self):
        result = selection.plan(tier=1, approved=('age', 'lstatus', 'weight'))
        # CHANGED (2026-10-21, tier 1 in one run): the four new variables
        # follow the order of the agents: ocusec and whours after empstat
        # (JOB), wage_no_compen and unitwage last (WAGE). The tuple had the
        # 19 names without them.
        expected = (
            'hhid', 'pid', 'weight', 'weight_q', 'age', 'ed_mod_age', 'educat7',
            'minlaborage', 'lstatus', 'icls_v', 'empstat', 'ocusec', 'whours',
            'industry_orig', 'industrycat_isic', 'isic_version', 'industrycat10',
            'occup_orig', 'occup_isco', 'isco_version', 'occup',
            'wage_no_compen', 'unitwage',
        )
        self.assertEqual(result.requested, expected)
        self.assertEqual(result.groups, (selection.Group('TIER1', expected),))
        self.assertEqual(result.variables, expected)
        self.assertEqual(selection.plan(tier='1'), result)
        self.assertEqual(selection.plan(section='TIER1'), result)

    def test_tier_contains_active_inputs_but_keeps_automatic_outputs_automatic(self):
        names = set(catalog.TIER1_VARIABLES)
        for variable in names:
            self.assertTrue(set(catalog.NEEDS.get(variable, ())).issubset(names))
        automatic = {name for children in catalog.AUTOMATIC_AFTER.values() for name in children}
        self.assertFalse(names & automatic)
        self.assertTrue({'educat7', 'industrycat10', 'occup'}.issubset(names))
        self.assertFalse(names & {'harmonization', 'countrycode', 'year',
                                 'survname', 'vermast', 'veralt'})


if __name__ == '__main__':
    unittest.main()
