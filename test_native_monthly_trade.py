"""Native monthly convoy purchases preserve complete-world finite ledgers."""
import copy
import unittest
from unittest.mock import patch

import economy
from benchmark_redesign import state_hash
from world_loading import build_new_game
from world_options import WorldOptions


@unittest.skipUnless(hasattr(economy._native,'monthly_return_buy'),'Native monthly trade is not built')
class NativeMonthlyTradeTests(unittest.TestCase):
    def test_complete_year_matches_public_python_purchases(self):
        a,b=(build_new_game('Monthly trade',seed=184,options=WorldOptions(30,10,60,60)) for _ in range(2))
        kernel=economy._native.monthly_return_buy;success=[]
        def counted(*args):
            result=kernel(*args)
            if result is not NotImplemented:success.append(1)
            return result
        try:
            for day in (1,30,65,360):
                with patch.object(economy._native,'monthly_return_buy',None):
                    a.loc_sys.economy_time=day*86400;a.loc_sys.caravans.advance(day)
                with patch.object(economy._native,'monthly_return_buy',counted):
                    b.loc_sys.economy_time=day*86400;b.loc_sys.caravans.advance(day)
                self.assertEqual(state_hash(a),state_hash(b),day)
            self.assertGreater(len(success),0)
        finally:
            for game in (a,b):game.loc_sys.caravans.settlement_calendar().workers.close()

    def test_overflow_does_not_partly_spend_cargo_or_cash(self):
        game=build_new_game('Overflow trade',seed=184,options=WorldOptions(15,1,60,60))
        network=game.loc_sys.caravans;markets=[network.market(key) for key in network.assignments]
        market,home=markets[:2]
        shipment=dict(cargo={},capacity=10**30,purse=1000,purchase_cost=0,bought=0,fee=10)
        before=copy.deepcopy((market.goods,market.coins,home.goods,home.coins,shipment))
        self.assertIs(economy._native.monthly_return_buy(market,home,shipment,{}, {}, {},False,0),NotImplemented)
        self.assertEqual(before,(market.goods,market.coins,home.goods,home.coins,shipment))


if __name__=='__main__':unittest.main()
