import tkinter as tk
import unittest

from naming import clan_identity
from population import VillagePopulation, YEAR
from resident_browser import COLUMNS, ResidentOrder, ResidentTable


class ResidentBrowserTests(unittest.TestCase):
    def village(self, count=600):
        return VillagePopulation('registry-test', count, clan_identity(345))

    def test_every_heading_sorts_the_complete_population_in_both_directions(self):
        population = self.village()
        # Deaths leave gaps in IDs: sorting must still include every survivor.
        population.advance(3 * YEAR)
        people = [p for offset in range(0, population.total, 200)
                  for p in population.page(offset, 200)]
        order = ResidentOrder(population)
        try:
            for column in COLUMNS:
                for descending in (False, True):
                    with self.subTest(column=column, descending=descending):
                        def key(person):
                            value = person['serial'] if column == 'id' else person[column]
                            if column == 'name':
                                value = value.casefold()
                            return value, person['serial']
                        expected = sorted(people, key=key, reverse=descending)
                        order.configure(column, descending)
                        actual = [p for offset in range(0, population.total, 37)
                                  for p in order.page(offset, 37)]
                        self.assertEqual(actual, expected)
                        self.assertEqual(len({p['id'] for p in actual}), population.total)
                        self.assertEqual(order.page(population.total), [])
        finally:
            order.close()

    def test_billions_sort_shared_fields_without_expanding_residents(self):
        population = self.village(2_000_000_000)
        order = ResidentOrder(population)
        try:
            for column in ('id', 'age', 'gender', 'status', 'rank', 'job'):
                order.configure(column, True)
                self.assertLessEqual(len(order.spans), len(population.cohorts) * 2)
                self.assertIsNone(order.name_rows)
                self.assertIsNone(order.name_index)
                self.assertEqual(len(order.page(population.total - 50)), 50)
            order.configure('id')
            self.assertEqual(order.page(population.total - 1)[0]['serial'], population.next_id - 1)
        finally:
            order.close()

    def test_name_cache_invalidates_after_person_changes_and_aging(self):
        population = self.village()
        order = ResidentOrder(population)
        try:
            order.configure('name')
            serial = next(c.first for c in population.cohorts if c.job == 'Farmer' and c.status == 'Clansman')
            population.change_resident(serial, job='Merchant')
            rows = [p for offset in range(0, population.total, 200) for p in order.page(offset, 200)]
            self.assertEqual(next(p for p in rows if p['serial'] == serial)['job'], 'Merchant')
            population.advance(2 * YEAR)
            rows = [p for offset in range(0, population.total, 200) for p in order.page(offset, 200)]
            self.assertEqual(len(rows), population.total)
            self.assertEqual(rows, sorted(rows, key=lambda p: (p['name'].casefold(), p['serial'])))
        finally:
            order.close()

    def test_large_name_sort_is_global_and_disk_worker_cleans_up(self):
        population = self.village(50_010)
        # A pinned name must use the same ordering as a generated name.
        population.named['0'] = 'ZZZZ Last Name'
        order = ResidentOrder(population)
        order.configure('name')
        index = order.name_index
        try:
            self.assertTrue(index.ready.wait(30), 'name index did not finish')
            self.assertIsNone(index.error)
            self.assertEqual(index.progress, population.total)
            expected = sorted((population.resident(i)['name'].casefold(), i)
                              for i in range(population.total))
            for descending in (False, True):
                order.configure('name', descending)
                serials = [i for _, i in (list(reversed(expected)) if descending else expected)]
                for offset in (0, 25_000, population.total - 50):
                    self.assertEqual([p['serial'] for p in order.page(offset)], serials[offset:offset+50])
        finally:
            order.close()
            index.thread.join(5)
        self.assertFalse(index.thread.is_alive())
        self.assertIsNone(index.connection)

    def test_switching_columns_cancels_huge_name_index(self):
        order = ResidentOrder(self.village(2_000_000_000))
        order.configure('name')
        index = order.name_index
        order.configure('age')
        index.thread.join(5)
        self.assertFalse(index.thread.is_alive())
        self.assertIsNone(order.name_index)
        self.assertEqual(len(order.page()), 50)

    def test_real_heading_commands_and_last_row_in_embedded_table(self):
        root = tk.Tk()
        root.withdraw()
        population = self.village(6000)
        selected = []
        table = ResidentTable(root, population, selected.append)
        table.pack(fill='both', expand=True)
        try:
            root.update()
            root.tk.call(table.tree.heading('age', 'command'))
            self.assertEqual(table.order.sort, ('age', False))
            root.tk.call(table.tree.heading('age', 'command'))
            self.assertEqual(table.order.sort, ('age', True))
            root.tk.call(table.tree.heading('id', 'command'))
            table.scroll_to('moveto', '1.0')
            rows = table.tree.get_children()
            self.assertEqual(int(rows[-1]), population.next_id - 1)
            self.assertLessEqual(len(rows), 200)
            table.tree.focus(rows[-1])
            table.tree.selection_set(rows[-1])
            table.selected()
            self.assertEqual(selected[-1], population.resident(population.next_id - 1))
            table.jump.set('2,500')
            table.jump_to_row()
            self.assertEqual(int(table.tree.get_children()[0]), 2499)
            self.assertEqual(len(root.winfo_children()), 1)
        finally:
            root.destroy()


if __name__ == '__main__':
    unittest.main()
