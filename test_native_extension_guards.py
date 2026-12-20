"""Wrapped extensions must keep their public calls and select atomic fallback."""
import functools
from types import MethodType
import unittest

import economy
from test_native_market_flow import world
from test_feeding_quotes import ledger


@unittest.skipUnless(hasattr(economy._native,'market_packet'),'Typed kernels are not built')
class NativeExtensionGuardTests(unittest.TestCase):
    def test_live_qualified_names_still_require_an_exact_match(self):
        from resident_gu import ResidentGu
        function=ResidentGu.advance_day;original=function.__qualname__
        try:
            for name in (original+'x','X'+original,original.replace('.','..'),original+'\ud800'):
                market=world();before=ledger(market);function.__qualname__=name
                self.assertIs(economy._native.market_packet(market,market.population,
                                                          market.population.summary(1),1),NotImplemented)
                self.assertEqual(ledger(market),before)
                function.__qualname__=original
        finally:function.__qualname__=original

    def wrapped(self,owner,name):
        method=getattr(owner,name);calls=[]
        @functools.wraps(method.__func__)
        def replacement(self,*args,**kwargs):
            calls.append((args,kwargs))
            return method(*args,**kwargs)
        setattr(owner,name,MethodType(replacement,owner))
        return calls

    def test_wrapped_workforce_selects_public_advance_before_any_change(self):
        market=world();calls=self.wrapped(market.population,'working_jobs')
        before=ledger(market)
        self.assertIs(economy._native.market_advance(market,economy.DAY),NotImplemented)
        self.assertEqual(ledger(market),before)
        self.assertEqual(calls,[])
        market.advance(economy.DAY)
        self.assertTrue(calls)

    def test_wrapped_household_model_selects_atomic_packet_fallback(self):
        market=world();calls=self.wrapped(market,'household_demand')
        residents=market.population.summary(1);before=ledger(market)
        self.assertIs(economy._native.market_packet(market,market.population,residents,1),NotImplemented)
        self.assertEqual(ledger(market),before)
        self.assertEqual(calls,[])

    def test_wrapped_gu_purchase_is_not_bypassed_by_partial_kernel(self):
        market=world();calls=self.wrapped(market.resident_gu,'_purchase')
        for entry in market.goods.values():entry['amount']=1
        market.population.household_stones=10
        before=ledger(market)
        self.assertIs(economy._native.resident_gu_feed(market.resident_gu,1),NotImplemented)
        self.assertEqual(ledger(market),before)
        self.assertEqual(calls,[])
        market.resident_gu.advance_day(1)
        self.assertTrue(calls)


if __name__=='__main__':
    unittest.main()
