"""Reconcile derived VesselWatch departure facts to the seasonal grid. Estimated arrival is NOT observed arrival."""
import csv,sys,statistics,hashlib
from pathlib import Path
from datetime import date,datetime,timedelta
from collections import defaultdict,Counter
from model import R,timetable
WEEKS=('2026-08-12','2026-08-19');PORT={'Colman':'SEA','Bainbridge':'BI','Bremerton':'BR'}
def minute(s):
    h,m=s.split(':');return 60*int(h)+int(m)
def shift(actual,sched):return (actual-sched+720)%1440-720

def extract(directory):
    rows=set();manifest=[]
    for p in sorted(directory.glob('*.csv')):
        src=p.read_bytes();manifest.append((p.name,len(src),hashlib.sha256(src).hexdigest()));v,start,*_=p.name.split('.');week=date.fromisoformat(start).isoformat();assert week in WEEKS
        for row in csv.reader(src.decode('utf-8-sig').splitlines()[1:]):
            if len(row)<7:continue
            v,s,z,st,ac,eta,day=map(str.strip,row[:7]);
            if s not in PORT or z not in PORT or not st or not ac:continue
            assert 'SEA' in (PORT[s],PORT[z]) and PORT[s]!=PORT[z];ds=datetime.strptime(day,'%m/%d/%Y').date();delta=(ds-date.fromisoformat(week)).days;assert 0<=delta<=3
            try: tm=minute(st);diff=shift(minute(ac),tm)
            except ValueError:continue
            rows.add((week,delta*1440+tm,PORT[s],PORT[z],v,diff))
    write(R/'data/departures.csv',['week','planned_min','origin','destination','vessel','actual_minus_plan_min'],sorted(rows));write(R/'docs/history_manifest.csv',['filename','bytes','sha256'],manifest)

def write(p,header,rows):
    with p.open('w',encoding='utf8',newline='') as f:w=csv.writer(f);w.writerow(header);w.writerows(rows)
def reconcile():
    plan={(t,s,z) for t,r,s,z,g in timetable() if t>=0};rows=list(csv.DictReader((R/'data/departures.csv').read_text().splitlines()));report=[];exceptions=[]
    for week in WEEKS:
        obs=defaultdict(list)
        for x in rows:
            if x['week']==week:obs[int(x['planned_min']),x['origin'],x['destination']].append(x)
        for r in ('BI','BR'):
            keys={k for k in plan if r in k};seen={k for k in obs if r in k};match=keys&seen;valid=[int(obs[k][0]['actual_minus_plan_min']) for k in match if len(obs[k])==1];report.append((week,r,len(keys),len(seen),len(match),len(valid),len(keys-seen),len(seen-keys),statistics.median(valid) if valid else '',sum(v<=10 for v in valid),','.join(sorted({x['vessel'] for k in seen for x in obs[k]}))))
            for k in sorted(keys|seen):
                if k not in keys or k not in seen or len(obs[k])!=1:exceptions.append((week,*k,'extra' if k not in keys else 'unknown' if k not in seen else 'ambiguous'))
    write(R/'results/history.csv',['week','route','plan','observed_unique','matched','unambiguous','no_record','off_grid','median_departure_offset','within_plus10','vessels'],report);write(R/'results/history_exceptions.csv',['week','minute','origin','destination','status'],exceptions);return report
if __name__=='__main__':
    if len(sys.argv)>1:extract(Path(sys.argv[1]))
    for row in reconcile():print(row)
