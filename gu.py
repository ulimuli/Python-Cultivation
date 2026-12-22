"""Living Gu consume ranked path materials from the shared economy inventory."""
import copy
import math
import random

from gu_catalogue import catalogue
from economy import DAY, resource
from cultivation import aptitude, rank_of, stage_of
from clans import clan_key, ensure_clans, buy_multiplier
from naming import stable_number
from player_schedule import action_time
from monthly_prices import gu_price


def initial(now=0, school=False):
    return dict(version=4,last_time=int(now),next_id=0,worms={},vital=None,vital_chosen=False,
                auto_feed=True,auto_buy=True,higher_food=True,portions={},markets={},enriched=0.0,enriched_level=None,
                strength=0,strain_until=0,attempts=0,history=[],loadout=dict(attack=None,defense=None,support=None),
                school=dict(required=school,claimed=False,refined=False,fed=False,used=False,
                            next_allowance=int(now)+7*DAY,allowance_paid=0,starter_food={},choices={}))


class GuNetwork:
    def __init__(self, game):
        self.game = game
        self.data = catalogue()
        self.state = initial()

    @property
    def now(self):
        return int(action_time(self.game))

    def log(self, message):
        self.state['history'].append(dict(time=self.now,text=message))
        self.state['history'] = self.state['history'][-20:]

    def begin_school(self):
        markets = self.state['markets']
        self.state = initial(self.now,True)
        self.state['markets'] = markets
        tribe = self.game.loc_sys.active_tribe()
        if tribe:
            self.prepare_academy(clan_key(self.game.cur_loc,tribe['name']), tribe)
            reserved = self.state['school']['starter_food']
            for ident in self.state['school']['choices']:
                definition = self.data['worms'][ident]
                material = self.food_resource(definition)
                stock = tribe['market'].goods.get(material['item'])
                if material['item'] not in reserved and stock and stock['amount']:
                    count = min(14,stock['amount'])
                    stock['amount'] -= count; reserved[material['item']] = count

    def prepare_academy(self, key, tribe):
        """Eight local choices and two random inventory choices when stock allows."""
        from market_gu import local_source
        record = self.shop(key, tribe)
        available = {i:n for i,n in record['stock'].items() if n and self.data['worms'][i]['rank'] == 1
                     and record['hungry_since'][i] is None}
        if self.state['school']['required']:
            from stat_registry import profile
            available = {i:n for i,n in available.items() if profile(i).role in ('Attack','Defense')}
        rng = random.Random(stable_number(f'{key}:academy:{self.now}'))
        chosen = {}
        size = min(10, sum(available.values())); native_quota = math.ceil(size*.8)
        def draw(local, count):
            for _ in range(count):
                ids = [i for i,n in available.items() if n and (not local or local_source(tribe['market'], self.data['worms'][i]))]
                if not ids: break
                total = sum(available[i] for i in ids); roll = rng.randrange(total)
                for ident in ids:
                    roll -= available[ident]
                    if roll < 0: break
                available[ident] -= 1; chosen[ident] = chosen.get(ident, 0)+1
        draw(True, native_quota)
        draw(False, size-sum(chosen.values()))
        self.state['school']['choices'] = chosen
        return chosen

    def here(self):
        loc = self.game.loc_sys
        if loc.ttt or loc.place_coord != self.game.cur_loc or self.game.current_map.player_pos != self.game.cur_loc:
            return None
        tribe = loc.active_tribe()
        return (clan_key(self.game.cur_loc,tribe['name']),tribe) if tribe else None

    def shop(self, key, tribe):
        from market_gu import ensure
        return ensure(self, key, tribe, self.now//DAY)

    def acquire(self, definition, refined=False):
        uid = str(self.state['next_id']); self.state['next_id'] += 1
        worm = dict(definition=definition,rank=self.data['definitions'][definition]['rank'],
                    refinement=100.0 if refined else 0.0,
                    last_refined=self.now,last_fed=self.now,missed_since=None,
                    next_feed=self.now+int(self.data['definitions'][definition]['feeding']['interval_hours']*3600),
                    uses=0,practice=0)
        self.state['worms'][uid] = worm
        return uid

    def pattern_quote(self,ident,rank):
        spec=self.data['patterns'][ident]
        price=spec['market']['price']*5**(rank-1)
        material=resource(spec['path'],rank,spec['rarity'])
        here=self.here()
        reason=''
        if not self.game.aperture['awakened'] or rank>rank_of(self.game.rea):
            reason=f'Reach Rank {rank} first.'
        elif not here or self.game.loc_sys.cur_plc!='Clan Academy':
            reason='Visit the Clan Academy to commission this Gu.'
        elif len(self.state['worms'])>=10000:
            reason='Your Gu ledger is full.'
        elif self.game.loc_sys.primeval_stones<price:
            reason=f'You need {price:,} stones.'
        elif self.resource_count(material)<1:
            reason='Bring one unit of '+material['item']+'.'
        return price,material,reason

    def commission(self, ident, rank):
        """One matched material and the standard base price. No market stock is created."""
        spec=self.data['patterns'].get(ident)
        if not spec or type(rank)!=int or not 1<=rank<=5:return 'Choose a mortal rank and a pattern.'
        price,material,reason=self.pattern_quote(ident,rank)
        if reason:return reason
        here=self.here()
        if not self.consume_resource(material,1):return 'Bring one unit of '+material['item']+'.'
        self.game.loc_sys.primeval_stones-=price
        here[1]['market'].primeval_stones+=price
        uid=self.acquire(ident)
        self.state['worms'][uid]['rank']=rank
        self.state['worms'][uid]['next_feed']=self.now+self.spec(uid)['feeding']['interval_hours']*3600
        message=f"Received Rank {rank} {spec['name']}. Feed and refine it before use."
        self.log(message)
        self.game.refresh_stats()
        return message

    def buy(self, definition, free=False):
        if not self.game.aperture['awakened']: return 'Awaken your aperture first.'
        if rank_of(self.game.rea) > 5: return 'Immortal apertures require a separate Gu and essence system.'
        here = self.here()
        if here is None or self.game.loc_sys.cur_plc not in ('Clan Academy','Market Place','Caravan Hall'):
            return 'Visit the Clan Academy, marketplace or Caravan Hall to obtain Gu.'
        key,tribe = here; spec = self.data['worms'].get(definition)
        if spec is None: return 'Select a Gu definition.'
        if spec['rank'] > rank_of(self.game.rea): return 'This Gu needs a higher-rank aperture.'
        if len(self.state['worms']) >= 10000: return 'The current save supports at most 10,000 personal Gu.'
        if free:
            school = self.state['school']
            if self.game.academy['status'] != 'Student' or self.game.academy['home'] != key or self.game.loc_sys.cur_plc != 'Clan Academy':
                return 'The introductory Gu grant is issued at your home academy.'
            if school['claimed']: return 'Your one free academy Gu has already been issued.'
            if not school['choices']: self.prepare_academy(key, tribe)
            if definition not in school['choices']: return 'Choose a Rank 1 Gu from this academy selection.'
            if tribe['market'].population.officeholder('Academy elder') is None: return 'The academy elder office is vacant.'
            cost = 0
        else: cost = math.ceil(gu_price(tribe['market'],definition,spec)*buy_multiplier(self.game,key))
        stock = self.shop(key,tribe)
        if stock['stock'][definition] < 1: return 'This clan has no specimen for sale. Try local discovery missions or a caravan.'
        if stock['hungry_since'][definition] is not None: return 'This specimen is hungry. The Gu room must feed it before sale.'
        starter_name = self.food_resource(spec)['item']
        reserved_food = free and self.state['school']['starter_food'].get(starter_name,0) > 0
        starter_food = tribe['market'].goods.get(starter_name) if free and not reserved_food else None
        if self.game.loc_sys.primeval_stones < cost: return f'This Gu costs {cost} primeval stones.'
        stock['stock'][definition] -= 1
        self.game.loc_sys.primeval_stones -= cost; tribe['market'].primeval_stones += cost
        uid = self.acquire(definition)
        if free:
            self.state['school']['claimed'] = True
            self.state['school']['choices'] = {}
            if reserved_food or starter_food and starter_food['amount']:
                if reserved_food:
                    count = self.state['school']['starter_food'].pop(starter_name)
                else:
                    count = min(14,starter_food['amount']); starter_food['amount'] -= count
                material = self.food_resource(spec)
                owned = next((i for i in self.game.user_items if i['item'] == starter_name),None)
                if owned is None:
                    owned = dict(material,amount=0); self.game.user_items.append(owned)
                owned['amount'] += count
            for name,count in self.state['school']['starter_food'].items():
                tribe['market'].goods[name]['amount'] = min(tribe['market'].capacity,tribe['market'].goods[name]['amount']+count)
            self.state['school']['starter_food'] = {}
        self.log(f"Obtained {spec['name']} #{uid}; its will must still be refined.")
        self.game.refresh_stats()
        return f"Obtained {spec['name']} #{uid}. Refine its will before use; feeding starts immediately."

    def spec(self, uid):
        worm = self.state['worms'][uid]
        definition = self.data['definitions'][worm['definition']]
        from gu_food import diet
        result = dict(definition,rank=worm['rank'],feeding=diet(definition,worm['rank']))
        power = definition['use']['power']
        if definition['use']['kind'] == 'buff': power *= 4**(worm['rank']-definition['rank'])
        result['use'] = dict(definition['use'], power=power)
        return result

    def food_resource(self, spec):
        return resource(spec['path'],spec['rank'])

    def resource_count(self, material):
        return sum(item['amount'] for item in self.game.user_items if item['item'] == material['item'])

    def consume_resource(self, material, amount):
        if self.resource_count(material) < amount: return False
        for item in self.game.user_items:
            if item['item'] != material['item']:
                continue
            count = min(amount,item['amount'])
            item['amount'] -= count; amount -= count
            if not amount:
                break
        return True

    def buy_resource(self, name, units=1):
        here = self.here()
        if here is None: return 'Buy path materials after arriving at a village clan.'
        key,tribe = here
        coins,count,total,message = tribe['market'].trade(self.game.user_items,self.game.loc_sys.primeval_stones,
                                                         name,units,True,buy_multiplier(self.game,key))
        self.game.loc_sys.primeval_stones = coins
        return message

    def feed(self, uid, auto=False, trading=True):
        worm = self.state['worms'].get(uid)
        if worm is None: return 'Select a living Gu.'
        spec = self.spec(uid); meal = spec['feeding']
        interval = int(meal['interval_hours']*3600)
        if self.now >= worm['next_feed']+int(meal['grace_hours']*3600):
            return 'This Gu has already passed its starvation deadline.'
        teaching_meal = (self.game.academy.get('journey') and not auto
                         and self.game.academy['status'] == 'Student'
                         and self.game.loc_sys.cur_plc == 'Clan Academy'
                         and not self.state['school']['fed'] and worm['refinement'] >= 100)
        if not auto and not teaching_meal and self.now < worm['next_feed']-interval//4 and worm['missed_since'] is None:
            return 'This Gu is still full. Feeding early cannot bank years of meals.'
        material = self.food_resource(spec)
        from gu_food import feed_inventory
        missing=feed_inventory(self,material,meal['amount'])
        if missing and auto and self.state['auto_buy'] and trading:
            for rank in range(spec['rank'],6 if self.state['higher_food'] else spec['rank']+1):
                ratio=5**(rank-spec['rank'])
                name=resource(spec['path'],rank)['item']
                units=(missing+ratio-1)//ratio
                if self.state.get('reserve'):
                    from supply_orders import buy
                    buy(self,name,units)
                else:self.buy_resource(name,units)
                missing=feed_inventory(self,material,meal['amount'])
                if not missing:break
        if missing:
            return f"Needs {missing} unit(s) of {material['item']} from your inventory."
        worm.update(last_fed=self.now,next_feed=self.now+interval,missed_since=None)
        self.state['school']['fed'] = True
        return 'Fed the Gu with matching path materials.'

    def healthy(self, uid):
        worm = self.state['worms'].get(uid)
        return bool(worm and worm['refinement'] >= 100 and worm['missed_since'] is None and worm['next_feed'] > self.now)

    def usable(self, uid):
        return bool(self.healthy(uid) and self.state['worms'][uid]['rank'] <= rank_of(self.game.rea)
                    and rank_of(self.game.rea) <= 5 and self.game.aperture['awakened'] and self.now >= self.state['strain_until'])

    def essence_cost(self, spec, base=None):
        base = spec['use']['essence'] if base is None else base
        from cultivation import activation_cost
        return activation_cost(self.game.rea,spec['rank'],base)

    def energy(self):
        from aperture import residual_energy
        return residual_energy(self.game)+self.game.aperture['essence']+2*self.state['enriched']

    def spend(self, amount):
        if self.energy()+1e-9 < amount: return False
        from aperture import drain_reserves
        if amount < 0: return False
        amount = drain_reserves(self.game,amount)
        high = min(self.state['enriched'],amount/2)
        self.state['enriched'] -= high; amount -= high*2
        self.game.aperture['essence'] = max(0,self.game.aperture['essence']-amount)
        if self.state['enriched'] < 1e-9:
            self.state['enriched'] = 0.0; self.state['enriched_level'] = None
        return True

    def refine(self, uid):
        from clan_offices import occupied_time
        worm = self.state['worms'].get(uid)
        if worm is None: return 'Select an unrefined Gu.'
        spec = self.spec(uid)
        if not self.game.aperture['awakened'] or self.game.loc_sys.ttt: return 'Awaken and finish traveling before refinement.'
        if rank_of(self.game.rea) > 5: return 'Immortal apertures require a separate refinement system.'
        if spec['rank'] > rank_of(self.game.rea): return 'Your aperture is too low-ranked for this refinement.'
        if self.now < self.state['strain_until']: return 'Recover from aperture backlash before refining.'
        if worm['missed_since'] is not None: return 'Feed this hungry Gu before refinement.'
        if worm['refinement'] >= 100: return 'Its will is already yours.'
        terms = spec['refinement']; cost = self.essence_cost(spec,terms['essence'])
        if not self.spend(cost): return f'Refinement needs {cost:.4g} points of usable essence. Rest or absorb a stone.'
        decay = max(0,self.now-worm['last_refined'])/3600*terms['decay_per_hour']
        progress = min(100,max(0,worm['refinement']-decay)+terms['progress']*(1+.15*stage_of(self.game.rea)))
        occupied_time(self.game,3600)
        if uid not in self.state['worms']: return 'The Gu starved during refinement. Secure its food before trying again.'
        worm.update(refinement=progress,last_refined=self.now)
        if progress >= 100:
            self.state['school']['refined'] = True
            if not self.state['vital_chosen']:
                self.state['vital'] = uid; self.state['vital_chosen'] = True
            role = spec['slot']
            if self.state['loadout'][role] is None: self.equip(uid,automatic=True)
            self.log(f"Refined {spec['name']} #{uid}"+(' as vital Gu.' if self.state['vital'] == uid else '.'))
        self.game.refresh_stats()
        return f"Refinement: {progress:.1f}/100. "+('Will subdued; the first refined Gu binds as your vital Gu.' if progress >= 100 else 'Interrupted refinement allows some of the old will to return.')

    def use(self, uid):
        from stat_registry import profile, describe
        if not self.usable(uid):
            return 'Use requires a refined, fed Gu of your rank or lower, and no aperture backlash.'
        worm = self.state['worms'][uid]
        spec = self.spec(uid)
        p = profile(spec['id'],spec['rank'])
        cost = self.essence_cost(spec)
        if p.role=='Training' and self.state['strength']>=100:
            return 'Body development has reached 100.'
        if p.role=='Cultivation':
            if stage_of(self.game.rea)==3 or rank_of(self.game.rea)!=spec['rank']:
                return 'Essence refinement requires a matching rank below peak stage.'
            if self.game.aperture['essence']+1e-9<cost:
                return 'Recover ordinary essence first.'
            # Distill ordinary essence only. The other half pays for conversion.
            self.game.aperture['essence'] = max(0,self.game.aperture['essence']-cost)
            self.state['enriched'] += cost/2
            self.state['enriched_level'] = self.game.rea+1
            effect = f'Refined {cost/2:g} points of next-stage essence.'
        else:
            if p.role=='Healing':
                import field_combat as field
                record = field.state(self.game) or getattr(self.game,'wild',None)
                if not record or field.active(self.game) or not 0<field.health(self.game)<100:
                    return 'Healing requires a living, wounded character outside battle.'
            if not self.spend(cost):
                return f'Activation needs {cost:.4g} points of usable essence.'
            if p.role=='Training':
                self.state['strength'] = min(100,self.state['strength']+5)
                effect = f"Permanent body development {self.state['strength']:g}/100."
            elif p.role=='Healing':
                record.update(hp=min(100,field.health(self.game)+20),hp_at=field.now(self.game))
                effect = f"Health {record['hp']}/100."
            else:
                effect = describe(spec['id'],spec['rank'])
        worm['practice'] = min(100,worm['practice']+5)
        worm['uses'] += 1
        self.state['school']['used'] = True
        self.game.refresh_stats()
        return f"Practiced {spec['name']} using {cost:g} essence. {effect}"

    def selected(self):
        return [uid for uid in self.state['loadout'].values() if uid is not None]

    def ready_group(self):
        """Suppress unavailable Gu, then suspend newest selections if Focus is lost."""
        from stat_registry import CAPACITY, profile
        if not self.game.aperture['awakened'] or not 1<=rank_of(self.game.rea)<=5:
            return []
        limit = CAPACITY[rank_of(self.game.rea)-1][stage_of(self.game.rea)]
        ready = []
        for uid in self.selected():
            if not self.usable(uid):
                continue
            w = self.state['worms'][uid]
            p = profile(w['definition'],w['rank'])
            if p.activation!='outside':
                ready.append((uid,p))
        focus = next(((uid,p) for uid,p in ready if p.capacity_bonus and p.load<=limit),None)
        if focus:
            limit += focus[1].capacity_bonus-focus[1].load
        result = [focus[0]] if focus else []
        for uid,p in ready:
            if not p.capacity_bonus and p.load<=limit:
                result.append(uid)
                limit -= p.load
        return result

    def unequip(self,uid):
        for slot,current in list(self.state['loadout'].items()):
            if uid==current:
                if slot.startswith('extra:'):
                    del self.state['loadout'][slot]
                else:
                    self.state['loadout'][slot] = None

    def equip(self,uid,*,automatic=False):
        from stat_registry import preview,profile
        if not self.usable(uid):
            return 'Only a fed, refined Gu can be readied.'
        spec = self.spec(uid)
        if profile(spec['id'],spec['rank']).activation=='outside':
            return 'Use this Gu outside combat.'
        if uid in self.selected():
            return 'Already readied.'
        current = self.selected()
        if any(self.state['worms'][i]['definition']==spec['id'] for i in current):
            return 'A copy of this Gu is already readied.'
        try:
            preview(self.game,current+[uid])
        except ValueError as exc:
            return str(exc)+'. Remove another selection first.'
        slot = spec['slot']
        if self.state['loadout'][slot] is not None:
            slot = 'extra:'+uid
        self.state['loadout'].pop(slot,None)
        self.state['loadout'][slot] = uid
        if not automatic:
            self.game.refresh_stats()
        return f"Readied {spec['name']}."

    def body_power(self):
        return 20+self.state['strength']*.5

    def estimate_power(self):
        from stat_registry import preview
        if not self.selected():
            return int(self.body_power())
        group = self.ready_group()
        if not group:
            return int(self.body_power())
        s = preview(self.game,group)['stats']
        return int(s['attack'])

    def readiness(self, distance=1):
        from stat_registry import preview
        group=self.ready_group()
        report=preview(self.game,group,distance=distance)
        stats=report['stats']
        cost=stats['upfront']+report['upkeep']+report['strike']
        gap=max(0,cost-stats['energy'])
        if len(group)!=len(self.selected()):
            message='Paused Gu · check food and control'
        elif gap>1e-8:
            message=f'Need {gap:.4g} more essence · cost {cost:.4g}'
        elif not group:
            message='No combat Gu equipped'
        elif report['inactive']:
            message='Check range and linked Gu'
        else:
            message=f'Ready · opening cost {cost:.4g} essence'
        return report,cost,message

    def activate_combat(self, required=False):
        from stat_registry import preview
        chosen = self.ready_group()
        if required and not chosen:
            return False,'Ready a combat Gu before this field assignment.',0
        if len(chosen)!=len(self.selected()):
            return False,'A readied Gu is hungry or over capacity. Feed it or remove paused Gu in Inventory.',0
        report,cost,message = self.readiness()
        if not self.spend(cost):
            return False,'Recover essence. '+message,0
        for uid in chosen:
            if self.state['worms'][uid]['definition'] not in report['inactive']:
                self.state['worms'][uid]['uses'] += 1
        if chosen: self.state['school']['used'] = True
        return True,f"Combat Gu consumed {cost:.4g} essence.",self.estimate_power()


    def sell(self, uid):
        if uid == self.state['vital']: return 'Your vital Gu is bound to your aperture and cannot be sold.'
        worm = self.state['worms'].get(uid); here = self.here()
        if worm is None or here is None: return 'Select a living Gu after arriving at a clan.'
        if self.game.academy['status'] == 'Student': return 'Keep your Gu for academy practice; trading it away is available after graduation.'
        if worm['missed_since'] is not None: return 'The merchant refuses a starving specimen.'
        if worm['definition'] in self.data['patterns']:return 'Academy patterns cannot be resold.'
        key,tribe = here; spec = self.data['definitions'][worm['definition']]; stock = self.shop(key,tribe)
        market = tribe['market']
        if (self.game.loc_sys.caravans.world_active and not getattr(market,'market_city',False)
                and spec['path'] != market.specialty):
            return 'Foreign Gu enter village stores through caravans. Sell this specimen at a market city.'
        if worm['rank'] != spec['rank']: return 'Keep upgraded Gu; this Gu room only trades its listed base-rank specimens.'
        price = gu_price(market,worm['definition'],spec)//2
        if tribe['market'].primeval_stones < price: return 'The clan purse cannot afford this Gu.'
        tribe['market'].primeval_stones -= price; self.game.loc_sys.primeval_stones += price
        stock['stock'][worm['definition']] += 1; self.remove(uid)
        self.game.refresh_stats()
        return f"Sold {spec['name']} for {price} primeval stones; its will is released for the next owner."

    def remove(self, uid):
        self.state['worms'].pop(uid,None)
        self.unequip(uid)

    def upgrade_terms(self, uid):
        spec = self.spec(uid); terms = spec['upgrade']
        scale = 4**(spec['rank']-self.data['definitions'][spec['id']]['rank'])
        from gu_food import requirements
        inputs=requirements(spec['path'],spec['rank']+1)
        return dict(terms,inputs=inputs,material=inputs[0][0],amount=inputs[0][1],
                    stones=terms['stones']*scale)

    def upgrade(self, uid):
        from clan_offices import occupied_time
        worm = self.state['worms'].get(uid)
        if worm is None: return 'Select a living Gu to upgrade.'
        if worm['rank'] >= 5: return 'Mortal Gu upgrades end at Rank 5; immortal Gu require a separate system.'
        here = self.here()
        if here is None or self.game.loc_sys.cur_plc != 'Clan Academy': return 'Visit the Clan Academy refinement workshop to upgrade.'
        if rank_of(self.game.rea) < worm['rank']+1: return 'Reach the next Gu rank before upgrading it.'
        if not self.usable(uid): return 'Upgrading requires a refined, fed Gu and no aperture backlash.'
        terms = self.upgrade_terms(uid)
        for material,n in terms['inputs']:
            if self.resource_count(material)<n:return f"Upgrade needs {n} unit(s) of {material['item']}."
        if self.game.loc_sys.primeval_stones < terms['stones'] or self.energy() < terms['essence']:
            return 'Insufficient primeval stones or essence for this upgrade.'
        for material,n in terms['inputs']:self.consume_resource(material,n)
        self.spend(terms['essence'])
        self.game.loc_sys.primeval_stones -= terms['stones']
        attempt = self.state['attempts']; self.state['attempts'] += 1
        success = stable_number(f'{self.game.loc_sys.world_economy.seed}:upgrade:{uid}:{worm["rank"]}:{attempt}')%100 < terms['success_percent']
        vital = uid == self.state['vital']
        occupied_time(self.game,int(terms['hours']*3600))
        success = success and uid in self.state['worms']
        if success:
            worm['rank'] += 1
            worm.update(last_fed=self.now,missed_since=None,
                        next_feed=self.now+int(self.spec(uid)['feeding']['interval_hours']*3600))
            message = f"Upgrade succeeded: Rank {worm['rank']} {self.spec(uid)['rarity']} {self.spec(uid)['name']}. Feeding now needs its new resource rank."
        elif vital:
            self.state['strain_until'] = max(self.state['strain_until'],self.now+3*DAY)
            message = 'Upgrade failed; vital Gu survived with three days of aperture backlash. Costs were consumed.'
        else:
            self.remove(uid)
            message = 'Upgrade failed; the non-vital Gu and refinement costs were destroyed.'
        self.log(message); self.game.refresh_stats(); return message

    def fusion(self, ident):
        from clan_offices import occupied_time
        recipe = self.data['recipes'].get(ident)
        if recipe is None: return 'Select a known fusion recipe.'
        here = self.here()
        if here is None or self.game.loc_sys.cur_plc != 'Clan Academy': return 'Visit the Clan Academy for its refinement workshop.'
        if rank_of(self.game.rea) < self.data['worms'][recipe['output']]['rank']: return 'Reach the output Gu rank before attempting this recipe.'
        inputs = []
        for definition,count in recipe['worms'].items():
            matches = [uid for uid,w in self.state['worms'].items() if w['definition'] == definition
                       and w['rank'] == self.data['definitions'][definition]['rank'] and self.usable(uid)]
            matches.sort(key=lambda uid:(uid != self.state['vital'],int(uid)))
            if len(matches) < count: return 'The recipe requires all listed living, refined and fed Gu inputs.'
            inputs += matches[:count]
        materials = [(resource(r['path'],r['rank'],r['rarity']),r['amount']) for r in recipe['resources']]
        if any(self.resource_count(material) < count for material,count in materials): return 'Obtain the listed higher-rank path materials first.'
        if self.game.loc_sys.primeval_stones < recipe['stones'] or self.energy() < recipe['essence']:
            return 'Insufficient primeval stones or essence for this attempt.'
        self.spend(recipe['essence']); self.game.loc_sys.primeval_stones -= recipe['stones']
        for material,count in materials: self.consume_resource(material,count)
        attempt = self.state['attempts']; self.state['attempts'] += 1
        success = stable_number(f'{self.game.loc_sys.world_economy.seed}:fusion:{ident}:{attempt}')%100 < recipe['success_percent']
        vital = self.state['vital'] in inputs
        occupied_time(self.game,int(recipe['hours']*3600))
        success = success and all(uid in self.state['worms'] for uid in inputs)
        if success:
            for uid in inputs: self.remove(uid)
            output = self.acquire(recipe['output'],True)
            if vital: self.state['vital'] = output
            role = self.data['worms'][recipe['output']]['slot']
            self.equip(output,automatic=True)
            message = f"Fusion succeeded: {self.data['worms'][recipe['output']]['name']}."
        else:
            for uid in inputs:
                if uid != self.state['vital']: self.remove(uid)
            if vital: self.state['strain_until'] = max(self.state['strain_until'],self.now+3*DAY)
            message = 'Fusion failed: non-vital inputs destroyed. '+('Vital Gu survived; aperture backlash prevents cultivation and Gu use for three days.' if vital else 'Materials and stones were consumed.')
        self.log(message); self.game.refresh_stats(); return message

    def next_event(self, end):
        times = [end]
        for worm in self.state['worms'].values():
            spec = self.data['definitions'][worm['definition']]
            times.append(worm['next_feed'] if worm['missed_since'] is None else worm['missed_since']+int(spec['feeding']['grace_hours']*3600))
        if self.state['school']['required'] and self.game.academy['status'] == 'Student':
            times.append(self.state['school']['next_allowance'])
        if self.state['strain_until'] > self.now: times.append(self.state['strain_until'])
        return min(max(self.now,t) for t in times)

    def tick(self, trading=True):
        """Called at exact feeding/subsidy boundaries by the shared game clock."""
        if trading and self.state.get('reserve'):
            from supply_orders import restock
            restock(self)
        hungry = []
        school = self.state['school']
        if school['required'] and self.game.academy['status'] == 'Student' and self.now >= school['next_allowance']:
            school['next_allowance'] = self.now+7*DAY
            home = self.game.academy['home']
            clan = ensure_clans(self.game)['records'].get(home)
            if clan and self.game.clans['member'] == home:
                tribe = next((t for t in self.game.loc_sys.tiles_col.get(tuple(clan['coord']),[]) if t['name'] == clan['name']),None)
                if tribe and tribe['market'].population.officeholder('Academy elder'):
                    from opening_story import allowance
                    paid = min(allowance(self.game),int(tribe['market'].primeval_stones))
                    tribe['market'].primeval_stones -= paid; self.game.loc_sys.primeval_stones += paid
                    school['allowance_paid'] += paid
        for uid in sorted(list(self.state['worms']),key=lambda i:(i != self.state['vital'],int(i))):
            worm = self.state['worms'][uid]; spec = self.data['definitions'][worm['definition']]
            if self.now < worm['next_feed']: continue
            if self.state['auto_feed'] and self.feed(uid,True,trading) == 'Fed the Gu with matching path materials.': continue
            if worm['missed_since'] is None:
                worm['missed_since'] = worm['next_feed']; hungry.append(spec['name'])
                self.log(f"{spec['name']} is hungry; obtain its specific food before it starves.")
            if self.now >= worm['missed_since']+int(spec['feeding']['grace_hours']*3600):
                self.remove(uid)
                vital_loss = self.state['vital'] == uid
                if vital_loss:
                    self.state['vital'] = None; self.state['strain_until'] = self.now+3*DAY
                self.log(f"{spec['name']} died of starvation."+(' Vital Gu loss caused three days of aperture backlash.' if vital_loss else ''))
        self.state['last_time'] = self.now
        return hungry

    def sync_level(self):
        if self.state['enriched'] <= 1e-9:
            self.state['enriched'] = 0.0; self.state['enriched_level'] = None
            return
        if self.state['enriched'] and self.state['enriched_level'] != self.game.rea+1:
            # One ordinary breakthrough catches up with the stored next-stage sea.
            if self.state['enriched_level'] == self.game.rea:
                self.game.aperture['essence'] = min(aptitude(self.game),self.game.aperture['essence']+self.state['enriched'])
            self.state['enriched'] = 0.0; self.state['enriched_level'] = None

    def restore(self, state):
        self.state = copy.deepcopy(state)

    def to_state(self):
        return copy.deepcopy(self.state)
