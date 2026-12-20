# Whole-world economy and regional market cities

New worlds prepare every settlement, its residents, owned Gu, stocks and Gu shop
at game start. Production, consumption, refinement and trade use the same daily
clock, whether the player visits a settlement or opens its panel. A village
does not receive a new population or inventory when discovered.

## Cities and geography

Generation 7 uses the five major regions, separate terrain noise and physically
visible regional walls. Each region has inhabited trading districts and market
capitals serving nearby village clusters. Its 16,000 × 16,000 world defaults to
3,000 settlements in the character creator, each with its complete economy.
You can select 1,000 instead and choose ordinary, 10× or 100× population density.
Ordinary density retains the existing village/city sizes; higher density is an
explicit scale setting rather than a claim about a particular novel clan.
Terrain loads in chunks;
simulation does not depend on the camera or distance from the player.
Resource recipes follow nearby habitat; caravans traverse both walls
at borders and use vessels on sea routes. See [REGIONS.md](REGIONS.md).

Capitals occupy settlement tiles and start with 30,000–90,000 residents;
ordinary villages start with 1,200–9,000. The starting village stays ordinary
when another settlement can be the capital. City names use their ruling clan's
surname. Population settings scale these starting sizes.

Cities connect to their region's villages. A spanning tree connects reachable
cities so goods can pass between regions. Mountains and water halve travel speed;
they do not require passes or crossings. No world roads are drawn or generated.

The character map shows **@** for a market city, **>** for a caravan and **\*** for
the player. Caravan locations follow the actual weighted terrain path; they
travel twelve hours per day and camp for twelve. Preparation, fog delays, trading
stops and return journeys all appear on the map. Player and city symbols take
priority when several objects share a tile. Click the tile to inspect them.

The Caravans panel lists routes and moving convoys with their position, cargo,
Gu, purse and owner. Select a convoy to inspect its manifest, then show its path
on the map. Cities use the existing embedded location and Gu market panels.

Large-world routes search bounded local terrain and compare three actual tile
corridors for distant destinations. They include each terrain and wall delay,
without allocating a continent-sized search grid. Distant routing favors bounded
startup work over a guarantee of the globally optimal path.

## Actual goods, actual payments

Every newly dispatched caravan belongs to a market city. It loads goods from
that city's warehouse and receives a purchase purse and reserved crew wage from
the city treasury. Cargo immediately leaves the warehouse. A distinct living,
fed Rank 3 guard leads each circuit; a missing guard postpones departure.

At its destination, the convoy sells supplies against actual local demand and
available primeval stones. Human food can fill the granary; other goods enter
warehouse stock. The convoy buys local surplus after protecting village feeding
reserves. Cities can also sell imported goods onward. The convoy stays for a day,
travels home, returns its remaining goods and Gu to storage, returns its purse
to the treasury, and pays its crew from the reserved wage. Full warehouses leave
the goods aboard until there is room. Cargo loss removes actual goods and Gu.

Villages retain local farming and specialty production. **Caravans are their
external supply channel.** Foreign goods cannot be sold directly into village
stores by the player; market cities accept them. Foreign Gu follow the same
rule. Workshop import requests go through the caravan network. Local duties,
granary contributions, academy assignments and local trades remain available.

Opening inventories are finite assets representing trade before the game began.
New-world villages receive up to ninety days of opening feeding/equipment
reserves, bounded by storage. They never receive a recurring imported-stock
reset. City and household wealth also begin as finite assets; trade, feeding,
refinement, wages and taxes transfer existing stones between accounts.

## Dynamic resource prices

Every resource path, rank and rarity has a local marginal price. A month's
resident feeding and household consumption sets its stock target, with smaller
trade reserves for goods without regular local consumers. Scarcity raises prices;
surplus lowers them. Native production receives a local price adjustment. Each
unit entering or leaving storage moves the quote, so splitting a trade gives the
same total as buying its units together. Integer microstone sums and binary
affordability searches keep large trades efficient.

NPC Gu meals, household equipment and replacements pay the actual local retail
quote from household funds. Daily wages reflect current needs and prices, and
can only transfer money available in the treasury.

Caravans sell into real shortages and evaluate return purchases against the
home market's projected buying price, freight and route risk. Essential supplies
can take priority over the margin; surplus purchases need a profitable spread.
Returning cargo counts as incoming stock, avoiding repeated orders for the same
import. The **Local prices** button in the caravan panel shows stocks, demand,
stock targets, asking prices and buying prices.

New circuits record loading cost, purchases, sales revenue, freight and returned
inventory value. Their profit includes returned stock valued conservatively at
the home market's bid; realised profit counts sales revenue against costs. These
figures account for existing assets rather than creating stones. Older journeys
with unknown historical loading costs display that their margin is unavailable.

The [shared mission hall and groups](GROUPS_AND_MISSIONS.md) use these same clan
stocks, households, treasuries and travelling caravans.

## Gu commerce

The player Gu shop and caravan traders share the same finite inventory from
`GuNetwork.state['markets']`. Every settlement shop starts once. Opening a shop
does not generate Gu or reset its stocks. Gu births follow actual matching
path/rank/rarity resource production. There are no restock calendars or Gu stock
capacities. Foreign specimens arrive through caravans; local discovery missions
reserve and capture wild specimens. NPC replacements buy existing inventory.
See [Gu supply](GU_WORMS.md) for the compact catalogue and academy selection.

Shop Gu and carried specimens consume matching path/rank/rarity materials at
their feeding intervals. Cargo provisions are withdrawn from actual city stocks,
and return-leg provisions are purchased at the visited market. Starving carried
Gu cannot be sold; they can die after their feeding grace period. A sale can
also supply the new owner's food from the caravan's manifest. NPC personal Gu
retain their separate, compressed ownership ledger and communal household upkeep.

## Saving, performance and references

Save format 18 restores current ledgers directly. Earlier save formats are unsupported.

Residents and their personal Gu stay in compressed ID ranges; preparing a large
city does not allocate one Python object per person. Work scales with villages,
ownership ranges and simulated days. Month/year UI advances yield between
individual market, convoy and mission operations with a 12 ms UI work budget.
Stop finishes the current time step, and queued saves/menu requests wait for it
to settle completely. Long skips still process every day's
economic events, so a fifty-year full-world simulation is substantial work.
Billions of residents can be represented
compactly; millions of settlements still require partitioned scheduling and
partitioned economic persistence beyond the current in-memory ledgers. See
[SIMULATION.md](SIMULATION.md) for measured scale, reproducible benchmarks and
the remaining memory and scheduling limits.

The protected mountain trade, Gu stalls and beast/fog interruptions draw from
[Chapter 39, Toad Caravan Merchant](https://www.webnovel.com/book/reverend-insanity_7996858406002505/toad-caravan-merchant_21887780774804928).
The city trade model draws on
[Chapter 261, Shang Clan Inner City](https://www.webnovel.com/book/reverend-insanity_7996858406002505/shang-clan-inner-city_28632857530393882).
One capital per region and exclusive city dispatch are game rules requested for
this simulation. These procedural cities are inspired by merchant clans; they
are not copies of Shang Clan City's canonical population or cultivation strength.
Named Gu diets remain the previously requested path-resource abstraction.
