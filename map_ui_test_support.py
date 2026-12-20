"""Pump the actual Tk event loop until the latest camera frame is installed."""
import time


def wait_for_map(game, timeout=30):
    deadline = time.monotonic()+timeout
    while time.monotonic() < deadline:
        game.root.update()
        if not (game.map_zoom._wheel_job or game._map_resize_job
                or game._map_frame_pending or game._map_render_future):
            return
        time.sleep(.005)
    raise AssertionError('Latest map frame did not finish')
