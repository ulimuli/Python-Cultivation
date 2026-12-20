import tkinter as tk
import unittest
from types import SimpleNamespace

from map_zoom import attach_zoom


class MapZoomTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.geometry('520x330+20+20')
        self.text = tk.Text(self.root, wrap='none', borderwidth=0,
                            highlightthickness=0, padx=0, pady=0)
        self.text.pack(fill='both', expand=True)
        self.content = '\n'.join('0123456789'*30 for _ in range(180))
        self.text.insert('1.0', self.content)
        self.text.tag_add('river', '12.9', '12.14')
        self.text.tag_configure('river', foreground='#6699ff')
        self.text.configure(state='disabled')
        self.changes = []
        self.zoom = attach_zoom(self.text, callback=self.changes.append)
        self.root.update()

    def tearDown(self):
        self.root.destroy()

    def event(self, delta=120, num=None, x=170, y=120):
        return SimpleNamespace(delta=delta, num=num, x=x, y=y)

    def test_zoom_preserves_letters_tags_disabled_state_and_pointer_tile(self):
        self.text.yview_moveto(.4)
        self.text.xview_moveto(.25)
        self.root.update()
        before = self.text.index('@170,120')
        self.assertEqual(self.zoom.handle(self.event()), 'break')
        self.root.update()
        after = self.text.index('@170,120')
        self.assertEqual(before, after)
        self.assertEqual(self.zoom.size, 13)
        self.assertEqual(self.text.get('1.0', 'end-1c'), self.content)
        self.assertEqual(self.text.cget('state'), 'disabled')
        self.assertEqual(tuple(map(str, self.text.tag_ranges('river'))), ('12.9', '12.14'))
        self.assertEqual(self.changes, [13])

    def test_wheel_variants_zero_delta_and_bounded_sizes(self):
        self.zoom.handle(self.event(delta=1))
        self.assertEqual(self.zoom.size, 13)
        self.zoom.handle(self.event(delta=-240))
        self.assertEqual(self.zoom.size, 11)
        self.zoom.handle(self.event(delta=0, num=4))
        self.zoom.handle(self.event(delta=0, num=5))
        self.assertEqual(self.zoom.size, 11)
        changes = len(self.changes)
        self.assertEqual(self.zoom.handle(self.event(delta=0)), 'break')
        self.assertEqual(len(self.changes), changes)
        self.zoom.handle(self.event(delta=120000))
        self.assertEqual(self.zoom.size, 15)
        self.assertEqual(self.zoom.set_size(1000), 32)
        self.assertEqual(self.zoom.set_size(-1000), 6)
        self.assertEqual(self.zoom.reset(), 12)

    def test_ctrl_binding_consumes_event_and_ordinary_wheel_has_no_zoom_binding(self):
        self.assertTrue(self.text.bind('<Control-MouseWheel>'))
        self.assertEqual(self.text.bind('<MouseWheel>'), '')
        self.text.event_generate('<Control-MouseWheel>', delta=120, x=170, y=120)
        self.root.update()
        self.assertEqual(self.zoom.size, 13)
        self.text.event_generate('<MouseWheel>', delta=-120, x=170, y=120)
        self.root.update()
        self.assertEqual(self.zoom.size, 13)

    def test_redraw_and_repeated_attachment_keep_zoom_and_fit_can_fill_viewport(self):
        self.zoom.set_size(20)
        self.text.configure(state='normal')
        self.text.delete('1.0', 'end')
        self.text.insert('1.0', '\n'.join('R'*40 for _ in range(12)))
        self.text.configure(state='disabled')
        self.assertIs(attach_zoom(self.text), self.zoom)
        self.assertEqual(self.zoom.size, 20)
        fitted = self.zoom.fit(40, 12)
        self.root.update()
        self.assertGreater(fitted, 12)
        self.assertIsNotNone(self.text.bbox('12.39'))

    def test_unmapped_widget_and_empty_map_can_be_zoomed(self):
        widget = tk.Text(self.root)
        zoom = attach_zoom(widget)
        self.assertEqual(zoom.set_size(15), 15)
        self.assertEqual(zoom.fit(40, 12), 15)
        with self.assertRaises(ValueError):
            zoom.fit(0, 12)


if __name__ == '__main__':
    unittest.main()
