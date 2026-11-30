"""Bounded one-round-trip reassignment. Times are policy probes, not estimates of repair."""
from model import Case,simulate,R
from audit import write
from dataclasses import replace

def build(local=False):
    out=[]
    for tag,c in [('quarter',Case())]+([('direction_mid',Case(profile='fare_proxy',historical_decks=True))] if local else []):
        for target in ('BI','BR'):
            for hr in (0,3,6,9,12,15,18,21):
                sel=replace(c,policy='once'+target,loan_minute=1440+60*hr);base=simulate(c);o,ls,_=simulate(sel,True);trips=[(t,h) for t,r,s,h,st,*_ in ls if st=='sailed' and h[:2]!=r and s=='SEA'];assert len(trips)<=1
                out.append((tag,target,hr,len(trips),trips[0][0] if trips else '',o['complete']-base['complete'],o['exposure_min']-base['exposure_min'],o['BI_car_max_day_gap']-base['BI_car_max_day_gap'],o['BR_car_max_day_gap']-base['BR_car_max_day_gap']))
    write(R/('results/loan_direction.csv' if local else 'results/loan_quarter.csv'),['template','recipient','day_two_start_hour','rescue_departures','actual_rescue_minute','delta_completed','delta_wait_person_minutes','delta_BI_vehicle_gap','delta_BR_vehicle_gap'],out)
if __name__=='__main__':
    import sys;build('--local-fares' in sys.argv)
