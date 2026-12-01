"""Independently reconcile published Q5 access tables; no simulator import."""
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path


RESULTS = Path(__file__).resolve().parents[1]/'results'


def rows(suffix):
    with (RESULTS/f'q5_access_{suffix}.csv').open(newline='',encoding='utf-8') as f:
        return list(csv.DictReader(f))


def key(row):
    return row['scenario'],row['trial']


def verify():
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
        grouped[key(x)].append(x)
    hits, censored = Counter(), Counter()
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
        assert sum(not int(v['car_target_met']) for v in vals)==int(x['directions_target_missed'])
        assert sum(not v['queue_recovery_minute'] for v in vals)==int(x['directions_recovery_censored'])
        hits[k[1]]+=int(x['directions_target_missed']=='0')
        censored[k[1]]+=int(x['directions_recovery_censored'])
    assert [hits[k] for k in ('none','all_advance_0m','all_advance_5m','all_advance_10m','all_hour_late_0m')]==[0,8,5,2,4]
    assert censored['all_advance_0m']==8
    assert len(calls)==len({(*key(x),x['minute'],x['route'],x['origin']) for x in calls})
    for x in calls:
        a = manifest[key(x)]
        assert x['input_sha256']==a['input_sha256']
        if x['trial_hull'] and 'S2' in (x['trial_origin_berth'],x['trial_destination_berth']):
            assert x['trial_hull'] in a['permitted_hulls'].split(';')
            assert int(x['trial_load_start'])>=int(a['confirmation_at_min'])
    return len(summary),len(directions),len(calls)


if __name__=='__main__':
    s,d,c = verify()
    print(f'Independent table checks passed: {s} trials, {d} directions, {c} unique changed sailing records')
