"""Drawers resolve real residents and existing contracts without creating work."""
import copy
import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace
import unittest

from clans import clan_key
from naming import clan_identity
from population import VillagePopulation
from village_layout import VillageLayout
from village_life import VillageLife
from village_location_panels import VillageLocationPanels
from village_missions import resolve_site


class DrawerFixture(VillageLocationPanels):
    def __init__(self, root):
        self.root = root
        self.acf = ttk.LabelFrame(root)
        self.acf.pack(fill='both', expand=True)
        self.logger = tk.Text(root, height=2)
        self.population = VillagePopulation('drawer people', 40, clan_identity(743))
        self.tribe = {'name': 'Test clan', 'market': SimpleNamespace(population=self.population, coins=100)}
        self.layout = VillageLayout(self.population.seed, self.population.next_id,
                                   residency=tuple((c.first, c.first+c.count, c.status)
                                                   for c in self.population.cohorts))
        self.life = VillageLife(self.population, self.layout)
        self.scene = SimpleNamespace(layout=self.layout, life=self.life)
        self.cur_col = self.tribe['name']
        self.cur_plc = 'Mission Board'
        self.place_coord = (0, 0)
        self.economy_time = 0
        self.ttt = 0
        key = clan_key(self.place_coord, self.cur_col)
        self.offer = dict(id='actual-funded-notice', clan=key, title='Inspect the western trail',
                          kind='patrol', reward=12, merit=5, rank=1, member=True,
                          issuer=self.population.resident(0)['id'], role='Guard captain',
                          deadline=86400, hours=8, reason='An existing route needs a patrol.')
        self.accepted = []
        self.focused = []
        self.found = []
        self.refreshed = 0
        self.caravans = SimpleNamespace(shipments={})
        self.game = SimpleNamespace(clans={}, teams=SimpleNamespace(villages={}))
        self.game.missions = SimpleNamespace(active=None,
                                             hall=SimpleNamespace(villages={key: {'offers': {self.offer['id']: self.offer}}}),
                                             accept=self.accept)
        self.village_view = SimpleNamespace(refresh=self.refresh, select_resident=self.select_resident)
        self.hidden = False

    def activity_panel(self, title):
        self.acf.destroy()
        self.acf = ttk.LabelFrame(self.root, text=title)
        self.acf.pack(fill='both', expand=True)

    def selected_clan(self): return self.tribe
    def village_scene(self, tribe): return self.scene
    def village_clock(self): return 9*3600
    def focus_local_mission(self, ident): self.focused.append(ident)
    def choose_mission_destination(self, ident): self.focused.append(('travel', ident))
    def return_to_mission_hall(self): self.focused.append(('hall',))
    def carry_out_local_mission(self, ident): self.focused.append(('complete', ident))
    def hide_location_services(self): self.hidden = True
    def refresh(self): self.refreshed += 1
    def select_resident(self, serial): self.found.append(serial); return True

    def accept(self, ident):
        self.accepted.append(ident)
        self.game.missions.active = dict(self.offer)
        return 'Contract accepted.'


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


class VillageLocationPanelTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.local = DrawerFixture(self.root)

    def tearDown(self):
        self.root.destroy()

    def text(self):
        return next(w for w in descendants(self.local.acf) if isinstance(w, tk.Text)).get('1.0', 'end')

    def button(self, label):
        return next(w for w in descendants(self.local.acf)
                    if isinstance(w, ttk.Button) and w.cget('text') == label)

    def test_contract_inspection_is_read_only_and_accept_delegates_existing_id(self):
        before = copy.deepcopy(self.local.population.to_state())
        offer = copy.deepcopy(self.local.offer)
        self.local.show_local_mission(self.local.offer['id'])
        text = self.text()
        self.assertIn(self.local.population.resident(0)['name'], text)
        self.assertIn('12 primeval stones', text)
        self.assertIn('Available', text)
        self.assertEqual(before, self.local.population.to_state())
        self.assertEqual(offer, self.local.offer)
        self.assertEqual(self.local.accepted, [])
        self.button('Accept contract').invoke()
        self.assertEqual(self.local.accepted, [self.local.offer['id']])
        self.assertIn('Your contract', self.text())
        self.assertEqual(self.local.refreshed, 1)
        self.button('Carry out contract').invoke()
        self.assertEqual(self.local.focused, [('complete', self.local.offer['id'])])

    def test_stale_contract_cannot_be_accepted_and_mission_list_maps_real_id(self):
        self.local.show_local_missions()
        self.button('Show on map').invoke()
        self.assertEqual(self.local.focused, [self.local.offer['id']])
        self.local.game.missions.hall.villages.clear()
        self.local._local_mission_action(self.local.offer['id'], 'accept')
        self.assertEqual(self.local.accepted, [])
        self.assertIn('closed, expired, or been claimed', self.text())

    def test_ordinary_trail_has_a_return_action_without_a_contract(self):
        from village_missions import place_for_site
        self.local.show_local_mission(place_for_site('trail',(25,200),'trail','Forest'))
        self.assertIn('Forest',self.text())
        self.button('Return to village').invoke()
        self.assertEqual(self.local.focused,[('hall',)])

    def test_closed_site_navigation_preserves_its_encoded_physical_address(self):
        site = resolve_site(self.local, self.local.tribe, self.local.layout, self.local.offer['id'])
        self.local.game.missions.hall.villages.clear()
        self.local.show_local_mission(site.place_key)
        self.assertIn('Former mission site', self.text())
        self.button('Travel to site').invoke()
        self.button('Show on map').invoke()
        self.assertEqual(self.local.focused, [('travel', site.place_key), site.place_key])
        self.assertEqual(self.local.accepted, [])


if __name__ == '__main__':
    unittest.main()
