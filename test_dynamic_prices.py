"""Demand prices, logarithmic quotes and funded caravan arbitrage."""
import copy
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from economy import GROUPS, RARITIES, TribeMarket, resource
from currency import money
from test_hub_trade import world, coins
import test_resident_gu


class DynamicPriceTests(unittest.TestCase):
    def market(self, group='Wood path'):
        market = TribeMarket(group,3,seed=1)
        market.imports_caravan_only = True
        market.market_city = True
        return market

    def test_every_path_rank_and_rarity_responds_to_stock(self):
        market = self.market()
        for group in GROUPS:
            for rank in range(10):
                for rarity in RARITIES:
                    entry = resource(group,rank,rarity)
                    market.goods[entry['item']] = entry
                    name = entry['item']; target = market.price_target(name)
                    scarce = market.price(name,True,stock=0)
                    balanced = market.price(name,True,stock=target)
                    abundant = market.price(name,True,stock=target*2)
                    self.assertGreater(scarce,balanced,name)
                    self.assertGreater(balanced,abundant,name)
                    self.assertGreater(abundant,0,name)
                    self.assertGreater(market.price(name,True),market.price(name,False),name)

    def test_household_and_gu_needs_raise_target_and_price(self):
        market = self.market(); name = resource('Wood path',1)['item']
        population = SimpleNamespace(day=0,revision=1,total=1000,next_id=1000,
            summary=lambda:dict(total=1000,jobs={},harvest=2000,food=60000))
        market._population = population
        daily = {name:1}
        market.resident_gu = SimpleNamespace(day=0,demand=lambda days:{k:v*days for k,v in daily.items()})
        market.goods[name]['amount'] = 100
        low_target,low_price = market.price_target(name),market.price(name,True)
        daily[name] = 100; population.revision += 1
        self.assertGreater(market.price_target(name),low_target)
        self.assertGreater(market.price(name,True),low_price)

    def test_exact_quotes_cross_floor_and_match_individual_transactions(self):
        for buying in (True,False):
            market = self.market(); name = resource('Wood path')['item']
            boundary = 51*market.price_target(name)//40
            market.goods[name]['amount'] = boundary+50 if buying else boundary-50
            if buying:
                inventory = []; cash = 10000
            else:
                inventory = [resource('Wood path',amount=200)]; cash = 0
                market.primeval_stones = 10000
            other = copy.deepcopy(market); other_inventory = copy.deepcopy(inventory)
            result = market.trade(inventory,cash,name,100,buying)
            split_cash = cash
            for _ in range(100):
                split_cash,count,*_ = other.trade(other_inventory,split_cash,name,1,buying)
                self.assertEqual(count,1)
            self.assertEqual(result[1],100)
            self.assertEqual(result[0],split_cash)
            self.assertEqual(inventory,other_inventory)
            self.assertEqual(market.goods,other.goods)
            self.assertEqual(market.primeval_stones,other.primeval_stones)

    def test_billion_unit_quotes_preserve_exact_marginal_sums(self):
        market = self.market(); market.storage_capacity = 10**12
        name = resource('Wood path',3)['item']
        market.goods[name]['amount'] = 10**10
        count = 10**10
        combined = market.quote(name,count,True)
        part = 10**9
        separated = market.quote(name,part,True)+market.quote(name,count-part,True,stock=count-part)
        self.assertEqual(combined,separated)
        self.assertEqual(market.quote(name,count,False),
                         market.quote(name,part,False)+market.quote(name,count-part,False,stock=count+part))

    def test_caravan_buys_a_spread_and_skips_unprofitable_surplus(self):
        local = world(); network = local.caravans
        route = next(iter(network.routes.values())); home_key = route['hub']
        target_key = route['b'] if home_key == route['a'] else route['a']
        home,target = network.market(home_key),network.market(target_key)
        target.specialty = 'Earth path'
        good = resource('Earth path')['item']
        target.goods[good]['amount'] = 50000; home.goods[good]['amount'] = 0
        home.primeval_stones = target.primeval_stones = 100000
        with patch.object(network,'_desired',return_value={}):
            network._dispatch_hub(route)
            shipment = next(iter(network.shipments.values()))
            initial = coins(local)
            shipment['purse'] += 1000; home.primeval_stones -= 1000
            network._trade_stop(shipment)
            self.assertGreater(shipment['cargo'].get(good,0),0)
            self.assertGreater(shipment['purchase_cost'],0)
            self.assertEqual(coins(local),initial)
            # Identical abundant markets cannot pay both spreads and freight.
            home.goods[good]['amount'] = target.goods[good]['amount'] = 50000
            self.assertEqual(network._profitable_quantity(shipment,target,home,good,1000),0)
            network._homecoming(shipment)
        history = network.history[-1]
        self.assertEqual(history['profit'],money(history['revenue']+history['returned_value']-
                          history['cargo_cost']-history['purchase_cost']-history['freight_cost']))
        self.assertEqual(coins(local),initial)

    def test_caravan_resource_sale_is_the_real_marginal_quote(self):
        local = world(); network = local.caravans
        route = next(iter(network.routes.values())); home_key = route['hub']
        target_key = route['b'] if home_key == route['a'] else route['a']
        market = network.market(target_key)
        network._dispatch_hub(route); shipment = next(iter(network.shipments.values()))
        name = resource('Water path')['item']
        market.goods[name]['amount'] = 0; market.primeval_stones = 100000
        shipment['cargo'][name] = 1000
        quote = money(market.quote(name,1000,False)/1000000)
        purse = shipment['purse']; treasury = market.primeval_stones
        network._sell_resource(shipment,market,name,1000)
        self.assertEqual(shipment['purse'],money(purse+quote))
        self.assertEqual(market.primeval_stones,money(treasury-quote))
        self.assertEqual(shipment['revenue'],quote)
        self.assertEqual(market.goods[name]['amount'],1000)

    def test_npc_gu_feeding_uses_dynamic_affordability_and_conserves_money(self):
        market = test_resident_gu.ResidentEconomyTests().guards()
        market.imports_caravan_only = True
        name = resource('Light path',1)['item']
        market.goods[name]['amount'] = 6
        budget = money(market.quote(name,2,True)/1000000)
        self.assertGreater(budget,market.goods[name]['value']*2)
        market.population.household_stones = budget
        initial = money(market.coins+budget)
        market.resident_gu.advance_day(1)
        self.assertEqual(market.resident_gu.consumed[name],2)
        self.assertEqual(market.goods[name]['amount'],4)
        self.assertEqual(market.resident_gu.summary()['hungry'],1)
        self.assertEqual(market.population.household_stones,0)
        self.assertEqual(money(market.coins+market.population.household_stones),initial)

    def test_equipment_pays_resource_quotes_and_gu_replacements_buy_real_specimens(self):
        market = test_resident_gu.ResidentEconomyTests().guards()
        market.imports_caravan_only = True
        name = resource('Wood path')['item']; market.goods[name]['amount'] = 10
        market.population.household_stones = 100
        quote = money(market.quote(name,5,True)/1000000)
        treasury = market.coins
        self.assertEqual(market.purchase_for_households(name,5),5)
        self.assertEqual(market.coins,money(treasury+quote))
        self.assertEqual(market.population.household_stones,money(100-quote))
        gu_food = resource('Light path',1)['item']
        market.goods[gu_food]['amount'] = 6
        for band in market.resident_gu.bands:
            band['dead'] = True
        from types import SimpleNamespace
        from gu import GuNetwork
        from market_gu import ensure
        gu = GuNetwork(SimpleNamespace(loc_sys=SimpleNamespace(economy_time=0)))
        record = ensure(gu,'test',{'market':market},0)
        record['stock']['local_light_1'] = 3
        market.population.household_stones = 300
        initial = money(market.coins+300)
        market.resident_gu._replace()
        self.assertEqual(market.resident_gu.replacements,3)
        self.assertEqual(market.goods[gu_food]['amount'],6)
        self.assertEqual(record['stock']['local_light_1'],0)
        self.assertEqual(market.population.household_stones,0)
        self.assertEqual(money(market.coins+market.population.household_stones),initial)

    def test_dynamic_upkeep_wages_are_funded_and_cover_today_feeding(self):
        for treasury,expected_hungry in ((100,0),(0,3)):
            market = test_resident_gu.ResidentEconomyTests().guards()
            market.imports_caravan_only = True
            name = resource('Light path',1)['item']
            market.goods[name]['amount'] = 3
            market.population.household_stones = 0
            market.coins = treasury
            self.assertEqual(market.resident_gu.feeding_due(1)[name],3)
            market.advance(86400)
            self.assertEqual(market.resident_gu.summary()['hungry'],expected_hungry)
            self.assertEqual(money(market.coins+market.population.household_stones),treasury)


if __name__ == '__main__':
    unittest.main()
