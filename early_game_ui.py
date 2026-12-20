"""A short objective journal and embedded ASCII encounter panel."""
import tkinter as tk
from tkinter import ttk
import math

from economy import DAY
import field_combat as field


def objective(game):
    school = game.academy
    if school['status'] == 'Ceremony':
        return 'Awaken your aperture', 'Follow the academy elder into the cavern.', 'academy'
    value = field.state(game)
    if value is None:
        return 'Choose your next assignment', 'Visit the mission hall or continue cultivation.', 'missions'
    if field.active(game):
        return 'Resolve the encounter', 'Read the opponent’s movement; fight or withdraw.', 'battle'
    mission = game.missions.active
    if mission and mission.get('student_patrol'):
        return ('Report your patrol' if mission['work_done'] else 'Investigate the wolf trail',
                'Return to the issuing hall.' if mission['work_done'] else 'Walk to the marked site with your group.', 'patrol')
    if field.health(game) < 35 or field.injured(game,school['home']):
        return 'Recover with your group', 'Rest for six hours at the academy or inn.', 'recover'
    index = school['lesson']
    if school['status'] == 'Student' and index >= 7 and not game.missions.active and not game.teams.ready(school['home'])[0]:
        return 'Re-form your study group','Ask your academy instructor for four available, prepared classmates.','group'
    if school['status'] == 'Graduated':
        return 'Begin clan field service', 'Your academy group can take missions. Rank 2 unlocks founding your own group.', 'missions'
    if index == 0:
        return ('Record your aperture inspection','Return to your instructor.','academy') if school['inspected'] else (
            'Inspect your aperture','Open Aperture and examine your sea and membrane.','aperture')
    if index in (1,2):
        done = school['practiced'] if index == 1 else school['rested']
        return ('Record your practical lesson','Return to your instructor.','academy') if done else (
            'Nurture the membrane' if index == 1 else 'Recover primeval essence',
            'Practice for one hour, then return to your instructor.','nurture' if index == 1 else 'rest')
    if index == 3:
        return 'Arrange your student day','Customize your routine in Schedule, then report to the instructor.','academy'
    if index == 4:
        gu = game.gu.state['school']
        for flag,title,detail,action in (
            ('claimed','Choose your first Gu','Visit the academy Gu room. Compare combat effect and food costs.','gu'),
            ('refined','Refine your Gu','Subdue its will. Rest between attempts when essence runs low.','refine'),
            ('fed','Feed your Gu','Use one matching path, rank and rarity material from the reserved starter food.','feed'),
            ('used','Practice your Gu','Activate its effect once to learn the essence cost.','use')):
            if not gu[flag]: return title,detail,action
        if not value['sparred']:
            return 'Pass a supervised spar','Fight at the academy. Watch for lunges and preserve essence.','spar'
        return 'Complete the handling assessment','Tell the instructor how to keep your guard and balance.','academy'
    if index == 5:
        return 'Learn clan contribution','Contribution is spendable; lifetime merit records your service.','academy'
    if index == 6:
        return 'Form your study group','Your instructor will introduce four real, available classmates.','academy'
    if index == 7:
        if school['field_done']:
            return 'Debrief at the academy','Record the patrol and receive supervised field clearance.','academy'
        return 'Accept your first patrol','Visit your home Mission Board with a fed Gu and four ready classmates.','patrol'
    elapsed = max(0,int((field.now(game)-school['enrolled'])//DAY))
    if game.rea < 2 and game.cue >= game.acr:
        return 'Make your first breakthrough','Your initial wall is ready. Use Breakthrough before further training.','breakthrough'
    if elapsed < 360:
        term = elapsed//30
        if term and term not in value['exams']:
            return 'Take your monthly assessment',f'Month {term}: a supervised spar can earn a finite academy prize.','assessment'
        return 'Continue your academy year',f'Day {elapsed}/360. Take supervised local missions, cultivate, or study a term.','term'
    if 12 not in value['exams']:
        return 'Pass the final academy spar','Demonstrate your Gu handling before the year-end assessment.','assessment'
    return 'Take the year-end assessment','Reach Rank 1 middle stage, then report to the academy elder.','academy'


def visit(game, place):
    if field.active(game):
        game.show_journal(); return
    home = game.clans['records'].get(game.academy['home'])
    if not home or tuple(home['coord']) != tuple(game.cur_loc):
        game.academy_notice = 'Return to your home village on the world map first.'
        game.show_journal(); return
    game.loc()
    local = game.loc_sys
    tribe = next(t for t in local.ensure_collections() if t['name'] == home['name'])
    index = local.ensure_collections().index(tribe)
    local.collection_list.selection_clear(0,'end'); local.collection_list.selection_set(index)
    if place == 'site':
        mission = game.missions.active
        if mission:
            from village_missions import place_for_site
            local.choose_mission_destination(place_for_site(mission['id'],mission['local_site'],
                                                           mission['kind'],mission['title']))
    else:
        local.choose_destination(place)
    # Travel remains visible and uses the normal clock. Do not advance it here.


def at_academy(game):
    from academy import context
    return context(game)[0] is not None


def _notice(game, call):
    if game.time_busy(): return
    operation={'report':'mission_report','complete':'mission_work'}.get(getattr(call,'__name__',''))
    if operation and getattr(call,'__self__',None) is game.missions:
        call=lambda:game.plan_action(operation)
    game.academy_notice = call()
    game.output.insert('end',str(game.academy_notice)+'\n')
    game.refresh_stats()
    panel(game)


def rest_until_ready(game):
    from aperture import recovery
    from cultivation import aptitude
    if field.active(game) or game.loc_sys.ttt:
        return 'Finish the encounter or journey before resting.'
    uid = next(iter(game.gu.state['worms']),None)
    if uid is None: return 'Choose your first Gu before planning refinement.'
    spec = game.gu.spec(uid)
    target = game.gu.essence_cost(spec,spec['refinement']['essence'])
    if target > aptitude(game): return 'This refinement needs more essence than your current aperture can hold.'
    seconds = math.ceil(max(0,target-game.gu.energy())/max(1,recovery(game))*3600)
    if not seconds: return 'You already have enough essence for another refinement attempt.'
    return game.plan_action('rest',{'seconds':seconds},label='Recover essence for refinement')


def panel(game):
    if game.academy.get('opening'):
        from opening_ui import panel as opening_panel
        return opening_panel(game)
    from gameplay_ui import wrapped
    from academy import study, replace_classmates, LESSONS
    def action(owner,kind):return game.plan_action('cultivate' if kind=='nurture' else kind)
    parent = game.open_overlay('JOURNAL · FIRST YEAR')
    title,body,next_action = objective(game)
    wrapped(parent,text=title,font=('Courier New',15)).pack(fill='x',pady=(7,3))
    wrapped(parent,text=body).pack(fill='x',pady=4)
    value = field.state(game)
    if value is None or game.academy['status'] == 'Ceremony':
        ttk.Button(parent,text='Continue',command=game.show_academy).pack(anchor='w',pady=10)
        return
    stats = f"Health {field.health(game)}/100 · Essence {game.gu.energy():.1f} · {game.academy['status']} · Lesson {game.academy['lesson']}/{len(LESSONS)}"
    wrapped(parent,text=stats).pack(fill='x',pady=4)
    battle = value['battle']
    if field.active(game):
        _battle(game,parent,battle)
        return
    footer = ttk.Frame(parent); footer.pack(side='bottom',fill='x',pady=8)
    ttk.Button(footer,text='Location map',command=game.loc).pack(side='left',padx=3)
    ttk.Button(footer,text='Gu room',command=game.show_gu).pack(side='left',padx=3)
    ttk.Button(footer,text='Aperture',command=game.show_aperture).pack(side='left',padx=3)
    wrapped(parent,text=getattr(game,'academy_notice','') or value['notice']).pack(fill='x',pady=6)
    actions = ttk.Frame(parent); actions.pack(fill='x',pady=8)
    def button(text,call):
        ttk.Button(actions,text=text,command=call).pack(anchor='w',fill='x',pady=3)
    if game.loc_sys.ttt:
        wrapped(parent,text=f'Walking to {game.loc_sys.local_place_name(game.loc_sys.ch_plc)}. Close this menu and press Play, or finish the journey below.').pack(fill='x')
        def finish_walk():
            seconds = game.loc_sys.trv_r_time
            game.close_overlay()
            game.request_time(seconds,on_complete=game.show_journal)
        button('Finish walking (world continues)',finish_walk)
        return
    if next_action == 'patrol':
        mission = game.missions.active
        if mission and mission.get('student_patrol'):
            if mission['work_done']:
                button('Return to Mission Board',lambda:visit(game,'Mission Board'))
                button('Report and collect your share',lambda:_notice(game,game.missions.report))
            else:
                button('Travel to the wolf trail',lambda:visit(game,'site'))
                button('Investigate at the site',lambda:_notice(game,game.missions.complete))
            button('Abandon patrol',lambda:_notice(game,game.missions.abandon))
        else:
            button('Visit Mission Board',lambda:visit(game,'Mission Board'))
            def accept():
                offer = field.student_offer(game)
                return game.plan_action('mission',{'ident':offer['id']},label='Supervised wolf-trail patrol') if offer else 'No funded student patrol is available. Check your group, clan treasury and guard captain.'
            button('Accept supervised patrol at hall',lambda:_notice(game,accept))
        return
    if next_action == 'recover':
        button('Visit academy',lambda:visit(game,'Clan Academy'))
        button('Plan six-hour recovery',lambda:_notice(game,lambda:game.plan_action('recover')))
        return
    if next_action == 'missions':
        button('Visit Mission Board',lambda:visit(game,'Mission Board'))
        button('Browse contracts',game.show_missions)
        return
    if next_action == 'breakthrough':
        button('Breakthrough',lambda:_notice(game,lambda:game.realms() or 'Breakthrough checked.'))
        return
    button('Visit academy',lambda:visit(game,'Clan Academy'))
    if next_action == 'group':
        button('Replace unavailable classmates',lambda:_notice(game,lambda:replace_classmates(game)))
    elif next_action in ('nurture','rest'):
        button('Nurture 1h' if next_action == 'nurture' else 'Rest 1h',
               lambda:_notice(game,lambda:action(game,next_action)))
    elif next_action == 'aperture': button('Inspect aperture',game.show_aperture)
    elif next_action == 'gu':
        _choices(game,parent)
    elif next_action in ('refine','feed','use'):
        def handle():
            uid = next(iter(game.gu.state['worms']),None)
            if uid is None: return 'Claim an academy Gu first.'
            return game.plan_action(next_action,{'uid':uid})
        button({'refine':'Refine your Gu for 1h','feed':'Feed one matching material','use':'Practice its combat effect'}[next_action],lambda:_notice(game,handle))
        button('Rest until refinement is ready',lambda:_notice(game,lambda:rest_until_ready(game)))
        button('Absorb one stone (30m; preserves refinement momentum)',lambda:_notice(game,lambda:action(game,'stone')))
    elif next_action == 'spar':
        button('Begin supervised spar',lambda:_notice(game,lambda:field.start_spar(game)))
        button('Rest 1h before sparring',lambda:_notice(game,lambda:action(game,'rest')))
    elif next_action == 'assessment':
        button('Begin academy assessment',lambda:_notice(game,lambda:field.start_spar(game)))
        button('Rest 1h before the assessment',lambda:_notice(game,lambda:action(game,'rest')))
        button('Supervised local missions',game.show_missions)
    elif next_action == 'term':
        button('Supervised local missions',game.show_missions)
        button('Breakthrough',lambda:_notice(game,lambda:game.realms() or 'Breakthrough checked.'))
        def term():
            message = study(game,background=True)
            if not game.time_busy(): _notice(game,lambda:message)
        button('Study a term (up to 30 days)',term)
    else:
        index = game.academy['lesson']
        answer = {4:'guard',5:'merit',8:'team'}.get(index)
        button('Answer the instructor' if answer else 'Record this practical lesson',
               lambda:_notice(game,lambda:game.plan_action('academy',{'answer':answer})))
        button('Academy curriculum',game.show_academy)


def _choices(game,parent):
    from gameplay_ui import wrapped
    choices = game.gu.state['school']['choices']
    wrapped(parent,text='Choose one living specimen. Your first refined Gu becomes your vital Gu. '
            'Starter food is finite; compare upkeep before choosing.').pack(fill='x',pady=5)
    grid = ttk.Frame(parent); grid.pack(fill='x',pady=5)
    tribe = game.loc_sys.active_tribe()
    for index,ident in enumerate(choices):
        spec = game.gu.data['worms'][ident]
        food = game.gu.food_resource(spec)
        from stat_registry import profile
        buff = profile(ident).role
        cost = food['value']*spec['feeding']['amount']*24/spec['feeding']['interval_hours']
        native = bool(tribe and spec['path'] == tribe['market'].specialty)
        text = (f"{spec['name']} · {spec['rarity']}\n{buff} · {spec['path']}\n"
                f"{cost:.2f} stones/day base · {'Local' if native else 'Imported'} food")
        ttk.Button(grid,text=text,command=lambda key=ident:_notice(game,lambda:game.plan_action('buy_gu',{'ident':key,'academy':True}))).grid(
            row=index//2,column=index%2,sticky='ew',padx=3,pady=3)
    grid.columnconfigure(0,weight=1); grid.columnconfigure(1,weight=1)
    if not choices:
        wrapped(parent,text='No academy selection is available. Visit the Gu room to inspect the actual village stock.').pack(fill='x')


def _battle(game,parent,battle):
    from gameplay_ui import wrapped
    movement = field.TELEGRAPHS[battle['round'] % 3]
    art = ('    o          o\n   /|\\   vs   /|\\\n   / \\        / \\' if battle['mode'] == 'spar' else
           '  YOU + FOUR CLASSMATES      WOLF TRAIL\n       o o o o o             /\\__/\\\n       /|/|/|/|/|           ( o  o )\n       / / / / /            /    \\')
    text = tk.Text(parent,height=5,font=('Courier New',11),bg='#17201b',fg='#d9ddc8',relief='flat')
    text.pack(fill='x',pady=8); text.insert('1.0',art); text.configure(state='disabled')
    wrapped(parent,text=f"{battle['enemy']} · Enemy health {battle['enemy_hp']}/{battle['enemy_max']}\n"
                        f"You: {battle['hp']}/100 · Opponent is {movement}.").pack(fill='x',pady=5)
    hint = {'circling':'Guard conserves health; a strike puts pressure on the opponent.',
            'lunging':'A committed lunge gives your counter an opening.',
            'recovering':'This is a chance to activate your readied Gu.'}[movement]
    wrapped(parent,text=hint).pack(fill='x',pady=3)
    log = tk.Text(parent,height=6,wrap='word',bg='#17201b',fg='#d9ddc8',relief='flat')
    log.pack(fill='both',expand=True,pady=5)
    log.insert('1.0','\n'.join(battle['log']) or 'The encounter begins. Your first action will advance the clock.')
    log.configure(state='disabled')
    controls = ttk.Frame(parent); controls.pack(fill='x',pady=8)
    for index,(label,choice) in enumerate((('Strike','strike'),('Guard','guard'),('Counter lunge','counter'),
                                         ('Use readied Gu','gu'),('Retreat','retreat'),('Scout approach','scout'))):
        button = ttk.Button(controls,text=label,command=lambda c=choice:_notice(game,lambda:field.turn(game,c)))
        button.grid(row=index//3,column=index%3,sticky='ew',padx=3,pady=3)
        if choice == 'scout' and (battle['round'] or battle['scouted']): button.configure(state='disabled')
    for index in range(3): controls.columnconfigure(index,weight=1)
