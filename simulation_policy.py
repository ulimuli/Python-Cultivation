"""World decision calendars; active journeys and feeding keep their own clocks.

Legacy fixtures and worlds without an explicit policy retain daily decisions.
New worlds opt into staggered household markets and weekly clan planning.
"""
from dataclasses import dataclass

from naming import stable_number
from simulation_schedule import MONTH_DAYS, YEAR_DAYS, WEEK_DAYS


@dataclass(frozen=True, slots=True)
class SimulationPolicy:
    name: str
    npc_planning_interval: int
    household_interval: int
    gu_emergence_interval: int
    survey_interval: int
    census_interval: int = YEAR_DAYS


DAILY = SimulationPolicy('daily', 1, 1, 1, 1)
CALENDAR = SimulationPolicy('calendar', WEEK_DAYS, WEEK_DAYS, MONTH_DAYS, MONTH_DAYS)
MONTHLY = SimulationPolicy('monthly', MONTH_DAYS, MONTH_DAYS, MONTH_DAYS, MONTH_DAYS)
POLICIES = {policy.name: policy for policy in (DAILY, CALENDAR,MONTHLY)}


def policy_for(owner=None):
    value = getattr(owner, 'simulation_policy', 'daily')
    if isinstance(value, SimulationPolicy):
        return value
    try:
        return POLICIES[value]
    except (KeyError, TypeError):
        raise ValueError('Unknown world simulation policy.') from None


def settlement_phase(seed, interval):
    if type(interval) is not int or interval < 1:
        raise ValueError('A simulation interval must be a positive integer.')
    return stable_number('settlement calendar:'+str(seed)) % interval


def next_due(day, seed, interval):
    """Strictly future due date, anchored to a stable settlement weekday."""
    phase = settlement_phase(seed, interval)
    return day + ((phase-day) % interval or interval)


def configure_market(market, policy):
    policy = POLICIES[policy] if isinstance(policy, str) else policy
    if not isinstance(policy, SimulationPolicy):
        raise ValueError('Unknown world simulation policy.')
    market.simulation_policy = policy.name
    market.household_interval = policy.household_interval
    if policy.name=='monthly':
        from payroll import initialize
        initialize(market)
        from monthly_prices import enable
        enable(market)


def configure_world(game, policy='calendar', *, bootstrap=True):
    """Attach one saved policy to the whole initialized world, never by distance."""
    policy = POLICIES[policy] if isinstance(policy, str) else policy
    if not isinstance(policy, SimulationPolicy):
        raise ValueError('Unknown world simulation policy.')
    game.simulation_policy = policy.name
    local = game.loc_sys
    checkpoint = getattr(local,'_world_build_checkpoint',lambda:None)
    for tribes in local.tiles_col.values():
        for tribe in tribes:
            checkpoint()
            market = tribe['market']
            configure_market(market, policy)
            initialize = getattr(market, 'configure_household_market', None)
            if initialize is not None and bootstrap:
                initialize(interval=policy.household_interval,day=market.last_day,bootstrap=bootstrap)
    teams = getattr(game, 'teams', None)
    configure = getattr(teams, 'configure_planning', None)
    if configure is not None:
        configure(reschedule=bootstrap)
    if policy.household_interval>1:
        import market_gu
        gu = game.gu
        for key in local.caravans.assignments:
            checkpoint()
            tribe = local.caravans._villages[key]
            market_gu.configure_calendar(gu,key,tribe,day=tribe['market'].last_day,bootstrap=bootstrap,
                                         emergence_interval=policy.gu_emergence_interval)
    local.caravans.reset_settlement_calendar()
