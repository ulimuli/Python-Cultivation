"""A finite primeval sea, separate from the progress of nurturing its wall."""
import math

from cultivation import realm, aptitude, add_progress, rank_of, stage_of, STAGES, WALLS, ESSENCE


def initial(game, awakened=True):
    return {'awakened': awakened, 'reserves': {}, 'essence': float(aptitude(game)) if awakened else 0.0}


def residual_volume(game):
    return sum(game.aperture.get('reserves', {}).values())


def residual_energy(game):
    return sum(volume*realm(int(key[1:])).quality for key,volume in
               game.aperture.get('reserves', {}).items()) / realm(game.rea).quality


def drain_reserves(game, amount):
    # Oldest first frees the most space for natural recovery.
    reserves = game.aperture.get('reserves', {})
    for key in sorted(reserves):
        if amount <= 0:
            break
        factor = realm(int(key[1:])).quality / realm(game.rea).quality
        used = min(reserves[key], amount/factor)
        amount -= used*factor
        reserves[key] -= used
        if reserves[key] < 1e-10:
            del reserves[key]
    return max(0.0,amount)


def composition(game):
    parts = [(realm(int(key[1:])).essence,volume)
             for key,volume in sorted(game.aperture.get('reserves', {}).items())]
    parts.append((realm(game.rea).essence,game.aperture['essence']))
    if hasattr(game,'gu') and game.gu.state['enriched']:
        parts.append((realm(game.rea+1).essence,game.gu.state['enriched']))
    return ' · '.join(f'{name} {volume:.4g}%' for name,volume in parts if volume)


def recovery(game):
    # Chapter 10 gives 4 percentage points/hour for 44%, and 8 for A grade.
    return aptitude(game)//10


def advance(game, seconds, plan, start_hour=0):
    """Piecewise sea flow, with arithmetic skipping of repeating daily cycles.

    Recovery continues during nurture. An empty sea supports only the essence
    being regenerated; a finished wall stops consuming essence. Split requests
    and saved continuations use the same hour boundaries.
    """
    state = game.aperture
    if not state['awakened'] or rank_of(game.rea) > 5:
        return
    total_capacity, regen = aptitude(game), recovery(game)
    gu = getattr(game,'gu',None)
    enriched = gu.state if gu else {'enriched':0.0}
    speed = game.bls*total_capacity/6000
    if gu and gu.now < gu.state['strain_until']: speed = 0
    def span(hours, cultivating):
        reserves = state.get('reserves', {})
        if cultivating and speed > 0 and reserves:
            for key in sorted(reserves):
                factor = realm(int(key[1:])).quality / realm(game.rea).quality
                active = min(hours,reserves[key]/8,max(0,game.acr-game.cue)/(speed*factor))
                if not active:
                    break
                drain_reserves(game,active*8*factor)
                add_progress(game,active*speed*factor)
                state['essence'] = min(total_capacity-enriched['enriched']-residual_volume(game),
                                       state['essence']+regen*active)
                hours -= active
        if cultivating and speed > 0 and game.cue < game.acr and enriched['enriched'] > 0:
            active = min(hours,enriched['enriched']/8,(game.acr-game.cue)/(speed*2))
            enriched['enriched'] = max(0,enriched['enriched']-8*active)
            add_progress(game,speed*2*active)
            game.aperture['essence'] = min(total_capacity-enriched['enriched']-residual_volume(game),game.aperture['essence']+regen*active)
            hours -= active
        capacity = total_capacity-enriched['enriched']-residual_volume(game)
        sea = state['essence']
        if not cultivating or game.cue >= game.acr or speed <= 0:
            state['essence'] = min(capacity, sea+regen*hours)
            return
        spend = 8.0  # Wall-nurturing intensity is an adjustable game value.
        full = hours if regen >= spend else min(hours, sea/(spend-regen))
        slow = min(1.0, regen/spend)
        possible = speed*(full+(hours-full)*slow)
        needed = max(0, game.acr-game.cue)
        active = hours
        if possible >= needed:
            active = needed/speed if needed <= speed*full else full+(needed-speed*full)/(speed*slow)
        state['essence'] = min(capacity, max(0.0, sea+(regen-spend)*active)+regen*(hours-active))
        add_progress(game, min(needed, possible))
    remaining = int(round(seconds))
    position = int(round(float(start_hour)*3600))
    # At most one partial day before the daily-cycle fast path.
    while remaining and position % 86400:
        amount = min(remaining, 3600-position%3600)
        span(amount/3600, plan[int(position//3600)%24] == 0)
        remaining -= amount; position = (position+amount)%86400
    days, remainder = divmod(remaining, 86400)
    days = int(days)
    while days:
        if game.cue >= game.acr:
            state['essence'] = min(total_capacity-enriched['enriched']-residual_volume(game), state['essence']+regen*(days*24+remainder/3600))
            return
        before_sea, before_cue, before_enriched = state['essence'], game.cue, enriched['enriched']
        for category in plan:
            span(1, category == 0)
        days -= 1
        gained = game.cue-before_cue
        if days and not state.get('reserves') and abs(state['essence']-before_sea) < 1e-9 and abs(enriched['enriched']-before_enriched) < 1e-9:
            if gained <= 0:
                days = 0
            else:
                skip = min(days, max(0, math.floor((game.acr-game.cue)/gained)-1))
                add_progress(game, gained*skip); days -= skip
    position = 0
    while remainder:
        amount = min(remainder, 3600)
        span(amount/3600, plan[int(position//3600)] == 0)
        remainder -= amount; position += amount


def action(game, kind):
    from field_combat import active
    if active(game): return 'Finish or retreat from the encounter before aperture practice.'
    from clan_offices import occupied_time
    if not game.aperture['awakened']:
        return 'Your aperture has not opened. Complete the awakening ceremony first.'
    if rank_of(game.rea) > 5:
        return 'This view describes a mortal aperture; immortal cultivation needs its own system.'
    if game.loc_sys.ttt:
        return 'Finish your journey before concentrating on your aperture.'
    if kind == 'rest':
        before = game.aperture['essence']
        occupied_time(game, 3600)
        game.academy['rested'] += 1
        return f"Rested for one hour: recovered {game.aperture['essence']-before:.1f} percentage points of essence."
    if kind == 'stone':
        capacity = aptitude(game)-residual_volume(game)-(game.gu.state['enriched'] if hasattr(game,'gu') else 0)
        if game.aperture['essence'] >= capacity-1e-9:
            return 'The primeval sea is already at its aptitude limit. No stone consumed.'
        if game.loc_sys.primeval_stones < 1:
            return 'You need one primeval stone.'
        game.loc_sys.primeval_stones -= 1
        # Higher rank/stage essence requires more qi; no stones are minted here.
        gain = 30/(rank_of(game.rea)**2*(1+stage_of(game.rea)*.25))
        game.aperture['essence'] = min(capacity, game.aperture['essence']+gain)
        occupied_time(game, 1800); game.academy['rested'] += 1
        return 'Absorbed one primeval stone over half an hour; its qi replenished the sea.'
    if kind != 'nurture':
        return 'Unknown aperture practice.'
    if game.cue >= game.acr:
        return 'The wall is fully nurtured. Resolve the breakthrough or aptitude bottleneck first.'
    plan, working = game.hours, game.loc_sys.working
    before = game.cue
    game._schedule_suspended=getattr(game,'_schedule_suspended',0)+1
    try:
        game.hours = [0]*24; game.loc_sys.dtp = game.hours; game.loc_sys.working = False
        game.dtime(3600)
    finally:
        game._schedule_suspended-=1
        game.hours = plan; game.loc_sys.dtp = plan; game.loc_sys.working = working
    game.academy['practiced'] += 1
    return f'Nurtured the wall for one hour: +{game.cue-before:.2f} progress. Essence use and recovery are separate from wall progress.'


def drawing(game, columns=55, rows=19):
    """A cross-section in characters; the sea height uses aperture percentages."""
    capacity = aptitude(game) if game.aperture['awakened'] else 0
    ordinary = game.aperture['essence']+residual_volume(game) if game.aperture['awakened'] else 0
    stronger = game.gu.state['enriched'] if hasattr(game,'gu') and game.aperture['awakened'] else 0
    level = ordinary+stronger
    rx, ry = (columns-1)/2, (rows-1)/2
    ordinary_line = round((rows-2)*(1-ordinary/100)+1)
    waterline = round((rows-2)*(1-level/100)+1)
    if stronger > 0:
        waterline = min(waterline,ordinary_line-1)
    limitline = round((rows-2)*(1-capacity/100)+1)
    wall = ('.', '~', '=', '#')[stage_of(game.rea)]
    lines = []
    for y in range(rows):
        row = []
        for x in range(columns):
            distance = ((x-rx)/rx)**2+((y-ry)/ry)**2
            if .83 <= distance <= 1.10:
                row.append(wall if game.aperture['awakened'] else '?')
            elif distance < .83:
                row.append('~' if y >= ordinary_line else '^' if y >= waterline else ':' if y == limitline else ' ')
            else:
                row.append(' ')
        lines.append(''.join(row))
    return lines


def panel(game):
    from aperture_ui import AperturePanel
    game.academy['inspected'] = True
    parent = game.open_overlay('PRIMEVAL APERTURE',scroll=True)
    view = game.aperture_view = AperturePanel(parent,game)
    view.pack(fill='both',expand=True)
