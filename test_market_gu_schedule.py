"""Sparse Gu-shop events retain every catalogue clock and finite feeding asset."""
import copy
import json
import unittest
from unittest.mock import patch

from economy import DAY, resource
from market_gu import advance, entries
from test_mission_hall import hall_game


def reference_feeding(record, definitions, goods, day):
    """Independent explicit catalogue loop used before sparse scheduling."""
    now = day*DAY
    for ident,definition,name in definitions:
        feeding = definition['feeding']
        interval = int(feeding['interval_hours']*3600)
        meals = (now-record['feeding_clock'][ident])//interval
        count = record['stock'][ident]
        if meals:
            need = count*meals
            food = goods.get(name) if count else None
            if not count or food and food['amount'] >= need:
                if count: food['amount'] -= need
                record['hungry_since'][ident] = None
            elif record['hungry_since'][ident] is None:
                record['hungry_since'][ident] = record['feeding_clock'][ident]+interval
            record['feeding_clock'][ident] += meals*interval
        hungry = record['hungry_since'][ident]
        if hungry is not None and now >= hungry+feeding['grace_hours']*3600:
            record['stock'][ident] = 0
            record['hungry_since'][ident] = None
    record['last_day'] = day


class MarketGuScheduleTests(unittest.TestCase):
    def empty_shop(self):
        game,key,tribe = hall_game()
        record = game.gu.shop(key,tribe)
        record['stock'].update(dict.fromkeys(record['stock'],0))
        tribe['market'].gu_progress.clear()
        return game,key,tribe,record

    def test_sixty_day_feeding_matches_explicit_loop_with_imports_and_shortages(self):
        game,key,tribe,record = self.empty_shop()
        expected = copy.deepcopy(record)
        goods = copy.deepcopy(tribe['market'].goods)
        definitions = entries(game.gu)
        chosen = []
        intervals = set()
        for ident,definition,name in definitions:
            hours = definition['feeding']['interval_hours']
            if hours not in intervals:
                chosen.append((ident,definition,name)); intervals.add(hours)
        for day in range(1,61):
            if day%5 == 1:
                for ident,definition,name in chosen:
                    record['stock'][ident] += 3
                    expected['stock'][ident] += 3
                    # Scarce stock alternates with full supplies; overlapping
                    # habitats still consume in canonical catalogue order.
                    amount = day%3
                    entry = resource(definition['path'],definition['rank'],definition['rarity'])
                    tribe['market'].goods.setdefault(name,dict(entry))
                    goods.setdefault(name,dict(entry))
                    tribe['market'].goods[name]['amount'] = amount
                    goods[name]['amount'] = amount
            advance(game.gu,key,tribe,day)
            reference_feeding(expected,definitions,goods,day)
            self.assertEqual(copy.deepcopy(record),expected,f'day {day}')
            self.assertEqual(tribe['market'].goods,goods,f'goods day {day}')

    def test_empty_clocks_serialize_as_canonical_plain_dictionaries(self):
        game,key,tribe,record = self.empty_shop()
        advance(game.gu,key,tribe,7)
        clocks = record['feeding_clock']
        expected = {ident:(7*DAY//int(definition['feeding']['interval_hours']*3600))*
                    int(definition['feeding']['interval_hours']*3600)
                    for ident,definition,_ in entries(game.gu)}
        self.assertEqual(dict(clocks),expected)
        self.assertEqual(copy.deepcopy(clocks),expected)
        self.assertEqual(json.loads(json.dumps(clocks)),expected)
        self.assertIs(type(copy.deepcopy(record)['stock']),dict)
        self.assertIs(type(copy.deepcopy(record)['feeding_clock']),dict)

    def test_import_materializes_the_correct_eighteen_hour_phase(self):
        game,key,tribe,record = self.empty_shop()
        ident,definition,name = next(row for row in entries(game.gu)
                                    if row[1]['feeding']['interval_hours'] == 18)
        advance(game.gu,key,tribe,7)
        record['stock'][ident] = 2
        self.assertEqual(record['feeding_clock'][ident],162*3600)
        tribe['market'].goods.setdefault(name,resource(definition['path'],definition['rank'],definition['rarity'],amount=100))
        before = tribe['market'].goods[name]['amount']
        advance(game.gu,key,tribe,8)
        self.assertEqual(record['feeding_clock'][ident],180*3600)
        self.assertEqual(tribe['market'].goods[name]['amount'],before-2)

    def test_future_explicit_clock_is_not_moved_back_by_an_empty_read(self):
        game,key,tribe,record = self.empty_shop()
        advance(game.gu,key,tribe,2)
        ident = next(iter(record['stock']))
        record['feeding_clock'][ident] = 60*3600
        self.assertEqual(record['feeding_clock'][ident],60*3600)
        record['stock'][ident] = 1
        self.assertEqual(record['feeding_clock'][ident],60*3600)

    def test_backdated_empty_clock_waits_for_the_next_committed_day(self):
        game,key,tribe,record = self.empty_shop()
        advance(game.gu,key,tribe,7)
        ident = next(iter(record['stock']))
        record['feeding_clock'][ident] = 0
        self.assertEqual(record['feeding_clock'][ident],0)
        expected = copy.deepcopy(record)
        goods = copy.deepcopy(tribe['market'].goods)
        record['stock'][ident] = expected['stock'][ident] = 1
        advance(game.gu,key,tribe,8)
        reference_feeding(expected,entries(game.gu),goods,8)
        self.assertEqual(copy.deepcopy(record),expected)
        self.assertEqual(tribe['market'].goods,goods)

    def test_union_and_shallow_copy_materialize_current_empty_clocks(self):
        game,key,tribe,record = self.empty_shop()
        advance(game.gu,key,tribe,7)
        clocks = record['feeding_clock']
        canonical = copy.deepcopy(clocks)
        self.assertEqual(clocks | {},canonical)
        self.assertEqual({} | clocks,canonical)
        self.assertEqual(copy.copy(clocks),canonical)

    def test_public_stock_mutations_keep_the_sparse_index_exact(self):
        game,key,tribe,record = self.empty_shop()
        stock = record['stock']
        first,second = list(stock)[:2]
        stock[first] = 3
        stock.update({second:4})
        self.assertEqual(stock.active,{first,second})
        stock |= {first:0}
        self.assertEqual(stock.active,{second})
        stock.pop(second)
        self.assertFalse(stock.active)
        stock.setdefault(second,5)
        self.assertEqual(stock.active,{second})
        copied = copy.deepcopy(stock)
        self.assertIs(type(copied),dict)
        stock.clear()
        self.assertFalse(stock.active)

    def test_empty_daily_update_does_not_walk_the_catalogue(self):
        game,key,tribe,record = self.empty_shop()
        with patch('market_gu.entries',side_effect=AssertionError('catalogue scan')):
            for day in range(1,20):
                advance(game.gu,key,tribe,day)
        self.assertEqual(record['last_day'],19)


if __name__ == '__main__':
    unittest.main()
