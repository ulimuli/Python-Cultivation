"""Read-only economic map layers shared with local tribe generation."""
import random
from functools import lru_cache
from economy import GROUPS, RARITIES, production_schedule, LEGACY_GROUPS

MODES = ('Terrain', 'Production', 'Resource rank', 'Rarity', 'Tribes', 'Routes', 'Danger', 'Regions', 'Land ceiling')
SYMBOLS = dict(zip(GROUPS, 'MWAFEVLISOBPNGDTY'))
COLORS = {'0': '#83a970', '1': '#488362', '2': '#d6b76d', '3': '#adb5ad',
          '*': '#ffdf75', '#': '#88938c', '.': '#3e5145',
          'H': '#8cd67a', 'M': '#9fbbef', 'B': '#e59a76', 'P': '#e1cf7c',
          'C': '#bccbbb', 'U': '#67bfd4', 'R': '#da95df'}
COLORS.update(dict(zip(SYMBOLS.values(), ('#bdced8','#8cd67a','#63bde0','#ef996e','#c3a57b','#91d9b2','#ddd377','#a5dbeb','#e4b488','#bf9ed6','#eb8585','#a8bb6e','#d2aad0','#ece0a6','#a6a6c8','#d4c285','#d2b0ff'))))
COLORS.update({'5': '#8cecff', '6': '#c9b689', '7': '#d49b75', '8': '#ece0a6',
               '=': '#c9b689', '^': '#d49b75', '+': '#ece0a6', '~': '#8cecff',
               'd': '#e4bd78', 's': '#e2f3ff', 'o': '#59b8d3', 'a': '#85c88c'})

REGION_SYMBOLS = {'northern_plains': 'n', 'southern_border': 's',
                  'western_desert': 'w', 'eastern_sea': 'e', 'central_continent': 'c'}
REGION_COLORS = {'n': '#bddcff', 's': '#83be87', 'w': '#e4bd78',
                 'e': '#59b8d3', 'c': '#dfcf8c'}

# These are affinities of the physical habitat, not guaranteed deposits. Cold
# resources need cold ground, timber needs vegetation, and seas favor water.
# Nearby terrain represents the settlement's actual fields and gathering sites.
HABITAT_WEIGHTS = {
    '0': {'Wood path': 2, 'Water path': 1, 'Earth path': 5, 'Wind path': 7,
          'Strength path': 10, 'Food path': 7, 'Sound path': 2, 'Light path': 2,
          'Lightning path': 1, 'Poison path': .5, 'Soul path': .2, 'Blood path': .2},
    '1': {'Wood path': 20, 'Water path': 3, 'Earth path': 5, 'Wind path': 2,
          'Strength path': 6, 'Food path': 5, 'Poison path': 8, 'Sound path': 3,
          'Dark path': 3, 'Light path': .5, 'Soul path': .3, 'Blood path': .3},
    '3': {'Metal path': 18, 'Earth path': 14, 'Fire path': 5, 'Wind path': 5,
          'Ice and snow path': 1, 'Strength path': 5, 'Lightning path': 3,
          'Sound path': 2, 'Dark path': 2, 'Food path': .5, 'Wood path': .5},
    '5': {'Water path': 24, 'Wood path': 6, 'Earth path': 3, 'Food path': 10,
          'Strength path': 3, 'Poison path': 2, 'Sound path': 2, 'Wind path': 1},
    's': {'Ice and snow path': 28, 'Wind path': 8, 'Strength path': 8,
          'Water path': 3, 'Earth path': 3, 'Food path': 3, 'Metal path': 1,
          'Wood path': .5, 'Light path': 2, 'Sound path': 1},
    'd': {'Earth path': 18, 'Metal path': 8, 'Fire path': 18, 'Wind path': 10,
          'Strength path': 5, 'Poison path': 3, 'Light path': 3, 'Dark path': 1,
          'Sound path': 1, 'Food path': .5},
    'a': {'Water path': 16, 'Wood path': 15, 'Food path': 15, 'Earth path': 5,
          'Strength path': 5, 'Poison path': 2, 'Wind path': 2, 'Sound path': 2},
    'o': {'Water path': 36, 'Food path': 12, 'Wind path': 6,
          'Lightning path': 4, 'Strength path': 4, 'Light path': 2, 'Sound path': 2},
}
REGIONAL_WEIGHTS = {
    'northern_plains': {'Ice and snow path': 4, 'Strength path': 2.5, 'Wind path': 2,
                        'Wood path': .7, 'Poison path': .5, 'Fire path': .5},
    'southern_border': {'Wood path': 2, 'Poison path': 2, 'Earth path': 1.5,
                        'Water path': 1.2, 'Ice and snow path': .1},
    'western_desert': {'Metal path': 2, 'Fire path': 2, 'Earth path': 1.6,
                       'Wood path': .6, 'Ice and snow path': .1},
    'eastern_sea': {'Water path': 3.5, 'Food path': 1.5, 'Lightning path': 1.3,
                    'Ice and snow path': .1},
    'central_continent': {},
}
STAPLE_PATHS = ('Wood path', 'Metal path', 'Earth path', 'Water path', 'Fire path')


class WorldEconomy:
    def __init__(self, seed, generation=2, travel_version=2):
        self.seed = seed
        self.generation = generation
        self.travel_version = travel_version
        self.geography = None
        self.hubs = {}
        self.specs = lru_cache(maxsize=40000)(self._specs)

    def attach(self, terrain):
        from geography import Geography
        options = {'generation': self.generation} if self.generation >= 5 else {}
        self.geography = Geography(terrain, self.seed, 64 if self.generation >= 4 else 32,
                                   travel_version=self.travel_version, **options)
        self.settlement_indices = {coord: n for n, coord in enumerate(self.geography.settlements)}
        self.staple_sites = {}
        self.staple_sites = self._staple_sites() if self.generation >= 5 else {}
        self.specs.cache_clear()

    def habitat_weights(self, coord):
        """Path probabilities derived from the major region and nearby ground."""
        region = self.geography.region(coord)
        row, col = coord
        samples = {}
        for r in range(max(1, row-2), min(self.geography.height-1, row+3)):
            for c in range(max(1, col-2), min(self.geography.width-1, col+3)):
                tile = self.geography.tile((r,c))
                tile = {'6': '0', '7': '3', '8': '5'}.get(tile, tile)
                if tile in HABITAT_WEIGHTS:
                    samples[tile] = samples.get(tile, 0) + (2 if abs(r-row)+abs(c-col) <= 1 else 1)
        if not samples:
            tile = region.get('terrain', '0')
            samples[tile if tile in HABITAT_WEIGHTS else '0'] = 1
        weights = {path: sum(HABITAT_WEIGHTS[tile].get(path, 0)*amount
                             for tile, amount in samples.items()) for path in GROUPS}
        for path, multiplier in REGIONAL_WEIGHTS.get(region.get('major_region'), {}).items():
            weights[path] *= multiplier
        # Staple crops are produced by farmers independently of cultivation.
        weights['Food path'] *= .002
        weights['Wisdom path']=weights['Soul path']*.5
        return weights

    def _staple_sites(self):
        """Secure basic suppliers only where the habitat supports them.

        Unlike the old first-sixteen-settlements shortcut, timber is placed by
        vegetation, metal by rocky terrain and water by rivers or oases. Small
        districts can still need imports; no deposit is fabricated to fill a slot.
        """
        by_region = {}
        weights = {}
        for coord in self.geography.settlements:
            info = self.geography.region(coord)
            by_region.setdefault(info.get('major_region'), []).append(coord)
            weights[coord] = self.habitat_weights(coord)
        sites = {}
        for region, coordinates in sorted(by_region.items()):
            # Larger regions get two suppliers of each basic path, while the
            # remaining settlements retain their weighted local specialties.
            copies = 2 if len(coordinates) >= 60 else 1 if len(coordinates) >= 12 else 0
            for copy in range(copies):
                for path in STAPLE_PATHS:
                    candidates = [coord for coord in coordinates if coord not in sites
                                  and weights[coord][path] > 0]
                    if not candidates:
                        continue
                    def suitability(coord):
                        nearby = weights[coord]
                        jitter = random.Random(f'{self.seed}:staple:{region}:{path}:{copy}:{coord}').uniform(.9, 1.1)
                        return nearby[path]/sum(nearby.values())*jitter, coord
                    sites[max(candidates, key=suitability)] = path
        # Small maps contain only a handful of villages per region. Preserve
        # their weighted native recipes, correcting only paths absent worldwide.
        # Such regions must import the supplies they cannot grow locally.
        native, counts = {}, {}
        for coord, nearby in weights.items():
            rng = random.Random(f'{self.seed}:{coord}:2:five-regions')
            path = sites.get(coord) or rng.choices(GROUPS, weights=[nearby.get(group, 0) for group in GROUPS])[0]
            native[coord] = path
            counts[path] = counts.get(path, 0)+1
        for path in STAPLE_PATHS:
            if counts.get(path, 0):
                continue
            candidates = [coord for coord in weights if coord not in sites and weights[coord][path] > 0
                          and (native[coord] not in STAPLE_PATHS or counts[native[coord]] > 1)]
            if not candidates:
                continue
            def suitability(coord):
                nearby = weights[coord]
                jitter = random.Random(f'{self.seed}:staple:world:{path}:{coord}').uniform(.9, 1.1)
                return nearby[path]/sum(nearby.values())*jitter, coord
            coord = max(candidates, key=suitability)
            counts[native[coord]] -= 1
            counts[path] = 1
            native[coord] = sites[coord] = path
        north = by_region.get('northern_plains', ())
        ice = 'Ice and snow path'
        if north and not any(native[coord] == ice for coord in north):
            # A village in the snowy far north should actually supply its cold
            # materials. Plain grassland or a token rocky patch cannot qualify.
            candidates = [coord for coord in north if coord not in sites
                          and weights[coord][ice]/sum(weights[coord].values()) >= .3
                          and (native[coord] not in STAPLE_PATHS or counts[native[coord]] > 1)]
            if candidates:
                coord = max(candidates, key=lambda p: (weights[p][ice]/sum(weights[p].values()), p))
                sites[coord] = ice
        return sites

    def _regional_specs(self, coord, terrain):
        if str(terrain) != '2':
            return ()
        rng = random.Random(f'{self.seed}:{coord}:{terrain}:five-regions')
        weights = self.habitat_weights(coord) if self.geography else HABITAT_WEIGHTS['0']
        if coord in getattr(self, 'staple_sites', {}):
            return ((self.staple_sites[coord], 1, 'Common'),)
        path = rng.choices(GROUPS, weights=[weights.get(group, 0) for group in GROUPS])[0]
        rank = rng.choices((1, 2, 3), weights=(94, 5, 1))[0]
        rarity = rng.choices(RARITIES, weights=(97, 2.8, .2))[0]
        return ((path, rank, rarity),)

    def _specs(self, coord, terrain):
        """Small immutable recipes, not inventories or live markets.

        Coordinate-local randomness makes visiting and previewing agree and
        leaves combat and other gameplay randomness untouched.
        """
        if self.generation >= 5:
            return self._regional_specs(coord, terrain)
        if str(terrain) == '3':
            return ()
        if self.generation >= 3 and str(terrain) != '2':
            return ()
        rng = random.Random(f'{self.seed}:{coord}:{terrain}')
        count = 1 if self.generation >= 3 else rng.randint(2, 4)
        if self.generation == 1:
            # Preserve old world's coordinate recipes during save migration.
            old = tuple(LEGACY_GROUPS)
            preferred = {'0': 'Provisions', '1': 'Herbs', '2': 'Minerals'}.get(str(terrain), 'Beast materials')
            groups = [LEGACY_GROUPS[g] for g in [preferred] + rng.sample([g for g in old if g != preferred], count - 1)]
        else:
            preferred = (self.geography.region(coord)['specialty'] if self.generation >= 3 and self.geography
                         else {'0': 'Earth path', '1': 'Wood path', '2': 'Metal path'}.get(str(terrain), 'Strength path'))
            if self.generation >= 3 and rng.random() < .45:
                preferred = rng.choice(('Metal path', 'Wood path', 'Earth path', 'Food path', 'Water path'))
            groups = [preferred]
            if self.generation >= 4:
                # Guarantee producers of basic imports, then cover the other
                # paths in a sufficiently large world. Recipes remain local.
                essentials = ('Wood path', 'Metal path', 'Earth path', 'Water path', 'Fire path')
                paths = essentials + tuple(g for g in GROUPS if g not in essentials and g!='Wisdom path')
                index = self.settlement_indices.get(coord, len(paths))
                if index < len(paths):
                    groups = [paths[index]]
            while len(groups) < count:
                candidates = [g for g in GROUPS if g not in groups and g!='Wisdom path']
                weights = [8 if g in GROUPS[:5] else 1 if g in ('Blood path', 'Soul path', 'Food path') else 3 for g in candidates]
                groups.append(rng.choices(candidates, weights=weights)[0])
        specs = []
        for group in groups:
            rank = rng.choices((1, 2, 3), weights=(94, 5, 1))[0]
            rarity = rng.choices(RARITIES, weights=(97, 2.8, 0.2))[0]
            specs.append((group, rank, rarity))
        return tuple(specs)

    def symbol(self, coord, terrain, mode, group='All goods'):
        original_terrain = terrain
        # Old road tiles remain in saved route ledgers for timing compatibility;
        # show their ground as plains rather than drawing roads across the world.
        terrain = {'6': '0', '7': '3', '8': '5'}.get(terrain, terrain)
        if self.generation >= 5 and terrain in 'CNSEW':
            return terrain
        if mode == 'Terrain':
            return '@' if coord in self.hubs else terrain
        # Rivers remain landmarks even when filtering producers.
        if terrain == '5':
            return '~'
        if mode == 'Land ceiling':
            if self.generation<5 and terrain!='2':return '#' if terrain=='3' else '.'
            from territory import terrain_path,potential,inside
            if self.geography and not inside(self.geography,coord):return '.'
            town=terrain=='2' or coord in getattr(self,'settlement_indices',{})
            if group!='All goods':
                if town:
                    if not any(row[0]==group for row in self.specs(coord,'2')):return '.'
                elif terrain_path(self.seed,coord,original_terrain)!=group:return '.'
            return '3' if town else str(potential(self.seed,coord))
        if mode == 'Regions':
            if self.generation >= 5 and self.geography:
                return REGION_SYMBOLS[self.geography.region(coord)['major_region']]
            # Historic worlds have coordinate-local districts, not the five
            # regions. Keep their terrain readable instead of inventing borders.
            return '#' if terrain == '3' else '.'
        if mode == 'Routes':
            if coord in self.hubs:
                return '@'
            return {'2': 'V', 'o': '~'}.get(terrain, '#' if terrain == '3' else '.')
        if mode == 'Danger':
            return {'2': 'L', '6': 'L', '8': 'M', '0': 'M', '1': 'H', '7': 'H', '3': '#', '5': '~',
                    'd': 'H', 's': 'H', 'o': 'M', 'a': 'L'}.get(terrain, '.')
        if terrain == '3':
            return '#'
        if self.generation >= 3 and terrain != '2':
            # Settlement economies have no wilderness shops. Avoid caching
            # hundreds of thousands of empty recipes when drawing large maps.
            return '.'
        specs = [s for s in self.specs(coord, original_terrain) if group == 'All goods' or s[0] == group]
        if not specs:
            return '.'
        if mode == 'Production':
            # Each tribe also makes normal goods; highest ranked-product output wins.
            best = max(specs, key=lambda s: production_schedule(s[1], s[2])[0] / production_schedule(s[1], s[2])[1])
            return SYMBOLS[best[0]]
        if mode == 'Resource rank':
            return str(max(s[1] for s in specs))
        if mode == 'Rarity':
            return 'CUR'[max(RARITIES.index(s[2]) for s in specs)]
        if mode == 'Tribes':
            return str(len(specs))
        raise ValueError(f'Unknown map mode: {mode}')

    def color(self, coord, terrain, mode, symbol=None):
        """Separate wall/region colors from identical production-map letters."""
        symbol = self.symbol(coord, terrain, mode) if symbol is None else symbol
        if self.generation >= 5 and terrain in 'CNSEW' and self.geography:
            from regions import REGION_INFO
            return next(info['wall_color'] for info in REGION_INFO.values() if info['wall_code'] == terrain)
        if mode == 'Regions' and self.generation >= 5 and symbol in REGION_COLORS:
            return REGION_COLORS[symbol]
        return COLORS.get(symbol, '#b7bfae')


def legend(mode):
    descriptions = {
        'Terrain': '0 plains | 1 forest | 2 village | 3 mountains | 5 river | d desert | s snow | o sea | a oasis',
        'Production': ' | '.join(f'{symbol} {path.removesuffix(" path")}' for path, symbol in SYMBOLS.items()),
        'Resource rank': '1-3 resource rank',
        'Land ceiling': '1–5 natural limit · filter by path · click a tile for ownership · zoom in for exact tiles',
        'Rarity': 'C common | U uncommon | R rare',
        'Tribes': 'Number of producing clans',
        'Routes': 'V village | ~ water | mountains and water: 50% travel speed',
        'Danger': 'L lower | M moderate | H higher terrain danger | ~ river',
        'Regions': 'n Northern Plains | s Southern Border | w Western Desert | e Eastern Sea | c Central Continent | V village in overview',
    }
    suffix = '' if mode in ('Terrain', 'Regions','Land ceiling') else (' | # mountain | . wilderness' if mode in ('Routes', 'Danger')
              else ' | # mountain | ~ river | . no producer')
    return descriptions[mode] + ' | C/N/S/E/W regional walls | @ market city | > caravan | * you' + suffix
