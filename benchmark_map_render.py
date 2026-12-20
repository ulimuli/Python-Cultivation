"""Measure the real letter-map renderer without advancing village simulation.

Example: python -u benchmark_map_render.py --width 3840 --height 2160 --profile
This creates 15 fully initialized settlements in the normal 16,000-tile world,
so the benchmark measures drawing, rather than large-world startup or ticking.
"""
import argparse
import cProfile
import io
import json
import math
import pstats
import time
import tkinter as tk
from unittest.mock import patch

from main import Game
from mao_generator import Map_generator
from map_modes import WorldEconomy
from world_view import overview
from map_ui_test_support import wait_for_map


def clocks(game):
    local = game.loc_sys
    return (game.cur_loc, local.economy_time,
            tuple((coord, market.last_day, market.population.day,
                   market.resident_gu.day)
                  for coord, tribes in sorted(local.tiles_col.items())
                  for market in (tribe['market'] for tribe in tribes)),
            tuple(sorted((key, record['last_day'])
                         for key, record in game.gu.state['markets'].items())))


def measured(label, callback, profile=False):
    profiler = cProfile.Profile() if profile else None
    started = time.perf_counter()
    if profiler is not None:
        profiler.enable()
    result = callback()
    if profiler is not None:
        profiler.disable()
    seconds = time.perf_counter()-started
    print(f'{label}: {seconds:.6f}s', flush=True)
    if profiler is not None:
        report = io.StringIO()
        pstats.Stats(profiler, stream=report).strip_dirs().sort_stats('cumulative').print_stats(24)
        print(report.getvalue(), flush=True)
    return result, seconds


def clear_terrain_caches(terrain):
    terrain._chunks.clear()
    for owner, name in ((terrain, 'native_tile'), (terrain.layout, 'region'),
                        (terrain.layout, '_border'), (terrain.layout, 'is_wall')):
        method = getattr(owner, name)
        if hasattr(method, 'cache_clear'):
            method.cache_clear()


def run(args):
    root = tk.Tk()
    root.withdraw()
    game = Game()
    results = []
    try:
        factory = lambda **kwargs: Map_generator(settlements=args.settlements, **kwargs)
        with patch('location.WorldEconomy', side_effect=lambda seed, generation: WorldEconomy(143, 7)), \
                patch('main.Map_generator', side_effect=factory):
            measured('Startup (excluded from render timings)', lambda: game.window(False, root=root))
        root.geometry(f'{args.width}x{args.height}+0+0')
        root.deiconify()
        wait_for_map(game)
        game.cancel_map_resize()
        initial = clocks(game)
        terrain = game.current_map.terrain
        cases = [('font12-local', 12, 1), ('font6-local', 6, 1),
                 ('font6-scale2', 6, 2), ('font6-world', 6, 256),
                 ('font12-world', 12, 256)]
        if args.case != 'all':
            cases = [case for case in cases if case[0] == args.case]
        for name, font_size, scale in cases:
            print(f'\nCASE {name}', flush=True)
            game.map_zoom.font.configure(size=font_size)
            game.map_zoom.size, game.map_zoom.scale = font_size, scale
            game.map_zoom.level = font_size-int(math.log2(scale))
            root.update_idletasks()
            game.cancel_map_resize()
            width, height = game.map_cell_capacity()
            view = game.map_viewport
            view.resize(width, height, anchor=game.current_map.player_pos, scale=scale)
            game.layer_cache.clear()
            game._map_base_previous = None
            game._map_rendered_key = None
            clear_terrain_caches(terrain)
            print(f'Widget {game.map.winfo_width()}x{game.map.winfo_height()}; '
                  f'letters {view.width}x{view.height}; bounds {view.bounds}', flush=True)
            reference_seconds = None
            if args.direct_reference:
                # This deliberately bypasses the GUI's bounded distant-ground
                # budget. It is a reference workload, not the current UI path.
                _, reference_seconds = measured('Direct full-resolution overview reference', lambda: overview(
                    game.loc_sys.world_economy, terrain, None, game.map_mode.get(),
                    game.map_goods.get(), width=view.width, height=view.height,
                    bounds=view.bounds), args.profile)
                clear_terrain_caches(terrain)
            _, cold_seconds = measured('Actual cold Game.render_map (terrain + Tk)',
                                       lambda: (game.render_map(center=False),wait_for_map(game)),args.profile)
            _, cached_seconds = measured('Actual cached Game.render_map',
                                         lambda: (game.render_map(center=False),wait_for_map(game)),args.profile)
            _, marker_seconds = measured('Unchanged caravan markers x3', lambda: [
                (game.update_caravan_markers(), wait_for_map(game)) for _ in range(3)], args.profile)
            _, pan_seconds = measured('Actual pan 4 rows (reuse overlap)',
                                      lambda:(game.pan_map(4),wait_for_map(game)),args.profile)
            zoom_seconds = submission_seconds = None
            heartbeat_count = install_count = None
            if args.zoom_roundtrip and name == 'font6-scale2':
                # Genuine event bursts must coalesce before font layout and
                # background terrain preparation. Count final UI installations.
                beats = []
                active = True
                def heartbeat():
                    if active:
                        beats.append(time.perf_counter())
                        root.after(10,heartbeat)
                root.after(10,heartbeat)
                with patch.object(game,'install_map_frame',wraps=game.install_map_frame) as install:
                    started = time.perf_counter()
                    for _ in range(8):
                        game.map.event_generate('<Control-MouseWheel>',delta=-120,x=300,y=250)
                    submission_seconds = time.perf_counter()-started
                    print(f'Queued burst callbacks: {submission_seconds:.6f}s',flush=True)
                    wait_for_map(game)
                    zoom_seconds = time.perf_counter()-started
                    install_count = install.call_count
                    assert install_count == 1, f'Wheel burst installed {install_count} frames, expected one.'
                active = False
                heartbeat_count = len(beats)
                print(f'Wheel burst latest frame: {zoom_seconds:.6f}s; '
                      f'installations {install_count}; GUI heartbeats {heartbeat_count}; '
                      f'longest gap {max((b-a for a,b in zip(beats,beats[1:])),default=0):.6f}s',flush=True)
                assert heartbeat_count >= 3, 'Background rendering blocked the GUI heartbeat.'
            assert clocks(game) == initial, 'Rendering unexpectedly advanced village or player clocks.'
            results.append({'case': name, 'font_size': font_size, 'scale': scale,
                            'letters': [view.width, view.height],
                            'direct_reference_seconds': reference_seconds,
                            'cold_actual_seconds': cold_seconds,'cached_actual_seconds':cached_seconds,
                            'marker_refresh_mean_seconds': marker_seconds/3,
                            'pan_seconds':pan_seconds,'wheel_burst_seconds': zoom_seconds,
                            'wheel_submission_seconds':submission_seconds,
                            'wheel_installations':install_count,'heartbeat_count':heartbeat_count})
        print('\nRESULTS '+json.dumps(results), flush=True)
        print('All settlement, resident Gu, shop and player clocks unchanged.', flush=True)
    finally:
        game.close_save_jobs()
        renderer = game._map_renderer
        game.close_map_render()
        if renderer is not None: renderer.executor.shutdown(wait=True,cancel_futures=False)
        root.destroy()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--width', type=int, default=3840)
    parser.add_argument('--height', type=int, default=2160)
    parser.add_argument('--settlements', type=int, default=15)
    parser.add_argument('--profile', action='store_true')
    parser.add_argument('--direct-reference', action='store_true',
                        help='Also measure direct full-resolution sampling, which bypasses the GUI preview budget.')
    parser.add_argument('--zoom-roundtrip', action='store_true',
                        help='Also measure an eight-event Ctrl-wheel burst and GUI heartbeat at font6-scale2.')
    parser.add_argument('--case', choices=('all', 'font12-local', 'font6-local',
                                         'font6-scale2', 'font6-world', 'font12-world'),
                        default='all')
    run(parser.parse_args())
