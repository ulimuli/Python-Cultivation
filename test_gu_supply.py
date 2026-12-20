"""Resource habitats, real inventory selection and finite wild-Gu missions."""
import copy
import json
import unittest
from unittest.mock import patch

from economy import DAY, GROUPS, resource
from gu_catalogue import CATALOGUE_PATH, catalogue
from market_gu import advance, birth_units, local_source
from test_hub_trade import world
from test_mission_hall import hall_game, funds


def native_id(path, rank=1):
    return 'local_'+path.removesuffix(' path').lower().replace(' ', '_')+'_'+str(rank)


class GuSupplyTests(unittest.TestCase):
    def village(self):
        local = world(); key = next(k for k in local.caravans.assignments if k not in local.caravans.hubs)
        local.caravans.market(key)
        tribe = local.caravans._villages[key]
        return local, key, tribe

    def test_catalogue_is_compact_and_covers_all_current_local_habitats(self):
        raw = json.loads(CATALOGUE_PATH.read_text())
        forbidden = {'art','sources','balance_notes','academy','capacity','restock_days','market','use'}
        for row in raw['worms']:
            self.assertFalse(set(row)&forbidden)
            self.assertLessEqual(len(row),12)
        definitions = catalogue()['worms']
        for path in GROUPS:
            for rank in (1,2,3):
                self.assertEqual(definitions[native_id(path,rank)]['path'],path)
        self.assertEqual(definitions['liquor_worm']['use']['kind'],'multiplier')

    def test_opening_shops_have_only_native_paths_and_no_artificial_limits(self):
        local,key,tribe = self.village(); gu = local.game.gu
        for key,record in gu.state['markets'].items():
            market = local.caravans.market(key)
            self.assertNotIn('next_restock',record)
            for ident,count in record['stock'].items():
                if count: self.assertTrue(local_source(market,gu.data['worms'][ident]))
        before = copy.deepcopy(gu.state)
        for _ in range(5): gu.shop(key,local.caravans._villages[key])
        self.assertEqual(before,gu.state)

    def test_resource_output_drives_births_but_imports_and_idle_sites_do_not(self):
        local,key,tribe = self.village(); market = tribe['market']; gu = local.game.gu
        record = gu.shop(key,tribe)
        for ident in record['stock']: record['stock'][ident] = 0
        path = market.specialty; name = resource(path,1)['item']
        foreign = next(p for p in GROUPS if p != path)
        imported = resource(foreign,1,amount=100000); market.goods[imported['item']] = imported
        market.advance(DAY)
        produced = market.gu_progress.get(name,0)
        self.assertGreater(produced,0)
        advance(gu,key,tribe,1)
        self.assertEqual(record['births'].get(name,0),produced//birth_units(1,'Common'))
        self.assertTrue(all(not count for ident,count in record['stock'].items() if gu.data['worms'][ident]['path'] == foreign))
        remainder = copy.deepcopy(market.gu_progress)
        work = market.population.working_jobs
        def no_sites(*args,**kwargs):
            jobs = work(*args,**kwargs); jobs['Resource keeper'] = 0
            return jobs
        with patch.object(market.population,'working_jobs',side_effect=no_sites): market.advance(2*DAY)
        self.assertEqual(remainder,market.gu_progress)
        advance(gu,key,tribe,2)
        self.assertEqual(record['births'].get(name,0),produced//birth_units(1,'Common'))

    def test_generation_supports_large_counts_and_splits_wild_habitats_exactly(self):
        local,key,tribe = self.village(); gu = local.game.gu; market = tribe['market']
        record = gu.shop(key,tribe); ident = native_id(market.specialty)
        for i in record['stock']: record['stock'][i] = 0
        name = resource(market.specialty,1)['item']; total = 10**9+3
        market.record_gu_growth(resource(market.specialty,1),birth_units(1,'Common')*total+37)
        advance(gu,key,tribe,1)
        ids = [i for i,s in gu.data['worms'].items() if (s['path'],s['rank'],s['rarity']) == (market.specialty,1,'Common')]
        self.assertEqual(sum(record['stock'][i]+record['wild'][i] for i in ids),total)
        self.assertEqual(sum(record['wild'][i] for i in ids),total//5)
        self.assertEqual(market.gu_progress[name],37)
        self.assertGreater(record['stock'][ident],100)
        before = copy.deepcopy(record); advance(gu,key,tribe,1)
        self.assertEqual(before,record)

    def test_rare_rank_and_path_must_match_actual_production(self):
        local,key,tribe = self.village(); market = tribe['market']; gu = local.game.gu
        spec = gu.data['worms']['liquor_worm']
        self.assertFalse(local_source(market,spec))
        market.specialty = 'Food path'; market.rank = 1
        market.product = resource('Food path',1,'Common')
        with patch.object(market.population,'working_jobs',return_value={'Resource keeper':1}):
            self.assertFalse(local_source(market,spec))
            market.product = resource('Food path',1,'Rare')
            self.assertTrue(local_source(market,spec))
            self.assertFalse(local_source(market,gu.data['worms']['four_flavours']))

    def test_academy_uses_eight_local_and_two_random_real_inventory_specimens(self):
        local,key,tribe = self.village(); gu = local.game.gu; record = gu.shop(key,tribe)
        native = native_id(tribe['market'].specialty)
        foreign = 'liquor_worm' if tribe['market'].specialty != 'Food path' else 'jade_skin'
        for ident in record['stock']: record['stock'][ident] = 0
        record['stock'][native] = 8; record['stock'][foreign] = 20
        before = copy.deepcopy(record['stock'])
        choices = gu.prepare_academy(key,tribe)
        self.assertEqual(choices,{native:8,foreign:2})
        self.assertEqual(before,record['stock'])
        self.assertTrue(all(n <= before[i] for i,n in choices.items()))
        self.assertEqual(gu.data['worms'][foreign]['rank'],1)

    def test_academy_never_fabricates_stock_when_inventory_is_depleted(self):
        local,key,tribe = self.village(); gu = local.game.gu; record = gu.shop(key,tribe)
        for ident in record['stock']: record['stock'][ident] = 0
        self.assertEqual(gu.prepare_academy(key,tribe),{})
        self.assertFalse(any(record['stock'].values()))

    def test_npc_replacements_require_existing_gu_and_transfer_actual_stones(self):
        local,key,tribe = self.village(); market = tribe['market']; gu = local.game.gu
        record = gu.shop(key,tribe); resident = market.resident_gu
        band = next(b for b in resident.bands if b['slot'] == 0 and b['rank'] == 1 and b['rarity'] == 'Common')
        band['dead'] = True; first = band['first']; count = band['count']
        for ident in record['stock']: record['stock'][ident] = 0
        material = resident.material(band); market.goods[material['item']]['amount'] = 100000
        resident._replace()
        self.assertEqual(resident.replacements,0)
        ident = native_id(market.specialty); record['stock'][ident] = min(3,count)
        market.population.household_stones = 1000
        wealth = market.primeval_stones+market.population.household_stones
        resident._replace()
        self.assertEqual(resident.replacements,min(3,count))
        self.assertEqual(record['stock'][ident],0)
        self.assertEqual(market.goods[material['item']]['amount'],100000)
        self.assertEqual(market.primeval_stones+market.population.household_stones,wealth)
        self.assertTrue(any(b['first'] == first and not b['dead'] for b in resident.bands))


class GuDiscoveryTests(unittest.TestCase):
    def setup_hall(self):
        game,key,tribe = hall_game(); gu = game.gu
        ident = native_id(tribe['market'].specialty)
        gu.state['markets'][key]['wild'][ident] = 1
        offer = next(o for o in game.missions.hall.available(key) if o['kind'] == 'discovery')
        group = game.teams._choose(key,'Gu')
        return game,key,tribe,ident,offer,group

    def test_npc_search_reserves_one_wild_gu_and_returns_a_real_village_specimen(self):
        game,key,tribe,ident,offer,group = self.setup_hall()
        record = game.gu.state['markets'][key]; stock = record['stock'][ident]; wealth = funds(game)
        hall = game.missions.hall
        self.assertTrue(hall._claim(key,offer,group,0))
        self.assertEqual(record['wild'][ident],0)
        self.assertFalse(hall._claim(key,offer,group,0))
        village = game.teams.villages[key]; task_id,task = next(iter(village['tasks'].items()))
        hall._finish(key,task_id,task,1)
        self.assertEqual(record['stock'][ident],stock+1)
        self.assertEqual(record['wild'][ident],0)
        self.assertEqual(wealth,funds(game))

    def test_failed_search_releases_the_same_wild_gu_and_escrow(self):
        game,key,tribe,ident,offer,group = self.setup_hall(); wealth = funds(game)
        hall = game.missions.hall; record = game.gu.state['markets'][key]
        self.assertTrue(hall._claim(key,offer,group,0))
        village = game.teams.villages[key]; task_id,task = next(iter(village['tasks'].items()))
        with patch('mission_hall.eligible',return_value=False): hall._finish(key,task_id,task,1)
        self.assertEqual(record['wild'][ident],1)
        self.assertEqual(wealth,funds(game))

    def test_player_search_awards_one_unrefined_gu_without_cloning_shop_inventory(self):
        game,key,tribe,ident,offer,group = self.setup_hall()
        game.teams.create('Search group')
        for person in [p for p in game.teams.candidates(key) if p['available']][:4]: game.teams.recruit(person['serial'])
        record = game.gu.state['markets'][key]; stock = record['stock'][ident]
        self.assertIn('accepted',game.missions.accept(offer['id']))
        self.assertEqual(record['wild'][ident],0)
        before = len(game.gu.state['worms'])
        from village_missions import place_for_site
        game.loc_sys.cur_plc=place_for_site(offer['id'],game.missions.required_site(),offer['kind'],offer['title'])
        with patch.object(game.gu,'activate_combat',return_value=(True,'',100)), patch('missions.occupied_time'):
            self.assertIn('completed',game.missions.complete())
        self.assertEqual(len(game.gu.state['worms']),before)
        game.loc_sys.cur_plc='Mission Board'
        self.assertIn('completed',game.missions.report())
        self.assertEqual(len(game.gu.state['worms']),before+1)
        worm = next(iter(game.gu.state['worms'].values()))
        self.assertEqual(worm['definition'],ident); self.assertEqual(worm['refinement'],0)
        self.assertEqual(record['stock'][ident],stock)
        self.assertIn('No active',game.missions.complete())

    def test_abandoned_player_search_returns_wild_asset(self):
        game,key,tribe,ident,offer,group = self.setup_hall()
        game.teams.create('Search group')
        for person in [p for p in game.teams.candidates(key) if p['available']][:4]: game.teams.recruit(person['serial'])
        wealth = funds(game)
        self.assertIn('accepted',game.missions.accept(offer['id']))
        game.missions.abandon()
        self.assertEqual(game.gu.state['markets'][key]['wild'][ident],1)
        self.assertEqual(funds(game),wealth)


if __name__ == '__main__': unittest.main()
