"""Character identity and family backgrounds, separate from cultivation stats."""
import random
from naming import full_name
from cultivation import grade, GRADE_WEIGHTS

GENDERS=('Man','Woman','Nonbinary','Unspecified')
APPEARANCE={'Hair': ('Black','Brown','White','Red','Blond'),
            'Eyes': ('Brown','Black','Grey','Green','Blue'),
            'Skin': ('Light','Tan','Brown','Dark'),
            'Build': ('Lean','Average','Stocky','Tall')}
ORIGINS=("Gu Master's family", 'Mortal family', 'Random')
APTITUDES=('Random', 'A grade', 'B grade', 'C grade', 'D grade')


def make_character(name, age, gender, appearance, origin, rng=None, aptitude='Random'):
    name=name.strip()
    if not name or len(name)>40:
        raise ValueError('Please enter a name between 1 and 40 characters.')
    try: age=int(age)
    except (ValueError,TypeError): raise ValueError('Age must be a whole number from 15 to 60.')
    if not 15<=age<=60: raise ValueError('Choose a starting age from 15 to 60.')
    if gender not in GENDERS or origin not in ORIGINS: raise ValueError('Choose a gender and family background.')
    if set(appearance)!=set(APPEARANCE) or any(v not in APPEARANCE[k] for k,v in appearance.items()):
        raise ValueError('Choose an option for each appearance field.')
    resolved=(rng or random).choice(ORIGINS[:2]) if origin=='Random' else origin
    generator = rng or random
    if aptitude in APTITUDES:
        chosen = generator.choices(APTITUDES[1:], weights=GRADE_WEIGHTS)[0] if aptitude == 'Random' else aptitude
        low = {'A grade':80, 'B grade':60, 'C grade':40, 'D grade':20}[chosen]
        percent = generator.randint(low, low+19)
    elif type(aptitude) is int and 20 <= aptitude <= 99:
        percent = aptitude
    else:
        raise ValueError('Choose an aptitude grade or Random.')
    return {'name':name,'age_at_start':age,'lifespan_gained':0,'lifespan_spent':0,'gender':gender,'appearance':dict(appearance),
            'origin':resolved,'origin_choice':origin,'home_clan':None,'home_village':None,
            'aptitude':percent, 'aptitude_choice':aptitude if aptitude in APTITUDES else grade(percent)+' grade'}


def apply_background(game):
    """Run only for a new character, once the starting village exists."""
    profile=game.character
    tribe=game.loc_sys.ensure_collections()[0]
    profile['home_clan']=tribe['name']
    profile['home_village']=tribe['identity']['village']
    profile['given_name']=profile['name']
    profile['surname']=tribe['identity']['surname']
    profile['name']=full_name(profile['surname'],profile['given_name'])
    game.nm=profile['name']
    game.psc=tribe['name']; game.sr=1
    game.rwsi=10 if profile['origin']==ORIGINS[0] else 0
    game.coins=30 if profile['origin']==ORIGINS[0] else 10
    game.loc_sys.user_coins=game.coins
    game.loc_sys.cur_col=tribe['name']
    game.loc_sys.place=profile['home_village']
    game.loc_sys.cur_plc=None
