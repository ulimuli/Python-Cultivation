# Shared clock and realtime speeds

The game starts and loads **paused**. **Space** toggles play/pause; **1–5** select
speed. The world and Location maps display the same controls and calendar.
Shortcuts leave typing fields alone. Choosing a speed while paused does not
silently start time.

| Speed | Target game time per real second |
| --- | --- |
| 1 | 1 minute |
| 2 | 5 minutes |
| 3 | 30 minutes |
| 4 | 2 hours |
| 5 | 1 day |

Time advances while maps and menus remain usable. Menus allow time to continue
by default; **Pause on menus** is configurable in Settings. Visible panels
refresh after committed updates and retain selection and scrolling. Arrival, Gu
feeding problems, contract deadlines and a newly nurtured breakthrough wall also
pause realtime progression. Planned commutes continue into the next activity;
standalone visits stop on arrival. Manual time skips remain available.

The **Schedule** after Journal controls character activities, monthly routine
assignments and queued orders through this same clock. See [Schedule](DAILY_SCHEDULE.md).

These are target speeds. If a large world takes longer to settle, simulation
slows down and yields to the interface. It neither drops world updates nor
accumulates a wall-clock backlog that races forward after a stall or sleep.

## One owner of elapsed time

`simulation_time.SimulationTime` owns elapsed session seconds, the shared calendar,
event-boundary advancement and cooperative execution jobs. `Game.dtime`, manual
skips, realtime controls and `Loc_sys.time_update` delegate to it. The old
`Loc_sys.economy_time` interface aliases that elapsed clock; Game and Location date
fields are compatibility views. `Time.Timming` is the internal calendar/planner
component, not another world tick loop.

`simulation_schedule.py` contains shared second/minute/hour/day and
week/fortnight/month/year intervals, plus a bounded derived due-event queue.
The game retains thirty-day months and 360-day years. Market days, population
days and Gu feeding timestamps record when those ledgers last settled; they do
not independently advance the world.

## Work happens when due

| System | Timing |
| --- | --- |
| Player Gu meals, starvation, academy allowances | Exact stored deadlines |
| Local travel and mission work/reporting | Exact arrival/work/return timestamps |
| Player work attendance and lodging | Actual on-site intervals / lodging hour boundaries |
| Player and NPC wage payments | Month end, limited by actual work and employer funds |
| Household food/Gu orders and resource/Gu price updates | Monthly |
| Resident production, consumption and feeding | Ordered daily rules, exact certified interval batches |
| Routine full-world NPC mission claims | Monthly standing assignments; active phases keep exact deadlines |
| Legacy village group dispatch | Weekly |
| Caravan route planning | Stored due dates, at least fortnightly |
| Resident Gu replacement attempts | Monthly |
| Demographic births, mortality and advancement | Year boundaries |

Caravan routes now sit in a due queue, so a minute tick does not inspect every
fortnightly route. Same-day polls reuse the index; restoration rebuilds it from
saved timestamps. Simultaneous dispatches preserve route-ID order, which matters
when caravans share finite stocks. Mission halls avoid rebuilding notices when
their next dispatch is not yet due. Actual transit arrivals retain their dates.

Production and feeding retain their daily order because stock exhaustion, hunger
and workforce changes affect outcomes. A native interval kernel processes those
rules between external events, including real monthly-order deliveries. A failed
interval proof leaves the ledger unchanged and uses ordinary daily transactions.
Prices stay fixed for the month. Disjoint settlements and caravan dispatch
proposals can run on workers under the verified free-threaded runtime; shared
market transfers retain their original ordering.

## Interface and saves

The simulation has one coordinating writer and exclusively owned worker batches.
It yields between complete ledger units;
pause, save and menu requests wait until the current world step finishes. The
realtime mode does not grab the mouse. A failed step blocks further advancement
and saving, preserving the previous save for recovery.

Calendar/stat/marker presentation is bounded to ten updates per second. Local
terrain/crowd refreshes are limited during realtime, and an in-flight detached
crowd query is allowed to finish instead of being canceled on every pulse. Cheap
player and mission-route overlays continue to reproject. Population size never
changes the number of independent clock jobs.

Speed, wall-clock timers and derived queues are runtime state. Format 22 saves
preserve calendar values, elapsed time, deadlines, wallets, Gu and mission phases.
Loading always resumes paused.

## Verification and benchmark

```text
python -m unittest test_simulation_time test_time_controls test_time_cadences test_cooperative_time
python -m unittest test_full_world_simulation test_team_performance test_caravan_performance
python benchmark_time_cadences.py --routes 1000 --days 35 --polls 1440
```

The isolated 1,000-route/35-day comparison reduced route deadline reads from
71,000 to about 10,071 and route visits from 35,000 to 3,000, with the same 3,000
dispatches. For 1,440 unchanged-day polls, deadline reads fell from 1,440,000 to
1,440. This measures route scheduling work, not an equivalent speedup of the
entire daily economy. Tests also compare complete saved worlds against the
original scanning scheduler, daily versus batched runs, interrupted saves,
calendar rollover and exact local mission payments.
