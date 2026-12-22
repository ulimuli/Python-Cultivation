"""Map-first desktop chrome. Panels float over cached terrain; no polling loop."""
import time
import tkinter as tk
from tkinter import ttk

from ui_bindings import bind_owned, release_owned


def set_text(widget,text):
    if getattr(widget,'_shell_text',None)!=text:
        widget._shell_text=text
        widget.configure(text=text)


class GameShell:
    def __init__(self,game,modes,groups):
        self.game=game; self.root=game.root; self.theme=game.ui_theme
        self._resize_job=self._theme_job=self._autosave_job=None
        self._last_refresh=0; self._outliner_key=None; self._closed=False
        self._nav_compact=None
        self._next_autosave=None
        self.context_open=False
        self.host=ttk.Frame(self.root,style='Shell.TFrame')
        self.host.pack(fill='both',expand=True)
        self.host.rowconfigure(2,weight=1); self.host.columnconfigure(0,weight=1)
        self.header=ttk.Frame(self.host,padding=(12,8));self.header.grid(row=0,column=0,sticky='ew')
        self.header.columnconfigure(1,weight=1)
        identity=ttk.Frame(self.header);identity.grid(row=0,column=0,sticky='w')
        self.name=ttk.Label(identity,text=game.nm or 'Wanderer',style='Title.TLabel');self.name.pack(anchor='w')
        game.drc=ttk.Label(identity,text='',style='Muted.TLabel');game.drc.pack(anchor='w')
        self.metrics=ttk.Frame(self.header,padding=(15,0));self.metrics.grid(row=0,column=1,sticky='e')
        game.wallet_label=ttk.Label(self.metrics,text='',style='Accent.TLabel');game.wallet_label.pack(anchor='e')
        game.essence_label=ttk.Label(self.metrics,text='',style='Muted.TLabel');game.essence_label.pack(anchor='e',pady=(3,0))
        self.clock=game.time_controls.mount(self.header,compact=True)
        self.clock.grid(row=0,column=2,sticky='e',padx=(8,0))
        self.navigation=ttk.Frame(self.host,padding=(9,2));self.navigation.grid(row=1,column=0,sticky='ew')
        self.nav_buttons=[]
        for label,command in [('Character',game.show_character),('Aperture',game.show_aperture),
                              ('Inventory',game.inventory),('Map',game.show_world_overview),
                              ('Missions',game.show_missions),('Journal',game.show_journal),
                              ('Schedule',game.time_manager)]:
            button=ttk.Button(self.navigation,text=label,command=command,style='Nav.TButton')
            button.pack(side='left');self.nav_buttons.append(button)
        menu_button=ttk.Menubutton(self.navigation,text='Menu',direction='below')
        menu_button.pack(side='right',padx=3)
        menu=self.menu=tk.Menu(menu_button,tearoff=False)
        menu_button.configure(menu=menu)
        from territory_ui import panel as territory_panel
        from monthly_report import show as report
        for label,command in [('Settings',game.show_settings),('Save (Ctrl+S)',lambda:game.save_game(background=True)),
                               ('Monthly report',lambda:report(game)),('Territory',lambda:territory_panel(game)),('Academy',game.show_academy),('Map',game.show_world_overview),('Fight / spar',game.combat),
                               ('Breakthrough',game.realms),('Caravans',game.show_caravans),
                               ('Character',game.show_character),('Clan',lambda:game.sects(0)),
                               ('Groups',game.show_teams),('Missions',game.show_missions)]:
            menu.add_command(label=label,command=command)
        menu.add_separator();menu.add_command(label='Fullscreen (F11)',command=self.toggle_fullscreen)
        if game.controller is not None:
            menu.add_command(label='Main menu',command=game.controller.main_menu)
            menu.add_command(label='Quit',command=game.controller.quit)
        self.stage=ttk.Frame(self.host,style='Shell.TFrame');self.stage.grid(row=2,column=0,sticky='nsew')
        self.map_frame=ttk.Frame(self.stage);self.map_frame.place(x=0,y=0,relwidth=1,relheight=1)
        self.context=ttk.Frame(self.stage,padding=12,relief='solid',borderwidth=1)
        ctx_head=ttk.Frame(self.context);ctx_head.pack(fill='x')
        self.context_title=ttk.Label(ctx_head,text='Selected tile',style='Title.TLabel')
        self.context_title.pack(side='left')
        ttk.Button(ctx_head,text='×',width=2,command=self.hide_context).pack(side='right')
        detail_host=ttk.Frame(self.context);detail_host.pack(fill='both',expand=True,pady=8)
        game.map_details=tk.Text(detail_host,height=11,width=25,wrap='word',state='disabled',font='GuText',
                                 relief='flat',borderwidth=0,highlightthickness=0)
        game.map_details.pack(side='left',fill='both',expand=True)
        scroll=ttk.Scrollbar(detail_host,command=game.map_details.yview);scroll.pack(side='right',fill='y')
        game.map_details.configure(yscrollcommand=scroll.set)
        ttk.Button(self.context,text='Clan territory',command=lambda:territory_panel(game,getattr(game,'selected_tile',None))).pack(fill='x')
        ttk.Button(self.context,text='Your location',command=game.loc,style='Primary.TButton').pack(fill='x')
        self.outliner=ttk.Frame(self.stage,padding=12,relief='solid',borderwidth=1)
        line=ttk.Frame(self.outliner);line.pack(fill='x')
        ttk.Label(line,text='OUTLINER',style='Muted.TLabel').pack(side='left')
        ttk.Button(line,text='−',width=2,command=self.toggle_outliner).pack(side='right')
        from ui_layout import ScrollPane
        self.outliner_scroll=ScrollPane(self.outliner)
        self.outliner_scroll.pack(fill='both',expand=True)
        self.outliner_body=self.outliner_scroll.content
        ttk.Separator(self.outliner_body).pack(fill='x',pady=8)
        ttk.Label(self.outliner_body,text='Journal',style='Accent.TLabel').pack(anchor='w')
        game.objective_label=ttk.Label(self.outliner_body,text='',wraplength=190)
        game.objective_label.pack(fill='x',pady=(5,2))
        ttk.Button(self.outliner_body,text='Continue',command=game.show_journal).pack(fill='x',pady=5)
        ttk.Separator(self.outliner_body).pack(fill='x',pady=8)
        for attr in ('cpl','kph','xpn'):
            widget=ttk.Label(self.outliner_body,text='',style='Muted.TLabel',wraplength=190)
            widget.pack(anchor='w',pady=2);setattr(game,attr,widget)
        self.group=ttk.Label(self.outliner_body,text='',wraplength=190)
        self.group.pack(fill='x',pady=(10,4))
        self.convoys=ttk.Label(self.outliner_body,text='',wraplength=190,style='Muted.TLabel')
        self.convoys.pack(fill='x',pady=5)
        ttk.Button(self.outliner_body,text='Caravans',command=game.show_caravans).pack(fill='x',pady=4)
        self.outliner_reopen=ttk.Button(self.stage,text='Outliner',command=self.toggle_outliner)
        self.mapbar=ttk.Frame(self.stage,padding=5,relief='solid',borderwidth=1)
        self.scope=ttk.Frame(self.mapbar);self.scope.grid(row=0,column=0,sticky='w')
        ttk.Button(self.scope,text='World',command=self.show_world).pack(side='left')
        ttk.Button(self.scope,text='Location',command=game.loc).pack(side='left',padx=(3,8))
        game.map_mode=tk.StringVar(self.root,value='Terrain')
        game.map_goods=tk.StringVar(self.root,value='All goods')
        game.mode_picker=ttk.Combobox(self.mapbar,textvariable=game.map_mode,values=modes,state='readonly',width=14)
        game.mode_picker.grid(row=0,column=1,padx=3)
        game.mode_picker.bind('<<ComboboxSelected>>',game.change_map_mode)
        game.goods_picker=ttk.Combobox(self.mapbar,textvariable=game.map_goods,values=('All goods',)+groups,state='disabled',width=14)
        game.goods_picker.grid(row=0,column=2,padx=3)
        game.goods_picker.bind('<<ComboboxSelected>>',game.change_map_mode)
        self.map_actions=ttk.Frame(self.mapbar);self.map_actions.grid(row=0,column=3,padx=4)
        ttk.Button(self.map_actions,text='Center',command=game.center_map).pack(side='left')
        ttk.Button(self.map_actions,text='Whole world',command=game.show_world_overview).pack(side='left',padx=3)
        game.zoom_reset=ttk.Button(self.map_actions,text='100%',width=5,command=lambda:game.map_zoom.set_level(game.map_zoom.initial_size,deferred=True))
        game.zoom_reset.pack(side='left')
        for text,delta in (('−',-1),('+',1)):
            ttk.Button(self.map_actions,text=text,width=2,command=lambda d=delta:game.map_zoom.set_level(game.map_zoom.level+d,deferred=True)).pack(side='left',padx=1)
        game.map_render_status=ttk.Label(self.mapbar,text='',style='Muted.TLabel')
        game.map_render_status.grid(row=1,column=0,columnspan=4,sticky='w')
        game.map_legend=ttk.Label(self.mapbar,text='',style='Muted.TLabel',wraplength=800)
        game.map_legend.grid(row=2,column=0,columnspan=4,sticky='w')
        self.bottom=ttk.Frame(self.host,padding=(8,3));self.bottom.grid(row=3,column=0,sticky='ew')
        self.bottom.columnconfigure(1,weight=1)
        ttk.Button(self.bottom,text='⌃',width=2,command=self.toggle_log).grid(row=0,column=0)
        game.output=tk.Text(self.bottom,height=1,width=10,wrap='word',font='GuSmall',relief='flat',highlightthickness=0)
        game.output.grid(row=0,column=1,sticky='ew',padx=5)
        self.session_menu=ttk.Menubutton(self.bottom,text='Advance…',direction='above')
        self.session_menu.grid(row=0,column=2,padx=4)
        jumps=tk.Menu(self.session_menu,tearoff=False);self.session_menu.configure(menu=jumps)
        for label,seconds in [('1 second',1),('5 seconds',5),('30 seconds',30),('1 minute',60),('5 minutes',300),
                              ('30 minutes',1800),('1 hour',3600),('5 hours',18000),('1 day',86400),
                              ('5 days',5*86400),('1 month',30*86400),('6 months',180*86400),
                              ('1 year',360*86400),('10 years',3600*86400),('50 years',18000*86400)]:
            jumps.add_command(label=label,command=lambda s=seconds:game.request_time(s))
        game.stop_time_button=ttk.Button(self.bottom,text='Stop',state='disabled',command=game.cancel_time_advance)
        game.stop_time_button.grid(row=0,column=3)
        game.save_status=ttk.Label(self.bottom,text='Not saved this session',style='Muted.TLabel',wraplength=400)
        game.save_status.grid(row=1,column=1,sticky='w')
        game.time_advance_label=ttk.Label(self.bottom,text='',style='Muted.TLabel')
        game.time_advance_label.grid(row=1,column=2,columnspan=2,sticky='e')
        game.date=ttk.Label(self.header,text='')  # Calendar compatibility view; compact clock owns the visible date.
        game.time_job=None
        self._log_expanded=False
        game.output.bind('<<Modified>>',self._log_changed)
        bind_owned(self,self.stage,'<Configure>',self.schedule_layout)
        if game.controller is None:
            bind_owned(game,self.root,'<F11>',lambda e:self.toggle_fullscreen())
            bind_owned(game,self.root,'<Alt-Return>',lambda e:self.toggle_fullscreen())
        self.apply_preferences()

    def _log_changed(self,event=None):
        text=self.game.output
        if text.edit_modified():
            text.edit_modified(False);text.see('end')

    def toggle_log(self):
        self._log_expanded=not self._log_expanded
        self.game.output.configure(height=5 if self._log_expanded else 1)

    def toggle_fullscreen(self):
        self.root.attributes('-fullscreen',not bool(self.root.attributes('-fullscreen')))
        return 'break'

    def show_world(self):
        self.game.close_overlay()
        local=self.game.loc_sys
        canvas=getattr(local,'canvas',None)
        if canvas is not None and canvas.winfo_exists():local.close_inv()
        self.layout()

    def show_context(self,title='Selected tile'):
        self.context_title.configure(text=title)
        self.context_open=True;self.layout()

    def hide_context(self):
        self.context_open=False;self.context.place_forget()

    def toggle_outliner(self):
        self._outliner_visible=not bool(self.outliner.winfo_manager())
        self._outliner_forced=self._outliner_visible
        self.layout()

    def schedule_layout(self,event=None):
        if self._resize_job is not None:self.root.after_cancel(self._resize_job)
        self._resize_job=self.root.after(60,self.layout)

    def layout(self):
        self._resize_job=None
        if self._closed:return
        w,h=self.stage.winfo_width(),self.stage.winfo_height()
        scale=self.game.display_settings.ui_scale/100
        compact=w<1100*scale
        self.name.configure(wraplength=max(120,w-self.clock.winfo_reqwidth()-55))
        # Fit navigation to the actual measured window instead of scaling its
        # contents into a screenshot. All omitted links remain in Menu.
        if compact!=self._nav_compact:
            for button in self.nav_buttons:button.pack_forget()
            for i,button in enumerate(self.nav_buttons):
                if not compact or i not in (0,3,4):button.pack(side='left')
            self._nav_compact=compact
        if w<950*scale:
            self.metrics.grid(row=1,column=0,columnspan=2,sticky='w',padx=0,pady=(5,0))
            self.clock.grid(row=0,column=2,rowspan=2,sticky='e')
        else:
            self.metrics.grid(row=0,column=1,columnspan=1,sticky='e',pady=0)
            self.clock.grid(row=0,column=2,rowspan=1,sticky='e')
        if self._outliner_visible and (w>1000*scale or self._outliner_forced):
            self.outliner_reopen.place_forget()
            self.outliner.place(relx=1,x=-12,y=12,anchor='ne',width=min(w-24,round(230*scale)),
                                height=max(140,min(self.outliner_body.winfo_reqheight()+70,h-130)))
        else:
            self.outliner.place_forget()
            self.outliner_reopen.place(relx=1,x=-12,y=12,anchor='ne')
        if self.context_open:
            context_width=min(round(300*scale),max(220,w//3))
            self.context_title.configure(wraplength=max(100,context_width-85))
            self.context.place(x=12,y=12,width=context_width,height=max(180,min(round(380*scale),h-140)))
            self.context.lift()
        self.mapbar.place(x=8,rely=1,y=-8,anchor='sw',width=max(1,w-16))
        self.mapbar.lift()
        if w<1120*scale:
            self.map_actions.grid(row=1,column=0,columnspan=3,sticky='w',pady=(4,0))
            self.game.map_render_status.grid(row=2,column=0,columnspan=4,sticky='w')
            self.game.map_legend.grid(row=3,column=0,columnspan=4,sticky='w')
        else:
            self.map_actions.grid(row=0,column=3,columnspan=1,pady=0)
            self.game.map_render_status.grid(row=1,column=0,columnspan=4,sticky='w')
            self.game.map_legend.grid(row=2,column=0,columnspan=4,sticky='w')
        self.game.map_legend.configure(wraplength=max(250,w-45))
        if not self.game.display_settings.map_hints:self.game.map_legend.grid_remove()
        for overlay in (getattr(self.game,'overlay',None),getattr(self.game.loc_sys,'canvas',None)):
            if overlay is not None and overlay.winfo_exists() and overlay.master is self.stage:overlay.lift()

    def refresh(self,force=False):
        if self._closed:return
        at=time.monotonic()
        g=self.game;party=g.teams.player
        key=(int(g.loc_sys.economy_time//86400),tuple(g.cur_loc),g.loc_sys.cur_col,
             tuple(party['members']) if party else (),g.academy['lesson'])
        if not force and key==self._outliner_key and at-self._last_refresh<.25:return
        self._last_refresh=at
        if key!=self._outliner_key:
            self._outliner_key=key
            self.group.configure(text=f"Group: {len(party['members'])+1}/5 members" if party else 'Study group: introductions pending')
            tribe=g.loc_sys.active_tribe()
            if tribe is None:tribe=next(iter(g.loc_sys.tiles_col.get(tuple(g.cur_loc),())),None)
            if tribe:
                from clans import clan_key
                home=clan_key(g.cur_loc,tribe['name'])
                network=g.loc_sys.caravans
                incoming=list(network.target_shipments(home))
                lines=['1 incoming caravan' if len(incoming)==1 else f'{len(incoming)} incoming caravans'] if incoming else ['No incoming caravans']
                for shipment in sorted(incoming,key=lambda s:s['arrival_day'])[:2]:
                    source=shipment['source'].split(':',1)[-1]
                    lines.append(f"{source} · {max(0,shipment['arrival_day']-key[0])}d")
                self.convoys.configure(text='\n'.join(lines))
            else:self.convoys.configure(text='In the wilderness')
        self.queue_autosave()

    def queue_autosave(self):
        g=self.game;days=g.display_settings.autosave_days;now=g.loc_sys.economy_time
        if not days or g.controller is None:return
        if self._next_autosave is None:self._next_autosave=now+days*86400
        if now<self._next_autosave or self._autosave_job is not None:return
        def save():
            self._autosave_job=None
            if self._closed:return
            if g.time_busy():
                self._autosave_job=self.root.after(500,save);return
            if getattr(g,'_save_future',None) is not None and not g._save_future.done():return
            self._next_autosave=g.loc_sys.economy_time+days*86400
            g.save_game(background=True,autosave=True)
        self._autosave_job=self.root.after_idle(save)

    def apply_preferences(self):
        self._outliner_visible=self.game.display_settings.show_outliner
        self._outliner_forced=False
        self._next_autosave=None
        self.theme.restyle(self.host)
        self.layout()

    def theme_panel(self,panel):
        if self._theme_job is not None:self.root.after_cancel(self._theme_job)
        def apply():
            self._theme_job=None
            if not self._closed and panel.winfo_exists():self.theme.restyle(panel)
        self._theme_job=self.root.after_idle(apply)

    def close(self):
        self._closed=True
        release_owned(self)
        for job in (self._resize_job,self._theme_job,self._autosave_job):
            if job is not None:
                try:self.root.after_cancel(job)
                except tk.TclError:pass
