"""Checks for paired permission and repair-information experiments."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from model import Case, reference, simulate
from q5 import demand_hash
from q5_followup import is_alternate, key, miss_reasons, physical_cases, reference_queue, replay


class Q5FollowupTest(TestCase):
    def test_factorial_changes_no_demand(self):
        blocks = dict(physical_cases())
        self.assertEqual(8,len(blocks))
        c = blocks['center_S1_5m']
        self.assertEqual(Case(),c)
        self.assertEqual(demand_hash(c),demand_hash(replace(c,aux=True,policy='guarded')))

    def test_call_diagnostics_are_exhaustive_but_do_not_change_simulation(self):
        c = Case(policy='guarded')
        baseline, audits = {}, {}
        expected = simulate(c,True,policy_audit=baseline)
        out = simulate(c,True,policy_audit=audits,call_audit=True)
        self.assertEqual(expected,out)
        self.assertEqual(baseline,{k:v for k,v in audits.items() if k!='calls'})
        self.assertEqual(len(audits['calls']),len({key(x) for x in audits['calls']}))
        totals = miss_reasons(audits['calls'])
        self.assertEqual(out[0]['scheduled'],sum(totals[k] for k in ('sailed','berth_only','hull_only','hull_and_berth')))
        self.assertEqual(out[0]['sailed'],totals['sailed'])
        self.assertGreater(totals['hull_and_berth'],0)

    def test_center_permission_gain_not_policy_gain(self):
        c = Case()
        ref = reference_queue(c)
        out,_,_ = replay(c,ref)
        fixed,fx,_ = replay(replace(c,aux=True),ref)
        guarded,gx,_ = replay(replace(c,aux=True,policy='guarded'),ref)
        self.assertEqual(1030630,out['exposure_min']-fixed['exposure_min'])
        self.assertEqual(fixed,guarded)
        self.assertEqual(fx['legs'],gx['legs'])
        self.assertTrue(any(map(is_alternate,fx['calls'])))
        self.assertEqual(165,fx['direction']['BR','SEA']['car_max_gap_min'])

    def test_eta_revision_is_not_clearance(self):
        c = Case(policy='guarded',repair_h=36,close_at=4)
        a,b = {},{}
        minute = 2301  # not required to coincide with another event
        simulate(c,policy_audit=a)
        simulate(c,policy_audit=b,repair_updates=((minute,minute+1),))
        self.assertEqual([x for x in a['events'] if x['minute']<minute],
                         [x for x in b['events'] if x['minute']<minute])
        self.assertEqual([minute],[x['minute'] for x in b['events'] if x['event']=='repair_estimate_updated'])
        visible = [x for x in b['events'] if x['event']=='review' and minute<=x['minute']<3600]
        self.assertTrue(visible)
        self.assertTrue(all(x['estimate_release']==minute+1 for x in visible))
        released = [x for x in b['events'] if x['event']=='release_confirmed']
        self.assertEqual([3600,3600],[x['minute'] for x in released])
        self.assertFalse(any(x['hull'] in {r['hull'] for r in released} and 1440<=x['minute']<3600 for x in b['legs']))

    def test_future_clearance_not_visible_in_earlier_reviews(self):
        c = Case(policy='guarded',shock='all')
        a,b = {},{}
        simulate(c,policy_audit=a)
        simulate(replace(c,repair_h=36),policy_audit=b)
        for field in ('legs','events'):
            self.assertEqual([x for x in a[field] if x['minute']<2880],[x for x in b[field] if x['minute']<2880])

    def test_release_required_at_load_start_not_departure(self):
        c = Case(shock='outage')
        for depart in (2880,2882):
            with self.subTest(depart=depart), patch('model.timetable',return_value=(
                    (depart,'BI','SEA','BI',''),(depart,'BR','SEA','BR',''))), \
                    patch('model.arrivals',return_value={}):
                reference.cache_clear()
                try:
                    audit = {}
                    simulate(c,policy_audit=audit,call_audit=True)
                finally:
                    reference.cache_clear()
            self.assertEqual(0 if depart==2880 else 2,len(audit['legs']))

    def test_bad_revision_clock_rejected(self):
        for updates in (((1440,2600),),((2880,None),),((2300,2299),),((2300,None),(2300,2500))):
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                simulate(Case(),repair_updates=updates)
        with self.assertRaises(ValueError):
            simulate(Case(shock='closure'),repair_updates=((2300,None),))
        with self.assertRaises(ValueError):
            simulate(call_audit=True)
