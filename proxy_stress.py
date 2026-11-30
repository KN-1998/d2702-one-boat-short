"""Input stress test for the directional proxy; all decisions in a block see the same demand.
Full factorial covers the named levels only. Not a sampling distribution or a calibrated uncertainty set.
"""
import csv,itertools,math
from dataclasses import replace
from model import R,Case,simulate
from audit import write

def run():
    rows=[];sample=[]
    for factor,repair,turn,aux,foot_ok,shift in itertools.product((.5,1.,1.5),(12,24,36),(5,10),(False,True),(False,True),(-2,0,2)):
        c=Case(profile='fare_proxy',historical_decks=True,return_scale=factor,repair_h=repair,turn=turn,aux=aux,foot_ok=foot_ok,tide=shift)
        base=simulate(c);keys=(factor,repair,turn,int(aux),int(foot_ok),shift);n=base['arrivals']
        for name,mod in [('fixed',{}),('adaptive',{'policy':'adaptive'}),('lendBI',{'policy':'lendBI'}),('onceBR12',{'policy':'onceBR','loan_minute':2160}),('standby',{'standby':1}),('one_foot',{'foot':1}),('both_foot',{'foot':2}),('all_backup',{'standby':1,'foot':2})]:
            o=simulate(replace(c,**mod)) if mod else base
            assert n==o['arrivals']==o['waiting']+o['complete']+o['in_transit']
            rows.append((*keys,name,n,*[o[k]-base[k] for k in ('complete','exposure_min','BR_car_max_day_gap','BI_car_max_day_gap','BR_max_day_gap')]))
    cols=['return_scale','repair_h','turn_min','aux_ok','foot_ok','peak_shift_h','strategy','arrivals','delta_complete','delta_wait','delta_BR_car_gap','delta_BI_car_gap','delta_BR_any_gap'];write(R/'results/proxy_stress.csv',cols,rows)
    for (p,),g in itertools.groupby(sorted(rows,key=lambda x:x[6]),lambda x:(x[6],)):
        g=list(g);ds=[r[9] for r in g];best=min(g,key=lambda r:r[9]);worst=max(g,key=lambda r:r[9]);sample.append((p,len(g),sum(d<0 for d in ds),sum(d==0 for d in ds),sum(d>0 for d in ds),min(ds),max(ds),sum(r[9]<0 and max(r[10],r[11])>0 for r in g),'/'.join(map(str,worst[:6]))))
    write(R/'results/proxy_stress_summary.csv',['strategy','environments','lower_wait','tie_wait','higher_wait','min_delta_wait','max_delta_wait','lower_wait_but_worse_car_gap','worst_environment_in_input_column_order'],sample)
if __name__=='__main__':run()
