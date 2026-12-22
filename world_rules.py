"""Per-world rules. Exploration knowledge is shared across lives in the same world."""
from territory import code

VISIBILITY=('Open','Survey','Fog')
DENSITY=('Low','Normal','High')
OPTIONS={'beasts':'Starting beast numbers','yield':'Outpost yields','conflict':'Border aggression','cache':'Wilderness discoveries'}


def scale(world,key):
    return {'Low':.5,'Normal':1,'High':2}[world.get('rules',{}).get(key,'Normal')]

DEATH=('Succession','Reload only','Permanent')


def rules(game):
    return (getattr(game,'wild',None) or {}).get('rules',{})


def visit(game):
    if rules(game).get('visibility','Open')=='Open':return
    r,c=game.cur_loc
    seen=game.wild.setdefault('seen',{})
    for i in range(-2,3):
        for j in range(-2,3):seen[code((r+i,c+j))]=True


def known(game,p):
    if rules(game).get('visibility','Open')=='Open':return True
    token=code(p)
    return token in game.wild.get('seen',{}) or token in game.wild.get('scouted',[])


def mask(game,base,mode):
    visibility=rules(game).get('visibility','Open')
    if visibility=='Open' or visibility=='Survey' and mode in ('Terrain','Regions'):return base
    seen=game.wild.get('seen',{})
    return [[cell if code(cell[2]) in seen else ('·','#53616d',cell[2]) for cell in line] for line in base]


def validate(world):
    settings=world.get('rules',{})
    for option in OPTIONS:assert settings.get(option,'Normal') in DENSITY
    assert settings.get('death','Succession') in DEATH
    assert settings.get('visibility','Open') in VISIBILITY
    assert isinstance(world.get('seen',{}),dict)
    assert isinstance(world.get('scouted',[]),list)


def journey(game,target):
    from academy import restricted
    from field_combat import active
    if restricted(game):return 'Graduate before leaving the home village.'
    if active(game) or game.loc_sys.ttt or game.wild['dead']:return 'Finish the current activity first.'
    if game.daily_schedule and game.daily_schedule.get('orders'):return 'Finish or clear existing orders first.'
    r,c=game.cur_loc
    dr,dc=target[0]-r,target[1]-c
    distance=abs(dr)+abs(dc)
    if not distance:return 'You are already here.'
    if distance>100:return 'Choose a waypoint within 100 tiles.'
    steps=[('down' if dr>0 else 'up')]*abs(dr)+[('right' if dc>0 else 'left')]*abs(dc)
    for i,direction in enumerate(steps,1):
        game.player_planner.queue('world_step',dict(direction=direction),label=f'{target} · {direction} {i}/{distance}')
    return f'Planned {distance} steps to {target}. Advance time to travel.'
