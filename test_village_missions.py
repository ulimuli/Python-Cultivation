"""Local mission markers are views of real contracts, never a second ledger."""
import copy
from dataclasses import replace
import unittest
from unittest import mock

from economy import DAY
from test_mission_hall import hall_game, funds
from village_layout import VillageLayout
from village_missions import (MissionSite, coordinate_for_place, destination,
                              ident_from_place, local_bounds, mission_sites,
                              parse_place, place_for_site, resolve_site,
                              site_for_place, task_destination)


def local_game():
    game, key, tribe = hall_game()
    local = game.loc_sys
    local.place_coord = tuple(map(int, key.partition(':')[0].split(',')))
    pop = tribe['market'].population
    layout = VillageLayout(pop.seed, pop.next_id,
                           residency=tuple((c.first, c.first+c.count, c.status) for c in pop.cohorts))
    game.missions.board()  # The ordinary board action owns notice generation.
    return game, key, tribe, layout


class LocalMissionTests(unittest.TestCase):
    def test_expired_canonical_address_cannot_be_reused_for_another_clan(self):
        game,key,tribe,layout = local_game()
        site = mission_sites(game.loc_sys,tribe,layout)[0]
        game.missions.hall.villages.clear()
        self.assertIsNotNone(site_for_place(game.loc_sys,tribe,layout,site.place_key))
        other = dict(tribe,name='Another clan')
        self.assertIsNone(site_for_place(game.loc_sys,other,layout,site.place_key))

    def test_rendering_and_click_resolution_are_read_only_and_use_actual_ids(self):
        game, key, tribe, layout = local_game()
        local = game.loc_sys
        def state():
            market = tribe['market']
            return copy.deepcopy((game.missions.to_state(), game.teams.to_state(),
                                  game.gu.state, market.population.to_state(), market.goods,
                                  market.coins, local.economy_time))
        before = state()
        board_ids = set(game.missions.hall.villages[key]['offers'])
        sites = mission_sites(local, tribe, layout)
        self.assertEqual({site.id for site in sites}, board_ids)
        self.assertGreaterEqual(len(sites), 24)
        for site in sites:
            self.assertEqual(resolve_site(local, tribe, layout, site.place_key), site)
            self.assertEqual(coordinate_for_place(site.place_key), site.coord)
            self.assertEqual(site.status, 'Available')
            self.assertEqual(site.deadline,game.missions.hall.villages[key]['offers'][site.id]['deadline'])
        self.assertEqual(state(), before)

    def test_building_duties_use_the_actual_offices_and_gate(self):
        _, _, _, layout = local_game()
        checks = [('watch', 'Granary: watch 1', 'Clan Treasury'),
                  ('watch', 'Academy: watch 1', 'Clan Academy'),
                  ('watch', 'Market: watch 3', 'Market Place'),
                  ('repair', 'Repair workshop tools', 'Workplace'),
                  ('repair', 'Repair treasury shelves', 'Clan Treasury'),
                  ('provisions', 'Granary ration delivery 1', 'Clan Treasury'),
                  ('supplies', 'Supply village workshops', 'Workplace')]
        for kind, title, place in checks:
            with self.subTest(kind=kind, title=title):
                _, actual, coord = destination(layout, dict(kind=kind, title=title))
                self.assertEqual(actual, place)
                self.assertEqual(coord, layout.landmark(place).entrance)
        self.assertEqual(destination(layout, dict(kind='watch', title='Village gate: watch 1'))[2], layout.entry)

    def test_real_patrol_and_discovery_sites_are_stable_in_the_countryside(self):
        game, key, tribe, layout = local_game()
        offers = game.missions.board()
        patrol = next(offer for offer in offers if offer['kind'] == 'patrol')
        a = destination(layout, patrol)
        b = destination(VillageLayout(layout.seed, layout.capacity), copy.deepcopy(patrol))
        self.assertEqual(a, b)
        r, c = a[2]
        self.assertFalse(0 <= r < layout.height and 0 <= c < layout.width)
        discovery = dict(patrol, kind='discovery', id=key+'|hall|discovery:real-gu', title='Find a wild Gu')
        self.assertNotEqual(a[2], destination(layout, discovery)[2])
        self.assertEqual(task_destination(layout, dict(offer=patrol, job=patrol['title'])), a)

    def test_funded_npc_claim_moves_the_same_id_and_actual_members(self):
        game, key, tribe, layout = local_game()
        offer = next(offer for offer in game.missions.board() if offer['kind'] == 'patrol')
        group = game.teams._choose(key, 'Gu')
        before = funds(game)
        self.assertTrue(game.missions.hall._claim(key, offer, group, 0))
        site = resolve_site(game.loc_sys, tribe, layout, offer['id'])
        task = next(task for task in game.teams.villages[key]['tasks'].values() if task['offer']['id'] == offer['id'])
        self.assertEqual(site.status, 'Group at work')
        self.assertEqual(site.members, tuple(task['members']))
        self.assertEqual(site.group, group['id'])
        self.assertEqual(site.deadline,offer['deadline'])
        self.assertEqual(site.coord, task_destination(layout, task, game.loc_sys.caravans)[2])
        self.assertEqual(funds(game), before)
        self.assertEqual(sum(s.id == offer['id'] for s in mission_sites(game.loc_sys, tribe, layout)), 1)

    def test_player_claim_and_abandon_use_existing_escrow_and_clear_marker(self):
        game, key, tribe, layout = local_game()
        offer = next(offer for offer in game.missions.board() if offer['kind'] == 'watch')
        before = funds(game)
        self.assertIn('accepted', game.missions.accept(offer['id']))
        site = resolve_site(game.loc_sys, tribe, layout, offer['id'])
        self.assertEqual(site.status, 'Your contract')
        self.assertEqual(site.deadline,game.missions.active['deadline'])
        self.assertEqual(funds(game), before)
        game.missions.abandon()
        self.assertIsNone(resolve_site(game.loc_sys, tribe, layout, offer['id']))
        self.assertEqual(funds(game), before)
        old_address = site_for_place(game.loc_sys, tribe, layout, site.place_key)
        self.assertEqual(old_address.coord, site.coord)
        self.assertFalse(old_address.available)
        self.assertEqual(old_address.status, 'Former mission site')

    def test_claimed_marker_survives_save_state_reconstruction(self):
        game, key, tribe, layout = local_game()
        offer = next(offer for offer in game.missions.board() if offer['kind'] == 'patrol')
        group = game.teams._choose(key, 'Gu')
        self.assertTrue(game.missions.hall._claim(key, offer, group, 0))
        before = mission_sites(game.loc_sys, tribe, layout)
        missions, teams = game.missions.to_state(), game.teams.to_state()
        game.missions.restore(copy.deepcopy(missions))
        game.teams.restore(copy.deepcopy(teams))
        other_layout = VillageLayout(layout.seed, layout.capacity)
        self.assertEqual(mission_sites(game.loc_sys, tribe, other_layout), before)

    def test_actual_caravan_musters_locally_then_leaves_for_the_world(self):
        game, _, _, _ = local_game()
        local, network = game.loc_sys, game.loc_sys.caravans
        route = next(iter(network.routes.values()))
        home = route['hub']
        network._dispatch_hub(route)
        shipment = next(iter(network.shipments.values()))
        tribe = network._villages[home]
        local.place_coord = tuple(map(int, home.partition(':')[0].split(',')))
        pop = tribe['market'].population
        layout = VillageLayout(pop.seed, pop.next_id)
        offer = next(o for o in game.missions.hall.available(home) if o['kind'] == 'escort')
        site = resolve_site(local, tribe, layout, offer['id'])
        self.assertEqual(site.coord, layout.landmark('Caravan Hall').entrance)
        game.missions.active = dict(offer, accepted=0)
        shipment['stage'] = 'Traveling'
        site = resolve_site(local, tribe, layout, offer['id'])
        self.assertTrue(site.away)
        self.assertIsNone(site.coord)
        self.assertEqual(site.route, ())
        self.assertEqual(site.status, 'Your contract')

    def test_stale_unfunded_expired_hostile_and_claimed_notices_are_filtered(self):
        game, key, tribe, layout = local_game()
        offers = game.missions.board()
        offer = next(o for o in offers if o['kind'] == 'watch')
        stale = dict(offer, deadline=0)
        self.assertEqual(mission_sites(game.loc_sys, tribe, layout, available=[stale]), ())
        coins = tribe['market'].coins
        tribe['market'].coins = 0
        self.assertEqual(mission_sites(game.loc_sys, tribe, layout, available=[offer]), ())
        tribe['market'].coins = coins
        game.clans['records'][key]['people'][offer['issuer']] = -30
        self.assertEqual(mission_sites(game.loc_sys, tribe, layout, available=[offer]), ())

    def test_self_contained_places_preserve_unicode_ids_and_expired_positions(self):
        site = MissionSite('1,2:青 clan|hall|find:worm', 'Your contract', 'discovery',
                           'Find % rare: Gu / 青', (-36, 71), 'Wild Gu habitat', 8, 99)
        parsed = parse_place(site.place_key)
        self.assertEqual(parsed.id, site.id)
        self.assertEqual(parsed.coord, site.coord)
        self.assertEqual(parsed.kind, site.kind)
        self.assertEqual(parsed.name, site.title)
        self.assertEqual(ident_from_place(site.place_key), site.id)
        self.assertEqual(place_for_site(site.id, site.coord, site.kind, site.title), site.place_key)
        for malformed in ('Clan Hall', None, 'Mission site:v1:x:2:a:b:c', 'Mission site:v1:1:2'):
            self.assertIsNone(parse_place(malformed))
            self.assertIsNone(coordinate_for_place(malformed))

    def test_no_fake_sites_without_notices_and_no_resident_materialization(self):
        game, key, tribe, layout = local_game()
        with mock.patch.object(tribe['market'].population, 'resident', side_effect=AssertionError('enumerated a person')):
            huge = VillageLayout(layout.seed, 2_000_000_000)
            sites = mission_sites(game.loc_sys, tribe, huge)
            self.assertLess(len(sites), 100)
            self.assertTrue(sites)
        game.missions.hall.villages[key]['offers'].clear()
        self.assertEqual(mission_sites(game.loc_sys, tribe, layout), ())

    def test_fit_expands_only_for_real_local_sites_not_away_convoys(self):
        _, _, _, layout = local_game()
        a = MissionSite('real', 'Available', 'patrol', 'Patrol', (-10, -40), 'Trail', 4, DAY)
        away = replace(a, id='away', coord=None, away=True)
        self.assertEqual(local_bounds(layout, [away]), layout.bounds)
        bounds = local_bounds(layout, [a, away])
        self.assertLessEqual(bounds[0], -18)
        self.assertLessEqual(bounds[1], -48)
        self.assertEqual(bounds[2:], layout.bounds[2:])


if __name__ == '__main__':
    unittest.main()
