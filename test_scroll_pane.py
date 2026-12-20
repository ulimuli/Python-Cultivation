"""Panel edges stay clean without losing access to overflowing content."""
import tkinter as tk
import time
import unittest

from ui_layout import ScrollPane


class ScrollPaneTests(unittest.TestCase):
    def setUp(self):
        self.root=tk.Tk()
        self.root.geometry('560x360')
        self.pane=ScrollPane(self.root,horizontal=True)
        self.pane.pack(fill='both',expand=True)
        self.pane.content.pack_propagate(False)

    def tearDown(self):
        self.root.destroy()

    def content(self,width,height):
        self.pane.content.configure(width=width,height=height)
        end=time.monotonic()+.3
        while time.monotonic()<end:
            self.root.update()
            time.sleep(.005)

    def test_fitting_content_has_no_visible_scrollbars(self):
        self.content(120,80)
        self.assertFalse(self.pane.scroll.winfo_ismapped())
        self.assertFalse(self.pane.horizontal_scroll.winfo_ismapped())
        self.assertEqual(self.pane.canvas.yview(),(0.0,1.0))
        self.assertEqual(self.pane.canvas.xview(),(0.0,1.0))

    def test_each_overflowing_axis_can_scroll_and_larger_windows_hide_the_bars(self):
        self.content(120,700)
        self.assertTrue(self.pane.scroll.winfo_ismapped())
        self.assertFalse(self.pane.horizontal_scroll.winfo_ismapped())
        self.pane.canvas.yview_moveto(1)
        self.root.update()
        self.assertGreater(self.pane.canvas.yview()[0],0)
        self.content(900,700)
        self.assertTrue(self.pane.scroll.winfo_ismapped())
        self.assertTrue(self.pane.horizontal_scroll.winfo_ismapped())
        self.pane.canvas.xview_moveto(1)
        self.root.update()
        self.assertGreater(self.pane.canvas.xview()[0],0)
        self.root.geometry('1100x1000')
        self.root.update()
        self.assertFalse(self.pane.scroll.winfo_ismapped())
        self.assertFalse(self.pane.horizontal_scroll.winfo_ismapped())

    def test_shorter_replacement_content_removes_bars_even_after_scrolling(self):
        self.content(900,700)
        self.pane.canvas.yview_moveto(1)
        self.pane.canvas.xview_moveto(1)
        self.root.update()
        self.content(120,80)
        self.assertFalse(self.pane.scroll.winfo_ismapped())
        self.assertFalse(self.pane.horizontal_scroll.winfo_ismapped())
        self.assertEqual(self.pane.canvas.yview(),(0.0,1.0))
        self.assertEqual(self.pane.canvas.xview(),(0.0,1.0))

    def test_hidden_and_destroyed_panes_stop_layout_checks(self):
        self.content(120,80)
        self.assertIsNotNone(self.pane._layout_watch)
        self.root.withdraw()
        self.root.update()
        self.assertIsNone(self.pane._layout_watch)
        self.root.deiconify()
        self.root.update()
        job=self.pane._layout_watch
        self.assertIsNotNone(job)
        self.pane.destroy()
        self.root.update()
        self.assertNotIn(job,self.root.tk.call('after','info'))


if __name__=='__main__':
    unittest.main()
