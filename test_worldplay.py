import copy
import json
import unittest

from caravans import CaravanNetwork
from clans import clan_key, ensure_clans
from economy import DAY, TribeMarket, resource, unit_scale, legacy_value
from geography import Geography
from main import Game
from mao_generator import Map_generator
from map_modes import WorldEconomy
from missions import ClanMissions
from naming import stable_number
from currency import money as rounded_money


def freeze_legacy_world(test):
    """Keep historical convoy fixtures on their saved scheduler for regressions."""
    from unittest.mock import patch
    legacy = patch('caravans.CaravanNetwork.bootstrap')
    legacy.start(); test.addCleanup(legacy.stop)


def compact_startup(test):
    """Build a small world for tests of local gameplay and save round trips."""
    from unittest.mock import patch
    factory = lambda **kwargs:Map_generator(256,256,settlements=15,**kwargs)
    generation = patch('main.Map_generator',side_effect=factory)
    generation.start(); test.addCleanup(generation.stop)
from saves import capture, validate, SaveError


def small_world(game):
    terrain = [list('3'*22) for _ in range(12)]
    for r in range(1, 11):
        for c in range(1, 21):
            terrain[r][c] = '1'
    for c in range(2, 19):
        terrain[5][c] = '6'
    for c in (2, 8, 18):
        terrain[5][c] = '2'
    game.current_map.terrain = terrain
    game.current_map.player_pos = game.cur_loc = (5, 2)
    game.loc_nr = 2
    game.layer_cache.clear()
    local = game.loc_sys
    local.tiles_col.clear()
    game.gu.state['markets'].clear()
    game.teams.villages.clear()
    game.teams.cache.clear()
    game.teams.standing_cache.clear()
    game.teams.enabled = game.character is not None  # Historical V1 fixture.
    # Keep the historical convoy scheduler while applying current movement
    # rules, as a newly captured save only contains the current travel version.
    local.world_economy = WorldEconomy(712, 3, travel_version=2)
    local.world_economy.attach(terrain)
    local.economy_time = 0
    local.caravans = CaravanNetwork(local)
    local.current_map = game.current_map
    local.update_place('Settlement')
    local.place_nr = 2
    local.col_list_update((5, 2))
    tribe = local.ensure_collections()[0]
    local.cur_col = tribe['name']
    local.cur_plc = 'Mission Board'
    game.psc = None
    game.clans = None
    state = ensure_clans(game)
    key = clan_key((5, 2), tribe['name'])
    state['member'] = key
    state['records'][key].update(rank=1, relation=20)
    for coord, entries in local.tiles_col.items():
        for entry in entries:
            population = entry['market'].population
            group = 'Wood path' if coord == (5, 2) else 'Metal path' if coord == (5, 8) else 'Earth path'
            market = TribeMarket(group, 1, seed=population.seed)
            market.population = population
            population.farmland = population.total*2
            population.food = population.total*60
            market.regional = True
            market.coins = 5000
            for item in market.goods.values(): item['amount'] = 0
            market.goods[resource(group)['item']]['amount'] = 30000
            market.goods[resource('Food path')['item']]['amount'] = 80000
            for name,need in market.resident_gu.demand(14).items():
                market.goods[name]['amount'] = min(market.capacity,need)
            entry['market'] = market
    game.missions = ClanMissions(game)
    for route in local.caravans.routes.values():
        route['security'] = 100
    game.render_map()
    return tribe, key


def money(game):
    local = game.loc_sys
    return rounded_money(local.primeval_stones + sum(t['market'].coins+t['market'].population.household_stones
             for entries in local.tiles_col.values() for t in entries)
            + sum(s['fee'] for s in local.caravans.shipments.values())
            + (game.missions.active['escrow'] if game.missions.active else 0))


class GeographyTests(unittest.TestCase):
    def test_trade_neighbors_connect_village_clusters_across_regions(self):
        terrain = [list('3'*42) for _ in range(12)]
        for r in range(1, 11):
            for c in range(1, 41): terrain[r][c] = '0'
        for c in range(1, 41): terrain[5][c] = '6'
        for c in (2, 5, 8, 30, 33, 36): terrain[5][c] = '2'
        geo = Geography(terrain, 712, travel_version=1)
        self.assertEqual([coord for coord, route in geo.neighbors((5, 2))], [(5, 5), (5, 30)])
        self.assertTrue(all(route['hours'] > 0 for coord, route in geo.neighbors((5, 2))))

    def test_clusters_wilderness_and_all_villages_reachable(self):
        for seed in (1, 2, 3):
            terrain = Map_generator(60, 50, cities=4, seed=seed,generation=4,travel_version=1).generate()
            self.assertEqual(terrain, Map_generator(60, 50, cities=4, seed=seed,generation=4,travel_version=1).generate())
            terrain[25][30] = '2'
            geo = Geography(terrain, seed, travel_version=1)
            chars = {c for row in terrain for c in row}
            self.assertTrue({'2', '3', '5', '7', '8'} <= chars)
            self.assertNotIn('6',chars)
            self.assertLess(len(geo.settlements), 30)
            for village in geo.settlements:
                self.assertIsNotNone(geo.route((25, 30), village))
            economy = WorldEconomy(seed, 3, travel_version=1); economy.attach(terrain)
            for tile in ('0', '1', '3', '5', '6', '7', '8'):
                self.assertEqual(economy.specs((1, 1), tile), ())
            self.assertEqual(len(economy.specs((25, 30), '2')), 1)

    def test_routes_cannot_cross_river_without_bridge(self):
        terrain = [list('3333333'), list('3265233'), list('3333333')]
        geo = Geography(terrain, 1, travel_version=1)
        self.assertIsNone(geo.route((1, 1), (1, 4)))
        terrain[1][3] = '8'; geo.route.cache_clear()
        self.assertIsNotNone(geo.route((1, 1), (1, 4)))


class WorldPlayTests(unittest.TestCase):
    def setUp(self):
        compact_startup(self)
        self.game = Game(); self.game.window(False); self.game.root.withdraw()
        self.errors = []
        self.game.root.report_callback_exception = lambda *args: self.errors.append(args)
        self.tribe, self.key = small_world(self.game)
        freeze_legacy_world(self)

    def tearDown(self):
        self.assertFalse(self.errors)
        self.game.root.destroy()

    def clone(self):
        game = Game(); game.window(False, snapshot=validate(capture(self.game))); game.root.withdraw()
        return game


    def test_dispatch_reserves_real_cargo_and_money_then_replenishes_imports(self):
        network = self.game.loc_sys.caravans
        initial = money(self.game)
        self.game.dtime(DAY)
        self.assertTrue(network.shipments)
        shipment = next(s for s in network.shipments.values() if s['source'] == self.key and network.market(self.key).goods[s['item']]['rank'] == 0)
        self.assertEqual(shipment['stage'], 'Preparing')
        self.assertGreater(shipment['fee'], 0)
        target, item = shipment['target'], shipment['item']
        before = network.market(target).goods[item]['amount']
        self.assertEqual(before, 0)
        self.game.dtime((shipment['arrival_day']+1-network.day)*DAY)
        self.assertGreater(network.market(target).goods[item]['amount'], 0)
        self.assertEqual(money(self.game), initial)
        self.assertGreater(sum(r['delivered'] for r in network.routes.values()), 0)

    def test_daily_batched_and_save_interrupted_trade_are_identical(self):
        other = self.clone()
        try:
            self.game.dtime(40*DAY)
            for day in range(40):
                other.dtime(DAY)
                if day == 17:
                    saved = validate(json.loads(json.dumps(capture(other))))
                    reloaded = Game(); reloaded.window(False, snapshot=saved); reloaded.root.withdraw()
                    other.root.destroy(); other = reloaded
            self.assertEqual(self.game.loc_sys.caravans.to_state(), other.loc_sys.caravans.to_state())
            self.assertEqual(capture(self.game)['tribes'], capture(other)['tribes'])
            self.assertEqual(money(self.game), money(other))
        finally:
            other.root.destroy()

    def test_long_work_skip_matches_hour_and_day_steps_with_rent(self):
        local = self.game.loc_sys
        local.caravans.routes.clear()  # Isolate payroll ordering from transport.
        market = self.tribe['market']; market.regional = False
        market.coins = market.population.household_stones = 100
        local.cur_plc = 'Workplace'
        local.working = local.renting = True
        other = self.clone()
        try:
            self.game.dtime(20*DAY)
            for hour in range(20*24): other.dtime(3600)
            self.assertEqual(local.primeval_stones, other.loc_sys.primeval_stones)
            self.assertEqual(local.working, other.loc_sys.working)
            self.assertEqual(capture(self.game)['tribes'], capture(other)['tribes'])
        finally:
            other.root.destroy()

    def test_granary_contract_reserves_reward_and_changes_food_and_relations(self):
        game = self.game; population = self.tribe['market'].population
        population.food = 0; population.farmland = 0
        offer = next(m for m in game.missions.board() if m['kind'] == 'provisions')
        before = money(game)
        game.user_items = [resource('Food path', amount=offer['quantity'])]
        game.loc_sys.user_items = game.user_items
        treasury = self.tribe['market'].coins
        self.assertIn('accepted', game.missions.accept(offer['id']))
        self.assertEqual(self.tribe['market'].coins, treasury-offer['reward'])
        self.assertEqual(money(game), before)
        self.assertIn('Delivery completed', game.missions.complete())
        self.assertEqual(population.food, offer['quantity'])
        self.assertEqual(game.user_items[0]['amount'], 0)
        self.assertEqual(game.clans['records'][self.key]['relation'], 23)
        self.assertIsNone(game.missions.active)
        self.assertEqual(money(game), before)
        self.assertNotIn(offer['id'], [m['id'] for m in game.missions.board()])

    def test_failed_deadline_returns_escrow_and_stops_large_time_skip(self):
        game = self.game
        self.tribe['market'].population.food = 0
        offer = next(m for m in game.missions.board() if m['kind'] == 'provisions')
        game.missions.accept(offer['id'])
        before = money(game)
        game.dtime(50*360*DAY)
        self.assertEqual(game.loc_sys.economy_time, offer['deadline']+1)
        self.assertIsNone(game.missions.active)
        self.assertEqual(game.missions.history[-1]['result'], 'Failed')
        self.assertEqual(money(game), before)
        self.assertEqual(game.clans['records'][self.key]['relation'], 18)

    def test_patrol_affects_route_security_and_requires_clan_membership(self):
        game = self.game; network = game.loc_sys.caravans
        for route in network.routes.values(): route['security'] = 20
        offer = next(m for m in game.missions.board() if m['kind'] == 'patrol')
        game.clans['member'] = None; game.clans['records'][self.key]['rank'] = 0
        self.assertIn('reserved for members', game.missions.accept(offer['id']))
        game.clans['member'] = self.key; game.clans['records'][self.key]['rank'] = 1
        game.missions.accept(offer['id'])
        self.assertIn('Patrol completed', game.missions.complete())
        self.assertEqual(network.security(network.routes[offer['route']]), 45)
        self.assertEqual(game.clans['records'][self.key]['contribution'], 10)

    def test_leaving_clan_ends_member_contract_and_returns_reserved_reward(self):
        game = self.game; network = game.loc_sys.caravans
        for route in network.routes.values(): route['security'] = 20
        offer = next(m for m in game.missions.board() if m['kind'] == 'patrol')
        game.missions.accept(offer['id'])
        before = money(game)
        game.clans['member'] = None
        self.assertIn('membership ended', game.missions.expire())
        self.assertIsNone(game.missions.active)
        self.assertEqual(money(game), before)
        self.assertEqual(game.clans['records'][self.key]['contribution'], 0)

    def test_escort_uses_existing_convoy_moves_player_and_pays_once(self):
        game = self.game
        game.dtime(DAY)
        offer = next(m for m in game.missions.board() if m['kind'] == 'escort')
        network = game.loc_sys.caravans
        shipment = network.shipments[offer['shipment']]
        route = network.routes[shipment['route']]
        expected = tuple(route['end'] if shipment['target'] == route['b'] else route['start'])
        before = money(game)
        game.missions.accept(offer['id'])
        # Accepted contract and reserved freight survive a save/load.
        other = self.clone()
        try:
            other.loc_sys.cur_plc = 'Caravan Hall'
            self.assertIn('Convoy delivered', other.missions.complete())
            self.assertEqual(other.cur_loc, expected)
            self.assertEqual(other.current_map.player_pos, expected)
            self.assertEqual(other.loc_sys.cur_plc, 'Caravan Hall')
            self.assertIsNone(other.missions.active)
            self.assertEqual(money(other), before)
            cash = other.loc_sys.primeval_stones
            self.assertEqual(other.missions.complete(), 'No active contract.')
            self.assertEqual(other.loc_sys.primeval_stones, cash)
            validate(capture(other))
        finally:
            other.root.destroy()

    def test_abandon_and_full_store_cannot_duplicate_cargo_or_rewards(self):
        game = self.game
        offer = next(m for m in game.missions.board() if m['kind'] == 'supplies')
        game.missions.accept(offer['id'])
        before = money(game)
        game.user_items = [dict(self.tribe['market'].goods[offer['item']], amount=offer['quantity'])]
        self.tribe['market'].goods[offer['item']]['amount'] = self.tribe['market'].capacity
        self.assertIn('full', game.missions.complete())
        self.assertEqual(game.user_items[0]['amount'], offer['quantity'])
        game.missions.abandon()
        self.assertEqual(money(game), before)
        self.assertEqual(game.missions.abandon(), 'No active contract.')

    def test_corrupt_ledgers_rejected_before_loading(self):
        game = self.game; game.dtime(DAY)
        data = capture(game)
        shipment = next(iter(data['caravans']['shipments']))
        for mutate in (lambda d: d['caravans'].update(day=-1),
                       lambda d: d['caravans']['shipments'][shipment].update(quantity=d['caravans']['shipments'][shipment]['original']+1),
                       lambda d: d['caravans']['shipments'][shipment].update(target='ghost'),
                       lambda d: d['caravans']['shipments'][shipment].update(escort=True)):
            bad = copy.deepcopy(data); mutate(bad)
            with self.assertRaises(SaveError): validate(bad)

    def test_loss_is_accounted_and_warehouse_retains_cargo_when_shop_fills(self):
        network = self.game.loc_sys.caravans
        self.game.dtime(DAY)
        shipment = next(s for s in network.shipments.values() if s['source'] == self.key)
        route = network.routes[shipment['route']]
        source = network.market(shipment['source'])
        target = network.market(shipment['target'])
        # Force a reproducible encounter, independent of global random state.
        route['risk'] = 65; route['security'] = 10
        for seed in range(1000):
            if stable_number(f'{seed}:convoy:{shipment["id"]}') % 100 < 40:
                self.game.loc_sys.world_economy.seed = seed
                break
        before = money(self.game)
        guard = next(c for c in source.population.cohorts if c.job == 'Gu guard')
        source.population.change_resident(guard.first,rank=3)
        network._depart(shipment)
        self.assertGreater(shipment['lost'],0)
        self.assertEqual(shipment['quantity']+shipment['lost'], shipment['original'])
        target.goods[shipment['item']]['amount'] = target.capacity
        target.population.food = target.population.total*90
        network._arrive(shipment)
        self.assertEqual(shipment['stage'], 'Unloading')
        self.assertIn(shipment['id'], network.shipments)
        remaining = shipment['quantity']
        target.goods[shipment['item']]['amount'] = 0
        network._unload(shipment)
        self.assertEqual(target.goods[shipment['item']]['amount'], remaining)
        self.assertNotIn(shipment['id'], network.shipments)
        self.assertEqual(money(self.game), before)

    def test_departure_waits_for_living_qualified_guards(self):
        network = self.game.loc_sys.caravans
        self.game.dtime(DAY)
        shipment = next(s for s in network.shipments.values() if s['source'] == self.key)
        population = network.market(self.key).population
        guards = [c.first for c in population.cohorts if c.job == 'Gu guard']
        for serial in guards:
            # Remove the whole guard cohorts to represent a mobilization elsewhere.
            cohort = next(c for c in population.cohorts if c.first == serial)
            cohort.job = 'Resource keeper'
        population._index()
        departure = shipment['depart_day']
        before = money(self.game)
        self.game.dtime(DAY)
        self.assertEqual(shipment['stage'], 'Preparing')
        self.assertEqual(shipment['depart_day'], departure+7)
        self.assertEqual(money(self.game), before)
        validate(capture(self.game))

    def test_caravan_leaders_are_not_double_booked_and_claiming_is_not_joining(self):
        game = self.game; network = game.loc_sys.caravans
        game.dtime(DAY)
        shipments = [s for s in network.shipments.values() if s['source'] == self.key]
        self.assertEqual(len(shipments), 2)
        self.assertEqual(len({s['leader'] for s in shipments}), 2)
        offer = next(m for m in game.missions.board() if m['kind'] == 'escort')
        game.missions.accept(offer['id'])
        shipment = network.shipments[offer['shipment']]
        self.assertTrue(shipment['escort'])
        self.assertFalse(shipment['joined'])
        before = money(game)
        game.dtime(DAY)  # Accepting a posting does not put the player on the convoy.
        self.assertEqual(shipment['stage'], 'Traveling')
        self.assertFalse(shipment['joined'])
        self.assertIn('departed without you', game.missions.complete())
        self.assertEqual(money(game), before)
        self.assertFalse(shipment['escort'])
        validate(capture(game))


    def test_long_ui_skip_is_interruptible_and_leaves_a_valid_save(self):
        import time
        game = self.game
        game.request_time(50*360*DAY)
        game.root.after(30, game.cancel_time_advance)
        end = time.monotonic()+5
        while game.time_job is not None and time.monotonic() < end:
            game.root.update()
        self.assertIsNone(game.time_job)
        self.assertGreater(game.loc_sys.economy_time, 0)
        self.assertLess(game.loc_sys.economy_time, 50*360*DAY)
        validate(capture(game))

    def test_map_travel_uses_water_and_mountain_speed_penalties(self):
        game = self.game
        game.close_overlay()
        old_time = game.loc_sys.economy_time
        game.travel(1, 'right')  # An old road glyph now travels at plains speed.
        self.assertEqual(game.loc_sys.economy_time-old_time, 12*3600)
        r, c = game.current_map.player_pos
        game.current_map.terrain[r][c+1] = '5'
        game.travel(1, 'right')
        self.assertEqual(game.current_map.player_pos, (r, c+1))
        self.assertEqual(game.loc_sys.economy_time-old_time, 36*3600)
        game.current_map.terrain[r][c+2] = '3'
        game.travel(1, 'right')
        self.assertEqual(game.current_map.player_pos, (r, c+2))
        self.assertEqual(game.loc_sys.economy_time-old_time, 60*3600)

    def test_real_embedded_panels_buttons_and_heading_sort(self):
        game = self.game
        game.root.geometry('760x680'); game.root.deiconify()
        game.show_missions(); game.root.update()
        self.assertTrue(game.mission_tree.get_children())
        self.assertTrue(str(game.mission_tree).startswith(str(game.overlay)+'.'))
        self.assertEqual(game.mission_tree.winfo_toplevel(),game.root)
        game.root.tk.call(game.mission_tree.heading('reward', 'command'))
        game.show_caravans(); game.root.update()
        self.assertTrue(game.caravan_tree.get_children())
        self.assertEqual(game.caravan_tree.master.master, game.overlay)
        game.root.tk.call(game.caravan_tree.heading('days', 'command'))
        self.assertEqual(sum(isinstance(c, type(game.root)) for c in game.root.winfo_children()), 0)
        game.dtime(DAY)
        game.show_caravans(); game.root.update()
        game.caravan_tree.focus(game.caravan_tree.get_children()[0])
        game.caravan_tree.event_generate('<<TreeviewSelect>>'); game.root.update()
        footer = next(w for w in game.overlay.winfo_children() if w.winfo_manager() == 'pack' and w.pack_info()['side'] == 'bottom')
        self.assertLessEqual(footer.winfo_y()+footer.winfo_height(), game.overlay.winfo_height())
        self.assertGreater(game.caravan_tree.winfo_height(), 30)


if __name__ == '__main__':
    unittest.main()
