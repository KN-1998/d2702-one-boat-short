"""Verify targeted permissions, loading boundaries and physical S2 occupation."""
from collections import defaultdict
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from model import AlternateBerth, Case, simulate
from q5_access import access_inputs, run_access
from q5_followup import key, physical_cases, reference_queue
from tools import verify_q5_access


class AccessTest(TestCase):
    def test_independent_verifier_rejects_empty_call_change_ledger(self):
        read_rows = verify_q5_access.rows

        def truncated_rows(suffix):
            return [] if suffix == 'call_changes' else read_rows(suffix)

        with patch.object(verify_q5_access, 'rows', side_effect=truncated_rows):
            with self.assertRaisesRegex(AssertionError, 'missing sailed changes'):
                verify_q5_access.verify()

    def test_independent_verifier_rejects_missing_timing_only_change(self):
        read_rows = verify_q5_access.rows

        def truncated_rows(suffix):
            records = read_rows(suffix)
            if suffix == 'call_changes':
                timing_only = next(row for row in records if (
                    row['scenario'], row['trial'], row['minute'], row['route'], row['origin']
                ) == ('center_S1_5m', 'all_advance_5m', '3550', 'BR', 'BR'))
                for field in ('hull', 'origin_berth', 'destination_berth', 'load_start'):
                    self.assertEqual(timing_only[f'ideal_{field}'], timing_only[f'trial_{field}'])
                self.assertNotEqual(timing_only['ideal_ready_after'], timing_only['trial_ready_after'])
                records.remove(timing_only)
            return records

        with patch.object(verify_q5_access, 'rows', side_effect=truncated_rows):
            with self.assertRaisesRegex(AssertionError, 'call-change row count'):
                verify_q5_access.verify()

    def test_independent_verifier_rejects_censored_direction_with_recovery_time(self):
        read_rows = verify_q5_access.rows

        def mislabeled_rows(suffix):
            records = read_rows(suffix)
            if suffix == 'directions':
                cleared = next(row for row in records if row['queue_recovery_status'] == 'cleared')
                cleared['queue_recovery_status'] = 'queue_above_reference_at_cutoff'
            return records

        with patch.object(verify_q5_access, 'rows', side_effect=mislabeled_rows):
            with self.assertRaisesRegex(AssertionError, 'invalid censored recovery'):
                verify_q5_access.verify()

    def test_independent_verifier_rejects_unmatched_authorization_timing_policy(self):
        read_rows = verify_q5_access.rows

        def mismatched_rows(suffix):
            records = read_rows(suffix)
            if suffix == 'inputs':
                trial = next(row for row in records if verify_q5_access.key(row) == (
                    'center_S1_5m', 'all_at_closure_5m'
                ))
                trial['policy'] = 'adaptive'
            return records

        with patch.object(verify_q5_access, 'rows', side_effect=mismatched_rows):
            with self.assertRaisesRegex(AssertionError, 'unmatched authorization timing inputs'):
                verify_q5_access.verify()

    def calls(self, allowed, confirmed_at, extra):
        audit = {}
        simulate(Case(), policy_audit=audit, call_audit=True,
                 alternate=AlternateBerth(frozenset(allowed), confirmed_at, extra))
        return {key(c):c for c in audit['calls']}

    def test_compatibility_is_by_selected_hull(self):
        a = self.calls(('BR2',), 0, 0)
        b = self.calls(('BR1',), 0, 0)
        k = (3550,'BR','BR')
        self.assertEqual('',a[k]['selected_hull'])
        self.assertEqual('BR1',b[k]['selected_hull'])
        self.assertEqual('S2',b[k]['destination_berth'])
        self.assertEqual('S1',b[3550,'BR','SEA']['origin_berth'])  # primary remains preferred

    def test_confirmation_at_loading_start_counts_not_later(self):
        for issue, expected in ((3548,'BR1'), (3549,'')):
            with self.subTest(issue=issue):
                self.assertEqual(expected,self.calls(('BR1',),issue,0)[3550,'BR','BR']['selected_hull'])

    def test_extra_minutes_break_center_return_chain(self):
        earlier, later = (3550,'BR','BR'), (3620,'BR','SEA')
        ideal = self.calls(('BR1','BR2'), 0, 0)
        longer = self.calls(('BR1','BR2'), 0, 5)
        self.assertEqual(3613,ideal[earlier]['ready_after'])
        self.assertEqual(3618,ideal[later]['load_start'])
        self.assertEqual(3618,longer[earlier]['ready_after'])
        self.assertEqual('',longer[later]['selected_hull'])

    def test_s2_interval_and_continuity_at_both_ends(self):
        for name,c in physical_cases():
            with self.subTest(name=name):
                access = dict(access_inputs(c))['all_advance_5m']
                _, audit, _ = run_access(c,reference_queue(c),access)
                windows = []
                last_by_hull = {}
                ends = defaultdict(int)
                for x in audit['legs']:
                    name = x['hull']
                    if name in last_by_hull:
                        p,t = last_by_hull[name]
                        self.assertEqual(p,x['origin'])
                        self.assertLessEqual(t,x['load_start'])
                    last_by_hull[name] = x['destination'],x['ready_after']
                    load, unload = c.turn//2, c.turn-c.turn//2
                    if x['origin_berth']=='S2':
                        load += 5
                        ends['load'] += 1
                        windows.append((x['load_start'],x['minute']))
                    if x['destination_berth']=='S2':
                        unload += 5
                        ends['unload'] += 1
                        windows.append((x['unload_start'],x['ready_after']))
                    self.assertEqual(load,x['minute']-x['load_start'])
                    self.assertEqual(unload,x['ready_after']-x['unload_start'])
                self.assertTrue(ends['load'] and ends['unload'])
                windows.sort()
                self.assertTrue(all(b>=e for (_,e),(b,_) in zip(windows,windows[1:])))

    def test_unsupported_modes_and_parameters_fail_explicitly(self):
        access = AlternateBerth(frozenset({'BR1'}),0,5)
        for change in ({'policy':'guarded'},{'aux':True},{'foot':1},{'standby':1}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                simulate(replace(Case(),**change),alternate=access)
        with self.assertRaises(ValueError):
            simulate(Case(),alternate=replace(access,hulls=frozenset({'BR99'})))
        with self.assertRaises(ValueError):
            replace(access,extra_minutes=-1)
