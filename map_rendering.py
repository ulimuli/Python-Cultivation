"""Read-only map frames, cached pan strips and cancelable background preparation."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from threading import Event
import math
from types import SimpleNamespace


class FrameCancelled(Exception):
    pass


@dataclass(frozen=True)
class FrameRequest:
    bounds: tuple
    width: int
    height: int
    mode: str
    group: str
    preview_limit: int | None = 24000

    @property
    def key(self):
        return ('cells',self.mode,self.group,*self.bounds,self.width,self.height,self.preview_limit)


def landscape_frame(economy, terrain, bounds, width, height, mode, group, factor, checkpoint):
    """Sample distant ground at bounded detail; keep settlements at full display precision."""
    from world_view import overview
    top,left,bottom,right = bounds
    rows,columns = bottom-top,right-left
    class LandscapeWorld:
        is_chunked = True
        width,height = terrain.width,terrain.height
        layout = terrain.layout
        def sample_tile(self,row,col):
            if (row,col) in terrain._settlement_set: return terrain.native_tile((row,col))
            return terrain.sample_tile(row,col)
    class LandscapeEconomy:
        hubs = {}
        geography = SimpleNamespace(settlements=())
        def symbol(self,coord,tile,mode,group):
            return tile if mode == 'Terrain' else economy.symbol(coord,tile,mode,group)
        def color(self,*args): return economy.color(*args)
        def specs(self,*args): return ()
    low_width,low_height = max(1,math.ceil(width/factor)),max(1,math.ceil(height/factor))
    low = overview(LandscapeEconomy(),LandscapeWorld(),None,mode,group,width=low_width,
                   height=low_height,bounds=bounds,checkpoint=checkpoint)
    result = []
    for y in range(height):
        if checkpoint: checkpoint()
        line = []
        a,b = top+y*rows//height,top+(y+1)*rows//height
        for x in range(width):
            c,d = left+x*columns//width,left+(x+1)*columns//width
            glyph,color,coord = low[y*low_height//height][x*low_width//width]
            if not (a <= coord[0] < b and c <= coord[1] < d):
                coord = (a+b-1)//2,(c+d-1)//2
            line.append((glyph,color,coord))
        result.append(line)
    def index(coord):
        r,c = coord
        if not top <= r < bottom or not left <= c < right: return None
        return ((r-top+1)*height-1)//rows,((c-left+1)*width-1)//columns
    towns = {}
    matching = {}
    for coord in economy.geography.settlements:
        cell = index(coord)
        if cell is not None:
            towns.setdefault(cell,coord)
            if group != 'All goods' and mode not in ('Terrain','Regions','Routes','Danger'):
                if any(spec[0] == group for spec in economy.specs(coord,'2')): matching.setdefault(cell,coord)
    towns.update(matching)
    for (y,x),coord in towns.items():
        glyph = 'V' if mode == 'Regions' else economy.symbol(coord,'2',mode,group)
        color = '#d6b76d' if glyph == 'V' else economy.color(coord,'2',mode,glyph)
        result[y][x] = glyph,color,coord
    for coord in economy.hubs:
        cell = index(coord)
        if cell is not None:
            y,x = cell
            result[y][x] = '@','#ffc76b',coord
    return result


def render_frame(economy, terrain, request, previous=None, checkpoint=None):
    """Reuse overlapping world cells; calculate only the newly exposed strips."""
    from world_view import overview
    top,left,bottom,right = request.bounds
    rows,columns = bottom-top,right-left
    row_step,col_step = rows/request.height,columns/request.width
    factor = (max(1,math.ceil(math.sqrt(request.width*request.height/request.preview_limit)))
              if request.preview_limit else 1)

    def rectangle(y0,x0,y1,x1):
        if checkpoint: checkpoint()
        bounds = (top+round(y0*row_step),left+round(x0*col_step),
                  top+round(y1*row_step),left+round(x1*col_step))
        if row_step == col_step == 1:
            result = []
            sample = terrain.sample_tile
            symbol,color = economy.symbol,economy.color
            for r in range(bounds[0],bounds[2]):
                if checkpoint: checkpoint()
                line = []
                for c in range(bounds[1],bounds[3]):
                    coord = r,c
                    tile = sample(r,c)
                    glyph = symbol(coord,tile,request.mode,request.group)
                    foreground = color(coord,tile,request.mode,glyph)
                    if tile not in 'CNSEW':
                        if request.mode in ('Resource rank','Tribes','Land ceiling') and glyph in '123456789':
                            foreground = ('#9cbfa6','#75c8a0','#64bed1','#889feb',
                                          '#b298e8','#d49bdc','#e9b981','#e7cb74','#fff1a2')[int(glyph)-1]
                        elif request.mode == 'Danger':
                            foreground = {'H':'#db7979','M':'#dfbd66','L':'#86b47f'}.get(glyph,foreground)
                    line.append((glyph,foreground,coord))
                result.append(line)
            return result
        if factor > 1 and hasattr(terrain,'_settlement_set'):
            return landscape_frame(economy,terrain,bounds,x1-x0,y1-y0,request.mode,
                                   request.group,factor,checkpoint)
        return overview(economy,terrain,None,request.mode,request.group,
                        width=x1-x0,height=y1-y0,bounds=bounds,checkpoint=checkpoint)

    if previous is not None:
        old,cells = previous
        old_top,old_left,old_bottom,old_right = old.bounds
        compatible = (old.width == request.width and old.height == request.height
            and old.mode == request.mode and old.group == request.group
            and old.preview_limit == request.preview_limit
            and old_bottom-old_top == rows and old_right-old_left == columns
            and row_step.is_integer() and col_step.is_integer())
        if compatible:
            row_delta,col_delta = top-old_top,left-old_left
            if row_delta % int(row_step) == col_delta % int(col_step) == 0:
                dy,dx = row_delta//int(row_step),col_delta//int(col_step)
                y0,y1 = max(0,-dy),min(request.height,request.height-dy)
                x0,x1 = max(0,-dx),min(request.width,request.width-dx)
                if y0 < y1 and x0 < x1:
                    result = [[None]*request.width for _ in range(request.height)]
                    for y in range(y0,y1):
                        result[y][x0:x1] = cells[y+dy][x0+dx:x1+dx]
                    # Disjoint strips cover every newly revealed display cell.
                    for a,b,c,d in ((0,0,y0,request.width),(y1,0,request.height,request.width),
                                    (y0,0,y1,x0),(y0,x1,y1,request.width)):
                        if a < c and b < d:
                            strip = rectangle(a,b,c,d)
                            for y,line in enumerate(strip,a): result[y][b:d] = line
                    return result
    return rectangle(0,0,request.height,request.width)


def render_source(economy, terrain):
    """Capture only immutable geography and recipes; never capture live villagers or Tk."""
    return dict(terrain=terrain.descriptor(),seed=economy.seed,generation=economy.generation,
                travel_version=economy.travel_version,hubs=tuple(economy.hubs),
                recipes={coord:economy.specs(coord,'2') for coord in terrain.settlements})


def fast_render_frame(economy, terrain, request, previous=None, checkpoint=None, *, cache=None):
    """Use reusable world tiles for interactive previews; preserve exact local maps.

    render_frame remains the historical/reference renderer. Keep this cache in
    the caller's thread: a worker and the GUI must never share one instance.
    """
    from map_tiles import TerrainTileCache, preview_frame
    if not getattr(terrain, 'is_chunked', False):
        return render_frame(economy, terrain, request, previous, checkpoint)
    cache = cache if cache is not None else TerrainTileCache()
    cache.bind(economy, terrain)
    top, left, bottom, right = request.bounds
    exact = bottom-top == request.height and right-left == request.width
    if exact or request.width*request.height <= 4096 or request.preview_limit is None:
        if exact:
            rectangles = [request.bounds]
            if previous is not None:
                old, _ = previous
                a, c, b, d = old.bounds
                if (old.width == request.width and old.height == request.height
                        and b-a == request.height and d-c == request.width
                        and old.mode == request.mode and old.group == request.group
                        and old.preview_limit == request.preview_limit):
                    overlap = max(top, a), max(left, c), min(bottom, b), min(right, d)
                    oa, oc, ob, od = overlap
                    if oa < ob and oc < od:
                        rectangles = [(top,left,oa,right), (ob,left,bottom,right),
                                      (oa,left,ob,oc), (oa,od,ob,right)]
            coordinates = ((r,c) for r0,c0,r1,c1 in rectangles
                           for r in range(r0,r1) for c in range(c0,c1))
            cache.prefetch(coordinates, checkpoint, unique=True)
        class SampledTerrain:
            def __getattr__(self, name): return getattr(terrain, name)
            def sample_tile(self, row, column):
                coord = row, column
                try:
                    tile = cache.samples[coord]
                    cache.sample_hits += 1
                    return tile
                except KeyError:
                    return cache.sample(coord)
        if request.mode == 'Regions':
            from map_modes import REGION_SYMBOLS
            center = (top+bottom-1)//2, (left+right-1)//2
            padding = (max(bottom-top,right-left)+1)//2
            uniform_region = terrain.layout._interior_region(*center,padding=padding)
            region_letters = None
            if exact and uniform_region is None and request.width*request.height <= cache.max_samples:
                from map_terrain_numpy import region_grid
                if checkpoint: checkpoint()
                region_letters = region_grid(terrain,request.bounds)
                if checkpoint: checkpoint()
            class SampledEconomy:
                def __getattr__(self, name): return getattr(economy,name)
                def symbol(self,coord,tile,mode,group='All goods'):
                    if tile not in 'CNSEW5':
                        if region_letters is not None:
                            return region_letters[(coord[0]-top)*request.width+coord[1]-left]
                        return REGION_SYMBOLS[uniform_region or cache.region(coord)]
                    return economy.symbol(coord,tile,mode,group)
            return render_frame(SampledEconomy(),SampledTerrain(),request,previous,checkpoint)
        return render_frame(economy, SampledTerrain(), request, previous, checkpoint)
    return preview_frame(economy, terrain, request, cache, checkpoint)


class LatestMapRenderer:
    def __init__(self, source, *, fast=False):
        self.source = source
        self.fast = fast
        from map_tiles import TerrainTileCache
        self.tile_cache = TerrainTileCache()
        self.executor = ThreadPoolExecutor(max_workers=1,thread_name_prefix='map-terrain')
        self.context = None
        self.previous = None
        self.cancel_event = None
        self.future = None
        self.closed_future = None

    def submit(self, request, previous=None):
        self.cancel()
        event = self.cancel_event = Event()
        self.future = self.executor.submit(self._prepare,request,event,previous)
        return self.future

    def _prepare(self, request, event, previous):
        def checkpoint():
            if event.is_set(): raise FrameCancelled()
        checkpoint()
        if self.context is None:
            from chunk_world import ChunkTerrain
            from geography import Geography
            from map_modes import WorldEconomy
            source = self.source
            terrain = ChunkTerrain.from_descriptor(source['terrain'])
            economy = WorldEconomy(source['seed'],source['generation'],source['travel_version'])
            economy.geography = Geography(terrain,source['seed'],generation=source['generation'],
                                          travel_version=source['travel_version'])
            economy.hubs = dict.fromkeys(source['hubs'])
            economy.specs = lambda coord,tile:source['recipes'].get(coord,()) if tile == '2' else ()
            self.context = economy,terrain
        checkpoint()
        if self.fast:
            cells = fast_render_frame(*self.context,request,previous or self.previous,
                                      checkpoint,cache=self.tile_cache)
        else:
            cells = render_frame(*self.context,request,previous or self.previous,checkpoint)
        checkpoint()
        self.previous = request,cells
        return request,cells

    def cancel(self):
        if self.cancel_event is not None: self.cancel_event.set()
        if self.future is not None: self.future.cancel()

    def close(self):
        if self.closed_future is not None: return self.closed_future
        self.cancel()
        # A drain marker also covers an older canceled job still unwinding.
        # The UI can retain its retired Tk objects until all allocations stop.
        self.closed_future = self.executor.submit(lambda: None)
        self.executor.shutdown(wait=False,cancel_futures=False)
        return self.closed_future
