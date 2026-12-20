"""Physical mission saves keep the geography that established their itinerary."""
import copy
import unittest

from clans import clan_key, ensure_clans, sync_legacy
from economy import DAY
from mission_hall import local_journey
from saves import capture, restore_world, validate
from test_chunk_saves import headless_game
from frontier import Frontier, party_position
from village_layout import VillageLayout
from village_missions import (coordinate_for_place, destination, place_for_site,
                              resolve_site, site_for_place, task_destination)


def game_at_hall():
    game = headless_game()
    from employment import initial
    local = game.loc_sys
    local.employment = initial()
    tribe = local.ensure_collections()[0]
    key = clan_key(local.place_coord, tribe['name'])
    local.cur_col, local.cur_plc = tribe['name'], 'Mission Board'
    local.hour, local.minute, local.second = game.hour, game.minute, game.second
    state = ensure_clans(game)
    state['member'] = key
    state['records'][key].update(rank=1, relation=30)
    sync_legacy(game)
    game.academy['status'] = 'Legacy'
    game.refresh_stats = lambda: None
    return game, key, tribe


def restore_headless(data):
    game = headless_game()
    for key, value in data['player'].items():
        setattr(game, key, copy.deepcopy(value))
    game.loc_sys.tiles_col.clear()
    restore_world(game, data)
    game.refresh_stats = lambda: None
    return game


class VillageCompatibilityTests(unittest.TestCase):
    def test_current_player_records_explicitly_use_new_geography(self):
        game, _, tribe = game_at_hall()
        offer = next(offer for offer in game.missions.board() if offer['kind'] == 'watch' and offer['rank'] == 1)
        self.assertIn('accepted', game.missions.accept(offer['id']))
        self.assertEqual(game.missions.active['layout_version'], 3)
        current = Frontier(tribe['market'].population.seed)
        self.assertEqual(tuple(game.missions.active['local_site']), destination(current, offer)[2])
        self.assertEqual(validate(capture(game))['missions']['active']['layout_version'], 3)

    def test_v1_player_save_roundtrips_without_moving_active_pin_or_visited_token(self):
        game, _, tribe = game_at_hall()
        population = tribe['market'].population
        old = VillageLayout(population.seed, population.next_id, layout_version=1)
        current = VillageLayout(population.seed, population.next_id)
        offer = next(offer for offer in game.missions.board() if offer['kind'] == 'watch' and offer['rank'] == 1
                     and destination(old, offer)[2] != destination(current, offer)[2])
        self.assertIn('accepted', game.missions.accept(offer['id']))
        active = game.missions.active
        active.pop('layout_version')
        old_coord = destination(old, offer)[2]
        active['local_site'] = list(old_coord)
        token = place_for_site(active['id'], old_coord, active['kind'], active['title'])
        game.loc_sys.cur_plc = token
        data = capture(game)
        untouched = copy.deepcopy(data)
        self.assertEqual(validate(data), data)
        self.assertEqual(data, untouched)
        other = restore_headless(data)
        restored_tribe = other.loc_sys.active_tribe()
        self.assertEqual(other.missions.active, active)
        self.assertEqual(other.loc_sys.cur_plc, token)
        pin = resolve_site(other.loc_sys, restored_tribe, current, active['id'])
        self.assertEqual(pin.coord, old_coord)
        self.assertEqual(coordinate_for_place(pin.place_key), old_coord)
        self.assertEqual(coordinate_for_place(other.loc_sys.cur_plc), old_coord)
        other.missions.abandon()
        former = site_for_place(other.loc_sys, restored_tribe, current, token)
        self.assertEqual(former.status, 'Former mission site')
        self.assertEqual(former.coord, old_coord)
        saved_again = capture(other)
        self.assertEqual(validate(saved_again), saved_again)
        self.assertEqual(coordinate_for_place(saved_again['local']['cur_plc']), old_coord)

    def test_v1_npc_trip_validates_restores_and_keeps_its_target_and_route(self):
        game, key, tribe = game_at_hall()
        hall = game.missions.hall
        offer = next(offer for offer in hall.available(key) if offer['kind'] == 'watch')
        group = game.teams._choose(key, 'Gu')
        self.assertTrue(hall._claim(key, offer, group, 0))
        ident, task = next(iter(game.teams.villages[key]['tasks'].items()))
        self.assertEqual(task.pop('layout_version'), 3)
        seed = tribe['market'].population.seed
        travel = local_journey(seed, offer['id'], offer['kind'], offer['title'], 1)
        task['work_start'] = task['start_at']+travel
        task['work_end'] = task['work_start']+offer['hours']*3600
        task['return_at'] = task['work_end']+travel
        task['finish_day'] = (task['return_at']+DAY-1)//DAY
        task['deadline'] = max(task['start_day']+14, task['finish_day']+3)
        hall.reset_local_events()
        data = capture(game)
        untouched = copy.deepcopy(data)
        self.assertEqual(validate(data), data)
        self.assertEqual(data, untouched)
        other = restore_headless(data)
        self.assertEqual(other.teams.villages[key]['tasks'][ident], task)
        self.assertEqual(other.missions.hall.next_local_event(), task['work_end'])
        restored_tribe = other.loc_sys.active_tribe()
        old = VillageLayout(seed, 0, layout_version=1)
        current = VillageLayout(seed, tribe['market'].population.next_id)
        old_target = destination(old, offer)[2]
        self.assertNotEqual(old_target, destination(current, offer)[2])
        self.assertEqual(task_destination(current, task, other.loc_sys.caravans)[2], old_target)
        pin = resolve_site(other.loc_sys, restored_tribe, current, offer['id'])
        self.assertEqual(pin.coord, old_target)
        self.assertEqual(party_position(current, task, task['work_start'], other.loc_sys.caravans), old_target)
        saved_again = capture(other)
        self.assertEqual(validate(saved_again), saved_again)

    def test_itinerary_defaults_to_v3_while_legacy_version_is_explicit(self):
        seed, ident, kind, title = 'legacy itinerary', 'existing mission', 'patrol', 'Patrol old trail'
        self.assertEqual(local_journey(seed, ident, kind, title), local_journey(seed, ident, kind, title, 3))
        self.assertNotEqual(local_journey(seed, ident, kind, title, 1), local_journey(seed, ident, kind, title, 2))


if __name__ == '__main__':
    unittest.main()
