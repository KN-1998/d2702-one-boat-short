"""Blind second-week validation of transported load profiles, NOT queue-arrival forecasts."""
from model import Case,R,timetable,arrivals,simulate
from profiles import profile,COLS
from audit import write
from collections import defaultdict,Counter
from statistics import mean,median
from dataclasses import replace
import csv

def run_evidence():
    raw=list(csv.DictReader((R/'data/observed_loads.csv').read_text().splitlines()));keys=defaultdict(list);obs=defaultdict(list)
    for x in raw:keys[x['week'],int(x['planned_min']),x['route'],x['origin']].append(x)
    for x in csv.DictReader((R/'data/departures.csv').read_text().splitlines()):obs[x['week'],int(x['planned_min']),x['origin'],x['destination']].append(x)
    audit=[];pairs=[];base=Case(shock='none');_,legs,_=simulate(replace(base,profile='opening',historical_decks=True),True);replayed={(t,r,s):(persons,cars) for t,r,s,h,st,persons,cars,*_ in legs if st=='sailed'}
    quarter=defaultdict(Counter)
    for a,batch in arrivals(base).items():
        for r,s,k,n,t,_ in batch:
            if a>=0:quarter[t,r,s][k]+=n
    for w in ('2026-08-12','2026-08-19'):
        for t,r,s,z,g in timetable():
            if t<0:continue
            xs=keys.get((w,t,r,s),[]);ds=obs.get((w,t,s,z),[]);x=xs[0] if len(xs)==1 else {};ok=x.get('match')=='Match found' and x.get('status','').startswith('Sailed') and all(x.get(k,'')!='' for k in COLS);movement=len(ds)==1 and x.get('hull')==ds[0]['vessel'];audit.append((w,t,r,s,len(xs),x.get('status',''),x.get('match',''),len(ds),int(ok),int(movement),x.get('rated_car_spaces',''),x.get('total','')))
            if w!='2026-08-19' or not ok:continue
            expected,tier=profile(t,r,s);actual=[int(x[k]) for k in COLS];q=quarter[t,r,s];qpred=[q['one']+q['two'],q['two'],q['walk']];rp=replayed.get((t,r,s),(0,0));
            for method,pred in [('opening',expected),('quarter',qpred)]:
                for metric,v,a in zip(COLS,pred,actual):pairs.append((t,r,s,method,tier,metric,a,round(v,4),int(movement)))
            for metric,v,a in [('persons',rp[0],sum(actual)),('vehicles',rp[1],actual[0])]:pairs.append((t,r,s,'dispatched',tier,metric,a,v,int(movement)))
    write(R/'results/triangulation.csv',['week','minute','route','origin','load_rows','operator_status','join_status','movement_rows','complete_load','same_vessel','car_spaces','reported_total'],audit);write(R/'results/heldout_pairs.csv',['minute','route','origin','model','backoff','metric','observed','predicted','movement_confirmed'],pairs)
    metrics=defaultdict(list)
    for _,r,s,m,tier,k,a,v,con in pairs:
        if s!='SEA' and k not in ('vehicles',):continue
        metrics[r,s,m,k].append((a,v))
    summary=[]
    for (r,s,m,k),pairs0 in sorted(metrics.items()):
        err=[v-a for a,v in pairs0];summary.append((r,s,m,k,len(err),round(mean(map(abs,err)),2),round(mean(err),2),sum(a for a,v in pairs0),round(sum(v for a,v in pairs0),2)))
    write(R/'results/heldout_scores.csv',['route','origin','model','metric','n','mae','mean_error','observed_sum','predicted_sum'],summary)
    cases=[]
    for shock in ('none','surge','outage','closure','all'):
        for p in (('fixed',) if shock!='all' else ('fixed','adaptive','lendBI','lendBR')):
            for v,f in (((0,0),) if shock!='all' else ((0,0),(0,1),(0,2),(1,0),(1,1),(1,2))):
                c=Case(profile='opening',historical_decks=True,shock=shock,policy=p,standby=v,foot=f);o,ls,qs=simulate(c,True);cases.append(dict(shock=shock,policy=p,standby=v,foot=f,**o))
    write(R/'results/opening_cases.csv',cases[0].keys(),[x.values() for x in cases])
    proxy=[]
    for factor in (.5,1.,1.5):
        for shock,pol,v,f in [('none','fixed',0,0),('surge','fixed',0,0)]+[('all',p,v,f) for p in ('fixed','adaptive','lendBI','lendBR') for v in (0,1) for f in (0,1,2)]:
            c=Case(profile='fare_proxy',historical_decks=True,return_scale=factor,shock=shock,policy=pol,standby=v,foot=f);o,_,_=simulate(c,True)
            proxy.append(dict(return_scale=factor,shock=shock,policy=pol,standby=v,foot=f,**o))
    write(R/'results/direction_cases.csv',proxy[0].keys(),[x.values() for x in proxy]);return audit
if __name__=='__main__':run_evidence()
