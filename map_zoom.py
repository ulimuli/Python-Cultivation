"""Mouse-wheel magnification for letter maps without changing their grid."""
import math
import tkinter.font as tkfont


class MapZoom:
    """Keep a Text map's font and scroll position independent of its content."""

    def __init__(self, text, initial_size=12, callback=None, minimum=6, maximum=32):
        if not 1 <= minimum <= maximum:
            raise ValueError('Invalid map zoom limits.')
        self.text = text
        self.minimum, self.maximum = minimum, maximum
        self.initial_size = self._clamp(initial_size)
        self.callback = callback
        self.font = tkfont.Font(root=text, family='Courier New', size=self.initial_size)
        text.configure(font=self.font, wrap='none')
        self.size = self.initial_size
        for sequence in ('<Control-MouseWheel>', '<Control-Button-4>', '<Control-Button-5>'):
            text.bind(sequence, self.handle, add='+')

    def _clamp(self, size):
        return max(self.minimum, min(self.maximum, int(size)))

    def _anchor(self, position):
        x, y = position
        index = self.text.index(f'@{int(x)},{int(y)}')
        box = self.text.bbox(index)
        if box is None:
            return None
        bx, by, width, height = box
        return index, x, y, (x-bx)/max(1, width), (y-by)/max(1, height)

    def _restore_anchor(self, anchor):
        if hasattr(self.text,'preview'):
            return
        if anchor is None:
            return
        index, x, y, fx, fy = anchor
        self.text.see(index)
        if not hasattr(self.text,'preview'):
            self.text.update_idletasks()
        box = self.text.bbox(index)
        if box is None:
            return
        bx, by, width, height = box
        # Text supports pixel vertical scrolling. Horizontal scrolling uses a
        # fraction of the full text width, inferred from its visible fraction.
        self.text.yview_scroll(round(by + fy*height-y), 'pixels')
        first, last = self.text.xview()
        if last-first < 1 and last > first:
            inset = (int(self.text.cget('borderwidth')) +
                     int(self.text.cget('highlightthickness')) +
                     int(self.text.cget('padx')))
            visible_width = max(1, self.text.winfo_width()-2*inset)
            full_width = visible_width/(last-first)
            self.text.xview_moveto(first+(bx+fx*width-x)/full_width)

    def set_size(self, size, anchor=None):
        """Set a bounded font size, preserving the tile at a viewport position."""
        size = self._clamp(size)
        if size == self.size:
            return self.size
        if not hasattr(self.text,'preview'):
            self.text.update_idletasks()
        position = anchor or (self.text.winfo_width()/2, self.text.winfo_height()/2)
        captured = self._anchor(position)
        self.size = size
        self.font.configure(size=size)
        if not hasattr(self.text,'preview'):
            self.text.update_idletasks()
        self._restore_anchor(captured)
        if self.callback is not None:
            self.callback(size)
        return self.size

    def handle(self, event):
        """Consume Ctrl-wheel only; ordinary wheel scrolling stays untouched."""
        button = getattr(event, 'num', None)
        delta = getattr(event, 'delta', 0) or 0
        if button in (4, 5):
            steps = 1 if button == 4 else -1
        elif delta:
            steps = min(4, max(1, math.ceil(abs(delta)/120)))
            steps *= 1 if delta > 0 else -1
        else:
            return 'break'
        self.set_size(self.size+steps, (event.x, event.y))
        return 'break'

    def reset(self):
        return self.set_size(self.initial_size)

    def fit(self, width_cols, height_rows):
        """Choose the largest allowed font that fits a grid in this widget."""
        if width_cols < 1 or height_rows < 1:
            raise ValueError('Map dimensions must be positive.')
        self.text.update_idletasks()
        if self.text.winfo_width() <= 1 or self.text.winfo_height() <= 1:
            return self.size
        border = int(self.text.cget('borderwidth'))+int(self.text.cget('highlightthickness'))
        width = self.text.winfo_width()-2*(border+int(self.text.cget('padx')))
        height = self.text.winfo_height()-2*(border+int(self.text.cget('pady')))
        probe = tkfont.Font(root=self.text, font=self.font)
        best = self.minimum
        for size in range(self.minimum, self.maximum+1):
            probe.configure(size=size)
            if probe.measure('M')*width_cols > width or probe.metrics('linespace')*height_rows > height:
                break
            best = size
        return self.set_size(best)


def attach_zoom(text, initial_size=12, callback=None, **limits):
    """Attach once, retaining the current magnification across map redraws."""
    controller = getattr(text, '_map_zoom_controller', None)
    if controller is None:
        controller = MapZoom(text, initial_size, callback, **limits)
        text._map_zoom_controller = controller
    elif callback is not None:
        controller.callback = callback
    return controller
