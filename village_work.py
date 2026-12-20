"""Workshop drawers backed by the existing employment and population ledgers.

Reading these panels never advances the economy, creates workers, or pays wages.
Actual attendance accrues claims; the shared calendar settles them monthly.
"""
from collections import Counter
from tkinter import ttk

from clan_offices import BY_ROLE


ROLE_DUTIES = {
    'Farmer': ('Fields', 'Farming'),
    'Gu farmer': ('Fields', 'Tending resource fields'),
    'Artisan': ('Workshops', 'Crafting'),
    'Gu artisan': ('Workshops', 'Gu material work'),
    'Laborer': ('Quarry and timber yard', 'Laboring'),
    'Servant': ('Service court and mealhouse', 'Serving households'),
    'Merchant': ('Neighborhood market', 'Trading'),
    'Militia soldier': ('Guard post and training yard', 'Guard duty'),
    'Gu guard': ('Guard post and training yard', 'Guard duty'),
    'Resource keeper': ('Resource enclosure', 'Tending resources'),
    'Academy student': ('Clan Academy', 'Academy lessons and training'),
}


def _tribe(local, tribe=None):
    # active_market() catches up production. Inspection must only read a ledger.
    if tribe is not None:
        return tribe
    callback = getattr(local, 'active_tribe', None)
    return callback() if callback else None


def _hours_text(hours):
    ranges = []
    for hour in hours:
        if ranges and ranges[-1][1] == hour:
            ranges[-1] = ranges[-1][0], hour+1
        else:
            ranges.append((hour, hour+1))
    return ', '.join(f'{start:02}:00–{end:02}:00' for start, end in ranges) or 'None assigned'


def employment_summary(local, tribe=None):
    """Read the same planner categories, treasury and employment flag as wages."""
    tribe = _tribe(local, tribe)
    market = tribe.get('market') if tribe else None
    plan = getattr(local, 'dtp', None) or ()
    hours = tuple(hour for hour, category in enumerate(plan[:24]) if category == 1)
    from employment import quoted_monthly,WORK_MONTH
    contract=getattr(local,'employment',{});job=contract.get('job')
    employed = bool(job)
    game=getattr(local,'game',None)
    wage=job['monthly'] if job else quoted_monthly(game) if game is not None else 1
    at_workplace = bool(tribe and getattr(local, 'cur_col', '') == tribe['name']
                        and getattr(local, 'cur_plc', '') == 'Workplace'
                        and not getattr(local, 'ttt', 0))
    treasury = market.coins if market else 0
    if employed:
        reason = 'You already have a workshop job.'
    elif not at_workplace:
        reason = 'Visit this village’s Workshops to apply.'
    else:
        reason = 'Available: workshop assistant; no skill or cultivation requirement.'
    result=dict(employed=employed, wage=wage, scheduled_hours=hours,
                hours_text=_hours_text(hours), treasury=treasury,
                daily_wages=len(hours)*wage/240,
                accrued_seconds=max(0, getattr(local, 'ct', 0)),
                on_duty=bool(employed and at_workplace and int(getattr(local, 'hour', 0)) in hours),
                can_start=bool(not employed and at_workplace), reason=reason,
                earned=sum(row['units']/WORK_MONTH/1_000_000 for row in contract.get('claims',{}).values()),
                last_paid=contract.get('last_paid',0),payday=contract.get('next_payday'))
    state=getattr(getattr(local,'game',None),'daily_schedule',None)
    if state and state['enabled']:
        from player_schedule import blocks
        slots=local.game.player_planner.current_slots()
        indices=tuple(i for i,slot in enumerate(slots) if slot['kind']=='work')
        ranges=[b for b in blocks(slots) if b['kind']=='work']
        def time(slot):return f'{slot//4:02}:{slot%4*15:02}'
        result.update(scheduled_hours=tuple(i/4 for i in indices),daily_wages=len(indices)/4*wage/240,
                      hours_text=', '.join(f"{time(b['start'])}–{time(b['end'])}" for b in ranges) or 'None assigned')
        phase=(local.hour*3600+local.minute*60+local.second)//900
        active=slots[phase]['kind']=='work' or bool(state['orders'] and state['orders'][0]['op']=='work')
        result['on_duty']=bool(employed and at_workplace and active and not state['paused'])
    return result


def work_summary(local, tribe=None):
    """Exact village job totals and current economic capacity, without ID scans."""
    tribe = _tribe(local, tribe)
    market = tribe.get('market') if tribe else None
    population = getattr(market, 'population', None)
    if population is None:
        return None
    summary = population.summary()
    jobs, available = summary['jobs'], summary['working_jobs']
    rows = []
    for job, count in jobs.items():
        if job not in ROLE_DUTIES and job not in BY_ROLE:
            continue
        place, duty = ((BY_ROLE[job].place, 'Clan office duty') if job in BY_ROLE
                       else ROLE_DUTIES[job])
        rows.append(dict(job=job, total=count, working=available.get(job, 0),
                         place=place, duty=duty))
    rows.sort(key=lambda row: (-row['total'], row['job']))
    return dict(name=tribe['name'], roles=tuple(rows), population=summary['total'],
                workers=sum(row['total'] for row in rows),
                available=sum(row['working'] for row in rows),
                harvest=summary['harvest'], consumption=summary['consumption'],
                food=summary['food'], normal_output=summary['normal_output'],
                specialty=market.specialty, product=market.product['item'],
                production=market.actual_production_label(), treasury=market.coins)


def worksite_summary(life, site, seconds):
    """Inspect one real worksite using compressed cohort and occupancy queries.

    Assigned workers are distinct from people physically here now. Counts at a
    village's employment office can be zero because ordinary residents use their
    distributed district workshops. Output remains a village economic total.
    """
    row, col = site.entrance
    top, left, bottom, right = site.bounds
    bounds = min(top, row), min(left, col), max(bottom, row+1), max(right, col+1)
    assigned = Counter()
    for cohort in life.population.cohorts:
        if cohort.job not in ROLE_DUTIES and cohort.job not in BY_ROLE:
            continue
        assigned[cohort.job] += life.layout.count_work(
            cohort.job, cohort.first, cohort.first+cohort.count, bounds, cohort.status)
    occupancy = life.query(bounds, seconds, width=1, height=1, limit=1)
    activities = Counter()
    for entry in occupancy['occupancy']:
        activities.update(entry['activities'])
    return dict(name=site.name, kind=site.kind, entrance=site.entrance, bounds=bounds,
                assigned=sum(assigned.values()), jobs={job: count for job, count in assigned.items() if count},
                present=occupancy['visible'], activities=dict(activities))


def _message(local, message):
    callback = getattr(local, '_local_message', None)
    if callback:
        callback(message)
    elif getattr(local, 'logger', None) is not None:
        local.logger.insert('end', message+'\n')


def manage_employment(local, start):
    """Employment is a planned visit, with eligibility checked on arrival."""
    op='hire' if start else 'quit_job'
    _message(local,local.game.plan_action(op,{},label='Apply for work' if start else 'Quit job'))
    populate_workplace(local)


def populate_workplace(local):
    """Responsive employment controls and real village production in one drawer."""
    state = employment_summary(local)
    summary = work_summary(local)
    frame = local._local_panel('Workshops')
    status = 'Employed: workshop assistant' if state['employed'] else 'No workshop job'
    ttk.Label(frame, text=status, wraplength=385).pack(fill='x', pady=(0, 4))
    actions = ttk.Frame(frame)
    actions.pack(fill='x', pady=(0, 4))
    hire = ttk.Button(actions, text='Apply for work', command=lambda: manage_employment(local, True))
    hire.pack(side='left', padx=(0, 4))
    hire.configure(state='normal' if state['can_start'] else 'disabled')
    quit_job = ttk.Button(actions, text='Quit job', command=lambda: manage_employment(local, False))
    quit_job.pack(side='left')
    quit_job.configure(state='normal' if state['employed'] else 'disabled')
    ttk.Button(actions, text='Refresh', command=lambda: populate_workplace(local)).pack(side='right')
    lines = [f"Pay: {state['wage']:g} primeval stones / 240 hours, settled monthly.",
             f"Work hours: {state['hours_text']}",
             f"Clan treasury: {state['treasury']:,.0f} stones."]
    if not state['employed']:
        lines.append(state['reason'])
    if state['employed']:
        lines.append('On duty now.' if state['on_duty'] else 'Off duty.')
        lines.append(f"Worked this month: {state['accrued_seconds']/3600:g} hours.")
        lines.append(f"Earned and unpaid: {state['earned']:g} stones · last payment: {state['last_paid']:g}.")
    if not state['scheduled_hours']:
        lines.append('Open Schedule and assign Work hours to earn wages.')
    lines.append('Only time at the Workshops earns pay. Unpaid wages carry forward.')
    if summary:
        lines += ['', f"Village work · {summary['name']}",
                  'Workers · assigned / available:']
        for role in summary['roles']:
            lines.append(f"{role['job']}: {role['total']:,} / {role['working']:,}")
        lines += ['', 'Daily production:',
                  f"Food: {summary['harvest']:,} rations/day; {summary['consumption']:,} consumed/day.",
                  f"Normal {summary['specialty']}: {summary['normal_output']:,} units/day.",
                  f"{summary['product']}: {summary['production']}"]
    local._local_text(frame, '\n'.join(lines), height=15)
    planner = getattr(getattr(local, 'game', None), 'time_manager', None)
    if planner:
        ttk.Button(frame, text='Schedule', command=planner).pack(fill='x')


def populate_worksite(local, life, site, seconds):
    """A district site lists its real assignments and present scheduled duties."""
    summary = worksite_summary(life, site, seconds)
    frame = local._local_panel(site.name)
    ttk.Label(frame, text=site.name, wraplength=385).pack(fill='x', pady=(0, 5))
    lines = [f"Assigned residents: {summary['assigned']:,}",
             f"Physically here now: {summary['present']:,}", '', 'Assigned roles:']
    for job, count in sorted(summary['jobs'].items(), key=lambda row: (-row[1], row[0])):
        duty = 'Clan office duty' if job in BY_ROLE else ROLE_DUTIES[job][1]
        lines.append(f'{job}: {count:,} · {duty}')
    if not summary['jobs']:
        lines.append('No assigned workers.')
    lines += ['', 'Activity here now:']
    for activity, count in sorted(summary['activities'].items(), key=lambda row: (-row[1], row[0])):
        lines.append(f'{activity}: {count:,}')
    if not summary['activities']:
        lines.append('Nobody here now.')
    lines += ['', 'Apply at the central Workshops. Wages require your presence there.']
    local._local_text(frame, '\n'.join(lines), height=15)
    ttk.Button(frame, text='Visit Workshops',
               command=lambda: local.choose_destination('Workplace')).pack(fill='x', pady=(0, 3))

    def refresh():
        clock = getattr(local, 'village_clock', None)
        populate_worksite(local, life, site, clock() if clock else seconds)

    ttk.Button(frame, text='Refresh worksite', command=refresh).pack(fill='x')
