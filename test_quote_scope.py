"""Atomic trade caches freeze demand coefficients, never mutable assets."""
import unittest
from unittest.mock import patch

from economy import resource
from test_native_market_flow import world


class QuoteScopeTests(unittest.TestCase):
    def test_nonfood_terms_reuse_targets_with_current_stock(self):
        market=world()
        name=resource('Wood path')['item']
        first=market.price(name,True)
        with patch.object(market,'price_target',wraps=market.price_target) as targets:
            with market.quote_scope():
                for _ in range(100): market.quote(name,1)
                market.goods[name]['amount']=0
                self.assertGreaterEqual(market.price(name,True),first)
            self.assertEqual(targets.call_count,1)
            market.price(name,True)
            self.assertEqual(targets.call_count,2)

    def test_food_granary_and_farm_output_remain_live(self):
        market=world()
        name=resource('Food path')['item']
        with market.quote_scope():
            full=market._dynamic_quote_terms(market.goods[name],True,1.0)
            market.population.food=0
            market.population.farmland=0
            deficit=market._dynamic_quote_terms(market.goods[name],True,1.0)
        self.assertNotEqual(full,deficit)

    def test_entry_terms_capacity_and_city_changes_remain_live(self):
        market=world()
        name=resource('Wood path')['item']
        entry=market.goods[name]
        changes=(lambda:entry.update(value=entry['value']*2),
                 lambda:entry.update(rank=2,rarity='Rare'),
                 lambda:setattr(market,'market_city',True),
                 lambda:setattr(market,'storage_capacity',10**12))
        with market.quote_scope():
            for change in changes:
                change()
                scoped=market._dynamic_quote_terms(entry,True,1.0)
                cache=market._quote_phase
                market._quote_phase=None
                try: reference=market._dynamic_quote_terms(entry,True,1.0)
                finally: market._quote_phase=cache
                self.assertEqual(scoped,reference)

    def test_nested_scopes_and_exceptions_release_transient_cache(self):
        market=world()
        with self.assertRaisesRegex(RuntimeError,'test'):
            with market.quote_scope():
                outer=market._quote_phase
                with market.quote_scope():
                    self.assertIs(market._quote_phase,outer)
                self.assertIs(market._quote_phase,outer)
                raise RuntimeError('test')
        self.assertIsNone(market._quote_phase)


if __name__ == '__main__': unittest.main()
