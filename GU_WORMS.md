# Gu catalogue and supply

The catalogue contains 205 named Gu, plus 144 procedural habitat specimens.
The expanded selection adds attack, defense and support options at ranks 1–3
across all 16 supported paths. Adding names divides existing habitat births
among more varieties; it does not increase total production or create stock.

Names mix novel Gu with original game varieties. Novel examples include
Bronze Skin, Beast Skin, Bone Spear, Black Mane, Spiral Bone Spear, Bone Spike,
All-out Effort, Arm Bone Wings, Big Soul Worm, Body Spirit, Blood Moon,
Blood Steps, Bladewing Blood Bat, Clear Wind Wheel, Chimney Smoke,
Accumulating Ash, Charred Thunder Potato, Blue Bird Ice Coffin,
Broadsword Light, Carapace, Chainsaw Golden Centipede and
[Little Light](https://reverend-insanity.fandom.com/wiki/Little_Light_Gu).
The other new varieties are game additions, not a claim that they appear in
the novel. Path assignments use this game's existing 16 resource categories;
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
all 349 definitions and 1,403 legal rank variants, including upgrades.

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
Unchosen feeding grants return to stores. Every meal consumes one unit matching
the Gu's path, current rank and rarity. Carried Gu also need actual food aboard
their convoy. Hunger prevents use and eventually kills the Gu; losing vital Gu
causes aperture backlash.

The new-game **Journal** guides the first refinement, one early teaching meal,
practice and a supervised spar. Combat activations use the actual loadout and
essence costs; ordinary combat choices remain available when essence is low.
See [EARLY_GAME.md](EARLY_GAME.md) for the first-year sequence.

Upgrades still consume matching materials one rank higher, plus stones and
essence. Fusion consumes its actual input Gu. Mortal upgrades end at Rank 5;
Seek higher-rank materials at wilderness deposits.

Save format 22 restores current ledgers directly. Earlier save formats are unsupported.
