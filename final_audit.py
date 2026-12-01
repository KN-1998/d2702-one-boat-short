"""Final public Q1/Q2 audit. Run from any directory; no private fare inputs."""
from bisect import bisect_right
from dataclasses import replace

from ferry_policy import DIRECTIONS
from model import Case, END, simulate
from q5 import OUT, analyze_queue, demand_hash, disruption_end, table


def replay(case):
    audit = {}
    out, logs, raw = simulate(case, True, policy_audit=audit)
    ledger = [row for row in raw if row[0] >= 0]
    for (route, origin), direction in audit['direction'].items():
        rows = [audit['cohort'][route, origin, k] for k in ('walk', 'vehicle_party')]
        for r in rows:
            for unit in ('people', 'vehicles'):
                assert r['arrived_'+unit] == sum(r[s+'_'+unit] for s in ('completed','in_transit','waiting'))
        for field, measure in (('arrived_people','arrivals'),('completed_people','completed'),
                               ('in_transit_people','in_transit'),('waiting_people','waiting'),
                               ('wait_person_min','wait_person_min')):
            assert sum(r[field] for r in rows) == direction[measure]
    link = audit['connection']
    assert link['tested_boarded']+link['tested_waiting'] == out['onward_tested']
    assert link['missed_boarded']+link['tested_waiting'] == out['onward_missed']
    assert 0 <= out['onward_reachable'] <= link['tested_boarded']
    return out, logs, ledger, audit


def excess(ledger, ref, col):
    t = [x[0] for x in ledger]; s = [x[0] for x in ref]
    grid = sorted(set(t+s))
    d = [ledger[bisect_right(t,k)-1][col]-ref[bisect_right(s,k)-1][col] for k in grid]
    return dict(first_excess_min=next((k for k,n in zip(grid,d) if n>0), None),
                peak_excess_people=max(d), first_peak_excess_min=grid[d.index(max(d))] if max(d)>0 else None,
                excess_people_at_cutoff=d[-1], positive_excess_person_min=sum(
                    (b-a)*max(0,n) for a,b,n in zip(grid,grid[1:],d)))


def build():
    inputs = {'normal':Case(shock='none'), 'surge_only':Case(shock='surge'),
              'surge_vessels':Case(shock='surge_outage'), 'surge_S1':Case(shock='surge_closure'),
              'combined':Case(), 'combined_early_S1':Case(close_at=4),
              'combined_S3':Case(closed='S3')}
    trials = {name:replay(c) for name,c in inputs.items()}
    cohort, links, effects, summaries = [], [], [], []
    for name,c in inputs.items():
        out,logs,ledger,audit = trials[name]
        ident = dict(case=name, demand_sha256=demand_hash(c))
        for (r,s,mode),row in audit['cohort'].items():
            cohort.append(dict(**ident, route=r, origin=s, mode=mode, **row))
        links.append(dict(**ident, origin='SEA', via='BR', onward='Port Orchard',
                          transfer_min=c.transfer, **audit['connection'],
                          tested=out['onward_tested'], missed_original=out['onward_missed'],
                          reachable_by_cutoff=out['onward_reachable']))
        if name == 'normal':
            continue
        ref = trials['surge_only'][2]
        assert demand_hash(c)==demand_hash(inputs['surge_only'])
        end=disruption_end(c)
        area,recovery=analyze_queue(ledger,ref,end)
        summaries.append(dict(**ident, shock=c.shock, closed_berth=c.closed,
                              closure_hour_day3=c.close_at, final_restriction_end_min=end,
                              scheduled=out['scheduled'], sailed=out['sailed'], arrivals=out['arrivals'],
                              completed=out['complete'], wait_person_min=out['exposure_min']))
        for i,((r,s),(clear,status)) in enumerate(zip(DIRECTIONS,recovery),1):
            d=audit['direction'][r,s]
            assert area[i-1]==d['wait_person_min']
            failures=[x for x in logs if x[1:3]==(r,s) and x[4]!='sailed']
            effects.append(dict(**ident, route=r, origin=s, **excess(ledger,ref,i),
                                first_cancel_min=min((x[0] for x in failures),default=None),
                                car_max_gap_min=d['car_max_gap_min'], wait_person_min=d['wait_person_min'],
                                final_restriction_end_min=end, queue_recovery_min=clear,
                                recovery_delay_min=None if clear is None else clear-end, status=status))
    return {'final_cohorts':cohort, 'final_connections':links,
            'final_disruption_directions':effects, 'final_disruption_summary':summaries}


if __name__=='__main__':
    for name,rows in build().items():
        table(OUT/(name+'.csv'),rows)
        print(name,len(rows))
