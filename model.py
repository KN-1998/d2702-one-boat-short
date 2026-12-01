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
SURGE=('surge','surge_outage','surge_closure','all')
OUTAGE=('outage','surge_outage','all')
CLOSURE=('closure','surge_closure','all')
# July--September 2026: (vehicles incl driver, accompanying persons, walk-ons).
Q3={'BI':(457788,453700,813562),'BR':(136302,85060,224046)}
@dataclass(frozen=True)
class Case:
    profile:str='quarter' # or opening-week observed boarding profile
    return_scale:float=1.0 # unobserved return passenger classes: stress multiplier only
    historical_decks:bool=False
    shock:str='all' # none, outage, closure, surge, all
    policy:str='fixed' # fixed, lendBI (BR to BI), lendBR (BI to BR), adaptive, guarded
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

@dataclass(frozen=True)
class AlternateBerth:
    """S2 permit by modeled hull, known from confirmed_at; added minutes per S2 operation."""
    hulls: frozenset[str]
    confirmed_at: int
    extra_minutes: int

    def __post_init__(self):
        if type(self.confirmed_at) is not int or type(self.extra_minutes) is not int or self.extra_minutes < 0:
            raise ValueError('S2 confirmation must be a minute and extra time a nonnegative integer')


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
                k=c.demand*(1.3 if c.shock in SURGE and peak else 1)*share/92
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

def simulate(c=Case(),detail=False,*,policy_audit=None,repair_eta_min=2880,
             repair_updates=(),call_audit=False,alternate=None):
    if alternate is not None and (c.aux or c.policy != 'fixed' or c.standby or c.foot):
        raise ValueError('Hull-specific S2 is supported only in fixed fleet replay, without a charter or blanket S2')
    guarded=c.policy=='guarded'
    if guarded:
        from ferry_policy import Dispatcher, Observation, Hull
    def emit(tm,event,r='',origin='',hull='',**evidence):
        if policy_audit is not None:
            policy_audit['events'].append(dict(minute=tm,event=event,route=r,origin=origin,hull=hull,**evidence))
    if policy_audit is not None:
        policy_audit.update(events=[],legs=[],direction={},cohort={},connection={},loan_ready_min=None)
    observed_incident=False
    active_closure=None
    pending={}
    excursion=None
    loan_started=False
    actual_release=1440+60*c.repair_h
    updates = dict(repair_updates)
    if len(updates) != len(repair_updates) or any(
            type(t) is not int or not 1440 < t < min(actual_release, END)
            or (eta is not None and (type(eta) is not int or eta < t))
            for t,eta in updates.items()) or (updates and c.shock not in OUTAGE):
        raise ValueError('Repair updates require unique pre-release issue times and a nonpast ETA or withdrawal')
    published_eta = repair_eta_min
    if call_audit and policy_audit is None:
        raise ValueError('Call diagnostics require policy_audit')
    if call_audit:
        policy_audit['calls'] = []
    closure_start=2880+60*c.close_at
    closure_end=closure_start+480
    initial,plan=reference(5); boats={h:Boat(h,r,s,-2000) for h,(r,s) in initial.items()}
    if alternate is not None and not alternate.hulls <= initial.keys():
        raise ValueError('S2 permit references unknown hulls')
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
    review=defaultdict(list)
    load0=c.turn//2
    if guarded:
        dispatcher=Dispatcher(slots,CROSS,c.turn,plan=plan)
        for i,(t,r,s,_,_) in enumerate(slots):
            if t-load0>=1440 and s=='SEA':review[t-load0].append((i,t,r))
    extra_clock=set(review)|set(updates)
    if guarded or policy_audit is not None:
        if c.shock in OUTAGE:extra_clock.add(actual_release)
        if c.shock in CLOSURE:extra_clock.update((closure_start,closure_end))
    cohort=defaultdict(Counter); connection=Counter()
    def cohort_key(r,s,k): return r,s,'walk' if k=='walk' else 'vehicle_party'
    direction_joined=Counter();direction_completed=Counter();direction_transit=Counter();direction_wait=Counter()
    # Inferred crews are attached to boats; dispatch only at advertised slots (foot: daytime windows).
    q=defaultdict(deque); length=Counter(); locks=defaultdict(list); stats=Counter(); ledger=[]; boarded=Counter(); joined=Counter(); last={}; car_departures=defaultdict(list); departures=defaultdict(list); miss=Counter(); completed=Counter(); waits=Counter(); frozen={}; broken=set(); maxq=Counter(); logs=[]; outcomes=Counter()
    carcats=('one','two') if c.profile=='quarter' else tuple(sorted({k for batch in requests.values() for _,__,k,*___ in batch if k!='walk'}))
    def count(k):return 2 if k=='two' else int(k[3:]) if k.startswith('car') else 1
    def qty(r,s):return sum(length[r,s,k]*count(k) for k in (*carcats,'walk'))
    def dock(r,p,foot):return ('F-'+p) if foot else (p if p!='SEA' else ('S1' if r=='BR' else 'S3'))
    def free(p,a,b):
        return not any(x<b and a<y for x,y in locks[p]) and not (p==c.closed and c.shock in CLOSURE and a<2880+60*c.close_at+480 and 2880+60*c.close_at<b)
    def car_queue(r,s):return sum(length[r,s,k] for k in carcats)
    def record(k,n,r,s,a,sched,refi,dep,arr):
        # Warm-up cohort is accounted separately; all 96h cohort totals have the same denominator.
        if not 0<=a<END:return
        boarded[r,k]+=n
        if policy_audit is not None:
            (direction_completed if arr<=END else direction_transit)[r,s]+=count(k)*n
            direction_wait[r,s]+=(dep-a)*count(k)*n
            bucket=cohort[cohort_key(r,s,k)]
            state='completed' if arr<=END else 'in_transit'
            bucket[state+'_people']+=count(k)*n
            bucket[state+'_vehicles']+=n if k!='walk' else 0
            bucket['wait_person_min']+=(dep-a)*count(k)*n
        if detail and r=='BR' and k=='walk' and slots[refi][2]=='SEA':
            # Conditional exposure if these riders needed Port Orchard, not an invented OD share.
            from bisect import bisect_left
            con=onward();j=bisect_left(con,(sched+CROSS[r]+c.transfer,-1));actual=bisect_left(con,(arr+c.transfer,-1))
            if j<len(con):
                stats['onward_tested']+=n
                connection['tested_boarded']+=n
                if arr+c.transfer>con[j][0]:
                    stats['onward_missed']+=n
                    connection['missed_boarded']+=n
                if actual<len(con) and con[actual][1]<=END:stats['onward_reachable']+=n

        if arr<=END:
            completed[r,k]+=n;waits[r,k]+=(dep-a)*n;outcomes[r,k,dep-a]+=n
            if dep>sched:miss[r,k]+=n
        else:stats['in_transit']+=count(k)*n;stats['transit_wait']+=(dep-a)*count(k)*n
    for t in sorted(set(actions)|set(requests)|extra_clock|{0,1440,2880,END}):
        if t>END:break
        # Warm up vessels only. Explicit empty queue at time zero, no hidden initial passengers.
        if t==1440 and c.shock in OUTAGE:
            for r in ('BI','BR'):
                relevant=[b for b in boats.values() if b.typ=='base' and b.home==r]; b=min(relevant,key=lambda b:(b.ready>t,b.ready,b.name));broken.add(b.name)
            observed_incident=True
            for name in sorted(broken):emit(t,'outage_known',boats[name].home,boats[name].port,name,estimate_release=repair_eta_min)
        if t in updates:
            published_eta = updates[t]
            emit(t,'repair_estimate_updated',estimate_release=published_eta)
        if t==actual_release and broken:
            for name in sorted(broken):emit(t,'release_confirmed',boats[name].home,boats[name].port,name)
        if c.shock in CLOSURE and t==closure_start:
            observed_incident=True;active_closure=c.closed;emit(t,'closure_confirmed',berth=c.closed)
        if c.shock in CLOSURE and t==closure_end:
            active_closure=None;emit(t,'reopening_confirmed',berth=c.closed)
        if guarded and excursion is not None and excursion[2]=='sailing_home' and boats[excursion[0]].ready<=t:
            name,r,_,_=excursion
            ready_at=boats[name].ready
            emit(ready_at,'loan_home_ready',r,'SEA',name)
            if policy_audit is not None:policy_audit['loan_ready_min']=ready_at
            excursion=None
        for r,s,k,n,st,idx in requests.get(t,()) if t>=0 else ():
            q[r,s,k].append([t,n,st,idx]);length[r,s,k]+=n;joined[r,k]+=n
            if policy_audit is not None:
                direction_joined[r,s]+=count(k)*n
                bucket=cohort[cohort_key(r,s,k)]
                bucket['arrived_people']+=count(k)*n
                bucket['arrived_vehicles']+=n if k!='walk' else 0
        for r,s in (('BI','BI'),('BI','SEA'),('BR','BR'),('BR','SEA')):maxq[r,s]=max(maxq[r,s],qty(r,s))
        if guarded and observed_incident and not loan_started:
            for idx,dep,r in review.get(t,()):
                if pending or excursion is not None:
                    emit(t,'review',r,'SEA',departure=dep,reason='other_loan_pending')
                    continue
                o=Observation(t,dep,r,car_queue(r,'SEA'),
                    tuple(Hull(b.name,b.home,b.port,b.ready,b.name not in broken or t>=actual_release)
                          for b in boats.values() if b.typ=='base'),
                    tuple((rr,s,ts[-1]) for (rr,s),ts in sorted(car_departures.items()) if ts),
                    active_closure,tuple((p,a,b) for p,intervals in sorted(locks.items()) for a,b in intervals if b>t),
                    published_eta if broken and t<actual_release else None,c.aux)
                ruling=dispatcher.decide(o)
                emit(t,'review',r,'SEA',ruling.hull,departure=dep,reason=ruling.reason,
                     vehicle_queue=o.cars,deadline=ruling.deadline,estimate_release=o.eta,
                     berth=o.closed_now,planned_return=ruling.back,
                     hull_state=';'.join(f'{h.name}:{h.port}:{h.ready}:{int(h.released)}' for h in o.hulls),
                     last_car=';'.join(f'{rr}:{s}:{last}' for rr,s,last in o.last_car),
                     berth_bookings=';'.join(f'{p}:{a}:{b}' for p,a,b in o.locks))
                if ruling.hull:pending[idx]=ruling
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
                    elif guarded:
                        if b.name in {p.hull for key,p in pending.items() if key!=idx}:continue
                        if idx in pending and b.name==pending[idx].hull:pass
                        elif excursion is not None and b.name==excursion[0]:
                            _,loan_route,stage,earliest=excursion
                            if not (stage=='away' and r==loan_route and s==r and t>=earliest):continue
                        elif b.home!=r:continue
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
                            if guard and qty(other,'SEA')>c.lend_ratio*own:
                                target=other
                                if other==r and s=='SEA' and b.ready<=t-load:
                                    emit(t,'legacy_trigger',r,s,b.name,own_people=own,recipient_people=qty(other,'SEA'))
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
            def choose(p,start,end):
                return p if free(p,start,end) else ('S2' if c.aux and p in ('S1','S3') and free('S2',start,end) else None)
            def available(h,load_start,ready_after):
                return (h.port==s and h.ready<=load_start and h.active<=load_start and ready_after<=h.end
                        and not (h.name in broken and load_start<actual_release))
            ready=bnd+unload
            p1,p2=choose(orig,a,t),choose(dest,bnd,ready)
            ordinary=[h for h in candidates if available(h,a,ready)]
            viable=ordinary
            operations={}
            if alternate is not None:
                extra=alternate.extra_minutes
                for h in ordinary:
                    # Primary preferred; at most one of the ports is Seattle. A permit arriving
                    # after loading begins cannot rescue this booked sailing, even for inbound S2.
                    start,end=a,ready
                    op,dp=p1,p2
                    if h.name in alternate.hulls:
                        if not op and orig in ('S1','S3') and free('S2',a-extra,t):
                            op,start='S2',a-extra
                        if not dp and dest in ('S1','S3') and free('S2',bnd,ready+extra):
                            dp,end='S2',ready+extra
                    if op and dp and available(h,start,end) and (
                            'S2' not in (op,dp) or alternate.confirmed_at<=start):
                        operations[h.name]=(op,dp,start,end)
                viable=[h for h in ordinary if h.name in operations]
            berth_ok=bool(p1 and p2) if alternate is None or not viable else True
            ruling=pending.pop(idx,None) if guarded else None
            call = None
            if call_audit and not foot and 0<=t<END:
                # Ex-post feasibility of this booked-time replay, not dispatcher information.
                call = dict(minute=t,route=r,origin=s,destination=z,load_start=a,
                            origin_primary=orig,destination_primary=dest,
                            origin_berth=p1,destination_berth=p2,selected_hull='',
                            viable_hulls=';'.join(b.name for b in viable),
                            hull_block=int(not ordinary),berth_block=int(not berth_ok))
                policy_audit['calls'].append(call)
            returning=guarded and not foot and excursion is not None and excursion[2]=='away' and r==excursion[1] and s==r and t>=excursion[3]
            if not (viable and berth_ok):
                if ruling:emit(t,'loan_cancelled',r,s,ruling.hull,reason='no_hull' if not viable else 'berth_changed')
                if returning:emit(t,'return_blocked',r,s,excursion[0],reason='no_hull' if not viable else 'berth_changed')
                if t>=0 and not foot:stats['skip_'+r]+=1
                if detail and t>=0:logs.append((t,r,s,'','no_hull' if not viable else 'berth',0,0,'',''))
                continue
            if returning and any(b.name==excursion[0] for b in viable):
                boat=boats[excursion[0]]
            else:
                boat=min(viable,key=lambda b:(ruling is not None and b.name==ruling.hull,
                                              b.typ=='reserve',b.name!=plan.get(idx),b.ready,b.name))
            if alternate is not None:
                p1,p2,a,ready=operations[boat.name]
                unload=ready-bnd
            if call is not None:
                call.update(selected_hull=boat.name,origin_berth=p1,destination_berth=p2,load_start=a)
                if alternate is not None:
                    call['ready_after']=ready
            if ruling:
                if boat.name==ruling.hull:
                    excursion=(boat.name,r,'away',ruling.back);loan_started=True
                    emit(t,'loan_departed',r,s,boat.name,planned_return=ruling.back)
                else:emit(t,'loan_cancelled',r,s,ruling.hull,reason='ordinary_hull_available')
            elif returning and boat.name==excursion[0]:
                excursion=(boat.name,r,'sailing_home',t)
                emit(t,'loan_return_departed',r,s,boat.name,home_ready_min=bnd+unload)
            elif not guarded and boat.typ=='base' and boat.home!=r:
                emit(t,'cross_departure',r,s,boat.name,donor=boat.home)
            if policy_audit is not None and t>=0:
                before=(qty(r,s),car_queue(r,s),boat.port,boat.ready,*capacity(boat,c),
                        tuple(f'{p}:{x}:{y}' for p,lo,hi in ((p1,a,t),(p2,bnd,bnd+unload))
                              for x,y in locks[p] if x<hi+10 and y>lo-10))
            if c.policy in ('onceBI','onceBR') and boat.typ=='base' and boat.home!=r and s=='SEA':rescue_used=True
            boat.port=z;boat.ready=bnd+unload
            locks[p1].append((a,t));locks[p2].append((bnd,bnd+unload));seats,cars=capacity(boat,c);filled=used=0
            # FIFO within deck classes; ties use arrival + original sailing then group size. Walking queue independent.
            loaded_cars_people=0
            for cats in (carcats,('walk',)):
                while seats:
                    v=[(q[r,s,k][0][0],q[r,s,k][0][3],k) for k in cats if q[r,s,k]]
                    if not v:break
                    _,__,k=min(v);item=q[r,s,k][0];need=count(k);n=min(item[1],seats//need,cars if k!='walk' else item[1]);
                    if n<=0 or item[0]+(c.transfer if foot else 0)>t-load:break
                    record(k,n,r,s,item[0],item[2],item[3],t,bnd);seats-=n*need;filled+=n*need
                    if k!='walk':cars-=n;used+=n;loaded_cars_people+=n*need
                    item[1]-=n;length[r,s,k]-=n
                    if not item[1]:q[r,s,k].popleft()
            if t>=0:
                if policy_audit is not None:
                    prev_p,prev_c,prev_pos,prev_ready,seat_limit,deck_limit,other_locks=before
                    policy_audit['legs'].append(dict(minute=t,route=r,origin=s,destination=z,hull=boat.name,
                        previous_port=prev_pos,previous_ready=prev_ready,load_start=a,unload_start=bnd,
                        ready_after=boat.ready,origin_berth=p1,destination_berth=p2,capacity_people=seat_limit,
                        capacity_cars=deck_limit,before_people=prev_p,before_cars=prev_c,
                        boarded_people=filled,boarded_cars=used,boarded_vehicle_people=loaded_cars_people,
                        boarded_walk_people=filled-loaded_cars_people,after_people=qty(r,s),after_cars=car_queue(r,s),
                        nearby_bookings=';'.join(other_locks)))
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
    if policy_audit is not None:
        from ferry_policy import DIRECTIONS,gaps
        for r,s in DIRECTIONS:
            remaining=qty(r,s)
            assert direction_joined[r,s]==direction_completed[r,s]+direction_transit[r,s]+remaining
            exposure=direction_wait[r,s]+sum(count(k)*(END-at)*n for k in (*carcats,'walk') for at,n,*_ in q[r,s,k])
            policy_audit['direction'][r,s]=dict(arrivals=direction_joined[r,s],completed=direction_completed[r,s],
                in_transit=direction_transit[r,s],waiting=remaining,wait_person_min=exposure,
                passenger_max_gap_min=gaps(departures[r,s]),car_max_gap_min=gaps(car_departures[r,s]))
        for r,s in DIRECTIONS:
            for mode,ks in (('walk',('walk',)),('vehicle_party',carcats)):
                bucket=cohort[r,s,mode]
                bucket['waiting_people']=sum(count(k)*length[r,s,k] for k in ks)
                bucket['waiting_vehicles']=sum(length[r,s,k] for k in ks) if mode=='vehicle_party' else 0
                bucket['wait_person_min']+=sum(count(k)*(END-at)*n for k in ks for at,n,*_ in q[r,s,k])
                fields=('arrived_people','arrived_vehicles','completed_people','completed_vehicles',
                        'in_transit_people','in_transit_vehicles','waiting_people','waiting_vehicles','wait_person_min')
                policy_audit['cohort'][r,s,mode]={f:bucket[f] for f in fields}
        assert sum(d['wait_person_min'] for d in policy_audit['direction'].values())==out['exposure_min']
        policy_audit['events'].sort(key=lambda row:row['minute'])
    if detail:
        # Include still-waiting eligible groups in the denominator and missed count.
        from bisect import bisect_left
        con=onward()
        for _,n,st,i in q['BR','SEA','walk']:
            if bisect_left(con,(st+CROSS['BR']+c.transfer,-1))<len(con):
                stats['onward_tested']+=n;stats['onward_missed']+=n
                connection['tested_waiting']+=n
        if policy_audit is not None:
            policy_audit['connection']={key:connection[key] for key in ('tested_boarded','tested_waiting','missed_boarded')}
        for k in ('onward_tested','onward_missed','onward_reachable'):out[k]=stats[k]
        return out,logs,ledger
    return out
