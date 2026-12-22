"""Reject corrupt ownership, food, refinement and procurement ledgers on load."""
import math
from gu_catalogue import catalogue
from clans import clan_key


def validate_gu(data):
    state = data['gu']; definitions = catalogue(); now = int(data['local']['economy_time'])
    def number(value,lo=0,hi=10**30):
        assert type(value) in (int,float) and math.isfinite(value) and lo <= value <= hi
    def integer(value,lo=0,hi=10**30):
        assert type(value) is int and lo <= value <= hi
    assert state['version'] == 4
    from economy import GROUPS,resource
    assert type(state['higher_food']) is bool and isinstance(state['portions'],dict)
    if 'reserve' in state:
        order=state['reserve']
        integer(order['days'],1,90)
        integer(order['limit'],1,10**12)
        integer(order['floor'],0,10**12)
        number(order.get('spent',0))
        for key in ('checked','month'):integer(order.get(key,0))
    if state['portions']:
        allowed={resource(path,r)['item'] for path in GROUPS for r in range(1,5)}
        for name,n in state['portions'].items():
            assert name in allowed
            integer(n,1,4)
    integer(state['last_time'],now,now); integer(state['next_id']); integer(state['attempts'])
    for key in ('auto_feed','auto_buy','vital_chosen'): assert type(state[key]) is bool
    number(state['strength'],0,100); integer(state['strain_until'])
    number(state['enriched'],0,100)
    player = data['player']; capacity = player['character']['aptitude'] if player['character'] else 60
    from cultivation import realm
    reserves = player['aperture'].get('reserves', {})
    assert type(reserves) is dict
    assert reserves.keys() <= {realm(i).id for i in range(1,player['rea'])}
    for volume in reserves.values():
        number(volume,0,capacity)
    assert player['aperture']['essence']+state['enriched']+sum(reserves.values()) <= capacity+1e-8
    assert state['enriched_level'] is None or state['enriched_level'] == player['rea']+1 and player['rea']%4 != 0
    assert not state['enriched'] or state['enriched_level'] == player['rea']+1
    assert player['aperture']['awakened'] or not state['worms'] and not state['enriched'] and not state['strength']
    assert isinstance(state['worms'],dict) and len(state['worms']) <= 10000
    for uid,worm in state['worms'].items():
        assert uid.isascii() and uid.isdecimal() and str(int(uid)) == uid
        integer(int(uid),0,state['next_id']-1)
        if worm['definition'] not in definitions['definitions']:
            from saves import SaveError
            raise SaveError(f"Gu definition '{worm['definition']}' is missing from gu_catalogue.json. Restore its ID before loading this save.")
        number(worm['refinement'],0,100); integer(worm['last_refined'],0,now)
        integer(worm['rank'],definitions['definitions'][worm['definition']]['rank'],5)
        integer(worm['last_fed'],0,now); integer(worm['next_feed'],worm['last_fed']+1)
        integer(worm['uses']); integer(worm['practice'],0,100)
        if worm['missed_since'] is not None:
            integer(worm['missed_since'],0,now)
            assert worm['missed_since'] == worm['next_feed']
        else: assert worm['next_feed'] > now
    vital = state['vital']; assert vital is None or vital in state['worms'] and state['worms'][vital]['refinement'] == 100 and state['vital_chosen']
    from stat_registry import profile
    assert {'attack','defense','support'} <= set(state['loadout'])
    chosen = set()
    focuses = 0
    for role,uid in state['loadout'].items():
        if uid is None:
            assert role in ('attack','defense','support')
            continue
        w = state['worms'][uid]
        ident = w['definition']
        assert w['refinement']==100 and ident not in chosen
        assert role in (definitions['definitions'][ident]['slot'],'extra:'+uid)
        p = profile(ident,w['rank'])
        assert p.activation!='outside'
        focuses += int(bool(p.capacity_bonus))
        chosen.add(ident)
    assert focuses<=1
    villages = {clan_key(tuple(tile['coord']),t['name']):t for tile in data['tribes'] for t in tile['entries']}
    assert isinstance(state['markets'],dict)
    for key,market in state['markets'].items():
        assert key in villages; integer(market['last_day'],-7,now//86400)
        assert isinstance(market['stock'],dict) and isinstance(market['wild'],dict) and isinstance(market['births'],dict)
        assert 'next_restock' not in market
        for ident,count in market['stock'].items():
            assert ident in definitions['worms']; integer(count)
        assert set(market['wild']) == set(market['feeding_clock']) == set(market['stock']) == set(market['hungry_since'])
        for ident,count in market['wild'].items():
            integer(count)
            if count:
                spec = definitions['worms'][ident]
                assert spec['path'] == villages[key]['specialty'] and spec['rank'] <= 3
                assert spec['rarity'] == 'Common' or (spec['rank'],spec['rarity']) == (villages[key]['rank'],villages[key]['rarity'])
        for name,count in market['births'].items():
            assert name in villages[key]['market']['goods']; integer(count)
        calendar_fields = ('emergence_interval','next_emergence','pantry','next_provision')
        owner = villages[key]['market']
        if any(field in market for field in calendar_fields) or owner.get('household_interval',1) > 1:
            assert all(field in market for field in calendar_fields)
            integer(market['emergence_interval'],2,360)
            integer(market['next_emergence'],market['last_day']+1,
                    market['last_day']+market['emergence_interval'])
            interval = owner.get('household_interval',7)
            integer(interval,1,360)
            integer(market['next_provision'],market['last_day']+1,market['last_day']+interval)
            assert isinstance(market['pantry'],dict)
            assert len(market['pantry']) <= len(owner['goods'])
            for name,count in market['pantry'].items():
                assert name in owner['goods'] and owner['goods'][name]['rank'] >= 1
                integer(count)
        if data['caravans']['version'] == 2: assert market['last_day'] == now//86400
        for ident,clock in market['feeding_clock'].items():
            integer(clock,0,now)
            hungry = market['hungry_since'][ident]
            if hungry is not None: integer(hungry,0,now)
    school = state['school']
    for key in ('required','claimed','refined','fed','used'): assert type(school[key]) is bool
    integer(school['next_allowance']); integer(school['allowance_paid'])
    from economy import GROUPS
    allowed_food = {f'Rank 1 Common {path} materials' for path in GROUPS}
    assert isinstance(school['starter_food'],dict) and len(school['starter_food']) <= len(GROUPS)
    for name,count in school['starter_food'].items():
        assert name in allowed_food; integer(count,0,10000)
    assert isinstance(school['choices'],dict) and sum(school['choices'].values()) <= 10
    for ident,count in school['choices'].items():
        assert ident in definitions['worms'] and definitions['worms'][ident]['rank'] == 1
        integer(count,1,10)
    if school['required'] and player['academy']['lesson'] > 4:
        assert all(school[key] for key in ('claimed','refined','fed','used'))
    assert isinstance(state['history'],list) and len(state['history']) <= 20
    for row in state['history']:
        integer(row['time'],0,now); assert isinstance(row['text'],str) and 0 < len(row['text']) <= 2000
