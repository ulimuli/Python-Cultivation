"""Background frames and pan strips preserve maps without touching live state."""
from concurrent.futures import CancelledError
import copy
from threading import Event
import tkinter
import unittest
from unittest.mock import patch

from chunk_world import ChunkTerrain
from map_modes import MODES, WorldEconomy
from map_rendering import FrameCancelled, FrameRequest, LatestMapRenderer, render_frame, render_source


class CountedTerrain:
    def __init__(self, terrain):
        self.terrain = terrain
        self.queries = 0

    def __getattr__(self, name):
        return getattr(self.terrain, name)

    def sample_tile(self, row, column):
        self.queries += 1
        return self.terrain.sample_tile(row, column)


class MapRenderingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.terrain = ChunkTerrain(184, settlements=15)
        cls.economy = WorldEconomy(184, generation=7)
        cls.economy.attach(cls.terrain)
        cls.economy.hubs = dict.fromkeys(cls.terrain.settlements[::3])

    def renderer(self, source=None):
        renderer = LatestMapRenderer(source or render_source(self.economy, self.terrain))
        self.addCleanup(renderer.close)
        return renderer

    def assert_cell_coordinates(self, cells, request):
        top, left, bottom, right = request.bounds
        rows, columns = bottom-top, right-left
        self.assertEqual(len(cells), request.height)
        for y, line in enumerate(cells):
            self.assertEqual(len(line), request.width)
            for x, (_, _, coord) in enumerate(line):
                r, c = coord
                self.assertLessEqual(top+y*rows//request.height, r)
                self.assertLess(r, top+(y+1)*rows//request.height)
                self.assertLessEqual(left+x*columns//request.width, c)
                self.assertLess(c, left+(x+1)*columns//request.width)

    def test_worker_context_matches_live_static_frames_for_every_map_mode(self):
        renderer = self.renderer()
        for mode in MODES:
            for group in ('All goods', 'Wood path'):
                request = FrameRequest((0, 0, 16000, 16000), 52, 28, mode, group)
                expected = render_frame(self.economy, self.terrain, request)
                with patch.object(tkinter, 'Tk', side_effect=AssertionError('Worker created Tk')):
                    with patch.object(tkinter, 'Variable', side_effect=AssertionError('Worker created Tk variable')):
                        actual_request, actual = renderer.submit(request).result(timeout=10)
                self.assertEqual(actual_request, request)
                self.assertEqual(actual, expected, (mode, group))
                self.assert_cell_coordinates(actual, request)
        worker_economy, worker_terrain = renderer.context
        self.assertIsNot(worker_economy, self.economy)
        self.assertIsNot(worker_terrain, self.terrain)
        self.assertEqual(worker_terrain.descriptor(), self.terrain.descriptor())
        self.assertFalse(hasattr(worker_economy, 'tiles_col'))

    def test_source_captures_immutable_recipes_and_independent_terrain(self):
        terrain = ChunkTerrain(72, settlements=15)
        economy = WorldEconomy(72, generation=7)
        economy.attach(terrain)
        economy.hubs = dict.fromkeys(terrain.settlements[::3])
        source = render_source(economy, terrain)
        original_source = copy.deepcopy(source)
        request = FrameRequest((0, 0, 16000, 16000), 48, 24, 'Production', 'All goods')
        expected = render_frame(economy, terrain, request)

        economy.hubs.clear()
        economy.specs = lambda *args: (('Soul path', 9, 'Rare'),)
        home_row, home_column = terrain.start_position
        point = home_row+1, home_column+1
        while point in terrain.settlements:
            point = point[0]+1, point[1]
        terrain.set_tile(*point, '1' if terrain.preview_tile(point) != '1' else '0')

        self.assertEqual(source, original_source)
        self.assertTrue(all(isinstance(recipe, tuple) for recipe in source['recipes'].values()))
        _, actual = self.renderer(source).submit(request).result(timeout=10)
        self.assertEqual(actual, expected)

    def test_pan_reuses_overlap_and_samples_only_new_strips_in_all_directions(self):
        width, height = 24, 18
        for step in (1, 2, 8):
            initial = FrameRequest((7800, 7800, 7800+height*step, 7800+width*step),
                                   width, height, 'Terrain', 'All goods')
            for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0), (-2, 3), (2, -3)):
                with self.subTest(step=step, dy=dy, dx=dx):
                    counted = CountedTerrain(self.terrain)
                    previous = initial, render_frame(self.economy, counted, initial)
                    top, left, bottom, right = initial.bounds
                    request = FrameRequest((top+dy*step, left+dx*step,
                                            bottom+dy*step, right+dx*step),
                                           width, height, 'Terrain', 'All goods')
                    counted.queries = 0
                    actual = render_frame(self.economy, counted, request, previous)
                    strip_queries = counted.queries
                    counted.queries = 0
                    expected = render_frame(self.economy, counted, request)
                    self.assertEqual(actual, expected)
                    revealed = width*height-(width-abs(dx))*(height-abs(dy))
                    if step == 1:
                        self.assertEqual(strip_queries, revealed)
                    else:
                        self.assertLessEqual(strip_queries, revealed*5)
                    self.assertLess(strip_queries, counted.queries)
                    self.assert_cell_coordinates(actual, request)

    def test_pan_coordinates_remain_correct_at_all_world_edges(self):
        for top, left in ((0, 0), (0, 15952), (15964, 0), (15964, 15952)):
            initial = FrameRequest((top, left, top+36, left+48), 24, 18, 'Terrain', 'All goods')
            previous = initial, render_frame(self.economy, self.terrain, initial)
            dy, dx = (2 if top == 0 else -2), (2 if left == 0 else -2)
            request = FrameRequest((top+dy, left+dx, top+36+dy, left+48+dx),
                                   24, 18, 'Terrain', 'All goods')
            actual = render_frame(self.economy, self.terrain, request, previous)
            self.assertEqual(actual, render_frame(self.economy, self.terrain, request))
            self.assert_cell_coordinates(actual, request)

    def test_scale_or_layer_change_recomputes_complete_frame(self):
        initial = FrameRequest((7800, 7800, 7836, 7848), 24, 18, 'Terrain', 'All goods')
        previous = initial, render_frame(self.economy, self.terrain, initial)
        requests = (
            FrameRequest((7800, 7800, 7836, 7848), 24, 18, 'Regions', 'All goods'),
            FrameRequest((7800, 7800, 7836, 7848), 24, 18, 'Terrain', 'Wood path'),
            FrameRequest((7800, 7800, 7854, 7872), 24, 18, 'Terrain', 'All goods'),
            FrameRequest((7800, 7800, 7836, 7848), 12, 9, 'Terrain', 'All goods'),
        )
        for request in requests:
            counted = CountedTerrain(self.terrain)
            actual = render_frame(self.economy, counted, request, previous)
            first_queries = counted.queries
            counted.queries = 0
            expected = render_frame(self.economy, counted, request)
            self.assertEqual(actual, expected)
            self.assertEqual(first_queries, counted.queries)

    def test_queued_request_can_be_cancelled_before_worker_starts(self):
        renderer = self.renderer()
        entered, release = Event(), Event()

        def occupy_worker():
            entered.set()
            release.wait(5)

        occupied = renderer.executor.submit(occupy_worker)
        self.assertTrue(entered.wait(2))
        try:
            request = FrameRequest((7800, 7800, 7818, 7824), 24, 18, 'Terrain', 'All goods')
            future = renderer.submit(request)
            renderer.cancel()
            self.assertTrue(future.cancelled())
            with self.assertRaises(CancelledError):
                future.result(timeout=1)
            self.assertIsNone(renderer.context)
            self.assertIsNone(renderer.previous)
        finally:
            release.set()
            occupied.result(timeout=2)

    def test_cancel_returns_while_running_frame_rejects_at_next_checkpoint(self):
        renderer = self.renderer()
        entered, release = Event(), Event()

        def paused_frame(economy, terrain, request, previous=None, checkpoint=None):
            entered.set()
            release.wait(5)
            checkpoint()
            raise AssertionError('A cancelled frame reached rendering')

        request = FrameRequest((7800, 7800, 7818, 7824), 24, 18, 'Terrain', 'All goods')
        with patch('map_rendering.render_frame', paused_frame):
            future = renderer.submit(request)
            self.assertTrue(entered.wait(2))
            try:
                renderer.cancel()
                self.assertFalse(future.done())
            finally:
                release.set()
            with self.assertRaises(FrameCancelled):
                future.result(timeout=2)
        self.assertIsNone(renderer.previous)

    def test_latest_request_wins_and_cancelled_frame_does_not_enter_cache(self):
        renderer = self.renderer()
        entered, release = Event(), Event()
        first = FrameRequest((7800, 7800, 7818, 7824), 24, 18, 'Terrain', 'All goods')
        latest = FrameRequest((7802, 7804, 7820, 7828), 24, 18, 'Production', 'Wood path')
        expected = render_frame(self.economy, self.terrain, latest)

        def paused_first(economy, terrain, request, previous=None, checkpoint=None):
            if request == first:
                entered.set()
                release.wait(5)
                checkpoint()
                raise AssertionError('A superseded frame reached rendering')
            return render_frame(economy, terrain, request, previous, checkpoint)

        with patch('map_rendering.render_frame', paused_first):
            first_future = renderer.submit(first)
            self.assertTrue(entered.wait(2))
            try:
                latest_future = renderer.submit(latest)
                self.assertFalse(first_future.done())
            finally:
                release.set()
            with self.assertRaises(FrameCancelled):
                first_future.result(timeout=2)
            actual_request, actual = latest_future.result(timeout=5)
        self.assertEqual(actual_request, latest)
        self.assertEqual(actual, expected)
        self.assertEqual(renderer.previous, (latest, actual))

    def test_close_waits_for_older_canceled_worker_before_releasing_ui(self):
        renderer = self.renderer()
        entered, release = Event(), Event()
        original = renderer._prepare
        def held(request, cancel, previous):
            entered.set()
            release.wait(5)
            return original(request, cancel, previous)
        first = FrameRequest((7800,7800,7818,7824),24,18,'Terrain','All goods')
        latest = FrameRequest((7801,7800,7819,7824),24,18,'Terrain','All goods')
        try:
            with patch.object(renderer,'_prepare',side_effect=held):
                renderer.submit(first)
                self.assertTrue(entered.wait(2))
                renderer.submit(latest)
                drained = renderer.close()
                self.assertIs(renderer.close(),drained)
                self.assertFalse(drained.done())
                release.set()
                drained.result(timeout=2)
        finally:
            release.set()


if __name__ == '__main__':
    unittest.main()
