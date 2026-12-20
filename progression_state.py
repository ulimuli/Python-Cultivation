"""Validate school, sea and group ledgers before any active game is replaced."""
import math

from academy import LESSONS
from clans import clan_key
from economy import DAY


def validate_progression(data):
    def integer(value,lo=0,hi=10**30):
        assert type(value) is int and lo <= value <= hi
    player = data['player']; now = int(data['local']['economy_time'])
    villages = {clan_key(tuple(tile['coord']),t['name']):t for tile in data['tribes'] for t in tile['entries']}
    from field_combat import validate as validate_journey
    validate_journey(data,villages)
    from opening_story import validate as validate_opening
    validate_opening(data,villages)
    sea = player['aperture']; school = player['academy']
    capacity = player['character']['aptitude'] if player['character'] else 60
    assert type(sea['awakened']) is bool
    assert type(sea['essence']) in (int,float) and math.isfinite(sea['essence']) and 0 <= sea['essence'] <= capacity
    assert sea['awakened'] or sea['essence'] == player['cue'] == 0 and player['rea'] == 1
    assert school['status'] in ('Ceremony','Student','Graduated','Legacy')
    integer(school['ceremony'],0,4); integer(school['lesson'],0,len(LESSONS)); integer(school['enrolled'],0,now)
    assert type(school['inspected']) is bool and type(school['field_done']) is bool
    integer(school['practiced']); integer(school['rested'])
    assert school['home'] is None or school['home'] in villages
    if school['status'] == 'Ceremony':
        assert not sea['awakened'] and school['ceremony'] < 4 and school['lesson'] == 0 and school['graduated'] is None
    else: assert sea['awakened'] and school['ceremony'] == 4
    if school['status'] == 'Student': assert school['home'] in villages and school['lesson'] < len(LESSONS) and school['graduated'] is None
    if school['status'] == 'Graduated':
        assert school['field_done'] and school['lesson'] == len(LESSONS)
        integer(school['graduated'],school['enrolled']+360*DAY,now)
    if school['status'] == 'Legacy': assert school['lesson'] == len(LESSONS) and school['graduated'] == 0
    groups = data['teams']
    assert groups['version'] in (1,2) and type(groups['enabled']) is bool and isinstance(groups['villages'],dict)
    busy = {}
    def ids(key,values,minimum=3,maximum=5):
        assert isinstance(values,list) and minimum <= len(values) <= maximum and len(set(values)) == len(values)
        for serial in values: integer(serial,0,villages[key]['population']['next_id']-1)
    for key,village in groups['villages'].items():
        assert key in villages
        integer(village['next_dispatch'],now//DAY+1)
        if 'urgent_dispatch' in village:
            integer(village['urgent_dispatch'],now//DAY,10**30)
        for field in ('sequence','gu_cursor','mortal_cursor','completed','failed'): integer(village[field])
        integer(village['security'],0,100)
        assert isinstance(village['tasks'],dict) and len(village['tasks']) <= (12 if groups['version'] == 2 else 3)
        records = village.get('standings',{})
        assert isinstance(records,dict) and len(records) <= 128
        integer(village.get('standings_revision',0))
        for ident,record in records.items():
            if ident != 'Player':
                kind,bucket = ident.split(':'); assert kind in ('Gu','Mortal')
                integer(int(bucket),0,(villages[key]['population']['next_id']-1)//5)
                assert str(int(bucket)) == bucket
            for field in ('completed','failed','merit'): integer(record[field])
            assert type(record['earned']) in (int,float) and math.isfinite(record['earned']) and record['earned'] >= 0
            integer(record['last_day'],0,now//DAY)
        busy[key] = set()
        for ident,task in village['tasks'].items():
            assert ident.isascii() and ident.isdecimal() and str(int(ident)) == ident
            integer(int(ident),0,village['sequence']-1)
            assert task['kind'] in ('Gu','Mortal')
            if 'offer' not in task:
                assert task['job'] in (('Road patrol',) if task['kind'] == 'Gu' else ('Road repairs','Granary delivery'))
                assert 'local_mission_version' not in task
            else:
                assert groups['version'] == 2 and isinstance(task['job'],str) and 0 < len(task['job']) <= 2000
            ids(key,task['members'])
            assert not busy[key].intersection(task['members']); busy[key].update(task['members'])
            kind,bucket = task['group'].split(':'); assert kind == task['kind']
            integer(int(bucket)); assert all(s//5 == int(bucket) for s in task['members'])
            integer(task['escrow'],0,10**12 if 'offer' in task else 100); integer(task['cargo'],0,3000)
            assert task['cargo'] == 0 or task['job'] == 'Granary delivery' or task.get('offer',{}).get('kind') == 'provisions'
            integer(task['start_day'],0,now//DAY); integer(task['finish_day'],now//DAY+1,task['deadline'])
            assert task['deadline'] == task['start_day']+7 or 'offer' in task and task['deadline'] >= task['start_day']+14
            route = task['route']
            assert route is None or route in data['caravans']['routes'] and key in (data['caravans']['routes'][route]['a'],data['caravans']['routes'][route]['b'])
        assert isinstance(village['history'],list) and len(village['history']) <= 20
        for row in village['history']:
            integer(row['day'],0,now//DAY); ids(key,row['members']); integer(row['paid'],0,10**12 if groups['version'] == 2 else 100)
            assert row['result'] in ('Completed','Failed')
            assert isinstance(row['job'],str) and 0 < len(row['job']) <= 2000
            if 'local_mission_version' in row:
                assert groups['version'] == 2
                assert type(row['local_mission_version']) is int and row['local_mission_version'] == 1
                integer(row['start_at'],0,now); integer(row['return_at'],row['start_at']+1,now)
                assert row['day'] == row['return_at']//DAY
            if groups['version'] == 1: assert row['job'] in ('Road patrol','Road repairs','Granary delivery')
    party = groups['player']
    if party is not None:
        key = party['clan']; assert key in villages
        assert isinstance(party['name'],str) and 0 < len(party['name']) <= 250
        ids(key,party['members'],0 if party.get('created') else 4,4); integer(party['completed']); integer(party['cohesion'],0,100)
        assert not busy.get(key,set()).intersection(party['members'])
        if groups['version'] == 2:
            from group_standings import ROLES,POLICIES
            assert type(party['created']) is bool and party['policy'] in POLICIES and party['player_role'] in ROLES
            assert isinstance(party['roles'],dict) and set(party['roles']) == {str(s) for s in party['members']}
            assert all(role in ROLES for role in party['roles'].values())
            assert len(set(party['roles'].values())) == len(party['roles'])
            assert party['player_role'] not in party['roles'].values()
            if party['created']:
                from cultivation import rank_of
                assert rank_of(player['rea']) >= 2 and school['status'] in ('Graduated','Legacy')
                assert party['id'] == 'Player' and party['source_group'] is None and party['player_role'] == 'leader'
            elif party['source_group']:
                kind,bucket = party['source_group'].split(':'); assert kind == 'Gu' and party['id'] == party['source_group']
                integer(int(bucket)); assert all(s//5 == int(bucket) for s in party['members'])
            else: assert party['id'] == 'Player'
            for field in ('failed','merit'): integer(party[field])
            assert type(party['earned']) in (int,float) and math.isfinite(party['earned']) and party['earned'] >= 0
    for shipment in data['caravans']['shipments'].values():
        assert shipment['leader'] not in busy.get(shipment['source'],set())
        integer(shipment.get('group_bonus',0),0,8)
    mission = data['missions']['active']
    if mission and 'team' in mission:
        assert party is not None and party['clan'] == mission['clan'] and mission['team'] == party['members']
