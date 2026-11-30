import unittest
from profiles import fit,groups
from model import Boat, Case,capacity,simulate

class EvidenceTests(unittest.TestCase):
    def row(self,w='2026-08-12',**kw):
        return dict(dict(week=w,route='BI',origin='SEA',planned_min='400',status='Sailed',match='Match found',vehicles='4',extra_persons='3',walk='2',total='9'),**kw)
    def test_no_holdout_leak(self):
        x=self.row();self.assertEqual(fit([x]),fit([x,self.row('2026-08-19',vehicles='999999')]))
    def test_bad_records_and_backoff(self):
        x=self.row();self.assertFalse(fit([x,x]));self.assertFalse(fit([self.row(status='Cancelled')]));self.assertFalse(fit([self.row(walk='')]))
        c=fit([x]);self.assertEqual(set(c),{('BI','SEA',False,400),('BI','SEA',False,2,'band'),('BI','SEA','any')})
    def test_party_conservation(self):
        for cars in range(1,12):
            for extra in range(19):
                g=groups(cars,extra);self.assertEqual(sum(g.values()),cars);self.assertEqual(sum(k*n for k,n in g.items()),cars+extra)
        with self.assertRaises(ValueError):groups(0,2)
    def test_borrowed_deck_stays_with_hull(self):
        c=Case(historical_decks=True);self.assertEqual(capacity(Boat('b','BI','BR',0),c)[1],202);self.assertEqual(capacity(Boat('r','BR','BI',0),c)[1],144);self.assertEqual(capacity(Boat('p','BI','BR',0,'foot'),c)[1],0)
    def test_passenger_relief_is_not_car_frequency(self):
        a,b=[simulate(Case(foot=n)) for n in (0,2)];self.assertEqual(a['BR_car_max_day_gap'],b['BR_car_max_day_gap']);self.assertLess(b['BR_max_day_gap'],b['BR_car_max_day_gap'])
    def test_once_rescue_respects_window_and_location(self):
        c=Case(policy='onceBR',loan_minute=2160);_,legs,_=simulate(c,True)
        rescues=[(t,h) for t,r,s,h,st,*_ in legs if st=='sailed' and s=='SEA' and r!=h[:2]]
        self.assertEqual(1,len(rescues));t,h=rescues[0];self.assertTrue(2160<=t<2340)
        later=[x for x in legs if x[0]>t and x[3]==h and x[4]=='sailed'];self.assertEqual('BR',later[0][2]);self.assertGreaterEqual(later[0][0],t+65)
