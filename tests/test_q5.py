"""Freeze baseline compatibility and distinguish policy decisions from hindsight."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from ferry_policy import Dispatcher, Hull, Observation, DIRECTIONS, gaps, targets
from model import Case, CROSS, reference, simulate, timetable
from q5 import analyze_queue, outcome_rows, paired


class TestPolicy(TestCase):
    def test_schedule_derived_target_and_day_edges(self):
        self.assertEqual({'BI':105,'BR':90},targets(timetable(),False))
        self.assertEqual({'BI':165,'BR':165},targets(timetable()))
        self.assertEqual(960,gaps([360,1320]))

    def test_freeze_legacy_comparison(self):
        for p,w,gap in [('fixed',7220150,605),('adaptive',7816125,670)]:
            c=Case(policy=p)
            o=simulate(c);a={}
            self.assertEqual(o,simulate(c,policy_audit=a))
            self.assertEqual((o['arrivals'],o['complete'],o['exposure_min'],o['BR_car_max_day_gap']),
                             (95054,94897,w,gap))

    def test_no_future_repair_or_future_demand(self):
        # Same estimate even though actual releases differ; different day-three demand also hidden.
        cutoff=2160
        a,b={},{}
        c=Case(policy='guarded',repair_h=12)
        la=simulate(c,True,policy_audit=a,repair_eta_min=2880)[1]
        lb=simulate(replace(c,repair_h=36,tide=2),True,policy_audit=b,repair_eta_min=2880)[1]
        self.assertEqual([x for x in a['events'] if x['minute']<cutoff],
                         [x for x in b['events'] if x['minute']<cutoff])
        self.assertEqual([x for x in la if x[0]<cutoff],[x for x in lb if x[0]<cutoff])
        self.assertTrue(any(x['event']=='release_confirmed' and x['minute']==cutoff for x in a['events']))
        self.assertFalse(any(x['event']=='release_confirmed' and x['minute']==cutoff for x in b['events']))

    def test_wait_from_queue_area_closes_by_direction(self):
        trials=list(paired(Case()))
        rows,summary,_=outcome_rows('test',Case(),2880,trials)
        self.assertEqual(1,len({x['paired_input_sha256'] for x in rows}))
        for policy,out,a,_,_ in trials:
            self.assertEqual(set(a['direction']),set(DIRECTIONS))
            for d in a['direction'].values():
                self.assertEqual(d['arrivals'],d['completed']+d['in_transit']+d['waiting'])
        self.assertEqual([(1,0),(1,0),(1,0)],[(s['BI_car_target_met'],s['BR_car_target_met']) for s in summary])
        self.assertEqual(0,summary[2]['loan_departures'])

    def test_right_censor_and_recurring_excess(self):
        a=[(t,x,0,0,0) for t,x in [(0,2),(5,0),(10,1),(20,0),(30,0)]]
        b=[(0,0,0,0,0),(30,0,0,0,0)]
        # Include the 96h endpoint, with a second direction still positive there.
        a.append((5760,0,1,0,0));b.append((5760,0,0,0,0))
        area,res=analyze_queue(a,b,0)
        self.assertEqual(20,area[0]);self.assertEqual((20,'cleared'),res[0])
        self.assertEqual((None,'queue_above_reference_at_cutoff'),res[1])

    def test_foot_legs_are_not_car_departures(self):
        a={}; simulate(Case(foot=2),policy_audit=a)
        sea=a['direction']['BR','SEA']
        self.assertGreater(sea['car_max_gap_min'],sea['passenger_max_gap_min'])
        self.assertTrue(all(x['boarded_cars']==0 for x in a['legs'] if x['hull'].startswith('foot')))

    def test_positive_branch_and_counterexamples(self):
        # Constructed slack example, not a result on the public summer timetable.
        dep=480
        slots=tuple(sorted([(400,'BR','SEA','BR',''),(dep,'BR','SEA','BR',''),
              (545,'BR','BR','SEA',''),(530,'BI','SEA','BI',''),(575,'BI','BI','SEA',''),
              (610,'BI','SEA','BI',''),(655,'BI','BI','SEA',''),(785,'BI','SEA','BI',''),
              (830,'BI','BI','SEA','')]))
        dispatcher=Dispatcher(slots,CROSS,5,plan={})
        # Synthetic scenario uses the actual pilot targets, not targets re-estimated on fake data.
        dispatcher.target=targets(timetable())
        hulls=(Hull('BI1','BI','SEA',450,True),Hull('BI2','BI','SEA',450,True),
               Hull('BR1','BR','SEA',450,False))
        o=Observation(478,dep,'BR',10,hulls,(('BI','SEA',460),('BI','BI',450),('BR','SEA',400)),None,(),None,False)
        go=dispatcher.decide(o)
        self.assertEqual(('loan_planned','BI1',545),(go.reason,go.hull,go.back))
        self.assertEqual('no_vehicle_queue',dispatcher.decide(replace(o,cars=0)).reason)
        self.assertEqual('no_feasible_round_trip',dispatcher.decide(replace(o,closed_now='S1')).reason)
        self.assertEqual('no_feasible_round_trip',dispatcher.decide(replace(o,locks=(('S1',604,610),))).reason)
        self.assertEqual('donor_service_not_protected',dispatcher.decide(replace(o,hulls=(hulls[0],hulls[2]))).reason)
        caller=Dispatcher(tuple(sorted((*slots,(510,'BR','SEA','BR','')))),CROSS,5,plan={})
        caller.target=dispatcher.target
        self.assertEqual('wait_for_estimated_home_call',caller.decide(replace(o,eta=505)).reason)
        self.assertFalse(caller.decide(replace(o,eta=505)).hull)

    def test_public_sailing_integrity(self):
        a={};simulate(Case(),policy_audit=a)
        l=next(x for x in a['legs'] if x['minute']==4145 and x['hull']=='BR2')
        self.assertEqual((4138,4143,'S1','BR'),(l['previous_ready'],l['load_start'],l['origin_berth'],l['destination_berth']))
        self.assertEqual((1527,949,578),(l['before_people'],l['boarded_people'],l['after_people']))
        self.assertEqual((498,144,354),(l['before_cars'],l['boarded_cars'],l['after_cars']))

    def test_round_trip_execution_and_late_berth_failure(self):
        def fixture(shift):
            plan = [(1320,'BR','BR'),(1360,'BI','SEA'),(1362,'BI','SEA'),(1364,'BI','SEA'),
                    (1405,'BI','BI'),(1410,'BI','BI'),(1810,'BI','SEA'),(1850,'BI','BI'),
                    (1920,'BR','SEA'),(1985,'BR','BR'),(1955,'BI','SEA'),(1995,'BI','BI'),
                    (2050,'BI','SEA'),(2095,'BI','BI'),(2225,'BI','SEA'),(2270,'BI','BI')]
            return tuple(sorted((t+(shift if t>=1800 else 0),r,s,r if s=='SEA' else 'SEA','') for t,r,s in plan))
        for shift in (0,1440):
            slots=fixture(shift); call=1920+shift
            idx=slots.index((call,'BR','SEA','BR',''))
            with patch('model.timetable',return_value=slots), \
                 patch('model.arrivals',return_value={1910+shift:[('BR','SEA','one',10,call,idx)]}), \
                 patch('ferry_policy.targets',return_value={'BI':165,'BR':165}):
                reference.cache_clear()
                try:
                    c=Case(policy='guarded',shock='all',repair_h=40,close_at=9)
                    a={};out=simulate(c,policy_audit=a)
                finally:
                    reference.cache_clear()
            by_type={x['event']:x for x in a['events'] if x['event'].startswith(('loan_', 'return_'))}
            self.assertEqual(call,by_type['loan_departed']['minute'])
            self.assertEqual(10,out['complete'])
            if not shift:
                self.assertEqual(1985,by_type['loan_return_departed']['minute'])
                self.assertEqual(2048,by_type['loan_home_ready']['minute'])
                self.assertEqual(2048,a['loan_ready_min'])
            else:
                self.assertEqual(3425,by_type['return_blocked']['minute'])
                self.assertNotIn('loan_home_ready',by_type)
                self.assertIsNone(a['loan_ready_min'])
