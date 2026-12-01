"""Q5 decision logic: accepts observations, not the simulated Case or future events."""
from dataclasses import dataclass
from collections import defaultdict
from functools import lru_cache

DAY_START, DAY_END = 360, 1320
DIRECTIONS = (('BI', 'SEA'), ('BI', 'BI'), ('BR', 'SEA'), ('BR', 'BR'))


def gaps(departures, missed_one=False):
    """Four separate 06:00–22:00 windows; endpoints are observation boundaries."""
    worst = 0
    for day in range(4):
        lo, hi = day * 1440 + DAY_START, day * 1440 + DAY_END
        inside = sorted(set(t for t in departures if lo < t < hi))
        times = [lo, *inside, hi]
        worst = max(worst, max(b-a for a, b in zip(times, times[1:])))
        if missed_one and inside:
            worst = max(worst, max(b-a for a, b in zip(times, times[2:])))
    return worst


@lru_cache(None)
def targets(slots, missed_one=True):
    """Team tolerance: at most the worst one-missed-call interval in the published grid."""
    return {r: max(gaps([t for t, rr, s, _, _ in slots if rr == r and s == origin], missed_one)
                   for origin in ('SEA', r)) for r in ('BI', 'BR')}


@dataclass(frozen=True)
class Hull:
    name: str
    home: str
    port: str  # arrival port for an already committed leg; cannot leave until ready
    ready: int
    released: bool


@dataclass(frozen=True)
class Observation:
    now: int
    dep: int
    route: str
    cars: int
    hulls: tuple
    last_car: tuple  # (route, origin, departure)
    closed_now: str | None
    locks: tuple     # committed berth reservations, including those later than now
    eta: int | None  # estimate published at incident onset; not clearance
    auxiliary: bool


@dataclass(frozen=True)
class Ruling:
    reason: str
    hull: str = ''
    back: int | None = None
    deadline: int | None = None


class Dispatcher:
    def __init__(self, slots, cross, turn, plan):
        self.slots = slots
        self.cross = cross
        self.plan = plan
        self.load = turn // 2
        self.unload = turn - self.load
        self.target = targets(slots)

    def allocate(self, snapshot, locks, r, origin, destination, t):
        """Conditional on current berth status persisting, never uses a future reopen time."""
        def pick(port, lo, hi):
            primary = port if port != 'SEA' else ('S1' if r == 'BR' else 'S3')
            options = (primary, 'S2') if snapshot.auxiliary and port == 'SEA' else (primary,)
            return next((p for p in options if p != snapshot.closed_now and
                         not any(a < hi and lo < b for a, b in locks[p])), None)
        at = t + self.cross[r]
        a, b = pick(origin, t-self.load, t), pick(destination, at, at+self.unload)
        if a and b:
            locks[a].append((t-self.load, t))
            locks[b].append((at, at+self.unload))
            return True
        return False

    @staticmethod
    def own_locks(snapshot):
        locks = defaultdict(list)
        for p, a, b in snapshot.locks:
            locks[p].append((a, b))
        return locks

    def project(self, snapshot, route, limit, hull_override=None, loan=()):
        """Isolated donor/recipient continuation; not a promise of future network feasibility."""
        ships = {h.name: (h.port, h.ready) for h in snapshot.hulls if h.home == route and h.released}
        if hull_override:
            name, when = hull_override
            ships[name] = ('SEA', when)
        locks = self.own_locks(snapshot)
        for r, s, d, t in loan:
            if not self.allocate(snapshot, locks, r, s, d, t):
                return None
        projected = {k: [] for k in ('SEA', route)}
        for i, (t, r, s, z, _) in enumerate(self.slots):
            if r != route or t-self.load < snapshot.now or t > limit:
                continue
            ready = [h for h, (pos, at) in ships.items() if pos == s and at <= t-self.load]
            if ready and self.allocate(snapshot, locks, r, s, z, t):
                h = min(ready, key=lambda n: (n != self.plan.get(i), ships[n][1], n))
                ships[h] = (z, t+self.cross[r]+self.unload)
                projected[s].append(t)
        return projected

    def decide(self, o):
        t, r = o.dep, o.route
        lo = t//1440*1440+DAY_START
        hi = t//1440*1440+DAY_END
        if not lo < t < hi:
            return Ruling('outside_daytime')
        last = {(rr, s): x for rr, s, x in o.last_car}
        deadline = max(lo, last.get((r, 'SEA'), lo)) + self.target[r]
        if deadline >= hi:
            return Ruling('day_end_within_target', deadline=deadline)
        if not o.cars:
            return Ruling('no_vehicle_queue', deadline=deadline)
        own = self.project(o, r, max(t, deadline))
        if own['SEA']:
            return Ruling('home_call_available' if t in own['SEA'] else 'home_call_before_deadline', deadline=deadline)
        if o.eta is not None and o.eta >= o.now and t < deadline:
            # Even a ready estimate is relevant only at a lawful, scheduled home departure.
            for call, rr, s, z, _ in self.slots:
                if t < call <= deadline and (rr, s) == (r, 'SEA') and o.eta <= call-self.load:
                    if (any(h.home == r and h.port == 'SEA' and not h.released and
                            h.ready <= call-self.load for h in o.hulls) and
                            self.allocate(o, self.own_locks(o), r, s, z, call)):
                        return Ruling('wait_for_estimated_home_call', deadline=deadline)
        donor = 'BR' if r == 'BI' else 'BI'
        ready = [h for h in o.hulls if h.home == donor and h.port == 'SEA' and h.released and h.ready <= o.now]
        if not ready:
            return Ruling('no_donor_at_hub', deadline=deadline)
        back_slots = [x for x, rr, s, _, _ in self.slots if rr == r and s == r and
                      t+self.cross[r]+self.unload <= x-self.load and x < hi]
        berth_pair_exists = False
        for back in back_slots:
            loan = ((r, 'SEA', r, t), (r, r, 'SEA', back))
            locks = self.own_locks(o)
            if not all(self.allocate(o, locks, *leg) for leg in loan):
                continue
            berth_pair_exists = True
            returned = back + self.cross[r] + self.unload
            limit = min(hi, returned+self.target[donor])
            normal = self.project(o, donor, limit)
            for h in sorted(ready, key=lambda item: (item.ready, item.name)):
                loaned = self.project(o, donor, limit, (h.name, returned), loan)
                # Preserve all projected donor calls, not just the largest-queue direction.
                if loaned is None or any(not set(normal[s]) <= set(loaned[s]) for s in normal):
                    continue
                if any(max(b-a for a, b in zip(times, times[1:])) > self.target[donor]
                       for s in loaned for times in [[max(lo,last.get((donor,s),lo)),
                           *[x for x in loaned[s] if lo < x < hi], limit]]):
                    continue
                return Ruling('loan_planned', h.name, back, deadline)
        return Ruling('donor_service_not_protected' if berth_pair_exists else 'no_feasible_round_trip', deadline=deadline)
