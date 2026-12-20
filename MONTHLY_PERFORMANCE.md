# Monthly simulation and the ten-second year target

The target is **not achieved**. The best completed production-path full-world run
took **58.917 seconds** for a 360-day year. The same-rules daily reference took
**190.192 seconds**, with identical canonical checkpoints at days 0, 1 and 360.
The optimized run's recorded `year_target.target_met` is false.

## What is included

The benchmark initializes **3,000 settlements**, **7,049,144,900 residents**,
**3,450,802 demographic cohorts**, **1,611,031 Gu ownership ranges**, **2,999
caravan routes** and **991 regional market hubs**, on a 64,000 × 64,000 world.
Every settlement, Gu shop and mission ledger participates. People retain stable
individual IDs; identical state is represented by exact ranges. There is no
population sampling or distance-based economy cutoff.

Time measurement uses the real `Game.dtime` coordinator with a resting player
and no map rendering. Day one and the following 359 days are both included.
The complete final all-settlement synchronization is inside the timer. Assertions
verify every population, resident Gu ledger and shop reaches day 360. Startup,
canonical hashing and save serialization are reported separately or excluded;
this is not a measurement of launching, playing and saving an entire year.

Machine: Intel Core i9-14900KF, 32 logical CPUs, 31.84 GiB RAM, Windows 11.
Parallel runs use project-local Python 3.14.7 with the GIL disabled. Historical
runs below used 16 workers; the current automatic setting uses up to 8 workers.
The worker count remains configurable through `CULTIVATION_SIM_WORKERS`.
The compiler stamp must match the exact C++ source and headers in the snapshot.

## Completed development measurements

| Engine stage | Complete year | Raw report |
| --- | ---: | --- |
| Original calendar policy | 441.794 s | [Baseline](performance_results/monthly_baseline_year.json) |
| First monthly model, serial | 344.060 s | [Monthly serial](performance_results/monthly_candidate_year.json) |
| Monthly model, parallel interval kernels | 200.895 s | [Parallel](performance_results/monthly_parallel_year.json) |
| Batched settlement read barriers | 119.485 s | [Barriers](performance_results/monthly_barrier_year.json) |
| Fixed monthly prices and dispatch proposals | 104.591 s | [Dispatch](performance_results/monthly_dispatch_year.json) |
| Native annual population/index updates | 92.100 s | [Demographics](performance_results/monthly_demographics_year.json) |
| Interned native fields and improved intervals | 74.773 s | [Native fields](performance_results/monthly_interned_year.json) |
| Independent caravan stops and compact inputs | 74.413 s | [Trade stops](performance_results/monthly_trade_stops_year.json) |
| Batched monthly return purchases | 73.808 s | [Return purchases](performance_results/monthly_bulk_trade_year.json) |
| Empty-pantry schedule settlement | 72.505 s | [Empty pantries](performance_results/monthly_empty_pantry_year.json) |
| October 30, same-rules daily reference | 190.192 s | [Daily reference](performance_results/oct30_verified_world_comparison_100_1_baseline.json) |
| October 30, optimized production path | 59.280 s | [Optimized](performance_results/oct30_verified_world_comparison_100_1_redesigned.json) |
| Experimental persistent C++ workforce | 60.708 s | [C++ experiment](performance_results/oct30_cpp_workforce_year.json) |
| October 30, subsequent production release | 62.288 s | [Release](performance_results/oct30_release_year.json) |
| November 1, compact native inputs and indexes | 58.917 s | [Current](performance_results/nov1_full_world_year.json) |

These are single development runs. Desktop activity and overlapping test work
can affect timings. Small differences between the final candidates do not prove
a reliable speedup. The baseline uses different household/planning rules, so the
overall improvement against 441.794 seconds includes the user-approved gameplay
changes and is **not a same-rules 50× speedup**.

The first serial/parallel/barrier monthly runs share final hash `ae9d66b78c44…`.
The five historical fixed-price candidates ending with empty-pantry settlement share final hash
`4f25c656cbba0d9b73d53ff414910abc50af6c4cf575e49db2d3e158149137d5`.
Their source snapshots and native verification are recorded in each raw report.
[The compact summary](performance_results/monthly_summary.json) records all runs.
October 30 introduces published monthly import forecasts and council-aligned
standing crews. Its unchanged-rules comparison is the paired daily/optimized
run, whose final hash is
`d59862c9623642348e3db67c1b136e66e2b6edeb63266cdb6f54f1deb1785a8c`.

The 59.280-second run took 75.449 seconds to initialize and peaked at
6,656.79 MiB resident memory. Those costs have not disappeared.

## Current rules and implementation

- Household food and Gu supplies use monthly standing orders. Fulfillment
  requires actual production/imports, available money and stock. Empty pantries
  cannot use public market stock without an order; hungry Gu still starve.
- Resource and Gu price books roll once per calendar month. Transfers occur at
  those fixed prices throughout the month. A new imported resource uses the
  saved monthly demand snapshot, rather than repricing existing goods.
- Player workshop claims accrue only during actual on-site work and settle at
  month end. NPC wages and bonuses also use finite monthly payroll. Unpaid claims
  remain owed; income is not created to match shopping demand.
- Routine NPC councils and standing assignments use monthly planning. Travel,
  mission work/reporting, meals, deaths and imported cargo keep their deadlines.
- Standing crews plan a complete round trip before their next monthly council.
  Intraday returns still reserve the last occupied harvest, including after a
  task moves into history. The player retains all individual work boundaries.
- Monthly regional import requests are informational forecasts. Caravans read
  them without advancing every village in a region, then decrement requests
  only on actual deliveries. Money, stock, cargo and conflict ordering remain
  real; a request does not produce or reserve goods.
- Native interval kernels run the ordered daily economic rules in numeric loops
  between external events. Unsupported transactions fall back before mutation.
- Disjoint settlements, council plans and caravan trade dependencies can run on
  workers. Shared markets and history keep their original order. Dispatch IDs
  are assigned by the coordinator in the original route order, preserving random
  travel outcomes.
- Annual mortality and demographic indexing use native range sweeps with
  arbitrary-precision Python reference paths. No represented resident is omitted.
- Workforce caches belong to their population, avoiding writes to a shared
  world-wide cache from independent workers. Payroll reuses net totals only
  while demographics, Gu availability and assigned resident IDs are unchanged.
- Gu reconciliation retains unchanged tracked ownership ranges and live meal
  clocks. Real splits produce independent records. Searches visit intersecting
  ranges without copying the unused remainder of an ownership list.
- Partial Gu meals always retain the existing owner order. A schedule combines
  identical meal clocks; it cannot choose recipients when food only covers
  part of a material's combined demand. Those cases use the ordered splitter.
- Visible menus allow time to continue by default. Schedule supports named day
  routines, thirty-date month plans and a repeating monthly pattern.

The monthly purchasing and wage cadence is a requested design choice. The
academy retains its existing funded weekly allowance and full tutorial year.

## October 30 investigation

The current small-world reference comparison initializes 30 settlements at
population scale 100, advances the real game clock through day 360, and compares
every persisted ledger at days 0, 1 and 360. The optimized and explicit daily
paths match. This is correctness coverage; a small world cannot pass the
large-world ten-second gate. Raw comparison:
[oct30_verified_reference.json](performance_results/oct30_verified_reference.json).

The test exposed a partial-ration ordering error in the interval kernel. The
regression suite now covers both the immediate unsupported transaction and the
dense-world full-year consequences for individual Gu and earned wages.

A Cython experiment compiled 24 controllers while retaining Python integer
semantics. It matched the 500-settlement world state but took 11.778 seconds for
the year, without a material gain over the noncompiled candidate. The compiled
controller loader was removed. Deferring garbage collection also failed to
produce a useful gain and was removed; benchmark reports retain actual GC costs.

The full-world daily/optimized comparison now passes, including every village,
all resident and Gu ranges, actual trade, NPC/player state and annual changes.
[Raw comparison](performance_results/oct30_verified_world_comparison.json).
The two full years use identical monthly rules; this comparison is about
implementation, unlike the historical calendar-to-monthly gameplay transition.
It measures approximately 3.21x, not 30x or 50x.

An additional C++ implementation keeps numeric workforce contributions across
quiet days, including changes to production and earned pay as primary Gu become
hungry. It reads wage rates from Python when building its maintained index;
direct edits, custom callbacks and integer overflow retain reference paths.
All full-world checkpoints match the daily reference. Two 500-settlement trials
showed a 20% first-day improvement but only about 2% over the complete year.
At 3,000 settlements it took 60.708 seconds and peaked at 6,902.04 MiB, compared
with 59.280 seconds / 6,656.79 MiB for the preceding production path. This does
not establish a full-year speedup, so it is **disabled by default**. Set
`CULTIVATION_NATIVE_LABOR=1` only to evaluate/develop this implementation.
The production path continues using the faster verified transaction boundaries.

The C++ follow-up passed 63 regression checks on free-threaded Python and 30 on
ordinary Python, with one runtime-specific skip per suite. Earlier wider suites
covered live UI clocks, saves, opening gameplay, native arithmetic and ownership.

## November 1 optimization pass

The demographic, roster and workforce indexes now share one validated native
pass over cohort geometry. Ordinary cohort and feeding-clock member slots use
validated views; replacing a descriptor or installing a custom callback retains
the reference path. Cohort ownership reattachment also uses a native batch,
including the original descriptor behavior for edited classes.

Shared resource names and validated catalogue IDs use a bounded interned
vocabulary. Generated people and settlement names are not interned. Economic
packets avoid temporary method-name strings and copied resource keys, reserve
their known input sizes and use a linear lookup for small resource sets before
switching to a hash index. The latter also covers large imported inventories.

The repeated comparison uses 500 settlements and 1,203,596,200 initial residents.
Each candidate and reference runs twice in alternating order in fresh processes.
All three canonical checkpoints match in both trials.

| Operation | Previous engine median | Current engine median |
| --- | ---: | ---: |
| World initialization | 21.694 s | 21.563 s |
| First day | 0.276 s | 0.280 s |
| Following 359 days | 10.367 s | 9.942 s |

This is approximately a **4% improvement**, not another order of magnitude.
The initial slot-view experiment measured about 5%, while an intermediate
combined candidate produced no material wall-time gain. These small differences
must not be added together. The 500-settlement run cannot pass the 3,000-village
ten-second gate.

Raw repeated comparison:
[nov1_small_packets_comparison.json](performance_results/nov1_small_packets_comparison.json).
The preceding full-world release measured 62.288 seconds:
[oct30_release_year.json](performance_results/oct30_release_year.json).

The final 3,000-settlement run measured **1.529 seconds** for day one and
**57.388 seconds** for the following 359 days: **58.917 seconds** altogether.
Initialization took 73.985 seconds; peak resident memory during the timed
simulation was 6,621.49 MiB. Including the separate canonical hashing phase,
the process peak reached 7,117.98 MiB.
All population, Gu, shop, trade, team and player checkpoints exactly match both
the preceding release and the same-rules daily reference. Each settlement
reaches day 360. The ten-second target remains false.

This single full-world run is about **5.4% faster** than the preceding release,
and only about **0.6% faster** than the earlier best 59.280-second run. It does
not demonstrate a large speedup. Relative to the 190.192-second explicit daily
reference, the complete year is about **3.23x faster**. Source snapshots, native
build verification and the canonical checkpoint comparisons are recorded in
[the release comparison](performance_results/nov1_release_comparison.json) and
[the daily reference comparison](performance_results/nov1_daily_reference_comparison.json).

Final regression validation ran 142 checks on the free-threaded runtime: 141
passed and one runtime-specific check was skipped. All 37 checks on ordinary
CPython passed. Coverage includes native/Python index agreement, annual
demographics, ownership and live descriptor edits, small and large resource
inventories, feeding/deaths, payroll, missions, complete-world clock barriers,
save continuation, opening gameplay and the actual title-screen startup path.
Both native ABI builds have the matching source/header fingerprint.

## Reproduce

```powershell
python setup_parallel.py
python benchmark_redesign.py freeze --output performance_results/my_monthly_engine
./native_build/parallel-env/Scripts/python.exe -X faulthandler -u benchmark_redesign.py worker --engine performance_results/my_monthly_engine --settlements 3000 --density 100 --world-size 64000 --days 1 --skip-days 359 --simulation-policy monthly --game-clock --output performance_results/my_monthly_year.json
```

The snapshot directory must be new. New reports include `year_target`: it can
only pass for 360 simulated days, at least 3,000 settlements and one billion
residents, with the complete advancement taking **less than** 10,000 ms. A small
world or an isolated fast kernel cannot pass that gate.

`python main.py` automatically selects the verified local parallel runtime.
An already running game retains its previous code until restarted. No running
session is forcibly closed. `CULTIVATION_PARALLEL_RUNTIME=0` opts out;
`CULTIVATION_SIM_WORKERS=1` is useful for reference comparisons.

Tests compare a complete small-world year against the explicit daily settlement
path, disabled native return purchases and original caravan ordering. Population
tests compare 101 years against Python, including famine and a two-billion-person
village. Monthly price/order saves are reloaded and continued across month ends.
Native overflow checks verify fallback happens before spending stock or money.

## Remaining bottlenecks

The current ordinary-CPython 100-village profile is recorded in
[monthly_current_year_profile.txt](performance_results/monthly_current_year_profile.txt).
It is an investigation run, not the multicore timing above. Its main costs are
settlement transactions, caravan stops, annual population/Gu reconciliation and
NPC councils; cumulative profile entries overlap and must not be added together.

Reaching ten seconds still requires a substantial reduction in total work and
coordinator overhead. A promising next redesign is persistent native arrays for
market, feeding and ownership state, with Python views for UI/editor access.
That would avoid repeatedly capturing and committing object-heavy packets.
It is an architectural direction, **not a measured or guaranteed 10× gain**.
The optional C++ labor index is a limited step in that direction; it does not
own the complete canonical trade, feeding or population ledgers.
