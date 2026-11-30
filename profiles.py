"""Load-profile identification: train on one week only; held-out week never affects profiles."""
import csv,statistics,math
from collections import defaultdict
from pathlib import Path
from functools import lru_cache
ROOT=Path(__file__).resolve().parent
COLS=('vehicles','extra_persons','walk')
@lru_cache(None)
def calibration():
    return fit(csv.DictReader((ROOT/'data/observed_loads.csv').read_text().splitlines()))

def fit(rows):
    cells=defaultdict(list);flag=defaultdict(list)
    for x in rows:
        if x['week']!='2026-08-12':continue
        key=(int(x['planned_min']),x['route'],x['origin']);flag[key].append(x)
    for (t,r,s),vs in flag.items():
        if len(vs)!=1:continue
        x=vs[0]
        if not x['status'].startswith('Sailed') or x['match']!='Match found' or any(x[k]=='' for k in COLS):continue
        vals=tuple(int(x[k]) for k in COLS);assert sum(vals)==int(x['total']);daytype=t//1440==3;m=t%1440
        for key in ((r,s,daytype,m),(r,s,daytype,m//180,'band'),(r,s,'any')):cells[key].append(vals)
    return {k:tuple(statistics.mean(col) for col in zip(*v)) for k,v in cells.items()}

def profile(t,r,s):
    cell=calibration();m=t%1440;sat=t//1440==3
    for key,tier in (((r,s,sat,m),'same_slot'),((r,s,sat,m//180,'band'),'three_hour'),((r,s,'any'),'direction')):
        if key in cell:return cell[key],tier
    raise ValueError((t,r,s))

def groups(cars,extra):
    # Aggregate occupancy does not identify actual parties. Consecutive group sizes minimize dispersion.
    if cars==0:
        if extra:raise ValueError('companions without a driver')
        return {}
    size,rem=divmod(extra,cars);return {key:n for key,n in ((1+size,cars-rem),(2+size,rem)) if n}
