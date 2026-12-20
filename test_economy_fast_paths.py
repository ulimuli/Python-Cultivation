"""Performance shortcuts retain exact prices, feeding clocks and wallets."""
import copy
from fractions import Fraction
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from currency import money
from economy import DAY, PATH_VALUES, TribeMarket, resource
import market_gu


class EconomyFastPathTests(unittest.TestCase):
    def market(self):
        market = TribeMarket('Wood path', seed=42)
        market._population = SimpleNamespace(household_stones=100, next_id=100)
        return market

    def test_empty_stock_and_empty_wallet_do_not_quote_or_transfer_money(self):
        for stock, wallet in ((0, 100), (10, 0)):
            market = self.market()
            name = resource('Wood path')['item']
            market.goods[name]['amount'] = stock
            market.population.household_stones = wallet
            before = copy.deepcopy((market.goods, market.coins, wallet))
            with patch.object(market, 'household_quote', side_effect=AssertionError('No units can be bought')):
                self.assertEqual(market.purchase_for_households(name, 10), 0)
            self.assertEqual((market.goods, market.coins, market.population.household_stones), before)

    def test_normal_purchase_preserves_exact_finite_wallets(self):
        market = self.market()
        name = resource('Wood path')['item']
        market.goods[name]['amount'] = 10
        before = money(market.coins + market.population.household_stones)
        cost = market.household_quote(name, 4) / 1000000
        self.assertEqual(market.purchase_for_households(name, 4), 4)
        self.assertEqual(market.goods[name]['amount'], 6)
        self.assertEqual(market.population.household_stones, money(100-cost))
        self.assertEqual(money(market.coins + market.population.household_stones), before)

    def test_zero_cash_does_not_hide_a_free_labour_discount(self):
        market = self.market()
        name = resource('Wood path')['item']
        market.goods[name]['amount'] = 2
        market.population.household_stones = 0
        self.assertEqual(market.purchase_for_households(name, 2, labour=-market.goods[name]['value']), 2)
        self.assertEqual(market.population.household_stones, 0)

    def test_resource_descriptions_share_no_mutable_inventory(self):
        first = resource('Wood path', 2, 'Rare', 99)
        first.update(amount=0, item='Changed', value=0)
        second = resource('Wood path', 2, 'Rare', 12)
        self.assertEqual(second['amount'], 12)
        self.assertEqual(second['item'], 'Rank 2 Rare Wood path materials')
        self.assertEqual(second['value'], money(3*25*8/250))
        with patch.dict(PATH_VALUES, {'Wood path': 6}):
            self.assertEqual(resource('Wood path', 2, 'Rare')['value'], money(6*25*8/250))
        self.assertEqual(resource('Wood path', 2, 'Rare')['value'], second['value'])

    def test_dynamic_quotes_match_individual_fraction_prices(self):
        market = TribeMarket('Wood path', rank=3, seed=42)
        market.imports_caravan_only = True
        name = resource('Wood path', 3)['item']
        target = market.price_target(name)
        for buying in (False, True):
            value, _ = market._dynamic_terms(market.goods[name], buying, 1.0)
            for stock in (0, target, 51*target//40, target*3):
                with self.subTest(buying=buying, stock=stock):
                    total = 0
                    for index in range(12):
                        current = stock-index if buying else stock+index
                        raw = value*max(Fraction(9,20), Fraction(3)-Fraction(2*max(0,current),target))
                        total += max(1,(2*raw.numerator+raw.denominator)//(2*raw.denominator))
                    # Purchases must not ask for more stock than is present.
                    count = min(12, stock) if buying else 12
                    if count != 12:
                        total = 0
                    self.assertEqual(market.quote(name, count, buying, stock=stock), total)

    def test_empty_shop_gu_advance_clocks_without_material_lookup(self):
        market = TribeMarket('Wood path', seed=42)
        definition = dict(path='Fire path', rank=1, rarity='Common',
                          feeding=dict(interval_hours=24, grace_hours=48))
        network = SimpleNamespace(data={'worms': {'fire': definition}}, state={'markets': {}})
        tribe = {'market': market}
        record = market_gu.ensure(network, 'shop', tribe, 0)
        record['hungry_since']['fire'] = DAY
        with patch('market_gu.resource', side_effect=AssertionError('Empty specimens eat nothing')):
            market_gu.advance(network, 'shop', tribe, 3)
        self.assertEqual(record['stock']['fire'], 0)
        self.assertEqual(record['feeding_clock']['fire'], 3*DAY)
        self.assertIsNone(record['hungry_since']['fire'])
        self.assertEqual(record['last_day'], 3)


if __name__ == '__main__':
    unittest.main()
