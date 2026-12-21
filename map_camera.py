"""Zoom a letter camera through local terrain and continent-sized views."""
import math

from map_zoom import MapZoom


class CameraZoom(MapZoom):
    def __init__(self, text, game, callback=None, *, initial_size=12):
        self.game = game
        super().__init__(text, initial_size=initial_size, callback=callback)
        self.level = self.initial_size
        self.scale = 1
        self._wheel_job = None
        self._wheel_level = None
        self._wheel_pointer = None
        text._map_zoom_controller = self

    def set_level(self, level, anchor=None, deferred=False):
        self.cancel_pending()
        terrain = getattr(getattr(self.game,'current_map',None),'terrain',None)
        if not getattr(terrain,'is_chunked',False):
            self.level,self.scale = self._clamp(level),1
            return super().set_size(self.level,anchor)
        level = max(self.game.map_min_zoom_level(self.minimum),min(self.maximum,int(level)))
        size = max(self.minimum,level)
        scale = 2**max(0,self.minimum-level)
        if (size,scale) == (self.size,self.scale):
            return self.size
        if not hasattr(self.text,'preview'):
            self.text.update_idletasks()
        position = anchor or (self.text.winfo_width()/2,self.text.winfo_height()/2)
        view = self.game.display_map_viewport()
        world = None if view is None else view.coord_from_index(
            self.text.index(f'@{int(position[0])},{int(position[1])}'))
        self.level,self.size,self.scale = level,size,scale
        self.font.configure(size=size)
        if not hasattr(self.text,'preview'):
            self.text.update_idletasks()
        self.game.fit_map_view(scale=scale,anchor=world,pointer=position,deferred=deferred)
        if self.callback is not None:
            self.callback(size)
        return size

    def set_size(self, size, anchor=None):
        return self.set_level(self._clamp(size),anchor)

    def handle(self, event):
        button = getattr(event,'num',None)
        delta = getattr(event,'delta',0) or 0
        if button in (4,5):
            steps = 1 if button == 4 else -1
        elif delta:
            steps = min(4,max(1,math.ceil(abs(delta)/120)))*(1 if delta > 0 else -1)
        else:
            return 'break'
        terrain = getattr(getattr(self.game,'current_map',None),'terrain',None)
        if not getattr(terrain,'is_chunked',False):
            self.set_level(self.level+steps,(event.x,event.y))
            return 'break'
        # A queued resize would move the anchor between the wheel event and
        # its callback. The zoom operation already recomputes the panel size.
        if getattr(self.game,'_map_resize_job',None) is not None:
            self.game.cancel_map_resize()
        self._wheel_level = (self.level if self._wheel_level is None else self._wheel_level)+steps
        self._wheel_pointer = event.x,event.y
        if self._wheel_job is not None: self.text.after_cancel(self._wheel_job)
        # Camera feedback waits at most one short event batch, rather than
        # delaying the camera until expensive terrain preparation is ready.
        self._wheel_job = self.text.after(8,self._flush_wheel)
        return 'break'

    def _flush_wheel(self):
        level,pointer = self._wheel_level,self._wheel_pointer
        self._wheel_job = None
        self._wheel_level = None
        self.set_level(level,pointer,deferred=True)

    def cancel_pending(self):
        if self._wheel_job is not None:
            self.text.after_cancel(self._wheel_job)
            self._wheel_job = None
        self._wheel_level = None

    def reset(self):
        return self.set_level(self.initial_size)
