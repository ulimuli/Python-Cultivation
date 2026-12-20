"""Benchmark every daily NPC ledger without Tk or approximating distant villages."""
import argparse
import cProfile
import pstats
import statistics
import time
from types import MethodType, SimpleNamespace

from caravans import CaravanNetwork
from currency import money
from economy import DAY
from gu import GuNetwork
from location import Loc_sys
from mao_generator import Map_generator
from map_modes import WorldEconomy
from missions import ClanMissions
from teams import TeamNetwork


def total_stones(local):
    return money(sum(t['market'].primeval_stones+t['market'].population.household_stones
        for entries in local.tiles_col.values() for t in entries)
        +sum(s['fee']+s.get('purse',0) for s in local.caravans.shipments.values())
        +sum(t['escrow'] for v in local.game.teams.villages.values() for t in v['tasks'].values()))


def world(settlements=300, width=600, height=600, generation=6):
    generator = Map_generator(width=width,height=height,generation=generation,settlements=settlements,seed=184)
    terrain = generator.generate()
    r,c = generator.start_position
    terrain[r][c] = '2'
    economy = WorldEconomy(184,generation); economy.attach(terrain)
    local = SimpleNamespace(economy_time=0,tiles_col={},world_economy=economy,
        current_map=SimpleNamespace(terrain=terrain,player_pos=(r,c)),place_coord=(r,c),
        cur_col=None,place_nr=2,collection_traits=['a','b','c','d','e'])
    local.create_collections = MethodType(Loc_sys.create_collections,local)
    local.ensure_collections = MethodType(Loc_sys.ensure_collections,local)
    local.caravans = CaravanNetwork(local)
    local.game = SimpleNamespace(loc_sys=local,character=None,cur_loc=(r,c))
    local.game.gu = GuNetwork(local.game)
    local.game.teams = TeamNetwork(local.game)
    local.game.missions = ClanMissions(local.game)
    local.caravans.bootstrap()
    return local


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--settlements',type=int,default=300)
    parser.add_argument('--days',type=int,default=2)
    parser.add_argument('--width',type=int,default=600)
    parser.add_argument('--height',type=int,default=600)
    parser.add_argument('--generation',type=int,default=6)
    parser.add_argument('--profile',action='store_true')
    args = parser.parse_args()
    started = time.perf_counter()
    local = world(args.settlements,args.width,args.height,args.generation)
    print(f'Startup: {time.perf_counter()-started:.3f} s; settlements {len(local.tiles_col)}; '
          f'cities {len(local.caravans.hubs)}; routes {len(local.caravans.routes)}',flush=True)
    village_days = [r['days'] for r in local.caravans.routes.values()
                    if not (r['a'] in local.caravans.hubs and r['b'] in local.caravans.hubs)]
    if village_days:
        print(f'Ordinary village links: {len(village_days)}; '
              f'median {statistics.median(village_days):g} days; max {max(village_days)} days; '
              f'over 90 days {sum(d > 90 for d in village_days)/len(village_days):.1%}; '
              f'home ordinary {local.place_coord not in local.world_economy.hubs}',flush=True)
    before = total_stones(local)
    profiler = cProfile.Profile() if args.profile else None
    started = time.perf_counter()
    if profiler: profiler.enable()
    local.economy_time = args.days*DAY
    local.caravans.advance(args.days)
    if profiler: profiler.disable()
    print(f'{args.days} complete days: {time.perf_counter()-started:.3f} s; '
          f'caravans {len(local.caravans.shipments)}; '
          f'mission tasks {sum(len(v["tasks"]) for v in local.game.teams.villages.values())}; '
          f'stone change {total_stones(local)-before:.9f}',flush=True)
    if profiler:
        pstats.Stats(profiler).sort_stats('cumtime').print_stats(30)
    assert abs(total_stones(local)-before) < .000001
    assert all(t['market'].population.day == args.days and t['market'].resident_gu.day == args.days
               for entries in local.tiles_col.values() for t in entries)
    assert all(record['last_day'] == args.days for record in local.game.gu.state['markets'].values())
    print('Every population, resident Gu and shop clock advanced.',flush=True)


if __name__ == '__main__':
    run()
