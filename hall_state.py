"""Strict validation of the shared board before saved state reaches the game."""
from clans import clan_key
from economy import DAY, resource
from mission_hall import KINDS, local_journey


def validate_offer(offer, key, villages, routes, active=False):
    tribe = villages[key]
    def integer(value, lo=0, hi=10**30):
        assert type(value) is int and lo <= value <= hi
    assert isinstance(offer,dict) and offer['hall'] is True and offer['clan'] == key
    assert offer['id'].startswith(key+'|hall|') and len(offer['id']) <= 2000
    for field in ('title','reason','clan_name','issuer','role'):
        assert isinstance(offer[field],str) and 0 < len(offer[field]) <= 2000
    assert offer['clan_name'] == tribe['name']
    assert offer['kind'] in KINDS
    roles = {'watch':'Guard captain','patrol':'Guard captain','repair':'Treasury steward',
             'provisions':'Treasury steward','escort':'Caravan merchant','discovery':'Guard captain'}
    assert offer['role'] == roles[offer['kind']]
    assert offer['issuer'].startswith(tribe['population']['seed']+'/')
    integer(int(offer['issuer'].rsplit('/',1)[1]),0,tribe['population']['next_id']-1)
    integer(offer['rank'],0 if offer['kind'] in ('repair','provisions') else 1,3); integer(offer['reward'],0,10**12); integer(offer['merit'],0,80)
    integer(offer['deadline']); integer(offer['hours'],1,10**9)
    assert offer['duration'] == offer['hours']
    assert type(offer['member']) is bool and offer['member'] == (offer['kind'] != 'provisions')
    route = offer.get('route')
    assert route is None or route in routes and key in (routes[route]['a'],routes[route]['b'])
    if offer['kind'] == 'patrol': assert route is not None
    if offer['kind'] in ('watch','patrol'):
        integer(offer['security_gain'],1,20)
    if offer['kind'] == 'repair':
        assert isinstance(offer['materials'],dict) and 1 <= len(offer['materials']) <= 3
        for name,count in offer['materials'].items():
            assert name in tribe['market']['goods']; integer(count,1,1000)
            assert tribe['market']['goods'][name]['rank'] == 0
    if offer['kind'] == 'provisions':
        assert offer['item'] == resource('Food path')['item']; integer(offer['quantity'],1,3000)
    if offer['kind'] == 'escort':
        assert isinstance(offer['shipment'],str) and offer['shipment'].isdecimal()
    if offer['kind'] == 'discovery':
        from gu_catalogue import catalogue
        spec = catalogue()['worms'][offer['gu_definition']]
        assert spec['rank'] == offer['rank'] and spec['path'] == tribe['specialty']
        assert spec['rarity'] == 'Common' or (spec['rank'],spec['rarity']) == (tribe['rank'],tribe['rarity'])
    if active:
        integer(offer['accepted']); integer(offer['escrow'],0,offer['reward'])


def validate_hall(data, villages):
    state = data['missions']['hall']; now = int(data['local']['economy_time'])
    routes = data['caravans']['routes']; coord = {clan_key(tuple(tile['coord']),t['name']):tile['coord'] for tile in data['tribes'] for t in tile['entries']}
    assert state['version'] == 1 and isinstance(state['villages'],dict)
    for key,hall in state['villages'].items():
        assert key in villages
        assert isinstance(hall['offers'],dict) and len(hall['offers']) <= 100
        assert isinstance(hall['cooldowns'],dict) and len(hall['cooldowns']) <= 100
        for ident,until in hall['cooldowns'].items():
            assert isinstance(ident,str) and ident.startswith(key+'|hall|') and len(ident) <= 2000
            assert type(until) is int and 0 <= until <= now//86400+30
        for ident,offer in hall['offers'].items():
            validate_offer(offer,key,villages,routes)
            assert offer['id'] == ident and offer['coord'] == coord[key]
    active = data['missions']['active']
    claimed = set()
    if active and active.get('hall'): claimed.add(active['id'])
    for key,village in data['teams']['villages'].items():
        for task in village['tasks'].values():
            if 'offer' not in task: continue
            offer = task['offer']; validate_offer(offer,key,villages,routes)
            assert offer['id'] not in claimed; claimed.add(offer['id'])
            assert offer['id'] not in state['villages'].get(key,{}).get('offers',{})
            assert task['job'] == offer['title'] and task['route'] == offer.get('route')
            assert task['escrow'] == offer['reward']
            assert task['kind'] == ('Gu' if offer['kind'] in ('watch','patrol','escort','discovery') else 'Mortal')
            assert task['materials'] == offer.get('materials',{})
            physical = task.get('local_mission_version') is not None
            if physical:
                assert type(task['local_mission_version']) is int and task['local_mission_version'] == 1
                assert offer['kind'] != 'escort'
                layout_version = task.get('layout_version',1)
                assert type(layout_version) is int and layout_version in (1,2,3)
                travel = local_journey(villages[key]['population']['seed'], offer['id'],
                                       offer['kind'], offer['title'], layout_version)
                for field in ('start_at', 'work_start', 'work_end', 'return_at'):
                    assert type(task[field]) is int and 0 <= task[field] <= 10**30
                assert task['start_at'] == task['start_day']*DAY <= now
                assert task['work_start'] == task['start_at']+travel
                assert task['work_end'] == task['work_start']+offer['hours']*3600
                assert task['return_at'] == task['work_end']+travel
                assert now < task['return_at'] <= offer['deadline']
                assert task['finish_day'] == (task['return_at']+DAY-1)//DAY
                assert type(task['work_done']) is bool and type(task['work_success']) is bool
                assert task['work_done'] == (now >= task['work_end'])
                assert not task['work_success'] or task['work_done']
            delivered = physical and task['work_done'] and task['work_success']
            assert task['cargo'] == (offer['quantity'] if offer['kind'] == 'provisions' and not delivered else 0)
            assert task['deadline'] == max(task['start_day']+14,task['finish_day']+3) or offer['kind'] == 'escort'
            assert set(task['roles']) == {str(s) for s in task['members']}
            assert all(r in ('leader','frontline','scout','support','defense') for r in task['roles'].values())
            if offer['kind'] == 'escort':
                shipment = data['caravans']['shipments'].get(offer['shipment'])
                assert shipment is not None and shipment.get('npc_team') == task['group']
                assert shipment['source'] == key and shipment['escort_pay'] == task['escrow'] and not shipment['escort']
    for shipment in data['caravans']['shipments'].values():
        if shipment.get('npc_team'):
            key = shipment['source']
            assert any(t.get('offer',{}).get('shipment') == shipment['id'] and t['group'] == shipment['npc_team']
                       for t in data['teams']['villages'][key]['tasks'].values())
    if active and active.get('hall'):
        assert active['id'] not in state['villages'].get(active['clan'],{}).get('offers',{})
