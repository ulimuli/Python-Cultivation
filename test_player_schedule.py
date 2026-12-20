"""Exclusive player activities, exact completions and saved continuations."""
import copy
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from player_schedule import blocks, template, validate, warning
from world_loading import build_new_game
from world_options import WorldOptions


def game():
    g=build_new_game('Planner',seed=184,options=WorldOptions(15,1,60,60))
    local=g.loc_sys;tribe=local.ensure_collections()[0]
    local.cur_col=tribe['name'];local.cur_plc='Home';local.place='Home'
    g.output=Mock();g.refresh_stats=Mock();g.update_caravan_markers=Mock()
    g.player_planner.enable()
    g.daily_schedule['slots']=[dict(kind='rest',place='Home') for _ in range(96)]
    g.player_planner.sync_legacy()
    return g


class ScheduleTests(unittest.TestCase):
    def test_templates_and_validation(self):
        g=game()
        for name in ('Academy day','Cultivation day','Work day'):
            s=template(name);self.assertEqual(len(s),96);self.assertFalse(warning(s))
            g.daily_schedule['slots']=s;validate(g.daily_schedule)
        bad=copy.deepcopy(g.daily_schedule);bad['slots'][0]['kind']='unknown'
        with self.assertRaises(AssertionError):validate(bad)

    def test_quarter_hour_cultivation_and_rest_count_for_tutorial(self):
        g=game();s=g.daily_schedule['slots']
        for i in range(1,5):s[i]=dict(kind='cultivate',place='Home')
        g.player_planner.sync_legacy()
        g.dtime(15*60);before=g.cue
        g.dtime(3600)
        self.assertGreater(g.cue,before)
        self.assertEqual(g.academy['practiced'],1)
        self.assertEqual(g.time_engine.now,4500)
        g.dtime(3600);self.assertGreaterEqual(g.academy['rested'],1)

    def test_work_requires_arrival_and_pays_only_work_seconds(self):
        g=game();local=g.loc_sys
        g.daily_schedule['slots']=[dict(kind='work',place='Workplace') for _ in range(96)]
        g.plan_action('hire')
        before=local.primeval_stones
        decision=g.player_planner.decision()
        self.assertEqual(decision['category'],1)
        self.assertEqual(local.ttt,0)
        self.assertEqual(local.cur_plc,'Workplace');self.assertEqual(local.primeval_stones,before)
        g.dtime(3599);self.assertEqual(local.primeval_stones,before)
        g.dtime(1);self.assertEqual(local.primeval_stones,before)
        self.assertEqual(sum(row['seconds'] for row in local.employment['claims'].values()),3600)
        self.assertEqual(g.cue,0)

    def test_village_services_are_instant_and_routine_resumes(self):
        g=game()
        g.plan_action('visit',place='Clan Academy')
        self.assertEqual(g.loc_sys.cur_plc,'Clan Academy')
        self.assertEqual(g.time_engine.now,0)
        self.assertFalse(g.daily_schedule['orders'])
        g.player_planner.decision()
        self.assertEqual(g.loc_sys.cur_plc,'Home')

    def test_refinement_commits_at_completion_without_double_time(self):
        g=game();definition=next(k for k,v in g.gu.data['worms'].items() if v['rank']==1)
        uid=g.gu.acquire(definition)
        g.plan_action('refine',{'uid':uid})
        g.dtime(3599)
        self.assertEqual(g.gu.state['worms'][uid]['refinement'],0)
        g.dtime(1)
        self.assertGreater(g.gu.state['worms'][uid]['refinement'],0)
        self.assertEqual(g.time_engine.now,3600)
        self.assertFalse(g.daily_schedule['orders'])
        progress=g.gu.state['worms'][uid]['refinement'];g.dtime(1)
        self.assertEqual(g.gu.state['worms'][uid]['refinement'],progress)

    def test_large_skip_and_small_steps_have_identical_order_results(self):
        a,b=game(),game()
        for g in (a,b):
            g.plan_action('cultivate',{'seconds':1800})
            g.plan_action('rest',{'seconds':1800})
        a.dtime(7200)
        for _ in range(120):b.dtime(60)
        self.assertEqual(a.time_engine.now,b.time_engine.now)
        self.assertAlmostEqual(a.cue,b.cue,places=8)
        self.assertAlmostEqual(a.aperture['essence'],b.aperture['essence'],places=8)
        self.assertEqual(a.daily_schedule,b.daily_schedule)

    def test_saved_mid_activity_can_resume_exactly_once(self):
        a,b=game(),game()
        a.plan_action('rest',{'seconds':1800});a.dtime(900)
        b.daily_schedule=copy.deepcopy(a.daily_schedule)
        for name in ('second','minute','hour','day','month','year'):setattr(b,name,getattr(a,name))
        b.loc_sys.economy_time=a.loc_sys.economy_time
        validate(b.daily_schedule)
        b.dtime(900)
        self.assertEqual(b.time_engine.now,1800)
        self.assertFalse(b.daily_schedule['orders']);self.assertEqual(len(b.daily_schedule['history']),1)

    def test_paused_routine_cannot_cultivate_or_work(self):
        g=game();g.daily_schedule['paused']=True
        g.daily_schedule['slots']=[dict(kind='cultivate',place='Home') for _ in range(96)]
        g.dtime(3600);self.assertEqual(g.cue,0)

    def test_pausing_plan_preserves_remaining_work_in_an_order(self):
        g=game();g.plan_action('cultivate',{'seconds':3600});g.dtime(900)
        g.daily_schedule['paused']=True;progress=g.cue;g.dtime(7200)
        self.assertEqual(g.cue,progress)
        g.daily_schedule['paused']=False;g.dtime(2699)
        self.assertTrue(g.daily_schedule['orders']);g.dtime(1)
        self.assertFalse(g.daily_schedule['orders'])

    def test_wrong_rank_gu_blocks_without_repeated_time_advance(self):
        g=game();uid=g.gu.acquire(next(k for k,v in g.gu.data['worms'].items() if v['rank']>1))
        g.plan_action('refine',{'uid':uid});g.dtime(3600)
        self.assertTrue(g.daily_schedule['blocked'])
        self.assertEqual(len(g.daily_schedule['orders']),1)

    def test_routine_refinement_does_not_overrun_the_next_block(self):
        g=game();uid=g.gu.acquire(next(k for k,v in g.gu.data['worms'].items() if v['rank']==1))
        g.daily_schedule['selected_gu']=uid
        for i in range(2):g.daily_schedule['slots'][i]=dict(kind='refine',place='Home')
        g.dtime(1800)
        self.assertEqual(g.time_engine.now,1800)
        self.assertEqual(g.gu.state['worms'][uid]['refinement'],0)
        self.assertFalse(g.daily_schedule['orders'])

    def test_local_mission_order_walks_works_and_reports_before_paying_once(self):
        from clans import ensure_clans,clan_key
        g=game();local=g.loc_sys;tribe=local.active_tribe()
        state=ensure_clans(g);key=clan_key(local.place_coord,tribe['name'])
        state['member']=key;state['records'][key]['rank']=1
        local.cur_plc='Mission Board'
        offer=next(o for o in g.missions.board() if o['kind']=='watch')
        before=local.primeval_stones
        g.plan_action('mission',{'ident':offer['id']})
        g.dtime(1)
        self.assertIsNotNone(g.missions.active);self.assertGreater(local.ttt,0)
        self.assertEqual(local.primeval_stones,before)
        g.dtime(local.trv_r_time)
        self.assertIsNotNone(g.missions.active['work_started'])
        order=g.daily_schedule['orders'][0]
        work=order['finish']-local.economy_time
        g.dtime(work-1);self.assertFalse(g.missions.active['work_done'])
        g.dtime(1);self.assertTrue(g.missions.active['work_done'])
        self.assertEqual(local.primeval_stones,before)
        self.assertGreater(local.ttt,0)
        g.dtime(local.trv_r_time)
        self.assertIsNone(g.missions.active)
        self.assertEqual(local.primeval_stones,before+offer['reward'])
        self.assertFalse(g.daily_schedule['orders'])
        g.dtime(1);self.assertEqual(local.primeval_stones,before+offer['reward'])

    def test_purchase_order_obeys_quote_budget_and_conserves_stones(self):
        g=game();local=g.loc_sys;local.cur_plc='Market Place';market=local.active_market()
        item=next(i for i in market.goods.values() if i['amount']>10)
        wallet=local.primeval_stones;treasury=market.coins;stock=item['amount']
        g.plan_action('buy_resource',dict(item=item['item'],quantity=2,budget=0))
        g.dtime(1)
        self.assertEqual(local.primeval_stones,wallet);self.assertEqual(item['amount'],stock)
        self.assertTrue(g.daily_schedule['blocked'])
        g.daily_schedule['orders'][0]['args']['budget']=wallet
        g.dtime(1)
        self.assertEqual(item['amount'],stock-2)
        self.assertAlmostEqual(wallet+treasury,local.primeval_stones+market.coins)

    def test_escort_order_joins_real_convoy_and_arrives_with_its_reserved_wage(self):
        from clans import ensure_clans
        g=game();local=g.loc_sys;network=local.caravans
        for _ in range(30):
            shipment=next((s for s in network.shipments.values() if s['stage']=='Preparing' and not s['escort']),None)
            if shipment:break
            g.dtime(86400)
        self.assertIsNotNone(shipment)
        g.rea=5
        source=shipment['source'];target=shipment['target'];route=network.routes[shipment['route']]
        start=tuple(route['start'] if source==route['a'] else route['end'])
        destination=tuple(route['end'] if target==route['b'] else route['start'])
        g.current_map.player_pos=g.cur_loc=start;local.col_list_update(start)
        local.cur_col=source.split(':',1)[1];local.cur_plc='Mission Board';local.ttt=0
        g.daily_schedule['home']=None;g.player_planner.enable()
        state=ensure_clans(g);state['member']=source;state['records'][source]['rank']=1
        offer=next(o for o in g.missions.board() if o.get('shipment')==shipment['id'])
        wallet=local.primeval_stones
        g.plan_action('mission',{'ident':offer['id']});g.dtime(1)
        if local.ttt:g.dtime(local.trv_r_time)
        self.assertTrue(shipment['joined'],g.daily_schedule['blocked']);self.assertEqual(local.primeval_stones,wallet)
        for _ in range(12):
            if not g.missions.active:break
            due=g.daily_schedule['orders'][0]['finish']
            g.dtime(max(1,due-local.economy_time))
        self.assertIsNone(g.missions.active)
        self.assertEqual(g.current_map.player_pos,destination)
        self.assertEqual(local.primeval_stones,wallet+offer['reward'])
        self.assertFalse(g.daily_schedule['orders'])


if __name__=='__main__':unittest.main()
