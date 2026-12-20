# Schedule

**Schedule** sits immediately after **Journal**, in the standard management
panel beside the real map. There is no extra village preview.

## Customize the day

Choose a time range in fifteen-minute increments, an activity and its destination,
then **Assign block**. The assignment replaces that interval; **Clear to rest**
makes it free time. The day always contains 24 hours. **Apply** commits the draft;
closing the panel discards unapplied routine edits. Reserve at least six hours
of sleep and two hours of meals.

Use **Month planner** to assign saved routines to any of the thirty dates, browse
future months or set a repeating thirty-day pattern. Date-specific assignments
override that pattern; unassigned dates use the default day. Editing a routine
changes every date referring to its name. Unapplied draft changes remain local
to the editor while the clock continues.

Academy, cultivation and work presets are starting points. **Save routine** keeps
up to twenty named custom routines; saving an existing name replaces it. Select
a living Gu under **Rules & upkeep** for repeating refinement or practice.
A fully refined Gu's refinement block becomes recovery time.

The routine controls nurture, recovery, sleep, meals, academy study, workshop
work and selected-Gu refinement/practice. Travel follows the existing local
route and consumes real time. Wages accrue only after arrival and while working,
paid at month end from the finite employer treasury in proportion to hours worked.
Apply for work at the Workshops before scheduling shifts. Quitting preserves
earned claims; an insolvent employer retains unpaid wages. Home is a residential
building, not the gate.

Academy practicals still require inspection, practice, exercises and course
requirements. The instructor no longer overwrites a customized routine.
Background study blocks bring the student to the academy; instruction buttons
add specific lesson orders.

## Character orders

Academy, Gu, mission, market, clan and aperture actions enter the same queue.
World-map movement also queues journeys for characters using the planner.
Orders can be due now, after a routine block or at the next free block. Reorder
or remove pending actions in **Orders**. An activity in progress keeps its place;
cancelling never refunds elapsed time.

Orders occupy the character exclusively. Refinement, appointments, missions and
journeys cannot also earn workshop wages or nurture the wall. Start requirements
are checked before work, and existing service rules validate the completion.
Service costs and results commit once at completion; wages accrue during actual
on-site work. Gu feeding and starvation retain their exact deadlines throughout.

Local mission orders visit the issuing hall, accept a funded contract, walk to
its actual site inside the same world tile, work there and return to report.
Only the hall releases the reserved reward. Encounters pause for player combat
decisions; the surviving order resumes afterward. Escort orders join the actual
funded caravan and settle its existing wage at the destination. Standalone
visits pause on arrival when no further orders follow.

Blocked tasks show a reason and normally pause world time. Correct the problem,
reorder/remove the task, or add recovery/supplies. Immediate recovery and supply
orders can precede a blocked task. With the pause rule disabled, the character
waits and rechecks hourly while the world continues. **Pause routine** suspends
planned work without awarding progress for the suspended interval.
**Apply & run** closes the panel and resumes the shared world clock.

## Implementation and saves

`player_schedule.py` owns one player's bounded routine/order ledger.
`daily_plan_ui.py` edits a draft; its visible status refresh runs twice a second
and stops when hidden or destroyed. The timeline reuses 101 canvas items.
No resident receives an extra schedule object, widget, clock or timer.

`SimulationTime` remains the only world clock. Execution jumps between routine
changes, arrivals, completions and existing events. Hourly fields are compatibility
views; quarter-hour assignments execute at their actual boundaries. Population
compression and complete world settlement remain in use.

Save format **21** includes routines, month assignments, custom presets, pending
actions, employment claims, active completion timestamps and tutorial counters.
Loading stays paused and does not
repeat a completed reward. Older save formats are intentionally unsupported.

Tests: `python -m unittest test_player_schedule test_daily_plan test_aperture_ui`.
Run `python benchmark_player_schedule.py` to compare planner overhead and verify
world ledger hashes and cultivation results against the hourly reference.

One ordered seven-day comparison on 27 October 2026 used 3,000 settlements and
6,390,668,600 residents: hourly reference **7.605 s**, active planner **6.699 s**.
Every compared world ledger hash and cultivation result matched. This is one
sample, with the reference run first; cache warmth and timing variance mean it
does not establish a planner speedup. Raw results are in
`performance_results/player_schedule.json`.
