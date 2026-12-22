"""One monthly wallet shared by scheduled purchases and emergency feeding."""
from economy import DAY
from clans import buy_multiplier


def buy(gu,name,units):
    order=gu.state['reserve']
    month=gu.now//(30*DAY)
    if order.get('month')!=month:order.update(month=month,spent=0)
    here=gu.here()
    if not here:return 0
    key,tribe=here
    loc=gu.game.loc_sys
    budget=min(order['limit']-order['spent'],loc.primeval_stones-order['floor'])
    if budget<=0:return 0
    _,count,total,_=tribe['market'].trade(gu.game.user_items,budget,name,units,True,buy_multiplier(gu.game,key))
    loc.primeval_stones=round(loc.primeval_stones-total,6)
    order['spent']=round(order['spent']+total,6)
    return count


def restock(gu,force=False):
    from opening_story import food_reserves
    order=gu.state.get('reserve')
    if not order or not gu.state['auto_buy'] or not gu.state['worms']:return 0
    day=gu.now//DAY
    if not force and order.get('checked')==day:return 0
    if not gu.here():return 0
    order['checked']=day
    units=0
    for row in food_reserves(gu.game,order['days']):
        if row['missing']:units+=buy(gu,row['name'],row['missing'])
    if units:gu.log(f'Bought {units} food units. Monthly spending {order["spent"]:,.2f} stones.')
    return units


def configure(game,parent):
    import tkinter as tk
    from tkinter import ttk,messagebox
    from gu_ui import panel
    gu=game.gu
    old=gu.state.get('reserve',{})
    box=tk.Toplevel(parent)
    box.title('Reserve order')
    entries={}
    for i,(key,label,default) in enumerate((('days','Days to cover (1–90)',30),('limit','Monthly limit',150),('floor','Keep in savings',100))):
        ttk.Label(box,text=label).grid(row=i,column=0,padx=10,pady=5)
        entry=ttk.Entry(box,width=12)
        entry.insert(0,str(old.get(key,default)))
        entry.grid(row=i,column=1,padx=8)
        entries[key]=entry
    def apply(enabled):
        if enabled:
            try:
                values={k:int(v.get()) for k,v in entries.items()}
                if not 1<=values['days']<=90 or not 1<=values['limit']<=10**12 or not 0<=values['floor']<=10**12:raise ValueError
            except ValueError:return messagebox.showerror('Invalid order','Enter whole numbers with a positive budget and nonnegative savings.',parent=box)
            gu.state['reserve']=dict(old,**values)
            gu.state['auto_buy']=True
            restock(gu,True)
        else:
            gu.state.pop('reserve',None)
            gu.state['auto_buy']=False
        box.destroy()
        panel(game,5)
    ttk.Label(box,text='Applies to all automatic food purchases at your current market.').grid(row=3,columnspan=2,padx=8)
    ttk.Button(box,text='Enable and buy now',command=lambda:apply(True)).grid(row=4,column=0,pady=8)
    ttk.Button(box,text='Stop auto-buy',command=lambda:apply(False)).grid(row=4,column=1)
    box.transient(parent.winfo_toplevel())
    box.grab_set()


def sellers(game,name):
    from territory import home
    from world_rules import known
    rows=[]
    for key in game.wild['districts']:
        p=home(key)
        if not known(game,p):continue
        market=game.loc_sys.caravans.market(key)
        item=market.goods.get(name)
        if not item or not item['amount']:continue
        distance=sum(abs(a-b) for a,b in zip(game.cur_loc,p))
        rows.append((distance,p,key,item['amount'],market.price(name,True,buy_multiplier=buy_multiplier(game,key))))
    return sorted(rows)


def compare(game,name):
    from tkinter import ttk
    from gameplay_ui import wrapped,table
    if not name:return
    parent=game.open_overlay('MARKET REPORTS',wide=True)
    wrapped(parent,text=name+' · Last recorded offers. Prices and stock can change before you arrive.').pack(fill='x')
    controls=ttk.Frame(parent)
    controls.pack(side='bottom',fill='x')
    rows=sellers(game,name)
    tree=table(parent,('town','tile','steps','stock','price'),10)
    for k,t,w in zip(tree['columns'],('Clan','Tile','Grid distance','Units','Unit price'),(230,110,110,80,90)):
        tree.heading(k,text=t)
        tree.column(k,width=w)
    for i,(distance,p,key,stock,price) in enumerate(rows[:100]):
        tree.insert('','end',iid=str(i),values=(key.split(':',1)[1],p,distance,stock,price))
    if not rows:wrapped(controls,text='No known seller. Scout more land or check again after harvest.').pack(side='left')
    def locate():
        if tree.focus():
            game.selected_tile=rows[int(tree.focus())][1]
            game.close_overlay()
            game.show_map_coord(game.selected_tile)
            game.highlight_map_tile()
    def travel():
        from world_rules import journey
        if tree.focus():
            result=journey(game,rows[int(tree.focus())][1])
            status.configure(text=result)
    status=ttk.Label(controls)
    status.pack(side='left')
    ttk.Button(controls,text='Plan journey',command=travel).pack(side='right')
    ttk.Button(controls,text='Locate on map',command=locate).pack(side='right')
    from gu_ui import panel
    ttk.Button(controls,text='Back to feeding',command=lambda:panel(game,5)).pack(side='right')
