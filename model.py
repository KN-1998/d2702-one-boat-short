"""D2702 finite-horizon timetable replay. Standard-library only; all times are local minutes."""
from __future__ import annotations
from dataclasses import dataclass,replace
from collections import defaultdict,deque,Counter
from functools import lru_cache
from profiles import profile, groups as party_sizes
from pathlib import Path
import csv,math
R=Path(__file__).resolve().parent
END=5760
CROSS={'BI':35,'BR':60}
# July--September 2026: (vehicles incl driver, accompanying persons, walk-ons).
Q3={'BI':(457788,453700,813562),'BR':(136302,85060,224046)}
@dataclass(frozen=True)
class Case:
    profile:str='quarter' # or opening-week observed boarding profile
    return_scale:float=1.0 # unobserved return passenger classes: stress multiplier only
    historical_decks:bool=False
    shock:str='all' # none, outage, closure, surge, all
    policy:str='fixed' # fixed, lendBI (BR to BI), lendBR (BI to BR), adaptive
    loan_minute:int=1800 # earliest permitted departure for a single rescue round trip
    standby:int=0
    foot:int=0
    demand:float=1.0
    repair_h:int=24
    close_at:int=12
    early:int=30
    mobilize:int=4
    foot_ok:bool=True
    aux:bool=False
    slope:float=.22
    turn:int=5
    closed:str='S1'
    carcap:int=144
    foot_ratio:float=1.0
    tide:int=0 # shift peaks in hours only; no tide physics
    transfer:int=10 # minutes between foot landing and line-up point
    lend_ratio:float=1.5
    floor_gap:int=150 # max age at hub before donor is protected

@dataclass
class Boat:
    name:str; home:str; port:str; ready:int; typ:str='base'; end:int=100000
    active:int=-100000

def capacity(boat,c):
    if boat.typ=='foot': return 118,0
    return 1500,(202 if c.historical_decks and boat.home=='BI' and boat.typ=='base' else c.carcap)

@lru_cache(None)
def timetable():
    rows=[]
    with (R/'data/summer.csv').open() as f:
        table=list(csv.DictReader(f))
    for d in range(-2,4):
        for row in table:
            m=int(row['minute']);t=d*1440+m+(1440 if m<180 else 0)
            if int(row['service_weekday'])==(2+d)%7 and -1440<=t<END:
                r=row['route'];s=row['origin'];rows.append((t,r,s,r if s=='SEA' else 'SEA',row['vehicle_grade']))
    return tuple(sorted(rows))

@lru_cache(None)
def reference(turn):
    hulls={}; initial={}; plan={}
    for i,(t,r,s,z,g) in enumerate(timetable()):
        eligible=[h for h,(home,at,ready) in hulls.items() if home==r and at==s and ready<=t-turn//2]
        if eligible: h=min(eligible,key=lambda n:(hulls[n][2],n))
        else:
            h=r+str(1+sum(x==r for x,_,__ in hulls.values()));initial[h]=(r,s)
        hulls[h]=(r,z,t+CROSS[r]+turn-turn//2);plan[i]=h
    return initial,plan

@lru_cache(maxsize=256)
def arrivals(c):
    # Daily volume anchor, not observed trip demand. Allocation over scheduled civil-day slots.
    groups=defaultdict(list)
    for i,(t,r,s,z,g) in enumerate(timetable()):groups[t//1440,r].append((i,t,s,g))
    events=defaultdict(list)
    for (d,r),slots in groups.items():
        car,extra,foot=Q3[r];weights=[1+c.slope*('UF','SF','OF','LF').index(g) for _,__,___,g in slots];norm=sum(weights)
        for (i,t,s,g),w in zip(slots,weights):
            # No measured walk-on peak weights; distribute equally. Carry drivers and companions together.
            for lead,share in ((c.early,.4),(5,.6)):
                a=max(d*1440,t-lead);mid=a%1440-c.tide*60
                peak=d==2 and ((s=='SEA' and 14*60<=mid<17*60+30) or (s=='BR' and 5*60+30<=mid<6*60+20))
                k=c.demand*(1.3 if c.shock in ('surge','all') and peak else 1)*share/92
                nc=round(k*car*w/norm);twos=min(nc,round(k*extra*w/norm));walk=round(k*foot*c.foot_ratio/len(slots))
                vg={'one':nc-twos,'two':twos}
                if c.profile in ('opening','fare_proxy'):
                    (cv,px,fw),_=profile(t,r,s); scale=k*92
                    if c.profile=='fare_proxy' and s!='SEA':
                        # Fare fields do not observe return foot traffic. Use the earlier quarter
                        # scenario for those classes only, NOT a fit or an observation.
                        px=extra*w/(92*norm)*c.return_scale; fw=foot/(92*len(slots))*c.return_scale
                    cv=round(cv*scale);px=round(px*scale) if cv else 0
                    vg={f'car{size}':n for size,n in party_sizes(cv,px).items()};walk=round(fw*scale*c.foot_ratio)
                for cat,n in (*vg.items(),('walk',walk)):
                    if n: events[a].append((r,s,cat,n,t,i))
    return events

@lru_cache(None)
def onward():
    with (R/'data/connection.csv').open() as f:rows=list(csv.DictReader(f))
    return sorted((1440*d+int(x['depart_BR']),1440*d+int(x['arrive_PO'])) for d in range(4) for x in rows if x['day_type']==('saturday' if d==3 else 'weekday'))

def simulate(c=Case(),detail=False):
    initial,plan=reference(5); boats={h:Boat(h,r,s,-2000) for h,(r,s) in initial.items()}
    slots=timetable(); requests=arrivals(c); actions=defaultdict(list)
    for i,row in enumerate(slots):actions[row[0]].append((i,*row[1:]))
    if c.standby:boats['reserve']=Boat('reserve','BI','SEA',1440+c.mobilize*60,'reserve',1440+(c.mobilize+48)*60,1440+c.mobilize*60)
    rescue_used=False
    for j in range(c.foot):
        # Separate foot landings; conditional charter permission at BR only; auditable hourly slots.
        h=f'foot{j+1}';start=1440+c.mobilize*60; end=start+36*60
        boats[h]=Boat(h,'BR','SEA' if j==0 else 'BR',start,'foot',end,start)
        if c.foot_ok:
            for t in range(start+10,end,60):
                if 5<=t%1440//60<23:
                    actions[t].append((-1,'BR','*',h,''))
    # Inferred crews are attached to boats; dispatch only at advertised slots (foot: daytime windows).
    q=defaultdict(deque); length=Counter(); locks=defaultdict(list); stats=Counter(); ledger=[]; boarded=Counter(); joined=Counter(); last={}; car_departures=defaultdict(list); departures=defaultdict(list); miss=Counter(); completed=Counter(); waits=Counter(); frozen={}; broken=set(); maxq=Counter(); logs=[]; outcomes=Counter()
    carcats=('one','two') if c.profile=='quarter' else tuple(sorted({k for batch in requests.values() for _,__,k,*___ in batch if k!='walk'}))
    def count(k):return 2 if k=='two' else int(k[3:]) if k.startswith('car') else 1
    def qty(r,s):return sum(length[r,s,k]*count(k) for k in (*carcats,'walk'))
    def dock(r,p,foot):return ('F-'+p) if foot else (p if p!='SEA' else ('S1' if r=='BR' else 'S3'))
    def free(p,a,b):
        return not any(x<b and a<y for x,y in locks[p]) and not (p==c.closed and c.shock in ('all','closure') and a<2880+60*c.close_at+480 and 2880+60*c.close_at<b)
    def record(k,n,r,tm,a,sched,refi,dep,arr):
        # Warm-up cohort is accounted separately; all 96h cohort totals have the same denominator.
        if not 0<=a<END:return
        boarded[r,k]+=n
        if detail and r=='BR' and k=='walk' and slots[refi][2]=='SEA':
            # Conditional exposure if these riders needed Port Orchard, not an invented OD share.
            from bisect import bisect_left
            con=onward();j=bisect_left(con,(sched+CROSS[r]+c.transfer,-1));actual=bisect_left(con,(arr+c.transfer,-1))
            if j<len(con):
                stats['onward_tested']+=n
                if arr+c.transfer>con[j][0]:stats['onward_missed']+=n
                if actual<len(con) and con[actual][1]<=END:stats['onward_reachable']+=n

        if arr<=END:
            completed[r,k]+=n;waits[r,k]+=(dep-a)*n;outcomes[r,k,dep-a]+=n
            if dep>sched:miss[r,k]+=n
        else:stats['in_transit']+=count(k)*n;stats['transit_wait']+=(dep-a)*count(k)*n
    for t in sorted(set(actions)|set(requests)|{0,1440,2880,END}):
        if t>END:break
        # Warm up vessels only. Explicit empty queue at time zero, no hidden initial passengers.
        if t==1440 and c.shock in ('all','outage'):
            for r in ('BI','BR'):
                relevant=[b for b in boats.values() if b.typ=='base' and b.home==r]; b=min(relevant,key=lambda b:(b.ready>t,b.ready,b.name));broken.add(b.name)
        for r,s,k,n,st,idx in requests.get(t,()) if t>=0 else ():
            q[r,s,k].append([t,n,st,idx]);length[r,s,k]+=n;joined[r,k]+=n
        for r,s in (('BI','BI'),('BI','SEA'),('BR','BR'),('BR','SEA')):maxq[r,s]=max(maxq[r,s],qty(r,s))
        for idx,r,s,z,grade in actions.get(t,()):
            foot=idx==-1
            if foot:h=z;s=boats[h].port;z=r if s=='SEA' else 'SEA'
            T=30 if foot else CROSS[r];load=c.turn//2;unload=c.turn-load
            if foot: candidates=[boats[h]]
            else:
                candidates=[]
                for b in boats.values():
                    if b.typ=='foot':continue
                    if b.typ=='reserve':
                        if t<b.active:continue
                    elif t<1440 or c.policy=='fixed' or c.shock=='none':
                        if b.home!=r:continue
                    else:
                        target=b.home
                        # Lend only one designated survivor. Depart the common hub carrying travelers.
                        donor='BR' if c.policy=='lendBI' else 'BI'
                        eligible=sorted(x.name for x in boats.values() if x.home==b.home and x.typ=='base' and x.name not in broken)
                        loan=bool(eligible and b.name==eligible[0] and 1440<=t<2880)
                        if c.policy.startswith('lend') and loan and b.home==donor:target='BI' if donor=='BR' else 'BR'
                        if c.policy=='adaptive' and eligible and b.name==eligible[0] and b.port=='SEA' and (any(x.name in broken and t<1440+60*c.repair_h for x in boats.values()) or qty('BI','SEA')>c.carcap*2 or qty('BR','SEA')>c.carcap*2):
                            other='BR' if b.home=='BI' else 'BI'; own=max(1,qty(b.home,'SEA'))
                            # Observed last departure, current queues and release signal only.
                            guard=(t-last.get((b.home,'SEA'),-9999)<c.floor_gap)
                            if guard and qty(other,'SEA')>c.lend_ratio*own:target=other
                        if c.policy in ('onceBI','onceBR'):
                            recipient=c.policy[-2:];donor='BR' if recipient=='BI' else 'BI'
                            # Keep home calls eligible until an actual occupied rescue departs;
                            # after the single rescue the boat must return via the same corridor.
                            if b.home==donor and b.port=='SEA' and r==recipient and not rescue_used and c.loan_minute<=t<min(2880,c.loan_minute+180) and qty(r,'SEA'):
                                target=r
                        # If still at an outstation, return physically before reassignment.
                        if b.port!='SEA':target=b.port
                        if target!=r:continue
                    candidates.append(b)
            orig,dest=dock(r,s,foot),dock(r,z,foot);a,bnd=t-load,t+T
            def choose(p,a,b):return p if free(p,a,b) else ('S2' if c.aux and p in ('S1','S3') and free('S2',a,b) else None)
            p1,p2=choose(orig,a,t),choose(dest,bnd,bnd+unload)
            viable=[b for b in candidates if b.port==s and b.ready<=a and b.active<=a and bnd+unload<=b.end and not(b.name in broken and 1440<=t<1440+60*c.repair_h)]
            if not (viable and p1 and p2):
                if t>=0 and not foot:stats['skip_'+r]+=1
                if detail and t>=0:logs.append((t,r,s,'','no_hull' if not viable else 'berth',0,0,'',''))
                continue
            boat=min(viable,key=lambda b:(b.typ=='reserve',b.name!=plan.get(idx),b.ready,b.name))
            if c.policy in ('onceBI','onceBR') and boat.typ=='base' and boat.home!=r and s=='SEA':rescue_used=True
            boat.port=z;boat.ready=bnd+unload
            locks[p1].append((a,t));locks[p2].append((bnd,bnd+unload));seats,cars=capacity(boat,c);filled=used=0
            # FIFO within deck classes; ties use arrival + original sailing then group size. Walking queue independent.
            for cats in (carcats,('walk',)):
                while seats:
                    v=[(q[r,s,k][0][0],q[r,s,k][0][3],k) for k in cats if q[r,s,k]]
                    if not v:break
                    _,__,k=min(v);item=q[r,s,k][0];need=count(k);n=min(item[1],seats//need,cars if k!='walk' else item[1]);
                    if n<=0 or item[0]+(c.transfer if foot else 0)>t-load:break
                    record(k,n,r,t,item[0],item[2],item[3],t,bnd);seats-=n*need;filled+=n*need
                    if k!='walk':cars-=n;used+=n
                    item[1]-=n;length[r,s,k]-=n
                    if not item[1]:q[r,s,k].popleft()
            if t>=0:
                last[r,s]=t;departures[r,s].append(t)
                if not foot:car_departures[r,s].append(t)
                stats['legs_'+r]+=1
                if detail:logs.append((t,r,s,boat.name,'sailed',filled,used,p1,p2))
        if detail:ledger.append((t,*(qty(r,s) for r,s in (('BI','SEA'),('BI','BI'),('BR','SEA'),('BR','BR')))))
    n=sum(n*count(k) for (_,k),n in joined.items());served=sum(n*count(k) for (_,k),n in completed.items()); waiting=sum(n*count(k) for (_,__,k),n in length.items());assert n==served+waiting+stats['in_transit']
    out=dict(arrivals=n,complete=served,waiting=waiting,in_transit=stats['in_transit'],late_board_people=sum(count(k)*n for (_,k),n in miss.items()),person_wait_min=sum(count(k)*n for (_,k),n in waits.items()),peak_queue=max(maxq.values()),scheduled=sum(0<=s[0]<END for s in slots),sailed=sum(stats['legs_'+r] for r in CROSS),broken=','.join(sorted(broken)))
    for r in CROSS:
        for cat,ks in [('walk',['walk']),('vehicles',carcats)]:
            out[f'{r}_{cat}_arrivals']=sum(joined[r,k] for k in ks);out[f'{r}_{cat}_complete']=sum(completed[r,k] for k in ks)
    # Censored total wait from entry to boarding (or horizon), including incomplete journeys.
    out['exposure_min']=sum(count(k)*n for (_,k),n in waits.items())+sum(count(k)*(END-a)*n for (_,__,k),queue in q.items() for a,n,*_ in queue)
    # Include waiting of those boarded just before cutoff, but still at sea.
    out['exposure_min']+=stats['transit_wait']
    for r in CROSS:
        for label,dep in [('max_day_gap',departures),('car_max_day_gap',car_departures)]:
            gaps=[]
            for direction in ('SEA',r):
                for day in range(4):
                    lo=(24*day+6)*60;hi=lo+16*60
                    times=[lo]+[x for x in dep[r,direction] if lo<x<hi]+[hi]
                    gaps.extend(y-x for x,y in zip(times,times[1:]))
            out[r+'_'+label]=max(gaps)
    if detail:
        # Include still-waiting eligible groups in the denominator and missed count.
        from bisect import bisect_left
        con=onward()
        for _,n,st,i in q['BR','SEA','walk']:
            if bisect_left(con,(st+CROSS['BR']+c.transfer,-1))<len(con):stats['onward_tested']+=n;stats['onward_missed']+=n
        for k in ('onward_tested','onward_missed','onward_reachable'):out[k]=stats[k]
        return out,logs,ledger
    return out
