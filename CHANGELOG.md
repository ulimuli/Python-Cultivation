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
