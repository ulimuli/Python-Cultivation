"""Wilderness inspector shared by map pins and location toolbar."""
from tkinter import ttk, messagebox
from animals import ANIMALS
from simulation_time import time_action
from wild_actions import POINTS, health, order
from wilderness import TITLES, SITES


def pins(view):
    world = getattr(view.local.game,'wild',None)
    if not world or view.life.key not in world['districts']:
        return
    d = world['districts'][view.life.key]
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
    for ident,p in d['packs'].items():
        options[ident] = ('★ ' if ident==d['bounty'] else '')+ident+' '+ANIMALS[ident].name+' × '+str(p['count'])
    for i,s in enumerate(d['sites']):
        options[i] = f"R{s['rank']} {SITES[s['kind']][0]} · {s['stock']}/30"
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
        lines.append('You died. Load a save or start a new life.')
    elif target is None:
        if d['bounty']:
            lines.append('★ Hunt the leader · '+options[d['bounty']])
        lines.append('Defense / Expansion votes · %d / %d'%tuple(d['council']))
        if d['war']:
            lines.append(f"Border conflict · {d['war']} months remaining")
        lines.append('Border rival · '+str(d['neighbor'] or 'None'))
        for actor in (d['captain'],d['outsider']):
            status = 'Dead' if not actor['alive'] else 'Wounded' if actor['hurt']>world['month'] else 'Ready'
            lines.append(f"{actor['role']} · {actor['name']} R{actor['rank']} · {actor['motive']} · {status} · "+game.gu.data['worms'][actor['gu']]['name'])
        lines.extend(d['report'])
        if d['secret']==0:
            button(f"Scout · 4h · {d['scouts']} traces",'scout')
        elif d['secret']==1:
            worm = ANIMALS[min(d['packs'])].gu
            lines.append('Inheritance · choose one reward.')
            button('Take '+game.gu.data['worms'][worm]['name'],'worm')
            button('Take 8 stones and feed','stores')
        else:
            lines.append('Inheritance claimed.')
        if d['pressure']:
            button('Guard the road · 6h','watch')
        for side in ('Defense','Expansion'):
            button('Back '+side+' · 5 stones',side)
    elif isinstance(target,int):
        s = d['sites'][target]
        lines.extend([f"Controlled by {s['owner']}",SITES[s['kind']][1] or 'Primeval stones',
                      f"Monthly recovery +{7-s['rank']} · capacity 30"])
        button('Gather up to 3 · 1h + travel','gather')
    else:
        p,a = d['packs'][target],ANIMALS[target]
        lines.extend([TITLES[p['rank']-1]+f" #{p['leader']} · {a.habitat} · {a.trait}",
            f"Food {p['food']}% · monthly change {p['delta']:+d}",
            f"Leader HP {a.hp*p['rank']**2-p['wound']} · {a.path}",
            'Wild Gu · '+(game.gu.data['worms'][p['gu']]['name'] if p['gu'] else 'None'),
            'Prey · '+(', '.join(ANIMALS[i].name for i in a.prey) or 'Forager'),
            'Ready groups join automatically. Hunts take 1h plus travel and combat.',
            'Balanced withdraws at low health. Shield favors defense. Pursuit risks death and Gu loss.'])
        if d['bounty']==target:
            lines.append(f"Leader bounty · up to {4*p['rank']} stones")
        for formation in ('Balanced','Shield','Pursuit'):
            button('Hunt · '+formation,'hunt',formation)
    if result:
        lines.insert(0,result+'\n')
    local._local_text(frame,'\n\n'.join(lines),height=8)

