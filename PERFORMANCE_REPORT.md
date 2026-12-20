# Performance measurements — 19 October 2026

The main costs are world preparation, complete daily simulation, and saving/loading.
The world map responds quickly at 1080p, but 4K refinement and village occupancy
queries still take noticeable time. The ordinary HUD and menu layout are comparatively cheap.

## Test conditions

- Intel Core i9-14900KF, 32 logical processors, 31.84 GiB physical RAM,
  Windows 11, Python 3.14.8.
- Newly generated worlds matching the saved settings: **64,000 × 64,000 tiles,
  3,000 settlements, ordinary population**, with a fixed benchmark seed of **184**.
  This generated **70,491,449 initial residents**, 991 market cities and 2,999 trade routes.
- The actual interface test used **1920 × 1080**, 100% UI scale and Balanced map
  detail. A separate camera test also used native **3840 × 2160 fullscreen**.
- Benchmarks ran sequentially in separate processes. Existing applications
  remained open; available RAM varied roughly from 8 to 17 GiB. Startup varied
  significantly between runs. These are measured samples, not guaranteed timings.
- No gameplay code, preferences or manual save slots were changed. The tests
  used their own worlds and temporary saves, rather than advancing an open playthrough.
- The population stress tests exercise the game's current compressed cohort and
  Gu-ownership-range simulation. Every settlement's market, population, resident
  Gu and shop clock was checked after each measured world day.

## Normal play at the configured world size

| Operation | Measured wall time | Meaning |
| --- | ---: | --- |
| Prepare a new world | **71.5–127.3 s** | Two fresh-process runs with the same ordinary-density world |
| Attach the game interface | **132 ms** | After logical world preparation |
| First visible world-map frame | **1.73 s** | Additional cold display/render work |
| New world through first visible frame, GUI run | **73.35 s** | Preparation + interface + initial frame |
| Advance one second | **1.43 ms** | No daily boundary or active player contract |
| Advance one hour | **1.10 ms** | Same conditions; most global work waits for a day boundary |
| Complete world day 1 | **21.36 s** | Headless simulation, including initial dispatch and missions |
| Complete world day 2 | **15.83 s** | Headless simulation |
| Complete world day 3 | **14.15 s** | Headless simulation |
| Complete day through actual UI | **15.15 s** | Full 86,400 game seconds; cooperative event processing |
| Seven-day skip, days 4–10 | **68.73 s** | Actual measured skip; later-day workload differs from initial dispatch |
| Recheck an unchanged day | **0.43 ms median** | 30 samples; first cold check was 36.9 ms |
| Refresh unchanged HUD statistics | **0.005 ms median** | 100 calls; unchanged widget text is reused |
| Read the last 50 resident records | **0.12 ms median** | Five samples, largest settlement after the simulation run |

The cooperative world-day test kept handling events, but its **longest event-loop
gap was 868 ms**. The small work budget does not prevent every individual operation
from taking longer. At this scale, the highest speed's nominal one-game-day-per-second
rate exceeds the measured simulation throughput.

## Saves, loads and memory

| Operation | Measured result |
| --- | ---: |
| Save foreground snapshot, collection and queueing | **7.13 s** |
| Longest event-loop gap during save | **7.25 s** |
| Save completion, including foreground work | **117.14 s** |
| Compressed save size | **31,797,342 bytes** — 31.8 MB / 30.3 MiB |
| Read, decode and validate that save | **86.59 s** |
| Complete logical-world load, including the preceding read | **117.37 s** |
| Additional restoration after the read/validation phase | **30.77 s** |
| Ordinary world after simulation, headless | **2.50 GiB** resident RAM |
| Actual UI after map/menu/time tests | **2.67 GiB** resident RAM |
| Peak resident RAM observed during GUI save | **3.98 GiB** |
| Peak resident RAM observed while loading | **3.58 GiB** |

These save/load timings used a valid fresh-world snapshot, before caravans
launched. The initial **7.1-second save operation blocks the UI**; validation,
encoding and writing then continue in the existing background writer. The load
timing ends when the logical world is restored, before attaching a new interface.
The nested read time is part of the total load time, not an additional 87 seconds.

Loading consumed about **115 seconds of process CPU in 117 seconds of wall time**.
This points to CPU work such as validation and reconstructing state, rather than
just waiting for a 31.8 MB file to transfer. Startup and daily simulation likewise
used approximately one core's worth of CPU time. The 32 logical processors are
not all doing independent world updates.

RAM values are Windows process working sets; private committed memory can be
higher. Filesystem caches were not flushed, and the measurements are not cold-disk
storage benchmarks.

## Maps and menus

In the **actual 3,000-settlement interface at 1080p**:

| Action | Completed update/open time |
| --- | ---: |
| World-map pan | **67–73 ms**, including callback and refinement |
| World-map zoom | **73–90 ms**, including callback and refinement |
| Switch Production / Terrain layer | **44–62 ms** |
| Open location map | **615 ms** |
| Pan location map | **432–450 ms** |
| Zoom location map | **327–385 ms** |
| Refresh local markers at unchanged game time | **0.435 ms median**, 100 samples |
| Inventory | **31.9 ms median** |
| Groups | **32.4 ms median** |
| Character | **36.8 ms median** |
| Aperture | **47.6 ms median** |
| Settings | **49.6 ms median** |
| Missions | **61.4 ms median** |

Menu medians use three openings. The location had **5,476 residents**, represented
by 282 occupancy bins at the initial view. Marker refresh timings do not include
recomputing a new occupancy snapshot or advancing time.

The separate camera benchmark isolated display cost using **15 initialized
settlements on a 64,000-square world**, seed 143, and 13 actions at each resolution:

| Camera measurement | 1920 × 1080 | 3840 × 2160 fullscreen |
| --- | ---: | ---: |
| First visible camera-position feedback | **1.9–16.3 ms** | **11.7–26.0 ms** |
| Filled-image preview, p95 of sampled actions | **15.7 ms** | **132.3 ms** |
| Complete detailed-frame refinement | **67–131 ms** | **232–338 ms** |
| Cold whole-world zoom, complete refinement | **130.6 ms** | **338.3 ms** |
| Longest event-loop gap during this camera test | **48.1 ms** | **114.4 ms** |

Moving an existing image, filling its new visible area and completing the terrain
frame are different stages. Fast initial feedback does not mean every pixel is
fully updated within that time. These are interaction latencies, **not measured
sustained FPS**. The 4K test exposed substantially more pixel/upload work.
Feedback measurements use Tk's paint/idle callbacks; compositor and monitor
latency were not measured separately.

The isolated camera results are not a second test of 3,000 active village economies.
Both camera runs checked that simulation clocks remained unchanged. Map tests ran
after the save finished, so they do not establish performance while saving and
simulating simultaneously.

Paused-world idle sampling used about **2.3% of one CPU core**, and the paused
location view about **3.1% of one core**, over two-second samples that included
the benchmark's own event-loop monitoring.

## Scaling the population

| Scenario | Settlements | Initial residents | Population cohorts | Gu ownership ranges | Preparation | First three days | Resident RAM after those days |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Small comparison | 100 | 2,386,625 | 92,805 | 44,684 | 13.12 s | 0.69 / 0.47 / 0.51 s | 0.23 GiB |
| Configured ordinary world | 3,000 | 70,491,449 | 2,767,808 | 1,333,204 | 127.27 s headless; 71.49 s GUI preparation | 21.36 / 15.83 / 14.15 s | 2.46 GiB |
| 100× population stress | 3,000 | **7,049,144,900** | 3,450,802 | 1,611,031 | **78.97 s** | **14.59 / 9.56 / 10.92 s** | **2.95 GiB** |

Multiplying population by 100 did not multiply the distinct ranges by 100. That
compression is why billions of represented residents fit. It does not make the
daily world update fast enough for a one-day-per-second time speed. Run-to-run
variation and different evolving economic states mean the faster dense-world
sample should not be interpreted as a population speedup.

A separate **single-village spatial query** stress test used a 32 × 16 output grid:

| Residents in one village | Query at 09:00 | Query during 06:02 commuting |
| --- | ---: | ---: |
| 6,000 | 193 ms | 432 ms |
| 1,000,000 | 547 ms | 2.83 s |
| 2,000,000,000 | 1.47 s | 6.76 s |

These are headless occupancy calculations, not GUI drawing times. Each result
counted the entire population exactly. The two-billion-person village is an
extreme component test, separate from distributing seven billion across 3,000
settlements. Movement/commuting queries remain an important scaling cost.

## What consumes the time

A separate instrumented day-11 run of the configured ordinary world took 23.30 s
under cProfile. Profiling adds overhead; use the unprofiled day timings above
for playthrough estimates. Non-overlapping parent stages were approximately:

| Daily stage | Share of the profiled day |
| --- | ---: |
| Settlement markets, population and household economy | **55.5%** |
| NPC mission/group ticking | **33.0%** |
| Remaining dispatch, arrivals and other work | **11.5%** |

Within those stages, repeated resident/Gu construction, job/worker summaries,
feeding-range updates, and dynamic price/demand calculations were prominent.
For example, `population.resident` and `resident_gu.resident` each ran **731,895
times** in the profiled day; `working_jobs` ran **28,750 times** and `price_target`
ran **103,259 times**. Their cumulative times overlap with their callers and must
not be added together as independent costs.

Preparation-stage timestamps also show that indexing the terrain and settlements
took about **one second**, followed by the much longer settlement/trade preparation
phase. That phase initializes population/Gu state and computes physical trade
connections; this benchmark did not isolate each startup subtask's percentage.

The highest-value next targets are:

1. Remove the multi-second main-thread save snapshot; use a consistent incremental
   or immutable snapshot and reduce repeated full-world validation/restoration work.
2. Reuse unchanged job, resident, Gu and pricing inputs across daily operations;
   avoid repeatedly materializing full resident dictionaries for aggregate checks.
3. Split long atomic simulation work more finely so input does not wait almost a
   second, then evaluate parallel settlement processing with deterministic trade boundaries.
4. Reduce village occupancy/path-counting work, especially while residents commute.
5. Reduce 4K preview/refinement uploads and retain useful screen caches while moving.

## Reproduced save-validation failure

This is a correctness finding discovered during the performance run. No fix was
applied to gameplay code.

With **seed 184, 100 settlements, a 64,000 × 64,000 map and ordinary population**,
advancing the world by one day creates **14 shipments** whose escort payments
exceed the save validator's **10,000** limit. Examples were **11,004**, **13,699**
and **14,270**. `hub_trade._dispatch_hub` derives the payment from long-distance
travel fees, while `world_state.validate_ledgers` retains the fixed cap.
`write_save` then rejects the generated snapshot. The failure was also observed
after 11 simulated days. Fresh-world saves before dispatch succeeded.

The saved-game loading and writing timings above therefore describe the valid
fresh-world save. They do not claim that a progressed 64,000-square world can
currently be saved successfully. This should be corrected before relying on a
long playthrough at that scale.

## Reproduce / inspect

The added `benchmark_playthrough.py` measures the actual world, menus, local map,
save pause, load phases, memory and daily profile. `benchmark_fluid_map.py` now
also accepts `--world-size`, `--settlements` and `--whole-world`, records actual
window size, and supports native fullscreen measurement on a matching display.

```powershell
python -u benchmark_playthrough.py model --settlements 3000 --days 3 --skip-days 7 --profile --output performance_results/configured_3000.json
python -u benchmark_playthrough.py gui --settlements 3000 --width 1920 --height 1080 --save --profile --output performance_results/gui_3000_1080.json
python -u benchmark_playthrough.py model --settlements 3000 --density 100 --days 3 --output performance_results/billions_3000.json
python -u benchmark_playthrough.py load --output performance_results/load_3000.json
python -u benchmark_fluid_map.py --width 3840 --height 2160 --world-size 64000 --steps 9 --whole-world --output performance_results/camera_4k.json
python -u benchmark_village_map.py --population 6000 --population 1000000 --population 2000000000
python -u benchmark_playthrough.py model --settlements 100 --days 1 --save --output performance_results/save_failure_day1.json
```

The GUI save run creates `performance_results/temporary_world.json` for the
separate load benchmark. It was removed after the recorded load completed; rerun
the GUI save step before repeating the load. The final command currently exits
with a save-validation error, intentionally documenting the reproduced bug.

Raw measurements, profile tables and failure diagnostics are retained as JSON
under `performance_results/`. Those files contain the precise sample values and
test arguments. Timed profiling samples are separate from normal-operation timings.


## Graphical aperture, 27 October 2026

The RPG-style aperture uses 75 retained native Tk canvas items, independent of
owned Gu count. Its renderer has no Gu inventory reference or per-worm artwork.
The live panel reads a bounded player snapshot four times a second while mapped;
unchanged snapshots do not redraw the sea. Surface ripples run at most 10 updates
per second, moving existing shapes. Resizes are debounced and hidden/depleted
views stop animation; closing removes animation, refresh and resize callbacks.

At 1000×850, seven batches of 300 hidden-canvas surface updates measured median
0.0679 ms CPU/Tcl wall time per update, with 75 items before and after. This is a
small component measurement that excludes native painting/display scheduling;
it is not a frame-rate or full-game performance claim. Raw samples:
`performance_results/aperture_canvas_oct27.json`.

Eleven focused tests cover correct absolute/enriched sea levels, rank/stage
changes, live themes/custom colors, callback cleanup, the existing controls,
minimum-size 175% fonts and live window resizing. A nonempty 10,000-Gu inventory
whose iteration methods throw still opens the aperture successfully. Existing
opening, early-game, interface and shared-clock regression checks also pass.
Visual checks used the actual running interface at 1440×900, 760×600 with 175% fonts
and the Parchment theme; no rendered preview image is used as a game asset.
