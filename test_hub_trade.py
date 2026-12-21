"""World startup, finite city circuits, real map movement and Gu commerce."""
import copy
import json
from types import MethodType, SimpleNamespace
import unittest

from caravans import CaravanNetwork
from currency import money
from economy import DAY, resource
from gu import GuNetwork
from location import Loc_sys
from map_modes import WorldEconomy
from unittest.mock import patch


def world():
    terrain = [list('3'*26)]
    terrain += [list('3'+'0'*24+'3') for _ in range(8)]
    terrain += [list('3'*26)]
    for c in (2,8,20):
        terrain[5][c] = '2'
    economy = WorldEconomy(712,4); economy.attach(terrain)
    local = SimpleNamespace(economy_time=0,tiles_col={},world_economy=economy,
        current_map=SimpleNamespace(terrain=terrain,player_pos=(5,2)),place_coord=(5,2),
        cur_col=None,place_nr=2,collection_traits=['a','b','c','d','e'])
    local.create_collections = MethodType(Loc_sys.create_collections,local)
    local.ensure_collections = MethodType(Loc_sys.ensure_collections,local)
    local.caravans = CaravanNetwork(local)
    local.game = SimpleNamespace(loc_sys=local)
    local.game.gu = GuNetwork(local.game)
    local.caravans.bootstrap()
    for entries in local.tiles_col.values():
        for tribe in entries:
            m = tribe['market']; m.population.farmland = m.population.total*2
    for route in local.caravans.routes.values(): route['security'] = 100
    return local


def coins(local):
    return money(sum(t['market'].primeval_stones+t['market'].population.household_stones
                  for entries in local.tiles_col.values() for t in entries)
                 +sum(s['fee']+s.get('purse',0) for s in local.caravans.shipments.values()))


def snapshot(local):
    return json.dumps(dict(network=local.caravans.to_state(),gu=local.game.gu.state,
        villages={str(coord):[dict(goods=t['market'].goods,purse=t['market'].primeval_stones,
             residents=t['market'].population.to_state(),gu=t['market'].resident_gu.to_state()) for t in tribes]
             for coord,tribes in local.tiles_col.items()}),sort_keys=True)


class WorldTradeTests(unittest.TestCase):
    def test_every_settlement_and_gu_shop_exist_without_visiting(self):
        local = world(); network = local.caravans
        self.assertEqual(set(local.tiles_col),set(local.world_economy.geography.settlements))
        self.assertEqual(set(network.assignments),set(local.game.gu.state['markets']))
        self.assertEqual(len(network.hubs),1)
        hub = next(iter(network.hubs))
        self.assertGreater(network.market(hub).population.total,30000)
        self.assertNotEqual(tuple(network.hubs[hub]['coord']),local.place_coord)
        self.assertTrue(all(r['hub'] == hub for r in network.routes.values()))
        before = snapshot(local); network.bootstrap()
        self.assertEqual(before,snapshot(local))
        local.economy_time=DAY; network.advance(1)
        self.assertTrue(all(market.population.day == 1 for market in map(network.market,network.assignments)))
        self.assertTrue(network.shipments)
        self.assertTrue(all(s['source'] in network.hubs for s in network.shipments.values()))

    def test_dispatch_arrival_and_return_conserve_real_coins_and_cargo(self):
        local=world(); network=local.caravans
        route=next(iter(network.routes.values()))
        home=route['hub']; target=route['b'] if route['a'] == home else route['a']
        name=resource('Water path')['item']
        source,dest=network.market(home),network.market(target)
        source.goods[name]['amount']=50000; dest.goods[name]['amount']=0
        before_money=coins(local)
        before_all={key:entry['amount'] for key,entry in source.goods.items()}
        before_resources=source.goods[name]['amount']+dest.goods[name]['amount']
        network._dispatch_hub(route)
        shipment=next(iter(network.shipments.values()))
        self.assertGreater(shipment['cargo'][name],0)
        self.assertEqual(dest.goods[name]['amount'],0)
        self.assertEqual(before_money,coins(local))
        for key,amount in before_all.items():
            self.assertEqual(source.goods[key]['amount']+shipment['cargo'].get(key,0),amount,key)
        self.assertEqual(before_resources,source.goods[name]['amount']+dest.goods[name]['amount']+shipment['cargo'][name])
        network._trade_stop(shipment)
        self.assertGreater(dest.goods[name]['amount'],0)
        self.assertEqual(shipment['stage'],'Returning')
        self.assertEqual(before_money,coins(local))
        self.assertEqual(before_resources,source.goods[name]['amount']+dest.goods[name]['amount']+shipment['cargo'][name])
        network._homecoming(shipment)
        self.assertFalse(network.shipments)
        self.assertEqual(before_money,coins(local))
        self.assertEqual(before_resources,source.goods[name]['amount']+dest.goods[name]['amount'])

    def test_positions_follow_land_and_camp_then_reverse_home(self):
        local=world(); network=local.caravans
        route=next(iter(network.routes.values())); network._dispatch_hub(route)
        shipment=next(iter(network.shipments.values()))
        network._depart(shipment)
        start=network.position(shipment,shipment['depart_day']*DAY)
        later=network.position(shipment,(shipment['depart_day']+2)*DAY)
        self.assertNotEqual(start,later)
        path=local.world_economy.geography.route(start, tuple(route['end']) if start == tuple(route['start']) else tuple(route['start']))['path']
        self.assertIn(later,path)
        self.assertEqual(network.position(shipment,shipment['depart_day']*DAY+13*3600),
                         network.position(shipment,shipment['depart_day']*DAY+22*3600))
        network._trade_stop(shipment)
        return_start=network.position(shipment,shipment['depart_day']*DAY)
        self.assertNotEqual(start,return_start)
        self.assertEqual(network.position(shipment,shipment['arrival_day']*DAY),start)

    def test_caravan_buys_gu_at_village_and_delivers_it_to_city(self):
        local=world(); network=local.caravans
        route=next(iter(network.routes.values())); home=route['hub']
        target=route['b'] if route['a']==home else route['a']
        network.market(target).specialty='Earth path'
        stock=local.game.gu.state['markets']; stock[target]['stock']['jade_skin']=3;stock[home]['stock']['jade_skin']=0
        before_money=coins(local)
        network._dispatch_hub(route); shipment=next(iter(network.shipments.values()))
        network._trade_stop(shipment)
        self.assertGreater(shipment['gu_bought'],0)
        count=shipment['gu_cargo']['jade_skin']
        self.assertEqual(stock[target]['stock']['jade_skin']+count,3)
        network._homecoming(shipment)
        self.assertEqual(stock[home]['stock']['jade_skin'],count)
        self.assertEqual(before_money,coins(local))

    def test_foreign_village_imports_require_caravans(self):
        local=world(); network=local.caravans
        village=next(k for k in network.assignments if k not in network.hubs)
        market=network.market(village)
        entry=resource('Fire path',amount=10); before=entry['amount']
        result=market.trade([entry],100,entry['item'],10,buying=False)
        self.assertEqual(result[1],0);self.assertEqual(entry['amount'],before)
        # Reading a shop cannot manufacture stock or spend resources.
        before=snapshot(local)
        for _ in range(3): local.game.gu.shop(village,network._villages[village])
        self.assertEqual(before,snapshot(local))

    def test_large_time_skip_matches_daily_steps_and_does_not_mint_stones(self):
        a,b=world(),world(); initial=coins(a)
        a.economy_time=35*DAY; a.caravans.advance(35)
        for day in range(1,36): b.economy_time=day*DAY; b.caravans.advance(day)
        self.assertEqual(snapshot(a),snapshot(b))
        self.assertEqual(coins(a),initial)
        self.assertTrue(a.caravans.history)

    def test_granary_imports_keep_working_villagers_productive(self):
        local=world(); network=local.caravans
        market=network.market(next(k for k in network.assignments if k not in network.hubs))
        pop=market.population; pop.farmland=0; pop.food=pop.total*5
        self.assertGreater(pop.summary()['normal_output'],0)
        market.advance(DAY)
        self.assertGreater(pop.summary()['normal_output'],0)
        pop.food=0
        self.assertEqual(pop.summary()['normal_output'],0)


class WorldIntegrationTests(unittest.TestCase):
    def test_older_world_without_character_also_loads_all_settlements(self):
        from main import Game
        from saves import capture,validate
        game=Game(); other=None
        try:
            with patch('location.WorldEconomy',side_effect=lambda seed,generation:WorldEconomy(seed,3)), \
                    patch('caravans.CaravanNetwork.bootstrap'):
                game.window(False)
            game.root.withdraw()
            game.loc_sys.ensure_collections()
            # No frontier records exist on a lazy generation-3 map.
            game.wild=None
            data=validate(capture(game))
            self.assertEqual(data['caravans']['version'],1)
            self.assertIsNone(game.character)
            self.assertLess(len(data['tribes']),len(game.loc_sys.world_economy.geography.settlements))
            other=Game(); other.window(False,snapshot=data);other.root.withdraw()
            network=other.loc_sys.caravans
            self.assertTrue(network.world_active)
            self.assertEqual(set(other.loc_sys.tiles_col),set(other.loc_sys.world_economy.geography.settlements))
            for tile in data['tribes']:
                for old,live in zip(tile['entries'],other.loc_sys.tiles_col[tuple(tile['coord'])]):
                    self.assertEqual(old['population'],live['market'].population.to_state())
                    self.assertEqual(old['market']['resident_gu'],live['market'].resident_gu.to_state())
            validate(capture(other))
        finally:
            if hasattr(game,'root'): game.root.destroy()
            if other: other.root.destroy()

    def test_academy_keeps_world_gu_and_travelling_circuits_survive_reload(self):
        from main import Game
        from character import APPEARANCE, make_character
        from saves import capture, validate, SaveError
        import random
        game=Game()
        game.character=make_character('River',15,'Woman',{k:v[0] for k,v in APPEARANCE.items()},
                                      'Mortal family',random.Random(2))
        game.gs='Woman'
        # Deterministic production startup, not a mocked bootstrap or scheduler.
        from mao_generator import Map_generator
        factory = lambda **kwargs:Map_generator(settlements=15,**kwargs)
        with patch('location.WorldEconomy',side_effect=lambda seed,generation: WorldEconomy(2,generation)), \
                patch('main.Map_generator',side_effect=factory):
            game.window(False)
        game.root.withdraw(); other=None
        try:
            network=game.loc_sys.caravans
            self.assertTrue(network.world_active)
            self.assertEqual(len(game.gu.state['markets']),len(network.assignments))
            self.assertEqual(game.academy['status'],'Ceremony')
            # The real coordinator deliberately refuses time before awakening.
            # Complete that start gate, then rest while testing trade/reloads.
            from academy import ceremony
            for _ in range(4):ceremony(game)
            game.player_planner.enable()
            game.daily_schedule['slots']=[dict(kind='rest',place='Home') for _ in range(96)]
            game.player_planner.sync_legacy()
            game.dtime(4*DAY,stop_for_gu=False)
            data=validate(capture(game))
            self.assertTrue(network.shipments)
            bad=copy.deepcopy(data)
            shipment=next(iter(bad['caravans']['shipments'].values()))
            shipment['purse']=-1
            with self.assertRaises(SaveError): validate(bad)
            bad=copy.deepcopy(data)
            bad['caravans']['assignments'].pop(next(iter(network.assignments)))
            with self.assertRaises(SaveError): validate(bad)
            other=Game(); other.window(False,snapshot=data); other.root.withdraw()
            before=network.markers()
            for coord in before:
                if coord not in game.loc_sys.world_economy.hubs and coord != game.current_map.player_pos:
                    game.show_map_coord(coord)
                    from map_ui_test_support import wait_for_map
                    wait_for_map(game)
                    index = game.map_index(coord)
                    self.assertIsNotNone(index)
                    self.assertEqual(game.map.get(index,index+'+1c'),'>')
                    break
            game.show_caravans(); game.root.update_idletasks()
            self.assertEqual(len(game.convoy_tree.get_children()),len(network.shipments))
            game.close_overlay()
            game.dtime(3*DAY,stop_for_gu=False); other.dtime(3*DAY,stop_for_gu=False)
            a,b=capture(game),capture(other)
            for key in ('tribes','caravans','teams','gu','local','player'):
                self.assertEqual(a[key],b[key],key)
        finally:
            game.root.destroy()
            if other: other.root.destroy()


if __name__ == '__main__': unittest.main()
