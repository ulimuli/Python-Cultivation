"""Exact mission histories survive cached indexes and cooperative day execution."""
import copy
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from economy import DAY
from population import ADULT,Cohort,VillagePopulation,YEAR
from naming import clan_identity
from test_hub_trade import snapshot
from test_mission_hall import hall_game


def complete_state(game):
    return dict(world=json.loads(snapshot(game.loc_sys)),teams=game.teams.to_state(),missions=game.missions.to_state())


def ledger_clone(source):
    """Rebuild runtime objects from the same persisted ledgers as save loading."""
    target,_,_ = hall_game()
    target.loc_sys.economy_time = source.loc_sys.economy_time
    for key in source.loc_sys.caravans.assignments:
        old = source.loc_sys.caravans.market(key); new = target.loc_sys.caravans.market(key)
        new.goods = copy.deepcopy(old.goods)
        new.bind_population(VillagePopulation.from_state(old.population.to_state(),old.population.identity),
                            state=old.resident_gu.to_state(),seed_stock=False)
        new.primeval_stones = old.primeval_stones; new.last_day = old.last_day
        new.production_progress = copy.deepcopy(old.production_progress)
        new.gu_progress = copy.deepcopy(old.gu_progress)
        new.storage_capacity = old.storage_capacity
    target.gu.state = copy.deepcopy(source.gu.state)
    target.loc_sys.caravans.restore(source.loc_sys.caravans.to_state())
    target.missions.restore(source.missions.to_state())
    target.teams.restore(source.teams.to_state())
    return target


class CountedDict(dict):
    """Count whole-world scans while retaining ordinary mutable dict behavior."""
    scans = 0

    def values(self):
        self.scans += 1
        return super().values()

    def items(self):
        self.scans += 1
        return super().items()


class TeamPerformanceTests(unittest.TestCase):
    def test_fifteen_day_history_matches_individual_feeding_reference(self):
        game,_,_ = hall_game(); reference,_,_ = hall_game()
        self.assertEqual(complete_state(game),complete_state(reference))
        for day in range(1,16):
            game.loc_sys.economy_time = day*DAY
            game.loc_sys.caravans.advance(day)
            reference.loc_sys.economy_time = day*DAY
            # Exercise the original owner-priority purchase loop, independently
            # of material batching, through real hall/site/hall NPC missions.
            with patch('resident_gu.ResidentGu._feed_all',return_value=False):
                reference.loc_sys.caravans.advance(day)
            self.assertEqual(complete_state(game),complete_state(reference),f'day {day}')

    def test_daily_batched_cooperative_and_restored_ledgers_are_identical(self):
        daily,_,_ = hall_game(); batched,_,_ = hall_game(); cooperative,_,_ = hall_game()
        restored = None
        for day in range(1,16):
            daily.loc_sys.economy_time = day*DAY; daily.loc_sys.caravans.advance(day)
            if day == 7: restored = ledger_clone(daily)
            elif day > 7:
                restored.loc_sys.economy_time = day*DAY; restored.loc_sys.caravans.advance(day)
        batched.loc_sys.economy_time = 15*DAY; batched.loc_sys.caravans.advance(15)
        cooperative.loc_sys.economy_time = 15*DAY
        steps = list(cooperative.loc_sys.caravans.advance_steps(15))
        self.assertGreater(len(steps),15*len(cooperative.teams.villages))
        expected = complete_state(daily)
        for game in (batched,cooperative,restored): self.assertEqual(complete_state(game),expected)

    def test_roster_reuses_healthy_feeding_days_and_refreshes_when_gu_dies(self):
        game,key,tribe = hall_game(); market = tribe['market']
        first = game.teams.roster(market,'Gu')
        market.advance(DAY)
        self.assertIs(game.teams.roster(market,'Gu'),first)
        serial = first.page(0,1)[0]['members'][0]['serial']
        primary = next(b for b in market.resident_gu.primary if b['first'] <= serial < b['first']+b['count'])
        primary['dead'] = True; primary['missed_since'] = None
        market.resident_gu._compact()
        changed = game.teams.roster(market,'Gu')
        self.assertIsNot(changed,first)
        row = changed.group(serial//5)
        self.assertNotIn(serial,[p['serial'] for p in row['members']] if row else [])

    def test_roster_does_not_cache_past_an_off_calendar_adult_birthday(self):
        game,_,_ = hall_game()
        pop = VillagePopulation('birthday',20,clan_identity(123))
        pop.cohorts = [Cohort(0,20,12-ADULT*YEAR,'Clansman','Gu guard',1)]
        pop._index(); market = SimpleNamespace(population=pop)
        first = game.teams.roster(market,'Gu')
        self.assertEqual(first.total,0)
        pop.day = 11
        self.assertIs(game.teams.roster(market,'Gu'),first)
        pop.day = 12
        self.assertEqual(game.teams.roster(market,'Gu').total,4)

    def test_standings_refresh_when_legacy_residents_gain_age_experience(self):
        game,key,tribe = hall_game()
        pop = VillagePopulation('legacy-birthday',20,clan_identity(123))
        pop.cohorts = [Cohort(0,20,12-18*YEAR,'Clansman','Gu guard',1)]
        pop._index(); tribe['market'].population = pop
        first = game.teams._standings(key,'Gu')
        self.assertEqual(first.page(0,1)[0]['score'],150)
        pop.day = 11
        self.assertIs(game.teams._standings(key,'Gu'),first)
        pop.day = 12
        changed = game.teams._standings(key,'Gu')
        self.assertIsNot(changed,first)
        self.assertEqual(changed.page(0,1)[0]['score'],151)

    def test_hall_and_busy_reads_use_local_reference_buckets(self):
        game,_,_ = hall_game(); local = game.loc_sys; network = local.caravans
        network.routes = CountedDict(network.routes); network.shipments = CountedDict(network.shipments)
        local.tiles_col = CountedDict(local.tiles_col)
        network._dispatch_hub(next(iter(network.routes.values())))
        with network.read_index_scope():
            counts = (network.routes.scans,network.shipments.scans,local.tiles_col.scans)
            for key in game.teams.villages:
                game.missions.hall.available(key)
                game.teams.busy_ids(key)
            self.assertEqual((network.routes.scans,network.shipments.scans,local.tiles_col.scans),counts)


if __name__ == '__main__': unittest.main()
