# Exact simulation redesign

Every settlement still advances its population, economy, resident Gu, shop and
mission ledgers. Population density does not select a reduced simulation, and
distance from the player does not affect fidelity. Resident IDs remain stable;
cohorts and ownership ranges represent all their members, with individual
exceptions retained. This is the existing compressed population model, not one
independent Python object per person.

## Implemented runtime changes

New worlds now select the `calendar` policy in `simulation_policy.py`. The user
approved these gameplay cadence changes: clan councils and household markets
run weekly, habitat emergence runs monthly, and demographic transitions remain
yearly. Cadences are staggered deterministically between settlements. Worlds
without an explicit policy retain the daily reference rules.

`settlement_calendar.py` indexes each settlement's next actual decision or
scarcity boundary. Trade catches up both trading partners and the dependent
villages of a market city before reading their stocks. Mission events catch up
their own settlement before work or payment. Every settlement is synchronized
before a requested skip returns; hashing or opening a panel cannot finish
simulation work omitted from the measured update.

The actual time coordinator shares that final barrier across internal day,
hour, meal and mission chunks. It settles affected villages before local wages,
Gu purchases, NPC work, reporting and arrival services. A requested pause still
finishes all villages before returning control. Player-related deadlines are
refreshed at the start of an action, including newly assigned or returned groups
and academy wounds. Direct model/editor changes outside that public writer must
call `invalidate_settlements` for the affected keys.

Repeated transfers coalesce deadline invalidations until the next scheduler or
dependency read. Quiet settlement reuses its already-certified intrinsic
boundary. Resident supply coverage observes current ownership, feeding terms
and private stock; shop deadlines solve individual feeding exhaustion directly.
The shop prepares one validated meal plan before owner production, then commits
that same plan afterwards. None of these derived indexes enters saved state.

Private resident and shop pantries contain real resources moved out of public
warehouses. Worms consume them at the existing meal intervals. A shortfall can
use an emergency purchase from existing stock; otherwise hunger and death
continue. Habitat cycles release only the Gu supported by accumulated production;
there are no shop stock targets or free refill timers. Certified quiet intervals
batch production and already-funded meals arithmetically. They stop at shopping,
labor, scarcity, replacement and demographic boundaries.

`CULTIVATION_DAILY_SETTLEMENT=1` polls every world day under the *same calendar
rules*, providing a differential reference for these batched calculations.
`build_new_game(..., simulation_policy='daily')` retains the earlier gameplay
model for comparison. Performance comparisons across these two policies must
be labelled as changed workloads, independently of equivalence checks between
the optimized and reference implementations of one policy.

- `population.py`: mutation-tracked cohort fields and lists replace a full
  demographic fingerprint on every day. Rank/job totals and office IDs are
  maintained when demographics change. Adult eligibility expires at the actual
  next adult birthday. Lightweight simulation reads avoid UI names and Gu text.
- `resident_gu.py`: equivalent ownership ranges share feeding schedules. Funded
  feeding and completely unfunded feeding update those schedules without sorting
  or copying all owner ranges. Partial shortages retain owner priority and split
  only actual ownership state. Monthly replacement avoids a rebuild when no
  purchase occurs. Persisted bands materialize their current values.
- `market_gu.py`: tracked stock and hunger maps index active shop specimens.
  Empty stock clocks are exact interval formulas, materialized on acquisition,
  public access or serialization. Daily work visits active/hungry specimens in
  catalogue order. Empty entries remain present and their timestamps remain
  observable. Explicit clock edits are anchored at the committed shop date.
  Wild specimens also have a live nonempty index. Compiled shop feeding and
  resource-driven birth distribution preserve catalogue order, every fifth wild
  birth, feeding phases and all public map-mutation hooks.
- `teams.py`: bounded assignment counters use current assigned IDs, population
  revisions and primary Gu availability. Worker accounting and NPC dispatch read
  demographic and equipment inputs without constructing rich resident panels.
  Compiled range intersections build eligible group rosters and read actual
  crews, roles and fed Gu. Demographic geometry is maintained on revision changes.
- `mission_hall.py`: cached scalar journey durations and bounded notice templates
  avoid repeated geometry and notice construction. Actual hall/site/hall travel,
  deadlines, eligibility, escrow and resource transfers remain authoritative.
- `economy.py`: production reuses keeper counts within its atomic pre-feeding
  phase. Exact curve coefficients are cached separately from current stock,
  budget and demand. Same-day Gu edits invalidate affected demand inputs.
- `hub_trade.py`: directed route durations avoid allocating unused reversed
  paths. Actual stock indexes replace whole-catalogue scans. Export prices and
  profitable quantities use compiled decisions; atomic quote/workforce scopes
  share invariant inputs while each transaction reads live stock and wallets.
- `native/workforce_kernel.h`: one sweep intersects live primary Gu with packed
  job ranges and computes every minimum-rank workforce total. It preserves all
  represented owners, cohort gaps and first-use job ordering.
- `native/economy_packet.h`: an ordinary village day is calculated with bounded
  integers and doubles outside the interpreter lock, then committed in order.
  Production, finite wages, shared Gu meals, household purchases and tax retain
  exact currency boundaries. Partially supplied owners, monthly replacement,
  custom callbacks and numeric overflow fall back before canonical changes.
- `simulation_native.cpp`: compiles pricing, demographic, group, mission, trade,
  shop and economy helpers. Bounded arithmetic requests Python's arbitrary-
  precision path on overflow. Currency rounding and transaction ordering retain
  their existing rules. World updates are still ordered serially; releasing the
  interpreter lock during numeric calculations does not create parallel workers.

`python build_simulation_native.py` builds the optional extension for the current
interpreter. Windows builds use installed Visual Studio C++ Build Tools; other
platforms use an installed C++ compiler. No compiler is downloaded at game launch.
Set `CULTIVATION_PYTHON_KERNELS=1` to exercise the Python arithmetic fallback.
Compiled binaries and intermediate build files are ignored by Git; the source
and build script are retained.

These caches have explicit bounds or one entry per existing settlement/range.
They do not grow with every observed date or materialized resident. A large
number of distinct individual exceptions still increases work and memory.

## Validation and remaining scope

The redesign retains existing deterministic reference hashes and compares
complete canonical persisted ledgers with a frozen pre-change engine. Daily,
batched and saved continuations must agree through feeding shortages, mortality,
replacement and mission travel. Native kernels additionally compare randomized
signed calculations and affordable quantities with integer reference arithmetic.

The large-world escort-payment validation bug is fixed: legitimate long-distance
caravan wages are no longer rejected by a 10,000-stone small-world limit. Bounds,
types and funded escort checks remain validated.

This pass does **not** implement a fully packed native world, persistent parallel
settlement workers or a binary incremental save format. Some phases still call public Python models. Those larger changes
must be designed around deterministic cross-settlement transfers and verified
separately; adding Python threads would not establish their throughput.

Actual whole-world speedups, memory and the 30× target result belong in
`PERFORMANCE_REDESIGN.md`. Isolated feeding or empty-shop improvements cannot be
reported as the whole-world speedup. The default headless comparison advances
the world ledger directly. Add `--game-clock` to exercise the actual time
coordinator with a resting player; both compared engines use the same schedule.
Neither path measures interface responsiveness or rendered frame rates.
