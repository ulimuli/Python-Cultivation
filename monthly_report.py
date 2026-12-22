"""Small, bounded snapshots. Viewing a report never advances time."""



def record(game):
    world=game.wild
    key=(game.clans or {}).get('member')
    data=world.setdefault('reports',[])
    d=world['districts'].get(key,{})
    row=dict(month=world['month'],stones=game.loc_sys.primeval_stones,
             level=game.rea,progress=game.cue,owned=len(game.gu.state['worms']),
             clan=key,tiles=sum(r['owner']==key for r in world['land'].values()),
             news=list(d.get('report',[]))[-3:])
    data.append(row)
    del data[:-12]


def show(game):
    from gameplay_ui import wrapped,table
    from tkinter import ttk
    from opening_story import food_reserves
    from field_combat import state
    from cultivation import rank_of,stage_of,STAGES
    from territory_ui import panel
    from gu_ui import panel as care
    parent=game.open_overlay('MONTHLY REPORT',wide=True,scroll=True)
    box=ttk.Frame(parent)
    box.pack(fill='x')
    ttk.Button(box,text='Food orders',command=lambda:care(game,5)).pack(side='left')
    ttk.Button(box,text='Territory',command=lambda:panel(game)).pack(side='left')
    rows=game.wild.get('reports',[])
    def line(text):wrapped(parent,text=text).pack(fill='x',pady=3)
    line('Current supplies · next 30 days')
    gaps=[row for row in food_reserves(game,30) if row['missing']]
    if gaps:
        for r in gaps[:5]:line(f"{r['name']} · short {r['missing']} units · first gap in {r['days']:.1f} days")
    else:line('No projected shortages.')
    line('Month-end balances · last 12 months' if rows else 'The first statement arrives after 30 days.')
    if rows:
        tree=table(parent,('month','stage','stones','delta','gu','land'),5)
        for k,label in zip(tree['columns'],('Month','Cultivation','Stones','Net change','Gu','Clan tiles')):
            tree.heading(k,text=label)
            tree.column(k,width=135 if k=='stage' else 86,minwidth=38)
        previous=None
        for row in rows:
            net='—' if previous is None else f"{row['stones']-previous:+,.2f}"
            tree.insert('',0,values=(row['month'],f"R{rank_of(row['level'])} {STAGES[stage_of(row['level'])]}",f"{row['stones']:,.2f}",net,row['owned'],row['tiles']))
            previous=row['stones']
        for event in rows[-1]['news']:line(event)
    battle=(state(game) or {}).get('battle')
    if battle:
        line(f"Last academy encounter · {battle['enemy']} · {battle['status']}")
        for event in battle['log'][-5:]:line(event)
    for event in game.wild['log'][-4:]:line(event)
