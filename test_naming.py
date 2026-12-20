import copy
import unittest
from naming import (SURNAMES,GIVEN_COUNT,PERSON_NAME_COUNT,CLAN_NAME_COUNT,
                    clan_identity,local_identities,personal_name,full_name)
from main import Game
from saves import capture,validate
from clans import ensure_clans

class NamingTests(unittest.TestCase):
    def test_capacity_and_sample_uniqueness(self):
        self.assertGreater(PERSON_NAME_COUNT,1_000_000)
        self.assertGreater(CLAN_NAME_COUNT,1_000_000)
        self.assertEqual(len(SURNAMES),len(set(SURNAMES)))
        self.assertEqual(len({personal_name(i) for i in range(10000)}),10000)
        self.assertEqual(len({clan_identity(i)['name'] for i in range(2000)}),2000)

    def test_surnames_rosters_and_generation_order(self):
        first=local_identities(42,(10,20),4)
        local_identities(42,(30,40),3)
        self.assertEqual(first,local_identities(42,(10,20),4))
        self.assertEqual(len({i['surname'] for i in first}),4)
        for identity in first:
            self.assertEqual(len({m['name'] for m in identity['members']}),5)
            for member in identity['members']:
                self.assertTrue(member['name'].startswith(identity['surname']+' '))
        self.assertEqual(full_name('Gu Yue','Fang Yuan'),'Gu Yue Fang Yuan')
        self.assertEqual(full_name('Gu Yue','Gu Yue Fang Yuan'),'Gu Yue Fang Yuan')


if __name__=='__main__': unittest.main()
