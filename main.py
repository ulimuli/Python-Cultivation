if __name__=='__main__':
    from parallel_runtime import maybe_relaunch
    maybe_relaunch(__file__)

import random
import tkinter as tk
from tkinter import ttk, messagebox
from economy import GROUPS, resource, production_text
from map_modes import MODES, COLORS, legend
from Map import Map
from Inventory_System import Inv_system
from location import Loc_sys
from simulation_time import time_action
from daily_plan import DailyPlanner
from start import Starting
from mao_generator import Map_generator
from map_zoom import attach_zoom
from currency import PrimevalWallet, balance
from ui_bindings import bind_owned, unbind_owned, release_owned
from cultivation import breakthrough, realm, rank_of, stage_of, rank_name, STAGES, WALLS, ESSENCE, grade, rate, barrier, sync as sync_cultivation


def cache_map_frame(cache, key, cells):
    """Bound view snapshots by letters as well as view count, including at 8K."""
    cache.pop(key, None)
    cache[key] = cells
    count = sum(len(row) for frame in cache.values() for row in frame)
    while len(cache) > 1 and (len(cache) > 12 or count > 600_000):
        oldest = cache.pop(next(iter(cache)))
        count -= sum(map(len, oldest))

class Game(PrimevalWallet, DailyPlanner):
    @property
    def time_engine(self):
        engine = self.__dict__.get('_simulation_time')
        if engine is None:
            from simulation_time import SimulationTime
            engine = self._simulation_time = SimulationTime(self)
        return engine

    def time_run_block_reason(self):
        if (getattr(self,'wild',None) or {}).get('dead'):
            return 'You died. Load a save or start a new life.'
        from field_combat import active
        if active(self): return 'Resolve the encounter in your Journal'
        if self.academy['status']=='Ceremony': return 'Complete the awakening ceremony first'
        panel = getattr(self,'overlay',None)
        if panel is not None and panel.winfo_exists() and getattr(getattr(self,'display_settings',None),'pause_on_menus',True): return 'Close the open menu to run time'
        if getattr(self.loc_sys,'_services_visible',False) and getattr(self.display_settings,'pause_on_menus',False):
            canvas = getattr(self.loc_sys,'canvas',None)
            if canvas is not None and canvas.winfo_exists(): return 'Close location services to run time'
        return None

    def __init__(self):
        self._simulation_failed = False
        self.character = None
        self.clans = None
        from academy import legacy
        from aperture import initial
        self.academy = legacy()
        self.aperture = initial(self)
        self.bls = int(100)  #speed of cultivation percent
        self.cue = int(0)  # cultivation *points*
        self.rea = int(1)  #cultivation realm in number
        self.rsn = int(1)  #cultivation lvl in a realm
        self.step = "Rank 1 Gu Master"  # realm name
        self.cr = 100
        self.acr = int(100)
        self.psc = None  #part of a sect
        self.rwsi = int(0)  #the relation with the sect you are currently in
        self.gs = None  #gender
        self.nm = None  #name
        self.cp = int(0)  #combat power
        self.sr = 0  #sect rank
        self.rp = int(0)  #reputation in sects
        self.second = int(0)
        self.minute = int(0)
        self.hour = int(0)
        self.day = int(1)
        self.month = int(1)
        self.year = int(103)
        self.btc = int(0)  #base travel cost time
        self.dct = int(0)  #daily cultivation time
        self.place = None  #player location
        self.dft = int(2)  # daily free time need
        self.dsn = int(6)   # daily sleep need
        self.dwt = int(0)   # daily work time
        self.dea = int(0)   # daily eat amount
        self.selected_group = 1 # standard activity (time manager)
        self.daily_schedule = None
        self.Activities = [
            {"name": "Cultivation", "color": "#bfbfbf"},
            {"name": "Work", "color": "#6b8e23"},
            {"name": "Free Time", "color": "#9370db"},
            {"name": "Sleep", "color": "#5b7bd5"},
            {"name": "Eat","color": "#FFD700"}
        ]
        self.hours = [3]*6 + [4] + [0]*8 + [1]*6 + [4] + [2]*2
        self.Items = [resource(group) for group in GROUPS]
        self.user_items = [resource('Food path', amount=8000), resource('Wood path', amount=750)]

        self.coins = int(10)
        self.loc_nr = 0


        self.dct, self.dwt, self.btc = 8, 6, 20
        self.completed_activity = []


    def del_butn(self):
        for index in range(1, 5):
            button = getattr(self, f'butt{index}', None)
            if button is not None:
                button.destroy()
                setattr(self, f'butt{index}', None)


    @time_action
    def combat(self):
        if self.academy.get('journey'):
            from field_combat import active, start_spar
            if not active(self): self.academy_notice = start_spar(self)
            self.show_journal()
            return
        from academy import restricted
        if restricted(self):
            self.output.insert('end','Learn martial fundamentals at the academy before field combat.\n')
            self.show_academy(); return
        self.cancel_time_advance()
        self.del_butn()
        lwp = max(1, self.cp - 50)
        hwp = self.cp + 50
        self.output.insert(tk.END, "Who do you want to fight with?\n")
        self.output.insert(tk.END, "\n")
        from naming import personal_name, PERSON_NAME_COUNT
        for index in range(1,5):
            enemy = random.randrange(lwp,hwp)
            name = personal_name(random.randrange(PERSON_NAME_COUNT))
            self.output.insert('end',f'{index}. {name} · Combat: {enemy}\n')
            button = tk.Button(self.root,height=2,width=4,text=str(index),
                               command=lambda enemy=enemy:self.finish_fight(enemy))
            button.place(x=559+(index-1)%2*70,y=340+(index-1)//2*40)
            setattr(self,f'butt{index}',button)
        self.output.yview('end')

    def finish_fight(self,enemy):
        self.resolve_fight(enemy)
        self.del_butn()
        self.output.yview('end')

    @time_action
    def resolve_fight(self, enemy):
        if self.gu.state['school']['required'] or self.gu.state['next_id']:
            ready,message,power = self.gu.activate_combat()
            if not ready:
                self.output.insert('end',message+'\n'); return
            from clan_offices import occupied_time
            occupied_time(self,300,trading=False)
            self.output.insert('end',message+'\n')
        else:
            power = self.cp  # Existing characters keep their old bare combat model.
        self.output.insert('end','You won against your enemy\n' if power > enemy else 'You lost but were able to survive\n')
        self.refresh_stats()


    def window(self, run_loop=True, root=None, snapshot=None, controller=None, prepared=False):
        from runtime_dependencies import ensure_renderer
        ensure_renderer()
        from saves import PLAYER_FIELDS, validate
        if snapshot is not None and not prepared:
            snapshot = validate(snapshot)
            import copy
            for key in PLAYER_FIELDS:
                setattr(self, key, copy.deepcopy(snapshot['player'][key]))
        self.controller = controller
        from app_settings import AppSettings
        self.display_settings = controller.settings if controller is not None else AppSettings()
        self.root = root or tk.Tk()
        self.root.title('Python Cultivation - Gu Master')
        if controller is None:self.root.geometry('1000x760')
        self.root.minsize(760, 600)
        from ui_theme import theme_for, apply_window
        self.ui_theme=theme_for(self.root,self.display_settings)
        if run_loop:apply_window(self.root,self.display_settings)
        sync_cultivation(self)
        if prepared:
            self.loc_sys.parent = self.root
            self.loc_sys.label_var = tk.StringVar(self.root)
        else:
            self.loc_sys = Loc_sys(self.root, items=self.Items, user_items=self.user_items,
                                   coins=self.coins, dwt=self.dwt)
            self.loc_sys.second, self.loc_sys.minute, self.loc_sys.hour = self.second, self.minute, self.hour
            self.loc_sys.game = self
            from missions import ClanMissions
            self.missions = ClanMissions(self)
            from teams import TeamNetwork
            self.teams = TeamNetwork(self)
            from gu import GuNetwork
            self.gu = GuNetwork(self)
        self.loc_sys.dtp = self.hours
        from time_controls import TimeControls
        self.time_controls = TimeControls(self)
        self.time_controls.set_speed(self.display_settings.default_speed)
        from game_shell import GameShell
        self.shell=GameShell(self,MODES,GROUPS)
        bind_owned(self,self.root,'<Control-s>',lambda event:self.save_game(background=True))
        bind_owned(self,self.root,'<Destroy>',self.close_time_jobs,add='+')
        self.map_legend.configure(text=legend('Terrain'))
        self.selected_tile = None
        self.layer_cache = {}
        self.map_viewport = None
        self.map_cells = None
        self._map_resize_job = None
        self._map_renderer = None
        self._map_render_future = None
        self._map_render_after = None
        self._map_frame_pending = False
        self._map_rendered_key = None
        self._map_base_previous = None
        self._map_display_viewport = None
        self._map_display_base = None
        self._map_display_zoom = None
        self._map_install_revision = 0
        self._map_overlays = {}
        self._map_preview_active = False
        self._map_ground_cache = None
        self._map_marker_cache = None
        self._map_pending_submit = None
        self._map_pending_request = None
        self._map_preview_features = {}
        map_frame = self.shell.map_frame
        terrain = getattr(getattr(self,'current_map',None),'terrain',None)
        chunked = (getattr(terrain,'is_chunked',False) if terrain is not None else
                   (snapshot.get('world_generation',7) if snapshot is not None else
                    self.loc_sys.world_economy.generation) >= 7)
        if chunked:
            from ascii_canvas import MapCanvas
            self.map = MapCanvas(map_frame,font=('Courier New',self.display_settings.map_font_size),
                                 state='disabled',wrap='none',background='#17201b')
        else:
            self.map = tk.Text(map_frame, wrap='none', font=('Courier New', self.display_settings.map_font_size), state='disabled')
        self.map._preserve_palette=True
        from map_camera import CameraZoom
        self.map_zoom = CameraZoom(self.map,self,callback=self.update_map_zoom_label,
                                   initial_size=self.display_settings.map_font_size)
        vertical = ttk.Scrollbar(map_frame, command=lambda *args:self.scroll_map('y',*args,deferred=True))
        horizontal = ttk.Scrollbar(map_frame, orient='horizontal', command=lambda *args:self.scroll_map('x',*args,deferred=True))
        self.world_scrollbars = {'y':vertical,'x':horizontal}
        self.map.configure(yscrollcommand=lambda *args:self.map_scroll_position('y',*args),
                           xscrollcommand=lambda *args:self.map_scroll_position('x',*args))
        vertical.pack(side='right', fill='y')
        horizontal.pack(side='bottom', fill='x')
        self.map.pack(fill='both', expand=True)
        for tile, color in COLORS.items():
            self.map.tag_configure(tile, foreground=color)
        self.map.tag_configure('selected', background='#41564a', underline=True)
        self.map.tag_configure('@', foreground='#ffc76b')
        self.map.tag_configure('>', foreground='#ff9ce3', background='#343142')
        self.map.bind('<Button-1>', self.inspect_map_click)
        self.map.bind('<MouseWheel>',self.map_wheel)
        if hasattr(self.map,'preview'):
            for button in (2,3):
                self.map.bind(f'<ButtonPress-{button}>',self.begin_map_drag)
                self.map.bind(f'<B{button}-Motion>',self.drag_map)
                self.map.bind(f'<ButtonRelease-{button}>',self.end_map_drag)
        self.map.bind('<Configure>',self.schedule_map_resize,add='+')
        self.map.bind('<Destroy>',self.cancel_map_resize,add='+')
        for key, direction in [('w', 'up'), ('a', 'left'), ('s', 'down'), ('d', 'right'),
                               ('Up', 'up'), ('Left', 'left'), ('Down', 'down'), ('Right', 'right')]:
            bind_owned(self,self.root,'<'+key+'>',lambda event,direction=direction:self.map_key(event,direction))
        self.inv = Inv_system()
        self.inv.game = self
        if snapshot is None:
            if prepared:
                self.render_map()
            self.travel(start_call=1)
            if self.character is not None:
                from character import apply_background
                apply_background(self)
                from academy import begin
                begin(self)
        else:
            from saves import restore_world
            if not prepared:
                restore_world(self, snapshot)
            self.map_mode.set(snapshot['map_mode'])
            self.map_goods.set(snapshot['map_goods'])
            self.change_map_mode()
            self.center_map()
            self.save_status.config(text=f'{self.nm or "Wanderer"} | Loaded successfully')
        self.map_details.config(state='normal')
        self.map_details.insert('1.0', 'Ctrl (Strg) + wheel: zoom. Right / middle drag: pan. Click a tile to inspect it.\nEconomic overlays show production potential, not current market stock.')
        self.map_details.config(state='disabled')
        self.refresh_stats()
        self.output.insert(tk.END, 'Your clan awaits. Open Journal for your next step.\n')
        if snapshot is None and self.character is not None:
            self.output.insert('end', f"Born into a {self.character['origin']} in {self.character['home_village']}.\n"
                               f"You begin at age {self.character['age_at_start']}, before your awakening ceremony.\n")
        if snapshot is not None:
            self.output.delete('1.0', 'end')
            self.output.insert('1.0', snapshot['log'] + '\nGame loaded.\n')
        if self.academy['status'] == 'Ceremony':
            self.show_academy()
        if run_loop:
            self.root.mainloop()

    def close_overlay(self):
        live=self.__dict__.get('_live_panels')
        if live is not None:live.unwatch()
        panel=getattr(self,'overlay',None)
        if panel is not None and panel.winfo_exists():
            dismiss=getattr(panel,'_on_dismiss',None)
            if dismiss is not None:dismiss()
            panel.destroy()
        unbind_owned(self,self.root,'<Escape>')
        self.root.focus_set()

    @time_action
    def show_settings(self):
        if self.display_settings.pause_on_menus:self.cancel_time_advance()
        from preferences_ui import game_settings
        game_settings(self)

    def apply_display_settings(self,settings):
        from ui_theme import apply_window
        previous=self.display_settings
        self.display_settings=settings
        if self.controller is not None:self.controller.settings=settings
        self.ui_theme.apply(settings)
        self.shell.apply_preferences()
        self.ui_theme.restyle(self.root)
        if previous.default_speed!=settings.default_speed:
            self.time_controls.set_speed(settings.default_speed)
        if previous.map_font_size!=settings.map_font_size:
            self.map_zoom.initial_size=settings.map_font_size
            self.map_zoom.set_level(settings.map_font_size,deferred=True)
        if previous.map_detail!=settings.map_detail:
            self.layer_cache.clear();self.render_map()
        if (previous.window_mode,previous.window_size)!=(settings.window_mode,settings.window_size):
            apply_window(self.root,settings)

    def open_overlay(self,title,wide=False,scroll=False):
        if getattr(getattr(self,'display_settings',None),'pause_on_menus',True):self.cancel_time_advance()
        self.close_overlay()
        self.del_butn()
        for owner in (self.inv,self.loc_sys):
            canvas=getattr(owner,'canvas',None)
            if canvas is not None and canvas.winfo_exists(): owner.close_inv()
        shell=getattr(self,'shell',None)
        docked=bool(shell and self.root.winfo_width()>=1150 and shell.stage.winfo_height()>=620)
        parent=shell.stage if docked else self.root
        self.overlay=ttk.Frame(parent,padding=14,relief='solid',borderwidth=1)
        from live_panels import manager
        manager(self).created(title,self.overlay)
        if docked:self.overlay.place(x=12,y=12,width=parent.winfo_width()-24 if wide else min(1000,parent.winfo_width()-260),relheight=1,height=-24)
        else:self.overlay.place(x=0,y=0,relwidth=1,relheight=1)
        header=ttk.Frame(self.overlay); header.pack(fill='x',pady=(0,12))
        header.columnconfigure(0,weight=1)
        heading=ttk.Label(header,text=title,style='Title.TLabel',wraplength=450)
        heading.grid(row=0,column=0,sticky='w')
        actions=ttk.Frame(header);actions.grid(row=0,column=1,sticky='ne')
        ttk.Button(actions,text='Close [Esc]',command=self.close_overlay).pack(side='right')
        header.bind('<Configure>',lambda event:heading.configure(wraplength=max(100,event.width-actions.winfo_reqwidth()-12)))
        bind_owned(self,self.root,'<Escape>',lambda event:self.close_overlay())
        if shell:shell.theme_panel(self.overlay)
        if scroll:
            from ui_layout import ScrollPane
            body=ScrollPane(self.overlay,horizontal=True)
            body.pack(fill='both',expand=True)
            self.overlay._scroll_body=body
            return body.content
        return self.overlay

    @time_action
    def show_character(self):
        from mortal_life import age, panel as end_panel
        if (getattr(self,'wild',None) or {}).get('dead'):
            return end_panel(self)
        from clans import ensure_clans, RANKS, standing
        panel=self.open_overlay('CHARACTER',scroll=True)
        if self.character is None:
            text=f'{self.nm or "Wanderer"}\nBackground unspecified (older character).'
        else:
            c=self.character
            text=(f"{c['name']} | {c['gender']} | Age: {age(c,self.loc_sys.economy_time)}\n"
                  f"Family: {c['origin']}\nHome: {c['home_village']}\nBirth clan: {c['home_clan']}")
            talent = ('Awaiting the awakening ceremony' if not self.aperture['awakened'] else 'Unrecorded (legacy balance)' if c['aptitude_choice'] == 'Legacy'
                      else f"{grade(c['aptitude'])} grade | Primeval sea capacity: {c['aptitude']}%")
            text += '\n\nAptitude: '+talent
            if c.get('lifespan_gained'):
                text += f"\nLifespan gained: {c['lifespan_gained']} years"
        stage = STAGES[stage_of(self.rea)] if rank_of(self.rea) <= 5 else 'Immortal aperture'
        text += f'\nCultivation: {rank_name(self.rea)}, {stage}' if self.aperture['awakened'] else '\nCultivation: Mortal, unawakened'
        if self.aperture['awakened']:
            from cultivation import realm, barrier
            from stat_registry import preview
            s = preview(self,self.gu.ready_group())['stats']
            text += (f"\n{realm(self.rea).essence} essence · {s['energy']:.2f} usable · Wall {self.cue:.1f}/{self.acr:g}"
                     f"\nAttack {s['attack']:g} · Defense {s['defense']:g} · Control {s['load']}/{s['capacity']}")
            if self.cue>=self.acr:
                text += '\n'+(barrier(self) or 'Ready for breakthrough')
        text += f"\nAcademy: {self.academy['status']}"
        if not self.aperture['awakened']: text += '\nAperture not yet awakened.'
        if self.aperture['awakened'] and rank_of(self.rea) <= 5:
            text += f'\nAperture wall: {WALLS[stage_of(self.rea)]} | {realm(self.rea).essence} primeval essence'
        state=ensure_clans(self); entry=state['records'].get(state['member'])
        if entry:
            text+=f"\n\nCurrent clan: {entry['name']}\nPosition: {RANKS[entry['rank']]}\nRelations: {entry['relation']} ({standing(entry['relation'])})\nContribution: {entry['contribution']} | Lifetime merit: {entry['merit']}"
        else: text+='\n\nCurrent clan: Independent'
        ttk.Label(panel,text=text,wraplength=700,justify='left',padding=15).pack(fill='x')
        if self.character:
            appearance=ttk.Label(panel,text=' · '.join(f'{k} {v}' for k,v in c['appearance'].items()),wraplength=640)
            def toggle_appearance():
                if appearance.winfo_manager():appearance.pack_forget()
                else:appearance.pack(anchor='w',padx=15)
            ttk.Button(panel,text='Appearance',command=toggle_appearance).pack(anchor='w',padx=15)
        ttk.Button(panel,text='Open clan panel',command=lambda:self.sects(0)).pack(anchor='w',padx=15,pady=10)
        ttk.Button(panel,text='Inspect aperture',command=self.show_aperture).pack(anchor='w',padx=15,pady=5)

    @time_action
    def show_aperture(self):
        from aperture import panel
        panel(self)

    @time_action
    def show_gu(self):
        from gu_ui import panel
        panel(self)

    @time_action
    def show_academy(self):
        from academy import panel
        panel(self)

    @time_action
    def show_journal(self):
        from early_game_ui import panel
        panel(self)

    @time_action
    def show_teams(self):
        from gameplay_ui import teams_panel
        teams_panel(self)

    @time_action
    def show_missions(self):
        from gameplay_ui import missions_panel
        missions_panel(self)

    @time_action
    def show_caravans(self):
        from gameplay_ui import caravans_panel
        caravans_panel(self)

    @time_action
    def show_clan_exchange(self):
        from gameplay_ui import exchange_panel
        exchange_panel(self)

    def arrive_with_caravan(self, coord, clan):
        old = self.current_map.player_pos
        self.current_map.player_pos = coord
        self.cur_loc = coord
        from world_rules import visit
        visit(self)
        self.loc_nr = 2
        self.place = 'Settlement'
        loc = self.loc_sys
        loc.update_place(self.place)
        loc.place_nr = 2
        loc.col_list_update(coord)
        loc.cur_col = clan.split(':', 1)[1]
        loc.cur_plc = 'Caravan Hall'
        loc.place = loc.cur_col
        loc.ensure_collections()
        self.render_map(old)

    def save_game(self, background=False, autosave=False):
        if self._simulation_failed: return False
        if self.defer_until_time_idle(lambda:self.save_game(background=background,autosave=autosave),before_leave=True):
            return True
        from saves import capture, write_save, SAVE_DIR, SaveError
        from save_jobs import release_finished_ui, submit_save
        import gc
        release_finished_ui()
        path = getattr(self, 'save_path', SAVE_DIR / 'slot_1.json')
        if autosave:
            from pathlib import Path
            path=Path(path).parent/'autosave.json'
        pending = getattr(self,'_save_future',None)
        if background and pending is not None and not pending.done():
            return True
        self._stop_save_poll()
        if pending is not None:
            try:
                pending.result()
            except Exception:
                # A synchronous request saves the latest state even if an older
                # background attempt failed. Its own result is reported below.
                pass
            self._save_future = None
        self._save_closed = False
        self.save_status.config(text=f'{self.nm or "Wanderer"} | Preparing save...')
        self.root.update_idletasks()
        try:
            snapshot = capture(self)
            gc.collect()
            self._save_future = submit_save(path,snapshot,write_save)
            self._save_path = path
            self.save_status.config(text=f'{self.nm or "Wanderer"} | Saving...')
            if background:
                self._save_after = self.root.after(75,self._poll_save)
                return True
            self._save_future.result()
        except Exception as exc:
            self._save_future = None
            self.save_status.config(text=f'{self.nm or "Wanderer"} | Save failed')
            messagebox.showerror('Save failed', f'Could not save the game: {exc}', parent=self.root)
            return False
        self._save_future = None
        self.save_status.config(text=f'{self.nm or "Wanderer"} | Saved to {path.name}')
        return True

    def _poll_save(self):
        from save_jobs import release_finished_ui
        self._save_after = None
        if getattr(self,'_save_closed',False):
            return
        try:
            if not self.root.winfo_exists():
                self.close_save_jobs()
                return
        except tk.TclError:
            self.close_save_jobs()
            return
        future = getattr(self,'_save_future',None)
        if future is None:
            return
        if not future.done():
            self._save_after = self.root.after(75,self._poll_save)
            return
        self._save_future = None
        release_finished_ui()
        try:
            future.result()
        except Exception as exc:
            self.save_status.config(text=f'{self.nm or "Wanderer"} | Save failed')
            messagebox.showerror('Save failed',f'Could not save the game: {exc}',parent=self.root)
            return
        self.save_status.config(text=f'{self.nm or "Wanderer"} | Saved to {self._save_path.name}')

    def _stop_save_poll(self):
        job = getattr(self,'_save_after',None)
        if job is not None:
            try:
                self.root.after_cancel(job)
            except tk.TclError:
                pass
            self._save_after = None

    def close_save_jobs(self):
        """Detach save notifications while authorized disk work completes."""
        from save_jobs import retain_ui_until_saved
        self._save_closed = True
        self._stop_save_poll()
        retain_ui_until_saved(getattr(self,'_save_future',None),self)

    def refresh_stats(self):
        from game_shell import set_text
        sync_cultivation(self)
        self.primeval_stones = self.loc_sys.primeval_stones
        set_text(self.wallet_label,balance(self.loc_sys.primeval_stones))
        set_text(self.cpl,self.gu.readiness()[2] if self.aperture['awakened'] else 'Awaiting awakening')
        stage = STAGES[stage_of(self.rea)] if rank_of(self.rea) <= 5 else 'Immortal aperture'
        set_text(self.drc,f'{self.step} · {stage}' if self.aperture['awakened'] else 'Mortal · Unawakened aperture')
        set_text(self.kph,f'Wall {self.cue:.1f} / {self.acr:g}')
        set_text(self.xpn,'Bottleneck' if barrier(self) else 'Ready to break through' if self.cue>=self.acr else f'{self.acr-self.cue:.1f} to next stage')
        set_text(self.date,f'{self.day}.{self.month}.{self.year} {self.hour:02}:{self.minute:02}')
        if hasattr(self,'essence_label'):
            from field_combat import health
            from cultivation import aptitude
            set_text(self.essence_label,f'Essence {self.gu.energy():.0f} / {aptitude(self)} · Health {health(self)}')
        if hasattr(self,'objective_label'):
            if self.academy.get('opening'):
                from opening_story import scene
                from opening_ui import HEADINGS
                title=HEADINGS[scene(self)][1]
            else:
                from early_game_ui import objective
                title=objective(self)[0]
            set_text(self.objective_label,'Next: '+title)
        if hasattr(self,'shell'):self.shell.refresh()


    @time_action
    def sects(self, c=0, selected=None):
        from clans import ensure_clans, RANKS, standing
        self.loc_sys.ensure_collections()
        state=ensure_clans(self)
        panel=self.open_overlay('CLANS & RELATIONS')
        ttk.Label(panel,text='Select a known clan. Actions require arrival through Location; leaving is allowed anywhere.',
                  wraplength=720).pack(fill='x')
        listing=ttk.Frame(panel); listing.pack(fill='x',pady=8)
        self.clan_tree=ttk.Treeview(listing,columns=('relation','rank','place'),height=5)
        self.clan_tree.heading('#0',text='Clan')
        self.clan_tree.column('#0',width=270)
        for field,title in [('relation','Relations'),('rank','Membership'),('place','Village tile')]:
            self.clan_tree.heading(field,text=title); self.clan_tree.column(field,width=140)
        self.clan_tree.pack(side='left',fill='x',expand=True)
        scroll=ttk.Scrollbar(listing,command=self.clan_tree.yview); scroll.pack(side='right',fill='y')
        self.clan_tree.config(yscrollcommand=scroll.set)
        for key,entry in state['records'].items():
            self.clan_tree.insert('', 'end',iid=key,text=entry['name'],
                values=(f"{entry['relation']} {standing(entry['relation'])}",
                        RANKS[entry['rank']] if state['member']==key else 'Outsider',
                        str(entry['coord']) if entry['coord'] is not None else 'Unknown village'))
        self.clan_detail=ttk.Label(panel,justify='left',wraplength=720)
        self.clan_detail.pack(fill='x',pady=8)
        actions=ttk.Frame(panel); actions.pack(fill='x',pady=8)
        for i,(label,action) in enumerate([('Apply to join','join'),('Clan duty','duty'),('Donate materials','donate'),
                ('Goodwill visit','diplomacy'),('Request promotion','promote'),('Visit Academy','academy'),('Leave clan','leave'),('Clan members','members')]):
            ttk.Button(actions,text=label,command=lambda action=action:self.clan_action(action)).grid(row=i//4,column=i%4,padx=3,pady=4,sticky='ew')
        for i in range(4): actions.columnconfigure(i,weight=1)
        self.clan_message=ttk.Label(panel,text=getattr(self,'last_clan_message',''),wraplength=720)
        self.clan_message.pack(fill='x',pady=8)
        self.clan_tree.bind('<<TreeviewSelect>>',self.describe_clan)
        chosen=selected or state['member'] or next(iter(state['records']),None)
        if chosen in state['records']:
            self.clan_tree.selection_set(chosen); self.clan_tree.focus(chosen); self.describe_clan()

    def describe_clan(self,event=None):
        from clans import PROMOTIONS, buy_multiplier
        chosen=self.clan_tree.focus()
        if chosen not in self.clans['records']: return
        e=self.clans['records'][chosen]
        text=f"Contribution: {e['contribution']} | Lifetime merit: {e['merit']} | Duties: {e['duties']} | Donations: {e['donations']}\n"
        if self.clans['member']==chosen and e['rank']<4:
            merit,relation,rank=PROMOTIONS[e['rank']+1]
            text+=f'Next promotion: {merit} merit, {relation} relations, cultivation Rank {rank}.\n'
        text+=f"Market buying price modifier: {round((buy_multiplier(self,chosen)-1)*100):+d}% (selling prices unchanged).\n"
        text+='Duty: 6h; +6 primeval stones, +8 contribution/merit, +3 relations.\nDonation: 2,500 normal clan-path units (10,000 for Food path); +3 relations, members +5 contribution/merit.\nGoodwill: 4h and 10 primeval stones; +4 relations.\nTraining at Clan Academy: senior member, 15 relations; 8h, 20 contribution, 10 primeval stones; +40 progress per cultivation rank.\nAt 25 personal relations with its elder: 16 contribution and +50 progress per rank.\nEach clan activity has a 24-hour cooldown. Leaving costs 20 relations and all unspent contribution.'
        cooldowns=[f"{a}: {max(0,(until-self.loc_sys.economy_time)/3600):.1f}h" for a,until in e['cooldowns'].items() if until>self.loc_sys.economy_time]
        if cooldowns: text+='\nCooldowns: '+', '.join(cooldowns)
        self.clan_detail.config(text=text)

    def show_clan_members(self,key):
        entry=self.clans['records'].get(key)
        if entry is None: return
        tribes=self.loc_sys.tiles_col.get(tuple(entry['coord']) if entry['coord'] else None,[])
        tribe=next((t for t in tribes if t['name']==entry['name']),None)
        if tribe is not None:
            self.show_population(tribe, key=key)
            return
        panel=self.open_overlay('CLAN HOUSEHOLD')
        lines=[entry['name']]
        lines.append('Visit this village to view its residents.')
        ttk.Label(panel,text='\n'.join(lines),wraplength=700,justify='left',padding=15).pack(fill='x')
        ttk.Button(panel,text='Back to clan',command=lambda:self.sects(selected=key)).pack(anchor='w',padx=15)

    @time_action
    def show_population(self, tribe, offset=0, key=None):
        """A bounded resident page in the same window, even for huge populations."""
        market = tribe['market']
        market.advance(self.loc_sys.economy_time)
        population = market.population
        tribe['Population'] = population.total
        summary = population.summary()
        offset = max(0, min(offset, max(0, (population.total - 1) // 50 * 50)))
        panel = self.open_overlay('VILLAGE RESIDENTS & ECONOMY')
        lines = [tribe['name'],
                 f"{population.total:,} residents | Mortals: {summary['ranks'].get(0, 0):,} | Enslaved: {summary['statuses'].get('Enslaved', 0):,}",
                 'Gu Masters: ' + ' | '.join(f"Rank {rank}: {summary['ranks'].get(rank, 0):,}" for rank in (1, 2, 3, 4, 5)),
                 f"Food: {summary['food']:,} rations in reserve | Harvest {summary['harvest']:,}/day | Need {summary['consumption']:,}/day",
                 f"Normal {market.specialty} exports: {summary['normal_output']:,} units/day" if market.specialty != 'Food path' else 'Food exports: surplus after households and the 90-day granary (1 unit = 1 ration)',
                 f"{market.product['item']}: {market.actual_production_label()}",
                 f"Clan purse: {market.coins:,} primeval stones | Household savings: {summary['household_stones']:,} primeval stones",
                 f"Last year: {summary['last_year']['births']:,} births, {summary['last_year']['deaths']:,} deaths; {summary['last_year']['unfed']:,} unmet ration-days",
                 'Jobs: ' + ', '.join(f'{job} {number:,}' for job, number in sorted(summary['jobs'].items()))]
        share = summary['awakened_clansmen'] / max(1, summary['eligible_clansmen'])
        lines.insert(3, f"Awakened clan-surname adults: {summary['awakened_clansmen']:,}/{summary['eligible_clansmen']:,} ({share:.1%})")
        lines.insert(3, f"Military: {summary['jobs'].get('Militia soldier', 0):,} militia + {summary['jobs'].get('Gu guard', 0):,} Gu guards | Retired mortals: {summary['jobs'].get('Retired', 0):,}")
        careers = population.cultivators.values()
        lines.insert(4,f"Personal savings {sum(r['wallet'] for r in careers):,.2f} stones · "
                     f"Private Gu {sum(bool(r['private']) for r in careers)} · "
                     f"Market journeys {sum(r['home_at']>self.loc_sys.economy_time for r in careers)}")
        overview = ttk.Label(panel, text='\n'.join(lines), wraplength=900, justify='left', padding=10)
        overview.bind('<Configure>', lambda event: overview.configure(wraplength=max(300, event.width - 25)))
        navigation = ttk.Frame(panel)
        navigation.pack(fill='x', padx=10)
        def toggle_summary():
            if overview.winfo_manager():overview.pack_forget()
            else:overview.pack(fill='x',after=navigation)
        ttk.Button(navigation,text='Village economy',command=toggle_summary).pack(side='left')
        ttk.Label(navigation,text=f"  {population.total:,} residents · Select a heading to sort").pack(side='left')
        search = ttk.Frame(panel)
        search.pack(fill='x', padx=10, pady=5)
        ttk.Label(search, text='Name or role ').pack(side='left')
        serial = tk.StringVar()
        query_box=ttk.Entry(search,textvariable=serial,width=16)
        query_box.pack(side='left')
        detail = tk.StringVar(value='Select a resident or search by name or occupation.')
        from clan_offices import BY_ROLE
        visit = ttk.Button(search, text='Visit workplace', state='disabled')
        visit.pack(side='right')
        selected_resident = [None]
        def locate_resident():
            person = selected_resident[0]
            if person is None: return
            self.loc()
            names = self.loc_sys.collection_list.get(0,'end')
            if tribe['name'] in names:
                self.loc_sys.collection_list.selection_clear(0,'end')
                self.loc_sys.collection_list.selection_set(names.index(tribe['name']))
                self.loc_sys.show_production()
                self.loc_sys.village_view.select_resident(person['serial'])
        @time_action
        def spar(owner):
            from resident_life import challenge
            person = selected_resident[0]
            if not person:
                return
            result = challenge(owner,tribe,person['serial'])
            if panel.winfo_exists():
                describe(population.resident(person['serial']))
                detail.set(result+'\n'+detail.get())
        practice = ttk.Button(search,text='Spar · 1h',command=lambda:spar(self),state='disabled')
        practice.pack(side='right')
        locate = ttk.Button(search,text='View duty',command=locate_resident,state='disabled')
        locate.pack(side='right',padx=5)
        def describe(person):
            selected_resident[0] = person
            here = any(t is tribe for t in self.loc_sys.tiles_col.get(self.cur_loc,()))
            locate.configure(state='normal' if person and here else 'disabled')
            practice.configure(state='normal' if person and person['rank'] and here else 'disabled')
            if person is None:
                detail.set('No living resident matches that search.')
                visit.configure(state='disabled')
                return
            cultivation = f"Rank {person['rank']} Gu Master" if person['rank'] else 'Mortal'
            detail.set(f"{person['name']} | {person['gender']}, age {person['age']} | {person['status']} | {cultivation} | {person['job']}")
            if person['gu']:
                detail.set(detail.get()+'\nGu: '+'; '.join(f"R{w['rank']} {w['rarity']} {w['name']} ({'hungry' if w['hungry'] else 'fed'}) — {w['amount']} unit of {w['food']} / {w['interval_hours']}h" for w in person['gu']))
            elif person['rank']:
                detail.set(detail.get()+'\nNo living Gu. Replacement requires clan materials and household savings.')
            if person['rank']:
                from resident_life import describe as describe_life
                detail.set(detail.get()+'\n'+describe_life(population,person,int(self.loc_sys.economy_time)))
            office = BY_ROLE.get(person['job'])
            visit.configure(state='normal' if office else 'disabled',
                            command=lambda: self.visit_clan_office(tribe, office.place) if office else None)
            if office:
                detail.set(detail.get() + f'\nWorkplace: {office.place}')
        def find():
            value = serial.get().strip()
            if value.isdecimal() and len(value)<=30:
                return describe(population.resident(int(value)))
            query=value.casefold()
            if not query:return
            browser=self.resident_browser
            search_token[0]+=1
            token=search_token[0]
            detail.set('Searching the register…')
            def scan(offset=0):
                if token!=search_token[0] or not browser.winfo_exists():return
                if not browser.order.ready:
                    browser.after(100,scan,offset)
                    return
                rows=browser.order.page(offset,100)
                if not rows:return describe(None)
                for person in rows:
                    if query in person['name'].casefold() or query in person['job'].casefold():
                        browser.move(offset)
                        item=str(person['serial'])
                        if not browser.tree.exists(item):return describe(None)
                        browser.tree.focus(item)
                        browser.tree.selection_set(item)
                        return describe(person)
                    offset+=1
                if offset<population.total:browser.after(5,scan,offset)
                else:describe(None)
            scan()
        search_token=[0]
        query_box.bind('<Return>',lambda event:find())
        ttk.Button(search, text='Find', command=find).pack(side='left')
        if key is not None:
            ttk.Button(navigation, text='Back to clan', command=lambda: self.sects(selected=key)).pack(side='right')
        from gameplay_ui import details_box
        details_box(panel,detail,height=3)
        from resident_browser import ResidentTable
        self.resident_browser = ResidentTable(panel, population, describe, offset)
        self.resident_browser.pack(fill='both', expand=True, padx=10, pady=(0, 10))
        self.resident_tree = self.resident_browser.tree

    def clan_action(self,action):
        from clans import perform
        key=self.clan_tree.focus()
        if action=='academy':
            entry=self.clans['records'].get(key)
            if entry and entry['coord']==list(self.cur_loc):
                tribe=next((t for t in self.loc_sys.ensure_collections() if t['name']==entry['name']),None)
                if tribe: self.visit_clan_office(tribe,'Clan Academy')
            else:
                self.last_clan_message='Travel to this clan’s village first to visit its academy.'
                self.sects(selected=key)
            return
        if action=='members':
            self.show_clan_members(key)
            return
        if action=='leave' and self.clans['member']==key:
            if not messagebox.askyesno('Leave clan','Leaving costs 20 relations and forfeits unspent contribution. Leave?',parent=self.root): return
        self.last_clan_message=self.plan_action('clan',{'key':key,'action':action,
                                               'clan':self.clans['records'][key]['name']}) if key in self.clans['records'] else 'Select a clan.'
        self.output.insert('end',self.last_clan_message+'\n')
        self.sects(selected=key)

    @time_action
    def visit_clan_office(self, tribe, place):
        """Open an office or arrange the journey back to its settlement."""
        from clan_offices import BY_PLACE
        if place not in BY_PLACE or tribe not in self.loc_sys.ensure_collections():
            return
        self.loc()
        index = next(i for i, t in enumerate(self.loc_sys.ensure_collections()) if t is tribe)
        self.loc_sys.collection_list.selection_clear(0, 'end')
        self.loc_sys.collection_list.selection_set(index)
        self.loc_sys.choose_destination(place)

    @time_action
    def realms(self):
        if self.player_planner.enabled:
            self.plan_action('breakthrough')
            return
        self.cancel_time_advance()
        self.del_butn()
        sync_cultivation(self)
        obstruction = barrier(self)
        if obstruction:
            self.output.insert(tk.END, obstruction+'\n')
            return
        if self.cue >= self.acr:
            breakthrough(self)
            self.output.insert(tk.END, f'You reach {self.step}, {STAGES[stage_of(self.rea)]}.\n')
        else:
            self.output.insert(tk.END, f'Your aperture needs {self.acr} nurture progress; you have {self.cue:.1f}.\n')
        self.refresh_stats()
        self.output.yview(tk.END)

    @time_action
    def loc(self):
        if self.display_settings.pause_on_menus:self.cancel_time_advance()
        self.close_overlay()
        if hasattr(self.loc_sys, "canvas") and self.loc_sys.canvas.winfo_exists():
            self.loc_sys.canvas.destroy()
        self.loc_sys.col_list_update(self.cur_loc)
        self.loc_sys.create_ui()
        self.loc_sys.dtp = self.hours



    @time_action
    def travel(self, t=None, wmove=None, start_call=None):
        if self.time_busy(): return
        if wmove is not None and self.player_planner.enabled:
            self.plan_action('world_step',{'direction':wmove},label='Travel '+wmove)
            return
        self.cancel_time_advance()
        from academy import restricted
        if wmove is not None and restricted(self):
            self.output.insert('end','Your first year begins in the home academy. Graduate before leaving on field missions.\n')
            return
        if wmove is not None:
            panel=getattr(self,'overlay',None)
            if panel is not None and panel.winfo_exists(): return
            for owner in (getattr(self, 'inv', None), getattr(self, 'loc_sys', None)):
                canvas = getattr(owner, 'canvas', None)
                if canvas is not None and canvas.winfo_exists():
                    return
        self.del_butn()
        if not hasattr(self, 'current_map'):
            self.current_map = Map()
            self.save_status.config(text='Generating the five regions…')
            self.root.update_idletasks()
            generator = Map_generator(seed=self.loc_sys.world_economy.seed,
                                      generation=self.loc_sys.world_economy.generation,
                                      travel_version=self.loc_sys.world_economy.travel_version)
            self.current_map.terrain = generator.generate()
            self.current_map.player_pos = generator.start_position
            r, c = self.current_map.player_pos
            self.current_map.terrain[r][c] = '2'
            self.loc_sys.world_economy.attach(self.current_map.terrain)
            self.loc_sys.current_map = self.current_map
            self.save_status.config(text='Preparing every settlement and regional trade route…')
            self.root.update_idletasks()
            self.loc_sys.caravans.bootstrap()
            from wilderness import new_world
            self.wild = new_world(self)
            self.save_status.config(text='World economy ready')
            self.render_map()
        if wmove is not None:
            old = self.current_map.player_pos
            if not self.current_map.move_player(wmove):
                self.output.insert(tk.END, 'You have reached the edge of the world.\n')
                return
            self.render_map(old)
            if self.loc_sys.world_economy.travel_version >= 2:
                geo = self.loc_sys.world_economy.geography
                hours = geo.step_hours(old, self.current_map.player_pos, rank_of(self.rea))
                wall = geo.wall(self.current_map.player_pos)
                if wall:
                    self.output.insert('end', f"Crossing the {wall['name']}: {hours:g} hours through "
                                       f"{'a weak section' if wall['weak'] else 'regional resistance'}.\n")
                plan, working = self.hours, self.loc_sys.working
                try:
                    self.hours = [2]*24; self.loc_sys.working = False
                    self.dtime(hours*3600, stop_for_contract=False, stop_for_gu=False, trading=False)
                finally:
                    self.hours = plan; self.loc_sys.dtp = plan; self.loc_sys.working = working
            else:
                self.time(self.btc)
        self.loc_sys.current_map = self.current_map
        self.cur_loc = self.current_map.player_pos
        from world_rules import visit
        visit(self)
        terrain = self.current_map.get_player_terrain()
        self.loc_nr = int(terrain) if terrain.isdecimal() else 0
        from geography import TERRAIN_NAMES
        self.place = TERRAIN_NAMES.get(terrain, 'Wilderness')
        hub = self.loc_sys.world_economy.hubs.get(self.cur_loc)
        if isinstance(hub,dict):
            self.place = hub['name']
        self.loc_sys.place_nr = self.loc_nr
        self.loc_sys.update_place(self.place)
        self.loc_sys.col_list_update(self.cur_loc)
        if wmove:
            self.output.insert(tk.END, f'You arrive in {self.place}.\n')
        self.output.yview(tk.END)

    def map_key(self, event, direction):
        if event.widget not in (self.root, self.map):
            return
        self.travel(1, direction)
        return 'break'

    def layer_symbol(self, row, col):
        return self.loc_sys.world_economy.symbol((row, col), self.current_map.terrain[row][col],
                                               self.map_mode.get(), self.map_goods.get())

    def change_map_mode(self, event=None):
        mode = self.map_mode.get()
        self.goods_picker.config(state='disabled' if mode in ('Terrain', 'Routes', 'Danger', 'Regions') else 'readonly')
        self.map_legend.config(text=legend(self.map_mode.get()))
        for tile, color in COLORS.items():
            self.map.tag_configure(tile, foreground=color)
        if mode in ('Resource rank', 'Tribes','Land ceiling'):
            for digit, color in zip('123456789', ('#9cbfa6', '#75c8a0', '#64bed1', '#889feb', '#b298e8', '#d49bdc', '#e9b981', '#e7cb74', '#fff1a2')):
                self.map.tag_configure(digit, foreground=color)
        if mode == 'Danger':
            for tile, color in {'H': '#db7979', 'M': '#dfbd66', 'L': '#86b47f'}.items():
                self.map.tag_configure(tile, foreground=color)
        if mode == 'Regions':
            from map_modes import REGION_COLORS
            for tile,color in REGION_COLORS.items():
                self.map.tag_configure(tile,foreground=color)
        self.render_map(center=False,deferred=event is not None)

    def center_map(self):
        self.show_map_coord(self.current_map.player_pos,deferred=True)

    def map_cell_capacity(self, font=None):
        import math
        font = font or self.map_zoom.font
        if self.map.winfo_width() <= 1 or self.map.winfo_height() <= 1:
            return 160,100
        border = int(self.map.cget('borderwidth'))+int(self.map.cget('highlightthickness'))
        width = self.map.winfo_width()-2*(border+int(self.map.cget('padx')))
        height = self.map.winfo_height()-2*(border+int(self.map.cget('pady')))
        return (max(1,math.ceil(width/max(1,font.measure('M')))),
                max(1,math.ceil(height/max(1,font.metrics('linespace')))))

    def map_min_zoom_level(self, minimum):
        import math
        import tkinter.font as tkfont
        terrain = getattr(getattr(self,'current_map',None),'terrain',None)
        if not getattr(terrain,'is_chunked',False):
            return minimum
        probe = tkfont.Font(root=self.map,font=self.map_zoom.font)
        probe.configure(size=minimum)
        columns,rows = self.map_cell_capacity(probe)
        return minimum-math.ceil(math.log2(max(1,terrain.width/columns,terrain.height/rows)))

    def update_map_zoom_label(self, size):
        percent = size/self.map_zoom.initial_size/self.map_zoom.scale*100
        self.zoom_reset.config(text=f'{percent:.2f}%' if percent < 1 else f'{percent:.0f}%')

    def schedule_map_resize(self, event=None):
        if self._map_resize_job is not None:
            self.root.after_cancel(self._map_resize_job)
        self._map_resize_job = self.root.after(75,lambda:self.fit_map_view(deferred=True))

    def cancel_map_resize(self, event=None):
        if self._map_resize_job is not None:
            self.root.after_cancel(self._map_resize_job)
            self._map_resize_job = None
        if event is not None:
            self.close_map_render()

    def fit_map_view(self, scale=None, anchor=None, pointer=None, deferred=False):
        """Fill the panel with letters, preserving the current world camera."""
        if self._map_resize_job is not None:
            self.root.after_cancel(self._map_resize_job)
            self._map_resize_job = None
        terrain = getattr(getattr(self,'current_map',None),'terrain',None)
        if not getattr(terrain,'is_chunked',False):
            return
        view = self.map_viewport
        if view is None:
            from map_viewport import MapViewport
            view = self.map_viewport = MapViewport(terrain.width,terrain.height)
            view.center(self.current_map.player_pos)
        columns,rows = self.map_cell_capacity()
        scale = view.scale if scale is None else scale
        if (columns,rows,scale) == (view.width,view.height,view.scale) and anchor is None:
            return
        view.resize(columns,rows,anchor=anchor,scale=scale)
        if anchor is not None and pointer is not None:
            border = int(self.map.cget('borderwidth'))+int(self.map.cget('highlightthickness'))
            x = max(0,pointer[0]-border-int(self.map.cget('padx')))
            y = max(0,pointer[1]-border-int(self.map.cget('pady')))
            local_col = min(view.width-1,int(x/max(1,self.map_zoom.font.measure('M'))))
            local_row = min(view.height-1,int(y/max(1,self.map_zoom.font.metrics('linespace'))))
            span_rows,span_columns = view.span
            view.move_to(anchor[0]-local_row*span_rows//view.height,
                         anchor[1]-local_col*span_columns//view.width)
        self.render_map(center=False,deferred=deferred)
        self.map.xview_moveto(0); self.map.yview_moveto(0)

    def map_index(self, coord):
        if self.map_viewport is not None:
            view = self.display_map_viewport()
            return view.text_index(coord)
        return f'{coord[0]+1}.{coord[1]}'

    def map_caravan_markers(self):
        """Camera reads reuse convoy positions until their real ledger changes."""
        if getattr(self,'_map_marker_cache',None) is None:
            from map_markers import CameraMarkerCache
            self._map_marker_cache = CameraMarkerCache()
        return self._map_marker_cache.markers(self.loc_sys.caravans)

    def show_map_coord(self, coord, deferred=False):
        """Move the camera without moving the character or advancing time."""
        if self.map_viewport is not None:
            self.map_viewport.center(coord)
            self.render_map(center=False,deferred=deferred)
        index = self.map_index(coord)
        if index is not None:
            self.map.see(index)

    def pan_map(self, rows=0, columns=0, deferred=False):
        if self.map_viewport is None:
            self.map.yview_scroll(rows,'units'); self.map.xview_scroll(columns,'units')
            return
        origin = self.map_viewport.origin
        self.map_viewport.pan(rows*self.map_viewport.scale,columns*self.map_viewport.scale)
        if origin != self.map_viewport.origin:
            self.render_map(center=False,deferred=deferred)

    def scroll_map(self, axis, action, value, unit=None, deferred=False):
        if self.map_viewport is None:
            getattr(self.map,axis+'view')(action,value,*(() if unit is None else (unit,)))
            return
        view = self.map_viewport
        row,col = view.origin
        dimension = view.world_height if axis == 'y' else view.world_width
        if action == 'moveto':
            position = round(float(value)*dimension)
            view.move_to(position if axis == 'y' else row, position if axis == 'x' else col)
            self.render_map(center=False,deferred=deferred)
        else:
            amount = int(value)*((view.height if axis == 'y' else view.width)//2 if unit == 'pages' else 4)
            self.pan_map(amount if axis == 'y' else 0, amount if axis == 'x' else 0,deferred=deferred)

    def map_scroll_position(self, axis, first, last):
        bar = self.world_scrollbars[axis]
        view = self.map_viewport
        if view is None:
            bar.set(first,last)
        else:
            start = view.origin[0 if axis == 'y' else 1]
            size = view.span[0 if axis == 'y' else 1]
            dimension = view.world_height if axis == 'y' else view.world_width
            bar.set((start+float(first)*size)/dimension,(start+float(last)*size)/dimension)

    def map_wheel(self,event):
        if self.map_viewport is not None and not event.state & 4:
            self.pan_map(-3 if event.delta > 0 else 3,deferred=True)
            return 'break'

    def begin_map_drag(self,event):
        if self.map_viewport is not None:
            self._map_drag_start=(event.x,event.y,self.map_viewport.origin)
            self.map.configure(cursor='fleur')
        return 'break'

    def drag_map(self,event):
        start=getattr(self,'_map_drag_start',None)
        if start is not None and self.map_viewport is not None:
            x,y,(row,col)=start
            scale=self.map_viewport.scale
            dr=round((event.y-y)*scale/max(1,self.map_zoom.font.metrics('linespace')))
            dc=round((event.x-x)*scale/max(1,self.map_zoom.font.measure('M')))
            previous=self.map_viewport.origin
            self.map_viewport.move_to(row-dr,col-dc)
            if self.map_viewport.origin != previous:
                self.render_map(center=False,deferred=True)
        return 'break'

    def end_map_drag(self,event=None):
        self._map_drag_start=None
        self.map.configure(cursor='')
        return 'break'

    @time_action
    def show_world_overview(self):
        import weakref
        from world_view import overview
        from map_text import draw_cells
        from map_rendering import FrameRequest, LatestMapRenderer, render_source, FrameCancelled
        from concurrent.futures import CancelledError
        terrain = self.current_map.terrain
        chunked = getattr(terrain,'is_chunked',False)
        panel = self.open_overlay('THE FIVE REGIONS' if self.loc_sys.world_economy.generation >= 5 else 'WORLD MAP',wide=True)
        mode = tk.StringVar(value='Regions' if self.loc_sys.world_economy.generation >= 5 else self.map_mode.get())
        controls = ttk.Frame(panel); controls.pack(fill='x')
        picker = ttk.Combobox(controls,textvariable=mode,values=MODES,state='readonly',width=18)
        picker.pack(side='left')
        ttk.Label(controls,text='Click to view | Ctrl + wheel: zoom').pack(side='left',padx=10)
        status = ttk.Label(controls,text='',width=20); status.pack(side='left')
        frame = ttk.Frame(panel); frame.pack(fill='both',expand=True,pady=8)
        if chunked:
            from ascii_canvas import MapCanvas
            text = MapCanvas(frame,font=('Courier New',self.display_settings.map_font_size),wrap='none',
                             height=1,width=1,state='disabled',background='#17201b')
        else:
            text = tk.Text(frame,font=('Courier New',self.display_settings.map_font_size),wrap='none',height=1,width=1,state='disabled')
        vertical = ttk.Scrollbar(frame,command=text.yview)
        horizontal = ttk.Scrollbar(frame,orient='horizontal',command=text.xview)
        text.configure(yscrollcommand=vertical.set,xscrollcommand=horizontal.set)
        vertical.pack(side='right',fill='y'); horizontal.pack(side='bottom',fill='x')
        text.pack(fill='both',expand=True)
        zoom = attach_zoom(text,initial_size=self.display_settings.map_font_size)
        caption = ttk.Label(panel,wraplength=700,text=legend(mode.get())); caption.pack(fill='x')
        cells = []
        resize_job = None
        poll_job = None
        wheel_job = None
        wheel_size = None
        wheel_pointer = None
        future = None
        revision = 0
        submitted_revision = None
        closed = False
        cache = {}
        completed_base = None
        completed_size = zoom.size
        world_rows = terrain.height if chunked else len(terrain)
        world_columns = terrain.width if chunked else len(terrain[0])
        if chunked:
            # Retired Tk objects must be collected on their owning thread,
            # before terrain allocation can trigger collection on the worker.
            import gc
            gc.collect()
        renderer = LatestMapRenderer(render_source(self.loc_sys.world_economy,terrain),fast=True) if chunked else None
        text._world_overview_renderer = renderer
        text._world_overview_cells = cells
        text._world_overview_pending = False
        text._world_overview_rendered_key = None
        text._world_overview_preview_request = None
        text._world_overview_preview_size = None
        scale = (f'{terrain.width:,} × {terrain.height:,} tiles | {terrain.tile_km} km/tile | '
                 f'{len(terrain.settlements):,} settlements\n') if chunked else ''
        def cancel_timer(job):
            if job is not None:
                try: text.after_cancel(job)
                except tk.TclError: pass
        def close_render(event=None):
            nonlocal closed, resize_job, poll_job, wheel_job, future
            if event is not None and event.widget is not text:
                return
            if closed: return
            closed = True
            for job in (resize_job,poll_job,wheel_job): cancel_timer(job)
            resize_job = poll_job = wheel_job = None
            future = None
            text._world_overview_future = None
            text._world_overview_pending = False
            if renderer is not None:
                from save_jobs import retain_ui_until_saved
                retain_ui_until_saved(renderer.close(),self)
            if hasattr(text,'cancel_raster'):
                from save_jobs import retain_ui_until_saved
                drain = text.cancel_raster(drain=True)
                if drain is not None: retain_ui_until_saved(drain,self)
            zoom.callback = None
            text._world_overview_close = None
            text._map_zoom_controller = None
        text._world_overview_close = close_render
        def failed(exc):
            if closed: return
            if hasattr(text,'cancel_raster'): text.cancel_raster()
            if completed_base is not None and hasattr(text,'render_cells'):
                zoom.size = completed_size
                zoom.font.configure(size=completed_size)
                text.render_cells(completed_base)
                overlays={(y,x):cell for y,line in enumerate(cells) for x,cell in enumerate(line)
                          if cell[0] in ('*','>')}
                text.set_markers(overlays)
            text._world_overview_pending = False
            text._world_overview_preview_request = None
            status.config(text='Map redraw failed')
            self.output.insert('end',f'World map redraw failed: {exc}\n')
        def install(request, base):
            if closed: return
            from world_rules import mask,known
            base=mask(self,base,request.mode)
            target_revision,target_size = revision,zoom.size
            def commit():
                nonlocal cells,completed_base,completed_size
                if closed or target_revision != revision: return
                cells = [line[:] for line in base]
                overlays={}
                def index(coord):
                    r,c = coord
                    if not 0 <= r < world_rows or not 0 <= c < world_columns: return None
                    return ((r+1)*request.height-1)//world_rows,((c+1)*request.width-1)//world_columns
                for coord in sorted(self.map_caravan_markers()):
                    if not known(self,coord):continue
                    cell = index(coord)
                    if cell is not None:
                        y,x = cell
                        if cells[y][x][0] not in ('@','>'):
                            cells[y][x] = '>','#ff9ce3',coord
                            overlays[y,x]=cells[y][x]
                cell = index(self.current_map.player_pos)
                if cell is not None:
                    y,x = cell
                    cells[y][x] = '*','#ffdf75',self.current_map.player_pos
                    overlays[y,x]=cells[y][x]
                if not hasattr(text,'set_markers'): draw_cells(text,cells)
                else: text.set_markers(overlays)
                text.xview_moveto(0); text.yview_moveto(0)
                completed_base,completed_size = base,target_size
                text._world_overview_cells = cells
                text._world_overview_rendered_key = request.key
                text._world_overview_pending = False
                text._world_overview_preview_request = None
                text._world_overview_preview_size = None
                status.config(text='')
            if hasattr(text,'render_cells_async') and request.width*request.height > 8192:
                text._world_overview_pending = True
                text.render_cells_async(base,on_done=commit,on_error=failed)
            else:
                if hasattr(text,'set_markers'): draw_cells(text,base)
                commit()
        def preview(request):
            previous = text._world_overview_preview_request
            if previous is not None and previous.key == request.key and text._world_overview_preview_size == zoom.size:
                return
            text.preview(request.bounds,request.bounds,width=request.width,height=request.height)
            text._world_overview_preview_request = request
            text._world_overview_preview_size = zoom.size
            def index(coord):
                return ((coord[0]+1)*request.height-1)//world_rows,((coord[1]+1)*request.width-1)//world_columns
            cities = {index(coord) for coord in self.loc_sys.world_economy.hubs}
            overlays = {index(coord):('>','#ff9ce3',coord) for coord in self.map_caravan_markers()
                        if index(coord) not in cities}
            player = self.current_map.player_pos
            overlays[index(player)] = '*','#ffdf75',player
            text.set_markers(overlays)
        def poll():
            nonlocal poll_job, future
            poll_job = None
            if closed or future is None: return
            if not future.done():
                # Tk owns the next scheduled callback. A strong self-reference
                # here would leave the closed overview's font in a GC cycle.
                poll_job = text.after(8,poll_ref())
                return
            completed = future
            future = None
            text._world_overview_future = None
            try: request,base = completed.result()
            except (FrameCancelled,CancelledError): return
            except Exception as exc:
                failed(exc)
                return
            if submitted_revision != revision: return
            cache_map_frame(cache,request.key,base)
            install(request,base)
        poll_ref = weakref.ref(poll)
        def draw(event=None, force=True):
            nonlocal resize_job, future, poll_job, submitted_revision
            cancel_timer(resize_job)
            resize_job = None
            if closed or not text.winfo_exists() or text.winfo_width() <= 1 or text.winfo_height() <= 1:
                return
            border = int(text.cget('borderwidth'))+int(text.cget('highlightthickness'))
            pixel_width = text.winfo_width()-2*(border+int(text.cget('padx')))
            pixel_height = text.winfo_height()-2*(border+int(text.cget('pady')))
            dimensions = (min(world_columns,max(1,pixel_width//max(1,zoom.font.measure('M')))),
                          min(world_rows,max(1,pixel_height//max(1,zoom.font.metrics('linespace')))))
            request = FrameRequest((0,0,world_rows,world_columns),*dimensions,mode.get(),self.map_goods.get(),
                                   self.display_settings.preview_limit)
            text._world_overview_latest_request = request
            caption.config(text=scale+legend(mode.get()),wraplength=max(100,pixel_width))
            if not force and request.key == text._world_overview_rendered_key:
                text._world_overview_pending = False
                status.config(text='')
                return
            if chunked and text._world_overview_rendered_key is not None:
                preview(request)
            if request.key in cache:
                install(request,cache[request.key])
            elif renderer is not None:
                text._world_overview_pending = True
                status.config(text='')
                submitted_revision = revision
                future = renderer.submit(request)
                text._world_overview_future = future
                if poll_job is None: poll_job = text.after(8,poll)
            else:
                base = overview(self.loc_sys.world_economy,terrain,None,mode.get(),self.map_goods.get(),
                                width=dimensions[0],height=dimensions[1])
                install(request,base)
        def schedule_draw(event=None, force=False):
            nonlocal resize_job, poll_job, future, revision
            if closed: return
            revision += 1
            cancel_timer(resize_job); cancel_timer(poll_job)
            poll_job = None
            future = None
            text._world_overview_future = None
            if renderer is not None:
                renderer.cancel()
                text.cancel_raster()
                text._world_overview_pending = True
                status.config(text='')
                # Font/camera changes show their existing bitmap immediately.
                border=int(text.cget('borderwidth'))+int(text.cget('highlightthickness'))
                width=max(1,(text.winfo_width()-2*(border+int(text.cget('padx'))))//max(1,zoom.font.measure('M')))
                height=max(1,(text.winfo_height()-2*(border+int(text.cget('pady'))))//max(1,zoom.font.metrics('linespace')))
                if text._world_overview_rendered_key is not None:
                    preview(FrameRequest((0,0,world_rows,world_columns),
                        min(world_columns,width),min(world_rows,height),mode.get(),self.map_goods.get(),
                        self.display_settings.preview_limit))
                resize_job = text.after(8,lambda:draw(force=force))
            else:
                resize_job = text.after(75,lambda:draw(force=force))
        def fit_view():
            nonlocal wheel_job, wheel_size
            cancel_timer(wheel_job); wheel_job = wheel_size = None
            previous = zoom.size
            zoom.reset()
            if previous == zoom.size:
                if chunked: schedule_draw(force=True)
                else: draw()
            text.xview_moveto(0); text.yview_moveto(0)
        ttk.Button(controls,text='Fit world',command=fit_view).pack(side='right')
        def inspect(event):
            row,col = map(int,text.index(f'@{event.x},{event.y}').split('.'))
            preview=text._world_overview_preview_request
            same_grid = (preview is not None and len(cells)==preview.height
                         and cells and len(cells[0])==preview.width)
            # A mode-only preview still displays the old grid's exact feature
            # coordinates. Resized previews instead use their new display bins.
            if preview is not None and not same_grid and 0 < row <= preview.height and 0 <= col < preview.width:
                y=row-1
                r=((y*world_rows//preview.height)+((y+1)*world_rows//preview.height)-1)//2
                c=((col*world_columns//preview.width)+((col+1)*world_columns//preview.width)-1)//2
                coord=r,c
                for point in (*terrain.settlements,*self.loc_sys.world_economy.hubs,
                              *self.map_caravan_markers(),self.current_map.player_pos):
                    if (((point[0]+1)*preview.height-1)//world_rows,
                        ((point[1]+1)*preview.width-1)//world_columns)==(y,col): coord=point
                self.close_overlay(); self.selected_tile=coord
                self.show_map_coord(coord,deferred=True); self.highlight_map_tile()
            elif 0 < row <= len(cells) and col < len(cells[row-1]):
                r,c = cells[row-1][col][2]
                self.close_overlay(); self.selected_tile = (r,c)
                self.show_map_coord((r,c),deferred=True); self.highlight_map_tile()
            return 'break'
        def flush_wheel():
            nonlocal wheel_job, wheel_size
            wheel_job = None
            size, pointer = wheel_size,wheel_pointer
            wheel_size = None
            if not closed: zoom.set_size(size,pointer)
        def wheel(event):
            import math
            nonlocal wheel_job, wheel_size, wheel_pointer
            button = getattr(event,'num',None)
            delta = getattr(event,'delta',0) or 0
            if button in (4,5): steps = 1 if button == 4 else -1
            elif delta: steps = min(4,max(1,math.ceil(abs(delta)/120)))*(1 if delta > 0 else -1)
            else: return 'break'
            wheel_size = zoom._clamp((zoom.size if wheel_size is None else wheel_size)+steps)
            wheel_pointer = event.x,event.y
            cancel_timer(wheel_job)
            wheel_job = text.after(8,flush_wheel)
            return 'break'
        def mode_changed(event):
            # Lay out the new legend before measuring the render target.
            caption.config(text=scale+legend(mode.get()))
            if chunked:
                schedule_draw(force=True)
            else:
                draw()
        picker.bind('<<ComboboxSelected>>',mode_changed)
        text.bind('<Button-1>',inspect)
        zoom.callback = lambda size:schedule_draw(force=True) if chunked else draw()
        if chunked:
            for sequence in ('<Control-MouseWheel>','<Control-Button-4>','<Control-Button-5>'):
                text.bind(sequence,wheel)
        text.bind('<Configure>',schedule_draw,add='+')
        text.bind('<Destroy>',close_render,add='+')
        text.update_idletasks()
        draw()

    @time_action
    def inspect_map_click(self, event):
        index = self.map.index(f'@{event.x},{event.y}')
        if self.map_viewport is not None:
            coord = self.display_map_viewport().coord_from_index(index)
            if coord is None: return 'break'
            if self._map_preview_active:
                y,x=map(int,index.split('.'))
                coord=self._map_preview_features.get((y-1,x),coord)
            elif self.map_cells is not None:
                y,x = map(int,index.split('.'))
                coord = self.map_cells[y-1][x][2]
            row,col = coord
        else:
            row,col = map(int,index.split('.')); row -= 1
        if 0 <= row < len(self.current_map.terrain) and 0 <= col < len(self.current_map.terrain[row]):
            self.selected_tile = (row, col)
            terrain = self.current_map.terrain[row][col]
            from geography import TERRAIN_NAMES
            names = TERRAIN_NAMES
            lines = [f'Tile ({row}, {col}) - {names.get(terrain, terrain)} | Click to inspect; WASD/arrows travel.']
            if getattr(self,'wild',None):
                from territory_ui import description
                lines.append(description(self,(row,col)))
            specs = self.loc_sys.world_economy.specs((row, col), terrain)
            if specs:
                # Read-only recipes: inspecting does not create shops, consume stock, or advance time.
                from economy import RARITIES
                for group, rank, rarity in specs:
                    rate = production_text(rank, rarity)
                    lines.append(f'Rank {rank} {rarity} {group}: site potential {rate}; normal exports depend on village labor and food.')
            else:
                lines.append('No settlement here. Mountains, rivers and sea remain traversable at 50% travel speed.')
            geo = self.loc_sys.world_economy.geography
            if geo is not None:
                hours = geo.step_hours((row,col),(row,col),rank_of(self.rea))
                speed = geo.speed_factor((row,col),rank_of(self.rea))
                if hours is not None:
                    lines.append(f'Travel: {hours:g}h/tile | {speed:.0%} of open-ground speed. Ctrl + wheel to zoom.')
                region = geo.region((row, col))
                lines.append(f"{region['name']} | {region['biome']} | regional specialty: {region['specialty']}")
                wall = geo.wall((row,col))
                if wall:
                    hours = geo.step_hours((row,col),(row,col),rank_of(self.rea))
                    lines.append(f"{wall['name']} | {'weak section' if wall['weak'] else 'strong section'} | "
                                 f"your crossing pace: {hours:g}h/tile. Higher ranks face greater resistance.")
            network = self.loc_sys.caravans
            hub = self.loc_sys.world_economy.hubs.get((row,col))
            if isinstance(hub,dict):
                lines.append(f"{hub['name']} | regional market capital | serves {len(hub['villages'])-1} villages")
            for tribe in self.loc_sys.tiles_col.get((row,col),[]):
                market = tribe['market']
                lines.append(f"{tribe['name']}: {market.population.total:,} residents | {market.primeval_stones:g} primeval stones | Gu owned {market.resident_gu.summary()['owned']:,}")
                travelling = sum(r['home_at']>self.loc_sys.economy_time for r in market.population.cultivators.values())
                if travelling:
                    lines.append(f'{travelling} residents on market journeys')
                shortage = [(name,need-market.goods.get(name,{}).get('amount',0)) for name,need in market.demand(14).items()
                            if need > market.goods.get(name,{}).get('amount',0)]
                if shortage:
                    lines.append('Needs caravan supplies: '+', '.join(f'{amount:,} {name}' for name,amount in shortage[:3]))
            for shipment in self.map_caravan_markers().get((row,col),()):
                lines.append(f"Caravan #{shipment['id']} | {shipment['stage']} | home {shipment['source'].split(':',1)[1]} | {shipment['quantity']:,} resources | {sum(shipment.get('gu_cargo',{}).values())} Gu")
                transit = network.transit(shipment)
                if transit:
                    lines.append(transit)
            from world_rules import known,rules
            if not known(self,(row,col)):
                lines=[lines[0] if rules(self)['visibility']=='Survey' else f'Tile {row}, {col}', 'Unexplored. Travel within two tiles for a report.']
            self.map_details.config(state='normal')
            self.map_details.delete('1.0', 'end')
            self.map_details.insert('1.0', '\n'.join(lines))
            self.map_details.config(state='disabled')
            self.shell.show_context(f'Tile {row}, {col}')
            self.highlight_map_tile()
        self.root.focus_set()
        return 'break'

    def highlight_map_tile(self):
        self.map.tag_remove('selected', '1.0', 'end')
        if self.selected_tile is not None:
            index = self.map_index(self.selected_tile)
            if index is not None:
                self.map.tag_add('selected',index,index+'+1c')

    def render_map(self, old=None, center=True, deferred=False):
        terrain = self.current_map.terrain
        if not getattr(terrain,'is_chunked',False) and self.map_viewport is not None:
            self.close_map_render()
            self.map_viewport = self.map_cells = self._map_display_viewport = None
            self._map_base_previous = self._map_rendered_key = None
            self.layer_cache.clear()
        if getattr(terrain,'is_chunked',False) and self.map_viewport is None:
            from map_viewport import MapViewport
            columns,rows = self.map_cell_capacity()
            self.map_viewport = MapViewport(terrain.width,terrain.height,width=columns,height=rows)
            self.map_viewport.center(self.current_map.player_pos)
        view = self.map_viewport
        if view is not None and center:
            origin = view.origin
            view.ensure_visible(self.current_map.player_pos)
            if origin != view.origin: old = None
        top,left,bottom,right = view.bounds if view else (0,0,len(terrain),len(terrain[0]))
        if view is not None:
            self.render_chunk_map(deferred=deferred)
            return
        if hasattr(self.map, 'render_cells'):
            self.render_flat_canvas_map(center=center, redraw=old is None)
            return
        self.map_cells = None
        self.map.config(state='normal')
        if old is None:
            import re
            mode = self.map_mode.get()
            key = (mode, 'All goods' if mode in ('Terrain', 'Routes', 'Danger', 'Regions') else self.map_goods.get(),top,left,bottom,right)
            if key not in self.layer_cache:
                if view and len(self.layer_cache) >= 8: self.layer_cache.clear()
                group = self.map_goods.get()
                symbol = self.loc_sys.world_economy.symbol
                self.layer_cache[key] = [''.join(symbol((row,col),terrain[row][col],mode,group) for col in range(left,right))
                                         for row in range(top,bottom)]
            lines = self.layer_cache[key][:]
            markers = self.map_caravan_markers()
            self.caravan_tiles = set(markers)
            for r,c in markers:
                if top <= r < bottom and left <= c < right and (r,c) not in self.loc_sys.world_economy.hubs:
                    y,x = r-top,c-left
                    lines[y] = lines[y][:x]+'>'+lines[y][x+1:]
            row, col = self.current_map.player_pos
            if top <= row < bottom and left <= col < right:
                y,x = row-top,col-left
                lines[y] = lines[y][:x]+'*'+lines[y][x+1:]
            xview, yview = self.map.xview()[0], self.map.yview()[0]
            self.map.delete('1.0', 'end')
            self.map.insert('1.0', '\n'.join(lines))
            for tile in set(''.join(lines)):
                ranges = []
                for row, line in enumerate(lines, 1):
                    for match in re.finditer(re.escape(tile) + '+', line):
                        ranges.extend((f'{row}.{match.start()}', f'{row}.{match.end()}'))
                if ranges:
                    self.map.tag_add(tile, *ranges)
            if not center:
                self.map.xview_moveto(xview)
                self.map.yview_moveto(yview)
        else:
            for row, col in (old, self.current_map.player_pos):
                index = self.map_index((row,col))
                if index is None: continue
                tile = '*' if (row, col) == self.current_map.player_pos else self.layer_symbol(row, col)
                self.map.delete(index, index+'+1c')
                self.map.insert(index, tile, tile)
        self.color_regional_walls(None if old is None else (old,self.current_map.player_pos))
        self.highlight_map_tile()
        self.highlight_trade_route()
        if center:
            index = self.map_index(self.current_map.player_pos)
            if index is not None: self.map.see(index)
        self.map.config(state='disabled')
        self.update_caravan_markers()

    def render_flat_canvas_map(self, *, center=False, redraw=False):
        """Keep a native map usable when a legacy grid replaces its terrain."""
        from map_text import draw_cells
        terrain = self.current_map.terrain
        mode, group = self.map_mode.get(), self.map_goods.get()
        key = ('flat-cells', id(terrain), mode, group, len(terrain), len(terrain[0]))
        if redraw or self._map_rendered_key != key:
            base = self.layer_cache.get(key)
            if base is None:
                economy = self.loc_sys.world_economy
                base = []
                for row, line in enumerate(terrain):
                    cells = []
                    for col, tile in enumerate(line):
                        coord = row, col
                        glyph = economy.symbol(coord, tile, mode, group)
                        cells.append((glyph, economy.color(coord, tile, mode, glyph), coord))
                    base.append(cells)
                if len(self.layer_cache) >= 8:
                    self.layer_cache.clear()
                self.layer_cache[key] = base
            draw_cells(self.map, base)
            self._map_rendered_key = key
        markers = self.map_caravan_markers()
        overlays = {}
        for row, col in markers:
            if (0 <= row < len(terrain) and 0 <= col < len(terrain[row])
                    and (row, col) not in self.loc_sys.world_economy.hubs):
                overlays[row, col] = '>', '#ff9ce3', (row, col)
        row, col = self.current_map.player_pos
        if 0 <= row < len(terrain) and 0 <= col < len(terrain[row]):
            overlays[row, col] = '*', '#ffdf75', (row, col)
        self.map.set_markers(overlays)
        self._map_overlays = overlays
        self.map_cells = None
        self.caravan_tiles = set(markers)
        self.highlight_map_tile()
        self.highlight_trade_route()
        if center:
            self.map.see(self.map_index(self.current_map.player_pos))

    def update_caravan_markers(self):
        if not hasattr(self,'current_map'):
            return
        if self.map_viewport is not None:
            if not self._map_frame_pending: self.render_chunk_map()
            return
        if hasattr(self.map, 'render_cells'):
            self.render_flat_canvas_map()
            return
        positions = set(self.map_caravan_markers())
        previous = getattr(self,'caravan_tiles',set())
        self.map.config(state='normal')
        for row,col in previous | positions:
            index = self.map_index((row,col))
            if index is None: continue
            tile = self.layer_symbol(row,col)
            if (row,col) in positions and (row,col) not in self.loc_sys.world_economy.hubs:
                tile = '>'
            if (row,col) == self.current_map.player_pos:
                tile = '*'
            self.map.delete(index,index+'+1c'); self.map.insert(index,tile,tile)
            self.color_regional_walls(((row,col),))
        self.caravan_tiles = positions
        self.highlight_map_tile()
        self.highlight_trade_route()
        self.map.config(state='disabled')


    def display_map_viewport(self):
        if self._map_preview_active:
            return self.map_viewport
        if self._map_frame_pending and self._map_display_viewport is not None:
            return self._map_display_viewport
        return self.map_viewport

    def close_map_render(self):
        zoom = getattr(self,'map_zoom',None)
        if zoom is not None:
            zoom.cancel_pending()
        self._map_install_revision = getattr(self,'_map_install_revision',0)+1
        map_widget = getattr(self,'map',None)
        if hasattr(map_widget,'cancel_raster'):
            from save_jobs import retain_ui_until_saved
            drain = map_widget.cancel_raster(drain=True)
            if drain is not None: retain_ui_until_saved(drain,self)
        if getattr(self,'_map_pending_submit',None) is not None:
            self.root.after_cancel(self._map_pending_submit)
            self._map_pending_submit=None
        self._map_pending_request=None
        if getattr(self,'_map_render_after',None) is not None:
            self.root.after_cancel(self._map_render_after)
            self._map_render_after = None
        if getattr(self,'_map_renderer',None) is not None:
            from save_jobs import retain_ui_until_saved
            retain_ui_until_saved(self._map_renderer.close(),self)
            self._map_renderer = None
        self._map_render_future = None
        self._map_frame_pending = False
        self._map_preview_active = False

    def preview_map_frame(self):
        """Reproject the visible picture immediately, before requesting terrain."""
        self._map_install_revision += 1
        if not hasattr(self.map,'preview') or self._map_display_viewport is None:
            if hasattr(self.map,'cancel_raster'): self.map.cancel_raster()
            return
        view=self.map_viewport
        old=getattr(self,'_map_preview_viewport',None) if self._map_preview_active else self._map_display_viewport
        if old is None: old=self._map_display_viewport
        self.map.preview(old.bounds,view.bounds,width=view.width,height=view.height)
        import copy
        self._map_preview_viewport=copy.copy(view)
        self._map_preview_active=True
        features={}
        def feature(coord):
            index=view.text_index(coord)
            if index is not None:
                y,x=map(int,index.split('.'))
                features[y-1,x]=coord
        from world_rules import rules
        if rules(self).get('visibility','Open')!='Open':return
        for coord in self.current_map.terrain.settlements: feature(coord)
        for coord in self.loc_sys.world_economy.hubs: feature(coord)
        city_cells={}
        for coord in self.loc_sys.world_economy.hubs:
            index=view.text_index(coord)
            if index is not None:
                y,x=map(int,index.split('.')); city_cells[y-1,x]=coord
        overlays={}
        for coord in self.map_caravan_markers():
            index=view.text_index(coord)
            if index is not None:
                y,x=map(int,index.split('.')); cell=y-1,x
                if cell not in city_cells:
                    overlays[cell]=('>','#ff9ce3',coord)
                    features[cell]=coord
        player=self.current_map.player_pos
        index=view.text_index(player)
        if index is not None:
            y,x=map(int,index.split('.')); cell=y-1,x
            overlays[cell]=('*','#ffdf75',player); features[cell]=player
        self._map_preview_features=features
        self.map.set_markers(overlays)
        self.highlight_map_tile(); self.highlight_trade_route()

    def submit_map_frame(self):
        self._map_pending_submit=None
        request=self._map_pending_request
        self._map_pending_request=None
        if request is None or self._map_renderer is None: return
        self._map_render_future=self._map_renderer.submit(request,self._map_base_previous)
        if self._map_render_after is None:
            self._map_render_after=self.root.after(8,self.poll_map_frame)

    def render_chunk_map(self, deferred=False):
        from map_rendering import FrameRequest, LatestMapRenderer, render_source, fast_render_frame
        from map_tiles import TerrainTileCache
        view = self.map_viewport
        mode,group = self.map_mode.get(),self.map_goods.get()
        request = FrameRequest(view.bounds,view.width,view.height,mode,group,self.display_settings.preview_limit)
        key = request.key
        if key != self._map_rendered_key or self._map_preview_active:
            self.preview_map_frame()
        if deferred and key not in self.layer_cache:
            if self._map_renderer is None:
                # Retired UI cycles must be collected on Tk's owning thread,
                # before worker allocations can trigger cyclic collection.
                import gc
                gc.collect()
                self._map_renderer = LatestMapRenderer(render_source(self.loc_sys.world_economy,self.current_map.terrain),fast=True)
            self._map_frame_pending = True
            self._map_renderer.cancel()
            self._map_render_future=None
            self._map_pending_request=request
            if self._map_pending_submit is not None: self.root.after_cancel(self._map_pending_submit)
            self._map_pending_submit=self.root.after(8,self.submit_map_frame)
            self.map_render_status.config(text='')
            return
        if self._map_pending_submit is not None:
            self.root.after_cancel(self._map_pending_submit)
            self._map_pending_submit=None
        self._map_pending_request=None
        if self._map_renderer is not None: self._map_renderer.cancel()
        self._map_render_future = None
        self._map_frame_pending = False
        if key not in self.layer_cache:
            if self._map_ground_cache is None: self._map_ground_cache=TerrainTileCache()
            cells = fast_render_frame(self.loc_sys.world_economy,self.current_map.terrain,request,
                                      cache=self._map_ground_cache)
            cache_map_frame(self.layer_cache,key,cells)
        self._map_base_previous = request,self.layer_cache[key]
        self.install_map_frame(request,self.layer_cache[key])

    def poll_map_frame(self):
        from concurrent.futures import CancelledError
        from map_rendering import FrameCancelled
        self._map_render_after = None
        future = self._map_render_future
        if future is None: return
        if not future.done():
            self._map_render_after = self.root.after(8,self.poll_map_frame)
            return
        self._map_render_future = None
        try:
            request,cells = future.result()
        except (FrameCancelled,CancelledError):
            return
        except Exception as exc:
            self.fail_map_frame(exc)
            return
        view=self.map_viewport
        if request.key != ('cells',self.map_mode.get(),self.map_goods.get(),*view.bounds,view.width,view.height,
                           self.display_settings.preview_limit):
            return
        cache_map_frame(self.layer_cache,request.key,cells)
        self._map_base_previous = request,cells
        self.install_map_frame(request,cells)

    def fail_map_frame(self, exc):
        """Restore the completed camera and bitmap together after a failed job."""
        import copy
        self._map_install_revision += 1
        if hasattr(self.map,'cancel_raster'): self.map.cancel_raster()
        if self._map_display_viewport is not None:
            self.map_viewport = copy.copy(self._map_display_viewport)
        if self._map_display_zoom is not None:
            self.map_zoom.level,self.map_zoom.size,self.map_zoom.scale = self._map_display_zoom
            self.map_zoom.font.configure(size=self.map_zoom.size)
            self.update_map_zoom_label(self.map_zoom.size)
        if self._map_display_base is not None and hasattr(self.map,'render_cells'):
            self.map.render_cells(self._map_display_base)
            self.map.set_markers(self._map_overlays)
        self._map_preview_active = False
        self._map_frame_pending = False
        self.highlight_map_tile(); self.highlight_trade_route()
        self.map_render_status.config(text='Map redraw failed')
        self.output.insert('end',f'Map redraw failed: {exc}\n')

    def install_map_frame(self, request, base):
        import copy
        from map_text import draw_cells,patch_cells
        view = copy.copy(self.map_viewport)
        zoom = self.map_zoom.level,self.map_zoom.size,self.map_zoom.scale
        from world_rules import mask,known
        shown=mask(self,base,request.mode)
        changed=shown is not base or self._map_rendered_key != request.key or self._map_preview_active
        base=shown
        self._map_install_revision += 1
        revision = self._map_install_revision
        def commit():
            if revision != self._map_install_revision: return
            markers = self.map_caravan_markers()
            overlays = {}
            for coord in sorted(markers):
                if not known(self,coord):continue
                index = view.text_index(coord)
                if index is not None:
                    row,col = map(int,index.split('.')); cell = row-1,col
                    if base[row-1][col][0] != '@' and cell not in overlays:
                        overlays[cell] = ('>','#ff9ce3',coord)
            index = view.text_index(self.current_map.player_pos)
            if index is not None:
                row,col = map(int,index.split('.'))
                overlays[row-1,col] = ('*','#ffdf75',self.current_map.player_pos)
            if not changed and self.map_cells is not None:
                changes = []
                for row,col in self._map_overlays.keys() | overlays.keys():
                    cell = overlays.get((row,col),base[row][col])
                    if cell != self.map_cells[row][col]:
                        self.map_cells[row][col] = cell
                        changes.append((row,col,cell))
                if changes and not hasattr(self.map,'set_markers'): patch_cells(self.map,changes)
            else:
                self.map_cells = [line[:] for line in base]
                for (row,col),cell in overlays.items(): self.map_cells[row][col] = cell
                if not hasattr(self.map,'set_markers'): draw_cells(self.map,self.map_cells)
            self._map_overlays = overlays
            if hasattr(self.map,'set_markers'): self.map.set_markers(overlays)
            self._map_rendered_key = request.key
            self.map.xview_moveto(0); self.map.yview_moveto(0)
            self._map_preview_active = False
            self._map_frame_pending = False
            self._map_display_viewport = view
            self._map_display_base = base
            self._map_display_zoom = zoom
            self.caravan_tiles = set(markers)
            self.highlight_map_tile(); self.highlight_trade_route()
            self.map_render_status.config(text='')
        if changed and hasattr(self.map,'render_cells_async'):
            if request.width*request.height > 8192:
                self._map_frame_pending = True
                self.map.render_cells_async(base,on_done=commit,on_error=self.fail_map_frame)
                return
            draw_cells(self.map,base)
        commit()

    def highlight_trade_route(self):
        self.map.tag_remove('trade_route','1.0','end')
        indices = {self.map_index(tuple(coord)) for coord in getattr(self,'trade_route_coords',())}
        for index in indices-{None}:
            self.map.tag_add('trade_route',index,index+'+1c')
        self.map.tag_raise('selected')

    def color_regional_walls(self, coords=None):
        """Wall colors belong to physical tiles, independent of resource glyphs."""
        geo = self.loc_sys.world_economy.geography
        if geo is None or self.loc_sys.world_economy.generation < 5:
            return
        if coords is None:
            terrain = self.current_map.terrain
            top,left,bottom,right = self.map_viewport.bounds if self.map_viewport else (0,0,len(terrain),len(terrain[0]))
            coords = ((r,c) for r in range(top,bottom) for c in range(left,right)
                      if terrain[r][c] in 'CNSEW')
        ranges = {}
        colors = {}
        for r,c in coords:
            index = self.map_index((r,c))
            if index is None: continue
            wall = geo.wall((r,c))
            if wall is None:
                continue
            tag = 'wall_'+geo.tile((r,c))
            colors[tag] = wall['color']
            ranges.setdefault(tag,[]).extend((index,index+'+1c'))
        for tag,span in ranges.items():
            self.map.tag_configure(tag,foreground=colors[tag])
            self.map.tag_add(tag,*span)
            self.map.tag_raise(tag)
        for tag in ('*','>','selected'):
            self.map.tag_raise(tag)


    @time_action
    def inventory(self):
        if self.display_settings.pause_on_menus:self.cancel_time_advance()
        self.close_overlay()
        if hasattr(self.inv, "canvas") and self.inv.canvas.winfo_exists():
            self.inv.canvas.destroy()
        self.inv.create_ui(self.root,self.user_items,self.loc_sys.user_coins)


    def time(self, days=0):
        self.dtime(days * 86400)

    def cancel_time_advance(self):
        controls = getattr(self,'time_controls',None)
        if controls is not None: controls.pause()
        self.time_engine.pause()

    def time_busy(self):
        engine = self.__dict__.get('_simulation_time')
        return engine.busy if engine is not None else self._simulation_failed

    def close_time_jobs(self, event=None):
        if event is not None and event.widget is not self.root: return
        live=self.__dict__.get('_live_panels')
        if live is not None:live.close()
        controls = getattr(self,'time_controls',None)
        if controls is not None: controls.shutdown()
        engine = self.__dict__.get('_simulation_time')
        if engine is not None: engine.close()
        network=getattr(getattr(self,'loc_sys',None),'caravans',None)
        calendar=getattr(network,'_settlement_calendar',None)
        if calendar is not None:calendar.workers.close()
        shell=getattr(self,'shell',None)
        if shell is not None:shell.close()
        release_owned(self)

    def defer_until_time_idle(self, callback, *, before_leave=False, pause=True):
        return self.time_engine.defer(callback,before_leave,pause)

    def request_time(self, seconds, on_complete=None):
        controls = getattr(self,'time_controls',None)
        if controls is not None: controls.pause()
        callback = (lambda result:on_complete()) if on_complete is not None else None
        return self.time_engine.request_advance(seconds,mode='manual',on_complete=callback)

    def dtime(self, seconds, stop_for_contract=True, stop_for_gu=True, trading=True):
        if getattr(self,'_schedule_transaction',None) is not None:
            self._schedule_transaction['worked']=True
            return
        return self.time_engine.advance(seconds,stop_for_contract,stop_for_gu,trading)

    def dtime_steps(self, seconds, stop_for_contract=True, stop_for_gu=True, trading=True):
        if self.time_busy():
            raise RuntimeError('Wait for the current world step before advancing time again.')
        yield from self.time_engine.advance_steps(seconds,stop_for_contract,stop_for_gu,trading)


    def _advance_time_chunk_steps(self, seconds):
        yield from self.time_engine.advance_chunk_steps(seconds)


            # Mouse handlers




if __name__ == "__main__":
    Starting().run()
