# Simulation redesign benchmarks

The target is **30 times faster complete world time advancement**, retaining all
settlement economies, persistent resident identities, Gu ownership and feeding,
physical trade, mission travel, workforce assignments and finite budgets.
Component speedups do not establish this target by themselves.

**Latest completed 3,000-settlement calendar measurement (26 October 2026):**
a seven-day world update takes 4.362 seconds, versus 14.199 seconds in the
previous daily implementation and 73.508 seconds originally. These 3.26× and
16.85× ratios include the approved weekly/monthly gameplay changes. Combined
time advancement improves 11.72× against the original scenario. **The 30×
target is not met.** Complete state matches daily polling of the same calendar
rules; those queues still cost more than daily polling in this short scenario.

## Reproducible comparison

`benchmark_redesign.py` runs each engine in a fresh process. The original engine
was frozen before edits in `performance_results/redesign_baseline_engine/`.
Both engines receive the same seed, map dimensions, settlement count, population
density and sequence of time advances. The driver runs the two engines
sequentially and alternates execution order between repeated trials.

The default scenarios are a 64,000 × 64,000 world, 3,000 settlements, seed 184,
ordinary density and 100× density. Each advances three individual days followed
by a seven-day skip. The denser world initially represents **7,049,144,900 people**.

Each timed update must finish before the timer stops. Separate assertions check
every settlement's population, market, resident Gu and shop clock. Canonical
SHA-256 checkpoints outside timed sections cover every settlement's persisted
population ranges, individual exceptions, Gu ranges, goods, money and production
carry; complete caravan, team, mission and Gu ledgers; and player/local/terrain
state. The enormous terrain is represented by its procedural descriptor, never
enumerated for a benchmark. Per-record hashes locate any divergent village or
global ledger.

Default runs are **headless world-simulation** timings through the
caravan/economy/mission update path. `--game-clock` additionally executes the
actual time coordinator with an identical resting player in both engines.
Its results carry a different `advance_path` option and cannot pass the strict
comparison against direct-network runs. Neither mode measures Tk rendering or
interactive time-control responsiveness.

The timing excludes checkpoint serialization. Hashing can warm caches, but is
applied to both engines at the same simulated dates. Source/native-file
fingerprints before and after a worker run detect edits during measurement.
New native builds also embed the SHA-256 of `simulation_native.cpp` and all
`native/**/*.h` inputs. The compiler checks those files again after compilation
and records the Python ABI, source hashes and resulting binary hash in
`native_build/build_manifest.json`. The worker compares the binary's embedded
stamp with its selected engine before preparing a world, so an unchanged but
stale binary cannot certify performance for newer headers. The embedded stamp
also works in a frozen snapshot without copying compiler intermediates.
Historical unstamped binaries/results remain readable; this does not
retroactively prove which C++ inputs built them. A new source tree that exports
the stamp cannot reuse an old unstamped binary.
Wall time, process CPU time and resident/peak memory are retained in raw JSON.
Existing desktop applications remain open, so these are local benchmark samples,
not isolated laboratory measurements.

The comparison refuses to certify a speedup when canonical state differs, the
scenarios differ or a worker fails. A single-trial report is explicitly labelled;
it is not presented as a repeated-trial median. A ten-day replay is a regression
check, not a proof for every possible game state; focused tests cover additional
hunger, shortage, replacement and demographic boundaries.

```powershell
python benchmark_redesign.py compare --simulation-policy daily --settlements 3000 --densities 1 100 --repeat 3
```

For quicker investigation, run workers separately and compare their outputs:

```powershell
python benchmark_redesign.py worker --engine performance_results/redesign_baseline_engine --settlements 3000 --density 100 --output performance_results/redesign_billions_reference.json
python benchmark_redesign.py worker --engine . --settlements 3000 --density 100 --output performance_results/redesign_billions_candidate.json
python benchmark_redesign.py report --baseline-result performance_results/redesign_billions_reference.json --redesigned-result performance_results/redesign_billions_candidate.json
```

For the approved calendar rules, compare daily polling with the same frozen
engine's optimized calendar. Use `--game-clock` on both workers when measuring
the public time coordinator:

```powershell
python benchmark_redesign.py compare --baseline performance_results/calendar_oct26_final_engine --redesigned performance_results/calendar_oct26_final_engine --simulation-policy calendar --baseline-daily-settlement --game-clock --settlements 100 --densities 100 --repeat 3 --output performance_results/calendar_clock_comparison.json
```

To keep measuring while source work continues, first build the native extension,
then freeze the candidate into a **new** snapshot directory:

```powershell
python build_simulation_native.py
python benchmark_redesign.py freeze --engine . --output performance_results/candidate_snapshot
python benchmark_redesign.py worker --engine performance_results/candidate_snapshot --settlements 3000 --density 100 --output performance_results/candidate_snapshot_billions.json
python benchmark_redesign.py report --baseline-result performance_results/redesign_billions_reference.json --redesigned-result performance_results/candidate_snapshot_billions.json --output performance_results/candidate_snapshot_comparison.json
```

The snapshot copies source, catalogues, native headers/binaries and game settings.
It excludes player save slots and benchmark outputs. A manifest beside the
snapshot records its source fingerprint; copying fails if files change during
the copy or the copied engine differs. Existing snapshot directories are never
overwritten. Each worker also verifies that the chosen snapshot stayed unchanged
throughout its run. Nineteen focused harness tests cover snapshot consistency and
the state/provenance/timing acceptance checks (`test_benchmark_redesign.py`).

## Frozen-engine reference: billions of residents

Fresh-process reference, 20 October 2026; i9-14900KF, Python 3.14.8, Windows.
There were 3,450,802 population cohorts, 1,611,031 Gu ownership ranges, 991 trading
hubs and 2,999 routes. These counts describe represented people and persisted
state; the benchmark does not allocate one Python object per resident.

| Complete operation | Baseline wall time | Maximum time for 30× |
| --- | ---: | ---: |
| Day 1 | 14.209 s | 0.474 s |
| Day 2 | 9.286 s | 0.310 s |
| Day 3 | 10.373 s | 0.346 s |
| Seven-day skip, days 4–10 | 73.508 s | 2.450 s |

World preparation was 75.757 seconds, recorded separately from time advancement.
Resident memory after the final checkpoint was 3,084 MiB. Checkpoint serialization
temporarily increased peak memory to 3,391 MiB. The initial canonical hash was
`2c1e496af069c37682f65711f2b2d1a8c939d25e007e4dbb45e8c49f2e2b5e47`;
the day-10 hash was
`23aa23b7a471713e50a8efe360ee02c46011b2a5c20d7f2d136e44e93e7efc62`.

Raw reference: `performance_results/redesign_billions_reference.json`.
Candidate results must be compared with these same checkpoints before a claimed
whole-world performance improvement is accepted.

## Frozen-engine reference: ordinary population

The same seed/map/settlements with density 1 initially represents 70,491,449 people,
2,767,808 cohorts and 1,333,204 Gu ownership ranges. The trading network is the
same size. Fresh-process measurements with the same checkpoint procedure:

| Complete operation | Baseline wall time | Maximum time for 30× |
| --- | ---: | ---: |
| Day 1 | 11.912 s | 0.397 s |
| Day 2 | 8.157 s | 0.272 s |
| Day 3 | 8.954 s | 0.298 s |
| Seven-day skip, days 4–10 | 66.892 s | 2.230 s |

World preparation was 69.112 seconds. Raw reference:
`performance_results/redesign_ordinary_reference.json`.
The initial canonical hash was
`f4fe8ef94ed1a626a13d589200dda5c8e91837839d4cc01050aaa47c88424e64`;
the day-10 hash was
`8681710f5989b73b84fd3071e5afb4cdfdb617d5c04cdac6f114e631ff8927b2`.

The ordinary and denser worlds have different simulated state and workloads.
Their timing difference is not a population-speedup result; only matched
baseline/candidate runs within each scenario establish an engine speedup.

## First redesign pass: matched state, 30× target not reached

The first complete billions-world candidate used shared Gu feeding schedules,
tracked demographic changes, reusable workforce/economy inputs, lightweight NPC
reads and native exact pricing kernels. It predates the subsequent native roster
work and is retained as an intermediate diagnostic.

| Complete operation | Frozen engine | First pass | Speedup |
| --- | ---: | ---: | ---: |
| Day 1 | 14.209 s | 10.274 s | 1.38× |
| Day 2 | 9.286 s | 2.573 s | 3.61× |
| Day 3 | 10.373 s | 2.530 s | 4.10× |
| Seven-day skip | 73.508 s | 18.582 s | 3.96× |
| World preparation | 75.757 s | 90.270 s | 0.84× |

Every canonical checkpoint at days 0, 1, 2, 3 and 10 matched the frozen engine.
All settlement clocks and initialization coverage assertions passed. Source and
compiled-extension fingerprints were stable during the candidate run.

This is **one fresh-process sample per engine**. Other desktop applications and
the project's test suite were present. Preparation regressed in this sample;
the first day also retained a substantial cold cost. Faster focused feeding or
pricing benchmarks do not override these complete-world measurements.

Raw candidate: `performance_results/redesign_billions_first_pass.json`.
Paired result: `performance_results/redesign_billions_first_pass_comparison.json`.

## Native roster investigation, 21 October 2026

The next diagnostic world has 100 settlements and 238,662,500 represented
residents, with the same seed, density multiplier and map dimensions. This is a
smaller investigation case, not a replacement for the 3,000-settlement gate.

The native range-intersection roster removed a major cold cost. In instrumented
day-1 samples, roster construction dropped from 528.7 ms to 35.0 ms, while the
complete profiled day dropped from 934.9 ms to 425.1 ms. Cohort packing accounted
for 24.9 ms of the new roster cost. These are profiler measurements; the isolated
component ratio is not the whole-world or unprofiled speedup.

Warm day-11 profiling was 214.9 ms before native rosters and 201.5 ms after them.
The latter profile spent 117.3 ms in mission/group processing, 60.6 ms in the
settlement market phase and about 23.5 ms elsewhere. Those three parent stages
are non-overlapping; their nested functions must not be added to them.
Unprofiled day 2 and day 3 in the new small-world run took 79.69 and 77.24 ms.
Most other measured warm days took 66–75 ms, with one 147.95 ms sample. The native
roster helps cold/invalidated eligibility; it does not by itself remove the
remaining warm mission/economy work.

`benchmark_simulation_profile.py` retains every profiled function and caller,
plus raw `.prof` files. It also records unprofiled world-day wall/CPU time, memory,
source fingerprints and settlement clock checks. It deliberately does not
certify 30×. Investigation results are in
`performance_results/redesign_second_pass_profile_100.json` and
`performance_results/redesign_native_roster_profile_100.json`.

An actual generated-world check compared all 200 Gu/Mortal roster interval
tables, cumulative counts, totals and expiration dates with the Python fallback;
all matched. Raw result:
`performance_results/native_roster_actual_world_differential.json`.

The acceptance harness now additionally rejects missing final skip checkpoints,
empty canonical records, different initial world counts, absent/changed source
provenance, duplicate/missing measured operations and nonpositive/nonfinite
timings. It records the loaded native file/features and reports combined time
throughput and the slowest operation's speedup. Thirteen focused gate tests pass.

The next intermediate profile includes native group/readiness/copy kernels,
the native market entry points, scoped trade coefficients, sparse trade
catalogue reads and scalar directed route-duration queries. Its 100-settlement
profile is retained in
`performance_results/redesign_native_group_market_profile_100.json`.
Cold and warm profiled days took 300.9 and 148.3 ms. Unprofiled day 2/day 3 took
70.88/67.64 ms, and ordinary warm samples were mostly 58–65 ms. The warm parent
stages were 72.7 ms mission/group processing, 53.5 ms markets and 18.6 ms arriving
caravan trade. Gu-shop advancement was 10.4 ms inside the market stage.

Moving functions into native code reduces profiler overhead as well as execution
work; changes in profiled wall time cannot establish an equivalent unprofiled
speedup. These intermediate results still do not certify the 30× full-world goal.

## Intermediate 400-day correctness replay

A consistent snapshot of the native roster/group/readiness/copy and market C-API
entry points, eager cohort packing, atomic workforce contexts, scoped trade
coefficients, sparse catalogue reads and directed route-duration changes was
captured in `performance_results/native_second_pass_engine/`. Its source
fingerprint before/after copying matched the frozen copy; the worker's source
and native fingerprints also stayed unchanged throughout the replay.

This replay used 20 settlements, 66,607,100 represented residents, density 100,
seed 184 and the same 64,000-square world. Every complete canonical checkpoint
at days 0, 1, 2, 3 and 400 matched the original frozen engine, including annual
population transitions, feeding deaths/replacements, missions and physical trade.

| Complete operation | Original engine | Intermediate native pass | Speedup |
| --- | ---: | ---: | ---: |
| Day 1 | 112.02 ms | 57.86 ms | 1.94× |
| Day 2 | 51.53 ms | 12.55 ms | 4.11× |
| Day 3 | 67.00 ms | 13.36 ms | 5.02× |
| Days 4–400 | 20.103 s | 4.929 s | 4.08× |

This is a smaller correctness case with a single fresh-process sample, not the
3,000-settlement acceptance case. It predates the pure typed market packet and
whole NPC-dispatch work. **The 30× target is not met by this intermediate pass.**
Raw candidate: `performance_results/redesign_native_second_pass_annual_candidate.json`.
Comparison: `performance_results/redesign_native_second_pass_annual_comparison.json`.
Copy provenance: `performance_results/native_second_pass_freeze.json`.

## Native market, workforce and trade intermediate gate, 24 October 2026

The frozen engine in `performance_results/redesign_oct24_pass1_engine/` adds the
typed regional market packet, native active-worker range sweep, sparse Gu-shop
feeding and resource-driven births, native trade decisions and funded mission
claims to the earlier redesign. Its native backend and feature list are recorded
in the worker output. This snapshot predates the whole batched NPC-dispatch
kernel and later validation fixes, so those changes require their own replay and
timing results.

The complete original scenario is retained: 3,000 initialized settlements,
7,049,144,900 represented residents, 3,450,802 cohorts, 1,611,031 resident Gu
ranges, 991 hubs and 2,999 physical caravan routes. Every canonical checkpoint
at days 0, 1, 2, 3 and 10 matches the original frozen engine. All population,
market, resident Gu and shop clocks finish at the requested dates. The worker's
source and native-file fingerprints remain unchanged.

| Complete operation | Original engine | Native intermediate pass | Speedup | Time needed for 30× |
| --- | ---: | ---: | ---: | ---: |
| Day 1 | 14.209 s | 3.820 s | 3.72× | 0.474 s |
| Day 2 | 9.286 s | 2.044 s | 4.54× | 0.310 s |
| Day 3 | 10.373 s | 1.897 s | 5.47× | 0.346 s |
| Seven-day skip | 73.508 s | 14.199 s | 5.18× | 2.450 s |
| World preparation | 75.757 s | 84.692 s | 0.89× | Recorded separately |

Across the four time-advancement operations, total elapsed time falls from
107.376 to 21.959 seconds, a 4.89× throughput improvement. The worst operation
improves 3.72×. No operation reaches 30×; preparation is approximately 12% slower
than the original sample. Resident memory immediately after the timed skip is
3,016 MiB, with 3,303 MiB peak memory recorded by that point, including earlier
checkpoint serialization.

This is one fresh-process sample per engine, not a repeated-trial median. It is
a headless simulation result, not an interactive UI-frame or save/load result.
The unchanged canonical hashes show that these measured gains retain the
benchmark's complete economy, ownership, feeding, missions and transport state.
They do not establish correctness for every future date or edited scenario.

Raw candidate: `performance_results/redesign_oct24_pass1_billions_candidate.json`.
Comparison: `performance_results/redesign_oct24_pass1_billions_comparison.json`.
Snapshot provenance: `performance_results/redesign_oct24_pass1_engine_freeze.json`.

## Isolated caravan validation and component measurements

`native/benchmark_trade_kernel.py` compares the new caravan price helpers and
atomic harvest memo with their Python reference inside one imported engine and
native runtime. Its 100-settlement world contains 238,662,500 represented people.
Every persisted canonical record matches at days 0, 1, 2, 3, 10, 30 and 100; the
source fingerprint remains stable. The test retains finite wallets, stocks,
feeding and physical trade throughout the replay.

In the paired profiler sample, cold caravan dispatch falls from 159.08 to
88.14 ms (1.80×), and arriving caravan trade falls from 19.36 to 11.21 ms
(1.73×). The profitable-quantity helper, including its caller and price-term
preparation, falls from 8.64 to 0.56 ms. These nested component times must not be
added to their parent stages or treated as unprofiled world-update ratios.

Separate repeated component medians measure all export-price comparisons at
4.08× and the pure profitable-quantity binary search at 36.87×. These compare
one small calculation with its Python reference; **36.87× for one helper does
not establish 30× for complete world time advancement**. Forty focused
trade/native/price tests additionally cover randomized prices, exact microstone
comparisons, overflow fallback, finite money, shortages and scope cleanup.

Paired replay: `performance_results/trade_kernel_paired_100.json`.
Component medians: `performance_results/trade_kernel_components.json`.


## First calendar-policy measurement, 26 October 2026

The user approved weekly NPC councils and household markets, monthly habitat
emergence and yearly demographics. New worlds use those rules. Private resident
and shop supplies are finite transferred resources; active work, transport,
feeding, starvation and deaths retain their event clocks. This policy changes
the gameplay workload, so comparison with the earlier daily policy is not a
pure implementation speedup or a passing original-state 30× gate.

The first frozen calendar snapshot is
`performance_results/calendar_oct26_stage1_engine/`. It initializes the same
3,000 settlements and 7,049,144,900 represented residents as the original test.
The optimized calendar and a daily-poll reference under the same new rules
produce identical complete canonical hashes at days 0, 1, 2, 3 and 10. All
village and shop clocks finish before timing stops. Source/native fingerprints
remain unchanged and the compiled source stamp matches.

| Operation | First calendar queues | Same-policy daily polling |
| --- | ---: | ---: |
| Day 1 | 2.690 s | 1.786 s |
| Day 2 | 1.751 s | 1.333 s |
| Day 3 | 0.743 s | 0.575 s |
| Seven-day skip | 4.538 s | 3.942 s |
| Preparation | 79.086 s | 79.517 s |

These are single fresh-process samples. The queue implementation is slower in
this short scenario: repeated deadline certification costs more than the work
it avoids. The first calendar skip is 3.13× faster than the 24 October daily
implementation and 16.20× faster than the original daily implementation, with
the approved gameplay changes included. Neither ratio is an additional 30×
implementation gain. This frozen snapshot also predates integration of a shared
final synchronization barrier into the actual game clock.

The 100-settlement profile identifies repeated deadline computation and
invalidation as avoidable work. Its cold day calls `_settlement_next_event`
1,118 times, including 818 invalidations, for only 100 villages. Subsequent
changes coalesce invalidations, reuse known boundaries, avoid duplicate Gu-shop
plans and memoize certified resident supply coverage. They require a new frozen
measurement; these first-pass numbers must not be attributed to the later code.

Raw runs: `performance_results/calendar_oct26_billions_fast.json` and
`performance_results/calendar_oct26_billions_daily_reference.json`.
Strict same-policy comparison:
`performance_results/calendar_oct26_billions_comparison.json`.
Profile: `performance_results/calendar_oct26_profile_100.json`.


## Calendar and game-clock integration, 26 October 2026

`performance_results/calendar_oct26_final_engine/` contains the measured final
calendar implementation, including shared game-clock synchronization, coalesced
invalidations, reused intrinsic deadlines, resident supply coverage certificates
and prepared shop meal plans. Its source fingerprint is
`59d106f6eca738d4e86c407c726e116267fdb6b5189832796f293187afb3d667`.
The native source stamp matches, all before/after source fingerprints agree,
and every canonical checkpoint matches the same-policy daily-poll reference.

| Operation | Original daily rules | Previous daily implementation | Final calendar rules |
| --- | ---: | ---: | ---: |
| Day 1 | 14.209 s | 3.820 s | 2.338 s |
| Day 2 | 9.286 s | 2.044 s | 1.764 s |
| Day 3 | 10.373 s | 1.897 s | 0.695 s |
| Seven-day skip | 73.508 s | 14.199 s | 4.362 s |
| Preparation | 75.757 s | 84.692 s | 79.214 s |

Across the four time operations, the final calendar model takes 9.159 seconds:
11.72× faster than the original daily scenario and 2.40× faster than the
24 October daily implementation. The seven-day operation improves 16.85× and
3.26× respectively. These ratios include the authorized workload changes;
the original daily state is intentionally different. No operation reaches 30×.
Preparation remains slower than the original sample. After the final checkpoint,
resident memory is 2,962 MiB and observed peak memory is 3,308 MiB.

Compared with the *first calendar implementation*, the final direct-world pass
improves total time by 1.062× and the seven-day skip by 1.040×. Day 2 is roughly
unchanged. Daily polling under the same calendar rules is still faster than
these queues (3.942 s versus 4.362 s for the skip). Do not present a component
cache result as another large complete-world gain.

The actual game coordinator now shares a final world barrier across internal
chunks, catches up affected villages before local transactions, and avoids
rebuilding every route/shipment index for each sub-day NPC work/report event.
A strict 100-settlement, 238,662,500-resident game-clock replay matches every
complete state at days 0, 1, 2, 3 and 10. Its seven-day skip falls from 172.75 ms
to 145.67 ms (1.19×); total time improves 1.18×. These are headless real-clock
measurements with a resting player, not GUI frame timings or a 30× result.

Correctness checks include daily-versus-batched canonical equality through day
400, actual game-clock continuation through day 400, prepaid and emergency
feeding, monthly emergence, annual demographics, private pantry save/load,
player job/wound/party deadline changes, exact NPC travel/work/report events,
pause barriers and finite physical trade. Save format 18 records the new policy,
market dates and owned supplies; earlier formats are rejected cleanly.
The full regression run passed 834 of 835 tests; its remaining random tiny-world
startup fixture was given a fixed seed and passed on rerun. Earlier schema/test
wrapper failures were fixed without weakening the behavioral assertions. The
last game-clock loop changes additionally passed 20 calendar/UI/cooperative
checks. Test logs are in `native_build/full_suite_calendar_verified.log`.

Raw final world run: `performance_results/calendar_oct26_billions_final.json`.
Strict daily-poll comparison:
`performance_results/calendar_oct26_billions_final_comparison.json`.
Real-clock paired runs: `performance_results/calendar_oct26_clock_100_before.json`
and `performance_results/calendar_oct26_clock_100_after.json`.
Strict real-clock comparison:
`performance_results/calendar_oct26_clock_100_comparison.json`.

The remaining structural cost is repeated Python/native input capture and
commit, alongside Python event, mission and trade processing. Native market
packets still reconstruct cells/schedules from Python objects on each call;
only their numeric calculation releases the interpreter lock. Another market
helper or extra Python threads cannot remove the rest of that work. A broader
persistent native world would need to own canonical numeric ledgers and the
ordered economy/Gu/mission/caravan event loop, with Python command/read facades.
That architecture is not implemented or benchmarked here, and no further
10–30× gain is promised.


## Final large-world game-clock replay

The same first/final calendar snapshots were also measured through the actual
coordinator at 3,000 settlements and 7,049,144,900 represented people. Both use
an identical resting player and the same weekly/monthly rules. Every complete
canonical checkpoint at days 0, 1, 2, 3 and 10 agrees. All clocks are synchronized
inside the timed operation; source fingerprints and native source proofs pass.

| Real game-clock operation | First calendar build | Final build | Speedup |
| --- | ---: | ---: | ---: |
| Day 1 | 2.605 s | 2.331 s | 1.12× |
| Day 2 | 1.145 s | 1.057 s | 1.08× |
| Day 3 | 0.807 s | 0.745 s | 1.08× |
| Seven-day advance | 5.802 s | 4.766 s | 1.22× |
| Preparation | 78.618 s | 80.041 s | 0.98× |

The total time-advancement ratio is 1.164×. The seven-day operation has 17.9%
less elapsed time, or 21.8% greater throughput. This is an implementation-only
comparison under unchanged calendar gameplay; it remains well below another
30×. The final observed resident/peak memory is 2,964/3,311 MiB. These are one
fresh-process sample per engine, not repeated medians or GUI-frame timings.
Do not compare these hashes/timings directly with the direct-network path:
the real clock also advances player/calendar and sub-day mission state.

Raw paired results:
`performance_results/calendar_oct26_clock_billions_before.json` and
`performance_results/calendar_oct26_clock_billions_after.json`.
Strict comparison:
`performance_results/calendar_oct26_clock_billions_comparison.json`.

A further real-clock replay uses 20 settlements and 66,607,100 represented
people through day 400. Daily polling and optimized calendar settlement match
all complete canonical records at days 0, 1, 2, 3 and 400. That includes annual
population changes, accumulated shortages/deaths, monthly Gu emergence,
physical caravans and NPC work/report transitions. For this smaller scenario,
daily polling takes 2.047 seconds for days 4–400 versus 2.382 seconds for the
calendar queues: the queue bookkeeping costs more than the work it saves.
The remaining scheduling overhead is measured, not hidden by presenting the
long-run correctness test as a performance win.

Annual raw results:
`performance_results/calendar_oct26_clock_annual_daily.json` and
`performance_results/calendar_oct26_clock_annual_fast.json`.
Strict comparison:
`performance_results/calendar_oct26_clock_annual_comparison.json`.
