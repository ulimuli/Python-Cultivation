import unittest

from audit_gu import records
from benchmark_mortal_combat import contests, patrols
from gu_catalogue import catalogue


class MortalBalance(unittest.TestCase):
    def test_catalogue_and_upgrades(self):
        rows = list(records())
        expected = {(i,r) for i,w in catalogue()['worms'].items() for r in range(w['rank'],6)}
        self.assertEqual({(r['id'],r['rank']) for r in rows},expected)
        for row in rows:
            self.assertTrue(row['effect'] and row['food'])
            self.assertGreater(row['hours'],0)
            self.assertEqual(bool(row['upgrade_stones']),row['rank']<5)

    def test_spar_and_patrol_balance(self):
        results = dict(contests(100))
        self.assertGreater(results['high gap'].get('win',0),65)
        self.assertGreater(results['exhaustion'].get('loss',0),85)
        self.assertGreater(results['old Gu'].get('loss',0),85)
        for name in ('equal','high equal'):
            self.assertTrue(25<=results[name]['win']<=75)
        strengths = {(rank,n):wins for rank,n,wins,_ in patrols()}
        self.assertGreater(strengths[1,5],strengths[1,1])
