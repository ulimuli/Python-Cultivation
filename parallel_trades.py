"""Conflict-ordered caravan proposals with deterministic shipment publication.

Each wave owns disjoint source, destination and regional-demand dependencies.
Temporary IDs let later waves see incoming cargo/occupied guards, then original
route order assigns the same final IDs before any departure or NPC council.
"""
import os

from simulation_schedule import FORTNIGHT_DAYS


def enabled(network):
    from hub_trade import HubTrade
    return (getattr(network.local.game,'simulation_policy',None)=='monthly' and
            os.environ.get('CULTIVATION_TRADE_BATCHES')!='0' and
            getattr(network._dispatch_hub,'__func__',None) is HubTrade._dispatch_hub)


def waves(network,keys):
    last={};result=[]
    for index,key in enumerate(keys):
        route=network.routes[key];dependencies=network.trade_dependencies((route['a'],route['b']))
        phase=max((last.get(village,-1) for village in dependencies),default=-1)+1
        while len(result)<=phase:result.append([])
        result[phase].append((index,key))
        for village in dependencies:last[village]=phase
    return result


def _proposals(network,rows):
    return [(index,key,network._dispatch_hub(network.routes[key],defer_publish=True)) for index,key in rows]


def dispatch_steps(network,keys,event):
    workers=network.settlement_calendar().workers;pending=[]
    for wave in waves(network,keys):
        if workers.enabled(len(wave),minimum=2):
            proposals=yield from workers.execute_steps(wave,lambda rows:_proposals(network,rows),chunk=1)
        else:proposals=_proposals(network,wave)
        for index,key,shipment in sorted(proposals):
            if shipment is None:continue
            shipment['id']=str(-index-1);network._add_shipment(shipment);pending.append((index,shipment))
        yield None
    for _,shipment in sorted(pending,key=lambda row:row[0]):
        network._remove_shipment(shipment)
        shipment['id']=str(network.next_id);network.next_id+=1;network._add_shipment(shipment)
    for key in keys:
        route=network.routes[key]
        route['next_dispatch']=event+max(FORTNIGHT_DAYS,route['days']*2+2)
        network.reschedule_route(key)
        network.invalidate_settlements((route['a'],route['b']))
    yield None


def shipment_waves(network,serials,event):
    """Preserve shared-market reads and the global history/removal order."""
    last={};result=[]
    for serial in serials:
        shipment=network.shipments[serial]
        parallel=shipment.get('circuit') and shipment['stage']=='Traveling' and shipment['arrival_day']<=event
        dependencies=network.trade_dependencies((shipment['source'],shipment['target']))
        # Only completions write the shared history/removal ledger. Passive
        # feeding and independent departures need their own market ordering,
        # rather than an artificial world-wide chain through every convoy.
        if (not shipment.get('circuit') or
            shipment['stage']=='Returning' and shipment['arrival_day']<=event):dependencies.add(None)
        phase=max((last.get(key,-1) for key in dependencies),default=-1)+1
        while len(result)<=phase:result.append([])
        result[phase].append((serial,parallel))
        for key in dependencies:last[key]=phase
    return result


def _stops(network,serials,event):
    for serial in serials:
        for _ in network._shipment_steps(serial,event,True):pass
    return []


def shipment_steps(network,serials,event):
    workers=network.settlement_calendar().workers
    for wave in shipment_waves(network,serials,event):
        stops=[serial for serial,parallel in wave if parallel]
        if workers.enabled(len(stops),minimum=2):
            yield from workers.execute_steps(stops,lambda rows:_stops(network,rows,event),chunk=1)
            network._parallel_trade_stops=getattr(network,'_parallel_trade_stops',0)+len(stops)
        else:
            for serial in stops:yield from network._shipment_steps(serial,event,True)
        for serial,parallel in wave:
            if not parallel:yield from network._shipment_steps(serial,event,True)
