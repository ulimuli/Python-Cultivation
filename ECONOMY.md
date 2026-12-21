# Individual resources and village Gu

Stock numbers count individual units. Each Gu meal removes **one** matching
resource from the same stocks used by inventory, production and trade. One
Normal Food unit adds one granary ration. Resource rank and rarity still apply;
feeding requires the Gu's own path, current rank and Common/Uncommon/Rare tier.
An upgrade requires that path and tier one resource rank higher.

## Balance

Previous material quantities and production cycles convert at 250 units per
material lot, or 1,000 units per Normal Food lot. Base prices divide by the same
factor. Fractions of a primeval stone are supported to six decimal places; these
are accounting values, not a new currency. Individual marginal prices still
rise when a market loses stock. Batch trades use an integer floor sum and binary
search, so Buying max does not loop through a billion individual units.

Settlement worlds price every resource against local stock and actual resident
feeding/equipment demand. NPC households pay those same marginal retail prices.
Caravans compare source quotes with projected destination bids and route costs,
while prioritizing essential shortages. The caravan panel's **Local prices**
table exposes stocks, targets and quotes. See [Dynamic resource prices in the
world economy](WORLD_ECONOMY.md#dynamic-resource-prices) for the accounting model.

Ordinary workers produce ten normal material units per day. Gu artisans count
twice while their primary tending Gu is fed. Qualified resource keepers with
working Gu produce twelve Common units per day at their supported ranks. Rare
and Uncommon village specialties retain fixed, slower production cycles rather
than multiplying with population. No ordinary production creates Rank 4+ goods.

Farmland and the 90-day granary remain separate from market stocks. Everyone
needs one daily ration. Mortal farmers harvest four rations/day; Gu farmers
harvest four plus four with a working tending Gu. Surplus enters market stock
only after daily consumption and the granary reserve. Household tool, repair,
water and fuel consumption varies with residents and occupations.

## Resident ownership and demand

Each Gu Master starts with a rank-appropriate loadout. Students have one Gu;
productive workers and guards have a primary and skin Gu; higher-rank guards and
officeholders have an additional specimen. Ordinary loadouts favor the clan's
resource path. Supplemental movement Gu and household inputs create imports.
Officeholders' additional Gu follow the clan export tier. Mortals, children and
enslaved residents do not automatically gain Gu.

NPC definitions are editable `resident_templates` in `gu_catalogue.json`.
Their procedural path names are game abstractions. The seven named player Gu
retain their own abilities, letter art, feeding intervals and grace periods.

One saved range represents one specimen for each living owner in that range.
Meal scheduling, hunger, starvation and replacement generation are persistent.
Short stock splits ownership ranges so only the supplied villagers eat. Human
food and Gu food both leave real stores. Wages, feeding payments, levies and Gu
replacement payments circulate existing stones between the clan treasury and
communal household savings. Unavailable stock or money causes an unmet meal.

Hungry primary Gu stop tending work and prevent mission or caravan mustering.
Starved specimens stay dead; inspecting residents cannot replace them. Replacements
require a living specimen and enough savings to pay the local price. Newly
awakened residents also need this paid acquisition. Promotions retain existing
lower-rank Gu. Gu and owner rank are distinct; a higher-rank Gu cannot work for
an owner whose aperture is below it.

Every settlement now runs from game start. Regional market cities own caravans
that buy local surplus and sell actual carried supplies on arrival, then return
home. They keep source feeding reserves and request supplies using household,
Gu and granary needs, adjusted for journey duration and incoming cargo. Neither
shops nor caravans receive recurring foreign stock resets. See
[WORLD_ECONOMY.md](WORLD_ECONOMY.md) for circuit and city rules.
Missions, academy assignments, clan donations and office deliveries use the same individual
units, with no hidden multiplication when goods enter a granary.

Select a resident in **Clan → residents** to see their Gu, conditions and exact
resource needs. The village overview shows owned, hungry and lost Gu totals.
Markets and village panels show the resulting live stocks and production status.
Resource map layers retain their existing production-potential previews. The character art and embedded panels are retained.

## Saving and scale

Save format 22 restores current ledgers directly. Earlier save formats are unsupported.

Costs scale with ownership ranges and simulated days, rather than with people.
Two billion residents therefore do not require two billion NPC or Gu objects.
Detailed individual exceptions increase the number of ranges. Human households
share budgets; this does not simulate separate shops, family ties or individual
accounts. Long histories and large numbers of activated villages still add work.

Run `python benchmark_resident_gu.py` for a 30-day simulation and save-size
measurement at 6,000, one million and two billion residents.


## Personal finances in Update 1

The mission hall divides an NPC reward among the actual participants. The
money moves out of escrow or household funds once. A resident's lifetime
earnings are a history, while the wallet holds spendable stones.

On payday the village shares at most 10% of funded wages with eligible
active residents. Signed household orders take priority. Rank and occupation
weight the shares. Kin can share a basic allowance when a working Gu dies.
A resident pays for a breakthrough from the wallet first. The household
can cover the remainder from uncommitted savings.

Private shopping prioritizes road rations, feed and an imminent major wall.
Residents can sell a fed specimen before an upgrade,
or offer one for sale when future meals are unaffordable. Hungry Gu cannot
be sold. Private Gu follow their catalogue meal intervals and grace periods.

If all working resource keepers lack fed Gu, idle keepers can gather at most
15 common Rank 1 units of their local specialty per person per month. Each
unit consumes a ration above a 30-day reserve. No emergency gathering occurs
during a shortage or when the warehouse is full.
