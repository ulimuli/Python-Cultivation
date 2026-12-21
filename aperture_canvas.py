"""Small retained-mode drawing of a mortal aperture, independent of Gu count."""
from dataclasses import dataclass
import math
import tkinter as tk

from ui_theme import mix


from cultivation import realm
DEFAULT_PALETTE = dict(bg='#111c18', panel='#1b2922', fg='#e5e4d3',
                       muted='#aab8a8', border='#415346', accent='#ceb37b')


@dataclass(frozen=True, slots=True)
class SeaGeometry:
    cx: float
    cy: float
    radius: float
    level: float
    water_y: float
    left: float
    right: float

    @property
    def bounds(self):
        return (self.cx-self.radius, self.cy-self.radius,
                self.cx+self.radius, self.cy+self.radius)


def sea_geometry(width, height, level):
    """Absolute aperture height; aptitude never normalizes the sea percentage."""
    radius = max(4.0, min((width-56)/2, (height-50)/2))
    cx, cy = width/2, height/2
    level = max(0.0, min(100.0, float(level)))
    water_y = cy+radius-2*radius*level/100
    half = math.sqrt(max(0.0, radius*radius-(water_y-cy)**2))
    return SeaGeometry(cx, cy, radius, level, water_y, cx-half, cx+half)


def _segment(g, level, phase=0.0, amplitude=0.0):
    """Water surface and the enclosed lower circular segment, in canvas order."""
    level = max(0.0, min(100.0, level))
    if level <= 0:
        return ()
    y = g.cy+g.radius-2*g.radius*level/100
    angle = math.asin(max(-1.0, min(1.0, (y-g.cy)/g.radius)))
    half = math.sqrt(max(0.0, g.radius*g.radius-(y-g.cy)**2))
    points = []
    for index in range(33):
        t = index/32
        # Taper the ripple to zero at the membrane, so nothing leaks outside.
        wave = amplitude*math.sin(t*math.tau*2+phase)*math.sin(t*math.pi)
        points.extend((g.cx-half+2*half*t, y+wave))
    for index in range(1, 49):
        a = angle+(math.pi-2*angle)*index/48
        points.extend((g.cx+g.radius*math.cos(a), g.cy+g.radius*math.sin(a)))
    return tuple(points)


def _band(g, top, bottom):
    """A horizontal strip clipped to a circular interior."""
    top = max(g.cy-g.radius, top)
    bottom = min(g.cy+g.radius, bottom)
    if bottom <= top:
        return ()
    left, right = [], []
    for index in range(9):
        y = top+(bottom-top)*index/8
        half = math.sqrt(max(0.0, g.radius*g.radius-(y-g.cy)**2))
        left.extend((g.cx-half, y)); right[0:0] = (g.cx+half, y)
    return tuple(left+right)


class ApertureCanvas(tk.Canvas):
    """Fixed item pool, debounced resizing and optional low-rate surface ripples.

    There are no image assets, Gu lookups or per-Gu canvas items. Geometry and
    color changes are local to the widget; animation only moves the sea surface.
    """
    FRAME_MS = 100

    def __init__(self, parent, **kwargs):
        kwargs.setdefault('width', 430)
        kwargs.setdefault('height', 460)
        kwargs.setdefault('highlightthickness', 0)
        kwargs.setdefault('borderwidth', 0)
        super().__init__(parent, **kwargs)
        self._gu_ui_canvas = True
        self._preserve_palette = True
        self._closed = False
        self._animation_job = self._resize_job = None
        self._phase = 0.0
        self._palette_override = None
        self._palette = dict(DEFAULT_PALETTE)
        self.state = dict(essence=0.0, enriched=0.0, capacity=0.0,
                          rank=1, stage=0, awakened=False, animate=True)
        self.geometry = sea_geometry(430, 460, 0)
        self._items = {}
        self._items['frame_rim'] = self.create_oval(0, 0, 1, 1, tags=('wall',))
        self._items['outer'] = self.create_oval(0, 0, 1, 1, tags=('wall',))
        self._items['bevel_top'] = self.create_arc(0,0,1,1,start=40,extent=150,style='arc',width=2,tags=('wall',))
        self._items['bevel_bottom'] = self.create_arc(0,0,1,1,start=220,extent=130,style='arc',width=2,tags=('wall',))
        self._items['interior'] = self.create_oval(0, 0, 1, 1, tags=('interior',))
        self._items['sea'] = self.create_polygon(0, 0, 1, 1, outline='', tags=('sea',))
        self._items['bands'] = tuple(self.create_polygon(0, 0, 1, 1, outline='', tags=('sea',))
                                     for _ in range(48))
        self._items['enriched'] = self.create_polygon(0, 0, 1, 1, outline='', tags=('sea', 'enriched'))
        self._items['surface'] = self.create_line(0, 0, 1, 1, tags=('surface',), width=1.5)
        self._items['ordinary_surface'] = self.create_line(0, 0, 1, 1, tags=('surface', 'enriched'), width=1)
        self._items['capacity'] = self.create_line(0, 0, 1, 1, dash=(4, 5), tags=('capacity',))
        self._items['capacity_plate'] = self.create_rectangle(0,0,1,1,width=0,tags=('capacity',))
        self._items['capacity_label'] = self.create_text(0, 0, anchor='center', tags=('capacity',))
        self._items['rim'] = self.create_oval(0, 0, 1, 1, tags=('wall',))
        self._items['inner_rim'] = self.create_oval(0, 0, 1, 1, tags=('wall',))
        self._items['facets'] = tuple(self.create_line(0, 0, 1, 1, tags=('wall',)) for _ in range(12))
        self._items['empty'] = self.create_text(0, 0, tags=('empty',))
        self.bind('<Configure>', self._resized, add='+')
        self.bind('<Map>', self._mapped, add='+')
        self.bind('<Unmap>', self._unmapped, add='+')
        self.bind('<Destroy>', self._destroyed, add='+')
        self.bind('<<ThemeChanged>>', self._resized, add='+')
        self._redraw()

    def set_state(self, *, essence, capacity, rank=1, stage=0, enriched=0,
                  awakened=True, palette=None, animate=True):
        """Display a read-only snapshot; no game or inventory objects retained."""
        capacity = max(0.0, min(100.0, float(capacity))) if awakened else 0.0
        ordinary = max(0.0, min(capacity, float(essence))) if awakened else 0.0
        enriched = max(0.0, min(capacity-ordinary, float(enriched))) if awakened else 0.0
        state = dict(essence=ordinary, enriched=enriched, capacity=capacity,
                     rank=max(1,min(5,int(rank))),stage=max(0,min(3,int(stage))),
                     awakened=bool(awakened),animate=bool(animate))
        colors = dict(palette) if palette is not None else None
        if state == self.state and colors == self._palette_override:
            return
        self.state,self._palette_override = state,colors
        self._redraw()
        self._sync_animation()

    def _apply_gu_theme(self, colors):
        """Explicit restyle hook for the existing settings/theme owner."""
        self._palette_override = dict(colors)
        self._redraw()

    apply_palette = _apply_gu_theme

    def _font(self, title=False):
        name = 'GuTitle' if title else 'GuSmall'
        names = self.tk.splitlist(self.tk.call('font', 'names'))
        return name if name in names else ('Segoe UI', 13 if title else 9)

    def _colors(self):
        theme = getattr(self.winfo_toplevel(), '_gu_theme', None)
        colors = dict(DEFAULT_PALETTE)
        colors.update(self._palette_override or getattr(theme, 'colors', {}))
        self._palette = colors
        return colors

    def _resized(self, event=None):
        if self._closed:
            return
        self._cancel('_resize_job')
        self._resize_job = self.after(45, self._finish_resize)

    def _finish_resize(self):
        self._resize_job = None
        self._redraw()
        self._sync_animation()

    def _mapped(self, event=None):
        self._redraw()
        self._sync_animation()

    def _unmapped(self, event=None):
        self._cancel('_animation_job')

    def _cancel(self, attribute):
        job = getattr(self, attribute, None)
        if job is not None:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass
            setattr(self, attribute, None)

    def _destroyed(self, event):
        if event.widget is self:
            self._closed = True
            self._cancel('_animation_job')
            self._cancel('_resize_job')

    def _animate(self):
        return (not self._closed and self.state['animate'] and self.state['awakened']
                and 0 < self.state['essence']+self.state['enriched'] < 100
                and self.winfo_viewable())

    def _sync_animation(self):
        if self._animate():
            if self._animation_job is None:
                self._animation_job = self.after(self.FRAME_MS, self._tick)
        else:
            self._cancel('_animation_job')

    def _tick(self):
        self._animation_job = None
        if not self._animate():
            return
        self._phase += .16
        self._draw_surface()
        self._sync_animation()

    def _polygon(self, ident, points, **options):
        if not points:
            self.itemconfigure(ident, state='hidden')
        else:
            self.coords(ident, *points)
            self.itemconfigure(ident, state='normal', **options)

    def _draw_surface(self):
        state, g, c = self.state, self.geometry, self._palette
        ordinary, enriched = state['essence'], state['enriched']
        level = ordinary+enriched
        if level <= 0:
            for name in ('sea', 'surface', 'ordinary_surface', 'enriched'):
                self.itemconfigure(self._items[name], state='hidden')
            return
        amplitude = min(1.6, g.radius*.006, max(0, min(level, 100-level)*.2))
        points = _segment(g, level, self._phase, amplitude)
        self._polygon(self._items['sea'], points)
        line = points[:66]
        self.coords(self._items['surface'], *line)
        self.itemconfigure(self._items['surface'], state='normal',
                           fill=mix(realm((state['rank']-1)*4+state['stage']+1).color, c['fg'], .48))
        if enriched > 0:
            # A clipped strip: upper enriched essence sits above ordinary sea.
            top, bottom = g.water_y, g.cy+g.radius-2*g.radius*ordinary/100
            self._polygon(self._items['enriched'], _band(g, top, bottom),
                          fill=mix(realm((state['rank']-1)*4+state['stage']+1).color, '#fff0ba', .48))
            base = _segment(g, ordinary, self._phase+.6, amplitude*.45)
            if base:
                self.coords(self._items['ordinary_surface'], *base[:66])
                self.itemconfigure(self._items['ordinary_surface'], state='normal',
                                   fill=mix(realm((state['rank']-1)*4+state['stage']+1).color, '#fff0ba', .6))
            else:
                self.itemconfigure(self._items['ordinary_surface'], state='hidden')
        else:
            self.itemconfigure(self._items['enriched'], state='hidden')
            self.itemconfigure(self._items['ordinary_surface'], state='hidden')

    def _redraw(self):
        if self._closed:
            return
        width = self.winfo_width() if self.winfo_width() > 1 else int(self.cget('width'))
        height = self.winfo_height() if self.winfo_height() > 1 else int(self.cget('height'))
        c, state = self._colors(), self.state
        self.configure(background=c['bg'])
        level = state['essence']+state['enriched']
        g = self.geometry = sea_geometry(width, height, level)
        x0, y0, x1, y1 = g.bounds
        sea = realm((state['rank']-1)*4+state['stage']+1).color
        self.coords(self._items['frame_rim'], x0-11, y0-11, x1+11, y1+11)
        self.itemconfigure(self._items['frame_rim'], fill=mix(c['bg'],c['accent'],.14),
                           outline=mix(c['panel'], c['accent'], .24), width=1)
        self.coords(self._items['outer'], x0-7, y0-7, x1+7, y1+7)
        self.itemconfigure(self._items['outer'], fill=mix(c['bg'],c['accent'],.26), outline=mix(c['panel'], c['accent'], .58), width=1)
        for name,color in (('bevel_top',mix(c['accent'],c['fg'],.16)),
                           ('bevel_bottom',mix(c['accent'],c['bg'],.78))):
            self.coords(self._items[name],x0-9,y0-9,x1+9,y1+9)
            self.itemconfigure(self._items[name],outline=color)
        self.coords(self._items['interior'], *g.bounds)
        self.itemconfigure(self._items['interior'], fill=c['bg'], outline='')
        self.itemconfigure(self._items['sea'], fill=mix(sea, '#14382d', .55))
        bands = len(self._items['bands'])
        for index, item in enumerate(self._items['bands']):
            top = max(g.water_y+2, y0+(2*g.radius)*index/bands)
            bottom = y0+(2*g.radius)*(index+1)/bands
            self._polygon(item, _band(g, top, bottom) if level else (),
                          fill=mix(sea, '#10211e', .36+.42*index/(bands-1)))
        self._draw_surface()
        cap = sea_geometry(width, height, state['capacity'])
        guide = self._items['capacity']; label = self._items['capacity_label']
        plate = self._items['capacity_plate']
        if state['awakened'] and state['capacity'] > 0:
            self.coords(guide, cap.left+2, cap.water_y, cap.right-2, cap.water_y)
            self.itemconfigure(guide, state='normal', fill=mix(c['muted'], c['bg'], .2))
            font = self._font()
            line_height = int(self.tk.call('font','metrics',font,'-linespace'))
            label_y = cap.water_y-line_height/2-6
            if label_y-line_height/2<2:label_y = cap.water_y+line_height/2+6
            self.coords(label, g.cx, label_y)
            self.itemconfigure(label, state='normal', text=f"{state['capacity']:g}% {'aptitude limit' if g.radius>=160 else 'limit'}",
                               font=font, fill=c['muted'])
            box = self.bbox(label)
            self.coords(plate,box[0]-5,box[1]-2,box[2]+5,box[3]+2)
            self.itemconfigure(plate,state='normal',fill=c['bg'])
        else:
            for item in (guide,label,plate):self.itemconfigure(item,state='hidden')
        stage = state['stage']
        rim = (mix(c['fg'], sea, .28), mix(sea, c['fg'], .42), c['muted'], mix(sea, c['fg'], .65))[stage]
        self.coords(self._items['rim'], *g.bounds)
        self.itemconfigure(self._items['rim'], fill='', outline=rim if state['awakened'] else c['border'],
                           width=(1.6, 2, 3.5, 2)[stage], dash=() if state['awakened'] else (3, 6))
        self.coords(self._items['inner_rim'], x0+4, y0+4, x1-4, y1-4)
        self.itemconfigure(self._items['inner_rim'], fill='', outline=mix(c['bg'], rim, .3),
                           width=1, state='normal' if state['awakened'] else 'hidden')
        for index, item in enumerate(self._items['facets']):
            angle = index*math.tau/12
            if stage == 2:
                points = (g.cx+(g.radius-5)*math.cos(angle), g.cy+(g.radius-5)*math.sin(angle),
                          g.cx+(g.radius+1)*math.cos(angle), g.cy+(g.radius+1)*math.sin(angle))
            else:
                following = angle+math.tau/12
                points = (g.cx+(g.radius-2)*math.cos(angle), g.cy+(g.radius-2)*math.sin(angle),
                          g.cx+(g.radius-2)*math.cos(following), g.cy+(g.radius-2)*math.sin(following))
            self.coords(item, *points)
            self.itemconfigure(item, fill=rim, width=1,
                               state='normal' if state['awakened'] and stage >= 2 else 'hidden')
        self.coords(self._items['empty'], g.cx, g.cy-g.radius*.2)
        self.itemconfigure(self._items['empty'], text='Awaiting awakening' if not state['awakened'] else 'Sea depleted',
                           fill=c['muted'], font=self._font(title=True),
                           state='normal' if not state['awakened'] or not level else 'hidden')
