"""A compact letter map of the entire world, using the active map layer.

Small grids are summarized once; procedural worlds use bounded terrain samples.
Settlements and travelling people retain their real coordinates at every scale.
"""

_GROUND = {'6': '0', '7': '3', '8': '5'}
_WALLS = frozenset('CNSEW')


def _chunked_bins(terrain, width, height, tile_at, bounds=None, checkpoint=None):
    """Preview a procedural world with bounded work per display cell."""
    origin_row, origin_column, end_row, end_column = (
        bounds if bounds is not None else (0, 0, terrain.height, terrain.width))
    rows, columns = end_row-origin_row, end_column-origin_column
    counts, representatives, centers, regions, other_regions = [], [], [], [], []
    layout = getattr(terrain, 'layout', None)
    bin_bounds = []
    # At one tile per letter the exact local view needs no summarization or
    # frontier search. Each visible tile is read once and retains its position.
    if rows == height and columns == width:
        for row in range(origin_row, end_row):
            if checkpoint: checkpoint()
            for column in range(origin_column, end_column):
                coord = row, column
                tile = tile_at(coord)
                ground = _GROUND.get(tile, tile)
                counts.append({ground: 1})
                representatives.append({ground: coord})
        return counts, representatives, {}
    for y in range(height):
        if checkpoint: checkpoint()
        top, bottom = origin_row+y*rows//height, origin_row+(y+1)*rows//height-1
        for x in range(width):
            left, right = (origin_column+x*columns//width,
                           origin_column+(x+1)*columns//width-1)
            center = ((top+bottom)//2, (left+right)//2)
            points = dict.fromkeys((center, (top, left), (top, right),
                                   (bottom, left), (bottom, right)))
            summary, coords = {}, {}
            major = layout.region(center) if layout is not None else None
            other = None
            for coord in points:
                tile = tile_at(coord)
                ground = _GROUND.get(tile, tile)
                summary[ground] = summary.get(ground, 0)+1
                coords.setdefault(ground, coord)
                if other is None and layout is not None and layout.region(coord) != major:
                    other = coord
            counts.append(summary)
            representatives.append(coords)
            centers.append(center)
            regions.append(major)
            other_regions.append(other)
            bin_bounds.append((top, left, bottom, right))

    walls = {}
    if layout is not None:
        for index, start in enumerate(centers):
            if checkpoint and index % width == 0: checkpoint()
            other = other_regions[index]
            if other is None:
                y, x = divmod(index, width)
                neighbors = ((index-width if y else None),
                             (index+width if y+1 < height else None),
                             (index-1 if x else None),
                             (index+1 if x+1 < width else None))
                other = next((centers[n] for n in neighbors if n is not None
                              and regions[n] != regions[index]), None)
            if other is None:
                continue
            # A thin wall can fall between every preview sample. Find its real
            # coordinate by bisecting region membership, without filling chunks.
            a, b = start, other
            major = regions[index]
            while max(abs(a[0]-b[0]), abs(a[1]-b[1])) > 1:
                middle = ((a[0]+b[0])//2, (a[1]+b[1])//2)
                if middle == a or middle == b:
                    break
                if layout.region(middle) == major:
                    a = middle
                else:
                    b = middle
            for coord in (a, b):
                top, left, bottom, right = bin_bounds[index]
                # A neighbor can help find a thin frontier, but its coordinates
                # must never be borrowed by this display cell. Clicks, layers
                # and marker locations all use the cell's own half-open bin.
                if (top <= coord[0] <= bottom and left <= coord[1] <= right
                        and tile_at(coord) in _WALLS):
                    walls[index] = coord
                    break
    return counts, representatives, walls


def _ground(counts):
    """Keep broad rivers and small oases legible alongside the dominant ground."""
    amount = sum(counts.values())
    if counts.get('5', 0) >= max(1, amount / 6):
        return '5'
    if counts.get('a', 0):
        return 'a'
    return max(counts, key=lambda code: (counts[code], code))


def overview(economy, terrain, position, mode='Regions', group='All goods',
             markers=(), width=80, height=32, bounds=None, checkpoint=None):
    """Render a rectangular camera view, or the entire world by default.

    Bounds are half-open absolute world coordinates: top, left, bottom, right.
    Procedural previews sample a bounded number of tiles per displayed letter;
    a local one-tile-per-letter view is exact. Dense worlds scan only the chosen
    rectangle, preserving the historical whole-map rendering when omitted.
    """
    chunked = getattr(terrain, 'is_chunked', False)
    world_rows = terrain.height if chunked else len(terrain)
    world_columns = terrain.width if chunked else len(terrain[0])
    if bounds is None:
        top, left, bottom, right = 0, 0, world_rows, world_columns
    else:
        top, left, bottom, right = bounds
        top, left = max(0, top), max(0, left)
        bottom, right = min(world_rows, bottom), min(world_columns, right)
        if top >= bottom or left >= right:
            raise ValueError('Map view bounds must include at least one world tile.')
    rows, columns = bottom-top, right-left
    width, height = max(1, min(width, columns)), max(1, min(height, rows))
    size = width * height
    geography = getattr(economy, 'geography', None)
    settlements = getattr(geography, 'settlements', None)
    if settlements is None and chunked:
        settlements = getattr(terrain, 'settlements', ())
    fallback_towns = [] if settlements is None else None
    known = {}

    def tile_at(coord):
        if not chunked:
            return terrain[coord[0]][coord[1]]
        if coord not in known:
            known[coord] = terrain.sample_tile(*coord)
        return known[coord]

    def bin_index(coord):
        if coord is None:
            return None
        r, c = coord
        if not top <= r < bottom or not left <= c < right:
            return None
        # The half-open bins can have uneven sizes; this is the inverse of
        # floor(bin*world_size/display_size), including their rightmost tile.
        y, x = ((r-top+1)*height-1)//rows, ((c-left+1)*width-1)//columns
        return y*width+x

    if chunked:
        counts, representatives, coarse_walls = _chunked_bins(
            terrain, width, height, tile_at, (top, left, bottom, right),checkpoint)
    else:
        counts, representatives = [{} for _ in range(size)], [{} for _ in range(size)]
        coarse_walls = {}
    # Assign every coordinate to the same half-open bins used by the old view.
    # Multiplying a coordinate directly is wrong for unevenly sized bins.
        column_bins = [0] * columns
        row_bins = [0] * rows
        for x in range(width):
            column_bins[x*columns//width:(x+1)*columns//width] = [x] * (
                (x+1)*columns//width - x*columns//width)
        for y in range(height):
            row_bins[y*rows//height:(y+1)*rows//height] = [y*width] * (
                (y+1)*rows//height - y*rows//height)
        for r in range(top, bottom):
            if checkpoint: checkpoint()
            row = terrain[r]
            visible = row if left == 0 and right == world_columns else row[left:right]
            offset = row_bins[r-top]
            for c, tile in enumerate(visible, left):
                index = offset + column_bins[c-left]
                ground = _GROUND.get(tile, tile)
                summary = counts[index]
                summary[ground] = summary.get(ground, 0) + 1
                representatives[index].setdefault(ground, (r, c))
                if fallback_towns is not None and tile == '2':
                    fallback_towns.append((r, c))

    def feature_bins(coordinates):
        result = {}
        for coord in coordinates:
            index = bin_index(coord)
            if index is not None and (index not in result or coord < result[index]):
                result[index] = coord
        return result

    caravans = feature_bins(markers)
    cities = feature_bins(economy.hubs)
    towns = feature_bins(settlements if settlements is not None else fallback_towns)
    # Filtering consults recipes only at indexed villages, never at wilderness
    # tiles. Prefer a matching village when several share one display cell.
    if group != 'All goods' and mode not in ('Terrain', 'Regions', 'Routes', 'Danger'):
        matching = feature_bins(coord for coord in (
            settlements if settlements is not None else fallback_towns)
            if bin_index(coord) is not None
            and any(spec[0] == group for spec in economy.specs(coord, '2')))
        towns.update(matching)
    player_bin = bin_index(position)
    cells = []
    for y in range(height):
        if checkpoint: checkpoint()
        line = []
        for x in range(width):
            index = y*width+x
            glyph = None
            if index == player_bin:
                coord, glyph = position, '*'
            elif index in caravans:
                coord, glyph = caravans[index], '>'
            elif index in cities:
                coord, glyph = cities[index], '@'
            else:
                summary = counts[index]
                walls = _WALLS.intersection(summary)
                if index in coarse_walls:
                    coord = coarse_walls[index]
                elif walls:
                    code = max(walls, key=lambda t: (summary[t], t))
                    coord = representatives[index][code]
                elif index in towns:
                    coord = towns[index]
                    if mode == 'Regions':
                        glyph = 'V'
                else:
                    coord = representatives[index][_ground(summary)]
                if glyph is None:
                    glyph = economy.symbol(coord, tile_at(coord), mode, group)
            tile = tile_at(coord)
            color = economy.color(coord,tile,mode,glyph)
            if glyph in ('*','>','@') or (mode == 'Regions' and glyph == 'V'):
                color = {'*':'#ffdf75','>':'#ff9ce3','@':'#ffc76b','V':'#d6b76d'}[glyph]
            line.append((glyph,color,coord))
        cells.append(line)
    return cells
