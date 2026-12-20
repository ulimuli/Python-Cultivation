"""Independent ordered-price references for batched caravan decisions."""
from pathlib import Path
import copy
import random
import sys
import time
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(Path(__file__).resolve().parent))
try:
    import _trade_probe as native
except ImportError:
    native=None

import economy
from currency import money
from economy import dynamic_quote_terms, resource
from hub_trade import _standard_prices,_trade_workers
from test_native_market_flow import world


def reference_exports(source,target):
    return {name:target.price_target(name) for name in source.goods
            if source.price(name,False)<target.price(name,False)*.85}


def reference_profitable(limit,source,destination,buy,sell,premium,freight):
    def price(stock,terms):
        numerator,denominator,boundary,floor_price,target=terms
        if stock>boundary:
            return money(floor_price/1000000)
        raw=numerator*(3*target-2*max(0,stock))
        return money(max(1,(2*raw+denominator)//(2*denominator))/1000000)
    low,high=0,max(0,limit)
    while low<high:
        mid=(low+high+1)//2
        if price(destination+mid-1,sell)>=price(source-mid+1,buy)*premium+freight:
            low=mid
        else:
            high=mid-1
    return low


@unittest.skipIf(native is None,'Build with python native/build_trade_probe.py')
class NativeTradeTests(unittest.TestCase):
    def test_atomic_harvest_scope_reuses_jobs_and_restores_after_error(self):
        from collections import Counter
        market=world()
        calls=[]
        market.population.assigned_workers=lambda *args:(calls.append(args) or Counter())
        with self.assertRaisesRegex(RuntimeError,'cleanup'):
            with _trade_workers(market):
                for _ in range(40): market.population.harvest()
                self.assertEqual(len(calls),2)
                raise RuntimeError('cleanup')
        self.assertFalse(market.population._workforce_scope)
        self.assertEqual(market.population._working_context_cache,{})
        market.population.harvest()
        self.assertEqual(len(calls),4)
        market.population._workforce_scope=True
        previous=market.population._working_context_cache
        with _trade_workers(market):
            self.assertIs(market.population._working_context_cache,previous)
        self.assertTrue(market.population._workforce_scope)

    def test_export_targets_match_actual_live_market_prices(self):
        rng=random.Random(198735)
        supported=0
        for people in (80,6000,2_000_000_000):
            source,target=world(people,'Metal path'),world(people*2,'Food path')
            for market in (source,target):
                for path in ('Metal path','Food path','Wood path'):
                    for rank in (0,1,2,3):
                        for rarity in ('Common','Uncommon','Rare'):
                            entry=resource(path,rank,rarity)
                            market.goods.setdefault(entry['item'],entry)
            for case in range(80):
                for market in (source,target):
                    market.market_city=bool(rng.randrange(2))
                    market.population.farmland=rng.choice((0,people//4,people*2))
                    market.population.food=rng.choice((0,people*3,people*60))
                    market.storage_capacity=rng.choice((120000,people*60,10**12))
                    for entry in market.goods.values():
                        entry['amount']=rng.randrange(1+market.capacity)
                        if case%7==0:
                            entry['value']=rng.randrange(1,1000000)/1000000
                with source.quote_scope(),target.quote_scope():
                    expected=reference_exports(source,target)
                    actual=native.trade_exports(source,target)
                if actual is NotImplemented: continue
                supported+=1
                self.assertEqual(actual,expected,(people,case))
        self.assertGreater(supported,230)

    def test_profitable_quantity_matches_microstone_float_comparisons(self):
        rng=random.Random(896147)
        supported=0
        for _ in range(5000):
            target=rng.randrange(25,100000000)
            buy=dynamic_quote_terms(rng.randrange(1,400000),rng.choice((9,11)),True,'.8',target)
            sell=dynamic_quote_terms(rng.randrange(1,400000),rng.choice((9,11)),False,'1.0',target)
            source,destination=rng.randrange(2000000000),rng.randrange(2000000000)
            limit=rng.randrange(source+1)
            premium=1.08+min(.2,rng.randrange(100)/500)
            freight=rng.randrange(10000)/max(1000,rng.randrange(100000000))
            expected=reference_profitable(limit,source,destination,buy,sell,premium,freight)
            actual=native.trade_profitable(limit,source,destination,buy,sell,premium,freight)
            if actual is NotImplemented: continue
            supported+=1
            self.assertEqual(actual,expected)
        self.assertEqual(supported,5000)

    def test_price_modifications_and_overflow_keep_reference_path(self):
        market=world()
        self.assertTrue(_standard_prices(market))
        with patch.object(market,'price_target',return_value=100):
            self.assertFalse(_standard_prices(market))
        target=world()
        before=copy.deepcopy(market.goods)
        market.storage_capacity=10**30
        self.assertIs(native.trade_exports(market,target),NotImplemented)
        self.assertEqual(market.goods,before)
        terms=dynamic_quote_terms(10000,9,True,'.8',100000)
        self.assertIs(native.trade_profitable(10**30,1,2,terms,terms,1.2,.1),NotImplemented)

    def test_complete_trade_ledgers_match_with_funded_and_empty_stops(self):
        from test_hub_trade import world as trade_world,snapshot
        fast,reference=trade_world(),trade_world()
        for day in range(1,45):
            for local in (fast,reference):
                if day in (8,19,33):
                    for tribes in local.tiles_col.values():
                        for tribe in tribes:
                            market=tribe['market']
                            market.primeval_stones=0 if day==19 else 38.382731
                            market.population.food//=2
                local.economy_time=day*economy.DAY
            with patch.object(economy._native,'trade_exports',native.trade_exports,create=True), \
                 patch.object(economy._native,'trade_profitable',native.trade_profitable,create=True):
                fast.caravans.advance(day)
            with patch.object(economy._native,'trade_exports',None,create=True), \
                 patch.object(economy._native,'trade_profitable',None,create=True):
                reference.caravans.advance(day)
            self.assertEqual(snapshot(fast),snapshot(reference),day)


if __name__=='__main__':
    unittest.main()
