"""Shop deadlines follow every live stock, feeding and calendar edit."""
import copy
import random
import unittest

from economy import DAY
import market_gu
import test_calendar_gu_shops as fixtures


def daily_deadline(network, record, after):
    end = min(record['next_emergence'],record['next_provision'])
    if end <= after:
        return after+1
    active = [(ident,definition,name) for ident,definition,name in market_gu.entries(network)
              if record['stock'][ident] or record['hungry_since'][ident] is not None]
    for day in range(after+1,end+1):
        need = {}
        for ident,definition,name in active:
            feeding=definition['feeding'];interval=int(feeding['interval_hours']*3600)
            clock=record['feeding_clock'][ident];hungry=record['hungry_since'][ident]
            if hungry is not None:
                decision=min(clock+interval,hungry+int(feeding['grace_hours']*3600))
                if day*DAY >= decision:
                    return day
            count=record['stock'][ident]
            if count:
                need[name]=need.get(name,0)+count*max(0,(day*DAY-clock)//interval)
        if any(amount > record['pantry'].get(name,0) for name,amount in need.items()):
            return day
    return end


class CalendarShopDeadlineTests(unittest.TestCase):
    def test_integer_deadlines_match_daily_checks_for_mixed_feeding_schedules(self):
        game,key,tribe,record,_,_=fixtures.CalendarGuShopTests().funded()
        rng=random.Random(718)
        entries=market_gu.entries(game.gu)
        names={name for _,_,name in entries}
        for trial in range(200):
            after=rng.randrange(15)
            record['stock'].update(dict.fromkeys(record['stock'],0))
            record['hungry_since'].update(dict.fromkeys(record['hungry_since'],None))
            record['last_day']=after;record['feeding_clock'].now=after*DAY
            record['next_emergence']=after+rng.randrange(1,16)
            record['next_provision']=after+rng.randrange(1,8)
            record['pantry']={name:rng.randrange(200) for name in names}
            for ident,_,_ in rng.sample(entries,rng.randrange(1,30)):
                record['stock'][ident]=rng.randrange(21)
                record['feeding_clock'][ident]=rng.randrange((after+2)*DAY)
                record['hungry_since'][ident]=None if rng.randrange(4) else rng.randrange((after+1)*DAY)
            before=copy.deepcopy(record)
            self.assertEqual(market_gu.calendar_next_event(game.gu,key,tribe,after),
                             daily_deadline(game.gu,record,after),trial)
            self.assertEqual(copy.deepcopy(record),before)

    def test_repeated_queries_observe_edits_to_every_deadline_input(self):
        for field in ('stock','pantry','clock','hunger','interval','grace','emergence','provision','date'):
            with self.subTest(field=field):
                game,key,tribe,record,ident,name=fixtures.CalendarGuShopTests().funded()
                feeding=game.gu.data['worms'][ident]['feeding']
                previous=dict(feeding)
                try:
                    after=0
                    if field=='grace':
                        record['hungry_since'][ident]=0
                        record['feeding_clock'][ident]=100*DAY
                    initial=daily_deadline(game.gu,record,after)
                    self.assertEqual(market_gu.calendar_next_event(game.gu,key,tribe,after),initial)
                    if field=='stock':record['stock'][ident]=100000
                    elif field=='pantry':record['pantry'][name]=0
                    elif field=='clock':record['feeding_clock'][ident]=-100*DAY
                    elif field=='hunger':record['hungry_since'][ident]=0
                    elif field=='interval':feeding['interval_hours']=1
                    elif field=='grace':feeding['grace_hours']=1
                    elif field=='emergence':record['next_emergence']=1
                    elif field=='provision':record['next_provision']=1
                    elif field=='date':after=10
                    expected=daily_deadline(game.gu,record,after)
                    self.assertNotEqual(expected,initial)
                    self.assertEqual(market_gu.calendar_next_event(game.gu,key,tribe,after),expected)
                finally:
                    feeding.clear();feeding.update(previous)


if __name__=='__main__':
    unittest.main()
