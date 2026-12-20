"""Visit destinations for clan offices, staffed by living residents."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Office:
    role: str
    place: str
    rank: int
    purpose: str
    actions: tuple


OFFICES = (
    Office('Clan head', 'Clan Hall', 3, 'Clan membership, appointments and promotion.',
           (('Request audience', 'audience'), ('Apply to join', 'join'), ('Request promotion', 'promote'))),
    Office('Academy elder', 'Clan Academy', 3, 'Aperture instruction and cultivation guidance.',
           (('Request audience', 'audience'), ('Elder training', 'training'))),
    Office('Treasury steward', 'Clan Treasury', 2, 'Clan contributions and material stores.',
           (('Request audience', 'audience'), ('Donate materials', 'donate'))),
    Office('Guard captain', 'Guard Barracks', 2, 'Mortal militia, Gu guards and paid clan patrols.',
           (('Request audience', 'audience'), ('Patrol duty', 'duty'))),
    Office('Caravan merchant', 'Caravan Hall', 2, 'Provisions and the clan trading network.',
           (('Request audience', 'audience'), ('Deliver provisions', 'provisions'))),
)
BY_ROLE = {office.role: office for office in OFFICES}
BY_PLACE = {office.place: office for office in OFFICES}


def opinion(game, key, resident_id):
    from clans import ensure_clans
    entry = ensure_clans(game)['records'].get(key)
    return entry['people'].get(resident_id, 0) if entry else 0


def occupied_time(game, seconds, trading=True):
    """An appointment occupies the planner and cannot also earn work/cultivation."""
    loc = game.loc_sys
    if getattr(game,'_schedule_transaction',None) is not None:
        game._schedule_transaction['worked']=True
        return
    plan, working = game.hours, loc.working
    game._schedule_suspended=getattr(game,'_schedule_suspended',0)+1
    try:
        game.hours = [2] * 24
        loc.dtp = game.hours
        loc.working = False
        # A paid action must occupy its full duration, including Gu meal events.
        game.dtime(seconds,stop_for_contract=False,stop_for_gu=False,trading=trading)
    finally:
        game._schedule_suspended-=1
        game.hours = plan
        loc.dtp = plan
        loc.working = working


def perform_office(game, place, action):
    from field_combat import active
    if active(game): return 'Finish or retreat from the encounter before an appointment.'
    if game.academy['status'] == 'Ceremony':
        return 'Complete the awakening ceremony before requesting clan services.'
    if game.academy['status'] == 'Student' and action != 'audience':
        return 'Graduate from the academy before adult clan appointments.'
    from clans import clan_key, ensure_clans, perform, sync_legacy
    from economy import DAY, resource
    office = BY_PLACE.get(place)
    if office is None or action not in dict(office.actions).values():
        return 'This office does not offer that service.'
    loc = game.loc_sys
    if loc.cur_plc != place or loc.ttt > 0 or loc.place_coord != game.cur_loc:
        return f'Travel to {place} before requesting this service.'
    tribe = loc.active_tribe()
    if tribe is None:
        return 'Travel to this clan first.'
    market = loc.active_market()
    host = market.population.officeholder(office.role)
    if host is None:
        return f'{office.role} is vacant; this service is unavailable.'
    key = clan_key(loc.place_coord, tribe['name'])
    state = ensure_clans(game)
    entry = state['records'][key]
    favor = entry['people'].get(host['id'], 0)
    if entry['relation'] <= -25 or favor <= -25:
        return 'The office refuses an appointment while relations are hostile.'
    now = loc.economy_time
    cooldown = f'{office.role}|{action}'
    until = entry['office_cooldowns'].get(cooldown, 0)
    if now < until:
        return f'This appointment is available again in {(until-now)/3600:.1f} game hours.'
    seconds = 0
    if action == 'audience':
        # Repeated conversation has a modest, bounded effect and no free money.
        entry['relation'] = min(100, entry['relation'] + 1)
        personal_gain = 3
        entry['office_cooldowns'][cooldown] = now + 2 * DAY
        seconds = 3600
        message = 'Audience completed: +3 personal relations, +1 clan relations; 1 hour passed.'
    elif action == 'provisions':
        name = resource('Food path')['item']
        item = next((i for i in game.user_items if i['item'] == name), None)
        if item is None or item['amount'] < 5000:
            return f'Provision delivery needs 5,000 {name}.'
        population = market.population
        if population.total * 90 - population.food < 5000:
            return 'The village granary has no room for a 5,000-unit delivery.'
        item['amount'] -= 5000
        population.food += 5000
        entry['relation'] = min(100, entry['relation'] + 2)
        if state['member'] == key:
            entry['merit'] += 3
            entry['contribution'] += 3
        personal_gain = 4
        entry['office_cooldowns'][cooldown] = now + DAY
        seconds = 2 * 3600
        message = 'Delivered 5,000 provision units (5,000 rations): +4 personal relations, +2 clan relations; 2 hours passed.'
    else:
        # Reuse the same costs and cooldowns as the clan panel: neither screen
        # can bypass the other's contribution, promotion or treasury rules.
        before = (entry['rank'], dict(entry['cooldowns']))
        message = perform(game, key, action)
        if before == (entry['rank'], entry['cooldowns']):
            return message
        personal_gain = 2
        message += ' +2 personal relations with the officeholder.'
    entry['people'][host['id']] = min(100, favor + personal_gain)
    sync_legacy(game)
    if seconds:
        occupied_time(game, seconds)
    game.refresh_stats()
    return message
