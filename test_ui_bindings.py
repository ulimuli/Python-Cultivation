"""Owned root callbacks release commands without discarding other callbacks."""
from types import SimpleNamespace
import tkinter as tk
import unittest

from ui_bindings import bind_owned, release_owned, unbind_owned


class OwnedBindingTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.owner = SimpleNamespace()

    def tearDown(self):
        release_owned(self.owner)
        self.root.destroy()

    def command_exists(self, ident):
        return bool(self.root.tk.call('info','commands',ident))

    def test_replacement_deletes_old_command_and_preserves_other_callbacks(self):
        foreign = self.root.bind('<Escape>',lambda event:None,add='+')
        first = bind_owned(self.owner,self.root,'<Escape>',lambda event:None)
        second = bind_owned(self.owner,self.root,'<Escape>',lambda event:None)
        self.assertFalse(self.command_exists(first))
        self.assertTrue(self.command_exists(second))
        self.assertTrue(self.command_exists(foreign))
        script = self.root.bind('<Escape>')
        self.assertIn(foreign,script)
        self.assertIn(second,script)
        self.assertNotIn(first,script)
        unbind_owned(self.owner,self.root,'<Escape>')
        self.assertFalse(self.command_exists(second))
        self.assertIn(foreign,self.root.bind('<Escape>'))
        self.root.unbind('<Escape>',foreign)

    def test_shared_game_owner_replaces_panel_callback_and_releases_every_sequence(self):
        location = SimpleNamespace(game=self.owner)
        inventory = SimpleNamespace(game=self.owner)
        first = bind_owned(location.game,self.root,'<Escape>',lambda event:None)
        second = bind_owned(inventory.game,self.root,'<Escape>',lambda event:None)
        save = bind_owned(self.owner,self.root,'<Control-s>',lambda event:None)
        release_owned(self.owner)
        self.assertEqual(self.owner._ui_bindings,{})
        for ident in (first,second,save):
            self.assertFalse(self.command_exists(ident))
        release_owned(self.owner)
        unbind_owned(self.owner,self.root,'<Escape>')

    def test_destroyed_widgets_are_safe_to_release(self):
        child = tk.Frame(self.root)
        ident = bind_owned(self.owner,child,'<Escape>',lambda event:None)
        child.destroy()
        self.assertFalse(self.command_exists(ident))
        release_owned(self.owner)
        self.assertEqual(self.owner._ui_bindings,{})


if __name__ == '__main__':
    unittest.main()
