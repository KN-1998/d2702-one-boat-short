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
# Counts of decreases, ties and increases when moving from earlier to later authorization.
EXPECTED_TIMING_OUTCOMES = {
    ('advance', 'at_closure'): ((2, 12, 10), (1, 22, 1)),
    ('at_closure', 'hour_late'): ((4, 0, 20), (1, 13, 10)),
}


def rows(suffix):
    with (RESULTS/f'q5_access_{suffix}.csv').open(newline='',encoding='utf-8') as f:
        return list(csv.DictReader(f))


def key(row):
    return row['scenario'],row['trial']


def verify_authorization_timing(manifest, totals):
    scenarios = {scenario for scenario, _ in manifest}
    stages = ('advance', 'at_closure', 'hour_late')
    extra_minutes = (0, 5, 10)
    all_hull_keys = {(scenario, f'all_{stage}_{extra}m') for scenario in scenarios
                     for stage in stages for extra in extra_minutes}
    assert {k for k in manifest if k[1].startswith('all_')} == all_hull_keys, 'incomplete all-hull timing grid'

    matched_fields = ('baseline', 'block_sha256', 'cohort_sha256', 'policy', 'closure_berth',
                      'close_at_h', 'repair_h', 'base_turn_min', 'permitted_hulls', 'extra_s2_operation_min')
    metrics = ('wait_person_min', 'directions_target_missed')
    report_rows = []
    for (earlier, later), expected in EXPECTED_TIMING_OUTCOMES.items():
        signs = {metric: Counter() for metric in metrics}
        for scenario in sorted(scenarios):
            for extra in extra_minutes:
                a, b = ((scenario, f'all_{stage}_{extra}m') for stage in (earlier, later))
                first, second = manifest[a], manifest[b]
                assert all(first[field] == second[field] for field in matched_fields), (
                    a, b, 'unmatched authorization timing inputs'
                )
                assert (first['policy'], first['permitted_hulls'], int(first['extra_s2_operation_min'])) == (
                    'fixed', 'BI1;BI2;BR1;BR2', extra
                ), (a, b, 'invalid fixed-allocation timing trial')
                closure_start = 2 * 24 * 60 + 60 * int(first['close_at_h'])
                stage_minutes = dict(advance=0, at_closure=closure_start, hour_late=closure_start + 60)
                assert (int(first['confirmation_at_min']), int(second['confirmation_at_min'])) == (
                    stage_minutes[earlier], stage_minutes[later]
                ), (a, b, 'invalid authorization times')
                for metric, counts in signs.items():
                    delta = int(totals[b][metric]) - int(totals[a][metric])
                    counts[(delta > 0) - (delta < 0)] += 1

        actual = tuple(tuple(counts[sign] for sign in (-1, 0, 1)) for counts in signs.values())
        assert all(sum(counts) == 24 for counts in actual) and actual == expected, (earlier, later, actual, expected)
        report_rows.append((earlier, later, 24, *actual[0], *actual[1]))
    return report_rows


def verify_center_counterexample(totals, directions, calls):
    scenario = 'center_S1_5m'
    early, late = 'all_advance_5m', 'all_at_closure_5m'
    summary_fields = ('sailed', 's2_calls', 'completed', 'wait_person_min',
                      'directions_target_missed', 'directions_recovery_censored')
    for trial, expected in (
        (early, (261, 9, 94897, 6309990, 2, 0)),
        (late, (261, 9, 94897, 6293165, 1, 0)),
    ):
        actual = tuple(int(totals[scenario, trial][field]) for field in summary_fields)
        assert actual == expected, (scenario, trial, 'center authorization timing summary', actual, expected)

    early_dirs, late_dirs = ({(row['route'], row['origin']): row for row in directions[scenario, trial]}
                             for trial in (early, late))
    for direction, gaps in {('BI', 'SEA'): (115, 115), ('BI', 'BI'): (115, 115),
                            ('BR', 'SEA'): (220, 220), ('BR', 'BR'): (235, 165)}.items():
        first, second = early_dirs[direction], late_dirs[direction]
        actual = (int(first['car_max_gap_min']), int(second['car_max_gap_min']))
        assert actual == gaps, (direction, 'center authorization timing gaps', actual, gaps)
        delta_wait = int(second['wait_person_min']) - int(first['wait_person_min'])
        assert delta_wait == (-16825 if direction == ('BR', 'BR') else 0), (
            direction, 'center authorization timing waiting', delta_wait
        )

    signature_fields = ('hull', 'origin_berth', 'destination_berth', 'load_start', 'ready_after')
    no_call = ('', '', '', '', '')
    # The ledger lists differences from the all-advance, zero-extra reference.
    # Both skipped calls have explicit rows showing an empty trial signature.
    for minute, load, ready, sailing_trial in (
        ('3550', '3548', 3613, early),
        ('3690', '3688', 3753, late),
    ):
        ideal = ('BR1', 'BR', 'S2', load, str(ready))
        for trial in (early, late):
            anchor = (scenario, trial, minute, 'BR', 'BR')
            assert anchor in calls, (anchor, 'missing center authorization call anchor')
            row = calls[anchor]
            actual_ideal = tuple(row[f'ideal_{field}'] for field in signature_fields)
            actual_trial = tuple(row[f'trial_{field}'] for field in signature_fields)
            expected_trial = (*ideal[:-1], str(ready + 5)) if trial == sailing_trial else no_call
            assert (actual_ideal, actual_trial) == (ideal, expected_trial), (
                anchor, 'wrong center authorization call anchor', actual_ideal, actual_trial
            )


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
    calls_by_key = {(*key(x), x['minute'], x['route'], x['origin']): x for x in calls}
    assert len(calls) == len(calls_by_key)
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
    timing_rows = verify_authorization_timing(manifest, totals)
    verify_center_counterexample(totals, grouped, calls_by_key)
    if report:
        print(','.join(('trial', 'scenarios', *fields)))
        for row in report_rows:
            print(','.join(map(str, row)))
        print('earlier_authorization,later_authorization,pairs,wait_lower,wait_equal,wait_higher,'
              'misses_lower,misses_equal,misses_higher')
        for row in timing_rows:
            print(','.join(map(str, row)))
    return len(summary),len(directions),len(calls)


if __name__=='__main__':
    s,d,c = verify(report=True)
    print(f'Independent table checks passed: {s} trials, {d} directions, {c} unique changed sailing records')
