"""Versioned JSON saves with bounded compression and atomic replacement."""
import copy
import gzip
import json
import math
import os
from itertools import chain
from pathlib import Path
import tempfile
import zlib
from datetime import datetime, timezone
from economy import TribeMarket, resource
from Map import Map
from map_modes import MODES, WorldEconomy
from population import VillagePopulation
from save_codec import CANONICAL_VERSION as SAVE_VERSION

SAVE_DIR = Path(__file__).resolve().parent / 'saves'
MAX_SAVE_BYTES = 64_000_000
MAX_DECODED_SAVE_BYTES = 512_000_000
COMPRESSION_THRESHOLD = 1_000_000
PLAYER_FIELDS = '''bls cue rea rsn step cr acr psc rwsi gs nm cp sr rp second minute hour day month year btc dct place dft dsn dwt dea selected_group hours user_items loc_nr character clans aperture academy daily_schedule'''.split()
LOCAL_FIELDS = '''renting ctr working ct fmw ttt ch_plc ch_col cur_plc cur_col place place_nr trv_r_time economy_time primeval_stones employment'''.split()
MARKET_FIELDS = '''last_day primeval_stones goods production_progress gu_progress storage_capacity household_interval household_pantry household_last_trade household_next_trade payroll monthly_prices household_orders'''.split()

class SaveError(ValueError):
    pass


def capture(game):
    from cultivation import sync
    sync(game)
    loc = game.loc_sys
    loc.caravans.advance(int(loc.economy_time//86400))
    game.gu.tick()
    tribes = []
    for coord, entries in loc.tiles_col.items():
        if not entries:
            continue
        saved = []
        for entry in entries:
            market = entry['market']
            saved.append({'name': entry['name'], 'identity':copy.deepcopy(entry.get('identity')), 'Population': market.population.total, 'Traits': entry['Traits'][:],
                          'population': market.population.to_state(),
                          'specialty': market.specialty, 'rank': market.rank, 'rarity': market.product['rarity'],
                          'market': dict(copy.deepcopy({key:getattr(market,key) for key in MARKET_FIELDS}),resident_gu=market.resident_gu.to_state())})
        tribes.append({'coord': list(coord), 'entries': saved})
    # Each ledger already owns its serialized containers. Copy only the live
    # player/market fields here instead of duplicating the entire world again.
    result = {'version':SAVE_VERSION,'resource_units':True, 'saved_at': datetime.now(timezone.utc).isoformat(),
        'gu': game.gu.to_state(),
        'teams': game.teams.to_state(),
        'caravans': loc.caravans.to_state(), 'missions': game.missions.to_state(),
        'player': copy.deepcopy({key: getattr(game, key) for key in PLAYER_FIELDS}),
        'terrain': (game.current_map.terrain.descriptor()
                    if getattr(game.current_map.terrain, 'is_chunked', False)
                    else [''.join(row) for row in game.current_map.terrain]),
        'position': list(game.current_map.player_pos), 'economy_seed': loc.world_economy.seed,
        'world_generation': loc.world_economy.generation,
        'travel_version': loc.world_economy.travel_version,
        'local': copy.deepcopy({key: getattr(loc, key) for key in LOCAL_FIELDS}), 'tribes': tribes,
        'map_mode': game.map_mode.get(), 'map_goods': game.map_goods.get(),
        'log': game.output.get('1.0', 'end-1c')[-12000:]}
    options = getattr(game,'world_options',None)
    if options is not None: result['world_options'] = copy.deepcopy(options)
    from simulation_policy import policy_for
    result['simulation_policy'] = policy_for(game).name
    if getattr(game,'wild',None):
        result['wild'] = copy.deepcopy(game.wild)
    return result


def validate(data, *, checkpoint=None):
    """Reject incomplete/corrupt saves before replacing an active session."""
    if not isinstance(data,dict) or type(data.get('version')) is not int or data['version'] != SAVE_VERSION:
        raise SaveError('Unsupported save format. Start a new game.')
    from gu_catalogue import catalogue, CatalogueError
    try:
        catalogue()
    except CatalogueError as exc:
        raise SaveError(str(exc)) from exc
    try:
        if checkpoint: checkpoint()
        if data.get('resource_units') is not True:
            raise SaveError('Invalid resource units in save.')
        from simulation_policy import POLICIES
        assert data.get('simulation_policy','daily') in POLICIES
        p = data['player']; local = data['local']
        for key in PLAYER_FIELDS: p[key]
        for key in LOCAL_FIELDS: local[key]
        def number(value, minimum=0, maximum=10**100):
            assert type(value) in (int, float) and math.isfinite(value) and minimum <= value <= maximum
        def integer(value, minimum, maximum):
            assert type(value) is int and minimum <= value <= maximum
        for key in PLAYER_FIELDS:
            if key not in ('psc','gs','nm','place','step','hours','user_items','character','clans','aperture','academy','daily_schedule'):
                number(p[key], -100 if key=='rwsi' else -24 if key in ('dft','dsn') else 0)
        for key, lo, hi in [('second',0,59),('minute',0,59),('hour',0,23),('day',1,30),('month',1,12),('year',0,10**9),('rea',1,20),('rsn',1,4),('selected_group',0,4)]:
            integer(p[key],lo,hi)
        for key in ('psc','gs','nm','place','step'):
            assert p[key] is None or isinstance(p[key],str)
        if p['character'] is not None:
            from character import make_character, APTITUDES
            c=p['character']
            integer(c['aptitude'],20,99)
            integer(c.get('started_at',0),0,int(local['economy_time']))
            integer(c.get('entry_age',c['age_at_start']),15,10**9)
            integer(c.get('lifespan_gained',0),0,10**9)
            integer(c.get('lifespan_spent',0),0,100+c.get('lifespan_gained',0))
            assert c['aptitude_choice'] in APTITUDES+('Legacy',)
            if c['aptitude_choice'] not in ('Random', 'Legacy'):
                from cultivation import grade
                assert c['aptitude_choice'] == grade(c['aptitude'])+' grade'
            checked=make_character(c.get('given_name',c['name']),c['age_at_start'],c['gender'],c['appearance'],c['origin'],aptitude=c['aptitude'])
            assert c['origin_choice'] in ("Gu Master's family", 'Mortal family', 'Random')
            assert c['origin'] in ("Gu Master's family", 'Mortal family')
            assert type(c['age_at_start']) is int
            if 'surname' in c:
                from naming import full_name
                assert isinstance(c['surname'],str) and 1<=len(c['surname'])<=30
                assert c['name']==full_name(c['surname'],c['given_name'])
            assert c['name']==p['nm'] and c['gender']==p['gs']
            assert isinstance(c['home_clan'],str) and isinstance(c['home_village'],str)
        from cultivation import stage_of, rank_name, cost
        assert p['rsn'] == stage_of(p['rea'])+1 and p['step'] == rank_name(p['rea'])
        assert p['cr'] > 0 and p['acr'] == cost(p['rea'], p['cr'])
        assert len(p['hours']) == 24
        for hour in p['hours']: integer(hour,-1,4)
        from player_schedule import validate as validate_schedule
        validate_schedule(p['daily_schedule'])
        terrain = data['terrain']
        if 'world_options' in data:
            from world_options import WorldOptions
            options = WorldOptions.from_state(data['world_options'])
            assert isinstance(terrain,dict) and data['world_generation'] == 7
            assert (options.width,options.height,options.settlements) == (terrain['width'],terrain['height'],len(terrain['settlements']))
        integer(data['world_generation'],1,7)
        integer(data['travel_version'],2,2)
        if data['world_generation'] == 7:
            from chunk_world import terrain_from_data, TILE_KM
            assert isinstance(terrain, dict)
            integer(terrain['version'],1,1)
            integer(terrain['generation'],7,7)
            integer(terrain['travel_version'],2,2)
            integer(terrain['tile_km'],TILE_KM,TILE_KM)
            restored_terrain = terrain_from_data(terrain)
            assert restored_terrain.seed == data['economy_seed']
            assert restored_terrain.travel_version == data['travel_version']
            rows, columns = restored_terrain.height, restored_terrain.width
            indexed_settlements = set(restored_terrain.settlements)
        else:
            assert isinstance(terrain,list) and 3 <= len(terrain) <= 1000
            assert 3 <= len(terrain[0]) <= 1000
            codes = '012356dsoaCNSEW' if data['world_generation'] >= 5 else '012356'
            assert all(isinstance(row,str) and len(row)==len(terrain[0]) and set(row)<=set(codes) for row in terrain)
            rows, columns = len(terrain), len(terrain[0])
            indexed_settlements = None
        def coord(value):
            assert len(value)==2
            integer(value[0],1,rows-2); integer(value[1],1,columns-2)
        coord(data['position'])
        integer(data['economy_seed'],0,2**64-1)
        assert data['map_mode'] in MODES
        from economy import GROUPS
        assert data['map_goods'] in ('All goods',)+GROUPS
        assert isinstance(data['log'],str) and isinstance(data['saved_at'],str)
        def item(entry):
            canonical=resource(entry['category'],entry['rank'],entry['rarity'])
            assert entry['item']==canonical['item'] and entry['value']==canonical['value']
            integer(entry['amount'],0,10**15)
        for entry in p['user_items']: item(entry)
        assert len({entry['item'] for entry in p['user_items']})==len(p['user_items'])
        for key in ('ctr','ct','ttt','trv_r_time','economy_time','primeval_stones'): number(local[key])
        integer(local['place_nr'],0,8)
        assert local['renting'] in (None,False,True) and local['working'] in (None,False,True)
        assert local['fmw'] in (None,1,2)
        for key in ('ch_plc','ch_col','cur_plc','cur_col','place'):
            assert local[key] is None or isinstance(local[key],str)
        assert local['trv_r_time'] <= local['ttt']
        from employment import validate as validate_employment
        validate_employment(local['employment'])
        if p['clans'] is not None:
            from clans import clan_key
            state=p['clans']; records=state['records']
            assert isinstance(records,dict)
            assert state['member'] is None or state['member'] in records
            for key, entry in records.items():
                assert isinstance(entry['name'],str)
                if entry['coord'] is not None: coord(entry['coord'])
                assert key==clan_key(entry['coord'],entry['name'])
                integer(entry['relation'],-100,100)
                assert type(entry.get('former_member', False)) is bool
                integer(entry['rank'],0,4)
                for field in ('merit','contribution','duties','donations'): integer(entry[field],0,10**15)
                assert entry['contribution']<=entry['merit']
                for action,until in entry['cooldowns'].items():
                    assert action in ('duty','donate','diplomacy','training')
                    number(until)
                assert isinstance(entry['people'],dict) and isinstance(entry['office_cooldowns'],dict)
                namespace=f'{data["economy_seed"]}:{tuple(entry["coord"])}:{entry["name"]}/' if entry['coord'] is not None else None
                for person, relation in entry['people'].items():
                    assert namespace is not None and person.startswith(namespace)
                    serial=person[len(namespace):]
                    assert serial.isascii() and serial.isdecimal() and str(int(serial))==serial
                    integer(int(serial),0,10**30)
                    integer(relation,-100,100)
                from clan_offices import OFFICES
                allowed={f'{office.role}|{action}' for office in OFFICES for _,action in office.actions}
                for appointment,until in entry['office_cooldowns'].items():
                    assert appointment in allowed
                    number(until)
                assert (entry['rank']>0)==(state['member']==key)
        seen=set()
        for tile in data['tribes']:
            if checkpoint: checkpoint()
            coord(tile['coord']); key=tuple(tile['coord']); assert key not in seen; seen.add(key)
            if indexed_settlements is not None:
                assert key in indexed_settlements
            assert (1 if data['world_generation'] >= 3 else 2) <= len(tile['entries']) <= 4
            assert len({entry['name'] for entry in tile['entries']}) == len(tile['entries'])
            for tribe in tile['entries']:
                assert isinstance(tribe['name'],str) and all(isinstance(t,str) for t in tribe['Traits'])
                identity=tribe.get('identity')
                assert isinstance(identity,dict)
                if identity is not None:
                    assert identity['name']==tribe['name']
                    for field in ('surname','region','village'):
                        assert isinstance(identity[field],str) and 0<len(identity[field])<=200
                    from clan_offices import BY_ROLE
                    assert len(identity['members'])==len(BY_ROLE)
                    assert len({person['name'] for person in identity['members']})==len(BY_ROLE)
                    assert {person['role'] for person in identity['members']}==set(BY_ROLE)
                    for person in identity['members']:
                        assert isinstance(person['role'],str)
                        assert person['name'].startswith(identity['surname']+' ')
                integer(tribe['Population'],0,10**30)
                population=VillagePopulation.from_state(tribe['population'],identity)
                assert population.total == tribe['Population']
                assert population.seed == f'{data["economy_seed"]}:{key}:{tribe["name"]}'
                market=TribeMarket(tribe['specialty'],tribe['rank'],tribe['rarity'])
                state=tribe['market']
                from payroll import validate as validate_payroll
                validate_payroll(state['payroll'])
                from monthly_prices import validate as validate_prices
                validate_prices(state['monthly_prices'],state['goods'])
                from payroll import validate_orders
                validate_orders(state['household_orders'],state['goods'])
                integer(state['storage_capacity'],120000,10**32)
                market.storage_capacity = state['storage_capacity']
                market.goods = copy.deepcopy(state['goods'])
                market.bind_population(population,state=state['resident_gu'],seed_stock=False)
                integer(state['last_day'],0,int(local['economy_time']//86400))
                assert population.day == state['last_day']
                if data.get('simulation_policy','daily')=='monthly':
                    book=state['monthly_prices']
                    assert book is not None and book['month']==state['last_day']//30
                    assert state['payroll'] is not None
                    assert all(name in book['goods'] and order['price']==book['goods'][name][1]
                               for name,order in state['household_orders'].items())
                number(state['primeval_stones'])
                integer(state['household_interval'],1,360)
                integer(state['household_last_trade'],0,state['last_day'])
                integer(state['household_next_trade'],0,10**30)
                if state['household_interval']>1:
                    assert state['household_next_trade']>state['last_day']
                assert isinstance(state['household_pantry'],dict)
                for material,amount in state['household_pantry'].items():
                    assert material in state['goods']
                    integer(amount,0,10**30)
                assert set(market.production)<=set(state['goods'])
                for name, entry in state['goods'].items():
                    item(entry); assert name==entry['item'] and entry['amount']<=market.capacity
                for name, progress in state['production_progress'].items():
                    assert name in market.production
                    integer(progress,0,market.production_periods.get(name,1)-1)
                assert isinstance(state['gu_progress'],dict)
                for name,progress in state['gu_progress'].items():
                    assert name in state['goods']
                    entry = state['goods'][name]
                    assert entry['category'] == market.specialty and 1 <= entry['rank'] <= 3
                    assert entry['rarity'] == 'Common' or name == market.product['item']
                    integer(progress,0,10**30)
        if indexed_settlements is not None:
            assert seen == indexed_settlements
        from world_state import validate_ledgers
        validate_ledgers(data, checkpoint=checkpoint)
        if checkpoint: checkpoint()
        from progression_state import validate_progression
        validate_progression(data)
        if checkpoint: checkpoint()
        from gu_state import validate_gu
        validate_gu(data)
        if 'wild' in data:
            from wilderness import validate as validate_wild
            from clans import clan_key
            validate_wild(data['wild'],{clan_key(tuple(t['coord']),e['name'])
                          for t in data['tribes'] for e in t['entries']})
            from territory import validate as validate_land
            validate_land(data['wild'],set(data['wild']['districts']),data['economy_seed'],rows,columns)
        if checkpoint: checkpoint()
        return data
    except SaveError: raise
    except (KeyError, TypeError, ValueError, AssertionError, IndexError, OverflowError, AttributeError) as exc:
        raise SaveError('This save is damaged or incomplete. Your current game has not been changed.') from exc


def read_save(path, *, checkpoint=None):
    from save_codec import decode_disk, SaveCodecError
    try:
        if checkpoint: checkpoint()
        with Path(path).open('rb') as handle:
            if os.fstat(handle.fileno()).st_size > MAX_SAVE_BYTES:
                raise SaveError('Save file is too large.')
            compressed = handle.read(2) == b'\x1f\x8b'
            handle.seek(0)
            reader = gzip.GzipFile(fileobj=handle, mode='rb') if compressed else handle
            try:
                decoded = bytearray()
                while True:
                    if checkpoint: checkpoint()
                    chunk = reader.read(min(262144, MAX_DECODED_SAVE_BYTES-len(decoded)+1))
                    if not chunk:
                        break
                    decoded.extend(chunk)
                    if len(decoded) > MAX_DECODED_SAVE_BYTES:
                        raise SaveError('Decoded save exceeds the supported size limit.')
            finally:
                if compressed:
                    reader.close()
        if checkpoint: checkpoint()
        data = json.loads(decoded)
        del decoded
        if checkpoint: checkpoint()
        data = decode_disk(data,checkpoint=checkpoint)
        return validate(data, checkpoint=checkpoint)
    except SaveCodecError as exc:
        raise SaveError(str(exc)) from exc
    except (OSError, EOFError, UnicodeError, json.JSONDecodeError, zlib.error) as exc:
        raise SaveError(f'Cannot read save: {exc}') from exc


def _json_chunks(data):
    """Encode incrementally, keeping buffers bounded even for large populations."""
    if isinstance(data['terrain'],dict):
        from save_codec import compact_chunks, SaveCodecError
        try:
            yield from compact_chunks(data,max_bytes=MAX_DECODED_SAVE_BYTES)
        except SaveCodecError as exc:
            raise SaveError(str(exc)) from exc
        return
    encoder = json.JSONEncoder(ensure_ascii=False, allow_nan=False, separators=(',', ':'))
    pending = bytearray()
    size = 0
    for part in encoder.iterencode(data):
        encoded = part.encode('utf-8')
        size += len(encoded)
        if size > MAX_DECODED_SAVE_BYTES:
            raise SaveError('This world exceeds the decoded save limit. The previous save is unchanged.')
        pending.extend(encoded)
        if len(pending) >= 65536:
            yield bytes(pending)
            pending.clear()
    if pending:
        yield bytes(pending)


def write_save(path, data):
    data = validate(data)
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    temporary=None
    try:
        chunks = iter(_json_chunks(data))
        initial, size = [], 0
        for chunk in chunks:
            initial.append(chunk)
            size += len(chunk)
            if size >= COMPRESSION_THRESHOLD:
                break
        compressed = isinstance(data['terrain'], dict) or size >= COMPRESSION_THRESHOLD
        with tempfile.NamedTemporaryFile(mode='w+b',dir=path.parent,suffix='.tmp',delete=False) as handle:
            temporary=Path(handle.name)
            writer = (gzip.GzipFile(filename='', fileobj=handle, mode='wb', compresslevel=5, mtime=0)
                      if compressed else handle)
            try:
                for chunk in chain(initial, chunks):
                    writer.write(chunk)
                    if handle.tell() > MAX_SAVE_BYTES:
                        raise SaveError('This world exceeds the on-disk save limit. The previous save is unchanged.')
            finally:
                if compressed:
                    writer.close()
            handle.flush(); os.fsync(handle.fileno())
            if os.fstat(handle.fileno()).st_size > MAX_SAVE_BYTES:
                raise SaveError('This world exceeds the on-disk save limit. The previous save is unchanged.')
        # The old save survives any failure before this atomic replacement.
        os.replace(temporary,path)
    finally:
        if temporary is not None and temporary.exists(): temporary.unlink()


def restore_world(game, data):
    loc=game.loc_sys
    checkpoint=getattr(loc,'_world_build_checkpoint',None)
    game.current_map=Map()
    from chunk_world import terrain_from_data
    game.world_options = copy.deepcopy(data.get('world_options'))
    game.simulation_policy = data.get('simulation_policy','daily')
    loc.population_multiplier = (game.world_options or {}).get('population_multiplier',1)
    game.current_map.terrain=terrain_from_data(data['terrain'])
    from mao_generator import restore_missing_river
    if data['world_generation'] < 5:
        game.current_map.terrain = restore_missing_river(
            game.current_map.terrain, data['economy_seed'], data['position'],
            (tuple(tile['coord']) for tile in data['tribes']), data['caravans']['routes'].values(),
            travel_version=data['travel_version'])
    game.current_map.player_pos=tuple(data['position'])
    game.cur_loc=game.current_map.player_pos
    loc.current_map=game.current_map; loc.place_coord=game.cur_loc
    loc.world_economy=WorldEconomy(data['economy_seed'], data['world_generation'],
                                   travel_version=data['travel_version'])
    loc.world_economy.attach(game.current_map.terrain)
    for key, value in data['local'].items():
        if key in LOCAL_FIELDS: setattr(loc,key,copy.deepcopy(value))
    loc.second,loc.minute,loc.hour=game.second,game.minute,game.hour
    loc.day,loc.month,loc.year=game.day,game.month,game.year
    loc.dtp=game.hours; loc.user_items=game.user_items
    for tile in data['tribes']:
        if checkpoint: checkpoint()
        entries=[]
        for tribe in tile['entries']:
            market=TribeMarket(tribe['specialty'],tribe['rank'],tribe['rarity'])
            for key in MARKET_FIELDS: setattr(market,key,copy.deepcopy(tribe['market'][key]))
            market.simulation_policy = game.simulation_policy
            market.bind_population(VillagePopulation.from_state(tribe['population'],copy.deepcopy(tribe['identity'])),
                                   state=tribe['market']['resident_gu'],seed_stock=False)
            entries.append({'name':tribe['name'],'identity':copy.deepcopy(tribe.get('identity')),'Population':tribe['Population'],'Traits':tribe['Traits'][:],'market':market})
        loc.tiles_col[tuple(tile['coord'])]=entries
    loc.caravans.restore(data['caravans'])
    if checkpoint: checkpoint()
    game.missions.restore(data['missions'])
    game.teams.restore(data['teams'])
    game.gu.restore(data['gu'])
    game.wild = copy.deepcopy(data.get('wild'))
    if game.wild:
        from territory import sync_exports
        sync_exports(game)
    if not loc.caravans.world_active:
        loc.caravans.bootstrap()
    for coord,entries in loc.tiles_col.items():
        for tribe in entries:
            tribe['market'].imports_caravan_only = loc.caravans.world_active
            tribe['market'].market_city = coord in loc.world_economy.hubs
    game.coins=loc.user_coins
    loc.caravans.reset_settlement_calendar()
