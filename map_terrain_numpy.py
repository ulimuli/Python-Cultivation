"""Optional vector sampling of the unchanged generation-seven terrain recipe.

Only the map preview uses this batch implementation. Simulation, movement,
saving and precise local tiles continue to use ChunkTerrain directly.
"""


def sample_tiles(terrain, coordinates):
    """Return exact preview tile codes, or None when NumPy is unavailable."""
    try:
        import numpy as np
    except ImportError:
        return None
    if not coordinates: return []
    points = np.asarray(coordinates, dtype=np.int64)
    rows, columns = points[:, 0], points[:, 1]
    region = _regions(np, terrain, rows, columns)
    salts = np.asarray([terrain._salts[key] for key in (
        'central_continent', 'northern_plains', 'southern_border', 'western_desert', 'eastern_sea')])
    salt = salts[region]
    seed = terrain.noise.seed
    elevation = _fractal(np, seed, columns/terrain._terrain_scale, rows/terrain._terrain_scale, salt)
    moisture = _fractal(np, seed, columns/terrain._moisture_scale, rows/terrain._moisture_scale, salt+103)
    tiles = np.full(len(points), ord('0'), dtype=np.uint8)
    central, north, south, west, east = (region == index for index in range(5))
    tiles[central & (moisture > .57)] = ord('1')
    tiles[central & (elevation > .73)] = ord('3')
    tiles[north & (moisture > .83)] = ord('1')
    tiles[north & (elevation > .75)] = ord('3')
    tiles[north & ((rows/terrain.height < .095) | (elevation > .80))] = ord('s')
    tiles[south & (moisture > .32)] = ord('1')
    tiles[south & (elevation > .57)] = ord('3')
    tiles[west] = ord('d')
    tiles[west & (moisture > .74)] = ord('a')
    tiles[west & (elevation > .75)] = ord('3')
    tiles[east & (moisture > .52)] = ord('1')
    tiles[east & (elevation > .73)] = ord('3')
    if np.any(east):
        islands = _fractal(np, seed, columns[east]/terrain._island_scale,
                           rows[east]/terrain._island_scale, salt[east]+307)
        eastern_tiles = tiles[east]
        eastern_tiles[islands < .60] = ord('o')
        tiles[east] = eastern_tiles
    channel = _value(np, seed, columns/220, rows/220, 1703)
    drift = (_value(np, seed, rows/90, np.zeros(len(rows)), 1709)-.5)*36
    river = (((channel >= .492) & (channel <= .508))
             | ((rows > terrain.height*.12) & (np.abs(columns-(terrain.width*.49+drift)) <= 2)))
    tiles[(central | north | south) & river] = ord('5')
    wall = _walls(np, terrain, rows, columns, region)
    tiles[wall] = np.asarray([ord(code) for code in 'CNSWE'], dtype=np.uint8)[region[wall]]
    tiles[(rows == 0) | (columns == 0) | (rows == terrain.height-1) | (columns == terrain.width-1)] = ord('3')
    result = []
    for coord, tile in zip(coordinates, tiles.tolist()):
        result.append(terrain._overrides.get(coord,
                      '2' if coord in terrain._settlement_set else chr(tile)))
    return result


def region_grid(terrain, bounds):
    """Exact region letters for a bounded local view, without per-tile dicts."""
    try:
        import numpy as np
    except ImportError:
        return None
    top,left,bottom,right = bounds
    rows = np.repeat(np.arange(top,bottom,dtype=np.int64),right-left)
    columns = np.tile(np.arange(left,right,dtype=np.int64),bottom-top)
    letters = 'cnswe'
    return [letters[index] for index in _regions(np,terrain,rows,columns).tolist()]


def _value(np, seed, x, y, salt):
    ix, iy = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    tx, ty = x-ix, y-iy
    tx, ty = tx*tx*(3-2*tx), ty*ty*(3-2*ty)

    def corner(cx, cy):
        number = ((seed & 0xffffffff) ^ (cx*374761393) ^ (cy*668265263) ^ (salt*1442695041)) & 0xffffffff
        number = ((number ^ (number >> 13))*1274126177) & 0xffffffff
        number = number ^ (number >> 16)
        return number/0xffffffff

    a, b, c, d = corner(ix, iy), corner(ix+1, iy), corner(ix, iy+1), corner(ix+1, iy+1)
    top = a*(1-tx)+b*tx
    bottom = c*(1-tx)+d*tx
    return top*(1-ty)+bottom*ty


def _fractal(np, seed, x, y, salt):
    total, weight, denominator = 0.0, 1.0, 0.0
    for octave in range(3):
        total = total+weight*_value(np, seed, x, y, salt+octave*17)
        denominator += weight
        x, y, weight = x*2, y*2, weight*.5
    return total/denominator


def _regions(np, terrain, rows, columns):
    layout = terrain.layout
    x, y = (columns+.5)/terrain.width*2-1, (rows+.5)/terrain.height*2-1
    result = np.where(np.abs(y) >= np.abs(x), np.where(y < 0, 1, 2), np.where(x < 0, 3, 4))
    ax, ay = np.abs(x), np.abs(y)
    central = (ax < .289) & (ay < .289)
    guaranteed = central | ((ay > .411) & (ay-ax > .121)) | ((ax > .411) & (ax-ay > .121))
    result[central] = 0
    uncertain = ~guaranteed
    if np.any(uncertain):
        a, b = x[uncertain].copy(), y[uncertain].copy()
        c, r = columns[uncertain], rows[uncertain]
        a += (_value(np, layout.noise.seed, c/terrain.width*3, r/terrain.height*3, 91)-.5)*.12
        b += (_value(np, layout.noise.seed, c/terrain.width*3, r/terrain.height*3, 113)-.5)*.12
        local = np.where(np.abs(b) >= np.abs(a), np.where(b < 0, 1, 2), np.where(a < 0, 3, 4))
        local[(np.abs(a) < .35) & (np.abs(b) < .35)] = 0
        result[uncertain] = local
    return result


def _border(np, terrain, rows, columns, major=None):
    major = _regions(np, terrain, rows, columns) if major is None else major
    result = np.zeros(len(rows), dtype=bool)
    for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        result |= _regions(np, terrain, rows+dy, columns+dx) != major
    return result & (rows > 0) & (columns > 0) & (rows < terrain.height-1) & (columns < terrain.width-1)


def _walls(np, terrain, rows, columns, major):
    x, y = (columns+.5)/terrain.width*2-1, (rows+.5)/terrain.height*2-1
    ax, ay, dx, dy = np.abs(x), np.abs(y), 4/terrain.width, 4/terrain.height
    interior = (((ax+dx < .289) & (ay+dy < .289))
                | ((ay-dy > .411) & (ay-ax-dx-dy > .121))
                | ((ax-dx > .411) & (ax-ay-dx-dy > .121)))
    indices = np.flatnonzero(~interior)
    answer = np.zeros(len(rows), dtype=bool)
    if len(indices) == 0: return answer
    # The regional warp changes smoothly over an entire continent. Its value
    # noise derivative is bounded by 1.5; with amplitude .12 and frequency 3,
    # each cross-axis derivative is at most .54/world_dimension. Including the
    # unwarped axis gives 2.54/world_dimension. Certify every point whose whole
    # two-tile neighborhood stays inside one region, then evaluate neighbors
    # only beside a real frontier, rather than across the broad warp band.
    r, c = rows[indices], columns[indices]
    a, b = (c+.5)/terrain.width*2-1, (r+.5)/terrain.height*2-1
    a += (_value(np,terrain.layout.noise.seed,c/terrain.width*3,r/terrain.height*3,91)-.5)*.12
    b += (_value(np,terrain.layout.noise.seed,c/terrain.width*3,r/terrain.height*3,113)-.5)*.12
    ax, ay = np.abs(a), np.abs(b)
    dx, dy = 5.08/terrain.width+1.08/terrain.height+1e-12, 5.08/terrain.height+1.08/terrain.width+1e-12
    central = (ax+dx < .35) & (ay+dy < .35)
    outside = (ax-dx > .35) | (ay-dy > .35)
    same_cardinal = (ay-dy > ax+dx) | (ax-dx > ay+dy)
    indices = indices[~(central | (outside & same_cardinal))]
    if len(indices) == 0: return answer
    rows, columns, major = rows[indices], columns[indices], major[indices]
    result = _border(np, terrain, rows, columns, major)
    if min(terrain.width, terrain.height) >= 120:
        nearby = np.zeros(len(rows), dtype=bool)
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nearby |= _border(np, terrain, rows+dy, columns+dx)
        strength = .18+.82*_fractal(np, terrain.layout.noise.seed,
                                  columns/max(7, terrain.width*.09), rows/max(7, terrain.height*.09), 271)
        # NumPy's decimal rounding can differ at a binary half-way point. The
        # threshold is equivalent except within floating-point noise of .4605;
        # resolve those rare coordinates with Python's historical round.
        strong = strength > .4605
        uncertain = np.abs(strength-.4605) < 1e-12
        if np.any(uncertain):
            strong[uncertain] = [round(float(value), 3) > .46 for value in strength[uncertain]]
        result |= nearby & strong
    answer[indices] = result & (rows > 0) & (columns > 0) & (rows < terrain.height-1) & (columns < terrain.width-1)
    return answer
