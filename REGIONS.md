# Five regions and regional walls

New games use generation 7: a seeded map of Central Continent, Northern Plains,
Southern Border, Eastern Sea and Western Desert. **Whole world** opens a compact
letter map inside the game window; select a layer there or click a tile to pan
the main map. Both map views support **Ctrl + mouse wheel** zoom. The overview
fills the available panel; **Fit world** restores that view after zooming.
The **Regions** layer shows `c/n/s/e/w`. The player starts in an
ordinary Southern Border village and follows the existing academy opening.

The default world has 16,000 × 16,000 tiles, 10 km per tile and 1,000 indexed
settlements (200 per region). Terrain uses deterministic 64 × 64 chunks with a
128-chunk cache; the camera renders enough letters to fill the available panel.
Zooming out expands the camera's world coverage through bounded terrain samples,
up to the whole world, while keeping settlements, caravans and walls visible. The overview
samples the whole world and displays ordinary villages with `V`, cities with
`@`, caravans with `>` and the player with `*`. Physical area is a chosen game
scale of 25.6 billion km², rather than a claim of a precise canonical map.

Zoom and pan requests prepare terrain in an isolated background worker and
discard obsolete requests. Nearby panning reuses overlapping cells. Distant
ground uses a bounded preview (24,000 target sample cells before wall sampling)
and expands to fill the letter panel; settlements, cities and moving markers
keep their exact display bins. The local one-tile-per-letter view remains exact.
These drawing optimizations do not change any village's daily simulation.

| Region | Terrain | Native resources favored | Wall |
| --- | --- | --- | --- |
| Central Continent | Fertile plains, forests and hills | Mixed resources and Food | `C` Saint, white and gold |
| Northern Plains | Grasslands, cold northern snowfields | Strength/Wind; Ice and snow on cold ground | `N` Licorice, green |
| Southern Border | Mountains, deep forests and river valleys | Wood/Poison/Earth | `S` Miasma, purple |
| Western Desert | Dunes, rocky deposits and scattered oases | Earth/Fire/Metal; Water and Wood at oases | `W` Raging Flame, red |
| Eastern Sea | Open sea, islands and coastal settlements | Water; Food and other island resources | `E` Blue Water, blue |

Terrain uses separate coherent noise fields for each region's elevation and
moisture, with another field for eastern islands. The regional boundaries are
slightly warped. The familiar characters remain: `0` plains, `1` forest,
`2` settlement, `3` mountains and `5` river. Passes and crossings are removed.
New characters are `d` dunes, `s` snow, `o` sea and `a` oasis. No roads are drawn.

Travel time is a twelve-hour base distance divided by terrain speed. Plains,
settlements and oases use full speed; forests use two-thirds, dunes use 60%, and
mountains, rivers, sea and snow use 50%. Every interior terrain tile is traversable.

The wall names and colors follow the
[five regional walls described in the novel](https://reverend-insanity.fandom.com/wiki/Five_Regional_Mountain_Range).
The cardinal layout, map scale, noise thresholds and resource weights are game
abstractions rather than a surveyed canon map. Northern Plains remains mostly
grassland rather than a blanket ice biome. Political organizations still use
the game's existing clan model, including in Central Continent.

## Production and trade

Settlement recipes depend on nearby real terrain and regional resource
affinities. Snow supports ice production, vegetation supports timber and herbs,
rocky ground supports minerals, and water supports water resources. All village
recipes remain rank 1–3, predominantly Common rank 1. Rank 4+ resource points
are not introduced. Gu births continue to require actual matching native
material output, and rarity is limited by the matching resource habitat.

If a generated world lacks an everyday material supplier, it selects a suitable
existing settlement for that resource. Northern ice likewise requires actual
cold ground. These choices supply production recipes; they do not add free
goods or imported Gu to inventories. Resource keepers still produce native
Common materials at the ranks they can tend. Local farmland follows the
surrounding habitat, so deserts and cold ground have less farmland than valleys.

Each inhabited district has a market city. City routes connect within each
major region, then across regions. Imports still arrive only through finite
caravan cargo. Caravans reserve the actual feeding materials their Gu need for
both outward and return journeys, including time spent crossing walls.
Generation 7 trading districts follow nearby village clusters, linking land
settlements within 160 tiles in the same region. Each local cluster chooses
a city, while city networks handle longer interregional journeys. Generation 6
retains its 120-tile districts and generation 5 its original divisions. Every settlement receives
its complete market, population, resident Gu and group ledgers at startup.

Local routing uses A* in a bounded area. Distant journeys choose the cheapest
of three physical corridors, calculating costs for every step, including water
and both regional walls. This avoids searching an entire continent; a distant
route is not guaranteed to be the globally shortest path. Caravans still follow
adjacent tiles and pay actual travel and feeding costs.

## Crossing the walls

Each shared frontier contains **both neighboring regions' walls**. Weak sections
are thinner and less resistant, and remain wall tiles; passages do not erase a
wall. Routes select cheaper physical crossings rather than teleporting between
regions. This models the novel's
[regional resistance and weaker crossing sections](https://reverend-insanity.fandom.com/wiki/Gu_World).

In the current mortal game, resistance increases crossing time with cultivation
rank. Rank 3 caravan escorts therefore cross more slowly than a Rank 1 traveler.
Wall crossing time is `round(12 + strength × (16 + 8 × rank²))` hours per tile,
using a seeded local strength. These values model resistance; they are not novel
travel times. The full injury, foreign-Gu suppression, regional qi and Immortal
aperture systems are not implemented.

Convoys travel twelve hours and camp twelve hours per day. Their markers follow
the cumulative cost of the actual route and remain visibly inside slow wall
sections. Return journeys use their own directed route and duration. Water uses
the same speed penalty for player travel and caravan routing, without a separate
boat fee or crossing requirement. Wall crossings do not charge a toll.

## Saving

Generation 7 saves contain a compact terrain descriptor: seed, dimensions,
settlement coordinates and terrain alterations. Unexplored terrain reconstructs
deterministically; population, Gu, stocks and funded journeys restore their
actual saved ledgers. Chunked worlds and large dense saves compress their JSON
with gzip. Save format 22 supports validated JSON/gzip and compact economic rows. Older formats are unsupported.
Start a new game to generate the five-region
landscape. Applications that do not understand generation 7 cannot load its
chunked terrain descriptor.
