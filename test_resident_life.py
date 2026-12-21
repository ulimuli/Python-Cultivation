import unittest
from copy import deepcopy
from unittest.mock import patch
from economy import resource,DAY
from population import VillagePopulation
from resident_life import (apply_ranks, challenge, describe, get, report,
                           review_village, sell_to_convoy, reconcile)
from cultivation import cost
from test_simulation_time import SharedTimeIntegrationTests as _Fixture
from saves import capture, validate
from world_loading import build_loaded_game
from pathlib import Path
from tempfile import TemporaryDirectory
from saves import write_save


class ResidentLives(unittest.TestCase):
    setUp = _Fixture.setUp
    tearDown = _Fixture.tearDown

    def village(self):
        g = self.game
        from clans import clan_key
        tribe = g.loc_sys.tiles_col[g.cur_loc][0]
        key = clan_key(g.cur_loc,tribe['name'])
        market = tribe['market']
        pop = market.population
        busy = g.teams.busy_ids(key)
        person = next(p for i in range(0,pop.total,100) for p in pop.page(i,100)
                      if p['rank']==1 and p['serial'] not in busy and pop.gu.ready(p['serial']))
        return key,tribe,market,pop,person

    def test_read_only_then_spar(self):
        key,tribe,m,pop,p = self.village()
        before = pop.to_state()
        text = describe(pop,p,0)
        self.assertIn('Attack',text)
        self.assertIn('Control',text)
        self.assertEqual(describe(pop,p,0),text)
        self.assertEqual(before,pop.to_state())
        g = self.game
        with patch.object(g.teams,'busy_ids',return_value={p['serial']}):
            self.assertIn('unavailable',challenge(g,tribe,p['serial']))
        self.assertEqual(g.loc_sys.economy_time,0)
        self.assertIn('rounds',challenge(g,tribe,p['serial']))
        self.assertEqual(g.loc_sys.economy_time,3600)
        row = pop.cultivators[str(p['serial'])]
        self.assertGreaterEqual(row['hurt'],3600)
        if row['hurt']>3600:
            self.assertIn(p['serial'],g.teams.busy_ids(key))
        validate(capture(g))

    def test_registered_wall_needs_real_savings(self):
        key,_,m,pop,p = self.village()
        s = p['serial']
        row = get(pop,p,save=True)
        row.update(aptitude=70,level=4,cue=cost(4))
        row['sea'].update(essence=70)
        month = s%3 or 3
        pop.household_stones = 0
        review_village(self.game,key,month)
        self.assertEqual(row['level'],4)
        pop.household_stones = 10
        m.household_orders = {}
        review_village(self.game,key,month+3)
        self.assertEqual(row['level'],5)
        self.assertEqual(row['spent'],10)
        self.assertEqual(pop.household_stones,0)
        self.assertEqual(pop.resident(s)['rank'],2)
        self.assertEqual(pop.resident(s)['id'],p['id'])
        self.assertEqual(row['sea']['reserves'],{'C004':50.0})
        self.assertEqual(pop.total,sum(c.count for c in pop.cohorts))
        original = pop.to_state()
        clone = VillagePopulation.from_state(original,pop.identity)
        self.assertEqual(clone.to_state(),original)
        bad = deepcopy(original)
        bad['cultivators'][str(s)]['level']=20
        with self.assertRaises((ValueError,AssertionError)):
            VillagePopulation.from_state(bad,pop.identity)

    def test_no_second_statistical_promotion_or_duplicate_payment(self):
        key,_,m,pop,p = self.village()
        s = p['serial']
        savings = pop.household_stones
        report(m,[s],True,7,3,3600,{str(s):'scout'},0)
        row = pop.cultivators[str(s)]
        self.assertEqual(row['role'],'scout')
        self.assertEqual(row['earned'],7)
        self.assertEqual(pop.household_stones+row['wallet'],savings)
        self.assertEqual(row['wallet'],7)
        apply_ranks(pop,{s:2})
        reconcile(pop)
        self.assertEqual(pop.resident(s)['rank'],1)

    def test_convoy_needs_cargo_space_and_real_payment(self):
        _,_,m,pop,p = self.village()
        row = get(pop,p,save=True)
        item = resource('Wood path',amount=10)
        row['cargo'].append(item)
        home = next(t['market'] for t in self.game.loc_sys.caravans._villages.values() if t['market'] is not m)
        caravan = dict(capacity=4,cargo={},purse=3,purchase_cost=0,bought=0)
        before = pop.household_stones
        with patch.object(home,'price',return_value=2),patch.object(m,'price',return_value=1):
            row['return_at']=3600
            sell_to_convoy(m,home,caravan,0)
            self.assertEqual(item['amount'],10)
            row['return_at']=0
            sell_to_convoy(m,home,caravan,3600)
        self.assertEqual(caravan['cargo'][item['item']],3)
        self.assertEqual(item['amount'],7)
        self.assertEqual(caravan['purse'],0)
        self.assertAlmostEqual(pop.household_stones,before)
        self.assertEqual(row['wallet'],3)
        self.assertEqual(row['sales'],3)

    def test_private_purchase_meals_and_hunger(self):
        import resident_market as trade
        from resident_life import practice
        key,_,m,pop,p = self.village()
        shop = self.game.gu.state['markets'][key]
        ident = next(i for i,n in shop['stock'].items() if n and
                     trade.profile(i).role=='Attack' and trade.catalogue()['worms'][i]['rank']==1)
        for i in shop['stock']:
            shop['stock'][i] = int(i==ident)
        spec = trade.catalogue()['worms'][ident]
        name = trade.food(spec)
        m.goods[name]['amount'] = 100
        row = get(pop,p,save=True)
        row.update(aptitude=95,level=4,wallet=10000,rations=10)
        row['sea']['essence'] = 95
        before = m.primeval_stones+row['wallet']
        trade.visit(row,m,shop,practice(row,0),0)
        self.assertEqual(row['private'],ident)
        self.assertEqual(shop['stock'][ident],0)
        self.assertAlmostEqual(m.primeval_stones+row['wallet'],before,places=5)
        self.assertEqual(m.goods[name]['amount']+row['feed'],100)
        trade.feed(row,90*DAY)
        self.assertFalse(row['private'])

    def test_bonus_paid_once_and_trip_reloaded(self):
        from resident_market import arrivals
        key,_,m,pop,p = self.village()
        from payroll import receive_bonus
        before = pop.household_stones
        receive_bonus(m,7)
        report(m,[p['serial']],True,7,3,3600,{},0,bonus=True)
        row = pop.cultivators[str(p['serial'])]
        self.assertEqual(row['wallet'],7)
        self.assertEqual(pop.household_stones,before)
        if m.payroll is not None:
            self.assertEqual(m.payroll['bonus_escrow'],0)
        row.update(trip=7*DAY,home_at=10*DAY)
        clone = VillagePopulation.from_state(pop.to_state(),pop.identity)
        self.assertEqual(clone.recovery[p['serial']],10*DAY)
        hub = self.game.loc_sys.caravans.assignments[key]
        arrivals(self.game,key,hub,6*DAY)
        self.assertNotEqual(row['trip'],0)
        arrivals(self.game,key,hub,7*DAY)
        self.assertEqual(row['trip'],0)
        self.assertEqual(row['at'],7*DAY)

    def test_keeper_fallback_is_limited_to_common_material_and_surplus(self):
        from resident_market import gather
        _,_,m,pop,_ = self.village()
        name = resource(m.specialty,1)['item']
        m.goods[name]['amount']=0
        floor = pop.total*30
        pop.food=floor
        pop.unfed=0
        with patch.object(pop,'working_jobs',side_effect=lambda **kw: {} if kw.get('fed_only') else {'Resource keeper':2}):
            self.assertEqual(gather(m),0)
            pop.food += 100
            self.assertEqual(gather(m),30)
            self.assertEqual(pop.food,floor+70)
            self.assertEqual(m.goods[name]['amount'],30)

    def test_wages_respect_commitments_and_finite_pay(self):
        from resident_market import share_pay
        _,_,m,pop,p = self.village()
        row = get(pop,p,save=True)
        pop.household_stones = 10
        m.household_orders = {'signed':dict(quantity=10,price=1000000)}
        share_pay(m,1,10000000)
        self.assertEqual(row['wallet'],0)
        m.household_orders.clear()
        share_pay(m,1,10000000)
        self.assertEqual(row['wallet'],1)
        self.assertEqual(pop.household_stones,9)

    def test_partial_delivery_keeps_remaining_quantity(self):
        key,_,home,_,_ = self.village()
        item = resource('Wood path',amount=5)['item']
        home.goods[item]['amount'] = home.capacity-2
        shipment = dict(source=key,cargo={item:5},gu_cargo={},quantity=5)
        self.game.loc_sys.caravans._homecoming(shipment)
        self.assertEqual(home.goods[item]['amount'],home.capacity)
        self.assertEqual(shipment['cargo'],{item:3})
        self.assertEqual(shipment['quantity'],3)

    def test_live_village_careers_survive_disk(self):
        g = self.game
        g.dtime(34*DAY)
        network = g.loc_sys.caravans
        rows = {k:deepcopy(network.market(k).population.cultivators) for k in network.assignments}
        self.assertTrue(any(r['completed'] for ledger in rows.values() for r in ledger.values()))
        with TemporaryDirectory() as directory:
            path = Path(directory)/'village.json'
            write_save(path,validate(capture(g)))
            restored,_ = build_loaded_game(path)
            for k,ledger in rows.items():
                self.assertEqual(restored.loc_sys.caravans.market(k).population.cultivators,ledger)


del _Fixture
