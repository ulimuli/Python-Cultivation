"""Parallel proposals preserve route ordering, money and shipment identity."""
import unittest
from unittest.mock import patch

from benchmark_redesign import state_hash
from world_loading import build_new_game
from world_options import WorldOptions
from parallel_trades import waves,shipment_waves


class ParallelTradeTests(unittest.TestCase):
    def test_shared_dependencies_keep_order_and_independent_routes_share_wave(self):
        from types import SimpleNamespace
        routes={key:dict(a=a,b=b) for key,a,b in
                (('a','one','two'),('b','three','four'),('c','two','five'),('d','five','six'))}
        network=SimpleNamespace(routes=routes,trade_dependencies=lambda pair:set(pair))
        self.assertEqual(waves(network,list(routes)),[[(0,'a'),(1,'b')],[(2,'c')],[(3,'d')]])

    def test_arrival_waves_preserve_history_and_shared_incoming_cargo(self):
        from types import SimpleNamespace
        shipments={str(i):dict(source=a,target=b,circuit=True,stage=stage,arrival_day=1)
                   for i,a,b,stage in ((0,'a','b','Returning'),(1,'c','d','Traveling'),
                                       (2,'b','e','Traveling'),(3,'f','g','Preparing'),(4,'e','h','Traveling'))}
        network=SimpleNamespace(shipments=shipments,trade_dependencies=lambda pair:set(pair))
        self.assertEqual(shipment_waves(network,list(shipments),1),
                         [[('0',False),('1',True),('3',False)],[('2',True)],[('4',True)]])

    def test_complete_year_matches_original_order_without_temporary_ids(self):
        a,b=(build_new_game('Trade batch',seed=184,options=WorldOptions(30,10,60,60)) for _ in range(2))
        try:
            for day in (1,30,65,360):
                with patch.dict('os.environ',{'CULTIVATION_TRADE_BATCHES':'0'}):
                    a.loc_sys.economy_time=day*86400;a.loc_sys.caravans.advance(day)
                b.loc_sys.economy_time=day*86400;b.loc_sys.caravans.advance(day)
                self.assertEqual(state_hash(a),state_hash(b),day)
                self.assertTrue(all(int(ident)>=0 for ident in b.loc_sys.caravans.shipments))
        finally:
            for game in (a,b):game.loc_sys.caravans.settlement_calendar().workers.close()


if __name__=='__main__':unittest.main()
