"""World tile inspection and clan investment."""
import tkinter as tk
from tkinter import ttk,messagebox
from simulation_time import time_action
from territory import code,point_info,eligible,invest,borders,parse,home,DEVELOP,OUTPUT


def description(game,point):
    from world_rules import known
    if not known(game,point):return 'Unexplored. Travel closer first.'
    info=point_info(game,point)
    if not info:return 'Outside the playable border.'
    owner=info['owner']
    name=owner.split(':',1)[-1] if owner else 'Unclaimed'
    level=info['level']
    lines=[f"{info['path']} · Natural ceiling R{info['cap']}",name]
    if info['settled']:
        lines.append('Settlement · production depends on fed resource keepers through R3.')
    elif level:
        lines.append(f'Developed R{level} · monthly Common output')
        from world_rules import scale
        multiplier=scale(game.wild,'yield')
        lines.append(' · '.join(f'R{i} ×{int(OUTPUT[i]*multiplier)}' for i in range(1,level+1)))
        lines.append(f'Each rank yields {int(3*multiplier)} Uncommon per quarter and {max(1,int(multiplier))} Rare per year.')
        if owner not in game.wild['districts']:
            lines.append('Collect the harvest on site.')
            return '\n'.join(lines)
        d=game.wild['districts'][owner]
        if d['tide'] or game.loc_sys.caravans.market(owner).population.unfed:
            lines.append('Production paused by a beast tide or hunger.')
        if game.wild['land'][code(point)].get('guard_until',-1)>=game.wild['month']:
            lines.append('Reinforced by a patrol.')
        elif d['pressure'] or d['war'] or d['tide']:
            lines.append(f"Guard assignment · group of five · {5*level} stones and 3 contribution")
    else:
        lines.append('Unclaimed · survey once or gather Common material each month.')
        if code(point) in game.wild.get('scouted',[]):lines.append('Survey complete.')
        if game.wild.get('foraged',{}).get(code(point))==game.wild['month']:lines.append('Gathered this month.')
    return '\n'.join(lines)


@time_action
def panel(game,point=None,notice=''):
    from gameplay_ui import table,wrapped
    from field_combat import active
    if active(game):return game.show_journal()
    world=getattr(game,'wild',None)
    if not world:return
    key=(game.clans or {}).get('member')
    member=key in world['districts']
    parent=game.open_overlay('CLAN TERRITORY',wide=True)
    owned=[parse(t) for t,row in world['land'].items() if row['owner']==key]
    from holdings import party_id,work
    group=party_id(game)
    choices={tuple(game.cur_loc),*owned}
    choices.update(parse(t) for t,row in world['land'].items() if row['owner'] in ('Independent',group))
    if point:point=tuple(point)
    if member:
        choices.update(borders(game,key,owned))
        choices.add(home(key))
    if point and point_info(game,point):choices.add(point)
    from world_rules import known
    choices={p for p in choices if point_info(game,p) and known(game,p)}
    if not choices:
        wrapped(parent,text='Travel inside the playable border to inspect land.').pack()
        return
    wrapped(parent,text=(f"{key.split(':',1)[-1]} · {len(owned)} outposts · {game.loc_sys.primeval_stones:,.2f} personal stones"
                     if member else 'Join a clan to sponsor adjacent land.')).pack(fill='x')
    wrapped(parent,text='Clan sponsorship uses personal stones. Harvests go to market or storage. Personal and group holdings require on-site collection.').pack(fill='x')
    bottom=ttk.Frame(parent)
    bottom.pack(side='bottom',fill='x')
    info=tk.StringVar()
    wrapped(bottom,textvariable=info).pack(fill='x',pady=4)
    if notice:wrapped(bottom,text=notice).pack(fill='x')
    submit=ttk.Button(bottom,text='Sponsor')
    submit.pack(side='left')
    @time_action
    def run(owner,action):
        p=points.get(tree.focus())
        if not p:return
        if action in ('Independent','Group'):
            level=point_info(game,p)['level']+1
            if level>5:return
            if not messagebox.askyesno('Invest personal stones',f'Spend {DEVELOP[level]:,} stones on {action.lower()} land at {p}?',parent=parent):return
        result=work(owner,p,action)
        owner.refresh_stats()
        panel(owner,p,result)
    tools=ttk.Frame(bottom)
    tools.pack(fill='x')
    for action,label in [('Scout','Scout 2h'),('Gather','Gather 4h'),('Guard','Guard 8h'),('Independent','Personal land 12h'),('Group','Group land 12h')]:
        ttk.Button(tools,text=label,command=lambda a=action:run(game,a)).pack(side='left')
    def travel():
        from world_rules import journey
        if tree.focus():info.set(journey(game,points[tree.focus()]))
    ttk.Button(bottom,text='Plan journey',command=travel).pack(side='left')
    if member:ttk.Button(tools,text='Storehouse',command=lambda:stores(game,key)).pack(side='left')
    columns=('coord','owner','path','level','cap','cost')
    tree=table(parent,columns,10)
    for col,title,width in zip(columns,('Tile','Control','Resource','Level','Ceiling','Next cost'),(135,180,160,65,65,110)):
        tree.heading(col,text=title)
        tree.column(col,width=width,minwidth=38)
    points={}
    for p in sorted(choices,key=lambda p:(-point_info(game,p)['cap'],p)):
        row=point_info(game,p)
        level=row['level']
        name=(row['owner'] or 'Unclaimed').split(':',1)[-1]
        price=DEVELOP[level+1] if level<row['cap'] else None
        points[str(p)]=p
        tree.insert('','end',iid=str(p),values=(str(p),name,row['path'],level,row['cap'],f'{price:,}' if price else '—'))

    def select(event=None):
        p=points.get(tree.focus())
        if not p:return
        reason=eligible(game,key,p) if member else 'No clan membership.'
        row=point_info(game,p)
        title='Sponsor'
        if row['owner'] in ('Independent',group) and row['owner']:
            reason='Collect at the tile with Gather. Develop with the matching land button.'
        if not reason:
            level=row['level']+1
            price=DEVELOP[level]
            title=('Claim' if level==1 else f'Develop to R{level}')+f' · {price:,} stones'
            if game.academy['status'] in ('Student','Ceremony'):reason='Graduate to sponsor territory.'
            elif game.loc_sys.primeval_stones<price:reason='Insufficient personal stones.'
            elif game.loc_sys.ttt:reason='Finish your journey first.'
        info.set(description(game,p)+'\n'+reason)
        submit.configure(text=title,state='disabled' if reason else 'normal')

    @time_action
    def confirm(owner):
        p=points[tree.focus()]
        original=point_info(owner,p)
        if not messagebox.askyesno('Sponsor clan territory',f"{submit.cget('text')} at {p} from your personal funds?",parent=parent):return
        if not parent.winfo_exists():return
        if original!=point_info(owner,p):return panel(owner,p,'Control or development changed. Review the new price.')
        result=invest(owner,key,p,sponsor=True)
        owner.refresh_stats()
        panel(owner,p,result)

    submit.configure(command=lambda:confirm(game))
    tree.bind('<<TreeviewSelect>>',select)
    first=str(point or tuple(game.cur_loc))
    if first not in points:first=next(iter(points))
    tree.focus(first)
    tree.selection_set(first)
    tree.see(first)
    select()


@time_action
def stores(game,key,notice=''):
    from gameplay_ui import table,wrapped
    from holdings import member,lead,withdraw,release
    record=member(game,key)
    if not record:return
    d=game.wild['districts'][key]
    parent=game.open_overlay('CLAN STOREHOUSE',wide=True)
    wrapped(parent,text=f"{record['contribution']} contribution · {record['merit']} lifetime merit · Collect at home").pack(fill='x')
    if notice:wrapped(parent,text=notice).pack(fill='x')
    controls=ttk.Frame(parent)
    controls.pack(fill='x')
    if d.get('steward'):
        ttk.Label(controls,text='Market share %').pack(side='left')
        share=tk.IntVar(parent,value=d['allocation'])
        ttk.Scale(controls,from_=0,to=100,variable=share).pack(side='left')
        ttk.Label(controls,textvariable=share).pack(side='left')
        def change(all_items):
            if all_items:
                d['allocation']=int(share.get())
                d['shares']={}
            elif tree.focus():
                d.setdefault('shares',{})[tree.focus()]=int(share.get())
            else:return
            stores(game,key,'Remaining output stays in the storehouse.')
        ttk.Button(controls,text='Apply to all',command=lambda:change(True)).pack(side='left')
        ttk.Button(controls,text='Selected only',command=lambda:change(False)).pack(side='left')
        ttk.Button(controls,text='Release 10',command=lambda:stores(game,key,release(game,key,tree.focus(),10))).pack(side='left')
    else:
        ttk.Button(controls,text='Request council mandate',command=lambda:stores(game,key,lead(game,key))).pack(side='left')
    controls=ttk.Frame(parent)
    controls.pack(fill='x')
    tree=table(parent,('item','stock','cost','share'),9)
    for col,name,width in zip(tree['columns'],('Material','Available','Contribution each','Market share'),(310,95,140,110)):
        tree.heading(col,text=name)
        tree.column(col,width=width,minwidth=60)
    known=dict(d.get('store',{}))
    from holdings import yields
    for token,row in game.wild['land'].items():
        if row['owner']==key:
            for item,_ in yields(point_info(game,parse(token))['path'],row['level'],12):
                known.setdefault(item['item'],item)
    for name,item in sorted(known.items()):
        rate=d.get('shares',{}).get(name,d.get('allocation'))
        tree.insert('','end',iid=name,values=(name,item['amount'],max(1,round(item['value'])),f'{rate}%' if rate is not None else 'Council'))
    for n in (1,5,10):
        ttk.Button(controls,text=f'Collect {n}',command=lambda n=n:stores(game,key,withdraw(game,key,tree.focus(),n))).pack(side='left')
    ttk.Button(controls,text='Territory',command=lambda:panel(game)).pack(side='right')
