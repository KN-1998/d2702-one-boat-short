import csv
import unittest
from dataclasses import replace

from charter_gate import Action, BUDGET, Quote, Screen, Snapshot, gate, recovery_action
from final_audit import build
from q5 import OUT


class PublicClosureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tables=build()

    def test_public_csvs_match_fresh_replay(self):
        for name, rows in self.tables.items():
            with (OUT/(name+'.csv')).open(encoding='utf8',newline='') as f:
                data=list(csv.DictReader(f))
            self.assertEqual(data,[{k:'' if v is None else str(v) for k,v in r.items()} for r in rows])

    def test_paired_disruptions(self):
        rows={r['case']:r for r in self.tables['final_disruption_summary']}
        self.assertEqual(len({r['demand_sha256'] for r in rows.values()}),1)
        self.assertEqual(rows['combined']['completed'],rows['surge_only']['completed'])
        self.assertGreater(rows['combined']['wait_person_min'],rows['surge_only']['wait_person_min'])
        self.assertLess(rows['combined_S3']['completed'],rows['combined']['completed'])

    def test_closure_channel_and_censoring(self):
        rows=self.tables['final_disruption_directions']
        self.assertTrue(all(r['first_excess_min'] is None for r in rows if r['case']=='surge_S1' and r['route']=='BI'))
        self.assertEqual(sum(r['queue_recovery_min'] is None for r in rows if r['case']=='combined_S3'),2)

    def test_walkers_are_not_vehicles(self):
        rows=self.tables['final_cohorts']
        self.assertTrue(all(r['arrived_vehicles']==0 for r in rows if r['mode']=='walk'))
        self.assertTrue(all(r['arrived_people']>=r['arrived_vehicles'] for r in rows))


class OperatorGateTest(unittest.TestCase):
    def setUp(self):
        self.o=Snapshot(50,'snapshot-50',True,True,False,False)
        self.q=Quote('reserve',80,40,60,9000)
        self.s=Screen(50,'snapshot-50','reserve',80,True,True,True,600,True)

    def test_no_quote_is_request_not_award(self):
        self.assertEqual(gate(self.o)[0],Action.REQUEST)

    def test_information_time_and_same_package(self):
        for q,s in ((replace(self.q,received=51),self.s),(replace(self.q,valid_until=49),self.s),
                    (self.q,replace(self.s,issued=49)),(self.q,replace(self.s,reference_id='old')),
                    (replace(self.q,ready=81),self.s),(self.q,replace(self.s,package='reserve_two_foot'))):
            self.assertEqual(gate(self.o,q,s,value_cents_per_hour=1000)[0],Action.BLOCK)

    def test_budget_and_incremental_cap(self):
        self.assertEqual(gate(self.o,self.q,self.s,value_cents_per_hour=1000),(Action.REFER,'within_cap_not_an_automatic_award',10000))
        self.assertEqual(gate(self.o,self.q,self.s,value_cents_per_hour=1000,already_committed_cents=BUDGET-8000)[0],Action.BLOCK)
        self.assertEqual(gate(self.o,self.q,self.s,value_cents_per_hour=800)[0],Action.BLOCK)
        self.assertEqual(gate(self.o,self.q,self.s)[0],Action.BLOCK)

    def test_operational_conditions(self):
        for kwargs in ({'signed_clearance':False},{'preserves_car_gaps':False},{'preserves_wait':False},
                       {'incremental_person_min':0}):
            self.assertEqual(gate(self.o,self.q,replace(self.s,**kwargs),value_cents_per_hour=1000)[0],Action.BLOCK)
        self.assertEqual(gate(self.o,replace(self.q,package='one_foot'),self.s)[1],
                         'walk_on_only_cannot_remedy_vehicle_trigger')

    def test_vehicle_trigger_must_improve_not_just_hold(self):
        result=gate(self.o,self.q,replace(self.s,addresses_vehicle_trigger=False),value_cents_per_hour=1000)
        self.assertEqual(result[1],'vehicle_trigger_not_improved')

    def test_do_not_stand_down_on_slip_opening_alone(self):
        self.assertEqual(recovery_action(replace(self.o,restrictions_cleared=True)), 'keep_incident_roster')
        self.assertEqual(recovery_action(replace(self.o,restrictions_cleared=True,hulls_home_ready=True)),
                         'resume_feasible_roster_keep_queue_monitoring')
        clear=replace(self.o,restrictions_cleared=True,hulls_home_ready=True,car_service_at_risk=False,foot_backlog=False)
        self.assertEqual(gate(clear)[0],Action.HOLD)
        self.assertEqual(recovery_action(clear),'normal_roster_keep_monitoring_for_recurrence')
