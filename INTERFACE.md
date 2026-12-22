# Interface and settings

The desktop interface keeps the letter maps, cached terrain renderer and existing
simulation. It starts maximized when launched normally. **F11** or **Alt+Enter**
toggles fullscreen; **Menu → Settings** selects the startup display mode.

## Food and land

Open **Inventory → Care & refinement → Feeding** to see whole units, prepared
portions and the first shortfall over 30 days. Select a shortage to plan a purchase.
Use **Land ceiling** on the world map to find promising tiles by path.
Open **Territory** to inspect control, output and the next investment price.
Read [Clan territory](TERRITORY.md) for expansion and supply rules.

## Layout

- Character, cultivation, essence, health, stones and the shared clock sit above
  the map. **Space** pauses/plays and **1–5** selects time speed.
- The main row opens Character, Aperture, Inventory, Map, Missions, Journal
  and Schedule. Open Menu for Clan and Groups. Inventory contains Loadout,
  Materials and a shortcut to Care & refinement.
- Tile inspection opens a floating detail panel. Closing it exposes the same
  map and camera. Wider screens open large management pages beside the map;
  compact screens use the available window for those pages.
  Character, academy, aperture and group pages scroll when their contents exceed
  the viewport; their close controls remain fixed above the content.
  Outer scrollbars appear only when needed and use the selected UI palette.
- The title menu and character creator also scroll when using larger text.
  Character creation keeps its Back and Begin life buttons visible.
- The outliner shows the next Journal step, cultivation, group size and incoming
  caravans from actual game state. It collapses automatically on compact screens;
  **Outliner** opens it on demand. Its contents scroll at large text sizes.
- **World / Location**, layers, Dao-path filtering, centering and zoom stay near
  the bottom of the world map. **Whole world** opens the full atlas.
- Inventory and the daily planner use the main window. Dismissing an invalid
  unfinished daily-plan edit restores the previous valid plan; **Done** still
  requires six sleep hours and two meal hours.
- The event log starts as one line. Its arrow expands it. Bulk time advances
  remain available under **Advance…**, including long calendar skips.

The location map uses the same top bar and clock. Its local controls retain
physical travel, services, resident inspection, camera movement and mission pins.

## Aperture

The aperture is a graphical RPG-style cultivation sheet inside the same window.
It uses the standard management-panel width, leaving the map visible beside it
on larger screens.
Framed stat cards flank the primeval sea on larger screens; compact windows
stack and scroll the cards. Practice controls stay pinned below the content and
wrap when the interface font is enlarged. Resizing an open sheet switches between
the docked and compact layouts automatically.

The sea shows its actual percentage of the whole aperture. A separate dashed
line marks the aptitude ceiling; next-stage essence has a distinct layer.
Rank changes the essence color and stage changes the membrane. The existing
nurture, rest, stone absorption, breakthrough and Gu-management actions retain
their rules. Awakening unlocks use of the aperture. Rank 5 peak ends progression.

There are no individual Gu illustrations or markers on this screen. **Gu worms**
opens the existing list, so neither the drawing nor its updates scan the player's
inventory. Palette changes apply live. Sea ripples reuse a bounded set of native
canvas shapes; timers stop when the view is hidden or closed.

## Display and appearance

Settings are available from both title-menu **Options** and in-game **Menu**.

| Setting | Behavior |
| --- | --- |
| Window mode | Windowed, maximized or fullscreen |
| Windowed resolution | Presets from 1024×768 to 2560×1440, clamped to the display |
| Interface scale | 75–175%; independent of map magnification |
| Theme | Jade, Obsidian, Parchment or Midnight |
| Accent / background | Native color picker or `#RRGGBB`; blank uses the theme |
| High contrast | Stronger text and borders |
| Outliner / map hints | Choose which supporting information stays visible |
| Starting map letter size | Existing 6–32 point map zoom baseline |
| Distant map detail | Existing Fast, Balanced and Detailed terrain budgets |

Background customization derives the text and panel colors automatically.
Windows requests per-monitor DPI awareness before creating the application
window. Named fonts scale centrally; legacy explicit headings and art retain
their font family. The supported minimum desktop content area is 760×600.
Full-map letter colors remain unchanged when changing the interface theme.

## Gameplay and saves

**Pause when opening menus**, **pause when Gu need feeding**, **ask about saving
before leaving**, and **starting time speed** are configurable. Display settings
always open at a settled, paused point. Loaded games always resume paused.

Optional autosaves run every **7** or **30** game days; the default is **off**.
They wait for a complete world step, capture a validated snapshot on the UI
thread and write through the existing background atomic-save writer. They use
`saves/autosave.json`, leaving the three manual slots intact. **Load autosave**
appears on the title menu and is enabled when that file exists.

Preferences live in `saves/settings.json`, separately from each world's saved
state. Failed validation or writes preserve the previous preferences. Existing
version-1 preferences load with defaults for the additional settings. Applying
display preferences does not regenerate a world or change its population scale.

## Performance and verification

The shell overlays its panels on the existing map stage. Opening tile details
or the outliner does not resize the terrain viewport. Color-only preference
changes retain the existing terrain raster. Camera and map render jobs keep
their existing cancellation, caching and worker behavior.

The outliner refreshes from bounded current-session records, without enumerating
residents. Unchanged values and repeated inspections reuse their prior work.
Layout work is coalesced after resizing; theme traversal occurs only when
opening a screen or applying preferences. There is no additional outliner timer.
Owned callbacks, pending layout jobs and named UI fonts retire on the Tk thread.

`test_ui_shell` checks minimum through full-HD desktop layouts, large text,
theme persistence, invalid-color recovery, unchanged simulation and terrain,
the embedded inventory/planner, independent autosaves, menu pause behavior and
fullscreen. Startup, local-map, overview, save and complete regression suites
also exercise the integrated interface.

Validation: the complete 680-test suite passed, followed by 53 focused checks
covering the final interface, title menu, character creation, preferences,
clock and atlas changes. Compilation and whitespace checks also passed.
The complete run still emitted Tk variable-finalization warnings while destroyed
test sessions were being collected by background threads; the final focused run
completed without those warnings or UI callback errors.
