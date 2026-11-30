import csv,itertools,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from model import *
from sweep import environment,trials
from audit import reconcile,shift

class Tests(unittest.TestCase):
    def test_grid(self):
        z=timetable();self.assertEqual(301,sum(t>=0 for t,*_ in z));self.assertEqual(4,len(reference(5)[0]));self.assertEqual(2,sum(k.startswith('BI') for k in reference(5)[0]));self.assertEqual(301,simulate(Case(shock='none'))['sailed'])
    def test_civil_boundary(self):self.assertIn((15,'BI','SEA','BI','UF'),timetable());self.assertEqual(-2,shift(1439,1));self.assertEqual(2,shift(1,1439))
    def test_no_vessel_teleport_or_berth_overlap(self):
        for c in (Case(),Case(policy='lendBR'),Case(policy='adaptive',standby=1,foot=2),Case(aux=True),Case(repair_h=36)):
            o,legs,_=simulate(c,True);pos={};slips=defaultdict(list);start=1440+c.mobilize*60
            for t,r,s,h,status,n,car,p,z in legs:
                if status!='sailed':self.assertEqual(0,n);continue
                isfoot=h.startswith('foot');arr=t+(30 if isfoot else CROSS[r]);endp='SEA' if s==r else r
                if h in pos:self.assertEqual(s,pos[h][0]);self.assertGreaterEqual(t-c.turn//2,pos[h][1]);
                pos[h]=(endp,arr+c.turn-c.turn//2);self.assertLessEqual(n,118 if isfoot else 1500);self.assertLessEqual(car,0 if isfoot else c.carcap)
                if h in o['broken'].split(','):self.assertFalse(1440<=t<1440+60*c.repair_h)
                if isfoot or h=='reserve':self.assertGreaterEqual(t-c.turn//2,start);self.assertLessEqual(pos[h][1],start+(36 if isfoot else 48)*60)
                slips[p].append((t-c.turn//2,t));slips[z].append((arr,pos[h][1]))
            for p,uses in slips.items():
                u=sorted(uses);self.assertTrue(all(a[1]<=b[0] for a,b in zip(u,u[1:])));self.assertFalse(p==c.closed and any(a<2880+c.close_at*60+480 and b>2880+c.close_at*60 for a,b in u))
    def test_cannot_buy_vehicle_deck_on_foot_boat(self):
        _,l,_=simulate(Case(foot=2),True);fs=[x for x in l if x[3].startswith('foot')];self.assertTrue(fs);self.assertTrue(all(x[6]==0 and x[5]<=118 for x in fs))
    def test_foot_permission(self): self.assertEqual(simulate(Case()),simulate(Case(foot=2,foot_ok=False)))
    def test_same_population(self):
        v=[simulate(Case(policy=p,standby=s,foot=f)) for p,s,f in [('fixed',0,0),('lendBR',0,0),('adaptive',1,2)]];self.assertEqual(1,len({x['arrivals'] for x in v}));self.assertTrue(all(x['arrivals']==x['complete']+x['waiting']+x['in_transit'] for x in v));self.assertTrue(all(x['exposure_min']>=x['person_wait_min'] for x in v))
    def test_surge_only_new_arrivals(self):
        a,b=arrivals(Case(shock='none')),arrivals(Case(shock='surge'));self.assertEqual(set(a),set(b));
        for t in a:
            if a[t]!=b[t]:self.assertEqual(2,t//1440);self.assertTrue(any(x[1] in ('BR','SEA') for x in a[t]));self.assertTrue(all(x[2] in ('one','two','walk') for x in a[t]))
    def test_shut_unused_aux(self):self.assertEqual(simulate(Case(shock='none')),simulate(Case(shock='closure',closed='S2')))
    def test_no_outage_spill_to_first_day(self):
        aa=simulate(Case(shock='none'),True)[1];bb=simulate(Case(),True)[1];self.assertEqual([x for x in aa if x[0]<1440],[x for x in bb if x[0]<1440])
    def test_transfer_separate_from_completed(self):
        base=simulate(Case(),True)[0];self.assertLessEqual(base['onward_missed'],base['onward_tested']);self.assertEqual(simulate(Case())['complete'],base['complete']);self.assertTrue(all(x<y for x,y in onward()))
    def test_model_no_peeking_repair(self):
        a=simulate(Case(policy='adaptive',repair_h=12),True)[1];b=simulate(Case(policy='adaptive',repair_h=36),True)[1];self.assertEqual([x for x in a if x[0]<2160],[x for x in b if x[0]<2160])
    def test_historical_reconciliation(self):
        for w,r,p,n,m,ok,l,e,med,e10,v in reconcile():self.assertEqual(p,m+l);self.assertEqual(n,m+e);self.assertLessEqual(e10,ok);self.assertGreater(ok,0)
    def test_sweep(self):self.assertNotEqual(environment(0),environment(1));self.assertEqual(1,len({x[4] for x in trials(0)}))
    def test_zero_demand(self):
        o=simulate(Case(demand=0));self.assertEqual((0,0,0),(o['arrivals'],o['complete'],o['exposure_min']))
if __name__=='__main__':unittest.main()
