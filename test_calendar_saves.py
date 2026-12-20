"""The economic calendar, owned provisions and pending councils survive loading."""
import copy
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest

from benchmark_redesign import state_hash
from economy import DAY
from saves import capture,validate,write_save,SaveError
from world_loading import build_new_game,build_loaded_game
from world_options import WorldOptions


def display_stubs(game):
    game.map_mode=SimpleNamespace(get=lambda:'Terrain')
    game.map_goods=SimpleNamespace(get=lambda:'All goods')
    game.output=SimpleNamespace(get=lambda *args:'Calendar save')


class CalendarSaveTests(unittest.TestCase):
    def test_round_trip_preserves_dates_pantries_and_future_continuation(self):
        game=build_new_game('Calendar save',seed=184,options=WorldOptions(20,10,64000,64000),simulation_policy='calendar')
        display_stubs(game)
        game.loc_sys.economy_time=10*DAY;game.loc_sys.caravans.advance(10)
        data=capture(game)
        validate(data)
        self.assertEqual(data['simulation_policy'],'calendar')
        target=Path('native_build/test_tmp').resolve();target.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target) as directory:
            path=Path(directory)/'calendar.json';write_save(path,data)
            other,_=build_loaded_game(path)
        self.assertEqual(state_hash(game),state_hash(other))
        for day in (16,30,35):
            for current in (game,other):
                current.loc_sys.economy_time=day*DAY;current.loc_sys.caravans.advance(day)
            self.assertEqual(state_hash(game),state_hash(other),day)
        for change in ('date','pantry','policy'):
            invalid=copy.deepcopy(data)
            market=invalid['tribes'][0]['entries'][0]['market']
            if change=='date':market['household_next_trade']=market['last_day']
            elif change=='pantry':market['household_pantry'][next(iter(market['goods']))]=-1
            else:invalid['simulation_policy']='unknown'
            with self.assertRaises(SaveError):validate(invalid)


if __name__=='__main__':
    unittest.main()
