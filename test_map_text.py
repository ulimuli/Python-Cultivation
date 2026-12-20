"""Real Tk contracts for small updates to the colored letter map."""
import tkinter as tk
import unittest

from map_text import draw_cells, patch_cells


class MapTextTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.text = tk.Text(self.root, wrap='none', font=('Courier New', 12))
        self.text.pack()
        self.cells = [[(glyph, '#00aa00', (row, column))
                       for column, glyph in enumerate('012345')]
                      for row in range(3)]
        draw_cells(self.text, self.cells)

    def tearDown(self):
        self.root.destroy()

    def test_changed_glyph_and_color_preserve_shared_background_overlays(self):
        text = self.text
        text.tag_configure('selected', background='#224466', underline=True)
        text.tag_configure('trade_route', background='#223344')
        text.tag_configure('other_background', background='#445566')
        for tag in ('selected', 'trade_route', 'other_background'):
            text.tag_add(tag, '2.1', '2.5')
        before_ranges = {tag: tuple(map(str, text.tag_ranges(tag)))
                         for tag in ('selected', 'trade_route', 'other_background')}
        before_end = text.index('end')
        changed = patch_cells(text, [(1, 2, ('>', '#ff00ff', (124, 567)))])
        self.assertEqual(changed, 1)
        self.assertEqual(text.get('1.0', 'end-1c'), '012345\n01>345\n012345')
        self.assertEqual(text.index('end'), before_end)
        self.assertEqual(text.cget('state'), 'disabled')
        tags = set(text.tag_names('2.2'))
        self.assertNotIn('map_color_#00aa00', tags)
        self.assertIn('map_color_#ff00ff', tags)
        self.assertEqual(text.tag_cget('map_color_#ff00ff', 'foreground'), '#ff00ff')
        for tag, ranges in before_ranges.items():
            self.assertIn(tag, tags)
            self.assertEqual(tuple(map(str, text.tag_ranges(tag))), ranges)

    def test_legacy_foregrounds_are_removed_and_selection_foreground_is_preserved(self):
        text = self.text
        text.tag_configure('old_terrain', foreground='#ff0000')
        text.tag_configure('selected', foreground='#ffffff', background='#000000')
        text.tag_add('old_terrain', '1.0', '1.4')
        text.tag_add('selected', '1.1', '1.3')
        patch_cells(text, [(0, 1, ('*', '#ffff00', (0, 1)))])
        self.assertNotIn('old_terrain', text.tag_names('1.1'))
        self.assertNotIn('map_color_#00aa00', text.tag_names('1.1'))
        self.assertIn('selected', text.tag_names('1.1'))
        self.assertIn('old_terrain', text.tag_names('1.0'))
        self.assertIn('old_terrain', text.tag_names('1.2'))

    def test_repeated_or_empty_changes_do_not_mutate_text_and_normal_state_stays_normal(self):
        text = self.text
        self.assertEqual(patch_cells(text, []), 0)
        self.assertEqual(patch_cells(text, [(0, 0, self.cells[0][0])]), 0)
        text.config(state='normal')
        text.edit_modified(False)
        self.assertEqual(patch_cells(text, [(0, 0, self.cells[0][0])]), 0)
        self.assertFalse(text.edit_modified())
        self.assertEqual(patch_cells(text, [(0, 0, ('>', '#ffaaff', (0, 0))),
                                          (0, 0, ('*', '#ffff00', (0, 0)))]), 1)
        self.assertEqual(text.get('1.0'), '*')
        self.assertEqual(text.cget('state'), 'normal')

    def test_invalid_cells_cannot_resize_content_and_validation_is_atomic(self):
        text = self.text
        original = text.get('1.0', 'end-1c')
        for change in ((0, 6, ('x', '#ffffff', (0, 0))),
                       (3, 0, ('x', '#ffffff', (0, 0))),
                       (-1, 0, ('x', '#ffffff', (0, 0))),
                       (0, 0, ('\n', '#ffffff', (0, 0)))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                patch_cells(text, [(0, 1, ('*', '#ffff00', (0, 1))), change])
            self.assertEqual(text.get('1.0', 'end-1c'), original)
            self.assertEqual(text.cget('state'), 'disabled')


if __name__ == '__main__':
    unittest.main()
