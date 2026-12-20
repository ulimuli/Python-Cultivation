"""Certified native intramonth intervals; external events keep their deadlines."""
import os

from economy import TribeMarket,_native
from population import VillagePopulation

_SUMMARY=VillagePopulation.summary


def enabled(game,market):
    return (getattr(game,'simulation_policy','daily')=='monthly' and
            os.environ.get('CULTIVATION_SETTLEMENT_SPANS')!='0' and
            callable(getattr(_native,'settlement_span',None)) and
            type(market) is TribeMarket and '_resident_economy' not in market.__dict__)


def boundary(game,key,tribe,after_day,end):
    """An unchanged workforce is required; meals/deaths are internal events."""
    market=tribe['market']
    if not enabled(game,market):return None
    import market_gu
    record=market_gu.ensure(game.gu,key,tribe,after_day)
    if 'pantry' not in record:return None
    end=min(end,record['next_emergence'],record['next_provision'])
    if end<=after_day:return None
    # The interval kernel proves the complete transaction before committing.
    # If a meal would change productive labor, the normal daily transaction
    # resolves that day and the coordinator tries a new interval afterward.
    return end


def advance(game,key,tribe,day,*,record=None):
    market=tribe['market'];pop=market.population
    if day<=market.last_day or not enabled(game,market):return False
    import market_gu
    if record is None:record=market_gu.ensure(game.gu,key,tribe,market.last_day)
    if 'pantry' not in record:return False
    if day%30==0 or day>=min(record['next_emergence'],record['next_provision']):return False
    indexed,_,order=market_gu.feeding_entries(game.gu)
    active=market_gu._active_shop_ids(record,order)
    scoped=getattr(pop,'_workforce_scope',False)
    if not scoped:
        pop._workforce_epoch=getattr(pop,'_workforce_epoch',0)+1
        pop._workforce_scope=True;pop._working_context_cache={}
    try:
        previous=market.last_day
        standard=type(pop) is VillagePopulation and 'summary' not in pop.__dict__ and VillagePopulation.summary is _SUMMARY
        residents=None if standard else pop.summary(pop.day+1)
        if os.environ.get('CULTIVATION_NATIVE_LABOR')=='1':
            result=_native.settlement_span(market,pop,residents,record,indexed,active,day,True)
        else:result=_native.settlement_span(market,pop,residents,record,indexed,active,day)
    finally:
        if not scoped:pop._workforce_scope=False;pop._working_context_cache={}
    if result is NotImplemented:return False
    market._span_days=getattr(market,'_span_days',0)+market.last_day-previous
    market._span_transactions=getattr(market,'_span_transactions',0)+1
    return True
