"""Mortal time is measured from the beginning of a life in world seconds."""
from simulation_schedule import DAY
from naming import stable_number
from cultivation import grade

YEAR = 360*DAY


def lifetime_end(profile):
    if not profile or 'age_at_start' not in profile:
        return None
    years = 100 + profile.get('lifespan_gained',0) - profile.get('lifespan_spent',0)
    return (years-profile.get('entry_age',profile['age_at_start']))*YEAR + profile.get('started_at',0)


def opportunity(district):
    # One roll per district, independent of the order of exploration.
    roll = stable_number(f"legacy/{district['seed']}") % 10000
    if roll < 10:
        return 'life', 'Use Hundred Year Lifespan Gu'
    if roll < 210:
        return 'aptitude', 'Receive aperture treatment (+5 aptitude, up to 99%)'
    return None, ''


def claim(profile,district,choice):
    kind,label = opportunity(district)
    if not profile or district['secret'] != 1 or not kind or choice != kind:
        return 'No such opportunity.'
    if choice == 'life':
        profile['lifespan_gained'] = profile.get('lifespan_gained',0)+100
    else:
        if profile['aptitude'] >= 99:
            return 'Already at maximum ordinary aptitude.'
        profile['aptitude'] = min(99,profile['aptitude']+5)
        profile['aptitude_choice'] = grade(profile['aptitude'])+' grade'
    district['secret'] = 2
    return label+' · inheritance consumed.'


def age(profile,now):
    return profile.get('entry_age',profile.get('age_at_start',profile.get('age',15))) + (int(now)-profile.get('started_at',0))//YEAR


def nearby(game):
    r,c = game.cur_loc
    def distance(key):
        x,y = map(int,key.split(':',1)[0].split(','))
        return abs(x-r)+abs(y-c),key
    return sorted(game.wild['districts'],key=distance)


def succeed(game,key,slot=None,name='Wanderer'):
    from academy import legacy
    from character import make_character, APPEARANCE
    from cultivation import sync
    from gu import initial
    from aperture import initial as sea
    from employment import initial as job
    from player_schedule import initial as schedule
    from stat_registry import profile
    from clans import ensure_clans
    from copy import deepcopy
    world,loc = game.wild,game.loc_sys
    if world.get('rules',{}).get('death','Succession')!='Succession':
        raise ValueError('This world does not allow succession.')
    if not world['dead'] or slot not in (None,'outsider','captain'):
        raise ValueError('This life has not ended or the selection is invalid.')
    district = world['districts'][key]
    npc = district[slot] if slot else None
    if npc and not npc['alive']:
        raise ValueError('This Gu Master is no longer alive.')
    now = int(loc.economy_time)
    coord = tuple(map(int,key.split(':',1)[0].split(',')))
    tribe = loc.caravans._villages[key]
    appearance = {k:v[0] for k,v in APPEARANCE.items()}
    new = make_character(npc['name'] if npc else name,15,'Unspecified',appearance,
                         'Mortal family',aptitude=npc['aptitude'] if npc else 'Random')
    new.update(home_clan=tribe['name'],home_village=tribe['identity']['village'],
               started_at=now,entry_age=npc['age'] if npc else 15,
               lifespan_gained=npc['years_gained'] if npc else 0)
    if game.missions.active:
        game.missions.abandon('The previous life ended.')
    game.missions.cooldowns.clear()
    game.missions.history.clear()
    game.teams.player = None
    for village in game.teams.villages.values():
        village.get('standings',{}).pop('Player',None)
    game.teams.cache.clear()
    game.teams.standing_cache.clear()
    game.teams._workforce_generation += 1
    game.teams._planning_token = None
    game.character,game.nm,game.gs = new,new['name'],new['gender']
    game.rea,game.cue = (npc['level'],npc['cue']) if npc else (1,0)
    game.aperture = deepcopy(npc['sea']) if npc else sea(game)
    game.academy = legacy()
    game._opening_guided = False
    game.gu.state = dict(initial(now),markets=game.gu.state['markets'])
    game.user_items.clear()
    if npc:
        from wilderness import add_item
        add_item(game,'Food path',npc['rations'])
        for item in npc['cargo']:
            add_item(game,item['category'],item['amount'],item['rank'],item['rarity'])
        npc['cargo'] = []
        npc['alive'] = False
        npc['goal'] = 'Joined the player'
        if not npc['starved']:
            uid = game.gu.acquire(npc['gu'],True)
            spec = game.gu.spec(uid)
            game.gu.state.update(vital=uid,vital_chosen=True)
            if profile(npc['gu']).activation != 'outside':
                game.gu.state['loadout'][spec['slot']] = uid
            add_item(game,spec['path'],npc['food'],spec['rank'],'Common')
    from holdings import personal
    world.pop('reports',None)
    world['land']={k:r for k,r in world['land'].items() if not personal(r['owner'])}
    for district in world['districts'].values():
        district.pop('steward',None)
        district.pop('allocation',None)
        district.pop('shares',None)
    game.psc = game.clans = None
    game.sr = game.rp = game.rwsi = 0
    ensure_clans(game)
    loc.working = loc.renting = False
    loc.ctr = loc.ct = loc.ttt = loc.trv_r_time = 0
    loc.fmw = loc.ch_plc = None
    loc.ch_col = ''
    loc.employment = job()
    loc.primeval_stones = npc['stones'] if npc else 10
    game.hours = loc.dtp = [3]*6+[4]+[0]*8+[1]*6+[4]+[2]*2
    game.daily_schedule = schedule(game,'Cultivation day')
    game.daily_schedule['enabled'] = True
    world.update(dead=False,hp=min(npc['hp'],50 if npc['hurt']>world['month'] else 100) if npc else 100,
                 hp_at=now,formation='Balanced')
    sync(game)
    game.arrive_with_caravan(coord,key)
    game.refresh_stats()


def panel(game):
    from tkinter import ttk, simpledialog
    frame = game.open_overlay('END OF LIFE',scroll=True)
    order = nearby(game)
    years = age(game.character or {},game.loc_sys.economy_time)
    ttk.Label(frame,text=f'{game.nm} · Age {years} · {game.step}',padding=12).pack(anchor='w')
    rule=game.wild.get('rules',{}).get('death','Succession')
    if rule!='Succession':
        if rule=='Permanent' and getattr(game,'save_path',None):game.save_game()
        ttk.Label(frame,text='This life has ended.' if rule=='Permanent' else 'Load an earlier save from the main menu.').pack()
        if game.controller:ttk.Button(frame,text='Main menu',command=game.controller.main_menu).pack()
        return
    ttk.Label(frame,text='The world continues at the current date. Personal assets stay behind.').pack(anchor='w')
    def start(key,slot=None):
        name = None
        if not slot:
            name = simpledialog.askstring('New life','Name (1–40 characters)',parent=frame)
            if not name or not 1<=len(name.strip())<=40:
                return
        game.close_overlay()
        succeed(game,key,slot,name)
        game.show_character()
    ttk.Button(frame,text='Begin at Rank 1 · independent',command=lambda:start(order[0])).pack(anchor='w',pady=8)
    choices = [(key,slot) for key in order[:6] for slot in ('captain','outsider')
               if game.wild['districts'][key][slot]['alive']]
    for key,slot in choices[:6]:
        actor = game.wild['districts'][key][slot]
        label = f"Continue as {actor['name']} · {actor['role']} · Rank {actor['rank']} · age {actor['age']}"
        ttk.Button(frame,text=label,command=lambda k=key,s=slot:start(k,s)).pack(anchor='w',pady=2)
    leave = game.controller.main_menu if getattr(game,'controller',None) else game.root.destroy
    ttk.Button(frame,text='End run',command=leave).pack(anchor='w',pady=10)
