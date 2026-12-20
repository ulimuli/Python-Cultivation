"""Mortal wilderness. One monthly update per district, no per-animal timers."""
from functools import lru_cache
from frontier import Frontier
from animals import ANIMALS
from naming import personal_name
from economy import DAY, resource
from naming import stable_number
from gu_catalogue import catalogue

MONTH = DAY*30
TITLES = ('Beast','Hundred Beast King','Thousand Beast King','Myriad Beast King','Beast Emperor')
SITES = (('Bamboo grove','Wood path'), ('Spirit spring',None), ('Iron vein','Metal path'),
         ('Poison marsh','Poison path'), ('Blood pool','Blood path'), ('Thunderwood','Lightning path'),
         ('River bed','Water path'), ('Beast nest','Strength path'))
REGIONAL = dict(southern_border='A005',northern_plains='A011',eastern_sea='A009',
                central_continent='A016',western_desert='A022')


def new_world(game):
    world = dict(month=0, districts={}, dead=False, hp=100, hp_at=0, log=[], formation='Balanced')
    local = game.loc_sys
    neighbors = {}
    for route in local.caravans.routes.values():
        for a,b in (('a','b'),('b','a')):
            neighbors.setdefault(route[a],route[b])
    roster = tuple(ANIMALS)
    for position,key in enumerate(sorted(local.caravans._villages)):
        tribe = local.caravans._villages[key]
        terrain_seed = str(tribe['market'].population.seed)
        seed = stable_number(str(tribe['market'].population.seed))
        coord = tuple(map(int,key.partition(':')[0].split(',')))
        region = local.world_economy.geography.region(coord).get('major_region','southern_border')
        predator = ANIMALS[REGIONAL.get(region,'A001')]
        ids = list(dict.fromkeys([predator.id,*predator.prey,'A002','A008','A012','A017','A019']))
        for offset in range(2):
            ident = roster[(position*2+offset)%len(roster)]
            if ident not in ids:
                ids.append(ident)
        packs = {}
        for index,ident in enumerate(ids):
            animal = ANIMALS[ident]
            roll = stable_number(f'{seed}/{ident}')
            count = 40+roll%145 if animal.prey else 220+roll%340
            if index==0:
                count = 130+roll%950
                if seed%41==0:
                    count = 10000+roll%4500
                if seed%509==0:
                    count = 100000+roll%6000
            rank = king_rank(count)
            packs[ident] = dict(count=count,rank=rank,leader=1,wound=0,
                gu=animal.gu if rank>1 or roll%5==0 else '',food=100,loss=0,
                coord=habitat(terrain_seed,animal.habitat,roll),delta=0)
        site_ids = [1, (seed%6)+2, 0, 2+(seed+3)%6]
        sites = [dict(kind=n,stock=18,rank=1+(seed//(j+1))%5,owner=key)
                 for j,n in enumerate(site_ids)]
        sites[0]['rank'] = 1
        world['districts'][key] = dict(packs=packs,sites=sites,pressure=0,tide=False,
            secret=0,scouts=0,guard=0,seed=seed,terrain_seed=terrain_seed,war=0,neighbor=neighbors.get(key),
            council=[1+seed%5,1+(seed//5)%5], report=[], bounty=ids[0],
            captain=actor(seed,'Patrol'),outsider=actor(seed+1,'Raider' if seed%2 else 'Wanderer'))
    return world


def actor(seed,role):
    gu = tuple(ANIMALS.values())[seed%len(ANIMALS)].gu
    return dict(name=personal_name(seed),role=role,rank=max(catalogue()['worms'][gu]['rank'],1+seed%3),
                gu=gu,motive=('Wealth','Renown','Survival')[seed//3%3],hurt=0,alive=True)


@lru_cache(maxsize=2048)
def local_habitats(terrain_seed):
    layout = Frontier(terrain_seed)
    points = {k:[] for k in ('River','Forest','Grassland','Ridge')}
    for row in range(-458,459,57):
        for col in range(-454,455,71):
            if max(abs(row),abs(col))<125:
                continue
            kind = layout.terrain(row,col)[2]
            if kind in points:
                points[kind].append((row,col))
    if not points['River']:
        points['River'] = [(r,120) for r in range(230,320) if layout.terrain(r,120)[2]=='River']
    for positions in points.values():
        positions.sort(key=lambda pos:sum(map(abs,pos)))
    return points


def habitat(terrain_seed,kind,roll,hungry=False):
    points = local_habitats(terrain_seed)[kind]
    count = max(1,len(points)//3) if hungry else len(points)
    return list(points[roll%count])


def king_rank(count):
    return 1+sum(count>=n for n in (100,1000,10000,100000))


def log(game,message):
    world = game.wild
    world['log'] = (world['log']+[message])[-20:]
    if hasattr(getattr(game,'output',None),'insert'):
        game.output.insert('end',message+'\n')


def reduce_pack(pack,number):
    killed = min(pack['count'],number)
    pack['count'] -= killed
    pack['loss'] += killed
    if not pack['count']:
        pack.update(gu='',wound=0,rank=1)
    return killed


def month_step(district, month, security):
    packs = district['packs']
    before = {i:p['count'] for i,p in packs.items()}
    for p in packs.values():
        p['loss'] = 0
    pressure = 0
    for ident,p in packs.items():
        animal = ANIMALS[ident]
        roll = stable_number(f"{district['seed']}/{ident}/{month}")
        if not p['count']:
            if roll%6:
                continue
            p.update(count=12+roll%30,leader=p['leader']+1,coord=habitat(district['terrain_seed'],animal.habitat,roll))
        need = p['count']*animal.food
        if animal.prey:
            available = 0
            for prey in animal.prey:
                if prey in packs:
                    herd = packs[prey]
                    hunt = min(herd['count']//9, max(0,need-available)//ANIMALS[prey].meat+1)
                    available += reduce_pack(herd,hunt)*ANIMALS[prey].meat
            available += need//3
        else:
            available = (630+roll%440)*animal.food
        p['food'] = min(100,100*available//need)
        births = p['count']*animal.birth_pct*p['food']//10000
        losses = p['count']*(2+max(0,75-p['food'])//4)//100
        reduce_pack(p,losses)
        p['count'] = min(150000,p['count']+births)
        p['wound'] = max(0,p['wound']-animal.hp//3)
        p['rank'] = max(p['rank'],king_rank(p['count']))
        if p['count'] and not p['gu'] and roll%13==0:
            p['gu'] = animal.gu
        if roll%100 < animal.mobility:
            p['coord'] = habitat(district['terrain_seed'],animal.habitat,roll,p['food']<75)
        if animal.prey:
            pressure += min(12,p['count']//140)
            pressure += (animal.aggression*(100-p['food'])*min(2000,p['count']))//114000
    for ident,p in packs.items():
        p['delta'] = p['count']-before[ident]
    district['pressure'] = min(100,max(0,pressure-security//4-district['guard']))
    district['tide'] = district['pressure']>=48
    district['guard'] = 0
    for site in district['sites']:
        site['stock'] = min(30,site['stock']+max(1,7-site['rank']))


def advance(game,month):
    world = getattr(game,'wild',None)
    if not world:
        return
    while world['month'] < month:
        world['month'] += 1
        for d in world['districts'].values():
            d['war'] = max(0,d['war']-1)
        for key in sorted(world['districts']):
            d = world['districts'][key]
            politics(world,key,d)
        for key,d in world['districts'].items():
            village = game.teams.villages.get(key,{})
            if d['tide'] and village:
                village['security'] = max(0,village['security']-10)
            month_step(d,world['month'],village.get('security',0))
            site = d['sites'][1]
            if site['owner']!=key and site['stock']:
                market = game.loc_sys.caravans.market(site['owner'])
                path = SITES[site['kind']][1]
                stock = market.goods[resource(path)['item']]
                amount = min(3,site['stock'],max(0,int(market.capacity-stock['amount'])))
                stock['amount'] += amount
                site['stock'] -= amount
                owner = world['districts'][site['owner']]
                owner['report'] = (owner['report']+[f"Border tribute: {amount} {path} materials."])[-6:]
            if d['tide'] and key==(game.clans or {}).get('member'):
                log(game,'Beast tide! The clan needs defenders at the village gate.')
        migrate(world)


def add_item(game,path,amount,rank=0,rarity='Common'):
    item = resource(path,rank,rarity,amount=amount)
    for existing in game.user_items:
        if existing['item']==item['item']:
            existing['amount'] += amount
            return
    game.user_items.append(item)


def validate(world,keys):
    if world is None:
        return
    assert type(world['hp']) is int and 0<=world['hp']<=100 and world['hp_at']>=0
    assert isinstance(world['log'],list) and len(world['log'])<=20
    assert type(world['month']) is int and world['month']>=0
    assert set(world['districts'])==keys
    assert type(world['dead']) is bool and world['formation'] in ('Balanced','Shield','Pursuit')
    for key,d in world['districts'].items():
        assert isinstance(d['terrain_seed'],str)
        assert type(d['war']) is int and 0<=d['war']<=3
        assert type(d['tide']) is bool and type(d['scouts']) is int and d['scouts']>=0
        assert type(d['seed']) is int and isinstance(d['report'],list) and len(d['report'])<=6
        assert d['neighbor'] is None or d['neighbor'] in keys
        assert (d['bounty'] is None or d['bounty'] in d['packs']) and len(d['sites'])==4
        assert len(d['council'])==2 and all(type(v) is int and v>=0 for v in d['council'])
        for npc in (d['captain'],d['outsider']):
            assert npc['gu'] in catalogue()['worms'] and 1<=npc['rank']<=5
            assert type(npc['alive']) is bool and npc['hurt']>=0
        assert 0<=d['pressure']<=100 and 0<=d['secret']<=2
        for ident,p in d['packs'].items():
            assert ident in ANIMALS and p['gu'] in ('',ANIMALS[ident].gu)
            assert p['leader']>=1 and type(p['delta']) is int and type(p['loss']) is int
            assert type(p['count']) is int and 0<=p['count']<=150000
            assert 1<=p['rank']<=5 and p['wound']>=0 and 0<=p['food']<=100
            assert len(p['coord'])==2 and all(type(n) is int and abs(n)<=500 for n in p['coord'])
        for site in d['sites']:
            assert 0<=site['stock']<=30 and 1<=site['rank']<=5
            assert 0<=site['kind']<len(SITES) and site['owner'] in keys


def fighting(actor,month):
    if not actor['alive'] or actor['hurt']>month:
        return 0
    use = catalogue()['worms'][actor['gu']]['use']
    return actor['rank']*15+int(use['power']*(.15 if use['kind']=='buff' else 9))


def politics(world,key,d):
    month = world['month']
    roll = stable_number(f"{key}/{month}/{d['seed']}")
    captain, outsider = d['captain'],d['outsider']
    wall,war = d['council']
    d['council'] = [max(0,wall-1)+roll%2,max(0,war-1)+(roll//2)%2]
    strength = fighting(captain,month)
    rival = fighting(outsider,month)
    notices = []
    def injury(npc):
        if npc['motive']=='Survival' or roll%9:
            npc['hurt'] = month+2
            notices.append(npc['name']+' injured.')
        else:
            npc['alive'] = False
            notices.append(npc['name']+' died.')
    ident = max(d['packs'],key=lambda i: ANIMALS[i].aggression*d['packs'][i]['count']*(2 if ANIMALS[i].prey else 1))
    d['bounty'] = ident
    p = d['packs'][ident]
    if strength:
        if wall>=war:
            d['guard'] += strength//4
        if p['count'] and (captain['motive']!='Survival' or p['rank']<=captain['rank']):
            n = reduce_pack(p,min(p['count']//3,strength//2))
            notices.append(f"Patrol culled {n} {ANIMALS[ident].name}.")
            if p['rank']*16>strength+roll%40:
                injury(captain)
        if war>wall and d['neighbor']:
            target = world['districts'][d['neighbor']]
            prize = target['sites'][1]
            defense = fighting(target['captain'],month)+target['council'][0]
            if prize['owner']!=key and roll%4==0 and fighting(captain,month):
                d['war'] = target['war'] = 3
                if strength+war+roll%21>defense+9:
                    prize['owner'] = key
                    notices.append('Annexed '+SITES[prize['kind']][0]+'.')
                    target['report'] = (target['report']+['Border site lost to '+key+'.'])[-6:]
                else:
                    injury(captain)
        if not d['war'] and d['sites'][1]['owner']!=key and wall>=war and roll%3==0:
            d['sites'][1]['owner'] = key
            notices.append('Recovered the border site.')
    if rival:
        if outsider['role']=='Raider':
            if rival+roll%30>strength+d['guard']:
                site = max(d['sites'],key=lambda s:s['stock'])
                site['stock'] = max(0,site['stock']-(12 if outsider['motive']=='Wealth' else 8))
                d['guard'] -= 8
                notices.append('Raider looted '+SITES[site['kind']][0]+'.')
            elif roll%3==0:
                injury(outsider)
        else:
            n = reduce_pack(p,min(p['count']//4,rival//(2 if outsider['motive']=='Renown' else 4)))
            notices.append(f"Wanderer hunted {n} beasts.")
            if p['rank']>outsider['rank'] and roll%4==0:
                injury(outsider)
    d['report'] = (d['report']+[f"M{month} "+line for line in notices])[-6:]


def migrate(world):
    """Plan against one snapshot. Migrants cannot move twice in one month."""
    moves = []
    districts = world['districts']
    for key in sorted(districts):
        d = districts[key]
        destination = districts.get(d['neighbor'])
        if not destination:
            continue
        for ident,p in d['packs'].items():
            if p['count']<20 or p['food']>=65:
                continue
            host = destination['packs'].get(ident)
            if not host or not host['count'] or host['food']<p['food']+20:
                continue
            amount = p['count']*ANIMALS[ident].mobility//500
            if amount:
                moves.append((p,host,amount))
    for p,host,amount in moves:
        amount = min(amount,150000-host['count'])
        p['count'] -= amount
        p['delta'] -= amount
        host['count'] += amount
        host['delta'] += amount
        host['rank'] = max(host['rank'],king_rank(host['count']))

