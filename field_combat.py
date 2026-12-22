"""Saved, deterministic academy encounters using the existing people and Gu.

Only a player's current encounter and four wounded companions need detail.
Drawing a panel never advances a fight, heals anyone, creates loot or pays it.
"""
import math
from animals import WOLF

from economy import DAY, resource
from naming import stable_number


TELEGRAPHS = ('circling', 'lunging', 'recovering')
CHOICES = ('strike', 'guard', 'counter', 'gu', 'retreat', 'scout')


def initial():
    return dict(version=1, sparred=False, cleared=False, hp=100, hp_at=0,
                pack=3, pack_hp=3*WOLF.hp, attempt=0, battle=None, wounds={}, notice='',
                exams=[], wild_packs=[2*WOLF.hp]*2, npc_history=[])


def state(game):
    return getattr(game, 'academy', {}).get('journey')


def active(game):
    value = state(game)
    return bool(value and value['battle'] and value['battle']['status'] == 'active')


def now(game):
    return int(game.loc_sys.economy_time)


def health(game):
    wild = getattr(game,'wild',None)
    if wild and wild['dead']:
        return 0
    value = state(game) or wild
    if value is None:
        return 100
    if active(game): return value['battle']['hp']
    gain = 0 if active(game) else max(0, now(game)-value['hp_at'])//1800
    return min(100, value['hp']+gain)


def injured(game, key, at=None):
    value = state(game)
    if not value or key != game.academy['home']:
        return ()
    at = now(game) if at is None else at
    return tuple(int(serial) for serial, until in value['wounds'].items() if until > at)


def can_student_accept(game, offer):
    value = state(game)
    return bool(value and offer['clan'] == game.academy['home'] and offer['rank'] <= 1
                and (offer.get('student_patrol') or value['cleared']
                and offer['kind'] in ('watch', 'repair', 'provisions', 'discovery', 'patrol')))


def student_offer(game):
    """One supervised posting; its reward still comes from the real treasury."""
    value = state(game)
    if not value or value['cleared'] or game.academy['lesson'] < 7 or not value['sparred']:
        return None
    here = game.missions.here()
    if here is None or here[0] != game.academy['home'] or game.missions.active:
        return None
    key, tribe = here
    host = tribe['market'].population.officeholder('Guard captain')
    if host is None or tribe['market'].primeval_stones < 10:
        return None
    return dict(id=f'{key}|hall|academy-patrol', hall=True,
                student_patrol=True, clan=key, coord=list(game.cur_loc), clan_name=tribe['name'],
                kind='watch', title='Supervised patrol: wolf tracks',
                reason='Prepare your loadout and visit the trail with four classmates. Combat resolves automatically. Return here for payment.',
                reward=10, merit=10, issuer=host['id'], role='Guard captain',
                deadline=now(game)+7*DAY, rank=1, hours=1, duration=1,
                member=True, security_gain=10)


def _begin(game, mode, enemy, power, hp, mission=None, term=0):
    value = state(game)
    if active(game):
        return 'Finish your current encounter first.'
    value['hp'], value['hp_at'] = health(game), now(game)
    value['battle'] = dict(mode=mode, enemy=enemy, power=power, enemy_hp=hp,
                           enemy_max=hp, round=0, status='active', mission=mission,
                           hp=100 if mode == 'spar' else value['hp'], log=[], scouted=False,term=term)
    return resolve(game)


def resolve(game):
    battle=state(game)['battle']
    while active(game):
        if battle['round']>=100:return _retreat(game,'Both sides are exhausted.')
        before=battle['round']
        result=turn(game,'gu')
        if active(game) and battle['round']==before:
            result=turn(game,'strike')
    return f"{battle['enemy']} · {battle['round']} rounds · {battle['hp']} HP remaining. {result}"



def start_spar(game):
    from academy import context
    ctx, message = context(game)
    if ctx is None:
        return message
    early_practical=game.academy.get('opening') and all(game.gu.state['school'][key] for key in ('claimed','refined','fed','used'))
    if state(game) is None or game.academy['lesson'] < 4 and not early_practical:
        return 'Learn aperture practice and Gu handling first.'
    if not game.gu.ready_group():
        return 'Refine, feed and ready your academy Gu before the supervised spar.'
    term = min(12,max(0,(now(game)-game.academy['enrolled'])//(30*DAY)))
    pop = ctx[1]['market'].population
    candidate = next((c.first for c in pop.cohorts if c.job == 'Academy student' and c.rank),None)
    partner = pop.resident(candidate)['name'] if candidate is not None else ctx[2]['name']
    return _begin(game, 'spar', partner, 28+term,72+term*3,term=term)


def start_patrol(game):
    value = state(game)
    mission = game.missions.active
    if value is None or not mission or not mission.get('student_patrol'):
        return 'Accept the supervised patrol at your home Mission Board.'
    if active(game):
        return 'Your encounter is waiting in the Journal.'
    if health(game) < 35 or injured(game, mission['clan']):
        return 'Recover at the academy or inn before exposing the group to another fight.'
    from village_missions import coordinate_for_place
    if game.loc_sys.ttt or coordinate_for_place(game.loc_sys.cur_plc) != tuple(mission['local_site']):
        return 'Travel to the marked wolf trail before investigating.'
    game.missions._begin_work()
    if value['pack'] == 0:
        return game.missions._work_succeeded('The wolf trail is clear. Return with your patrol report.')
    return _begin(game, 'patrol', f'{value["pack"]} ordinary wolves', WOLF.power,
                  value['pack_hp'], mission['id'])


def exchange(hp, enemy_hp, *, power, enemy_power, choice, telegraph, seed, defense=0):
    """Shared combat arithmetic, without UI, random globals or per-Gu scripts."""
    roll = stable_number(f'{seed}:{choice}') % 5
    attack, exposure = {'strike':(.24,.27), 'guard':(.13,.09),
                        'counter':(.38,.08) if telegraph == 'lunging' else (.15,.33),
                        'gu':(.38,.21)}[choice]
    damage = max(4, int(power*attack)+roll) if power else 0
    from stat_registry import matchup
    covered=matchup(dict(attack=enemy_power,accuracy=100),dict(defense=defense,evasion=0))
    incoming=max(1,int(covered['damage']*exposure/.4))
    enemy_hp = max(0, enemy_hp-damage)
    hp = max(0, hp-(incoming if enemy_hp else 0))
    return hp, enemy_hp, damage, incoming if enemy_hp else 0


def party_support(game,key,serials):
    """Project the same personal equipment used in resident sparring, without advancing careers."""
    from resident_life import get,practice,equip
    from stat_registry import preview
    market=game.loc_sys.caravans.market(key)
    pop=market.population
    attack=defense=0
    for serial in serials:
        person=pop.resident(serial)
        if not person or not person['rank'] or not market.resident_gu.ready(serial):continue
        row=get(pop,person,save=False)
        if row['hurt']>now(game):continue
        actor=practice(row,now(game),resting=bool(pop.unfed))
        report=equip(actor,person,row)
        stats=report['stats']
        if stats['energy']+1e-9<stats['upfront']+report['upkeep']+report['strike']:
            stats=preview(actor)['stats']
        # Supporting a formation grants a fraction of each fighter's own stats.
        attack+=stats['attack']*stats['tempo']*.15
        defense+=stats['defense']*.15
    return round(attack),round(defense)


def intent(battle):
    if battle['mode']=='spar' and not battle.get('term'):
        return TELEGRAPHS[battle['round']%3]
    seed=f"{battle['enemy']}:{battle.get('term',0)}:{battle['round']}"
    return TELEGRAPHS[stable_number(seed)%len(TELEGRAPHS)]


def turn(game, choice):
    value = state(game)
    if not active(game) or choice not in CHOICES:
        return 'There is no active encounter for this action.'
    battle = value['battle']
    mission = game.missions.active if battle['mode'] == 'patrol' else None
    if battle['mode'] == 'patrol' and (not mission or mission['id'] != battle['mission']):
        battle['status'] = 'ended'
        return 'The assignment has ended. Return to the hall.'
    if mission:
        ready, message = game.teams.ready(mission['clan'])
        if not ready:
            return _retreat(game, message)
    if choice == 'retreat':
        return _retreat(game, 'The group withdraws together.')
    if choice == 'scout':
        if battle['round'] or battle['scouted']:
            return 'Scouting is available once, before the first exchange.'
        battle['scouted'] = True
        battle['log'].append('Scouted the approach: counter lunges; use an opening while the enemy recovers.')
        return 'Approach scouted. Your group gains a small coordination bonus.'
    if mission and now(game)+60 > mission['deadline']:
        return _retreat(game, 'There is not enough time left for another exchange before the contract deadline.')
    power = game.gu.body_power()
    if choice == 'gu':
        ready, message, power = game.gu.activate_combat(required=True)
        if not ready:
            return message
    bonus, defense = party_support(game,mission['clan'],mission.get('team',())) if mission else (0,0)
    telegraph = intent(battle)
    if choice=='gu':
        from stat_registry import matchup
        stats=game.gu.readiness()[0]['stats']
        defense+=stats['defense']
        hit=matchup(stats,dict(defense=0,evasion=5))['hit']
        if stable_number(f"{battle['enemy']}:{battle['round']}:hit")%100>=hit:
            power=0
            message+=' Missed.'

    hp, enemy_hp, dealt, received = exchange(battle['hp'],battle['enemy_hp'],
        power=power+bonus+5*int(battle['scouted']),enemy_power=battle['power'],choice=choice,telegraph=telegraph,
        seed=f'{battle["mission"]}:{battle["round"]}',defense=defense)
    battle.update(hp=hp,enemy_hp=enemy_hp,round=battle['round']+1)
    message = (message+' ' if choice=='gu' else '')+f'{choice.title()} · dealt {dealt}, received {received}.'
    if mission:message+=f' Group +{bonus} attack.'
    battle['log'] = (battle['log']+[message])[-10:]
    # One turn occupies one minute, using the same calendar and whole-world economy.
    from clan_offices import occupied_time
    game._field_turn = True
    try:
        occupied_time(game,60,trading=False)
    finally:
        game._field_turn = False
    if battle['mode'] == 'patrol':
        value.update(hp=max(10,hp),hp_at=now(game),pack_hp=enemy_hp,
                     pack=math.ceil(enemy_hp/WOLF.hp))
        if game.missions.active is not mission or battle['status'] != 'active':
            return value['notice'] or 'The assignment ended during the encounter. Return to the hall.'
        ready, message = game.teams.ready(mission['clan'])
        if not ready:
            return _retreat(game, message)
    if hp <= 0:
        return _retreat(game, 'Your classmates pull you out before your wounds become fatal.')
    if enemy_hp == 0:
        battle['status'] = 'won'
        from opening_story import spar_finished
        if battle['mode']=='spar':spar_finished(game,True)
        if battle['mode'] == 'spar':
            value['sparred'] = True
            message += ' Spar passed. Return to your instructor for the handling assessment.'
            term = battle['term']
            if term and term not in value['exams']:
                value['exams'].append(term)
                tribe = game.loc_sys.active_tribe(); market = tribe['market']
                paid = min(2,int(market.primeval_stones))
                market.primeval_stones -= paid; game.loc_sys.primeval_stones += paid
                message += f' Month {term} assessment recorded; academy prize {paid} primeval stones.'
        else:
            # Three existing wolves yield three carcasses exactly once. The
            # ledger's zero pack HP prevents retries from recreating animals.
            for group, quantity in WOLF.drops(3):
                item = resource(group,amount=quantity)
                held = next((i for i in game.user_items if i['item'] == item['item']),None)
                if held: held['amount'] += quantity
                else: game.user_items.append(item)
            village = game.teams.villages[mission['clan']]
            village['security'] = min(100,village['security']+10)
            message = game.missions._work_succeeded(
                f'Wolf trail secured. Recovered {3*WOLF.meat} food units and {3*WOLF.materials} Strength-path beast materials from the pack.')
    value['notice'] = message
    game.refresh_stats()
    return message


def _retreat(game, reason):
    value = state(game); battle = value['battle']
    battle['status'] = 'retreated'
    if battle['mode'] == 'spar':
        from opening_story import spar_finished
        spar_finished(game,False)
        message = reason+' The practice stops safely; rest your essence and try again.'
    else:
        value.update(hp=max(10,battle['hp']-8),hp_at=now(game))
        mission = game.missions.active
        if mission:
            for serial in mission.get('team', ())[:2]:
                value['wounds'][str(serial)] = now(game)+6*3600
            message = game.missions._close(False,reason+' Reward returned to the treasury. '
                'Two companions need six hours to recover; surviving wolves remain at the site.')
        else: message = reason
    value['notice'] = message
    return message


def recover(game):
    if active(game):
        return 'Retreat or finish the encounter before resting.'
    if game.loc_sys.ttt or game.loc_sys.cur_plc not in ('Clan Academy','Local Inn'):
        return 'Visit the academy or inn to recover safely.'
    if state(game) is None:
        return 'No treatment is needed.'
    from clan_offices import occupied_time
    occupied_time(game,6*3600)
    value = state(game)
    value.update(hp=100,hp_at=now(game))
    value['wounds'] = {s:t for s,t in value['wounds'].items() if t > now(game)}
    return 'Recovered for six hours. Your group can return to duty when its injuries have healed.'


def finished(game, mission, success):
    value = state(game)
    if not value or not mission.get('student_patrol'):
        return
    value['attempt'] += 1
    if success:
        value['cleared'] = True
        game.academy['field_done'] = True
    if active(game) and value['battle']['mission'] == mission['id']:
        value['battle']['status'] = 'ended'


def npc_patrol(game, task):
    """Home patrols use the same exchanges against two finite countryside packs.

    The academy's first trail is reserved for its supervised group. Other home
    patrols meet separate, persistent packs; camera distance changes no outcome.
    """
    value = state(game); offer = task['offer']
    if value is None or offer['clan'] != game.academy['home'] or offer['kind'] != 'patrol':
        return True
    band = stable_number(offer['id']) % 2
    remaining = value['wild_packs'][band]
    if not remaining: return True
    market = game.loc_sys.caravans.market(offer['clan']); pop = market.population
    members = [pop.resident(s) for s in task['members']]
    members = [p for p in members if p and market.resident_gu.ready(p['serial'])]
    if len(members) < 3: return False
    power,cover=party_support(game,offer['clan'],task['members'])
    hp = 100
    turn_index = 0
    while hp > 25 and remaining and turn_index < 40:
        telegraph = TELEGRAPHS[turn_index % 3]
        choice = 'counter' if telegraph == 'lunging' else 'guard'
        hp,remaining,_,_ = exchange(hp,remaining,power=power,enemy_power=75,
            choice=choice,telegraph=telegraph,seed=f'{offer["id"]}:{turn_index}',defense=cover)
        turn_index += 1
    value['wild_packs'][band] = remaining
    success = remaining == 0
    at = task.get('work_end',now(game))
    if hp < 60:
        value['wounds'] = {s:t for s,t in value['wounds'].items() if t > at}
        value['wounds'][str(members[0]['serial'])] = at+6*3600
    if success:
        for group,quantity in WOLF.drops(2):
            entry = market.goods[resource(group)['item']]
            entry['amount'] = min(market.capacity,entry['amount']+quantity)
    value['npc_history'] = (value['npc_history']+[dict(time=at,group=task['group'],
        band=band,result='Cleared' if success else 'Retreated',remaining=remaining)])[-12:]
    return success


def validate(data, villages):
    """Cross-check the optional opening ledger against real missions and IDs."""
    value = data['player']['academy'].get('journey')
    if value is None:
        return
    def integer(v,lo=0,hi=10**30):
        assert type(v) is int and lo <= v <= hi
    assert value['version'] == 1
    for key in ('sparred','cleared'): assert type(value[key]) is bool
    assert isinstance(value['exams'],list) and len(value['exams']) <= 12
    assert len(set(value['exams'])) == len(value['exams'])
    for term in value['exams']:
        integer(term,1,min(12,(int(data['local']['economy_time'])-data['player']['academy']['enrolled'])//(30*DAY)))
    assert isinstance(value['wild_packs'],list) and len(value['wild_packs']) == 2
    for hp in value['wild_packs']: integer(hp,0,2*WOLF.hp)
    assert isinstance(value['npc_history'],list) and len(value['npc_history']) <= 12
    for row in value['npc_history']:
        integer(row['time'],0,int(data['local']['economy_time'])); integer(row['band'],0,1)
        integer(row['remaining'],0,2*WOLF.hp)
        assert row['result'] in ('Cleared','Retreated') and isinstance(row['group'],str)
    integer(value['hp'],0,100); integer(value['hp_at'],0,int(data['local']['economy_time']))
    integer(value['pack'],0,3); integer(value['pack_hp'],0,3*WOLF.hp); integer(value['attempt'])
    assert value['pack'] == math.ceil(value['pack_hp']/WOLF.hp)
    assert isinstance(value['notice'],str) and len(value['notice']) <= 4000
    home = data['player']['academy']['home']; assert home in villages
    pop = villages[home]['population']
    assert isinstance(value['wounds'],dict) and len(value['wounds']) <= 1024
    for serial, until in value['wounds'].items():
        assert serial.isdecimal() and str(int(serial)) == serial
        integer(int(serial),0,pop['next_id']-1); integer(until)
    battle = value['battle']
    if battle is not None:
        assert battle['mode'] in ('spar','patrol') and battle['status'] in ('active','won','retreated','ended')
        integer(battle['hp'],0,100); integer(battle['enemy_hp'],0,battle['enemy_max'])
        integer(battle['enemy_max'],1,max(120,3*WOLF.hp)); integer(battle['power'],1,100); integer(battle['round'])
        integer(battle['term'],0,min(12,(int(data['local']['economy_time'])-data['player']['academy']['enrolled'])//(30*DAY)))
        if battle['mode'] == 'patrol': assert battle['term'] == 0
        assert type(battle['scouted']) is bool and isinstance(battle['enemy'],str)
        assert isinstance(battle['log'],list) and len(battle['log']) <= 10
        assert all(isinstance(line,str) and len(line) <= 1000 for line in battle['log'])
        if battle['mode'] == 'patrol' and battle['status'] == 'active':
            mission = data['missions']['active']
            assert mission and mission.get('student_patrol') and battle['mission'] == mission['id']
            assert mission['clan'] == home and not mission['work_done']
            assert battle['enemy_hp'] == value['pack_hp']
            from village_missions import coordinate_for_place
            assert coordinate_for_place(data['local']['cur_plc']) == tuple(mission['local_site'])
        else: assert battle['mission'] is None or isinstance(battle['mission'],str)
        if battle['status'] == 'active':
            assert data['local']['ttt'] == 0 and data['local']['cur_col'] == villages[home]['name']
            assert battle['hp'] > 0 and battle['enemy_hp'] > 0
            if battle['mode'] == 'spar': assert data['local']['cur_plc'] == 'Clan Academy'
        if battle['status'] == 'won': assert battle['enemy_hp'] == 0
    mission = data['missions']['active']
    if mission and mission.get('student_patrol'):
        assert type(mission['student_patrol']) is bool and mission['kind'] == 'watch'
        assert mission['clan'] == home and mission.get('local_mission_version') == 1
        assert mission.get('team') == data['teams']['player']['members']
        assert not value['cleared']
    assert not value['cleared'] or data['player']['academy']['field_done']


# Native remote mission events use the trivial outcome only while these exact
# implementations are installed. Wrapped/custom encounters remain observable.
_STANDARD_NPC_PATROL = npc_patrol
_STANDARD_STATE = state
