"""Measure camera feedback and terrain refinement separately at a real 4K window.

Run ``python -u benchmark_fluid_map.py --width 3840 --height 2160``.
Startup uses 15 villages but the normal 16,000-tile world; it is excluded from
camera timings. No time is advanced and every simulation clock is checked.
Paint timestamps run in Tk's idle queue after Canvas display work, rather than
timing the return of update(), which can also drain subsequent upload slices.
"""
import argparse
import cProfile
import faulthandler
import gc
import io
import json
import pstats
import statistics
import time
import tkinter as tk
from unittest.mock import patch

from benchmark_map_render import clocks
from main import Game
from mao_generator import Map_generator
from map_modes import WorldEconomy
from map_ui_test_support import wait_for_map


def percentile(values, fraction):
    values = sorted(values)
    return values[min(len(values)-1, round((len(values)-1)*fraction))] if values else 0


def run(args):
    from ui_theme import configure_dpi
    configure_dpi()
    root = tk.Tk()
    root.withdraw()
    game = Game()
    errors, beats = [], []
    active = True
    root.report_callback_exception = lambda *exc: errors.append(repr(exc))
    def heartbeat():
        if active:
            beats.append(time.perf_counter())
            root.after(10, heartbeat)
    try:
        started = time.perf_counter()
        factory = lambda **kwargs: Map_generator(**(kwargs | dict(settlements=args.settlements,
            width=args.world_size,height=args.world_size)))
        with patch('location.WorldEconomy', side_effect=lambda seed, generation: WorldEconomy(143, 7)), \
                patch('main.Map_generator', side_effect=factory):
            game.window(False, root=root)
        root.geometry(f'{args.width}x{args.height}+0+0')
        if (args.width,args.height)==(root.winfo_screenwidth(),root.winfo_screenheight()):
            root.attributes('-fullscreen',True)
        root.deiconify()
        wait_for_map(game)
        print(f'Startup excluded: {time.perf_counter()-started:.3f}s', flush=True)
        if isinstance(game.map, tk.Text):
            raise AssertionError('This benchmark requires the new canvas map renderer.')
        initial_clocks = clocks(game)
        profiler = cProfile.Profile() if args.profile else None
        if profiler is not None: profiler.enable()
        root.after(10, heartbeat)
        results = []
        def measured(name, callback, feedback_ready=None):
            old_bounds = game.map_viewport.bounds
            if name.startswith('frontier-'):
                faulthandler.dump_traceback_later(10)
            stamps = {}
            observing = True
            original_setattr = type(game.map).__setattr__
            original_preview = game.map.preview
            def paint_stamp(kind, require_preview=False):
                if observing and (not require_preview or game.map._preview_painted):
                    stamps.setdefault(kind, time.perf_counter())
            def observe_attribute(widget, attribute, value):
                original_setattr(widget, attribute, value)
                if widget is game.map and attribute == '_preview_painted' and value:
                    stamps.setdefault('pixels_ready', time.perf_counter())
                    root.after_idle(lambda: paint_stamp('pixels_painted', True))
            def observe_preview(*args, **kwargs):
                changed = original_preview(*args, **kwargs)
                if changed:
                    root.after_idle(lambda: paint_stamp('camera_painted'))
                return changed
            started = time.perf_counter()
            # These probes observe the actual paint queue without changing the
            # renderer's scheduling or requiring production profiling hooks.
            with patch.object(type(game.map), '__setattr__', new=observe_attribute), \
                    patch.object(game.map, 'preview', new=observe_preview):
                callback()
                callback_seconds = time.perf_counter()-started
                if feedback_ready is not None:
                    deadline = time.monotonic()+3
                    while not feedback_ready():
                        if time.monotonic() >= deadline:
                            raise AssertionError('Wheel camera did not respond within three seconds.')
                        root.update()
                        time.sleep(.001)
                root.update_idletasks()
                target_bounds = game.map_viewport.bounds
                deadline = time.monotonic()+3
                while 'pixels_painted' not in stamps or 'camera_painted' not in stamps:
                    if time.monotonic() >= deadline:
                        raise AssertionError('Camera projection did not paint within three seconds.')
                    root.update()
                    time.sleep(.001)
                camera_feedback_seconds = stamps['camera_painted']-started
                feedback_ready_seconds = stamps['pixels_ready']-started
                feedback_seconds = stamps['pixels_painted']-started
            observing = False
            try:
                wait_for_map(game)
            except AssertionError:
                state = {name:repr(getattr(game,name,None)) for name in (
                    '_map_frame_pending','_map_preview_active','_map_pending_submit',
                    '_map_pending_request','_map_render_future','_map_rendered_key')}
                state['display_bounds'] = repr(getattr(game._map_display_viewport,'bounds',None))
                state['target_bounds'] = repr(game.map_viewport.bounds)
                state['canvas'] = {name:repr(getattr(game.map,name,None)) for name in (
                    '_raster_pending','_async_future','_async_poll_job','_async_upload_job',
                    '_async_revision','_font_revision','_preview_pending','_preview_painted',
                    '_projection_future','_projection_poll_job','_projection_upload_job')}
                state['callback_errors'] = errors
                state['log'] = game.output.get('1.0','end-1c')[-1000:]
                print('TIMEOUT '+json.dumps(state),flush=True)
                faulthandler.dump_traceback()
                raise
            final_seconds = time.perf_counter()-started
            result = dict(action=name, callback_ms=round(callback_seconds*1000,3),
                          camera_feedback_ms=round(camera_feedback_seconds*1000,3),
                          feedback_ready_ms=round(feedback_ready_seconds*1000,3),
                          feedback_ms=round(feedback_seconds*1000,3),
                          refined_ms=round(final_seconds*1000,3),
                          old_bounds=old_bounds, target_bounds=target_bounds,
                          canvas_items=len(game.map.find_all()))
            if name.startswith('frontier-'): faulthandler.cancel_dump_traceback_later()
            results.append(result)
            print(json.dumps(result), flush=True)
        measured('zoom-out-cold', lambda: game.map_zoom.set_level(3, (400,250), deferred=True))
        if args.whole_world:
            measured('whole-world-cold',lambda:game.map_zoom.set_level(
                game.map_min_zoom_level(game.map_zoom.minimum),(400,250),deferred=True))
            measured('return-to-regional',lambda:game.map_zoom.set_level(3,(400,250),deferred=True))
        for step in range(args.steps):
            if step % 3 == 0:
                measured(f'pan-right-{step}', lambda: game.pan_map(0,8,deferred=True))
            elif step % 3 == 1:
                target = 4 if game.map_zoom.level == 3 else 3
                measured(f'zoom-{step}', lambda: game.map_zoom.set_level(target,(400,250),deferred=True))
            else:
                measured(f'pan-down-{step}', lambda: game.pan_map(6,0,deferred=True))
        # Actual wheel callbacks should show camera feedback immediately while
        # a burst prepares only its newest requested terrain frame.
        old_level = game.map_zoom.level
        measured('wheel-burst', lambda: [game.map.event_generate(
            '<Control-MouseWheel>',delta=-120,x=400,y=250) for _ in range(6)],
                 feedback_ready=lambda: game.map_zoom.level != old_level)
        if args.frontier:
            def frontier_camera():
                game.map_zoom.set_level(6,deferred=True)
                game.map_viewport.center((5206,8181))
                game.render_map(center=False,deferred=True)
            measured('frontier-local-cold',frontier_camera)
            measured('frontier-local-pan',lambda: game.pan_map(3,4,deferred=True))
        assert clocks(game) == initial_clocks, 'Camera work changed simulation clocks.'
        assert not errors, f'Unhandled Tk callbacks: {errors}'
        gaps = [(b-a)*1000 for a,b in zip(beats,beats[1:])]
        cache_stats = getattr(game.map, 'cache_stats', None)
        tile_cache = getattr(game._map_renderer,'tile_cache',None)
        terrain_cache_stats = tile_cache.stats() if tile_cache is not None else None
        marker_cache = getattr(game, '_map_marker_cache', None)
        marker_cache_stats = marker_cache.stats() if marker_cache is not None else None
        if cache_stats is not None:
            assert cache_stats['tiles'] <= game.map.CACHE_TILES
            assert cache_stats['bytes'] <= game.map.CACHE_BYTES
        if terrain_cache_stats is not None:
            assert terrain_cache_stats['tiles'] <= terrain_cache_stats['tile_limit']
            assert terrain_cache_stats['samples'] <= terrain_cache_stats['sample_limit']
            assert terrain_cache_stats['regions'] <= terrain_cache_stats['region_limit']
            assert terrain_cache_stats['styles'] <= terrain_cache_stats['tile_limit']
        frame_sizes = [sum(map(len,frame)) for frame in game.layer_cache.values()]
        frame_cache = dict(views=len(frame_sizes),cells=sum(frame_sizes),cell_budget=600000)
        assert frame_cache['cells'] <= max([600000,*frame_sizes]), 'Full-view cache exceeded its cell budget.'
        core_actions = [result for result in results if not result['action'].startswith('frontier-')]
        summary = dict(window=[args.width,args.height],surface=type(game.map).__name__,
                       actual_window=[root.winfo_width(),root.winfo_height()],
                       screen=[root.winfo_screenwidth(),root.winfo_screenheight()],
                       world_size=args.world_size,settlements=args.settlements,
                       actions=len(results),camera_feedback_p95_ms=round(percentile(
                           [result['camera_feedback_ms'] for result in core_actions],.95),3),
                       camera_feedback_max_ms=max(result['camera_feedback_ms'] for result in core_actions),
                       feedback_p95_ms=round(percentile([result['feedback_ms'] for result in core_actions],.95),3),
                       feedback_max_ms=max(result['feedback_ms'] for result in core_actions),
                       heartbeat_count=len(beats),heartbeat_mean_ms=round(statistics.mean(gaps),3) if gaps else 0,
                       heartbeat_p95_ms=round(percentile(gaps,.95),3),
                       heartbeat_max_ms=round(max(gaps,default=0),3),
                       timing_method='Tk Canvas idle paint callbacks; coherent-frame refinement',
                       raster_cache=cache_stats,terrain_cache=terrain_cache_stats,frame_cache=frame_cache,
                       marker_cache=marker_cache_stats,
                       simulation_clocks_unchanged=True)
        print('RESULTS '+json.dumps(summary),flush=True)
        if profiler is not None:
            profiler.disable()
            report = io.StringIO()
            pstats.Stats(profiler,stream=report).strip_dirs().sort_stats('cumulative').print_stats(24)
            print(report.getvalue(),flush=True)
        if args.output:
            with open(args.output,'w',encoding='utf-8') as destination:
                json.dump(dict(summary=summary,actions=results),destination,indent=2)
    finally:
        faulthandler.cancel_dump_traceback_later()
        active = False
        game.close_save_jobs()
        renderer = getattr(game,'_map_renderer',None)
        if hasattr(game,'map_zoom'): game.close_map_render()
        if renderer is not None: renderer.executor.shutdown(wait=True,cancel_futures=False)
        root.destroy()
        gc.collect()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--width',type=int,default=3840)
    parser.add_argument('--height',type=int,default=2160)
    parser.add_argument('--steps',type=int,default=12)
    parser.add_argument('--settlements',type=int,default=15)
    parser.add_argument('--world-size',type=int,default=16000)
    parser.add_argument('--whole-world',action='store_true',help='Include zooming out to the entire world.')
    parser.add_argument('--output',help='Optional JSON report path.')
    parser.add_argument('--profile',action='store_true',help='Profile the Tk thread during camera interaction.')
    parser.add_argument('--frontier',action='store_true',help='Also measure exact local terrain near a regional wall.')
    run(parser.parse_args())
