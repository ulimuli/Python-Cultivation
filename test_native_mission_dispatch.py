"""Compiled mission transitions must retain every observable finite ledger."""
import copy
from contextlib import ExitStack
import random
import unittest
from unittest.mock import patch

import economy
import market_gu
import mission_hall
import population
import teams
from economy import DAY
from test_mission_hall import hall_game


def snapshot(game):
    network=game.loc_sys.caravans
    return copy.deepcopy(dict(teams=game.teams.to_state(), hall=game.missions.hall.to_state(),
        events=sorted(game.missions.hall._local_events),network=network.to_state(),gu=game.gu.to_state(),
        markets={key: dict(goods=market.goods,stones=market.primeval_stones,
            population=market.population.to_state(),gu=market.resident_gu.to_state())
            for key in network.assignments for market in [network.market(key)]}))


@unittest.skipIf(getattr(mission_hall._native,'mission_claim',None) is None,'Optional native module missing')
class NativeMissionDispatchTests(unittest.TestCase):
    def test_full_mission_calendar_matches_reference_through_birthdays_and_feeding_deaths(self):
        native=mission_hall._native
        expected={}
        checkpoints={0,1,2,3,10,35,239,400}
        for accelerated in (False,True):
            with ExitStack() as scope:
                # Isolate mission kernels from independently optimized economy kernels.
                for module in (economy,population,market_gu): scope.enter_context(patch.object(module,'_native',None))
                for module in (teams,mission_hall): scope.enter_context(patch.object(module,'_native',native if accelerated else None))
                game,key,tribe=hall_game()
                for day in range(401):
                    if day:
                        game.loc_sys.economy_time=day*DAY
                        game.loc_sys.caravans.advance(day)
                    if day in checkpoints:
                        state=snapshot(game)
                        if accelerated: self.assertEqual(state,expected[day],f'Day {day}')
                        else: expected[day]=state

    def test_watch_reuse_remains_live_after_mutation_cooldown_and_route_edits(self):
        native=mission_hall._native
        results=[]
        for accelerated in (False,True):
            with patch.object(mission_hall,'_native',native if accelerated else None):
                game,key,tribe=hall_game(); hall=game.missions.hall
                states=[]
                first=hall.refresh(key,0)
                watch=next(o for o in first if o['kind']=='watch')
                watch['reward']=12345
                states.append(copy.deepcopy(hall.refresh(key,0)))
                hall.state(key)['cooldowns'][watch['id']]=2
                states.append(copy.deepcopy(hall.refresh(key,1)))
                tribe['market'].primeval_stones=4
                states.append(copy.deepcopy(hall.refresh(key,2)))
                tribe['market'].primeval_stones=10000
                route=game.loc_sys.caravans.local_routes(key)[0]
                route['security']=3
                states.append(copy.deepcopy(hall.refresh(key,3)))
                results.append(states)
        self.assertEqual(*results)

    def test_one_group_wraparound_and_edited_range_index_match_reference(self):
        native=mission_hall._native
        if getattr(native,'mission_dispatch',None) is None:
            self.skipTest('Batched dispatch kernel missing')
        states=[]
        for accelerated in (False,True):
            with patch.object(mission_hall,'_native',native if accelerated else None):
                game,key,tribe=hall_game()
                for kind in ('Gu','Mortal'):
                    crew=game.teams._choose(key,kind,detailed=False)
                    roster=game.teams.roster(tribe['market'],kind)
                    roster.intervals[:]=[(crew['bucket'],crew['bucket'])]
                    roster.ends[:]=[1]; roster.total=1
                    game.teams.villages[key]['gu_cursor' if kind=='Gu' else 'mortal_cursor']=0
                game.teams.tick(1)
                self.assertEqual(len(game.teams.villages[key]['tasks']),2)
                # A direct list edit must invalidate the previously packed
                # native index, just as it changes the Python bisect inputs.
                for kind in ('Gu','Mortal'):
                    roster=game.teams.roster(tribe['market'],kind)
                    old=roster.intervals[0][0]
                    roster.intervals[0]=(old+1,old+1)
                game.teams.tick(2)
                states.append(snapshot(game))
        self.assertEqual(*states)

    def test_rejected_claim_does_not_reserve_preplanned_second_crew(self):
        native=mission_hall._native
        if getattr(native,'mission_dispatch',None) is None:
            self.skipTest('Batched dispatch kernel missing')
        states=[]
        for accelerated in (False,True):
            with patch.object(mission_hall,'_native',native if accelerated else None):
                game,key,tribe=hall_game(); hall=game.missions.hall
                offer=next(o for o in hall.refresh(key,0) if o['kind']=='watch')
                offer['deadline']=0
                hall.state(key)['offers']={offer['id']:offer}
                with patch.object(hall,'refresh',return_value=[offer]):
                    game.teams.tick(1)
                self.assertFalse(game.teams.villages[key]['tasks'])
                states.append(snapshot(game))
        self.assertEqual(*states)

    def test_typed_notice_generation_matches_varying_stocks_wallets_and_ration_formatting(self):
        native=mission_hall._native
        if getattr(native,'mission_refresh',None) is None:
            self.skipTest('Typed notice kernel missing')
        games=[hall_game(),hall_game()]
        rng=random.Random(3199942)
        for day in range(40):
            purse=rng.choice((0,7,19,10000,100000000))
            ratio=rng.choice((0,.05,.15,10.05,10.15,59.9,60,89.95,90))
            stocks=[rng.randrange(0,20000) for _ in range(4)]
            values=[rng.choice((.000001,.005,.015,.025,.5,1.2,3.23)) for _ in range(4)]
            outputs=[]
            for accelerated,(game,key,tribe) in zip((False,True),games):
                market=tribe['market']; market.primeval_stones=purse
                market.population.food=int(market.population.total*ratio)
                names=list(dict.fromkeys([p[0] for p in mission_hall._REPAIR_POSTINGS]+[mission_hall._HALL_FOOD]))
                for name,amount,value in zip(names,stocks,values):
                    market.goods[name]['amount']=market.reserve(name)+amount
                    market.goods[name]['value']=value
                for route in game.loc_sys.caravans.local_routes(key):
                    route['security']=day%70; route['secured_day']=day
                with patch.object(mission_hall,'_native',native if accelerated else None):
                    outputs.append(copy.deepcopy(game.missions.hall.refresh(key,day)))
            self.assertEqual(*outputs,f'Day {day}, ration ratio {ratio}')


if __name__=='__main__': unittest.main()
