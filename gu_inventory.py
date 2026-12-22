"""Inventory owns selection. Stat totals come from the same resolver as hunts."""
import tkinter as tk
from tkinter import ttk
from cultivation import rank_of, stage_of, STAGES
from stat_registry import MASTER, DERIVED, affinity, describe, preview, profile
from simulation_time import time_action


def panel(inv):
    game,root = inv.game,inv.canvas
    gu = game.gu
    body = ttk.Frame(root)
    body.pack(fill='both',expand=True)
    side = ttk.Frame(body,width=265)
    side.pack(side='right',fill='y',padx=(10,0))
    side.pack_propagate(False)
    book = inv.book = ttk.Notebook(body)
    book.pack(fill='both',expand=True)
    gu_page,materials = ttk.Frame(book,padding=5),ttk.Frame(book,padding=5)
    book.add(gu_page,text='Loadout')
    book.add(materials,text='Materials')
    care=ttk.Frame(book)
    book.add(care,text='Care & refinement')
    def open_care(event):
        if book.select()==str(care):
            book.select(gu_page)
            game.show_gu()
    book.bind('<<NotebookTabChanged>>',open_care)
    if not gu.state['worms']:
        book.select(materials)
    ttk.Label(side,text=f"{game.nm} · Rank {rank_of(game.rea)}",wraplength=258).pack(anchor='w')
    summary = ttk.Label(side,wraplength=258)
    summary.pack(anchor='w',pady=(0,5))
    dist = tk.IntVar(root,1)
    distances = ttk.Frame(side)
    distances.pack(fill='x')
    for n in (1,8,15):
        ttk.Radiobutton(distances,text=f'{n} m',value=n,variable=dist,
                        command=lambda:render()).pack(side='left')
    legend = ttk.Label(side,wraplength=250,justify='left')
    legend.pack(side='bottom',fill='x',pady=4)
    holder = ttk.Frame(side)
    holder.pack(fill='both',expand=True)
    stats = inv.stats = ttk.Treeview(holder,columns=('value',),height=10,selectmode='browse')
    stats.heading('#0',text='Combat statistics')
    stats.column('#0',width=140,minwidth=95)
    stats.heading('value',text='Value')
    stats.column('value',width=87,minwidth=60,anchor='e')
    scroll=ttk.Scrollbar(holder,command=stats.yview)
    scroll.pack(side='right',fill='y')
    stats.configure(yscrollcommand=scroll.set)
    stats.pack(fill='both',expand=True)
    active_view = {}
    def explain(event=None):
        k=stats.focus()
        if not k:
            legend.configure(text='Select a statistic for its sources and rules.')
            return
        f = MASTER.get(k) or DERIVED[k]
        parts = active_view['sources'].get(k,[])
        labels = [f"{src.replace('_',' ')} {value:+g}" for src,value in parts if value]
        if k=='capacity':
            base=active_view['base_capacity']
            labels=[f"Base {base} · Wisdom +{active_view['stats']['capacity']-base}"]
        legend.configure(text=(' · '.join(labels[:3]) or f.source)+'\n'+f.rule)
    stats.bind('<<TreeviewSelect>>',explain)
    def hover(event):
        k=stats.identify_row(event.y)
        if k:
            f=MASTER.get(k) or DERIVED[k]
            legend.configure(text=f.source+'\n'+f.rule)
        else:
            explain()
    stats.bind('<Motion>',hover)
    stats.bind('<Leave>',explain)
    controls=ttk.Frame(gu_page)
    controls.pack(side='bottom',fill='x',pady=3)
    note=ttk.Label(gu_page,wraplength=390)
    note.pack(side='bottom',fill='x')
    details=ttk.Label(gu_page,wraplength=390,justify='left')
    details.pack(side='bottom',fill='x',pady=6)
    gu_page.bind('<Configure>',lambda e:[w.configure(wraplength=max(200,e.width-15)) for w in (note,details)])
    listing=ttk.Frame(gu_page)
    listing.pack(fill='both',expand=True)
    tree=inv.gu_tree=ttk.Treeview(listing,columns=('rank','role','ready'),height=6,selectmode='browse')
    for key,label,width in zip(('#0','rank','role','ready'),('Gu','Rank','Role','Status'),(160,46,105,105)):
        tree.heading(key,text=label)
        tree.column(key,width=width,minwidth=36,stretch=key!='rank')
    scroll=ttk.Scrollbar(listing,command=tree.yview)
    scroll.pack(side='right',fill='y')
    tree.configure(yscrollcommand=scroll.set)
    tree.pack(fill='both',expand=True)
    def inspect(event=None):
        uid=tree.focus()
        w=gu.state['worms'].get(uid)
        for button in (toggle,use,manage):
            button.configure(state='normal' if w else 'disabled')
        if not w:
            details.configure(text='Select an owned Gu. Visit Care & refinement to acquire or refine one.')
            return
        ident=w['definition']
        p=profile(ident,w['rank'])
        selected=uid in gu.selected()
        toggle.configure(text='Unequip' if selected else 'Equip',
                         state='normal' if selected or (gu.usable(uid) and p.activation!='outside') else 'disabled')
        use.configure(text='Use' if p.activation=='outside' else 'Practice',state='normal' if gu.usable(uid) else 'disabled')
        spec=gu.spec(uid)
        change=''
        if gu.usable(uid) and p.activation!='outside':
            ready=list(gu.ready_group())
            candidate=[k for k in ready if k!=uid] if selected else ready+[uid]
            try:
                current=preview(game,ready,distance=dist.get())['stats']
                after=preview(game,candidate,distance=dist.get())['stats']
                diff=[f"{label} {after[k]-current[k]:+.4g}" for k,label in (
                    ('attack','Attack'),('defense','Defense'),('accuracy','Accuracy'),('evasion','Evasion'),
                    ('speed','Speed'),('load','Load'),('capacity','Control'),('upfront','Opening cost'))
                    if after[k]!=current[k]]
                if diff:change='\n'+('Remove' if selected else 'Equip')+' · '+' · '.join(diff)
            except ValueError as exc:change='\n'+str(exc)
        details.configure(text=f"{spec['name']} · {affinity(ident)} · {gu.essence_cost(spec):g} essence\n"+
                          describe(ident,w['rank'])+f"\nFood · {gu.food_resource(spec)['item']}"+change)
    def render(message=''):
        if not root.winfo_exists():
            return
        chosen,ready=gu.selected(),gu.ready_group()
        report,cost,readiness=gu.readiness(dist.get())
        active_view.update(report)
        s=active_view['stats']
        summary.configure(text=f"{STAGES[stage_of(game.rea)]} · Health {s['health']}/100\nEssence {s['energy']:g} usable · Control {s['load']}/{s['capacity']}")
        for k in ('attack','defense','accuracy','evasion','tempo','speed','detection','concealment',
                  'capacity','reach','upfront','per_round','endurance','strength','recovery'):
            f = MASTER.get(k) or DERIVED[k]
            value=s[k]
            suffix={'accuracy':'%','evasion':'%','reach':' m','speed':' m'}.get(k,'')
            text='Unlimited' if value is None else f'{value:.5g}'+suffix
            if stats.exists(k):
                stats.set(k,'value',text)
            else:
                stats.insert('','end',iid=k,text=f.label,values=(text,))
        explain()
        old=tree.focus()
        tree.delete(*tree.get_children())
        for uid,w in gu.state['worms'].items():
            ident=w['definition']
            status=('Idle' if ident in active_view['inactive'] else 'Low essence' if cost>s['energy']+1e-8 else 'Active') if uid in ready else (
                    'Paused' if uid in chosen else 'Stored' if gu.usable(uid) else 'Unavailable')
            tree.insert('','end',iid=uid,text=gu.data['definitions'][ident]['name'],
                        values=(w['rank'],profile(ident,w['rank']).role,status))
        if tree.get_children():
            uid=old if tree.exists(old) and old else tree.get_children()[0]
            tree.focus(uid)
            tree.selection_set(uid)
            tree.see(uid)
        inspect()
        note.configure(text=message or ('Paused Gu need feeding or more control.' if len(ready)<len(chosen)
                              else 'Idle Gu need a closer target or matching attack.' if active_view['inactive']
                              else readiness))
    @time_action
    def action(owner,kind):
        import field_combat
        if not root.winfo_exists():
            return
        if field_combat.active(game):
            return game.show_journal()
        uid=tree.focus()
        if uid not in gu.state['worms']:
            return render()
        if kind=='toggle':
            if uid in gu.selected():
                gu.unequip(uid)
                game.refresh_stats()
                return render()
            return render(gu.equip(uid))
        if kind=='manage':
            from gu_ui import panel as manage_gu
            return manage_gu(game,0,uid)
        render(game.plan_action('use',{'uid':uid}))
    toggle=ttk.Button(controls,text='Ready',command=lambda:action(inv,'toggle'))
    use=ttk.Button(controls,text='Use',command=lambda:action(inv,'use'))
    manage=ttk.Button(controls,text='Care',command=lambda:action(inv,'manage'))
    for b in (toggle,use,manage):
        b.pack(side='left',padx=2)
    tree.bind('<<TreeviewSelect>>',inspect)
    inv.refresh_stats=render
    render()
    return materials

