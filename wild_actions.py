"""One timed expedition per order. Draws and inspections have no side effects."""
import field_combat as field
from animals import ANIMALS
from clan_offices import occupied_time
from cultivation import rank_of
from naming import stable_number
from wilderness import SITES, add_item, king_rank, log, reduce_pack

POINTS = ((273,230),(-320,-196))


health = field.health


def hunt(game,key,d,ident,formation):
    a,p = ANIMALS[ident],d['packs'][ident]
    rank = p['rank']
    hp = health(game)
    team = game.teams.ready(key)[0]
    foe = max(1,a.hp*rank**2-p['wound'])
    pursuit = formation=='Pursuit'
    lines = [formation+(' · five-person group' if team else ' · solo')]
    support,cover=field.party_support(game,key,game.teams.player['members']) if team else (0,0)
    if team:lines.append(f'Companions · +{support} attack within 8 m · +{cover} defense')
    bleed = 0
    engine = game.gu
    seed = f"{key}/{ident}/{p['leader']}/{field.now(game)}"
    exposed = []
    from stat_registry import preview, matchup, contact, profile
    group = engine.ready_group()
    sense = preview(game,group)['stats']
    encounter = contact(sense,dict(detection=5,concealment=12 if a.trait=='ambush' else 0))
    if encounter=='hidden':
        return 'Both sides lost the trail.',1
    distance = 0 if encounter=='surprised' else (8 if a.habitat=='Grassland' else 4)
    if encounter=='ambush':
        lines.append('Concealment secured an opening strike.')
    progress = 0
    for turn in range(1,13):
        plan = preview(game,group,distance=distance)
        stats = plan['stats']
        from stat_registry import round_terms
        strikes,progress,cost=round_terms(plan,progress,turn==1,int(turn==1 and encounter=='ambush'))
        if not engine.spend(cost):
            lines.append('Insufficient essence. All sustained effects end. Switching to body attacks.')
            group = []
            plan = preview(game,distance=distance)
            stats = plan['stats']
            strikes,progress = 1,0
        active = []
        for uid in group:
            w = engine.state['worms'][uid]
            if w['definition'] in plan['inactive']:
                continue
            ability = profile(w['definition'],w['rank'])
            uses = strikes if ability.activation in ('linked','strike') else 1
            if not uses:
                continue
            w['uses'] += uses
            if uid!=engine.state['vital']:
                exposed.append(uid)
            name = engine.spec(uid)['name']
            if ability.linked_pct:
                name += f' combo +{ability.linked_pct:g}%'
            active.append(name)
        threat = a.power*rank**2
        if p['gu']:
            threat *= 1.15
        if a.trait=='pack':
            threat += min(50,p['count']//8)
        if turn==1 and (a.trait=='charge' or encounter=='surprised'):
            threat *= 1.6
        if distance:
            threat *= .5
        defense = stats['defense']+(25 if formation=='Shield' else 0)+cover
        if a.habitat=='River' and not team:
            defense = max(0,defense-8)
        power = stats['attack']+(support if distance<=8 else 0)
        if formation=='Shield':
            power *= .75
        if pursuit:
            power *= 1.3
            threat *= 1.3
        beast = dict(attack=threat,accuracy=90,defense=a.hp*rank if a.trait=='armored' else 0,
                     evasion=15 if a.trait=='swift' else 5)
        player = dict(stats,attack=power,defense=defense)
        outgoing,incoming = matchup(player,beast),matchup(beast,player)
        hits = sum(stable_number(f'{seed}/{turn}/{j}')%100<outgoing['hit'] for j in range(strikes))
        dealt = min(foe,hits*outgoing['damage'])
        foe -= dealt
        taken = incoming['damage'] if foe and stable_number(f'{seed}/{turn}/beast')%100<incoming['hit'] else 0
        hp = max(0,hp-taken-bleed)
        lines.append(f"{turn} · {distance:g} m · {', '.join(active) or 'Body'} +{dealt} / −{taken+bleed} HP")

        if taken>=14 or (taken and a.trait=='venom'):
            bleed += 2
        if not hp or not foe or (not pursuit and hp<=35):
            break
        if a.trait=='swift' and turn>=3 and not pursuit and stats['speed']<6:
            lines.append('The quarry escaped.')
            break
        # Approach when out of reach, otherwise use mobility to kite.
        closing = 4+stats['speed'] if distance>stats['reach'] else max(1,8-stats['speed'])
        distance = max(0,distance-closing)
    if not hp and pursuit:
        game.wild['dead'] = True
        if hasattr(game,'root'):
            game.root.after_idle(game.show_character)
        lines.append('You died in pursuit. Open Character to continue.')
    elif not hp:
        hp = 1
        lines.append('Emergency withdrawal. Recover before another hunt.')
    if pursuit and hp<25 and exposed and stable_number(seed)%3==0:
        uid = exposed[-1]
        lines.append(engine.spec(uid)['name']+' destroyed.')
        engine.remove(uid)
    if foe or not hp:
        p['wound'] = max(0,a.hp*rank**2-max(1,foe))
        lines.append(f"Leader remaining HP {foe}.")
    else:
        symbiont = p['gu']
        n = reduce_pack(p,1)
        for path,amount in a.drops(n):
            add_item(game,path,amount)
        lines.append(f"Recovered {a.meat} food and {a.materials} {a.path} materials.")
        if symbiont and stable_number(seed)%100<40:
            engine.acquire(symbiont)
            lines.append('Captured unrefined '+engine.data['worms'][symbiont]['name']+'.')
        p.update(wound=0,leader=p['leader']+1,rank=max(1,king_rank(p['count'])-1),gu='')
        d['pressure'] = max(0,d['pressure']-rank*5)
        d['tide'] = d['pressure']>=48
        if d['bounty']==ident:
            market = game.loc_sys.caravans.market(key)
            reward = min(int(market.primeval_stones),rank*4)
            market.primeval_stones -= reward
            game.loc_sys.primeval_stones += reward
            d['bounty'] = None
            lines.append(f"Bounty paid · {reward} stones.")
    (field.state(game) or game.wild).update(hp=hp,hp_at=field.now(game))
    return '\n'.join(lines),turn*60


def order(game,key,action,target=None,formation='Balanced'):
    world,loc = game.wild,game.loc_sys
    d = world['districts'][key]
    if world['dead']:
        return 'You died. Load a save or start a new life.'
    if loc.ttt or field.active(game) or game.missions.active:
        return 'Finish the current journey, battle or contract first.'
    if not game.aperture['awakened'] or (game.academy['status']!='Legacy' and not game.academy['field_done']):
        return 'Complete the supervised academy patrol first.'
    rank = rank_of(game.rea)
    if not 1<=rank<=5:
        return 'Only mortal Gu Masters can enter.'
    seconds = 3600
    point = (0,0)
    if action=='hunt':
        p = d['packs'][target]
        if not p['count'] or health(game)<36:
            return 'No quarry remains or your health is below 36.'
        if formation not in ('Balanced','Shield','Pursuit'):
            raise ValueError(formation)
        world['formation'] = formation
        point = p['coord']
        message,extra = hunt(game,key,d,target,formation)
        seconds += extra
    elif action=='contest':
        from roaming_masters import contest
        message = contest(game,d)
    elif action=='gather':
        site = d['sites'][target]
        point = POINTS[target]
        name,path = SITES[site['kind']]
        if site['owner']!=key:
            return 'The occupying clan controls access.'
        if not site['stock'] or rank<site['rank']:
            return 'Depleted or above your rank.'
        n = min(3,site['stock'])
        site['stock'] -= n
        if path:
            add_item(game,path,n,site['rank'],site['rarity'])
        else:
            loc.primeval_stones += n
        message = f"{name} · gained {n} "+(f"R{site['rank']} {site['rarity']} {path} materials." if path else 'primeval stones.')
    elif action=='scout' and d['secret']==0:
        d['scouts'] += 1
        d['secret'] = int(d['scouts']>=2+d['seed']%3)
        seconds *= 4
        message = 'Hidden inheritance discovered!' if d['secret'] else 'Found another trace. Scout again.'
    elif action in ('life','aptitude'):
        from mortal_life import claim
        message = claim(game.character,d,action)
        if d['secret'] != 2:
            return message
    elif action in ('worm','stores') and d['secret']==1:
        d['secret'] = 2
        ident = ANIMALS[next(iter(sorted(d['packs'])))].gu
        spec = game.gu.data['worms'][ident]
        if action=='worm':
            game.gu.acquire(ident)
            message = 'Recovered unrefined '+spec['name']+'.'
        else:
            add_item(game,spec['path'],12,spec['rank'],spec['rarity'])
            loc.primeval_stones += 8
            message = 'Recovered 8 stones and 12 feeding materials for '+spec['name']+'.'
    elif action in ('Defense','Expansion'):
        if (game.clans or {}).get('member')!=key or loc.primeval_stones<5:
            return 'Only clan members can contribute. Requires five stones.'
        loc.primeval_stones -= 5
        loc.caravans.market(key).primeval_stones += 5
        d['council'][int(action=='Expansion')] += 3
        message = action+' gained three votes.'
    elif action=='watch' and d['pressure']:
        d['pressure'] = max(0,d['pressure']-15)
        d['tide'] = d['pressure']>=48
        d['guard'] = min(50,d['guard']+10)
        message = 'Guard shift completed. Road pressure fell.'
        seconds *= 6
    else:
        return 'This opportunity is no longer available.'
    if not world['dead']:
        occupied_time(game,seconds+10*sum(map(abs,point)),trading=False)
    log(game,message)
    return message

