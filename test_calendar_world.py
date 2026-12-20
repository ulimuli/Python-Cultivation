"""Calendar batching matches daily settlement of the same approved game rules."""
import os
import unittest
from unittest.mock import patch

from benchmark_redesign import state_hash
from economy import DAY
from world_loading import build_new_game
from world_options import WorldOptions


class CalendarWorldTests(unittest.TestCase):
    def test_complete_world_ledgers_match_daily_settlement_through_a_year(self):
        def world():
            return build_new_game('Calendar parity',seed=184,options=WorldOptions(20,100,64000,64000))
        fast,reference=world(),world()
        for day in (0,1,2,3,7,10,28,30,35,239,360,400):
            fast.loc_sys.economy_time=day*DAY
            reference.loc_sys.economy_time=day*DAY
            fast.loc_sys.caravans.advance(day)
            with patch.dict(os.environ,{'CULTIVATION_DAILY_SETTLEMENT':'1'}):
                reference.loc_sys.caravans.advance(day)
            a,b=state_hash(fast),state_hash(reference)
            changed=[key for key in a['records'] if a['records'][key]!=b['records'].get(key)]
            self.assertEqual(a['sha256'],b['sha256'],(day,changed))
            for game in (fast,reference):
                network=game.loc_sys.caravans
                self.assertTrue(all(m.last_day==m.population.day==m.resident_gu.day==day
                                    for key in network.assignments for m in [network.market(key)]))
                self.assertTrue(all(record['last_day']==day for record in game.gu.state['markets'].values()))


if __name__=='__main__':
    unittest.main()
