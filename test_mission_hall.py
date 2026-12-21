"""Shared contracts must conserve rewards, reserve people, and consume real goods."""
import copy
from types import SimpleNamespace
import unittest

from currency import money
from economy import DAY, resource
from missions import ClanMissions
from test_group_management import group_game


def hall_game():
    game,key,tribe = group_game()
    game.missions = ClanMissions(game)
    game.missions.here = lambda:(key,tribe)
    game.refresh_stats = lambda:None
    game.user_items = []; game.loc_sys.primeval_stones = 0
    game.loc_sys.user_coins = 0
    game.loc_sys.active_market = lambda:tribe['market']
    game.loc_sys.cur_col,game.loc_sys.cur_plc = tribe['name'],'Mission Board'
    game.loc_sys.place_coord = tuple(map(int,key.partition(':')[0].split(',')))
    game.loc_sys.ttt = 0
    return game,key,tribe


def resident_funds(pop):
    return money(pop.household_stones+sum(r['wallet'] for r in pop.cultivators.values()))


def funds(game):
    local = game.loc_sys
    return money(sum(m.primeval_stones+resident_funds(m.population)
                     for m in map(local.caravans.market,local.caravans.assignments))
                 +sum(s['fee']+s['purse'] for s in local.caravans.shipments.values())
                 +sum(t['escrow'] for v in game.teams.villages.values() for t in v['tasks'].values())
                 +(game.missions.active or {}).get('escrow',0)+local.primeval_stones)


class MissionHallTests(unittest.TestCase):
    def test_dozen_shared_offers_have_real_issuers_and_claims_reserve_payment(self):
        game,key,tribe = hall_game(); hall = game.missions.hall
        initial = hall.available(key)
        self.assertGreaterEqual(len(initial),24)
        self.assertIn('watch',{o['kind'] for o in initial})
        self.assertIn('repair',{o['kind'] for o in initial})
        offered = {o['id'] for o in initial}; before = funds(game)
        game.teams.tick(1)
        tasks = game.teams.villages[key]['tasks']
        self.assertEqual(len(tasks),4)
        self.assertEqual({t['kind'] for t in tasks.values()},{'Gu','Mortal'})
        available = {o['id'] for o in hall.available(key)}
        for task in tasks.values():
            self.assertIn(task['offer']['id'],offered)
            self.assertNotIn(task['offer']['id'],available)
            self.assertEqual(task['escrow'],task['offer']['reward'])
            self.assertEqual(set(task['roles']),{str(s) for s in task['members']})
        self.assertEqual(before,funds(game))

    def test_npc_completions_pay_reserved_stones_and_improve_real_route_security(self):
        game,key,tribe = hall_game(); network = game.loc_sys.caravans
        route = next(r for r in network.routes.values() if key in (r['a'],r['b']))
        route['security'] = 15
        before = funds(game)
        game.teams.tick(1); network.day = 2; game.loc_sys.economy_time = 2*DAY
        game.teams.tick(2)
        history = game.teams.villages[key]['history']
        self.assertTrue(any(r['result'] == 'Completed' and r['paid'] > 0 for r in history))
        self.assertGreater(route['security'],15)
        self.assertEqual(before,funds(game))
        self.assertTrue(game.teams.villages[key]['standings'])

    def test_player_claim_cannot_also_be_taken_by_npc_group(self):
        game,key,tribe = hall_game(); game.teams.create('Reed group')
        for person in [p for p in game.teams.candidates(key) if p['available']][:4]:
            game.teams.recruit(person['serial'])
        offer = next(o for o in game.missions.board() if o['kind'] == 'watch')
        before = funds(game)
        self.assertIn('accepted',game.missions.accept(offer['id']))
        game.teams.tick(1)
        self.assertFalse(any(t['offer']['id'] == offer['id'] for t in game.teams.villages[key]['tasks'].values()))
        self.assertNotIn(offer['id'],[o['id'] for o in game.missions.board()])
        self.assertEqual(before,funds(game))
        self.assertIn('abandoned',game.missions.abandon())
        self.assertEqual(before,funds(game))

    def test_failed_group_returns_materials_and_reserved_reward(self):
        game,key,tribe = hall_game(); hall = game.missions.hall; market = tribe['market']
        offer = next(o for o in hall.available(key) if o['kind'] == 'repair')
        group = game.teams._choose(key,'Mortal')
        before_money = funds(game); stocks = {n:market.goods[n]['amount'] for n in offer['materials']}
        self.assertTrue(hall._claim(key,offer,group,1))
        task_id,task = next(iter(game.teams.villages[key]['tasks'].items()))
        for name,count in task['materials'].items(): self.assertEqual(market.goods[name]['amount'],stocks[name]-count)
        with unittest.mock.patch('mission_hall.eligible',return_value=False):
            hall._finish(key,task_id,task,2)
        self.assertEqual(before_money,funds(game))
        for name in stocks: self.assertEqual(market.goods[name]['amount'],stocks[name])
        self.assertEqual(game.teams.villages[key]['history'][-1]['result'],'Failed')

    def test_escort_moves_wage_out_of_freight_and_pays_it_once(self):
        game,key,tribe = hall_game(); hall = game.missions.hall; network = game.loc_sys.caravans
        route = next(iter(network.routes.values())); home = route['hub']
        network._dispatch_hub(route); shipment = next(iter(network.shipments.values()))
        offer = next(o for o in hall.available(home) if o['kind'] == 'escort')
        pop = network.market(home).population
        group = next(row for row in game.teams.rows(home,limit=100) if len(row['members']) >= 3 and row['rank'] >= 2
                     and shipment['leader'] not in [p['serial'] for p in row['members']])
        before = funds(game); fee = shipment['fee']
        self.assertTrue(hall._claim(home,offer,group,0))
        self.assertEqual(shipment['fee'],fee-offer['reward']); self.assertEqual(before,funds(game))
        network._trade_stop(shipment)
        ident,task = next(iter(game.teams.villages[home]['tasks'].items()))
        hall._finish(home,ident,task,route['days']+1)
        self.assertEqual(before,funds(game)); self.assertNotIn('npc_team',shipment)
        self.assertEqual(game.teams.villages[home]['history'][-1]['paid'],offer['reward'])

    def test_failed_escort_restores_wage_to_convoy_and_can_only_reserve_it_once(self):
        game,key,tribe = hall_game(); hall = game.missions.hall; network = game.loc_sys.caravans
        route = next(iter(network.routes.values())); home = route['hub']
        network._dispatch_hub(route); shipment = next(iter(network.shipments.values()))
        offer = next(o for o in hall.available(home) if o['kind'] == 'escort')
        group = next(row for row in game.teams.rows(home,limit=100) if len(row['members']) >= 3 and row['rank'] >= 2
                     and shipment['leader'] not in [p['serial'] for p in row['members']])
        before = funds(game); fee = shipment['fee']
        for attempt in range(3):
            self.assertTrue(hall._claim(home,offer,group,attempt))
            ident,task = next(iter(game.teams.villages[home]['tasks'].items()))
            with unittest.mock.patch('mission_hall.eligible',return_value=False): hall._finish(home,ident,task,attempt+1)
            self.assertEqual(shipment['fee'],fee); self.assertEqual(before,funds(game))
        shipment['fee'] = offer['reward']-1
        self.assertFalse(hall._claim(home,offer,group,4))

    def test_mortal_ration_delivery_moves_existing_stock_into_granary(self):
        game,key,tribe = hall_game(); hall = game.missions.hall; market = tribe['market']
        name = resource('Food path')['item']; market.population.food = market.population.total*10
        market.goods[name]['amount'] = max(50000,market.reserve(name)+10000)
        before_food = market.population.food+market.goods[name]['amount']; before_money = funds(game)
        offer = next(o for o in hall.available(key) if o['kind'] == 'provisions')
        group = game.teams._choose(key,'Mortal'); self.assertEqual(group['rank'],0)
        self.assertTrue(hall._claim(key,offer,group,1))
        ident,task = next(iter(game.teams.villages[key]['tasks'].items()))
        self.assertEqual(before_food,market.population.food+market.goods[name]['amount']+task['cargo'])
        hall._finish(key,ident,task,2)
        self.assertEqual(before_food,market.population.food+market.goods[name]['amount'])
        self.assertEqual(before_money,funds(game))

    def test_npc_escort_reduces_actual_encounter_losses(self):
        game,key,tribe = hall_game(); network = game.loc_sys.caravans
        route = next(iter(network.routes.values())); network._dispatch_hub(route)
        shipment = next(iter(network.shipments.values()))
        control = copy.deepcopy(shipment); shipment['npc_team'] = 'Gu:0'; shipment['group_bonus'] = 5
        with unittest.mock.patch.object(network,'danger',return_value=45), unittest.mock.patch('caravans.stable_number',return_value=26):
            network._depart(control); network._depart(shipment)
        self.assertGreater(control['lost'],0); self.assertEqual(shipment['lost'],0)

    def test_old_dead_teammate_migration_keeps_vacant_role_and_stale_notices_expire(self):
        game,key,tribe = hall_game(); game.teams.create('Reed group')
        for person in [p for p in game.teams.candidates(key) if p['available']][:4]: game.teams.recruit(person['serial'])
        saved = game.teams.to_state(); saved['version'] = 1
        saved['player'] = {field:saved['player'][field] for field in ('clan','name','members','completed','cohesion')}
        pop = tribe['market'].population; missing = saved['player']['members'][-1]; resident = pop.resident
        with unittest.mock.patch.object(pop,'resident',side_effect=lambda serial:None if serial == missing else resident(serial)):
            game.teams.restore(saved)
            self.assertFalse(game.teams.ready(key)[0])
        roles = game.teams.player['roles']
        self.assertEqual(set(roles),{str(s) for s in saved['player']['members']})
        self.assertNotIn(game.teams.player['player_role'],roles.values())
        hall = game.missions.hall; offer = hall.available(key)[0]
        ghost = dict(offer,id=key+'|hall|retired-notice')
        hall.state(key)['offers'][ghost['id']] = ghost
        self.assertNotIn(ghost['id'],[o['id'] for o in hall.available(key)])

    def test_hall_save_roundtrip_and_bounded_notices(self):
        game,key,tribe = hall_game(); hall = game.missions.hall
        game.teams.tick(1); before = game.missions.to_state()
        clone = ClanMissions(game); clone.restore(before)
        self.assertEqual(clone.to_state(),before)
        for day in range(2,50):
            game.loc_sys.caravans.day = day
            game.loc_sys.economy_time = day*DAY
            game.teams.tick(day)
        self.assertLessEqual(len(hall.state(key)['offers']),100)
        self.assertLessEqual(len(hall.state(key)['cooldowns']),100)
        members = [s for t in game.teams.villages[key]['tasks'].values() for s in t['members']]
        self.assertEqual(len(members),len(set(members)))

    def test_player_roles_policy_work_time_and_reward_are_applied_once(self):
        game,key,tribe = hall_game(); game.teams.create('Reed group')
        for person in [p for p in game.teams.candidates(key) if p['available']][:4]: game.teams.recruit(person['serial'])
        game.teams.set_policy('Cautious')
        offer = next(o for o in game.missions.board() if o['kind'] == 'watch')
        before = funds(game); household = resident_funds(tribe['market'].population)
        self.assertIn('accepted',game.missions.accept(offer['id']))
        from village_missions import place_for_site
        game.loc_sys.cur_plc=place_for_site(offer['id'],game.missions.required_site(),offer['kind'],offer['title'])
        def occupy(_game,seconds,**kwargs): game.loc_sys.economy_time += seconds
        with unittest.mock.patch('missions.occupied_time',side_effect=occupy) as work:
            self.assertIn('completed',game.missions.complete())
        self.assertEqual(work.call_args.args[1],offer['hours']*3600*1.25)
        self.assertTrue(game.missions.active['work_done'])
        self.assertEqual(game.teams.player['completed'],0)
        self.assertEqual(game.loc_sys.primeval_stones,0)
        self.assertEqual(resident_funds(tribe['market'].population),household)
        game.loc_sys.cur_plc='Mission Board'
        self.assertIn('completed',game.missions.report())
        self.assertEqual(game.teams.player['completed'],1)
        self.assertEqual(game.teams.villages[key]['standings']['Player']['completed'],1)
        self.assertEqual(resident_funds(tribe['market'].population)-household,offer['reward']-game.loc_sys.primeval_stones)
        self.assertEqual(before,funds(game))


class HallSaveIntegrationTests(unittest.TestCase):
    def setUp(self):
        from test_worldplay import compact_startup
        compact_startup(self)

    def test_active_discovery_and_large_stock_survive_load_without_duplicate_gu(self):
        from main import Game
        from clans import ensure_clans
        from saves import capture,validate,SaveError
        from test_gu_supply import native_id
        from unittest.mock import patch
        game = Game(); other = None
        game.window(False); game.root.withdraw()
        try:
            tribe = game.loc_sys.ensure_collections(game.cur_loc)[0]
            game.loc_sys.cur_col = tribe['name']; game.loc_sys.cur_plc = 'Mission Board'
            key,tribe = game.missions.here()
            state = ensure_clans(game); state['member'] = key
            state['records'][key].update(rank=1,relation=30)
            game.rea = 5; game.teams.create('Search group')
            for person in [p for p in game.teams.candidates(key) if p['available']][:4]: game.teams.recruit(person['serial'])
            ident = native_id(tribe['market'].specialty)
            record = game.gu.state['markets'][key]; record['wild'][ident] = 1; record['stock'][ident] = 1000
            offer = next(o for o in game.missions.board() if o['kind'] == 'discovery')
            self.assertIn('accepted',game.missions.accept(offer['id']))
            data = validate(capture(game))
            bad = copy.deepcopy(data); bad['gu']['markets'][key]['wild'][ident] = -1
            with self.assertRaises(SaveError): validate(bad)
            other = Game(); other.window(False,snapshot=data); other.root.withdraw()
            for active in (game,other):
                from village_missions import place_for_site
                contract=active.missions.active
                active.loc_sys.cur_plc=place_for_site(contract['id'],active.missions.required_site(),contract['kind'],contract['title'])
                with patch.object(active.gu,'activate_combat',return_value=(True,'',100)):
                    self.assertIn('completed',active.missions.complete())
                active.loc_sys.cur_plc='Mission Board'
                self.assertIn('completed',active.missions.report())
                self.assertEqual(len(active.gu.state['worms']),1)
                self.assertEqual(active.gu.state['worms']['0']['definition'],ident)
            a,b = validate(capture(game)),validate(capture(other))
            for field in ('missions','teams','tribes','caravans','gu','local','player'): self.assertEqual(a[field],b[field],field)
        finally:
            game.root.destroy()
            if other: other.root.destroy()

    def test_group_and_claimed_shared_board_survive_save_with_strict_validation(self):
        from main import Game
        from clans import ensure_clans
        from saves import capture,validate,SaveError
        game = Game(); other = None
        game.window(False); game.root.withdraw()
        try:
            tribe = game.loc_sys.ensure_collections(game.cur_loc)[0]
            game.loc_sys.cur_col = tribe['name']; game.loc_sys.cur_plc = 'Mission Board'
            key,tribe = game.missions.here()
            state = ensure_clans(game); state['member'] = key
            state['records'][key].update(rank=1,relation=30)
            self.assertTrue(game.teams.enabled)
            self.assertEqual(set(game.teams.villages),set(game.loc_sys.caravans.assignments))
            game.rea = 5
            self.assertIn('registered',game.teams.create('Reed group'))
            # An unfinished owned roster is valid to save, but cannot take duty.
            validate(capture(game))
            for person in [p for p in game.teams.candidates(key) if p['available']][:4]: game.teams.recruit(person['serial'])
            offer = next(o for o in game.missions.board() if o['kind'] == 'watch')
            self.assertIn('accepted',game.missions.accept(offer['id']))
            data = validate(capture(game))
            bad = copy.deepcopy(data)
            bad['missions']['hall']['villages'][key]['offers'][offer['id']] = offer
            with self.assertRaises(SaveError): validate(bad)
            bad = copy.deepcopy(data); bad['teams']['player']['roles'][str(game.teams.player['members'][0])] = 'emperor'
            with self.assertRaises(SaveError): validate(bad)
            other = Game(); other.window(False,snapshot=data); other.root.withdraw()
            for active in (game,other):
                from village_missions import place_for_site
                contract=active.missions.active
                active.loc_sys.cur_plc=place_for_site(contract['id'],active.missions.required_site(),contract['kind'],contract['title'])
                self.assertIn('completed',active.missions.complete())
                active.loc_sys.cur_plc='Mission Board'
                self.assertIn('completed',active.missions.report())
            a,b = validate(capture(game)),validate(capture(other))
            for field in ('missions','teams','tribes','caravans','gu','local','player'): self.assertEqual(a[field],b[field],field)
        finally:
            game.root.destroy()
            if other: other.root.destroy()


if __name__ == '__main__': unittest.main()
