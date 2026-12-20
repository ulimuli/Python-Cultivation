"""A letter map drawn as bitmap tiles, with a small Text-compatible adapter.

The terrain is still a grid of colored Courier letters. NumPy assembles the
glyph atlas in native code and Canvas moves a handful of images while the
next terrain frame is prepared. No Tk objects are constructed by workers.
"""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
import math
import os
import re
from threading import Event
import time
import tkinter as tk
import tkinter.font as tkfont

from runtime_dependencies import ensure_renderer

ensure_renderer()
import numpy as np
from PIL import Image, ImageColor, ImageDraw, ImageFont, ImageTk


def _prepare_bitmap(cells, font_spec, cancel):
    """Pure worker function: its inputs and results contain no Tk objects."""
    def checkpoint():
        if cancel.is_set():
            return True
        return False
    columns = len(cells[0]) if cells else 0
    styles, identifiers, colors = {}, [], {}
    for row in cells:
        if checkpoint():
            return None
        if len(row) != columns:
            raise ValueError('Map cells must form a rectangular grid.')
        for cell in row:
            glyph, color = cell[:2]
            if not isinstance(glyph, str) or len(glyph) != 1 or glyph in '\r\n':
                raise ValueError('Map cells need one non-newline letter and a color.')
            style = glyph, color
            identifier = styles.get(style)
            if identifier is None:
                identifier = len(styles)
                styles[style] = identifier
            identifiers.append(identifier)
    path, pixel_size, width, height, ascent, background = font_spec
    font = ImageFont.truetype(path, pixel_size) if path else ImageFont.load_default(size=pixel_size)
    glyphs = []
    for glyph, color in styles:
        if checkpoint():
            return None
        image = Image.new('RGB', (width, height), background)
        rgb = colors.get(color)
        if rgb is None:
            rgb = colors[color] = ImageColor.getrgb(color)
        ImageDraw.Draw(image).text((0, ascent), glyph, font=font, fill=rgb, anchor='ls')
        glyphs.append(np.asarray(image))
    if not identifiers:
        return cells, styles, glyphs, None, None, None
    codes = np.asarray(identifiers, dtype=np.uint32).reshape(len(cells), columns)
    raster = np.stack(glyphs)[codes].transpose(0, 2, 1, 3, 4).reshape(len(cells)*height, columns*width, 3)
    if checkpoint():
        return None
    return cells, styles, glyphs, codes, raster, Image.fromarray(raster)


def _prepare_projection(source, size, transform, background, cancel):
    if cancel.is_set():
        return None
    image = source.transform(size, Image.Transform.AFFINE, transform,
                             resample=Image.Resampling.NEAREST, fillcolor=background)
    return None if cancel.is_set() else image


def _drain_allocations(futures):
    for future in futures:
        try:
            future.result()
        except Exception:
            pass


class MapCanvas(tk.Canvas):
    """Rasterized map display; cell coordinates and highlight tags match Text.

    ``render_cells`` accepts the usual (letter, color, world coordinate) grid.
    ``preview`` immediately reprojects the last completed bitmap into a new
    camera. It does not calculate terrain or alter the completed cell grid.
    Cached raster tiles are bounded by both item count and pixel memory.
    """
    TILE_COLUMNS = 96
    TILE_ROWS = 24
    CACHE_BYTES = 32 * 1024 * 1024
    CACHE_TILES = 256
    UPLOAD_SECONDS = .006
    PREVIEW_PIXELS = 1920 * 1080

    def __init__(self, master=None, **kwargs):
        self._adapter = {
            'font': kwargs.pop('font', ('Courier New', 12)),
            'state': kwargs.pop('state', 'disabled'),
            'wrap': kwargs.pop('wrap', 'none'),
            'padx': kwargs.pop('padx', 1),
            'pady': kwargs.pop('pady', 1),
            'xscrollcommand': kwargs.pop('xscrollcommand', None),
            'yscrollcommand': kwargs.pop('yscrollcommand', None),
        }
        kwargs.setdefault('background', '#26302b')
        kwargs.setdefault('highlightthickness', 0)
        kwargs.setdefault('borderwidth', 0)
        super().__init__(master, **kwargs)
        self.root = self.winfo_toplevel()
        self.cells = []
        self._rows = self._columns = 0
        self._frame_rows = self._frame_columns = 0
        self._font_signature = None
        self._font_revision = 0
        self._glyphs = {}
        self._glyph_images = []
        self._atlas = None
        self._atlas_length = 0
        self._raster = None
        self._source_image = None
        self._codes = None
        self._tiles = {}
        self._tile_cache = OrderedDict()
        self._cache_bytes = 0
        self._preview_item = self._preview_photo = None
        self._preview_bounds = self._frame_bounds = None
        self._markers = {}
        self._marker_items = {}
        self._marker_photos = OrderedDict()
        self._tags = {}
        self._tag_order = []
        self._tag_cells = {}
        self._overlay_job = None
        self._closed = False
        self._async_worker = None
        self._async_future = None
        self._async_cancel = None
        self._async_poll_job = None
        self._async_upload_job = None
        self._async_poll_callback = None
        self._async_upload_callback = None
        self._async_uploads = []
        self._async_revision = 0
        self._raster_pending = False
        self._closed_future = None
        self._allocation_futures = []
        self._projection_cancel = None
        self._projection_future = None
        self._projection_poll_job = None
        self._projection_upload_job = None
        self._projection_poll_callback = None
        self._projection_upload_callback = None
        self._projection_uploads = []
        self._projection_tiles = []
        self._projection_revision = 0
        self._preview_pending = False
        self._preview_painted = True
        self._preview_size = None
        self._sync_font()
        self.bind('<Destroy>', self._destroyed, add='+')

    def configure(self, cnf=None, **kwargs):
        if isinstance(cnf, dict):
            kwargs = {**cnf, **kwargs}
            cnf = None
        if cnf is not None:
            return super().configure(cnf, **kwargs)
        for key in tuple(kwargs):
            if key in self._adapter:
                self._adapter[key] = kwargs.pop(key)
        result = super().configure(**kwargs)
        if hasattr(self, '_font_signature'):
            self._sync_font()
        return result

    config = configure

    def cget(self, key):
        return self._adapter[key] if key in self._adapter else super().cget(key)

    def _sync_font(self):
        font = tkfont.Font(root=self, font=self._adapter['font'])
        actual = font.actual()
        signature = (actual['family'], actual['size'], actual['weight'], actual['slant'],
                     font.measure('M'), font.metrics('linespace'), self.cget('background'))
        if signature == self._font_signature:
            return
        self._font_signature = signature
        self._font_revision += 1
        self.cell_width = max(1, font.measure('M'))
        self.cell_height = max(1, font.metrics('linespace'))
        self._ascent = font.metrics('ascent')
        size = actual['size']
        pixel_size = abs(size) if size < 0 else max(1, round(size * self.winfo_fpixels('1p')))
        windows_font = 'cour'
        if actual['weight'] == 'bold':
            windows_font += 'b'
        if actual['slant'] == 'italic':
            windows_font += 'i'
        candidates = (os.path.join(os.environ.get('WINDIR', r'C:\Windows'), 'Fonts', windows_font+'.ttf'),
                      'Courier New.ttf', 'DejaVuSansMono.ttf',
                      '/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf')
        self._pil_font = None
        self._font_path = None
        self._font_pixel_size = pixel_size
        for candidate in candidates:
            try:
                self._pil_font = ImageFont.truetype(candidate, pixel_size)
                self._font_path = candidate
                break
            except OSError:
                continue
        if self._pil_font is None:
            self._pil_font = ImageFont.load_default(size=pixel_size)
        self._glyphs.clear()
        self._glyph_images.clear()
        self._atlas = None
        self._atlas_length = 0
        self._tile_cache.clear()
        self._cache_bytes = 0

    def _inset(self):
        border = int(self.cget('borderwidth')) + int(self.cget('highlightthickness'))
        return border + int(self.cget('padx')), border + int(self.cget('pady'))

    def _color(self, color):
        if isinstance(color, str) and re.fullmatch(r'#[0-9a-fA-F]{6}', color):
            return tuple(int(color[i:i+2], 16) for i in (1, 3, 5))
        return tuple(value // 257 for value in self.winfo_rgb(color))

    def _glyph_id(self, glyph, color):
        key = glyph, color
        identifier = self._glyphs.get(key)
        if identifier is None:
            identifier = len(self._glyph_images)
            image = Image.new('RGB', (self.cell_width, self.cell_height), self._color(self.cget('background')))
            draw = ImageDraw.Draw(image)
            # A baseline anchor keeps the glyph in the same cell as Tk's font.
            draw.text((0, self._ascent), glyph, font=self._pil_font, fill=self._color(color), anchor='ls')
            self._glyph_images.append(np.asarray(image))
            self._glyphs[key] = identifier
        return identifier

    def _update_atlas(self):
        if self._atlas_length != len(self._glyph_images):
            self._atlas = np.stack(self._glyph_images)
            self._atlas_length = len(self._glyph_images)

    @staticmethod
    def _validate_cell(cell):
        if (len(cell) < 2 or not isinstance(cell[0], str) or len(cell[0]) != 1
                or cell[0] in '\n\r' or not isinstance(cell[1], str)):
            raise ValueError('Map cells need one non-newline letter and a color.')

    def render_cells(self, cells):
        """Install a completed grid in one vectorized raster assembly."""
        self.cancel_pending_raster()
        self._sync_font()
        columns = len(cells[0]) if cells else 0
        if any(len(row) != columns for row in cells):
            raise ValueError('Map cells must form a rectangular grid.')
        identifiers = []
        for row in cells:
            for cell in row:
                self._validate_cell(cell)
                identifiers.append(self._glyph_id(*cell[:2]))
        self.cells = [list(row) for row in cells]
        self._rows = self._frame_rows = len(cells)
        self._columns = self._frame_columns = columns
        self._frame_bounds = self._preview_bounds = None
        self._cancel_projection()
        self._clear_preview()
        self._preview_painted = True
        if not identifiers:
            self._codes = self._raster = self._source_image = None
            for item, _, _, _ in self._tiles.values():
                super().delete(item)
            self._tiles.clear()
            return
        self._update_atlas()
        self._codes = np.asarray(identifiers, dtype=np.uint32).reshape(self._rows, columns)
        # Indexing produces rows, columns, glyph-y, glyph-x, RGB. Put glyph-y
        # beside rows so reshaping produces a contiguous screen bitmap.
        self._raster = self._atlas[self._codes].transpose(0, 2, 1, 3, 4).reshape(
            self._rows*self.cell_height, columns*self.cell_width, 3)
        self._source_image = Image.fromarray(self._raster)
        self._install_tiles()
        self._tag_cells.clear()
        self._schedule_overlays()
        self._notify_scrollbars()

    def render_cells_async(self, cells, *, on_done=None, on_error=None):
        """Prepare a frame on a worker, then upload hidden tiles in short slices.

        The old frame remains visible until every new tile is ready. ``on_done``
        runs on Tk's thread after the coherent swap, so the camera, live
        markers and inspection coordinates can be committed together.
        """
        self.cancel_pending_raster()
        self._sync_font()
        if self._async_worker is None:
            self._async_worker = ThreadPoolExecutor(max_workers=2, thread_name_prefix='map-bitmap')
        self._raster_pending = True
        revision = self._async_revision
        font_revision = self._font_revision
        signature = self._font_signature
        snapshot = [tuple(row) for row in cells]
        font_spec = (self._font_path, self._font_pixel_size, self.cell_width,
                     self.cell_height, self._ascent, self._color(self.cget('background')))
        event = self._async_cancel = Event()
        future = self._async_future = self._submit_allocation(_prepare_bitmap, snapshot, font_spec, event)

        def poll():
            self._async_poll_job = None
            if self._closed or revision != self._async_revision:
                return
            if not future.done():
                self._schedule_raster_poll()
                return
            self._async_poll_callback = None
            try:
                prepared = future.result()
            except Exception as exc:
                self.cancel_pending_raster()
                if on_error is not None:
                    on_error(exc)
                else:
                    raise
                return
            if prepared is None or font_revision != self._font_revision:
                self.cancel_pending_raster()
                error = RuntimeError('Map font changed during drawing.' if prepared is not None
                                     else 'Map drawing was canceled before completion.')
                if on_error is not None:
                    on_error(error)
                else:
                    raise error
                return
            frame, styles, glyphs, codes, raster, source_image = prepared
            rows, columns = len(frame), len(frame[0]) if frame else 0
            positions = iter((row, column)
                             for row in range(0, rows, self.TILE_ROWS)
                             for column in range(0, columns, self.TILE_COLUMNS))
            inset_x, inset_y = self._inset()
            width, height = font_spec[2:4]
            uploads = self._async_uploads

            def upload_slice():
                self._async_upload_job = None
                if self._closed or revision != self._async_revision:
                    return
                started = time.perf_counter()
                while True:
                    try:
                        row, column = next(positions)
                    except StopIteration:
                        # Swap only after the final tile is uploaded. No worker
                        # references, fonts or partial frames are exposed to Tk.
                        for item, _, _, _ in self._tiles.values():
                            super(MapCanvas, self).delete(item)
                        self._tiles = {position: entry for position, entry in uploads}
                        # Recursive scheduling closures can outlive this
                        # callback until cyclic collection. They must not keep
                        # retired Tk images for a later worker GC to finalize.
                        uploads.clear()
                        self._async_uploads = []
                        self.cells = [list(line) for line in frame]
                        self._rows = self._frame_rows = rows
                        self._columns = self._frame_columns = columns
                        self._glyphs = styles
                        self._glyph_images = glyphs
                        self._atlas = None
                        self._atlas_length = 0
                        self._codes, self._raster = codes, raster
                        self._source_image = source_image
                        self._frame_bounds = self._preview_bounds = None
                        self._cancel_projection()
                        self._clear_preview()
                        self._preview_painted = True
                        for item, _, _, _ in self._tiles.values():
                            super(MapCanvas, self).itemconfigure(item, state='normal')
                        super(MapCanvas, self).tag_lower('_terrain')
                        self._tag_cells.clear()
                        self._raster_pending = False
                        self._async_upload_callback = None
                        self._async_future = None
                        self._async_cancel = None
                        self._allocation_futures = [pending for pending in self._allocation_futures if not pending.done()]
                        self._schedule_overlays()
                        self._notify_scrollbars()
                        if on_done is not None:
                            on_done()
                        return
                    y1, x1 = min(row+self.TILE_ROWS, rows), min(column+self.TILE_COLUMNS, columns)
                    pixels = raster[row*height:y1*height, column*width:x1*width]
                    # A fresh palette owns its identifiers; never alias a tile
                    # cached from a previous worker's different style ordering.
                    key = ('async', revision, signature, y1-row, x1-column,
                           codes[row:y1, column:x1].tobytes())
                    photo = self._tile_photo(key, pixels)
                    x, y = inset_x+column*width, inset_y+row*height
                    item = super(MapCanvas, self).create_image(x, y, image=photo, anchor='nw',
                                                               state='hidden', tags=('_terrain',))
                    uploads.append(((row, column), (item, photo, (x, y), key)))
                    if time.perf_counter()-started >= self.UPLOAD_SECONDS:
                        self._schedule_raster_upload()
                        return
            def upload():
                try:
                    upload_slice()
                except Exception as exc:
                    self.cancel_pending_raster()
                    if on_error is not None:
                        on_error(exc)
                    else:
                        raise
            self._async_upload_callback = upload
            self._schedule_raster_upload()

        self._async_poll_callback = poll
        self._schedule_raster_poll()
        return future

    def _schedule_raster_poll(self):
        self._async_poll_job = self.after(5, self._run_raster_poll)

    def _run_raster_poll(self):
        self._async_poll_job = None
        callback = self._async_poll_callback
        if callback is not None:
            callback()

    def _schedule_raster_upload(self):
        self._async_upload_job = self.after(1, self._run_raster_upload)

    def _run_raster_upload(self):
        self._async_upload_job = None
        callback = self._async_upload_callback
        if callback is not None:
            callback()

    def cancel_pending_raster(self):
        self._async_revision += 1
        if self._async_cancel is not None:
            self._async_cancel.set()
        if self._async_future is not None:
            self._async_future.cancel()
        self._async_future = None
        self._async_poll_callback = self._async_upload_callback = None
        for attribute in ('_async_poll_job', '_async_upload_job'):
            job = getattr(self, attribute)
            if job is not None:
                try:
                    self.after_cancel(job)
                except tk.TclError:
                    pass
                setattr(self, attribute, None)
        for _, (item, _, _, _) in self._async_uploads:
            try:
                super().delete(item)
            except tk.TclError:
                pass
        self._async_uploads.clear()
        self._raster_pending = False

    def cancel_raster(self, *, drain=False):
        self.cancel_pending_raster()
        if drain and self._async_worker is not None:
            self._cancel_projection()
            return self._submit_allocation(_drain_allocations, tuple(self._allocation_futures))
        return None

    def _submit_allocation(self, function, *args):
        self._allocation_futures = [future for future in self._allocation_futures if not future.done()]
        future = self._async_worker.submit(function, *args)
        self._allocation_futures.append(future)
        return future

    def _tile_photo(self, key, pixels):
        cached = self._tile_cache.pop(key, None)
        if cached is not None:
            self._tile_cache[key] = cached
            return cached[0]
        photo = ImageTk.PhotoImage(Image.fromarray(pixels), master=self)
        # Cached entries retain the Tk RGBA image and their code key. RGB
        # pixels belong to the one completed frame, rather than each entry.
        size = pixels.size * 2  # Conservative margin for RGBA plus the key.
        self._tile_cache[key] = photo, size
        self._cache_bytes += size
        while (len(self._tile_cache) > self.CACHE_TILES or self._cache_bytes > self.CACHE_BYTES) and len(self._tile_cache) > 1:
            _, (_, old_size) = self._tile_cache.popitem(last=False)
            self._cache_bytes -= old_size
        return photo

    def _install_tiles(self, changed=None):
        inset_x, inset_y = self._inset()
        alive = set()
        for row in range(0, self._frame_rows, self.TILE_ROWS):
            for column in range(0, self._frame_columns, self.TILE_COLUMNS):
                position = row, column
                alive.add(position)
                if changed is not None and position not in changed:
                    continue
                y1, x1 = min(row+self.TILE_ROWS, self._frame_rows), min(column+self.TILE_COLUMNS, self._frame_columns)
                key = (self._font_revision, self._font_signature, y1-row, x1-column,
                       self._codes[row:y1, column:x1].tobytes())
                previous = self._tiles.get(position)
                x, y = inset_x+column*self.cell_width, inset_y+row*self.cell_height
                if previous is not None and previous[3] == key:
                    super().coords(previous[0], x, y)
                    super().itemconfigure(previous[0], state='normal')
                    continue
                pixels = self._raster[row*self.cell_height:y1*self.cell_height,
                                      column*self.cell_width:x1*self.cell_width]
                photo = self._tile_photo(key, pixels)
                if previous is None:
                    item = super().create_image(x, y, image=photo, anchor='nw', tags=('_terrain',))
                else:
                    item = previous[0]
                    super().itemconfigure(item, image=photo, state='normal')
                    super().coords(item, x, y)
                self._tiles[position] = item, photo, (x, y), key
        for position in self._tiles.keys() - alive:
            super().delete(self._tiles.pop(position)[0])
        super().tag_lower('_terrain')

    def patch_cells(self, changes):
        """Redraw only bitmap blocks containing changed letters or colors."""
        requested = {}
        for row, column, cell in changes:
            if (type(row) is not int or type(column) is not int or row < 0 or column < 0
                    or row >= self._frame_rows or column >= self._frame_columns):
                raise ValueError('Map patches cannot extend the grid.')
            self._validate_cell(cell)
            requested[row, column] = cell
        updates = [(row, column, cell) for (row, column), cell in requested.items()
                   if self.cells[row][column][:2] != cell[:2]]
        if not updates:
            return 0
        for row, column, cell in updates:
            identifier = self._glyph_id(*cell[:2])
            self.cells[row][column] = cell
            self._codes[row, column] = identifier
        self._update_atlas()
        changed = set()
        for row, column, _ in updates:
            y, x = row*self.cell_height, column*self.cell_width
            self._raster[y:y+self.cell_height, x:x+self.cell_width] = self._atlas[self._codes[row, column]]
            changed.add((row//self.TILE_ROWS*self.TILE_ROWS, column//self.TILE_COLUMNS*self.TILE_COLUMNS))
        self._source_image = None
        self._install_tiles(changed)
        self._schedule_overlays()
        return len(updates)

    def set_markers(self, overlays):
        """Update player and caravans independently of the terrain raster.

        Keys are display (row, column) cells. The caller maps live world
        coordinates into its current camera, including during a preview.
        Marker images cover the old ground letter without changing it.
        """
        self._sync_font()
        requested = {}
        for (row, column), cell in overlays.items():
            if not 0 <= row < self._rows or not 0 <= column < self._columns:
                continue
            self._validate_cell(cell)
            requested[row, column] = cell
        for position in self._marker_items.keys() - requested.keys():
            super().delete(self._marker_items.pop(position)[0])
        inset_x, inset_y = self._inset()
        for (row, column), cell in requested.items():
            identifier = self._glyph_id(*cell[:2])
            photo_key = self._font_signature, cell[0], cell[1]
            photo = self._marker_photos.pop(photo_key, None)
            if photo is None:
                photo = ImageTk.PhotoImage(Image.fromarray(self._glyph_images[identifier]), master=self)
            self._marker_photos[photo_key] = photo
            while len(self._marker_photos) > 128:
                self._marker_photos.popitem(last=False)
            position = row, column
            x, y = inset_x+column*self.cell_width, inset_y+row*self.cell_height
            existing = self._marker_items.get(position)
            if existing is None:
                item = super().create_image(x, y, anchor='nw', image=photo, tags=('_markers',))
            else:
                item = existing[0]
                super().coords(item, x, y)
                super().itemconfigure(item, image=photo, state='normal')
            self._marker_items[position] = item, photo
        self._markers = requested
        super().tag_raise('_markers')
        self._schedule_overlays()

    @property
    def cache_stats(self):
        return {'tiles': len(self._tile_cache), 'bytes': self._cache_bytes,
                'visible_tiles': len(self._tiles), 'glyphs': len(self._glyph_images),
                'markers': len(self._marker_items)}

    def preview(self, old_bounds, new_bounds, *, width=None, height=None):
        """Move the current terrain immediately, without waiting for a worker.

        Panning at the same scale only changes image coordinates. Larger
        zoom projections run on a worker and paint in short tile uploads.
        Repeated previews always use the completed raster as their source.
        """
        self.cancel_pending_raster()
        self._cancel_projection()
        if self._raster is None:
            return False
        self._sync_font()
        inset_x, inset_y = self._inset()
        width = width or max(1, math.ceil((self.winfo_width()-2*inset_x)/self.cell_width))
        height = height or max(1, math.ceil((self.winfo_height()-2*inset_y)/self.cell_height))
        if self._frame_bounds is None:
            self._frame_bounds = tuple(old_bounds)
        self._preview_bounds = tuple(new_bounds)
        self._preview_painted = False
        self._rows, self._columns = height, width
        top, left, bottom, right = self._frame_bounds
        new_top, new_left, new_bottom, new_right = new_bounds
        source_height, source_width = self._raster.shape[:2]
        target_width, target_height = width*self.cell_width, height*self.cell_height
        scale_x = source_width/(right-left) * (new_right-new_left)/target_width
        scale_y = source_height/(bottom-top) * (new_bottom-new_top)/target_height
        offset_x = (new_left-left)*source_width/(right-left)
        offset_y = (new_top-top)*source_height/(bottom-top)
        super().delete('_highlight')
        super().itemconfigure('_markers', state='hidden')
        if abs(scale_x-1) < 1e-9 and abs(scale_y-1) < 1e-9:
            self._clear_preview()
            for item, _, (x, y), _ in self._tiles.values():
                super().coords(item, x-offset_x, y-offset_y)
                super().itemconfigure(item, state='normal')
            self._preview_painted = True
        else:
            if self._source_image is None:
                self._source_image = Image.fromarray(self._raster)
            source = self._source_image
            # Zooming out reveals new ground around the old frame. Copy only
            # the part for which we have pixels; the Canvas already supplies
            # the empty background. A twofold zoom-out therefore uploads one
            # quarter as many pixels instead of a mostly blank 4K bitmap.
            x0 = max(0, math.floor(-offset_x/scale_x))
            y0 = max(0, math.floor(-offset_y/scale_y))
            x1 = min(target_width, math.ceil((source_width-offset_x)/scale_x))
            y1 = min(target_height, math.ceil((source_height-offset_y)/scale_y))
            if x0 >= x1 or y0 >= y1:
                self._clear_preview()
                super().itemconfigure('_terrain', state='hidden')
                self._preview_painted = True
                return True
            transform = (scale_x, 0, offset_x+x0*scale_x, 0, scale_y, offset_y+y0*scale_y)
            self._preview_size = x1-x0, y1-y0
            if (x1-x0)*(y1-y0) > self.PREVIEW_PIXELS:
                # Geometry and live markers react on this event. Preparation
                # and larger pixel uploads are then spread across UI frames.
                self._clear_preview()
                for item, _, (x, y), _ in self._tiles.values():
                    super().coords(item, inset_x+(x-inset_x-offset_x)/scale_x,
                                   inset_y+(y-inset_y-offset_y)/scale_y)
                    super().itemconfigure(item, state='normal')
                self._project_async(source, self._preview_size, transform, (inset_x+x0, inset_y+y0))
                return True
            image = source.transform((x1-x0, y1-y0), Image.Transform.AFFINE,
                                     transform,
                                     resample=Image.Resampling.NEAREST,
                                     fillcolor=self._color(self.cget('background')))
            self._preview_photo = ImageTk.PhotoImage(image, master=self)
            if self._preview_item is None:
                self._preview_item = super().create_image(inset_x+x0, inset_y+y0, image=self._preview_photo, anchor='nw')
            else:
                super().itemconfigure(self._preview_item, image=self._preview_photo)
                super().coords(self._preview_item, inset_x+x0, inset_y+y0)
            for item, _, _, _ in self._tiles.values():
                super().itemconfigure(item, state='hidden')
            self._preview_painted = True
        return True

    def _project_async(self, source, size, transform, origin):
        if self._async_worker is None:
            self._async_worker = ThreadPoolExecutor(max_workers=2, thread_name_prefix='map-bitmap')
        cancel = self._projection_cancel = Event()
        future = self._projection_future = self._submit_allocation(
            _prepare_projection, source, size, transform, self._color(self.cget('background')), cancel)
        revision = self._projection_revision
        self._preview_pending = True
        def poll():
            self._projection_poll_job = None
            if self._closed or revision != self._projection_revision:
                return
            if not future.done():
                self._schedule_projection_poll()
                return
            self._projection_poll_callback = None
            try:
                image = future.result()
            except Exception:
                # An approximate preview is optional; the full terrain job
                # reports failures and can still install its proper letters.
                self._cancel_projection()
                return
            if image is None:
                self._preview_pending = False
                return
            positions = iter((x, y) for y in range(0, size[1], 256) for x in range(0, size[0], 512))
            uploads = self._projection_uploads
            def upload():
                self._projection_upload_job = None
                if self._closed or revision != self._projection_revision:
                    return
                started = time.perf_counter()
                while True:
                    try:
                        x, y = next(positions)
                    except StopIteration:
                        self._clear_preview()
                        self._projection_tiles = uploads[:]
                        uploads.clear()
                        self._projection_uploads = []
                        super(MapCanvas, self).itemconfigure('_terrain', state='hidden')
                        for item, _ in self._projection_tiles:
                            super(MapCanvas, self).itemconfigure(item, state='normal')
                        super(MapCanvas, self).tag_lower('_projection')
                        self._preview_pending = False
                        self._projection_upload_callback = None
                        self._projection_future = None
                        self._projection_cancel = None
                        self._allocation_futures = [pending for pending in self._allocation_futures if not pending.done()]
                        return
                    tile = image.crop((x, y, min(x+512, size[0]), min(y+256, size[1])))
                    photo = ImageTk.PhotoImage(tile, master=self)
                    item = super(MapCanvas, self).create_image(origin[0]+x, origin[1]+y, image=photo,
                                                               anchor='nw', tags=('_projection',))
                    uploads.append((item, photo))
                    self._preview_painted = True
                    super(MapCanvas, self).tag_raise('_markers')
                    super(MapCanvas, self).tag_raise('_highlight')
                    if time.perf_counter()-started >= self.UPLOAD_SECONDS:
                        self._schedule_projection_upload()
                        return
            self._projection_upload_callback = upload
            self._schedule_projection_upload()
        self._projection_poll_callback = poll
        self._schedule_projection_poll()

    def _schedule_projection_poll(self):
        self._projection_poll_job = self.after(5, self._run_projection_poll)

    def _run_projection_poll(self):
        self._projection_poll_job = None
        callback = self._projection_poll_callback
        if callback is not None:
            callback()

    def _schedule_projection_upload(self):
        self._projection_upload_job = self.after(1, self._run_projection_upload)

    def _run_projection_upload(self):
        self._projection_upload_job = None
        callback = self._projection_upload_callback
        if callback is not None:
            try:
                callback()
            except Exception:
                # Preview pixels are optional. Release their UI-owned images
                # immediately; the completed terrain renderer can still win.
                self._cancel_projection()

    def _cancel_projection(self):
        self._projection_revision += 1
        if self._projection_cancel is not None:
            self._projection_cancel.set()
        if self._projection_future is not None:
            self._projection_future.cancel()
        self._projection_future = None
        self._projection_poll_callback = self._projection_upload_callback = None
        for attribute in ('_projection_poll_job', '_projection_upload_job'):
            job = getattr(self, attribute)
            if job is not None:
                try:
                    self.after_cancel(job)
                except tk.TclError:
                    pass
                setattr(self, attribute, None)
        for item, _ in self._projection_uploads:
            try:
                super().delete(item)
            except tk.TclError:
                pass
        self._projection_uploads.clear()
        self._preview_pending = False

    def _clear_preview(self):
        if self._preview_item is not None:
            super().delete(self._preview_item)
        self._preview_item = self._preview_photo = None
        for item, _ in self._projection_tiles:
            super().delete(item)
        self._projection_tiles.clear()

    def _parse(self, index):
        self._sync_font()
        value = str(index)
        if value.startswith('@'):
            x, y = map(float, value[1:].split(','))
            inset_x, inset_y = self._inset()
            row = min(max(0, self._rows-1), max(0, int((y-inset_y)//self.cell_height)))
            column = min(max(0, self._columns-1), max(0, int((x-inset_x)//self.cell_width)))
            return row, column
        match = re.fullmatch(r'(end|\d+\.\d+)(?:([+-])(\d+)c)?', value)
        if match is None:
            raise tk.TclError('Invalid map index '+value)
        base, sign, count = match.groups()
        if base == 'end':
            offset = self._rows*(self._columns+1)
        else:
            row, column = map(int, base.split('.'))
            row = max(0, min(self._rows, row-1))
            column = max(0, min(self._columns, column))
            offset = row*(self._columns+1)+column
        if count:
            offset += int(count)*(1 if sign == '+' else -1)
        offset = max(0, min(self._rows*(self._columns+1), offset))
        return divmod(offset, self._columns+1)

    def index(self, index):
        row, column = self._parse(index)
        return f'{row+1}.{column}'

    def bbox(self, index):
        row, column = self._parse(index)
        if row >= self._rows or column >= self._columns:
            return None
        inset_x, inset_y = self._inset()
        return (inset_x+column*self.cell_width, inset_y+row*self.cell_height,
                self.cell_width, self.cell_height)

    def get(self, start, end=None):
        row, column = self._parse(start)
        if end is None:
            if row >= self._rows:
                return ''
            if column >= self._columns:
                return '\n'
            return self._logical_cell(row, column)[0]
        content = '\n'.join(''.join(self._logical_cell(row, column)[0]
                                    for column in range(self._columns))
                            for row in range(self._rows))+'\n'
        offset = row*(self._columns+1)+column
        end_row, end_column = self._parse(end)
        return content[offset:end_row*(self._columns+1)+end_column]

    def _logical_cell(self, row, column):
        marker = self._markers.get((row, column))
        if marker is not None:
            return marker
        if self._preview_bounds is not None and self._frame_bounds is not None:
            top, left, bottom, right = self._preview_bounds
            old_top, old_left, old_bottom, old_right = self._frame_bounds
            world_row = top+(row+.5)*(bottom-top)/self._rows
            world_column = left+(column+.5)*(right-left)/self._columns
            row = math.floor((world_row-old_top)*self._frame_rows/(old_bottom-old_top))
            column = math.floor((world_column-old_left)*self._frame_columns/(old_right-old_left))
        if 0 <= row < len(self.cells) and 0 <= column < len(self.cells[row]):
            return self.cells[row][column]
        return ' ', self.cget('background'), None

    def tag_configure(self, tag, cnf=None, **kwargs):
        if cnf:
            kwargs = {**cnf, **kwargs}
        if tag not in self._tags:
            self._tags[tag] = {}
            self._tag_order.append(tag)
        self._tags[tag].update(kwargs)
        if self._tag_cells.get(tag):
            self._schedule_overlays()

    tag_config = tag_configure

    def tag_cget(self, tag, option):
        if tag.startswith('map_color_') and option == 'foreground':
            return tag[len('map_color_'):]
        return self._tags.get(tag, {}).get(option, '')

    def _range_cells(self, start, end):
        a, b = self._parse(start), self._parse(end)
        first = a[0]*(self._columns+1)+a[1]
        last = b[0]*(self._columns+1)+b[1]
        for offset in range(first, last):
            row, column = divmod(offset, self._columns+1)
            if row < self._rows and column < self._columns:
                yield row, column

    def tag_add(self, tag, *ranges):
        if tag not in self._tags:
            self.tag_configure(tag)
        cells = self._tag_cells.setdefault(tag, set())
        if len(ranges) == 1:
            ranges += (str(ranges[0])+'+1c',)
        for start, end in zip(ranges[::2], ranges[1::2]):
            cells.update(self._range_cells(start, end))
        self._schedule_overlays()

    def tag_remove(self, tag, start, end=None):
        cells = self._tag_cells.get(tag)
        if not cells:
            return
        if str(start) == '1.0' and str(end) == 'end':
            cells.clear()
        else:
            cells.difference_update(self._range_cells(start, end or str(start)+'+1c'))
        self._schedule_overlays()

    def tag_names(self, index=None):
        if index is None:
            return tuple(self._tag_order)
        position = self._parse(index)
        row, column = position
        tags = [tag for tag in self._tag_order if position in self._tag_cells.get(tag, ())]
        if row < self._rows and column < self._columns:
            tags.insert(0, 'map_color_'+self._logical_cell(row, column)[1])
        return tuple(tags)

    def tag_ranges(self, tag):
        positions = sorted(self._tag_cells.get(tag, ()))
        result = []
        for row, column in positions:
            start, end = f'{row+1}.{column}', f'{row+1}.{column+1}'
            if result and result[-1] == start:
                result[-1] = end
            else:
                result.extend((start, end))
        return tuple(result)

    def tag_raise(self, tag, above=None):
        if tag not in self._tag_order:
            return
        self._tag_order.remove(tag)
        if above is not None and above in self._tag_order:
            self._tag_order.insert(self._tag_order.index(above)+1, tag)
        else:
            self._tag_order.append(tag)
        if self._tag_cells.get(tag):
            self._schedule_overlays()

    def _schedule_overlays(self):
        if not self._closed and self._overlay_job is None:
            self._overlay_job = self.after_idle(self.flush_overlays)

    def flush_overlays(self):
        if self._overlay_job is not None:
            self.after_cancel(self._overlay_job)
            self._overlay_job = None
        if self._closed:
            return
        super().delete('_highlight')
        styled = {}
        for tag in self._tag_order:
            options = self._tags.get(tag, {})
            if not options:
                continue
            for position in self._tag_cells.get(tag, ()):
                styled.setdefault(position, {}).update(options)
        for (row, column), options in styled.items():
            if row >= self._rows or column >= self._columns:
                continue
            box = self.bbox(f'{row+1}.{column}')
            x, y, width, height = box
            glyph, color = self._logical_cell(row, column)[:2]
            if options.get('background'):
                super().create_rectangle(x, y, x+width, y+height, fill=options['background'], width=0, tags=('_highlight',))
            if options.get('background') or options.get('foreground'):
                super().create_text(x, y, text=glyph, font=self._adapter['font'],
                                    fill=options.get('foreground') or color, anchor='nw', tags=('_highlight',))
            if options.get('underline'):
                super().create_line(x, y+height-2, x+width, y+height-2,
                                    fill=options.get('foreground') or color, tags=('_highlight',))

    def _notify_scrollbars(self):
        for key in ('xscrollcommand', 'yscrollcommand'):
            callback = self._adapter[key]
            if callable(callback):
                callback(0.0, 1.0)
            elif callback:
                self.tk.call(callback, 0.0, 1.0)

    def xview(self, *args):
        if not args:
            return 0.0, 1.0
        self._notify_scrollbars()

    yview = xview

    def xview_moveto(self, fraction):
        self._notify_scrollbars()

    yview_moveto = xview_moveto

    def xview_scroll(self, number, what):
        self._notify_scrollbars()

    yview_scroll = xview_scroll

    def see(self, index):
        return None

    def _destroyed(self, event):
        if event.widget is self:
            self.close()

    def close(self):
        if self._closed:
            return self._closed_future
        self.cancel_pending_raster()
        self._cancel_projection()
        if self._async_worker is not None:
            self._closed_future = self._submit_allocation(_drain_allocations, tuple(self._allocation_futures))
            self._async_worker.shutdown(wait=False, cancel_futures=False)
            self._async_worker = None
            self._allocation_futures.clear()
            from save_jobs import retain_ui_until_saved
            retain_ui_until_saved(self._closed_future, self)
        self._closed = True
        if self._overlay_job is not None:
            try:
                self.after_cancel(self._overlay_job)
            except tk.TclError:
                pass
            self._overlay_job = None
        self._tiles.clear()
        self._tile_cache.clear()
        self._cache_bytes = 0
        try:
            self._clear_preview()
        except tk.TclError:
            self._preview_item = self._preview_photo = None
        self._markers.clear()
        self._marker_items.clear()
        self._marker_photos.clear()
        self._raster = self._codes = self._atlas = None
        self._source_image = None
        self._glyph_images.clear()
        self._glyphs.clear()
        self.cells.clear()
        return self._closed_future
