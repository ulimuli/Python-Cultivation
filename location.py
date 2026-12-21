"""Settlement navigation, embedded services and physical player employment."""
import random
import tkinter as tk
from tkinter import ttk
from ui_bindings import bind_owned, unbind_owned
from Inventory_System import Inv_system
from economy import GROUPS, TribeMarket
from map_modes import WorldEconomy
from naming import local_identities
from population import VillagePopulation
from clan_offices import OFFICES, BY_PLACE, opinion
from currency import PrimevalWallet
from caravans import CaravanNetwork
from simulation_time import time_action
from village_location_panels import VillageLocationPanels


class Loc_sys(VillageLocationPanels, PrimevalWallet):
    @property
    def economy_time(self):
        engine = getattr(self,'game',None)
        engine = engine.__dict__.get('_simulation_time') if engine is not None else None
        return engine.now if engine is not None else self.__dict__.get('_economy_time',0)

    @economy_time.setter
    def economy_time(self, value):
        self._economy_time = int(value)
        game = getattr(self,'game',None)
        engine = game.__dict__.get('_simulation_time') if game is not None else None
        if engine is not None: engine._elapsed = int(value)

    def __init__(self, parent, place="Forrest", place_nr=1, dct=1, bls=1, cue=10, second=1,
                 minute=1, hour=1, day=1, month=1, year=1,items=None,user_items=None,coins=None,dwt=None,
                 headless=False):
        self.renting = None
        self.ctr = 0
        self.working = None
        from employment import initial as initial_employment
        self.employment=initial_employment()
        self.dtp = None
        self.ct = 0
        self.upds = True
        self.fmw = None
        self.ttt = 0
        self.ch_plc = None
        self.ch_col = ""
        self.cur_plc = "out of this world"
        self.selected_var = None
        self.label_var = None if headless else tk.StringVar(parent)
        self.parent = parent
        self.place = place
        self.place_nr = place_nr
        self.place_coord = None
        self.tiles_col = {}
        self.world_economy = WorldEconomy(random.getrandbits(63), 7)
        self.ch_col = ""
        self.cur_col = "out of this world"
        self.dct = dct  #all for the time stuff import from main
        self.bls = bls
        self.cue = cue
        self.second = second
        self.minute = minute
        self.hour = hour
        self.day = day
        self.month = month
        self.year = year  # till here main import stuff
        self.seconds = 0
        self.trv_r_time = 0
        self.economy_time = 0
        self.caravans = CaravanNetwork(self)
        self.collection_traits = [

            # 🌍 Attitude toward outsiders
            "welcomes_outsiders",
            "distrusts_outsiders",
            "hostile_to_outsiders",
            "isolationist_sect",
            "allows_outsiders_on_trial",

            # 🤝 Trade & interaction
            "likes_trading",
            "trade_neutral",
            "refuses_trade",
            "controls_trade_strictly",
            "black_market_tolerant",

            # 🏯 Culture & values
            "honors_ancestors",
            "values_strength",
            "values_enlightenment",
            "values_wealth",
            "values_merit",
            "values_bloodline",
            "values_seniority",

            # ⚔️ Conflict & violence
            "quick_to_take_offense",
            "vengeance_oriented",
            "honor_bound",
            "avoids_open_conflict",
            "prefers_duels",
            "collective_punishment",

            # 🧘 Cultivation philosophy
            "orthodox_cultivation",
            "demonic_cultivation",
            "balanced_yin_yang",
            "body_refinement_focused",
            "soul_cultivation_focused",
            "artifact_reliant",
            "pill_dependent",

            # 🧠 Knowledge & secrecy
            "guards_techniques",
            "shares_knowledge_selectively",
            "open_teachings",
            "hoards_manuals",
            "tests_disciples_harshly",

            # 👥 Social structure
            "sect_over_family",
            "family_over_sect",
            "elder_rule",
            "patriarch_rule",
            "council_rule",

            # 🌱 Growth & recruitment
            "recruits_mortals",
            "recruits_only_clan",
            "steals_disciples",
            "adopts_orphans",
            "talent_obsessed",

            # 🌑 Morality & reputation
            "ruthless_methods",
            "benevolent_reputation",
            "neutral_alignment",
            "feared_by_neighbors",
            "respected_by_neighbors",

            # 🏔️ Environment & lifestyle
            "mountain_secluded",
            "urban_sect",
            "nomadic_cultivators",
            "hidden_realm_dwelling",
            "spirit_beast_friendly",

            # ⚖️ Law & discipline
            "strict_rules",
            "lenient_rules",
            "harsh_punishments",
            "rehabilitative_justice",
            "trial_by_strength"
        ]

        self.locations = [
            {"name": "Market Place","call": self.create_marketplace},
            {"name": "Local Inn","call": self.local_inn},
            {"name": "Workplace","call": self.workplace},
            {"name": "Info","call": self.info}
        ]
        self.locations.extend({'name': office.place,
                               'call': lambda place=office.place: self.show_office(place)}
                              for office in OFFICES)
        self.locations.append({'name': 'Mission Board', 'call': self.local_mission_hall})

        self.Inv_Groups = [{'name': name} for name in ('Everything',) + GROUPS]

        self.Items = items
        self.user_items = user_items
        self.user_coins = coins
        self.dwt = dwt
        self.inv = Inv_system()
    def create_ui(self):
        self.loc_location()
        shell=getattr(self.game,'shell',None)
        self.canvas = ttk.Frame(shell.stage if shell is not None else self.parent, padding=8)
        self.canvas.place(x=0, y=0, relwidth=1, relheight=1)
        self.canvas.columnconfigure(0, weight=1)
        self.canvas.rowconfigure(3, weight=1)
        bind_owned(getattr(self,'game',self),self.parent,'<Escape>',self.location_escape)
        header = ttk.Frame(self.canvas); header.grid(row=0, column=0, sticky='ew', pady=(0, 8))
        if shell is None:ttk.Label(header, text='LOCATION', style='Accent.TLabel').pack(side='left')
        ttk.Button(header, text='Close [Esc]', command=self.close_inv).pack(side='right')
        self.map_missions = tk.BooleanVar(self.parent, value=True)
        ttk.Checkbutton(header, text='Missions', variable=self.map_missions,
                        command=lambda: self.village_view._draw_dynamic()).pack(side='right', padx=8)
        from wild_ui import show as show_wild
        ttk.Button(header,text='Wilderness',command=lambda:show_wild(self)).pack(side='right')
        ttk.Button(header, text='Local missions', command=self.show_local_missions).pack(side='right')
        status = ttk.Frame(self.canvas)
        if shell is None:status.grid(row=1, column=0, sticky='ew', pady=4)
        self.location = ttk.Label(header if shell else status, text=f'Location: {self.place}', wraplength=260 if shell else 390)
        self.location.pack(side='left', fill='x', expand=True)
        self.coin = ttk.Label(status, text=f'Primeval stones: {self.user_coins}')
        if shell is None:self.coin.pack(side='right')
        selector = ttk.Frame(self.canvas); selector.grid(row=2, column=0, sticky='ew', pady=5)
        self.collection = 'Local clans'
        ttk.Label(selector, text='Clan:').pack(side='left', padx=(0, 6))
        self.collection_list = tk.Listbox(selector, height=1, width=23, exportselection=False)
        self.collection_list.pack(side='left')
        self.destination_hint = ttk.Label(selector, text='Choose a service or inspect the surrounding trails.', wraplength=340)
        if shell is None:self.destination_hint.pack(side='left', padx=10, fill='x', expand=True)
        ttk.Button(selector,text='Services',command=self.open_location_services).pack(side='right')
        # Keep the programmatic destination API used by office links and old
        # callers, without presenting a dropdown to the player.
        self.dis_loc_loc = tk.StringVar(self.parent, value=self.ch_plc or '')
        body = ttk.Frame(self.canvas); body.grid(row=3, column=0, sticky='nsew', pady=5)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)
        village = ttk.Frame(body) if shell else ttk.LabelFrame(body, text='Village & surroundings', padding=3)
        village.grid(row=0, column=0, sticky='nsew')
        from village_view import VillageView
        self.village_view = VillageView(village, self)
        # Services float above the same map, without replacing or resizing its
        # camera. Dismissing them exposes the exact view the player was using.
        self.activity_host = ttk.Frame(body, width=440, padding=6, relief='ridge', borderwidth=2)
        self._services_visible = False
        self._service_drawer_width = 440
        drawer_header = ttk.Frame(self.activity_host)
        drawer_header.pack(fill='x',pady=(0,4))
        ttk.Label(drawer_header,text='Location services').pack(side='left')
        ttk.Button(drawer_header,text='Back to map',command=self.hide_location_services).pack(side='right')
        self.acf = ttk.LabelFrame(self.activity_host)
        self.acf.pack(fill='both', expand=True)
        def resize_body(event):
            self._service_drawer_width = min(460,max(440,event.width//2))
            if self._services_visible:
                self.activity_host.place_configure(width=self._service_drawer_width)
        body.bind('<Configure>',resize_body)
        travel = ttk.Frame(self.canvas); travel.grid(row=4, column=0, sticky='ew', pady=5)
        self.pb = ttk.Progressbar(travel, orient='horizontal', length=110)
        self.pb.pack(side='left', padx=4)
        ttk.Button(travel, text='Cancel travel', command=self.cancel_travel).pack(side='left', padx=4)
        if shell is None:
            for label, seconds in (('1m',60),('10m',600),('1h',3600),('5h',18000),('1d',86400)):
                ttk.Button(travel, text=label, width=4, command=lambda t=seconds: self.game.request_time(t)).pack(side='left', padx=2)
        controls = getattr(self.game,'time_controls',None)
        if controls is not None and shell is None:
            controls.mount(self.canvas).grid(row=5,column=0,sticky='ew',pady=3)
        self.date = ttk.Label(travel, text=f'{self.day}.{self.month}.{self.year}'); self.date.pack(side='right', padx=5)
        self.ddate = ttk.Label(travel, text=f'{self.hour:02}:{self.minute:02}:{self.second:02}'); self.ddate.pack(side='right')
        self.logger = tk.Text(self.canvas, height=1, width=50, wrap='word',font='GuSmall' if shell else 'TkFixedFont')
        self.logger.grid(row=6, column=0, sticky='ew', pady=4)
        self.collections_list()
        if not self.tiles_col.get(self.place_coord):
            self.destination_hint.configure(text='No village here. Follow valleys, mountain passes and river crossings to a settlement.')
        found = False
        for v in self.locations:
            if v["name"] == self.cur_plc and self.cur_plc != 'Mission Board' and not self.ttt:
                v["call"]()
                found = True
                break

        if not found:
            self.loc_map()
            pass
        if self.canvas.winfo_exists():
            self.village_view.refresh()
            self.hide_location_services()
            if shell is not None:shell.theme_panel(self.canvas)

    def activity_panel(self, title=''):
        self.acf.destroy()
        self.acf = ttk.LabelFrame(self.activity_host, text=title)
        self.acf.pack(fill='both', expand=True)
        if title not in ('Village life','Surroundings'):
            self.show_location_services()

    def show_location_services(self):
        self._services_visible = True
        self.activity_host.place(relx=1,rely=0,anchor='ne',width=self._service_drawer_width,relheight=1)
        self.activity_host.lift()

    def hide_location_services(self):
        self._services_visible = False
        self.activity_host.place_forget()
        self.village_view.canvas.focus_set()

    @time_action
    def open_location_services(self):
        if self._services_visible:
            self.hide_location_services()
            return
        from village_missions import parse_place
        if not self.ttt and parse_place(self.cur_plc):
            self.show_local_mission(self.cur_plc)
            return
        handler = next((v['call'] for v in self.locations
                        if v['name']==self.cur_plc and self.cur_plc!='Mission Board'),None)
        if handler is not None and not self.ttt:
            handler()
        else:
            self.loc_map()
        if self.canvas.winfo_exists():
            self.show_location_services()

    def location_escape(self,event=None):
        if getattr(self,'_services_visible',False):
            self.hide_location_services()
        else:
            self.close_inv()
        return 'break'

    def village_clock(self):
        from village_context import village_clock
        return village_clock(self)

    def village_scene(self, tribe):
        from village_context import scene
        return scene(self,tribe)

    def village_player_position(self, layout, tribe):
        from village_context import player_position
        return player_position(self,layout,tribe)

    def village_map_bounds(self, layout, tribe):
        from village_missions import local_bounds, mission_sites
        r0,c0,r1,c1 = local_bounds(layout,mission_sites(self,tribe,layout))
        top,left,bottom,right = layout.surroundings_bounds
        return min(r0,top),min(c0,left),max(r1,bottom),max(c1,right)

    def village_mission_changed(self):
        if not hasattr(self,'canvas') or not self.canvas.winfo_exists(): return
        self.village_view.refresh()
        self.refresh_local_inspection()

    @staticmethod
    def local_place_name(place):
        from village_missions import parse_place
        site = parse_place(place)
        return site.name if site else place

    def show_mission_on_map(self, ident):
        """The mission board focuses this same location map, without travel."""
        if not hasattr(self,'canvas') or not self.canvas.winfo_exists():
            self.game.loc()
        else:
            # Game overlays can cover a still-live Location panel.
            overlay = getattr(self.game,'overlay',None)
            if overlay is not None and overlay.winfo_exists():
                self.game.close_overlay()
        from village_missions import resolve_site
        tribes = self.ensure_collections()
        for index,tribe in enumerate(tribes):
            if resolve_site(self,tribe,self.village_scene(tribe).layout,ident):
                self.collection_list.selection_clear(0,'end')
                self.collection_list.selection_set(index)
                break
        else:
            self.logger.insert('end','Travel to the issuing village to see this mission, or refresh its closed posting.\n')
            self.show_local_missions()
            return
        self.focus_local_mission(ident)

    def focus_local_mission(self, ident):
        from village_missions import resolve_site, site_for_place
        tribe = self.selected_clan()
        if tribe is None: return
        view = self.village_view
        view.refresh()
        scene = self.village_scene(tribe)
        site = resolve_site(self,tribe,scene.layout,ident) or site_for_place(self,tribe,scene.layout,ident)
        if site is None:
            self.logger.insert('end','This posting is no longer available.\n')
            return
        self.hide_location_services()
        if site.coord is not None:
            view.scale = min(view.scale,2)
            view.center_at(site.coord)
        self.show_local_mission(ident)

    @time_action
    def choose_mission_destination(self, ident):
        from village_missions import resolve_site, site_for_place
        import math
        if getattr(self.game,'academy',{}).get('status') == 'Ceremony':
            self.logger.insert('end','Complete the awakening ceremony first.\n'); return
        if self.ttt:
            self.logger.insert('end','Finish or cancel your current journey first.\n'); return
        tribe = self.selected_clan()
        if tribe is None: return
        layout = self.village_scene(tribe).layout
        site = resolve_site(self,tribe,layout,ident) or site_for_place(self,tribe,layout,ident)
        if site is None or site.coord is None:
            self.logger.insert('end','This mission is away with a world caravan or its posting has closed.\n'); return
        if site.kind == 'escort':
            self.choose_destination('Caravan Hall')
            return
        if self.game.player_planner.enabled:
            self.game.plan_action('visit',{'clan':tribe['name']},place=site.place_key)
            return
        origin = self.village_player_position(layout,tribe)
        if self.cur_col == tribe['name'] and origin == site.coord:
            self.show_local_mission(ident); return
        origin = origin if origin is not None else layout.entry
        route = layout.route(origin,site.coord)
        distance = sum(abs(b[0]-a[0])+abs(b[1]-a[1]) for a,b in zip(route,route[1:]))
        # Local cells cover five metres; foot travel uses five kilometres/hour.
        duration = max(60,math.ceil(distance*3.6))
        if self.cur_col != tribe['name']:
            duration += 6*3600
            self.renting = False; self.ctr = 0
        self.working = False
        self.ch_col,self.ch_plc = tribe['name'],site.place_key
        self.fmw = 1
        self.ttt = self.trv_r_time = duration
        self.dis_loc_loc.set(self.ch_plc)
        self.logger.insert('end',f'Setting out for {site.title}: {math.ceil(duration/60)} minutes.\n')
        self.hide_location_services()
        self.loc_map(); self.village_view.refresh()

    @time_action
    def carry_out_local_mission(self, ident):
        from village_missions import resolve_site
        tribe = self.selected_clan()
        if tribe is None: return
        site = resolve_site(self,tribe,self.village_scene(tribe).layout,ident)
        active = self.game.missions.active
        if site is None or not active or site.id != active['id']:
            self.logger.insert('end','Accept this contract first.\n'); return
        if self.ttt:
            self.logger.insert('end','Finish your journey before carrying out the assignment.\n'); return
        # Keep the established mission settlement responsible for all time,
        # goods, Gu and payments. A map action must never duplicate rewards.
        if active.get('work_done'):
            message = self.game.missions.report()
        elif self.game.player_planner.enabled:
            orders = self.game.player_planner.state['orders']
            if any(o['op'] in ('mission','mission_work') and o['args'].get('ident')==active['id'] for o in orders):
                message = 'Assignment already scheduled. Advance time to continue.'
            else:
                message = self.game.plan_action('mission_work',{'ident':active['id']})
        else:
            message = self.game.missions.complete()
        from field_combat import active as encounter_active
        if encounter_active(self.game):
            self.game.academy_notice = message
            self.game.show_journal()
            return
        self.logger.insert('end',message+'\n') if self.canvas.winfo_exists() else None
        if self.canvas.winfo_exists():
            self.village_view.refresh()
            self.show_local_mission(site.place_key)

    @time_action
    def return_to_mission_hall(self):
        """A real local journey back to the issuing hall, on the same world tile."""
        import math
        if getattr(self.game,'academy',{}).get('status') == 'Ceremony':
            self.logger.insert('end','Complete the awakening ceremony first.\n'); return
        tribe = self.selected_clan()
        if tribe is None: return
        from village_missions import coordinate_for_place
        if self.cur_col == tribe['name'] and coordinate_for_place(self.cur_plc) in (None,(0,0)):
            self.choose_destination('Mission Board')
            return
        if self.game.player_planner.enabled:
            self.game.plan_action('visit',{'clan':tribe['name']},place='Mission Board')
            return
        if self.ttt:
            self.logger.insert('end','Finish or cancel your current journey first.\n'); return
        layout = self.village_scene(tribe).layout
        target = layout.landmark('Mission Board').entrance
        if self.cur_col == tribe['name'] and self.cur_plc == 'Mission Board':
            self.local_mission_hall(); return
        origin = self.village_player_position(layout,tribe) or layout.entry
        route = layout.route(origin,target)
        distance = sum(abs(b[0]-a[0])+abs(b[1]-a[1]) for a,b in zip(route,route[1:]))
        duration = max(60,math.ceil(distance*3.6))+(6*3600 if self.cur_col!=tribe['name'] else 0)
        if self.cur_col != tribe['name']:
            self.renting = False; self.ctr = 0
        self.working = False
        self.ch_col,self.ch_plc = tribe['name'],'Mission Board'
        self.fmw = 1; self.ttt = self.trv_r_time = duration
        self.dis_loc_loc.set('Mission Board')
        self.logger.insert('end',f'Returning to the mission hall: {math.ceil(duration/60)} minutes.\n')
        self.hide_location_services(); self.loc_map(); self.village_view.refresh()

    def village_resident_detail(self, serial):
        tribe = self.selected_clan()
        person = tribe['market'].population.resident(serial) if tribe else None
        if person is None: return 'This resident is no longer living here.'
        from clans import clan_key
        state = getattr(getattr(self,'game',None),'clans',None) or {}
        relation = state.get('records',{}).get(clan_key(self.place_coord,tribe['name']),{}).get('people',{}).get(person['id'],0)
        text = f"Age {person['age']} · {person['gender']} · {person['status']} · Personal relations {relation:+d}"
        if person.get('gu'):
            text += '\nGu: '+ '; '.join(f"R{w['rank']} {w['name']} ({'hungry' if w['hungry'] else 'fed'})" for w in person['gu'])
        return text

    def selected_clan(self):
        tribes = self.ensure_collections()
        indices = self.collection_list.curselection()
        return tribes[indices[0]] if indices and indices[0] < len(tribes) else next(
            (t for t in tribes if t['name'] == self.cur_col), tribes[0] if tribes else None)

    def describe_destination(self, place):
        if getattr(getattr(self,'game',None),'time_busy',lambda:False)(): return
        tribe = self.selected_clan()
        if tribe is None:
            self.destination_hint.configure(text='Wilderness: follow the world map to a settlement.')
            return
        office = BY_PLACE.get(place)
        host = tribe['market'].population.officeholder(office.role) if office else None
        self.destination_hint.configure(text=host['name'] if host else place)

    def enter_service(self, place):
        if self.cur_plc != place:
            self.working = False
        self.cur_plc = place
        self.place = self.local_place_name(place)
        if hasattr(self, 'canvas') and self.canvas.winfo_exists():
            self.location.configure(text='Location: '+self.place)
            self.dis_loc_loc.set(place)

    @time_action
    def choose_destination(self, place):
        if getattr(getattr(self,'game',None),'academy',{}).get('status') == 'Ceremony':
            self.logger.insert('end','Complete the awakening ceremony first.\n'); return
        if place not in self.loc_locations:
            return
        from village_missions import coordinate_for_place
        tribe = self.selected_clan()
        if not tribe or self.ttt:
            return
        if self.cur_col == tribe['name'] and coordinate_for_place(self.cur_plc) in (None, (0,0)):
            self.enter_service(place)
            next(loc['call'] for loc in self.locations if loc['name'] == place)()
            self.village_view.refresh()
            return
        if self.game.player_planner.enabled:
            tribe=self.selected_clan()
            if tribe:self.game.plan_action('visit',{'clan':tribe['name']},place=place)
            return
        if self.ttt:
            self.logger.insert('end', 'Finish or cancel your current journey first.\n')
            return
        tribe = self.selected_clan()
        if tribe is None:
            return
        self.dis_loc_loc.set(place)
        if self.cur_col == tribe['name'] and self.cur_plc == place:
            next(loc['call'] for loc in self.locations if loc['name'] == place)()
            return
        if self.cur_col != tribe['name']:
            self.renting = False; self.ctr = 0
        self.working = False
        self.ch_col, self.ch_plc = tribe['name'], place
        self.fmw = 1
        self.ttt = self.trv_r_time = 3600 if self.cur_col == self.ch_col else 6*3600
        self.logger.insert('end', f'Setting out for {place} in {self.ch_col}: {self.ttt//3600} hours.\n')
        self.hide_location_services()
        self.loc_map(); self.village_view.refresh()

    @time_action
    def cancel_travel(self):
        if not self.ttt:
            return
        planner = self.game.player_planner
        if planner.enabled:
            orders = planner.state['orders']
            if orders and orders[0]['op']=='visit' and orders[0]['place']==self.ch_plc:
                orders.pop(0)
            elif orders:
                planner.state['paused'] = True
        self.ttt = self.trv_r_time = 0; self.fmw = None
        self.ch_col = ''; self.ch_plc = None
        self.pb['value'] = 0
        self.logger.insert('end', 'Journey cancelled; elapsed time is not refunded.\n')
        self.village_view.refresh(); self.loc_map()


    def time_update_steps(self, nsec=0, nmin=0, nhour=0, nday=0, nmonth=0, nyear=0, pt=0):
        yield from self.game.time_engine.advance_local_steps(nsec,nmin,nhour,nday,nmonth,nyear,pt)

    def col_list_update(self,place_coord):
        self.place_coord = place_coord

    def travel(self):
        self.choose_destination(self.dis_loc_loc.get())

    def update_place(self,place):
        self.cur_plc = None
        self.cur_col = None
        self.place = place
        self.ch_col = ""
        self.ch_plc = None
        self.ttt = self.trv_r_time = 0
        self.working = self.renting = False

    def create_collections(self, c, spec, coord, rng):
        group, rank, rarity = spec
        seed = f'{self.world_economy.seed}:{coord}:{c["name"]}'
        market = TribeMarket(group, rank, rarity, 0, seed=seed)
        # Each undiscovered settlement exists from world day zero. Catch-up is
        # deterministic, so discovery order cannot reset its people or economy.
        city = coord in self.world_economy.hubs
        total = rng.randint(30000,90000) if city else rng.randint(1200,9000)
        population = VillagePopulation(seed,total*getattr(self,'population_multiplier',1),c)
        if self.world_economy.generation >= 3 and self.world_economy.geography:
            percent = self.world_economy.geography.region(coord)['farmland_percent']
            population.farmland = population.total*percent//100
        market.population = population
        if city:
            market.primeval_stones = population.total
        if self.world_economy.generation >= 4 or city:
            # Finite opening inventories represent earlier trade. After start,
            # foreign stock can only be replenished by arriving caravans.
            for name, amount in market.demand(90).items():
                if name in market.goods:
                    market.goods[name]['amount'] = min(market.capacity,max(amount,market.goods[name]['amount']))
        market.advance(self.economy_time)
        return {'name': c['name'], 'identity': c, 'Population': population.total,
                'Traits': rng.sample(self.collection_traits, rng.randint(2, 4)),
                'market': market}

    def ensure_collections(self, coord=None, terrain=None, activate=True):
        from clans import clan_key
        coord = self.place_coord if coord is None else coord
        if coord not in self.tiles_col:
            if terrain is None:
                terrain = self.current_map.terrain[coord[0]][coord[1]] if hasattr(self, 'current_map') else str(self.place_nr)
            specs = self.world_economy.specs(coord, terrain)
            rng = random.Random(f'{self.world_economy.seed}:{coord}:tribes')
            self.tiles_col[coord] = [self.create_collections(c, spec, coord, rng)
                for c, spec in zip(local_identities(self.world_economy.seed, coord, len(specs)), specs)]
        calendar = self.caravans.calendar_enabled()
        if calendar:
            keys = {clan_key(coord,tribe['name']) for tribe in self.tiles_col[coord]}
            # During a cooperative world step the shared clock can already show
            # its target while the caravan coordinator is still settling earlier
            # events. Reads must not advance a market beyond that coordinator,
            # or leave its Gu room behind the population and market ledgers.
            self.caravans.settle_dependencies(keys & self.caravans.assignments.keys())
        for tribe in self.tiles_col[coord]:
            key = clan_key(coord,tribe['name'])
            if not calendar or key not in self.caravans.assignments:
                tribe['market'].advance(self.economy_time)
            tribe['Population'] = tribe['market'].population.total
            tribe['market'].imports_caravan_only = self.caravans.world_active
            tribe['market'].market_city = coord in self.world_economy.hubs
        if activate and self.world_economy.geography is not None:
            self.caravans.activate(coord)
        if activate and hasattr(getattr(self,'game',None),'teams'):
            self.game.teams.activate(coord)
        return self.tiles_col[coord]

    def active_tribe(self):
        return next((tribe for tribe in self.ensure_collections() if tribe['name'] == self.cur_col), None)

    def active_market(self):
        tribe = self.active_tribe()
        if tribe is None:
            return None
        if not self.caravans.calendar_enabled():
            tribe['market'].advance(self.economy_time)
        return tribe['market']

    def collections_list(self):
        if not self.collection_list.winfo_exists():
            return
        self.collection_list.delete(0, tk.END)
        for col in self.ensure_collections():
            self.collection_list.insert(tk.END, col['name'])
        names = list(self.collection_list.get(0, 'end'))
        if names:
            self.collection_list.selection_set(names.index(self.cur_col) if self.cur_col in names else 0)
        self.collection_list.bind('<<ListboxSelect>>', self.show_production)

    def show_production(self, event=None):
        selection = self.collection_list.curselection()
        if selection:
            self.hide_location_services()
            tribe = self.ensure_collections()[selection[0]]
            market = tribe['market']
            self.label_var.set(f'{market.product["item"]}\n{market.actual_production_label()}')
            self.village_view.refresh()
            self.describe_destination(self.ch_plc or self.cur_plc or 'Clan Hall')

    def loc_location(self):
        self.loc_locations = list()
        for loc in self.locations:
            self.loc_locations.append(loc["name"])

    def loc_map(self):
        self.activity_panel('Village life')
        tribe = self.selected_clan()
        if tribe is None:
            ttk.Label(self.acf,text='No village occupies this world tile. Travel to a settlement on the world map.',
                      wraplength=340,padding=12).pack(fill='x')
            return
        population = tribe['market'].population
        description = (f"{tribe['name']}\n{population.total:,} residents\n\n"
            'Choose a service or inspect a mission marker in the wilderness. '
            'Space runs time.')
        if self.ttt:
            description += f'\n\nTravelling to {self.local_place_name(self.ch_plc)} in {self.ch_col}: {self.trv_r_time/60:.0f} minutes remaining.'
        ttk.Label(self.acf,text=description,wraplength=340,justify='left',padding=12).pack(fill='x')
        ttk.Button(self.acf,text='Complete clan registry',command=lambda:self.game.show_population(tribe)).pack(anchor='w',padx=12,pady=6)

    def show_office(self, place):
        """Use the existing embedded location panel and its travel system."""
        from clans import clan_key, ensure_clans, standing
        self.activity_panel(place)
        office = BY_PLACE[place]
        tribe = self.active_tribe()
        if tribe is None or self.cur_plc != place or self.ttt > 0:
            ttk.Label(self.acf, text=f'Travel to this clan and its {place} first.', wraplength=390).place(x=10, y=10)
            return
        population = self.active_market().population
        host = population.officeholder(office.role)
        key = clan_key(self.place_coord, tribe['name'])
        entry = ensure_clans(self.game)['records'][key]
        lines = [place + ' | ' + office.purpose]
        if host is None:
            lines += [f'{office.role}: vacant', 'Services resume when a qualified successor takes office.']
        else:
            favor = opinion(self.game, key, host['id'])
            lines += [f"{host['name']} — {office.role}, Rank {host['rank']}",
                      f"Personal relations: {favor} ({standing(favor)}) | Clan: {entry['relation']}"]
        extra_actions = []
        if place == 'Clan Academy':
            lines += ['Training: senior member, 15 clan relations; 8h, 10 primeval stones, 20 contribution.',
                      'At 25 personal relations: 16 contribution and +25% training progress.']
            extra_actions.append(('Academy lessons', self.game.show_academy))
            extra_actions.append(('Gu room & refinement', self.game.show_gu))
        elif place == 'Guard Barracks':
            jobs = population.summary()['jobs']
            lines += [f"Militia: {jobs.get('Militia soldier', 0):,} | Gu guards: {jobs.get('Gu guard', 0):,}",
                      'Patrol: members; 6h, +6 primeval stones, +8 merit/contribution, +3 clan relations.']
            extra_actions.append(('Groups & assignments', self.game.show_teams))
        elif place == 'Clan Treasury':
            lines += ['Members redeem contribution for stones and stored materials.',
                      'Donation: 10 normal specialty materials; +3 clan relations.']
            extra_actions.append(('Contribution exchange', self.game.show_clan_exchange))
        elif place == 'Caravan Hall':
            lines += ['Deliver 5,000 normal Food path units: +5,000 village rations,', '+4 personal and +2 clan relations; members gain 3 merit/contribution.']
            extra_actions.extend((('Caravans & routes', self.game.show_caravans), ('Mission board', self.game.show_missions)))
            extra_actions.append(('Gu & path resources', self.game.show_gu))
        else:
            lines += ['Outsider admission: 25 clan relations and 10 personal relations with the Clan head.',
                      'Birth clansmen and returning members can join while in good standing.']
        lines += ['Audience: 1h; +3 personal, +1 clan relations; once every 48h.',
                  'Other services also improve personal relations. Hostile offices refuse appointments.']
        footer = ttk.Frame(self.acf); footer.pack(side='bottom', fill='x')
        detail_box = ttk.Frame(self.acf); detail_box.pack(fill='both', expand=True, padx=8, pady=6)
        details = tk.Text(detail_box, height=10, wrap='word', borderwidth=0, width=40)
        scroll = ttk.Scrollbar(detail_box, command=details.yview)
        details.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y'); details.pack(fill='both', expand=True)
        details.insert('1.0', '\n'.join(lines)); details.configure(state='disabled')
        self.office_buttons = []
        actions = ttk.Frame(footer); actions.pack(fill='x', padx=6, pady=6)
        for index, (label, action) in enumerate(office.actions):
            button = ttk.Button(actions, text=label,
                                state='normal' if host else 'disabled',
                                command=lambda action=action: self.office_action(place, action))
            actions.columnconfigure(index, weight=1)
            button.grid(row=0, column=index, sticky='ew', padx=2)
            self.office_buttons.append(button)
        if extra_actions:
            links = ttk.Frame(footer); links.pack(fill='x', padx=6, pady=(0, 6))
            for label, command in extra_actions:
                ttk.Button(links, text=label, command=command).pack(side='left', padx=2)

    def office_action(self, place, action):
        message = self.game.plan_action('office',dict(place=place,action=action))
        if message is None:return
        # Time advancement can rebuild the panel; never retain widgets or hosts.
        self.game.output.insert('end', message + '\n')
        if hasattr(self, 'logger') and self.logger.winfo_exists():
            self.logger.insert('end', message + '\n')
            self.logger.yview('end')
        if hasattr(self, 'canvas') and self.canvas.winfo_exists():
            self.show_office(place)
            self.coin.config(text=f'Primeval stones: {self.user_coins}')

    def create_marketplace(self):
        self.activity_panel('Market')
        if self.active_market() is None:
            ttk.Label(self.acf, text='Travel to a tribe first to visit its market.').place(x=10, y=20)
            return
        self.market_label = ttk.Label(self.acf, wraplength=400)
        self.market_label.place(x=5, y=5)
        self.trade_tree = ttk.Treeview(self.acf, columns=('stock', 'buy', 'sell', 'owned'), height=6)
        self.trade_tree.heading('#0', text='Resource')
        self.trade_tree.column('#0', width=205, minwidth=100)
        for column, title in [('stock','Stock'), ('buy','Buy'), ('sell','Sell'), ('owned','Yours')]:
            self.trade_tree.heading(column, text=title)
            self.trade_tree.column(column, width=46, minwidth=35, anchor='e')
        self.trade_tree.place(x=5, y=65, width=393, height=145)
        scroll = ttk.Scrollbar(self.acf, command=self.trade_tree.yview)
        scroll.place(x=398, y=65, height=145)
        self.trade_tree.config(yscrollcommand=scroll.set)
        for index, (label, amount, buying) in enumerate([
                ('Buy 1',1,True), ('Buy max',None,True), ('Sell 1',1,False), ('Sell max',None,False)]):
            ttk.Button(self.acf, text=label, command=lambda amount=amount, buying=buying:
                       self.count_item(amount, buying)).place(x=5+index*102, y=215, width=98)
        note = ttk.Label(self.acf,text='Select goods to see local demand.')
        note.place(x=5,y=245)
        def demand(event):
            market = self.active_market()
            name = self.trade_tree.focus()
            if market and name in market.goods:
                needed = market.demand(14).get(name,0)
                stock = market.goods[name]['amount']
                note.configure(text=f'14-day demand {needed:,} · Shortfall {max(0,needed-stock):,}')
        self.trade_tree.bind('<<TreeviewSelect>>',demand)
        self.marketplace()

    def clan_price_modifier(self):
        if not hasattr(self,'game') or self.cur_col is None: return 1.0
        from clans import clan_key, buy_multiplier
        return buy_multiplier(self.game,clan_key(self.place_coord,self.cur_col))

    def marketplace(self):
        market = self.active_market()
        if market is None or not hasattr(self, 'trade_tree') or not self.trade_tree.winfo_exists():
            return
        selected = self.trade_tree.focus()
        self.trade_tree.delete(*self.trade_tree.get_children())
        market.accept_inventory(self.user_items)
        owned = {item['item']: item['amount'] for item in self.user_items}
        for name, entry in market.goods.items():
            tier = 'N' if entry['rank'] == 0 else f"R{entry['rank']}"
            label = f"{tier} {entry['rarity']} {entry['category'].removesuffix(' path')}"
            self.trade_tree.insert('', tk.END, iid=name, text=label,
                values=(entry['amount'], market.price(name, True, buy_multiplier=self.clan_price_modifier()), market.price(name, False), owned.get(name, 0)))
        if selected and self.trade_tree.exists(selected):
            self.trade_tree.focus(selected)
            self.trade_tree.selection_set(selected)
            self.trade_tree.see(selected)
        self.market_label.config(text=f'{self.cur_col} | Treasury: {market.coins} primeval stones\n'
                                  f'Produces {market.product["item"]}: {market.actual_production_label()}')
        self.coin.config(text=f'Primeval stones: {self.user_coins}')

    def local_inn(self):
        if self.cur_plc == "Local Inn":
            self.activity_panel('Inn')
            ttk.Label(self.acf, text="You can rent a room. \nYou will be deducted 10 primeval stones per day.").place(x=50, y=100)

            ttk.Button(self.acf, text="Start Renting", command=lambda: self.rent(ntime=None, renting=True)).place(x=100,
                                                                                                               y=200)
            ttk.Button(self.acf, text="Stop Renting", command=lambda: self.rent(ntime=None, renting=False)).place(x=210,
                                                                                                              y=200)

    def rent(self, ntime=0, hour=None, renting=None):
        if renting is not None:
            self.renting = renting
        if ntime is None:
            self.logger.insert(tk.END, 'You started renting.\n' if self.renting else 'You stopped renting.\n')
            return
        if self.renting:
            days, self.ctr = divmod(self.ctr + ntime, 86400)
            affordable = min(int(days), int(self.user_coins // 10))
            self.user_coins -= affordable * 10
            market = self.active_market()
            if market is not None:
                market.population.household_stones += affordable * 10
            if affordable < days:
                self.renting = False
                self.ctr = 0
        if hasattr(self, 'coin') and self.coin.winfo_exists():
            self.coin.config(text=f'Primeval stones: {self.user_coins}')

    def workplace(self,dtp=None):
        if dtp is not None:
            self.dtp = dtp
        if self.cur_plc == 'Workplace' and not self.ttt:
            from village_work import populate_workplace
            populate_workplace(self)


    def work(self, ntime=0, hour=None, working=None):
        # Employment is a physical workshop activity. Neither a stale drawer
        # nor a restored employment flag can earn wages while traveling away.
        tribe = self.active_tribe()
        onsite = bool(tribe and self.cur_col == tribe['name']
                      and self.cur_plc == 'Workplace' and not self.ttt)
        if working is not None:
            if working and not onsite:
                self.logger.insert('end','Travel to the Workshops before applying for work.\n')
                return
            self.working = working
        if self.working and not onsite:
            self.working = False
        if ntime is None:
            self.logger.insert(tk.END, 'You started working.\n' if self.working else 'You stopped working.\n')
            return
        if self.working and self.dtp:
            start = self.hour * 3600 + self.minute * 60 + self.second
            def worked_until(value):
                days, remaining = divmod(value, 86400)
                return days * self.dtp.count(1) * 3600 + sum(
                    max(0, min(3600, remaining - index * 3600))
                    for index, category in enumerate(self.dtp) if category == 1)
            from employment import accrue,can_work
            if can_work(self.game):self.working=False
            else:accrue(self,worked_until(start + ntime) - worked_until(start))
        if hasattr(self, 'coin') and self.coin.winfo_exists():
            self.coin.config(text=f'Primeval stones: {self.user_coins}')

    def info(self):
        self.activity_panel('Village registry')
        tribe = self.active_tribe()
        market = self.active_market()
        if tribe is None:
            ttk.Label(self.acf, text='Select and travel to a tribe to learn about it.').place(x=10, y=10)
            return
        lines = [tribe['name'], f'Population: {tribe["Population"]:,}',
                 f'Produces: {market.product["item"]}', f'Production: {market.actual_production_label()}',
                 f'Also produces normal {market.specialty.lower()}.',
                 f'Storage: {market.capacity} units/resource',
                 f'Imports: other Dao paths, up to Rank {market.rank}',
                 'Residents have jobs, ages, social status and cultivation ranks.']
        ttk.Label(self.acf, text='\n'.join(lines), wraplength=395, justify='left').place(x=10, y=10)
        ttk.Button(self.acf, text='Village residents & economy',
                   command=lambda: self.game.show_population(tribe)).place(x=10, y=225)

    def count_item(self, amount=1, g=False):
        if self.ttt:
            self.logger.insert('end', 'Complete your journey before trading.\n')
            return
        market = self.active_market()
        if market is None:
            return
        name = self.trade_tree.focus()
        message=self.game.plan_action('buy_resource',dict(item=name,quantity=amount,buying=g,
                                      budget=self.user_coins),label=('Buy ' if g else 'Sell ')+name)
        if message is None:return
        self.logger.insert(tk.END, message + '\n')
        self.logger.yview(tk.END)
        self.marketplace()
        self.game.refresh_stats()

    def close_inv(self):
        if not self.canvas.winfo_exists():
            return
        self.canvas.grab_release()
        self.canvas.destroy()
        unbind_owned(getattr(self,'game',self),self.parent,'<Escape>')
        self.parent.focus_set()
