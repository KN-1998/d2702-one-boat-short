"""Operator's conservative gate, not a forecast or an automatic purchase authority.
All minute fields are on the same incident clock. Prices are integer US cents.
A screen is issued for the exact package/time in the current incident snapshot.
"""
from dataclasses import dataclass
from enum import Enum

BUDGET = 120_000_000
PACKAGES = {'reserve':(1,0), 'one_foot':(0,1), 'two_foot':(0,2),
            'reserve_one_foot':(1,1), 'reserve_two_foot':(1,2)}


class Action(str, Enum):
    HOLD = 'hold_fixed_monitor'
    REQUEST = 'request_all_in_quote_and_technical_clearance'
    BLOCK = 'do_not_commit'
    REFER = 'eligible_for_human_authorization'


@dataclass(frozen=True)
class Snapshot:
    minute: int
    reference_id: str  # identifies queue, vessel, berth and repair information at this review
    car_service_at_risk: bool
    foot_backlog: bool
    restrictions_cleared: bool
    hulls_home_ready: bool


@dataclass(frozen=True)
class Screen:
    issued: int
    reference_id: str
    package: str
    ready: int
    signed_clearance: bool   # named hulls, crew, slips, crossings, loading and contract duration
    preserves_car_gaps: bool # all directions vs matched comparator, not just network maximum
    preserves_wait: bool     # all directions vs same currently available alternatives
    incremental_person_min: int
    addresses_vehicle_trigger: bool  # improves the actual triggering vehicle metric


@dataclass(frozen=True)
class Quote:
    package: str
    ready: int
    received: int
    valid_until: int
    all_in_cents: int


def gate(o, quote=None, screen=None, *, already_committed_cents=0, value_cents_per_hour=None):
    """Return (action, reason, cap in cents or None); no implicit fee/value/default spend.

    Intended for new procurement only, with at most one award from the menu; it
    does not extend or replace an existing charter. For incremental comparison
    use the added cost and a screen vs the feasible cheaper package, after that
    package passes its own gate incl. the total budget.
    """
    if type(already_committed_cents) is not int or not 0 <= already_committed_cents <= BUDGET:
        raise ValueError('Committed cents must be within the incident budget')
    if value_cents_per_hour is not None and (type(value_cents_per_hour) is not int or value_cents_per_hour <= 0):
        raise ValueError('Use an authorized positive integer value in cents per person hour')
    if not (o.car_service_at_risk or o.foot_backlog):
        return Action.HOLD, 'no_observed_service_trigger', None
    if quote is None:
        return Action.REQUEST, 'no_current_all_in_quote', None
    if (quote.package not in PACKAGES or not all(type(t) is int for t in (quote.ready,quote.received,quote.valid_until))
            or not quote.received <= o.minute <= min(quote.ready, quote.valid_until)
            or type(quote.all_in_cents) is not int or quote.all_in_cents < 0):
        return Action.BLOCK, 'invalid_expired_or_future_quote', None
    if o.car_service_at_risk and not PACKAGES[quote.package][0]:
        return Action.BLOCK, 'walk_on_only_cannot_remedy_vehicle_trigger', None
    if screen is None or (screen.issued, screen.reference_id, screen.package, screen.ready) != (
            o.minute, o.reference_id, quote.package, quote.ready):
        return Action.BLOCK, 'missing_current_matched_screen', None
    if not (screen.signed_clearance and screen.preserves_car_gaps and screen.preserves_wait
            and type(screen.incremental_person_min) is int and screen.incremental_person_min > 0):
        return Action.BLOCK, 'operating_or_service_constraint_failed', None
    if o.car_service_at_risk and not screen.addresses_vehicle_trigger:
        return Action.BLOCK, 'vehicle_trigger_not_improved', None
    if value_cents_per_hour is None:
        return Action.BLOCK, 'no_authorized_value', None
    cap = min(BUDGET-already_committed_cents, value_cents_per_hour*screen.incremental_person_min//60)
    if quote.all_in_cents > cap:
        return Action.BLOCK, 'over_incremental_cap', cap
    return Action.REFER, 'within_cap_not_an_automatic_award', cap


def recovery_action(o):
    if not (o.restrictions_cleared and o.hulls_home_ready):
        return 'keep_incident_roster'
    if o.car_service_at_risk or o.foot_backlog:
        return 'resume_feasible_roster_keep_queue_monitoring'
    return 'normal_roster_keep_monitoring_for_recurrence'
