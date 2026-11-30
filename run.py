"""Build all central tables with frozen inputs. No network or optional packages needed."""
from model import *
from audit import reconcile,write
from dataclasses import asdict

def run():
    pool=[];summary=[]
    for shock in ('none','outage','closure','surge','all'):
        pool.append(('isolate_'+shock,Case(shock=shock)))
    for policy in ('fixed','lendBI','lendBR','adaptive'):
        for v in (0,1):
            for f in (0,1,2):pool.append((f'{policy}_V{v}P{f}',Case(policy=policy,standby=v,foot=f)))
    for k,vs in dict(mobilize=[2,8,12],closed=['S3','S2'],close_at=[4,16],repair_h=[12,30,36],demand=[.7,.85,1.15,1.3],turn=[8,10],aux=[True],foot_ok=[False],tide=[-2,2],early=[15,45],foot_ratio=[.65,1.35]).items():
        for value in vs:
            for p,v,f in [('fixed',0,0),('adaptive',0,0),('fixed',1,0),('fixed',0,2),('fixed',1,2)]:pool.append((f'{k}_{value}_{p}_V{v}P{f}',Case(**{k:value},policy=p,standby=v,foot=f)))
    for key,c in pool:
        o,legs,queues=simulate(c,True);summary.append(dict(case=key,**asdict(c),**o))
        if key in ('isolate_none','isolate_all','lendBI_V0P0','fixed_V0P2','adaptive_V0P0','fixed_V1P2'):
            write(R/f'results/{key}_legs.csv',['minute','route','origin','hull','status','persons','cars','origin_slip','destination_slip'],legs);write(R/f'results/{key}_queues.csv',['minute','SEA_to_BI','BI_to_SEA','SEA_to_BR','BR_to_SEA'],[x for x in queues if x[0]>=0]);
    with (R/'results/cases.csv').open('w',newline='',encoding='utf8') as f:
        w=csv.DictWriter(f,fieldnames=summary[0]);w.writeheader();w.writerows(summary)
    reconcile();return summary
if __name__=='__main__':
    import argparse
    a=argparse.ArgumentParser();a.add_argument('--local-fares',action='store_true',help='also process a separately supplied WSF extract');args=a.parse_args()
    print('quarter scenario cases',len(run()))
    from loans import build as loan_check
    loan_check()
    if args.local_fares:
        from evidence import run_evidence
        run_evidence()
        from decision import build;build()
        loan_check(True)
