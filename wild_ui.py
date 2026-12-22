"""Wilderness inspector shared by map pins and location toolbar."""
from tkinter import ttk, messagebox
from animals import ANIMALS
from simulation_time import time_action
from wild_actions import POINTS, health, order
from wilderness import TITLES, SITES
from resource_registry import material, capacity, renewal
from roaming_masters import load, capacity as pack_capacity


def pins(view):
    world = getattr(view.local.game,'wild',None)
    if not world or view.life.key not in world['districts']:
        return
    d = world['districts'][view.life.key]
    month_day = (view.local.economy_time/86400)%30
    for slot,sign in (('captain',1),('outsider',-1)):
        actor = d[slot]
        if not actor['alive'] or actor['trip']=='Village':
            continue
        day = month_day-(actor['departure'] or 0)
        distance = 320
        if actor['trip']=='Village road':
            distance = max(125,320-96*day)
        elif actor['trip']=='City road':
            distance = 125+100*(day-4)
        elif actor['trip']=='Returning':
            start = actor['travel_days']-3
            distance = 125+65*(day-start) if start==4 else 425-35*(day-start)
        view.pin((sign*int(distance),sign*92),'P' if sign==1 else 'R','#88d1ff' if sign==1 else '#f7cd76',
                 f"{actor['name']} · {actor['trip']}",'wild',slot)
    for ident,p in d['packs'].items():
        if p['count']:
            view.pin(p['coord'],str(p['rank']),'#fa9969',
                     f"{ident} · {ANIMALS[ident].name} × {p['count']}",'wild',ident)
    for i,s in enumerate(d['sites']):
        view.pin(POINTS[i],'S','#98d5ac',SITES[s['kind']][0],'wild',i)


@time_action
def show(local,target=None,result=''):
    view = local.village_view
    game = local.game
    world = getattr(game,'wild',None)
    key = getattr(view.life,'key',None)
    if not world or key not in world['districts'] or local.ttt:
        return
    d = world['districts'][key]
    view.mode.set('Wilderness')
    view._draw_dynamic()
    frame = local._local_panel('Wilderness')
    local._wild_selection = (target,result)
    options = {None:'District · council and scouting'}
    for slot in ('captain','outsider'):
        actor = d[slot]
        options[slot] = f"{actor['role']} · {actor['name']}"
    for ident,p in d['packs'].items():
        options[ident] = ('★ ' if ident==d['bounty'] else '')+ident+' '+ANIMALS[ident].name+' × '+str(p['count'])
    for i,s in enumerate(d['sites']):
        options[i] = f"R{s['rank']} {SITES[s['kind']][0]} · {s['stock']}/{capacity(s)}"
    chooser = ttk.Combobox(frame,state='readonly',values=list(options.values()),width=25)
    chooser.pack(fill='x',pady=3)
    chooser.current(list(options).index(target))
    chooser.bind('<<ComboboxSelected>>',lambda event:show(local,list(options)[chooser.current()]))
    lines = [f"Health {health(game)} · Essence {game.gu.energy():.1f}",
             f"Month {world['month']+1} · Danger {d['pressure']}/100"+(' · BEAST TIDE' if d['tide'] else '')]
    buttons = ttk.Frame(frame)
    buttons.pack(side='bottom',fill='x')
    ttk.Button(buttons,text='Close',command=local.hide_location_services).pack(side='bottom',fill='x')

    @time_action
    def execute(owner,action,formation):
        if getattr(view.life,'key',None)!=key or not frame.winfo_exists():
            return
        if formation=='Pursuit' and not messagebox.askyesno('Lethal pursuit',
                'No withdrawal. You can die or lose a non-vital Gu. Continue?',parent=frame):
            return
        local.hide_location_services()
        message = order(game,key,action,target,formation)
        view.refresh()
        if getattr(view.life,'key',None)==key:
            show(local,target,message)

    def button(label,action,formation='Balanced'):
        ttk.Button(buttons,text=label,command=lambda:execute(local,action,formation)).pack(fill='x')
    if world['dead']:
        lines.append('Your life ended. Open Character to continue.')
    elif target is None:
        if d['bounty']:
            lines.append('★ Hunt the leader · '+options[d['bounty']])
        from territory_ui import panel as territory_panel
        ttk.Button(buttons,text='Clan territory',command=lambda:territory_panel(game)).pack(fill='x')
        lines.append('Defense / Expansion votes · %d / %d'%tuple(d['council']))
        if d['war']:
            lines.append(f"Border conflict · {d['war']} months remaining")
        lines.append('Border rival · '+str(d['neighbor'] or 'None'))
        for actor in (d['captain'],d['outsider']):
            status = 'Departed' if actor['goal']=='Joined the player' else 'Dead' if not actor['alive'] else 'Wounded' if actor['hurt']>world['month'] else actor['trip']
            from cultivation import realm
            lines.append(f"{actor['role']} · {actor['name']} R{actor['rank']} · {actor['motive']} · {status} · "+('Gu lost' if actor['starved'] else game.gu.data['worms'][actor['gu']]['name']))
            lines.append(f"Age {actor['age']} · {realm(actor['level']).essence} · {actor['goal']}")
        rival = d['outsider']
        if rival['alive'] and rival['hurt']<=world['month'] and rival['trip']=='Field':
            button(f"Challenge rival · risk {5*rival['rank']} stones",'contest')
        lines.extend(d['report'])
        if d['secret']==0:
            button(f"Scout · 4h · {d['scouts']} traces",'scout')
        elif d['secret']==1:
            worm = ANIMALS[min(d['packs'])].gu
            lines.append('Inheritance · choose one reward.')
            button('Take '+game.gu.data['worms'][worm]['name'],'worm')
            button('Take 8 stones and feed','stores')
            from mortal_life import opportunity
            choice,label = opportunity(d)
            if choice and game.character:
                button(label,choice)
        else:
            lines.append('Inheritance claimed.')
        if d['pressure']:
            button('Guard the road · 6h','watch')
        for side in ('Defense','Expansion'):
            button('Back '+side+' · 5 stones',side)
    elif target in ('captain','outsider'):
        actor = d[target]
        destination = local.caravans.assignments.get(key,key) if actor['trip']=='City road' else key
        lines.extend([actor['name']+' · '+(actor['trip'] if actor['alive'] else 'Absent'),
                      f"District · {destination.split(':',1)[1]}",
                      f"Rations {actor['rations']} · Gu feed {actor['food']} · {actor['stones']:.2f} stones",
                      f"Pack {load(actor)}/{pack_capacity(actor)} · Bounty due {actor['bounty']}"])
        lines.extend(f"{i['amount']} × {i['item']}" for i in actor['cargo'])
        lines.extend(note for note in d['report'] if actor['name'] in note)
        if target=='outsider' and actor['trip']=='Field' and actor['alive'] and actor['hurt']<=world['month']:
            button(f"Challenge rival · risk {5*actor['rank']} stones",'contest')
    elif isinstance(target,int):
        s = d['sites'][target]
        lines.extend([f"Controlled by {s['owner']}",SITES[s['kind']][1] or 'Primeval stones',
                      f"{material(s)} · {s['rarity']}",
                      f"Recovers {renewal(s)[0]} every {renewal(s)[1]} mo · capacity {capacity(s)}" ])
        button('Gather up to 3 · 1h + travel','gather')
    else:
        p,a = d['packs'][target],ANIMALS[target]
        lines.extend([TITLES[p['rank']-1]+f" #{p['leader']} · {a.habitat} · {a.trait}",
            f"Food {p['food']}% · monthly change {p['delta']:+d}",
            f"Leader HP {a.hp*p['rank']**2-p['wound']} · {a.path}",
            'Wild Gu · '+(game.gu.data['worms'][p['gu']]['name'] if p['gu'] else 'None'),
            'Prey · '+(', '.join(ANIMALS[i].name for i in a.prey) or 'Forager'),
            'Ready groups join automatically. Hunts take 1h plus travel and combat.',
            'Your group withdraws automatically at low health. Check your loadout before leaving.'])
        from stat_registry import matchup
        report,cost,readiness=game.gu.readiness()
        stats=report['stats']
        target_stats=dict(defense=a.hp*p['rank'] if a.trait=='armored' else 0,evasion=15 if a.trait=='swift' else 5)
        projection=matchup(stats,target_stats)
        lines.append(f"{readiness} · Solo at 1 m with active Gu · {projection['hit']:g}% hit · {projection['damage']} damage per hit")
        if d['bounty']==target:
            lines.append(f"Leader bounty · up to {4*p['rank']} stones")
        button('Hunt · automatic combat','hunt')
    if result:
        lines.insert(0,result+'\n')
    local._local_text(frame,'\n\n'.join(lines),height=8)

