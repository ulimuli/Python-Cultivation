"""Lightweight settlement information without individual movement schedules."""
from dataclasses import dataclass

from clans import clan_key
from economy import DAY
from frontier import Frontier
from village_missions import coordinate_for_place


def village_clock(local):
    phase = int(local.hour)*3600 + int(local.minute)*60 + int(local.second)
    return int(local.economy_time)//DAY*DAY + phase


@dataclass
class Duties:
    local: object
    population: object
    key: str

    def resident_state(self, serial, seconds):
        from field_combat import injured
        person = self.population.resident(serial)
        if not person:
            return None
        game = self.local.game
        activity = person['job']
        for task in game.teams.villages.get(self.key, {}).get('tasks', {}).values():
            if serial in task.get('members', ()):
                activity = task.get('offer', {}).get('title', task.get('job','Clan service'))
                if task.get('local_mission_version'):
                    if seconds < task['work_start']:
                        activity = 'Outbound · '+activity
                    elif seconds >= task['work_end']:
                        activity = 'Returning · '+activity
                break
        for convoy in self.local.caravans.source_shipments(self.key):
            if serial == convoy.get('leader'):
                activity = 'Caravan leader · '+convoy['stage']
        mission = game.missions.active
        if mission and mission['clan'] == self.key and serial in mission.get('team', ()):
            activity = mission['title']
        if serial in injured(game, self.key):
            activity = 'Recovering from patrol injuries'
        return dict(person, activity=activity)


@dataclass
class VillageScene:
    layout: Frontier
    life: Duties


def scene(local, tribe):
    market = tribe['market']
    pop = market.population
    geo = local.world_economy.geography
    region = geo.region(local.place_coord).get('major_region','southern_border') if geo else 'southern_border'
    layout = Frontier(pop.seed, region=region, city=local.place_coord in local.world_economy.hubs,
                      specialty=market.specialty)
    return VillageScene(layout, Duties(local, pop, clan_key(local.place_coord, tribe['name'])))


def place_position(local, layout, place):
    site = layout.landmark(place)
    return coordinate_for_place(place) or (site.entrance if site else None)


def player_position(local, layout, tribe):
    present = local.cur_col == tribe['name']
    origin = (place_position(local, layout, local.cur_plc) if present else None) or layout.entry
    if local.ttt and local.ch_col == tribe['name'] and local.ch_plc:
        target = place_position(local, layout, local.ch_plc) or layout.entry
        return layout.position(origin, target, 1-local.trv_r_time/max(1, local.ttt))
    return origin if present else None

