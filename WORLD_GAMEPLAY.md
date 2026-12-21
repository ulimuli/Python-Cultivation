# Village visits, clan contracts and Southern Border trade

These systems use real village stocks, residents, food reserves and finite pools
of primeval stones. They retain the character map and embedded Tk panels.

## Clickable village buildings

**Location** displays ten buildings in character art, connected by village paths.
Click a building to set out; advance time to arrive. Same-clan visits take one
hour; entering another clan on a legacy multi-clan tile and visiting its building
takes six. **Cancel travel** clears the destination without refunding elapsed time.
The current and queued buildings are highlighted for the selected clan. Wilderness
has no usable village buildings. Local travel occupies the planner, ends active
work and prevents remote services; the ordinary schedule resumes after arrival.

Offices resolve their current living residents. Personal opinion stays with that
resident's ID, so succession changes whom the player must befriend. An outsider
applying to a new clan needs 25 clan relations and 10 personal relations with its
living head. Birth clansmen and recognized former members are admitted with
nonnegative clan relations. These thresholds are adjustable game values.

At the **Clan Treasury**, contribution buys real supplies: two points per stone,
or twice the current buying quote rounded up to at least one point per unit. Redemptions preserve lifetime
merit and reprice marginal units. Available ranks respect both the market and the
player; stores reserve seven days of resident demand, and Food path exports are protected below
fourteen granary days. Membership, a living steward and non-hostile relations are
required. Empty treasuries and stores cannot grant rewards.

## Playing

Travel to a clan through **Location**, then open **Missions** or the local
**Mission Board**. Select a posting to see its reason, rank and deadline. Accept
it, obtain supplies if needed, and use **Report / carry out** at the issuing clan.
Only one contract can be active. Patrol and escort assignments require membership; trusted
outsiders may deliver goods. A hostile clan or issuer refuses postings.

New characters first awaken and complete their home academy year. Field contracts
unlock at graduation. Their study group can continue into service, or they can
join another available Gu group through **Groups**. Graduate field assignments
require a group; established Legacy characters retain solo access.

## Gu groups and mortal work crews

Gu groups normally have five places. The player joins four existing Gu Masters;
NPC-only groups and mortal crews resolve up to five living residents from stable
ID buckets. Partial groups show vacancies. This follows the graduate group work
in [Chapters 88–89](https://www.webnovel.com/book/reverend-insanity_7996858406002505/a-sickly-snake-coiling-around-the-legs_24170121815716152).
Civilian work crews are a game extension, not five-person Gu combat squads.

Settlement worlds now use a shared board of dozens of notices for guards,
patrols, repairs, ration deliveries and physical caravan escorts. The player and
NPC groups reserve the same contracts, rewards, materials and resident IDs.
Failed jobs return reserved wages and recoverable materials; successful work
changes real stocks and security. Assigned workers leave ordinary production
while away. The board resolves two field groups and two labor crews daily, with
at most twelve detailed jobs active per clan and twenty recent outcomes retained.

Local numbered standings combine cultivation, composition and recorded service.
Better groups require cultivation, merit and clan relations. At cultivation
Rank 2, a graduate can register a group, recruit four living Gu Masters, dismiss
members, assign complementary duties and choose a policy. Suitable fed Gu
support those duties and affect security; policy changes work duration. Player
contracts divide total rewards with teammates and build cohesion and relations.

See [Groups and the shared mission hall](GROUPS_AND_MISSIONS.md) for controls,
budgets, saving and the compressed ranking model. Pre-settlement legacy worlds
retain their original weekly job scheduler. Numeric schedules, joining thresholds
and policy effects are game balance; the novel's complete mission quotas and
abandonment rules remain future work.

For an escort, accept a preparing convoy's posting and travel to **Caravan Hall**
before it departs. Reporting joins the journey and brings the player to the
destination. Accepting alone does not improve convoy safety. Leaving the clan,
missing departure, abandonment or expiration fails the assignment. A successful
escort pays once from the convoy's reserved freight.

**Caravans** shows sortable routes, guards, cargo stages, dates, live risk and
delivered/lost totals. Select a route and use **Show selected journey on map** to
highlight its actual path. **Routes** shows physical crossings; **Danger** shows
terrain exposure rather than the live risk of a specific shipment.

## Contract balance

| Contract | Trigger | Reward and effect |
| --- | --- | --- |
| Provisions | Granary below 30 days after allowing for incoming food | 1,000–40,000 units; each adds one ration; reward = ceil(base value × units) + max(4, units // 2,000); 8 member merit |
| Workshop supply | An imported normal Metal/Wood/Earth/Water stock plus incoming cargo is below 2,500 | Up to 3,000 units; actual store replenishment; ceil(base material value × units) + 8 stones; 6 member merit |
| Route patrol | Security below 50 or current route risk at least 20% | Eight occupied hours; 8 stones; +25 route security capped at 100; 10 member merit |
| Caravan escort | Existing funded convoy is still preparing | Wage reserved from freight, capped at half its freight and max(4, 2 × route days); 12 member merit; player protection reduces encounter chance by 15 points |

Completion gives +3 clan relation and +4 opinion with the original issuer if that
person still lives. Members gain both spendable contribution and lifetime merit.
Failure refunds reserved clan rewards and costs 2 clan relation. Settled kinds
have a seven-day cooldown per clan. Delivery registration occupies one hour and
checks storage before taking inventory. Granary/store overflow never duplicates
goods or silently destroys a player's delivery.

Ordinary provision/patrol deadlines are fourteen days. Supply contracts allow at
least fourteen days or a known supplier's round trip plus five; without a known
supplier they allow thirty. Escort deadlines follow scheduled arrival plus three
days. Large time-button requests stop just after an active contract expires.

## Freight, stocks and guards

New games initialise every settlement and its economy at startup. Regional
market cities dispatch all new caravans, buy village surplus, and redistribute
resources and Gu between villages and cities. Imports arrive with actual cargo;
opening a shop or visiting a village cannot replenish foreign supplies.

City-owned circuits have finite cargo, Gu, purchase purses and reserved wages.
They sell and buy at the destination, then travel home with the remaining assets.
The character map displays cities as @ and moving caravans as >. The Caravans
panel shows locations and manifests and can highlight their physical journeys.

See [WORLD_ECONOMY.md](WORLD_ECONOMY.md) for the complete city, commerce,
feeding, save and performance rules. Legacy prepaid single-item shipments remain
readable and finish with their original escrow and escort contracts. On expansion,
old village dispatch routes retire; all new dispatches belong to market cities.

## Geography and references

New 200 × 200 worlds contain small village clusters separated by plains, forests,
mountain ridges and a river. Natural routes traverse every interior terrain tile.
Only settlement tiles create clans. Regions favor different specialties and cap
farmland's daily ration capacity at 0.9–2.0 times starting population, making some
villages reliant on imported food. Farm labor still bounds actual harvest.

| Character | Terrain | Player travel hours per tile |
| --- | --- | ---: |
| 0 | Plains | 12 |
| 1 | Forest | 18 |
| 2 | Settlement | 12 |
| 3 | Mountains | 24 |
| 5 | River | 24 |
| d | Desert dunes | 20 |
| s | Snow and ice | 24 |
| o | Open sea | 24 |
| a | Oasis | 12 |

New worlds generate no roads, passes or separate crossings. Travel uses twelve
hours divided by terrain speed, with mountains and water halving speed. Regional
walls retain rank-dependent suppression. Legacy code `6` displays as plains.
Already funded convoys keep their old travel costs until their return, then
future dispatches use the new rules. Economic layers retain water landmarks.

Convoys use the same physical path costs and travel twelve hours per day, allowing
for camps and rest. Map travel and assignments occupy the planner and do not also
earn scheduled wages or aperture cultivation. Inn fees still accrue.

The reference is [Reverend Insanity, Chapter 39](https://www.webnovel.com/book/reverend-insanity_7996858406002505/toad-caravan-merchant_21887780774804928),
which describes Southern Border clan villages, mortal agriculture, protected trade
and journeys disrupted by beasts and weather. Its annual major merchant caravan
is a different scale from these local convoys. Exact durations, salaries, losses,
taxes, yields and security bonuses are adjustable game values, not canonical figures.

## Saves and extension points

Save format 22 restores current ledgers directly. Earlier save formats are unsupported.

New academy students learn Gu handling before graduating. Patrols and escorts
require a usable readied combat Gu once the player has entered
the Gu system. Activating readied Gu consumes actual sea essence. Assignment time
occupies the full paid action; bring matching path/rank/rarity materials because journeys cannot
buy food from village stores. Optional time skips stop at the first missed meal.
Existing saves receive an empty Gu ledger and retain their course requirements.
See [GU_WORMS.md](GU_WORMS.md) for feeding, fusion and catalogue editing.

`geography.py` owns terrain costs/routing; `caravans.py` owns scheduling;
`hub_trade.py` owns city circuits and cargo; `market_gu.py` owns world-clock shop upkeep;
`missions.py` owns contracts; `economy.py` owns production and paid imports;
`world_state.py` validates cross-system ledgers; `gameplay_ui.py` renders panels.
Future special resource points can provide suppliers without changing this cargo
ledger. Add seasonal hazards or encounters at departure/arrival, preserving IDs,
funds and goods. Bigger worlds need chunked persistence and a partitioned scheduler;
the existing cohort benchmark does not establish billion-person trade performance.
