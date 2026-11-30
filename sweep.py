"""Stepped paired stress design. No probability / reliability interpretation of coverage."""
import argparse,csv,itertools,math,time
from datetime import datetime,timezone
from pathlib import Path
from model import Case,simulate,R
FIELDS=('demand','repair_h','foot_ratio','turn','closed','early','tide','mobilize','slope','carcap','floor_gap','lend_ratio','transfer','aux','foot_ok')
LEVELS=((.70,.85,1.,1.15,1.30),(12,18,24,30,36),(.65,1.,1.35),(5,8,10),('S1','S3'),(15,30,45),(-2,0,2),(2,4,8),(.0,.22,.55),(124,144),(90,150,210),(1.15,1.5,2.),(5,10,15),(False,True),(False,True))
N=math.prod(map(len,LEVELS));STEP=104729;assert math.gcd(STEP,N)==1

def environment(i):
    assert 0<=i<N
    j=(i*STEP+29611)%N;v=[]
    for level in LEVELS:j,n=divmod(j,len(level));v.append(level[n]);
    return dict(zip(FIELDS,v))

POLICIES=(('fixed',0,0),('lendBI',0,0),('adaptive',0,0),('fixed',1,0),('fixed',0,1),('fixed',0,2),('fixed',1,1),('fixed',1,2))
METRICS=('complete','waiting','in_transit','exposure_min','BI_max_day_gap','BR_max_day_gap','BI_walk_complete','BR_walk_complete','BI_vehicles_complete','BR_vehicles_complete')

def trials(i):
    env=environment(i);rows=[];den=None
    for policy,v,p in POLICIES:
        o=simulate(Case(**env,policy=policy,standby=v,foot=p));key=(o['arrivals'],*[o[r+'_'+k+'_arrivals'] for r in ('BI','BR') for k in ('walk','vehicles')]);assert den is None or key==den;den=key
        assert o['complete']+o['in_transit']+o['waiting']==den[0]
        rows.append([i,policy,v,p,den[0],*(o[k] for k in METRICS)])
    return rows
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--cases',type=int,default=32);ap.add_argument('--start',type=int,default=0);ap.add_argument('--seconds',type=float,default=None);ap.add_argument('--output',type=Path,default=R/'results/stress.csv');args=ap.parse_args();start=time.monotonic();total=0
    if args.output.exists():raise SystemExit('Choose a new output file (no overwrite).')
    with args.output.open('x',encoding='utf8',newline='',buffering=1) as f:
        w=csv.writer(f);w.writerow(['case','policy','standby','foot','arrivals',*METRICS]);print('BEGIN',datetime.now(timezone.utc).isoformat(),flush=True)
        for i in range(args.start,min(N,args.start+args.cases)):
            w.writerows(trials(i));total+=1
            if total%500==0:print(total,round(time.monotonic()-start),flush=True)
            if args.seconds is not None and time.monotonic()-start>=args.seconds:break
        print('END',datetime.now(timezone.utc).isoformat(),total,round(time.monotonic()-start),flush=True)
