"""Saved awakening ceremony and practical first-year academy curriculum."""
from clans import clan_key, ensure_clans, sync_legacy
from clan_offices import occupied_time
from cultivation import aptitude, grade
from economy import DAY, resource

LESSONS = (
    ('Look inward', 'Your aperture is a spherical space. The light membrane holds the primeval sea. Open Aperture and inspect the sea and its capacity line.'),
    ('Nurture the wall', 'Assign Nurture aperture in Schedule and spend one hour practicing. Sea level and wall progress are different quantities.'),
    ('Recover primeval essence', 'Schedule rest to replenish essence naturally. Absorbing a primeval stone is faster and spends an actual stone; it can also be planned.'),
    ('Arrange a student day', 'Classes and practice take time. Sleep, meals and rest still need space. Set the student schedule, then use time controls to cultivate.'),
    ('Gu handling and martial fundamentals', 'Claim an available Rank 1 academy Gu and its feeding materials. The academy draws 80% from local production and 20% from village inventory. Refine it, feed Common materials of its path and rank, and practice its combat effect. Then answer the footwork exercise: protect your guard and balance.'),
    ('Clan stores and contribution', 'Clan resources are finite. Contribution is spendable, while lifetime merit records service. Students first practice accounting before taking paid field contracts.'),
    ('Form a study group', 'Work with four living classmates or junior Gu Masters. Keep their names and identities: your group can continue together after graduation.'),
    ('Supervised village assignment', 'Your five-person group performs a real village delivery or workshop duty. Materials leave your inventory; the clan pays the small reward from its treasury.'),
    ('Year-end assessment', 'Complete your academy year, reach at least Rank 1 middle stage, and pass the assessment. Graduates enter clan mission service in groups.'),
)
STUDENT_PLAN = [3]*6+[4]+[2]*4+[0]*6+[2]*4+[4]+[0]*2


def legacy():
    return dict(status='Legacy',ceremony=4,lesson=len(LESSONS),home=None,enrolled=0,
                inspected=False,practiced=0,rested=0,field_done=False,graduated=0)


def begin(game):
    game.gu.begin_school()
    tribe = game.loc_sys.active_tribe()
    game.academy = dict(status='Ceremony',ceremony=0,lesson=0,
                        home=clan_key(game.cur_loc,tribe['name']),enrolled=int(game.loc_sys.economy_time),
                        inspected=False,practiced=0,rested=0,field_done=False,graduated=None)
    if game.loc_sys.caravans.world_active:
        from field_combat import initial
        game.academy['journey'] = initial()
    game.aperture = {'awakened':False,'essence':0.0}
    game.loc_sys.cur_plc = 'Clan Hall'; game.loc_sys.place = 'Clan Hall'
    game.hours = STUDENT_PLAN[:]; game.loc_sys.dtp = game.hours
    game.dct,game.dwt = 8,0
    ensure_clans(game)
    game.player_planner.enable('Academy day')
    if 'journey' in game.academy:
        from opening_story import initialize
        game.academy['opening']=initialize(game)


def restricted(game):
    return game.academy['status'] in ('Ceremony','Student')


def ceremony(game):
    state = game.academy
    if state['status'] != 'Ceremony': return 'Your ceremony has already been recorded.'
    state['ceremony'] += 1
    if state['ceremony'] == 4:
        game.aperture.update(awakened=True,essence=float(aptitude(game)))
        state.update(status='Student',enrolled=int(game.loc_sys.economy_time))
        state.update(inspected=False,practiced=0,rested=0)
        game.refresh_stats()
        return f"Your aperture opens: {grade(aptitude(game))} grade, {aptitude(game)}% primeval sea. You are now a Rank 1 initial-stage academy student."
    return ('The academy elder leads the candidates beneath the clan pavilion.',
            'You cross the shallow underground river and reach the flower-covered bank.',
            'Points of Hope Gu light gather as you walk. Pressure increases; your fixed aptitude determines the outcome.')[state['ceremony']-1]


def context(game):
    local = game.loc_sys
    tribe = local.active_tribe()
    if local.ttt or local.cur_plc != 'Clan Academy' or tribe is None:
        return None,'Travel to the Clan Academy before attending lessons.'
    key = clan_key(local.place_coord,tribe['name'])
    if game.academy['home'] is not None and key != game.academy['home']:
        return None,'Return to your home academy for this course.'
    if ensure_clans(game)['member'] != key:
        return None,'You must belong to the teaching clan.'
    host = tribe['market'].population.officeholder('Academy elder')
    if host is None: return None,'The academy elder office is vacant.'
    return (key,tribe,host),''


def attend(game, answer=None):
    from field_combat import active
    if active(game): return 'Finish the encounter in your Journal before attending class.'
    state = game.academy
    if state['status'] != 'Student': return 'You are not enrolled in the introductory academy course.'
    ctx,message = context(game)
    if ctx is None: return message
    key,tribe,host = ctx; index = state['lesson']
    if index == 0 and not state['inspected']: return 'Open Aperture first and inspect its sea.'
    if index == 1 and not state['practiced']: return 'Schedule one hour of Nurture aperture first.'
    if index == 2 and not state['rested']: return 'Practice recovering essence in Aperture first.'
    if index == 3:
        from player_schedule import warning
        if warning(game.player_planner.state['slots']):return 'Set a balanced daily routine with six hours of sleep and two hours of meals.'
    if index == 4 and answer != 'guard': return 'The instructor corrects your stance: keep your guard and balance while stepping out of reach.'
    if index == 4 and game.gu.state['school']['required'] and not all(game.gu.state['school'][key] for key in ('claimed','refined','fed','used')):
        return 'Visit the Gu room: obtain your free Gu, refine its will, feed it and practice its ability before this assessment.'
    if index == 4 and state.get('journey') and not state['journey']['sparred']:
        return 'Pass the supervised spar in your Journal before the handling assessment.'
    if index == 5 and answer != 'merit': return 'Contribution can be spent; lifetime merit remains as a record. Try the accounting exercise again.'
    if index == 6 and not game.teams.student_group(key): return 'No four suitable living teammates are available for the study group.'
    if index == 7:
        if state.get('journey'):
            if not state['field_done']:
                return 'Visit the Mission Board, complete the supervised wolf-trail patrol and return there to report. Your Journal guides the round trip.'
            state['lesson'] += 1
            game.refresh_stats()
            return 'Field clearance earned. Take supervised Rank 1 local contracts during your academy year; return for the year-end assessment.'
        ready,message = game.teams.ready(key)
        if not ready: return message+' Return to the group lesson to replace missing teammates.'
        pop = tribe['market'].population
        group = 'Food path' if pop.food+1000 <= pop.total*90 else 'Wood path'
        name = resource(group)['item']; item = next((i for i in game.user_items if i['item'] == name),None)
        quantity = 1000 if group == 'Food path' else 250
        if item is None or item['amount'] < quantity: return f'Bring {quantity:,} units of {name} for the supervised assignment.'
        if tribe['market'].primeval_stones < 2: return 'The treasury cannot currently fund the two-stone student reward.'
        item['amount'] -= quantity; tribe['market'].primeval_stones -= 2
        game.loc_sys.primeval_stones += 1; pop.household_stones += 1
        if group == 'Food path': pop.food += 1000
        else: game.teams.villages[key]['security'] = min(100,game.teams.villages[key]['security']+5)
        occupied_time(game,4*3600)
        state['field_done'] = True; game.teams.player['completed'] += 1; game.teams.player['cohesion'] += 5
        entry = game.clans['records'][key]; entry['contribution'] += 2; entry['merit'] += 2
    elif index == 8:
        if game.loc_sys.economy_time-state['enrolled'] < 360*DAY: return 'Your academy year is not finished. Study in thirty-day terms or advance the calendar.'
        if game.rea < 2: return 'The assessment requires at least Rank 1 middle stage. Nurture your initial wall, then use Breakthrough.'
        if state.get('journey') and 12 not in state['journey']['exams']:
            return 'Pass the final academy spar in your Journal before the year-end assessment.'
        if answer != 'team': return 'Correct answer: protect the group, verify the assignment and report to the issuer.'
        state.update(status='Graduated',graduated=int(game.loc_sys.economy_time))
        if game.teams.player:
            game.teams.player['name'] = (game.nm or 'Graduate')+' group'
    if index != 7: occupied_time(game,3600)
    entry = game.clans['records'][key]
    entry['people'][host['id']] = min(100,entry['people'].get(host['id'],0)+1)
    state['lesson'] += 1; sync_legacy(game); game.refresh_stats()
    return 'Graduated: your study group can now take clan missions.' if state['status'] == 'Graduated' else f'Lesson recorded: {LESSONS[index][0]}.'


def study(game, background=False):
    ctx,message = context(game)
    if ctx is None: return message
    if game.academy['status'] != 'Student': return 'The introductory course is already finished.'
    remaining = 360*DAY-(game.loc_sys.economy_time-game.academy['enrolled'])
    if remaining <= 0: return 'The year-end assessment is available. Complete the practical lessons and your first breakthrough.'
    if background:
        game.close_overlay()
        game.request_time(min(30*DAY,remaining),on_complete=game.show_journal if game.academy.get('journey') else game.show_academy)
        return 'Studying a term using your daily plan.'
    game.dtime(min(30*DAY,remaining))
    return 'Studied a term using your daily plan. Inspect your aperture and resolve completed walls before further cultivation.'


def replace_classmates(game):
    from field_combat import active, injured
    if active(game): return 'Finish or retreat from the encounter before changing your study group.'
    ctx, message = context(game)
    if ctx is None: return message
    if game.academy['status'] != 'Student' or game.academy['lesson'] < 6:
        return 'Study-group introductions are part of the academy group lesson.'
    if game.missions.active: return 'Finish or abandon your contract before changing its assigned group.'
    party = game.teams.player
    if party and party['clan'] == ctx[0] and set(party['members']).intersection(injured(game,ctx[0])):
        return 'Let injured classmates recover before arranging another expedition.'
    return ('Study group re-formed with four ready local Gu Masters.' if game.teams.student_group(ctx[0])
            else 'No four suitable classmates are available. Check local Gu food and current duties.')


def panel(game):
    if game.academy.get('opening'):
        from opening_ui import panel as opening_panel
        return opening_panel(game,academy=True)
    import tkinter as tk
    from tkinter import ttk
    from gameplay_ui import wrapped, table
    state = game.academy
    parent = game.open_overlay('AWAKENING & CLAN ACADEMY',scroll=True)
    notice = getattr(game,'academy_notice','')
    def act(call):
        result=call()
        if result is None:return
        game.academy_notice = result
        if state.get('journey') and state['status'] != 'Ceremony': game.show_journal()
        else: panel(game)
    if state['status'] == 'Ceremony':
        scenes = ('     [ CLAN PAVILION ]\n        /^^^^^^\\\n        | [] [] |\n        |______|\n           v\n    Underground spirit spring',
                  '    Candidates       Flower bank\n      o o o             * * *\n  ____|_|_|_____     ___*_*_*___\n  ~~~~~~~~~~~~~~     ~~~~~~~~~~~\n  ~~~ shallow underground river ~~~',
                  '  Hope lights:  .  *  .   *\n                  \\ | /\n                    @\n                  / | \\\n  Walk into the flower sea; feel its pressure.',
                  '      . * . * .\n    .  opening  .\n   .  aperture   .\n    .  * . * .  .')
        art = tk.Text(parent,height=13,width=55,font=('Courier New',11),borderwidth=0)
        art.pack(fill='x',pady=10); art.insert('1.0',scenes[state['ceremony']]); art.configure(state='disabled')
        wrapped(parent,text='The ceremony reveals your chosen or randomly resolved talent. Clicking cannot reroll it.\n'
                'Hope Gu open your aperture. Afterwards, the academy Gu room teaches ownership, refinement, feeding and use.').pack(fill='x',pady=8)
        wrapped(parent,text=notice).pack(fill='x',pady=8)
        ttk.Button(parent,text=('Enter the cavern','Cross the river','Walk among the flowers','Awaken aperture')[state['ceremony']],
                   command=lambda:act(lambda:ceremony(game))).pack(anchor='w',pady=10)
        return
    elapsed = max(0,int((game.loc_sys.economy_time-state['enrolled'])//DAY))
    wrapped(parent,text=f"{state['status']} | Academy year: {min(elapsed,360)}/360 days | Practical lessons: {state['lesson']}/{len(LESSONS)}").pack(fill='x')
    if state['status'] in ('Graduated','Legacy'):
        wrapped(parent,text='Introductory instruction is complete. Visit your clan for advanced training, group missions and treasury rewards.').pack(fill='x',pady=12)
        ttk.Button(parent,text='Groups & village assignments',command=game.show_teams).pack(anchor='w',pady=5)
        ttk.Button(parent,text='Inspect aperture',command=game.show_aperture).pack(anchor='w',pady=5)
        return
    footer = ttk.Frame(parent); footer.pack(side='bottom',fill='x')
    index = state['lesson']; title,text = LESSONS[index]
    if state.get('journey') and index == 7:
        title,text = 'Supervised field patrol', 'Accept the wolf-trail patrol at the Mission Board. Walk to the site with your classmates, resolve combat automatically and return to report. Then debrief with your instructor.'
    wrapped(parent,text=title,font=('Courier New',14)).pack(fill='x',pady=8)
    wrapped(parent,text=text).pack(fill='x',pady=8)
    ctx,message = context(game)
    wrapped(parent,text=f"Instructor: {ctx[2]['name']}" if ctx else message).pack(fill='x',pady=5)
    lessons = table(parent,('lesson','status'),6)
    lessons.heading('lesson',text='Academy curriculum'); lessons.column('lesson',width=460)
    lessons.heading('status',text='Record'); lessons.column('status',width=120)
    for i,(name,_) in enumerate(LESSONS):
        lessons.insert('','end',values=(name,'Completed' if i < index else 'Current' if i == index else 'Later'))
    wrapped(footer,text=notice).pack(fill='x',pady=5)
    buttons = ttk.Frame(footer); buttons.pack(fill='x',pady=5)
    ttk.Button(buttons,text='Aperture',command=game.show_aperture).pack(side='left',padx=3)
    ttk.Button(buttons,text='Gu room',command=game.show_gu).pack(side='left',padx=3)
    ttk.Button(buttons,text='Visit Academy',command=lambda:game.visit_clan_office(game.loc_sys.active_tribe(),'Clan Academy')).pack(side='left',padx=3)
    def start_study():
        message = study(game,background=True)
        if not game.time_busy():
            game.academy_notice = message
            panel(game)
    ttk.Button(buttons,text='Study 30 days',command=start_study).pack(side='left',padx=3)
    choices = [('Keep guard and balance','guard'),('Rush with eyes closed','rush')] if index == 4 else [('Spend contribution; retain merit','merit'),('Spend both records','both')] if index == 5 else [('Protect team and report','team'),('Ignore teammates','alone')] if index == 8 else [('Complete this lesson',None)]
    for label,answer in choices:
        ttk.Button(footer,text=label,command=lambda a=answer:act(lambda:game.plan_action('academy',{'answer':a}))).pack(anchor='w',pady=3)
    if index >= 6:
        ttk.Button(footer,text='Replace missing classmates',command=lambda:act(lambda:replace_classmates(game))).pack(anchor='w',pady=3)
    if state.get('journey'):
        ttk.Button(buttons,text='Journal / next objective',command=game.show_journal).pack(side='left',padx=3)
