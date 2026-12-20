"""Resource-driven Gu births retain individual counts and every fifth wild Gu."""
import copy
import random
import unittest
from types import SimpleNamespace

import market_gu
from market_gu import _GuValues, _EmptyGuClocks, _birth_shop_python


@unittest.skipUnless(hasattr(market_gu._native, 'shop_births'), 'Native births are not built')
class NativeShopBirthsTests(unittest.TestCase):
    def records(self, size, start):
        ids = tuple(f'gu{i}' for i in range(size))
        stock = _GuValues({ident: i%3 for i,ident in enumerate(ids)})
        clock = _EmptyGuClocks(dict.fromkeys(ids,0),stock,dict.fromkeys(ids,3600),86400)
        stock.clock = clock
        record = dict(stock=stock,wild=dict.fromkeys(ids,0),births={'habitat':start},
                      feeding_clock=clock,hungry_since=_GuValues(dict.fromkeys(ids,None),hungry=True))
        return ids,record

    def test_random_distribution_matches_reference_with_live_clock_writes(self):
        rng=random.Random(5923)
        for i in range(800):
            size=rng.choice((1,2,3,5,6,7,10,15,31))
            ids,record=self.records(size,rng.randrange(10**12))
            expected=copy.deepcopy(record)
            progress={'habitat':rng.randrange(10**12)}
            reference=SimpleNamespace(gu_progress=progress.copy())
            plans=(('habitat',ids,rng.randrange(1,16001),rng.randrange(size)),)
            self.assertIsNone(market_gu._native.shop_births(progress,record,plans,86400))
            _birth_shop_python(reference,expected,plans,86400)
            self.assertEqual(progress,reference.gu_progress,i)
            self.assertEqual(copy.deepcopy(record),expected,i)
            self.assertEqual(record['stock'].active,{k for k,v in expected['stock'].items() if v})

    def test_small_births_match_individual_cycle(self):
        for size in (1,2,3,5,7,10):
            for start in range(8):
                for offset in range(size):
                    ids,record=self.records(size,start)
                    old_stock=dict(record['stock'])
                    total=83
                    progress={'habitat':total*1000+57}
                    plans=(('habitat',ids,1000,offset),)
                    market_gu._native.shop_births(progress,record,plans,86400)
                    expected_stock=old_stock.copy();expected_wild=dict.fromkeys(ids,0)
                    for number in range(start,start+total):
                        ident=ids[(number+offset)%size]
                        if number%5==4:expected_wild[ident]+=1
                        else:expected_stock[ident]+=1
                    self.assertEqual(dict(record['stock']),expected_stock)
                    self.assertEqual(record['wild'],expected_wild)
                    self.assertEqual(progress,{'habitat':57})

    def test_overflow_in_later_habitat_has_no_partial_commit(self):
        ids,record=self.records(3,5)
        progress={'habitat':8000,'overflow':10**40}
        before=copy.deepcopy(record),progress.copy()
        plans=(('habitat',ids,1000,1),('overflow',ids,1000,1))
        self.assertIs(market_gu._native.shop_births(progress,record,plans,86400),NotImplemented)
        self.assertEqual((copy.deepcopy(record),progress),before)


if __name__=='__main__':
    unittest.main()
