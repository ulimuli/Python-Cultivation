import tkinter as tk
from tkinter import ttk
from economy import GROUPS
from ui_bindings import bind_owned, unbind_owned


class Inv_system:
    def __init__(self):
        self.Inv_Groups = [{'name': name} for name in ('Everything',) + GROUPS]
        self.Items = None
        self.coins = None

    def create_ui(self, parent, item, coins):
        self.parent = parent
        self.Items = item
        self.coins = coins

        if getattr(getattr(self,'game',None),'shell',None) is not None:
            from gu_inventory import panel
            self.canvas=self.game.open_overlay('INVENTORY',wide=True)
            ttk.Button(self.canvas,text='Gu & resources',command=self.game.show_gu).pack(side='bottom',anchor='e')
            materials=panel(self)
            self.inventory_filters=ttk.Frame(materials)
            self.inventory_filters.pack(fill='x',pady=10)
            ttk.Label(self.inventory_filters,text='Dao-path materials').pack(side='left',padx=(0,10))
            self.category_filter=ttk.Combobox(self.inventory_filters,values=['Everything']+list(GROUPS),state='readonly',width=24)
            self.category_filter.set('Everything');self.category_filter.pack(side='left')
            self.category_filter.bind('<<ComboboxSelected>>',lambda event:self.inv_cat(self.category_filter.get()))
            ttk.Label(materials,text=f'Primeval stones: {coins} · Actual prices depend on the village.',style='Muted.TLabel').pack(side='bottom',fill='x',pady=8)
            host=ttk.Frame(materials);host.pack(fill='both',expand=True)
            self.tree=ttk.Treeview(host,columns=('amount','value'),height=12)
            for key,title,width in (('#0','Resource',350),('amount','Amount',100),('value','Base value',100)):
                self.tree.heading(key,text=title);self.tree.column(key,width=width,minwidth=70,stretch=True)
            self.tree.pack(side='left',fill='both',expand=True)
            scroll=ttk.Scrollbar(host,command=self.tree.yview);scroll.pack(side='right',fill='y')
            self.tree.configure(yscrollcommand=scroll.set)
            self.inv_cat()
            from live_panels import manager
            manager(self.game).watch('inventory',self.refresh_inventory)
            return

        self.canvas = tk.Canvas(self.parent)
        self.canvas.place(x=0, y=0, relwidth=1, height=600)
        self.tree = ttk.Treeview(self.canvas, columns=('amount', 'value'), height=18)
        self.tree.heading('#0', text='Resource (rank / rarity / group)')
        self.tree.heading('amount', text='Amount')
        self.tree.heading('value', text='Primeval stones*')
        self.tree.column('#0', width=400)
        self.tree.column('amount', width=80)
        self.tree.column('value', width=110)
        self.tree.place(x=10, y=110, width=650, height=400)
        scroll = ttk.Scrollbar(self.canvas, command=self.tree.yview)
        scroll.place(x=660, y=110, height=400)
        self.tree.config(yscrollcommand=scroll.set)
        ttk.Label(self.canvas, text=f'Primeval stones: {coins} | *Actual prices depend on the tribe.').place(x=10, y=530)
        bind_owned(getattr(self,'game',self),self.parent,'<Escape>',lambda e:self.close_inv())
        exit_btn = tk.Button(self.canvas, text="X", command=lambda: self.close_inv())
        exit_btn.pack(side=tk.TOP, anchor="ne")
        self.cat()
        if hasattr(self,'game'):
            ttk.Button(self.canvas,text='Gu & path resources',command=self.game.show_gu).place(x=310,y=50)

    def refresh_inventory(self):
        self.refresh_stats()
        self.inv_cat(self.category_filter.get())

    def cat(self):
        ttk.Label(self.canvas, text='Dao-path materials').place(x=10, y=20)
        self.category_filter = ttk.Combobox(self.canvas, values=['Everything'] + list(GROUPS),
                                            state='readonly', width=26)
        self.category_filter.set('Everything')
        self.category_filter.place(x=10, y=50)
        self.category_filter.bind('<<ComboboxSelected>>', lambda event: self.inv_cat(self.category_filter.get()))
        self.inv_cat()

    def inv_cat(self, category='Everything'):
        self.selected_category = category
        self.tree.delete(*self.tree.get_children())
        for item in self.Items:
            if item['amount'] > 0 and (category == 'Everything' or item['category'] == category):
                self.tree.insert('', 'end', text=item['item'], values=(item['amount'], item['value']))

    def count_item(self, seller, buyer, name, amount=0, seller_coins=0, buyer_coins=0):
        item = next((item for item in seller if item['item'] == name), None)
        message = 'Select an item to trade.\n'
        if item is not None:
            quantity = item['amount'] if amount is None else amount
            if not isinstance(quantity, int) or quantity <= 0 or quantity > item['amount']:
                message = 'That quantity is not available.\n'
            elif item['value'] < 0 or item['value'] * quantity > buyer_coins:
                message = 'Not enough primeval stones.\n'
            else:
                cost = item['value'] * quantity
                target = next((entry for entry in buyer if entry['item'] == name), None)
                if target is None:
                    target = dict(item, amount=0)
                    buyer.append(target)
                item['amount'] -= quantity
                target['amount'] += quantity
                seller_coins += cost
                buyer_coins -= cost
                message = 'Transaction complete.\n'
        return seller, buyer, seller_coins, buyer_coins, message

    def close_inv(self):
        if not self.canvas.winfo_exists():
            return
        self.canvas.grab_release()
        self.canvas.destroy()
        unbind_owned(getattr(self,'game',self),self.parent,'<Escape>')
        self.parent.focus_set()
