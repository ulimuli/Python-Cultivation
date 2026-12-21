import copy
import unittest
from economy import DAY, GROUPS, RARITIES, TribeMarket, resource
from main import Game
from map_modes import WorldEconomy

class EconomyTests(unittest.TestCase):
    def market(self, group='Wood path', rank=2, rarity='Common'):
        return TribeMarket(group, rank, rarity, seed=42)

    def test_rank_and_rarity_identity(self):
        goods=[resource(g,r,q) for g in GROUPS for r in range(10) for q in RARITIES]
        self.assertEqual(len({g['item'] for g in goods}),len(GROUPS)*30)
        self.assertNotIn('Gu food',GROUPS)
        self.assertEqual(resource('Metal path',4,'Rare')['item'],'Rank 4 Rare Metal path materials')
        for rank in (-1,10,True):
            with self.assertRaises(ValueError): resource('Wood path',rank)

    def test_local_prices_make_trade_routes(self):
        producer=self.market(); importer=self.market('Metal path')
        name=resource('Wood path')['item']
        self.assertLess(producer.price(name,True),importer.price(name,False))

    def test_production_import_demand_and_caps(self):
        m=self.market(rarity='Rare'); name=m.product['item']
        before=m.goods[name]['amount']; imported=resource('Metal path')['item']
        imp_before=m.goods[imported]['amount']
        m.advance(DAY-1); self.assertEqual(m.goods[name]['amount'],before)
        m.advance(DAY); self.assertEqual(m.goods[name]['amount'],before)
        m.advance(14*DAY); self.assertEqual(m.goods[name]['amount'],before+250)
        self.assertEqual(m.goods[imported]['amount'],max(0,imp_before-14))
        m.advance(50*360*DAY)
        self.assertEqual(m.goods[name]['amount'],m.capacity)
        self.assertTrue(all(0<=g['amount']<=m.capacity for g in m.goods.values()))
        self.assertEqual(m.coins,m.treasury_limit)

    def test_large_skip_matches_daily_steps(self):
        a=self.market(); b=self.market()
        a.advance(50*DAY)
        for day in range(1,51): b.advance(day*DAY)
        self.assertEqual(a.goods,b.goods); self.assertEqual(a.coins,b.coins)

    def test_bulk_matches_repeated_units(self):
        a=self.market(); b=self.market(); name=a.product['item']
        inv_a=[]; inv_b=[]; cash=100000
        cash_a,count,total,_=a.trade(inv_a,cash,name,10)
        cash_b=cash
        for _ in range(count): cash_b,*_=b.trade(inv_b,cash_b,name,1)
        self.assertEqual((cash_a,inv_a,a.goods),(cash_b,inv_b,b.goods))
        # Compare sales too: batch cannot bypass decreasing marginal prices.
        cash_a,*_=a.trade(inv_a,cash_a,name,None,False)
        for _ in range(count): cash_b,*_=b.trade(inv_b,cash_b,name,1,False)
        self.assertEqual((cash_a,inv_a,a.goods),(cash_b,inv_b,b.goods))
        self.assertLess(cash_a,cash)

    def test_stock_money_conserved_and_invalid_trades_rejected(self):
        m=self.market(); inv=[]; name=m.product['item']; before=copy.deepcopy(m.goods)
        for amount in (0,-1,True,1.2):
            cash,count,*_=m.trade(inv,100,name,amount)
            self.assertEqual((cash,count),(100,0))
            self.assertEqual(before,m.goods)
        original_stock=m.goods[name]['amount']; original_coins=m.coins+100
        cash,count,*_=m.trade(inv,100,name,None)
        self.assertEqual(m.coins+cash,original_coins)
        self.assertEqual(m.goods[name]['amount']+inv[0]['amount'],original_stock)
        self.assertGreater(count,0)

    def test_seller_budget_and_storage_limits(self):
        m=self.market(); item=resource('Metal path',amount=m.capacity); inv=[item]
        m.coins=0
        self.assertEqual(m.trade(inv,0,item['item'],None,False)[1],0)
        m.coins=100000
        cash,count,*_=m.trade(inv,0,item['item'],None,False)
        self.assertEqual(m.goods[item['item']]['amount'],m.capacity)
        self.assertLessEqual(count,m.capacity); self.assertGreater(cash,0)
        self.assertEqual(m.trade(inv,cash,item['item'],None,False)[1],0)

    def test_rare_exports_can_be_sold_elsewhere(self):
        m=self.market('Metal path',4); inv=[resource('Wood path',4,'Rare',3)]
        cash,count,*_=m.trade(inv,0,inv[0]['item'],1,False)
        self.assertGreater(cash,0); self.assertEqual(count,1)
        self.assertEqual(m.goods[inv[0]['item']]['amount'],1)
        high=[resource('Metal path',9,'Rare',1)]
        self.assertEqual(m.trade(high,0,high[0]['item'],1,False)[1],0)

    def test_rare_cycles_preserve_partial_progress_and_integer_stock(self):
        for rank, cycle in ((1,7),(2,14),(3,28)):
            a=self.market(rank=rank,rarity='Rare'); b=self.market(rank=rank,rarity='Rare')
            name=a.product['item']; initial=a.goods[name]['amount']
            self.assertLessEqual(initial,250)
            a.advance((cycle-1)*DAY)
            self.assertEqual(a.goods[name]['amount'],initial)
            a.advance(cycle*DAY)
            self.assertEqual(a.goods[name]['amount'],initial+250)
            a.advance(100*DAY)
            for day in range(1,101): b.advance(day*DAY)
            self.assertEqual(a.goods,b.goods)
            self.assertTrue(all(type(g['amount']) is int for g in a.goods.values()))

    def test_rank_nine_market_supported(self):
        m=self.market('Metal path',9,'Rare'); inv=[]
        cash,count,*_=m.trade(inv,10**15,m.product['item'],1)
        self.assertEqual(count,1); self.assertEqual(inv[0]['rank'],9)

    def test_time_does_not_destroy_earned_treasury(self):
        m=self.market(); m.coins=m.treasury_limit+1000; m.advance(DAY)
        self.assertEqual(m.coins,m.treasury_limit+1000)

    def test_gui_tribe_travel_trade_revisit_and_closed_panel_production(self):
        from test_worldplay import compact_startup
        compact_startup(self)
        g=Game(); g.window(False); g.root.withdraw()
        errors=[]; g.root.report_callback_exception=lambda *args: errors.append(args)
        try:
            # This test isolates market catch-up; physical transport is covered
            # by test_worldplay's closed-panel and save-interrupted trade checks.
            g.academy['status']='Legacy'
            g.hours=[2]*24
            g.loc_sys.world_economy = WorldEconomy(42, 2)
            from caravans import CaravanNetwork
            g.wild=None
            g.loc_sys.tiles_col.clear(); g.gu.state['markets'].clear()
            g.teams.villages.clear(); g.teams.cache.clear()
            g.loc_sys.caravans = CaravanNetwork(g.loc_sys)
            g.loc(); g.root.update(); loc=g.loc_sys
            tribes=loc.ensure_collections()
            self.assertEqual(len({t['market'].specialty for t in tribes}),len(tribes))
            coord=loc.place_coord
            loc.collection_list.selection_set(0); loc.show_production()
            loc.cur_col=tribes[0]['name']
            loc.choose_destination('Clan Hall')
            loc.close_inv(); g.dtime(5*3600)
            self.assertEqual(loc.cur_col,tribes[0]['name'])
            g.loc(); g.root.update()
            loc.collection_list.selection_set(0); loc.dis_loc_loc.set('Market Place'); loc.travel()
            g.dtime(3600); g.root.update()
            self.assertEqual(loc.cur_plc,'Market Place')
            m=loc.active_market(); loc.user_coins=10000
            name=resource(m.specialty)['item']; loc.trade_tree.focus(name)
            stock=m.goods[name]['amount']; loc.count_item(1,True)
            g.player_planner.decision()
            self.assertEqual(m.goods[name]['amount'],stock-1)
            loc.close_inv(); g.loc(); g.root.update()
            self.assertIs(loc.active_market(),m)
            self.assertEqual(m.goods[name]['amount'],stock-1)
            loc.close_inv(); g.dtime(2*DAY,stop_for_gu=False,stop_for_contract=False)
            loc.ensure_collections(coord)
            output=m.population.summary()['normal_output']
            self.assertEqual(loc.active_market().goods[name]['amount'],min(m.capacity,stock-1+2*output)-2*m.household_demand().get(name,0))
            loc.update_place('Forest'); loc.col_list_update((1,1)); loc.ensure_collections()
            loc.update_place('Plains'); loc.col_list_update(coord); loc.cur_col=tribes[0]['name']
            self.assertIs(loc.active_market(),m)
            self.assertFalse(errors)
        finally:
            g.root.destroy()

if __name__=='__main__': unittest.main()
