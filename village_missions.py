"""Derived local positions for the existing funded clan mission ledger.

Drawing a notice never posts a contract, claims a group, moves goods or advances
time.  The hall, player contract and bounded NPC task ledgers remain the only
authoritative records.  Local coordinates are reconstructed from their IDs.
"""
from dataclasses import dataclass
import hashlib
from urllib.parse import quote, unquote

from clans import clan_key
from economy import DAY


PLACE_PREFIX = 'Mission site:'


@dataclass(frozen=True, slots=True)
class MissionSite:
    id: str
    status: str
    kind: str
    title: str
    coord: tuple | None
    place: str
    reward: int | float
    deadline: int | float
    issuer: str | None = None
    role: str = ''
    rank: int = 0
    group: str | None = None
    members: tuple = ()
    reason: str = ''
    quantity: int = 0
    item: str = ''
    duration: int | float = 0
    merit: int = 0
    member: bool = True
    materials: tuple = ()
    shipment: str | None = None
    route_id: str | None = None
    escrow: int | float = 0
    starts: int | float = 0
    finishes: int | float = 0
    work_done: bool = False
    stage: str = ''
    count: int = 1
    route: tuple = ()
    away: bool = False

    @property
    def place_key(self):
        return place_for_site(self)

    @property
    def available(self):
        return self.status == 'Available'

    @property
    def bounds(self):
        if self.coord is None:
            return None
        row, col = self.coord
        return row-2, col-2, row+3, col+3


@dataclass(frozen=True, slots=True)
class MissionPlace:
    id: str
    coord: tuple
    kind: str
    name: str


def place_for_site(ident, coord=None, kind='', name=''):
    """A self-contained destination that stays put after its contract closes.

    The existing save format already stores local place strings.  Embedding
    the address prevents expiry, reward collection or later map growth from
    moving a player who is still standing at a completed mission site.
    """
    if isinstance(ident, MissionSite):
        site = ident
        ident, coord, kind, name = site.id, site.coord, site.kind, site.title
    if coord is None:
        return PLACE_PREFIX+str(ident)
    row, col = coord
    return PLACE_PREFIX+'v1:'+':'.join((str(int(row)), str(int(col)),
                                      quote(str(kind), safe=''), quote(str(ident), safe=''),
                                      quote(str(name), safe='')))


def parse_place(place):
    if not isinstance(place, str) or not place.startswith(PLACE_PREFIX+'v1:'):
        return None
    fields = place[len(PLACE_PREFIX+'v1:'):].split(':')
    if len(fields) != 5:
        return None
    try:
        row, col = int(fields[0]), int(fields[1])
    except ValueError:
        return None
    return MissionPlace(unquote(fields[3]), (row, col), unquote(fields[2]), unquote(fields[4]))


def coordinate_for_place(place):
    parsed = parse_place(place)
    return parsed.coord if parsed is not None else None


def ident_from_place(place):
    parsed = parse_place(place)
    if parsed is not None:
        return parsed.id
    return place[len(PLACE_PREFIX):] if isinstance(place, str) and place.startswith(PLACE_PREFIX) else None


def _kind(record):
    kind = record.get('kind', '')
    if kind in ('watch', 'patrol', 'repair', 'provisions', 'supplies', 'escort', 'discovery'):
        return kind
    title = record.get('job', record.get('title', '')).casefold()
    if 'patrol' in title:
        return 'patrol'
    if 'repair' in title:
        return 'repair'
    if 'granary' in title or 'provision' in title:
        return 'provisions'
    if 'escort' in title or 'caravan' in title:
        return 'escort'
    return 'watch'


def _fringe(layout, record, kind):
    token = str(record.get('id', record.get('group', record.get('title', record.get('job', kind)))))
    anchor = getattr(layout, 'mission_anchor', None)
    if anchor is not None:
        result = anchor(kind, token)
        # Layouts may return an addressed site or its walkable entrance.
        return tuple(result.entrance if hasattr(result, 'entrance') else result)
    value = int.from_bytes(hashlib.blake2b((str(layout.seed)+'|'+kind+'|'+token).encode(), digest_size=8).digest(), 'little')
    r0, c0, r1, c1 = layout.bounds
    # A finite strip of countryside, rather than an entire caravan route
    # compressed into the village.  Negative coordinates are valid terrain.
    if value & 1:
        return r1+12+value % 25, c0+12+(value//29) % max(1, c1-c0-24)
    return r0+12+(value//29) % max(1, r1-r0-24), c1+12+value % 25


def destination(layout, record, network=None):
    """Return (activity, readable place, actual coordinate) for one real job.

    This is also the shared assignment hook used by resident schedules.  A
    traveling caravan is genuinely outside the local map; its home gate is
    only a muster point while it is still preparing.
    """
    kind = 'patrol' if record.get('student_patrol') else _kind(record)
    title = record.get('title', record.get('job', 'Clan assignment'))
    if kind == 'escort':
        shipment = getattr(network, 'shipments', {}).get(record.get('shipment')) if network is not None else None
        if shipment is not None and shipment.get('stage') != 'Preparing':
            return title, 'Away with the world caravan', None
        place = 'Caravan Hall'
    elif kind == 'watch' and getattr(layout, 'layout_version', 1) == 3:
        return title, 'Perimeter watch', _fringe(layout, record, kind)
    elif kind in ('patrol', 'discovery') or record.get('job') == 'Road repairs':
        place = 'Surrounding trails' if kind != 'discovery' else 'Wild Gu habitat'
        return title, place, _fringe(layout, record, kind)
    elif kind == 'provisions':
        place = 'Clan Treasury'
    elif kind == 'supplies':
        place = 'Workplace'
    else:
        lower = title.casefold()
        if 'gate' in lower:
            return title, 'Village gate', tuple(layout.entry)
        places = (('clan hall', 'Clan Hall'), ('academy', 'Clan Academy'),
                  ('treasury', 'Clan Treasury'), ('market', 'Market Place'),
                  ('workshop', 'Workplace'), ('granary', 'Clan Treasury'),
                  ('storehouse', 'Clan Treasury'), ('watch', 'Guard Barracks'))
        place = next((place for token, place in places if token in lower),
                     'Workplace' if kind == 'repair' else 'Guard Barracks')
    site = layout.landmark(place)
    return title, place, tuple(site.entrance if site is not None else layout.entry)


def task_destination(layout, task, network=None):
    """The routine override for an already accepted NPC or player assignment."""
    record = dict(task.get('offer', {}))
    # Legacy tasks have no offer dictionary.  Their actual task/group IDs still
    # anchor a stable position, without creating additional offers.
    for field in ('id', 'group', 'job', 'shipment'):
        if field in task and field not in record:
            record[field] = task[field]
    if 'title' not in record:
        record['title'] = task.get('job', 'Clan assignment')
    return destination(task_layout(layout,task), record, network)


def task_layout(layout, task):
    """An in-flight saved job retains its original itinerary after a map update."""
    if task.get('local_mission_version') and task.get('layout_version',1) != layout.layout_version:
        from frontier import itinerary
        return itinerary(layout.seed,task.get('layout_version',1))
    return layout


def _eligible_offer(offer, local, tribe, key, now):
    if offer.get('clan') != key or offer.get('deadline', float('inf')) <= now:
        return False
    game = getattr(local, 'game', None)
    entry = (getattr(game, 'clans', None) or {}).get('records', {}).get(key, {})
    if entry.get('relation', 0) <= -25 or entry.get('people', {}).get(offer.get('issuer'), 0) <= -25:
        return False
    market = tribe['market']
    if market.population.total == 0:
        return False
    if offer.get('kind') == 'escort':
        shipment = getattr(local.caravans, 'shipments', {}).get(offer.get('shipment'))
        return bool(shipment and shipment.get('stage') == 'Preparing' and not shipment.get('escort') and not shipment.get('npc_team'))
    if offer.get('reward', 0) > market.coins:
        return False
    if offer.get('kind') == 'discovery':
        gu = getattr(game, 'gu', None)
        record = getattr(gu, 'state', {}).get('markets', {}).get(key, {})
        return record.get('wild', {}).get(offer.get('gu_definition'), 0) > 0
    return True


def _site(layout, record, status, network, *, task=None, now=0):
    task = task or {}
    layout = task_layout(layout,task)
    _, place, coord = destination(layout, record, network)
    # Accepted player contracts retain their saved physical address even when
    # loading a game created with the earlier village layout.
    if record.get('local_mission_version') == 1 and record.get('local_site') is not None:
        coord = tuple(record['local_site'])
    ident = str(record.get('id', task.get('id', task.get('group', ''))))
    if not ident:
        raise ValueError('A local mission must have an existing contract or task ID.')
    route = tuple(layout.route(layout.entry, coord)) if coord is not None else ()
    # Hall offers and player contracts already use absolute seconds.  Only a
    # legacy NPC task without an embedded offer stores its deadline in days.
    deadline = record['deadline'] if 'deadline' in record else task.get('deadline', float('inf'))*DAY
    work_done = bool(record.get('work_done',task.get('work_done',False)))
    stage = ''
    if record.get('local_mission_version'):
        stage = ('Return to Mission Board to report' if work_done else
                 'Working at mission site' if record.get('work_started') is not None else
                 'Travel to the mission site')
    if task.get('local_mission_version'):
        stage = ('Traveling to mission site' if now < task['work_start'] else
                 'Working at mission site' if now < task['work_end'] else
                 'Returning to Mission Board' if now < task['return_at'] else 'Reporting at Mission Board')
    return MissionSite(
        id=ident, status=status, kind=_kind(record),
        title=record.get('title', task.get('job', 'Clan assignment')),
        coord=coord, place=place, reward=record.get('reward', task.get('escrow', 0)),
        deadline=deadline,
        issuer=record.get('issuer'), role=record.get('role', ''), rank=record.get('rank', 0),
        group=task.get('group'), members=tuple(task.get('members', record.get('team', ()))),
        reason=record.get('reason', ''), quantity=record.get('quantity', task.get('cargo', 0)),
        item=record.get('item', ''), duration=record.get('hours', record.get('duration', 0)),
        merit=record.get('merit', 0), member=record.get('member', True),
        materials=tuple(sorted(record.get('materials', {}).items())),
        shipment=record.get('shipment'), route_id=record.get('route'),
        escrow=task.get('escrow', record.get('escrow', 0)),
        starts=task.get('start_at',task.get('start_day',0)*DAY) if task else record.get('accepted', 0),
        finishes=task.get('return_at',task.get('finish_day',0)*DAY),
        work_done=work_done,stage=stage,
        route=route, away=coord is None)


def mission_sites(local, tribe, layout, *, available=None):
    """Snapshot real notices and claimants, with no simulation side effects.

    The normal board action refreshes postings.  Rendering reads its cached
    notices; callers that just opened the board may pass that returned list.
    Only one site is returned per authoritative contract ID.
    """
    game = getattr(local, 'game', None)
    system = getattr(game, 'missions', None)
    if system is None:
        return ()
    key = clan_key(local.place_coord, tribe['name'])
    now = int(getattr(local, 'economy_time', 0))
    network = local.caravans
    tasks = getattr(getattr(game, 'teams', None), 'villages', {}).get(key, {}).get('tasks', {})
    active = getattr(system, 'active', None)
    rows = {}
    if available is None:
        hall = getattr(system, 'hall', None)
        available = getattr(hall, 'villages', {}).get(key, {}).get('offers', {}).values()
    for offer in available:
        if _eligible_offer(offer, local, tribe, key, now):
            rows[str(offer['id'])] = _site(layout, offer, 'Available', network,now=now)
    # Claim records take precedence even if a stale board snapshot still
    # contains their notice.  No reward, inventory or wild Gu is copied/moved.
    for task_id, task in tasks.items():
        offer = dict(task.get('offer', {}))
        if not offer:
            offer = dict(id=str(task_id), title=task.get('job', 'Clan assignment'),
                         job=task.get('job', ''), reward=task.get('escrow', 0))
        rows[str(offer['id'])] = _site(layout, offer, 'Group at work', network, task=task,now=now)
    if active and active.get('clan') == key:
        rows[str(active['id'])] = _site(layout, active, 'Your contract', network,now=now)
    from field_combat import student_offer
    training = student_offer(game)
    if training and training['clan'] == key:
        rows[training['id']] = _site(layout,training,'Available',network,now=now)
    return tuple(rows[ident] for ident in sorted(rows))


def resolve_site(local, tribe, layout, ident):
    """Revalidate a clicked marker against the current claim/notice ledgers."""
    ident = ident_from_place(ident) or str(ident)
    return next((site for site in mission_sites(local, tribe, layout) if site.id == ident), None)


def site_for_place(local, tribe, layout, place):
    """A current contract, or an inert visited address after its notice closes."""
    site = resolve_site(local, tribe, layout, place)
    if site is not None:
        return site
    parsed = parse_place(place)
    if parsed is None:
        return None
    # Canonical contracts carry their issuing clan. An expired address from
    # another clan must not become a destination in the selected clan's layout.
    if '|' in parsed.id and not parsed.id.startswith(clan_key(local.place_coord,tribe['name'])+'|'):
        return None
    return MissionSite(parsed.id, 'Former mission site', parsed.kind, parsed.name,
                       parsed.coord, 'Surrounding countryside', 0, float('inf'),
                       route=tuple(layout.route(layout.entry, parsed.coord)))


def local_bounds(layout, sites):
    """The village and its finite visible mission surroundings for Fit location."""
    r0, c0, r1, c1 = layout.bounds
    for site in sites:
        if site.coord is not None:
            row, col = site.coord
            r0, c0 = min(r0, row-8), min(c0, col-8)
            r1, c1 = max(r1, row+9), max(c1, col+9)
    return r0, c0, r1, c1
