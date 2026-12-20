"""Clan stronghold, field contracts and live traffic on one local map."""
import math
import tkinter as tk
from tkinter import ttk

from frontier import party_position
from simulation_time import time_action
from village_missions import mission_sites, place_for_site

SERVICES = (
    ('Clan Hall','Clan Hall'), ('Academy','Clan Academy'),
    ('Mission Hall','Mission Board'), ('Market','Market Place'),
    ('Treasury','Clan Treasury'), ('Barracks','Guard Barracks'),
    ('Workshops','Workplace'), ('Inn','Local Inn'),
    ('Caravan Hall','Caravan Hall'), ('Registry','Info'),
)


class VillageView:
    def __init__(self, parent, local):
        self.local = local
        self._closed = False
        self._redraw_job = None
        self.entries = []
        self.layout = self.tribe = self.life = None
        self._ground = None
        self._drag = None
        self.scale = 1
        self.focus = (0,0)
        self.pins = []
        self.selected = None
        self.sites = ()
        self.mode = tk.StringVar(parent, 'Terrain')
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)
        bar = ttk.Frame(parent)
        bar.grid(row=0,column=0,sticky='ew',pady=(0,5))
        for mode in ('Terrain','Missions','Resources','Guard duty','Wilderness'):
            ttk.Radiobutton(bar,text=mode,variable=self.mode,value=mode,
                            command=self._draw_dynamic).pack(side='left',padx=3)
        for label, fn in (('+',lambda:self.zoom(1)), ('−',lambda:self.zoom(-1)), ('Fit',self.fit)):
            ttk.Button(bar,text=label,width=4,command=fn).pack(side='right')
        self.canvas = tk.Canvas(parent,bg='#101e1c',highlightthickness=0,width=240,height=220)
        self.canvas.grid(row=1,column=0,sticky='nsew')
        self.canvas.bind('<Configure>',lambda event:self.redraw())
        self.canvas.bind('<Destroy>',lambda event:self.close())
        self.canvas.bind('<MouseWheel>',lambda e:self.zoom(1 if e.delta>0 else -1,e))
        self.canvas.bind('<Button-3>',lambda e:setattr(self,'_drag',(e.x,e.y,self.focus)))
        self.canvas.bind('<B3-Motion>',self.drag)
        self.canvas.bind('<Button-1>',self.click)
        self.canvas.bind('<Motion>',self.hover)
        self.hint = ttk.Label(parent,text='Wheel to zoom   ·   Right drag to pan   ·   Select a trail to travel',width=1)
        self.hint.grid(row=2,column=0,sticky='ew',pady=4)
        side = ttk.Frame(parent,padding=(10,0,0,0))
        side.grid(row=0,column=1,rowspan=3,sticky='ns')
        self.title = ttk.Label(side,style='Accent.TLabel',wraplength=265)
        self.title.pack(fill='x')
        self.stats = ttk.Label(side,justify='left',wraplength=268)
        self.stats.pack(fill='x',pady=5)
        self.buttons = {}
        services = ttk.Frame(side)
        services.pack(fill='x')
        for index,(label,place) in enumerate(SERVICES):
            button = ttk.Button(services,text=label,width=13,command=lambda p=place:local.choose_destination(p))
            button.grid(row=index//2,column=index%2,sticky='ew',padx=1,pady=1)
            self.buttons[place] = button
        services.columnconfigure((0,1), weight=1)
        self.travel = ttk.Button(side,text='Return to village',command=self.go)
        self.travel.pack(fill='x',pady=4)
        self.details = ttk.Label(side,wraplength=270,justify='left')
        self.details.pack(fill='x')
        self.traffic = tk.Listbox(side,height=4,width=34,bg='#142724',fg='#bfdfcd',
                                  selectbackground='#326655',relief='flat',exportselection=False)
        self.traffic.pack(fill='both',expand=True,pady=4)
        self.traffic.bind('<<ListboxSelect>>',self.inspect_duty)


    def close(self):
        self._closed = True
        if self._redraw_job is not None:
            self.canvas.after_cancel(self._redraw_job)
            self._redraw_job = None

    def refresh(self):
        if self._closed:
            return
        tribe = self.local.selected_clan()
        if tribe is not self.tribe:
            self.focus = (0,0)
            self.scale = 1
            self.selected = self._ground = None
        self.tribe = tribe
        for button in self.buttons.values():
            button.configure(state='normal' if tribe and not self.local.ttt else 'disabled')
        if not tribe:
            self.layout = self.life = None
            self.canvas.delete('all')
            self.title.configure(text='Wilderness')
            self.stats.configure(text='Travel to a settlement on the world map.')
            self.travel.configure(state='disabled')
            self.traffic.delete(0,'end')
            self.entries = []
            self.details.configure(text='')
            return
        scene = self.local.village_scene(tribe)
        self.layout, self.life = scene.layout, scene.life
        market = tribe['market']
        pop = self.life.population
        summary = pop.summary()
        masters = pop.total-summary['ranks'].get(0,0)
        self.title.configure(text=tribe['identity']['village'] if tribe.get('identity') else tribe['name'])
        self.village = self.local.game.teams.villages.get(self.life.key,{})
        self.stats.configure(text=(
            f"{pop.total:,} residents  ·  {masters:,} Gu Masters\n"
            f"{market.coins:,.0f} stones  ·  {pop.food//max(1,pop.total)} days of food\n"
            f"{summary['jobs'].get('Gu guard',0):,} Gu guards  ·  Security {self.village.get('security',0)}/100"))
        self.sites = mission_sites(self.local,tribe,self.layout)
        network = self.local.caravans
        key = self.life.key
        self.convoys = network.source_shipments(key)+network.target_shipments(key)
        self.routes = network.local_routes(key)
        self.redraw()

    def screen(self, coord):
        row,col = coord
        return (self.width/2+(col-self.focus[1])*self.horizontal,
                self.height/2+(row-self.focus[0])*self.unit)

    def world(self,x,y):
        return (round(self.focus[0]+(y-self.height/2)/self.unit),
                round(self.focus[1]+(x-self.width/2)/self.horizontal))

    def center_at(self,coord):
        self.focus = tuple(max(-500,min(500,n)) for n in coord)
        self.redraw()

    def fit(self):
        self.scale = 1
        self.center_at((0,0))

    def pan(self,rows,columns):
        self.center_at((self.focus[0]+rows,self.focus[1]+columns))

    def drag(self,event):
        if self._drag and self.layout:
            x,y,(row,col) = self._drag
            self.focus = (max(-500,min(500,row+(y-event.y)/self.unit)),
                          max(-500,min(500,col+(x-event.x)/self.horizontal)))
            if self._redraw_job is None:
                self._redraw_job = self.canvas.after(16,self._finish_drag)

    def _finish_drag(self):
        self._redraw_job = None
        self.redraw()

    def zoom(self,direction,event=None):
        if not self.layout:
            return
        old = self.scale
        self.scale = min(5,max(1,old*1.35**direction))
        if event:
            anchor = self.world(event.x,event.y)
            self.center_at(tuple(b+(a-b)*old/self.scale for a,b in zip(self.focus,anchor)))
        else:
            self.redraw()

    def redraw(self):
        if self._closed or not self.layout:
            return
        c = self.canvas
        self.width,self.height = c.winfo_width(),c.winfo_height()
        self.unit = self.height*self.scale/1070
        self.horizontal = self.width*self.scale/1070
        stamp = self.width,self.height,self.focus,self.scale,self.layout.seed
        if stamp != self._ground:
            self._ground = stamp
            c.delete('all')
            for y in range(7,self.height,16):
                for x in range(6,self.width,12):
                    row,col = self.world(x,y)
                    if max(abs(row),abs(col)) > 500:
                        continue
                    glyph,color,_ = self.layout.terrain(row,col)
                    c.create_text(x,y,text=glyph,fill=color,font=('Consolas',11))
            x,y = self.screen((0,0))
            size = max(25,min(self.horizontal,self.unit)*(85 if self.layout.city else 70))
            self.wall = size
            c.create_rectangle(x-size,y-size,x+size,y+size,fill='#253c32',outline='#d5b770',width=2)
            for dx in (-size,size):
                for dy in (-size,size):
                    c.create_rectangle(x+dx-4,y+dy-4,x+dx+4,y+dy+4,fill='#dfbd74')
            # A single walled settlement symbol with a tiered clan hall.
            for level in range(3):
                roof = size*(.32+.14*level)
                top = y+size*(-.75+.39*level)
                c.create_rectangle(x-roof*.6,top+size*.22,x+roof*.6,top+size*.48,
                                   fill='#b4884c',outline='#e3c484')
                c.create_polygon(x-roof,top+size*.18,x-roof*.5,top+size*.17,x,top,
                                 x+roof*.5,top+size*.17,x+roof,top+size*.18,
                                 x+roof*.7,top+size*.32,x-roof*.7,top+size*.32,
                                 fill='#83b59b',outline='#cfdfb8')
            c.create_rectangle(x-size*.16,y+size*.35,x+size*.16,y+size*.6,fill='#10221d')
            c.create_line(x-size*.2,y+size,x+size*.2,y+size,fill='#10221d',width=4)
        self._draw_dynamic()

    def pin(self,coord,symbol,color,description,kind,value):
        x,y = self.screen(coord)
        if not (0<=x<=self.width and 0<=y<=self.height):
            return
        self.pins.append((x,y,description,kind,value))
        self.canvas.create_oval(x-9,y-9,x+9,y+9,fill='#122422',outline=color,tags='live')
        self.canvas.create_text(x,y,text=symbol,fill=color,font=('Consolas',11,'bold'),tags='live')

    def _draw_dynamic(self):
        if self._closed or not self.layout or self._ground is None:
            return
        c = self.canvas
        c.delete('live')
        self.pins = []
        mode = self.mode.get()
        local = self.local
        now = local.economy_time
        entries = []
        clusters = {}
        if mode=='Wilderness':
            from wild_ui import pins
            pins(self)
        for site in (() if mode=='Wilderness' else self.sites):
            if site.status == 'Group at work' or site.coord is None:
                continue
            if site.status != 'Your contract':
                if not local.map_missions.get():
                    continue
                if mode == 'Resources' and site.kind != 'discovery':
                    continue
                if mode == 'Guard duty' and site.kind not in ('watch','patrol','escort'):
                    continue
                if site.coord == (0,0) and mode != 'Missions':
                    continue
            clusters.setdefault(site.coord,[]).append(site)
        for point,sites in clusters.items():
            owned = any(s.status == 'Your contract' for s in sites)
            symbol = 'G' if sites[0].kind=='discovery' else '?'
            if len(sites)>1:
                symbol = str(len(sites))
            if owned:
                symbol = '!'
            self.pin(point,symbol,'#ffb05e' if owned else '#e3d685',
                     sites[0].title if len(sites)==1 else f'{len(sites)} contracts','sites',[s.id for s in sites])
        if mode=='Resources':
            self.pin((134,-136),'F','#c6d477','Clan farmland · food reserves','farm',None)
        for task in self.village.get('tasks',{}).values():
            offer = task.get('offer') or {}
            if not offer or offer['kind']=='escort':
                continue
            point = party_position(self.layout,task,now,local.caravans)
            watch = offer['kind']=='watch'
            stage = 'On duty'
            if task.get('local_mission_version'):
                if now < task['work_start']:
                    stage = 'Outbound'
                elif now >= task['work_end']:
                    stage = 'Returning'
            label = f"{stage} · {offer['title']}"
            entries.append((label,'sites',[offer['id']]))
            if point and point != (0,0):
                self.pin(point,'W' if watch else 'P','#a6cafe' if watch else '#79e0ad',label,'sites',[offer['id']])
        network = local.caravans
        key = self.life.key
        if mode == 'Guard duty':
            for route in sorted(self.routes,key=network.danger,reverse=True):
                other = route['b'] if route['a']==key else route['a']
                entries.append((f"{network.danger(route)}% risk · {other.split(':',1)[-1]}",'route',route['id']))
        for convoy in self.convoys:
            stage = convoy['stage']
            label = f"#{convoy['id']} · {stage} · R{convoy['guard_rank']} guard"
            entries.append((label,'convoy',convoy['id']))
            if convoy['id'] not in network.shipments:
                continue
            if tuple(network.position(convoy,now)) == tuple(local.place_coord):
                route = network.routes[convoy['route']]
                other = route['end'] if tuple(route['start'])==tuple(local.place_coord) else route['start']
                dr,dc = (b-a for a,b in zip(local.place_coord,other))
                radius = 150
                departing = convoy['target'] if stage == 'Returning' else convoy['source']
                if departing == key and stage in ('Traveling','Returning'):
                    elapsed = max(0,now-convoy['depart_day']*86400)
                    radius += min(305,round(elapsed/12))
                if abs(dr)>abs(dc):
                    point = (radius if dr>0 else -radius,0)
                else:
                    point = (0,radius if dc>0 else -radius)
                self.pin(point,'>','#eeac73',label,'convoy',convoy['id'])
        if entries != self.entries:
            self.entries = entries
            self.traffic.delete(0,'end')
            for label,_,_ in entries:
                self.traffic.insert('end',label)
        player = local.village_player_position(self.layout,self.tribe)
        if player and player != (0,0):
            x,y = self.screen(player)
            c.create_text(x,y-16,text='▼',fill='white',tags='live')
        self.travel.configure(state='disabled' if local.ttt else 'normal')
        if self.selected:
            label = self.layout.terrain(*self.selected)[2]
            distance = sum(abs(a-b) for a,b in zip(player or (0,0),self.selected))
            self.travel.configure(text=f'Travel · {label} · {max(1,math.ceil(distance*.06))} min')
            x,y = self.screen(self.selected)
            c.create_rectangle(x-7,y-7,x+7,y+7,outline='white',tags='live')
        else:
            self.travel.configure(text='Return to village' if player != (0,0) else 'Center on village')
        if mode=='Wilderness':
            self.details.configure(text='1–5  Beast leader rank    S  Resource site')
            return
        self.details.configure(text='W  Watch    P  Party    >  Caravan' if mode!='Resources'
                               else 'G  Wild Gu    F  Farmland\n'+self.layout.specialty)

    def hit(self,event):
        return [p for p in self.pins if math.hypot(p[0]-event.x,p[1]-event.y)<=10]

    def hover(self,event):
        if not self.layout:
            return
        hits = self.hit(event)
        coord = self.world(event.x,event.y)
        label = self.layout.terrain(*coord)[2] if max(map(abs,coord))<=500 else 'Beyond the local trails'
        self.hint.configure(text='  ·  '.join(p[2] for p in hits) or label+'  ·  Select a destination')

    @time_action
    def click(self,event):
        if not self.layout or self._closed:
            return
        hits = self.hit(event)
        if hits:
            ids = [ident for _,_,_,kind,values in hits if kind=='sites' for ident in values]
            if ids:
                self.inspect('sites',list(dict.fromkeys(ids)))
            else:
                self.inspect(*hits[-1][3:])
            return
        x,y = self.screen((0,0))
        point = self.world(event.x,event.y)
        if max(abs(x-event.x),abs(y-event.y)) <= self.wall:
            self.selected = None
            self.local.hide_location_services()
        elif max(map(abs,point)) <= 500:
            self.selected = point
        self._draw_dynamic()

    @time_action
    def inspect_duty(self,event):
        selection = self.traffic.curselection()
        if selection and selection[0] < len(self.entries):
            self.inspect(*self.entries[selection[0]][1:])

    def inspect(self,kind,value):
        if kind=='wild':
            from wild_ui import show
            show(self.local,value)
            return
        if kind == 'sites':
            if len(value)==1:
                self.local.show_local_mission(value[0])
            else:
                self.local.show_local_missions(value)
        elif kind == 'route':
            network = self.local.caravans
            route = network.routes.get(value)
            if route:
                frame = self.local._local_panel('Road security')
                self.local._local_text(frame, f"{route['a']} ↔ {route['b']}\n"
                    f"Route security   {network.security(route)}/100\n"
                    f"Current danger   {network.danger(route)}%\n"
                    "Gu Master patrols and guard shifts improve security. It decays over time.")
                ttk.Button(frame,text='Local missions',command=self.local.show_local_missions).pack(fill='x')
        elif kind == 'convoy':
            shipment = self.local.caravans.shipments.get(value)
            if shipment:
                frame = self.local._local_panel('Caravan '+str(value))
                guard = shipment.get('npc_team') or ('Your group' if shipment.get('joined') else 'Clan guard')
                self.local._local_text(frame, f"{shipment['stage']}   ·   Rank {shipment['guard_rank']} guard\n"
                    f"{shipment['source']} → {shipment['target']}\nEscort   {guard}\n"
                    f"Cargo   {shipment['quantity']:,} units\nArrival day   {shipment['arrival_day']}")
                ttk.Button(frame,text='World trade routes',command=self.local.game.show_caravans).pack(fill='x')
        else:
            self.local.choose_destination('Info')

    @time_action
    def go(self):
        if self.selected:
            place = place_for_site('trail',self.selected,'trail',self.layout.terrain(*self.selected)[2])
            self.selected = None
            self.local.choose_mission_destination(place)
            self.refresh()
        elif self.local.village_player_position(self.layout,self.tribe) != (0,0):
            self.local.return_to_mission_hall()
        else:
            self.fit()

    def select_resident(self,serial):
        person = self.life.resident_state(serial,self.local.economy_time) if self.life else None
        if not person:
            return False
        frame = self.local._local_panel(person['name'])
        self.local._local_text(frame,person['activity']+'\n'+self.local.village_resident_detail(serial))
        return True

