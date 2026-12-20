# Village strongholds and the surrounding trails

Open Location on a settlement tile to see the clan stronghold, its roads,
forest, ridges and farmland. Wheel zooms, right drag pans and Fit returns to
the village. Select a destination and use Travel to set out. Advance the clock
to finish the trip. The world tile stays the same throughout the expedition.

Services within the settlement are instant. Appointments, employment, lessons
and cultivation still consume time. Visiting from outside requires a return trip.
The registry shows each resident's identity and current duty. Local maps draw
whole parties and caravans. Civilian homes and daily walks are omitted.

The map marks postings with ?, your contract with !, wild Gu searches with G,
on-duty watches with W, field parties with P and local convoys with >.
Use Guard duty to review the current risk and security of linked trade routes.
The duty list also shows incoming and outgoing trade while convoys are away.
Their world routes determine when they appear at the settlement.

## Mission hall → site → hall

New local hall contracts follow a complete round trip:

1. Visit the **Mission Board** building to accept a funded posting.
2. Travel to its marked local site. Your group walks with you.
3. Carry out the work there. Time, repair materials, deliveries and security
   effects use the existing mission rules, once.
4. Return to the issuing mission hall and report to collect the reserved reward.

The **Missions** layer shows available contracts, your accepted contract and real
NPC groups' assignments. Nearby markers combine into a numbered cluster retaining
every contract. Clicking a marker opens its current issuer, requirements, work,
deadline and group details. Closed contracts cannot be accepted from stale pins.

Patrols and wild Gu searches use stable countryside trail locations. Watch teams guard the perimeter. Deliveries and building repairs resolve at the settlement. All these local
sites lie in the village's finite local area on the same world tile. Negative
local coordinates describe countryside west of the settlement, not another world
tile. Existing **world caravan escort** contracts still accompany actual convoys
between world settlements and are labeled separately.

NPC groups walk from the hall to their objective, work, walk back and receive
their reserved payment on return. Exact work/report timestamps drive a bounded
event queue. Food is handed over at the Treasury, repairs and security apply at
the work site, and recovered Gu arrive in the village inventory when the group
returns. A group cannot earn its normal economic output for the same mission
workday. Dead or unprepared members can still cause failure under existing rules.

Saving preserves journeys, completed work and held payments. A closed or expired
contract leaves a stable visited address, so the player never jumps back to the
gate. Contracts retain their exact site coordinates and itineraries.

