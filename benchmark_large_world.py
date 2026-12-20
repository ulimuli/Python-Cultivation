"""Run the real large-world GUI, economy and save stack without showing a window."""
import json
import tempfile
from pathlib import Path
import time
import tkinter as tk
from collections import Counter
from unittest.mock import patch

from economy import DAY
from main import Game
from map_modes import WorldEconomy
from saves import capture, validate, read_save, write_save
from benchmark_npc_performance import total_stones as coins
from world_view import overview


def timed(label, action):
    started = time.perf_counter()
    result = action()
    print(f'{label}: {time.perf_counter()-started:.3f}s', flush=True)
    return result


def run():
    root = tk.Tk(); root.withdraw()
    game = Game(); clone = None
    try:
        with patch('location.WorldEconomy', side_effect=lambda seed, generation:
                   WorldEconomy(184, generation)):
            timed('New world startup', lambda: game.window(False, root=root))
        local = game.loc_sys; geo = local.world_economy.geography
        regions = Counter(geo.region(coord)['major_region'] for coord in geo.settlements)
        print(f'World: {geo.width}x{geo.height}; settlements {len(geo.settlements)}; '
              f'cities {len(local.caravans.hubs)}; routes {len(local.caravans.routes)}', flush=True)
        print(f'Settlements by region: {dict(regions)}', flush=True)
        print(f'Ordinary home village: {game.cur_loc not in local.world_economy.hubs}', flush=True)
        cells = timed('Whole-world overview', lambda: overview(local.world_economy,
            game.current_map.terrain, game.cur_loc, markers=local.caravans.markers()))
        print(f'Overview settlements visible: {sum(cell[0] in "V@*" for row in cells for cell in row)}', flush=True)
        game.map_mode.set('Production')
        timed('First production map', game.change_map_mode)
        timed('Cached production map', game.change_map_mode)
        before = coins(local)
        timed('Two days of world simulation', lambda: game.dtime(2*DAY,
            stop_for_contract=False, stop_for_gu=False, trading=False))
        print(f'Caravans dispatched: {len(local.caravans.shipments)}; '
              f'stone change: {coins(local)-before:.9f}', flush=True)
        snapshot = timed('Capture', lambda: capture(game))
        timed('Validate save', lambda: validate(snapshot))
        print(f'Save JSON: {len(json.dumps(snapshot).encode())/1_000_000:.3f}MB', flush=True)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'world.json'
            timed('Compressed atomic disk save',lambda:write_save(path,snapshot))
            print(f'Save on disk: {path.stat().st_size/1_000_000:.3f}MB',flush=True)
            loaded = timed('Read and validate disk save',lambda:read_save(path))
            assert loaded == snapshot
        clone_root = tk.Tk(); clone_root.withdraw(); clone = Game()
        timed('Load saved world', lambda: clone.window(False, root=clone_root, snapshot=snapshot))
        assert capture(clone) == snapshot or (
            clone.current_map.terrain.descriptor() == game.current_map.terrain.descriptor()
            and clone.loc_sys.caravans.to_state() == local.caravans.to_state()
            and clone.gu.to_state() == game.gu.to_state())
        assert abs(coins(clone.loc_sys)-coins(local)) < .000001
        print('Round trip preserved terrain, Gu, caravan ledger and stones.', flush=True)
    finally:
        root.destroy()
        if clone is not None:
            clone.root.destroy()


if __name__ == '__main__':
    run()
