"""Mortal aperture stages and explicit boundaries for future ascension/Gu methods."""

STAGES = ('Initial stage', 'Middle stage', 'Upper stage', 'Peak stage')
WALLS = ('Light membrane', 'Water membrane', 'Stone membrane', 'Crystal membrane')
ESSENCE = ('Green copper', 'Red steel', 'White silver', 'Yellow gold', 'Purple crystal')


def rank_of(level):
    return (level-1)//4+1


def stage_of(level):
    return (level-1)%4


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
    # Rank changes are a larger wall than within-rank nurture. Values are game
    # balance, while the four stages and mortal/immortal distinction are canon.
    return int(base*rank_of(level)**2*(1, 1.5, 2, 4)[stage_of(level)])


def natural_limit(percent):
    # Most C-grade cultivators stall at Rank 2; the stronger quarter of the
    # grade can reach Rank 3 initial in this balance model. Gu methods can later
    # change aptitude rather than adding an unrelated XP cheat around this wall.
    talent = grade(percent)
    return {'D': (2, 3), 'C': (3, 0) if percent >= 55 else (2, 3),
            'B': (4, 3), 'A': (5, 3)}[talent]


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
        if (rank, stage) >= limit and (rank == limit[0] or stage == 3):
            return f'{talent} grade aptitude has reached its natural bottleneck. Raising aptitude requires a special method.'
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


