"""Physical five-region commerce, weighted wall transit and legacy contracts."""
import copy
import math
from types import MethodType, SimpleNamespace
import unittest

from caravans import CaravanNetwork
from clans import clan_key
from economy import DAY, resource
from geography import Geography
from gu import GuNetwork
from location import Loc_sys
from mao_generator import Map_generator
from map_modes import WorldEconomy
from test_hub_trade import coins, world as legacy_world


def world(travel_version=2):
    seed = 184
    terrain = Map_generator(width=72,height=60,cities=9,seed=seed,generation=5,
                            travel_version=travel_version).generate()
    start = next((r,c) for r,row in enumerate(terrain) for c,tile in enumerate(row) if tile == '9')
    terrain[start[0]][start[1]] = '2'
    economy = WorldEconomy(seed,5); economy.attach(terrain)
    economy.geography = Geography(terrain,seed,generation=5,travel_version=travel_version)
    local = SimpleNamespace(economy_time=0,tiles_col={},world_economy=economy,
        current_map=SimpleNamespace(terrain=terrain,player_pos=start),place_coord=start,
        cur_col=None,place_nr=2,collection_traits=['a','b','c','d','e'])
    local.create_collections = MethodType(Loc_sys.create_collections,local)
    local.ensure_collections = MethodType(Loc_sys.ensure_collections,local)
    local.caravans = CaravanNetwork(local)
    local.game = SimpleNamespace(loc_sys=local)
    local.game.gu = GuNetwork(local.game)
    local.caravans.bootstrap()
    for route in local.caravans.routes.values():
        route['security'] = 100
    return local


def crossing(local):
    geo = local.world_economy.geography
    return next(route for route in local.caravans.routes.values()
                if geo.route(tuple(route['start']),tuple(route['end']))['walls'])


def at_travel_hour(shipment, hours):
    days,remainder = divmod(hours,12)
    return (shipment['depart_day']+days)*DAY+remainder*3600


class RegionalTradeTests(unittest.TestCase):
    def test_all_five_regions_have_cities_and_form_one_physical_trade_network(self):
        local = world(); network = local.caravans; geo = local.world_economy.geography
        regions = {geo.region(tuple(hub['coord']))['major_region'] for hub in network.hubs.values()}
        self.assertEqual(regions,{'central_continent','northern_plains','southern_border','eastern_sea','western_desert'})
        coordinates = {clan_key(coord,tribe['name']):coord
                       for coord,tribes in local.tiles_col.items() for tribe in tribes}
        for village,city in network.assignments.items():
            self.assertEqual(geo.region(tuple(network.hubs[city]['coord']))['major_region'],
                             geo.region(coordinates[village])['major_region'])
        linked = {next(iter(network.hubs))}
        while True:
            expanded = linked | {key for route in network.routes.values()
                                  if route['a'] in linked or route['b'] in linked
                                  for key in (route['a'],route['b']) if key in network.hubs}
            if expanded == linked:
                break
            linked = expanded
        self.assertEqual(linked,set(network.hubs))
        paths = [geo.route(tuple(route['start']),tuple(route['end'])) for route in network.routes.values()]
        self.assertGreaterEqual(sum(bool(path['walls']) for path in paths),4)
        self.assertTrue(any(any(geo.terrain[r][c] == 'o' for r,c in path['path']) for path in paths))
        self.assertTrue(any(len(path['walls']) >= 2 for path in paths))

    def test_weighted_crossings_keep_the_caravan_visibly_inside_the_wall(self):
        local = world(); network = local.caravans; geo = local.world_economy.geography
        route = crossing(local); network._dispatch_hub(route)
        shipment = next(s for s in network.shipments.values() if s['route'] == route['id'])
        network._depart(shipment)
        start = tuple(route['start'] if shipment['source'] == route['a'] else route['end'])
        end = tuple(route['end'] if shipment['source'] == route['a'] else route['start'])
        physical = geo.route(start,end)
        before = 0
        candidate = None
        for previous,coord in zip(physical['path'],physical['path'][1:]):
            step = geo.step_hours(previous,coord,rank=3)
            if geo.wall(coord) and step > 16:
                candidate = coord,before,step
                break
            before += step
        self.assertIsNotNone(candidate)
        coord,before,step = candidate
        first = at_travel_hour(shipment,before+min(12,step/2)+.1)
        second = at_travel_hour(shipment,before+min(12,step/2)+2.1)
        self.assertEqual(network.position(shipment,first),coord)
        self.assertEqual(network.position(shipment,second),coord)
        self.assertIn(geo.wall(coord)['name'],network.transit(shipment,first))
        self.assertEqual(network.position(shipment,shipment['depart_day']*DAY+13*3600),
                         network.position(shipment,shipment['depart_day']*DAY+22*3600))
        self.assertEqual(network.position(shipment,shipment['arrival_day']*DAY),end)

    def test_interregional_goods_gu_and_stones_are_finite_and_arrive_at_trade_stop(self):
        local = world(); network = local.caravans; geo = local.world_economy.geography
        home = next(key for key,hub in network.hubs.items()
                    if geo.region(tuple(hub['coord']))['major_region'] == 'northern_plains')
        target = next(key for key,hub in network.hubs.items()
                      if geo.region(tuple(hub['coord']))['major_region'] == 'southern_border')
        network._hub_route(home,target,tuple(network.hubs[home]['coord']),tuple(network.hubs[target]['coord']),home)
        route = network.routes[min(home,target)+' -> '+max(home,target)]
        # Dispatch starts at the northern producer, whichever clan sorts first.
        route['departures'] = int(home == route['b'])
        source,dest = network.market(home),network.market(target)
        source.specialty = 'Ice and snow path'
        name = resource('Ice and snow path',1)['item']
        source.goods[name]['amount'] = 50000; dest.goods[name]['amount'] = 0
        for record in local.game.gu.state['markets'].values():
            for ident in record['stock']:
                record['stock'][ident] = 0
        gu_id = 'local_ice_and_snow_1'
        records = local.game.gu.state['markets']
        records[home]['stock'][gu_id] = 6
        money_before = coins(local)
        network._dispatch_hub(route)
        shipment = next(s for s in network.shipments.values() if s['route'] == route['id'])
        self.assertEqual(shipment['source'],home)
        self.assertGreater(shipment['cargo'][name],0)
        self.assertGreater(shipment['gu_cargo'][gu_id],0)
        self.assertEqual(dest.goods[name]['amount'],0)
        self.assertEqual(records[target]['stock'][gu_id],0)
        self.assertEqual(source.goods[name]['amount']+shipment['cargo'][name],50000)
        self.assertEqual(records[home]['stock'][gu_id]+shipment['gu_cargo'][gu_id],6)
        self.assertEqual(coins(local),money_before)
        self.assertGreaterEqual(shipment['arrival_day']-shipment['depart_day'],route['days'])
        outbound = network.travel_days(route,home)
        returning = network.travel_days(route,home,returning=True)
        required = shipment['gu_cargo'][gu_id]*(outbound+returning+3)
        self.assertGreaterEqual(shipment['cargo'][name],required)
        network._trade_stop(shipment)
        self.assertGreater(dest.goods[name]['amount'],0)
        self.assertGreater(records[target]['stock'][gu_id],0)
        self.assertEqual(source.goods[name]['amount']+dest.goods[name]['amount']+shipment['cargo'][name],50000)
        self.assertEqual(records[home]['stock'][gu_id]+records[target]['stock'][gu_id]+shipment['gu_cargo'][gu_id],6)
        self.assertEqual(coins(local),money_before)
        self.assertEqual(shipment['arrival_day']-shipment['depart_day'],returning)

    def test_restore_preserves_funded_crossings_and_map_positions(self):
        local = world(); network = local.caravans
        route = crossing(local); network._dispatch_hub(route)
        shipment = next(iter(network.shipments.values())); network._depart(shipment)
        state = network.to_state()
        clone = CaravanNetwork(local); clone.restore(state)
        self.assertEqual(clone.to_state(),state)
        for hour in (0,12,36,72):
            now = at_travel_hour(shipment,hour)
            self.assertEqual(clone.position(clone.shipments[shipment['id']],now),network.position(shipment,now))
        self.assertEqual(clone.transit(clone.shipments[shipment['id']]),network.transit(shipment))



    def test_generation_four_retains_its_contracted_days_and_no_regional_wall_detail(self):
        local = legacy_world(); network = local.caravans
        route = next(iter(network.routes.values()))
        network._dispatch_hub(route)
        shipment = next(iter(network.shipments.values()))
        before = copy.deepcopy(network.to_state())
        for returning in (False,True):
            self.assertEqual(network.travel_days(route,shipment['source'],returning),route['days'])
        self.assertEqual(network.transit(shipment),'')
        self.assertEqual(before,network.to_state())
        self.assertEqual(shipment['arrival_day']-shipment['depart_day'],route['days'])


if __name__ == '__main__':
    unittest.main()
