"""Paired disruption persistence and procurement comparisons in the direction-aware scenario.
No recorded return passenger counts, quote or willingness-to-pay are inferred by this analysis.
"""
from model import R,Case,simulate,END
from dataclasses import replace
from audit import write
from bisect import bisect_right

def recovery(c):
    # Compare the full queue trajectory to its same-demand no-failure reference. Piecewise constant
    # AFTER each event. Use union clock; a transient crossing is not durable recovery.
    def trajectory(case):
        _,_,raw=simulate(case,True);a=[x for x in raw if x[0]>=0];return [x[0] for x in a],a
    t,a=trajectory(c);s,b=trajectory(replace(c,shock='surge'));grid=sorted(set(t+s));ans=[];end=max(1440+60*c.repair_h,2880+60*c.close_at+480)
    for col,name in enumerate(('SEA_to_BI','BI_to_SEA','SEA_to_BR','BR_to_SEA'),1):
        d=[a[bisect_right(t,x)-1][col]-b[bisect_right(s,x)-1][col] for x in grid];active=[i for i,(x,y) in enumerate(zip(grid,d)) if x>=end and y>0];peak=max(d);xp=grid[d.index(peak)];last=(END if active[-1]+1>=len(grid) else grid[active[-1]+1]) if active else end
        ans.append((name,peak,xp,end,last-end,sum((y-x)*max(0,z) for x,y,z in zip(grid,grid[1:],d)),int(bool(d[-1]>0))))
    return ans

def build():
    rows=[];quotes=[]
    for factor in (.5,1.,1.5):
        c=Case(profile='fare_proxy',historical_decks=True,return_scale=factor)
        for policy in ('fixed','adaptive','lendBI','lendBR'):
            for standby,foot in [(0,0),(1,0),(0,1),(0,2),(1,1),(1,2)]:
                scenario=replace(c,policy=policy,standby=standby,foot=foot);baseline=simulate(replace(c,policy=policy));o=simulate(scenario);mins=baseline['exposure_min']-o['exposure_min'];quotes.append((factor,policy,standby,foot,mins,round(mins/60,4),o['complete']-baseline['complete'],o['BR_car_max_day_gap'],o['BR_max_day_gap']))
            rows.extend((factor,policy,*r) for r in recovery(replace(c,policy=policy)))
    write(R/'results/persistence.csv',['return_scale','policy','direction','peak_excess_people','minute_of_first_peak','end_of_last_failure','minutes_to_last_excess_clear','positive_excess_person_minutes','still_positive_at_cutoff'],rows)
    write(R/'results/quote_screen.csv',['return_scale','policy','standby','foot','saved_wait_person_minutes','saved_wait_person_hours','additional_ferry_legs_completed_by_people','BR_max_car_service_gap','BR_max_any_service_gap'],quotes)
if __name__=='__main__':build()
