"""Mortal stat definitions and side-effect-free inventory projections.

The inventory and wilderness resolver share the same side-effect-free calculations.
"""
from dataclasses import dataclass
from math import floor, isfinite
from types import MappingProxyType
from cultivation import aptitude, rank_of, stage_of
from gu_catalogue import catalogue


@dataclass(frozen=True)
class Field:
    label: str
    unit: str
    source: str
    rule: str


def index(rows):
    result = {}
    for key, label, unit, source, rule in rows:
        if key in result or not all((key,label,unit,source,rule)):
            raise ValueError(key)
        result[key] = Field(label,unit,source,rule)
    return MappingProxyType(result)


MASTER = index([
 ('rank','Rank','1–5','Cultivation breakthroughs','Sets usable Gu rank, essence quality and mental capacity. No flat damage bonus.'),
 ('stage','Stage','1–4','Aperture progression','Initial, middle, upper or peak. Each step within a rank halves activation cost.'),
 ('aptitude','Aptitude','%','Character or permanent aptitude change','Sets total sea capacity and natural recovery. Does not multiply attack.'),
 ('awakened','Awakened','yes/no','Ceremony','Required for using Gu. An unopened aperture holds no usable essence.'),
 ('progress','Wall progress','points','Nurture and refinement of the aperture','At the existing cultivation threshold a breakthrough can be attempted, subject to aptitude and the mortal cap.'),
 ('strength','Body development','0–100','Permanent training, including completed boar treatments','Each point adds 0.5 to base Attack. Already acquired strength survives selling the worm.'),
 ('health','Health','0–100','Wounds, healing and rest','At zero the encounter resolves according to its stakes. Outside combat recover one point per 30 minutes.'),
 ('essence','Ordinary essence','sea points','Rest, cultivation and paid actions','All reserves share the aptitude limit. Gu spend old reserves first, then refined and current essence.'),
 ('enriched','Enriched essence','sea points','Eligible essence conversion','One point occupies one unit of sea volume and pays two ordinary points. No extra attack multiplier.'),
 ('strain_until','Aperture strain','game seconds','Vital Gu backlash','Gu cannot activate until this timestamp. It does not erase permanent body changes.'),
 ('attack','Attack','points','20 + 0.5 × body development + active offensive Gu','One value for all sources. Only attacks that reach the target count. A linked bonus scales its matching Gu contribution only.'),
 ('defense','Defense','points','Active protection and temporary cover','Each point covers one point of incoming Attack. Covered points deal 10% and excess points deal 40%. No further armor roll.'),
 ('accuracy','Accuracy','%','85 base, sight and precision effects','Subtract target Evasion, then clamp the chance to hit to 5–95%. One roll per strike.'),
 ('evasion','Evasion','percentage points','5 base, agility and restraints','Subtract once from enemy accuracy. Never grants a second dodge roll.'),
 ('tempo','Attack speed','strikes/round','1 base, haste and slowing effects','Carry fractional strikes to the next round. Each strike pays its own activation cost.'),
 ('speed','Movement','m/round','4 base, movement Gu, terrain and leg injuries','Changes separation. The faster side closes or opens distance by the difference. Also governs pursuit and retreat.'),
 ('detection','Detection','points','0 base, scouting, senses and visibility','At contact compare with opposing concealment. A tie reveals the target. No change to accuracy.'),
 ('concealment','Concealment','points','0 base, terrain and concealment Gu','Strictly beating detection while the enemy fails to hide gives one opening strike. Both hidden means no contact.'),
 ('capacity','Mental capacity','control points','Rank, stage and one active Wisdom focus','Focus must fit before its bonus applies. Stored Gu use no control.'),
])

DERIVED = index([
 ('energy','Usable essence','ordinary equivalents','Current + 2 × refined + weaker reserves scaled by quality','Spending budget only. Do not store or add this to the sea.'),
 ('recovery','Essence recovery','sea points/hour','Floor of aptitude / 10 after awakening','Fills free sea volume while resting. No recovery in the round estimate.'),
 ('load','Mental load','control points','Sum of active worm loads','Reject a selection above capacity. No penalty for ownership.'),
 ('reach','Reach','meters','Longest available offensive source or 1 m for melee','Maximum possible distance. Hover or change distance to see which sources reach.'),
 ('hit','Hit chance','%','Accuracy and target Evasion','Unavailable without a target. Zero if out of range.'),
 ('damage','Damage on hit','HP','Attack against target Defense','Floor the sum of covered and uncovered damage once. Zero when no attack reaches.'),
 ('upfront','Sustained setup','ordinary equivalents','Maintained activations','Paid once on enabling the selected sustained abilities.'),
 ('per_round','Avg. cost / round','ordinary equivalents/round','Maintenance + strike costs × attack speed','Assumes continuous attacks at the selected distance. No charge for an unused strike.'),
 ('endurance','Rounds incl. windup','rounds','Usable essence, start cost, maintenance and discrete strikes','Count complete rounds at this tempo with zero initial strike progress. Free attacks are unlimited by essence.'),
])

WORM = index([
 ('id','Definition ID','stable key','Gu catalogue','Shared by copies. Never identify a species by its display name.'),
 ('uid','Owned ID','unique key','Acquisition','Identifies one worm. Cannot occupy two positions. Identical definitions cannot stack in one activation group.'),
 ('rank','Gu rank','1–5','Definition and upgrades','Compared against Master rank. Upgraded copies replace the base rank for cost and effect calculations.'),
 ('path','Path','tag','Definition','Checks compatible linked effects. Matching paths alone give no free bonus.'),
 ('rarity','Rarity','tier','Definition','Affects price and feed requirements. No automatic damage bonus.'),
 ('role','Purpose','category','Profile','Combat roles affect a selected group. Training and cultivation require a separate action.'),
 ('activation','Activation','trigger','Profile','Per strike, maintained, linked to a matching attack, or outside combat.'),
 ('modifiers','Effects','typed values','Profile and upgraded rank','Only registered combat fields may be modified. Flat points add. Linked percentages apply once to matching contributions.'),
 ('range_m','Range','meters','Offensive ability','An attack contributes and spends essence only within this distance. Other effects grant no attack range.'),
 ('capacity_bonus','Focus bonus','control points','One active Wisdom-path Gu','Must fit within base capacity. Its own load still counts. Lost on deactivation, starvation or loss of upkeep.'),
 ('load','Control load','points','Ability profile','Count once while active. No load for a worm used only outside combat.'),
 ('cost','Activation cost','base sea points','Catalogue use.essence','At the Gu rank’s initial stage use base cost. Divide by 2 for each minor advance and 3 for each major advance.'),
 ('maintenance','Maintenance','base points/round','Sustained ability','Same discounts as activation. Paid each round including the first. Zero stays zero.'),
 ('refinement','Refinement','0–100%','Refining and interrupted progress','Only a fully refined worm is usable. Ownership alone grants nothing.'),
 ('practice','Practice','0–100','Repeated practice','Records familiarity. Reserved for future proficiency rules, no automatic bonus.'),
 ('uses','Uses','count','Successful activations','History only. Never stacks with practice.'),
 ('next_feed','Feeding deadline','game seconds','Last feeding and feeding interval','Feed same-path Common material at the required rank or split higher ranks. At the deadline the Gu becomes unavailable.'),
 ('missed_since','Hunger','timestamp or empty','Missed feeding','Disables activation. Existing feeding grace and starvation rules still apply.'),
 ('name','Name','text','Catalogue','Display only. The stable definition ID controls lookups.'),
 ('feed','Food','material units','Feeding amount, rank and path','Only Common materials feed Gu. Each rank above the requirement provides five times as many portions.'),
 ('interval_hours','Feeding interval','hours','Catalogue feeding rules','Sets the next deadline after a successful feeding.'),
 ('grace_hours','Starvation grace','hours','Catalogue feeding rules','Time after a missed feeding before starvation may kill the worm. Does not extend combat readiness.'),
 ('last_fed','Last feeding','game seconds','Owned copy','Records the last successful feeding.'),
 ('last_refined','Last refinement','game seconds','Owned copy','Used to calculate decay of unfinished refinement.'),
 ('refinement_terms','Refinement terms','points and hours','Catalogue refinement rules','Essence per attempt, progress gained and hourly decay of unfinished work.'),
 ('upgrade','Upgrade terms','resources','Catalogue upgrade rules','Next rank material, stones, time, essence and chance. A copy cannot exceed Rank 5.'),
 ('price','Base price','stones','Catalogue market rules','Starting value before local pricing. Never used in combat calculations.'),
 ('vital','Vital binding','yes/no','Master vital UID','Loss causes aperture backlash. No implicit stat bonus.'),
])
from cultivation import realm
CAPACITY = tuple(tuple(realm(r*4+s+1).control for s in range(4)) for r in range(5))
LIMITS = MappingProxyType(dict(attack=(0,None), defense=(0,None), accuracy=(0,150),
                              evasion=(0,90), tempo=(.25,3), speed=(0,40),
                              detection=(0,None), concealment=(0,None)))
BASE = MappingProxyType(dict(attack=20, defense=0, accuracy=85, evasion=5,
                             tempo=1, speed=4, detection=0, concealment=0))


@dataclass(frozen=True)
class Profile:
    role: str
    activation: str
    load: int
    range_m: int = 0
    maintenance: float = 0
    modifiers: tuple = ()
    linked_pct: float = 0
    capacity_bonus: int = 0

    def __post_init__(self):
        if type(self.capacity_bonus) is not int or self.capacity_bonus<0 or (self.role=='Focus')!=bool(self.capacity_bonus):
            raise ValueError('Invalid capacity modifier')
        if (self.role,self.activation) not in {('Focus','maintain'),('Healing','outside'),('Reconnaissance','maintain'),('Concealment','maintain'),('Attack','strike'),('Defense','maintain'),
                ('Movement','maintain'),('Enhancement','linked'),('Training','outside'),
                ('Cultivation','outside')}:
            raise ValueError(self.role)
        if type(self.load) is not int or (self.activation!='outside' and self.load==0):
            raise ValueError('Invalid load')
        if any(not isfinite(x) or x<0 for x in (self.load,self.range_m,self.maintenance,self.linked_pct)):
            raise ValueError('Invalid cost or magnitude')
        if any(k not in LIMITS or not isfinite(n) for k,n in self.modifiers):
            raise ValueError('Unknown or invalid stat')
        if bool(self.range_m)!=(self.activation=='strike') or bool(self.linked_pct)!=(self.activation=='linked'):
            raise ValueError('Incompatible activation')
        if self.maintenance and self.activation!='maintain':
            raise ValueError('Only maintained effects have upkeep')
        if self.activation=='outside' and (self.load or self.modifiers):
            raise ValueError('Outside actions cannot boost a loadout')


# Styles are explicit for named Gu. Regional strains inherit one style per
# habitat, with rarity and rank supplied by the existing market catalogue.
STYLES = {
    'moon': 'moonlight',
    'jade': 'jade_skin white_jade',
    'focus': 'clear_thought parallel_thought thought_palace',
    'train': 'black_boar white_boar',
    'convert': 'liquor_worm four_flavours',
    'heal': 'healing_leaf',
    'sense': 'trace_thought distant_insight listening_grass night_eye quiet_soul big_soul_worm',
    'hide': 'deepwater_veil chimney_smoke dusk_veil midnight_mantle silent_bell_mantle',
    'step': 'flowing_step cloud_step blood_steps shade_step',
    'sprint': 'clear_wind_wheel windstride flash_step arm_bone_wings',
    'skin': 'bronze_skin bark_skin ash_coat beast_skin static_coat snow_coat rice_husk_armor bitter_skin',
    'wall': 'steel_carapace ironwood_bark ancient_bark carapace clay_armor shale_shield granite_armor frozen_shell glacier_armor stone_bear_hide stone_root mountain_stance mountain_heart crystal_sugar_armor',
    'ward': 'mind_screen still_mind accumulating_ash iron_scale ripple_shield waterfall_mantle cinder_shell thunder_shell lightning_mantle black_mane spirit_veil soul_mantle body_spirit clot_shell red_marrow blood_scale toxin_shell poison_mantle humming_veil chiming_shell blackscale_shell honeycomb_shell',
    'guard': 'breeze_mantle whirling_shield tempest_mantle dawn_veil gleaming_shield solar_mantle',
    'needle': 'iron_needle sand_needle spark_needle frost_needle wraith_needle blood_needle venom_needle shadow_needle light_needle',
    'dart': 'water_dart ember_shot gale_dart pepper_dart bamboo_spike echo_dart',
    'blade': 'copper_blade golden_edge ringing_blade nine_edge wind_cutter storm_blade hurricane_blade sleet_blade crescent_blade broadsword_light gloom_blade eclipsing_blade',
    'lance': 'scorching_spear silver_spear golden_lance forest_spear river_lance burning_lance gale_spear lightning_spear thunderbolt_lance ice_spear bone_spear spiral_bone_spear spectral_spear blood_lance viper_lance radiant_spear blinding_lance shadow_lance',
    'close': 'brute_force_longhorn_beetle bear_claw bone_spike stone_hammer boulder_fist chainsaw_golden_centipede scorpion_king_sting',
    'bite': 'crimson_fang crag_fang flame_fang thunder_fang ice_fang ghost_claw phantom_fang snake_fang rotting_fang night_fang abyss_fang',
    'bind': 'thorn_vine root_grip creeping_bramble coiling_root spiral_current numbing_breath',
    'blast': 'thousand_thorns torrent_jet crushing_tide gravel_shot charred_thunder_potato blue_bird_ice_coffin shrill_cry thunderous_roar shattering_note scalding_oil burning_pepper',
    'charge': 'flood_dragon_fang crimson_fire_serpent landslide_horn cyclone_fang storm_dragon_fang blizzard_fang hundred_soul_fang bladewing_blood_bat',
    'stealth': 'steel_thorn jade_thorn soul_thorn bleeding_thorn corrosive_thorn fermented_thorn bitter_seed',
    'pulse': 'thought_ripple intent_wave resonance_spike sonic_fang sunbeam_fang blood_moon searing_spice venom_vein plague_heart verdant_crown',
    'link': 'little_light dawn_pulse daybreak_heart blazing_heart furnace_breath inferno_heart river_heart storm_pulse thunder_heart chill_breath frost_vein winter_heart ox_tendon tiger_sinew all_out_effort ancestral_echo blood_pulse scarlet_heart rhythm_pulse battle_drum war_chorus night_pulse nightshade_heart warm_broth rich_brew feast_heart'
}
NAMED = {i:k for k,group in STYLES.items() for i in group.split()}
REGIONAL = dict(metal='lance', wood='bind', water='dart', fire='blast',
    earth='close', wind='blade', lightning='charge', ice_and_snow='needle',
    strength='close', soul='stealth', blood='bite', poison='stealth',
    sound='pulse', light='moon', dark='bite', food='dart', wisdom='pulse')

# Control cost, effective meters, accuracy change, tempo change, side effect.
ATTACKS = {
 'moon':(8,10,0,0,()), 'needle':(6,14,9,-.15,()),
 'dart':(6,9,0,.15,()), 'blade':(7,5,4,.2,()),
 'lance':(9,18,6,-.25,(('speed',-1),)),
 'close':(5,1,6,.25,()), 'bite':(6,2,0,.15,(('evasion',7),)),
 'bind':(8,6,12,-.1,(('defense',10),)),
 'blast':(10,12,-10,-.1,(('concealment',-10),)),
 'charge':(9,4,-5,.1,(('speed',2),)),
 'stealth':(7,7,3,0,(('concealment',12),)),
 'pulse':(8,11,-4,0,(('detection',8),))
}
OUTSIDE = {'train':'Training','convert':'Cultivation','heal':'Healing'}


def affinity(ident):
    spec=catalogue()['definitions'][ident]
    return spec.get('affinity','Wisdom path' if NAMED.get(ident)=='focus' else spec['path'])


def profile(ident, rank=None):
    spec = catalogue()['definitions'][ident]
    rank = spec['rank'] if rank is None else rank
    if type(rank) is not int or not spec['rank']<=rank<=5:
        raise ValueError('Invalid Gu rank')
    style = (REGIONAL[spec['path'].removesuffix(' path').replace(' ','_').lower()]
             if ident.startswith('local_') else spec.get('pattern') or NAMED[ident])
    if style in OUTSIDE:
        return Profile(OUTSIDE[style],'outside',0)
    if style=='focus':
        return Profile('Focus','maintain',3,maintenance=1,
                       capacity_bonus=(10,16,24,32,40)[rank-1])
    if style=='link':
        return Profile('Enhancement','linked',4,linked_pct=round(100*(spec['use']['power']-1),6))
    if style in ('step','sprint','sense','hide'):
        role,mods = {
            'step':('Movement',(('speed',2*rank),('evasion',4*rank))),
            'sprint':('Movement',(('speed',4*rank),('accuracy',-5))),
            'sense':('Reconnaissance',(('detection',15*rank),('accuracy',5))),
            'hide':('Concealment',(('concealment',15*rank),('speed',-1))),
        }[style]
        return Profile(role,'maintain',6,maintenance=2,modifiers=mods)
    power = spec['use']['power']*4**(rank-spec['rank'])
    if style in ATTACKS:
        load,reach,accuracy,tempo,extra = ATTACKS[style]
        mods = [('attack',power)]
        if accuracy: mods.append(('accuracy',accuracy))
        if tempo: mods.append(('tempo',tempo))
        return Profile('Attack','strike',load,reach,modifiers=tuple(mods)+extra)
    load,upkeep,extra = {
        'jade':(7,2,()), 'skin':(5,1,()), 'wall':(8,3,(('speed',-2),('evasion',-5))),
        'guard':(7,3,(('evasion',7),)), 'ward':(6,2,(('detection',4),))
    }[style]
    return Profile('Defense','maintain',load,maintenance=upkeep,modifiers=(('defense',power),)+extra)


def describe(ident,rank=None):
    p = profile(ident,rank)
    if p.activation=='outside':
        return {'Training':'Train permanently · +5 body development, maximum 100',
                'Cultivation':'Refine ordinary essence into next-stage essence · same rank, below peak',
                'Healing':'Restore 20 health outside battle'}[p.role]
    lines = [p.role, f'{p.load} control', p.activation]
    if p.capacity_bonus:
        lines.append(f'+{p.capacity_bonus} capacity · one Focus only')
    if p.maintenance: lines.append(f'{p.maintenance:g} base upkeep/round')
    if p.range_m: lines.append(f'{p.range_m} m')
    if p.linked_pct: lines.append(f'+{p.linked_pct:g}% matching {affinity(ident)} attacks')
    lines.extend(f'{n:+g} {MASTER[k].label}' for k,n in p.modifiers)
    return ' · '.join(lines)



def clamp(key,value):
    lo,hi = LIMITS[key]
    return max(lo,value if hi is None else min(hi,value))


def contact(you,enemy):
    seen = you['detection']>=enemy['concealment']
    exposed = enemy['detection']>=you['concealment']
    return {(False,False):'hidden',(True,True):'normal',
            (True,False):'ambush',(False,True):'surprised'}[seen,exposed]


def matchup(stats,target):
    attack = stats['attack']
    covered = min(attack,target['defense'])
    hit = min(95,max(5,stats['accuracy']-target['evasion'])) if attack else 0
    return dict(hit=hit,damage=floor((covered+4*(attack-covered))/10))


def round_terms(report,progress,opening,bonus=0):
    """Charge maintained effects once per round and attacks only on a strike."""
    progress+=report['stats']['tempo']
    count=int(progress)+bonus
    cost=report['upkeep']+count*report['strike']
    if opening:cost+=report['stats']['upfront']
    return count,progress-int(progress),cost


def full_rounds(energy,upfront,upkeep,strike,tempo):
    # Monotonic cost, even when some rounds have no strike.
    available = energy-upfront
    if available < -1e-9:
        return 0
    if not upkeep and not strike:
        return None
    if tempo<=0:
        raise ValueError('Invalid tempo')
    lo,hi = 0,1+floor((max(0,available)+strike+1e-9)/(upkeep+strike*tempo))
    while lo+1<hi:
        mid = (lo+hi)//2
        if upkeep*mid+strike*floor(tempo*mid)<=available+1e-9:
            lo = mid
        else:
            hi = mid
    return lo


def preview(game, uids=(), *, distance=1, conditions=(), target=None):
    """Explicit proposed active group of owned UIDs. Never equips, spends or ticks.

    Conditions are (source, stat, signed flat amount) triples from terrain,
    wounds or temporary effects. Target is another preview's stats mapping.
    """
    from field_combat import health
    from aperture import recovery
    rank,stage = rank_of(game.rea),stage_of(game.rea)
    if not 1<=rank<=5 or not isfinite(distance) or distance<0:
        raise ValueError('Invalid mortal rank or distance')
    gu = game.gu
    state = gu.state
    awake = game.aperture['awakened']
    stats = dict(rank=rank,stage=stage+1,aptitude=aptitude(game),awakened=awake,
                 progress=game.cue,strength=state['strength'],health=health(game),
                 essence=game.aperture['essence'],enriched=state['enriched'],
                 strain_until=state['strain_until'],capacity=CAPACITY[rank-1][stage] if awake else 0,
                 recovery=recovery(game) if awake else 0,energy=gu.energy(),load=0,reach=1)
    choices = {}
    for uid in uids:
        if uid not in state['worms'] or not gu.usable(uid):
            raise ValueError(f'Unavailable Gu {uid}')
        worm = state['worms'][uid]
        ident = worm['definition']
        if ident in choices:
            raise ValueError('Duplicate Gu definition')
        p = profile(ident,worm['rank'])
        if p.activation=='outside':
            raise ValueError(f'{ident} requires an outside action')
        spec = gu.spec(uid)
        choices[ident] = (p,spec)
        stats['load'] += p.load
        stats['reach'] = max(stats['reach'],p.range_m)
    base_capacity = stats['capacity']
    focus = [p for p,spec in choices.values() if p.capacity_bonus]
    if len(focus)>1:
        raise ValueError('Only one Wisdom focus can be active')
    if focus:
        if focus[0].load>base_capacity:
            raise ValueError('Insufficient base control to start focus')
        stats['capacity'] += focus[0].capacity_bonus
    if stats['load']>stats['capacity']:
        raise ValueError('Mental capacity exceeded')
    sources = {k:[('Base',v)] for k,v in BASE.items()}
    sources['attack'].append(('Body development',stats['strength']*.5))
    if distance>1:
        sources['attack'] = []
    attacks = {i:affinity(i) for i,(p,s) in choices.items()
               if p.activation=='strike' and p.range_m>=distance}
    upfront = strike = upkeep = 0
    inactive = []
    for ident,(p,spec) in sorted(choices.items()):
        cost = gu.essence_cost(spec)
        if p.activation=='maintain':
            upfront += cost
            if p.maintenance:
                upkeep += gu.essence_cost(spec,p.maintenance)
        elif p.activation=='strike':
            if ident not in attacks:
                inactive.append(ident)
                continue
            strike += cost
        elif p.activation=='linked':
            if affinity(ident) not in attacks.values():
                inactive.append(ident)
                continue
            strike += cost
            for other,path in attacks.items():
                if path==affinity(ident):
                    base = dict(choices[other][0].modifiers)['attack']
                    sources['attack'].append((ident+' + '+other,base*p.linked_pct/100))
        for key,value in p.modifiers:
            sources[key].append((ident,value))
    for label,key,value in conditions:
        if key not in LIMITS or not isfinite(value):
            raise ValueError(f'Invalid modifier {key}')
        if key!='attack' or distance<=1 or attacks:
            sources[key].append((label,value))
    for key,parts in sources.items():
        raw = sum(value for _,value in parts)
        stats[key] = clamp(key,raw)
        if stats[key]!=raw:
            parts.append(('Limit',stats[key]-raw))
    stats.update(upfront=upfront,per_round=upkeep+strike*stats['tempo'],
                 endurance=full_rounds(stats['energy'],upfront,upkeep,strike,stats['tempo']),
                 hit=None,damage=None)
    if target is not None:
        stats.update(matchup(stats,target))
    return dict(stats=stats,base_capacity=base_capacity,sources=sources,inactive=inactive,upkeep=upkeep,strike=strike,
                can_start=stats['energy']+1e-9>=upfront)

