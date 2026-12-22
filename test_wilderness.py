import unittest
from unittest.mock import Mock
from world_loading import build_new_game
from world_options import WorldOptions
import wilderness as wild
from wild_actions import order
from animals import ANIMALS,register
import test_village_location_integration as integration


class DistrictTests(unittest.TestCase):
    def setUp(self):
        self.game = build_new_game('Hill',seed=184,options=WorldOptions(15,1,64,64))
        self.game.dtime = Mock()
        self.world = self.game.wild
        self.key = next(iter(self.world['districts']))
        self.d = self.world['districts'][self.key]

    def test_emergencies(self):
        self.d.update(tide=True,pressure=70,war=2)
        board = self.game.missions.hall
        offers = {o['id'].split('|')[-1] for o in board.refresh(self.key)}
        self.assertTrue({'tide','border'}<=offers)
        self.d.update(tide=False,pressure=0,war=0)
        self.assertFalse(any(o['id'].endswith(('|tide','|border')) for o in board.refresh(self.key)))

    def test_migration(self):
        p = self.d['packs']['A002']
        q = self.world['districts'][self.d['neighbor']]['packs']['A002']
        n = p['count']
        total = n+q['count']
        p['food'] = 30
        wild.migrate(self.world)
        self.assertLess(p['count'],n)
        self.assertEqual(p['count']+q['count'],total)

    def test_population(self):
        self.assertEqual(len(self.world['districts']),15)
        clone = wild.new_world(self.game)
        self.assertEqual(clone,self.world)
        wild.advance(self.game,36)
        self.assertTrue(any(d['tide'] for d in self.world['districts'].values()))
        self.assertNotEqual(self.world,clone)
        from frontier import Frontier
        seen = set()
        for d in self.world['districts'].values():
            terrain = Frontier(d['terrain_seed'])
            for ident,p in d['packs'].items():
                seen.add(ident)
                self.assertEqual(terrain.terrain(*p['coord'])[2],ANIMALS[ident].habitat)
        self.assertEqual(seen,set(ANIMALS))
        wild.validate(self.world,set(self.game.teams.villages))
        self.assertEqual([wild.king_rank(n) for n in (99,100,1000,10000,100000)],[1,2,3,4,5])

    def test_registry(self):
        row = vars(ANIMALS['A001'])
        with self.assertRaises(ValueError):
            register([row,row])
        with self.assertRaises(ValueError):
            register([dict(row,prey=['A999'])])

    def test_inheritance(self):
        for _ in range(4):
            order(self.game,self.key,'scout')
        order(self.game,self.key,'worm')
        order(self.game,self.key,'worm')
        self.assertEqual(len(self.game.gu.state['worms']),1)
        self.assertEqual(self.game.gu.state['worms']['0']['refinement'],0)

    def test_raid_and_guard(self):
        route = next(iter(self.game.loc_sys.caravans.routes.values()))
        game = self.game
        danger = game.loc_sys.caravans.danger
        base = danger(route)
        self.world['districts'][route['a']]['pressure']=100
        self.assertGreater(danger(route),base)
        order(game,route['a'],'watch')
        self.assertEqual(self.world['districts'][route['a']]['pressure'],85)

    def test_combo_and_last_symbiont(self):
        from unittest.mock import patch
        gu = self.game.gu
        gu.state['loadout'].update(attack=gu.acquire('moonlight',True),support=gu.acquire('little_light',True))
        p = self.d['packs']['A002']
        p.update(rank=1,count=1,gu=ANIMALS['A002'].gu)
        with patch('wild_actions.stable_number',return_value=0):
            report = order(self.game,self.key,'hunt','A002')
        self.assertIn('combo +28%',report)
        self.assertEqual(p['count'],0)
        self.assertEqual(gu.state['worms']['2']['definition'],ANIMALS['A002'].gu)
        self.assertEqual(gu.state['worms']['2']['refinement'],0)

    def test_pursuit(self):
        p = self.d['packs']['A002']
        p.update(rank=5,count=110000)
        order(self.game,self.key,'hunt','A002','Pursuit')
        self.assertTrue(self.world['dead'])
        self.assertIn('died',order(self.game,self.key,'scout'))


class LocationTests(unittest.TestCase):
    setUp = integration.LocalMissionJourneyTests.setUp
    tearDown = integration.LocalMissionJourneyTests.tearDown
    pump = integration.LocalMissionJourneyTests.pump
    close_game = staticmethod(integration.LocalMissionJourneyTests.close_game)

    def test_panel_and_save(self):
        from wild_ui import show
        from saves import capture,validate,SaveError
        from tkinter import ttk
        g = self.game
        d = g.wild['districts'][self.key]
        show(self.local)
        self.pump()
        self.assertEqual(self.local.acf.cget('text'),'Wilderness')
        d['sites'][0]['rank']=1
        show(self.local,0)
        def buttons(root):
            for child in root.winfo_children():
                if isinstance(child,ttk.Button):
                    yield child
                yield from buttons(child)
        next(b for b in buttons(self.local.acf) if b.cget('text').startswith('Gather')).invoke()
        self.assertEqual(d['sites'][0]['stock'],15)
        self.assertGreater(self.local.economy_time,3600)
        g.gu.state['loadout']['attack']=g.gu.acquire('moonlight',True)
        d['bounty']='A002'
        show(self.local,'A002')
        before=d['packs']['A002']['count']
        next(b for b in buttons(self.local.acf) if b.cget('text').endswith('automatic combat')).invoke()
        self.assertEqual(d['packs']['A002']['count'],before-1)
        self.assertIsNone(d['bounty'])
        self.assertLess(g.gu.energy(),60)
        d['packs']['A002']['wound']=1
        saved = capture(g)
        import tempfile
        from pathlib import Path
        from saves import write_save
        from world_loading import build_loaded_game
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'roundtrip.json'
            write_save(path,saved)
            loaded,_ = build_loaded_game(path)
            self.assertEqual(loaded.wild,g.wild)
        validate(saved)
        self.assertEqual(saved['wild'],g.wild)
        saved['wild']['districts'][self.key]['packs']['A002']['rank']=6
        with self.assertRaises(SaveError):
            validate(saved)

