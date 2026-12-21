"""Mortal aperture stages and explicit boundaries for future ascension/Gu methods."""

from dataclasses import dataclass

GRADE_WEIGHTS = (3,17,35,45)
STAGES = ('Initial stage', 'Middle stage', 'Upper stage', 'Peak stage')
WALLS = ('Light membrane', 'Water membrane', 'Stone membrane', 'Crystal membrane')
ESSENCE = ('Green copper', 'Red steel', 'White silver', 'Yellow gold', 'Purple crystal')


def rank_of(level):
    return (level-1)//4+1


def stage_of(level):
    return (level-1)%4


@dataclass(frozen=True, slots=True)
class Realm:
    id: str
    rank: int
    stage: int
    essence: str
    color: str
    control: int
    nurture: int
    quality: int


def _realms():
    # Game balance: 2x within a rank, 3x across each major wall.
    rows = (
        ('Jade Green|Pale Green|Dark Green|Black Green', '52b789 a6dca3 21734d 14382c', (20,25,30,35), (100,600,900,1400)),
        ('Light Red|Scarlet|Crimson|Dark Red', 'f09591 ef4438 b41e46 781931', (45,52,59,65), (900,1500,2400,4200)),
        ('Light Silver|Blossom Silver|Bright Silver|Snow Silver', '99aab3 bdbbc8 d9e5ed f6faff', (80,90,100,110), (2400,4000,6400,11200)),
        ('Light Gold|Bright Gold|Essence Gold|True Gold', 'e7d79d fde362 e2ae38 f39313', (135,148,161,175), (10800,18000,28800,50400)),
        ('Light Purple|Violet Purple|Deep Purple|Crystal Purple', 'c5a6eb 9856dc 582184 e099ff', (210,227,244,260), (36000,60000,96000,0)),
    )
    for rank,(names,colors,control,costs) in enumerate(rows,1):
        for stage,name in enumerate(names.split('|')):
            level = (rank-1)*4+stage+1
            yield Realm(f'C{level:03}',rank,stage,name,'#'+colors.split()[stage],
                        control[stage],costs[stage],24**(rank-1)*2**stage)


REALMS = tuple(_realms())


def realm(level):
    if not 1 <= level <= len(REALMS):
        raise ValueError('Mortal cultivation requires a level from 1 to 20')
    return REALMS[level-1]


def activation_cost(level, gu_rank, base):
    return base * realm(4*(gu_rank-1)+1).quality / realm(level).quality


def rank_name(level):
    rank = rank_of(level)
    return f'Rank {rank} '+('Gu Master' if rank <= 5 else 'Gu Immortal')


def grade(percent):
    return 'A' if percent >= 80 else 'B' if percent >= 60 else 'C' if percent >= 40 else 'D'


def aptitude(game):
    return game.character['aptitude'] if game.character else 60


def rate(game):
    return game.bls*aptitude(game)/60


def add_progress(game, amount):
    """Nurture the current wall; progress cannot bank future aperture stages.

    Previously accumulated legacy progress remains spendable without further
    accumulation until it has fallen below the current wall's requirement.
    """
    if hasattr(game,'gu') and game.gu.now < game.gu.state['strain_until']:
        return 0
    gain = min(max(0, amount), max(0, game.acr-game.cue))
    game.cue += gain
    return gain


def cost(level, base=100):
    return int(base*realm(level).nurture/100)


def natural_limit(percent):
    return ((2,0),(2,3),(2,3),(3,0),(4,0),(4,3),(5,0),(5,3))[percent//10-2]


def pressure(level):
    # Completion costs after nurturing a peak-stage crystal membrane.
    if level not in (4,8,12,16):
        return 0,0
    rank = rank_of(level)
    return 20+10*(rank-1), 10*5**(rank-1)


def breakthrough(game):
    obstruction = barrier(game)
    if obstruction or game.cue < game.acr:
        return obstruction or 'Nurture the aperture wall first.'
    energy, stones = pressure(game.rea)
    if energy:
        if not game.gu.spend(energy):
            return 'Insufficient essence.'
        game.loc_sys.primeval_stones -= stones
    # Old essence remains at its actual density until spent.
    sea = game.aperture
    if sea['essence']:
        sea.setdefault('reserves', {})[realm(game.rea).id] = sea['essence']
        sea['essence'] = 0.0
    game.cue -= game.acr
    game.rea += 1
    sync(game)
    return None


def barrier(game):
    if hasattr(game,'aperture') and not game.aperture['awakened']:
        return 'Complete the awakening ceremony before cultivating an aperture.'
    if hasattr(game,'gu') and game.gu.now < game.gu.state['strain_until']:
        return 'Recover from vital Gu backlash before an aperture breakthrough.'
    rank, stage = rank_of(game.rea), stage_of(game.rea)
    if rank >= 6:
        return 'Immortal cultivation requires a separate system from nurturing a mortal aperture.'
    if rank == 5 and stage == 3:
        return 'Immortal ascension requires a separate path; ordinary aperture cultivation ends at Rank 5 peak stage.'
    if game.character and game.character.get('aptitude_choice') != 'Legacy':
        talent = grade(aptitude(game))
        limit = natural_limit(aptitude(game))
        # A legacy character already above this grade's limit keeps their rank.
        if (rank, stage) >= limit:
            return f'{talent} grade aptitude has reached its natural bottleneck. Raising aptitude requires a special method.'
    energy, stones = pressure(game.rea)
    if energy and game.cue >= game.acr and (game.gu.energy()+1e-9 < energy or game.loc_sys.primeval_stones < stones):
        return f'Major wall requires {energy} usable essence and {stones} primeval stones.'
    return None


def sync(game):
    if hasattr(game,'gu'):
        game.gu.sync_level()
    game.rsn = stage_of(game.rea)+1
    game.step = rank_name(game.rea)
    game.acr = cost(game.rea, game.cr)
    game.cp = int(100*3**(rank_of(game.rea)-1)*(1+stage_of(game.rea)*.25))
    if hasattr(game,'aperture') and not game.aperture['awakened']:
        game.cp = 0
    elif hasattr(game,'gu') and (game.gu.state['school']['required'] or game.gu.state['next_id']):
        game.cp = game.gu.estimate_power()


