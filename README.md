# Python Cultivation

A letter-based cultivation game inspired by the Gu world of *Reverend Insanity*.

[Update 2 — Foundations of the Mortal World](CHANGELOG.md) connects mortal
cultivation, automatic encounters, Gu upkeep and [territorial expansion](TERRITORY.md).
Start a fresh world for this build.

## First steps in Update 2

1. Choose visibility, death rules, starting beast numbers, outpost yields,
   border aggression and discovery frequency during character creation.
2. Follow the Journal through the academy. Prepare your loadout in Inventory.
   Combat resolves automatically. Review the latest spar or patrol in **Menu → Monthly report**.
3. In **Inventory → Care & refinement → Feeding**, inspect shared shortages
   and set a reserve order with a monthly budget and protected savings.
4. After graduation, inspect a world tile and open **Territory**. Plan a journey,
   survey for caches, gather materials or invest in a holding.
5. Check the clan storehouse for supplies and use **Find sellers** to locate
   missing upgrade materials. Advance time to execute planned journeys.

**Open** shows all land. **Survey** shows geography and hides remote resource
reports. **Fog** also conceals distant terrain. Travelling reveals a two-tile
radius. These controls cover map layers and material reports. Other records,
including clan and route lists, can still name distant places.

**Succession** offers another existing master or a fresh independent life.
**Reload only** ends the character and lets you load a previous save.
**Permanent** records death in the active slot when the end-of-life panel opens.
Other slots, backups and earlier autosaves remain separate.

<details>
<summary>Preview the territory and feeding screens</summary>

![Territory, development limits and field actions](Images/Update2-Territory.png)

![Monthly food coverage and reserve orders](Images/Update2-Reserve.png)

</details>

## Run

Use a Python installation with Tkinter. From this directory:

```powershell
python setup_game.py
python main.py
```

Setup installs the map renderer dependencies locally. If dependencies are already
available, launch `main.py` directly.

Optional compiled simulation arithmetic can be built with an installed C++
compiler (`python build_simulation_native.py`; Visual Studio C++ Build Tools on
Windows). The game discovers the extension automatically. It keeps exact
arbitrary-precision Python fallbacks for unavailable kernels or large integers.

For multicore simulation, install `uv` and the C++ build tools, then run
`python setup_parallel.py` once. It installs a project-local free-threaded Python,
renderer dependencies and source-matched native kernels. `python main.py` then
selects that verified environment automatically. No global Python installation
is replaced. `CULTIVATION_PARALLEL_RUNTIME=0` keeps the launching interpreter.

## Playing

Create a character, awaken an aperture and complete the clan academy course.
Manage cultivation, Gu upkeep, clan relations, groups, missions and trade.
**Schedule**, after **Journal**, controls the character's routine and queued
actions. Customize fifteen-minute blocks, save named routines and assign them to
dates in the month planner. Plan lessons, refinement, jobs, visits and missions.
See [Schedule](DAILY_SCHEDULE.md).
New worlds use monthly household orders, wages, clan planning and price books.
Resource and Gu quotes stay fixed through the month; purchases still require
real money and actual stock. Unfilled food/Gu orders wait for production or
caravan deliveries. Habitat output accumulates continuously and new Gu emerge on
monthly habitat cycles. Active missions, travel, meals and starvation retain
their own deadlines. Every settlement participates, regardless of camera distance.
The aperture uses an RPG-style cultivation sheet with a graphical primeval sea,
stage-specific essence, stored reserves and an aptitude limit. Use Inventory
to configure combat Gu. Hover over a statistic or select it for its rules.
For a new game, **Journal** follows your own character through the early academy
progression: awakening, first Gu, refinement competition, feeding, sparring and
cultivation. Named local contenders, optional clan sponsorship, allowance disputes
and class offices create personal choices. Your five-person study group undertakes
a patrol requiring a real hall → site → hall journey. Journal actions use Schedule
and stop for your next decision. The full academy year continues with supervised
local missions, cultivation and assessments. See [the opening](EARLY_GAME.md).

- **WASD / arrows:** travel on the world map.
- **Ctrl + wheel:** world-map zoom.
- **Wheel / right drag:** zoom and pan the location map.
- **Space:** pause or play time; **1–5:** select speed.
- **Ctrl+S:** save to the selected slot.
- **F11 / Alt+Enter:** toggle fullscreen.

**Menu → Settings** changes display mode, resolution, interface scale, color
themes or custom colors, contrast, map detail, pause behavior and autosaves.
The interface starts maximized; the outliner and tile panels float over the map.
The **Advance…** menu contains calendar skips and the event arrow expands the log.
Autosaves use a separate file, available through **Load autosave** on the title
screen. See [INTERFACE.md](INTERFACE.md) for the settings and layout.

Choose a village service in the Location sidebar for instant access inside the settlement. Local missions require accepting a posting at
its hall, traveling to the site, doing the work and returning for payment.
Select a trail and use Travel to head outside. Watch teams (W), parties (P) and caravans (>) follow their funded assignments. The registry shows individual duties. Player
employment requires visiting the Workshops and staying during planned Work hours.
Earned wages settle at month end according to actual attendance. Menus allow the
clock to continue by default; visible information refreshes after committed
world updates. Settings can restore pausing on menus.

## Worlds and simulation

The start-menu Options configure world dimensions, settlements, population,
seed and map detail. Defaults are 16,000 × 16,000 tiles and 3,000 settlements.
All settlements run their economy; population and Gu ownership use compressed
ID ranges rather than a Python object for each person. Detailed exceptions,
large worlds and long advances still add processing and memory costs.

The ASCII terrain renderer runs separately from group markers. Maps retain
cached terrain while panning, zooming and updating parties or caravans.

## Saves

The current save format is **22**. Earlier formats are unsupported.
Three manual slots live in `saves/`. Save capture validates the complete world,
then writes atomically. A failed write preserves the previous file. Loading
resumes paused. Existing save files are not automatically deleted or converted.

## Data and code

- `gu_catalogue.json`: Gu definitions, combat effects, feeding and NPC templates.
- `simulation_time.py`, `simulation_schedule.py`: clock and event scheduling.
- `population.py`, `resident_gu.py`, `economy.py`: demographics and village ledgers.
- `caravans.py`, `hub_trade.py`, `market_gu.py`: physical trade and Gu supply.
- `frontier.py`, `village_context.py`, `village_view.py`: local terrain, duties and the settlement map.
- `player_schedule.py`, `daily_plan_ui.py`: character orders and month planner.
- `monthly_prices.py`, `payroll.py`, `employment.py`: price books, budgets and monthly pay.

See [EARLY_GAME.md](EARLY_GAME.md) for the opening and graduation requirements.
See [LOCATIONS.md](LOCATIONS.md), [TIME.md](TIME.md),
[GU_WORMS.md](GU_WORMS.md), [WORLD_ECONOMY.md](WORLD_ECONOMY.md) and
[SIMULATION.md](SIMULATION.md) for mechanics and scaling details.
[CODE_AUDIT.md](CODE_AUDIT.md) records the cleanup and measured performance.

## Verification

```powershell
python -m unittest discover
python benchmark_npc_performance.py --settlements 100 --days 3 --generation 7
python benchmark_playthrough.py gui --settlements 24 --world-size 512
```

Benchmarks report measured computation time, not guaranteed animation frame rates.
See [PERFORMANCE_REPORT.md](PERFORMANCE_REPORT.md) for the measured 3,000-settlement
playthrough, 7-billion-resident stress test, save/load costs and 1080p/4K camera results.
See [PERFORMANCE_REDESIGN.md](PERFORMANCE_REDESIGN.md) for the new engine's
whole-world comparisons and the explicit 30× performance gate, and
[SIMULATION_REDESIGN.md](SIMULATION_REDESIGN.md) for the implementation boundaries.
See [MONTHLY_PERFORMANCE.md](MONTHLY_PERFORMANCE.md) for the current under-ten-second
year target, full-world measurements and reproducible monthly-economy checks.
