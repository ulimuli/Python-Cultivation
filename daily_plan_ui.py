"""Map-side character planner with quarter-hour editing and persistent orders."""
from copy import deepcopy
import tkinter as tk
from tkinter import ttk, simpledialog
from player_schedule import ACTIVITIES, PLACES, blocks, template, warning


def stamp(slot): return f'{slot//4:02}:{slot%4*15:02}'


class DailyPlanPanel(ttk.Frame):
    def __init__(self,parent,game):
        super().__init__(parent,padding=6)
        self.game=game;self.planner=game.player_planner
        self.slots=deepcopy(self.planner.state['slots'])
        self.presets=deepcopy(self.planner.state['presets'])
        self.months=deepcopy(self.planner.state['months']);self.pattern=self.planner.state['month_pattern'][:]
        self.month_id=game.year*12+game.month-1;self.selected_days={game.day-1}
        self._job=None;self._closed=False;self._order_key=None
        self.status=ttk.Label(self,text='',style='Accent.TLabel',wraplength=700)
        self.status.pack(fill='x',pady=(0,10))
        self.book=ttk.Notebook(self);self.book.pack(fill='both',expand=True)
        self.routine=ttk.Frame(self.book,padding=10);self.orders=ttk.Frame(self.book,padding=10)
        self.monthly=ttk.Frame(self.book,padding=10)
        self.rules=ttk.Frame(self.book,padding=10)
        for pane,title in ((self.monthly,'Month planner'),(self.routine,'Day routines'),(self.orders,'Orders'),(self.rules,'Rules & upkeep')):
            self.book.add(pane,text=title)
        self._routine();self._orders();self._rules();self._monthly()
        self.footer=ttk.Frame(game.overlay,padding=(10,8))
        pane=game.overlay._scroll_body;pane.horizontal=False
        self.footer.pack(side='bottom',fill='x',before=pane)
        self.notice=ttk.Label(self.footer,text='',style='Muted.TLabel',wraplength=700)
        self.notice.pack(fill='x',pady=(0,6))
        buttons=ttk.Frame(self.footer);buttons.pack(fill='x')
        self.pause_button=ttk.Button(buttons,text='Pause routine',command=self.pause)
        self.pause_button.pack(side='left')
        ttk.Button(buttons,text='Apply',command=self.apply).pack(side='right',padx=4)
        ttk.Button(buttons,text='Apply & run',style='Primary.TButton',command=self.run).pack(side='right',padx=4)
        game.overlay._on_dismiss=self.close
        self.bind('<Map>',self._mapped,add='+');self.bind('<Unmap>',self._unmapped,add='+')
        self.bind('<Destroy>',self._destroyed,add='+')
        self.redraw();self.refresh()

    def _routine(self):
        bar=ttk.Frame(self.routine);bar.pack(fill='x',pady=(0,8))
        ttk.Label(bar,text='Repeats daily',style='Accent.TLabel').pack(side='left')
        self.preset=ttk.Combobox(bar,state='readonly',width=20,values=self._presets())
        self.preset.set('Choose routine');self.preset.pack(side='right')
        self.preset.bind('<<ComboboxSelected>>',self.load_preset)
        self.canvas=tk.Canvas(self.routine,height=58,highlightthickness=0,borderwidth=0)
        self.canvas.pack(fill='x')
        self._rects=[self.canvas.create_rectangle(0,0,0,0,outline='') for _ in range(96)]
        self._ticks=[self.canvas.create_text(0,0,text=stamp(i),anchor='n') for i in (0,24,48,72,96)]
        self.canvas.bind('<Configure>',lambda e:self.draw_timeline());self.canvas.bind('<Button-1>',self.select_time)
        self.tree=ttk.Treeview(self.routine,columns=('from','until','activity','place'),show='headings',height=8,selectmode='browse')
        for col,title,width in (('from','From',65),('until','Until',65),('activity','Activity',180),('place','Destination',150)):
            self.tree.heading(col,text=title);self.tree.column(col,width=width,minwidth=45,stretch=col in ('activity','place'))
        self.tree.pack(fill='both',expand=True,pady=8);self.tree.bind('<<TreeviewSelect>>',self.select_block)
        editor=ttk.Frame(self.routine);editor.pack(fill='x',pady=6)
        for c in range(2):editor.columnconfigure(c,weight=1)
        self.start=tk.StringVar(value='07:00');self.end=tk.StringVar(value='08:00')
        self.activity=tk.StringVar(value=ACTIVITIES['cultivate'][0]);self.destination=tk.StringVar(value='Home')
        for row,col,title,var,values in ((0,0,'Starts',self.start,[stamp(i) for i in range(96)]),
                (0,1,'Ends',self.end,[stamp(i) for i in range(1,97)]),
                (2,0,'Activity',self.activity,[v[0] for v in ACTIVITIES.values()]),
                (2,1,'Destination',self.destination,PLACES)):
            ttk.Label(editor,text=title,style='Muted.TLabel').grid(row=row,column=col,sticky='w',padx=4,pady=(6,2))
            combo=ttk.Combobox(editor,textvariable=var,state='readonly',values=values,width=14)
            combo.grid(row=row+1,column=col,sticky='ew',padx=4)
            if var is self.activity:combo.bind('<<ComboboxSelected>>',self.activity_changed)
        edits=ttk.Frame(self.routine);edits.pack(fill='x',pady=6)
        for label,call,side in (('Assign block',self.assign,'left'),('Clear to rest',self.clear,'left'),
                                ('Save routine…',self.save_preset,'right')):
            ttk.Button(edits,text=label,command=call).pack(side=side,padx=3)
        self.detail=ttk.Label(self.routine,text='',style='Muted.TLabel',wraplength=700);self.detail.pack(fill='x',pady=4)

    def _orders(self):
        ttk.Label(self.orders,text='Specific actions run in order, then the daily routine resumes.',wraplength=650).pack(fill='x')
        self.order_tree=ttk.Treeview(self.orders,columns=('action','status'),show='headings',height=7,selectmode='browse')
        for col,title,width in (('action','Order',310),('status','Status',170)):
            self.order_tree.heading(col,text=title);self.order_tree.column(col,width=width,minwidth=90)
        self.order_tree.pack(fill='both',expand=True,pady=8)
        self.order_detail=ttk.Label(self.orders,text='',style='Muted.TLabel',wraplength=700)
        self.order_detail.pack(fill='x',pady=4)
        self.order_tree.bind('<<TreeviewSelect>>',lambda event:self.describe_order())
        controls=ttk.Frame(self.orders);controls.pack(fill='x',pady=4)
        for label,call in (('Move up',lambda:self.move(-1)),('Move down',lambda:self.move(1)),('Remove',self.remove),('Retry',self.retry)):
            ttk.Button(controls,text=label,command=call).pack(side='left',padx=2)
        form=ttk.Frame(self.orders);form.pack(fill='x',pady=8);form.columnconfigure(1,weight=1)
        self.order_kind=ttk.Combobox(form,state='readonly',values=('Visit destination','Rest 1h','Nurture 1h','Work 1h',
            'Absorb primeval stone','Refine selected Gu','Practice selected Gu','Upgrade selected Gu',
            'Attend academy lesson','Continue active mission','Attempt breakthrough'),width=25)
        self.order_kind.set('Visit destination');self.order_kind.grid(row=0,column=0,sticky='ew',padx=(0,5))
        self.order_place=ttk.Combobox(form,state='readonly',values=PLACES,width=18)
        self.order_place.set('Home');self.order_place.grid(row=0,column=1,sticky='ew')
        self.when=ttk.Combobox(form,state='readonly',values=('Now','After this activity','Next free block'),width=21)
        self.when.set('Now');self.when.grid(row=1,column=0,sticky='ew',pady=7)
        ttk.Button(form,text='Add order',command=self.add_order,style='Primary.TButton').grid(row=1,column=1,sticky='e')
        ttk.Label(self.orders,text='Mission, academy, market and Gu panels also add orders here. Local missions '
                  'include the hall, site and return trip. Encounters wait for your decisions.',
                  style='Muted.TLabel',wraplength=700).pack(fill='x',pady=5)
        self.history=ttk.Label(self.orders,text='',style='Muted.TLabel',wraplength=700);self.history.pack(fill='x',pady=8)

    def _rules(self):
        ttk.Label(self.rules,text='Travel is always physical. Work pays only on site. Orders occupy the character '
                  'exclusively; the routine resumes at the current time of day.',wraplength=700).pack(fill='x',pady=8)
        self.stop=tk.BooleanVar(value=self.planner.state['stop_on_block'])
        ttk.Checkbutton(self.rules,text='Pause when a planned action is blocked',variable=self.stop).pack(anchor='w',pady=5)
        ttk.Label(self.rules,text='Gu upkeep',style='Accent.TLabel').pack(anchor='w',pady=(14,4))
        self.feed=tk.BooleanVar(value=self.game.gu.state['auto_feed']);self.buy=tk.BooleanVar(value=self.game.gu.state['auto_buy'])
        ttk.Checkbutton(self.rules,text='Feed Gu from inventory when due',variable=self.feed).pack(anchor='w',pady=4)
        ttk.Checkbutton(self.rules,text='Buy missing feeding materials at villages',variable=self.buy).pack(anchor='w',pady=4)
        ttk.Label(self.rules,text='Feeding deadlines continue during travel and missions. The Gu-feeding pause '
                  'setting still applies.',style='Muted.TLabel',wraplength=700).pack(fill='x',pady=5)
        ttk.Label(self.rules,text='Gu for routine refinement / practice',style='Accent.TLabel').pack(anchor='w',pady=(15,5))
        self.gu_ids={f"#{uid} · {self.game.gu.spec(uid)['name']}":uid for uid in self.game.gu.state['worms']}
        self.gu_choice=ttk.Combobox(self.rules,state='readonly',values=('None',*self.gu_ids),width=36)
        selected=self.planner.state['selected_gu']
        self.gu_choice.set(next((label for label,uid in self.gu_ids.items() if uid==selected),'None'))
        self.gu_choice.pack(anchor='w',fill='x',pady=5)

    def _presets(self):return ('Academy day','Cultivation day','Work day',*self.presets)

    def _monthly(self):
        bar=ttk.Frame(self.monthly);bar.pack(fill='x',pady=6)
        ttk.Button(bar,text='Previous',command=lambda:self.change_month(-1)).pack(side='left')
        self.month_title=ttk.Label(bar,text='',style='Accent.TLabel');self.month_title.pack(side='left',padx=14)
        ttk.Button(bar,text='Next',command=lambda:self.change_month(1)).pack(side='right')
        grid=ttk.Frame(self.monthly);grid.pack(fill='x',pady=12)
        self.day_buttons=[]
        for column in range(5):grid.columnconfigure(column,weight=1)
        for day in range(30):
            button=ttk.Button(grid,width=8,style='Toolbutton',command=lambda day=day:self.select_day(day))
            button.grid(row=day//5,column=day%5,sticky='ew',padx=3,pady=4);self.day_buttons.append(button)
        self.month_detail=ttk.Label(self.monthly,text='',wraplength=700,style='Muted.TLabel')
        self.month_detail.pack(fill='x',pady=5)
        choices=ttk.Frame(self.monthly);choices.pack(fill='x',pady=8)
        self.day_profile=ttk.Combobox(choices,state='readonly',values=('Default day',*self._presets()),width=22)
        self.day_profile.set('Work day');self.day_profile.pack(side='left',padx=(0,8))
        ttk.Button(choices,text='Assign selected days',command=self.assign_days).pack(side='left')
        actions=ttk.Frame(self.monthly);actions.pack(fill='x',pady=6)
        for label,call in (('Select all',self.select_all_days),('Repeat this month',self.repeat_month),('Clear month',self.clear_month)):
            ttk.Button(actions,text=label,command=call).pack(side='left',padx=3)
        ttk.Label(self.monthly,text='Select dates, then assign a saved day routine. Repeating months use the pattern; '
                  'a configured month overrides it. Changes take effect with Apply.',style='Muted.TLabel',wraplength=700).pack(fill='x',pady=8)
        self.draw_month()

    def change_month(self,delta):
        self.month_id=max(0,self.month_id+delta);self.selected_days=set();self.draw_month()

    def select_day(self,day):
        if day in self.selected_days:self.selected_days.remove(day)
        else:self.selected_days.add(day)
        self.draw_month()

    def select_all_days(self):self.selected_days=set(range(30));self.draw_month()

    def assign_days(self):
        key=str(self.month_id)
        if key not in self.months and len(self.months)>=120:self.notice.configure(text='Up to 120 specific months can be stored.');return
        days=self.months.setdefault(key,self.pattern[:]);profile=self.day_profile.get()
        for day in self.selected_days:days[day]=None if profile=='Default day' else profile
        self.draw_month()

    def repeat_month(self):self.pattern=self.months.get(str(self.month_id),self.pattern)[:];self.draw_month()

    def clear_month(self):
        if str(self.month_id) not in self.months and len(self.months)>=120:
            self.notice.configure(text='You can plan up to 120 individual months.');return
        self.months[str(self.month_id)]=[None]*30;self.draw_month()

    def draw_month(self):
        year,month=divmod(self.month_id,12);self.month_title.configure(text=f'Month {month+1} · Year {year}')
        days=self.months.get(str(self.month_id),self.pattern)
        for day,button in enumerate(self.day_buttons):
            name=days[day] or 'Default';short=name.removesuffix(' day')[:10]
            button.configure(text=f'{day+1:02} · {short}')
            button.state(['pressed'] if day in self.selected_days else ['!pressed'])
        selected=', '.join(str(day+1) for day in sorted(self.selected_days)) or 'None'
        self.month_detail.configure(text=f'Selected dates: {selected}')

    def load_preset(self,event=None):
        self.slots=deepcopy(self.presets.get(self.preset.get()) or template(self.preset.get()));self.redraw()

    def save_preset(self):
        if warning(self.slots):self.notice.configure(text=warning(self.slots));return
        name=simpledialog.askstring('Save routine','Routine name:',parent=self.game.root)
        if not name:return
        name=name.strip()[:40];saved=self.presets
        if not name or name in ('Academy day','Cultivation day','Work day'):return
        if len(saved)>=20 and name not in saved:self.notice.configure(text='You can keep up to 20 custom routines.');return
        saved[name]=deepcopy(self.slots);self.preset.configure(values=self._presets());self.preset.set(name)
        self.day_profile.configure(values=('Default day',*self._presets()))
        self.notice.configure(text='Routine saved.')

    def activity_changed(self,event=None):
        kind=next(k for k,v in ACTIVITIES.items() if v[0]==self.activity.get());self.destination.set(ACTIVITIES[kind][2])

    def interval(self):
        def parse(text):h,m=map(int,text.split(':'));return h*4+m//15
        start,end=parse(self.start.get()),parse(self.end.get())
        if not 0<=start<end<=96:raise ValueError('The end time must be later than the start time.')
        return start,end

    def assign(self):
        try:start,end=self.interval()
        except ValueError as exc:self.notice.configure(text=str(exc));return
        kind=next(k for k,v in ACTIVITIES.items() if v[0]==self.activity.get())
        for i in range(start,end):self.slots[i]=dict(kind=kind,place=self.destination.get())
        self.redraw();self.notice.configure(text=warning(self.slots) or 'Routine edited. Apply when ready.')

    def clear(self):self.activity.set(ACTIVITIES['rest'][0]);self.destination.set('Home');self.assign()

    def select_block(self,event=None):
        selected=self.tree.selection()
        if not selected:return
        b=self._blocks[int(selected[0])];self.start.set(stamp(b['start']));self.end.set(stamp(b['end']))
        self.activity.set(ACTIVITIES[b['kind']][0]);self.destination.set(b['place'])

    def select_time(self,event):
        index=max(0,min(95,int((event.x-8)*96/max(1,self.canvas.winfo_width()-16))))
        found=next(i for i,b in enumerate(self._blocks) if b['start']<=index<b['end'])
        self.tree.selection_set(str(found));self.tree.see(str(found));self.select_block()

    def redraw(self):
        self._blocks=blocks(self.slots);self.tree.delete(*self.tree.get_children())
        for i,b in enumerate(self._blocks):self.tree.insert('','end',iid=str(i),values=(stamp(b['start']),stamp(b['end']),ACTIVITIES[b['kind']][0],b['place']))
        self.draw_timeline()
        sleep=sum(s['kind']=='sleep' for s in self.slots)/4;meals=sum(s['kind']=='meal' for s in self.slots)/4
        self.detail.configure(text=f'Sleep {sleep:g} h · Meals {meals:g} h · Travel counts inside the day.')

    def draw_timeline(self):
        from ui_theme import mix
        c=self.game.ui_theme.colors;self.canvas.configure(background=c['panel'])
        palette={kind:mix(c['bg'],c['accent'] if i%2 else c['fg'],.25+i*.035) for i,kind in enumerate(ACTIVITIES)}
        width=max(1,self.canvas.winfo_width()-16)
        for i,rect in enumerate(self._rects):
            self.canvas.coords(rect,8+i*width/96,5,8+(i+1)*width/96,30)
            self.canvas.itemconfigure(rect,fill=palette[self.slots[i]['kind']])
        for tick,slot in zip(self._ticks,(0,24,48,72,96)):
            self.canvas.coords(tick,8+slot*width/96,35)
            self.canvas.itemconfigure(tick,fill=c['muted'],font='GuSmall',anchor='nw' if slot==0 else 'ne' if slot==96 else 'n')

    def apply(self,close=False):
        problem=warning(self.slots)
        if problem:self.notice.configure(text=problem);return False
        values=dict(slots=deepcopy(self.slots),presets=deepcopy(self.presets),months=deepcopy(self.months),month_pattern=self.pattern[:],
                    stop_on_block=self.stop.get(),selected_gu=self.gu_ids.get(self.gu_choice.get()))
        upkeep=dict(auto_feed=self.feed.get(),auto_buy=self.buy.get())
        if self.game.time_busy():
            self.game.defer_until_time_idle(lambda:self.planner.configure(values,upkeep),pause=False)
            self.notice.configure(text='Schedule will apply after the current world step.')
        else:self.planner.configure(values,upkeep);self.notice.configure(text='Schedule applied.')
        if close:self.game.close_overlay()
        return True

    def run(self):
        if not self.apply():return
        self._commit(lambda:self.planner.state.update(paused=False))
        self.game.close_overlay();self.game.time_controls.resume()

    def _commit(self,callback):
        if self.game.time_busy():self.game.defer_until_time_idle(callback,pause=False)
        else:callback()

    def pause(self):
        paused=not self.planner.state['paused']
        self._commit(lambda:self.planner.state.update(paused=paused));self.refresh()

    def _selected_order(self):
        selected=self.order_tree.selection()
        return next((o for o in self.planner.state['orders'] if selected and str(o['id'])==selected[0]),None)

    def move(self,delta):
        if self.game.time_busy():
            self.notice.configure(text='Wait for the current world step before reordering.');return
        order=self._selected_order();rows=self.planner.state['orders']
        if not order:return
        index=rows.index(order);target=index+delta
        if not 0<=target<len(rows):return
        if order.get('finish') is not None or rows[target].get('finish') is not None:
            self.notice.configure(text='Activities already in progress keep their place.');return
        rows[index],rows[target]=rows[target],rows[index];self.refresh()

    def remove(self):
        if self.game.time_busy():
            self.notice.configure(text='Wait for the current world step before removing an order.');return
        order=self._selected_order()
        if order and order.get('escort_target') and self.game.missions.active:
            self.notice.configure(text='Abandon the active escort in Missions before removing its journey.');return
        if order:self.planner.state['orders'].remove(order);self.planner.state['blocked']='';self.refresh()

    def retry(self):
        self._commit(lambda:self.planner.state.update(blocked='',paused=False))
        self.notice.configure(text='Order will be checked on the next world step.')

    def add_order(self):
        options={'Visit destination':'visit','Rest 1h':'rest','Nurture 1h':'cultivate','Work 1h':'work','Absorb primeval stone':'stone',
                 'Refine selected Gu':'refine','Practice selected Gu':'use','Upgrade selected Gu':'upgrade',
                 'Attend academy lesson':'academy','Continue active mission':'mission','Attempt breakthrough':'breakthrough'}
        op=options[self.order_kind.get()];args={}
        if op in ('refine','use','upgrade'):
            uid=self.gu_ids.get(self.gu_choice.get())
            if uid is None:self.notice.configure(text='Select a Gu under Rules & upkeep.');return
            args['uid']=uid
        if op=='mission':
            m=self.game.missions.active
            if not m:self.notice.configure(text='Choose a specific contract in Missions first.');return
            args['ident']=m['id']
        when={'Now':'now','After this activity':'after','Next free block':'free'}[self.when.get()]
        place=self.order_place.get() if op in ('visit','rest','cultivate') else None
        if self.game.time_busy():
            self.game.defer_until_time_idle(lambda:self.planner.queue(op,args,place=place,when=when),pause=False)
            message='Order will be added after the current world step.'
        else:message=self.planner.queue(op,args,place=place,when=when)
        self.notice.configure(text=message);self.refresh()

    def refresh(self):
        if self._closed:return
        if self.game.time_busy():return
        s=self.planner.state;g=self.game
        text='Routine paused' if s['paused'] else s['blocked'] or s['activity'] or 'Ready to follow the daily routine'
        self.status.configure(text=f'{g.hour:02}:{g.minute:02} · {text}')
        self.pause_button.configure(text='Resume routine' if s['paused'] else 'Pause routine')
        rows=s['orders'];key=repr(rows)
        if key!=self._order_key:
            selected=self.order_tree.selection();self.order_tree.delete(*self.order_tree.get_children())
            for o in rows:self.order_tree.insert('','end',iid=str(o['id']),values=(o['label'],'In progress' if 'finish' in o else 'Queued'))
            if selected and self.order_tree.exists(selected[0]):self.order_tree.selection_set(selected[0])
            self._order_key=key
        self.book.tab(self.orders,text=f'Orders ({len(rows)})')
        self.history.configure(text=('Last: '+s['history'][-1]['result']) if s['history'] else '')
        self.describe_order()

    def describe_order(self):
        order=self._selected_order()
        if not order:
            self.order_detail.configure(text='Select an order to inspect its route and timing.');return
        destination=self.planner._place(order) if order['op']!='mission' else 'Mission Board → local site → Mission Board'
        remaining=max(0,order.get('finish',order['not_before'])-self.game.loc_sys.economy_time)
        timing=(f'{remaining//3600:g} h {remaining%3600//60:g} min remaining' if 'finish' in order else
                f'Starts in {remaining//3600:g} h {remaining%3600//60:g} min' if remaining else 'Ready when its turn comes')
        self.order_detail.configure(text=f'{destination or "Mission site"} · {timing}')

    def _apply_gu_theme(self,colors):
        if not self._closed:self.draw_timeline()

    def _mapped(self,event=None):
        if event is not None and event.widget is not self:return
        if self._job is None and not self._closed:self._job=self.after(500,self._poll)

    def _poll(self):
        self._job=None
        if self._closed or not self.winfo_ismapped():return
        self.refresh();self._job=self.after(500,self._poll)

    def _unmapped(self,event=None):
        if event is not None and event.widget is not self:return
        if self._job is not None:self.after_cancel(self._job);self._job=None

    def _destroyed(self,event):
        if event.widget is self:self.close()

    def close(self):self._unmapped();self._closed=True
