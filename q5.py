"""Reproducible, paired Q5 pilot, procurement screen and one public sailing audit."""
from bisect import bisect_right
from collections import Counter
from dataclasses import asdict, replace
from hashlib import sha256
from itertools import product
import argparse
import csv
import json

from audit import write
from ferry_policy import DIRECTIONS, targets
from model import Case, END, R, arrivals, simulate, timetable

BASELINE = 'c2fd3ba'
POLICIES = ('fixed', 'adaptive', 'guarded')
OUT = R/'results'
PILOT = (
    ('central', {}), ('early_repair', {'repair_h': 12}), ('late_repair', {'repair_h': 36}),
    ('late_public_estimate', {'eta': 3600}), ('optimistic_estimate', {'repair_h': 36, 'eta': 2160}),
    ('no_estimate', {'eta': None}), ('peak_earlier', {'tide': -2, 'demand': 1.15}),
    ('peak_later', {'tide': 2, 'demand': 1.15}), ('auxiliary', {'aux': True}),
    ('closed_bi_berth', {'closed': 'S3'}), ('closure_during_outage', {'close_at': 4, 'repair_h': 36}),
    ('slow_turn', {'turn': 10}),
)


def table(path, rows):
    if not rows:
        raise ValueError(f'No rows for {path.name}')
    fields = list(dict.fromkeys(k for row in rows for k in row))
    write(path, fields, ([row.get(k) for k in fields] for row in rows))


def digest(x):
    return sha256(json.dumps(x, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def demand_hash(c):
    return digest(sorted((t, b) for t, b in arrivals(c).items() if 0 <= t < END))


def disruption_end(c):
    ends = [0]
    if c.shock in ('all', 'outage'):
        ends.append(1440+60*c.repair_h)
    if c.shock in ('all', 'closure'):
        ends.append(2880+60*c.close_at+480)
    return max(ends)


def analyze_queue(ledger, reference, start):
    """Independent area check and durable clearance to the equal-arrival reference."""
    times, ref_times = [x[0] for x in ledger], [x[0] for x in reference]
    area = [sum((b[0]-a[0])*a[i] for a,b in zip(ledger, ledger[1:])) for i in range(1,5)]
    if start > END:
        return area, [(None, 'restriction_at_cutoff')]*4
    grid = sorted(set(times+ref_times+[start]))
    pairs = [(ledger[bisect_right(times,t)-1], reference[bisect_right(ref_times,t)-1])
             for t in grid]
    result = []
    for i in range(1,5):
        excess = [j for j,t in enumerate(grid) if t >= start and pairs[j][0][i] > pairs[j][1][i]]
        if not excess:
            result.append((start,'cleared'))
        elif excess[-1] == len(grid)-1:
            result.append((None,'queue_above_reference_at_cutoff'))
        else:
            result.append((grid[excess[-1]+1],'cleared'))
    return area, result


def paired(case, eta=2880):
    reference = replace(case, shock='surge' if case.shock in ('all', 'surge') else 'none')
    sha = demand_hash(case)
    assert demand_hash(reference) == sha
    ref = [x for x in simulate(reference, True)[2] if x[0]>=0]
    start = disruption_end(case)
    for policy in POLICIES:
        c = replace(case, policy=policy)
        assert demand_hash(c) == sha
        audit = {}
        out, legs, ledger = simulate(c, True, policy_audit=audit, repair_eta_min=eta)
        ledger = [x for x in ledger if x[0]>=0]
        area, recovery = analyze_queue(ledger, ref, start)
        for (r, s), integral in zip(DIRECTIONS, area):
            assert audit['direction'][r,s]['wait_person_min'] == integral
        yield policy, out, audit, recovery, ledger


def outcome_rows(key, case, eta, trials):
    demand = demand_hash(case)
    input_id = digest((BASELINE,asdict(case),eta,demand))
    target = targets(timetable())
    directions, summary, logs = [], [], []
    for policy, out, audit, recovery, _ in trials:
        fixed = trials[0]
        nloan = sum(e['event']=='loan_departed' for e in audit['events'])
        normal_min = (None if policy!='guarded' or (nloan and audit['loan_ready_min'] is None)
                      else max(disruption_end(case),audit['loan_ready_min'] or 0))
        if normal_min is not None and normal_min > END:
            normal_min = None
        details = []
        for (r,s), (minute,status) in zip(DIRECTIONS,recovery):
            d = audit['direction'][r,s]
            base = fixed[2]['direction'][r,s]
            row = dict(scenario=key, policy=policy, paired_input_sha256=input_id,
                       demand_sha256=demand, route=r, origin=s,
                       destination=r if s=='SEA' else 'SEA', **d, car_target_min=target[r],
                       car_target_met=int(d['car_max_gap_min']<=target[r]),
                       delta_wait_vs_fixed=d['wait_person_min']-base['wait_person_min'],
                       delta_car_gap_vs_fixed=d['car_max_gap_min']-base['car_max_gap_min'],
                       final_restriction_end=disruption_end(case), queue_recovery_status=status,
                       queue_recovery_minute=minute, queue_recovery_delay_min=None if minute is None else minute-disruption_end(case))
            details.append(row)
        directions.extend(details)
        summary.append(dict(scenario=key, policy=policy, paired_input_sha256=input_id, arrivals=out['arrivals'],
                            completed=out['complete'], wait_person_min=out['exposure_min'],
                            delta_wait_vs_fixed=out['exposure_min']-fixed[1]['exposure_min'],
                            BI_car_target_met=min(d['car_target_met'] for d in details if d['route']=='BI'),
                            BR_car_target_met=min(d['car_target_met'] for d in details if d['route']=='BR'),
                            worst_direction_vehicle_gap_delta=max(d['delta_car_gap_vs_fixed'] for d in details),
                            any_direction_extra_wait=int(any(d['delta_wait_vs_fixed']>0 for d in details)),
                            latest_queue_recovery_delay_min=(max(d['queue_recovery_delay_min'] for d in details)
                                if all(d['queue_recovery_delay_min'] is not None for d in details) else None),
                            direction_recovery_censored=sum(d['queue_recovery_minute'] is None for d in details),
                            loan_departures=nloan, home_hull_ready_minute=audit['loan_ready_min'],
                            regular_dispatch_eligible_minute=normal_min,
                            simulated_cross_departures=sum(x['event']=='cross_departure' for x in audit['events'])))
        logs.extend(dict(scenario=key, policy=policy, **row) for row in audit['events'])
    return directions,summary,logs


def build_pilot():
    directions, summary, logs, manifest = [], [], [], []
    for key, raw in PILOT:
        changes = raw.copy(); eta = changes.pop('eta', 2880)
        case = Case(**changes)
        trials = list(paired(case, eta))
        d,s,l = outcome_rows(key,case,eta,trials)
        directions.extend(d);summary.extend(s);logs.extend(l)
        manifest.append(dict(scenario=key, frozen_baseline=BASELINE, repair_estimate_at_outage_minute=eta,
                             **asdict(case), paired_input_sha256=s[0]['paired_input_sha256']))
        if key=='central':
            _, out, audit, _, ledger = trials[0]
            # First viable afternoon BR departure after the main slip reopens.
            leg = next(x for x in audit['legs'] if x['route']=='BR' and x['origin']=='SEA' and
                       disruption_end(case)<=x['minute']<4320)
            before = max((x for x in audit['legs'] if x['hull']==leg['hull'] and x['minute']<leg['minute']),
                         key=lambda x:x['minute'])
            last = [x for x in ledger if x[0]<leg['minute']][-1]
            current = next(x for x in ledger if x[0]==leg['minute'])
            assert leg['previous_ready']==before['ready_after'] and leg['previous_port']==before['destination']
            assert leg['before_people']-leg['boarded_people']==leg['after_people']==current[3]
            table(OUT/'q5_bremerton_audit.csv', [dict(role='previous_hull_leg', **before),
                dict(role='post_reopening_leg', **leg, previous_queue_event_minute=last[0],
                    previous_queue_people=last[3], total_SEA_BR_wait_person_min=audit['direction']['BR','SEA']['wait_person_min'],
                    network_wait_person_min=out['exposure_min'])])
    for name,rows in [('inputs',manifest),('directions',directions),('summary',summary),('triggers',logs)]:
        table(OUT/f'q5_{name}.csv',rows)
    return summary


def build_proxy():
    """Optional authorized private fares. Publish only aggregate counts, no event or queue trace."""
    with (OUT/'proxy_stress.csv').open(newline='',encoding='utf8') as f:
        legacy = {(float(x['return_scale']),int(x['repair_h']),int(x['turn_min']),int(x['aux_ok']),
                   int(x['foot_ok']),int(x['peak_shift_h']),x['strategy']):x for x in csv.DictReader(f)}
    aggregate = {p:Counter() for p in POLICIES}
    local_directions, local_summary = [], []
    for values in product((.5,1.,1.5),(12,24,36),(5,10),(0,1),(0,1),(-2,0,2)):
        factor,repair,turn,aux,foot_ok,tide = values
        c = Case(profile='fare_proxy', historical_decks=True,return_scale=factor,repair_h=repair,
                 turn=turn,aux=bool(aux),foot_ok=bool(foot_ok),tide=tide)
        trials = list(paired(c))
        key='/'.join(map(str,values))
        directions, summary, _ = outcome_rows(key,c,2880,trials)
        local_directions.extend(directions);local_summary.extend(summary)
        for row in summary:
            p = row['policy'];a = aggregate[p]
            if p!='guarded':
                old = legacy[(*values,p)]
                assert row['arrivals']==int(old['arrivals']) and row['delta_wait_vs_fixed']==int(old['delta_wait'])
                out = next(t[1] for t in trials if t[0]==p); base = trials[0][1]
                for r in ('BI','BR'):
                    assert out[r+'_car_max_day_gap']-base[r+'_car_max_day_gap']==int(old[f'delta_{r}_car_gap'])
            a['environments']+=1
            for name in ('BI_car_target_met','BR_car_target_met','any_direction_extra_wait'):
                a[name]+=row[name]
            a['both_car_targets_met']+=row['BI_car_target_met'] and row['BR_car_target_met']
            a['any_direction_worse_car_gap']+=row['worst_direction_vehicle_gap_delta']>0
            a['any_recovery_censored']+=row['direction_recovery_censored']>0
            a['any_loan_departed']+=row['loan_departures']>0
            a['any_cross_departure']+=row['simulated_cross_departures']>0
            delta = row['delta_wait_vs_fixed']
            a['lower_wait']+=delta<0; a['tied_wait']+=delta==0; a['higher_wait']+=delta>0
            a['min_delta_wait']=min(a.get('min_delta_wait',delta), delta)
            a['max_delta_wait']=max(a.get('max_delta_wait',delta), delta)
    rows = [dict(policy=p,**a) for p,a in aggregate.items()]
    table(OUT/'q5_proxy_aggregate.csv',rows)
    table(OUT/'q5_private_directions.csv',local_directions)
    table(OUT/'q5_private_summary.csv',local_summary)
    return rows


def build_quotes():
    """Incremental charter vs same guarded dispatcher, without a charter, on the same input."""
    options = [('reserve',1,0),('one_foot',0,1),('two_foot',0,2),('reserve_one_foot',1,1),('reserve_two_foot',1,2)]
    hours = (2,4,8,12,16,24,32,40,48)
    results,screen = [],[]
    for key, changes in [('central',{}),('auxiliary',{'aux':True}),('no_foot_landing',{'foot_ok':False})]:
        c = Case(policy='guarded',**changes)
        base = {};baseout = simulate(c,policy_audit=base)
        for label,v,p in options:
            accepted = []
            for h in hours:
                charter = replace(c,standby=v,foot=p,mobilize=h)
                assert demand_hash(c)==demand_hash(charter)
                audit = {}; out = simulate(charter,policy_audit=audit)
                relief = [x for x in audit['legs'] if x['hull']=='reserve' or x['hull'].startswith('foot')]
                ids = {x['hull'] for x in relief}
                both_roles = len(ids)==v+p
                delta_wait = baseout['exposure_min']-out['exposure_min']
                completion_gain = out['complete']-baseout['complete']
                basewalk = sum(baseout[r+'_walk_complete'] for r in ('BI','BR'))
                walk = sum(out[r+'_walk_complete'] for r in ('BI','BR'))
                baseveh = sum(baseout[r+'_vehicles_complete'] for r in ('BI','BR'))
                veh = sum(out[r+'_vehicles_complete'] for r in ('BI','BR'))
                no_gap_harm = all(x['car_max_gap_min']<=base['direction'][k]['car_max_gap_min'] for k,x in audit['direction'].items())
                no_direction_wait_harm = all(x['wait_person_min']<=base['direction'][k]['wait_person_min'] for k,x in audit['direction'].items())
                max_budget = 1_200_000
                passes = both_roles and delta_wait>0 and completion_gain>=0 and no_gap_harm and no_direction_wait_harm and walk>=basewalk and veh>=baseveh
                reserve_legs = [x for x in relief if x['hull']=='reserve']
                foot_legs = [x for x in relief if x['hull'].startswith('foot')]
                result = dict(environment=key,package=label,mobilize_hours_after_outage=h,available_minute=1440+60*h,
                              reserve_BI_legs=sum(x['route']=='BI' for x in reserve_legs),
                              reserve_BR_legs=sum(x['route']=='BR' for x in reserve_legs),
                              reserve_boarded_cars=sum(x['boarded_cars'] for x in reserve_legs),
                              foot_BR_legs=len(foot_legs),foot_boarded_people=sum(x['boarded_people'] for x in foot_legs),
                              min_first_charter_dep=min((x['minute'] for x in relief),default=None),
                              all_purchased_hulls_used=int(both_roles), saved_wait_person_min=delta_wait,
                              additional_completed_people=completion_gain,additional_walk_completed=walk-basewalk,
                              additional_vehicles_completed=veh-baseveh,no_direction_car_gap_harm=int(no_gap_harm),
                              no_direction_wait_harm=int(no_direction_wait_harm),operational_screen_pass=int(passes),
                              BI_car_max=max(x['car_max_gap_min'] for (r,_),x in audit['direction'].items() if r=='BI'),
                              BR_car_max=max(x['car_max_gap_min'] for (r,_),x in audit['direction'].items() if r=='BR'),
                              BR_passenger_max=max(x['passenger_max_gap_min'] for (r,_),x in audit['direction'].items() if r=='BR'),
                              budget_ceiling_usd=max_budget, actual_quote_usd=None,
                              hourly_value_needed_at_full_budget_usd=(round(60*max_budget/delta_wait,2) if passes else None))
                results.append(result)
                if passes:accepted.append(result)
            latest = accepted[-1] if accepted else {}
            best = max(accepted,key=lambda row:row['saved_wait_person_min'],default={})
            screen.append(dict(environment=key,package=label,passing_tested_offsets_h='/'.join(str(x['mobilize_hours_after_outage']) for x in accepted),
                               latest_tested_effective_mobilize_h=latest.get('mobilize_hours_after_outage'),
                               latest_comparison_saved_wait_person_min=latest.get('saved_wait_person_min'),
                               best_tested_mobilize_h=best.get('mobilize_hours_after_outage'),
                               best_tested_saved_wait_person_min=best.get('saved_wait_person_min'),
                               status='quote_required' if accepted else 'no_tested_operational_pass'))
    table(OUT/'q4_mobilization_grid.csv',results)
    table(OUT/'q4_quote_conditions.csv',screen)
    return screen


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--local-fares',action='store_true')
    args=parser.parse_args()
    print('Public Q5 policy runs:',len(build_pilot()),flush=True)
    print('Public Q4 package screens:',len(build_quotes()),flush=True)
    if args.local_fares:
        if not (R/'data/observed_loads.csv').is_file():
            parser.error('--local-fares requires a separately authorized local extract')
        print('Local-fare aggregate:',build_proxy(),flush=True)
