"""Habitat surveys and prepaid shop meals retain finite, observable assets."""
import copy
import unittest
from unittest.mock import patch

from economy import DAY
import market_gu
from test_mission_hall import hall_game


class CalendarGuShopTests(unittest.TestCase):
    def empty(self):
        game,key,tribe=hall_game();market=tribe['market']
        market.household_interval=7;market.household_next_trade=7
        record=game.gu.state['markets'][key]
        record['stock'].update(dict.fromkeys(record['stock'],0))
        record['wild'].update(dict.fromkeys(record['wild'],0))
        market.gu_progress.clear()
        return game,key,tribe,record

    def funded(self):
        game,key,tribe,record=self.empty();market=tribe['market']
        ident,definition,name=next(row for row in market_gu.entries(game.gu)
                                   if row[1]['feeding']['interval_hours']==18)
        record['stock'][ident]=3
        market.goods.setdefault(name,dict(item=name,amount=10000))['amount']=10000
        market_gu.configure_calendar(game.gu,key,tribe)
        record['next_emergence']=20;record['next_provision']=10
        market_gu._provision_shop(game.gu,market,record,10)
        return game,key,tribe,record,ident,name

    def test_prepared_quiet_plan_is_read_only_and_commits_without_replanning(self):
        game,key,tribe,record,ident,name=self.funded()
        other,other_key,other_tribe,expected,_,_=self.funded()
        before=copy.deepcopy(record),copy.deepcopy(tribe['market'].goods)
        plan=market_gu.prepare_quiet(game.gu,key,tribe,7)
        self.assertIsNotNone(plan)
        self.assertEqual((copy.deepcopy(record),tribe['market'].goods),before)
        # Owner production may change warehouse goods after shop certification.
        tribe['market'].goods[name]['amount']+=5
        with patch.object(market_gu,'_active_shop_ids',side_effect=AssertionError('replanned')):
            self.assertTrue(market_gu.apply_quiet(plan))
        self.assertTrue(market_gu.advance_quiet(other.gu,other_key,other_tribe,7))
        self.assertEqual(copy.deepcopy(record),copy.deepcopy(expected))
        self.assertFalse(market_gu.apply_quiet(plan))

    def test_prepared_quiet_plan_rejects_each_stale_input_before_mutating_assets(self):
        for change in ('stock','new_stock','hunger','clock','pantry','replace_pantry',
                       'date','emergence','provision','clock_now','feeding'):
            with self.subTest(change=change):
                game,key,tribe,record,ident,name=self.funded()
                plan=market_gu.prepare_quiet(game.gu,key,tribe,7)
                feeding=game.gu.data['worms'][ident]['feeding'];hours=feeding['interval_hours']
                try:
                    if change=='stock':record['stock'][ident]+=1
                    elif change=='new_stock':
                        inactive=next(k for k,v in record['stock'].items() if not v)
                        record['stock'][inactive]=1
                    elif change=='hunger':record['hungry_since'][ident]=0
                    elif change=='clock':record['feeding_clock'][ident]+=1
                    elif change=='pantry':record['pantry'][name]-=1
                    elif change=='replace_pantry':record['pantry']=dict(record['pantry'])
                    elif change=='date':record['last_day']+=1
                    elif change=='emergence':record['next_emergence']+=1
                    elif change=='provision':record['next_provision']+=1
                    elif change=='clock_now':record['feeding_clock'].now+=DAY
                    elif change=='feeding':feeding['interval_hours']+=1
                    before=copy.deepcopy(record),copy.deepcopy(tribe['market'].goods)
                    self.assertFalse(market_gu.apply_quiet(plan))
                    self.assertEqual((copy.deepcopy(record),tribe['market'].goods),before)
                finally:
                    feeding['interval_hours']=hours

    def test_bootstrap_only_transfers_existing_materials_to_private_storage(self):
        game,key,tribe=hall_game();market=tribe['market'];market.household_interval=7
        market.household_next_trade=7
        goods={name:entry['amount'] for name,entry in market.goods.items()}
        coins=market.coins
        record=market_gu.configure_calendar(game.gu,key,tribe)
        for name,amount in goods.items():
            self.assertEqual(amount,market.goods[name]['amount']+record['pantry'].get(name,0))
        self.assertEqual(market.coins,coins)
        before=copy.deepcopy(record),copy.deepcopy(market.goods)
        market_gu.configure_calendar(game.gu,key,tribe)
        self.assertEqual((copy.deepcopy(record),market.goods),before)

    def test_only_accumulated_production_releases_gu_on_the_survey_date(self):
        game,key,tribe,record=self.empty();market=tribe['market']
        name,ids=next((name,ids) for name,ids in market_gu.pools(game.gu).items()
                      if game.gu.data['worms'][ids[0]]['path']==market.specialty
                      and game.gu.data['worms'][ids[0]]['rank']==1)
        spec=game.gu.data['worms'][ids[0]]
        market.gu_progress[name]=100*market_gu.birth_units(spec['rank'],spec['rarity'])+17
        market_gu.configure_calendar(game.gu,key,tribe);record['next_emergence']=10
        for day in range(1,10):
            market_gu.advance(game.gu,key,tribe,day)
            self.assertEqual(sum(record['stock'].values())+sum(record['wild'].values()),0)
        market_gu.advance(game.gu,key,tribe,10)
        self.assertEqual(sum(record['stock'].values()),80)
        self.assertEqual(sum(record['wild'].values()),20)
        self.assertEqual(market.gu_progress[name],17)
        self.assertEqual(record['next_emergence'],40)

    def test_private_funded_meals_batch_to_the_same_complete_shop_state(self):
        def setup():
            game,key,tribe,record=self.empty();market=tribe['market']
            ident,definition,name=next(row for row in market_gu.entries(game.gu)
                                       if row[1]['feeding']['interval_hours']==18)
            record['stock'][ident]=3
            market.goods.setdefault(name,dict(item=name,amount=10000))['amount']=10000
            market_gu.configure_calendar(game.gu,key,tribe)
            record['next_emergence']=20;record['next_provision']=10
            market_gu._provision_shop(game.gu,market,record,10)
            return game,key,tribe,record
        fast,reference=setup(),setup()
        game,key,tribe,record=fast
        self.assertTrue(market_gu.advance_quiet(game.gu,key,tribe,7))
        other,other_key,other_tribe,expected=reference
        for day in range(1,8):market_gu.advance(other.gu,other_key,other_tribe,day)
        self.assertEqual(copy.deepcopy(record),copy.deepcopy(expected))
        self.assertEqual(tribe['market'].goods,other_tribe['market'].goods)

    def test_scarcity_keeps_first_missed_meal_and_real_death_deadline(self):
        game,key,tribe,record=self.empty();market=tribe['market']
        ident,definition,name=next(row for row in market_gu.entries(game.gu)
                                   if row[1]['feeding']['interval_hours']==18)
        record['stock'][ident]=3
        for entry in market.goods.values():entry['amount']=0
        market_gu.configure_calendar(game.gu,key,tribe);record['next_emergence']=30
        interval=int(definition['feeding']['interval_hours']*3600)
        death=interval+int(definition['feeding']['grace_hours']*3600)
        for day in range(1,(death+DAY-1)//DAY+1):
            market_gu.advance(game.gu,key,tribe,day)
            if day*DAY<death:
                self.assertEqual(record['stock'][ident],3)
                self.assertEqual(record['hungry_since'][ident],interval)
            else:
                self.assertEqual(record['stock'][ident],0)
                self.assertIsNone(record['hungry_since'][ident])


if __name__=='__main__':
    unittest.main()
