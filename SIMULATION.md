# Population and world simulation: invariants and extension points

## State and identity

`VillagePopulation` owns demographic state. Each `Cohort` contains a disjoint,
contiguous resident ID range plus birth day, occupation, social status, rank and
fractional mortality. The sum of living ranges is the population. IDs removed by
death are never reused; births allocate above `next_id`. The invariant is
`living + cumulative deaths == next_id`.

`resident(serial)` resolves one living person with a binary search. `page(offset,
limit)` uses cumulative counts and allocates at most 200 results. It never walks
through the preceding millions of people. Read-only inspection is deterministic
and has no simulation effects. Initial officeholders have pinned names; other
names derive from a stable hash. Duplicate names are allowed, duplicate IDs are not.

Use `change_resident(serial, job=..., status=..., rank=...)` for future individual
events. It isolates at most three ranges while preserving identity and neighbors.
Synchronize the **owning market** to world time before mutations. Changing status
pins the existing name. Do not bypass this interface with a list of NPC objects.
Large numbers of individual exceptions naturally reduce the compression benefit;
the engine does not promise constant memory for billions of unrelated states.

## Complete sortable registry

`ResidentOrder` sorts ID, age, gender, social status, rank and job using cohort
spans and cumulative counts. These fields take O(cohorts log cohorts) setup,
O(cohorts) space and O(log cohorts + viewport size) access, never an N-person list.
Gender splits ranges by ID parity. Sorting ties use numeric resident ID, and
reversed ordering reverses both field and ID. Mutation/day revisions invalidate
cached ordering. Every living ID is included even when deaths leave gaps.

`ResidentTable` is embedded in the existing overlay and renders at most 200 rows.
Clickable headings sort globally, not just the visible rows. Scroll/keyboard,
First/Last and Go to row address the whole population. Stable-ID lookup remains
available for direct contact and office visits.

Names vary per person, so alphabetical sorting requires O(population) indexing.
At <=50,000 residents, `ResidentOrder` caches an in-memory name/ID order. Above
that, a cancellable daemon worker builds a temporary SQLite index in bounded
batches, with a 4 MiB SQLite cache and disk-backed temporary storage. Progress is
visible. Generated and pinned names use the same ordering. UI updates remain on
the Tk thread. Closing the view or switching away during construction cancels
the worker, closes its connection and removes its temporary directory. This
keeps RAM/Tk bounded but does not make scanning two billion names instant or cheap;
disk space and indexing time grow with population, and large SQLite offsets also
cost traversal. A future name-key range index could improve that dimension.

## Local village space and daily routines

`VillageLayout` is a deterministic, virtual local map inside a single existing
world tile. A permanent civic square connects to surrounding residential neighborhoods, farms,
schools, training grounds, workshops and surrounding resource land. The region
and market specialty determine local terrain and production sites. Every living
resident has an address derived from their stable ID and status district; six
consecutive IDs share a courtyard. These are address groups, not stored family
relationships. Births extend the map without moving existing addresses. Dead
or unallocated plots remain unbuilt; no fixed pool of decorative houses stands
in for the actual population. A gated perimeter encloses occupied homes and
district services. Each local cell represents five metres.

`VillageLife` derives schedules and lane routes from actual age, occupation,
status and rank. Staggered guard watches, lessons, work, meals, market visits,
cultivation, rest and walking follow the shared game clock. Children and retired
people have distinct routines. Sleep positions use assigned indoor beds;
commutes include interior aisles and doors, and work shifts include task paths
inside real workplaces. Existing funded team missions, active player
group missions and source caravan duties override ordinary attendance through
`village_context`; people assigned away are counted as outside the village.
This view does not grant wages, duplicate production, buy goods or create NPCs.
The market and population ledgers remain authoritative.

Spatial queries count actual living ID ranges with Morton rectangle arithmetic,
including periodic walking schedules, rather than iterating over every person.
The viewport has bounded occupancy bins with exact integer counts and activity
totals. Every bin can be paged to real IDs; inspection and following resolve the
same identities used by the clan registry. A view of two billion residents is
therefore possible without two billion Python or Canvas objects. A 512-bin full
view still requires background calculation, particularly during commutes; this
does not promise instantaneous individual animation at that scale.

`python -u benchmark_village_map.py` verifies exact totals and measures the
headless 512-bin queries at 09:00 and 06:02. Local Python 3.14 measurements took
211 / 471 ms for 6,000 people and 1,526 / 7,836 ms for two billion with the
centered districts and interior routes. At 1,024 bins, the corresponding
measurements were 245 / 600 ms and 2,070 / 10,460 ms. These timings isolate spatial
calculation, exclude Tk painting and full-world daily settlement, and vary with
hardware and demographic fragmentation. These are demanding exact occupancy
queries, not promised animation frame rates. Neighborhood coverage avoids
scanning empty gaps between districts; bounded route caches retain plain data
and release with their scene.

`VillageView` reuses the bitmap ASCII Canvas. Workers receive detached demographic
snapshots, with no live Gu, market, game or Tk references. New camera input moves
the existing image immediately and cancels obsolete work. Ground frames are
cached separately from time-dependent resident markers. Closing a view cancels
its jobs and retains its UI owner until allocations drain on the main thread.
Local views do not change the game clock, world coordinates or simulation scope.

The Location screen has one full-width Canvas for the village and its surroundings.
Its initial camera fits all neighborhoods; ordinary wheel zoom, Ctrl-wheel, drag
and arrow panning operate on this same space. Distant offices share an explicit
cluster marker that zooms in before choosing a service, avoiding overlapping hit
targets. Distant roofs use representative symbols for real occupied sites; zoomed
tiles retain their detailed art. Service controls float above the map and can be
dismissed without recreating, resizing or recentering it. Routine clock updates
do not reopen dismissed controls.

Homes, routines and positions reconstruct from the saved population, seed,
assignments and pending local travel, so no new save version is required.
Local camera and selected resident are view preferences and reset on reopening.

## Time and economic ordering

The centralized clock and realtime pause/speed controls are described in
[TIME.md](TIME.md). `SimulationTime` now owns the advancement loops formerly in
`Game` and `Loc_sys`; their public time methods delegate to this service.

Time is absolute session days; one year is 360 days. The world calendar starts at
year 103, but population birth dates are offsets from session day zero. Each lazy
advance divides the interval at year boundaries. Within an interval, workforce
counts are constant and food/output are arithmetic. At each boundary:

1. Record the preceding interval's subsistence, surplus, imports and transfers.
2. Apply natural and food-shortage mortality; remove IDs.
3. Awaken approximately half of newly adult clansmen, assign mortal/Gu occupations,
   label retired mortals `Retired`, and consider eligible Gu
   Masters for advancement at ages 25 and 40. Fractional advancement is carried.
4. Add births according to surviving reproductive-age women and food shortage.
5. Fill vacant clan offices from living cultivators of the required rank,
   keeping their existing IDs. Rank advancement preserves their occupation.

Births/status inheritance are aggregate approximations. There are no stored
parent-child links, spouses, pregnancy events, or individual disease histories.
Mortality removes a deterministic prefix of a cohort; it is not a per-person
medical model. This is deliberate compression and must stay explicit in UI/docs.

`TribeMarket.advance(seconds)` is the integration boundary. It passes its economic
callback into `population.advance(days)`. Calling population advancement alone on
a market-owned population would skip market production for that interval. The
pure population API remains useful for isolated simulations and tests.

The simulation performs O(cohorts × elapsed years) demographic work, not
O(people × elapsed days). Tests compare daily, batched, and save-interrupted runs,
including famine. Player transactions are discrete events; preserve their event
times when extending caravan scheduling or background jobs.

`SimulationTime` processes the next caravan event or active work/rent hour,
then settles village flows, wages and lodging in a fixed order. A single large skip
must match repeated small skips. Full-world UI requests yield between single-day
chunks and can be stopped. An active contract limits a requested skip
to its expiration; occupied journeys also check/settle deadlines. A newly nurtured
aperture wall stops a long UI skip between chunks. Local building travel splits
the cultivation clock at arrival: its occupied hours earn no progress, and the
ordinary plan resumes for the remainder. This boundary persists across saves.

## Resources and money

All material stocks use individual units. One Normal Food unit equals one
ration; each person consumes one ration daily. Mortal farmers produce four
rations, Gu farmers four plus four when their primary tending Gu works. Farmland
limits harvest. A 90-day granary is filled before surplus enters market stocks.
Artisan/laborer equivalents produce ten normal units/day; healthy Gu artisans
count twice. Food deficits pause exports. Common ranked tending output requires
fed, qualified keepers (12 units/keeper/day); uncommon and rare exports retain
fixed site production cycles. Ordinary production stops at Rank 3.

`ResidentGu` records disjoint ID ranges per slot, with path, rank, rarity, meal
time, hunger, death and replacement generation. This represents one Gu per owner,
not a shared specimen. A partial feeding splits the range. Demographic changes
intersect ownership with living IDs and add unowned slots for new masters; paid
monthly replacement supplies those slots. Promotion preserves existing Gu.
Inspection allocates only the requested resident's descriptions.

Village economics settle daily: human subsistence, production using the previous
feeding state, finite communal wages, actual Gu feeding purchases, household tool/
fuel/workshop consumption, then levies. Stone transfers use six-decimal balances;
no population-backed market mints daily money. Households share a purse. There
are no individually negotiated NPC purchases or billion separate wallet objects.
Caravans reserve seven days of source needs and target fourteen days of resident
demand after existing/inbound stock. Shortages disable working Gu, reduce future
production, prevent guard mustering and can end in starvation.

Trade quantities remain integers. Marginal per-unit quotes use an integer floor
sum and a binary affordability search; a billion-unit order is logarithmic work.
Storage has a 120,000-unit floor and grows with allocated resident IDs, preserving
existing warehouses when mortality reduces the living population. Excess output
is discarded. Standalone markets without attached populations retain aggregate
compatibility behavior; all gameplay villages have population and Gu ledgers.

## Persistence and large-world evolution

Version 17 embeds explicit primeval-stone wallets, population snapshots,
officeholder relations, caravan ledgers, mission escrow and personal living Gu.
Validation checks
disjoint ranges, supported fields, accounting totals, market/population time
agreement, and the village namespace before restoring an active session. Save capture synchronizes active caravan endpoints to the ledger day,
but does not force every cached settlement to catch up.

Save format 18 restores current ledgers directly. Earlier save formats are unsupported.

The shared clock divides elapsed time at meals, starvation deadlines, weekly
academy payments and backlash recovery. Events run at their actual times, so
large skips and repeated short steps agree. Individual path materials follow existing
resource storage rules; journeys cannot auto-buy meals. Personal Gu costs grow with the number of owned
specimens and meals, independently of resident count. NPC feeding performs work per compressed range and simulated day, rather than
per person. Long histories and many different individual exceptions still add cost.

`clan_exchange.py` transfers real treasury stones or shop materials in return for
spendable contribution. It preserves lifetime merit, local normal reserves and
emergency food, checks the current living steward and reprices marginal units.
`village_view.py` renders clickable character-art buildings inside the location
panel. Changing the display or selecting a building cannot teleport the player or
execute the destination's services before arrival.

## Caravan and contract ledgers

`Geography` shares the saved terrain between map generation, player movement and
caravan routing. Mountains, rivers and regional walls apply travel costs; no
passes or bridges are constructed. Generation 7 terrain is a deterministic
chunk descriptor with all settlement coordinates indexed up front. Only terrain
loading and drawing depend on the camera; every economic ledger advances.
New-world recipes exist only at settlement tiles. Region
metadata and map previews do not materialize markets. Route and recipe caches
belong to their world instance, so discarded games are not retained globally.
Generation 7 routes cache a canonical physical path and its entry-time prefix
sums. Reverse travel reuses that path with directed endpoint costs. Long-distance
routes compare bounded corridor candidates rather than performing a full-world
shortest-path search. Historical routing stays unchanged.

`CaravanNetwork.bootstrap()` prepares every settlement and its Gu shop, assigns
regional market cities, creates physical village/city routes, and enables the
whole-world daily clock. `HubTrade` stores city-owned circuits with finite
manifests, Gu, purses and wages. It performs purchases/sales only at market stops,
returns assets to the city, and derives moving map positions from terrain-weighted
paths. `market_gu.py` advances shared shop stocks and feeding on the same clock;
shop reads do not procure more Gu.
See [WORLD_ECONOMY.md](WORLD_ECONOMY.md) for the concrete rules and invariants.

`ClanMissions` derives postings from real needs and living issuers. Its single
active contract stores terms, issuer ID, deadline and reserved reward. Patrols and
escorts require continued clan membership. Completion, abandonment and expiration
settle escrow exactly once, retain bounded history, and apply clan/personal
relations. A successor does not inherit the previous issuer's personal opinion.
An escort's wage uses existing shipment freight rather than charging another
reward to the treasury. Claiming a posting alone gives no convoy protection bonus.

Population schema 4 assigns approximately half of adult clansmen Gu ranks.
Children and initially enslaved residents remain unawakened. The allocation
carries half-person fractions across cohorts; a few required officeholders make
small villages deviate slightly. Cultivation and occupation are independent. Gu
farmers/artisans keep the larger cultivator population productive. Weighted
100-position allocation wheels carry job and rank fractions across age groups;
allocations cost O(jobs + 100), independent of resident count. Promotion retains
the current job, so a guard becoming Rank 2 does not automatically leave the army.
Awakening occurs at fifteen; academy graduates receive ordinary Gu jobs at sixteen.

## Academy, aperture and group scheduling

`aperture.py` separates essence percentage from wall progress. It integrates
piecewise recovery/consumption on exact hour boundaries, clamps to aptitude and
stops consumption at a completed wall. Repeating daily sea cycles skip by
arithmetic after the periodic state is reached; fractional-hour and saved
continuations use the same boundaries. Training consumes actual essence before
its occupied hours. Absorbed primeval stones are an explicit resource sink.

`teams.Roster` merges eligible cohort intervals into stable five-ID buckets.
Group pages, including the end of billion-person rosters, materialize only their
requested members. Dead IDs leave vacancies; people are never renumbered to fill
a team. Gu offices, children, students and retired residents do not enter ordinary
mission rosters. Study groups explicitly recruit four existing classmates or juniors.

`TeamNetwork` stores a small funded assignment ledger per activated village.
Caravan endpoint activation also activates its resident assignments. Its events
share `CaravanNetwork`'s clock: advance markets, settle caravan events, dispatch
convoys, then settle/dispatch resident tasks. Crew IDs and player teammates are
reserved, so a convoy cannot simultaneously appoint them as guard leaders.
NPC wages move from treasury escrow into households; deliveries move stored food
into granaries and repairs consume normal Wood path supplies. Snapshot restoration
preserves reservations, partial deliveries and history. `progression_state.py`
validates these ledgers together with the academy and finite sea.

The roster represents all eligible residents, while detailed mission work is
bounded by actual village demand, stocks and funding. It is not a separate daily
decision loop for every resident. Their ordinary jobs continue in the cohort
model; mission duties abstract occasional additional service. Independent NPC
wallets, Gu loadouts, combat injuries and novel-specific mission quotas remain future work.

`clan_offices.OFFICES` defines office roles, destinations, appointment ranks and
services. Naming, initial leadership, succession and location options use this
registry. Adding a specialist should extend that registry and migrate the roster,
rather than adding a title with no visit destination. `officeholder(role)` resolves
the current living ID; initial roster names are not used as service providers.

Clan records store sparse `people` opinions by persistent resident ID and
`office_cooldowns` by role/action. Death or replacement does not transfer personal
favor; role cooldowns prevent bypassing appointments by changing the incumbent.
Existing clan services retain their shared contribution, money and cooldown rules.
Meetings occupy the planner so they cannot also produce wages/cultivation. They
run inside the established location panel and travel flow.

## Whole-world performance and measured scale

The start menu's Options screen defaults to 3,000 settlements and ordinary density. The
100× density option exercises billion-resident worlds. All settlements remain
active, including the same production, wages, food, Gu upkeep, scarcity pricing,
caravan and mission rules. Camera distance never switches an economy to a
different model. The low-level builder retains its old default when callers do
not supply `WorldOptions`, so existing saved worlds and API callers stay stable.

Costs now avoid repeated work within a simulation phase:

- Feeding reuses price coefficients, while every payment still observes current
  stocks, money, meal priority and original rounding. Demand schedules share
  derived results; ownership and payments are not merged.
- Trade and mission phases use local route/convoy indexes. Restoring a world or
  leaving the phase discards these transient indexes. Rechecking a completed day
  avoids synchronizing every market again.
- Roster and standings caches invalidate on demographic, readiness and relevant
  birthday changes. Scores no longer construct unseen names or personal Gu panels.
- `advance_steps`/`tick_steps` preserve transaction ordering and yield after
  atomic operations. Tk drains at most 12 ms of work before handling more input;
  one atomic operation can exceed that budget. Stop completes the current time
  step before saving or leaving. Regular time controls and academy term study use
  this path; some short service/travel calls still use the synchronous API.
- Snapshot capture copies each ledger once. Population serialization avoids
  reflective per-field copying. Gu restore validates owners with binary searches
  and overlapping ranges rather than repeatedly scanning all earlier residents.
- Retiring a session deletes its owned root event callbacks, including replaced
  Escape handlers, so menu/new-game cycles do not retain old worlds. A failed
  partial simulation step blocks further play/saving until returning to the menu
  and reloading; it cannot overwrite a valid save with mixed clocks.
- Disk rows share job/path/template symbols and omit repeated field names. They
  expand into the unchanged canonical version-16 save before strict validation.
  Encoding creates one row at a time. Old JSON and gzip saves remain readable;
  atomic replacement and the existing size limits still apply.

On this Windows/Python 3.14 machine, a generation-7 seed-184 benchmark with
3,000 settlements and 100× density prepared **6,390,668,600 living residents**,
3,450,908 population ranges and 1,611,036 Gu ownership ranges. It processed all
settlements for three full days, preserving total currency and synchronized
market, population, resident Gu and shop clocks:

| Operation | Wall time |
| --- | ---: |
| World preparation | 42.755 s |
| First day, including initial convoy/mission dispatch | 16.611 s |
| Second day | 10.440 s |
| Third day | 13.549 s |
| 24 checks of the unchanged third day | 0.036861 s |

Day one had 2,991 physical caravans and 11,550 active resident missions. These are
headless timings, not a frame-rate guarantee. Hardware, stock shortages and
range fragmentation affect cost. In a 1,000-settlement run, 24 unchanged-day
checks fell from about 2.13 s to 0.018 s. The isolated two-day feeding benchmark
fell from 13.581 s to 9.297 s with identical 6,457,320 meals; whole-day speedups
are smaller and workload-dependent.

A real disk round trip of that 3,000-settlement world after day one wrote
49,733,970 bytes, below the existing 64 MB cap. Its restored canonical ledger
matched the original checksum exactly, then every settlement continued for
another day with conserved currency. This verifies current state and continuation,
not unlimited demographic fragmentation or fifty years of history.

Repeat the scale and optional disk/load continuation checks with:

```sh
python -u benchmark_world_scale.py --settlements 3000 --population-multiplier 100 --days 3
python -u benchmark_world_scale.py --settlements 3000 --population-multiplier 100 --days 1 --save-roundtrip
```

Memory still grows with distinct ranges and settlements. A measured 300-town
startup save uses 74.72 MB canonical JSON, 28.32 MB compact JSON and 4.38 MB gzip;
the canonical object graph is much larger than its wire encoding. A large world
needs several GB of RAM while saving/loading. Compression does not mean billions
of independent AI minds, unique wallets or unrelated inventories can fit in RAM.
Long skips still perform every modeled day's work. Snapshot capture is currently
synchronous; disk encoding/validation and world loading use workers.

Beyond this tested scale, the next work is transactional partitioned storage,
regional event queues and safe process workers for independent settlement phases,
with trades committed in the same deterministic order. Sparse individual
relationships, inventories and injuries should keep stable IDs. Cohort coalescing
must preserve future mortality, awakening, promotion and rounding, not merely
today's totals. Extremely fragmented histories can still hit the 64 MB disk,
512 MB decoded or range-count limits; failed writes preserve the previous save.
