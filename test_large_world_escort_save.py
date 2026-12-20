"""Long funded caravan journeys remain valid in large-world saves."""
import copy
import unittest

from economy import DAY
from saves import capture, validate, SaveError
from test_chunk_saves import headless_game


class LargeEscortSaveTests(unittest.TestCase):
    def test_valid_large_escort_payment_and_invalid_bounds(self):
        game = headless_game()
        game.loc_sys.economy_time = DAY
        game.loc_sys.caravans.advance(1)
        data = capture(game)
        shipment = next(iter(data['caravans']['shipments'].values()))
        self.assertTrue(shipment['circuit'])
        shipment['escort_pay'], shipment['fee'] = 11004, 22008
        self.assertEqual(validate(data), data)
        for invalid in (-1, 10**30+1, 11004.5):
            changed = copy.deepcopy(data)
            changed['caravans']['shipments'][shipment['id']]['escort_pay'] = invalid
            with self.assertRaises(SaveError):
                validate(changed)


if __name__ == '__main__':
    unittest.main()
