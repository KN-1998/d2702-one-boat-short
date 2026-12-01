"""Q5 follow-up: separate berth permission, policy choice and repair information."""
from collections import Counter
from dataclasses import asdict, replace
from itertools import product
import json

from ferry_policy import DIRECTIONS, targets
from model import Case, END, simulate, timetable
from q5 import OUT, analyze_queue, demand_hash, digest, disruption_end, table

BASELINE = '6758281a19fe64cda573a5fd3da428d015668f7f'
# Existing pilot choices; only their crossing is new. No fitted settings or scenario weights.
TIMINGS = (('center', 12, 24), ('overlap', 4, 36))
ISSUE = 2160  # hypothetical update at day 2 noon, the existing early repair grid point


def physical_cases():
    for (name, close_at, repair_h), closed, turn in product(TIMINGS, ('S1','S3'), (5,10)):
        yield f'{name}_{closed}_{turn}m', Case(close_at=close_at, repair_h=repair_h, closed=closed, turn=turn)


def reference_queue(c):
    ref = replace(c, shock='surge', policy='fixed', aux=False)
    assert demand_hash(c) == demand_hash(ref)
    return [x for x in simulate(ref, True)[2] if x[0]>=0]


def replay(c, ref, updates=()):
    audit = {}
    out, _, history = simulate(c, True, policy_audit=audit, repair_updates=updates, call_audit=True)
    area, recover = analyze_queue([x for x in history if x[0]>=0], ref, disruption_end(c))
    assert all(audit['direction'][k]['wait_person_min']==a for k,a in zip(DIRECTIONS,area))
    assert len(audit['calls'])==out['scheduled']
    for call in audit['calls']:
        assert bool(call['selected_hull']) == (not call['hull_block'] and not call['berth_block'])
    return out, audit, recover


def key(call):
    return call['minute'], call['route'], call['origin']


def is_alternate(c):
    return bool(c['selected_hull']) and 'S2' in (c['origin_berth'], c['destination_berth'])


def miss_reasons(calls):
    tally = Counter((c['hull_block'], c['berth_block']) for c in calls)
    return dict(scheduled=len(calls), sailed=tally[0,0], hull_only=tally[1,0],
                berth_only=tally[0,1], hull_and_berth=tally[1,1], s2_calls=sum(map(is_alternate,calls)))


def review_counts(audit):
    tally = Counter(e['reason'] for e in audit['events'] if e['event']=='review')
    return dict(sorted(tally.items()))


def build_berths():
    manifest, summary, directions, transitions, reasons = [], [], [], [], []
    target = targets(timetable())
    for scenario,c in physical_cases():
        ref = reference_queue(c)
        sha = demand_hash(c)
        ident = digest((BASELINE,asdict(c),sha))
        manifest.append(dict(scenario=scenario, baseline=BASELINE, cohort_sha256=sha, block_sha256=ident,
                             **asdict(c)))
        trials = {(aux,p):replay(replace(c,aux=aux,policy=p),ref)
                  for aux,p in product((False,True),('fixed','guarded'))}
        for (aux,policy), (out,audit,recovery) in trials.items():
            assert demand_hash(replace(c,aux=aux,policy=policy))==sha
            same_policy_unauthorized = trials[False,policy]
            same_permission_fixed = trials[aux,'fixed']
            args = dict(scenario=scenario, block_sha256=ident, aux_confirmed=int(aux), policy=policy)
            row = dict(**args, completed=out['complete'], waiting_at_cutoff=out['waiting'],
                       wait_person_min=out['exposure_min'],
                       delta_wait_vs_no_aux=out['exposure_min']-same_policy_unauthorized[0]['exposure_min'],
                       delta_wait_vs_same_permission_fixed=out['exposure_min']-same_permission_fixed[0]['exposure_min'],
                       directions_recovery_censored=sum(t is None for t,_ in recovery),
                       loan_departures=sum(x['event']=='loan_departed' for x in audit['events']),
                       **miss_reasons(audit['calls']))
            for k, (t,status) in zip(DIRECTIONS,recovery):
                r,s = k
                actual = audit['direction'][k]
                unauthorized = same_policy_unauthorized[1]['direction'][k]
                fixed = same_permission_fixed[1]['direction'][k]
                cs = [x for x in audit['calls'] if (x['route'],x['origin'])==k]
                directions.append(dict(**args, route=r, origin=s, **actual, target_min=target[r],
                               car_target_met=int(actual['car_max_gap_min']<=target[r]), **miss_reasons(cs),
                               delta_wait_vs_no_aux=actual['wait_person_min']-unauthorized['wait_person_min'],
                               delta_wait_vs_same_permission_fixed=actual['wait_person_min']-fixed['wait_person_min'],
                               delta_car_gap_vs_no_aux=actual['car_max_gap_min']-unauthorized['car_max_gap_min'],
                               restriction_end=disruption_end(c), queue_recovery_status=status, queue_recovery_minute=t,
                               queue_recovery_delay_min=None if t is None else t-disruption_end(c)))
            for r in target:
                row[r+'_car_target_met'] = min(d['car_target_met'] for d in directions[-4:] if d['route']==r)
            summary.append(row)
            for reason,n in review_counts(audit).items():
                reasons.append(dict(**args, reason=reason, reviews=n))
            if aux:
                baseline = {key(x):x for x in same_policy_unauthorized[1]['calls']}
                for current in audit['calls']:
                    old = baseline[key(current)]
                    if old != current:
                        # Movement/berth changes as well as added and displaced legs are retained.
                        transitions.append(dict(**args, minute=current['minute'], route=current['route'],
                            origin=current['origin'], **{f'{side}_{k}':v
                                for side,x in [('before',old),('after',current)]
                                for k,v in x.items() if k not in ('minute','route','origin','destination','load_start')}))
    for suffix, rows in (('inputs',manifest),('summary',summary),('directions',directions),
                         ('call_changes',transitions),('review_reasons',reasons)):
        table(OUT/f'q5_berth_{suffix}.csv',rows)
    return summary


def build_eta():
    rows, logs = [], []
    for name,close_at,repair_h in TIMINGS:
        c = Case(policy='guarded', close_at=close_at, repair_h=repair_h)
        ref = reference_queue(c)
        physical_id = digest((BASELINE,asdict(c),demand_hash(c)))
        standard = replay(c,ref)
        early_eta, late_eta = 2880-360, 2880+720  # forecast 18 or 36 hours after failure, not clearance
        assert ISSUE<early_eta<late_eta<END
        for label, updates in [('unchanged',()),('earlier',((ISSUE,early_eta),)),
                               ('later',((ISSUE,late_eta),)),('withdrawn',((ISSUE,None),))]:
            out,audit,recovery = standard if not updates else replay(c,ref,updates)
            _,base,base_recovery = standard
            assert [e for e in audit['events'] if e['minute']<ISSUE] == [e for e in base['events'] if e['minute']<ISSUE]
            assert [l for l in audit['legs'] if l['minute']<ISSUE] == [l for l in base['legs'] if l['minute']<ISSUE]
            release = [e for e in audit['events'] if e['event']=='release_confirmed']
            assert release == [e for e in base['events'] if e['event']=='release_confirmed'] and len(release)==2
            reviews = {key(e):e for e in audit['events'] if e['event']=='review'}
            old = {key(e):e for e in base['events'] if e['event']=='review'}
            assert not any(e['estimate_release'] is not None for e in reviews.values()
                           if e['minute']>=release[0]['minute'])
            changed = 0
            for k in sorted(old.keys()|reviews.keys()):
                prev, curr = old.get(k,{}), reviews.get(k,{})
                if prev.get('reason') != curr.get('reason'):
                    changed += 1
                    logs.append(dict(scenario=name,information=label,minute=k[0],route=k[1],origin=k[2],
                        old_reason=prev.get('reason'), new_reason=curr.get('reason'),
                        old_eta=prev.get('estimate_release'),new_eta=curr.get('estimate_release'),
                        hull_state=curr.get('hull_state')))
            rows.append(dict(scenario=name, information=label, physical_block_sha256=physical_id,
                       update_schedule=json.dumps(updates,separators=(',',':')), release_minute=release[0]['minute'],
                       visible_eta_changed_reviews=sum(old[k]['estimate_release']!=reviews[k]['estimate_release']
                                                       for k in old.keys()&reviews.keys()),
                       changed_review_reasons=changed, changed_legs=int(audit['legs']!=base['legs']),
                       changed_direction_outcomes=int(audit['direction']!=base['direction']),
                       changed_queue_recovery=int(recovery!=base_recovery),
                       delta_wait_vs_unchanged=out['exposure_min']-standard[0]['exposure_min'],
                       **{f'recovery_{r}_{s}':t for (r,s),(t,_) in zip(DIRECTIONS,recovery)}))
    table(OUT/'q5_eta_summary.csv',rows)
    # Header-only is meaningful if no reason changes in an alternative grid.
    if logs:
        table(OUT/'q5_eta_changed_reviews.csv',logs)
    else:
        (OUT/'q5_eta_changed_reviews.csv').write_text(
            'scenario,information,minute,route,origin,old_reason,new_reason,old_eta,new_eta,hull_state\n',encoding='utf8')
    return rows


if __name__ == '__main__':
    print('Q5 berth-policy runs:',len(build_berths()))
    print('Q5 forecast-information runs:',len(build_eta()))
