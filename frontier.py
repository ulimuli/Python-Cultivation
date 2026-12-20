"""One clan stronghold and its surrounding five-metre wilderness cells."""
from dataclasses import dataclass
import hashlib
import math

from village_layout import PLACES


@dataclass(frozen=True)
class Landmark:
    name: str
    entrance: tuple


class Frontier:
    layout_version = 3
    center = entry = (0, 0)
    bounds = surroundings_bounds = (-500, -500, 501, 501)

    def __init__(self, seed, *, city=False, region='', specialty=''):
        self.seed = str(seed)
        self.city = city
        self.region = region
        self.specialty = specialty
        self.phase = self.number('terrain') % 997

    def number(self, token):
        data = f'{self.seed}:{token}'.encode()
        return int.from_bytes(hashlib.blake2b(data, digest_size=8).digest(), 'little')

    def landmark(self, place):
        if place in PLACES or place == 'Home':
            return Landmark(place, self.center)

    def mission_anchor(self, kind, token):
        value = self.number(f'{kind}:{token}')
        if kind == 'watch':
            return ((-112, 0), (0, 112), (112, 0), (0, -112))[value % 4]
        if kind == 'repair':
            return (0, 240 if value % 2 else -240)
        angle = value % 24 * math.pi / 12
        radius = 200 + 52 * ((value // 24) % 6)
        return round(radius * math.sin(angle)), round(radius * math.cos(angle))

    def route(self, start, end):
        return (tuple(start), tuple(end))

    def position(self, start, end, progress):
        fraction = min(1, max(0, progress))
        return tuple(round(a + (b-a)*fraction) for a,b in zip(start,end))

    def terrain(self, row, col):
        phase = self.phase
        river = 273 + 42*math.sin(col/94 + phase)
        if abs(row-river) < 14:
            return ('#', '#c8a572', 'Bridge') if abs(col)<16 else ('≈', '#59a6ca', 'River')
        if abs(row)<10 or abs(col)<10:
            return '·', '#c4a471', 'Clan road'
        if 85 < row < 182 and -220 < col < -48:
            return '≡', '#b5ac62', 'Farmland'
        elevation = math.sin(col/87 + phase) + math.cos(row/74 - phase) + math.sin((col+row)/47)*.45
        if elevation > 1.15 or row < -390 + 47*math.cos(col/60):
            return '^', '#9ca7a9', 'Ridge'
        if elevation < -.35:
            return '♠', '#48886d', 'Forest'
        return '·', '#426458', 'Grassland'


def itinerary(seed, version):
    if version == 3:
        return Frontier(seed)
    from village_layout import VillageLayout
    return VillageLayout(seed, 0, layout_version=version)


def party_position(layout, task, now, network):
    from village_missions import task_destination, task_layout
    path = task_layout(layout, task)
    _, _, goal = task_destination(path, task, network)
    if goal is None or not task.get('local_mission_version'):
        return goal
    origin = path.landmark('Mission Board').entrance
    if now < task['work_start']:
        duration = task['work_start'] - task['start_at']
        return path.position(origin, goal, (now-task['start_at'])/max(1,duration))
    if now < task['work_end']:
        if task['offer']['kind']=='patrol' and path.layout_version == 3:
            # One circuit per hour around the trailhead, ending at the report route.
            phase = math.tau*(now-task['work_start'])/3600
            return goal[0]+round(32*math.sin(phase)), goal[1]+round(32*(1-math.cos(phase)))
        return goal
    duration = task['return_at'] - task['work_end']
    return path.position(goal, origin, min(1,(now-task['work_end'])/max(1,duration)))

