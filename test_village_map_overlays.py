"""Read-only local mission pins and exact physical housing inspection."""
import copy
import tkinter as tk
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from village_layout import VillageLayout
from village_map_overlays import VillageMapOverlays
from village_missions import MissionSite


class _View:
    def __init__(self,root):
        self.canvas = tk.Canvas(root,width=800,height=600)
        self.canvas.pack(fill='both',expand=True)
        self.canvas.cell_width,self.canvas.cell_height = 8,14
        self.canvas._inset = lambda:(2,2)
        self.bounds = (0,0,40,90)
        self.scale = 1
        self.tribe = {'name':'Test clan'}
        self.layout = VillageLayout('map-overlay',20,residency=((0,4,'Clansman'),(6,9,'Enslaved')))
        self.hover = tk.StringVar(root)

    def world_to_pixel(self,coord):
        row,col = coord
        top,left,bottom,right = self.bounds
        if top<=row<bottom and left<=col<right:
            return 2+(col-left+.5)*8/self.scale,2+(row-top+.5)*14/self.scale
        return None


class VillageMapOverlayTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk(); self.root.geometry('820x640')
        self.view = _View(self.root); self.root.update()
        self.opened = []
        self.local = SimpleNamespace(map_missions=tk.BooleanVar(self.root,True),
            show_local_mission=lambda ident:self.opened.append(('one',ident)),
            show_local_missions=lambda ids:self.opened.append(('many',ids)),
            show_local_housing=lambda housing:self.opened.append(('home',housing)))
        self.layer = VillageMapOverlays(self.local)

    def tearDown(self):
        # Callback fixtures must not leave a self/local cycle for a later
        # rendering worker's garbage collector to dispose Tk Variables.
        self.layer.clear(self.view)
        self.local.__dict__.clear()
        self.view.hover = None
        self.root.destroy()

    @staticmethod
    def site(ident,coord,status='Available'):
        return MissionSite(ident,status,'patrol','Patrol the river trail',coord,
                           'Surrounding trails',10,100000)

    def draw(self,*sites):
        with patch('village_map_overlays.mission_sites',return_value=sites) as read:
            self.layer.draw(self.view)
            if self.local.map_missions.get() and self.view.layout is not None:
                read.assert_called_once_with(self.local,self.view.tribe,self.view.layout)

    def test_pins_are_native_canvas_overlays_with_correct_status_colors(self):
        self.draw(self.site('a',(5,5)),self.site('b',(15,20),'Your contract'),
                  self.site('c',(25,35),'Group at work'))
        self.assertEqual(len(self.layer.hits),3)
        self.assertEqual({hit['color'] for hit in self.layer.hits},set(self.layer.COLORS.values()))
        items = self.view.canvas.find_withtag(self.layer.PIN_TAG)
        self.assertEqual(len(items),9)
        self.assertTrue(all('_markers' in self.view.canvas.gettags(item) for item in items))
        for hit in self.layer.hits:
            projected = self.view.world_to_pixel(hit['sites'][0].coord)
            self.assertEqual((hit['x'],hit['y']),(projected[0]+7,projected[1]-10))

    def test_dense_nearby_pins_keep_every_contract_and_click_the_complete_cluster(self):
        sites = (self.site('a',(10,10)),self.site('b',(10,11),'Your contract'),
                 self.site('c',(11,10),'Group at work'))
        self.draw(*sites)
        self.assertEqual(len(self.layer.hits),1)
        hit = self.layer.hits[0]
        self.assertEqual(hit['count'],3)
        self.assertEqual(hit['ids'],('a','b','c'))
        self.assertEqual(hit['color'],self.layer.COLORS['Your contract'])
        event = SimpleNamespace(x=hit['x'],y=hit['y'])
        self.assertTrue(self.layer.click(self.view,event))
        self.assertEqual(self.opened,[('many',('a','b','c'))])
        self.assertTrue(self.layer.hover(self.view,event))
        self.assertIn('3 missions',self.view.hover.get())
        self.assertIn('1 available',self.view.hover.get())
        self.assertIn('1 your contract',self.view.hover.get())

    def test_single_pin_click_opens_existing_contract_without_travel_or_claim(self):
        self.draw(self.site('contract-17',(10,10)))
        hit = self.layer.hits[0]
        self.assertTrue(self.layer.click(self.view,SimpleNamespace(x=hit['x'],y=hit['y'])))
        self.assertEqual(self.opened,[('one','contract-17')])

    def test_world_away_and_off_camera_contracts_do_not_create_fake_local_markers(self):
        self.draw(self.site('away',None,'Group at work'),self.site('offscreen',(5000,5000)),
                  self.site('here',(10,10)))
        self.assertEqual(tuple(hit['ids'] for hit in self.layer.hits),(('here',),))

    def test_toggle_and_drawing_do_not_touch_ground_or_any_simulation_ledger(self):
        ledger = {'clock':900,'mission':{'a':{'reward':10}},'coins':52,'residents':(1,2,3)}
        self.local.game = SimpleNamespace(ledger=ledger)
        before = copy.deepcopy(ledger)
        ground = self.view.canvas.create_rectangle(0,0,700,500,fill='#17201b',tags=('terrain',))
        self.draw(self.site('a',(10,10)))
        self.assertTrue(self.view.canvas.find_withtag(self.layer.PIN_TAG))
        self.local.map_missions.set(False); self.draw(self.site('a',(10,10)))
        self.assertFalse(self.view.canvas.find_withtag(self.layer.PIN_TAG))
        self.assertFalse(self.layer.hits)
        self.assertEqual(self.view.canvas.coords(ground),[0,0,700,500])
        self.assertEqual(self.view.canvas.itemcget(ground,'fill'),'#17201b')
        self.assertEqual(ledger,before)
        self.local.map_missions.set(True); self.draw(self.site('a',(10,10)))
        self.assertEqual(self.layer.hits[0]['ids'],('a',))

    def test_camera_movement_reprojects_pins_at_the_same_world_site(self):
        site = self.site('a',(10,10))
        self.draw(site)
        before = self.layer.hits[0]
        self.view.bounds = (0,2,40,92)
        self.draw(site)
        after = self.layer.hits[0]
        self.assertEqual(after['ids'],before['ids'])
        self.assertEqual(after['x'],before['x']-16)
        self.assertEqual(after['y'],before['y'])

    def test_pin_heads_avoid_service_names_and_actual_glyph_click_centers(self):
        self.view.hit_rects = {'Clan Academy':(70,125,150,155)}
        self.view._office_clusters = {(1,2):(180,125,192,141)}
        self.draw(self.site('academy-duty',(10,10)))
        hit = self.layer.hits[0]
        for x0,y0,x1,y1 in (*self.view.hit_rects.values(),*self.view._office_clusters.values()):
            nearest_x,nearest_y = max(x0,min(x1,hit['x'])),max(y0,min(y1,hit['y']))
            self.assertGreater(((hit['x']-nearest_x)**2+(hit['y']-nearest_y)**2)**.5,hit['radius']+3)

    def test_house_roof_click_shows_exact_beds_and_living_serial_spans(self):
        home = self.view.layout.home(0)
        self.view.bounds = (home[0]-20,home[1]-10,home[0]+30,home[1]+80)
        roof = home[0]-8,home[1]+6
        point = self.view.world_to_pixel(roof)
        event = SimpleNamespace(x=point[0],y=point[1])
        self.local.map_missions.set(False)
        self.assertTrue(self.layer.click(self.view,event))
        kind,housing = self.opened[0]
        self.assertEqual(kind,'home')
        self.assertEqual(housing['occupants'],4)
        self.assertEqual(housing['capacity'],6)
        self.assertEqual(housing['vacant_beds'],2)
        self.assertEqual(housing['serial_spans'],((0,4),))
        self.assertEqual(len(housing['beds']),6)
        self.assertTrue(self.layer.hover(self.view,event))
        self.assertIn('4/6 residents',self.view.hover.get())

    def test_wilderness_clear_removes_stale_pins_hits_and_hints(self):
        self.draw(self.site('a',(10,10)))
        hit = self.layer.hits[0]
        event = SimpleNamespace(x=hit['x'],y=hit['y'])
        self.assertTrue(self.layer.hover(self.view,event))
        self.assertTrue(self.view.canvas.find_withtag(self.layer.HINT_TAG))
        self.view.layout,self.view.tribe = None,None
        self.layer.draw(self.view)
        self.assertFalse(self.layer.hits)
        self.assertFalse(self.view.canvas.find_withtag(self.layer.PIN_TAG))
        self.assertFalse(self.view.canvas.find_withtag(self.layer.HINT_TAG))
        self.assertFalse(self.layer.click(self.view,event))

    def test_actual_assignment_routes_are_deduplicated_clipped_and_drawn_below_people(self):
        route = tuple(self.view.layout.route((10,-100),(25,1000)))
        life = SimpleNamespace(assignments=tuple({'walking':True,'route':route} for _ in range(75)))
        self.local.village_scene = lambda tribe:SimpleNamespace(life=life)
        self.local.economy_time = 1234
        before = self.view.bounds,self.view.scale,self.local.economy_time
        dot = self.view.canvas.create_oval(10,10,14,14,fill='white',tags=('_markers','_village_people'))
        label = self.view.canvas.create_text(40,20,text='Academy',tags=('_village_labels',))
        self.draw()
        items = self.view.canvas.find_withtag(self.layer.ROUTE_TAG)
        expected = []
        def project(coord): return 2+(coord[1]+.5)*8,2+(coord[0]+.5)*14
        for start,end in zip(route,route[1:]):
            clipped = self.layer._clip_segment(project(start),project(end),self.view.canvas.winfo_width(),self.view.canvas.winfo_height())
            if clipped is not None: expected.append(clipped)
        self.assertEqual(len(items),len(expected))
        self.assertEqual([tuple(self.view.canvas.coords(item)) for item in items],expected)
        self.assertTrue(all(self.view.canvas.itemcget(item,'dash')=='3 5' for item in items))
        stack = self.view.canvas.find_all()
        self.assertTrue(all(stack.index(item)<stack.index(dot) and stack.index(item)<stack.index(label) for item in items))
        self.assertEqual((self.view.bounds,self.view.scale,self.local.economy_time),before)
        self.local.map_missions.set(False); self.draw()
        self.assertFalse(self.view.canvas.find_withtag(self.layer.ROUTE_TAG))

    def test_player_current_journey_uses_its_saved_real_route_and_gold_color(self):
        from village_missions import place_for_site
        origin,target = (10,10),(25,25)
        self.local.cur_col = self.local.ch_col = self.view.tribe['name']
        self.local.cur_plc = place_for_site('old',origin,'patrol','Old trail')
        self.local.ch_plc = place_for_site('new',target,'patrol','New trail')
        self.local.ttt,self.local.trv_r_time = 600,300
        self.draw()
        items = self.view.canvas.find_withtag(self.layer.ROUTE_TAG+'_player')
        self.assertTrue(items)
        self.assertTrue(all(self.view.canvas.itemcget(item,'fill')=='#9d8d5a' for item in items))
        route = tuple(self.view.layout.route(origin,target))
        points = tuple((2+(point[1]+.5)*8,2+(point[0]+.5)*14) for point in route[:2])
        expected = self.layer._clip_segment(*points,self.view.canvas.winfo_width(),self.view.canvas.winfo_height())
        self.assertEqual(tuple(self.view.canvas.coords(items[0])),expected)
        self.assertEqual((self.local.ttt,self.local.trv_r_time),(600,300))

    def test_route_overlay_is_bounded_to_twelve_distinct_npc_parties(self):
        life = SimpleNamespace(assignments=tuple({'walking':True,'route':((row,1),(row,20))} for row in range(1,25)))
        self.local.village_scene = lambda tribe:SimpleNamespace(life=life)
        self.draw()
        self.assertEqual(len(self.view.canvas.find_withtag(self.layer.ROUTE_TAG+'_npc')),12)


if __name__=='__main__':
    unittest.main()
