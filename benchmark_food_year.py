"""Compare starting markets with a funded Rank 5 outpost and harvest-day purchases."""
from world_loading import build_new_game
from world_options import WorldOptions
from economy import DAY,resource
from clans import clan_key
import territory as land
import wilderness


def trial(seed,size):
    game=build_new_game('Food trial',seed=seed,options=WorldOptions(size,1,64,64))
    loc=game.loc_sys
    loc.primeval_stones=10**9
    gu=game.gu
    home=loc.tiles_col[game.cur_loc][0]
    loc.cur_col=home['name']
    loc.cur_plc='Market Place'
    assert gu.here() and loc.active_market() is home['market']
    local=home['market'].specialty.removesuffix(' path').lower().replace(' ','_')
    rows={gu.acquire(f'local_{local}_1',True):dict(rank='local',meals=0,first_miss=None,died=None)}
    for rank in range(1,6):
        uid=gu.acquire('moonlight',True)
        gu.state['worms'][uid]['rank']=rank
        gu.state['worms'][uid]['next_feed']=int(gu.spec(uid)['feeding']['interval_hours']*3600)
        rows[uid]=dict(rank=rank,meals=0,first_miss=None,died=None)
    markets=[t['market'] for entries in loc.tiles_col.values() for t in entries]
    for day in range(1,361):
        loc.economy_time=(day-1)*DAY+DAY//2
        for half in (1,2):
            if half==2:
                loc.economy_time=day*DAY
                loc.caravans.advance(day)
                if day%30==0:wilderness.advance(game,day//30)
            gu.tick()
            for uid,row in rows.items():
                worm=gu.state['worms'].get(uid)
                if not worm:
                    if row['died'] is None:row['died']=day
                elif worm['missed_since'] is not None:
                    if row['first_miss'] is None:row['first_miss']=day
                elif worm['last_fed']==loc.economy_time:row['meals']+=1
    assert all(m.last_day==m.population.day==m.resident_gu.day==360 for m in markets)
    return list(rows.values())


def supported(seed,initial,stock_up=True,reserve=False):
    """Fund a chain of claims and compare buying on harvest day with just-in-time feeding."""
    game=build_new_game('Trial',seed=seed,options=WorldOptions(5,1,64,64))
    loc=game.loc_sys
    home=loc.tiles_col[game.cur_loc][0]
    key=clan_key(game.cur_loc,home['name'])
    loc.cur_col=home['name']
    loc.cur_plc='Market Place'
    loc.primeval_stones=10**7
    home['market'].primeval_stones=10**6
    start=land.home(key)
    q=[[start]]
    seen={start}
    for chain in q:
        if land.potential(seed,chain[-1])==5 and len(chain)>1:break
        for p in land.neighbors(chain[-1]):
            if p not in seen and land.inside(loc.world_economy.geography,p) and not loc.tiles_col.get(p):
                seen.add(p)
                q.append(chain+[p])
    else:raise ValueError('No reachable Rank 5 tile for this seed')
    for p in chain[1:]:land.invest(game,key,p)
    for i in range(4):land.invest(game,key,p)
    info=land.point_info(game,p)
    assert info['level']==5
    land.sync_exports(game)
    path=info['path']
    gu=game.gu
    uid=gu.acquire('pattern_'+path.removesuffix(' path').lower().replace(' ','_')+'_moon',True)
    gu.state['worms'][uid].update(rank=5,next_feed=DAY*15)
    game.user_items.append(resource(path,5,amount=initial))
    if reserve:gu.state["reserve"]=dict(days=30,limit=5000,floor=100)
    meals=0
    for day in range(1,361):
        loc.economy_time=day*DAY
        loc.caravans.advance(day)
        if day%30==0:wilderness.advance(game,day//30)
        if stock_up and day%30==0:gu.buy_resource(resource(path,5)['item'],10)
        gu.tick()
        worm=gu.state['worms'].get(uid)
        if not worm:break
        if worm['last_fed']==loc.economy_time:meals+=1
    land.validate(game.wild,set(game.wild['districts']),seed,64,64)
    return dict(path=path,claims=len(chain)-1,day=day,meals=meals,alive=bool(worm))

if __name__=='__main__':
    for seed in (143,144,145):
        print(seed,'Reserve order',supported(seed,5,False,True),flush=True)
        for initial,buy in ((0,True),(5,False),(5,True)):
            print(seed,initial,buy,supported(seed,initial,buy),flush=True)
    for size in (5,15):
        for seed in (143,144,145):
            print(size,seed,trial(seed,size),flush=True)
