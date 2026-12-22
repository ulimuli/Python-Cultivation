"""Embedded text/table panels for contracts and physical trade routes."""
import tkinter as tk
from tkinter import ttk

from economy import DAY


def exchange_panel(game):
    from clan_exchange import offers, redeem
    panel = game.open_overlay('CLAN CONTRIBUTION EXCHANGE')
    rows, summary = offers(game)
    wrapped(panel, text=summary).pack(fill='x', pady=6)
    wrapped(panel, text='Earn contribution through clan assignments. Exchange it for actual stones or material stocks; lifetime merit remains. '
            'Village feeding and household reserves stay with the clan.').pack(fill='x', pady=6)
    footer = ttk.Frame(panel); footer.pack(side='bottom', fill='x')
    columns = ('item', 'rank', 'stock', 'points', 'owned')
    tree = table(panel, columns, 12)
    for column, title, width in zip(columns, ('Reward', 'Rank', 'Available', 'Contribution / unit', 'Yours'), (350, 50, 80, 170, 70)):
        tree.heading(column, text=title, command=lambda c=column: sortable(tree, c, c != 'item'))
        tree.column(column, width=width, minwidth=40)
    for row in rows:
        tree.insert('', 'end', iid=row['id'], values=(row['label'], row['rank'], row['stock'], row['points'], row['owned']))
    wrapped(footer, text=getattr(game, 'exchange_notice', '')).pack(fill='x', pady=5)
    def act(count):
        game.exchange_notice = redeem(game, tree.focus(), count)
        game.output.insert('end', game.exchange_notice+'\n')
        exchange_panel(game)
    buttons = ttk.Frame(footer); buttons.pack(fill='x', pady=8)
    ttk.Button(buttons, text='Redeem 1', command=lambda: act(1)).pack(side='left', padx=4)
    ttk.Button(buttons, text='Redeem max', command=lambda: act(None)).pack(side='left', padx=4)
    ttk.Button(buttons, text='Back to village', command=game.loc).pack(side='left', padx=4)
    game.exchange_tree = tree


def assignment_name(job):
    # Keep old saved task identifiers, while describing work on natural routes.
    return {'Road patrol':'Route patrol','Road repairs':'Crossing upkeep'}.get(job,job)


def teams_panel(game, kind='Gu', offset=0, view='standings', recruit_offset=0):
    from clans import ensure_clans
    from cultivation import rank_of
    parent = game.open_overlay('GROUPS & VILLAGE ASSIGNMENTS',scroll=True)
    here = game.missions.here()
    if here is None:
        wrapped(parent,text='Visit a village clan to inspect its Gu groups and mortal work crews.').pack(fill='x')
        return
    key,tribe = here
    network = game.teams; network.enabled = True; network.activate(game.cur_loc)
    roster = network.roster(tribe['market'],kind)
    party = network.player
    total = roster.total+int(kind=='Gu' and bool(party and party['clan']==key and party.get('created')))
    ledger = network.villages[key]
    footer = ttk.Frame(parent); footer.pack(side='bottom',fill='x')
    wrapped(parent,text=tribe['name']+f' | {total:,} represented {kind.lower()} groups | {ledger["completed"]} assignments completed, {ledger["failed"]} failed').pack(fill='x')
    wrapped(parent,text='Local standings reflect strength and assignments. Higher groups expect stronger cultivation, merit and clan relations. '
            'Reach cultivation Rank 2 to lead your own five-person group.').pack(fill='x',pady=4)
    relation = ensure_clans(game)['records'].get(key,{})
    wrapped(parent,text=f"You: Rank {rank_of(game.rea)} | Merit {relation.get('merit',0)} | Clan relation {relation.get('relation',0)}").pack(fill='x')
    pop = tribe['market'].population
    notebook = ttk.Notebook(parent); notebook.pack(fill='both',expand=True,pady=5)
    standings = ttk.Frame(notebook,padding=5); management = ttk.Frame(notebook,padding=5)
    recruiting = ttk.Frame(notebook,padding=5)
    for tab,label in ((standings,'Local standings'),(management,'Your group'),(recruiting,'Recruit residents')):
        notebook.add(tab,text=label)
    notebook.select({'standings':standings,'manage':management,'recruit':recruiting}[view])
    detail = tk.StringVar(value='Select a group to inspect its roles and joining requirements. Sorting applies to this page.')
    controls = ttk.Frame(standings); controls.pack(side='bottom',fill='x',pady=5)
    details_box(standings,detail,height=5,side='bottom')
    tabs = ttk.Frame(standings); tabs.pack(fill='x',pady=4)
    for label in ('Gu','Mortal'):
        ttk.Button(tabs,text=label+' groups',command=lambda k=label:teams_panel(game,k)).pack(side='left',padx=3)
    columns = ('position','name','score','members','rank','assignment')
    tree = table(standings,columns,7)
    for column,title,width in zip(columns,('Local no.','Group / crew','Standing','Members','Gu rank','Assignment'),(80,250,90,80,95,225)):
        tree.heading(column,text=title,command=lambda c=column:sortable(tree,c,c in ('position','score','members','rank')))
        tree.column(column,width=width,minwidth=50)
    rows = network.rows(key,kind,offset,40)
    tasks = {t['group']:t for t in ledger['tasks'].values()}
    for row in rows:
        assigned = tasks.get(row['id'])
        state = assignment_name(assigned['job']) if assigned else 'Reserved for player' if party and any(p['serial'] in party['members'] for p in row['members']) else 'Village work / available'
        tree.insert('','end',iid=row['id'],values=(row['position'],row['name'],row['score'],len(row['members']),row['rank'],state))
    def select(event=None):
        row = next((r for r in rows if r['id'] == tree.focus()),None)
        if row:
            requirements = row['requirements']
            detail.set(f"No. {row['position']} | {row['completed']} completed / {row['failed']} failed | {row['earned']} stones earned\n"
                       f"Joining: Rank {requirements['rank']}, {requirements['merit']} merit, clan relation {requirements['relation']}.\n"+
                       '\n'.join(f"{p['name']} | Rank {p['rank']} | {p.get('role','member')} | {p['job']}" for p in row['members']))
    tree.bind('<<TreeviewSelect>>',select)
    wrapped(footer,text=getattr(game,'team_notice','')).pack(fill='x',pady=3)
    ttk.Button(controls,text='Previous',state='normal' if offset else 'disabled',command=lambda:teams_panel(game,kind,max(0,offset-40))).pack(side='left')
    ttk.Label(controls,text=f' {offset+1 if rows else 0}–{offset+len(rows)} / {total:,} ').pack(side='left',padx=4)
    ttk.Button(controls,text='Next',state='normal' if offset+40 < total else 'disabled',command=lambda:teams_panel(game,kind,offset+40)).pack(side='left')
    ttk.Button(controls,text='Lower standings',command=lambda:teams_panel(game,kind,max(0,((total-1)//40)*40))).pack(side='left',padx=3)
    def notice(message, tab='manage'):
        game.team_notice = message
        game.output.insert('end',message+'\n')
        teams_panel(game,kind,offset,tab,recruit_offset)
    def join():
        notice(network.join(tree.focus()))
    ttk.Button(controls,text='Join selected group',command=join).pack(side='left',padx=5)
    navigation = ttk.Frame(footer); navigation.pack(fill='x',pady=4)
    ttk.Button(navigation,text='Mission hall',command=game.show_missions).pack(side='left',padx=4)
    ttk.Button(navigation,text='Advance 1 day',command=lambda:(game.dtime(DAY),teams_panel(game,kind,offset,view,recruit_offset))).pack(side='left',padx=4)

    formation = ttk.Frame(management); formation.pack(fill='x',pady=5)
    ttk.Label(formation,text='Group name:').pack(side='left')
    group_name = tk.StringVar(value=party['name'] if party and party['clan'] == key else (game.nm or 'Wanderer')+' group')
    ttk.Entry(formation,textvariable=group_name,width=28).pack(side='left',padx=5)
    ttk.Button(formation,text='Create group [Rank 2]',command=lambda:notice(network.create(group_name.get()))).pack(side='left',padx=3)
    ttk.Button(formation,text='Leave group',command=lambda:notice(network.leave())).pack(side='left',padx=3)
    if party and party['clan'] == key:
        wrapped(management,text=f"{party['name']} | You + {len(party['members'])}/4 teammates | Cohesion {party['cohesion']}/100 | {party['completed']} completed\n"
                f"Your role: {party.get('player_role','member')} | {'You lead this group.' if party.get('created') else 'The resident leader assigns duties.'}").pack(fill='x',pady=5)
    else:
        wrapped(management,text='Join a clan field group after graduation, or create one when you reach Rank 2. Recruit four living Gu Masters and assign their duties before taking group missions.').pack(fill='x',pady=5)
    member_controls = ttk.Frame(management); member_controls.pack(side='bottom',fill='x',pady=5)
    member_tree = table(management,('name','rank','role','job','gu'),6)
    for column,title,width in zip(('name','rank','role','job','gu'),('Member','Rank','Duty','Village job','Working Gu'),(230,55,115,160,300)):
        member_tree.heading(column,text=title,command=lambda c=column:sortable(member_tree,c,c=='rank'))
        member_tree.column(column,width=width,minwidth=45)
    if party and party['clan'] == key:
        for serial in party['members']:
            person = pop.resident(serial)
            if person:
                worms = ', '.join(w.get('name',w.get('template','Gu')) for w in person.get('gu',[]) if not w.get('hungry')) or 'None ready'
                member_tree.insert('','end',iid=str(serial),values=(person['name'],person['rank'],party.get('roles',{}).get(str(serial),'member'),person['job'],worms))
    role = tk.StringVar(value='frontline')
    ttk.Label(member_controls,text='Duty:').pack(side='left')
    ttk.Combobox(member_controls,textvariable=role,values=('leader','frontline','scout','support','defense'),state='readonly',width=12).pack(side='left',padx=4)
    def member_action(action):
        ident = member_tree.focus()
        if not ident: return notice('Select a teammate first.')
        notice(network.set_role(int(ident),role.get()) if action == 'role' else network.dismiss(int(ident)))
    ttk.Button(member_controls,text='Assign duty',command=lambda:member_action('role')).pack(side='left',padx=3)
    ttk.Button(member_controls,text='Dismiss',command=lambda:member_action('dismiss')).pack(side='left',padx=3)
    policy = tk.StringVar(value=party.get('policy','Balanced') if party else 'Balanced')
    ttk.Combobox(member_controls,textvariable=policy,values=('Balanced','Cautious','Ambitious'),state='readonly',width=11).pack(side='left',padx=4)
    ttk.Button(member_controls,text='Set policy',command=lambda:notice(network.set_policy(policy.get()))).pack(side='left',padx=3)
    wrapped(recruiting,text='Group leaders can recruit available residents with fed Gu.').pack(fill='x',pady=4)
    recruit_controls = ttk.Frame(recruiting); recruit_controls.pack(side='bottom',fill='x',pady=5)
    candidates = network.candidates(key,recruit_offset,40)
    candidate_count = network.candidate_count(key)
    recruit_tree = table(recruiting,('id','name','age','rank','job','available'),8)
    for column,title,width in zip(('id','name','age','rank','job','available'),('Resident ID','Name','Age','Rank','Village job','Availability'),(95,235,55,55,170,250)):
        recruit_tree.heading(column,text=title,command=lambda c=column:sortable(recruit_tree,c,c in ('id','age','rank')))
        recruit_tree.column(column,width=width,minwidth=40)
    recruit_tree.configure(displaycolumns=('name','age','rank','job','available'))
    for person in candidates:
        recruit_tree.insert('','end',iid=str(person['serial']),values=(person['serial'],person['name'],person['age'],person['rank'],person['job'],'Available' if person['available'] else person['reason']))
    ttk.Button(recruit_controls,text='Previous',state='normal' if recruit_offset else 'disabled',command=lambda:teams_panel(game,kind,offset,'recruit',max(0,recruit_offset-40))).pack(side='left')
    ttk.Label(recruit_controls,text=f' {recruit_offset+1 if candidates else 0}–{recruit_offset+len(candidates)} / {candidate_count:,} residents ').pack(side='left',padx=4)
    ttk.Button(recruit_controls,text='Next',state='normal' if recruit_offset+40<candidate_count else 'disabled',command=lambda:teams_panel(game,kind,offset,'recruit',recruit_offset+40)).pack(side='left')
    def recruit():
        ident = recruit_tree.focus()
        notice(network.recruit(int(ident)) if ident else 'Select a resident first.','recruit')
    ttk.Button(recruit_controls,text='Recruit selected',command=recruit).pack(side='left',padx=6)
    game.team_tree = tree
    game.group_member_tree = member_tree
    game.group_recruit_tree = recruit_tree


def sortable(tree, column, numeric=False, reverse=False):
    rows = [(tree.set(item, column), item) for item in tree.get_children()]
    rows.sort(key=lambda pair: float(pair[0]) if numeric else pair[0].casefold(), reverse=reverse)
    for index, (_, item) in enumerate(rows):
        tree.move(item, '', index)
    tree.heading(column, command=lambda: sortable(tree, column, numeric, not reverse))


def wrapped(parent, **options):
    label = ttk.Label(parent, wraplength=680, justify='left', **options)
    parent.bind('<Configure>', lambda event: label.configure(wraplength=max(200, event.width-30)), add='+')
    return label


def table(parent, columns, height):
    frame = ttk.Frame(parent)
    frame.pack(fill='both', expand=True, pady=5)
    tree = ttk.Treeview(frame, columns=columns, show='headings', height=height)
    vertical = ttk.Scrollbar(frame, command=tree.yview)
    horizontal = ttk.Scrollbar(frame, orient='horizontal', command=tree.xview)
    tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
    vertical.pack(side='right', fill='y')
    horizontal.pack(side='bottom', fill='x')
    tree.pack(fill='both', expand=True)
    return tree


def details_box(parent, variable, height=5, side='top'):
    """Keep lengthy manifests and resident details inside the embedded panel."""
    frame = ttk.Frame(parent); frame.pack(side=side,fill='x',pady=4)
    text = tk.Text(frame,height=height,wrap='word',borderwidth=0,padx=6,pady=4)
    scroll = ttk.Scrollbar(frame,command=text.yview)
    text.configure(yscrollcommand=scroll.set)
    scroll.pack(side='right',fill='y'); text.pack(fill='x',expand=True)
    def refresh(*_):
        if text.winfo_exists():
            text.configure(state='normal'); text.delete('1.0','end')
            text.insert('1.0',variable.get()); text.configure(state='disabled')
    token = variable.trace_add('write',refresh)
    text.bind('<Destroy>',lambda event:variable.trace_remove('write',token) if event.widget is text else None)
    refresh()
    return text


def missions_panel(game):
    system = game.missions
    system.expire()
    offers = system.board()
    panel = game.open_overlay('CLAN MISSION BOARD')
    # Reserve the controls before the expanding table so they stay reachable.
    footer = ttk.Frame(panel); footer.pack(side='bottom', fill='x')
    here = system.here()
    heading = here[1]['name'] if here else 'Travel to a village clan to view its contracts.'
    wrapped(panel, text=heading).pack(fill='x')
    wrapped(panel,text='Claim one contract at a time. Travel counts toward the deadline. Return to the issuing hall for payment.').pack(fill='x',pady=4)
    active = system.active
    text = (f"Active: {active['title']} | issuer: {active['clan_name']}\n"
            f"{max(0, (active['deadline']-system.now)/DAY):.1f} days left | {active['reward']} primeval stones reserved\n"
            f"{active['reason']}" if active else 'No active contract. Select a posting to inspect its requirements.')
    details_box(panel,tk.StringVar(value=text),height=3)
    notebook = ttk.Notebook(panel); notebook.pack(fill='both',expand=True,pady=4)
    available = ttk.Frame(notebook,padding=5); underway = ttk.Frame(notebook,padding=5); reports = ttk.Frame(notebook,padding=5)
    for tab,label in ((available,f'Available postings ({len(offers)})'),(underway,'Groups at work'),(reports,'Recent reports')):
        notebook.add(tab,text=label)
    filters = ttk.Frame(available); filters.pack(fill='x',pady=(0,4))
    ttk.Label(filters,text='Assignment type:').pack(side='left')
    kinds = ['All']+sorted({offer['kind'] for offer in offers})
    selected_kind = getattr(game,'mission_filter','All')
    if selected_kind not in kinds: selected_kind = 'All'
    filter_value = tk.StringVar(value=selected_kind)
    chooser = ttk.Combobox(filters,textvariable=filter_value,values=kinds,state='readonly',width=16)
    chooser.pack(side='left',padx=5)
    def filtering(event=None):
        game.mission_filter = filter_value.get(); missions_panel(game)
    chooser.bind('<<ComboboxSelected>>',filtering)
    columns = ('title', 'rank', 'reward', 'merit', 'days')
    tree = table(available, columns, 8)
    for column, title, width in zip(columns, ('Assignment', 'Gu rank', 'Your stones', 'Your merit', 'Days left'),
                                    (320, 65, 125, 105, 85)):
        tree.heading(column, text=title, command=lambda c=column: sortable(tree, c, c != 'title'))
        tree.column(column, width=width, minwidth=40)
    from missions import personal_reward, posting_groups
    for postings in posting_groups(offers):
        offer=postings[0]
        if selected_kind != 'All' and offer['kind'] != selected_kind: continue
        pay,merit,_=personal_reward(game,offer)
        label=offer['title']+(f' ×{len(postings)}' if len(postings)>1 else '')
        tree.insert('', 'end', iid=offer['id'], values=(label, offer['rank'], pay,
                    merit, round((offer['deadline']-system.now)/DAY, 1)))
    detail = tk.StringVar(value='Select a posting for its work, duration, requirements and issuer. NPC groups claim postings as the world advances.')
    def selected(event=None):
        offer = next((o for o in offers if o['id'] == tree.focus()), None)
        if offer:
            needs = f"Bring {offer['quantity']} {offer['item']}. " if 'item' in offer else ''
            duration = f"Work: {offer['duration']} hours. " if offer.get('duration') is not None else ''
            score = f"Group standing needed: {offer['required_score']}. " if offer.get('required_score') else ''
            from cultivation import rank_of
            gap = offer['rank']-rank_of(game.rea)
            risk = ('Above your rank' if gap>0 else 'At your rank' if gap==0 else 'Below your rank')
            pay,merit,size=personal_reward(game,offer)
            detail.set(f"{offer['reward']} stones for {size} · Your share {pay} stones and {merit} merit · "+risk+' · '+offer['reason']+'\n'+needs+duration+score+f"Issued by the {offer['role']}. "+
                       ('Clan members only.' if offer['member'] else 'Trusted outsiders may deliver goods.'))
            if offer.get('kind') in ('watch','patrol','escort','discovery'):
                from field_combat import health
                from opening_story import food_plan
                food=food_plan(game,7)
                gap=f"Food gap in {food['days']:.1f} days" if food and food['missing'] else 'Food covers 7 days'
                ready=game.gu.readiness()[2]
                detail.set(detail.get()+f"\nHealth {health(game)} · {ready} · {gap}")
    tree.bind('<<TreeviewSelect>>', selected)
    details_box(footer,detail,height=4)
    status = wrapped(footer, text=getattr(game, 'mission_notice', ''))
    status.pack(fill='x', pady=4)
    def act(action):
        if action == 'accept':
            if not tree.focus():
                status.configure(text='Select a posting first.')
                return
            message = game.plan_action('mission',{'ident':tree.focus()},label='Mission hall → site → report')
        elif action == 'complete':
            message = game.plan_action('mission',{'ident':system.active['id']}) if system.active else 'No active contract.'
        else:
            message = system.abandon()
        if message is None:return
        game.mission_notice = message
        game.output.insert('end', message+'\n')
        from field_combat import active as encounter_active
        if encounter_active(game):
            game.show_journal(); return
        missions_panel(game)
    buttons = ttk.Frame(footer); buttons.pack(fill='x', pady=5)
    for label, action in (('Accept at hall', 'accept'), ('Report at hall' if (active or {}).get('work_done') else 'Carry out at site', 'complete'), ('Abandon contract', 'abandon')):
        ttk.Button(buttons, text=label, command=lambda a=action: act(a)).pack(side='left', padx=3)
    ttk.Button(buttons, text='Refresh', command=game.show_missions).pack(side='left', padx=3)
    ttk.Button(buttons, text='Groups', command=game.show_teams).pack(side='left', padx=3)
    ttk.Button(buttons, text='Caravans', command=game.show_caravans).pack(side='left', padx=3)
    map_actions = ttk.Frame(footer); map_actions.pack(fill='x', pady=(0,4))
    from territory_ui import panel as land_panel
    ttk.Button(map_actions,text='Field jobs',command=lambda:land_panel(game)).pack(side='right',padx=3)
    def show_on_map(ident):
        if not ident:
            status.configure(text='Select a posting or group to locate it on the map.')
            return
        game.loc_sys.show_mission_on_map(ident)
    def show_selected_on_map():
        if notebook.select() == str(underway):
            task = jobs.get(jobs_tree.focus())
            ident = task.get('offer',{}).get('id',jobs_tree.focus()) if task else None
        else:
            ident = tree.focus()
        show_on_map(ident)
    game.mission_map_button = ttk.Button(map_actions,text='Show selected on location map',command=show_selected_on_map)
    game.mission_map_button.pack(side='left',padx=3)
    ttk.Button(map_actions,text='Show active contract on map',
               command=lambda:show_on_map((system.active or {}).get('id')),
               state='normal' if system.active else 'disabled').pack(side='left',padx=3)
    def visit_hall():
        game.loc()
        game.loc_sys.return_to_mission_hall()
    ttk.Button(map_actions,text='Visit mission hall',command=visit_hall).pack(side='left',padx=3)
    jobs = game.teams.villages.get(here[0],{}).get('tasks',{}) if here else {}
    ledger = game.teams.villages.get(here[0],{}) if here else {}
    wrapped(underway,text=f'{len(jobs)} local groups currently carry out accepted assignments. Their reserved wages are shared among participants.').pack(fill='x',pady=4)
    jobs_tree = table(underway,('group','job','rank','return','reward'),7)
    for column,title,width in zip(('group','job','rank','return','reward'),('Group / crew','Accepted assignment','Rank','Returns day','Stones reserved'),(210,330,60,115,140)):
        jobs_tree.heading(column,text=title,command=lambda c=column:sortable(jobs_tree,c,c in ('rank','return','reward')))
        jobs_tree.column(column,width=width,minwidth=40)
    for ident,job in jobs.items():
        people = [here[1]['market'].population.resident(serial) for serial in job['members']]
        rank = max((person['rank'] for person in people if person),default=0)
        jobs_tree.insert('','end',iid=str(ident),values=(job.get('name',job['group']),job.get('offer',{}).get('title',assignment_name(job['job'])),rank,job['finish_day'],job['escrow']))
    def work_selected(event=None):
        job = jobs.get(jobs_tree.focus())
        if job is None: return
        pop = here[1]['market'].population
        people = [pop.resident(serial) for serial in job['members']]
        roles = job.get('roles',{})
        detail.set(job.get('offer',{}).get('reason',assignment_name(job['job']))+'\n'+
                   '\n'.join(f"{person['name']} | Rank {person['rank']} | {roles.get(str(person['serial']),'member')}" for person in people if person))
    jobs_tree.bind('<<TreeviewSelect>>',work_selected)
    recent = [f"You: {h['result']} — {h['title']} | {h['reason']}" for h in reversed(system.history)]
    recent += [f"{h['group']}: {h['result']} — {assignment_name(h['job'])} | {h['paid']} stones paid" for h in reversed(ledger.get('history',[]))]
    details_box(reports,tk.StringVar(value='\n\n'.join(recent) or 'No assignments reported yet.'),height=14)
    game.mission_tree = tree
    game.npc_mission_tree = jobs_tree


def caravans_panel(game):
    local = game.loc_sys
    network = local.caravans
    network.advance(int(local.economy_time//DAY))
    panel = game.open_overlay('REGIONAL CITIES & CARAVANS')
    footer = ttk.Frame(panel); footer.pack(side='bottom', fill='x')
    wrapped(panel, text=(f"World economy: {len(network.assignments):,} settlements | {len(network.hubs)} regional market cities | {len(network.shipments)} caravans. All settlements run from game start."
                        if network.world_active else 'Legacy trade routes continue between visited villages.')).pack(fill='x', pady=5)
    wrapped(panel, text='@ market city | > caravan. City-owned convoys carry finite goods, Gu, food and primeval stones; trade happens on arrival, then they return home.').pack(fill='x')
    columns = ('a', 'b', 'days', 'danger', 'security', 'delivered', 'lost')
    tree = table(panel, columns, 6)
    for column, title, width in zip(columns, ('Village clan', 'Trading partner', 'Days', 'Risk %', 'Security', 'Delivered', 'Lost'),
                                    (240, 240, 60, 65, 70, 75, 60)):
        tree.heading(column, text=title, command=lambda c=column: sortable(tree, c, c not in ('a', 'b')))
        tree.column(column, width=width, minwidth=35)
    for key, route in sorted(network.routes.items()):
        if route.get('retired'):
            continue
        tree.insert('', 'end', iid=key, values=(route['a'].split(':', 1)[1], route['b'].split(':', 1)[1],
                    route['days'], network.danger(route), network.security(route), route['delivered'], route['lost']))
    convoy_columns = ('id','home','destination','position','stage','goods','gu','stones','cash')
    convoy_tree = table(panel,convoy_columns,5)
    for column,title in zip(convoy_columns,('Caravan','Home city','Destination','Map tile','Stage','Resources','Gu','Purse','Trade cash')):
        convoy_tree.heading(column,text=title,command=lambda c=column: sortable(convoy_tree,c,c in ('id','goods','gu','stones','cash')))
        convoy_tree.column(column,width=95,minwidth=35)
    for ident,shipment in sorted(network.shipments.items(),key=lambda p:int(p[0])):
        convoy_tree.insert('','end',iid=ident,values=(ident,network.hubs.get(shipment['source'],{}).get('name',shipment['source'].split(':',1)[1]),
            shipment['target'].split(':',1)[1],str(network.position(shipment)),network.transit(shipment) or shipment['stage'],shipment['quantity'],
            sum(shipment.get('gu_cargo',{}).values()),shipment.get('purse',0),
            round(shipment.get('revenue',0)-shipment.get('purchase_cost',0),6)))
    detail = tk.StringVar(value='Select a route or caravan to inspect its cargo. Use Show selected journey to follow it on the map.')
    def selected(event=None):
        key = tree.focus()
        if key not in network.routes:
            return
        route = network.routes[key]
        lines = [f"{route['start']} ↔ {route['end']} | next trade muster in {max(0, route['next_dispatch']-network.day)} days"]
        if route.get('hub'):
            lines.append('Home market capital: '+network.hubs[route['hub']]['name'])
        physical = network.local.world_economy.geography.route(tuple(route['start']),tuple(route['end']))
        if physical and physical.get('walls'):
            lines.append('Regional crossings: '+', '.join(wall['name'] for wall in physical['walls']))
        for shipment in network.shipments.values():
            if shipment['route'] == key:
                source = network.market(shipment['source'])
                leader = source.population.resident(shipment['leader'])
                lines.append(f"Convoy #{shipment['id']}: {shipment['stage']} | {shipment['quantity']} {shipment['item']} | arrival day {shipment['arrival_day']}\n"
                             f"Guard leader: {leader['name'] if leader else 'replacement pending'}, Rank {shipment['guard_rank']} | freight escrow {shipment['fee']} primeval stones")
                if transit := network.transit(shipment):
                    lines.append(transit)
                if shipment.get('circuit'):
                    lines.append('Cargo: '+', '.join(f'{count:,} {name}' for name,count in shipment['cargo'].items() if count))
                    lines.append('Gu: '+(', '.join(f"{count} {game.gu.data['worms'][ident]['name']}" for ident,count in shipment['gu_cargo'].items() if count) or 'none'))
                    lines.append(f"Bought {shipment['bought']:,} / sold {shipment['sold']:,} resources; Gu bought {shipment['gu_bought']} / sold {shipment['gu_sold']}")
                    if shipment.get('accounting_known',False):
                        lines.append(f"Sales {shipment.get('revenue',0):,.3f} | Purchases {shipment.get('purchase_cost',0):,.3f} | "
                                     f"Loaded stock cost {shipment.get('cargo_cost',0):,.3f} | Freight {shipment.get('freight_cost',shipment['fee']):,.3f} stones")
                    else:
                        lines.append('Earlier saved journey: original cargo cost unavailable.')
        completed = [entry for entry in network.history[-6:] if 'profit' in entry and entry.get('accounting_known',False)]
        for entry in reversed(completed):
            lines.append(f"Completed caravan #{entry['id']}: circuit margin {entry['profit']:,.3f} stones (returned inventory included); "
                         f"cash result after cargo cost {entry.get('realised_profit',0):,.3f}.")
        detail.set('\n'.join(lines))
    tree.bind('<<TreeviewSelect>>', selected)
    def select_convoy(event=None):
        shipment = network.shipments.get(convoy_tree.focus())
        if shipment and tree.exists(shipment['route']):
            tree.focus(shipment['route']); tree.selection_set(shipment['route']); selected()
    convoy_tree.bind('<<TreeviewSelect>>',select_convoy)
    details_box(footer,detail,height=6)
    buttons = ttk.Frame(footer); buttons.pack(fill='x')
    def highlight():
        route = network.routes.get(tree.focus())
        geo = local.world_economy.geography
        if route is None or geo is None:
            return
        shipment = network.shipments.get(convoy_tree.focus())
        if shipment is None or shipment['route'] != route['id']:
            shipment = next((s for s in network.shipments.values() if s['route'] == route['id']),None)
        start,end = route['start'],route['end']
        if shipment:
            if shipment['source'] != route['a']:
                start,end = end,start
            if shipment['stage'] == 'Returning':
                start,end = end,start
            physical = network._travel_path(route,start,end)
        else:
            physical = geo.route(tuple(start),tuple(end))
        if physical is None:
            return
        game.close_overlay()
        game.show_map_coord(physical['path'][0])
        game.map.tag_configure('trade_route', background='#4d5140')
        game.trade_route_coords = physical['path']
        game.highlight_trade_route()
    ttk.Button(buttons, text='Show selected journey on map', command=highlight).pack(side='left', padx=3)
    ttk.Button(buttons, text='Mission board', command=game.show_missions).pack(side='left', padx=3)
    ttk.Button(buttons, text='Local prices', command=lambda: prices_panel(game)).pack(side='left', padx=3)
    ttk.Button(buttons, text='Refresh', command=game.show_caravans).pack(side='left', padx=3)
    if not network.routes:
        detail.set('No reachable trading partner on this landmass.')
    game.caravan_tree = tree
    game.convoy_tree = convoy_tree


def prices_panel(game):
    here = game.missions.here()
    panel = game.open_overlay('LOCAL RESOURCE PRICES')
    if here is None:
        wrapped(panel,text='Visit a settlement to inspect its market prices.').pack(fill='x',pady=8)
        ttk.Button(panel,text='Caravans',command=game.show_caravans).pack(anchor='w')
        return
    _,tribe = here
    market = tribe['market']
    wrapped(panel,text=tribe['name']+' | Primeval stones per individual resource').pack(fill='x',pady=4)
    wrapped(panel,text='Monthly prices · Buy is what you pay; sell is what the treasury pays you. '
            'Prices update at month end from local supply and demand.').pack(fill='x',pady=4)
    footer = ttk.Frame(panel); footer.pack(side='bottom',fill='x',pady=6)
    columns = ('name','stock','target','need','buy','sell')
    tree = table(panel,columns,14)
    for column,title,width in zip(columns,('Resource','Warehouse','Stock target','Need / day','Buy / unit','Sell / unit'),(440,95,105,100,105,105)):
        tree.heading(column,text=title,command=lambda c=column:sortable(tree,c,c!='name'))
        tree.column(column,width=width,minwidth=50)
    demand = market.demand(1)
    for name,item in sorted(market.goods.items()):
        tree.insert('','end',iid=name,values=(name,item['amount'],market.price_target(name),demand.get(name,0),market.price(name,True),market.price(name,False)))
    wrapped(footer,text=f'Market treasury: {market.primeval_stones:,.3f} primeval stones. Prices shown are the next unit; full orders use their total quote.').pack(fill='x',pady=4)
    ttk.Button(footer,text='Caravans',command=game.show_caravans).pack(side='left',padx=3)
    ttk.Button(footer,text='Mission hall',command=game.show_missions).pack(side='left',padx=3)
    from supply_orders import compare
    ttk.Button(footer,text='Find sellers',command=lambda:compare(game,tree.focus())).pack(side='left')
    def fill():
        name=tree.focus()
        if not name or name not in market.goods:return
        shortage=max(0,demand.get(name,0)*30-market.goods[name]['amount'])
        amount=min(shortage,game.gu.resource_count(market.goods[name]))
        if not amount:
            notice.configure(text='Select a 30-day shortage that you carry.')
            return
        notice.configure(text=game.plan_action('buy_resource',dict(item=name,quantity=amount,buying=False),
                                              label=f'Deliver {amount} units of {name}'))
    ttk.Button(footer,text='Supply shortage',command=fill).pack(side='left')
    notice=ttk.Label(footer)
    notice.pack(side='left')
    ttk.Button(footer,text='Refresh prices',command=lambda:prices_panel(game)).pack(side='left',padx=3)
    game.price_tree = tree
