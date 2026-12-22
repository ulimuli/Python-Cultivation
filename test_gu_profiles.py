import unittest
from unittest.mock import Mock, patch
from test_stat_registry import master
from stat_registry import preview,profile,affinity,NAMED,STYLES
import test_village_location_integration as integration


class Profiles(unittest.TestCase):
    def setUp(self):
        self.game = master()
        self.game.refresh_stats = Mock()
        self.gu = self.game.gu
        self.group = [self.gu.acquire(i,True) for i in
                      ('moonlight','little_light','jade_skin','clear_thought','flowing_step')]

    def test_exact_coverage(self):
        self.assertEqual(set(NAMED),{k for k in self.gu.data['worms'] if not k.startswith('local_')})
        self.assertEqual(len(NAMED),sum(len(s.split()) for s in STYLES.values()))
        for i in NAMED:
            self.assertTrue(profile(i).role)

    def test_capacity(self):
        self.assertEqual(affinity('clear_thought'),'Wisdom path')
        for ids in (self.group,reversed(self.group)):
            s=preview(self.game,ids)['stats']
            self.assertEqual((s['capacity'],s['load']),(30,28))
        with self.assertRaises(ValueError):
            preview(self.game,self.group[:3]+self.group[-1:])
        self.game.rea=5
        with self.assertRaises(ValueError):
            preview(self.game,self.group+[self.gu.acquire('parallel_thought',True)])
        self.game.rea=1
        with patch('stat_registry.CAPACITY',((2,2,2,2),)):
            with self.assertRaises(ValueError):
                preview(self.game,[self.group[3]])

    def test_rank_limits_and_payment(self):
        for rank,expected in enumerate((10,16,24,32,40),1):
            self.assertEqual(profile('clear_thought',rank).capacity_bonus,expected)
        for uid in self.group:
            self.gu.equip(uid)
        self.game.aperture['essence']=2
        before=self.gu.to_state()
        self.assertFalse(self.gu.activate_combat()[0])
        self.assertEqual(self.game.aperture['essence'],2)
        self.assertEqual(before,self.gu.to_state())

    def test_loss_of_focus(self):
        for uid in self.group:
            self.assertIn('Readied',self.gu.equip(uid))
        self.assertEqual(len(self.gu.ready_group()),5)
        focus=self.group[3]
        self.gu.state['worms'][focus]['next_feed']=0
        self.assertEqual(self.gu.ready_group(),self.group[:3])
        self.assertFalse(self.gu.activate_combat()[0])
        self.gu.state['worms'][focus]['next_feed']=100
        self.assertEqual(len(self.gu.ready_group()),5)
        self.gu.remove(focus)
        self.assertEqual(self.gu.ready_group(),self.group[:3])

    def test_heal_and_cap(self):
        self.game.wild=dict(hp=72,hp_at=0,dead=False)
        self.gu.use(self.gu.acquire('healing_leaf',True))
        self.assertEqual(self.game.wild['hp'],92)
        uid=self.gu.acquire('white_boar',True)
        self.gu.state['strength']=99
        self.gu.use(uid)
        self.assertEqual(self.gu.state['strength'],100)
        energy=self.gu.energy()
        self.gu.use(uid)
        self.assertEqual(energy,self.gu.energy())


class Inventory(unittest.TestCase):
    setUp = integration.LocalMissionJourneyTests.setUp
    tearDown = integration.LocalMissionJourneyTests.tearDown
    pump = integration.LocalMissionJourneyTests.pump
    close_game = staticmethod(integration.LocalMissionJourneyTests.close_game)

    def test_pattern_care_navigation_and_saved_rank(self):
        from tkinter import ttk
        from saves import capture, validate, write_save
        from world_loading import build_loaded_game
        from pathlib import Path
        import tempfile
        g=self.game
        uid=g.gu.acquire('pattern_fire_moon')
        g.gu.state['worms'][uid]['rank']=5
        g.root.geometry('760x680')
        g.inventory()
        g.root.update()
        g.inv.book.select(2)
        g.root.update()
        g.gu_tabs.select(4)
        g.root.update()
        page=g.gu_tabs.nametowidget(g.gu_tabs.select())
        button=next(w for w in page.winfo_children() if isinstance(w,ttk.Button))
        self.assertTrue(button.winfo_ismapped())
        self.assertLessEqual(button.winfo_y()+button.winfo_height(),page.winfo_height())
        data=capture(g)
        validate(data)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'pattern.json'
            write_save(path,data)
            restored,_=build_loaded_game(path)
            self.assertEqual(restored.gu.spec(uid)['rank'],5)
            self.assertEqual(restored.gu.spec(uid)['name'],'Fire Attack Gu')

    def test_selection_and_save(self):
        from tkinter import ttk
        from saves import capture,validate
        from world_loading import build_loaded_game
        from saves import write_save
        from pathlib import Path
        import tempfile
        g=self.game
        group=[g.gu.acquire(i,True) for i in ('moonlight','little_light','jade_skin','clear_thought','flowing_step')]
        g.root.geometry('760x600')
        g.inventory()
        g.root.update()
        def find(parent,label):
            for w in parent.winfo_children():
                if isinstance(w,ttk.Button) and w.cget('text')==label:
                    return w
                result=find(w,label)
                if result:return result
        for uid in group:
            g.inv.gu_tree.focus(uid)
            g.inv.gu_tree.selection_set(uid)
            g.root.update()
            btn=find(g.inv.canvas,'Equip')
            self.assertTrue(btn.winfo_ismapped())
            btn.invoke()
            g.root.update()
        self.assertEqual(len(g.gu.ready_group()),5)
        self.assertEqual(g.inv.stats.set('capacity','value'),'30')
        self.assertGreater(g.inv.gu_tree.winfo_height(),50)
        self.assertGreater(g.inv.stats.winfo_height(),100)
        data=capture(g)
        validate(data)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'new.json'
            write_save(path,data)
            restored,_=build_loaded_game(path)
            self.assertEqual(restored.gu.ready_group(),g.gu.ready_group())
        find(g.inv.canvas,'Unequip').invoke()
        self.assertEqual(len(g.gu.selected()),4)

