"""Q5: paired replay of vessel-specific S2 permission and handling time."""
from dataclasses import asdict, replace
from itertools import product

from ferry_policy import DIRECTIONS, targets
from model import AlternateBerth, simulate, timetable, reference
from q5 import OUT, analyze_queue, digest, disruption_end, table, demand_hash
from q5_followup import key, physical_cases, reference_queue

BASELINE = 'a45b8e49230ab49123ad6a1f7a506d277d157a76'
# 0 = previous ideal; +5/+10 reuse the existing case grid *scale*, not measured increments.
EXTRA = (0, 5, 10)


def access_inputs(c):
    initial, _ = reference(5)
    hulls = frozenset(initial)
    closure_start = 2880+60*c.close_at
    yield 'none', AlternateBerth(frozenset(), 0, 0)
    # Each BR/BI-only scenario excludes the other route; actual clearance by hull is unknown.
    for scope, perm in [('all', hulls), *[(r, frozenset(h for h in hulls if initial[h][0]==r))
                                         for r in ('BI','BR')]]:
        for (timing, confirmed_at), added in product(
                (('advance',0),('at_closure',closure_start),('hour_late',closure_start+60)), EXTRA):
            yield f'{scope}_{timing}_{added}m', AlternateBerth(perm, confirmed_at, added)


def run_access(c, ref, alternate=None):
    audit = {}
    out, _, history = simulate(c, True, policy_audit=audit, call_audit=True, alternate=alternate)
    area, recover = analyze_queue([x for x in history if x[0]>=0], ref, disruption_end(c))
    for k, integral in zip(DIRECTIONS, area):
        assert integral == audit['direction'][k]['wait_person_min']
    assert sum(area)==out['exposure_min']
    assert len(audit['calls'])==out['scheduled']
    assert len(audit['legs'])==out['sailed']
    return out, audit, recover


def signature(call):
    if not call['selected_hull']:
        return ('','','',None,None)
    return tuple(call[k] for k in ('selected_hull','origin_berth','destination_berth','load_start','ready_after'))


def build_access():
    manifest, summary, directions, changes = [], [], [], []
    target = targets(timetable())
    for scenario, c in physical_cases():
        ref = reference_queue(c)
        cohort = demand_hash(c)
        block = digest((BASELINE, asdict(c), cohort))
        cases = dict(access_inputs(c))
        base, base_audit, base_recovery = run_access(c, ref, cases['none'])
        # Bridge old and new interfaces for both control arms.
        for aux, control in ((False,'none'), (True,'all_advance_0m')):
            expected, exp_audit, exp_recovery = run_access(replace(c,aux=aux), ref)
            actual, act_audit, act_recovery = run_access(c, ref, cases[control])
            assert (expected, exp_audit['legs'], exp_audit['direction'], exp_recovery) == (
                actual, act_audit['legs'], act_audit['direction'], act_recovery)
        preferred = {key(x):x for x in run_access(c, ref, cases['all_advance_0m'])[1]['calls']}
        for trial, access in cases.items():
            hulls = sorted(access.hulls)
            ident = digest((block, hulls, access.confirmed_at, access.extra_minutes))
            out, audit, recover = (base,base_audit,base_recovery) if trial=='none' else run_access(c,ref,access)
            args = dict(scenario=scenario, trial=trial, input_sha256=ident)
            manifest.append(dict(**args, baseline=BASELINE, cohort_sha256=cohort, block_sha256=block,
                                 policy=c.policy, closure_berth=c.closed, close_at_h=c.close_at,
                                 repair_h=c.repair_h, base_turn_min=c.turn, permitted_hulls=';'.join(hulls),
                                 confirmation_at_min=access.confirmed_at, extra_s2_operation_min=access.extra_minutes))
            misses = worse = 0
            for k, (t,status) in zip(DIRECTIONS, recover):
                r,s = k
                vals = audit['direction'][k]
                old = base_audit['direction'][k]
                gap = vals['car_max_gap_min']
                dw = vals['wait_person_min']-old['wait_person_min']
                dg = gap-old['car_max_gap_min']
                misses += gap>target[r]
                worse += dw>0 or dg>0
                directions.append(dict(**args, route=r, origin=s, **vals, car_target_min=target[r],
                                       car_target_met=int(gap<=target[r]), delta_car_gap_vs_none=dg,
                                       delta_wait_vs_none=dw, restriction_end_min=disruption_end(c),
                                       queue_recovery_status=status, queue_recovery_minute=t,
                                       queue_recovery_delay_min=None if t is None else t-disruption_end(c)))
            s2 = [x for x in audit['legs'] if 'S2' in (x['origin_berth'],x['destination_berth'])]
            assert all(x['hull'] in access.hulls and x['load_start']>=access.confirmed_at for x in s2)
            summary.append(dict(**args, s2_calls=len(s2), sailed=out['sailed'], completed=out['complete'],
                                waiting_at_cutoff=out['waiting'], wait_person_min=out['exposure_min'],
                                delta_wait_vs_none=out['exposure_min']-base['exposure_min'],
                                directions_target_missed=misses, directions_wait_or_car_gap_worse=worse,
                                directions_recovery_censored=sum(t is None for t,_ in recover)))
            # Keep executed signature differences against the earlier ideal, including timing shifts.
            for call in audit['calls']:
                old = preferred[key(call)]
                a, b = signature(old), signature(call)
                if a!=b:
                    fields = ('hull','origin_berth','destination_berth','load_start','ready_after')
                    changes.append(dict(**args, minute=call['minute'],route=call['route'],origin=call['origin'],
                                        **{'ideal_'+k:v for k,v in zip(fields,a)},
                                        **{'trial_'+k:v for k,v in zip(fields,b)}))
    table(OUT/'q5_access_inputs.csv',manifest)
    table(OUT/'q5_access_summary.csv',summary)
    table(OUT/'q5_access_directions.csv',directions)
    table(OUT/'q5_access_call_changes.csv',changes)
    return summary


if __name__=='__main__':
    print('Q5 fixed fleet access trials:',len(build_access()))
