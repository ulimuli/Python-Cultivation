"""Validate extended ledgers before restoring any Tk/game state."""
import math

from clans import clan_key
from clan_offices import BY_ROLE
from economy import DAY, resource
from geography import Geography
from chunk_world import terrain_from_data


def validate_ledgers(data, *, checkpoint=None):
    def integer(value, lo=0, hi=10**30):
        assert type(value) is int and lo <= value <= hi
    def text(value, maximum=2000):
        assert isinstance(value, str) and 0 < len(value) <= maximum
    villages = {clan_key(tuple(tile['coord']), t['name']): (tuple(tile['coord']), t)
                for tile in data['tribes'] for t in tile['entries']}
    network = data['caravans']
    assert network['version'] in (1,2)
    integer(network['day']); integer(network['next_id'])
    assert network['day'] == int(data['local']['economy_time']//DAY)
    assert isinstance(network['routes'], dict) and isinstance(network['shipments'], dict)
    geo = Geography(terrain_from_data(data['terrain']), data['economy_seed'],
                    generation=data['world_generation'],travel_version=data.get('travel_version',1))
    old_geo = None
    active_routes = {shipment['route'] for shipment in network['shipments'].values()}
    if network['version'] == 2:
        from gu_catalogue import catalogue
        definitions = catalogue()['worms']
        assert isinstance(network['hubs'],dict) and isinstance(network['assignments'],dict)
        assert set(network['assignments']) == set(villages)
        assert set(geo.settlements) <= {coord for coord,_ in villages.values()}
        assert set(data['gu']['markets']) == set(villages)
        assert network['hubs'] or not geo.settlements
        for key,hub in network['hubs'].items():
            assert key in villages and tuple(hub['coord']) == villages[key][0]
            text(hub['name'],200); text(hub['region'],200)
            assert isinstance(hub['villages'],list) and len(set(hub['villages'])) == len(hub['villages'])
            assert set(hub['villages']) == {v for v,h in network['assignments'].items() if h == key}
            assert network['assignments'][key] == key
        assert all(h in network['hubs'] for h in network['assignments'].values())
    for ident, route in network['routes'].items():
        if checkpoint: checkpoint()
        text(ident)
        assert route['id'] == ident == route['a']+' -> '+route['b']
        assert route['a'] in villages and route['b'] in villages and route['a'] < route['b']
        assert tuple(route['start']) == villages[route['a']][0]
        assert tuple(route['end']) == villages[route['b']][0]
        legacy = route.get('legacy_travel')
        if legacy is not None:
            assert not getattr(geo.terrain, 'is_chunked', False)
            if old_geo is None:
                old_geo = Geography(geo.terrain,geo.seed,generation=geo.generation,travel_version=1)
            assert data.get('travel_version',1) == 2 and ident in active_routes
            assert isinstance(legacy,dict) and set(legacy) == {'forward','reverse'}
            for direction,start,end in (('forward',route['start'],route['end']),
                                        ('reverse',route['end'],route['start'])):
                journey = legacy[direction]
                assert isinstance(journey,dict) and set(journey) == {'path','step_hours','hours','days'}
                assert isinstance(journey['path'],list) and 1 <= len(journey['path']) <= geo.height*geo.width
                points = []
                for point in journey['path']:
                    assert isinstance(point,list) and len(point) == 2
                    integer(point[0],1,geo.height-2); integer(point[1],1,geo.width-2)
                    points.append(tuple(point))
                assert points[0] == tuple(start) and points[-1] == tuple(end)
                assert len(set(points)) == len(points)
                steps = journey['step_hours']
                assert isinstance(steps,list) and len(steps) == len(points)-1
                for previous,point,step in zip(points,points[1:],steps):
                    assert abs(previous[0]-point[0])+abs(previous[1]-point[1]) == 1
                    integer(step,1,228)
                    tile = geo.terrain[point[0]][point[1]]
                    # Old passes/crossings have become ordinary mountain/water
                    # tiles; their prepaid costs remain part of this one trip.
                    expected = {'3':24,'5':6}.get(tile,old_geo.step_hours(previous,point))
                    assert step == expected
                integer(journey['hours'],4,geo.height*geo.width*228)
                assert journey['hours'] == max(4,sum(steps))
                integer(journey['days'],1,geo.height*geo.width*19)
                assert journey['days'] == (max(1,math.ceil(journey['hours']/12))
                    if geo.generation >= 5 else route['days'])
            assert route['days'] == legacy['forward']['days']
        else:
            path = geo.route(tuple(route['start']), tuple(route['end']))
            assert path is not None and route['days'] == max(1, math.ceil(path['hours']/12))
        integer(route['risk'], 0, 65); integer(route['security'], 0, 100)
        integer(route['secured_day'], 0, network['day'])
        integer(route['next_dispatch'], 0 if route.get('retired') else network['day']+1)
        if network['version'] == 2 and not route.get('retired'):
            assert route['hub'] in network['hubs'] and route['hub'] in (route['a'],route['b'])
            for key in (route['a'],route['b']):
                assert key in network['hubs'] or network['assignments'][key] == route['hub']
        for key in ('departures', 'delivered', 'lost'): integer(route[key])
    escorted = set()
    guards = set()
    for ident, shipment in network['shipments'].items():
        if checkpoint: checkpoint()
        assert ident.isascii() and ident.isdecimal() and str(int(ident)) == ident
        integer(int(ident), 0, network['next_id']-1)
        assert shipment['id'] == ident and shipment['route'] in network['routes']
        route = network['routes'][shipment['route']]
        assert {shipment['source'], shipment['target']} == {route['a'], route['b']}
        source, target = villages[shipment['source']][1], villages[shipment['target']][1]
        if shipment['stage'] in ('Preparing','Traveling') or shipment.get('circuit'):
            reservation = (shipment['source'],shipment['leader'])
            assert reservation not in guards; guards.add(reservation)
        if shipment.get('circuit'):
            assert network['version'] == 2 and shipment['source'] in network['hubs']
            assert not route.get('retired') and type(shipment['circuit']) is bool
            assert isinstance(shipment['cargo'],dict) and isinstance(shipment['gu_cargo'],dict)
            integer(shipment['capacity'],100000,10**32)
            for name,count in shipment['cargo'].items():
                assert name in source['market']['goods'] and name in target['market']['goods']
                assert source['market']['goods'][name]['rank'] <= 3
                integer(count,0,shipment['capacity'])
            assert sum(shipment['cargo'].values()) <= shipment['capacity']
            for ident,count in shipment['gu_cargo'].items():
                assert ident in definitions; integer(count)
            assert type(shipment['purse']) in (int,float) and math.isfinite(shipment['purse']) and shipment['purse'] >= 0
            integer(shipment['cargo_clock'],network['day']*DAY,network['day']*DAY)
            assert isinstance(shipment['gu_hunger'],dict)
            for ident,since in shipment['gu_hunger'].items():
                assert ident in shipment['gu_cargo']; integer(since,0,network['day']*DAY)
            integer(shipment['quantity'],0,10**32)
            assert shipment['quantity'] == sum(shipment['cargo'].values())
            integer(shipment['original'],1,10**32); integer(shipment['lost'])
            for key in ('sold','bought','gu_sold','gu_bought'): integer(shipment[key])
            for field in ('cargo_cost','revenue','purchase_cost','freight_cost','opening_purse','returned_value'):
                if field in shipment:
                    value = shipment[field]
                    assert type(value) in (int,float) and math.isfinite(value) and value >= 0
            if 'accounting_known' in shipment: assert type(shipment['accounting_known']) is bool
            assert shipment['stage'] in ('Preparing','Traveling','Unloading','Returning')
            duration = route['days']
            if data['world_generation'] >= 5:
                start,end = villages[shipment['source']][0],villages[shipment['target']][0]
                if shipment['stage'] == 'Returning': start,end = end,start
                legacy = route.get('legacy_travel')
                physical = (legacy['forward' if start == tuple(route['start']) else 'reverse']
                            if legacy else geo.route(start,end))
                assert physical is not None
                duration = physical.get('days',max(1,math.ceil(physical['hours']/12)))
            integer(shipment['depart_day']); integer(shipment['arrival_day'],shipment['depart_day']+duration)
            if shipment['stage'] == 'Preparing': assert shipment['depart_day'] > network['day']
            elif shipment['stage'] == 'Traveling': assert shipment['depart_day'] <= network['day'] < shipment['arrival_day']
            elif shipment['stage'] == 'Unloading': assert shipment['arrival_day'] <= network['day'] and shipment['escort']
            else: assert shipment['arrival_day'] > network['day']
            assert type(shipment['fee']) in (int,float) and math.isfinite(shipment['fee']) and shipment['fee'] >= 0
            # Huge worlds legitimately fund journeys costing over 10,000
            # stones. Use the ledger's quantity bound, not a small-map cap.
            integer(shipment['escort_pay']); integer(shipment['guard_rank'],3,3)
            integer(shipment['leader'],0,source['population']['next_id']-1)
            assert type(shipment['escort']) is bool and type(shipment['joined']) is bool
            assert not shipment['joined'] or shipment['escort']
            assert not shipment['escort'] or shipment['fee'] >= shipment['escort_pay']
            if shipment['escort']: escorted.add(shipment['id'])
            continue
        assert shipment['item'] in source['market']['goods'] and shipment['item'] in target['market']['goods']
        entry = source['market']['goods'][shipment['item']]
        assert entry['rank'] <= 3
        integer(shipment['original'], 1, 10**30)
        integer(shipment['quantity'], 0, shipment['original'])
        integer(shipment['lost'], 0, shipment['original']-shipment['quantity'])
        assert type(shipment['fee']) in (int,float) and math.isfinite(shipment['fee']) and shipment['fee'] >= 0
        integer(shipment['escort_pay'],0,10000)
        assert type(shipment['escort']) is bool
        assert type(shipment.get('joined', False)) is bool
        assert not shipment.get('joined') or shipment['escort']
        required = max(entry['rank'], 3 if route['days'] >= 8 or route['risk'] >= 25 else 2 if route['days'] >= 3 else 1)
        integer(shipment['guard_rank'], required, 3)
        integer(shipment['leader'], 0, source['population']['next_id']-1)
        integer(shipment['depart_day']); integer(shipment['arrival_day'], shipment['depart_day']+route['days'])
        assert shipment['stage'] in ('Preparing', 'Traveling', 'Unloading')
        if shipment['stage'] == 'Preparing':
            assert shipment['depart_day'] > network['day'] and shipment['lost'] == 0
            assert shipment['quantity'] == shipment['original']
        elif shipment['stage'] == 'Traveling':
            assert shipment['depart_day'] <= network['day'] < shipment['arrival_day']
        else:
            assert shipment['arrival_day'] <= network['day']
        if shipment['escort']:
            assert shipment['fee'] >= shipment['escort_pay']
            escorted.add(ident)
    assert isinstance(network['history'], list) and len(network['history']) <= 30
    for record in network['history']:
        text(record['id']); text(record['item'])
        for key in ('day', 'delivered', 'lost'): integer(record[key])
        for field in ('cargo_cost','revenue','purchase_cost','freight_cost','opening_purse','returned_value','realised_profit','profit'):
            if field in record:
                assert type(record[field]) in (int,float) and math.isfinite(record[field])
                assert record[field] >= 0 or field in ('realised_profit','profit')
        if 'accounting_known' in record: assert type(record['accounting_known']) is bool
    missions = data['missions']
    assert missions['version'] in (1,2) and isinstance(missions['cooldowns'], dict)
    if missions['version'] == 2:
        from hall_state import validate_hall
        validate_hall(data,{key:t for key,(_,t) in villages.items()})
    for key, until in missions['cooldowns'].items():
        clan, kind = key.rsplit('|', 1)
        assert clan in villages and kind in ('provisions', 'supplies', 'patrol', 'escort')
        integer(until)
    assert isinstance(missions['history'], list) and len(missions['history']) <= 30
    for record in missions['history']:
        text(record['title']); text(record['reason'])
        assert record['result'] in ('Completed', 'Failed')
        integer(record['time']); integer(record['reward'])
        if 'local_mission_version' in record:
            assert type(record['local_mission_version']) is int and record['local_mission_version'] == 1
            assert record['clan'] in villages and isinstance(record['members'],list)
            assert 1 <= len(record['members']) <= 4 and len(set(record['members'])) == len(record['members'])
            for serial in record['members']:
                integer(serial,0,villages[record['clan']][1]['population']['next_id']-1)
            integer(record['start_at'],0,record['time']); integer(record['return_at'],record['start_at'],record['time'])
    active = missions['active']
    if active is None:
        assert not escorted
        return
    assert active['clan'] in villages and active['kind'] in ('provisions', 'supplies', 'patrol', 'escort','watch','repair','discovery')
    village = villages[active['clan']][1]
    assert tuple(active['coord']) == villages[active['clan']][0]
    assert active['clan_name'] == village['name'] and active['role'] in BY_ROLE
    roles = {'provisions': 'Treasury steward', 'supplies': 'Treasury steward',
             'patrol': 'Guard captain', 'watch':'Guard captain', 'discovery':'Guard captain', 'repair':'Treasury steward','escort': 'Caravan merchant'}
    assert active['role'] == roles[active['kind']]
    assert active['issuer'].startswith(village['population']['seed']+'/')
    integer(int(active['issuer'].rsplit('/', 1)[1]), 0, village['population']['next_id']-1)
    text(active['title']); text(active['reason']); text(active['id'])
    integer(active['rank'], 0 if active.get('hall') and active['kind'] in ('repair','provisions') else 1, 3); integer(active['merit'], 0, 20)
    integer(active['accepted'], 0, int(data['local']['economy_time']))
    integer(active['deadline'], active['accepted']+1)
    integer(active['reward'], 0, 10**12); integer(active['escrow'], 0, active['reward'])
    local_fields = {'local_mission_version','local_site','work_done','work_started','work_finished','work_result'}
    if local_fields.intersection(active):
        assert active.get('local_mission_version') == 1 and type(active['local_mission_version']) is int
        assert active.get('hall') is True and active['kind'] != 'escort'
        assert isinstance(active['local_site'],list) and len(active['local_site']) == 2
        assert all(type(value) is int for value in active['local_site'])
        from frontier import itinerary
        from village_missions import destination
        layout_version = active.get('layout_version',1)
        assert type(layout_version) is int and layout_version in (1,2,3)
        layout = itinerary(village['population']['seed'], layout_version)
        assert tuple(active['local_site']) == destination(layout,active)[2]
        assert type(active['work_done']) is bool
        if active['work_started'] is not None:
            integer(active['work_started'],active['accepted'],int(data['local']['economy_time']))
        if active['work_done']:
            assert active['work_started'] is not None
            integer(active['work_finished'],active['work_started'],int(data['local']['economy_time']))
            text(active['work_result'],4000)
        else:
            assert active['work_finished'] is None and active['work_result'] is None
    assert type(active['member']) is bool
    assert active['member'] == (active['kind'] in ('patrol', 'escort','watch','repair','discovery'))
    if active.get('hall'):
        from hall_state import validate_offer
        validate_offer(active,active['clan'],{key:t for key,(_,t) in villages.items()},network['routes'],active=True)
    else:
        assert active['id'] == active['clan']+'|'+active['kind']+(('|'+active['shipment']) if active['kind'] == 'escort' else '')
    if active['kind'] == 'escort':
        assert escorted == {active['shipment']} and active['escrow'] == 0
        assert active['reward'] == network['shipments'][active['shipment']]['escort_pay']
        assert network['shipments'][active['shipment']]['source'] == active['clan']
    else:
        assert not escorted and active['escrow'] == active['reward']
        if active['kind'] == 'patrol':
            assert active['route'] in network['routes']
            assert active['clan'] in (network['routes'][active['route']]['a'], network['routes'][active['route']]['b'])
            integer(active['hours'], 1, 48)
        elif active['kind'] in ('provisions','supplies'):
            assert active['item'] in village['market']['goods']
            integer(active['quantity'],1,40000)
            if active['kind'] == 'provisions':
                assert active['item'] == resource('Food path')['item']
