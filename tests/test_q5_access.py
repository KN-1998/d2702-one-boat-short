"""Verify targeted permissions, loading boundaries and physical S2 occupation."""
from collections import defaultdict
from dataclasses import replace
from unittest import TestCase

from model import AlternateBerth, Case, simulate
from q5_access import access_inputs, run_access
from q5_followup import key, physical_cases, reference_queue


class AccessTest(TestCase):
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
