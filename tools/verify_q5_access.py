"""Independently reconcile published Q5 access tables; no simulator import."""
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path


RESULTS = Path(__file__).resolve().parents[1]/'results'
HORIZON_MIN = 96 * 60
EXPECTED_CALL_CHANGE_ROWS = 3_402
# Frozen counts for gap target, queue recovery, both, and censored directions.
EXPECTED_JOINT_OUTCOMES = {
    'none': (0, 1, 0, 12),
    'all_advance_0m': (8, 2, 2, 8),
    'all_advance_5m': (5, 2, 1, 9),
    'all_advance_10m': (2, 1, 0, 10),
    'all_hour_late_0m': (4, 2, 0, 9),
}


def rows(suffix):
    with (RESULTS/f'q5_access_{suffix}.csv').open(newline='',encoding='utf-8') as f:
        return list(csv.DictReader(f))


def key(row):
    return row['scenario'],row['trial']


def verify(*, report=False):
    inputs, summary, directions, calls = map(rows, ('inputs','summary','directions','call_changes'))
    manifest = {key(x):x for x in inputs}
    totals = {key(x):x for x in summary}
    assert len(manifest)==len(inputs)==len(summary)==len(totals)==224
    assert set(manifest)==set(totals)
    blocks, grouped = defaultdict(set), defaultdict(list)
    assert Counter(x['scenario'] for x in inputs)=={s:28 for s,_ in manifest}
    for x in inputs:
        hulls = x['permitted_hulls'].split(';') if x['permitted_hulls'] else []
        fields = [x['block_sha256'], hulls, int(x['confirmation_at_min']), int(x['extra_s2_operation_min'])]
        assert x['input_sha256']==sha256(json.dumps(fields,separators=(',', ':')).encode()).hexdigest()
        blocks[x['scenario']].add((x['block_sha256'],x['cohort_sha256']))
    assert len(blocks)==8 and all(len(x)==1 for x in blocks.values())
    for x in directions:
        assert int(x['arrivals'])==sum(int(x[k]) for k in ('completed','in_transit','waiting'))
        assert int(x['car_target_min'])==165
        assert int(x['car_target_met'])==(int(x['car_max_gap_min'])<=165)
        status = x['queue_recovery_status']
        minute = x['queue_recovery_minute']
        delay = x['queue_recovery_delay_min']
        end = int(x['restriction_end_min'])
        location = (*key(x), x['route'], x['origin'])
        if status == 'cleared':
            assert minute and delay and end <= int(minute) <= HORIZON_MIN, (location, 'invalid recovery minute')
            assert int(delay) == int(minute) - end, (location, 'invalid recovery delay')
        else:
            expected_status = 'restriction_at_cutoff' if end > HORIZON_MIN else 'queue_above_reference_at_cutoff'
            assert status == expected_status and not (minute or delay), (location, 'invalid censored recovery')
        grouped[key(x)].append(x)
    outcomes_by_trial = defaultdict(Counter)
    assert len(directions)==896 and set(grouped)==set(manifest)
    for k,x in totals.items():
        base = totals[k[0],'none']
        vals = grouped[k]
        assert len(vals)==4 and {(v['route'],v['origin']) for v in vals}=={
            ('BR','SEA'),('BR','BR'),('BI','SEA'),('BI','BI')}
        assert all(v['input_sha256']==x['input_sha256']==manifest[k]['input_sha256'] for v in vals)
        for field,target in (('wait_person_min','wait_person_min'),('waiting','waiting_at_cutoff'),
                             ('completed','completed'),('delta_wait_vs_none','delta_wait_vs_none')):
            assert sum(int(v[field]) for v in vals)==int(x[target])
        assert int(x['delta_wait_vs_none'])==int(x['wait_person_min'])-int(base['wait_person_min'])
        target_misses = sum(not int(v['car_target_met']) for v in vals)
        censored_directions = sum(v['queue_recovery_status'] != 'cleared' for v in vals)
        assert target_misses == int(x['directions_target_missed'])
        assert censored_directions == int(x['directions_recovery_censored'])
        target_met = target_misses == 0
        recovered = censored_directions == 0
        outcomes = outcomes_by_trial[k[1]]
        outcomes['scenarios'] += 1
        outcomes['gap_target_met'] += target_met
        outcomes['queue_recovered'] += recovered
        outcomes['both'] += target_met and recovered
        outcomes['censored_directions'] += censored_directions
    fields = ('gap_target_met', 'queue_recovered', 'both', 'censored_directions')
    report_rows = []
    for trial, expected in EXPECTED_JOINT_OUTCOMES.items():
        outcomes = outcomes_by_trial[trial]
        actual = tuple(outcomes[field] for field in fields)
        assert outcomes['scenarios'] == len(blocks) and actual == expected, (trial, actual, expected)
        report_rows.append((trial, outcomes['scenarios'], *actual))
    assert len(calls)==len({(*key(x),x['minute'],x['route'],x['origin']) for x in calls})
    sailed_delta, s2_delta = Counter(), Counter()
    for x in calls:
        k = key(x)
        a = manifest[k]
        ideal_uses_s2 = 'S2' in (x['ideal_origin_berth'], x['ideal_destination_berth'])
        trial_uses_s2 = 'S2' in (x['trial_origin_berth'], x['trial_destination_berth'])
        assert x['input_sha256']==a['input_sha256']
        sailed_delta[k] += bool(x['trial_hull']) - bool(x['ideal_hull'])
        s2_delta[k] += trial_uses_s2 - ideal_uses_s2
        if trial_uses_s2:
            assert x['trial_hull'] in a['permitted_hulls'].split(';')
            assert int(x['trial_load_start'])>=int(a['confirmation_at_min'])
    for k, trial in totals.items():
        ideal = totals[k[0], 'all_advance_0m']
        assert sailed_delta[k] == int(trial['sailed']) - int(ideal['sailed']), (k, 'missing sailed changes')
        assert s2_delta[k] == int(trial['s2_calls']) - int(ideal['s2_calls']), (k, 'missing S2 changes')
    assert len(calls) == EXPECTED_CALL_CHANGE_ROWS, (
        f'call-change row count: expected {EXPECTED_CALL_CHANGE_ROWS}, got {len(calls)}'
    )
    if report:
        print(','.join(('trial', 'scenarios', *fields)))
        for row in report_rows:
            print(','.join(map(str, row)))
    return len(summary),len(directions),len(calls)


if __name__=='__main__':
    s,d,c = verify(report=True)
    print(f'Independent table checks passed: {s} trials, {d} directions, {c} unique changed sailing records')
