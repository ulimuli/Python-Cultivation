"""Themed, embedded academy journey: choices, real budgets and named contenders."""
import math
import tkinter as tk
from tkinter import ttk

import opening_story as story
from simulation_schedule import DAY,HOUR

HEADINGS={
 'ambition':('PROLOGUE','A life of your own','Your talent is fixed. Decide what you want to make of it.'),
 'awakening':('CHAPTER 5','Across the flower bank','The ceremony reveals your aptitude. Your choices determine what follows.'),
 'inspection':('CHAPTER 7','Look inward','Understand your primeval sea before you commit its essence.'),
 'claim':('CHAPTERS 7–9','Choose your first Gu','Power, essence cost and a reliable food supply all matter. Your first refined Gu becomes vital.'),
 'refinement':('CHAPTERS 10–19','A contest of wills','Other students are working too. Recover naturally, spend stones for speed, or seek backing.'),
 'report':('CHAPTERS 20–21','Make your result known','Walk back to the academy. A completed refinement is only useful to the competition when you report it.'),
 'practice':('CHAPTER 22','Learn to use what you own','Practice consumes your actual essence. Recover before entering the courtyard.'),
 'feeding':('CHAPTER 23','Power has an appetite','Feed one real material to your Gu at the academy. Then plan where the next meals will come from.'),
 'spar':('CHAPTER 24','Keep your feet beneath you','Watch the opponent, conserve essence and choose your moment. Retreat is allowed.'),
 'nurture':('CHAPTERS 25–26','Build a day you can sustain','Record your practicals, learn to nurture the membrane and give rest a place in your routine.'),
 'pressure':('CHAPTERS 27–28','A demand at the gate','A classmate wants a share of your allowance. Your money, time and standing are all at stake.'),
 'middle':('CHAPTER 50','A stronger primeval sea','Report your actual breakthrough. The first middle-stage result competes for thirty stones.'),
 'field':('ACADEMY FIELDWORK','Put your lessons to use','Prepare living companions, travel to a real site and return to the issuing hall for payment.'),
 'funding':('YOUR FIRST MONTH','Choose your means of support','Clan backing accelerates the present and creates an obligation. Independence leaves the risk with you.'),
 'market':('CHAPTERS 23 / 39','Read the village economy','Check what is really available before you commit to a second Gu or spend your cultivation reserve.'),
 'debt':('A PROMISE COMES DUE','Settle your sponsorship','Repay at the treasury before the deadline, or accept the loss of trust and carry the debt.'),
 'breakthrough':('CULTIVATION','The membrane is ready','Make the breakthrough before assigning more nurture time.'),
 'examination':('CHAPTERS 82–88','The end of the first year','Pass the final spar and report to the instructor. Your next life is clan service.'),
 'livelihood':('THE ACADEMY YEAR','Prepare, act, return, improve','Choose a goal for this week. Keep your Gu fed, develop your group and invest what you earn.'),
 'replacement':('A SETBACK','Find your footing again','Your first grant was finite. Seek a real replacement through village trade or local discovery.'),
 'service':('CHAPTER 88','Beyond the classroom','Your classmates and decisions carry into clan service. The world continues around you.'),
 'recover':('RECOVERY','Bring everyone home','Recover before another expedition. Injured companions cannot work or accompany you.'),
 'mission':('ACTIVE ASSIGNMENT','Finish what you accepted','Your Schedule handles the physical trip. Encounters remain your decisions.'),
 'battle':('THE COURTYARD','Read the opponent','Each exchange uses the shared clock. Choose deliberately.'),
 'group':('YOUR COMPANIONS','Re-form the study group','Ask the academy instructor for four living, prepared classmates before another expedition.'),
}


def plan(game,op,args=None,*,place=None,label=None,checkpoint=True):
    """Queue the real service and an explicit decision stop on the shared clock."""
    if game.time_busy():
        game.defer_until_time_idle(lambda:plan(game,op,args,place=place,label=label,checkpoint=checkpoint),pause=False)
        return
    rows=game.daily_schedule['orders']
    while rows and rows[0]['op']=='opening' and rows[0]['args'].get('action')=='pause':rows.pop(0)
    before=game.daily_schedule['next_id']
    message=game.plan_action(op,args or {},place=place,label=label)
    game.academy_notice=message or ''
    if game.daily_schedule['next_id']!=before:
        if checkpoint:game.plan_action('opening',{'action':'pause'},label='Return to the next Journal decision')
        advance(game,7*DAY)
    panel(game)


def choice(game,action,value=None):
    if action=='ambition':
        if game.time_busy():game.defer_until_time_idle(lambda:choice(game,action,value),pause=False);return
        game.academy_notice=story.perform(game,action,value);panel(game);return
    args=dict(action=action)
    if value is not None:args['choice']=value
    return plan(game,'opening',args,label={'report_first':'Report first refinement','report_middle':'Report middle stage',
        'sponsor':'Accept six-stone sponsorship','repay':'Repay sponsorship','ledger':'Compare village supplies',
        'challenge':'Challenge the allowance demand','avoid':'Avoid the confrontation','pay':'Yield one stone',
        'independent':'Choose independent support','ambition':'Choose your ambition'}.get(action,action))


def advance(game,seconds):
    if game.time_busy():game.defer_until_time_idle(lambda:advance(game,seconds),pause=False);return
    game._opening_guided=True
    def completed():
        game._opening_guided=False;game.show_journal()
    if game.request_time(seconds,on_complete=completed) is False:game._opening_guided=False


def refinement_cycle(game,stone=False):
    if game.time_busy():
        game.defer_until_time_idle(lambda:refinement_cycle(game,stone),pause=False);return
    uid,worm=story.focused_gu(game)
    if worm is None or worm['refinement']>=100:return
    spec=game.gu.spec(uid);cost=game.gu.essence_cost(spec,spec['refinement']['essence'])
    from aperture import recovery
    rows=game.daily_schedule['orders']
    while rows and rows[0]['op']=='opening' and rows[0]['args'].get('action')=='pause':rows.pop(0)
    if game.gu.energy()<cost:
        if stone and game.loc_sys.primeval_stones>=1:game.plan_action('stone',label='Finance essence recovery')
        else:
            seconds=math.ceil((cost-game.gu.energy())/max(.01,recovery(game))*HOUR)
            game.plan_action('rest',{'seconds':max(60,seconds)},label='Recover enough essence for refinement')
    plan(game,'refine',{'uid':uid},label='Refine your first Gu for one hour')


def recover_for_practice(game):
    """Recover the actual shortfall, including low-aptitude characters."""
    uid,worm=story.focused_gu(game)
    if worm is None:return
    from aperture import recovery
    needed=game.gu.essence_cost(game.gu.spec(uid))
    seconds=max(HOUR,math.ceil(max(0,needed-game.gu.energy())/max(.01,recovery(game))*HOUR))
    plan(game,'rest',{'seconds':seconds},label='Recover essence for Gu practice')


def courtyard(game):
    if game.time_busy():return
    from academy import context
    if context(game)[0] is None:
        return plan(game,'visit',place='Clan Academy',label='Visit the academy courtyard')
    from field_combat import start_spar
    game.academy_notice=start_spar(game);panel(game)


def panel(game,academy=False):
    parent=game.open_overlay('AWAKENING · YOUR FIRST YEAR' if academy else 'JOURNAL · YOUR FIRST YEAR',scroll=True)
    game.overlay._scroll_body.horizontal=False
    game.opening_view=OpeningView(game,parent)
    return game.opening_view


class OpeningView:
    def __init__(self,game,parent):
        self.game=game;self.parent=parent;self.stage=story.scene(game)
        if hasattr(game,'objective_label'):game.objective_label.configure(text='Next: '+HEADINGS[self.stage][1])
        self.colors=game.ui_theme.colors;self.labels=[];self.actions=[]
        self.header(parent)
        self.book=ttk.Notebook(parent,height=380);self.book.pack(fill='both',expand=True,pady=(10,0))
        from ui_layout import ScrollPane
        pages=[ScrollPane(self.book,horizontal=False) for _ in range(3)]
        for page,title in zip(pages,('Your next step','Class & obligations','Chapter trail')):self.book.add(page,text=title)
        self.pages=pages
        self.journey(pages[0].content);self.classroom(pages[1].content);self.chapters(pages[2].content)
        footer=ttk.Frame(game.overlay);footer.pack(side='bottom',fill='x',pady=(5,0),before=game.overlay._scroll_body)
        for label,call in (('Location',game.loc),('Schedule',game.time_manager),('Aperture',game.show_aperture),('Gu',game.show_gu)):
            ttk.Button(footer,text=label,command=call).pack(side='left',padx=(0,4))
        parent.bind('<Configure>',self.resize,add='+')

    def text(self,parent,text,*,small=False,title=False):
        label=ttk.Label(parent,text=text,font='GuTitle' if title else 'GuSmall' if small else 'GuText',
                        foreground=self.colors['muted'] if small else self.colors['fg'],wraplength=390,justify='left')
        label.pack(fill='x',pady=(0,5));self.labels.append(label)
        label.bind('<Configure>',lambda event:label.configure(wraplength=max(120,event.width-2)))
        return label

    def card(self,parent,title):
        outer=ttk.Frame(parent,padding=11,relief='solid',borderwidth=1);outer.pack(fill='x',pady=(0,9))
        self.text(outer,title,small=True);return outer

    def button(self,parent,title,call,primary=False):
        button=ttk.Button(parent,text=title,command=call,style='Primary.TButton' if primary else 'TButton')
        button.pack(fill='x',pady=3);self.actions.append(button);return button

    def header(self,parent):
        g=self.game;s=story.state(g);a=g.academy
        self.text(parent,(g.nm or 'Your character')+' · '+(g.character.get('home_village','') if g.character else ''),title=True)
        self.text(parent,('Ambition: '+story.AMBITIONS[s['ambition']] if s['ambition'] else 'Choose your own direction')+
                  '  ·  '+a['status'],small=True)
        stats=ttk.Frame(parent);stats.pack(fill='x',pady=4)
        elapsed=max(0,int((g.loc_sys.economy_time-a['enrolled'])//DAY))
        for col,(name,value) in enumerate((('ACADEMY DAY',f'{min(360,elapsed+1)} / 360'),('PRIMEVAL STONES',f'{g.loc_sys.primeval_stones:g}'),
                                          ('USABLE ESSENCE',f'{g.gu.energy():.1f}'),('HEALTH',f'{self.health()}/100'))):
            stats.columnconfigure(col,weight=1,uniform='opening')
            box=ttk.Frame(stats,padding=(5,7));box.grid(row=0,column=col,sticky='nsew')
            ttk.Label(box,text=name,font='GuSmall',foreground=self.colors['muted']).pack(anchor='w')
            ttk.Label(box,text=value,font='GuText').pack(anchor='w',pady=(3,0))

    def health(self):
        from field_combat import health
        return health(self.game)

    def journey(self,parent):
        g=self.game;stage=self.stage;s=story.state(g);a=g.academy
        reference,title,body=HEADINGS[stage]
        if stage=='battle':
            self.battle(self.card(parent,title),a['journey']['battle']);return
        self.text(parent,reference,small=True);self.text(parent,title,title=True);self.text(parent,body)
        if g.loc_sys.ttt:self.text(parent,'On the way to '+g.loc_sys.local_place_name(g.loc_sys.ch_plc)+'. Your party marker follows the route.',small=True)
        if g.daily_schedule['orders']:
            active=g.daily_schedule['orders'][0]
            self.text(parent,'Scheduled: '+active['label'],small=True)
            self.button(parent,'Continue the planned journey',lambda:advance(g,7*DAY))
        notice=getattr(g,'academy_notice','') or s['notice']
        if notice:self.text(parent,notice,small=True)
        box=self.card(parent,'YOUR DECISION')
        if stage=='ambition':
            for key,title,description in (('cultivation','Pursue cultivation','Compete for assessments and invest in essence recovery.'),
                    ('independence','Build independence','Secure food and income before seeking greater risks.'),
                    ('influence','Earn clan influence','Build relationships and turn service into opportunity.')):
                self.text(box,description,small=True);self.button(box,title,lambda k=key:choice(g,'ambition',k))
        elif stage=='awakening':
            scenes=('Under the clan pavilion, the candidates wait for the elder.',
                    'A shallow underground river separates you from the flower bank.',
                    'Hope lights gather. Every step reveals the strength of your aptitude.',
                    'Your own primeval sea is about to open.')
            self.text(box,scenes[a['ceremony']]);self.text(box,'Your character’s existing aptitude will be revealed; it is not rerolled.',small=True)
            def awaken():
                from academy import ceremony
                if g.time_busy():return
                g.academy_notice=ceremony(g);panel(g)
            self.button(box,('Enter the cavern','Cross the river','Walk among the flowers','Awaken your aperture')[a['ceremony']],awaken,True)
        elif stage=='inspection':
            self.button(box,'Inspect the primeval sea',g.show_aperture,True)
            if a['inspected']:self.button(box,'Meet the instructor and record your inspection',lambda:plan(g,'academy',label='Academy orientation'),True)
        elif stage=='claim':self.gu_choices(box)
        elif stage=='refinement':
            uid,worm=story.focused_gu(g);spec=g.gu.spec(uid)
            self.text(box,f'{spec["name"]} · Refinement {worm["refinement"]:.1f}% · Essence cost {g.gu.essence_cost(spec,spec["refinement"]["essence"]):g}')
            ttk.Progressbar(box,maximum=100,value=worm['refinement']).pack(fill='x',pady=7)
            self.button(box,'Recover naturally, then refine',lambda:refinement_cycle(g),True)
            self.button(box,'Use a stone if needed, then refine',lambda:refinement_cycle(g,True))
            if s['funding'] is None:self.button(box,'Consider clan sponsorship',lambda:choice(g,'sponsor'))
            self.text(box,'Each attempt takes real time. Unfinished refinement loses ground while you wait.',small=True)
        elif stage in ('report','middle'):
            contest=s['first' if stage=='report' else 'middle'];self.text(box,'The first-place prize is already claimed.' if contest['settled'] else 'First-place prize: '+('20' if stage=='report' else '30')+' stones, subject to clan funds.')
            self.button(box,'Report to the academy elder',lambda:choice(g,'report_first' if stage=='report' else 'report_middle'),True)
        elif stage in ('practice','feeding'):
            uid,_=story.focused_gu(g)
            self.button(box,'Practice your refined Gu' if stage=='practice' else 'Feed the teaching meal at the academy',
                        lambda:plan(g,'use' if stage=='practice' else 'feed',{'uid':uid},place='Clan Academy',label='Academy Gu practical'),True)
            self.button(box,'Recover enough essence for practice',lambda:recover_for_practice(g))
        elif stage=='spar':
            def spar():
                from field_combat import start_spar
                if g.time_busy():return
                g.academy_notice=start_spar(g);panel(g)
            self.button(box,'Begin the supervised spar',spar,True)
            self.button(box,'Visit the academy courtyard',lambda:plan(g,'visit',place='Clan Academy',checkpoint=False))
            self.button(box,'Recover essence before the bout',lambda:plan(g,'rest',{'seconds':HOUR}))
        elif stage=='battle':
            self.battle(box,a['journey']['battle'])
        elif stage=='nurture':
            index=a['lesson']
            if index==1 and not a['practiced']:self.button(box,'Nurture the membrane for one hour',lambda:plan(g,'cultivate',{'seconds':HOUR}),True)
            elif index==2 and not a['rested']:self.button(box,'Recover naturally for one hour',lambda:plan(g,'rest',{'seconds':HOUR}),True)
            else:
                answer={4:'guard',5:'merit'}.get(index)
                self.button(box,'Record the practical with your instructor',lambda:plan(g,'academy',{'answer':answer},label='Record academy practical'),True)
            self.button(box,'Customize your student day',g.time_manager)
        elif stage=='pressure':
            self.button(box,'Yield one stone and keep your training time',lambda:choice(g,'pay'))
            self.button(box,'Challenge the demand in the courtyard',lambda:choice(g,'challenge'),True)
            self.button(box,'Avoid the confrontation · eight hours',lambda:choice(g,'avoid'))
        elif stage=='funding':
            self.text(box,'The treasury steward offers six stones now. Repay eight within thirty days. Missing the date costs trust; repayment remains possible.')
            self.button(box,'Accept the steward’s backing',lambda:choice(g,'sponsor'),True)
            self.button(box,'Rely on your own work and allowance',lambda:choice(g,'independent'))
        elif stage=='market':self.button(box,'Visit the market and compare supplies',lambda:choice(g,'ledger'),True)
        elif stage=='debt':self.button(box,f'Repay {s["debt"]} stones at the clan hall',lambda:choice(g,'repay'),True)
        elif stage=='breakthrough':self.button(box,'Attempt the actual breakthrough',lambda:plan(g,'breakthrough'),True)
        elif stage=='recover':self.button(box,'Travel to treatment and recover for six hours',lambda:plan(g,'recover'),True)
        elif stage=='field':
            if a['lesson']==6:self.button(box,'Form a study circle with available classmates',lambda:plan(g,'academy',label='Arrange supervised fieldwork'),True)
            elif a['field_done']:self.button(box,'Debrief with the instructor',lambda:plan(g,'academy',label='Debrief the field assignment'),True)
            else:
                def mission():
                    from field_combat import student_offer
                    offer=student_offer(g)
                    if offer:plan(g,'mission',{'ident':offer['id']},label='Supervised wolf-trail expedition')
                    else:g.academy_notice='No funded patrol is available. Check the group and clan treasury.';panel(g)
                self.button(box,'Plan the hall → site → hall expedition',mission,True)
                self.button(box,'View the real mission board',g.show_missions)
        elif stage=='group':self.button(box,'Ask the instructor to replace unavailable classmates',lambda:choice(g,'regroup'),True)
        elif stage=='mission':
            self.button(box,'Continue the expedition in Schedule',lambda:advance(g,7*DAY),True)
            self.button(box,'Inspect the contract',g.show_missions)
        elif stage=='examination':
            from field_combat import start_spar
            def final_spar():g.academy_notice=start_spar(g);panel(g)
            self.button(box,'Visit the academy for the final assessment',lambda:plan(g,'visit',place='Clan Academy',checkpoint=False))
            self.button(box,'Begin the final spar',final_spar)
            self.button(box,'Report the final result and graduate',lambda:plan(g,'academy',{'answer':'team'}),True)
        else:
            self.button(box,'Choose a local assignment',g.show_missions,True)
            self.button(box,'Plan cultivation, work and recovery',g.time_manager)
            self.button(box,'Inspect your group',g.show_teams)
            if stage=='livelihood':
                self.weekly_goal(parent)
                self.button(box,'Follow your plan for one week',lambda:advance(g,7*DAY))
                if g.cue>=g.acr:self.button(box,'Attempt breakthrough',lambda:plan(g,'breakthrough'))
        if stage not in ('ambition','awakening','battle'):self.supplies(parent)
        if stage=='livelihood':
            term=min(12,max(0,(g.loc_sys.economy_time-a['enrolled'])//(30*DAY)))
            if term and term not in a['journey']['exams']:
                box=self.card(parent,f'MONTH {term} · OPTIONAL PRACTICAL')
                self.text(box,'A supervised spar can earn the current month’s treasury-funded assessment reward.',small=True)
                self.button(box,'Visit the courtyard / begin the assessment',lambda:courtyard(g))

    def gu_choices(self,parent):
        g=self.game;choices=g.gu.state['school']['choices']
        tree=ttk.Treeview(parent,columns=('gu','food','essence'),show='headings',height=min(6,max(2,len(choices))))
        for name,title,width in (('gu','Available Gu',185),('food','Food supply',125),('essence','Essence',75)):
            tree.heading(name,text=title);tree.column(name,width=width,minwidth=50)
        tribe=g.loc_sys.active_tribe()
        for ident in choices:
            spec=g.gu.data['worms'][ident]
            tree.insert('','end',iid=ident,values=(spec['name'],'Local' if spec['path']==tribe['market'].specialty else 'Imported',g.gu.essence_cost(spec)))
        tree.pack(fill='x',pady=6);self.gu_tree=tree
        info=self.text(parent,'Select a specimen to compare its effect and feeding needs.',small=True)
        def inspect(event=None):
            if not tree.focus():return
            from stat_registry import affinity, describe
            spec=g.gu.data['worms'][tree.focus()];meal=spec['feeding']
            info.configure(text=f"{spec['rarity']} · {affinity(spec['id'])} · {describe(spec['id'])} · "
                           f"Feed {meal['amount']} matching material every {meal['interval_hours']:g} hours.")
        tree.bind('<<TreeviewSelect>>',inspect)
        if choices:first=next(iter(choices));tree.selection_set(first);tree.focus(first);inspect()
        def claim():
            if tree.focus():plan(g,'buy_gu',{'ident':tree.focus(),'academy':True},label='Choose your academy Gu')
        self.button(parent,'Choose the selected academy Gu',claim,True)
        if not choices:self.text(parent,'The grant needs a healthy specimen from actual village stock. Inspect the Gu room for supply problems.',small=True)

    def battle(self,parent,battle):
        g=self.game
        import field_combat as field
        self.text(parent,battle['enemy'])
        self.text(parent,f'You {battle["hp"]}/100  ·  Opponent {battle["enemy_hp"]}/{battle["enemy_max"]}',small=True)
        ttk.Progressbar(parent,maximum=battle['enemy_max'],value=battle['enemy_hp']).pack(fill='x',pady=5)
        movement=field.TELEGRAPHS[battle['round']%3]
        self.text(parent,'Opponent: '+movement+'. '+{'circling':'Keep your balance.',
            'lunging':'A committed attack gives your counter an opening.','recovering':'Consider your readied Gu.'}[movement],small=True)
        controls=ttk.Frame(parent);controls.pack(fill='x');controls.columnconfigure(0,weight=1);controls.columnconfigure(1,weight=1)
        def act(kind):
            if g.time_busy():return
            g.academy_notice=field.turn(g,kind);panel(g)
        for i,(name,kind) in enumerate((('Strike','strike'),('Guard','guard'),('Counter lunge','counter'),
                                       ('Use readied Gu','gu'),('Scout approach','scout'),('Withdraw','retreat'))):
            button=ttk.Button(controls,text=name,command=lambda k=kind:act(k));button.grid(row=i//2,column=i%2,sticky='ew',padx=2,pady=3)
            if kind=='scout' and (battle['round'] or battle['scouted']):button.state(['disabled'])
        for line in battle['log'][-3:]:self.text(parent,line,small=True)

    def supplies(self,parent):
        g=self.game;food=story.food_plan(g)
        if not food:return
        box=self.card(parent,'YOUR NEXT SEVEN DAYS')
        self.text(box,f'{food["held"]:,} feeding materials · about {food["days"]:.1f} days of meals',small=True)
        self.text(box,food['name'],small=True)
        if food['missing']:
            self.button(box,f'Buy {food["missing"]:,} units from the real market',lambda:plan(g,'buy_resource',
                dict(item=food['name'],quantity=food['missing'],buying=True,budget=g.loc_sys.primeval_stones),label='Rebuild the Gu food reserve'))
        else:self.text(box,'A seven-day reserve is covered. Extra Gu will add their own upkeep.',small=True)

    def weekly_goal(self,parent):
        g=self.game;s=story.state(g);box=self.card(parent,'YOUR CHOSEN GOAL')
        if s['ambition']=='cultivation':
            self.text(box,'Reach middle stage, then make your Gu handling reliable.')
            self.text(box,f'Membrane {g.cue:.1f}/{g.acr} · Cultivation step {g.rea}',small=True)
            self.button(box,'Plan four hours of nurture',lambda:plan(g,'cultivate',{'seconds':4*HOUR}))
            uid,worm=story.focused_gu(g)
            if worm:self.button(box,f'Practice your Gu · proficiency {worm["practice"]}/100',lambda:plan(g,'use',{'uid':uid}))
        elif s['ambition']=='independence':
            food=story.food_plan(g)
            self.text(box,'Build a reserve without leaving debts behind.')
            self.text(box,f'Stones {g.loc_sys.primeval_stones:g}/10 · Debt {s["debt"]} · Food reserve {food["days"]:.1f}/14 days' if food else 'Secure a living Gu before planning its supplies.',small=True)
            self.button(box,'Apply for workshop employment',lambda:plan(g,'hire',label='Apply for monthly-paid workshop work'))
        else:
            entry=g.clans['records'][g.academy['home']]
            self.text(box,'Turn successful service into a place in the clan.')
            self.text(box,f'Clan relation {entry["relation"]}/25 · Lifetime merit {entry["merit"]}/10',small=True)
            self.button(box,'Visit your clan relations',g.sects)
        network=g.loc_sys.caravans;home=g.academy['home']
        arrivals=sorted((ship['arrival_day'] for ship in network.shipments.values()
                         if (ship['source'] if ship['stage']=='Returning' else ship['target'])==home
                         and ship['stage'] in ('Preparing','Traveling','Returning')))
        self.text(box,(f'Next funded supply journey: about {max(0,arrivals[0]-network.day)} days.' if arrivals
                       else 'No funded supply journey is currently inbound. Check local production and discovery assignments.'),small=True)

    def classroom(self,parent):
        g=self.game;s=story.state(g);tribe=story.home(g);pop=tribe['market'].population
        box=self.card(parent,'YOUR CLASS CONTENDERS')
        self.text(box,'These are living students from your own clan. Their aptitude and family backing affect the dated assessment competition.',small=True)
        for rival in s['rivals']:
            person=pop.resident(rival['serial'])
            if person is None:continue
            from cultivation import grade
            remaining=max(0,rival['first_due']-g.loc_sys.economy_time)/HOUR
            self.text(box,person['name']+f' · {grade(rival["aptitude"])} grade',small=False)
            self.text(box,('Family backed' if rival['funded'] else 'Limited family support')+
                      (f' · Refinement assessment in {remaining:.0f}h' if remaining else ' · Assessment date reached'),small=True)
        if not s['rivals']:self.text(box,'No suitable local student is available. No replacement resident is invented.',small=True)
        office=self.card(parent,'STANDING & OBLIGATIONS')
        self.text(office,s['office'] or 'Academy student')
        self.text(office,f'Weekly allowance: up to {story.allowance(g)} stones from the clan treasury.',small=True)
        self.text(office,'Refinement prize: '+('Claimed by you' if s['first']['winner']=='player' else 'Another student' if s['first']['settled'] else 'Open'),small=True)
        if s['debt']:
            left=(s['debt_due']-g.loc_sys.economy_time)/DAY
            self.text(office,f'{s["debt"]} stones owed · '+(f'{left:.1f} days left' if left>0 else 'Overdue'),small=True)
            self.button(office,'Repay the treasury',lambda:choice(g,'repay'))
        elif s['funding']:self.text(office,'No outstanding sponsorship debt.',small=True)
        elif g.academy['status']=='Student':
            self.button(office,'Accept six-stone sponsorship · repay eight',lambda:choice(g,'sponsor'))
            self.button(office,'Choose independent support',lambda:choice(g,'independent'))
        if s['pressure_outcome']:self.text(office,s['pressure_outcome'],small=True)
        box=self.card(parent,'RECENT CONSEQUENCES')
        for row in s['history'][-5:]:self.text(box,row['text'],small=True)

    def chapters(self,parent):
        self.text(parent,'The novel provides the order of the lessons; your character provides the life. Personal advantages and crimes from Fang Yuan’s biography are not forced onto you.',small=True)
        tree=ttk.Treeview(parent,columns=('chapter','title'),show='headings',height=10)
        tree.heading('chapter',text='Novel chapter');tree.column('chapter',width=95,minwidth=80,stretch=False)
        tree.heading('title',text='Your academy journey');tree.column('title',width=330,minwidth=100)
        for index,(chapter,key,title,body) in enumerate(story.CHAPTERS):tree.insert('','end',iid=str(index),values=(chapter,title))
        tree.pack(fill='x',pady=8);detail=self.text(parent,'Select a chapter to see the gameplay connection.')
        tree.bind('<<TreeviewSelect>>',lambda event:detail.configure(text=story.CHAPTERS[int(tree.focus())][3]) if tree.focus() else None)
        self.text(parent,'Sponsorship terms, formal contender dates and the supervised study-circle patrol are game adaptations. Feeding retains your chosen path/rank/rarity resource rules.',small=True)

    def resize(self,event=None):
        for label in self.labels:
            if label.winfo_exists():label.configure(wraplength=max(180,label.master.winfo_width()-24))
