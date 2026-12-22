"""Embedded Gu panels sharing the ranked material inventory."""
import tkinter as tk
from tkinter import ttk
from gameplay_ui import table, wrapped, sortable
from economy import resource, RARITIES
from stat_registry import affinity
from clans import buy_multiplier


def sort_rarity(tree, column='rarity'):
    descending = getattr(tree,'rarity_descending',False)
    rows = sorted(tree.get_children(),key=lambda uid:RARITIES.index(tree.set(uid,column)),reverse=descending)
    for index,uid in enumerate(rows): tree.move(uid,'',index)
    tree.rarity_descending = not descending


def supply_warning(network,material,spent,meal):
    name=material['item']
    held=max(0,network.resource_count(material)-spent)
    here=network.here()
    stock=here[1]['market'].goods.get(name,{}).get('amount',0) if here else None
    local=f'{stock:,}' if stock is not None else 'unknown'
    interval=meal['interval_hours']
    from gu_food import stock as food_stock,allocate
    counts=food_stock(network.game.user_items)
    counts[name]=held
    need=meal['amount']*int(720//interval)
    def shortage(units):
        return allocate(counts,network.state['portions'],material['category'],material['rank'],
                        units,network.state['higher_food'])[2]
    warning=' · No first meal in reserve' if shortage(meal['amount']) else ''
    if need:warning+=f' · 30 days for this Gu alone requires {need} units'
    return f"Food after success · {meal['amount']} every {interval:g}h · {held:,} left in pack · local stock {local}{warning}"


def panel(game, tab_index=0, selected=None):
    from field_combat import active
    if active(game): return game.show_journal()
    network = game.gu; state = network.state; data = network.data
    network.tick(); game.refresh_stats()
    parent = game.open_overlay('INVENTORY · CARE & REFINEMENT')
    footer = ttk.Frame(parent); footer.pack(side='bottom',fill='x')
    cost = sum(network.food_resource(network.spec(uid))['value']*network.spec(uid)['feeding']['amount']*
               24/network.spec(uid)['feeding']['interval_hours'] for uid in state['worms'])
    wrapped(parent,text=f"{len(state['worms'])} living Gu | Base upkeep {cost:.2f} stones/day; local prices vary").pack(fill='x',pady=3)
    settings = ttk.Frame(parent); settings.pack(fill='x')
    for key,label in (('auto_feed','Feed from inventory'),('auto_buy','Auto-buy food'),('higher_food','Allow higher ranks (×5 per rank)')):
        var = tk.BooleanVar(value=state[key])
        ttk.Checkbutton(settings,text=label,variable=var,command=lambda k=key,v=var:state.update({k:v.get()})).pack(side='left',padx=4)
    tier = getattr(game,'gu_rarity_filter','All tiers')
    rarity = ttk.Combobox(settings,state='readonly',values=('All tiers',)+RARITIES,width=11)
    rarity.set(tier); rarity.pack(side='right')
    def filter_changed(event):
        game.gu_rarity_filter = rarity.get(); panel(game,book.index(book.select()),owned.focus())
    rarity.bind('<<ComboboxSelected>>',filter_changed)
    def included(spec): return tier == 'All tiers' or spec['rarity'] == tier
    wrapped(parent,text='Feed Common materials of the same path. Higher ranks split into food only. Your first refined Gu is vital.').pack(fill='x',pady=2)
    school = state['school']
    if game.academy['status'] == 'Student':
        wrapped(parent,text=('Academy practicals: ' if school['required'] else 'Optional Gu practice for this saved student: ')+', '.join(f'{k}: {"done" if school[k] else "pending"}' for k in ('claimed','refined','fed','used'))+
                f" | Funded weekly support received: {school['allowance_paid']} stones").pack(fill='x',pady=3)
    if state['strain_until'] > network.now:
        wrapped(parent,text=f"Aperture backlash: {(state['strain_until']-network.now)/3600:.1f}h remaining. Cultivation and Gu use are suspended.").pack(fill='x')
    book = ttk.Notebook(parent); book.pack(fill='both',expand=True,pady=5)
    pages = [ttk.Frame(book) for _ in range(4)]
    for page,title in zip(pages,('Living Gu','Clan Gu room','Path resources','Fusion recipes')): book.add(page,text=title)
    notice = tk.StringVar(value=getattr(game,'gu_notice',''))
    wrapped(footer,textvariable=notice).pack(fill='x',pady=4)
    def act(call, index=0, uid=None):
        result=call()
        if result is None:return
        game.gu_notice = result; panel(game,index,uid)
    owned = table(pages[0],('name','rank','rarity','path','will','state','meal'),5)
    for column,title,width in zip(('name','rank','rarity','path','will','state','meal'),('Gu','Rank','Rarity','Path','Will %','Condition','Next meal'),(175,40,75,95,55,90,70)):
        owned.heading(column,text=title,command=lambda c=column:sort_rarity(owned) if c == 'rarity' else sortable(owned,c,c in ('rank','will')))
        owned.column(column,width=width,minwidth=40)
    for uid,worm in state['worms'].items():
        spec = network.spec(uid)
        if not included(spec): continue
        condition = 'Vital' if uid == state['vital'] else 'Refined' if worm['refinement'] >= 100 else 'Unrefined'
        if worm['missed_since'] is not None: condition += ' / hungry'
        meal = 'Hungry' if worm['missed_since'] is not None else f"{(worm['next_feed']-network.now)/3600:.1f}h"
        owned.insert('','end',iid=uid,values=(spec['name'],spec['rank'],spec['rarity'],affinity(spec['id']).removesuffix(' path'),round(worm['refinement'],1),condition,meal))
    details = tk.StringVar(value='Select a Gu to inspect its feeding and combat effect.')
    wrapped(pages[0],textvariable=details).pack(fill='x',pady=3)
    def inspect(event=None):
        worm = state['worms'].get(owned.focus())
        if worm is None: return
        spec = network.spec(owned.focus()); food = network.food_resource(spec)
        from stat_registry import describe
        text = f"{affinity(spec['id'])} · {spec['rarity']} · {describe(spec['id'],spec['rank'])}\n"
        text += f"Feed: {food['item']}, every {spec['feeding']['interval_hours']:g}h. Consumes {spec['feeding']['amount']} unit per meal; {network.resource_count(food):,} carried. "
        text += f"Activation: {network.essence_cost(spec):.4g} essence."
        if worm['missed_since'] is not None:
            text += f"\nStarvation in {max(0,(worm['missed_since']+spec['feeding']['grace_hours']*3600-network.now)/3600):.1f}h."
        if worm['rank'] < 5:
            terms = network.upgrade_terms(owned.focus())
            from gu_food import diet
            recipe=', '.join(f"{network.resource_count(mat)}/{n} {mat['rarity']}" for mat,n in terms['inputs'])
            text += f"\nUpgrade R{worm['rank']+1} · {recipe}, {terms['stones']} stones, {terms['essence']:g} essence, {terms['hours']:g}h; {terms['success_percent']}% chance."
            text+='\n'+supply_warning(network,terms['material'],terms['amount'],diet(data['definitions'][spec['id']],worm['rank']+1))
        else: text += '\nRank 5 · Mortal limit reached.'
        details.set(text)
    owned.bind('<<TreeviewSelect>>',inspect)
    buttons = ttk.Frame(pages[0]); buttons.pack(fill='x',pady=3)
    def missing_input():
        uid=owned.focus()
        if uid not in state['worms'] or network.spec(uid)['rank']>=5:return
        from supply_orders import compare
        for mat,n in network.upgrade_terms(uid)['inputs']:
            if network.resource_count(mat)<n:return compare(game,mat['item'])
        details.set('All upgrade materials are in your pack.')
    ttk.Button(buttons,text='Find missing input',command=missing_input).pack(side='right')
    for label,call in (('Refine 1h',network.refine),('Feed',network.feed),('Sell',network.sell),('Upgrade rank',network.upgrade)):
        def command(f=call):
            uid=owned.focus()
            if uid not in state['worms']:return
            act(lambda:game.plan_action('sell_gu' if f.__name__=='sell' else f.__name__,{'uid':uid}),0,uid)
        ttk.Button(buttons,text=label,command=command).pack(side='left',padx=2)
    wrapped(pages[0],text='Upgrade at the academy: failure destroys non-vital Gu; vital Gu survive with backlash. Reach the output rank first.').pack(fill='x',pady=3)
    if selected in state['worms'] and owned.exists(selected):
        owned.selection_set(selected); owned.focus(selected); inspect()
    here = network.here()
    stock = network.shop(*here) if here else None
    if here and game.academy['status'] == 'Student' and game.academy['home'] == here[0] and not school['claimed']:
        if not any(stock['stock'].get(i,0) for i in school['choices']): network.prepare_academy(*here)
    wrapped(pages[1],text=f"Gu room of {here[1]['name']}. Caravans import other paths. Find wild Gu on missions." if here else 'Arrive at a village clan to inspect its Gu room.').pack(fill='x',pady=4)
    choices = school['choices'] if here and game.academy['home'] == here[0] else {}
    shop = table(pages[1],('name','rank','rarity','path','price','stock','academy'),5)
    for column,title,width in zip(('name','rank','rarity','path','price','stock','academy'),('Gu','Rank','Rarity','Path','Stones','Specimens','Academy'),(160,40,75,90,80,65,65)):
        shop.heading(column,text=title,command=lambda c=column:sort_rarity(shop) if c == 'rarity' else sortable(shop,c,c in ('rank','price','stock'))); shop.column(column,width=width)
    for ident,spec in data['worms'].items():
        if included(spec) and stock and stock['stock'][ident]:
            from monthly_prices import gu_price
            shop.insert('','end',iid=ident,values=(spec['name'],spec['rank'],spec['rarity'],affinity(spec['id']).removesuffix(' path'),gu_price(here[1]['market'],ident,spec),stock['stock'][ident],'Available' if ident in choices else ''))
    info = tk.StringVar(value='Choose a Gu to see its effects and food.')
    wrapped(pages[1],textvariable=info).pack(fill='x')
    def shop_detail(event=None):
        from stat_registry import describe
        ident=shop.focus()
        if ident in data['worms']:
            spec = data['worms'][ident]
            info.set(describe(ident)+f" · {network.essence_cost(spec):g} essence · "
                     f"{network.food_resource(spec)['item']} every {spec['feeding']['interval_hours']}h")
    shop.bind('<<TreeviewSelect>>',shop_detail)
    controls = ttk.Frame(pages[1]); controls.pack(fill='x',pady=4)
    ttk.Button(controls,text='Buy selected Gu',command=lambda:act(lambda:game.plan_action('buy_gu',{'ident':shop.focus()}),1)).pack(side='left',padx=3)
    ttk.Button(controls,text='Claim academy Gu + feeding units',command=lambda:act(lambda:game.plan_action('buy_gu',{'ident':shop.focus(),'academy':True}),0)).pack(side='left',padx=3)
    if game.academy['status'] == 'Student': wrapped(pages[1],text='Academy selection: 80% local specimens, 20% random village stock, subject to available Rank 1 Gu.').pack(fill='x')
    if here: ttk.Button(controls,text='Visit Academy',command=lambda:game.visit_clan_office(here[1],'Clan Academy')).pack(side='left',padx=3)
    wrapped(pages[2],text='These are the same material stacks used by inventory, markets and production. Feed Common materials of the same path and rank. Higher ranks can split into five portions per step. Upgrades use all three rarities at the next rank.').pack(fill='x',pady=4)
    supplies = table(pages[2],('name','held','price','stock'),7)
    for column,title,width in zip(('name','held','price','stock'),('Path resource / tier','Carried units','Unit stones','Clan units'),(330,90,105,85)):
        supplies.heading(column,text=title,command=lambda c=column:sortable(supplies,c,c in ('held','stock'))); supplies.column(column,width=width)
    from resource_registry import MATERIALS
    resources=(resource(path,r,rarity) for path,r,rarity in MATERIALS if tier in ('All tiers',rarity))
    materials={item['item']:item for item in resources}
    for name,material in sorted(materials.items(),key=lambda row:(row[1]['category'],row[1]['rank'],RARITIES.index(row[1]['rarity']))):
        local = here[1]['market'].goods.get(name) if here else None
        price = here[1]['market'].price(name,True,buy_multiplier=buy_multiplier(game,here[0])) if local else '—'
        supplies.insert('','end',iid=name,values=(name,network.resource_count(material),price,local['amount'] if local else 0))
    controls = ttk.Frame(pages[2]); controls.pack(fill='x',pady=4)
    from supply_orders import compare
    ttk.Button(controls,text='Find sellers',command=lambda:compare(game,supplies.focus())).pack(side='right')
    for count in (1,10,100):
        ttk.Button(controls,text=f'Buy {count} unit(s)',command=lambda n=count:act(lambda:game.plan_action('buy_resource',{'item':supplies.focus(),'quantity':n,'budget':game.loc_sys.primeval_stones}),2)).pack(side='left',padx=3)
    recipes = table(pages[3],('name','rank','chance','stones'),5)
    for column,title,width in zip(('name','rank','chance','stones'),('Recipe','Output rank','Success %','Stones consumed'),(300,90,90,130)):
        recipes.heading(column,text=title); recipes.column(column,width=width)
    for ident,recipe in data['recipes'].items():
        recipes.insert('','end',iid=ident,values=(recipe['name'],data['worms'][recipe['output']]['rank'],recipe['success_percent'],recipe['stones']))
    recipe_detail = tk.StringVar(value='Fusion risks destroying valuable inputs. Vital inputs survive failure, with aperture backlash. Inspect costs before attempting.')
    wrapped(pages[3],textvariable=recipe_detail).pack(fill='x',pady=5)
    def inspect_recipe(event=None):
        recipe = data['recipes'].get(recipes.focus())
        if recipe:
            ingredients = [f"{count} × {data['worms'][ident]['name']}" for ident,count in recipe['worms'].items()]
            ingredients += [f"{r['amount']} × {resource(r['path'],r['rank'],r['rarity'])['item']}" for r in recipe['resources']]
            recipe_detail.set(', '.join(ingredients)+f"\n{recipe['hours']:g}h, {recipe['essence']:g} essence, {recipe['stones']} stones.")
    recipes.bind('<<TreeviewSelect>>',inspect_recipe)
    ttk.Button(pages[3],text='Plan selected fusion',command=lambda:act(lambda:game.plan_action('fusion',{'ident':recipes.focus()}),3)).pack(anchor='w',pady=5)
    if state['history']: wrapped(footer,text='Latest: '+state['history'][-1]['text']).pack(fill='x',pady=3)
    controls = ttk.Frame(footer); controls.pack(fill='x')
    ttk.Button(controls,text='Back to loadout',command=game.inventory).pack(side='left',padx=3)
    ttk.Button(controls,text='Aperture',command=game.show_aperture).pack(side='left',padx=3)
    ttk.Button(controls,text='Academy',command=game.show_academy).pack(side='left',padx=3)
    if game.academy.get('journey'):
        ttk.Button(controls,text='Journal',command=game.show_journal).pack(side='left',padx=3)
    ttk.Button(controls,text='Schedule',command=game.time_manager).pack(side='left',padx=3)
    pattern_page(game,book)
    feeding_page(game,book)
    book.select(tab_index); game.gu_tree = owned; game.gu_tabs = book

def pattern_page(game,book):
    from gu_catalogue import PATTERNS
    from economy import GROUPS
    from stat_registry import describe
    from simulation_time import time_action
    from tkinter import messagebox
    page=ttk.Frame(book,padding=6)
    book.add(page,text='Academy patterns')
    wrapped(page,text='Temporary designs · Commission at a Clan Academy. You receive an unrefined Gu. No resale.').pack(fill='x')
    bar=ttk.Frame(page)
    bar.pack(fill='x',pady=6)
    def pick(label,values,width):
        ttk.Label(bar,text=label).pack(side='left')
        box=ttk.Combobox(bar,state='readonly',values=values,width=width)
        box.current(0)
        box.pack(side='left',padx=5)
        return box
    path=pick('Path',GROUPS,16)
    rank=pick('Rank',tuple(range(1,6)),3)
    style=pick('Ability',tuple(PATTERNS.values()),16)
    info=tk.StringVar()
    for box,index in zip((path,rank,style),getattr(game,'pattern_choices',(0,0,0))):
        box.current(index)
    def quote(event=None):
        game.pattern_choices=path.current(),rank.current(),style.current()
        ident='pattern_'+path.get().removesuffix(' path').lower().replace(' ','_')+'_'+tuple(PATTERNS)[style.current()]
        r=int(rank.get())
        spec=game.gu.data['patterns'][ident]
        from gu_food import diet
        cost,food,reason=game.gu.pattern_quote(ident,r)
        submit.configure(state='disabled' if reason else 'normal')
        info.set(f"Rank {r} {spec['name']} · {cost:,} stones and 1 unit of {food['item']}\n"
                 f"{describe(ident,r)}\n{supply_warning(game.gu,food,1,diet(spec,r))}"+('\n'+reason if reason else ''))
        return ident,r
    @time_action
    def order(owner):
        from field_combat import active
        if active(owner):return owner.show_journal()
        ident,r=quote()
        if messagebox.askyesno('Commission this Gu?',info.get(),parent=page) and page.winfo_exists():
            game.gu_notice=game.gu.commission(ident,r)
            panel(game,4)
    for box in (path,rank,style):box.bind('<<ComboboxSelected>>',quote)
    submit=ttk.Button(page,text='Commission…',command=lambda:order(game))
    wrapped(page,textvariable=info).pack(fill='x',pady=6)
    submit.pack(anchor='w')
    quote()

def feeding_page(game,book):
    from opening_story import food_reserves
    page=ttk.Frame(book,padding=5)
    book.add(page,text='Feeding')
    wrapped(page,text='30 days of meals from your pack. Use a reserve order to buy before feeding time. Buy early after harvest before caravans take the stock.').pack(fill='x')
    controls=ttk.Frame(page)
    controls.pack(side='bottom',fill='x')
    keys=('material','users','held','prepared','target','short','time')
    tree=table(page,keys,6)
    for key,label,width in zip(keys,('Common food','Gu','Whole','Portions','Need','Short','First gap'),(265,45,65,75,60,60,85)):
        tree.heading(key,text=label)
        tree.column(key,width=width,minwidth=38)
    rows={}
    def refresh(event=None):
        rows.clear()
        tree.delete(*tree.get_children())
        for row in food_reserves(game,30):
            name=row['name']
            rows[name]=row
            tree.insert('','end',iid=name,values=(name,row['users'],row['held'],row['prepared'],row['target'],
                        row['missing'],f"{row['days']*24:.0f}h" if row['missing'] else 'Covered'))
        if rows:
            name=next(iter(rows))
            tree.focus(name)
            tree.selection_set(name)
        update()
    def update(event=None):
        row=rows.get(tree.focus())
        button.configure(state='normal' if row and row['missing'] else 'disabled',
                         text=f"Plan purchase · {row['missing']} units" if row and row['missing'] else 'No shortage selected')
    def purchase():
        row=rows.get(tree.focus())
        if row and row['missing']:
            game.gu_notice=game.plan_action('buy_resource',dict(item=row['name'],quantity=row['missing'],
                                               budget=game.loc_sys.primeval_stones,buying=True))
            panel(game,5)
    from supply_orders import configure,compare
    ttk.Button(controls,text='Find sellers',command=lambda:compare(game,tree.focus())).pack(side='right')
    order=game.gu.state.get('reserve')
    label=f"Reserve {order['days']}d · {order['limit']} stones/month" if order else 'Reserve order'
    ttk.Button(controls,text=label,command=lambda:configure(game,page)).pack(side='right')
    button=ttk.Button(controls,command=purchase)
    button.pack(side='left')
    tree.bind('<<TreeviewSelect>>',update)
    page.bind('<Map>',refresh)
