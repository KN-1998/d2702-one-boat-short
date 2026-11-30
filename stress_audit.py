"""Audit a complete prefix of the long quarterly stress grid. Stream rows, reject partial groups."""
import argparse,csv,itertools
from collections import Counter,defaultdict
from sweep import POLICIES
from model import R
from audit import write

def summarize(source,out):
    counts=defaultdict(Counter);worst={};n=0
    with source.open() as f:
        for i,group in itertools.groupby(csv.DictReader(f),lambda x:int(x['case'])):
            rows=list(group);assert i==n and [(r['policy'],int(r['standby']),int(r['foot'])) for r in rows]==list(POLICIES),(i,'incomplete group');n+=1
            assert len({r['arrivals'] for r in rows})==1
            for row in rows:
                assert int(row['arrivals'])==sum(int(row[k]) for k in ('complete','waiting','in_transit'))
                k=row['policy'],row['standby'],row['foot'];c=counts[k];d=int(row['exposure_min'])-int(rows[0]['exposure_min']);gap=int(row['BR_max_day_gap'])-int(rows[0]['BR_max_day_gap']);c['better' if d<0 else 'worse' if d>0 else 'tie']+=1;c['gapworse']+=gap>0;c['conflict']+=d<0 and gap>0
                if k not in worst or d>worst[k][0]:worst[k]=(d,i)
    assert n>0
    write(out,['policy','standby','foot','environments','lower_exposure','equal_exposure','higher_exposure','longer_BR_gap','lower_exposure_but_longer_BR_gap','worst_delta_min','case_id'],[(*k,n,c['better'],c['tie'],c['worse'],c['gapworse'],c['conflict'],*worst[k]) for k,c in counts.items()]);return n
if __name__=='__main__':
    from pathlib import Path
    a=argparse.ArgumentParser();a.add_argument('source',type=Path);a.add_argument('out',type=Path);v=a.parse_args();print(summarize(v.source,v.out))
