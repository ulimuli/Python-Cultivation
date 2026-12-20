# Code cleanup and performance audit

Audited the project's Python modules for unused definitions, duplicate handlers,
abandoned UI, save conversions and expensive simulation/rendering paths. The
letter-based maps and existing economy rules remain in place.

## Cleanup

- Removed the disconnected console adventure, abandoned setup/buttons, commented
  implementations, unused wrappers, fields and imports.
- Consolidated four combat handlers into one and moved the daily planner out of
  `main.py`. Its hour cells persist while painting and share resize/hit geometry.
- Removed the old save conversion chain and the resource migration module.
  Format **17** is required; older saves are rejected before world parsing.
  Current saves retain validation, cancellation, compression and atomic writes.
- Shortened repeated start, work and location instructions. Village map help is
  available through **?**, leaving more room for the map by default.
- Small gameplay test fixtures now avoid generating thousands of settlements
  that the tests immediately discarded. Dedicated scale tests remain separate.

The runtime/support sources changed from 23,037 to 22,300 lines across 71 modules.
Names alone were not grounds for deletion: active wallet aliases, shared layout
geometry and dense-world helpers remain where gameplay or verification uses them.

## Measured changes

Measurements use the same Python 3.14 installation and deterministic fixtures.
They describe the operations below, not overall game frame rates.

| Operation | Before | After | Change |
| --- | ---: | ---: | ---: |
| 100 settlements, 3 complete economic days (median of 3 runs) | 1.059 s | 0.823 s | 22% less time |
| 100 unchanged local-overlay refreshes, 268 crowd records | 0.2270 s | 0.0429 s | 5.3× faster |

Fully funded Gu meals settle by material using exact marginal quotes. Food
shortages and insufficient funds retain the original ownership priority and
hunger handling. Ownership ranges and the complete world's financial, goods,
mission, caravan, population and Gu ledgers matched the baseline. The deliberately
retired, always-zero personal `legacy_credit` field is excluded from that schema
comparison. Separate frozen oracle tests cover scarce stock and billion-resident
ranges.

Local overlays reuse unchanged crowd projections and building signs. Player and
selected-resident points continue to update with the clock; new occupancy,
population changes, camera movement and visibility changes invalidate the cache.
The daily planner reuses its 24 cells instead of rebuilding the entire canvas
for every painted hour.

During a world-map layer change, clicks now retain the exact feature coordinates
of the displayed grid. Only a resized preview maps clicks into new display bins.

## Verification

Compilation passed. The complete suite passed **654 tests in 281.442 seconds**.
Tests cover current save round trips, feeding shortages, accounting, map
interactions, resident movement, missions, employment, academy startup and time
controls. A separate 15-day mission-world comparison matches the original
individual-feeding loop across every ledger. Whole-save hashes were refreshed
for format 17; the existing feeding oracles remain unchanged.
Native planner and village-map inspection reported no UI callback errors.

The measured improvements do not remove the cost of advancing many settlements
or rendering a new detailed viewport; future scaling work should profile those
operations independently.
