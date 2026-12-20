"""Month-wide prices, fixed quotes, finite standing orders and save continuity."""
import copy
import random
import unittest
from unittest.mock import patch

import economy
import monthly_prices
import payroll
from benchmark_redesign import state_hash
from test_monthly_life import game


class MonthlyPriceTests(unittest.TestCase):
    def test_native_monthly_books_match_python_across_all_resource_ranks(self):
        _,m=game();rng=random.Random(8102)
        for path in ('Food path','Wood path','Metal path'):
            for rank in range(10):
                for rarity in economy.RARITIES:
                    entry=economy.resource(path,rank,rarity);m.goods[entry['item']]=entry
        for _ in range(30):
            state=copy.deepcopy(m.monthly_prices)
            state.update(people=rng.randrange(10**10),capacity=rng.randrange(120000,10**10),
                         city=bool(rng.randrange(2)),food_target=rng.randrange(10**9),goods={})
            state['demand']={name:rng.randrange(max(1,10000//5**entry['rank'])) for name,entry in m.goods.items()}
            for entry in m.goods.values():entry['amount']=rng.randrange(100000)
            native=economy._native.monthly_price_book(m,state);self.assertIsNot(native,NotImplemented)
            m.monthly_prices=state
            for name,entry in m.goods.items():monthly_prices.row(m,name,entry,entry['amount'])
            self.assertEqual(native,state['goods'])
        state=copy.deepcopy(m.monthly_prices);state['people']=10**30;before=copy.deepcopy(state)
        self.assertIs(economy._native.monthly_price_book(m,state),NotImplemented)
        self.assertEqual(before,state)

    def test_empty_private_pantry_cannot_trigger_emergency_market_purchases(self):
        a,m=game();b,reference=game()
        for market in (m,reference):
            market.population.household_stones=1_000_000
            market.household_pantry.clear();market.household_orders.clear()
            for band in market.resident_gu.bands:band.update(next_feed=1,missed_since=None,dead=False)
            market.resident_gu._ensure_schedules()
        with patch.object(economy._native,'resident_gu_feed',side_effect=AssertionError('Unnecessary partial range scan')):
            for day in (1,2,3,5,10):m.advance(day*86400)
        with patch.object(economy._native,'market_advance',None),patch.object(economy._native,'market_day',None):
            for day in range(1,11):reference.advance(day*86400)
        from saves import MARKET_FIELDS
        self.assertEqual(({key:getattr(m,key) for key in MARKET_FIELDS},m.population.to_state(),m.resident_gu.to_state()),
                         ({key:getattr(reference,key) for key in MARKET_FIELDS},reference.population.to_state(),reference.resident_gu.to_state()))

    def test_monthly_save_restores_orders_prices_and_future_income(self):
        from pathlib import Path
        import tempfile
        from test_calendar_saves import display_stubs
        from saves import capture,validate,write_save,SaveError
        from world_loading import build_loaded_game
        a,m=game();display_stubs(a)
        a.loc_sys.economy_time=29*86400;a.loc_sys.caravans.advance(29)
        name=m.product['item'];m.goods[name]['amount']=0
        m.household_orders[name]=dict(quantity=10,price=monthly_prices.unit(m,name,True),food=False)
        data=validate(capture(a))
        target=Path('native_build/test_tmp').resolve();target.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target) as directory:
            path=Path(directory)/'monthly.json';write_save(path,data);b,_=build_loaded_game(path)
        try:
            self.assertEqual(state_hash(a),state_hash(b))
            for day in (30,65):
                for current in (a,b):
                    current.loc_sys.economy_time=day*86400;current.loc_sys.caravans.advance(day)
                self.assertEqual(state_hash(a),state_hash(b),day)
            bad=copy.deepcopy(data);bad['tribes'][0]['entries'][0]['market']['monthly_prices']['month']+=1
            with self.assertRaises(SaveError):validate(bad)
            bad=copy.deepcopy(data)
            entry=next(t for tile in bad['tribes'] for t in tile['entries'] if t['market']['household_orders'])
            next(iter(entry['market']['household_orders'].values()))['price']+=1
            with self.assertRaises(SaveError):validate(bad)
        finally:
            for current in (a,b):current.loc_sys.caravans.settlement_calendar().workers.close()

    def test_stock_and_demand_edits_do_not_reprice_until_month_boundary(self):
        g,m=game();name=m.product['item'];ask=m.price(name,True);bid=m.price(name,False)
        before=copy.deepcopy(m.monthly_prices)
        m.goods[name]['amount']=0;m.population.food=0
        self.assertEqual(m.price(name,True),ask)
        self.assertEqual(m.price(name,False),bid)
        self.assertFalse(monthly_prices.roll(m,29));self.assertEqual(m.monthly_prices,before)
        monthly_prices.roll(m,30)
        self.assertGreaterEqual(m.price(name,True),ask)
        self.assertEqual(m.monthly_prices['month'],1)

    def test_billion_unit_quotes_are_constant_exact_and_split_equivalent(self):
        _,m=game();name=m.product['item']
        for buying in (False,True):
            price=monthly_prices.unit(m,name,buying,.8)
            total=m.quote(name,10**12,buying,.8)
            self.assertEqual(total,price*10**12)
            self.assertEqual(total,m.quote(name,1,buying,.8)+m.quote(name,10**12-1,buying,.8,stock=0))
            terms=m._dynamic_quote_terms(m.goods[name],buying,.8)
            self.assertEqual(economy._native.dynamic_quote(10**12,0,buying,terms),total)

    def test_gu_price_is_fixed_per_market_month_and_inspection_is_read_only(self):
        g,m=game();key=m._payroll_key;record=g.gu.state['markets'][key]
        ident=next(iter(record['stock']));definition=g.gu.data['worms'][ident]
        before=copy.deepcopy(m.monthly_prices)
        price=monthly_prices.gu_price(m,ident,definition)
        record['stock'][ident]=10**9
        self.assertEqual(monthly_prices.gu_price(m,ident,definition),price)
        self.assertEqual(m.monthly_prices,before)
        monthly_prices.roll(m,30)
        self.assertLessEqual(monthly_prices.gu_price(m,ident,definition),price)

    def test_standing_order_waits_for_real_import_and_conserves_money(self):
        _,m=game();name=m.product['item'];unit=monthly_prices.unit(m,name,True)
        m.goods[name]['amount']=0;m.population.household_stones=100
        m.household_orders={name:dict(quantity=7,price=unit,food=False)}
        total=m.coins+m.population.household_stones
        payroll.fulfill_orders(m)
        self.assertEqual(m.household_orders[name]['quantity'],7)
        before=m.household_pantry.get(name,0)
        m.goods[name]['amount']=3;payroll.fulfill_orders(m)
        self.assertEqual(m.goods[name]['amount'],0)
        self.assertEqual(m.household_orders[name]['quantity'],4)
        self.assertEqual(m.household_pantry[name],before+3)
        self.assertAlmostEqual(m.coins+m.population.household_stones,total)
        self.assertEqual(m.price(name,True),unit/1_000_000)

    def test_native_and_daily_market_paths_match_with_monthly_contracts(self):
        a,_=game();b,_=game()
        with patch.dict('os.environ',{'CULTIVATION_DAILY_SETTLEMENT':'1'}):
            a.loc_sys.economy_time=360*86400;a.loc_sys.caravans.advance(360)
        b.loc_sys.economy_time=360*86400;b.loc_sys.caravans.advance(360)
        self.assertEqual(state_hash(a),state_hash(b))


if __name__=='__main__':unittest.main()
