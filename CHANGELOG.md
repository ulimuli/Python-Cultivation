# Update 2 — Foundations of the Mortal World (v0.3.0)

- Common materials feed Gu. Higher ranks split five ways per step within
  a path. Plan a month of shared meals in Inventory. Wisdom has its own supply.
- [Clan territory](TERRITORY.md) gives world tiles a single path and a natural
  rank ceiling. Sponsor expansion, develop outposts and trade their harvests.
- Choose a name once. World setup keeps the map preset and seed together.
  Advanced world settings contain dimensions, settlement count and population.
- Inventory brings loadout, materials and Gu care together. The combat panel
  shows the opening cost and any shortfall. The Journal accounts for Gu that
  share food. Check the exact balance in Materials.
- Commission temporary [Academy patterns](GU_WORMS.md) at mortal ranks 1–5.
  Normal markets, academy grants and habitat births keep their existing pools.
- Combat runs automatically. Prepare equipment, health and essence first.
  Compare equipment changes in Inventory. Inspect the latest academy fight
  and monthly balances from the main menu.
- Choose world visibility and death rules at creation. Tune beast numbers,
  outpost yields, border aggression and cache frequency.
- Claim personal or group land, scout and gather in the field, reinforce
  threatened outposts and manage clan stock with a council mandate.
- Find sellers, plan journeys and budget automatic food purchases.
- Mission rows show personal earnings and group equivalent contracts. Search
  the village register by name or role. Open Village economy for the totals.
- After graduation, change ambitions in the personal Journal and review
  school results in History.

Start a fresh world. See [the quick start and screenshots](README.md),
[territory rules](TERRITORY.md) and [Gu care](GU_WORMS.md).

## Balance still under review

Run `python benchmark_food_year.py` for the six starting-village supply trials.
The buyer has ample stones and no travel or gathering. In these seeds, Rank 2–5
Moonlight Gu missed their first meals. Check supplies before upgrading.
The same script compares twelve funded Rank 5 outpost trials across three seeds.
Starting with five units and buying ten at each harvest covered 24 meals
in all three worlds. Waiting until meals were due failed in all three.
A 30-day reserve order also covered all 24 meals with a starting reserve of five units.
The trials assume enough money to develop the land immediately. Progression
costs and Academy patterns still need longer career testing.

### Reproducible checks

Run these commands from the game directory with the renderer installed.

| Check | Command |
| --- | --- |
| New systems | `python -m unittest test_update2 test_territory` |
| All tests | `python -m unittest discover` |
| Feeding | `python benchmark_food_year.py` |
| Progression and territories | `python benchmark_update2.py` |
| Automatic duels | `python benchmark_mortal_combat.py` |
| World economy and save continuity | `python benchmark_world_scale.py --settlements 100 --population-multiplier 1 --days 3 --save-roundtrip` |

The cultivation check begins at 15 with eight hours of training a day,
one attempted breakthrough per month and no jobs, upkeep or special methods.
With 2,000 stones, the 95% aptitude master reached Rank 5 initial at age 47.2
and peak at 89.4. At 85% the master reached Rank 5 initial at 50.9 and hit
the aptitude limit. With 30 stones and no earnings, neither passed Rank 2.
These are isolated training runs. A career with travel and expenses will differ.

The three 64 × 64 worlds with five settlements each ran ten years without player
investment. Seeds 143, 144 and 145 developed 16, 16 and 15 outposts respectively.
None reached Rank 5. A separate controlled case with adjacent suitable terrain,
a pro-expansion council and 180,000 stones reached Rank 5 in five decisions.

Across 250 seeded duels for each case, a fully equipped Rank 2 initial master
beat a Rank 1 initial master 250 times and lost all 250 bouts when starting
without essence. The Rank 5 initial master beat Rank 4 initial 194 times.
The benchmark uses two specified Gu and does not cover every build.

### Current boundaries

- Clan management covers outpost output. An Elder can obtain a distribution
  mandate without replacing the living clan head. Stock is divided between
  the market and storehouse. Withdrawals cost contribution.
- Field jobs are on-site actions alongside the regular Mission Board. There
  is no dedicated transport fleet for outpost harvests. Markets receive their
  share monthly. Caravans trade supplies between settlements.
- Journey planning uses direct cardinal steps within 100 tiles. Market reports
  can go stale. Automatic reserve orders only buy while local.
- The death setting controls succession and active-slot saving. Older copies
  and separate autosaves remain loadable. Fog conceals map cells and material
  reports. Other lists can reveal names and destinations.
- Academy patterns temporarily fill missing path and ability combinations.
  Advanced diplomacy, auctions, rescue and sabotage contracts, new starting
  careers and a full clan leadership election remain future work.

# Update 1 — The Mortal World

Start a **fresh world**. Save format 22 stores aperture reserves, district actors,
village careers and personal assets. Earlier saves are unsupported. Starting
a new game leaves the old slots in place until you overwrite them.

## What to try

1. Open **Character** after awakening. Check your aptitude, current essence,
   wall progress and combat strength. In **Inventory**, hover over a statistic
   or select it to inspect its sources. Compare your control budget before
   and after changing Gu.
2. Open **Village Residents & Economy**. Choose a Gu Master and note their
   ID, wallet, assignment and private Gu. Spar with a healthy, available
   resident for one hour. Revisit the same ID after a mission or payday.
3. Pick a posting, follow the group into the wilderness and return to the
   hall. The posting compares the required rank with yours. It cannot
   predict an ambush or guarantee victory.
4. Compare a market's shortfall with the supplies at another settlement.
   Look for caravan cargo and journeys in the tile details. The village
   acts as a service hub. Travel time applies to journeys outside it.

## Cultivation and combat

The sandbox spans four stages in each of five mortal ranks. Each stage has
its own essence. The balance model doubles quality within a rank and triples
it from peak to the next initial stage. A full major rank therefore represents
24 times the initial-stage quality of the previous rank. This changes essence
costs. It does not multiply damage directly. Unspent lower-stage reserves
retain their original quality.

The four major breakthroughs cost 10, 50, 250 and 1,250 stones plus essence.
Aptitude limits natural advancement. Special opportunities can improve aptitude
or extend a life. Rank 5 peak is the current limit. The world follows the
player's own history.

Unified Attack and Defense apply to players and sparring opponents. Control
limits the active set. Focus can expand it. Training, healing and cultivation
Gu have separate actions. In a spar both sides commit essence. Speed, tempo,
rank, stage and a seeded roll decide who acts first. The spar stops at 35 HP
or below, or after twelve rounds. These are game balance choices.

## Towns and the wilderness

- The material registry covers 240 ranked combinations across 16 paths.
  Districts include animal packs, deposits, rival masters and patrols.
- Residents with active careers track practice, breakthroughs, injuries,
  mission history, merit, loot, private savings and a personal Gu. Uninvolved
  residents use demographic groups until they enter the individual simulation.
- A resident can own one private combat Gu alongside the village loadout.
  It requires stock, refinement, a suitable aperture and matching feed.
  Households maintain village-issued equipment. Private purchases compete
  with other buyers for the same supplies.
- An older survival-minded resident can withdraw from field duty. Market
  journeys take ten days and consume ten road rations. Shopping occurs on
  day seven. Travelers cannot take another assignment during the trip.
- A partial caravan delivery now records only the cargo still aboard.
  Reloading preserves resident identities, balances and pending journeys.

## Limits and checks

Rank 4 and 5 Gu are upgrades of lower-rank specimens. Ordinary village
production covers ranks 1–3. Personal equipment, village labor and merchant
routes still have different rules. Some settlements can suffer prolonged
shortages. Long-run balance varies with geography.

Run `python audit_gu.py` for the mechanical catalogue in CSV format,
`python benchmark_mortal_combat.py` for seeded contests and patrol
thresholds, and `python -m unittest discover` for the test suite.
