# Gu catalogue and supply

## Temporary Academy patterns

Open **Inventory → Care & refinement → Academy patterns**. Choose a path, rank
and ability. At a Clan Academy, commission a Gu up to your own mortal rank.
For example, Fire path, Rank 5 and Attack produces a Rank 5 Fire Attack Gu.

The academy charges 100, 500, 2,500, 12,500 or 62,500 stones by rank and
consumes one unit of the matching Common material. Bring extra for food.
You receive an unrefined Gu with a rank-based feeding interval. Patterns cannot
be resold. They can be refined, upgraded and used through normal controls.
Your first refinement can still bind your vital Gu.

Each of the 17 paths has 26 ability patterns. Wisdom has its own materials.
The 442 family IDs each support ranks 1–5, giving 2,210 combinations. The
family ID stays stable when a specimen upgrades. Path variants share abilities.
These are temporary game designs. They do not spawn in markets or displace
other Gu in academy grants. Ordinary NPC shopping still uses market stock.

Run `python audit_gu.py --patterns` to export the combinations. Base price is
the direct commission fee for the listed rank. Essence is the base cost
before stage conversion.

## Ordinary stock

The catalogue contains 211 named Gu, plus 153 procedural habitat specimens.
The expanded selection adds attack, defense and support options at ranks 1–3
across all 17 supported paths. Adding names divides existing habitat births
among more varieties; it does not increase total production or create stock.

Names mix novel Gu with original game varieties. Novel examples include
Bronze Skin, Beast Skin, Bone Spear, Black Mane, Spiral Bone Spear, Bone Spike,
All-out Effort, Arm Bone Wings, Big Soul Worm, Body Spirit, Blood Moon,
Blood Steps, Bladewing Blood Bat, Clear Wind Wheel, Chimney Smoke,
Accumulating Ash, Charred Thunder Potato, Blue Bird Ice Coffin,
Broadsword Light, Carapace, Chainsaw Golden Centipede and
[Little Light](https://reverend-insanity.fandom.com/wiki/Little_Light_Gu).
The other new varieties are game additions, not a claim that they appear in
the novel. Path assignments use this game's existing 17 resource categories;
rarities, essence costs and combat effects are game balance values.
The [novel Gu index](https://sagaofgu.com/gu/) was used to check named examples.

`gu_catalogue.json` uses schema 4. Each named Gu needs a short entry:

```json
{"id":"moonlight","name":"Moonlight Gu","rank":1,"path":"Light path","rarity":"Common","combat_buff":90}
```

The catalogue stores a base power or multiplier. `stat_registry.profile`
determines the mechanical role and activation method. Attack, Defense, linked
support and Focus have separate effects. Boar Gu train the body outside combat.
Liquor Worm refines essence instead of adding attack. Only refined, fed Gu
within the control limit can contribute. Run `python audit_gu.py` to see
all 364 definitions and 1,463 legal rank variants, including upgrades.

Shared `defaults` supply price, activation cost, feeding intervals, refinement
and upgrades. Override only what differs: `price`, `essence`, `feed_hours`,
`grace_hours`, `slot`, `refinement` or `upgrade`. Slots are `attack`, `defense`
and `support`; buff Gu default to attack and multiplier Gu to support.
There are no art, source, balance-note, academy-eligibility or restock fields.

`local_gu` supplies procedural battle specimens for all existing paths, resource
ranks 1–3 and configured rarities. They use the same rules as named Gu. These
labels are procedural game names. Keep generated IDs and named IDs stable when
editing an existing save. Recipes list their inputs and output; supporting
resources and ordinary costs inherit defaults unless overridden.

## Production, caravans and discovery

Gu habitats follow **actual resource output**, matching path, rank and rarity.
Imports, an idle site and opening the shop do not count as production. Ordinary
villages cannot create Rank 4+ Gu. Common tending sites need qualified, fed
resource keepers; Uncommon and Rare habitats follow their slower resource sites.

Each 1,000 Common, 2,000 Uncommon or 8,000 Rare resource units yields a specimen
at Rank 1. The requirement doubles for each following rank. Partial progress is
saved. Definitions sharing a habitat divide its births. Four out of five births
enter village stock; the fifth stays wild in the local region. These are game
abstractions of the requested resource habitats.

There is no Gu stock capacity or restock calendar. Supply is limited by real
production and feeding. Starting specimens are finite native world assets.
Caravans physically buy and deliver specimens, and their sale demand depends on
residents and missing loadouts. Imported materials alone cannot create foreign
Gu. NPC replacements purchase living specimens from the same village inventory.

The Mission Board posts local discovery expeditions when wild Gu exist.
Accepting reserves one reported specimen. A successful player search adds that
unrefined Gu to personal inventory; NPC groups bring it to village stores.
Failed or abandoned searches release the same reservation. Money is reserved
from the issuing clan treasury, as with other shared contracts.

## Academy and upkeep

The academy draws up to ten Rank 1 specimens from available village inventory:
80% from local production and 20% randomly from the inventory. When the native
quota is unavailable, the remaining choices use existing stock. The random
portion can also select native specimens. Rare and Uncommon Gu are eligible;
there is no academy flag. The first grant consumes one actual specimen.

Students receive up to fourteen feeding units reserved from clan materials.
Unchosen feeding grants return to stores. Feed Common materials of the Gu's path and rank regardless of Gu rarity.
Named Gu keep their original schedules at their base rank. Academy patterns
and upgraded Gu use the following schedule.

| Gu rank | Units per meal | Hours between meals | Upgrade to this rank (Common / Uncommon / Rare) |
| --- | --- | --- | --- |
| 1 | 1 | 12 | — |
| 2 | 1 | 24 | 10 / 3 / 1 |
| 3 | 2 | 72 | 20 / 5 / 1 |
| 4 | 3 | 168 | 40 / 10 / 2 |
| 5 | 5 | 360 | 80 / 20 / 3 |

With **Allow higher ranks** enabled, one Rank 3 Common Wood material
can supply five Rank 2 Wood units or 25 Rank 1 Wood units. Leftover portions
stay in your pack for feeding. You cannot combine them upward or spend
them on upgrades. Only whole materials of the target rank count for upgrades.
Use **Inventory → Care & refinement → Feeding** to plan 30 days of meals.
Default auto-buy waits until a meal is due. Enable a **Reserve order**
to purchase ahead from the current market. The monthly budget and savings floor
also apply to emergency auto-buy. Orders require local stock. A planned trip
does not reserve goods at its destination. See [Clan territory](TERRITORY.md).

Carried Gu also need actual food aboard
their convoy. Hunger prevents use and eventually kills the Gu; losing vital Gu
causes aperture backlash.

The new-game **Journal** guides the first refinement, one early teaching meal,
practice and a supervised spar. Combat activations use the actual loadout and
essence costs. The automatic spar switches to ordinary attacks when essence runs low.
See [EARLY_GAME.md](EARLY_GAME.md) for the first-year sequence.

Upgrades still consume matching materials one rank higher, plus stones and
essence. Fusion consumes its actual input Gu. Mortal upgrades end at Rank 5.
Look for developed outposts and caravan imports for higher-rank materials.

Save format 22 restores current ledgers directly. Earlier save formats are unsupported.
